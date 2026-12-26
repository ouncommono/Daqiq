# Implementation State — Daqiq v5.1.6

**Last Updated:** `2026-12-25` (**Prompt 8-R3 / Step 4 Complete (Source Runtime + Live NTP `14/14` OK); Compiled Onefile Crawl `PENDING_CI_BUILD`**)  
**Current Branch:** `release/v5.1.6` (tracking `origin/release/v5.1.6`, uncommitted working-tree repairs on top of `8f86f91fc2fd4dc3997c7adc3e9e046cbfb0cd11`)  
**Current HEAD SHA:** `8f86f91fc2fd4dc3997c7adc3e9e046cbfb0cd11` (uncommitted repairs pending commit/push)  
**Current Phase:** **`PROMPT 8-R3 STEP 4: SOURCE RUNTIME & LIVE NTP PASSED — READY FOR STEP 5 (PUSH, CI, COMPILED CRAWL, PR & RELEASE)`**  
**Test Execution Status:** R2 full local Python 3.14.6 suite (`task-5439`, `full_suite_r2.log`): **`389` collected, `389` executed, `387` PASSED, `2` FAILED** (`test_zero_private_keys_tracked_in_git` fixed -> `1 passed in 0.64s`; `test_phase4_settings_save_latency_and_ui_polish` `2.16s` vs `2.0s` under 37m load -> passed standalone in `task-5330` and `task-5353`), **`0` SKIPPED, `2` DeprecationWarnings, ZERO native crashes/shutdown AV**. R3 runtime crawl (`task-5473`): empty DB + populated cross-module E2E flows (`13` tabs, `30` nested subtabs, `34` `fa`/`en` report passes, charts, `light`/`dark`, resize, restricted license, 3× startup/shutdown, `0` lingering NTP threads). R3 live UDP/123 NTP probe (`PROMPT8_NTP_PROBE.md`): **`14/14` OK** on Attempt 1 across all 7 default servers (`-2.10s`..`-2.29s` consensus) + live fallback + offline fallback. Compiled onefile `--ui-crawl` verified in `.github/workflows/ci.yml:263-267` (`PENDING_CI_BUILD` — no local MSVC).

---

## 1. Phase Gate Status (Reclassified Against Live Facts on 2026-12-25)

| Gate / Deliverable | Status | Evidence |
|---|---|---|
| Prompt 0 — Branch, Git Safety & 12 Durable Memory Docs | `DONE` | `release/v5.1.6` branched from `7efa527`; durable docs tracked under `docs/engineering/release_5_1_6/`. |
| Prompt 1 — Complete Forensic Repository Audit (No Code, No Tests) | `DONE` | Historical baseline recorded in `CODEBASE_AUDIT.md`. |
| Prompt 2 — Atomic Requirements (`R0`–`R10`), 10 ADRs, Domain Disambiguation & Sequencing Plan | `DONE` | Documented in `MASTER_REQUIREMENTS.md`, `ARCHITECTURE_DECISIONS.md`, `DOMAIN_RULES.md`, `PRICE_REFERENCE_MATRIX.md`, `DATABASE_CONTRACT.md`, `REQUIREMENTS_TRACEABILITY.md`, `ARCHITECTURE_MAP.md`. |
| Prompt 3 — Settlement, Payment, Cheque, Installment & Ledger Behavior (`R1.1`–`R1.6`) | `PARTIAL / CI_REGRESSION_UNRESOLVED` | Implemented & committed in `8f86f91`; awaiting green full CI PyTest suite (run #431 failed). |
| Prompt 4 — Pricing, Markup/Discount, Ancillary Allocation & Service-Proforma (`R2.1`–`R2.4`, `R3.1`–`R3.2`, `R4.1`) | `PARTIAL / CI_REGRESSION_UNRESOLVED` | Implemented & committed in `8f86f91`; awaiting green full CI PyTest suite. |
| Prompt 5 — Service Layout/Qty, Proforma Reset, Warranty Clear, Calendar Bounds, UTC & NTP (`R4.2`, `R5.1`–`R5.5`, `§5.1`–`§5.6`) | `PARTIAL / CI_REGRESSION_UNRESOLVED` | Implemented & committed in `8f86f91`; run #431 shows failures in `test_v494_features.py` (layout/tooltip/clock) and `test_v496_stability.py`. |
| Stage 4–5 Final Schema Freeze, Date/Time, NTP, Taxonomy, Theme, i18n, Reports/Charts, RBAC, Print/PDF/Word Parity, Security & Licensing (Prompt 6) | `PARTIAL / CI_REGRESSION_UNRESOLVED` | Implemented & committed in `8f86f91`; run #431 failed tests in `test_database_contracts.py` (backup count), `test_ui_smoke.py`, `test_v4100_release.py` (print specs/docx), `test_v4910_release.py` (print/backup), `test_v494_features.py` (licensing/clock/SMBIOS/locks), `test_v495_hotfix.py`, `test_v496_stability.py` (startup crash). |
| Prompt 7 — Comprehensive Post-Change Source Review & CI/Dependency Audit | `DONE (SUPERSEDED BY RUNTIME CI)` | Static source review completed pre-Prompt 8; superseded where runtime CI run #431 found failures. |
| **Prompt 8-R0 — Step 1: Revalidate Remote State & Test Environment** | **`PASSED`** | Verified 2026-12-25: clean tree on `release/v5.1.6` @ `8f86f91fc2fd4dc3997c7adc3e9e046cbfb0cd11` (`+0 -0` vs `origin/release/v5.1.6`), `origin/main` @ `7efa527` (`VERSION=5.1.4`), `VERSION=5.1.6` on release branch, zero open PRs, no `v5.1.6` tag/release (Latest=`v5.1.4`), run #431 exact state recorded, full local env recorded (§4 below). |
| Prompt 8 — Step 2+: Fix CI PyTest Failures & Crash (`Validate and Test`) | `FIXED_LOCAL / AWAITING_CI` | All 20 run #431 failures + abort + 18 `v497`–`v516` failures reconciled (§5 below). Full local suite `task-5314`: `371 passed, 1 failed (2.22s vs 2.0s), 0 skipped, 2 warnings` (standalone `test_phase4_v47` exit `0`, `test_v516_release` 23/23 exit `0`). Shutdown AV mitigated via `main.py` `_update_clock` guard + `tests/conftest.py` widget teardown. |
| Prompt 8 — Windows Nuitka Standalone (Stage A) | `SKIPPED / NOT_RUN` | Skipped in run #431 because `Validate and Test` failed. Local machine lacks MSVC (`vswhere.exe` not found; `cl`/`link`/`nmake` absent from `PATH`), so Windows Nuitka builds must run on GitHub Actions `windows-latest` Python 3.11. |
| Prompt 8 — Windows Nuitka Onefile (Stage B) | `SKIPPED / NOT_RUN` | Skipped in run #431. |
| Prompt 8 — Open Unmerged PR (`release/v5.1.6` -> `main`) | `NOT_CREATED` | `gh pr list --state all --head release/v5.1.6 --base main` returned `[]`; all open PRs returned `[]`. |
| Prompt 8 — Tag `v5.1.6` & Official Latest GitHub Release | `NOT_CREATED` | Tag `refs/tags/v5.1.6` returned HTTP `404`; `gh release view v5.1.6` returned `release not found`. Current Latest release is `v5.1.4` (`2026-12-02T16:46:48Z`). Note: tag `v5.1.5` exists in remote/local tags list (do not touch). |

---

## 4. Prompt 8-R0 (Step 1) Verified Snapshot — 2026-12-25T17:43Z

### 4.1 Local Workspace & Git Identity
- **Working Directory / Repo Root:** `D:\Projects\Antigravity\Daqiq` (`D:/Projects/Antigravity/Daqiq`)
- **Current Branch:** `release/v5.1.6` (NOT `main`)
- **Upstream Tracking Branch:** `origin/release/v5.1.6`
- **Local `HEAD` SHA:** `8f86f91fc2fd4dc3997c7adc3e9e046cbfb0cd11`
- **`git status --porcelain=v2 --branch`:**
  - `# branch.oid 8f86f91fc2fd4dc3997c7adc3e9e046cbfb0cd11`
  - `# branch.head release/v5.1.6`
  - `# branch.upstream origin/release/v5.1.6`
  - `# branch.ab +0 -0`
- **Staged / Unstaged / Untracked Changes:** None (0 files).
- **Ignored Build-Relevant Files:** `.pytest_cache/`, `__pycache__/`, `charts/__pycache__/`, `licensing/__pycache__/`, `scripts/__pycache__/`, `tests/__pycache__/`, `tools/__pycache__/`, `troubleshooter/__pycache__/`, `utils/__pycache__/`, and `app_config.json` (keys only, no secrets: `app_version=5.1.6`, `schema_version=2`, `config_schema_version=2`). No `dist/`, `build/`, `*.db`, `*.pem`, `*.key`, `*.daqlic`, or `build_license_config.local.json` present.
- **Local Branches:** `main` (`7efa527 [origin/main]`), `* release/v5.1.6` (`8f86f91 [origin/release/v5.1.6]`).
- **Remotes:** `origin https://github.com/ouncommono/Daqiq.git` (fetch/push).
- **Tags (`v5*`):** `v5.1.5`, `v5.1.4`, `v5.1.3`, `v5.1.2`, `v5.1.1`, `v5.1.0`, `v5.0.3`, `v5.0.2`, `v5.0.1`, `v5.0.0`. No `v5.1.6` tag locally or remotely.
- **Recent Commits:**
  - `8f86f91` `(HEAD -> release/v5.1.6, origin/release/v5.1.6)` Release v5.1.6: ...
  - `7efa527` `(origin/main, origin/HEAD, main)` Merge pull request #60 from ouncommono/release/v5.1.4
  - `2009133` `(origin/release/v5.1.4)` merge: resolve origin/main into release/v5.1.4 (keep v5.1.4)
  - `505852b` `(tag: v5.1.4)` hotfix: Daqiq v5.1.4
  - `d2593a1` `(tag: v5.1.3, origin/release/v5.1.3)` release: Daqiq v5.1.3
- **Fetch & Ancestry (`git fetch origin --tags --prune`, exit `0`):**
  - `main` = `origin/main` = `7efa52752ea02f498259351322b42965b408c831`
  - `release/v5.1.6` = `origin/release/v5.1.6` = `8f86f91fc2fd4dc3997c7adc3e9e046cbfb0cd11`
  - `origin/main...HEAD`: `0` behind, `1` ahead (`merge-base = 7efa52752ea02f498259351322b42965b408c831`)
  - `origin/release/v5.1.6...HEAD`: `0` behind, `0` ahead (`merge-base = 8f86f91fc2fd4dc3997c7adc3e9e046cbfb0cd11`)
  - Integration needed: None (exact match; clean working tree).

### 4.2 GitHub Remote State (`ouncommono/Daqiq`, public, default branch `main`)
- **`gh` Auth:** Logged in as `ouncommono` (keyring, active, HTTPS; token redacted).
- **`VERSION`:** `origin/main` = `5.1.4`; `HEAD` = `5.1.6`; `origin/release/v5.1.6` = `5.1.6`.
- **PRs (`head=release/v5.1.6`, `base=main`, `--state all`):** `[]` (none).
- **All Open PRs:** `[]` (none).
- **Tag `v5.1.6`:** HTTP `404 Not Found`.
- **Release `v5.1.6`:** `release not found`.
- **Latest Published Release:** `v5.1.4` (`Daqiq v5.1.4`, `isDraft=false`, `isPrerelease=false`, `targetCommitish=main`, published `2026-12-02T16:46:48Z`).
- **Workflow `.github/workflows/ci.yml`:** `483` lines, `21552` bytes, SHA-256 `DF7582FA56079C1F761B52898CDA4DA6D28DF491F3F1D7E17AC14B6223FED20A`; triggers `push` (`main`, `feature/**`, `release/**`, tags `v*`), `pull_request` (`main`), `workflow_dispatch`; actions `actions/checkout@v7`, `actions/setup-python@v7` (`python-version: "3.11"`), `actions/upload-artifact@v7`, `actions/download-artifact@v8`; PyTest cmd `python -m pytest --timeout=120 -v`.
- **All Workflow Runs on `release/v5.1.6`:**
  - **Run #431** (`databaseId=51789117931`, `event=push`, `headSha=8f86f91fc2fd4dc3997c7adc3e9e046cbfb0cd11`, created `2026-12-25T13:01:43Z`, completed `2026-12-25T13:13:20Z`, **`conclusion=failure`**):
    - `Validate and Test` (`160106080332`): **`failure`** — Steps 1–8 `success` (checkout, Python 3.11, deps, taxonomy/icon check, secret scan, `compileall`, hardware fingerprint); Step 9 `Run PyTest test suite` **`failure`** (exit code `1`, `20` `FAILED` lines through `[ 74%]`, then `Fatal Python error: Aborted` / `Windows fatal exception: access violation`).
    - `Build Nuitka Standalone (Stage A)` (`160110705284`): **`skipped`**.
    - `Build Nuitka Onefile (Stage B)` (`160110706591`): **`skipped`**.
    - `Publish Production GitHub Release` (`160110706993`): **`skipped`**.
  - Prior branch runs on repo: `#417` (`main` @ `7efa527`, `success`), `#416`/`#415` (`release/v5.1.4`, `success`), `#414` (`v5.1.4`, `success`).
- **Failed Tests Recorded in Run #431 (20 lines before crash at `[ 74%]`):**
  1. `tests/test_database_contracts.py::test_automatic_backup_keeps_exactly_latest_configured_count`
  2. `tests/test_retail_scenarios_v481.py::test_scenario1_sequential_db_and_isolated_backups`
  3. `tests/test_retail_scenarios_v482.py::test_scenario6_schema_v482_and_full_workflow_regression`
  4. `tests/test_retail_scenarios_v483.py::test_scenario4_schema_v483_and_store_workflow_sweep`
  5. `tests/test_retail_scenarios_v484.py::test_scenario4_schema_v484_and_store_workflow_sweep`
  6. `tests/test_ui_smoke.py::test_main_window_builds_with_empty_database`
  7. `tests/test_v4100_release.py::test_req00_semver_and_additive_upgrade_compatibility`
  8. `tests/test_v4100_release.py::test_req01_all_12_print_specs_a5_default_and_editable_word_docx`
  9. `tests/test_v4910_release.py::test_req01_print_and_backup_subfeatures_backward_compat_and_docs`
  10. `tests/test_v4910_release.py::test_req04_print_buttons_a4_a5_bw_pdf_and_zero_cost_leakage`
  11. `tests/test_v494_features.py::test_multi_anchor_clock_guard_rollback_and_recovery`
  12. `tests/test_v494_features.py::test_license_independent_from_sqlite_database`
  13. `tests/test_v494_features.py::test_sales_batch_tooltip_matches_product_rtl_and_zwnj_label`
  14. `tests/test_v494_features.py::test_clean_daqreq_smbios_type4_and_store_sync`
  15. `tests/test_v494_features.py::test_granular_subfeature_locks_and_startup_tab_selection`
  16. `tests/test_v494_features.py::test_purchase_layout_order_and_purchase_time_and_sales_date`
  17. `tests/test_v495_hotfix.py::test_license_dialog_uses_styled_persian_notices_in_light_and_dark`
  18. `tests/test_v496_stability.py::test_unmocked_startup_new_db_real_event_loop[False]`
  19. `tests/test_v496_stability.py::test_unmocked_startup_new_db_real_event_loop[True]`
  20. `tests/test_v496_stability.py::test_unmocked_startup_existing_v493_schema_and_restricted_license`

### 4.3 Local Test & Build Environment
- **OS:** Microsoft Windows 11 Pro `10.0.26100` Build `26100`, 64-bit (`AMD64`), `8` CPUs
- **Memory / Disk:** Total RAM `11.87 GB` (`6.33 GB` free); `C:` `12.7 GB` free / `106.43 GB` used; `D:` `87.42 GB` free / `378.34 GB` used
- **Safe Env Subset:** `NUMBER_OF_PROCESSORS=8`, `OS=Windows_NT`, `PROCESSOR_ARCHITECTURE=AMD64`, `PYTHONUTF8=1`
- **Python:** Only `Python 3.14.6` installed (`C:\Users\Admin\AppData\Local\Programs\Python\Python314\python.exe`; no local Python 3.11)
- **Compiler / Nuitka Build Readiness:** `vswhere.exe` NOT FOUND; `cl`, `gcc`, `clang`, `link`, `nmake` NOT in `PATH`. Local machine is **NOT** ready for native MSVC/Nuitka Windows release builds (CI `windows-latest` Python 3.11 is required).
- **Pytest Config & Plugins:** No `pytest.ini`/`pyproject.toml`/`setup.cfg`/`tox.ini`; `tests/conftest.py` (`87` lines) active. `pytest==9.2.0`, `pytest-timeout==2.4.0`, `pytest-qt` not installed.
- **Installed Packages vs Requirements:**
  - `requirements.txt`: `PySide6>=6.6.0` (`6.12.0`, Qt `6.12.0`), `jdatetime>=5.0.0` (`6.1.1`), `openpyxl>=3.1.2` (`3.1.5`), `sqlcipher3>=0.6.0` (`0.6.5`, SQLCipher `4.20.0 community`), `pillow>=10.0.0` (`13.0.0`), `cryptography>=41.0.0` (`50.0.2`), `packaging>=23.0`, `hijridate>=2.6.0` (`2.6.0`), `python-docx>=1.1.0` (`1.2.0`), `lxml>=5.0.0` (`6.1.3`), `tzdata>=2024.1` (`2026.6`).
  - `requirements-build.txt`: `nuitka==2.8.10` (`2.8.10`), `ordered-set>=4.1.0` (`4.1.0`), `zstandard>=0.22.0` (`0.25.0`), `pytest>=8.0.0` (`9.2.0`), `pytest-timeout>=2.3.0` (`2.4.0`).
- **Qt Platform Plugins:** `C:/Users/Admin/AppData/Local/Programs/Python/Python314/Lib/site-packages/PySide6/plugins/platforms`: `qdirect2d.dll`, `qminimal.dll`, `qoffscreen.dll`, `qwindows.dll`.

---

## 2. Modified Files & Implemented Scope Through Prompt 7

- `utils/settlement.py`, `database.py`, `utils_and_widgets.py`, `main.py`: Unified component settlement ledger (`settlement_bundles`, `payment_events`), two-choice quick selector + shared `SettlementConfigDialog`, proportional multi-item invoice paid allocation in customer/supplier ledgers (zero N-counting), bounce/recovery history preservation, Upgrades UI/Edit/Serial/Tech restoration, Proforma/Warranty/Form consistency, and `--ui-crawl` headless E2E check.
- `utils/pricing.py`, `exporter.py`, `utils/printing.py`, `charts/native_charts.py`, `utils/i18n.py`, `utils/datetime_format.py`: Authoritative integer-Toman variance & unit-equal/proportional/separate allocation, bilingual RTL/LTR charts/reports/exports/prints, HTML/PDF/DOCX layout parity + leakage probe, immutable UTC + Gregorian business/due dates + timezone snapshots + verified `ntp.iranet.ir` SNTP quorum.
- `licensing/*`, `troubleshooter/*`, `scripts/*`, `tools/*`, `.github/workflows/ci.yml`, `README.md`, `THIRD_PARTY_LICENSES.md`, `docs/LICENSE_PROTOCOL_V1.md`: Synchronized `5.1.6`, hardened `CLOCK-V4` DPAPI & PBKDF2/DPAPI credential store, verified upstream CI Actions (`@v7`/`@v8`) & `nuitka==2.8.10`, enforced full `dist/` binary scan + byte-for-byte `SHA256SUMS.txt` verification + compiled `--ui-crawl` + safe tag/release publishing without `--clobber`.

**Completed Requirement IDs through Prompt 7:**
- `R0.1`–`R0.4`, `R1.1`–`R1.6`, `R2.1`–`R2.4`, `R3.1`–`R3.2`, `R4.1`–`R4.2`, `R5.1`–`R5.5`, `R6.1`–`R6.2`, `R7.1`–`R7.5`, `R8.1`–`R8.4`, `R9.1`–`R9.2`, `R10.1` (code/build/docs); `R10.2`–`R10.3` prepared in `ci.yml` pending Prompt 8 tests & live CI execution.

**Verification Performed (Prompt 7 Final Gate):**
- `python -m py_compile` + `ast.parse` + `symtable` + static SQL `?`-placeholder bind count check (`verify_prompt7.py ast`) across all `35` non-test `.py` files (`109` total non-ignored workspace files, `43` tracked `tests/` files unread) -> `compile_errs=0 ast_errs=0 sql_literal_mismatches=0`.
- Static anti-pattern `batch_search` across non-test code -> `0` matches for `migrate_database_datetime`, `localtime`, `gb_security`, `\bsb\.party_id\b|settlement_bundles\.party_id`, and `0` stale runtime version strings (`4.1.0`/`4.8.4`/`4.9.0`/`5.0.1`/`5.1.4`) outside historical `CHANGELOG.md` and `ordered-set>=4.1.0`.
- `python -m troubleshooter.app --self-test` -> `DAQIQ_TROUBLESHOOTER_SELF_TEST_OK`.
- `QT_QPA_PLATFORM=offscreen python main.py --ui-crawl` -> `DAQIQ_UI_CRAWL_OK: tabs=13 reports=20`.
- End-to-end DB + domain invariant probe (`verify_prompt7.py probe`: `CHOICE_*`, `EVENT_*`, `evaluate_due_timing` 3-day grace, `allocate_extra_cost` unit-equal/proportional/separate conservation, `add_purchase_invoice` equal & `separate`, cheque pending->bounce->`recover_bounced_check` with `overpaid_credit`, `pay_installment` excess `overpayment_credit`, mixed proforma + `append_services_to_proforma` + `convert_proforma_to_sale`, partial `delete_sale` bundle sync, live NTP UDP/123 quorum sync) -> `DOMAIN_PROBE_OK=True`.

---

## 3. Next Exact Action

1. Commit & push Prompt 8-R1 repairs on `release/v5.1.6` (after user confirmation / advancing to Step 3), supervise GitHub Actions Windows Python 3.11 CI (`validate-and-test`, `build-nuitka-standalone`, `build-nuitka-onefile`, `publish-release`), verify open unmerged PR to `main`, and publish/verify official Latest Release `v5.1.6`.

---

## 5. Prompt 8-R1 (Step 2) Forensic Reconciliation Record — 2026-12-25

### 5.1 Production Defects Found & Repaired (Uncommitted on `release/v5.1.6`)
1. **Cross-module DPAPI `ctypes` ABI collision (`PRODUCTION_REGRESSION`, root cause of all 8 CI-only `v494`/`v496` failures + native abort in run #431):**
   - `database.py` (`SecureCredentialStore._dpapi_protect` / `_dpapi_unprotect`) defined a fresh local `DATA_BLOB` class per call and mutated process-global `crypt32.CryptProtectData.argtypes` / `CryptUnprotectData.argtypes`.
   - `licensing/license_store.py` used a separate `_DATA_BLOB` and lacked `.argtypes`/`.restype` on `CryptProtectData`, `CryptUnprotectData`, and `kernel32.LocalFree` (truncating 64-bit pointers on Windows).
   - **Fix:** Replaced shared DLL mutations in both modules with private `ctypes.WINFUNCTYPE` prototypes using `ctypes.c_void_p`. Verified `DPAPI_INTERLEAVED_ROUNDTRIP_OK=True` and zero sequential crashes.
2. **Same-second automatic backup retention sort bug (`PRODUCTION_REGRESSION`):**
   - `database.py:_automatic_backup_entries` sorted lexicographically, putting `_10.db` before `_02.db`.
   - **Fix:** Captured optional numeric suffix `(\d+)?` and sorted by `(st_mtime_ns, stamp_key, int(suffix or 0), entry.name)`.
3. **Missing `<w:rtl w:val="0"/>` on LTR DOCX runs (`PRODUCTION_REGRESSION`):**
   - `utils/printing.py:_format_doc_run` emitted `<w:rtl w:val="1"/>` only when `is_rtl=True`, omitting `w:val="0"` for LTR runs.
   - **Fix:** Always emit explicit `<w:rtl w:val="0"/>` when `is_rtl=False`.
4. **Ancillary-cost double-counting in print specs (`PRODUCTION_REGRESSION`):**
   - `utils/printing.py` (`build_sales_invoice_spec`, `build_proforma_invoice_spec`, `build_service_or_upgrade_spec`) emitted `"هزینه جانبی فاکتور"` even when `hdr_extra_cost_mode` / `extra_cost_mode` was `"proportional"` or `"equal"`, diverging from `build_purchase_voucher_spec`.
   - **Fix:** Excluded `proportional`/`equal` header (and service row) costs from separate summary lines.
5. **Per-item tooltips missing on ancillary-cost mode dropdown (`PRODUCTION_REGRESSION`):**
   - `main.py:_build_extra_cost_control` populated only a combined tooltip instead of per-item `Qt.ToolTipRole`.
   - **Fix:** Set `Qt.ToolTipRole` on each option in addition to the combined tooltip.
6. **`default_print_filename()` runtime `AttributeError` crashes (`PRODUCTION_REGRESSION`):**
   - `utils/printing.py:284-288` called nonexistent `datetime_format.normalize_calendar` and `datetime_format.format_datetime_for_display(..., include_seconds=True)`.
   - **Fix:** Used `CALENDAR_LOOKUP.get(...)` and `format_timestamp_for_display(...)` with second-precision suffix.
7. **Phantom installment payment & redundant mixed label in `SettlementConfigDialog` (`PRODUCTION_REGRESSION`):**
   - `utils_and_widgets.py:SettlementConfigDialog.__init__` defaulted `first_installment_paid=True`, silently marking installment #1 paid on top of `down_payment` (inflating `2,000,000` to `4,000,000`).
   - `SettlementConfigDialog.get_result()` emitted `"ترکیبی (ترکیبی)"` and omitted derived `split_breakdown`.
   - **Fix:** Changed default `first_installment_paid=False`, listed constituent method labels (e.g. `"ترکیبی (نقدی + چکی + اقساطی)"`), and added derived `split_breakdown`.
8. **`normalize_settlement_status_label` fallthrough on suffixed statuses (`PRODUCTION_REGRESSION`):**
   - `utils/settlement.py:430-435` returned `PROGRESS_SETTLED` when `total == 0` for suffixed strings such as `"تسویه نشده (چکی)"` or `"تسویه ناقص (نقدی)"`.
   - **Fix:** Added substring checks matching line 374 (`"تسویهنشده"`, `"تسویهناقص"`, `"تسویهجزئی"`).
9. **Closing-window timer guard (`PRODUCTION_REGRESSION` / shutdown hygiene):**
   - `main.py:closeEvent` / `_update_clock` lacked `_is_closing` and `qt_is_valid` guards against delayed `QTimer.singleShot(1400, self._update_clock)` callbacks.
   - **Fix:** Set `self._is_closing = True` in `closeEvent` and guarded `_update_clock`.

### 5.2 Test Contracts & Harness Updates (20 Files, Zero Tests Deleted, Zero Security Weakened)
- `tests/conftest.py`: added session-end teardown closing/deleting lingering Qt top-level widgets + `gc.collect()`.
- `tests/test_database_contracts.py`: mocked `datetime_format.now_utc` and verified 12-backup same-second numeric-suffix retention.
- `tests/test_retail_scenarios_v481.py`: seeded real admin employee in Scenario 1; wrapped `SecureCredentialStore.set_vault_path` in `try/finally` in Scenarios 4 & 5.
- `tests/test_retail_scenarios_v482.py`, `v483.py`, `v484.py`: updated `PRAGMA user_version == 516` and consolidated `extra_cost_share` (`side_cost == 0`).
- `tests/test_ui_smoke.py`: updated Jalali lower bound to `1390/01/01`.
- `tests/test_v4100_release.py`: verified safe `IncompatibleDatabaseError` refusal + byte-for-byte preservation for legacy `484` DB and A5 `8.5pt` / A4 `9.0pt`.
- `tests/test_v4910_release.py`: accepted `v5.1.6` doc ref and stripped HTML tags around `<bdo dir='ltr'>` tokens.
- `tests/test_v494_features.py`: asserted canonical UTC storage + Jalali `Asia/Tehran` display rendering.
- `tests/test_v495_hotfix.py`: asserted glass gradient stops on `noticePrimaryBtn` / `noticeDangerBtn`.
- `tests/test_v499_release.py`: verified allowlist preservation (`4.9.8/cache.bin` kept, `logs/daqiq_crash.log` removed) and active-DB deletion with `backup_dir` set to `db_dir/ManualBackups` while `manual_bk_in_db_dir` in `db_dir` stays protected via `is_backup_filename()`.
- `tests/test_v500_release.py`: imported `QPushButton`, asserted canonical `inv_b` (`PINV-...`), Gregorian `2026-04-30`, 4-tab customer ledger, and partner-safe exclusion of `settlement_subtype` / `check_due_date`.
- `tests/test_v501_release.py`: verified `SettlementConfigDialog.chk_first_paid`, partner-safe `batch_code` label, and `<bdo dir='ltr'>` stripped HTML `"ThinkPad T14"`.
- `tests/test_v502_release.py`: canonical `"تسویه شده"`, HTML width quotes, `#efefef` header fill, excluded `hoverSidebarItem` from redundant tooltip check.
- `tests/test_v503_release.py`: canonical `"تسویه ناقص"` on installment sale, `SettlementConfigDialog.sp_inst_count == 4`.
- `tests/test_v510_release.py`: removed dangling `upgraded.close()` and asserted legacy DB bytes unchanged; canonical `"تسویه نشده (اقساطی)"` / `"تسویه ناقص (...)"`; `purchase_invoice_code` lookup; `_pf_extra_outer` grid check; `"تسویه شده"` / `"تسویه ناقص"` conversion statuses.
- `tests/test_v511_release.py`: `purchase_invoice_code` lookups, waterfall `9.5M / 11M` progress (`تسویه ناقص` / `تسویه نشده`), `allow_excess_credit=True` verifying `overpaid_credit == 500_000` / `100_000`, `sale_paid_wrap` grid position, RTL `text-align: right;`, separate discount/markup columns, and suffixed subtype check.
- `tests/test_v512_release.py`: updated only `batches.updated_at` (respecting immutable `trg_batches_created_at_immutable`).
- `tests/test_v514_release.py`: updated to unified `SettlementConfigDialog` component composer API (`pr_chk_amt`, `_add_check_component`, `_add_cash_component`, `_add_installment_component`) confirming pending cheque is NOT finalized paid cash (`paid_amount == 3_000_000`).

### 5.3 Execution Evidence & Artifacts
- **Preserved CI Run #431 log:** `C:\Users\Admin\.gemini\antigravity\brain\afef02d5-3029-4643-82fe-ede4f911bc27\scratch\run_431_job_160106080332.log` (`372` collected: `227` passed, `20` failed, `1` aborted, `124` unreached).
- **Isolated 21-test reproduction:** `...\scratch\isolated_r1\summary.json` (`10` passed in isolation, `11` failed).
- **Targeted `v497`–`v516` run (`task-5118`):** `73` passed, `18` failed, `0` crashes (`423.07s`).
- **Full `372`-test local suite (`task-5314`):** `...\scratch\full_suite_r1.log` — **`371` PASSED, `1` FAILED (`test_phase4_settings_save_latency_and_ui_polish`: `2.22s` vs `2.0s`), `0` SKIPPED, `2` DeprecationWarnings (`2245.67s`)**, exit code `3` (shutdown AV `<no Python frame>` after summary).
- **Standalone re-runs post-`task-5314`:** `test_phase4_settings_save_latency_and_ui_polish` (`task-5330`): `1 passed`, exit `0`; `tests/test_v516_release.py` (`task-5340`): `23 passed`, exit `0`; combined teardown verification (`test_phase4_v47.py` + `test_v496_stability.py` + `test_v516_release.py`, `task-5353`): `32 passed in 135.25s`, `VERIFY_EXIT=0`, zero warnings/crashes.
- **Pre-commit secret scan:** PEM private-key header `git grep` scan (excluding `tests/`) -> exit `1` (zero matches).
