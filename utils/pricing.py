"""Shared pricing, variance-classification, debt/credit color, and ancillary-cost engine.

Pure Python (zero Qt dependencies) serving ``database.py``, ``main.py``,
``utils_and_widgets.py``, ``utils/printing.py``, and ``exporter.py`` from a
single authoritative source of truth for:

- Ancillary-cost allocation across physical units (``equal``), aggregate row
  values (``proportional``, default), or invoice-header only (``separate``)
  with exact integer-Toman conservation
- Conditional variance classification (``تشدید``/``تسویه شده`` when above
  reference; ``تخفیف``/``تسویه ناقص`` when below reference) preserving
  user choices across edits and separating price adjustments from payments,
  credits (``طلب``), and debts (``بدهی``)
- Centralized price & debt color polarity (Customer vs Purchase/Supplier)
  distinct from settlement-status colors in ``utils/settlement.py``
- Integer Toman rounding (``round_integer_division``, ``round_percentage_amount``)
"""

from __future__ import annotations

from dataclasses import asdict, dataclass
from decimal import Decimal, ROUND_HALF_EVEN
from typing import Any, Dict, List, Optional, Sequence, Tuple

# ---------------------------------------------------------------------------
# Ancillary-Cost Modes & Verbatim Labels (§4.3)
# ---------------------------------------------------------------------------

EXTRA_MODE_EQUAL = "equal"
EXTRA_MODE_PROPORTIONAL = "proportional"
EXTRA_MODE_SEPARATE = "separate"
DEFAULT_EXTRA_MODE = EXTRA_MODE_PROPORTIONAL

EXTRA_MODE_LABEL_EQUAL = "تقسیم مساوی"
EXTRA_MODE_LABEL_PROPORTIONAL = "تقسیم متناسب با ارزش کالا"
EXTRA_MODE_LABEL_SEPARATE = "درج در فاکتور بدون افزایش قیمت"

EXTRA_MODE_OPTIONS: Tuple[Tuple[str, str], ...] = (
    (EXTRA_MODE_EQUAL, EXTRA_MODE_LABEL_EQUAL),
    (EXTRA_MODE_PROPORTIONAL, EXTRA_MODE_LABEL_PROPORTIONAL),
    (EXTRA_MODE_SEPARATE, EXTRA_MODE_LABEL_SEPARATE),
)

EXTRA_MODE_LABELS: Dict[str, str] = {
    EXTRA_MODE_EQUAL: EXTRA_MODE_LABEL_EQUAL,
    EXTRA_MODE_PROPORTIONAL: EXTRA_MODE_LABEL_PROPORTIONAL,
    EXTRA_MODE_SEPARATE: EXTRA_MODE_LABEL_SEPARATE,
}

# ---------------------------------------------------------------------------
# Variance Classification Labels (§4.1)
# ---------------------------------------------------------------------------

VAR_MARKUP = "تشدید"
VAR_SETTLED_EXCESS = "تسویه شده"
VAR_DISCOUNT = "تخفیف"
VAR_PARTIAL_DEBT = "تسویه ناقص"
VAR_EXACT = ""

CHOICE_MARKUP = VAR_MARKUP
CHOICE_SETTLED_CREDIT = VAR_SETTLED_EXCESS
CHOICE_DISCOUNT = VAR_DISCOUNT
CHOICE_PARTIAL_DEBT = VAR_PARTIAL_DEBT

ABOVE_REF_OPTIONS: Tuple[str, str] = (VAR_MARKUP, VAR_SETTLED_EXCESS)
BELOW_REF_OPTIONS: Tuple[str, str] = (VAR_DISCOUNT, VAR_PARTIAL_DEBT)

CATEGORY_MARKUP = "markup"
CATEGORY_DISCOUNT = "discount"
CATEGORY_CREDIT = "credit"
CATEGORY_DEBT = "debt"
CATEGORY_EXACT = "exact"

CONTEXT_CUSTOMER = "customer"
CONTEXT_PURCHASE = "purchase"

# ---------------------------------------------------------------------------
# Price & Debt Color Tokens (§4.2) — distinct from Settlement status colors
# ---------------------------------------------------------------------------

_PRICE_DEBT_COLORS: Dict[str, Dict[str, Dict[str, str]]] = {
    CONTEXT_CUSTOMER: {
        CATEGORY_MARKUP: {
            "color_name": "green",
            "light_fg": "#15803D",
            "light_bg": "#DCFCE7",
            "light_border": "#86EFAC",
            "dark_fg": "#4ADE80",
            "dark_bg": "#14532D",
            "dark_border": "#22C55E",
        },
        CATEGORY_DISCOUNT: {
            "color_name": "red",
            "light_fg": "#B91C1C",
            "light_bg": "#FEE2E2",
            "light_border": "#FCA5A5",
            "dark_fg": "#F87171",
            "dark_bg": "#7F1D1D",
            "dark_border": "#EF4444",
        },
        CATEGORY_CREDIT: {
            "color_name": "green",
            "light_fg": "#15803D",
            "light_bg": "#DCFCE7",
            "light_border": "#86EFAC",
            "dark_fg": "#4ADE80",
            "dark_bg": "#14532D",
            "dark_border": "#22C55E",
        },
        CATEGORY_DEBT: {
            "color_name": "red",
            "light_fg": "#B91C1C",
            "light_bg": "#FEE2E2",
            "light_border": "#FCA5A5",
            "dark_fg": "#F87171",
            "dark_bg": "#7F1D1D",
            "dark_border": "#EF4444",
        },
    },
    # Purchase/Batches polarity & supplier credit/debt colors inverted vs customer (§4.2)
    CONTEXT_PURCHASE: {
        CATEGORY_MARKUP: {
            "color_name": "red",
            "light_fg": "#B91C1C",
            "light_bg": "#FEE2E2",
            "light_border": "#FCA5A5",
            "dark_fg": "#F87171",
            "dark_bg": "#7F1D1D",
            "dark_border": "#EF4444",
        },
        CATEGORY_DISCOUNT: {
            "color_name": "green",
            "light_fg": "#15803D",
            "light_bg": "#DCFCE7",
            "light_border": "#86EFAC",
            "dark_fg": "#4ADE80",
            "dark_bg": "#14532D",
            "dark_border": "#22C55E",
        },
        CATEGORY_CREDIT: {
            "color_name": "red",
            "light_fg": "#B91C1C",
            "light_bg": "#FEE2E2",
            "light_border": "#FCA5A5",
            "dark_fg": "#F87171",
            "dark_bg": "#7F1D1D",
            "dark_border": "#EF4444",
        },
        CATEGORY_DEBT: {
            "color_name": "green",
            "light_fg": "#15803D",
            "light_bg": "#DCFCE7",
            "light_border": "#86EFAC",
            "dark_fg": "#4ADE80",
            "dark_bg": "#14532D",
            "dark_border": "#22C55E",
        },
    },
}


# ---------------------------------------------------------------------------
# Integer Toman Arithmetic Helpers
# ---------------------------------------------------------------------------


def round_integer_division(numerator: int, denominator: int) -> int:
    """Exact integer round-half-to-even division preserving sign without floating point."""
    num = int(numerator or 0)
    den = int(denominator or 0)
    if den <= 0:
        return 0
    sign = -1 if num < 0 else 1
    quotient, remainder = divmod(abs(num), den)
    doubled_remainder = remainder * 2
    if doubled_remainder > den or (doubled_remainder == den and quotient % 2):
        quotient += 1
    return sign * quotient


def round_percentage_amount(amount: int, percentage: float | int) -> int:
    """Apply percentage multiplier using exact Decimal round-half-to-even arithmetic."""
    amt = Decimal(int(amount or 0))
    pct = Decimal(str(percentage or 0))
    return int((amt * pct / Decimal(100)).quantize(Decimal("1"), rounding=ROUND_HALF_EVEN))


# ---------------------------------------------------------------------------
# Ancillary-Cost Allocator (§4.3)
# ---------------------------------------------------------------------------


def normalize_extra_cost_mode(mode: Any, default: str = DEFAULT_EXTRA_MODE) -> str:
    """Normalize ancillary-cost allocation mode to equal|proportional|separate."""
    raw = str(mode or "").strip().lower()
    if raw in (
        EXTRA_MODE_EQUAL,
        EXTRA_MODE_LABEL_EQUAL,
        "تقسیم مساوی بین اقلام",
        "مساوی",
        "تقسیم مساوی بین واحدها",
    ):
        return EXTRA_MODE_EQUAL
    if raw in (
        EXTRA_MODE_SEPARATE,
        "header",
        EXTRA_MODE_LABEL_SEPARATE,
        "درج مجزا در کل فاکتور",
        "مجزا",
        "جداگانه",
        "بدون افزایش قیمت",
    ):
        return EXTRA_MODE_SEPARATE
    if raw in (
        EXTRA_MODE_PROPORTIONAL,
        EXTRA_MODE_LABEL_PROPORTIONAL,
        "تقسیم به نسبت مبلغ اقلام",
        "نسبی",
        "به نسبت مبلغ",
        "متناسب با ارزش",
    ):
        return EXTRA_MODE_PROPORTIONAL
    return default if default in (EXTRA_MODE_EQUAL, EXTRA_MODE_PROPORTIONAL, EXTRA_MODE_SEPARATE) else DEFAULT_EXTRA_MODE


def allocate_extra_cost(
    total_extra: int,
    weights: Sequence[int],
    mode: Any = DEFAULT_EXTRA_MODE,
    *,
    quantities: Optional[Sequence[int]] = None,
) -> List[int]:
    """Deterministically allocate integer ancillary cost with exact Toman conservation.

    - ``equal``: expands line quantities into individual physical units,
      divides ``total_extra // sum(quantities)`` across every physical unit with
      deterministic ``+1`` remainder distribution across leading units, then
      aggregates unit shares back per line (exact conservation).
    - ``proportional``: weights by each line's aggregate value
      (``unit_price * qty`` in ``weights``), allocating via deterministic
      largest-remainder integer division (ties broken by earlier line index).
    - ``separate``: assigns ``0`` to all lines so the cost remains strictly on
      the invoice header without increasing line/unit prices.
    """
    n = len(weights or ())
    if n <= 0:
        return []
    tot = max(0, int(total_extra or 0))
    resolved = normalize_extra_cost_mode(mode)
    if tot == 0 or resolved == EXTRA_MODE_SEPARATE:
        return [0] * n

    qtys = [
        max(1, int(quantities[i] or 1)) if (quantities is not None and i < len(quantities)) else 1
        for i in range(n)
    ]

    if resolved == EXTRA_MODE_EQUAL:
        total_units = sum(qtys)
        if total_units <= 0:
            return [0] * n
        unit_base, unit_rem = divmod(tot, total_units)
        shares: List[int] = []
        units_seen = 0
        for q in qtys:
            extra_ones = max(0, min(q, unit_rem - units_seen))
            shares.append(q * unit_base + extra_ones)
            units_seen += q
        return shares

    # proportional mode: weights are aggregate row values (unit_price * qty)
    eff_w = [max(0, int(w or 0)) for w in weights]
    if sum(eff_w) <= 0:
        eff_w = qtys
    total_w = sum(eff_w)
    if total_w <= 0:
        return [0] * n
    shares = [(tot * w) // total_w for w in eff_w]
    rem = tot - sum(shares)
    if rem > 0:
        order = sorted(range(n), key=lambda i: ((tot * eff_w[i]) % total_w, -i), reverse=True)
        for idx in order[:rem]:
            shares[idx] += 1
    return shares


# ---------------------------------------------------------------------------
# Color Polarity Helpers (§4.2)
# ---------------------------------------------------------------------------


def normalize_pricing_context(context: Any) -> str:
    txt = str(context or "").strip().lower()
    if txt in ("purchase", "batch", "batches", "supplier", "payable", "خرید", "محموله", "تأمین‌کننده", "تامین‌کننده"):
        return CONTEXT_PURCHASE
    return CONTEXT_CUSTOMER


def get_price_debt_color_spec(
    category_or_label: Any,
    *,
    context: Any = CONTEXT_CUSTOMER,
    dark_mode: bool = False,
) -> Optional[Dict[str, str]]:
    """Return Light/Dark color tokens for markup/discount/credit/debt labels."""
    raw = str(category_or_label or "").strip()
    compact = raw.replace(" ", "").replace("\u200c", "").lower()
    if compact in (CATEGORY_MARKUP, "تشدید", "افزایشقیمت", "سود", "markup"):
        cat = CATEGORY_MARKUP
    elif compact in (CATEGORY_DISCOUNT, "تخفیف", "discount"):
        cat = CATEGORY_DISCOUNT
    elif "طلب" in compact or compact in (CATEGORY_CREDIT, "credit", "بستانکار", "بستانکاری"):
        cat = CATEGORY_CREDIT
    elif "بدهی" in compact or compact in (CATEGORY_DEBT, "debt", "بدهکار"):
        cat = CATEGORY_DEBT
    else:
        return None

    ctx = normalize_pricing_context(context)
    spec = _PRICE_DEBT_COLORS[ctx][cat]
    mode = "dark" if dark_mode else "light"
    return {
        "context": ctx,
        "category": cat,
        "color_name": spec["color_name"],
        "fg": spec[f"{mode}_fg"],
        "bg": spec[f"{mode}_bg"],
        "border": spec[f"{mode}_border"],
        "light_fg": spec["light_fg"],
        "light_bg": spec["light_bg"],
        "dark_fg": spec["dark_fg"],
        "dark_bg": spec["dark_bg"],
    }


# ---------------------------------------------------------------------------
# Conditional Variance Classification Engine (§4.1)
# ---------------------------------------------------------------------------


@dataclass
class VarianceClassification:
    entered: int
    reference: int
    qty: int
    scope: str
    context: str
    diff: int
    aggregate_diff: int
    is_control_visible: bool
    options: Tuple[str, ...]
    selected_classification: str
    semantic_category: str
    markup_amount: int
    discount_amount: int
    credit_amount: int
    debt_amount: int
    effective_price_basis: int
    effective_paid_amount: int
    direction_label: str
    color_spec: Optional[Dict[str, str]]

    def to_dict(self) -> Dict[str, Any]:
        return asdict(self)


def normalize_variance_choice(choice: Any, diff: int) -> str:
    """Revalidate a user's selected classification without silently discarding valid intent."""
    if diff == 0:
        return VAR_EXACT
    txt = str(choice or "").strip()
    compact = txt.replace("\u200c", "").replace(" ", "")
    if diff > 0:
        if compact in ("تسویهشده", "طلب", "settled"):
            return VAR_SETTLED_EXCESS
        return VAR_MARKUP
    if compact in ("تسویهناقص", "بدهی", "partial"):
        return VAR_PARTIAL_DEBT
    return VAR_DISCOUNT


def classify_variance(
    entered: int,
    reference: int,
    *,
    selected_choice: Any = "",
    context: Any = CONTEXT_CUSTOMER,
    scope: str = "unit",
    qty: int = 1,
    is_settlement_field: bool = False,
    dark_mode: bool = False,
    default_below: str = "",
) -> VarianceClassification:
    """Classify entered vs canonical reference without mixing price changes and payments.

    - ``entered > reference`` -> options ``(تشدید, تسویه شده)``, default ``تشدید``.
    - ``entered < reference`` -> options ``(تخفیف, تسویه ناقص)``, default ``تخفیف``
      (or caller-specified valid default ``default_below`` e.g. for partial installment pay).
    - ``entered == reference`` -> control hidden, zero adjustments/credits/debts.
    """
    ent = max(0, int(entered or 0))
    ref = max(0, int(reference or 0))
    q = max(1, int(qty or 1)) if scope == "unit" else 1
    ctx = normalize_pricing_context(context)
    diff = ent - ref
    agg_diff = diff * q

    if diff == 0:
        return VarianceClassification(
            entered=ent,
            reference=ref,
            qty=q,
            scope=scope,
            context=ctx,
            diff=0,
            aggregate_diff=0,
            is_control_visible=False,
            options=(),
            selected_classification=VAR_EXACT,
            semantic_category=CATEGORY_EXACT,
            markup_amount=0,
            discount_amount=0,
            credit_amount=0,
            debt_amount=0,
            effective_price_basis=ref * q,
            effective_paid_amount=ent * q if is_settlement_field else 0,
            direction_label="",
            color_spec=None,
        )

    if diff > 0:
        opts: Tuple[str, ...] = ABOVE_REF_OPTIONS
        chosen = normalize_variance_choice(selected_choice, diff)
        if chosen == VAR_SETTLED_EXCESS:
            sem = CATEGORY_CREDIT
            markup_v, disc_v = 0, 0
            cred_v, debt_v = agg_diff, 0
            eff_basis = ref * q
            eff_paid = ent * q if is_settlement_field else ref * q
            dir_lbl = "طلب از تأمین‌کننده" if ctx == CONTEXT_PURCHASE else "طلب مشتری"
        else:
            sem = CATEGORY_MARKUP
            markup_v, disc_v = agg_diff, 0
            cred_v, debt_v = 0, 0
            eff_basis = ent * q
            eff_paid = ent * q if is_settlement_field else 0
            dir_lbl = VAR_MARKUP
    else:
        opts = BELOW_REF_OPTIONS
        eff_choice = selected_choice if str(selected_choice or "").strip() else default_below
        chosen = normalize_variance_choice(eff_choice, diff)
        abs_agg = abs(agg_diff)
        if chosen == VAR_PARTIAL_DEBT:
            sem = CATEGORY_DEBT
            markup_v, disc_v = 0, 0
            cred_v, debt_v = 0, abs_agg
            eff_basis = ref * q
            eff_paid = ent * q
            dir_lbl = "بدهی به تأمین‌کننده" if ctx == CONTEXT_PURCHASE else "بدهی مشتری"
        else:
            sem = CATEGORY_DISCOUNT
            markup_v, disc_v = 0, abs_agg
            cred_v, debt_v = 0, 0
            eff_basis = ent * q
            eff_paid = ent * q if is_settlement_field else 0
            dir_lbl = VAR_DISCOUNT

    color_spec = get_price_debt_color_spec(sem, context=ctx, dark_mode=dark_mode)
    return VarianceClassification(
        entered=ent,
        reference=ref,
        qty=q,
        scope=scope,
        context=ctx,
        diff=diff,
        aggregate_diff=agg_diff,
        is_control_visible=True,
        options=opts,
        selected_classification=chosen,
        semantic_category=sem,
        markup_amount=markup_v,
        discount_amount=disc_v,
        credit_amount=cred_v,
        debt_amount=debt_v,
        effective_price_basis=eff_basis,
        effective_paid_amount=eff_paid,
        direction_label=dir_lbl,
        color_spec=color_spec,
    )


def compute_line_pricing(
    suggested_unit_price: int,
    actual_unit_price: int,
    qty: int = 1,
    unit_cost_price: int = 0,
    extra_cost_share: int = 0,
    *,
    variance_choice: str = "",
    context: str = CONTEXT_CUSTOMER,
) -> Dict[str, int | str]:
    """Compute unit/total markup, discount, profit, and credit/debt cleanly without mixing payment."""
    sug_u = max(0, int(suggested_unit_price or 0))
    act_u = max(0, int(actual_unit_price or 0))
    q = max(1, int(qty or 1))
    u_cost = max(0, int(unit_cost_price or 0))
    extra_s = max(0, int(extra_cost_share or 0))

    vc = classify_variance(act_u, sug_u, selected_choice=variance_choice, context=context, scope="unit", qty=q)
    unit_disc = max(0, sug_u - act_u) if vc.discount_amount > 0 else 0
    unit_mark = max(0, act_u - sug_u) if vc.markup_amount > 0 else 0
    line_total = vc.effective_price_basis
    eff_unit_for_profit = round_integer_division(line_total, q)
    unit_profit = eff_unit_for_profit - u_cost
    total_profit = line_total - (u_cost * q)
    return {
        "suggested_unit_price": sug_u,
        "actual_unit_price": act_u,
        "qty": q,
        "unit_discount": unit_disc,
        "total_discount": vc.discount_amount,
        "unit_markup": unit_mark,
        "total_markup": vc.markup_amount,
        "line_total": line_total,
        "line_total_with_extra": line_total + extra_s,
        "unit_profit": unit_profit,
        "total_profit": total_profit,
        "excess_credit": vc.credit_amount,
        "unpaid_debt": vc.debt_amount,
        "classification": vc.selected_classification,
    }


def compute_required_down_payment(
    net_transaction_amount: int,
    *,
    fixed_required_amount: Optional[int] = None,
    required_pct: Optional[float | int] = None,
) -> int:
    """Compute contractual down-payment reference from explicit fixed term or configured percentage."""
    if fixed_required_amount is not None:
        return max(0, int(fixed_required_amount))
    if required_pct is not None and Decimal(str(required_pct or 0)) > 0:
        return min(max(0, int(net_transaction_amount or 0)), round_percentage_amount(int(net_transaction_amount or 0), required_pct))
    return 0


def compute_upgrade_pricing(
    old_unit_cost: int,
    added_cost_unit: int,
    profit_pct: float | int,
) -> Tuple[int, int]:
    """Return ``(new_unit_cost, new_suggested_sell_price)`` preserving 100% cost principal + margin."""
    new_cost = max(0, int(old_unit_cost or 0)) + max(0, int(added_cost_unit or 0))
    total_pct = Decimal("100") + Decimal(str(profit_pct or 0))
    new_suggested = max(0, round_percentage_amount(new_cost, total_pct))
    return new_cost, new_suggested


def format_signed_diff(actual_unit: int, suggested_unit: int, qty: int = 1) -> str:
    """Format explicit difference label for tables/reports."""
    diff = (int(actual_unit or 0) - int(suggested_unit or 0)) * max(1, int(qty or 1))
    if diff < 0:
        return f"-{abs(diff):,}"
    if diff > 0:
        return f"+{diff:,}"
    return "0"
