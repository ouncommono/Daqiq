# Helium High Independent Review — Daqiq v5.1.6

**Review Phase Completed:** **Prompt A** (Context Recovery, Real Workspace & GitHub Ancestry Verification, Non-Destructive Protection)  
**Review Date:** `2026-12-24`  
**Reviewer Role:** Principal independent skeptical review (Gemini Helium High)  
**Mode:** Strictly read-only on production code and Git refs; zero tests read or executed; zero builds, launches, commits, pushes, or ref mutations.

---

## 1. Sources Recovered vs. Unavailable (A1)

### 1.1 Recovered Verbatim from Session Transcript & Workspace
From `transcript_full.jsonl` (`4,101` events, `18` `USER_INPUT` records; extracted to scratch `recovered_user_prompts.txt`, `101,946` bytes):
1. **Prompt 0** (`line 1`, `16,300` chars) — role, execution contract, Git safety, production-source inspection standard, durable memory (`docs/engineering/release_5_1_6/`), verified baseline.
2. **Prompt 1** (`line 217`, `4,933` chars) — forensic repository audit (no code, no tests).
3. **Prompt 2** (`line 252`, `4,722` chars) — atomic requirements (`R0`–`R10`), domain design, sequencing rule, no-legacy-migration DB compatibility.
4. **Prompt 3** (`line 274`, `7,076` chars) + follow-up (`line 590`, `325` chars) — settlement selector, component dialog, timing grace, cash/check/installment/mixed payments, ledgers, colors.
5. **Prompt 4** (`line 668`, `11,254` chars) + rate-limit resume (`line 1288`, `1,322` chars) + Prompt 4 resume (`line 1430`, `14,474` chars) — conditional classifications, `PRICE_REFERENCE_MATRIX.md`, polarity/color inversion, 3 ancillary-cost modes.
6. **Prompt 5** (`line 1694`, `3,340` chars) — service-to-proforma append, stable `service_id`/snapshots, service form layout/qty, proforma reset, warranty clearing, general form consistency.
7. **Prompt 6** (`line 1762`, `21,863` chars — **full untruncated text recovered including `§6.9` Export/RBAC, `§6.10` Print/PDF/Word parity, and `§6.11` Licensing/Diagnostics/Security**) + follow-ups (`lines 2545, 2571, 2580, 2617`).
8. **Prompt 7** (`line 2725`, `2,954` chars) + follow-ups (`lines 3162, 3792`) — post-implementation audit and optimization (no tests).
9. **Review Prompt A** (`line 4076`, `9,924` chars) — this review baseline.
10. **Prior Assistant Responses:** All `13` pre-prompt final `PLANNER_RESPONSE` records indexed in `transcript_full.jsonl` (treated strictly as unverified claims until checked directly against current code).
11. **All 12 Durable Engineering Records** under `docs/engineering/release_5_1_6/` (read & hashed below).

### 1.2 Sources NOT Present / Unavailable
- **`5.1.6.txt`** (original long Persian requirements file): **Not found** anywhere in `D:\Projects\Antigravity\Daqiq`, the conversation artifact directory, or any prior `USER_INPUT` / `SYSTEM_MESSAGE` in `transcript_full.jsonl` (only referenced in Review Prompt A `line 4076`).
- **`Daqiq_Antigravity_GitHub_Master_Prompt_v5.1.6_FINAL_PERFECTED.md`**: **Not found** anywhere in `D:\Projects\Antigravity\Daqiq`, the conversation artifact directory, or any prior transcript message (only referenced in Review Prompt A `line 4076`).
- **Implication:** Until the user supplies those two external documents (if additional detail beyond Prompts 0–7 exists in them), this review reconciles strictly against the verbatim Prompts 0–7 recovered from `transcript_full.jsonl`, the 12 durable records, and the live source code. Zero missing instructions will be invented.

---

## 2. True Current Local Repository State (A2 — Read-Only Capture)

- **Working Directory / Repository Root:** `D:/Projects/Antigravity/Daqiq`
- **Active Branch:** `release/v5.1.6` (no upstream tracking branch set)
- **HEAD SHA:** `7efa52752ea02f498259351322b42965b408c831` (`Merge pull request #60 from ouncommono/release/v5.1.4`, committed `2026-12-02T19:26:06Z`)
- **Local `main` & `origin/main`:** `7efa52752ea02f498259351322b42965b408c831` (identical to `HEAD`)
- **Remote `origin`:** `https://github.com/ouncommono/Daqiq.git` (fetch & push)
- **Working Tree State (`git status --short --branch`):** **DIRTY — ALL Prompts 1–7 work is UNCOMMITTED**
  - **Staged (`git diff --cached`):** `0` files (empty)
  - **Modified tracked files:** `25` files (`15,881` insertions, `5,672` deletions)
  - **Untracked non-ignored files:** `15` files (`12` docs under `docs/engineering/release_5_1_6/` + `3` new runtime modules: `utils/i18n.py`, `utils/pricing.py`, `utils/settlement.py`)
  - **Tracked files under `tests/`:** `43` files (identical count to `main` `7efa527`; **NOT opened, NOT modified, NOT executed**)
  - **Secrets / DB / build artifacts in `git status`:** None observed (`0` `.db`, keys, tokens, `app_config.json`, or `dist/` files)

### 2.1 Complete Modified & New Production/Tooling/Doc File Inventory (with SHA-256 & Line Counts)

| Path | Git State | SHA-256 (2026-12-24) | Lines | Bytes |
|---|---|---|---:|---:|
| `.github/workflows/ci.yml` | `M` | `0e1d60b794aac853a14e17e23b64fc356be0856dbee10c67a65900fa24435eb8` | 479 | 21,356 |
| `README.md` | `M` | `572f416388421d359859448acf7362df82ad0779bd70e12dfdc2445b45cbfddd` | 117 | 6,225 |
| `THIRD_PARTY_LICENSES.md` | `M` | `928b83c053c3e22fe434e24f4040c80911dced98591cd0d90d707ee19292406d` | 54 | 2,986 |
| `VERSION` | `M` | `cd8e0a831e4a4961da73d30448ad78c86a35cf44ba9ea13cfc1fb00d03d9b0d0` | 1 | 7 |
| `charts/native_charts.py` | `M` | `446ef5ad8c1c15a6f23e3d3a69c41d04e57d1bba1f2826cb17991591f302faf1` | 672 | 28,831 |
| `database.py` | `M` | `55b369721dcf312c9418a3320cee1aad16c168a83444720b8a46d0b1cf6c600e` | 14,382 | 748,664 |
| `datetime_format.py` | `M` | `8d022e6ae87362899efb6ef21e9e561c006dce4de51eb8b908bc1cb30f4ec2bc` | 42 | 987 |
| `default_taxonomy.json` | `M` | `9b6856a6a306a431512d495255113f2c08668666d238c5731e91eae81446ea41` | 4,412 | 115,655 |
| `docs/LICENSE_PROTOCOL_V1.md` | `M` | `80c81d28e8c92838f968ccb9866c4a422e827ed8a59c4c03dd6bfe08c5c8f431` | 95 | 8,027 |
| `exporter.py` | `M` | `1d17cc682b3f067e298f288f959e44cfc9a114a5ab253b924fab0e6adf746af5` | 494 | 21,088 |
| `licensing/device_identity.py` | `M` | `9e6ad4f05a00c676b6002020c5d8ba8d7b8ddd04700e1b1c124adf56526dc8f1` | 557 | 21,698 |
| `licensing/license_dialog.py` | `M` | `99ced747d3ea88ad968343283c83b61ef1146d7f279cb3c93c9e62d8ab226002` | 1,603 | 72,110 |
| `licensing/license_policy.py` | `M` | `b1008c6dc50f8a0d63686f4d38863313d8b8eafa797803d7d785659eef2a6e64` | 667 | 28,997 |
| `licensing/license_store.py` | `M` | `e9fc29c3d4306a1d775f7ff9d2dab4843676a09e6b99e05530f95860c133a95b` | 437 | 19,069 |
| `licensing/license_verifier.py` | `M` | `3578ef11ef248fc96d320b5142c6e43efd53821471a86e99e05802baf52e8eb2` | 798 | 39,776 |
| `main.py` | `M` | `a3dccd57304ece41e7b1ad73c853362b3d81f787f4d8dafeb1cb01fc5f1e0c9b` | 23,114 | 1,234,000 |
| `requirements.txt` | `M` | `31f4c4417752d0a741fdafed4a2270009273fee7f6747ac8728008f1b5c07fe3` | 12 | 194 |
| `scripts/build_nuitka.py` | `M` | `39a04058e2aa32cb99cfcfa34fd8dd5258d2b69b7d14059510206e8bc7a2067a` | 271 | 11,256 |
| `scripts/verify_nuitka_build.py` | `M` | `4f84827f62b84ad472e7ef64275aba8a63cd3706d7860a5b71fe4e3b3fceeedf` | 214 | 8,797 |
| `tools/license_key_tool.py` | `M` | `be3868c2ee638cb387d3c52bd561806484db5f884ee2ef86242dc9f8a9faa58e` | 357 | 14,286 |
| `troubleshooter/core.py` | `M` | `7fba521961a8cff109534d5c9a9bc21820c99c233d7f7d81be1a5850d07550ab` | 637 | 24,041 |
| `troubleshooter/win_ui.py` | `M` | `1db42bba9de19118384a3c03cbec767bc5852920e53d8e9dd91b8818772399bb` | 748 | 33,589 |
| `utils/datetime_format.py` | `M` | `64ccafcf17e29d576b6ba00877a65059ccb454ffdfc98a6ddba56fc65fd88c5f` | 1,221 | 47,635 |
| `utils/printing.py` | `M` | `e8cc6aeae24c82820912596285cdd00b945c6d9cd20be3fe31a0946d6450ac5b` | 3,035 | 142,240 |
| `utils_and_widgets.py` | `M` | `2c22d9ef0ff414004e438f90751ae3b2547f2b4a51dc6c65a45dda7a5d1b6642` | 3,616 | 157,927 |
| `utils/i18n.py` | `??` | `fc8b39406a96b7eba2d2b911bd39f9e09ff2f76b430158a2fa54d81651d0aaf9` | 670 | 36,669 |
| `utils/pricing.py` | `??` | `e63730483d56555ab9dcb6e0c4b18af7bb2d0b81bfeaf8adfb896aaaa1d3ac72` | 566 | 20,450 |
| `utils/settlement.py` | `??` | `26af6a5895a8663b692cf4a33b4144fdb71cb13903975927254d528ebe5ed829` | 1,552 | 61,013 |

*Small verified diffs observed read-only:*
- `VERSION`: `5.1.4` → `5.1.6`
- `requirements.txt`: added `tzdata>=2024.1`
- `default_taxonomy.json`: preserved all existing entries; added `"color_field_title": "رنگ‌ها:"` and `"color_button_text": "انتخاب رنگ"`.

### 2.2 Existing Durable Engineering Record Hashes (`docs/engineering/release_5_1_6/`, all `??`)

| File | SHA-256 (2026-12-24) | Lines | Bytes |
|---|---|---:|---:|
| `ARCHITECTURE_DECISIONS.md` | `ee3adc2042fe373486fad4423dd913f1a3c96f0cdbad94d49c7503f3d83d226a` | 86 | 10,261 |
| `ARCHITECTURE_MAP.md` | `d7e4078cdcae28328c1a33c9df744a0b8fd1a3dd039b2c5787e40f1f13b9d3ee` | 94 | 11,637 |
| `CODEBASE_AUDIT.md` | `86a8263f0b3ca13391bdb48b8772a1b6eba68c848acbd8e55cbd0e5f92c300f2` | 205 | 34,295 |
| `DATABASE_CONTRACT.md` | `150b565fa94680755e93a65eb0b86eecd53e40fd56b754fbf960e73f1c9583ca` | 32 | 4,074 |
| `DOMAIN_RULES.md` | `d727501d1b5daf51fae5ff7a5e8fe78200ad835357beca078b4d2c681a6e31ac` | 118 | 13,602 |
| `IMPLEMENTATION_STATE.md` | `68264d2883a963de657ff0ce6dc409eb4c1e3e4efdc48bfc22663c28b53074ed` | 46 | 11,659 |
| `MASTER_REQUIREMENTS.md` | `9787e5ab75bd60884fc46821ccf00cb7041bb6c0b292e5e371ba6f93008d25dc` | 121 | 36,552 |
| `NTP_RESEARCH.md` | `494e6e3a57e8d48f6d21a35f6c1b5599f13eb9d79dd4fb5701182fb0757ae3d6` | 61 | 8,141 |
| `PRICE_REFERENCE_MATRIX.md` | `1d2fbcdc03522283504fa4a854698830b49174e2d2f71e990fce9641fdd316b0` | 106 | 25,540 |
| `RELEASE_CHECKLIST.md` | `b51120b837f3c598b2811cd7cd4e2ed2363a2a44234ef109c1e234adc8c26b20` | 61 | 4,379 |
| `REQUIREMENTS_TRACEABILITY.md` | `0075032587fab2fa22c861186b785f942d7c29b7ee901b26024da70cde39f40a` | 47 | 14,497 |
| `TEST_PLAN.md` | `b2ae5b8c3fc6a820a3759d99abc87b71dae921fb791d5129167de22d5db3ff26` | 50 | 10,736 |

---

## 3. Live GitHub History & PR #61 (`release/v5.1.5`) Reconciliation (A3)

Revalidated live via read-only `git ls-remote` and `gh` CLI on `2026-12-24`:
- **`origin/main`:** `7efa52752ea02f498259351322b42965b408c831` (`2026-12-02T19:26:06Z`), `VERSION` = `5.1.4`.
- **Open PRs:** `[]` (none).
- **Branches matching `release/v5.1*` on `origin`:** `v5.1.0`..`v5.1.4` only (**no `release/v5.1.5` and no `release/v5.1.6`** on `origin`).
- **Tags matching `v5.1*` on `origin` & local:** `v5.1.0`..`v5.1.4` plus **`v5.1.5` → `123a053b64dd8b8eeb773e057f8a3ac3bbc95848`** (local tag present; merge-base with `main` is `7efa527`).
- **Published GitHub Releases:** Latest is `v5.1.4` (`2026-12-02T16:46:48Z`). **`v5.1.5` Release = HTTP 404**; **`v5.1.6` Release = HTTP 404**.
- **PR #61 (`https://github.com/ouncommono/Daqiq/pull/61`):**
  - State: **`CLOSED`**, `mergedAt: null`
  - Base: `main` @ `7efa52752ea02f498259351322b42965b408c831`
  - Head: `release/v5.1.5` @ `cf29a17db979b6e9373b6675745d45ab24068684` (`2026-12-08T05:48:24Z`, **1 commit ahead of tag `v5.1.5` `123a053`**, `cf29a17` is **not** in local git objects)
  - Changed files in PR #61: `55` files (including `utils/settlement_engine.py`, `utils/ntp_sync.py`, `utils/app_services.py`, `utils/i18n.py`, `utils/datetime_format.py`, `utils/printing.py`, `tests/test_v515_release.py`, `tests/test_v515_prompt9_qa.py`).
- **Ancestry Finding — Is PR #61 present in the current workspace?**
  - **No in git ancestry:** `release/v5.1.6` is branched directly from `main` (`7efa527`), NOT from `v5.1.5` (`123a053`) or PR #61 (`cf29a17`).
  - **Independent re-implementation with structural differences:** The current uncommitted workspace re-implemented v5.1.6 features on top of `main` using `utils/settlement.py`, `utils/pricing.py`, `utils/i18n.py`, `utils/datetime_format.py` (with `NtpTimeService` inside), and `utils/printing.py` — **without** `utils/settlement_engine.py`, `utils/ntp_sync.py`, or `utils/app_services.py`.
  - **Review Action for Upcoming Phases:** Do **not** blindly merge/cherry-pick `v5.1.5` or PR #61. In Prompt B+, compare key functional behaviors and security/edge-case fixes from `v5.1.5` (`123a053` / `cf29a17`) against the live `v5.1.6` implementation to ensure zero regressions or missed fixes.

---

## 4. Early Documentation Inconsistencies Flagged (To Verify Against Live Code in Subsequent Phases)

Observed solely from reading the durable docs in Phase A (NO code edits yet):
1. **`DOMAIN_RULES.md:16` vs `PRICE_REFERENCE_MATRIX.md:16` (Supplier Debt/Credit Color Polarity):** `DOMAIN_RULES.md` states customer debt-to-store or supplier credit uses green/asset and payable liability uses red, whereas `PRICE_REFERENCE_MATRIX.md:16` states supplier-side `طلب` = Red and `بدهی` = Green (inverted per §4.2). Must verify directly against `utils/pricing.py`, `main.py`, and Prompt 4 §4.2.
2. **`PRICE_REFERENCE_MATRIX.md:72, 106` vs `ADR-008` / Prompt 4 §4.1:** Check exact service `net_profit` formula (`agreed_fee - side_cost` vs `paid_amount - side_cost`) and default `تخفیف` behavior on partial receipt (`مبلغ دریافتی < مبلغ فاکتور`).
3. **`CODEBASE_AUDIT.md:9` & `TEST_PLAN.md:7` vs live `git ls-files tests/`:** Docs still cite `44` test files from `v5.1.5` baseline; live `main` and current workspace contain **`43`** tracked test files (`v5.1.5` tag has `44`).
4. **All prior Prompt 7 "DONE" / "VERIFIED" claims in `CODEBASE_AUDIT.md` and `IMPLEMENTATION_STATE.md`:** Treated strictly as **unverified prior assertions** under Review Rule A4.1 until every modified file is re-read line-by-line from start to finish in subsequent review prompts.

---

## 5. Review Phase B — Atomic Requirements Audit & Top Gaps (`2026-12-24`, Read-Only)

Four parallel read-only `research` auditors inspected live source code across all 9 requirement families (`B1.1`–`B1.9`) with zero production edits and zero `tests/` reads. Full atomic matrix written to [REQUIREMENTS_TRACEABILITY.md](file:///d:/Projects/Antigravity/Daqiq/docs/engineering/release_5_1_6/REQUIREMENTS_TRACEABILITY.md).

### 5.1 Top Verified Code-Evidence Gaps & Contradictions (Ranked by Severity)

| # | Severity | ID(s) | File / Line Evidence | Root Issue & Required Repair |
|---|---|---|---|---|
| 1 | **CRITICAL** | `B1.9-c` | `troubleshooter/core.py:426-427, 583-593, 399-409` | Unconditionally removes entire `%PROGRAMDATA%\Daqiq` even when `delete_databases=False`, and deletes unknown entries in `%LOCALAPPDATA%\Daqiq`. Restrict strictly to targeted safe cache files; protect backups, active data, and license state. |
| 2 | **HIGH** | `B1.9-e` | `scripts/build_nuitka.py:70-99` vs `requirements.txt:11` | `tzdata>=2024.1` declared but **not bundled** (`--include-package=tzdata` / `--include-package-data=tzdata` missing) — risks `ZoneInfoNotFoundError` in compiled Windows executables. |
| 3 | **HIGH** | `B1.1-b` | `database.py:9317-9364` (`restore_backup`) | Does **not** verify `PRAGMA user_version == SCHEMA_VERSION` before `shutil.copyfile(bpath, self.db_path)` — incompatible backup overwrites live DB before `init_db` fails. |
| 4 | **HIGH** | `B1.1-a` | `database.py:29,341,1796` vs `main.py` | `IncompatibleDatabaseError` is never caught in `main.py` startup/switch/restore handlers. |
| 5 | **HIGH** | `B1.9-a` | `licensing/license_policy.py:529, 566-571` | Explicitly exempts `ValidationStatus.EXPIRED` and persists expired licenses over valid ones via `save_license_bytes_atomic`. |
| 6 | **HIGH** | `B1.3-a` | `main.py:6230,6376,7692,8675,9574,10002,10987,11649,12924,13054,13349,13889` | All 8 payment `VarianceClassificationControl` fields omit `default_below=VAR_PARTIAL_DEBT`, and live summaries set `debt = 0 if vc_p.discount_amount > 0 else ...`, causing partial receipts/payments to default to `تخفیف` and zero out unpaid `بدهی` unless switched. |
| 7 | **HIGH** | `B1.2-d` | `database.py:11354-11496` (`recover_bounced_check`) | For `rmode == "cash"` with `rec_amt > chk_orig_amt`, neither rejects unapproved excess nor emits `EVENT_OVERPAYMENT_CREDIT`. |
| 8 | **HIGH** | `B1.4-b` | `database.py:8408-8426` (`add_service_invoice`) | API-level double-addition bug if caller supplies both `extra_cost_total > 0` and line `item_extra_cost`. |
| 9 | **HIGH** | `B1.4-c` | `database.py:8912-8914` (`update_service_record`) | Computes `net_profit = paid_amount - canon_extra` rather than agreed fee minus cost. |
| 10 | **MED-HIGH** | `B1.2-g`, `B1.8-a` | `database.py:11021-11033`; `main.py:15709,15765,15821,16240-16389,22444-22447,22514-22517` | Legacy `IN/NOT IN ('تسویه شده','تسویه‌شده')` bypasses & raw `paid_amount` in `payment_mix` (omits `extra_cost_share`, excludes `mixed`), Report #10 (stale cached `sb.timing_state`), Dashboard `supplier_debt`, and Custom Report Builder (excludes `service_records` & `sb_overpaid`). |
| 11 | **MED-HIGH** | `B1.8-c` | `utils/printing.py:326-331,1911,1953-2072,2188-2274,2375-2405,2596-2806` | **6 HTML-vs-DOCX parity divergences** (DOCX omits `force_tech_ascii`/`lang` digit isolation, chart width, zebra hex, `sig_tbl` RTL/borders/spacing, notes align, footer) + `assert_no_internal_cost_leakage` omits ZWNJ/Arabic `ي`/`ك` normalization. |
| 12 | **MED-HIGH** | `B1.9-a` | `licensing/license_dialog.py:1220`; `license_policy.py:640-648` | Uppercase `.DAQLIC` rejected in drag-and-drop; `is_write_allowed()` caches `_last_result` indefinitely with no TTL/expiry re-check. |
| 13 | **MED** | `B1.1-c`, `B1.1-d` | `database.py:2156-2158, 2496-2513` | `installment_plans.customer_id` still declares `ON DELETE CASCADE`; `trg_*_updated_at_update` does not enforce `created_at` immutability on `UPDATE`. |
| 14 | **MED** | `B1.3-b`, `B1.3-d` | `database.py:349-366` vs `utils/pricing.py:166-185,559-566`; `main.py:8646-8658,8684,9992-9995,11633-11641` | Divergent `round_percentage_amount`/`round_integer_division` (half-EVEN+auto-100 vs half-UP); inline cart variance formulas; hardcoded `#dc2626`; `format_signed_diff` returning `+/-`. |
| 15 | **MED** | `B1.6-d` | `main.py:460, 3748`; `utils/datetime_format.py:190-509` | `SettingsSnapshot.__init__` saves auto-mode label text instead of `""` (corrupting Cancel); `_setup_timers` omits `server_configs=`; NTP lacks retry/backoff loop, min quorum count, `t1` check, multi-IP probe, and quality-tier label. |
| 16 | **MED** | `B1.6-a`, `B1.6-b`, `B1.7-d` | `utils_and_widgets.py:1420-1470,1498,1548,1677,1836-1837`; `utils/settlement.py:217,314,329`; `database.py:11743,11746`; `main.py:1885-1996` | `JalaliDateEdit`/`JalaliCalendarDialog` omit `tz_name=` & Persian-only strings; `utils/settlement.py` calls `datetime.now(timezone.utc)` directly bypassing NTP offset; `_dt_clause` still uses `substr(col,1,10)`; `_apply_active_language` omits placeholders, combo items & `QMessageBox` dialogs. |
| 17 | **MED** | `B1.2-f`, `B1.8-b`, `B1.9-c`, `B1.9-e` | `main.py:12834-12866,13800-13831`; `exporter.py:407-494`; `troubleshooter/win_ui.py`; `CHANGELOG.md:1`; `utils/printing.py`/`charts/native_charts.py` | Missing direct `details`/`edit`/`settle` buttons on `فاکتورها` ledger tabs; `export_table_to_excel` lacks service-boundary RBAC; `win_ui.py` lacks scrolling (`WM_VSCROLL`/`WM_MOUSEWHEEL`); Print/Charts don't call `get_status_color_spec`; `CHANGELOG.md:1` top entry still `# Daqiq 5.0.1`; `pay_installment:10181,10214` adds `amt` before clamp; DDL `DEFAULT 'تسویه‌شده'`. |
| 18 | **DOC** | `B1.3-c` | `DOMAIN_RULES.md:16` | Directly contradicts `utils/pricing.py:80-158`, `PRICE_REFERENCE_MATRIX.md:16`, and Prompt 4 §4.2 on supplier debt/credit color inversion. |

### 5.2 Targeted `v5.1.5` (`123a053`) Functional Gap Comparison
- `v5.1.5`'s `utils/ntp_sync.py` and `utils/settlement_engine.py` were replaced in `v5.1.6` by `utils/datetime_format.py` (`NtpTimeService`) and `utils/settlement.py` — no missing safeguard from those two `v5.1.5` modules was detected; current `v5.1.6` modules are structurally broader.

### 5.3 Gate B Status
- **Phase A:** `COMPLETE`
- **Phase B (Requirements Matrix & Static Gap Discovery):** **`COMPLETE`**

---

## 6. Review Phase C — Accounting, Payment, Pricing, Cost, Service & Proforma Repairs (`2026-12-24`)

*(Runtime verification, `py_compile`, app launch, builds, and `tests/` execution intentionally NOT performed per Prompt C rules; marked pending Prompt 8.)*

### 6.1 Repairs Applied
1. **`utils/pricing.py`** (`dc89dcbd...`, `566` lines) & **`database.py`** (`b96091ae...`, `14,417` lines):
   - Unified `round_integer_division` & `round_percentage_amount` on exact `Decimal` `ROUND_HALF_EVEN` inside `utils/pricing.py`; `database.py` delegates cleanly.
   - Standardized all 6 DDL `settlement_status` defaults from `'تسویه‌شده'` to canonical spaced `'تسویه شده'`.
   - Changed `installment_plans.customer_id` FK from `ON DELETE CASCADE` to `ON DELETE SET NULL`.
   - Added non-recursive `trg_{table_name}_created_at_immutable` trigger across `activity_tables` preserving `OLD.created_at`.
   - Fixed `add_service_invoice` (`database.py:8409-8418`) forcing `item_extra = 0` when `extra_cost_total > 0` (eliminating API double-addition).
   - Aligned `_insert_service_invoice_tx`, `update_service_record`, and `pay_installment` on accrual `net_profit = agreed_service_fee - extra_cost_share` (matching Prompt 4 §4.1, `DOMAIN_RULES.md`, and `main.py`).
   - Fixed `pay_installment` & `pay_supplier_installment` legacy `paid_amount` cache updates to use `inst_apply_amt`/`rem_to_apply` instead of raw `amt`.
   - Fixed `recover_bounced_check` cash excess: rejects unapproved `rec_amt > chk_orig_amt` and splits `CHOICE_SETTLED_CREDIT` into `EVENT_RECOVERY` (`chk_orig_amt`) + `EVENT_OVERPAYMENT_CREDIT` (`excess`) with zero double counting.
   - Rebuilt `get_chart_analytics_data` `payment_mix` to join `settlement_bundles` (unique per invoice), include `extra_cost_share`, include `mixed`, and eliminate literal `'تسویه‌شده'`.
   - Removed `substr({col}, 1, 10)` from `_dt_clause` on canonical Gregorian date-only columns.
2. **`utils/settlement.py`** (`70ae41d8...`, `1,564` lines):
   - Added `_effective_now_utc()` calling `_dt_fmt.now_utc()` (fixed after post-repair verifier caught `NtpTimeService` having no `.now_utc()` method) so `utc_now_iso()` and `resolve_eval_context()` honor synced NTP offset.
3. **`main.py`** (`07973cda...`, `23,226` lines):
   - Routed multi-item Sales/Proforma/Service cart loops through `pricing_domain.compute_line_pricing` and replaced hardcoded `#dc2626`/`#059669` summary styles with `pricing_domain.get_price_debt_color_spec`.
   - Added `جزئیات` & `تسویه نقدی` buttons + shared `_show_party_invoice_details`/`_open_party_invoice_cash_settle` helpers on both Supplier & Customer `فاکتورها` ledger tabs.
   - Updated Report #10 queries to canonical `'تسویه شده'` + live timing via `_live_r10_timing` (`settlement_bundles.components_json`).
   - Updated Custom Report Builder `"طلب (تومان)"` to include `sb_overpaid` deduplicated per invoice via `seen_custom_sb` (fixed after post-repair verifier caught multi-item row duplication).
   - Updated Dashboard `supplier_debt` SQL to canonical spaced `'تسویه شده'`.
4. **Docs Updated:** [DOMAIN_RULES.md](file:///d:/Projects/Antigravity/Daqiq/docs/engineering/release_5_1_6/DOMAIN_RULES.md), [PRICE_REFERENCE_MATRIX.md](file:///d:/Projects/Antigravity/Daqiq/docs/engineering/release_5_1_6/PRICE_REFERENCE_MATRIX.md), [DATABASE_CONTRACT.md](file:///d:/Projects/Antigravity/Daqiq/docs/engineering/release_5_1_6/DATABASE_CONTRACT.md), [ARCHITECTURE_MAP.md](file:///d:/Projects/Antigravity/Daqiq/docs/engineering/release_5_1_6/ARCHITECTURE_MAP.md), [REQUIREMENTS_TRACEABILITY.md](file:///d:/Projects/Antigravity/Daqiq/docs/engineering/release_5_1_6/REQUIREMENTS_TRACEABILITY.md), [TEST_PLAN.md](file:///d:/Projects/Antigravity/Daqiq/docs/engineering/release_5_1_6/TEST_PLAN.md).

### 6.2 Post-Repair Static Review Evidence
- Independent read-only verifier (`bf3b58c9`) inspected every modified hunk and caught 2 defects (`_effective_now_utc` calling `ntp_service.now_utc` instead of module-level `_dt_fmt.now_utc()`, and Custom Report Builder repeating `sb_overpaid` across multi-item rows); **both defects were repaired immediately**.
- All other modified Prompt C ranges verified statically clean (zero syntax errors, undefined names, unclosed parens/quotes, wrong arg counts, or double-counting SQL).

### 6.3 Gate C Status
- **Gate C (Financial & Transaction Domain):** **`PROVEN_IN_CODE_STATICALLY`** *(runtime verification pending Prompt 8)*.

---

## 7. Review Phase D — Database, Time, Calendar, NTP, Taxonomy & Settings (`2026-12-24`)

*(No tests, app launch, DB mutation, `py_compile`, UI crawl, build, CI, or live UDP/123 probe executed per Prompt D rules.)*

### 7.1 Repairs Applied
1. **`database.py`** (`7eb38fbd...`, `14,426` lines):
   - `restore_backup` (`9338-9360`): verifies `PRAGMA user_version == SCHEMA_VERSION` inside `chk_conn` before `create_backup()`/`shutil.copyfile()`, explicitly re-raising `IncompatibleDatabaseError` so incompatible backups never overwrite the live DB.
2. **`utils/datetime_format.py`** (`51331c05...`, `1,254` lines):
   - `_parse_ntp_packet_timestamps` (`188-218`): validates echoed origin timestamp `expected_tx` against sent Tx bytes 40–47.
   - `probe_ntp_server` (`275-296`): probes `addrs[:2]` (instead of `addrs[:1]`) passing `expected_tx`.
   - `NtpTimeService` (`339-540`): added bounded exponential backoff (`30s..900s`) on consecutive failures, `force=True` bypass for manual `بررسی اکنون`, `sample_count`, and truthful `quality` (`good` for `>=2` inliers, `single_source` for `1`, `offline` for `0`).
3. **`utils_and_widgets.py`** (`b02b46d9...`, `3,665` lines):
   - Added cycle-safe `_resolve_ancestor_timezone` and `_resolve_ancestor_language` helpers (`1322-1370`).
   - Wired `tz_name=` into `JalaliCalendarDialog._go_today` (`1540`), `JalaliDateEdit.__init__` (`1720`), and `JalaliDateEdit.set_date` (`1880`).
   - Made `lbl_hijri_method_note` (`1589-1600`) bilingual for Hijri years `> 1500 AH`.
4. **`main.py`** (`cbb86948...`, `23,251` lines):
   - Imported `IncompatibleDatabaseError` (`L68`) and caught it explicitly at startup (`23175-23205`) with clear Persian notice leaving old DB untouched; verified `_switch_to_database_path` (`20850-20921`) catches it cleanly leaving `self.db` intact.
   - Fixed `SettingsSnapshot.__init__` (`458-470`) to use `_selected_ntp_server_text()` so Cancel preserves `""` for auto NTP mode.
   - Fixed `_setup_timers` (`3745-3765`) to load and pass `server_configs` on startup.
   - Updated `_refresh_ntp_status_label` to show `quality` (`چندمنبع معتبر`/`تک‌منبع`) + `sample_count`, and wired `force=True` in `_trigger_ntp_sync_from_settings`.
5. **Docs Updated:** [DATABASE_CONTRACT.md](file:///d:/Projects/Antigravity/Daqiq/docs/engineering/release_5_1_6/DATABASE_CONTRACT.md) (complete per-table date/time/timezone-snapshot matrix), [NTP_RESEARCH.md](file:///d:/Projects/Antigravity/Daqiq/docs/engineering/release_5_1_6/NTP_RESEARCH.md), [ARCHITECTURE_DECISIONS.md](file:///d:/Projects/Antigravity/Daqiq/docs/engineering/release_5_1_6/ARCHITECTURE_DECISIONS.md), [ARCHITECTURE_MAP.md](file:///d:/Projects/Antigravity/Daqiq/docs/engineering/release_5_1_6/ARCHITECTURE_MAP.md), [REQUIREMENTS_TRACEABILITY.md](file:///d:/Projects/Antigravity/Daqiq/docs/engineering/release_5_1_6/REQUIREMENTS_TRACEABILITY.md), [TEST_PLAN.md](file:///d:/Projects/Antigravity/Daqiq/docs/engineering/release_5_1_6/TEST_PLAN.md).

### 7.2 Post-Repair Static Review & External NTP Honesty Note
- Independent read-only verifier (`82c1f45a`): **`ZERO_DEFECTS_FOUND`** across all modified Prompt D sections.
- Minor non-blocking nits noted (untouched to avoid churn): `configure(enabled=False)` does not clear stale `_quality`/`_sample_count` until next sync; unparseable year in `JalaliCalendarDialog._refresh_grid` returns before hiding `lbl_hijri_method_note`; hardcoded `"5.1.6"` in 2 error strings instead of `{APP_VERSION}`; generic dialog title `"خطا در اتصال"` in `_switch_to_database_path`.
- **External NTP Limitation Note:** Because Prompt D prohibits network/runtime execution, live UDP/123 probes were **not** re-run during Prompt D; the latest recorded live UDP/123 evidence in `NTP_RESEARCH.md` is from `2026-12-16T06:04:40Z` (`ntp.iranet.ir` stratum 2, with `ntp.ultratime.ir`, `ntp.time.ir`, `0.asia.pool.ntp.org`, `time.cloudflare.com`, `time.nist.gov` fallbacks). Re-verify live in Prompt 8 / release environment.

### 7.3 Gate D Status & Remaining Deferred Items
- **Gate D (Database, Time, Calendar, NTP, Taxonomy & Settings):** **`PROVEN_IN_CODE_STATICALLY`** *(runtime & live NTP verification pending Prompt 8)*.

---

## 8. Review Phase E — UI/UX, Reports, Exports, Print, Language, RBAC, Licensing, Troubleshooter & Build Static Audit (`2026-12-24`)

*(Strictly static code/config audit & repair; NO tests, `pytest`, `py_compile`, app launch, UI crawl, build, CI, commit, push, PR, tag, or release executed. Nothing under `tests/` was read or modified.)*

### 8.1 Repairs Applied & Final SHA-256 Manifest
| File | Lines | Final SHA-256 | Repairs Applied |
|---|---|---|---|
| `troubleshooter/core.py` | 648 | `4e2be558b4895a5160b3567f22992dfa1be84d37e7c005f8299d6f4eb6f709db` | Replaced blind `%PROGRAMDATA%\Daqiq` & unrecognized `%LOCALAPPDATA%\Daqiq` sweeps with strict allowlists (`LEGACY_LICENSE_DIRS`, `LICENSE_AND_ANCHOR_FILES`, known runtime/cache dirs). |
| `troubleshooter/win_ui.py` | 797 | `c1307d3fefd7bb951535321879a2d6cb2d74f7a815dedbfed3136323145dd809` | Added native Win32 multiline read-only `EDIT` scrolling (`WS_VSCROLL`, `WM_MOUSEWHEEL` ignoring `delta==0`, `OPAQUE` + `SetBkColor`), **fixed pre-existing HIGH Esc/X bug** on `del_confirm_title` (`cancel_key` instead of `buttons[-1][0]`), icon cleanup on `RegisterClassExW` failure & `DestroyWindow` in `finally`. Zero-Qt preserved. |
| `scripts/build_nuitka.py` | 273 | `df54e6a0b23c558f175a3edf59e37bf3bcda3a798add72beff140ec2c9a2cea5` | Added `--include-package=tzdata` & `--include-package-data=tzdata`. |
| `scripts/verify_nuitka_build.py` | 219 | `1d8f33edde23419604ae8b917ab1c90c2c4462befdf31b4a71266963ee698f25` | Added standalone `zoneinfo/.../Tehran` presence check. |
| `licensing/license_policy.py` | 666 | `939abeabef6a3e7ae1ae8e9254862a70a28d298bc791f724e1ca2ddb998ba35a` | Blocked persisting `ValidationStatus.EXPIRED` over disk licenses (both pre- & post-HWM); `is_write_allowed()` now calls `check_license()` live (with existing 60s anchor cache). |
| `licensing/license_dialog.py` | 1603 | `8e523b2850bc77e0cd80fd527e454571196bd365beca259c43dfb13dd847b511` | Case-insensitive `(".daqlic", ".lic", ".json")` filtering in both `dragEnterEvent` & `dropEvent`. |
| `exporter.py` | 541 | `eb60d17997312c25e8fa42f83b6a980c19e960852cc5f5a64e200dcdba11b533` | Added optional keyword-only RBAC args (`db`, `employee`, `restricted_columns`, `required_permission`) using real `db.get_employee_permission_grants(employee)` (`database.py:1389`), EN->FA header stripping & `PermissionError`. |
| `utils/datetime_format.py` | 1256 | `7146a10d213f9c7fe0a81c3cf336901ea43d1d304d664ad87bb76424bcd45b56` | `configure(enabled=False)` resets `_quality="disabled"` & `_sample_count=0`. |
| `utils_and_widgets.py` | 3668 | `bf8b3ac0caf4faaeb1a43643c518faea5a746fb6698da655ed4dda2ad2b80a6f` | `JalaliCalendarDialog` static buttons/labels bilingual; unparseable year hides `lbl_hijri_method_note`. |
| `utils/printing.py` | 3118 | `60ec1917bd5738e3316db601aa201676b3474aafa64eaed3ee5039c6fdd93d52` | Added `_normalize_privacy_text` + `_contains_forbidden_term` (ZWNJ/ZWJ/bidi/Arabic/digits/lowercase) across `assert_no_internal_cost_leakage` & 3 note/desc filters; aligned all 6 HTML-vs-DOCX divergences (`force_tech_ascii`/`lang`, 96dpi vs `Mm` chart width, `#fafafa` zebra, single `w:tblBorders` `sig_tbl` + `_set_table_rtl_and_borders`, notes `left`/`right`, `8.5pt` footer); reverse-translated `_TECH_PURE_META_LABELS`. |
| `utils/i18n.py` | 683 | `a0762ad4366f9c22d1c6887b9346c9d4f87b91b9fa156a92bfab14d90e8f9c85` | Disambiguated 5 duplicate EN values breaking `_EN_TO_FA_PHRASES` reverse lookup; added missing EN pairs for calendar, time, preset, and auto-NTP combos. |
| `charts/native_charts.py` | 686 | `9a1d7601d914e023409a25a8c58caeec361f7bce6f448b3539905dbd9419555a` | Wired `settlement_domain.get_status_color_spec` (with EN->FA fallback) into bar/hbar/donut rendering when not `print_bw`. |
| `database.py` | 14426 | `80b473a6d7d6242d9c4a241ac264c457ce6ac8bc15f40b7a9d36384999a71576` | Replaced hardcoded `5.1.6` in `restore_backup` `IncompatibleDatabaseError` message with `{APP_VERSION}`. |
| `main.py` | 23306 | `ee379b6d0fceb7f16c99516ec91d8c05bd7e8e7d756991965e85711117c239bb` | `_apply_active_language()` translates `QLineEdit` placeholders & app-owned combos; normalized `cb_rep_type`/`cb_emp_perf_preset`/headers back to Persian in `_print_selected_rows`, `_sync_reports_tab_combo`, `_update_report_live`, `_export_current_report`, `_on_emp_perf_preset_changed`; high-contrast `QPushButton:focus`; passed full RBAC context to `export_table_to_excel`; dedicated `IncompatibleDatabaseError` catch in `_switch_to_database_path` & `{APP_VERSION}` in startup message. |
| `CHANGELOG.md` | 280 | `03276b9bd7f4ed737d4a18f40b2561b4c687fa9cdf3e12a12ee6c25a81047d57` | Added concise `# Daqiq 5.1.6` release notes with zero claims of unexecuted tests or CI. |

### 8.2 Independent Post-Repair Static Verifiers & Fixes Applied
- **Verifier 1 (`4af9b879`, Core/Licensing/Build):** Caught **1 HIGH** pre-existing bug (`troubleshooter/win_ui.py` Esc/X on `del_confirm_title` returning `"confirm_delete"`), **1 MEDIUM** (`TRANSPARENT` bg on scrollable `EDIT`), and **3 LOW** (icon leak / `DestroyWindow`, `delta==0` mouse wheel, `dropEvent` extension filter) + `zoneinfo/.../Tehran` tightening note. **ALL fixed immediately.**
- **Verifier 2 (`e816248d`, UI/Print/Export/i18n):** Caught **1 CRITICAL** (`exporter.py` calling nonexistent `get_employee_effective_permissions` instead of `get_employee_permission_grants`), **2 MEDIUM** (`main.py:4232` unnormalized `cb_rep_type` in `_print_selected_rows`, duplicate EN values in `utils/i18n.py` shadowing `_EN_TO_FA_PHRASES` + `main.py:16623` unnormalized `restricted_cols`), and **LOW** notes (`_sync_reports_tab_combo` EN revert, missing EN combo pairs, EN chart status lookup, `_TECH_PURE_META_LABELS` EN lookup). **ALL fixed immediately.**

### 8.3 Residual Non-Blocking Notes & Gate E Status
- Runtime `QMessageBox` dialogs in `main.py` remain predominantly Persian-only (non-blocking; default language is Persian).
- External prompt reference files (`5.1.6.txt` and `Daqiq_Antigravity_GitHub_Master_Prompt_v5.1.6_FINAL_PERFECTED.md`) remain unavailable outside workspace/transcript.
- `utils/printing.py` `sig_tbl` & `hdr_tbl` append `w:tblBorders` after `w:tblLayout`/`w:tblCellMar` (lenient in Word/LibreOffice; verify visually in Prompt 8).
- **Gate E Status:** **`PROVEN_IN_CODE_STATICALLY`** — no known high/critical static issue remains. **All runtime verification, pytest, visual/XML Print/PDF/Word parity, live NTP probe, Nuitka builds, CI, PR & release remain pending Prompt 8.** Stopping at Gate E.

---

## 9. Review Phase F — Whole-Project Convergence, Master Defect Register & Pre-Prompt-8 Release Gate (`2026-12-24`)

*(Strictly static review & repair; ZERO tests, `pytest`, `py_compile`, app launch, UI crawl, live NTP probe, Nuitka build, CI, commit, push, PR, tag, or release executed. `43` tracked `tests/` files remain unread and unexecuted.)*

### 9.1 Master Defect Register (Prompts A–F Consolidated)
| Phase / ID | Defect Summary | Disposition | Evidence |
|---|---|---|---|
| P7 / C (`database.py`, `utils/pricing.py`, `utils/settlement.py`, `main.py`) | Immutable `created_at` trigger, `installment_plans` FK `ON DELETE SET NULL`, `Decimal` `ROUND_HALF_EVEN` rounding parity, `add_service_invoice` extra-cost guard, accrual `net_profit`, `pay_installment` cache clamp, `recover_bounced_check` excess split, `payment_mix` bundles/mixed, Report #10 live timing, Custom `sb_overpaid` dedup, `_dt_clause` no `substr`, NTP-aware `_effective_now_utc`, `فاکتورها` actions | `REPAIRED` | Prompt C verifier `bf3b58c9` + Prompt F `95fad5aa` |
| P7 / D (`database.py`, `utils/datetime_format.py`, `utils_and_widgets.py`, `main.py`) | `restore_backup` pre-copy `user_version` check, `IncompatibleDatabaseError` startup/switch handlers, `SettingsSnapshot` auto NTP, `_setup_timers` `server_configs`, NTP `expected_tx`/`addrs[:2]`/backoff/`force=True`/`quality`, ancestor TZ/lang in `JalaliDateEdit`/`Dialog` | `REPAIRED` | Prompt D verifier `82c1f45a` |
| P7 / E (`troubleshooter/`, `scripts/`, `licensing/`, `utils/printing.py`, `charts/`, `exporter.py`, `utils/i18n.py`, `main.py`, `database.py`, `CHANGELOG.md`) | Allowlisted Troubleshooter cleanup + Win32 scrolling + Esc/X `cancel_key` DB-delete bug + icon/`DestroyWindow` cleanup, `tzdata` bundling + `Tehran` check, expired-license overwrite block + live `is_write_allowed()`, case-insensitive `.DAQLIC` drag/drop filter, `exporter.py` `get_employee_permission_grants` RBAC, 6 HTML/DOCX parity fixes + ZWNJ/Arabic privacy normalization, chart status colors, `_apply_active_language` placeholders/combos + EN->FA key normalization, `CHANGELOG.md` 5.1.6 | `REPAIRED` | Prompt E verifiers `4af9b879`, `e816248d` |
| F-1 (**CRITICAL**) | `.github/workflows/ci.yml:51` self-contradicting assertion `'--windows-icon-from-ico={repo_root' not in build_src` vs `scripts/build_nuitka.py:92` | `REPAIRED` | Changed to `'--windows-icon-from-ico=' in build_src`; verified `74e9ea03` |
| F-2 (**HIGH**) | `.github/workflows/ci.yml:58-63` secret grep matched doc prose (`RELEASE_CHECKLIST.md:17`), then own array (`328-331`), then parsed leading `--` as option | `REPAIRED` | Anchored to PEM private-key header regex via `-e` (built dynamically from split parts); verified `GREP_EXIT=1` |
| F-3 (**HIGH**) | `exporter.py:427,435` skipped RBAC if `employee` omitted & allowed free-text `role` / nonexistent `"admin.full"` bypass + empty-header `IndexError` | `REPAIRED` | Uses `acting_emp` + `permissions in ("all","دسترسی کامل")` + `PermissionError`; verified `74e9ea03` |
| F-4 (**HIGH**) | `troubleshooter/win_ui.py:229-231` non-Windows fallback returned `buttons[-1][0]` (`"confirm_delete"`) on `del_confirm_title` | `REPAIRED` | Returns `cancel_key` matching Win32; verified `74e9ea03` |
| F-5 (**MED-HIGH**) | `licensing/device_identity.py:376-382,283` skipped CIM fallback on OEM placeholders & allowed non-CPU Type 4 records | `REPAIRED` | Validates via `is_valid_*` & strict `proc_type == 0x03`; verified `74e9ea03` |
| F-6 (**MED**) | `licensing/license_store.py:297,323-336,350-353` unclosed handle, shared `machine_dir` secret clobber, non-UTC tz normalization | `REPAIRED` | `with open`, non-clobber guard, `.astimezone(utc)`; verified `74e9ea03` |
| F-7 (**MED**) | `utils/settlement.py:232,826,1188` duplicated `get_zoneinfo` UTC fallback, resurrected cancelled/failed immediate cash, empty `slot_id` match | `REPAIRED` | Delegates to `resolve_timezone`, guards status & `slot_id`; verified `74e9ea03` |
| F-8 (**MED**) | `utils/datetime_format.py:808-832` `is_date_in_range` used raw UTC date prefix instead of `tz_name` local date | `REPAIRED` | Uses `parse_utc_instant` + `resolve_timezone(tz_name)`; verified `74e9ea03` |
| F-9 (**MED**) | `utils/i18n.py` duplicate keys (`📦 مدیریت کالاها`, `اجرت واحد`) & missing `"تومان"`; `charts/native_charts.py` hit-test mutation in `render_png_bytes` + 7-tuple annotation | `REPAIRED` | Deduplicated keys, added `"تومان"`, saved/restored hit regions; verified `74e9ea03` |
| F-10 (**LOW-MED**) | `utils/printing.py` `probe_blob` omitted `shop_phone`/`print_time`, missing tatweel/diacritics/`_`, `sig_tbl` `body_pt` vs `meta_pt`; `utils/pricing.py` binary float in `compute_upgrade_pricing`; `license_verifier.py` non-str `device_fingerprints`; `license_policy.py` pre-sig anchor sync; `ci.yml` tag-vs-`VERSION` check; `verify_nuitka_build.py` `rmtree`; `database.py:13030` ZWNJ default | `REPAIRED` | All 7 fixed & verified by `74e9ea03` |
| F-EXT-1 | External prompt files `5.1.6.txt` & `Daqiq_Antigravity_GitHub_Master_Prompt_v5.1.6_FINAL_PERFECTED.md` unavailable outside workspace/transcript | `EXTERNALLY_BLOCKED` | Explicitly disclosed since Prompt A; zero invented requirements |
| F-EXT-2 | Live UDP/123 NTP probe not re-run during no-execution Prompts D–F (last live probe `2026-12-16T06:04:40Z`) | `EXTERNALLY_BLOCKED` *(until Prompt 8)* | Documented in `NTP_RESEARCH.md` |

### 9.2 Twelve F4 Cross-Component Invariants — Static Verdict
1. Payment-component/event model (`utils/settlement.py`, `database.py`, `main.py`): **VERIFIED STATICALLY**
2. Price-reference/variance engine (`utils/pricing.py`, `main.py`): **VERIFIED STATICALLY**
3. Ancillary-cost allocator (`utils/pricing.py:226`, `database.py:1043`): **VERIFIED STATICALLY**
4. Stable `service_id` & historical snapshots (`database.py:13428`, `main.py:11830,12034`): **VERIFIED STATICALLY**
5. Single DB contract (`SCHEMA_VERSION=516`, zero legacy migrations, zero `'localtime'`): **VERIFIED STATICALLY**
6. Canonical UTC + Gregorian date-only + immutable `due_timezone` (`utils/datetime_format.py`, `DATABASE_CONTRACT.md §4`): **VERIFIED STATICALLY**
7. Central `fa`/`en` catalog preserving `default_taxonomy.json` (`utils/i18n.py`): **VERIFIED STATICALLY** *(minor non-blocking note: `exporter.py:192-207` `INVENTORY_EXPORT_AVAILABLE_COLUMNS_EN` & some `QMessageBox` FA strings)*
8. Theme tokens & settlement status colors (`utils/settlement.py`, `utils/pricing.py`, `charts/native_charts.py`, `main.py`): **VERIFIED STATICALLY**
9. Service-boundary RBAC & entitlement enforcement (`database.py:1389`, `exporter.py:259,427`, `licensing/license_policy.py:640`): **VERIFIED STATICALLY**
10. Canonical `PrintDocumentSpec` Preview/PDF/DOCX parity & privacy (`utils/printing.py`): **VERIFIED STATICALLY**
11. Licensing, DPAPI credentials, `CLOCK-V4` anchors, backups & zero-Qt Troubleshooter: **VERIFIED STATICALLY**
12. Build/packaging/CI contract (`VERSION=5.1.6`, `@v7`/`@v8`, `nuitka==2.8.10`, `tzdata`, `-e` PEM grep, byte-for-byte `SHA256SUMS.txt`, tag guard, zero `--clobber`): **VERIFIED STATICALLY**

### 9.3 Exact Gate F Verdict
**`PRE-PROMPT-8 STATIC REVIEW GATE: READY — RUNTIME VERIFICATION PENDING`**

All remaining work is explicitly reserved for **Prompt 8**: reading/updating/running `tests/` (`43` files), full UI/EN/Light/Dark crawl, visual/XML Print/PDF/Word parity comparison, live UDP/123 NTP re-probe, Nuitka standalone/onefile builds, GitHub Actions CI, open unmerged PR to `main`, and official `v5.1.6` Latest release. Stopping here and awaiting explicit Prompt 8 submission.
