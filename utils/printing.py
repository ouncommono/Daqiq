# utils/printing.py
"""Commercial monochrome (black & white) A5/A4 RTL printing & editable Word (.docx) export for Daqiq."""

from __future__ import annotations

import html
import io
import os
import re
from dataclasses import dataclass, field
from typing import Any, Callable, Dict, List, Optional, Sequence, Tuple

from docx import Document
from docx.enum.table import WD_TABLE_ALIGNMENT, WD_ALIGN_VERTICAL
from docx.enum.text import WD_ALIGN_PARAGRAPH
from docx.oxml import OxmlElement, parse_xml
from docx.oxml.ns import nsdecls, qn
from docx.shared import Mm, Pt, RGBColor
from PySide6.QtCore import QBuffer, QIODevice, QMarginsF, QPointF, QRectF, QSizeF, Qt
from PySide6.QtGui import QColor, QFont, QImage, QPageLayout, QPageSize, QPainter, QTextDocument, QTextOption
from PySide6.QtPrintSupport import QPrintDialog, QPrintPreviewWidget, QPrinter
from PySide6.QtWidgets import (
    QComboBox,
    QDialog,
    QFileDialog,
    QHBoxLayout,
    QLabel,
    QMessageBox,
    QPushButton,
    QVBoxLayout,
)

# Strictly excluded internal financial/technical terms on customer-facing invoices
FORBIDDEN_SALES_INVOICE_TERMS = (
    "بهای تمام‌شده",
    "بهای تمام شده",
    "قیمت خرید",
    "سود واحد",
    "سود کل",
    "سود خالص",
    "سود فروش",
    "درصد سود",
    "قیمت پیشنهادی",
    "هزینه ارتقا",
    "کد محموله",
    "شناسه فاکتور خرید",
    "شناسه فاکتور تأمین‌کننده",
    "کارمزد",
    "unit_cost_price",
    "unit_profit",
    "total_profit",
)

_BIDI_STRIP_RE = re.compile(r"[\u2066-\u2069]")

_DATE_TIME_TOKEN_RE = re.compile(
    r"("
    r"[0-9۰-۹٠-٩]{2,4}[/\-][0-9۰-۹٠-٩]{1,2}[/\-][0-9۰-۹٠-٩]{1,4}"
    r"(?:\s+[0-9۰-۹٠-٩]{1,2}:[0-9۰-۹٠-٩]{2}(?::[0-9۰-۹٠-٩]{2})?(?:\s*(?:AM|PM|am|pm))?)?"
    r"|"
    r"[0-9۰-۹٠-٩]{1,2}:[0-9۰-۹٠-٩]{2}(?::[0-9۰-۹٠-٩]{2})?(?:\s*(?:AM|PM|am|pm))?"
    r")"
)


def isolate_bidi_dates(text: Any) -> str:
    """Strip any stray Unicode bidi isolate characters (U+2066..U+2069) without emitting invisible glyphs."""
    if text is None:
        return ""
    raw = str(text)
    if not raw:
        return raw
    return _BIDI_STRIP_RE.sub("", raw)


_PAREN_RTL_RE = re.compile(r"(\([^()]*[0-9۰-۹A-Za-z][^()]*\))")


def _esc_html_dates(val: Any) -> str:
    """Escape HTML, keep RTL parentheses properly oriented in Qt QTextDocument, and lock numeric date/time tokens LTR (zero U+2066..U+2069)."""
    raw = "" if val is None else str(val)
    if not raw:
        return ""
    cleaned = _BIDI_STRIP_RE.sub("", raw)

    def _fmt_segment(seg: str) -> str:
        parts: List[str] = []
        pos = 0
        for m in _DATE_TIME_TOKEN_RE.finditer(seg):
            if m.start() > pos:
                parts.append(html.escape(seg[pos:m.start()], quote=True))
            tok_html = html.escape(m.group(1), quote=True).replace(" ", "&nbsp;")
            parts.append(f"<bdo dir='ltr' style='unicode-bidi:bidi-override;'>{tok_html}</bdo>")
            pos = m.end()
        if pos < len(seg):
            parts.append(html.escape(seg[pos:], quote=True))
        return "".join(parts)

    out: List[str] = []
    pos = 0
    for pm in _PAREN_RTL_RE.finditer(cleaned):
        if pm.start() > pos:
            out.append(_fmt_segment(cleaned[pos:pm.start()]))
        inner = _fmt_segment(pm.group(1))
        out.append(f"<span dir='rtl'>{inner}</span>")
        pos = pm.end()
    if pos < len(cleaned):
        out.append(_fmt_segment(cleaned[pos:]))
    return "".join(out)

PAPER_SIZE_MAP = {
    "A5": QPageSize.PageSizeId.A5,
    "A4": QPageSize.PageSizeId.A4,
}

_ASCII_TO_PERSIAN = str.maketrans("0123456789,", "۰۱۲۳۴۵۶۷۸۹٬")
_PERSIAN_TO_ASCII = str.maketrans("۰۱۲۳۴۵۶۷۸۹٠١٢٣٤٥٦٧٨٩٬", "01234567890123456789,")


def to_persian_digits(text: Any) -> str:
    """Convert ASCII digits & commas into clean Persian digits and separator."""
    if text is None:
        return ""
    return str(text).translate(_ASCII_TO_PERSIAN)


def fmt_digits_for_lang(text: Any, language: str = "fa") -> str:
    """Format numerals according to active language (Persian digits in 'fa', ASCII in 'en')."""
    if text is None:
        return ""
    if str(language or "fa").strip().lower() == "en":
        return to_ascii_digits(text)
    return to_persian_digits(text)


def to_ascii_digits(text: Any) -> str:
    """Normalize Persian/Arabic numerals to ASCII digits for parsing."""
    if text is None:
        return ""
    return str(text).translate(_PERSIAN_TO_ASCII)


def default_print_filename(
    prefix: str = "Daqiq",
    ext: str = "pdf",
    calendar_mode: str = "jalali",
    tz_name: Optional[str] = None,
) -> str:
    """Generate a descriptive timestamped export filename using active calendar/timezone/NTP clock."""
    from utils import datetime_format as _dtf

    date_part = _dtf.get_today_date(cal_type=str(calendar_mode or "jalali"), tz_name=tz_name).replace("/", "-")
    time_part = _dtf.get_now_time(time_fmt="24h", tz_name=tz_name).replace(":", "-")
    safe_prefix = re.sub(r"[^A-Za-z0-9_\-]+", "_", str(prefix or "Daqiq")).strip("_") or "Daqiq"
    clean_ext = str(ext or "pdf").lstrip(".")
    return f"{safe_prefix}_{date_part}_{time_part}.{clean_ext}"


def _fmt_int_lang(val: Any, language: str = "fa") -> str:
    if val is None or isinstance(val, bool):
        return fmt_digits_for_lang("0", language)
    if isinstance(val, (int, float)):
        return fmt_digits_for_lang(f"{int(round(val)):,}", language)
    clean = to_ascii_digits(str(val)).replace(",", "").strip()
    if clean.lstrip("-").isdigit():
        return fmt_digits_for_lang(f"{int(clean):,}", language)
    return fmt_digits_for_lang(str(val).strip() or "0", language)


def _fmt_int_fa(val: Any) -> str:
    return _fmt_int_lang(val, "fa")


def _esc(val: Any) -> str:
    return html.escape("" if val is None else str(val), quote=True)


def assert_no_internal_cost_leakage(rendered_text: str) -> None:
    """Verify no internal cost, margin, batch ID, or profit term leaks into customer invoices."""
    lowered = to_ascii_digits(rendered_text).lower()
    for term in FORBIDDEN_SALES_INVOICE_TERMS:
        if term.lower() in lowered:
            raise ValueError(f"Internal financial term leaked into customer invoice: {term}")


@dataclass
class PrintDocumentSpec:
    """Unified structured document representation powering both B&W A5/A4 Print and Editable Word (.docx)."""

    section_key: str
    title: str
    shop_name: str = "فروشگاه دقیق"
    shop_phone: str = ""
    print_time: str = ""
    meta_pairs: List[Tuple[str, str]] = field(default_factory=list)
    headers: List[str] = field(default_factory=list)
    rows: List[List[str]] = field(default_factory=list)
    right_align_cols: set[int] = field(default_factory=set)
    col_widths_pct: Optional[List[int]] = None
    summary_pairs: List[Tuple[str, str]] = field(default_factory=list)
    notes: str = ""
    signatures: Optional[Tuple[str, str]] = None
    chart_png_bytes: Optional[bytes] = None
    customer_privacy_strict: bool = False
    calendar_mode: str = "jalali"
    language: str = ""

    def __post_init__(self):
        if not self.language:
            try:
                from utils.i18n import get_active_language
                self.language = get_active_language()
            except Exception:
                self.language = "fa"


# ---------------------------------------------------------------------------
# Spec Builders for ALL 12 Store Sections
# ---------------------------------------------------------------------------

def build_sales_invoice_spec(
    records: Sequence[Dict[str, Any]],
    shop_info: Optional[Dict[str, Any]] = None,
) -> PrintDocumentSpec:
    """Customer-only concise Sales Invoice («فاکتور فروش»): zero internal cost, profit, batch, or tech jargon."""
    shop = shop_info or {}
    try:
        from utils.i18n import get_active_language
        _lang = get_active_language()
    except Exception:
        _lang = "fa"
    is_en = _lang == "en"
    unit_lbl = "Toman" if is_en else "تومان"
    shop_name = str(shop.get("shop_name") or ("Daqiq Store" if is_en else "فروشگاه دقیق")).strip()
    shop_phone = str(shop.get("phone") or "").strip()
    print_time = fmt_digits_for_lang(str(shop.get("print_time") or "-").strip(), _lang)

    first = records[0] if records else {}
    inv_nos = list(dict.fromkeys(to_ascii_digits(str(r.get("invoice_number") or "").strip()) for r in records if str(r.get("invoice_number") or "").strip()))
    inv_display = (", " if is_en else "، ").join(inv_nos) if inv_nos else "-"
    customer = str(first.get("customer_name") or "").strip()
    cust_phone = str(first.get("customer_phone") or "").strip()
    seller_name = str(first.get("seller_name") or first.get("employee_name") or "").strip()
    sale_dt = fmt_digits_for_lang(str(first.get("sale_datetime") or print_time or "-").strip(), _lang)

    meta: List[Tuple[str, str]] = [
        ("Invoice No." if is_en else "شماره فاکتور", inv_display),
        ("Date & Time" if is_en else "تاریخ و ساعت", sale_dt),
        ("Customer" if is_en else "خریدار", customer if customer and customer != "-" else "-"),
        ("Customer Phone" if is_en else "تلفن خریدار", fmt_digits_for_lang(cust_phone, _lang) if cust_phone and cust_phone != "-" else "-"),
        ("Seller" if is_en else "فروشنده", seller_name if seller_name and seller_name != "-" else "-"),
    ]

    rows: List[List[str]] = []
    grand_total = 0
    grand_discount = 0
    grand_paid_row = 0
    any_installment = False
    has_warranty = False
    clean_notes: List[str] = []
    inv_extra_seen: Dict[str, int] = {}
    inv_paid_seen: Dict[str, int] = {}
    inv_total_seen: Dict[str, int] = {}

    for r in records:
        w = str(r.get("warranty_text") or "").strip()
        if w and w not in ("ندارد", "-", "بدون گارانتی", "None"):
            has_warranty = True

    headers = ["Row" if is_en else "ردیف", "Item Description" if is_en else "شرح کالا"]
    right_cols = {1}
    if has_warranty:
        headers.append("Warranty" if is_en else "گارانتی")
        widths = [7, 41, 16, 8, 14, 14]
    else:
        widths = [7, 51, 10, 16, 16]
    headers.extend(["Qty" if is_en else "تعداد", f"Unit Price ({unit_lbl})" if is_en else "فی (تومان)", f"Total ({unit_lbl})" if is_en else "مبلغ کل (تومان)"])

    for idx, item in enumerate(records, 1):
        qty = int(item.get("qty") or 0)
        unit_price = int(item.get("actual_unit_price") or 0)
        disc = int(item.get("total_discount") or 0)
        line_total = int(item.get("total_amount") or 0)
        paid = int(item.get("paid_amount") or 0)
        inv_key = str(item.get("invoice_number") or f"__row_{idx}")
        if str(item.get("hdr_extra_cost_mode") or "separate") != "proportional" and item.get("hdr_extra_cost_total") is not None and inv_key not in inv_extra_seen:
            inv_extra_seen[inv_key] = int(item.get("hdr_extra_cost_total") or 0)
        if item.get("hdr_paid_amount") is not None and inv_key not in inv_paid_seen:
            inv_paid_seen[inv_key] = int(item.get("hdr_paid_amount") or 0)
        if item.get("hdr_total_amount") is not None and inv_key not in inv_total_seen:
            inv_total_seen[inv_key] = int(item.get("hdr_total_amount") or 0)
        grand_total += line_total
        grand_discount += disc
        grand_paid_row += paid
        st_str = str(item.get("settlement_status") or "")
        if (
            str(item.get("payment_type") or "").lower() in ("installment", "credit")
            or "اقساط" in st_str
            or (line_total > paid and paid >= 0)
        ):
            any_installment = True

        bm = " ".join(
            v for v in (str(item.get("brand") or "").strip(), str(item.get("model") or "").strip())
            if v
        )
        raw_title = str(item.get("product_title") or item.get("description") or ("Item" if is_en else "کالا")).strip()
        if not bm and "|" in raw_title:
            raw_title = raw_title.split("|", 1)[1].strip() or raw_title
        title = to_ascii_digits(bm or raw_title)
        row = [fmt_digits_for_lang(idx, _lang), title]
        if has_warranty:
            w = str(item.get("warranty_text") or "").strip()
            row.append(fmt_digits_for_lang(w if w and w != "-" else ("None" if is_en else "ندارد"), _lang))
        row.extend([_fmt_int_lang(qty, _lang), _fmt_int_lang(unit_price, _lang), _fmt_int_lang(line_total, _lang)])
        rows.append(row)

        n = str(item.get("notes") or "").strip()
        if n and not any(bad in n.lower() for bad in FORBIDDEN_SALES_INVOICE_TERMS):
            clean_notes.append(n)

    total_extra_hdr = sum(inv_extra_seen.values()) if inv_extra_seen else sum(int(r.get("extra_cost_share") or 0) for r in records)
    grand_paid = sum(inv_paid_seen.values()) if inv_paid_seen else grand_paid_row
    grand_payable = max(sum(inv_total_seen.values()), grand_total + total_extra_hdr) if inv_total_seen else (grand_total + total_extra_hdr)

    summary: List[Tuple[str, str]] = []
    if grand_discount > 0:
        summary.append(("Total Discount" if is_en else "تخفیف کل", f"{_fmt_int_lang(grand_discount, _lang)} {unit_lbl}"))
    if total_extra_hdr > 0:
        summary.append(("Items Subtotal" if is_en else "جمع کل اقلام", f"{_fmt_int_lang(grand_total, _lang)} {unit_lbl}"))
        summary.append(("Invoice Incidental Cost" if is_en else "هزینه جانبی فاکتور", f"{_fmt_int_lang(total_extra_hdr, _lang)} {unit_lbl}"))
    summary.append(("Total Payable" if is_en else "جمع کل قابل پرداخت", f"{_fmt_int_lang(grand_payable, _lang)} {unit_lbl}"))
    remaining = max(0, grand_payable - grand_paid)
    first_item = records[0] if records else {}
    sub_lbl = str(first_item.get("settlement_subtype") or "").strip()
    st_lbl = str(first_item.get("settlement_status") or "تسویه‌شده").strip()
    is_chk = (
        sub_lbl == "تسویه چکی"
        or str(first_item.get("payment_type") or "").strip().lower() == "check"
    )
    chk_due = str(first_item.get("check_due_date") or "").strip()
    chk_st = str(first_item.get("check_status") or "").strip()
    chk_st_lbl = (
        {"pending": "Pending", "cleared": "Cleared", "bounced": "Bounced"}.get(chk_st, "")
        if is_en
        else {"pending": "در انتظار وصول", "cleared": "وصول شده", "bounced": "برگشتی"}.get(chk_st, "")
    )
    pay_adj = grand_paid - grand_payable if (st_lbl == "تسویه‌شده" and grand_paid > 0 and grand_paid != grand_payable) else 0
    if pay_adj != 0:
        lbl_adj = ("Settlement Discount" if pay_adj < 0 else "Settlement Surcharge") if is_en else ("تخفیف تسویه" if pay_adj < 0 else "تشدید تسویه")
        summary.append((lbl_adj, f"{_fmt_int_lang(abs(pay_adj), _lang)} {unit_lbl}"))
    if is_chk:
        chk_parts = [sub_lbl or (("Partial (Check)" if remaining > 0 else "Check Settlement") if is_en else ("تسویه جزئی (چکی)" if remaining > 0 else "تسویه چکی"))]
        if chk_due:
            chk_parts.append(f"{'Due' if is_en else 'سررسید'}: {fmt_digits_for_lang(chk_due, _lang)}")
        if chk_st_lbl:
            chk_parts.append(chk_st_lbl)
        summary.append(("Payment Method" if is_en else "نحوه پرداخت", " — ".join(chk_parts)))
        summary.append(("Paid Amount" if is_en else "مبلغ پرداخت‌شده", f"{_fmt_int_lang(grand_paid, _lang)} {unit_lbl}"))
        if remaining > 0:
            summary.append(("Remaining Balance" if is_en else "مانده حساب", f"{_fmt_int_lang(remaining, _lang)} {unit_lbl}"))
    elif any_installment:
        summary.append(("Payment Method" if is_en else "نحوه پرداخت", sub_lbl or ("Partial (Installment)" if is_en else "تسویه جزئی (اقساطی)")))
        summary.append(("Paid / Down Payment" if is_en else "مبلغ پرداخت‌شده / پیش‌پرداخت", f"{_fmt_int_lang(grand_paid, _lang)} {unit_lbl}"))
        summary.append(("Remaining Balance" if is_en else "مانده حساب", f"{_fmt_int_lang(remaining, _lang)} {unit_lbl}"))
    elif remaining > 0 and st_lbl != "تسویه‌شده":
        summary.append(("Payment Status" if is_en else "وضعیت پرداخت", sub_lbl or st_lbl))
        summary.append(("Paid Amount" if is_en else "مبلغ پرداخت‌شده", f"{_fmt_int_lang(grand_paid, _lang)} {unit_lbl}"))
        summary.append(("Remaining Balance" if is_en else "مانده حساب", f"{_fmt_int_lang(remaining, _lang)} {unit_lbl}"))
    else:
        summary.append(("Payment Status" if is_en else "وضعیت پرداخت", sub_lbl or ("Cash Settlement" if is_en else "تسویه نقدی")))
        summary.append(("Paid Amount" if is_en else "مبلغ پرداخت‌شده", f"{_fmt_int_lang(grand_paid, _lang)} {unit_lbl}"))

    return PrintDocumentSpec(
        section_key="sales",
        title="Sales Invoice" if is_en else "فاکتور فروش",
        shop_name=shop_name,
        shop_phone=fmt_digits_for_lang(shop_phone, _lang),
        print_time=print_time,
        meta_pairs=meta,
        headers=headers,
        rows=rows,
        right_align_cols=right_cols,
        col_widths_pct=widths,
        summary_pairs=summary,
        notes=" | ".join(dict.fromkeys(clean_notes)),
        signatures=("Seller Stamp & Signature", "Customer Signature") if is_en else ("مهر و امضای فروشنده", "امضای خریدار"),
        customer_privacy_strict=True,
    )


def build_proforma_invoice_spec(
    records: Sequence[Dict[str, Any]],
    shop_info: Optional[Dict[str, Any]] = None,
) -> PrintDocumentSpec:
    """Customer-only Proforma Invoice («پیش‌فاکتور فروش»): displays ONLY brand + model without cost/profit."""
    shop = shop_info or {}
    try:
        from utils.i18n import get_active_language
        _lang = get_active_language()
    except Exception:
        _lang = "fa"
    is_en = _lang == "en"
    unit_lbl = "Toman" if is_en else "تومان"
    shop_name = str(shop.get("shop_name") or ("Daqiq Store" if is_en else "فروشگاه دقیق")).strip()
    shop_phone = str(shop.get("phone") or "").strip()
    print_time = fmt_digits_for_lang(str(shop.get("print_time") or "-").strip(), _lang)

    first = records[0] if records else {}
    pf_nos = list(dict.fromkeys(to_ascii_digits(str(r.get("proforma_number") or "").strip()) for r in records if str(r.get("proforma_number") or "").strip()))
    pf_display = (", " if is_en else "، ").join(pf_nos) if pf_nos else "-"
    customer = str(first.get("customer_name") or "").strip()
    cust_phone = str(first.get("customer_phone") or "").strip()
    seller_name = str(first.get("seller_name") or first.get("employee_name") or "").strip()
    pf_dt = fmt_digits_for_lang(str(first.get("proforma_datetime") or print_time or "-").strip(), _lang)
    valid_until = fmt_digits_for_lang(str(first.get("valid_until") or "").strip(), _lang)

    meta: List[Tuple[str, str]] = [
        ("Proforma No." if is_en else "شماره پیش‌فاکتور", pf_display),
        ("Issue Date" if is_en else "تاریخ صدور", pf_dt),
        ("Valid Until" if is_en else "تاریخ اعتبار", valid_until if valid_until and valid_until != "-" else "-"),
        ("Customer" if is_en else "خریدار", customer if customer and customer != "-" else "-"),
        ("Customer Phone" if is_en else "تلفن خریدار", fmt_digits_for_lang(cust_phone, _lang) if cust_phone and cust_phone != "-" else "-"),
        ("Seller" if is_en else "فروشنده", seller_name if seller_name and seller_name != "-" else "-"),
    ]

    headers = (
        ["Row", "Item Description", "Qty", f"Unit Price ({unit_lbl})", f"Total ({unit_lbl})"]
        if is_en
        else ["ردیف", "شرح کالا", "تعداد", "فی (تومان)", "مبلغ کل (تومان)"]
    )
    widths = [8, 48, 10, 16, 18]
    rows: List[List[str]] = []
    grand_total = 0
    clean_notes: List[str] = []
    pf_extra_seen: Dict[str, int] = {}
    for idx, item in enumerate(records, 1):
        qty = int(item.get("qty") or 0)
        unit_price = int(item.get("actual_unit_price") or 0)
        line_total = int(item.get("line_total") or (qty * unit_price))
        grand_total += line_total
        pf_key = str(item.get("proforma_number") or f"__pf_{idx}")
        if str(item.get("hdr_extra_cost_mode") or "separate") != "proportional" and item.get("hdr_extra_cost_total") is not None and pf_key not in pf_extra_seen:
            pf_extra_seen[pf_key] = int(item.get("hdr_extra_cost_total") or 0)
        bm = " ".join(
            v for v in (str(item.get("brand") or "").strip(), str(item.get("model") or "").strip())
            if v
        )
        raw_title = str(item.get("product_title") or item.get("description") or ("Item" if is_en else "کالا")).strip()
        if not bm and "|" in raw_title:
            raw_title = raw_title.split("|", 1)[1].strip() or raw_title
        title = to_ascii_digits(bm or raw_title)
        rows.append([
            fmt_digits_for_lang(idx, _lang),
            title,
            _fmt_int_lang(qty, _lang),
            _fmt_int_lang(unit_price, _lang),
            _fmt_int_lang(line_total, _lang),
        ])
        n = str(item.get("notes") or "").strip()
        if n and not any(bad in n.lower() for bad in FORBIDDEN_SALES_INVOICE_TERMS):
            clean_notes.append(n)

    pf_extra = sum(pf_extra_seen.values())
    pf_grand_total = grand_total + pf_extra
    summary = [
        ("Item Count" if is_en else "تعداد ردیف", fmt_digits_for_lang(len(rows), _lang)),
    ]
    if pf_extra > 0:
        summary.append(("Items Subtotal" if is_en else "جمع کل اقلام", f"{_fmt_int_lang(grand_total, _lang)} {unit_lbl}"))
        summary.append(("Proforma Incidental Cost" if is_en else "هزینه جانبی پیش‌فاکتور", f"{_fmt_int_lang(pf_extra, _lang)} {unit_lbl}"))
    summary.append(("Proforma Grand Total" if is_en else "جمع کل پیش‌فاکتور", f"{_fmt_int_lang(pf_grand_total, _lang)} {unit_lbl}"))
    return PrintDocumentSpec(
        section_key="proformas",
        title="Proforma Invoice" if is_en else "پیش‌فاکتور فروش",
        shop_name=shop_name,
        shop_phone=fmt_digits_for_lang(shop_phone, _lang),
        print_time=print_time,
        meta_pairs=meta,
        headers=headers,
        rows=rows,
        right_align_cols={1},
        col_widths_pct=widths,
        summary_pairs=summary,
        notes=" | ".join(dict.fromkeys(clean_notes)),
        signatures=("Seller Stamp & Signature", "Customer Approval") if is_en else ("مهر و امضای فروشنده", "تأیید خریدار"),
        customer_privacy_strict=True,
    )


def build_purchase_voucher_spec(
    records: Sequence[Dict[str, Any]],
    shop_info: Optional[Dict[str, Any]] = None,
) -> PrintDocumentSpec:
    """Clean B&W Purchase / Stock-In Receipt («رسید خرید و ثبت محموله»)."""
    shop = shop_info or {}
    try:
        from utils.i18n import get_active_language
        _top_lang = get_active_language()
    except Exception:
        _top_lang = "fa"
    is_en = _top_lang == "en"
    unit_lbl = "Toman" if is_en else "تومان"
    shop_name = str(shop.get("shop_name") or ("Daqiq Store" if is_en else "فروشگاه دقیق")).strip()
    print_time = fmt_digits_for_lang(str(shop.get("print_time") or "-").strip(), _top_lang)

    headers = (
        ["Row", "Purchase Inv.", "Supplier Inv.", "Date & Time", "Supplier", "Product", "Qty", "Unit Purchase Price", f"Total ({unit_lbl})"]
        if is_en
        else ["ردیف", "شناسه فاکتور خرید", "شناسه فاکتور تأمین‌کننده", "تاریخ و ساعت", "تأمین‌کننده", "کالا", "تعداد", "قیمت خرید واحد", "جمع کل (تومان)"]
    )
    rows: List[List[str]] = []
    grand_total = 0
    grand_paid_row = 0
    inv_sep_extra: Dict[str, int] = {}
    inv_paid_seen: Dict[str, int] = {}
    inv_total_seen: Dict[str, int] = {}
    for idx, rec in enumerate(records, 1):
        tot = int(rec.get("total_bill") or 0)
        paid = int(rec.get("paid_amount") or 0)
        inv_key = str(rec.get("purchase_invoice_code") or rec.get("batch_code") or rec.get("invoice_number") or f"__b_{idx}")
        if str(rec.get("hdr_extra_cost_mode") or "separate") != "proportional" and rec.get("hdr_extra_cost_total") is not None:
            inv_sep_extra.setdefault(inv_key, int(rec.get("hdr_extra_cost_total") or 0))
        if rec.get("hdr_paid_amount") is not None:
            inv_paid_seen.setdefault(inv_key, int(rec.get("hdr_paid_amount") or 0))
        if rec.get("hdr_total_amount") is not None:
            inv_total_seen.setdefault(inv_key, int(rec.get("hdr_total_amount") or 0))
        grand_total += tot
        grand_paid_row += paid
        rows.append([
            fmt_digits_for_lang(idx, _top_lang),
            to_ascii_digits(str(rec.get("purchase_invoice_code") or rec.get("batch_code") or "-")),
            to_ascii_digits(str(rec.get("invoice_number") or "-")),
            fmt_digits_for_lang(rec.get("purchase_date") or "-", _top_lang),
            str(rec.get("supplier_name") or "-"),
            to_ascii_digits(str(rec.get("product_title") or "-")),
            _fmt_int_lang(rec.get("initial_qty"), _top_lang),
            _fmt_int_lang(rec.get("unit_purchase_price"), _top_lang),
            _fmt_int_lang(tot, _top_lang),
        ])

    sep_extra = sum(inv_sep_extra.values())
    grand_payable = max(sum(inv_total_seen.values()), grand_total + sep_extra) if inv_total_seen else (grand_total + sep_extra)
    grand_paid = sum(inv_paid_seen.values()) if inv_paid_seen else grand_paid_row
    grand_rem = max(0, grand_payable - grand_paid)
    summary_pairs = []
    if sep_extra > 0:
        summary_pairs.append(("Batch Items Subtotal" if is_en else "جمع اقلام محموله", f"{_fmt_int_lang(grand_total, _top_lang)} {unit_lbl}"))
        summary_pairs.append(("Purchase Incidental Cost" if is_en else "هزینه جانبی فاکتور خرید", f"{_fmt_int_lang(sep_extra, _top_lang)} {unit_lbl}"))
    summary_pairs.extend([
        ("Purchase Invoices Total" if is_en else "جمع کل فاکتورهای خرید", f"{_fmt_int_lang(grand_payable, _top_lang)} {unit_lbl}"),
        ("Total Paid" if is_en else "جمع پرداخت‌شده", f"{_fmt_int_lang(grand_paid, _top_lang)} {unit_lbl}"),
        ("Supplier Payable Balance" if is_en else "مانده بدهی به تأمین‌کننده", f"{_fmt_int_lang(grand_rem, _top_lang)} {unit_lbl}"),
    ])
    first_b = records[0] if records else {}
    b_sub = str(first_b.get("settlement_subtype") or "").strip()
    b_st = str(first_b.get("settlement_status") or "تسویه‌شده").strip()
    chk_notes = [
        f"{str(rec.get('settlement_subtype'))} ({'Due' if is_en else 'سررسید'}: {fmt_digits_for_lang(rec.get('check_due_date') or '-', _top_lang)})"
        for rec in records
        if str(rec.get("settlement_subtype") or "") == "تسویه چکی"
    ]
    if chk_notes:
        summary_pairs.append(("Settlement Details" if is_en else "جزئیات تسویه", chk_notes[0]))
    elif b_sub or b_st:
        summary_pairs.append(("Settlement Method" if is_en else "نحوه تسویه", b_sub or b_st))

    return PrintDocumentSpec(
        section_key="batches",
        title="Purchase & Stock-In Receipt" if is_en else "رسید خرید و ثبت محموله",
        shop_name=shop_name,
        print_time=print_time,
        meta_pairs=[("Item Count" if is_en else "تعداد اقلام", fmt_digits_for_lang(len(records), _top_lang)), ("Print Date" if is_en else "تاریخ چاپ", print_time)],
        headers=headers,
        rows=rows,
        right_align_cols={5},
        col_widths_pct=[5, 11, 12, 12, 13, 19, 7, 10, 11],
        summary_pairs=summary_pairs,
        signatures=("Storekeeper / Buyer Signature", "Management Approval") if is_en else ("امضای انباردار / خریدار", "تأیید مدیریت"),
    )


def build_service_or_upgrade_spec(
    kind: str,
    records: Sequence[Dict[str, Any]],
    shop_info: Optional[Dict[str, Any]] = None,
) -> PrintDocumentSpec:
    """Customer-safe B&W Service Receipt («فاکتور خدمات فنی») or Hardware Upgrade Receipt («رسید ارتقای کالا»)."""
    shop = shop_info or {}
    try:
        from utils.i18n import get_active_language
        _top_lang = get_active_language()
    except Exception:
        _top_lang = "fa"
    is_en = _top_lang == "en"
    unit_lbl = "Toman" if is_en else "تومان"
    shop_name = str(shop.get("shop_name") or ("Daqiq Store" if is_en else "فروشگاه دقیق")).strip()
    print_time = fmt_digits_for_lang(str(shop.get("print_time") or "-").strip(), _top_lang)

    if kind == "upgrades":
        headers = (
            ["Row", "Date", "Item / Upgrade Description", "New Specs", "Qty", f"Amount ({unit_lbl})"]
            if is_en
            else ["ردیف", "تاریخ", "شرح کالا / ارتقا", "جزئیات جدید", "تعداد", "مبلغ (تومان)"]
        )
        rows = []
        tot = 0
        for idx, rec in enumerate(records, 1):
            qty = int(rec.get("target_qty") or 1)
            unit_add = int(rec.get("added_cost_unit") or 0)
            line_tot = qty * unit_add
            tot += line_tot
            desc = to_ascii_digits(str(rec.get("part_desc") or ("Hardware Upgrade" if is_en else "ارتقای سخت‌افزاری")).strip())
            rows.append([
                fmt_digits_for_lang(idx, _top_lang),
                fmt_digits_for_lang(rec.get("upgrade_date") or "-", _top_lang),
                desc,
                to_ascii_digits(str(rec.get("new_specs") or "-")),
                _fmt_int_lang(qty, _top_lang),
                _fmt_int_lang(line_tot, _top_lang),
            ])
        return PrintDocumentSpec(
            section_key="upgrades",
            title="Hardware Upgrade Receipt" if is_en else "رسید ارتقای کالا",
            shop_name=shop_name,
            print_time=print_time,
            meta_pairs=[("Item Count" if is_en else "تعداد اقلام", fmt_digits_for_lang(len(records), _top_lang)), ("Print Date" if is_en else "تاریخ چاپ", print_time)],
            headers=headers,
            rows=rows,
            right_align_cols={2, 3},
            col_widths_pct=[7, 15, 28, 28, 8, 14],
            summary_pairs=[("Total Upgrade Amount" if is_en else "جمع کل مبلغ ارتقا", f"{_fmt_int_lang(tot, _top_lang)} {unit_lbl}")],
            signatures=("Technician Signature", "Customer Signature") if is_en else ("امضای کارشناس فنی", "امضای مشتری"),
            customer_privacy_strict=True,
        )

    headers = (
        ["Row", "Invoice No.", "Date", "Service Performed", "Status", f"Amount ({unit_lbl})"]
        if is_en
        else ["ردیف", "شماره فاکتور", "تاریخ", "خدمت انجام‌شده", "وضعیت", "مبلغ (تومان)"]
    )
    rows = []
    tot_fee = 0
    tot_paid_row = 0
    inv_sep_extra: Dict[str, int] = {}
    inv_paid_seen: Dict[str, int] = {}
    inv_total_seen: Dict[str, int] = {}
    first = records[0] if records else {}
    cust = str(first.get("customer_name") or "").strip()
    cust_phone = str(first.get("customer_phone") or "").strip()
    tech_name = str(first.get("technician_name") or first.get("seller_name") or "").strip()
    meta = [
        ("Row Count" if is_en else "تعداد ردیف", fmt_digits_for_lang(len(records), _top_lang)),
        ("Customer" if is_en else "نام مشتری", cust if cust and cust != "-" else "-"),
        ("Customer Phone" if is_en else "تلفن مشتری", fmt_digits_for_lang(cust_phone, _top_lang) if cust_phone and cust_phone != "-" else "-"),
        ("Technician / Responsible" if is_en else "مسئول", tech_name if tech_name and tech_name != "-" else "-"),
        ("Print Date" if is_en else "تاریخ چاپ", print_time),
    ]
    for idx, rec in enumerate(records, 1):
        fee = int(rec.get("service_fee") or 0)
        paid = int(rec.get("paid_amount") or 0)
        inv_key = str(rec.get("invoice_number") or f"__sr_{idx}")
        if str(rec.get("hdr_extra_cost_mode") or "separate") != "proportional" and rec.get("hdr_extra_cost_total") is not None:
            inv_sep_extra.setdefault(inv_key, int(rec.get("hdr_extra_cost_total") or 0))
        if rec.get("hdr_paid_amount") is not None:
            inv_paid_seen.setdefault(inv_key, int(rec.get("hdr_paid_amount") or 0))
        if rec.get("hdr_total_amount") is not None:
            inv_total_seen.setdefault(inv_key, int(rec.get("hdr_total_amount") or 0))
        tot_fee += fee
        tot_paid_row += paid
        sname = str(rec.get("service_name") or "-")
        desc = str(rec.get("description") or "").strip()
        service_txt = f"{sname} — {desc}" if desc and desc != "-" else sname
        rows.append([
            fmt_digits_for_lang(idx, _top_lang),
            to_ascii_digits(str(rec.get("invoice_number") or "-")),
            fmt_digits_for_lang(rec.get("service_datetime") or "-", _top_lang),
            service_txt,
            str(rec.get("settlement_status") or "تسویه‌شده"),
            _fmt_int_lang(fee, _top_lang),
        ])
    sep_extra = sum(inv_sep_extra.values())
    tot_payable = max(sum(inv_total_seen.values()), tot_fee + sep_extra) if inv_total_seen else (tot_fee + sep_extra)
    tot_paid = sum(inv_paid_seen.values()) if inv_paid_seen else tot_paid_row
    rem = max(0, tot_payable - tot_paid)
    summary = []
    if sep_extra > 0:
        summary.append(("Services Subtotal" if is_en else "جمع خدمات", f"{_fmt_int_lang(tot_fee, _top_lang)} {unit_lbl}"))
        summary.append(("Invoice Incidental Cost" if is_en else "هزینه جانبی فاکتور", f"{_fmt_int_lang(sep_extra, _top_lang)} {unit_lbl}"))
    summary.append(("Total Service Fee" if is_en else "جمع کل هزینه خدمات", f"{_fmt_int_lang(tot_payable, _top_lang)} {unit_lbl}"))
    srv_sub = str(first.get("settlement_subtype") or "").strip()
    srv_st = str(first.get("settlement_status") or "تسویه‌شده").strip()
    if srv_st == "تسویه‌شده" and tot_paid > 0 and tot_paid != tot_payable:
        adj_srv = tot_paid - tot_payable
        adj_lbl = ("Service Discount" if adj_srv < 0 else "Service Surcharge") if is_en else ("تخفیف خدمت" if adj_srv < 0 else "تشدید خدمت")
        summary.append((adj_lbl, f"{_fmt_int_lang(abs(adj_srv), _top_lang)} {unit_lbl}"))
    if srv_sub == "تسویه چکی":
        chk_due = str(first.get("check_due_date") or "").strip()
        summary.append(("Payment Method" if is_en else "نحوه پرداخت", f"{'Check' if is_en else 'تسویه چکی'} ({'Due' if is_en else 'سررسید'}: {fmt_digits_for_lang(chk_due, _top_lang)})" if chk_due else ("Check Settlement" if is_en else "تسویه چکی")))
    elif srv_sub or srv_st:
        summary.append(("Settlement Method" if is_en else "نحوه تسویه", srv_sub or srv_st))
    summary.append(("Paid Amount" if is_en else "مبلغ پرداخت‌شده", f"{_fmt_int_lang(tot_paid, _top_lang)} {unit_lbl}"))
    if rem > 0 and srv_st != "تسویه‌شده":
        summary.append(("Remaining Balance" if is_en else "مانده حساب", f"{_fmt_int_lang(rem, _top_lang)} {unit_lbl}"))
    return PrintDocumentSpec(
        section_key="service_records",
        title="Service & Repair Invoice" if is_en else "فاکتور خدمات و تعمیرات",
        shop_name=shop_name,
        print_time=print_time,
        meta_pairs=meta,
        headers=headers,
        rows=rows,
        right_align_cols={3},
        col_widths_pct=[7, 13, 16, 36, 13, 15],
        summary_pairs=summary,
        signatures=("Service Center Stamp & Signature", "Customer Signature") if is_en else ("مهر و امضای مرکز خدمات", "امضای مشتری"),
        customer_privacy_strict=True,
    )


def _localize_section_spec(spec: PrintDocumentSpec, language: str) -> PrintDocumentSpec:
    """Translate section table spec headers/title/meta/summary/digits when UI language is English."""
    if not str(language or "fa").lower().startswith("en"):
        return spec
    try:
        from utils.i18n import tr
    except Exception:
        def tr(text, lang=None):
            return text

    def _en_txt(val: Any) -> str:
        s = to_ascii_digits(str(val or ""))
        return s.replace("تومان", "Toman").replace("عدد", "pcs")

    spec.title = tr(spec.title, lang="en")
    spec.headers = [tr(h, lang="en") for h in spec.headers]
    spec.meta_pairs = [(tr(k, lang="en"), _en_txt(tr(v, lang="en"))) for k, v in spec.meta_pairs]
    spec.summary_pairs = [(tr(k, lang="en"), _en_txt(tr(v, lang="en"))) for k, v in spec.summary_pairs]
    spec.rows = [[_en_txt(c) for c in row] for row in spec.rows]
    spec.signatures = tuple(tr(s, lang="en") for s in spec.signatures) if spec.signatures else None
    return spec


def build_section_table_spec(
    section_key: str,
    raw_headers: Sequence[str],
    raw_rows: Sequence[Sequence[str]],
    *,
    report_title: str = "",
    summary_text: str = "",
    shop_info: Optional[Dict[str, Any]] = None,
    chart_png_bytes: Optional[bytes] = None,
) -> PrintDocumentSpec:
    """Build tailored specs for the remaining sections:
    dashboard_low, dashboard_employees, products, suppliers, service_catalog,
    employees, customers, reports, and charts."""
    shop = shop_info or {}
    try:
        from utils.i18n import get_active_language, tr
        _top_lang = get_active_language()
    except Exception:
        _top_lang = "fa"
        def tr(text, lang=None):
            return text
    is_en = _top_lang == "en"
    shop_name = str(shop.get("shop_name") or ("Daqiq Store" if is_en else "فروشگاه دقیق")).strip()
    print_time = fmt_digits_for_lang(str(shop.get("print_time") or "-").strip(), _top_lang)
    col_map = {str(h).strip(): i for i, h in enumerate(raw_headers)}

    def _get(row: Sequence[str], *candidates: str, default: str = "-") -> str:
        for c in candidates:
            for key in (c, tr(c, lang="en")):
                if key in col_map and col_map[key] < len(row):
                    val = str(row[col_map[key]] or "").strip()
                    if val:
                        return val
        return default

    def _to_int(val: str) -> int:
        clean = to_ascii_digits(val).replace(",", "").replace("+", "").strip()
        try:
            return int(clean)
        except ValueError:
            return 0

    if section_key == "dashboard_low":
        headers = ["ردیف", "نام کالا", "دسته‌بندی / محموله", "موجودی فعلی", "حداقل موجودی", "کسری"]
        rows = []
        for idx, r in enumerate(raw_rows, 1):
            cur = _to_int(_get(r, "موجودی فعلی", default="0"))
            mn = _to_int(_get(r, "حداقل موجودی", default="0"))
            deficit = max(0, mn - cur)
            rows.append([
                to_persian_digits(idx),
                _get(r, "مشخصات کالا"),
                _get(r, "کد کالا", "محموله"),
                _fmt_int_fa(cur),
                _fmt_int_fa(mn),
                _fmt_int_fa(deficit),
            ])
        return _localize_section_spec(PrintDocumentSpec(
            section_key=section_key,
            title="گزارش هشدار موجودی",
            shop_name=shop_name,
            print_time=print_time,
            meta_pairs=[("تعداد کالاهای نیازمند تأمین", to_persian_digits(len(rows))), ("تاریخ چاپ", print_time)],
            headers=headers,
            rows=rows,
            right_align_cols={1, 2},
            col_widths_pct=[7, 35, 22, 12, 12, 12],
        ), _top_lang)

    if section_key == "dashboard_employees":
        headers = ["ردیف", "نام فروشنده", "تعداد فروش", "مبلغ کل فروش (تومان)", "تخفیف", "سود (تومان)"]
        rows = []
        tot_cnt = 0
        tot_sales = 0
        for idx, r in enumerate(raw_rows, 1):
            cnt = _to_int(_get(r, "تعداد فروش", default="0"))
            sal = _to_int(_get(r, "مبلغ کل فروش (تومان)", default="0"))
            tot_cnt += cnt
            tot_sales += sal
            rows.append([
                to_persian_digits(idx),
                _get(r, "نام فروشنده"),
                _fmt_int_fa(cnt),
                _fmt_int_fa(sal),
                to_persian_digits(_get(r, "تخفیف داده شده", default="۰")),
                to_persian_digits(_get(r, "سود حاصل از فروش", default="۰")),
            ])
        return _localize_section_spec(PrintDocumentSpec(
            section_key=section_key,
            title="گزارش عملکرد فروشندگان",
            shop_name=shop_name,
            print_time=print_time,
            meta_pairs=[("تعداد فروشندگان", to_persian_digits(len(rows))), ("تاریخ چاپ", print_time)],
            headers=headers,
            rows=rows,
            right_align_cols={1},
            col_widths_pct=[7, 29, 13, 21, 14, 16],
            summary_pairs=[
                ("مجموع تعداد فروش", f"{_fmt_int_fa(tot_cnt)} عدد"),
                ("جمع کل فروش", f"{_fmt_int_fa(tot_sales)} تومان"),
            ],
        ), _top_lang)

    if section_key == "products":
        headers = ["ردیف", "کد کالا", "عنوان کالا", "دسته‌بندی / زیرمجموعه", "موجودی کل", "تعداد فروش", "وضعیت"]
        rows = []
        for idx, r in enumerate(raw_rows, 1):
            brand_model = " ".join(x for x in (_get(r, "برند", default=""), _get(r, "مدل", default="")) if x).strip() or "-"
            cat_sub = " / ".join(x for x in (_get(r, "دسته‌بندی", default=""), _get(r, "زیرمجموعه", default="")) if x).strip(" /") or "-"
            rows.append([
                to_persian_digits(idx),
                _get(r, "کد کالا"),
                brand_model,
                cat_sub,
                to_persian_digits(_get(r, "موجودی کل", default="۰")),
                to_persian_digits(_get(r, "تعداد فروش", default="۰")),
                _get(r, "وضعیت موجودی"),
            ])
        return _localize_section_spec(PrintDocumentSpec(
            section_key=section_key,
            title="فهرست و موجودی کالاها",
            shop_name=shop_name,
            print_time=print_time,
            meta_pairs=[("تعداد کالاها", to_persian_digits(len(rows))), ("تاریخ چاپ", print_time)],
            headers=headers,
            rows=rows,
            right_align_cols={2, 3},
            col_widths_pct=[7, 11, 25, 25, 10, 10, 12],
        ), _top_lang)

    if section_key == "suppliers":
        headers = ["ردیف", "نام تأمین‌کننده", "تلفن تماس", "تعداد محموله", "جمع خرید (تومان)", "پرداخت‌شده", "مانده بدهی"]
        rows = []
        tot_debt = 0
        for idx, r in enumerate(raw_rows, 1):
            debt = _to_int(_get(r, "مانده بدهی به تأمین‌کننده (تومان)", default="0"))
            tot_debt += debt
            rows.append([
                to_persian_digits(idx),
                _get(r, "نام تأمین‌کننده"),
                to_persian_digits(_get(r, "تلفن تماس")),
                to_persian_digits(_get(r, "تعداد فاکتورهای خرید", "تعداد محموله‌های خرید", default="۰")),
                to_persian_digits(_get(r, "مجموع مبلغ خرید (تومان)", default="۰")),
                to_persian_digits(_get(r, "مجموع پرداخت‌شده (تومان)", default="۰")),
                _fmt_int_fa(debt),
            ])
        return _localize_section_spec(PrintDocumentSpec(
            section_key=section_key,
            title="صورتحساب تأمین‌کنندگان",
            shop_name=shop_name,
            print_time=print_time,
            meta_pairs=[("تعداد تأمین‌کنندگان", to_persian_digits(len(rows))), ("تاریخ چاپ", print_time)],
            headers=headers,
            rows=rows,
            right_align_cols={1},
            col_widths_pct=[7, 25, 14, 11, 15, 14, 14],
            summary_pairs=[("جمع کل مانده بدهی", f"{_fmt_int_fa(tot_debt)} تومان")],
        ), _top_lang)

    if section_key == "customers":
        headers = ["ردیف", "نام مشتری", "تلفن", "تعداد خرید", "جمع خرید (تومان)", "پرداخت‌شده", "مانده بدهی", "اقساط معوق"]
        rows = []
        tot_debt = 0
        for idx, r in enumerate(raw_rows, 1):
            debt = _to_int(_get(r, "مانده بدهی (تومان)", "مانده بدهی", default="0"))
            tot_debt += debt
            rows.append([
                to_persian_digits(idx),
                _get(r, "نام مشتری"),
                to_persian_digits(_get(r, "شماره تماس", "تلفن تماس")),
                to_persian_digits(_get(r, "تعداد خرید", default="۰")),
                to_persian_digits(_get(r, "جمع کل خرید (تومان)", "جمع کل خرید", default="۰")),
                to_persian_digits(_get(r, "مجموع پرداختی (تومان)", "مجموع پرداختی", default="۰")),
                _fmt_int_fa(debt),
                to_persian_digits(_get(r, "اقساط معوق", "اقساط سررسید گذشته", default="۰")),
            ])
        return _localize_section_spec(PrintDocumentSpec(
            section_key="customers",
            title="صورتحساب مشتریان و وضعیت اقساط",
            shop_name=shop_name,
            print_time=print_time,
            meta_pairs=[("تعداد مشتریان", to_persian_digits(len(rows))), ("تاریخ چاپ", print_time)],
            headers=headers,
            rows=rows,
            right_align_cols={1},
            col_widths_pct=[6, 22, 13, 9, 15, 14, 12, 9],
            summary_pairs=[("جمع مطالبات مشتریان", f"{_fmt_int_fa(tot_debt)} تومان")],
        ), _top_lang)

    if section_key == "employees":
        headers = ["ردیف", "نام کاربر", "نقش / سمت", "تلفن", "سطح دسترسی", "وضعیت", "تاریخ ثبت"]
        rows = []
        for idx, r in enumerate(raw_rows, 1):
            rows.append([
                to_persian_digits(idx),
                _get(r, "نام کاربر", "نام و نام خانوادگی"),
                _get(r, "نقش", "نقش / سمت", "سمت"),
                to_persian_digits(_get(r, "تلفن تماس")),
                _get(r, "سطح دسترسی"),
                _get(r, "وضعیت فعالیت"),
                to_persian_digits(_get(r, "تاریخ ایجاد")),
            ])
        return _localize_section_spec(PrintDocumentSpec(
            section_key=section_key,
            title="فهرست کاربران و سطوح دسترسی",
            shop_name=shop_name,
            print_time=print_time,
            meta_pairs=[("تعداد کاربران", to_persian_digits(len(rows))), ("تاریخ چاپ", print_time)],
            headers=headers,
            rows=rows,
            right_align_cols={1, 2, 4},
            col_widths_pct=[7, 22, 16, 14, 16, 11, 14],
        ), _top_lang)

    if section_key == "service_catalog":
        headers = ["ردیف", "کد خدمت", "نوع خدمت", "عنوان خدمت", "هزینه خدمت (تومان)", "هزینه جانبی پیش‌فرض"]
        rows = []
        for idx, r in enumerate(raw_rows, 1):
            rows.append([
                to_persian_digits(idx),
                _get(r, "کد خدمت"),
                _get(r, "نوع خدمت"),
                _get(r, "عنوان خدمت"),
                to_persian_digits(_get(r, "هزینه خدمت (تومان)", default="۰")),
                to_persian_digits(_get(r, "هزینه جانبی پیش‌فرض", default="۰")),
            ])
        return _localize_section_spec(PrintDocumentSpec(
            section_key=section_key,
            title="تعرفه خدمات فنی",
            shop_name=shop_name,
            print_time=print_time,
            meta_pairs=[("تعداد خدمات", to_persian_digits(len(rows))), ("تاریخ چاپ", print_time)],
            headers=headers,
            rows=rows,
            right_align_cols={2, 3},
            col_widths_pct=[7, 12, 18, 33, 15, 15],
        ), _top_lang)

    if section_key == "employee_performance":
        headers = [
            "ردیف", "نام کاربر", "تعداد فروش", "فروش کل (تومان)", "سود فروش",
            "تعداد خدمات", "سود خدمات", "ارتقا", "وصول اقساط", "مجموع سودآوری",
        ]
        rows = []
        tot_rev = 0
        tot_prof = 0
        for idx, r in enumerate(raw_rows, 1):
            rev = _to_int(_get(r, "جمع فروش (تومان)", default="0"))
            prf = _to_int(_get(r, "مجموع سودآوری (تومان)", default="0"))
            tot_rev += rev
            tot_prof += prf
            rows.append([
                to_persian_digits(idx),
                _get(r, "نام کاربر"),
                to_persian_digits(_get(r, "تعداد فاکتور فروش", default="۰")),
                _fmt_int_fa(rev),
                to_persian_digits(_get(r, "سود فروش (تومان)", default="۰")),
                to_persian_digits(_get(r, "تعداد خدمات", default="۰")),
                to_persian_digits(_get(r, "سود خدمات (تومان)", default="۰")),
                to_persian_digits(_get(r, "تعداد ارتقا", default="۰")),
                to_persian_digits(_get(r, "اقساط وصول‌شده (تومان)", default="۰")),
                _fmt_int_fa(prf),
            ])
        return _localize_section_spec(PrintDocumentSpec(
            section_key="employee_performance",
            title=report_title or "گزارش بازه‌ای عملکرد کاربران",
            shop_name=shop_name,
            print_time=print_time,
            meta_pairs=[("تعداد کاربران", to_persian_digits(len(rows))), ("تاریخ چاپ", print_time)],
            headers=headers,
            rows=rows,
            right_align_cols={1},
            col_widths_pct=[5, 16, 7, 13, 12, 7, 11, 6, 11, 12],
            summary_pairs=[
                ("مجموع فروش بازه", f"{_fmt_int_fa(tot_rev)} تومان"),
                ("مجموع سودآوری", f"{_fmt_int_fa(tot_prof)} تومان"),
            ],
        ), _top_lang)

    title_fallback = {
        "reports": report_title or "گزارش جامع عملکرد",
        "charts": report_title or "گزارش نموداری و تحلیلی",
    }
    doc_title = str(report_title or title_fallback.get(section_key, "گزارش چاپی")).strip()
    _spec_cols = {
        idx
        for idx, h in enumerate(raw_headers)
        if any(
            tok in str(h)
            for tok in (
                "کد", "سریال", "بارکد", "مشخصات", "مدل",
                "نام کالا", "شرح کالا", "کالا", "برند",
                "Code", "Serial", "Specs", "Model", "Product", "Brand", "SKU", "IMEI", "Part",
            )
        )
    }
    try:
        from utils.i18n import get_active_language
        _lang = get_active_language()
    except Exception:
        _lang = "fa"
    is_en = _lang == "en"
    headers = (["Row"] if is_en else ["ردیف"]) + [str(h) for h in raw_headers]
    rows = [
        [fmt_digits_for_lang(idx, _lang)]
        + [
            (to_ascii_digits(c) if c_idx in _spec_cols else fmt_digits_for_lang(c, _lang))
            for c_idx, c in enumerate(r)
        ]
        for idx, r in enumerate(raw_rows, 1)
    ]
    summary_pairs = [
        ("Report Summary" if is_en else "خلاصه گزارش", fmt_digits_for_lang(summary_text, _lang))
    ] if summary_text else []
    return PrintDocumentSpec(
        section_key=section_key,
        title=doc_title,
        shop_name=shop_name,
        print_time=print_time,
        meta_pairs=[
            ("Printable Rows" if is_en else "تعداد ردیف چاپی", fmt_digits_for_lang(len(rows), _lang)),
            ("Print Date" if is_en else "تاریخ چاپ", print_time),
        ],
        headers=headers,
        rows=rows,
        right_align_cols={1, 2},
        summary_pairs=summary_pairs,
        chart_png_bytes=chart_png_bytes,
        language=_lang,
    )


# ---------------------------------------------------------------------------
# HTML Renderer (B&W Bold 'B Nazanin' + 'B Titr', Repeating thead, cantSplit)
# ---------------------------------------------------------------------------

def render_spec_to_html(spec: PrintDocumentSpec, *, is_a5: bool = True) -> str:
    """Render any PrintDocumentSpec to crisp monochrome RTL/LTR HTML optimized for A5/A4 laser printers."""
    is_rtl = str(getattr(spec, "language", "fa") or "fa").strip().lower() != "en"
    html_lang = "fa" if is_rtl else "en"
    html_dir = "rtl" if is_rtl else "ltr"
    body_pt = "9pt" if is_a5 else "10pt"
    title_pt = "11.5pt" if is_a5 else "13pt"
    meta_pt = "8pt" if is_a5 else "8.8pt"
    cell_pad = "3.5px 5px" if is_a5 else "5px 7px"
    font_stack = (
        "'B Nazanin', 'BNazanin', 'Nazanin', 'Vazirmatn', 'Tahoma', sans-serif"
        if is_rtl
        else "'Segoe UI', 'Arial', 'Tahoma', sans-serif"
    )
    head_font_stack = (
        "'B Titr', 'BTitr', 'Titr', 'B Nazanin', 'Tahoma', sans-serif"
        if is_rtl
        else "'Segoe UI', 'Arial', 'Tahoma', sans-serif"
    )
    sum_margin = "margin-right: auto; margin-left: 0;" if is_rtl else "margin-left: auto; margin-right: 0;"

    css = f"""
    <style>
      body {{
        direction: {html_dir};
        font-family: {font_stack};
        font-size: {body_pt};
        font-weight: 400;
        color: #000000;
        background-color: #ffffff;
        margin: 0;
        padding: 0;
      }}
      .header-box {{
        width: 100%;
        border: 1.5px solid #000000;
        border-collapse: collapse;
        margin-bottom: 6px;
        page-break-inside: avoid;
      }}
      .header-box td {{
        border: none;
        padding: 5px 8px;
        vertical-align: middle;
        text-align: center;
      }}
      .shop-name {{
        font-family: {head_font_stack};
        font-size: {title_pt};
        font-weight: 700;
        color: #000000;
        text-align: center;
      }}
      .doc-title {{
        font-family: {head_font_stack};
        font-size: {title_pt};
        font-weight: 700;
        text-align: center;
        border: 1.5px solid #000000;
        background-color: #efefef;
        padding: 4px 10px;
      }}
      .meta-grid {{
        width: 100%;
        border-collapse: collapse;
        margin-bottom: 6px;
        font-size: {meta_pt};
        page-break-inside: avoid;
      }}
      .meta-grid td {{
        border: 1px solid #222222;
        padding: 3.5px 6px;
        background-color: #fafafa;
        text-align: center;
        vertical-align: middle;
      }}
      table.items {{
        width: 100%;
        border-collapse: collapse;
        margin-top: 4px;
        margin-bottom: 6px;
        table-layout: fixed;
      }}
      table.items thead {{ display: table-header-group; }}
      table.items tr {{ page-break-inside: avoid; break-inside: avoid; }}
      table.items th {{
        font-family: {head_font_stack};
        background-color: #efefef;
        color: #000000;
        font-weight: 700;
        border: 1px solid #000000;
        padding: {cell_pad};
        text-align: center;
        vertical-align: middle;
      }}
      table.items td {{
        border: 1px solid #111111;
        padding: {cell_pad};
        color: #000000;
        font-weight: 400;
        text-align: center;
        vertical-align: middle;
        word-wrap: break-word;
        word-break: break-word;
        overflow-wrap: anywhere;
      }}
      table.items tr:nth-child(even) td {{
        background-color: #fafafa;
      }}
      td.right, th.right {{ text-align: center; }}
      .totals-wrap {{
        page-break-inside: avoid;
        break-inside: avoid;
        margin-top: 6px;
      }}
      .summary-table {{
        width: 62%;
        {sum_margin}
        border-collapse: collapse;
      }}
      .summary-table td {{
        border: 1px solid #000000;
        padding: 4px 8px;
        font-weight: 700;
        text-align: center;
        vertical-align: middle;
      }}
      .summary-table td.lbl {{
        background-color: #efefef;
        text-align: center;
      }}
      .summary-table td.val {{
        text-align: center;
      }}
      .footer-sign {{
        width: 100%;
        border-collapse: collapse;
        margin-top: 14px;
        font-size: {meta_pt};
        page-break-inside: avoid;
      }}
      .footer-sign td {{
        width: 50%;
        padding: 8px 6px 2px 6px;
        text-align: center;
        border-top: 1px dashed #333333;
      }}
      .muted-note {{
        font-size: {meta_pt};
        margin-top: 5px;
        border: 1px solid #444444;
        padding: 4px 7px;
        background-color: #fafafa;
      }}
      .chart-box {{
        text-align: center;
        margin: 6px 0;
        border: 1px solid #000000;
        padding: 4px;
        page-break-inside: avoid;
      }}
    </style>
    """

    # Qt6 QTextDocumentLayout always renders HTML table col 0 on the left; reverse row cells visually for authentic RTL.
    phone_lbl = "تلفن" if is_rtl else "Phone"
    phone_html = f"<div>{phone_lbl}: {_esc_html_dates(spec.shop_phone)}</div>" if spec.shop_phone else ""
    _meta_seq = reversed(spec.meta_pairs) if is_rtl else spec.meta_pairs
    meta_tds = "".join(
        f"<td align='center' valign='middle' style='text-align:center;vertical-align:middle;'><b>{_esc(k)}:</b> {_esc_html_dates(v)}</td>"
        for k, v in _meta_seq
    )
    meta_html = f"<table width='100%' border='1' cellspacing='0' cellpadding='4' class='meta-grid'><tr>{meta_tds}</tr></table>" if meta_tds else ""

    chart_html = ""
    if spec.chart_png_bytes:
        import base64
        b64 = base64.b64encode(spec.chart_png_bytes).decode("ascii")
        max_w = "340" if is_a5 else "520"
        chart_html = f"<div class='chart-box'><img src='data:image/png;base64,{b64}' width='{max_w}' style='max-width:100%;height:auto;'/></div>"

    ths: List[str] = []
    hdr_count = len(spec.headers)
    col_iter = reversed(list(enumerate(spec.headers))) if is_rtl else list(enumerate(spec.headers))
    for idx, h in col_iter:
        w_pct = f"{spec.col_widths_pct[idx]}%" if (spec.col_widths_pct and idx < len(spec.col_widths_pct)) else ""
        w_attr = f" width='{w_pct}'" if w_pct else ""
        w_style = f" style='width:{w_pct};text-align:center;vertical-align:middle;'" if w_pct else " style='text-align:center;vertical-align:middle;'"
        ths.append(f"<th dir='{html_dir}' align='center' valign='middle'{w_attr}{w_style}>{_esc_html_dates(h)}</th>")

    trs: List[str] = []
    for r_idx, row in enumerate(spec.rows):
        row_bg = " background-color:#f3f4f6;" if (r_idx % 2 == 1) else " background-color:#ffffff;"
        padded_row = list(row[:hdr_count]) if hdr_count else list(row)
        if hdr_count and len(padded_row) < hdr_count:
            padded_row.extend([""] * (hdr_count - len(padded_row)))
        tds = []
        row_iter = reversed(list(enumerate(padded_row))) if is_rtl else list(enumerate(padded_row))
        for idx, cell in row_iter:
            w_pct = f"{spec.col_widths_pct[idx]}%" if (spec.col_widths_pct and idx < len(spec.col_widths_pct)) else ""
            w_attr = f" width='{w_pct}'" if w_pct else ""
            tds.append(f"<td dir='{html_dir}' align='center' valign='middle'{w_attr} style='text-align:center;vertical-align:middle;{row_bg}'>{_esc_html_dates(cell)}</td>")
        trs.append(f"<tr>{''.join(tds)}</tr>")

    table_html = (
        f"<table width='100%' border='1' cellspacing='0' cellpadding='4' class='items'><thead><tr>{''.join(ths)}</tr></thead><tbody>{''.join(trs)}</tbody></table>"
        if spec.headers
        else ""
    )

    if is_rtl:
        summary_rows = "".join(
            f"<tr><td width='52%' align='center' valign='middle' class='val' style='text-align:center;vertical-align:middle;'>{_esc_html_dates(v)}</td><td width='48%' align='center' valign='middle' class='lbl' style='text-align:center;vertical-align:middle;'>{_esc(k)}</td></tr>"
            for k, v in spec.summary_pairs
        )
    else:
        summary_rows = "".join(
            f"<tr><td width='48%' align='center' valign='middle' class='lbl' style='text-align:center;vertical-align:middle;'>{_esc(k)}</td><td width='52%' align='center' valign='middle' class='val' style='text-align:center;vertical-align:middle;'>{_esc_html_dates(v)}</td></tr>"
            for k, v in spec.summary_pairs
        )
    summary_align = "left" if is_rtl else "right"
    summary_html = f"<table width='62%' align='{summary_align}' border='1' cellspacing='0' cellpadding='4' class='summary-table'>{summary_rows}</table>" if summary_rows else ""
    notes_lbl = "توضیحات:" if is_rtl else "Notes:"
    print_date_lbl = "تاریخ چاپ:" if is_rtl else "Print Date:"
    notes_html = f"<div class='muted-note'><b>{notes_lbl}</b> {_esc_html_dates(spec.notes)}</div>" if spec.notes else ""
    _s_left, _s_right = (spec.signatures[1], spec.signatures[0]) if (spec.signatures and is_rtl) else ((spec.signatures[0], spec.signatures[1]) if spec.signatures else ("", ""))
    sign_html = (
        f"<table width='100%' cellspacing='0' cellpadding='6' class='footer-sign'><tr><td width='50%' align='center' valign='middle' style='text-align:center;vertical-align:middle;'>{_esc(_s_left)}</td><td width='50%' align='center' valign='middle' style='text-align:center;vertical-align:middle;'>{_esc(_s_right)}</td></tr></table>"
        if spec.signatures
        else ""
    )

    _hdr_date_td = f"<td width=\"28%\" align=\"center\" valign=\"middle\" style=\"text-align:center;vertical-align:middle;\"><div><b>{print_date_lbl}</b> {_esc_html_dates(spec.print_time or '-')}</div></td>"
    _hdr_title_td = f"<td width=\"44%\" align=\"center\" valign=\"middle\" style=\"text-align:center;vertical-align:middle;\"><div class=\"doc-title\">{_esc_html_dates(spec.title)}</div></td>"
    _hdr_shop_td = f"<td width=\"28%\" align=\"center\" valign=\"middle\" style=\"text-align:center;vertical-align:middle;\"><div class=\"shop-name\">{_esc_html_dates(spec.shop_name)}</div>{phone_html}</td>"
    _hdr_cells = f"{_hdr_date_td}{_hdr_title_td}{_hdr_shop_td}" if is_rtl else f"{_hdr_shop_td}{_hdr_title_td}{_hdr_date_td}"

    body = f"""
    <table width="100%" cellspacing="0" cellpadding="5" class="header-box">
      <tr>
        {_hdr_cells}
      </tr>
    </table>
    {meta_html}
    {chart_html}
    {table_html}
    <div class="totals-wrap">
      {summary_html}
      {notes_html}
      {sign_html}
    </div>
    """

    full_html = (
        "<!DOCTYPE html>"
        f"<html lang='{html_lang}' dir='{html_dir}'>"
        f"<head><meta charset='utf-8'><title>{_esc(spec.title)}</title>{css}</head>"
        f"<body>{body}</body></html>"
    )
    if spec.customer_privacy_strict:
        assert_no_internal_cost_leakage(full_html)
    return full_html


# Backward-compatible HTML entrypoints used cleanly by legacy callers & tests
def build_sales_invoice_html(
    records: Sequence[Dict[str, Any]],
    shop_info: Optional[Dict[str, Any]] = None,
    *,
    is_a5: bool = True,
) -> str:
    return render_spec_to_html(build_sales_invoice_spec(records, shop_info), is_a5=is_a5)


def build_proforma_invoice_html(
    records: Sequence[Dict[str, Any]],
    shop_info: Optional[Dict[str, Any]] = None,
    *,
    is_a5: bool = True,
) -> str:
    return render_spec_to_html(build_proforma_invoice_spec(records, shop_info), is_a5=is_a5)


def build_purchase_voucher_html(
    records: Sequence[Dict[str, Any]],
    shop_info: Optional[Dict[str, Any]] = None,
    *,
    is_a5: bool = True,
) -> str:
    return render_spec_to_html(build_purchase_voucher_spec(records, shop_info), is_a5=is_a5)


def build_service_or_upgrade_html(
    kind: str,
    records: Sequence[Dict[str, Any]],
    shop_info: Optional[Dict[str, Any]] = None,
    *,
    is_a5: bool = True,
) -> str:
    return render_spec_to_html(build_service_or_upgrade_spec(kind, records, shop_info), is_a5=is_a5)


def build_structured_table_report_html(
    report_title: str,
    headers: Sequence[str],
    rows: Sequence[Sequence[str]],
    *,
    summary_text: str = "",
    shop_info: Optional[Dict[str, Any]] = None,
    is_a5: bool = True,
) -> str:
    title = str(report_title or "گزارش چاپی").strip()
    if not title.startswith("گزارش"):
        title = f"گزارش چاپی {title}"
    return render_spec_to_html(
        build_section_table_spec(
            "reports",
            headers,
            rows,
            report_title=title,
            summary_text=summary_text,
            shop_info=shop_info,
        ),
        is_a5=is_a5,
    )


# ---------------------------------------------------------------------------
# Multi-Page Printer / PDF Engine with Running Persian Page Numbers
# ---------------------------------------------------------------------------

def configure_printer(
    printer: QPrinter,
    paper_size: str = "A5",
    orientation: str = "portrait",
) -> None:
    """Configure QPrinter paper size (A5 default / A4), orientation, >= 9mm margins & B&W GrayScale."""
    size_id = PAPER_SIZE_MAP.get(str(paper_size or "A5").strip().upper(), QPageSize.PageSizeId.A5)
    orient = (
        QPageLayout.Orientation.Landscape
        if str(orientation or "").strip().lower() == "landscape"
        else QPageLayout.Orientation.Portrait
    )
    printer.setPageSize(QPageSize(size_id))
    printer.setPageOrientation(orient)
    printer.setPageMargins(QMarginsF(9, 9, 9, 13), QPageLayout.Unit.Millimeter)
    printer.setColorMode(QPrinter.ColorMode.GrayScale)


def render_html_to_printer(html_content: str, printer: QPrinter) -> None:
    """Render HTML cleanly at native printer DPI across dynamic pages with running bilingual page footers."""
    doc = QTextDocument()
    _hdr_probe = html_content.split("<body", 1)[0]
    is_ltr = (
        "lang='en'" in _hdr_probe
        or 'lang="en"' in _hdr_probe
        or "dir='ltr'" in _hdr_probe
        or 'dir="ltr"' in _hdr_probe
    )
    font_family = "Segoe UI" if is_ltr else "B Nazanin"
    text_dir = Qt.LeftToRight if is_ltr else Qt.RightToLeft
    is_offscreen = str(os.environ.get("QT_QPA_PLATFORM") or "").strip().lower() == "offscreen"
    paint_rect = printer.pageLayout().paintRectPixels(printer.resolution())
    use_device_dpi = (not is_offscreen) and paint_rect.width() > 50 and paint_rect.height() > 50

    if use_device_dpi:
        doc.documentLayout().setPaintDevice(printer)
        dpi = max(72.0, float(printer.resolution() or 300))
        footer_h = round(18.0 * (dpi / 72.0))
        body_w = float(paint_rect.width())
        body_h = max(120.0, float(paint_rect.height()) - footer_h)
        doc.setDefaultFont(QFont(font_family, 10))
        _opt = QTextOption()
        _opt.setTextDirection(text_dir)
        doc.setDefaultTextOption(_opt)
        doc.setPageSize(QSizeF(body_w, body_h))
        doc.setHtml(html_content)
        total_pages = max(1, int(doc.pageCount()))
        painter = QPainter()
        if not painter.begin(printer):
            doc.print_(printer)
            return
        try:
            footer_font = QFont(font_family, 8)
            for page_idx in range(total_pages):
                if page_idx > 0:
                    printer.newPage()
                painter.save()
                y_offset = page_idx * body_h
                painter.translate(0.0, -y_offset)
                doc.drawContents(painter, QRectF(0.0, y_offset, body_w, body_h))
                painter.restore()
                painter.save()
                painter.setFont(footer_font)
                painter.setPen(QColor("#000000"))
                footer_rect = QRectF(0.0, body_h + round(2.0 * (dpi / 72.0)), body_w, footer_h)
                footer_text = (
                    f"Page {page_idx + 1} of {total_pages}"
                    if is_ltr
                    else f"صفحه {to_persian_digits(page_idx + 1)} از {to_persian_digits(total_pages)}"
                )
                painter.drawText(footer_rect, Qt.AlignCenter, footer_text)
                painter.restore()
        finally:
            painter.end()
        return

    doc.setDefaultFont(QFont(font_family, 10))
    _opt = QTextOption()
    _opt.setTextDirection(text_dir)
    doc.setDefaultTextOption(_opt)
    page_rect = printer.pageRect(QPrinter.Unit.Point)
    body_w = max(120.0, float(page_rect.width()))
    body_h = max(120.0, float(page_rect.height()) - 18.0)
    doc.setPageSize(QSizeF(body_w, body_h))
    doc.setHtml(html_content)

    total_pages = max(1, int(doc.pageCount()))
    painter = QPainter()
    if not painter.begin(printer):
        doc.print_(printer)
        return
    try:
        scale_x = paint_rect.width() / body_w if body_w > 0 else 1.0
        footer_h_pts = 16.0
        footer_font = QFont(font_family, 8)

        for page_idx in range(total_pages):
            if page_idx > 0:
                printer.newPage()
            painter.save()
            painter.scale(scale_x, scale_x)
            y_offset = page_idx * body_h
            painter.translate(0.0, -y_offset)
            clip = QRectF(0.0, y_offset, body_w, body_h)
            doc.drawContents(painter, clip)
            painter.restore()

            painter.save()
            painter.scale(scale_x, scale_x)
            painter.setFont(footer_font)
            painter.setPen(QColor("#000000"))
            footer_rect = QRectF(0.0, body_h + 2.0, body_w, footer_h_pts)
            footer_text = (
                f"Page {page_idx + 1} of {total_pages}"
                if is_ltr
                else f"صفحه {to_persian_digits(page_idx + 1)} از {to_persian_digits(total_pages)}"
            )
            painter.drawText(footer_rect, Qt.AlignCenter, footer_text)
            painter.restore()
    finally:
        painter.end()


def render_html_to_pdf(
    html_content: str,
    pdf_path: str,
    *,
    paper_size: str = "A5",
    orientation: str = "portrait",
) -> str:
    """Render invoice/report HTML directly to a B&W A5 or A4 PDF via QtPrintSupport."""
    out_path = os.path.abspath(pdf_path)
    out_dir = os.path.dirname(out_path)
    if out_dir:
        os.makedirs(out_dir, exist_ok=True)
    printer = QPrinter(QPrinter.PrinterMode.HighResolution)
    printer.setOutputFormat(QPrinter.OutputFormat.PdfFormat)
    printer.setOutputFileName(out_path)
    configure_printer(printer, paper_size=paper_size, orientation=orientation)
    render_html_to_printer(html_content, printer)
    return out_path


# ---------------------------------------------------------------------------
# Native Editable Word (.docx) Export with Authentic RTL & Complex-Script XML
# ---------------------------------------------------------------------------

def _set_paragraph_rtl(paragraph, rtl: bool = True) -> None:
    if not rtl:
        return
    pPr = paragraph._p.get_or_add_pPr()
    bidi = OxmlElement("w:bidi")
    bidi.set(qn("w:val"), "1")
    pPr.append(bidi)


def _format_persian_run(
    run,
    *,
    font_name: str = "B Nazanin",
    size_pt: float = 9.0,
    bold: bool = True,
) -> None:
    run.bold = bold
    run.font.name = font_name
    run.font.size = Pt(size_pt)
    run.font.color.rgb = RGBColor(0x00, 0x00, 0x00)
    rPr = run._r.get_or_add_rPr()
    rFonts = rPr.find(qn("w:rFonts"))
    if rFonts is None:
        rFonts = OxmlElement("w:rFonts")
        rPr.append(rFonts)
    rFonts.set(qn("w:ascii"), font_name)
    rFonts.set(qn("w:hAnsi"), font_name)
    rFonts.set(qn("w:cs"), font_name)

    rtl = OxmlElement("w:rtl")
    rtl.set(qn("w:val"), "1")
    rPr.append(rtl)
    if bold and rPr.find(qn("w:bCs")) is None:
        bCs = OxmlElement("w:bCs")
        rPr.append(bCs)
    sz_half_pt = str(int(round(size_pt * 2)))
    if rPr.find(qn("w:szCs")) is None:
        szCs = OxmlElement("w:szCs")
        szCs.set(qn("w:val"), sz_half_pt)
        rPr.append(szCs)


def _set_cell_pct_width(cell, pct: float) -> None:
    tcPr = cell._tc.get_or_add_tcPr()
    for old in tcPr.findall(qn("w:tcW")):
        tcPr.remove(old)
    tcW = OxmlElement("w:tcW")
    tcW.set(qn("w:w"), str(int(round(max(1.0, pct) * 50))))
    tcW.set(qn("w:type"), "pct")
    tcPr.append(tcW)


_LTR_WORD_TOKEN_RE = re.compile(r"([A-Za-z0-9][A-Za-z0-9\-_.:/]*)")


def _write_docx_runs_with_date_isolation(
    paragraph,
    text: Any,
    *,
    font_name: str = "B Nazanin",
    size_pt: float = 9.0,
    bold: bool = True,
) -> None:
    """Emit OOXML runs with explicit w:rtl='0' on date/time and Latin tokens (zero U+2066..U+2069 invisible chars)."""
    clean_text = isolate_bidi_dates("" if text is None else str(text))
    parts = _DATE_TIME_TOKEN_RE.split(clean_text)
    for part in parts:
        if not part:
            continue
        is_date_seg = bool(_DATE_TIME_TOKEN_RE.fullmatch(part))
        if is_date_seg:
            run = paragraph.add_run(part)
            _format_persian_run(run, font_name=font_name, size_pt=size_pt, bold=bold)
            rPr = run._r.get_or_add_rPr()
            for old_rtl in rPr.findall(qn("w:rtl")):
                old_rtl.set(qn("w:val"), "0")
        else:
            for sub in _LTR_WORD_TOKEN_RE.split(part):
                if not sub:
                    continue
                is_ltr = bool(_LTR_WORD_TOKEN_RE.fullmatch(sub))
                run = paragraph.add_run(sub)
                _format_persian_run(run, font_name=font_name, size_pt=size_pt, bold=bold)
                if is_ltr:
                    rPr = run._r.get_or_add_rPr()
                    for old_rtl in rPr.findall(qn("w:rtl")):
                        old_rtl.set(qn("w:val"), "0")


def _set_table_rtl_and_borders(table, width_pct: int = 5000, rtl: bool = True) -> None:
    table.alignment = WD_TABLE_ALIGNMENT.CENTER
    table.autofit = False
    tblPr = table._tbl.tblPr
    for old_w in tblPr.findall(qn("w:tblW")):
        tblPr.remove(old_w)
    tblW = OxmlElement("w:tblW")
    tblW.set(qn("w:w"), str(int(width_pct)))
    tblW.set(qn("w:type"), "pct")
    tblPr.append(tblW)
    for old_lay in tblPr.findall(qn("w:tblLayout")):
        tblPr.remove(old_lay)
    tblLayout = OxmlElement("w:tblLayout")
    tblLayout.set(qn("w:type"), "fixed")
    tblPr.append(tblLayout)
    for old_bidi in tblPr.findall(qn("w:bidiVisual")):
        tblPr.remove(old_bidi)
    if rtl:
        bidi_vis = OxmlElement("w:bidiVisual")
        tblPr.append(bidi_vis)
    for old_mar in tblPr.findall(qn("w:tblCellMar")):
        tblPr.remove(old_mar)
    cell_mar = parse_xml(
        f'<w:tblCellMar {nsdecls("w")}>'
        '<w:top w:w="60" w:type="dxa"/>'
        '<w:bottom w:w="60" w:type="dxa"/>'
        '<w:left w:w="100" w:type="dxa"/>'
        '<w:right w:w="100" w:type="dxa"/>'
        "</w:tblCellMar>"
    )
    tblPr.append(cell_mar)
    for old_brd in tblPr.findall(qn("w:tblBorders")):
        tblPr.remove(old_brd)
    borders = parse_xml(
        f'<w:tblBorders {nsdecls("w")}>'
        '<w:top w:val="single" w:sz="6" w:space="0" w:color="000000"/>'
        '<w:bottom w:val="single" w:sz="6" w:space="0" w:color="000000"/>'
        '<w:left w:val="single" w:sz="4" w:space="0" w:color="000000"/>'
        '<w:right w:val="single" w:sz="4" w:space="0" w:color="000000"/>'
        '<w:insideH w:val="single" w:sz="4" w:space="0" w:color="222222"/>'
        '<w:insideV w:val="single" w:sz="4" w:space="0" w:color="222222"/>'
        "</w:tblBorders>"
    )
    tblPr.append(borders)


def _apply_table_col_grid(table, usable_w_mm: float, col_pcts: Sequence[float]) -> None:
    """Write explicit <w:tblGrid><w:gridCol/></w:tblGrid> in twips so Word honors exact column proportions."""
    tbl = table._tbl
    old_grid = tbl.find(qn("w:tblGrid"))
    if old_grid is not None:
        tbl.remove(old_grid)
    grid = OxmlElement("w:tblGrid")
    total_dxa = max(1200, int(round(usable_w_mm * 56.6929)))
    for pct in col_pcts:
        col_el = OxmlElement("w:gridCol")
        col_el.set(qn("w:w"), str(max(240, int(round(total_dxa * (pct / 100.0))))))
        grid.append(col_el)
    tblPr = tbl.tblPr
    tblPr.addnext(grid)


def _shade_cell(cell, hex_fill: str) -> None:
    tcPr = cell._tc.get_or_add_tcPr()
    for old_shd in tcPr.findall(qn("w:shd")):
        tcPr.remove(old_shd)
    shd = parse_xml(f'<w:shd {nsdecls("w")} w:val="clear" w:color="auto" w:fill="{hex_fill}"/>')
    tcPr.append(shd)


def _add_page_number_field(run) -> None:
    fld1 = OxmlElement("w:fldChar")
    fld1.set(qn("w:fldCharType"), "begin")
    instr = OxmlElement("w:instrText")
    instr.set(qn("xml:space"), "preserve")
    instr.text = " PAGE "
    fld2 = OxmlElement("w:fldChar")
    fld2.set(qn("w:fldCharType"), "separate")
    fld3 = OxmlElement("w:fldChar")
    fld3.set(qn("w:fldCharType"), "end")
    run._r.append(fld1)
    run._r.append(instr)
    run._r.append(fld2)
    run._r.append(fld3)


def _add_numpages_field(run) -> None:
    fld1 = OxmlElement("w:fldChar")
    fld1.set(qn("w:fldCharType"), "begin")
    instr = OxmlElement("w:instrText")
    instr.set(qn("xml:space"), "preserve")
    instr.text = " NUMPAGES "
    fld2 = OxmlElement("w:fldChar")
    fld2.set(qn("w:fldCharType"), "separate")
    fld3 = OxmlElement("w:fldChar")
    fld3.set(qn("w:fldCharType"), "end")
    run._r.append(fld1)
    run._r.append(instr)
    run._r.append(fld2)
    run._r.append(fld3)


def export_spec_to_docx(
    spec: PrintDocumentSpec,
    docx_path: str,
    *,
    paper_size: str = "A5",
    orientation: str = "portrait",
) -> str:
    """Export any PrintDocumentSpec to a fully editable Word (.docx) with true RTL & B Nazanin/B Titr XML."""
    if spec.customer_privacy_strict:
        probe_blob = " ".join([
            spec.title,
            *spec.headers,
            *(f"{k} {v}" for k, v in spec.meta_pairs),
            *(c for r in spec.rows for c in r),
            *(f"{k} {v}" for k, v in spec.summary_pairs),
            spec.notes,
        ])
        assert_no_internal_cost_leakage(probe_blob)

    is_a5 = str(paper_size or "A5").strip().upper() == "A5"
    is_land = str(orientation or "").strip().lower() == "landscape"
    body_pt = 9.0 if is_a5 else 10.0
    head_pt = 11.5 if is_a5 else 13.0
    meta_pt = 8.0 if is_a5 else 8.8

    def _add_gap(pt_after: float = 4.0) -> None:
        gp = doc.add_paragraph()
        gp.paragraph_format.space_before = Pt(0)
        gp.paragraph_format.space_after = Pt(pt_after)
        gp.paragraph_format.line_spacing = 1.0
        gr = gp.add_run("")
        gr.font.size = Pt(1)

    doc = Document()
    sec = doc.sections[0]
    w_mm, h_mm = (148, 210) if is_a5 else (210, 297)
    if is_land:
        w_mm, h_mm = h_mm, w_mm
    sec.page_width = Mm(w_mm)
    sec.page_height = Mm(h_mm)
    sec.top_margin = Mm(9)
    sec.bottom_margin = Mm(13)
    sec.right_margin = Mm(9)
    sec.left_margin = Mm(9)

    usable_w_mm = max(80.0, float(w_mm) - 18.0)

    is_rtl = str(getattr(spec, "language", "fa") or "fa").strip().lower() != "en"
    body_font = "B Nazanin" if is_rtl else "Segoe UI"
    head_font = "B Titr" if is_rtl else "Segoe UI"
    phone_lbl = "تلفن" if is_rtl else "Phone"
    print_date_lbl = "تاریخ چاپ" if is_rtl else "Print Date"
    notes_lbl = "توضیحات" if is_rtl else "Notes"

    def _p_dir(p):
        if is_rtl:
            _set_paragraph_rtl(p)

    # Header band matching PDF (.header-box: outer 1.5px border, no inner cell borders; .doc-title: boxed #EFEFEF)
    hdr_tbl = doc.add_table(rows=1, cols=3)
    _set_table_rtl_and_borders(hdr_tbl, rtl=is_rtl)
    hdr_tblPr = hdr_tbl._tbl.tblPr
    for old_brd in hdr_tblPr.findall(qn("w:tblBorders")):
        hdr_tblPr.remove(old_brd)
    hdr_tblPr.append(
        parse_xml(
            f'<w:tblBorders {nsdecls("w")}>'
            '<w:top w:val="single" w:sz="12" w:space="0" w:color="000000"/>'
            '<w:bottom w:val="single" w:sz="12" w:space="0" w:color="000000"/>'
            '<w:left w:val="single" w:sz="12" w:space="0" w:color="000000"/>'
            '<w:right w:val="single" w:sz="12" w:space="0" w:color="000000"/>'
            '<w:insideH w:val="none" w:sz="0" w:space="0" w:color="auto"/>'
            '<w:insideV w:val="none" w:sz="0" w:space="0" w:color="auto"/>'
            "</w:tblBorders>"
        )
    )
    _apply_table_col_grid(hdr_tbl, usable_w_mm, [28.0, 44.0, 28.0])
    c0, c1, c2 = hdr_tbl.rows[0].cells
    _set_cell_pct_width(c0, 28.0)
    _set_cell_pct_width(c1, 44.0)
    _set_cell_pct_width(c2, 28.0)
    c0.width = Mm(usable_w_mm * 0.28)
    c1.width = Mm(usable_w_mm * 0.44)
    c2.width = Mm(usable_w_mm * 0.28)
    c0.vertical_alignment = WD_ALIGN_VERTICAL.CENTER
    c1.vertical_alignment = WD_ALIGN_VERTICAL.CENTER
    c2.vertical_alignment = WD_ALIGN_VERTICAL.CENTER
    p0 = c0.paragraphs[0]
    _p_dir(p0)
    p0.alignment = WD_ALIGN_PARAGRAPH.CENTER
    _write_docx_runs_with_date_isolation(p0, spec.shop_name, font_name=head_font, size_pt=head_pt, bold=True)
    if spec.shop_phone:
        p0_sub = c0.add_paragraph()
        _p_dir(p0_sub)
        p0_sub.alignment = WD_ALIGN_PARAGRAPH.CENTER
        _write_docx_runs_with_date_isolation(p0_sub, f"{phone_lbl}: {spec.shop_phone}", font_name=body_font, size_pt=meta_pt, bold=True)

    _shade_cell(c1, "EFEFEF")
    c1_tcPr = c1._tc.get_or_add_tcPr()
    c1_tcPr.append(
        parse_xml(
            f'<w:tcBorders {nsdecls("w")}>'
            '<w:top w:val="single" w:sz="12" w:space="0" w:color="000000"/>'
            '<w:bottom w:val="single" w:sz="12" w:space="0" w:color="000000"/>'
            '<w:left w:val="single" w:sz="12" w:space="0" w:color="000000"/>'
            '<w:right w:val="single" w:sz="12" w:space="0" w:color="000000"/>'
            "</w:tcBorders>"
        )
    )
    p1 = c1.paragraphs[0]
    _p_dir(p1)
    p1.alignment = WD_ALIGN_PARAGRAPH.CENTER
    _write_docx_runs_with_date_isolation(p1, spec.title, font_name=head_font, size_pt=head_pt, bold=True)

    p2 = c2.paragraphs[0]
    _p_dir(p2)
    p2.alignment = WD_ALIGN_PARAGRAPH.CENTER
    _write_docx_runs_with_date_isolation(p2, f"{print_date_lbl}: {spec.print_time or '-'}", font_name=body_font, size_pt=meta_pt, bold=True)

    # Metadata strip
    if spec.meta_pairs:
        _add_gap(4.0)
        m_tbl = doc.add_table(rows=1, cols=len(spec.meta_pairs))
        _set_table_rtl_and_borders(m_tbl, rtl=is_rtl)
        meta_pct = 100.0 / max(1, len(spec.meta_pairs))
        _apply_table_col_grid(m_tbl, usable_w_mm, [meta_pct] * len(spec.meta_pairs))
        for idx, (mk, mv) in enumerate(spec.meta_pairs):
            cell = m_tbl.rows[0].cells[idx]
            cell.vertical_alignment = WD_ALIGN_VERTICAL.CENTER
            _set_cell_pct_width(cell, meta_pct)
            cell.width = Mm(usable_w_mm * meta_pct / 100.0)
            _shade_cell(cell, "FAFAFA")
            p = cell.paragraphs[0]
            _p_dir(p)
            p.alignment = WD_ALIGN_PARAGRAPH.CENTER
            _write_docx_runs_with_date_isolation(p, f"{mk}: {mv}", font_name=body_font, size_pt=meta_pt, bold=False)

    # Chart snapshot if present
    if spec.chart_png_bytes:
        cp = doc.add_paragraph()
        _p_dir(cp)
        cp.alignment = WD_ALIGN_PARAGRAPH.CENTER
        cp.add_run().add_picture(io.BytesIO(spec.chart_png_bytes), width=Mm(max(90, w_mm - 26)))

    # Data table with w:tblHeader (repeating header across pages), w:cantSplit, centered cells & col_widths_pct
    if spec.headers:
        _add_gap(4.0)
        tbl = doc.add_table(rows=1 + len(spec.rows), cols=len(spec.headers))
        _set_table_rtl_and_borders(tbl, rtl=is_rtl)
        equal_pct = 100.0 / max(1, len(spec.headers))
        grid_pcts = [
            float(spec.col_widths_pct[i]) if (spec.col_widths_pct and i < len(spec.col_widths_pct)) else equal_pct
            for i in range(len(spec.headers))
        ]
        _apply_table_col_grid(tbl, usable_w_mm, grid_pcts)
        hdr_row = tbl.rows[0]
        hdr_trPr = hdr_row._tr.get_or_add_trPr()
        hdr_trPr.append(OxmlElement("w:tblHeader"))
        hdr_trPr.append(OxmlElement("w:cantSplit"))

        for c_idx, h_text in enumerate(spec.headers):
            cell = hdr_row.cells[c_idx]
            cell.vertical_alignment = WD_ALIGN_VERTICAL.CENTER
            pct = float(spec.col_widths_pct[c_idx]) if (spec.col_widths_pct and c_idx < len(spec.col_widths_pct)) else equal_pct
            _set_cell_pct_width(cell, pct)
            cell.width = Mm(usable_w_mm * pct / 100.0)
            _shade_cell(cell, "EFEFEF")
            p = cell.paragraphs[0]
            _p_dir(p)
            p.alignment = WD_ALIGN_PARAGRAPH.CENTER
            _write_docx_runs_with_date_isolation(p, str(h_text), font_name=head_font, size_pt=body_pt, bold=True)

        for r_idx, row_vals in enumerate(spec.rows, 1):
            row_obj = tbl.rows[r_idx]
            row_trPr = row_obj._tr.get_or_add_trPr()
            row_trPr.append(OxmlElement("w:cantSplit"))
            for c_idx, val in enumerate(row_vals):
                if c_idx >= len(spec.headers):
                    continue
                cell = row_obj.cells[c_idx]
                cell.vertical_alignment = WD_ALIGN_VERTICAL.CENTER
                pct = float(spec.col_widths_pct[c_idx]) if (spec.col_widths_pct and c_idx < len(spec.col_widths_pct)) else equal_pct
                _set_cell_pct_width(cell, pct)
                cell.width = Mm(usable_w_mm * pct / 100.0)
                if r_idx % 2 == 0:
                    _shade_cell(cell, "FAFAFA")
                p = cell.paragraphs[0]
                _p_dir(p)
                p.alignment = WD_ALIGN_PARAGRAPH.CENTER
                _write_docx_runs_with_date_isolation(p, str(val), font_name=body_font, size_pt=body_pt, bold=False)

    # Summary block
    if spec.summary_pairs:
        sp_p = doc.add_paragraph()
        sp_p.paragraph_format.space_before = Pt(4)
        sp_p.paragraph_format.space_after = Pt(2)
        s_tbl = doc.add_table(rows=len(spec.summary_pairs), cols=2)
        _set_table_rtl_and_borders(s_tbl, width_pct=3100, rtl=is_rtl)
        s_tbl.alignment = WD_TABLE_ALIGNMENT.LEFT if is_rtl else WD_TABLE_ALIGNMENT.RIGHT
        s_w_mm = usable_w_mm * 0.62
        _apply_table_col_grid(s_tbl, s_w_mm, [48.0, 52.0])
        for idx, (sk, sv) in enumerate(spec.summary_pairs):
            row_trPr = s_tbl.rows[idx]._tr.get_or_add_trPr()
            row_trPr.append(OxmlElement("w:cantSplit"))
            lc, vc = s_tbl.rows[idx].cells[0], s_tbl.rows[idx].cells[1]
            lc.vertical_alignment = WD_ALIGN_VERTICAL.CENTER
            vc.vertical_alignment = WD_ALIGN_VERTICAL.CENTER
            _set_cell_pct_width(lc, 48.0)
            _set_cell_pct_width(vc, 52.0)
            lc.width = Mm(s_w_mm * 0.48)
            vc.width = Mm(s_w_mm * 0.52)
            _shade_cell(lc, "EFEFEF")
            lp = lc.paragraphs[0]
            _p_dir(lp)
            lp.alignment = WD_ALIGN_PARAGRAPH.CENTER
            _write_docx_runs_with_date_isolation(lp, sk, font_name=body_font, size_pt=body_pt, bold=True)
            vp = vc.paragraphs[0]
            _p_dir(vp)
            vp.alignment = WD_ALIGN_PARAGRAPH.CENTER
            _write_docx_runs_with_date_isolation(vp, sv, font_name=body_font, size_pt=body_pt, bold=True)

    if spec.notes:
        _add_gap(4.0)
        n_tbl = doc.add_table(rows=1, cols=1)
        _set_table_rtl_and_borders(n_tbl, rtl=is_rtl)
        _apply_table_col_grid(n_tbl, usable_w_mm, [100.0])
        nc = n_tbl.rows[0].cells[0]
        _set_cell_pct_width(nc, 100.0)
        nc.width = Mm(usable_w_mm)
        _shade_cell(nc, "FAFAFA")
        np = nc.paragraphs[0]
        _p_dir(np)
        np.alignment = WD_ALIGN_PARAGRAPH.RIGHT if is_rtl else WD_ALIGN_PARAGRAPH.LEFT
        _write_docx_runs_with_date_isolation(np, f"{notes_lbl}: {spec.notes}", font_name=body_font, size_pt=meta_pt, bold=False)

    if spec.signatures:
        sig_p = doc.add_paragraph()
        sig_p.paragraph_format.space_before = Pt(8)
        sig_tbl = doc.add_table(rows=1, cols=2)
        sig_tbl.alignment = WD_TABLE_ALIGNMENT.CENTER
        tblPr = sig_tbl._tbl.tblPr
        if is_rtl:
            bidi_v = OxmlElement("w:bidiVisual")
            tblPr.append(bidi_v)
        tblBorders = OxmlElement("w:tblBorders")
        for bname, bval, bsz, bcol in (
            ("top", "dashed", "6", "333333"),
            ("left", "none", "0", "auto"),
            ("bottom", "none", "0", "auto"),
            ("right", "none", "0", "auto"),
            ("insideH", "none", "0", "auto"),
            ("insideV", "none", "0", "auto"),
        ):
            bel = OxmlElement(f"w:{bname}")
            bel.set(qn("w:val"), bval)
            bel.set(qn("w:sz"), bsz)
            bel.set(qn("w:space"), "0")
            bel.set(qn("w:color"), bcol)
            tblBorders.append(bel)
        tblPr.append(tblBorders)
        _apply_table_col_grid(sig_tbl, usable_w_mm, [50.0, 50.0])
        sig_tbl.rows[0]._tr.get_or_add_trPr().append(OxmlElement("w:cantSplit"))
        for idx, s_lbl in enumerate(spec.signatures):
            cell = sig_tbl.rows[0].cells[idx]
            cell.vertical_alignment = WD_ALIGN_VERTICAL.CENTER
            _set_cell_pct_width(cell, 50.0)
            cell.width = Mm(usable_w_mm * 0.50)
            p = cell.paragraphs[0]
            _p_dir(p)
            p.alignment = WD_ALIGN_PARAGRAPH.CENTER
            _format_persian_run(p.add_run(f"{s_lbl}\n\n"), font_name=body_font, size_pt=body_pt, bold=True)

    # Word page number footer
    ftr = sec.footer
    fp = ftr.paragraphs[0]
    _p_dir(fp)
    fp.alignment = WD_ALIGN_PARAGRAPH.CENTER
    _format_persian_run(fp.add_run("صفحه " if is_rtl else "Page "), font_name=body_font, size_pt=8.5, bold=True)
    r_pg = fp.add_run()
    _format_persian_run(r_pg, font_name=body_font, size_pt=8.5, bold=True)
    _add_page_number_field(r_pg)
    _format_persian_run(fp.add_run(" از " if is_rtl else " of "), font_name=body_font, size_pt=8.5, bold=True)
    r_num = fp.add_run()
    _format_persian_run(r_num, font_name=body_font, size_pt=8.5, bold=True)
    _add_numpages_field(r_num)

    out_path = os.path.abspath(docx_path)
    out_dir = os.path.dirname(out_path)
    if out_dir:
        os.makedirs(out_dir, exist_ok=True)
    doc.save(out_path)
    return out_path


# ---------------------------------------------------------------------------
# Print Preview Dialog (A5 Default + A4 Toggle + Editable Word .docx Export)
# ---------------------------------------------------------------------------

class PrintPreviewDialog(QDialog):
    """Commercial monochrome B&W RTL print preview dialog defaulting to A5 with A4 toggle, PDF & Word export."""

    def __init__(
        self,
        spec_or_builder,
        *,
        title: str = "پیش‌نمایش چاپ",
        default_paper: str = "A5",
        word_export_guard: Optional[Callable[[], bool]] = None,
        parent=None,
    ):
        super().__init__(parent)
        self._spec_or_builder = spec_or_builder
        self._word_export_guard = word_export_guard
        try:
            from utils.i18n import get_active_language
            _dlg_lang = get_active_language()
        except Exception:
            _dlg_lang = "fa"
        self._dlg_lang = _dlg_lang
        is_en = _dlg_lang == "en"
        self.setLayoutDirection(Qt.LeftToRight if is_en else Qt.RightToLeft)
        self.setWindowTitle("Print Preview" if is_en and title == "پیش‌نمایش چاپ" else title)
        self.resize(960, 740)

        is_offscreen = str(os.environ.get("QT_QPA_PLATFORM") or "").strip().lower() == "offscreen"
        self.printer = QPrinter(
            QPrinter.PrinterMode.ScreenResolution if is_offscreen else QPrinter.PrinterMode.HighResolution
        )
        configure_printer(self.printer, paper_size=default_paper, orientation="portrait")

        root = QVBoxLayout(self)
        root.setContentsMargins(10, 10, 10, 10)
        root.setSpacing(8)

        toolbar = QHBoxLayout()
        toolbar.setSpacing(8)

        toolbar.addWidget(QLabel("Paper Size:" if is_en else "اندازه کاغذ:"))
        self.cb_paper = QComboBox()
        self.cb_paper.addItem("A5 (148 × 210 mm)" if is_en else "A5 (۱۴۸ × ۲۱۰ میلی‌متر)", "A5")
        self.cb_paper.addItem("A4 (210 × 297 mm)" if is_en else "A4 (۲۱۰ × ۲۹۷ میلی‌متر)", "A4")
        if str(default_paper or "A5").upper() == "A4":
            self.cb_paper.setCurrentIndex(1)
        self.cb_paper.currentIndexChanged.connect(self._apply_page_settings)
        toolbar.addWidget(self.cb_paper)

        toolbar.addWidget(QLabel("Orientation:" if is_en else "جهت صفحه:"))
        self.cb_orientation = QComboBox()
        self.cb_orientation.addItem("Portrait" if is_en else "عمودی", "portrait")
        self.cb_orientation.addItem("Landscape" if is_en else "افقی", "landscape")
        self.cb_orientation.currentIndexChanged.connect(self._apply_page_settings)
        toolbar.addWidget(self.cb_orientation)

        btn_zoom_out = QPushButton("− Zoom Out" if is_en else "− کوچکنمایی")
        btn_zoom_out.clicked.connect(lambda: self.preview.zoomOut())
        btn_zoom_in = QPushButton("+ Zoom In" if is_en else "+ بزرگنمایی")
        btn_zoom_in.clicked.connect(lambda: self.preview.zoomIn())
        btn_fit = QPushButton("Fit Width" if is_en else "تناسب با عرض")
        btn_fit.clicked.connect(lambda: self.preview.fitToWidth())

        toolbar.addWidget(btn_zoom_out)
        toolbar.addWidget(btn_zoom_in)
        toolbar.addWidget(btn_fit)
        toolbar.addStretch(1)

        self.btn_save_docx = QPushButton("📝 Export Word (.docx)" if is_en else "📝 خروجی Word (.docx)")
        self.btn_save_docx.clicked.connect(self._save_docx)
        self.btn_save_pdf = QPushButton("📄 Save PDF" if is_en else "📄 ذخیره PDF")
        self.btn_save_pdf.clicked.connect(self._save_pdf)
        self.btn_print = QPushButton("🖨️ Print" if is_en else "🖨️ چاپ")
        self.btn_print.setObjectName("btnSuccess")
        self.btn_print.clicked.connect(self._print_document)
        btn_close = QPushButton("Close" if is_en else "بستن")
        btn_close.clicked.connect(self.reject)

        toolbar.addWidget(self.btn_save_docx)
        toolbar.addWidget(self.btn_save_pdf)
        toolbar.addWidget(self.btn_print)
        toolbar.addWidget(btn_close)
        root.addLayout(toolbar)

        self.preview = QPrintPreviewWidget(self.printer, self)
        self.preview.paintRequested.connect(self._on_paint_requested)
        root.addWidget(self.preview, 1)
        self.preview.fitToWidth()

    def current_spec(self) -> Optional[PrintDocumentSpec]:
        attached = getattr(self._spec_or_builder, "spec", None)
        if isinstance(attached, PrintDocumentSpec):
            return attached
        val = self._spec_or_builder() if callable(self._spec_or_builder) else self._spec_or_builder
        if isinstance(val, PrintDocumentSpec):
            return val
        return None

    def current_html(self) -> str:
        is_a5 = str(self.cb_paper.currentData() or "A5").upper() == "A5"
        if isinstance(self._spec_or_builder, PrintDocumentSpec):
            return render_spec_to_html(self._spec_or_builder, is_a5=is_a5)
        if callable(self._spec_or_builder):
            try:
                res = self._spec_or_builder(is_a5=is_a5)
            except TypeError:
                res = self._spec_or_builder()
            if isinstance(res, PrintDocumentSpec):
                return render_spec_to_html(res, is_a5=is_a5)
            return str(res)
        return str(self._spec_or_builder)

    def _on_paint_requested(self, printer: QPrinter) -> None:
        render_html_to_printer(self.current_html(), printer)

    def _apply_page_settings(self) -> None:
        paper = str(self.cb_paper.currentData() or "A5")
        orient = str(self.cb_orientation.currentData() or "portrait")
        configure_printer(self.printer, paper_size=paper, orientation=orient)
        self.preview.updatePreview()
        self.preview.fitToWidth()

    def _save_docx(self) -> None:
        is_en = getattr(self, "_dlg_lang", "fa") == "en"
        if callable(self._word_export_guard) and not self._word_export_guard():
            return
        spec = self.current_spec()
        if spec is None:
            QMessageBox.warning(
                self,
                "Word Export" if is_en else "خروجی Word",
                "This document format is not ready for Word export." if is_en else "قالب داده‌های این سند برای تبدیل به Word آماده نیست.",
            )
            return
        suggested_name = default_print_filename(
            f"Daqiq_{spec.section_key or 'Doc'}",
            "docx",
            calendar_mode=spec.calendar_mode or "jalali",
        )
        path, _ = QFileDialog.getSaveFileName(
            self,
            "Save Editable Word File" if is_en else "ذخیره فایل قابل ویرایش Word",
            suggested_name,
            "Word Document (*.docx)",
        )
        if not path:
            return
        try:
            paper = str(self.cb_paper.currentData() or "A5")
            orient = str(self.cb_orientation.currentData() or "portrait")
            saved = export_spec_to_docx(spec, path, paper_size=paper, orientation=orient)
            QMessageBox.information(
                self,
                "Word Export" if is_en else "خروجی Word",
                f"Word file saved successfully:\n{saved}" if is_en else f"فایل قابل ویرایش Word با موفقیت ذخیره شد:\n{saved}",
            )
        except Exception as exc:
            QMessageBox.critical(self, "Word Export Error" if is_en else "خطا در ذخیره Word", str(exc))

    def _save_pdf(self) -> None:
        is_en = getattr(self, "_dlg_lang", "fa") == "en"
        spec = self.current_spec()
        sec_key = spec.section_key if spec is not None else "Print"
        cal_mode = spec.calendar_mode if spec is not None else "jalali"
        suggested_name = default_print_filename(
            f"Daqiq_{sec_key or 'Print'}",
            "pdf",
            calendar_mode=cal_mode or "jalali",
        )
        path, _ = QFileDialog.getSaveFileName(
            self,
            "Save PDF File" if is_en else "ذخیره فایل PDF",
            suggested_name,
            "PDF Files (*.pdf)",
        )
        if not path:
            return
        try:
            paper = str(self.cb_paper.currentData() or "A5")
            orient = str(self.cb_orientation.currentData() or "portrait")
            render_html_to_pdf(
                self.current_html(), path, paper_size=paper, orientation=orient
            )
            QMessageBox.information(
                self,
                "Save PDF" if is_en else "ذخیره PDF",
                f"PDF file saved successfully:\n{path}" if is_en else f"فایل PDF با موفقیت ذخیره شد:\n{path}",
            )
        except Exception as exc:
            QMessageBox.critical(self, "PDF Export Error" if is_en else "خطا در ذخیره PDF", str(exc))

    def _print_document(self) -> None:
        is_en = getattr(self, "_dlg_lang", "fa") == "en"
        dlg = QPrintDialog(self.printer, self)
        dlg.setWindowTitle("Select Printer" if is_en else "انتخاب چاپگر")
        if dlg.exec() == QDialog.DialogCode.Accepted:
            render_html_to_printer(self.current_html(), self.printer)
            self.accept()

    def _release_preview_widgets(self) -> None:
        preview = getattr(self, "preview", None)
        if preview is not None:
            try:
                preview.setParent(None)
                preview.deleteLater()
            except RuntimeError:
                pass
            self.preview = None

    def closeEvent(self, event) -> None:
        self._release_preview_widgets()
        super().closeEvent(event)

    def done(self, result: int) -> None:
        self._release_preview_widgets()
        super().done(result)
