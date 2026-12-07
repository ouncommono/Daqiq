"""Unified Settlement State Machine, Amount Variance & Incidental Cost Engine (Daqiq v5.1.5)."""

from __future__ import annotations

from datetime import date, timedelta
from typing import Any, Dict, List, Optional, Sequence, Tuple

from utils.datetime_format import (
    CALENDAR_JALALI,
    get_today_date,
    parse_date_to_gregorian,
)

# Canonical Settlement Statuses (REQ-01)
STATUS_SETTLED = "تسویه شده"
STATUS_UNSETTLED = "تسویه نشده"
STATUS_PARTIAL = "تسویه ناقص"
STATUS_PENDING = "در انتظار وصول"
STATUS_PENDING_PAY = "در انتظار پرداخت"
STATUS_DUE_TODAY = "موعد پرداخت"
STATUS_OVERDUE = "تاخیر در پرداخت"

# Canonical Payment Methods (REQ-01 ب)
METHOD_CASH = "نقدی"
METHOD_CHECK = "چکی"
METHOD_INSTALLMENT = "اقساطی"
METHOD_MIXED = "ترکیبی"

# Canonical Incidental Cost Modes (REQ-03)
EXTRA_MODE_PROPORTIONAL = "proportional"  # تقسیم متناسب با ارزش کالا (DEFAULT)
EXTRA_MODE_EQUAL = "equal"                # تقسیم مساوی
EXTRA_MODE_SEPARATE = "separate"          # درج در فاکتور بدون افزایش قیمت


def normalize_method_label(raw: Optional[str]) -> str:
    txt = str(raw or "").strip()
    if "ترکیب" in txt or "mixed" in txt.lower() or "split" in txt.lower():
        return METHOD_MIXED
    if "چک" in txt or "check" in txt.lower():
        return METHOD_CHECK
    if "اقساط" in txt or "installment" in txt.lower():
        return METHOD_INSTALLMENT
    return METHOD_CASH


def get_status_color_hex(status: str, is_dark: bool = False) -> str:
    """Return readable Light/Dark status color hex per REQ-01 د."""
    st = str(status or "").strip()
    if st in (STATUS_SETTLED, "تسویه‌شده", STATUS_DUE_TODAY):
        return "#4ade80" if is_dark else "#15803d"  # Green
    if st in (STATUS_UNSETTLED, "تسویه‌نشده", STATUS_OVERDUE, "تأخیر در پرداخت"):
        return "#f87171" if is_dark else "#dc2626"  # Red
    if st in (STATUS_PARTIAL, "تسویه جزئی"):
        return "#fb923c" if is_dark else "#ea580c"  # Orange
    if st.startswith("در انتظار") or "انتظار" in st:
        return "#60a5fa" if is_dark else "#2563eb"  # Blue
    return "#cbd5e1" if is_dark else "#334155"


def _evaluate_due_date_status(
    due_date_str: str,
    today_g: date,
    *,
    is_paid: bool = False,
    is_bounced: bool = False,
    is_purchase: bool = False,
) -> str:
    """Evaluate a single scheduled obligation (future cash, check, or installment) against today."""
    if is_paid:
        return STATUS_SETTLED
    if is_bounced:
        return STATUS_UNSETTLED
    d_due = parse_date_to_gregorian(due_date_str, fallback_cal=CALENDAR_JALALI)
    if d_due is None:
        return STATUS_PENDING_PAY if is_purchase else STATUS_PENDING
    if today_g < d_due:
        return STATUS_PENDING_PAY if is_purchase else STATUS_PENDING
    if today_g >= d_due + timedelta(days=3):
        return STATUS_OVERDUE
    return STATUS_DUE_TODAY


def evaluate_settlement_status(
    *,
    settlement_choice: str = STATUS_SETTLED,
    payment_method: str = METHOD_CASH,
    total_amount: int = 0,
    paid_amount: int = 0,
    today_str: str = "",
    cash_due_date: str = "",
    cash_finalized: bool = True,
    checks: Optional[Sequence[Dict[str, Any]]] = None,
    installments: Optional[Sequence[Dict[str, Any]]] = None,
    components: Optional[Sequence[Dict[str, Any]]] = None,
    is_purchase: bool = False,
) -> Dict[str, Any]:
    """Evaluate exact settlement state machine per REQ-01 (1-الف..ج).

    Returns dict with:
      - status: canonical status string
      - method: canonical method string
      - paid_amount: integer
      - remaining_debt: integer
      - overdue_count: integer
      - due_today_count: integer
    """
    total = max(0, int(total_amount or 0))
    paid = max(0, int(paid_amount or 0))
    choice = str(settlement_choice or STATUS_SETTLED).strip()
    method = normalize_method_label(payment_method)

    today_g = parse_date_to_gregorian(today_str, fallback_cal=CALENDAR_JALALI) if today_str else None
    if today_g is None:
        today_g = parse_date_to_gregorian(get_today_date(CALENDAR_JALALI), fallback_cal=CALENDAR_JALALI) or date.today()

    # 1-الف: Unsettled
    if choice in (STATUS_UNSETTLED, "تسویه‌نشده"):
        return {
            "status": STATUS_UNSETTLED,
            "method": method,
            "paid_amount": 0,
            "remaining_debt": total,
            "overdue_count": 0,
            "due_today_count": 0,
        }

    # 1-پ: Cash (immediate or future-dated)
    if method == METHOD_CASH:
        if cash_finalized and not cash_due_date:
            rem = max(0, total - paid) if paid > 0 else 0
            st = STATUS_PARTIAL if (0 < paid < total) else STATUS_SETTLED
            return {
                "status": st,
                "method": METHOD_CASH,
                "paid_amount": paid if paid > 0 else total,
                "remaining_debt": rem,
                "overdue_count": 0,
                "due_today_count": 0,
            }
        if cash_finalized:
            return {
                "status": STATUS_SETTLED,
                "method": METHOD_CASH,
                "paid_amount": paid if paid > 0 else total,
                "remaining_debt": 0,
                "overdue_count": 0,
                "due_today_count": 0,
            }
        d_due = parse_date_to_gregorian(cash_due_date, fallback_cal=CALENDAR_JALALI)
        if d_due is not None and d_due > today_g:
            st = STATUS_PENDING_PAY if is_purchase else STATUS_PENDING
        elif d_due is not None:
            st = _evaluate_due_date_status(cash_due_date, today_g, is_paid=False, is_purchase=is_purchase)
        else:
            st = STATUS_UNSETTLED
        return {
            "status": st,
            "method": METHOD_CASH,
            "paid_amount": paid,
            "remaining_debt": max(0, total - paid),
            "overdue_count": 1 if st == STATUS_OVERDUE else 0,
            "due_today_count": 1 if st == STATUS_DUE_TODAY else 0,
        }

    # 1-ت: Check
    if method == METHOD_CHECK:
        chk_list = list(checks or [])
        if not chk_list:
            st = STATUS_PENDING_PAY if is_purchase else STATUS_PENDING
            return {
                "status": st,
                "method": METHOD_CHECK,
                "paid_amount": paid,
                "remaining_debt": max(0, total - paid),
                "overdue_count": 0,
                "due_today_count": 0,
            }
        statuses = []
        cleared_sum = 0
        overdue_cnt = 0
        due_today_cnt = 0
        for chk in chk_list:
            c_st = str(chk.get("status") or "pending").strip().lower()
            c_amt = max(0, int(chk.get("amount") or 0))
            if c_st == "cleared":
                cleared_sum += c_amt
                statuses.append(STATUS_SETTLED)
            elif c_st == "bounced":
                statuses.append(STATUS_UNSETTLED)
            else:
                ev = _evaluate_due_date_status(
                    str(chk.get("due_date") or ""),
                    today_g,
                    is_paid=False,
                    is_purchase=is_purchase,
                )
                if ev == STATUS_OVERDUE:
                    overdue_cnt += 1
                elif ev == STATUS_DUE_TODAY:
                    due_today_cnt += 1
                statuses.append(ev)

        if all(s == STATUS_SETTLED for s in statuses):
            final_st = STATUS_SETTLED
        elif any(s == STATUS_UNSETTLED for s in statuses) and not any(s == STATUS_SETTLED for s in statuses):
            final_st = STATUS_UNSETTLED
        elif overdue_cnt > 0:
            final_st = STATUS_OVERDUE
        elif due_today_cnt > 0:
            final_st = STATUS_DUE_TODAY
        elif any(s == STATUS_SETTLED for s in statuses) and any(s == STATUS_UNSETTLED for s in statuses):
            final_st = STATUS_PARTIAL
        else:
            final_st = STATUS_PENDING_PAY if is_purchase else STATUS_PENDING

        eff_paid = max(paid, cleared_sum) if final_st == STATUS_SETTLED else paid
        return {
            "status": final_st,
            "method": METHOD_CHECK,
            "paid_amount": eff_paid,
            "remaining_debt": max(0, total - eff_paid),
            "overdue_count": overdue_cnt,
            "due_today_count": due_today_cnt,
        }

    # 1-ث: Installment (with Sticky Overdue Rule)
    if method == METHOD_INSTALLMENT:
        inst_list = sorted(
            list(installments or []),
            key=lambda x: (
                parse_date_to_gregorian(str(x.get("due_date") or ""), fallback_cal=CALENDAR_JALALI) or date.max,
                int(x.get("installment_no") or 0),
            ),
        )
        if not inst_list:
            st = STATUS_PENDING_PAY if is_purchase else STATUS_PENDING
            return {
                "status": st,
                "method": METHOD_INSTALLMENT,
                "paid_amount": paid,
                "remaining_debt": max(0, total - paid),
                "overdue_count": 0,
                "due_today_count": 0,
            }
        all_paid = True
        overdue_cnt = 0
        due_today_cnt = 0
        for inst in inst_list:
            i_st = str(inst.get("status") or "pending").strip().lower()
            if i_st == "paid":
                continue
            all_paid = False
            ev = _evaluate_due_date_status(
                str(inst.get("due_date") or ""),
                today_g,
                is_paid=False,
                is_purchase=is_purchase,
            )
            if ev == STATUS_OVERDUE:
                overdue_cnt += 1
            elif ev == STATUS_DUE_TODAY:
                due_today_cnt += 1

        if all_paid:
            final_st = STATUS_SETTLED
        elif overdue_cnt > 0:
            # Sticky Overdue Rule: stays Overdue until ALL prior overdue installments are paid
            final_st = STATUS_OVERDUE
        elif due_today_cnt > 0:
            final_st = STATUS_DUE_TODAY
        else:
            final_st = STATUS_PENDING_PAY if is_purchase else STATUS_PENDING

        return {
            "status": final_st,
            "method": METHOD_INSTALLMENT,
            "paid_amount": paid,
            "remaining_debt": max(0, total - paid),
            "overdue_count": overdue_cnt,
            "due_today_count": due_today_cnt,
        }

    # 1-ج: Mixed / Split (Earliest-Due Priority)
    comp_list = list(components or [])
    if not comp_list:
        return {
            "status": STATUS_UNSETTLED if paid == 0 else (STATUS_SETTLED if paid >= total else STATUS_PARTIAL),
            "method": METHOD_MIXED,
            "paid_amount": paid,
            "remaining_debt": max(0, total - paid),
            "overdue_count": 0,
            "due_today_count": 0,
        }

    unpaid_dated: List[Tuple[date, str]] = []
    paid_count = 0
    unpaid_count = 0
    overdue_cnt = 0
    due_today_cnt = 0

    for comp in comp_list:
        is_c_paid = bool(comp.get("is_paid", False)) or str(comp.get("status") or "").lower() in ("paid", "cleared", "settled")
        if is_c_paid:
            paid_count += 1
            continue
        unpaid_count += 1
        due_str = str(comp.get("due_date") or "").strip()
        d_due = parse_date_to_gregorian(due_str, fallback_cal=CALENDAR_JALALI) if due_str else None
        is_bounced = str(comp.get("status") or "").lower() == "bounced"
        ev = _evaluate_due_date_status(
            due_str,
            today_g,
            is_paid=False,
            is_bounced=is_bounced,
            is_purchase=is_purchase,
        )
        if ev == STATUS_OVERDUE:
            overdue_cnt += 1
        elif ev == STATUS_DUE_TODAY:
            due_today_cnt += 1
        unpaid_dated.append((d_due or date.max, ev))

    if unpaid_count == 0 and paid_count > 0:
        final_st = STATUS_SETTLED
    elif paid_count == 0 and all(ev == STATUS_UNSETTLED for _, ev in unpaid_dated):
        final_st = STATUS_UNSETTLED
    else:
        # Earliest-Due Priority: sort unpaid components by earliest due date
        unpaid_dated.sort(key=lambda item: item[0])
        earliest_ev = unpaid_dated[0][1]
        if earliest_ev in (STATUS_OVERDUE, STATUS_DUE_TODAY):
            final_st = earliest_ev
        elif paid_count > 0 and unpaid_count > 0:
            final_st = STATUS_PARTIAL
        else:
            final_st = earliest_ev

    return {
        "status": final_st,
        "method": METHOD_MIXED,
        "paid_amount": paid,
        "remaining_debt": max(0, total - paid),
        "overdue_count": overdue_cnt,
        "due_today_count": due_today_cnt,
    }


def evaluate_amount_variance(
    actual_amount: int,
    reference_amount: int,
    variance_choice: str = "",
    *,
    is_purchase: bool = False,
    is_dark: bool = False,
) -> Dict[str, Any]:
    """Evaluate amount variance (تشدید/تخفیف vs طلب/بدهی) per REQ-02 (2-الف..ث).

    ZERO +/- signs; returns separate dedicated integer fields and semantic colors.
    """
    actual = max(0, int(actual_amount or 0))
    ref = max(0, int(reference_amount or 0))
    diff = actual - ref
    choice = str(variance_choice or "").strip()

    result = {
        "surcharge": 0,       # تشدید
        "discount": 0,        # تخفیف
        "credit": 0,          # طلب
        "debt": 0,            # بدهی
        "mode": "exact",      # exact | surcharge | credit | discount | debt
        "label_fa": "مطابق مبلغ مرجع",
        "label_en": "Exact Match",
        "color_hex": "#cbd5e1" if is_dark else "#334155",
    }

    if diff == 0:
        return result

    green = "#4ade80" if is_dark else "#15803d"
    red = "#f87171" if is_dark else "#dc2626"

    if diff > 0:
        # Excess (> reference)
        if choice in (STATUS_SETTLED, "تسویه‌شده", "طلب", "credit"):
            result.update({
                "credit": diff,
                "mode": "credit",
                "label_fa": f"طلب: {diff:,} تومان",
                "label_en": f"Credit: {diff:,}",
                "color_hex": red if is_purchase else green,
            })
        else:
            # Default = تشدید (Surcharge)
            result.update({
                "surcharge": diff,
                "mode": "surcharge",
                "label_fa": f"تشدید: {diff:,} تومان",
                "label_en": f"Surcharge: {diff:,}",
                "color_hex": red if is_purchase else green,
            })
    else:
        shortfall = abs(diff)
        # Shortfall (< reference)
        if choice in (STATUS_PARTIAL, "تسویه جزئی", "بدهی", "debt"):
            result.update({
                "debt": shortfall,
                "mode": "debt",
                "label_fa": f"بدهی: {shortfall:,} تومان",
                "label_en": f"Debt: {shortfall:,}",
                "color_hex": green if is_purchase else red,
            })
        else:
            # Default = تخفیف (Discount)
            result.update({
                "discount": shortfall,
                "mode": "discount",
                "label_fa": f"تخفیف: {shortfall:,} تومان",
                "label_en": f"Discount: {shortfall:,}",
                "color_hex": green if is_purchase else red,
            })

    return result


def allocate_incidental_cost_per_unit(
    total_extra: int,
    items: Sequence[Dict[str, Any]],
    mode: str = EXTRA_MODE_PROPORTIONAL,
) -> List[Dict[str, int]]:
    """Allocate incidental cost per REQ-03 (3-الف..پ) with deterministic integer remainder distribution.

    Each input item dict should have:
      - qty: int (>=1)
      - unit_value: int (>=0)
    Returns a list of dicts (1 per item):
      - line_extra_total: int (total extra allocated to this line)
      - unit_extra_share: int (per-unit extra added to suggested price in equal/proportional modes; 0 in separate)
      - suggested_unit_delta: int (same as unit_extra_share)
    """
    extra = max(0, int(total_extra or 0))
    n_items = len(items)
    if n_items == 0:
        return []
    m = str(mode or EXTRA_MODE_PROPORTIONAL).strip().lower()
    if m not in (EXTRA_MODE_PROPORTIONAL, EXTRA_MODE_EQUAL, EXTRA_MODE_SEPARATE):
        m = EXTRA_MODE_PROPORTIONAL

    if extra == 0 or m == EXTRA_MODE_SEPARATE:
        return [
            {"line_extra_total": 0, "unit_extra_share": 0, "suggested_unit_delta": 0}
            for _ in items
        ]

    qtys = [max(1, int(it.get("qty") or 1)) for it in items]
    unit_vals = [max(0, int(it.get("unit_value") or 0)) for it in items]

    if m == EXTRA_MODE_EQUAL:
        # 3-ب / 3-پ: Split equally across ALL individual units
        total_units = sum(qtys)
        weights = list(qtys)
    else:
        # Proportional to item value (qty * unit_value)
        weights = [q * v for q, v in zip(qtys, unit_vals)]
        if sum(weights) <= 0:
            weights = list(qtys)

    total_weight = sum(weights)
    if total_weight <= 0:
        return [
            {"line_extra_total": 0, "unit_extra_share": 0, "suggested_unit_delta": 0}
            for _ in items
        ]

    raw_shares = [(extra * w) / total_weight for w in weights]
    floors = [int(s) for s in raw_shares]
    remainder = extra - sum(floors)
    # Deterministic largest-remainder distribution
    remainders_order = sorted(
        range(n_items),
        key=lambda idx: (raw_shares[idx] - floors[idx], weights[idx], -idx),
        reverse=True,
    )
    for idx in remainders_order[:remainder]:
        floors[idx] += 1

    out: List[Dict[str, int]] = []
    for idx, line_tot in enumerate(floors):
        q = qtys[idx]
        unit_share = line_tot // q
        out.append({
            "line_extra_total": line_tot,
            "unit_extra_share": unit_share,
            "suggested_unit_delta": unit_share,
        })
    return out
