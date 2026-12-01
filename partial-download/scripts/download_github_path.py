# -*- coding: utf-8 -*-
"""Download a file or subdirectory from a GitHub URL via api.github.com.

Some networks reset git clone to github.com:443. Do not clone or sparse-checkout.
Auth still comes from `gh auth token` so private repos work. Blob bodies are fetched
with HTTP keep-alive instead of spawning gh.exe per file.
"""
from __future__ import annotations

import argparse
import gzip
import hashlib
import http.client
import json
import os
import shutil
import ssl
import subprocess
import sys
import threading
import time
import zipfile
from concurrent.futures import ThreadPoolExecutor, as_completed
from pathlib import Path
from typing import Any
from urllib.parse import quote, unquote, urlparse

import certifi

GITHUB_HOSTS = {"github.com", "www.github.com"}
RAW_HOST = "raw.githubusercontent.com"
API_HOST = "api.github.com"
SKIP_SECTIONS = {
    "issues",
    "pull",
    "pulls",
    "wiki",
    "projects",
    "settings",
    "security",
    "pulse",
    "graphs",
    "network",
    "forks",
    "stargazers",
    "watchers",
    "insights",
    "discussions",
    "packages",
}
FILE_KINDS = {"blob", "raw", "blame"}
DIR_KINDS = {"tree"}
GH_CANDIDATES = [
    os.path.expandvars(r"%LOCALAPPDATA%\portable-dev-tools\gh\bin\gh.exe"),
    r"C:\Program Files\GitHub CLI\gh.exe",
    os.path.expandvars(r"%LOCALAPPDATA%\GitHub CLI\gh.exe"),
]
PATH_DIRS = [
    r"C:\Program Files\Git\cmd",
    r"C:\Program Files\Git\bin",
    os.path.expandvars(r"%LOCALAPPDATA%\portable-dev-tools\gh\bin"),
    r"C:\Program Files\GitHub CLI",
    os.path.expandvars(r"%LOCALAPPDATA%\GitHub CLI"),
]
GH_TIMEOUT = 180
BLOB_TIMEOUT = 300
WORKERS = 16
MAX_WORKERS = 32
RETRIES = 5
CHUNK = 1024 * 1024
LARGE_BLOB = 8 * 1024 * 1024
AZURE_BLOB_SUFFIX = "blob.core.windows.net"
RELEASE_ASSET_HOSTS = {
    "release-assets.githubusercontent.com",
    "objects.githubusercontent.com",
}
ARTIFACT_RANGE = 4 * 1024 * 1024
ARTIFACT_RECORD = ".github-partial-download.json"
RELEASE_SIDECAR_SUFFIX = ".github-partial-download.json"

_CLIENT: "GithubApi | None" = None
_CLIENT_LOCK = threading.Lock()


def prepend_tool_path() -> None:
    parts = [d for d in PATH_DIRS if d and os.path.isdir(d)]
    if parts:
        os.environ["Path"] = ";".join(parts) + ";" + os.environ.get("Path", "")
    os.environ.setdefault("GH_NO_UPDATE_NOTIFIER", "1")
    os.environ.setdefault("PYTHONUTF8", "1")
    os.environ.setdefault("PYTHONIOENCODING", "utf-8")
    for stream in (sys.stdout, sys.stderr):
        try:
            stream.reconfigure(encoding="utf-8")
        except (AttributeError, OSError, ValueError):
            pass


def resolve_exe(name: str, fallbacks: list[str]) -> str:
    found = shutil.which(name)
    if found:
        return found
    for p in fallbacks:
        if p and os.path.isfile(p):
            return p
    raise SystemExit(f"{name} not found. Load ensure-tools.ps1 or install GitHub CLI.")


def gh_exe() -> str:
    return resolve_exe("gh", GH_CANDIDATES)


def gh_token() -> str:
    proc = subprocess.run(
        [gh_exe(), "auth", "token"],
        capture_output=True,
        timeout=30,
    )
    token = proc.stdout.decode("utf-8", errors="replace").strip()
    if proc.returncode == 0 and token:
        return token
    return ""


class GithubApi:
    """Keep-alive HTTPS client for api.github.com. One TCP+TLS socket per thread."""

    def __init__(self, token: str) -> None:
        self.token = token
        self._local = threading.local()
        self._ssl = ssl.create_default_context()
        self._json_cache: dict[str, tuple[int, bytes, str]] = {}
        self._cache_lock = threading.Lock()

    def _headers(self, accept: str, *, raw: bool, large: bool) -> dict[str, str]:
        headers = {
            "Accept": accept,
            "User-Agent": "github-partial-download",
            "X-GitHub-Api-Version": "2022-11-28",
        }
        if raw:
            # Identity: size checks stay exact. Large already-gzipped blobs IncompleteRead
            # on reused sockets — Connection: close only for those (>= LARGE_BLOB).
            headers["Accept-Encoding"] = "identity"
            headers["Connection"] = "close" if large else "keep-alive"
        else:
            headers["Accept-Encoding"] = "gzip"
            headers["Connection"] = "keep-alive"
        if self.token:
            headers["Authorization"] = f"Bearer {self.token}"
        return headers

    def _conn(self, *, timeout: int = GH_TIMEOUT) -> http.client.HTTPSConnection:
        conn = getattr(self._local, "conn", None)
        if conn is None:
            conn = http.client.HTTPSConnection(API_HOST, timeout=timeout, context=self._ssl)
            self._local.conn = conn
        return conn

    @staticmethod
    def _read_body(resp: http.client.HTTPResponse) -> bytes:
        chunks: list[bytes] = []
        while True:
            piece = resp.read(CHUNK)
            if not piece:
                break
            chunks.append(piece)
        return b"".join(chunks)

    def _drop(self) -> None:
        conn = getattr(self._local, "conn", None)
        self._local.conn = None
        if conn is not None:
            try:
                conn.close()
            except OSError:
                pass

    def _should_retry(self, status: int, body: bytes) -> bool:
        if status in {429, 500, 502, 503, 504}:
            return True
        if status == 403:
            text = body.decode("utf-8", errors="replace").lower()
            return "rate limit" in text or "secondary rate" in text
        return False

    def request(
        self,
        endpoint: str,
        *,
        accept: str,
        extra_headers: dict[str, str] | None = None,
        large_blob: bool = False,
    ) -> tuple[int, bytes, str]:
        cacheable = accept.startswith("application/vnd.github+json") and not extra_headers
        if cacheable:
            with self._cache_lock:
                hit = self._json_cache.get(endpoint)
            if hit is not None:
                return hit
        path = "/" + endpoint.lstrip("/")
        raw = accept == "application/vnd.github.raw"
        large = bool(raw and large_blob)
        last_err = "unknown error"
        for attempt in range(1, RETRIES + 1):
            try:
                if large:
                    self._drop()
                conn = self._conn(timeout=BLOB_TIMEOUT if raw else GH_TIMEOUT)
                headers = self._headers(accept, raw=raw, large=large)
                if extra_headers:
                    headers.update(extra_headers)
                conn.request("GET", path, headers=headers)
                resp = conn.getresponse()
                status = resp.status
                retry_after = resp.getheader("Retry-After")
                encoding = (resp.getheader("Content-Encoding") or "").lower()
                content_length = resp.getheader("Content-Length")
                body = self._read_body(resp)
                if large:
                    self._drop()
                if content_length and status in {200, 206}:
                    try:
                        cl = int(content_length)
                    except ValueError:
                        cl = -1
                    if cl >= 0 and len(body) != cl:
                        raise http.client.IncompleteRead(body, cl - len(body))
                if "gzip" in encoding and body:
                    try:
                        body = gzip.decompress(body)
                    except OSError:
                        last_err = f"gzip decompress failed for {endpoint}"
                        self._drop()
                        if attempt < RETRIES:
                            time.sleep(1.2 * attempt)
                            continue
                        return 1, b"", last_err
                if self._should_retry(status, body):
                    self._drop()
                    wait = 1.2 * attempt
                    if retry_after:
                        try:
                            wait = max(wait, float(retry_after))
                        except ValueError:
                            pass
                    last_err = f"HTTP {status} {endpoint}"
                    if attempt < RETRIES:
                        time.sleep(wait)
                        continue
                    return status, body, last_err
                if status not in {200, 206}:
                    err = body.decode("utf-8", errors="replace")[:400]
                    return status, body, err
                result = (status, body, "")
                if cacheable and status == 200:
                    with self._cache_lock:
                        self._json_cache[endpoint] = (200, body, "")
                return result
            except (http.client.HTTPException, OSError, ssl.SSLError, TimeoutError) as exc:
                last_err = f"{type(exc).__name__}: {exc}"
                self._drop()
                if attempt < RETRIES:
                    time.sleep(1.2 * attempt)
                    continue
                return 1, b"", last_err
        return 1, b"", last_err


def api_client() -> GithubApi:
    global _CLIENT
    with _CLIENT_LOCK:
        if _CLIENT is None:
            _CLIENT = GithubApi(gh_token())
        return _CLIENT


def gh_api(
    endpoint: str,
    *,
    raw: bool = False,
    timeout: int = GH_TIMEOUT,
    large_blob: bool = False,
) -> tuple[Any, int, str]:
    del timeout
    accept = "application/vnd.github.raw" if raw else "application/vnd.github+json"
    status, body, err = api_client().request(endpoint, accept=accept, large_blob=large_blob)
    if raw:
        if status != 200:
            return b"", status if status else 1, err
        return body, 0, ""
    if status != 200:
        return None, status if status else 1, err
    if not body.strip():
        return None, 0, ""
    try:
        return json.loads(body.decode("utf-8")), 0, ""
    except json.JSONDecodeError as exc:
        return None, 1, str(exc)


def parse_github_url(url: str) -> dict[str, str]:
    raw = url.strip().strip("'\"")
    if not raw:
        raise SystemExit("empty URL")

    if raw.startswith("git@github.com:"):
        rest = raw[len("git@github.com:") :]
        if rest.endswith(".git"):
            rest = rest[:-4]
        parts = [p for p in rest.split("/") if p]
        if len(parts) < 2:
            raise SystemExit(f"Not a GitHub repo URL: {url}")
        return {
            "owner": parts[0],
            "repo": parts[1],
            "kind": "repo",
            "remainder": "",
            "url": raw,
        }

    parsed = urlparse(raw)
    host = parsed.netloc.lower()
    path = unquote(parsed.path or "")

    if host == RAW_HOST:
        parts = [p for p in path.split("/") if p]
        if len(parts) < 4:
            raise SystemExit(f"raw.githubusercontent.com URL needs owner/repo/ref/path: {url}")
        return {
            "owner": parts[0],
            "repo": parts[1].removesuffix(".git"),
            "kind": "file",
            "remainder": "/".join(parts[2:]),
            "url": raw,
        }

    if host not in GITHUB_HOSTS:
        raise SystemExit(f"Not a GitHub URL: {url}")

    parts = [p for p in path.split("/") if p]
    if len(parts) < 2:
        raise SystemExit(f"Not a GitHub repo URL: {url}")
    owner = parts[0]
    repo = parts[1].removesuffix(".git")
    extra = parts[2:]
    if not extra:
        return {"owner": owner, "repo": repo, "kind": "repo", "remainder": "", "url": raw}

    head = extra[0].lower()
    if head == "actions":
        return parse_actions_url(owner, repo, extra, raw)
    if head == "releases":
        return parse_releases_url(owner, repo, extra, raw)
    if head in SKIP_SECTIONS:
        raise SystemExit(f"Not a file or directory URL: {url}")
    if head in FILE_KINDS:
        remainder = "/".join(extra[1:])
        if not remainder:
            raise SystemExit(f"blob/raw URL missing path: {url}")
        return {"owner": owner, "repo": repo, "kind": "file", "remainder": remainder, "url": raw}
    if head in DIR_KINDS:
        return {
            "owner": owner,
            "repo": repo,
            "kind": "dir",
            "remainder": "/".join(extra[1:]),
            "url": raw,
        }
    if head == "commit" and len(extra) >= 2:
        return {"owner": owner, "repo": repo, "kind": "repo", "remainder": extra[1], "url": raw}
    raise SystemExit(
        f"Unsupported GitHub URL (need blob/tree/raw, artifact, releases/download, or repo root): {url}"
    )


def parse_actions_url(owner: str, repo: str, extra: list[str], raw: str) -> dict[str, str]:
    # extra[0] == "actions"
    if len(extra) >= 5 and extra[1].lower() == "runs" and extra[3].lower() == "artifacts" and extra[4].isdigit():
        return {
            "owner": owner,
            "repo": repo,
            "kind": "artifact",
            "run_id": extra[2],
            "artifact_id": extra[4],
            "remainder": extra[4],
            "url": raw,
        }
    if len(extra) >= 3 and extra[1].lower() == "artifacts" and extra[2].isdigit():
        return {
            "owner": owner,
            "repo": repo,
            "kind": "artifact",
            "run_id": "",
            "artifact_id": extra[2],
            "remainder": extra[2],
            "url": raw,
        }
    raise SystemExit(
        "Not an artifact URL. Need "
        "https://github.com/<owner>/<repo>/actions/runs/<run_id>/artifacts/<artifact_id>"
    )


def parse_releases_url(owner: str, repo: str, extra: list[str], raw: str) -> dict[str, str]:
    # extra[0] == "releases"
    # /releases/download/<tag>/<filename>
    # /releases/latest/download/<filename>
    need = (
        "Not a release asset URL. Need "
        "https://github.com/<owner>/<repo>/releases/download/<tag>/<filename>"
    )
    if len(extra) >= 4 and extra[1].lower() == "latest" and extra[2].lower() == "download":
        name = extra[-1]
        if len(extra) != 4 or not name:
            raise SystemExit(need)
        if "/" in name or "\\" in name or name in {".", ".."}:
            raise SystemExit(f"bad release asset name: {name}")
        return {
            "owner": owner,
            "repo": repo,
            "kind": "release_asset",
            "tag": "latest",
            "name": name,
            "remainder": name,
            "url": raw,
        }
    if len(extra) >= 4 and extra[1].lower() == "download":
        name = extra[-1]
        tag_parts = extra[2:-1]
        if not name or not tag_parts:
            raise SystemExit(need)
        if "/" in name or "\\" in name or name in {".", ".."}:
            raise SystemExit(f"bad release asset name: {name}")
        return {
            "owner": owner,
            "repo": repo,
            "kind": "release_asset",
            "tag": "/".join(tag_parts),
            "name": name,
            "remainder": name,
            "url": raw,
        }
    raise SystemExit(need)


def default_branch(owner: str, repo: str) -> str:
    data, code, err = gh_api(f"repos/{owner}/{repo}")
    if code != 0 or not isinstance(data, dict):
        raise SystemExit(f"Cannot read {owner}/{repo}: {err.strip() or code}")
    return str(data["default_branch"])


def ref_exists(owner: str, repo: str, ref: str) -> bool:
    encoded = quote(ref, safe="")
    _data, code, _err = gh_api(f"repos/{owner}/{repo}/commits/{encoded}")
    return code == 0


def resolve_ref_and_path(owner: str, repo: str, remainder: str) -> tuple[str, str]:
    remainder = remainder.strip("/")
    if not remainder:
        return default_branch(owner, repo), ""

    parts = remainder.split("/")
    start = 0
    if len(parts) >= 3 and parts[0] == "refs" and parts[1] in ("heads", "tags"):
        start = 2

    body = parts[start:]
    for i in range(len(body), 0, -1):
        cand = "/".join(body[:i])
        if ref_exists(owner, repo, cand):
            return cand, "/".join(body[i:])
    raise SystemExit(f"Cannot resolve ref from {remainder!r} in {owner}/{repo}")


def inspect_kind(owner: str, repo: str, ref: str, path: str) -> str:
    if not path:
        return "dir"
    encoded_path = quote(path, safe="/")
    encoded_ref = quote(ref, safe="")
    data, code, err = gh_api(f"repos/{owner}/{repo}/contents/{encoded_path}?ref={encoded_ref}")
    if code != 0:
        raise SystemExit(f"Path not found: {owner}/{repo}@{ref} {path}\n{err.strip()}")
    if isinstance(data, list):
        return "dir"
    if isinstance(data, dict):
        t = data.get("type")
        if t == "file":
            return "file"
        if t == "dir":
            return "dir"
        raise SystemExit(f"Unsupported GitHub content type {t!r} at {path}")
    raise SystemExit(f"Unexpected contents response for {path}")


def safe_join(root: Path, rel: str) -> Path:
    rel = rel.replace("\\", "/").lstrip("/")
    parts: list[str] = []
    for p in rel.split("/"):
        if p in ("", "."):
            continue
        if p == "..":
            raise SystemExit(f"path traversal blocked: {rel}")
        parts.append(p)
    root_res = root.resolve()
    out = root_res.joinpath(*parts) if parts else root_res
    common = os.path.commonpath([str(root_res), str(out)])
    if common != str(root_res):
        raise SystemExit(f"path escapes destination: {rel}")
    return out


def write_file(dest: Path, data: bytes, overwrite: bool) -> str:
    if dest.exists() and not overwrite:
        return "skipped"
    dest.parent.mkdir(parents=True, exist_ok=True)
    tmp = dest.parent / (dest.name + ".download.tmp")
    tmp.write_bytes(data)
    tmp.replace(dest)
    return "wrote"


def download_blob(owner: str, repo: str, sha: str, dest: Path, overwrite: bool, expected: int) -> str:
    if dest.exists() and not overwrite:
        return "skipped"
    if expected == 0:
        return write_file(dest, b"", overwrite)
    large = expected >= LARGE_BLOB
    if large:
        print(f"  dedicated blob {sha[:12]} {expected} bytes", flush=True)

    last_err = "unknown error"
    for attempt in range(1, RETRIES + 1):
        body, code, err = gh_api(
            f"repos/{owner}/{repo}/git/blobs/{sha}",
            raw=True,
            large_blob=large,
        )
        if code == 0 and isinstance(body, (bytes, bytearray)):
            if expected and len(body) != expected:
                last_err = f"size mismatch got={len(body)} expected={expected}"
            else:
                return write_file(dest, body, overwrite)
        else:
            last_err = (err or str(code)).strip()
            raise RuntimeError(f"Failed to download blob {sha[:12]} -> {dest}: {last_err}")
        if attempt < RETRIES:
            time.sleep(1.2 * attempt)
    raise RuntimeError(f"Failed to download blob {sha[:12]} -> {dest}: {last_err}")


def file_meta_from_contents(owner: str, repo: str, ref: str, path: str) -> tuple[str, int]:
    encoded_path = quote(path, safe="/")
    encoded_ref = quote(ref, safe="")
    data, code, err = gh_api(f"repos/{owner}/{repo}/contents/{encoded_path}?ref={encoded_ref}")
    if code != 0 or not isinstance(data, dict) or data.get("type") != "file":
        raise SystemExit(f"Failed to download {path}: {err.strip() or code}")
    sha = str(data.get("sha") or "")
    if not sha:
        raise SystemExit(f"No blob sha for {path}")
    return sha, int(data.get("size") or 0)


def download_one_file(owner: str, repo: str, ref: str, path: str, dest: Path, overwrite: bool) -> str:
    sha, size = file_meta_from_contents(owner, repo, ref, path)
    return download_blob(owner, repo, sha, dest, overwrite, size)


def commit_tree_sha(owner: str, repo: str, ref: str) -> str:
    encoded_ref = quote(ref, safe="")
    commit, code, err = gh_api(f"repos/{owner}/{repo}/commits/{encoded_ref}")
    if code != 0 or not isinstance(commit, dict):
        raise SystemExit(f"Cannot resolve commit {ref}: {err.strip()}")
    return str(commit["commit"]["tree"]["sha"])


def walk_to_tree_sha(owner: str, repo: str, tree_sha: str, path: str) -> str:
    sha = tree_sha
    for part in path.split("/"):
        tree, code, err = gh_api(f"repos/{owner}/{repo}/git/trees/{sha}")
        if code != 0 or not isinstance(tree, dict):
            raise SystemExit(f"Cannot list tree {sha[:12]}: {err.strip()}")
        match = None
        for entry in tree.get("tree") or []:
            if entry.get("path") == part:
                match = entry
                break
        if not match:
            raise SystemExit(f"Path not found in tree: {path}")
        if match.get("type") != "tree":
            raise SystemExit(f"Not a directory: {path}")
        sha = str(match["sha"])
    return sha


def list_tree_blobs(owner: str, repo: str, ref: str, prefix: str) -> tuple[list[dict[str, Any]], bool]:
    prefix = prefix.strip("/")
    root_sha = commit_tree_sha(owner, repo, ref)
    tree_sha = walk_to_tree_sha(owner, repo, root_sha, prefix) if prefix else root_sha
    tree, code, err = gh_api(f"repos/{owner}/{repo}/git/trees/{tree_sha}?recursive=1")
    if code != 0 or not isinstance(tree, dict):
        raise SystemExit(f"Cannot list tree: {err.strip()}")
    blobs: list[dict[str, Any]] = []
    for entry in tree.get("tree") or []:
        if entry.get("type") != "blob":
            continue
        rel = entry.get("path") or ""
        full = f"{prefix}/{rel}" if prefix else rel
        item = dict(entry)
        item["path"] = full
        blobs.append(item)
    return blobs, bool(tree.get("truncated"))


def walk_contents_blobs(owner: str, repo: str, ref: str, path: str) -> list[dict[str, Any]]:
    encoded_ref = quote(ref, safe="")
    encoded_path = quote(path, safe="/") if path else ""
    endpoint = (
        f"repos/{owner}/{repo}/contents/{encoded_path}?ref={encoded_ref}"
        if path
        else f"repos/{owner}/{repo}/contents?ref={encoded_ref}"
    )
    data, code, err = gh_api(endpoint)
    if code != 0:
        raise SystemExit(f"Cannot list {path or '/'}: {err.strip() or code}")
    if isinstance(data, dict) and data.get("type") == "file":
        return [data]
    if not isinstance(data, list):
        raise SystemExit(f"Unexpected contents listing for {path or '/'}")
    blobs: list[dict[str, Any]] = []
    for item in data:
        t = item.get("type")
        rel = item.get("path") or ""
        if t == "file":
            blobs.append(item)
        elif t == "dir":
            blobs.extend(walk_contents_blobs(owner, repo, ref, rel))
    return blobs


def download_dir_via_api(
    owner: str,
    repo: str,
    dest_root: Path,
    overwrite: bool,
    blobs: list[dict[str, Any]],
    workers: int,
) -> tuple[int, int, int, list[str]]:
    wrote = skipped = bytes_out = 0
    errors: list[str] = []
    lock = threading.Lock()
    total = len(blobs)
    pending: list[dict[str, Any]] = []
    for entry in blobs:
        dest = safe_join(dest_root, entry["path"])
        if dest.exists() and not overwrite:
            skipped += 1
            continue
        pending.append(entry)
    if skipped:
        print(f"  skip existing {skipped}/{total}", flush=True)
    if not pending:
        return wrote, skipped, bytes_out, errors

    done = 0
    queued = len(pending)

    def one(entry: dict[str, Any]) -> tuple[str, str, int]:
        rel = entry["path"]
        dest = safe_join(dest_root, rel)
        sha = str(entry.get("sha") or "")
        expected = int(entry.get("size") or 0)
        if not sha:
            raise RuntimeError(f"No blob sha for {rel}")
        action = download_blob(owner, repo, sha, dest, overwrite, expected)
        size = dest.stat().st_size if dest.exists() else 0
        return action, rel, size

    verbose = queued <= 20
    with ThreadPoolExecutor(max_workers=max(1, workers)) as pool:
        futs = [pool.submit(one, e) for e in pending]
        for fut in as_completed(futs):
            try:
                action, rel, size = fut.result()
            except Exception as exc:  # noqa: BLE001
                msg = str(exc)
                with lock:
                    done += 1
                    n = done
                    errors.append(msg)
                print(f"  FAIL {exc}", flush=True)
                if not verbose and (n % 50 == 0 or n == queued):
                    print(
                        f"  progress {n}/{queued} wrote={wrote} skipped={skipped} failed={len(errors)}",
                        flush=True,
                    )
                continue
            with lock:
                done += 1
                n = done
                if action == "wrote":
                    wrote += 1
                    bytes_out += size
                else:
                    skipped += 1
            if verbose:
                label = "wrote" if action == "wrote" else "skip "
                print(f"  {label} {rel} ({size} bytes)", flush=True)
            elif n % 50 == 0 or n == queued:
                print(
                    f"  progress {n}/{queued} wrote={wrote} skipped={skipped} failed={len(errors)}",
                    flush=True,
                )
    return wrote, skipped, bytes_out, errors


def artifact_meta(owner: str, repo: str, artifact_id: str) -> dict[str, Any]:
    data, code, err = gh_api(f"repos/{owner}/{repo}/actions/artifacts/{artifact_id}")
    if code != 0 or not isinstance(data, dict):
        raise SystemExit(f"Cannot read artifact {artifact_id}: {err.strip() or code}")
    if data.get("expired"):
        raise SystemExit(f"Artifact {artifact_id} is expired")
    return data


def read_artifact_record(out_dir: Path) -> dict[str, Any] | None:
    path = out_dir / ARTIFACT_RECORD
    if not path.is_file():
        return None
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        return None
    return data if isinstance(data, dict) else None


def write_artifact_record(out_dir: Path, record: dict[str, Any]) -> None:
    out_dir.mkdir(parents=True, exist_ok=True)
    (out_dir / ARTIFACT_RECORD).write_text(
        json.dumps(record, ensure_ascii=False, indent=2) + "\n",
        encoding="utf-8",
    )


def artifact_same_as_local(rec: dict[str, Any] | None, artifact_id: str, digest: str) -> bool:
    if not rec:
        return False
    return str(rec.get("artifact_id") or "") == str(artifact_id) and str(rec.get("digest") or "") == str(
        digest
    )


def dest_has_files(path: Path) -> bool:
    return path.exists() and any(path.iterdir())


def allowed_signed_host(host: str) -> bool:
    h = (host or "").lower()
    if h.endswith(AZURE_BLOB_SUFFIX):
        return True
    return h in RELEASE_ASSET_HOSTS


def api_redirect_location(endpoint: str, accept: str) -> tuple[int, str]:
    token = api_client().token
    ctx = ssl.create_default_context()
    conn = http.client.HTTPSConnection(API_HOST, timeout=GH_TIMEOUT, context=ctx)
    path = "/" + endpoint.lstrip("/")
    headers = {
        "Accept": accept,
        "User-Agent": "github-partial-download",
        "X-GitHub-Api-Version": "2022-11-28",
    }
    if token:
        headers["Authorization"] = f"Bearer {token}"
    conn.request("GET", path, headers=headers)
    resp = conn.getresponse()
    loc = resp.getheader("Location") or ""
    status = resp.status
    resp.read()
    conn.close()
    return status, loc


def artifact_signed_url(owner: str, repo: str, artifact_id: str) -> str:
    status, loc = api_redirect_location(
        f"repos/{owner}/{repo}/actions/artifacts/{artifact_id}/zip",
        "application/vnd.github+json",
    )
    if status not in {301, 302, 303, 307, 308} or not loc:
        raise SystemExit(f"Expected redirect for artifact zip, got HTTP {status}")
    host = urlparse(loc).netloc.lower()
    if not host.endswith(AZURE_BLOB_SUFFIX):
        raise SystemExit(f"Refusing artifact redirect host {host!r} (want *.{AZURE_BLOB_SUFFIX})")
    return loc


def release_asset_signed_url(owner: str, repo: str, asset_id: str) -> str:
    status, loc = api_redirect_location(
        f"repos/{owner}/{repo}/releases/assets/{asset_id}",
        "application/octet-stream",
    )
    if status not in {301, 302, 303, 307, 308} or not loc:
        raise SystemExit(f"Expected redirect for release asset, got HTTP {status}")
    host = urlparse(loc).netloc.lower()
    if not allowed_signed_host(host):
        raise SystemExit(f"Refusing release-asset redirect host {host!r}")
    return loc


def azure_ssl() -> ssl.SSLContext:
    # Windows store fails on this host ("unable to get issuer certificate"); certifi works.
    return ssl.create_default_context(cafile=certifi.where())


def azure_get(u, headers: dict[str, str], timeout: int = BLOB_TIMEOUT) -> tuple[int, bytes, str]:
    conn = http.client.HTTPSConnection(u.netloc, timeout=timeout, context=azure_ssl())
    path = u.path + ("?" + u.query if u.query else "")
    conn.request("GET", path, headers=headers)
    resp = conn.getresponse()
    status = resp.status
    cl = resp.getheader("Content-Length")
    body = resp.read()
    conn.close()
    if cl and status in {200, 206}:
        try:
            n = int(cl)
        except ValueError:
            n = -1
        if n >= 0 and len(body) != n:
            raise http.client.IncompleteRead(body, n - len(body))
    return status, body, ""


def azure_head_len(u) -> int:
    conn = http.client.HTTPSConnection(u.netloc, timeout=GH_TIMEOUT, context=azure_ssl())
    path = u.path + ("?" + u.query if u.query else "")
    conn.request("HEAD", path, headers={"User-Agent": "github-partial-download"})
    resp = conn.getresponse()
    n = int(resp.getheader("Content-Length") or 0)
    resp.read()
    conn.close()
    if resp.status != 200 or n <= 0:
        raise SystemExit(f"signed blob HEAD HTTP {resp.status} len={n}")
    return n


def download_artifact_zip(
    signed: str, dest_zip: Path, total: int, workers: int, label: str = "azure"
) -> None:
    u = urlparse(signed)
    ranges: list[tuple[int, int]] = []
    start = 0
    while start < total:
        end = min(start + ARTIFACT_RANGE, total) - 1
        ranges.append((start, end))
        start = end + 1
    tmpdir = Path(str(dest_zip) + ".parts")
    if tmpdir.exists():
        shutil.rmtree(tmpdir)
    tmpdir.mkdir(parents=True)

    def one(se: tuple[int, int]) -> None:
        s, e = se
        want = e - s + 1
        last = "unknown error"
        headers = {
            "User-Agent": "github-partial-download",
            "Range": f"bytes={s}-{e}",
            "Accept-Encoding": "identity",
        }
        for attempt in range(1, RETRIES + 1):
            try:
                status, body, _err = azure_get(u, headers)
                if status in {200, 206} and len(body) == want:
                    (tmpdir / f"{s:016d}").write_bytes(body)
                    return
                last = f"HTTP {status} got={len(body)} want={want}"
            except Exception as exc:  # noqa: BLE001
                last = str(exc)
            time.sleep(1.2 * attempt)
        raise RuntimeError(last)

    print(f"  {label} range {len(ranges)} parts x {ARTIFACT_RANGE} workers={workers}", flush=True)
    with ThreadPoolExecutor(max_workers=max(1, workers)) as pool:
        futs = [pool.submit(one, se) for se in ranges]
        done = 0
        for fut in as_completed(futs):
            fut.result()
            done += 1
            if done % 4 == 0 or done == len(ranges):
                print(f"  parts {done}/{len(ranges)}", flush=True)
    dest_zip.parent.mkdir(parents=True, exist_ok=True)
    with dest_zip.open("wb") as out:
        for s, _e in ranges:
            part = tmpdir / f"{s:016d}"
            out.write(part.read_bytes())
            part.unlink()
    shutil.rmtree(tmpdir, ignore_errors=True)
    if dest_zip.stat().st_size != total:
        raise SystemExit(f"artifact zip size {dest_zip.stat().st_size} != {total}")


def sha256_file(path: Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as f:
        while True:
            chunk = f.read(CHUNK)
            if not chunk:
                break
            h.update(chunk)
    return h.hexdigest()


def safe_extract_zip(zip_path: Path, dest: Path) -> int:
    dest.mkdir(parents=True, exist_ok=True)
    dest_res = dest.resolve()
    n = 0
    with zipfile.ZipFile(zip_path) as zf:
        for info in zf.infolist():
            name = info.filename.replace("\\", "/")
            if name.endswith("/"):
                continue
            parts = [p for p in name.split("/") if p and p != "."]
            if any(p == ".." for p in parts):
                raise SystemExit(f"zip slip blocked: {info.filename}")
            out = dest_res.joinpath(*parts)
            common = os.path.commonpath([str(dest_res), str(out)])
            if common != str(dest_res):
                raise SystemExit(f"zip slip blocked: {info.filename}")
        zf.extractall(dest_res)
        n = sum(1 for i in zf.infolist() if not i.is_dir())
    return n


def download_actions_artifact(
    owner: str,
    repo: str,
    artifact_id: str,
    dest_root: Path,
    overwrite: bool,
    workers: int,
    dry_run: bool,
) -> dict[str, Any]:
    meta = artifact_meta(owner, repo, artifact_id)
    name = str(meta.get("name") or f"artifact-{artifact_id}")
    size_meta = int(meta.get("size_in_bytes") or 0)
    digest = str(meta.get("digest") or "")
    out_dir = dest_root / name
    rec = read_artifact_record(out_dir)
    same = artifact_same_as_local(rec, artifact_id, digest)
    replaced = False
    prev_id = str((rec or {}).get("artifact_id") or "")
    if dest_has_files(out_dir) and not overwrite:
        if same:
            print(f"  skip existing {out_dir} (same artifact {artifact_id})", flush=True)
            expect_sha = digest.split(":", 1)[-1].strip() if digest else str((rec or {}).get("sha256") or "")
            return {
                "name": name,
                "wrote": 0,
                "skipped": 1,
                "bytes": 0,
                "output": str(out_dir),
                "files": sum(1 for p in out_dir.rglob("*") if p.is_file()),
                "sha256": expect_sha,
            }
        print(
            f"  replace same-name artifact {prev_id or 'unknown'} -> {artifact_id}",
            flush=True,
        )
        overwrite = True
        replaced = True
    if dry_run:
        print(f"  would write {out_dir} ({size_meta} bytes) name={name}")
        return {
            "name": name,
            "wrote": 0,
            "skipped": 0,
            "bytes": 0,
            "dry_run": True,
            "output": str(out_dir),
            "replaced": replaced,
        }

    signed = artifact_signed_url(owner, repo, artifact_id)
    u = urlparse(signed)
    print(f"  artifact {name} -> {AZURE_BLOB_SUFFIX} (query redacted)", flush=True)
    total = azure_head_len(u)
    zip_path = dest_root / f"{name}.zip"
    if zip_path.exists() and not overwrite:
        zip_path = dest_root / f"{name}.{artifact_id}.zip"
    download_artifact_zip(signed, zip_path, total, workers)
    got_sha = sha256_file(zip_path)
    expect_sha = digest.split(":", 1)[-1].strip() if digest else ""
    if expect_sha and got_sha != expect_sha:
        zip_path.unlink(missing_ok=True)
        raise SystemExit(f"artifact sha256 mismatch got={got_sha} expected={expect_sha}")
    if out_dir.exists() and overwrite:
        shutil.rmtree(out_dir)
    files = safe_extract_zip(zip_path, out_dir)
    zip_path.unlink(missing_ok=True)
    write_artifact_record(
        out_dir,
        {
            "owner": owner,
            "repo": repo,
            "artifact_id": str(artifact_id),
            "digest": digest,
            "name": name,
            "sha256": got_sha,
            "zip_size": total,
        },
    )
    print(f"  extracted {files} files -> {out_dir}", flush=True)
    extra = {
        "name": name,
        "wrote": 1,
        "skipped": 0,
        "bytes": total,
        "output": str(out_dir),
        "files": files,
        "sha256": got_sha,
        "zip_size": total,
    }
    if replaced:
        extra["replaced"] = True
        extra["replaced_artifact_id"] = prev_id
    return extra


def load_release(owner: str, repo: str, tag: str) -> dict[str, Any]:
    if tag.lower() == "latest":
        endpoint = f"repos/{owner}/{repo}/releases/latest"
    else:
        endpoint = f"repos/{owner}/{repo}/releases/tags/{quote(tag, safe='')}"
    data, code, err = gh_api(endpoint)
    if code != 0 or not isinstance(data, dict):
        raise SystemExit(f"Cannot read release {tag}: {err.strip() or code}")
    return data


def release_asset_meta(owner: str, repo: str, tag: str, name: str) -> dict[str, Any]:
    rel = load_release(owner, repo, tag)
    assets = rel.get("assets") or []
    matches = [a for a in assets if isinstance(a, dict) and a.get("name") == name]
    if not matches:
        available = [a.get("name") for a in assets if isinstance(a, dict)]
        raise SystemExit(f"No asset {name!r} on {owner}/{repo}@{tag}. Available: {available}")
    asset = dict(matches[0])
    asset["_release_tag"] = str(rel.get("tag_name") or tag)
    if asset.get("state") and asset.get("state") != "uploaded":
        raise SystemExit(f"Asset {name!r} state={asset.get('state')!r} (want uploaded)")
    return asset


def release_sidecar_path(dest: Path) -> Path:
    return dest.with_name(dest.name + RELEASE_SIDECAR_SUFFIX)


def read_release_record(dest: Path) -> dict[str, Any] | None:
    path = release_sidecar_path(dest)
    if not path.is_file():
        return None
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        return None
    return data if isinstance(data, dict) else None


def write_release_record(dest: Path, record: dict[str, Any]) -> None:
    dest.parent.mkdir(parents=True, exist_ok=True)
    release_sidecar_path(dest).write_text(
        json.dumps(record, ensure_ascii=False, indent=2) + "\n",
        encoding="utf-8",
    )


def release_same_as_local(rec: dict[str, Any] | None, asset_id: str, digest: str) -> bool:
    if not rec:
        return False
    return str(rec.get("asset_id") or "") == str(asset_id) and str(rec.get("digest") or "") == str(digest)


def download_release_asset(
    owner: str,
    repo: str,
    tag: str,
    name: str,
    dest_root: Path,
    overwrite: bool,
    workers: int,
    dry_run: bool,
) -> dict[str, Any]:
    meta = release_asset_meta(owner, repo, tag, name)
    asset_id = str(meta.get("id") or "")
    if not asset_id:
        raise SystemExit(f"Release asset {name!r} has no id")
    size_meta = int(meta.get("size") or 0)
    digest = str(meta.get("digest") or "")
    resolved_tag = str(meta.get("_release_tag") or tag)
    dest = safe_join(dest_root, name)
    if dest.exists() and dest.is_dir():
        raise SystemExit(f"destination is a directory: {dest}")
    rec = read_release_record(dest)
    same = release_same_as_local(rec, asset_id, digest)
    replaced = False
    prev_id = str((rec or {}).get("asset_id") or "")
    if dest.is_file() and not overwrite:
        if same:
            print(f"  skip existing {dest} (same asset {asset_id})", flush=True)
            expect_sha = digest.split(":", 1)[-1].strip() if digest else str((rec or {}).get("sha256") or "")
            return {
                "name": name,
                "tag": resolved_tag,
                "asset_id": asset_id,
                "wrote": 0,
                "skipped": 1,
                "bytes": 0,
                "output": str(dest),
                "sha256": expect_sha,
            }
        print(
            f"  replace same-name release asset {prev_id or 'unknown'} -> {asset_id}",
            flush=True,
        )
        overwrite = True
        replaced = True
    if dry_run:
        print(f"  would write {dest} ({size_meta} bytes) name={name}")
        extra = {
            "name": name,
            "tag": resolved_tag,
            "asset_id": asset_id,
            "wrote": 0,
            "skipped": 0,
            "bytes": 0,
            "dry_run": True,
            "output": str(dest),
        }
        if replaced:
            extra["replaced"] = True
            extra["replaced_asset_id"] = prev_id
        return extra

    signed = release_asset_signed_url(owner, repo, asset_id)
    host = urlparse(signed).netloc.lower()
    print(f"  release asset {name} -> {host} (query redacted)", flush=True)
    u = urlparse(signed)
    total = azure_head_len(u)
    tmp = dest.parent / (dest.name + ".download.tmp")
    if tmp.exists():
        tmp.unlink()
    download_artifact_zip(signed, tmp, total, workers, label="release-assets")
    got_sha = sha256_file(tmp)
    expect_sha = digest.split(":", 1)[-1].strip() if digest else ""
    if expect_sha and got_sha != expect_sha:
        tmp.unlink(missing_ok=True)
        raise SystemExit(f"release asset sha256 mismatch got={got_sha} expected={expect_sha}")
    dest.parent.mkdir(parents=True, exist_ok=True)
    if dest.exists() and overwrite:
        dest.unlink()
    tmp.replace(dest)
    write_release_record(
        dest,
        {
            "owner": owner,
            "repo": repo,
            "kind": "release_asset",
            "tag": resolved_tag,
            "asset_id": asset_id,
            "digest": digest,
            "name": name,
            "sha256": got_sha,
            "size": total,
        },
    )
    extra = {
        "name": name,
        "tag": resolved_tag,
        "asset_id": asset_id,
        "wrote": 1,
        "skipped": 0,
        "bytes": total,
        "output": str(dest),
        "sha256": got_sha,
        "size": total,
    }
    if replaced:
        extra["replaced"] = True
        extra["replaced_asset_id"] = prev_id
    return extra


def resolve_target(parsed: dict[str, str], args: argparse.Namespace) -> tuple[str, str]:
    owner, repo = parsed["owner"], parsed["repo"]
    remainder = parsed["remainder"]

    if args.ref and args.path is not None:
        return args.ref, args.path.strip("/")

    if parsed["kind"] == "repo":
        if args.ref:
            ref = args.ref
        elif remainder:
            ref = remainder if ref_exists(owner, repo, remainder) else default_branch(owner, repo)
        else:
            ref = default_branch(owner, repo)
        path = (args.path or "").strip("/")
        return ref, path

    ref, path = resolve_ref_and_path(owner, repo, remainder)
    if args.ref:
        ref = args.ref
    if args.path is not None:
        path = args.path
    return ref, path.strip("/")


PARSE_CASES = [
    (
        "https://github.com/cli/cli",
        {"owner": "cli", "repo": "cli", "kind": "repo", "remainder": ""},
    ),
    (
        "https://github.com/cli/cli.git",
        {"owner": "cli", "repo": "cli", "kind": "repo", "remainder": ""},
    ),
    (
        "https://github.com/cli/cli/blob/trunk/README.md",
        {"owner": "cli", "repo": "cli", "kind": "file", "remainder": "trunk/README.md"},
    ),
    (
        "https://github.com/cli/cli/blob/trunk/pkg/cmd/root.go#L10-L20",
        {"owner": "cli", "repo": "cli", "kind": "file", "remainder": "trunk/pkg/cmd/root.go"},
    ),
    (
        "https://github.com/cli/cli/tree/trunk/pkg/cmd",
        {"owner": "cli", "repo": "cli", "kind": "dir", "remainder": "trunk/pkg/cmd"},
    ),
    (
        "https://raw.githubusercontent.com/cli/cli/trunk/README.md",
        {"owner": "cli", "repo": "cli", "kind": "file", "remainder": "trunk/README.md"},
    ),
    (
        "git@github.com:cli/cli.git",
        {"owner": "cli", "repo": "cli", "kind": "repo", "remainder": ""},
    ),
    (
        "https://github.com/cli/cli/commit/abc1234",
        {"owner": "cli", "repo": "cli", "kind": "repo", "remainder": "abc1234"},
    ),
    (
        "https://github.com/cli/cli/actions/runs/1/artifacts/2",
        {
            "owner": "cli",
            "repo": "cli",
            "kind": "artifact",
            "run_id": "1",
            "artifact_id": "2",
        },
    ),
    (
        "https://github.com/cli/cli/releases/download/v2.67.0/gh_2.67.0_windows_amd64.zip",
        {
            "owner": "cli",
            "repo": "cli",
            "kind": "release_asset",
            "tag": "v2.67.0",
            "name": "gh_2.67.0_windows_amd64.zip",
        },
    ),
    (
        "https://github.com/cli/cli/releases/latest/download/gh_2.67.0_windows_amd64.zip",
        {
            "owner": "cli",
            "repo": "cli",
            "kind": "release_asset",
            "tag": "latest",
            "name": "gh_2.67.0_windows_amd64.zip",
        },
    ),
]


def self_test_parse() -> None:
    for url, expect in PARSE_CASES:
        got = parse_github_url(url)
        for key, value in expect.items():
            if got.get(key) != value:
                raise SystemExit(f"parse failed for {url}: {key} {got.get(key)!r} != {value!r}")
    try:
        parse_github_url("https://github.com/cli/cli/pull/123")
    except SystemExit:
        pass
    else:
        raise SystemExit("expected pull URL to be rejected")
    try:
        parse_github_url("https://github.com/cli/cli/actions")
    except SystemExit:
        pass
    else:
        raise SystemExit("expected generic actions URL to be rejected")
    try:
        parse_github_url("https://github.com/cli/cli/releases")
    except SystemExit:
        pass
    else:
        raise SystemExit("expected generic releases URL to be rejected")
    try:
        parse_github_url("https://github.com/cli/cli/releases/tag/v2.0.0")
    except SystemExit:
        pass
    else:
        raise SystemExit("expected releases/tag URL to be rejected")
    print("parse self-test ok")


def parse_args(argv: list[str] | None = None) -> argparse.Namespace:
    p = argparse.ArgumentParser(description="Download part of a GitHub repository from a URL via GitHub API.")
    p.add_argument("url", nargs="?", default="", help="github.com blob/tree/raw/repo/artifact/release-asset URL")
    p.add_argument("--dest", help="destination root (default: %%USERPROFILE%%\\Downloads)")
    p.add_argument("--ref", help="override branch/tag/sha")
    p.add_argument("--path", help="override path inside the repo")
    p.add_argument(
        "--overwrite",
        action="store_true",
        help="replace existing repo files, or force re-fetch of the same artifact/release digest",
    )
    p.add_argument(
        "--allow-repo-root",
        action="store_true",
        help="allow downloading the whole repository when the URL has no path",
    )
    p.add_argument("--parse-only", action="store_true", help="resolve URL and print JSON, do not download")
    p.add_argument("--dry-run", action="store_true", help="list files, do not write")
    p.add_argument("--self-test", action="store_true", help="run URL parser checks and exit")
    p.add_argument(
        "--workers",
        type=int,
        default=WORKERS,
        help=f"parallel blob downloads (default {WORKERS}, max {MAX_WORKERS})",
    )
    return p.parse_args(argv)


def default_dest_root() -> Path:
    downloads = Path.home() / "Downloads"
    downloads.mkdir(parents=True, exist_ok=True)
    return downloads.resolve()


def clamp_workers(n: int) -> int:
    if n < 1:
        return 1
    if n > MAX_WORKERS:
        return MAX_WORKERS
    return n


def main(argv: list[str] | None = None) -> int:
    prepend_tool_path()
    args = parse_args(argv)
    if args.self_test:
        self_test_parse()
        return 0
    if not args.url:
        raise SystemExit("url required")
    parsed = parse_github_url(args.url)
    owner, repo = parsed["owner"], parsed["repo"]
    dest_root = Path(args.dest).expanduser().resolve() if args.dest else default_dest_root()
    workers = clamp_workers(args.workers)

    if parsed["kind"] == "artifact":
        artifact_id = parsed.get("artifact_id") or parsed["remainder"]
        result: dict[str, Any] = {
            "owner": owner,
            "repo": repo,
            "kind": "artifact",
            "run_id": parsed.get("run_id") or "",
            "artifact_id": artifact_id,
            "dest_root": str(dest_root),
            "url": parsed["url"],
            "method": "api.github.com 302 + azure blob Range",
            "workers": workers,
        }
        if args.parse_only:
            meta = artifact_meta(owner, repo, artifact_id)
            name = str(meta.get("name") or f"artifact-{artifact_id}")
            digest = str(meta.get("digest") or "")
            out_dir = dest_root / name
            rec = read_artifact_record(out_dir)
            result["name"] = name
            result["size_in_bytes"] = meta.get("size_in_bytes")
            result["digest"] = digest
            result["expired"] = meta.get("expired")
            result["dest_dir"] = str(out_dir)
            result["dest_exists"] = out_dir.exists()
            result["local_artifact_id"] = (rec or {}).get("artifact_id")
            result["would_replace"] = dest_has_files(out_dir) and not artifact_same_as_local(
                rec, artifact_id, digest
            )
            print(json.dumps(result, ensure_ascii=False, indent=2))
            return 0
        print(f"Downloading artifact {owner}/{repo} #{artifact_id}")
        print(f"Destination root: {dest_root}")
        started = time.perf_counter()
        extra = download_actions_artifact(
            owner, repo, artifact_id, dest_root, args.overwrite, workers, args.dry_run
        )
        result.update(extra)
        result["elapsed_sec"] = round(time.perf_counter() - started, 2)
        print(json.dumps(result, ensure_ascii=False, indent=2))
        return 0

    if parsed["kind"] == "release_asset":
        tag = args.ref or parsed.get("tag") or ""
        name = parsed.get("name") or parsed["remainder"]
        if args.path:
            name = Path(args.path).name
        if not tag or not name:
            raise SystemExit("release asset URL needs a tag and filename")
        dest_file = safe_join(dest_root, name)
        result = {
            "owner": owner,
            "repo": repo,
            "kind": "release_asset",
            "tag": tag,
            "name": name,
            "dest_root": str(dest_root),
            "url": parsed["url"],
            "method": "api.github.com 302 + release-assets Range",
            "workers": workers,
        }
        if args.parse_only:
            meta = release_asset_meta(owner, repo, tag, name)
            asset_id = str(meta.get("id") or "")
            digest = str(meta.get("digest") or "")
            rec = read_release_record(dest_file)
            result["asset_id"] = asset_id
            result["size"] = meta.get("size")
            result["digest"] = digest
            result["tag"] = str(meta.get("_release_tag") or tag)
            result["dest_file"] = str(dest_file)
            result["dest_exists"] = dest_file.is_file()
            result["local_asset_id"] = (rec or {}).get("asset_id")
            result["would_replace"] = dest_file.is_file() and not release_same_as_local(
                rec, asset_id, digest
            )
            print(json.dumps(result, ensure_ascii=False, indent=2))
            return 0
        print(f"Downloading release asset {owner}/{repo}@{tag} {name}")
        print(f"Destination root: {dest_root}")
        started = time.perf_counter()
        extra = download_release_asset(
            owner, repo, tag, name, dest_root, args.overwrite, workers, args.dry_run
        )
        result.update(extra)
        result["elapsed_sec"] = round(time.perf_counter() - started, 2)
        print(json.dumps(result, ensure_ascii=False, indent=2))
        return 0

    ref, path = resolve_target(parsed, args)
    path = path.strip("/")
    kind = inspect_kind(owner, repo, ref, path) if path else "dir"

    result = {
        "owner": owner,
        "repo": repo,
        "ref": ref,
        "path": path,
        "kind": kind if path else "repo",
        "dest_root": str(dest_root),
        "url": parsed["url"],
        "method": "https api.github.com git/blobs keep-alive",
        "workers": workers,
    }

    if args.parse_only:
        print(json.dumps(result, ensure_ascii=False, indent=2))
        return 0

    if not path and not args.allow_repo_root:
        print(json.dumps(result, ensure_ascii=False, indent=2))
        raise SystemExit(
            "URL is the repository root (or a tree with no extra path). "
            "Pass a blob/tree path, --path, or --allow-repo-root."
        )

    if not path:
        dest_root = dest_root / repo
        result["dest_root"] = str(dest_root)
        result["kind"] = "repo"

    print(f"Downloading {owner}/{repo} @ {ref} : {path or '.'}")
    print(f"Destination root: {dest_root}")
    started = time.perf_counter()

    if kind == "file":
        dest = safe_join(dest_root, path)
        if args.dry_run:
            print(f"  would write {dest}")
            result.update({"files": 1, "wrote": 0, "skipped": 0, "bytes": 0, "dry_run": True})
            print(json.dumps(result, ensure_ascii=False, indent=2))
            return 0
        action = download_one_file(owner, repo, ref, path, dest, args.overwrite)
        size = dest.stat().st_size if dest.exists() else 0
        print(f"  {action} {dest} ({size} bytes)")
        result.update(
            {
                "files": 1,
                "wrote": 1 if action == "wrote" else 0,
                "skipped": 1 if action == "skipped" else 0,
                "bytes": size if action == "wrote" else 0,
                "output": str(dest),
                "elapsed_sec": round(time.perf_counter() - started, 2),
            }
        )
        print(json.dumps(result, ensure_ascii=False, indent=2))
        return 0

    blobs, truncated = list_tree_blobs(owner, repo, ref, path)
    if truncated:
        print("recursive tree truncated; walking contents API")
        blobs = walk_contents_blobs(owner, repo, ref, path)
    result["files"] = len(blobs)
    result["truncated"] = truncated

    if args.dry_run:
        for entry in blobs[:50]:
            print(f"  {entry['path']}")
        if len(blobs) > 50:
            print(f"  ... {len(blobs) - 50} more")
        result["dry_run"] = True
        print(json.dumps(result, ensure_ascii=False, indent=2))
        return 0

    wrote, skipped, nbytes, errors = download_dir_via_api(
        owner, repo, dest_root, args.overwrite, blobs, workers
    )
    result.update(
        {
            "wrote": wrote,
            "skipped": skipped,
            "bytes": nbytes,
            "failed": len(errors),
            "elapsed_sec": round(time.perf_counter() - started, 2),
        }
    )
    if errors:
        result["errors"] = errors[:10]
    if path:
        result["output"] = str(safe_join(dest_root, path))
    else:
        result["output"] = str(dest_root)
    print(json.dumps(result, ensure_ascii=False, indent=2))
    if errors:
        raise SystemExit(f"{len(errors)} file(s) failed")
    return 0


if __name__ == "__main__":
    sys.exit(main())
