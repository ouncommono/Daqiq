# Domain Rules & Explicit Accounting Disambiguations — Daqiq v5.1.6

This document resolves every accounting ambiguity explicitly before coding (`ADR-005`..`ADR-010`). **Zero extra user-visible states are invented**; all labels map strictly to canonical Persian accounting terminology.

---

## 1. Party Direction & Balance Sign Convention
- **Customer Context (`مشتریان`, `sales`, `service_records`, `installment_plans`, `checks` with `direction='receivable'`):**
  - `بدهی` = customer owes the store (unpaid invoice receivable `max(0, invoice_total - settled_paid)`).
  - `طلب` = store owes / credits the customer (excess credit / overpaid / advance `max(0, settled_paid - invoice_total)`).
- **Supplier / Purchase Context (`تامین‌کنندگان`, `batches`, `supplier_installment_plans`, `checks` with `direction='payable'`):**
  - `بدهی` = store owes the supplier (unpaid purchase payable `max(0, invoice_total - settled_paid)`).
  - `طلب` = supplier owes / credits the store (overpayment / supplier credit / advance `max(0, settled_paid - invoice_total)`).
- **Important Terminology Guard:** Never reverse signs or swap `بدهی` vs `طلب` between customer and supplier contexts; store explicit `direction` (`receivable` vs `payable`) on every ledger row/event and derive contextual Persian label from context + net sign.
- **Table Color Rule (`_populate_table_safely` + `utils/pricing.py` + Prompt 4 §4.2):**
  - Keep adjustment/debt-credit colors distinct from settlement-status colors (`utils/settlement.py`).
  - **Customer-facing (`CONTEXT_CUSTOMER`):** `تشدید` = Green, `تخفیف` = Red, `طلب` (store owes/credits customer) = Green, `بدهی` (customer owes store) = Red.
  - **Purchase / Supplier-facing (`CONTEXT_PURCHASE` — inverted per Prompt 4 §4.2):** `تشدید` (bought more expensively) = Red, `تخفیف` (bought more cheaply) = Green; supplier-side `طلب` (supplier owes/credits store) = Red, `بدهی` (store owes supplier) = Green. Zero balance (`0`): neutral theme text color. Always pair color with explicit contextual text labels.

---

## 2. Two-Choice Quick Selector, Component Collection & Derived States

### 2.1 Quick Selector vs Component Dialog (`R1.1`)
- **Quick Selector (EXACTLY 2 choices, no ZWNJ):**
  1. `تسویه شده` — Default: immediate full finalized cash payment (`نقدی`) covering `invoice_total`, unless `جزئیات` configures another method/schedule.
  2. `تسویه نشده` — Default: full `invoice_total` is an outstanding debt with zero finalized payment made (`paid_amount = 0`).
- **Quick Selector Role:** Input shortcut only, NEVER the authoritative persisted/final status. Configuring future cash, pending cheque(s), or installments via `جزئیات` yields derived progress/timing (`در انتظار پرداخت` / `در انتظار وصول` + `تسویه نشده` or `تسویه ناقص`) even if the quick selector previously stood at `تسویه شده`.
- **Component-Based Detailed Dialog (`SettlementConfigDialog`, opened by `جزئیات`):**
  - Replaces all inline `cb_*_subtype`, `*_check_panel`, and `*_inst_plan_box` widgets.
  - Uses an ordered **collection of independently configurable components** (never a fixed 1-slot-per-method dict), each with stable `component_id`, `method` (`cash` | `check` | `installment`), `amount > 0`, `due_date` (or `due_at_utc`), status/events, reference/number, and notes:
    - **Cash components (`cash`):** Immediate finalized cash (`נقدی` / settled) or scheduled future cash (`due_date > today`), repeatable (`cash + cash`, cash + cheque, etc.).
    - **Cheque components (`check`):** Repeatable multiple cheques, each with `amount > 0`, `check_number` / reference, `due_date`, counterparty, direction, `status` (`در انتظار وصول` / `وصول شده` / `برگشتی`), `cleared_date`, and `note`.
    - **Installment components (`installment`):** Repeatable/combinable installment plans with `installment_count >= 1`, `financed_total > 0`, `first_due_date`, `interval_days >= 1`, optional `down_payment >= 0`, exact integer division (`floor // n`) assigning the deterministic indivisible remainder (`financed_total % n`) to the **last installment** so `sum(slot.due_amount) == financed_total`. Each slot tracks `due_date`, `due_amount`, `paid_amount`, `paid_at_utc`, `remaining_amount`, and derived state.
  - **Conservation Guard:** Non-empty component amounts must sum cleanly to the transaction obligation (with explicit remaining open unpaid credit/debt if under-allocated, or explicitly approved excess credit if `total > obligation`); zero/invalid components are rejected or removed cleanly. Switching mixed -> single method or back reallocates only the remaining unpaid obligation while preserving historical finalized payment/bounce/reversal events.

### 2.2 Derived Settlement-Progress State (`R1.3`)
Computed deterministically from `invoice_total` and finalized active payment events (`settled_paid = sum(finalized_cash + cleared_checks + paid_installments + excess_recovery) - sum(reversals + bounced_clear_reversals)`), using an injectable `eval_time`:
1. **`تسویه شده`:** `settled_paid >= invoice_total` (or `invoice_total == 0` with no unpaid balance).
2. **`تسویه ناقص`:** `0 < settled_paid < invoice_total`.
3. **`تسویه نشده`:** `settled_paid <= 0` and `invoice_total > 0`.
- **Note on Legacy Values:** Older data or filters containing `"تسویه جزئی"`, `"تسویه‌شده"`, or `"تسویه‌نشده"` normalize cleanly onto the three canonical labels above (`تسویه شده`, `تسویه ناقص`, `تسویه نشده`) without emitting `"تسویه جزئی"` anywhere in new UI/reports.
- **Crucial Rule (Pending Cheques):** A cheque in state `در انتظار وصول` **NEVER** increments `settled_paid`. An invoice covered solely by a pending cheque has `settled_paid = 0`, progress = `تسویه نشده`, and active timing = `در انتظار وصول` / `موعد پرداخت` / `تاخیر در پرداخت` per Section 2.3.

### 2.3 Independent Derived Payment-Timing State (`R1.3`)
Evaluated independently from progress against injectable `eval_time` (in canonical business timezone):
- **Date-Only Due Date `D`:**
  - `eval_local_date < D`: `در انتظار پرداخت` (or `در انتظار وصول` when pending cheque).
  - `eval_local_date in {D, D+1, D+2}`: `موعد پرداخت` (3-day grace window inclusive of due day `D`, `D+1`, `D+2`).
  - `eval_local_date >= D+3`: `تاخیر در پرداخت` (overdue starting strictly on `D+3`).
- **Exact Due Timestamp `T`:**
  - `eval_utc < T`: `در انتظار پرداخت` / `در انتظار وصول`.
  - `T <= eval_utc < T + 72 hours`: `موعد پرداخت`.
  - `eval_utc >= T + 72 hours`: `تاخیر در پرداخت`.
- **Component Priority Rule:** Evaluate across all unpaid/outstanding scheduled components (`scheduled cash`, `pending/bounced cheque`, `unpaid installment slot`):
  1. Overdue components (`تاخیر در پرداخت`) take **strict priority** (earliest overdue component retains priority until fully resolved, even if a later installment/cheque is currently in `موعد پرداخت` or `در انتظار ...`).
  2. Otherwise, if any outstanding component is in its 3-day grace window -> `موعد پرداخت`.
  3. Otherwise, if any outstanding component is scheduled in the future (`< D`) -> `در انتظار وصول` (if pending cheque only) or `در انتظار پرداخت`. (When all currently due installments are paid and only future installments remain, overall timing cleanly returns to `در انتظار پرداخت`!)
  4. Bounced cheque (`برگشتی`) preserves its unpaid balance on the invoice/obligation as unsettled; until recovered/cleared/settled, the cheque carries `برگشتی` status and overdue/outstanding priority follows its unpaid obligation & due date.
  5. Fully settled (`settled_paid >= invoice_total` with no unpaid balance) -> empty/completed timing (`تسویه شده`).

---

## 3. Cash, Cheque & Installment Lifecycles (`R1.2`, `R1.4`, `R1.5`)
- **Cash:** Supports immediate settled cash (`نقدی`) and scheduled future cash (same `D..D+2` grace -> `D+3` overdue rule; finalize -> `تسویه شده`; fail/cancel -> reverts remaining unpaid obligation without deleting audit history). Every cash event stores `amount`, `occurred_at_utc`, `operator_id`, `reference`, and `note`.
- **Cheque:** Tracks `amount`, `reference/check_number`, `due_date`, `counterparty`, `direction`, `status` (`در انتظار وصول`, `وصول شده`, `برگشتی`), `cleared_date`, and `note`. Clearing records a finalized `payment` event (`cleared_date`). Bouncing appends an immutable `bounce` event returning the unpaid amount to the outstanding obligation (reversing settlement credit if previously cleared, never deleting history). Later cash payment, replacement cheque, or re-clearance creates a new linked `recovery` event; the document settles only when total finalized coverage covers the obligation.
- **Installments:** Paying one installment updates only that slot without marking others paid; partial installment payment updates `paid_amount`/`paid_at_utc` and keeps `remaining_amount = due_amount - paid_amount` outstanding; integer remainder is placed on the last slot so `sum(slot_amounts) == financed_total`.

---

## 4. Customer & Supplier Ledgers & Status Colors (`R1.6`, `3.7`, `3.8`)
- **Exact Tab Order (in BOTH `تامین‌کنندگان` and `مشتریان`):**
  1. `فاکتورها`
  2. `نقدی`
  3. `چکی`
  4. `اقساطی`
- **Canonical Status Colors (UI, tables, dialogs, reports, charts, print — paired with text/badge, never color alone):**
  - `تسویه شده`: **Green**
  - `تسویه نشده`: **Red**
  - `تسویه ناقص`: **Orange**
  - `در انتظار ...` (`در انتظار پرداخت`, `در انتظار وصول`): **Blue**
  - `موعد پرداخت`: **Green**
  - `تاخیر در پرداخت`: **Red**

---

## 4. Price Discount / Markup vs Settlement Variance (`R2.1`, `R2.3`)
- **Price Discount / Markup (Catalog/Unit Margin Layer):**
  - `discount_unit = max(0, suggested_unit_price - actual_unit_price)`
  - `markup_unit = max(0, actual_unit_price - suggested_unit_price)`
  - `line_total = actual_unit_price * qty`
  - Price discounts/markups are fixed at invoice agreement (`actual_unit_price`), NEVER inferred from `paid_amount - total_bill` (fixing Proforma `_recalc_pf_live` bug).
- **Payment Underpayment:** `settled_paid < invoice_total` is **unpaid balance (debt/receivable)**, NEVER a price discount.
- **Explicit Settlement Write-Off / Rounding Adjustment:** Only when an operator explicitly marks a settled adjustment/discount (e.g., cash settlement discount at collection) is an explicit adjustment event recorded; otherwise `invoice_total` remains invariant and `balance_due = max(0, invoice_total - settled_paid)`.
- **Profit Formula (`sales`):** `unit_profit = actual_unit_price - unit_cost_price`; `total_profit = unit_profit * qty`.
- **Service Net Profit (`service_records`):** `line_total = unit_fee * qty`; `net_profit = line_total - extra_cost_share` (accrual basis: agreed fee minus item ancillary cost, NOT cash `paid_amount - extra_cost_share`, and NOT distorted by `separate` header extra cost).
- **Prompt 4 §4.1 Literal Variance Default Note:** For entered values below reference, `VarianceClassificationControl` defaults to `تخفیف` (and `تسویه ناقص` keeps unpaid balance as `بدهی`); `vc_inst_down` explicitly uses `default_below=VAR_PARTIAL_DEBT`. Live summaries zero `debt` only when the operator keeps `تخفیف` selected so UI and persistence remain identical.
- **Upgrade Cost & Margin (`upgrades`):** `new_unit_cost = old_unit_cost + added_cost_unit`; `new_suggested_sell_price = round_percentage_amount(new_unit_cost, 100 + profit_pct)` (preserving 100% of added cost principal plus margin).

---

## 5. Ancillary-Cost (`extra_cost_total`) Allocation (`R3.1`, `R3.2`)
Let invoice have `n` lines with quantities `q_i >= 1` and base line totals `v_i = unit_price_i * q_i`.
1. **`equal` (Unit-Equal):**
   - Weight per line = physical units `w_i = q_i` (NOT `1` per row).
   - Total units `W = sum(q_i)`. Each unit's base share = `total_extra // W`, remainder `R = total_extra % W` distributed `+1` deterministically across units/lines via largest-remainder `(total_extra * w_i) % W` descending (tie-break: earlier line index `-i`), guaranteeing `sum(line_shares) == total_extra`.
   - For purchases: `unit_extra_i = round_integer_division(line_share_i, q_i)` and `unit_cost_price_i = unit_purchase_price_i + unit_extra_i + upgrade_cost_unit_i`. (Wait: for exact accounting conservation on heterogeneous-qty unit-equal purchases, we track `extra_cost_share` on the batch row accurately alongside `unit_cost_price`.)
2. **`proportional` (Value-Proportional):**
   - Weight per line = aggregate row value `w_i = v_i` (`unit_price_i * q_i`). If `sum(v_i) == 0`, fall back to `w_i = q_i`.
   - Largest-remainder integer allocation guarantees `sum(line_shares) == total_extra`.
3. **`separate` (Invoice-Only Header Scope):**
   - `line_shares = [0] * n`.
   - `extra_cost_total` lives strictly on the invoice header (`invoice_headers.extra_cost_total` / `proforma_invoices.extra_cost_total`).
   - Line `unit_cost_price`, `sales.total_amount`, `service_records.net_profit`, and line `paid_amount` are NEVER inflated or overwritten by header `extra_cost_total`; invoice settlement targets `invoice_total = sum(line_totals) + extra_cost_total`.

---

## 6. Inventory Returns & Deletion Conservation (`R0`, `R8.3`)
- Deleting/reversing a sale with prior returns (`returned_qty > 0`) restores only the unreturned sold units: `qty_to_restore = sale.qty - sale.returned_qty` (fixing stock double-restoration bug in `delete_sale` & `_delete_customers_tx`).
- Batch stock invariant remains strictly enforced: `remaining_qty = initial_qty - sold_qty - returned_qty` (`>= 0`).
- Deleting a supplier or customer with historical/active debt is blocked when active schedules exist or preserves debt/ledger records via `ON DELETE RESTRICT` / snapshot nulling—NEVER `ON DELETE CASCADE` on `installment_plans` or `supplier_installment_plans`.
