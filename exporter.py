# exporter_and_tests.py
import os
import json
from datetime import datetime
import jdatetime
from database import DatabaseManager, resolve_detailed_settlement_subtype
from utils import datetime_format
from utils import i18n as i18n_catalog
from utils_and_widgets import normalize_digits, strip_bidi_controls


def _get_openpyxl():
    """Deferred lazy import of openpyxl to eliminate startup latency."""
    import openpyxl
    from openpyxl.styles import Font, Alignment, PatternFill, Border, Side
    return openpyxl, Font, Alignment, PatternFill, Border, Side


def get_next_excel_filename(
    directory: str,
    prefix: str = "R",
    cal_type: str = "jalali",
    tz_name: str | None = None,
) -> str:
    """تولید نام فایل بر اساس تاریخ و ساعت فعال سیستم."""
    now_iso = datetime_format.now_utc_iso()
    formatted = datetime_format.format_timestamp_for_display(
        now_iso,
        cal_type=cal_type or "jalali",
        time_fmt="24h",
        tz_name=tz_name or datetime_format.DEFAULT_TIMEZONE,
    )
    compact = (
        normalize_digits(formatted)
        .replace("/", "")
        .replace("-", "")
        .replace(":", "")
        .replace(" ", "_")
    )
    if not compact:
        compact = (
            datetime_format.now_utc()
            .astimezone(datetime_format.resolve_timezone(tz_name or datetime_format.DEFAULT_TIMEZONE))
            .strftime("%Y%m%d_%H%M%S")
        )
    candidate = f"{prefix}{compact}.xlsx"
    return os.path.join(directory, candidate)


def _clean_excel_value(value):
    """Remove directional control characters without changing the logical value."""
    if value is None:
        return ""
    if isinstance(value, str):
        return strip_bidi_controls(value).strip()
    return value


def _rtl_report_title(shop_name: str, title: str) -> str:
    """Return clean report text; Excel applies paragraph direction contextually."""
    clean_shop_name = _clean_excel_value(shop_name)
    clean_title = _clean_excel_value(title)
    return f"{clean_shop_name} — {clean_title}" if clean_shop_name else clean_title


def _format_catalog_specs(specs: dict, category: str, catalog_config: dict) -> str:
    """Use the catalog's @reference rule in inventory exports as in the UI."""
    definitions = catalog_config.get("attributes", {}).get(category or "", [])
    by_name = {
        str(item.get("name") or "").strip(): item
        for item in definitions
        if isinstance(item, dict) and str(item.get("name") or "").strip()
    }
    values = {}
    order = []
    deferred = []
    for raw_name, raw_value in (specs or {}).items():
        name = str(raw_name).strip()
        value = str(raw_value or "").strip()
        if not name or not value:
            continue
        definition = by_name.get(name, {})
        title = str(definition.get("display_name") or definition.get("label") or "").strip()
        if title.startswith("@"):
            reference = title[1:].strip()
            if reference:
                deferred.append((reference, value))
            continue
        if name not in values:
            order.append(name)
            values[name] = value
        else:
            values[name] = f"{values[name]} {value}".strip()
    for reference, value in deferred:
        if reference not in values:
            order.append(reference)
            values[reference] = value
        else:
            values[reference] = f"{values[reference]} {value}".strip()
    rendered = []
    for name in order:
        definition = by_name.get(name, {})
        title = str(definition.get("display_name") or definition.get("label") or name).strip()
        if not title or title.startswith("@"):
            title = name
        rendered.append(f"{title}: {_clean_excel_value(values[name])}")
    return " | ".join(rendered)




def _style_worksheet_professional(ws, title: str, headers: list, data_rows: list, *, rtl: bool = True):
    """طراحی حرفه‌ای و چشم‌نواز جدول‌های اکسل با راست‌چین/چپ‌چین، رنگ‌بندی متناوب و عرض خودکار"""
    openpyxl, Font, Alignment, PatternFill, Border, Side = _get_openpyxl()
    ws.views.sheetView[0].rightToLeft = bool(rtl)
    col_count = max(1, len(headers))

    # ردیف ۱: سربرگ اصلی
    ws.merge_cells(start_row=1, start_column=1, end_row=1, end_column=col_count)
    title_cell = ws.cell(1, 1, title)
    title_cell.font = Font(name="Tahoma", size=13, bold=True, color="FFFFFF")
    title_cell.fill = PatternFill("solid", fgColor="1E3A8A")
    title_cell.alignment = Alignment(horizontal="center", vertical="center", readingOrder=2 if rtl else 1)
    ws.row_dimensions[1].height = 32

    # ردیف ۲: عناوین ستون‌ها
    ws.append([_clean_excel_value(value) for value in headers])
    ws.row_dimensions[2].height = 25
    header_fill = PatternFill("solid", fgColor="1E293B")
    header_font = Font(name="Tahoma", size=10, bold=True, color="FFFFFF")
    thin_border = Border(
        left=Side(style="thin", color="CBD5E1"),
        right=Side(style="thin", color="CBD5E1"),
        top=Side(style="thin", color="CBD5E1"),
        bottom=Side(style="thin", color="CBD5E1"),
    )

    for col_idx in range(1, col_count + 1):
        c = ws.cell(row=2, column=col_idx)
        c.fill = header_fill
        c.font = header_font
        c.alignment = Alignment(horizontal="center", vertical="center", wrap_text=True)
        c.border = thin_border

    # درج داده‌ها با رنگ‌بندی زبرا (متناوب)
    even_fill = PatternFill("solid", fgColor="F8FAFC")
    odd_fill = PatternFill("solid", fgColor="FFFFFF")
    body_font = Font(name="Tahoma", size=10, color="0F172A")

    for r_idx, r_vals in enumerate(data_rows, start=3):
        clean_values = [_clean_excel_value(value) for value in r_vals]
        ws.append(clean_values)
        ws.row_dimensions[r_idx].height = 22
        row_fill = even_fill if r_idx % 2 == 0 else odd_fill
        for c_idx in range(1, col_count + 1):
            cell = ws.cell(row=r_idx, column=c_idx)
            cell.font = body_font
            cell.fill = row_fill
            # Contextual reading direction prevents forced RTL on Latin-only cells.
            cell.alignment = Alignment(horizontal="center", vertical="center", readingOrder=0)
            cell.border = thin_border

    # تنظیم هوشمند عرض ستون‌ها
    for col_idx in range(1, col_count + 1):
        max_len = len(str(headers[col_idx - 1]))
        for r_idx in range(3, ws.max_row + 1):
            val_str = str(ws.cell(r_idx, col_idx).value or "")
            if len(val_str) > max_len:
                max_len = len(val_str)
        col_letter = openpyxl.utils.get_column_letter(col_idx)
        ws.column_dimensions[col_letter].width = min(max(max_len + 5, 13), 42)


# Partner-safe public inventory columns only (zero purchase costs, margins, profits, vendor/customer identities, or internal notes)
INVENTORY_EXPORT_AVAILABLE_COLUMNS = [
    ("code", "کد کالا"),
    ("batch_code", "کد مرجع کالا"),
    ("product_name", "نام کالا"),
    ("category", "دسته‌بندی"),
    ("subcategory", "زیرمجموعه"),
    ("brand_model", "برند و مدل"),
    ("specs", "مشخصات فنی کالا"),
    ("shipment_specs", "مشخصات فنی نهایی"),
    ("description", "توضیحات کالا"),
    ("colors", "رنگ‌های موجود"),
    ("stock", "موجودی قابل فروش"),
    ("suggested_price", "قیمت فروش پیشنهادی (تومان)"),
    ("batch_created_at", "زمان ثبت"),
    ("batch_updated_at", "آخرین ویرایش"),
]

INVENTORY_EXPORT_AVAILABLE_COLUMNS_EN = {
    "code": "Product Code",
    "batch_code": "Reference Code",
    "product_name": "Product Name",
    "category": "Category",
    "subcategory": "Subcategory",
    "brand_model": "Brand & Model",
    "specs": "Technical Specs",
    "shipment_specs": "Final Specs",
    "description": "Description",
    "colors": "Available Colors",
    "stock": "Available Stock",
    "suggested_price": "Proposed Selling Price (Toman)",
    "batch_created_at": "Created At",
    "batch_updated_at": "Last Updated",
}

RESTRICTED_PARTNER_COLUMNS = frozenset({
    "purchase_unit_price",
    "unit_purchase_price",
    "unit_cost_price",
    "extra_cost_total",
    "extra_cost_mode",
    "upgrade_cost_unit",
    "profit_pct",
    "default_profit_pct",
    "purchase_paid_amount",
    "purchase_status",
    "settlement_subtype",
    "check_due_date",
    "supplier",
    "buyer",
    "shipment_notes",
    "notes",
    "warranty_history",
    "purchase_invoice",
    "purchase_date",
    "initial_qty",
    "sold_qty",
    "returned_qty",
    "reorder_point",
    "serial_numbers",
})


def get_partner_export_column_label(key: str, lang: str = "fa") -> str:
    col_map = dict(INVENTORY_EXPORT_AVAILABLE_COLUMNS)
    if str(lang or "fa").strip().lower() == "en":
        return INVENTORY_EXPORT_AVAILABLE_COLUMNS_EN.get(key, col_map.get(key, key))
    return col_map.get(key, key)


def filter_safe_partner_columns(columns) -> list[str]:
    allowed = {k for k, _ in INVENTORY_EXPORT_AVAILABLE_COLUMNS}
    return [k for k in (columns or []) if k in allowed and k not in RESTRICTED_PARTNER_COLUMNS]


def export_safe_inventory_excel(
    db: DatabaseManager,
    file_path: str,
    shop_name: str = "",
    included_columns=None,
    *,
    lang: str | None = None,
):
    """Partner-safe inventory Excel export strictly excluding purchase cost, profit, margin, supplier, and private notes."""
    # Service-boundary RBAC enforcement (§6.9)
    if hasattr(db, "get_acting_employee") and db.get_acting_employee() is not None:
        db.require_permission("inventory_export.export", "خروجی موجودی همکار")
        if hasattr(db, "get_visible_employee_ids") and db.get_visible_employee_ids() is not None:
            raise PermissionError("کاربران با دامنه دسترسی محدود مجاز به تهیه خروجی جامع همکار نیستند.")

    eff_lang = str(
        lang
        or (db.get_setting("app_language", "") if hasattr(db, "get_setting") else "")
        or getattr(db, "cfg", {}).get("language", "fa")
        or "fa"
    ).strip().lower()
    if eff_lang not in ("fa", "en"):
        eff_lang = "fa"

    col_map = dict(INVENTORY_EXPORT_AVAILABLE_COLUMNS)
    default_cols = ["code", "batch_code", "category", "subcategory", "brand_model", "specs"]
    if included_columns is None:
        try:
            saved_raw = db.get_setting("colleague_inventory_export_columns", "[]")
            parsed = json.loads(saved_raw or "[]")
            selected_columns = list(dict.fromkeys(k for k in parsed if k in col_map)) if isinstance(parsed, list) else []
        except Exception:
            selected_columns = []
        if not selected_columns:
            selected_columns = list(default_cols)
    else:
        requested = list(dict.fromkeys(str(k or "").strip() for k in (included_columns or []) if str(k or "").strip()))
        blocked = [k for k in requested if k in RESTRICTED_PARTNER_COLUMNS or k not in col_map]
        if blocked:
            raise PermissionError(
                f"ستون(های) غیرمجاز یا محرمانه در خروجی موجودی همکار مجاز نیست: {', '.join(blocked)}"
            )
        selected_columns = requested
        if not selected_columns:
            raise ValueError("Select at least one inventory export column.")

    headers = [get_partner_export_column_label(k, eff_lang) for k in selected_columns]
    catalog_config = db.get_product_catalog_config()
    cal_type = str(
        (db.get_setting("calendar_format", "") if hasattr(db, "get_setting") else "")
        or getattr(db, "cfg", {}).get("calendar_type", "jalali")
        or "jalali"
    )
    time_fmt = str(
        (db.get_setting("time_format", "") if hasattr(db, "get_setting") else "")
        or getattr(db, "cfg", {}).get("time_format", "24h")
        or "24h"
    )
    tz_name = datetime_format.normalize_timezone_name(
        (db.get_setting("display_timezone", "") if hasattr(db, "get_setting") else "")
        or getattr(db, "cfg", {}).get("display_timezone", "")
        or (db.get_setting("business_timezone", "") if hasattr(db, "get_setting") else "")
        or getattr(db, "cfg", {}).get("business_timezone", datetime_format.DEFAULT_TIMEZONE)
    )

    with db.get_connection() as conn:
        rows = conn.execute("""
            SELECT
                p.code,
                p.name AS product_name,
                p.category,
                p.sub_category,
                p.brand,
                p.model,
                p.description,
                p.specs_json,
                b.batch_code,
                b.final_specs,
                b.initial_specs,
                b.colors_json,
                b.suggested_sell_price,
                b.remaining_qty,
                b.created_at AS batch_created_at,
                b.updated_at AS batch_updated_at
            FROM batches b
            JOIN products p ON p.id = b.product_id
            WHERE p.is_active = 1 AND b.remaining_qty > 0
            ORDER BY COALESCE(b.updated_at, b.created_at) DESC, b.id DESC
        """).fetchall()

    data_rows = []
    for row in rows:
        try:
            product_specs = json.loads(row["specs_json"] or "{}")
        except (TypeError, ValueError, json.JSONDecodeError):
            product_specs = {}
        if not isinstance(product_specs, dict):
            product_specs = {}
        product_specs_text = _format_catalog_specs(
            product_specs, row["category"], catalog_config
        )
        shipment_specs = str(row["final_specs"] or row["initial_specs"] or "").strip()
        try:
            shipment_spec_data = json.loads(shipment_specs) if shipment_specs.startswith("{") else None
        except (TypeError, ValueError, json.JSONDecodeError):
            shipment_spec_data = None
        if isinstance(shipment_spec_data, dict):
            shipment_specs = _format_catalog_specs(
                shipment_spec_data, row["category"], catalog_config
            )
        try:
            colors = json.loads(row["colors_json"] or "[]")
        except (TypeError, ValueError, json.JSONDecodeError):
            colors = []
        if not isinstance(colors, list):
            colors = [str(colors)] if colors else []

        values = {
            "code": row["code"],
            "batch_code": row["batch_code"],
            "product_name": row["product_name"] or "-",
            "category": row["category"] or ("Other" if eff_lang == "en" else "سایر موارد"),
            "subcategory": row["sub_category"] or "-",
            "brand_model": (
                f"{row['brand'] or ''} {row['model'] or ''}".strip()
                or row["product_name"]
            ),
            "description": row["description"] or "-",
            "specs": product_specs_text or "-",
            "shipment_specs": shipment_specs or "-",
            "colors": ("، " if eff_lang != "en" else ", ").join(str(value) for value in colors) or "-",
            "stock": int(row["remaining_qty"] or 0),
            "suggested_price": int(row["suggested_sell_price"] or 0),
            "batch_created_at": datetime_format.format_timestamp_for_display(
                str(row["batch_created_at"] or ""),
                cal_type=cal_type,
                time_fmt=time_fmt,
                tz_name=tz_name,
            ) if row["batch_created_at"] else "-",
            "batch_updated_at": datetime_format.format_timestamp_for_display(
                str(row["batch_updated_at"] or ""),
                cal_type=cal_type,
                time_fmt=time_fmt,
                tz_name=tz_name,
            ) if row["batch_updated_at"] else "-",
        }
        data_rows.append([values[key] for key in selected_columns])

    openpyxl, Font, Alignment, PatternFill, Border, Side = _get_openpyxl()
    wb = openpyxl.Workbook()
    ws = wb.active
    ws.title = "Partner Inventory" if eff_lang == "en" else "موجودی همکار"
    title_lbl = "Partner Inventory Catalog" if eff_lang == "en" else "خروجی موجودی همکار"
    report_title = _rtl_report_title(shop_name, title_lbl)
    _style_worksheet_professional(ws, report_title, headers, data_rows, rtl=(eff_lang != "en"))
    wb.save(file_path)


def export_table_to_excel(
    title: str,
    headers: list,
    data_rows: list,
    file_path: str,
    summary_text: str = "",
    shop_name: str = "",
    *,
    lang: str = "fa",
    db=None,
    employee: dict | None = None,
    restricted_columns: set | list | tuple | None = None,
    required_permission: str | None = None,
):
    """خروجی اکسل کامل و استایل‌دهی شده برای گزارش‌های جامع با کنترل دسترسی در مرز سرویس"""
    eff_lang = "en" if str(lang or "fa").strip().lower() == "en" else "fa"
    is_rtl = eff_lang != "en"

    # Service-boundary RBAC enforcement (independent of UI visibility)
    blocked_cols = {str(c).strip() for c in (restricted_columns or ()) if str(c or "").strip()}
    if db is not None:
        acting_emp = employee
        if acting_emp is None and hasattr(db, "get_acting_employee"):
            try:
                acting_emp = db.get_acting_employee()
            except Exception:
                acting_emp = None
        if acting_emp:
            grants = set()
            if hasattr(db, "get_employee_permission_grants"):
                grants = set(db.get_employee_permission_grants(acting_emp) or ())
            perm_policy = str(acting_emp.get("permissions") or "").strip()
            is_admin = perm_policy in ("all", "دسترسی کامل")
            if not is_admin:
                if required_permission and required_permission not in grants:
                    raise PermissionError(f"Missing required export permission: {required_permission}")
                if "batches.view" not in grants:
                    blocked_cols.update({
                        "قیمت خرید واحد", "بهای تمام‌شده واحد", "بهای تمام‌شده واحد فروش",
                        "هزینه ارتقا واحد", "کل بهای تمام‌شده محموله", "میانگین بهای تمام‌شده",
                        "بهای تمام‌شده / هزینه جانبی", "درصد سود (%) محموله", "درصد بازدهی سرمایه (%)",
                        "بهای کل محموله (تومان)", "هزینه جانبی کل", "پرداخت‌شده خرید",
                        "مانده بدهی خرید", "تأمین‌کننده", "مسئول خرید",
                    })
                if "dashboard.metric.profit_today" not in grants:
                    blocked_cols.update({
                        "سود واحد", "سود کل", "سود هر واحد", "سود کل فروش",
                        "سود خالص (تومان)", "سود خالص خدمت", "سود خالص خدمات (تومان)", "سود محقق‌شده (تومان)",
                        "سود محقق‌شده فعلی", "سود بالقوه موجودی باقی‌مانده",
                        "کل سود پیش‌بینی‌شده محموله", "سود ناخالص تجمعی (تومان)",
                        "سود حاصل از فروش (تومان)", "مجموع سودآوری برای فروشگاه (تومان)",
                        "سود فروش (تومان)", "سود خدمات (تومان)", "مجموع سودآوری (تومان)",
                        "درصد سود (%)", "درصد سود (%) محموله", "درصد بازدهی سرمایه (%)",
                    })
    if blocked_cols and headers:
        keep_idx = []
        for idx, h in enumerate(headers):
            h_str = str(h or "").strip()
            h_fa = i18n_catalog.translate_ui_text(h_str, "fa").strip()
            if h_str not in blocked_cols and h_fa not in blocked_cols:
                keep_idx.append(idx)
        headers = [headers[i] for i in keep_idx]
        data_rows = [[r[i] if i < len(r) else "" for i in keep_idx] for r in data_rows]
        if not headers:
            raise PermissionError("No permitted columns available for export.")

    openpyxl, Font, Alignment, PatternFill, Border, Side = _get_openpyxl()
    wb = openpyxl.Workbook()
    ws = wb.active
    ws.title = "Comprehensive Report" if eff_lang == "en" else "گزارش جامع"
    ws.views.sheetView[0].rightToLeft = is_rtl

    out_headers = [i18n_catalog.translate_ui_text(str(h), eff_lang) if eff_lang == "en" else h for h in headers]
    out_summary = i18n_catalog.translate_ui_text(summary_text, eff_lang) if (summary_text and eff_lang == "en") else summary_text
    out_title = i18n_catalog.translate_ui_text(title, eff_lang) if eff_lang == "en" else title

    col_count = max(1, len(out_headers))
    ws.merge_cells(start_row=1, start_column=1, end_row=1, end_column=col_count)
    report_title = _rtl_report_title(shop_name, out_title)
    title_cell = ws.cell(1, 1, report_title)
    title_cell.font = Font(name="Tahoma", size=13, bold=True, color="FFFFFF")
    title_cell.fill = PatternFill("solid", fgColor="1E3A8A")
    title_cell.alignment = Alignment(horizontal="center", vertical="center", readingOrder=2 if is_rtl else 1)
    ws.row_dimensions[1].height = 32

    start_data_row = 3
    if out_summary:
        ws.merge_cells(start_row=2, start_column=1, end_row=2, end_column=col_count)
        sum_cell = ws.cell(2, 1, _clean_excel_value(out_summary))
        sum_cell.font = Font(name="Tahoma", size=10, bold=True, color="1E3A8A")
        sum_cell.fill = PatternFill("solid", fgColor="DBEAFE")
        sum_cell.alignment = Alignment(horizontal="center", vertical="center", readingOrder=2 if is_rtl else 1)
        ws.row_dimensions[2].height = 22
        start_data_row = 4

    header_row_idx = start_data_row - 1
    ws.append([_clean_excel_value(value) for value in out_headers])
    ws.row_dimensions[header_row_idx].height = 25

    header_fill = PatternFill("solid", fgColor="1E293B")
    header_font = Font(name="Tahoma", size=10, bold=True, color="FFFFFF")
    thin_border = Border(
        left=Side(style="thin", color="CBD5E1"),
        right=Side(style="thin", color="CBD5E1"),
        top=Side(style="thin", color="CBD5E1"),
        bottom=Side(style="thin", color="CBD5E1"),
    )

    for c_idx in range(1, col_count + 1):
        cell = ws.cell(header_row_idx, c_idx)
        cell.font = header_font
        cell.fill = header_fill
        cell.alignment = Alignment(horizontal="center", vertical="center", wrap_text=True)
        cell.border = thin_border

    even_fill = PatternFill("solid", fgColor="F8FAFC")
    odd_fill = PatternFill("solid", fgColor="FFFFFF")
    body_font = Font(name="Tahoma", size=10, color="0F172A")

    for r_idx, r_vals in enumerate(data_rows, start=start_data_row):
        clean_values = [_clean_excel_value(value) for value in r_vals]
        ws.append(clean_values)
        ws.row_dimensions[r_idx].height = 22
        row_fill = even_fill if (r_idx - start_data_row) % 2 == 1 else odd_fill
        for c_idx in range(1, col_count + 1):
            cell = ws.cell(row=r_idx, column=c_idx)
            cell.font = body_font
            cell.fill = row_fill
            cell.alignment = Alignment(horizontal="center", vertical="center", readingOrder=0)
            cell.border = thin_border

    for col_idx in range(1, col_count + 1):
        max_len = len(str(out_headers[col_idx - 1]))
        for r_idx in range(start_data_row, ws.max_row + 1):
            val_str = str(ws.cell(r_idx, col_idx).value or "")
            if len(val_str) > max_len:
                max_len = len(val_str)
        col_letter = openpyxl.utils.get_column_letter(col_idx)
        ws.column_dimensions[col_letter].width = min(max(max_len + 5, 13), 42)

    wb.save(file_path)
