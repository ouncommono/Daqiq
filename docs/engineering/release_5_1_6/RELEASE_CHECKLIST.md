# Release Checklist — Daqiq v5.1.6

**Target Release:** `v5.1.6`  
**Target Branch:** `release/v5.1.6` (created from `main` at `7efa52752ea02f498259351322b42965b408c831`)  
**Target Repository:** `ouncommono/Daqiq`  
**Current Baseline Version on `main`:** `5.1.4` (`v5.1.4`, published `2026-12-02T16:46:48Z`)

---

## 1. Pre-Release Git & Tag Safety Gates

- [x] Revalidated `main` HEAD (`7efa52752ea02f498259351322b42965b408c831`) and clean working tree.
- [x] Verified `release/v5.1.6` did not previously exist locally or on `origin`.
- [x] Verified `v5.1.6` tag and GitHub Release do not exist on `origin`.
- [x] Checked out `release/v5.1.6` from verified `main` commit (`7efa52752ea02f498259351322b42965b408c831`); never implement directly on `main`.
- [x] All implementation phases and post-change gap-free source-review gates passed before pushing or opening PR (`2026-12-16`).
- [ ] Zero uncommitted secrets, private keys, tokens, `.db` files, `app_config.json`, `build_license_config.local.json`, or `dist/` artifacts in git status (verified before Prompt 8 push).
- [ ] Never force-push, force-update a ref, overwrite an existing tag, merge the PR, or enable auto-merge.

## 2. Version & Metadata Synchronization

- [x] `VERSION` updated to `5.1.6` (single source of truth).
- [x] Runtime fallbacks synchronized to `5.1.6` (`main.py`, `database.py`, `licensing/*`, `tools/license_key_tool.py`, `scripts/*`, `.github/workflows/ci.yml`, `troubleshooter/win_ui.py`; `SCHEMA_VERSION = 516` kept independent).
- [x] `README.md`, `THIRD_PARTY_LICENSES.md`, `docs/LICENSE_PROTOCOL_V1.md`, and `CHANGELOG.md` (`5.1.6` section added without unexecuted test claims) updated to reflect `5.1.6` behavior accurately.
- [x] `scripts/build_nuitka.py` explicitly bundles `tzdata` (`--include-package=tzdata`, `--include-package-data=tzdata`) and `scripts/verify_nuitka_build.py` checks `zoneinfo/.../Tehran` in standalone mode.
- [x] **Prompt F CI-Blocker Fixes Verified Static:** `.github/workflows/ci.yml` icon check aligned with `scripts/build_nuitka.py:92`, secret grep anchored via `-e` to PEM private-key header regex (built dynamically from split parts; verified `GREP_EXIT=1`), and `publish-release` validates tag equals `v${APP_VERSION}`.

## 3. Build Dependencies & GitHub Actions Verification

| Dependency / Action | Configured Ref | Verified Latest Stable (2026-12-11) | Policy Decision |
|---|---|---|---|
| `actions/checkout` | `@v7` | `v7.0.1` (`@v7` major) | Keep `@v7` (latest stable major) |
| `actions/setup-python` | `@v7` | `v7.1.0` (`@v7` major) | Keep `@v7` (latest stable major) |
| `actions/upload-artifact` | `@v7` | `@v7` major | Keep `@v7` (latest stable major) |
| `actions/download-artifact` | `@v8` | `@v8` major | Keep `@v8` (latest stable major) |
| `nuitka` (`requirements-build.txt`) | `==2.8.10` | `2.8.10` pinned; 4.x exists upstream | Evaluate compatibility carefully; never downgrade `<2.8.10` |

## 4. CI/CD Workflow & Artifact Integrity Gates (`.github/workflows/ci.yml`)

- [ ] `validate-and-test`:
  - [ ] `default_taxonomy.json` structure & existing values preserved unless explicitly required.
  - [ ] Distinct icon check (`assets/daqiq_logo.ico` vs `assets/daqiq_troubleshooter.ico`).
  - [ ] Repository secret/artifact scan clean.
  - [ ] `python -m compileall -q .` passes.
  - [ ] Full `pytest` suite passes under `QT_QPA_PLATFORM=offscreen` (executed in Prompt 8).
- [ ] `build-nuitka-standalone` (Stage A) + `verify_nuitka_build.py --mode standalone` pass.
- [ ] `build-nuitka-onefile` (Stage B) + `verify_nuitka_build.py --mode onefile` pass:
  - [ ] `--print-paths` outer executable resolution verified.
  - [ ] `--smoke-launch-db` create (with/without taxonomy) & existing DB verified with zero crash/fault log output.
  - [ ] End-to-end UI crawl verification passes.
  - [ ] `Daqiq-Troubleshooter.exe` <= 15 MB (zero-Qt) and `--help` / `--dry-run` / `--self-test` pass.
  - [ ] Actual packaged artifacts (`Daqiq_5.1.6.exe`, `Daqiq-Troubleshooter.exe`, `default_taxonomy.json`) scanned for signing secrets/unexpected contents (not just `SHA256SUMS.txt`).
- [ ] `publish-release`:
  - [ ] Every asset listed in `dist/SHA256SUMS.txt` (`Daqiq_5.1.6.exe`, `Daqiq-Troubleshooter.exe`, `default_taxonomy.json`) verified byte-for-byte against `SHA256SUMS.txt`.
  - [ ] PR title/body updated for v5.1.6; PR remains **open** and **not merged** targeting `main`.
  - [ ] Tag `v5.1.6` points to the exact CI-verified candidate commit; official non-prerelease GitHub Release `v5.1.6` published and marked **Latest** without `--clobber` or overwriting existing tags/assets.

## 5. Final Verification Sign-Off

- [ ] Exact candidate commit SHA recorded: `PENDING`
- [ ] Open PR URL & number recorded: `PENDING`
- [ ] CI Run URL & status recorded: `PENDING`
- [ ] Release `v5.1.6` URL, `isPrerelease=false`, `isLatest=true`, and asset SHA-256 checksums verified: `PENDING`
