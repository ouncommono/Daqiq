# database.py
from __future__ import annotations
import os
from typing import Any, Dict, List, Optional, Sequence, Set, Tuple
import sys
import json
import re
import threading
try:
    import sqlcipher3 as sqlite3
    HAS_SQLCIPHER = True
except ImportError:
    import sqlite3
    HAS_SQLCIPHER = False
import hmac
import secrets
import shutil
import jdatetime
import time
import hashlib
import random
from decimal import Decimal, ROUND_HALF_EVEN
from utils import datetime_format
from utils import settlement as settlement_domain
from utils import pricing as pricing_domain
from utils.datetime_format import chronological_sort_key


class IncompatibleDatabaseError(RuntimeError):
    """Raised when an existing SQLite database does not match the v5.1.6 schema contract."""


def get_live_app_version() -> str:
    """Resolve the running application's live version string from VERSION."""
    candidates = []
    try:
        from utils.paths import get_resource_path
        candidates.append(str(get_resource_path("VERSION")))
    except Exception:
        pass
    candidates.append(os.path.join(os.path.dirname(os.path.abspath(__file__)), "VERSION"))
    for ver_path in candidates:
        try:
            if os.path.isfile(ver_path):
                with open(ver_path, "r", encoding="utf-8") as vf:
                    text = vf.read().strip()
                if text:
                    return text
        except OSError:
            pass
    return "5.1.6"


APP_VERSION = get_live_app_version()
# SQLite database schema version written into PRAGMA user_version and settings.schema_version.
# Strictly independent from semantic APP_VERSION per ADR-013; v5.1.6 freezes schema 516.
SCHEMA_VERSION = 516
# app_config.json configuration format version (distinct from SQLite DB SCHEMA_VERSION).
CONFIG_SCHEMA_VERSION = 2


class ReadOnlyGraceError(PermissionError):
    """Raised when a mutating operation is attempted during a read-only license grace period."""


class ConcurrencyConflictError(RuntimeError):
    """Raised when optimistic concurrency control detects a newer row_version in SQLite."""

    def __init__(
        self,
        entity: str,
        record_id: int,
        expected_version: int,
        actual_version: int,
        live_row: dict = None,
        message: str = "",
    ):
        self.entity = entity
        self.record_id = record_id
        self.expected_version = expected_version
        self.actual_version = actual_version
        self.live_row = dict(live_row or {})
        self.message_fa = message or (
            "این رکورد هم‌زمان توسط کاربر یا سیستم دیگری در شبکه تغییر کرده است."
        )
        super().__init__(self.message_fa)


class InsufficientStockError(ValueError):
    """Raised when atomic stock deduction finds insufficient remaining quantity."""

    def __init__(
        self,
        available_qty: int,
        requested_qty: int,
        batch_code: str = "",
        concurrent_modified: bool = False,
        message: str = "",
    ):
        self.available_qty = int(available_qty)
        self.requested_qty = int(requested_qty)
        self.batch_code = str(batch_code or "")
        self.concurrent_modified = bool(concurrent_modified)
        self.message_fa = message or (
            f"موجودی محموله «{self.batch_code}» کافی نیست. موجودی فعلی: {self.available_qty}، درخواستی: {self.requested_qty}"
        )
        super().__init__(self.message_fa)


class DuplicateInvoiceConflictError(RuntimeError):
    """Raised when saving an invoice/batch whose unique number already exists on LAN or DB."""

    def __init__(
        self,
        invoice_kind: str,
        conflict_field: str,
        duplicate_value: str,
        suggested_next_number: str,
        existing_version: int = 1,
        existing_summary: Optional[dict] = None,
        stale_replace: bool = False,
        message: str = "",
    ):
        self.invoice_kind = str(invoice_kind or "sale")
        self.conflict_field = str(conflict_field or "invoice_number")
        self.duplicate_value = str(duplicate_value or "")
        self.suggested_next_number = str(suggested_next_number or "")
        self.existing_version = int(existing_version or 1)
        self.existing_summary = dict(existing_summary or {})
        self.stale_replace = bool(stale_replace)
        self.message_fa = message or (
            f"شماره «{self.duplicate_value}» قبلاً ثبت شده است (نسخه {self.existing_version}). "
            f"شماره بعدی پیشنهادی: {self.suggested_next_number}"
        )
        super().__init__(self.message_fa)


DEFAULT_ACCESS_LEVELS = [
    {"name": "دسترسی کامل (مدیر کل)", "policy": "دسترسی کامل (مدیر کل)"},
    {"name": "مدیر ارشد (بدون مدیریت کارکنان)", "policy": "مدیر ارشد (بدون مدیریت کارکنان)"},
    {"name": "سرپرست عملیات (گزارش‌های محدود به عملکرد خود)", "policy": "سرپرست عملیات (گزارش‌های محدود به عملکرد خود)"},
    {"name": "فروش و خدمات (گزارش محدود به عملکرد خود)", "policy": "فروش و خدمات (گزارش محدود به عملکرد خود)"},
    {"name": "ثبت خرید و انبارداری (گزارش محدود به خریدهای خود)", "policy": "ثبت خرید و انبارداری (گزارش محدود به خریدهای خود)"},
]

DASHBOARD_PERMISSION_ACTIONS = [
    ("metric.sales_today", "فروش امروز"),
    ("metric.profit_today", "سود فروش امروز"),
    ("metric.sales_count_today", "تعداد فروش امروز"),
    ("metric.purchase_today", "خرید امروز"),
    ("metric.total_stock", "کل موجودی انبار"),
    ("metric.low_stock_count", "تعداد کالاهای کم‌موجود"),
    ("metric.supplier_debt", "بدهی تأمین‌کنندگان"),
    ("metric.service_profit_today", "سود خدمات امروز"),
    ("table.low_stock", "جدول هشدار موجودی"),
    ("table.employee_performance", "جدول عملکرد فروشندگان"),
]

PERMISSION_GROUPS = [
    (
        "داشبورد", "dashboard",
        [("view", "مشاهده")] + DASHBOARD_PERMISSION_ACTIONS,
    ),
    ("مدیریت کالاها", "products", [
        ("view", "مشاهده"), ("create", "ثبت"), ("edit", "ویرایش"), ("delete", "حذف"),
    ]),
    ("ثبت خرید و محموله‌ها", "batches", [
        ("view", "مشاهده"), ("create", "ثبت"), ("edit", "ویرایش"), ("delete", "حذف"),
    ]),
    ("ثبت فروش", "sales", [
        ("view", "مشاهده"), ("create", "ثبت"), ("edit", "ویرایش"), ("delete", "حذف"),
    ]),
    ("پیش‌فاکتورها", "proforma", [
        ("view", "مشاهده"), ("create", "ثبت"), ("edit", "ویرایش"), ("delete", "حذف"),
    ]),
    ("میز خدمت", "services", [
        ("view", "مشاهده"), ("create", "ثبت"), ("edit", "ویرایش"), ("delete", "حذف"),
    ]),
    ("ارتقای کالا", "upgrades", [
        ("view", "مشاهده"), ("create", "ثبت"), ("edit", "ویرایش"), ("delete", "حذف"),
    ]),
    ("تأمین‌کنندگان و پرداخت‌ها", "suppliers", [
        ("view", "مشاهده"), ("create", "ثبت"), ("edit", "ویرایش"), ("delete", "حذف"),
    ]),
    ("مشتریان و اقساط", "customers", [
        ("view", "مشاهده"), ("create", "ثبت"), ("edit", "ویرایش"), ("delete", "حذف"),
    ]),
    ("گزارش‌های جامع", "reports", [
        ("view", "مشاهده"), ("export", "خروجی اکسل"),
    ]),
    ("گزارش‌های نموداری", "charts", [
        ("view", "مشاهده"), ("export", "خروجی تصویر/چاپ"),
    ]),
    ("مدیریت کاربران", "employees", [
        ("view", "مشاهده"), ("create", "افزودن"), ("edit", "ویرایش"),
        ("delete", "حذف"), ("manage_access", "مدیریت سطوح دسترسی"),
    ]),
    ("تنظیمات", "settings", [
        ("view", "مشاهده"), ("edit", "ویرایش تنظیمات"),
        ("manage_database", "مدیریت پایگاه داده و پشتیبان"),
        ("manage_access", "مدیریت مجوزها"),
    ]),
    ("خروجی موجودی همکار", "inventory_export", [("export", "تهیه خروجی")]),
]

ALL_PERMISSION_KEYS = tuple(
    f"{module}.{action}"
    for _title, module, actions in PERMISSION_GROUPS
    for action, _label in actions
)

ROLE_PERMISSION_PRESETS = {
    "دسترسی کامل (مدیر کل)": list(ALL_PERMISSION_KEYS),
    "مدیر ارشد (بدون مدیریت کارکنان)": [
        key for key in ALL_PERMISSION_KEYS
        if not key.startswith("employees.")
    ],
    "سرپرست عملیات (گزارش‌های محدود به عملکرد خود)": [
        "dashboard.view",
        "dashboard.metric.sales_today", "dashboard.metric.profit_today",
        "dashboard.metric.sales_count_today", "dashboard.metric.purchase_today",
        "dashboard.metric.total_stock", "dashboard.metric.low_stock_count",
        "dashboard.metric.supplier_debt", "dashboard.metric.service_profit_today",
        "dashboard.table.low_stock", "dashboard.table.employee_performance",
        "products.view", "batches.view", "sales.view", "proforma.view", "customers.view",
        "services.view", "upgrades.view", "reports.view", "charts.view",
    ],
    "فروش و خدمات (گزارش محدود به عملکرد خود)": [
        "dashboard.view",
        "dashboard.metric.sales_today", "dashboard.metric.profit_today",
        "dashboard.metric.sales_count_today", "dashboard.metric.service_profit_today",
        "dashboard.table.employee_performance",
        "sales.view", "sales.create", "sales.edit",
        "proforma.view", "proforma.create", "proforma.edit",
        "customers.view", "customers.create", "customers.edit",
        "services.view", "services.create", "services.edit", "reports.view", "charts.view",
    ],
    "ثبت خرید و انبارداری (گزارش محدود به خریدهای خود)": [
        "dashboard.view",
        "dashboard.metric.purchase_today", "dashboard.metric.total_stock",
        "dashboard.metric.low_stock_count", "dashboard.metric.supplier_debt",
        "dashboard.table.low_stock",
        "products.view", "batches.view", "batches.create",
        "batches.edit", "suppliers.view", "reports.view",
    ],
}


def _norm_access_label(value: str) -> str:
    return " ".join(str(value or "").replace("\u200c", " ").split()).strip().casefold()


def is_network_database_path(db_path: str) -> bool:
    """Return True when db_path points to an SMB/UNC share or Windows mapped network drive."""
    raw = str(db_path or "").strip()
    if not raw:
        return False
    if raw.startswith("\\\\") or raw.startswith("//") or raw.lower().startswith("file:////"):
        return True
    try:
        abs_path = os.path.abspath(raw)
        if abs_path.startswith("\\\\") or abs_path.startswith("//"):
            return True
        if sys.platform == "win32":
            drive, _ = os.path.splitdrive(abs_path)
            if drive and len(drive) == 2 and drive[1] == ":":
                import ctypes
                DRIVE_REMOTE = 4
                drive_type = ctypes.windll.kernel32.GetDriveTypeW(drive + "\\")
                if drive_type == DRIVE_REMOTE:
                    return True
    except Exception:
        pass
    return False


ROW_VERSION_TABLES = (
    "employees",
    "suppliers",
    "customers",
    "products",
    "batches",
    "upgrades",
    "sales",
    "service_catalog",
    "service_records",
    "payments",
    "installment_plans",
    "installment_payments",
    "supplier_installment_plans",
    "supplier_installment_payments",
    "checks",
    "invoice_headers",
    "proforma_invoices",
    "proforma_items",
    "settlement_bundles",
)

SQLITE_INTEGER_MIN = -(1 << 63)
SQLITE_INTEGER_MAX = (1 << 63) - 1

# New v4 databases have a deliberate, testable physical column order. Application
# SQL uses named columns; this contract protects all positional consumers.
EXPECTED_SCHEMA_COLUMNS = {
    "settings": ("key", "value"),
    "employees": ("id", "name", "role", "phone", "is_active", "permissions", "password", "created_at", "updated_at", "last_login_at", "row_version"),
    "access_level_data_scopes": ("access_level_name", "mode"),
    "access_level_scope_levels": ("access_level_name", "selected_access_level_name"),
    "access_level_scope_users": ("access_level_name", "employee_id"),
    "suppliers": ("id", "name", "phone", "address", "notes", "created_at", "updated_at", "row_version"),
    "customers": ("id", "name", "phone", "notes", "created_at", "updated_at", "row_version", "national_id", "address", "last_modified_by", "last_modified_at"),
    "products": ("id", "code", "serial_number", "name", "category", "sub_category", "brand", "model", "specs_json", "description", "reorder_point", "default_profit_pct", "is_active", "created_at", "updated_at", "row_version"),
    "batches": ("id", "batch_code", "product_id", "serial_numbers", "supplier_id", "buyer_employee_id", "invoice_number", "purchase_date", "initial_qty", "sold_qty", "returned_qty", "remaining_qty", "unit_purchase_price", "extra_cost_total", "upgrade_cost_unit", "unit_cost_price", "suggested_sell_price", "profit_pct", "paid_amount", "settlement_status", "colors_json", "initial_specs", "final_specs", "supplier_name_snapshot", "notes", "created_at", "updated_at", "row_version", "settlement_subtype", "check_due_date", "check_status", "purchase_invoice_code", "payment_type"),
    "upgrades": ("id", "target_batch_id", "part_batch_id", "technician_id", "target_qty", "part_qty_used", "stock_deducted_qty", "part_unit_cost", "labor_cost_unit", "added_cost_unit", "upgrade_date", "serial_number", "manual_part_description", "old_specs", "new_specs", "notes", "created_at", "updated_at", "row_version"),
    "sales": ("id", "invoice_number", "product_id", "batch_id", "serial_number", "seller_employee_id", "customer_name", "customer_phone", "qty", "returned_qty", "suggested_unit_price", "actual_unit_price", "unit_cost_price", "unit_discount", "total_discount", "price_Markup_unit", "unit_profit", "total_profit", "total_amount", "paid_amount", "settlement_status", "sale_datetime", "warranty_company", "warranty_start", "warranty_months", "warranty_days", "warranty_end", "specifications", "colors_json", "notes", "created_at", "updated_at", "row_version", "customer_id", "payment_type", "settlement_subtype", "check_due_date", "check_status", "extra_cost_share"),
    "service_catalog": ("id", "code", "service_type", "name", "default_fee", "default_side_cost", "description", "is_active", "created_at", "updated_at", "row_version"),
    "service_price_history": ("id", "service_id", "change_date", "old_fee", "new_fee", "created_at", "updated_at"),
    "service_records": ("id", "invoice_number", "service_id", "seller_employee_id", "technician_employee_id", "service_type", "service_name", "customer_name", "historical_tariff", "service_fee", "side_cost", "paid_amount", "net_profit", "settlement_status", "service_datetime", "description", "created_at", "updated_at", "row_version", "settlement_subtype", "check_due_date", "check_status", "customer_phone", "customer_id", "payment_type", "extra_cost_share", "qty", "unit_service_fee"),
    "payments": ("id", "ref_type", "ref_id", "amount", "payment_date", "notes", "created_at", "updated_at", "row_version"),
    "audit_logs": ("id", "action_time", "action_type", "details", "created_at", "updated_at"),
    "installment_plans": ("id", "sale_id", "customer_id", "total_bill", "down_payment", "financed_amount", "installment_count", "interval_days", "start_due_date", "status", "notes", "last_modified_by", "last_modified_at", "created_at", "updated_at", "row_version", "first_installment_paid", "ref_type", "service_record_id", "due_timezone"),
    "installment_payments": ("id", "plan_id", "installment_no", "due_date", "due_amount", "paid_amount", "paid_date", "status", "notes", "last_modified_by", "last_modified_at", "created_at", "updated_at", "row_version", "due_timezone"),
    "supplier_installment_plans": ("id", "purchase_invoice_code", "batch_id", "supplier_id", "total_bill", "down_payment", "financed_amount", "installment_count", "interval_days", "start_due_date", "status", "notes", "last_modified_by", "last_modified_at", "created_at", "updated_at", "row_version", "first_installment_paid", "due_timezone"),
    "supplier_installment_payments": ("id", "plan_id", "installment_no", "due_date", "due_amount", "paid_amount", "paid_date", "status", "notes", "last_modified_by", "last_modified_at", "created_at", "updated_at", "row_version", "due_timezone"),
    "checks": ("id", "direction", "ref_type", "ref_id", "invoice_number", "customer_id", "supplier_id", "party_name", "party_phone", "check_number", "amount", "due_date", "status", "cleared_date", "notes", "last_modified_by", "last_modified_at", "created_at", "updated_at", "row_version", "due_timezone"),
    "invoice_headers": ("id", "invoice_kind", "invoice_number", "party_id", "party_name", "party_phone", "operator_id", "total_amount", "paid_amount", "settlement_status", "settlement_subtype", "check_due_date", "check_status", "first_installment_paid", "item_count", "invoice_datetime", "notes", "last_modified_by", "last_modified_at", "created_at", "updated_at", "row_version", "extra_cost_total", "extra_cost_mode", "timezone_snapshot"),
    "proforma_invoices": ("id", "proforma_number", "customer_id", "customer_name", "customer_phone", "seller_employee_id", "proforma_datetime", "valid_until", "status", "converted_sale_invoice", "total_amount", "notes", "last_modified_by", "last_modified_at", "created_at", "updated_at", "row_version", "extra_cost_total", "payment_type", "settlement_status", "settlement_subtype", "paid_amount", "check_due_date", "check_status", "first_installment_paid", "installment_count", "installment_interval_days", "installment_start_due", "converted_service_invoice", "extra_cost_mode", "timezone_snapshot"),
    "proforma_items": ("id", "proforma_id", "line_no", "product_id", "batch_id", "qty", "suggested_unit_price", "actual_unit_price", "line_total", "serial_number", "warranty_company", "warranty_start", "warranty_months", "warranty_days", "warranty_end", "specifications", "colors_json", "notes", "created_at", "updated_at", "row_version", "item_kind", "service_id", "service_type", "service_name", "side_cost", "extra_cost_share", "settlement_status", "settlement_subtype", "paid_amount", "payment_type", "check_due_date", "check_status"),
    "settlement_bundles": ("id", "ref_type", "invoice_number", "direction", "total_amount", "settled_paid", "unpaid_balance", "overpaid_credit", "progress_state", "timing_state", "payment_method_label", "components_json", "last_modified_by", "last_modified_at", "created_at", "updated_at", "row_version"),
    "payment_events": ("id", "event_uid", "ref_type", "ref_id", "invoice_number", "component_id", "event_type", "method", "amount", "affects_settled", "direction", "party_id", "occurred_at_utc", "due_date", "due_at_utc", "operator_id", "operator_name", "reference", "note", "linked_event_id", "check_id", "installment_slot_id", "timezone_snapshot", "due_timezone", "created_at", "updated_at"),
}

def validate_schema_column_order(conn):
    """Fail fast when a database does not match the exact v5.1.6 column contract."""
    for table_name, expected_columns in EXPECTED_SCHEMA_COLUMNS.items():
        actual_columns = tuple(
            row["name"] for row in conn.execute(f"PRAGMA table_info({table_name})")
        )
        if actual_columns == expected_columns:
            continue
        raise IncompatibleDatabaseError(
            f"ساختار ستون‌های جدول {table_name} با قرارداد نسخه {APP_VERSION} سازگار نیست."
        )


def round_integer_division(numerator, denominator):
    """Delegate integer round-half-to-even division to the canonical pricing engine."""
    denominator = int(denominator)
    if denominator <= 0:
        raise ValueError("مقسوم‌علیه باید بزرگ‌تر از صفر باشد.")
    return pricing_domain.round_integer_division(int(numerator), denominator)


def round_percentage_amount(amount, percentage):
    """Apply a margin percentage (`100 + pct`) via the canonical pricing engine."""
    multiplier = Decimal(100) + Decimal(str(percentage))
    return pricing_domain.round_percentage_amount(int(amount), multiplier)


def get_app_data_dir():
    base = os.environ.get("APPDATA") or os.path.expanduser("~")
    path = os.path.join(base, "Daqiq")
    os.makedirs(path, exist_ok=True)
    return path


def get_windows_documents_path():
    """Dynamically resolve the user's OS-registered Windows Documents directory."""
    if sys.platform == "win32":
        try:
            import ctypes
            from ctypes import wintypes
            class GUID(ctypes.Structure):
                _fields_ = [
                    ("Data1", wintypes.DWORD),
                    ("Data2", wintypes.WORD),
                    ("Data3", wintypes.WORD),
                    ("Data4", wintypes.BYTE * 8)
                ]
            # FOLDERID_Documents: {FDD39AD0-238F-46AF-ADB4-6C85480369C7}
            guid_documents = GUID(
                0xFDD39AD0, 0x238F, 0x46AF,
                (wintypes.BYTE * 8)(0xAD, 0xB4, 0x6C, 0x85, 0x48, 0x03, 0x69, 0xC7)
            )
            sh_get_known_folder_path = ctypes.windll.shell32.SHGetKnownFolderPath
            sh_get_known_folder_path.argtypes = [
                ctypes.POINTER(GUID), wintypes.DWORD, wintypes.HANDLE, ctypes.POINTER(ctypes.c_wchar_p)
            ]
            sh_get_known_folder_path.restype = ctypes.c_long
            path_ptr = ctypes.c_wchar_p()
            try:
                res = sh_get_known_folder_path(ctypes.byref(guid_documents), 0, 0, ctypes.byref(path_ptr))
                if res == 0 and path_ptr.value:
                    return os.path.normpath(path_ptr.value)
            finally:
                if path_ptr.value:
                    ole32 = ctypes.windll.ole32
                    ole32.CoTaskMemFree.argtypes = [ctypes.c_void_p]
                    ole32.CoTaskMemFree.restype = None
                    ole32.CoTaskMemFree(path_ptr)
        except Exception:
            pass
        try:
            from PySide6.QtCore import QStandardPaths
            loc = QStandardPaths.writableLocation(QStandardPaths.DocumentsLocation)
            if loc:
                return os.path.normpath(loc)
        except Exception:
            pass
    return os.path.join(os.path.expanduser("~"), "Documents")


def get_default_database_dir():
    """Return the user's Documents/Daqiq directory for the default store database."""
    documents_dir = get_windows_documents_path()
    path = os.path.join(documents_dir, "Daqiq")
    os.makedirs(path, exist_ok=True)
    return path


def get_default_database_path():
    return os.path.join(get_default_database_dir(), "Daqiq.db")


def resolve_new_database_filename(base_dir=None, known_paths=None) -> str:
    """Enforce REQ-2 sequential database naming:
    - If 'Daqiq.db' does NOT exist -> select 'Daqiq.db'.
    - If 'Daqiq.db' EXISTS -> find the next available sequential filename:
      'Daqiq_2.db', 'Daqiq_3.db', 'Daqiq_4.db', ...
    Checks both disk existence and registered/known DB paths so it NEVER overwrites an existing file.
    """
    if base_dir is None:
        base_dir = get_default_database_dir()
    os.makedirs(base_dir, exist_ok=True)

    registered_norms = set()
    if known_paths:
        for p in known_paths:
            if p:
                registered_norms.add(os.path.normcase(os.path.abspath(p)))
    else:
        try:
            cfg = load_app_config()
            for p in cfg.get("recent_databases", []) + [cfg.get("db_path")]:
                if p:
                    registered_norms.add(os.path.normcase(os.path.abspath(p)))
        except Exception:
            pass

    cand_1 = os.path.abspath(os.path.join(base_dir, "Daqiq.db"))
    if not os.path.exists(cand_1):
        return cand_1

    idx = 2
    while True:
        cand = os.path.abspath(os.path.join(base_dir, f"Daqiq_{idx}.db"))
        if not os.path.exists(cand) and os.path.normcase(cand) not in registered_norms:
            return cand
        idx += 1


def generate_timestamped_database_filename(base_dir=None, prefix="Daqiq", extension=".db"):
    """Generate a Windows-filesystem-safe, sortable timestamped database filename (Daqiq_YYYY-MM-DD_HH-MM-SS.db).
    Guarantees no colons or invalid path characters and ensures no collisions with existing files."""
    from datetime import datetime
    if base_dir is None:
        base_dir = get_default_database_dir()
    now_str = (
        datetime_format.now_utc()
        .astimezone(datetime_format.resolve_timezone(datetime_format.DEFAULT_TIMEZONE))
        .strftime("%Y-%m-%d_%H-%M-%S")
    )
    filename = f"{prefix}_{now_str}{extension}"
    candidate = os.path.join(base_dir, filename)
    suffix = 1
    while os.path.exists(candidate):
        candidate = os.path.join(base_dir, f"{prefix}_{now_str}_{suffix}{extension}")
        suffix += 1
    return candidate


def create_and_initialize_database(target_path: str, password: str = None) -> "DatabaseManager":
    """Unified database creation and bootstrap service (REQ-1).
    Initializes clean-slate schema on target_path, seeds from default_taxonomy.json if present
    (or initializes completely empty taxonomy if absent), checkpoints WAL, and returns active DatabaseManager.
    """
    target_path = os.path.abspath(os.path.expanduser(target_path))
    os.makedirs(os.path.dirname(target_path) or ".", exist_ok=True)
    db = DatabaseManager(target_path, password=password)
    tax = load_default_taxonomy_from_seed()
    if tax and isinstance(tax, dict):
        db.save_product_catalog_config(tax)
        if tax.get("color_field_title"):
            db.set_setting("color_field_title", str(tax.get("color_field_title")).strip())
        if tax.get("color_button_text"):
            db.set_setting("color_button_text", str(tax.get("color_button_text")).strip())
    else:
        db.save_product_catalog_config({
            "categories": [],
            "subcategories": {},
            "attributes": {},
            "colors": [],
            "service_types": [],
        })
    db.sync_database()
    return db


class SecureCredentialStore:
    """Zero-plaintext, OS-protected credential vault for encrypted database auto-unlock (REQ-4).
    Uses native Windows DPAPI (CryptProtectData/CryptUnprotectData) bound to the current Windows user,
    with an isolated cryptographic fallback for cross-platform/Linux headless CI testing.
    Never stores plaintext passwords or weak reversible encodings.
    """
    _vault_file = None

    @classmethod
    def _get_vault_path(cls) -> str:
        if cls._vault_file:
            return cls._vault_file
        config_dir = os.path.dirname(os.path.abspath(get_config_file_path()))
        return os.path.join(config_dir, ".secure_vault.dat")

    @classmethod
    def set_vault_path(cls, path: str):
        cls._vault_file = path

    @classmethod
    def _dpapi_protect(cls, data: bytes, entropy: bytes) -> bytes:
        import ctypes
        from ctypes import wintypes

        class DATA_BLOB(ctypes.Structure):
            _fields_ = [('cbData', wintypes.DWORD), ('pbData', ctypes.POINTER(ctypes.c_byte))]

        crypt32 = ctypes.windll.crypt32
        kernel32 = ctypes.windll.kernel32
        protect_fn = ctypes.WINFUNCTYPE(
            wintypes.BOOL,
            ctypes.c_void_p,
            wintypes.LPCWSTR,
            ctypes.c_void_p,
            ctypes.c_void_p,
            ctypes.c_void_p,
            wintypes.DWORD,
            ctypes.c_void_p,
        )(("CryptProtectData", crypt32))
        local_free_fn = ctypes.WINFUNCTYPE(ctypes.c_void_p, ctypes.c_void_p)(("LocalFree", kernel32))
        data_in = DATA_BLOB(len(data), ctypes.cast(ctypes.create_string_buffer(data), ctypes.POINTER(ctypes.c_byte)))
        ent_blob = DATA_BLOB(len(entropy), ctypes.cast(ctypes.create_string_buffer(entropy), ctypes.POINTER(ctypes.c_byte))) if entropy else None
        ent_ptr = ctypes.byref(ent_blob) if ent_blob else None
        data_out = DATA_BLOB()
        # CRYPTPROTECT_UI_FORBIDDEN = 0x01
        if not protect_fn(ctypes.byref(data_in), "DaqiqAutoUnlock", ent_ptr, None, None, 0x01, ctypes.byref(data_out)):
            raise ctypes.WinError()
        try:
            return ctypes.string_at(data_out.pbData, data_out.cbData)
        finally:
            if data_out.pbData:
                local_free_fn(data_out.pbData)

    @classmethod
    def _dpapi_unprotect(cls, cipher: bytes, entropy: bytes) -> bytes:
        import ctypes
        from ctypes import wintypes

        class DATA_BLOB(ctypes.Structure):
            _fields_ = [('cbData', wintypes.DWORD), ('pbData', ctypes.POINTER(ctypes.c_byte))]

        crypt32 = ctypes.windll.crypt32
        kernel32 = ctypes.windll.kernel32
        unprotect_fn = ctypes.WINFUNCTYPE(
            wintypes.BOOL,
            ctypes.c_void_p,
            ctypes.c_void_p,
            ctypes.c_void_p,
            ctypes.c_void_p,
            ctypes.c_void_p,
            wintypes.DWORD,
            ctypes.c_void_p,
        )(("CryptUnprotectData", crypt32))
        local_free_fn = ctypes.WINFUNCTYPE(ctypes.c_void_p, ctypes.c_void_p)(("LocalFree", kernel32))
        data_in = DATA_BLOB(len(cipher), ctypes.cast(ctypes.create_string_buffer(cipher), ctypes.POINTER(ctypes.c_byte)))
        ent_blob = DATA_BLOB(len(entropy), ctypes.cast(ctypes.create_string_buffer(entropy), ctypes.POINTER(ctypes.c_byte))) if entropy else None
        ent_ptr = ctypes.byref(ent_blob) if ent_blob else None
        data_out = DATA_BLOB()
        if not unprotect_fn(ctypes.byref(data_in), None, ent_ptr, None, None, 0x01, ctypes.byref(data_out)):
            raise ctypes.WinError()
        try:
            return ctypes.string_at(data_out.pbData, data_out.cbData)
        finally:
            if data_out.pbData:
                local_free_fn(data_out.pbData)

    @classmethod
    def _protect_bytes(cls, raw: bytes, entropy: bytes) -> bytes:
        if sys.platform == "win32":
            return b"DPAPI:" + cls._dpapi_protect(raw, entropy)
        raise RuntimeError(
            "ذخیره خودکار کلید پایگاه داده بدون محافظت سخت‌افزاری DPAPI ویندوز غیرفعال است."
        )

    @classmethod
    def _unprotect_bytes(cls, payload: bytes, entropy: bytes) -> bytes:
        if payload.startswith(b"DPAPI:"):
            if sys.platform == "win32":
                return cls._dpapi_unprotect(payload[6:], entropy)
            raise RuntimeError("DPAPI payload cannot be decrypted on non-Windows.")
        raise ValueError("Unsupported or insecure credential vault payload format.")

    @classmethod
    def _read_vault(cls) -> dict:
        vpath = cls._get_vault_path()
        if not os.path.isfile(vpath):
            return {}
        try:
            with open(vpath, "r", encoding="utf-8") as f:
                return json.load(f)
        except Exception:
            return {}

    @classmethod
    def _write_vault(cls, data: dict):
        vpath = cls._get_vault_path()
        if not data:
            if os.path.isfile(vpath):
                try:
                    os.remove(vpath)
                except OSError:
                    pass
            return
        os.makedirs(os.path.dirname(vpath) or ".", exist_ok=True)
        tmp = vpath + ".tmp"
        with open(tmp, "w", encoding="utf-8") as f:
            json.dump(data, f, indent=2)
            f.flush()
            os.fsync(f.fileno())
        os.replace(tmp, vpath)

    @classmethod
    def store_database_credential(cls, db_path: str, password: str):
        if not db_path or not password:
            return
        norm = os.path.normcase(os.path.abspath(db_path))
        entropy = norm.encode("utf-8")
        protected = cls._protect_bytes(password.encode("utf-8"), entropy)
        vault = cls._read_vault()
        vault[norm] = protected.hex()
        cls._write_vault(vault)

    @classmethod
    def retrieve_database_credential(cls, db_path: str):
        if not db_path:
            return None
        norm = os.path.normcase(os.path.abspath(db_path))
        vault = cls._read_vault()
        hex_val = vault.get(norm)
        if not hex_val:
            return None
        try:
            raw = bytes.fromhex(hex_val)
            entropy = norm.encode("utf-8")
            dec = cls._unprotect_bytes(raw, entropy)
            return dec.decode("utf-8")
        except Exception:
            cls.purge_database_credential(db_path)
            return None

    @classmethod
    def purge_database_credential(cls, db_path: str):
        if not db_path:
            return
        norm = os.path.normcase(os.path.abspath(db_path))
        vault = cls._read_vault()
        if norm in vault:
            vault.pop(norm, None)
            cls._write_vault(vault)

    @classmethod
    def purge_all_credentials(cls):
        vpath = cls._get_vault_path()
        if os.path.isfile(vpath):
            try:
                os.remove(vpath)
            except OSError:
                pass


from utils.paths import (
    get_app_config_path as _get_app_config_path_obj,
    get_default_taxonomy_path as _get_default_taxonomy_path_obj,
    get_executable_dir as _get_executable_dir_obj,
)


def get_executable_dir():
    """Return the real outer directory containing Daqiq.exe (or source root)."""
    return str(_get_executable_dir_obj())


def get_default_taxonomy_path():
    """Return path to default_taxonomy.json located directly alongside Daqiq.exe."""
    onefile_bin = os.environ.get("NUITKA_ONEFILE_BINARY")
    if onefile_bin and str(onefile_bin).strip():
        return str(_get_default_taxonomy_path_obj())
    if not getattr(sys, "frozen", False):
        cfg_dir = os.path.dirname(os.path.abspath(get_config_file_path()))
        if os.path.normcase(cfg_dir) != os.path.normcase(str(_get_executable_dir_obj())):
            return os.path.join(cfg_dir, "default_taxonomy.json")
    return str(_get_default_taxonomy_path_obj())


def load_default_taxonomy_from_seed():
    """Read default_taxonomy.json if present; return None if missing without fallback."""
    path = get_default_taxonomy_path()
    if os.path.isfile(path):
        try:
            with open(path, "r", encoding="utf-8") as f:
                data = json.load(f)
            if isinstance(data, dict):
                return data
        except Exception:
            pass
    return None


def get_config_file_path():
    """Keep portable settings beside the executable whenever that location is writable."""
    return str(_get_app_config_path_obj())


CONFIG_FILE = get_config_file_path()


def app_config_exists():
    """Return whether an explicit database-selection/configuration file exists."""
    return os.path.isfile(CONFIG_FILE)


def app_config_has_database_selection():
    """Require a parseable config with an explicitly stored active database path."""
    if not app_config_exists():
        return False
    try:
        with open(CONFIG_FILE, "r", encoding="utf-8") as handle:
            data = json.load(handle)
    except (OSError, ValueError, TypeError, json.JSONDecodeError):
        return False
    return (
        isinstance(data, dict)
        and bool(str(data.get("db_path") or "").strip())
    )


def reconcile_app_config(raw_cfg=None):
    """Reconcile config dict against canonical keys and the live running APP_VERSION.

    Migrates legacy aliases (``last_db_path`` -> ``db_path``,
    ``calendar_format`` -> ``calendar_type``, ``store_name`` -> ``last_store_name``),
    drops orphaned legacy keys, validates bounds/types without touching user preferences,
    and returns ``(reconciled_cfg, changed)``.
    """
    default_db = get_default_database_path()
    default_backup_dir = os.path.join(get_default_database_dir(), "Backups")
    live_version = get_live_app_version()
    cfg = {
        "db_path": default_db,
        "recent_databases": [default_db] if os.path.isfile(default_db) else [],
        "backup_dir": default_backup_dir,
        "auto_backup_dir": "",
        "auto_backup_enabled": True,
        "auto_backup_interval_min": 60,
        "auto_backup_retention_count": 10,
        "auto_backup_last_success_by_db": {},
        "last_backup_time": "ثبت نشده",
        "default_profit_pct": 20,
        "default_min_inventory": 1,
        "zero_append_count": 3,
        "default_window_maximized": True,
        "require_login_password": False,
        "config_schema_version": CONFIG_SCHEMA_VERSION,
        "app_version": live_version,
        "schema_version": CONFIG_SCHEMA_VERSION,
        "theme": "light",
        "language": "fa",
        "calendar_type": datetime_format.CALENDAR_JALALI,
        "time_format": datetime_format.TIME_FORMAT_24H,
        "display_timezone": datetime_format.DEFAULT_TIMEZONE,
        "business_timezone": datetime_format.DEFAULT_TIMEZONE,
        "historical_render_scope": "all",
        "ntp_enabled": True,
        "ntp_server": "",
        "ntp_servers": list(datetime_format.DEFAULT_NTP_SERVERS),
        "last_store_name": "فروشگاه من",
        "databases": {},
    }
    raw_dict = raw_cfg if isinstance(raw_cfg, dict) else {}
    if raw_dict:
        cfg.update(raw_dict)

    # Migrate legacy aliases without clobbering user preferences
    if (not str(raw_dict.get("db_path") or "").strip()) and str(raw_dict.get("last_db_path") or "").strip():
        cfg["db_path"] = raw_dict["last_db_path"]
    if "calendar_format" in raw_dict and "calendar_type" not in raw_dict:
        cfg["calendar_type"] = raw_dict["calendar_format"]
    if "store_name" in raw_dict and not str(raw_dict.get("last_store_name") or "").strip():
        cfg["last_store_name"] = raw_dict["store_name"]

    for orphan_key in ("local_db_unlock_tokens", "last_db_path", "calendar_format", "store_name", "shop_name"):
        cfg.pop(orphan_key, None)

    cfg["app_version"] = live_version
    cfg["config_schema_version"] = CONFIG_SCHEMA_VERSION
    cfg["schema_version"] = CONFIG_SCHEMA_VERSION
    cfg["theme"] = "dark" if str(cfg.get("theme") or "").strip().lower() == "dark" else "light"
    raw_lang = str(cfg.get("language") or "fa").strip().lower()
    cfg["language"] = "en" if raw_lang in ("en", "english") else "fa"
    cfg["calendar_type"] = datetime_format.CALENDAR_LOOKUP.get(
        str(cfg.get("calendar_type") or "").strip().lower(),
        datetime_format.CALENDAR_JALALI,
    )
    cfg["time_format"] = datetime_format.TIME_FORMAT_LOOKUP.get(
        str(cfg.get("time_format") or "").strip().lower(),
        datetime_format.TIME_FORMAT_24H,
    )
    cfg["business_timezone"] = datetime_format.normalize_timezone_name(cfg.get("business_timezone"))
    cfg["display_timezone"] = datetime_format.normalize_timezone_name(
        cfg.get("display_timezone") or cfg.get("business_timezone")
    )
    raw_scope = str(cfg.get("historical_render_scope") or "all").strip().lower()
    cfg["historical_render_scope"] = "new_only" if raw_scope == "new_only" else "all"
    cfg["ntp_enabled"] = bool(cfg.get("ntp_enabled", True))
    cfg["ntp_server"] = str(cfg.get("ntp_server") or "").strip()
    raw_ntp_list = cfg.get("ntp_servers")
    if isinstance(raw_ntp_list, list) and raw_ntp_list:
        cfg["ntp_servers"] = list(dict.fromkeys(str(x).strip() for x in raw_ntp_list if str(x or "").strip()))
    else:
        cfg["ntp_servers"] = list(datetime_format.DEFAULT_NTP_SERVERS)
    cfg["last_store_name"] = str(cfg.get("last_store_name") or "فروشگاه من").strip() or "فروشگاه من"
    cfg["auto_backup_enabled"] = bool(cfg.get("auto_backup_enabled", True))
    cfg["default_window_maximized"] = bool(cfg.get("default_window_maximized", True))
    cfg["require_login_password"] = bool(cfg.get("require_login_password", False))
    try:
        cfg["auto_backup_interval_min"] = max(1, int(cfg.get("auto_backup_interval_min", 60) or 60))
    except (TypeError, ValueError):
        cfg["auto_backup_interval_min"] = 60
    try:
        cfg["auto_backup_retention_count"] = max(1, int(cfg.get("auto_backup_retention_count", 10) or 10))
    except (TypeError, ValueError):
        cfg["auto_backup_retention_count"] = 10
    try:
        zero_raw = cfg.get("zero_append_count", 3)
        cfg["zero_append_count"] = max(0, int(3 if zero_raw is None else zero_raw))
    except (TypeError, ValueError):
        cfg["zero_append_count"] = 3
    try:
        min_inv_raw = cfg.get("default_min_inventory", 1)
        cfg["default_min_inventory"] = max(0, int(1 if min_inv_raw is None else min_inv_raw))
    except (TypeError, ValueError):
        cfg["default_min_inventory"] = 1
    try:
        profit_raw = cfg.get("default_profit_pct", 20)
        cfg["default_profit_pct"] = max(0.0, round(float(20 if profit_raw is None else profit_raw), 2))
    except (TypeError, ValueError):
        cfg["default_profit_pct"] = 20.0

    if not isinstance(cfg.get("auto_backup_last_success_by_db"), dict):
        cfg["auto_backup_last_success_by_db"] = {}
    if cfg.get("auto_backup_dir"):
        cfg["auto_backup_dir"] = os.path.abspath(str(cfg["auto_backup_dir"]))
    else:
        cfg["auto_backup_dir"] = ""

    raw_dbs = cfg.get("databases")
    if isinstance(raw_dbs, dict):
        clean_dbs = {}
        for dbk, dbv in raw_dbs.items():
            if not isinstance(dbk, str) or not isinstance(dbv, dict):
                continue
            clean_dbs[dbk] = {
                "auto_backup_enabled": bool(dbv.get("auto_backup_enabled", cfg["auto_backup_enabled"])),
                "auto_backup_dir": os.path.abspath(str(dbv["auto_backup_dir"])) if dbv.get("auto_backup_dir") else "",
                "auto_backup_interval_min": max(1, int(dbv.get("auto_backup_interval_min", cfg["auto_backup_interval_min"]) or 60)),
                "auto_backup_retention_count": max(1, int(dbv.get("auto_backup_retention_count", cfg["auto_backup_retention_count"]) or 10)),
            }
        cfg["databases"] = clean_dbs
    else:
        cfg["databases"] = {}

    # Normalize paths and deduplicate recent_databases to physical files only
    cleaned_recents = []
    seen = set()
    raw_recents = cfg.get("recent_databases")
    if isinstance(raw_recents, list):
        for p in raw_recents:
            if not p or not isinstance(p, str):
                continue
            norm = os.path.normcase(os.path.abspath(p))
            if norm not in seen and os.path.isfile(p):
                seen.add(norm)
                cleaned_recents.append(os.path.abspath(p))
    cur_p = cfg.get("db_path")
    if cur_p and isinstance(cur_p, str) and os.path.isfile(cur_p):
        cur_norm = os.path.normcase(os.path.abspath(cur_p))
        if cur_norm not in seen:
            cleaned_recents.insert(0, os.path.abspath(cur_p))
    cfg["recent_databases"] = cleaned_recents

    if cfg.get("last_backup_warning") is not None:
        warn_txt = str(cfg.get("last_backup_warning") or "").strip()
        if warn_txt:
            cfg["last_backup_warning"] = warn_txt
        else:
            cfg.pop("last_backup_warning", None)

    canonical_keys = {
        "db_path",
        "recent_databases",
        "backup_dir",
        "auto_backup_dir",
        "auto_backup_enabled",
        "auto_backup_interval_min",
        "auto_backup_retention_count",
        "auto_backup_last_success_by_db",
        "last_backup_time",
        "last_backup_warning",
        "default_profit_pct",
        "default_min_inventory",
        "zero_append_count",
        "default_window_maximized",
        "require_login_password",
        "config_schema_version",
        "app_version",
        "schema_version",
        "theme",
        "language",
        "calendar_type",
        "time_format",
        "display_timezone",
        "business_timezone",
        "historical_render_scope",
        "ntp_enabled",
        "ntp_server",
        "ntp_servers",
        "last_store_name",
        "databases",
    }
    for extra_k in list(cfg.keys()):
        if extra_k not in canonical_keys:
            cfg.pop(extra_k, None)

    changed = (not raw_dict) or (raw_dict != cfg)
    return cfg, changed


def load_app_config():
    raw_data = None
    file_exists = os.path.exists(CONFIG_FILE)
    if file_exists:
        try:
            with open(CONFIG_FILE, "r", encoding="utf-8") as f:
                loaded = json.load(f)
                if isinstance(loaded, dict):
                    raw_data = loaded
        except Exception:
            raw_data = None

    cfg, changed = reconcile_app_config(raw_data)
    if file_exists and changed:
        try:
            save_app_config(cfg)
        except OSError:
            pass
    return cfg


PASSWORD_HASH_PREFIX = "pbkdf2_sha256$"
PASSWORD_PBKDF2_ITERATIONS = 600_000


def hash_password(raw_password: str) -> str:
    """هش کردن یک‌طرفه و امن رمز عبور با PBKDF2-HMAC-SHA256 و نمک تصادفی"""
    if not raw_password:
        return ""
    salt_hex = secrets.token_hex(16)
    digest_hex = hashlib.pbkdf2_hmac(
        "sha256",
        str(raw_password).encode("utf-8"),
        bytes.fromhex(salt_hex),
        PASSWORD_PBKDF2_ITERATIONS,
    ).hex()
    return f"{PASSWORD_HASH_PREFIX}{PASSWORD_PBKDF2_ITERATIONS}${salt_hex}${digest_hex}"


def verify_password(raw_password: str, stored_hash: str) -> Tuple[bool, bool]:
    """Verify employee password against PBKDF2 or legacy SHA-256 hash -> (is_valid, needs_rehash)."""
    raw = str(raw_password or "")
    stored = str(stored_hash or "").strip()
    if not stored:
        return (raw == "", False)
    if not raw:
        return (False, False)
    if stored.startswith(PASSWORD_HASH_PREFIX):
        parts = stored.split("$")
        if len(parts) != 4:
            return (False, False)
        try:
            iters = int(parts[1])
            salt_bytes = bytes.fromhex(parts[2])
            expected_hex = parts[3].lower()
            if iters < 10_000 or not salt_bytes or len(expected_hex) != 64:
                return (False, False)
            actual_hex = hashlib.pbkdf2_hmac(
                "sha256",
                raw.encode("utf-8"),
                salt_bytes,
                iters,
            ).hex()
            ok = hmac.compare_digest(actual_hex, expected_hex)
            return (ok, ok and iters < PASSWORD_PBKDF2_ITERATIONS)
        except Exception:
            return (False, False)
    # Legacy SHA-256 hash compatibility (strictly no plaintext fallback)
    if len(stored) == 64 and all(ch in "0123456789abcdefABCDEF" for ch in stored):
        legacy_hex = hashlib.sha256(raw.encode("utf-8")).hexdigest()
        ok = hmac.compare_digest(legacy_hex, stored.lower())
        return (ok, ok)
    return (False, False)


def hash_database_password(raw_password: str, salt: bytes) -> str:
    """Derive secure PBKDF2-HMAC-SHA256 password hash for database authorization."""
    if not raw_password:
        return ""
    if not salt:
        salt = b""
    return hashlib.pbkdf2_hmac("sha256", raw_password.encode("utf-8"), salt, 100000).hex()


def normalize_extra_cost_mode(mode, default: str = "proportional") -> str:
    """Normalize incidental-cost allocation mode to proportional|equal|separate."""
    return pricing_domain.normalize_extra_cost_mode(mode, default=default)


def allocate_extra_cost(
    total_extra: int,
    weights,
    mode: str = "proportional",
    *,
    quantities=None,
) -> list[int]:
    """Deterministically allocate integer incidental cost across physical units or aggregate row values."""
    return pricing_domain.allocate_extra_cost(
        total_extra, weights, mode, quantities=quantities
    )


def normalize_settlement_status_label(
    status: str,
    payment_type: str = "",
    paid_amount: int = 0,
    total_amount: int = 0,
    *,
    pending_check_amount: int = 0,
) -> str:
    """Normalize Persian settlement status into: تسویه شده | تسویه ناقص | تسویه نشده."""
    return settlement_domain.normalize_settlement_status_label(
        status,
        payment_type=payment_type,
        paid_amount=paid_amount,
        total_amount=total_amount,
        pending_check_amount=pending_check_amount,
    )


def resolve_detailed_settlement_subtype(
    payment_type: str,
    settlement_status: str,
    settlement_subtype: str = "",
    *,
    is_purchase: bool = False,
) -> str:
    """Return canonical Persian settlement label for reports, storage, and print."""
    ptype = str(payment_type or "").strip().lower()
    st_raw = str(settlement_status or "").strip()
    st = normalize_settlement_status_label(st_raw)
    sub = str(settlement_subtype or "").strip()

    if ptype in ("نقدی", "cash"):
        ptype = "cash"
    elif ptype in ("چکی", "check"):
        ptype = "check"
    elif ptype in ("اقساطی", "installment"):
        ptype = "installment"
    elif ptype in ("ترکیبی", "mixed"):
        ptype = "mixed"
    elif ptype == "partial" or not ptype:
        if "ترکیب" in sub or "ترکیب" in st_raw:
            ptype = "mixed"
        elif "اقساط" in sub or "اقساط" in st_raw:
            ptype = "installment"
        elif "چک" in sub:
            ptype = "check"
        else:
            ptype = "cash"

    method_lbl = settlement_domain.METHOD_LABELS.get(ptype, "نقدی")
    if st == settlement_domain.PROGRESS_PARTIAL:
        return f"{settlement_domain.PROGRESS_PARTIAL} ({method_lbl})"
    if st == settlement_domain.PROGRESS_UNSETTLED:
        if ptype in ("installment", "check", "mixed"):
            return f"{settlement_domain.PROGRESS_UNSETTLED} ({method_lbl})"
        return settlement_domain.PROGRESS_UNSETTLED
    return f"تسویه {method_lbl}"


def receivable_balance(total_amount, paid_amount, settlement_status):
    """Only partially-settled, installment, or unsettled transactions carry a receivable."""
    st = normalize_settlement_status_label(settlement_status)
    if st == settlement_domain.PROGRESS_SETTLED:
        return 0
    return max(0, int(total_amount or 0) - int(paid_amount or 0))


def service_financial_breakdown(service_fee, paid_amount, settlement_status):
    """Return service discount/markup and receivable using the settlement state.

    Settled services classify the full difference as discount/markup and never
    create a receivable. Only explicitly partial or unsettled services may carry
    a receivable balance.
    """
    fee = int(service_fee or 0)
    paid = int(paid_amount or 0)
    st = normalize_settlement_status_label(settlement_status)
    if st == settlement_domain.PROGRESS_SETTLED:
        return paid - fee, 0
    return 0, receivable_balance(fee, paid, settlement_status)

def save_app_config(cfg):
    """Write config atomically; preserve the last valid settings file."""
    temp_path = f"{CONFIG_FILE}.{os.getpid()}.tmp"
    with open(temp_path, "w", encoding="utf-8") as f:
        json.dump(cfg, f, ensure_ascii=False, indent=2)
        f.flush()
        os.fsync(f.fileno())
    for attempt in range(8):
        try:
            os.replace(temp_path, CONFIG_FILE)
            return
        except PermissionError:
            if attempt >= 7:
                raise
            time.sleep(0.03 * (attempt + 1))


class ManagedConnection(sqlite3.Connection):
    """Context manager for SQLite connections that commits/rollbacks and guarantees handle closure."""

    def __enter__(self):
        super().__enter__()
        return self

    def __exit__(self, exc_type, exc_val, exc_tb):
        try:
            return super().__exit__(exc_type, exc_val, exc_tb)
        finally:
            self.close()


class ManagedConnectionContext:
    """Thread-reentrant connection proxy managing cached encrypted connection transactions safely."""

    def __init__(self, conn, db_manager=None):
        self._conn = conn
        self._db_manager = db_manager
        self._entered = False

    def __enter__(self):
        tl = getattr(self._db_manager, "_thread_local", None) if self._db_manager is not None else None
        depth = int(getattr(tl, "tx_depth", 0) or 0) if tl is not None else 0
        if depth == 0:
            self._conn.__enter__()
        if tl is not None:
            tl.tx_depth = depth + 1
        self._entered = True
        return self._conn

    def __exit__(self, exc_type, exc_val, exc_tb):
        if not self._entered:
            return False
        self._entered = False
        tl = getattr(self._db_manager, "_thread_local", None) if self._db_manager is not None else None
        if tl is not None:
            depth = max(0, int(getattr(tl, "tx_depth", 1) or 1) - 1)
            tl.tx_depth = depth
        else:
            depth = 0
        if depth == 0:
            try:
                return self._conn.__exit__(exc_type, exc_val, exc_tb)
            except sqlite3.ProgrammingError:
                return False
        return False

    def close(self):
        pass

    def __getattr__(self, name):
        return getattr(self._conn, name)


class DatabaseManager:
    def close(self):
        """Idempotent close hook for test harnesses and lifecycle management."""
        self._close_cached_conn()
        self._close_observer_conn()
        with getattr(self, "_conn_lock", threading.Lock()):
            for c in list(getattr(self, "_open_conns", [])):
                try:
                    c.close()
                except Exception:
                    pass
            if hasattr(self, "_open_conns"):
                self._open_conns.clear()

    def __del__(self):
        try:
            self.close()
        except Exception:
            pass

    def _close_cached_conn(self):
        tl = getattr(self, "_thread_local", None)
        conn = getattr(tl, "cached_conn", None) if tl is not None else None
        if conn is not None:
            with getattr(self, "_conn_lock", threading.Lock()):
                if hasattr(self, "_open_conns"):
                    self._open_conns.discard(conn)
            try:
                conn.close()
            except Exception:
                pass
            tl.cached_conn = None
            tl.tx_depth = 0

    def _close_observer_conn(self):
        conn = getattr(self, "_observer_conn", None)
        if conn is not None:
            try:
                conn.close()
            except Exception:
                pass
            self._observer_conn = None

    def set_read_only_mode(self, enabled: bool, reason: str = ""):
        """Enable or disable read-only grace-period write guard on this DatabaseManager."""
        self._read_only_mode = bool(enabled)
        self._read_only_reason = str(reason or "").strip()

    def is_read_only_mode(self) -> bool:
        return bool(getattr(self, "_read_only_mode", False))

    def _ensure_writable(self):
        if getattr(self, "_read_only_mode", False):
            raise ReadOnlyGraceError(
                getattr(self, "_read_only_reason", "")
                or "سامانه در دوره مهلت فقط خواندنی است و ثبت یا ویرایش داده جدید مجاز نیست."
            )

    def set_acting_employee(self, employee: Optional[dict] | Optional[int]):
        """Bind or clear the active logged-in employee for service/DB-boundary RBAC enforcement."""
        if employee is None:
            self._acting_employee = None
        elif isinstance(employee, int):
            self._acting_employee = {"id": int(employee)}
        else:
            self._acting_employee = dict(employee)

    def get_acting_employee(self, conn=None) -> Optional[dict]:
        """Resolve the current active employee record from DB (live permissions, fails closed if deleted/deactivated)."""
        act = getattr(self, "_acting_employee", None)
        if not act:
            return None
        eid = act.get("id")
        if eid is None:
            return dict(act)
        def _fetch(c):
            row = c.execute(
                "SELECT id, name, role, phone, is_active, permissions FROM employees WHERE id=?",
                (int(eid),),
            ).fetchone()
            return dict(row) if row else None
        if conn is not None:
            live = _fetch(conn)
        else:
            with self.get_connection() as c:
                live = _fetch(c)
        if live is None:
            raise PermissionError("حساب کاربری فعال در پایگاه داده یافت نشد.")
        if int(live.get("is_active") or 0) != 1:
            raise PermissionError("این حساب کاربری غیرفعال است.")
        return live

    @staticmethod
    def _default_access_scope_for_policy(policy: str) -> dict:
        p = str(policy or "")
        mode = "all" if ("دسترسی کامل" in p or "مدیر ارشد" in p) else "self"
        return {"mode": mode, "access_levels": [], "user_ids": []}

    def _get_access_levels_data(self, *, conn=None) -> list[dict]:
        def _read(c):
            row = c.execute("SELECT value FROM settings WHERE key='access_levels'").fetchone()
            raw = row["value"] if row else ""
            try:
                saved = json.loads(raw) if raw else None
            except (TypeError, ValueError, json.JSONDecodeError):
                saved = None
            if not isinstance(saved, list):
                saved = [dict(x) for x in DEFAULT_ACCESS_LEVELS]
            allowed_policies = {item["policy"] for item in DEFAULT_ACCESS_LEVELS}
            result, seen = [], set()
            for item in saved:
                if not isinstance(item, dict):
                    continue
                name = str(item.get("name") or "").strip()
                policy = str(item.get("policy") or "").strip()
                key = _norm_access_label(name)
                if not name or policy not in allowed_policies or not key or key in seen:
                    continue
                raw_perms = item.get("permissions")
                perms = (
                    [p for p in raw_perms if p in ALL_PERMISSION_KEYS]
                    if isinstance(raw_perms, list)
                    else list(ROLE_PERMISSION_PRESETS.get(policy, []))
                )
                s_row = c.execute(
                    "SELECT mode FROM access_level_data_scopes WHERE access_level_name=?",
                    (name,),
                ).fetchone()
                def_scope = self._default_access_scope_for_policy(policy)
                if s_row:
                    mode = str(s_row["mode"] or def_scope["mode"])
                    lvl_names = [
                        r["selected_access_level_name"]
                        for r in c.execute(
                            "SELECT selected_access_level_name FROM access_level_scope_levels WHERE access_level_name=? ORDER BY selected_access_level_name",
                            (name,),
                        ).fetchall()
                    ]
                    u_ids = [
                        int(r["employee_id"])
                        for r in c.execute(
                            "SELECT employee_id FROM access_level_scope_users WHERE access_level_name=? ORDER BY employee_id",
                            (name,),
                        ).fetchall()
                    ]
                else:
                    fb = item.get("data_scope") if isinstance(item.get("data_scope"), dict) else {}
                    mode = str(fb.get("mode") or def_scope["mode"])
                    lvl_names = list(fb.get("access_levels") or [])
                    u_ids = list(fb.get("user_ids") or [])
                if mode not in {"all", "self", "access_levels", "users"}:
                    mode = def_scope["mode"]
                result.append({
                    "name": name,
                    "policy": policy,
                    "permissions": list(dict.fromkeys(perms)),
                    "data_scope": {
                        "mode": mode,
                        "access_levels": list(dict.fromkeys(str(v).strip() for v in lvl_names if str(v).strip())),
                        "user_ids": list(dict.fromkeys(int(v) for v in u_ids if str(v).strip().lstrip("-").isdigit() and int(v) > 0)),
                    },
                })
                seen.add(key)
            if not result:
                return [
                    {
                        **dict(lv),
                        "permissions": list(ROLE_PERMISSION_PRESETS.get(lv["policy"], [])),
                        "data_scope": self._default_access_scope_for_policy(lv["policy"]),
                    }
                    for lv in DEFAULT_ACCESS_LEVELS
                ]
            return result

        if conn is not None:
            return _read(conn)
        with self.get_connection() as c:
            return _read(c)

    def get_employee_permission_grants(self, employee=None, *, conn=None) -> set[str]:
        emp = employee if employee is not None else self.get_acting_employee(conn=conn)
        if not emp:
            return set(ALL_PERMISSION_KEYS)
        target = str(emp.get("permissions") or "").strip()
        def _expand_compat(raw_perms) -> set[str]:
            grants = set(raw_perms or [])
            if not any(k.startswith("proforma.") for k in grants):
                for act in ("view", "create", "edit", "delete"):
                    if f"sales.{act}" in grants:
                        grants.add(f"proforma.{act}")
            return grants
        levels = self._get_access_levels_data(conn=conn)
        for lv in levels:
            if lv["name"] == target:
                return _expand_compat(lv.get("permissions") or [])
        for lv in levels:
            if lv["policy"] == target:
                return _expand_compat(lv.get("permissions") or [])
        if target in ("all", "دسترسی کامل"):
            return set(ALL_PERMISSION_KEYS)
        return set()

    def has_permission(self, permission_key: str, *, employee=None, conn=None) -> bool:
        emp = employee if employee is not None else self.get_acting_employee(conn=conn)
        if not emp:
            return True
        grants = self.get_employee_permission_grants(emp, conn=conn)
        if isinstance(permission_key, (tuple, list, set, frozenset)):
            return any(str(k) in grants for k in permission_key)
        return str(permission_key) in grants

    def require_permission(self, permission_key, action_label: str = "", *, employee=None, conn=None) -> None:
        emp = employee if employee is not None else self.get_acting_employee(conn=conn)
        if not emp:
            return
        if not self.has_permission(permission_key, employee=emp, conn=conn):
            lbl = action_label or str(permission_key)
            raise PermissionError(f"دسترسی برای عملیات «{lbl}» برای کاربر فعلی مجاز نیست.")

    def _require_perm_if_acting(self, permission_key, action_label: str = "", *, conn=None) -> None:
        if getattr(self, "_acting_employee", None) is not None:
            self.require_permission(permission_key, action_label, conn=conn)

    def get_visible_employee_ids(self, *, employee=None, conn=None) -> Optional[set[int]]:
        emp = employee if employee is not None else self.get_acting_employee(conn=conn)
        if not emp:
            return None
        access_name = str(emp.get("permissions") or "").strip()
        levels = self._get_access_levels_data(conn=conn)
        level = next((it for it in levels if it["name"] == access_name), None)
        if level is None:
            if "دسترسی کامل" in access_name or access_name == "all":
                return None
            return {int(emp["id"])}
        scope = level.get("data_scope") or self._default_access_scope_for_policy(level.get("policy", ""))
        mode = scope.get("mode", "self")
        if mode == "all":
            return None
        if mode == "self":
            return {int(emp["id"])}
        if mode == "users":
            return {int(v) for v in scope.get("user_ids", [])}
        names = list(dict.fromkeys(scope.get("access_levels", [])))
        if not names:
            return set()
        marks = ",".join("?" for _ in names)
        def _query(c):
            rows = c.execute(f"SELECT id FROM employees WHERE permissions IN ({marks})", tuple(names)).fetchall()
            return {int(r["id"]) for r in rows}
        if conn is not None:
            return _query(conn)
        with self.get_connection() as c:
            return _query(c)

    def _ensure_last_admin_safety(
        self,
        conn,
        *,
        excluding_emp_ids: tuple[int, ...] = (),
        updated_emp_id: Optional[int] = None,
        new_permissions: Optional[str] = None,
        new_is_active: Optional[int] = None,
    ) -> None:
        """Prevent deleting or demoting the last active full-administrator while active users exist (§6.9)."""
        levels = self._get_access_levels_data(conn=conn)
        admin_level_names = {
            lv["name"]
            for lv in levels
            if (
                "دسترسی کامل" in str(lv.get("policy") or "")
                or "employees.manage_access" in (lv.get("permissions") or [])
            )
        } | {"all", "دسترسی کامل", "دسترسی کامل (مدیر کل)"}
        rows = conn.execute("SELECT id, permissions, is_active FROM employees").fetchall()
        if not rows:
            return
        excl = {int(x) for x in (excluding_emp_ids or ())}
        remaining_active_total = 0
        remaining_active_admins = 0
        for r in rows:
            eid = int(r["id"])
            if eid in excl:
                continue
            eff_active = int(new_is_active) if (updated_emp_id is not None and eid == int(updated_emp_id) and new_is_active is not None) else int(r["is_active"] or 0)
            eff_perm = str(new_permissions) if (updated_emp_id is not None and eid == int(updated_emp_id) and new_permissions is not None) else str(r["permissions"] or "")
            if eff_active == 1:
                remaining_active_total += 1
                if eff_perm.strip() in admin_level_names:
                    remaining_active_admins += 1
        if remaining_active_total > 0 and remaining_active_admins == 0:
            raise ValueError(
                "حداقل یک کاربر فعال با سطح «دسترسی کامل (مدیر کل)» باید در سیستم باقی بماند."
            )

    @staticmethod
    def _check_row_version(conn, table: str, record_id: int, expected_row_version, entity_label: str):
        if expected_row_version is None:
            return None
        row = conn.execute(f"SELECT * FROM {table} WHERE id=?", (int(record_id),)).fetchone()
        if row is None:
            raise ValueError(f"{entity_label} یافت نشد یا توسط کاربر دیگری حذف شده است.")
        actual_version = int(row["row_version"] if "row_version" in row.keys() else 1)
        if actual_version != int(expected_row_version):
            raise ConcurrencyConflictError(
                table,
                int(record_id),
                int(expected_row_version),
                actual_version,
                dict(row),
                f"اطلاعات «{entity_label}» هم‌زمان توسط کاربر یا سیستم دیگری تغییر کرده است.",
            )
        return row

    def _check_invoice_header_version_tx(
        self,
        conn,
        invoice_kind: str,
        invoice_number: str,
        expected_row_version,
        entity_label: str,
    ):
        if expected_row_version is None:
            return None
        row = conn.execute(
            "SELECT * FROM invoice_headers WHERE invoice_kind=? AND invoice_number=?",
            (str(invoice_kind or "").strip(), str(invoice_number or "").strip()),
        ).fetchone()
        if row is None:
            return None
        actual_version = int(row["row_version"] if "row_version" in row.keys() else 1)
        if actual_version != int(expected_row_version):
            raise ConcurrencyConflictError(
                f"invoice_{invoice_kind}",
                int(row["id"] or 0),
                int(expected_row_version),
                actual_version,
                dict(row),
                f"اطلاعات «{entity_label}» هم‌زمان توسط کاربر یا سیستم دیگری تغییر کرده است.",
            )
        return row

    @staticmethod
    def _quote_key(key: str) -> str:
        escaped = str(key or "").replace("'", "''")
        return f"'{escaped}'"

    @staticmethod
    def is_database_file_encrypted(path: str) -> bool:
        if not path or not os.path.isfile(path):
            return False
        size = os.path.getsize(path)
        if size < 1024 or size % 512 != 0:
            return False
        try:
            with open(path, "rb") as f:
                header = f.read(16)
            if header == b"SQLite format 3\x00":
                return False
            conn = sqlite3.connect(path, timeout=5)
            try:
                conn.execute("SELECT count(*) FROM sqlite_master")
                return False
            except Exception:
                return True
            finally:
                conn.close()
        except Exception:
            return False

    def _verify_key_on_file(self, key: str) -> bool:
        if not os.path.isfile(self.db_path) or os.path.getsize(self.db_path) == 0:
            return True
        conn = None
        try:
            conn = sqlite3.connect(self.db_path, timeout=5)
            conn.execute(f"PRAGMA key = {self._quote_key(key)}")
            conn.execute("SELECT count(*) FROM sqlite_master")
            return True
        except Exception:
            return False
        finally:
            if conn is not None:
                try:
                    conn.close()
                except Exception:
                    pass

    def __init__(self, db_path=None, password=None, network_mode=None, journal_mode=None):
        self._conn_lock = threading.Lock()
        self._thread_local = threading.local()
        self._open_conns = set()
        self._observer_conn = None
        self._last_data_version = None
        self._read_only_mode = False
        self._read_only_reason = ""
        self._acting_employee = None
        self.cfg = load_app_config()
        self.db_path = os.path.abspath(db_path or self.cfg["db_path"])
        os.makedirs(os.path.dirname(self.db_path) or ".", exist_ok=True)
        self.cfg["db_path"] = self.db_path
        self.cfg["backup_dir"] = os.path.dirname(self.db_path) or "."
        self._encryption_key = password

        env_jm = (os.environ.get("DAQIQ_SQLITE_JOURNAL_MODE") or "").strip().upper()
        req_jm = (str(journal_mode).strip().upper() if journal_mode else "") or env_jm
        detected_net = is_network_database_path(self.db_path)
        self.is_network_db = bool(network_mode) if network_mode is not None else detected_net
        self._requested_journal_mode = "DELETE" if (self.is_network_db or req_jm == "DELETE") else (req_jm or "")
        self._use_delete_journal = self._requested_journal_mode == "DELETE"

        if self.is_password_protected() and not self._encryption_key:
            if not self.auto_unlock_if_permitted():
                return

        self.init_db()
        self._normalize_application_config()
        save_app_config(self.cfg)

    def _configure_connection_pragmas(self, conn):
        conn.execute("PRAGMA busy_timeout = 15000")
        conn.execute("PRAGMA foreign_keys = ON")
        if getattr(self, "_use_delete_journal", False):
            conn.execute("PRAGMA synchronous = FULL")
            conn.execute("PRAGMA locking_mode = NORMAL")

    def get_connection(self):
        """Create a bounded-wait connection with referential integrity enabled."""
        if self.is_password_protected() and not self._encryption_key:
            raise PermissionError("پایگاه داده دارای رمز عبور است و قفل آن باز نشده است.")
        if self._encryption_key:
            if not HAS_SQLCIPHER:
                raise RuntimeError(
                    "ماژول رمزنگاری SQLCipher در این محیط در دسترس نیست؛ اتصال به پایگاه داده رمزنگاری‌شده مجاز نیست."
                )
            conn = getattr(self._thread_local, "cached_conn", None)
            if conn is not None:
                with self._conn_lock:
                    still_tracked = conn in self._open_conns
                if not still_tracked:
                    conn = None
                else:
                    try:
                        conn.execute("SELECT 1")
                    except sqlite3.Error:
                        with self._conn_lock:
                            self._open_conns.discard(conn)
                        conn = None
            if conn is None:
                conn = sqlite3.connect(
                    self.db_path,
                    timeout=15.0,
                    isolation_level="DEFERRED",
                    check_same_thread=False,
                )
                try:
                    conn.row_factory = sqlite3.Row
                    conn.execute(f"PRAGMA key = {self._quote_key(self._encryption_key)}")
                    self._configure_connection_pragmas(conn)
                except Exception:
                    try:
                        conn.close()
                    except Exception:
                        pass
                    raise
                self._thread_local.cached_conn = conn
                self._thread_local.tx_depth = 0
                with self._conn_lock:
                    self._open_conns.add(conn)
            return ManagedConnectionContext(conn, self)

        conn = sqlite3.connect(
            self.db_path,
            timeout=15.0,
            isolation_level="DEFERRED",
            factory=ManagedConnection,
        )
        try:
            conn.row_factory = sqlite3.Row
            self._configure_connection_pragmas(conn)
        except Exception:
            try:
                conn.close()
            except Exception:
                pass
            raise
        return conn

    def run_write_transaction(self, fn, *, check_writable: bool = True, max_retries: int = 8):
        """Execute ``fn(conn)`` inside an atomic BEGIN IMMEDIATE transaction with bounded backoff."""
        if check_writable:
            self._ensure_writable()
        last_exc = None
        for attempt in range(max_retries + 1):
            try:
                with self.get_connection() as conn:
                    conn.execute("BEGIN IMMEDIATE")
                    result = fn(conn)
                    conn.commit()
                    return result
            except sqlite3.OperationalError as exc:
                msg = str(exc).lower()
                if ("locked" in msg or "busy" in msg) and attempt < max_retries:
                    last_exc = exc
                    base_delay = min(0.45, 0.03 * (1.7 ** attempt))
                    time.sleep(base_delay + random.uniform(0.005, 0.025))
                    continue
                raise
        raise last_exc

    def poll_external_data_version(self) -> tuple:
        """Return ``(data_version, changed_externally)`` using a dedicated persistent observer connection."""
        if self.is_password_protected() and not self._encryption_key:
            return (0, False)
        conn = getattr(self, "_observer_conn", None)
        if conn is None:
            conn = sqlite3.connect(
                self.db_path,
                timeout=5.0,
                isolation_level="DEFERRED",
                check_same_thread=False,
            )
            conn.row_factory = sqlite3.Row
            if self._encryption_key:
                conn.execute(f"PRAGMA key = {self._quote_key(self._encryption_key)}")
            conn.execute("PRAGMA busy_timeout = 5000")
            self._observer_conn = conn
            self._last_data_version = int(conn.execute("PRAGMA data_version").fetchone()[0])
            return (self._last_data_version, False)
        try:
            ver = int(conn.execute("PRAGMA data_version").fetchone()[0])
        except sqlite3.DatabaseError:
            self._close_observer_conn()
            return (0, False)
        changed = self._last_data_version is not None and ver != self._last_data_version
        self._last_data_version = ver
        return (ver, changed)

    def sync_database(self):
        """همگام‌سازی و اطمینان از ثبت کامل تراکنش‌های باز روی دیسک"""
        self._close_cached_conn()
        self._close_observer_conn()
        try:
            conn = sqlite3.connect(self.db_path, timeout=15.0)
            try:
                if self._encryption_key:
                    conn.execute(f"PRAGMA key = {self._quote_key(self._encryption_key)}")
                jm = str(conn.execute("PRAGMA journal_mode").fetchone()[0] or "").lower()
                if jm == "wal":
                    conn.execute("PRAGMA wal_checkpoint(TRUNCATE);")
                conn.commit()
            finally:
                conn.close()
        except Exception:
            pass

    def init_db(self):
        def _apply_journal_mode(conn):
            current_jm = str(conn.execute("PRAGMA journal_mode").fetchone()[0] or "").lower()
            if self.is_network_db or self._requested_journal_mode == "DELETE" or current_jm == "delete":
                self._use_delete_journal = True
                if current_jm != "delete":
                    conn.execute("PRAGMA journal_mode = DELETE")
                conn.execute("PRAGMA synchronous = FULL")
                conn.execute("PRAGMA locking_mode = NORMAL")
            elif current_jm != "wal":
                conn.execute("PRAGMA journal_mode = WAL")

        with self.get_connection() as conn:
            current_version = int(conn.execute("PRAGMA user_version").fetchone()[0])
            existing_tables = {
                row["name"]
                for row in conn.execute(
                    "SELECT name FROM sqlite_master "
                    "WHERE type='table' AND name NOT LIKE 'sqlite_%'"
                ).fetchall()
            }
            if existing_tables and current_version != SCHEMA_VERSION:
                raise IncompatibleDatabaseError(
                    f"این پایگاه داده برای نسخه {APP_VERSION} ساخته نشده است. "
                    f"نسخه {APP_VERSION} به پایگاه داده تازه نیاز دارد و مهاجرت خودکار "
                    "از نسخه‌های قبلی پشتیبانی نمی‌شود."
                )
            _apply_journal_mode(conn)
            cur = conn.cursor()

            cur.execute("""
                CREATE TABLE IF NOT EXISTS settings (
                    key TEXT PRIMARY KEY,
                    value TEXT NOT NULL DEFAULT ''
                ) WITHOUT ROWID
            """)

            cur.execute("""
                CREATE TABLE IF NOT EXISTS employees (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    name TEXT NOT NULL UNIQUE CHECK (length(trim(name)) > 0),
                    role TEXT NOT NULL DEFAULT 'فروشنده',
                    phone TEXT DEFAULT '',
                    is_active INTEGER NOT NULL DEFAULT 1 CHECK (is_active IN (0, 1)),
                    permissions TEXT DEFAULT 'دسترسی کامل',
                    password TEXT DEFAULT '',
                    created_at TEXT NOT NULL DEFAULT '',
                    updated_at TEXT DEFAULT NULL,
                    last_login_at TEXT DEFAULT NULL,
                    row_version INTEGER NOT NULL DEFAULT 1
                )
            """)

            cur.execute("""
                CREATE VIEW IF NOT EXISTS users AS
                SELECT id, name, role, phone, is_active, permissions, password, created_at, updated_at, last_login_at
                FROM employees;
            """)

            cur.execute("""
                CREATE TABLE IF NOT EXISTS access_level_data_scopes (
                    access_level_name TEXT PRIMARY KEY,
                    mode TEXT NOT NULL DEFAULT 'self'
                        CHECK (mode IN ('all', 'self', 'access_levels', 'users'))
                ) WITHOUT ROWID
            """)

            cur.execute("""
                CREATE TABLE IF NOT EXISTS access_level_scope_levels (
                    access_level_name TEXT NOT NULL,
                    selected_access_level_name TEXT NOT NULL,
                    PRIMARY KEY (access_level_name, selected_access_level_name),
                    FOREIGN KEY (access_level_name)
                        REFERENCES access_level_data_scopes(access_level_name)
                        ON DELETE CASCADE
                ) WITHOUT ROWID
            """)

            cur.execute("""
                CREATE TABLE IF NOT EXISTS access_level_scope_users (
                    access_level_name TEXT NOT NULL,
                    employee_id INTEGER NOT NULL,
                    PRIMARY KEY (access_level_name, employee_id),
                    FOREIGN KEY (access_level_name)
                        REFERENCES access_level_data_scopes(access_level_name)
                        ON DELETE CASCADE,
                    FOREIGN KEY (employee_id) REFERENCES employees(id) ON DELETE CASCADE
                ) WITHOUT ROWID
            """)

            cur.execute("""
                CREATE TABLE IF NOT EXISTS suppliers (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    name TEXT NOT NULL COLLATE NOCASE UNIQUE
                        CHECK (length(trim(name)) > 0),
                    phone TEXT DEFAULT '',
                    address TEXT DEFAULT '',
                    notes TEXT DEFAULT '',
                    created_at TEXT NOT NULL DEFAULT '',
                    updated_at TEXT NOT NULL DEFAULT '',
                    row_version INTEGER NOT NULL DEFAULT 1
                )
            """)

            cur.execute("""
                CREATE TABLE IF NOT EXISTS customers (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    name TEXT NOT NULL CHECK (length(trim(name)) > 0),
                    phone TEXT DEFAULT '',
                    notes TEXT DEFAULT '',
                    created_at TEXT NOT NULL DEFAULT '',
                    updated_at TEXT NOT NULL DEFAULT '',
                    row_version INTEGER NOT NULL DEFAULT 1,
                    national_id TEXT DEFAULT '',
                    address TEXT DEFAULT '',
                    last_modified_by TEXT DEFAULT '',
                    last_modified_at TEXT DEFAULT ''
                )
            """)

            cur.execute("""
                CREATE TABLE IF NOT EXISTS products (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    code TEXT NOT NULL UNIQUE CHECK (length(trim(code)) > 0),
                    serial_number TEXT NOT NULL DEFAULT '',
                    name TEXT NOT NULL CHECK (length(trim(name)) > 0),
                    category TEXT NOT NULL CHECK (length(trim(category)) > 0),
                    sub_category TEXT DEFAULT '',
                    brand TEXT DEFAULT '',
                    model TEXT DEFAULT '',
                    specs_json TEXT DEFAULT '{}',
                    description TEXT DEFAULT '',
                    reorder_point INTEGER NOT NULL DEFAULT 1 CHECK (reorder_point >= 0),
                    default_profit_pct REAL NOT NULL DEFAULT 20.0
                        CHECK (default_profit_pct >= 0),
                    is_active INTEGER NOT NULL DEFAULT 1 CHECK (is_active IN (0, 1)),
                    created_at TEXT NOT NULL DEFAULT '',
                    updated_at TEXT NOT NULL DEFAULT '',
                    row_version INTEGER NOT NULL DEFAULT 1
                )
            """)

            cur.execute("""
                CREATE TABLE IF NOT EXISTS batches (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    batch_code TEXT NOT NULL UNIQUE CHECK (length(trim(batch_code)) > 0),
                    product_id INTEGER NOT NULL,
                    serial_numbers TEXT DEFAULT '',
                    supplier_id INTEGER,
                    buyer_employee_id INTEGER,
                    invoice_number TEXT DEFAULT '',
                    purchase_date TEXT NOT NULL CHECK (length(trim(purchase_date)) > 0),
                    initial_qty INTEGER NOT NULL CHECK (initial_qty > 0),
                    sold_qty INTEGER NOT NULL DEFAULT 0 CHECK (sold_qty >= 0),
                    returned_qty INTEGER NOT NULL DEFAULT 0 CHECK (returned_qty >= 0),
                    remaining_qty INTEGER NOT NULL CHECK (remaining_qty >= 0),
                    unit_purchase_price INTEGER NOT NULL CHECK (unit_purchase_price >= 0),
                    extra_cost_total INTEGER NOT NULL DEFAULT 0 CHECK (extra_cost_total >= 0),
                    upgrade_cost_unit INTEGER NOT NULL DEFAULT 0 CHECK (upgrade_cost_unit >= 0),
                    unit_cost_price INTEGER NOT NULL CHECK (unit_cost_price >= 0),
                    suggested_sell_price INTEGER NOT NULL CHECK (suggested_sell_price >= 0),
                    profit_pct REAL NOT NULL DEFAULT 0,
                    paid_amount INTEGER NOT NULL DEFAULT 0 CHECK (paid_amount >= 0),
                    settlement_status TEXT NOT NULL DEFAULT 'تسویه شده',
                    colors_json TEXT NOT NULL DEFAULT '[]',
                    initial_specs TEXT DEFAULT '',
                    final_specs TEXT DEFAULT '',
                    supplier_name_snapshot TEXT DEFAULT '',
                    notes TEXT DEFAULT '',
                    created_at TEXT NOT NULL DEFAULT '',
                    updated_at TEXT NOT NULL DEFAULT '',
                    row_version INTEGER NOT NULL DEFAULT 1,
                    settlement_subtype TEXT NOT NULL DEFAULT '',
                    check_due_date TEXT DEFAULT '',
                    check_status TEXT DEFAULT '',
                    purchase_invoice_code TEXT NOT NULL DEFAULT '',
                    payment_type TEXT NOT NULL DEFAULT 'cash'
                        CHECK (payment_type IN ('cash', 'check', 'installment', 'partial', 'mixed')),
                    CONSTRAINT ck_batches_stock_balance CHECK (
                        sold_qty + returned_qty <= initial_qty
                        AND remaining_qty = initial_qty - sold_qty - returned_qty
                    ),
                    FOREIGN KEY(product_id) REFERENCES products(id),
                    FOREIGN KEY(supplier_id) REFERENCES suppliers(id),
                    FOREIGN KEY(buyer_employee_id) REFERENCES employees(id)
                )
            """)

            cur.execute("""
                CREATE TABLE IF NOT EXISTS upgrades (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    target_batch_id INTEGER NOT NULL,
                    part_batch_id INTEGER,
                    technician_id INTEGER,
                    target_qty INTEGER NOT NULL DEFAULT 1 CHECK (target_qty > 0),
                    part_qty_used INTEGER NOT NULL CHECK (part_qty_used >= 0),
                    stock_deducted_qty INTEGER NOT NULL DEFAULT 0 CHECK (stock_deducted_qty >= 0),
                    part_unit_cost INTEGER NOT NULL DEFAULT 0 CHECK (part_unit_cost >= 0),
                    labor_cost_unit INTEGER NOT NULL DEFAULT 0 CHECK (labor_cost_unit >= 0),
                    added_cost_unit INTEGER NOT NULL DEFAULT 0 CHECK (added_cost_unit >= 0),
                    upgrade_date TEXT NOT NULL,
                    serial_number TEXT DEFAULT '',
                    manual_part_description TEXT DEFAULT '',
                    old_specs TEXT DEFAULT '',
                    new_specs TEXT DEFAULT '',
                    notes TEXT DEFAULT '',
                    created_at TEXT NOT NULL DEFAULT '',
                    updated_at TEXT NOT NULL DEFAULT '',
                    row_version INTEGER NOT NULL DEFAULT 1,
                    CONSTRAINT ck_upgrades_distinct_batches CHECK (
                        part_batch_id IS NULL OR part_batch_id <> target_batch_id
                    ),
                    FOREIGN KEY(target_batch_id) REFERENCES batches(id),
                    FOREIGN KEY(part_batch_id) REFERENCES batches(id),
                    FOREIGN KEY(technician_id) REFERENCES employees(id)
                )
            """)

            cur.execute("""
                CREATE TABLE IF NOT EXISTS sales (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    invoice_number TEXT NOT NULL,
                    product_id INTEGER NOT NULL,
                    batch_id INTEGER NOT NULL,
                    serial_number TEXT DEFAULT '',
                    seller_employee_id INTEGER,
                    customer_name TEXT DEFAULT '',
                    customer_phone TEXT DEFAULT '',
                    qty INTEGER NOT NULL CHECK (qty > 0),
                    returned_qty INTEGER NOT NULL DEFAULT 0 CHECK (returned_qty >= 0 AND returned_qty <= qty),
                    suggested_unit_price INTEGER NOT NULL CHECK (suggested_unit_price >= 0),
                    actual_unit_price INTEGER NOT NULL CHECK (actual_unit_price >= 0),
                    unit_cost_price INTEGER NOT NULL CHECK (unit_cost_price >= 0),
                    unit_discount INTEGER NOT NULL DEFAULT 0 CHECK (unit_discount >= 0),
                    total_discount INTEGER NOT NULL DEFAULT 0 CHECK (total_discount >= 0),
                    price_Markup_unit INTEGER NOT NULL DEFAULT 0 CHECK (price_Markup_unit >= 0),
                    unit_profit INTEGER NOT NULL DEFAULT 0,
                    total_profit INTEGER NOT NULL DEFAULT 0,
                    total_amount INTEGER NOT NULL CHECK (total_amount >= 0),
                    paid_amount INTEGER NOT NULL CHECK (paid_amount >= 0),
                    settlement_status TEXT NOT NULL DEFAULT 'تسویه شده',
                    sale_datetime TEXT NOT NULL,
                    warranty_company TEXT DEFAULT '',
                    warranty_start TEXT DEFAULT '',
                    warranty_months INTEGER NOT NULL DEFAULT 0,
                    warranty_days INTEGER NOT NULL DEFAULT 0,
                    warranty_end TEXT DEFAULT '',
                    specifications TEXT DEFAULT '',
                    colors_json TEXT NOT NULL DEFAULT '[]',
                    notes TEXT DEFAULT '',
                    created_at TEXT NOT NULL DEFAULT '',
                    updated_at TEXT NOT NULL DEFAULT '',
                    row_version INTEGER NOT NULL DEFAULT 1,
                    customer_id INTEGER,
                    payment_type TEXT NOT NULL DEFAULT 'cash'
                        CHECK (payment_type IN ('cash', 'check', 'installment', 'partial', 'mixed')),
                    settlement_subtype TEXT NOT NULL DEFAULT '',
                    check_due_date TEXT DEFAULT '',
                    check_status TEXT DEFAULT '',
                    extra_cost_share INTEGER NOT NULL DEFAULT 0 CHECK (extra_cost_share >= 0),
                    FOREIGN KEY(product_id) REFERENCES products(id),
                    FOREIGN KEY(batch_id) REFERENCES batches(id),
                    FOREIGN KEY(seller_employee_id) REFERENCES employees(id),
                    FOREIGN KEY(customer_id) REFERENCES customers(id) ON DELETE SET NULL
                )
            """)

            cur.execute("""
                CREATE TABLE IF NOT EXISTS service_catalog (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    code TEXT NOT NULL UNIQUE,
                    service_type TEXT NOT NULL,
                    name TEXT NOT NULL,
                    default_fee INTEGER NOT NULL CHECK (default_fee >= 0),
                    default_side_cost INTEGER NOT NULL DEFAULT 0 CHECK (default_side_cost >= 0),
                    description TEXT DEFAULT '',
                    is_active INTEGER NOT NULL DEFAULT 1 CHECK (is_active IN (0, 1)),
                    created_at TEXT NOT NULL DEFAULT '',
                    updated_at TEXT NOT NULL DEFAULT '',
                    row_version INTEGER NOT NULL DEFAULT 1
                )
            """)

            cur.execute("""
                CREATE TABLE IF NOT EXISTS service_price_history (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    service_id INTEGER NOT NULL,
                    change_date TEXT NOT NULL,
                    old_fee INTEGER CHECK (old_fee IS NULL OR old_fee >= 0),
                    new_fee INTEGER CHECK (new_fee IS NULL OR new_fee >= 0),
                    created_at TEXT NOT NULL DEFAULT '',
                    updated_at TEXT NOT NULL DEFAULT '',
                    FOREIGN KEY(service_id) REFERENCES service_catalog(id)
                )
            """)

            cur.execute("""
                CREATE TABLE IF NOT EXISTS service_records (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    invoice_number TEXT NOT NULL,
                    service_id INTEGER,
                    seller_employee_id INTEGER,
                    technician_employee_id INTEGER,
                    service_type TEXT NOT NULL,
                    service_name TEXT NOT NULL,
                    customer_name TEXT DEFAULT '',
                    historical_tariff INTEGER NOT NULL CHECK (historical_tariff >= 0),
                    service_fee INTEGER NOT NULL CHECK (service_fee >= 0),
                    side_cost INTEGER NOT NULL DEFAULT 0 CHECK (side_cost >= 0),
                    paid_amount INTEGER NOT NULL CHECK (paid_amount >= 0),
                    net_profit INTEGER NOT NULL DEFAULT 0,
                    settlement_status TEXT NOT NULL DEFAULT 'تسویه شده',
                    service_datetime TEXT NOT NULL,
                    description TEXT DEFAULT '',
                    created_at TEXT NOT NULL DEFAULT '',
                    updated_at TEXT NOT NULL DEFAULT '',
                    row_version INTEGER NOT NULL DEFAULT 1,
                    settlement_subtype TEXT NOT NULL DEFAULT '',
                    check_due_date TEXT DEFAULT '',
                    check_status TEXT DEFAULT '',
                    customer_phone TEXT DEFAULT '',
                    customer_id INTEGER,
                    payment_type TEXT NOT NULL DEFAULT 'cash'
                        CHECK (payment_type IN ('cash', 'check', 'installment', 'partial', 'mixed')),
                    extra_cost_share INTEGER NOT NULL DEFAULT 0 CHECK (extra_cost_share >= 0),
                    qty INTEGER NOT NULL DEFAULT 1 CHECK (qty > 0),
                    unit_service_fee INTEGER NOT NULL DEFAULT 0 CHECK (unit_service_fee >= 0),
                    FOREIGN KEY(service_id) REFERENCES service_catalog(id) ON DELETE SET NULL,
                    FOREIGN KEY(seller_employee_id) REFERENCES employees(id),
                    FOREIGN KEY(technician_employee_id) REFERENCES employees(id),
                    FOREIGN KEY(customer_id) REFERENCES customers(id) ON DELETE SET NULL
                )
            """)

            cur.execute("""
                CREATE TABLE IF NOT EXISTS payments (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    ref_type TEXT NOT NULL,
                    ref_id INTEGER NOT NULL,
                    amount INTEGER NOT NULL CHECK (amount >= 0),
                    payment_date TEXT NOT NULL,
                    notes TEXT DEFAULT '',
                    created_at TEXT NOT NULL DEFAULT '',
                    updated_at TEXT NOT NULL DEFAULT '',
                    row_version INTEGER NOT NULL DEFAULT 1
                )
            """)

            cur.execute("""
                CREATE TABLE IF NOT EXISTS audit_logs (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    action_time TEXT NOT NULL,
                    action_type TEXT NOT NULL,
                    details TEXT NOT NULL,
                    created_at TEXT NOT NULL DEFAULT '',
                    updated_at TEXT NOT NULL DEFAULT ''
                )
            """)

            cur.execute("""
                CREATE TABLE IF NOT EXISTS installment_plans (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    sale_id INTEGER UNIQUE,
                    customer_id INTEGER,
                    total_bill INTEGER NOT NULL CHECK (total_bill >= 0),
                    down_payment INTEGER NOT NULL DEFAULT 0 CHECK (down_payment >= 0),
                    financed_amount INTEGER NOT NULL CHECK (financed_amount >= 0),
                    installment_count INTEGER NOT NULL CHECK (installment_count > 0),
                    interval_days INTEGER NOT NULL DEFAULT 30 CHECK (interval_days > 0),
                    start_due_date TEXT NOT NULL DEFAULT '',
                    status TEXT NOT NULL DEFAULT 'active'
                        CHECK (status IN ('active', 'completed', 'cancelled')),
                    notes TEXT DEFAULT '',
                    last_modified_by TEXT DEFAULT '',
                    last_modified_at TEXT DEFAULT '',
                    created_at TEXT NOT NULL DEFAULT '',
                    updated_at TEXT NOT NULL DEFAULT '',
                    row_version INTEGER NOT NULL DEFAULT 1,
                    first_installment_paid INTEGER NOT NULL DEFAULT 0 CHECK (first_installment_paid IN (0, 1)),
                    ref_type TEXT NOT NULL DEFAULT 'sale' CHECK (ref_type IN ('sale', 'service')),
                    service_record_id INTEGER UNIQUE,
                    due_timezone TEXT NOT NULL DEFAULT 'Asia/Tehran',
                    FOREIGN KEY(sale_id) REFERENCES sales(id) ON DELETE CASCADE,
                    FOREIGN KEY(customer_id) REFERENCES customers(id) ON DELETE SET NULL,
                    FOREIGN KEY(service_record_id) REFERENCES service_records(id) ON DELETE CASCADE
                )
            """)

            cur.execute("""
                CREATE TABLE IF NOT EXISTS checks (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    direction TEXT NOT NULL DEFAULT 'receivable'
                        CHECK (direction IN ('receivable', 'payable')),
                    ref_type TEXT NOT NULL DEFAULT 'sale'
                        CHECK (ref_type IN ('sale', 'batch', 'service')),
                    ref_id INTEGER NOT NULL DEFAULT 0,
                    invoice_number TEXT NOT NULL DEFAULT '',
                    customer_id INTEGER,
                    supplier_id INTEGER,
                    party_name TEXT DEFAULT '',
                    party_phone TEXT DEFAULT '',
                    check_number TEXT DEFAULT '',
                    amount INTEGER NOT NULL CHECK (amount >= 0),
                    due_date TEXT NOT NULL DEFAULT '',
                    status TEXT NOT NULL DEFAULT 'pending'
                        CHECK (status IN ('pending', 'cleared', 'bounced')),
                    cleared_date TEXT DEFAULT '',
                    notes TEXT DEFAULT '',
                    last_modified_by TEXT DEFAULT '',
                    last_modified_at TEXT DEFAULT '',
                    created_at TEXT NOT NULL DEFAULT '',
                    updated_at TEXT NOT NULL DEFAULT '',
                    row_version INTEGER NOT NULL DEFAULT 1,
                    due_timezone TEXT NOT NULL DEFAULT 'Asia/Tehran',
                    FOREIGN KEY(customer_id) REFERENCES customers(id) ON DELETE SET NULL,
                    FOREIGN KEY(supplier_id) REFERENCES suppliers(id) ON DELETE SET NULL
                )
            """)

            cur.execute("""
                CREATE TABLE IF NOT EXISTS invoice_headers (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    invoice_kind TEXT NOT NULL CHECK (invoice_kind IN ('sale', 'batch', 'service')),
                    invoice_number TEXT NOT NULL,
                    party_id INTEGER,
                    party_name TEXT DEFAULT '',
                    party_phone TEXT DEFAULT '',
                    operator_id INTEGER,
                    total_amount INTEGER NOT NULL DEFAULT 0 CHECK (total_amount >= 0),
                    paid_amount INTEGER NOT NULL DEFAULT 0 CHECK (paid_amount >= 0),
                    settlement_status TEXT NOT NULL DEFAULT 'تسویه شده',
                    settlement_subtype TEXT NOT NULL DEFAULT '',
                    check_due_date TEXT DEFAULT '',
                    check_status TEXT DEFAULT '',
                    first_installment_paid INTEGER NOT NULL DEFAULT 0 CHECK (first_installment_paid IN (0, 1)),
                    item_count INTEGER NOT NULL DEFAULT 1 CHECK (item_count >= 1),
                    invoice_datetime TEXT NOT NULL DEFAULT '',
                    notes TEXT DEFAULT '',
                    last_modified_by TEXT DEFAULT '',
                    last_modified_at TEXT DEFAULT '',
                    created_at TEXT NOT NULL DEFAULT '',
                    updated_at TEXT NOT NULL DEFAULT '',
                    row_version INTEGER NOT NULL DEFAULT 1,
                    extra_cost_total INTEGER NOT NULL DEFAULT 0 CHECK (extra_cost_total >= 0),
                    extra_cost_mode TEXT NOT NULL DEFAULT 'proportional',
                    timezone_snapshot TEXT NOT NULL DEFAULT 'Asia/Tehran',
                    UNIQUE(invoice_kind, invoice_number)
                )
            """)

            cur.execute("""
                CREATE TABLE IF NOT EXISTS installment_payments (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    plan_id INTEGER NOT NULL,
                    installment_no INTEGER NOT NULL CHECK (installment_no > 0),
                    due_date TEXT NOT NULL,
                    due_amount INTEGER NOT NULL CHECK (due_amount >= 0),
                    paid_amount INTEGER NOT NULL DEFAULT 0 CHECK (paid_amount >= 0),
                    paid_date TEXT DEFAULT '',
                    status TEXT NOT NULL DEFAULT 'pending'
                        CHECK (status IN ('pending', 'partial', 'paid')),
                    notes TEXT DEFAULT '',
                    last_modified_by TEXT DEFAULT '',
                    last_modified_at TEXT DEFAULT '',
                    created_at TEXT NOT NULL DEFAULT '',
                    updated_at TEXT NOT NULL DEFAULT '',
                    row_version INTEGER NOT NULL DEFAULT 1,
                    due_timezone TEXT NOT NULL DEFAULT 'Asia/Tehran',
                    UNIQUE(plan_id, installment_no),
                    FOREIGN KEY(plan_id) REFERENCES installment_plans(id) ON DELETE CASCADE
                )
            """)

            cur.execute("""
                CREATE TABLE IF NOT EXISTS supplier_installment_plans (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    purchase_invoice_code TEXT NOT NULL UNIQUE,
                    batch_id INTEGER NOT NULL,
                    supplier_id INTEGER,
                    total_bill INTEGER NOT NULL CHECK (total_bill >= 0),
                    down_payment INTEGER NOT NULL DEFAULT 0 CHECK (down_payment >= 0),
                    financed_amount INTEGER NOT NULL CHECK (financed_amount >= 0),
                    installment_count INTEGER NOT NULL CHECK (installment_count > 0),
                    interval_days INTEGER NOT NULL DEFAULT 30 CHECK (interval_days > 0),
                    start_due_date TEXT NOT NULL DEFAULT '',
                    status TEXT NOT NULL DEFAULT 'active'
                        CHECK (status IN ('active', 'completed', 'cancelled')),
                    notes TEXT DEFAULT '',
                    last_modified_by TEXT DEFAULT '',
                    last_modified_at TEXT DEFAULT '',
                    created_at TEXT NOT NULL DEFAULT '',
                    updated_at TEXT NOT NULL DEFAULT '',
                    row_version INTEGER NOT NULL DEFAULT 1,
                    first_installment_paid INTEGER NOT NULL DEFAULT 0 CHECK (first_installment_paid IN (0, 1)),
                    due_timezone TEXT NOT NULL DEFAULT 'Asia/Tehran',
                    FOREIGN KEY(batch_id) REFERENCES batches(id) ON DELETE CASCADE,
                    FOREIGN KEY(supplier_id) REFERENCES suppliers(id) ON DELETE SET NULL
                )
            """)

            cur.execute("""
                CREATE TABLE IF NOT EXISTS supplier_installment_payments (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    plan_id INTEGER NOT NULL,
                    installment_no INTEGER NOT NULL CHECK (installment_no > 0),
                    due_date TEXT NOT NULL,
                    due_amount INTEGER NOT NULL CHECK (due_amount >= 0),
                    paid_amount INTEGER NOT NULL DEFAULT 0 CHECK (paid_amount >= 0),
                    paid_date TEXT DEFAULT '',
                    status TEXT NOT NULL DEFAULT 'pending'
                        CHECK (status IN ('pending', 'partial', 'paid')),
                    notes TEXT DEFAULT '',
                    last_modified_by TEXT DEFAULT '',
                    last_modified_at TEXT DEFAULT '',
                    created_at TEXT NOT NULL DEFAULT '',
                    updated_at TEXT NOT NULL DEFAULT '',
                    row_version INTEGER NOT NULL DEFAULT 1,
                    due_timezone TEXT NOT NULL DEFAULT 'Asia/Tehran',
                    UNIQUE(plan_id, installment_no),
                    FOREIGN KEY(plan_id) REFERENCES supplier_installment_plans(id) ON DELETE CASCADE
                )
            """)

            cur.execute("""
                CREATE TABLE IF NOT EXISTS proforma_invoices (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    proforma_number TEXT NOT NULL UNIQUE CHECK (length(trim(proforma_number)) > 0),
                    customer_id INTEGER,
                    customer_name TEXT DEFAULT '',
                    customer_phone TEXT DEFAULT '',
                    seller_employee_id INTEGER,
                    proforma_datetime TEXT NOT NULL,
                    valid_until TEXT DEFAULT '',
                    status TEXT NOT NULL DEFAULT 'open'
                        CHECK (status IN ('open', 'converted', 'cancelled')),
                    converted_sale_invoice TEXT DEFAULT '',
                    total_amount INTEGER NOT NULL DEFAULT 0 CHECK (total_amount >= 0),
                    notes TEXT DEFAULT '',
                    last_modified_by TEXT DEFAULT '',
                    last_modified_at TEXT DEFAULT '',
                    created_at TEXT NOT NULL DEFAULT '',
                    updated_at TEXT NOT NULL DEFAULT '',
                    row_version INTEGER NOT NULL DEFAULT 1,
                    extra_cost_total INTEGER NOT NULL DEFAULT 0 CHECK (extra_cost_total >= 0),
                    payment_type TEXT NOT NULL DEFAULT 'cash'
                        CHECK (payment_type IN ('cash', 'check', 'installment', 'partial', 'mixed')),
                    settlement_status TEXT NOT NULL DEFAULT 'تسویه شده',
                    settlement_subtype TEXT NOT NULL DEFAULT 'تسویه نقدی',
                    paid_amount INTEGER NOT NULL DEFAULT 0 CHECK (paid_amount >= 0),
                    check_due_date TEXT DEFAULT '',
                    check_status TEXT DEFAULT '',
                    first_installment_paid INTEGER NOT NULL DEFAULT 0 CHECK (first_installment_paid IN (0, 1)),
                    installment_count INTEGER NOT NULL DEFAULT 4 CHECK (installment_count > 0),
                    installment_interval_days INTEGER NOT NULL DEFAULT 30 CHECK (installment_interval_days > 0),
                    installment_start_due TEXT DEFAULT '',
                    converted_service_invoice TEXT DEFAULT '',
                    extra_cost_mode TEXT NOT NULL DEFAULT 'proportional',
                    timezone_snapshot TEXT NOT NULL DEFAULT 'Asia/Tehran',
                    FOREIGN KEY(customer_id) REFERENCES customers(id) ON DELETE SET NULL,
                    FOREIGN KEY(seller_employee_id) REFERENCES employees(id) ON DELETE SET NULL
                )
            """)

            cur.execute("""
                CREATE TABLE IF NOT EXISTS proforma_items (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    proforma_id INTEGER NOT NULL,
                    line_no INTEGER NOT NULL DEFAULT 1 CHECK (line_no > 0),
                    product_id INTEGER DEFAULT NULL,
                    batch_id INTEGER DEFAULT NULL,
                    qty INTEGER NOT NULL CHECK (qty > 0),
                    suggested_unit_price INTEGER NOT NULL DEFAULT 0 CHECK (suggested_unit_price >= 0),
                    actual_unit_price INTEGER NOT NULL CHECK (actual_unit_price >= 0),
                    line_total INTEGER NOT NULL CHECK (line_total >= 0),
                    serial_number TEXT DEFAULT '',
                    warranty_company TEXT DEFAULT '',
                    warranty_start TEXT DEFAULT '',
                    warranty_months INTEGER NOT NULL DEFAULT 0,
                    warranty_days INTEGER NOT NULL DEFAULT 0,
                    warranty_end TEXT DEFAULT '',
                    specifications TEXT DEFAULT '',
                    colors_json TEXT NOT NULL DEFAULT '[]',
                    notes TEXT DEFAULT '',
                    created_at TEXT NOT NULL DEFAULT '',
                    updated_at TEXT NOT NULL DEFAULT '',
                    row_version INTEGER NOT NULL DEFAULT 1,
                    item_kind TEXT NOT NULL DEFAULT 'product' CHECK (item_kind IN ('product', 'service')),
                    service_id INTEGER DEFAULT NULL,
                    service_type TEXT DEFAULT '',
                    service_name TEXT DEFAULT '',
                    side_cost INTEGER NOT NULL DEFAULT 0 CHECK (side_cost >= 0),
                    extra_cost_share INTEGER NOT NULL DEFAULT 0 CHECK (extra_cost_share >= 0),
                    settlement_status TEXT NOT NULL DEFAULT 'تسویه شده',
                    settlement_subtype TEXT NOT NULL DEFAULT 'تسویه نقدی',
                    paid_amount INTEGER NOT NULL DEFAULT 0 CHECK (paid_amount >= 0),
                    payment_type TEXT NOT NULL DEFAULT 'cash' CHECK (payment_type IN ('cash', 'check', 'installment', 'partial', 'mixed')),
                    check_due_date TEXT DEFAULT '',
                    check_status TEXT DEFAULT '',
                    FOREIGN KEY(proforma_id) REFERENCES proforma_invoices(id) ON DELETE CASCADE,
                    FOREIGN KEY(product_id) REFERENCES products(id),
                    FOREIGN KEY(batch_id) REFERENCES batches(id),
                    FOREIGN KEY(service_id) REFERENCES service_catalog(id) ON DELETE SET NULL
                )
            """)

            cur.execute("""
                CREATE TABLE IF NOT EXISTS settlement_bundles (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    ref_type TEXT NOT NULL CHECK (ref_type IN ('sale', 'batch', 'service', 'proforma')),
                    invoice_number TEXT NOT NULL,
                    direction TEXT NOT NULL DEFAULT 'receivable' CHECK (direction IN ('receivable', 'payable')),
                    total_amount INTEGER NOT NULL DEFAULT 0 CHECK (total_amount >= 0),
                    settled_paid INTEGER NOT NULL DEFAULT 0 CHECK (settled_paid >= 0),
                    unpaid_balance INTEGER NOT NULL DEFAULT 0 CHECK (unpaid_balance >= 0),
                    overpaid_credit INTEGER NOT NULL DEFAULT 0 CHECK (overpaid_credit >= 0),
                    progress_state TEXT NOT NULL DEFAULT 'تسویه شده',
                    timing_state TEXT NOT NULL DEFAULT '',
                    payment_method_label TEXT NOT NULL DEFAULT 'نقدی',
                    components_json TEXT NOT NULL DEFAULT '[]',
                    last_modified_by TEXT DEFAULT '',
                    last_modified_at TEXT DEFAULT '',
                    created_at TEXT NOT NULL DEFAULT '',
                    updated_at TEXT NOT NULL DEFAULT '',
                    row_version INTEGER NOT NULL DEFAULT 1,
                    UNIQUE(ref_type, invoice_number)
                )
            """)

            cur.execute("""
                CREATE TABLE IF NOT EXISTS payment_events (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    event_uid TEXT NOT NULL UNIQUE,
                    ref_type TEXT NOT NULL CHECK (ref_type IN ('sale', 'batch', 'service', 'proforma', 'party')),
                    ref_id INTEGER NOT NULL DEFAULT 0,
                    invoice_number TEXT NOT NULL DEFAULT '',
                    component_id TEXT DEFAULT '',
                    event_type TEXT NOT NULL CHECK (event_type IN ('payment', 'scheduled', 'allocation', 'reversal', 'bounce', 'recovery', 'cancel', 'adjustment', 'overpayment_credit')),
                    method TEXT NOT NULL CHECK (method IN ('cash', 'check', 'installment')),
                    amount INTEGER NOT NULL CHECK (amount >= 0),
                    affects_settled INTEGER NOT NULL DEFAULT 1 CHECK (affects_settled IN (-1, 0, 1)),
                    direction TEXT NOT NULL DEFAULT 'receivable' CHECK (direction IN ('receivable', 'payable')),
                    party_id INTEGER,
                    occurred_at_utc TEXT NOT NULL,
                    due_date TEXT DEFAULT '',
                    due_at_utc TEXT DEFAULT '',
                    operator_id INTEGER,
                    operator_name TEXT DEFAULT '',
                    reference TEXT DEFAULT '',
                    note TEXT DEFAULT '',
                    linked_event_id TEXT DEFAULT '',
                    check_id INTEGER,
                    installment_slot_id TEXT DEFAULT '',
                    timezone_snapshot TEXT NOT NULL DEFAULT 'Asia/Tehran',
                    due_timezone TEXT NOT NULL DEFAULT 'Asia/Tehran',
                    created_at TEXT NOT NULL DEFAULT '',
                    updated_at TEXT NOT NULL DEFAULT ''
                )
            """)

            validate_schema_column_order(conn)

            # نام فروشگاه به هر پایگاه داده تعلق دارد؛ تنظیمات عمومی برنامه
            # در app_config.json نگهداری می‌شوند.
            default_settings = {
                "shop_name": str(self.cfg.get("last_store_name") or self.cfg.get("shop_name") or "فروشگاه من"),
                "app_version": APP_VERSION,
                "schema_version": str(SCHEMA_VERSION),
                "display_timezone": str(
                    self.cfg.get("display_timezone")
                    or self.cfg.get("business_timezone")
                    or datetime_format.DEFAULT_TIMEZONE
                ),
                "business_timezone": str(self.cfg.get("business_timezone") or datetime_format.DEFAULT_TIMEZONE),
                "ntp_enabled": "1" if self.cfg.get("ntp_enabled", True) else "0",
                "ntp_server": str(self.cfg.get("ntp_server") or ""),
            }
            for k, v in default_settings.items():
                cur.execute(
                    "INSERT OR IGNORE INTO settings (key, value) VALUES (?, ?)",
                    (k, v),
                )

            # Activity timestamps are ISO-like local datetimes with millisecond precision.
            # The audit columns are appended in one stable order on every operational table:
            # created_at, updated_at. Business dates (sale_datetime, purchase_date, etc.)
            # remain separate and are never changed by these triggers.
            activity_tables = (
                "products", "batches", "sales", "upgrades", "service_catalog",
                "service_records", "suppliers", "customers", "payments",
                "service_price_history", "audit_logs",
                "installment_plans", "installment_payments",
                "supplier_installment_plans", "supplier_installment_payments",
                "checks", "invoice_headers", "proforma_invoices", "proforma_items",
                "settlement_bundles", "payment_events",
            )
            for table_name in activity_tables:
                conn.execute(f"DROP TRIGGER IF EXISTS trg_{table_name}_updated_at_insert")
                conn.execute(f"DROP TRIGGER IF EXISTS trg_{table_name}_updated_at_update")
                conn.execute(f"""
                    CREATE TRIGGER trg_{table_name}_updated_at_insert
                    AFTER INSERT ON {table_name}
                    FOR EACH ROW
                    BEGIN
                        UPDATE {table_name}
                        SET created_at = CASE
                                WHEN NEW.created_at IS NULL OR NEW.created_at=''
                                THEN strftime('%Y-%m-%dT%H:%M:%fZ', 'now')
                                ELSE NEW.created_at END,
                            updated_at = CASE
                                WHEN NEW.updated_at IS NULL OR NEW.updated_at=''
                                THEN strftime('%Y-%m-%dT%H:%M:%fZ', 'now')
                                ELSE NEW.updated_at END
                        WHERE id = NEW.id;
                    END
                """)
                rv_set_sql = (
                    ", row_version = CASE WHEN NEW.row_version = OLD.row_version "
                    "THEN OLD.row_version + 1 ELSE NEW.row_version END"
                    if table_name in ROW_VERSION_TABLES
                    else ""
                )
                conn.execute(f"""
                    CREATE TRIGGER trg_{table_name}_updated_at_update
                    AFTER UPDATE ON {table_name}
                    FOR EACH ROW
                    WHEN NEW.updated_at IS OLD.updated_at
                    BEGIN
                        UPDATE {table_name}
                        SET updated_at = CASE
                            WHEN julianday(OLD.updated_at) IS NOT NULL
                             AND strftime('%Y-%m-%dT%H:%M:%fZ', 'now') <= OLD.updated_at
                            THEN strftime(
                                '%Y-%m-%dT%H:%M:%fZ',
                                julianday(OLD.updated_at) + (2.0 / 86400000.0)
                            )
                            ELSE strftime('%Y-%m-%dT%H:%M:%fZ', 'now')
                        END{rv_set_sql}
                        WHERE id = NEW.id;
                    END
                """)
                conn.execute(f"DROP TRIGGER IF EXISTS trg_{table_name}_created_at_immutable")
                conn.execute(f"""
                    CREATE TRIGGER trg_{table_name}_created_at_immutable
                    AFTER UPDATE OF created_at ON {table_name}
                    FOR EACH ROW
                    WHEN OLD.created_at IS NOT NULL AND OLD.created_at != '' AND NEW.created_at IS NOT OLD.created_at
                    BEGIN
                        UPDATE {table_name}
                        SET created_at = OLD.created_at
                        WHERE id = NEW.id;
                    END
                """)

            # User lifecycle audit triggers:
            # created_at: immutable UTC ISO-8601 instant initialized on insert.
            # updated_at: NULL on insert, updated ONLY when core user data changes.
            # last_login_at: NULL on insert, updated without affecting updated_at or created_at.
            conn.execute("DROP TRIGGER IF EXISTS trg_employees_updated_at_insert")
            conn.execute("DROP TRIGGER IF EXISTS trg_employees_updated_at_update")
            conn.execute("""
                CREATE TRIGGER trg_employees_updated_at_insert
                AFTER INSERT ON employees
                FOR EACH ROW
                BEGIN
                    UPDATE employees
                    SET created_at = CASE
                            WHEN NEW.created_at IS NULL OR NEW.created_at=''
                            THEN strftime('%Y-%m-%dT%H:%M:%fZ', 'now')
                            ELSE NEW.created_at END,
                        updated_at = NEW.updated_at,
                        last_login_at = NEW.last_login_at
                    WHERE id = NEW.id;
                END
            """)
            conn.execute("""
                CREATE TRIGGER trg_employees_updated_at_update
                AFTER UPDATE ON employees
                FOR EACH ROW
                WHEN (NEW.name <> OLD.name
                   OR NEW.role <> OLD.role
                   OR COALESCE(NEW.phone, '') <> COALESCE(OLD.phone, '')
                   OR NEW.is_active <> OLD.is_active
                   OR COALESCE(NEW.permissions, '') <> COALESCE(OLD.permissions, '')
                   OR COALESCE(NEW.password, '') <> COALESCE(OLD.password, ''))
                  AND (NEW.updated_at IS OLD.updated_at)
                BEGIN
                    UPDATE employees
                    SET updated_at = CASE
                        WHEN OLD.updated_at IS NOT NULL
                         AND julianday(OLD.updated_at) IS NOT NULL
                         AND strftime('%Y-%m-%dT%H:%M:%fZ', 'now') <= OLD.updated_at
                        THEN strftime(
                            '%Y-%m-%dT%H:%M:%fZ',
                            julianday(OLD.updated_at) + (2.0 / 86400000.0)
                        )
                        ELSE strftime('%Y-%m-%dT%H:%M:%fZ', 'now')
                    END,
                    row_version = CASE
                        WHEN NEW.row_version = OLD.row_version THEN OLD.row_version + 1
                        ELSE NEW.row_version
                    END
                    WHERE id = NEW.id;
                END
            """)

            # Index the same COALESCE expression used by the default activity sort,
            # followed by the stable primary-key tie-breaker.
            for table_name in (
                "products", "batches", "sales", "upgrades", "service_catalog",
                "service_records", "suppliers", "employees", "customers", "payments",
                "installment_plans", "installment_payments",
                "supplier_installment_plans", "supplier_installment_payments",
                "checks", "invoice_headers", "proforma_invoices", "proforma_items",
                "settlement_bundles", "payment_events",
            ):
                conn.execute(
                    f"CREATE INDEX IF NOT EXISTS idx_{table_name}_activity "
                    f"ON {table_name}(COALESCE(updated_at, created_at) DESC, id DESC)"
                )
            for index_sql in (
                "CREATE INDEX IF NOT EXISTS idx_products_taxonomy ON products(category, sub_category, updated_at DESC, id DESC)",
                "CREATE INDEX IF NOT EXISTS idx_products_serial ON products(serial_number)",
                "CREATE INDEX IF NOT EXISTS idx_batches_serial ON batches(serial_numbers)",
                "CREATE INDEX IF NOT EXISTS idx_batches_code ON batches(batch_code)",
                "CREATE INDEX IF NOT EXISTS idx_sales_serial ON sales(serial_number)",
                "CREATE INDEX IF NOT EXISTS idx_batches_product_stock ON batches(product_id, remaining_qty)",
                "CREATE INDEX IF NOT EXISTS idx_batches_product_activity ON batches(product_id, updated_at DESC, id DESC)",
                "CREATE INDEX IF NOT EXISTS idx_batches_supplier_activity ON batches(supplier_id, updated_at DESC, id DESC)",
                "CREATE INDEX IF NOT EXISTS idx_batches_buyer_activity ON batches(buyer_employee_id, updated_at DESC, id DESC)",
                "CREATE INDEX IF NOT EXISTS idx_sales_batch_activity ON sales(batch_id, updated_at DESC, id DESC)",
                "CREATE INDEX IF NOT EXISTS idx_sales_product_activity ON sales(product_id, updated_at DESC, id DESC)",
                "CREATE INDEX IF NOT EXISTS idx_sales_seller_activity ON sales(seller_employee_id, updated_at DESC, id DESC)",
                "CREATE INDEX IF NOT EXISTS idx_upgrades_target_activity ON upgrades(target_batch_id, updated_at DESC, id DESC)",
                "CREATE INDEX IF NOT EXISTS idx_upgrades_part_activity ON upgrades(part_batch_id, updated_at DESC, id DESC)",
                "CREATE INDEX IF NOT EXISTS idx_upgrades_technician_activity ON upgrades(technician_id, updated_at DESC, id DESC)",
                "CREATE INDEX IF NOT EXISTS idx_service_records_service_activity ON service_records(service_id, updated_at DESC, id DESC)",
                "CREATE INDEX IF NOT EXISTS idx_services_seller_activity ON service_records(seller_employee_id, updated_at DESC, id DESC)",
                "CREATE INDEX IF NOT EXISTS idx_services_technician_activity ON service_records(technician_employee_id, updated_at DESC, id DESC)",
                "CREATE INDEX IF NOT EXISTS idx_service_history_service_date ON service_price_history(service_id, change_date DESC, id DESC)",
                "CREATE INDEX IF NOT EXISTS idx_payments_reference ON payments(ref_type, ref_id, payment_date DESC)",
                "CREATE INDEX IF NOT EXISTS idx_employees_permission_activity ON employees(permissions, updated_at DESC, id DESC)",
                "CREATE INDEX IF NOT EXISTS idx_access_scope_users_employee ON access_level_scope_users(employee_id, access_level_name)",
                "CREATE INDEX IF NOT EXISTS idx_sales_customer_phone ON sales(customer_phone)",
                "CREATE INDEX IF NOT EXISTS idx_sales_invoice_number ON sales(invoice_number)",
                "CREATE INDEX IF NOT EXISTS idx_service_records_invoice_number ON service_records(invoice_number)",
                "CREATE INDEX IF NOT EXISTS idx_audit_logs_action_time ON audit_logs(action_time DESC, id DESC)",
                "CREATE INDEX IF NOT EXISTS idx_products_active_cat ON products(is_active, category, sub_category, id DESC)",
                "CREATE INDEX IF NOT EXISTS idx_products_name ON products(name)",
                "CREATE INDEX IF NOT EXISTS idx_batches_purchase_date ON batches(purchase_date DESC, id DESC)",
                "CREATE INDEX IF NOT EXISTS idx_batches_settlement ON batches(settlement_status, paid_amount)",
                "CREATE INDEX IF NOT EXISTS idx_sales_sale_datetime ON sales(sale_datetime DESC, id DESC)",
                "CREATE INDEX IF NOT EXISTS idx_sales_settlement ON sales(settlement_status, paid_amount)",
                "CREATE INDEX IF NOT EXISTS idx_services_service_datetime ON service_records(service_datetime DESC, id DESC)",
                "CREATE INDEX IF NOT EXISTS idx_upgrades_upgrade_date ON upgrades(upgrade_date DESC, id DESC)",
                "CREATE INDEX IF NOT EXISTS idx_customers_phone ON customers(phone)",
                "CREATE INDEX IF NOT EXISTS idx_customers_name ON customers(name)",
                "CREATE INDEX IF NOT EXISTS idx_sales_customer_id ON sales(customer_id, sale_datetime DESC, id DESC)",
                "CREATE INDEX IF NOT EXISTS idx_sales_payment_type ON sales(payment_type, sale_datetime DESC, id DESC)",
                "CREATE INDEX IF NOT EXISTS idx_inst_plans_customer ON installment_plans(customer_id, status, id DESC)",
                "CREATE INDEX IF NOT EXISTS idx_inst_plans_sale ON installment_plans(sale_id)",
                "CREATE INDEX IF NOT EXISTS idx_inst_plans_service ON installment_plans(service_record_id)",
                "CREATE INDEX IF NOT EXISTS idx_inst_pay_plan ON installment_payments(plan_id, installment_no)",
                "CREATE INDEX IF NOT EXISTS idx_inst_pay_due ON installment_payments(status, due_date, id)",
                "CREATE INDEX IF NOT EXISTS idx_checks_dir_status_due ON checks(direction, status, due_date, id DESC)",
                "CREATE INDEX IF NOT EXISTS idx_checks_ref ON checks(ref_type, ref_id)",
                "CREATE INDEX IF NOT EXISTS idx_checks_invoice ON checks(invoice_number)",
                "CREATE INDEX IF NOT EXISTS idx_checks_customer ON checks(customer_id, status, due_date)",
                "CREATE INDEX IF NOT EXISTS idx_checks_supplier ON checks(supplier_id, status, due_date)",
                "CREATE INDEX IF NOT EXISTS idx_inv_headers_kind_num ON invoice_headers(invoice_kind, invoice_number)",
                "CREATE INDEX IF NOT EXISTS idx_inv_headers_datetime ON invoice_headers(invoice_datetime DESC, id DESC)",
                "CREATE INDEX IF NOT EXISTS idx_batches_pinv ON batches(purchase_invoice_code, id DESC)",
                "CREATE INDEX IF NOT EXISTS idx_batches_invoice_num ON batches(invoice_number)",
                "CREATE INDEX IF NOT EXISTS idx_sup_inst_plans_sup ON supplier_installment_plans(supplier_id, status, id DESC)",
                "CREATE INDEX IF NOT EXISTS idx_sup_inst_plans_pinv ON supplier_installment_plans(purchase_invoice_code)",
                "CREATE INDEX IF NOT EXISTS idx_sup_inst_pay_plan ON supplier_installment_payments(plan_id, installment_no)",
                "CREATE INDEX IF NOT EXISTS idx_sup_inst_pay_due ON supplier_installment_payments(status, due_date, id)",
                "CREATE INDEX IF NOT EXISTS idx_proforma_num ON proforma_invoices(proforma_number)",
                "CREATE INDEX IF NOT EXISTS idx_proforma_status_dt ON proforma_invoices(status, proforma_datetime DESC, id DESC)",
                "CREATE INDEX IF NOT EXISTS idx_proforma_items_pf ON proforma_items(proforma_id, line_no)",
                "CREATE INDEX IF NOT EXISTS idx_proforma_items_prod ON proforma_items(product_id)",
                "CREATE INDEX IF NOT EXISTS idx_proforma_items_batch ON proforma_items(batch_id)",
                "CREATE INDEX IF NOT EXISTS idx_service_records_cust_dt ON service_records(customer_id, service_datetime DESC, id DESC)",
                "CREATE INDEX IF NOT EXISTS idx_service_records_cust_phone ON service_records(customer_phone)",
                "CREATE INDEX IF NOT EXISTS idx_audit_logs_activity ON audit_logs(COALESCE(updated_at, created_at) DESC, id DESC)",
                "CREATE INDEX IF NOT EXISTS idx_settlement_bundles_ref ON settlement_bundles(ref_type, invoice_number)",
                "CREATE INDEX IF NOT EXISTS idx_payment_events_ref ON payment_events(ref_type, invoice_number, id ASC)",
                "CREATE INDEX IF NOT EXISTS idx_payment_events_party ON payment_events(direction, party_id, occurred_at_utc DESC, id DESC)",
                "CREATE INDEX IF NOT EXISTS idx_payment_events_check ON payment_events(check_id, id ASC)",
            ):
                conn.execute(index_sql)

            # Seed default taxonomy if new database has no taxonomy configuration yet
            self._taxonomy_seed_missing = False
            cat_row = cur.execute("SELECT value FROM settings WHERE key='product_catalog_config'").fetchone()
            if not cat_row:
                seed_data = load_default_taxonomy_from_seed()
                if seed_data:
                    cur.execute(
                        "INSERT INTO settings (key, value) VALUES (?, ?)",
                        ("product_catalog_config", json.dumps(seed_data, ensure_ascii=False)),
                    )
                    if seed_data.get("color_field_title"):
                        cur.execute(
                            "INSERT OR IGNORE INTO settings (key, value) VALUES (?, ?)",
                            ("color_field_title", str(seed_data.get("color_field_title")).strip()),
                        )
                    if seed_data.get("color_button_text"):
                        cur.execute(
                            "INSERT OR IGNORE INTO settings (key, value) VALUES (?, ?)",
                            ("color_button_text", str(seed_data.get("color_button_text")).strip()),
                        )
                else:
                    self._taxonomy_seed_missing = True
                    cur.execute(
                        "INSERT INTO settings (key, value) VALUES (?, ?)",
                        ("product_catalog_config", json.dumps({
                            "categories": [],
                            "subcategories": {},
                            "attributes": {},
                            "colors": [],
                            "service_types": []
                        }, ensure_ascii=False)),
                    )

            conn.execute(f"PRAGMA user_version = {SCHEMA_VERSION}")

            conn.commit()

    def _normalize_application_config(self):
        """Normalize current application settings without database migration."""
        reconciled, _ = reconcile_app_config(self.cfg)
        self.cfg.clear()
        self.cfg.update(reconciled)
        self.cfg["app_version"] = get_live_app_version()
        self.cfg["backup_dir"] = os.path.dirname(os.path.abspath(self.db_path)) or "."
        self.cfg["db_path"] = os.path.abspath(self.db_path)
        try:
            db_cal = self.get_setting("calendar_format", "")
            if db_cal:
                self.cfg["calendar_type"] = datetime_format.CALENDAR_LOOKUP.get(
                    str(db_cal).strip().lower(), self.cfg["calendar_type"]
                )
            db_tf = self.get_setting("time_format", "")
            if db_tf:
                self.cfg["time_format"] = datetime_format.TIME_FORMAT_LOOKUP.get(
                    str(db_tf).strip().lower(), self.cfg["time_format"]
                )
            db_tz = self.get_setting("business_timezone", "")
            if db_tz:
                self.cfg["business_timezone"] = datetime_format.normalize_timezone_name(db_tz)
            db_dtz = self.get_setting("display_timezone", "")
            if db_dtz:
                self.cfg["display_timezone"] = datetime_format.normalize_timezone_name(db_dtz)
            db_ntp_en = self.get_setting("ntp_enabled", "")
            if db_ntp_en != "":
                self.cfg["ntp_enabled"] = str(db_ntp_en).strip() in ("1", "true", "True")
            db_ntp_srv = self.get_setting("ntp_server", "")
            if db_ntp_srv:
                self.cfg["ntp_server"] = str(db_ntp_srv).strip()
            db_ntp_list = self.get_setting("ntp_servers", "")
            if db_ntp_list:
                try:
                    parsed_srvs = json.loads(db_ntp_list)
                    if isinstance(parsed_srvs, list) and parsed_srvs:
                        self.cfg["ntp_servers"] = datetime_format.normalize_ntp_server_list(parsed_srvs)
                except Exception:
                    pass
            db_lang = self.get_setting("app_language", "")
            if db_lang:
                self.cfg["language"] = "en" if str(db_lang).strip().lower() == "en" else "fa"
            db_scope = self.get_setting("historical_render_scope", "")
            if db_scope in ("all", "new_only"):
                self.cfg["historical_render_scope"] = db_scope
            datetime_format.ntp_service.configure(
                enabled=bool(self.cfg.get("ntp_enabled", True)),
                preferred_server=str(self.cfg.get("ntp_server") or ""),
                server_configs=self.cfg.get("ntp_servers"),
            )
            db_shop = self.get_setting("shop_name", "")
            if db_shop:
                self.cfg["last_store_name"] = str(db_shop).strip()
        except Exception:
            pass

    def get_setting(self, key, default=""):
        with self.get_connection() as conn:
            row = conn.execute(
                "SELECT value FROM settings WHERE key = ?", (key,)
            ).fetchone()
            return row["value"] if row else default

    def set_setting(self, key, value, conn=None):
        self._ensure_writable()
        if str(key) == "access_levels":
            self._require_perm_if_acting(("settings.manage_access", "employees.manage_access"), "تغییر سطوح دسترسی", conn=conn)
        if conn is not None:
            conn.execute(
                "INSERT OR REPLACE INTO settings (key, value) VALUES (?, ?)",
                (key, str(value)),
            )
            return

        def _tx(c):
            c.execute(
                "INSERT OR REPLACE INTO settings (key, value) VALUES (?, ?)",
                (key, str(value)),
            )

        self.run_write_transaction(_tx, check_writable=False)

    def set_settings_batch(self, mapping: dict, conn=None):
        """Batch multiple settings in a single connection transaction."""
        if not mapping:
            return
        self._ensure_writable()
        if "access_levels" in mapping:
            self._require_perm_if_acting(("settings.manage_access", "employees.manage_access"), "تغییر سطوح دسترسی", conn=conn)
        items = [(str(k), str(v)) for k, v in mapping.items()]
        if conn is not None:
            conn.executemany(
                "INSERT OR REPLACE INTO settings (key, value) VALUES (?, ?)",
                items,
            )
            return

        def _tx(c):
            c.executemany(
                "INSERT OR REPLACE INTO settings (key, value) VALUES (?, ?)",
                items,
            )

        self.run_write_transaction(_tx, check_writable=False)

    def get_product_catalog_config(self):
        """Return a normalized, per-database product taxonomy and specification catalog."""
        raw = self.get_setting("product_catalog_config", "{}")
        try:
            config = json.loads(raw or "{}")
        except (TypeError, ValueError, json.JSONDecodeError):
            config = {}
        if not isinstance(config, dict):
            config = {}

        raw_categories = config.get("categories")
        categories = raw_categories if isinstance(raw_categories, list) else []
        raw_subcategories = config.get("subcategories")
        raw_attributes = config.get("attributes")
        raw_colors = config.get("colors")
        raw_service_types = config.get("service_types")
        raw_removed_defaults = config.get("removed_default_subcategories")

        removed_default_subcategories = {}
        if isinstance(raw_removed_defaults, dict):
            for category, values in raw_removed_defaults.items():
                if not isinstance(values, list):
                    continue
                removed_default_subcategories[str(category)] = list(dict.fromkeys(
                    str(value).strip() for value in values
                    if value is not None and str(value).strip()
                ))

        subcategories = {}
        if isinstance(raw_subcategories, dict):
            for category, values in raw_subcategories.items():
                if not isinstance(values, list):
                    continue
                subcategories[str(category)] = list(dict.fromkeys(
                    str(value).strip() for value in values if value is not None and str(value).strip()
                ))

        attributes = {}
        if isinstance(raw_attributes, dict):
            for category, items in raw_attributes.items():
                if not isinstance(items, list):
                    continue
                normalized_items = []
                for item in items:
                    if not isinstance(item, dict):
                        continue
                    name = str(item.get("name", "") or "").strip()
                    if not name:
                        continue
                    values = item.get("values", [])
                    if not isinstance(values, list):
                        values = []
                    normalized_item = {
                        "name": name,
                        "values": list(dict.fromkeys(
                            str(value).strip() for value in values
                            if value is not None and str(value).strip()
                        )),
                        "subcategory": str(item.get("subcategory", "") or "").strip(),
                    }
                    display_name = str(item.get("display_name", "") or item.get("label", "") or "").strip()
                    if display_name:
                        normalized_item["display_name"] = display_name
                        normalized_item["label"] = display_name
                    elif str(item.get("label", "") or "").strip():
                        normalized_item["label"] = str(item.get("label", "") or "").strip()
                    normalized_items.append(normalized_item)
                attributes[str(category)] = normalized_items

        colors = raw_colors if isinstance(raw_colors, list) else []
        result = {
            "categories": list(dict.fromkeys(
                str(value).strip() for value in categories
                if value is not None and str(value).strip()
            )),
            "subcategories": subcategories,
            "attributes": attributes,
            "colors": list(dict.fromkeys(
                str(value).strip() for value in colors
                if value is not None and str(value).strip()
            )),
            "service_types": list(dict.fromkeys(
                str(value).strip() for value in (
                    raw_service_types if isinstance(raw_service_types, list)
                    else []
                )
                if value is not None and str(value).strip()
            )),
        }
        if isinstance(raw_removed_defaults, dict):
            result["removed_default_subcategories"] = removed_default_subcategories
        if config.get("color_field_title"):
            result["color_field_title"] = str(config.get("color_field_title")).strip()
        if config.get("color_button_text"):
            result["color_button_text"] = str(config.get("color_button_text")).strip()
        return result

    def save_product_catalog_config(self, config, conn=None):
        """Validate and persist product taxonomy in the active database."""
        if not isinstance(config, dict):
            raise ValueError("ساختار شخصی‌سازی کالا معتبر نیست.")

        categories = config.get("categories", [])
        subcategories = config.get("subcategories", {})
        attributes = config.get("attributes", {})
        colors = config.get("colors", [])
        service_types = config.get("service_types", [])
        removed_default_subcategories = config.get("removed_default_subcategories", {})
        if not isinstance(categories, list) or not isinstance(subcategories, dict):
            raise ValueError("ساختار دسته‌بندی یا زیرمجموعه‌ها معتبر نیست.")
        if not isinstance(attributes, dict) or not isinstance(colors, list):
            raise ValueError("ساختار مشخصات فنی یا رنگ‌ها معتبر نیست.")
        if not isinstance(service_types, list):
            raise ValueError("فهرست نوع خدمات معتبر نیست.")
        if not isinstance(removed_default_subcategories, dict):
            raise ValueError("فهرست زیرمجموعه‌های غیرفعال معتبر نیست.")

        def _norm_cat_lbl(val):
            t = "" if val is None else str(val)
            t = t.replace("\u064a", "\u06cc").replace("\u0643", "\u06a9")
            t = t.replace("\u200c", "").replace("\u200d", "").replace("\ufeff", "")
            return re.sub(r"\s+", "", t).casefold()

        other_key = _norm_cat_lbl("سایر موارد")

        clean_categories = list(dict.fromkeys(
            str(value).strip() for value in categories
            if value is not None and str(value).strip()
        ))
        other_cats = [c for c in clean_categories if _norm_cat_lbl(c) == other_key]
        clean_categories = [c for c in clean_categories if _norm_cat_lbl(c) != other_key]
        if other_cats:
            clean_categories.append(other_cats[0])

        clean_subcategories = {}
        for category, values in subcategories.items():
            if not isinstance(values, list):
                raise ValueError(f"فهرست زیرمجموعه‌های «{category}» معتبر نیست.")
            raw_subs = list(dict.fromkeys(
                str(value).strip() for value in values
                if value is not None and str(value).strip()
            ))
            other_subs = [s for s in raw_subs if _norm_cat_lbl(s) == other_key or "سایرموارد" in _norm_cat_lbl(s)]
            clean_subs = [s for s in raw_subs if _norm_cat_lbl(s) != other_key and "سایرموارد" not in _norm_cat_lbl(s)]
            if other_subs:
                clean_subs.append(other_subs[0])
            clean_subcategories[str(category)] = clean_subs

        clean_removed_defaults = {}
        for category, values in removed_default_subcategories.items():
            if not isinstance(values, list):
                raise ValueError(f"فهرست زیرمجموعه‌های غیرفعال «{category}» معتبر نیست.")
            clean_removed_defaults[str(category)] = list(dict.fromkeys(
                str(value).strip() for value in values
                if value is not None and str(value).strip()
            ))

        clean_attributes = {}
        for category, items in attributes.items():
            if not isinstance(items, list):
                raise ValueError(f"فهرست مشخصات «{category}» معتبر نیست.")
            clean_items = []
            for item in items:
                if not isinstance(item, dict):
                    raise ValueError(f"یکی از مشخصات «{category}» ساختار معتبری ندارد.")
                name = str(item.get("name", "") or "").strip()
                if not name:
                    continue
                values = item.get("values", [])
                if not isinstance(values, list):
                    raise ValueError(f"مقادیر مشخصهٔ «{name}» باید به‌صورت فهرست باشند.")
                clean_item = {
                    "name": name,
                    "values": list(dict.fromkeys(
                        str(value).strip() for value in values
                        if value is not None and str(value).strip()
                    )),
                    "subcategory": str(item.get("subcategory", "") or "").strip(),
                }
                label = str(item.get("label", "") or "").strip()
                if label:
                    clean_item["label"] = label
                clean_items.append(clean_item)
            clean_attributes[str(category)] = clean_items

        clean = {
            "categories": clean_categories,
            "subcategories": clean_subcategories,
            "removed_default_subcategories": clean_removed_defaults,
            "attributes": clean_attributes,
            "colors": list(dict.fromkeys(
                str(value).strip() for value in colors
                if value is not None and str(value).strip()
            )),
            "service_types": list(dict.fromkeys(
                str(value).strip() for value in service_types
                if value is not None and str(value).strip()
            )),
        }
        if config.get("color_field_title"):
            clean["color_field_title"] = str(config.get("color_field_title")).strip()
        if config.get("color_button_text"):
            clean["color_button_text"] = str(config.get("color_button_text")).strip()
        serialized = json.dumps(clean, ensure_ascii=False, separators=(",", ":"))
        self._ensure_writable()
        if conn is not None:
            conn.execute(
                "INSERT INTO settings (key, value) VALUES (?, ?) "
                "ON CONFLICT(key) DO UPDATE SET value=excluded.value",
                ("product_catalog_config", serialized),
            )
            return
        self.set_setting("product_catalog_config", serialized)

    def _active_datetime_prefs(self, conn=None):
        """Return active (calendar_format, time_format) from settings without opening nested connections."""
        cal = self.cfg.get("calendar_type", datetime_format.CALENDAR_JALALI) or datetime_format.CALENDAR_JALALI
        tf = self.cfg.get("time_format", datetime_format.TIME_FORMAT_24H) or datetime_format.TIME_FORMAT_24H
        try:
            if conn is not None:
                rows = conn.execute(
                    "SELECT key, value FROM settings WHERE key IN ('calendar_format', 'time_format')"
                ).fetchall()
                for row in rows:
                    if row["key"] == "calendar_format" and row["value"]:
                        cal = row["value"]
                    elif row["key"] == "time_format" and row["value"]:
                        tf = row["value"]
            else:
                cal = self.get_setting("calendar_format", cal) or cal
                tf = self.get_setting("time_format", tf) or tf
        except Exception:
            pass
        return cal, tf

    def _active_timezone_name(self, conn=None) -> str:
        """Return validated default business/due IANA timezone name (default ``Asia/Tehran``)."""
        tz_name = str(self.cfg.get("business_timezone") or datetime_format.DEFAULT_TIMEZONE)
        try:
            if conn is not None:
                row = conn.execute(
                    "SELECT value FROM settings WHERE key='business_timezone'"
                ).fetchone()
                if row and row["value"]:
                    tz_name = str(row["value"])
            else:
                db_tz = self.get_setting("business_timezone", "")
                if db_tz:
                    tz_name = str(db_tz)
        except Exception:
            pass
        return datetime_format.normalize_timezone_name(tz_name)

    def _display_timezone_name(self, conn=None) -> str:
        """Return validated display IANA timezone name for clock/report rendering (distinct from saved due_timezone)."""
        tz_name = str(
            self.cfg.get("display_timezone")
            or self.cfg.get("business_timezone")
            or datetime_format.DEFAULT_TIMEZONE
        )
        try:
            if conn is not None:
                row = conn.execute(
                    "SELECT value FROM settings WHERE key='display_timezone'"
                ).fetchone()
                if row and row["value"]:
                    tz_name = str(row["value"])
            else:
                db_dtz = self.get_setting("display_timezone", "")
                if db_dtz:
                    tz_name = str(db_dtz)
        except Exception:
            pass
        return datetime_format.normalize_timezone_name(tz_name)

    def _canon_utc(self, value: Optional[str], conn=None, *, use_now_if_date_only: bool = True) -> str:
        """Convert any UI/ISO date or datetime string into canonical UTC ISO-8601 ``YYYY-MM-DDTHH:MM:SS.fffZ``."""
        raw = str(value or "").strip()
        if not raw:
            return datetime_format.now_utc_iso()
        cal, _tf = self._active_datetime_prefs(conn=conn)
        tz_name = self._active_timezone_name(conn=conn)
        try:
            return datetime_format.to_canonical_utc_instant(
                raw, active_cal=cal, tz_name=tz_name, use_current_time_if_date_only=use_now_if_date_only
            )
        except ValueError:
            return raw

    def _canon_greg(self, value: Optional[str], conn=None, *, default_today: bool = False) -> str:
        """Convert any Jalali/Hijri/Gregorian/UTC string into canonical Gregorian ``YYYY-MM-DD``."""
        cal, _tf = self._active_datetime_prefs(conn=conn)
        tz_name = self._active_timezone_name(conn=conn)
        raw = str(value or "").strip()
        if not raw:
            return datetime_format.today_gregorian_str(tz_name=tz_name) if default_today else ""
        try:
            return datetime_format.to_canonical_gregorian_date(raw, active_cal=cal, tz_name=tz_name)
        except ValueError:
            return raw

    def _local_date_range_to_utc(self, date_from: str = "", date_to: str = "", conn=None) -> tuple[str, str]:
        """Convert inclusive local business-date filter bounds into UTC ISO-8601 bounds."""
        from datetime import datetime as _dt, timezone as _tz
        cal, _tf = self._active_datetime_prefs(conn=conn)
        tz_name = self._display_timezone_name(conn=conn)
        tz = datetime_format.resolve_timezone(tz_name)
        start_utc = ""
        end_utc = ""
        d_from = self._canon_greg(date_from, conn=conn) if str(date_from or "").strip() else ""
        d_to = self._canon_greg(date_to, conn=conn) if str(date_to or "").strip() else ""
        if d_from and len(d_from) >= 10:
            try:
                y, m, d = [int(x) for x in d_from[:10].split("-")]
                local_start = _dt(y, m, d, 0, 0, 0, 0, tzinfo=tz)
                start_utc = local_start.astimezone(_tz.utc).strftime("%Y-%m-%dT%H:%M:%S.000Z")
            except (ValueError, TypeError):
                start_utc = d_from
        if d_to and len(d_to) >= 10:
            try:
                y, m, d = [int(x) for x in d_to[:10].split("-")]
                local_end = _dt(y, m, d, 23, 59, 59, 999000, tzinfo=tz)
                end_utc = local_end.astimezone(_tz.utc).strftime("%Y-%m-%dT%H:%M:%S.999Z")
            except (ValueError, TypeError):
                end_utc = d_to
        return start_utc, end_utc

    def log_audit(self, conn, action_type, details):
        tz_snap = datetime_format.timezone_snapshot_label(self._active_timezone_name(conn=conn))
        now_utc_str = datetime_format.now_utc_iso()
        detail_txt = str(details or "")
        if tz_snap and f"[{tz_snap}]" not in detail_txt:
            detail_txt = f"{detail_txt} [{tz_snap}]".strip()
        conn.execute(
            "INSERT INTO audit_logs (action_time, action_type, details) VALUES (?, ?, ?)",
            (now_utc_str, action_type, detail_txt),
        )

    def generate_next_code(
        self, table, column, prefix, start_num=1001, *, conn=None
    ):
        """Generate a code, optionally inside the caller's serialized write transaction."""
        allowed_columns = {
            "products": {"code"},
            "batches": {"batch_code", "invoice_number", "purchase_invoice_code"},
            "sales": {"invoice_number"},
            "service_catalog": {"code"},
            "service_records": {"invoice_number"},
            "proforma_invoices": {"proforma_number"},
        }
        if column not in allowed_columns.get(table, set()):
            raise ValueError("جدول یا ستون تولید کد معتبر نیست.")

        def query_next(connection):
            rows = connection.execute(
                f"SELECT {column} FROM {table} WHERE {column} LIKE ?",
                (f"{prefix}%",),
            ).fetchall()
            max_num = int(start_num) - 1
            for row in rows:
                value = str(row[0] or "")[len(prefix):]
                if value.isdigit():
                    max_num = max(max_num, int(value))
            kind_map = {
                ("sales", "invoice_number"): "sale",
                ("batches", "purchase_invoice_code"): "batch",
                ("batches", "invoice_number"): "batch",
                ("service_records", "invoice_number"): "service",
            }
            hdr_kind = kind_map.get((table, column))
            if hdr_kind:
                hrows = connection.execute(
                    "SELECT invoice_number FROM invoice_headers WHERE invoice_kind=? AND invoice_number LIKE ?",
                    (hdr_kind, f"{prefix}%"),
                ).fetchall()
                for row in hrows:
                    value = str(row[0] or "")[len(prefix):]
                    if value.isdigit():
                        max_num = max(max_num, int(value))
            if table == "batches" and column in ("purchase_invoice_code", "batch_code"):
                other_col = "batch_code" if column == "purchase_invoice_code" else "purchase_invoice_code"
                brows = connection.execute(
                    f"SELECT {other_col} FROM batches WHERE {other_col} LIKE ?",
                    (f"{prefix}%",),
                ).fetchall()
                for row in brows:
                    value = str(row[0] or "")[len(prefix):]
                    if value.isdigit():
                        max_num = max(max_num, int(value))
            return f"{prefix}{max_num + 1}"

        if conn is not None:
            return query_next(conn)
        with self.get_connection() as connection:
            return query_next(connection)

    def _next_available_invoice_code(self, conn, invoice_kind: str, field: str, prefix: str, start_num: int = 1001) -> str:
        """Allocate the next unused sequential code in a strict collision-free loop."""
        table_map = {
            "sale": "sales",
            "batch": "batches",
            "service": "service_records",
            "proforma": "proforma_invoices",
        }
        tbl = table_map[invoice_kind]
        if invoice_kind == "proforma":
            col = "proforma_number"
        elif field in ("batch_code", "purchase_invoice_code", "invoice_number"):
            col = field
        else:
            col = "invoice_number"
        candidate = self.generate_next_code(tbl, col, prefix, start_num, conn=conn)
        seq = int(candidate[len(prefix):]) if candidate.startswith(prefix) and candidate[len(prefix):].isdigit() else start_num
        while True:
            cand = f"{prefix}{seq}"
            exists_op = conn.execute(f"SELECT 1 FROM {tbl} WHERE {col}=? LIMIT 1", (cand,)).fetchone()
            exists_hdr = None
            exists_alt = None
            if col in ("invoice_number", "purchase_invoice_code") and invoice_kind in ("sale", "batch", "service"):
                exists_hdr = conn.execute(
                    "SELECT 1 FROM invoice_headers WHERE invoice_kind=? AND invoice_number=? LIMIT 1",
                    (invoice_kind, cand),
                ).fetchone()
            if invoice_kind == "batch" and col in ("purchase_invoice_code", "batch_code"):
                exists_alt = conn.execute(
                    "SELECT 1 FROM batches WHERE batch_code=? OR purchase_invoice_code=? LIMIT 1",
                    (cand, cand),
                ).fetchone()
            if not exists_op and not exists_hdr and not exists_alt:
                return cand
            seq += 1

    def _inspect_invoice_conflict(self, conn, invoice_kind: str, field: str, value: str) -> Optional[dict]:
        """Return live conflict metadata + row_version when an invoice/batch number already exists."""
        clean_val = str(value or "").strip()
        if not clean_val:
            return None
        hdr = None
        if field in ("invoice_number", "purchase_invoice_code"):
            hdr = conn.execute(
                "SELECT * FROM invoice_headers WHERE invoice_kind=? AND invoice_number=?",
                (invoice_kind, clean_val),
            ).fetchone()
        if invoice_kind == "sale":
            rows = conn.execute(
                """SELECT id, qty, total_amount, paid_amount, customer_name, settlement_status,
                          sale_datetime, row_version FROM sales WHERE invoice_number=? ORDER BY id ASC""",
                (clean_val,),
            ).fetchall()
            if not rows and not hdr:
                return None
            rv = int(hdr["row_version"]) if hdr else max(int(r["row_version"] or 1) for r in rows)
            return {
                "existing_version": rv,
                "summary": {
                    "party_name": (hdr["party_name"] if hdr else (rows[0]["customer_name"] if rows else "")) or "مشتری حضوری",
                    "total_amount": int(hdr["total_amount"]) if hdr else sum(int(r["total_amount"] or 0) for r in rows),
                    "paid_amount": int(hdr["paid_amount"]) if hdr else sum(int(r["paid_amount"] or 0) for r in rows),
                    "invoice_datetime": (hdr["invoice_datetime"] if hdr else (rows[0]["sale_datetime"] if rows else "")),
                    "item_count": len(rows) or (int(hdr["item_count"]) if hdr else 1),
                    "settlement_status": (hdr["settlement_status"] if hdr else (rows[0]["settlement_status"] if rows else "")),
                },
            }
        if invoice_kind == "service":
            rows = conn.execute(
                """SELECT id, service_fee, paid_amount, customer_name, settlement_status,
                          service_datetime, row_version FROM service_records WHERE invoice_number=? ORDER BY id ASC""",
                (clean_val,),
            ).fetchall()
            if not rows and not hdr:
                return None
            rv = int(hdr["row_version"]) if hdr else max(int(r["row_version"] or 1) for r in rows)
            return {
                "existing_version": rv,
                "summary": {
                    "party_name": (hdr["party_name"] if hdr else (rows[0]["customer_name"] if rows else "")) or "مشتری",
                    "total_amount": int(hdr["total_amount"]) if hdr else sum(int(r["service_fee"] or 0) for r in rows),
                    "paid_amount": int(hdr["paid_amount"]) if hdr else sum(int(r["paid_amount"] or 0) for r in rows),
                    "invoice_datetime": (hdr["invoice_datetime"] if hdr else (rows[0]["service_datetime"] if rows else "")),
                    "item_count": len(rows) or (int(hdr["item_count"]) if hdr else 1),
                    "settlement_status": (hdr["settlement_status"] if hdr else (rows[0]["settlement_status"] if rows else "")),
                },
            }
        if invoice_kind == "batch":
            where_col = (
                "batch_code" if field == "batch_code"
                else ("purchase_invoice_code" if field == "purchase_invoice_code" else "invoice_number")
            )
            rows = conn.execute(
                f"""SELECT id, batch_code, purchase_invoice_code, invoice_number, initial_qty, sold_qty, unit_purchase_price,
                           extra_cost_total, paid_amount, supplier_name_snapshot, settlement_status,
                           purchase_date, row_version
                    FROM batches WHERE {where_col}=? ORDER BY id ASC""",
                (clean_val,),
            ).fetchall()
            if not rows and not hdr:
                return None
            rv = int(hdr["row_version"]) if hdr else max(int(r["row_version"] or 1) for r in rows)
            total_b = sum(int(r["unit_purchase_price"] or 0) * int(r["initial_qty"] or 0) + int(r["extra_cost_total"] or 0) for r in rows)
            return {
                "existing_version": rv,
                "summary": {
                    "party_name": (hdr["party_name"] if hdr else (rows[0]["supplier_name_snapshot"] if rows else "")) or "تأمین‌کننده",
                    "total_amount": int(hdr["total_amount"]) if hdr else total_b,
                    "paid_amount": int(hdr["paid_amount"]) if hdr else sum(int(r["paid_amount"] or 0) for r in rows),
                    "invoice_datetime": (hdr["invoice_datetime"] if hdr else (rows[0]["purchase_date"] if rows else "")),
                    "item_count": len(rows) or (int(hdr["item_count"]) if hdr else 1),
                    "settlement_status": (hdr["settlement_status"] if hdr else (rows[0]["settlement_status"] if rows else "")),
                },
            }
        return None

    def _reverse_existing_invoice_tx(self, conn, invoice_kind: str, field: str, value: str) -> Optional[int]:
        """Atomically reverse all stock, check, payment, and installment side effects of an existing invoice."""
        clean_val = str(value or "").strip()
        prev_hdr = None
        if field in ("invoice_number", "purchase_invoice_code"):
            prev_hdr = conn.execute(
                "SELECT id, row_version FROM invoice_headers WHERE invoice_kind=? AND invoice_number=?",
                (invoice_kind, clean_val),
            ).fetchone()

        if invoice_kind == "sale":
            rows = conn.execute("SELECT id, batch_id, qty, row_version FROM sales WHERE invoice_number=?", (clean_val,)).fetchall()
            prev_ver = int(prev_hdr["row_version"]) if prev_hdr else (max(int(r["row_version"] or 1) for r in rows) if rows else 1)
            sale_ids = [int(r["id"]) for r in rows]
            for r in rows:
                upd = conn.execute(
                    "UPDATE batches SET sold_qty=sold_qty-?, remaining_qty=remaining_qty+? WHERE id=? AND sold_qty >= ?",
                    (int(r["qty"]), int(r["qty"]), int(r["batch_id"]), int(r["qty"])),
                )
                if upd.rowcount != 1:
                    raise ValueError("بازگشت موجودی فاکتور قبلی هنگام جایگزینی با ناسازگاری مواجه شد.")
            if sale_ids:
                prior_evts = conn.execute(
                    "SELECT amount, affects_settled, party_id FROM payment_events WHERE ref_type='sale' AND invoice_number=?",
                    (clean_val,),
                ).fetchall()
                prior_net = sum(int(e["amount"] or 0) * int(e["affects_settled"] or 0) for e in prior_evts)
                if prior_net > 0:
                    self._append_payment_event_tx(
                        conn,
                        ref_type="sale",
                        ref_id=sale_ids[0],
                        invoice_number=clean_val,
                        event_type=settlement_domain.EVENT_REVERSAL,
                        method=settlement_domain.METHOD_CASH,
                        amount=prior_net,
                        affects_settled=-1,
                        direction=settlement_domain.DIRECTION_RECEIVABLE,
                        party_id=prior_evts[-1]["party_id"] if prior_evts else None,
                        note="بازگشت تسویه قبلی هنگام ویرایش/جایگزینی فاکتور فروش",
                    )
                marks = ",".join("?" for _ in sale_ids)
                conn.execute(
                    f"DELETE FROM installment_payments WHERE plan_id IN (SELECT id FROM installment_plans WHERE sale_id IN ({marks}))",
                    sale_ids,
                )
                conn.execute(f"DELETE FROM installment_plans WHERE sale_id IN ({marks})", sale_ids)
                conn.execute(f"DELETE FROM payments WHERE ref_type='sale' AND ref_id IN ({marks})", sale_ids)
                conn.execute(f"DELETE FROM checks WHERE ref_type='sale' AND ref_id IN ({marks})", sale_ids)
            conn.execute("DELETE FROM checks WHERE direction='receivable' AND ref_type='sale' AND invoice_number=?", (clean_val,))
            conn.execute("DELETE FROM sales WHERE invoice_number=?", (clean_val,))
            return prev_ver

        if invoice_kind == "service":
            rows = conn.execute("SELECT id, row_version FROM service_records WHERE invoice_number=?", (clean_val,)).fetchall()
            prev_ver = int(prev_hdr["row_version"]) if prev_hdr else (max(int(r["row_version"] or 1) for r in rows) if rows else 1)
            srv_ids = [int(r["id"]) for r in rows]
            if srv_ids:
                prior_evts = conn.execute(
                    "SELECT amount, affects_settled, party_id FROM payment_events WHERE ref_type='service' AND invoice_number=?",
                    (clean_val,),
                ).fetchall()
                prior_net = sum(int(e["amount"] or 0) * int(e["affects_settled"] or 0) for e in prior_evts)
                if prior_net > 0:
                    self._append_payment_event_tx(
                        conn,
                        ref_type="service",
                        ref_id=srv_ids[0],
                        invoice_number=clean_val,
                        event_type=settlement_domain.EVENT_REVERSAL,
                        method=settlement_domain.METHOD_CASH,
                        amount=prior_net,
                        affects_settled=-1,
                        direction=settlement_domain.DIRECTION_RECEIVABLE,
                        party_id=prior_evts[-1]["party_id"] if prior_evts else None,
                        note="بازگشت تسویه قبلی هنگام ویرایش/جایگزینی فاکتور خدمات",
                    )
                marks = ",".join("?" for _ in srv_ids)
                conn.execute(
                    f"DELETE FROM installment_payments WHERE plan_id IN (SELECT id FROM installment_plans WHERE service_record_id IN ({marks}))",
                    srv_ids,
                )
                conn.execute(f"DELETE FROM installment_plans WHERE service_record_id IN ({marks})", srv_ids)
                conn.execute(f"DELETE FROM payments WHERE ref_type='service' AND ref_id IN ({marks})", srv_ids)
                conn.execute(f"DELETE FROM checks WHERE ref_type='service' AND ref_id IN ({marks})", srv_ids)
            conn.execute("DELETE FROM checks WHERE direction='receivable' AND ref_type='service' AND invoice_number=?", (clean_val,))
            conn.execute("DELETE FROM service_records WHERE invoice_number=?", (clean_val,))
            return prev_ver

        if invoice_kind == "batch":
            where_col = (
                "batch_code" if field == "batch_code"
                else ("purchase_invoice_code" if field == "purchase_invoice_code" else "invoice_number")
            )
            rows = conn.execute(
                f"SELECT id, batch_code, purchase_invoice_code, sold_qty, returned_qty, row_version FROM batches WHERE {where_col}=?",
                (clean_val,),
            ).fetchall()
            prev_ver = int(prev_hdr["row_version"]) if prev_hdr else (max(int(r["row_version"] or 1) for r in rows) if rows else 1)
            batch_ids = [int(r["id"]) for r in rows]
            for r in rows:
                if int(r["sold_qty"] or 0) > 0 or int(r["returned_qty"] or 0) > 0:
                    raise ValueError(
                        f"محموله قبلی «{r['batch_code']}» دارای سابقه فروش است و جایگزینی خودکار آن مجاز نیست."
                    )
            if batch_ids:
                inv_lookup = str(rows[0]["purchase_invoice_code"] or clean_val) if rows else clean_val
                prior_evts = conn.execute(
                    "SELECT amount, affects_settled, party_id FROM payment_events WHERE ref_type='batch' AND invoice_number IN (?, ?)",
                    (clean_val, inv_lookup),
                ).fetchall()
                prior_net = sum(int(e["amount"] or 0) * int(e["affects_settled"] or 0) for e in prior_evts)
                if prior_net > 0:
                    self._append_payment_event_tx(
                        conn,
                        ref_type="batch",
                        ref_id=batch_ids[0],
                        invoice_number=inv_lookup,
                        event_type=settlement_domain.EVENT_REVERSAL,
                        method=settlement_domain.METHOD_CASH,
                        amount=prior_net,
                        affects_settled=-1,
                        direction=settlement_domain.DIRECTION_PAYABLE,
                        party_id=prior_evts[-1]["party_id"] if prior_evts else None,
                        note="بازگشت تسویه قبلی هنگام ویرایش/جایگزینی فاکتور خرید",
                    )
                marks = ",".join("?" for _ in batch_ids)
                has_upg = conn.execute(
                    f"SELECT 1 FROM upgrades WHERE target_batch_id IN ({marks}) OR part_batch_id IN ({marks}) LIMIT 1",
                    (*batch_ids, *batch_ids),
                ).fetchone()
                if has_upg:
                    raise ValueError("محموله قبلی دارای سابقه ارتقا است و جایگزینی خودکار آن مجاز نیست.")
                conn.execute(
                    f"DELETE FROM supplier_installment_payments WHERE plan_id IN (SELECT id FROM supplier_installment_plans WHERE batch_id IN ({marks}))",
                    batch_ids,
                )
                conn.execute(f"DELETE FROM supplier_installment_plans WHERE batch_id IN ({marks})", batch_ids)
                conn.execute(f"DELETE FROM payments WHERE ref_type='batch' AND ref_id IN ({marks})", batch_ids)
                conn.execute(f"DELETE FROM checks WHERE ref_type='batch' AND ref_id IN ({marks})", batch_ids)
            conn.execute("DELETE FROM checks WHERE direction='payable' AND ref_type='batch' AND invoice_number=?", (clean_val,))
            conn.execute(f"DELETE FROM batches WHERE {where_col}=?", (clean_val,))
            return prev_ver
        return None

    def _resolve_or_raise_invoice_conflict_tx(
        self,
        conn,
        *,
        invoice_kind: str,
        field: str,
        value: str,
        prefix: str,
        start_num: int = 1001,
        conflict_resolution: Optional[str] = None,
        expected_existing_version: Optional[int] = None,
    ) -> Tuple[str, Optional[int]]:
        """Check and atomically resolve duplicate invoice/batch number conflict on LAN.

        Returns (resolved_number, bumped_version_if_replaced).
        """
        conflict = self._inspect_invoice_conflict(conn, invoice_kind, field, value)
        if not conflict:
            return value, None
        live_ver = int(conflict["existing_version"])
        res_mode = str(conflict_resolution or "").strip().lower()
        suggested = self._next_available_invoice_code(conn, invoice_kind, field, prefix, start_num)
        if res_mode == "next_number":
            return suggested, None
        if res_mode == "replace":
            if expected_existing_version is not None and int(expected_existing_version) != live_ver:
                raise DuplicateInvoiceConflictError(
                    invoice_kind=invoice_kind,
                    conflict_field=field,
                    duplicate_value=value,
                    suggested_next_number=suggested,
                    existing_version=live_ver,
                    existing_summary=conflict["summary"],
                    stale_replace=True,
                    message=(
                        f"شماره «{value}» پیش از تایید شما توسط سیستم دیگری دوباره تغییر یافت (نسخه {live_ver}). "
                        "لطفاً با اطلاعات جدید تصمیم‌گیری کنید."
                    ),
                )
            prev_ver = self._reverse_existing_invoice_tx(conn, invoice_kind, field, value)
            return value, (int(prev_ver or live_ver) + 1)
        raise DuplicateInvoiceConflictError(
            invoice_kind=invoice_kind,
            conflict_field=field,
            duplicate_value=value,
            suggested_next_number=suggested,
            existing_version=live_ver,
            existing_summary=conflict["summary"],
            stale_replace=False,
        )

    def _upsert_invoice_header_tx(
        self,
        conn,
        *,
        invoice_kind: str,
        invoice_number: str,
        party_id: Optional[int],
        party_name: str,
        party_phone: str,
        operator_id: Optional[int],
        total_amount: int,
        paid_amount: int,
        settlement_status: str,
        settlement_subtype: str,
        check_due_date: str,
        check_status: str,
        first_installment_paid: bool,
        item_count: int,
        invoice_datetime: str,
        notes: str = "",
        operator_name: str = "",
        forced_version: Optional[int] = None,
        extra_cost_total: int = 0,
        extra_cost_mode: str = "proportional",
    ) -> int:
        if not str(invoice_number or "").strip():
            return 0
        mod_at = datetime_format.now_utc_iso()
        mod_by = str(operator_name or "").strip()
        clean_extra = self._batch_integer(extra_cost_total, "هزینه جانبی کل")
        clean_extra_mode = normalize_extra_cost_mode(extra_cost_mode)
        existing = conn.execute(
            "SELECT id, row_version FROM invoice_headers WHERE invoice_kind=? AND invoice_number=?",
            (invoice_kind, invoice_number),
        ).fetchone()
        if existing:
            new_ver = int(forced_version) if forced_version is not None else int(existing["row_version"] or 1) + 1
            conn.execute(
                """
                UPDATE invoice_headers SET
                    party_id=?, party_name=?, party_phone=?, operator_id=?,
                    total_amount=?, paid_amount=?, settlement_status=?, settlement_subtype=?,
                    check_due_date=?, check_status=?, first_installment_paid=?, item_count=?,
                    invoice_datetime=?, notes=?, last_modified_by=?, last_modified_at=?,
                    row_version=?, extra_cost_total=?, extra_cost_mode=?
                WHERE id=?
                """,
                (
                    party_id, party_name, party_phone, operator_id,
                    int(total_amount), int(paid_amount), settlement_status, settlement_subtype,
                    check_due_date, check_status, 1 if first_installment_paid else 0, max(1, int(item_count)),
                    invoice_datetime, notes, mod_by, mod_at, new_ver, clean_extra, clean_extra_mode, int(existing["id"]),
                ),
            )
            return int(existing["id"])
        ins_cur = conn.execute(
            """
            INSERT INTO invoice_headers (
                invoice_kind, invoice_number, party_id, party_name, party_phone, operator_id,
                total_amount, paid_amount, settlement_status, settlement_subtype,
                check_due_date, check_status, first_installment_paid, item_count,
                invoice_datetime, notes, last_modified_by, last_modified_at, row_version,
                extra_cost_total, extra_cost_mode, timezone_snapshot
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (
                invoice_kind, invoice_number, party_id, party_name, party_phone, operator_id,
                int(total_amount), int(paid_amount), settlement_status, settlement_subtype,
                check_due_date, check_status, 1 if first_installment_paid else 0, max(1, int(item_count)),
                invoice_datetime, notes, mod_by, mod_at, int(forced_version or 1), clean_extra, clean_extra_mode,
                self._active_timezone_name(conn=conn),
            ),
        )
        return int(ins_cur.lastrowid)

    def _record_check_tx(
        self,
        conn,
        *,
        direction: str,
        ref_type: str,
        ref_id: int,
        invoice_number: str,
        customer_id: Optional[int] = None,
        supplier_id: Optional[int] = None,
        party_name: str = "",
        party_phone: str = "",
        check_number: str = "",
        amount: int = 0,
        due_date: str = "",
        status: str = "pending",
        cleared_date: str = "",
        notes: str = "",
        operator_name: str = "",
    ) -> int:
        clean_status = settlement_domain.normalize_check_status_code(status)
        mod_by = str(operator_name or "").strip()
        mod_at = datetime_format.now_utc_iso()
        due_tz = self._active_timezone_name(conn=conn)
        cur = conn.execute(
            """
            INSERT INTO checks (
                direction, ref_type, ref_id, invoice_number, customer_id, supplier_id,
                party_name, party_phone, check_number, amount, due_date, status, cleared_date,
                notes, last_modified_by, last_modified_at, due_timezone
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (
                direction, ref_type, int(ref_id or 0), str(invoice_number or "").strip(),
                customer_id, supplier_id, str(party_name or "").strip(), str(party_phone or "").strip(),
                str(check_number or "").strip(), max(0, int(amount)), str(due_date or "").strip(),
                clean_status, str(cleared_date or "").strip(), str(notes or "").strip(), mod_by, mod_at, due_tz,
            ),
        )
        return int(cur.lastrowid)

    # ------------------------------------------------------------------
    # Unified Settlement Bundle & Append-Only Event Ledger Persistence
    # ------------------------------------------------------------------
    def _append_payment_event_tx(
        self,
        conn,
        *,
        ref_type: str,
        ref_id: int,
        invoice_number: str,
        component_id: str = "",
        event_type: str = settlement_domain.EVENT_PAYMENT,
        method: str = settlement_domain.METHOD_CASH,
        amount: int = 0,
        affects_settled: int = 1,
        direction: str = settlement_domain.DIRECTION_RECEIVABLE,
        party_id: Optional[int] = None,
        occurred_at_utc: str = "",
        due_date: str = "",
        due_at_utc: str = "",
        operator_id: Optional[int] = None,
        operator_name: str = "",
        reference: str = "",
        note: str = "",
        linked_event_id: str = "",
        check_id: Optional[int] = None,
        installment_slot_id: str = "",
        event_uid: str = "",
    ) -> str:
        uid = str(event_uid or "").strip() or settlement_domain.new_component_id("evt")
        occ = str(occurred_at_utc or "").strip() or settlement_domain.utc_now_iso()
        aff = int(affects_settled)
        if aff not in (-1, 0, 1):
            aff = 1 if aff > 0 else (-1 if aff < 0 else 0)
        m_clean = str(method or settlement_domain.METHOD_CASH).strip().lower()
        if m_clean not in ("cash", "check", "installment"):
            m_clean = "cash"
        e_clean = str(event_type or settlement_domain.EVENT_PAYMENT).strip().lower()
        if e_clean not in ("payment", "scheduled", "allocation", "reversal", "bounce", "recovery", "cancel", "adjustment", "overpayment_credit"):
            e_clean = "payment"
        d_clean = settlement_domain.DIRECTION_PAYABLE if direction == settlement_domain.DIRECTION_PAYABLE else settlement_domain.DIRECTION_RECEIVABLE
        tz_snap = self._active_timezone_name(conn=conn)
        conn.execute(
            """
            INSERT OR IGNORE INTO payment_events (
                event_uid, ref_type, ref_id, invoice_number, component_id,
                event_type, method, amount, affects_settled, direction, party_id,
                occurred_at_utc, due_date, due_at_utc, operator_id, operator_name,
                reference, note, linked_event_id, check_id, installment_slot_id,
                timezone_snapshot, due_timezone
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (
                uid,
                str(ref_type or "sale"),
                int(ref_id or 0),
                str(invoice_number or "").strip(),
                str(component_id or "").strip(),
                e_clean,
                m_clean,
                max(0, int(amount or 0)),
                aff,
                d_clean,
                int(party_id) if party_id is not None else None,
                occ,
                str(due_date or "").strip(),
                str(due_at_utc or "").strip(),
                int(operator_id) if operator_id is not None else None,
                str(operator_name or "").strip(),
                str(reference or "").strip(),
                str(note or "").strip(),
                str(linked_event_id or "").strip(),
                int(check_id) if check_id is not None else None,
                str(installment_slot_id or "").strip(),
                tz_snap,
                tz_snap,
            ),
        )
        return uid

    def _fetch_payment_events_tx(self, conn, ref_type: str, invoice_number: str) -> List[Dict[str, Any]]:
        rows = conn.execute(
            """
            SELECT * FROM payment_events
            WHERE ref_type=? AND invoice_number=?
            ORDER BY id ASC
            """,
            (str(ref_type or "sale"), str(invoice_number or "").strip()),
        ).fetchall()
        out: List[Dict[str, Any]] = []
        for r in rows:
            d = dict(r)
            d["event_id"] = d.get("event_uid") or str(d.get("id"))
            out.append(d)
        return out

    def _sync_settlement_bundle_tx(
        self,
        conn,
        *,
        ref_type: str,
        invoice_number: str,
        direction: str,
        total_amount: int,
        components: Sequence[Dict[str, Any]],
        extra_events: Optional[Sequence[Dict[str, Any]]] = None,
        operator_name: str = "",
        eval_time: Any = None,
        settled_paid_override: Optional[int] = None,
        party_id: Optional[int] = None,
        primary_ref_id: int = 0,
    ) -> settlement_domain.SettlementEvaluation:
        inv_clean = str(invoice_number or "").strip()
        if not inv_clean:
            return settlement_domain.evaluate_settlement(
                total_amount, components, extra_events or [],
                settled_paid_override=settled_paid_override,
                eval_time=eval_time, direction=direction,
            )
        for ev in (extra_events or ()):
            self._append_payment_event_tx(
                conn,
                ref_type=ref_type,
                ref_id=int(ev.get("ref_id") or primary_ref_id or 0),
                invoice_number=inv_clean,
                component_id=str(ev.get("component_id") or ""),
                event_type=str(ev.get("event_type") or settlement_domain.EVENT_PAYMENT),
                method=str(ev.get("method") or settlement_domain.METHOD_CASH),
                amount=int(ev.get("amount") or 0),
                affects_settled=int(ev.get("affects_settled") if ev.get("affects_settled") is not None else 1),
                direction=direction,
                party_id=ev.get("party_id") if ev.get("party_id") is not None else party_id,
                occurred_at_utc=str(ev.get("occurred_at_utc") or ""),
                due_date=str(ev.get("due_date") or ""),
                due_at_utc=str(ev.get("due_at_utc") or ""),
                operator_id=ev.get("operator_id"),
                operator_name=str(ev.get("operator_name") or operator_name or ""),
                reference=str(ev.get("reference") or ""),
                note=str(ev.get("note") or ""),
                linked_event_id=str(ev.get("linked_event_id") or ""),
                check_id=ev.get("check_id"),
                installment_slot_id=str(ev.get("installment_slot_id") or ""),
                event_uid=str(ev.get("event_id") or ev.get("event_uid") or ""),
            )
        db_events = self._fetch_payment_events_tx(conn, ref_type, inv_clean)
        norm_comps = [settlement_domain.PaymentComponent.from_dict(c).to_dict() for c in (components or ())]
        ev_res = settlement_domain.evaluate_settlement(
            total_amount,
            norm_comps,
            db_events,
            settled_paid_override=settled_paid_override,
            eval_time=eval_time,
            direction=direction,
        )
        mod_by = str(operator_name or "").strip()
        mod_at = datetime_format.now_utc_iso()
        comp_json = json.dumps(norm_comps, ensure_ascii=False, separators=(",", ":"))
        conn.execute(
            """
            INSERT INTO settlement_bundles (
                ref_type, invoice_number, direction, total_amount,
                settled_paid, unpaid_balance, overpaid_credit,
                progress_state, timing_state, payment_method_label,
                components_json, last_modified_by, last_modified_at
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            ON CONFLICT(ref_type, invoice_number) DO UPDATE SET
                direction=excluded.direction,
                total_amount=excluded.total_amount,
                settled_paid=excluded.settled_paid,
                unpaid_balance=excluded.unpaid_balance,
                overpaid_credit=excluded.overpaid_credit,
                progress_state=excluded.progress_state,
                timing_state=excluded.timing_state,
                payment_method_label=excluded.payment_method_label,
                components_json=excluded.components_json,
                last_modified_by=excluded.last_modified_by,
                last_modified_at=excluded.last_modified_at
            """,
            (
                ref_type,
                inv_clean,
                direction,
                ev_res.total_amount,
                ev_res.settled_paid,
                ev_res.unpaid_balance,
                ev_res.overpaid_credit,
                ev_res.progress_state,
                ev_res.timing_state,
                ev_res.payment_method_label,
                comp_json,
                mod_by,
                mod_at,
            ),
        )
        return ev_res

    def _synthesize_legacy_components_for_invoice_tx(
        self,
        conn,
        ref_type: str,
        invoice_number: str,
    ) -> Tuple[List[Dict[str, Any]], int, str]:
        """Reconstruct component dicts for invoices saved without an explicit bundle."""
        inv_no = str(invoice_number or "").strip()
        direction = settlement_domain.DIRECTION_PAYABLE if ref_type == "batch" else settlement_domain.DIRECTION_RECEIVABLE
        hdr = conn.execute(
            "SELECT * FROM invoice_headers WHERE invoice_kind=? AND invoice_number=?",
            (ref_type, inv_no),
        ).fetchone()
        total_amt = int(hdr["total_amount"] or 0) if hdr else 0
        paid_amt = int(hdr["paid_amount"] or 0) if hdr else 0
        checks_rows = conn.execute(
            "SELECT * FROM checks WHERE ref_type=? AND invoice_number=? ORDER BY id ASC",
            (ref_type, inv_no),
        ).fetchall()
        comps: List[Dict[str, Any]] = []
        for chk in checks_rows:
            comps.append(
                settlement_domain.PaymentComponent(
                    method=settlement_domain.METHOD_CHECK,
                    amount=int(chk["amount"] or 0),
                    paid_amount=int(chk["amount"] or 0) if chk["status"] == "cleared" else 0,
                    due_date=settlement_domain.format_gregorian_date_str(chk["due_date"] or ""),
                    status=str(chk["status"] or "pending"),
                    is_immediate=False,
                    reference=str(chk["check_number"] or ""),
                    counterparty=str(chk["party_name"] or ""),
                    direction=direction,
                    cleared_date=settlement_domain.format_gregorian_date_str(chk["cleared_date"] or ""),
                    note=str(chk["notes"] or ""),
                    check_id=int(chk["id"]),
                ).to_dict()
            )
        if ref_type == "batch":
            plan = conn.execute(
                "SELECT * FROM supplier_installment_plans WHERE purchase_invoice_code=? ORDER BY id DESC LIMIT 1",
                (inv_no,),
            ).fetchone()
            if plan:
                slots_rows = conn.execute(
                    "SELECT * FROM supplier_installment_payments WHERE plan_id=? ORDER BY installment_no ASC",
                    (int(plan["id"]),),
                ).fetchall()
                comps.append(
                    settlement_domain.PaymentComponent(
                        method=settlement_domain.METHOD_INSTALLMENT,
                        amount=int(plan["total_bill"] or total_amt),
                        paid_amount=int(plan["down_payment"] or 0) + sum(int(sr["paid_amount"] or 0) for sr in slots_rows),
                        due_date=settlement_domain.format_gregorian_date_str(plan["start_due_date"] or ""),
                        is_immediate=False,
                        direction=direction,
                        installment_count=int(plan["installment_count"] or 1),
                        interval_days=int(plan["interval_days"] or 30),
                        down_payment=int(plan["down_payment"] or 0),
                        first_paid=bool(int(plan["first_installment_paid"] or 0)),
                        slots=[
                            {
                                "slot_id": f"sup_{sr['id']}",
                                "installment_number": int(sr["installment_no"]),
                                "due_date": settlement_domain.format_gregorian_date_str(sr["due_date"] or ""),
                                "due_amount": int(sr["due_amount"] or 0),
                                "paid_amount": int(sr["paid_amount"] or 0),
                                "remaining_amount": max(0, int(sr["due_amount"] or 0) - int(sr["paid_amount"] or 0)),
                                "paid_at_utc": str(sr["paid_date"] or ""),
                                "note": str(sr["notes"] or ""),
                            }
                            for sr in slots_rows
                        ],
                        plan_id=int(plan["id"]),
                    ).to_dict()
                )
        else:
            id_col = "service_record_id" if ref_type == "service" else "sale_id"
            tbl = "service_records" if ref_type == "service" else "sales"
            plan = conn.execute(
                f"SELECT ip.* FROM installment_plans ip JOIN {tbl} t ON t.id = ip.{id_col} WHERE t.invoice_number=? ORDER BY ip.id DESC LIMIT 1",
                (inv_no,),
            ).fetchone()
            if plan:
                slots_rows = conn.execute(
                    "SELECT * FROM installment_payments WHERE plan_id=? ORDER BY installment_no ASC",
                    (int(plan["id"]),),
                ).fetchall()
                comps.append(
                    settlement_domain.PaymentComponent(
                        method=settlement_domain.METHOD_INSTALLMENT,
                        amount=int(plan["total_bill"] or total_amt),
                        paid_amount=int(plan["down_payment"] or 0) + sum(int(sr["paid_amount"] or 0) for sr in slots_rows),
                        due_date=settlement_domain.format_gregorian_date_str(plan["start_due_date"] or ""),
                        is_immediate=False,
                        direction=direction,
                        installment_count=int(plan["installment_count"] or 1),
                        interval_days=int(plan["interval_days"] or 30),
                        down_payment=int(plan["down_payment"] or 0),
                        first_paid=bool(int(plan["first_installment_paid"] or 0)),
                        slots=[
                            {
                                "slot_id": f"cust_{sr['id']}",
                                "installment_number": int(sr["installment_no"]),
                                "due_date": settlement_domain.format_gregorian_date_str(sr["due_date"] or ""),
                                "due_amount": int(sr["due_amount"] or 0),
                                "paid_amount": int(sr["paid_amount"] or 0),
                                "remaining_amount": max(0, int(sr["due_amount"] or 0) - int(sr["paid_amount"] or 0)),
                                "paid_at_utc": str(sr["paid_date"] or ""),
                                "note": str(sr["notes"] or ""),
                            }
                            for sr in slots_rows
                        ],
                        plan_id=int(plan["id"]),
                    ).to_dict()
                )
        if not comps and paid_amt > 0:
            comps.append(
                settlement_domain.PaymentComponent(
                    method=settlement_domain.METHOD_CASH,
                    amount=paid_amt,
                    paid_amount=paid_amt,
                    status="settled",
                    is_immediate=True,
                    direction=direction,
                ).to_dict()
            )
        return comps, total_amt, direction

    def _get_settlement_bundle_tx(
        self,
        conn,
        ref_type: str,
        invoice_number: str,
        *,
        eval_time: Any = None,
    ) -> Dict[str, Any]:
        inv_clean = str(invoice_number or "").strip()
        row = conn.execute(
            "SELECT * FROM settlement_bundles WHERE ref_type=? AND invoice_number=?",
            (ref_type, inv_clean),
        ).fetchone()
        events = self._fetch_payment_events_tx(conn, ref_type, inv_clean)
        if row:
            try:
                comps = json.loads(row["components_json"] or "[]")
            except Exception:
                comps = []
            tot_amt = int(row["total_amount"] or 0)
            direction = str(row["direction"] or settlement_domain.DIRECTION_RECEIVABLE)
        else:
            comps, tot_amt, direction = self._synthesize_legacy_components_for_invoice_tx(conn, ref_type, inv_clean)
        ev = settlement_domain.evaluate_settlement(
            tot_amt,
            comps,
            events if events else None,
            eval_time=eval_time,
            direction=direction,
        )
        return {
            "ref_type": ref_type,
            "invoice_number": inv_clean,
            "direction": direction,
            "total_amount": tot_amt,
            "components": comps,
            "events": events,
            "evaluation": ev.to_dict(),
        }

    def get_settlement_bundle(
        self,
        ref_type: str,
        invoice_number: str,
        *,
        eval_time: Any = None,
    ) -> Dict[str, Any]:
        with self.get_connection() as conn:
            return self._get_settlement_bundle_tx(conn, ref_type, invoice_number, eval_time=eval_time)

    def _sync_invoice_settlement_cache_tx(
        self,
        conn,
        ref_type: str,
        invoice_number: str,
        *,
        settled_paid: int,
        total_amount: int,
        progress_state: str,
        payment_type: str = "",
        subtype: str = "",
        check_due_date: Optional[str] = None,
        check_status: Optional[str] = None,
        operator_name: str = "",
    ) -> None:
        """Synchronize derived settled_paid & progress_state back to invoice_headers and child rows."""
        inv_clean = str(invoice_number or "").strip()
        if not inv_clean:
            return
        mod_by = str(operator_name or "").strip()
        mod_at = datetime_format.now_utc_iso()
        eff_paid = max(0, min(int(total_amount or 0), int(settled_paid or 0)))

        if ref_type == "batch":
            rows = conn.execute(
                """
                SELECT id, initial_qty, unit_purchase_price, extra_cost_total, check_due_date, check_status, payment_type
                FROM batches
                WHERE purchase_invoice_code=? OR invoice_number=? OR batch_code=?
                ORDER BY id ASC
                """,
                (inv_clean, inv_clean, inv_clean),
            ).fetchall()
            rem = eff_paid
            for br in rows:
                lbill = int(br["unit_purchase_price"] or 0) * int(br["initial_qty"] or 0) + int(br["extra_cost_total"] or 0)
                l_paid = min(lbill, rem)
                rem = max(0, rem - l_paid)
                l_st = settlement_domain.normalize_settlement_status_label("", paid_amount=l_paid, total_amount=lbill)
                if l_paid >= lbill and progress_state != settlement_domain.PROGRESS_SETTLED:
                    l_st = settlement_domain.PROGRESS_SETTLED if lbill > 0 else progress_state
                conn.execute(
                    """
                    UPDATE batches
                    SET paid_amount=?, settlement_status=?,
                        settlement_subtype=CASE WHEN ? <> '' THEN ? ELSE settlement_subtype END,
                        check_due_date=COALESCE(?, check_due_date),
                        check_status=COALESCE(?, check_status)
                    WHERE id=?
                    """,
                    (
                        l_paid,
                        progress_state if len(rows) == 1 else l_st,
                        subtype,
                        subtype,
                        check_due_date,
                        check_status,
                        int(br["id"]),
                    ),
                )
        elif ref_type == "sale":
            rows = conn.execute(
                "SELECT id, total_amount FROM sales WHERE invoice_number=? ORDER BY id ASC",
                (inv_clean,),
            ).fetchall()
            rem = eff_paid
            for sr in rows:
                ltot = int(sr["total_amount"] or 0)
                l_paid = min(ltot, rem)
                rem = max(0, rem - l_paid)
                l_st = settlement_domain.normalize_settlement_status_label("", paid_amount=l_paid, total_amount=ltot)
                conn.execute(
                    """
                    UPDATE sales
                    SET paid_amount=?, settlement_status=?,
                        settlement_subtype=CASE WHEN ? <> '' THEN ? ELSE settlement_subtype END,
                        check_due_date=COALESCE(?, check_due_date),
                        check_status=COALESCE(?, check_status)
                    WHERE id=?
                    """,
                    (
                        l_paid,
                        progress_state if len(rows) == 1 else l_st,
                        subtype,
                        subtype,
                        check_due_date,
                        check_status,
                        int(sr["id"]),
                    ),
                )
        elif ref_type == "service":
            rows = conn.execute(
                "SELECT id, service_fee, COALESCE(extra_cost_share, side_cost, 0) AS extra_s FROM service_records WHERE invoice_number=? ORDER BY id ASC",
                (inv_clean,),
            ).fetchall()
            rem = eff_paid
            for srv in rows:
                sfee = int(srv["service_fee"] or 0)
                srv_extra = int(srv["extra_s"] or 0)
                srv_bill = sfee + srv_extra
                l_paid = min(srv_bill, rem)
                rem = max(0, rem - l_paid)
                l_st = settlement_domain.normalize_settlement_status_label("", paid_amount=l_paid, total_amount=srv_bill)
                net_p = l_paid - srv_extra
                conn.execute(
                    """
                    UPDATE service_records
                    SET paid_amount=?, net_profit=?, settlement_status=?,
                        settlement_subtype=CASE WHEN ? <> '' THEN ? ELSE settlement_subtype END,
                        check_due_date=COALESCE(?, check_due_date),
                        check_status=COALESCE(?, check_status)
                    WHERE id=?
                    """,
                    (
                        l_paid,
                        net_p,
                        progress_state if len(rows) == 1 else l_st,
                        subtype,
                        subtype,
                        check_due_date,
                        check_status,
                        int(srv["id"]),
                    ),
                )

        conn.execute(
            """
            UPDATE invoice_headers
            SET paid_amount=?, settlement_status=?,
                settlement_subtype=CASE WHEN ? <> '' THEN ? ELSE settlement_subtype END,
                check_due_date=COALESCE(?, check_due_date),
                check_status=COALESCE(?, check_status),
                last_modified_by=?, last_modified_at=?
            WHERE invoice_kind=? AND invoice_number=?
            """,
            (
                eff_paid,
                progress_state,
                subtype,
                subtype,
                check_due_date,
                check_status,
                mod_by,
                mod_at,
                ref_type,
                inv_clean,
            ),
        )

    def _apply_invoice_obligation_adjustment_tx(
        self,
        conn,
        *,
        ref_type: str,
        invoice_number: str,
        delta_amount: int,
        operator_name: str = "",
    ) -> int:
        """Apply an explicit settlement discount (<0) or surcharge (>0) to invoice obligation."""
        inv_clean = str(invoice_number or "").strip()
        delta = int(delta_amount or 0)
        if not inv_clean or delta == 0:
            bundle = self._get_settlement_bundle_tx(conn, ref_type, inv_clean)
            return int(bundle.get("total_amount") or 0)
        mod_by = str(operator_name or "").strip()
        mod_at = datetime_format.now_utc_iso()
        hdr = conn.execute(
            "SELECT id, total_amount FROM invoice_headers WHERE invoice_kind=? AND invoice_number=?",
            (ref_type, inv_clean),
        ).fetchone()
        if hdr:
            new_tot = max(0, int(hdr["total_amount"] or 0) + delta)
            conn.execute(
                "UPDATE invoice_headers SET total_amount=?, last_modified_by=?, last_modified_at=? WHERE id=?",
                (new_tot, mod_by, mod_at, int(hdr["id"])),
            )
        else:
            bundle = self._get_settlement_bundle_tx(conn, ref_type, inv_clean)
            new_tot = max(0, int(bundle.get("total_amount") or 0) + delta)
        if ref_type == "sale":
            sr = conn.execute(
                "SELECT id, qty, total_amount, total_discount, unit_cost_price FROM sales WHERE invoice_number=? ORDER BY id DESC LIMIT 1",
                (inv_clean,),
            ).fetchone()
            if sr:
                line_new = max(0, int(sr["total_amount"] or 0) + delta)
                disc_new = max(0, int(sr["total_discount"] or 0) + (-delta if delta < 0 else 0))
                prof_new = line_new - (int(sr["unit_cost_price"] or 0) * max(1, int(sr["qty"] or 1)))
                conn.execute(
                    "UPDATE sales SET total_amount=?, total_discount=?, total_profit=? WHERE id=?",
                    (line_new, disc_new, prof_new, int(sr["id"])),
                )
        elif ref_type == "service":
            srv = conn.execute(
                "SELECT id, service_fee, COALESCE(extra_cost_share, side_cost, 0) AS extra_s FROM service_records WHERE invoice_number=? ORDER BY id DESC LIMIT 1",
                (inv_clean,),
            ).fetchone()
            if srv:
                sf_new = max(0, int(srv["service_fee"] or 0) + delta)
                conn.execute(
                    "UPDATE service_records SET service_fee=? WHERE id=?",
                    (sf_new, int(srv["id"])),
                )
        return new_tot

    def _apply_components_and_bundle_tx(
        self,
        conn,
        *,
        ref_type: str,
        primary_ref_id: int,
        invoice_number: str,
        party_id: Optional[int],
        party_name: str,
        party_phone: str,
        total_amount: int,
        doc_date: str,
        direction: str,
        settlement_components: Optional[Sequence[Dict[str, Any]]],
        legacy_payment_type: str,
        legacy_settled_paid: int,
        legacy_progress_state: str,
        legacy_check_due_date: str,
        legacy_check_status: str,
        legacy_installment_plan: Optional[Dict[str, Any]],
        legacy_first_inst_paid_amt: int,
        operator_name: str = "",
        operator_id: Optional[int] = None,
        allow_excess_credit: bool = False,
        eval_time: Any = None,
        notes: str = "",
        settlement_adjustment: int = 0,
    ) -> Tuple[settlement_domain.SettlementEvaluation, List[Dict[str, Any]], str, str, str, str, bool]:
        """Materialize multi-component cash, scheduled cash, multiple cheques & installments atomically."""
        is_purchase = ref_type == "batch"
        inv_date_only = self._canon_greg(doc_date, conn=conn, default_today=True)
        adj_delta = int(settlement_adjustment or 0)
        adj_evts: List[Dict[str, Any]] = []
        if adj_delta != 0:
            total_amount = self._apply_invoice_obligation_adjustment_tx(
                conn,
                ref_type=ref_type,
                invoice_number=invoice_number,
                delta_amount=adj_delta,
                operator_name=operator_name,
            )
            adj_evts.append(
                settlement_domain.PaymentEvent(
                    event_type=settlement_domain.EVENT_ADJUSTMENT,
                    method=settlement_domain.METHOD_CASH,
                    amount=abs(adj_delta),
                    affects_settled=0,
                    direction=direction,
                    operator_id=operator_id,
                    operator_name=operator_name,
                    note=f"{'تخفیف' if adj_delta < 0 else 'تشدید'} تسویه سند {invoice_number}: {abs(adj_delta):,} ت",
                ).to_dict()
            )

        if settlement_components is not None:
            norm_comps, evts = settlement_domain.normalize_component_payload(
                total_amount,
                settlement_components,
                direction=direction,
                counterparty=party_name,
                allow_excess_credit=allow_excess_credit,
                allow_under_allocation=True,
                operator_id=operator_id,
                operator_name=operator_name,
            )
            created_inst_plan = False
            for idx_c, comp in enumerate(norm_comps):
                c_method = comp["method"]
                if c_method == settlement_domain.METHOD_CHECK:
                    c_due = self._canon_greg(
                        str(comp.get("due_date") or legacy_check_due_date or inv_date_only),
                        conn=conn,
                        default_today=True,
                    )
                    comp["due_date"] = c_due
                    c_st = settlement_domain.normalize_check_status_code(comp.get("status"))
                    chk_id = self._record_check_tx(
                        conn,
                        direction=direction,
                        ref_type=ref_type,
                        ref_id=primary_ref_id,
                        invoice_number=invoice_number,
                        customer_id=party_id if not is_purchase else None,
                        supplier_id=party_id if is_purchase else None,
                        party_name=party_name,
                        party_phone=party_phone,
                        check_number=str(comp.get("reference") or ""),
                        amount=int(comp["amount"]),
                        due_date=c_due,
                        status=c_st,
                        cleared_date=inv_date_only if c_st == "cleared" else "",
                        notes=str(comp.get("note") or notes or ""),
                        operator_name=operator_name,
                    )
                    comp["check_id"] = chk_id
                    for ev in evts:
                        if ev.get("component_id") == comp.get("component_id"):
                            ev["check_id"] = chk_id
                elif c_method == settlement_domain.METHOD_INSTALLMENT and not created_inst_plan:
                    financed_c = int(comp["amount"]) - int(comp.get("down_payment") or 0)
                    if financed_c > 0 and party_id is not None:
                        created_inst_plan = True
                        if is_purchase:
                            plan_res = self._create_supplier_installment_plan_tx(
                                conn=conn,
                                purchase_invoice_code=invoice_number,
                                batch_id=primary_ref_id,
                                supplier_id=int(party_id),
                                total_bill=int(comp["amount"]),
                                down_payment=int(comp.get("down_payment") or 0),
                                count=int(comp.get("installment_count") or 1),
                                start_due_date=str(comp.get("due_date") or inv_date_only),
                                interval_days=int(comp.get("interval_days") or 30),
                                notes=str(comp.get("note") or notes or ""),
                                operator_name=operator_name,
                                cal_type=self._active_datetime_prefs(conn=conn)[0],
                                first_installment_paid=bool(comp.get("first_paid")),
                                purchase_date=inv_date_only,
                            )
                        else:
                            plan_res = self._create_installment_plan_tx(
                                conn=conn,
                                sale_id=primary_ref_id if ref_type == "sale" else None,
                                service_record_id=primary_ref_id if ref_type == "service" else None,
                                ref_type=ref_type,
                                customer_id=int(party_id),
                                total_bill=int(comp["amount"]),
                                down_payment=int(comp.get("down_payment") or 0),
                                count=int(comp.get("installment_count") or 1),
                                start_due_date=str(comp.get("due_date") or inv_date_only),
                                interval_days=int(comp.get("interval_days") or 30),
                                notes=str(comp.get("note") or notes or ""),
                                operator_name=operator_name,
                                cal_type=self._active_datetime_prefs(conn=conn)[0],
                                first_installment_paid=bool(comp.get("first_paid")),
                                sale_date=inv_date_only,
                            )
                        comp["plan_id"] = int(plan_res.get("plan_id") or 0)
            cash_in = sum(
                int(c.get("paid_amount") or c["amount"])
                for c in norm_comps
                if c["method"] == settlement_domain.METHOD_CASH and c.get("status") == "settled"
            )
            inst_in = sum(
                int(c.get("paid_amount") or 0)
                for c in norm_comps
                if c["method"] == settlement_domain.METHOD_INSTALLMENT
            )
            chk_in = sum(
                int(c.get("paid_amount") or c["amount"])
                for c in norm_comps
                if c["method"] == settlement_domain.METHOD_CHECK and c.get("status") == "cleared"
            )
            for pay_val, pay_lbl in (
                (cash_in, "دریافت/پرداخت نقدی هنگام ثبت سند"),
                (inst_in, "پیش‌پرداخت / قسط اول هنگام ثبت سند"),
                (chk_in, "وصول فوری چک هنگام ثبت سند"),
            ):
                if pay_val > 0:
                    conn.execute(
                        "INSERT INTO payments (ref_type, ref_id, amount, payment_date, notes) VALUES (?, ?, ?, ?, ?)",
                        (ref_type, primary_ref_id, pay_val, inv_date_only, pay_lbl),
                    )
            ev_res = self._sync_settlement_bundle_tx(
                conn,
                ref_type=ref_type,
                invoice_number=invoice_number,
                direction=direction,
                total_amount=total_amount,
                components=norm_comps,
                extra_events=evts + adj_evts,
                operator_name=operator_name,
                eval_time=eval_time,
                party_id=party_id,
                primary_ref_id=primary_ref_id,
            )
            methods = {c["method"] for c in norm_comps if not (c["method"] == "cash" and c.get("status") in ("cancelled", "failed"))}
            if len(methods) > 1 or sum(1 for c in norm_comps if c["method"] == "cash" and not c.get("is_immediate")) > 1:
                p_type = "mixed"
            elif len(methods) == 1:
                p_type = next(iter(methods))
            else:
                p_type = "cash"
            check_comps = [c for c in norm_comps if c["method"] == settlement_domain.METHOD_CHECK]
            inst_comps = [c for c in norm_comps if c["method"] == settlement_domain.METHOD_INSTALLMENT]
            p_chk_due = str(check_comps[0].get("due_date") or "") if check_comps else ""
            p_chk_st = str(check_comps[0].get("status") or "") if check_comps else ""
            p_first_paid = any(bool(c.get("first_paid")) for c in inst_comps)
            p_subtype = resolve_detailed_settlement_subtype(p_type, ev_res.progress_state, is_purchase=is_purchase)
            return ev_res, norm_comps, ("cash" if p_type == "mixed" else p_type), p_subtype, p_chk_due, p_chk_st, p_first_paid

        # Legacy compatibility path when caller omits settlement_components
        synth_comps: List[Dict[str, Any]] = []
        synth_evts: List[Dict[str, Any]] = []
        if legacy_payment_type == "check":
            c_st = settlement_domain.normalize_check_status_code(legacy_check_status)
            cid = self._record_check_tx(
                conn,
                direction=direction,
                ref_type=ref_type,
                ref_id=primary_ref_id,
                invoice_number=invoice_number,
                customer_id=party_id if not is_purchase else None,
                supplier_id=party_id if is_purchase else None,
                party_name=party_name,
                party_phone=party_phone,
                amount=total_amount,
                due_date=legacy_check_due_date,
                status=c_st,
                cleared_date=inv_date_only if c_st == "cleared" else "",
                notes=notes,
                operator_name=operator_name,
            )
            comp = settlement_domain.PaymentComponent(
                method=settlement_domain.METHOD_CHECK,
                amount=total_amount,
                paid_amount=total_amount if c_st == "cleared" else 0,
                due_date=settlement_domain.format_gregorian_date_str(legacy_check_due_date or inv_date_only),
                status=c_st,
                is_immediate=False,
                counterparty=party_name,
                direction=direction,
                cleared_date=settlement_domain.format_gregorian_date_str(inv_date_only) if c_st == "cleared" else "",
                note=notes,
                check_id=cid,
            ).to_dict()
            synth_comps.append(comp)
            synth_evts.append(
                settlement_domain.PaymentEvent(
                    component_id=comp["component_id"],
                    event_type=settlement_domain.EVENT_PAYMENT if c_st == "cleared" else (settlement_domain.EVENT_BOUNCE if c_st == "bounced" else settlement_domain.EVENT_ALLOCATION),
                    method=settlement_domain.METHOD_CHECK,
                    amount=total_amount,
                    affects_settled=1 if c_st == "cleared" else 0,
                    direction=direction,
                    due_date=comp["due_date"],
                    operator_id=operator_id,
                    operator_name=operator_name,
                    note=notes,
                    check_id=cid,
                ).to_dict()
            )
        elif legacy_installment_plan:
            down_p = max(0, int(legacy_settled_paid or 0) - int(legacy_first_inst_paid_amt or 0))
            inst_start_canon = self._canon_greg(
                str(legacy_installment_plan.get("start_due_date") or inv_date_only),
                conn=conn,
                default_today=True,
            )
            sched = settlement_domain.build_installment_schedule_exact(
                total_amount,
                int(legacy_installment_plan.get("count") or 4),
                inst_start_canon,
                int(legacy_installment_plan.get("interval_days") or 30),
                down_payment=down_p,
                first_paid=bool(legacy_installment_plan.get("first_installment_paid")),
            )
            comp = settlement_domain.PaymentComponent(
                method=settlement_domain.METHOD_INSTALLMENT,
                amount=total_amount,
                paid_amount=int(legacy_settled_paid or 0),
                due_date=sched["first_due_date"],
                is_immediate=False,
                direction=direction,
                installment_count=sched["count"],
                interval_days=sched["interval_days"],
                down_payment=down_p,
                first_paid=bool(legacy_installment_plan.get("first_installment_paid")),
                slots=sched["slots"],
                note=str(legacy_installment_plan.get("notes") or notes or ""),
            ).to_dict()
            synth_comps.append(comp)
            if down_p > 0:
                synth_evts.append(
                    settlement_domain.PaymentEvent(
                        component_id=comp["component_id"],
                        event_type=settlement_domain.EVENT_PAYMENT,
                        method=settlement_domain.METHOD_CASH,
                        amount=down_p,
                        affects_settled=1,
                        direction=direction,
                        operator_id=operator_id,
                        operator_name=operator_name,
                        reference="down_payment",
                    ).to_dict()
                )
            if legacy_first_inst_paid_amt > 0:
                synth_evts.append(
                    settlement_domain.PaymentEvent(
                        component_id=comp["component_id"],
                        event_type=settlement_domain.EVENT_PAYMENT,
                        method=settlement_domain.METHOD_INSTALLMENT,
                        amount=int(legacy_first_inst_paid_amt),
                        affects_settled=1,
                        direction=direction,
                        due_date=sched["first_due_date"],
                        operator_id=operator_id,
                        operator_name=operator_name,
                        installment_slot_id=str(sched["slots"][0]["slot_id"]) if sched["slots"] else "",
                    ).to_dict()
                )
        elif int(legacy_settled_paid or 0) > 0:
            amt_c = int(legacy_settled_paid)
            comp = settlement_domain.PaymentComponent(
                method=settlement_domain.METHOD_CASH,
                amount=amt_c,
                paid_amount=amt_c,
                status="settled",
                is_immediate=True,
                direction=direction,
            ).to_dict()
            synth_comps.append(comp)
            synth_evts.append(
                settlement_domain.PaymentEvent(
                    component_id=comp["component_id"],
                    event_type=settlement_domain.EVENT_PAYMENT,
                    method=settlement_domain.METHOD_CASH,
                    amount=amt_c,
                    affects_settled=1,
                    direction=direction,
                    operator_id=operator_id,
                    operator_name=operator_name,
                    note=notes,
                ).to_dict()
            )
        ev_res = self._sync_settlement_bundle_tx(
            conn,
            ref_type=ref_type,
            invoice_number=invoice_number,
            direction=direction,
            total_amount=total_amount,
            components=synth_comps,
            extra_events=synth_evts + adj_evts,
            operator_name=operator_name,
            eval_time=eval_time,
            party_id=party_id,
            primary_ref_id=primary_ref_id,
        )
        p_subtype = resolve_detailed_settlement_subtype(
            legacy_payment_type, ev_res.progress_state, is_purchase=is_purchase
        )
        return (
            ev_res,
            synth_comps,
            legacy_payment_type,
            p_subtype,
            legacy_check_due_date,
            legacy_check_status,
            bool(legacy_installment_plan.get("first_installment_paid")) if legacy_installment_plan else False,
        )

    @staticmethod
    def build_product_title(category, sub_category, brand, model):
        """تولید خودکار عنوان کالا از ترکیب زیرمجموعه/دسته‌بندی + برند + مدل (بند ۱)"""
        base = (
            sub_category.strip()
            if sub_category and sub_category.strip() not in ("", "عمومی", "سایر موارد")
            else category.strip()
        )
        parts = [p.strip() for p in (base, brand, model) if p and p.strip()]
        return " ".join(parts) if parts else "کالای عمومی"

    # --- مدیریت کالاها ---
    def add_product(
        self,
        code,
        name,
        category,
        sub_category,
        brand,
        model,
        specs_dict,
        description,
        reorder_point=1,
        default_profit_pct=20.0,
        serial_number="",
    ):
        self._require_perm_if_acting("products.create", "ثبت کالا")
        auto_name = (
            name.strip()
            if name and name.strip()
            else self.build_product_title(category, sub_category, brand, model)
        )
        norm_specs = {}
        if isinstance(specs_dict, dict):
            for sk, sv in specs_dict.items():
                if sk in ("Specs", "specs") or str(sk).strip() == "مشخصات":
                    norm_specs["Specs"] = sv
                else:
                    norm_specs[sk] = sv
        elif specs_dict:
            norm_specs = specs_dict
        specs_dict = norm_specs

        def _tx(conn):
            nonlocal code
            if not code:
                code = self.generate_next_code("products", "code", "SKU-", 1001, conn=conn)
            conn.execute(
                """
                INSERT INTO products (code, name, category, sub_category, brand, model, specs_json, description, reorder_point, default_profit_pct, serial_number)
                VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            """,
                (
                    code,
                    auto_name,
                    category,
                    sub_category,
                    brand,
                    model,
                    json.dumps(specs_dict, ensure_ascii=False),
                    description,
                    int(reorder_point),
                    float(default_profit_pct),
                    str(serial_number or "").strip(),
                ),
            )
            self.log_audit(conn, "ثبت کالا", f"کد کالا: {code} - {auto_name}")
            return code

        return self.run_write_transaction(_tx)

    def update_product(
        self,
        prod_id,
        code,
        name,
        category,
        sub_category,
        brand,
        model,
        specs_dict,
        description,
        reorder_point,
        default_profit_pct,
        serial_number="",
        expected_row_version=None,
    ):
        self._require_perm_if_acting("products.edit", "ویرایش کالا")
        auto_name = (
            name.strip()
            if name and name.strip()
            else self.build_product_title(category, sub_category, brand, model)
        )
        norm_specs = {}
        if isinstance(specs_dict, dict):
            for sk, sv in specs_dict.items():
                if sk in ("Specs", "specs") or str(sk).strip() == "مشخصات":
                    norm_specs["Specs"] = sv
                else:
                    norm_specs[sk] = sv
        elif specs_dict:
            norm_specs = specs_dict
        specs_dict = norm_specs

        def _tx(conn):
            self._check_row_version(conn, "products", prod_id, expected_row_version, "کالا")
            conn.execute(
                """
                UPDATE products SET code=?, name=?, category=?, sub_category=?, brand=?, model=?,
                specs_json=?, description=?, reorder_point=?, default_profit_pct=?, serial_number=?
                WHERE id=?
            """,
                (
                    code,
                    auto_name,
                    category,
                    sub_category,
                    brand,
                    model,
                    json.dumps(specs_dict, ensure_ascii=False),
                    description,
                    int(reorder_point),
                    float(default_profit_pct),
                    str(serial_number or "").strip(),
                    prod_id,
                ),
            )
            self.log_audit(conn, "ویرایش کالا", f"کد کالا: {code} - {auto_name}")

        self.run_write_transaction(_tx)

    def lookup_by_serial_or_barcode(self, query_string):
        """Lookup product and batch information matching a serial number, barcode, or cargo code.
        
        Optimized for barcode scanner (Keyboard Wedge) and manual search:
        Checks batches (batch_code, serial_numbers) and products (serial_number, code).
        Returns a dict with 'product', 'batches', and 'matched_batch'.
        """
        query = str(query_string or "").strip()
        if not query:
            return {"product": None, "batches": [], "matched_batch": None}

        with self.get_connection() as conn:
            # 1. Search batches by batch_code or exact/contained serial_numbers
            batch_row = conn.execute(
                """
                SELECT b.*, p.id AS p_id, p.code AS p_code, p.name AS p_name,
                       p.category AS p_category, p.sub_category AS p_sub_category,
                       p.brand AS p_brand, p.model AS p_model, p.specs_json AS p_specs_json,
                       p.description AS p_description, p.serial_number AS p_serial_number
                FROM batches b
                JOIN products p ON b.product_id = p.id
                WHERE b.batch_code = ? OR b.serial_numbers = ? OR b.serial_numbers LIKE ?
                ORDER BY b.remaining_qty > 0 DESC, b.updated_at DESC
                LIMIT 1
                """,
                (query, query, f"%{query}%"),
            ).fetchone()

            matched_batch = None
            product = None
            if batch_row:
                matched_batch = dict(batch_row)
                product = {
                    "id": batch_row["p_id"],
                    "code": batch_row["p_code"],
                    "name": batch_row["p_name"],
                    "category": batch_row["p_category"],
                    "sub_category": batch_row["p_sub_category"],
                    "brand": batch_row["p_brand"],
                    "model": batch_row["p_model"],
                    "specs_json": batch_row["p_specs_json"],
                    "description": batch_row["p_description"],
                    "serial_number": batch_row["p_serial_number"],
                }

            # 2. If no batch match, search products directly by serial_number or code
            if not product:
                prod_row = conn.execute(
                    "SELECT * FROM products WHERE serial_number = ? OR code = ?",
                    (query, query),
                ).fetchone()
                if prod_row:
                    product = dict(prod_row)

            # 3. If product is found, fetch available active batches with remaining stock
            available_batches = []
            if product:
                rows = conn.execute(
                    """
                    SELECT b.*, p.code AS p_code, p.name AS p_name, p.category, p.sub_category,
                           p.brand, p.model, p.specs_json AS product_specs_json,
                           p.description AS product_description
                    FROM batches b
                    JOIN products p ON b.product_id = p.id
                    WHERE b.product_id = ? AND b.remaining_qty > 0
                    ORDER BY b.updated_at DESC, b.id DESC
                    """,
                    (product["id"],),
                ).fetchall()
                available_batches = [dict(r) for r in rows]

            return {
                "product": product,
                "batches": available_batches,
                "matched_batch": matched_batch,
            }

    def _delete_linked_upgrades(self, conn, batch_ids=None, technician_id=None):
        batch_ids = list(batch_ids or [])
        clauses = []
        params = []
        if batch_ids:
            marks = ",".join("?" for _ in batch_ids)
            clauses.extend([f"target_batch_id IN ({marks})", f"part_batch_id IN ({marks})"])
            params.extend(batch_ids + batch_ids)
        if technician_id is not None:
            clauses.append("technician_id=?")
            params.append(technician_id)
        if not clauses:
            return
        rows = conn.execute(
            """SELECT id, target_batch_id, part_batch_id, technician_id, target_qty,
            part_qty_used, stock_deducted_qty, part_unit_cost, labor_cost_unit,
            added_cost_unit, upgrade_date, serial_number, manual_part_description,
            old_specs, new_specs, notes, created_at, updated_at FROM upgrades WHERE """ + " OR ".join(clauses) + " ORDER BY updated_at DESC, id DESC",
            params,
        ).fetchall()
        removed_ids = set(batch_ids)
        for upgrade in rows:
            stock_deducted = int(upgrade["stock_deducted_qty"] or 0)
            if (
                upgrade["part_batch_id"] not in removed_ids
                and stock_deducted > 0
            ):
                conn.execute(
                    """UPDATE batches SET sold_qty=MAX(0,sold_qty-?),
                       remaining_qty=remaining_qty+? WHERE id=?""",
                    (stock_deducted, stock_deducted, upgrade["part_batch_id"]),
                )
            if upgrade["target_batch_id"] not in removed_ids:
                target = conn.execute(
                    """SELECT id, batch_code, product_id, supplier_id, buyer_employee_id, invoice_number,
            purchase_date, initial_qty, sold_qty, returned_qty, remaining_qty,
            unit_purchase_price, extra_cost_total, upgrade_cost_unit, unit_cost_price,
            suggested_sell_price, profit_pct, paid_amount, settlement_status,
            serial_numbers, colors_json, initial_specs, final_specs,
            supplier_name_snapshot, notes, created_at, updated_at FROM batches WHERE id=?""", (upgrade["target_batch_id"],)
                ).fetchone()
                if target:
                    added = int(upgrade["added_cost_unit"] or 0)
                    deducted = pricing_domain.round_percentage_amount(
                        added, 100.0 + float(target["profit_pct"] or 0)
                    )
                    conn.execute(
                        """UPDATE batches SET upgrade_cost_unit=MAX(0,upgrade_cost_unit-?),
                           unit_cost_price=MAX(0,unit_cost_price-?),
                           suggested_sell_price=MAX(0,suggested_sell_price-?), final_specs=?
                           WHERE id=?""",
                        (added, added, deducted, upgrade["old_specs"], upgrade["target_batch_id"]),
                    )
            conn.execute("DELETE FROM upgrades WHERE id=?", (upgrade["id"],))

    def _delete_linked_sales(self, conn, batch_ids=None, seller_id=None, product_id=None):
        batch_ids = list(batch_ids or [])
        clauses = []
        params = []
        if batch_ids:
            clauses.append("batch_id IN (" + ",".join("?" for _ in batch_ids) + ")")
            params.extend(batch_ids)
        if seller_id is not None:
            clauses.append("seller_employee_id=?")
            params.append(seller_id)
        if product_id is not None:
            clauses.append("product_id=?")
            params.append(product_id)
        if not clauses:
            return
        rows = conn.execute(
            "SELECT id,batch_id,qty,invoice_number FROM sales WHERE " + " OR ".join(clauses) + " ORDER BY updated_at DESC, id DESC",
            params,
        ).fetchall()
        removed_batches = set(batch_ids)
        sale_ids = [int(sale["id"]) for sale in rows]
        touched_invoices = {str(sale["invoice_number"] or "").strip() for sale in rows if str(sale["invoice_number"] or "").strip()}
        if sale_ids:
            self._reanchor_before_delete_tx(conn, "sale", sale_ids, list(touched_invoices))
        for sale in rows:
            if sale["batch_id"] not in removed_batches:
                conn.execute(
                    """UPDATE batches SET sold_qty=MAX(0,sold_qty-?),
                       remaining_qty=remaining_qty+? WHERE id=?""",
                    (sale["qty"], sale["qty"], sale["batch_id"]),
                )
            conn.execute(
                "DELETE FROM installment_payments WHERE plan_id IN (SELECT id FROM installment_plans WHERE sale_id=?)",
                (sale["id"],),
            )
            conn.execute("DELETE FROM installment_plans WHERE sale_id=?", (sale["id"],))
            conn.execute("DELETE FROM payments WHERE ref_type='sale' AND ref_id=?", (sale["id"],))
            conn.execute("DELETE FROM checks WHERE ref_type='sale' AND ref_id=?", (sale["id"],))
            conn.execute("DELETE FROM sales WHERE id=?", (sale["id"],))
        for inv_no in touched_invoices:
            self._sync_invoice_header_after_delete_tx(conn, "sale", inv_no)

    def _reanchor_before_delete_tx(self, conn, invoice_kind: str, deleted_ids: list[int], invoice_numbers: list[str]):
        """Re-anchor invoice-level checks/payments/installments to a surviving line when partially deleting a multi-item invoice."""
        if not deleted_ids:
            return
        d_marks = ",".join("?" for _ in deleted_ids)
        for inv_no in dict.fromkeys(str(x or "").strip() for x in invoice_numbers if str(x or "").strip()):
            if invoice_kind == "batch":
                surv = conn.execute(
                    f"SELECT id FROM batches WHERE purchase_invoice_code=? AND id NOT IN ({d_marks}) ORDER BY id ASC LIMIT 1",
                    [inv_no] + deleted_ids,
                ).fetchone()
                if surv:
                    sid = int(surv["id"])
                    conn.execute(
                        f"UPDATE supplier_installment_plans SET batch_id=? WHERE purchase_invoice_code=? AND batch_id IN ({d_marks})",
                        [sid, inv_no] + deleted_ids,
                    )
                    conn.execute(
                        f"UPDATE checks SET ref_id=? WHERE ref_type='batch' AND invoice_number=? AND ref_id IN ({d_marks})",
                        [sid, inv_no] + deleted_ids,
                    )
                    conn.execute(
                        f"UPDATE payments SET ref_id=? WHERE ref_type='batch' AND ref_id IN ({d_marks})",
                        [sid] + deleted_ids,
                    )
            elif invoice_kind == "sale":
                surv = conn.execute(
                    f"SELECT id FROM sales WHERE invoice_number=? AND id NOT IN ({d_marks}) ORDER BY id ASC LIMIT 1",
                    [inv_no] + deleted_ids,
                ).fetchone()
                if surv:
                    sid = int(surv["id"])
                    conn.execute(
                        f"UPDATE installment_plans SET sale_id=? WHERE sale_id IN ({d_marks})",
                        [sid] + deleted_ids,
                    )
                    conn.execute(
                        f"UPDATE checks SET ref_id=? WHERE ref_type='sale' AND invoice_number=? AND ref_id IN ({d_marks})",
                        [sid, inv_no] + deleted_ids,
                    )
                    conn.execute(
                        f"UPDATE payments SET ref_id=? WHERE ref_type='sale' AND ref_id IN ({d_marks})",
                        [sid] + deleted_ids,
                    )
            elif invoice_kind == "service":
                surv = conn.execute(
                    f"SELECT id FROM service_records WHERE invoice_number=? AND id NOT IN ({d_marks}) ORDER BY id ASC LIMIT 1",
                    [inv_no] + deleted_ids,
                ).fetchone()
                if surv:
                    sid = int(surv["id"])
                    conn.execute(
                        f"UPDATE installment_plans SET service_record_id=? WHERE service_record_id IN ({d_marks})",
                        [sid] + deleted_ids,
                    )
                    conn.execute(
                        f"UPDATE checks SET ref_id=? WHERE ref_type='service' AND invoice_number=? AND ref_id IN ({d_marks})",
                        [sid, inv_no] + deleted_ids,
                    )
                    conn.execute(
                        f"UPDATE payments SET ref_id=? WHERE ref_type='service' AND ref_id IN ({d_marks})",
                        [sid] + deleted_ids,
                    )

    def _sync_invoice_header_after_delete_tx(self, conn, invoice_kind: str, invoice_number: str):
        """Recalculate invoice_headers from surviving rows, or delete header/checks/plans when 0 rows remain."""
        inv_no = str(invoice_number or "").strip()
        if not inv_no:
            return
        if invoice_kind == "batch":
            rows = conn.execute(
                "SELECT id, supplier_id, initial_qty, unit_purchase_price, upgrade_cost_unit, profit_pct, suggested_sell_price, extra_cost_total, paid_amount FROM batches WHERE purchase_invoice_code=? OR invoice_number=? OR batch_code=?",
                (inv_no, inv_no, inv_no),
            ).fetchall()
            if not rows:
                conn.execute(
                    "DELETE FROM supplier_installment_payments WHERE plan_id IN (SELECT id FROM supplier_installment_plans WHERE purchase_invoice_code=?)",
                    (inv_no,),
                )
                conn.execute("DELETE FROM supplier_installment_plans WHERE purchase_invoice_code=?", (inv_no,))
                conn.execute("DELETE FROM checks WHERE ref_type='batch' AND invoice_number=?", (inv_no,))
                conn.execute("DELETE FROM settlement_bundles WHERE ref_type='batch' AND invoice_number=?", (inv_no,))
                conn.execute("DELETE FROM payment_events WHERE ref_type='batch' AND invoice_number=?", (inv_no,))
                conn.execute("DELETE FROM invoice_headers WHERE invoice_kind='batch' AND invoice_number=?", (inv_no,))
                return
            hdr = conn.execute(
                "SELECT extra_cost_total, extra_cost_mode FROM invoice_headers WHERE invoice_kind='batch' AND invoice_number=?",
                (inv_no,),
            ).fetchone()
            hdr_extra = int(hdr["extra_cost_total"] or 0) if hdr else 0
            hdr_mode = normalize_extra_cost_mode(hdr["extra_cost_mode"] if hdr else "proportional")
            base_sum = sum(int(r["unit_purchase_price"]) * int(r["initial_qty"]) for r in rows)
            paid_sum = sum(int(r["paid_amount"] or 0) for r in rows)
            tot_amt = base_sum + (hdr_extra if hdr_extra > 0 else sum(int(r["extra_cost_total"] or 0) for r in rows))
            if hdr_extra > 0 and hdr_mode != "separate":
                shares = allocate_extra_cost(
                    hdr_extra,
                    [int(r["unit_purchase_price"]) * int(r["initial_qty"]) for r in rows],
                    hdr_mode,
                    quantities=[max(1, int(r["initial_qty"] or 1)) for r in rows],
                )
                for r, sh in zip(rows, shares):
                    bid_i = int(r["id"])
                    upg_u = int(r["upgrade_cost_unit"] or 0) if "upgrade_cost_unit" in r.keys() else 0
                    u_c = int(r["unit_purchase_price"]) + round_integer_division(sh, int(r["initial_qty"])) + upg_u
                    s_sell = int(r["suggested_sell_price"] or 0)
                    new_pct = round(((s_sell - u_c) / u_c) * 100, 2) if u_c > 0 else float(r["profit_pct"] or 0.0)
                    conn.execute(
                        "UPDATE batches SET extra_cost_total=?, unit_cost_price=?, profit_pct=? WHERE id=?",
                        (sh, u_c, new_pct, bid_i),
                    )
                    for sr in conn.execute("SELECT id, qty, actual_unit_price FROM sales WHERE batch_id=?", (bid_i,)).fetchall():
                        u_prof = int(sr["actual_unit_price"]) - u_c
                        conn.execute(
                            "UPDATE sales SET unit_cost_price=?, unit_profit=?, total_profit=? WHERE id=?",
                            (u_c, u_prof, u_prof * int(sr["qty"] or 1), int(sr["id"])),
                        )
            b_row = conn.execute(
                "SELECT components_json, settled_paid FROM settlement_bundles WHERE ref_type='batch' AND invoice_number=?",
                (inv_no,),
            ).fetchone()
            if b_row:
                try:
                    b_comps = json.loads(b_row["components_json"] or "[]")
                except Exception:
                    b_comps = []
                b_paid = min(tot_amt, max(paid_sum, int(b_row["settled_paid"] or 0))) if hdr_mode == "separate" else paid_sum
                ev_r = self._sync_settlement_bundle_tx(
                    conn,
                    ref_type="batch",
                    invoice_number=inv_no,
                    direction=settlement_domain.DIRECTION_PAYABLE,
                    total_amount=tot_amt,
                    components=b_comps,
                    settled_paid_override=b_paid,
                    party_id=rows[0]["supplier_id"],
                    primary_ref_id=int(rows[0]["id"]),
                )
                hdr_st = ev_r.progress_state
                hdr_paid_final = min(tot_amt, ev_r.settled_paid)
            else:
                hdr_paid_final = min(tot_amt, paid_sum)
                hdr_st = settlement_domain.normalize_settlement_status_label("", paid_amount=hdr_paid_final, total_amount=tot_amt)
            conn.execute(
                "UPDATE invoice_headers SET total_amount=?, paid_amount=?, settlement_status=?, item_count=? WHERE invoice_kind='batch' AND invoice_number=?",
                (tot_amt, hdr_paid_final, hdr_st, len(rows), inv_no),
            )
        elif invoice_kind == "sale":
            rows = conn.execute(
                "SELECT id, customer_id, qty, total_amount, paid_amount, extra_cost_share FROM sales WHERE invoice_number=?",
                (inv_no,),
            ).fetchall()
            if not rows:
                conn.execute("DELETE FROM checks WHERE ref_type='sale' AND invoice_number=?", (inv_no,))
                conn.execute("DELETE FROM settlement_bundles WHERE ref_type='sale' AND invoice_number=?", (inv_no,))
                conn.execute("DELETE FROM payment_events WHERE ref_type='sale' AND invoice_number=?", (inv_no,))
                conn.execute("DELETE FROM invoice_headers WHERE invoice_kind='sale' AND invoice_number=?", (inv_no,))
                return
            hdr = conn.execute(
                "SELECT extra_cost_total, extra_cost_mode FROM invoice_headers WHERE invoice_kind='sale' AND invoice_number=?",
                (inv_no,),
            ).fetchone()
            hdr_extra = int(hdr["extra_cost_total"] or 0) if hdr else 0
            hdr_mode = normalize_extra_cost_mode(hdr["extra_cost_mode"] if hdr else "proportional")
            base_sum = sum(int(r["total_amount"] or 0) for r in rows)
            paid_sum = sum(int(r["paid_amount"] or 0) for r in rows)
            tot_amt = base_sum + hdr_extra
            if hdr_extra > 0:
                shares = allocate_extra_cost(
                    hdr_extra,
                    [int(r["total_amount"] or 0) for r in rows],
                    hdr_mode,
                    quantities=[max(1, int(r["qty"] or 1)) for r in rows],
                )
                for r, sh in zip(rows, shares):
                    conn.execute("UPDATE sales SET extra_cost_share=? WHERE id=?", (sh, int(r["id"])))
            b_row = conn.execute(
                "SELECT components_json, settled_paid FROM settlement_bundles WHERE ref_type='sale' AND invoice_number=?",
                (inv_no,),
            ).fetchone()
            if b_row:
                try:
                    b_comps = json.loads(b_row["components_json"] or "[]")
                except Exception:
                    b_comps = []
                ev_r = self._sync_settlement_bundle_tx(
                    conn,
                    ref_type="sale",
                    invoice_number=inv_no,
                    direction=settlement_domain.DIRECTION_RECEIVABLE,
                    total_amount=tot_amt,
                    components=b_comps,
                    settled_paid_override=min(tot_amt, paid_sum),
                    party_id=rows[0]["customer_id"],
                    primary_ref_id=int(rows[0]["id"]),
                )
                hdr_st = ev_r.progress_state
                hdr_paid_final = min(tot_amt, ev_r.settled_paid)
            else:
                hdr_paid_final = min(tot_amt, paid_sum)
                hdr_st = settlement_domain.normalize_settlement_status_label("", paid_amount=hdr_paid_final, total_amount=tot_amt)
            conn.execute(
                "UPDATE invoice_headers SET total_amount=?, paid_amount=?, settlement_status=?, item_count=? WHERE invoice_kind='sale' AND invoice_number=?",
                (tot_amt, hdr_paid_final, hdr_st, len(rows), inv_no),
            )
        elif invoice_kind == "service":
            rows = conn.execute(
                "SELECT id, customer_id, qty, service_fee, paid_amount, extra_cost_share FROM service_records WHERE invoice_number=?",
                (inv_no,),
            ).fetchall()
            if not rows:
                conn.execute("DELETE FROM checks WHERE ref_type='service' AND invoice_number=?", (inv_no,))
                conn.execute("DELETE FROM settlement_bundles WHERE ref_type='service' AND invoice_number=?", (inv_no,))
                conn.execute("DELETE FROM payment_events WHERE ref_type='service' AND invoice_number=?", (inv_no,))
                conn.execute("DELETE FROM invoice_headers WHERE invoice_kind='service' AND invoice_number=?", (inv_no,))
                return
            hdr = conn.execute(
                "SELECT extra_cost_total, extra_cost_mode FROM invoice_headers WHERE invoice_kind='service' AND invoice_number=?",
                (inv_no,),
            ).fetchone()
            hdr_extra = int(hdr["extra_cost_total"] or 0) if hdr else 0
            hdr_mode = normalize_extra_cost_mode(hdr["extra_cost_mode"] if hdr else "proportional")
            base_sum = sum(int(r["service_fee"] or 0) for r in rows)
            paid_sum = sum(int(r["paid_amount"] or 0) for r in rows)
            tot_amt = base_sum + (hdr_extra if hdr_extra > 0 else sum(int(r["extra_cost_share"] or 0) for r in rows))
            if hdr_extra > 0:
                shares = allocate_extra_cost(
                    hdr_extra,
                    [int(r["service_fee"] or 0) for r in rows],
                    hdr_mode,
                    quantities=[max(1, int(r["qty"] or 1)) for r in rows],
                )
                for r, sh in zip(rows, shares):
                    net_p = int(r["service_fee"] or 0) - sh
                    conn.execute("UPDATE service_records SET extra_cost_share=?, net_profit=? WHERE id=?", (sh, net_p, int(r["id"])))
            b_row = conn.execute(
                "SELECT components_json, settled_paid FROM settlement_bundles WHERE ref_type='service' AND invoice_number=?",
                (inv_no,),
            ).fetchone()
            if b_row:
                try:
                    b_comps = json.loads(b_row["components_json"] or "[]")
                except Exception:
                    b_comps = []
                ev_r = self._sync_settlement_bundle_tx(
                    conn,
                    ref_type="service",
                    invoice_number=inv_no,
                    direction=settlement_domain.DIRECTION_RECEIVABLE,
                    total_amount=tot_amt,
                    components=b_comps,
                    settled_paid_override=min(tot_amt, paid_sum),
                    party_id=rows[0]["customer_id"],
                    primary_ref_id=int(rows[0]["id"]),
                )
                hdr_st = ev_r.progress_state
                hdr_paid_final = min(tot_amt, ev_r.settled_paid)
            else:
                hdr_paid_final = min(tot_amt, paid_sum)
                hdr_st = settlement_domain.normalize_settlement_status_label("", paid_amount=hdr_paid_final, total_amount=tot_amt)
            conn.execute(
                "UPDATE invoice_headers SET total_amount=?, paid_amount=?, settlement_status=?, item_count=? WHERE invoice_kind='service' AND invoice_number=?",
                (tot_amt, hdr_paid_final, hdr_st, len(rows), inv_no),
            )

    def delete_full_invoice(self, invoice_kind: str, invoice_number: str) -> int:
        """Atomically delete an entire multi-item invoice (batch/sale/service) and reverse all side effects."""
        kind = str(invoice_kind or "").strip().lower()
        inv_no = str(invoice_number or "").strip()
        if not inv_no:
            return 0
        if kind == "batch":
            with self.get_connection() as conn:
                ids = [
                    int(r["id"])
                    for r in conn.execute(
                        "SELECT id FROM batches WHERE purchase_invoice_code=? OR batch_code=? OR invoice_number=?",
                        (inv_no, inv_no, inv_no),
                    ).fetchall()
                ]
            return self.delete_batches_batch(ids)
        if kind == "sale":
            with self.get_connection() as conn:
                ids = [
                    int(r["id"])
                    for r in conn.execute(
                        "SELECT id FROM sales WHERE invoice_number=?",
                        (inv_no,),
                    ).fetchall()
                ]
            return self.delete_sales_batch(ids)
        if kind == "service":
            with self.get_connection() as conn:
                ids = [
                    int(r["id"])
                    for r in conn.execute(
                        "SELECT id FROM service_records WHERE invoice_number=?",
                        (inv_no,),
                    ).fetchall()
                ]
            return self.delete_service_records_batch(ids)
        return 0

    def _hard_delete_batches(self, conn, batch_ids):
        batch_ids = list(dict.fromkeys(int(value) for value in batch_ids))
        if not batch_ids:
            return
        self._delete_linked_upgrades(conn, batch_ids=batch_ids)
        self._delete_linked_sales(conn, batch_ids=batch_ids)
        marks = ",".join("?" for _ in batch_ids)
        b_rows = conn.execute(
            f"SELECT id, batch_code, invoice_number, purchase_invoice_code FROM batches WHERE id IN ({marks})",
            batch_ids,
        ).fetchall()
        pinv_codes = {str(r["purchase_invoice_code"] or "").strip() for r in b_rows if str(r["purchase_invoice_code"] or "").strip()}
        inv_codes = {str(r["invoice_number"] or "").strip() for r in b_rows if str(r["invoice_number"] or "").strip()}
        batch_codes = {str(r["batch_code"] or "").strip() for r in b_rows if str(r["batch_code"] or "").strip()}
        self._reanchor_before_delete_tx(conn, "batch", batch_ids, list(pinv_codes))
        conn.execute(
            f"DELETE FROM supplier_installment_payments WHERE plan_id IN (SELECT id FROM supplier_installment_plans WHERE batch_id IN ({marks}))",
            batch_ids,
        )
        conn.execute(f"DELETE FROM supplier_installment_plans WHERE batch_id IN ({marks})", batch_ids)
        conn.execute(
            f"DELETE FROM payments WHERE ref_type='batch' AND ref_id IN ({marks})",
            batch_ids,
        )
        conn.execute(
            f"DELETE FROM checks WHERE ref_type='batch' AND ref_id IN ({marks})",
            batch_ids,
        )
        affected_pfs = [
            int(r["proforma_id"])
            for r in conn.execute(
                f"SELECT DISTINCT proforma_id FROM proforma_items WHERE batch_id IN ({marks})",
                batch_ids,
            ).fetchall()
        ]
        conn.execute(f"DELETE FROM proforma_items WHERE batch_id IN ({marks})", batch_ids)
        for pf_id in affected_pfs:
            rem_sum = int(conn.execute("SELECT COALESCE(SUM(line_total), 0) FROM proforma_items WHERE proforma_id=?", (pf_id,)).fetchone()[0] or 0)
            pf_row = conn.execute("SELECT extra_cost_total FROM proforma_invoices WHERE id=?", (pf_id,)).fetchone()
            extra_pf = int(pf_row["extra_cost_total"] or 0) if pf_row else 0
            conn.execute("UPDATE proforma_invoices SET total_amount=? WHERE id=?", (rem_sum + extra_pf, pf_id))
        conn.execute(f"DELETE FROM batches WHERE id IN ({marks})", batch_ids)
        for pcode in pinv_codes | inv_codes | batch_codes:
            self._sync_invoice_header_after_delete_tx(conn, "batch", pcode)

    def delete_product(self, prod_id, expected_row_version=None):
        """Hard-delete product history and dependent batches transactionally."""
        self._require_perm_if_acting("products.delete", "حذف کالا")
        def _tx(conn):
            self._check_row_version(conn, "products", prod_id, expected_row_version, "کالا")
            batch_rows = conn.execute(
                "SELECT id FROM batches WHERE product_id=?", (prod_id,)
            ).fetchall()
            batch_ids = [int(row["id"]) for row in batch_rows]
            affected_pfs = [
                int(r["proforma_id"])
                for r in conn.execute(
                    "SELECT DISTINCT proforma_id FROM proforma_items WHERE product_id=?",
                    (prod_id,),
                ).fetchall()
            ]
            self._hard_delete_batches(conn, batch_ids)
            # Also remove any orphaned sale records created by older versions.
            self._delete_linked_sales(conn, product_id=prod_id)
            conn.execute("DELETE FROM proforma_items WHERE product_id=?", (prod_id,))
            for pf_id in affected_pfs:
                rem_sum = int(conn.execute("SELECT COALESCE(SUM(line_total), 0) FROM proforma_items WHERE proforma_id=?", (pf_id,)).fetchone()[0] or 0)
                pf_row = conn.execute("SELECT extra_cost_total FROM proforma_invoices WHERE id=?", (pf_id,)).fetchone()
                extra_pf = int(pf_row["extra_cost_total"] or 0) if pf_row else 0
                conn.execute("UPDATE proforma_invoices SET total_amount=? WHERE id=?", (rem_sum + extra_pf, pf_id))
            conn.execute("DELETE FROM products WHERE id=?", (prod_id,))
            self.log_audit(conn, "حذف کامل کالا", f"شناسه کالا: {prod_id}")

        self.run_write_transaction(_tx)

    def add_supplier(self, name, phone, address, notes=""):
        self._require_perm_if_acting("suppliers.create", "ثبت تأمین‌کننده")
        def _tx(conn):
            conn.execute(
                "INSERT INTO suppliers (name, phone, address, notes) VALUES (?, ?, ?, ?)",
                (name.strip(), phone.strip(), address.strip(), notes.strip()),
            )

        self.run_write_transaction(_tx)

    def update_supplier(self, sup_id, name, phone, address, notes="", expected_row_version=None):
        self._require_perm_if_acting("suppliers.edit", "ویرایش تأمین‌کننده")
        def _tx(conn):
            self._check_row_version(conn, "suppliers", sup_id, expected_row_version, "تأمین‌کننده")
            conn.execute(
                "UPDATE suppliers SET name=?, phone=?, address=?, notes=? WHERE id=?",
                (name.strip(), phone.strip(), address.strip(), notes.strip(), sup_id),
            )

        self.run_write_transaction(_tx)

    def delete_supplier(self, sup_id, delete_related_data=False):
        """Remove a supplier while optionally retaining its purchase records and historical name."""
        self._require_perm_if_acting("suppliers.delete", "حذف تأمین‌کننده")
        def _tx(conn):
            supplier = conn.execute(
                "SELECT name FROM suppliers WHERE id=?", (sup_id,)
            ).fetchone()
            if not supplier:
                return
            if not delete_related_data:
                active_plan = conn.execute(
                    "SELECT id FROM supplier_installment_plans WHERE supplier_id=? AND status='active' LIMIT 1",
                    (sup_id,),
                ).fetchone()
                if active_plan:
                    raise ValueError(
                        "این تأمین‌کننده دارای طرح خرید اقساطی فعال است. ابتدا اقساط تسویه یا با حذف سوابق اقدام کنید."
                    )
            batch_rows = conn.execute(
                "SELECT id FROM batches WHERE supplier_id=?", (sup_id,)
            ).fetchall()
            batch_ids = [int(row["id"]) for row in batch_rows]
            if delete_related_data:
                self._hard_delete_batches(conn, batch_ids)
                conn.execute("UPDATE checks SET supplier_id=NULL WHERE supplier_id=?", (sup_id,))
            else:
                conn.execute(
                    """UPDATE batches
                       SET supplier_name_snapshot=?, supplier_id=NULL
                       WHERE supplier_id=?""",
                    (supplier["name"], sup_id),
                )
                conn.execute("UPDATE checks SET supplier_id=NULL WHERE supplier_id=?", (sup_id,))
            conn.execute("DELETE FROM suppliers WHERE id=?", (sup_id,))
            self.log_audit(
                conn, "حذف تأمین‌کننده",
                f"شناسه: {sup_id} | حذف داده‌های وابسته: {'بله' if delete_related_data else 'خیر'}"
            )

        self.run_write_transaction(_tx)

    def add_employee(self, name: str, role: str, phone: str = "", password: str = "", permissions: str = "", is_active: int = 1) -> int:
        """Insert a new employee record and return its row ID."""
        self._require_perm_if_acting("employees.create", "ثبت کاربر")
        def _tx(conn):
            cur = conn.execute(
                """
                INSERT INTO employees (name, role, phone, password, permissions, is_active)
                VALUES (?, ?, ?, ?, ?, ?)
                """,
                (name.strip(), role.strip(), phone.strip(), password, permissions.strip(), int(is_active)),
            )
            emp_id = cur.lastrowid
            self.log_audit(conn, "ثبت کاربر جدید", f"شناسه: {emp_id} | نام: {name} | نقش: {role}")
            return emp_id

        return self.run_write_transaction(_tx)

    def update_employee(
        self,
        emp_id: int,
        name: str,
        role: str,
        phone: str = "",
        permissions: str = "",
        is_active: int = 1,
        new_password_hash: Optional[str] = None,
    ) -> None:
        """Update employee profile atomically with RBAC and last-active-admin recovery checks."""
        eid = self._batch_integer(emp_id, "شناسه کاربر", minimum=1)
        self._require_perm_if_acting("employees.edit", "ویرایش کاربر")
        def _tx(conn):
            old = conn.execute("SELECT permissions FROM employees WHERE id=?", (eid,)).fetchone()
            if not old:
                raise ValueError("کاربر انتخاب‌شده یافت نشد.")
            new_perm = str(permissions or "").strip()
            if new_perm != str(old["permissions"] or "").strip():
                self._require_perm_if_acting("employees.manage_access", "تغییر سطح دسترسی کاربر", conn=conn)
            self._ensure_last_admin_safety(
                conn,
                updated_emp_id=eid,
                new_permissions=new_perm,
                new_is_active=int(is_active),
            )
            if new_password_hash is not None:
                conn.execute(
                    "UPDATE employees SET name=?, role=?, phone=?, password=?, permissions=?, is_active=? WHERE id=?",
                    (name.strip(), role.strip(), phone.strip(), new_password_hash, new_perm, int(is_active), eid),
                )
            else:
                conn.execute(
                    "UPDATE employees SET name=?, role=?, phone=?, permissions=?, is_active=? WHERE id=?",
                    (name.strip(), role.strip(), phone.strip(), new_perm, int(is_active), eid),
                )
            self.log_audit(conn, "ویرایش کاربر", f"شناسه: {eid} | نام: {name.strip()}")

        self.run_write_transaction(_tx)

    def record_employee_login(self, employee_id: int, timestamp: str = None) -> None:
        """Record employee/user login timestamp without touching created_at or updated_at."""
        if not employee_id:
            return
        now_ts = str(timestamp or "").strip() or datetime_format.now_utc_iso()
        eid = int(employee_id)

        def _tx(conn):
            conn.execute(
                "UPDATE employees SET last_login_at = ? WHERE id = ?",
                (now_ts, eid),
            )

        self.run_write_transaction(_tx)

    record_user_login = record_employee_login
    add_user = add_employee

    def delete_employee_custom(self, emp_id: int, delete_related_data: bool = False):
        """Delete an employee; optionally remove all linked operations and reverse inventory effects."""
        self._require_perm_if_acting("employees.delete", "حذف کاربر")
        def _tx(conn):
            self._ensure_last_admin_safety(conn, excluding_emp_ids=(int(emp_id),))
            if delete_related_data:
                owned_batches = conn.execute(
                    "SELECT id FROM batches WHERE buyer_employee_id=?", (emp_id,)
                ).fetchall()
                batch_ids = [int(row["id"]) for row in owned_batches]
                self._hard_delete_batches(conn, batch_ids)
                # Remove this employee's sales made from batches owned by someone else.
                self._delete_linked_sales(conn, seller_id=emp_id)
                # Also remove upgrades performed on batches that remain in inventory.
                self._delete_linked_upgrades(conn, technician_id=emp_id)
                srv_rows = conn.execute(
                    "SELECT id, invoice_number FROM service_records WHERE seller_employee_id=? OR technician_employee_id=?",
                    (emp_id, emp_id),
                ).fetchall()
                srv_ids = [int(r["id"]) for r in srv_rows]
                srv_invs = {str(r["invoice_number"] or "").strip() for r in srv_rows if str(r["invoice_number"] or "").strip()}
                if srv_ids:
                    v_marks = ",".join("?" for _ in srv_ids)
                    self._reanchor_before_delete_tx(conn, "service", srv_ids, list(srv_invs))
                    conn.execute(f"DELETE FROM installment_payments WHERE plan_id IN (SELECT id FROM installment_plans WHERE service_record_id IN ({v_marks}))", srv_ids)
                    conn.execute(f"DELETE FROM installment_plans WHERE service_record_id IN ({v_marks})", srv_ids)
                    conn.execute(f"DELETE FROM payments WHERE ref_type='service' AND ref_id IN ({v_marks})", srv_ids)
                    conn.execute(f"DELETE FROM checks WHERE ref_type='service' AND ref_id IN ({v_marks})", srv_ids)
                    conn.execute(f"DELETE FROM service_records WHERE id IN ({v_marks})", srv_ids)
                    for inv_no in srv_invs:
                        self._sync_invoice_header_after_delete_tx(conn, "service", inv_no)
            else:
                conn.execute(
                    "UPDATE batches SET buyer_employee_id=NULL WHERE buyer_employee_id=?",
                    (emp_id,),
                )
                conn.execute(
                    "UPDATE sales SET seller_employee_id=NULL WHERE seller_employee_id=?",
                    (emp_id,),
                )
                conn.execute(
                    """UPDATE service_records
                       SET seller_employee_id = CASE WHEN seller_employee_id=? THEN NULL ELSE seller_employee_id END,
                           technician_employee_id = CASE WHEN technician_employee_id=? THEN NULL ELSE technician_employee_id END
                       WHERE seller_employee_id=? OR technician_employee_id=?""",
                    (emp_id, emp_id, emp_id, emp_id),
                )
                conn.execute(
                    "UPDATE upgrades SET technician_id=NULL WHERE technician_id=?",
                    (emp_id,),
                )
            conn.execute("DELETE FROM employees WHERE id=?", (emp_id,))
            self.log_audit(
                conn, "حذف کاربر",
                f"شناسه: {emp_id} | حذف داده‌های وابسته: {'بله' if delete_related_data else 'خیر'}"
            )

        self.run_write_transaction(_tx)


    def get_or_create_supplier(self, supplier_name: str, *, conn=None):
        """Resolve a supplier, optionally participating in the caller's transaction."""
        name = str(supplier_name or "").strip()
        if not name:
            return None

        def resolve(connection):
            connection.execute(
                "INSERT OR IGNORE INTO suppliers (name, phone, address, notes) "
                "VALUES (?, '', '', 'ثبت خودکار از فرم خرید')",
                (name,),
            )
            row = connection.execute(
                "SELECT id FROM suppliers WHERE name=? COLLATE NOCASE",
                (name,),
            ).fetchone()
            if row is None:
                raise RuntimeError("تأمین‌کننده پس از ثبت قابل بازیابی نیست.")
            return int(row["id"])

        if conn is not None:
            return resolve(conn)
        self._require_perm_if_acting("suppliers.create", "ثبت خودکار تأمین‌کننده")
        return self.run_write_transaction(resolve)

    # --- مدیریت محموله‌های خرید (Batches) ---
    @staticmethod
    def _normalize_color_list(colors):
        if colors is None:
            return None
        if isinstance(colors, str):
            colors = [colors]
        if not isinstance(colors, (list, tuple, set)):
            raise ValueError("فهرست رنگ‌های کالا معتبر نیست.")
        return list(dict.fromkeys(
            str(value).strip() for value in colors
            if value is not None and str(value).strip()
        ))

    @staticmethod
    def _sqlite_integer(value, field_name):
        """Normalize an integer and enforce SQLite's signed 64-bit storage range."""
        if isinstance(value, bool):
            number = int(value)
        elif isinstance(value, float):
            if not value.is_integer():
                raise ValueError(f"مقدار «{field_name}» باید عدد صحیح باشد.")
            number = int(value)
        else:
            raw = str(value).strip().translate(
                str.maketrans("۰۱۲۳۴۵۶۷۸۹٠١٢٣٤٥٦٧٨٩", "01234567890123456789")
            ).replace(",", "").replace("٬", "")
            if not raw:
                raise ValueError(f"مقدار «{field_name}» وارد نشده است.")
            try:
                number = int(raw)
            except (TypeError, ValueError, OverflowError) as exc:
                raise ValueError(f"مقدار «{field_name}» معتبر نیست.") from exc
        if number < SQLITE_INTEGER_MIN or number > SQLITE_INTEGER_MAX:
            raise ValueError(
                f"مقدار «{field_name}» از محدودهٔ عدد صحیح ۶۴ بیتی SQLite خارج است."
            )
        return number

    @staticmethod
    def _batch_integer(value, field_name, *, minimum=0):
        """Convert UI/database values and enforce signed 64-bit integer bounds."""
        number = DatabaseManager._sqlite_integer(value, field_name)
        if number < minimum:
            operator = "بزرگ‌تر از صفر" if minimum == 1 else "صفر یا بیشتر"
            raise ValueError(f"مقدار «{field_name}» باید {operator} باشد.")
        return number

    @staticmethod
    def _batch_optional_id(value, field_name):
        if value is None or str(value).strip() == "":
            return None
        return DatabaseManager._batch_integer(value, field_name, minimum=1)

    @staticmethod
    def _purchase_settlement(total_bill, paid_amount):
        paid = DatabaseManager._batch_integer(paid_amount, "مبلغ پرداخت‌شده")
        if paid > total_bill:
            raise ValueError("مبلغ پرداخت‌شده نمی‌تواند از مبلغ کل محموله بیشتر باشد.")
        if paid >= total_bill:
            return paid, settlement_domain.PROGRESS_SETTLED
        if paid == 0:
            return paid, settlement_domain.PROGRESS_UNSETTLED
        return paid, settlement_domain.PROGRESS_PARTIAL

    def add_batch(
        self,
        batch_code,
        product_id,
        supplier_id,
        buyer_employee_id,
        invoice_number,
        purchase_date,
        initial_qty,
        unit_purchase_price,
        extra_cost_total,
        suggested_sell_price,
        paid_amount,
        serial_numbers="",
        initial_specs="",
        notes="",
        settlement_status=None,
        colors=None,
        supplier_name=None,
        purchase_time="",
        settlement_subtype="",
        check_due_date="",
        check_status="pending",
        operator_name="",
        conflict_resolution=None,
        expected_existing_version=None,
        enforce_unique_invoice=False,
        purchase_invoice_code="",
        payment_type="cash",
        installment_plan=None,
    ):
        """Create a purchase shipment and all linked records atomically."""
        return self.add_purchase_invoice(
            invoice_number,
            [
                {
                    "batch_code": batch_code,
                    "product_id": product_id,
                    "initial_qty": initial_qty,
                    "unit_purchase_price": unit_purchase_price,
                    "extra_cost_total": extra_cost_total,
                    "suggested_sell_price": suggested_sell_price,
                    "serial_numbers": serial_numbers,
                    "initial_specs": initial_specs,
                    "colors": colors,
                    "notes": notes,
                }
            ],
            supplier_id=supplier_id,
            supplier_name=supplier_name,
            buyer_employee_id=buyer_employee_id,
            purchase_date=purchase_date,
            purchase_time=purchase_time,
            settlement_status=settlement_status,
            settlement_subtype=settlement_subtype,
            paid_amount=paid_amount,
            check_due_date=check_due_date,
            check_status=check_status,
            operator_name=operator_name,
            conflict_resolution=conflict_resolution,
            expected_existing_version=expected_existing_version,
            enforce_unique_invoice=enforce_unique_invoice,
            return_invoice_number=False,
            purchase_invoice_code=purchase_invoice_code,
            payment_type=payment_type,
            installment_plan=installment_plan,
        )

    def _create_supplier_installment_plan_tx(
        self,
        conn,
        *,
        purchase_invoice_code: str,
        batch_id: int,
        supplier_id: int,
        total_bill: int,
        down_payment: int,
        count: int,
        start_due_date: str,
        interval_days: int = 30,
        notes: str = "",
        operator_name: str = "",
        cal_type: Optional[str] = None,
        first_installment_paid: bool = False,
        purchase_date: str = "",
    ) -> dict:
        financed = self._sqlite_integer(total_bill - down_payment, "مبلغ باقی‌مانده اقساط خرید")
        if financed <= 0:
            raise ValueError("مبلغ تقسیط‌شده خرید باید بیشتر از صفر باشد.")
        schedule = self.build_installment_schedule(
            financed_amount=financed,
            count=count,
            start_due_date=start_due_date,
            interval_days=interval_days,
            cal_type=cal_type,
        )
        mod_by = str(operator_name or "").strip()
        mod_at = datetime_format.now_utc_iso()
        first_paid_flag = bool(first_installment_paid)
        first_paid_amt = int(schedule[0]["due_amount"]) if (first_paid_flag and schedule) else 0
        start_due_date = self._canon_greg(start_due_date, conn=conn, default_today=True)
        paid_date_first = self._canon_greg(purchase_date or start_due_date, conn=conn, default_today=True)
        plan_status = "completed" if (first_paid_flag and len(schedule) == 1) else "active"
        due_tz = self._active_timezone_name(conn=conn)
        cur = conn.execute(
            """
            INSERT INTO supplier_installment_plans (
                purchase_invoice_code, batch_id, supplier_id, total_bill, down_payment,
                financed_amount, installment_count, interval_days, start_due_date, status,
                notes, last_modified_by, last_modified_at, first_installment_paid, due_timezone
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (
                purchase_invoice_code,
                int(batch_id),
                int(supplier_id),
                int(total_bill),
                int(down_payment),
                int(financed),
                int(count),
                int(interval_days),
                start_due_date,
                plan_status,
                notes,
                mod_by,
                mod_at,
                1 if first_paid_flag else 0,
                due_tz,
            ),
        )
        plan_id = int(cur.lastrowid)
        rows_to_insert = []
        for idx, item in enumerate(schedule):
            is_first_paid = (idx == 0 and first_paid_flag)
            rows_to_insert.append((
                plan_id,
                item["installment_no"],
                item["due_date"],
                item["due_amount"],
                item["due_amount"] if is_first_paid else 0,
                paid_date_first if is_first_paid else "",
                "paid" if is_first_paid else "pending",
                "پرداخت قسط اول هنگام ثبت خرید" if is_first_paid else "",
                mod_by,
                mod_at,
                due_tz,
            ))
        conn.executemany(
            """
            INSERT INTO supplier_installment_payments (
                plan_id, installment_no, due_date, due_amount, paid_amount, paid_date,
                status, notes, last_modified_by, last_modified_at, due_timezone
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            rows_to_insert,
        )
        return {
            "plan_id": plan_id,
            "first_paid_amount": first_paid_amt,
            "plan_status": plan_status,
        }

    def add_purchase_invoice(
        self,
        invoice_number,
        items,
        *,
        purchase_invoice_code="",
        supplier_id=None,
        supplier_name=None,
        buyer_employee_id=None,
        purchase_date="",
        purchase_time="",
        settlement_status=None,
        settlement_subtype="تسویه نقدی",
        paid_amount=0,
        payment_type="cash",
        check_due_date="",
        check_status="pending",
        installment_plan=None,
        settlement_components=None,
        extra_cost_total=None,
        extra_cost_mode="proportional",
        notes="",
        operator_name="",
        operator_id=None,
        allow_excess_credit=False,
        eval_time=None,
        conflict_resolution=None,
        expected_existing_version=None,
        enforce_unique_invoice=True,
        return_invoice_number=True,
        settlement_adjustment=0,
    ):
        """Atomically record a 1-item or multi-item purchase invoice grouped by PINV- code."""
        if str(conflict_resolution or "").strip().lower() == "replace":
            self._require_perm_if_acting("batches.edit", "ویرایش فاکتور خرید")
        else:
            self._require_perm_if_acting("batches.create", "ثبت خرید")
        if not items or not isinstance(items, (list, tuple)):
            raise ValueError("حداقل یک قلم کالا برای ثبت خرید لازم است.")
        supplier_id = self._batch_optional_id(supplier_id, "تأمین‌کننده")
        buyer_employee_id = self._batch_optional_id(buyer_employee_id, "مسئول خرید")
        purchase_date = str(purchase_date or "").strip()
        if not purchase_date:
            raise ValueError("تاریخ خرید وارد نشده است.")
        purchase_time_arg = str(purchase_time or "").strip()
        if purchase_time_arg and " " not in purchase_date and "T" not in purchase_date:
            purchase_date = f"{purchase_date} {purchase_time_arg}"
        purchase_date = self._canon_utc(purchase_date)
        purchase_payment_date = self._canon_greg(purchase_date, default_today=True)
        invoice_number = str(invoice_number or "").strip()
        p_inv_input = str(purchase_invoice_code or "").strip()
        clean_subtype = str(settlement_subtype or "").strip()
        resolved_payment_type = str(payment_type or "cash").strip().lower()
        if settlement_components is not None:
            comp_methods = {str(c.get("method") or "cash").strip().lower() for c in settlement_components if isinstance(c, dict) and int(c.get("amount") or 0) > 0}
            if len(comp_methods) == 1:
                resolved_payment_type = next(iter(comp_methods))
            elif len(comp_methods) > 1:
                resolved_payment_type = "mixed"
        elif installment_plan:
            resolved_payment_type = "installment"
        elif clean_subtype == "تسویه چکی":
            resolved_payment_type = "check"
        elif resolved_payment_type not in ("cash", "check", "installment", "partial"):
            resolved_payment_type = "cash"
        clean_chk_due = self._canon_greg(check_due_date) if resolved_payment_type == "check" else ""
        clean_chk_status = (
            settlement_domain.normalize_check_status_code(check_status)
            if resolved_payment_type == "check" else ""
        )
        first_inst_paid = False
        if settlement_components is None and installment_plan:
            down_p = self._batch_integer(
                installment_plan.get("down_payment", paid_amount),
                "پیش‌پرداخت",
            )
            inst_count = self._batch_integer(
                installment_plan.get("count", 4),
                "تعداد اقساط",
                minimum=1,
            )
            inst_interval = self._batch_integer(
                installment_plan.get("interval_days", 30),
                "فاصله اقساط (روز)",
                minimum=1,
            )
            inst_start_due = self._canon_greg(
                installment_plan.get("start_due_date") or purchase_payment_date,
                default_today=True,
            )
            if not inst_start_due:
                raise ValueError("تاریخ سررسید قسط اول مشخص نشده است.")
            first_inst_paid = bool(installment_plan.get("first_installment_paid", False))
            paid_amount = down_p

        resolved_extra_mode = normalize_extra_cost_mode(extra_cost_mode)
        hdr_extra_cost = (
            self._batch_integer(extra_cost_total, "هزینه جانبی کل")
            if extra_cost_total is not None
            else 0
        )
        raw_validated = []
        weights = []
        for raw_item in items:
            pid = self._batch_integer(raw_item.get("product_id"), "کالا", minimum=1)
            iqty = self._batch_integer(raw_item.get("initial_qty"), "تعداد خرید", minimum=1)
            u_buy = self._batch_integer(raw_item.get("unit_purchase_price"), "قیمت خرید واحد")
            ref_buy = self._batch_integer(raw_item.get("reference_unit_purchase_price", u_buy), "قیمت خرید مرجع واحد")
            var_choice_b = str(raw_item.get("variance_choice") or "").strip()
            lp_b = pricing_domain.compute_line_pricing(
                ref_buy, u_buy, iqty, variance_choice=var_choice_b, context=pricing_domain.CONTEXT_PURCHASE
            )
            eff_buy_u = u_buy if lp_b["line_total"] == (u_buy * iqty) else ref_buy
            s_sell = self._batch_integer(raw_item.get("suggested_sell_price"), "قیمت فروش پیشنهادی")
            raw_validated.append((raw_item, pid, iqty, eff_buy_u, s_sell))
            weights.append(iqty * eff_buy_u)

        alloc_shares = (
            allocate_extra_cost(
                hdr_extra_cost,
                weights,
                resolved_extra_mode,
                quantities=[r[2] for r in raw_validated],
            )
            if (extra_cost_total is not None and hdr_extra_cost > 0)
            else [
                self._batch_integer(
                    r[0].get("item_extra_cost", r[0].get("extra_cost_total", 0)),
                    "هزینه جانبی ردیف",
                )
                for r in raw_validated
            ]
        )

        prepared_items = []
        total_invoice_bill = 0
        for (raw_item, pid, iqty, u_buy, s_sell), e_cost in zip(raw_validated, alloc_shares):
            e_per_u = round_integer_division(e_cost, iqty)
            u_cost = self._batch_integer(u_buy + e_per_u, "بهای تمام‌شده واحد")
            pct = round(((s_sell - u_cost) / u_cost) * 100, 2) if u_cost > 0 else 0.0
            line_bill = self._sqlite_integer(u_buy * iqty + e_cost, "بهای کل محموله")
            total_invoice_bill = self._sqlite_integer(total_invoice_bill + line_bill, "جمع کل فاکتور خرید")
            prepared_items.append({
                "batch_code": str(raw_item.get("batch_code") or "").strip(),
                "product_id": pid,
                "initial_qty": iqty,
                "unit_purchase_price": u_buy,
                "extra_cost_total": e_cost,
                "suggested_sell_price": s_sell,
                "unit_cost_price": u_cost,
                "profit_pct": pct,
                "line_bill": line_bill,
                "serial_numbers": str(raw_item.get("serial_numbers") or "").strip(),
                "initial_specs": str(raw_item.get("initial_specs") or "").strip(),
                "notes": str(raw_item.get("notes") or notes or "").strip(),
                "color_json": json.dumps(self._normalize_color_list(raw_item.get("colors")) or [], ensure_ascii=False),
            })
        if extra_cost_total is not None and hdr_extra_cost > 0 and resolved_extra_mode == "separate":
            total_invoice_bill = self._sqlite_integer(total_invoice_bill + hdr_extra_cost, "جمع کل فاکتور خرید با هزینه جانبی")
        elif extra_cost_total is None or hdr_extra_cost == 0:
            hdr_extra_cost = sum(int(pi["extra_cost_total"]) for pi in prepared_items)

        if settlement_components is None and resolved_payment_type == "check" and not clean_chk_due:
            raise ValueError("برای تسویه چکی، تاریخ سررسید چک باید مشخص شود.")

        req_status = normalize_settlement_status_label(settlement_status) if settlement_status is not None else None
        if settlement_components is not None:
            total_paid_val = 0
            inv_status = settlement_domain.PROGRESS_UNSETTLED
        elif installment_plan:
            total_paid_val = self._batch_integer(paid_amount, "پیش‌پرداخت")
            if total_paid_val > total_invoice_bill:
                raise ValueError("پیش‌پرداخت نمی‌تواند از مبلغ کل فاکتور خرید بیشتر باشد.")
            if total_invoice_bill - total_paid_val <= 0 and req_status != settlement_domain.PROGRESS_SETTLED:
                raise ValueError("برای خرید اقساطی باید مبلغی پس از پیش‌پرداخت باقی بماند.")
            inv_status = (
                settlement_domain.PROGRESS_SETTLED if total_paid_val >= total_invoice_bill
                else (settlement_domain.PROGRESS_PARTIAL if total_paid_val > 0 else settlement_domain.PROGRESS_UNSETTLED)
            )
        elif resolved_payment_type == "check":
            if clean_chk_status == "cleared":
                total_paid_val = total_invoice_bill
                inv_status = settlement_domain.PROGRESS_SETTLED
            else:
                total_paid_val = 0
                inv_status = settlement_domain.PROGRESS_UNSETTLED
        elif req_status == settlement_domain.PROGRESS_SETTLED:
            inv_status = settlement_domain.PROGRESS_SETTLED
            p_raw = self._batch_integer(paid_amount, "مبلغ پرداخت‌شده")
            total_paid_val = p_raw if p_raw > 0 else total_invoice_bill
        elif req_status == settlement_domain.PROGRESS_PARTIAL:
            inv_status = settlement_domain.PROGRESS_PARTIAL
            total_paid_val = min(total_invoice_bill, self._batch_integer(paid_amount, "مبلغ پرداخت‌شده"))
        elif req_status == settlement_domain.PROGRESS_UNSETTLED:
            inv_status = settlement_domain.PROGRESS_UNSETTLED
            total_paid_val = 0
        else:
            total_paid_val, inv_status = self._purchase_settlement(total_invoice_bill, paid_amount)
        if resolved_payment_type == "partial":
            resolved_payment_type = "cash"
        clean_subtype = resolve_detailed_settlement_subtype(
            resolved_payment_type, inv_status, clean_subtype, is_purchase=True
        )

        def _tx(conn):
            nonlocal supplier_id, invoice_number, p_inv_input
            bumped_ver = None
            explicit_pinv = bool(p_inv_input)
            if explicit_pinv and (enforce_unique_invoice or conflict_resolution):
                p_inv_input, bumped_ver = self._resolve_or_raise_invoice_conflict_tx(
                    conn,
                    invoice_kind="batch",
                    field="purchase_invoice_code",
                    value=p_inv_input,
                    prefix="PINV-",
                    start_num=1001,
                    conflict_resolution=conflict_resolution,
                    expected_existing_version=expected_existing_version,
                )
            elif not explicit_pinv:
                p_inv_input = self._next_available_invoice_code(
                    conn, "batch", "purchase_invoice_code", "PINV-", 1001
                )
                if invoice_number and (enforce_unique_invoice or conflict_resolution):
                    invoice_number, bumped_ver = self._resolve_or_raise_invoice_conflict_tx(
                        conn,
                        invoice_kind="batch",
                        field="invoice_number",
                        value=invoice_number,
                        prefix="PINV-",
                        start_num=1001,
                        conflict_resolution=conflict_resolution,
                        expected_existing_version=expected_existing_version,
                    )

            if supplier_id is None and str(supplier_name or "").strip():
                supplier_id = self.get_or_create_supplier(supplier_name, conn=conn)
            has_inst_comp = bool(
                settlement_components
                and any(isinstance(c, dict) and str(c.get("method") or "").strip().lower() == "installment" and int(c.get("amount") or 0) > 0 for c in settlement_components)
            )
            if (installment_plan or has_inst_comp) and supplier_id is None:
                raise ValueError("برای خرید اقساطی، انتخاب یا ثبت تأمین‌کننده الزامی است.")
            supplier_row = conn.execute(
                "SELECT name, phone FROM suppliers WHERE id=?", (supplier_id,)
            ).fetchone() if supplier_id is not None else None
            supplier_snapshot = supplier_row["name"] if supplier_row else ""
            supplier_phone = (supplier_row["phone"] if supplier_row else "") or ""

            allocated_batch_codes = []
            inserted_batches = []
            for idx, item in enumerate(prepared_items):
                bcode = item["batch_code"]
                if not bcode:
                    base_b = p_inv_input
                    cand = base_b if (len(prepared_items) == 1 and idx == 0) else f"{base_b}-{idx + 1}"
                    if cand in allocated_batch_codes or conn.execute("SELECT 1 FROM batches WHERE batch_code=? LIMIT 1", (cand,)).fetchone():
                        bcode = self._next_available_invoice_code(conn, "batch", "batch_code", "PINV-", 1001)
                    else:
                        bcode = cand
                elif len(prepared_items) == 1 and not explicit_pinv:
                    bcode, bcode_bumped = self._resolve_or_raise_invoice_conflict_tx(
                        conn,
                        invoice_kind="batch",
                        field="batch_code",
                        value=bcode,
                        prefix="PINV-",
                        start_num=1001,
                        conflict_resolution=conflict_resolution,
                        expected_existing_version=expected_existing_version if not invoice_number else None,
                    )
                    if bumped_ver is None and bcode_bumped is not None:
                        bumped_ver = bcode_bumped
                while bcode in allocated_batch_codes or conn.execute("SELECT 1 FROM batches WHERE batch_code=? LIMIT 1", (bcode,)).fetchone():
                    bcode = self._next_available_invoice_code(conn, "batch", "batch_code", "PINV-", 1001)

                conn.execute(
                    """
                    INSERT INTO batches (
                        batch_code, product_id, supplier_id, buyer_employee_id, invoice_number,
                        purchase_date, initial_qty, sold_qty, returned_qty, remaining_qty,
                        unit_purchase_price, extra_cost_total, upgrade_cost_unit, unit_cost_price,
                        suggested_sell_price, profit_pct, settlement_status, paid_amount,
                        serial_numbers, initial_specs, final_specs, notes, supplier_name_snapshot,
                        colors_json, settlement_subtype, check_due_date, check_status,
                        purchase_invoice_code, payment_type
                    ) VALUES (?, ?, ?, ?, ?, ?, ?, 0, 0, ?, ?, ?, 0, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                    """,
                    (
                        bcode, item["product_id"], supplier_id, buyer_employee_id, invoice_number,
                        purchase_date, item["initial_qty"], item["initial_qty"], item["unit_purchase_price"],
                        item["extra_cost_total"], item["unit_cost_price"], item["suggested_sell_price"], item["profit_pct"],
                        inv_status, 0, item["serial_numbers"], item["initial_specs"], item["initial_specs"],
                        item["notes"], supplier_snapshot, item["color_json"],
                        clean_subtype, clean_chk_due, clean_chk_status,
                        p_inv_input, "cash" if resolved_payment_type == "mixed" else resolved_payment_type,
                    ),
                )
                bid = int(conn.execute("SELECT last_insert_rowid()").fetchone()[0])
                allocated_batch_codes.append(bcode)
                inserted_batches.append({"id": bid, "line_bill": item["line_bill"]})

            first_batch_id = inserted_batches[0]["id"]
            hdr_inv_no = p_inv_input
            first_inst_paid_amt = 0
            if settlement_components is None and installment_plan and (total_invoice_bill - total_paid_val > 0):
                plan_res = self._create_supplier_installment_plan_tx(
                    conn=conn,
                    purchase_invoice_code=p_inv_input,
                    batch_id=first_batch_id,
                    supplier_id=int(supplier_id),
                    total_bill=total_invoice_bill,
                    down_payment=total_paid_val,
                    count=inst_count,
                    start_due_date=inst_start_due,
                    interval_days=inst_interval,
                    notes=str(installment_plan.get("notes") or "").strip(),
                    operator_name=operator_name,
                    cal_type=installment_plan.get("cal_type") or self.cfg.get("calendar_type", "jalali"),
                    first_installment_paid=first_inst_paid,
                    purchase_date=purchase_payment_date,
                )
                first_inst_paid_amt = int(plan_res.get("first_paid_amount") or 0)

            legacy_settled = min(total_invoice_bill, total_paid_val + first_inst_paid_amt) if not allow_excess_credit else (total_paid_val + first_inst_paid_amt)
            ev_res, _norm_comps, eff_ptype_db, eff_subtype_db, eff_chk_due_db, eff_chk_st_db, eff_first_inst_db = self._apply_components_and_bundle_tx(
                conn,
                ref_type="batch",
                primary_ref_id=first_batch_id,
                invoice_number=hdr_inv_no,
                party_id=supplier_id,
                party_name=supplier_snapshot,
                party_phone=supplier_phone,
                total_amount=total_invoice_bill,
                doc_date=purchase_payment_date,
                direction=settlement_domain.DIRECTION_PAYABLE,
                settlement_components=settlement_components,
                legacy_payment_type=resolved_payment_type,
                legacy_settled_paid=legacy_settled,
                legacy_progress_state=inv_status,
                legacy_check_due_date=clean_chk_due,
                legacy_check_status=clean_chk_status,
                legacy_installment_plan=installment_plan,
                legacy_first_inst_paid_amt=first_inst_paid_amt,
                operator_name=operator_name,
                operator_id=operator_id or buyer_employee_id,
                allow_excess_credit=allow_excess_credit,
                eval_time=eval_time,
                notes=str(notes or "").strip(),
                settlement_adjustment=settlement_adjustment,
            )
            final_paid_total = min(ev_res.total_amount, ev_res.settled_paid)
            final_status = ev_res.progress_state

            rem_paid = final_paid_total
            for brow in inserted_batches:
                line_paid = min(brow["line_bill"], rem_paid)
                rem_paid = max(0, rem_paid - line_paid)
                line_status = (
                    final_status if len(inserted_batches) == 1
                    else settlement_domain.normalize_settlement_status_label("", paid_amount=line_paid, total_amount=brow["line_bill"])
                )
                conn.execute(
                    """
                    UPDATE batches
                    SET paid_amount=?, settlement_status=?, settlement_subtype=?,
                        check_due_date=?, check_status=?, payment_type=?
                    WHERE id=?
                    """,
                    (
                        line_paid, line_status, eff_subtype_db, eff_chk_due_db,
                        eff_chk_st_db, eff_ptype_db if eff_ptype_db in ("cash", "check", "installment", "partial") else "cash",
                        brow["id"],
                    ),
                )
                if settlement_components is None and line_paid > 0 and resolved_payment_type != "check":
                    note_txt = (
                        "پیش‌پرداخت / قسط اول خرید اقساطی" if installment_plan
                        else "پرداخت اولیه هنگام ثبت خرید"
                    )
                    conn.execute(
                        """
                        INSERT INTO payments (ref_type, ref_id, amount, payment_date, notes)
                        VALUES ('batch', ?, ?, ?, ?)
                        """,
                        (brow["id"], line_paid, purchase_payment_date, note_txt),
                    )

            self._upsert_invoice_header_tx(
                conn,
                invoice_kind="batch",
                invoice_number=hdr_inv_no,
                party_id=supplier_id,
                party_name=supplier_snapshot,
                party_phone=supplier_phone,
                operator_id=buyer_employee_id,
                total_amount=total_invoice_bill,
                paid_amount=final_paid_total,
                settlement_status=final_status,
                settlement_subtype=eff_subtype_db,
                check_due_date=eff_chk_due_db,
                check_status=eff_chk_st_db,
                first_installment_paid=eff_first_inst_db,
                item_count=len(prepared_items),
                invoice_datetime=purchase_date,
                notes=str(notes or "").strip(),
                operator_name=operator_name,
                forced_version=bumped_ver,
                extra_cost_total=(hdr_extra_cost if extra_cost_total is not None else sum(it["extra_cost_total"] for it in prepared_items)),
                extra_cost_mode=resolved_extra_mode,
            )

            self.log_audit(
                conn,
                "ثبت خرید",
                f"شناسه فاکتور خرید: {p_inv_input} | فاکتور تأمین‌کننده: {invoice_number or '-'} | اقلام: {len(allocated_batch_codes)}",
            )
            if return_invoice_number:
                return hdr_inv_no
            return allocated_batch_codes[0]

        return self.run_write_transaction(_tx)

    def get_purchase_invoice_detail(self, ref_or_batch_id) -> Optional[dict]:
        """Return invoice header + all sibling line items for a purchase invoice or single batch ID."""
        with self.get_connection() as conn:
            row = None
            if isinstance(ref_or_batch_id, int) or str(ref_or_batch_id).strip().isdigit():
                row = conn.execute(
                    "SELECT id, purchase_invoice_code, invoice_number, batch_code FROM batches WHERE id=?",
                    (int(ref_or_batch_id),),
                ).fetchone()
            if not row:
                code = str(ref_or_batch_id or "").strip()
                if not code:
                    return None
                row = conn.execute(
                    "SELECT id, purchase_invoice_code, invoice_number, batch_code FROM batches WHERE purchase_invoice_code=? OR batch_code=? OR invoice_number=? ORDER BY id ASC LIMIT 1",
                    (code, code, code),
                ).fetchone()
            if not row:
                return None
            pinv = str(row["purchase_invoice_code"] or "").strip()
            inv_no = str(row["invoice_number"] or "").strip()
            if pinv:
                items = conn.execute(
                    """
                    SELECT b.*, p.code AS product_code, p.name AS product_name,
                           p.category AS product_category, p.sub_category AS product_sub_category,
                           p.brand AS product_brand, p.model AS product_model,
                           COALESCE(sup.name, b.supplier_name_snapshot) AS supplier_name
                    FROM batches b
                    LEFT JOIN products p ON p.id = b.product_id
                    LEFT JOIN suppliers sup ON sup.id = b.supplier_id
                    WHERE b.purchase_invoice_code=?
                    ORDER BY b.id ASC
                    """,
                    (pinv,),
                ).fetchall()
            elif inv_no:
                items = conn.execute(
                    """
                    SELECT b.*, p.code AS product_code, p.name AS product_name,
                           p.category AS product_category, p.sub_category AS product_sub_category,
                           p.brand AS product_brand, p.model AS product_model,
                           COALESCE(sup.name, b.supplier_name_snapshot) AS supplier_name
                    FROM batches b
                    LEFT JOIN products p ON p.id = b.product_id
                    LEFT JOIN suppliers sup ON sup.id = b.supplier_id
                    WHERE b.invoice_number=?
                    ORDER BY b.id ASC
                    """,
                    (inv_no,),
                ).fetchall()
            else:
                items = conn.execute(
                    """
                    SELECT b.*, p.code AS product_code, p.name AS product_name,
                           p.category AS product_category, p.sub_category AS product_sub_category,
                           p.brand AS product_brand, p.model AS product_model,
                           COALESCE(sup.name, b.supplier_name_snapshot) AS supplier_name
                    FROM batches b
                    LEFT JOIN products p ON p.id = b.product_id
                    LEFT JOIN suppliers sup ON sup.id = b.supplier_id
                    WHERE b.id=?
                    """,
                    (int(row["id"]),),
                ).fetchall()
            if not items:
                return None
            hdr_key = pinv or inv_no or str(items[0]["batch_code"])
            hdr = conn.execute(
                "SELECT * FROM invoice_headers WHERE invoice_kind='batch' AND invoice_number IN (?, ?, ?) ORDER BY id DESC LIMIT 1",
                (hdr_key, inv_no, str(items[0]["batch_code"])),
            ).fetchone()
            item_dicts = [dict(it) for it in items]
            first = item_dicts[0]
            plan = conn.execute(
                "SELECT * FROM supplier_installment_plans WHERE purchase_invoice_code=? OR batch_id=? ORDER BY id DESC LIMIT 1",
                (pinv or hdr_key, int(first["id"])),
            ).fetchone()
            sum_item_extra = sum(int(it.get("extra_cost_total") or 0) for it in item_dicts)
            hdr_extra = int(hdr["extra_cost_total"]) if hdr and hdr["extra_cost_total"] is not None else 0
            if hdr_extra == 0 and sum_item_extra > 0:
                hdr_extra = sum_item_extra
            sum_lines = sum(int(it["unit_purchase_price"]) * int(it["initial_qty"]) for it in item_dicts)
            tot_amt = int(hdr["total_amount"]) if hdr else (sum_lines + max(hdr_extra, sum_item_extra))
            paid_amt = int(hdr["paid_amount"]) if hdr else sum(int(it["paid_amount"] or 0) for it in item_dicts)
            extra_mode = (
                str(hdr["extra_cost_mode"] or "proportional")
                if hdr and "extra_cost_mode" in hdr.keys()
                else ("separate" if hdr_extra > 0 and sum_item_extra == 0 else "proportional")
            )
            bundle = self._get_settlement_bundle_tx(conn, "batch", hdr_key)
            checks_list = [
                dict(r)
                for r in conn.execute(
                    "SELECT * FROM checks WHERE ref_type='batch' AND invoice_number IN (?, ?, ?) ORDER BY id ASC",
                    (hdr_key, inv_no, str(first["batch_code"])),
                ).fetchall()
            ]
            return {
                "purchase_invoice_code": pinv or str(first["batch_code"]),
                "invoice_number": inv_no,
                "supplier_id": first["supplier_id"],
                "supplier_name": first.get("supplier_name") or "",
                "buyer_employee_id": first["buyer_employee_id"],
                "purchase_date": first["purchase_date"],
                "extra_cost_total": hdr_extra,
                "extra_cost_mode": extra_mode,
                "total_amount": tot_amt,
                "paid_amount": paid_amt,
                "settlement_status": str(hdr["settlement_status"] if hdr else first["settlement_status"]),
                "settlement_subtype": str(hdr["settlement_subtype"] if hdr else first.get("settlement_subtype") or ""),
                "payment_type": str(first.get("payment_type") or "cash"),
                "check_due_date": str(hdr["check_due_date"] if hdr else first.get("check_due_date") or ""),
                "check_status": str(hdr["check_status"] if hdr else first.get("check_status") or ""),
                "installment_plan": dict(plan) if plan else None,
                "settlement_bundle": bundle,
                "checks": checks_list,
                "notes": str(hdr["notes"] if hdr else first.get("notes") or ""),
                "row_version": int(hdr["row_version"]) if hdr else int(first.get("row_version") or 1),
                "items": item_dicts,
            }

    def update_purchase_invoice(
        self,
        purchase_invoice_code: str,
        invoice_number: str,
        items,
        *,
        supplier_id=None,
        supplier_name=None,
        buyer_employee_id=None,
        purchase_date="",
        purchase_time="",
        settlement_status=None,
        settlement_subtype="تسویه نقدی",
        paid_amount=0,
        payment_type="cash",
        check_due_date="",
        check_status="pending",
        installment_plan=None,
        settlement_components=None,
        extra_cost_total=0,
        extra_cost_mode="proportional",
        notes="",
        operator_name="",
        operator_id=None,
        allow_excess_credit=False,
        eval_time=None,
        expected_existing_version=None,
        settlement_adjustment=0,
    ) -> str:
        """Atomically update an entire multi-item purchase invoice with OCC."""
        pinv = str(purchase_invoice_code or "").strip()
        if not pinv:
            raise ValueError("شناسه فاکتور خرید برای ویرایش مشخص نشده است.")
        return self.add_purchase_invoice(
            invoice_number,
            items,
            purchase_invoice_code=pinv,
            supplier_id=supplier_id,
            supplier_name=supplier_name,
            buyer_employee_id=buyer_employee_id,
            purchase_date=purchase_date,
            purchase_time=purchase_time,
            settlement_status=settlement_status,
            settlement_subtype=settlement_subtype,
            paid_amount=paid_amount,
            payment_type=payment_type,
            check_due_date=check_due_date,
            check_status=check_status,
            installment_plan=installment_plan,
            settlement_components=settlement_components,
            extra_cost_total=extra_cost_total,
            extra_cost_mode=extra_cost_mode,
            notes=notes,
            operator_name=operator_name,
            operator_id=operator_id,
            allow_excess_credit=allow_excess_credit,
            eval_time=eval_time,
            conflict_resolution="replace",
            expected_existing_version=expected_existing_version,
            enforce_unique_invoice=True,
            return_invoice_number=True,
            settlement_adjustment=settlement_adjustment,
        )

    def recalculate_purchase_extra_cost(
        self,
        purchase_invoice_code: str,
        extra_cost_total: int,
        extra_cost_mode: str = "proportional",
        preserve_margin: bool = True,
        *,
        expected_existing_version=None,
    ) -> dict:
        """Recalculate incidental cost allocation, unit costs, suggested sell prices, and linked sales profits on an existing purchase invoice."""
        self._require_perm_if_acting("batches.edit", "محاسبه مجدد هزینه جانبی خرید")
        pinv = str(purchase_invoice_code or "").strip()
        if not pinv:
            raise ValueError("شناسه فاکتور خرید برای محاسبه مجدد مشخص نشده است.")
        hdr_extra = self._batch_integer(extra_cost_total, "هزینه جانبی فاکتور")
        mode = normalize_extra_cost_mode(extra_cost_mode)

        def _tx(conn):
            if expected_existing_version is not None:
                self._check_invoice_header_version_tx(
                    conn, "batch", pinv, expected_existing_version, "فاکتور خرید"
                )
            rows = conn.execute(
                """SELECT id, supplier_id, initial_qty, unit_purchase_price, upgrade_cost_unit, profit_pct,
                          suggested_sell_price, paid_amount
                   FROM batches
                   WHERE purchase_invoice_code=? OR invoice_number=? OR batch_code=?
                   ORDER BY id ASC""",
                (pinv, pinv, pinv),
            ).fetchall()
            if not rows:
                return {"updated_batches": 0, "updated_sales": 0}
            weights = [int(r["unit_purchase_price"]) * int(r["initial_qty"]) for r in rows]
            qtys = [max(1, int(r["initial_qty"] or 1)) for r in rows]
            shares = allocate_extra_cost(hdr_extra, weights, mode, quantities=qtys)
            base_sum = sum(weights)
            tot_bill = base_sum + hdr_extra
            paid_sum = sum(int(r["paid_amount"] or 0) for r in rows)
            updated_sales = 0
            for r, sh in zip(rows, shares):
                bid = int(r["id"])
                iqty = max(1, int(r["initial_qty"] or 1))
                u_buy = int(r["unit_purchase_price"] or 0)
                upg_u = int(r["upgrade_cost_unit"] or 0)
                e_per_u = round_integer_division(sh, iqty)
                u_cost = self._batch_integer(u_buy + e_per_u + upg_u, "بهای تمام‌شده واحد")
                old_pct = float(r["profit_pct"] or 0.0)
                if preserve_margin:
                    s_sell = self._batch_integer(
                        pricing_domain.round_percentage_amount(u_cost, 100.0 + old_pct),
                        "قیمت فروش پیشنهادی",
                    )
                    new_pct = round(((s_sell - u_cost) / u_cost) * 100, 2) if u_cost > 0 else old_pct
                else:
                    s_sell = int(r["suggested_sell_price"] or 0)
                    new_pct = round(((s_sell - u_cost) / u_cost) * 100, 2) if u_cost > 0 else 0.0
                conn.execute(
                    """UPDATE batches
                       SET extra_cost_total=?, unit_cost_price=?, suggested_sell_price=?, profit_pct=?
                       WHERE id=?""",
                    (sh, u_cost, s_sell, new_pct, bid),
                )
                s_rows = conn.execute(
                    "SELECT id, qty, actual_unit_price FROM sales WHERE batch_id=?",
                    (bid,),
                ).fetchall()
                for sr in s_rows:
                    u_prof = self._sqlite_integer(int(sr["actual_unit_price"]) - u_cost, "سود هر واحد")
                    t_prof = self._sqlite_integer(u_prof * int(sr["qty"]), "سود کل فروش")
                    conn.execute(
                        "UPDATE sales SET unit_cost_price=?, unit_profit=?, total_profit=? WHERE id=?",
                        (u_cost, u_prof, t_prof, int(sr["id"])),
                    )
                    updated_sales += 1
            conn.execute(
                """UPDATE invoice_headers
                   SET extra_cost_total=?, extra_cost_mode=?, total_amount=?, paid_amount=?
                   WHERE invoice_kind='batch' AND invoice_number=?""",
                (hdr_extra, mode, tot_bill, paid_sum, pinv),
            )
            b_exist = conn.execute(
                "SELECT components_json, settled_paid FROM settlement_bundles WHERE ref_type='batch' AND invoice_number=?",
                (pinv,),
            ).fetchone()
            if b_exist:
                try:
                    comps_b = json.loads(b_exist["components_json"] or "[]")
                except Exception:
                    comps_b = []
                ev_b = self._sync_settlement_bundle_tx(
                    conn,
                    ref_type="batch",
                    invoice_number=pinv,
                    direction=settlement_domain.DIRECTION_PAYABLE,
                    total_amount=tot_bill,
                    components=comps_b,
                    settled_paid_override=int(b_exist["settled_paid"] or paid_sum),
                    party_id=rows[0]["supplier_id"],
                    primary_ref_id=int(rows[0]["id"]),
                )
                self._sync_invoice_settlement_cache_tx(
                    conn,
                    "batch",
                    pinv,
                    settled_paid=ev_b.settled_paid,
                    total_amount=tot_bill,
                    progress_state=ev_b.progress_state,
                )
            else:
                st_no_b = settlement_domain.normalize_settlement_status_label("", paid_amount=paid_sum, total_amount=tot_bill)
                conn.execute(
                    "UPDATE invoice_headers SET settlement_status=? WHERE invoice_kind='batch' AND invoice_number=?",
                    (st_no_b, pinv),
                )
                rem_p_no_b = paid_sum
                for r in rows:
                    iq = max(1, int(r["initial_qty"] or 1))
                    row_b = int(r["unit_purchase_price"] or 0) * iq + (0 if mode == "separate" else int(shares[rows.index(r)] or 0))
                    lp = min(row_b, rem_p_no_b)
                    rem_p_no_b = max(0, rem_p_no_b - lp)
                    lst = st_no_b if len(rows) == 1 else settlement_domain.normalize_settlement_status_label("", paid_amount=lp, total_amount=row_b)
                    conn.execute("UPDATE batches SET paid_amount=?, settlement_status=? WHERE id=?", (lp, lst, int(r["id"])))
            self.log_audit(
                conn,
                "محاسبه مجدد هزینه جانبی خرید",
                f"فاکتور: {pinv} | مبلغ هزینه جانبی: {hdr_extra:,} | حالت: {mode}",
            )
            return {"updated_batches": len(rows), "updated_sales": updated_sales}

        return self.run_write_transaction(_tx)

    def update_batch(
        self,
        batch_id,
        supplier_id,
        buyer_employee_id,
        invoice_number,
        purchase_date,
        new_initial_qty,
        unit_purchase_price,
        extra_cost_total,
        suggested_sell_price,
        paid_amount,
        serial_numbers,
        notes,
        settlement_status=None,
        product_id=None,
        initial_specs=None,
        batch_code=None,
        colors=None,
        supplier_name=None,
        purchase_time=None,
        expected_row_version=None,
    ):
        """Update a shipment under a write lock while preserving sold/returned stock."""
        self._require_perm_if_acting("batches.edit", "ویرایش محموله")
        batch_id = self._batch_integer(batch_id, "شناسه محموله", minimum=1)
        supplier_id = self._batch_optional_id(supplier_id, "تأمین‌کننده")
        buyer_employee_id = self._batch_optional_id(
            buyer_employee_id, "مسئول خرید"
        )
        new_initial_qty = self._batch_integer(
            new_initial_qty, "تعداد اولیه محموله", minimum=1
        )
        unit_purchase_price = self._batch_integer(
            unit_purchase_price, "قیمت خرید واحد"
        )
        extra_cost_total = self._batch_integer(
            extra_cost_total, "هزینه جانبی کل"
        )
        suggested_sell_price = self._batch_integer(
            suggested_sell_price, "قیمت فروش پیشنهادی"
        )
        purchase_date = str(purchase_date or "").strip()
        if not purchase_date:
            raise ValueError("تاریخ خرید وارد نشده است.")
        purchase_time_arg = str(purchase_time or "").strip()
        if purchase_time_arg and " " not in purchase_date and "T" not in purchase_date:
            purchase_date = f"{purchase_date} {purchase_time_arg}"
        purchase_date = self._canon_utc(purchase_date)
        purchase_payment_date = self._canon_greg(purchase_date, default_today=True)
        invoice_number = str(invoice_number or "").strip()
        serial_numbers = str(serial_numbers or "").strip()
        notes = str(notes or "").strip()
        batch_code = str(batch_code or "").strip()
        initial_specs = (
            str(initial_specs or "").strip() if initial_specs is not None else None
        )

        def _tx(conn):
            nonlocal supplier_id, suggested_sell_price
            old = self._check_row_version(
                conn, "batches", batch_id, expected_row_version, "محموله"
            )
            if old is None:
                old = conn.execute(
                    """
                    SELECT id, batch_code, purchase_invoice_code, product_id, supplier_id, buyer_employee_id,
                           invoice_number, purchase_date, initial_qty, sold_qty,
                           returned_qty, remaining_qty, unit_purchase_price,
                           extra_cost_total, upgrade_cost_unit, unit_cost_price,
                           suggested_sell_price, profit_pct, paid_amount,
                           settlement_status, serial_numbers, colors_json, initial_specs,
                           final_specs, supplier_name_snapshot, notes, created_at, updated_at, row_version
                    FROM batches WHERE id=?
                    """,
                    (batch_id,),
                ).fetchone()
            if old is None:
                raise ValueError("محموله یافت نشد.")

            new_product_id = (
                self._batch_integer(product_id, "کالا", minimum=1)
                if product_id is not None else int(old["product_id"])
            )
            sold_qty = int(old["sold_qty"] or 0)
            returned_qty = int(old["returned_qty"] or 0)
            if (sold_qty > 0 or returned_qty > 0) and new_product_id != int(old["product_id"]):
                raise ValueError(
                    "کالای محموله‌ای که فروش، مرجوعی یا مصرف در ارتقا داشته است قابل تعویض نیست."
                )
            unavailable_qty = sold_qty + returned_qty
            if new_initial_qty < unavailable_qty:
                raise ValueError(
                    "تعداد اولیه نمی‌تواند کمتر از مجموع تعداد فروخته‌شده و مرجوعی باشد "
                    f"({unavailable_qty} عدد)."
                )
            new_remaining = new_initial_qty - unavailable_qty

            if supplier_id is None and str(supplier_name or "").strip():
                supplier_id = self.get_or_create_supplier(supplier_name, conn=conn)
            supplier_row = conn.execute(
                "SELECT name FROM suppliers WHERE id=?", (supplier_id,)
            ).fetchone() if supplier_id is not None else None
            supplier_snapshot = (
                supplier_row["name"] if supplier_row else old["supplier_name_snapshot"]
            )

            extra_per_unit = round_integer_division(extra_cost_total, new_initial_qty)
            unit_cost_price = self._batch_integer(
                unit_purchase_price + extra_per_unit + int(old["upgrade_cost_unit"] or 0),
                "بهای تمام‌شده واحد",
            )
            suggested_sell_price = int(suggested_sell_price)
            profit_pct = (
                round(((suggested_sell_price - unit_cost_price) / unit_cost_price) * 100, 2)
                if unit_cost_price > 0 else 0.0
            )
            total_bill = self._sqlite_integer(
                unit_purchase_price * new_initial_qty + extra_cost_total, "بهای کل محموله"
            )
            paid_amount_val, status = self._purchase_settlement(total_bill, paid_amount)

            new_colors_json = (
                json.dumps(self._normalize_color_list(colors), ensure_ascii=False)
                if colors is not None else old["colors_json"] or "[]"
            )
            new_purchase_date = purchase_date
            conn.execute(
                """
                UPDATE batches SET
                    batch_code=?, product_id=?, supplier_id=?, buyer_employee_id=?,
                    invoice_number=?, purchase_date=?, initial_qty=?, remaining_qty=?,
                    unit_purchase_price=?, extra_cost_total=?, unit_cost_price=?,
                    suggested_sell_price=?, profit_pct=?, settlement_status=?, paid_amount=?,
                    serial_numbers=?, initial_specs=?, notes=?, supplier_name_snapshot=?,
                    colors_json=?
                WHERE id=?
                """,
                (
                    (batch_code or old["batch_code"]).strip(),
                    new_product_id, supplier_id, buyer_employee_id, invoice_number,
                    new_purchase_date, new_initial_qty, new_remaining, unit_purchase_price,
                    extra_cost_total, unit_cost_price, suggested_sell_price, profit_pct,
                    status, paid_amount_val, serial_numbers,
                    initial_specs if initial_specs is not None else old["initial_specs"],
                    notes, supplier_snapshot, new_colors_json, batch_id,
                ),
            )
            conn.execute(
                "DELETE FROM payments WHERE ref_type='batch' AND ref_id=?",
                (batch_id,),
            )
            if paid_amount_val > 0:
                conn.execute(
                    """
                    INSERT INTO payments
                        (ref_type, ref_id, amount, payment_date, notes)
                    VALUES ('batch', ?, ?, ?,
                            'پرداخت اصلاح‌شده هنگام ویرایش محموله')
                    """,
                    (batch_id, paid_amount_val, purchase_payment_date),
                )
            pinv_k = str(
                (old["purchase_invoice_code"] if "purchase_invoice_code" in old.keys() else "")
                or invoice_number
                or old["batch_code"]
                or ""
            ).strip()
            if pinv_k:
                sib_rows = conn.execute(
                    """SELECT initial_qty, unit_purchase_price, extra_cost_total, paid_amount
                       FROM batches
                       WHERE purchase_invoice_code=? OR invoice_number=? OR batch_code=?""",
                    (pinv_k, pinv_k, pinv_k),
                ).fetchall()
                if sib_rows:
                    hdr_prev = conn.execute(
                        "SELECT extra_cost_total, extra_cost_mode FROM invoice_headers WHERE invoice_kind='batch' AND invoice_number=?",
                        (pinv_k,),
                    ).fetchone()
                    hdr_extra_sum = sum(int(sr["extra_cost_total"] or 0) for sr in sib_rows)
                    if hdr_prev and str(hdr_prev["extra_cost_mode"] or "").strip() == "separate" and hdr_extra_sum == 0:
                        eff_hdr_extra = int(hdr_prev["extra_cost_total"] or 0)
                    else:
                        eff_hdr_extra = hdr_extra_sum
                    hdr_tot = sum(int(sr["unit_purchase_price"] or 0) * int(sr["initial_qty"] or 0) for sr in sib_rows) + eff_hdr_extra
                    hdr_paid = sum(int(sr["paid_amount"] or 0) for sr in sib_rows)
                    hdr_st = settlement_domain.normalize_settlement_status_label("", paid_amount=hdr_paid, total_amount=hdr_tot)
                    conn.execute(
                        """UPDATE invoice_headers
                           SET party_id=?, party_name=?, total_amount=?, extra_cost_total=?,
                               paid_amount=?, settlement_status=?, item_count=?
                           WHERE invoice_kind='batch' AND invoice_number=?""",
                        (supplier_id, supplier_snapshot, hdr_tot, eff_hdr_extra, hdr_paid, hdr_st, len(sib_rows), pinv_k),
                    )
                    b_exist = conn.execute(
                        "SELECT components_json, settled_paid FROM settlement_bundles WHERE ref_type='batch' AND invoice_number=?",
                        (pinv_k,),
                    ).fetchone()
                    if b_exist:
                        try:
                            comps_b = json.loads(b_exist["components_json"] or "[]")
                        except Exception:
                            comps_b = []
                        eff_settled_b = hdr_paid
                        if len(sib_rows) == 1 and comps_b and all(str(c.get("method") or "") == "cash" for c in comps_b):
                            prev_due = str(comps_b[0].get("due_date") or purchase_payment_date)
                            comps_b = [settlement_domain.PaymentComponent(
                                method=settlement_domain.METHOD_CASH,
                                amount=hdr_tot,
                                paid_amount=hdr_paid,
                                due_date="" if hdr_paid > 0 else prev_due,
                                status="settled" if hdr_paid > 0 else "scheduled",
                                is_immediate=(hdr_paid > 0),
                                direction=settlement_domain.DIRECTION_PAYABLE,
                            ).to_dict()]
                        elif len(sib_rows) > 1 and hdr_prev and str(hdr_prev["extra_cost_mode"] or "").strip() == "separate":
                            eff_settled_b = min(hdr_tot, max(hdr_paid, int(b_exist["settled_paid"] or 0)))
                            hdr_st = settlement_domain.normalize_settlement_status_label("", paid_amount=eff_settled_b, total_amount=hdr_tot)
                            conn.execute(
                                "UPDATE invoice_headers SET paid_amount=?, settlement_status=? WHERE invoice_kind='batch' AND invoice_number=?",
                                (eff_settled_b, hdr_st, pinv_k),
                            )
                        self._sync_settlement_bundle_tx(
                            conn,
                            ref_type="batch",
                            invoice_number=pinv_k,
                            direction=settlement_domain.DIRECTION_PAYABLE,
                            total_amount=hdr_tot,
                            components=comps_b,
                            settled_paid_override=eff_settled_b,
                            party_id=supplier_id if supplier_id is not None else old["supplier_id"],
                            primary_ref_id=batch_id,
                        )

            self.log_audit(
                conn, "ویرایش محموله", f"کد محموله: {old['batch_code']}"
            )

        self.run_write_transaction(_tx)

    def delete_batch(self, batch_id, expected_row_version=None):
        """Hard-delete a purchase batch and its dependent records atomically."""
        self._require_perm_if_acting("batches.delete", "حذف محموله")
        batch_id = self._batch_integer(batch_id, "شناسه محموله", minimum=1)
        def _tx(conn):
            if expected_row_version is not None:
                self._check_row_version(conn, "batches", batch_id, expected_row_version, "محموله")
            row = conn.execute(
                "SELECT batch_code FROM batches WHERE id=?", (batch_id,)
            ).fetchone()
            if row is None:
                return
            self._hard_delete_batches(conn, [batch_id])
            self.log_audit(
                conn, "حذف کامل محموله", f"کد محموله: {row['batch_code']}"
            )

        self.run_write_transaction(_tx)


    def _reverse_upgrade_effects(self, conn, upgrade):
        """Reverse one upgrade's stock and target-cost effects inside the caller's transaction."""
        part_batch = conn.execute(
            "SELECT id FROM batches WHERE id=?", (upgrade["part_batch_id"],)
        ).fetchone()
        stock_deducted = int(upgrade["stock_deducted_qty"] or 0)
        if part_batch and stock_deducted > 0:
            conn.execute(
                """UPDATE batches SET sold_qty=MAX(0,sold_qty-?),
                   remaining_qty=remaining_qty+? WHERE id=?""",
                (stock_deducted, stock_deducted, upgrade["part_batch_id"]),
            )

        target = conn.execute(
            """SELECT id, batch_code, product_id, supplier_id, buyer_employee_id, invoice_number,
            purchase_date, initial_qty, sold_qty, returned_qty, remaining_qty,
            unit_purchase_price, extra_cost_total, upgrade_cost_unit, unit_cost_price,
            suggested_sell_price, profit_pct, paid_amount, settlement_status,
            serial_numbers, colors_json, initial_specs, final_specs,
            supplier_name_snapshot, notes, created_at, updated_at FROM batches WHERE id=?""", (upgrade["target_batch_id"],)
        ).fetchone()
        if target:
            added_cost = int(upgrade["added_cost_unit"] or 0)
            deducted_suggested = pricing_domain.round_percentage_amount(
                added_cost, 100.0 + float(target["profit_pct"] or 0)
            )
            conn.execute(
                """UPDATE batches SET
                   upgrade_cost_unit=MAX(0,upgrade_cost_unit-?),
                   unit_cost_price=MAX(0,unit_cost_price-?),
                   suggested_sell_price=MAX(0,suggested_sell_price-?),
                   final_specs=?
                   WHERE id=?""",
                (
                    added_cost,
                    added_cost,
                    deducted_suggested,
                    (upgrade["old_specs"] or target["initial_specs"] or ""),
                    upgrade["target_batch_id"],
                ),
            )

    def upgrade_batch_product(
        self,
        target_batch_id,
        target_qty,
        part_batch_id,
        part_qty_per_unit,
        labor_cost_unit,
        new_specs,
        upgrade_date,
        technician_id,
        serial_number="",
        notes="",
        add_part_cost_to_product=False,
        upgrade_id=None,
        manual_part_description="",
        consume_stock=True,
        expected_row_version=None,
    ):
        self._require_perm_if_acting("upgrades.edit" if upgrade_id is not None else "upgrades.create", "ارتقای کالا")
        target_qty = self._batch_integer(target_qty, "تعداد کالای هدف", minimum=1)
        part_qty_per_unit = self._batch_integer(part_qty_per_unit, "تعداد قطعه برای هر واحد", minimum=1)
        part_qty_total = self._batch_integer(
            target_qty * part_qty_per_unit, "تعداد قطعه مصرفی کل", minimum=1
        )
        labor_cost_unit = self._batch_integer(labor_cost_unit, "اجرت ارتقا")
        if target_qty <= 0 or part_qty_per_unit <= 0:
            raise ValueError("تعداد کالای هدف و تعداد قطعه مصرفی باید بیشتر از صفر باشند.")
        if labor_cost_unit < 0:
            raise ValueError("اجرت ارتقا نمی‌تواند منفی باشد.")
        if part_batch_id is not None and int(target_batch_id) == int(part_batch_id):
            raise ValueError("محموله کالای هدف و محموله قطعه مصرفی باید متفاوت باشند.")
        manual_part_description = str(manual_part_description or "").strip()
        if part_batch_id is None and not manual_part_description:
            raise ValueError("محموله قطعه یا شرح دستی قطعه مصرفی را مشخص کنید.")

        def _tx(conn):
            previous_upgrade = None
            if upgrade_id is not None:
                self._check_row_version(conn, "upgrades", upgrade_id, expected_row_version, "ارتقا")
                previous_upgrade = conn.execute(
                    """SELECT id, target_batch_id, part_batch_id, technician_id, target_qty,
            part_qty_used, stock_deducted_qty, part_unit_cost, labor_cost_unit,
            added_cost_unit, upgrade_date, serial_number, manual_part_description,
            old_specs, new_specs, notes, created_at, updated_at FROM upgrades WHERE id=?""", (upgrade_id,)
                ).fetchone()
                if not previous_upgrade:
                    raise ValueError("رکورد ارتقای انتخاب‌شده یافت نشد.")
                latest = conn.execute(
                    "SELECT id FROM upgrades WHERE target_batch_id=? ORDER BY updated_at DESC, id DESC LIMIT 1",
                    (previous_upgrade["target_batch_id"],),
                ).fetchone()
                if not latest or int(latest["id"]) != int(upgrade_id):
                    raise ValueError(
                        "برای حفظ زنجیره محاسبه بهای تمام‌شده، فقط آخرین ارتقای هر محموله قابل ویرایش است."
                    )
                self._reverse_upgrade_effects(conn, previous_upgrade)

            target_b = conn.execute(
                """SELECT id, batch_code, product_id, supplier_id, buyer_employee_id, invoice_number,
            purchase_date, initial_qty, sold_qty, returned_qty, remaining_qty,
            unit_purchase_price, extra_cost_total, upgrade_cost_unit, unit_cost_price,
            suggested_sell_price, profit_pct, paid_amount, settlement_status,
            serial_numbers, colors_json, initial_specs, final_specs,
            supplier_name_snapshot, notes, created_at, updated_at FROM batches WHERE id=?""", (target_batch_id,)
            ).fetchone()
            part_b = (
                conn.execute("""SELECT id, batch_code, product_id, supplier_id, buyer_employee_id, invoice_number,
            purchase_date, initial_qty, sold_qty, returned_qty, remaining_qty,
            unit_purchase_price, extra_cost_total, upgrade_cost_unit, unit_cost_price,
            suggested_sell_price, profit_pct, paid_amount, settlement_status,
            serial_numbers, colors_json, initial_specs, final_specs,
            supplier_name_snapshot, notes, created_at, updated_at FROM batches WHERE id=?""", (part_batch_id,)).fetchone()
                if part_batch_id is not None else None
            )
            if not target_b or (part_batch_id is not None and not part_b):
                raise ValueError("محموله هدف یا محموله قطعه یافت نشد.")
            # Only the consumed component's availability controls stock deduction.
            # The target device is not consumed by an upgrade.
            part_has_stock = bool(part_b) and int(part_b["remaining_qty"]) >= part_qty_total
            if part_b and consume_stock and not part_has_stock:
                raise ValueError(
                    "موجودی قطعه کافی نیست؛ برای ادامه بدون کسر موجودی، تأیید کاربر لازم است."
                )
            # UI passes consume_stock=False only after the user approves the warning.
            stock_deducted_qty = (
                part_qty_total if part_b and consume_stock and part_has_stock else 0
            )
            if stock_deducted_qty:
                conn.execute(
                    """UPDATE batches SET sold_qty=sold_qty+?, remaining_qty=remaining_qty-?
                       WHERE id=? AND remaining_qty>=?""",
                    (stock_deducted_qty, stock_deducted_qty, part_batch_id, stock_deducted_qty),
                )
                if conn.execute("SELECT changes()").fetchone()[0] != 1:
                    raise ValueError("موجودی قطعه در حین ثبت تغییر کرده است؛ دوباره تلاش کنید.")

            part_unit_cost = int(part_b["unit_cost_price"]) if part_b else 0
            part_cost_share = self._sqlite_integer(
                part_unit_cost * part_qty_per_unit if add_part_cost_to_product and part_b else 0,
                "هزینه قطعات ارتقا",
            )
            added_cost_per_unit = self._batch_integer(
                part_cost_share + labor_cost_unit, "هزینه ارتقا برای هر واحد"
            )
            new_upgrade_cost = self._batch_integer(
                int(target_b["upgrade_cost_unit"]) + added_cost_per_unit, "هزینه کل ارتقا"
            )
            new_unit_cost, new_suggested = pricing_domain.compute_upgrade_pricing(
                int(target_b["unit_cost_price"]),
                added_cost_per_unit,
                float(target_b["profit_pct"] or 0),
            )
            new_unit_cost = self._batch_integer(new_unit_cost, "بهای تمام‌شده جدید")
            new_suggested = self._batch_integer(new_suggested, "قیمت پیشنهادی جدید")

            conn.execute(
                """UPDATE batches SET upgrade_cost_unit=?, unit_cost_price=?,
                   suggested_sell_price=?, final_specs=? WHERE id=?""",
                (new_upgrade_cost, new_unit_cost, new_suggested, new_specs, target_batch_id),
            )

            upgrade_date_canon = self._canon_greg(upgrade_date, conn=conn, default_today=True)
            values = (
                target_batch_id,
                target_qty,
                part_batch_id,
                part_qty_total,
                part_unit_cost,
                labor_cost_unit,
                added_cost_per_unit,
                target_b["final_specs"] or target_b["initial_specs"] or "",
                new_specs,
                upgrade_date_canon,
                technician_id,
                serial_number,
                notes,
                manual_part_description,
                stock_deducted_qty,
            )
            if upgrade_id is None:
                conn.execute(
                    """INSERT INTO upgrades (
                       target_batch_id, target_qty, part_batch_id, part_qty_used,
                       part_unit_cost, labor_cost_unit, added_cost_unit, old_specs, new_specs,
                       upgrade_date, technician_id, serial_number, notes,
                       manual_part_description, stock_deducted_qty
                       ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)""",
                    values,
                )
            else:
                conn.execute(
                    """UPDATE upgrades SET target_batch_id=?, target_qty=?, part_batch_id=?,
                       part_qty_used=?, part_unit_cost=?, labor_cost_unit=?, added_cost_unit=?,
                       old_specs=?, new_specs=?, upgrade_date=?, technician_id=?, serial_number=?, notes=?,
                       manual_part_description=?, stock_deducted_qty=?
                       WHERE id=?""",
                    values + (upgrade_id,),
                )

            part_label = (
                part_b["batch_code"] if part_b
                else manual_part_description or "قطعه با شرح دستی"
            )
            self.log_audit(
                conn,
                "ویرایش ارتقای کالا" if upgrade_id is not None else "ثبت ارتقای کالا",
                (
                    f"محموله هدف: {target_b['batch_code']} با قطعه {part_label}؛ "
                    f"کسر موجودی: {stock_deducted_qty} عدد"
                    if stock_deducted_qty
                    else f"محموله هدف: {target_b['batch_code']} با قطعه {part_label}؛ بدون کسر موجودی"
                ),
            )

        self.run_write_transaction(_tx)

    def revert_upgrade(self, upgrade_id: int, expected_row_version=None):
        """Delete an upgrade and reverse its stock and cost effects atomically."""
        self._require_perm_if_acting("upgrades.delete", "حذف ارتقای کالا")
        def _tx(conn):
            if expected_row_version is not None:
                self._check_row_version(conn, "upgrades", upgrade_id, expected_row_version, "ارتقا")
            upgrade = conn.execute(
                """SELECT id, target_batch_id, part_batch_id, technician_id, target_qty,
            part_qty_used, stock_deducted_qty, part_unit_cost, labor_cost_unit,
            added_cost_unit, upgrade_date, serial_number, manual_part_description,
            old_specs, new_specs, notes, created_at, updated_at FROM upgrades WHERE id=?""", (upgrade_id,)
            ).fetchone()
            if not upgrade:
                raise ValueError("رکورد ارتقا یافت نشد.")
            latest = conn.execute(
                "SELECT id FROM upgrades WHERE target_batch_id=? ORDER BY updated_at DESC, id DESC LIMIT 1",
                (upgrade["target_batch_id"],),
            ).fetchone()
            if not latest or int(latest["id"]) != int(upgrade_id):
                raise ValueError(
                    "برای جلوگیری از برهم خوردن سوابق ارتقا، ابتدا ارتقاهای جدیدتر همین محموله را حذف کنید."
                )
            self._reverse_upgrade_effects(conn, upgrade)
            conn.execute("DELETE FROM upgrades WHERE id=?", (upgrade_id,))
            self.log_audit(conn, "حذف کامل ارتقای کالا", f"شناسه ارتقا: {upgrade_id}")

        self.run_write_transaction(_tx)


    def add_sale(
        self,
        invoice_number,
        product_id,
        batch_id,
        seller_employee_id,
        customer_name,
        qty,
        suggested_unit_price,
        actual_unit_price,
        paid_amount,
        sale_datetime,
        warranty_company="",
        warranty_start="",
        warranty_months=0,
        warranty_end="",
        serial_number="",
        notes="",
        settlement_status=None,
        warranty_days=None,
        specifications="",
        colors=None,
        customer_phone="",
        expected_batch_row_version=None,
        customer_id=None,
        payment_type="cash",
        installment_plan=None,
        operator_name="",
        settlement_subtype="",
        check_due_date="",
        check_status="pending",
        conflict_resolution=None,
        expected_existing_version=None,
        enforce_unique_invoice=False,
    ):
        return self.add_sale_invoice(
            invoice_number,
            [
                {
                    "product_id": product_id,
                    "batch_id": batch_id,
                    "qty": qty,
                    "suggested_unit_price": suggested_unit_price,
                    "actual_unit_price": actual_unit_price,
                    "serial_number": serial_number,
                    "specifications": specifications,
                    "colors": colors,
                    "warranty_company": warranty_company,
                    "warranty_start": warranty_start,
                    "warranty_months": warranty_months,
                    "warranty_days": warranty_days,
                    "warranty_end": warranty_end,
                    "expected_batch_row_version": expected_batch_row_version,
                    "notes": notes,
                }
            ],
            seller_employee_id=seller_employee_id,
            customer_name=customer_name,
            customer_phone=customer_phone,
            customer_id=customer_id,
            sale_datetime=sale_datetime,
            settlement_status=settlement_status,
            settlement_subtype=settlement_subtype,
            paid_amount=paid_amount,
            payment_type=payment_type,
            check_due_date=check_due_date,
            check_status=check_status,
            installment_plan=installment_plan,
            notes=notes,
            operator_name=operator_name,
            conflict_resolution=conflict_resolution,
            expected_existing_version=expected_existing_version,
            enforce_unique_invoice=enforce_unique_invoice,
        )

    def add_sale_invoice(
        self,
        invoice_number,
        items,
        *,
        seller_employee_id=None,
        customer_name="",
        customer_phone="",
        customer_id=None,
        sale_datetime="",
        settlement_status=None,
        settlement_subtype="",
        paid_amount=0,
        payment_type="cash",
        check_due_date="",
        check_status="pending",
        installment_plan=None,
        settlement_components=None,
        extra_cost_total=0,
        extra_cost_mode="proportional",
        notes="",
        operator_name="",
        operator_id=None,
        allow_excess_credit=False,
        eval_time=None,
        conflict_resolution=None,
        expected_existing_version=None,
        enforce_unique_invoice=True,
        settlement_adjustment=0,
    ):
        """Atomically record a 1-item or multi-item sale invoice, checks, and installment plan."""
        if str(conflict_resolution or "").strip().lower() == "replace":
            self._require_perm_if_acting("sales.edit", "ویرایش فاکتور فروش")
        else:
            self._require_perm_if_acting("sales.create", "ثبت فروش")
        if not items or not isinstance(items, (list, tuple)):
            raise ValueError("حداقل یک قلم کالا برای ثبت فاکتور فروش لازم است.")
        invoice_number = str(invoice_number or "").strip()
        customer_name = str(customer_name or "").strip()
        customer_phone = str(customer_phone or "").strip()
        notes = str(notes or "").strip()
        sale_datetime = self._canon_utc(sale_datetime)
        clean_subtype = str(settlement_subtype or "").strip()
        resolved_payment_type = str(payment_type or "cash").strip().lower()
        if settlement_components is not None:
            comp_methods = {str(c.get("method") or "cash").strip().lower() for c in settlement_components if isinstance(c, dict) and int(c.get("amount") or 0) > 0}
            if len(comp_methods) == 1:
                resolved_payment_type = next(iter(comp_methods))
            elif len(comp_methods) > 1:
                resolved_payment_type = "mixed"
        elif clean_subtype == "تسویه چکی" and not installment_plan:
            resolved_payment_type = "check"
        elif resolved_payment_type not in ("cash", "check", "installment", "partial"):
            resolved_payment_type = "cash"
        clean_chk_due = self._canon_greg(check_due_date) if resolved_payment_type == "check" else ""
        clean_chk_status = (
            settlement_domain.normalize_check_status_code(check_status)
            if resolved_payment_type == "check" else ""
        )
        if settlement_components is None and resolved_payment_type == "check" and not clean_chk_due:
            raise ValueError("برای تسویه چکی، تاریخ سررسید چک باید مشخص شود.")

        first_inst_paid = False
        if settlement_components is None and installment_plan:
            resolved_payment_type = "installment"
            down_p = self._batch_integer(
                installment_plan.get("down_payment", paid_amount),
                "پیش‌پرداخت",
            )
            inst_count = self._batch_integer(
                installment_plan.get("count", 4),
                "تعداد اقساط",
                minimum=1,
            )
            inst_interval = self._batch_integer(
                installment_plan.get("interval_days", 30),
                "فاصله اقساط (روز)",
                minimum=1,
            )
            inst_start_due = self._canon_greg(
                str(installment_plan.get("start_due_date") or self._canon_greg(sale_datetime, default_today=True)),
                default_today=True,
            )
            if not inst_start_due:
                raise ValueError("تاریخ سررسید قسط اول مشخص نشده است.")
            first_inst_paid = bool(installment_plan.get("first_installment_paid", False))
            paid_amount = down_p
        else:
            paid_amount = self._batch_integer(paid_amount, "مبلغ دریافتی")

        resolved_extra_mode = normalize_extra_cost_mode(extra_cost_mode)
        hdr_extra_cost = self._batch_integer(extra_cost_total, "هزینه جانبی کل")
        prepared_lines = []
        total_invoice_amount = 0
        for raw in items:
            q = self._batch_integer(raw.get("qty"), "تعداد فروش", minimum=1)
            pid = self._batch_integer(raw.get("product_id"), "کالا", minimum=1)
            bid = self._batch_integer(raw.get("batch_id"), "محموله", minimum=1)
            sug_u = self._batch_integer(raw.get("suggested_unit_price"), "قیمت پیشنهادی واحد")
            act_u = self._batch_integer(raw.get("actual_unit_price"), "قیمت فروش واحد")
            var_choice = str(raw.get("variance_choice") or "").strip()
            line_lp = pricing_domain.compute_line_pricing(
                sug_u, act_u, q, variance_choice=var_choice, context=pricing_domain.CONTEXT_CUSTOMER
            )
            line_total = self._batch_integer(line_lp["line_total"], "مبلغ کل ردیف")
            item_extra = (
                0
                if hdr_extra_cost > 0
                else self._batch_integer(
                    raw.get("item_extra_cost", raw.get("extra_cost_share", 0)),
                    "هزینه جانبی ردیف",
                )
            )
            total_invoice_amount = self._batch_integer(total_invoice_amount + line_total + item_extra, "مبلغ کل فاکتور")
            prepared_lines.append({
                "product_id": pid,
                "batch_id": bid,
                "qty": q,
                "suggested_unit_price": sug_u,
                "actual_unit_price": act_u,
                "line_total": line_total,
                "variance_choice": var_choice,
                "item_extra_cost": item_extra,
                "serial_number": str(raw.get("serial_number") or "").strip(),
                "specifications": str(raw.get("specifications") or ""),
                "colors": raw.get("colors"),
                "warranty_company": str(raw.get("warranty_company") or "").strip(),
                "warranty_start": self._canon_greg(raw.get("warranty_start")),
                "warranty_months": self._batch_integer(raw.get("warranty_months") or 0, "ماه گارانتی"),
                "warranty_days": raw.get("warranty_days"),
                "warranty_end": self._canon_greg(raw.get("warranty_end")),
                "expected_batch_row_version": raw.get("expected_batch_row_version"),
                "notes": str(raw.get("notes") or notes or "").strip(),
            })
        extra_shares = allocate_extra_cost(
            hdr_extra_cost,
            [ln["line_total"] for ln in prepared_lines],
            resolved_extra_mode,
            quantities=[ln["qty"] for ln in prepared_lines],
        )
        for ln, eshare in zip(prepared_lines, extra_shares):
            ln["extra_cost_share"] = int(ln.get("item_extra_cost") or 0) + eshare
        total_item_extras = sum(int(ln.get("item_extra_cost") or 0) for ln in prepared_lines)
        if hdr_extra_cost > 0:
            total_invoice_amount = self._batch_integer(
                total_invoice_amount + hdr_extra_cost,
                "جمع کل فاکتور فروش با هزینه جانبی",
            )
        hdr_extra_for_db = hdr_extra_cost if hdr_extra_cost > 0 else total_item_extras

        def _tx(conn):
            return self._insert_sale_invoice_tx(
                conn,
                invoice_number=invoice_number,
                prepared_lines=prepared_lines,
                total_invoice_amount=total_invoice_amount,
                seller_employee_id=seller_employee_id,
                customer_name=customer_name,
                customer_phone=customer_phone,
                customer_id=customer_id,
                sale_datetime=sale_datetime,
                settlement_status=settlement_status,
                clean_subtype=clean_subtype,
                paid_amount=paid_amount,
                resolved_payment_type=resolved_payment_type,
                clean_chk_due=clean_chk_due,
                clean_chk_status=clean_chk_status,
                installment_plan=installment_plan,
                inst_count=inst_count if (settlement_components is None and installment_plan) else 0,
                inst_interval=inst_interval if (settlement_components is None and installment_plan) else 30,
                inst_start_due=inst_start_due if (settlement_components is None and installment_plan) else "",
                first_inst_paid=first_inst_paid,
                settlement_components=settlement_components,
                extra_cost_total=hdr_extra_for_db,
                extra_cost_mode=resolved_extra_mode,
                notes=notes,
                operator_name=operator_name,
                operator_id=operator_id,
                allow_excess_credit=allow_excess_credit,
                eval_time=eval_time,
                conflict_resolution=conflict_resolution,
                expected_existing_version=expected_existing_version,
                enforce_unique_invoice=enforce_unique_invoice,
                settlement_adjustment=settlement_adjustment,
            )

        return self.run_write_transaction(_tx)

    def _insert_sale_invoice_tx(
        self,
        conn,
        *,
        invoice_number: str,
        prepared_lines: list,
        total_invoice_amount: int,
        seller_employee_id=None,
        customer_name: str = "",
        customer_phone: str = "",
        customer_id=None,
        sale_datetime: str = "",
        settlement_status=None,
        clean_subtype: str = "",
        paid_amount: int = 0,
        resolved_payment_type: str = "cash",
        clean_chk_due: str = "",
        clean_chk_status: str = "",
        installment_plan=None,
        inst_count: int = 0,
        inst_interval: int = 30,
        inst_start_due: str = "",
        first_inst_paid: bool = False,
        settlement_components=None,
        extra_cost_total: int = 0,
        extra_cost_mode: str = "proportional",
        notes: str = "",
        operator_name: str = "",
        operator_id=None,
        allow_excess_credit: bool = False,
        eval_time=None,
        conflict_resolution=None,
        expected_existing_version=None,
        enforce_unique_invoice: bool = True,
        settlement_adjustment: int = 0,
    ) -> str:
        """Execute transactional sale invoice creation inside the caller's write lock."""
        bumped_ver = None
        if not invoice_number:
            invoice_number = self._next_available_invoice_code(conn, "sale", "invoice_number", "INV-", 1001)
        elif enforce_unique_invoice or conflict_resolution:
            invoice_number, bumped_ver = self._resolve_or_raise_invoice_conflict_tx(
                conn,
                invoice_kind="sale",
                field="invoice_number",
                value=invoice_number,
                prefix="INV-",
                start_num=1001,
                conflict_resolution=conflict_resolution,
                expected_existing_version=expected_existing_version,
            )

        req_status = normalize_settlement_status_label(settlement_status) if settlement_status is not None else None
        has_inst_comp = bool(
            settlement_components
            and any(isinstance(c, dict) and str(c.get("method") or "").strip().lower() == "installment" and int(c.get("amount") or 0) > 0 for c in settlement_components)
        )
        has_chk_comp = bool(
            settlement_components
            and any(isinstance(c, dict) and str(c.get("method") or "").strip().lower() == "check" and int(c.get("amount") or 0) > 0 for c in settlement_components)
        )
        if installment_plan or has_inst_comp:
            if settlement_components is None:
                if paid_amount > total_invoice_amount:
                    raise ValueError("پیش‌پرداخت نمی‌تواند بیشتر از مبلغ کل فاکتور باشد.")
                financed_amount = total_invoice_amount - paid_amount
                if financed_amount <= 0 and req_status != settlement_domain.PROGRESS_SETTLED:
                    raise ValueError("برای فروش اقساطی باید مبلغی پس از پیش‌پرداخت باقی بماند.")
            if customer_id is None and customer_name:
                customer_id = self.get_or_create_customer(
                    customer_name,
                    phone=customer_phone,
                    conn=conn,
                    operator_name=operator_name,
                )
            if customer_id is None:
                raise ValueError("برای فروش اقساطی، انتخاب یا ثبت نام مشتری الزامی است.")
        elif customer_id is None and customer_name and customer_name != "مشتری حضوری":
            row_cust = conn.execute(
                "SELECT id FROM customers WHERE name=? AND (?='' OR phone=?) ORDER BY id DESC LIMIT 1",
                (customer_name, customer_phone, customer_phone),
            ).fetchone()
            if row_cust:
                customer_id = int(row_cust["id"])
            elif resolved_payment_type == "check" or has_chk_comp:
                customer_id = self.get_or_create_customer(
                    customer_name,
                    phone=customer_phone,
                    conn=conn,
                    operator_name=operator_name,
                )

        if settlement_components is not None:
            inv_paid_initial = 0
            inv_status = settlement_domain.PROGRESS_UNSETTLED
        elif installment_plan:
            inv_paid_initial = paid_amount
            inv_status = (
                settlement_domain.PROGRESS_SETTLED if paid_amount >= total_invoice_amount
                else (settlement_domain.PROGRESS_PARTIAL if paid_amount > 0 else settlement_domain.PROGRESS_UNSETTLED)
            )
        elif resolved_payment_type == "check":
            if clean_chk_status == "cleared":
                inv_paid_initial = total_invoice_amount
                inv_status = settlement_domain.PROGRESS_SETTLED
            else:
                inv_paid_initial = 0
                inv_status = settlement_domain.PROGRESS_UNSETTLED
        elif req_status == settlement_domain.PROGRESS_SETTLED:
            inv_status = settlement_domain.PROGRESS_SETTLED
            inv_paid_initial = (
                paid_amount
                if (paid_amount is not None and int(paid_amount) > 0)
                else total_invoice_amount
            )
        elif req_status == settlement_domain.PROGRESS_UNSETTLED:
            inv_status = settlement_domain.PROGRESS_UNSETTLED
            inv_paid_initial = 0
        elif req_status == settlement_domain.PROGRESS_PARTIAL:
            inv_status = settlement_domain.PROGRESS_PARTIAL
            inv_paid_initial = min(total_invoice_amount, paid_amount)
        else:
            if paid_amount >= total_invoice_amount:
                inv_status = settlement_domain.PROGRESS_SETTLED
                inv_paid_initial = total_invoice_amount
            elif paid_amount == 0:
                inv_status = settlement_domain.PROGRESS_UNSETTLED
                inv_paid_initial = 0
            else:
                inv_status = settlement_domain.PROGRESS_PARTIAL
                inv_paid_initial = paid_amount
        if resolved_payment_type == "partial":
            resolved_payment_type = "cash"
        clean_subtype = resolve_detailed_settlement_subtype(
            resolved_payment_type, inv_status, clean_subtype, is_purchase=False
        )

        resolved_extra_mode = normalize_extra_cost_mode(extra_cost_mode)
        line_extra_shares = allocate_extra_cost(
            int(extra_cost_total or 0),
            [ln["line_total"] for ln in prepared_lines],
            resolved_extra_mode,
            quantities=[ln["qty"] for ln in prepared_lines],
        )
        cur = conn.cursor()
        inserted_sales = []
        for ln_idx, line in enumerate(prepared_lines):
            batch = conn.execute(
                """SELECT id, batch_code, product_id, remaining_qty, unit_cost_price,
                          colors_json, row_version FROM batches WHERE id=?""",
                (line["batch_id"],),
            ).fetchone()
            if not batch:
                raise ValueError("محموله انتخاب شده وجود ندارد.")
            live_rv = int(batch["row_version"] if "row_version" in batch.keys() else 1)
            exp_rv = line["expected_batch_row_version"]
            q = line["qty"]
            if batch["remaining_qty"] < q:
                concurrent_flag = exp_rv is not None and live_rv != int(exp_rv)
                raise InsufficientStockError(
                    available_qty=batch["remaining_qty"],
                    requested_qty=q,
                    batch_code=batch["batch_code"],
                    concurrent_modified=concurrent_flag,
                    message=(
                        f"موجودی محموله «{batch['batch_code']}» به دلیل ثبت فروش هم‌زمان کافی نیست! موجودی قابل فروش: {batch['remaining_qty']} عدد"
                        if concurrent_flag
                        else f"موجودی محموله کافی نیست! موجودی قابل فروش: {batch['remaining_qty']} عدد"
                    ),
                )
            if exp_rv is not None and live_rv != int(exp_rv):
                raise ConcurrencyConflictError(
                    "batch_sale",
                    line["batch_id"],
                    int(exp_rv),
                    live_rv,
                    dict(batch),
                    f"در فاصله انتخاب محموله تا ثبت فاکتور، فروش یا تغییری در محموله «{batch['batch_code']}» ثبت شده است. موجودی فعلی: {batch['remaining_qty']} عدد.",
                )
            normalized_colors = self._normalize_color_list(line["colors"])
            if normalized_colors is not None:
                if len(normalized_colors) > q:
                    raise ValueError("تعداد رنگ‌های انتخاب‌شده نمی‌تواند از تعداد فروش بیشتر باشد.")
                try:
                    batch_colors = json.loads(batch["colors_json"] or "[]")
                except (TypeError, ValueError, json.JSONDecodeError):
                    batch_colors = []
                unavailable = [value for value in normalized_colors if value not in batch_colors]
                if unavailable:
                    raise ValueError("یکی از رنگ‌های انتخاب‌شده در این محموله ثبت نشده است.")

            unit_cost_price = self._batch_integer(batch["unit_cost_price"], "بهای تمام‌شده واحد")
            sug_u = line["suggested_unit_price"]
            act_u = line["actual_unit_price"]
            lp = pricing_domain.compute_line_pricing(
                sug_u,
                act_u,
                q,
                unit_cost_price,
                variance_choice=str(line.get("variance_choice") or ""),
                context=pricing_domain.CONTEXT_CUSTOMER,
            )
            unit_discount = int(lp["unit_discount"])
            price_markup_unit = int(lp["unit_markup"])
            total_discount = self._batch_integer(int(lp["total_discount"]), "تخفیف کل فروش")
            unit_profit = self._sqlite_integer(int(lp["unit_profit"]), "سود هر واحد")
            total_profit = self._sqlite_integer(int(lp["total_profit"]), "سود کل فروش")

            cur.execute(
                """
                INSERT INTO sales (
                    invoice_number, product_id, batch_id, serial_number, seller_employee_id, customer_name,
                    customer_phone, qty, suggested_unit_price, actual_unit_price, unit_cost_price,
                    unit_discount, total_discount, price_Markup_unit, unit_profit, total_profit,
                    total_amount, paid_amount, settlement_status, sale_datetime,
                    warranty_company, warranty_start, warranty_months, warranty_days, warranty_end,
                    specifications, colors_json, notes, customer_id, payment_type,
                    settlement_subtype, check_due_date, check_status, extra_cost_share
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    invoice_number, line["product_id"], line["batch_id"], line["serial_number"],
                    seller_employee_id, customer_name, customer_phone, q, sug_u, act_u, unit_cost_price,
                    unit_discount, total_discount, price_markup_unit, unit_profit, total_profit,
                    line["line_total"], 0, inv_status, sale_datetime,
                    line["warranty_company"], line["warranty_start"],
                    int(line["warranty_months"]),
                    int(line["warranty_days"] if line["warranty_days"] is not None else int(line["warranty_months"] or 0) * 30),
                    line["warranty_end"], line["specifications"],
                    json.dumps(normalized_colors or [], ensure_ascii=False),
                    line["notes"],
                    int(customer_id) if customer_id is not None else None,
                    "cash" if resolved_payment_type == "mixed" else resolved_payment_type,
                    clean_subtype, clean_chk_due, clean_chk_status,
                    int(line.get("extra_cost_share") if line.get("extra_cost_share") is not None else line_extra_shares[ln_idx]),
                ),
            )
            sid = int(cur.lastrowid)
            stock_update = conn.execute(
                "UPDATE batches SET sold_qty=sold_qty+?, remaining_qty=remaining_qty-? WHERE id=? AND remaining_qty>=?",
                (q, q, line["batch_id"], q),
            )
            if stock_update.rowcount != 1:
                raise ValueError("موجودی محموله برای ثبت این تعداد کافی نیست.")
            inserted_sales.append({"id": sid, "line_total": line["line_total"], "total_profit": total_profit})

        first_sale_id = inserted_sales[0]["id"]
        first_inst_paid_amt = 0
        sale_d_only = self._canon_greg(sale_datetime, conn=conn, default_today=True)
        if settlement_components is None and installment_plan and (total_invoice_amount - inv_paid_initial > 0):
            plan_res = self._create_installment_plan_tx(
                conn=conn,
                sale_id=first_sale_id,
                customer_id=int(customer_id),
                total_bill=total_invoice_amount,
                down_payment=inv_paid_initial,
                count=inst_count,
                start_due_date=inst_start_due,
                interval_days=inst_interval,
                notes=str(installment_plan.get("notes") or "").strip(),
                operator_name=operator_name,
                cal_type=installment_plan.get("cal_type") or self.cfg.get("calendar_type", "jalali"),
                first_installment_paid=first_inst_paid,
                sale_date=sale_d_only,
            )
            first_inst_paid_amt = int(plan_res.get("first_paid_amount") or 0)

        legacy_settled = min(total_invoice_amount, inv_paid_initial + first_inst_paid_amt) if not allow_excess_credit else (inv_paid_initial + first_inst_paid_amt)
        has_per_item_settlement = (
            settlement_components is None
            and not installment_plan
            and any(bool(ln.get("_per_item_settlement")) for ln in prepared_lines)
        )
        if has_per_item_settlement:
            final_paid_total = 0
            for srow, line in zip(inserted_sales, prepared_lines):
                l_tot = int(srow["line_total"])
                l_pt = str(line.get("payment_type") or resolved_payment_type or "cash").strip().lower()
                l_chk_st = settlement_domain.normalize_check_status_code(line.get("check_status")) if l_pt == "check" else ""
                l_st = normalize_settlement_status_label(str(line.get("settlement_status") or inv_status or settlement_domain.PROGRESS_SETTLED))
                if l_pt == "check" and l_chk_st != "cleared":
                    l_st = settlement_domain.PROGRESS_UNSETTLED
                    l_paid = 0
                elif l_st == settlement_domain.PROGRESS_SETTLED:
                    l_paid = l_tot if line.get("paid_amount") is None else max(0, int(line.get("paid_amount") or 0))
                elif l_st == settlement_domain.PROGRESS_UNSETTLED:
                    l_paid = 0
                    if l_pt == "cash":
                        l_pt = "partial"
                else:
                    l_paid = min(l_tot, max(0, int(line.get("paid_amount") or 0)))
                    l_st = normalize_settlement_status_label(l_st, l_pt, l_paid, l_tot)
                    if l_st != settlement_domain.PROGRESS_SETTLED and l_pt == "cash":
                        l_pt = "partial"
                l_sub = resolve_detailed_settlement_subtype(
                    l_pt, l_st, str(line.get("settlement_subtype") or clean_subtype), is_purchase=False
                )
                l_chk_due = str(line.get("check_due_date") or "").strip() if l_pt == "check" else ""
                final_paid_total += l_paid
                conn.execute(
                    """UPDATE sales
                       SET paid_amount=?, settlement_status=?, settlement_subtype=?,
                           payment_type=?, check_due_date=?, check_status=?
                       WHERE id=?""",
                    (l_paid, l_st, l_sub, l_pt, l_chk_due, l_chk_st, srow["id"]),
                )
            final_status = normalize_settlement_status_label("", paid_amount=final_paid_total, total_amount=total_invoice_amount)
            clean_subtype = resolve_detailed_settlement_subtype(
                resolved_payment_type, final_status, clean_subtype, is_purchase=False
            )
            ev_res, _comps, _pt, _sub, _cdue, _cst, _fp = self._apply_components_and_bundle_tx(
                conn,
                ref_type="sale",
                primary_ref_id=first_sale_id,
                invoice_number=invoice_number,
                party_id=int(customer_id) if customer_id is not None else None,
                party_name=customer_name,
                party_phone=customer_phone,
                total_amount=total_invoice_amount,
                doc_date=sale_d_only,
                direction=settlement_domain.DIRECTION_RECEIVABLE,
                settlement_components=None,
                legacy_payment_type=resolved_payment_type,
                legacy_settled_paid=final_paid_total,
                legacy_progress_state=final_status,
                legacy_check_due_date=clean_chk_due,
                legacy_check_status=clean_chk_status,
                legacy_installment_plan=None,
                legacy_first_inst_paid_amt=0,
                operator_name=operator_name,
                operator_id=operator_id or seller_employee_id,
                allow_excess_credit=allow_excess_credit,
                eval_time=eval_time,
                notes=notes,
            )
            final_status = ev_res.progress_state
        else:
            ev_res, _norm_comps, eff_ptype_db, eff_subtype_db, eff_chk_due_db, eff_chk_st_db, eff_first_inst_db = self._apply_components_and_bundle_tx(
                conn,
                ref_type="sale",
                primary_ref_id=first_sale_id,
                invoice_number=invoice_number,
                party_id=int(customer_id) if customer_id is not None else None,
                party_name=customer_name,
                party_phone=customer_phone,
                total_amount=total_invoice_amount,
                doc_date=sale_d_only,
                direction=settlement_domain.DIRECTION_RECEIVABLE,
                settlement_components=settlement_components,
                legacy_payment_type=resolved_payment_type,
                legacy_settled_paid=legacy_settled,
                legacy_progress_state=inv_status,
                legacy_check_due_date=clean_chk_due,
                legacy_check_status=clean_chk_status,
                legacy_installment_plan=installment_plan,
                legacy_first_inst_paid_amt=first_inst_paid_amt,
                operator_name=operator_name,
                operator_id=operator_id or seller_employee_id,
                allow_excess_credit=allow_excess_credit,
                eval_time=eval_time,
                notes=notes,
                settlement_adjustment=settlement_adjustment,
            )
            final_paid_total = min(ev_res.total_amount, ev_res.settled_paid)
            final_status = ev_res.progress_state
            clean_subtype = eff_subtype_db
            clean_chk_due = eff_chk_due_db
            clean_chk_status = eff_chk_st_db
            first_inst_paid = eff_first_inst_db
            rem_to_alloc = final_paid_total
            for srow in inserted_sales:
                l_paid = min(srow["line_total"], rem_to_alloc)
                rem_to_alloc = max(0, rem_to_alloc - l_paid)
                l_status = (
                    final_status if len(inserted_sales) == 1
                    else settlement_domain.normalize_settlement_status_label("", paid_amount=l_paid, total_amount=srow["line_total"])
                )
                conn.execute(
                    """
                    UPDATE sales
                    SET paid_amount=?, settlement_status=?, settlement_subtype=?,
                        check_due_date=?, check_status=?, payment_type=?
                    WHERE id=?
                    """,
                    (
                        l_paid, l_status, clean_subtype, clean_chk_due,
                        clean_chk_status, eff_ptype_db if eff_ptype_db in ("cash", "check", "installment", "partial") else "cash",
                        srow["id"],
                    ),
                )
            if settlement_components is None:
                if inv_paid_initial > 0 and resolved_payment_type != "check":
                    conn.execute(
                        """
                        INSERT INTO payments (ref_type, ref_id, amount, payment_date, notes)
                        VALUES ('sale', ?, ?, ?, ?)
                        """,
                        (
                            first_sale_id,
                            inv_paid_initial,
                            sale_d_only,
                            "پیش‌پرداخت فروش اقساطی" if installment_plan else "دریافت وجه هنگام فروش",
                        ),
                    )
                if first_inst_paid_amt > 0:
                    conn.execute(
                        """
                        INSERT INTO payments (ref_type, ref_id, amount, payment_date, notes)
                        VALUES ('sale', ?, ?, ?, 'پرداخت قسط اول در فاکتور فروش')
                        """,
                        (first_sale_id, first_inst_paid_amt, sale_d_only),
                    )

        self._upsert_invoice_header_tx(
            conn,
            invoice_kind="sale",
            invoice_number=invoice_number,
            party_id=int(customer_id) if customer_id is not None else None,
            party_name=customer_name,
            party_phone=customer_phone,
            operator_id=seller_employee_id,
            total_amount=total_invoice_amount,
            paid_amount=final_paid_total,
            settlement_status=final_status,
            settlement_subtype=clean_subtype,
            check_due_date=clean_chk_due,
            check_status=clean_chk_status,
            first_installment_paid=first_inst_paid,
            item_count=len(inserted_sales),
            invoice_datetime=sale_datetime,
            notes=notes,
            operator_name=operator_name,
            forced_version=bumped_ver,
            extra_cost_total=int(extra_cost_total or 0),
            extra_cost_mode=resolved_extra_mode,
        )

        self.log_audit(
            conn,
            "ثبت فروش",
            f"فاکتور: {invoice_number} - تعداد اقلام: {len(inserted_sales)} - جمع: {total_invoice_amount:,}",
        )
        return invoice_number

    def get_sale_invoice_detail(self, ref_or_sale_id) -> Optional[dict]:
        """Return invoice header + all sibling line items for a sale invoice or single sale ID."""
        with self.get_connection() as conn:
            row = None
            if isinstance(ref_or_sale_id, int) or str(ref_or_sale_id).strip().isdigit():
                row = conn.execute(
                    "SELECT id, invoice_number FROM sales WHERE id=?",
                    (int(ref_or_sale_id),),
                ).fetchone()
            if not row:
                inv = str(ref_or_sale_id or "").strip()
                if inv:
                    row = conn.execute(
                        "SELECT id, invoice_number FROM sales WHERE invoice_number=? ORDER BY id ASC LIMIT 1",
                        (inv,),
                    ).fetchone()
            if not row:
                return None
            inv_no = str(row["invoice_number"] or "").strip()
            items = conn.execute(
                """
                SELECT s.*,
                       p.code AS product_code,
                       p.name AS product_name,
                       p.category AS product_category,
                       p.sub_category AS product_sub_category,
                       p.brand AS product_brand,
                       p.model AS product_model,
                       b.batch_code,
                       b.remaining_qty AS batch_remaining_qty,
                       b.unit_cost_price AS batch_unit_cost,
                       b.suggested_sell_price AS batch_suggested_sell_price,
                       b.purchase_invoice_code,
                       b.invoice_number AS supplier_invoice_number
                FROM sales s
                LEFT JOIN products p ON p.id = s.product_id
                LEFT JOIN batches b ON b.id = s.batch_id
                WHERE s.invoice_number=?
                ORDER BY s.id ASC
                """,
                (inv_no,),
            ).fetchall()
            if not items:
                return None
            item_dicts = [dict(it) for it in items]
            first = item_dicts[0]
            hdr = conn.execute(
                "SELECT * FROM invoice_headers WHERE invoice_kind='sale' AND invoice_number=?",
                (inv_no,),
            ).fetchone()
            plan = conn.execute(
                "SELECT * FROM installment_plans WHERE sale_id=? ORDER BY id DESC LIMIT 1",
                (int(first["id"]),),
            ).fetchone()
            hdr_extra = int(hdr["extra_cost_total"] or 0) if hdr else 0
            tot_amt = int(hdr["total_amount"]) if hdr else (sum(int(it["total_amount"]) for it in item_dicts) + hdr_extra)
            paid_amt = int(hdr["paid_amount"]) if hdr else sum(int(it["paid_amount"] or 0) for it in item_dicts)
            bundle = self._get_settlement_bundle_tx(conn, "sale", inv_no)
            checks_list = [
                dict(r)
                for r in conn.execute(
                    "SELECT * FROM checks WHERE ref_type='sale' AND invoice_number=? ORDER BY id ASC",
                    (inv_no,),
                ).fetchall()
            ]
            return {
                "invoice_number": inv_no,
                "customer_id": first["customer_id"],
                "customer_name": first["customer_name"] or "",
                "customer_phone": first["customer_phone"] or "",
                "seller_employee_id": first["seller_employee_id"],
                "sale_datetime": first["sale_datetime"] or "",
                "extra_cost_total": hdr_extra,
                "extra_cost_mode": str(hdr["extra_cost_mode"] if hdr and "extra_cost_mode" in hdr.keys() else "proportional"),
                "total_amount": tot_amt,
                "paid_amount": paid_amt,
                "settlement_status": str(hdr["settlement_status"] if hdr else first["settlement_status"]),
                "settlement_subtype": str(hdr["settlement_subtype"] if hdr else first.get("settlement_subtype") or ""),
                "payment_type": str(first.get("payment_type") or "cash"),
                "check_due_date": str(hdr["check_due_date"] if hdr else first.get("check_due_date") or ""),
                "check_status": str(hdr["check_status"] if hdr else first.get("check_status") or ""),
                "installment_plan": dict(plan) if plan else None,
                "settlement_bundle": bundle,
                "checks": checks_list,
                "notes": str(hdr["notes"] if hdr else first.get("notes") or ""),
                "row_version": int(hdr["row_version"]) if hdr else int(first.get("row_version") or 1),
                "items": item_dicts,
            }

    def update_sale_invoice(
        self,
        invoice_number: str,
        items,
        *,
        seller_employee_id=None,
        customer_name="",
        customer_phone="",
        customer_id=None,
        sale_datetime="",
        settlement_status=None,
        settlement_subtype="",
        paid_amount=0,
        payment_type="cash",
        check_due_date="",
        check_status="pending",
        installment_plan=None,
        settlement_components=None,
        extra_cost_total=0,
        extra_cost_mode="proportional",
        notes="",
        operator_name="",
        operator_id=None,
        allow_excess_credit=False,
        eval_time=None,
        expected_existing_version=None,
        settlement_adjustment=0,
    ) -> str:
        """Atomically update an entire multi-item sale invoice inside one write lock with OCC."""
        clean_inv = str(invoice_number or "").strip()
        if not clean_inv:
            raise ValueError("شماره فاکتور فروش برای ویرایش مشخص نشده است.")
        return self.add_sale_invoice(
            clean_inv,
            items,
            seller_employee_id=seller_employee_id,
            customer_name=customer_name,
            customer_phone=customer_phone,
            customer_id=customer_id,
            sale_datetime=sale_datetime,
            settlement_status=settlement_status,
            settlement_subtype=settlement_subtype,
            paid_amount=paid_amount,
            payment_type=payment_type,
            check_due_date=check_due_date,
            check_status=check_status,
            installment_plan=installment_plan,
            settlement_components=settlement_components,
            extra_cost_total=extra_cost_total,
            extra_cost_mode=extra_cost_mode,
            notes=notes,
            operator_name=operator_name,
            operator_id=operator_id,
            allow_excess_credit=allow_excess_credit,
            eval_time=eval_time,
            conflict_resolution="replace",
            expected_existing_version=expected_existing_version,
            enforce_unique_invoice=True,
            settlement_adjustment=settlement_adjustment,
        )

    def update_sale(
        self,
        sale_id,
        seller_employee_id,
        customer_name,
        new_qty,
        suggested_unit_price,
        actual_unit_price,
        paid_amount,
        warranty_company,
        warranty_start,
        warranty_months,
        warranty_end,
        serial_number,
        notes,
        settlement_status=None,
        warranty_days=None,
        specifications=None,
        colors=None,
        customer_phone="",
        sale_datetime=None,
        expected_row_version=None,
    ):
        new_qty = self._batch_integer(new_qty, "تعداد فروش", minimum=1)
        self._require_perm_if_acting("sales.edit", "ویرایش فروش")
        sale_id = self._batch_integer(sale_id, "شناسه فروش", minimum=1)
        customer_name = str(customer_name or "").strip()
        customer_phone = str(customer_phone or "").strip()
        warranty_company = str(warranty_company or "").strip()
        warranty_start = str(warranty_start or "").strip()
        warranty_end = str(warranty_end or "").strip()
        serial_number = str(serial_number or "").strip()
        notes = str(notes or "").strip()
        specifications = (
            str(specifications or "").strip() if specifications is not None else None
        )

        def _tx(conn):
            nonlocal suggested_unit_price, actual_unit_price, paid_amount
            self._check_row_version(conn, "sales", sale_id, expected_row_version, "فروش")
            old_sale = conn.execute("""SELECT id, invoice_number, product_id, batch_id, serial_number, seller_employee_id,
            customer_name, customer_phone, qty, returned_qty, suggested_unit_price, actual_unit_price,
            unit_cost_price, unit_discount, total_discount, price_Markup_unit,
            unit_profit, total_profit, total_amount, paid_amount, settlement_status,
            sale_datetime, warranty_company, warranty_start, warranty_months,
            warranty_days, warranty_end, specifications, colors_json,
            notes, created_at, updated_at, row_version FROM sales WHERE id=?""", (sale_id,)).fetchone()
            if not old_sale:
                raise ValueError("ردیف فروش یافت نشد.")

            batch = conn.execute(
                """SELECT id, batch_code, product_id, serial_numbers, supplier_id, buyer_employee_id, invoice_number,
            purchase_date, initial_qty, sold_qty, returned_qty, remaining_qty,
            unit_purchase_price, extra_cost_total, upgrade_cost_unit, unit_cost_price,
            suggested_sell_price, profit_pct, paid_amount, settlement_status,
            colors_json, initial_specs, final_specs,
            supplier_name_snapshot, notes, created_at, updated_at FROM batches WHERE id=?""", (old_sale["batch_id"],)
            ).fetchone()
            if batch is None:
                raise ValueError("محموله مربوط به این فروش یافت نشد.")
            if new_qty < int(old_sale["returned_qty"] or 0):
                raise ValueError("تعداد فروش نمی‌تواند از تعداد مرجوع‌شده کمتر باشد.")
            diff_qty = new_qty - int(old_sale["qty"])
            if diff_qty > batch["remaining_qty"]:
                raise ValueError(
                    f"موجودی محموله برای افزایش تعداد کافی نیست. موجودی فعلی: {batch['remaining_qty']}"
                )
            normalized_colors = self._normalize_color_list(colors)
            if normalized_colors is not None:
                if len(normalized_colors) > new_qty:
                    raise ValueError("تعداد رنگ‌های انتخاب‌شده نمی‌تواند از تعداد فروش بیشتر باشد.")
                try:
                    batch_colors = json.loads(batch["colors_json"] or "[]")
                except (TypeError, ValueError, json.JSONDecodeError):
                    batch_colors = []
                try:
                    old_sale_colors = json.loads(old_sale["colors_json"] or "[]")
                except (TypeError, ValueError, json.JSONDecodeError):
                    old_sale_colors = []
                allowed_existing = set(batch_colors or []) | set(old_sale_colors or [])
                unavailable = [value for value in normalized_colors if value not in allowed_existing]
                if unavailable:
                    raise ValueError("یکی از رنگ‌های انتخاب‌شده در این محموله ثبت نشده است.")

            suggested_unit_price = self._batch_integer(
                suggested_unit_price, "قیمت پیشنهادی واحد"
            )
            actual_unit_price = self._batch_integer(actual_unit_price, "قیمت فروش واحد")
            paid_amount = self._batch_integer(paid_amount, "مبلغ دریافتی")
            unit_cost_price = self._batch_integer(
                old_sale["unit_cost_price"], "بهای تمام‌شده واحد"
            )

            if actual_unit_price < suggested_unit_price:
                unit_discount = suggested_unit_price - actual_unit_price
                price_markup = 0
            else:
                unit_discount = 0
                price_markup = actual_unit_price - suggested_unit_price

            total_discount = self._batch_integer(
                unit_discount * new_qty, "تخفیف کل فروش"
            )
            unit_profit = self._sqlite_integer(
                actual_unit_price - unit_cost_price, "سود هر واحد"
            )
            total_profit = self._sqlite_integer(unit_profit * new_qty, "سود کل فروش")
            total_amount = self._batch_integer(
                actual_unit_price * new_qty, "مبلغ کل فاکتور"
            )

            if settlement_status in (
                settlement_domain.PROGRESS_SETTLED,
                settlement_domain.PROGRESS_UNSETTLED,
                settlement_domain.PROGRESS_PARTIAL,
                "تسویه‌شده",
                "تسویه‌نشده",
                "تسویه جزئی",
            ):
                status = settlement_domain.normalize_settlement_status_label(
                    settlement_status, "", paid_amount, total_amount
                )
            else:
                status = (
                    settlement_domain.PROGRESS_SETTLED
                    if paid_amount >= total_amount
                    else (
                        settlement_domain.PROGRESS_UNSETTLED
                        if paid_amount == 0
                        else settlement_domain.PROGRESS_PARTIAL
                    )
                )

            new_sale_dt = old_sale["sale_datetime"]
            if sale_datetime is not None and str(sale_datetime).strip():
                candidate_dt = str(sale_datetime).strip()
                if " " not in candidate_dt and old_sale["sale_datetime"] and " " in str(old_sale["sale_datetime"]):
                    time_tail = str(old_sale["sale_datetime"]).split(" ", 1)[1].strip()
                    new_sale_dt = f"{candidate_dt} {time_tail}".strip()
                else:
                    new_sale_dt = candidate_dt

            conn.execute(
                """
                UPDATE sales SET seller_employee_id=?, customer_name=?, customer_phone=?, qty=?,
                suggested_unit_price=?, actual_unit_price=?, unit_discount=?, total_discount=?,
                price_Markup_unit=?, unit_profit=?, total_profit=?, total_amount=?,
                paid_amount=?, settlement_status=?, sale_datetime=?, warranty_company=?, warranty_start=?,
                warranty_months=?, warranty_days=?, warranty_end=?, serial_number=?, notes=?,
                specifications=?, colors_json=?
                WHERE id=?
            """,
                (
                    seller_employee_id,
                    customer_name,
                    customer_phone,
                    new_qty,
                    suggested_unit_price,
                    actual_unit_price,
                    unit_discount,
                    total_discount,
                    price_markup,
                    unit_profit,
                    total_profit,
                    total_amount,
                    paid_amount,
                    status,
                    new_sale_dt,
                    warranty_company,
                    warranty_start,
                    int(warranty_months),
                    int(warranty_days if warranty_days is not None else int(warranty_months or 0) * 30),
                    warranty_end,
                    serial_number,
                    notes,
                    str(specifications if specifications is not None else old_sale["specifications"] or ""),
                    (
                        json.dumps(normalized_colors, ensure_ascii=False)
                        if normalized_colors is not None else old_sale["colors_json"] or "[]"
                    ),
                    sale_id,
                ),
            )

            if diff_qty > 0:
                stock_update = conn.execute(
                    """
                    UPDATE batches
                    SET sold_qty = sold_qty + ?, remaining_qty = remaining_qty - ?
                    WHERE id = ? AND remaining_qty >= ?
                    """,
                    (diff_qty, diff_qty, old_sale["batch_id"], diff_qty),
                )
            elif diff_qty < 0:
                restored_qty = -diff_qty
                stock_update = conn.execute(
                    """
                    UPDATE batches
                    SET sold_qty = sold_qty - ?, remaining_qty = remaining_qty + ?
                    WHERE id = ? AND sold_qty >= ?
                    """,
                    (restored_qty, restored_qty, old_sale["batch_id"], restored_qty),
                )
            else:
                stock_update = None
            if diff_qty and stock_update.rowcount != 1:
                raise ValueError("تغییر تعداد فروش با موجودی محموله سازگار نیست.")

            self._sync_invoice_header_after_delete_tx(conn, "sale", old_sale["invoice_number"])
            self.log_audit(
                conn,
                "ویرایش فروش",
                f"فاکتور {old_sale['invoice_number']} اصلاح شد (تغییر تعداد: {diff_qty})",
            )

        self.run_write_transaction(_tx)

    def delete_sale(self, sale_id, expected_row_version=None):
        self._require_perm_if_acting("sales.delete", "حذف فروش")
        sale_id = self._batch_integer(sale_id, "شناسه فروش", minimum=1)
        def _tx(conn):
            if expected_row_version is not None:
                self._check_row_version(conn, "sales", sale_id, expected_row_version, "فروش")
            old_sale = conn.execute("""SELECT id, invoice_number, product_id, batch_id, seller_employee_id,
            customer_name, qty, returned_qty, suggested_unit_price, actual_unit_price,
            unit_cost_price, unit_discount, total_discount, price_Markup_unit,
            unit_profit, total_profit, total_amount, paid_amount, settlement_status,
            sale_datetime, warranty_company, warranty_start, warranty_months,
            warranty_days, warranty_end, serial_number, specifications, colors_json,
            notes, created_at, updated_at FROM sales WHERE id=?""", (sale_id,)).fetchone()
            if not old_sale:
                return
            stock_update = conn.execute(
                """
                UPDATE batches
                SET sold_qty = sold_qty - ?, remaining_qty = remaining_qty + ?
                WHERE id = ? AND sold_qty >= ?
                """,
                (old_sale["qty"], old_sale["qty"], old_sale["batch_id"], old_sale["qty"]),
            )
            if stock_update.rowcount != 1:
                raise ValueError("موجودی مصرف‌شدهٔ محموله با سابقهٔ فروش سازگار نیست.")
            self._reanchor_before_delete_tx(conn, "sale", [sale_id], [old_sale["invoice_number"]])
            conn.execute(
                "DELETE FROM installment_payments WHERE plan_id IN (SELECT id FROM installment_plans WHERE sale_id=?)",
                (sale_id,),
            )
            conn.execute("DELETE FROM installment_plans WHERE sale_id=?", (sale_id,))
            conn.execute("DELETE FROM payments WHERE ref_type='sale' AND ref_id=?", (sale_id,))
            conn.execute("DELETE FROM checks WHERE ref_type='sale' AND ref_id=?", (sale_id,))
            conn.execute("DELETE FROM sales WHERE id=?", (sale_id,))
            self._sync_invoice_header_after_delete_tx(conn, "sale", old_sale["invoice_number"])
            self.log_audit(
                conn,
                "حذف فروش و بازگشت به انبار",
                f"فاکتور: {old_sale['invoice_number']} - تعداد برگشتی: {old_sale['qty']}",
            )

        self.run_write_transaction(_tx)

    # --- مدیریت کاتالوگ خدمات و تعرفه‌های تاریخی (بند ۴) ---
    def save_service_catalog(
        self, service_id, code, service_type, name, default_fee, default_side_cost, description
    ):
        """
        بند ۴: اگر خدمت جدیدی ثبت شود، فقط در صورتی که خدمتی با همان عنوان و نوع وجود داشته باشد
        جایگزین می‌شود؛ در غیر این صورت به عنوان یک خدمت جدید به لیست اضافه می‌گردد.
        """
        self._require_perm_if_acting("services.edit" if service_id else ("services.create", "services.edit"), "تعریف/ویرایش تعرفه خدمت")
        default_fee = self._batch_integer(default_fee, "تعرفه خدمت")
        default_side_cost = self._batch_integer(default_side_cost, "هزینه جانبی پیش‌فرض")
        name_clean = str(name or "").strip()
        type_clean = str(service_type or "").strip()
        now_date = self._canon_greg("", default_today=True)

        def _tx(conn):
            target_id = service_id
            srv_code = str(code or "").strip()

            if not target_id:
                if srv_code:
                    existing_by_code = conn.execute(
                        "SELECT id, code FROM service_catalog WHERE trim(code)=? ORDER BY id ASC LIMIT 1",
                        (srv_code,),
                    ).fetchone()
                    if existing_by_code:
                        target_id = int(existing_by_code["id"])
                else:
                    existing_same = conn.execute(
                        """
                        SELECT id, code FROM service_catalog
                        WHERE is_active=1 AND trim(name)=? AND trim(service_type)=?
                        ORDER BY id ASC LIMIT 1
                        """,
                        (name_clean, type_clean),
                    ).fetchone()
                    if existing_same:
                        target_id = int(existing_same["id"])
                        srv_code = str(existing_same["code"] or "")

            if not target_id:
                if not srv_code:
                    srv_code = self.generate_next_code("service_catalog", "code", "SVC-", 1001, conn=conn)
                cur = conn.execute(
                    """
                    INSERT INTO service_catalog (code, service_type, name, default_fee, default_side_cost, description)
                    VALUES (?, ?, ?, ?, ?, ?)
                """,
                    (srv_code, type_clean, name_clean, default_fee, default_side_cost, description),
                )
                srv_id = cur.lastrowid
                target_id = srv_id
                conn.execute(
                    """
                    INSERT INTO service_price_history (service_id, old_fee, new_fee, change_date)
                    VALUES (?, ?, ?, ?)
                """,
                    (srv_id, default_fee, default_fee, now_date),
                )
            else:
                old = conn.execute(
                    "SELECT default_fee FROM service_catalog WHERE id=?", (target_id,)
                ).fetchone()
                if old and old["default_fee"] != default_fee:
                    conn.execute(
                        """
                        INSERT INTO service_price_history (service_id, old_fee, new_fee, change_date)
                        VALUES (?, ?, ?, ?)
                    """,
                        (target_id, old["default_fee"], default_fee, now_date),
                    )
                conn.execute(
                    """
                    UPDATE service_catalog SET code=?, service_type=?, name=?, default_fee=?, default_side_cost=?, description=?
                    WHERE id=?
                """,
                    (
                        srv_code or conn.execute("SELECT code FROM service_catalog WHERE id=?", (target_id,)).fetchone()["code"],
                        type_clean,
                        name_clean,
                        default_fee,
                        default_side_cost,
                        description,
                        target_id,
                    ),
                )
            return target_id

        return self.run_write_transaction(_tx)

    def delete_service_catalog(self, service_id):
        """Hard-delete a service tariff from the catalog without deleting past transactional service records (REQ-1)."""
        self._require_perm_if_acting("services.delete", "حذف تعرفه خدمت")
        def _tx(conn):
            service = conn.execute(
                "SELECT name FROM service_catalog WHERE id=?", (service_id,)
            ).fetchone()
            if not service:
                return
            conn.execute("UPDATE service_records SET service_id=NULL WHERE service_id=?", (service_id,))
            conn.execute("UPDATE proforma_items SET service_id=NULL WHERE service_id=?", (service_id,))
            conn.execute("DELETE FROM service_price_history WHERE service_id=?", (service_id,))
            conn.execute("DELETE FROM service_catalog WHERE id=?", (service_id,))
            self.log_audit(conn, "حذف کامل خدمت", f"شناسه خدمت: {service_id} - {service['name']}")

        self.run_write_transaction(_tx)

    def add_service_record(
        self,
        invoice_number,
        service_id,
        seller_employee_id,
        technician_employee_id,
        customer_name,
        service_fee,
        side_cost,
        paid_amount,
        service_datetime,
        description,
        settlement_status=None,
        settlement_subtype="",
        check_due_date="",
        check_status="pending",
        customer_phone="",
        operator_name="",
        conflict_resolution=None,
        expected_existing_version=None,
        enforce_unique_invoice=False,
        qty: int = 1,
        unit_service_fee=None,
    ):
        q = self._batch_integer(qty or 1, "تعداد خدمت", minimum=1)
        return self.add_service_invoice(
            invoice_number,
            [
                {
                    "service_id": service_id,
                    "qty": q,
                    "unit_service_fee": unit_service_fee if unit_service_fee is not None else service_fee,
                    "service_fee": (
                        int(unit_service_fee) * q
                        if unit_service_fee is not None
                        else service_fee
                    ),
                    "side_cost": side_cost,
                    "description": description,
                }
            ],
            seller_employee_id=seller_employee_id,
            technician_employee_id=technician_employee_id,
            customer_name=customer_name,
            customer_phone=customer_phone,
            service_datetime=service_datetime,
            settlement_status=settlement_status,
            settlement_subtype=settlement_subtype,
            paid_amount=paid_amount,
            check_due_date=check_due_date,
            check_status=check_status,
            operator_name=operator_name,
            conflict_resolution=conflict_resolution,
            expected_existing_version=expected_existing_version,
            enforce_unique_invoice=enforce_unique_invoice,
        )

    def add_service_invoice(
        self,
        invoice_number,
        items,
        *,
        seller_employee_id=None,
        technician_employee_id=None,
        customer_id=None,
        customer_name="",
        customer_phone="",
        service_datetime="",
        settlement_status=None,
        settlement_subtype="",
        paid_amount=0,
        payment_type="cash",
        check_due_date="",
        check_status="pending",
        installment_plan=None,
        settlement_components=None,
        extra_cost_total=0,
        extra_cost_mode="proportional",
        operator_name="",
        operator_id=None,
        allow_excess_credit=False,
        eval_time=None,
        conflict_resolution=None,
        expected_existing_version=None,
        enforce_unique_invoice=True,
        settlement_adjustment=0,
    ):
        """Atomically record a 1-item or multi-item service invoice under one SINV- number."""
        if str(conflict_resolution or "").strip().lower() == "replace":
            self._require_perm_if_acting("services.edit", "ویرایش فاکتور خدمات")
        else:
            self._require_perm_if_acting("services.create", "ثبت فاکتور خدمات")
        if not items or not isinstance(items, (list, tuple)):
            raise ValueError("حداقل یک خدمت برای ثبت فاکتور لازم است.")
        invoice_number = str(invoice_number or "").strip()
        customer_id = self._batch_optional_id(customer_id, "مشتری")
        customer_name = str(customer_name or "").strip()
        customer_phone = str(customer_phone or "").strip()
        service_datetime = self._canon_utc(service_datetime)
        clean_subtype = str(settlement_subtype or "").strip()
        resolved_payment_type = str(payment_type or "cash").strip().lower()
        if settlement_components is not None:
            comp_methods = {str(c.get("method") or "cash").strip().lower() for c in settlement_components if isinstance(c, dict) and int(c.get("amount") or 0) > 0}
            if len(comp_methods) == 1:
                resolved_payment_type = next(iter(comp_methods))
            elif len(comp_methods) > 1:
                resolved_payment_type = "mixed"
        elif installment_plan:
            resolved_payment_type = "installment"
        elif clean_subtype == "تسویه چکی":
            resolved_payment_type = "check"
        elif resolved_payment_type not in ("cash", "check", "installment", "partial"):
            resolved_payment_type = "cash"
        clean_chk_due = self._canon_greg(check_due_date) if resolved_payment_type == "check" else ""
        clean_chk_status = (
            settlement_domain.normalize_check_status_code(check_status)
            if resolved_payment_type == "check" else ""
        )
        if settlement_components is None and resolved_payment_type == "check" and not clean_chk_due:
            raise ValueError("برای تسویه چکی، تاریخ سررسید چک باید مشخص شود.")
        resolved_extra_mode = normalize_extra_cost_mode(extra_cost_mode)
        hdr_extra_cost = self._batch_integer(extra_cost_total, "هزینه جانبی کل")
        first_inst_paid = False
        inst_count = 0
        inst_interval = 30
        inst_start_due = ""
        if settlement_components is None and installment_plan:
            down_p = self._batch_integer(installment_plan.get("down_payment", paid_amount), "پیش‌پرداخت")
            inst_count = self._batch_integer(installment_plan.get("count", 4), "تعداد اقساط", minimum=1)
            inst_interval = self._batch_integer(installment_plan.get("interval_days", 30), "فاصله اقساط (روز)", minimum=1)
            inst_start_due = str(
                installment_plan.get("start_due_date") or self._canon_greg(service_datetime, default_today=True)
            ).strip()
            if not inst_start_due:
                raise ValueError("تاریخ سررسید قسط اول مشخص نشده است.")
            first_inst_paid = bool(installment_plan.get("first_installment_paid", False))
            paid_amount = down_p
        else:
            paid_amount = self._batch_integer(paid_amount, "مبلغ دریافتی")

        def _tx(conn):
            nonlocal invoice_number, paid_amount, customer_id
            return self._insert_service_invoice_tx(
                conn,
                invoice_number=invoice_number,
                items=items,
                seller_employee_id=seller_employee_id,
                technician_employee_id=technician_employee_id,
                customer_id=customer_id,
                customer_name=customer_name,
                customer_phone=customer_phone,
                service_datetime=service_datetime,
                settlement_status=settlement_status,
                clean_subtype=clean_subtype,
                paid_amount=paid_amount,
                resolved_payment_type=resolved_payment_type,
                clean_chk_due=clean_chk_due,
                clean_chk_status=clean_chk_status,
                installment_plan=installment_plan,
                inst_count=inst_count,
                inst_interval=inst_interval,
                inst_start_due=inst_start_due,
                first_inst_paid=first_inst_paid,
                settlement_components=settlement_components,
                extra_cost_total=hdr_extra_cost,
                extra_cost_mode=resolved_extra_mode,
                operator_name=operator_name,
                operator_id=operator_id,
                allow_excess_credit=allow_excess_credit,
                eval_time=eval_time,
                conflict_resolution=conflict_resolution,
                expected_existing_version=expected_existing_version,
                enforce_unique_invoice=enforce_unique_invoice,
                settlement_adjustment=settlement_adjustment,
            )

        return self.run_write_transaction(_tx)

    def _insert_service_invoice_tx(
        self,
        conn,
        *,
        invoice_number: str,
        items,
        seller_employee_id=None,
        technician_employee_id=None,
        customer_id=None,
        customer_name: str = "",
        customer_phone: str = "",
        service_datetime: str = "",
        settlement_status=None,
        clean_subtype: str = "",
        paid_amount: int = 0,
        resolved_payment_type: str = "cash",
        clean_chk_due: str = "",
        clean_chk_status: str = "",
        installment_plan=None,
        inst_count: int = 0,
        inst_interval: int = 30,
        inst_start_due: str = "",
        first_inst_paid: bool = False,
        settlement_components=None,
        extra_cost_total: int = 0,
        extra_cost_mode: str = "proportional",
        operator_name: str = "",
        operator_id=None,
        allow_excess_credit: bool = False,
        eval_time=None,
        conflict_resolution=None,
        expected_existing_version=None,
        enforce_unique_invoice: bool = True,
        settlement_adjustment: int = 0,
    ) -> str:
        """Transactional core for creating a single/multi-item service invoice + optional installment/check."""
        bumped_ver = None
        if not invoice_number:
            invoice_number = self._next_available_invoice_code(
                conn, "service", "invoice_number", "SINV-", 1001
            )
        elif enforce_unique_invoice or conflict_resolution:
            invoice_number, bumped_ver = self._resolve_or_raise_invoice_conflict_tx(
                conn,
                invoice_kind="service",
                field="invoice_number",
                value=invoice_number,
                prefix="SINV-",
                start_num=1001,
                conflict_resolution=conflict_resolution,
                expected_existing_version=expected_existing_version,
            )

        resolved_lines = []
        total_fee = 0
        for raw in items:
            sid = raw.get("service_id")
            srv = None
            if sid is not None:
                srv = conn.execute(
                    "SELECT id, service_type, name, default_fee FROM service_catalog WHERE id=?",
                    (sid,),
                ).fetchone()
                if not srv:
                    raise ValueError("تعرفه خدمت یافت نشد.")
            desc = str(raw.get("description") or "").strip()
            q = self._batch_integer(raw.get("qty", 1) or 1, "تعداد خدمت", minimum=1)
            raw_unit_fee = raw.get("unit_service_fee", raw.get("actual_unit_price"))
            if raw_unit_fee is not None:
                unit_fee = self._batch_integer(raw_unit_fee, "هزینه واحد خدمت")
            else:
                sfee_raw = self._batch_integer(raw.get("service_fee"), "هزینه خدمت")
                unit_fee = sfee_raw if q == 1 else (sfee_raw // q)
            hist_t = self._batch_integer(
                srv["default_fee"] if srv else raw.get("historical_tariff", unit_fee),
                "تعرفه تاریخی",
            )
            var_choice_s = str(raw.get("variance_choice") or "").strip()
            lp_s = pricing_domain.compute_line_pricing(
                hist_t, unit_fee, q, variance_choice=var_choice_s, context=pricing_domain.CONTEXT_CUSTOMER
            )
            sfee = self._sqlite_integer(int(lp_s["line_total"]), "هزینه کل خدمت")
            if int(lp_s["line_total"]) == (hist_t * q) and unit_fee != hist_t:
                unit_fee = hist_t
            item_extra = (
                0
                if int(extra_cost_total or 0) > 0
                else self._batch_integer(
                    raw.get("item_extra_cost", raw.get("extra_cost_share", raw.get("side_cost", 0))),
                    "هزینه جانبی خدمت",
                )
            )
            total_fee = self._batch_integer(total_fee + sfee + item_extra, "جمع کل فاکتور خدمات")
            resolved_lines.append({
                "service_id": sid,
                "service_type": srv["service_type"] if srv else str(raw.get("service_type") or "خدمات عمومی"),
                "service_name": srv["name"] if srv else (str(raw.get("service_name") or "").strip() or desc or "خدمت متفرقه"),
                "historical_tariff": hist_t,
                "qty": q,
                "unit_service_fee": unit_fee,
                "service_fee": sfee,
                "item_extra_cost": item_extra,
                "side_cost": 0,
                "description": desc,
            })

        total_invoice_bill = self._batch_integer(total_fee + int(extra_cost_total or 0), "جمع کل فاکتور خدمات")

        req_status = normalize_settlement_status_label(settlement_status) if settlement_status is not None else None
        has_inst_comp = bool(
            settlement_components
            and any(isinstance(c, dict) and str(c.get("method") or "").strip().lower() == "installment" and int(c.get("amount") or 0) > 0 for c in settlement_components)
        )
        has_chk_comp = bool(
            settlement_components
            and any(isinstance(c, dict) and str(c.get("method") or "").strip().lower() == "check" and int(c.get("amount") or 0) > 0 for c in settlement_components)
        )
        if installment_plan or has_inst_comp:
            if settlement_components is None:
                if paid_amount > total_invoice_bill:
                    raise ValueError("پیش‌پرداخت نمی‌تواند بیشتر از مبلغ کل فاکتور خدمات باشد.")
                if total_invoice_bill - paid_amount <= 0 and req_status != settlement_domain.PROGRESS_SETTLED:
                    raise ValueError("برای فروش اقساطی خدمات باید مبلغی پس از پیش‌پرداخت باقی بماند.")
            if customer_id is None and customer_name and customer_name != "مشتری حضوری":
                customer_id = self.get_or_create_customer(
                    customer_name,
                    phone=customer_phone,
                    conn=conn,
                    operator_name=operator_name,
                )
            if customer_id is None:
                raise ValueError("برای فروش اقساطی خدمات، انتخاب یا ثبت نام مشتری الزامی است.")
        elif customer_id is None and customer_name and customer_name != "مشتری حضوری":
            cust_row = conn.execute(
                "SELECT id FROM customers WHERE name=? AND (?='' OR phone=?) ORDER BY id DESC LIMIT 1",
                (customer_name, customer_phone, customer_phone),
            ).fetchone()
            if cust_row:
                customer_id = int(cust_row["id"])
            elif resolved_payment_type == "check" or has_chk_comp:
                customer_id = self.get_or_create_customer(
                    customer_name,
                    phone=customer_phone,
                    conn=conn,
                    operator_name=operator_name,
                )

        if settlement_components is not None:
            inv_paid_initial = 0
            inv_status = settlement_domain.PROGRESS_UNSETTLED
        elif installment_plan:
            inv_paid_initial = paid_amount
            inv_status = (
                settlement_domain.PROGRESS_SETTLED if paid_amount >= total_invoice_bill
                else (settlement_domain.PROGRESS_PARTIAL if paid_amount > 0 else settlement_domain.PROGRESS_UNSETTLED)
            )
        elif resolved_payment_type == "check":
            if clean_chk_status == "cleared":
                inv_paid_initial = total_invoice_bill
                inv_status = settlement_domain.PROGRESS_SETTLED
            else:
                inv_paid_initial = 0
                inv_status = settlement_domain.PROGRESS_UNSETTLED
        elif req_status == settlement_domain.PROGRESS_SETTLED:
            inv_status = settlement_domain.PROGRESS_SETTLED
            inv_paid_initial = (
                int(paid_amount)
                if (paid_amount is not None and int(paid_amount) > 0)
                else total_invoice_bill
            )
        elif req_status == settlement_domain.PROGRESS_UNSETTLED:
            inv_status = settlement_domain.PROGRESS_UNSETTLED
            inv_paid_initial = 0
        elif req_status == settlement_domain.PROGRESS_PARTIAL:
            inv_status = settlement_domain.PROGRESS_PARTIAL
            inv_paid_initial = min(total_invoice_bill, paid_amount)
        else:
            inv_paid_initial = min(total_invoice_bill, paid_amount)
            inv_status = (
                settlement_domain.PROGRESS_SETTLED if inv_paid_initial >= total_invoice_bill
                else (settlement_domain.PROGRESS_UNSETTLED if inv_paid_initial == 0 else settlement_domain.PROGRESS_PARTIAL)
            )
        if resolved_payment_type == "partial":
            resolved_payment_type = "cash"
        clean_subtype = resolve_detailed_settlement_subtype(
            resolved_payment_type, inv_status, clean_subtype, is_purchase=False
        )

        resolved_extra_mode = normalize_extra_cost_mode(extra_cost_mode)
        srv_extra_shares = allocate_extra_cost(
            int(extra_cost_total or 0),
            [ln["service_fee"] for ln in resolved_lines],
            resolved_extra_mode,
            quantities=[int(ln["qty"] or 1) for ln in resolved_lines],
        )
        inserted_rows = []
        for s_idx, line in enumerate(resolved_lines):
            canon_extra = int(line.get("item_extra_cost") or 0) + int(srv_extra_shares[s_idx] or 0)
            line["extra_cost_share"] = canon_extra
            cur = conn.execute(
                """
                INSERT INTO service_records (
                    invoice_number, service_id, service_type, service_name,
                    seller_employee_id, technician_employee_id, customer_name,
                    historical_tariff, service_fee, side_cost, net_profit,
                    paid_amount, settlement_status, service_datetime, description,
                    settlement_subtype, check_due_date, check_status, customer_phone,
                    customer_id, payment_type, extra_cost_share, qty, unit_service_fee
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, 0, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    invoice_number, line["service_id"], line["service_type"], line["service_name"],
                    seller_employee_id, technician_employee_id, customer_name,
                    line["historical_tariff"], line["service_fee"],
                    0, 0, inv_status, service_datetime, line["description"],
                    clean_subtype, clean_chk_due, clean_chk_status, customer_phone,
                    int(customer_id) if customer_id is not None else None,
                    "cash" if resolved_payment_type == "mixed" else resolved_payment_type,
                    canon_extra, int(line["qty"]), int(line["unit_service_fee"]),
                ),
            )
            inserted_rows.append({"id": int(cur.lastrowid), "line": line})

        first_rec_id = inserted_rows[0]["id"]
        srv_date_only = self._canon_greg(service_datetime, conn=conn, default_today=True)
        first_inst_paid_amt = 0
        if settlement_components is None and installment_plan and (total_invoice_bill - inv_paid_initial > 0):
            plan_res = self._create_installment_plan_tx(
                conn=conn,
                sale_id=None,
                service_record_id=first_rec_id,
                ref_type="service",
                customer_id=int(customer_id),
                total_bill=total_invoice_bill,
                down_payment=inv_paid_initial,
                count=inst_count,
                start_due_date=inst_start_due,
                interval_days=inst_interval,
                notes=str(installment_plan.get("notes") or "").strip(),
                operator_name=operator_name,
                cal_type=installment_plan.get("cal_type") or self.cfg.get("calendar_type", "jalali"),
                first_installment_paid=first_inst_paid,
                sale_date=srv_date_only,
            )
            first_inst_paid_amt = int(plan_res.get("first_paid_amount") or 0)

        legacy_settled = min(total_invoice_bill, inv_paid_initial + first_inst_paid_amt) if not allow_excess_credit else (inv_paid_initial + first_inst_paid_amt)
        has_per_item_srv_settlement = (
            settlement_components is None
            and not installment_plan
            and any(bool(row_info["line"].get("_per_item_settlement")) for row_info in inserted_rows)
        )
        total_net_profit = 0
        if has_per_item_srv_settlement:
            final_paid_total = 0
            for row_info in inserted_rows:
                line = row_info["line"]
                l_tot = int(line["service_fee"])
                l_pt = str(line.get("payment_type") or resolved_payment_type or "cash").strip().lower()
                l_chk_st = settlement_domain.normalize_check_status_code(line.get("check_status")) if l_pt == "check" else ""
                l_st = normalize_settlement_status_label(str(line.get("settlement_status") or inv_status or settlement_domain.PROGRESS_SETTLED))
                if l_pt == "check" and l_chk_st != "cleared":
                    l_st = settlement_domain.PROGRESS_UNSETTLED
                    l_paid = 0
                elif l_st == settlement_domain.PROGRESS_SETTLED:
                    l_paid = l_tot if line.get("paid_amount") is None else max(0, int(line.get("paid_amount") or 0))
                elif l_st == settlement_domain.PROGRESS_UNSETTLED:
                    l_paid = 0
                    if l_pt == "cash":
                        l_pt = "partial"
                else:
                    l_paid = min(l_tot, max(0, int(line.get("paid_amount") or 0)))
                    l_st = normalize_settlement_status_label(l_st, l_pt, l_paid, l_tot)
                    if l_st != settlement_domain.PROGRESS_SETTLED and l_pt == "cash":
                        l_pt = "partial"
                l_sub = resolve_detailed_settlement_subtype(
                    l_pt, l_st, str(line.get("settlement_subtype") or clean_subtype), is_purchase=False
                )
                l_chk_due = str(line.get("check_due_date") or "").strip() if l_pt == "check" else ""
                final_paid_total += l_paid
                net_profit = self._sqlite_integer(l_tot - int(line.get("extra_cost_share") or 0), "سود خالص خدمت")
                total_net_profit = self._sqlite_integer(total_net_profit + net_profit, "جمع سود خدمات")
                conn.execute(
                    """UPDATE service_records
                       SET paid_amount=?, net_profit=?, settlement_status=?, settlement_subtype=?,
                           payment_type=?, check_due_date=?, check_status=?
                       WHERE id=?""",
                    (l_paid, net_profit, l_st, l_sub, l_pt, l_chk_due, l_chk_st, row_info["id"]),
                )
            final_status = normalize_settlement_status_label("", paid_amount=final_paid_total, total_amount=total_invoice_bill)
            clean_subtype = resolve_detailed_settlement_subtype(
                resolved_payment_type, final_status, clean_subtype, is_purchase=False
            )
            ev_res, _c, _pt, _sb, _cd, _cs, _fp = self._apply_components_and_bundle_tx(
                conn,
                ref_type="service",
                primary_ref_id=first_rec_id,
                invoice_number=invoice_number,
                party_id=customer_id,
                party_name=customer_name,
                party_phone=customer_phone,
                total_amount=total_invoice_bill,
                doc_date=srv_date_only,
                direction=settlement_domain.DIRECTION_RECEIVABLE,
                settlement_components=None,
                legacy_payment_type=resolved_payment_type,
                legacy_settled_paid=final_paid_total,
                legacy_progress_state=final_status,
                legacy_check_due_date=clean_chk_due,
                legacy_check_status=clean_chk_status,
                legacy_installment_plan=None,
                legacy_first_inst_paid_amt=0,
                operator_name=operator_name,
                operator_id=operator_id or seller_employee_id,
                allow_excess_credit=allow_excess_credit,
                eval_time=eval_time,
                notes=resolved_lines[0]["description"],
            )
            final_status = ev_res.progress_state
        else:
            ev_res, _norm_comps, eff_ptype_db, eff_subtype_db, eff_chk_due_db, eff_chk_st_db, eff_first_inst_db = self._apply_components_and_bundle_tx(
                conn,
                ref_type="service",
                primary_ref_id=first_rec_id,
                invoice_number=invoice_number,
                party_id=customer_id,
                party_name=customer_name,
                party_phone=customer_phone,
                total_amount=total_invoice_bill,
                doc_date=srv_date_only,
                direction=settlement_domain.DIRECTION_RECEIVABLE,
                settlement_components=settlement_components,
                legacy_payment_type=resolved_payment_type,
                legacy_settled_paid=legacy_settled,
                legacy_progress_state=inv_status,
                legacy_check_due_date=clean_chk_due,
                legacy_check_status=clean_chk_status,
                legacy_installment_plan=installment_plan,
                legacy_first_inst_paid_amt=first_inst_paid_amt,
                operator_name=operator_name,
                operator_id=operator_id or seller_employee_id,
                allow_excess_credit=allow_excess_credit,
                eval_time=eval_time,
                notes=resolved_lines[0]["description"],
                settlement_adjustment=settlement_adjustment,
            )
            final_paid_total = min(ev_res.total_amount, ev_res.settled_paid)
            final_status = ev_res.progress_state
            clean_subtype = eff_subtype_db
            clean_chk_due = eff_chk_due_db
            clean_chk_status = eff_chk_st_db
            first_inst_paid = eff_first_inst_db
            rem_paid = final_paid_total
            for row_info in inserted_rows:
                line = row_info["line"]
                line_extra = int(line.get("extra_cost_share") or 0)
                l_cap = int(line["service_fee"]) + line_extra
                l_paid = min(l_cap, rem_paid)
                rem_paid = max(0, rem_paid - l_paid)
                l_status = (
                    final_status if len(inserted_rows) == 1
                    else settlement_domain.normalize_settlement_status_label("", paid_amount=l_paid, total_amount=l_cap)
                )
                net_profit = self._sqlite_integer(int(line["service_fee"]) - line_extra, "سود خالص خدمت")
                total_net_profit = self._sqlite_integer(total_net_profit + net_profit, "جمع سود خدمات")
                conn.execute(
                    """
                    UPDATE service_records
                    SET paid_amount=?, net_profit=?, settlement_status=?, settlement_subtype=?,
                        check_due_date=?, check_status=?, payment_type=?
                    WHERE id=?
                    """,
                    (
                        l_paid, net_profit, l_status, clean_subtype, clean_chk_due,
                        clean_chk_status, eff_ptype_db if eff_ptype_db in ("cash", "check", "installment", "partial") else "cash",
                        row_info["id"],
                    ),
                )
            if settlement_components is None:
                if inv_paid_initial > 0 and resolved_payment_type != "check":
                    conn.execute(
                        "INSERT INTO payments (ref_type, ref_id, amount, payment_date, notes) VALUES ('service', ?, ?, ?, ?)",
                        (
                            first_rec_id,
                            inv_paid_initial,
                            srv_date_only,
                            "پیش‌پرداخت فروش اقساطی خدمت" if installment_plan else "دریافت وجه هنگام ثبت خدمت",
                        ),
                    )
                if first_inst_paid_amt > 0:
                    conn.execute(
                        "INSERT INTO payments (ref_type, ref_id, amount, payment_date, notes) VALUES ('service', ?, ?, ?, 'پرداخت قسط اول خدمت')",
                        (first_rec_id, first_inst_paid_amt, srv_date_only),
                    )

        self._upsert_invoice_header_tx(
            conn,
            invoice_kind="service",
            invoice_number=invoice_number,
            party_id=customer_id,
            party_name=customer_name,
            party_phone=customer_phone,
            operator_id=seller_employee_id,
            total_amount=total_invoice_bill,
            paid_amount=final_paid_total,
            settlement_status=final_status,
            settlement_subtype=clean_subtype,
            check_due_date=clean_chk_due,
            check_status=clean_chk_status,
            first_installment_paid=first_inst_paid,
            item_count=len(resolved_lines),
            invoice_datetime=service_datetime,
            notes=resolved_lines[0]["description"],
            operator_name=operator_name,
            forced_version=bumped_ver,
            extra_cost_total=max(int(extra_cost_total or 0), sum(int(r["line"].get("extra_cost_share") or 0) for r in inserted_rows)),
            extra_cost_mode=resolved_extra_mode,
        )

        self.log_audit(
            conn,
            "ثبت خدمت",
            f"فاکتور خدمت: {invoice_number} - تعداد: {len(resolved_lines)} - سود خالص: {total_net_profit:,}",
        )
        return invoice_number

    def get_service_invoice_detail(self, ref_or_record_id) -> Optional[dict]:
        """Return invoice header + all sibling line items for a service invoice or record ID."""
        with self.get_connection() as conn:
            row = None
            if isinstance(ref_or_record_id, int) or str(ref_or_record_id).strip().isdigit():
                row = conn.execute(
                    "SELECT id, invoice_number FROM service_records WHERE id=?",
                    (int(ref_or_record_id),),
                ).fetchone()
            if not row:
                inv = str(ref_or_record_id or "").strip()
                if inv:
                    row = conn.execute(
                        "SELECT id, invoice_number FROM service_records WHERE invoice_number=? ORDER BY id ASC LIMIT 1",
                        (inv,),
                    ).fetchone()
            if not row:
                return None
            inv_no = str(row["invoice_number"] or "").strip()
            items = conn.execute(
                """
                SELECT sr.*, sc.code AS service_code,
                       e_sel.name AS seller_name,
                       e_tech.name AS technician_name
                FROM service_records sr
                LEFT JOIN service_catalog sc ON sc.id = sr.service_id
                LEFT JOIN employees e_sel ON e_sel.id = sr.seller_employee_id
                LEFT JOIN employees e_tech ON e_tech.id = sr.technician_employee_id
                WHERE sr.invoice_number=?
                ORDER BY sr.id ASC
                """,
                (inv_no,),
            ).fetchall()
            if not items:
                return None
            item_dicts = [dict(it) for it in items]
            first = item_dicts[0]
            hdr = conn.execute(
                "SELECT * FROM invoice_headers WHERE invoice_kind='service' AND invoice_number=?",
                (inv_no,),
            ).fetchone()
            srv_ids = [int(it["id"]) for it in item_dicts]
            marks = ",".join("?" for _ in srv_ids)
            plan = conn.execute(
                f"SELECT * FROM installment_plans WHERE ref_type='service' AND service_record_id IN ({marks}) ORDER BY id DESC LIMIT 1",
                srv_ids,
            ).fetchone()
            hdr_extra = int(hdr["extra_cost_total"] or 0) if hdr else 0
            tot_amt = int(hdr["total_amount"]) if hdr else (sum(int(it["service_fee"]) for it in item_dicts) + hdr_extra)
            paid_amt = int(hdr["paid_amount"]) if hdr else sum(int(it["paid_amount"] or 0) for it in item_dicts)
            bundle = self._get_settlement_bundle_tx(conn, "service", inv_no)
            checks_list = [
                dict(r)
                for r in conn.execute(
                    "SELECT * FROM checks WHERE ref_type='service' AND invoice_number=? ORDER BY id ASC",
                    (inv_no,),
                ).fetchall()
            ]
            return {
                "invoice_number": inv_no,
                "customer_id": first.get("customer_id"),
                "customer_name": first.get("customer_name") or "",
                "customer_phone": first.get("customer_phone") or "",
                "seller_employee_id": first.get("seller_employee_id"),
                "technician_employee_id": first.get("technician_employee_id"),
                "service_datetime": first.get("service_datetime") or "",
                "extra_cost_total": hdr_extra,
                "extra_cost_mode": str(hdr["extra_cost_mode"] if hdr and "extra_cost_mode" in hdr.keys() else "proportional"),
                "total_amount": tot_amt,
                "paid_amount": paid_amt,
                "settlement_status": str(hdr["settlement_status"] if hdr else first["settlement_status"]),
                "settlement_subtype": str(hdr["settlement_subtype"] if hdr else first.get("settlement_subtype") or ""),
                "payment_type": str(first.get("payment_type") or "cash"),
                "check_due_date": str(hdr["check_due_date"] if hdr else first.get("check_due_date") or ""),
                "check_status": str(hdr["check_status"] if hdr else first.get("check_status") or ""),
                "installment_plan": dict(plan) if plan else None,
                "settlement_bundle": bundle,
                "checks": checks_list,
                "description": str(hdr["notes"] if hdr else first.get("description") or ""),
                "row_version": int(hdr["row_version"]) if hdr else int(first.get("row_version") or 1),
                "items": item_dicts,
            }

    def update_service_invoice(
        self,
        invoice_number: str,
        items,
        *,
        seller_employee_id=None,
        technician_employee_id=None,
        customer_id=None,
        customer_name="",
        customer_phone="",
        service_datetime="",
        settlement_status=None,
        settlement_subtype="",
        paid_amount=0,
        payment_type="cash",
        check_due_date="",
        check_status="pending",
        installment_plan=None,
        settlement_components=None,
        extra_cost_total=0,
        extra_cost_mode="proportional",
        operator_name="",
        operator_id=None,
        allow_excess_credit=False,
        eval_time=None,
        expected_existing_version=None,
        settlement_adjustment=0,
    ) -> str:
        """Atomically update a single/multi-item service invoice inside one write lock with OCC."""
        clean_inv = str(invoice_number or "").strip()
        if not clean_inv:
            raise ValueError("شماره فاکتور خدمات برای ویرایش مشخص نشده است.")
        return self.add_service_invoice(
            clean_inv,
            items,
            seller_employee_id=seller_employee_id,
            technician_employee_id=technician_employee_id,
            customer_id=customer_id,
            customer_name=customer_name,
            customer_phone=customer_phone,
            service_datetime=service_datetime,
            settlement_status=settlement_status,
            settlement_subtype=settlement_subtype,
            paid_amount=paid_amount,
            payment_type=payment_type,
            check_due_date=check_due_date,
            check_status=check_status,
            installment_plan=installment_plan,
            settlement_components=settlement_components,
            extra_cost_total=extra_cost_total,
            extra_cost_mode=extra_cost_mode,
            operator_name=operator_name,
            operator_id=operator_id,
            allow_excess_credit=allow_excess_credit,
            eval_time=eval_time,
            conflict_resolution="replace",
            expected_existing_version=expected_existing_version,
            enforce_unique_invoice=True,
            settlement_adjustment=settlement_adjustment,
        )

    def update_service_record(
        self,
        record_id,
        seller_id,
        customer_name,
        service_fee,
        side_cost,
        paid_amount,
        description,
        settlement_status=None,
        expected_row_version=None,
        qty: int = 1,
        unit_service_fee: Optional[int] = None,
    ):
        self._require_perm_if_acting("services.edit", "ویرایش خدمت")
        q = self._batch_integer(qty or 1, "تعداد خدمت", minimum=1)
        if unit_service_fee is not None:
            unit_fee = self._batch_integer(unit_service_fee, "هزینه واحد خدمت")
            service_fee = self._sqlite_integer(unit_fee * q, "هزینه کل خدمت")
        else:
            service_fee = self._batch_integer(service_fee, "هزینه خدمت")
            unit_fee = service_fee if q == 1 else (service_fee // q)
        canon_extra = self._batch_integer(side_cost, "هزینه جانبی")
        paid_amount = self._batch_integer(paid_amount, "مبلغ دریافتی")
        net_profit = self._sqlite_integer(service_fee - canon_extra, "سود خالص خدمت")
        customer_name = str(customer_name or "").strip()
        description = str(description or "").strip()
        if settlement_status in (
            settlement_domain.PROGRESS_SETTLED,
            settlement_domain.PROGRESS_UNSETTLED,
            settlement_domain.PROGRESS_PARTIAL,
            "تسویه‌شده",
            "تسویه‌نشده",
            "تسویه جزئی",
        ):
            status = settlement_domain.normalize_settlement_status_label(
                settlement_status, "", paid_amount, service_fee + canon_extra
            )
        else:
            status = (
                settlement_domain.PROGRESS_SETTLED
                if paid_amount >= service_fee + canon_extra
                else (
                    settlement_domain.PROGRESS_UNSETTLED
                    if paid_amount == 0
                    else settlement_domain.PROGRESS_PARTIAL
                )
            )
        def _tx(conn):
            self._check_row_version(conn, "service_records", record_id, expected_row_version, "خدمت")
            conn.execute(
                """
                UPDATE service_records SET seller_employee_id=?, customer_name=?,
                service_fee=?, side_cost=0, extra_cost_share=?, net_profit=?, paid_amount=?,
                settlement_status=?, description=?, qty=?, unit_service_fee=?
                WHERE id=?
            """,
                (
                    seller_id,
                    customer_name,
                    service_fee,
                    canon_extra,
                    net_profit,
                    paid_amount,
                    status,
                    description,
                    q,
                    unit_fee,
                    record_id,
                ),
            )
            inv_row = conn.execute(
                "SELECT invoice_number FROM service_records WHERE id=?",
                (record_id,),
            ).fetchone()
            if inv_row and inv_row["invoice_number"]:
                self._sync_invoice_header_after_delete_tx(conn, "service", inv_row["invoice_number"])

        self.run_write_transaction(_tx)

    def delete_service_record(self, record_id, expected_row_version=None):
        self._require_perm_if_acting("services.delete", "حذف رکورد خدمت")
        def _tx(conn):
            if expected_row_version is not None:
                self._check_row_version(conn, "service_records", record_id, expected_row_version, "خدمت")
            old = conn.execute("SELECT invoice_number FROM service_records WHERE id=?", (record_id,)).fetchone()
            if old:
                self._reanchor_before_delete_tx(conn, "service", [record_id], [old["invoice_number"]])
            conn.execute(
                "DELETE FROM installment_payments WHERE plan_id IN (SELECT id FROM installment_plans WHERE service_record_id=?)",
                (record_id,),
            )
            conn.execute("DELETE FROM installment_plans WHERE service_record_id=?", (record_id,))
            conn.execute("DELETE FROM payments WHERE ref_type='service' AND ref_id=?", (record_id,))
            conn.execute("DELETE FROM checks WHERE ref_type='service' AND ref_id=?", (record_id,))
            conn.execute("DELETE FROM service_records WHERE id=?", (record_id,))
            if old:
                self._sync_invoice_header_after_delete_tx(conn, "service", old["invoice_number"])
                self.log_audit(conn, "حذف رکورد خدمت", f"شناسه: {record_id} | فاکتور: {old['invoice_number']}")

        self.run_write_transaction(_tx)

    # --- پشتیبان‌گیری و بازیابی (REQ-2 Per-DB Scoped Backup & Collision Guard) ---
    def _get_db_entry_config(self) -> dict:
        norm_key = os.path.normcase(os.path.abspath(self.db_path))
        dbs = self.cfg.setdefault("databases", {})
        if norm_key not in dbs:
            default_bk_dir = os.path.join(os.path.dirname(os.path.abspath(self.db_path)), "Backups")
            dbs[norm_key] = {
                "auto_backup_enabled": bool(self.cfg.get("auto_backup_enabled", True)),
                "auto_backup_dir": default_bk_dir,
                "auto_backup_interval_min": int(self.cfg.get("auto_backup_interval_min", 60)),
                "auto_backup_retention_count": int(self.cfg.get("auto_backup_retention_count", 10)),
            }
        return dbs[norm_key]

    def get_db_config(self, key: str, default=None):
        norm_key = os.path.normcase(os.path.abspath(self.db_path))
        dbs = self.cfg.get("databases", {})
        if norm_key in dbs and key in dbs[norm_key]:
            return dbs[norm_key][key]
        return self.cfg.get(key, default)

    def _merge_disk_databases_into_cfg(self):
        disk_cfg = load_app_config()
        disk_dbs = disk_cfg.get("databases", {})
        dbs = self.cfg.setdefault("databases", {})
        for dbk, dbv in disk_dbs.items():
            if dbk not in dbs:
                dbs[dbk] = dbv
            elif isinstance(dbv, dict):
                for k, v in dbv.items():
                    if k not in dbs[dbk]:
                        dbs[dbk][k] = v
        return dbs

    def set_db_config(self, key: str, value, persist: bool = True):
        if persist:
            dbs = self._merge_disk_databases_into_cfg()
        else:
            dbs = self.cfg.setdefault("databases", {})
        norm_key = os.path.normcase(os.path.abspath(self.db_path))
        entry = dbs.setdefault(norm_key, {})
        entry[key] = value
        self.cfg[key] = value
        if persist:
            save_app_config(self.cfg)

    def get_automatic_backup_directory(self):
        """Return this database's configured or default Backups folder."""
        entry_dir = str(self.get_db_config("auto_backup_dir") or "").strip()
        if entry_dir:
            return os.path.abspath(entry_dir)
        database_dir = os.path.dirname(os.path.abspath(self.db_path)) or "."
        return os.path.join(database_dir, "Backups")

    def set_automatic_backup_directory(self, new_dir, persist: bool = True):
        """Validate, persist and create a new automatic backup directory for this database."""
        if not new_dir or not str(new_dir).strip():
            raise ValueError("مسیر ذخیره پشتیبان‌گیری نمی‌تواند خالی باشد.")
        target_path = os.path.abspath(str(new_dir).strip())
        os.makedirs(target_path, exist_ok=True)
        test_file = os.path.join(target_path, ".write_test")
        try:
            with open(test_file, "w") as f:
                f.write("ok")
            os.remove(test_file)
        except Exception as e:
            raise PermissionError(f"دسترسی ذخیره در پوشه انتخاب‌شده وجود ندارد: {e}")
        if persist:
            self._merge_disk_databases_into_cfg()
        self.set_db_config("auto_backup_dir", target_path, persist=False)
        self.cfg["backup_dir"] = target_path
        if persist:
            save_app_config(self.cfg)
        return target_path

    def _automatic_backup_entries(self, directory, database_name):
        """Return this database's automatic snapshots, ordered oldest first.
        Prefix-Collision Guard (REQ-2): strictly match this database's stem, preventing
        accidental collision/pruning between e.g. Daqiq and Daqiq_2 or Daqiq_3 in the same folder.
        """
        candidates = []
        if not os.path.isdir(directory):
            return candidates
        pattern = re.compile(rf"^{re.escape(database_name)}_(?:backup_)?(\d{{8}}_\d{{6}})(?:_(\d+))?\.db$")
        with os.scandir(directory) as entries:
            for entry in entries:
                if not entry.is_file() or not entry.name.endswith(".db"):
                    continue
                match = pattern.match(entry.name)
                if not match:
                    continue
                try:
                    stat = entry.stat()
                except OSError:
                    continue
                stamp_key = match.group(1)
                suffix_num = int(match.group(2) or 0)
                candidates.append((stat.st_mtime_ns, stamp_key, suffix_num, entry.name, entry.path))
        candidates.sort(key=lambda item: (item[0], item[1], item[2], item[3]))
        return [(item[0], item[3], item[4]) for item in candidates]

    def get_last_automatic_backup_timestamp(self):
        """Return this database's last successful automatic backup epoch timestamp."""
        database_key = os.path.normcase(os.path.abspath(self.db_path))
        state = self.cfg.get("auto_backup_last_success_by_db", {})
        try:
            stored = float(state.get(database_key, 0) or 0)
        except (TypeError, ValueError):
            stored = 0.0
        if stored > 0:
            return stored

        database_name = os.path.splitext(os.path.basename(self.db_path))[0]
        entries = self._automatic_backup_entries(
            self.get_automatic_backup_directory(), database_name
        )
        if not entries:
            # Backward compatibility: discover snapshots created by older versions
            # beside the database, without counting or deleting them in new rotations.
            legacy_directory = os.path.dirname(os.path.abspath(self.db_path)) or "."
            entries = self._automatic_backup_entries(legacy_directory, database_name)
        if not entries:
            return 0.0
        return max(timestamp_ns for timestamp_ns, _, _ in entries) / 1_000_000_000

    def _prune_automatic_backups(self, directory, database_name):
        """Keep at most N automatic copies scoped to this database stem; tolerate files held open by another app."""
        candidates = self._automatic_backup_entries(directory, database_name)
        keep_count = max(1, int(self.get_db_config("auto_backup_retention_count", 10) or 10))
        failed_removals = []
        for _, _, old_path in candidates[:-keep_count]:
            last_error = None
            for attempt in range(3):
                try:
                    os.remove(old_path)
                    last_error = None
                    break
                except OSError as exc:
                    last_error = exc
                    if attempt < 2:
                        # Windows antivirus/indexer handles can briefly prevent deletion.
                        time.sleep(0.15 * (attempt + 1))
            if last_error is not None:
                failed_removals.append(os.path.basename(old_path))
        return failed_removals

    def create_backup(self, custom_dir=None, automatic=False, target_file=None):
        """Create a verified SQLite copy directly at its final .db path."""
        database_path = os.path.abspath(self.db_path)
        database_name = os.path.splitext(os.path.basename(database_path))[0]

        if target_file:
            backup_file = os.path.abspath(target_file)
            if os.path.normcase(backup_file) == os.path.normcase(database_path):
                raise ValueError("مسیر فایل پشتیبان نمی‌تواند با مسیر پایگاه داده فعال یکسان باشد.")
        elif automatic:
            backup_dir = self.get_automatic_backup_directory()
            os.makedirs(backup_dir, exist_ok=True)
            stamp = datetime_format.now_utc().astimezone(datetime_format.resolve_timezone(self._display_timezone_name())).strftime("%Y%m%d_%H%M%S")
            backup_file = os.path.join(backup_dir, f"{database_name}_backup_{stamp}.db")
            suffix = 1
            while os.path.exists(backup_file):
                backup_file = os.path.join(
                    backup_dir, f"{database_name}_backup_{stamp}_{suffix:02d}.db"
                )
                suffix += 1
        else:
            target_dir = custom_dir or self.cfg.get("backup_dir") or os.path.dirname(database_path)
            os.makedirs(target_dir, exist_ok=True)
            stamp = datetime_format.now_utc().astimezone(datetime_format.resolve_timezone(self._display_timezone_name())).strftime("%Y%m%d_%H%M%S")
            backup_file = os.path.join(target_dir, f"DaqiqBackup_{stamp}.db")
            suffix = 1
            base_file = backup_file
            while os.path.exists(backup_file):
                backup_file = base_file[:-3] + f"_{suffix:02d}.db"
                suffix += 1

        backup_dir = os.path.dirname(backup_file) or "."
        os.makedirs(backup_dir, exist_ok=True)

        # Automatic copies are written directly into their final .db files:
        # no staging file and no rename/replace operation is involved.
        # For a manual overwrite, use a same-folder .db staging copy so a failed
        # overwrite never destroys the user's existing manual backup.
        write_file = backup_file
        replace_manual_target = bool(
            not automatic and target_file and os.path.exists(backup_file)
        )
        if replace_manual_target:
            stamp = datetime_format.now_utc().astimezone(datetime_format.resolve_timezone(self._display_timezone_name())).strftime("%Y%m%d_%H%M%S")
            suffix = 1
            write_file = os.path.join(
                backup_dir, f".{database_name}_manual_{stamp}_{suffix:02d}.db"
            )
            while os.path.exists(write_file):
                suffix += 1
                write_file = os.path.join(
                    backup_dir, f".{database_name}_manual_{stamp}_{suffix:02d}.db"
                )

        file_descriptor = None
        created_backup = False
        try:
            file_descriptor = os.open(
                write_file, os.O_CREAT | os.O_EXCL | os.O_WRONLY, 0o600
            )
            os.close(file_descriptor)
            file_descriptor = None
            created_backup = True

            # sqlite3.Connection as a context manager commits/rolls back but
            # does not close the OS file handle. Explicit close is essential on
            # Windows before rotation or rollback attempts to delete/rename files.
            if self.is_password_protected():
                self.sync_database()
                shutil.copyfile(database_path, write_file)

                check_db = sqlite3.connect(write_file, timeout=30)
                try:
                    check_db.execute(f"PRAGMA key = {self._quote_key(self._encryption_key)}")
                    integrity = check_db.execute("PRAGMA cipher_integrity_check").fetchall()
                    quick = check_db.execute("PRAGMA quick_check").fetchone()
                finally:
                    check_db.close()
                if (integrity and integrity[0][0] != "ok") or (not quick or quick[0] != "ok"):
                    raise sqlite3.DatabaseError(
                        "نسخه پشتیبان رمزنگاری‌شده از آزمون یکپارچگی عبور نکرد."
                    )

                plain_leak_test = sqlite3.connect(write_file, timeout=30)
                try:
                    plain_leak_test.execute("SELECT count(*) FROM sqlite_master")
                    plain_leak_test.close()
                    raise RuntimeError("خطای امنیتی نشت اطلاعات: فایل پشتیبان بدون کلید رمز قابل بازگشایی است.")
                except sqlite3.DatabaseError:
                    plain_leak_test.close()
            else:
                for backup_attempt in range(6):
                    source = sqlite3.connect(database_path, timeout=15.0)
                    destination = None
                    try:
                        source.execute("PRAGMA busy_timeout=15000")
                        destination = sqlite3.connect(write_file, timeout=15.0)
                        destination.execute("PRAGMA busy_timeout=15000")
                        source.backup(destination, pages=256, sleep=0.05)
                        destination.commit()
                        break
                    except sqlite3.OperationalError as exc:
                        err = str(exc).lower()
                        if ("locked" in err or "busy" in err) and backup_attempt < 5:
                            time.sleep(0.08 * (1.5 ** backup_attempt))
                            continue
                        raise
                    finally:
                        if destination is not None:
                            destination.close()
                        source.close()

                check_db = sqlite3.connect(write_file, timeout=30)
                try:
                    check_result = check_db.execute("PRAGMA quick_check").fetchone()
                finally:
                    check_db.close()
                if not check_result or check_result[0] != "ok":
                    raise sqlite3.DatabaseError(
                        "نسخه پشتیبان از آزمون یکپارچگی پایگاه داده SQLite عبور نکرد."
                    )

            if replace_manual_target:
                os.replace(write_file, backup_file)
                created_backup = False

            pruning_warnings = []
            if automatic:
                pruning_warnings = self._prune_automatic_backups(
                    backup_dir, database_name
                )
                if pruning_warnings:
                    # The retention cap is a hard invariant: do not keep the
                    # just-created N+1 copy when an older locked file cannot be
                    # removed. Roll back the new copy and retry at the next timer.
                    try:
                        os.remove(backup_file)
                        created_backup = False
                    except OSError as rollback_error:
                        raise OSError(
                            "حذف نسخه پشتیبان جدید برای رعایت سقف نگهداری نیز ممکن نشد؛ "
                            "لطفاً فایل‌های پوشه Backups را که در برنامه دیگری باز هستند ببندید."
                        ) from rollback_error
                    raise PermissionError(
                        "نسخه‌های قدیمی پایگاه داده در برنامه دیگری باز هستند. "
                        "برای جلوگیری از عبور تعداد نسخه‌ها از سقف تعیین‌شده، "
                        "نسخه جدید حذف شد؛ فایل‌های Backups را ببندید و تلاش مجدد انجام می‌شود."
                    )
        except Exception:
            if file_descriptor is not None:
                os.close(file_descriptor)
            if created_backup and os.path.exists(write_file):
                try:
                    os.remove(write_file)
                except OSError:
                    pass
            raise

        self.cfg["last_backup_time"] = datetime_format.now_utc_iso()
        self.cfg["backup_dir"] = os.path.dirname(database_path) or "."
        if automatic:
            database_key = os.path.normcase(database_path)
            disk_cfg = load_app_config()
            for dbk, dbv in disk_cfg.get("databases", {}).items():
                if dbk not in self.cfg.setdefault("databases", {}):
                    self.cfg["databases"][dbk] = dbv
            backup_state = dict(self.cfg.get("auto_backup_last_success_by_db", {}))
            backup_state.update(disk_cfg.get("auto_backup_last_success_by_db", {}))
            backup_state[database_key] = time.time()
            self.cfg["auto_backup_last_success_by_db"] = backup_state
            if pruning_warnings:
                self.cfg["last_backup_warning"] = (
                    "برخی نسخه‌های قدیمی به دلیل باز بودن فایل در برنامه دیگری حذف نشدند: "
                    + "، ".join(pruning_warnings)
                )
            else:
                self.cfg.pop("last_backup_warning", None)
        save_app_config(self.cfg)
        return backup_file


    def restore_backup(self, backup_file_path):
        self._ensure_writable()
        self._require_perm_if_acting("settings.edit", "بازیابی نسخه پشتیبان")
        bpath = os.path.abspath(str(backup_file_path or ""))
        if not os.path.isfile(bpath):
            raise FileNotFoundError("فایل پشتیبان انتخاب‌شده وجود ندارد.")
        if os.path.normcase(bpath) == os.path.normcase(os.path.abspath(self.db_path)):
            raise ValueError("فایل پشتیبان انتخاب‌شده نمی‌تواند همان پایگاه داده فعال باشد.")
        b_is_enc = self.is_database_file_encrypted(bpath)
        if b_is_enc and not self._encryption_key:
            raise ValueError("فایل پشتیبان رمزنگاری‌شده است؛ ابتدا رمز پایگاه داده فعلی را باز کنید.")
        chk_conn = sqlite3.connect(bpath, timeout=5.0)
        try:
            if b_is_enc:
                chk_conn.execute(f"PRAGMA key = {self._quote_key(self._encryption_key)}")
            chk_conn.execute("SELECT count(*) FROM sqlite_master").fetchone()
            qc = chk_conn.execute("PRAGMA quick_check").fetchone()
            if not qc or str(qc[0]).lower() != "ok":
                raise RuntimeError("آزمون سلامت فایل پشتیبان ناموفق بود.")
            b_ver_row = chk_conn.execute("PRAGMA user_version").fetchone()
            b_ver = int(b_ver_row[0] or 0) if b_ver_row else 0
            if b_ver != SCHEMA_VERSION:
                raise IncompatibleDatabaseError(
                    f"نسخه ساختار فایل پشتیبان ({b_ver}) با نسخه مورد نیاز برنامه {APP_VERSION} ({SCHEMA_VERSION}) سازگار نیست. "
                    "برای جلوگیری از آسیب به اطلاعات، بازیابی لغو شد و فایل‌های شما بدون تغییر باقی ماندند."
                )
        except IncompatibleDatabaseError:
            raise
        except Exception as exc:
            raise ValueError("فایل پشتیبان معتبر نیست یا رمز عبور آن با پایگاه داده فعلی سازگار نیست.") from exc
        finally:
            try:
                chk_conn.close()
            except Exception:
                pass
        self.create_backup()
        self._close_cached_conn()
        self.sync_database()
        for ext in ("-wal", "-shm"):
            wal_file = self.db_path + ext
            if os.path.exists(wal_file):
                try:
                    os.remove(wal_file)
                except OSError:
                    pass
        shutil.copyfile(bpath, self.db_path)
        for ext in ("-wal", "-shm"):
            wal_file = self.db_path + ext
            if os.path.exists(wal_file):
                try:
                    os.remove(wal_file)
                except OSError:
                    pass
        if not self.is_password_protected():
            self._encryption_key = None
        self.init_db()
        self._normalize_application_config()

    # =========================================================================
    # مدیریت رمز و امنیت پایگاه داده با استاندارد SQLCipher (AES-256)
    # =========================================================================
    def is_password_protected(self) -> bool:
        """Return True if this database has true file-level encryption enabled."""
        return self.is_database_file_encrypted(self.db_path)

    def is_startup_password_prompt_required(self) -> bool:
        """Return True if password prompt is strictly required on startup."""
        if not self.is_password_protected():
            return False
        key = self._encryption_key
        if not key:
            stored = SecureCredentialStore.retrieve_database_credential(self.db_path)
            if stored and self._verify_key_on_file(stored):
                key = stored
            else:
                return True
        try:
            conn = sqlite3.connect(self.db_path, timeout=5.0)
            try:
                conn.execute(f"PRAGMA key = {self._quote_key(key)}")
                row = conn.execute("SELECT value FROM settings WHERE key='db_require_startup_password'").fetchone()
            finally:
                conn.close()
            if row:
                return str(row[0]).strip() != "0"
        except Exception:
            return True
        return False

    def self_heal_vault_credential(self, valid_password: str):
        """Self-heal .secure_vault.dat if auto-unlock is enabled for this database (REQ-5).
        Recreates/updates vault entry without touching other databases, even if vault was deleted/corrupted.
        """
        if not self.is_password_protected() or not valid_password:
            return
        try:
            conn = sqlite3.connect(self.db_path, timeout=5.0)
            try:
                conn.execute(f"PRAGMA key = {self._quote_key(valid_password)}")
                row = conn.execute("SELECT value FROM settings WHERE key='db_require_startup_password'").fetchone()
            finally:
                conn.close()
            prompt_required = str(row[0]).strip() != "0" if row else True
            if not prompt_required:
                SecureCredentialStore.store_database_credential(self.db_path, valid_password)
            else:
                SecureCredentialStore.purge_database_credential(self.db_path)
        except Exception:
            pass

    def verify_database_password(self, raw_password: str) -> bool:
        """Verify provided password against SQLCipher encryption key."""
        clean_pwd = str(raw_password or "")
        if not self.is_password_protected():
            return clean_pwd.strip() == ""
        eff_pwd = ""
        if self._verify_key_on_file(clean_pwd):
            eff_pwd = clean_pwd
        elif clean_pwd.strip() != clean_pwd and self._verify_key_on_file(clean_pwd.strip()):
            eff_pwd = clean_pwd.strip()
        if eff_pwd:
            self._close_cached_conn()
            self._encryption_key = eff_pwd
            try:
                self.init_db()
                self._normalize_application_config()
            except Exception:
                pass
            self.self_heal_vault_credential(eff_pwd)
            return True
        return False

    def can_auto_unlock_locally(self) -> bool:
        """Return True if this database can be unlocked without interactive prompt."""
        if not self.is_password_protected():
            return True
        stored = SecureCredentialStore.retrieve_database_credential(self.db_path)
        if stored and self._verify_key_on_file(stored):
            try:
                conn = sqlite3.connect(self.db_path, timeout=5.0)
                try:
                    conn.execute(f"PRAGMA key = {self._quote_key(stored)}")
                    row = conn.execute("SELECT value FROM settings WHERE key='db_require_startup_password'").fetchone()
                finally:
                    conn.close()
                if row and str(row[0]).strip() == "0":
                    return True
            except Exception:
                pass
        return False

    def auto_unlock_if_permitted(self) -> bool:
        """Attempt seamless auto-unlock using OS-protected credentials if permitted (REQ-4, REQ-5)."""
        if not self.is_password_protected():
            return True
        stored = SecureCredentialStore.retrieve_database_credential(self.db_path)
        if not stored:
            return False
        if not self.verify_database_password(stored):
            return False
        if self.is_startup_password_prompt_required():
            self._close_cached_conn()
            self._encryption_key = None
            SecureCredentialStore.purge_database_credential(self.db_path)
            return False
        return True

    def set_database_password(self, new_password: str, require_startup_prompt: bool = True):
        """Encrypt an unencrypted database with true SQLCipher AES-256."""
        self._ensure_writable()
        self._require_perm_if_acting("settings.edit", "تنظیم رمز پایگاه داده")
        clean_pwd = str(new_password or "").strip()
        if not clean_pwd:
            raise ValueError("رمز عبور پایگاه داده نمی‌تواند خالی باشد.")
        if self.is_password_protected():
            raise ValueError("پایگاه داده در حال حاضر دارای رمز عبور است.")

        self._close_cached_conn()
        self.sync_database()

        dir_name = os.path.dirname(self.db_path) or "."
        temp_enc = os.path.join(dir_name, f".{os.path.basename(self.db_path)}.enc.tmp")
        if os.path.exists(temp_enc):
            try:
                os.remove(temp_enc)
            except OSError:
                pass

        try:
            conn = sqlite3.connect(self.db_path, timeout=30)
            try:
                uv_row = conn.execute("PRAGMA user_version").fetchone()
                src_uv = int(uv_row[0] or SCHEMA_VERSION) if uv_row else SCHEMA_VERSION
                conn.execute(f"ATTACH DATABASE {self._quote_key(temp_enc)} AS encrypted KEY {self._quote_key(clean_pwd)}")
                conn.execute("SELECT sqlcipher_export('encrypted')")
                conn.execute("DETACH DATABASE encrypted")
            finally:
                conn.close()

            test_conn = sqlite3.connect(temp_enc, timeout=30)
            try:
                test_conn.execute(f"PRAGMA key = {self._quote_key(clean_pwd)}")
                test_conn.execute(f"PRAGMA user_version = {src_uv}")
                test_conn.commit()
                integrity = test_conn.execute("PRAGMA cipher_integrity_check").fetchall()
                quick = test_conn.execute("PRAGMA quick_check").fetchone()
            finally:
                test_conn.close()

            if (integrity and integrity[0][0] != "ok") or (not quick or quick[0] != "ok"):
                raise RuntimeError("خطا در آزمون یکپارچگی پایگاه داده رمزنگاری‌شده.")

            for ext in ("-wal", "-shm"):
                wal_path = self.db_path + ext
                if os.path.exists(wal_path):
                    try:
                        os.remove(wal_path)
                    except OSError:
                        pass

            import gc
            gc.collect()
            os.replace(temp_enc, self.db_path)
            self._encryption_key = clean_pwd
            self.set_setting("db_require_startup_password", "1" if require_startup_prompt else "0")
            if not require_startup_prompt:
                SecureCredentialStore.store_database_credential(self.db_path, clean_pwd)
            else:
                SecureCredentialStore.purge_database_credential(self.db_path)
            self.cfg.pop("local_db_unlock_tokens", None)
            save_app_config(self.cfg)
        finally:
            if os.path.exists(temp_enc):
                try:
                    os.remove(temp_enc)
                except OSError:
                    pass

    def change_database_password(self, old_password: str, new_password: str, require_startup_prompt: bool = None):
        """Change the password on an encrypted database using SQLCipher PRAGMA rekey."""
        self._ensure_writable()
        self._require_perm_if_acting("settings.edit", "تغییر رمز پایگاه داده")
        if not self.is_password_protected():
            raise ValueError("این پایگاه داده رمز ندارد؛ از گزینه تعیین رمز استفاده کنید.")
        clean_old = str(old_password or "").strip()
        clean_new = str(new_password or "").strip()
        if not clean_new:
            raise ValueError("رمز عبور جدید پایگاه داده نمی‌تواند خالی باشد.")
        if not self.verify_database_password(clean_old):
            raise ValueError("رمز عبور فعلی پایگاه داده نادرست است.")

        self._close_cached_conn()
        self.sync_database()

        conn = sqlite3.connect(self.db_path, timeout=30)
        try:
            conn.execute(f"PRAGMA key = {self._quote_key(clean_old)}")
            conn.execute(f"PRAGMA rekey = {self._quote_key(clean_new)}")
        finally:
            conn.close()

        test_conn = sqlite3.connect(self.db_path, timeout=30)
        try:
            test_conn.execute(f"PRAGMA key = {self._quote_key(clean_new)}")
            quick = test_conn.execute("PRAGMA quick_check").fetchone()
            if not quick or quick[0] != "ok":
                raise RuntimeError("خطا در یکپارچگی پس از تغییر رمز پایگاه داده.")
        finally:
            test_conn.close()

        self._encryption_key = clean_new
        if require_startup_prompt is not None:
            self.set_setting("db_require_startup_password", "1" if require_startup_prompt else "0")
        if not self.is_startup_password_prompt_required():
            SecureCredentialStore.store_database_credential(self.db_path, clean_new)
        else:
            SecureCredentialStore.purge_database_credential(self.db_path)
        self.cfg.pop("local_db_unlock_tokens", None)
        save_app_config(self.cfg)

    def remove_database_password(self, current_password: str):
        """Decrypt an encrypted database back to plain SQLite."""
        self._ensure_writable()
        self._require_perm_if_acting("settings.edit", "حذف رمز پایگاه داده")
        if not self.is_password_protected():
            return
        clean_cur = str(current_password or "").strip()
        if not self.verify_database_password(clean_cur):
            raise ValueError("رمز عبور فعلی پایگاه داده نادرست است.")

        self._close_cached_conn()
        self.sync_database()

        dir_name = os.path.dirname(self.db_path) or "."
        temp_dec = os.path.join(dir_name, f".{os.path.basename(self.db_path)}.plain.tmp")
        if os.path.exists(temp_dec):
            try:
                os.remove(temp_dec)
            except OSError:
                pass

        try:
            conn = sqlite3.connect(self.db_path, timeout=30)
            try:
                conn.execute(f"PRAGMA key = {self._quote_key(clean_cur)}")
                uv_row = conn.execute("PRAGMA user_version").fetchone()
                src_uv = int(uv_row[0] or SCHEMA_VERSION) if uv_row else SCHEMA_VERSION
                conn.execute(f"ATTACH DATABASE {self._quote_key(temp_dec)} AS plaintext KEY ''")
                conn.execute("SELECT sqlcipher_export('plaintext')")
                conn.execute("DETACH DATABASE plaintext")
            finally:
                conn.close()

            test_conn = sqlite3.connect(temp_dec, timeout=30)
            try:
                test_conn.execute(f"PRAGMA user_version = {src_uv}")
                test_conn.commit()
                quick = test_conn.execute("PRAGMA quick_check").fetchone()
            finally:
                test_conn.close()

            if not quick or quick[0] != "ok":
                raise RuntimeError("خطا در آزمون یکپارچگی نسخه غیررمزنگاری‌شده.")

            for ext in ("-wal", "-shm"):
                wal_path = self.db_path + ext
                if os.path.exists(wal_path):
                    try:
                        os.remove(wal_path)
                    except OSError:
                        pass

            import gc
            gc.collect()
            os.replace(temp_dec, self.db_path)
            self._encryption_key = None
            SecureCredentialStore.purge_database_credential(self.db_path)
            self.cfg.pop("local_db_unlock_tokens", None)
            save_app_config(self.cfg)
            self.set_setting("db_require_startup_password", "0")
        finally:
            if os.path.exists(temp_dec):
                try:
                    os.remove(temp_dec)
                except OSError:
                    pass

    def set_startup_password_prompt_required(self, required: bool):
        """Toggle whether password is required on application startup."""
        self._ensure_writable()
        self._require_perm_if_acting("settings.edit", "تغییر وضعیت درخواست رمز در شروع")
        req_str = "1" if required else "0"
        self.set_setting("db_require_startup_password", req_str)
        if required:
            SecureCredentialStore.purge_database_credential(self.db_path)
        elif self._encryption_key:
            SecureCredentialStore.store_database_credential(self.db_path, self._encryption_key)
        self.cfg.pop("local_db_unlock_tokens", None)
        save_app_config(self.cfg)

    # =========================================================================
    # مشتریان، فروش اقساطی و آمار نموداری
    # =========================================================================
    @staticmethod
    def build_installment_schedule(
        financed_amount: int,
        count: int,
        start_due_date: str,
        interval_days: int = 30,
        cal_type: Optional[str] = None,
    ) -> list[dict]:
        """Build an exact integer installment schedule putting division remainder onto the final installment."""
        total = int(financed_amount)
        if total < 0:
            raise ValueError("مبلغ اقساط نمی‌تواند منفی باشد.")
        n = int(count)
        if n <= 0:
            raise ValueError("تعداد اقساط باید بزرگ‌تر از صفر باشد.")
        step_days = int(interval_days)
        if step_days <= 0:
            raise ValueError("فاصله زمانی اقساط باید حداقل یک روز باشد.")
        start_date = str(start_due_date or "").strip()
        if not start_date:
            raise ValueError("تاریخ سررسید قسط اول وارد نشده است.")

        from datetime import timedelta

        active_cal = cal_type or datetime_format.CALENDAR_JALALI
        base_greg = datetime_format.parse_date_to_gregorian(start_date, fallback_cal=active_cal)
        base_amt, remainder = divmod(total, n)
        rows = []
        for idx in range(n):
            amt = base_amt + (remainder if idx == n - 1 else 0)
            if base_greg is not None:
                target_g = base_greg + timedelta(days=idx * step_days)
                due = target_g.isoformat()
            else:
                due = start_date
            rows.append({
                "installment_no": idx + 1,
                "due_date": due,
                "due_amount": int(amt),
            })
        return rows

    def get_or_create_customer(
        self,
        name: str,
        phone: str = "",
        national_id: str = "",
        address: str = "",
        notes: str = "",
        *,
        conn=None,
        operator_name: str = "",
    ) -> int:
        clean_name = str(name or "").strip()
        if not clean_name:
            raise ValueError("نام مشتری نمی‌تواند خالی باشد.")
        clean_phone = str(phone or "").strip()
        clean_nid = str(national_id or "").strip()
        clean_addr = str(address or "").strip()
        clean_notes = str(notes or "").strip()
        mod_by = str(operator_name or "").strip()
        mod_at = datetime_format.now_utc_iso()

        def _resolve(connection):
            if clean_phone:
                row = connection.execute(
                    "SELECT id FROM customers WHERE name=? AND phone=? ORDER BY id DESC LIMIT 1",
                    (clean_name, clean_phone),
                ).fetchone()
            else:
                row = connection.execute(
                    "SELECT id FROM customers WHERE name=? ORDER BY id DESC LIMIT 1",
                    (clean_name,),
                ).fetchone()
            if row:
                return int(row["id"])
            cur = connection.execute(
                """
                INSERT INTO customers (name, phone, notes, national_id, address, last_modified_by, last_modified_at)
                VALUES (?, ?, ?, ?, ?, ?, ?)
                """,
                (clean_name, clean_phone, clean_notes, clean_nid, clean_addr, mod_by, mod_at),
            )
            return int(cur.lastrowid)

        if conn is not None:
            return _resolve(conn)
        return self.run_write_transaction(_resolve)

    def add_customer(
        self,
        name: str,
        phone: str = "",
        national_id: str = "",
        address: str = "",
        notes: str = "",
        operator_name: str = "",
    ) -> int:
        self._require_perm_if_acting("customers.create", "ثبت مشتری")
        clean_name = str(name or "").strip()
        if not clean_name:
            raise ValueError("نام مشتری را وارد کنید.")
        mod_by = str(operator_name or "").strip()
        mod_at = datetime_format.now_utc_iso()

        def _tx(conn):
            cur = conn.execute(
                """
                INSERT INTO customers (name, phone, notes, national_id, address, last_modified_by, last_modified_at)
                VALUES (?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    clean_name,
                    str(phone or "").strip(),
                    str(notes or "").strip(),
                    str(national_id or "").strip(),
                    str(address or "").strip(),
                    mod_by,
                    mod_at,
                ),
            )
            cid = int(cur.lastrowid)
            self.log_audit(conn, "ثبت مشتری جدید", f"شناسه: {cid} | نام: {clean_name}")
            return cid

        return self.run_write_transaction(_tx)

    def update_customer(
        self,
        customer_id: int,
        name: str,
        phone: str = "",
        national_id: str = "",
        address: str = "",
        notes: str = "",
        operator_name: str = "",
        expected_row_version: Optional[int] = None,
    ) -> None:
        cid = self._batch_integer(customer_id, "شناسه مشتری", minimum=1)
        self._require_perm_if_acting("customers.edit", "ویرایش مشتری")
        clean_name = str(name or "").strip()
        if not clean_name:
            raise ValueError("نام مشتری نمی‌تواند خالی باشد.")
        mod_by = str(operator_name or "").strip()
        mod_at = datetime_format.now_utc_iso()

        def _tx(conn):
            if expected_row_version is not None:
                self._check_row_version(conn, "customers", cid, expected_row_version, "مشتری")
            conn.execute(
                """
                UPDATE customers
                SET name=?, phone=?, national_id=?, address=?, notes=?,
                    last_modified_by=?, last_modified_at=?
                WHERE id=?
                """,
                (
                    clean_name,
                    str(phone or "").strip(),
                    str(national_id or "").strip(),
                    str(address or "").strip(),
                    str(notes or "").strip(),
                    mod_by,
                    mod_at,
                    cid,
                ),
            )
            self.log_audit(conn, "ویرایش مشتری", f"شناسه: {cid} | نام: {clean_name}")

        self.run_write_transaction(_tx)

    def _delete_customers_tx(self, conn, cids: list[int], delete_related_data: bool = False) -> int:
        if not cids:
            return 0
        marks = ",".join("?" for _ in cids)
        if not delete_related_data:
            active_plan = conn.execute(
                f"SELECT id FROM installment_plans WHERE customer_id IN ({marks}) AND status='active' LIMIT 1",
                cids,
            ).fetchone()
            if active_plan:
                raise ValueError(
                    "این مشتری دارای طرح فروش اقساطی فعال است. ابتدا اقساط تسویه یا همراه با سوابق مرتبط حذف شود."
                )
            conn.execute(f"UPDATE sales SET customer_id=NULL WHERE customer_id IN ({marks})", cids)
            conn.execute(f"UPDATE service_records SET customer_id=NULL WHERE customer_id IN ({marks})", cids)
            conn.execute(f"UPDATE installment_plans SET customer_id=NULL WHERE customer_id IN ({marks})", cids)
            conn.execute(f"UPDATE checks SET customer_id=NULL WHERE customer_id IN ({marks})", cids)
            conn.execute(f"UPDATE proforma_invoices SET customer_id=NULL WHERE customer_id IN ({marks})", cids)
        else:
            sale_rows = conn.execute(
                f"SELECT id, invoice_number, batch_id, qty FROM sales WHERE customer_id IN ({marks}) ORDER BY id DESC",
                cids,
            ).fetchall()
            sale_ids = [int(r["id"]) for r in sale_rows]
            sale_invs = {str(r["invoice_number"] or "").strip() for r in sale_rows if str(r["invoice_number"] or "").strip()}
            for sr in sale_rows:
                conn.execute(
                    "UPDATE batches SET sold_qty=MAX(0, sold_qty-?), remaining_qty=remaining_qty+? WHERE id=?",
                    (int(sr["qty"]), int(sr["qty"]), int(sr["batch_id"])),
                )
            if sale_ids:
                s_marks = ",".join("?" for _ in sale_ids)
                conn.execute(
                    f"DELETE FROM installment_payments WHERE plan_id IN (SELECT id FROM installment_plans WHERE sale_id IN ({s_marks}))",
                    sale_ids,
                )
                conn.execute(f"DELETE FROM installment_plans WHERE sale_id IN ({s_marks})", sale_ids)
                conn.execute(f"DELETE FROM payments WHERE ref_type='sale' AND ref_id IN ({s_marks})", sale_ids)
                conn.execute(f"DELETE FROM checks WHERE ref_type='sale' AND ref_id IN ({s_marks})", sale_ids)
                conn.execute(f"DELETE FROM sales WHERE id IN ({s_marks})", sale_ids)
            for inv_no in sale_invs:
                if int(conn.execute("SELECT COUNT(*) FROM sales WHERE invoice_number=?", (inv_no,)).fetchone()[0] or 0) == 0:
                    conn.execute("DELETE FROM checks WHERE ref_type='sale' AND invoice_number=?", (inv_no,))
                    conn.execute("DELETE FROM settlement_bundles WHERE ref_type='sale' AND invoice_number=?", (inv_no,))
                    conn.execute("DELETE FROM payment_events WHERE ref_type='sale' AND invoice_number=?", (inv_no,))
                    conn.execute("DELETE FROM invoice_headers WHERE invoice_kind='sale' AND invoice_number=?", (inv_no,))

            srv_rows = conn.execute(
                f"SELECT id, invoice_number FROM service_records WHERE customer_id IN ({marks})",
                cids,
            ).fetchall()
            srv_ids = [int(r["id"]) for r in srv_rows]
            srv_invs = {str(r["invoice_number"] or "").strip() for r in srv_rows if str(r["invoice_number"] or "").strip()}
            if srv_ids:
                v_marks = ",".join("?" for _ in srv_ids)
                conn.execute(
                    f"DELETE FROM installment_payments WHERE plan_id IN (SELECT id FROM installment_plans WHERE service_record_id IN ({v_marks}))",
                    srv_ids,
                )
                conn.execute(f"DELETE FROM installment_plans WHERE service_record_id IN ({v_marks})", srv_ids)
                conn.execute(f"DELETE FROM payments WHERE ref_type='service' AND ref_id IN ({v_marks})", srv_ids)
                conn.execute(f"DELETE FROM checks WHERE ref_type='service' AND ref_id IN ({v_marks})", srv_ids)
                conn.execute(f"DELETE FROM service_records WHERE id IN ({v_marks})", srv_ids)
            for inv_no in srv_invs:
                if int(conn.execute("SELECT COUNT(*) FROM service_records WHERE invoice_number=?", (inv_no,)).fetchone()[0] or 0) == 0:
                    conn.execute("DELETE FROM checks WHERE ref_type='service' AND invoice_number=?", (inv_no,))
                    conn.execute("DELETE FROM settlement_bundles WHERE ref_type='service' AND invoice_number=?", (inv_no,))
                    conn.execute("DELETE FROM payment_events WHERE ref_type='service' AND invoice_number=?", (inv_no,))
                    conn.execute("DELETE FROM invoice_headers WHERE invoice_kind='service' AND invoice_number=?", (inv_no,))

            conn.execute(
                f"DELETE FROM installment_payments WHERE plan_id IN (SELECT id FROM installment_plans WHERE customer_id IN ({marks}))",
                cids,
            )
            conn.execute(f"DELETE FROM installment_plans WHERE customer_id IN ({marks})", cids)
            conn.execute(f"DELETE FROM checks WHERE customer_id IN ({marks})", cids)
            pf_nums = [
                str(r["proforma_number"] or "").strip()
                for r in conn.execute(
                    f"SELECT proforma_number FROM proforma_invoices WHERE customer_id IN ({marks})",
                    cids,
                ).fetchall()
                if str(r["proforma_number"] or "").strip()
            ]
            if pf_nums:
                p_marks = ",".join("?" for _ in pf_nums)
                conn.execute(f"DELETE FROM settlement_bundles WHERE ref_type='proforma' AND invoice_number IN ({p_marks})", pf_nums)
                conn.execute(f"DELETE FROM payment_events WHERE ref_type='proforma' AND invoice_number IN ({p_marks})", pf_nums)
            conn.execute(f"DELETE FROM payment_events WHERE ref_type='party' AND party_id IN ({marks})", cids)
            conn.execute(
                f"DELETE FROM proforma_items WHERE proforma_id IN (SELECT id FROM proforma_invoices WHERE customer_id IN ({marks}))",
                cids,
            )
            conn.execute(f"DELETE FROM proforma_invoices WHERE customer_id IN ({marks})", cids)

        cur = conn.execute(f"DELETE FROM customers WHERE id IN ({marks})", cids)
        return int(cur.rowcount or 0)

    def delete_customer(
        self,
        customer_id: int,
        delete_related_data: bool = False,
        expected_row_version: Optional[int] = None,
    ) -> None:
        cid = self._batch_integer(customer_id, "شناسه مشتری", minimum=1)
        self._require_perm_if_acting("customers.delete", "حذف مشتری")

        def _tx(conn):
            if expected_row_version is not None:
                self._check_row_version(conn, "customers", cid, expected_row_version, "مشتری")
            self._delete_customers_tx(conn, [cid], delete_related_data=bool(delete_related_data))
            self.log_audit(conn, "حذف مشتری", f"شناسه مشتری: {cid} | حذف سوابق: {bool(delete_related_data)}")

        self.run_write_transaction(_tx)

    def _create_installment_plan_tx(
        self,
        conn,
        *,
        sale_id: Optional[int] = None,
        customer_id: int,
        total_bill: int,
        down_payment: int,
        count: int,
        start_due_date: str,
        interval_days: int = 30,
        notes: str = "",
        operator_name: str = "",
        cal_type: Optional[str] = None,
        first_installment_paid: bool = False,
        sale_date: str = "",
        ref_type: str = "sale",
        service_record_id: Optional[int] = None,
    ) -> dict:
        clean_ref_type = "service" if str(ref_type or "sale").strip().lower() == "service" else "sale"
        financed = self._sqlite_integer(total_bill - down_payment, "مبلغ باقی‌مانده اقساط")
        if financed <= 0:
            raise ValueError("مبلغ تقسیط‌شده باید بیشتر از صفر باشد.")
        schedule = self.build_installment_schedule(
            financed_amount=financed,
            count=count,
            start_due_date=start_due_date,
            interval_days=interval_days,
            cal_type=cal_type,
        )
        mod_by = str(operator_name or "").strip()
        mod_at = datetime_format.now_utc_iso()
        first_paid_flag = bool(first_installment_paid)
        first_paid_amt = int(schedule[0]["due_amount"]) if (first_paid_flag and schedule) else 0
        start_due_date = self._canon_greg(start_due_date, conn=conn, default_today=True)
        paid_date_first = self._canon_greg(sale_date or start_due_date, conn=conn, default_today=True)
        plan_status = "completed" if (first_paid_flag and len(schedule) == 1) else "active"
        due_tz = self._active_timezone_name(conn=conn)
        cur = conn.execute(
            """
            INSERT INTO installment_plans (
                sale_id, customer_id, total_bill, down_payment, financed_amount,
                installment_count, interval_days, start_due_date, status, notes,
                last_modified_by, last_modified_at, first_installment_paid,
                ref_type, service_record_id, due_timezone
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (
                sale_id,
                customer_id,
                total_bill,
                down_payment,
                financed,
                count,
                interval_days,
                start_due_date,
                plan_status,
                notes,
                mod_by,
                mod_at,
                1 if first_paid_flag else 0,
                clean_ref_type,
                service_record_id,
                due_tz,
            ),
        )
        plan_id = int(cur.lastrowid)
        rows_to_insert = []
        for idx, item in enumerate(schedule):
            is_first_paid = (idx == 0 and first_paid_flag)
            rows_to_insert.append((
                plan_id,
                item["installment_no"],
                item["due_date"],
                item["due_amount"],
                item["due_amount"] if is_first_paid else 0,
                paid_date_first if is_first_paid else "",
                "paid" if is_first_paid else "pending",
                ("پرداخت قسط اول هنگام ثبت خدمت" if clean_ref_type == "service" else "پرداخت قسط اول هنگام خرید") if is_first_paid else "",
                mod_by,
                mod_at,
                due_tz,
            ))
        conn.executemany(
            """
            INSERT INTO installment_payments (
                plan_id, installment_no, due_date, due_amount, paid_amount, paid_date,
                status, notes, last_modified_by, last_modified_at, due_timezone
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            rows_to_insert,
        )
        return {
            "plan_id": plan_id,
            "first_paid_amount": first_paid_amt,
            "plan_status": plan_status,
        }

    def pay_installment(
        self,
        installment_id: int,
        pay_amount: int,
        payment_date: str,
        notes: str = "",
        operator_name: str = "",
        expected_row_version: Optional[int] = None,
        operator_id: Optional[int] = None,
        eval_time: Any = None,
        variance_choice: str = "",
    ) -> dict:
        iid = self._batch_integer(installment_id, "شناسه قسط", minimum=1)
        self._require_perm_if_acting(("customers.edit", "sales.edit"), "پرداخت قسط مشتری")
        amt = self._batch_integer(pay_amount, "مبلغ پرداختی قسط", minimum=1)
        p_date = self._canon_greg(payment_date)
        if not p_date:
            raise ValueError("تاریخ پرداخت قسط مشخص نشده است.")
        clean_notes = str(notes or "").strip()
        vchoice_raw = str(variance_choice or "").strip()
        mod_by = str(operator_name or "").strip()
        mod_at = datetime_format.now_utc_iso()

        def _tx(conn):
            if expected_row_version is not None:
                self._check_row_version(conn, "installment_payments", iid, expected_row_version, "قسط")
            row = conn.execute(
                """
                SELECT ip.*, p.sale_id, p.service_record_id, COALESCE(p.ref_type, 'sale') AS ref_type, p.customer_id
                FROM installment_payments ip
                JOIN installment_plans p ON p.id = ip.plan_id
                WHERE ip.id=?
                """,
                (iid,),
            ).fetchone()
            if not row:
                raise ValueError("قسط انتخاب‌شده یافت نشد.")
            rem_due = int(row["due_amount"]) - int(row["paid_amount"])
            if rem_due <= 0:
                raise ValueError("این قسط قبلاً به‌طور کامل تسویه شده است.")
            adj_events = []
            obl_delta = 0
            new_due_amt = int(row["due_amount"])
            inst_apply_amt = amt
            allow_excess = False
            if amt > rem_due:
                if not vchoice_raw:
                    raise ValueError(
                        f"مبلغ پرداختی ({amt:,} تومان) نمی‌تواند از مانده همین قسط ({rem_due:,} تومان) بیشتر باشد."
                    )
                resolved_vc = pricing_domain.normalize_variance_choice(vchoice_raw, amt - rem_due)
                excess = amt - rem_due
                if resolved_vc == pricing_domain.CHOICE_SETTLED_CREDIT:
                    inst_apply_amt = rem_due
                    allow_excess = True
                    adj_events.append(
                        settlement_domain.PaymentEvent(
                            event_type=settlement_domain.EVENT_OVERPAYMENT_CREDIT,
                            method=settlement_domain.METHOD_INSTALLMENT,
                            amount=excess,
                            affects_settled=1,
                            direction=settlement_domain.DIRECTION_RECEIVABLE,
                            operator_id=operator_id,
                            operator_name=mod_by,
                            note=f"طلب مازاد پرداخت قسط #{row['installment_no']}: {excess:,} ت",
                            installment_slot_id=f"cust_{iid}",
                        ).to_dict()
                    )
                else:
                    new_due_amt += excess
                    obl_delta = excess
                    adj_events.append(
                        settlement_domain.PaymentEvent(
                            event_type=settlement_domain.EVENT_ADJUSTMENT,
                            method=settlement_domain.METHOD_INSTALLMENT,
                            amount=excess,
                            affects_settled=0,
                            direction=settlement_domain.DIRECTION_RECEIVABLE,
                            operator_id=operator_id,
                            operator_name=mod_by,
                            note=f"تشدید قسط #{row['installment_no']}: {excess:,} ت",
                            installment_slot_id=f"cust_{iid}",
                        ).to_dict()
                    )
            elif amt < rem_due and vchoice_raw and pricing_domain.normalize_variance_choice(vchoice_raw, amt - rem_due) == pricing_domain.CHOICE_DISCOUNT:
                disc_amt = rem_due - amt
                new_due_amt = int(row["paid_amount"]) + amt
                obl_delta = -disc_amt
                adj_events.append(
                    settlement_domain.PaymentEvent(
                        event_type=settlement_domain.EVENT_ADJUSTMENT,
                        method=settlement_domain.METHOD_INSTALLMENT,
                        amount=disc_amt,
                        affects_settled=0,
                        direction=settlement_domain.DIRECTION_RECEIVABLE,
                        operator_id=operator_id,
                        operator_name=mod_by,
                        note=f"تخفیف تسویه قسط #{row['installment_no']}: {disc_amt:,} ت",
                        installment_slot_id=f"cust_{iid}",
                    ).to_dict()
                )
            new_paid = int(row["paid_amount"]) + inst_apply_amt
            new_status = "paid" if new_paid >= new_due_amt else "partial"
            merged_note = clean_notes or str(row["notes"] or "")
            conn.execute(
                """
                UPDATE installment_payments
                SET due_amount=?, paid_amount=?, paid_date=?, status=?, notes=?,
                    last_modified_by=?, last_modified_at=?
                WHERE id=?
                """,
                (new_due_amt, new_paid, p_date, new_status, merged_note, mod_by, mod_at, iid),
            )
            plan_ref_type = str(row["ref_type"] or "sale")
            inv_no = ""
            primary_ref_id = 0
            if plan_ref_type == "service" and row["service_record_id"] is not None:
                srv_id = int(row["service_record_id"])
                primary_ref_id = srv_id
                srv_row = conn.execute(
                    "SELECT invoice_number, service_fee, paid_amount, COALESCE(extra_cost_share, 0) AS extra_cost_share FROM service_records WHERE id=?",
                    (srv_id,),
                ).fetchone()
                if srv_row:
                    inv_no = str(srv_row["invoice_number"] or "").strip()
                    srv_extra = int(srv_row["extra_cost_share"] or 0)
                    new_srv_paid = min(int(srv_row["service_fee"]) + srv_extra, int(srv_row["paid_amount"]) + inst_apply_amt)
                    srv_status = normalize_settlement_status_label("", paid_amount=new_srv_paid, total_amount=int(srv_row["service_fee"]) + srv_extra)
                    srv_sub = resolve_detailed_settlement_subtype("installment", srv_status, is_purchase=False)
                    new_net_prof = self._sqlite_integer(int(srv_row["service_fee"]) - srv_extra, "سود خالص خدمت")
                    conn.execute(
                        "UPDATE service_records SET paid_amount=?, net_profit=?, settlement_status=?, settlement_subtype=? WHERE id=?",
                        (new_srv_paid, new_net_prof, srv_status, srv_sub, srv_id),
                    )
                conn.execute(
                    "INSERT INTO payments (ref_type, ref_id, amount, payment_date, notes) VALUES ('service', ?, ?, ?, ?)",
                    (srv_id, amt, p_date.split(" ")[0], f"پرداخت قسط شماره {row['installment_no']}"),
                )
                if inv_no:
                    hdr = conn.execute(
                        "SELECT id, total_amount, paid_amount FROM invoice_headers WHERE invoice_kind='service' AND invoice_number=?",
                        (inv_no,),
                    ).fetchone()
                    if hdr:
                        h_paid = min(int(hdr["total_amount"]), int(hdr["paid_amount"]) + inst_apply_amt)
                        h_st = normalize_settlement_status_label("", paid_amount=h_paid, total_amount=int(hdr["total_amount"]))
                        h_sub = resolve_detailed_settlement_subtype("installment", h_st, is_purchase=False)
                        conn.execute(
                            "UPDATE invoice_headers SET paid_amount=?, settlement_status=?, settlement_subtype=?, last_modified_by=?, last_modified_at=? WHERE id=?",
                            (h_paid, h_st, h_sub, mod_by, mod_at, int(hdr["id"])),
                        )
            elif row["sale_id"] is not None:
                sale_id = int(row["sale_id"])
                primary_ref_id = sale_id
                sale_row = conn.execute(
                    "SELECT invoice_number, total_amount, paid_amount FROM sales WHERE id=?", (sale_id,)
                ).fetchone()
                if sale_row:
                    inv_no = str(sale_row["invoice_number"] or "").strip()
                    new_sale_paid = min(int(sale_row["total_amount"]), int(sale_row["paid_amount"]) + inst_apply_amt)
                    sale_status = normalize_settlement_status_label("", paid_amount=new_sale_paid, total_amount=int(sale_row["total_amount"]))
                    sale_sub = resolve_detailed_settlement_subtype("installment", sale_status, is_purchase=False)
                    conn.execute(
                        "UPDATE sales SET paid_amount=?, settlement_status=?, settlement_subtype=? WHERE id=?",
                        (new_sale_paid, sale_status, sale_sub, sale_id),
                    )
                conn.execute(
                    "INSERT INTO payments (ref_type, ref_id, amount, payment_date, notes) VALUES ('sale', ?, ?, ?, ?)",
                    (sale_id, amt, p_date.split(" ")[0], f"پرداخت قسط شماره {row['installment_no']}"),
                )
                if inv_no:
                    hdr = conn.execute(
                        "SELECT id, total_amount, paid_amount FROM invoice_headers WHERE invoice_kind='sale' AND invoice_number=?",
                        (inv_no,),
                    ).fetchone()
                    if hdr:
                        h_paid = min(int(hdr["total_amount"]), int(hdr["paid_amount"]) + inst_apply_amt)
                        h_st = normalize_settlement_status_label("", paid_amount=h_paid, total_amount=int(hdr["total_amount"]))
                        h_sub = resolve_detailed_settlement_subtype("installment", h_st, is_purchase=False)
                        conn.execute(
                            "UPDATE invoice_headers SET paid_amount=?, settlement_status=?, settlement_subtype=?, last_modified_by=?, last_modified_at=? WHERE id=?",
                            (h_paid, h_st, h_sub, mod_by, mod_at, int(hdr["id"])),
                        )

            open_cnt = conn.execute(
                "SELECT COUNT(*) FROM installment_payments WHERE plan_id=? AND status <> 'paid'",
                (int(row["plan_id"]),),
            ).fetchone()[0]
            plan_status = "completed" if int(open_cnt) == 0 else "active"
            conn.execute(
                "UPDATE installment_plans SET status=?, last_modified_by=?, last_modified_at=? WHERE id=?",
                (plan_status, mod_by, mod_at, int(row["plan_id"])),
            )
            if inv_no:
                new_tot_inv = self._apply_invoice_obligation_adjustment_tx(
                    conn,
                    ref_type=plan_ref_type,
                    invoice_number=inv_no,
                    delta_amount=obl_delta,
                    operator_name=mod_by,
                )
                bundle = self._get_settlement_bundle_tx(conn, plan_ref_type, inv_no, eval_time=eval_time)
                comps = list(bundle.get("components") or [])
                slot_key = str(row["installment_no"])
                for c in comps:
                    if c.get("method") == settlement_domain.METHOD_INSTALLMENT:
                        for s in (c.get("slots") or []):
                            if str(s.get("installment_number") or "") == slot_key:
                                s["due_amount"] = new_due_amt
                                s["paid_amount"] = new_paid
                                s["remaining_amount"] = max(0, new_due_amt - new_paid)
                                s["paid_at_utc"] = settlement_domain.utc_now_iso()
                        c["paid_amount"] = int(c.get("down_payment") or 0) + sum(int(s.get("paid_amount") or 0) for s in (c.get("slots") or []))
                        if obl_delta != 0:
                            c["amount"] = max(0, int(c.get("amount") or 0) + obl_delta)
                cash_evt_amt = inst_apply_amt if allow_excess else amt
                ev_res_cust = self._sync_settlement_bundle_tx(
                    conn,
                    ref_type=plan_ref_type,
                    invoice_number=inv_no,
                    direction=settlement_domain.DIRECTION_RECEIVABLE,
                    total_amount=new_tot_inv,
                    components=comps,
                    extra_events=[
                        settlement_domain.PaymentEvent(
                            event_type=settlement_domain.EVENT_PAYMENT,
                            method=settlement_domain.METHOD_INSTALLMENT,
                            amount=cash_evt_amt,
                            affects_settled=1,
                            direction=settlement_domain.DIRECTION_RECEIVABLE,
                            due_date=settlement_domain.format_gregorian_date_str(row["due_date"] or ""),
                            operator_id=operator_id,
                            operator_name=mod_by,
                            note=clean_notes or f"پرداخت قسط #{row['installment_no']}",
                            installment_slot_id=f"cust_{iid}",
                        ).to_dict()
                    ] + adj_events,
                    operator_name=mod_by,
                    eval_time=eval_time,
                    party_id=int(row["customer_id"]) if row["customer_id"] is not None else None,
                    primary_ref_id=primary_ref_id,
                )
                self._sync_invoice_settlement_cache_tx(
                    conn,
                    plan_ref_type,
                    inv_no,
                    settled_paid=ev_res_cust.settled_paid,
                    total_amount=new_tot_inv,
                    progress_state=ev_res_cust.progress_state,
                    subtype=resolve_detailed_settlement_subtype(
                        ev_res_cust.payment_method_label, ev_res_cust.progress_state, is_purchase=False
                    ),
                    operator_name=mod_by,
                )
            self.log_audit(
                conn,
                "ثبت پرداخت قسط",
                f"قسط #{row['installment_no']} طرح {row['plan_id']} | مبلغ: {amt:,}",
            )
            return {
                "installment_id": iid,
                "plan_id": int(row["plan_id"]),
                "plan_status": plan_status,
                "new_paid": new_paid,
                "status": new_status,
            }

        return self.run_write_transaction(_tx)

    def list_customers_with_ledgers(
        self,
        today_str: str = "",
        search_text: str = "",
        limit: Optional[int] = None,
        offset: int = 0,
        *,
        eval_time: Any = None,
    ) -> list[dict]:
        """Single-query SQL aggregation of customers across sales, services, invoice extra costs, installments & checks."""
        q_filter = ""
        params = []
        clean_search = str(search_text or "").strip()
        if clean_search:
            like = f"%{clean_search}%"
            q_filter = "WHERE (c.name LIKE ? OR c.phone LIKE ? OR c.national_id LIKE ? OR c.address LIKE ? OR c.notes LIKE ?)"
            params.extend([like, like, like, like, like])
        limit_sql = ""
        if limit is not None and int(limit) > 0:
            limit_sql = f" LIMIT {int(limit)} OFFSET {max(0, int(offset))}"
        sql = f"""
            WITH sale_inv AS (
                SELECT
                    s.customer_id,
                    s.invoice_number,
                    COALESCE(SUM(s.total_amount), 0) + COALESCE(MAX(ih.extra_cost_total), 0) AS inv_total,
                    MAX(COALESCE(MAX(sb.settled_paid), 0), COALESCE(SUM(s.paid_amount), 0), COALESCE(MAX(ih.paid_amount), 0)) AS inv_paid
                FROM sales s
                LEFT JOIN invoice_headers ih ON ih.invoice_kind='sale' AND ih.invoice_number=s.invoice_number
                LEFT JOIN settlement_bundles sb ON sb.ref_type='sale' AND sb.invoice_number=s.invoice_number
                WHERE s.customer_id IS NOT NULL
                GROUP BY s.customer_id, s.invoice_number
            ),
            srv_inv AS (
                SELECT
                    sr.customer_id,
                    sr.invoice_number,
                    COALESCE(SUM(sr.service_fee), 0) + COALESCE(MAX(ih.extra_cost_total), 0) AS inv_total,
                    MAX(COALESCE(MAX(sb.settled_paid), 0), COALESCE(SUM(sr.paid_amount), 0), COALESCE(MAX(ih.paid_amount), 0)) AS inv_paid
                FROM service_records sr
                LEFT JOIN invoice_headers ih ON ih.invoice_kind='service' AND ih.invoice_number=sr.invoice_number
                LEFT JOIN settlement_bundles sb ON sb.ref_type='service' AND sb.invoice_number=sr.invoice_number
                WHERE sr.customer_id IS NOT NULL
                GROUP BY sr.customer_id, sr.invoice_number
            ),
            all_cust_inv AS (
                SELECT customer_id, inv_total, inv_paid FROM sale_inv
                UNION ALL
                SELECT customer_id, inv_total, inv_paid FROM srv_inv
            ),
            sale_agg AS (
                SELECT
                    customer_id,
                    COUNT(*) AS invoice_count,
                    COALESCE(SUM(inv_total), 0) AS total_purchases,
                    COALESCE(SUM(inv_paid), 0) AS total_paid,
                    COALESCE(SUM(inv_total - inv_paid), 0) AS remaining_debt
                FROM all_cust_inv
                GROUP BY customer_id
            ),
            inst_agg AS (
                SELECT
                    p.customer_id,
                    COALESCE(SUM(CASE WHEN ip.status <> 'paid' THEN 1 ELSE 0 END), 0) AS open_installments
                FROM installment_plans p
                JOIN installment_payments ip ON ip.plan_id = p.id
                WHERE p.status = 'active' AND p.customer_id IS NOT NULL
                GROUP BY p.customer_id
            ),
            chk_agg AS (
                SELECT
                    customer_id,
                    COALESCE(SUM(CASE WHEN status='pending' THEN 1 ELSE 0 END), 0) AS pending_checks_count,
                    COALESCE(SUM(CASE WHEN status='pending' THEN amount ELSE 0 END), 0) AS pending_checks_amount,
                    COALESCE(SUM(CASE WHEN status='bounced' THEN 1 ELSE 0 END), 0) AS bounced_checks_count,
                    COALESCE(SUM(CASE WHEN status='bounced' THEN amount ELSE 0 END), 0) AS bounced_checks_amount
                FROM checks
                WHERE customer_id IS NOT NULL AND direction='receivable'
                GROUP BY customer_id
            )
            SELECT
                c.id, c.name, c.phone, c.national_id, c.address, c.notes,
                c.created_at, c.updated_at, c.row_version, c.last_modified_by, c.last_modified_at,
                COALESCE(sa.invoice_count, 0) AS invoice_count,
                COALESCE(sa.total_purchases, 0) AS total_purchases,
                COALESCE(sa.total_paid, 0) AS total_paid,
                COALESCE(sa.remaining_debt, 0) AS remaining_debt,
                COALESCE(ia.open_installments, 0) AS open_installments,
                0 AS overdue_count,
                COALESCE(ca.pending_checks_count, 0) AS pending_checks_count,
                COALESCE(ca.pending_checks_amount, 0) AS pending_checks_amount,
                COALESCE(ca.bounced_checks_count, 0) AS bounced_checks_count,
                COALESCE(ca.bounced_checks_amount, 0) AS bounced_checks_amount
            FROM customers c
            LEFT JOIN sale_agg sa ON sa.customer_id = c.id
            LEFT JOIN inst_agg ia ON ia.customer_id = c.id
            LEFT JOIN chk_agg ca ON ca.customer_id = c.id
            {q_filter}
            ORDER BY COALESCE(sa.remaining_debt, 0) DESC, c.updated_at DESC, c.id DESC
            {limit_sql}
        """
        eff_eval = eval_time if eval_time is not None else (str(today_str or "").strip() or None)
        with self.get_connection() as conn:
            out = [dict(r) for r in conn.execute(sql, params).fetchall()]
            if out:
                ov_map: dict[int, int] = {}
                open_ips = conn.execute(
                    """
                    SELECT p.customer_id, ip.due_date, COALESCE(ip.due_timezone, p.due_timezone, 'Asia/Tehran') AS due_tz
                    FROM installment_payments ip
                    JOIN installment_plans p ON p.id = ip.plan_id
                    WHERE p.status = 'active' AND p.customer_id IS NOT NULL AND ip.status <> 'paid'
                    """
                ).fetchall()
                for ipr in open_ips:
                    if settlement_domain.evaluate_due_timing(
                        ipr["due_date"], eval_time=eff_eval, tz_name=ipr["due_tz"]
                    ) == settlement_domain.TIMING_OVERDUE:
                        cid_k = int(ipr["customer_id"])
                        ov_map[cid_k] = ov_map.get(cid_k, 0) + 1
                for row_out in out:
                    row_out["overdue_count"] = ov_map.get(int(row_out["id"]), 0)
            return out

    def get_customer_sales_and_installments(self, customer_id: Optional[int] = None, *, eval_time: Any = None) -> dict:
        cid = int(customer_id) if customer_id is not None else None
        with self.get_connection() as conn:
            cust = conn.execute("SELECT * FROM customers WHERE id=?", (cid,)).fetchone() if cid is not None else None
            c_clause_s = "WHERE s.customer_id=?" if cid is not None else ""
            c_params_s = (cid,) if cid is not None else ()
            sales_rows = conn.execute(
                f"""
                SELECT s.id, 'sale' AS record_kind, s.invoice_number, s.sale_datetime AS tx_datetime,
                       s.sale_datetime, s.qty, s.total_amount, s.paid_amount,
                       s.settlement_status, s.payment_type, s.settlement_subtype, s.check_due_date, s.check_status,
                       COALESCE(NULLIF(trim(COALESCE(p.brand, '') || ' ' || COALESCE(p.model, '')), ''), p.name, '-') AS product_label,
                       COALESCE(c.name, s.customer_name, '-') AS party_name
                FROM sales s
                LEFT JOIN products p ON p.id = s.product_id
                LEFT JOIN customers c ON c.id = s.customer_id
                {c_clause_s}
                ORDER BY s.sale_datetime DESC, s.id DESC
                """,
                c_params_s,
            ).fetchall()
            c_clause_srv = "WHERE sr.customer_id=?" if cid is not None else ""
            srv_rows = conn.execute(
                f"""
                SELECT sr.id, 'service' AS record_kind, sr.invoice_number, sr.service_datetime AS tx_datetime,
                       sr.service_datetime AS sale_datetime, COALESCE(sr.qty, 1) AS qty,
                       (sr.service_fee + COALESCE(sr.extra_cost_share, 0)) AS total_amount,
                       COALESCE(sr.extra_cost_share, 0) AS extra_cost_share, sr.paid_amount,
                       sr.settlement_status, sr.payment_type, sr.settlement_subtype, sr.check_due_date, sr.check_status,
                       ('خدمت: ' || COALESCE(sr.service_name, '-')) AS product_label,
                       COALESCE(c.name, sr.customer_name, '-') AS party_name
                FROM service_records sr
                LEFT JOIN customers c ON c.id = sr.customer_id
                {c_clause_srv}
                ORDER BY sr.service_datetime DESC, sr.id DESC
                """,
                c_params_s,
            ).fetchall()
            merged_tx = [dict(r) for r in sales_rows] + [dict(r) for r in srv_rows]
            # Enrich invoices with derived progress/timing/direction labels from bundles without N-counting multi-item invoices
            bundle_rows = conn.execute(
                "SELECT ref_type, invoice_number, total_amount, settled_paid, progress_state, timing_state, overpaid_credit, unpaid_balance, components_json FROM settlement_bundles WHERE ref_type IN ('sale', 'service')"
            ).fetchall()
            bundle_map = {(str(b["ref_type"]), str(b["invoice_number"])): dict(b) for b in bundle_rows}
            hdr_rows = conn.execute(
                "SELECT invoice_kind, invoice_number, extra_cost_total, total_amount, paid_amount FROM invoice_headers WHERE invoice_kind IN ('sale', 'service')"
            ).fetchall()
            hdr_map = {(str(h["invoice_kind"]), str(h["invoice_number"])): dict(h) for h in hdr_rows}
            grouped_tx: dict[tuple[str, str], list[dict]] = {}
            for row_tx in merged_tx:
                gk = (str(row_tx.get("record_kind") or "sale"), str(row_tx.get("invoice_number") or ""))
                grouped_tx.setdefault(gk, []).append(row_tx)
            for (g_kind, g_inv), g_rows in grouped_tx.items():
                binfo = bundle_map.get((g_kind, g_inv))
                hinfo = hdr_map.get((g_kind, g_inv)) or {}
                srv_alloc_extra = sum(int(r.get("extra_cost_share") or 0) for r in g_rows) if g_kind == "service" else 0
                rem_hdr_extra = max(0, int(hinfo.get("extra_cost_total") or 0) - srv_alloc_extra)
                if binfo:
                    try:
                        comps_b = json.loads(binfo.get("components_json") or "[]")
                    except Exception:
                        comps_b = []
                    line_totals = [max(0, int(r.get("total_amount") or 0)) for r in g_rows]
                    sum_lines = sum(line_totals)
                    if binfo.get("total_amount") is not None:
                        inv_tot = max(0, int(binfo.get("total_amount") or 0))
                    else:
                        inv_tot = max(sum_lines + rem_hdr_extra, int(hinfo.get("total_amount") or 0))
                    if inv_tot > sum_lines and g_rows:
                        diff_tot = inv_tot - sum_lines
                        g_rows[0]["total_amount"] = int(g_rows[0].get("total_amount") or 0) + diff_tot
                        line_totals[0] += diff_tot
                    elif 0 <= inv_tot < sum_lines and g_rows:
                        line_totals = pricing_domain.allocate_extra_cost(inv_tot, line_totals, "proportional")
                        for r_idx, row_tx in enumerate(g_rows):
                            row_tx["total_amount"] = int(line_totals[r_idx])
                    eff_paid_tx = max(
                        sum(max(0, int(r.get("paid_amount") or 0)) for r in g_rows),
                        int(binfo.get("settled_paid") or 0),
                    )
                    ev_tx = settlement_domain.evaluate_settlement(
                        inv_tot,
                        comps_b,
                        settled_paid_override=eff_paid_tx,
                        eval_time=eval_time,
                        direction=settlement_domain.DIRECTION_RECEIVABLE,
                    )
                    overpaid_c = int(binfo.get("overpaid_credit") or ev_tx.overpaid_credit or 0)
                    alloc_paid = pricing_domain.allocate_extra_cost(
                        min(inv_tot, ev_tx.settled_paid),
                        line_totals,
                        "proportional",
                    )
                    excess_to_record = max(0, ev_tx.settled_paid - min(inv_tot, ev_tx.settled_paid))
                    for r_idx, row_tx in enumerate(g_rows):
                        row_paid = int(alloc_paid[r_idx]) if r_idx < len(alloc_paid) else 0
                        if r_idx == 0 and excess_to_record > 0:
                            row_paid += excess_to_record
                        row_ov = overpaid_c if r_idx == 0 else 0
                        row_tx["paid_amount"] = row_paid
                        row_tx["overpaid_credit"] = row_ov
                        row_tx["invoice_total_amount"] = inv_tot
                        row_tx["invoice_paid_amount"] = ev_tx.settled_paid
                        row_tx["invoice_overpaid_credit"] = overpaid_c
                        row_tx["settlement_status"] = ev_tx.progress_state
                        row_tx["timing_state"] = ev_tx.timing_state
                        if overpaid_c > 0 and r_idx == 0:
                            bal = -overpaid_c
                        elif overpaid_c > 0:
                            bal = 0
                        else:
                            bal = int(row_tx.get("total_amount") or 0) - row_paid
                        _, row_tx["balance_direction_label"] = settlement_domain.party_balance_label("customer", bal, detailed=True)
                else:
                    line_totals = [max(0, int(r.get("total_amount") or 0)) for r in g_rows]
                    sum_lines = sum(line_totals)
                    inv_tot = max(sum_lines + rem_hdr_extra, int(hinfo.get("total_amount") or 0))
                    if inv_tot > sum_lines and g_rows:
                        diff_tot = inv_tot - sum_lines
                        g_rows[0]["total_amount"] = int(g_rows[0].get("total_amount") or 0) + diff_tot
                        line_totals[0] += diff_tot
                    inv_paid = max(
                        sum(max(0, int(r.get("paid_amount") or 0)) for r in g_rows),
                        int(hinfo.get("paid_amount") or 0),
                    )
                    overpaid_c = max(0, inv_paid - inv_tot)
                    alloc_paid = pricing_domain.allocate_extra_cost(min(inv_tot, inv_paid), line_totals, "proportional") if g_rows else []
                    excess_to_record = max(0, inv_paid - min(inv_tot, inv_paid))
                    inv_st = normalize_settlement_status_label("", "", inv_paid, inv_tot)
                    for r_idx, row_tx in enumerate(g_rows):
                        row_paid = int(alloc_paid[r_idx]) if len(g_rows) > 1 or inv_paid > int(row_tx.get("paid_amount") or 0) else int(row_tx.get("paid_amount") or 0)
                        if r_idx == 0 and len(g_rows) > 1 and excess_to_record > 0:
                            row_paid += excess_to_record
                        elif len(g_rows) == 1:
                            row_paid = inv_paid
                        row_ov = overpaid_c if r_idx == 0 else 0
                        row_tx["paid_amount"] = row_paid
                        row_tx["overpaid_credit"] = row_ov
                        row_tx["invoice_total_amount"] = inv_tot
                        row_tx["invoice_paid_amount"] = inv_paid
                        row_tx["invoice_overpaid_credit"] = overpaid_c
                        row_tx["settlement_status"] = inv_st if len(g_rows) == 1 else normalize_settlement_status_label(
                            row_tx.get("settlement_status"),
                            row_tx.get("payment_type"),
                            row_paid,
                            int(row_tx.get("total_amount") or 0),
                        )
                        row_tx["timing_state"] = ""
                        if overpaid_c > 0 and r_idx == 0:
                            bal = -overpaid_c
                        elif overpaid_c > 0:
                            bal = 0
                        else:
                            bal = int(row_tx.get("total_amount") or 0) - row_paid
                        _, row_tx["balance_direction_label"] = settlement_domain.party_balance_label("customer", bal, detailed=True)

            active_cal = self.cfg.get("calendar_type", "jalali")
            merged_tx.sort(
                key=lambda r: (
                    datetime_format.chronological_sort_key(
                        r.get("tx_datetime"), fallback_cal=active_cal
                    ) or (0, 0, 0, 0, 0, 0),
                    int(r.get("id") or 0),
                ),
                reverse=True,
            )
            c_clause_ip = "WHERE pl.customer_id=?" if cid is not None else ""
            installments_rows = conn.execute(
                f"""
                SELECT ip.*, pl.sale_id, pl.service_record_id, COALESCE(pl.ref_type, 'sale') AS ref_type,
                       COALESCE(s.invoice_number, sr.invoice_number, '-') AS invoice_number,
                       COALESCE(c.name, s.customer_name, sr.customer_name, '-') AS party_name
                FROM installment_payments ip
                JOIN installment_plans pl ON pl.id = ip.plan_id
                LEFT JOIN sales s ON s.id = pl.sale_id
                LEFT JOIN service_records sr ON sr.id = pl.service_record_id
                LEFT JOIN customers c ON c.id = pl.customer_id
                {c_clause_ip}
                ORDER BY ip.due_date ASC, ip.installment_no ASC, ip.id ASC
                """,
                c_params_s,
            ).fetchall()
            inst_list = []
            for r in installments_rows:
                d = dict(r)
                rem = max(0, int(d.get("due_amount") or 0) - int(d.get("paid_amount") or 0))
                d["timing_state"] = settlement_domain.evaluate_due_timing(
                    d.get("due_date"),
                    eval_time=eval_time,
                    is_paid=(rem == 0),
                    tz_name=d.get("due_timezone") or settlement_domain.DEFAULT_TIMEZONE_NAME,
                )
                inst_list.append(d)

            c_clause_chk = "WHERE customer_id=? AND direction='receivable'" if cid is not None else "WHERE direction='receivable'"
            check_rows = conn.execute(
                f"""
                SELECT * FROM checks
                {c_clause_chk}
                ORDER BY CASE status WHEN 'pending' THEN 0 WHEN 'bounced' THEN 1 ELSE 2 END, due_date ASC, id DESC
                """,
                c_params_s,
            ).fetchall()
            chk_list = []
            for r in check_rows:
                d = dict(r)
                is_pd = str(d.get("status") or "") == "cleared"
                d["timing_state"] = settlement_domain.evaluate_due_timing(
                    d.get("due_date"),
                    eval_time=eval_time,
                    is_check=True,
                    is_paid=is_pd,
                    tz_name=d.get("due_timezone") or settlement_domain.DEFAULT_TIMEZONE_NAME,
                )
                chk_list.append(d)

            cash_events = self._get_party_cash_events_tx(conn, "customer", cid, eval_time=eval_time)
            return {
                "customer": dict(cust) if cust else None,
                "sales": merged_tx,
                "cash_events": cash_events,
                "installments": inst_list,
                "checks": chk_list,
            }

    def get_installments_overview(
        self,
        today_str: str = "",
        *,
        eval_time: Any = None,
        visible_employee_ids: Optional[set] = None,
    ) -> dict:
        eff_eval = eval_time if eval_time is not None else (str(today_str or "").strip() or None)
        vis_ids = tuple(sorted(int(x) for x in visible_employee_ids)) if visible_employee_ids is not None else None
        if vis_ids is not None and len(vis_ids) == 0:
            return {
                "total_receivables": 0,
                "total_unpaid_installments": 0,
                "overdue_count": 0,
                "overdue_amount": 0,
                "open_count": 0,
            }
        with self.get_connection() as conn:
            if vis_ids is not None:
                marks = ",".join("?" for _ in vis_ids)
                open_rows = conn.execute(
                    f"""
                    SELECT ip.due_date, ip.due_amount, ip.paid_amount,
                           COALESCE(ip.due_timezone, pl.due_timezone, 'Asia/Tehran') AS due_tz
                    FROM installment_payments ip
                    JOIN installment_plans pl ON pl.id = ip.plan_id
                    LEFT JOIN sales s ON s.id = pl.sale_id
                    LEFT JOIN service_records sr ON sr.id = pl.service_record_id
                    WHERE pl.status = 'active' AND ip.status <> 'paid'
                      AND (
                          (pl.sale_id IS NOT NULL AND s.seller_employee_id IN ({marks}))
                          OR (pl.service_record_id IS NOT NULL AND (sr.seller_employee_id IN ({marks}) OR sr.technician_employee_id IN ({marks})))
                      )
                    """,
                    (*vis_ids, *vis_ids, *vis_ids),
                ).fetchall()
            else:
                open_rows = conn.execute(
                    """
                    SELECT ip.due_date, ip.due_amount, ip.paid_amount,
                           COALESCE(ip.due_timezone, pl.due_timezone, 'Asia/Tehran') AS due_tz
                    FROM installment_payments ip
                    JOIN installment_plans pl ON pl.id = ip.plan_id
                    WHERE pl.status = 'active' AND ip.status <> 'paid'
                    """
                ).fetchall()
            total_unpaid = 0
            overdue_cnt = 0
            overdue_amt = 0
            open_cnt = 0
            for ipr in open_rows:
                rem = max(0, int(ipr["due_amount"] or 0) - int(ipr["paid_amount"] or 0))
                if rem <= 0:
                    continue
                open_cnt += 1
                total_unpaid += rem
                if settlement_domain.evaluate_due_timing(
                    ipr["due_date"], eval_time=eff_eval, is_paid=False, tz_name=ipr["due_tz"]
                ) == settlement_domain.TIMING_OVERDUE:
                    overdue_cnt += 1
                    overdue_amt += rem
            if vis_ids is not None:
                marks = ",".join("?" for _ in vis_ids)
                sale_inv_rows = conn.execute(
                    f"""
                    SELECT s.invoice_number,
                           COALESCE(SUM(s.total_amount), 0) AS full_sub,
                           COALESCE(SUM(CASE WHEN s.seller_employee_id IN ({marks}) THEN s.total_amount ELSE 0 END), 0) AS vis_sub,
                           COALESCE(SUM(CASE WHEN s.seller_employee_id IN ({marks}) THEN 1 ELSE 0 END), 0) AS vis_cnt,
                           COALESCE(MAX(ih.extra_cost_total), 0) AS hdr_extra,
                           COALESCE(SUM(s.paid_amount), 0) AS lines_paid,
                           COALESCE(MAX(ih.paid_amount), 0) AS hdr_paid
                    FROM sales s
                    LEFT JOIN invoice_headers ih ON ih.invoice_kind='sale' AND ih.invoice_number=s.invoice_number
                    GROUP BY s.invoice_number
                    HAVING vis_cnt > 0
                    """,
                    (*vis_ids, *vis_ids),
                ).fetchall()
                srv_inv_rows = conn.execute(
                    f"""
                    SELECT sr.invoice_number,
                           COALESCE(SUM(sr.service_fee), 0) AS full_sub,
                           COALESCE(SUM(CASE WHEN (sr.seller_employee_id IN ({marks}) OR sr.technician_employee_id IN ({marks})) THEN sr.service_fee ELSE 0 END), 0) AS vis_sub,
                           COALESCE(SUM(CASE WHEN (sr.seller_employee_id IN ({marks}) OR sr.technician_employee_id IN ({marks})) THEN 1 ELSE 0 END), 0) AS vis_cnt,
                           COALESCE(MAX(ih.extra_cost_total), 0) AS hdr_extra,
                           COALESCE(SUM(sr.paid_amount), 0) AS lines_paid,
                           COALESCE(MAX(ih.paid_amount), 0) AS hdr_paid
                    FROM service_records sr
                    LEFT JOIN invoice_headers ih ON ih.invoice_kind='service' AND ih.invoice_number=sr.invoice_number
                    GROUP BY sr.invoice_number
                    HAVING vis_cnt > 0
                    """,
                    (*vis_ids, *vis_ids, *vis_ids, *vis_ids),
                ).fetchall()
                cust_debt = 0
                for inv_r in list(sale_inv_rows) + list(srv_inv_rows):
                    full_sub = int(inv_r["full_sub"] or 0)
                    vis_sub = int(inv_r["vis_sub"] or 0)
                    inv_tot = full_sub + int(inv_r["hdr_extra"] or 0)
                    inv_paid = min(inv_tot, max(int(inv_r["lines_paid"] or 0), int(inv_r["hdr_paid"] or 0)))
                    inv_rem = max(0, inv_tot - inv_paid)
                    if inv_rem <= 0:
                        continue
                    if full_sub > 0 and vis_sub < full_sub:
                        cust_debt += round_integer_division(inv_rem * vis_sub, full_sub)
                    else:
                        cust_debt += inv_rem
            else:
                cust_debt = conn.execute(
                    """
                    SELECT (
                        COALESCE((
                            SELECT SUM(MAX(0, inv_tot - inv_paid))
                            FROM (
                                SELECT s.invoice_number,
                                       COALESCE(SUM(s.total_amount), 0) + COALESCE(MAX(ih.extra_cost_total), 0) AS inv_tot,
                                       MIN(
                                           COALESCE(SUM(s.total_amount), 0) + COALESCE(MAX(ih.extra_cost_total), 0),
                                           MAX(COALESCE(SUM(s.paid_amount), 0), COALESCE(MAX(ih.paid_amount), 0))
                                       ) AS inv_paid
                                FROM sales s
                                LEFT JOIN invoice_headers ih ON ih.invoice_kind='sale' AND ih.invoice_number=s.invoice_number
                                GROUP BY s.invoice_number
                            )
                        ), 0)
                        +
                        COALESCE((
                            SELECT SUM(MAX(0, inv_tot - inv_paid))
                            FROM (
                                SELECT sr.invoice_number,
                                       COALESCE(SUM(sr.service_fee), 0) + COALESCE(MAX(ih.extra_cost_total), 0) AS inv_tot,
                                       MIN(
                                           COALESCE(SUM(sr.service_fee), 0) + COALESCE(MAX(ih.extra_cost_total), 0),
                                           MAX(COALESCE(SUM(sr.paid_amount), 0), COALESCE(MAX(ih.paid_amount), 0))
                                       ) AS inv_paid
                                FROM service_records sr
                                LEFT JOIN invoice_headers ih ON ih.invoice_kind='service' AND ih.invoice_number=sr.invoice_number
                                GROUP BY sr.invoice_number
                            )
                        ), 0)
                    )
                    """
                ).fetchone()[0]
            return {
                "total_receivables": int(cust_debt or 0),
                "total_unpaid_installments": total_unpaid,
                "overdue_count": overdue_cnt,
                "overdue_amount": overdue_amt,
                "open_count": open_cnt,
            }

    def get_chart_analytics_data(
        self,
        date_from: str = "",
        date_to: str = "",
        seller_employee_id: Optional[int] = None,
        category: str = "",
        top_n: int = 10,
        visible_employee_ids: Optional[set] = None,
    ) -> dict:
        """Fast SQL aggregations for 50k+ sales across all native QPainter charts with RBAC & local-timezone bucketing."""
        self._require_perm_if_acting("charts.view", "مشاهده گزارش‌های نموداری")
        acting_vis = self.get_visible_employee_ids() if getattr(self, "_acting_employee", None) is not None else None
        if acting_vis is not None:
            visible_employee_ids = acting_vis if visible_employee_ids is None else (set(visible_employee_ids) & set(acting_vis))
            if seller_employee_id is not None and int(seller_employee_id) not in visible_employee_ids:
                seller_employee_id = -1
        allow_profit = (
            self.has_permission("dashboard.metric.profit_today")
            if getattr(self, "_acting_employee", None) is not None
            else True
        )

        clauses = ["1=1"]
        params = []
        u_from, u_to = self._local_date_range_to_utc(date_from, date_to)
        if u_from:
            clauses.append("s.sale_datetime >= ?")
            params.append(u_from)
        if u_to:
            clauses.append("s.sale_datetime <= ?")
            params.append(u_to)
        if seller_employee_id is not None:
            clauses.append("s.seller_employee_id = ?")
            params.append(int(seller_employee_id))
        elif visible_employee_ids is not None:
            if not visible_employee_ids:
                return {
                    "best_selling": [], "most_profitable": [], "time_trend": [],
                    "by_category": [], "by_seller": [], "payment_mix": {},
                }
            marks = ",".join("?" for _ in visible_employee_ids)
            clauses.append(f"s.seller_employee_id IN ({marks})")
            params.extend(sorted(visible_employee_ids))
        clean_cat = str(category or "").strip()
        if clean_cat and clean_cat != "همه دسته‌ها":
            clauses.append("p.category = ?")
            params.append(clean_cat)

        where_sql = " AND ".join(clauses)
        n_lim = max(1, min(50, int(top_n or 10)))
        cal_pref, _tf_pref = self._active_datetime_prefs()
        tz_pref = self._display_timezone_name()

        with self.get_connection() as conn:
            best_selling = [
                {
                    "label": (
                        f"{r['category'] or ''} {r['brand'] or ''} {r['model'] or ''}".strip()
                        or str(r["name"] or r["code"] or "-")
                    ),
                    "qty": int(r["tot_qty"] or 0),
                    "revenue": int(r["tot_rev"] or 0),
                    "profit": int(r["tot_prof"] or 0) if allow_profit else 0,
                }
                for r in conn.execute(
                    f"""
                    SELECT p.code, p.category, p.brand, p.model, p.name,
                           COALESCE(SUM(s.qty), 0) AS tot_qty,
                           COALESCE(SUM(s.total_amount), 0) AS tot_rev,
                           COALESCE(SUM(s.total_profit), 0) AS tot_prof
                    FROM sales s
                    JOIN products p ON p.id = s.product_id
                    WHERE {where_sql}
                    GROUP BY s.product_id
                    ORDER BY tot_qty DESC, tot_rev DESC
                    LIMIT {n_lim}
                    """,
                    params,
                ).fetchall()
            ]
            most_profitable = (
                [
                    {
                        "label": (
                            f"{r['category'] or ''} {r['brand'] or ''} {r['model'] or ''}".strip()
                            or str(r["name"] or r["code"] or "-")
                        ),
                        "profit": int(r["tot_prof"] or 0),
                        "revenue": int(r["tot_rev"] or 0),
                        "qty": int(r["tot_qty"] or 0),
                    }
                    for r in conn.execute(
                        f"""
                        SELECT p.code, p.category, p.brand, p.model, p.name,
                               COALESCE(SUM(s.total_profit), 0) AS tot_prof,
                               COALESCE(SUM(s.total_amount), 0) AS tot_rev,
                               COALESCE(SUM(s.qty), 0) AS tot_qty
                        FROM sales s
                        JOIN products p ON p.id = s.product_id
                        WHERE {where_sql}
                        GROUP BY s.product_id
                        ORDER BY tot_prof DESC, tot_rev DESC
                        LIMIT {n_lim}
                        """,
                        params,
                    ).fetchall()
                ]
                if allow_profit
                else []
            )
            # Group sales trend by local calendar day in active timezone (not raw UTC YYYY-MM-DD substring)
            trend_buckets: Dict[str, Dict[str, Any]] = {}
            for r in conn.execute(
                f"""
                SELECT s.sale_datetime, s.total_amount, s.total_profit, s.qty
                FROM sales s
                JOIN products p ON p.id = s.product_id
                WHERE {where_sql} AND length(trim(s.sale_datetime)) >= 10
                ORDER BY s.sale_datetime ASC
                """,
                params,
            ).fetchall():
                try:
                    greg_day = datetime_format.to_canonical_gregorian_date(
                        str(r["sale_datetime"] or ""),
                        tz_name=tz_pref,
                    )
                except Exception:
                    greg_day = ""
                if not greg_day:
                    continue
                bucket = trend_buckets.get(greg_day)
                if bucket is None:
                    disp_day = datetime_format.format_date_for_display(
                        greg_day, cal_type=cal_pref, tz_name=tz_pref
                    ) or greg_day
                    bucket = {"greg": greg_day, "date": disp_day, "revenue": 0, "profit": 0, "qty": 0}
                    trend_buckets[greg_day] = bucket
                bucket["revenue"] += int(r["total_amount"] or 0)
                bucket["profit"] += int(r["total_profit"] or 0) if allow_profit else 0
                bucket["qty"] += int(r["qty"] or 0)
            time_trend = [
                {
                    "date": b["date"],
                    "revenue": b["revenue"],
                    "profit": b["profit"],
                    "qty": b["qty"],
                }
                for b in sorted(trend_buckets.values(), key=lambda x: x["greg"])[-90:]
            ]
            by_category = [
                {
                    "label": str(r["cat"] or "سایر"),
                    "revenue": int(r["tot_rev"] or 0),
                    "profit": int(r["tot_prof"] or 0) if allow_profit else 0,
                    "qty": int(r["tot_qty"] or 0),
                }
                for r in conn.execute(
                    f"""
                    SELECT COALESCE(NULLIF(trim(p.category), ''), 'سایر') AS cat,
                           COALESCE(SUM(s.total_amount), 0) AS tot_rev,
                           COALESCE(SUM(s.total_profit), 0) AS tot_prof,
                           COALESCE(SUM(s.qty), 0) AS tot_qty
                    FROM sales s
                    JOIN products p ON p.id = s.product_id
                    WHERE {where_sql}
                    GROUP BY cat
                    ORDER BY tot_rev DESC
                    LIMIT 20
                    """,
                    params,
                ).fetchall()
            ]
            by_seller = [
                {
                    "label": str(r["seller_name"] or "نامشخص"),
                    "revenue": int(r["tot_rev"] or 0),
                    "profit": int(r["tot_prof"] or 0) if allow_profit else 0,
                    "qty": int(r["tot_qty"] or 0),
                    "invoices": int(r["inv_cnt"] or 0),
                }
                for r in conn.execute(
                    f"""
                    SELECT COALESCE(NULLIF(trim(e.name), ''), 'نامشخص') AS seller_name,
                           COALESCE(SUM(s.total_amount), 0) AS tot_rev,
                           COALESCE(SUM(s.total_profit), 0) AS tot_prof,
                           COALESCE(SUM(s.qty), 0) AS tot_qty,
                           COUNT(*) AS inv_cnt
                    FROM sales s
                    JOIN products p ON p.id = s.product_id
                    LEFT JOIN employees e ON e.id = s.seller_employee_id
                    WHERE {where_sql}
                    GROUP BY COALESCE(s.seller_employee_id, -1), seller_name
                    ORDER BY tot_rev DESC
                    LIMIT 20
                    """,
                    params,
                ).fetchall()
            ]
            pm_row = conn.execute(
                f"""
                SELECT
                    COALESCE(SUM(CASE WHEN COALESCE(s.payment_type, 'cash') = 'cash' AND COALESCE(sb.progress_state, s.settlement_status) = 'تسویه شده' THEN s.paid_amount ELSE 0 END), 0) AS cash_total,
                    COALESCE(SUM(CASE WHEN s.payment_type IN ('installment', 'mixed') THEN s.paid_amount ELSE 0 END), 0) AS inst_collected,
                    COALESCE(SUM(CASE WHEN s.payment_type IN ('installment', 'mixed') AND COALESCE(sb.progress_state, s.settlement_status) <> 'تسویه شده' THEN MAX(0, s.total_amount + COALESCE(s.extra_cost_share, 0) - s.paid_amount) ELSE 0 END), 0) AS inst_outstanding,
                    COALESCE(SUM(CASE WHEN COALESCE(s.payment_type, 'cash') NOT IN ('installment', 'mixed') AND COALESCE(sb.progress_state, s.settlement_status) <> 'تسویه شده' THEN MAX(0, s.total_amount + COALESCE(s.extra_cost_share, 0) - s.paid_amount) ELSE 0 END), 0) AS credit_outstanding
                FROM sales s
                JOIN products p ON p.id = s.product_id
                LEFT JOIN settlement_bundles sb ON sb.ref_type = 'sale' AND sb.invoice_number = s.invoice_number
                WHERE {where_sql}
                """,
                params,
            ).fetchone()
            payment_mix = {
                "cash_total": int(pm_row["cash_total"] or 0) if pm_row else 0,
                "installment_collected": int(pm_row["inst_collected"] or 0) if pm_row else 0,
                "installment_outstanding": int(pm_row["inst_outstanding"] or 0) if pm_row else 0,
                "credit_outstanding": int(pm_row["credit_outstanding"] or 0) if pm_row else 0,
            }
            return {
                "best_selling": best_selling,
                "most_profitable": most_profitable,
                "time_trend": time_trend,
                "by_category": by_category,
                "by_seller": by_seller,
                "payment_mix": payment_mix,
            }

    # =========================================================================
    # چک‌ها و گزارش عملکرد بازه‌ای کاربران
    # =========================================================================
    def get_checks_overview(
        self,
        today_str: str = "",
        *,
        eval_time: Any = None,
        visible_employee_ids: Optional[set] = None,
    ) -> dict:
        eff_eval = eval_time if eval_time is not None else (str(today_str or "").strip() or None)
        vis_ids = tuple(sorted(int(x) for x in visible_employee_ids)) if visible_employee_ids is not None else None
        if vis_ids is not None and len(vis_ids) == 0:
            return {
                "receivable_pending_count": 0,
                "receivable_pending_amount": 0,
                "receivable_overdue_count": 0,
                "payable_pending_count": 0,
                "payable_pending_amount": 0,
                "payable_overdue_count": 0,
            }
        with self.get_connection() as conn:
            if vis_ids is not None:
                marks = ",".join("?" for _ in vis_ids)
                pending_rows = conn.execute(
                    f"""
                    SELECT c.direction, c.amount, c.due_date, COALESCE(c.due_timezone, 'Asia/Tehran') AS due_tz
                    FROM checks c
                    WHERE c.status='pending'
                      AND (
                          (c.ref_type='sale' AND EXISTS (
                              SELECT 1 FROM sales s
                              WHERE (s.invoice_number=c.invoice_number OR s.id=c.ref_id)
                                AND s.seller_employee_id IN ({marks})
                          ))
                          OR (c.ref_type='service' AND EXISTS (
                              SELECT 1 FROM service_records sr
                              WHERE (sr.invoice_number=c.invoice_number OR sr.id=c.ref_id)
                                AND (sr.seller_employee_id IN ({marks}) OR sr.technician_employee_id IN ({marks}))
                          ))
                          OR (c.ref_type='batch' AND EXISTS (
                              SELECT 1 FROM batches b
                              WHERE (COALESCE(NULLIF(TRIM(b.purchase_invoice_code),''), NULLIF(TRIM(b.invoice_number),''), b.batch_code)=c.invoice_number OR b.id=c.ref_id)
                                AND b.buyer_employee_id IN ({marks})
                          ))
                      )
                    """,
                    (*vis_ids, *vis_ids, *vis_ids, *vis_ids),
                ).fetchall()
            else:
                pending_rows = conn.execute(
                    "SELECT direction, amount, due_date, COALESCE(due_timezone, 'Asia/Tehran') AS due_tz FROM checks WHERE status='pending'"
                ).fetchall()
            recv_cnt = recv_amt = recv_ov = pay_cnt = pay_amt = pay_ov = 0
            for ch in pending_rows:
                amt = int(ch["amount"] or 0)
                is_ov = (
                    settlement_domain.evaluate_due_timing(
                        ch["due_date"], eval_time=eff_eval, is_check=True, is_paid=False, tz_name=ch["due_tz"]
                    ) == settlement_domain.TIMING_OVERDUE
                )
                if ch["direction"] == "payable":
                    pay_cnt += 1
                    pay_amt += amt
                    if is_ov:
                        pay_ov += 1
                else:
                    recv_cnt += 1
                    recv_amt += amt
                    if is_ov:
                        recv_ov += 1
            return {
                "receivable_pending_count": recv_cnt,
                "receivable_pending_amount": recv_amt,
                "receivable_overdue_count": recv_ov,
                "payable_pending_count": pay_cnt,
                "payable_pending_amount": pay_amt,
                "payable_overdue_count": pay_ov,
            }

    def list_checks(
        self,
        *,
        direction: Optional[str] = None,
        status: Optional[str] = None,
        customer_id: Optional[int] = None,
        supplier_id: Optional[int] = None,
        search_text: str = "",
    ) -> list[dict]:
        clauses = ["1=1"]
        params: list = []
        if direction in ("receivable", "payable"):
            clauses.append("c.direction = ?")
            params.append(direction)
        if status in ("pending", "cleared", "bounced"):
            clauses.append("c.status = ?")
            params.append(status)
        if customer_id is not None:
            clauses.append("c.customer_id = ?")
            params.append(int(customer_id))
        if supplier_id is not None:
            clauses.append("c.supplier_id = ?")
            params.append(int(supplier_id))
        clean_q = str(search_text or "").strip()
        if clean_q:
            like = f"%{clean_q}%"
            clauses.append("(c.invoice_number LIKE ? OR c.party_name LIKE ? OR c.party_phone LIKE ? OR c.check_number LIKE ?)")
            params.extend([like, like, like, like])
        where_sql = " AND ".join(clauses)
        with self.get_connection() as conn:
            rows = conn.execute(
                f"""
                SELECT c.*
                FROM checks c
                WHERE {where_sql}
                ORDER BY CASE c.status WHEN 'pending' THEN 0 WHEN 'bounced' THEN 1 ELSE 2 END,
                         c.due_date ASC, c.id DESC
                """,
                params,
            ).fetchall()
            items = [dict(r) for r in rows]
            items.sort(
                key=lambda r: (
                    chronological_sort_key(r.get("updated_at") or r.get("created_at") or r.get("due_date")) or (-1, 0, 0, 0, 0, 0),
                    int(r.get("id") or 0),
                ),
                reverse=True,
            )
            return items

    def update_check_status(
        self,
        check_id: int,
        new_status: str,
        cleared_date: str = "",
        notes: str = "",
        operator_name: str = "",
        expected_row_version: Optional[int] = None,
        operator_id: Optional[int] = None,
        eval_time: Any = None,
    ) -> dict:
        cid = self._batch_integer(check_id, "شناسه چک", minimum=1)
        clean_st = settlement_domain.normalize_check_status_code(new_status)
        if str(new_status or "").strip() == "":
            raise ValueError("وضعیت چک نامعتبر است.")
        mod_by = str(operator_name or "").strip()
        mod_at = datetime_format.now_utc_iso()

        def _tx(conn):
            if expected_row_version is not None:
                self._check_row_version(conn, "checks", cid, expected_row_version, "چک")
            chk = conn.execute("SELECT * FROM checks WHERE id=?", (cid,)).fetchone()
            if not chk:
                raise ValueError("چک انتخاب‌شده یافت نشد.")
            if str(chk["direction"] or "receivable") == "payable":
                self._require_perm_if_acting(("suppliers.edit", "batches.edit"), "تغییر وضعیت چک پرداختنی", conn=conn)
            else:
                self._require_perm_if_acting(("customers.edit", "sales.edit"), "تغییر وضعیت چک دریافتنی", conn=conn)
            old_st = settlement_domain.normalize_check_status_code(chk["status"])
            c_date = self._canon_greg(cleared_date, default_today=True) if clean_st == "cleared" else ""
            merged_note = str(notes or "").strip() or str(chk["notes"] or "")
            conn.execute(
                """
                UPDATE checks
                SET status=?, cleared_date=?, notes=?, last_modified_by=?, last_modified_at=?
                WHERE id=?
                """,
                (clean_st, c_date, merged_note, mod_by, mod_at, cid),
            )
            inv_no = str(chk["invoice_number"] or "").strip()
            ref_type = str(chk["ref_type"] or "sale")
            chk_amt = max(0, int(chk["amount"] or 0))
            direction = str(chk["direction"] or (settlement_domain.DIRECTION_PAYABLE if ref_type == "batch" else settlement_domain.DIRECTION_RECEIVABLE))
            party_id = chk["supplier_id"] if ref_type == "batch" else chk["customer_id"]

            if inv_no:
                bundle = self._get_settlement_bundle_tx(conn, ref_type, inv_no, eval_time=eval_time)
                comps = list(bundle.get("components") or [])
                matched_comp = None
                for c in comps:
                    if c.get("method") == settlement_domain.METHOD_CHECK and int(c.get("check_id") or 0) == cid:
                        matched_comp = c
                        break
                if matched_comp is None:
                    matched_comp = settlement_domain.PaymentComponent(
                        method=settlement_domain.METHOD_CHECK,
                        amount=chk_amt,
                        paid_amount=chk_amt if old_st == "cleared" else 0,
                        due_date=settlement_domain.format_gregorian_date_str(chk["due_date"] or ""),
                        status=old_st,
                        is_immediate=False,
                        reference=str(chk["check_number"] or ""),
                        counterparty=str(chk["party_name"] or ""),
                        direction=direction,
                        check_id=cid,
                    ).to_dict()
                    comps.append(matched_comp)

                linked_bounce_uid = ""
                if old_st == "bounced" and clean_st == "cleared":
                    prev_b = conn.execute(
                        "SELECT event_uid FROM payment_events WHERE check_id=? AND event_type='bounce' ORDER BY id DESC LIMIT 1",
                        (cid,),
                    ).fetchone()
                    if prev_b:
                        linked_bounce_uid = str(prev_b["event_uid"])
                upd_comp, new_evt = settlement_domain.apply_check_status_action(
                    matched_comp,
                    clean_st,
                    operator_id=operator_id,
                    operator_name=mod_by,
                    reference=str(chk["check_number"] or ""),
                    note=merged_note,
                    cleared_date=c_date,
                    linked_event_id=linked_bounce_uid,
                )
                upd_comp["check_id"] = cid
                new_evt["check_id"] = cid
                new_comps = [upd_comp if (c.get("component_id") == upd_comp.get("component_id") or int(c.get("check_id") or 0) == cid) else c for c in comps]

                hdr = conn.execute(
                    "SELECT total_amount, paid_amount FROM invoice_headers WHERE invoice_kind=? AND invoice_number=?",
                    (ref_type, inv_no),
                ).fetchone()
                tot_inv = int(hdr["total_amount"] or 0) if hdr else int(bundle.get("total_amount") or chk_amt)
                ev_res = self._sync_settlement_bundle_tx(
                    conn,
                    ref_type=ref_type,
                    invoice_number=inv_no,
                    direction=direction,
                    total_amount=tot_inv,
                    components=new_comps,
                    extra_events=[new_evt],
                    operator_name=mod_by,
                    eval_time=eval_time,
                    party_id=party_id,
                    primary_ref_id=int(chk["ref_id"] or 0),
                )
                if clean_st == "cleared" and old_st != "cleared":
                    conn.execute(
                        "INSERT INTO payments (ref_type, ref_id, amount, payment_date, notes) VALUES (?, ?, ?, ?, ?)",
                        (ref_type, int(chk["ref_id"] or 0), chk_amt, c_date.split(" ")[0], f"وصول چک #{chk['check_number'] or cid}"),
                    )
                self._sync_invoice_settlement_cache_tx(
                    conn,
                    ref_type,
                    inv_no,
                    settled_paid=ev_res.settled_paid,
                    total_amount=tot_inv,
                    progress_state=ev_res.progress_state,
                    subtype=resolve_detailed_settlement_subtype(
                        ev_res.payment_method_label, ev_res.progress_state, is_purchase=(ref_type == "batch")
                    ),
                    check_status=clean_st,
                    operator_name=mod_by,
                )
            self.log_audit(conn, "تغییر وضعیت چک", f"فاکتور {inv_no or cid} -> {clean_st}")
            return {"check_id": cid, "status": clean_st, "cleared_date": c_date}

        return self.run_write_transaction(_tx)

    def recover_bounced_check(
        self,
        check_id: int,
        recovery_method: str,
        amount: Optional[int] = None,
        *,
        replacement_due_date: str = "",
        replacement_reference: str = "",
        payment_date: str = "",
        operator_id: Optional[int] = None,
        operator_name: str = "",
        note: str = "",
        eval_time: Any = None,
        variance_choice: str = "",
    ) -> dict:
        """Record explicit recovery (cash | cleared | replacement_check | pending) for a bounced cheque."""
        cid = self._batch_integer(check_id, "شناسه چک", minimum=1)
        rmode = str(recovery_method or "").strip().lower()
        if rmode not in ("cash", "cleared", "replacement_check", "pending"):
            raise ValueError("روش جبران چک برگشتی معتبر نیست.")
        mod_by = str(operator_name or "").strip()
        vchoice_raw = str(variance_choice or "").strip()
        p_date = self._canon_greg(payment_date, default_today=True)
        replacement_due_date = self._canon_greg(replacement_due_date) if replacement_due_date else ""

        if rmode == "cleared":
            return self.update_check_status(cid, "cleared", cleared_date=p_date, notes=note, operator_name=mod_by, operator_id=operator_id, eval_time=eval_time)
        if rmode == "pending":
            return self.update_check_status(cid, "pending", notes=note, operator_name=mod_by, operator_id=operator_id, eval_time=eval_time)

        def _tx(conn):
            chk = conn.execute("SELECT * FROM checks WHERE id=?", (cid,)).fetchone()
            if not chk:
                raise ValueError("چک انتخاب‌شده یافت نشد.")
            if str(chk["direction"] or "receivable") == "payable":
                self._require_perm_if_acting(("suppliers.edit", "batches.edit"), "جبران چک پرداختنی برگشتی", conn=conn)
            else:
                self._require_perm_if_acting(("customers.edit", "sales.edit"), "جبران چک دریافتنی برگشتی", conn=conn)
            if settlement_domain.normalize_check_status_code(chk["status"]) != "bounced":
                raise ValueError("این عملیات فقط برای چک برگشتی قابل ثبت است.")
            inv_no = str(chk["invoice_number"] or "").strip()
            ref_type = str(chk["ref_type"] or "sale")
            direction = str(chk["direction"] or (settlement_domain.DIRECTION_PAYABLE if ref_type == "batch" else settlement_domain.DIRECTION_RECEIVABLE))
            party_id = chk["supplier_id"] if ref_type == "batch" else chk["customer_id"]
            rec_amt = self._batch_integer(chk["amount"] if amount is None else amount, "مبلغ جبران چک", minimum=1)
            prev_b = conn.execute(
                "SELECT event_uid FROM payment_events WHERE check_id=? AND event_type='bounce' ORDER BY id DESC LIMIT 1",
                (cid,),
            ).fetchone()
            bounce_uid = str(prev_b["event_uid"]) if prev_b else ""
            bundle = self._get_settlement_bundle_tx(conn, ref_type, inv_no, eval_time=eval_time)
            comps = list(bundle.get("components") or [])

            chk_orig_amt = int(chk["amount"] or 0)
            rec_extra_events = []
            cash_apply_amt = rec_amt
            if rmode == "cash" and rec_amt > chk_orig_amt:
                if not vchoice_raw:
                    raise ValueError(
                        f"مبلغ جبران چک ({rec_amt:,} تومان) نمی‌تواند از مبلغ چک برگشتی ({chk_orig_amt:,} تومان) بیشتر باشد؛ برای مازاد نوع مغایرت را مشخص کنید."
                    )
                r_vc_cash = pricing_domain.normalize_variance_choice(vchoice_raw, rec_amt - chk_orig_amt)
                if r_vc_cash == pricing_domain.CHOICE_SETTLED_CREDIT:
                    cash_apply_amt = chk_orig_amt
                    excess_rec = rec_amt - chk_orig_amt
                    rec_extra_events.append(
                        settlement_domain.PaymentEvent(
                            event_type=settlement_domain.EVENT_OVERPAYMENT_CREDIT,
                            method=settlement_domain.METHOD_CASH,
                            amount=excess_rec,
                            affects_settled=1,
                            direction=direction,
                            operator_id=operator_id,
                            operator_name=mod_by,
                            reference=replacement_reference or f"recovery_credit_chk_{cid}",
                            note=f"طلب مازاد جبران نقدی چک برگشتی #{chk['check_number'] or cid}: {excess_rec:,} ت",
                            linked_event_id=bounce_uid,
                            check_id=cid,
                        ).to_dict()
                    )

            if rmode == "cash":
                new_evt = settlement_domain.PaymentEvent(
                    event_type=settlement_domain.EVENT_RECOVERY,
                    method=settlement_domain.METHOD_CASH,
                    amount=cash_apply_amt,
                    affects_settled=1,
                    direction=direction,
                    operator_id=operator_id,
                    operator_name=mod_by,
                    reference=replacement_reference or f"recovery_chk_{cid}",
                    note=note or f"جبران نقدی چک برگشتی #{chk['check_number'] or cid}",
                    linked_event_id=bounce_uid,
                    check_id=cid,
                ).to_dict()
                for c in comps:
                    if c.get("method") == settlement_domain.METHOD_CHECK and int(c.get("check_id") or 0) == cid:
                        c["recovered_amount"] = int(c.get("recovered_amount") or 0) + cash_apply_amt
                comps.append(
                    settlement_domain.PaymentComponent(
                        method=settlement_domain.METHOD_CASH,
                        amount=cash_apply_amt,
                        paid_amount=cash_apply_amt,
                        status="settled",
                        is_immediate=True,
                        reference=new_evt["reference"],
                        counterparty=str(chk["party_name"] or ""),
                        direction=direction,
                        note=new_evt["note"],
                    ).to_dict()
                )
                conn.execute(
                    "INSERT INTO payments (ref_type, ref_id, amount, payment_date, notes) VALUES (?, ?, ?, ?, ?)",
                    (ref_type, int(chk["ref_id"] or 0), rec_amt, p_date.split(" ")[0], new_evt["note"]),
                )
            else:
                due_d = str(replacement_due_date or "").strip()
                if not due_d:
                    raise ValueError("برای چک جایگزین، تاریخ سررسید الزامی است.")
                rep_id = self._record_check_tx(
                    conn,
                    direction=direction,
                    ref_type=ref_type,
                    ref_id=int(chk["ref_id"] or 0),
                    invoice_number=inv_no,
                    customer_id=chk["customer_id"],
                    supplier_id=chk["supplier_id"],
                    party_name=str(chk["party_name"] or ""),
                    party_phone=str(chk["party_phone"] or ""),
                    check_number=replacement_reference,
                    amount=rec_amt,
                    due_date=due_d,
                    status="pending",
                    notes=note or f"چک جایگزین چک برگشتی #{chk['check_number'] or cid}",
                    operator_name=mod_by,
                )
                new_evt = settlement_domain.PaymentEvent(
                    event_type=settlement_domain.EVENT_RECOVERY,
                    method=settlement_domain.METHOD_CHECK,
                    amount=rec_amt,
                    affects_settled=0,
                    direction=direction,
                    due_date=settlement_domain.format_gregorian_date_str(due_d),
                    operator_id=operator_id,
                    operator_name=mod_by,
                    reference=replacement_reference or f"rep_chk_{rep_id}",
                    note=note or f"ثبت چک جایگزین برای چک برگشتی #{chk['check_number'] or cid}",
                    linked_event_id=bounce_uid,
                    check_id=rep_id,
                ).to_dict()
                for c in comps:
                    if c.get("method") == settlement_domain.METHOD_CHECK and int(c.get("check_id") or 0) == cid:
                        c["replaced_by_check_id"] = rep_id
                        c["recovered_amount"] = max(int(c.get("recovered_amount") or 0), rec_amt)
                comps.append(
                    settlement_domain.PaymentComponent(
                        method=settlement_domain.METHOD_CHECK,
                        amount=rec_amt,
                        paid_amount=0,
                        due_date=settlement_domain.format_gregorian_date_str(due_d),
                        status="pending",
                        is_immediate=False,
                        reference=replacement_reference,
                        counterparty=str(chk["party_name"] or ""),
                        direction=direction,
                        note=new_evt["note"],
                        check_id=rep_id,
                    ).to_dict()
                )

            hdr = conn.execute(
                "SELECT total_amount FROM invoice_headers WHERE invoice_kind=? AND invoice_number=?",
                (ref_type, inv_no),
            ).fetchone()
            tot_inv = int(hdr["total_amount"] or 0) if hdr else int(bundle.get("total_amount") or rec_amt)
            rec_extra_events = [new_evt] + rec_extra_events
            if vchoice_raw and rec_amt != chk_orig_amt and rmode in ("cash", "replacement_check"):
                r_vc = pricing_domain.normalize_variance_choice(vchoice_raw, rec_amt - chk_orig_amt)
                diff_chk = rec_amt - chk_orig_amt
                if diff_chk < 0 and r_vc == pricing_domain.CHOICE_DISCOUNT:
                    disc_chk = abs(diff_chk)
                    tot_inv = self._apply_invoice_obligation_adjustment_tx(
                        conn, ref_type=ref_type, invoice_number=inv_no, delta_amount=-disc_chk, operator_name=mod_by
                    )
                    rec_extra_events.append(
                        settlement_domain.PaymentEvent(
                            event_type=settlement_domain.EVENT_ADJUSTMENT,
                            method=settlement_domain.METHOD_CHECK,
                            amount=disc_chk,
                            affects_settled=0,
                            direction=direction,
                            operator_id=operator_id,
                            operator_name=mod_by,
                            note=f"تخفیف جبران چک #{chk['check_number'] or cid}: {disc_chk:,} ت",
                            check_id=cid,
                        ).to_dict()
                    )
                elif diff_chk > 0 and r_vc == pricing_domain.CHOICE_MARKUP:
                    tot_inv = self._apply_invoice_obligation_adjustment_tx(
                        conn, ref_type=ref_type, invoice_number=inv_no, delta_amount=diff_chk, operator_name=mod_by
                    )
                    rec_extra_events.append(
                        settlement_domain.PaymentEvent(
                            event_type=settlement_domain.EVENT_ADJUSTMENT,
                            method=settlement_domain.METHOD_CHECK,
                            amount=diff_chk,
                            affects_settled=0,
                            direction=direction,
                            operator_id=operator_id,
                            operator_name=mod_by,
                            note=f"تشدید جبران چک #{chk['check_number'] or cid}: {diff_chk:,} ت",
                            check_id=cid,
                        ).to_dict()
                    )
            ev_res = self._sync_settlement_bundle_tx(
                conn,
                ref_type=ref_type,
                invoice_number=inv_no,
                direction=direction,
                total_amount=tot_inv,
                components=comps,
                extra_events=rec_extra_events,
                operator_name=mod_by,
                eval_time=eval_time,
                party_id=party_id,
                primary_ref_id=int(chk["ref_id"] or 0),
            )
            self._sync_invoice_settlement_cache_tx(
                conn,
                ref_type,
                inv_no,
                settled_paid=ev_res.settled_paid,
                total_amount=tot_inv,
                progress_state=ev_res.progress_state,
                subtype=resolve_detailed_settlement_subtype(
                    ev_res.payment_method_label, ev_res.progress_state, is_purchase=(ref_type == "batch")
                ),
                operator_name=mod_by,
            )
            self.log_audit(conn, "جبران چک برگشتی", f"چک #{cid} -> {rmode} | مبلغ: {rec_amt:,}")
            return {"check_id": cid, "recovery_method": rmode, "evaluation": ev_res.to_dict()}

        return self.run_write_transaction(_tx)

    def reallocate_invoice_settlement(
        self,
        ref_type: str,
        invoice_number: str,
        new_remaining_components: Sequence[Dict[str, Any]],
        *,
        allow_excess_credit: bool = False,
        operator_id: Optional[int] = None,
        operator_name: str = "",
        eval_time: Any = None,
    ) -> dict:
        """Switch settlement method(s) for unpaid remaining obligation while preserving finalized history."""
        rtype = str(ref_type or "").strip().lower()
        inv_clean = str(invoice_number or "").strip()
        if rtype not in ("sale", "batch", "service") or not inv_clean:
            raise ValueError("نوع یا شماره فاکتور برای بازتخصیص تسویه معتبر نیست.")
        if rtype == "batch":
            self._require_perm_if_acting(("suppliers.edit", "batches.edit"), "بازتخصیص تسویه خرید")
        elif rtype == "service":
            self._require_perm_if_acting(("services.edit", "customers.edit"), "بازتخصیص تسویه خدمات")
        else:
            self._require_perm_if_acting(("sales.edit", "customers.edit"), "بازتخصیص تسویه فروش")
        mod_by = str(operator_name or "").strip()

        def _tx(conn):
            bundle = self._get_settlement_bundle_tx(conn, rtype, inv_clean, eval_time=eval_time)
            direction = settlement_domain.DIRECTION_PAYABLE if rtype == "batch" else settlement_domain.DIRECTION_RECEIVABLE
            hdr = conn.execute(
                "SELECT total_amount, party_id, party_name FROM invoice_headers WHERE invoice_kind=? AND invoice_number=?",
                (rtype, inv_clean),
            ).fetchone()
            tot_inv = int(hdr["total_amount"] or 0) if hdr else int(bundle.get("total_amount") or 0)
            party_id = hdr["party_id"] if hdr and hdr["party_id"] is not None else bundle.get("party_id")
            party_name = str(hdr["party_name"] or "") if hdr else ""
            prior_comps = list(bundle.get("components") or [])
            prior_evts = list(bundle.get("events") or [])
            combined_comps, _ = settlement_domain.reallocate_remaining_obligation(
                tot_inv,
                prior_comps,
                prior_evts,
                new_remaining_components,
                direction=direction,
                counterparty=party_name,
                allow_excess_credit=allow_excess_credit,
                allow_under_allocation=True,
                operator_id=operator_id,
                operator_name=mod_by,
            )
            # Clear only unpaid pending checks & unpaid future installment plans; keep cleared/bounced checks & finalized payments intact
            conn.execute(
                "DELETE FROM checks WHERE ref_type=? AND invoice_number=? AND status='pending'",
                (rtype, inv_clean),
            )
            if rtype == "batch":
                b_rows = conn.execute(
                    "SELECT id FROM batches WHERE purchase_invoice_code=? OR invoice_number=? OR batch_code=? ORDER BY id ASC",
                    (inv_clean, inv_clean, inv_clean),
                ).fetchall()
                primary_ref_id = int(b_rows[0]["id"]) if b_rows else 0
                conn.execute(
                    "DELETE FROM supplier_installment_payments WHERE status='pending' AND plan_id IN (SELECT id FROM supplier_installment_plans WHERE purchase_invoice_code=?)",
                    (inv_clean,),
                )
            elif rtype == "sale":
                s_rows = conn.execute("SELECT id FROM sales WHERE invoice_number=? ORDER BY id ASC", (inv_clean,)).fetchall()
                primary_ref_id = int(s_rows[0]["id"]) if s_rows else 0
                if s_rows:
                    s_marks = ",".join("?" for _ in s_rows)
                    conn.execute(
                        f"DELETE FROM installment_payments WHERE status='pending' AND plan_id IN (SELECT id FROM installment_plans WHERE sale_id IN ({s_marks}))",
                        [int(r["id"]) for r in s_rows],
                    )
            else:
                sr_rows = conn.execute("SELECT id FROM service_records WHERE invoice_number=? ORDER BY id ASC", (inv_clean,)).fetchall()
                primary_ref_id = int(sr_rows[0]["id"]) if sr_rows else 0
                if sr_rows:
                    sr_marks = ",".join("?" for _ in sr_rows)
                    conn.execute(
                        f"DELETE FROM installment_payments WHERE status='pending' AND plan_id IN (SELECT id FROM installment_plans WHERE service_record_id IN ({sr_marks}))",
                        [int(r["id"]) for r in sr_rows],
                    )

            # Materialize newly added pending checks/installments from the new remaining slice
            preserved_ids = {
                str(c.get("component_id") or "")
                for c in prior_comps
                if (
                    (c.get("method") == settlement_domain.METHOD_CASH and c.get("status") == "settled")
                    or (c.get("method") == settlement_domain.METHOD_CHECK and settlement_domain.normalize_check_status_code(c.get("status")) in ("cleared", "bounced"))
                    or (c.get("method") == settlement_domain.METHOD_INSTALLMENT and int(c.get("paid_amount") or 0) > 0)
                )
            }
            new_evts = []
            inv_date_only = datetime_format.get_today_date("gregorian")
            for comp in combined_comps:
                if str(comp.get("component_id") or "") in preserved_ids:
                    continue
                if comp.get("method") == settlement_domain.METHOD_CHECK and not comp.get("check_id"):
                    c_st = settlement_domain.normalize_check_status_code(comp.get("status"))
                    chk_id = self._record_check_tx(
                        conn,
                        direction=direction,
                        ref_type=rtype,
                        ref_id=primary_ref_id,
                        invoice_number=inv_clean,
                        customer_id=party_id if rtype != "batch" else None,
                        supplier_id=party_id if rtype == "batch" else None,
                        party_name=party_name,
                        check_number=str(comp.get("reference") or ""),
                        amount=int(comp["amount"]),
                        due_date=str(comp.get("due_date") or inv_date_only),
                        status=c_st,
                        cleared_date=inv_date_only if c_st == "cleared" else "",
                        notes=str(comp.get("note") or ""),
                        operator_name=mod_by,
                    )
                    comp["check_id"] = chk_id
                elif comp.get("method") == settlement_domain.METHOD_CASH and comp.get("status") == "scheduled":
                    new_evts.append(
                        settlement_domain.PaymentEvent(
                            component_id=str(comp.get("component_id") or ""),
                            event_type=settlement_domain.EVENT_SCHEDULED,
                            method=settlement_domain.METHOD_CASH,
                            amount=int(comp["amount"]),
                            affects_settled=0,
                            direction=direction,
                            due_date=str(comp.get("due_date") or ""),
                            operator_id=operator_id,
                            operator_name=mod_by,
                            reference=str(comp.get("reference") or ""),
                            note=str(comp.get("note") or ""),
                        ).to_dict()
                    )
                elif comp.get("method") == settlement_domain.METHOD_CASH and comp.get("status") == "settled":
                    new_evts.append(
                        settlement_domain.PaymentEvent(
                            component_id=str(comp.get("component_id") or ""),
                            event_type=settlement_domain.EVENT_PAYMENT,
                            method=settlement_domain.METHOD_CASH,
                            amount=int(comp["amount"]),
                            affects_settled=1,
                            direction=direction,
                            operator_id=operator_id,
                            operator_name=mod_by,
                            reference=str(comp.get("reference") or ""),
                            note=str(comp.get("note") or ""),
                        ).to_dict()
                    )
            ev_res = self._sync_settlement_bundle_tx(
                conn,
                ref_type=rtype,
                invoice_number=inv_clean,
                direction=direction,
                total_amount=tot_inv,
                components=combined_comps,
                extra_events=new_evts,
                operator_name=mod_by,
                eval_time=eval_time,
                party_id=party_id,
                primary_ref_id=primary_ref_id,
            )
            self._sync_invoice_settlement_cache_tx(
                conn,
                rtype,
                inv_clean,
                settled_paid=ev_res.settled_paid,
                total_amount=tot_inv,
                progress_state=ev_res.progress_state,
                subtype=resolve_detailed_settlement_subtype(
                    ev_res.payment_method_label, ev_res.progress_state, is_purchase=(rtype == "batch")
                ),
                operator_name=mod_by,
            )
            self.log_audit(conn, "بازتخصیص مانده تسویه", f"{rtype}:{inv_clean} -> {ev_res.combined_state}")
            return {"invoice_number": inv_clean, "evaluation": ev_res.to_dict(), "components": combined_comps}

        return self.run_write_transaction(_tx)

    def get_employee_performance_report(
        self,
        date_from: str = "",
        date_to: str = "",
        visible_employee_ids: Optional[set] = None,
    ) -> list[dict]:
        """Aggregate per-employee sales, services, upgrades, and installment/check collections over a date range."""
        self._require_perm_if_acting("reports.view", "گزارش عملکرد کاربران")
        acting_vis = self.get_visible_employee_ids() if getattr(self, "_acting_employee", None) is not None else None
        if acting_vis is not None:
            visible_employee_ids = acting_vis if visible_employee_ids is None else (set(visible_employee_ids) & set(acting_vis))
        allow_profit = (
            self.has_permission("dashboard.metric.profit_today")
            if getattr(self, "_acting_employee", None) is not None
            else True
        )
        u_from, u_to = self._local_date_range_to_utc(date_from, date_to)
        d_from = self._canon_greg(date_from) if str(date_from or "").strip() else ""
        d_to = self._canon_greg(date_to) if str(date_to or "").strip() else ""
        with self.get_connection() as conn:
            emp_sql = "SELECT id, name, role, is_active, created_at, updated_at FROM employees"
            emp_params: list = []
            if visible_employee_ids is not None:
                if not visible_employee_ids:
                    return []
                marks = ",".join("?" for _ in visible_employee_ids)
                emp_sql += f" WHERE id IN ({marks})"
                emp_params.extend(sorted(visible_employee_ids))
            emp_sql += " ORDER BY name COLLATE NOCASE"
            employees = conn.execute(emp_sql, emp_params).fetchall()

            def _dt_clause(col: str) -> tuple[str, list]:
                cl = ["1=1"]
                pr: list = []
                is_utc_col = ("datetime" in col) or col.endswith("_at")
                lo = u_from if is_utc_col else d_from
                hi = u_to if is_utc_col else d_to
                if lo:
                    cl.append(f"{col} >= ?")
                    pr.append(lo)
                if hi:
                    cl.append(f"{col} <= ?")
                    pr.append(hi)
                return " AND ".join(cl), pr

            s_where, s_p = _dt_clause("sale_datetime")
            sales_map = {
                int(r["eid"]): dict(r)
                for r in conn.execute(
                    f"""
                    SELECT seller_employee_id AS eid,
                           COUNT(DISTINCT invoice_number) AS sale_invoices,
                           COALESCE(SUM(qty), 0) AS sale_qty,
                           COALESCE(SUM(total_amount), 0) AS sale_revenue,
                           COALESCE(SUM(paid_amount), 0) AS sale_collected,
                           COALESCE(SUM(total_discount), 0) AS sale_discount,
                           COALESCE(SUM(total_profit), 0) AS sale_profit
                    FROM sales
                    WHERE seller_employee_id IS NOT NULL AND {s_where}
                    GROUP BY seller_employee_id
                    """,
                    s_p,
                ).fetchall()
            }

            srv_where, srv_p = _dt_clause("service_datetime")
            srv_seller_map = {
                int(r["eid"]): dict(r)
                for r in conn.execute(
                    f"""
                    SELECT seller_employee_id AS eid,
                           COUNT(DISTINCT invoice_number) AS srv_count,
                           COALESCE(SUM(service_fee), 0) AS srv_revenue,
                           COALESCE(SUM(net_profit), 0) AS srv_profit
                    FROM service_records
                    WHERE seller_employee_id IS NOT NULL AND {srv_where}
                    GROUP BY seller_employee_id
                    """,
                    srv_p,
                ).fetchall()
            }
            srv_tech_map = {
                int(r["eid"]): dict(r)
                for r in conn.execute(
                    f"""
                    SELECT technician_employee_id AS eid,
                           COUNT(DISTINCT invoice_number) AS tech_count,
                           COALESCE(SUM(net_profit), 0) AS tech_profit
                    FROM service_records
                    WHERE technician_employee_id IS NOT NULL AND technician_employee_id <> COALESCE(seller_employee_id, -1)
                      AND {srv_where}
                    GROUP BY technician_employee_id
                    """,
                    srv_p,
                ).fetchall()
            }

            u_where, u_p = _dt_clause("upgrade_date")
            upg_map = {
                int(r["eid"]): dict(r)
                for r in conn.execute(
                    f"""
                    SELECT technician_id AS eid,
                           COUNT(*) AS upg_count,
                           COALESCE(SUM(labor_cost_unit * target_qty), 0) AS upg_labor
                    FROM upgrades
                    WHERE technician_id IS NOT NULL AND {u_where}
                    GROUP BY technician_id
                    """,
                    u_p,
                ).fetchall()
            }

            inst_where, inst_p = _dt_clause("paid_date")
            inst_map = {
                str(r["op"] or "").strip(): dict(r)
                for r in conn.execute(
                    f"""
                    SELECT last_modified_by AS op,
                           COUNT(*) AS inst_collected_cnt,
                           COALESCE(SUM(paid_amount), 0) AS inst_collected_amt
                    FROM installment_payments
                    WHERE status IN ('paid', 'partial') AND paid_amount > 0
                      AND trim(COALESCE(last_modified_by, '')) <> ''
                      AND {inst_where}
                    GROUP BY last_modified_by
                    """,
                    inst_p,
                ).fetchall()
            }

            results = []
            for emp in employees:
                eid = int(emp["id"])
                ename = str(emp["name"] or "")
                s_data = sales_map.get(eid, {})
                sv_data = srv_seller_map.get(eid, {})
                st_data = srv_tech_map.get(eid, {})
                ug_data = upg_map.get(eid, {})
                in_data = inst_map.get(ename.strip(), {})
                s_prof = int(s_data.get("sale_profit") or 0)
                sv_prof = int(sv_data.get("srv_profit") or 0) + int(st_data.get("tech_profit") or 0)
                ug_lab = int(ug_data.get("upg_labor") or 0)
                results.append({
                    "employee_id": eid,
                    "name": ename,
                    "role": str(emp["role"] or ""),
                    "is_active": bool(emp["is_active"]),
                    "created_at": str(emp["created_at"] or ""),
                    "updated_at": str(emp["updated_at"] or ""),
                    "sale_invoices": int(s_data.get("sale_invoices") or 0),
                    "sale_qty": int(s_data.get("sale_qty") or 0),
                    "sale_revenue": int(s_data.get("sale_revenue") or 0),
                    "sale_discount": int(s_data.get("sale_discount") or 0),
                    "sale_profit": s_prof if allow_profit else 0,
                    "service_count": int(sv_data.get("srv_count") or 0) + int(st_data.get("tech_count") or 0),
                    "service_revenue": int(sv_data.get("srv_revenue") or 0),
                    "service_profit": sv_prof if allow_profit else 0,
                    "upgrade_count": int(ug_data.get("upg_count") or 0),
                    "upgrade_labor": ug_lab,
                    "installments_collected": int(in_data.get("inst_collected_amt") or 0),
                    "total_profit": (s_prof + sv_prof) if allow_profit else 0,
                })
            return results

    # =========================================================================
    # اقساط خرید و دفتر حساب تأمین‌کنندگان
    # =========================================================================
    def pay_supplier_installment(
        self,
        installment_id: int,
        pay_amount: int,
        payment_date: str,
        notes: str = "",
        operator_name: str = "",
        expected_row_version: Optional[int] = None,
        operator_id: Optional[int] = None,
        eval_time: Any = None,
        variance_choice: str = "",
    ) -> dict:
        iid = self._batch_integer(installment_id, "شناسه قسط تأمین‌کننده", minimum=1)
        self._require_perm_if_acting(("suppliers.edit", "batches.edit"), "پرداخت قسط تأمین‌کننده")
        amt = self._batch_integer(pay_amount, "مبلغ پرداختی قسط", minimum=1)
        p_date = self._canon_greg(payment_date)
        if not p_date:
            raise ValueError("تاریخ پرداخت قسط مشخص نشده است.")
        clean_notes = str(notes or "").strip()
        vchoice_raw = str(variance_choice or "").strip()
        mod_by = str(operator_name or "").strip()
        mod_at = datetime_format.now_utc_iso()

        def _tx(conn):
            if expected_row_version is not None:
                self._check_row_version(conn, "supplier_installment_payments", iid, expected_row_version, "قسط تأمین‌کننده")
            row = conn.execute(
                """
                SELECT sp.*, pl.purchase_invoice_code, pl.batch_id, pl.supplier_id
                FROM supplier_installment_payments sp
                JOIN supplier_installment_plans pl ON pl.id = sp.plan_id
                WHERE sp.id=?
                """,
                (iid,),
            ).fetchone()
            if not row:
                raise ValueError("قسط انتخاب‌شده یافت نشد.")
            rem_due = int(row["due_amount"]) - int(row["paid_amount"])
            if rem_due <= 0:
                raise ValueError("این قسط قبلاً به‌طور کامل پرداخت شده است.")
            adj_events = []
            obl_delta = 0
            new_due_amt = int(row["due_amount"])
            inst_apply_amt = amt
            allow_excess = False
            if amt > rem_due:
                if not vchoice_raw:
                    raise ValueError(
                        f"مبلغ پرداختی ({amt:,} تومان) نمی‌تواند از مانده همین قسط ({rem_due:,} تومان) بیشتر باشد."
                    )
                resolved_vc = pricing_domain.normalize_variance_choice(vchoice_raw, amt - rem_due)
                excess = amt - rem_due
                if resolved_vc == pricing_domain.CHOICE_SETTLED_CREDIT:
                    inst_apply_amt = rem_due
                    allow_excess = True
                    adj_events.append(
                        settlement_domain.PaymentEvent(
                            event_type=settlement_domain.EVENT_OVERPAYMENT_CREDIT,
                            method=settlement_domain.METHOD_INSTALLMENT,
                            amount=excess,
                            affects_settled=1,
                            direction=settlement_domain.DIRECTION_PAYABLE,
                            operator_id=operator_id,
                            operator_name=mod_by,
                            note=f"طلب مازاد از تأمین‌کننده بابت قسط #{row['installment_no']}: {excess:,} ت",
                            installment_slot_id=f"sup_{iid}",
                        ).to_dict()
                    )
                else:
                    new_due_amt += excess
                    obl_delta = excess
                    adj_events.append(
                        settlement_domain.PaymentEvent(
                            event_type=settlement_domain.EVENT_ADJUSTMENT,
                            method=settlement_domain.METHOD_INSTALLMENT,
                            amount=excess,
                            affects_settled=0,
                            direction=settlement_domain.DIRECTION_PAYABLE,
                            operator_id=operator_id,
                            operator_name=mod_by,
                            note=f"تشدید قسط تأمین‌کننده #{row['installment_no']}: {excess:,} ت",
                            installment_slot_id=f"sup_{iid}",
                        ).to_dict()
                    )
            elif amt < rem_due and vchoice_raw and pricing_domain.normalize_variance_choice(vchoice_raw, amt - rem_due) == pricing_domain.CHOICE_DISCOUNT:
                disc_amt = rem_due - amt
                new_due_amt = int(row["paid_amount"]) + amt
                obl_delta = -disc_amt
                adj_events.append(
                    settlement_domain.PaymentEvent(
                        event_type=settlement_domain.EVENT_ADJUSTMENT,
                        method=settlement_domain.METHOD_INSTALLMENT,
                        amount=disc_amt,
                        affects_settled=0,
                        direction=settlement_domain.DIRECTION_PAYABLE,
                        operator_id=operator_id,
                        operator_name=mod_by,
                        note=f"تخفیف تأمین‌کننده بابت قسط #{row['installment_no']}: {disc_amt:,} ت",
                        installment_slot_id=f"sup_{iid}",
                    ).to_dict()
                )
            new_paid = int(row["paid_amount"]) + inst_apply_amt
            new_status = "paid" if new_paid >= new_due_amt else "partial"
            merged_note = clean_notes or str(row["notes"] or "")
            conn.execute(
                """
                UPDATE supplier_installment_payments
                SET due_amount=?, paid_amount=?, paid_date=?, status=?, notes=?,
                    last_modified_by=?, last_modified_at=?
                WHERE id=?
                """,
                (new_due_amt, new_paid, p_date, new_status, merged_note, mod_by, mod_at, iid),
            )
            pinv_code = str(row["purchase_invoice_code"] or "").strip()
            batch_rows = conn.execute(
                """
                SELECT id, initial_qty, unit_purchase_price, extra_cost_total, paid_amount
                FROM batches
                WHERE (purchase_invoice_code=? AND ? <> '') OR id=?
                ORDER BY id ASC
                """,
                (pinv_code, pinv_code, int(row["batch_id"])),
            ).fetchall()
            hdr_extra_row = None
            if pinv_code:
                hdr_extra_row = conn.execute(
                    "SELECT total_amount, extra_cost_total, paid_amount FROM invoice_headers WHERE invoice_kind='batch' AND invoice_number=?",
                    (pinv_code,),
                ).fetchone()
            rem_to_apply = inst_apply_amt
            sum_item_extra = sum(int(br["extra_cost_total"] or 0) for br in batch_rows)
            hdr_extra_val = int(hdr_extra_row["extra_cost_total"] or 0) if hdr_extra_row else 0
            total_bill_all = max(0, hdr_extra_val - sum_item_extra)
            prev_hdr_paid = int(hdr_extra_row["paid_amount"] or 0) if hdr_extra_row else 0
            total_paid_all = 0
            for br in batch_rows:
                line_bill = int(br["unit_purchase_price"]) * int(br["initial_qty"]) + int(br["extra_cost_total"])
                cur_paid = int(br["paid_amount"])
                room = max(0, line_bill - cur_paid)
                add_here = min(room, rem_to_apply)
                rem_to_apply = max(0, rem_to_apply - add_here)
                upd_paid = cur_paid + add_here
                b_status = normalize_settlement_status_label("", paid_amount=upd_paid, total_amount=line_bill)
                b_sub = resolve_detailed_settlement_subtype("installment", b_status, is_purchase=True)
                conn.execute(
                    "UPDATE batches SET paid_amount=?, settlement_status=?, settlement_subtype=? WHERE id=?",
                    (upd_paid, b_status, b_sub, int(br["id"])),
                )
                total_bill_all += line_bill
                total_paid_all += upd_paid

            primary_bid = int(batch_rows[0]["id"]) if batch_rows else int(row["batch_id"])
            if batch_rows:
                conn.execute(
                    """
                    INSERT INTO payments (ref_type, ref_id, amount, payment_date, notes)
                    VALUES ('batch', ?, ?, ?, ?)
                    """,
                    (
                        primary_bid,
                        amt,
                        p_date.split(" ")[0],
                        f"پرداخت قسط #{row['installment_no']} فاکتور خرید {pinv_code or row['batch_id']}",
                    ),
                )
            if pinv_code:
                new_tot_sup = self._apply_invoice_obligation_adjustment_tx(
                    conn,
                    ref_type="batch",
                    invoice_number=pinv_code,
                    delta_amount=obl_delta,
                    operator_name=mod_by,
                )
                bundle = self._get_settlement_bundle_tx(conn, "batch", pinv_code, eval_time=eval_time)
                comps = list(bundle.get("components") or [])
                slot_key = str(row["installment_no"])
                for c in comps:
                    if c.get("method") == settlement_domain.METHOD_INSTALLMENT:
                        for s in (c.get("slots") or []):
                            if str(s.get("installment_number") or "") == slot_key:
                                s["due_amount"] = new_due_amt
                                s["paid_amount"] = new_paid
                                s["remaining_amount"] = max(0, new_due_amt - new_paid)
                                s["paid_at_utc"] = settlement_domain.utc_now_iso()
                        c["paid_amount"] = int(c.get("down_payment") or 0) + sum(int(s.get("paid_amount") or 0) for s in (c.get("slots") or []))
                        if obl_delta != 0:
                            c["amount"] = max(0, int(c.get("amount") or 0) + obl_delta)
                sup_cash_evt = inst_apply_amt if allow_excess else amt
                ev_res_sup = self._sync_settlement_bundle_tx(
                    conn,
                    ref_type="batch",
                    invoice_number=pinv_code,
                    direction=settlement_domain.DIRECTION_PAYABLE,
                    total_amount=new_tot_sup,
                    components=comps,
                    extra_events=[
                        settlement_domain.PaymentEvent(
                            event_type=settlement_domain.EVENT_PAYMENT,
                            method=settlement_domain.METHOD_INSTALLMENT,
                            amount=sup_cash_evt,
                            affects_settled=1,
                            direction=settlement_domain.DIRECTION_PAYABLE,
                            due_date=settlement_domain.format_gregorian_date_str(row["due_date"] or ""),
                            operator_id=operator_id,
                            operator_name=mod_by,
                            note=clean_notes or f"پرداخت قسط #{row['installment_no']}",
                            installment_slot_id=f"sup_{iid}",
                        ).to_dict()
                    ] + adj_events,
                    operator_name=mod_by,
                    eval_time=eval_time,
                    party_id=int(row["supplier_id"]) if row["supplier_id"] is not None else None,
                    primary_ref_id=primary_bid,
                )
                self._sync_invoice_settlement_cache_tx(
                    conn,
                    "batch",
                    pinv_code,
                    settled_paid=ev_res_sup.settled_paid,
                    total_amount=new_tot_sup,
                    progress_state=ev_res_sup.progress_state,
                    subtype=resolve_detailed_settlement_subtype(
                        ev_res_sup.payment_method_label, ev_res_sup.progress_state, is_purchase=True
                    ),
                    operator_name=mod_by,
                )
            open_cnt = conn.execute(
                "SELECT COUNT(*) FROM supplier_installment_payments WHERE plan_id=? AND status <> 'paid'",
                (int(row["plan_id"]),),
            ).fetchone()[0]
            plan_status = "completed" if int(open_cnt) == 0 else "active"
            conn.execute(
                "UPDATE supplier_installment_plans SET status=?, last_modified_by=?, last_modified_at=? WHERE id=?",
                (plan_status, mod_by, mod_at, int(row["plan_id"])),
            )
            self.log_audit(
                conn,
                "ثبت پرداخت قسط تأمین‌کننده",
                f"قسط #{row['installment_no']} فاکتور {pinv_code} | مبلغ: {amt:,}",
            )
            return {
                "installment_id": iid,
                "plan_id": int(row["plan_id"]),
                "plan_status": plan_status,
                "new_paid": new_paid,
                "status": new_status,
            }

        return self.run_write_transaction(_tx)

    def list_suppliers_with_ledgers(
        self,
        today_str: str = "",
        search_text: str = "",
        limit: Optional[int] = None,
        offset: int = 0,
        *,
        eval_time: Any = None,
    ) -> list[dict]:
        """Single-query SQL aggregation of suppliers, purchase volume, debt, installments, and payable checks."""
        q_filter = ""
        clean_search = str(search_text or "").strip()
        params: list = []
        if clean_search:
            like = f"%{clean_search}%"
            q_filter = "WHERE (s.name LIKE ? OR s.phone LIKE ? OR s.address LIKE ? OR s.notes LIKE ?)"
            params.extend([like, like, like, like])
        limit_sql = ""
        if limit is not None and int(limit) > 0:
            limit_sql = f" LIMIT {int(limit)} OFFSET {max(0, int(offset))}"
        sql = f"""
            WITH batch_inv AS (
                SELECT
                    b.supplier_id,
                    COALESCE(NULLIF(b.purchase_invoice_code, ''), NULLIF(b.invoice_number, ''), b.batch_code) AS inv_key,
                    COALESCE(SUM(b.unit_purchase_price * b.initial_qty), 0)
                        + MAX(COALESCE(SUM(b.extra_cost_total), 0), COALESCE(MAX(ih.extra_cost_total), 0)) AS inv_total,
                    MAX(COALESCE(MAX(sb.settled_paid), 0), COALESCE(SUM(b.paid_amount), 0), COALESCE(MAX(ih.paid_amount), 0)) AS inv_paid
                FROM batches b
                LEFT JOIN invoice_headers ih
                       ON ih.invoice_kind='batch'
                      AND ih.invoice_number=COALESCE(NULLIF(b.purchase_invoice_code, ''), NULLIF(b.invoice_number, ''), b.batch_code)
                LEFT JOIN settlement_bundles sb
                       ON sb.ref_type='batch'
                      AND sb.invoice_number=COALESCE(NULLIF(b.purchase_invoice_code, ''), NULLIF(b.invoice_number, ''), b.batch_code)
                WHERE b.supplier_id IS NOT NULL
                GROUP BY b.supplier_id, COALESCE(NULLIF(b.purchase_invoice_code, ''), NULLIF(b.invoice_number, ''), b.batch_code)
            ),
            batch_agg AS (
                SELECT
                    supplier_id,
                    COUNT(*) AS invoice_count,
                    COALESCE(SUM(inv_total), 0) AS total_purchases,
                    COALESCE(SUM(inv_paid), 0) AS total_paid,
                    COALESCE(SUM(inv_total - inv_paid), 0) AS remaining_debt
                FROM batch_inv
                GROUP BY supplier_id
            ),
            inst_agg AS (
                SELECT
                    p.supplier_id,
                    COALESCE(SUM(CASE WHEN sp.status <> 'paid' THEN 1 ELSE 0 END), 0) AS open_installments
                FROM supplier_installment_plans p
                JOIN supplier_installment_payments sp ON sp.plan_id = p.id
                WHERE p.status = 'active'
                GROUP BY p.supplier_id
            ),
            chk_agg AS (
                SELECT
                    supplier_id,
                    COALESCE(SUM(CASE WHEN status='pending' THEN 1 ELSE 0 END), 0) AS pending_checks_count,
                    COALESCE(SUM(CASE WHEN status='pending' THEN amount ELSE 0 END), 0) AS pending_checks_amount,
                    COALESCE(SUM(CASE WHEN status='bounced' THEN 1 ELSE 0 END), 0) AS bounced_checks_count,
                    COALESCE(SUM(CASE WHEN status='bounced' THEN amount ELSE 0 END), 0) AS bounced_checks_amount
                FROM checks
                WHERE supplier_id IS NOT NULL AND direction='payable'
                GROUP BY supplier_id
            )
            SELECT
                s.id, s.name, s.phone, s.address, s.notes, s.created_at, s.updated_at, s.row_version,
                COALESCE(ba.invoice_count, 0) AS invoice_count,
                COALESCE(ba.total_purchases, 0) AS total_purchases,
                COALESCE(ba.total_paid, 0) AS total_paid,
                COALESCE(ba.remaining_debt, 0) AS remaining_debt,
                COALESCE(ia.open_installments, 0) AS open_installments,
                0 AS overdue_count,
                COALESCE(ca.pending_checks_count, 0) AS pending_checks_count,
                COALESCE(ca.pending_checks_amount, 0) AS pending_checks_amount,
                COALESCE(ca.bounced_checks_count, 0) AS bounced_checks_count,
                COALESCE(ca.bounced_checks_amount, 0) AS bounced_checks_amount
            FROM suppliers s
            LEFT JOIN batch_agg ba ON ba.supplier_id = s.id
            LEFT JOIN inst_agg ia ON ia.supplier_id = s.id
            LEFT JOIN chk_agg ca ON ca.supplier_id = s.id
            {q_filter}
            ORDER BY COALESCE(ba.remaining_debt, 0) DESC, s.updated_at DESC, s.id DESC
            {limit_sql}
        """
        eff_eval = eval_time if eval_time is not None else (str(today_str or "").strip() or None)
        with self.get_connection() as conn:
            out = [dict(r) for r in conn.execute(sql, params).fetchall()]
            if out:
                ov_map: dict[int, int] = {}
                open_sps = conn.execute(
                    """
                    SELECT p.supplier_id, sp.due_date, COALESCE(sp.due_timezone, p.due_timezone, 'Asia/Tehran') AS due_tz
                    FROM supplier_installment_payments sp
                    JOIN supplier_installment_plans p ON p.id = sp.plan_id
                    WHERE p.status = 'active' AND p.supplier_id IS NOT NULL AND sp.status <> 'paid'
                    """
                ).fetchall()
                for spr in open_sps:
                    if settlement_domain.evaluate_due_timing(
                        spr["due_date"], eval_time=eff_eval, tz_name=spr["due_tz"]
                    ) == settlement_domain.TIMING_OVERDUE:
                        sid_k = int(spr["supplier_id"])
                        ov_map[sid_k] = ov_map.get(sid_k, 0) + 1
                for row_out in out:
                    row_out["overdue_count"] = ov_map.get(int(row_out["id"]), 0)
            return out

    def _get_party_cash_events_tx(
        self,
        conn,
        party_kind: str,
        party_id: Optional[int] = None,
        *,
        eval_time: Any = None,
    ) -> list[dict]:
        """Return cash / scheduled cash / recovery / reversal events for a customer or supplier."""
        is_supplier = str(party_kind or "").strip().lower() in ("supplier", "batch", "payable")
        if is_supplier:
            self._require_perm_if_acting(("suppliers_payments.view", "batches.view"), "مشاهده پرداخت‌های نقدی تأمین‌کننده", conn=conn)
        else:
            self._require_perm_if_acting(("customers.view", "sales.view", "services.view"), "مشاهده دریافت‌های نقدی مشتری", conn=conn)
        direction = settlement_domain.DIRECTION_PAYABLE if is_supplier else settlement_domain.DIRECTION_RECEIVABLE
        clauses = ["pe.direction=?", "pe.method='cash'"]
        params: list = [direction]
        if party_id is not None:
            clauses.append("pe.party_id=?")
            params.append(int(party_id))
        where_sql = " AND ".join(clauses)
        if is_supplier:
            party_join = "LEFT JOIN suppliers pty ON pty.id = pe.party_id"
        else:
            party_join = "LEFT JOIN customers pty ON pty.id = pe.party_id"
        rows = conn.execute(
            f"""
            SELECT pe.*, COALESCE(pty.name, '-') AS party_name
            FROM payment_events pe
            {party_join}
            WHERE {where_sql}
            ORDER BY pe.occurred_at_utc DESC, pe.id DESC
            """,
            params,
        ).fetchall()
        out = []
        reversed_uids = {str(r["linked_event_id"] or "") for r in rows if r["event_type"] in ("reversal", "cancel") and r["linked_event_id"]}
        for r in rows:
            d = dict(r)
            uid = str(d.get("event_uid") or "")
            etype = str(d.get("event_type") or "")
            d["is_reversed"] = uid in reversed_uids
            if etype == "scheduled" and not d["is_reversed"]:
                d["timing_state"] = settlement_domain.evaluate_due_timing(
                    d.get("due_at_utc") or d.get("due_date"),
                    eval_time=eval_time,
                    is_check=False,
                    is_paid=False,
                    tz_name=d.get("due_timezone") or d.get("timezone_snapshot") or settlement_domain.DEFAULT_TIMEZONE_NAME,
                )
                d["status_label"] = d["timing_state"] or settlement_domain.TIMING_PENDING_PAY
            elif etype in ("reversal", "cancel") or d["is_reversed"]:
                d["timing_state"] = ""
                d["status_label"] = "برگشت‌خورده / لغوشده" if d["is_reversed"] else ("لغو" if etype == "cancel" else "برگشت تسویه")
            else:
                d["timing_state"] = ""
                d["status_label"] = settlement_domain.PROGRESS_SETTLED
            out.append(d)
        return out

    def record_party_cash_settlement(
        self,
        party_kind: str,
        party_id: Optional[int],
        invoice_number: str,
        amount: int,
        *,
        is_scheduled: bool = False,
        due_date: str = "",
        operator_id: Optional[int] = None,
        operator_name: str = "",
        reference: str = "",
        note: str = "",
        eval_time: Any = None,
        variance_choice: str = "",
    ) -> dict:
        """Record an immediate or scheduled cash payment against a customer or supplier invoice."""
        amt = self._batch_integer(amount, "مبلغ پرداخت نقدی", minimum=1)
        inv_clean = str(invoice_number or "").strip()
        if not inv_clean:
            raise ValueError("شماره فاکتور برای ثبت پرداخت نقدی مشخص نشده است.")
        is_supplier = str(party_kind or "").strip().lower() in ("supplier", "batch", "payable")
        if is_supplier:
            self._require_perm_if_acting(("suppliers.edit", "batches.edit"), "ثبت پرداخت نقدی به تأمین‌کننده")
        else:
            self._require_perm_if_acting(("customers.edit", "sales.edit"), "ثبت دریافت نقدی از مشتری")
        direction = settlement_domain.DIRECTION_PAYABLE if is_supplier else settlement_domain.DIRECTION_RECEIVABLE
        vchoice_raw = str(variance_choice or "").strip()
        mod_by = str(operator_name or "").strip()
        p_date = self._canon_greg("", default_today=True)
        due_norm = self._canon_greg(due_date) if is_scheduled else ""
        if is_scheduled and not due_norm:
            raise ValueError("برای پرداخت نقدی زمان‌بندی‌شده باید تاریخ سررسید مشخص شود.")

        def _tx(conn):
            if is_supplier:
                ref_type = "batch"
                hdr = conn.execute(
                    "SELECT * FROM invoice_headers WHERE invoice_kind='batch' AND invoice_number=?",
                    (inv_clean,),
                ).fetchone()
                if hdr:
                    tot_inv = int(hdr["total_amount"] or 0)
                    resolved_pid = hdr["party_id"] if hdr["party_id"] is not None else party_id
                    first_b = conn.execute(
                        "SELECT id FROM batches WHERE purchase_invoice_code=? OR invoice_number=? OR batch_code=? ORDER BY id ASC LIMIT 1",
                        (inv_clean, inv_clean, inv_clean),
                    ).fetchone()
                    primary_ref_id = int(first_b["id"]) if first_b else 0
                else:
                    rows = conn.execute(
                        "SELECT id, supplier_id, unit_purchase_price, initial_qty, extra_cost_total FROM batches WHERE purchase_invoice_code=? OR invoice_number=? OR batch_code=? ORDER BY id ASC",
                        (inv_clean, inv_clean, inv_clean),
                    ).fetchall()
                    if not rows:
                        raise ValueError("فاکتور خرید یافت نشد.")
                    tot_inv = sum(int(r["unit_purchase_price"] or 0) * int(r["initial_qty"] or 0) + int(r["extra_cost_total"] or 0) for r in rows)
                    resolved_pid = rows[0]["supplier_id"] if rows[0]["supplier_id"] is not None else party_id
                    primary_ref_id = int(rows[0]["id"])
            else:
                hdr = conn.execute(
                    "SELECT invoice_kind, total_amount, party_id FROM invoice_headers WHERE invoice_kind IN ('sale', 'service') AND invoice_number=? LIMIT 1",
                    (inv_clean,),
                ).fetchone()
                if hdr:
                    ref_type = str(hdr["invoice_kind"])
                    tot_inv = int(hdr["total_amount"] or 0)
                    resolved_pid = hdr["party_id"] if hdr["party_id"] is not None else party_id
                    if ref_type == "service":
                        first_ref = conn.execute("SELECT id FROM service_records WHERE invoice_number=? ORDER BY id ASC LIMIT 1", (inv_clean,)).fetchone()
                    else:
                        first_ref = conn.execute("SELECT id FROM sales WHERE invoice_number=? ORDER BY id ASC LIMIT 1", (inv_clean,)).fetchone()
                    primary_ref_id = int(first_ref["id"]) if first_ref else 0
                else:
                    srow = conn.execute("SELECT id, customer_id, total_amount FROM sales WHERE invoice_number=? ORDER BY id ASC", (inv_clean,)).fetchall()
                    if srow:
                        ref_type = "sale"
                        tot_inv = sum(int(r["total_amount"] or 0) for r in srow)
                        resolved_pid = srow[0]["customer_id"] if srow[0]["customer_id"] is not None else party_id
                        primary_ref_id = int(srow[0]["id"])
                    else:
                        srvrow = conn.execute("SELECT id, customer_id, (service_fee + COALESCE(extra_cost_share, 0)) AS bill FROM service_records WHERE invoice_number=? ORDER BY id ASC", (inv_clean,)).fetchall()
                        if not srvrow:
                            raise ValueError("فاکتور مشتری یافت نشد.")
                        ref_type = "service"
                        tot_inv = sum(int(r["bill"] or 0) for r in srvrow)
                        resolved_pid = srvrow[0]["customer_id"] if srvrow[0]["customer_id"] is not None else party_id
                        primary_ref_id = int(srvrow[0]["id"])

            bundle = self._get_settlement_bundle_tx(conn, ref_type, inv_clean, eval_time=eval_time)
            comps = list(bundle.get("components") or [])
            rem_inv = max(0, tot_inv - int((bundle.get("evaluation") or {}).get("settled_paid") or 0))
            adj_cash_events = []
            if not is_scheduled and vchoice_raw and rem_inv > 0 and amt != rem_inv:
                r_vc = pricing_domain.normalize_variance_choice(vchoice_raw, amt - rem_inv)
                if amt < rem_inv and r_vc == pricing_domain.CHOICE_DISCOUNT:
                    disc_v = rem_inv - amt
                    tot_inv = self._apply_invoice_obligation_adjustment_tx(
                        conn, ref_type=ref_type, invoice_number=inv_clean, delta_amount=-disc_v, operator_name=mod_by
                    )
                    adj_cash_events.append(
                        settlement_domain.PaymentEvent(
                            event_type=settlement_domain.EVENT_ADJUSTMENT,
                            method=settlement_domain.METHOD_CASH,
                            amount=disc_v,
                            affects_settled=0,
                            direction=direction,
                            operator_id=operator_id,
                            operator_name=mod_by,
                            reference=reference,
                            note=f"تخفیف نقدی تسویه فاکتور {inv_clean}: {disc_v:,} ت",
                        ).to_dict()
                    )
                elif amt > rem_inv and r_vc == pricing_domain.CHOICE_MARKUP:
                    mark_v = amt - rem_inv
                    tot_inv = self._apply_invoice_obligation_adjustment_tx(
                        conn, ref_type=ref_type, invoice_number=inv_clean, delta_amount=mark_v, operator_name=mod_by
                    )
                    adj_cash_events.append(
                        settlement_domain.PaymentEvent(
                            event_type=settlement_domain.EVENT_ADJUSTMENT,
                            method=settlement_domain.METHOD_CASH,
                            amount=mark_v,
                            affects_settled=0,
                            direction=direction,
                            operator_id=operator_id,
                            operator_name=mod_by,
                            reference=reference,
                            note=f"تشدید/اضافه‌بهای تسویه فاکتور {inv_clean}: {mark_v:,} ت",
                        ).to_dict()
                    )
            comp = settlement_domain.PaymentComponent(
                method=settlement_domain.METHOD_CASH,
                amount=amt,
                paid_amount=0 if is_scheduled else amt,
                due_date=due_norm,
                status="scheduled" if is_scheduled else "settled",
                is_immediate=not is_scheduled,
                reference=reference,
                direction=direction,
                note=note or ("تعهد نقدی زمان‌بندی‌شده" if is_scheduled else "دریافت/پرداخت نقدی در دفتر حساب"),
            ).to_dict()
            comps.append(comp)
            evt = settlement_domain.PaymentEvent(
                component_id=comp["component_id"],
                event_type=settlement_domain.EVENT_SCHEDULED if is_scheduled else settlement_domain.EVENT_PAYMENT,
                method=settlement_domain.METHOD_CASH,
                amount=amt,
                affects_settled=0 if is_scheduled else 1,
                direction=direction,
                due_date=due_norm,
                operator_id=operator_id,
                operator_name=mod_by,
                reference=reference,
                note=comp["note"],
            ).to_dict()
            if not is_scheduled:
                conn.execute(
                    "INSERT INTO payments (ref_type, ref_id, amount, payment_date, notes) VALUES (?, ?, ?, ?, ?)",
                    (ref_type, primary_ref_id, amt, p_date, comp["note"]),
                )
            ev_res = self._sync_settlement_bundle_tx(
                conn,
                ref_type=ref_type,
                invoice_number=inv_clean,
                direction=direction,
                total_amount=tot_inv,
                components=comps,
                extra_events=[evt] + adj_cash_events,
                operator_name=mod_by,
                eval_time=eval_time,
                party_id=resolved_pid,
                primary_ref_id=primary_ref_id,
            )
            self._sync_invoice_settlement_cache_tx(
                conn,
                ref_type,
                inv_clean,
                settled_paid=ev_res.settled_paid,
                total_amount=tot_inv,
                progress_state=ev_res.progress_state,
                subtype=resolve_detailed_settlement_subtype(
                    ev_res.payment_method_label, ev_res.progress_state, is_purchase=is_supplier
                ),
                operator_name=mod_by,
            )
            self.log_audit(conn, "ثبت پرداخت نقدی دفتر حساب", f"فاکتور {inv_clean} | مبلغ: {amt:,} | زمان‌بندی: {is_scheduled}")
            return {"invoice_number": inv_clean, "event_uid": evt["event_id"], "evaluation": ev_res.to_dict()}

        return self.run_write_transaction(_tx)

    def update_scheduled_or_cash_event(
        self,
        event_uid: str,
        action: str,  # finalize | cancel | reverse
        *,
        operator_id: Optional[int] = None,
        operator_name: str = "",
        note: str = "",
        eval_time: Any = None,
    ) -> dict:
        """Finalize a scheduled cash item or void/reverse a cash payment immutably."""
        uid = str(event_uid or "").strip()
        if not uid:
            raise ValueError("شناسه رویداد پرداخت مشخص نشده است.")
        act = str(action or "").strip().lower()
        if act not in ("finalize", "cancel", "reverse", "fail"):
            raise ValueError("عملیات پرداخت نقدی معتبر نیست.")
        mod_by = str(operator_name or "").strip()

        def _tx(conn):
            row = conn.execute("SELECT * FROM payment_events WHERE event_uid=?", (uid,)).fetchone()
            if not row:
                raise ValueError("رویداد پرداخت انتخاب‌شده یافت نشد.")
            already = conn.execute(
                "SELECT 1 FROM payment_events WHERE linked_event_id=? AND event_type IN ('payment', 'reversal', 'cancel') LIMIT 1",
                (uid,),
            ).fetchone()
            if already:
                raise ValueError("این رویداد قبلاً نهایی یا ابطال شده است.")
            ref_type = str(row["ref_type"] or "sale")
            direction = str(row["direction"] or settlement_domain.DIRECTION_RECEIVABLE)
            if direction == settlement_domain.DIRECTION_PAYABLE or ref_type == "batch":
                self._require_perm_if_acting(("suppliers.edit", "batches.edit"), "بروزرسانی رویداد نقدی تأمین‌کننده", conn=conn)
            else:
                self._require_perm_if_acting(("customers.edit", "sales.edit", "services.edit"), "بروزرسانی رویداد نقدی مشتری", conn=conn)
            inv_no = str(row["invoice_number"] or "")
            bundle = self._get_settlement_bundle_tx(conn, ref_type, inv_no, eval_time=eval_time)
            comps = list(bundle.get("components") or [])
            comp_id = str(row["component_id"] or "")
            target_comp = next((c for c in comps if c.get("component_id") == comp_id), None)
            if target_comp is None:
                target_comp = settlement_domain.PaymentComponent(
                    component_id=comp_id or settlement_domain.new_component_id("cmp"),
                    method=settlement_domain.METHOD_CASH,
                    amount=int(row["amount"] or 0),
                    paid_amount=int(row["amount"] or 0) if int(row["affects_settled"] or 0) > 0 else 0,
                    due_date=str(row["due_date"] or ""),
                    status="settled" if int(row["affects_settled"] or 0) > 0 else "scheduled",
                    is_immediate=(str(row["event_type"]) != "scheduled"),
                    direction=direction,
                ).to_dict()
                comps.append(target_comp)
            upd_comp, new_evt = settlement_domain.apply_cash_component_action(
                target_comp,
                act,
                operator_id=operator_id,
                operator_name=mod_by,
                note=note or str(row["note"] or ""),
            )
            new_evt["linked_event_id"] = uid
            if act == "finalize" and int(row["amount"] or 0) > 0:
                p_date_fin = self._canon_greg("", default_today=True)
                conn.execute(
                    "INSERT INTO payments (ref_type, ref_id, amount, payment_date, notes) VALUES (?, ?, ?, ?, ?)",
                    (ref_type, int(row["ref_id"] or 0), int(row["amount"] or 0), p_date_fin, note or str(row["note"] or "نهایی‌سازی پرداخت نقدی زمان‌بندی‌شده")),
                )
            new_comps = [upd_comp if c.get("component_id") == upd_comp.get("component_id") else c for c in comps]
            hdr = conn.execute(
                "SELECT total_amount FROM invoice_headers WHERE invoice_kind=? AND invoice_number=?",
                (ref_type, inv_no),
            ).fetchone()
            tot_inv = int(hdr["total_amount"] or 0) if hdr else int(bundle.get("total_amount") or 0)
            ev_res = self._sync_settlement_bundle_tx(
                conn,
                ref_type=ref_type,
                invoice_number=inv_no,
                direction=direction,
                total_amount=tot_inv,
                components=new_comps,
                extra_events=[new_evt],
                operator_name=mod_by,
                eval_time=eval_time,
                party_id=row["party_id"],
                primary_ref_id=int(row["ref_id"] or 0),
            )
            self._sync_invoice_settlement_cache_tx(
                conn,
                ref_type,
                inv_no,
                settled_paid=ev_res.settled_paid,
                total_amount=tot_inv,
                progress_state=ev_res.progress_state,
                subtype=resolve_detailed_settlement_subtype(
                    ev_res.payment_method_label, ev_res.progress_state, is_purchase=(ref_type == "batch")
                ),
                operator_name=mod_by,
            )
            self.log_audit(conn, "تغییر وضعیت پرداخت نقدی", f"فاکتور {inv_no} | رویداد {uid} -> {act}")
            return {"event_uid": new_evt["event_id"], "evaluation": ev_res.to_dict()}

        return self.run_write_transaction(_tx)

    def get_supplier_purchases_and_installments(self, supplier_id: Optional[int] = None, *, eval_time: Any = None) -> dict:
        sid = int(supplier_id) if supplier_id is not None else None
        s_clause = "WHERE b.supplier_id=?" if sid is not None else ""
        s_params = (sid,) if sid is not None else ()
        with self.get_connection() as conn:
            sup = conn.execute("SELECT * FROM suppliers WHERE id=?", (sid,)).fetchone() if sid is not None else None
            batches_rows = conn.execute(
                f"""
                SELECT b.id, b.batch_code, b.purchase_invoice_code, b.invoice_number, b.purchase_date,
                       b.initial_qty, (b.unit_purchase_price * b.initial_qty + b.extra_cost_total) AS total_amount,
                       b.paid_amount, b.settlement_status, b.payment_type, b.settlement_subtype,
                       b.check_due_date, b.check_status,
                       COALESCE(NULLIF(trim(COALESCE(p.brand, '') || ' ' || COALESCE(p.model, '')), ''), p.name, '-') AS product_label,
                       COALESCE(s.name, b.supplier_name_snapshot, '-') AS party_name
                FROM batches b
                LEFT JOIN products p ON p.id = b.product_id
                LEFT JOIN suppliers s ON s.id = b.supplier_id
                {s_clause}
                ORDER BY b.purchase_date DESC, b.id DESC
                """,
                s_params,
            ).fetchall()
            ip_clause = "WHERE pl.supplier_id=?" if sid is not None else ""
            installments_rows = conn.execute(
                f"""
                SELECT sp.*, pl.purchase_invoice_code, pl.batch_id,
                       COALESCE(s.name, '-') AS party_name
                FROM supplier_installment_payments sp
                JOIN supplier_installment_plans pl ON pl.id = sp.plan_id
                LEFT JOIN suppliers s ON s.id = pl.supplier_id
                {ip_clause}
                ORDER BY sp.due_date ASC, sp.installment_no ASC, sp.id ASC
                """,
                s_params,
            ).fetchall()
            chk_clause = "WHERE supplier_id=? AND direction='payable'" if sid is not None else "WHERE direction='payable'"
            check_rows = conn.execute(
                f"""
                SELECT * FROM checks
                {chk_clause}
                ORDER BY CASE status WHEN 'pending' THEN 0 WHEN 'bounced' THEN 1 ELSE 2 END, due_date ASC, id DESC
                """,
                s_params,
            ).fetchall()
            bundle_rows = conn.execute(
                "SELECT invoice_number, total_amount, settled_paid, overpaid_credit, progress_state, timing_state, components_json FROM settlement_bundles WHERE ref_type='batch'"
            ).fetchall()
            bundle_map = {str(b["invoice_number"]): dict(b) for b in bundle_rows}
            hdr_rows = conn.execute(
                "SELECT invoice_number, extra_cost_total, total_amount, paid_amount FROM invoice_headers WHERE invoice_kind='batch'"
            ).fetchall()
            hdr_map = {str(h["invoice_number"]): dict(h) for h in hdr_rows}
            b_list = [dict(r) for r in batches_rows]
            b_groups: dict[str, list[dict]] = {}
            for brow in b_list:
                inv_k = str(brow.get("purchase_invoice_code") or brow.get("invoice_number") or brow.get("batch_code") or "")
                b_groups.setdefault(inv_k, []).append(brow)
            for inv_k, g_rows in b_groups.items():
                binfo = bundle_map.get(inv_k)
                hinfo = hdr_map.get(inv_k) or {}
                if binfo:
                    try:
                        comps_b = json.loads(binfo.get("components_json") or "[]")
                    except Exception:
                        comps_b = []
                    line_totals = [max(0, int(r.get("total_amount") or 0)) for r in g_rows]
                    sum_lines = sum(line_totals)
                    inv_tot = max(0, int(binfo.get("total_amount") or 0)) if binfo.get("total_amount") is not None else max(sum_lines, int(hinfo.get("total_amount") or 0))
                    if inv_tot > sum_lines and g_rows:
                        diff_tot = inv_tot - sum_lines
                        g_rows[0]["total_amount"] = int(g_rows[0].get("total_amount") or 0) + diff_tot
                        line_totals[0] += diff_tot
                    elif 0 <= inv_tot < sum_lines and g_rows:
                        line_totals = pricing_domain.allocate_extra_cost(inv_tot, line_totals, "proportional")
                        for r_idx, brow in enumerate(g_rows):
                            brow["total_amount"] = int(line_totals[r_idx])
                    eff_paid_b = max(
                        sum(max(0, int(r.get("paid_amount") or 0)) for r in g_rows),
                        int(binfo.get("settled_paid") or 0),
                    )
                    ev_b = settlement_domain.evaluate_settlement(
                        inv_tot,
                        comps_b,
                        settled_paid_override=eff_paid_b,
                        eval_time=eval_time,
                        direction=settlement_domain.DIRECTION_PAYABLE,
                    )
                    overpaid_b = int(binfo.get("overpaid_credit") or ev_b.overpaid_credit or 0)
                    alloc_b = pricing_domain.allocate_extra_cost(
                        min(inv_tot, ev_b.settled_paid),
                        line_totals,
                        "proportional",
                    )
                    excess_b = max(0, ev_b.settled_paid - min(inv_tot, ev_b.settled_paid))
                    for r_idx, brow in enumerate(g_rows):
                        row_paid = int(alloc_b[r_idx]) if r_idx < len(alloc_b) else 0
                        if r_idx == 0 and excess_b > 0:
                            row_paid += excess_b
                        row_ov = overpaid_b if r_idx == 0 else 0
                        brow["paid_amount"] = row_paid
                        brow["overpaid_credit"] = row_ov
                        brow["invoice_total_amount"] = inv_tot
                        brow["invoice_paid_amount"] = ev_b.settled_paid
                        brow["invoice_overpaid_credit"] = overpaid_b
                        brow["settlement_status"] = ev_b.progress_state
                        brow["timing_state"] = ev_b.timing_state
                        if overpaid_b > 0 and r_idx == 0:
                            bal = -overpaid_b
                        elif overpaid_b > 0:
                            bal = 0
                        else:
                            bal = int(brow.get("total_amount") or 0) - row_paid
                        _, brow["balance_direction_label"] = settlement_domain.party_balance_label("supplier", bal, detailed=True)
                else:
                    line_totals = [max(0, int(r.get("total_amount") or 0)) for r in g_rows]
                    sum_lines = sum(line_totals)
                    inv_tot = max(sum_lines, int(hinfo.get("total_amount") or 0))
                    if inv_tot > sum_lines and g_rows:
                        diff_tot = inv_tot - sum_lines
                        g_rows[0]["total_amount"] = int(g_rows[0].get("total_amount") or 0) + diff_tot
                        line_totals[0] += diff_tot
                    inv_paid = max(
                        sum(max(0, int(r.get("paid_amount") or 0)) for r in g_rows),
                        int(hinfo.get("paid_amount") or 0),
                    )
                    overpaid_b = max(0, inv_paid - inv_tot)
                    alloc_b = pricing_domain.allocate_extra_cost(min(inv_tot, inv_paid), line_totals, "proportional") if g_rows else []
                    excess_b = max(0, inv_paid - min(inv_tot, inv_paid))
                    inv_st = normalize_settlement_status_label("", "", inv_paid, inv_tot)
                    for r_idx, brow in enumerate(g_rows):
                        row_paid = int(alloc_b[r_idx]) if len(g_rows) > 1 or inv_paid > int(brow.get("paid_amount") or 0) else int(brow.get("paid_amount") or 0)
                        if r_idx == 0 and len(g_rows) > 1 and excess_b > 0:
                            row_paid += excess_b
                        elif len(g_rows) == 1:
                            row_paid = inv_paid
                        brow["paid_amount"] = row_paid
                        brow["overpaid_credit"] = overpaid_b if r_idx == 0 else 0
                        brow["settlement_status"] = inv_st if len(g_rows) == 1 else normalize_settlement_status_label(
                            brow.get("settlement_status"),
                            brow.get("payment_type"),
                            row_paid,
                            int(brow.get("total_amount") or 0),
                        )
                        brow["timing_state"] = ""
                        brow["invoice_total_amount"] = inv_tot
                        brow["invoice_paid_amount"] = inv_paid
                        brow["invoice_overpaid_credit"] = overpaid_b
                        bal = (-overpaid_b if r_idx == 0 else 0) if overpaid_b > 0 else (int(brow.get("total_amount") or 0) - row_paid)
                        _, brow["balance_direction_label"] = settlement_domain.party_balance_label("supplier", bal, detailed=True)

            active_cal = self.cfg.get("calendar_type", "jalali")
            b_list.sort(
                key=lambda r: (
                    chronological_sort_key(r.get("purchase_date"), fallback_cal=active_cal) or (-1, 0, 0, 0, 0, 0),
                    int(r.get("id") or 0),
                ),
                reverse=True,
            )
            inst_list = []
            for r in installments_rows:
                d = dict(r)
                rem = max(0, int(d.get("due_amount") or 0) - int(d.get("paid_amount") or 0))
                d["timing_state"] = settlement_domain.evaluate_due_timing(
                    d.get("due_date"),
                    eval_time=eval_time,
                    is_paid=(rem == 0),
                    tz_name=d.get("due_timezone") or settlement_domain.DEFAULT_TIMEZONE_NAME,
                )
                inst_list.append(d)

            c_list = []
            for r in check_rows:
                d = dict(r)
                is_pd = str(d.get("status") or "") == "cleared"
                d["timing_state"] = settlement_domain.evaluate_due_timing(
                    d.get("due_date"),
                    eval_time=eval_time,
                    is_check=True,
                    is_paid=is_pd,
                    tz_name=d.get("due_timezone") or settlement_domain.DEFAULT_TIMEZONE_NAME,
                )
                c_list.append(d)
            c_list.sort(
                key=lambda r: (
                    chronological_sort_key(r.get("updated_at") or r.get("created_at") or r.get("due_date")) or (-1, 0, 0, 0, 0, 0),
                    int(r.get("id") or 0),
                ),
                reverse=True,
            )
            cash_events = self._get_party_cash_events_tx(conn, "supplier", sid, eval_time=eval_time)
            return {
                "supplier": dict(sup) if sup else None,
                "batches": b_list,
                "cash_events": cash_events,
                "installments": inst_list,
                "checks": c_list,
            }

    def get_supplier_installments_overview(self, today_str: str = "", *, eval_time: Any = None) -> dict:
        eff_eval = eval_time if eval_time is not None else (str(today_str or "").strip() or None)
        with self.get_connection() as conn:
            open_rows = conn.execute(
                """
                SELECT sp.due_date, sp.due_amount, sp.paid_amount,
                       COALESCE(sp.due_timezone, pl.due_timezone, 'Asia/Tehran') AS due_tz
                FROM supplier_installment_payments sp
                JOIN supplier_installment_plans pl ON pl.id = sp.plan_id
                WHERE pl.status = 'active' AND sp.status <> 'paid'
                """
            ).fetchall()
            total_unpaid_installments = 0
            overdue_count = 0
            overdue_amount = 0
            open_count = 0
            for r in open_rows:
                rem = max(0, int(r["due_amount"] or 0) - int(r["paid_amount"] or 0))
                if rem <= 0:
                    continue
                total_unpaid_installments += rem
                open_count += 1
                timing = settlement_domain.evaluate_due_timing(
                    r["due_date"],
                    eval_time=eff_eval,
                    is_check=False,
                    is_paid=False,
                    tz_name=str(r["due_tz"] or settlement_domain.DEFAULT_TIMEZONE_NAME),
                )
                if timing == settlement_domain.TIMING_OVERDUE:
                    overdue_count += 1
                    overdue_amount += rem
            sup_debt = conn.execute(
                """
                SELECT COALESCE(SUM(MAX(0, inv_tot - inv_paid)), 0)
                FROM (
                    SELECT
                        COALESCE(NULLIF(b.purchase_invoice_code, ''), NULLIF(b.invoice_number, ''), b.batch_code) AS inv_key,
                        COALESCE(SUM(b.unit_purchase_price * b.initial_qty), 0)
                            + MAX(COALESCE(SUM(b.extra_cost_total), 0), COALESCE(MAX(ih.extra_cost_total), 0)) AS inv_tot,
                        MIN(
                            COALESCE(SUM(b.unit_purchase_price * b.initial_qty), 0)
                                + MAX(COALESCE(SUM(b.extra_cost_total), 0), COALESCE(MAX(ih.extra_cost_total), 0)),
                            MAX(COALESCE(SUM(b.paid_amount), 0), COALESCE(MAX(ih.paid_amount), 0))
                        ) AS inv_paid
                    FROM batches b
                    LEFT JOIN invoice_headers ih
                           ON ih.invoice_kind='batch'
                          AND ih.invoice_number=COALESCE(NULLIF(b.purchase_invoice_code, ''), NULLIF(b.invoice_number, ''), b.batch_code)
                    GROUP BY COALESCE(NULLIF(b.purchase_invoice_code, ''), NULLIF(b.invoice_number, ''), b.batch_code)
                )
                """
            ).fetchone()[0]
            return {
                "total_unpaid_installments": int(total_unpaid_installments),
                "overdue_count": int(overdue_count),
                "overdue_amount": int(overdue_amount),
                "open_count": int(open_count),
                "total_supplier_debt": int(sup_debt or 0),
            }

    # =========================================================================
    # پیش‌فاکتورها (Proforma Invoices & Mixed Product/Service)
    # =========================================================================
    def _prepare_proforma_items(self, items, notes: str = ""):
        if not items or not isinstance(items, (list, tuple)):
            raise ValueError("حداقل یک قلم کالا یا خدمت برای ثبت پیش‌فاکتور لازم است.")
        prepared = []
        total_amount = 0
        for raw in items:
            kind = str(raw.get("item_kind") or "").strip().lower()
            if not kind:
                kind = "service" if (raw.get("service_id") is not None or raw.get("service_name")) and raw.get("batch_id") is None else "product"
            if kind == "service":
                srv_id = self._batch_optional_id(raw.get("service_id"), "خدمت")
                q = self._batch_integer(raw.get("qty", 1), "تعداد", minimum=1)
                act_u_raw = self._batch_integer(raw.get("actual_unit_price", raw.get("service_fee", 0)), "هزینه خدمت")
                sug_u = self._batch_integer(raw.get("suggested_unit_price", act_u_raw), "تعرفه مرجع")
                var_c_ps = str(raw.get("variance_choice") or "").strip()
                lp_ps = pricing_domain.compute_line_pricing(
                    sug_u, act_u_raw, q, variance_choice=var_c_ps, context=pricing_domain.CONTEXT_CUSTOMER
                )
                act_u = act_u_raw if int(lp_ps["line_total"]) == (act_u_raw * q) else sug_u
                scost = self._batch_integer(
                    raw.get("item_extra_cost", raw.get("extra_cost_share", raw.get("side_cost", 0))),
                    "هزینه جانبی",
                )
                line_tot = self._sqlite_integer(int(lp_ps["line_total"]), "مبلغ کل ردیف خدمت پیش‌فاکتور")
                total_amount = self._sqlite_integer(total_amount + line_tot, "جمع کل پیش‌فاکتور")
                prepared.append({
                    "item_kind": "service",
                    "product_id": None,
                    "batch_id": None,
                    "service_id": srv_id,
                    "service_type": str(raw.get("service_type") or "خدمات عمومی").strip(),
                    "service_name": str(raw.get("service_name") or raw.get("description") or "خدمت فنی").strip(),
                    "item_extra_cost": scost,
                    "side_cost": 0,
                    "qty": q,
                    "suggested_unit_price": sug_u,
                    "actual_unit_price": act_u,
                    "line_total": line_tot,
                    "serial_number": "",
                    "warranty_company": "",
                    "warranty_start": "",
                    "warranty_months": 0,
                    "warranty_days": 0,
                    "warranty_end": "",
                    "specifications": "",
                    "colors_json": "[]",
                    "notes": str(raw.get("notes") or raw.get("description") or notes or "").strip(),
                    **self._apply_proforma_item_settlement(raw, line_tot),
                })
            else:
                pid = self._batch_integer(raw.get("product_id"), "کالا", minimum=1)
                bid = self._batch_integer(raw.get("batch_id"), "محموله", minimum=1)
                q = self._batch_integer(raw.get("qty"), "تعداد", minimum=1)
                sug_u = self._batch_integer(raw.get("suggested_unit_price", raw.get("actual_unit_price", 0)), "قیمت پیشنهادی واحد")
                act_u_raw = self._batch_integer(raw.get("actual_unit_price"), "قیمت واحد")
                var_c_pp = str(raw.get("variance_choice") or "").strip()
                lp_pp = pricing_domain.compute_line_pricing(
                    sug_u, act_u_raw, q, variance_choice=var_c_pp, context=pricing_domain.CONTEXT_CUSTOMER
                )
                act_u = act_u_raw if int(lp_pp["line_total"]) == (act_u_raw * q) else sug_u
                item_extra_p = self._batch_integer(raw.get("item_extra_cost", 0), "هزینه جانبی ردیف")
                line_tot = self._sqlite_integer(int(lp_pp["line_total"]), "مبلغ کل ردیف پیش‌فاکتور")
                total_amount = self._sqlite_integer(total_amount + line_tot, "جمع کل پیش‌فاکتور")
                prepared.append({
                    "item_kind": "product",
                    "product_id": pid,
                    "batch_id": bid,
                    "service_id": None,
                    "service_type": "",
                    "service_name": "",
                    "item_extra_cost": item_extra_p,
                    "side_cost": 0,
                    "qty": q,
                    "suggested_unit_price": sug_u,
                    "actual_unit_price": act_u,
                    "line_total": line_tot,
                    "serial_number": str(raw.get("serial_number") or "").strip(),
                    "warranty_company": str(raw.get("warranty_company") or "").strip(),
                    "warranty_start": self._canon_greg(raw.get("warranty_start")),
                    "warranty_months": int(raw.get("warranty_months") or 0),
                    "warranty_days": int(raw.get("warranty_days") if raw.get("warranty_days") is not None else int(raw.get("warranty_months") or 0) * 30),
                    "warranty_end": self._canon_greg(raw.get("warranty_end")),
                    "specifications": str(raw.get("specifications") or ""),
                    "colors_json": json.dumps(self._normalize_color_list(raw.get("colors")) or [], ensure_ascii=False),
                    "notes": str(raw.get("notes") or notes or "").strip(),
                    **self._apply_proforma_item_settlement(raw, line_tot),
                })
        return prepared, total_amount

    @staticmethod
    def _apply_proforma_item_settlement(raw: dict, line_tot: int, default_meta: Optional[dict] = None) -> dict:
        dm = default_meta or {}
        raw_st = str(raw.get("settlement_status") or dm.get("settlement_status") or settlement_domain.PROGRESS_SETTLED).strip()
        is_inst_alias = raw_st == "فروش اقساطی"
        st = settlement_domain.PROGRESS_PARTIAL if is_inst_alias else settlement_domain.normalize_settlement_status_label(raw_st)
        pt = str(raw.get("payment_type") or dm.get("payment_type") or "cash").strip().lower()
        sub = str(raw.get("settlement_subtype") or dm.get("settlement_subtype") or "").strip()
        if sub == "تسویه چکی" and not is_inst_alias:
            pt = "check"
        elif is_inst_alias:
            pt = "installment"
        elif pt not in ("cash", "check", "installment", "partial", "mixed"):
            pt = "cash"
        raw_paid = raw.get("paid_amount")
        if st == settlement_domain.PROGRESS_UNSETTLED:
            paid = 0
            if pt == "cash":
                pt = "partial"
        elif st == settlement_domain.PROGRESS_SETTLED and raw_paid is None:
            paid = line_tot
        else:
            paid = min(
                line_tot,
                max(0, int(raw_paid if raw_paid is not None else (line_tot if st == settlement_domain.PROGRESS_SETTLED else 0))),
            )
            if st == settlement_domain.PROGRESS_PARTIAL and paid == 0:
                st = settlement_domain.PROGRESS_UNSETTLED
            if st != settlement_domain.PROGRESS_SETTLED and pt == "cash":
                pt = "partial"
        resolved_sub = resolve_detailed_settlement_subtype(pt, st, sub, is_purchase=False)
        chk_due = str(raw.get("check_due_date") or dm.get("check_due_date") or "").strip() if pt == "check" else ""
        chk_st = str(raw.get("check_status") or dm.get("check_status") or "").strip() if pt == "check" else ""
        return {
            "settlement_status": st,
            "settlement_subtype": resolved_sub,
            "paid_amount": paid,
            "payment_type": pt,
            "check_due_date": chk_due,
            "check_status": chk_st,
        }

    def _normalize_proforma_payment_meta(
        self,
        total_amount: int,
        dt_str: str,
        *,
        payment_type: str = "cash",
        settlement_status: str = settlement_domain.PROGRESS_SETTLED,
        settlement_subtype: str = "تسویه نقدی",
        paid_amount=None,
        check_due_date: str = "",
        check_status: str = "",
        installment_plan=None,
    ) -> dict:
        clean_sub = str(settlement_subtype or "").strip()
        ptype = str(payment_type or "cash").strip().lower()
        if installment_plan:
            ptype = "installment"
        elif clean_sub == "تسویه چکی":
            ptype = "check"
        elif ptype not in ("cash", "check", "installment", "partial"):
            ptype = "cash"
        clean_chk_due = str(check_due_date or "").strip() if ptype == "check" else ""
        clean_chk_st = (
            ("cleared" if str(check_status or "").strip().lower() in ("cleared", "وصول شده", "وصول‌شده")
             else ("bounced" if str(check_status or "").strip().lower() in ("bounced", "برگشتی", "برگشت خورده") else "pending"))
            if ptype == "check" else ""
        )
        first_inst_paid = False
        inst_count = 4
        inst_interval = 30
        inst_start_due = ""
        if installment_plan:
            paid_val = self._batch_integer(
                installment_plan.get("down_payment", paid_amount if paid_amount is not None else 0),
                "پیش‌پرداخت",
            )
            inst_count = self._batch_integer(installment_plan.get("count", 4), "تعداد اقساط", minimum=1)
            inst_interval = self._batch_integer(installment_plan.get("interval_days", 30), "فاصله اقساط (روز)", minimum=1)
            inst_start_due = self._canon_greg(installment_plan.get("start_due_date") or dt_str, default_today=True)
            first_inst_paid = bool(installment_plan.get("first_installment_paid", False))
            st_val = (
                settlement_domain.PROGRESS_SETTLED if (paid_val >= total_amount and total_amount > 0)
                else (settlement_domain.PROGRESS_PARTIAL if (paid_val > 0 or first_inst_paid) else settlement_domain.PROGRESS_UNSETTLED)
            )
            clean_sub = resolve_detailed_settlement_subtype("installment", st_val, "", is_purchase=False)
        else:
            st_val = normalize_settlement_status_label(settlement_status)
            if st_val not in (settlement_domain.PROGRESS_SETTLED, settlement_domain.PROGRESS_UNSETTLED, settlement_domain.PROGRESS_PARTIAL):
                st_val = settlement_domain.PROGRESS_SETTLED
            if ptype == "partial":
                ptype = "cash"
            if ptype == "check" and clean_chk_st != "cleared":
                st_val = settlement_domain.PROGRESS_UNSETTLED
                paid_val = 0
                clean_sub = resolve_detailed_settlement_subtype("check", st_val, clean_sub, is_purchase=False)
            elif st_val == settlement_domain.PROGRESS_SETTLED:
                paid_val = total_amount if paid_amount is None else max(0, self._batch_integer(paid_amount, "مبلغ دریافتی"))
                if paid_val == 0 and paid_amount is None:
                    paid_val = total_amount
                clean_sub = resolve_detailed_settlement_subtype(ptype, st_val, clean_sub, is_purchase=False)
            elif st_val == settlement_domain.PROGRESS_UNSETTLED:
                paid_val = 0
                clean_sub = resolve_detailed_settlement_subtype(ptype, st_val, clean_sub, is_purchase=False)
            else:
                paid_val = min(total_amount, self._batch_integer(paid_amount or 0, "مبلغ دریافتی"))
                clean_sub = resolve_detailed_settlement_subtype(ptype, st_val, clean_sub, is_purchase=False)
        return {
            "payment_type": ptype,
            "settlement_status": st_val,
            "settlement_subtype": clean_sub,
            "paid_amount": paid_val,
            "check_due_date": clean_chk_due,
            "check_status": clean_chk_st,
            "first_installment_paid": 1 if first_inst_paid else 0,
            "installment_count": inst_count,
            "installment_interval_days": inst_interval,
            "installment_start_due": inst_start_due,
        }

    def add_proforma_invoice(
        self,
        proforma_number,
        items,
        *,
        customer_id=None,
        customer_name="",
        customer_phone="",
        seller_employee_id=None,
        proforma_datetime="",
        valid_until="",
        extra_cost_total=0,
        extra_cost_mode="proportional",
        payment_type="cash",
        settlement_status="تسویه شده",
        settlement_subtype="تسویه نقدی",
        paid_amount=None,
        check_due_date="",
        check_status="pending",
        installment_plan=None,
        settlement_components=None,
        notes="",
        operator_name="",
    ) -> str:
        clean_num = str(proforma_number or "").strip()
        self._require_perm_if_acting("proforma.create", "ثبت پیش‌فاکتور")
        customer_id = self._batch_optional_id(customer_id, "مشتری")
        seller_employee_id = self._batch_optional_id(seller_employee_id, "فروشنده")
        c_name = str(customer_name or "").strip()
        c_phone = str(customer_phone or "").strip()
        dt_str = self._canon_utc(proforma_datetime)
        v_until = self._canon_greg(valid_until)
        clean_notes = str(notes or "").strip()
        resolved_extra_mode = normalize_extra_cost_mode(extra_cost_mode)
        hdr_extra = self._batch_integer(extra_cost_total, "هزینه جانبی کل")
        prepared, items_total = self._prepare_proforma_items(items, clean_notes)
        pf_shares = allocate_extra_cost(
            hdr_extra,
            [it["line_total"] for it in prepared],
            resolved_extra_mode,
            quantities=[int(it["qty"] or 1) for it in prepared],
        )
        total_item_extra = 0
        for it, eshare in zip(prepared, pf_shares):
            i_ext = int(it.get("item_extra_cost") or 0) if hdr_extra == 0 else 0
            it["extra_cost_share"] = i_ext + eshare
            total_item_extra += i_ext
        effective_hdr_extra = hdr_extra if hdr_extra > 0 else total_item_extra
        total_amount = self._sqlite_integer(items_total + effective_hdr_extra, "جمع کل پیش‌فاکتور با هزینه جانبی")
        pmeta = self._normalize_proforma_payment_meta(
            total_amount,
            dt_str,
            payment_type=payment_type,
            settlement_status=settlement_status,
            settlement_subtype=settlement_subtype,
            paid_amount=paid_amount,
            check_due_date=check_due_date,
            check_status=check_status,
            installment_plan=installment_plan,
        )
        pf_norm_comps = None
        if settlement_components is not None:
            pf_norm_comps, _ = settlement_domain.normalize_component_payload(
                total_amount,
                settlement_components,
                direction=settlement_domain.DIRECTION_RECEIVABLE,
                counterparty=c_name,
                allow_excess_credit=True,
                allow_under_allocation=True,
                operator_name=operator_name,
            )
            pf_eval = settlement_domain.evaluate_settlement(total_amount, pf_norm_comps, direction=settlement_domain.DIRECTION_RECEIVABLE)
            pmeta["settlement_status"] = pf_eval.progress_state
            pmeta["paid_amount"] = min(total_amount, pf_eval.settled_paid)
            pmeta["settlement_subtype"] = resolve_detailed_settlement_subtype(pf_eval.payment_method_label, pf_eval.progress_state)
        mod_by = str(operator_name or "").strip()
        mod_at = datetime_format.now_utc_iso()

        def _tx(conn):
            nonlocal clean_num, customer_id
            if not clean_num:
                clean_num = self._next_available_invoice_code(conn, "proforma", "proforma_number", "PI-", 1001)
            else:
                dup = conn.execute(
                    "SELECT id FROM proforma_invoices WHERE proforma_number=?",
                    (clean_num,),
                ).fetchone()
                if dup:
                    clean_num = self._next_available_invoice_code(conn, "proforma", "proforma_number", "PI-", 1001)
            if customer_id is None and c_name and c_name != "مشتری حضوری":
                row_cust = conn.execute(
                    "SELECT id FROM customers WHERE name=? AND (?='' OR phone=?) ORDER BY id DESC LIMIT 1",
                    (c_name, c_phone, c_phone),
                ).fetchone()
                if row_cust:
                    customer_id = int(row_cust["id"])
            cur = conn.execute(
                """
                INSERT INTO proforma_invoices (
                    proforma_number, customer_id, customer_name, customer_phone, seller_employee_id,
                    proforma_datetime, valid_until, status, converted_sale_invoice, converted_service_invoice,
                    total_amount, extra_cost_total, extra_cost_mode, payment_type, settlement_status, settlement_subtype,
                    paid_amount, check_due_date, check_status, first_installment_paid,
                    installment_count, installment_interval_days, installment_start_due,
                    notes, last_modified_by, last_modified_at, timezone_snapshot
                ) VALUES (?, ?, ?, ?, ?, ?, ?, 'open', '', '', ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    clean_num, customer_id, c_name, c_phone, seller_employee_id,
                    dt_str, v_until, total_amount, effective_hdr_extra, resolved_extra_mode,
                    pmeta["payment_type"], pmeta["settlement_status"], pmeta["settlement_subtype"],
                    pmeta["paid_amount"], pmeta["check_due_date"], pmeta["check_status"],
                    pmeta["first_installment_paid"], pmeta["installment_count"],
                    pmeta["installment_interval_days"], pmeta["installment_start_due"],
                    clean_notes, mod_by, mod_at, self._active_timezone_name(conn=conn),
                ),
            )
            pf_id = int(cur.lastrowid)
            for line_no, item in enumerate(prepared, start=1):
                conn.execute(
                    """
                    INSERT INTO proforma_items (
                        proforma_id, line_no, product_id, batch_id, qty,
                        suggested_unit_price, actual_unit_price, line_total,
                        serial_number, warranty_company, warranty_start, warranty_months,
                        warranty_days, warranty_end, specifications, colors_json, notes,
                        item_kind, service_id, service_type, service_name, side_cost, extra_cost_share,
                        settlement_status, settlement_subtype, paid_amount, payment_type, check_due_date, check_status
                    ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                    """,
                    (
                        pf_id, line_no, item["product_id"], item["batch_id"], item["qty"],
                        item["suggested_unit_price"], item["actual_unit_price"], item["line_total"],
                        item["serial_number"], item["warranty_company"], item["warranty_start"],
                        item["warranty_months"], item["warranty_days"], item["warranty_end"],
                        item["specifications"], item["colors_json"], item["notes"],
                        item["item_kind"], item["service_id"], item["service_type"],
                        item["service_name"], item["side_cost"], int(item.get("extra_cost_share") or 0),
                        item["settlement_status"], item["settlement_subtype"], int(item["paid_amount"]),
                        item["payment_type"], item["check_due_date"], item["check_status"],
                    ),
                )
            if pf_norm_comps is not None:
                self._sync_settlement_bundle_tx(
                    conn,
                    ref_type="proforma",
                    invoice_number=clean_num,
                    direction=settlement_domain.DIRECTION_RECEIVABLE,
                    total_amount=total_amount,
                    components=pf_norm_comps,
                    extra_events=None,
                    operator_name=mod_by,
                    settled_paid_override=pmeta["paid_amount"],
                    party_id=customer_id,
                    primary_ref_id=pf_id,
                )
            self.log_audit(
                conn,
                "ثبت پیش‌فاکتور",
                f"شماره: {clean_num} | مشتری: {c_name or 'حضوری'} | مبلغ کل: {total_amount:,}",
            )
            return clean_num

        return self.run_write_transaction(_tx)

    def update_proforma_invoice(
        self,
        proforma_id: int,
        proforma_number: str,
        items,
        *,
        customer_id=None,
        customer_name="",
        customer_phone="",
        seller_employee_id=None,
        proforma_datetime="",
        valid_until="",
        status="open",
        extra_cost_total=0,
        extra_cost_mode="proportional",
        payment_type="cash",
        settlement_status="تسویه شده",
        settlement_subtype="تسویه نقدی",
        paid_amount=None,
        check_due_date="",
        check_status="pending",
        installment_plan=None,
        settlement_components=None,
        notes="",
        operator_name="",
        expected_row_version=None,
    ) -> str:
        pf_id = self._batch_integer(proforma_id, "شناسه پیش‌فاکتور", minimum=1)
        self._require_perm_if_acting("proforma.edit", "ویرایش پیش‌فاکتور")
        clean_num = str(proforma_number or "").strip()
        customer_id = self._batch_optional_id(customer_id, "مشتری")
        seller_employee_id = self._batch_optional_id(seller_employee_id, "فروشنده")
        c_name = str(customer_name or "").strip()
        c_phone = str(customer_phone or "").strip()
        dt_str = self._canon_utc(proforma_datetime) if str(proforma_datetime or "").strip() else datetime_format.now_utc_iso()
        v_until = self._canon_greg(valid_until)
        clean_st = str(status or "open").strip().lower()
        if clean_st not in ("open", "cancelled"):
            clean_st = "open"
        clean_notes = str(notes or "").strip()
        resolved_extra_mode = normalize_extra_cost_mode(extra_cost_mode)
        hdr_extra = self._batch_integer(extra_cost_total, "هزینه جانبی کل")
        prepared, items_total = self._prepare_proforma_items(items, clean_notes)
        pf_shares = allocate_extra_cost(
            hdr_extra,
            [it["line_total"] for it in prepared],
            resolved_extra_mode,
            quantities=[int(it["qty"] or 1) for it in prepared],
        )
        total_item_extra = 0
        for it, eshare in zip(prepared, pf_shares):
            i_ext = int(it.get("item_extra_cost") or 0) if hdr_extra == 0 else 0
            it["extra_cost_share"] = i_ext + eshare
            total_item_extra += i_ext
        effective_hdr_extra = hdr_extra if hdr_extra > 0 else total_item_extra
        total_amount = self._sqlite_integer(items_total + effective_hdr_extra, "جمع کل پیش‌فاکتور با هزینه جانبی")
        pmeta = self._normalize_proforma_payment_meta(
            total_amount,
            dt_str,
            payment_type=payment_type,
            settlement_status=settlement_status,
            settlement_subtype=settlement_subtype,
            paid_amount=paid_amount,
            check_due_date=check_due_date,
            check_status=check_status,
            installment_plan=installment_plan,
        )
        pf_norm_comps = None
        if settlement_components is not None:
            pf_norm_comps, _ = settlement_domain.normalize_component_payload(
                total_amount,
                settlement_components,
                direction=settlement_domain.DIRECTION_RECEIVABLE,
                counterparty=c_name,
                allow_excess_credit=True,
                allow_under_allocation=True,
                operator_name=operator_name,
            )
            pf_eval = settlement_domain.evaluate_settlement(total_amount, pf_norm_comps, direction=settlement_domain.DIRECTION_RECEIVABLE)
            pmeta["settlement_status"] = pf_eval.progress_state
            pmeta["paid_amount"] = min(total_amount, pf_eval.settled_paid)
            pmeta["settlement_subtype"] = resolve_detailed_settlement_subtype(pf_eval.payment_method_label, pf_eval.progress_state)
        mod_by = str(operator_name or "").strip()
        mod_at = datetime_format.now_utc_iso()

        def _tx(conn):
            old = self._check_row_version(conn, "proforma_invoices", pf_id, expected_row_version, "پیش‌فاکتور")
            if old is None:
                old = conn.execute("SELECT * FROM proforma_invoices WHERE id=?", (pf_id,)).fetchone()
            if not old:
                raise ValueError("پیش‌فاکتور انتخاب‌شده یافت نشد.")
            if str(old["status"]) == "converted":
                raise ValueError("پیش‌فاکتور تبدیل‌شده به فاکتور فروش قابل ویرایش نیست.")
            final_num = clean_num or str(old["proforma_number"])
            conn.execute(
                """
                UPDATE proforma_invoices
                SET proforma_number=?, customer_id=?, customer_name=?, customer_phone=?,
                    seller_employee_id=?, proforma_datetime=?, valid_until=?, status=?,
                    total_amount=?, extra_cost_total=?, extra_cost_mode=?, payment_type=?, settlement_status=?,
                    settlement_subtype=?, paid_amount=?, check_due_date=?, check_status=?,
                    first_installment_paid=?, installment_count=?, installment_interval_days=?,
                    installment_start_due=?, notes=?, last_modified_by=?, last_modified_at=?
                WHERE id=?
                """,
                (
                    final_num, customer_id, c_name, c_phone, seller_employee_id,
                    dt_str or old["proforma_datetime"], v_until, clean_st,
                    total_amount, effective_hdr_extra, resolved_extra_mode,
                    pmeta["payment_type"], pmeta["settlement_status"], pmeta["settlement_subtype"],
                    pmeta["paid_amount"], pmeta["check_due_date"], pmeta["check_status"],
                    pmeta["first_installment_paid"], pmeta["installment_count"],
                    pmeta["installment_interval_days"], pmeta["installment_start_due"],
                    clean_notes, mod_by, mod_at, pf_id,
                ),
            )
            conn.execute("DELETE FROM proforma_items WHERE proforma_id=?", (pf_id,))
            for line_no, item in enumerate(prepared, start=1):
                conn.execute(
                    """
                    INSERT INTO proforma_items (
                        proforma_id, line_no, product_id, batch_id, qty,
                        suggested_unit_price, actual_unit_price, line_total,
                        serial_number, warranty_company, warranty_start, warranty_months,
                        warranty_days, warranty_end, specifications, colors_json, notes,
                        item_kind, service_id, service_type, service_name, side_cost, extra_cost_share,
                        settlement_status, settlement_subtype, paid_amount, payment_type, check_due_date, check_status
                    ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                    """,
                    (
                        pf_id, line_no, item["product_id"], item["batch_id"], item["qty"],
                        item["suggested_unit_price"], item["actual_unit_price"], item["line_total"],
                        item["serial_number"], item["warranty_company"], item["warranty_start"],
                        item["warranty_months"], item["warranty_days"], item["warranty_end"],
                        item["specifications"], item["colors_json"], item["notes"],
                        item["item_kind"], item["service_id"], item["service_type"],
                        item["service_name"], item["side_cost"], int(item.get("extra_cost_share") or 0),
                        item["settlement_status"], item["settlement_subtype"], int(item["paid_amount"]),
                        item["payment_type"], item["check_due_date"], item["check_status"],
                    ),
                )
            if pf_norm_comps is not None:
                self._sync_settlement_bundle_tx(
                    conn,
                    ref_type="proforma",
                    invoice_number=final_num,
                    direction=settlement_domain.DIRECTION_RECEIVABLE,
                    total_amount=total_amount,
                    components=pf_norm_comps,
                    extra_events=None,
                    operator_name=mod_by,
                    settled_paid_override=pmeta["paid_amount"],
                    party_id=customer_id,
                    primary_ref_id=pf_id,
                )
            self.log_audit(conn, "ویرایش پیش‌فاکتور", f"شماره: {final_num} | مبلغ کل: {total_amount:,}")
            return final_num

        return self.run_write_transaction(_tx)

    def append_services_to_proforma(
        self,
        proforma_id: Optional[int],
        service_items,
        *,
        proforma_number: str = "",
        customer_id: Optional[int] = None,
        customer_name: str = "",
        customer_phone: str = "",
        seller_employee_id: Optional[int] = None,
        proforma_datetime: str = "",
        extra_cost_total: int = 0,
        extra_cost_mode: str = "proportional",
        notes: str = "",
        operator_name: str = "",
    ) -> dict:
        """Append service items to an existing open proforma or create a new PI- proforma."""
        resolved_extra_mode = normalize_extra_cost_mode(extra_cost_mode)
        norm_srv = []
        for raw in (service_items or []):
            q_srv = max(1, int(raw.get("qty") or 1))
            unit_u = int(
                raw.get("unit_service_fee", raw.get("actual_unit_price", 0))
                if (raw.get("unit_service_fee") is not None or raw.get("actual_unit_price") is not None)
                else (int(raw.get("service_fee") or 0) // q_srv if q_srv > 1 else int(raw.get("service_fee") or 0))
            )
            norm_srv.append({
                "item_kind": "service",
                "service_id": raw.get("service_id"),
                "service_type": str(raw.get("service_type") or "").strip(),
                "service_name": str(raw.get("service_name") or raw.get("description") or "").strip(),
                "qty": q_srv,
                "actual_unit_price": unit_u,
                "suggested_unit_price": int(raw.get("suggested_unit_price", unit_u) or 0),
                "item_extra_cost": int(raw.get("item_extra_cost", raw.get("extra_cost_share", raw.get("side_cost", 0))) or 0),
                "side_cost": 0,
                "notes": str(raw.get("description") or raw.get("notes") or notes or "").strip(),
            })
        if proforma_id is None:
            new_num = self.add_proforma_invoice(
                proforma_number,
                norm_srv,
                customer_id=customer_id,
                customer_name=customer_name,
                customer_phone=customer_phone,
                seller_employee_id=seller_employee_id,
                proforma_datetime=proforma_datetime,
                extra_cost_total=extra_cost_total,
                extra_cost_mode=resolved_extra_mode,
                notes=notes,
                operator_name=operator_name,
            )
            with self.get_connection() as conn:
                r = conn.execute("SELECT id FROM proforma_invoices WHERE proforma_number=?", (new_num,)).fetchone()
                return {"proforma_id": int(r["id"]) if r else 0, "proforma_number": new_num, "created": True}

        self._require_perm_if_acting("proforma.edit", "افزودن خدمت به پیش‌فاکتور")
        pf_id = self._batch_integer(proforma_id, "شناسه پیش‌فاکتور", minimum=1)
        prepared, added_total = self._prepare_proforma_items(norm_srv, notes)
        hdr_extra_add = self._batch_integer(extra_cost_total, "هزینه جانبی کل")
        mod_by = str(operator_name or "").strip()
        mod_at = datetime_format.now_utc_iso()

        def _tx(conn):
            pf = conn.execute("SELECT * FROM proforma_invoices WHERE id=?", (pf_id,)).fetchone()
            if not pf:
                raise ValueError("پیش‌فاکتور انتخاب‌شده یافت نشد.")
            if str(pf["status"]) != "open":
                raise ValueError("فقط پیش‌فاکتورهای باز قابل افزودن خدمت هستند.")
            max_line = conn.execute(
                "SELECT COALESCE(MAX(line_no), 0) FROM proforma_items WHERE proforma_id=?",
                (pf_id,),
            ).fetchone()[0]
            next_ln = int(max_line or 0) + 1
            for offset_ln, item in enumerate(prepared):
                conn.execute(
                    """
                    INSERT INTO proforma_items (
                        proforma_id, line_no, product_id, batch_id, qty,
                        suggested_unit_price, actual_unit_price, line_total,
                        serial_number, warranty_company, warranty_start, warranty_months,
                        warranty_days, warranty_end, specifications, colors_json, notes,
                        item_kind, service_id, service_type, service_name, side_cost, extra_cost_share,
                        settlement_status, settlement_subtype, paid_amount, payment_type, check_due_date, check_status
                    ) VALUES (?, ?, NULL, NULL, ?, ?, ?, ?, '', '', '', 0, 0, '', '', '[]', ?, 'service', ?, ?, ?, 0, ?, ?, ?, ?, ?, ?, ?)
                    """,
                    (
                        pf_id, next_ln + offset_ln, item["qty"],
                        item["suggested_unit_price"], item["actual_unit_price"], item["line_total"],
                        item["notes"], item["service_id"], item["service_type"],
                        item["service_name"], int(item.get("item_extra_cost") or 0),
                        item["settlement_status"], item["settlement_subtype"], int(item["paid_amount"]),
                        item["payment_type"], item["check_due_date"], item["check_status"],
                    ),
                )
            added_item_extra = sum(int(it.get("item_extra_cost") or 0) for it in prepared)
            prev_extra = int(pf["extra_cost_total"] or 0)
            prev_item_extra_sum = int(
                conn.execute("SELECT COALESCE(SUM(extra_cost_share), 0) FROM proforma_items WHERE proforma_id=?", (pf_id,)).fetchone()[0] or 0
            ) - added_item_extra
            if hdr_extra_add > 0:
                new_extra = self._sqlite_integer(prev_extra + hdr_extra_add, "هزینه جانبی پیش‌فاکتور")
                new_tot = self._sqlite_integer(int(pf["total_amount"]) + added_total + hdr_extra_add, "جمع کل پیش‌فاکتور")
            elif prev_extra == 0:
                new_extra = self._sqlite_integer(prev_item_extra_sum + added_item_extra, "هزینه جانبی پیش‌فاکتور")
                new_tot = self._sqlite_integer(int(pf["total_amount"]) + added_total + added_item_extra, "جمع کل پیش‌فاکتور")
            elif prev_item_extra_sum > 0:
                new_extra = self._sqlite_integer(prev_extra + added_item_extra, "هزینه جانبی پیش‌فاکتور")
                new_tot = self._sqlite_integer(int(pf["total_amount"]) + added_total + added_item_extra, "جمع کل پیش‌فاکتور")
            else:
                new_extra = prev_extra
                new_tot = self._sqlite_integer(int(pf["total_amount"]) + added_total + added_item_extra, "جمع کل پیش‌فاکتور")
            existing_pf_mode = str(pf["extra_cost_mode"] if "extra_cost_mode" in pf.keys() else "").strip()
            if hdr_extra_add > 0 or not existing_pf_mode or int(pf["extra_cost_total"] or 0) == 0:
                pf_mode = normalize_extra_cost_mode(extra_cost_mode or existing_pf_mode or "proportional")
            else:
                pf_mode = normalize_extra_cost_mode(existing_pf_mode)
            new_pf_status = settlement_domain.normalize_settlement_status_label(
                "", paid_amount=int(pf["paid_amount"] or 0), total_amount=new_tot
            )
            new_pf_subtype = resolve_detailed_settlement_subtype(
                str(pf["payment_type"] or ""), new_pf_status, str(pf["settlement_subtype"] or ""), is_purchase=False
            )
            upd_cid = pf["customer_id"]
            upd_cname = str(pf["customer_name"] or "")
            upd_cphone = str(pf["customer_phone"] or "")
            upd_seller = pf["seller_employee_id"]
            if (not upd_cname or upd_cname == "مشتری حضوری") and customer_name and customer_name != "مشتری حضوری":
                upd_cname = str(customer_name).strip()
                if customer_id is not None:
                    upd_cid = customer_id
                if customer_phone:
                    upd_cphone = str(customer_phone).strip()
            if upd_seller is None and seller_employee_id is not None:
                upd_seller = seller_employee_id
            conn.execute(
                """
                UPDATE proforma_invoices
                SET customer_id=?, customer_name=?, customer_phone=?, seller_employee_id=?,
                    total_amount=?, extra_cost_total=?, extra_cost_mode=?, settlement_status=?,
                    settlement_subtype=?, last_modified_by=?, last_modified_at=?
                WHERE id=?
                """,
                (upd_cid, upd_cname, upd_cphone, upd_seller, new_tot, new_extra, pf_mode, new_pf_status, new_pf_subtype, mod_by, mod_at, pf_id),
            )
            pf_bundle = conn.execute(
                "SELECT components_json, settled_paid FROM settlement_bundles WHERE ref_type='proforma' AND invoice_number=?",
                (str(pf["proforma_number"] or ""),),
            ).fetchone()
            if pf_bundle:
                try:
                    pf_comps = json.loads(pf_bundle["components_json"] or "[]")
                except Exception:
                    pf_comps = []
                self._sync_settlement_bundle_tx(
                    conn,
                    ref_type="proforma",
                    invoice_number=str(pf["proforma_number"] or ""),
                    direction=settlement_domain.DIRECTION_RECEIVABLE,
                    total_amount=new_tot,
                    components=pf_comps,
                    settled_paid_override=int(pf_bundle["settled_paid"] or pf["paid_amount"] or 0),
                    operator_name=mod_by,
                    party_id=upd_cid,
                    primary_ref_id=pf_id,
                )
            if new_extra > 0:
                all_pi = conn.execute(
                    "SELECT id, qty, line_total FROM proforma_items WHERE proforma_id=? ORDER BY line_no ASC, id ASC",
                    (pf_id,),
                ).fetchall()
                re_shares = allocate_extra_cost(
                    new_extra,
                    [int(r["line_total"]) for r in all_pi],
                    pf_mode,
                    quantities=[max(1, int(r["qty"] or 1)) for r in all_pi],
                )
                for pi_row, sh in zip(all_pi, re_shares):
                    conn.execute("UPDATE proforma_items SET extra_cost_share=? WHERE id=?", (sh, int(pi_row["id"])))
            self.log_audit(
                conn,
                "افزودن خدمت به پیش‌فاکتور",
                f"پیش‌فاکتور: {pf['proforma_number']} | تعداد خدمات: {len(prepared)}",
            )
            return {"proforma_id": pf_id, "proforma_number": str(pf["proforma_number"]), "created": False}

        return self.run_write_transaction(_tx)

    def list_proforma_invoices(
        self,
        *,
        search_text: str = "",
        status: str = "",
        include_converted: bool = False,
        date_from: str = "",
        date_to: str = "",
        visible_employee_ids: Optional[set] = None,
        limit: Optional[int] = None,
        offset: int = 0,
    ) -> list[dict]:
        clauses = ["1=1"]
        self._require_perm_if_acting(("proforma.view", "reports.view"), "مشاهده پیش‌فاکتورها")
        acting_vis = self.get_visible_employee_ids() if getattr(self, "_acting_employee", None) is not None else None
        if acting_vis is not None:
            visible_employee_ids = acting_vis if visible_employee_ids is None else (set(visible_employee_ids) & set(acting_vis))
        params: list = []
        if status in ("open", "converted", "cancelled"):
            clauses.append("pf.status = ?")
            params.append(status)
        elif not include_converted:
            clauses.append("pf.status <> 'converted'")
        u_from, u_to = self._local_date_range_to_utc(date_from, date_to)
        if u_from:
            clauses.append("pf.proforma_datetime >= ?")
            params.append(u_from)
        if u_to:
            clauses.append("pf.proforma_datetime <= ?")
            params.append(u_to)
        if visible_employee_ids is not None:
            if not visible_employee_ids:
                return []
            marks = ",".join("?" for _ in visible_employee_ids)
            clauses.append(f"(pf.seller_employee_id IN ({marks}) OR pf.seller_employee_id IS NULL)")
            params.extend(sorted(visible_employee_ids))
        clean_q = str(search_text or "").strip()
        if clean_q:
            like = f"%{clean_q}%"
            clauses.append(
                "(pf.proforma_number LIKE ? OR pf.customer_name LIKE ? OR pf.customer_phone LIKE ? OR pf.converted_sale_invoice LIKE ? OR pf.converted_service_invoice LIKE ?)"
            )
            params.extend([like, like, like, like, like])
        where_sql = " AND ".join(clauses)
        limit_sql = f" LIMIT {int(limit)} OFFSET {max(0, int(offset))}" if (limit is not None and int(limit) > 0) else ""
        with self.get_connection() as conn:
            rows = conn.execute(
                f"""
                SELECT pf.*,
                       COALESCE(e.name, '-') AS seller_name,
                       (SELECT COUNT(*) FROM proforma_items pi WHERE pi.proforma_id = pf.id) AS item_count,
                       (SELECT COALESCE(SUM(pi.qty), 0) FROM proforma_items pi WHERE pi.proforma_id = pf.id) AS total_qty
                FROM proforma_invoices pf
                LEFT JOIN employees e ON e.id = pf.seller_employee_id
                WHERE {where_sql}
                ORDER BY COALESCE(pf.updated_at, pf.proforma_datetime) DESC, pf.id DESC
                {limit_sql}
                """,
                params,
            ).fetchall()
            out = [dict(r) for r in rows]
            active_cal = self.cfg.get("calendar_type", "jalali")
            out.sort(
                key=lambda r: (
                    datetime_format.chronological_sort_key(
                        r.get("updated_at") or r.get("proforma_datetime"), fallback_cal=active_cal
                    ) or (0, 0, 0, 0, 0, 0),
                    int(r.get("id") or 0),
                ),
                reverse=True,
            )
            return out

    def get_proforma_detail(self, proforma_id: int) -> Optional[dict]:
        pf_id = int(proforma_id)
        with self.get_connection() as conn:
            hdr = conn.execute(
                """
                SELECT pf.*, COALESCE(e.name, '-') AS seller_name
                FROM proforma_invoices pf
                LEFT JOIN employees e ON e.id = pf.seller_employee_id
                WHERE pf.id=?
                """,
                (pf_id,),
            ).fetchone()
            if not hdr:
                return None
            items = conn.execute(
                """
                SELECT pi.*,
                       p.code AS product_code,
                       p.name AS product_name,
                       p.category AS product_category,
                       p.sub_category AS product_sub_category,
                       p.brand AS product_brand,
                       p.model AS product_model,
                       b.batch_code,
                       b.purchase_invoice_code,
                       b.invoice_number AS supplier_invoice_number,
                       b.remaining_qty AS batch_remaining_qty,
                       sc.code AS service_code,
                       COALESCE(NULLIF(pi.service_name, ''), sc.name, '') AS resolved_service_name,
                       COALESCE(NULLIF(pi.service_type, ''), sc.service_type, '') AS resolved_service_type
                FROM proforma_items pi
                LEFT JOIN products p ON p.id = pi.product_id
                LEFT JOIN batches b ON b.id = pi.batch_id
                LEFT JOIN service_catalog sc ON sc.id = pi.service_id
                WHERE pi.proforma_id=?
                ORDER BY pi.line_no ASC, pi.id ASC
                """,
                (pf_id,),
            ).fetchall()
            res = dict(hdr)
            res["items"] = [dict(r) for r in items]
            res["settlement_bundle"] = self._get_settlement_bundle_tx(conn, "proforma", str(hdr["proforma_number"] or ""))
            return res

    def delete_proformas_batch(self, proforma_ids: list[int], operator_name: str = "") -> int:
        self._require_perm_if_acting("proforma.delete", "حذف گروهی پیش‌فاکتور")
        ids = list(dict.fromkeys(self._batch_integer(x, "شناسه پیش‌فاکتور", minimum=1) for x in (proforma_ids or [])))
        if not ids:
            return 0

        def _tx(conn):
            marks = ",".join("?" for _ in ids)
            nums = [
                str(r["proforma_number"])
                for r in conn.execute(f"SELECT proforma_number FROM proforma_invoices WHERE id IN ({marks})", ids).fetchall()
            ]
            if not nums:
                return 0
            n_marks = ",".join("?" for _ in nums)
            conn.execute(f"DELETE FROM payment_events WHERE ref_type='proforma' AND invoice_number IN ({n_marks})", nums)
            conn.execute(f"DELETE FROM settlement_bundles WHERE ref_type='proforma' AND invoice_number IN ({n_marks})", nums)
            conn.execute(f"DELETE FROM proforma_items WHERE proforma_id IN ({marks})", ids)
            conn.execute(f"DELETE FROM proforma_invoices WHERE id IN ({marks})", ids)
            self.log_audit(
                conn,
                "حذف گروهی پیش‌فاکتور",
                f"تعداد: {len(nums)} | شماره‌ها: {', '.join(nums)}",
            )
            return len(nums)

        return self.run_write_transaction(_tx)

    def convert_proforma_to_sale(
        self,
        proforma_id: int,
        *,
        sale_datetime: str = "",
        settlement_status: Optional[str] = None,
        settlement_subtype: Optional[str] = None,
        paid_amount: Optional[int] = None,
        payment_type: Optional[str] = None,
        check_due_date: Optional[str] = None,
        check_status: Optional[str] = None,
        installment_plan: Optional[dict] = None,
        sale_invoice_number: str = "",
        service_invoice_number: str = "",
        technician_employee_id: Optional[int] = None,
        operator_name: str = "",
        expected_row_version: Optional[int] = None,
        conflict_resolution: Optional[str] = None,
        expected_existing_version: Optional[int] = None,
    ) -> str:
        """Atomically convert an open proforma (products, services, or mixed) into INV-/SINV- invoices."""
        self._require_perm_if_acting("proforma.edit", "تبدیل پیش‌فاکتور به فاکتور")
        pf_id = self._batch_integer(proforma_id, "شناسه پیش‌فاکتور", minimum=1)
        clean_sale_inv = str(sale_invoice_number or "").strip()
        clean_srv_inv = str(service_invoice_number or "").strip()
        clean_dt = self._canon_utc(sale_datetime)
        mod_by = str(operator_name or "").strip()
        mod_at = datetime_format.now_utc_iso()

        def _tx(conn):
            pf = self._check_row_version(conn, "proforma_invoices", pf_id, expected_row_version, "پیش‌فاکتور")
            if pf is None:
                pf = conn.execute("SELECT * FROM proforma_invoices WHERE id=?", (pf_id,)).fetchone()
            if not pf:
                raise ValueError("پیش‌فاکتور انتخاب‌شده یافت نشد.")
            if str(pf["status"]) != "open":
                raise ValueError(
                    f"این پیش‌فاکتور در وضعیت «{pf['status']}» است و قبلاً تبدیل یا لغو شده است."
                )
            pf_items = conn.execute(
                "SELECT * FROM proforma_items WHERE proforma_id=? ORDER BY line_no ASC, id ASC",
                (pf_id,),
            ).fetchall()
            if not pf_items:
                raise ValueError("این پیش‌فاکتور هیچ قلم کالایی یا خدمتی ندارد.")

            eff_settlement = (
                settlement_domain.normalize_settlement_status_label(settlement_status)
                if settlement_status is not None
                else settlement_domain.normalize_settlement_status_label(str(pf["settlement_status"] or settlement_domain.PROGRESS_SETTLED))
            )
            eff_subtype = settlement_subtype if settlement_subtype is not None else (str(pf["settlement_subtype"] or ""))
            eff_ptype = (payment_type if payment_type is not None else str(pf["payment_type"] or "cash")).strip().lower()
            eff_chk_due = check_due_date if check_due_date is not None else str(pf["check_due_date"] or "")
            eff_chk_st = check_status if check_status is not None else str(pf["check_status"] or "pending")
            eff_inst = installment_plan
            if eff_inst is None and eff_ptype == "installment":
                eff_inst = {
                    "down_payment": int(pf["paid_amount"] or 0),
                    "count": max(1, int(pf["installment_count"] or 4)),
                    "interval_days": max(1, int(pf["installment_interval_days"] or 30)),
                    "start_due_date": self._canon_greg(pf["installment_start_due"], conn=conn) or self._canon_greg(clean_dt, conn=conn, default_today=True),
                    "first_installment_paid": bool(int(pf["first_installment_paid"] or 0)),
                }

            if eff_inst:
                eff_ptype = "installment"
            elif eff_subtype == "تسویه چکی":
                eff_ptype = "check"
            elif eff_ptype not in ("cash", "check", "installment", "partial"):
                eff_ptype = "cash"
            clean_chk_due = self._canon_greg(eff_chk_due, conn=conn) if eff_ptype == "check" else ""
            clean_chk_status = (
                ("cleared" if str(eff_chk_st or "").strip().lower() in ("cleared", "وصول شده", "وصول‌شده")
                 else ("bounced" if str(eff_chk_st or "").strip().lower() in ("bounced", "برگشتی", "برگشت خورده") else "pending"))
                if eff_ptype == "check" else ""
            )
            if eff_ptype == "check" and not clean_chk_due:
                raise ValueError("برای تسویه چکی، تاریخ سررسید چک باید مشخص شود.")

            first_inst_paid = False
            inst_count = 0
            inst_interval = 30
            inst_start_due = ""
            if eff_inst:
                resolved_paid = self._batch_integer(
                    eff_inst.get("down_payment", paid_amount if paid_amount is not None else pf["paid_amount"] or 0),
                    "پیش‌پرداخت",
                )
                inst_count = self._batch_integer(eff_inst.get("count", 1), "تعداد اقساط", minimum=1)
                inst_interval = self._batch_integer(eff_inst.get("interval_days", 30), "فاصله اقساط (روز)", minimum=1)
                inst_start_due = self._canon_greg(eff_inst.get("start_due_date"), conn=conn) or self._canon_greg(clean_dt, conn=conn, default_today=True)
                if not inst_start_due:
                    raise ValueError("تاریخ سررسید قسط اول مشخص نشده است.")
                first_inst_paid = bool(eff_inst.get("first_installment_paid", False))
            else:
                resolved_paid = paid_amount if paid_amount is not None else (
                    int(pf["paid_amount"])
                    if (
                        settlement_domain.normalize_settlement_status_label(pf["settlement_status"]) != settlement_domain.PROGRESS_SETTLED
                        or int(pf["paid_amount"] or 0) > 0
                    )
                    else None
                )

            hdr_extra = int(pf["extra_cost_total"] or 0)
            hdr_extra_mode = normalize_extra_cost_mode(
                pf["extra_cost_mode"] if "extra_cost_mode" in pf.keys() else "proportional"
            )
            pf_bundle_comps = None
            pf_bundle_row = conn.execute(
                "SELECT components_json FROM settlement_bundles WHERE ref_type='proforma' AND invoice_number=?",
                (str(pf["proforma_number"] or ""),),
            ).fetchone()
            if pf_bundle_row and not eff_inst and payment_type is None:
                try:
                    loaded_pf_comps = json.loads(pf_bundle_row["components_json"] or "[]")
                    if loaded_pf_comps:
                        pf_bundle_comps = loaded_pf_comps
                except Exception:
                    pf_bundle_comps = None
            use_per_item_settlement = (
                settlement_status is None
                and paid_amount is None
                and payment_type is None
                and installment_plan is None
                and not eff_inst
                and not pf_bundle_comps
                and len(pf_items) > 1
                and len({
                    (
                        str(pi["settlement_status"] or ""),
                        str(pi["payment_type"] or ""),
                        int(pi["paid_amount"] if pi["paid_amount"] is not None else pi["line_total"] or 0),
                    )
                    for pi in pf_items
                }) > 1
            )
            product_lines = []
            service_lines = []
            product_subtotal = 0
            service_subtotal = 0
            for pi in pf_items:
                kind = str(pi["item_kind"] or "product").strip().lower()
                line_tot = int(pi["line_total"])
                pi_keys = pi.keys()
                per_item_meta = (
                    {
                        "_per_item_settlement": True,
                        "settlement_status": str(pi["settlement_status"] or eff_settlement),
                        "settlement_subtype": str(pi["settlement_subtype"] or eff_subtype),
                        "paid_amount": int(pi["paid_amount"] if pi["paid_amount"] is not None else line_tot),
                        "payment_type": str(pi["payment_type"] or eff_ptype),
                        "check_due_date": str(pi["check_due_date"] or clean_chk_due),
                        "check_status": str(pi["check_status"] or clean_chk_status),
                    }
                    if (use_per_item_settlement and "settlement_status" in pi_keys)
                    else {}
                )
                if kind == "service":
                    service_subtotal = self._sqlite_integer(service_subtotal + line_tot, "جمع خدمات پیش‌فاکتور")
                    service_lines.append({
                        "service_id": pi["service_id"],
                        "service_type": str(pi["service_type"] or "خدمات عمومی"),
                        "service_name": str(pi["service_name"] or "خدمت فنی"),
                        "qty": max(1, int(pi["qty"] or 1)),
                        "unit_service_fee": int(pi["actual_unit_price"] or 0),
                        "historical_tariff": int(pi["suggested_unit_price"] or pi["actual_unit_price"] or 0),
                        "service_fee": line_tot,
                        "extra_cost_share": int(pi["extra_cost_share"] if "extra_cost_share" in pi_keys and pi["extra_cost_share"] else (pi["side_cost"] or 0)),
                        "side_cost": 0,
                        "description": str(pi["notes"] or pf["notes"] or "").strip(),
                        **per_item_meta,
                    })
                else:
                    product_subtotal = self._sqlite_integer(product_subtotal + line_tot, "جمع کالاهای پیش‌فاکتور")
                    try:
                        cols_list = json.loads(pi["colors_json"] or "[]")
                    except (TypeError, ValueError, json.JSONDecodeError):
                        cols_list = []
                    product_lines.append({
                        "product_id": int(pi["product_id"]),
                        "batch_id": int(pi["batch_id"]),
                        "qty": int(pi["qty"]),
                        "suggested_unit_price": int(pi["suggested_unit_price"]),
                        "actual_unit_price": int(pi["actual_unit_price"]),
                        "line_total": line_tot,
                        "serial_number": str(pi["serial_number"] or "").strip(),
                        "specifications": str(pi["specifications"] or ""),
                        "colors": cols_list,
                        "warranty_company": str(pi["warranty_company"] or "").strip(),
                        "warranty_start": str(pi["warranty_start"] or "").strip(),
                        "warranty_months": int(pi["warranty_months"] or 0),
                        "warranty_days": int(pi["warranty_days"] or 0),
                        "warranty_end": str(pi["warranty_end"] or "").strip(),
                        "item_extra_cost": int(pi["extra_cost_share"] if "extra_cost_share" in pi_keys and pi["extra_cost_share"] else 0),
                        "extra_cost_share": int(pi["extra_cost_share"] if "extra_cost_share" in pi_keys and pi["extra_cost_share"] else 0),
                        "expected_batch_row_version": None,
                        "notes": str(pi["notes"] or pf["notes"] or "").strip(),
                        **per_item_meta,
                    })

            converted_sale_inv = ""
            converted_srv_inv = ""
            item_prod_extras = sum(int(pl.get("item_extra_cost") or 0) for pl in product_lines) if hdr_extra == 0 else 0
            item_srv_extras = sum(int(sl.get("extra_cost_share") or 0) for sl in service_lines) if hdr_extra == 0 else 0
            grand_total = product_subtotal + service_subtotal + hdr_extra + item_prod_extras + item_srv_extras
            eff_paid_total = grand_total if resolved_paid is None else self._batch_integer(resolved_paid, "مبلغ دریافتی")

            if product_lines and not service_lines:
                total_sale_bill = product_subtotal + hdr_extra + item_prod_extras
                converted_sale_inv = self._insert_sale_invoice_tx(
                    conn,
                    invoice_number=clean_sale_inv,
                    prepared_lines=product_lines,
                    total_invoice_amount=total_sale_bill,
                    seller_employee_id=pf["seller_employee_id"],
                    customer_name=str(pf["customer_name"] or "").strip(),
                    customer_phone=str(pf["customer_phone"] or "").strip(),
                    customer_id=pf["customer_id"],
                    sale_datetime=clean_dt,
                    settlement_status=eff_settlement,
                    clean_subtype=eff_subtype,
                    paid_amount=min(total_sale_bill, eff_paid_total),
                    resolved_payment_type=eff_ptype,
                    clean_chk_due=clean_chk_due,
                    clean_chk_status=clean_chk_status,
                    installment_plan=eff_inst,
                    inst_count=inst_count,
                    inst_interval=inst_interval,
                    inst_start_due=inst_start_due,
                    first_inst_paid=first_inst_paid,
                    settlement_components=pf_bundle_comps if (pf_bundle_comps and not use_per_item_settlement) else None,
                    extra_cost_total=hdr_extra,
                    extra_cost_mode=hdr_extra_mode,
                    notes=str(pf["notes"] or "").strip(),
                    operator_name=operator_name,
                    conflict_resolution=conflict_resolution,
                    expected_existing_version=expected_existing_version,
                    enforce_unique_invoice=True,
                )
            elif service_lines and not product_lines:
                total_srv_bill = service_subtotal + hdr_extra + item_srv_extras
                converted_srv_inv = self._insert_service_invoice_tx(
                    conn,
                    invoice_number=clean_srv_inv,
                    items=service_lines,
                    seller_employee_id=pf["seller_employee_id"],
                    technician_employee_id=technician_employee_id or pf["seller_employee_id"],
                    customer_id=pf["customer_id"],
                    customer_name=str(pf["customer_name"] or "").strip(),
                    customer_phone=str(pf["customer_phone"] or "").strip(),
                    service_datetime=clean_dt,
                    settlement_status=eff_settlement,
                    clean_subtype=eff_subtype,
                    paid_amount=min(total_srv_bill, eff_paid_total),
                    resolved_payment_type=eff_ptype,
                    clean_chk_due=clean_chk_due,
                    clean_chk_status=clean_chk_status,
                    installment_plan=eff_inst,
                    inst_count=inst_count,
                    inst_interval=inst_interval,
                    inst_start_due=inst_start_due,
                    first_inst_paid=first_inst_paid,
                    settlement_components=pf_bundle_comps if (pf_bundle_comps and not use_per_item_settlement) else None,
                    extra_cost_total=hdr_extra,
                    extra_cost_mode=hdr_extra_mode,
                    operator_name=operator_name,
                    conflict_resolution=conflict_resolution,
                    expected_existing_version=expected_existing_version,
                    enforce_unique_invoice=True,
                )
            else:
                # Mixed product + service conversion in one atomic transaction; extra_cost_total assigned once to INV-
                sale_bill = product_subtotal + hdr_extra + item_prod_extras
                eff_srv_lines = (
                    [{**sl, "extra_cost_share": 0} for sl in service_lines]
                    if hdr_extra > 0
                    else service_lines
                )
                srv_item_extra = sum(int(sl.get("extra_cost_share") or 0) for sl in eff_srv_lines)
                srv_bill = service_subtotal + srv_item_extra
                sale_paid = min(sale_bill, eff_paid_total)
                srv_paid = min(srv_bill, max(0, eff_paid_total - sale_paid))
                sale_st = (
                    settlement_domain.PROGRESS_SETTLED
                    if sale_paid >= sale_bill
                    else (settlement_domain.PROGRESS_UNSETTLED if sale_paid == 0 else settlement_domain.PROGRESS_PARTIAL)
                )
                srv_st = (
                    settlement_domain.PROGRESS_SETTLED
                    if srv_paid >= srv_bill
                    else (settlement_domain.PROGRESS_UNSETTLED if srv_paid == 0 else settlement_domain.PROGRESS_PARTIAL)
                )
                converted_sale_inv = self._insert_sale_invoice_tx(
                    conn,
                    invoice_number=clean_sale_inv,
                    prepared_lines=product_lines,
                    total_invoice_amount=sale_bill,
                    seller_employee_id=pf["seller_employee_id"],
                    customer_name=str(pf["customer_name"] or "").strip(),
                    customer_phone=str(pf["customer_phone"] or "").strip(),
                    customer_id=pf["customer_id"],
                    sale_datetime=clean_dt,
                    settlement_status=eff_settlement if not eff_inst else sale_st,
                    clean_subtype=eff_subtype if sale_paid >= sale_bill else "",
                    paid_amount=sale_paid,
                    resolved_payment_type=eff_ptype if eff_inst or sale_paid >= sale_bill else ("partial" if sale_paid > 0 else eff_ptype),
                    clean_chk_due=clean_chk_due if eff_ptype == "check" else "",
                    clean_chk_status=clean_chk_status if eff_ptype == "check" else "",
                    installment_plan=eff_inst if eff_inst and (sale_bill - sale_paid > 0) else None,
                    inst_count=inst_count,
                    inst_interval=inst_interval,
                    inst_start_due=inst_start_due,
                    first_inst_paid=first_inst_paid,
                    extra_cost_total=hdr_extra,
                    extra_cost_mode=hdr_extra_mode,
                    notes=str(pf["notes"] or "").strip(),
                    operator_name=operator_name,
                    conflict_resolution=conflict_resolution,
                    expected_existing_version=expected_existing_version,
                    enforce_unique_invoice=True,
                )
                converted_srv_inv = self._insert_service_invoice_tx(
                    conn,
                    invoice_number=clean_srv_inv,
                    items=eff_srv_lines,
                    seller_employee_id=pf["seller_employee_id"],
                    technician_employee_id=technician_employee_id or pf["seller_employee_id"],
                    customer_id=pf["customer_id"],
                    customer_name=str(pf["customer_name"] or "").strip(),
                    customer_phone=str(pf["customer_phone"] or "").strip(),
                    service_datetime=clean_dt,
                    settlement_status=srv_st,
                    clean_subtype="",
                    paid_amount=srv_paid,
                    resolved_payment_type="cash" if srv_paid >= srv_bill else "partial",
                    clean_chk_due="",
                    clean_chk_status="",
                    installment_plan=None,
                    extra_cost_total=0,
                    operator_name=operator_name,
                    enforce_unique_invoice=True,
                )

            upd = conn.execute(
                """
                UPDATE proforma_invoices
                SET status='converted', converted_sale_invoice=?, converted_service_invoice=?,
                    last_modified_by=?, last_modified_at=?
                WHERE id=? AND status='open' AND row_version=?
                """,
                (converted_sale_inv, converted_srv_inv, mod_by, mod_at, pf_id, int(pf["row_version"] or 1)),
            )
            if upd.rowcount != 1:
                raise ConcurrencyConflictError(
                    "proforma",
                    pf_id,
                    int(pf["row_version"] or 1),
                    int(pf["row_version"] or 1) + 1,
                    dict(pf),
                    "پیش‌فاکتور هم‌زمان توسط کاربر دیگری تبدیل یا تغییر یافته است.",
                )
            self.log_audit(
                conn,
                "تبدیل پیش‌فاکتور",
                f"پیش‌فاکتور: {pf['proforma_number']} -> فروش: {converted_sale_inv or '-'} | خدمات: {converted_srv_inv or '-'}",
            )
            return converted_sale_inv or converted_srv_inv

        return self.run_write_transaction(_tx)

    # =========================================================================
    # حذف گروهی اتمیک رکوردها (Atomic Batch Deletion)
    # =========================================================================
    def delete_products_batch(self, prod_ids: list[int]) -> int:
        self._require_perm_if_acting("products.delete", "حذف گروهی کالاها")
        ids = list(dict.fromkeys(self._batch_integer(x, "شناسه کالا", minimum=1) for x in (prod_ids or [])))
        if not ids:
            return 0

        def _tx(conn):
            marks = ",".join("?" for _ in ids)
            batch_rows = conn.execute(f"SELECT id FROM batches WHERE product_id IN ({marks})", ids).fetchall()
            affected_pfs = [
                int(r["proforma_id"])
                for r in conn.execute(
                    f"SELECT DISTINCT proforma_id FROM proforma_items WHERE product_id IN ({marks})",
                    ids,
                ).fetchall()
            ]
            self._hard_delete_batches(conn, [int(r["id"]) for r in batch_rows])
            for pid in ids:
                self._delete_linked_sales(conn, product_id=pid)
            conn.execute(f"DELETE FROM proforma_items WHERE product_id IN ({marks})", ids)
            for pf_id in affected_pfs:
                rem_sum = int(conn.execute("SELECT COALESCE(SUM(line_total), 0) FROM proforma_items WHERE proforma_id=?", (pf_id,)).fetchone()[0] or 0)
                pf_row = conn.execute("SELECT extra_cost_total FROM proforma_invoices WHERE id=?", (pf_id,)).fetchone()
                extra_pf = int(pf_row["extra_cost_total"] or 0) if pf_row else 0
                conn.execute("UPDATE proforma_invoices SET total_amount=? WHERE id=?", (rem_sum + extra_pf, pf_id))
            cur = conn.execute(f"DELETE FROM products WHERE id IN ({marks})", ids)
            self.log_audit(conn, "حذف گروهی کالاها", f"تعداد: {cur.rowcount} | شناسه‌ها: {ids}")
            return int(cur.rowcount or 0)

        return self.run_write_transaction(_tx)

    def delete_batches_batch(self, batch_ids: list[int]) -> int:
        self._require_perm_if_acting("batches.delete", "حذف گروهی محموله‌ها")
        ids = list(dict.fromkeys(self._batch_integer(x, "شناسه محموله", minimum=1) for x in (batch_ids or [])))
        if not ids:
            return 0

        def _tx(conn):
            marks = ",".join("?" for _ in ids)
            rows = conn.execute(f"SELECT id, batch_code FROM batches WHERE id IN ({marks})", ids).fetchall()
            if not rows:
                return 0
            found_ids = [int(r["id"]) for r in rows]
            codes = [str(r["batch_code"]) for r in rows]
            self._hard_delete_batches(conn, found_ids)
            self.log_audit(conn, "حذف گروهی محموله‌ها", f"تعداد: {len(codes)} | کدها: {', '.join(codes)}")
            return len(found_ids)

        return self.run_write_transaction(_tx)

    def delete_sales_batch(self, sale_ids: list[int]) -> int:
        self._require_perm_if_acting("sales.delete", "حذف گروهی فروش")
        ids = list(dict.fromkeys(self._batch_integer(x, "شناسه فروش", minimum=1) for x in (sale_ids or [])))
        if not ids:
            return 0

        def _tx(conn):
            marks = ",".join("?" for _ in ids)
            rows = conn.execute(
                f"SELECT id, invoice_number, batch_id, qty FROM sales WHERE id IN ({marks}) ORDER BY id DESC",
                ids,
            ).fetchall()
            if not rows:
                return 0
            touched_invoices = set()
            for r in rows:
                stock_upd = conn.execute(
                    "UPDATE batches SET sold_qty=sold_qty-?, remaining_qty=remaining_qty+? WHERE id=? AND sold_qty>=?",
                    (int(r["qty"]), int(r["qty"]), int(r["batch_id"]), int(r["qty"])),
                )
                if stock_upd.rowcount != 1:
                    raise ValueError(f"موجودی مصرف‌شدهٔ محموله برای فاکتور {r['invoice_number']} سازگار نیست.")
                touched_invoices.add(str(r["invoice_number"] or "").strip())
            self._reanchor_before_delete_tx(conn, "sale", ids, list(touched_invoices))
            conn.execute(
                f"DELETE FROM installment_payments WHERE plan_id IN (SELECT id FROM installment_plans WHERE sale_id IN ({marks}))",
                ids,
            )
            conn.execute(f"DELETE FROM installment_plans WHERE sale_id IN ({marks})", ids)
            conn.execute(f"DELETE FROM payments WHERE ref_type='sale' AND ref_id IN ({marks})", ids)
            conn.execute(f"DELETE FROM checks WHERE ref_type='sale' AND ref_id IN ({marks})", ids)
            conn.execute(f"DELETE FROM sales WHERE id IN ({marks})", ids)
            for inv_no in touched_invoices:
                self._sync_invoice_header_after_delete_tx(conn, "sale", inv_no)
            self.log_audit(conn, "حذف گروهی فروش", f"تعداد: {len(rows)} | فاکتورها: {', '.join(sorted(touched_invoices))}")
            return len(rows)

        return self.run_write_transaction(_tx)

    def delete_service_records_batch(self, record_ids: list[int]) -> int:
        self._require_perm_if_acting("services.delete", "حذف گروهی خدمات")
        ids = list(dict.fromkeys(self._batch_integer(x, "شناسه خدمت", minimum=1) for x in (record_ids or [])))
        if not ids:
            return 0

        def _tx(conn):
            marks = ",".join("?" for _ in ids)
            rows = conn.execute(
                f"SELECT id, invoice_number FROM service_records WHERE id IN ({marks})",
                ids,
            ).fetchall()
            if not rows:
                return 0
            invs = {str(r["invoice_number"] or "").strip() for r in rows if str(r["invoice_number"] or "").strip()}
            self._reanchor_before_delete_tx(conn, "service", ids, list(invs))
            conn.execute(
                f"DELETE FROM installment_payments WHERE plan_id IN (SELECT id FROM installment_plans WHERE service_record_id IN ({marks}))",
                ids,
            )
            conn.execute(f"DELETE FROM installment_plans WHERE service_record_id IN ({marks})", ids)
            conn.execute(f"DELETE FROM payments WHERE ref_type='service' AND ref_id IN ({marks})", ids)
            conn.execute(f"DELETE FROM checks WHERE ref_type='service' AND ref_id IN ({marks})", ids)
            conn.execute(f"DELETE FROM service_records WHERE id IN ({marks})", ids)
            for inv_no in invs:
                self._sync_invoice_header_after_delete_tx(conn, "service", inv_no)
            self.log_audit(conn, "حذف گروهی خدمات", f"تعداد: {len(rows)} | فاکتورها: {', '.join(sorted(invs))}")
            return len(rows)

        return self.run_write_transaction(_tx)

    def revert_upgrades_batch(self, upgrade_ids: list[int]) -> int:
        self._require_perm_if_acting("upgrades.delete", "حذف گروهی ارتقای کالا")
        ids = list(dict.fromkeys(self._batch_integer(x, "شناسه ارتقا", minimum=1) for x in (upgrade_ids or [])))
        if not ids:
            return 0

        def _tx(conn):
            marks = ",".join("?" for _ in ids)
            selected = conn.execute(
                f"""
                SELECT id, target_batch_id, part_batch_id, technician_id, target_qty,
                       part_qty_used, stock_deducted_qty, part_unit_cost, labor_cost_unit,
                       added_cost_unit, upgrade_date, serial_number, manual_part_description,
                       old_specs, new_specs, notes, created_at, updated_at
                FROM upgrades
                WHERE id IN ({marks})
                ORDER BY updated_at DESC, id DESC
                """,
                ids,
            ).fetchall()
            if not selected:
                return 0
            selected_set = {int(r["id"]) for r in selected}
            target_batches = {int(r["target_batch_id"]) for r in selected}
            for tb_id in target_batches:
                chain = conn.execute(
                    "SELECT id FROM upgrades WHERE target_batch_id=? ORDER BY updated_at DESC, id DESC",
                    (tb_id,),
                ).fetchall()
                chain_ids = [int(r["id"]) for r in chain]
                seen_unselected = False
                for cid in chain_ids:
                    if cid in selected_set:
                        if seen_unselected:
                            raise ValueError(
                                "برای جلوگیری از برهم خوردن زنجیره بهای تمام‌شده، ارتقاهای هر محموله باید از جدیدترین به قدیم‌تر به‌صورت پیوسته انتخاب و حذف شوند."
                            )
                    else:
                        seen_unselected = True
            for upg in selected:
                self._reverse_upgrade_effects(conn, upg)
                conn.execute("DELETE FROM upgrades WHERE id=?", (int(upg["id"]),))
            self.log_audit(conn, "حذف گروهی ارتقای کالا", f"تعداد: {len(selected)} | شناسه‌ها: {list(selected_set)}")
            return len(selected)

        return self.run_write_transaction(_tx)

    def delete_suppliers_batch(self, sup_ids: list[int], delete_related_data: bool = False) -> int:
        self._require_perm_if_acting("suppliers.delete", "حذف گروهی تأمین‌کنندگان")
        ids = list(dict.fromkeys(self._batch_integer(x, "شناسه تأمین‌کننده", minimum=1) for x in (sup_ids or [])))
        if not ids:
            return 0

        def _tx(conn):
            marks = ",".join("?" for _ in ids)
            sups = conn.execute(f"SELECT id, name FROM suppliers WHERE id IN ({marks})", ids).fetchall()
            if not sups:
                return 0
            if not delete_related_data:
                act = conn.execute(
                    f"SELECT id FROM supplier_installment_plans WHERE supplier_id IN ({marks}) AND status='active' LIMIT 1",
                    ids,
                ).fetchone()
                if act:
                    raise ValueError(
                        "حداقل یکی از تأمین‌کنندگان انتخاب‌شده دارای طرح خرید اقساطی فعال است. ابتدا اقساط تسویه یا با حذف سوابق اقدام کنید."
                    )
                for sup in sups:
                    conn.execute(
                        "UPDATE batches SET supplier_name_snapshot=?, supplier_id=NULL WHERE supplier_id=?",
                        (sup["name"], int(sup["id"])),
                    )
                conn.execute(f"UPDATE supplier_installment_plans SET supplier_id=NULL WHERE supplier_id IN ({marks})", ids)
            else:
                batch_rows = conn.execute(f"SELECT id FROM batches WHERE supplier_id IN ({marks})", ids).fetchall()
                self._hard_delete_batches(conn, [int(r["id"]) for r in batch_rows])
            conn.execute(f"UPDATE checks SET supplier_id=NULL WHERE supplier_id IN ({marks})", ids)
            conn.execute(f"DELETE FROM suppliers WHERE id IN ({marks})", ids)
            self.log_audit(conn, "حذف گروهی تأمین‌کنندگان", f"تعداد: {len(sups)}")
            return len(sups)

        return self.run_write_transaction(_tx)

    def delete_customers_batch(self, customer_ids: list[int], delete_related_data: bool = False) -> int:
        self._require_perm_if_acting("customers.delete", "حذف گروهی مشتریان")
        ids = list(dict.fromkeys(self._batch_integer(x, "شناسه مشتری", minimum=1) for x in (customer_ids or [])))
        if not ids:
            return 0

        def _tx(conn):
            deleted = self._delete_customers_tx(conn, ids, delete_related_data=bool(delete_related_data))
            self.log_audit(conn, "حذف گروهی مشتریان", f"تعداد: {deleted} | حذف سوابق: {bool(delete_related_data)}")
            return deleted

        return self.run_write_transaction(_tx)

    def delete_employees_batch(self, emp_ids: list[int], delete_related_data: bool = False) -> int:
        self._require_perm_if_acting("employees.delete", "حذف گروهی کاربران")
        ids = list(dict.fromkeys(self._batch_integer(x, "شناسه کاربر", minimum=1) for x in (emp_ids or [])))
        if not ids:
            return 0

        def _tx(conn):
            self._ensure_last_admin_safety(conn, excluding_emp_ids=tuple(ids))
            marks = ",".join("?" for _ in ids)
            emps = conn.execute(f"SELECT id FROM employees WHERE id IN ({marks})", ids).fetchall()
            if not emps:
                return 0
            if delete_related_data:
                batch_rows = conn.execute(f"SELECT id FROM batches WHERE buyer_employee_id IN ({marks})", ids).fetchall()
                self._hard_delete_batches(conn, [int(r["id"]) for r in batch_rows])
                for eid in ids:
                    self._delete_linked_sales(conn, seller_id=eid)
                srv_rows = conn.execute(
                    f"SELECT id, invoice_number FROM service_records WHERE seller_employee_id IN ({marks}) OR technician_employee_id IN ({marks})",
                    (*ids, *ids),
                ).fetchall()
                srv_ids = [int(r["id"]) for r in srv_rows]
                srv_invs = {str(r["invoice_number"] or "").strip() for r in srv_rows if str(r["invoice_number"] or "").strip()}
                if srv_ids:
                    v_marks = ",".join("?" for _ in srv_ids)
                    self._reanchor_before_delete_tx(conn, "service", srv_ids, list(srv_invs))
                    conn.execute(f"DELETE FROM installment_payments WHERE plan_id IN (SELECT id FROM installment_plans WHERE service_record_id IN ({v_marks}))", srv_ids)
                    conn.execute(f"DELETE FROM installment_plans WHERE service_record_id IN ({v_marks})", srv_ids)
                    conn.execute(f"DELETE FROM payments WHERE ref_type='service' AND ref_id IN ({v_marks})", srv_ids)
                    conn.execute(f"DELETE FROM checks WHERE ref_type='service' AND ref_id IN ({v_marks})", srv_ids)
                    conn.execute(f"DELETE FROM service_records WHERE id IN ({v_marks})", srv_ids)
                    for inv_no in srv_invs:
                        self._sync_invoice_header_after_delete_tx(conn, "service", inv_no)
                upg_rows = conn.execute(
                    f"SELECT * FROM upgrades WHERE technician_id IN ({marks}) ORDER BY updated_at DESC, id DESC",
                    ids,
                ).fetchall()
                if upg_rows:
                    upg_set = {int(ur["id"]) for ur in upg_rows}
                    for tb_id in {int(ur["target_batch_id"]) for ur in upg_rows}:
                        chain = conn.execute(
                            "SELECT id FROM upgrades WHERE target_batch_id=? ORDER BY updated_at DESC, id DESC",
                            (tb_id,),
                        ).fetchall()
                        seen_surviving = False
                        for crow in chain:
                            cid = int(crow["id"])
                            if cid in upg_set:
                                if seen_surviving:
                                    raise ValueError(
                                        "به دلیل وجود ارتقای جدیدتر روی همان محموله هدف، امکان حذف مستقیم ارتقاهای قدیمی‌تر این کاربر وجود ندارد."
                                    )
                            else:
                                seen_surviving = True
                    for ur in upg_rows:
                        self._reverse_upgrade_effects(conn, ur)
                    conn.execute(f"DELETE FROM upgrades WHERE technician_id IN ({marks})", ids)
            else:
                conn.execute(f"UPDATE batches SET buyer_employee_id=NULL WHERE buyer_employee_id IN ({marks})", ids)
                conn.execute(f"UPDATE sales SET seller_employee_id=NULL WHERE seller_employee_id IN ({marks})", ids)
                conn.execute(
                    f"""UPDATE service_records
                        SET seller_employee_id = CASE WHEN seller_employee_id IN ({marks}) THEN NULL ELSE seller_employee_id END,
                            technician_employee_id = CASE WHEN technician_employee_id IN ({marks}) THEN NULL ELSE technician_employee_id END
                        WHERE seller_employee_id IN ({marks}) OR technician_employee_id IN ({marks})""",
                    (*ids, *ids, *ids, *ids),
                )
                conn.execute(f"UPDATE upgrades SET technician_id=NULL WHERE technician_id IN ({marks})", ids)
            conn.execute(f"UPDATE proforma_invoices SET seller_employee_id=NULL WHERE seller_employee_id IN ({marks})", ids)
            conn.execute(f"DELETE FROM access_level_scope_users WHERE employee_id IN ({marks})", ids)
            conn.execute(f"DELETE FROM employees WHERE id IN ({marks})", ids)
            self.log_audit(conn, "حذف گروهی کاربران", f"تعداد: {len(emps)}")
            return len(emps)

        return self.run_write_transaction(_tx)
