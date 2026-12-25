"""Unified settlement, payment-component, event-ledger, timing, and color domain service.

This module is pure Python (no Qt widgets) so ``database.py``, ``main.py``,
``utils_and_widgets.py``, ``utils/printing.py``, and ``exporter.py`` share one
authoritative source of truth for:

- Two-choice quick selector semantics (``تسویه شده`` / ``تسویه نشده``)
- Independent settlement-progress states (``تسویه شده``, ``تسویه ناقص``, ``تسویه نشده``)
- Independent payment-timing states (``در انتظار پرداخت`` / ``در انتظار وصول``,
  ``موعد پرداخت``, ``تاخیر در پرداخت``) with 3-day / 72-hour grace and overdue priority
- Ordered, repeatable payment components (cash, scheduled cash, cheque, installment)
- Exact integer installment division with deterministic last-slot remainder
- Append-only payment event evaluation (cash, cheque clear/bounce/recovery, installment)
- Contextual customer/supplier balance direction (``بدهی`` vs ``طلب``)
- Canonical status color tokens for Light and Dark themes
"""

from __future__ import annotations

from dataclasses import asdict, dataclass, field
from datetime import date, datetime, time, timedelta, timezone
from typing import Any, Dict, Iterable, List, Optional, Protocol, Sequence, Tuple
import uuid

try:
    from zoneinfo import ZoneInfo
except Exception:  # pragma: no cover - Python <3.9 guard
    ZoneInfo = None  # type: ignore[assignment]

from . import datetime_format as _dt_fmt
from utils.datetime_format import (
    CALENDAR_GREGORIAN,
    normalize_digits,
    parse_date_to_gregorian,
    to_gregorian_date,
)

# ---------------------------------------------------------------------------
# Canonical Labels & Constants (Prompt 3)
# ---------------------------------------------------------------------------

QUICK_SETTLED = "تسویه شده"
QUICK_UNSETTLED = "تسویه نشده"
QUICK_SETTLEMENT_OPTIONS: Tuple[str, str] = (QUICK_SETTLED, QUICK_UNSETTLED)

PROGRESS_SETTLED = "تسویه شده"
PROGRESS_PARTIAL = "تسویه ناقص"
PROGRESS_UNSETTLED = "تسویه نشده"

TIMING_NONE = ""
TIMING_PENDING_PAY = "در انتظار پرداخت"
TIMING_PENDING_CHECK = "در انتظار وصول"
TIMING_DUE = "موعد پرداخت"
TIMING_OVERDUE = "تاخیر در پرداخت"

CHECK_STATUS_PENDING = "pending"
CHECK_STATUS_CLEARED = "cleared"
CHECK_STATUS_BOUNCED = "bounced"

CHECK_LABEL_PENDING = "در انتظار وصول"
CHECK_LABEL_CLEARED = "وصول شده"
CHECK_LABEL_BOUNCED = "برگشتی"

CHECK_STATUS_LABELS: Dict[str, str] = {
    CHECK_STATUS_PENDING: CHECK_LABEL_PENDING,
    CHECK_STATUS_CLEARED: CHECK_LABEL_CLEARED,
    CHECK_STATUS_BOUNCED: CHECK_LABEL_BOUNCED,
}

METHOD_CASH = "cash"
METHOD_CHECK = "check"
METHOD_INSTALLMENT = "installment"
METHOD_MIXED = "mixed"

METHOD_LABELS: Dict[str, str] = {
    METHOD_CASH: "نقدی",
    METHOD_CHECK: "چکی",
    METHOD_INSTALLMENT: "اقساطی",
    METHOD_MIXED: "ترکیبی",
}

EVENT_PAYMENT = "payment"
EVENT_SCHEDULED = "scheduled"
EVENT_ALLOCATION = "allocation"
EVENT_REVERSAL = "reversal"
EVENT_BOUNCE = "bounce"
EVENT_RECOVERY = "recovery"
EVENT_CANCEL = "cancel"
EVENT_ADJUSTMENT = "adjustment"
EVENT_OVERPAYMENT_CREDIT = "overpayment_credit"

DIRECTION_RECEIVABLE = "receivable"
DIRECTION_PAYABLE = "payable"

DEFAULT_TIMEZONE_NAME = "Asia/Tehran"
LEDGER_TAB_TITLES: Tuple[str, str, str, str] = ("فاکتورها", "نقدی", "چکی", "اقساطی")

_COMPACT_SETTLED = {
    "تسویهشده",
    "نقدی",
    "تسویهنقدی",
    "پرداختشده",
    "وصولشده",
    "settled",
    "paid",
}
_COMPACT_PARTIAL = {
    "تسویهناقص",
    "تسویهجزئی",
    "ناقص",
    "جزئی",
    "partial",
}
_COMPACT_UNSETTLED = {
    "تسویهنشده",
    "نسیه",
    "بدهکار",
    "فروشاقساطی",
    "خریداقساطی",
    "تسویهچکی",
    "تسویهچک",
    "تسویهچکواقساط",
    "چکی",
    "اقساطی",
    "unsettled",
    "unpaid",
    "credit",
}

STATUS_COLORS: Dict[str, Dict[str, str]] = {
    PROGRESS_SETTLED: {
        "color_name": "green",
        "light_fg": "#15803D",
        "light_bg": "#DCFCE7",
        "light_border": "#86EFAC",
        "dark_fg": "#4ADE80",
        "dark_bg": "#14532D",
        "dark_border": "#22C55E",
    },
    PROGRESS_UNSETTLED: {
        "color_name": "red",
        "light_fg": "#B91C1C",
        "light_bg": "#FEE2E2",
        "light_border": "#FCA5A5",
        "dark_fg": "#F87171",
        "dark_bg": "#7F1D1D",
        "dark_border": "#EF4444",
    },
    PROGRESS_PARTIAL: {
        "color_name": "orange",
        "light_fg": "#C2410C",
        "light_bg": "#FFEDD5",
        "light_border": "#FDBA74",
        "dark_fg": "#FB923C",
        "dark_bg": "#7C2D12",
        "dark_border": "#F97316",
    },
    TIMING_PENDING_PAY: {
        "color_name": "blue",
        "light_fg": "#1D4ED8",
        "light_bg": "#DBEAFE",
        "light_border": "#93C5FD",
        "dark_fg": "#60A5FA",
        "dark_bg": "#1E3A8A",
        "dark_border": "#3B82F6",
    },
    TIMING_PENDING_CHECK: {
        "color_name": "blue",
        "light_fg": "#1D4ED8",
        "light_bg": "#DBEAFE",
        "light_border": "#93C5FD",
        "dark_fg": "#60A5FA",
        "dark_bg": "#1E3A8A",
        "dark_border": "#3B82F6",
    },
    TIMING_DUE: {
        "color_name": "green",
        "light_fg": "#15803D",
        "light_bg": "#DCFCE7",
        "light_border": "#86EFAC",
        "dark_fg": "#4ADE80",
        "dark_bg": "#14532D",
        "dark_border": "#22C55E",
    },
    TIMING_OVERDUE: {
        "color_name": "red",
        "light_fg": "#B91C1C",
        "light_bg": "#FEE2E2",
        "light_border": "#FCA5A5",
        "dark_fg": "#F87171",
        "dark_bg": "#7F1D1D",
        "dark_border": "#EF4444",
    },
}

_CHECK_STATUS_COLOR_MAP: Dict[str, str] = {
    CHECK_LABEL_CLEARED: PROGRESS_SETTLED,
    CHECK_LABEL_PENDING: TIMING_PENDING_CHECK,
    CHECK_LABEL_BOUNCED: PROGRESS_UNSETTLED,
    CHECK_STATUS_CLEARED: PROGRESS_SETTLED,
    CHECK_STATUS_PENDING: TIMING_PENDING_CHECK,
    CHECK_STATUS_BOUNCED: PROGRESS_UNSETTLED,
}


def _compact_persian(value: Any) -> str:
    txt = normalize_digits(str(value or "")).strip()
    for ch in (" ", "\u200c", "\t", "\n", "ـ", "-", "_"):
        txt = txt.replace(ch, "")
    return txt.lower()


def new_component_id(prefix: str = "cmp") -> str:
    return f"{prefix}_{uuid.uuid4().hex[:12]}"


def _effective_now_utc() -> datetime:
    """Return current UTC datetime honoring active NTP offset when available."""
    try:
        fn = getattr(_dt_fmt, "now_utc", None)
        if callable(fn):
            return fn()
    except Exception:
        pass
    return datetime.now(timezone.utc)


def utc_now_iso() -> str:
    return _effective_now_utc().strftime("%Y-%m-%dT%H:%M:%S.%f")[:-3] + "Z"


def get_zoneinfo(tz_name: str = DEFAULT_TIMEZONE_NAME):
    if _dt_fmt is not None and hasattr(_dt_fmt, "resolve_timezone"):
        return _dt_fmt.resolve_timezone(tz_name)
    name = str(tz_name or DEFAULT_TIMEZONE_NAME).strip() or DEFAULT_TIMEZONE_NAME
    if ZoneInfo is not None:
        try:
            return ZoneInfo(name)
        except Exception:
            pass
    return timezone(timedelta(hours=3, minutes=30))


def _has_time_component(raw: Any) -> bool:
    if isinstance(raw, datetime):
        return True
    if isinstance(raw, date):
        return False
    txt = normalize_digits(str(raw or "")).strip()
    return ("T" in txt or " " in txt) and ":" in txt


def parse_instant_utc(raw: Any, tz_name: str = DEFAULT_TIMEZONE_NAME) -> Optional[datetime]:
    if raw is None or raw == "":
        return None
    if isinstance(raw, datetime):
        if raw.tzinfo is None:
            return raw.replace(tzinfo=get_zoneinfo(tz_name)).astimezone(timezone.utc)
        return raw.astimezone(timezone.utc)
    if isinstance(raw, date):
        local_dt = datetime.combine(raw, time.min, tzinfo=get_zoneinfo(tz_name))
        return local_dt.astimezone(timezone.utc)

    txt = normalize_digits(str(raw)).strip()
    if not txt:
        return None
    iso_candidate = txt[:-1] + "+00:00" if txt.endswith("Z") else txt
    try:
        dt = datetime.fromisoformat(iso_candidate)
        if dt.tzinfo is None:
            dt = dt.replace(tzinfo=get_zoneinfo(tz_name))
        return dt.astimezone(timezone.utc)
    except ValueError:
        pass

    g_date = parse_date_to_gregorian(txt)
    if isinstance(g_date, date):
        return datetime.combine(g_date, time.min, tzinfo=get_zoneinfo(tz_name)).astimezone(timezone.utc)
    if isinstance(g_date, str) and g_date:
        try:
            y, m, d = (int(p) for p in g_date.split("-"))
            return datetime.combine(date(y, m, d), time.min, tzinfo=get_zoneinfo(tz_name)).astimezone(timezone.utc)
        except Exception:
            return None
    return None


def parse_date_only(raw: Any, tz_name: str = DEFAULT_TIMEZONE_NAME) -> Optional[date]:
    if raw is None or raw == "":
        return None
    if isinstance(raw, datetime):
        if raw.tzinfo is None:
            return raw.date()
        return raw.astimezone(get_zoneinfo(tz_name)).date()
    if isinstance(raw, date):
        return raw
    txt = normalize_digits(str(raw)).strip()
    if not txt:
        return None
    if _has_time_component(txt):
        dt = parse_instant_utc(txt, tz_name=tz_name)
        return dt.astimezone(get_zoneinfo(tz_name)).date() if dt else None
    g_date = parse_date_to_gregorian(txt)
    if isinstance(g_date, date):
        return g_date
    if isinstance(g_date, str) and g_date:
        try:
            y, m, d = (int(p) for p in g_date.split("-"))
            return date(y, m, d)
        except Exception:
            return None
    return None


def format_gregorian_date_str(raw: Any, tz_name: str = DEFAULT_TIMEZONE_NAME) -> str:
    d = parse_date_only(raw, tz_name=tz_name)
    return d.isoformat() if d else ""


def resolve_eval_context(
    eval_time: Any = None,
    tz_name: str = DEFAULT_TIMEZONE_NAME,
) -> Tuple[datetime, date]:
    tz = get_zoneinfo(tz_name)
    if eval_time is None or eval_time == "":
        now_utc = _effective_now_utc()
        return now_utc, now_utc.astimezone(tz).date()
    if isinstance(eval_time, datetime):
        dt_utc = eval_time.replace(tzinfo=tz).astimezone(timezone.utc) if eval_time.tzinfo is None else eval_time.astimezone(timezone.utc)
        return dt_utc, dt_utc.astimezone(tz).date()
    if isinstance(eval_time, date):
        dt_utc = datetime.combine(eval_time, time.min, tzinfo=tz).astimezone(timezone.utc)
        return dt_utc, eval_time
    if _has_time_component(eval_time):
        dt_utc = parse_instant_utc(eval_time, tz_name=tz_name)
        if dt_utc is not None:
            return dt_utc, dt_utc.astimezone(tz).date()
    d = parse_date_only(eval_time, tz_name=tz_name)
    if d is not None:
        return datetime.combine(d, time.min, tzinfo=tz).astimezone(timezone.utc), d
    now_utc = _effective_now_utc()
    return now_utc, now_utc.astimezone(tz).date()


# ---------------------------------------------------------------------------
# Color & Label Helpers
# ---------------------------------------------------------------------------


def normalize_status_key(status_label: Any) -> str:
    """Map raw or legacy progress/timing/check labels to a canonical status key."""
    txt = str(status_label or "").strip()
    if not txt:
        return ""
    if txt in STATUS_COLORS:
        return txt
    if txt in _CHECK_STATUS_COLOR_MAP:
        return _CHECK_STATUS_COLOR_MAP[txt]
    compact = _compact_persian(txt)
    if "درانتظاروصول" in compact:
        return TIMING_PENDING_CHECK
    if "درانتظارپرداخت" in compact or compact.startswith("درانتظار"):
        return TIMING_PENDING_PAY
    if "موعدپرداخت" in compact:
        return TIMING_DUE
    if "تاخیردرپرداخت" in compact or "معوق" in compact:
        return TIMING_OVERDUE
    if "برگشتی" in compact or "برگشتخورده" in compact:
        return PROGRESS_UNSETTLED
    if compact in _COMPACT_SETTLED or "تسویهشده" in compact:
        return PROGRESS_SETTLED
    if compact in _COMPACT_PARTIAL or "تسویهناقص" in compact or "تسویهجزئی" in compact:
        return PROGRESS_PARTIAL
    if compact in _COMPACT_UNSETTLED or "تسویهنشده" in compact:
        return PROGRESS_UNSETTLED
    return txt


def get_status_color_spec(status_label: Any, *, dark_mode: bool = False) -> Optional[Dict[str, str]]:
    """Return canonical Light/Dark accessible color tokens for a settlement/timing state."""
    key = normalize_status_key(status_label)
    spec = STATUS_COLORS.get(key)
    if spec is None and "در انتظار" in str(status_label or ""):
        spec = STATUS_COLORS[TIMING_PENDING_PAY]
    if spec is None:
        return None
    mode = "dark" if dark_mode else "light"
    return {
        "key": key,
        "color_name": spec["color_name"],
        "fg": spec[f"{mode}_fg"],
        "bg": spec[f"{mode}_bg"],
        "border": spec[f"{mode}_border"],
        "light_fg": spec["light_fg"],
        "light_bg": spec["light_bg"],
        "dark_fg": spec["dark_fg"],
        "dark_bg": spec["dark_bg"],
    }


def normalize_check_status_code(status: Any) -> str:
    txt = str(status or "").strip()
    compact = _compact_persian(txt)
    if compact in ("cleared", "وصولشده", "پاسشده", "paid"):
        return CHECK_STATUS_CLEARED
    if compact in ("bounced", "برگشتی", "برگشتخورده"):
        return CHECK_STATUS_BOUNCED
    return CHECK_STATUS_PENDING


def check_status_to_label(status: Any) -> str:
    return CHECK_STATUS_LABELS.get(normalize_check_status_code(status), CHECK_LABEL_PENDING)


def normalize_settlement_status_label(
    status: Any,
    payment_type: Any = "",
    paid_amount: int = 0,
    total_amount: int = 0,
    *,
    pending_check_amount: int = 0,
) -> str:
    """Normalize stored/input settlement status to one of the 3 canonical progress states."""
    total = max(0, int(total_amount or 0))
    paid = max(0, int(paid_amount or 0))
    pending_chk = max(0, int(pending_check_amount or 0))
    compact = _compact_persian(status)
    pt_compact = _compact_persian(payment_type)

    if total == 0:
        if compact in _COMPACT_UNSETTLED or "تسویهنشده" in compact:
            return PROGRESS_UNSETTLED
        if compact in _COMPACT_PARTIAL or "تسویهناقص" in compact or "تسویهجزئی" in compact:
            return PROGRESS_PARTIAL
        return PROGRESS_SETTLED

    if paid >= total and pending_chk == 0:
        return PROGRESS_SETTLED
    if 0 < paid < total:
        return PROGRESS_PARTIAL
    if paid == 0 and total > 0:
        # Pending cheques or credit/installment obligations without cash/cleared proceeds are NOT settled.
        if pending_chk > 0 or pt_compact in ("چکی", "اقساطی", "ترکیبی", "check", "installment", "mixed"):
            return PROGRESS_UNSETTLED
        if compact in _COMPACT_PARTIAL:
            return PROGRESS_PARTIAL
        return PROGRESS_UNSETTLED

    # Fallback when total>0 and paid>=total while pending cheques remain un-cleared.
    effective_settled = max(0, paid - pending_chk)
    if effective_settled >= total:
        return PROGRESS_SETTLED
    if effective_settled > 0:
        return PROGRESS_PARTIAL
    return PROGRESS_UNSETTLED


def to_quick_settlement_choice(status: Any) -> str:
    """Collapse any derived status to the 2-choice main-form quick selector."""
    compact = _compact_persian(status)
    if compact in _COMPACT_SETTLED:
        return QUICK_SETTLED
    return QUICK_UNSETTLED


def normalize_payment_method_label(method: Any) -> str:
    txt = str(method or "").strip()
    compact = _compact_persian(txt)
    if compact in ("cash", "نقدی", "تسویهنقدی"):
        return METHOD_LABELS[METHOD_CASH]
    if compact in ("check", "چکی", "تسویهچکی", "چک"):
        return METHOD_LABELS[METHOD_CHECK]
    if compact in ("installment", "اقساطی", "تسویهانتقالی", "تسویهقسطی", "تسویهقسط", "اقساط", "تسویهقسطی"):
        return METHOD_LABELS[METHOD_INSTALLMENT]
    if compact in ("aqst", "فروشاقساطی", "خریداقساطی", "تسویهقسطی") or "اقساط" in compact:
        return METHOD_LABELS[METHOD_INSTALLMENT]
    if compact in ("mixed", "ترکیبی", "تسویهترکیبی") or "ترکیب" in compact:
        return METHOD_LABELS[METHOD_MIXED]
    return METHOD_LABELS[METHOD_CASH]


def party_balance_label(context: str, balance_amount: int, *, detailed: bool = False) -> Tuple[str, str]:
    """Return ``(direction_code, persian_label)`` honoring customer vs supplier context.

    - Customer context:
      - net owed by customer > 0 -> ``receivable`` (``بدهی مشتری به فروشگاه`` / ``بدهی``)
      - store owes customer (overpaid/credit) -> ``credit_to_customer`` (``طلب مشتری از فروشگاه`` / ``طلب``)
    - Supplier context:
      - net owed by store > 0 -> ``payable`` (``بدهی فروشگاه به تأمین‌کننده`` / ``بدهی``)
      - supplier owes store (overpaid/advance) -> ``credit_from_supplier`` (``طلب فروشگاه از تأمین‌کننده`` / ``طلب``)
    """
    ctx = str(context or "").strip().lower()
    amt = int(balance_amount or 0)
    is_supplier = ctx in ("supplier", "purchase", "batch", "payable", "تامین‌کننده", "تأمین‌کننده")

    if amt == 0:
        return ("balanced", "تسویه شده")

    if is_supplier:
        if amt > 0:
            return (DIRECTION_PAYABLE, "بدهی به تأمین‌کننده" if detailed else "بدهی")
        return ("supplier_credit", "طلب از تأمین‌کننده" if detailed else "طلب")

    if amt > 0:
        return (DIRECTION_RECEIVABLE, "بدهی مشتری" if detailed else "بدهی")
    return ("customer_credit", "طلب مشتری" if detailed else "طلب")


# ---------------------------------------------------------------------------
# Due-Date & Timing Evaluation (3-day grace & 72-hour timestamp rule)
# ---------------------------------------------------------------------------


def evaluate_due_timing(
    due_value: Any,
    eval_time: Any = None,
    *,
    is_check: bool = False,
    tz_name: str = DEFAULT_TIMEZONE_NAME,
    is_paid: bool = False,
) -> str:
    """Evaluate timing state with 3-day date grace (`D..D+2`) and 72h timestamp rule.

    Date-only ``D`` in configured timezone:
      - ``eval_date < D`` -> ``در انتظار وصول`` (if cheque) else ``در انتظار پرداخت``
      - ``D <= eval_date <= D + 2 days`` -> ``موعد پرداخت``
      - ``eval_date >= D + 3 days`` -> ``تاخیر در پرداخت``
    Timestamp ``T``:
      - ``eval_utc < T`` -> pending
      - ``T <= eval_utc < T + 72 hours`` -> ``موعد پرداخت``
      - ``eval_utc >= T + 72 hours`` -> ``تاخیر در پرداخت``
    """
    if is_paid or due_value is None or str(due_value).strip() == "":
        return TIMING_NONE

    eval_utc, eval_local_date = resolve_eval_context(eval_time, tz_name=tz_name)
    pending_label = TIMING_PENDING_CHECK if is_check else TIMING_PENDING_PAY

    if _has_time_component(due_value):
        due_utc = parse_instant_utc(due_value, tz_name=tz_name)
        if due_utc is None:
            return TIMING_NONE
        if eval_utc < due_utc:
            return pending_label
        if eval_utc < due_utc + timedelta(hours=72):
            return TIMING_DUE
        return TIMING_OVERDUE

    due_date = parse_date_only(due_value, tz_name=tz_name)
    if due_date is None:
        return TIMING_NONE
    if eval_local_date < due_date:
        return pending_label
    if eval_local_date <= due_date + timedelta(days=2):
        return TIMING_DUE
    return TIMING_OVERDUE


# ---------------------------------------------------------------------------
# Installment Schedule Builder
# ---------------------------------------------------------------------------


@dataclass
class InstallmentSlot:
    slot_id: str
    installment_number: int
    due_date: str
    due_amount: int
    paid_amount: int = 0
    paid_at_utc: str = ""
    note: str = ""

    @property
    def remaining_amount(self) -> int:
        return max(0, int(self.due_amount) - int(self.paid_amount))

    @property
    def is_paid(self) -> bool:
        return self.remaining_amount == 0 and int(self.due_amount) >= 0

    def timing_state(self, eval_time: Any = None, tz_name: str = DEFAULT_TIMEZONE_NAME) -> str:
        if self.is_paid:
            return TIMING_NONE
        return evaluate_due_timing(self.due_date, eval_time=eval_time, is_check=False, tz_name=tz_name, is_paid=False)

    def to_dict(self) -> Dict[str, Any]:
        d = asdict(self)
        d["remaining_amount"] = self.remaining_amount
        return d


def build_installment_schedule_exact(
    total_amount: int,
    count: int,
    first_due_date: Any,
    interval_days: int = 30,
    *,
    down_payment: int = 0,
    first_paid: bool = False,
    tz_name: str = DEFAULT_TIMEZONE_NAME,
    paid_timestamp_utc: str = "",
) -> Dict[str, Any]:
    """Split ``total_amount - down_payment`` into ``count`` integer slots.

    Assigns the entire indivisible remainder deterministically to the **last**
    installment slot so ``down_payment + sum(slot.due_amount) == total_amount``.
    """
    total = max(0, int(total_amount or 0))
    down = max(0, min(total, int(down_payment or 0)))
    financed = total - down
    n = max(1, int(count or 1))
    interval = max(1, int(interval_days or 30))

    start_d = parse_date_only(first_due_date, tz_name=tz_name)
    if start_d is None:
        _, start_d = resolve_eval_context(None, tz_name=tz_name)

    base = financed // n
    rem = financed % n
    slots: List[InstallmentSlot] = []
    ts_now = paid_timestamp_utc or utc_now_iso()

    for idx in range(n):
        amt = base + (rem if idx == n - 1 else 0)
        due_d = (start_d + timedelta(days=idx * interval)).isoformat()
        is_first_paid_now = bool(first_paid and idx == 0 and amt > 0)
        slots.append(
            InstallmentSlot(
                slot_id=new_component_id("slot"),
                installment_number=idx + 1,
                due_date=due_d,
                due_amount=amt,
                paid_amount=amt if is_first_paid_now else 0,
                paid_at_utc=ts_now if is_first_paid_now else "",
            )
        )

    return {
        "total_amount": total,
        "down_payment": down,
        "financed_amount": financed,
        "count": n,
        "interval_days": interval,
        "first_due_date": start_d.isoformat(),
        "per_installment_base": base,
        "last_installment_amount": slots[-1].due_amount if slots else 0,
        "slots": [s.to_dict() for s in slots],
    }


# ---------------------------------------------------------------------------
# Payment Component & Event Models
# ---------------------------------------------------------------------------


@dataclass
class PaymentEvent:
    event_id: str = field(default_factory=lambda: new_component_id("evt"))
    component_id: str = ""
    event_type: str = EVENT_PAYMENT  # payment | scheduled | allocation | reversal | bounce | recovery | cancel
    method: str = METHOD_CASH        # cash | check | installment
    amount: int = 0
    affects_settled: int = 1         # 1 = increases settled_paid, -1 = reverses, 0 = non-settling (pending/allocation/cancel)
    direction: str = DIRECTION_RECEIVABLE
    occurred_at_utc: str = field(default_factory=utc_now_iso)
    due_date: str = ""
    due_at_utc: str = ""
    operator_id: Optional[int] = None
    operator_name: str = ""
    reference: str = ""
    note: str = ""
    linked_event_id: str = ""
    check_id: Optional[int] = None
    installment_slot_id: str = ""

    def to_dict(self) -> Dict[str, Any]:
        return asdict(self)

    @classmethod
    def from_dict(cls, data: Dict[str, Any]) -> "PaymentEvent":
        return cls(
            event_id=str(data.get("event_id") or new_component_id("evt")),
            component_id=str(data.get("component_id") or ""),
            event_type=str(data.get("event_type") or EVENT_PAYMENT),
            method=str(data.get("method") or METHOD_CASH),
            amount=int(data.get("amount") or 0),
            affects_settled=int(data.get("affects_settled") if data.get("affects_settled") is not None else 1),
            direction=str(data.get("direction") or DIRECTION_RECEIVABLE),
            occurred_at_utc=str(data.get("occurred_at_utc") or utc_now_iso()),
            due_date=str(data.get("due_date") or ""),
            due_at_utc=str(data.get("due_at_utc") or ""),
            operator_id=data.get("operator_id"),
            operator_name=str(data.get("operator_name") or ""),
            reference=str(data.get("reference") or ""),
            note=str(data.get("note") or ""),
            linked_event_id=str(data.get("linked_event_id") or ""),
            check_id=data.get("check_id"),
            installment_slot_id=str(data.get("installment_slot_id") or ""),
        )


@dataclass
class PaymentComponent:
    component_id: str = field(default_factory=lambda: new_component_id("cmp"))
    method: str = METHOD_CASH        # cash | check | installment
    amount: int = 0
    paid_amount: int = 0
    due_date: str = ""
    due_at_utc: str = ""
    status: str = ""                 # cash: settled|scheduled|cancelled|failed; check: pending|cleared|bounced; installment: open|partial|settled
    is_immediate: bool = True
    reference: str = ""              # cheque number / cash receipt ref
    counterparty: str = ""
    direction: str = DIRECTION_RECEIVABLE
    cleared_date: str = ""
    note: str = ""
    installment_count: int = 1
    interval_days: int = 30
    down_payment: int = 0
    first_paid: bool = False
    slots: List[Dict[str, Any]] = field(default_factory=list)
    check_id: Optional[int] = None
    plan_id: Optional[int] = None
    recovered_amount: int = 0
    replaced_by_check_id: Optional[int] = None

    def to_dict(self) -> Dict[str, Any]:
        return asdict(self)

    @classmethod
    def from_dict(cls, data: Dict[str, Any]) -> "PaymentComponent":
        method = str(data.get("method") or METHOD_CASH).strip().lower()
        if method not in (METHOD_CASH, METHOD_CHECK, METHOD_INSTALLMENT):
            method = METHOD_CASH
        amount = max(0, int(data.get("amount") or 0))
        paid = max(0, int(data.get("paid_amount") or 0))
        due_date = format_gregorian_date_str(data.get("due_date") or "")
        due_at_utc = str(data.get("due_at_utc") or "").strip()
        is_immediate = bool(data.get("is_immediate", method == METHOD_CASH and not due_date and not due_at_utc))
        status = str(data.get("status") or "").strip().lower()
        if method == METHOD_CHECK:
            status = normalize_check_status_code(status)
        elif method == METHOD_CASH:
            if status not in ("settled", "scheduled", "cancelled", "failed"):
                status = "settled" if is_immediate else "scheduled"
        elif method == METHOD_INSTALLMENT:
            if status not in ("open", "partial", "settled", "cancelled"):
                status = "settled" if (amount > 0 and paid >= amount) else ("partial" if paid > 0 else "open")

        return cls(
            component_id=str(data.get("component_id") or new_component_id("cmp")),
            method=method,
            amount=amount,
            paid_amount=paid,
            due_date=due_date,
            due_at_utc=due_at_utc,
            status=status,
            is_immediate=is_immediate,
            reference=str(data.get("reference") or "").strip(),
            counterparty=str(data.get("counterparty") or "").strip(),
            direction=str(data.get("direction") or DIRECTION_RECEIVABLE),
            cleared_date=format_gregorian_date_str(data.get("cleared_date") or ""),
            note=str(data.get("note") or "").strip(),
            installment_count=max(1, int(data.get("installment_count") or 1)),
            interval_days=max(1, int(data.get("interval_days") or 30)),
            down_payment=max(0, int(data.get("down_payment") or 0)),
            first_paid=bool(data.get("first_paid", False)),
            slots=[dict(s) for s in (data.get("slots") or []) if isinstance(s, dict)],
            check_id=data.get("check_id"),
            plan_id=data.get("plan_id"),
            recovered_amount=max(0, int(data.get("recovered_amount") or 0)),
            replaced_by_check_id=data.get("replaced_by_check_id"),
        )


def normalize_component_payload(
    total_amount: int,
    raw_components: Sequence[Dict[str, Any]],
    *,
    direction: str = DIRECTION_RECEIVABLE,
    counterparty: str = "",
    allow_excess_credit: bool = False,
    allow_under_allocation: bool = False,
    drop_zero_components: bool = True,
    tz_name: str = DEFAULT_TIMEZONE_NAME,
    operator_id: Optional[int] = None,
    operator_name: str = "",
) -> Tuple[List[Dict[str, Any]], List[Dict[str, Any]]]:
    """Validate and normalize a collection of payment components and initial events.

    Returns ``(normalized_components, initial_events)``.
    Raises ``ValueError`` if any component has invalid negative amount/due date
    or if allocation violates conservation without explicit approval flags.
    """
    total = max(0, int(total_amount or 0))
    components: List[PaymentComponent] = []
    events: List[Dict[str, Any]] = []
    now_iso = utc_now_iso()

    for idx, raw in enumerate(raw_components or ()):
        if not isinstance(raw, dict):
            raise ValueError(f"مؤلفه پرداخت ردیف {idx + 1} نامعتبر است.")
        amt = int(raw.get("amount") or 0)
        if amt < 0:
            raise ValueError("مبلغ مؤلفه پرداخت نمی‌تواند منفی باشد.")
        if amt == 0:
            if drop_zero_components:
                continue
            raise ValueError("مبلغ هر مؤلفه پرداخت باید بزرگ‌تر از صفر باشد.")

        comp = PaymentComponent.from_dict(
            {
                **raw,
                "direction": raw.get("direction") or direction,
                "counterparty": raw.get("counterparty") or counterparty,
            }
        )
        raw_due = raw.get("due_date")
        if raw_due is not None and str(raw_due).strip() != "" and not comp.due_date:
            raise ValueError(f"تاریخ سررسید مؤلفه ردیف {idx + 1} نامعتبر است.")

        if comp.method == METHOD_CASH:
            if not comp.is_immediate and not comp.due_date and not comp.due_at_utc:
                raise ValueError("برای پرداخت نقدی زمان‌بندی‌شده باید تاریخ سررسید مشخص شود.")
            if comp.status == "settled" or (comp.is_immediate and comp.status not in ("cancelled", "failed")):
                comp.status = "settled"
                comp.paid_amount = comp.amount
                events.append(
                    PaymentEvent(
                        component_id=comp.component_id,
                        event_type=EVENT_PAYMENT,
                        method=METHOD_CASH,
                        amount=comp.amount,
                        affects_settled=1,
                        direction=comp.direction,
                        occurred_at_utc=now_iso,
                        due_date=comp.due_date,
                        due_at_utc=comp.due_at_utc,
                        operator_id=operator_id,
                        operator_name=operator_name,
                        reference=comp.reference,
                        note=comp.note,
                    ).to_dict()
                )
            elif comp.status == "scheduled":
                comp.paid_amount = 0
                events.append(
                    PaymentEvent(
                        component_id=comp.component_id,
                        event_type=EVENT_SCHEDULED,
                        method=METHOD_CASH,
                        amount=comp.amount,
                        affects_settled=0,
                        direction=comp.direction,
                        occurred_at_utc=now_iso,
                        due_date=comp.due_date,
                        due_at_utc=comp.due_at_utc,
                        operator_id=operator_id,
                        operator_name=operator_name,
                        reference=comp.reference,
                        note=comp.note,
                    ).to_dict()
                )

        elif comp.method == METHOD_CHECK:
            if not comp.due_date and not comp.due_at_utc:
                raise ValueError("برای مؤلفه چک باید تاریخ سررسید معتبر وارد شود.")
            if comp.status == CHECK_STATUS_CLEARED:
                comp.paid_amount = comp.amount
                events.append(
                    PaymentEvent(
                        component_id=comp.component_id,
                        event_type=EVENT_PAYMENT,
                        method=METHOD_CHECK,
                        amount=comp.amount,
                        affects_settled=1,
                        direction=comp.direction,
                        occurred_at_utc=now_iso,
                        due_date=comp.due_date,
                        due_at_utc=comp.due_at_utc,
                        operator_id=operator_id,
                        operator_name=operator_name,
                        reference=comp.reference,
                        note=comp.note,
                    ).to_dict()
                )
            elif comp.status == CHECK_STATUS_BOUNCED:
                comp.paid_amount = 0
                events.append(
                    PaymentEvent(
                        component_id=comp.component_id,
                        event_type=EVENT_BOUNCE,
                        method=METHOD_CHECK,
                        amount=comp.amount,
                        affects_settled=0,
                        direction=comp.direction,
                        occurred_at_utc=now_iso,
                        due_date=comp.due_date,
                        due_at_utc=comp.due_at_utc,
                        operator_id=operator_id,
                        operator_name=operator_name,
                        reference=comp.reference,
                        note=comp.note,
                    ).to_dict()
                )
            else:
                comp.status = CHECK_STATUS_PENDING
                comp.paid_amount = 0
                events.append(
                    PaymentEvent(
                        component_id=comp.component_id,
                        event_type=EVENT_ALLOCATION,
                        method=METHOD_CHECK,
                        amount=comp.amount,
                        affects_settled=0,
                        direction=comp.direction,
                        occurred_at_utc=now_iso,
                        due_date=comp.due_date,
                        due_at_utc=comp.due_at_utc,
                        operator_id=operator_id,
                        operator_name=operator_name,
                        reference=comp.reference,
                        note=comp.note,
                    ).to_dict()
                )

        elif comp.method == METHOD_INSTALLMENT:
            if comp.down_payment > comp.amount:
                raise ValueError("پیش‌پرداخت نمی‌تواند از مبلغ کل برنامه اقساط بیشتر باشد.")
            if not comp.slots:
                sched = build_installment_schedule_exact(
                    comp.amount,
                    comp.installment_count,
                    comp.due_date or raw.get("start_due_date") or "",
                    comp.interval_days,
                    down_payment=comp.down_payment,
                    first_paid=comp.first_paid,
                    tz_name=tz_name,
                    paid_timestamp_utc=now_iso,
                )
                comp.slots = sched["slots"]
                comp.due_date = sched["first_due_date"]
            slot_paid = sum(max(0, int(s.get("paid_amount") or 0)) for s in comp.slots)
            comp.paid_amount = comp.down_payment + slot_paid
            comp.status = (
                "settled"
                if comp.paid_amount >= comp.amount
                else ("partial" if comp.paid_amount > 0 else "open")
            )
            if comp.down_payment > 0:
                events.append(
                    PaymentEvent(
                        component_id=comp.component_id,
                        event_type=EVENT_PAYMENT,
                        method=METHOD_CASH,
                        amount=comp.down_payment,
                        affects_settled=1,
                        direction=comp.direction,
                        occurred_at_utc=now_iso,
                        operator_id=operator_id,
                        operator_name=operator_name,
                        reference=comp.reference or "down_payment",
                        note=comp.note,
                    ).to_dict()
                )
            for s in comp.slots:
                p_amt = max(0, int(s.get("paid_amount") or 0))
                if p_amt > 0:
                    events.append(
                        PaymentEvent(
                            component_id=comp.component_id,
                            event_type=EVENT_PAYMENT,
                            method=METHOD_INSTALLMENT,
                            amount=p_amt,
                            affects_settled=1,
                            direction=comp.direction,
                            occurred_at_utc=str(s.get("paid_at_utc") or now_iso),
                            due_date=str(s.get("due_date") or ""),
                            operator_id=operator_id,
                            operator_name=operator_name,
                            reference=comp.reference,
                            note=comp.note,
                            installment_slot_id=str(s.get("slot_id") or ""),
                        ).to_dict()
                    )

        components.append(comp)

    allocated_total = sum(
        c.amount
        for c in components
        if not (c.method == METHOD_CASH and c.status in ("cancelled", "failed"))
    )
    if components and total > 0:
        if allocated_total > total and not allow_excess_credit:
            raise ValueError(
                f"جمع مبالغ مؤلفه‌ها ({allocated_total:,}) از مبلغ کل سند ({total:,}) بیشتر است."
            )
        if allocated_total < total and not allow_under_allocation:
            raise ValueError(
                f"جمع مبالغ مؤلفه‌ها ({allocated_total:,}) باید دقیقاً برابر مبلغ کل سند ({total:,}) باشد."
            )

    return [c.to_dict() for c in components], events


def apply_cash_component_action(
    component: Dict[str, Any],
    action: str,  # finalize | fail | cancel | reverse
    *,
    operator_id: Optional[int] = None,
    operator_name: str = "",
    reference: str = "",
    note: str = "",
    occurred_at_utc: str = "",
) -> Tuple[Dict[str, Any], Dict[str, Any]]:
    """Transition a cash component and emit an immutable event."""
    comp = PaymentComponent.from_dict(component)
    if comp.method != METHOD_CASH:
        raise ValueError("فقط مؤلفه نقدی در این عملیات پشتیبانی می‌شود.")
    ts = occurred_at_utc or utc_now_iso()
    act = str(action or "").strip().lower()

    if act == "finalize":
        rem = max(0, comp.amount - comp.paid_amount)
        comp.status = "settled"
        comp.paid_amount = comp.amount
        evt = PaymentEvent(
            component_id=comp.component_id,
            event_type=EVENT_PAYMENT,
            method=METHOD_CASH,
            amount=rem if rem > 0 else comp.amount,
            affects_settled=1 if rem > 0 else 0,
            direction=comp.direction,
            occurred_at_utc=ts,
            due_date=comp.due_date,
            due_at_utc=comp.due_at_utc,
            operator_id=operator_id,
            operator_name=operator_name,
            reference=reference or comp.reference,
            note=note or comp.note,
        )
        return comp.to_dict(), evt.to_dict()

    if act in ("fail", "cancel", "reverse"):
        prev_paid = comp.paid_amount
        comp.status = "cancelled" if act == "cancel" else ("failed" if act == "fail" else "scheduled")
        comp.paid_amount = 0
        evt_type = EVENT_REVERSAL if prev_paid > 0 or act == "reverse" else EVENT_CANCEL
        evt = PaymentEvent(
            component_id=comp.component_id,
            event_type=evt_type,
            method=METHOD_CASH,
            amount=prev_paid if prev_paid > 0 else comp.amount,
            affects_settled=-1 if prev_paid > 0 else 0,
            direction=comp.direction,
            occurred_at_utc=ts,
            due_date=comp.due_date,
            due_at_utc=comp.due_at_utc,
            operator_id=operator_id,
            operator_name=operator_name,
            reference=reference or comp.reference,
            note=note or comp.note,
        )
        return comp.to_dict(), evt.to_dict()

    raise ValueError(f"عملیات نقدی ناشناخته: {action}")


def apply_check_status_action(
    component: Dict[str, Any],
    new_status: str,
    *,
    operator_id: Optional[int] = None,
    operator_name: str = "",
    reference: str = "",
    note: str = "",
    cleared_date: str = "",
    occurred_at_utc: str = "",
    linked_event_id: str = "",
    recovery_method: str = "",
) -> Tuple[Dict[str, Any], Dict[str, Any]]:
    """Transition a cheque component (pending/cleared/bounced/recovered) with immutable event."""
    comp = PaymentComponent.from_dict(component)
    if comp.method != METHOD_CHECK:
        raise ValueError("فقط مؤلفه چکی در این عملیات پشتیبانی می‌شود.")

    old_status = comp.status
    target = normalize_check_status_code(new_status)
    ts = occurred_at_utc or utc_now_iso()
    norm_cleared = format_gregorian_date_str(cleared_date) if cleared_date else ""

    if target == CHECK_STATUS_CLEARED:
        was_bounced = old_status == CHECK_STATUS_BOUNCED
        comp.status = CHECK_STATUS_CLEARED
        comp.cleared_date = norm_cleared or resolve_eval_context(ts)[1].isoformat()
        comp.paid_amount = comp.amount
        evt = PaymentEvent(
            component_id=comp.component_id,
            event_type=EVENT_RECOVERY if was_bounced else EVENT_PAYMENT,
            method=METHOD_CHECK,
            amount=comp.amount,
            affects_settled=1 if old_status != CHECK_STATUS_CLEARED else 0,
            direction=comp.direction,
            occurred_at_utc=ts,
            due_date=comp.due_date,
            due_at_utc=comp.due_at_utc,
            operator_id=operator_id,
            operator_name=operator_name,
            reference=reference or comp.reference or recovery_method,
            note=note or comp.note,
            linked_event_id=linked_event_id,
            check_id=comp.check_id,
        )
        return comp.to_dict(), evt.to_dict()

    if target == CHECK_STATUS_BOUNCED:
        was_cleared = old_status == CHECK_STATUS_CLEARED and comp.paid_amount > 0
        comp.status = CHECK_STATUS_BOUNCED
        comp.cleared_date = ""
        comp.paid_amount = 0
        evt = PaymentEvent(
            component_id=comp.component_id,
            event_type=EVENT_BOUNCE,
            method=METHOD_CHECK,
            amount=comp.amount,
            affects_settled=-1 if was_cleared else 0,
            direction=comp.direction,
            occurred_at_utc=ts,
            due_date=comp.due_date,
            due_at_utc=comp.due_at_utc,
            operator_id=operator_id,
            operator_name=operator_name,
            reference=reference or comp.reference,
            note=note or comp.note,
            check_id=comp.check_id,
        )
        return comp.to_dict(), evt.to_dict()

    # Revert to pending
    was_cleared = old_status == CHECK_STATUS_CLEARED and comp.paid_amount > 0
    comp.status = CHECK_STATUS_PENDING
    comp.cleared_date = ""
    comp.paid_amount = 0
    evt = PaymentEvent(
        component_id=comp.component_id,
        event_type=EVENT_REVERSAL if was_cleared else EVENT_ALLOCATION,
        method=METHOD_CHECK,
        amount=comp.amount,
        affects_settled=-1 if was_cleared else 0,
        direction=comp.direction,
        occurred_at_utc=ts,
        due_date=comp.due_date,
        due_at_utc=comp.due_at_utc,
        operator_id=operator_id,
        operator_name=operator_name,
        reference=reference or comp.reference,
        note=note or comp.note,
        linked_event_id=linked_event_id,
        check_id=comp.check_id,
    )
    return comp.to_dict(), evt.to_dict()


def apply_installment_slot_payment(
    component: Dict[str, Any],
    slot_id: str,
    pay_amount: int,
    *,
    operator_id: Optional[int] = None,
    operator_name: str = "",
    reference: str = "",
    note: str = "",
    occurred_at_utc: str = "",
) -> Tuple[Dict[str, Any], Dict[str, Any]]:
    """Pay full or partial amount on one specific installment slot without touching other slots."""
    comp = PaymentComponent.from_dict(component)
    if comp.method != METHOD_INSTALLMENT:
        raise ValueError("فقط مؤلفه اقساطی در این عملیات پشتیبانی می‌شود.")
    amt = int(pay_amount or 0)
    if amt <= 0:
        raise ValueError("مبلغ پرداخت قسط باید بزرگ‌تر از صفر باشد.")

    ts = occurred_at_utc or utc_now_iso()
    if not str(slot_id or "").strip():
        raise ValueError("شناسه قسط نامعتبر است.")
    target_slot = None
    for s in comp.slots:
        if str(s.get("slot_id") or "") == str(slot_id or "") or str(s.get("installment_number") or "") == str(slot_id or ""):
            target_slot = s
            break
    if target_slot is None:
        raise ValueError("قسط مورد نظر یافت نشد.")

    due_amt = max(0, int(target_slot.get("due_amount") or 0))
    already_paid = max(0, int(target_slot.get("paid_amount") or 0))
    remaining = max(0, due_amt - already_paid)
    if amt > remaining:
        raise ValueError(f"مبلغ پرداخت ({amt:,}) از مانده این قسط ({remaining:,}) بیشتر است.")

    target_slot["paid_amount"] = already_paid + amt
    target_slot["remaining_amount"] = max(0, due_amt - target_slot["paid_amount"])
    target_slot["paid_at_utc"] = ts
    if note:
        target_slot["note"] = note

    total_paid = comp.down_payment + sum(max(0, int(s.get("paid_amount") or 0)) for s in comp.slots)
    comp.paid_amount = total_paid
    comp.status = "settled" if total_paid >= comp.amount else ("partial" if total_paid > 0 else "open")

    evt = PaymentEvent(
        component_id=comp.component_id,
        event_type=EVENT_PAYMENT,
        method=METHOD_INSTALLMENT,
        amount=amt,
        affects_settled=1,
        direction=comp.direction,
        occurred_at_utc=ts,
        due_date=str(target_slot.get("due_date") or ""),
        operator_id=operator_id,
        operator_name=operator_name,
        reference=reference or comp.reference,
        note=note or comp.note,
        installment_slot_id=str(target_slot.get("slot_id") or ""),
    )
    return comp.to_dict(), evt.to_dict()


def reallocate_remaining_obligation(
    total_amount: int,
    prior_components: Sequence[Dict[str, Any]],
    prior_events: Sequence[Dict[str, Any]],
    new_remaining_components: Sequence[Dict[str, Any]],
    *,
    direction: str = DIRECTION_RECEIVABLE,
    counterparty: str = "",
    allow_excess_credit: bool = False,
    allow_under_allocation: bool = True,
    tz_name: str = DEFAULT_TIMEZONE_NAME,
    operator_id: Optional[int] = None,
    operator_name: str = "",
) -> Tuple[List[Dict[str, Any]], List[Dict[str, Any]]]:
    """Reallocate only unpaid remaining obligation while preserving historical finalized events."""
    history_events = [PaymentEvent.from_dict(e) for e in (prior_events or ()) if isinstance(e, dict)]
    settled_from_history = max(0, sum(e.amount * e.affects_settled for e in history_events))
    remaining_obligation = max(0, int(total_amount or 0) - settled_from_history)

    preserved_settled_components: List[Dict[str, Any]] = []
    for c in (prior_components or ()):
        if not isinstance(c, dict):
            continue
        m_c = c.get("method")
        if m_c == METHOD_CASH and c.get("status") == "settled":
            preserved_settled_components.append(dict(c))
        elif m_c == METHOD_CHECK and normalize_check_status_code(c.get("status")) == CHECK_STATUS_CLEARED:
            preserved_settled_components.append(dict(c))
        elif m_c == METHOD_INSTALLMENT and int(c.get("paid_amount") or 0) > 0:
            # Preserve only settled portion of partially paid installment plans so unpaid slots
            # are reallocated cleanly in new_comps without double-counting open due dates/amounts.
            inst_copy = dict(c)
            paid_portion = max(0, int(c.get("paid_amount") or 0))
            inst_copy["amount"] = paid_portion
            inst_copy["down_payment"] = min(max(0, int(c.get("down_payment") or 0)), paid_portion)
            inst_copy["status"] = "settled"
            paid_slots = []
            for s in (c.get("slots") or ()):
                if isinstance(s, dict) and int(s.get("paid_amount") or 0) > 0:
                    s_copy = dict(s)
                    s_copy["due_amount"] = int(s_copy.get("paid_amount") or 0)
                    s_copy["remaining_amount"] = 0
                    paid_slots.append(s_copy)
            inst_copy["slots"] = paid_slots
            preserved_settled_components.append(inst_copy)

    new_comps, new_evts = normalize_component_payload(
        remaining_obligation,
        new_remaining_components,
        direction=direction,
        counterparty=counterparty,
        allow_excess_credit=allow_excess_credit,
        allow_under_allocation=allow_under_allocation,
        tz_name=tz_name,
        operator_id=operator_id,
        operator_name=operator_name,
    )
    combined_components = preserved_settled_components + new_comps
    combined_events = [e.to_dict() for e in history_events] + new_evts
    return combined_components, combined_events


# ---------------------------------------------------------------------------
# Authoritative Settlement Evaluation
# ---------------------------------------------------------------------------


@dataclass
class SettlementEvaluation:
    total_amount: int
    settled_paid: int
    unpaid_balance: int
    overpaid_credit: int
    pending_check_amount: int
    bounced_check_amount: int
    scheduled_cash_amount: int
    unpaid_installment_amount: int
    progress_state: str
    timing_state: str
    combined_state: str
    payment_method_label: str
    quick_selector_value: str
    earliest_due_date: str
    overdue_count: int
    due_today_count: int
    pending_count: int
    has_bounced_check: bool
    direction: str
    progress_color: Optional[Dict[str, str]]
    timing_color: Optional[Dict[str, str]]
    eval_time_utc: str
    eval_local_date: str

    def to_dict(self) -> Dict[str, Any]:
        return asdict(self)


def evaluate_settlement(
    total_amount: int,
    components: Optional[Sequence[Dict[str, Any]]] = None,
    events: Optional[Sequence[Dict[str, Any]]] = None,
    *,
    settled_paid_override: Optional[int] = None,
    eval_time: Any = None,
    tz_name: str = DEFAULT_TIMEZONE_NAME,
    direction: str = DIRECTION_RECEIVABLE,
    dark_mode: bool = False,
) -> SettlementEvaluation:
    """Derive settlement progress and payment timing cleanly from components + event ledger."""
    total = max(0, int(total_amount or 0))
    eval_utc, eval_local_date = resolve_eval_context(eval_time, tz_name=tz_name)
    parsed_components = [
        PaymentComponent.from_dict(c) for c in (components or ()) if isinstance(c, dict)
    ]
    parsed_events = [
        PaymentEvent.from_dict(e) for e in (events or ()) if isinstance(e, dict)
    ]

    if settled_paid_override is not None:
        settled_paid = max(0, int(settled_paid_override))
    elif parsed_events:
        settled_paid = max(0, sum(e.amount * e.affects_settled for e in parsed_events))
    else:
        settled_paid = 0
        for comp in parsed_components:
            if comp.method == METHOD_CASH and comp.status == "settled":
                settled_paid += comp.paid_amount if comp.paid_amount > 0 else comp.amount
            elif comp.method == METHOD_CHECK and comp.status == CHECK_STATUS_CLEARED:
                settled_paid += comp.paid_amount if comp.paid_amount > 0 else comp.amount
            elif comp.method == METHOD_INSTALLMENT:
                if comp.slots:
                    settled_paid += comp.down_payment + sum(max(0, int(s.get("paid_amount") or 0)) for s in comp.slots)
                else:
                    settled_paid += comp.paid_amount

    unpaid_balance = max(0, total - settled_paid)
    overpaid_credit = max(0, settled_paid - total)

    pending_check_amount = 0
    bounced_check_amount = 0
    scheduled_cash_amount = 0
    unpaid_installment_amount = 0
    has_bounced = False

    methods_seen = set()
    due_candidates: List[Tuple[int, str, str]] = []  # (priority: 3 overdue, 2 due, 1 pending, due_iso, timing)

    def _push_due(due_val: str, *, is_check: bool) -> None:
        timing = evaluate_due_timing(due_val, eval_time=eval_utc, is_check=is_check, tz_name=tz_name, is_paid=False)
        if not timing:
            return
        prio = 3 if timing == TIMING_OVERDUE else (2 if timing == TIMING_DUE else 1)
        due_d = format_gregorian_date_str(due_val, tz_name=tz_name) or due_val
        due_candidates.append((prio, due_d, timing))

    for comp in parsed_components:
        if comp.method == METHOD_CASH:
            if comp.status in ("cancelled", "failed"):
                continue
            methods_seen.add(METHOD_CASH)
            if comp.status == "scheduled":
                rem_cash = max(0, comp.amount - comp.paid_amount)
                if rem_cash > 0:
                    scheduled_cash_amount += rem_cash
                    _push_due(comp.due_at_utc or comp.due_date, is_check=False)
        elif comp.method == METHOD_CHECK:
            methods_seen.add(METHOD_CHECK)
            if comp.status == CHECK_STATUS_PENDING:
                pending_check_amount += comp.amount
                _push_due(comp.due_at_utc or comp.due_date, is_check=True)
            elif comp.status == CHECK_STATUS_BOUNCED:
                has_bounced = True
                unrecovered = (
                    0
                    if comp.replaced_by_check_id
                    else max(0, int(comp.amount) - max(0, int(comp.recovered_amount)))
                )
                if unrecovered > 0:
                    bounced_check_amount += unrecovered
                    if comp.due_at_utc or comp.due_date:
                        _push_due(comp.due_at_utc or comp.due_date, is_check=True)
        elif comp.method == METHOD_INSTALLMENT:
            methods_seen.add(METHOD_INSTALLMENT)
            if comp.slots:
                for slot in comp.slots:
                    due_amt = max(0, int(slot.get("due_amount") or 0))
                    paid_amt = max(0, int(slot.get("paid_amount") or 0))
                    rem_slot = max(0, due_amt - paid_amt)
                    if rem_slot > 0:
                        unpaid_installment_amount += rem_slot
                        _push_due(str(slot.get("due_date") or ""), is_check=False)
            else:
                rem_inst = max(0, comp.amount - comp.paid_amount)
                if rem_inst > 0:
                    unpaid_installment_amount += rem_inst
                    if comp.due_date:
                        _push_due(comp.due_date, is_check=False)

    if total == 0:
        progress_state = PROGRESS_SETTLED
    elif settled_paid >= total and pending_check_amount == 0:
        progress_state = PROGRESS_SETTLED
    elif settled_paid > 0:
        progress_state = PROGRESS_PARTIAL
    else:
        progress_state = PROGRESS_UNSETTLED

    overdue_count = sum(1 for p, _, _ in due_candidates if p == 3)
    due_today_count = sum(1 for p, _, _ in due_candidates if p == 2)
    pending_count = sum(1 for p, _, _ in due_candidates if p == 1)

    timing_state = TIMING_NONE
    earliest_due_date = ""
    if unpaid_balance > 0 or pending_check_amount > 0 or scheduled_cash_amount > 0 or unpaid_installment_amount > 0:
        if due_candidates:
            # Strict priority: Overdue > Due > Pending; earliest date wins within same priority
            max_prio = max(p for p, _, _ in due_candidates)
            filtered = [item for item in due_candidates if item[0] == max_prio]
            filtered.sort(key=lambda item: item[1] or "9999-12-31")
            _, earliest_due_date, timing_state = filtered[0]

    if len(methods_seen) > 1 or sum(1 for c in parsed_components if c.method == METHOD_CASH and not c.is_immediate) > 1:
        method_label = METHOD_LABELS[METHOD_MIXED]
    elif len(methods_seen) == 1:
        only = next(iter(methods_seen))
        method_label = METHOD_LABELS[only]
    else:
        method_label = METHOD_LABELS[METHOD_CASH]

    combined = progress_state
    if timing_state:
        combined = f"{progress_state} ({timing_state})"

    return SettlementEvaluation(
        total_amount=total,
        settled_paid=settled_paid,
        unpaid_balance=unpaid_balance,
        overpaid_credit=overpaid_credit,
        pending_check_amount=pending_check_amount,
        bounced_check_amount=bounced_check_amount,
        scheduled_cash_amount=scheduled_cash_amount,
        unpaid_installment_amount=unpaid_installment_amount,
        progress_state=progress_state,
        timing_state=timing_state,
        combined_state=combined,
        payment_method_label=method_label,
        quick_selector_value=QUICK_SETTLED if progress_state == PROGRESS_SETTLED else QUICK_UNSETTLED,
        earliest_due_date=earliest_due_date,
        overdue_count=overdue_count,
        due_today_count=due_today_count,
        pending_count=pending_count,
        has_bounced_check=has_bounced,
        direction=direction,
        progress_color=get_status_color_spec(progress_state, dark_mode=dark_mode),
        timing_color=get_status_color_spec(timing_state, dark_mode=dark_mode) if timing_state else None,
        eval_time_utc=eval_utc.strftime("%Y-%m-%dT%H:%M:%S.%f")[:-3] + "Z",
        eval_local_date=eval_local_date.isoformat(),
    )


# ---------------------------------------------------------------------------
# Repository Interface (Prompt 3 architectural contract)
# ---------------------------------------------------------------------------


class SettlementRepository(Protocol):
    """Repository boundary between UI/domain services and SQLite/SQLCipher storage."""

    def get_settlement_bundle(self, ref_type: str, invoice_number: str) -> Dict[str, Any]:
        """Load stored component collection, event ledger, and derived evaluation for an invoice."""
        ...

    def save_settlement_bundle(
        self,
        ref_type: str,
        invoice_number: str,
        *,
        total_amount: int,
        components: Sequence[Dict[str, Any]],
        events: Sequence[Dict[str, Any]],
        direction: str = DIRECTION_RECEIVABLE,
        operator_id: Optional[int] = None,
    ) -> Dict[str, Any]:
        """Persist component snapshots and append new immutable ledger events atomically."""
        ...

    def append_payment_event(
        self,
        ref_type: str,
        invoice_number: str,
        event: Dict[str, Any],
    ) -> str:
        """Append one immutable payment event without mutating prior rows."""
        ...

    def record_party_cash_settlement(
        self,
        party_kind: str,
        party_id: int,
        invoice_number: str,
        amount: int,
        *,
        is_scheduled: bool = False,
        due_date: str = "",
        operator_id: Optional[int] = None,
        reference: str = "",
        note: str = "",
    ) -> Dict[str, Any]:
        """Record an immediate or scheduled cash payment against a party invoice."""
        ...

    def update_check_status(
        self,
        check_id: int,
        new_status: str,
        cleared_date: Optional[str] = None,
        expected_version: Optional[int] = None,
        *,
        operator_id: Optional[int] = None,
        note: str = "",
    ) -> None:
        """Update cheque lifecycle state and append bounce/clear/recovery events."""
        ...

    def recover_bounced_check(
        self,
        check_id: int,
        recovery_method: str,
        amount: Optional[int] = None,
        *,
        replacement_due_date: str = "",
        replacement_reference: str = "",
        operator_id: Optional[int] = None,
        note: str = "",
    ) -> Dict[str, Any]:
        """Record explicit recovery (cash / replacement cheque / re-clear) for a bounced cheque."""
        ...
