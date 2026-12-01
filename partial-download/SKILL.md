---
name: github-partial-download
description: >-
  Download a file or subdirectory from a GitHub URL without cloning the whole
  repo, using gh api on Windows. Use when the user asks to 下载 GitHub,
  下载仓库一部分, 只下这个目录, 只下这个文件,
  只要 a path, 部分克隆, 部分下载, sparse checkout, paste a
  github.com blob/tree/raw 链接, Actions artifact / 制品,
  releases/download / Release 资源,
  or download part of a repository or a workflow artifact — especially when
  git clone to github.com:443 fails.
---

# Download part of a GitHub repo

Cursor skill for Windows. Uses **gh** (the logged-in account) so private repos work. Default destination: **Downloads** (`%USERPROFILE%\Downloads`), keeping the repo-relative path.

On some networks `git clone` to GitHub on port 443 is reset. Pull files with the logged-in GitHub API instead, using blob SHAs so binaries stay intact.

Do not `git clone`. Do not sparse-checkout. Do not zipball. Download only with [scripts/download_github_path.py](scripts/download_github_path.py).

## Install

Copy this folder to:

```text
%USERPROFILE%\.cursor\skills\github-partial-download\
```

Keep the folder name `github-partial-download` so the paths below match.

## 0. Load tools (every new shell)

```powershell
. "$env:USERPROFILE/.cursor/skills/github-partial-download/scripts/ensure-tools.ps1"
```

Confirm `gh` resolves. Then:

```powershell
gh auth status
```

If not logged in, run `gh auth login` and wait for the browser step. Never ask the user to paste tokens. Public repos still work without login; private repos will 404 until authenticated.

`ensure-tools.ps1` also sets `PYTHONUTF8=1` and `PYTHONIOENCODING=utf-8` so artifact names stay readable in JSON.

Windows PATH notes and URL shapes: [reference.md](reference.md).

## 1. Parse the link

Run the script (`gh auth token`, then api.github.com):

```powershell
python "$env:USERPROFILE/.cursor/skills/github-partial-download/scripts/download_github_path.py" "<url>" --parse-only
```

Supported: `github.com` blob / tree / raw / repo root, `raw.githubusercontent.com`, `git@github.com:owner/repo.git`, **Actions artifacts** `.../actions/runs/<run>/artifacts/<id>`, and **Release assets** `.../releases/download/<tag>/<filename>` (also `.../releases/latest/download/<filename>`). Strip `#L10` line anchors (still download the whole file).

- blob / raw / a file path -> one file at `%USERPROFILE%\Downloads/{path}`
- tree / a directory path -> that directory at `%USERPROFILE%\Downloads/{path}`
- artifact URL -> extract to `%USERPROFILE%\Downloads/{artifact_name}/` (GitHub's wrapper zip; do not execute contents)
- `releases/download/<tag>/<file>` -> one file at `%USERPROFILE%\Downloads/{filename}` (the asset itself; do **not** extract)
- repo root or `tree/<ref>` with no extra path -> **ask** which subdirectory, unless they clearly want the 整个仓库

If the URL is not github.com / raw.githubusercontent.com, stop. Do not follow other hosts, except the **artifact zip 302** to `*.blob.core.windows.net` and the **release asset 302** to `release-assets.githubusercontent.com` / `objects.githubusercontent.com` (never log the SAS query). Generic `/actions` pages without an artifact id, and generic `/releases` or `/releases/tag/<tag>` pages, are rejected.

If the user gives a repo URL plus a path in chat (`只要 src/utils`), pass `--path`.

If they name another existing project folder as dest, work in that folder. Default dest-root is `%USERPROFILE%\Downloads`.

Artifact `--parse-only` also prints `dest_dir`, `dest_exists`, `local_artifact_id`, and `would_replace`. Release `--parse-only` prints `dest_file`, `dest_exists`, `local_asset_id`, `asset_id`, `digest`, and `would_replace`.

## 2. Destination

Default dest-root: `%USERPROFILE%\Downloads`. Keep the path inside the repo:

- `.../blob/main/src/pkg/a.ts` -> `%USERPROFILE%\Downloads/src/pkg/a.ts`
- `.../tree/main/src/pkg` -> `%USERPROFILE%\Downloads/src/pkg/...`
- `.../actions/runs/<run>/artifacts/<id>` -> `%USERPROFILE%\Downloads/<artifact_name>/`
- `.../releases/download/<tag>/app.zip` -> `%USERPROFILE%\Downloads/app.zip`

Do not flatten unless the user said not to keep the path. If they said 放到 `D:\foo` as dest-root, files still go to `D:\foo\src\pkg`.

Create parent directories.

**Repo files:** skip existing files unless the user asked (then `--overwrite`). Resume a failed tree with the **same URL** and no `--overwrite`.

**Artifacts:** a new artifact URL with the same `name` as an existing folder is **not** a skip. The script writes `.github-partial-download.json` after extract. Same `artifact_id` + `digest` -> skip. Different id/digest (or no sidecar) -> replace that folder. Do **not** pass `--overwrite` for a new run of the same artifact name. `--overwrite` only to force re-fetch of the **same** digest.

**Release assets:** write the file (not a folder) plus sidecar `{filename}.github-partial-download.json`. Same `asset_id` + `digest` -> skip. Rolling tag with the same filename but a new id/digest (or no sidecar) -> replace the file. Do **not** pass `--overwrite` for a new asset of the same name. `--overwrite` only to force re-fetch of the **same** digest. Do **not** unzip the downloaded asset.

Wrapper zip may nest `{name}/{name}/` or leave an inner uploaded zip. Do not execute.

Do not write outside dest-root (`..` in paths). Do not leave a `.git` directory.

## 3. Download

```powershell
python "$env:USERPROFILE/.cursor/skills/github-partial-download/scripts/download_github_path.py" "<url>"
```

Optional flags: `--dest <dir>`, `--ref <branch|tag|sha>`, `--path <repo-relative>`, `--overwrite`, `--dry-run`, `--allow-repo-root`, `--workers N`.

Auth is `gh auth token` once. Listing and blob bodies go to `api.github.com` with keep-alive (default 16 workers). Still `GET git/trees` then `git/blobs/{sha}` raw — never clone/zipball. Empty blobs are written as empty files. Existing **repo** files are skipped before any blob GET unless `--overwrite`.

If they want the 整个仓库: `--allow-repo-root` (writes into `%USERPROFILE%\Downloads/{repo}` via the same api.github.com path). Confirm first.

**Actions artifact (proven fast path):** `GET /repos/o/r/actions/artifacts/{id}/zip` on api.github.com returns 302. Download the signed Azure blob with **Range** (default 16 workers x 4 MB). Use **certifi** for that TLS (Windows cert store may fail: unable to get issuer certificate). Verify `digest` sha256. Extract the wrapper zip; delete the zip. Do not `gh run download` as the default (slower, extracts into cwd). Never clone.

**Release asset (same Range path):** resolve tag + filename via `GET /repos/o/r/releases/tags/{tag}` (or `/releases/latest`). Then `GET /repos/o/r/releases/assets/{id}` with `Accept: application/octet-stream` → 302 to `release-assets.githubusercontent.com` (Azure blob behind that host; Range 206 works). Same 16 workers × 4 MB + certifi. Verify asset `digest` sha256. Write the file; do not extract. Do not `gh release download`. Never clone. Do not GET `github.com/releases/download` (443 reset). Asset ids on a rolling tag are replaced — always resolve by tag + filename, never reuse a stale id.

**Agent wait:** ~70 MB artifact typically 20-60s, one stall **323s**. ~150 MB typically 50-100s. Shell `block_until_ms` at least **420000** (7 min). Do not background at 180s.

If the process dies mid-download, or one large blob FAILs (`IncompleteRead` / size mismatch): re-run the **same URL** without `--overwrite`. A ~1582-file tree interrupted at 1550, then the remaining files wrote on resume; a ~62 MB gzip failed under 16-way concurrency, then a dedicated-connection resume wrote the full file (62118848 bytes).

## Proven (do not regress)

- Do **not** spawn `gh.exe` per blob. That was ~2-3x slower (~1582 files: ~8 min and stuck vs ~220s keep-alive).
- Default `--workers 16`. Still slow on many small files: `--workers 24`. Never clone/zipball to "go faster".
- Blobs >= 8 MB: 16-way keep-alive can truncate the stream (a ~62 MB gzip was cut at ~17-21 MB). Use a **dedicated connection** (`Connection: close` + `Accept-Encoding: identity`). Do **not** Range `git/blobs` (GitHub returns HTTP 200 + full body). Do not switch to clone/zipball.
- Artifacts: do **not** stream a ~150 MB zip as one GET (~0.17 MB/s). Use Azure Range 16x4MB (~3.1 MB/s, SHA matched). `git/blobs` Range is ignored; Azure Range is not.
- Release assets: same Range 16x4MB on `release-assets.githubusercontent.com` (do **not** stream; do **not** extract). Rolling tag same filename auto-replaces on new `asset_id`/`digest`. Measured: one ~140 MB zip (**146745522** bytes) in **26.69s**; skip same digest **0.83s**.
- Same-name artifact: auto-replace on new id/digest. Measured repeats in [reference.md](reference.md).

## 4. Report

Return:

- `https://github.com/<owner>/<repo>` @ ref (or artifact id / name, or release tag / asset name)
- path downloaded
- local output directory or file
- wrote / skipped / bytes (and sha256 for artifacts and release assets)
- `replaced` / previous artifact id when a same-name folder was swapped
- `replaced` / previous asset id when a rolling release file was swapped
- anything excluded (submodules, skipped overwrites)

## Hard limits

- Never `git clone` / sparse-checkout / zipball (git archive). Artifact zip is not zipball.
- Never `git config`
- Never force-push or delete GitHub repos
- Never rewrite remotes
- Never download the whole repo when the URL already names a file or subdirectory
- Never follow non-GitHub hosts except `*.blob.core.windows.net` after the artifact zip 302, and `release-assets.githubusercontent.com` / `objects.githubusercontent.com` after the release asset 302; never print the SAS URL
- Never execute downloaded scripts
- Never commit secrets from a download
