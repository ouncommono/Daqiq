# utils/printing.py
"""Commercial monochrome (black & white) A5/A4 RTL/LTR printing & editable Word (.docx) export for Daqiq."""

from __future__ import annotations

import datetime as _dt
import html
import io
import os
import re
from dataclasses import dataclass, field
from typing import Any, Callable, Dict, List, Optional, Sequence, Tuple
from utils import datetime_format as _datetime_format
from utils import i18n as _i18n
from utils import pricing as _pricing_domain
from utils import settlement as _settlement_domain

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
    QApplication,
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
    "بهای خرید",
    "سود واحد",
    "سود کل",
    "سود خالص",
    "سود فروش",
    "درصد سود",
    "حاشیه سود",
    "قیمت پیشنهادی",
    "هزینه ارتقا",
    "کد محموله",
    "شناسه فاکتور خرید",
    "شناسه فاکتور تأمین‌کننده",
    "کارمزد",
    "تأمین‌کننده",
    "تامین‌کننده",
    "unit_cost_price",
    "unit_profit",
    "total_profit",
    "unit_purchase_price",
    "purchase_price",
    "cost_price",
    "profit_pct",
    "profit_margin",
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

_TECH_DIGIT_TOKEN_RE = re.compile(
    r"("
    r"[A-Za-z]+[A-Za-z0-9\-_.:/]*\d+[A-Za-z0-9\-_.:/]*"
    r"|"
    r"\d+[A-Za-z]+[A-Za-z0-9\-_.:/]*"
    r"|"
    r"\b\d+(?:\.\d+)?\s*(?:GB|TB|MB|KB|GHz|MHz|Hz|mAh|Wh|W|V|A|mm|cm|inch|MP|fps|nm|K)\b"
    r"|"
    r'\b\d+(?:\.\d+)?\"'
    r")",
    re.IGNORECASE,
)

_TECH_PURE_COL_HEADERS = frozenset({
    "کد کالا", "کد محموله", "کد خدمت", "شماره فاکتور", "شناسه فاکتور",
    "شناسه فاکتور فروش", "شناسه فاکتور خرید", "شناسه فاکتور تأمین‌کننده",
    "شماره فاکتور / محموله", "کد کالا / خدمت", "شماره قبض خدمت",
    "شماره پیش‌فاکتور", "شناسه پیش‌فاکتور", "شماره سریال", "شماره سریال‌ها",
    "شماره سریال فروخته‌شده", "شناسه فاکتور خدمت", "مدل",
    "Product Code", "Batch Code", "Service Code", "Invoice No.", "Invoice No",
    "Sales Invoice ID", "Purchase Invoice ID", "Supplier Invoice ID", "Service Invoice ID",
    "Invoice / Batch No.", "Product / Service Code", "Service Ticket No.",
    "Proforma ID", "Proforma No.", "Serial No.", "Serial Number", "Model",
})

_TECH_PURE_META_LABELS = frozenset({
    "شماره فاکتور", "شناسه فاکتور", "شناسه پیش‌فاکتور", "شماره پیش‌فاکتور",
    "شماره قبض", "شماره قبض خدمت", "کد محموله", "شماره فاکتور مرجع",
    "کد کالا", "کد خدمت",
})

_TECH_ASCII_RUN_RE = re.compile(r"([A-Za-z0-9][A-Za-z0-9\-_.:/]*)")

_PRINT_LABELS: Dict[str, Dict[str, str]] = {
    "fa": {
        "shop_default": "فروشگاه دقیق", "phone": "تلفن", "print_date": "تاریخ چاپ",
        "notes": "توضیحات", "toman": "تومان", "qty_unit": "عدد", "row_num": "ردیف",
        "page": "صفحه", "of": "از", "none": "ندارد", "preview_title": "پیش‌نمایش چاپ",
        "paper_size": "اندازه کاغذ:", "paper_a5": "A5 (۱۴۸ × ۲۱۰ میلی‌متر)",
        "paper_a4": "A4 (۲۱۰ × ۲۹۷ میلی‌متر)", "orientation": "جهت صفحه:",
        "portrait": "عمودی", "landscape": "افقی", "zoom_out": "− کوچکنمایی",
        "zoom_in": "+ بزرگنمایی", "fit_width": "تناسب با عرض",
        "export_docx": "📝 خروجی Word (.docx)", "save_pdf": "📄 ذخیره PDF",
        "print_btn": "چاپ", "print_tip": "چاپ نهایی سند", "close": "بستن",
        "printer_select": "انتخاب چاپگر",
        "docx_not_ready": "قالب داده‌های این سند برای تبدیل به Word آماده نیست.",
        "docx_saved": "فایل قابل ویرایش Word با موفقیت ذخیره شد:",
        "docx_error": "خطا در ذخیره Word",
        "pdf_saved": "فایل PDF با موفقیت ذخیره شد:", "pdf_error": "خطا در ذخیره PDF",
        "save_word_title": "ذخیره فایل قابل ویرایش Word",
        "save_pdf_title": "ذخیره فایل PDF",
        "word_export_title": "خروجی Word", "save_pdf_box_title": "ذخیره PDF",
    },
    "en": {
        "shop_default": "Daqiq Store", "phone": "Phone", "print_date": "Print Date",
        "notes": "Notes", "toman": "Toman", "qty_unit": "pcs", "row_num": "#",
        "page": "Page", "of": "of", "none": "None", "preview_title": "Print Preview",
        "paper_size": "Paper Size:", "paper_a5": "A5 (148 x 210 mm)",
        "paper_a4": "A4 (210 x 297 mm)", "orientation": "Orientation:",
        "portrait": "Portrait", "landscape": "Landscape", "zoom_out": "- Zoom Out",
        "zoom_in": "+ Zoom In", "fit_width": "Fit Width",
        "export_docx": "Export Word (.docx)", "save_pdf": "Save PDF",
        "print_btn": "Print", "print_tip": "Print final document", "close": "Close",
        "printer_select": "Select Printer",
        "docx_not_ready": "This document specification is not ready for Word export.",
        "docx_saved": "Editable Word document saved successfully:",
        "docx_error": "Word Save Error",
        "pdf_saved": "PDF file saved successfully:", "pdf_error": "PDF Save Error",
        "save_word_title": "Save Editable Word Document",
        "save_pdf_title": "Save PDF File",
        "word_export_title": "Word Export", "save_pdf_box_title": "Save PDF",
    },
}


def _pt(key: str, lang: str = "fa") -> str:
    lk = "en" if str(lang or "fa").strip().lower() == "en" else "fa"
    return _PRINT_LABELS[lk].get(key, _PRINT_LABELS["fa"].get(key, key))


def isolate_bidi_dates(text: Any) -> str:
    """Strip any stray Unicode bidi isolate characters (U+2066..U+2069) without emitting invisible glyphs."""
    if text is None:
        return ""
    raw = str(text)
    if not raw:
        return raw
    return _BIDI_STRIP_RE.sub("", raw)


_PAREN_RTL_RE = re.compile(r"(\([^()]*[0-9۰-۹A-Za-z][^()]*\))")


def _esc_html_dates(val: Any, *, lang: str = "fa", force_tech_ascii: bool = False) -> str:
    """Escape HTML, keep RTL parentheses properly oriented, lock date/time tokens LTR, and prevent DirectWrite Persian glyph substitution on ASCII technical tokens."""
    raw = "" if val is None else str(val)
    if not raw:
        return ""
    cleaned = _BIDI_STRIP_RE.sub("", raw)
    if str(lang or "fa").strip().lower() == "en":
        return html.escape(to_ascii_digits(cleaned) if force_tech_ascii else cleaned, quote=True)

    _TECH_BDO_OPEN = "<bdo dir='ltr' style=\"unicode-bidi:bidi-override; font-family: 'Segoe UI', 'Tahoma', sans-serif;\">"

    def _fmt_segment(seg: str) -> str:
        if force_tech_ascii:
            ascii_seg = to_ascii_digits(seg)
            parts: List[str] = []
            pos = 0
            for m in _TECH_ASCII_RUN_RE.finditer(ascii_seg):
                if m.start() > pos:
                    parts.append(html.escape(ascii_seg[pos:m.start()], quote=True))
                tok_html = html.escape(m.group(1), quote=True)
                parts.append(f"{_TECH_BDO_OPEN}{tok_html}</bdo>")
                pos = m.end()
            if pos < len(ascii_seg):
                parts.append(html.escape(ascii_seg[pos:], quote=True))
            return "".join(parts)

        parts = []
        pos = 0
        seg_len = len(seg)
        while pos < seg_len:
            tk_m = _TECH_DIGIT_TOKEN_RE.search(seg, pos)
            dt_m = _DATE_TIME_TOKEN_RE.search(seg, pos)
            if tk_m and (not dt_m or tk_m.start() <= dt_m.start()):
                if tk_m.start() > pos:
                    parts.append(html.escape(seg[pos:tk_m.start()], quote=True))
                tok_html = html.escape(to_ascii_digits(tk_m.group(0)), quote=True)
                parts.append(f"{_TECH_BDO_OPEN}{tok_html}</bdo>")
                pos = tk_m.end()
            elif dt_m:
                if dt_m.start() > pos:
                    parts.append(html.escape(seg[pos:dt_m.start()], quote=True))
                tok_html = html.escape(dt_m.group(1), quote=True).replace(" ", "&nbsp;")
                parts.append(f"<bdo dir='ltr' style='unicode-bidi:bidi-override;'>{tok_html}</bdo>")
                pos = dt_m.end()
            else:
                parts.append(html.escape(seg[pos:], quote=True))
                break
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


def to_ascii_digits(text: Any) -> str:
    """Normalize Persian/Arabic numerals to ASCII digits for parsing."""
    if text is None:
        return ""
    return str(text).translate(_PERSIAN_TO_ASCII)


def preserve_technical_digits(text: Any, *, lang: str = "fa") -> str:
    """Keep digits in technical tokens/specs as ASCII while localizing ordinary text (§6.10)."""
    raw = "" if text is None else str(text)
    if not raw:
        return ""
    if str(lang or "fa").strip().lower() == "en":
        return to_ascii_digits(raw)
    out: List[str] = []
    pos = 0
    for m in _TECH_DIGIT_TOKEN_RE.finditer(raw):
        if m.start() > pos:
            out.append(to_persian_digits(raw[pos:m.start()]))
        out.append(to_ascii_digits(m.group(0)))
        pos = m.end()
    if pos < len(raw):
        out.append(to_persian_digits(raw[pos:]))
    return "".join(out)


def default_print_filename(
    prefix: str = "Daqiq",
    ext: str = "pdf",
    calendar_mode: str = "jalali",
    tz_name: str = "Asia/Tehran",
) -> str:
    """Generate a UTC-derived display-timezone timestamped export filename (Daqiq_<Date>_<Time>.<ext>)."""
    utc_iso = _datetime_format.now_utc_iso()
    norm_cal = _datetime_format.CALENDAR_LOOKUP.get(
        str(calendar_mode or "jalali").strip().lower(), _datetime_format.CALENDAR_JALALI
    )
    norm_tz = _datetime_format.normalize_timezone_name(tz_name)
    formatted = _datetime_format.format_timestamp_for_display(
        utc_iso, cal_type=norm_cal, time_fmt="24h", tz_name=norm_tz,
    )
    ascii_stamp = to_ascii_digits(formatted).strip()
    parts = ascii_stamp.split(" ")
    utc_dt = _datetime_format.parse_utc_instant(utc_iso) or _dt.datetime.now(_dt.timezone.utc)
    if len(parts) >= 2:
        date_part = parts[0].replace("/", "-")
        time_part = parts[1].replace(":", "-")
        if len(time_part.split("-")) == 2:
            time_part = f"{time_part}-{utc_dt.astimezone(_datetime_format.resolve_timezone(norm_tz)).second:02d}"
    else:
        local_now = utc_dt.astimezone(_datetime_format.resolve_timezone(norm_tz))
        date_part = local_now.strftime("%Y-%m-%d")
        time_part = local_now.strftime("%H-%M-%S")
    safe_prefix = re.sub(r"[^A-Za-z0-9_\-]+", "_", str(prefix or "Daqiq")).strip("_") or "Daqiq"
    clean_ext = str(ext or "pdf").lstrip(".")
    return f"{safe_prefix}_{date_part}_{time_part}.{clean_ext}"


def _fmt_int_locale(val: Any, lang: str = "fa") -> str:
    is_en = str(lang or "fa").strip().lower() == "en"
    if val is None or isinstance(val, bool):
        return "0" if is_en else "۰"
    if isinstance(val, (int, float)):
        s = f"{int(round(val)):,}"
        return s if is_en else to_persian_digits(s)
    clean = to_ascii_digits(str(val)).replace(",", "").strip()
    if clean.lstrip("-").isdigit():
        s = f"{int(clean):,}"
        return s if is_en else to_persian_digits(s)
    txt = str(val).strip() or ("0" if is_en else "۰")
    return to_ascii_digits(txt) if is_en else to_persian_digits(txt)


def _fmt_int_fa(val: Any) -> str:
    return _fmt_int_locale(val, lang="fa")


def _esc(val: Any) -> str:
    return html.escape("" if val is None else str(val), quote=True)


_ARABIC_TO_PERSIAN_CHARS = str.maketrans({
    "ي": "ی",
    "ى": "ی",
    "ك": "ک",
    "ة": "ه",
    "ؤ": "و",
    "إ": "ا",
    "أ": "ا",
    "آ": "ا",
})


_ARABIC_DIACRITICS_RE = re.compile(r"[\u0640\u064b-\u065f\u0670]")


def _normalize_privacy_text(text: Any) -> str:
    """Normalize Persian/Arabic chars, strip ZWNJ/ZWJ/bidi/tatweel/diacritics, convert digits & lowercase for privacy scanning."""
    raw = to_ascii_digits("" if text is None else str(text))
    raw = _BIDI_STRIP_RE.sub("", raw)
    raw = _ARABIC_DIACRITICS_RE.sub("", raw)
    raw = raw.replace("\u200c", "").replace("\u200d", "").replace("\u200e", "").replace("\u200f", "")
    raw = raw.replace("_", " ")
    raw = raw.translate(_ARABIC_TO_PERSIAN_CHARS)
    return re.sub(r"\s+", " ", raw).lower().strip()


_NORMALIZED_FORBIDDEN_TERMS = tuple(
    (term, _normalize_privacy_text(term), _normalize_privacy_text(term).replace(" ", ""))
    for term in FORBIDDEN_SALES_INVOICE_TERMS
)


def _contains_forbidden_term(text: Any) -> Optional[str]:
    norm = _normalize_privacy_text(text)
    if not norm:
        return None
    norm_compact = norm.replace(" ", "")
    for orig, term_norm, term_compact in _NORMALIZED_FORBIDDEN_TERMS:
        if term_norm and (term_norm in norm or (len(term_compact) >= 5 and term_compact in norm_compact)):
            return orig
    return None


def assert_no_internal_cost_leakage(rendered_text: str) -> None:
    """Verify no internal cost, margin, batch ID, or profit term leaks into customer invoices."""
    hit = _contains_forbidden_term(rendered_text)
    if hit:
        raise ValueError(f"Internal financial term leaked into customer invoice: {hit}")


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
    lang: str = "fa"
    recommended_paper: str = "A5"
    recommended_orientation: str = "portrait"
    tz_name: str = "Asia/Tehran"


@dataclass
class DocumentPageSlice:
    page_index: int
    row_start: int
    row_end: int
    include_header: bool
    include_totals: bool


@dataclass
class DocumentPagePlan:
    paper_size: str
    orientation: str
    w_mm: float
    h_mm: float
    usable_w_mm: float
    usable_h_mm: float
    body_pt: float
    title_pt: float
    meta_pt: float
    col_widths_pct: List[int]
    meta_rows: List[List[Tuple[str, str]]]
    pages: List[DocumentPageSlice]


def recommend_page_geometry(
    section_key: str,
    headers: Sequence[str],
    *,
    has_chart: bool = False,
) -> Tuple[str, str]:
    """Choose sensible default A5/A4 and portrait/landscape per document (§6.10)."""
    col_count = len(headers)
    if section_key in ("sales", "proformas", "service_records", "upgrades") and col_count <= 6 and not has_chart:
        return ("A5", "portrait")
    if col_count >= 10:
        return ("A4", "landscape")
    if col_count >= 7 or has_chart or section_key == "batches":
        return ("A4", "portrait")
    return ("A5", "portrait")


def _compute_col_widths_pct(spec: PrintDocumentSpec) -> List[int]:
    """Compute positive integer column widths summing cleanly to 100% with anti-crush floors."""
    n = len(spec.headers)
    if n <= 0:
        return []
    if spec.col_widths_pct and len(spec.col_widths_pct) == n and all(int(w or 0) > 0 for w in spec.col_widths_pct):
        raw = [int(w) for w in spec.col_widths_pct]
        tot = sum(raw)
        if tot == 100:
            return raw
        scaled = [max(4, int(round(w * 100.0 / tot))) for w in raw]
        diff = 100 - sum(scaled)
        if diff != 0:
            idx_max = max(range(n), key=lambda i: scaled[i])
            scaled[idx_max] = max(4, scaled[idx_max] + diff)
        return scaled

    weights: List[float] = []
    for c_idx, h in enumerate(spec.headers):
        h_str = str(h or "")
        if c_idx == 0 and h_str.strip() in ("ردیف", "#"):
            weights.append(5.0)
            continue
        sample_lens = [len(str(r[c_idx])) for r in spec.rows[:40] if c_idx < len(r)]
        avg_len = (sum(sample_lens) / len(sample_lens)) if sample_lens else len(h_str)
        max_len = max(sample_lens) if sample_lens else len(h_str)
        w = max(float(len(h_str)) * 0.9, avg_len * 0.85, min(32.0, max_len * 0.55))
        weights.append(max(6.0, min(36.0, w)))

    tot_w = sum(weights) or 1.0
    min_floor = 4 if n >= 10 else 5
    pcts = [max(min_floor, int(round(w * 100.0 / tot_w))) for w in weights]
    diff = 100 - sum(pcts)
    if diff != 0:
        step = 1 if diff > 0 else -1
        for _ in range(abs(diff)):
            candidates = sorted(range(n), key=lambda i: pcts[i], reverse=(step < 0))
            picked = next((i for i in candidates if pcts[i] + step >= min_floor), candidates[0])
            pcts[picked] += step
    return pcts


def _chunk_meta_pairs(
    meta_pairs: Sequence[Tuple[str, str]],
    paper_size: str,
    orientation: str,
) -> List[List[Tuple[str, str]]]:
    pairs = [(str(k), str(v)) for k, v in (meta_pairs or [])]
    if not pairs:
        return []
    is_a5 = str(paper_size or "A5").upper() == "A5"
    is_land = str(orientation or "").lower() == "landscape"
    per_row = 3 if (is_a5 and not is_land) else (5 if (not is_a5 and is_land) else 4)
    rows: List[List[Tuple[str, str]]] = []
    for i in range(0, len(pairs), per_row):
        chunk = list(pairs[i : i + per_row])
        while len(chunk) < min(per_row, len(pairs)) and len(rows) > 0:
            chunk.append(("", ""))
        rows.append(chunk)
    return rows


def _paper_dimensions_mm(paper_size: str, orientation: str) -> Tuple[float, float]:
    is_a5 = str(paper_size or "A5").strip().upper() == "A5"
    is_land = str(orientation or "").strip().lower() == "landscape"
    w_mm, h_mm = (148.0, 210.0) if is_a5 else (210.0, 297.0)
    if is_land:
        w_mm, h_mm = h_mm, w_mm
    return w_mm, h_mm


def _doc_typography_pt(spec: PrintDocumentSpec, is_a5: bool) -> Tuple[float, float, float]:
    """Moderate balanced hierarchy avoiding oversized headings and cramped wide tables (§6.10)."""
    col_n = len(spec.headers)
    if is_a5:
        title_pt = 10.5
        body_pt = 7.6 if col_n >= 8 else 8.5
        meta_pt = 7.8
    else:
        title_pt = 12.0
        body_pt = 7.2 if col_n >= 12 else (8.0 if col_n >= 9 else 9.0)
        meta_pt = 8.4
    return body_pt, title_pt, meta_pt


def _single_slice_fits_one_page(
    spec: PrintDocumentSpec,
    plan_template: DocumentPagePlan,
    p_slice: DocumentPageSlice,
    *,
    body_w: float,
    body_h: float,
    font_family: str,
    txt_dir: Qt.LayoutDirection,
    paint_device=None,
) -> bool:
    """Measure one standalone slice in Qt QTextDocument to guarantee zero unexpected page overflow."""
    single_slice = DocumentPageSlice(
        page_index=0,
        row_start=p_slice.row_start,
        row_end=p_slice.row_end,
        include_header=p_slice.include_header,
        include_totals=p_slice.include_totals,
    )
    test_plan = DocumentPagePlan(
        paper_size=plan_template.paper_size,
        orientation=plan_template.orientation,
        w_mm=plan_template.w_mm,
        h_mm=plan_template.h_mm,
        usable_w_mm=plan_template.usable_w_mm,
        usable_h_mm=plan_template.usable_h_mm,
        body_pt=plan_template.body_pt,
        title_pt=plan_template.title_pt,
        meta_pt=plan_template.meta_pt,
        col_widths_pct=plan_template.col_widths_pct,
        meta_rows=plan_template.meta_rows,
        pages=[single_slice],
    )
    frag_html = _render_spec_with_plan_to_html(spec, test_plan, validate_privacy=False)
    qdoc = QTextDocument()
    if paint_device is not None:
        qdoc.documentLayout().setPaintDevice(paint_device)
    qdoc.setDefaultFont(QFont(font_family, 10, QFont.Weight.Bold))
    opt = QTextOption()
    opt.setTextDirection(txt_dir)
    qdoc.setDefaultTextOption(opt)
    qdoc.setPageSize(QSizeF(body_w, body_h))
    qdoc.setHtml(frag_html)
    return int(qdoc.pageCount()) <= 1


def plan_document_pages(
    spec: PrintDocumentSpec,
    *,
    paper_size: Optional[str] = None,
    orientation: Optional[str] = None,
) -> DocumentPagePlan:
    """Compute a deterministic page-slice & column layout shared by HTML Preview, PDF, and Word (.docx)."""
    paper = str(paper_size or spec.recommended_paper or "A5").strip().upper()
    if paper not in ("A5", "A4"):
        paper = "A5"
    orient = str(orientation or spec.recommended_orientation or "portrait").strip().lower()
    if orient not in ("portrait", "landscape"):
        orient = "portrait"
    is_a5 = paper == "A5"

    w_mm, h_mm = _paper_dimensions_mm(paper, orient)
    usable_w_mm = max(80.0, w_mm - 18.0)
    footer_mm = 7.5
    usable_h_mm = max(90.0, h_mm - 22.0 - footer_mm)
    body_pt, title_pt, meta_pt = _doc_typography_pt(spec, is_a5)
    col_widths_pct = _compute_col_widths_pct(spec)
    meta_rows = _chunk_meta_pairs(spec.meta_pairs, paper, orient)

    header_h_mm = 16.0 if not spec.shop_phone else 19.5
    meta_h_mm = len(meta_rows) * 7.5 + (2.5 if meta_rows else 0.0)
    chart_h_mm = (78.0 if is_a5 else 108.0) if spec.chart_png_bytes else 0.0
    tbl_hdr_h_mm = 8.5 if spec.headers else 0.0
    line_h_mm = max(3.6, body_pt * 0.46)
    mm_per_char = max(1.45, body_pt * 0.23)

    summary_h_mm = (len(spec.summary_pairs) * 6.8 + 4.0) if spec.summary_pairs else 0.0
    notes_h_mm = (10.0 + max(0, len(spec.notes) // 65) * 4.5) if spec.notes else 0.0
    sign_h_mm = 20.0 if spec.signatures else 0.0
    totals_h_mm = summary_h_mm + notes_h_mm + sign_h_mm

    row_heights: List[float] = []
    for row in spec.rows:
        max_lines = 1
        for c_idx, pct in enumerate(col_widths_pct):
            cell_txt = str(row[c_idx]) if c_idx < len(row) else ""
            col_w_mm = max(8.0, (usable_w_mm * pct / 100.0) - 2.4)
            chars_per_line = max(4.0, col_w_mm / mm_per_char)
            lines = max(1, int((len(cell_txt) + chars_per_line - 1) // chars_per_line))
            if "\n" in cell_txt:
                lines = max(lines, cell_txt.count("\n") + 1)
            max_lines = max(max_lines, lines)
        row_heights.append(max(6.2, max_lines * line_h_mm + 2.6))

    base_plan = DocumentPagePlan(
        paper_size=paper, orientation=orient, w_mm=w_mm, h_mm=h_mm,
        usable_w_mm=usable_w_mm, usable_h_mm=usable_h_mm,
        body_pt=body_pt, title_pt=title_pt, meta_pt=meta_pt,
        col_widths_pct=col_widths_pct, meta_rows=meta_rows, pages=[],
    )

    slices: List[DocumentPageSlice] = []
    total_rows = len(row_heights)

    # When Qt application exists, measure exact per-slice fit against real QPrinter + QTextDocument layout
    if QApplication.instance() is not None and total_rows > 0:
        is_offscreen = str(os.environ.get("QT_QPA_PLATFORM") or "").strip().lower() == "offscreen"
        probe_printer = QPrinter(
            QPrinter.PrinterMode.ScreenResolution if is_offscreen else QPrinter.PrinterMode.HighResolution
        )
        configure_printer(probe_printer, paper_size=paper, orientation=orient)
        paint_rect = probe_printer.pageLayout().paintRectPixels(probe_printer.resolution())
        use_dev = (not is_offscreen) and paint_rect.width() > 50 and paint_rect.height() > 50
        if use_dev:
            dpi = max(72.0, float(probe_printer.resolution() or 300))
            footer_h = round(18.0 * (dpi / 72.0))
            body_w = float(paint_rect.width())
            body_h = max(120.0, float(paint_rect.height()) - footer_h) * 0.96
            paint_dev = probe_printer
        else:
            prect = probe_printer.pageRect(QPrinter.Unit.Point)
            body_w = max(120.0, float(prect.width()))
            body_h = max(120.0, float(prect.height()) - 18.0) * 0.96
            paint_dev = None

        is_en = str(spec.lang or "fa").strip().lower() == "en"
        font_family = "Segoe UI" if is_en else "B Nazanin"
        txt_dir = Qt.LeftToRight if is_en else Qt.RightToLeft

        cursor = 0
        page_idx = 0
        while cursor < total_rows:
            is_first = (page_idx == 0)
            # Fast binary search for max count in [1, remaining] that fits on 1 page without totals
            rem = total_rows - cursor
            lo, hi = 1, rem
            best = 1
            while lo <= hi:
                mid = (lo + hi) // 2
                cand = DocumentPageSlice(0, cursor, cursor + mid, is_first, False)
                if _single_slice_fits_one_page(
                    spec, base_plan, cand,
                    body_w=body_w, body_h=body_h, font_family=font_family,
                    txt_dir=txt_dir, paint_device=paint_dev,
                ):
                    best = mid
                    lo = mid + 1
                else:
                    hi = mid - 1
            end = cursor + best
            slices.append(DocumentPageSlice(page_idx, cursor, end, is_first, False))
            cursor = end
            page_idx += 1

        # Verify totals block fits on the last slice; shrink/split cleanly if not
        if totals_h_mm > 0 and slices:
            last = slices[-1]
            with_totals = DocumentPageSlice(0, last.row_start, last.row_end, last.include_header, True)
            if _single_slice_fits_one_page(
                spec, base_plan, with_totals,
                body_w=body_w, body_h=body_h, font_family=font_family,
                txt_dir=txt_dir, paint_device=paint_dev,
            ):
                last.include_totals = True
            else:
                # Try moving rows onto a final page with totals until both halves fit cleanly
                moved = False
                for trim in range(1, max(2, last.row_end - last.row_start)):
                    new_split = last.row_end - trim
                    if new_split <= last.row_start:
                        break
                    tail_cand = DocumentPageSlice(0, new_split, last.row_end, False, True)
                    if _single_slice_fits_one_page(
                        spec, base_plan, tail_cand,
                        body_w=body_w, body_h=body_h, font_family=font_family,
                        txt_dir=txt_dir, paint_device=paint_dev,
                    ):
                        old_end = last.row_end
                        last.row_end = new_split
                        slices.append(DocumentPageSlice(len(slices), new_split, old_end, False, True))
                        moved = True
                        break
                if not moved:
                    slices.append(DocumentPageSlice(len(slices), last.row_end, last.row_end, False, True))
        elif slices:
            slices[-1].include_totals = True

        base_plan.pages = slices
        return base_plan

    safe_h_mm = usable_h_mm * 0.90
    if total_rows == 0:
        if totals_h_mm > 0 and (header_h_mm + meta_h_mm + chart_h_mm + tbl_hdr_h_mm + totals_h_mm) > safe_h_mm:
            slices.append(DocumentPageSlice(0, 0, 0, True, False))
            slices.append(DocumentPageSlice(1, 0, 0, False, True))
        else:
            slices.append(DocumentPageSlice(0, 0, 0, True, True))
    else:
        cursor = 0
        page_idx = 0
        while cursor < total_rows:
            avail = safe_h_mm - (header_h_mm + meta_h_mm + chart_h_mm if page_idx == 0 else 0.0) - tbl_hdr_h_mm
            avail = max(18.0, avail)
            used = 0.0
            end = cursor
            while end < total_rows:
                rh = row_heights[end]
                if end > cursor and used + rh > avail:
                    break
                used += rh
                end += 1
            if end == total_rows and totals_h_mm > 0 and (used + totals_h_mm > avail):
                if end - cursor > 1:
                    end -= 1
            slices.append(DocumentPageSlice(page_idx, cursor, end, page_idx == 0, False))
            cursor = end
            page_idx += 1

        last = slices[-1]
        last_base_h = (header_h_mm + meta_h_mm + chart_h_mm if last.page_index == 0 else 0.0) + tbl_hdr_h_mm
        last_rows_h = sum(row_heights[last.row_start : last.row_end])
        if totals_h_mm > 0 and (last_base_h + last_rows_h + totals_h_mm > safe_h_mm):
            if last.row_end - last.row_start > 1:
                moved_row = last.row_end - 1
                last.row_end = moved_row
                slices.append(DocumentPageSlice(len(slices), moved_row, moved_row + 1, False, True))
            else:
                slices.append(DocumentPageSlice(len(slices), last.row_end, last.row_end, False, True))
        else:
            last.include_totals = True

    base_plan.pages = slices
    return base_plan


# ---------------------------------------------------------------------------
# Spec Builders for ALL 12 Store Sections
# ---------------------------------------------------------------------------

def build_sales_invoice_spec(
    records: Sequence[Dict[str, Any]],
    shop_info: Optional[Dict[str, Any]] = None,
) -> PrintDocumentSpec:
    """Customer-only concise Sales Invoice («فاکتور فروش»): zero internal cost, profit, batch, or tech jargon."""
    shop = shop_info or {}
    lang = "en" if str(shop.get("lang") or "fa").strip().lower() == "en" else "fa"
    is_en = (lang == "en")
    tz_name = str(shop.get("tz_name") or "Asia/Tehran")
    cal_mode = str(shop.get("calendar_mode") or "jalali")
    shop_name = str(shop.get("shop_name") or _pt("shop_default", lang)).strip()
    shop_phone = str(shop.get("phone") or "").strip()
    print_time = _fmt_int_locale(str(shop.get("print_time") or "-").strip(), lang=lang)
    toman = _pt("toman", lang)

    first = records[0] if records else {}
    inv_nos = list(dict.fromkeys(to_ascii_digits(str(r.get("invoice_number") or "").strip()) for r in records if str(r.get("invoice_number") or "").strip()))
    inv_display = (", " if is_en else "، ").join(inv_nos) if inv_nos else "-"
    customer = str(first.get("customer_name") or "").strip()
    cust_phone = str(first.get("customer_phone") or "").strip()
    seller_name = str(first.get("seller_name") or first.get("employee_name") or "").strip()
    raw_sale_dt = str(first.get("sale_datetime") or print_time or "-").strip()
    sale_dt = to_ascii_digits(raw_sale_dt) if is_en else to_persian_digits(raw_sale_dt)

    meta: List[Tuple[str, str]] = [
        ("Invoice No." if is_en else "شماره فاکتور", inv_display),
        ("Date & Time" if is_en else "تاریخ و ساعت", sale_dt),
        ("Buyer" if is_en else "خریدار", customer if customer and customer != "-" else "-"),
        ("Buyer Phone" if is_en else "تلفن خریدار", (_fmt_int_locale(cust_phone, lang=lang) if is_en else to_persian_digits(cust_phone)) if cust_phone and cust_phone != "-" else "-"),
        ("Seller" if is_en else "فروشنده", seller_name if seller_name and seller_name != "-" else "-"),
    ]

    rows: List[List[str]] = []
    grand_total = 0
    grand_discount = 0
    grand_markup = 0
    grand_paid_row = 0
    any_installment = False
    has_warranty = False
    clean_notes: List[str] = []
    inv_extra_seen: Dict[str, int] = {}
    inv_paid_seen: Dict[str, int] = {}
    inv_total_seen: Dict[str, int] = {}

    for r in records:
        w = str(r.get("warranty_text") or "").strip()
        if w and w not in ("ندارد", "-", "بدون گارانتی", "None", "No Warranty"):
            has_warranty = True

    headers = [_pt("row_num", lang), "Item Description" if is_en else "شرح کالا"]
    right_cols = {1}
    if has_warranty:
        headers.append("Warranty" if is_en else "گارانتی")
        widths = [7, 41, 16, 8, 14, 14]
    else:
        widths = [7, 51, 10, 16, 16]
    headers.extend([
        "Qty" if is_en else "تعداد",
        f"Unit Price ({toman})" if is_en else f"فی ({toman})",
        f"Line Total ({toman})" if is_en else f"مبلغ کل ({toman})",
    ])

    for idx, item in enumerate(records, 1):
        qty = int(item.get("qty") or 0)
        unit_price = int(item.get("actual_unit_price") or 0)
        disc = int(item.get("total_discount") or 0)
        mark = int(item.get("total_markup") or (int(item.get("price_Markup_unit") or 0) * max(1, qty)))
        line_total = int(item.get("total_amount") or 0)
        paid = int(item.get("paid_amount") or 0)
        inv_key = str(item.get("invoice_number") or f"__row_{idx}")
        hdr_mode = str(item.get("hdr_extra_cost_mode") or item.get("extra_cost_mode") or "").strip().lower()
        if (
            hdr_mode not in ("proportional", "equal")
            and item.get("hdr_extra_cost_total") is not None
            and int(item.get("hdr_extra_cost_total") or 0) > 0
            and inv_key not in inv_extra_seen
        ):
            inv_extra_seen[inv_key] = int(item.get("hdr_extra_cost_total") or 0)
        if item.get("hdr_paid_amount") is not None and inv_key not in inv_paid_seen:
            inv_paid_seen[inv_key] = int(item.get("hdr_paid_amount") or 0)
        if item.get("hdr_total_amount") is not None and inv_key not in inv_total_seen:
            inv_total_seen[inv_key] = int(item.get("hdr_total_amount") or 0)
        grand_total += line_total
        grand_discount += disc
        grand_markup += mark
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
        raw_title = str(item.get("product_title") or item.get("description") or ("Product" if is_en else "کالا")).strip()
        if not bm and "|" in raw_title:
            raw_title = raw_title.split("|", 1)[1].strip() or raw_title
        title = preserve_technical_digits(bm or raw_title, lang=lang)
        row = [_fmt_int_locale(idx, lang=lang), title]
        if has_warranty:
            w = str(item.get("warranty_text") or "").strip()
            w_val = w if w and w not in ("-", "ندارد", "بدون گارانتی") else _pt("none", lang)
            row.append(preserve_technical_digits(w_val, lang=lang))
        row.extend([
            _fmt_int_locale(qty, lang=lang),
            _fmt_int_locale(unit_price, lang=lang),
            _fmt_int_locale(line_total, lang=lang),
        ])
        rows.append(row)

        n = str(item.get("notes") or "").strip()
        if n and not _contains_forbidden_term(n):
            clean_notes.append(preserve_technical_digits(n, lang=lang))

    total_extra_hdr = sum(inv_extra_seen.values()) if inv_extra_seen else sum(int(r.get("extra_cost_share") or 0) for r in records)
    grand_paid = sum(inv_paid_seen.values()) if inv_paid_seen else grand_paid_row
    grand_payable = max(sum(inv_total_seen.values()), grand_total + total_extra_hdr) if inv_total_seen else (grand_total + total_extra_hdr)

    summary: List[Tuple[str, str]] = []
    if grand_discount > 0:
        summary.append(("Total Discount" if is_en else "تخفیف کل", f"{_fmt_int_locale(grand_discount, lang=lang)} {toman}"))
    if grand_markup > 0:
        summary.append(("Total Markup" if is_en else "تشدید کل", f"{_fmt_int_locale(grand_markup, lang=lang)} {toman}"))
    if total_extra_hdr > 0:
        summary.append(("Items Subtotal" if is_en else "جمع کل اقلام", f"{_fmt_int_locale(grand_total, lang=lang)} {toman}"))
        summary.append(("Invoice Ancillary Cost" if is_en else "هزینه جانبی فاکتور", f"{_fmt_int_locale(total_extra_hdr, lang=lang)} {toman}"))
    summary.append(("Net Payable" if is_en else "جمع کل قابل پرداخت", f"{_fmt_int_locale(grand_payable, lang=lang)} {toman}"))
    remaining = max(0, grand_payable - grand_paid)
    first_item = records[0] if records else {}
    sub_lbl = str(first_item.get("settlement_subtype") or "").strip()
    st_lbl = _settlement_domain.normalize_settlement_status_label(
        first_item.get("settlement_status") or "",
        first_item.get("payment_type") or "",
        grand_paid,
        grand_payable,
    )
    is_chk = (
        sub_lbl == "تسویه چکی"
        or str(first_item.get("payment_type") or "").strip().lower() == "check"
    )
    chk_due = str(first_item.get("check_due_date") or "").strip()
    chk_st = str(first_item.get("check_status") or "").strip()
    chk_st_fa = {"pending": "در انتظار وصول", "cleared": "وصول شده", "bounced": "برگشتی"}.get(chk_st, "")
    overpaid_credit = max(0, grand_paid - grand_payable)
    if overpaid_credit > 0:
        summary.append(("Credit / Receivable" if is_en else "طلب / بستانکاری", f"{_fmt_int_locale(overpaid_credit, lang=lang)} {toman}"))

    def _tr_val(s: str) -> str:
        return _i18n.translate_ui_text(s, "en") if is_en else s

    if is_chk:
        chk_parts = [_tr_val(sub_lbl or ("تسویه ناقص (چکی)" if remaining > 0 else "تسویه چکی"))]
        if chk_due:
            due_disp = to_ascii_digits(chk_due) if is_en else to_persian_digits(chk_due)
            chk_parts.append(f"Due: {due_disp}" if is_en else f"سررسید: {due_disp}")
        if chk_st_fa:
            chk_parts.append(_tr_val(chk_st_fa))
        summary.append(("Payment Method" if is_en else "نحوه پرداخت", " — ".join(chk_parts)))
        summary.append(("Paid Amount" if is_en else "مبلغ پرداخت‌شده", f"{_fmt_int_locale(grand_paid, lang=lang)} {toman}"))
        if remaining > 0:
            summary.append(("Remaining Debt" if is_en else "مانده بدهی", f"{_fmt_int_locale(remaining, lang=lang)} {toman}"))
    elif any_installment:
        summary.append(("Payment Method" if is_en else "نحوه پرداخت", _tr_val(sub_lbl or "تسویه ناقص (اقساطی)")))
        summary.append(("Paid / Down Payment" if is_en else "مبلغ پرداخت‌شده / پیش‌پرداخت", f"{_fmt_int_locale(grand_paid, lang=lang)} {toman}"))
        summary.append(("Remaining Debt" if is_en else "مانده بدهی", f"{_fmt_int_locale(remaining, lang=lang)} {toman}"))
    elif remaining > 0 and st_lbl != _settlement_domain.PROGRESS_SETTLED:
        summary.append(("Payment Status" if is_en else "وضعیت پرداخت", _tr_val(sub_lbl or st_lbl)))
        summary.append(("Paid Amount" if is_en else "مبلغ پرداخت‌شده", f"{_fmt_int_locale(grand_paid, lang=lang)} {toman}"))
        summary.append(("Remaining Debt" if is_en else "مانده بدهی", f"{_fmt_int_locale(remaining, lang=lang)} {toman}"))
    else:
        summary.append(("Payment Status" if is_en else "وضعیت پرداخت", _tr_val(sub_lbl or "تسویه نقدی")))
        summary.append(("Paid Amount" if is_en else "مبلغ پرداخت‌شده", f"{_fmt_int_locale(grand_paid, lang=lang)} {toman}"))

    rec_paper, rec_orient = recommend_page_geometry("sales", headers)
    return PrintDocumentSpec(
        section_key="sales",
        title="Sales Invoice" if is_en else "فاکتور فروش",
        shop_name=shop_name,
        shop_phone=to_ascii_digits(shop_phone) if is_en else to_persian_digits(shop_phone),
        print_time=print_time,
        meta_pairs=meta,
        headers=headers,
        rows=rows,
        right_align_cols=right_cols,
        col_widths_pct=widths,
        summary_pairs=summary,
        notes=" | ".join(dict.fromkeys(clean_notes)),
        signatures=("Seller Stamp & Signature", "Buyer Signature") if is_en else ("مهر و امضای فروشنده", "امضای خریدار"),
        customer_privacy_strict=True,
        calendar_mode=cal_mode,
        lang=lang,
        recommended_paper=rec_paper,
        recommended_orientation=rec_orient,
        tz_name=tz_name,
    )


def build_proforma_invoice_spec(
    records: Sequence[Dict[str, Any]],
    shop_info: Optional[Dict[str, Any]] = None,
) -> PrintDocumentSpec:
    """Customer-only Proforma Invoice («پیش‌فاکتور فروش»): displays ONLY brand + model without cost/profit."""
    shop = shop_info or {}
    lang = "en" if str(shop.get("lang") or "fa").strip().lower() == "en" else "fa"
    is_en = (lang == "en")
    tz_name = str(shop.get("tz_name") or "Asia/Tehran")
    cal_mode = str(shop.get("calendar_mode") or "jalali")
    shop_name = str(shop.get("shop_name") or _pt("shop_default", lang)).strip()
    shop_phone = str(shop.get("phone") or "").strip()
    print_time = _fmt_int_locale(str(shop.get("print_time") or "-").strip(), lang=lang)
    toman = _pt("toman", lang)

    first = records[0] if records else {}
    pf_nos = list(dict.fromkeys(to_ascii_digits(str(r.get("proforma_number") or "").strip()) for r in records if str(r.get("proforma_number") or "").strip()))
    pf_display = (", " if is_en else "، ").join(pf_nos) if pf_nos else "-"
    customer = str(first.get("customer_name") or "").strip()
    cust_phone = str(first.get("customer_phone") or "").strip()
    seller_name = str(first.get("seller_name") or first.get("employee_name") or "").strip()
    raw_pf_dt = str(first.get("proforma_datetime") or print_time or "-").strip()
    pf_dt = to_ascii_digits(raw_pf_dt) if is_en else to_persian_digits(raw_pf_dt)
    raw_valid = str(first.get("valid_until") or "").strip()
    valid_until = to_ascii_digits(raw_valid) if is_en else to_persian_digits(raw_valid)

    meta: List[Tuple[str, str]] = [
        ("Proforma No." if is_en else "شماره پیش‌فاکتور", pf_display),
        ("Issue Date" if is_en else "تاریخ صدور", pf_dt),
        ("Valid Until" if is_en else "تاریخ اعتبار", valid_until if valid_until and valid_until != "-" else "-"),
        ("Buyer" if is_en else "خریدار", customer if customer and customer != "-" else "-"),
        ("Buyer Phone" if is_en else "تلفن خریدار", (_fmt_int_locale(cust_phone, lang=lang) if is_en else to_persian_digits(cust_phone)) if cust_phone and cust_phone != "-" else "-"),
        ("Seller" if is_en else "فروشنده", seller_name if seller_name and seller_name != "-" else "-"),
    ]

    headers = [
        _pt("row_num", lang),
        "Item Description" if is_en else "شرح کالا",
        "Qty" if is_en else "تعداد",
        f"Unit Price ({toman})" if is_en else f"فی ({toman})",
        f"Line Total ({toman})" if is_en else f"مبلغ کل ({toman})",
    ]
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
        pf_mode = str(item.get("hdr_extra_cost_mode") or item.get("extra_cost_mode") or "").strip().lower()
        if pf_mode not in ("proportional", "equal") and item.get("hdr_extra_cost_total") is not None and pf_key not in pf_extra_seen:
            pf_extra_seen[pf_key] = int(item.get("hdr_extra_cost_total") or 0)
        bm = " ".join(
            v for v in (str(item.get("brand") or "").strip(), str(item.get("model") or "").strip())
            if v
        )
        raw_title = str(item.get("product_title") or item.get("description") or ("Product" if is_en else "کالا")).strip()
        if not bm and "|" in raw_title:
            raw_title = raw_title.split("|", 1)[1].strip() or raw_title
        title = preserve_technical_digits(bm or raw_title, lang=lang)
        rows.append([
            _fmt_int_locale(idx, lang=lang),
            title,
            _fmt_int_locale(qty, lang=lang),
            _fmt_int_locale(unit_price, lang=lang),
            _fmt_int_locale(line_total, lang=lang),
        ])
        n = str(item.get("notes") or "").strip()
        if n and not _contains_forbidden_term(n):
            clean_notes.append(preserve_technical_digits(n, lang=lang))

    pf_extra = sum(pf_extra_seen.values())
    pf_grand_total = grand_total + pf_extra
    summary = [
        ("Line Count" if is_en else "تعداد ردیف", _fmt_int_locale(len(rows), lang=lang)),
    ]
    if pf_extra > 0:
        summary.append(("Items Subtotal" if is_en else "جمع کل اقلام", f"{_fmt_int_locale(grand_total, lang=lang)} {toman}"))
        summary.append(("Proforma Ancillary Cost" if is_en else "هزینه جانبی پیش‌فاکتور", f"{_fmt_int_locale(pf_extra, lang=lang)} {toman}"))
    summary.append(("Proforma Grand Total" if is_en else "جمع کل پیش‌فاکتور", f"{_fmt_int_locale(pf_grand_total, lang=lang)} {toman}"))
    rec_paper, rec_orient = recommend_page_geometry("proformas", headers)
    return PrintDocumentSpec(
        section_key="proformas",
        title="Sales Proforma Invoice" if is_en else "پیش‌فاکتور فروش",
        shop_name=shop_name,
        shop_phone=to_ascii_digits(shop_phone) if is_en else to_persian_digits(shop_phone),
        print_time=print_time,
        meta_pairs=meta,
        headers=headers,
        rows=rows,
        right_align_cols={1},
        col_widths_pct=widths,
        summary_pairs=summary,
        notes=" | ".join(dict.fromkeys(clean_notes)),
        signatures=("Seller Stamp & Signature", "Buyer Approval") if is_en else ("مهر و امضای فروشنده", "تأیید خریدار"),
        customer_privacy_strict=True,
        calendar_mode=cal_mode,
        lang=lang,
        recommended_paper=rec_paper,
        recommended_orientation=rec_orient,
        tz_name=tz_name,
    )


def build_purchase_voucher_spec(
    records: Sequence[Dict[str, Any]],
    shop_info: Optional[Dict[str, Any]] = None,
) -> PrintDocumentSpec:
    """Clean B&W Purchase / Stock-In Receipt («رسید خرید و ثبت محموله»)."""
    shop = shop_info or {}
    lang = "en" if str(shop.get("lang") or "fa").strip().lower() == "en" else "fa"
    is_en = (lang == "en")
    tz_name = str(shop.get("tz_name") or "Asia/Tehran")
    cal_mode = str(shop.get("calendar_mode") or "jalali")
    shop_name = str(shop.get("shop_name") or _pt("shop_default", lang)).strip()
    print_time = _fmt_int_locale(str(shop.get("print_time") or "-").strip(), lang=lang)
    toman = _pt("toman", lang)

    suppliers = list(dict.fromkeys(str(r.get("supplier_name") or "").strip() for r in records if str(r.get("supplier_name") or "").strip() not in ("", "-")))
    single_supplier = len(suppliers) == 1

    if single_supplier:
        headers = [
            _pt("row_num", lang),
            "Purchase Inv." if is_en else "شناسه فاکتور خرید",
            "Supplier Inv." if is_en else "شناسه فاکتور تأمین‌کننده",
            "Purchase Date" if is_en else "تاریخ و ساعت",
            "Product" if is_en else "کالا",
            "Qty" if is_en else "تعداد",
            "Unit Cost" if is_en else "قیمت خرید واحد",
            f"Total ({toman})" if is_en else f"جمع کل ({toman})",
        ]
        widths = [6, 13, 14, 13, 24, 7, 11, 12]
    else:
        headers = [
            _pt("row_num", lang),
            "Purchase Inv." if is_en else "شناسه فاکتور خرید",
            "Supplier Inv." if is_en else "شناسه فاکتور تأمین‌کننده",
            "Purchase Date" if is_en else "تاریخ و ساعت",
            "Supplier" if is_en else "تأمین‌کننده",
            "Product" if is_en else "کالا",
            "Qty" if is_en else "تعداد",
            "Unit Cost" if is_en else "قیمت خرید واحد",
            f"Total ({toman})" if is_en else f"جمع کل ({toman})",
        ]
        widths = [5, 11, 12, 12, 13, 19, 7, 10, 11]

    rows: List[List[str]] = []
    grand_total = 0
    grand_paid_row = 0
    inv_sep_extra: Dict[str, int] = {}
    inv_paid_seen: Dict[str, int] = {}
    inv_total_seen: Dict[str, int] = {}
    for idx, rec in enumerate(records, 1):
        tot = int(rec.get("total_bill") or 0)
        paid = int(rec.get("paid_amount") or 0)
        inv_key = to_ascii_digits(str(rec.get("purchase_invoice_code") or rec.get("batch_code") or rec.get("invoice_number") or f"__b_{idx}"))
        if str(rec.get("hdr_extra_cost_mode") or "") == "separate" and rec.get("hdr_extra_cost_total") is not None:
            inv_sep_extra.setdefault(inv_key, int(rec.get("hdr_extra_cost_total") or 0))
        if rec.get("hdr_paid_amount") is not None:
            inv_paid_seen.setdefault(inv_key, int(rec.get("hdr_paid_amount") or 0))
        if rec.get("hdr_total_amount") is not None:
            inv_total_seen.setdefault(inv_key, int(rec.get("hdr_total_amount") or 0))
        grand_total += tot
        grand_paid_row += paid
        pdate = str(rec.get("purchase_date") or "-")
        pdate_loc = to_ascii_digits(pdate) if is_en else to_persian_digits(pdate)
        row_cells = [
            _fmt_int_locale(idx, lang=lang),
            to_ascii_digits(str(rec.get("purchase_invoice_code") or rec.get("batch_code") or "-")),
            to_ascii_digits(str(rec.get("invoice_number") or "-")),
            pdate_loc,
        ]
        if not single_supplier:
            row_cells.append(str(rec.get("supplier_name") or "-"))
        row_cells.extend([
            preserve_technical_digits(str(rec.get("product_title") or "-"), lang=lang),
            _fmt_int_locale(rec.get("initial_qty"), lang=lang),
            _fmt_int_locale(rec.get("unit_purchase_price"), lang=lang),
            _fmt_int_locale(tot, lang=lang),
        ])
        rows.append(row_cells)

    sep_extra = sum(inv_sep_extra.values())
    grand_payable = max(sum(inv_total_seen.values()), grand_total + sep_extra) if inv_total_seen else (grand_total + sep_extra)
    grand_paid = sum(inv_paid_seen.values()) if inv_paid_seen else grand_paid_row
    grand_rem = max(0, grand_payable - grand_paid)
    grand_overpaid = max(0, grand_paid - grand_payable)
    summary_pairs = []
    if sep_extra > 0:
        summary_pairs.append(("Batches Subtotal" if is_en else "جمع اقلام محموله", f"{_fmt_int_locale(grand_total, lang=lang)} {toman}"))
        summary_pairs.append(("Purchase Ancillary Cost" if is_en else "هزینه جانبی فاکتور خرید", f"{_fmt_int_locale(sep_extra, lang=lang)} {toman}"))
    summary_pairs.extend([
        ("Purchase Invoices Total" if is_en else "جمع کل فاکتورهای خرید", f"{_fmt_int_locale(grand_payable, lang=lang)} {toman}"),
        ("Total Paid" if is_en else "جمع پرداخت‌شده", f"{_fmt_int_locale(grand_paid, lang=lang)} {toman}"),
        ("Supplier Payable Balance" if is_en else "مانده بدهی به تأمین‌کننده", f"{_fmt_int_locale(grand_rem, lang=lang)} {toman}"),
    ])
    if grand_overpaid > 0:
        summary_pairs.append(("Supplier Credit" if is_en else "طلب از تأمین‌کننده", f"{_fmt_int_locale(grand_overpaid, lang=lang)} {toman}"))
    first_b = records[0] if records else {}
    b_sub = str(first_b.get("settlement_subtype") or "").strip()
    b_st = _settlement_domain.normalize_settlement_status_label(first_b.get("settlement_status") or _settlement_domain.PROGRESS_SETTLED)
    chk_notes = [
        f"{_i18n.translate_ui_text(str(rec.get('settlement_subtype')), lang) if is_en else str(rec.get('settlement_subtype'))} ({'Due' if is_en else 'سررسید'}: {to_ascii_digits(rec.get('check_due_date') or '-') if is_en else to_persian_digits(rec.get('check_due_date') or '-')})"
        for rec in records
        if str(rec.get("settlement_subtype") or "") == "تسویه چکی"
    ]
    if chk_notes:
        summary_pairs.append(("Settlement Details" if is_en else "جزئیات تسویه", chk_notes[0]))
    elif b_sub or b_st:
        val_txt = _i18n.translate_ui_text(b_sub or b_st, "en") if is_en else (b_sub or b_st)
        summary_pairs.append(("Settlement Method" if is_en else "نحوه تسویه", val_txt))

    meta_pairs = [("Items Count" if is_en else "تعداد اقلام", _fmt_int_locale(len(records), lang=lang))]
    if single_supplier:
        meta_pairs.append(("Supplier" if is_en else "تأمین‌کننده", suppliers[0]))
    meta_pairs.append((_pt("print_date", lang), print_time))

    rec_paper, rec_orient = recommend_page_geometry("batches", headers)
    return PrintDocumentSpec(
        section_key="batches",
        title="Purchase & Batch Voucher" if is_en else "رسید خرید و ثبت محموله",
        shop_name=shop_name,
        print_time=print_time,
        meta_pairs=meta_pairs,
        headers=headers,
        rows=rows,
        right_align_cols={3 if single_supplier else 5},
        col_widths_pct=widths,
        summary_pairs=summary_pairs,
        signatures=("Warehouse / Buyer Signature", "Manager Approval") if is_en else ("امضای انباردار / خریدار", "تأیید مدیریت"),
        calendar_mode=cal_mode,
        lang=lang,
        recommended_paper=rec_paper,
        recommended_orientation=rec_orient,
        tz_name=tz_name,
    )


def build_service_or_upgrade_spec(
    kind: str,
    records: Sequence[Dict[str, Any]],
    shop_info: Optional[Dict[str, Any]] = None,
) -> PrintDocumentSpec:
    """Customer-safe B&W Service Receipt («فاکتور خدمات فنی») or Hardware Upgrade Receipt («رسید ارتقای کالا»)."""
    shop = shop_info or {}
    lang = "en" if str(shop.get("lang") or "fa").strip().lower() == "en" else "fa"
    is_en = (lang == "en")
    tz_name = str(shop.get("tz_name") or "Asia/Tehran")
    cal_mode = str(shop.get("calendar_mode") or "jalali")
    shop_name = str(shop.get("shop_name") or _pt("shop_default", lang)).strip()
    print_time = _fmt_int_locale(str(shop.get("print_time") or "-").strip(), lang=lang)
    toman = _pt("toman", lang)

    if kind == "upgrades":
        headers = [
            _pt("row_num", lang),
            "Date" if is_en else "تاریخ",
            "Item / Upgrade Description" if is_en else "شرح کالا / ارتقا",
            "New Specifications" if is_en else "جزئیات جدید",
            "Qty" if is_en else "تعداد",
            f"Amount ({toman})" if is_en else f"مبلغ ({toman})",
        ]
        rows = []
        tot = 0
        for idx, rec in enumerate(records, 1):
            qty = int(rec.get("target_qty") or 1)
            unit_add = int(rec.get("added_cost_unit") or 0)
            line_tot = qty * unit_add
            tot += line_tot
            desc = preserve_technical_digits(str(rec.get("part_desc") or ("Hardware Upgrade" if is_en else "ارتقای سخت‌افزاری")).strip(), lang=lang)
            new_sp = preserve_technical_digits(str(rec.get("new_specs") or "-"), lang=lang)
            u_dt = str(rec.get("upgrade_date") or "-")
            rows.append([
                _fmt_int_locale(idx, lang=lang),
                to_ascii_digits(u_dt) if is_en else to_persian_digits(u_dt),
                desc,
                new_sp,
                _fmt_int_locale(qty, lang=lang),
                _fmt_int_locale(line_tot, lang=lang),
            ])
        rec_paper, rec_orient = recommend_page_geometry("upgrades", headers)
        return PrintDocumentSpec(
            section_key="upgrades",
            title="Hardware Upgrade Receipt" if is_en else "رسید ارتقای کالا",
            shop_name=shop_name,
            print_time=print_time,
            meta_pairs=[
                ("Items Count" if is_en else "تعداد اقلام", _fmt_int_locale(len(records), lang=lang)),
                (_pt("print_date", lang), print_time),
            ],
            headers=headers,
            rows=rows,
            right_align_cols={2, 3},
            col_widths_pct=[7, 15, 28, 28, 8, 14],
            summary_pairs=[("Total Upgrade Amount" if is_en else "جمع کل مبلغ ارتقا", f"{_fmt_int_locale(tot, lang=lang)} {toman}")],
            signatures=("Technician Signature", "Customer Signature") if is_en else ("امضای کارشناس فنی", "امضای مشتری"),
            customer_privacy_strict=True,
            calendar_mode=cal_mode,
            lang=lang,
            recommended_paper=rec_paper,
            recommended_orientation=rec_orient,
            tz_name=tz_name,
        )

    headers = [
        _pt("row_num", lang),
        "Invoice No." if is_en else "شماره فاکتور",
        "Date" if is_en else "تاریخ",
        "Service Performed" if is_en else "خدمت انجام‌شده",
        "Status" if is_en else "وضعیت",
        f"Amount ({toman})" if is_en else f"مبلغ ({toman})",
    ]
    rows = []
    tot_fee = 0
    tot_paid_row = 0
    inv_hdr_extra: Dict[str, int] = {}
    inv_row_extra: Dict[str, int] = {}
    inv_paid_seen: Dict[str, int] = {}
    inv_total_seen: Dict[str, int] = {}
    first = records[0] if records else {}
    cust = str(first.get("customer_name") or "").strip()
    cust_phone = str(first.get("customer_phone") or "").strip()
    tech_name = str(first.get("technician_name") or first.get("seller_name") or "").strip()
    meta = [
        ("Rows" if is_en else "تعداد ردیف", _fmt_int_locale(len(records), lang=lang)),
        ("Customer" if is_en else "نام مشتری", cust if cust and cust != "-" else "-"),
        ("Customer Phone" if is_en else "تلفن مشتری", (_fmt_int_locale(cust_phone, lang=lang) if is_en else to_persian_digits(cust_phone)) if cust_phone and cust_phone != "-" else "-"),
        ("Technician" if is_en else "مسئول", tech_name if tech_name and tech_name != "-" else "-"),
        (_pt("print_date", lang), print_time),
    ]
    for idx, rec in enumerate(records, 1):
        qty = max(1, int(rec.get("qty") or 1))
        fee = int(rec.get("service_fee") or 0)
        paid = int(rec.get("paid_amount") or 0)
        inv_key = to_ascii_digits(str(rec.get("invoice_number") or f"__sr_{idx}"))
        srv_mode = str(rec.get("hdr_extra_cost_mode") or rec.get("extra_cost_mode") or "").strip().lower()
        if srv_mode not in ("proportional", "equal") and rec.get("hdr_extra_cost_total") is not None and int(rec.get("hdr_extra_cost_total") or 0) > 0:
            inv_hdr_extra.setdefault(inv_key, int(rec.get("hdr_extra_cost_total") or 0))
        elif srv_mode not in ("proportional", "equal"):
            inv_row_extra[inv_key] = inv_row_extra.get(inv_key, 0) + int(rec.get("extra_cost_share") or rec.get("side_cost") or 0)
        if rec.get("hdr_paid_amount") is not None:
            inv_paid_seen.setdefault(inv_key, int(rec.get("hdr_paid_amount") or 0))
        if rec.get("hdr_total_amount") is not None:
            inv_total_seen.setdefault(inv_key, int(rec.get("hdr_total_amount") or 0))
        tot_fee += fee
        tot_paid_row += paid
        sname = preserve_technical_digits(str(rec.get("service_name") or "-"), lang=lang)
        desc = str(rec.get("description") or "").strip()
        if desc and _contains_forbidden_term(desc):
            desc = ""
        service_txt = f"{sname} — {preserve_technical_digits(desc, lang=lang)}" if desc and desc != "-" else sname
        if qty > 1:
            service_txt = f"{service_txt} (x{_fmt_int_locale(qty, lang=lang)})"
        srv_st_lbl = _settlement_domain.normalize_settlement_status_label(str(rec.get("settlement_status") or _settlement_domain.PROGRESS_SETTLED))
        if is_en:
            srv_st_lbl = _i18n.translate_ui_text(srv_st_lbl, "en")
        sdt = str(rec.get("service_datetime") or "-")
        rows.append([
            _fmt_int_locale(idx, lang=lang),
            inv_key,
            to_ascii_digits(sdt) if is_en else to_persian_digits(sdt),
            service_txt,
            srv_st_lbl,
            _fmt_int_locale(fee, lang=lang),
        ])
    sep_extra = sum(inv_hdr_extra.values()) + sum(v for k, v in inv_row_extra.items() if k not in inv_hdr_extra)
    tot_payable = max(sum(inv_total_seen.values()), tot_fee + sep_extra) if inv_total_seen else (tot_fee + sep_extra)
    tot_paid = sum(inv_paid_seen.values()) if inv_paid_seen else tot_paid_row
    rem = max(0, tot_payable - tot_paid)
    overpaid_srv = max(0, tot_paid - tot_payable)
    summary = []
    if sep_extra > 0:
        summary.append(("Services Subtotal" if is_en else "جمع خدمات", f"{_fmt_int_locale(tot_fee, lang=lang)} {toman}"))
        summary.append(("Invoice Ancillary Cost" if is_en else "هزینه جانبی فاکتور", f"{_fmt_int_locale(sep_extra, lang=lang)} {toman}"))
    summary.append(("Total Service Charge" if is_en else "جمع کل هزینه خدمات", f"{_fmt_int_locale(tot_payable, lang=lang)} {toman}"))
    srv_sub = str(first.get("settlement_subtype") or "").strip()
    srv_st = _settlement_domain.normalize_settlement_status_label(
        first.get("settlement_status") or "",
        first.get("payment_type") or "",
        tot_paid,
        tot_payable,
    )
    if overpaid_srv > 0:
        summary.append(("Credit / Receivable" if is_en else "طلب / بستانکاری", f"{_fmt_int_locale(overpaid_srv, lang=lang)} {toman}"))
    if srv_sub == "تسویه چکی":
        chk_due = str(first.get("check_due_date") or "").strip()
        due_disp = to_ascii_digits(chk_due) if is_en else to_persian_digits(chk_due)
        lbl_chk = ("Check Settlement" if is_en else "تسویه چکی")
        summary.append(("Payment Method" if is_en else "نحوه پرداخت", f"{lbl_chk} ({'Due' if is_en else 'سررسید'}: {due_disp})" if chk_due else lbl_chk))
    elif srv_sub or srv_st:
        val_txt = _i18n.translate_ui_text(srv_sub or srv_st, "en") if is_en else (srv_sub or srv_st)
        summary.append(("Settlement Method" if is_en else "نحوه تسویه", val_txt))
    summary.append(("Paid Amount" if is_en else "مبلغ پرداخت‌شده", f"{_fmt_int_locale(tot_paid, lang=lang)} {toman}"))
    if rem > 0:
        summary.append(("Remaining Balance" if is_en else "مانده حساب", f"{_fmt_int_locale(rem, lang=lang)} {toman}"))

    rec_paper, rec_orient = recommend_page_geometry("service_records", headers)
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
        calendar_mode=cal_mode,
        lang=lang,
        recommended_paper=rec_paper,
        recommended_orientation=rec_orient,
        tz_name=tz_name,
    )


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
    lang = "en" if str(shop.get("lang") or "fa").strip().lower() == "en" else "fa"
    is_en = (lang == "en")
    tz_name = str(shop.get("tz_name") or "Asia/Tehran")
    cal_mode = str(shop.get("calendar_mode") or "jalali")
    allow_profit = bool(shop.get("allow_profit", True))
    shop_name = str(shop.get("shop_name") or _pt("shop_default", lang)).strip()
    print_time = _fmt_int_locale(str(shop.get("print_time") or "-").strip(), lang=lang)
    toman = _pt("toman", lang)

    # Support headers whether already translated to EN (via active table widget) or Persian canonical
    col_map: Dict[str, int] = {}
    for i, h in enumerate(raw_headers):
        hs = str(h or "").strip()
        col_map[hs] = i
        if is_en:
            col_map[_i18n.translate_ui_text(hs, "fa")] = i

    def _get(row: Sequence[str], *candidates: str, default: str = "-") -> str:
        for c in candidates:
            idx_c = col_map.get(c)
            if idx_c is None and is_en:
                idx_c = col_map.get(_i18n.translate_ui_text(c, "en"))
            if idx_c is not None and idx_c < len(row):
                val = str(row[idx_c] or "").strip()
                if val:
                    return val
        return default

    def _to_int(val: str) -> int:
        clean = to_ascii_digits(val).replace(",", "").replace("+", "").strip()
        try:
            return int(clean)
        except ValueError:
            return 0

    def _loc_val(val: Any) -> str:
        txt = preserve_technical_digits("" if val is None else str(val), lang=lang)
        return _i18n.translate_ui_text(txt, "en") if is_en else txt

    if section_key == "dashboard_low":
        headers = [
            _pt("row_num", lang),
            "Product Specs" if is_en else "نام کالا",
            "Category / Batch" if is_en else "دسته‌بندی / محموله",
            "Current Stock" if is_en else "موجودی فعلی",
            "Min Stock" if is_en else "حداقل موجودی",
            "Deficit" if is_en else "کسری",
        ]
        rows = []
        for idx, r in enumerate(raw_rows, 1):
            cur = _to_int(_get(r, "موجودی فعلی", default="0"))
            mn = _to_int(_get(r, "حداقل موجودی", default="0"))
            deficit = max(0, mn - cur)
            rows.append([
                _fmt_int_locale(idx, lang=lang),
                preserve_technical_digits(_get(r, "مشخصات کالا"), lang=lang),
                to_ascii_digits(_get(r, "کد کالا", "محموله")),
                _fmt_int_locale(cur, lang=lang),
                _fmt_int_locale(mn, lang=lang),
                _fmt_int_locale(deficit, lang=lang),
            ])
        rec_p, rec_o = recommend_page_geometry(section_key, headers)
        return PrintDocumentSpec(
            section_key=section_key,
            title="Low Stock Alert Report" if is_en else "گزارش هشدار موجودی",
            shop_name=shop_name,
            print_time=print_time,
            meta_pairs=[("Items Needing Restock" if is_en else "تعداد کالاهای نیازمند تأمین", _fmt_int_locale(len(rows), lang=lang)), (_pt("print_date", lang), print_time)],
            headers=headers,
            rows=rows,
            right_align_cols={1, 2},
            col_widths_pct=[7, 35, 22, 12, 12, 12],
            calendar_mode=cal_mode,
            lang=lang,
            recommended_paper=rec_p,
            recommended_orientation=rec_o,
            tz_name=tz_name,
        )

    if section_key == "dashboard_employees":
        if allow_profit:
            headers = [
                _pt("row_num", lang), "Seller Name" if is_en else "نام فروشنده",
                "Sales Count" if is_en else "تعداد فروش",
                f"Total Sales ({toman})" if is_en else f"مبلغ کل فروش ({toman})",
                "Discount" if is_en else "تخفیف",
                f"Profit ({toman})" if is_en else f"سود ({toman})",
            ]
            widths = [7, 29, 13, 21, 14, 16]
        else:
            headers = [
                _pt("row_num", lang), "Seller Name" if is_en else "نام فروشنده",
                "Sales Count" if is_en else "تعداد فروش",
                f"Total Sales ({toman})" if is_en else f"مبلغ کل فروش ({toman})",
                "Discount" if is_en else "تخفیف",
            ]
            widths = [8, 34, 16, 24, 18]
        rows = []
        tot_cnt = 0
        tot_sales = 0
        for idx, r in enumerate(raw_rows, 1):
            cnt = _to_int(_get(r, "تعداد فروش", default="0"))
            sal = _to_int(_get(r, "مبلغ کل فروش (تومان)", default="0"))
            tot_cnt += cnt
            tot_sales += sal
            row_vals = [
                _fmt_int_locale(idx, lang=lang),
                _get(r, "نام فروشنده"),
                _fmt_int_locale(cnt, lang=lang),
                _fmt_int_locale(sal, lang=lang),
                _fmt_int_locale(_get(r, "تخفیف داده شده", default="0"), lang=lang),
            ]
            if allow_profit:
                row_vals.append(_fmt_int_locale(_get(r, "سود حاصل از فروش", default="0"), lang=lang))
            rows.append(row_vals)
        rec_p, rec_o = recommend_page_geometry(section_key, headers)
        return PrintDocumentSpec(
            section_key=section_key,
            title="Seller Performance Report" if is_en else "گزارش عملکرد فروشندگان",
            shop_name=shop_name,
            print_time=print_time,
            meta_pairs=[("Sellers Count" if is_en else "تعداد فروشندگان", _fmt_int_locale(len(rows), lang=lang)), (_pt("print_date", lang), print_time)],
            headers=headers,
            rows=rows,
            right_align_cols={1},
            col_widths_pct=widths,
            summary_pairs=[
                ("Total Sales Qty" if is_en else "مجموع تعداد فروش", f"{_fmt_int_locale(tot_cnt, lang=lang)} {_pt('qty_unit', lang)}"),
                ("Total Sales Amount" if is_en else "جمع کل فروش", f"{_fmt_int_locale(tot_sales, lang=lang)} {toman}"),
            ],
            calendar_mode=cal_mode,
            lang=lang,
            recommended_paper=rec_p,
            recommended_orientation=rec_o,
            tz_name=tz_name,
        )

    if section_key == "products":
        headers = [
            _pt("row_num", lang), "Product Code" if is_en else "کد کالا",
            "Product Title" if is_en else "عنوان کالا",
            "Category / Subcategory" if is_en else "دسته‌بندی / زیرمجموعه",
            "Total Stock" if is_en else "موجودی کل",
            "Sold Qty" if is_en else "تعداد فروش",
            "Status" if is_en else "وضعیت",
        ]
        rows = []
        for idx, r in enumerate(raw_rows, 1):
            brand_model = preserve_technical_digits(" ".join(x for x in (_get(r, "برند", default=""), _get(r, "مدل", default="")) if x).strip() or "-", lang=lang)
            cat_sub = " / ".join(x for x in (_get(r, "دسته‌بندی", default=""), _get(r, "زیرمجموعه", default="")) if x).strip(" /") or "-"
            rows.append([
                _fmt_int_locale(idx, lang=lang),
                to_ascii_digits(_get(r, "کد کالا")),
                brand_model,
                cat_sub,
                _fmt_int_locale(_get(r, "موجودی کل", default="0"), lang=lang),
                _fmt_int_locale(_get(r, "تعداد فروش", default="0"), lang=lang),
                _loc_val(_get(r, "وضعیت موجودی")),
            ])
        rec_p, rec_o = recommend_page_geometry(section_key, headers)
        return PrintDocumentSpec(
            section_key=section_key,
            title="Products & Inventory List" if is_en else "فهرست و موجودی کالاها",
            shop_name=shop_name,
            print_time=print_time,
            meta_pairs=[("Products Count" if is_en else "تعداد کالاها", _fmt_int_locale(len(rows), lang=lang)), (_pt("print_date", lang), print_time)],
            headers=headers,
            rows=rows,
            right_align_cols={2, 3},
            col_widths_pct=[7, 11, 25, 25, 10, 10, 12],
            calendar_mode=cal_mode,
            lang=lang,
            recommended_paper=rec_p,
            recommended_orientation=rec_o,
            tz_name=tz_name,
        )

    if section_key == "suppliers":
        headers = [
            _pt("row_num", lang), "Supplier Name" if is_en else "نام تأمین‌کننده",
            "Phone" if is_en else "تلفن تماس",
            "Batches" if is_en else "تعداد محموله",
            f"Total Purchases ({toman})" if is_en else f"جمع خرید ({toman})",
            "Paid" if is_en else "پرداخت‌شده",
            "Remaining Debt" if is_en else "مانده بدهی",
        ]
        rows = []
        tot_debt = 0
        for idx, r in enumerate(raw_rows, 1):
            debt = _to_int(_get(r, "مانده بدهی به تأمین‌کننده (تومان)", default="0"))
            tot_debt += debt
            rows.append([
                _fmt_int_locale(idx, lang=lang),
                _get(r, "نام تأمین‌کننده"),
                _fmt_int_locale(_get(r, "تلفن تماس"), lang=lang),
                _fmt_int_locale(_get(r, "تعداد فاکتورهای خرید", "تعداد محموله‌های خرید", default="0"), lang=lang),
                _fmt_int_locale(_get(r, "مجموع مبلغ خرید (تومان)", default="0"), lang=lang),
                _fmt_int_locale(_get(r, "مجموع پرداخت‌شده (تومان)", default="0"), lang=lang),
                _fmt_int_locale(debt, lang=lang),
            ])
        rec_p, rec_o = recommend_page_geometry(section_key, headers)
        return PrintDocumentSpec(
            section_key=section_key,
            title="Suppliers Statement" if is_en else "صورتحساب تأمین‌کنندگان",
            shop_name=shop_name,
            print_time=print_time,
            meta_pairs=[("Suppliers Count" if is_en else "تعداد تأمین‌کنندگان", _fmt_int_locale(len(rows), lang=lang)), (_pt("print_date", lang), print_time)],
            headers=headers,
            rows=rows,
            right_align_cols={1},
            col_widths_pct=[7, 25, 14, 11, 15, 14, 14],
            summary_pairs=[("Total Payable Debt" if is_en else "جمع کل مانده بدهی", f"{_fmt_int_locale(tot_debt, lang=lang)} {toman}")],
            calendar_mode=cal_mode,
            lang=lang,
            recommended_paper=rec_p,
            recommended_orientation=rec_o,
            tz_name=tz_name,
        )

    if section_key == "customers":
        headers = [
            _pt("row_num", lang), "Customer Name" if is_en else "نام مشتری",
            "Phone" if is_en else "تلفن", "Purchases" if is_en else "تعداد خرید",
            f"Total Purchases ({toman})" if is_en else f"جمع خرید ({toman})",
            "Paid" if is_en else "پرداخت‌شده",
            "Remaining Debt" if is_en else "مانده بدهی",
            "Overdue Inst." if is_en else "اقساط معوق",
        ]
        rows = []
        tot_debt = 0
        for idx, r in enumerate(raw_rows, 1):
            debt = _to_int(_get(r, "مانده بدهی (تومان)", "مانده بدهی", default="0"))
            tot_debt += debt
            rows.append([
                _fmt_int_locale(idx, lang=lang),
                _get(r, "نام مشتری"),
                _fmt_int_locale(_get(r, "شماره تماس", "تلفن تماس"), lang=lang),
                _fmt_int_locale(_get(r, "تعداد خرید", default="0"), lang=lang),
                _fmt_int_locale(_get(r, "جمع کل خرید (تومان)", "جمع کل خرید", default="0"), lang=lang),
                _fmt_int_locale(_get(r, "مجموع پرداختی (تومان)", "مجموع پرداختی", default="0"), lang=lang),
                _fmt_int_locale(debt, lang=lang),
                _fmt_int_locale(_get(r, "اقساط معوق", "اقساط سررسید گذشته", default="0"), lang=lang),
            ])
        rec_p, rec_o = recommend_page_geometry(section_key, headers)
        return PrintDocumentSpec(
            section_key="customers",
            title="Customers Statement & Installments" if is_en else "صورتحساب مشتریان و وضعیت اقساط",
            shop_name=shop_name,
            print_time=print_time,
            meta_pairs=[("Customers Count" if is_en else "تعداد مشتریان", _fmt_int_locale(len(rows), lang=lang)), (_pt("print_date", lang), print_time)],
            headers=headers,
            rows=rows,
            right_align_cols={1},
            col_widths_pct=[6, 22, 13, 9, 15, 14, 12, 9],
            summary_pairs=[("Total Customer Receivables" if is_en else "جمع مطالبات مشتریان", f"{_fmt_int_locale(tot_debt, lang=lang)} {toman}")],
            calendar_mode=cal_mode,
            lang=lang,
            recommended_paper=rec_p,
            recommended_orientation=rec_o,
            tz_name=tz_name,
        )

    if section_key == "employees":
        headers = [
            _pt("row_num", lang), "User Name" if is_en else "نام کاربر",
            "Role" if is_en else "نقش / سمت", "Phone" if is_en else "تلفن",
            "Access Level" if is_en else "سطح دسترسی", "Status" if is_en else "وضعیت",
            "Created At" if is_en else "تاریخ ثبت",
        ]
        rows = []
        for idx, r in enumerate(raw_rows, 1):
            rows.append([
                _fmt_int_locale(idx, lang=lang),
                _get(r, "نام کاربر", "نام و نام خانوادگی"),
                _loc_val(_get(r, "نقش", "نقش / سمت", "سمت")),
                _fmt_int_locale(_get(r, "تلفن تماس"), lang=lang),
                _loc_val(_get(r, "سطح دسترسی")),
                _loc_val(_get(r, "وضعیت فعالیت")),
                _fmt_int_locale(_get(r, "تاریخ ایجاد"), lang=lang),
            ])
        rec_p, rec_o = recommend_page_geometry(section_key, headers)
        return PrintDocumentSpec(
            section_key=section_key,
            title="Users & Access Levels" if is_en else "فهرست کاربران و سطوح دسترسی",
            shop_name=shop_name,
            print_time=print_time,
            meta_pairs=[("Users Count" if is_en else "تعداد کاربران", _fmt_int_locale(len(rows), lang=lang)), (_pt("print_date", lang), print_time)],
            headers=headers,
            rows=rows,
            right_align_cols={1, 2, 4},
            col_widths_pct=[7, 22, 16, 14, 16, 11, 14],
            calendar_mode=cal_mode,
            lang=lang,
            recommended_paper=rec_p,
            recommended_orientation=rec_o,
            tz_name=tz_name,
        )

    if section_key == "service_catalog":
        headers = [
            _pt("row_num", lang), "Service Code" if is_en else "کد خدمت",
            "Service Type" if is_en else "نوع خدمت", "Service Title" if is_en else "عنوان خدمت",
            f"Service Fee ({toman})" if is_en else f"هزینه خدمت ({toman})",
            "Default Ancillary Cost" if is_en else "هزینه جانبی پیش‌فرض",
        ]
        rows = []
        for idx, r in enumerate(raw_rows, 1):
            rows.append([
                _fmt_int_locale(idx, lang=lang),
                to_ascii_digits(_get(r, "کد خدمت")),
                _get(r, "نوع خدمت"),
                preserve_technical_digits(_get(r, "عنوان خدمت"), lang=lang),
                _fmt_int_locale(_get(r, "هزینه خدمت (تومان)", default="0"), lang=lang),
                _fmt_int_locale(_get(r, "هزینه جانبی پیش‌فرض", default="0"), lang=lang),
            ])
        rec_p, rec_o = recommend_page_geometry(section_key, headers)
        return PrintDocumentSpec(
            section_key=section_key,
            title="Technical Services Tariff" if is_en else "تعرفه خدمات فنی",
            shop_name=shop_name,
            print_time=print_time,
            meta_pairs=[("Services Count" if is_en else "تعداد خدمات", _fmt_int_locale(len(rows), lang=lang)), (_pt("print_date", lang), print_time)],
            headers=headers,
            rows=rows,
            right_align_cols={2, 3},
            col_widths_pct=[7, 12, 18, 33, 15, 15],
            calendar_mode=cal_mode,
            lang=lang,
            recommended_paper=rec_p,
            recommended_orientation=rec_o,
            tz_name=tz_name,
        )

    if section_key == "employee_performance":
        if allow_profit:
            headers = [
                _pt("row_num", lang), "User Name" if is_en else "نام کاربر",
                "Sales Count" if is_en else "تعداد فروش",
                f"Total Sales ({toman})" if is_en else f"فروش کل ({toman})",
                "Sales Profit" if is_en else "سود فروش",
                "Services" if is_en else "تعداد خدمات",
                "Service Profit" if is_en else "سود خدمات",
                "Upgrades" if is_en else "ارتقا",
                "Collected Inst." if is_en else "وصول اقساط",
                "Total Profitability" if is_en else "مجموع سودآوری",
            ]
            widths = [5, 16, 7, 13, 12, 7, 11, 6, 11, 12]
        else:
            headers = [
                _pt("row_num", lang), "User Name" if is_en else "نام کاربر",
                "Sales Count" if is_en else "تعداد فروش",
                f"Total Sales ({toman})" if is_en else f"فروش کل ({toman})",
                "Services" if is_en else "تعداد خدمات",
                "Upgrades" if is_en else "ارتقا",
                "Collected Inst." if is_en else "وصول اقساط",
            ]
            widths = [6, 22, 12, 20, 13, 10, 17]
        rows = []
        tot_rev = 0
        tot_prof = 0
        for idx, r in enumerate(raw_rows, 1):
            rev = _to_int(_get(r, "جمع فروش (تومان)", default="0"))
            prf = _to_int(_get(r, "مجموع سودآوری (تومان)", default="0"))
            tot_rev += rev
            tot_prof += prf
            row_vals = [
                _fmt_int_locale(idx, lang=lang),
                _get(r, "نام کاربر"),
                _fmt_int_locale(_get(r, "تعداد فاکتور فروش", default="0"), lang=lang),
                _fmt_int_locale(rev, lang=lang),
            ]
            if allow_profit:
                row_vals.append(_fmt_int_locale(_get(r, "سود فروش (تومان)", default="0"), lang=lang))
            row_vals.append(_fmt_int_locale(_get(r, "تعداد خدمات", default="0"), lang=lang))
            if allow_profit:
                row_vals.append(_fmt_int_locale(_get(r, "سود خدمات (تومان)", default="0"), lang=lang))
            row_vals.append(_fmt_int_locale(_get(r, "تعداد ارتقا", default="0"), lang=lang))
            row_vals.append(_fmt_int_locale(_get(r, "اقساط وصول‌شده (تومان)", default="0"), lang=lang))
            if allow_profit:
                row_vals.append(_fmt_int_locale(prf, lang=lang))
            rows.append(row_vals)
        sum_pairs = [("Period Sales Total" if is_en else "مجموع فروش بازه", f"{_fmt_int_locale(tot_rev, lang=lang)} {toman}")]
        if allow_profit:
            sum_pairs.append(("Total Profitability" if is_en else "مجموع سودآوری", f"{_fmt_int_locale(tot_prof, lang=lang)} {toman}"))
        rec_p, rec_o = recommend_page_geometry(section_key, headers)
        return PrintDocumentSpec(
            section_key="employee_performance",
            title=(_i18n.translate_ui_text(report_title, "en") if (is_en and report_title) else (report_title or ("Employee Performance Report" if is_en else "گزارش بازه‌ای عملکرد کاربران"))),
            shop_name=shop_name,
            print_time=print_time,
            meta_pairs=[("Users Count" if is_en else "تعداد کاربران", _fmt_int_locale(len(rows), lang=lang)), (_pt("print_date", lang), print_time)],
            headers=headers,
            rows=rows,
            right_align_cols={1},
            col_widths_pct=widths,
            summary_pairs=sum_pairs,
            calendar_mode=cal_mode,
            lang=lang,
            recommended_paper=rec_p,
            recommended_orientation=rec_o,
            tz_name=tz_name,
        )

    title_fallback = {
        "reports": "Comprehensive Report" if is_en else "گزارش جامع عملکرد",
        "charts": "Chart & Analytics Report" if is_en else "گزارش نموداری و تحلیلی",
    }
    raw_doc_title = str(report_title or title_fallback.get(section_key, "Printable Report" if is_en else "گزارش چاپی")).strip()
    doc_title = _i18n.translate_ui_text(raw_doc_title, "en") if is_en else raw_doc_title
    clean_hdrs = [str(h) for h in raw_headers]
    headers = [_pt("row_num", lang)] + [(_i18n.translate_ui_text(h, "en") if is_en else h) for h in clean_hdrs]
    rows = []
    for idx, r in enumerate(raw_rows, 1):
        out_r = [_fmt_int_locale(idx, lang=lang)]
        for c_idx, cell_val in enumerate(r):
            h_orig = clean_hdrs[c_idx] if c_idx < len(clean_hdrs) else ""
            raw_cell = "" if cell_val is None else str(cell_val)
            if h_orig in _TECH_PURE_COL_HEADERS or _i18n.translate_ui_text(h_orig, "fa") in _TECH_PURE_COL_HEADERS:
                out_r.append(to_ascii_digits(raw_cell))
            else:
                tr_c = _i18n.translate_ui_text(raw_cell, "en") if is_en else raw_cell
                out_r.append(preserve_technical_digits(tr_c, lang=lang))
        rows.append(out_r)
    sum_val = preserve_technical_digits(_i18n.translate_ui_text(summary_text, "en") if is_en else summary_text, lang=lang)
    summary_pairs = [("Report Summary" if is_en else "خلاصه گزارش", sum_val)] if summary_text else []
    rec_p, rec_o = recommend_page_geometry(section_key, headers, has_chart=bool(chart_png_bytes))
    return PrintDocumentSpec(
        section_key=section_key,
        title=doc_title,
        shop_name=shop_name,
        print_time=print_time,
        meta_pairs=[("Printed Rows" if is_en else "تعداد ردیف چاپی", _fmt_int_locale(len(rows), lang=lang)), (_pt("print_date", lang), print_time)],
        headers=headers,
        rows=rows,
        right_align_cols={1, 2},
        summary_pairs=summary_pairs,
        chart_png_bytes=chart_png_bytes,
        calendar_mode=cal_mode,
        lang=lang,
        recommended_paper=rec_p,
        recommended_orientation=rec_o,
        tz_name=tz_name,
    )


# ---------------------------------------------------------------------------
# HTML Renderer (B&W Bold 'B Nazanin' + 'B Titr' / 'Segoe UI', Page-Sliced Parity)
# ---------------------------------------------------------------------------

def _render_spec_with_plan_to_html(
    spec: PrintDocumentSpec,
    plan: DocumentPagePlan,
    *,
    validate_privacy: bool = True,
) -> str:
    """Render any PrintDocumentSpec + DocumentPagePlan into monochrome RTL/LTR HTML with 1:1 page breaks."""
    lang = "en" if str(spec.lang or "fa").strip().lower() == "en" else "fa"
    is_en = (lang == "en")
    dir_attr = "ltr" if is_en else "rtl"
    is_a5 = plan.paper_size == "A5"
    body_pt = f"{plan.body_pt:.1f}pt"
    title_pt = f"{plan.title_pt:.1f}pt"
    meta_pt = f"{plan.meta_pt:.1f}pt"
    cell_pad = "3px 4px" if (is_a5 or len(spec.headers) >= 10) else "4.5px 6px"
    font_body = "'Segoe UI', 'Calibri', 'Tahoma', sans-serif" if is_en else "'B Nazanin', 'BNazanin', 'Nazanin', 'Vazirmatn', 'Tahoma', sans-serif"
    font_head = "'Segoe UI', 'Calibri', 'Tahoma', sans-serif" if is_en else "'B Titr', 'BTitr', 'Titr', 'B Nazanin', 'Tahoma', sans-serif"
    sum_margin = "margin-left: auto; margin-right: 0;" if is_en else "margin-right: auto; margin-left: 0;"
    sum_align_attr = "right" if is_en else "left"

    css = f"""
    <style>
      body {{
        direction: {dir_attr};
        font-family: {font_body};
        font-size: {body_pt};
        font-weight: 700;
        color: #000000;
        background-color: #ffffff;
        margin: 0;
        padding: 0;
      }}
      .header-box {{
        width: 100%;
        border: 1.5px solid #000000;
        border-collapse: collapse;
        margin-bottom: 5px;
        page-break-inside: avoid;
      }}
      .header-box td {{
        border: none;
        padding: 4px 7px;
        vertical-align: middle;
        text-align: center;
      }}
      .shop-name {{
        font-family: {font_head};
        font-size: {title_pt};
        font-weight: 700;
        color: #000000;
        text-align: center;
      }}
      .doc-title {{
        font-family: {font_head};
        font-size: {title_pt};
        font-weight: 700;
        text-align: center;
        border: 1.5px solid #000000;
        background-color: #efefef;
        padding: 3.5px 8px;
      }}
      .meta-grid {{
        width: 100%;
        border-collapse: collapse;
        margin-bottom: 5px;
        font-size: {meta_pt};
        page-break-inside: avoid;
      }}
      .meta-grid td {{
        border: 1px solid #222222;
        padding: 3px 5px;
        background-color: #fafafa;
        text-align: center;
        vertical-align: middle;
      }}
      table.items {{
        width: 100%;
        border-collapse: collapse;
        margin-top: 4px;
        margin-bottom: 5px;
        table-layout: fixed;
      }}
      table.items thead {{ display: table-header-group; }}
      table.items tr {{ page-break-inside: avoid; break-inside: avoid; }}
      table.items th {{
        font-family: {font_head};
        font-size: {body_pt};
        background-color: #efefef;
        color: #000000;
        font-weight: 700;
        border: 1px solid #000000;
        padding: {cell_pad};
        text-align: center;
        vertical-align: middle;
      }}
      table.items td {{
        font-family: {font_body};
        font-size: {body_pt};
        border: 1px solid #111111;
        padding: {cell_pad};
        color: #000000;
        font-weight: 700;
        text-align: center;
        vertical-align: middle;
        word-wrap: break-word;
      }}
      table.items tr:nth-child(even) td {{
        background-color: #fafafa;
      }}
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
        font-family: {font_body};
        font-size: {body_pt};
        border: 1px solid #000000;
        padding: 3.5px 7px;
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
        margin-top: 9px;
        font-size: {meta_pt};
        page-break-inside: avoid;
      }}
      .footer-sign td {{
        width: 50%;
        padding: 7px 6px 2px 6px;
        text-align: center;
        border-top: 1px dashed #333333;
      }}
      .muted-note {{
        font-size: {meta_pt};
        margin-top: 5px;
        border: 1px solid #444444;
        padding: 4px 7px;
        background-color: #fafafa;
        text-align: {'left' if is_en else 'right'};
      }}
      .chart-box {{
        text-align: center;
        margin: 5px 0;
        border: 1px solid #000000;
        padding: 4px;
        page-break-inside: avoid;
      }}
    </style>
    """

    def _ordered(seq):
        items = list(enumerate(seq))
        return items if is_en else list(reversed(items))

    phone_html = f"<div>{_esc(_pt('phone', lang))}: {_esc_html_dates(spec.shop_phone, lang=lang)}</div>" if spec.shop_phone else ""
    print_date_cell = f"<td width='28%' align='center' valign='middle' style='text-align:center;vertical-align:middle;'><div><b>{_esc(_pt('print_date', lang))}:</b> {_esc_html_dates(spec.print_time or '-', lang=lang)}</div></td>"
    title_cell = f"<td width='44%' align='center' valign='middle' style='text-align:center;vertical-align:middle;'><div class='doc-title'>{_esc_html_dates(spec.title, lang=lang)}</div></td>"
    shop_cell = f"<td width='28%' align='center' valign='middle' style='text-align:center;vertical-align:middle;'><div class='shop-name'>{_esc_html_dates(spec.shop_name, lang=lang)}</div>{phone_html}</td>"
    hdr_cells = f"{shop_cell}{title_cell}{print_date_cell}" if is_en else f"{print_date_cell}{title_cell}{shop_cell}"
    top_header_html = f"<table width='100%' cellspacing='0' cellpadding='5' class='header-box'><tr>{hdr_cells}</tr></table>"

    meta_trs: List[str] = []
    for m_row in plan.meta_rows:
        ordered_m = m_row if is_en else list(reversed(m_row))
        m_w = round(100.0 / max(1, len(ordered_m)), 1)
        m_tds = "".join(
            f"<td width='{m_w}%' align='center' valign='middle' style='text-align:center;vertical-align:middle;'>"
            + (
                f"<b>{_esc(k)}:</b> {_esc_html_dates(v, lang=lang, force_tech_ascii=(str(k).strip() in _TECH_PURE_META_LABELS or _i18n.translate_ui_text(str(k).strip(), 'fa') in _TECH_PURE_META_LABELS))}"
                if k
                else "&nbsp;"
            )
            + "</td>"
            for k, v in ordered_m
        )
        meta_trs.append(f"<tr>{m_tds}</tr>")
    meta_html = f"<table width='100%' border='1' cellspacing='0' cellpadding='4' class='meta-grid'>{''.join(meta_trs)}</table>" if meta_trs else ""

    chart_html = ""
    if spec.chart_png_bytes:
        import base64
        b64 = base64.b64encode(spec.chart_png_bytes).decode("ascii")
        max_w_mm = max(90.0, plan.w_mm - 26.0)
        max_w = str(int(round(max_w_mm * 3.779527559)))
        chart_html = f"<div class='chart-box'><img src='data:image/png;base64,{b64}' width='{max_w}'/></div>"

    hdr_count = len(spec.headers)
    tech_col_mask = [
        (str(h).strip() in _TECH_PURE_COL_HEADERS) or (_i18n.translate_ui_text(str(h).strip(), "fa") in _TECH_PURE_COL_HEADERS)
        for h in spec.headers
    ]
    ths: List[str] = []
    for idx, h in _ordered(spec.headers):
        w_pct = f"{plan.col_widths_pct[idx]}%" if idx < len(plan.col_widths_pct) else ""
        w_attr = f" width='{w_pct}'" if w_pct else ""
        w_style = f" style='width:{w_pct};text-align:center;vertical-align:middle;'" if w_pct else " style='text-align:center;vertical-align:middle;'"
        ths.append(f"<th dir='{dir_attr}' align='center' valign='middle'{w_attr}{w_style}>{_esc_html_dates(h, lang=lang)}</th>")
    thead_html = f"<thead><tr>{''.join(ths)}</tr></thead>"

    summary_rows = "".join(
        (
            f"<tr><td width='48%' align='center' valign='middle' class='lbl' style='text-align:center;vertical-align:middle;'>{_esc(k)}</td><td width='52%' align='center' valign='middle' class='val' style='text-align:center;vertical-align:middle;'>{_esc_html_dates(v, lang=lang)}</td></tr>"
            if is_en
            else f"<tr><td width='52%' align='center' valign='middle' class='val' style='text-align:center;vertical-align:middle;'>{_esc_html_dates(v, lang=lang)}</td><td width='48%' align='center' valign='middle' class='lbl' style='text-align:center;vertical-align:middle;'>{_esc(k)}</td></tr>"
        )
        for k, v in spec.summary_pairs
    )
    summary_html = f"<table width='62%' align='{sum_align_attr}' border='1' cellspacing='0' cellpadding='4' class='summary-table'>{summary_rows}</table>" if summary_rows else ""
    notes_html = f"<div class='muted-note'><b>{_esc(_pt('notes', lang))}:</b> {_esc_html_dates(spec.notes, lang=lang)}</div>" if spec.notes else ""
    if spec.signatures:
        s_left = _esc(spec.signatures[0] if is_en else spec.signatures[1])
        s_right = _esc(spec.signatures[1] if is_en else spec.signatures[0])
        sign_html = f"<table width='100%' cellspacing='0' cellpadding='6' class='footer-sign'><tr><td width='50%' align='center' valign='middle' style='text-align:center;vertical-align:middle;'>{s_left}</td><td width='50%' align='center' valign='middle' style='text-align:center;vertical-align:middle;'>{s_right}</td></tr></table>"
    else:
        sign_html = ""
    totals_block = f"<div class='totals-wrap'>{summary_html}{notes_html}{sign_html}</div>" if (summary_html or notes_html or sign_html) else ""

    page_chunks: List[str] = []
    for p_slice in plan.pages:
        parts: List[str] = []
        if p_slice.page_index > 0:
            parts.append("<div style='page-break-before: always;'>")
        if p_slice.include_header:
            parts.append(top_header_html)
            parts.append(meta_html)
            parts.append(chart_html)
        slice_rows = spec.rows[p_slice.row_start : p_slice.row_end]
        emit_table = bool(spec.headers) and (bool(slice_rows) or p_slice.page_index == 0)
        if emit_table:
            trs: List[str] = []
            for r_idx, row in enumerate(slice_rows):
                row_bg = " background-color:#fafafa;" if (r_idx % 2 == 1) else " background-color:#ffffff;"
                padded_row = list(row[:hdr_count]) if hdr_count else list(row)
                if hdr_count and len(padded_row) < hdr_count:
                    padded_row.extend([""] * (hdr_count - len(padded_row)))
                tds = []
                for idx, cell in _ordered(padded_row):
                    w_pct = f"{plan.col_widths_pct[idx]}%" if idx < len(plan.col_widths_pct) else ""
                    w_attr = f" width='{w_pct}'" if w_pct else ""
                    is_tech_c = idx < len(tech_col_mask) and tech_col_mask[idx]
                    tds.append(f"<td dir='{dir_attr}' align='center' valign='middle'{w_attr} style='text-align:center;vertical-align:middle;{row_bg}'>{_esc_html_dates(cell, lang=lang, force_tech_ascii=is_tech_c)}</td>")
                trs.append(f"<tr>{''.join(tds)}</tr>")
            parts.append(f"<table width='100%' border='1' cellspacing='0' cellpadding='4' class='items'>{thead_html}<tbody>{''.join(trs)}</tbody></table>")
        if p_slice.include_totals and totals_block:
            parts.append(totals_block)
        if p_slice.page_index > 0:
            parts.append("</div>")
        page_chunks.append("".join(parts))

    body = "".join(page_chunks)
    full_html = (
        "<!DOCTYPE html>"
        f"<html lang='{lang}' dir='{dir_attr}'>"
        f"<head><meta charset='utf-8'><title>{_esc(spec.title)}</title>{css}</head>"
        f"<body>{body}</body></html>"
    )
    if validate_privacy and spec.customer_privacy_strict:
        assert_no_internal_cost_leakage(full_html)
    return full_html


def render_spec_to_html(
    spec: PrintDocumentSpec,
    *,
    is_a5: bool = True,
    paper_size: Optional[str] = None,
    orientation: Optional[str] = None,
) -> str:
    """Render any PrintDocumentSpec to crisp monochrome RTL/LTR HTML using canonical shared page planning."""
    target_paper = paper_size or ("A5" if is_a5 else "A4")
    target_orient = orientation or spec.recommended_orientation or "portrait"
    plan = plan_document_pages(spec, paper_size=target_paper, orientation=target_orient)
    return _render_spec_with_plan_to_html(spec, plan, validate_privacy=True)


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
    is_en = str((shop_info or {}).get("lang") or "fa").strip().lower() == "en"
    title = str(report_title or ("Printable Report" if is_en else "گزارش چاپی")).strip()
    if (not is_en) and (not title.startswith("گزارش")):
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


def render_html_to_printer(
    html_content: str,
    printer: QPrinter,
    *,
    lang: Optional[str] = None,
) -> None:
    """Render HTML cleanly at native printer DPI across dynamic pages with running localized page footers."""
    eff_lang = str(lang or ("en" if "lang='en'" in str(html_content or "")[:240] or 'lang="en"' in str(html_content or "")[:240] else "fa")).strip().lower()
    is_en = (eff_lang == "en")
    doc_font_name = "Segoe UI" if is_en else "B Nazanin"
    doc_dir = Qt.LeftToRight if is_en else Qt.RightToLeft

    def _footer_text(pg: int, total: int) -> str:
        if is_en:
            return f"{_pt('page', 'en')} {pg} {_pt('of', 'en')} {total}"
        return f"{_pt('page', 'fa')} {to_persian_digits(pg)} {_pt('of', 'fa')} {to_persian_digits(total)}"

    doc = QTextDocument()
    is_offscreen = str(os.environ.get("QT_QPA_PLATFORM") or "").strip().lower() == "offscreen"
    paint_rect = printer.pageLayout().paintRectPixels(printer.resolution())
    use_device_dpi = (not is_offscreen) and paint_rect.width() > 50 and paint_rect.height() > 50

    if use_device_dpi:
        doc.documentLayout().setPaintDevice(printer)
        dpi = max(72.0, float(printer.resolution() or 300))
        footer_h = round(18.0 * (dpi / 72.0))
        body_w = float(paint_rect.width())
        body_h = max(120.0, float(paint_rect.height()) - footer_h)
        doc.setDefaultFont(QFont(doc_font_name, 10, QFont.Weight.Bold))
        _opt = QTextOption()
        _opt.setTextDirection(doc_dir)
        doc.setDefaultTextOption(_opt)
        doc.setPageSize(QSizeF(body_w, body_h))
        doc.setHtml(html_content)
        total_pages = max(1, int(doc.pageCount()))
        painter = QPainter()
        if not painter.begin(printer):
            doc.print_(printer)
            return
        try:
            footer_font = QFont(doc_font_name, 8, QFont.Weight.Bold)
            footer_font.setPointSizeF(8.5)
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
                painter.drawText(footer_rect, Qt.AlignCenter, _footer_text(page_idx + 1, total_pages))
                painter.restore()
        finally:
            painter.end()
        return

    doc.setDefaultFont(QFont(doc_font_name, 10, QFont.Weight.Bold))
    _opt = QTextOption()
    _opt.setTextDirection(doc_dir)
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
        footer_font = QFont(doc_font_name, 8, QFont.Weight.Bold)
        footer_font.setPointSizeF(8.5)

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
            painter.drawText(footer_rect, Qt.AlignCenter, _footer_text(page_idx + 1, total_pages))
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

def _set_paragraph_dir(paragraph, *, is_rtl: bool = True) -> None:
    pPr = paragraph._p.get_or_add_pPr()
    for old_bidi in pPr.findall(qn("w:bidi")):
        pPr.remove(old_bidi)
    if is_rtl:
        bidi = OxmlElement("w:bidi")
        bidi.set(qn("w:val"), "1")
        pPr.append(bidi)


def _set_paragraph_rtl(paragraph) -> None:
    _set_paragraph_dir(paragraph, is_rtl=True)


def _format_doc_run(
    run,
    *,
    font_name: str = "B Nazanin",
    size_pt: float = 9.0,
    bold: bool = True,
    is_rtl: bool = True,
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

    for old_rtl in rPr.findall(qn("w:rtl")):
        rPr.remove(old_rtl)
    rtl = OxmlElement("w:rtl")
    rtl.set(qn("w:val"), "1" if is_rtl else "0")
    rPr.append(rtl)
    if bold and rPr.find(qn("w:bCs")) is None:
        bCs = OxmlElement("w:bCs")
        rPr.append(bCs)
    sz_half_pt = str(int(round(size_pt * 2)))
    if rPr.find(qn("w:szCs")) is None:
        szCs = OxmlElement("w:szCs")
        szCs.set(qn("w:val"), sz_half_pt)
        rPr.append(szCs)


def _format_persian_run(
    run,
    *,
    font_name: str = "B Nazanin",
    size_pt: float = 9.0,
    bold: bool = True,
) -> None:
    _format_doc_run(run, font_name=font_name, size_pt=size_pt, bold=bold, is_rtl=True)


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
    is_rtl: bool = True,
    lang: str = "fa",
    force_tech_ascii: bool = False,
) -> None:
    """Emit OOXML runs with explicit w:rtl='0' on date/time and Latin/technical tokens (HTML parity)."""
    raw_clean = isolate_bidi_dates("" if text is None else str(text))
    is_en_mode = (str(lang or "fa").strip().lower() == "en") or (not is_rtl)
    if is_en_mode:
        out_txt = to_ascii_digits(raw_clean) if force_tech_ascii else raw_clean
        run = paragraph.add_run(out_txt)
        _format_doc_run(run, font_name=font_name, size_pt=size_pt, bold=bold, is_rtl=False)
        return
    if force_tech_ascii:
        ascii_seg = to_ascii_digits(raw_clean)
        pos = 0
        for m in _TECH_ASCII_RUN_RE.finditer(ascii_seg):
            if m.start() > pos:
                run = paragraph.add_run(ascii_seg[pos:m.start()])
                _format_doc_run(run, font_name=font_name, size_pt=size_pt, bold=bold, is_rtl=True)
            run = paragraph.add_run(m.group(1))
            _format_doc_run(run, font_name=font_name, size_pt=size_pt, bold=bold, is_rtl=False)
            pos = m.end()
        if pos < len(ascii_seg):
            run = paragraph.add_run(ascii_seg[pos:])
            _format_doc_run(run, font_name=font_name, size_pt=size_pt, bold=bold, is_rtl=True)
        return
    parts = _DATE_TIME_TOKEN_RE.split(raw_clean)
    for part in parts:
        if not part:
            continue
        is_date_seg = bool(_DATE_TIME_TOKEN_RE.fullmatch(part))
        if is_date_seg:
            run = paragraph.add_run(part)
            _format_doc_run(run, font_name=font_name, size_pt=size_pt, bold=bold, is_rtl=False)
        else:
            for sub in _LTR_WORD_TOKEN_RE.split(part):
                if not sub:
                    continue
                is_ltr = bool(_LTR_WORD_TOKEN_RE.fullmatch(sub))
                run = paragraph.add_run(sub)
                _format_doc_run(run, font_name=font_name, size_pt=size_pt, bold=bold, is_rtl=(not is_ltr))


def _set_table_rtl_and_borders(table, width_pct: int = 5000, *, is_rtl: bool = True) -> None:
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
    if is_rtl:
        bidi_vis = OxmlElement("w:bidiVisual")
        tblPr.append(bidi_vis)
    for old_mar in tblPr.findall(qn("w:tblCellMar")):
        tblPr.remove(old_mar)
    cell_mar = parse_xml(
        f'<w:tblCellMar {nsdecls("w")}>'
        '<w:top w:w="50" w:type="dxa"/>'
        '<w:bottom w:w="50" w:type="dxa"/>'
        '<w:left w:w="80" w:type="dxa"/>'
        '<w:right w:w="80" w:type="dxa"/>'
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
    paper_size: Optional[str] = None,
    orientation: Optional[str] = None,
) -> str:
    """Export any PrintDocumentSpec to a Word (.docx) using the exact canonical DocumentPagePlan."""
    if spec.customer_privacy_strict:
        meta_parts = [f"{k} {v}" for k, v in (spec.meta_pairs or ())]
        sum_parts = [f"{k} {v}" for k, v in (spec.summary_pairs or ())]
        sig_parts = [str(s) for s in (spec.signatures or ())]
        probe_blob = " ".join([
            str(spec.shop_name or ""),
            str(spec.shop_phone or ""),
            str(spec.print_time or ""),
            str(spec.title or ""),
            *meta_parts,
            *(str(h) for h in spec.headers),
            *(str(c) for r in spec.rows for c in r),
            *sum_parts,
            str(spec.notes or ""),
            *sig_parts,
        ])
        assert_no_internal_cost_leakage(probe_blob)

    target_paper = paper_size or spec.recommended_paper or "A5"
    target_orient = orientation or spec.recommended_orientation or "portrait"
    plan = plan_document_pages(spec, paper_size=target_paper, orientation=target_orient)

    lang = "en" if str(spec.lang or "fa").strip().lower() == "en" else "fa"
    is_en = (lang == "en")
    is_rtl = not is_en
    body_font = "Segoe UI" if is_en else "B Nazanin"
    head_font = "Segoe UI" if is_en else "B Titr"
    body_pt = plan.body_pt
    head_pt = plan.title_pt
    meta_pt = plan.meta_pt
    usable_w_mm = plan.usable_w_mm

    def _add_gap(pt_after: float = 3.5) -> None:
        gp = doc.add_paragraph()
        gp.paragraph_format.space_before = Pt(0)
        gp.paragraph_format.space_after = Pt(pt_after)
        gp.paragraph_format.line_spacing = 1.0
        gr = gp.add_run("")
        gr.font.size = Pt(1)

    doc = Document()
    sec = doc.sections[0]
    sec.page_width = Mm(plan.w_mm)
    sec.page_height = Mm(plan.h_mm)
    sec.top_margin = Mm(9)
    sec.bottom_margin = Mm(13)
    sec.right_margin = Mm(9)
    sec.left_margin = Mm(9)

    def _emit_top_header_and_meta() -> None:
        hdr_tbl = doc.add_table(rows=1, cols=3)
        _set_table_rtl_and_borders(hdr_tbl, is_rtl=is_rtl)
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
        _set_paragraph_dir(p0, is_rtl=is_rtl)
        p0.alignment = WD_ALIGN_PARAGRAPH.CENTER
        _write_docx_runs_with_date_isolation(p0, spec.shop_name, font_name=head_font, size_pt=head_pt, bold=True, is_rtl=is_rtl)
        if spec.shop_phone:
            p0_sub = c0.add_paragraph()
            _set_paragraph_dir(p0_sub, is_rtl=is_rtl)
            p0_sub.alignment = WD_ALIGN_PARAGRAPH.CENTER
            _write_docx_runs_with_date_isolation(p0_sub, f"{_pt('phone', lang)}: {spec.shop_phone}", font_name=body_font, size_pt=meta_pt, bold=True, is_rtl=is_rtl)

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
        _set_paragraph_dir(p1, is_rtl=is_rtl)
        p1.alignment = WD_ALIGN_PARAGRAPH.CENTER
        _write_docx_runs_with_date_isolation(p1, spec.title, font_name=head_font, size_pt=head_pt, bold=True, is_rtl=is_rtl)

        p2 = c2.paragraphs[0]
        _set_paragraph_dir(p2, is_rtl=is_rtl)
        p2.alignment = WD_ALIGN_PARAGRAPH.CENTER
        _write_docx_runs_with_date_isolation(p2, f"{_pt('print_date', lang)}: {spec.print_time or '-'}", font_name=body_font, size_pt=meta_pt, bold=True, is_rtl=is_rtl)

        if plan.meta_rows:
            _add_gap(3.5)
            max_cols = max(1, max(len(r) for r in plan.meta_rows))
            m_tbl = doc.add_table(rows=len(plan.meta_rows), cols=max_cols)
            _set_table_rtl_and_borders(m_tbl, is_rtl=is_rtl)
            meta_pct = 100.0 / max_cols
            _apply_table_col_grid(m_tbl, usable_w_mm, [meta_pct] * max_cols)
            for r_i, m_row in enumerate(plan.meta_rows):
                for c_i in range(max_cols):
                    mk, mv = m_row[c_i] if c_i < len(m_row) else ("", "")
                    cell = m_tbl.rows[r_i].cells[c_i]
                    cell.vertical_alignment = WD_ALIGN_VERTICAL.CENTER
                    _set_cell_pct_width(cell, meta_pct)
                    cell.width = Mm(usable_w_mm * meta_pct / 100.0)
                    _shade_cell(cell, "FAFAFA")
                    p = cell.paragraphs[0]
                    _set_paragraph_dir(p, is_rtl=is_rtl)
                    p.alignment = WD_ALIGN_PARAGRAPH.CENTER
                    if mk:
                        _write_docx_runs_with_date_isolation(p, f"{mk}: ", font_name=body_font, size_pt=meta_pt, bold=True, is_rtl=is_rtl, lang=lang)
                        _write_docx_runs_with_date_isolation(
                            p,
                            mv,
                            font_name=body_font,
                            size_pt=meta_pt,
                            bold=True,
                            is_rtl=is_rtl,
                            lang=lang,
                            force_tech_ascii=(
                                str(mk).strip() in _TECH_PURE_META_LABELS
                                or _i18n.translate_ui_text(str(mk).strip(), "fa") in _TECH_PURE_META_LABELS
                            ),
                        )

        if spec.chart_png_bytes:
            cp = doc.add_paragraph()
            _set_paragraph_dir(cp, is_rtl=is_rtl)
            cp.alignment = WD_ALIGN_PARAGRAPH.CENTER
            cp.add_run().add_picture(io.BytesIO(spec.chart_png_bytes), width=Mm(max(90.0, plan.w_mm - 26.0)))

    def _emit_table_slice(slice_rows: List[List[str]]) -> None:
        _add_gap(3.5)
        tbl = doc.add_table(rows=1 + len(slice_rows), cols=len(spec.headers))
        _set_table_rtl_and_borders(tbl, is_rtl=is_rtl)
        grid_pcts = [float(p) for p in plan.col_widths_pct] if len(plan.col_widths_pct) == len(spec.headers) else [100.0 / len(spec.headers)] * len(spec.headers)
        _apply_table_col_grid(tbl, usable_w_mm, grid_pcts)
        hdr_row = tbl.rows[0]
        hdr_trPr = hdr_row._tr.get_or_add_trPr()
        hdr_trPr.append(OxmlElement("w:tblHeader"))
        hdr_trPr.append(OxmlElement("w:cantSplit"))

        for c_idx, h_text in enumerate(spec.headers):
            cell = hdr_row.cells[c_idx]
            cell.vertical_alignment = WD_ALIGN_VERTICAL.CENTER
            pct = grid_pcts[c_idx]
            _set_cell_pct_width(cell, pct)
            cell.width = Mm(usable_w_mm * pct / 100.0)
            _shade_cell(cell, "EFEFEF")
            p = cell.paragraphs[0]
            _set_paragraph_dir(p, is_rtl=is_rtl)
            p.alignment = WD_ALIGN_PARAGRAPH.CENTER
            p.paragraph_format.space_before = Pt(0)
            p.paragraph_format.space_after = Pt(0)
            _write_docx_runs_with_date_isolation(p, str(h_text), font_name=head_font, size_pt=body_pt, bold=True, is_rtl=is_rtl)

        tech_col_mask = [
            (str(h).strip() in _TECH_PURE_COL_HEADERS) or (_i18n.translate_ui_text(str(h).strip(), "fa") in _TECH_PURE_COL_HEADERS)
            for h in spec.headers
        ]
        for r_idx, row_vals in enumerate(slice_rows, 1):
            row_obj = tbl.rows[r_idx]
            row_trPr = row_obj._tr.get_or_add_trPr()
            row_trPr.append(OxmlElement("w:cantSplit"))
            for c_idx in range(len(spec.headers)):
                val = row_vals[c_idx] if c_idx < len(row_vals) else ""
                cell = row_obj.cells[c_idx]
                cell.vertical_alignment = WD_ALIGN_VERTICAL.CENTER
                pct = grid_pcts[c_idx]
                _set_cell_pct_width(cell, pct)
                cell.width = Mm(usable_w_mm * pct / 100.0)
                if r_idx % 2 == 0:
                    _shade_cell(cell, "FAFAFA")
                p = cell.paragraphs[0]
                _set_paragraph_dir(p, is_rtl=is_rtl)
                p.alignment = WD_ALIGN_PARAGRAPH.CENTER
                p.paragraph_format.space_before = Pt(0)
                p.paragraph_format.space_after = Pt(0)
                is_tech_c = c_idx < len(tech_col_mask) and tech_col_mask[c_idx]
                _write_docx_runs_with_date_isolation(
                    p, str(val), font_name=body_font, size_pt=body_pt, bold=True, is_rtl=is_rtl, lang=lang, force_tech_ascii=is_tech_c
                )

    def _emit_totals_block() -> None:
        if spec.summary_pairs:
            sp_p = doc.add_paragraph()
            sp_p.paragraph_format.space_before = Pt(3)
            sp_p.paragraph_format.space_after = Pt(2)
            s_tbl = doc.add_table(rows=len(spec.summary_pairs), cols=2)
            _set_table_rtl_and_borders(s_tbl, width_pct=3100, is_rtl=is_rtl)
            s_tbl.alignment = WD_TABLE_ALIGNMENT.RIGHT if is_en else WD_TABLE_ALIGNMENT.LEFT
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
                _set_paragraph_dir(lp, is_rtl=is_rtl)
                lp.alignment = WD_ALIGN_PARAGRAPH.CENTER
                _write_docx_runs_with_date_isolation(lp, sk, font_name=body_font, size_pt=body_pt, bold=True, is_rtl=is_rtl)
                vp = vc.paragraphs[0]
                _set_paragraph_dir(vp, is_rtl=is_rtl)
                vp.alignment = WD_ALIGN_PARAGRAPH.CENTER
                _write_docx_runs_with_date_isolation(vp, sv, font_name=body_font, size_pt=body_pt, bold=True, is_rtl=is_rtl)

        if spec.notes:
            _add_gap(3.5)
            n_tbl = doc.add_table(rows=1, cols=1)
            _set_table_rtl_and_borders(n_tbl, is_rtl=is_rtl)
            _apply_table_col_grid(n_tbl, usable_w_mm, [100.0])
            nc = n_tbl.rows[0].cells[0]
            _set_cell_pct_width(nc, 100.0)
            nc.width = Mm(usable_w_mm)
            _shade_cell(nc, "FAFAFA")
            np = nc.paragraphs[0]
            _set_paragraph_dir(np, is_rtl=is_rtl)
            np.alignment = WD_ALIGN_PARAGRAPH.LEFT if is_en else WD_ALIGN_PARAGRAPH.RIGHT
            _write_docx_runs_with_date_isolation(np, f"{_pt('notes', lang)}: {spec.notes}", font_name=body_font, size_pt=meta_pt, bold=True, is_rtl=is_rtl)

        if spec.signatures:
            sig_p = doc.add_paragraph()
            sig_p.paragraph_format.space_before = Pt(7)
            sig_tbl = doc.add_table(rows=1, cols=2)
            _set_table_rtl_and_borders(sig_tbl, is_rtl=is_rtl)
            tblPr = sig_tbl._tbl.tblPr
            for old_brd in tblPr.findall(qn("w:tblBorders")):
                tblPr.remove(old_brd)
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
                _set_paragraph_dir(p, is_rtl=is_rtl)
                p.alignment = WD_ALIGN_PARAGRAPH.CENTER
                _format_doc_run(p.add_run(f"{s_lbl}\n\n"), font_name=body_font, size_pt=meta_pt, bold=True, is_rtl=is_rtl)

    for p_slice in plan.pages:
        if p_slice.page_index > 0:
            brk_p = doc.add_paragraph()
            brk_p.paragraph_format.space_before = Pt(0)
            brk_p.paragraph_format.space_after = Pt(0)
            brk_p.paragraph_format.line_spacing = 1.0
            brk_run = brk_p.add_run()
            brk_el = OxmlElement("w:br")
            brk_el.set(qn("w:type"), "page")
            brk_run._r.append(brk_el)
        if p_slice.include_header:
            _emit_top_header_and_meta()
        slice_rows = spec.rows[p_slice.row_start : p_slice.row_end]
        if spec.headers and (slice_rows or p_slice.page_index == 0):
            _emit_table_slice(slice_rows)
        if p_slice.include_totals:
            _emit_totals_block()

    ftr = sec.footer
    fp = ftr.paragraphs[0]
    _set_paragraph_dir(fp, is_rtl=is_rtl)
    fp.alignment = WD_ALIGN_PARAGRAPH.CENTER
    _format_doc_run(fp.add_run(f"{_pt('page', lang)} "), font_name=body_font, size_pt=8.5, bold=True, is_rtl=is_rtl)
    r_pg = fp.add_run()
    _format_doc_run(r_pg, font_name=body_font, size_pt=8.5, bold=True, is_rtl=is_rtl)
    _add_page_number_field(r_pg)
    _format_doc_run(fp.add_run(f" {_pt('of', lang)} "), font_name=body_font, size_pt=8.5, bold=True, is_rtl=is_rtl)
    r_num = fp.add_run()
    _format_doc_run(r_num, font_name=body_font, size_pt=8.5, bold=True, is_rtl=is_rtl)
    _add_numpages_field(r_num)

    out_path = os.path.abspath(docx_path)
    out_dir = os.path.dirname(out_path)
    if out_dir:
        os.makedirs(out_dir, exist_ok=True)
    doc.save(out_path)
    return out_path


# ---------------------------------------------------------------------------
# Print Preview Dialog (A5/A4 Smart Geometry + Editable Word .docx Export)
# ---------------------------------------------------------------------------

class PrintPreviewDialog(QDialog):
    """Commercial monochrome B&W RTL/LTR print preview dialog with A5/A4 toggle, PDF & Word export."""

    def __init__(
        self,
        spec_or_builder,
        *,
        title: str = "پیش‌نمایش چاپ",
        default_paper: Optional[str] = "A5",
        default_orientation: Optional[str] = None,
        word_export_guard: Optional[Callable[[], bool]] = None,
        parent=None,
    ):
        super().__init__(parent)
        self._spec_or_builder = spec_or_builder
        self._word_export_guard = word_export_guard
        spec0 = self.current_spec()
        self._lang = "en" if (spec0 is not None and str(spec0.lang or "fa").lower() == "en") else "fa"
        is_en = (self._lang == "en")
        self.setLayoutDirection(Qt.LeftToRight if is_en else Qt.RightToLeft)

        if default_paper is None and spec0 is not None:
            init_paper = spec0.recommended_paper or "A5"
        elif spec0 is not None and default_paper == "A5" and spec0.recommended_paper == "A4" and default_orientation is None:
            init_paper = "A4"
        else:
            init_paper = str(default_paper or "A5").upper()
        init_orient = str(
            default_orientation
            or (spec0.recommended_orientation if spec0 is not None else "portrait")
            or "portrait"
        ).lower()

        if title == "پیش‌نمایش چاپ" and is_en:
            self.setWindowTitle(_pt("preview_title", self._lang))
        else:
            self.setWindowTitle(title)
        self.resize(960, 740)

        is_offscreen = str(os.environ.get("QT_QPA_PLATFORM") or "").strip().lower() == "offscreen"
        self.printer = QPrinter(
            QPrinter.PrinterMode.ScreenResolution if is_offscreen else QPrinter.PrinterMode.HighResolution
        )
        configure_printer(self.printer, paper_size=init_paper, orientation=init_orient)

        root = QVBoxLayout(self)
        root.setContentsMargins(10, 10, 10, 10)
        root.setSpacing(8)

        toolbar = QHBoxLayout()
        toolbar.setSpacing(8)

        toolbar.addWidget(QLabel(_pt("paper_size", self._lang)))
        self.cb_paper = QComboBox()
        self.cb_paper.addItem(_pt("paper_a5", self._lang), "A5")
        self.cb_paper.addItem(_pt("paper_a4", self._lang), "A4")
        if init_paper == "A4":
            self.cb_paper.setCurrentIndex(1)
        self.cb_paper.currentIndexChanged.connect(self._apply_page_settings)
        toolbar.addWidget(self.cb_paper)

        toolbar.addWidget(QLabel(_pt("orientation", self._lang)))
        self.cb_orientation = QComboBox()
        self.cb_orientation.addItem(_pt("portrait", self._lang), "portrait")
        self.cb_orientation.addItem(_pt("landscape", self._lang), "landscape")
        if init_orient == "landscape":
            self.cb_orientation.setCurrentIndex(1)
        self.cb_orientation.currentIndexChanged.connect(self._apply_page_settings)
        toolbar.addWidget(self.cb_orientation)

        btn_zoom_out = QPushButton(_pt("zoom_out", self._lang))
        btn_zoom_out.clicked.connect(lambda: self.preview.zoomOut())
        btn_zoom_in = QPushButton(_pt("zoom_in", self._lang))
        btn_zoom_in.clicked.connect(lambda: self.preview.zoomIn())
        btn_fit = QPushButton(_pt("fit_width", self._lang))
        btn_fit.clicked.connect(lambda: self.preview.fitToWidth())

        toolbar.addWidget(btn_zoom_out)
        toolbar.addWidget(btn_zoom_in)
        toolbar.addWidget(btn_fit)
        toolbar.addStretch(1)

        self.btn_save_docx = QPushButton(_pt("export_docx", self._lang))
        self.btn_save_docx.clicked.connect(self._save_docx)
        self.btn_save_pdf = QPushButton(_pt("save_pdf", self._lang))
        self.btn_save_pdf.clicked.connect(self._save_pdf)
        self.btn_print = QPushButton(_pt("print_btn", self._lang))
        self.btn_print.setToolTip(_pt("print_tip", self._lang))
        self.btn_print.setObjectName("btnSuccess")
        self.btn_print.clicked.connect(self._print_document)
        btn_close = QPushButton(_pt("close", self._lang))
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
        paper = str(self.cb_paper.currentData() or "A5").upper()
        orient = str(self.cb_orientation.currentData() or "portrait").lower()
        is_a5 = (paper == "A5")
        spec = self.current_spec()
        if spec is not None:
            return render_spec_to_html(spec, is_a5=is_a5, paper_size=paper, orientation=orient)
        if callable(self._spec_or_builder):
            try:
                res = self._spec_or_builder(is_a5=is_a5)
            except TypeError:
                res = self._spec_or_builder()
            if isinstance(res, PrintDocumentSpec):
                return render_spec_to_html(res, is_a5=is_a5, paper_size=paper, orientation=orient)
            return str(res)
        return str(self._spec_or_builder)

    def _on_paint_requested(self, printer: QPrinter) -> None:
        render_html_to_printer(self.current_html(), printer, lang=self._lang)

    def _apply_page_settings(self) -> None:
        paper = str(self.cb_paper.currentData() or "A5")
        orient = str(self.cb_orientation.currentData() or "portrait")
        configure_printer(self.printer, paper_size=paper, orientation=orient)
        self.preview.updatePreview()
        self.preview.fitToWidth()

    def _save_docx(self) -> None:
        if callable(self._word_export_guard) and not self._word_export_guard():
            return
        spec = self.current_spec()
        if spec is None:
            QMessageBox.warning(self, _pt("word_export_title", self._lang), _pt("docx_not_ready", self._lang))
            return
        suggested_name = default_print_filename(
            f"Daqiq_{spec.section_key or 'Doc'}",
            "docx",
            calendar_mode=spec.calendar_mode or "jalali",
            tz_name=spec.tz_name or "Asia/Tehran",
        )
        path, _ = QFileDialog.getSaveFileName(
            self, _pt("save_word_title", self._lang), suggested_name, "Word Document (*.docx)"
        )
        if not path:
            return
        try:
            paper = str(self.cb_paper.currentData() or "A5")
            orient = str(self.cb_orientation.currentData() or "portrait")
            saved = export_spec_to_docx(spec, path, paper_size=paper, orientation=orient)
            QMessageBox.information(self, _pt("word_export_title", self._lang), f"{_pt('docx_saved', self._lang)}\n{saved}")
        except Exception as exc:
            QMessageBox.critical(self, _pt("docx_error", self._lang), str(exc))

    def _save_pdf(self) -> None:
        spec = self.current_spec()
        sec_key = spec.section_key if spec is not None else "Print"
        cal_mode = spec.calendar_mode if spec is not None else "jalali"
        tz_name = spec.tz_name if spec is not None else "Asia/Tehran"
        suggested_name = default_print_filename(
            f"Daqiq_{sec_key or 'Print'}",
            "pdf",
            calendar_mode=cal_mode or "jalali",
            tz_name=tz_name or "Asia/Tehran",
        )
        path, _ = QFileDialog.getSaveFileName(
            self, _pt("save_pdf_title", self._lang), suggested_name, "PDF Files (*.pdf)"
        )
        if not path:
            return
        try:
            paper = str(self.cb_paper.currentData() or "A5")
            orient = str(self.cb_orientation.currentData() or "portrait")
            render_html_to_pdf(
                self.current_html(), path, paper_size=paper, orientation=orient
            )
            QMessageBox.information(self, _pt("save_pdf_box_title", self._lang), f"{_pt('pdf_saved', self._lang)}\n{path}")
        except Exception as exc:
            QMessageBox.critical(self, _pt("pdf_error", self._lang), str(exc))

    def _print_document(self) -> None:
        dlg = QPrintDialog(self.printer, self)
        dlg.setWindowTitle(_pt("printer_select", self._lang))
        if dlg.exec() == QDialog.DialogCode.Accepted:
            render_html_to_printer(self.current_html(), self.printer, lang=self._lang)
            self.accept()

    def _release_preview_widgets(self) -> None:
        preview = getattr(self, "preview", None)
        if preview is not None:
            try:
                preview.hide()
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
