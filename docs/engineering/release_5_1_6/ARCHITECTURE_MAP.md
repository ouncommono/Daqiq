# Architecture & Forensic Data-Flow Map — Daqiq v5.1.6

Comprehensive end-to-end call/data-flow map across all 11 subsystem areas (`main` @ `7efa527`), plus the dependency-ordered 6-stage `v5.1.6` refactoring plan (`ADR-013`).

---

## 1. Startup, DB Creation/Selection, SQLCipher, Concurrency & Backup/Restore
- **Entry & CLI Fast Paths (`main.py:20244-20433`):** `--print-paths` -> `utils.paths.format_resolved_paths_report()` (`utils/paths.py:216-229`) -> exit `0`. Otherwise `install_native_fault_and_qt_loggers()` (`main.py:758-799`), `QApplication`, `install_global_exception_hooks()` (`875-900`), `--smoke-launch-db` (`20121-20241`), `LicenseService` gate (`20329-20376`).
- **DB Bootstrap & Unlock (`main.py:1725-1795`, `database.py:358-569, 1107-1280`):**
  - `select_startup_database_path()` -> `app_config_has_database_selection()` (`database.py:622-634`) -> `_is_valid_sqlite_database_file()` (`1307-1339`) -> `DatabaseBootstrapDialog` (`1549-1722`) -> `create_and_initialize_database()` (`database.py:358-378`) or open existing.
  - `DatabaseManager.__init__` (`1147-1175`): `is_database_file_encrypted()` -> `auto_unlock_if_permitted()` -> `SecureCredentialStore.retrieve_database_credential()` (`534-549`, DPAPI + weak `FALLBACK:` XOR) or 3-attempt `DatabasePasswordDialog` (`main.py:1342-1398`).
  - **Engine & Concurrency:** `sqlcipher3` (fallback stdlib `sqlite3` at `database.py:9-12`). `is_network_database_path()` (`106-127`) selects `DELETE + synchronous=FULL + locking_mode=NORMAL` on UNC/mapped drives vs `WAL` locally. `run_write_transaction()` (`1215-1235`) uses `BEGIN IMMEDIATE` + 8-retry jittered backoff + OCC `row_version` across 18 tables (`ROW_VERSION_TABLES`, `130-149`); 4s `poll_external_data_version()` (`1237-1263`, `main.py:3415-3429`).
- **Schema Validation & Backup/Restore:** `init_db()` (`database.py:1282-2123`) checks `PRAGMA user_version == 484`, validates `EXPECTED_SCHEMA_COLUMNS` (`177-214`), creates 24 tables / 1 view / 40 `'localtime'` triggers / 82 indexes. `create_backup` (`6805-6984`) uses `sqlite3.Connection.backup` + rotation; `restore_backup` (`6987-6998`) backups then `shutil.copyfile`. `set_database_password` / `change_database_password` / `remove_database_password` (`7101-7264`) rekey via `sqlcipher_export` / `PRAGMA rekey`.

## 2. Products, Batches, Purchases, Sales, Carts, Proformas, Services, Upgrades & Returns
- **Products (`main.py:4927-5310`, `database.py:2865-2991, 3396-3410`):** `add_product` (`SKU-1001`), `update_product`, `delete_product` / `delete_products_batch` (`9861-9877`). `lookup_by_serial_or_barcode` (`2993-3068`) supports keyboard-wedge barcode scanning in Batches/Sales/Proformas.
- **Purchases & Supplier Invoices (`main.py:5677-7015`, `database.py:3640-4629`):** `_stage_batch_item` -> `_batch_cart_items` -> `_save_new_batch` -> `db.add_purchase_invoice` (`3798-4187`, `PINV-1001` + `B-1001`), allocating `extra_cost_total`, inserting `batches`, `invoice_headers`, `payments`/`checks`/`supplier_installment_plans`. Edit via `update_purchase_invoice` (`conflict_resolution="replace"`) or single-row `update_batch` (`4442-4611`). Delete via `delete_full_invoice` / `delete_batches_batch`.
- **Upgrades (`main.py:11397-11792`, `database.py:4632-4876, 9965-10009`):** `upgrade_batch_product` deducts `part_batch_id` stock (`AND remaining_qty >= ?`), adds `added_cost_unit` to `target_batch_id`, updates `final_specs`. Latest-only edit/revert enforced (`revert_upgrade` / `revert_upgrades_batch`).
- **Sales & Returns (`main.py:7019-8833`, `database.py:4879-5875`):** `_stage_sale_item` -> `_sale_cart_items` -> `_save_new_sale` -> `db.add_sale_invoice` (`INV-1001`), deducting `batches.remaining_qty`, creating `sales`, `invoice_headers`, `payments`/`checks`/`installment_plans`. Edit via `update_sale_invoice` or `update_sale`; delete restores stock (buggy when `returned_qty > 0`).
- **Proformas (`main.py:8837-10180`, `database.py:8852-9856`):** `add_proforma_invoice` (`PI-`), `update_proforma_invoice`, `append_services_to_proforma` (contract mismatch with `extra_cost_mode` at `main.py:10910`), atomic CAS `convert_proforma_to_sale` (`WHERE id=? AND status='open' AND row_version=?`) creating `sales` and/or `service_records`.
- **Service Desk (`main.py:10184-11393`, `database.py:5878-6659`):** `service_catalog` + `service_price_history` (`SVC-`) and `service_records` (`SINV-` via `add_service_invoice` / `update_service_invoice` / `update_service_record` / `delete_service_records_batch`).

## 3. Financial Tables, Payments, Cheques, Installments, Ledgers, Dashboards & Reports (Actual Semantics)
- **`invoice_headers` (`database.py:1697-1724, 2742-2813`):** Invoice-level aggregate (`total_amount` = sum of line totals + `extra_cost_total`; `paid_amount` = total invoice payment; `extra_cost_mode`). In `"separate"` mode, `invoice_headers.total_amount` includes `extra_cost_total` while line rows exclude it; on `"تسویه‌شده"`, loops dump leftover `extra_cost_total` onto the last line's `paid_amount` (and `net_profit` in services).
- **`batches`, `sales`, `service_records`:** Store per-line values and duplicate settlement fields. Currently force `paid_amount = total` and `"تسویه‌شده"` at insert time even when `check_status` is `"pending"`/`"bounced"`.
- **`payments` (`1614-1625`):** Mutable table (`DELETE`+`INSERT` on edits/reversals); omitted for cheque invoices.
- **`checks` (`1667-1694, 8222-8357`):** Tracks `direction` (`receivable`/`payable`), `status` (`pending`/`cleared`/`bounced`). `update_check_status` mutates status strings only—never adjusts `paid_amount`, `settlement_status`, or `payments`.
- **`installment_plans`/`installment_payments` & `supplier_installment_plans`/`supplier_installment_payments`:** Single-row mutable `paid_amount`, `paid_date`, `last_modified_by` per slot; partial second payments overwrite prior date/operator.
- **Ledgers, Dashboards & Reports:** `list_customers_with_ledgers`, `list_suppliers_with_ledgers`, `get_installments_overview`, `get_supplier_installments_overview`, `get_checks_overview`, `_refresh_dashboard`, `_update_report_live` (17 built-in + custom reports), `get_chart_analytics_data`, `get_employee_performance_report`.

## 4. Pricing, Discounts, Markups, Ancillary Costs & Rounding
- **Ancillary allocation via `allocate_extra_cost` (`utils/pricing.py`, delegated by `database.py`)** (`proportional`, unit-equal, `separate`), plus single canonical `Decimal` `ROUND_HALF_EVEN` `round_integer_division` / `round_percentage_amount` (delegated by `database.py`). See [PRICE_REFERENCE_MATRIX.md](file:///d:/Projects/Antigravity/Daqiq/docs/engineering/release_5_1_6/PRICE_REFERENCE_MATRIX.md).

## 5. Dates, Calendars, Sorting, Filters, Clocks & Migrations
- `utils/datetime_format.py` (`NtpTimeService`, canonical UTC + Gregorian date-only + `Asia/Tehran` default + `expected_tx` / backoff / `quality`), `JalaliDateEdit`/`JalaliCalendarDialog` (with `_resolve_ancestor_timezone` & `_resolve_ancestor_language`), 3-way display-scope prompt (`_save_general_settings`). Legacy `migrate_database_datetime` & `'localtime'` triggers removed; `restore_backup` verifies `PRAGMA user_version == SCHEMA_VERSION` pre-copy and `main()` catches `IncompatibleDatabaseError` safely. See `ADR-010`.

## 6. Taxonomy (`default_taxonomy.json`), Editors, Staging & Seed Paths
- External seed: `utils/paths.py:get_default_taxonomy_path()` -> `database.py:load_default_taxonomy_from_seed()`. Staged UI editing via `CatalogSettingsState` + `SettingsSnapshot` + `DynamicSpecsWidget` / `DynamicAttributeValuesWidget`.

## 7. UI Components, RTL, Themes, Navigation, Tooltips & Dialogs
- `HoverSidebarTabsWidget` (13 tabs), `PriceInput`, `WarrantyLineEdit`, `SearchableComboBox`, `QuantitySelector`, `SettlementConfigDialog`, `apply_dialog_theme`, `_apply_styles`, `_MessageBoxPolisher`, `mixed_bidi_tooltip`.

## 8. Reports, Charts, Excel, JSON, PDF, Word, Print & Data-Leak Boundaries
- `utils/printing.py` (`PrintDocumentSpec` -> HTML/PDF/Print & OOXML `.docx` with aligned `force_tech_ascii`/`lang`, 96dpi vs `Mm` chart width, `#fafafa` zebra, single `w:tblBorders` `sig_tbl`, notes align, `8.5pt` footer, ZWNJ/Arabic-normalized `assert_no_internal_cost_leakage`), `charts/native_charts.py` (`NativeChartWidget` wired to `settlement_domain.get_status_color_spec` with EN->FA lookup), `exporter.py` (`export_safe_inventory_excel`, `export_table_to_excel` with optional service-boundary RBAC via `db.get_employee_permission_grants`).

## 9. Translations, Permissions, Roles, Data Scopes & License Entitlements
- `licensing/license_policy.py` (10 core tabs + 24 sub-features), `main.py` RBAC (`DEFAULT_ACCESS_LEVELS`, `PERMISSION_GROUPS`, `ROLE_PERMISSION_PRESETS`, `_execute_scoped_query`, `_apply_employee_permissions`), `database.py:ReadOnlyGraceError`.

## 10. Signing Keys/Shards, Ed25519, Hardware ID, Clock Guard & Troubleshooter
- `tools/build_key_shards.py` -> `licensing/_embedded_keys.py` -> `licensing/keys.py`; `licensing/license_verifier.py`; `licensing/device_identity.py` (Win32 SMBIOS `RSMB`); `licensing/license_store.py`; `licensing/license_policy.py` (rejects saving `EXPIRED` over valid disk license; live `is_write_allowed()` re-check); `licensing/license_dialog.py` (case-insensitive `.daqlic`/`.lic`/`.json` drag-and-drop filter); `troubleshooter/{core.py, win_ui.py}` (zero-Qt, allowlisted path cleanup preserving unknown files/DBs/backups, native scrollable `EDIT` + `OPAQUE` brush + safe `cancel_key` on Esc/X).

## 11. GitHub Actions, Build Stages, Dependencies, Artifacts, PR & Release
- `.github/workflows/ci.yml` (`validate-and-test` -> `build-nuitka-standalone` -> `build-nuitka-onefile` -> `publish-release`), `scripts/{build_local.py, build_nuitka.py, verify_nuitka_build.py}` (with `--include-package=tzdata`, `--include-package-data=tzdata`, and standalone `zoneinfo/.../Tehran` verification).

---

## 12. Dependency-Ordered 6-Stage Refactoring Plan (`ADR-013` Sequencing Rule)

```text
Stage 1: Audit & Design [DONE]
  └── Complete forensic audit, atomic R0-R10, 10 ADRs, Domain Rules, Price Matrix, Target DB Contract
        │
Stage 2: Core Shared Services & Contracts Stabilization
  ├── Central version loader (VERSION = "5.1.6" decoupled from SCHEMA_VERSION)
  ├── Shared i18n/glossary catalog + ASCII-tech-ID vs locale-number formatting policy
  ├── Canonical UTC / Gregorian date / TZ / non-blocking NTP service + strict picker bounds
  ├── Authoritative pricing/variance engine + unit-equal/proportional/separate ancillary allocator
  └── Derived settlement-progress & timing state evaluator + payment-component model
        │
Stage 3: Domain Layer, Security Hardening & UI Workflows (Against Repository Interfaces)
  ├── SecureCredentialStore (fail-closed, no XOR), salted PBKDF2 hash_password, SQLCipher fail-closed
  ├── Licensing/Clock/Troubleshooter hardening (multi-tier HW, clock-tamper ordering, anchor safety)
  ├── Purchases, Sales, Proformas (append_services_to_proforma, ID/snapshot restore, reset, warranty)
  ├── Service Desk consolidation + Upgrades cost/margin/UI fixes + SettlementConfigDialog 2-choice UI
  ├── Supplier & Customer ledgers (Cash tab, tab order, party-ID isolation, bounce/recovery, colors)
  └── Staged Taxonomy settings, Theme tokens / glass buttons, Mixed-bidi tooltips
        │
Stage 4: Physical Database Schema, Constraints, Triggers & Persistence Finalization
  ├── Remove legacy pre-5.1.6 migration code; implement clean incompatible-DB safe rejection
  ├── Finalize physical tables (`payment_events`, fixed FKs/CHECKs, UTC triggers, indexes)
  └── Freeze EXPECTED_SCHEMA_COLUMNS & SCHEMA_VERSION, wire all Stage 2-3 repository implementations
        │
Stage 5: Read Projections, Reports, Charts, Exports & Printing Rebuild
  ├── Rebuild all 17+ Reports, Custom Report Builder, Charts (payment_mix, time_trend), Employee Perf
  ├── Enforce RBAC/data-scope/privacy checks inside database.py & exporter.py below UI
  └── Align HTML/PDF vs Word OOXML PrintDocumentSpec parity + full customer privacy probe
        │
Stage 6: Whole-Project Consistency, Docs, CI/CD, Source Review & Prompt 8 Verification
  ├── Synchronize docs (README, THIRD_PARTY_LICENSES, CHANGELOG, LICENSE_PROTOCOL_V1)
  ├── Harden ci.yml & verify_nuitka_build.py (full SHA256SUMS verify, artifact scan, E2E UI crawl, no --clobber)
  ├── Complete gap-free post-edit re-read of every modified production file & callers/callees
  └── Prompt 8: Inspect & run full pytest suite + local/CI build + open PR + v5.1.6 Latest release
```
