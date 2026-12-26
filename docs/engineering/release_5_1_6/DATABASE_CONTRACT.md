# Physical Database Contract — Daqiq v5.1.6 (FROZEN `SCHEMA_VERSION = 516`)

> **Sequencing Status (`ADR-013`):** **FROZEN (`SCHEMA_VERSION = 516`, `PRAGMA user_version = 516`)** following stabilization of business rules, settlement components/events, pricing variance, service identity, and canonical time/timezone snapshots.

---

## 1. Compatibility & Fresh-DB Policy (`R0.1`, `R0.2`)

- **No Legacy DB Migration:** All pre-v5.1.6 schema migration blocks (`v5.0.3 -> v5.1.0` alter code, `migrate_database_datetime` DB-rewriting calls) are completely removed.
- **Independent Schema Version:** `SCHEMA_VERSION = 516` (`PRAGMA user_version = 516`), strictly decoupled from semantic `APP_VERSION` (`"5.1.6"`).
- **Non-Destructive Rejection:** Opening any `.db` file with `existing_tables` and `PRAGMA user_version != 516` (or failing `validate_schema_column_order`) leaves the file and all backups untouched and raises `IncompatibleDatabaseError`.

---

## 2. Canonical Time, Date, Timezone Snapshots & Money Types (`ADR-005`, `ADR-010`)

| Data Category | Canonical Storage Format | Examples | Triggers / Parsing Rules |
|---|---|---|---|
| **Money (`int64`)** | `INTEGER` (Tomans, signed 64-bit, zero floats) | `15000000` | Enforced via SQL `CHECK` & `_sqlite_integer` |
| **Event / Audit Instants** | `TEXT` UTC ISO-8601 (`YYYY-MM-DDTHH:MM:SS.fffZ`) | `2026-12-15T02:54:23.505Z` | Triggers use `strftime('%Y-%m-%dT%H:%M:%fZ', 'now')` (NO `'localtime'`) with monotonic `+2ms` `updated_at` guard plus `trg_{table}_created_at_immutable` preserving `OLD.created_at`. *(Note: `batches.purchase_date` also stores canonical UTC ISO-8601 `_canon_utc`; dashboard/report range filters compare canonical UTC bounds `(utc_start, utc_end)` with `<=10`-char legacy Gregorian fallback.)* |
| **Business / Due / Warranty Dates** | `TEXT` Gregorian date-only (`YYYY-MM-DD`) | `2026-12-15` | Lexicographical SQL indexing + exact 3-day grace window in saved `due_timezone` (`upgrades.upgrade_date`, `valid_until`, `warranty_start`/`warranty_end`, `due_date`, `cleared_date`, `paid_date`) |
| **Immutable Timezone Snapshots** | `TEXT NOT NULL DEFAULT 'Asia/Tehran'` (`due_timezone` / `timezone_snapshot`) | `Asia/Tehran` | Stored on `checks`, `installment_plans`, `installment_payments`, `supplier_installment_plans`, `supplier_installment_payments`, `invoice_headers`, `proforma_invoices`, `payment_events` at creation |

---

## 3. Physical Schema Summary (Exact Column Contract Enforced by `EXPECTED_SCHEMA_COLUMNS`)

1. **`payment_events`**: Append-only event ledger (`event_uid UNIQUE`, `ref_type`, `ref_id`, `invoice_number`, `component_id`, `event_type IN ('payment','scheduled','allocation','reversal','bounce','recovery','cancel','adjustment','overpayment_credit')`, `method IN ('cash','check','installment')`, `amount`, `affects_settled IN (-1,0,1)`, `direction IN ('receivable','payable')`, `party_id`, `occurred_at_utc`, `due_date`, `due_at_utc`, `operator_id`, `operator_name`, `reference`, `note`, `linked_event_id`, `check_id`, `installment_slot_id`, `timezone_snapshot`, `due_timezone`, `created_at`, `updated_at`).
2. **`settlement_bundles`**: Component collection & derived `progress_state` / `timing_state` / `overpaid_credit` cache per `(ref_type, invoice_number)`.
3. **Due-bearing tables (`checks`, `installment_plans`, `installment_payments`, `supplier_installment_plans`, `supplier_installment_payments`)**: Include `due_date` (`YYYY-MM-DD`) + immutable `due_timezone TEXT NOT NULL DEFAULT 'Asia/Tehran'`; `get_installments_overview()`, `get_checks_overview()`, and party ledgers evaluate overdue strictly via `settlement_domain.evaluate_due_timing(..., tz_name=row["due_timezone"])`.
4. **Payment-type constraints (`batches`, `sales`, `service_records`, `proforma_invoices`, `proforma_items`)**: Standardized `CHECK (payment_type IN ('cash', 'check', 'installment', 'partial', 'mixed'))`.
5. **Security & FK Integrity (`employees`, `SecureCredentialStore`, `installment_plans`)**: Employee passwords use salted `pbkdf2_sha256$600000$...` with transparent legacy rehash-on-login; `SecureCredentialStore` uses Windows DPAPI exclusively (zero XOR fallback, fail-closed); `installment_plans.customer_id` and `supplier_installment_plans.supplier_id` both use `ON DELETE SET NULL`; DDL `settlement_status` defaults use canonical spaced `'تسویه شده'`.
6. **Backup Restore Pre-Copy Validation (`restore_backup`)**: Validates `PRAGMA quick_check` **and** `PRAGMA user_version == SCHEMA_VERSION` on `chk_conn` before `create_backup()` or `shutil.copyfile()`, raising `IncompatibleDatabaseError` (formatted with dynamic `{APP_VERSION}`) without mutating the live DB or backup. *(Schema `516` unchanged in Prompt E.)*

---

## 4. Complete Per-Table Date / Time / Timezone-Snapshot Classification (`Prompt D2`)

| Table | `instant` (UTC ISO-8601 `...Z`) | `date-only` (Gregorian `YYYY-MM-DD`) | `timezone-snapshot` (IANA) |
|---|---|---|---|
| `products`, `service_catalog`, `settlement_bundles` | `created_at`, `updated_at` (+ `last_modified_at` on `settlement_bundles`) | — | — |
| `batches` | `purchase_date` *(via `_canon_utc`)*, `created_at`, `updated_at` | `check_due_date` | — |
| `upgrades` | `created_at`, `updated_at` | `upgrade_date` | — |
| `sales` | `sale_datetime`, `created_at`, `updated_at` | `warranty_start`, `warranty_end`, `check_due_date` | — |
| `service_price_history` | `created_at`, `updated_at` | `change_date` | — |
| `service_records` | `service_datetime`, `created_at`, `updated_at` | `check_due_date` | — |
| `payments` | `created_at`, `updated_at` | `payment_date` | — |
| `audit_logs` | `action_time`, `created_at`, `updated_at` | — | — |
| `employees` | `created_at`, `updated_at`, `last_login_at` | — | — |
| `installment_plans` | `last_modified_at`, `created_at`, `updated_at` | `start_due_date` | `due_timezone` |
| `checks` | `last_modified_at`, `created_at`, `updated_at` | `due_date`, `cleared_date` | `due_timezone` |
| `invoice_headers` | `invoice_datetime`, `last_modified_at`, `created_at`, `updated_at` | `check_due_date` | `timezone_snapshot` |
| `installment_payments` | `last_modified_at`, `created_at`, `updated_at` | `due_date`, `paid_date` | `due_timezone` |
| `supplier_installment_plans` | `last_modified_at`, `created_at`, `updated_at` | `start_due_date` | `due_timezone` |
| `supplier_installment_payments` | `last_modified_at`, `created_at`, `updated_at` | `due_date`, `paid_date` | `due_timezone` |
| `proforma_invoices` | `proforma_datetime`, `last_modified_at`, `created_at`, `updated_at` | `valid_until`, `check_due_date`, `installment_start_due` | `timezone_snapshot` |
| `proforma_items` | `created_at`, `updated_at` | `warranty_start`, `warranty_end`, `check_due_date` | — |
| `payment_events` | `occurred_at_utc`, `due_at_utc`, `created_at`, `updated_at` | `due_date` | `timezone_snapshot`, `due_timezone` |
