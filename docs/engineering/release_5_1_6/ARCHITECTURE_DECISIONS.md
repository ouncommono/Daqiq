# Architecture Decisions — Daqiq v5.1.6

Records every foundational architectural decision prior to implementation, including alternatives, rationale, risks, and downstream consequences.

---

## ADR-001: Release Branching & Non-Destructive Git/Release Policy
- **Status:** Accepted (`2026-12-11`)
- **Decision:** Branch `release/v5.1.6` from verified `main` (`7efa52752ea02f498259351322b42965b408c831`). Never implement on `main`, never force-push, never merge PRs, and remove `--clobber` from `.github/workflows/ci.yml` so existing tags/releases on different commits fail safely instead of being overwritten.

## ADR-002: GitHub Actions & Build Toolchain Versioning Policy
- **Status:** Accepted (`2026-12-11`)
- **Decision:** Retain `actions/checkout@v7`, `actions/setup-python@v7`, `actions/upload-artifact@v7`, and `actions/download-artifact@v8` (verified current latest stable majors). Retain `nuitka==2.8.10` unless an explicit upgrade is verified safe on Windows CI with PySide6 + sqlcipher3; never downgrade any dependency or action. Bundle `tzdata` explicitly via `--include-package=tzdata` and `--include-package-data=tzdata` in `scripts/build_nuitka.py` and verify `zoneinfo/.../Tehran` in `scripts/verify_nuitka_build.py`.

## ADR-003: Single-Source Semantic Version (`5.1.6`) Decoupled from `SCHEMA_VERSION`
- **Status:** Accepted (`2026-12-11`)
- **Decision:** Read semantic `APP_VERSION` centrally from `VERSION` (`"5.1.6"`), eliminating hardcoded `"4.8.4"`, `"5.0.1"`, `"5.1.4"`, and `"4.1.0"` strings across `database.py`, `main.py`, `licensing/`, `tools/license_key_tool.py`, `scripts/`, `ci.yml`, and docs. Keep `SCHEMA_VERSION` (e.g., `516`) as a dedicated integer schema contract independent of semantic app version.

## ADR-004: No Legacy DB Migration — Safe Incompatible-DB Rejection
- **Status:** Accepted (`2026-12-11`)
- **Decision:** Per Prompt 2 Database Compatibility contract, remove obsolete pre-v5.1.6 schema migration code (`proforma_items` alter loop, `migrate_database_datetime` in-place DB mutation). On opening any DB whose `PRAGMA user_version != SCHEMA_VERSION` (or missing required v5.1.6 schema), never delete, overwrite, or silently alter the file or its backups; fail closed and display a clear Persian notice instructing the user to create a fresh `5.1.6` database.

## ADR-005: Authoritative Integer Toman Money Model & Direction
- **Status:** Accepted (`2026-12-11`)
- **Decision:** All monetary fields remain signed 64-bit integers (`int64` Tomans, zero binary floats). Every balance/ledger/event carries an explicit accounting direction (`receivable` = customer owes store; `payable` = store owes supplier).
- **Alternatives Considered:** Signed-amount conventions without explicit direction (`+` vs `-`). Rejected because mixed-sign signs are easily inverted in UI tables (`_populate_table_safely` bug) and print specs; explicit `direction` + non-negative magnitude makes receivable vs payable unambiguous.

## ADR-006: Append-Only Payment-Component & Event Ledger Model
- **Status:** Accepted (`2026-12-11`)
- **Decision:** Introduce an append-only `payment_events` ledger (`payment`, `reversal`, `bounce`, `recovery`, `allocation`) supporting repeated/mixed components (multiple cash tranches, cheques, installments) for purchases, sales, and services. Never overwrite or delete historical payment rows on edits, partial installment payments, or cheque status changes.
- **Alternatives Considered:** Mutating `paid_amount` / `payments` in-place on `batches`/`sales`/`service_records`. Rejected because it destroys partial-payment operator attribution, corrupts bounced-cheque balances, and breaks auditability.
- **Consequences:** `batches`/`sales`/`service_records`/`invoice_headers` materialized totals (`paid_amount`, `settlement_status`) become strictly derived cache projections recomputed from active ledger events inside the same write transaction.

## ADR-007: Derived Settlement-Progress State & Independent Payment-Timing State
- **Status:** Accepted (`2026-12-11`)
- **Decision:** Replace overlapping quick-combo statuses with one centralized evaluator (`utils/settlement.py`) producing two orthogonal derived states:
  1. **Settlement-Progress State:** Derived strictly from `settled_paid` vs `total_amount` (`unpaid` / `تسویه نشده`, `partial` / `تسویه ناقص`, `settled` / `تسویه شده`, with explicit overpaid tracking when `settled_paid > total_amount`). **Pending cheques do NOT count toward `settled_paid`.**
  2. **Payment-Timing State:** Derived independently from due dates/timestamps (`eval_time`) with a 3-day / 72-hour grace rule (`< D` = `در انتظار پرداخت` / `در انتظار وصول`, `D..D+2` or `< T+72h` = `موعد پرداخت`, `>= D+3` or `>= T+72h` = `تاخیر در پرداخت`). Overdue components retain priority until resolved.
- **Consequences:** UI quick selector remains strictly 2 choices (`تسویه شده`, `تسویه نشده`) while `SettlementConfigDialog` manages arbitrary component collections; semantic colors (`green` / `red` / `orange` / `blue`) remain unified across UI, dialogs, tables, reports, charts, and prints.

## ADR-008: Authoritative Pricing/Variance Engine & Deterministic Ancillary Allocator
- **Status:** Accepted (`2026-12-11`)
- **Decision:** Centralize all unit/line/invoice calculations in one shared domain module/layer:
  - `line_total = actual_unit_price * qty`
  - `discount_unit = max(0, suggested_unit_price - actual_unit_price)`, `markup_unit = max(0, actual_unit_price - suggested_unit_price)` (kept distinct from payment under/overpayment).
  - `allocate_extra_cost(total_extra, line_specs, mode)`:
    - `equal`: weights each line by physical unit count (`qty_i`), conserving `sum(shares) == total_extra` with deterministic largest-remainder tie-breaking.
    - `proportional`: weights each line by aggregate row value (`unit_price_i * qty_i`), conserving `sum(shares) == total_extra`.
    - `separate`: assigns `0` to every line (`[0]*n`) and keeps `extra_cost_total` strictly at invoice header without distorting line `unit_cost_price`, `paid_amount`, or service `net_profit`.
  - Upgrades preserve cost principal + margin: `round_percentage_amount(new_unit_cost, 100 + profit_pct)`.

## ADR-009: Stable Service Identity & Immutable Historical Snapshots
- **Status:** Accepted (`2026-12-11`)
- **Decision:** `service_records` and `proforma_items` (`item_kind='service'`) reference `service_catalog.id` (`ON DELETE SET NULL`) AND persist immutable historical snapshots (`service_code_snapshot`, `service_name`, `service_type`, `unit_fee`, `unit_side_cost`). UI restoration (`_on_srv_rec_selected`, `_on_proforma_selected`) resolves strictly by `service_id` (`findData`) and renders snapshot metadata if deleted/renamed—never matching by name or mutating `cb_srv_select` with `None`-ID entries.

## ADR-010: Canonical UTC Timestamp & Gregorian Date-Only Contract + NTP/Timezone Service
- **Status:** Accepted (`2026-12-11`)
- **Decision:**
  - All operational/audit/event instants (`created_at`, `updated_at`, `action_time`, `sale_datetime`, `service_datetime`, `proforma_datetime`, `invoice_datetime`, `occurred_at_utc`, `last_login_at`) are stored as canonical UTC ISO-8601 strings (`YYYY-MM-DDTHH:MM:SS.fffZ` or `...Z`—triggers use `strftime('%Y-%m-%dT%H:%M:%fZ', 'now')` instead of `'localtime'`).
  - All date-only business/due/warranty/check fields (`due_date`, `cleared_date`, `warranty_start`, `warranty_end`, `upgrade_date`, `valid_until`) are stored as canonical Gregorian `YYYY-MM-DD`.
  - Store an immutable timezone snapshot (IANA zone e.g. `Asia/Tehran` + UTC offset at capture) alongside relevant document headers/settings.
  - User calendar (`jalali`/`hijri`/`gregorian`) and clock (`24h`/`12h`) settings affect **presentation/parsing only**—never mutate stored DB data.
  - Non-blocking NTP service queries `ntp.iranet.ir` -> `ntp.ultratime.ir` -> `ntp.time.ir` -> `0.asia.pool.ntp.org` -> `time.cloudflare.com` -> `pool.ntp.org` -> `time.nist.gov` with strict timeouts, `expected_tx` origin validation, `addrs[:2]` probe fallback, exponential failure backoff (`30s..900s`, manual `force=True` bypass), `sample_count`/`quality` reporting, startup `server_configs` loading, and seamless offline degradation (verified per [NTP_RESEARCH.md](file:///d:/Projects/Antigravity/Daqiq/docs/engineering/release_5_1_6/NTP_RESEARCH.md)).

## ADR-011: Shared i18n Glossary Catalog & Theme-Token / Color Policy
- **Status:** Accepted (`2026-12-11`)
- **Decision:**
  - Consolidate Persian (`fa`) and English (`en`) strings into one shared glossary/i18n catalog (`utils/i18n.py`) used by UI, reports, prints, charts, and Excel headers; keep technical identifiers (`SKU-`, `PINV-`, `INV-`, `PI-`, `SINV-`, hardware specs/serials) strictly in ASCII digits regardless of locale.
  - Consolidate Light/Dark theme tokens, glass/button palette rules, and semantic financial colors (fixing dead green receivable branch in `_populate_table_safely`) in one theme policy.

## ADR-012: Canonical Report/Document Spec & Service-Layer Permission Policy
- **Status:** Accepted (`2026-12-11`)
- **Decision:**
  - All Print/PDF/Word/Excel/Chart outputs consume canonical projections (`PrintDocumentSpec` and structured report specs) with layout/alignment/pagination parity (`right_align_cols`, `cantSplit`, full privacy scan on all spec fields).
  - Enforce RBAC role permissions, `visible_employee_ids`, cost/profit column privacy (`exporter.py` calling `db.get_employee_permission_grants`), and license entitlements (`is_write_allowed()` calling `check_license()`, refusing expired-license overwrites) inside `database.py` / `exporter.py` / service layer—never solely in UI button states.
  - Harden `SecureCredentialStore` (fail-closed authenticated protection replacing XOR fallback) and employee password hashing (salted PBKDF2-HMAC-SHA256 with safe legacy upgrade on login).

## ADR-013: 6-Stage Database & Report Sequencing Contract
- **Status:** Accepted (`2026-12-11`)
- **Decision:** Strictly follow Prompt 2 sequencing:
  1. Complete forensic audit & domain/schema design (Prompt 1 & Prompt 2).
  2. Stabilize intended business rules, UI fields, workflows, and repository interfaces.
  3. Implement functional/domain layer against repository interfaces without prematurely freezing physical schema or rewriting reports.
  4. Finalize physical SQLite/SQLCipher schema, constraints, indexes, triggers, and persistence.
  5. Rebuild all reports, charts, exports, print specs, and read projections against the finalized schema.
  6. Perform whole-project consistency pass + full source review before Prompt 8 tests.
