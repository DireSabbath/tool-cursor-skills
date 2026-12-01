# Windows GitHub partial download notes

## Tools

| Tool | Typical path | Notes |
|------|----------------|-------|
| GitHub CLI | `%LOCALAPPDATA%/portable-dev-tools/gh/bin/gh.exe` or GitHub CLI install dir | Required. Private repos need a logged-in `gh` account |
| Git | `C:/Program Files/Git/cmd/git.exe` | PATH only. Do not clone. |

Before any `gh` command in a new shell:

```powershell
. "$env:USERPROFILE/.cursor/skills/github-partial-download/scripts/ensure-tools.ps1"
```

Or prepend PATH:

```powershell
$env:Path = "$env:LOCALAPPDATA\portable-dev-tools\gh\bin;" + $env:Path
```

Adjust the `gh` directory if you installed GitHub CLI normally. The download script also prepends these paths itself. `ensure-tools.ps1` sets `PYTHONUTF8` / `PYTHONIOENCODING=utf-8`.

## URL shapes

| Input | Meaning |
|-------|---------|
| `https://github.com/owner/repo/blob/<ref>/<path>` | One file |
| `https://github.com/owner/repo/tree/<ref>/<path>` | Directory |
| `https://github.com/owner/repo/raw/<ref>/<path>` | One file |
| `https://raw.githubusercontent.com/owner/repo/<ref>/<path>` | One file |
| `https://github.com/owner/repo` | Whole repo — ask, or `--allow-repo-root` |
| `git@github.com:owner/repo.git` | Repo root — same as above |
| `https://github.com/owner/repo/actions/runs/<run>/artifacts/<id>` | Actions artifact zip |
| `https://github.com/owner/repo/releases/download/<tag>/<file>` | Release asset (one file) |
| `https://github.com/owner/repo/releases/latest/download/<file>` | Latest release asset |

Ignore `#L10` / `#L10-L20`. Reject `pull`, `issues`, generic `/releases` and `/releases/tag/<tag>` (no filename), generic `/actions` (no artifact id), and other non-path pages.

`<ref>` may contain slashes (`feat/foo`). The script tries the longest prefix that `GET /repos/owner/repo/commits/<ref>` accepts.

## Destination

Default dest-root = `%USERPROFILE%\Downloads`. Output = dest-root + repo-relative path.

Whole-repo exception: `%USERPROFILE%\Downloads/{repo}/` so files are not dumped into Downloads root.

Repo files: skip unless `--overwrite`. Resume the same URL without `--overwrite`.

Artifact extract: `%USERPROFILE%\Downloads/{artifact_name}/`. Sidecar `.github-partial-download.json` records `artifact_id` + `digest`. Same digest skips. New id/digest replaces the folder (do not require `--overwrite`). `--overwrite` force-refetches the same digest.

Release asset: `%USERPROFILE%\Downloads/{filename}`. Sidecar `{filename}.github-partial-download.json` records `asset_id` + `digest`. Same digest skips. Rolling tag new id/digest replaces the file. Do not extract.

## How the script fetches

Never `git clone`, sparse-checkout, zipball, or contents raw for binaries. `gh` is only used for `auth token` (and PATH). All GitHub calls are HTTPS to **api.github.com** with keep-alive, one TLS socket per worker thread. Do not spawn `gh.exe` per blob.

1. Resolve ref/path, walk to the subdirectory tree sha, then `GET /repos/o/r/git/trees/{sha}?recursive=1` (subtree only, not the whole repo)
2. Each blob: `GET /repos/o/r/git/blobs/{sha}` with `Accept: application/vnd.github.raw` (default 16 workers, `--workers`, max 32). Blobs < 8 MB keep-alive + identity. Blobs >= 8 MB: dedicated connection (`Connection: close`, `Accept-Encoding: identity`). GitHub ignores `Range` on this endpoint (HTTP 200 + full body) — do not Range `git/blobs`.
3. Single file: contents JSON for sha/size, then the same blob call
4. If the recursive tree is truncated: walk `GET /repos/o/r/contents/...` and still download by blob sha
5. Empty blobs (`size` 0): write an empty file
6. Existing repo files are skipped locally before any blob GET

Retries with backoff on timeout / stream cancel / size mismatch / 429. Skip submodules (`type=commit`).

### Actions artifacts

`gh` token once. `GET /repos/o/r/actions/artifacts/{id}/zip` on **api.github.com** -> 302 to `*.blob.core.windows.net` (SAS; never log). Download with HTTP Range (`bytes=`), 16 workers x 4 MB. TLS to Azure uses **certifi** (Windows store may fail: `unable to get issuer certificate`). Verify artifact `digest` sha256. Extract wrapper zip into `%USERPROFILE%\Downloads/{name}/`, then delete the zip. Inner uploaded zip is left as a file (do not execute). Write `.github-partial-download.json`.

`Range` works on Azure; it is ignored on `git/blobs`. Do not use a single streaming GET for ~150 MB (~0.17 MB/s).

### Release assets

`gh` token once. `GET /repos/o/r/releases/tags/{tag}` (or `/releases/latest`) to resolve filename → `asset_id` + `digest` + `size`. Then `GET /repos/o/r/releases/assets/{id}` with `Accept: application/octet-stream` on **api.github.com** → 302 to `release-assets.githubusercontent.com` (SAS query; never log). Server is `Windows-Azure-Blob/1.0`. Download with the same HTTP Range 16 workers × 4 MB + **certifi**. Verify asset `digest` sha256. Write `%USERPROFILE%\Downloads/{filename}` and sidecar `{filename}.github-partial-download.json`. Do **not** extract. Do not `gh release download`. Do not GET `github.com/releases/download` (443 reset). Rolling tags replace the asset id; resolve by tag + name every time.

Agent wait: ~70 MB often 20-60s (one run **323s**); ~150 MB often 50-100s. Use `block_until_ms` >= 420000.

## Measured timings (anonymized)

Numbers from a Windows machine where `github.com:443` git clone is reset, but `api.github.com` with a logged-in `gh` token works. Do not treat the source tree as public.

### Keep-alive vs `gh.exe` (no 62 MB payload)

A directory of **1582 files**, ~31 MB (mostly PyInstaller `_internal` plus a few large DLLs). Destination kept repo-relative.

| Approach | Result |
|----------|--------|
| Spawn `gh api` per blob, 8 workers | ~476s to 1550 files then stuck on large DLLs. Resume skip of 1580 existing files took ~92s; last 2 blobs wrote (~11.9 MB). |
| HTTPS keep-alive to api.github.com, 16 workers | **1582 files in ~220s** (failed 0). 80 small files (<8 KB) in **4.7s**. Skip 1582 existing in **~3.3s**. |

### Large blob under 16-way concurrency (62 MB gzip)

Same tree; 1582 files, ~90.3 MB including one **~62 MB** gzip (**62118848** bytes).

| Attempt | Result |
|---------|--------|
| 16 workers keep-alive | 1581 wrote; that gzip `IncompleteRead` (~21 MB of 62 MB) |
| Same URL resume, still one-shot GET | size mismatch got=17380780 expected=62118848 |
| Dedicated connection (script: blobs >= 8 MB, close + identity), re-run same URL without `--overwrite` | skip 1581; **wrote 62118848 bytes**, failed 0 (~165s for that file) |

Do not clone/zipball. `Range` on `git/blobs` is ignored. If a large blob FAILs, re-run the same URL; skip existing, retry only the missing file.

`--workers 24` can help many tiny files; huge blobs stay API-bound and must not share a keep-alive socket with the other 15 workers.

### Actions artifact (~150 MB)

A GitHub Actions artifact zip of **150392862** bytes. Redirect host `*.blob.core.windows.net`.

| Approach | Result |
|---------|--------|
| Sequential GET of signed zip | ~0.17 MB/s (~53 MB in ~5 min, aborted) |
| Azure Range 8 workers x 8 MB | **102.6s, 1.4 MB/s**, sha matched |
| Azure Range 16 workers x 4 MB | **46.3s, 3.1 MB/s**, sha matched |
| Same via script + extract | **99.2s** end-to-end; extracted 1 inner zip from the wrapper |
| Later same-name repeats | **83s**, **57s**, **100s** (~150.4-150.6 MB zip) |

### Release asset (~140 MB)

A GitHub Release zip of **146745522** bytes. Redirect host `release-assets.githubusercontent.com` (Azure Blob; Range 206).

| Approach | Result |
|---------|--------|
| Probe HEAD + Range 1 MB | HEAD 200, Range **206**, Accept-Ranges bytes |
| Script Range 16×4MB (35 parts) | **26.69s**, sha matched |
| Same URL, same digest | **skip 0.83s** |

Do not extract. Do not GET `github.com/releases/download`. Rolling tag new `asset_id` replaces the file.

### Same-name artifact replace (~73 MB)

Wrapper zip ~72.86-72.88 MB, extract 82 files. New run/id, same folder name: replace (do not skip).

| elapsed_sec | notes |
|---------|--------|
| 21 | first extract |
| **323** | stalled around 12/18 parts, then finished |
| 28, 33, 34, 52 | later repeats |

Do not background the agent shell at 180s. Wrapper zip may nest `{name}/{name}/`.

## Auth

- Logged-in `gh` covers private repos for that account
- Never ask the user to paste a PAT
- If api.github.com returns 404 on a private URL, run `gh auth login` and retry

## Hard limits

- Never `git clone` / sparse-checkout / zipball (git archive)
- Never `git config`
- Never `git push --force`
- Never delete GitHub repos
- Never change existing remotes
- Never follow non-GitHub hosts except `*.blob.core.windows.net` after artifact zip 302, and `release-assets.githubusercontent.com` / `objects.githubusercontent.com` after release asset 302; never print SAS
