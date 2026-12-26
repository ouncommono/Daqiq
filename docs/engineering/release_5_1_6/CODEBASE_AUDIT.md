# Codebase Audit — Daqiq v5.1.6 Forensic Baseline & Post-Implementation Manifest

**Initial Baseline Audit Timestamp:** `2026-12-11T22:36:16Z`  
**Post-Implementation Full-Source Re-Audit & Gate Closure:** `2026-12-15`  
**Original Audit Header Note:**
**Verified `origin/main` & `HEAD` Base Commit:** `7efa52752ea02f498259351322b42965b408c831`  
**Active Branch:** `release/v5.1.6` (clean against `main`; only `docs/engineering/release_5_1_6/` added; zero source or test edits)  
**Latest Published Release:** `v5.1.4` (`2026-12-02T16:46:48Z`); `v5.1.6` tag/release absent; PR #61 (`release/v5.1.5`) closed unmerged.  
**Audit Scope:** 100% of tracked non-test files (47 text/source/config files + 5 binary/SVG assets). 43 files in `tests/` (307 AST-enumerated test cases) were inventoried by filename and test name only—zero test bodies read and zero tests executed.

---

## 1. Complete Tracked File Classification & Gap-Free Coverage Ledger

### 1.1 Production Application Source
| File | Git Blob Hash | Lines | Inspected Ranges (Zero Gaps) | Status |
|---|---|---:|---|---|
| `main.py` | `08cfbef38ce31af4793f98e0fe5ecc727695bcec` | 20,433 | `1-6400` (26 chunks), `6401-9600` (13 chunks), `9601-12800` (13 chunks), `12801-20433` (31 chunks) | `DONE` |
| `database.py` | `5f699cc0c18b30e22d03bf53035c11228282facf` | 10,099 | `1-2550` (11 chunks), `2551-5100` (11 chunks), `5101-7600` (10 chunks), `7601-10099` (10 chunks) | `DONE` |
| `utils_and_widgets.py` | `0dd7efa98246b32f7162d6e5107b65f600560636` | 2,579 | `1-230`, `231-460`, `461-690`, `691-920`, `921-1150`, `1151-1380`, `1381-1610`, `1611-1855`, `1856-2100`, `2101-2345`, `2346-2579` | `DONE` |
| `utils/printing.py` | `7bd12f1687fb931e0dcfa380aa5fa53cdb6be296` | 2,032 | `1-240`, `241-480`, `481-720`, `721-960`, `961-1200`, `1201-1440`, `1441-1680`, `1681-1860`, `1861-2032` | `DONE` |
| `utils/datetime_format.py` | `1ce243542c08b74a4004d8606a0d8e912bddeccc` | 817 | `1-200`, `201-400`, `401-600`, `601-800`, `801-817` | `DONE` |
| `datetime_format.py` | `480342c2558bcc783cf55b53a93e67dff9afc83c` | 27 | `1-27` | `DONE` |
| `utils/paths.py` | `0338f6df88d4a96967ff6cdee1b10d60507a83d2` | 229 | `1-229` | `DONE` |
| `utils/__init__.py` | `6b5d689a3f469b81e9f3adc623669639e081ca21` | 17 | `1-17` | `DONE` |
| `exporter.py` | `0881289b63352bb8698907150d0ed544a5138d93` | 459 | `1-200`, `201-400`, `401-459` | `DONE` |
| `charts/__init__.py` | `ed6e2063306743a512a84b9ebbd755fda66446bc` | 5 | `1-5` | `DONE` |
| `charts/native_charts.py` | `4db198207711ce2a0d300d7a3f35f1de76e789dd` | 581 | `1-200`, `201-400`, `401-581` | `DONE` |
| `licensing/__init__.py` | `2908afcef4240dcf8d8e75f787004e01c5247159` | 93 | `1-90`, `91-93` | `DONE` |
| `licensing/_embedded_keys.py` | `de62e0b92265413c58d834265370a380e2b705fa` | 56 | `1-49`, `50-56` | `DONE` |
| `licensing/device_identity.py` | `453d2a7b6630992923f0305d305d1f03ab83f5ae` | 557 | `1-200`, `201-400`, `401-486`, `487-557` | `DONE` |
| `licensing/keys.py` | `c32a00b112dfc70ed7a3ec70736a9b1c0d2acc86` | 215 | `1-179`, `180-215` | `DONE` |
| `licensing/license_dialog.py` | `ea2e1ba1601fd4b75097344fcd2bf5f137a9be7e` | 1,365 | `1-200`, `201-400`, `401-600`, `601-800`, `801-1000`, `1001-1200`, `1201-1365` | `DONE` |
| `licensing/license_models.py` | `90b3fc76ce40d9e3e5a15c16293faceabda2dfdd` | 182 | `1-153`, `154-182` | `DONE` |
| `licensing/license_policy.py` | `4ccf373f9225897bbb9a5f6632fed5ec78d6259c` | 660 | `1-200`, `201-400`, `401-600`, `601-606`, `607-660` | `DONE` |
| `licensing/license_store.py` | `f810b41378127e48661fdd04d6bf9bbee0e6fe5f` | 289 | `1-200`, `201-252`, `253-289` | `DONE` |
| `licensing/license_verifier.py` | `4210943b6ebcdae3c19ca3efc756aad665abe7fc` | 767 | `1-200`, `201-400`, `401-600`, `601-767` | `DONE` |
| `troubleshooter/__init__.py` | `65a6a18dc255dad8e18a9d7c0f9e677c10c4daab` | 7 | `1-7` | `DONE` |
| `troubleshooter/__main__.py` | `7c92f722504cc282c590968c6976902e202c0c3e` | 7 | `1-7` | `DONE` |
| `troubleshooter/app.py` | `d9cfdbf6410be787f5523ce66ba423f9bdbb9f82` | 13 | `1-13` | `DONE` |
| `troubleshooter/core.py` | `57e72ce8f91f341c5e68ba41d31abb5ff5e4db0e` | 637 | `1-200`, `201-400`, `401-600`, `601-637` | `DONE` |
| `troubleshooter/gui.py` | `60a803650ca785b8d25d0a0a4db762259d4dbd50` | 5 | `1-5` | `DONE` |
| `troubleshooter/win_ui.py` | `4cdfd5612c9a9df74e68eb006eb2e710b1a72354` | 587 | `1-200`, `201-400`, `401-587` | `DONE` |

### 1.2 Build, Tooling, Workflow & Configuration
| File | Git Blob Hash | Lines | Inspected Ranges (Zero Gaps) | Status |
|---|---|---:|---|---|
| `.github/workflows/ci.yml` | `e8407d87a72c69bf986c297c0a964695a218e6a4` | 415 | `1-200`, `201-373`, `374-415` | `DONE` |
| `.gitignore` | `ea9d3a65f305e37fc0c049bc4a8c9bcdc4cb7c4c` | 11 | `1-11` | `DONE` |
| `VERSION` | `76e9e619d633967075525c0a9191d24f652f1c4b` | 1 | `1-1` | `DONE` |
| `requirements.txt` | `bbc16617aec1e4ced59195bfcebd35da00dc2262` | 11 | `1-11` | `DONE` |
| `requirements-build.txt` | `a16a4bf03c74c530df9578a603ee91f0bc0b3244` | 5 | `1-5` | `DONE` |
| `build_exe.bat` | `fa4f51e62f616abc84c50988be8cda9d8cb750fe` | 15 | `1-15` | `DONE` |
| `build_license_config.example.json` | `68d00cfd8500d0384a30b50a95244ffba014739b` | 6 | `1-6` | `DONE` |
| `licensing/trusted_keys.json` | `2f69567c5ea257bb1a66b54bad81688c756b3dd5` | 3 | `1-3` | `DONE` |
| `scripts/build_assets.py` | `740e202ac1df2776e99291414cdf1c52d34ad713` | 74 | `1-74` | `DONE` |
| `scripts/build_local.py` | `b0be61dc7677f4eb21d46a5f506b2035f7c91324` | 132 | `1-132` | `DONE` |
| `scripts/build_nuitka.py` | `9d4502b601ebb85126ff446b233b93c733fc5528` | 269 | `1-200`, `201-269` | `DONE` |
| `scripts/verify_nuitka_build.py` | `c263c2814612466afbae819789a0b37daa3a6d8e` | 214 | `1-214` | `DONE` |
| `tools/build_key_shards.py` | `68979d873edab41d3899af7f6498f11afc4d6e7e` | 348 | `1-200`, `201-348` | `DONE` |
| `tools/license_key_tool.py` | `952ed1238863fb260b8a084d57689e8f6117a25f` | 351 | `1-200`, `201-351` | `DONE` |

### 1.3 Documentation, Data & Taxonomy
| File | Git Blob Hash | Lines | Inspected Ranges (Zero Gaps) | Status |
|---|---|---:|---|---|
| `README.md` | `3483487e870527702cae74930b75d1bf6c5ee27f` | 117 | `1-117` | `DONE` |
| `CHANGELOG.md` | `edb84db05742b73b3c7c4e9777760602124acde8` | 268 | `1-200`, `201-268` | `DONE` |
| `THIRD_PARTY_LICENSES.md` | `9aa31837184dd80ada468bc5afe78519dcfc6a36` | 54 | `1-54` | `DONE` |
| `docs/LICENSE_PROTOCOL_V1.md` | `122cf90610e375e793dcceecf2767c1564e807e9` | 95 | `1-95` | `DONE` |
| `docs/licensing-protocol-v1.md` | `86410bd7c92549c7f05613888673f0137bd1eaf1` | 371 | `1-200`, `201-371` | `DONE` |
| `default_taxonomy.json` | `dab2bb3f0d7cb2d919fdd38e289ace2826b02f73` | 4,410 | `1-750`, `751-1500`, `1501-2250`, `2251-3000`, `3001-3705`, `3706-4410` | `DONE` |

### 1.4 Binary & Vector Assets
| File | Git Blob Hash | Type & Dimensions | Bytes | SHA-256 | Usage & Packaging |
|---|---|---|---|---|---|
| `assets/daqiq_logo.ico` | `963e43e67f6c8912e489157b5e6813ca55ecf119` | ICO (32x32 primary dir entry, multi-res) | 29,138 | `26F8E469FCB7B0AC3F1EAE7D5D67C9C0BECBDFADFF75174C766B992A2830B3A1` | Main Nuitka EXE icon + `--include-data-files` |
| `assets/daqiq_logo.png` | `d9ddb8d7857a9c5e8f33137bbe51dcc6abc8fef2` | PNG (`512x512`, `Format32bppArgb`) | 18,686 | `A5C5EB2B8004E9DE3FC4CBD3C6A8E8E39036A725225E38A891F035B1B7270B48` | Packaged via `--include-data-files` |
| `assets/daqiq_logo.svg` | `755d071d9a06fb45994a90ff7f1bc70aa0a73e80` | SVG (`512x512`, 17 lines read) | 1,193 | `F340B4F0DA2C476F25E1512277F043A82C2E5757EC49AAE856F537E678AA6714` | Source vector + `--include-data-files` |
| `assets/daqiq_troubleshooter.ico` | `d10283a9f17358e57bc9a1398ed953b9d6d6a7a9` | ICO (32x32 primary dir entry, multi-res) | 44,276 | `BB19A247B1F834823B32866CA41245A20D972330623FDAD756C100EACB134DAA` | Troubleshooter Nuitka EXE icon + data file |
| `assets/daqiq_troubleshooter.png` | `29ff2fe8f499926391b5d4bcb98c8396b40d0fd6` | PNG (`512x512`, `Format32bppArgb`) | 31,520 | `3E2C9E8A1DBDC61A037021F0D69A3DABF5384D0C78ED7D9B0DFA9A046A2C9694` | Source asset for troubleshooter ICO |

### 1.5 Tests (AST Inventoried Only — Unread & Unexecuted)
- 43 tracked files under `tests/`, **307** total AST-extracted `test_*` functions/methods (`tests/conftest.py` .. `tests/test_v514_release.py`). Full per-file test name catalog recorded in [TEST_PLAN.md](file:///d:/Projects/Antigravity/Daqiq/docs/engineering/release_5_1_6/TEST_PLAN.md).

---

## 2. Forensic Pattern Inventory (Prompt 1 §6)

### 2.1 Direct `datetime.now`, Naive Datetimes, `date.today`, `time.strftime`, SQLite `localtime`
- `database.py:348`: `datetime.now().strftime("%Y-%m-%d_%H-%M-%S")` (naive local filename stamp).
- `database.py:1932, 1936, 1956, 1961, 1981, 2004, 2009`: 40 SQLite `AFTER INSERT`/`AFTER UPDATE` triggers emit `strftime('%Y-%m-%d %H:%M:%f', 'now', 'localtime')`.
- `database.py:2769, 2846, 3491, 3737, 7343, 7384, 7424, 7579, 7658, 8320, 8528, 9090, 9222, 9335, 9564`: `time.strftime("%Y-%m-%d %H:%M:%S")` (naive local Gregorian string written into `last_modified_at`/`last_login_at`).
- `database.py:6817, 6828, 6848`: `jdatetime.datetime.now().strftime("%Y%m%d_%H%M%S")` (backup filenames).
- `exporter.py:23`: `jdatetime.datetime.now().strftime("%Y%m%d_%H%M%S")` (`get_next_excel_filename`).
- `utils/datetime_format.py:542, 549`: `date.today()`, `datetime.now()` (naive local clock in `get_today_date`/`get_now_time`).
- `utils/printing.py:141`: `_dt.datetime.now()` (naive local clock in `default_print_filename`).
- `main.py:3655, 13069, 13304`: `date.today()` (clock tick & report/chart preset date calculation).
- UTC-aware callers: `main.py:783, 812`, `licensing/device_identity.py:531`, `licensing/license_policy.py:240`, `licensing/license_store.py:217`, `licensing/license_verifier.py:461, 580`, `tools/license_key_tool.py:218`.

### 2.2 String-Date Comparisons, `substr(...)` Queries & Year-Based Calendar Guesses
- `database.py:7850, 7974, 7975, 8041, 8044, 8128, 8230, 8233, 8384, 8387, 8701, 8811, 8812, 9420, 9423`: Raw SQL `substr(col, 1, 10)` range/overdue comparisons.
- `main.py:19883, 19892, 19901, 19954, 19959, 19964`: Dashboard today-totals raw SQL `WHERE substr(..., 1, 10) = ?`.
- `utils/datetime_format.py:130-159, 203, 234, 280`: `detect_date_calendar` guesses calendar origin by numeric year band (`1900..2199` Gregorian, `1430..1550` Hijri, `1300..1429` Jalali). Called also in `utils_and_widgets.py:458, 468, 1140, 1451`.
- Sort helpers: `utils/datetime_format.py:482` (`chronological_sort_key`), `main.py:1075` (`_report_sort_key`), `main.py:1127` (`_smart_table_sort_key`), `main.py:1181-1183, 4785, 14487, 19539, 19601, 19683, 19732, 19737`, `database.py:7928, 8290, 8784, 8792, 9459`.

### 2.3 Payment-State String Comparisons & Duplicated Helpers
- **Payment-state string matching:** `276` matching lines in `database.py`, `249` in `main.py`, `42` in `utils_and_widgets.py`, `16` in `utils/printing.py` (comparing Persian labels `"تسویه‌شده"`, `"تسویه جزئی"`, `"تسویه‌نشده"`, `"نقدی"`, `"چکی"`, `"اقساطی"` with inconsistent space/ZWNJ stripping).
- **Duplicated formatters / helpers:**
  - Digit conversion duplicated across 3 modules: `utils/datetime_format.py:95-107` (`normalize_digits`, `to_persian_digits`), `utils/printing.py:116-131` (`to_persian_digits`, `to_ascii_digits` — also maps `,` -> `٬`), `utils_and_widgets.py:335, 408-411` (`PERSIAN_ARABIC_MAP`, `normalize_digits`).
  - Bidi stripping duplicated across 3 modules: `utils/datetime_format.py:79` (`_BIDI_RE`), `utils/printing.py:66-73` (`isolate_bidi_dates`), `utils_and_widgets.py:343-353` (`bidi_isolate_text`, `strip_bidi_controls`).
  - Date addition duplicated: `utils/datetime_format.py:268-282` (`add_calendar_days`) vs `utils_and_widgets.py:451-472` (`add_jalali_months`, `add_jalali_days`).
  - Qt validity check duplicated: `utils_and_widgets.py:77-88` exports both `_qt_is_valid` and `qt_is_valid`; `main.py:96-97` imports both.
  - Extra-cost & settlement normalization duplicated/divergent across `add_purchase_invoice`, `_insert_sale_invoice_tx`, `_insert_service_invoice_tx`, `update_batch`, `update_sale`, `update_service_record`, `proforma_invoices`.

### 2.4 Direct Permission & License Checks
- `licensing/license_policy.py:604-641`: `is_feature_enabled_for_result`, `is_feature_enabled`, `is_write_allowed`.
- `database.py:30, 1077`: `ReadOnlyGraceError` + `_ensure_writable()`.
- `main.py:2120-2549, 2682-2988`: `_visible_employee_ids`, `_execute_scoped_query`, `_is_scoped_access`, `_is_full_admin`, `_require_license_feature`, `_require_license_write_allowed`, `_apply_employee_permissions` (plus 45+ inline `_require_license_*` call sites across `main.py:3669..19096`).

---

## 3. Verified Baseline Findings (Prompt 0 §0.5 & Prompt 1 §9–§10)

### Finding 1 — Version & Metadata Drift (`REQ-B01`, `REQ-B11`)
- **Evidence:** `VERSION:1` (`5.1.4`); `database.py:22` (`APP_VERSION = "4.8.4"`), `170` (fallback `"5.1.4"`), `25` (`SCHEMA_VERSION = 484`); `main.py:153` (`"5.1.4"`), `1710-1711` (`"نسخه 4.1.0"`); `licensing/device_identity.py:507`, `licensing/license_verifier.py:454`, `licensing/license_policy.py:234` (`"5.1.4"`); `tools/license_key_tool.py:303` (`"5.0.1"`); `scripts/build_nuitka.py:32`, `scripts/verify_nuitka_build.py:191`, `.github/workflows/ci.yml:169,344` (`"5.1.4"`); `README.md:13,109` (`Daqiq_5.0.1.exe`); `THIRD_PARTY_LICENSES.md:3` (`v4.9.0`, omits `hijridate`, `python-docx`, `lxml`); `troubleshooter/win_ui.py:1` (`v5.1.4`).
- **Impact & Consumers:** `.daqreq` exports, license `min_app_version`/`max_app_version` checks, CLI diagnostics, PE version resources, `app_config.json`, DB `settings`, and build artifact filenames can disagree.
- **Safe Remediation:** Centralize runtime `APP_VERSION` reading from `VERSION` with single fallback `"5.1.6"` (keeping `SCHEMA_VERSION` independent from semantic app version), and synchronize all CLI tools, scripts, CI, and docs.

### Finding 2 — Legacy Multi-State Settlement Shortcuts & UI/DB Overlap (`REQ-B02`, `REQ-B06`)
- **Evidence:** `main.py:5723-5774, 7093-7176, 8891-9001, 10235-10344` expose 3-way status (`تسویه‌شده`/`تسویه جزئی`/`تسویه‌نشده`) + 3 subtypes (`تسویه نقدی`/`تسویه چکی`/`تسویه اقساطی`) inline alongside `SettlementConfigDialog` (`utils_and_widgets.py:2263-2579`). Single-row edits in `main.py:6869-6921, 8740-8797, 11246/11325` drop check/installment/extra fields; `main.py:6716-6738, 8595-8617, 11214-11229` fail to restore installment/split/multi-check state (and `_on_srv_rec_selected` overwrites `pr_srv_paid` at `11227->10648->10845`). `database.py:894` returns `"تسویه‌نشده"` early even when `paid > 0`. `SettlementConfigDialog` lacks check row deletion/edit sync (`2381-2388`) and split-sum validation (`2479-2578`).
- **Impact & Consumers:** Editing an invoice silently discards settlement metadata or overwrites paid amounts; forms and reports disagree on partial/due/overdue state.
- **Safe Remediation:** Replace with unified 2-choice quick selector + single component-based detailed dialog + derived progress/timing state machine shared across purchases, sales, proformas, and services.

### Finding 3 — Non-Ledger Payment Persistence, Pending Cheque & Bounce/Recovery Gaps (`REQ-B03`)
- **Evidence:** `database.py:3950-3952, 5200-5202, 6236-6238` unconditionally force `paid_amount = total` and `settlement_status = "تسویه‌شده"` when `payment_type == "check"`, even if `check_status` is `"pending"` or `"bounced"`. `database.py:8297-8357` (`update_check_status`) never updates `paid_amount`, `settlement_status`, or `payments`, leaving bounced cheques showing `paid_amount = total` / `remaining_debt = 0`. `database.py:2604-2689` (`_reverse_existing_invoice_tx`), `4592-4605` (`update_batch`), `7684-7692` (`pay_installment`), and `8554-8562` (`pay_supplier_installment`) delete/overwrite payment records and `last_modified_by` / `paid_date`. `pay_installment` (`7695-7758`) caps line `paid_amount` on one row while incrementing `invoice_headers.paid_amount` by full `amt`. `main.py:11962-11967, 12441-12446, 12611-12628` omit revert-to-pending, reason/note, and `expected_row_version`.
- **Impact & Consumers:** Uncollected cheques inflate cash/settled totals; bounced cheques vanish from customer/supplier debt ledgers (`list_customers_with_ledgers`, `list_suppliers_with_ledgers`, `get_installments_overview`, Dashboard KPIs, Reports `۰/۱/۲/۹/۱۰/۱۲`); partial installment history and employee collection attribution (`get_employee_performance_report`) are overwritten.
- **Safe Remediation:** Introduce an append-only payment/reversal/bounce/recovery/allocation event ledger (`payment_events` or equivalent) and derive balances/settlement states deterministically from cleared/active events while keeping legacy DB upgrade backfill intact.

### Finding 4 — Ancillary Cost Allocation (`equal` Row vs Unit & `separate` Distortions) (`REQ-B04`)
- **Evidence:** `database.py:858-880` (`allocate_extra_cost`): `"equal"` mode sets `eff_w = [1] * n` (equal per invoice row rather than per physical unit `qty`). Under `"separate"`, `database.py:4096-4133, 5406-5425, 6372-6389` dump `hdr_extra_cost` onto the final row (`paid_amount > line_bill`, or inflating last service row `net_profit`) or drop it on partial payment. `database.py:3241, 3265` wipes `upgrade_cost_unit` during `_sync_invoice_header_after_delete_tx`. `database.py:4783` (`upgrade_batch_product`) adds `round_percentage_amount(added_cost_per_unit, profit_pct)` instead of `100 + profit_pct`.
- **Impact & Consumers:** `batches.unit_cost_price`, `suggested_sell_price`, `sales.unit_profit` / `total_profit`, `service_records.net_profit`, and `invoice_headers` diverge across reports and exports.
- **Safe Remediation:** Refactor `allocate_extra_cost` cleanly (unit-equal by physical `qty`, proportional by `unit * qty`, invoice-only `separate` without corrupting line cost/profit), conserving exact integer Tomans without duplicate allocation.

### Finding 5 — Service/Proforma Contract Mismatch & Name-Based Service Restoration (`REQ-B05`, Prompt 1 §9)
- **Evidence (Confirmed Exact Bug #1):** `main.py:10902-10916` calls `self.db.append_services_to_proforma(..., extra_cost_mode=...)`, whereas `database.py:9285-9299` defines `append_services_to_proforma` without `extra_cost_mode` -> guaranteed runtime `TypeError`! Furthermore, `database.py:9369-9378` updates `proforma_invoices.total_amount` / `extra_cost_total` without updating `settlement_status` / `paid_amount`, and `9303-9326` drops per-item settlement keys when creating a new proforma.
- **Evidence (Confirmed Exact Bug #2):** `main.py:11185-11192` (`_on_srv_rec_selected`) ignores `picked.get("service_id")` and matches `cb_srv_select.findText(srv_name)` by display name; when missing, it calls `self.cb_srv_select.addItem(srv_name, None)`, polluting `cb_srv_select` with an ad-hoc entry with `None` ID.
- **Related Proforma Defects:** `database.py:9577, 9637-9644` (`convert_proforma_to_sale`) checks `"settlement_status" in pi.keys()` which is always `True` for `SELECT *`, overwriting header partial settlement with item defaults; mixed conversion (`9769-9854`) drops service check metadata and rewrites `"check"` -> `"partial"`.
- **Safe Remediation:** Align `append_services_to_proforma` signature & settlement/extra-cost recomputation; restore service records strictly by stable `service_id` or immutable historical snapshot without mutating the catalog selector.

### Finding 6 — Ledger Tabs, Proforma Reset / `همه کالاها`, and Warranty Clearing (`REQ-B06`)
- **Evidence:**
  - Supplier/Customer ledgers (`main.py:11892-11983, 12371-12462`) lack a Cash/Non-Installment settlement tab; `customers_subtabs` title (`12468`) puts Installments first while `cust_detail_tabs` inserts `tab_csales` (`12394`) before `tab_cinst` (`12431`).
  - Proforma `_on_pf_prod_changed` (`main.py:9169-9200`) bypasses `_execute_scoped_query` and excludes `remaining_qty == 0` batches; `_clear_proforma_form` (`9685-9729`), `_clear_sale_form` (`7691-7758`), `_restore_persistent_sale_form` (`8374-8464`), and `_restore_persistent_batch_form` (`6578-6650`) leave stale cart/edit/version state.
  - `بدون گارانتی`: `_recalc_warranty_end` (`main.py:8165-8169`) and `_recalc_pf_warranty_end` (`9293-9299`) clear `dt_*_war_end` (`""`) when `days == 0` while leaving `dt_*_war_start` populated.

### Finding 7 — Canonical Mutable Time, Triggers, Bounds & Missing NTP (`REQ-B07`)
- **Evidence:** `database.py:1913-2017` uses `'localtime'` in all 40 triggers; `utils/datetime_format.py:542-557, 689-817` uses naive local `date.today()`/`datetime.now()` and `migrate_database_datetime` rewrites historical DB columns; `database.py:7850, 7974, 8041, 8230, 8701` and `main.py:19883-19964` use `substr(col, 1, 10)` string comparisons; `utils_and_widgets.py:1040-1044` restricts Jalali/Hijri min year to `1400` and `1463-1516` accepts invalid dates like `"00"`/`"1404/12/31"`; `2358, 2399` initializes `SettlementConfigDialog` dates without `parent`.
- **Safe Remediation:** Store immutable UTC instants + Gregorian date-only strings + immutable timezone snapshots; make calendar/time format display-only; enforce requested Jalali/Hijri/Gregorian picker bounds & validation; implement non-blocking NTP/timezone service per [NTP_RESEARCH.md](file:///d:/Projects/Antigravity/Daqiq/docs/engineering/release_5_1_6/NTP_RESEARCH.md).

### Finding 8 — Printing/Export Parity, RBAC Privacy & Digit Policy (`REQ-B08`)
- **Evidence:** `utils/printing.py:116-124, 289, 930` converts technical IDs/models/commas via `to_persian_digits`; `right_align_cols` (`188, 1043, 1718`) is dead; HTML vs Word layout/pagination diverges (`1105` vs `1671`, `1585`, `w:cantSplit` gaps); `export_spec_to_docx` (`1575-1577`) privacy probe omits metadata/summary/signatures. `exporter.py:181-186, 190-381` exports `unit_cost_price`, `purchase_unit_price`, `profit_pct` with zero RBAC check at the service boundary. `main.py:4848-4901` (4 Dashboard KPIs), `2842-2905` (`btn_b_cart_update`, `btn_batch_settlement_dlg`), `13341-14500` (Reports `۱۳` & `۱۶`), and `database.py:8046-8057` (`get_chart_analytics_data`) have RBAC/scope bypasses.

### Finding 9 — Security, Credential Store, Password Hashing & Clock Anchors (`REQ-B09`)
- **Evidence:** `database.py:466-491` (`SecureCredentialStore`) silently falls back to deterministic XOR (`FALLBACK:`) keyed from plaintext `db_path` JSON key; `database.py:830-834` (`hash_password`) uses unsalted SHA-256 (with raw-hash fallback at `main.py:1295, 15009`); `database.py:9-12` silently falls back from `sqlcipher3` to unencrypted `sqlite3`; `licensing/license_store.py:29, 62-66` uses hardcoded `HMAC_SECRET_CONSTANT`; `license_verifier.py:623-641` checks `NOT_YET_VALID` before `CLOCK_TAMPERED`; `license_policy.py:279-287, 633-641` uses single-tier HW match & stale `is_write_allowed()`; `troubleshooter/core.py:24-31, 403-427, 620` wipes clock anchors and sweeps unrecognized folders.
- **Safe Remediation:** Replace XOR fallback with authenticated fail-closed AEAD / OS protection + safe legacy vault migration; upgrade `hash_password` to salted PBKDF2/scrypt with seamless login upgrade; harden clock-anchor integrity and troubleshooter boundaries without invalidating valid installs.

### Finding 10 — CI/CD Verification & Release Safety Gaps (`REQ-B10`, `REQ-B11`)
- **Evidence:** `.github/workflows/ci.yml:303-313` scans only `SHA256SUMS.txt` instead of actual packaged binaries/files; `353-365` prints exe hashes without comparing `SHA256SUMS.txt` or verifying `default_taxonomy.json`; `213-278` runs DB startup smoke only (no E2E UI crawl); `407` uses `gh release upload --clobber`.

### Finding 11 — Additional Forensic Defects Discovered in Live Code
- **Destructive Cascade Deleting Active Debt:** `database.py:1661, 1770` (`installment_plans.customer_id ON DELETE CASCADE`, `supplier_installment_plans.supplier_id ON DELETE CASCADE`) and `delete_employees_batch(..., delete_related_data=True)` (`10067-10085`) leave orphaned `payments`/`checks`/`invoice_headers` and unreversed `upgrades`; `delete_sale` (`5849`) & `_delete_customers_tx` (`7476`) double-restore returned stock (`returned_qty > 0`).
- **Invoice Keying & Multi-Item Re-Anchoring Bugs:** `database.py:4135` (`hdr_inv_no` mismatch when `explicit_pinv=False`), `3175-3232` (`_reanchor_before_delete_tx` cross-invoice corruption), `3144-3168` (`_delete_linked_sales` skips header sync), `4193/5506/6465` (numeric invoice string collides with primary key `id`).
- **Thread-Local Encrypted Connection Lifecycle Bug:** `database.py:1032-1057, 1189-1203` (`close()`/`sync_database()` leave closed `cached_conn` in sibling threads; nested `get_connection()` commits outer transactions early).
- **UI/Widget Bugs:** `utils_and_widgets.py:784, 829-842` (`PriceInput._apply_auto_zeros` 1000x-multiplies edited/pasted numbers), `1027-1031` (`QuantitySelector.get_qty()` doesn't enforce `max_qty`), `main.py:4795-4797` (dead green mixed-balance color branch), `main.py:6156-6161` (batch cart overwrites manual `suggested_sell_price`), `main.py:11423/11466/11590/11685` (Upgrades orphan serial widget, Add/Edit collision, false insufficient-stock on edit, missing technician restore).

---

## 4. External Release Inputs & Seed vs. Built-In Constants Classification (Prompt 1 §12)

- **`default_taxonomy.json` (`4,410` lines, valid UTF-8 JSON):** Contains strictly product/service domain seed data — `categories` (10), `subcategories` (72 across categories, each ending in `سایر موارد`), `attributes` (202 definitions, 2,842 preset values, ending in `مشخصات`/`Specs`), `colors` (28), and `service_types` (2: `نرم‌افزاری`, `سخت‌افزاری`). Contains no version metadata and no permission/system roles. Loaded only externally via `utils/paths.py:get_default_taxonomy_path()` -> `database.py:load_default_taxonomy_from_seed()` (`595`, `2103`) on new DB initialization (`empty` fallback `{}` if file absent). **Preservation Mandate:** Existing user-facing taxonomy values must remain intact unless a specific requirement justifies modification.
- **Legitimate Built-In System Constants (Distinct from Seed Data):** `main.py:484-590` (`DEFAULT_ACCESS_LEVELS`, `DASHBOARD_PERMISSION_ACTIONS`, `PERMISSION_GROUPS`, `ROLE_PERMISSION_PRESETS`), `main.py:176-218` (`DASHBOARD_CARD_TOKENS`), `licensing/license_policy.py` (`ALL_LICENSE_FEATURES`, `FEATURE_LABELS_FA`), and `database.py` schema/config constants (`SCHEMA_VERSION`, `CONFIG_SCHEMA_VERSION`).
- **`VERSION` (`5.1.4` -> updated to `5.1.6` below), `requirements.txt` (`tzdata>=2024.1`, etc.), `requirements-build.txt` (`nuitka==2.8.10`, `ordered-set`, `zstandard`, `pytest`, `pytest-timeout`), `README.md`, `THIRD_PARTY_LICENSES.md`:** Verified; no downgrade permitted on dependencies or CI actions.

---

## 5. Post-Implementation Audit Coverage Manifest & Prompt 7 Fixes (`2026-12-16`)

All `66` non-test workspace files (`51` tracked + `3` new runtime modules `utils/i18n.py`, `utils/pricing.py`, `utils/settlement.py` + `12` docs in `docs/engineering/release_5_1_6/`, comprising `35` Python modules, `26` workflow/config/doc/engineering/taxonomy files, `5` binary/SVG assets) were audited after final `v5.1.6` edits via line-by-line review (including 6 fresh-quota line-by-line/contract audits plus post-final-edit delta audit across `database.py`, `main.py`, `utils/pricing.py`, `utils/settlement.py`, and `utils/datetime_format.py`), AST + `symtable` + static SQL `?`-placeholder bind checks (`0` issues across all `35` non-test `.py` files), static anti-pattern scans (`0` `migrate_database_datetime`, `0` `localtime`, `0` stale runtime version strings except historical `CHANGELOG.md` and `ordered-set>=4.1.0` in `requirements-build.txt`, `0` `sb.party_id`/`settlement_bundles.party_id`, `0` `gb_security`), `py_compile` (`35/35` non-test `.py` files), `troubleshooter.app --self-test` (`DAQIQ_TROUBLESHOOTER_SELF_TEST_OK`), offscreen `python main.py --ui-crawl` (`DAQIQ_UI_CRAWL_OK: tabs=13 reports=20`), live UDP/123 NTP re-validation (`ntp.iranet.ir` stratum 2, plus deduplicated `seen_ips` cycle check), and end-to-end DB + domain invariant probe (`DOMAIN_PROBE_OK=True`). `43` tracked files under `tests/` remain unread and unexecuted until Prompt 8.

| File | Final SHA-256 (2026-12-16) | Lines | Post-Edit Audit & Repair Summary | Status |
|---|---|---:|---|---|
| `main.py` | `a3dccd57304ece41e7b1ad73c853362b3d81f787f4d8dafeb1cb01fc5f1e0c9b` | 23,114 | Full line-by-line audit + post-final-edit fixes: `verify_password` import, detached cart translation/button polish (`btnEdit`/`btnDanger`), `gb_login_policy`/`gb_db_pwd`/`gb_auto_bk` RBAC & `_save_general_settings` write check, `_open_license_dialog` bilingual theme btn, `_apply_loaded_bundle_to_form` `None` guard, `vc_batch_buy`/`vc_batch_paid` live wiring, `_remove_selected_*_cart_item` index/dirty reset (`batch`/`sale`/`pf`/`srv`), `_update_selected_batch`/`_update_selected_sale` raw cart + `extra_cost_share` + single-item extra routing + `_reset_sale_after_submit`, `incidental_costs` extra-cost guards on proforma/service, `_on_upgrade_selected` `None` `part_batch_id` guard, `_export_current_report` draft columns, Employee Performance profit col masking & EN/cal/TZ Excel export, `_selected_ntp_server_text` & pre-form NTP configure, `_do_restore_backup` auth escalation fix, `_refresh_dashboard` UTC `purchase_date` bounds, `--ui-crawl` runner. | `DONE` |
| `database.py` | `55b369721dcf312c9418a3320cee1aad16c168a83444720b8a46d0b1cf6c600e` | 14,382 | Full line-by-line audit + post-final-edit fixes: `get_connection` close-on-error (encrypted + unencrypted), `sync_database` close before `wal_checkpoint(TRUNCATE)`, `batches.payment_type` & `payment_events.event_type` (`'overpayment_credit'`) CHECKs, `_sync_invoice_header_after_delete_tx` surviving-row bundle/profit sync, `add_purchase_invoice` unified `hdr_inv_no`, `recalculate_purchase_extra_cost` & `update_batch` `separate` mode preservation, `add_sale_invoice` `hdr_extra_cost > 0` item-extra clearing & `warranty_months` int guard, `_insert_service_invoice_tx` `l_cap` `separate` fix, `_delete_customers_tx` bundle/event cleanup, `reallocate_invoice_settlement` pending slot cleanup, `append_services_to_proforma` extra-cost/total sync, `convert_proforma_to_sale` bundle preservation + `extra_cost_share` + mixed-bill `item_prod_extras` + canonical `_canon_greg`, plus prior schema/security/ledger hardening. | `DONE` |
| `utils_and_widgets.py` | `2c22d9ef0ff414004e438f90751ae3b2547f2b4a51dc6c65a45dda7a5d1b6642` | 3,616 | Fixed `#btn*:disabled` specificity, `JalaliCalendarDialog` wrap/bounds, `HoverSidebarTabsWidget` LTR/RTL, `SettlementConfigDialog` minSize/theme/bounced-check exclusion/empty validation. | `DONE` |
| `utils/printing.py` | `e8cc6aeae24c82820912596285cdd00b945c6d9cd20be3fe31a0946d6450ac5b` | 3,035 | Added metadata/summary/signature checks to DOCX privacy guard, EN report title handling, supplier credit line, clean widget cleanup. | `DONE` |
| `utils/settlement.py` | `26af6a5895a8663b692cf4a33b4144fdb71cb13903975927254d528ebe5ed829` | 1,552 | Exported `EVENT_ADJUSTMENT` & `EVENT_OVERPAYMENT_CREDIT`, fixed `reallocate_remaining_obligation` bounced-check/unpaid-slot double-counting while retaining immutable history; verified 3-day date grace & 72h rule. | `DONE` |
| `utils/datetime_format.py` | `64ccafcf17e29d576b6ba00877a65059ccb454ffdfc98a6ddba56fc65fd88c5f` | 1,221 | Immutable UTC + Gregorian date-only + `Asia/Tehran` default TZ snapshots + verified `ntp.iranet.ir` SNTP quorum with IPv4 DNS deduplication before `MAX_SERVERS_PER_CYCLE = 4`. | `DONE` |
| `utils/i18n.py` | `fc8b39406a96b7eba2d2b911bd39f9e09ff2f76b430158a2fa54d81651d0aaf9` | 670 | Complete central Persian/English catalog including emoji tabs, buttons, topbar theme/table-width/print tooltips, and report headers (`MISSING_EN_REPORT_KEYS: 0`). | `DONE` |
| `utils/pricing.py` | `e63730483d56555ab9dcb6e0c4b18af7bb2d0b81bfeaf8adfb896aaaa1d3ac72` | 566 | Exported `CHOICE_MARKUP`, `CHOICE_SETTLED_CREDIT`, `CHOICE_DISCOUNT`, `CHOICE_PARTIAL_DEBT` after `VAR_*` definitions; authoritative integer-Toman variance, unit-equal/proportional/separate allocator, Light/Dark directional polarity. | `DONE` |
| `exporter.py` | `1d17cc682b3f067e298f288f959e44cfc9a114a5ab253b924fab0e6adf746af5` | 494 | Fixed `NameError: out_headers`, UTC-resolved Excel filename clock, `display_timezone` rendering, service-boundary partner privacy. | `DONE` |
| `charts/native_charts.py` | `446ef5ad8c1c15a6f23e3d3a69c41d04e57d1bba1f2826cb17991591f302faf1` | 672 | Guarded `NaN`/`Inf`, fixed donut empty state, added LTR layout for `en`, protected `QPainter.end()` & `buf.close()`. | `DONE` |
| `licensing/*` (10 files) | `license_policy`: `b1008c6dc50f8a0d63686f4d38863313d8b8eafa797803d7d785659eef2a6e64`; `license_dialog`: `99ced747d3ea88ad968343283c83b61ef1146d7f279cb3c93c9e62d8ab226002` | 4,768 | Hardened `CLOCK-V4` DPAPI, caught `StorageError`, Win32 HW tier fallback, detailed `en` messages & bilingual UI. | `DONE` |
| `troubleshooter/*` (6 files) | `core`: `7fba521961a8cff109534d5c9a9bc21820c99c233d7f7d81be1a5850d07550ab`; `win_ui`: `1db42bba9de19118384a3c03cbec767bc5852920e53d8e9dd91b8818772399bb` | 1,417 | Fixed `IDOK`/`IDCANCEL`, Nuitka onefile `app_config.json` path, safe `backup_dir` preservation, `--self-test` OK. | `DONE` |
| `.github/workflows/ci.yml` | `0e1d60b794aac853a14e17e23b64fc356be0856dbee10c67a65900fa24435eb8` | 479 | Updated `5.1.6` fallbacks, full `dist/` binary/secret/allowlist scan, byte-for-byte `SHA256SUMS.txt` verification (incl. `default_taxonomy.json`), `--ui-crawl` E2E compiled gate, v5.1.6 PR text, removed `--clobber`. | `DONE` |
| `scripts/*`, `tools/*`, `README.md`, `THIRD_PARTY_LICENSES.md`, `docs/LICENSE_PROTOCOL_V1.md` | `VERSION`: `cd8e0a831e4a4961da73d30448ad78c86a35cf44ba9ea13cfc1fb00d03d9b0d0`; `default_taxonomy.json`: `9b6856a6a306a431512d495255113f2c08668666d238c5731e91eae81446ea41` | — | Synchronized `5.1.6` across build/key tools, docs, `SHA256SUMS.txt` Troubleshooter guard; verified CI `@v7`/`@v8` & `nuitka==2.8.10`. | `DONE` |

---

## 6. Review Prompt F — Final Convergence Coverage Manifest & SHA-256 (`2026-12-24`)

*(Strictly static review; zero tests, `py_compile`, builds, or app launches executed. `43` tracked `tests/` files remain unread and unexecuted. `25` unmodified tracked non-test files are byte-identical to Prompt 1 base `7efa527`.)*

| Path | Type | Lines | Final SHA-256 | Gap-Free Ranges Read in Prompt F / Prior Gate |
|---|---|---:|---|---|
| `.github/workflows/ci.yml` | Modified | 483 | `ace6be4a254de9d79bbf1c0a38efd525f71d48ac13d34e1446c065d9c195f5e7` | `1-483` (`1d40265e` + Prompt F delta verifier `74e9ea03` + `-e` PEM grep verified `GREP_EXIT=1`) |
| `CHANGELOG.md` | Modified | 280 | `03276b9bd7f4ed737d4a18f40b2561b4c687fa9cdf3e12a12ee6c25a81047d57` | `1-35` (`4af9b879` verified 5.1.6 notes) |
| `README.md` | Modified | 117 | `572f416388421d359859448acf7362df82ad0779bd70e12dfdc2445b45cbfddd` | Full `git diff` + Prompt 1 `1-117` |
| `THIRD_PARTY_LICENSES.md` | Modified | 54 | `928b83c053c3e22fe434e24f4040c80911dced98591cd0d90d707ee19292406d` | Full `git diff` + Prompt 1 `1-54` |
| `VERSION` | Modified | 1 | `cd8e0a831e4a4961da73d30448ad78c86a35cf44ba9ea13cfc1fb00d03d9b0d0` | `1-1` (`5.1.6`) |
| `charts/native_charts.py` | Modified | 690 | `14e28ed4830010eb18487dc532e5f22d24e280c3f9602ae8df7bac31020a34b8` | `1-690` (`ea2a6233` + `74e9ea03`) |
| `database.py` | Modified | 14,426 | `2d04b79d1bfd621a38e2707105642e465d087a894f65c458a334bb0d8d41bab8` | Prior P7 full read + Prompt C/D/E/F deltas (`13024-13036` verified `74e9ea03`) |
| `datetime_format.py` | Modified | 42 | `8d022e6ae87362899efb6ef21e9e561c006dce4de51eb8b908bc1cb30f4ec2bc` | Full `git diff` + Prompt 1 `1-27` |
| `default_taxonomy.json` | Modified | 4,412 | `9b6856a6a306a431512d495255113f2c08668666d238c5731e91eae81446ea41` | Full `git diff` (+2 caption keys) + Prompt 1 `1-4410` |
| `docs/LICENSE_PROTOCOL_V1.md` | Modified | 95 | `80c81d28e8c92838f968ccb9866c4a422e827ed8a59c4c03dd6bfe08c5c8f431` | Full `git diff` + Prompt 1 `1-95` |
| `exporter.py` | Modified | 547 | `65bbd7ca154d7aaa9cc8279b1dcd1161a8a7b26d20ed45ab42859098240485bf` | `1-547` (`ea2a6233` + `74e9ea03`) |
| `licensing/device_identity.py` | Modified | 568 | `7a1bcb611b0cd17d73d58c26fc559e0722e1c9b1adfc3c5ef20a70fcf33b4810` | `1-568` (`1d40265e` + `74e9ea03`) |
| `licensing/license_dialog.py` | Modified | 1,603 | `8e523b2850bc77e0cd80fd527e454571196bd365beca259c43dfb13dd847b511` | `1-1603` (`240cc26a`) |
| `licensing/license_policy.py` | Modified | 675 | `5361ab9e285257146353140a87238761905d6c5c162b1117e5432e64220c82aa` | `1-675` (`1d40265e` + `74e9ea03`) |
| `licensing/license_store.py` | Modified | 443 | `79d890f43177d2020f98c51fea0b8af92d8e22f2300b0aabc3a72b005a3c1885` | `1-443` (`1d40265e` + `74e9ea03`) |
| `licensing/license_verifier.py` | Modified | 800 | `ded44dabfa210f535adc080316d06c7c5f052242849355b1309b9b1ec01d5852` | `1-800` (`1d40265e` + `74e9ea03`) |
| `main.py` | Modified | 23,306 | `ee379b6d0fceb7f16c99516ec91d8c05bd7e8e7d756991965e85711117c239bb` | Prior P7 full read + Prompt C/D/E verifier checks (`e816248d`, `bf3b58c9`, `82c1f45a`) |
| `requirements.txt` | Modified | 12 | `31f4c4417752d0a741fdafed4a2270009273fee7f6747ac8728008f1b5c07fe3` | `1-12` (`git diff` verified `tzdata>=2024.1`) |
| `scripts/build_nuitka.py` | Modified | 273 | `df54e6a0b23c558f175a3edf59e37bf3bcda3a798add72beff140ec2c9a2cea5` | `1-273` (`1d40265e`) |
| `scripts/verify_nuitka_build.py` | Modified | 217 | `f004cb71dcbddc200908f0a173237398179ac21bd95e4b58e0cf66cd2dd930d4` | `1-217` (`1d40265e` + `74e9ea03`) |
| `tools/license_key_tool.py` | Modified | 357 | `be3868c2ee638cb387d3c52bd561806484db5f884ee2ef86242dc9f8a9faa58e` | `1-357` (`1d40265e`) |
| `troubleshooter/core.py` | Modified | 648 | `4e2be558b4895a5160b3567f22992dfa1be84d37e7c005f8299d6f4eb6f709db` | `1-648` (`ea2a6233`) |
| `troubleshooter/win_ui.py` | Modified | 800 | `396148efb08e31baa9cc6ec14701575947a609c8e35379f90049859c2a95d889` | `1-800` (`ea2a6233` + `74e9ea03`) |
| `utils/datetime_format.py` | Modified | 1,262 | `9dc54ac37dfe6a5cc97c6f890f369f9ff5a7a5bd1a3b4b3fcb28f8261d20c9fc` | `1-1262` (`95fad5aa` + `74e9ea03`) |
| `utils/i18n.py` | Untracked (New) | 682 | `d6325bd46b0f3146b2a018ba8c88bfa3a2ed846635af323890a51ce7deb76e0c` | `1-682` (`ea2a6233` + `74e9ea03`) |
| `utils/pricing.py` | Untracked (New) | 567 | `fc1c9607976ca31393d097d5a7c4bed800bdedbb2208f14bc5a9ed429f88289c` | `1-567` (`95fad5aa` + `74e9ea03`) |
| `utils/printing.py` | Modified | 3,125 | `b2dd1b2c6595ea71baa920003cc55df4bddbe9308ca59618485a07bf98d23b62` | `1-3125` (`240cc26a` + `74e9ea03`) |
| `utils/settlement.py` | Untracked (New) | 1,566 | `5a4329c752f6bc8512d60bd9df5396680bcb9442a6eda35cf9d09b8c4d7947aa` | `1-1566` (`95fad5aa` + `74e9ea03`) |
| `utils_and_widgets.py` | Modified | 3,668 | `bf8b3ac0caf4faaeb1a43643c518faea5a746fb6698da655ed4dda2ad2b80a6f` | Prior P7 full read + Prompt D/E delta checks (`82c1f45a`, `e816248d`) |
