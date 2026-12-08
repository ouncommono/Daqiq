# main.py
import os
import sys

if __name__ == "__main__" and "--print-paths" in sys.argv[1:]:
    from utils.paths import format_resolved_paths_report
    try:
        print(format_resolved_paths_report(), flush=True)
    except OSError:
        pass
    sys.exit(0)

import json
import subprocess
import time
import sqlite3
import copy
import re
from datetime import date, timedelta
from typing import Optional
import jdatetime

from PySide6.QtWidgets import (
    QApplication,
    QMainWindow,
    QWidget,
    QVBoxLayout,
    QHBoxLayout,
    QBoxLayout,
    QGridLayout,
    QFormLayout,
    QTabWidget,
    QLabel,
    QPushButton,
    QTableWidget,
    QTableWidgetItem,
    QHeaderView,
    QMessageBox,
    QDialogButtonBox,
    QSizePolicy,
    QFileDialog,
    QGroupBox,
    QComboBox,
    QCheckBox,
    QSpinBox,
    QDialog,
    QLineEdit,
    QRadioButton,
    QListWidget,
    QListWidgetItem,
    QToolButton,
    QAbstractItemView,
    QScrollArea,
    QFrame,
)
from PySide6.QtCore import Qt, QTimer, QObject, QEvent, QLocale, QCoreApplication, QItemSelectionModel, Signal
from PySide6.QtGui import QFont, QColor, QFontMetrics, QIcon

from database import (
    DatabaseManager, load_app_config, save_app_config, hash_password,
    receivable_balance, normalize_settlement_status_label, resolve_detailed_settlement_subtype, service_financial_breakdown,
    app_config_has_database_selection, get_default_database_path,
    generate_timestamped_database_filename, resolve_new_database_filename,
    create_and_initialize_database, SecureCredentialStore,
    SCHEMA_VERSION, round_integer_division, round_percentage_amount,
    allocate_extra_cost, normalize_extra_cost_mode,
    ReadOnlyGraceError, ConcurrencyConflictError, InsufficientStockError,
    DuplicateInvoiceConflictError,
)
from utils_and_widgets import (
    normalize_catalog_label,
    SmartLineEdit,
    WarrantyLineEdit,
    PriceInput,
    SearchableComboBox,
    QuantitySelector,
    JalaliDateEdit,
    DynamicSpecsWidget,
    DynamicAttributeValuesWidget,
    add_jalali_months,
    add_jalali_days,
    normalize_digits,
    SmoothScrollArea,
    SmoothScrollTableWidget,
    SmoothScrollListWidget,
    CollapsibleSection,
    HoverSidebarTabsWidget,
    apply_interactive_cursors,
    bidi_isolate_text,
    strip_bidi_controls,
    mixed_bidi_tooltip,
    resource_path,
    resolve_active_dark_theme,
    build_theme_palette,
    apply_dialog_theme,
    _qt_is_valid,
    qt_is_valid,
    SettlementConfigDialog,
)
from exporter import (
    export_safe_inventory_excel,
    export_table_to_excel,
    get_next_excel_filename,
    INVENTORY_EXPORT_AVAILABLE_COLUMNS,
)
from utils.printing import (
    PrintPreviewDialog,
    build_proforma_invoice_spec,
    build_purchase_voucher_html,
    build_purchase_voucher_spec,
    build_sales_invoice_html,
    build_sales_invoice_spec,
    build_section_table_spec,
    build_service_or_upgrade_html,
    build_service_or_upgrade_spec,
    build_structured_table_report_html,
    default_print_filename,
    render_spec_to_html,
)
from charts import NativeChartWidget
import datetime_format
from datetime_format import (
    CALENDAR_JALALI,
    CALENDAR_HIJRI,
    CALENDAR_GREGORIAN,
    TIME_FORMAT_24H,
    TIME_FORMAT_12H,
    CALENDAR_NAMES_FA,
    TIME_FORMAT_NAMES_FA,
    migrate_database_datetime,
)

from utils.paths import (
    format_resolved_paths_report,
    get_executable_dir,
)
from utils.i18n import (
    set_active_language,
    get_active_language,
    apply_language_to_widget_tree,
    tr,
)
from utils.settlement_engine import (
    evaluate_amount_variance,
    evaluate_settlement_status,
    get_status_color_hex,
)


def _load_app_version() -> str:
    for candidate in (
        resource_path("VERSION"),
        os.path.join(str(get_executable_dir()), "VERSION"),
        os.path.join(os.path.dirname(os.path.abspath(__file__)), "VERSION"),
    ):
        if candidate and os.path.isfile(candidate):
            try:
                with open(candidate, "r", encoding="utf-8") as f:
                    ver = f.read().strip()
                    if ver:
                        return ver
            except Exception:
                pass
    return "5.1.5"

APP_VERSION = _load_app_version()

# In Nuitka standalone/onefile binaries, ensure sys.frozen is set for external resource resolution
if "__compiled__" in globals() or hasattr(sys, "__compiled__"):
    sys.frozen = True

from licensing import (
    LicenseService,
    LicenseDialog,
    ThemedNoticeDialog,
    ValidationResult,
    ValidationStatus,
)
from licensing.license_policy import (
    TAB_MODULE_TO_FEATURE,
    FEATURE_LABELS_FA,
    get_feature_label_fa,
    get_grace_mode_label_fa,
)

# Semantic theme tokens for WCAG AA+ accessible dashboard top report cards
DASHBOARD_CARD_TOKENS = {
    "light": {
        "surface": "#FFFFFF",
        "border": "#E2E8F0",
        "title": "#334155",  # Contrast 8.54:1 on #FFFFFF (WCAG AAA)
        "roles": {
            "primary": {"accent": "#2563EB", "val": "#1D4ED8"},   # val: 5.61:1 on #FFFFFF
            "success": {"accent": "#059669", "val": "#047857"},   # val: 5.48:1 on #FFFFFF
            "info":    {"accent": "#7C3AED", "val": "#6D28D9"},   # val: 7.23:1 on #FFFFFF
            "warning": {"accent": "#D97706", "val": "#B45309"},   # val: 5.02:1 on #FFFFFF
            "neutral": {"accent": "#0D9488", "val": "#0F766E"},   # val: 5.16:1 on #FFFFFF
            "danger":  {"accent": "#DC2626", "val": "#B91C1C"},   # val: 6.09:1 on #FFFFFF
            "rose":    {"accent": "#E11D48", "val": "#BE123C"},   # val: 5.92:1 on #FFFFFF
            "accent":  {"accent": "#4F46E5", "val": "#4338CA"},   # val: 7.37:1 on #FFFFFF
        },
    },
    "dark": {
        "surface": "#1E293B",
        "border": "#334155",
        "title": "#CBD5E1",  # Contrast 9.59:1 on #1E293B (WCAG AAA)
        "roles": {
            "primary": {"accent": "#3B82F6", "val": "#60A5FA"},   # val: 6.44:1 on #1E293B
            "success": {"accent": "#10B981", "val": "#34D399"},   # val: 8.38:1 on #1E293B
            "info":    {"accent": "#A855F7", "val": "#C084FC"},   # val: 6.64:1 on #1E293B
            "warning": {"accent": "#F59E0B", "val": "#FBBF24"},   # val: 8.79:1 on #1E293B
            "neutral": {"accent": "#14B8A6", "val": "#2DD4BF"},   # val: 8.16:1 on #1E293B
            "danger":  {"accent": "#EF4444", "val": "#F87171"},   # val: 5.37:1 on #1E293B
            "rose":    {"accent": "#F43F5E", "val": "#FB7185"},   # val: 5.56:1 on #1E293B
            "accent":  {"accent": "#6366F1", "val": "#818CF8"},   # val: 5.86:1 on #1E293B
        },
    },
}

LEGACY_COLOR_TO_ROLE = {
    "#1d4ed8": "primary",
    "#047857": "success",
    "#7c3aed": "info",
    "#b45309": "warning",
    "#0f766e": "neutral",
    "#dc2626": "danger",
    "#be123c": "rose",
    "#4338ca": "accent",
}


def format_iso_to_jalali(dt_str, cal_type: str = "jalali", time_fmt: str = "24h") -> str:
    """Format an ISO or localized timestamp using the active calendar and time format."""
    return datetime_format.format_timestamp_for_display(
        dt_str,
        cal_type=cal_type,
        time_fmt=time_fmt,
    )


REPORT_AVAILABLE_COLUMNS = {
    "همه (گزارش جامع خرید، فروش و خدمات)": [
        "نوع عملیات", "شماره فاکتور / محموله", "تاریخ و ساعت", "کد کالا / خدمت",
        "دسته‌بندی", "زیرمجموعه", "برند و مدل / عنوان", "مشخصات فنی",
        "کاربر ثبت‌کننده", "مشتری / تأمین‌کننده", "تعداد", "مبلغ واحد (تومان)",
        "تخفیف / تشدید", "بهای تمام‌شده / هزینه جانبی", "مبلغ کل (تومان)",
        "پرداخت‌شده (تومان)", "مانده حساب (تومان)", "سود خالص (تومان)", "وضعیت تسویه",
        "نحوه تسویه", "سررسید چک", "وضعیت چک",
    ],
    "۱. گزارش کامل تمام فروش‌ها": [
        "شناسه", "شناسه فاکتور فروش", "کد کالا", "شناسه فاکتور تأمین‌کننده", "شماره سریال", "مشخصات کالا", "تاریخ و ساعت فروش",
        "شناسه فاکتور خرید", "فروشنده", "نام مشتری", "شماره تماس مشتری", "تعداد", "قیمت پیشنهادی واحد",
        "قیمت فروش واحد", "بهای تمام‌شده واحد", "تخفیف / تشدید",
        "سود واحد", "سود کل", "مبلغ کل فاکتور", "دریافتی", "مانده حساب",
        "وضعیت تسویه", "نحوه تسویه", "سررسید چک", "وضعیت چک", "گارانتی", "رنگ‌ها", "مشخصات فنی", "توضیحات",
        "هزینه جانبی سهم ردیف",
    ],
    "۱۱. گزارش تخفیف‌ها و تشدیدهای فروش": [
        "شناسه فاکتور فروش", "تاریخ فروش", "کد کالا", "عنوان کالا", "فروشنده",
        "مشتری", "تعداد", "قیمت پیشنهادی واحد", "قیمت فروش واحد", "تخفیف واحد",
        "تخفیف کل", "تشدید واحد", "تشدید کل", "تخفیف / تشدید کل",
        "درصد اثر بر قیمت (%)",
    ],
    "۱۲. گزارش کامل خدمات انجام‌شده": [
        "شناسه", "شناسه فاکتور خدمت", "تاریخ و ساعت", "کد خدمت", "نوع خدمت",
        "عنوان خدمت", "ثبت‌کننده / پذیرش", "کارشناس / تکنسین", "مشتری",
        "تعرفه مرجع", "اجرت دریافتی", "هزینه جانبی", "دریافتی", "تخفیف / تشدید", "مانده طلب",
        "وضعیت تسویه", "نحوه تسویه", "سررسید چک", "وضعیت چک", "سود خالص خدمت", "شرح خدمت",
    ],
    "۲. گزارش کامل تمام خریدها (محموله‌ها)": [
        "شناسه", "شناسه فاکتور خرید", "کد کالا", "شناسه فاکتور تأمین‌کننده", "شماره سریال", "مشخصات کالا", "تأمین‌کننده",
        "مسئول خرید", "تاریخ خرید", "تعداد خرید", "تعداد فروش",
        "موجودی فعلی", "قیمت خرید واحد", "هزینه جانبی کل", "هزینه ارتقا واحد",
        "بهای تمام‌شده واحد", "قیمت فروش پیشنهادی", "درصد سود (%)", "وضعیت تسویه", "نحوه تسویه", "سررسید چک", "وضعیت چک",
        "پرداخت‌شده", "مانده بدهی", "مشخصات فنی / توضیحات", "بهای کل محموله (تومان)",
        "رنگ‌های محموله",
    ],
    "۹. گزارش بدهی به تأمین‌کنندگان": [
        "شناسه محموله", "شناسه فاکتور خرید", "کد کالا", "شناسه فاکتور تأمین‌کننده", "مشخصات کالا", "تأمین‌کننده",
        "تاریخ خرید", "بهای کل محموله (تومان)",
        "مبلغ پرداخت‌شده (تومان)", "مانده بدهی (تومان)", "وضعیت تسویه",
        "نحوه تسویه", "سررسید چک", "وضعیت چک",
    ],
    "۳. گزارش موجودی فعلی کالاها": [
        "شناسه", "کد کالا", "شماره سریال", "دسته‌بندی", "زیرمجموعه", "برند", "مدل",
        "مشخصات فنی", "موجودی کل", "تعداد فروش", "حداقل موجودی",
        "درصد سود (%)", "وضعیت موجودی", "توضیحات",
    ],
    "۴. گزارش موجودی و سود به تفکیک محموله": [
        "کد محموله", "کد کالا", "مشخصات کالا", "تأمین‌کننده", "تعداد خرید",
        "تعداد فروش", "موجودی فعلی", "بهای تمام‌شده واحد", "قیمت فروش پیشنهادی",
        "درصد سود (%)", "ارزش ریالی موجودی (تومان)", "سود محقق‌شده (تومان)",
    ],
    "۵. گزارش سود تجمعی هر کالا": [
        "کد کالا", "دسته‌بندی", "زیرمجموعه", "برند و مدل", "کل تعداد خریداری‌شده",
        "کل تعداد فروخته‌شده", "موجودی فعلی", "میانگین بهای تمام‌شده",
        "میانگین قیمت فروش", "کل درآمد فروش (تومان)", "سود ناخالص تجمعی (تومان)",
    ],
    "۶. گزارش سود و عملکرد هر محموله": [
        "کد محموله", "کد کالا", "مشخصات کالا", "تأمین‌کننده", "تعداد اولیه",
        "تعداد فروخته‌شده", "موجودی باقی‌مانده", "کل بهای تمام‌شده محموله",
        "کل درآمد حاصل از فروش", "سود محقق‌شده فعلی", "سود بالقوه موجودی باقی‌مانده",
        "کل سود پیش‌بینی‌شده محموله", "درصد بازدهی سرمایه (%)",
    ],
    "۸. گزارش کالاهای کم‌موجود (نیازمند خرید)": [
        "کد کالا", "دسته‌بندی", "زیرمجموعه", "برند و مدل", "موجودی فعلی",
        "حداقل موجودی (حد سفارش)", "کسری موجودی", "وضعیت",
    ],
    "۷. گزارش جامع عملکرد هر کاربر / فروشنده": [
        "شناسه کاربر", "نام کاربر / همکار", "نقش سازمانی", "تعداد فاکتورهای فروش",
        "تعداد اقلام فروخته‌شده", "مبلغ کل فروش (تومان)", "سود حاصل از فروش (تومان)",
        "تعداد خدمات ثبت‌شده", "درآمد خدمات (تومان)", "سود خالص خدمات (تومان)",
        "مجموع سودآوری برای فروشگاه (تومان)",
    ],
    "۱۰. گزارش فاکتورهای تسویه‌نشده (طلب و بدهی)": [
        "نوع فاکتور", "شماره فاکتور / محموله", "تاریخ", "طرف حساب (مشتری / تأمین‌کننده)",
        "مسئول / کاربر", "مبلغ کل (تومان)", "پرداخت‌شده / دریافتی (تومان)",
        "مانده طلب / بدهی (تومان)", "وضعیت تسویه",
        "نحوه تسویه", "سررسید چک", "وضعیت چک",
    ],
    "۱۳. گزارش اقساط و بدهی مشتریان": [
        "شناسه قسط", "نام مشتری", "تلفن مشتری", "شماره فاکتور", "شماره قسط",
        "تاریخ سررسید", "مبلغ قسط (تومان)", "پرداخت‌شده (تومان)", "مانده قسط (تومان)", "وضعیت", "قسط اول هنگام خرید",
    ],
    "۱۴. گزارش عملکرد بازه‌ای کاربران": [
        "شناسه", "نام کاربر", "نقش", "تعداد فاکتور فروش", "تعداد اقلام فروش",
        "جمع فروش (تومان)", "تخفیف کل (تومان)", "سود فروش (تومان)", "تعداد خدمات",
        "درآمد خدمات (تومان)", "سود خدمات (تومان)", "تعداد ارتقا", "درآمد ارتقا (تومان)",
        "اقساط وصول‌شده (تومان)", "مجموع سودآوری (تومان)",
    ],
    "۱۵. گزارش پیش‌فاکتورها": [
        "شناسه", "شناسه پیش‌فاکتور", "تاریخ و ساعت", "تاریخ اعتبار", "نام مشتری",
        "تلفن مشتری", "فروشنده", "تعداد اقلام", "جمع کل (تومان)", "وضعیت", "شناسه فاکتور فروش", "توضیحات",
    ],
    "۱۶. گزارش اقساط تأمین‌کنندگان": [
        "شناسه قسط", "نام تأمین‌کننده", "تلفن تأمین‌کننده", "شناسه فاکتور خرید", "شناسه فاکتور تأمین‌کننده",
        "شماره قسط", "تاریخ سررسید", "مبلغ قسط (تومان)", "پرداخت‌شده (تومان)", "مانده قسط (تومان)", "وضعیت",
    ],
}

ALL_SYSTEM_COLUMNS = [
    # کالاها
    "کد کالا", "شماره سریال", "دسته‌بندی", "زیرمجموعه", "برند", "مدل", "مشخصات فنی",
    "موجودی کل", "تعداد فروش", "حداقل موجودی", "درصد سود (%)", "وضعیت موجودی", "توضیحات",
    # محموله‌ها / خرید
    "شناسه فاکتور خرید", "شناسه فاکتور تأمین‌کننده", "تأمین‌کننده", "مسئول خرید", "تاریخ خرید", "تعداد خرید",
    "تعداد فروش محموله", "موجودی فعلی محموله", "قیمت خرید واحد", "هزینه جانبی کل", "هزینه ارتقا واحد",
    "بهای تمام‌شده واحد", "قیمت فروش پیشنهادی", "درصد سود (%) محموله", "وضعیت تسویه خرید",
    "پرداخت‌شده خرید", "مانده بدهی خرید", "مشخصات فنی محموله", "بهای کل محموله (تومان)", "رنگ‌های محموله",
    "نحوه تسویه خرید", "سررسید چک خرید", "وضعیت چک خرید",
    # فروش
    "شناسه فاکتور فروش", "تاریخ و ساعت فروش", "فروشنده", "نام مشتری", "شماره تماس مشتری",
    "تعداد فروش", "قیمت پیشنهادی واحد فروش", "قیمت فروش واحد", "تخفیف / تشدید",
    "بهای تمام‌شده واحد فروش", "سود هر واحد", "سود کل فروش", "مبلغ کل فاکتور", "دریافتی فروش",
    "وضعیت تسویه فروش", "نحوه تسویه فروش", "سررسید چک فروش", "وضعیت چک فروش", "قسط اول هنگام خرید",
    "گارانتی و انقضا", "شماره سریال فروخته‌شده", "مشخصات فنی فروخته‌شده",
    "رنگ‌های فروخته‌شده",
    # خدمات
    "شماره قبض خدمت", "تاریخ و ساعت خدمت", "کد خدمت", "نوع خدمت", "عنوان خدمت",
    "ثبت‌کننده / پذیرش", "کارشناس / تکنسین", "تعرفه مرجع", "اجرت دریافتی", "هزینه جانبی خدمت",
    "دریافتی خدمت", "مانده طلب خدمت", "وضعیت تسویه خدمت", "نحوه تسویه خدمت", "سود خالص خدمت", "شرح خدمت",
]


class CatalogSettingsState:
    """Decoupled UI state buffer for Item Settings tab to survive tab navigation lifecycles."""

    def __init__(self):
        self.category_new_name = ""
        self.subcategory_name = ""
        self.attribute_name = ""
        self.attribute_label = ""
        self.attribute_values = []
        self.color_name = ""

    def capture_from_window(self, win):
        if hasattr(win, "ed_cfg_category") and win.ed_cfg_category is not None:
            self.category_new_name = win.ed_cfg_category.text()
        if hasattr(win, "ed_cfg_subcategory") and win.ed_cfg_subcategory is not None:
            self.subcategory_name = win.ed_cfg_subcategory.text()
        if hasattr(win, "ed_cfg_attribute_name") and win.ed_cfg_attribute_name is not None:
            self.attribute_name = win.ed_cfg_attribute_name.text()
        if hasattr(win, "ed_cfg_attribute_label") and win.ed_cfg_attribute_label is not None:
            self.attribute_label = win.ed_cfg_attribute_label.text()
        if hasattr(win, "attr_values_widget") and win.attr_values_widget is not None:
            self.attribute_values = win.attr_values_widget.get_values()
        if hasattr(win, "ed_cfg_color") and win.ed_cfg_color is not None:
            self.color_name = win.ed_cfg_color.text()

    def restore_to_window(self, win):
        if hasattr(win, "ed_cfg_category") and win.ed_cfg_category is not None:
            if self.category_new_name:
                win.ed_cfg_category.setText(self.category_new_name)
        if hasattr(win, "ed_cfg_subcategory") and win.ed_cfg_subcategory is not None:
            if self.subcategory_name:
                win.ed_cfg_subcategory.setText(self.subcategory_name)
        if hasattr(win, "ed_cfg_attribute_name") and win.ed_cfg_attribute_name is not None:
            if self.attribute_name:
                win.ed_cfg_attribute_name.setText(self.attribute_name)
        if hasattr(win, "ed_cfg_attribute_label") and win.ed_cfg_attribute_label is not None:
            if self.attribute_label:
                win.ed_cfg_attribute_label.setText(self.attribute_label)
        if hasattr(win, "attr_values_widget") and win.attr_values_widget is not None:
            if self.attribute_values:
                win.attr_values_widget.set_values(self.attribute_values)
        if hasattr(win, "ed_cfg_color") and win.ed_cfg_color is not None:
            if self.color_name:
                win.ed_cfg_color.setText(self.color_name)


class SettingsSnapshot:
    """Memento pattern deep-copy buffer for Settings rollback (انصراف)."""

    def __init__(self, win):
        self.cfg = copy.deepcopy(win.db.cfg)
        self.taxonomy_draft = copy.deepcopy(getattr(win, "_taxonomy_draft", {}))
        self.pending_attribute_renames = list(getattr(win, "_pending_attribute_renames", []))
        self.shop_name = win.db.get_setting("shop_name", "فروشگاه من")
        self.colleague_export_cols = win.db.get_setting("colleague_inventory_export_columns", "[]")
        self.report_export_configs = win.db.get_setting("report_excel_export_configs", "{}")
        self.subcategory_field_labels = win.db.get_setting("subcategory_field_labels", "{}")
        self.color_field_title = win.db.get_setting("color_field_title", "رنگ‌ها:")
        self.color_button_text = win.db.get_setting("color_button_text", "انتخاب رنگ")
        self.access_levels_draft = copy.deepcopy(getattr(win, "_access_levels_draft", None))
        self.subcategory_labels_draft = copy.deepcopy(getattr(win, "_subcategory_labels_draft", None))
        self.color_captions_draft = copy.deepcopy(getattr(win, "_color_captions_draft", None))
        self.category_text = win.ed_cfg_category.text() if hasattr(win, "ed_cfg_category") else ""
        self.subcategory_text = win.ed_cfg_subcategory.text() if hasattr(win, "ed_cfg_subcategory") else ""
        self.attribute_name_text = win.ed_cfg_attribute_name.text() if hasattr(win, "ed_cfg_attribute_name") else ""
        self.attribute_label_text = win.ed_cfg_attribute_label.text() if hasattr(win, "ed_cfg_attribute_label") else ""
        self.attribute_values = win.attr_values_widget.get_values() if hasattr(win, "attr_values_widget") else []
        self.color_text = win.ed_cfg_color.text() if hasattr(win, "ed_cfg_color") else ""
        self.staged_db_password_action = copy.deepcopy(getattr(win, "_staged_db_password_action", None))
        self.staged_db_startup_prompt = getattr(win, "_staged_db_startup_prompt", None)
        cal = win.cb_calendar_format.currentData() if hasattr(win, "cb_calendar_format") else "jalali"
        self.calendar_format = cal if isinstance(cal, str) else "jalali"
        tf = win.cb_time_format.currentData() if hasattr(win, "cb_time_format") else "24h"
        self.time_format = tf if isinstance(tf, str) else "24h"
        lang = win.cb_language.currentData() if hasattr(win, "cb_language") else "fa"
        self.language = lang if isinstance(lang, str) else "fa"
        tz = win.cb_timezone.currentData() if hasattr(win, "cb_timezone") else datetime_format.DEFAULT_TIMEZONE
        self.timezone = tz if isinstance(tz, str) and tz else datetime_format.DEFAULT_TIMEZONE
        self.ntp_enabled = bool(win.chk_ntp_enabled.isChecked()) if hasattr(win, "chk_ntp_enabled") else True
        if hasattr(win, "cb_ntp_server"):
            ntp_data = win.cb_ntp_server.currentData()
            self.ntp_server = str(ntp_data) if isinstance(ntp_data, str) else win.cb_ntp_server.currentText().strip()
        else:
            self.ntp_server = ""
        self.subcategory_caption_text = win.ed_subcategory_caption.text() if hasattr(win, "ed_subcategory_caption") else ""
        self.color_field_caption_text = win.ed_color_field_caption.text() if hasattr(win, "ed_color_field_caption") else ""
        self.color_btn_caption_text = win.ed_color_btn_caption.text() if hasattr(win, "ed_color_btn_caption") else ""
        self.inventory_export_items = []
        if hasattr(win, "lst_inventory_export_columns"):
            try:
                cnt = win.lst_inventory_export_columns.count()
                if isinstance(cnt, int):
                    for i in range(cnt):
                        it = win.lst_inventory_export_columns.item(i)
                        if it is not None:
                            self.inventory_export_items.append((it.data(Qt.UserRole), it.text(), it.checkState() == Qt.Checked))
            except Exception:
                pass

    def restore(self, win):
        win.db.cfg = copy.deepcopy(self.cfg)
        win._pending_attribute_renames = list(self.pending_attribute_renames)
        win._staged_db_password_action = copy.deepcopy(self.staged_db_password_action)
        win._staged_db_startup_prompt = self.staged_db_startup_prompt
        win._access_levels_draft = copy.deepcopy(getattr(self, "access_levels_draft", None))
        win._pending_access_level_emp_renames = []
        win._subcategory_labels_draft = copy.deepcopy(getattr(self, "subcategory_labels_draft", None))
        win._color_captions_draft = copy.deepcopy(getattr(self, "color_captions_draft", None))
        win._report_export_draft_configs = None
        win._custom_report_draft_definitions = None
        win._refresh_db_password_status()
        win._load_general_settings_form()
        win._refresh_access_level_settings_combo()
        win._refresh_employee_permission_combo()
        if hasattr(win, "_load_report_export_config_ui"):
            win._load_report_export_config_ui()
        win._taxonomy_draft = copy.deepcopy(self.taxonomy_draft)
        win._refresh_catalog_draft_ui()
        if hasattr(win, "cb_calendar_format") and hasattr(self, "calendar_format"):
            idx = win.cb_calendar_format.findData(self.calendar_format)
            if isinstance(idx, int) and idx >= 0:
                win.cb_calendar_format.setCurrentIndex(idx)
        if hasattr(win, "cb_time_format") and hasattr(self, "time_format"):
            idx = win.cb_time_format.findData(self.time_format)
            if isinstance(idx, int) and idx >= 0:
                win.cb_time_format.setCurrentIndex(idx)
        if hasattr(win, "cb_language") and hasattr(self, "language"):
            idx = win.cb_language.findData(self.language)
            if isinstance(idx, int) and idx >= 0:
                win.cb_language.setCurrentIndex(idx)
        if hasattr(win, "cb_timezone") and hasattr(self, "timezone"):
            idx = win.cb_timezone.findData(self.timezone)
            if isinstance(idx, int) and idx >= 0:
                win.cb_timezone.setCurrentIndex(idx)
        if hasattr(win, "chk_ntp_enabled") and hasattr(self, "ntp_enabled"):
            win.chk_ntp_enabled.setChecked(bool(self.ntp_enabled))
        if hasattr(win, "cb_ntp_server") and hasattr(self, "ntp_server"):
            idx = win.cb_ntp_server.findData(self.ntp_server)
            if isinstance(idx, int) and idx >= 0:
                win.cb_ntp_server.setCurrentIndex(idx)
            else:
                win.cb_ntp_server.setEditText(str(self.ntp_server or ""))
        if hasattr(win, "ed_subcategory_caption") and hasattr(self, "subcategory_caption_text"):
            win.ed_subcategory_caption.setText(self.subcategory_caption_text)
        if hasattr(win, "ed_color_field_caption") and hasattr(self, "color_field_caption_text"):
            win.ed_color_field_caption.setText(self.color_field_caption_text)
        if hasattr(win, "ed_color_btn_caption") and hasattr(self, "color_btn_caption_text"):
            win.ed_color_btn_caption.setText(self.color_btn_caption_text)
        if hasattr(win, "lst_inventory_export_columns") and hasattr(self, "inventory_export_items") and self.inventory_export_items:
            win._populate_inventory_export_columns_ui(self.inventory_export_items)
        if hasattr(win, "ed_cfg_category"):
            win.ed_cfg_category.setText(self.category_text)
        if hasattr(win, "ed_cfg_subcategory"):
            win.ed_cfg_subcategory.setText(self.subcategory_text)
        if hasattr(win, "ed_cfg_attribute_name"):
            win.ed_cfg_attribute_name.setText(self.attribute_name_text)
        if hasattr(win, "ed_cfg_attribute_label"):
            win.ed_cfg_attribute_label.setText(self.attribute_label_text)
        if hasattr(win, "attr_values_widget"):
            win.attr_values_widget.set_values(self.attribute_values)
        if hasattr(win, "ed_cfg_color"):
            win.ed_cfg_color.setText(self.color_text)
        if hasattr(win, "_catalog_settings_state"):
            win._catalog_settings_state.capture_from_window(win)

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

PERSIAN_WEEKDAYS = {
    0: "شنبه",
    1: "یکشنبه",
    2: "دوشنبه",
    3: "سه‌شنبه",
    4: "چهارشنبه",
    5: "پنجشنبه",
    6: "جمعه",
}


def _center_message_buttons(dialog):
    """Keep custom confirmation/action buttons centered, RTL-aligned, and unclipped."""
    dialog.setLayoutDirection(Qt.RightToLeft)
    if isinstance(dialog, QMessageBox):
        for lbl in dialog.findChildren(QLabel):
            lbl.setLayoutDirection(Qt.RightToLeft)
            if not lbl.pixmap() or lbl.pixmap().isNull():
                lbl.setAlignment(Qt.AlignRight | Qt.AlignVCenter)
                txt = lbl.text() or ""
                if txt and not txt.lstrip().startswith("<") and not txt.startswith("\u200f"):
                    lbl.setText(f"\u200f{txt}")
    button_box = dialog.findChild(QDialogButtonBox)
    if button_box is not None:
        button_box.setLayoutDirection(Qt.RightToLeft)
        button_box.setCenterButtons(True)
    total_btn_w = 0
    for btn in dialog.findChildren(QPushButton):
        btn.setLayoutDirection(Qt.RightToLeft)
        hint_w = max(104, btn.sizeHint().width() + 30)
        btn.setMinimumWidth(hint_w)
        btn.setMinimumHeight(34)
        total_btn_w += hint_w + 12
    if total_btn_w > 0:
        dialog.setMinimumWidth(max(dialog.minimumWidth(), min(880, total_btn_w + 88)))
    dialog.adjustSize()


class _MessageBoxPolisher(QObject):
    """Translate standard Qt message-box buttons, center them, and synchronize Light/Dark theming."""

    _BUTTON_LABELS = {
        "OK": "تأیید", "Ok": "تأیید", "Cancel": "انصراف",
        "Yes": "بله", "No": "خیر", "Save": "ذخیره",
        "Yes to All": "بله برای همه", "No to All": "خیر برای همه",
        "Open": "باز کردن", "Save All": "ذخیره همه", "Help": "راهنما",
        "Restore Defaults": "بازگردانی پیش‌فرض",
        "Discard": "نادیده گرفتن", "Close": "بستن", "Abort": "توقف",
        "Retry": "تلاش مجدد", "Ignore": "نادیده گرفتن", "Apply": "اعمال",
        "Reset": "بازنشانی",
    }

    _SELF_STYLED_OBJECTS = {"LicenseDialogRoot", "DaqiqNoticeDialogRoot", "JalaliCalendarDialog"}

    def eventFilter(self, watched, event):
        if event.type() != QEvent.Show:
            return False
        try:
            if isinstance(watched, QDialog):
                watched.setLayoutDirection(Qt.RightToLeft)
                button_box = watched.findChild(QDialogButtonBox)
                if button_box is not None:
                    button_box.setLayoutDirection(Qt.RightToLeft)
                    button_box.setCenterButtons(True)
                    for button in button_box.buttons():
                        raw_label = (button.text() or "").replace("&", "").strip()
                        translated = self._BUTTON_LABELS.get(raw_label)
                        if translated:
                            button.setText(translated)
                        button.setLayoutDirection(Qt.RightToLeft)
                        button.setMinimumWidth(max(84, button.sizeHint().width() + 20))
                        button.setMinimumHeight(32)
                apply_interactive_cursors(watched)
                obj_name = watched.objectName() or ""
                if obj_name not in self._SELF_STYLED_OBJECTS and not watched.styleSheet():
                    is_dark = resolve_active_dark_theme(parent=watched.parentWidget() or watched)
                    if isinstance(watched, QMessageBox):
                        watched.setPalette(build_theme_palette(is_dark))
                        for btn in watched.findChildren(QPushButton):
                            b_txt = (btn.text() or "").strip()
                            role = watched.buttonRole(btn)
                            if role == QMessageBox.DestructiveRole or "حذف" in b_txt:
                                btn.setStyleSheet(
                                    "background-color: #dc2626; color: #ffffff; border: 1px solid #b91c1c; "
                                    "border-radius: 6px; padding: 6px 18px; min-width: 104px; font-weight: bold;"
                                )
                            elif role in (QMessageBox.RejectRole, QMessageBox.NoRole) or b_txt in ("انصراف", "خیر", "بستن"):
                                btn.setStyleSheet(
                                    f"background-color: {'#334155' if is_dark else '#64748b'}; color: #ffffff; "
                                    "border: 1px solid #475569; border-radius: 6px; padding: 6px 18px; min-width: 104px; font-weight: bold;"
                                )
                        if is_dark:
                            qss = (
                                "QMessageBox { background-color: #0f172a; color: #f8fafc; }"
                                "QMessageBox QLabel { color: #f8fafc; background: transparent; }"
                                "QMessageBox QPushButton { background-color: #0284c7; color: #ffffff; "
                                "border: 1px solid #38bdf8; border-radius: 6px; padding: 6px 18px; "
                                "min-width: 104px; font-weight: bold; }"
                                "QMessageBox QPushButton:hover { background-color: #0369a1; }"
                            )
                        else:
                            qss = (
                                "QMessageBox { background-color: #f8fafc; color: #0f172a; }"
                                "QMessageBox QLabel { color: #0f172a; background: transparent; }"
                                "QMessageBox QPushButton { background-color: #0284c7; color: #ffffff; "
                                "border: 1px solid #0369a1; border-radius: 6px; padding: 6px 18px; "
                                "min-width: 104px; font-weight: bold; }"
                                "QMessageBox QPushButton:hover { background-color: #0369a1; }"
                            )
                        watched.setStyleSheet(qss)
                    else:
                        apply_dialog_theme(watched, is_dark=is_dark)
                if isinstance(watched, QMessageBox):
                    total_bw = 0
                    for lbl in watched.findChildren(QLabel):
                        lbl.setLayoutDirection(Qt.RightToLeft)
                        if not lbl.pixmap() or lbl.pixmap().isNull():
                            lbl.setAlignment(Qt.AlignRight | Qt.AlignVCenter)
                            txt = lbl.text() or ""
                            if txt and not txt.lstrip().startswith("<") and not txt.startswith("\u200f"):
                                lbl.setText(f"\u200f{txt}")
                    for btn in watched.findChildren(QPushButton):
                        btn.setLayoutDirection(Qt.RightToLeft)
                        bw = max(104, btn.sizeHint().width() + 30)
                        btn.setMinimumWidth(bw)
                        btn.setMinimumHeight(34)
                        total_bw += bw + 12
                    if total_bw > 0:
                        watched.setMinimumWidth(max(watched.minimumWidth(), min(880, total_bw + 88)))
                    watched.adjustSize()
        except RuntimeError:
            pass
        return False


_ACTIVE_MAIN_WINDOW = None
_CRASH_HOOK_ACTIVE = False
_IN_CRASH_HANDLER = False
_NATIVE_FAULT_LOG_HANDLE = None
_QT_MSG_HANDLER_ACTIVE = False
_PREV_QT_MSG_HANDLER = None


def _get_log_dir() -> str:
    local_app = os.environ.get("LOCALAPPDATA", "").strip()
    if local_app:
        log_dir = os.path.join(local_app, "Daqiq", "logs")
    else:
        log_dir = os.path.join(os.path.expanduser("~"), ".daqiq", "logs")
    try:
        os.makedirs(log_dir, exist_ok=True)
    except OSError:
        log_dir = os.path.dirname(os.path.abspath(__file__))
    return log_dir


def get_crash_log_path() -> str:
    """Return persistent path for crash tracebacks under %LOCALAPPDATA%\\Daqiq\\logs."""
    return os.path.join(_get_log_dir(), "daqiq_crash.log")


def get_native_fault_log_path() -> str:
    """Return persistent path for native C/faulthandler crash dumps under %LOCALAPPDATA%\\Daqiq\\logs."""
    return os.path.join(_get_log_dir(), "daqiq_native_fault.log")


def install_native_fault_and_qt_loggers() -> None:
    """Enable native faulthandler and Qt critical/fatal message logging safely."""
    global _NATIVE_FAULT_LOG_HANDLE, _QT_MSG_HANDLER_ACTIVE, _PREV_QT_MSG_HANDLER
    if "PYTEST_CURRENT_TEST" not in os.environ and _NATIVE_FAULT_LOG_HANDLE is None:
        try:
            import faulthandler

            fault_path = get_native_fault_log_path()
            _NATIVE_FAULT_LOG_HANDLE = open(fault_path, "a", encoding="utf-8", buffering=1)
            faulthandler.enable(file=_NATIVE_FAULT_LOG_HANDLE, all_threads=True)
        except Exception:
            _NATIVE_FAULT_LOG_HANDLE = None

    if not _QT_MSG_HANDLER_ACTIVE:
        try:
            from PySide6.QtCore import QtMsgType, qInstallMessageHandler

            def _qt_message_handler(msg_type, context, message):
                try:
                    if msg_type in (QtMsgType.QtCriticalMsg, QtMsgType.QtFatalMsg):
                        import datetime as _dt

                        severity = "FATAL" if msg_type == QtMsgType.QtFatalMsg else "CRITICAL"
                        loc = f"{getattr(context, 'file', '')}:{getattr(context, 'line', 0)}"
                        line = (
                            f"[{_dt.datetime.now(_dt.timezone.utc).isoformat()}] "
                            f"Qt {severity} ({loc}): {message}\n"
                        )
                        with open(get_crash_log_path(), "a", encoding="utf-8") as f:
                            f.write(line)
                except Exception:
                    pass
                if _PREV_QT_MSG_HANDLER is not None:
                    try:
                        _PREV_QT_MSG_HANDLER(msg_type, context, message)
                    except Exception:
                        pass

            _PREV_QT_MSG_HANDLER = qInstallMessageHandler(_qt_message_handler)
            _QT_MSG_HANDLER_ACTIVE = True
        except Exception:
            pass


def write_crash_log(exc_type, exc_value, exc_tb, context: str = "unhandled") -> str:
    """Write a full timestamped traceback to disk and return the log file path."""
    import datetime as _dt
    import platform
    import traceback

    log_path = get_crash_log_path()
    tb_text = "".join(traceback.format_exception(exc_type, exc_value, exc_tb))
    entry = (
        "============================================================\n"
        f"Timestamp (UTC): {_dt.datetime.now(_dt.timezone.utc).isoformat()}\n"
        f"Daqiq Version: {APP_VERSION}\n"
        f"Context: {context}\n"
        f"Platform: {platform.platform()} | Python {platform.python_version()}\n"
        f"Executable: {sys.executable}\n"
        "Traceback:\n"
        f"{tb_text}\n"
    )
    try:
        with open(log_path, "a", encoding="utf-8") as f:
            f.write(entry)
    except OSError:
        pass
    return log_path


def _show_fatal_crash_dialog(log_path: str, exc_value: BaseException) -> None:
    """Display a localized Persian error dialog so console-less Windows builds never vanish silently."""
    try:
        is_dark = False
        try:
            cfg = load_app_config()
            is_dark = str(cfg.get("theme", "")).lower() == "dark"
        except Exception:
            pass
        app = QApplication.instance()
        if app is None:
            app = QApplication(sys.argv[:1] if sys.argv else ["Daqiq"])
            app.setLayoutDirection(Qt.RightToLeft)
        msg = (
            "متأسفانه خطای غیرمنتظره‌ای هنگام راه‌اندازی یا اجرای برنامه رخ داد.\n"
            f"گزارش کامل خطا در فایل زیر ذخیره شد:\n{log_path}\n\n"
            "لطفاً این گزارش را برای پشتیبانی ارسال فرمایید."
        )
        dlg = ThemedNoticeDialog(
            parent=None,
            title="بروز خطای غیرمنتظره",
            message=msg,
            kind="error",
            is_dark_theme=is_dark,
            buttons="ok",
            details=f"{type(exc_value).__name__}: {exc_value}",
        )
        dlg.exec()
    except Exception:
        pass


def handle_unhandled_exception(exc_type, exc_value, exc_tb, context: str = "sys.excepthook", show_dialog: bool = True) -> str:
    """Log unhandled exceptions cleanly and present Persian crash dialog."""
    global _IN_CRASH_HANDLER
    if issubclass(exc_type, (KeyboardInterrupt, SystemExit)):
        return ""
    log_path = write_crash_log(exc_type, exc_value, exc_tb, context=context)
    if show_dialog and not _IN_CRASH_HANDLER:
        _IN_CRASH_HANDLER = True
        try:
            _show_fatal_crash_dialog(log_path, exc_value)
        finally:
            _IN_CRASH_HANDLER = False
    return log_path


def install_global_exception_hooks() -> None:
    """Install sys.excepthook and threading.excepthook once per process."""
    global _CRASH_HOOK_ACTIVE
    if _CRASH_HOOK_ACTIVE:
        return
    _CRASH_HOOK_ACTIVE = True

    def _sys_hook(exc_type, exc_value, exc_tb):
        if issubclass(exc_type, (KeyboardInterrupt, SystemExit)):
            sys.__excepthook__(exc_type, exc_value, exc_tb)
            return
        handle_unhandled_exception(exc_type, exc_value, exc_tb, context="sys.excepthook", show_dialog=True)

    def _thread_hook(args):
        handle_unhandled_exception(
            args.exc_type,
            args.exc_value,
            args.exc_traceback,
            context=f"threading.excepthook({getattr(args.thread, 'name', 'worker')})",
            show_dialog=False,
        )

    sys.excepthook = _sys_hook
    import threading
    if hasattr(threading, "excepthook"):
        threading.excepthook = _thread_hook


def _window_title(shop_name: str) -> str:
    """Keep the Daqiq brand before the store name in the desktop title."""
    clean_name = (shop_name or "فروشگاه من").strip()
    return f"\u202bدقیق | {clean_name}\u202c"


class ColorSelectionButton(QPushButton):
    """Modal colour chooser with a full-width checkbox click target."""

    colorsChanged = Signal()

    def __init__(self, parent=None):
        super().__init__("انتخاب رنگ", parent)
        self._base_title = "انتخاب رنگ"
        self._colors = []
        self._selected = []
        self.setToolTip("برای انتخاب یا تغییر رنگ‌های این مورد کلیک کنید.")
        self.clicked.connect(self._open_color_dialog)

    def set_button_title(self, title: str):
        clean = str(title or "").strip() or "انتخاب رنگ"
        self._base_title = clean
        self._refresh_label()

    def set_colors(self, colors, selected=None):
        previous = self._selected if selected is None else selected
        self._colors = list(dict.fromkeys(
            str(value).strip() for value in (colors or [])
            if value is not None and str(value).strip()
        ))
        available = set(self._colors)
        selected_values = list(dict.fromkeys(
            str(value).strip() for value in (previous or [])
            if value is not None and str(value).strip()
            and str(value).strip() in available
        ))
        self._selected = selected_values
        self._refresh_label()

    def selected_colors(self):
        return list(self._selected)

    def available_colors(self):
        """Return the options shown by the modal colour selector."""
        return list(self._colors)

    def _refresh_label(self):
        count = len(self._selected)
        base = getattr(self, "_base_title", "انتخاب رنگ") or "انتخاب رنگ"
        self.setText(f"{base} ({count})" if count else base)

    def _open_color_dialog(self):
        dialog = QDialog(self)
        base = getattr(self, "_base_title", "انتخاب رنگ") or "انتخاب رنگ"
        dialog.setWindowTitle(base)
        dialog.setLayoutDirection(Qt.RightToLeft)
        dialog.setMinimumSize(320, 360)
        layout = QVBoxLayout(dialog)
        layout.addWidget(QLabel("رنگ‌های موردنظر را انتخاب کنید:"))
        scroll = QScrollArea(dialog)
        scroll.setWidgetResizable(True)
        content = QWidget()
        colors_layout = QVBoxLayout(content)
        colors_layout.setContentsMargins(8, 8, 8, 8)
        colors_layout.setSpacing(5)
        selected = set(self._selected)
        checkboxes = []
        for color in self._colors:
            checkbox = QCheckBox(color, content)
            checkbox.setLayoutDirection(Qt.RightToLeft)
            checkbox.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Fixed)
            checkbox.setChecked(color in selected)
            checkbox.setMinimumHeight(30)
            checkboxes.append((color, checkbox))
            colors_layout.addWidget(checkbox)
        colors_layout.addStretch(1)
        scroll.setWidget(content)
        layout.addWidget(scroll, 1)
        buttons = QHBoxLayout()
        accept_button = QPushButton("تأیید")
        accept_button.setObjectName("btnSuccess")
        cancel_button = QPushButton("انصراف")
        cancel_button.setObjectName("btnSecondary")
        accept_button.clicked.connect(dialog.accept)
        cancel_button.clicked.connect(dialog.reject)
        buttons.addStretch(1)
        buttons.addWidget(accept_button)
        buttons.addWidget(cancel_button)
        buttons.addStretch(1)
        layout.addLayout(buttons)
        apply_dialog_theme(dialog, parent=self)
        if dialog.exec() == QDialog.Accepted:
            self._selected = [
                color for color, checkbox in checkboxes if checkbox.isChecked()
            ]
            self._refresh_label()
            self.colorsChanged.emit()


def _ask_yes_no(
    parent,
    title: str,
    message: str,
    confirm_text: str = "بله",
    cancel_text: str = "خیر",
) -> bool:
    """Persian, RTL, theme-aware confirmation dialog with crisp centered action buttons."""
    dialog = QDialog(parent)
    dialog.setWindowTitle(str(title or "تأیید عملیات"))
    dialog.setLayoutDirection(Qt.RightToLeft)
    dialog.setMinimumWidth(380)
    layout = QVBoxLayout(dialog)
    layout.setContentsMargins(16, 14, 16, 14)
    layout.setSpacing(12)

    body_row = QHBoxLayout()
    body_row.setSpacing(10)
    icon_lbl = QLabel("❓")
    icon_lbl.setStyleSheet("font-size: 24px; background: transparent; padding: 2px;")
    icon_lbl.setAlignment(Qt.AlignTop | Qt.AlignHCenter)
    icon_lbl.setFixedWidth(36)
    msg_txt = str(message or "")
    if msg_txt and not msg_txt.startswith("\u200f"):
        msg_txt = "\u200f" + msg_txt
    msg_lbl = QLabel(msg_txt)
    msg_lbl.setWordWrap(True)
    msg_lbl.setAlignment(Qt.AlignRight | Qt.AlignVCenter)
    msg_lbl.setTextInteractionFlags(Qt.TextSelectableByMouse)
    body_row.addWidget(icon_lbl)
    body_row.addWidget(msg_lbl, 1)
    layout.addLayout(body_row)

    btn_row = QHBoxLayout()
    btn_row.setSpacing(10)
    yes_button = QPushButton(str(confirm_text or "بله"))
    yes_button.setObjectName("btnSuccess")
    yes_button.setMinimumWidth(96)
    yes_button.setCursor(Qt.PointingHandCursor)
    no_button = QPushButton(str(cancel_text or "خیر"))
    no_button.setObjectName("btnSecondary")
    no_button.setMinimumWidth(96)
    no_button.setCursor(Qt.PointingHandCursor)
    no_button.setDefault(True)
    result = {"accepted": False}

    def _accept_yes():
        result["accepted"] = True
        dialog.accept()

    yes_button.clicked.connect(_accept_yes)
    no_button.clicked.connect(dialog.reject)
    btn_row.addStretch(1)
    btn_row.addWidget(yes_button)
    btn_row.addWidget(no_button)
    btn_row.addStretch(1)
    layout.addLayout(btn_row)

    apply_dialog_theme(dialog, parent=parent)
    dialog.exec()
    return bool(result["accepted"])


def format_Signed_diff(actual_unit: int, suggested_unit: int, qty: int) -> str:
    """Format price difference as dedicated Discount or Surcharge text with ZERO +/- signs."""
    diff = (int(actual_unit) - int(suggested_unit)) * int(qty)
    if diff < 0:
        return f"تخفیف: {abs(diff):,}"
    if diff > 0:
        return f"تشدید: {diff:,}"
    return "0"


def _report_sort_key(rows_data, headers, mode):
    """Build a stable sort key from report metadata and visible column names."""
    def find_column(candidates):
        for candidate in candidates:
            if candidate in headers:
                return headers.index(candidate) + 1  # index 0 is hidden activity time
        return None

    def numeric(value):
        clean = normalize_digits(str(value or "")).replace(",", "").replace("٬", "")
        clean = clean.replace("تومان", "").strip()
        try:
            return float(clean)
        except (TypeError, ValueError):
            return 0.0

    is_desc = mode.endswith("_desc") or mode == "activity_desc"
    missing_chrono = (-1, 0, 0, 0, 0, 0) if is_desc else (1, 0, 0, 0, 0, 0)

    def _chrono_key(val):
        parsed = datetime_format.chronological_sort_key(val)
        return parsed if parsed is not None else missing_chrono

    if mode in ("activity_desc", "activity_asc"):
        return lambda row: _chrono_key(row[0])
    if mode.startswith("transaction_"):
        date_idx = find_column((
            "تاریخ و ساعت", "تاریخ و ساعت فروش", "تاریخ و ساعت خدمت", "تاریخ و ساعت ثبت",
            "تاریخ فروش", "تاریخ خرید", "تاریخ ارتقا", "تاریخ سررسید", "تاریخ",
        ))
        time_idx = find_column(("ساعت خرید",))
        if date_idx is not None and time_idx is not None:
            return lambda row: _chrono_key(f"{row[date_idx] or ''} {row[time_idx] or ''}".strip())
        return lambda row: _chrono_key(row[date_idx]) if date_idx is not None else _chrono_key(row[0])
    if mode.startswith("amount_"):
        index = find_column((
            "مبلغ کل (تومان)", "مبلغ کل فاکتور", "مبلغ دریافتی (تومان)",
            "هزینه خدمت (تومان)", "مجموع مبلغ فروش کالا", "قیمت فروش واحد",
        ))
        return lambda row: numeric(row[index]) if index is not None else 0.0
    if mode == "settlement_asc":
        index = find_column(("وضعیت تسویه",))
        return lambda row: str(row[index] or "") if index is not None else ""
    if mode == "category_asc":
        index = find_column(("دسته‌بندی",))
        return lambda row: str(row[index] or "") if index is not None else ""
    if mode == "user_asc":
        index = find_column(("کاربر ثبت‌کننده", "فروشنده", "مسئول خدمت", "مسئول خرید", "نام کاربر"))
        return lambda row: str(row[index] or "") if index is not None else ""
    return lambda row: str(row[0] or "")


def _smart_table_sort_key(value):
    """Build a locale-aware, chronological sort key for dates, times, numbers, codes and text."""
    raw = strip_bidi_controls(str(value or "")).strip()
    if not raw:
        return (3, "")

    chrono = datetime_format.chronological_sort_key(raw)
    if chrono is not None:
        return chrono

    clean = normalize_digits(raw).replace("٬", ",").replace("٫", ".")
    clean = clean.replace("\\u200e", "").replace("\\u200f", "").strip()

    numeric = clean.replace(",", "").replace("تومان", "").replace("ریال", "")
    numeric = numeric.replace("%", "").replace(" ", "")
    if re.fullmatch(r"[+-]?(?:\d+(?:\.\d*)?|\.\d+)", numeric):
        try:
            return (1, float(numeric))
        except (TypeError, ValueError, OverflowError):
            pass

    parts = re.split(r"(\d+)", clean.casefold())
    natural = tuple(
        (0, int(part)) if part.isdigit() else (1, part)
        for part in parts if part
    )
    return (2, natural)


def _financial_number(value):
    """Parse a formatted Persian/English financial value without guessing text."""
    clean = normalize_digits(strip_bidi_controls(str(value or ""))).strip()
    if not clean:
        return None
    negative_parentheses = clean.startswith("(") and clean.endswith(")")
    clean = clean.strip("()").replace(",", "").replace("٬", "").replace("٫", ".")
    for token in ("تومان", "ریال", "%", " ", "\\u200e", "\\u200f"):
        clean = clean.replace(token, "")
    if not re.fullmatch(r"[+-]?(?:\d+(?:\.\d*)?|\.\d+)", clean):
        return None
    try:
        number = float(clean)
    except (TypeError, ValueError, OverflowError):
        return None
    return -abs(number) if negative_parentheses else number


class _SmartSortTableItem(QTableWidgetItem):
    """QTableWidgetItem that compares parsed values rather than rendered strings."""

    def __lt__(self, other):
        left = self.data(Qt.UserRole)
        right = other.data(Qt.UserRole)
        if left is None:
            left = _smart_table_sort_key(self.text())
        if right is None:
            right = _smart_table_sort_key(other.text())
        return left < right


class SelectAllSpinBox(QSpinBox):
    """Select the numeric editor contents whenever a user focuses or clicks it."""

    def __init__(self, parent=None):
        super().__init__(parent)
        self.lineEdit().installEventFilter(self)

    def _select_all_contents(self):
        editor = self.lineEdit()
        if editor is None:
            return
        text = editor.text()
        start = len(self.prefix())
        end = max(start, len(text) - len(self.suffix()))
        editor.setSelection(start, end - start)

    def eventFilter(self, watched, event):
        editor = self.lineEdit()
        if watched is editor and event.type() in (
            QEvent.FocusIn, QEvent.MouseButtonRelease,
        ):
            QTimer.singleShot(0, editor.selectAll)
        return super().eventFilter(watched, event)

    def focusInEvent(self, event):
        super().focusInEvent(event)
        QTimer.singleShot(0, self._select_all_contents)

    def mouseReleaseEvent(self, event):
        super().mouseReleaseEvent(event)
        QTimer.singleShot(0, self._select_all_contents)


class LoginDialog(QDialog):
    def __init__(self, db: DatabaseManager, parent=None):
        super().__init__(parent)
        self.db = db
        self.logged_employee = None
        self.require_password = bool(self.db.cfg.get("require_login_password", False))
        self.setWindowTitle("ورود با رمز عبور" if self.require_password else "انتخاب کاربر")
        self.setLayoutDirection(Qt.RightToLeft)
        self.setMinimumSize(430, 240)
        icon_path = resource_path("assets/daqiq_logo.png")
        if os.path.exists(icon_path):
            self.setWindowIcon(QIcon(icon_path))

        layout = QFormLayout(self)
        layout.setContentsMargins(18, 16, 18, 16)
        layout.setSpacing(10)
        self.cb_emp = SearchableComboBox()
        with self.db.get_connection() as conn:
            emps = conn.execute(
                "SELECT id, name, role, phone, is_active, permissions, password, created_at, updated_at FROM employees WHERE is_active=1 ORDER BY updated_at DESC, id DESC"
            ).fetchall()
            for employee in emps:
                self.cb_emp.addItem(
                    f"{employee['name']} ({employee['role']})", dict(employee)
                )

        self.ed_pass = QLineEdit()
        self.ed_pass.setEchoMode(QLineEdit.Password)
        self.ed_pass.setPlaceholderText("رمز عبور کاربر...")
        self.ed_pass.setClearButtonEnabled(True)

        self.chk_show_pass = QCheckBox("نمایش رمز عبور")
        self.chk_show_pass.toggled.connect(
            lambda checked: self.ed_pass.setEchoMode(QLineEdit.Normal if checked else QLineEdit.Password)
        )

        self.lbl_login_hint = QLabel(
            "کاربر دارای رمز باید رمز خود را وارد کند؛ حساب بدون رمز می‌تواند مستقیم وارد شود."
        )
        self.lbl_login_hint.setWordWrap(True)
        self.lbl_login_hint.setObjectName("settingsHint")

        btn_login = QPushButton("ورود")
        btn_login.setObjectName("btnSuccess")
        btn_login.setDefault(True)
        btn_login.clicked.connect(self._check_login)
        self.btn_login = btn_login

        layout.addRow("انتخاب کاربر:", self.cb_emp)
        layout.addRow("رمز عبور:", self.ed_pass)
        layout.addRow("", self.chk_show_pass)
        layout.addRow(self.lbl_login_hint)
        layout.addRow(btn_login)
        if self.require_password:
            self.lbl_login_hint.setText(
                "در حالت اجباری، همه کارکنان فعال باید رمز داشته باشند. حساب بدون رمز تا زمان تعریف رمز قابل ورود نیست."
            )
        self.is_dark_theme = apply_dialog_theme(self, db=self.db, parent=parent)

    def _check_login(self):
        employee = self.cb_emp.currentData()
        if not employee:
            QMessageBox.warning(self, "انتخاب کاربر", "ابتدا یک کاربر را انتخاب کنید.")
            return
        stored_hash = employee.get("password") or ""
        typed_password = normalize_digits(self.ed_pass.text())
        if self.require_password and not stored_hash:
            QMessageBox.warning(
                self,
                "رمز عبور تعریف نشده",
                "ورود این حساب به دلیل فعال بودن اجبار رمز ممکن نیست. مدیر باید ابتدا برای این کاربر رمز تعیین کند.",
            )
            return
        if stored_hash:
            if not typed_password or (
                hash_password(typed_password) != stored_hash and typed_password != stored_hash
            ):
                QMessageBox.warning(self, "خطا", "رمز عبور واردشده صحیح نیست.")
                return
        self.logged_employee = employee
        try:
            self.db.record_employee_login(employee["id"])
        except Exception:
            pass
        self.accept()


def _is_valid_sqlite_database_file(path):
    """Validate both SQLite integrity and the minimum accounting schema."""
    if not path or not os.path.isfile(path):
        return False
    if os.path.getsize(path) == 0:
        return False
    if DatabaseManager.is_database_file_encrypted(path):
        return True
    conn = None
    try:
        # Opening a verified existing file to inspect schema does not mutate it.
        conn = sqlite3.connect(os.path.abspath(path), timeout=5)
        conn.execute("PRAGMA busy_timeout=5000")
        result = conn.execute("PRAGMA quick_check").fetchone()
        if not result or result[0] != "ok":
            return False
        schema_version = conn.execute("PRAGMA user_version").fetchone()
        if not schema_version or int(schema_version[0]) != SCHEMA_VERSION:
            return False
        table_names = {
            row[0] for row in conn.execute(
                "SELECT name FROM sqlite_master WHERE type='table'"
            ).fetchall()
        }
        required_tables = {
            "settings", "employees", "suppliers", "products", "batches", "sales"
        }
        return required_tables.issubset(table_names)
    except (sqlite3.Error, OSError, ValueError):
        return False
    finally:
        if conn is not None:
            conn.close()


class DatabasePasswordDialog(QDialog):
    """Theme-synchronized Persian RTL database password dialog replacing raw QInputDialog."""

    def __init__(self, parent=None, prompt_text: str = "رمز عبور پایگاه داده را وارد کنید:", is_dark: Optional[bool] = None):
        super().__init__(parent)
        self.setWindowTitle("ورود به پایگاه داده")
        self.setLayoutDirection(Qt.RightToLeft)
        self.setMinimumWidth(420)
        icon_path = resource_path("assets/daqiq_logo.png")
        if os.path.exists(icon_path):
            self.setWindowIcon(QIcon(icon_path))

        layout = QVBoxLayout(self)
        layout.setContentsMargins(18, 16, 18, 16)
        layout.setSpacing(10)

        self.lbl_prompt = QLabel(prompt_text)
        self.lbl_prompt.setWordWrap(True)
        layout.addWidget(self.lbl_prompt)

        self.ed_password = QLineEdit()
        self.ed_password.setEchoMode(QLineEdit.Password)
        self.ed_password.setPlaceholderText("رمز عبور پایگاه داده...")
        self.ed_password.setClearButtonEnabled(True)
        layout.addWidget(self.ed_password)

        self.chk_show_password = QCheckBox("نمایش رمز عبور")
        self.chk_show_password.toggled.connect(
            lambda checked: self.ed_password.setEchoMode(QLineEdit.Normal if checked else QLineEdit.Password)
        )
        layout.addWidget(self.chk_show_password)

        btn_row = QHBoxLayout()
        btn_row.setSpacing(10)
        btn_row.addStretch(1)
        self.btn_ok = QPushButton("تأیید")
        self.btn_ok.setDefault(True)
        self.btn_ok.setCursor(Qt.PointingHandCursor)
        self.btn_ok.clicked.connect(self.accept)
        btn_row.addWidget(self.btn_ok)

        self.btn_cancel = QPushButton("انصراف")
        self.btn_cancel.setObjectName("btnSecondary")
        self.btn_cancel.setCursor(Qt.PointingHandCursor)
        self.btn_cancel.clicked.connect(self.reject)
        btn_row.addWidget(self.btn_cancel)
        btn_row.addStretch(1)
        layout.addLayout(btn_row)

        self.is_dark_theme = apply_dialog_theme(self, is_dark=is_dark, parent=parent)


def _prompt_database_password(parent=None, prompt_text="رمز عبور پایگاه داده را وارد کنید:") -> tuple:
    """Display a themed Persian RTL password dialog with 'تأیید' and 'انصراف' buttons."""
    dlg = DatabasePasswordDialog(parent=parent, prompt_text=prompt_text)
    ok = dlg.exec() == QDialog.Accepted
    return (dlg.ed_password.text() if ok else ""), ok


class DatetimeMigrationChoiceDialog(QDialog):
    """Confirmation dialog when display calendar, time format, or timezone changes."""
    APPLY_NEW_ONLY = 2
    CANCEL = 0

    def __init__(self, from_cal, to_cal, from_time, to_time, from_tz=None, to_tz=None, parent=None):
        super().__init__(parent)
        self.choice = self.CANCEL
        self.setWindowTitle("تغییر قالب تقویم، ساعت و موقعیت زمانی")
        self.setLayoutDirection(Qt.RightToLeft)
        self.setFixedSize(540, 280)
        self.setWindowModality(Qt.WindowModal)

        layout = QVBoxLayout(self)
        layout.setContentsMargins(20, 20, 20, 20)
        layout.setSpacing(14)

        from_cal_name = CALENDAR_NAMES_FA.get(from_cal, from_cal)
        to_cal_name = CALENDAR_NAMES_FA.get(to_cal, to_cal)
        from_time_name = TIME_FORMAT_NAMES_FA.get(from_time, from_time)
        to_time_name = TIME_FORMAT_NAMES_FA.get(to_time, to_time)
        tz_line = ""
        if from_tz and to_tz and from_tz != to_tz:
            tz_line = f"\n• موقعیت زمانی: از «{from_tz}» به «{to_tz}»"

        msg = (
            f"قالب نمایشی تقویم، ساعت یا موقعیت زمانی تغییر کرده است:\n"
            f"• تقویم: از «{from_cal_name}» به «{to_cal_name}»\n"
            f"• ساعت: از «{from_time_name}» به «{to_time_name}»{tz_line}\n\n"
            f"توجه: سوابق تاریخی در پایگاه داده به‌صورت استاندارد جهانی (UTC میلادی) "
            f"محفوظ می‌مانند و بازنویسی نمی‌شوند؛ این تغییر فقط نحوه نمایش و گزارش‌گیری را به‌روزرسانی می‌کند."
        )
        lbl = QLabel(msg)
        lbl.setWordWrap(True)
        lbl.setStyleSheet("font-size: 10pt; line-height: 1.6;")
        layout.addWidget(lbl)

        btn_layout = QHBoxLayout()
        btn_layout.setSpacing(10)

        btn_new_only = QPushButton("اعمال قالب نمایشی جدید")
        btn_new_only.setStyleSheet("background-color: #059669; color: white; font-weight: bold; padding: 8px 10px; border-radius: 6px;")
        btn_new_only.clicked.connect(self._choose_new)

        btn_cancel = QPushButton("انصراف")
        btn_cancel.setStyleSheet("background-color: #6b7280; color: white; font-weight: bold; padding: 8px 10px; border-radius: 6px;")
        btn_cancel.clicked.connect(self._choose_cancel)

        btn_layout.addWidget(btn_new_only)
        btn_layout.addWidget(btn_cancel)

        layout.addLayout(btn_layout)
        self.is_dark_theme = apply_dialog_theme(self, parent=parent)
        btn_new_only.setStyleSheet("background-color: #059669; color: white; font-weight: bold; padding: 8px 10px; border-radius: 6px;")
        btn_cancel.setStyleSheet("background-color: #6b7280; color: white; font-weight: bold; padding: 8px 10px; border-radius: 6px;")

    def _choose_new(self):
        self.choice = self.APPLY_NEW_ONLY
        self.accept()

    def _choose_cancel(self):
        self.choice = self.CANCEL
        self.reject()


class _InventoryColumnChecksProxy:
    """Compatibility adapter for tests/code accessing win.inventory_export_column_checks[key].isChecked()"""
    def __init__(self, win):
        self._win = win

    class _ItemProxy:
        def __init__(self, is_checked_fn, set_checked_fn):
            self._is_checked_fn = is_checked_fn
            self._set_checked_fn = set_checked_fn

        def isChecked(self):
            return self._is_checked_fn()

        def setChecked(self, val):
            self._set_checked_fn(val)

    def __getitem__(self, key):
        def _get():
            lst = getattr(self._win, "lst_inventory_export_columns", None)
            if not lst:
                return False
            for i in range(lst.count()):
                it = lst.item(i)
                if it.data(Qt.UserRole) == key:
                    return it.checkState() == Qt.Checked
            return False

        def _set(val):
            lst = getattr(self._win, "lst_inventory_export_columns", None)
            if not lst:
                return
            for i in range(lst.count()):
                it = lst.item(i)
                if it.data(Qt.UserRole) == key:
                    it.setCheckState(Qt.Checked if val else Qt.Unchecked)
                    break

        return self._ItemProxy(_get, _set)

    def __len__(self):
        lst = getattr(self._win, "lst_inventory_export_columns", None)
        return lst.count() if lst is not None else 0

    def __iter__(self):
        lst = getattr(self._win, "lst_inventory_export_columns", None)
        if lst:
            for i in range(lst.count()):
                it = lst.item(i)
                yield it.data(Qt.UserRole)

    def keys(self):
        return list(self)

    def values(self):
        return [self[k] for k in self]

    def items(self):
        lst = getattr(self._win, "lst_inventory_export_columns", None)
        res = []
        if lst:
            for i in range(lst.count()):
                it = lst.item(i)
                k = it.data(Qt.UserRole)
                res.append((k, self[k]))
        return res

    def __contains__(self, key):
        lst = getattr(self._win, "lst_inventory_export_columns", None)
        if not lst:
            return False
        for i in range(lst.count()):
            if lst.item(i).data(Qt.UserRole) == key:
                return True
        return False


class DatabaseBootstrapDialog(QDialog):
    """First-run wizard for creating a database file or connecting an existing one."""

    def __init__(self, default_path, parent=None, is_dark_theme: bool = False):
        super().__init__(parent)
        self.setWindowTitle("راه‌اندازی اولیه پایگاه داده")
        self.setLayoutDirection(Qt.RightToLeft)
        self.setMinimumWidth(580)
        self.selected_path = None
        self.is_dark_theme = is_dark_theme

        layout = QVBoxLayout(self)
        layout.setContentsMargins(18, 18, 18, 16)
        layout.setSpacing(12)

        header_row = QHBoxLayout()
        title = QLabel("برای شروع، پایگاه دادهٔ فروشگاه را انتخاب کنید")
        title.setStyleSheet("font-size: 15px; font-weight: bold;")
        header_row.addWidget(title, 1)

        self.btn_theme_toggle = QPushButton()
        self.btn_theme_toggle.setCursor(Qt.PointingHandCursor)
        self.btn_theme_toggle.clicked.connect(self._toggle_theme)
        header_row.addWidget(self.btn_theme_toggle)
        layout.addLayout(header_row)

        detail = QLabel(
            "می‌توانید یک پایگاه دادهٔ جدید بسازید یا فایل پایگاه دادهٔ قبلی فروشگاه را انتخاب کنید. "
            "مسیر پیشنهادی قابل تغییر است."
        )
        detail.setWordWrap(True)
        detail.setObjectName("settingsHint")
        layout.addWidget(detail)

        self.rb_create = QRadioButton("ساخت پایگاه دادهٔ جدید در مسیر زیر")
        self.rb_existing = QRadioButton("اتصال به پایگاه دادهٔ موجود")
        self.rb_create.setCursor(Qt.PointingHandCursor)
        self.rb_existing.setCursor(Qt.PointingHandCursor)
        self.rb_create.setChecked(True)
        layout.addWidget(self.rb_create)
        layout.addWidget(self.rb_existing)

        path_row = QHBoxLayout()
        self.ed_path = QLineEdit(default_path)
        self.ed_path.setClearButtonEnabled(True)
        self.ed_path.setToolTip("مسیر و نام فایل پایگاه داده با پسوند .db")
        self.btn_browse = QPushButton("انتخاب مسیر…")
        self.btn_browse.setCursor(Qt.PointingHandCursor)
        self.btn_browse.clicked.connect(self._browse)
        path_row.addWidget(self.ed_path, 1)
        path_row.addWidget(self.btn_browse)
        layout.addLayout(path_row)

        buttons = QDialogButtonBox(
            QDialogButtonBox.Ok | QDialogButtonBox.Cancel
        )
        buttons.button(QDialogButtonBox.Ok).setText("ادامه")
        buttons.button(QDialogButtonBox.Cancel).setText("انصراف")
        buttons.button(QDialogButtonBox.Ok).setCursor(Qt.PointingHandCursor)
        buttons.button(QDialogButtonBox.Cancel).setCursor(Qt.PointingHandCursor)
        buttons.setCenterButtons(True)
        buttons.accepted.connect(self._validate_and_accept)
        buttons.rejected.connect(self.reject)
        layout.addWidget(buttons)

        self._apply_theme()

    def _toggle_theme(self):
        self.is_dark_theme = not self.is_dark_theme
        try:
            cfg = load_app_config()
            cfg["theme"] = "dark" if self.is_dark_theme else "light"
            save_app_config(cfg)
        except Exception:
            pass
        self._apply_theme()

    def _apply_theme(self):
        self.setAttribute(Qt.WA_StyledBackground, True)
        self.setAutoFillBackground(True)
        self.setPalette(build_theme_palette(self.is_dark_theme))
        if self.is_dark_theme:
            self.setStyleSheet(
                "QDialog { background-color: #0b1220; color: #f8fafc; } "
                "QLabel { color: #f1f5f9; background: transparent; } "
                "QLabel#settingsHint { color: #cbd5e1; font-size: 12px; } "
                "QRadioButton { color: #e2e8f0; font-size: 12px; font-weight: 500; background: #111c30; border: 1.5px solid #334155; border-radius: 7px; padding: 7px 12px; spacing: 10px; } "
                "QRadioButton:hover { border-color: #3b82f6; background: #17253d; } "
                "QRadioButton:checked { background-color: #172554; color: #ffffff; font-weight: bold; border: 2px solid #38bdf8; } "
                "QRadioButton::indicator { width: 16px; height: 16px; border-radius: 8px; border: 2px solid #94a3b8; background: #0f172a; } "
                "QRadioButton::indicator:checked { border: 2px solid #7dd3fc; background-color: #0284c7; } "
                "QLineEdit { background-color: #17253d; color: #f8fafc; border: 1px solid #334155; padding: 6px; border-radius: 5px; } "
                "QPushButton { background-color: #1e293b; color: #f8fafc; border: 1px solid #475569; padding: 6px 14px; border-radius: 5px; font-weight: bold; } "
                "QPushButton:hover { background-color: #334155; border-color: #38bdf8; } "
            )
            self.btn_theme_toggle.setText("☀️ حالت روشن")
            self.btn_theme_toggle.setStyleSheet(
                "QPushButton { background-color: #1e293b; color: #f8fafc; border: 1px solid #475569; border-radius: 6px; padding: 5px 12px; font-weight: bold; } "
                "QPushButton:hover { background-color: #334155; }"
            )
        else:
            self.setStyleSheet(
                "QDialog { background-color: #f4f7fb; color: #0f172a; } "
                "QLabel { color: #0f172a; background: transparent; } "
                "QLabel#settingsHint { color: #475569; font-size: 12px; } "
                "QRadioButton { color: #0f172a; font-size: 12px; font-weight: 500; background: #ffffff; border: 1.5px solid #cbd5e1; border-radius: 7px; padding: 7px 12px; spacing: 10px; } "
                "QRadioButton:hover { border-color: #2563eb; background: #f8fafc; } "
                "QRadioButton:checked { background-color: #eff6ff; color: #1e3a8a; font-weight: bold; border: 2px solid #2563eb; } "
                "QRadioButton::indicator { width: 16px; height: 16px; border-radius: 8px; border: 2px solid #64748b; background: #ffffff; } "
                "QRadioButton::indicator:checked { border: 2px solid #1d4ed8; background-color: #2563eb; } "
                "QLineEdit { background-color: #ffffff; color: #0f172a; border: 1px solid #cbd5e1; padding: 6px; border-radius: 5px; } "
                "QPushButton { background-color: #f1f5f9; color: #0f172a; border: 1px solid #cbd5e1; padding: 6px 14px; border-radius: 5px; font-weight: bold; } "
                "QPushButton:hover { background-color: #e2e8f0; border-color: #2563eb; } "
            )
            self.btn_theme_toggle.setText("🌙 حالت تاریک")
            self.btn_theme_toggle.setStyleSheet(
                "QPushButton { background-color: #eff6ff; color: #1e3a8a; border: 1px solid #bfdbfe; border-radius: 6px; padding: 5px 12px; font-weight: bold; } "
                "QPushButton:hover { background-color: #dbeafe; }"
            )
        st = self.style()
        if st is not None:
            for w in [self] + self.findChildren(QWidget):
                try:
                    st.unpolish(w)
                    st.polish(w)
                    w.update()
                except Exception:
                    pass

    def _browse(self):
        current = self.ed_path.text().strip()
        if self.rb_existing.isChecked():
            path, _ = QFileDialog.getOpenFileName(
                self, "انتخاب پایگاه دادهٔ موجود", current, "پایگاه داده SQLite (*.db)"
            )
        else:
            path, _ = QFileDialog.getSaveFileName(
                self, "تعیین مسیر پایگاه دادهٔ جدید", current, "پایگاه داده SQLite (*.db)"
            )
        if path:
            self.ed_path.setText(path)

    def _validate_and_accept(self):
        raw_path = self.ed_path.text().strip().strip('"')
        if not raw_path:
            QMessageBox.warning(self, "مسیر لازم است", "مسیر فایل پایگاه داده را مشخص کنید.")
            return
        path = os.path.abspath(os.path.expanduser(raw_path))
        if not path.lower().endswith((".db", ".sqlite", ".sqlite3")):
            path += ".db"

        if self.rb_existing.isChecked():
            if not os.path.isfile(path):
                QMessageBox.warning(
                    self, "فایل پیدا نشد", "فایل پایگاه دادهٔ موجود در این مسیر پیدا نشد."
                )
                return
            if not _is_valid_sqlite_database_file(path):
                _live_ver = _load_app_version()
                QMessageBox.critical(
                    self,
                    "پایگاه دادهٔ نامعتبر",
                    f"فایل انتخاب‌شده سالم نیست یا با ساختار نسخه {_live_ver} سازگار نیست. "
                    f"مهاجرت خودکار پشتیبانی نمی‌شود؛ برای شروع، یک پایگاه دادهٔ نسخه {_live_ver} بسازید.",
                )
                return
        elif os.path.exists(path) and os.path.getsize(path) > 0:
            QMessageBox.warning(
                self, "فایل از قبل وجود دارد",
                "این فایل از قبل وجود دارد. برای استفاده از آن، گزینهٔ «اتصال به پایگاه دادهٔ موجود» را انتخاب کنید."
            )
            return

        self.selected_path = path
        self.accept()


def select_startup_database_path(parent=None):
    """Auto-connect only when an explicit app_config.json already exists."""
    has_explicit_config = app_config_has_database_selection()
    config = load_app_config()
    configured_value = str(config.get("db_path") or "").strip()
    configured_path = (
        os.path.abspath(os.path.expanduser(configured_value))
        if configured_value else ""
    )

    # Without the user-created configuration file, even a valid database in the
    # default Documents folder must be offered through the initial setup dialog.
    if has_explicit_config:
        candidates = ([configured_path] if configured_path else [])
        candidates.extend(
            os.path.abspath(os.path.expanduser(path))
            for path in config.get("recent_databases", [])
            if path
        )
        existing_path = next(
            (
                path for path in dict.fromkeys(candidates)
                if _is_valid_sqlite_database_file(path)
            ),
            None,
        )
        if existing_path:
            config["db_path"] = existing_path
            recent = [
                os.path.abspath(path) for path in config.get("recent_databases", [])
                if path and os.path.abspath(path) != existing_path
            ]
            config["recent_databases"] = [existing_path] + recent
            save_app_config(config)
            return existing_path

    default_path = configured_path or resolve_new_database_filename()
    if os.path.isfile(default_path) and not _is_valid_sqlite_database_file(default_path):
        base_dir = os.path.dirname(default_path) or os.path.dirname(get_default_database_path())
        if os.path.isfile(base_dir):
            base_dir = os.path.dirname(base_dir)
        default_path = resolve_new_database_filename(base_dir)

    is_dark = (config.get("theme", "light") == "dark")
    if is_dark:
        dialog = DatabaseBootstrapDialog(default_path, parent, is_dark_theme=True)
    else:
        dialog = DatabaseBootstrapDialog(default_path, parent)
    if _is_valid_sqlite_database_file(default_path):
        dialog.rb_existing.setChecked(True)
    if dialog.exec() != QDialog.Accepted or not dialog.selected_path:
        return None

    chosen_path = os.path.abspath(dialog.selected_path)
    if dialog.rb_create.isChecked() or not os.path.isfile(chosen_path):
        created_db = create_and_initialize_database(chosen_path)
        try:
            created_db.close()
        except Exception:
            pass
    # Reload app_config so any Light/Dark toggle performed inside DatabaseBootstrapDialog is preserved.
    config = load_app_config()
    config["db_path"] = chosen_path
    recent = [
        os.path.abspath(path) for path in config.get("recent_databases", [])
        if path and os.path.normcase(os.path.abspath(path)) != os.path.normcase(chosen_path)
        and os.path.isfile(path)
    ]
    config["recent_databases"] = [chosen_path] + recent
    save_app_config(config)
    return chosen_path


def _resolve_startup_employee(db, parent=None):
    """Select a user at startup whenever there are multiple accounts or any account requires a password."""
    with db.get_connection() as conn:
        employees = conn.execute(
            "SELECT id, name, role, phone, is_active, permissions, password, created_at, updated_at FROM employees WHERE is_active=1 ORDER BY updated_at DESC, id DESC"
        ).fetchall()
    if not employees:
        return None, True

    require_password = bool(db.cfg.get("require_login_password", False))
    has_password_account = any(bool(employee["password"]) for employee in employees)
    must_show_dialog = require_password or len(employees) > 1 or has_password_account
    if not must_show_dialog:
        emp = dict(employees[0])
        try:
            db.record_employee_login(emp["id"])
        except Exception:
            pass
        return emp, True

    dialog = LoginDialog(db, parent)
    if dialog.exec() != QDialog.Accepted or not dialog.logged_employee:
        return None, False
    return dialog.logged_employee, True



class MainWindow(QMainWindow):
    def __init__(
        self,
        db: DatabaseManager,
        active_employee=None,
        license_service: Optional[LicenseService] = None,
    ):
        super().__init__()
        self.db = db
        self.active_employee = active_employee
        if license_service is not None:
            self.license_service = license_service
        elif "PYTEST_CURRENT_TEST" in os.environ:
            self.license_service = None
        else:
            self.license_service = LicenseService(app_version=APP_VERSION)
        if self.license_service is not None and getattr(self.license_service, "store_name_provider", None) is None:
            self.license_service.store_name_provider = lambda: (
                (self.db.get_setting("shop_name", "") or "").strip()
                if getattr(self, "db", None) is not None else ""
            )
        if self.active_employee and isinstance(self.active_employee, dict) and self.active_employee.get("id"):
            try:
                self.db.record_employee_login(self.active_employee["id"])
            except Exception:
                pass
        icon_path = resource_path("assets/daqiq_logo.png")
        if os.path.exists(icon_path):
            self.setWindowIcon(QIcon(icon_path))
        initial_shop_name = (self.db.get_setting("shop_name", "فروشگاه من") or "فروشگاه من").strip()
        self.setWindowTitle(_window_title(initial_shop_name))
        self.setLayoutDirection(Qt.RightToLeft)
        self.setWindowFlags(
            Qt.Window
            | Qt.WindowMinimizeButtonHint
            | Qt.WindowMaximizeButtonHint
            | Qt.WindowCloseButtonHint
        )
        self.resize(1180, 740)
        self.setMinimumSize(860, 540)
        self._tables_auto_fit = False
        self._table_default_widths = {}
        self._table_default_stretch = {}
        self._table_search_fields = {}
        self._table_print_buttons = {}
        self._dashboard_card_styles = []
        self.catalog_config = self._effective_product_catalog_config()
        from utils.app_services import ApplicationServices
        self.app_services = ApplicationServices(self.db)
        self._catalog_settings_state = CatalogSettingsState()
        self._settings_snapshot = None
        self._staged_db_password_action = None
        self._staged_db_startup_prompt = None

        self._apply_styles()
        self._build_ui()
        self._style_top_bar()
        self._install_tab_lock_filter()
        self._apply_global_rtl_alignment()
        apply_interactive_cursors(self)
        app = QApplication.instance()
        if (
            app is not None
            and not getattr(app, "_daqiq_msg_polisher", None)
            and not getattr(app, "_accounting_message_box_polisher", None)
        ):
            polisher = _MessageBoxPolisher(app)
            app.installEventFilter(polisher)
            app._accounting_message_box_polisher = polisher
        self.tabs.currentChanged.connect(self._on_main_tab_changed)
        saved_lang = str(self.db.get_setting("language", "fa") or "fa").strip().lower()
        set_active_language("en" if saved_lang == "en" else "fa")
        self._setup_timers()
        self.refresh_all_data()
        self._sync_date_widgets_calendar()
        self._apply_employee_permissions(select_first_unlocked=True)
        self._sync_all_default_operators()
        if saved_lang == "en":
            apply_language_to_widget_tree(self, "en")

    @property
    def is_dark_theme(self) -> bool:
        return bool(getattr(self, "db", None) and self.db.cfg.get("theme") == "dark")

    def _select_default_operator(self, combo: QComboBox):
        if combo is None or not hasattr(self, "active_employee") or not self.active_employee:
            return
        active_id = self.active_employee.get("id")
        active_name = (self.active_employee.get("name") or "").strip()
        if active_id is not None:
            idx = combo.findData(active_id)
            if idx != -1:
                combo.setCurrentIndex(idx)
                return
        if active_name:
            idx = combo.findText(active_name)
            if idx != -1:
                combo.setCurrentIndex(idx)
                return

    def _sync_all_default_operators(self):
        for cb in (
            getattr(self, "cb_batch_buyer", None),
            getattr(self, "cb_sale_seller", None),
            getattr(self, "cb_pf_seller", None),
            getattr(self, "cb_srv_seller", None),
            getattr(self, "cb_upg_tech", None),
        ):
            if cb is not None:
                self._select_default_operator(cb)

    def closeEvent(self, event):
        try:
            for pop_dlg in list(getattr(self, "_cart_popups", {}).values()):
                try:
                    if qt_is_valid(pop_dlg):
                        pop_dlg.close()
                except RuntimeError:
                    pass
            for timer_attr in (
                "backup_timer", "clock_timer", "_license_timer",
                "_sync_timer", "_prod_search_timer", "_rep_search_timer",
            ):
                t = getattr(self, timer_attr, None)
                if qt_is_valid(t) and t.isActive():
                    t.stop()
            if hasattr(self, "db") and self.db:
                with self.db.get_connection() as conn:
                    conn.commit()
                    try:
                        conn.execute("PRAGMA wal_checkpoint(TRUNCATE)")
                    except Exception:
                        pass
        except Exception:
            pass
        super().closeEvent(event)

    def _apply_global_rtl_alignment(self):
        """Use compact right-anchored captions throughout the RTL interface."""
        for group_box in self.findChildren(QGroupBox):
            group_box.setAlignment(Qt.AlignRight)
        for label in self.findChildren(QLabel):
            if label.text().strip() == "/" or label.objectName() == "appVersion":
                continue
            if label.objectName() == "activeDbPath":
                label.setLayoutDirection(Qt.LeftToRight)
                label.setAlignment(Qt.AlignLeft | Qt.AlignVCenter)
            else:
                label.setAlignment(Qt.AlignRight | Qt.AlignVCenter)
                label.setLayoutDirection(Qt.RightToLeft)
            if label.objectName() not in {
                "reportSummary", "saleSummary", "settingsHint", "activeDbPath",
                "activeUser",
            }:
                label.setSizePolicy(QSizePolicy.Maximum, QSizePolicy.Preferred)

    def get_active_calendar(self) -> str:
        return self.db.get_setting("calendar_format", "jalali") or "jalali"

    def get_active_time_format(self) -> str:
        return self.db.get_setting("time_format", "24h") or "24h"

    def get_active_timezone(self) -> str:
        return self.db.get_setting("timezone", datetime_format.DEFAULT_TIMEZONE) or datetime_format.DEFAULT_TIMEZONE

    def get_today_date_str(self) -> str:
        return datetime_format.get_today_date(self.get_active_calendar(), tz_name=self.get_active_timezone())

    def get_now_time_str(self) -> str:
        return datetime_format.get_now_time(self.get_active_time_format(), tz_name=self.get_active_timezone())

    def get_now_datetime_str(self) -> str:
        return datetime_format.get_now_datetime(
            self.get_active_calendar(),
            self.get_active_time_format(),
            tz_name=self.get_active_timezone(),
        )

    def _sync_date_widgets_calendar(self):
        cal = self.get_active_calendar()
        for attr in (
            "dt_batch_date",
            "dt_sale_date",
            "dt_war_start",
            "dt_war_end",
            "dt_upg_date",
            "dt_rep_from",
            "dt_rep_to",
            "dt_inst_pay_date",
            "dt_sup_inst_pay_date",
            "dt_chart_from",
            "dt_chart_to",
            "dt_emp_perf_from",
            "dt_emp_perf_to",
        ):
            widget = getattr(self, attr, None)
            if widget is not None and hasattr(widget, "set_calendar_format"):
                widget.set_calendar_format(cal, convert_existing=False)

    def _switch_active_employee(self):
        with self.db.get_connection() as conn:
            active_count = conn.execute(
                "SELECT COUNT(*) FROM employees WHERE is_active=1"
            ).fetchone()[0]
        if not active_count:
            QMessageBox.information(
                self, "کاربری ثبت نشده", "برای این پایگاه داده هنوز کاربر فعالی ثبت نشده است."
            )
            return
        dialog = LoginDialog(self.db, self)
        if dialog.exec() == QDialog.Accepted and dialog.logged_employee:
            self.active_employee = dialog.logged_employee
            self._update_active_user_badge()
            self._apply_employee_permissions()
            self.refresh_all_data()
            self._sync_all_default_operators()

    @staticmethod
    def _default_access_scope(policy):
        policy = str(policy or "")
        mode = "all" if "دسترسی کامل" in policy or "مدیر ارشد" in policy else "self"
        return {"mode": mode, "access_levels": [], "user_ids": []}

    def _load_access_scope(self, name, policy="", fallback=None):
        fallback = fallback if isinstance(fallback, dict) else {}
        default_scope = self._default_access_scope(policy)
        with self.db.get_connection() as conn:
            row = conn.execute(
                "SELECT mode FROM access_level_data_scopes WHERE access_level_name=?",
                (name,),
            ).fetchone()
            if row:
                mode = row["mode"]
                role_names = [
                    item["selected_access_level_name"]
                    for item in conn.execute(
                        "SELECT selected_access_level_name FROM access_level_scope_levels "
                        "WHERE access_level_name=? ORDER BY selected_access_level_name",
                        (name,),
                    ).fetchall()
                ]
                user_ids = [
                    int(item["employee_id"])
                    for item in conn.execute(
                        "SELECT employee_id FROM access_level_scope_users "
                        "WHERE access_level_name=? ORDER BY employee_id",
                        (name,),
                    ).fetchall()
                ]
            else:
                mode = fallback.get("mode", default_scope["mode"])
                role_names = fallback.get("access_levels", [])
                user_ids = fallback.get("user_ids", [])
        if mode not in {"all", "self", "access_levels", "users"}:
            mode = default_scope["mode"]
        return {
            "mode": mode,
            "access_levels": list(dict.fromkeys(
                str(value).strip() for value in role_names
                if value is not None and str(value).strip()
            )),
            "user_ids": list(dict.fromkeys(
                int(value) for value in user_ids
                if str(value).strip().lstrip("-").isdigit() and int(value) > 0
            )),
        }

    def _get_access_levels(self):
        draft = getattr(self, "_access_levels_draft", None)
        if isinstance(draft, list) and draft:
            return copy.deepcopy(draft)
        raw = self.db.get_setting("access_levels", "")
        try:
            saved = json.loads(raw) if raw else None
        except (TypeError, ValueError, json.JSONDecodeError):
            saved = None
        if not isinstance(saved, list):
            saved = copy.deepcopy(DEFAULT_ACCESS_LEVELS)
        allowed_policies = {item["policy"] for item in DEFAULT_ACCESS_LEVELS}
        result, seen = [], set()
        for item in saved:
            if not isinstance(item, dict):
                continue
            name = str(item.get("name") or "").strip()
            policy = str(item.get("policy") or "").strip()
            key = normalize_catalog_label(name)
            if not name or policy not in allowed_policies or not key or key in seen:
                continue
            raw_permissions = item.get("permissions")
            permissions = (
                [p for p in raw_permissions if p in ALL_PERMISSION_KEYS]
                if isinstance(raw_permissions, list)
                else list(ROLE_PERMISSION_PRESETS.get(policy, []))
            )
            result.append({
                "name": name,
                "policy": policy,
                "permissions": list(dict.fromkeys(permissions)),
                "data_scope": self._load_access_scope(
                    name, policy, item.get("data_scope")
                ),
            })
            seen.add(key)
        if result:
            return result
        return [
            {
                **copy.deepcopy(level),
                "permissions": list(ROLE_PERMISSION_PRESETS.get(level["policy"], [])),
                "data_scope": self._load_access_scope(level["name"], level["policy"]),
            }
            for level in DEFAULT_ACCESS_LEVELS
        ]

    def _visible_employee_ids(self):
        if not self.active_employee:
            return None
        access_name = str(self.active_employee.get("permissions") or "").strip()
        level = next(
            (item for item in self._get_access_levels() if item["name"] == access_name),
            None,
        )
        if level is None:
            return None if self._is_full_admin() else {int(self.active_employee["id"])}
        scope = level.get("data_scope") or self._default_access_scope(level["policy"])
        mode = scope.get("mode", "self")
        if mode == "all":
            return None
        if mode == "self":
            return {int(self.active_employee["id"])}
        if mode == "users":
            return {int(value) for value in scope.get("user_ids", [])}
        names = list(dict.fromkeys(scope.get("access_levels", [])))
        if not names:
            return set()
        marks = ",".join("?" for _ in names)
        with self.db.get_connection() as conn:
            rows = conn.execute(
                f"SELECT id FROM employees WHERE permissions IN ({marks})", tuple(names)
            ).fetchall()
        return {int(row["id"]) for row in rows}

    def _employee_scope_filter(self, *columns):
        employee_ids = self._visible_employee_ids()
        if employee_ids is None:
            return None, ()
        if not employee_ids:
            return "0=1", ()
        ids = tuple(sorted(employee_ids))
        marks = ",".join("?" for _ in ids)
        return "(" + " OR ".join(f"{column} IN ({marks})" for column in columns) + ")", ids * len(columns)

    def _execute_scoped_query(self, conn, query, *columns, parameters=()):
        """Add an employee-visibility predicate to the outer SELECT statement."""
        predicate, scope_params = self._employee_scope_filter(*columns)
        if predicate is None:
            return conn.execute(query, parameters)

        upper = query.upper()
        cuts = [
            upper.find(marker)
            for marker in (" GROUP BY ", " ORDER BY ", " LIMIT ")
        ]
        cuts = [position for position in cuts if position >= 0]
        cut = min(cuts) if cuts else len(query)
        head, tail = query[:cut], query[cut:]

        # Ignore WHERE keywords in nested SELECT expressions.
        depth = 0
        quote = None
        where_position = None
        index = 0
        while index < len(head):
            char = head[index]
            if quote:
                if char == quote:
                    if index + 1 < len(head) and head[index + 1] == quote:
                        index += 1
                    else:
                        quote = None
            elif char in ("'", '"', "`"):
                quote = char
            elif char == "(":
                depth += 1
            elif char == ")":
                depth = max(0, depth - 1)
            elif depth == 0 and head[index:index + 6].upper() == " WHERE":
                where_position = index
                break
            index += 1

        if where_position is None:
            scoped_head = head.rstrip() + " WHERE " + predicate
        else:
            prefix = head[:where_position]
            existing_conditions = head[where_position + 6:].strip()
            scoped_head = (
                prefix + " WHERE (" + existing_conditions + ") AND " + predicate
            )

        return conn.execute(
            scoped_head + tail,
            tuple(parameters) + tuple(scope_params),
        )

    def _permission_policy(self, permission_name):
        for level in self._get_access_levels():
            if level["name"] == permission_name:
                return level["policy"]
        return permission_name or ""

    def _permission_grants(self, permission_name=None):
        """Return the explicitly assigned capability keys for an access level."""
        target = permission_name
        if target is None and self.active_employee:
            target = self.active_employee.get("permissions")
        def _with_proforma_compat(raw_perms: list) -> set:
            grants = set(raw_perms or [])
            if not any(k.startswith("proforma.") for k in grants):
                for act in ("view", "create", "edit", "delete"):
                    if f"sales.{act}" in grants:
                        grants.add(f"proforma.{act}")
            return grants
        for level in self._get_access_levels():
            if level["name"] == target:
                return _with_proforma_compat(level.get("permissions") or [])
        for level in self._get_access_levels():
            if level["policy"] == target:
                return _with_proforma_compat(level.get("permissions") or [])
        if str(target or "").strip() in ("all", "دسترسی کامل"):
            return set(ALL_PERMISSION_KEYS)
        return set()

    def _refresh_employee_permission_combo(self):
        if not hasattr(self, "cb_emp_perm"):
            return
        current = self.cb_emp_perm.currentText()
        self.cb_emp_perm.blockSignals(True)
        self.cb_emp_perm.clear()
        for level in self._get_access_levels():
            self.cb_emp_perm.addItem(level["name"], level["name"])
        index = self.cb_emp_perm.findText(current)
        self.cb_emp_perm.setCurrentIndex(index if index >= 0 else 0)
        self.cb_emp_perm.blockSignals(False)

    def _refresh_access_level_settings_combo(self):
        if not hasattr(self, "cb_cfg_access_level"):
            return
        current = self.cb_cfg_access_level.currentData()
        self.cb_cfg_access_level.blockSignals(True)
        self.cb_cfg_access_level.clear()
        for level in self._get_access_levels():
            self.cb_cfg_access_level.addItem(level["name"], level["name"])
        index = self.cb_cfg_access_level.findData(current)
        self.cb_cfg_access_level.setCurrentIndex(
            index if index >= 0 else (0 if self.cb_cfg_access_level.count() else -1)
        )
        self.cb_cfg_access_level.blockSignals(False)
        self._on_access_level_selected()

    def _persist_access_levels(self, levels, *, commit: bool = False):
        normalized = []
        for source in levels:
            level = dict(source)
            level["data_scope"] = level.get("data_scope") or self._default_access_scope(
                level.get("policy")
            )
            normalized.append(level)
        self._access_levels_draft = copy.deepcopy(normalized)
        if not commit:
            self._refresh_access_level_settings_combo()
            self._refresh_employee_permission_combo()
            self._apply_employee_permissions()
            return

        with self.db.get_connection() as conn:
            conn.execute(
                "INSERT OR REPLACE INTO settings (key, value) VALUES (?, ?)",
                ("access_levels", json.dumps(normalized, ensure_ascii=False)),
            )
            role_names = [level["name"] for level in normalized]
            employee_ids = {
                int(row["id"]) for row in conn.execute("SELECT id FROM employees").fetchall()
            }
            for level in normalized:
                scope = level["data_scope"]
                mode = scope.get("mode", "self")
                if mode not in {"all", "self", "access_levels", "users"}:
                    mode = self._default_access_scope(level.get("policy"))["mode"]
                conn.execute(
                    "INSERT OR REPLACE INTO access_level_data_scopes(access_level_name, mode) "
                    "VALUES (?, ?)",
                    (level["name"], mode),
                )
                conn.execute(
                    "DELETE FROM access_level_scope_levels WHERE access_level_name=?",
                    (level["name"],),
                )
                conn.execute(
                    "DELETE FROM access_level_scope_users WHERE access_level_name=?",
                    (level["name"],),
                )
                conn.executemany(
                    "INSERT OR IGNORE INTO access_level_scope_levels "
                    "(access_level_name, selected_access_level_name) VALUES (?, ?)",
                    [
                        (level["name"], name)
                        for name in scope.get("access_levels", [])
                        if name != level["name"]
                    ],
                )
                conn.executemany(
                    "INSERT OR IGNORE INTO access_level_scope_users "
                    "(access_level_name, employee_id) VALUES (?, ?)",
                    [
                        (level["name"], int(user_id))
                        for user_id in scope.get("user_ids", [])
                        if int(user_id) in employee_ids
                    ],
                )
            if role_names:
                marks = ",".join("?" for _ in role_names)
                conn.execute(
                    f"DELETE FROM access_level_data_scopes "
                    f"WHERE access_level_name NOT IN ({marks})",
                    tuple(role_names),
                )
            else:
                conn.execute("DELETE FROM access_level_data_scopes")
            conn.commit()

        self._refresh_access_level_settings_combo()
        self._refresh_employee_permission_combo()
        if hasattr(self, "tbl_employees"):
            self._refresh_employees_table()
        self._apply_employee_permissions()

    def _on_access_level_selected(self, *_):
        if not hasattr(self, "ed_cfg_access_level"):
            return
        name = self.cb_cfg_access_level.currentData()
        level = next((item for item in self._get_access_levels() if item["name"] == name), None)
        self.ed_cfg_access_level.setText(level["name"] if level else "")
        if not level:
            return
        index = self.cb_cfg_access_policy.findData(level["policy"])
        self.cb_cfg_access_policy.blockSignals(True)
        self.cb_cfg_access_policy.setCurrentIndex(index if index >= 0 else 0)
        self.cb_cfg_access_policy.blockSignals(False)
        grants = set(level.get("permissions") or [])
        for key, checkbox in self.access_permission_checks.items():
            checkbox.setChecked(key in grants)
        scope = level.get("data_scope") or self._default_access_scope(level["policy"])
        index = self.cb_cfg_data_scope_mode.findData(scope["mode"])
        self.cb_cfg_data_scope_mode.setCurrentIndex(index if index >= 0 else 0)
        self._refresh_access_scope_choices(level["name"], scope)

    def _on_permission_preset_changed(self, *_):
        policy = self.cb_cfg_access_policy.currentData()
        grants = set(ROLE_PERMISSION_PRESETS.get(policy, []))
        for key, checkbox in self.access_permission_checks.items():
            checkbox.setChecked(key in grants)

    def _refresh_access_scope_choices(self, current_level_name, scope):
        checked_levels = set(scope.get("access_levels", []))
        self.lst_cfg_scope_levels.clear()
        for level in self._get_access_levels():
            if level["name"] == current_level_name:
                continue
            item = QListWidgetItem(level["name"])
            item.setFlags(item.flags() | Qt.ItemIsUserCheckable)
            item.setCheckState(
                Qt.Checked if level["name"] in checked_levels else Qt.Unchecked
            )
            self.lst_cfg_scope_levels.addItem(item)

        checked_users = {int(value) for value in scope.get("user_ids", [])}
        self.lst_cfg_scope_users.clear()
        with self.db.get_connection() as conn:
            employees = conn.execute(
                "SELECT id, name, role, permissions FROM employees ORDER BY name COLLATE NOCASE, id"
            ).fetchall()
        for employee in employees:
            employee_id = int(employee["id"])
            item = QListWidgetItem(
                f"{employee['name']} — {employee['role']} ({employee['permissions']})"
            )
            item.setData(Qt.UserRole, employee_id)
            item.setFlags(item.flags() | Qt.ItemIsUserCheckable)
            item.setCheckState(
                Qt.Checked if employee_id in checked_users else Qt.Unchecked
            )
            self.lst_cfg_scope_users.addItem(item)
        self._on_data_scope_mode_changed()

    def _on_data_scope_mode_changed(self, *_):
        mode = self.cb_cfg_data_scope_mode.currentData()
        self.scope_levels_container.setVisible(mode == "access_levels")
        self.scope_users_container.setVisible(mode == "users")

    def _collect_access_scope(self):
        return {
            "mode": self.cb_cfg_data_scope_mode.currentData() or "self",
            "access_levels": [
                self.lst_cfg_scope_levels.item(i).text()
                for i in range(self.lst_cfg_scope_levels.count())
                if self.lst_cfg_scope_levels.item(i).checkState() == Qt.Checked
            ],
            "user_ids": [
                int(self.lst_cfg_scope_users.item(i).data(Qt.UserRole))
                for i in range(self.lst_cfg_scope_users.count())
                if self.lst_cfg_scope_users.item(i).checkState() == Qt.Checked
            ],
        }

    def _collect_access_permissions(self):
        return [
            key for key, checkbox in self.access_permission_checks.items()
            if checkbox.isChecked()
        ]

    def _add_access_level(self):
        name = self.ed_cfg_access_level.text().strip()
        policy = self.cb_cfg_access_policy.currentData()
        levels = self._get_access_levels()
        if not name:
            QMessageBox.warning(self, "نام سطح دسترسی", "نام سطح دسترسی را وارد کنید.")
            return
        if any(normalize_catalog_label(item["name"]) == normalize_catalog_label(name) for item in levels):
            QMessageBox.warning(self, "نام تکراری", "این سطح دسترسی از قبل ثبت شده است.")
            return
        levels.append({
            "name": name,
            "policy": policy,
            "permissions": self._collect_access_permissions(),
            "data_scope": self._collect_access_scope(),
        })
        self._persist_access_levels(levels)
        self.ed_cfg_access_level.clear()

    def _update_access_level(self):
        old_name = self.cb_cfg_access_level.currentData()
        new_name = self.ed_cfg_access_level.text().strip()
        new_policy = self.cb_cfg_access_policy.currentData()
        if not old_name or not new_name:
            return
        levels = self._get_access_levels()
        if any(
            item["name"] != old_name
            and normalize_catalog_label(item["name"]) == normalize_catalog_label(new_name)
            for item in levels
        ):
            QMessageBox.warning(self, "نام تکراری", "این سطح دسترسی از قبل ثبت شده است.")
            return
        with self.db.get_connection() as conn:
            assigned = conn.execute(
                "SELECT COUNT(*) FROM employees WHERE permissions=?", (old_name,)
            ).fetchone()[0]
        if assigned and not _ask_yes_no(
            self, "ویرایش سطح دسترسی",
            f"این سطح دسترسی به {assigned} کاربر اختصاص داده شده است. تغییر آن برای همهٔ این کاربران اعمال شود؟",
        ):
            return
        for item in levels:
            if item["name"] == old_name:
                item.update({
                    "name": new_name,
                    "policy": new_policy,
                    "permissions": self._collect_access_permissions(),
                    "data_scope": self._collect_access_scope(),
                })
                break
        for item in levels:
            scope = item.get("data_scope") or {}
            scope["access_levels"] = [
                new_name if value == old_name else value
                for value in scope.get("access_levels", [])
            ]
            item["data_scope"] = scope
        if assigned:
            pending = getattr(self, "_pending_access_level_emp_renames", None)
            if pending is None:
                pending = []
                self._pending_access_level_emp_renames = pending
            pending.append((old_name, new_name))
        if self.active_employee and self.active_employee.get("permissions") == old_name:
            self.active_employee["permissions"] = new_name
        self._persist_access_levels(levels)

    def _delete_access_level(self):
        old_name = self.cb_cfg_access_level.currentData()
        if not old_name:
            return
        levels = self._get_access_levels()
        if len(levels) <= 1:
            QMessageBox.warning(self, "آخرین سطح دسترسی", "حداقل یک سطح دسترسی باید باقی بماند.")
            return
        fallback = next(
            (item["name"] for item in levels
             if item["policy"] == "فروش و خدمات (گزارش محدود به عملکرد خود)" and item["name"] != old_name),
            None,
        )
        if fallback is None:
            fallback = next(item["name"] for item in levels if item["name"] != old_name)
        with self.db.get_connection() as conn:
            assigned = conn.execute(
                "SELECT COUNT(*) FROM employees WHERE permissions=?", (old_name,)
            ).fetchone()[0]
        message = (
            f"این سطح دسترسی به {assigned} کاربر اختصاص داده شده است. "
            f"پس از حذف، دسترسی آن کاربران به «{fallback}» تغییر می‌کند. ادامه می‌دهید؟"
            if assigned else "این سطح دسترسی حذف شود؟"
        )
        if not _ask_yes_no(self, "حذف سطح دسترسی", message):
            return
        if assigned:
            pending = getattr(self, "_pending_access_level_emp_renames", None)
            if pending is None:
                pending = []
                self._pending_access_level_emp_renames = pending
            pending.append((old_name, fallback))
        if self.active_employee and self.active_employee.get("permissions") == old_name:
            self.active_employee["permissions"] = fallback
        remaining = [item for item in levels if item["name"] != old_name]
        for item in remaining:
            scope = item.get("data_scope") or {}
            scope["access_levels"] = [
                fallback if value == old_name else value
                for value in scope.get("access_levels", [])
            ]
            item["data_scope"] = scope
        self._persist_access_levels(remaining)

    def _is_scoped_access(self):
        """Whether the active user's record visibility is narrower than global."""
        return self._visible_employee_ids() is not None

    def _is_full_admin(self):
        if not self.active_employee:
            return True
        permission = self._permission_policy(
            self.active_employee.get("permissions") or ""
        )
        return "دسترسی کامل" in permission or permission == "all"

    def _update_active_user_badge(self):
        employee_name = self.active_employee["name"] if self.active_employee else "مدیر سیستم"
        employee_role = self.active_employee["role"] if self.active_employee else "دسترسی کامل"
        self.lbl_active_user.setText(f"👤 کاربر: {employee_name}")
        self.lbl_active_user.setToolTip(
            f"کاربر فعال: {employee_name}\nنقش و سطح شغلی: {employee_role}"
        )

    def _refresh_visual_layout(self):
        """Recalculate Qt layouts immediately after global style or column-size changes."""
        root = self.centralWidget()
        if root is not None:
            for widget in [root, *root.findChildren(QWidget)]:
                layout = widget.layout()
                if layout is not None:
                    layout.invalidate()
                    layout.activate()
                widget.updateGeometry()
        self.updateGeometry()
        self.update()
        QApplication.processEvents()

    def _measure_table_columns(self, table):
        """Measure every visible header and every cell, then return content-fit widths."""
        header = table.horizontalHeader()
        widths = []
        for column in range(table.columnCount()):
            header_item = table.horizontalHeaderItem(column)
            header_text = header_item.text() if header_item else ""
            header_font = header_item.font() if header_item else header.font()
            max_width = QFontMetrics(header_font).horizontalAdvance(header_text)

            for row in range(table.rowCount()):
                item = table.item(row, column)
                if item is not None:
                    metrics = QFontMetrics(item.font() if item.font().family() else table.font())
                    for line in item.text().splitlines() or [""]:
                        max_width = max(max_width, metrics.horizontalAdvance(line))
                    if not item.icon().isNull():
                        max_width += item.iconSize().width() + 6

                cell_widget = table.cellWidget(row, column)
                if cell_widget is not None:
                    max_width = max(max_width, cell_widget.sizeHint().width())

            widths.append(max(42, max_width + 28))
        return widths

    def _apply_content_fit_to_table(self, table):
        header = table.horizontalHeader()
        header.setStretchLastSection(False)
        header.setResizeContentsPrecision(-1)
        header.setSectionResizeMode(QHeaderView.Interactive)
        for column, width in enumerate(self._measure_table_columns(table)):
            table.setColumnWidth(column, width)

    def _reapply_auto_table_widths(self):
        for table in self.findChildren(QTableWidget):
            if not qt_is_valid(table):
                continue
            self._apply_content_fit_to_table(table)
        self._refresh_visual_layout()

    def _toggle_theme(self):
        self.db.cfg["theme"] = "dark" if self.db.cfg.get("theme", "light") != "dark" else "light"
        save_app_config(self.db.cfg)
        self.setUpdatesEnabled(False)
        try:
            self._apply_styles()
            self._style_top_bar()
            is_dark = self.db.cfg["theme"] == "dark"
            self.btn_theme.setText("☀️ حالت روشن" if is_dark else "🌙 حالت تاریک")
            self.btn_theme.setToolTip(
                "تغییر به پوسته روشن برنامه" if is_dark else "تغییر به پوسته تاریک برنامه"
            )
            self._update_license_banner()
        finally:
            self.setUpdatesEnabled(True)
        self._refresh_dashboard_card_styles()
        for pop_dlg in list(getattr(self, "_cart_popups", {}).values()):
            try:
                if _qt_is_valid(pop_dlg) and pop_dlg.isVisible():
                    apply_dialog_theme(pop_dlg, parent=self)
            except RuntimeError:
                pass
        self._refresh_visual_layout()

    def _toggle_table_autosize(self):
        enable_auto_fit = not self._tables_auto_fit
        for table in self.findChildren(QTableWidget):
            if not qt_is_valid(table):
                continue
            header = table.horizontalHeader()
            table_key = id(table)
            if enable_auto_fit:
                if table_key not in self._table_default_widths:
                    self._table_default_widths[table_key] = [
                        table.columnWidth(column) for column in range(table.columnCount())
                    ]
                    self._table_default_stretch[table_key] = header.stretchLastSection()
                self._apply_content_fit_to_table(table)
            else:
                header.setSectionResizeMode(QHeaderView.Interactive)
                widths = self._table_default_widths.get(table_key, [])
                for column in range(table.columnCount()):
                    width = (
                        widths[column] if column < len(widths)
                        else header.sectionSizeHint(column)
                    )
                    table.setColumnWidth(column, width)
                header.setStretchLastSection(
                    self._table_default_stretch.get(table_key, True)
                )
        self._tables_auto_fit = enable_auto_fit
        self.btn_table_width.setText(
            "↔️ عرض پیش‌فرض ستون‌ها" if self._tables_auto_fit
            else "↔️ تنظیم عرض ستون‌ها"
        )
        self.btn_table_width.setToolTip(
            "بازگردانی عرض ستون‌های تمام جدول‌ها به اندازه پیش‌فرض"
            if self._tables_auto_fit
            else "تنظیم خودکار عرض ستون‌ها متناسب با محتوای تمام جدول‌ها"
        )
        self._refresh_visual_layout()

    _TAB_MODULES = (
        "dashboard", "products", "batches", "sales", "proforma", "services",
        "upgrades", "suppliers", "customers", "reports", "charts",
        "employees", "settings",
    )

    def _is_license_feature_enabled(self, feature_id: str) -> bool:
        if getattr(self, "license_service", None) is None:
            return True
        return bool(self.license_service.is_feature_enabled(feature_id))

    def _show_license_locked_dialog(self, feature_id_or_name: str):
        """Show the uniform polite Persian locked-access dialog with a shortcut to License Management."""
        section_label = get_feature_label_fa(feature_id_or_name)
        svc = getattr(self, "license_service", None)
        support_phone = ""
        if svc is not None and hasattr(svc, "get_support_phone"):
            try:
                support_phone = str(svc.get_support_phone() or "").strip()
            except Exception:
                support_phone = ""
        msg = QMessageBox(self)
        msg.setWindowTitle("دسترسی لایسنس")
        msg.setIcon(QMessageBox.Information)
        msg.setLayoutDirection(Qt.RightToLeft)
        body = (
            f"بخش «{section_label}» در لایسنس فعال شما مجاز نیست.\n"
            "برای تهیه یا فعال‌سازی لایسنس این بخش، از پنجره مدیریت لایسنس اقدام فرمایید."
        )
        if support_phone:
            body += f"\nشماره تماس پشتیبانی: {support_phone}"
        msg.setText(body)
        btn_lic = msg.addButton("مدیریت لایسنس 🔑", QMessageBox.ActionRole)
        msg.addButton("بستن", QMessageBox.AcceptRole)
        _center_message_buttons(msg)
        msg.exec()
        if msg.clickedButton() is btn_lic:
            self._open_license_dialog()

    def _require_license_feature(self, feature_id: str) -> bool:
        if self._is_license_feature_enabled(feature_id):
            return True
        self._show_license_locked_dialog(feature_id)
        return False

    def _require_license_write_allowed(self) -> bool:
        lic_svc = getattr(self, "license_service", None)
        if lic_svc is None or not hasattr(lic_svc, "is_write_allowed") or lic_svc.is_write_allowed():
            return True
        QMessageBox.warning(
            self,
            "حالت فقط خواندنی",
            "لایسنس در وضعیت فقط خواندنی قرار دارد و ایجاد یا تغییر تنظیمات و داده‌ها مجاز نیست.\n"
            "امکان مشاهده گزارش‌ها، چاپ، پشتیبان‌گیری و خروجی اکسل همچنان فعال است.",
        )
        return False

    def _install_tab_lock_filter(self):
        """Intercept clicks on license-locked tabs cleanly without switching or flashing content."""
        if not hasattr(self, "tabs") or self.tabs is None:
            return
        tab_bar = self.tabs.tabBar()
        if tab_bar is None or getattr(self, "_tab_lock_filter", None) is not None:
            return

        win = self

        class _TabLockFilter(QObject):
            def eventFilter(self, watched, event):
                if watched is tab_bar and event.type() in (
                    QEvent.MouseButtonPress, QEvent.MouseButtonDblClick
                ):
                    pos = event.position().toPoint() if hasattr(event, "position") else event.pos()
                    idx = tab_bar.tabAt(pos)
                    if 0 <= idx < len(win._TAB_MODULES):
                        module = win._TAB_MODULES[idx]
                        lic_feature = TAB_MODULE_TO_FEATURE.get(module, module)
                        if not win._is_license_feature_enabled(lic_feature):
                            if event.type() == QEvent.MouseButtonPress:
                                win._show_license_locked_dialog(lic_feature)
                            return True
                return False

        self._tab_lock_filter = _TabLockFilter(tab_bar)
        tab_bar.installEventFilter(self._tab_lock_filter)

    def _select_first_unlocked_tab(self, force_first: bool = False):
        """Land on the first unlocked tab automatically without spamming popups."""
        if not hasattr(self, "tabs") or self.tabs is None:
            return
        cur = self.tabs.currentIndex()
        if not force_first and 0 <= cur < len(self._TAB_MODULES):
            cur_mod = self._TAB_MODULES[cur]
            cur_feat = TAB_MODULE_TO_FEATURE.get(cur_mod, cur_mod)
            if self.tabs.isTabEnabled(cur) and self._is_license_feature_enabled(cur_feat):
                return
        for idx, module in enumerate(self._TAB_MODULES):
            lic_feat = TAB_MODULE_TO_FEATURE.get(module, module)
            if self.tabs.isTabEnabled(idx) and self._is_license_feature_enabled(lic_feat):
                self.tabs.blockSignals(True)
                self.tabs.setCurrentIndex(idx)
                self.tabs.blockSignals(False)
                return

    def _apply_employee_permissions(self, select_first_unlocked: bool = False):
        """Enforce per-module view and per-action grants selected in the RBAC editor."""
        grants = self._permission_grants()
        if not self.active_employee:
            grants = set(ALL_PERMISSION_KEYS)

        tab_modules = self._TAB_MODULES
        is_scoped = self._is_scoped_access()
        lic_svc = getattr(self, "license_service", None)
        has_fast_eval = callable(getattr(type(lic_svc), "is_feature_enabled_for_result", None)) if lic_svc is not None else False
        lic_res = lic_svc.check_license() if has_fast_eval else None
        write_allowed = bool(lic_svc.is_write_allowed()) if lic_svc is not None and hasattr(lic_svc, "is_write_allowed") else True
        if hasattr(self, "db") and self.db is not None and hasattr(self.db, "set_read_only_mode"):
            readonly_reason = ""
            if not write_allowed:
                support_phone = lic_svc.get_support_phone() if hasattr(lic_svc, "get_support_phone") else ""
                readonly_reason = (
                    "لایسنس در دوره مهلت فقط خواندنی قرار دارد؛ امکان مشاهده گزارش‌ها، پشتیبان‌گیری و خروجی اکسل فعال است "
                    "اما ثبت یا ویرایش داده‌های جدید تا تمدید لایسنس مجاز نیست."
                )
                if support_phone:
                    readonly_reason += f"\nشماره تماس پشتیبانی: {support_phone}"
            self.db.set_read_only_mode(not write_allowed, readonly_reason)
        self.tabs.blockSignals(True)
        try:
            for index, module in enumerate(tab_modules):
                emp_allowed = f"{module}.view" in grants
                lic_feature = TAB_MODULE_TO_FEATURE.get(module, module)
                if lic_svc is None:
                    lic_allowed = True
                elif has_fast_eval:
                    lic_allowed = bool(lic_svc.is_feature_enabled_for_result(lic_feature, lic_res))
                else:
                    lic_allowed = self._is_license_feature_enabled(lic_feature)
                allowed = emp_allowed and lic_allowed
                # Keep tab enabled only when both RBAC and license allow it;
                # _TabLockFilter intercepts clicks even when disabled by license.
                self.tabs.setTabEnabled(index, allowed)
                page_widget = self.tabs.widget(index)
                if page_widget is not None:
                    page_widget.setEnabled(allowed)
                if not lic_allowed:
                    self.tabs.setTabToolTip(index, "این بخش در لایسنس فعال شما مجاز نیست.")
                else:
                    self.tabs.setTabToolTip(index, "")
        finally:
            self.tabs.blockSignals(False)

        if select_first_unlocked:
            self._select_first_unlocked_tab(force_first=True)
        elif hasattr(self, "tabs") and self.tabs is not None:
            cur = self.tabs.currentIndex()
            if not (0 <= cur < len(tab_modules) and self.tabs.isTabEnabled(cur)):
                self._select_first_unlocked_tab(force_first=False)

        for permission_key, widget in getattr(
            self, "_dashboard_permission_widgets", {}
        ).items():
            widget.setVisible(
                "dashboard.view" in grants and permission_key in grants
            )

        for button in self.findChildren(QPushButton):
            if not qt_is_valid(button):
                continue
            page_index = -1
            for index in range(self.tabs.count()):
                page = self.tabs.widget(index)
                if page is not None and page.isAncestorOf(button):
                    page_index = index
                    break
            if page_index < 0:
                continue
            module = tab_modules[page_index]
            label = button.text().strip()
            if button.objectName() == "btnDanger" or any(
                token in label for token in ("حذف", "🗑")
            ):
                action = "delete"
            elif any(token in label for token in ("افزودن", "ثبت", "➕", "✅")):
                action = "create"
            elif any(token in label for token in ("ویرایش", "ذخیره تغییرات", "ذخیره ویرایش")):
                action = "edit"
            elif any(token in label for token in ("خروجی", "📥", "📤")):
                action = "export"
            elif "چاپ" in label or "🖨" in label:
                action = "print"
            else:
                action = None
            if action == "print":
                button.setEnabled(
                    f"{module}.view" in grants and self._is_license_feature_enabled("print_invoices")
                )
                continue
            if module == "settings":
                if button in (
                    getattr(self, "btn_manual_bk", None),
                    getattr(self, "btn_open_db_dir", None),
                    getattr(self, "btn_export_prod_tax_section", None),
                    getattr(self, "btn_export_prod_tax_full", None),
                    getattr(self, "btn_export_serv_tax_section", None),
                    getattr(self, "btn_export_serv_tax_full", None),
                ):
                    if button is getattr(self, "btn_manual_bk", None):
                        button.setEnabled("settings.manage_database" in grants)
                    elif action == "export":
                        button.setEnabled("settings.view" in grants)
                    else:
                        button.setEnabled("settings.manage_database" in grants)
                    continue
                if hasattr(self, "gb_access_levels") and self.gb_access_levels.isAncestorOf(button):
                    required_permission = "settings.manage_access"
                elif hasattr(self, "gb_db") and self.gb_db.isAncestorOf(button):
                    required_permission = "settings.manage_database"
                else:
                    required_permission = "settings.edit"
                enabled = required_permission in grants
                if not write_allowed and action != "export":
                    enabled = False
                button.setEnabled(enabled)
            elif action:
                enabled = f"{module}.{action}" in grants
                if not write_allowed and action in ("create", "edit", "delete"):
                    enabled = False
                button.setEnabled(enabled)

        if hasattr(self, "cb_rep_emp"):
            self.cb_rep_emp.setEnabled(not is_scoped)
            if is_scoped:
                self.cb_rep_emp.setCurrentIndex(0)
        if hasattr(self, "btn_safe_export"):
            self.btn_safe_export.setEnabled(
                not is_scoped and "inventory_export.export" in grants
            )
        if hasattr(self, "cb_rep_sort"):
            self.cb_rep_sort.setEnabled("reports.view" in grants)
        if hasattr(self, "cb_cfg_access_level"):
            access_enabled = (
                "settings.manage_access" in grants
                and "settings.view" in grants
            )
            for widget in (
                self.cb_cfg_access_level, self.ed_cfg_access_level,
                self.cb_cfg_access_policy, self.cb_cfg_data_scope_mode,
                self.lst_cfg_scope_levels, self.lst_cfg_scope_users,
            ):
                widget.setEnabled(access_enabled)
            for checkbox in self.access_permission_checks.values():
                checkbox.setEnabled(access_enabled)
        if hasattr(self, "gb_access_levels"):
            self.gb_access_levels.setEnabled(
                write_allowed and "settings.manage_access" in grants and "settings.view" in grants
            )
        if hasattr(self, "gb_db"):
            self.gb_db.setEnabled(
                "settings.manage_database" in grants and "settings.view" in grants
            )
            for db_mut_btn in (
                getattr(self, "btn_new_db", None),
                getattr(self, "btn_open_existing_db", None),
                getattr(self, "btn_restore_bk", None),
            ):
                if db_mut_btn is not None:
                    db_mut_btn.setEnabled(write_allowed and "settings.manage_database" in grants)
            if hasattr(self, "btn_manual_bk") and self.btn_manual_bk is not None:
                self.btn_manual_bk.setEnabled("settings.manage_database" in grants)
        if hasattr(self, "gb_inventory_export"):
            self.gb_inventory_export.setEnabled(
                write_allowed and "settings.edit" in grants and "settings.view" in grants
            )
        can_edit_settings = write_allowed and "settings.edit" in grants and "settings.view" in grants
        if hasattr(self, "gb_report_export_cfg"):
            self.gb_report_export_cfg.setEnabled(can_edit_settings)
        for cat_widget in (
            getattr(self, "gb_categories", None),
            getattr(self, "gb_subcategories", None),
            getattr(self, "gb_attributes", None),
            getattr(self, "gb_colors", None),
            getattr(self, "gb_service_types", None),
            getattr(self, "btn_clear_prod_tax", None),
            getattr(self, "btn_import_prod_tax", None),
            getattr(self, "btn_clear_serv_tax", None),
            getattr(self, "btn_import_serv_tax", None),
        ):
            if cat_widget is not None:
                cat_widget.setEnabled(can_edit_settings)
        if hasattr(self, "gb_gen"):
            self.gb_gen.setEnabled(can_edit_settings)
        if hasattr(self, "gb_security"):
            self.gb_security.setEnabled(
                write_allowed and ("settings.edit" in grants or "settings.manage_access" in grants) and "settings.view" in grants
            )
        for export_btn in (
            getattr(self, "btn_export_prod_tax_section", None),
            getattr(self, "btn_export_prod_tax_full", None),
            getattr(self, "btn_export_serv_tax_section", None),
            getattr(self, "btn_export_serv_tax_full", None),
        ):
            if export_btn is not None:
                export_btn.setEnabled("settings.view" in grants)
        if hasattr(self, "pr_sale_actual"):
            self.pr_sale_actual.setReadOnly(
                (not write_allowed) or (not self._is_license_feature_enabled("price_edit"))
            )
        if hasattr(self, "employees_subtabs") and self.employees_subtabs.count() > 1:
            self.employees_subtabs.setTabEnabled(1, self._is_license_feature_enabled("user_performance"))
        if hasattr(self, "btn_switch_user"):
            self.btn_switch_user.setEnabled(True)


    def _apply_styles(self):
        dark = self.db.cfg.get("theme", "light") == "dark"
        bg = "#0b1120" if dark else "#f4f7fb"
        panel = "#131c31" if dark else "#ffffff"
        text = "#f1f5f9" if dark else "#0f172a"
        muted = "#94a3b8" if dark else "#475569"
        input_bg = "#1e293b" if dark else "#ffffff"
        alternate = "#1a253a" if dark else "#eff4fa"
        border = "#334155" if dark else "#cbd5e1"
        hover = "#26344d" if dark else "#e0e7ff"
        accent = "#38bdf8" if dark else "#2563eb"
        version_color = "#93c5fd" if dark else "#1d4ed8"
        self.setStyleSheet(f"""
            QMainWindow, QWidget {{
                font-family: 'Segoe UI', 'Tahoma', sans-serif; font-size: 13px;
                background-color: {bg}; color: {text};
            }}
            QGroupBox {{ font-weight: bold; border: 1px solid {border}; border-radius: 8px;
                margin-top: 12px; padding-top: 14px; background-color: {panel}; }}
            QGroupBox::title {{ subcontrol-origin: margin; subcontrol-position: top right;
                right: 12px; padding: 0 8px; color: {muted}; }}
            QLineEdit, QComboBox, QSpinBox, QDateEdit {{
                border: 1px solid {border}; border-radius: 5px;
                padding: 5px 8px; background-color: {input_bg}; color: {text}; min-height: 24px;
            }}
            QLineEdit:focus, QComboBox:focus, QSpinBox:focus {{
                border: 1.5px solid {accent};
            }}
            QLineEdit:read-only {{
                background-color: {alternate}; color: {muted};
                border-color: {border};
            }}
            QLabel#settingsHint {{ color: {muted}; font-size: 11px; }}
            QLabel#reportSummary {{
                color: {text}; background: {alternate};
                border: 1px solid {border}; border-radius: 6px;
                padding: 8px; font-size: 14px; font-weight: 700;
            }}
            QLabel#saleSummary {{
                color: {"#bbf7d0" if dark else "#065f46"};
                background: {"#123b30" if dark else "#ecfdf5"};
                border: 1px solid {"#276749" if dark else "#a7f3d0"};
                border-radius: 6px; padding: 6px; font-weight: 700;
            }}
            QComboBox QAbstractItemView {{
                background: {input_bg}; color: {text}; border: 1px solid {border};
                selection-background-color: #2563eb; selection-color: #ffffff;
                outline: none; padding: 3px;
            }}
            QComboBox QAbstractItemView::item {{ padding: 5px 8px; }}
            QComboBox QAbstractItemView::item:hover {{ background: {hover}; color: {text}; }}
            QListWidget {{
                background: {input_bg}; color: {text}; border: 1px solid {border};
                border-radius: 7px; padding: 4px; outline: none;
            }}
            QListWidget::item {{ padding: 5px 7px; border-radius: 4px; }}
            QListWidget::item:hover {{ background: {hover}; color: {text}; }}
            QListWidget::item:selected {{ background: #2563eb; color: #ffffff; }}
            QListWidget#recentDatabasesList::item {{
                padding: 0px; border: none; background: transparent;
            }}
            QListWidget#recentDatabasesList::item:hover,
            QListWidget#recentDatabasesList::item:selected {{
                background: transparent; color: {text}; border: none;
            }}
            QWidget#databaseRecentRow {{
                background: {panel}; border: 1px solid {border};
                border-radius: 9px;
            }}
            QWidget#databaseRecentRow:hover {{
                background: {alternate}; border: 1px solid {accent};
            }}
            QPushButton {{
                background: qlineargradient(x1:0, y1:0, x2:0, y2:1, stop:0 {"#3b82f6" if dark else "#2563eb"}, stop:1 {"#1d4ed8" if dark else "#1e40af"});
                color: #ffffff;
                border: 1px solid rgba(255, 255, 255, 0.24);
                border-radius: 6px; padding: 6px 14px; font-weight: bold;
            }}
            QPushButton:hover {{
                background: qlineargradient(x1:0, y1:0, x2:0, y2:1, stop:0 {"#60a5fa" if dark else "#3b82f6"}, stop:1 {"#2563eb" if dark else "#1d4ed8"});
                border-color: rgba(255, 255, 255, 0.42);
            }}
            QPushButton#btnEdit {{
                background: qlineargradient(x1:0, y1:0, x2:0, y2:1, stop:0 #3b82f6, stop:1 #1d4ed8);
                color: #ffffff; border: 1px solid rgba(255, 255, 255, 0.26);
            }}
            QPushButton#btnEdit:hover {{
                background: qlineargradient(x1:0, y1:0, x2:0, y2:1, stop:0 #60a5fa, stop:1 #2563eb);
                border-color: rgba(255, 255, 255, 0.45);
            }}
            QPushButton#btnDanger {{
                background: qlineargradient(x1:0, y1:0, x2:0, y2:1, stop:0 #ef4444, stop:1 #dc2626);
                color: #ffffff; border: 1px solid rgba(255, 255, 255, 0.24);
            }}
            QPushButton#btnDanger:hover {{
                background: qlineargradient(x1:0, y1:0, x2:0, y2:1, stop:0 #dc2626, stop:1 #b91c1c);
                border-color: rgba(254, 202, 202, 0.55);
            }}
            QPushButton#btnSuccess {{
                background: qlineargradient(x1:0, y1:0, x2:0, y2:1, stop:0 #22c55e, stop:1 #16a34a);
                color: #ffffff; border: 1px solid rgba(255, 255, 255, 0.26);
            }}
            QPushButton#btnSuccess:hover {{
                background: qlineargradient(x1:0, y1:0, x2:0, y2:1, stop:0 #16a34a, stop:1 #15803d);
                border-color: rgba(187, 247, 208, 0.55);
            }}
            QPushButton#btnWarning {{
                background: qlineargradient(x1:0, y1:0, x2:0, y2:1, stop:0 #f97316, stop:1 #ea580c);
                color: #ffffff; border: 1px solid rgba(255, 255, 255, 0.26);
            }}
            QPushButton#btnWarning:hover {{
                background: qlineargradient(x1:0, y1:0, x2:0, y2:1, stop:0 #ea580c, stop:1 #c2410c);
                border-color: rgba(254, 215, 170, 0.55);
            }}
            QPushButton#btnAccent {{
                background: qlineargradient(x1:0, y1:0, x2:0, y2:1, stop:0 #06b6d4, stop:1 #0284c7);
                color: #ffffff; border: 1px solid rgba(255, 255, 255, 0.24);
            }}
            QPushButton#btnAccent:hover {{
                background: qlineargradient(x1:0, y1:0, x2:0, y2:1, stop:0 #0891b2, stop:1 #0369a1);
                border-color: rgba(186, 230, 253, 0.55);
            }}
            QPushButton#btnPurple {{
                background: qlineargradient(x1:0, y1:0, x2:0, y2:1, stop:0 #8b5cf6, stop:1 #6d28d9);
                color: #ffffff; border: 1px solid rgba(255, 255, 255, 0.24);
            }}
            QPushButton#btnPurple:hover {{
                background: qlineargradient(x1:0, y1:0, x2:0, y2:1, stop:0 #7c3aed, stop:1 #5b21b6);
                border-color: rgba(221, 214, 254, 0.55);
            }}
            QPushButton#btnSecondary {{
                background: qlineargradient(x1:0, y1:0, x2:0, y2:1, stop:0 {"#475569" if dark else "#64748b"}, stop:1 {"#334155" if dark else "#475569"});
                color: #ffffff; border: 1px solid rgba(255, 255, 255, 0.20);
            }}
            QPushButton#btnSecondary:hover {{
                background: qlineargradient(x1:0, y1:0, x2:0, y2:1, stop:0 {"#64748b" if dark else "#475569"}, stop:1 {"#475569" if dark else "#334155"});
                border-color: rgba(203, 213, 225, 0.45);
            }}
            QToolTip {{
                background-color: {"#0f172a" if dark else "#1e293b"};
                color: #f8fafc;
                border: 1px solid {"#38bdf8" if dark else "#60a5fa"};
                border-radius: 6px;
                padding: 6px 10px;
                font-size: 12px;
                font-weight: 600;
            }}
            QPushButton#btnSettingsLicense {{
                background-color: {"#0d9488" if dark else "#0f766e"}; color: #ffffff;
                border: none; border-radius: 6px; padding: 7px 14px; font-weight: bold;
            }}
            QPushButton#btnSettingsLicense:hover {{
                background-color: {"#14b8a6" if dark else "#0d9488"};
            }}
            QPushButton#collapsibleSectionHeader {{
                background: {panel}; color: {text}; border: 1px solid {border};
                border-radius: 7px; text-align: center; font-weight: 700;
            }}
            QPushButton#collapsibleSectionHeader:hover {{ background: {hover}; border-color: {accent}; }}
            QFrame#hoverSidebarNav {{
                background: {"#162238" if dark else "#eff6ff"};
                border: 1px solid {"#2d4369" if dark else "#bfdbfe"};
                border-radius: 10px;
            }}
            QScrollArea#hoverSidebarScroll, QWidget#hoverSidebarContainer {{
                background: transparent;
                border: none;
            }}
            QPushButton#hoverSidebarItem {{
                background: transparent;
                color: {"#e2e8f0" if dark else "#1e3a8a"};
                border: 1px solid transparent;
                border-radius: 8px;
                padding: 7px 10px;
                font-weight: 600;
                text-align: left;
            }}
            QPushButton#hoverSidebarItem[navExpanded="false"] {{
                text-align: center;
                padding: 7px 4px;
            }}
            QPushButton#hoverSidebarItem[navExpanded="true"] {{
                text-align: left;
                padding: 7px 12px;
            }}
            QPushButton#hoverSidebarItem:hover {{
                background: {"#1e3a5f" if dark else "#bfdbfe"};
                border-color: {"#38bdf8" if dark else "#60a5fa"};
            }}
            QPushButton#hoverSidebarItem[navActive="true"] {{
                background: #2563eb;
                color: #ffffff;
                border: 1px solid #1d4ed8;
                font-weight: bold;
            }}
            QPushButton#hoverSidebarItem[navLocked="true"] {{
                color: {"#64748b" if dark else "#94a3b8"};
            }}
            QTableWidget {{ background-color: {panel}; color: {text};
                alternate-background-color: {alternate}; gridline-color: {border};
                border: 1px solid {border}; border-radius: 6px;
                selection-background-color: {"rgba(59, 130, 246, 0.22)" if dark else "rgba(37, 99, 235, 0.14)"};
                selection-color: {text}; }}
            QTableWidget::item:hover {{ background: {hover}; color: {text}; }}
            QTableWidget::item:selected {{
                background: {"rgba(59, 130, 246, 0.22)" if dark else "rgba(37, 99, 235, 0.14)"};
                color: {text};
            }}
            QHeaderView::section {{ background-color: #334155; color: #ffffff; font-weight: bold;
                padding: 7px; border: none; }}
            QTabWidget::pane {{ border: 1px solid {border}; background: {bg}; }}
            QTabBar::tab {{ background: {alternate}; color: {text}; padding: 9px 14px;
                font-weight: bold; border-top-left-radius: 6px; border-top-right-radius: 6px; margin-left: 2px; }}
            QTabBar::tab:hover {{ background: {hover}; }}
            QTabBar::tab:selected {{ background: #2563eb; color: #ffffff; }}
            QCheckBox {{ font-weight: bold; color: {text}; spacing: 8px; padding: 6px 12px; }}
            QCheckBox::indicator {{ width: 18px; height: 18px; border-radius: 4px;
                border: 2px solid #64748b; background-color: {input_bg}; }}
            QCheckBox::indicator:checked {{ background-color: #2563eb; border: 2px solid #1e40af; }}
            QLabel#appVersion {{
                color: {version_color}; background: {alternate}; border: 1px solid {border};
                border-radius: 6px; font-size: 13px; font-weight: 700; padding: 6px;
            }}
            QLabel#activeDbPath {{
                background: {input_bg}; color: {text}; border: 1px solid {border};
                border-radius: 6px; padding: 8px;
            }}
            QScrollBar:vertical {{ width: 14px; margin: 0px; background: {alternate}; border-radius: 7px; }}
            QScrollBar::handle:vertical {{ min-height: 36px; background: #718096; border-radius: 7px; }}
            QScrollBar:horizontal {{ height: 14px; margin: 0px; background: {alternate}; border-radius: 7px; }}
            QScrollBar::handle:horizontal {{ min-width: 36px; background: #718096; border-radius: 7px; }}
            QScrollBar::add-line:vertical, QScrollBar::sub-line:vertical {{
                width: 0px; height: 0px; border: none; background: transparent;
            }}
            QScrollBar::add-line:horizontal, QScrollBar::sub-line:horizontal {{
                width: 0px; height: 0px; border: none; background: transparent;
            }}
            QScrollBar::up-arrow:vertical, QScrollBar::down-arrow:vertical,
            QScrollBar::left-arrow:horizontal, QScrollBar::right-arrow:horizontal {{
                width: 0px; height: 0px; image: none; border: none;
            }}
            QScrollBar::add-page:vertical, QScrollBar::sub-page:vertical,
            QScrollBar::add-page:horizontal, QScrollBar::sub-page:horizontal {{
                background: transparent;
            }}
        """)
        if hasattr(self, "chart_canvas") and self.chart_canvas is not None:
            self.chart_canvas.set_dark_theme(dark)


    def _build_ui(self):
        central = QWidget()
        self.setCentralWidget(central)
        main_layout = QVBoxLayout(central)
        main_layout.setContentsMargins(10, 8, 10, 8)

        # جهت نوار به‌صورت صریح LTR است: ابزارها در لبه چپ و نام فروشگاه در لبه راست.
        # این تنظیم مستقل از RTL بودن محتوای اصلی برنامه است.
        top_bar = QWidget()
        top_bar.setObjectName("topBar")
        self.top_bar = top_bar
        top_bar.setLayoutDirection(Qt.LeftToRight)
        top_bar.setStyleSheet(
            "background: qlineargradient(x1:0, y1:0, x2:1, y2:0, stop:0 #0f172a, stop:1 #1e3a8a); border-radius: 8px; padding: 5px;"
        )
        top_layout = QHBoxLayout(top_bar)
        self.top_layout = top_layout
        top_layout.setDirection(QBoxLayout.LeftToRight)
        top_layout.setContentsMargins(8, 5, 8, 5)
        top_layout.setSpacing(8)

        shop_name = (self.db.get_setting("shop_name", "فروشگاه من") or "فروشگاه من").strip()
        title_lbl = QLabel(bidi_isolate_text(f"دقیق | {shop_name}"))
        self.lbl_store_name = title_lbl
        title_lbl.setStyleSheet(
            "color: #ffffff; font-size: 15px; font-weight: bold; "
            "background: rgba(255,255,255,0.14); border: 1px solid rgba(255,255,255,0.22); "
            "border-radius: 7px; padding: 5px 10px;"
        )
        title_lbl.setToolTip(f"نام فروشگاه: {shop_name}")
        title_lbl.setLayoutDirection(Qt.RightToLeft)
        title_lbl.setAlignment(Qt.AlignLeft | Qt.AlignVCenter)
        title_lbl.setMinimumWidth(0)
        title_lbl.setMaximumWidth(280)
        title_lbl.setSizePolicy(QSizePolicy.Preferred, QSizePolicy.Preferred)
        title_lbl.setTextInteractionFlags(Qt.TextSelectableByMouse)

        self.lbl_live_clock = QLabel()
        self.lbl_live_clock.setStyleSheet(
            "color: #38bdf8; font-size: 12px; font-weight: bold; background: rgba(255,255,255,0.08); padding: 4px 8px; border-radius: 6px;"
        )
        self.lbl_live_clock.setAlignment(Qt.AlignCenter)
        self.lbl_live_clock.setMinimumWidth(170)
        self.lbl_live_clock.setMaximumWidth(270)
        self.lbl_live_clock.setSizePolicy(QSizePolicy.Preferred, QSizePolicy.Preferred)
        self.lbl_live_clock.setToolTip("تاریخ و ساعت جاری")

        btn_safe_export = QPushButton("📤 خروجی موجودی همکار")
        self.btn_safe_export = btn_safe_export
        btn_safe_export.setObjectName("btnTopExport")
        btn_safe_export.setToolTip(
            "تهیه فایل اکسل از کالاهای موجود در انبار بدون اطلاعات قیمت خرید و سود (مناسب ارسال به همکاران)"
        )
        btn_safe_export.clicked.connect(self._export_safe_inventory)
        btn_safe_export.setSizePolicy(QSizePolicy.Preferred, QSizePolicy.Fixed)

        self.lbl_active_user = QLabel()
        self.lbl_active_user.setObjectName("activeUser")
        self.lbl_active_user.setStyleSheet(
            "color: #fde047; font-size: 12px; font-weight: bold; background: rgba(255,255,255,0.12); padding: 4px 8px; border-radius: 6px;"
        )
        self.lbl_active_user.setMinimumWidth(90)
        self.lbl_active_user.setMaximumWidth(190)
        self.lbl_active_user.setSizePolicy(QSizePolicy.Preferred, QSizePolicy.Preferred)
        self._update_active_user_badge()

        btn_switch_user = QPushButton("🔑 تغییر کاربر")
        self.btn_switch_user = btn_switch_user
        self.btn_switch_user.setToolTip("تغییر کاربر فعال؛ برای همه سطوح دسترسی")
        btn_switch_user.setObjectName("btnTopUser")
        btn_switch_user.setSizePolicy(QSizePolicy.Preferred, QSizePolicy.Fixed)
        btn_switch_user.clicked.connect(self._switch_active_employee)

        is_dark_ui = self.db.cfg.get("theme") == "dark"
        self.btn_theme = QPushButton("☀️ حالت روشن" if is_dark_ui else "🌙 حالت تاریک")
        self.btn_theme.setObjectName("btnTopTheme")
        self.btn_theme.setToolTip("تغییر به پوسته روشن برنامه" if is_dark_ui else "تغییر به پوسته تاریک برنامه")
        self.btn_theme.clicked.connect(self._toggle_theme)
        self.btn_theme.setSizePolicy(QSizePolicy.Preferred, QSizePolicy.Fixed)
        self.btn_table_width = QPushButton("↔️ تنظیم عرض ستون‌ها")
        self.btn_table_width.setObjectName("btnTopWidth")
        self.btn_table_width.setToolTip("تنظیم خودکار عرض ستون‌ها متناسب با محتوای تمام جدول‌ها")
        self.btn_table_width.setSizePolicy(QSizePolicy.Preferred, QSizePolicy.Fixed)
        self.btn_table_width.clicked.connect(self._toggle_table_autosize)

        top_right_layout = QHBoxLayout()
        self.top_right_layout = top_right_layout
        top_right_layout.setDirection(QBoxLayout.LeftToRight)
        top_right_layout.setSpacing(6)
        # ترتیب فیزیکی از چپ به راست: تم، ابزارها، ساعت، نام کاربر، تغییر کاربر.
        top_right_layout.addWidget(self.btn_theme)
        top_right_layout.addWidget(self.btn_table_width)
        top_right_layout.addWidget(btn_safe_export)
        top_right_layout.addWidget(self.lbl_live_clock, 1)
        top_right_layout.addWidget(self.lbl_active_user)
        top_right_layout.addWidget(btn_switch_user)

        # گروه کنترل‌ها در چپ قرار می‌گیرد و نام فروشگاه در انتهای راست نوار است.
        top_layout.addLayout(top_right_layout, 0)
        top_layout.addStretch(1)
        top_layout.addWidget(title_lbl, 0)
        main_layout.addWidget(top_bar)
        self._style_top_bar()

        # نوار هشدار وضعیت لایسنس (تک‌خطی با دکمه پهن و واضح تمدید لایسنس)
        self.license_banner_frame = QFrame()
        self.license_banner_frame.setObjectName("licenseBannerFrame")
        self.license_banner_frame.setVisible(False)
        self.license_banner_frame.setMinimumHeight(46)
        self.license_banner_frame.setMaximumHeight(56)
        banner_layout = QHBoxLayout(self.license_banner_frame)
        banner_layout.setContentsMargins(12, 4, 12, 4)
        banner_layout.setSpacing(12)
        self.lbl_license_banner = QLabel()
        self.lbl_license_banner.setObjectName("licenseBannerLabel")
        self.lbl_license_banner.setWordWrap(False)
        self.lbl_license_banner.setSizePolicy(QSizePolicy.Maximum, QSizePolicy.Preferred)
        self.lbl_license_banner.setAlignment(Qt.AlignRight | Qt.AlignVCenter)
        self.btn_renew_banner = QPushButton("🔑 تمدید لایسنس")
        self.btn_renew_banner.setObjectName("licenseBannerButton")
        self.btn_renew_banner.setLayoutDirection(Qt.RightToLeft)
        self.btn_renew_banner.setSizePolicy(QSizePolicy.Preferred, QSizePolicy.Fixed)
        self.btn_renew_banner.setFixedHeight(32)
        self.btn_renew_banner.setMinimumWidth(144)
        self.btn_renew_banner.setToolTip("مشاهده وضعیت و تمدید یا ارتقای لایسنس نرم‌افزار")
        self.btn_renew_banner.setCursor(Qt.PointingHandCursor)
        self.btn_renew_banner.clicked.connect(self._open_license_dialog)
        banner_layout.addWidget(self.lbl_license_banner, 0, Qt.AlignVCenter)
        banner_layout.addWidget(self.btn_renew_banner, 1, Qt.AlignVCenter)
        main_layout.addWidget(self.license_banner_frame)

        # --- ناوبری سایدبار کشویی راست‌چین با قابلیت باز شدن هنگام هاور ---
        self.tabs = HoverSidebarTabsWidget()
        self.tabs.tabBarClicked.connect(self._on_tab_bar_clicked)
        main_layout.addWidget(self.tabs)

        self._init_tab_dashboard()
        self._init_tab_products()
        self._init_tab_batches()
        self._init_tab_sales()
        self._init_tab_proforma()
        self._init_tab_services()
        self._init_tab_upgrades()  # بند ۵: بلافاصله بعد از تب مدیریت خدمات
        self._init_tab_suppliers_payments()
        self._init_tab_customers()
        self._init_tab_reports()
        self._init_tab_charts()
        self._init_tab_employees()
        self._init_tab_settings()
        self._polish_buttons_and_grids()

        self._update_clock()
        self._update_active_user_badge()
        self._apply_employee_permissions()
        self._update_license_banner()

        # بررسی دوره‌ای پس‌زمینه (هر ۶۰ ثانیه برای لایسنس و هر ۴ ثانیه برای همگام‌سازی شبکه بدون مزاحمت برای فرم‌های در حال ویرایش)
        self._license_timer = QTimer(self)
        self._license_timer.timeout.connect(self._periodic_license_check)
        self._license_timer.start(60000)

        self._sync_timer = QTimer(self)
        self._sync_timer.timeout.connect(self._poll_external_database_changes)
        self._sync_timer.start(4000)

    def _has_unsaved_active_form_edits(self) -> bool:
        """Return True if the user currently has a record open for editing, a modal dialog, or unsaved form input."""
        if QApplication.activeModalWidget() is not None:
            return True
        if any(
            getattr(self, attr, None) is not None
            for attr in (
                "selected_product_id",
                "selected_batch_id",
                "selected_sale_id",
                "selected_proforma_id",
                "selected_srv_rec_id",
                "selected_upgrade_id",
                "selected_supplier_id",
                "selected_customer_id",
            )
        ):
            return True
        for attr in ("ed_prod_brand", "ed_prod_model", "ed_batch_inv", "ed_sale_customer"):
            w = getattr(self, attr, None)
            if w is not None and w.isModified():
                return True
        for cart_attr in ("_batch_cart_items", "_sale_cart_items", "_pf_cart_items", "_srv_cart_items"):
            if getattr(self, cart_attr, None):
                return True
        return False

    def _ask_duplicate_invoice_resolution(self, conflict: DuplicateInvoiceConflictError) -> str:
        """Present 3-option LAN duplicate invoice conflict prompt."""
        kind_labels = {
            "sale": "فاکتور فروش",
            "batch": "کد محموله / فاکتور خرید",
            "service": "فاکتور خدمات",
        }
        kind_fa = kind_labels.get(conflict.invoice_kind, "فاکتور")
        summary = conflict.existing_summary or {}
        stale_note = (
            "\n⚠️ توجه: در فاصله بررسی شما، این شماره توسط کاربر/سیستم دیگری در شبکه مجدداً ویرایش یا جایگزین شد.\n"
            if conflict.stale_replace
            else ""
        )
        msg = QMessageBox(self)
        msg.setWindowTitle(f"شماره {kind_fa} تکراری در شبکه")
        msg.setIcon(QMessageBox.Warning)
        msg.setText(
            f"{kind_fa} «{conflict.duplicate_value}» قبلاً ثبت شده است (نسخه {conflict.existing_version})."
            f"{stale_note}\n"
            f"• طرف حساب قبلی: {summary.get('party_name') or '-'}\n"
            f"• مبلغ کل ثبت‌شده: {int(summary.get('total_amount') or 0):,} تومان "
            f"(تعداد اقلام: {int(summary.get('item_count') or 1)})\n"
            f"• شماره بعدی آزاد: {conflict.suggested_next_number}\n\n"
            "چگونه اقدام شود؟"
        )
        btn_replace = msg.addButton("🔄 جایگزینی با اطلاعات من", QMessageBox.AcceptRole)
        btn_next = msg.addButton("🔢 ثبت با شماره فاکتور بعدی", QMessageBox.ActionRole)
        btn_cancel = msg.addButton("❌ انصراف", QMessageBox.RejectRole)
        _center_message_buttons(msg)
        msg.exec()
        clicked = msg.clickedButton()
        if clicked is btn_replace:
            return "replace"
        if clicked is btn_next:
            return "next_number"
        return "cancel"

    def _poll_external_database_changes(self):
        """Lightweight PRAGMA data_version polling for multi-PC LAN synchronization."""
        if not getattr(self, "db", None) or not hasattr(self.db, "poll_external_data_version"):
            return
        try:
            _ver, changed = self.db.poll_external_data_version()
        except Exception:
            return
        if not changed:
            return
        if self._has_unsaved_active_form_edits():
            if hasattr(self, "statusBar") and self.statusBar() is not None:
                self.statusBar().showMessage("🔄 تغییرات جدیدی از شبکه دریافت شد (فرم فعلی بدون تغییر ماند).", 4000)
            return
        self.refresh_all_data()

    def _update_license_banner(self, res: Optional[ValidationResult] = None):
        if not getattr(self, "license_service", None):
            if hasattr(self, "license_banner_frame"):
                self.license_banner_frame.setVisible(False)
            return
        if res is None:
            res = self.license_service.check_license()

        is_dark = bool(hasattr(self, "db") and self.db and self.db.cfg.get("theme", "light") == "dark")
        support_phone = ""
        if hasattr(self.license_service, "get_support_phone"):
            try:
                support_phone = str(self.license_service.get_support_phone() or "").strip()
            except Exception:
                support_phone = ""

        def _style_banner(tone: str):
            if is_dark:
                palettes = {
                    "danger": ("#3b1219", "#ef4444", "#fecaca", "#dc2626", "#b91c1c"),
                    "warning": ("#3b280b", "#f59e0b", "#fde68a", "#d97706", "#b45309"),
                    "info": ("#1e293b", "#60a5fa", "#bfdbfe", "#2563eb", "#1d4ed8"),
                }
            else:
                palettes = {
                    "danger": ("#fef2f2", "#ef4444", "#991b1b", "#dc2626", "#b91c1c"),
                    "warning": ("#fffbeb", "#f59e0b", "#92400e", "#d97706", "#b45309"),
                    "info": ("#eff6ff", "#3b82f6", "#1e3a8a", "#2563eb", "#1d4ed8"),
                }
            bg, border, fg, btn_bg, btn_hover = palettes[tone]
            self.license_banner_frame.setStyleSheet(
                f"QFrame#licenseBannerFrame {{ background-color: {bg}; border: 1.5px solid {border}; border-radius: 8px; padding: 6px 12px; }}"
            )
            self.lbl_license_banner.setStyleSheet(
                f"color: {fg}; font-weight: bold; font-size: 12px; background: transparent;"
            )
            if hasattr(self, "btn_renew_banner") and self.btn_renew_banner is not None:
                self.btn_renew_banner.setStyleSheet(
                    f"QPushButton {{ background-color: {btn_bg}; color: #ffffff; font-weight: bold; "
                    f"padding: 4px 18px; min-height: 24px; border-radius: 7px; border: none; text-align: center; }} "
                    f"QPushButton:hover {{ background-color: {btn_hover}; }}"
                )
                self.btn_renew_banner.setFixedHeight(32)
                self.btn_renew_banner.setMinimumWidth(144)
                self.btn_renew_banner.setMaximumWidth(16777215)

        if not res or not res.is_valid or not res.license:
            if hasattr(self, "license_banner_frame"):
                if res is not None and not res.is_valid:
                    _style_banner("danger")
                    msg = res.message_fa or "اعتبار لایسنس به پایان رسیده است؛ دسترسی محدود شد."
                    if support_phone:
                        msg += f" • پشتیبانی: {support_phone}"
                    self.lbl_license_banner.setText(f"⛔ {msg}")
                    self.license_banner_frame.setVisible(True)
                else:
                    self.license_banner_frame.setVisible(False)
            return

        payload = res.license.payload
        phone_part = f" • پشتیبانی: {support_phone}" if support_phone else ""
        if res.in_grace_period:
            _style_banner("danger" if res.grace_mode == "readonly" else "warning")
            mode_fa = get_grace_mode_label_fa(res.grace_mode)
            rem_days = (
                f"{res.grace_days_remaining} روز"
                if res.grace_days_remaining is not None
                else "فعال"
            )
            self.lbl_license_banner.setText(
                f"⚠️ لایسنس منقضی شده (مهلت موقت: {rem_days} • حالت {mode_fa}){phone_part}"
            )
            self.license_banner_frame.setVisible(True)
        elif res.days_remaining is not None and res.days_remaining <= (payload.expiry_warning_days or 14):
            _style_banner("warning")
            self.lbl_license_banner.setText(
                f"⚠️ تنها {res.days_remaining} روز تا پایان اعتبار لایسنس باقی مانده است{phone_part}"
            )
            self.license_banner_frame.setVisible(True)
        elif res.is_trial:
            _style_banner("info")
            rem_str = f" ({res.days_remaining} روز باقیمانده)" if res.days_remaining is not None else ""
            self.lbl_license_banner.setText(f"🔷 نسخه آزمایشی دقیق فعال است{rem_str}")
            self.license_banner_frame.setVisible(True)
        else:
            self.license_banner_frame.setVisible(False)

    def _periodic_license_check(self):
        if not getattr(self, "license_service", None):
            return
        res = self.license_service.check_license()
        self._update_license_banner(res)
        self._apply_employee_permissions()

    def _export_device_request_from_settings(self):
        if not getattr(self, "license_service", None):
            return
        path, _ = QFileDialog.getSaveFileName(
            self,
            "دریافت فایل مشخصات سیستم",
            "Daqiq_Hardware_Request.daqreq",
            "Daqiq Request (*.daqreq);;JSON Files (*.json);;All Files (*)",
        )
        if not path:
            return
        dark = self.db.cfg.get("theme", "light") == "dark" if hasattr(self, "db") and self.db else False
        try:
            self.license_service.export_device_request_file(path)
            ThemedNoticeDialog(
                parent=self,
                title="ذخیره موفق",
                message=f"فایل مشخصات سیستم با موفقیت ذخیره شد:\n{path}\n\nلطفاً این فایل را برای پشتیبانی ارسال فرمایید.",
                kind="success",
                is_dark_theme=dark,
            ).exec()
        except Exception as e:
            ThemedNoticeDialog(
                parent=self,
                title="خطا در ذخیره فایل",
                message=f"امکان ذخیره فایل مشخصات سیستم وجود ندارد:\n{e}",
                kind="error",
                is_dark_theme=dark,
            ).exec()

    def _refresh_dashboard_card_styles(self):
        dark = self.db.cfg.get("theme", "light") == "dark"
        theme_key = "dark" if dark else "light"
        theme_tokens = DASHBOARD_CARD_TOKENS.get(theme_key, DASHBOARD_CARD_TOKENS["light"])
        surface = theme_tokens["surface"]
        border_color = theme_tokens["border"]
        title_color = theme_tokens["title"]
        roles_dict = theme_tokens["roles"]

        for box, title_label, value_label, role_or_color in getattr(
            self, "_dashboard_card_styles", []
        ):
            role = LEGACY_COLOR_TO_ROLE.get(str(role_or_color).lower(), str(role_or_color))
            card_token = roles_dict.get(role, roles_dict["primary"])
            accent = card_token["accent"]
            val_color = card_token["val"]

            box.setStyleSheet(
                f"QGroupBox {{ border: 1px solid {border_color}; border-right: 5px solid {accent}; "
                f"background: {surface}; border-radius: 8px; padding: 8px; }}"
            )
            title_label.setStyleSheet(
                f"color: {title_color}; background: transparent; "
                "font-size: 12px; font-weight: bold;"
            )
            value_label.setStyleSheet(
                f"color: {val_color}; background: transparent; "
                "font-size: 18px; font-weight: bold;"
            )

    def _setup_timers(self):
        try:
            self.clock_timer = QTimer(self)
            self.clock_timer.timeout.connect(self._update_clock)
            self.clock_timer.start(1000)

            self.backup_timer = QTimer(self)
            self.backup_timer.timeout.connect(self._run_periodic_backup)
            self._restart_backup_timer()
            if (
                bool(self.db.cfg.get("ntp_enabled", True))
                and not os.environ.get("PYTEST_CURRENT_TEST")
                and os.environ.get("QT_QPA_PLATFORM", "").lower() != "offscreen"
            ):
                QTimer.singleShot(800, lambda: self._trigger_ntp_sync(manual=False))
        except Exception:
            pass

    def _restart_backup_timer(self):
        try:
            if not self.db.get_db_config("auto_backup_enabled", True):
                self.backup_timer.stop()
                return

            try:
                interval_minutes = int(self.db.get_db_config("auto_backup_interval_min", 60))
            except (TypeError, ValueError):
                interval_minutes = 60
            interval_seconds = max(1, min(1440, interval_minutes)) * 60
            last_success = float(self.db.get_last_automatic_backup_timestamp() or 0)
            if last_success > 1e11:
                last_success = last_success / 1000.0
            now_ts = time.time()
            if 0 < last_success <= now_ts:
                elapsed = now_ts - last_success
                delay_seconds = max(1.0, interval_seconds - elapsed)
            else:
                delay_seconds = float(interval_seconds)

            msec = int(delay_seconds * 1000)
            # Clamp strictly to safe 32-bit positive signed integer range [1_000, 2_147_483_647]
            msec = max(1_000, min(2_147_483_647, msec))
            self.backup_timer.setSingleShot(True)
            self.backup_timer.start(msec)
        except (OverflowError, ValueError, OSError, TypeError):
            try:
                self.backup_timer.setSingleShot(True)
                self.backup_timer.start(60 * 1000)
            except Exception:
                pass

    def _run_periodic_backup(self):
        if not self._is_license_feature_enabled("auto_backup"):
            return
        try:
            saved_path = self.db.create_backup(automatic=True)
            if hasattr(self, "lbl_last_backup"):
                warning = self.db.cfg.get("last_backup_warning", "")
                self.lbl_last_backup.setText(
                    f"آخرین پشتیبان‌گیری خودکار: {self.db.cfg.get('last_backup_time', '')}"
                    + (f"\n{warning}" if warning else "")
                )
                self.lbl_last_backup.setToolTip(
                    f"مسیر نسخه جدید: {saved_path}" + (f"\n{warning}" if warning else "")
                )
        except Exception as exc:
            if hasattr(self, "lbl_last_backup"):
                self.lbl_last_backup.setText("خطا در پشتیبان‌گیری خودکار؛ تلاش مجدد انجام می‌شود.")
                self.lbl_last_backup.setToolTip(str(exc))
            self.backup_timer.start(60 * 1000)
            return
        self._restart_backup_timer()

    def _update_clock(self):
        cal = self.get_active_calendar()
        tf = self.get_active_time_format()
        tz = self.get_active_timezone()
        today_g = date.today()
        # Python date.weekday(): Mon=0 .. Sun=6 -> Saturday=0 .. Friday=6
        w_day = PERSIAN_WEEKDAYS.get((today_g.weekday() + 2) % 7, "")
        date_str = datetime_format.get_today_date(cal, tz_name=tz)
        time_str = datetime_format.get_now_time(tf, tz_name=tz)
        cal_title = CALENDAR_NAMES_FA.get(cal, "شمسی")
        self.lbl_live_clock.setText(
            f"📅 {date_str}  |  ⏰ \u200e{time_str}"
        )
        self.lbl_live_clock.setToolTip(
            f"تاریخ {cal_title}: {w_day} {date_str}\nساعت ({tz}): \u200e{time_str}"
        )

    def _trigger_ntp_sync(self, manual: bool = False):
        from utils.ntp_sync import sync_ntp_async

        server = ""
        if hasattr(self, "cb_ntp_server"):
            s_data = self.cb_ntp_server.currentData()
            server = str(s_data) if isinstance(s_data, str) else self.cb_ntp_server.currentText().strip()
        if not server:
            server = str(self.db.get_setting("ntp_server", "") or "")
        if hasattr(self, "lbl_ntp_status") and manual:
            self.lbl_ntp_status.setText("در حال همگام‌سازی با سرور زمان...")

        def _on_done(res: dict):
            def _apply_ui():
                if hasattr(self, "lbl_ntp_status"):
                    if res.get("ok"):
                        off = float(res.get("offset_seconds") or 0.0)
                        self.lbl_ntp_status.setText(f"✅ همگام‌سازی شد ({res.get('server')}, اختلاف: {off:+.2f} ثانیه)")
                    else:
                        self.lbl_ntp_status.setText(f"⚠️ آفلاین / خطا: {res.get('error') or 'عدم دسترسی به سرور زمان'}")
                self._update_clock()

            QTimer.singleShot(0, self, _apply_ui)

        sync_ntp_async(server=server, callback=_on_done)

    def _export_safe_inventory(self):
        if not self._require_license_feature("partner_export"):
            return
        default_file = get_next_excel_filename(os.path.expanduser("~"), "R")
        path, _ = QFileDialog.getSaveFileName(
            self,
            "ذخیره خروجی موجودی همکار",
            default_file,
            "Excel Files (*.xlsx)",
        )
        if path:
            try:
                selected_columns = self._get_selected_inventory_export_columns()
                if not selected_columns:
                    QMessageBox.warning(
                        self, "خروجی موجودی همکار",
                        "برای تهیهٔ فایل، دست‌کم یک ستون را در تنظیمات خروجی فعال کنید.",
                    )
                    return
                export_safe_inventory_excel(
                    self.db,
                    path,
                    (self.db.get_setting("shop_name", "فروشگاه من") or "فروشگاه من").strip(),
                    included_columns=selected_columns,
                )
                QMessageBox.information(
                    self,
                    "ذخیره شد",
                    f"فایل «خروجی موجودی همکار» با موفقیت ذخیره شد:\n{path}",
                )
            except Exception as e:
                QMessageBox.critical(self, "خطا", str(e))

    def _create_table(self, headers):
        tbl = SmoothScrollTableWidget(0, len(headers))
        tbl.setHorizontalHeaderLabels(headers)
        for idx, h_text in enumerate(headers):
            item = tbl.horizontalHeaderItem(idx)
            if item:
                item.setToolTip(h_text)
        tbl.setAlternatingRowColors(True)
        tbl.setSelectionBehavior(QTableWidget.SelectRows)
        tbl.setSelectionMode(QAbstractItemView.ExtendedSelection)
        tbl.setEditTriggers(QTableWidget.NoEditTriggers)
        tbl.setSortingEnabled(False)
        tbl.horizontalHeader().setSectionsClickable(True)
        tbl.horizontalHeader().setSortIndicatorShown(True)
        tbl._last_sorted_column = None
        tbl._last_sort_order = None
        tbl.horizontalHeader().sectionClicked.connect(
            lambda column, table=tbl: self._sort_table_by_header(table, column)
        )
        tbl.setVerticalScrollMode(QAbstractItemView.ScrollPerPixel)
        tbl.setHorizontalScrollMode(QAbstractItemView.ScrollPerPixel)
        tbl.verticalScrollBar().setSingleStep(18)
        tbl.horizontalScrollBar().setSingleStep(18)
        tbl.horizontalHeader().setSectionResizeMode(QHeaderView.Interactive)
        tbl.horizontalHeader().setStretchLastSection(True)
        if headers:
            h0 = str(headers[0] or "").strip()
            if h0 in ("شناسه", "ردیف", "شناسه قسط", "شناسه چک"):
                fm = QFontMetrics(tbl.horizontalHeader().font())
                compact_w = max(56, min(86, fm.horizontalAdvance(h0) + 28))
                tbl.setColumnWidth(0, compact_w)
        return tbl

    @staticmethod
    def _selected_row_ids(table: QTableWidget, col: int = 0) -> list:
        """Return unique integer IDs from all currently selected table rows."""
        if table is None:
            return []
        sel = table.selectionModel()
        if sel is not None and sel.hasSelection():
            rows = sorted({idx.row() for idx in sel.selectedRows()})
            if not rows:
                rows = sorted({idx.row() for idx in sel.selectedIndexes()})
        else:
            rows = sorted({it.row() for it in table.selectedItems()})
        ids = []
        for r in rows:
            item = table.item(r, col)
            if item is not None:
                try:
                    ids.append(int(str(item.text() or "").strip()))
                except (TypeError, ValueError):
                    pass
        return ids

    def _style_top_bar(self):
        """Style top header bar and glassy translucent top-bar controls (REQ-09)."""
        if not hasattr(self, "top_bar") or self.top_bar is None:
            return
        dark = bool(hasattr(self, "db") and self.db and self.db.cfg.get("theme", "light") == "dark")
        glass_btn_qss = (
            "QWidget#topBar QPushButton, QWidget#topBar QPushButton#btnSecondary { "
            "background: rgba(255, 255, 255, 0.13); color: #f8fafc; "
            "border: 1px solid rgba(255, 255, 255, 0.24); border-radius: 7px; "
            "padding: 4px 11px; min-height: 22px; font-weight: 600; font-size: 12px; } "
            "QWidget#topBar QPushButton:hover { background: rgba(255, 255, 255, 0.24); border-color: rgba(255, 255, 255, 0.44); } "
            "QWidget#topBar QPushButton#btnTopExport, QWidget#topBar QPushButton#btnSuccess { "
            "background: rgba(16, 185, 129, 0.20); color: #ecfdf5; "
            "border: 1px solid rgba(110, 231, 183, 0.40); } "
            "QWidget#topBar QPushButton#btnTopExport:hover { background: rgba(16, 185, 129, 0.34); border-color: rgba(167, 243, 208, 0.65); } "
            "QWidget#topBar QPushButton#btnTopTheme { "
            "background: rgba(245, 158, 11, 0.18); color: #fffbeb; "
            "border: 1px solid rgba(252, 211, 77, 0.38); } "
            "QWidget#topBar QPushButton#btnTopTheme:hover { background: rgba(245, 158, 11, 0.32); border-color: rgba(253, 224, 71, 0.65); } "
            "QWidget#topBar QPushButton#btnTopWidth { "
            "background: rgba(56, 189, 248, 0.18); color: #f0f9ff; "
            "border: 1px solid rgba(125, 211, 252, 0.38); } "
            "QWidget#topBar QPushButton#btnTopWidth:hover { background: rgba(56, 189, 248, 0.32); border-color: rgba(186, 230, 253, 0.65); } "
            "QWidget#topBar QPushButton#btnTopUser { "
            "background: rgba(167, 139, 250, 0.18); color: #f5f3ff; "
            "border: 1px solid rgba(196, 181, 253, 0.38); } "
            "QWidget#topBar QPushButton#btnTopUser:hover { background: rgba(167, 139, 250, 0.32); border-color: rgba(221, 214, 254, 0.65); } "
        )
        if dark:
            self.top_bar.setStyleSheet(
                "QWidget#topBar { background: qlineargradient(x1:0, y1:0, x2:1, y2:0, stop:0 #0f172a, stop:1 #1e3a8a); "
                "border: 1px solid #334155; border-radius: 10px; padding: 4px 6px; } "
                + glass_btn_qss
            )
            if hasattr(self, "lbl_store_name"):
                self.lbl_store_name.setStyleSheet(
                    "color: #ffffff; font-size: 14px; font-weight: bold; "
                    "background: rgba(255,255,255,0.14); border: 1px solid rgba(255,255,255,0.22); "
                    "border-radius: 7px; padding: 4px 10px;"
                )
            if hasattr(self, "lbl_live_clock"):
                self.lbl_live_clock.setStyleSheet(
                    "color: #7dd3fc; font-size: 12px; font-weight: bold; "
                    "background: rgba(255,255,255,0.09); border: 1px solid rgba(255,255,255,0.16); padding: 4px 8px; border-radius: 6px;"
                )
            if hasattr(self, "lbl_active_user"):
                self.lbl_active_user.setStyleSheet(
                    "color: #fde047; font-size: 12px; font-weight: bold; "
                    "background: rgba(255,255,255,0.12); border: 1px solid rgba(255,255,255,0.18); padding: 4px 8px; border-radius: 6px;"
                )
        else:
            self.top_bar.setStyleSheet(
                "QWidget#topBar { background: qlineargradient(x1:0, y1:0, x2:1, y2:0, stop:0 #1e3a8a, stop:1 #0284c7); "
                "border: 1px solid #0284c7; border-radius: 10px; padding: 4px 6px; } "
                + glass_btn_qss
            )
            if hasattr(self, "lbl_store_name"):
                self.lbl_store_name.setStyleSheet(
                    "color: #ffffff; font-size: 14px; font-weight: bold; "
                    "background: rgba(255,255,255,0.18); border: 1px solid rgba(255,255,255,0.32); "
                    "border-radius: 7px; padding: 4px 10px;"
                )
            if hasattr(self, "lbl_live_clock"):
                self.lbl_live_clock.setStyleSheet(
                    "color: #ffffff; font-size: 12px; font-weight: bold; "
                    "background: rgba(255,255,255,0.14); border: 1px solid rgba(255,255,255,0.24); padding: 4px 8px; border-radius: 6px;"
                )
            if hasattr(self, "lbl_active_user"):
                self.lbl_active_user.setStyleSheet(
                    "color: #fef08a; font-size: 12px; font-weight: bold; "
                    "background: rgba(255,255,255,0.16); border: 1px solid rgba(255,255,255,0.26); padding: 4px 8px; border-radius: 6px;"
                )

    def _polish_buttons_and_grids(self):
        """Enforce uniform button spacing/roles, combo sizing, and proportional grid columns (REQ-08, REQ-09, REQ-16)."""
        protected_names = {
            "hoverSidebarItem",
            "licenseBannerButton",
            "btnSettingsLicense",
            "collapsibleSectionHeader",
            "btnTopExport",
            "btnTopTheme",
            "btnTopWidth",
            "btnTopUser",
        }
        for btn in self.findChildren(QPushButton):
            btn.setCursor(Qt.PointingHandCursor)
            txt = str(btn.text() or "").strip()
            obj = btn.objectName()
            if obj not in protected_names:
                if any(tok in txt for tok in ("حذف", "❌", "🗑", "برگشت خورد")):
                    btn.setObjectName("btnDanger")
                elif any(tok in txt for tok in ("اقلام فاکتور", "افزودن به فاکتور", "افزودن به پیش فاکتور", "افزودن به پیش‌فاکتور", "افزودن به لیست", "📋", "سبد")):
                    btn.setObjectName("btnWarning")
                elif any(tok in txt for tok in ("ویرایش", "✏️")):
                    btn.setObjectName("btnEdit")
                elif any(tok in txt for tok in ("چاپ", "Print", "پیش‌نمایش", "خروجی", "Word", "PDF", "🖨️", "📄")):
                    btn.setObjectName("btnPurple")
                elif any(tok in txt for tok in ("افزودن", "ثبت", "تأیید", "وصول", "ذخیره", "➕", "💾", "✅")):
                    btn.setObjectName("btnSuccess")
                elif not obj and any(tok in txt for tok in ("پاک", "انصراف", "بازگشت", "تغییر نام", "انتقال")):
                    btn.setObjectName("btnSecondary")
            if obj == "hoverSidebarItem":
                btn.setToolTip("")
            elif not btn.toolTip().strip() and txt:
                clean_lbl = txt.lstrip("➕✏️🗑️💾✅❌🧹🖨️📄📝📑📦🔧🔑📤📥🗂️⬆️⬇️🔍🔄🔒☀️🌙↔️ ").strip() or txt
                btn.setToolTip(f"{clean_lbl}")

        for cb in self.findChildren(QComboBox):
            try:
                cb.setSizeAdjustPolicy(QComboBox.AdjustToMinimumContentsLengthWithIcon)
                if cb.minimumContentsLength() != 6:
                    cb.setMinimumContentsLength(6)
                if cb.minimumHeight() < 28:
                    cb.setMinimumHeight(28)
                sp_cb = cb.sizePolicy()
                if sp_cb.horizontalPolicy() != QSizePolicy.Expanding:
                    cb.setSizePolicy(QSizePolicy.Expanding, sp_cb.verticalPolicy())
            except Exception:
                pass

        for hlay in self.findChildren(QHBoxLayout):
            try:
                btn_cnt = sum(
                    1 for idx in range(hlay.count())
                    if hlay.itemAt(idx) and isinstance(hlay.itemAt(idx).widget(), QPushButton)
                )
                if btn_cnt >= 2 and hlay.spacing() < 7:
                    hlay.setSpacing(8)
            except Exception:
                pass

        for grid in self.findChildren(QGridLayout):
            try:
                if grid.horizontalSpacing() < 8:
                    grid.setHorizontalSpacing(10)
                if grid.verticalSpacing() < 8:
                    grid.setVerticalSpacing(8)
                col_count = grid.columnCount()
                if col_count >= 4 and col_count % 2 == 0:
                    for c in range(col_count):
                        if c % 2 == 0:
                            grid.setColumnStretch(c, 0)
                        else:
                            grid.setColumnStretch(c, 1)
                            if grid.columnMinimumWidth(c) < 140:
                                grid.setColumnMinimumWidth(c, 140)
                            for r in range(grid.rowCount()):
                                it = grid.itemAtPosition(r, c)
                                w = it.widget() if it else None
                                if w is not None and not isinstance(w, QPushButton):
                                    wsp = w.sizePolicy()
                                    if wsp.horizontalPolicy() not in (QSizePolicy.Expanding, QSizePolicy.MinimumExpanding):
                                        w.setSizePolicy(QSizePolicy.Expanding, wsp.verticalPolicy())
            except Exception:
                pass

        st = self.style()
        if st is not None:
            for btn in self.findChildren(QPushButton):
                st.unpolish(btn)
                st.polish(btn)

    def _sort_table_by_header(self, table: QTableWidget, column: int):
        """Toggle ascending/descending sorting for the clicked table column."""
        if table is None or column < 0 or column >= table.columnCount():
            return
        is_same_column = getattr(table, "_last_sorted_column", None) == column
        last_order = getattr(table, "_last_sort_order", None)
        next_order = (
            Qt.DescendingOrder
            if is_same_column and last_order == Qt.AscendingOrder
            else Qt.AscendingOrder
        )
        table._last_sorted_column = column
        table._last_sort_order = next_order
        table.horizontalHeader().setSortIndicator(column, next_order)
        table.sortItems(column, next_order)

    def _add_scrollable_tab(self, tab: QWidget, title: str):
        """Wrap each page in a scroll area so compact windows never crush form controls."""
        tab.setMinimumWidth(940)
        scroll = SmoothScrollArea()
        scroll.setWidget(tab)
        return self.tabs.addTab(scroll, title)

    def _create_table_print_button(self, table, key: str) -> QPushButton:
        btn_print = QPushButton("🖨️ چاپ")
        btn_print.setObjectName("btnPurple")
        btn_print.setMinimumHeight(34)
        btn_print.setSizePolicy(QSizePolicy.Fixed, QSizePolicy.Fixed)
        btn_print.setToolTip("پیش‌نمایش و چاپ سیاه‌وسفید A4 / A5 ردیف‌های انتخاب‌شده")
        btn_print.clicked.connect(
            lambda _checked=False, print_key=key, target_table=table: self._handle_print_request(
                print_key, target_table
            )
        )
        self._table_print_buttons[key] = btn_print
        return btn_print

    @staticmethod
    def _get_selected_row_indices(table: QTableWidget) -> list[int]:
        if not qt_is_valid(table):
            return []
        rows = []
        sel_model = table.selectionModel()
        if sel_model is not None:
            rows = sorted({idx.row() for idx in sel_model.selectedRows() if not table.isRowHidden(idx.row())})
        if not rows:
            rows = sorted({item.row() for item in table.selectedItems() if not table.isRowHidden(item.row())})
        return rows

    def _build_print_shop_info(self) -> dict:
        return {
            "shop_name": (self.db.get_setting("shop_name", "فروشگاه دقیق") or "فروشگاه دقیق").strip(),
            "print_time": self.get_now_datetime_str(),
        }

    def _build_print_builder_for_selection(self, key: str, table: QTableWidget, selected_rows: list[int]):
        headers = [
            (table.horizontalHeaderItem(c).text() if table.horizontalHeaderItem(c) else f"ستون {c + 1}")
            for c in range(table.columnCount())
        ]
        matrix = [
            [
                strip_bidi_controls(table.item(r, c).text()) if table.item(r, c) else ""
                for c in range(table.columnCount())
            ]
            for r in selected_rows
        ]
        shop_info = self._build_print_shop_info()

        effective_kind = key
        rep_title = ""
        rep_summary = ""
        if key == "reports" and hasattr(self, "cb_rep_type"):
            rep_title = self.cb_rep_type.currentText().strip()
            rep_summary = strip_bidi_controls(self.lbl_rep_totals.text()) if hasattr(self, "lbl_rep_totals") else ""
            if rep_title.startswith("۱."):
                effective_kind = "sales"
            elif rep_title.startswith("۲."):
                effective_kind = "batches"
            elif rep_title.startswith("۱۲."):
                effective_kind = "service_records"

        if key == "proformas":
            pf_ids = []
            for row_vals in matrix:
                try:
                    pf_ids.append(int(row_vals[0]))
                except (TypeError, ValueError, IndexError):
                    pass
            records = []
            for pid in pf_ids:
                det = self.db.get_proforma_detail(pid)
                if not det:
                    continue
                for it in det.get("items", []):
                    item_kind = str(it.get("item_kind") or "product")
                    bm = " ".join(
                        v for v in (str(it.get("product_brand") or "").strip(), str(it.get("product_model") or "").strip())
                        if v
                    )
                    if item_kind == "service":
                        item_title = str(it.get("service_name") or it.get("service_type") or "خدمات").strip()
                    else:
                        item_title = bm or str(it.get("product_name") or it.get("product_code") or "کالا")
                    records.append({
                        "proforma_number": det.get("proforma_number") or "-",
                        "proforma_datetime": det.get("proforma_datetime") or "-",
                        "valid_until": det.get("valid_until") or "",
                        "customer_name": det.get("customer_name") or "",
                        "customer_phone": det.get("customer_phone") or "",
                        "seller_name": det.get("seller_name") or "",
                        "brand": str(it.get("product_brand") or "").strip() if item_kind != "service" else "",
                        "model": str(it.get("product_model") or "").strip() if item_kind != "service" else "",
                        "product_title": item_title,
                        "qty": int(it.get("qty") or 1),
                        "actual_unit_price": int(it.get("actual_unit_price") or 0),
                        "line_total": int(it.get("line_total") or 0),
                        "hdr_extra_cost_total": int(det.get("extra_cost_total") or 0),
                        "extra_cost_mode": str(det.get("extra_cost_mode") or "proportional"),
                        "notes": str(it.get("notes") or det.get("notes") or ""),
                    })
            spec = build_proforma_invoice_spec(records, shop_info)
            def _render_pf(is_a5=True, _spec=spec):
                return render_spec_to_html(_spec, is_a5=is_a5)
            _render_pf.spec = spec
            return spec.title, _render_pf

        if effective_kind == "sales":
            records = []
            if effective_kind == "sales":
                sale_ids = []
                for row_vals in matrix:
                    try:
                        sale_ids.append(int(row_vals[0]))
                    except (TypeError, ValueError, IndexError):
                        pass
                if sale_ids:
                    placeholders = ",".join("?" for _ in sale_ids)
                    with self.db.get_connection() as conn:
                        inv_rows = conn.execute(
                            f"SELECT DISTINCT invoice_number FROM sales WHERE id IN ({placeholders})",
                            sale_ids,
                        ).fetchall()
                        inv_nums = [str(ir[0]) for ir in inv_rows if ir[0]]
                        if inv_nums:
                            inv_marks = ",".join("?" for _ in inv_nums)
                            db_rows = conn.execute(
                                f"""
                                SELECT s.*, p.code AS p_code, p.name AS product_name, p.category, p.sub_category, p.brand, p.model,
                                       e.name AS emp_name,
                                       ih.extra_cost_total AS hdr_extra_cost_total,
                                       ih.extra_cost_mode AS hdr_extra_cost_mode,
                                       ih.total_amount AS hdr_total_amount,
                                       ih.paid_amount AS hdr_paid_amount
                                FROM sales s
                                JOIN products p ON s.product_id = p.id
                                LEFT JOIN employees e ON s.seller_employee_id = e.id
                                LEFT JOIN invoice_headers ih ON ih.invoice_kind='sale' AND ih.invoice_number=s.invoice_number
                                WHERE s.invoice_number IN ({inv_marks})
                                ORDER BY COALESCE(s.updated_at, s.created_at) DESC, s.id ASC
                                """,
                                inv_nums,
                            ).fetchall()
                        else:
                            db_rows = conn.execute(
                                f"""
                                SELECT s.*, p.code AS p_code, p.name AS product_name, p.category, p.sub_category, p.brand, p.model,
                                       e.name AS emp_name,
                                       ih.extra_cost_total AS hdr_extra_cost_total,
                                       ih.extra_cost_mode AS hdr_extra_cost_mode,
                                       ih.total_amount AS hdr_total_amount,
                                       ih.paid_amount AS hdr_paid_amount
                                FROM sales s
                                JOIN products p ON s.product_id = p.id
                                LEFT JOIN employees e ON s.seller_employee_id = e.id
                                LEFT JOIN invoice_headers ih ON ih.invoice_kind='sale' AND ih.invoice_number=s.invoice_number
                                WHERE s.id IN ({placeholders})
                                ORDER BY s.id ASC
                                """,
                                sale_ids,
                            ).fetchall()
                    for r in db_rows:
                        bm = " ".join(v for v in (str(r["brand"] or "").strip(), str(r["model"] or "").strip()) if v)
                        title = bm or str(r["product_name"] or r["p_code"] or "کالا")
                        war = (
                            f"{r['warranty_company']} ({r['warranty_end']})".strip(" ()")
                            if (r["warranty_company"] or r["warranty_end"])
                            else "ندارد"
                        )
                        records.append({
                            "invoice_number": r["invoice_number"],
                            "product_code": r["p_code"],
                            "brand": str(r["brand"] or "").strip(),
                            "model": str(r["model"] or "").strip(),
                            "product_title": title,
                            "specifications": r["specifications"] or "",
                            "colors_display": "، ".join(self._decode_colors(r["colors_json"])),
                            "serial_number": r["serial_number"] or "",
                            "qty": r["qty"],
                            "actual_unit_price": r["actual_unit_price"],
                            "total_discount": r["total_discount"],
                            "total_amount": r["total_amount"],
                            "paid_amount": r["paid_amount"],
                            "extra_cost_share": r["extra_cost_share"] if "extra_cost_share" in r.keys() else 0,
                            "hdr_extra_cost_total": r["hdr_extra_cost_total"] if "hdr_extra_cost_total" in r.keys() else None,
                            "hdr_extra_cost_mode": r["hdr_extra_cost_mode"] if "hdr_extra_cost_mode" in r.keys() else None,
                            "hdr_total_amount": r["hdr_total_amount"] if "hdr_total_amount" in r.keys() else None,
                            "hdr_paid_amount": r["hdr_paid_amount"] if "hdr_paid_amount" in r.keys() else None,
                            "settlement_status": r["settlement_status"],
                            "payment_type": r["payment_type"] if "payment_type" in r.keys() else "",
                            "settlement_subtype": r["settlement_subtype"] if "settlement_subtype" in r.keys() else "",
                            "check_due_date": r["check_due_date"] if "check_due_date" in r.keys() else "",
                            "check_status": r["check_status"] if "check_status" in r.keys() else "",
                            "sale_datetime": r["sale_datetime"],
                            "warranty_text": war,
                            "customer_name": r["customer_name"] or "",
                            "customer_phone": r["customer_phone"] or "",
                            "seller_name": r["emp_name"] or "",
                            "notes": r["notes"] or "",
                        })
            if not records:
                col_idx = {h: i for i, h in enumerate(headers)}
                def _pick(row_vals, names, default=""):
                    for nm in names:
                        if nm in col_idx and col_idx[nm] < len(row_vals):
                            return row_vals[col_idx[nm]]
                    return default
                def _to_int(val):
                    try:
                        return int(str(val or "0").replace(",", "").strip() or 0)
                    except (TypeError, ValueError):
                        return 0
                for row_vals in matrix:
                    records.append({
                        "invoice_number": _pick(row_vals, ("شماره فاکتور", "شماره فاکتور فروش", "شناسه فاکتور فروش")),
                        "product_code": _pick(row_vals, ("کد کالا",)),
                        "product_title": _pick(row_vals, ("مشخصات کالا", "نام و مشخصات کالا", "کالا / مدل")),
                        "specifications": _pick(row_vals, ("مشخصات فنی", "مشخصات فنی فروخته‌شده")),
                        "colors_display": _pick(row_vals, ("رنگ‌ها", "رنگ‌های فروخته‌شده")),
                        "serial_number": _pick(row_vals, ("شماره سریال", "شماره سریال فروخته‌شده")),
                        "qty": _to_int(_pick(row_vals, ("تعداد", "تعداد فروش"), "1")),
                        "actual_unit_price": _to_int(_pick(row_vals, ("قیمت فروش واحد",))),
                        "total_discount": 0,
                        "total_amount": _to_int(_pick(row_vals, ("مبلغ کل فاکتور",))),
                        "paid_amount": _to_int(_pick(row_vals, ("دریافتی", "مبلغ دریافتی", "دریافتی فروش"))),
                        "settlement_status": _pick(row_vals, ("وضعیت تسویه", "وضعیت تسویه فروش")),
                        "settlement_subtype": _pick(row_vals, ("نحوه تسویه", "نحوه تسویه فروش")),
                        "check_due_date": _pick(row_vals, ("سررسید چک", "سررسید چک فروش")),
                        "check_status": _pick(row_vals, ("وضعیت چک", "وضعیت چک فروش")),
                        "sale_datetime": _pick(row_vals, ("تاریخ و ساعت", "تاریخ و ساعت فروش")),
                        "warranty_text": _pick(row_vals, ("گارانتی", "گارانتی و انقضا"), "ندارد"),
                        "customer_name": _pick(row_vals, ("خریدار", "نام مشتری")),
                        "customer_phone": _pick(row_vals, ("شماره تماس مشتری",)),
                        "seller_name": _pick(row_vals, ("فروشنده",)),
                        "notes": "",
                    })
            spec = build_sales_invoice_spec(records, shop_info)
            def _render_sales(is_a5=True, _spec=spec):
                return render_spec_to_html(_spec, is_a5=is_a5)
            _render_sales.spec = spec
            return spec.title, _render_sales

        if effective_kind == "batches":
            records = []
            if effective_kind == "batches":
                batch_ids = []
                for row_vals in matrix:
                    try:
                        batch_ids.append(int(row_vals[0]))
                    except (TypeError, ValueError, IndexError):
                        pass
                if batch_ids:
                    placeholders = ",".join("?" for _ in batch_ids)
                    with self.db.get_connection() as conn:
                        inv_rows = conn.execute(
                            f"""SELECT DISTINCT TRIM(COALESCE(NULLIF(TRIM(purchase_invoice_code), ''), invoice_number, '')) AS inv
                                FROM batches WHERE id IN ({placeholders})""",
                            batch_ids,
                        ).fetchall()
                        inv_codes = [str(ir["inv"] or "").strip() for ir in inv_rows if str(ir["inv"] or "").strip()]
                        if inv_codes:
                            inv_ph = ",".join("?" for _ in inv_codes)
                            db_rows = conn.execute(
                                f"""
                                SELECT b.*, p.code AS p_code, p.category, p.sub_category, p.brand, p.model,
                                       s.name AS sup_name,
                                       ih.extra_cost_total AS hdr_extra_cost_total,
                                       ih.extra_cost_mode AS hdr_extra_cost_mode,
                                       ih.total_amount AS hdr_total_amount,
                                       ih.paid_amount AS hdr_paid_amount
                                FROM batches b
                                JOIN products p ON b.product_id = p.id
                                LEFT JOIN suppliers s ON b.supplier_id = s.id
                                LEFT JOIN invoice_headers ih
                                  ON ih.invoice_kind='batch'
                                 AND ih.invoice_number=COALESCE(NULLIF(TRIM(b.purchase_invoice_code),''), NULLIF(TRIM(b.invoice_number),''), b.batch_code)
                                WHERE b.id IN ({placeholders})
                                   OR TRIM(COALESCE(NULLIF(TRIM(b.purchase_invoice_code), ''), b.invoice_number, '')) IN ({inv_ph})
                                ORDER BY COALESCE(b.updated_at, b.created_at) DESC, b.id ASC
                                """,
                                list(batch_ids) + inv_codes,
                            ).fetchall()
                        else:
                            db_rows = conn.execute(
                                f"""
                                SELECT b.*, p.code AS p_code, p.category, p.sub_category, p.brand, p.model,
                                       s.name AS sup_name,
                                       ih.extra_cost_total AS hdr_extra_cost_total,
                                       ih.extra_cost_mode AS hdr_extra_cost_mode,
                                       ih.total_amount AS hdr_total_amount,
                                       ih.paid_amount AS hdr_paid_amount
                                FROM batches b
                                JOIN products p ON b.product_id = p.id
                                LEFT JOIN suppliers s ON b.supplier_id = s.id
                                LEFT JOIN invoice_headers ih
                                  ON ih.invoice_kind='batch'
                                 AND ih.invoice_number=COALESCE(NULLIF(TRIM(b.purchase_invoice_code),''), NULLIF(TRIM(b.invoice_number),''), b.batch_code)
                                WHERE b.id IN ({placeholders})
                                ORDER BY b.id ASC
                                """,
                                batch_ids,
                            ).fetchall()
                    for r in db_rows:
                        tot_bill = r["unit_purchase_price"] * r["initial_qty"] + r["extra_cost_total"]
                        debt = receivable_balance(tot_bill, r["paid_amount"], r["settlement_status"])
                        records.append({
                            "batch_code": r["purchase_invoice_code"] or r["batch_code"],
                            "invoice_number": r["invoice_number"],
                            "purchase_date": r["purchase_date"],
                            "supplier_name": r["sup_name"] or r["supplier_name_snapshot"] or "-",
                            "product_title": (
                                " ".join(
                                    x for x in (str(r["brand"] or "").strip(), str(r["model"] or "").strip()) if x
                                ).strip()
                                or str(r["p_code"] or "-")
                            ),
                            "specs": r["final_specs"] or r["initial_specs"] or "",
                            "colors": "، ".join(self._decode_colors(r["colors_json"])),
                            "serials": r["serial_numbers"] or "",
                            "initial_qty": r["initial_qty"],
                            "unit_purchase_price": r["unit_purchase_price"],
                            "extra_cost_total": r["extra_cost_total"],
                            "hdr_extra_cost_total": r["hdr_extra_cost_total"] if "hdr_extra_cost_total" in r.keys() else None,
                            "hdr_extra_cost_mode": r["hdr_extra_cost_mode"] if "hdr_extra_cost_mode" in r.keys() else None,
                            "hdr_total_amount": r["hdr_total_amount"] if "hdr_total_amount" in r.keys() else None,
                            "hdr_paid_amount": r["hdr_paid_amount"] if "hdr_paid_amount" in r.keys() else None,
                            "total_bill": tot_bill,
                            "paid_amount": r["paid_amount"],
                            "remaining_bill": debt,
                            "settlement_status": r["settlement_status"],
                            "settlement_subtype": r["settlement_subtype"] if "settlement_subtype" in r.keys() else "",
                            "check_due_date": r["check_due_date"] if "check_due_date" in r.keys() else "",
                        })
            if not records:
                col_idx = {h: i for i, h in enumerate(headers)}
                def _pick_b(row_vals, names, default=""):
                    for nm in names:
                        if nm in col_idx and col_idx[nm] < len(row_vals):
                            return row_vals[col_idx[nm]]
                    return default
                def _to_int_b(val):
                    try:
                        return int(str(val or "0").replace(",", "").strip() or 0)
                    except (TypeError, ValueError):
                        return 0
                for row_vals in matrix:
                    records.append({
                        "batch_code": _pick_b(row_vals, ("شناسه فاکتور خرید", "کد محموله")),
                        "invoice_number": _pick_b(row_vals, ("شناسه فاکتور تأمین‌کننده", "شماره فاکتور", "شماره فاکتور خرید")),
                        "purchase_date": _pick_b(row_vals, ("تاریخ خرید",)),
                        "supplier_name": _pick_b(row_vals, ("تأمین‌کننده",)),
                        "product_title": _pick_b(row_vals, ("مشخصات کالا", "کالا و مدل", "کالا / مدل")),
                        "specs": _pick_b(row_vals, ("مشخصات فنی / توضیحات", "مشخصات فنی محموله")),
                        "colors": _pick_b(row_vals, ("رنگ‌های محموله",)),
                        "serials": _pick_b(row_vals, ("شماره سریال", "شماره سریال‌ها")),
                        "initial_qty": _to_int_b(_pick_b(row_vals, ("تعداد خرید", "تعداد اولیه"), "0")),
                        "unit_purchase_price": _to_int_b(_pick_b(row_vals, ("قیمت خرید واحد",))),
                        "extra_cost_total": _to_int_b(_pick_b(row_vals, ("هزینه جانبی کل", "هزینه جانبی محموله"))),
                        "total_bill": _to_int_b(_pick_b(row_vals, ("بهای کل محموله (تومان)",))),
                        "paid_amount": _to_int_b(_pick_b(row_vals, ("پرداخت‌شده", "پرداخت‌شده خرید"))),
                        "remaining_bill": _to_int_b(_pick_b(row_vals, ("مانده بدهی", "مانده بدهی خرید"))),
                        "settlement_status": _pick_b(row_vals, ("وضعیت تسویه", "وضعیت تسویه خرید")),
                        "settlement_subtype": _pick_b(row_vals, ("نحوه تسویه", "نحوه تسویه خرید")),
                        "check_due_date": _pick_b(row_vals, ("سررسید چک", "سررسید چک خرید")),
                    })
            spec = build_purchase_voucher_spec(records, shop_info)
            def _render_batch(is_a5=True, _spec=spec):
                return render_spec_to_html(_spec, is_a5=is_a5)
            _render_batch.spec = spec
            return spec.title, _render_batch

        if effective_kind in ("service_records", "upgrades"):
            col_idx = {h: i for i, h in enumerate(headers)}
            def _pick_s(row_vals, names, default=""):
                for nm in names:
                    if nm in col_idx and col_idx[nm] < len(row_vals):
                        return row_vals[col_idx[nm]]
                return default
            def _to_int_s(val):
                try:
                    return int(str(val or "0").replace(",", "").strip() or 0)
                except (TypeError, ValueError):
                    return 0
            records = []
            if effective_kind == "upgrades":
                for row_vals in matrix:
                    part_cost = _to_int_s(_pick_s(row_vals, ("بهای واحد قطعه",), "0"))
                    wage_unit = _to_int_s(_pick_s(row_vals, ("هزینه اضافه‌شده به هر واحد", "اجرت ارتقا", "اجرت واحد"), "0"))
                    records.append({
                        "upgrade_date": _pick_s(row_vals, ("تاریخ ارتقا",)),
                        "target_batch_code": _pick_s(row_vals, ("کد محموله کالا", "کد محموله هدف", "محموله هدف")),
                        "target_qty": _to_int_s(_pick_s(row_vals, ("تعداد کالا", "تعداد هدف"), "1")) or 1,
                        "part_desc": _pick_s(row_vals, ("قطعه مصرفی", "محموله/شرح قطعه", "شرح قطعه")),
                        "added_cost_unit": wage_unit + part_cost if part_cost and "اجرت واحد" in col_idx else wage_unit,
                        "technician_name": _pick_s(row_vals, ("مسئول ارتقا", "مسئول / تکنسین", "تکنسین / کاربر")),
                        "new_specs": _pick_s(row_vals, ("مشخصات جدید",)),
                        "notes": _pick_s(row_vals, ("توضیحات",)),
                    })
                spec = build_service_or_upgrade_spec("upgrades", records, shop_info)
                def _render_upg(is_a5=True, _spec=spec):
                    return render_spec_to_html(_spec, is_a5=is_a5)
                _render_upg.spec = spec
                return spec.title, _render_upg
            if effective_kind == "service_records":
                srv_ids = []
                for row_vals in matrix:
                    try:
                        srv_ids.append(int(row_vals[0]))
                    except (TypeError, ValueError, IndexError):
                        pass
                if srv_ids:
                    placeholders = ",".join("?" for _ in srv_ids)
                    with self.db.get_connection() as conn:
                        inv_rows = conn.execute(
                            f"SELECT DISTINCT TRIM(COALESCE(invoice_number, '')) AS inv FROM service_records WHERE id IN ({placeholders})",
                            srv_ids,
                        ).fetchall()
                        inv_codes = [str(ir["inv"] or "").strip() for ir in inv_rows if str(ir["inv"] or "").strip()]
                        if inv_codes:
                            inv_ph = ",".join("?" for _ in inv_codes)
                            srv_db_rows = conn.execute(
                                f"""
                                SELECT sr.*, e.name AS emp_name, tech.name AS tech_name,
                                       ih.extra_cost_total AS hdr_extra_cost_total,
                                       ih.extra_cost_mode AS hdr_extra_cost_mode,
                                       ih.total_amount AS hdr_total_amount,
                                       ih.paid_amount AS hdr_paid_amount
                                FROM service_records sr
                                LEFT JOIN employees e ON sr.seller_employee_id = e.id
                                LEFT JOIN employees tech ON sr.technician_employee_id = tech.id
                                LEFT JOIN invoice_headers ih ON ih.invoice_kind='service' AND ih.invoice_number=sr.invoice_number
                                WHERE sr.id IN ({placeholders}) OR TRIM(COALESCE(sr.invoice_number, '')) IN ({inv_ph})
                                ORDER BY COALESCE(sr.updated_at, sr.created_at) DESC, sr.id ASC
                                """,
                                list(srv_ids) + inv_codes,
                            ).fetchall()
                        else:
                            srv_db_rows = conn.execute(
                                f"""
                                SELECT sr.*, e.name AS emp_name, tech.name AS tech_name,
                                       ih.extra_cost_total AS hdr_extra_cost_total,
                                       ih.extra_cost_mode AS hdr_extra_cost_mode,
                                       ih.total_amount AS hdr_total_amount,
                                       ih.paid_amount AS hdr_paid_amount
                                FROM service_records sr
                                LEFT JOIN employees e ON sr.seller_employee_id = e.id
                                LEFT JOIN employees tech ON sr.technician_employee_id = tech.id
                                LEFT JOIN invoice_headers ih ON ih.invoice_kind='service' AND ih.invoice_number=sr.invoice_number
                                WHERE sr.id IN ({placeholders})
                                ORDER BY COALESCE(sr.updated_at, sr.created_at) DESC, sr.id ASC
                                """,
                                srv_ids,
                            ).fetchall()
                    for sr in srv_db_rows:
                        records.append({
                            "invoice_number": sr["invoice_number"],
                            "service_datetime": sr["service_datetime"],
                            "service_type": sr["service_type"],
                            "service_name": sr["service_name"],
                            "customer_name": sr["customer_name"] or "-",
                            "customer_phone": sr["customer_phone"] if "customer_phone" in sr.keys() else "",
                            "technician_name": (sr["tech_name"] if "tech_name" in sr.keys() else None) or sr["emp_name"] or "-",
                            "service_fee": sr["service_fee"],
                            "paid_amount": sr["paid_amount"],
                            "hdr_extra_cost_total": sr["hdr_extra_cost_total"] if "hdr_extra_cost_total" in sr.keys() else None,
                            "hdr_extra_cost_mode": sr["hdr_extra_cost_mode"] if "hdr_extra_cost_mode" in sr.keys() else None,
                            "hdr_total_amount": sr["hdr_total_amount"] if "hdr_total_amount" in sr.keys() else None,
                            "hdr_paid_amount": sr["hdr_paid_amount"] if "hdr_paid_amount" in sr.keys() else None,
                            "settlement_status": sr["settlement_status"],
                            "settlement_subtype": sr["settlement_subtype"] if "settlement_subtype" in sr.keys() else "",
                            "check_due_date": sr["check_due_date"] if "check_due_date" in sr.keys() else "",
                            "description": sr["description"] or "",
                        })
            if not records:
                for row_vals in matrix:
                    records.append({
                        "invoice_number": _pick_s(row_vals, ("شناسه فاکتور خدمت", "شماره فاکتور")),
                        "service_datetime": _pick_s(row_vals, ("تاریخ و ساعت",)),
                        "service_type": _pick_s(row_vals, ("نوع خدمت",)),
                        "service_name": _pick_s(row_vals, ("عنوان خدمت", "نام خدمت")),
                        "customer_name": _pick_s(row_vals, ("مشتری", "نام مشتری")),
                        "technician_name": _pick_s(row_vals, ("کارشناس / تکنسین", "مسئول خدمت")),
                        "service_fee": _to_int_s(_pick_s(row_vals, ("اجرت دریافتی", "هزینه خدمت (تومان)"))),
                        "paid_amount": _to_int_s(_pick_s(row_vals, ("دریافتی", "مبلغ دریافتی"))),
                        "settlement_status": _pick_s(row_vals, ("وضعیت تسویه",)),
                        "settlement_subtype": _pick_s(row_vals, ("نحوه تسویه",)),
                        "check_due_date": _pick_s(row_vals, ("سررسید چک",)),
                        "description": _pick_s(row_vals, ("شرح خدمت", "شرح خدمات", "توضیحات")),
                    })
            spec = build_service_or_upgrade_spec("services", records, shop_info)
            def _render_srv(is_a5=True, _spec=spec):
                return render_spec_to_html(_spec, is_a5=is_a5)
            _render_srv.spec = spec
            return spec.title, _render_srv

        chart_bytes = None
        if effective_kind == "charts" and hasattr(self, "chart_canvas") and self.chart_canvas is not None:
            try:
                chart_bytes = self.chart_canvas.render_png_bytes(width=2400, height=1150, print_bw=True)
            except Exception:
                chart_bytes = None
        spec = build_section_table_spec(
            effective_kind,
            headers,
            matrix,
            report_title=rep_title,
            summary_text=rep_summary,
            chart_png_bytes=chart_bytes,
            shop_info=shop_info,
        )
        spec.calendar_mode = self.get_active_calendar()
        def _render_sec(is_a5=True, _spec=spec):
            return render_spec_to_html(_spec, is_a5=is_a5)
        _render_sec.spec = spec
        return spec.title, _render_sec

    def _print_detail_table(self, table: QTableWidget, section_key: str, title: str, banner_label=None):
        """Open A5/A4 Print Preview & Word Export for supplier/customer ledger detail tables (REQ-07)."""
        if not self._require_license_feature("print_invoices"):
            return None
        row_count = table.rowCount()
        if row_count <= 0:
            QMessageBox.information(self, "چاپ", "داده‌ای برای چاپ در این جدول وجود ندارد.")
            return None
        selected = self._get_selected_row_indices(table)
        target_rows = selected if selected else list(range(row_count))
        headers = [
            (table.horizontalHeaderItem(c).text() if table.horizontalHeaderItem(c) else "")
            for c in range(table.columnCount())
        ]
        matrix = [
            [
                (table.item(r, c).text() if table.item(r, c) else "")
                for c in range(table.columnCount())
            ]
            for r in target_rows
        ]
        summary_text = banner_label.text().strip() if banner_label is not None else ""
        spec = build_section_table_spec(
            section_key,
            headers,
            matrix,
            report_title=title,
            summary_text=summary_text,
            shop_info=self._build_print_shop_info(),
        )
        spec.calendar_mode = self.get_active_calendar()
        def _render_sec(is_a5=True, _spec=spec):
            return render_spec_to_html(_spec, is_a5=is_a5)
        _render_sec.spec = spec
        dlg = PrintPreviewDialog(
            _render_sec,
            title=f"پیش‌نمایش چاپ — {spec.title}",
            default_paper="A5",
            word_export_guard=lambda: self._require_license_feature("word_export"),
            parent=self,
        )
        dlg.exec()
        return dlg

    def _handle_print_request(self, key: str, table: QTableWidget):
        if not self._require_license_feature("print_invoices"):
            return None
        selected_rows = self._get_selected_row_indices(table)
        if not selected_rows:
            QMessageBox.information(
                self, "چاپ", "لطفاً حداقل یک ردیف را از جدول انتخاب کنید."
            )
            return None
        title, builder = self._build_print_builder_for_selection(key, table, selected_rows)
        dlg = PrintPreviewDialog(
            builder,
            title=f"پیش‌نمایش چاپ — {title}",
            default_paper="A5",
            word_export_guard=lambda: self._require_license_feature("word_export"),
            parent=self,
        )
        apply_dialog_theme(dlg, self.db.cfg.get("theme", "light") == "dark")
        self._last_print_preview_dialog = dlg
        dlg.exec()
        return dlg

    def _add_table_search(self, parent_layout, table, key, placeholder):
        """Place search bar & print button spanning flush from Print button to adjacent control."""
        is_card_vbox = isinstance(parent_layout, QVBoxLayout)
        search = SmartLineEdit(placeholder)
        search.setMinimumHeight(34)
        search.setMinimumWidth(140)
        search.setMaximumWidth(16777215)
        search.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Fixed)
        search.setToolTip("جست‌وجو در تمام ستون‌های جدول")
        search.setClearButtonEnabled(True)

        debounce_timer = QTimer(search)
        debounce_timer.setSingleShot(True)
        debounce_timer.setInterval(180)
        debounce_timer.timeout.connect(
            lambda target=table, field=search: self._filter_table_rows(target, field.text())
        )

        def _on_search_changed(query, target=table, timer=debounce_timer):
            if target.rowCount() > 500:
                timer.start()
            else:
                timer.stop()
                self._filter_table_rows(target, query)

        search.textChanged.connect(_on_search_changed)
        btn_print = self._create_table_print_button(table, key)
        if is_card_vbox:
            # Under Qt.RightToLeft, index 0 (search) sits on visual right and last item (btn_print) sits on visual LEFT.
            search_row = QHBoxLayout()
            search_row.setSpacing(6)
            search_row.addWidget(search, 1)
            search_row.addWidget(btn_print, 0)
            parent_layout.addLayout(search_row)
        else:
            # Remove trailing addStretch() items so the expanding search bar fills edge-to-edge cleanly.
            while parent_layout.count() > 0:
                last_item = parent_layout.itemAt(parent_layout.count() - 1)
                if last_item is not None and last_item.spacerItem() is not None and last_item.widget() is None:
                    parent_layout.takeAt(parent_layout.count() - 1)
                else:
                    break
            parent_layout.addWidget(search, 1)
            parent_layout.addWidget(btn_print, 0)
        self._table_search_fields[table] = search
        setattr(self, f"ed_search_{key}", search)
        return search

    def _set_generated_code_placeholder(self, edit, table, column, prefix, start_num=1001):
        """Show the next code as a hint; keep the actual field empty for DB allocation."""
        edit.clear()
        edit.setPlaceholderText(
            self.db.generate_next_code(table, column, prefix, start_num)
        )

    def _format_specs_for_display(self, specs, category=""):
        """Render specification values in logical order, supporting @parent titles."""
        definitions = self.catalog_config.get("attributes", {}).get(category or "", [])
        definitions_by_name = {
            str(item.get("name") or "").strip(): item
            for item in definitions
            if isinstance(item, dict) and str(item.get("name") or "").strip()
        }

        rendered = {}
        order = []
        deferred_children = []
        for raw_key, raw_value in (specs or {}).items():
            key = str(raw_key).strip()
            value = str(raw_value or "").strip()
            if not key or not value:
                continue
            definition = definitions_by_name.get(key, {})
            title = str(
                definition.get("display_name") or definition.get("label") or ""
            ).strip()
            if title.startswith("@"):
                reference = title[1:].strip()
                if reference:
                    deferred_children.append((reference, value))
                continue
            if key not in rendered:
                order.append(key)
                rendered[key] = value
            else:
                rendered[key] = f"{rendered[key]} {value}".strip()

        # Process child attributes after their parent values so the combined text
        # is stable even when JSON property order differs.
        for reference, child_value in deferred_children:
            if reference not in rendered:
                rendered[reference] = child_value
                order.append(reference)
            else:
                rendered[reference] = f"{rendered[reference]} {child_value}".strip()

        pieces = []
        for key in order:
            definition = definitions_by_name.get(key, {})
            title = str(definition.get("label") or key).strip()
            if key in ("Specs", "specs") or title in ("Specs", "specs"):
                title = "مشخصات"
            elif title.startswith("@") or not title:
                title = key
            pieces.append(f"{title}: {rendered[key]}")
        return " | ".join(pieces)

    def _format_specs_for_tooltip(self, specs, category=""):
        definitions = self.catalog_config.get("attributes", {}).get(category or "", [])
        display_names = {
            item.get("name"): (item.get("display_name") or item.get("label") or item.get("name"))
            for item in definitions
            if isinstance(item, dict) and item.get("name")
        }
        rendered = self._format_specs_for_display(specs, category)
        unique_lines = []
        seen = set()
        for line in rendered.replace(" | ", "\n").splitlines():
            clean_line = line.strip()
            key = normalize_catalog_label(clean_line)
            if clean_line and key and key not in seen:
                seen.add(key)
                unique_lines.append(clean_line)
        return "\n".join(unique_lines)

    def _filter_table_rows(self, table, query):
        query = normalize_digits(str(query or "")).strip().casefold()
        for row in range(table.rowCount()):
            if not query:
                table.setRowHidden(row, False)
                continue
            values = []
            for column in range(table.columnCount()):
                item = table.item(row, column)
                if item:
                    values.append(strip_bidi_controls(item.text()))
                    values.append(strip_bidi_controls(item.toolTip()))
            haystack = normalize_digits(" ".join(values)).casefold()
            table.setRowHidden(row, query not in haystack)

    def _on_tab_bar_clicked(self, index: int):
        if 0 <= index < len(self._TAB_MODULES):
            module = self._TAB_MODULES[index]
            lic_feature = TAB_MODULE_TO_FEATURE.get(module, module)
            if not self._is_license_feature_enabled(lic_feature):
                self._show_license_locked_dialog(lic_feature)

    def _open_license_dialog(self):
        icon_path = resource_path("assets/daqiq_logo.svg")
        if not os.path.exists(icon_path):
            icon_path = resource_path("assets/daqiq_logo.png")
        service = getattr(self, "license_service", None) or LicenseService(app_version=APP_VERSION)
        dark = self.db.cfg.get("theme", "light") == "dark" if hasattr(self, "db") and self.db else False
        dlg = LicenseDialog(service, parent=self, icon_path=icon_path, is_dark_theme=dark, is_startup_gate=False)
        dlg.exec()
        if hasattr(self, "db") and self.db:
            new_theme = "dark" if dlg.is_dark_theme else "light"
            if self.db.cfg.get("theme", "light") != new_theme:
                self.db.cfg["theme"] = new_theme
                save_app_config(self.db.cfg)
                self._apply_styles()
                self._style_top_bar()
                self._refresh_dashboard_card_styles()
                if hasattr(self, "btn_theme"):
                    self.btn_theme.setText("☀️ حالت روشن" if new_theme == "dark" else "🌙 حالت تاریک")
        self._update_license_banner()
        self._apply_employee_permissions(select_first_unlocked=False)

    def _on_main_tab_changed(self, index):
        if 0 <= index < len(self._TAB_MODULES):
            module = self._TAB_MODULES[index]
            lic_feature = TAB_MODULE_TO_FEATURE.get(module, module)
            if not self._is_license_feature_enabled(lic_feature):
                self._select_first_unlocked_tab()
                self._show_license_locked_dialog(lic_feature)
                return
        if index == getattr(self, "_settings_tab_index", -1):
            if getattr(self, "_settings_snapshot", None) is None:
                self._settings_snapshot = SettingsSnapshot(self)
            self._load_general_settings_form()
            if hasattr(self, "_catalog_settings_state") and self._catalog_settings_state is not None:
                self._catalog_settings_state.restore_to_window(self)
        else:
            if hasattr(self, "_catalog_settings_state") and self._catalog_settings_state is not None:
                self._catalog_settings_state.capture_from_window(self)
        for cb in (
            getattr(self, "cb_batch_buyer", None),
            getattr(self, "cb_sale_seller", None),
            getattr(self, "cb_pf_seller", None),
            getattr(self, "cb_srv_seller", None),
            getattr(self, "cb_upg_tech", None),
        ):
            if cb is not None and cb.currentIndex() == -1:
                self._select_default_operator(cb)

    def _on_catalog_subtab_changed(self, index):
        if hasattr(self, "_catalog_settings_state") and self._catalog_settings_state is not None:
            if index == 0:
                self._catalog_settings_state.restore_to_window(self)
            else:
                self._catalog_settings_state.capture_from_window(self)

    def _rollback_settings(self):
        """Rollback all settings to initial snapshot (Memento pattern), collapse sections, and navigate to Dashboard."""
        self._staged_db_password_action = None
        self._staged_db_startup_prompt = None
        self._refresh_db_password_status()
        if hasattr(self, "_settings_snapshot") and self._settings_snapshot is not None:
            self._settings_snapshot.restore(self)
            self._settings_snapshot = None
        else:
            self._load_general_settings_form()
            self._catalog_settings_state = CatalogSettingsState()
        self.tabs.setCurrentIndex(0)

    def _populate_table_safely(self, table: QTableWidget, rows_data: list, highlight_col=None):
        """
        بند ۱۰ و ۱۱: پر کردن امن جداول با غیرفعال کردن موقت SortingEnabled و UpdatesEnabled
        (رفع کامل باگ خالی افتادن سطرهای جدول در داشبورد، کاربران و سایر تب‌ها)
        و افزودن Tooltip روی تک‌تک سلول‌ها برای خوانایی در صفحات کوچک.
        """
        table.setSortingEnabled(False)
        table.setUpdatesEnabled(False)
        try:
            table.clearContents()
            table.setRowCount(len(rows_data))
            col_count = max(table.columnCount(), len(rows_data[0]) if rows_data else 0)
            hdr = table.horizontalHeader()
            if hdr is not None:
                hdr.setDefaultAlignment(Qt.AlignCenter)
            col_meta = []
            for c_idx in range(col_count):
                header_item = table.horizontalHeaderItem(c_idx)
                if header_item is not None:
                    header_item.setTextAlignment(Qt.AlignCenter)
                header_text = header_item.text() if header_item else ""
                col_meta.append((
                    ("تخفیف" in header_text or "تشدید" in header_text),
                    "بدهی" in header_text,
                    ("طلب" in header_text or "مطالبات" in header_text),
                    (
                        "مانده حساب" in header_text
                        or "مانده تسویه‌نشده" in header_text
                        or "مانده تسویه نشده" in header_text
                        or "مانده بدهی" in header_text
                        or "مانده قسط" in header_text
                        or "مانده طلب" in header_text
                    ),
                    ("سود" in header_text and "درصد" not in header_text),
                ))

            red_brush = QColor("#dc2626")
            green_brush = QColor("#059669")
            for r_idx, row_values in enumerate(rows_data):
                row_kind = str(row_values[0] if row_values else "")
                is_payable_row = ("بدهی" in row_kind or "خرید محموله" in row_kind)
                is_receivable_row = ("طلب" in row_kind or "فروش کالا" in row_kind or "فاکتور خدمات" in row_kind)
                for c_idx, val in enumerate(row_values):
                    text_val = "" if val is None else str(val)
                    display_text = strip_bidi_controls(text_val)
                    is_sign_col, debt_column, receivable_column, mixed_balance_column, profit_column = col_meta[c_idx]
                    signed_value = is_sign_col and text_val.startswith(("+", "-"))
                    if signed_value:
                        display_text = "\u200e" + display_text
                    item = _SmartSortTableItem(display_text)
                    item.setData(Qt.UserRole, _smart_table_sort_key(text_val))
                    item.setToolTip(display_text)
                    item.setTextAlignment(Qt.AlignCenter)

                    financial_value = _financial_number(text_val)
                    if financial_value == 0:
                        # Zero always keeps the active Light/Dark theme's neutral text color.
                        pass
                    elif financial_value is not None and financial_value < 0:
                        item.setForeground(red_brush)
                    elif (debt_column or mixed_balance_column or (mixed_balance_column and is_payable_row)) and financial_value is not None and financial_value > 0:
                        item.setForeground(red_brush)
                    elif (profit_column or is_sign_col or receivable_column or (mixed_balance_column and is_receivable_row)) and financial_value is not None and financial_value > 0:
                        item.setForeground(green_brush)
                    elif highlight_col is not None and c_idx == highlight_col:
                        is_dark = getattr(self, "is_dark_theme", False)
                        if text_val in ("ناموجود", "کم‌موجود", "برگشتی", "معوق (گذشته از سررسید)"):
                            item.setForeground(red_brush)
                        elif text_val in (
                            "تسویه شده", "تسویه‌شده", "تسویه نشده", "تسویه‌نشده",
                            "تسویه ناقص", "تسویه جزئی", "موعد پرداخت",
                            "تاخیر در پرداخت", "تأخیر در پرداخت",
                            "در انتظار وصول", "در انتظار پرداخت", "در انتظار سررسید",
                        ) or text_val.startswith("در انتظار"):
                            item.setForeground(QColor(get_status_color_hex(text_val, is_dark=is_dark)))
                        elif text_val.startswith("+"):
                            item.setForeground(green_brush)
                    table.setItem(r_idx, c_idx, item)
            table.setSortingEnabled(False)
            search = self._table_search_fields.get(table)
            if search is not None:
                self._filter_table_rows(table, search.text())
        finally:
            table.setUpdatesEnabled(True)

    # =========================================================================
    # ۱. تب داشبورد
    # =========================================================================
    def _init_tab_dashboard(self):
        tab = QWidget()
        layout = QVBoxLayout(tab)
        layout.setContentsMargins(12, 10, 12, 10)
        layout.setSpacing(10)

        cards_layout = QGridLayout()
        cards_layout.setHorizontalSpacing(10)
        cards_layout.setVerticalSpacing(10)
        self.lbl_dash_sales_today = self._make_stat_card(
            cards_layout, 0, 0, "فروش امروز (تومان)", "0", "primary"
        )
        self.lbl_dash_profit_today = self._make_stat_card(
            cards_layout, 0, 1, "سود فروش امروز (تومان)", "0", "success"
        )
        self.lbl_dash_count_today = self._make_stat_card(
            cards_layout, 0, 2, "تعداد فروش امروز", "0", "info"
        )
        self.lbl_dash_buy_today = self._make_stat_card(
            cards_layout, 0, 3, "خرید امروز (تومان)", "0", "warning"
        )
        self.lbl_dash_total_stock = self._make_stat_card(
            cards_layout, 1, 0, "کل موجودی انبار (عدد)", "0", "neutral"
        )
        self.lbl_dash_low_stock = self._make_stat_card(
            cards_layout, 1, 1, "کالاهای کم‌موجود", "0", "danger"
        )
        self.lbl_dash_unpaid_supplier = self._make_stat_card(
            cards_layout, 1, 2, "بدهی به تأمین‌کنندگان", "0", "rose"
        )
        self.lbl_dash_srv_profit = self._make_stat_card(
            cards_layout, 1, 3, "سود خدمات امروز", "0", "accent"
        )
        self.lbl_dash_cust_debt = self._make_stat_card(
            cards_layout, 2, 0, "مطالبات مشتریان و اقساط", "0", "warning"
        )
        self.lbl_dash_overdue_inst = self._make_stat_card(
            cards_layout, 2, 1, "اقساط سررسید گذشته", "0", "danger"
        )
        self.lbl_dash_recv_checks = self._make_stat_card(
            cards_layout, 2, 2, "چک‌های مشتریان در انتظار وصول", "0", "info"
        )
        self.lbl_dash_pay_checks = self._make_stat_card(
            cards_layout, 2, 3, "چک‌های پرداختی در انتظار وصول", "0", "rose"
        )
        layout.addLayout(cards_layout)

        split = QHBoxLayout()
        gb_low = QGroupBox("⚠️ هشدار موجودی (کالاهای نیازمند خرید مجدد)")
        gb_low.setLayoutDirection(Qt.RightToLeft)
        gb_low.setAlignment(Qt.AlignRight)
        l_low = QVBoxLayout(gb_low)
        self.tbl_dash_low = self._create_table(
            ["کد کالا", "شناسه فاکتور خرید", "مشخصات کالا", "مشخصات فنی", "موجودی فعلی", "حداقل موجودی", "وضعیت"]
        )
        self.tbl_dash_low.setMinimumHeight(290)
        self._add_table_search(
            l_low, self.tbl_dash_low, "dashboard_low",
            "🔍 جست‌وجو در هشدارهای موجودی..."
        )
        l_low.addWidget(self.tbl_dash_low)

        gb_emp = QGroupBox("👥 عملکرد فروشندگان")
        gb_emp.setLayoutDirection(Qt.RightToLeft)
        gb_emp.setAlignment(Qt.AlignRight)
        l_emp = QVBoxLayout(gb_emp)
        self.tbl_dash_emp = self._create_table(
            ["نام فروشنده", "تعداد فروش", "مبلغ کل فروش (تومان)", "تخفیف داده شده", "سود حاصل از فروش"]
        )
        self.tbl_dash_emp.setMinimumHeight(290)
        self._dashboard_permission_widgets = {
            "dashboard.metric.sales_today": self.lbl_dash_sales_today.parentWidget(),
            "dashboard.metric.profit_today": self.lbl_dash_profit_today.parentWidget(),
            "dashboard.metric.sales_count_today": self.lbl_dash_count_today.parentWidget(),
            "dashboard.metric.purchase_today": self.lbl_dash_buy_today.parentWidget(),
            "dashboard.metric.total_stock": self.lbl_dash_total_stock.parentWidget(),
            "dashboard.metric.low_stock_count": self.lbl_dash_low_stock.parentWidget(),
            "dashboard.metric.supplier_debt": self.lbl_dash_unpaid_supplier.parentWidget(),
            "dashboard.metric.service_profit_today": self.lbl_dash_srv_profit.parentWidget(),
        }
        self._add_table_search(
            l_emp, self.tbl_dash_emp, "dashboard_employees",
            "🔍 جست‌وجو در عملکرد کارکنان..."
        )
        l_emp.addWidget(self.tbl_dash_emp)
        self._dashboard_permission_widgets["dashboard.table.low_stock"] = gb_low
        self._dashboard_permission_widgets["dashboard.table.employee_performance"] = gb_emp

        split.addWidget(gb_low)
        split.addWidget(gb_emp)
        layout.addLayout(split)

        self._add_scrollable_tab(tab, "🏠 داشبورد")

    def _make_stat_card(self, grid, r, c, title, val, color):
        box = QGroupBox()
        box.setToolTip(title)
        v = QVBoxLayout(box)
        t = QLabel(title)
        t.setToolTip(title)
        lbl_val = QLabel(val)
        v.addWidget(t)
        v.addWidget(lbl_val)
        grid.addWidget(box, r, c)
        role = LEGACY_COLOR_TO_ROLE.get(str(color).lower(), str(color))
        self._dashboard_card_styles.append((box, t, lbl_val, role))
        self._refresh_dashboard_card_styles()
        return lbl_val

    # =========================================================================
    # ۲. تب مدیریت کالاها (بند ۱، ۲، ۳)
    # =========================================================================
    def _init_tab_products(self):
        tab = QWidget()
        layout = QVBoxLayout(tab)
        layout.setContentsMargins(12, 10, 12, 10)
        layout.setSpacing(8)
        self.selected_product_id = None
        self._selected_product_row_version = None

        top_split = QHBoxLayout()
        top_split.setAlignment(Qt.AlignTop)
        gb_form = QGroupBox("تعریف و ویرایش کالا")
        self.gb_prod_form = gb_form
        gb_form.setLayoutDirection(Qt.RightToLeft)
        gb_form.setAlignment(Qt.AlignRight)
        gb_form.setToolTip("بدون نیاز به نام دستی محصول؛ شناسایی خودکار با دسته‌بندی، زیرمجموعه، برند و مدل")
        f_layout = QGridLayout(gb_form)
        f_layout.setHorizontalSpacing(12)
        f_layout.setVerticalSpacing(12)
        f_layout.setContentsMargins(14, 20, 14, 14)
        f_layout.setColumnStretch(0, 0)
        f_layout.setColumnStretch(1, 1)

        self.ed_prod_code = SmartLineEdit("SKU-1001")
        self.ed_prod_code.setToolTip("در صورت خالی بودن، کد بعدی به‌صورت خودکار تخصیص می‌یابد.")
        self.ed_prod_serial = SmartLineEdit("")
        self.ed_prod_serial.setPlaceholderText("اسکن بارکدخوان یا تایپ شماره سریال...")
        self.ed_prod_serial.setToolTip("شماره سریال یا بارکد کالا را وارد کنید یا با بارکدخوان اسکن نمایید.")
        self.cb_prod_cat = SearchableComboBox()
        self.cb_prod_cat.setEditable(0)
        product_categories = list(self.catalog_config.get("categories") or [])
        self.cb_prod_cat.addItems(list(dict.fromkeys(product_categories)))
        self.cb_prod_cat.setToolTip("دسته‌بندی اصلی را از فهرست انتخاب کنید.")

        self.lbl_prod_sub = QLabel("زیرمجموعه:")
        self.lbl_prod_sub.setAlignment(Qt.AlignRight | Qt.AlignVCenter)
        self.cb_prod_sub = SearchableComboBox()
        self.cb_prod_sub.setToolTip("زیرمجموعه متناسب با دسته‌بندی اصلی را انتخاب کنید.")

        self.ed_prod_brand = SmartLineEdit("", all_caps=True)
        self.ed_prod_brand.setPlaceholderText("مثلاً ASUS, Lenovo, HP, Logitech...")
        self.ed_prod_model = SmartLineEdit("", all_caps=True)
        self.ed_prod_model.setPlaceholderText("مدل کالا (مثلاً G102, VivoBook 15...)")
        self.sp_prod_reorder = QSpinBox()
        self.sp_prod_reorder.setRange(0, 1000)
        self.sp_prod_reorder.setValue(int(self.db.cfg.get("default_min_inventory", 1)))
        self.sp_prod_reorder.setToolTip("اگر موجودی کالا به این عدد یا کمتر برسد، در داشبورد هشدار داده می‌شود")

        self.sp_prod_profit = QSpinBox()
        self.sp_prod_profit.setRange(0, 500)
        self.sp_prod_profit.setValue(
            int(float(self.db.cfg.get("default_profit_pct", 20)))
        )
        self.sp_prod_profit.setToolTip("درصد سود پیش‌فرض برای محاسبه قیمت فروش پیشنهادی این کالا")
        self.ed_prod_desc = SmartLineEdit("")
        self.ed_prod_desc.setPlaceholderText("توضیحات تکمیلی کالا...")

        for _w in (
            self.ed_prod_code, self.ed_prod_serial, self.cb_prod_cat, self.cb_prod_sub,
            self.ed_prod_brand, self.ed_prod_model, self.sp_prod_reorder, self.sp_prod_profit,
            self.ed_prod_desc,
        ):
            _w.setMinimumHeight(30)
            _w.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Fixed)

        for _r_idx, (_lbl_or_txt, _field_w) in enumerate((
            ("کد کالا (شناسه):", self.ed_prod_code),
            ("شماره سریال / بارکد:", self.ed_prod_serial),
            ("دسته‌بندی اصلی:", self.cb_prod_cat),
            (self.lbl_prod_sub, self.cb_prod_sub),
            ("برند کالا:", self.ed_prod_brand),
            ("مدل کالا:", self.ed_prod_model),
            ("حداقل موجودی (هشدار سفارش):", self.sp_prod_reorder),
            ("درصد سود پیشنهادی (%):", self.sp_prod_profit),
            ("توضیحات:", self.ed_prod_desc),
        )):
            _lbl_w = _lbl_or_txt if isinstance(_lbl_or_txt, QLabel) else QLabel(_lbl_or_txt)
            _lbl_w.setAlignment(Qt.AlignRight | Qt.AlignVCenter)
            _lbl_w.setLayoutDirection(Qt.RightToLeft)
            f_layout.addWidget(_lbl_w, _r_idx, 0, Qt.AlignRight | Qt.AlignVCenter)
            f_layout.addWidget(_field_w, _r_idx, 1)

        self.specs_widget = DynamicSpecsWidget(
            external_sub_combo=self.cb_prod_sub,
            external_sub_label=self.lbl_prod_sub,
        )
        self.cb_prod_cat.currentTextChanged.connect(self._configure_product_specs)
        self._configure_product_specs(self.cb_prod_cat.currentText())

        gb_form.adjustSize()
        balanced_h = max(412, gb_form.sizeHint().height() + 14)
        gb_form.setMinimumHeight(balanced_h)
        self.specs_widget.setMinimumHeight(balanced_h)

        top_split.addWidget(gb_form, 3)
        top_split.addWidget(self.specs_widget, 3)
        layout.addLayout(top_split, 0)

        btn_row = QHBoxLayout()
        btn_clear = QPushButton("پاک کردن فرم")
        btn_clear.setObjectName("btnSecondary")
        btn_clear.clicked.connect(self._clear_product_form)
        btn_add = QPushButton("➕ افزودن کالای جدید")
        btn_add.clicked.connect(self._save_new_product)
        btn_edit = QPushButton("✏️ ویرایش کالا")
        self.btn_prod_edit = btn_edit
        btn_edit.setObjectName("btnSuccess")
        btn_edit.setVisible(False)
        btn_edit.clicked.connect(self._update_selected_product)
        btn_del = QPushButton("🗑️ حذف کالا")
        self.btn_prod_del = btn_del
        btn_del.setObjectName("btnDanger")
        btn_del.setVisible(False)
        btn_del.clicked.connect(self._delete_selected_product)
        self.ed_prod_search = SmartLineEdit("🔍 جست‌وجوی کد کالا، دسته‌بندی، زیرگروه (مثلاً کیبورد)، برند یا مدل...")
        self.ed_prod_search.setMinimumHeight(34)
        self.ed_prod_search.setMinimumWidth(140)
        self.ed_prod_search.setMaximumWidth(16777215)
        self.ed_prod_search.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Fixed)
        self._prod_search_timer = QTimer(self.ed_prod_search)
        self._prod_search_timer.setSingleShot(True)
        self._prod_search_timer.setInterval(180)
        self._prod_search_timer.timeout.connect(self._refresh_products_table)

        def _on_prod_search_changed(_text):
            if hasattr(self, "tbl_products") and self.tbl_products.rowCount() > 500:
                self._prod_search_timer.start()
            else:
                self._prod_search_timer.stop()
                self._refresh_products_table()

        self.ed_prod_search.textChanged.connect(_on_prod_search_changed)

        self.tbl_products = self._create_table(
            [
                "شناسه",
                "کد کالا",
                "شماره سریال",
                "دسته‌بندی",
                "زیرمجموعه",
                "برند",
                "مدل",
                "مشخصات فنی",
                "موجودی کل",
                "تعداد فروش",
                "حداقل موجودی",
                "درصد سود (%)",
                "وضعیت موجودی",
                "توضیحات",
            ]
        )
        btn_row.addWidget(btn_clear)
        btn_row.addWidget(btn_add)
        btn_row.addWidget(btn_edit)
        btn_row.addWidget(btn_del)
        btn_row.addStretch()
        btn_row.addWidget(self.ed_prod_search, 1)
        btn_row.addWidget(self._create_table_print_button(self.tbl_products, "products"), 0)
        layout.addLayout(btn_row)

        self.tbl_products.setMinimumHeight(290)
        self.tbl_products.itemSelectionChanged.connect(
            lambda: (
                self.btn_prod_edit.setVisible(bool(self.tbl_products.selectedItems())),
                self.btn_prod_del.setVisible(bool(self.tbl_products.selectedItems())),
            )
        )
        self.tbl_products.itemSelectionChanged.connect(self._on_product_row_selected)
        layout.addWidget(self.tbl_products, 1)

        self._add_scrollable_tab(tab, "📦 مدیریت کالاها")

    def _clear_product_form(self):
        self.selected_product_id = None
        self._selected_product_row_version = None
        self._set_generated_code_placeholder(self.ed_prod_code, "products", "code", "SKU-")
        self.ed_prod_serial.clear()
        self.cb_prod_cat.setCurrentIndex(0)
        self._configure_product_specs(self.cb_prod_cat.currentText())
        self.ed_prod_brand.clear()
        self.ed_prod_model.clear()
        self.sp_prod_reorder.setValue(int(self.db.cfg.get("default_min_inventory", 1)))
        self.sp_prod_profit.setValue(int(float(self.db.cfg.get("default_profit_pct", 20))))
        self.ed_prod_desc.clear()
        if self.specs_widget.cb_sub is not None:
            self.specs_widget.cb_sub.setCurrentIndex(0)
        for widget in self.specs_widget.fields.values():
            if isinstance(widget, QComboBox):
                widget.setCurrentIndex(0)
            elif isinstance(widget, QLineEdit):
                widget.clear()
        self.tbl_products.clearSelection()

    def _save_new_product(self):
        if not self._require_license_write_allowed():
            return
        cat = self.cb_prod_cat.currentText().strip() or "سایر موارد"
        sub = self.specs_widget.get_sub_category()
        brand = self.ed_prod_brand.text().strip()
        model = self.ed_prod_model.text().strip()
        serial_number = self.ed_prod_serial.text().strip()
        specs_dict = self.specs_widget.get_specs_dict()
        if not brand and not model and sub == "سایر موارد":
            QMessageBox.warning(
                self,
                "نقص اطلاعات",
                "لطفاً حداقل یکی از موارد «زیرمجموعه»، «برند» یا «مدل» را وارد کنید.",
            )
            return
        try:
            code = self.ed_prod_code.text().strip()
            duplicate = None
            if code:
                with self.db.get_connection() as conn:
                    duplicate = conn.execute(
                        "SELECT id FROM products WHERE code=?", (code,)
                    ).fetchone()
            target_id = None
            if duplicate:
                msg = QMessageBox(self)
                msg.setWindowTitle("کد کالای تکراری")
                msg.setText(f"کد {code} قبلاً ثبت شده است. اطلاعات کالای قبلی جایگزین شود؟")
                btn_replace = msg.addButton("جایگزین کردن", QMessageBox.AcceptRole)
                msg.addButton("انصراف", QMessageBox.RejectRole)
                _center_message_buttons(msg)
                msg.exec()
                if msg.clickedButton() != btn_replace:
                    return
                target_id = int(duplicate["id"])
            args = (
                code or None, "", cat, sub, brand, model, specs_dict,
                self.ed_prod_desc.text().strip(),
                self.sp_prod_reorder.value(), self.sp_prod_profit.value(),
            )
            if target_id:
                self.db.update_product(target_id, *args, serial_number=serial_number)
            else:
                self.db.add_product(*args, serial_number=serial_number)
            self.refresh_all_data()
            self._clear_product_form()
        except Exception as e:
            QMessageBox.critical(self, "خطا در ثبت کالا", str(e))

    def _on_product_row_selected(self):
        items = self.tbl_products.selectedItems()
        if not items:
            return
        row = items[0].row()
        self.selected_product_id = int(self.tbl_products.item(row, 0).text())
        self.ed_prod_code.setText(self.tbl_products.item(row, 1).text())
        serial_txt = self.tbl_products.item(row, 2).text()
        self.ed_prod_serial.setText(serial_txt)
        cat_txt = self.tbl_products.item(row, 3).text()
        sub_txt = self.tbl_products.item(row, 4).text()
        if cat_txt and self.cb_prod_cat.findText(cat_txt) == -1:
            self.cb_prod_cat.addItem(cat_txt)
        self.cb_prod_cat.setCurrentText(cat_txt)
        self._configure_product_specs(cat_txt)
        self.specs_widget.set_sub_category(sub_txt)
        self.ed_prod_brand.setText(self.tbl_products.item(row, 5).text())
        self.ed_prod_model.setText(self.tbl_products.item(row, 6).text())
        self.sp_prod_reorder.setValue(int(self.tbl_products.item(row, 10).text()))
        self.sp_prod_profit.setValue(int(float(self.tbl_products.item(row, 11).text())))
        self.ed_prod_desc.setText(self.tbl_products.item(row, 13).text())

        with self.db.get_connection() as conn:
            r = conn.execute(
                "SELECT specs_json, serial_number, row_version FROM products WHERE id=?", (self.selected_product_id,)
            ).fetchone()
            if r:
                self._selected_product_row_version = int(r["row_version"]) if "row_version" in r.keys() else 1
                self.ed_prod_serial.setText(r["serial_number"] or "")
                if r["specs_json"]:
                    sp_data = json.loads(r["specs_json"])
                    sp_data.pop("رنگ", None)
                    self.specs_widget.set_specs_dict(sp_data)

    def _ask_concurrency_resolution(self, title: str, conflict: ConcurrencyConflictError, summary_lines: list = None) -> str:
        """Present a clear Persian modal choice when optimistic concurrency detects a concurrent edit."""
        msg = QMessageBox(self)
        msg.setWindowTitle(title)
        msg.setIcon(QMessageBox.Warning)
        msg.setLayoutDirection(Qt.RightToLeft)
        details = conflict.message_fa
        if summary_lines:
            details += "\n\n" + "\n".join(summary_lines)
        details += "\n\nآیا می‌خواهید اطلاعات جدید را بارگذاری کنید یا تغییرات فعلی خود را روی نسخه جدید اعمال کنید؟"
        msg.setText(details)
        btn_reload = msg.addButton("🔄 بارگذاری اطلاعات جدید", QMessageBox.AcceptRole)
        btn_overwrite = msg.addButton("✍️ اعمال تغییرات من روی نسخه جدید", QMessageBox.DestructiveRole)
        msg.addButton("انصراف", QMessageBox.RejectRole)
        _center_message_buttons(msg)
        msg.exec()
        clicked = msg.clickedButton()
        if clicked is btn_reload:
            return "reload"
        if clicked is btn_overwrite:
            return "overwrite"
        return "cancel"

    def _update_selected_product(self):
        if not self._require_license_write_allowed():
            return
        specs = self.specs_widget.get_specs_dict()
        if not self.selected_product_id:
            QMessageBox.warning(self, "انتخاب کالا", "ابتدا کالای موردنظر را از جدول انتخاب کنید.")
            return
        try:
            code = self.ed_prod_code.text().strip()
            serial_number = self.ed_prod_serial.text().strip()
            with self.db.get_connection() as conn:
                duplicate = conn.execute(
                    "SELECT id FROM products WHERE code=? AND id<>?",
                    (code, self.selected_product_id),
                ).fetchone()
            target_id = self.selected_product_id
            expected_rv = getattr(self, "_selected_product_row_version", None)
            if duplicate:
                msg = QMessageBox(self)
                msg.setWindowTitle("کد کالای تکراری")
                msg.setText(f"کد {code} قبلاً برای کالای دیگری ثبت شده است. اطلاعات همان کالا جایگزین شود؟")
                replace_btn = msg.addButton("جایگزین کردن", QMessageBox.AcceptRole)
                msg.addButton("انصراف", QMessageBox.RejectRole)
                _center_message_buttons(msg)
                msg.exec()
                if msg.clickedButton() != replace_btn:
                    return
                target_id = int(duplicate["id"])
                expected_rv = None
            cat_val = self.cb_prod_cat.currentText().strip() or "سایر موارد"
            sub_val = self.specs_widget.get_sub_category()
            brand_val = self.ed_prod_brand.text().strip()
            model_val = self.ed_prod_model.text().strip()
            desc_val = self.ed_prod_desc.text().strip()
            reorder_val = self.sp_prod_reorder.value()
            profit_val = self.sp_prod_profit.value()
            try:
                self.db.update_product(
                    target_id, code, "", cat_val, sub_val, brand_val, model_val,
                    specs, desc_val, reorder_val, profit_val,
                    serial_number=serial_number,
                    expected_row_version=expected_rv,
                )
            except ConcurrencyConflictError as conflict:
                live = conflict.live_row
                choice = self._ask_concurrency_resolution(
                    "تعارض ویرایش هم‌زمان کالا",
                    conflict,
                    [f"کد زنده: {live.get('code', '')} | عنوان زنده: {live.get('name', '')}"],
                )
                if choice == "reload":
                    self.refresh_all_data()
                    return
                if choice == "overwrite":
                    self.db.update_product(
                        target_id, code, "", cat_val, sub_val, brand_val, model_val,
                        specs, desc_val, reorder_val, profit_val,
                        serial_number=serial_number,
                        expected_row_version=conflict.actual_version,
                    )
                else:
                    return
            self.selected_product_id = target_id
            self.refresh_all_data()
            QMessageBox.information(self, "ذخیره شد", "اطلاعات کالا با موفقیت اصلاح شد.")
        except Exception as exc:
            QMessageBox.critical(self, "خطا در ویرایش کالا", str(exc))


    def _delete_selected_product(self):
        if not self._require_license_write_allowed():
            return
        ids = self._selected_row_ids(self.tbl_products)
        if not ids and self.selected_product_id:
            ids = [int(self.selected_product_id)]
        if not ids:
            return
        prompt = (
            "آیا از حذف این کالا اطمینان دارید؟"
            if len(ids) == 1
            else f"آیا از حذف {len(ids)} کالای انتخاب‌شده به همراه سوابق وابسته اطمینان دارید؟"
        )
        if _ask_yes_no(self, "تأیید حذف", prompt) is True:
            try:
                self.db.delete_products_batch(ids)
                self.refresh_all_data()
                self._clear_product_form()
            except Exception as e:
                QMessageBox.critical(self, "خطا در حذف", str(e))

    # =========================================================================
    # ۳. تب ثبت خرید و محموله‌ها (شامل انتخاب وضعیت تسویه - بند ۱۲)
    # =========================================================================
    def _build_extra_cost_control(self, price_input: PriceInput, on_mode_changed=None) -> tuple[QWidget, QComboBox]:
        """Build paired incidental-cost PriceInput + 3-mode selector hidden whenever value == 0."""
        wrap = QWidget()
        hl = QHBoxLayout(wrap)
        hl.setContentsMargins(0, 0, 0, 0)
        hl.setSpacing(6)
        cb_mode = QComboBox()
        cb_mode.setLayoutDirection(Qt.RightToLeft)
        cb_mode.addItem("تقسیم متناسب با ارزش کالا", "proportional")
        cb_mode.setItemData(
            0,
            "هزینه جانبی به نسبت ارزش کالا بین اقلام فاکتور تقسیم شده و در قیمت پیشنهادی لحاظ می‌شود.",
            Qt.ToolTipRole,
        )
        cb_mode.addItem("تقسیم مساوی", "equal")
        cb_mode.setItemData(
            1,
            "هزینه جانبی به طور مساوی بین اقلام/واحدها تقسیم شده و به قیمت پیشنهادی افزوده می‌شود.",
            Qt.ToolTipRole,
        )
        cb_mode.addItem("درج در فاکتور بدون افزایش قیمت", "separate")
        cb_mode.setItemData(
            2,
            "هزینه جانبی در فاکتور ثبت می‌شود بدون آنکه قیمت پیشنهادی کالا افزایش یابد.",
            Qt.ToolTipRole,
        )
        cb_mode.setToolTip(
            "نحوه محاسبه هزینه جانبی:\n"
            "• تقسیم متناسب با ارزش کالا (پیش‌فرض)\n"
            "• تقسیم مساوی\n"
            "• درج در فاکتور بدون افزایش قیمت"
        )
        cb_mode.setVisible(int(price_input.get_value() or 0) > 0)
        price_input.valueChanged.connect(lambda *_a: cb_mode.setVisible(int(price_input.get_value() or 0) > 0))
        if callable(on_mode_changed):
            cb_mode.currentIndexChanged.connect(lambda _i=0: on_mode_changed())
        hl.addWidget(price_input, 1)
        hl.addWidget(cb_mode, 1)
        return wrap, cb_mode

    def _populate_table_preserving_cart_selection(
        self, tbl, rows: list, editing_idx, update_btn=None, cancel_btn=None, dirty: bool = False
    ):
        """Rebuild a multi-item cart table without dropping the active selected/edited row."""
        keep_idx = editing_idx if (editing_idx is not None and 0 <= editing_idx < len(rows)) else None
        if not qt_is_valid(tbl):
            return keep_idx
        tbl.blockSignals(True)
        try:
            self._populate_table_safely(tbl, rows)
            if keep_idx is not None:
                tbl.setCurrentCell(keep_idx, 0)
                sel_m = tbl.selectionModel()
                if sel_m is not None and tbl.model() is not None:
                    sel_m.select(
                        tbl.model().index(keep_idx, 0),
                        QItemSelectionModel.ClearAndSelect | QItemSelectionModel.Rows,
                    )
        finally:
            tbl.blockSignals(False)
        show_actions = (keep_idx is not None) and bool(dirty)
        if qt_is_valid(update_btn):
            update_btn.setVisible(show_actions)
        if qt_is_valid(cancel_btn):
            cancel_btn.setVisible(show_actions)
        return keep_idx

    def _get_settlement_meta(self, kind: str) -> dict:
        store = getattr(self, "_settlement_dialog_meta", None)
        if store is None:
            store = {}
            self._settlement_dialog_meta = store
        return dict(store.get(kind) or {})

    def _set_settlement_meta(self, kind: str, detail: dict):
        store = getattr(self, "_settlement_dialog_meta", None)
        if store is None:
            store = {}
            self._settlement_dialog_meta = store
        if not detail:
            store[kind] = {}
            return
        pt = str(detail.get("payment_type") or "cash").strip().lower()
        sub_lbl = str(detail.get("settlement_subtype") or "").strip()
        if not sub_lbl:
            sub_lbl = "اقساطی" if pt == "installment" else ("چکی" if pt == "check" else "نقدی")
        inst_plan = detail.get("installment_plan")
        if not isinstance(inst_plan, dict) and pt == "installment":
            inst_plan = {
                "down_payment": int(detail.get("paid_amount") or 0),
                "count": max(1, int(detail.get("installment_count") or 4)),
                "interval_days": max(1, int(detail.get("installment_interval_days") or 30)),
                "start_due_date": str(detail.get("installment_start_due") or self.get_today_date_str()),
                "cal_type": self.get_active_calendar(),
                "first_installment_paid": bool(int(detail.get("first_installment_paid") or 0)),
            }
        store[kind] = {
            "settlement_status": str(detail.get("settlement_status") or "تسویه شده"),
            "settlement_subtype": sub_lbl,
            "payment_type": pt,
            "paid_amount": int(detail.get("paid_amount") or 0),
            "cash_due_date": str(detail.get("cash_due_date") or ""),
            "cash_finalized": bool(detail.get("cash_finalized", True)),
            "check_due_date": str(detail.get("check_due_date") or ""),
            "check_status": str(detail.get("check_status") or ("pending" if pt == "check" else "")),
            "checks": list(detail.get("checks") or []),
            "installment_plan": inst_plan,
            "split_breakdown": dict(detail.get("split_breakdown") or {}),
            "mixed_components": list(detail.get("mixed_components") or []),
            "variance_choice": str(detail.get("variance_choice") or ""),
        }

    def _open_settlement_dialog(self, kind: str, *, exec_dialog: bool = True):
        """Open dedicated Settlement & Paid-Amount pop-up dialog uniformly for batch/sale/pf/srv."""
        spec_map = {
            "batch": {
                "total_fn": self._batch_cart_grand_total,
                "cb_status": getattr(self, "cb_batch_status", None),
                "pr_paid": getattr(self, "pr_batch_paid", None),
                "is_purchase": True,
            },
            "sale": {
                "total_fn": self._sale_cart_grand_total,
                "cb_status": getattr(self, "cb_sale_status", None),
                "pr_paid": getattr(self, "pr_sale_paid", None),
                "is_purchase": False,
            },
            "pf": {
                "total_fn": self._pf_cart_grand_total,
                "cb_status": getattr(self, "cb_pf_status", None),
                "pr_paid": getattr(self, "pr_pf_paid", None),
                "is_purchase": False,
            },
            "srv": {
                "total_fn": self._srv_cart_fee_total,
                "cb_status": getattr(self, "cb_srv_status", None),
                "pr_paid": getattr(self, "pr_srv_paid", None),
                "is_purchase": False,
            },
        }
        cfg = spec_map.get(kind)
        if not cfg:
            return None
        prev_meta = self._get_settlement_meta(kind)
        inst_plan = prev_meta.get("installment_plan") if isinstance(prev_meta.get("installment_plan"), dict) else {}
        dlg = SettlementConfigDialog(
            self.db,
            total_amount=int(cfg["total_fn"]() or 0),
            settlement_status=(cfg["cb_status"].currentText() if cfg["cb_status"] else "تسویه شده"),
            settlement_subtype=prev_meta.get("settlement_subtype", "نقدی"),
            paid_amount=(cfg["pr_paid"].get_value() if cfg["pr_paid"] else 0),
            cash_due_date=prev_meta.get("cash_due_date", ""),
            cash_finalized=prev_meta.get("cash_finalized", True),
            check_due_date=prev_meta.get("check_due_date", ""),
            check_status=prev_meta.get("check_status", "pending"),
            installment_count=max(1, int(inst_plan.get("count") or 4)),
            installment_interval=max(1, int(inst_plan.get("interval_days") or 30)),
            installment_start=str(inst_plan.get("start_due_date") or ""),
            first_installment_paid=bool(inst_plan.get("first_installment_paid", True)),
            checks_list=prev_meta.get("checks"),
            split_breakdown=prev_meta.get("split_breakdown"),
            mixed_components=prev_meta.get("mixed_components"),
            variance_choice=prev_meta.get("variance_choice", ""),
            is_purchase=cfg["is_purchase"],
            parent=self,
        )
        if not exec_dialog:
            return dlg
        if dlg.exec() == QDialog.Accepted:
            self._apply_settlement_dialog_result(kind, dlg.get_result(), cfg)
        return dlg

    def _apply_settlement_dialog_result(self, kind: str, res: dict, cfg: dict | None = None):
        if not hasattr(self, "_settlement_dialog_meta"):
            self._settlement_dialog_meta = {}
        self._settlement_dialog_meta[kind] = dict(res)
        if cfg is None:
            return
        st_lbl = str(res.get("settlement_status") or "تسویه شده")
        ui_combo_lbl = "تسویه نشده" if st_lbl.replace("\u200c", " ").strip() == "تسویه نشده" else "تسویه شده"
        if cfg["cb_status"] is not None:
            cfg["cb_status"].blockSignals(True)
            cfg["cb_status"].setCurrentText(ui_combo_lbl)
            cfg["cb_status"].blockSignals(False)
        if cfg["pr_paid"] is not None:
            cfg["pr_paid"].set_value(int(res.get("paid_amount") or 0))
        self._mark_cart_dirty(kind)

    def _set_cart_dirty_state(self, kind: str, dirty: bool):
        if not hasattr(self, "_cart_dirty"):
            self._cart_dirty = {}
        self._cart_dirty[kind] = bool(dirty)
        btn_map = {
            "batch": (getattr(self, "btn_b_cart_update", None), getattr(self, "btn_b_cart_cancel", None)),
            "sale": (getattr(self, "btn_s_cart_update", None), getattr(self, "btn_s_cart_cancel", None)),
            "pf": (getattr(self, "btn_pf_cart_update", None), getattr(self, "btn_pf_cart_cancel", None)),
            "srv": (getattr(self, "btn_sv_cart_update", None), getattr(self, "btn_sv_cart_cancel", None)),
        }
        upd_btn, can_btn = btn_map.get(kind, (None, None))
        if qt_is_valid(upd_btn):
            upd_btn.setVisible(bool(dirty))
        if qt_is_valid(can_btn):
            can_btn.setVisible(bool(dirty))

    def _mark_cart_dirty(self, kind: str):
        if getattr(self, "_cart_loading", {}).get(kind, False):
            return
        idx_attr = {
            "batch": "_editing_batch_cart_idx",
            "sale": "_editing_sale_cart_idx",
            "pf": "_editing_pf_cart_idx",
            "srv": "_editing_srv_cart_idx",
        }.get(kind, "")
        if idx_attr and getattr(self, idx_attr, None) is not None:
            self._set_cart_dirty_state(kind, True)

    def _guard_cart_selection_switch(self, kind: str, tbl, editing_idx) -> bool:
        """Block switching to another cart row when the current row has unsaved edits."""
        if not getattr(self, "_cart_dirty", {}).get(kind, False) or editing_idx is None:
            return False
        sel_rows = self._get_selected_row_indices(tbl)
        if sel_rows and sel_rows[0] == editing_idx:
            return False
        tbl.blockSignals(True)
        try:
            tbl.setCurrentCell(editing_idx, 0)
            sel_m = tbl.selectionModel()
            if sel_m is not None and tbl.model() is not None:
                sel_m.select(
                    tbl.model().index(editing_idx, 0),
                    QItemSelectionModel.ClearAndSelect | QItemSelectionModel.Rows,
                )
        finally:
            tbl.blockSignals(False)
        QMessageBox.warning(
            self,
            "تغییرات ذخیره‌نشده",
            "تغییرات ردیف فعلی هنوز اعمال یا لغو نشده است.\nلطفاً ابتدا «اعمال تغییرات» یا «لغو تغییرات» را بزنید.",
        )
        return True

    def _guard_unsaved_cart_report_pick(self, tbl, cart_items, editing_invoice_attr: str) -> bool:
        """Block selecting a bottom report row while composing an unsaved multi-item invoice."""
        if not cart_items or getattr(self, editing_invoice_attr, None) is not None:
            return False
        if not tbl.selectedItems():
            return False
        tbl.blockSignals(True)
        try:
            tbl.clearSelection()
        finally:
            tbl.blockSignals(False)
        QMessageBox.warning(
            self,
            "فاکتور چندقلمی باز",
            "در حال تنظیم یک فاکتور چندقلمی جدید هستید.\nابتدا فاکتور فعلی را ثبت یا پاک کنید تا امکان انتخاب ردیف گزارش فعال شود.",
        )
        return True

    def _cancel_cart_item_edit(self, kind: str):
        """Discard unsaved edits on the currently selected cart row and restore its prior values."""
        self._set_cart_dirty_state(kind, False)
        loaders = {
            "batch": self._on_batch_cart_row_selected,
            "sale": self._on_sale_cart_row_selected,
            "pf": self._on_pf_cart_row_selected,
            "srv": self._on_srv_cart_row_selected,
        }
        fn = loaders.get(kind)
        if callable(fn):
            fn()
        self._set_cart_dirty_state(kind, False)

    def _recalc_batch_live_summary(self, *_):
        if not hasattr(self, "lbl_batch_diff_summary"):
            return
        tot = self._batch_cart_grand_total()
        paid = self.pr_batch_paid.get_value() if hasattr(self, "pr_batch_paid") else tot
        st = self.cb_batch_status.currentText().strip() if hasattr(self, "cb_batch_status") else "تسویه شده"
        if st in ("تسویه نشده", "تسویه‌نشده"):
            self.lbl_batch_diff_summary.setText(
                f"مبلغ کل فاکتور خرید: {tot:,} تومان   |   بدهی به تأمین‌کننده: {tot:,} تومان"
            )
            return
        meta = getattr(self, "_settlement_dialog_meta", {}).get("batch", {})
        var_info = evaluate_amount_variance(
            paid,
            tot,
            meta.get("variance_choice", ""),
            is_purchase=True,
            is_dark=getattr(self, "is_dark_theme", False),
        )
        self.lbl_batch_diff_summary.setStyleSheet(f"font-weight: bold; color: {var_info['color_hex']};")
        self.lbl_batch_diff_summary.setText(
            f"مبلغ کل فاکتور خرید: {tot:,} تومان   |   {var_info['label_fa']}"
        )

    def _open_multi_item_cart_popup(self, title: str, cart_box: QGroupBox, on_before_open=None, key: str = ""):
        """Show a standalone modeless Light/Dark-themed pop-up window for editing multi-item invoice carts."""
        if not self._require_license_feature("multi_item_invoices"):
            return None
        if callable(on_before_open):
            on_before_open()
        popups = getattr(self, "_cart_popups", None)
        if popups is None:
            popups = {}
            self._cart_popups = popups
        popup_key = key or str(id(cart_box))
        existing = popups.get(popup_key)
        if existing is not None:
            try:
                if existing.isVisible():
                    apply_dialog_theme(existing, parent=self)
                    existing.raise_()
                    existing.activateWindow()
                    return existing
            except RuntimeError:
                popups.pop(popup_key, None)

        dlg = QDialog(self)
        dlg.setAttribute(Qt.WA_DeleteOnClose, True)
        dlg.setModal(False)
        dlg.setWindowTitle(title)
        dlg.setLayoutDirection(Qt.RightToLeft)
        dlg.setMinimumSize(860, 420)
        lay = QVBoxLayout(dlg)
        lay.setContentsMargins(12, 12, 12, 12)
        lay.setSpacing(10)
        prev_parent = cart_box.parentWidget() if qt_is_valid(cart_box) else None
        if qt_is_valid(cart_box):
            cart_box.setVisible(True)
            lay.addWidget(cart_box, 1)
        btn_row = QHBoxLayout()
        btn_row.addStretch()
        btn_close = QPushButton("بستن")
        btn_close.setObjectName("btnSecondary")
        btn_close.clicked.connect(dlg.close)
        btn_row.addWidget(btn_close)
        lay.addLayout(btn_row)
        apply_dialog_theme(dlg, parent=self)

        cleaned = {"done": False}

        def _cleanup_popup(*_):
            if cleaned["done"]:
                return
            cleaned["done"] = True
            if qt_is_valid(cart_box):
                try:
                    if qt_is_valid(prev_parent):
                        cart_box.setParent(prev_parent)
                    else:
                        cart_box.setParent(None)
                    cart_box.setVisible(False)
                except RuntimeError:
                    pass
            popups.pop(popup_key, None)
            if qt_is_valid(dlg):
                dlg.deleteLater()

        orig_close_event = dlg.closeEvent

        def _dlg_close_event(ev):
            _cleanup_popup()
            orig_close_event(ev)

        dlg.closeEvent = _dlg_close_event
        dlg.finished.connect(_cleanup_popup)
        popups[popup_key] = dlg
        dlg.show()
        dlg.raise_()
        dlg.activateWindow()
        return dlg

    def _init_tab_batches(self):
        tab = QWidget()
        layout = QVBoxLayout(tab)
        layout.setContentsMargins(12, 10, 12, 10)
        layout.setSpacing(8)
        self.selected_batch_id = None
        self._selected_batch_row_version = None

        gb = QGroupBox("ثبت خرید کالا از تأمین‌کننده (ایجاد فاکتور خرید و محموله)")
        grid = QGridLayout(gb)
        grid.setContentsMargins(12, 16, 12, 10)
        grid.setHorizontalSpacing(10)
        grid.setVerticalSpacing(7)
        for column in (1, 3, 5):
            grid.setColumnStretch(column, 1)
        for column in (0, 2, 4):
            grid.setColumnStretch(column, 0)

        self.ed_batch_code = SmartLineEdit("PINV-1001")
        self.ed_batch_code.setToolTip("شناسه فاکتور خرید؛ در صورت خالی بودن، شناسه بعدی (PINV-...) خودکار تخصیص می‌یابد.")
        self.cb_batch_prod = SearchableComboBox()
        self.cb_batch_prod.set_exact_enter_selection(True)
        self.cb_batch_prod.setToolTip("نام دسته‌بندی، زیرگروه (مثلاً کیبورد)، برند، مدل یا کد کالا را تایپ کنید")
        self.cb_batch_prod.currentIndexChanged.connect(self._on_batch_prod_changed)
        self.ed_batch_serial_number = SmartLineEdit("")
        self.ed_batch_serial_number.setPlaceholderText("اسکن بارکدخوان یا تایپ شماره سریال...")
        self.ed_batch_serial_number.setToolTip("ورود دستی شماره سریال یا اسکن خودکار با بارکدخوان (Keyboard Wedge)")
        self.ed_batch_serial_number.returnPressed.connect(self._on_batch_serial_scanned)
        self.cb_batch_supplier = SearchableComboBox()
        self.cb_batch_supplier.setEditable(False)
        self.cb_batch_buyer = SearchableComboBox()
        self.cb_batch_buyer.setEditable(False)
        self.ed_batch_inv = SmartLineEdit("")
        self.ed_batch_inv.setPlaceholderText("شناسه فاکتور تأمین‌کننده (اختیاری)...")
        self.ed_batch_inv.setToolTip("شماره فاکتور کاغذی یا سیستمی تأمین‌کننده (می‌تواند خالی بماند؛ برای همه اقلام فاکتور ثبت می‌شود).")
        self.dt_batch_date = JalaliDateEdit(default_today=True)
        self.cb_batch_qty = QuantitySelector(500)
        self.pr_batch_buy = PriceInput(self.db)
        self.pr_batch_extra = PriceInput(self.db)
        self.batch_extra_wrap, self.cb_batch_extra_mode = self._build_extra_cost_control(
            self.pr_batch_extra, self._recalc_batch_suggested
        )
        self.pr_batch_suggest = PriceInput(self.db)
        self.pr_batch_paid = PriceInput(self.db)

        # وضعیت تسویه + نوع پرداخت (نقدی/چکی/اقساطی زیر تسویه‌شده و تسویه جزئی)
        self.cb_batch_status = QComboBox()
        self.cb_batch_status.addItems(["تسویه شده", "تسویه نشده"])
        self.cb_batch_status.currentTextChanged.connect(self._on_batch_status_changed)

        self._batch_cart_items = []
        self._editing_batch_cart_idx = None
        self.batch_cart_box = QGroupBox("اقلام افزوده‌شده به فاکتور خرید فعلی")
        b_cart_l = QVBoxLayout(self.batch_cart_box)
        b_cart_l.setContentsMargins(8, 12, 8, 6)
        b_cart_l.setSpacing(4)
        self.tbl_batch_cart = self._create_table(
            ["ردیف", "شناسه قلم", "کالا", "تعداد", "خرید واحد", "هزینه جانبی", "جمع کل (تومان)", "سریال", "رنگ‌ها"]
        )
        self.tbl_batch_cart.setMinimumHeight(210)
        self.tbl_batch_cart.setMaximumHeight(285)
        self.tbl_batch_cart.itemSelectionChanged.connect(self._on_batch_cart_row_selected)
        b_cart_l.addWidget(self.tbl_batch_cart)
        b_cart_foot = QHBoxLayout()
        self.lbl_batch_cart_total = QLabel("جمع کل اقلام فاکتور: 0 تومان")
        self.btn_b_cart_update = QPushButton("✏️ اعمال تغییرات")
        self.btn_b_cart_update.setObjectName("btnSuccess")
        self.btn_b_cart_update.setVisible(False)
        self.btn_b_cart_update.clicked.connect(self._update_selected_batch_cart_item)
        self.btn_b_cart_cancel = QPushButton("↩️ لغو تغییرات")
        self.btn_b_cart_cancel.setObjectName("btnSecondary")
        self.btn_b_cart_cancel.setVisible(False)
        self.btn_b_cart_cancel.clicked.connect(lambda: self._cancel_cart_item_edit("batch"))
        btn_b_cart_del = QPushButton("🗑️ حذف ردیف")
        btn_b_cart_del.setObjectName("btnSecondary")
        btn_b_cart_del.clicked.connect(self._remove_selected_batch_cart_item)
        b_cart_foot.addWidget(self.lbl_batch_cart_total, 1)
        b_cart_foot.addWidget(self.btn_b_cart_update)
        b_cart_foot.addWidget(self.btn_b_cart_cancel)
        b_cart_foot.addWidget(btn_b_cart_del)
        b_cart_l.addLayout(b_cart_foot)
        self.batch_cart_box.setVisible(False)

        self.ed_batch_serial = SmartLineEdit("مشخصات فنی یا توضیحات خرید...")
        self.btn_batch_colors = ColorSelectionButton()
        self.btn_batch_colors.setToolTip("رنگ یا رنگ‌های موجود در همین محموله را انتخاب کنید.")
        self._populate_color_checklist(
            self.btn_batch_colors,
            self.catalog_config.get("colors") or [],
            selected=[],
        )

        self.pr_batch_buy.valueChanged.connect(self._recalc_batch_suggested)
        self.pr_batch_extra.valueChanged.connect(self._recalc_batch_suggested)
        self.cb_batch_qty.qtyChanged.connect(self._recalc_batch_suggested)
        for _sig in (
            self.cb_batch_prod.currentIndexChanged,
            self.pr_batch_buy.valueChanged,
            self.pr_batch_suggest.valueChanged,
            self.pr_batch_extra.valueChanged,
            self.pr_batch_paid.valueChanged,
            self.cb_batch_qty.qtyChanged,
            self.ed_batch_code.textChanged,
            self.ed_batch_serial_number.textChanged,
            self.ed_batch_serial.textChanged,
            self.btn_batch_colors.colorsChanged,
        ):
            _sig.connect(lambda *_: self._mark_cart_dirty("batch"))

        status_wrap = QWidget()
        st_h = QHBoxLayout(status_wrap)
        st_h.setContentsMargins(0, 0, 0, 0)
        st_h.setSpacing(6)
        st_h.addWidget(self.cb_batch_status, 1)
        self.btn_batch_settlement_dlg = QPushButton("جزئیات")
        self.btn_batch_settlement_dlg.setObjectName("btnSecondary")
        self.btn_batch_settlement_dlg.setToolTip("باز کردن پنجره جزئیات تسویه، روش پرداخت، چک، اقساط و ترکیبی")
        self.btn_batch_settlement_dlg.clicked.connect(lambda: self._open_settlement_dialog("batch"))
        st_h.addWidget(self.btn_batch_settlement_dlg)

        grid.addWidget(QLabel("شناسه فاکتور خرید:"), 0, 0)
        grid.addWidget(self.ed_batch_code, 0, 1)
        grid.addWidget(QLabel("انتخاب کالا:"), 0, 2)
        grid.addWidget(self.cb_batch_prod, 0, 3)
        grid.addWidget(QLabel("شماره سریال / بارکد:"), 0, 4)
        grid.addWidget(self.ed_batch_serial_number, 0, 5)

        grid.addWidget(QLabel("تأمین‌کننده:"), 1, 0)
        grid.addWidget(self.cb_batch_supplier, 1, 1)
        grid.addWidget(QLabel("مسئول خرید:"), 1, 2)
        grid.addWidget(self.cb_batch_buyer, 1, 3)
        grid.addWidget(QLabel("شناسه فاکتور تأمین‌کننده:"), 1, 4)
        grid.addWidget(self.ed_batch_inv, 1, 5)

        grid.addWidget(QLabel("تعداد خرید:"), 2, 0)
        grid.addWidget(self.cb_batch_qty, 2, 1)
        grid.addWidget(QLabel("قیمت خرید واحد (تومان):"), 2, 2)
        grid.addWidget(self.pr_batch_buy, 2, 3)
        grid.addWidget(QLabel("قیمت فروش پیشنهادی:"), 2, 4)
        grid.addWidget(self.pr_batch_suggest, 2, 5)

        grid.addWidget(QLabel("هزینه جانبی فاکتور (تومان):"), 3, 0)
        grid.addWidget(self.batch_extra_wrap, 3, 1)
        grid.addWidget(QLabel("وضعیت تسویه:"), 3, 2)
        grid.addWidget(status_wrap, 3, 3)
        grid.addWidget(QLabel("مبلغ پرداخت‌شده:"), 3, 4)
        grid.addWidget(self.pr_batch_paid, 3, 5)

        grid.addWidget(QLabel("تاریخ خرید:"), 4, 0)
        grid.addWidget(self.dt_batch_date, 4, 1)
        self.lbl_batch_colors = QLabel("رنگ‌های این محموله:")
        grid.addWidget(self.lbl_batch_colors, 4, 2)
        grid.addWidget(self.btn_batch_colors, 4, 3, 1, 3)

        grid.addWidget(QLabel("مشخصات فنی / توضیحات:"), 5, 0)
        grid.addWidget(self.ed_batch_serial, 5, 1, 1, 5)
        self.lbl_batch_diff_summary = QLabel("مبلغ کل فاکتور خرید: 0 تومان   |   تخفیف / تشدید: 0 تومان")
        self.lbl_batch_diff_summary.setObjectName("saleSummary")
        grid.addWidget(self.lbl_batch_diff_summary, 6, 0, 1, 6)
        self.pr_batch_paid.valueChanged.connect(self._recalc_batch_live_summary)

        layout.addWidget(gb)

        btn_row = QHBoxLayout()
        btn_clear = QPushButton("پاک کردن فرم")
        btn_clear.setObjectName("btnSecondary")
        btn_clear.clicked.connect(self._clear_batch_form)
        btn_stage = QPushButton("➕ افزودن به فاکتور فعلی")
        btn_stage.setObjectName("btnSecondary")
        btn_stage.clicked.connect(self._stage_batch_item)
        self.btn_batch_cart_popup = QPushButton("📋 اقلام فاکتور (0)")
        self.btn_batch_cart_popup.setObjectName("btnSecondary")
        self.btn_batch_cart_popup.setVisible(False)
        self.btn_batch_cart_popup.clicked.connect(
            lambda: self._open_multi_item_cart_popup(
                "اقلام افزوده‌شده به فاکتور خرید فعلی",
                self.batch_cart_box,
                self._refresh_batch_cart_ui,
            )
        )
        btn_add = QPushButton("✅ ثبت خرید")
        btn_add.clicked.connect(self._save_new_batch)
        btn_edit = QPushButton("✏️ ویرایش محموله")
        self.btn_batch_edit = btn_edit
        btn_edit.setObjectName("btnSuccess")
        btn_edit.setVisible(False)
        btn_edit.clicked.connect(self._update_selected_batch)
        btn_del = QPushButton("🗑️ حذف محموله")
        self.btn_batch_del = btn_del
        btn_del.setObjectName("btnDanger")
        btn_del.setVisible(False)
        btn_del.clicked.connect(self._delete_selected_batch)
        btn_row.addWidget(btn_clear)
        btn_row.addWidget(btn_stage)
        btn_row.addWidget(self.btn_batch_cart_popup)
        btn_row.addWidget(btn_add)
        btn_row.addWidget(btn_edit)
        btn_row.addWidget(btn_del)
        btn_row.addStretch()
        layout.addLayout(btn_row)

        self.tbl_batches = self._create_table(
            [
                "شناسه",
                "شناسه فاکتور خرید",
                "کد کالا",
                "شناسه فاکتور تأمین‌کننده",
                "شماره سریال",
                "مشخصات کالا",
                "تأمین‌کننده",
                "مسئول خرید",
                "تاریخ خرید",
                "تعداد خرید",
                "تعداد فروش",
                "موجودی فعلی",
                "قیمت خرید واحد",
                "هزینه جانبی کل",
                "هزینه ارتقا واحد",
                "بهای تمام‌شده واحد",
                "قیمت فروش پیشنهادی",
                "درصد سود (%)",
                "وضعیت تسویه",
                "پرداخت‌شده",
                "مانده بدهی",
                "نحوه تسویه",
                "سررسید چک",
                "وضعیت چک",
                "مشخصات فنی / توضیحات",
                "بهای کل محموله (تومان)",
                "رنگ‌های محموله",
            ]
        )
        self.tbl_batches.setMinimumHeight(290)
        self.tbl_batches.itemSelectionChanged.connect(
            lambda: (
                self.btn_batch_edit.setVisible(bool(self.tbl_batches.selectedItems())),
                self.btn_batch_del.setVisible(bool(self.tbl_batches.selectedItems())),
            )
        )
        self.tbl_batches.itemSelectionChanged.connect(self._on_batch_row_selected)
        self._add_table_search(btn_row, self.tbl_batches, "batches", "🔍 جست‌وجو در خریدها و محموله‌ها...")
        layout.addWidget(self.tbl_batches)

        self._add_scrollable_tab(tab, "🚚 ثبت خرید و محموله‌ها")

    @staticmethod
    def _decode_colors(raw):
        if raw is None:
            return []
        try:
            values = json.loads(raw) if isinstance(raw, str) else raw
        except (TypeError, ValueError, json.JSONDecodeError):
            values = []
        if isinstance(values, str):
            values = [values]
        if not isinstance(values, (list, tuple, set)):
            return []
        return list(dict.fromkeys(
            str(value).strip() for value in values
            if value is not None and str(value).strip()
        ))

    def _checked_colors(self, widget):
        if hasattr(widget, "selected_colors"):
            return widget.selected_colors()
        return [
            widget.item(index).text()
            for index in range(widget.count())
            if widget.item(index).checkState() == Qt.Checked
        ]

    def _populate_color_checklist(self, widget, colors, selected=None):
        if widget is None:
            return
        if hasattr(widget, "set_colors"):
            widget.set_colors(colors, selected)
            return
        if selected is None:
            selected = self._checked_colors(widget)
        selected_keys = {normalize_catalog_label(value) for value in (selected or [])}
        values = list(dict.fromkeys(
            str(value).strip() for value in (colors or [])
            if value is not None and str(value).strip()
        ))
        known = {normalize_catalog_label(value) for value in values}
        selected_keys.intersection_update(known)
        widget.blockSignals(True)
        widget.clear()
        widget.setSelectionMode(QAbstractItemView.NoSelection)
        for color in values:
            item = QListWidgetItem(color)
            item.setFlags(Qt.ItemIsEnabled | Qt.ItemIsUserCheckable)
            item.setCheckState(
                Qt.Checked if normalize_catalog_label(color) in selected_keys
                else Qt.Unchecked
            )
            widget.addItem(item)
        widget.blockSignals(False)

    def _on_batch_prod_changed(self):
        prod = self.cb_batch_prod.currentData()
        if prod:
            specs = json.loads(prod.get("specs_json") or "{}")
            specs_str = self._format_specs_for_display(specs, prod.get("category"))
            desc = (prod.get("description") or "").strip()
            combined = f"{specs_str} - {desc}".strip(" -") if desc else specs_str
            self.ed_batch_serial.setText(combined)
            prod_serial = prod.get("serial_number")
            if not prod_serial and prod.get("id"):
                try:
                    with self.db.get_connection() as conn:
                        p_row = conn.execute("SELECT serial_number FROM products WHERE id=?", (prod["id"],)).fetchone()
                        if p_row:
                            prod_serial = p_row["serial_number"]
                except Exception:
                    pass
            if prod_serial:
                self.ed_batch_serial_number.setText(str(prod_serial))
            else:
                self.ed_batch_serial_number.clear()
        self._recalc_batch_suggested()

    def _on_batch_serial_scanned(self):
        """Hardware barcode scanner (Keyboard Wedge) and manual Enter event handler for purchase batch entry."""
        if not self._require_license_feature("barcode_scanner"):
            return
        serial = self.ed_batch_serial_number.text().strip()
        if not serial:
            return
        result = self.db.lookup_by_serial_or_barcode(serial)
        product = result.get("product")
        if product:
            target_prod_id = int(product["id"])
            for index in range(self.cb_batch_prod.count()):
                data = self.cb_batch_prod.itemData(index)
                if data and int(data.get("id", -1)) == target_prod_id:
                    self.cb_batch_prod.setCurrentIndex(index)
                    # Automatically cascades and fills all dependent fields via _on_batch_prod_changed
                    break

    def _clear_batch_form(self):
        self.selected_batch_id = None
        self._selected_batch_row_version = None
        self._editing_purchase_invoice_code = None
        self._set_generated_code_placeholder(self.ed_batch_code, "batches", "purchase_invoice_code", "PINV-")
        self.ed_batch_inv.clear()
        self.ed_batch_inv.setPlaceholderText("شناسه فاکتور تأمین‌کننده (اختیاری)...")
        self.ed_batch_serial_number.clear()
        self.cb_batch_prod.setCurrentIndex(-1)
        self.cb_batch_prod.clearEditText()
        self.cb_batch_supplier.setCurrentIndex(-1)
        self.cb_batch_supplier.clearEditText()
        self.cb_batch_buyer.setCurrentIndex(-1)
        self.cb_batch_buyer.clearEditText()
        self._select_default_operator(self.cb_batch_buyer)
        self.ed_batch_serial.clear()
        self.dt_batch_date.set_date(self.get_today_date_str())
        self.cb_batch_qty.setCurrentText("1")
        self.pr_batch_buy.set_value(0)
        self.pr_batch_extra.set_value(0)
        if hasattr(self, "cb_batch_extra_mode"):
            self.cb_batch_extra_mode.setCurrentIndex(0)
            self.cb_batch_extra_mode.setVisible(False)
        self._editing_batch_cart_idx = None
        if hasattr(self, "btn_b_cart_update"):
            self.btn_b_cart_update.setVisible(False)
        self.pr_batch_suggest.set_value(0)
        self.pr_batch_paid.set_value(0)
        self.cb_batch_status.setCurrentIndex(0)
        self._set_settlement_meta("batch", {})
        # REQ-01: Do NOT wipe self._batch_cart_items when user clicks «پاک کردن فرم»
        self._refresh_batch_cart_ui()
        self._populate_color_checklist(
            self.btn_batch_colors,
            self.catalog_config.get("colors") or [],
            selected=[],
        )
        self.ed_batch_serial.clear()
        self.tbl_batches.clearSelection()

    def _reset_batch_after_submit(self):
        self._batch_cart_items = []
        self._clear_batch_form()

    def _batch_cart_grand_total(self) -> int:
        hdr_extra = self.pr_batch_extra.get_value() if hasattr(self, "pr_batch_extra") else 0
        if getattr(self, "_batch_cart_items", None):
            base_sum = sum(
                int(item.get("unit_purchase_price") or 0) * int(item.get("initial_qty") or item.get("qty") or 0)
                for item in self._batch_cart_items
            )
            return base_sum + hdr_extra
        return (self.pr_batch_buy.get_value() * self.cb_batch_qty.get_qty()) + hdr_extra

    def _refresh_batch_cart_ui(self):
        if hasattr(self, "pr_batch_extra"):
            multi_b = len(self._batch_cart_items) > 1
            self.pr_batch_extra.setEnabled(not multi_b)
            if hasattr(self, "cb_batch_extra_mode"):
                self.cb_batch_extra_mode.setEnabled(not multi_b)
            if multi_b:
                self.pr_batch_extra.setToolTip("در فاکتور چندقلمی، هزینه جانبی کل فاکتور را از پنجره «اقلام فاکتور» تنظیم کنید.")
        if not hasattr(self, "tbl_batch_cart"):
            return
        hdr_extra = self.pr_batch_extra.get_value() if hasattr(self, "pr_batch_extra") else 0
        mode = self.cb_batch_extra_mode.currentData() if hasattr(self, "cb_batch_extra_mode") else "proportional"
        weights = [
            int(item.get("unit_purchase_price") or 0) * int(item.get("initial_qty") or item.get("qty") or 0)
            for item in self._batch_cart_items
        ]
        shares = allocate_extra_cost(hdr_extra, weights, mode)
        rows = []
        items_sum = 0
        default_pct = float(self.db.cfg.get("default_profit_pct", 20))
        for idx, (item, share) in enumerate(zip(self._batch_cart_items, shares), 1):
            u_price = int(item.get("unit_purchase_price") or 0)
            i_qty = max(1, int(item.get("initial_qty") or item.get("qty") or 1))
            base_line = u_price * i_qty
            items_sum += base_line
            item["extra_cost_total"] = share
            item["line_bill"] = base_line + share
            u_cost = u_price + (round_integer_division(share, i_qty) if mode != "separate" else 0)
            item_pct = item.get("profit_pct")
            if item_pct is None:
                prev_sell = int(item.get("suggested_sell_price") or 0)
                item_pct = round(((prev_sell - u_price) / u_price) * 100, 2) if (u_price > 0 and prev_sell > 0) else default_pct
                item["profit_pct"] = item_pct
            item["suggested_sell_price"] = round_percentage_amount(u_cost, float(item_pct))
            rows.append([
                idx,
                item.get("batch_code") or "خودکار",
                item.get("product_label") or "-",
                i_qty,
                f"{u_price:,}",
                f"{share:,}",
                f"{base_line + share:,}",
                item.get("serial_numbers") or "-",
                "، ".join(item.get("colors") or []) or "-",
            ])
        total_sum = items_sum + hdr_extra
        self._editing_batch_cart_idx = self._populate_table_preserving_cart_selection(
            self.tbl_batch_cart,
            rows,
            getattr(self, "_editing_batch_cart_idx", None),
            getattr(self, "btn_b_cart_update", None),
            getattr(self, "btn_b_cart_cancel", None),
            dirty=getattr(self, "_cart_dirty", {}).get("batch", False),
        )
        self.lbl_batch_cart_total.setText(
            f"تعداد اقلام: {len(rows)} | هزینه جانبی فاکتور: {hdr_extra:,} ت | جمع کل فاکتور خرید: {total_sum:,} تومان"
        )
        in_popup = isinstance(self.batch_cart_box.parentWidget(), QDialog)
        self.batch_cart_box.setVisible(bool(rows) and in_popup)
        if hasattr(self, "btn_batch_cart_popup"):
            self.btn_batch_cart_popup.setText(f"📋 اقلام فاکتور ({len(rows)} قلم — {total_sum:,} ت)")
            self.btn_batch_cart_popup.setVisible(bool(rows))
        self._on_batch_status_changed(self.cb_batch_status.currentText())

    def _on_batch_cart_row_selected(self):
        if self._guard_cart_selection_switch("batch", self.tbl_batch_cart, getattr(self, "_editing_batch_cart_idx", None)):
            return
        rows = self._get_selected_row_indices(self.tbl_batch_cart)
        if not rows or not (0 <= rows[0] < len(self._batch_cart_items)):
            self._editing_batch_cart_idx = None
            self._set_cart_dirty_state("batch", False)
            return
        idx = rows[0]
        self._editing_batch_cart_idx = idx
        it = self._batch_cart_items[idx]
        if not hasattr(self, "_cart_loading"):
            self._cart_loading = {}
        self._cart_loading["batch"] = True
        try:
            p_idx = next(
                (i for i in range(self.cb_batch_prod.count())
                 if isinstance(self.cb_batch_prod.itemData(i), dict)
                 and int(self.cb_batch_prod.itemData(i).get("id", -1)) == int(it["product_id"])),
                -1,
            )
            if p_idx >= 0:
                self.cb_batch_prod.blockSignals(True)
                self.cb_batch_prod.setCurrentIndex(p_idx)
                self.cb_batch_prod.blockSignals(False)
            self.cb_batch_qty.setCurrentText(str(int(it.get("initial_qty") or 1)))
            self.pr_batch_buy.blockSignals(True)
            self.pr_batch_buy.set_value(int(it.get("unit_purchase_price") or 0))
            self.pr_batch_buy.blockSignals(False)
            self.pr_batch_suggest.set_value(int(it.get("suggested_sell_price") or 0))
            self.ed_batch_serial_number.setText(str(it.get("serial_numbers") or ""))
            self.ed_batch_serial.setText(str(it.get("initial_specs") or it.get("notes") or ""))
            self._populate_color_checklist(
                self.btn_batch_colors,
                self.catalog_config.get("colors") or [],
                selected=list(it.get("colors") or []),
            )
        finally:
            self._cart_loading["batch"] = False
        self._set_cart_dirty_state("batch", False)

    def _update_selected_batch_cart_item(self):
        idx = getattr(self, "_editing_batch_cart_idx", None)
        if idx is None or not (0 <= idx < len(self._batch_cart_items)):
            return
        product = self.cb_batch_prod.currentData()
        if not product:
            QMessageBox.warning(self, "خطا", "لطفاً یک کالا انتخاب کنید.")
            return
        qty = self.cb_batch_qty.get_qty()
        buy_u = self.pr_batch_buy.get_value()
        cur = self._batch_cart_items[idx]
        self._batch_cart_items[idx] = {
            **cur,
            "product_id": int(product["id"]),
            "product_label": self._format_product_picker_label(product),
            "initial_qty": qty,
            "unit_purchase_price": buy_u,
            "suggested_sell_price": self.pr_batch_suggest.get_value(),
            "serial_numbers": self.ed_batch_serial_number.text().strip(),
            "initial_specs": self.ed_batch_serial.text().strip(),
            "colors": self._checked_colors(self.btn_batch_colors),
            "notes": self.ed_batch_serial.text().strip(),
            "line_bill": buy_u * qty,
        }
        self._editing_batch_cart_idx = None
        self._set_cart_dirty_state("batch", False)
        self._refresh_batch_cart_ui()
        pinv_code = getattr(self, "_editing_purchase_invoice_code", None)
        if pinv_code and self._batch_cart_items:
            try:
                self._update_selected_batch()
            except Exception:
                pass

    def _stage_batch_item(self):
        if not self._require_license_feature("multi_item_invoices"):
            return
        product = self.cb_batch_prod.currentData()
        if not product:
            QMessageBox.warning(self, "خطا", "لطفاً یک کالا انتخاب کنید.")
            return
        qty = self.cb_batch_qty.get_qty()
        buy_u = self.pr_batch_buy.get_value()
        line_bill = buy_u * qty
        item_payload = {
            "batch_code": self.ed_batch_code.text().strip(),
            "product_id": int(product["id"]),
            "product_label": self._format_product_picker_label(product),
            "initial_qty": qty,
            "unit_purchase_price": buy_u,
            "extra_cost_total": 0,
            "suggested_sell_price": self.pr_batch_suggest.get_value(),
            "serial_numbers": self.ed_batch_serial_number.text().strip(),
            "initial_specs": self.ed_batch_serial.text().strip(),
            "colors": self._checked_colors(self.btn_batch_colors),
            "notes": self.ed_batch_serial.text().strip(),
            "line_bill": line_bill,
        }
        self._batch_cart_items.append(item_payload)
        # Clear item-specific fields for fast next-line entry while keeping invoice/supplier/date/extra header.
        self.ed_batch_code.clear()
        self.ed_batch_serial_number.clear()
        self.cb_batch_qty.setCurrentText("1")
        self.pr_batch_buy.set_value(0)
        self.pr_batch_suggest.set_value(0)
        self.ed_batch_serial.clear()
        self._populate_color_checklist(self.btn_batch_colors, self.catalog_config.get("colors") or [], selected=[])
        self._refresh_batch_cart_ui()

    def _remove_selected_batch_cart_item(self):
        if not hasattr(self, "tbl_batch_cart"):
            return
        rows = sorted(self._get_selected_row_indices(self.tbl_batch_cart), reverse=True)
        if not rows:
            return
        for row_idx in rows:
            if 0 <= row_idx < len(self._batch_cart_items):
                self._batch_cart_items.pop(row_idx)
        self._refresh_batch_cart_ui()

    def _on_batch_status_changed(self, st):
        st_clean = str(st or "").strip().replace("\u200c", " ")
        is_unsettled = st_clean == "تسویه نشده"
        tot = self._batch_cart_grand_total()
        if st_clean == "تسویه شده":
            self.pr_batch_paid.set_value(tot)
        elif is_unsettled:
            self.pr_batch_paid.set_value(0)
            self._set_settlement_meta("batch", {})
        self._recalc_batch_live_summary()

    def _recalc_batch_suggested(self):
        buy_u = self.pr_batch_buy.get_value()
        extra_mode = self.cb_batch_extra_mode.currentData() if hasattr(self, "cb_batch_extra_mode") else "proportional"
        hdr_extra = self.pr_batch_extra.get_value()
        qty = self.cb_batch_qty.get_qty()
        cart = getattr(self, "_batch_cart_items", None) or []
        edit_idx = getattr(self, "_editing_batch_cart_idx", None)
        if extra_mode == "separate" or hdr_extra <= 0:
            extra_t = 0
        elif cart:
            weights = [int(it["initial_qty"]) * int(it["unit_purchase_price"]) for it in cart]
            if edit_idx is not None and 0 <= edit_idx < len(weights):
                weights[edit_idx] = qty * buy_u
                shares = allocate_extra_cost(hdr_extra, weights, extra_mode)
                extra_t = shares[edit_idx]
            else:
                weights.append(qty * buy_u)
                shares = allocate_extra_cost(hdr_extra, weights, extra_mode)
                extra_t = shares[-1]
        else:
            extra_t = hdr_extra
        cost_u = buy_u + (round_integer_division(extra_t, qty) if qty > 0 else 0)
        prod_data = self.cb_batch_prod.currentData()
        pct = (
            float(prod_data["default_profit_pct"])
            if prod_data
            else float(self.db.cfg.get("default_profit_pct", 20))
        )
        suggested = round_percentage_amount(cost_u, pct)
        self.pr_batch_suggest.set_value(suggested)
        st = self.cb_batch_status.currentText()
        if cart:
            self._refresh_batch_cart_ui()
        if getattr(self, "_cart_loading", {}).get("batch"):
            return
        st_clean = st.replace("\u200c", " ").strip()
        if st_clean == "تسویه شده":
            self.pr_batch_paid.set_value(self._batch_cart_grand_total())
        elif st_clean == "تسویه نشده":
            self.pr_batch_paid.set_value(0)

    def _save_new_batch(self):
        if not self._require_license_write_allowed():
            return
        hdr_extra = self.pr_batch_extra.get_value()
        if hdr_extra > 0 and not self._require_license_feature("incidental_costs"):
            return
        cart = list(getattr(self, "_batch_cart_items", []) or [])
        if len(cart) > 1 and not self._require_license_feature("multi_item_invoices"):
            return
        if not cart:
            product = self.cb_batch_prod.currentData()
            if not product:
                QMessageBox.warning(self, "خطا", "لطفاً یک کالا انتخاب کنید.")
                return
            cart = [
                {
                    "batch_code": "",
                    "product_id": int(product["id"]),
                    "initial_qty": self.cb_batch_qty.get_qty(),
                    "unit_purchase_price": self.pr_batch_buy.get_value(),
                    "extra_cost_total": 0,
                    "suggested_sell_price": self.pr_batch_suggest.get_value(),
                    "serial_numbers": self.ed_batch_serial_number.text().strip(),
                    "initial_specs": self.ed_batch_serial.text().strip(),
                    "colors": self._checked_colors(self.btn_batch_colors),
                    "notes": self.ed_batch_serial.text().strip(),
                }
            ]

        try:
            supplier_id = self.cb_batch_supplier.currentData()
            supplier_name = (
                "" if supplier_id is not None
                else self.cb_batch_supplier.currentText().strip()
            )
            buyer_id = self.cb_batch_buyer.currentData()
            pinv_code = self.ed_batch_code.text().strip()
            inv_no = self.ed_batch_inv.text().strip()
            purchase_date_only = self.dt_batch_date.get_date()
            purchase_dt = (
                f"{purchase_date_only} {self.get_now_time_str()}".strip()
                if purchase_date_only else self.get_now_datetime_str()
            )
            status_val = self.cb_batch_status.currentText().strip()
            is_unsettled = status_val.startswith("تسویه‌نشده")
            meta = self._get_settlement_meta("batch")
            if meta.get("settlement_status"):
                status_val = str(meta.get("settlement_status"))
            is_unsettled = status_val.replace("\u200c", " ").strip() == "تسویه نشده"
            subtype_val = str(meta.get("settlement_subtype") or "نقدی") if not is_unsettled else ""
            is_installment = (not is_unsettled) and ("اقساط" in subtype_val)
            if is_installment and not self._require_license_feature("supplier_installments"):
                return
            is_check = (not is_unsettled) and ("چک" in subtype_val)
            if is_check and not self._require_license_feature("checks_manage"):
                return
            chk_due = str(meta.get("check_due_date") or "") if is_check else ""
            chk_status = str(meta.get("check_status") or "pending") if is_check else ""
            inst_plan_payload = meta.get("installment_plan") if is_installment else None
            if is_installment and not isinstance(inst_plan_payload, dict):
                inst_plan_payload = {
                    "down_payment": self.pr_batch_paid.get_value(),
                    "count": 4,
                    "interval_days": 30,
                    "start_due_date": purchase_date_only or self.get_today_date_str(),
                    "cal_type": self.get_active_calendar(),
                    "first_installment_paid": True,
                }
            payment_type = str(
                meta.get("payment_type")
                or ("installment" if is_installment else ("check" if is_check else ("partial" if status_val == "تسویه جزئی" else "cash")))
            )
            paid_val = self.pr_batch_paid.get_value()
            op_name = str(self.active_employee.get("name") or "") if self.active_employee else "مدیر سیستم"

            last_line = cart[-1]
            kept_prod_id = int(last_line["product_id"])
            kept_qty = int(last_line["initial_qty"])
            kept_buy = int(last_line["unit_purchase_price"])
            kept_extra = hdr_extra
            kept_suggest = int(last_line["suggested_sell_price"])
            kept_serial = str(last_line.get("serial_numbers") or "")
            kept_specs = str(last_line.get("initial_specs") or "")
            was_multi_cart = bool(self._batch_cart_items)

            hdr_extra_mode = (
                self.cb_batch_extra_mode.currentData()
                if hasattr(self, "cb_batch_extra_mode")
                else "proportional"
            )
            res_mode = None
            exp_ver = None
            while True:
                try:
                    self.db.add_purchase_invoice(
                        inv_no,
                        cart,
                        purchase_invoice_code=pinv_code,
                        supplier_id=supplier_id,
                        supplier_name=supplier_name or None,
                        buyer_employee_id=buyer_id,
                        purchase_date=purchase_dt,
                        settlement_status=status_val,
                        settlement_subtype=subtype_val,
                        paid_amount=paid_val,
                        payment_type=payment_type,
                        check_due_date=chk_due,
                        check_status=chk_status,
                        installment_plan=inst_plan_payload,
                        extra_cost_total=hdr_extra,
                        extra_cost_mode=hdr_extra_mode,
                        notes=kept_specs,
                        operator_name=op_name,
                        conflict_resolution=res_mode,
                        expected_existing_version=exp_ver,
                        enforce_unique_invoice=True,
                    )
                    break
                except DuplicateInvoiceConflictError as conflict:
                    choice = self._ask_duplicate_invoice_resolution(conflict)
                    if choice == "cancel":
                        return
                    res_mode = choice
                    exp_ver = conflict.existing_version if choice == "replace" else None

            self.refresh_all_data()
            if was_multi_cart or is_installment or is_check:
                self._reset_batch_after_submit()
            else:
                self._restore_persistent_batch_form(
                    prod_id=kept_prod_id,
                    supplier_id=supplier_id,
                    supplier_name=supplier_name,
                    buyer_id=buyer_id,
                    purchase_date=purchase_date_only,
                    qty=kept_qty,
                    buy_price=kept_buy,
                    extra_cost=kept_extra,
                    suggest_price=kept_suggest,
                    paid_amount=paid_val,
                    status=status_val,
                    serial_number=kept_serial,
                    specifications=kept_specs,
                )
        except (ValueError, sqlite3.IntegrityError, sqlite3.OperationalError) as exc:
            QMessageBox.critical(self, "خطا در ثبت خرید", str(exc))
        except Exception as exc:
            QMessageBox.critical(self, "خطا در ثبت خرید", str(exc))

    def _restore_persistent_batch_form(
        self,
        *,
        prod_id,
        supplier_id,
        supplier_name,
        buyer_id,
        purchase_date,
        qty,
        buy_price,
        extra_cost,
        suggest_price,
        paid_amount,
        status,
        serial_number,
        specifications,
    ):
        """REQ-03: Preserve entered purchase fields post-submit while advancing batch code, invoice & colors."""
        self.selected_batch_id = None
        self._selected_batch_row_version = None
        self.tbl_batches.clearSelection()

        self.cb_batch_prod.blockSignals(True)
        for idx in range(self.cb_batch_prod.count()):
            data = self.cb_batch_prod.itemData(idx)
            if isinstance(data, dict) and int(data.get("id", -1)) == int(prod_id):
                self.cb_batch_prod.setCurrentIndex(idx)
                break
        self.cb_batch_prod.blockSignals(False)

        if supplier_id is not None:
            for idx in range(self.cb_batch_supplier.count()):
                if self.cb_batch_supplier.itemData(idx) == supplier_id:
                    self.cb_batch_supplier.setCurrentIndex(idx)
                    break
        elif supplier_name:
            self.cb_batch_supplier.setCurrentText(supplier_name)

        if buyer_id is not None:
            for idx in range(self.cb_batch_buyer.count()):
                if self.cb_batch_buyer.itemData(idx) == buyer_id:
                    self.cb_batch_buyer.setCurrentIndex(idx)
                    break

        if purchase_date:
            self.dt_batch_date.set_date(purchase_date)
        self.cb_batch_qty.setCurrentText(str(max(1, int(qty))))
        self.pr_batch_buy.blockSignals(True)
        self.pr_batch_extra.blockSignals(True)
        self.pr_batch_suggest.blockSignals(True)
        self.pr_batch_buy.set_value(buy_price)
        self.pr_batch_extra.set_value(extra_cost)
        self.pr_batch_suggest.set_value(suggest_price)
        self.pr_batch_buy.blockSignals(False)
        self.pr_batch_extra.blockSignals(False)
        self.pr_batch_suggest.blockSignals(False)
        self.cb_batch_status.blockSignals(True)
        self.cb_batch_status.setCurrentText(status)
        self.cb_batch_status.blockSignals(False)
        self.pr_batch_paid.set_value(paid_amount)
        self.ed_batch_serial_number.setText(serial_number)
        self.ed_batch_serial.setText(specifications)

        # Reset ONLY: شناسه فاکتور خرید، شناسه فاکتور تأمین‌کننده (اختیاری)، انتخاب رنگ
        self.ed_batch_code.clear()
        self._set_generated_code_placeholder(self.ed_batch_code, "batches", "purchase_invoice_code", "PINV-")
        self.ed_batch_inv.clear()
        self._populate_color_checklist(
            self.btn_batch_colors,
            self.catalog_config.get("colors") or [],
            selected=[],
        )

    def _on_batch_row_selected(self):
        if self._guard_unsaved_cart_report_pick(
            self.tbl_batches, getattr(self, "_batch_cart_items", []), "_editing_purchase_invoice_code"
        ):
            return
        items = self.tbl_batches.selectedItems()
        if not items:
            self.selected_batch_id = None
            self._selected_batch_row_version = None
            self._editing_purchase_invoice_code = None
            self._batch_cart_items = []
            self._refresh_batch_cart_ui()
            return
        r = items[0].row()
        self.selected_batch_id = int(self.tbl_batches.item(r, 0).text())
        detail = self.db.get_purchase_invoice_detail(self.selected_batch_id)
        if not detail or not detail.get("items"):
            return
        inv_items = detail["items"]
        self._editing_purchase_invoice_code = detail.get("purchase_invoice_code") or None
        self._selected_batch_invoice_version = int(detail.get("row_version") or 1)
        picked = next((it for it in inv_items if int(it["id"]) == int(self.selected_batch_id)), inv_items[0])
        self._selected_batch_row_version = int(picked.get("row_version") or 1)

        if len(inv_items) > 1:
            self._cart_loading["batch"] = True
            self._editing_batch_cart_idx = next(
                (i for i, it in enumerate(inv_items) if int(it["id"]) == int(self.selected_batch_id)),
                0,
            )
            self._batch_cart_items = [
                {
                    "batch_code": str(it.get("batch_code") or ""),
                    "product_id": int(it["product_id"]),
                    "product_label": self._format_product_picker_label(it),
                    "initial_qty": int(it["initial_qty"]),
                    "unit_purchase_price": int(it["unit_purchase_price"]),
                    "extra_cost_total": int(it.get("extra_cost_total") or 0),
                    "profit_pct": float(it.get("profit_pct") or 0),
                    "suggested_sell_price": int(it["suggested_sell_price"]),
                    "serial_numbers": str(it.get("serial_numbers") or ""),
                    "initial_specs": str(it.get("initial_specs") or it.get("notes") or ""),
                    "colors": self._decode_colors(it.get("colors_json")),
                    "notes": str(it.get("notes") or ""),
                    "line_bill": int(it["unit_purchase_price"]) * int(it["initial_qty"]) + int(it.get("extra_cost_total") or 0),
                }
                for it in inv_items
            ]
        else:
            self._editing_batch_cart_idx = None
            self._batch_cart_items = []

        self.ed_batch_code.setText(detail.get("purchase_invoice_code") or picked.get("batch_code") or "")
        self.ed_batch_inv.setText(detail.get("invoice_number") or "")
        raw_pd = str(detail.get("purchase_date") or "").strip()
        self.dt_batch_date.set_date(raw_pd.split(" ", 1)[0] if raw_pd else "")
        self.cb_batch_qty.setCurrentText(str(int(picked.get("initial_qty") or 1)))
        self.pr_batch_buy.set_value(int(picked.get("unit_purchase_price") or 0))
        self.pr_batch_extra.set_value(int(detail.get("extra_cost_total") or 0))
        if hasattr(self, "cb_batch_extra_mode"):
            idx_em = self.cb_batch_extra_mode.findData(detail.get("extra_cost_mode") or "proportional")
            self.cb_batch_extra_mode.blockSignals(True)
            self.cb_batch_extra_mode.setCurrentIndex(idx_em if idx_em >= 0 else 0)
            self.cb_batch_extra_mode.setVisible(int(detail.get("extra_cost_total") or 0) > 0)
            self.cb_batch_extra_mode.blockSignals(False)
        self.pr_batch_suggest.set_value(int(picked.get("suggested_sell_price") or 0))
        st_lbl = normalize_settlement_status_label(
            detail.get("settlement_status") or "تسویه‌شده",
            detail.get("payment_type") or "",
            detail.get("paid_amount") or 0,
            detail.get("invoice_total") or 0,
        )
        self.cb_batch_status.blockSignals(True)
        self.cb_batch_status.setCurrentText(st_lbl)
        self.cb_batch_status.blockSignals(False)
        self._on_batch_status_changed(st_lbl)
        self._set_settlement_meta("batch", detail)
        self.pr_batch_paid.set_value(int(detail.get("paid_amount") or 0))
        batch_serial_text = str(picked.get("initial_specs") or picked.get("notes") or "")
        self.ed_batch_serial_number.setText(picked.get("serial_numbers") or "")
        product_index = next(
            (
                index for index in range(self.cb_batch_prod.count())
                if isinstance(self.cb_batch_prod.itemData(index), dict)
                and int(self.cb_batch_prod.itemData(index).get("id", 0))
                == int(picked["product_id"])
            ),
            -1,
        )
        if product_index < 0:
            product_data = {
                "id": int(picked["product_id"]), "code": picked.get("product_code") or "",
                "name": picked.get("product_name") or "", "category": picked.get("product_category") or "",
                "sub_category": picked.get("product_sub_category") or "", "brand": picked.get("product_brand") or "",
                "model": picked.get("product_model") or "", "specs_json": "{}",
                "description": "",
            }
            product_index = self.cb_batch_prod.count()
            self.cb_batch_prod.addItem(
                bidi_isolate_text(self._format_product_picker_label(product_data)),
                product_data,
            )
        self.cb_batch_prod.blockSignals(True)
        self.cb_batch_prod.setCurrentIndex(product_index)
        self.cb_batch_prod.blockSignals(False)
        self.ed_batch_serial.setText(batch_serial_text)
        supplier_index = self.cb_batch_supplier.findData(detail.get("supplier_id"))
        buyer_index = self.cb_batch_buyer.findData(detail.get("buyer_employee_id"))
        self.cb_batch_supplier.setCurrentIndex(supplier_index if supplier_index >= 0 else -1)
        self.cb_batch_buyer.setCurrentIndex(buyer_index if buyer_index >= 0 else -1)
        self._populate_color_checklist(
            self.btn_batch_colors,
            self.catalog_config.get("colors") or [],
            self._decode_colors(picked.get("colors_json")),
        )
        self._cart_loading["batch"] = False
        self._set_cart_dirty_state("batch", False)
        self._refresh_batch_cart_ui()

    def _update_selected_batch(self):
        if not self._require_license_write_allowed():
            return
        if not self.selected_batch_id and not getattr(self, "_editing_purchase_invoice_code", None):
            return
        try:
            supplier_id = self.cb_batch_supplier.currentData()
            supplier_name = (
                "" if supplier_id is not None
                else self.cb_batch_supplier.currentText().strip()
            )
            specifications = self.ed_batch_serial.text().strip()
            batch_serial = self.ed_batch_serial_number.text().strip()
            hdr_extra = self.pr_batch_extra.get_value()
            if hdr_extra > 0 and not self._require_license_feature("incidental_costs"):
                return
            pinv_code = getattr(self, "_editing_purchase_invoice_code", None) or self.ed_batch_code.text().strip()
            if getattr(self, "_batch_cart_items", None) and pinv_code:
                if len(self._batch_cart_items) > 1 and not self._require_license_feature("multi_item_invoices"):
                    return
                purchase_date_only = self.dt_batch_date.get_date()
                purchase_dt = (
                    f"{purchase_date_only} {self.get_now_time_str()}".strip()
                    if purchase_date_only else self.get_now_datetime_str()
                )
                status_val = self.cb_batch_status.currentText().strip()
                is_unsettled = status_val.startswith("تسویه‌نشده")
                meta = self._get_settlement_meta("batch")
                if meta.get("settlement_status"):
                    status_val = str(meta.get("settlement_status"))
                is_unsettled = status_val.replace("\u200c", " ").strip() == "تسویه نشده"
                subtype_val = str(meta.get("settlement_subtype") or "نقدی") if not is_unsettled else ""
                is_inst = (not is_unsettled) and ("اقساط" in subtype_val)
                if is_inst and not self._require_license_feature("supplier_installments"):
                    return
                is_chk = (not is_unsettled) and ("چک" in subtype_val)
                if is_chk and not self._require_license_feature("checks_manage"):
                    return
                inst_plan = meta.get("installment_plan") if is_inst else None
                if is_inst and not isinstance(inst_plan, dict):
                    inst_plan = {
                        "down_payment": self.pr_batch_paid.get_value(),
                        "count": 4,
                        "interval_days": 30,
                        "start_due_date": purchase_date_only or self.get_today_date_str(),
                        "cal_type": self.get_active_calendar(),
                        "first_installment_paid": True,
                    }
                op_name = str(self.active_employee.get("name") or "") if self.active_employee else "مدیر سیستم"
                ukwargs = {
                    "supplier_id": supplier_id,
                    "supplier_name": supplier_name or None,
                    "buyer_employee_id": self.cb_batch_buyer.currentData(),
                    "purchase_date": purchase_dt,
                    "settlement_status": status_val,
                    "settlement_subtype": subtype_val,
                    "paid_amount": self.pr_batch_paid.get_value(),
                    "payment_type": str(meta.get("payment_type") or ("installment" if is_inst else ("check" if is_chk else ("partial" if status_val == "تسویه جزئی" else "cash")))),
                    "check_due_date": str(meta.get("check_due_date") or "") if is_chk else "",
                    "check_status": str(meta.get("check_status") or "pending") if is_chk else "",
                    "installment_plan": inst_plan,
                    "extra_cost_total": hdr_extra,
                    "extra_cost_mode": (
                        self.cb_batch_extra_mode.currentData()
                        if hasattr(self, "cb_batch_extra_mode")
                        else "proportional"
                    ),
                    "notes": specifications,
                    "operator_name": op_name,
                    "expected_existing_version": getattr(self, "_selected_batch_invoice_version", None),
                }
                try:
                    self.db.update_purchase_invoice(pinv_code, self.ed_batch_inv.text().strip(), self._batch_cart_items, **ukwargs)
                except ConcurrencyConflictError as conflict:
                    choice = self._ask_concurrency_resolution(
                        "تعارض ویرایش هم‌زمان فاکتور خرید",
                        conflict,
                        [f"شناسه فاکتور: {pinv_code}"],
                    )
                    if choice == "reload":
                        self.refresh_all_data()
                        return
                    if choice == "overwrite":
                        ukwargs["expected_existing_version"] = conflict.actual_version
                        self.db.update_purchase_invoice(pinv_code, self.ed_batch_inv.text().strip(), self._batch_cart_items, **ukwargs)
                    else:
                        return
                self._reset_batch_after_submit()
                self.refresh_all_data()
                QMessageBox.information(self, "ذخیره شد", "فاکتور خرید چندقلمی با موفقیت اصلاح شد.")
                return

            args = (
                self.selected_batch_id,
                supplier_id,
                self.cb_batch_buyer.currentData(),
                self.ed_batch_inv.text().strip(),
                self.dt_batch_date.get_date(),
                self.cb_batch_qty.get_qty(),
                self.pr_batch_buy.get_value(),
                hdr_extra,
                self.pr_batch_suggest.get_value(),
                self.pr_batch_paid.get_value(),
                batch_serial,
                specifications,
                self.cb_batch_status.currentText(),
            )
            _s_meta = self._get_settlement_meta("batch")
            _mode_em = self.cb_batch_extra_mode.currentData() if hasattr(self, "cb_batch_extra_mode") else "proportional"
            kwargs = {
                "colors": self._checked_colors(self.btn_batch_colors),
                "supplier_name": supplier_name or None,
                "expected_row_version": getattr(self, "_selected_batch_row_version", None),
                "settlement_subtype": _s_meta.get("settlement_subtype"),
                "payment_type": _s_meta.get("payment_type"),
                "check_due_date": _s_meta.get("check_due_date"),
                "check_status": _s_meta.get("check_status"),
                "extra_cost_mode": _mode_em or "proportional",
            }
            try:
                try:
                    self.db.update_batch(*args, **kwargs)
                except ValueError as err:
                    if "حواله" in str(err) or "ارتقا" in str(err) or "extra" in str(err).lower() or "جانبی" in str(err):
                        mode_em = self.cb_batch_extra_mode.currentData() if hasattr(self, "cb_batch_extra_mode") else "proportional"
                        self.db.recalculate_purchase_extra_cost(
                            pinv_code or int(self.selected_batch_id),
                            extra_cost_total=hdr_extra,
                            extra_cost_mode=mode_em or "proportional",
                            preserve_margin=True,
                        )
                    else:
                        raise
            except ConcurrencyConflictError as conflict:
                live = conflict.live_row
                choice = self._ask_concurrency_resolution(
                    "تعارض ویرایش هم‌زمان محموله",
                    conflict,
                    [f"کد محموله: {live.get('batch_code', '')} | موجودی باقیمانده فعلی: {live.get('remaining_qty', '')}"],
                )
                if choice == "reload":
                    self.refresh_all_data()
                    return
                if choice == "overwrite":
                    kwargs["expected_row_version"] = conflict.actual_version
                    self.db.update_batch(*args, **kwargs)
                else:
                    return
            self.refresh_all_data()
            QMessageBox.information(
                self, "ذخیره شد", "محموله خرید با موفقیت اصلاح شد."
            )
        except (ValueError, sqlite3.IntegrityError, sqlite3.OperationalError) as exc:
            QMessageBox.critical(self, "خطا", str(exc))
        except Exception as exc:
            QMessageBox.critical(self, "خطا", str(exc))

    def _ask_single_or_full_invoice_delete(self, kind: str, row_id: int) -> tuple[str, str]:
        """For a single selected row of a multi-item invoice, ask whether to delete 1 item or the whole invoice."""
        table_map = {
            "batch": ("batches", "purchase_invoice_code"),
            "sale": ("sales", "invoice_number"),
            "service": ("service_records", "invoice_number"),
        }
        tbl_name, inv_col = table_map[kind]
        with self.db.get_connection() as conn:
            row = conn.execute(f"SELECT {inv_col} AS inv FROM {tbl_name} WHERE id=?", (row_id,)).fetchone()
            inv_no = str(row["inv"] or "").strip() if row else ""
            if not inv_no:
                return "single", ""
            cnt = conn.execute(f"SELECT COUNT(*) FROM {tbl_name} WHERE {inv_col}=?", (inv_no,)).fetchone()[0]
        if int(cnt or 0) <= 1:
            return "single", inv_no
        dlg = QDialog(self)
        dlg.setWindowTitle("حذف ردیف یا کل فاکتور")
        dlg.setLayoutDirection(Qt.RightToLeft)
        dlg.setMinimumWidth(460)
        v = QVBoxLayout(dlg)
        v.setContentsMargins(16, 16, 16, 14)
        v.setSpacing(12)
        lbl = QLabel(
            f"\u200fردیف انتخاب‌شده متعلق به فاکتور چندقلمی «{inv_no}» ({int(cnt)} قلم) است.\n"
            "آیا فقط همین ردیف حذف شود یا کل فاکتور به‌صورت کامل حذف گردد؟"
        )
        lbl.setWordWrap(True)
        lbl.setAlignment(Qt.AlignRight | Qt.AlignVCenter)
        v.addWidget(lbl)
        h = QHBoxLayout()
        h.setSpacing(8)
        choice = {"val": "cancel"}
        btn_one = QPushButton("حذف همین ردیف")
        btn_one.setObjectName("btnAccent")
        btn_one.clicked.connect(lambda: (choice.__setitem__("val", "single"), dlg.accept()))
        btn_all = QPushButton("حذف کل فاکتور")
        btn_all.setObjectName("btnDanger")
        btn_all.clicked.connect(lambda: (choice.__setitem__("val", "full"), dlg.accept()))
        btn_no = QPushButton("انصراف")
        btn_no.setObjectName("btnSecondary")
        btn_no.clicked.connect(dlg.reject)
        h.addStretch()
        h.addWidget(btn_one)
        h.addWidget(btn_all)
        h.addWidget(btn_no)
        h.addStretch()
        v.addLayout(h)
        apply_dialog_theme(dlg, parent=self)
        _center_message_buttons(dlg)
        if dlg.exec() != QDialog.Accepted:
            return "cancel", inv_no
        return choice["val"], inv_no

    def _delete_selected_batch(self):
        if not self._require_license_feature("batch_delete"):
            return
        if not self._require_license_write_allowed():
            return
        ids = self._selected_row_ids(self.tbl_batches)
        if not ids and self.selected_batch_id:
            ids = [int(self.selected_batch_id)]
        if not ids:
            return
        if len(ids) == 1:
            mode, inv_no = self._ask_single_or_full_invoice_delete("batch", ids[0])
            if mode == "cancel":
                return
            if mode == "full" and inv_no:
                try:
                    self.db.delete_full_invoice("batch", inv_no)
                    self._clear_batch_form()
                    self.refresh_all_data()
                except Exception as exc:
                    QMessageBox.critical(self, "خطا در حذف فاکتور خرید", str(exc))
                return
        prompt = (
            "آیا از حذف این محموله خرید اطمینان دارید؟"
            if len(ids) == 1
            else f"آیا از حذف {len(ids)} محموله/ردیف خرید و سوابق وابسته اطمینان دارید؟"
        )
        if _ask_yes_no(self, "تأیید حذف", prompt) is True:
            try:
                self.db.delete_batches_batch(ids)
                self._clear_batch_form()
                self.refresh_all_data()
            except Exception as e:
                QMessageBox.critical(self, "خطا", str(e))

    # =========================================================================
    # ۴. تب ثبت فروش (شامل جست‌وجوی زیرگروه، وضعیت تسویه و تک‌ستونی شدن تخفیف/تشدید)
    # =========================================================================
    def _init_tab_sales(self):
        tab = QWidget()
        layout = QVBoxLayout(tab)
        layout.setContentsMargins(12, 10, 12, 10)
        layout.setSpacing(8)
        self.selected_sale_id = None
        self._selected_sale_row_version = None

        gb = QGroupBox("ثبت فروش کالا (جست‌وجوی سریع بر اساس دسته‌بندی، زیرگروه، برند، مدل یا کد کالا)")
        grid = QGridLayout(gb)
        grid.setContentsMargins(12, 16, 12, 10)
        grid.setHorizontalSpacing(10)
        grid.setVerticalSpacing(7)
        for column in (1, 3, 5):
            grid.setColumnStretch(column, 1)
        for column in (0, 2, 4):
            grid.setColumnStretch(column, 0)

        self.ed_sale_inv = SmartLineEdit("")
        self.ed_sale_inv.setPlaceholderText("شناسه فاکتور فروش (خودکار یا دستی)...")
        self.ed_sale_inv.setToolTip("در صورت خالی بودن، شناسه فاکتور فروش بعدی خودکار تخصیص می‌یابد.")
        self.cb_sale_prod = SearchableComboBox()
        self.cb_sale_prod.set_exact_enter_selection(True)
        self.cb_sale_prod.setToolTip(
            "می‌توانید نام زیرگروه (مثلاً کیبورد، ماوس، مانیتور)، برند، مدل یا کد کالا را تایپ کنید"
        )
        self.cb_sale_prod.currentIndexChanged.connect(lambda _idx=0: self._on_sale_prod_changed(select_first=True))
        self.cb_sale_prod.activated.connect(lambda _idx=0: self._on_sale_prod_changed(select_first=True))
        self.cb_sale_batch = SearchableComboBox()
        self.cb_sale_batch.set_exact_enter_selection(True)
        self.cb_sale_batch.setLayoutDirection(Qt.RightToLeft)
        self.cb_sale_batch.view().setLayoutDirection(Qt.RightToLeft)
        self.cb_sale_batch.currentIndexChanged.connect(self._on_sale_batch_changed)
        self.cb_sale_seller = SearchableComboBox()
        self.cb_sale_seller.setEditable(False)

        # REQ-04: نام مشتری به‌عنوان کمبوباکس قابل ویرایش و خالی در حالت پیش‌فرض
        self._selected_sale_customer_id = None
        self.cb_sale_customer = SearchableComboBox()
        self.cb_sale_customer.setLayoutDirection(Qt.RightToLeft)
        self.cb_sale_customer.view().setLayoutDirection(Qt.RightToLeft)
        self.cb_sale_customer.lineEdit().setLayoutDirection(Qt.RightToLeft)
        self.cb_sale_customer.lineEdit().setAlignment(Qt.AlignRight | Qt.AlignVCenter)
        self.cb_sale_customer.lineEdit().setPlaceholderText("نام مشتری را تایپ یا از لیست انتخاب کنید...")
        self.cb_sale_customer.setToolTip("می‌توانید نام مشتری جدید را تایپ کنید یا از مشتریان قبلی انتخاب نمایید.")
        self.cb_sale_customer.activated.connect(self._on_sale_customer_combo_activated)
        self.cb_sale_customer.lineEdit().textEdited.connect(self._on_sale_customer_text_edited)
        self.ed_sale_customer = self.cb_sale_customer.lineEdit()

        self.ed_sale_phone = SmartLineEdit("")
        self.ed_sale_phone.setPlaceholderText("شماره تماس مشتری (مثلاً ۰۹۱۲۳۴۵۶۷۸۹)...")
        self.ed_sale_phone.setToolTip("شماره تماس یا تلفن همراه مشتری را وارد کنید.")
        self.btn_sale_colors = ColorSelectionButton()
        self.ed_sale_specs = SmartLineEdit("مشخصات دقیق کالای فروخته‌شده؛ قابل ویرایش...")
        self.ed_sale_specs.setLayoutDirection(Qt.LeftToRight)
        self.ed_sale_specs.setToolTip("این مشخصات در زمان فروش ثبت و در گزارش‌های آینده حفظ می‌شود.")
        self.cb_sale_qty = QuantitySelector(100)
        self.cb_sale_qty.setEditable(0)
        self.cb_sale_qty.qtyChanged.connect(self._recalc_sale_live)

        self.pr_sale_suggest = PriceInput(self.db)
        self.pr_sale_suggest.setReadOnly(True)
        self.pr_sale_suggest.setObjectName("suggestedSalePrice")
        self.pr_sale_suggest.setToolTip(
            "قیمت پیشنهادی از بخش ثبت خرید و محموله‌ها دریافت می‌شود و در فاکتور فروش قابل تغییر نیست."
        )
        self.pr_sale_actual = PriceInput(self.db)
        self.pr_sale_extra = PriceInput(self.db)
        self.pr_sale_extra.setToolTip("هزینه جانبی در سطح کل فاکتور فروش (ارسال، بسته‌بندی و ...) — روی اقلام تکرار نمی‌شود.")
        self.sale_extra_wrap, self.cb_sale_extra_mode = self._build_extra_cost_control(
            self.pr_sale_extra, self._refresh_sale_cart_ui
        )
        self.pr_sale_paid = PriceInput(self.db)
        self.pr_sale_paid.valueChanged.connect(self._on_sale_paid_edited)
        for _sig in (
            self.cb_sale_prod.currentIndexChanged,
            self.cb_sale_batch.currentIndexChanged,
            self.cb_sale_qty.qtyChanged,
            self.pr_sale_actual.valueChanged,
            self.pr_sale_paid.valueChanged,
            self.ed_sale_specs.textChanged,
            self.btn_sale_colors.colorsChanged,
        ):
            _sig.connect(lambda *_: self._mark_cart_dirty("sale"))

        # REQ-05: وضعیت تسویه یکپارچه (تسویه‌شده [نقدی/چکی] | تسویه جزئی | تسویه‌نشده | فروش اقساطی)
        self.cb_sale_status = QComboBox()
        self.cb_sale_status.addItems(["تسویه شده", "تسویه نشده"])
        self.cb_sale_status.currentTextChanged.connect(self._on_sale_status_changed)

        self.pr_sale_actual.valueChanged.connect(self._recalc_sale_live)
        self.pr_sale_extra.valueChanged.connect(self._recalc_sale_live)

        self.lbl_sale_summary = QLabel("تخفیف/تشدید: 0 تومان | سود فروش: 0 تومان")
        self.lbl_sale_summary.setObjectName("saleSummary")

        self.ed_war_company = SmartLineEdit("شرکت گارانتی‌کننده")
        self.dt_war_start = JalaliDateEdit(default_today=False)
        self.cb_war_months = QComboBox()
        self.cb_war_months.setEditable(True)
        self.cb_war_months.setInsertPolicy(QComboBox.NoInsert)
        self.cb_war_months.setLocale(QLocale.c())
        war_line_edit = WarrantyLineEdit("", self.cb_war_months)
        war_line_edit.setLocale(QLocale.c())
        self.cb_war_months.setLineEdit(war_line_edit)
        def _normalize_war_input(txt):
            norm = normalize_digits(txt)
            if norm != txt:
                pos = war_line_edit.cursorPosition()
                war_line_edit.setText(norm)
                war_line_edit.setCursorPosition(pos)
        war_line_edit.textEdited.connect(_normalize_war_input)
        self.cb_war_months.setCurrentText("بدون گارانتی")
        self.cb_war_months.setToolTip(
            "مدت را از فهرست انتخاب کنید یا تعداد روز/ماه را دستی وارد کنید."
        )
        warranty_options = [
            ("بدون گارانتی", 0), ("2 روز", 2), ("1 هفته", 7), ("2 هفته", 14),
            ("1 ماه", 30), ("2 ماه", 60), ("3 ماه", 90), ("6 ماه", 180),
            ("1 سال", 365), ("18 ماه", 540), ("2 سال", 730), ("3 سال", 1095),
        ]
        for label, days in warranty_options:
            self.cb_war_months.addItem(label, days)
        self.dt_war_end = JalaliDateEdit(default_today=False)
        self.dt_sale_date = JalaliDateEdit(default_today=True)
        self._synced_sale_war_start = None
        self.ed_sale_serial = SmartLineEdit("")
        self.ed_sale_serial.setPlaceholderText("اسکن بارکدخوان یا تایپ شماره سریال...")
        self.ed_sale_serial.setToolTip("شماره سریال یا بارکد کالا را وارد کنید یا با بارکدخوان اسکن نمایید.")
        self.ed_sale_serial.returnPressed.connect(self._on_sale_serial_scanned)
        for _sig in (
            self.ed_sale_serial.textChanged,
            self.ed_war_company.textChanged,
            self.dt_war_start.dateChanged,
            self.cb_war_months.currentIndexChanged,
            self.cb_war_months.currentTextChanged,
            self.dt_war_end.dateChanged,
        ):
            _sig.connect(lambda *_: self._mark_cart_dirty("sale"))

        self.dt_war_start.dateChanged.connect(self._recalc_warranty_end)
        self.dt_sale_date.dateChanged.connect(self._on_sale_date_changed)
        self.cb_war_months.currentIndexChanged.connect(self._recalc_warranty_end)
        self.cb_war_months.currentTextChanged.connect(self._recalc_warranty_end)

        sale_status_wrap = QWidget()
        ss_h = QHBoxLayout(sale_status_wrap)
        ss_h.setContentsMargins(0, 0, 0, 0)
        ss_h.setSpacing(6)
        ss_h.addWidget(self.cb_sale_status, 1)
        self.btn_sale_settlement_dlg = QPushButton("جزئیات")
        self.btn_sale_settlement_dlg.setObjectName("btnSecondary")
        self.btn_sale_settlement_dlg.setToolTip("باز کردن پنجره جزئیات تسویه، روش پرداخت، چک، اقساط و ترکیبی")
        self.btn_sale_settlement_dlg.clicked.connect(lambda: self._open_settlement_dialog("sale"))
        ss_h.addWidget(self.btn_sale_settlement_dlg)

        grid.addWidget(QLabel("شناسه فاکتور فروش:"), 0, 0)
        grid.addWidget(self.ed_sale_inv, 0, 1)
        grid.addWidget(QLabel("انتخاب کالا:"), 0, 2)
        grid.addWidget(self.cb_sale_prod, 0, 3)
        grid.addWidget(QLabel("شماره سریال / بارکد:"), 0, 4)
        grid.addWidget(self.ed_sale_serial, 0, 5)

        grid.addWidget(QLabel("محموله موجود:"), 1, 0)
        grid.addWidget(self.cb_sale_batch, 1, 1)
        grid.addWidget(QLabel("فروشنده:"), 1, 2)
        grid.addWidget(self.cb_sale_seller, 1, 3)
        grid.addWidget(QLabel("تعداد فروش:"), 1, 4)
        grid.addWidget(self.cb_sale_qty, 1, 5)

        grid.addWidget(QLabel("قیمت فروش واحد:"), 2, 0)
        grid.addWidget(self.pr_sale_actual, 2, 1)
        grid.addWidget(QLabel("قیمت پیشنهادی واحد:"), 2, 2)
        grid.addWidget(self.pr_sale_suggest, 2, 3)
        grid.addWidget(QLabel("هزینه جانبی فاکتور (تومان):"), 2, 4)
        grid.addWidget(self.sale_extra_wrap, 2, 5)

        grid.addWidget(QLabel("وضعیت تسویه:"), 3, 0)
        grid.addWidget(sale_status_wrap, 3, 1)
        grid.addWidget(QLabel("مبلغ دریافتی:"), 3, 2)
        grid.addWidget(self.pr_sale_paid, 3, 3)
        grid.addWidget(QLabel("نام مشتری:"), 3, 4)
        grid.addWidget(self.cb_sale_customer, 3, 5)

        grid.addWidget(QLabel("شماره تماس مشتری:"), 4, 0)
        grid.addWidget(self.ed_sale_phone, 4, 1)
        grid.addWidget(QLabel("تاریخ فروش:"), 4, 2)
        grid.addWidget(self.dt_sale_date, 4, 3)
        self.lbl_sale_colors = QLabel("رنگ‌های فروخته‌شده:")
        grid.addWidget(self.lbl_sale_colors, 4, 4)
        grid.addWidget(self.btn_sale_colors, 4, 5)

        grid.addWidget(QLabel("شرکت گارانتی:"), 5, 0)
        grid.addWidget(self.ed_war_company, 5, 1)
        grid.addWidget(QLabel("شروع گارانتی:"), 5, 2)
        grid.addWidget(self.dt_war_start, 5, 3)
        grid.addWidget(QLabel("مدت گارانتی:"), 5, 4)
        grid.addWidget(self.cb_war_months, 5, 5)

        grid.addWidget(QLabel("انقضای گارانتی:"), 6, 0)
        grid.addWidget(self.dt_war_end, 6, 1)
        grid.addWidget(QLabel("مشخصات فنی فروخته‌شده:"), 6, 2)
        grid.addWidget(self.ed_sale_specs, 6, 3, 1, 3)

        self._sale_cart_items = []
        self._editing_sale_cart_idx = None
        self.sale_cart_box = QGroupBox("اقلام افزوده‌شده به فاکتور فروش فعلی")
        s_cart_l = QVBoxLayout(self.sale_cart_box)
        s_cart_l.setContentsMargins(8, 12, 8, 6)
        s_cart_l.setSpacing(4)
        self.tbl_sale_cart = self._create_table(
            ["ردیف", "کالا", "محموله", "تعداد", "قیمت فروش واحد", "هزینه جانبی", "جمع کل (تومان)", "سریال", "رنگ‌ها"]
        )
        self.tbl_sale_cart.setMinimumHeight(210)
        self.tbl_sale_cart.setMaximumHeight(285)
        self.tbl_sale_cart.itemSelectionChanged.connect(self._on_sale_cart_row_selected)
        s_cart_l.addWidget(self.tbl_sale_cart)
        s_cart_foot = QHBoxLayout()
        self.lbl_sale_cart_total = QLabel("جمع کل اقلام فاکتور: 0 تومان")
        self.btn_s_cart_update = QPushButton("✏️ اعمال تغییرات")
        self.btn_s_cart_update.setObjectName("btnSuccess")
        self.btn_s_cart_update.setVisible(False)
        self.btn_s_cart_update.clicked.connect(self._update_selected_sale_cart_item)
        self.btn_s_cart_cancel = QPushButton("↩️ لغو تغییرات")
        self.btn_s_cart_cancel.setObjectName("btnSecondary")
        self.btn_s_cart_cancel.setVisible(False)
        self.btn_s_cart_cancel.clicked.connect(lambda: self._cancel_cart_item_edit("sale"))
        btn_s_cart_del = QPushButton("🗑️ حذف ردیف")
        btn_s_cart_del.setObjectName("btnSecondary")
        btn_s_cart_del.clicked.connect(self._remove_selected_sale_cart_item)
        s_cart_foot.addWidget(self.lbl_sale_cart_total, 1)
        s_cart_foot.addWidget(self.btn_s_cart_update)
        s_cart_foot.addWidget(self.btn_s_cart_cancel)
        s_cart_foot.addWidget(btn_s_cart_del)
        s_cart_l.addLayout(s_cart_foot)
        self.sale_cart_box.setVisible(False)

        grid.addWidget(self.lbl_sale_summary, 7, 0, 1, 6)

        layout.addWidget(gb)

        btn_row = QHBoxLayout()
        btn_clear = QPushButton("پاک کردن فرم")
        btn_clear.setObjectName("btnSecondary")
        btn_clear.clicked.connect(self._clear_sale_form)
        btn_stage_sale = QPushButton("➕ افزودن به فاکتور فعلی")
        btn_stage_sale.setObjectName("btnSecondary")
        btn_stage_sale.clicked.connect(self._stage_sale_item)
        self.btn_sale_cart_popup = QPushButton("📋 اقلام فاکتور (0)")
        self.btn_sale_cart_popup.setObjectName("btnSecondary")
        self.btn_sale_cart_popup.setVisible(False)
        self.btn_sale_cart_popup.clicked.connect(
            lambda: self._open_multi_item_cart_popup(
                "اقلام افزوده‌شده به فاکتور فروش فعلی",
                self.sale_cart_box,
                self._refresh_sale_cart_ui,
            )
        )
        btn_add = QPushButton("✅ ثبت فروش")
        btn_add.clicked.connect(self._save_new_sale)
        btn_edit = QPushButton("✏️ ویرایش فروش")
        self.btn_sale_edit = btn_edit
        btn_edit.setObjectName("btnSuccess")
        btn_edit.setVisible(False)
        btn_edit.clicked.connect(self._update_selected_sale)
        btn_del = QPushButton("🗑️ حذف فروش (برگشت کالا به انبار)")
        self.btn_sale_del = btn_del
        btn_del.setObjectName("btnDanger")
        btn_del.setVisible(False)
        btn_del.clicked.connect(self._delete_selected_sale)
        btn_row.addWidget(btn_clear)
        btn_row.addWidget(btn_stage_sale)
        btn_row.addWidget(self.btn_sale_cart_popup)
        btn_row.addWidget(btn_add)
        btn_row.addWidget(btn_edit)
        btn_row.addWidget(btn_del)
        btn_row.addStretch()
        layout.addLayout(btn_row)

        self.tbl_sales = self._create_table(
            [
                "شناسه",
                "شناسه فاکتور فروش",
                "کد کالا",
                "شناسه فاکتور تأمین‌کننده",
                "شماره سریال",
                "مشخصات کالا",
                "تاریخ و ساعت فروش",
                "شناسه فاکتور خرید",
                "فروشنده",
                "نام مشتری",
                "شماره تماس مشتری",
                "تعداد",
                "قیمت پیشنهادی واحد",
                "قیمت فروش واحد",
                "تخفیف / تشدید",
                "بهای تمام‌شده واحد",
                "سود هر واحد",
                "سود کل",
                "مبلغ کل فاکتور",
                "مبلغ دریافتی",
                "وضعیت تسویه",
                "گارانتی و انقضا",
                "مشخصات فنی فروخته‌شده",
                "رنگ‌های فروخته‌شده",
            ]
        )
        self.tbl_sales.setMinimumHeight(290)
        self.tbl_sales.itemSelectionChanged.connect(
            lambda: (
                self.btn_sale_edit.setVisible(bool(self.tbl_sales.selectedItems())),
                self.btn_sale_del.setVisible(bool(self.tbl_sales.selectedItems())),
            )
        )
        self.tbl_sales.itemSelectionChanged.connect(self._on_sale_row_selected)
        self._add_table_search(btn_row, self.tbl_sales, "sales", "🔍 جست‌وجو در فاکتورها و فروش‌ها...")
        layout.addWidget(self.tbl_sales)

        self._add_scrollable_tab(tab, "🛒 ثبت فروش")

    @staticmethod
    def _parse_batch_specifications(raw_text):
        """Parse key/value technical specifications for comparing batch variants."""
        parsed = {}
        plain_tokens = []
        for segment in re.split(r"[|؛;\n]+", str(raw_text or "")):
            segment = segment.strip(" ,،-")
            if not segment:
                continue
            separator = ":" if ":" in segment else ("=" if "=" in segment else None)
            if separator:
                key, value = segment.split(separator, 1)
                key, value = key.strip(), value.strip()
                if key and value:
                    parsed[key] = value
                    continue
            plain_tokens.extend(
                token.strip() for token in re.split(r"[,،]+", segment) if token.strip()
            )
        return parsed, plain_tokens

    @classmethod
    def _batch_variant_labels(cls, batches):
        """Compare variant specs only among batches belonging to the same product."""
        groups = {}
        for batch in batches:
            groups.setdefault(int(batch.get("product_id") or 0), []).append(batch)

        labels = {}
        for product_batches in groups.values():
            parsed_rows = []
            token_rows = []
            for batch in product_batches:
                raw = batch.get("final_specs") or batch.get("initial_specs") or ""
                parsed, tokens = cls._parse_batch_specifications(raw)
                parsed_rows.append(parsed)
                token_rows.append(tokens)

            all_keys = list(dict.fromkeys(
                key for specification in parsed_rows for key in specification
            ))
            varying_keys = [
                key for key in all_keys
                if len({specification.get(key) for specification in parsed_rows}) > 1
            ]

            for index, batch in enumerate(product_batches):
                pieces = []
                current = parsed_rows[index]
                for key in varying_keys:
                    pieces.append(f"{key}: {current.get(key) or 'ثبت نشده'}")
                if not varying_keys:
                    shared_tokens = (
                        set.intersection(*(set(tokens) for tokens in token_rows))
                        if token_rows and all(token_rows) else set()
                    )
                    pieces.extend(
                        token for token in token_rows[index] if token not in shared_tokens
                    )
                labels[int(batch["id"])] = (
                    "، ".join(dict.fromkeys(pieces)) if pieces else "بدون تفاوت ثبت‌شده"
                )
        return labels

    @staticmethod
    def _format_product_picker_label(product, *, include_specs=False):
        category = str(product.get("category") or product.get("product_category") or "سایر موارد").strip()
        subcategory = str(product.get("sub_category") or product.get("product_sub_category") or "").strip()
        brand_model = " ".join(
            part for part in (
                str(product.get("brand") or product.get("product_brand") or "").strip(),
                str(product.get("model") or product.get("product_model") or "").strip(),
            ) if part
        )
        main_title = subcategory if subcategory and subcategory not in ("عمومی", "سایر موارد") else category
        code_val = str(product.get("code") or product.get("product_code") or product.get("p_code") or "").strip()
        parts = [code_val, main_title]
        if brand_model:
            parts.append(brand_model)
        if include_specs:
            try:
                specs = json.loads(product.get("specs_json") or "{}")
            except (TypeError, ValueError, json.JSONDecodeError):
                specs = {}
            if isinstance(specs, dict):
                short_specs = "، ".join(
                    str(value).strip() for value in specs.values() if str(value).strip()
                )
                if short_specs:
                    parts.append(short_specs)
        return " | ".join(part for part in parts if part)

    def _on_sale_prod_changed(self, *_args, include_batch_id=None, select_first=True):
        """Load stocked batches for a product, optionally retaining an existing sold batch."""
        product = self.cb_sale_prod.currentData()
        self.cb_sale_batch.blockSignals(True)
        self.cb_sale_batch.clear()
        self.cb_sale_batch.blockSignals(False)
        if not isinstance(product, dict):
            self._on_sale_batch_changed()
            return

        all_products = bool(product.get("_all_products"))
        prod_serial = product.get("serial_number")
        if not prod_serial and product.get("id") and not all_products:
            try:
                with self.db.get_connection() as conn:
                    p_row = conn.execute("SELECT serial_number FROM products WHERE id=?", (product["id"],)).fetchone()
                    if p_row:
                        prod_serial = p_row["serial_number"]
            except Exception:
                pass
        if prod_serial:
            self.ed_sale_serial.setText(str(prod_serial))
        else:
            self.ed_sale_serial.clear()
        query = """
            SELECT b.id, b.batch_code, b.product_id, b.supplier_id, b.buyer_employee_id,
                       b.invoice_number, b.purchase_date, b.initial_qty, b.sold_qty, b.returned_qty,
                       b.remaining_qty, b.unit_purchase_price, b.extra_cost_total, b.upgrade_cost_unit,
                       b.unit_cost_price, b.suggested_sell_price, b.profit_pct, b.paid_amount,
                       b.settlement_status, b.serial_numbers, b.colors_json, b.initial_specs,
                       b.final_specs, b.supplier_name_snapshot, b.notes, b.created_at, b.updated_at,
                       b.row_version,
                       p.code AS p_code, p.serial_number AS product_serial, p.category, p.sub_category, p.brand, p.model,
                   p.specs_json AS product_specs_json, p.description AS product_description
            FROM batches b
            JOIN products p ON p.id=b.product_id
            WHERE (b.remaining_qty > 0 OR b.id=?)
        """
        params = [int(include_batch_id) if include_batch_id is not None else None]
        if not all_products:
            query += " AND b.product_id=?"
            params.append(int(product["id"]))
        query += " ORDER BY b.updated_at DESC, b.id DESC"
        with self.db.get_connection() as conn:
            batch_rows = self._execute_scoped_query(
                conn, query, "b.buyer_employee_id", parameters=tuple(params)
            ).fetchall()

        batches = [dict(row) for row in batch_rows]
        searchable_batch_fields = (
            "batch_code", "initial_specs", "final_specs", "serial_numbers",
            "notes", "supplier_name_snapshot", "invoice_number", "purchase_date",
            "p_code", "category", "sub_category", "brand", "model",
        )
        for batch in batches:
            product_title = self._format_product_picker_label(batch)
            color_text = "، ".join(
                self._decode_colors(batch.get("colors_json"))
            ) or "-"
            label = (
                f"{batch['batch_code']} | رنگ: {color_text} | "
                f"قیمت پیشنهادی: {int(batch['suggested_sell_price']):,} تومان"
            )
            try:
                product_specs = json.loads(batch.get("product_specs_json") or "{}")
            except (TypeError, ValueError, json.JSONDecodeError):
                product_specs = {}
            if not isinstance(product_specs, dict):
                product_specs = {}
            search_text = " ".join(
                str(batch.get(key) or "") for key in searchable_batch_fields
            )
            search_text = (
                f"{search_text} {batch.get('product_description') or ''} "
                f"{' '.join(str(value) for value in product_specs.values())}"
            ).strip()
            raw_batch_specs = (
                batch.get("final_specs") or batch.get("initial_specs") or ""
            ).strip()
            parsed_batch_specs, plain_batch_specs = self._parse_batch_specifications(
                raw_batch_specs
            )
            complete_specs = dict(product_specs)
            if parsed_batch_specs:
                complete_specs.update(parsed_batch_specs)
            formatted_specs = self._format_specs_for_tooltip(
                complete_specs, batch.get("category") or ""
            )
            if plain_batch_specs:
                existing_spec_lines = {
                    normalize_catalog_label(line)
                    for line in formatted_specs.splitlines() if line.strip()
                }
                unique_plain_specs = []
                for token in plain_batch_specs:
                    token_key = normalize_catalog_label(token)
                    if token_key and token_key not in existing_spec_lines:
                        existing_spec_lines.add(token_key)
                        unique_plain_specs.append(token)
                if unique_plain_specs:
                    formatted_specs = "\n".join(
                        part for part in (
                            formatted_specs, "، ".join(unique_plain_specs)
                        ) if part
                    )
            full_tooltip = (
                f"کد محموله: {batch['batch_code']}\n"
                f"کالا: {product_title}\n"
                f"موجودی: {batch['remaining_qty']}\n"
                f"قیمت پیشنهادی: {int(batch['suggested_sell_price']):,} تومان\n"
                f"رنگ‌ها: {color_text}\n"
                f"مشخصات فنی کامل:\n{formatted_specs or 'ثبت نشده'}"
            )
            index = self.cb_sale_batch.count()
            self.cb_sale_batch.addItem(bidi_isolate_text(label), batch)
            self.cb_sale_batch.setItemExactCode(index, str(batch.get("batch_code") or ""))
            self.cb_sale_batch.setItemSearchText(index, search_text)
            self.cb_sale_batch.setItemData(
                index, bidi_isolate_text(full_tooltip), Qt.ToolTipRole
            )
        if select_first and self.cb_sale_batch.count():
            self.cb_sale_batch.setCurrentIndex(0)
        else:
            self.cb_sale_batch.blockSignals(True)
            self.cb_sale_batch.setCurrentIndex(-1)
            self.cb_sale_batch.clearEditText()
            self.cb_sale_batch.blockSignals(False)
            self._on_sale_batch_changed()

    def _on_sale_batch_changed(self):
        b = self.cb_sale_batch.currentData()
        tip = self.cb_sale_batch.currentData(Qt.ToolTipRole) if self.cb_sale_batch.currentIndex() >= 0 else ""
        self.cb_sale_batch.setToolTip(tip or "محموله دارای موجودی را انتخاب کنید.")
        if not b:
            self.cb_sale_qty.set_max_qty(1)
            self.pr_sale_suggest.set_value(0)
            self.pr_sale_actual.set_value(0)
            self.pr_sale_paid.set_value(0)
            self.ed_sale_specs.clear()
            prod = self.cb_sale_prod.currentData() if hasattr(self, "cb_sale_prod") else None
            if not prod or prod.get("_all_products"):
                self.ed_sale_serial.clear()
            self._populate_color_checklist(self.btn_sale_colors, [])
            self._recalc_sale_live()
            return
        self.cb_sale_qty.set_max_qty(b["remaining_qty"])
        self.ed_sale_specs.setText(
            str(b.get("final_specs") or b.get("initial_specs") or "")
        )
        batch_serial = str(b.get("serial_numbers") or b.get("product_serial") or "").strip()
        if batch_serial:
            self.ed_sale_serial.setText(batch_serial)
        elif (self.cb_sale_prod.currentData() or {}).get("_all_products"):
            self.ed_sale_serial.clear()
        self._populate_color_checklist(
            self.btn_sale_colors,
            self._decode_colors(b.get("colors_json")),
        )
        sug = int(b["suggested_sell_price"])
        self.pr_sale_suggest.set_value(sug)
        self.pr_sale_actual.set_value(sug)
        self._recalc_sale_live()

    def _on_sale_serial_scanned(self):
        """Hardware barcode scanner (Keyboard Wedge) and manual Enter event handler for sales."""
        if not self._require_license_feature("barcode_scanner"):
            return
        serial = self.ed_sale_serial.text().strip()
        if not serial:
            return
        result = self.db.lookup_by_serial_or_barcode(serial)
        product = result.get("product")
        matched_batch = result.get("matched_batch")

        if not product and matched_batch:
            with self.db.get_connection() as conn:
                p_row = conn.execute("SELECT * FROM products WHERE id=?", (matched_batch["product_id"],)).fetchone()
                if p_row:
                    product = dict(p_row)

        if product:
            target_prod_id = int(product["id"])
            found_index = -1
            for index in range(self.cb_sale_prod.count()):
                data = self.cb_sale_prod.itemData(index)
                if data and int(data.get("id", -1)) == target_prod_id:
                    found_index = index
                    break

            if found_index >= 0:
                self.cb_sale_prod.setCurrentIndex(found_index)

            # Crucial Automation: IF query results in only one unique cargo linked to that
            # specific serial/item (or matched a specific batch directly), select it in
            # "محموله موجود" and instantly auto-fill all dependent cascading fields!
            if matched_batch is not None:
                target_batch_id = int(matched_batch["id"])
                for b_idx in range(self.cb_sale_batch.count()):
                    b_data = self.cb_sale_batch.itemData(b_idx)
                    if b_data and int(b_data.get("id", -1)) == target_batch_id:
                        self.cb_sale_batch.setCurrentIndex(b_idx)
                        self._on_sale_batch_changed()
                        break
            elif self.cb_sale_batch.count() == 1:
                self.cb_sale_batch.setCurrentIndex(0)
                self._on_sale_batch_changed()

    def _clear_sale_form(self):
        self.selected_sale_id = None
        self._selected_sale_row_version = None
        self._editing_sale_invoice_number = None
        self._selected_sale_customer_id = None
        self._set_generated_code_placeholder(self.ed_sale_inv, "sales", "invoice_number", "INV-")
        self.cb_sale_prod.blockSignals(True)
        self.cb_sale_prod.setCurrentIndex(0 if self.cb_sale_prod.count() else -1)
        self.cb_sale_prod.blockSignals(False)
        # Keep «محموله موجود» populated for «همه کالاها», but clear active batch selection.
        self._on_sale_prod_changed(select_first=False)
        self.cb_sale_seller.setCurrentIndex(-1)
        self.cb_sale_seller.clearEditText()
        self._select_default_operator(self.cb_sale_seller)
        if hasattr(self, "cb_sale_customer"):
            self.cb_sale_customer.blockSignals(True)
            self.cb_sale_customer.setCurrentIndex(-1)
            self.cb_sale_customer.clearEditText()
            self.cb_sale_customer.blockSignals(False)
        else:
            self.ed_sale_customer.clear()
        self.ed_sale_phone.clear()
        self.ed_sale_specs.clear()
        self.pr_sale_actual.set_value(0)
        if hasattr(self, "pr_sale_extra"):
            self.pr_sale_extra.set_value(0)
        if hasattr(self, "cb_sale_extra_mode"):
            self.cb_sale_extra_mode.setCurrentIndex(0)
            self.cb_sale_extra_mode.setVisible(False)
        self._editing_sale_cart_idx = None
        if hasattr(self, "btn_s_cart_update"):
            self.btn_s_cart_update.setVisible(False)
        self.pr_sale_paid.set_value(0)
        self.cb_sale_status.setCurrentIndex(0)
        self._set_settlement_meta("sale", {})
        # REQ-01: Never wipe staged _sale_cart_items inside «پاک کردن فرم»
        self._refresh_sale_cart_ui()
        self.ed_war_company.clear()
        self.cb_war_months.setCurrentIndex(0)
        self._synced_sale_war_start = None
        self.dt_war_start.set_date("")
        self.dt_war_end.set_date("")
        if hasattr(self, "dt_sale_date"):
            self.dt_sale_date.set_date(self.get_today_date_str())
        self.ed_sale_serial.clear()
        self.tbl_sales.clearSelection()
        self.cb_sale_qty.setCurrentText("1")
        self._on_sale_batch_changed()
        self._populate_color_checklist(self.btn_sale_colors, [], selected=[])
        self.pr_sale_actual.set_value(0)
        self.pr_sale_paid.set_value(0)
        self.ed_sale_specs.clear()
        self._recalc_sale_live()

    def _reset_sale_after_submit(self):
        self._sale_cart_items = []
        self._clear_sale_form()

    def _on_sale_customer_combo_activated(self, index: int):
        if not hasattr(self, "cb_sale_customer"):
            return
        data = self.cb_sale_customer.itemData(index)
        if isinstance(data, dict) and data.get("id"):
            self._selected_sale_customer_id = int(data["id"])
            clean_name = str(data.get("name") or "")
            self.cb_sale_customer.blockSignals(True)
            self.ed_sale_customer.setText(clean_name)
            self.cb_sale_customer.blockSignals(False)
            self.ed_sale_phone.setText(str(data.get("phone") or ""))

    def _on_sale_customer_text_edited(self, _text: str):
        self._selected_sale_customer_id = None

    def _sale_cart_grand_total(self) -> int:
        hdr_extra = self.pr_sale_extra.get_value() if hasattr(self, "pr_sale_extra") else 0
        if getattr(self, "_sale_cart_items", None):
            return sum(int(item.get("line_total", item.get("line_amount", 0)) or 0) for item in self._sale_cart_items) + hdr_extra
        return (self.pr_sale_actual.get_value() * self.cb_sale_qty.get_qty()) + hdr_extra

    def _refresh_sale_cart_ui(self):
        if hasattr(self, "pr_sale_extra"):
            multi_s = len(self._sale_cart_items) > 1
            self.pr_sale_extra.setEnabled(not multi_s)
            if hasattr(self, "cb_sale_extra_mode"):
                self.cb_sale_extra_mode.setEnabled(not multi_s)
            if multi_s:
                self.pr_sale_extra.setToolTip("در فاکتور چندقلمی، هزینه جانبی کل فاکتور را از پنجره «اقلام فاکتور» تنظیم کنید.")
        if not hasattr(self, "tbl_sale_cart"):
            return
        hdr_extra = self.pr_sale_extra.get_value() if hasattr(self, "pr_sale_extra") else 0
        mode = self.cb_sale_extra_mode.currentData() if hasattr(self, "cb_sale_extra_mode") else "proportional"
        weights = [int(it.get("line_total") or (int(it.get("actual_unit_price") or 0) * int(it.get("qty") or 1))) for it in self._sale_cart_items]
        shares = allocate_extra_cost(hdr_extra, weights, mode)
        rows = []
        items_sum = 0
        for idx, (item, share) in enumerate(zip(self._sale_cart_items, shares), 1):
            base_line = int(item["line_total"])
            items_sum += base_line
            item["extra_cost_share"] = share
            rows.append([
                idx,
                item.get("product_label") or "-",
                item.get("batch_code") or "-",
                item["qty"],
                f"{int(item['actual_unit_price']):,}",
                f"{share:,}",
                f"{base_line + share:,}",
                item.get("serial_number") or "-",
                "، ".join(item.get("colors") or []) or "-",
            ])
        tot_sum = items_sum + hdr_extra
        self._editing_sale_cart_idx = self._populate_table_preserving_cart_selection(
            self.tbl_sale_cart,
            rows,
            getattr(self, "_editing_sale_cart_idx", None),
            getattr(self, "btn_s_cart_update", None),
            getattr(self, "btn_s_cart_cancel", None),
            dirty=getattr(self, "_cart_dirty", {}).get("sale", False),
        )
        self.lbl_sale_cart_total.setText(
            f"تعداد اقلام: {len(rows)} | هزینه جانبی فاکتور: {hdr_extra:,} ت | جمع کل فاکتور فروش: {tot_sum:,} تومان"
        )
        in_popup = isinstance(self.sale_cart_box.parentWidget(), QDialog)
        self.sale_cart_box.setVisible(bool(rows) and in_popup)
        if hasattr(self, "btn_sale_cart_popup"):
            self.btn_sale_cart_popup.setText(f"📋 اقلام فاکتور ({len(rows)} قلم — {tot_sum:,} ت)")
            self.btn_sale_cart_popup.setVisible(bool(rows))
        self._recalc_sale_live()

    def _on_sale_cart_row_selected(self):
        if self._guard_cart_selection_switch("sale", self.tbl_sale_cart, getattr(self, "_editing_sale_cart_idx", None)):
            return
        rows = self._get_selected_row_indices(self.tbl_sale_cart)
        if not rows or not (0 <= rows[0] < len(self._sale_cart_items)):
            self._editing_sale_cart_idx = None
            self._set_cart_dirty_state("sale", False)
            return
        idx = rows[0]
        self._editing_sale_cart_idx = idx
        it = self._sale_cart_items[idx]
        if not hasattr(self, "_cart_loading"):
            self._cart_loading = {}
        self._cart_loading["sale"] = True
        try:
            p_idx = next(
                (i for i in range(self.cb_sale_prod.count())
                 if isinstance(self.cb_sale_prod.itemData(i), dict)
                 and int(self.cb_sale_prod.itemData(i).get("id", -1)) == int(it["product_id"])),
                -1,
            )
            if p_idx >= 0:
                self.cb_sale_prod.blockSignals(True)
                self.cb_sale_prod.setCurrentIndex(p_idx)
                self.cb_sale_prod.blockSignals(False)
            self._on_sale_prod_changed(include_batch_id=int(it["batch_id"]), select_first=False)
            b_idx = next(
                (i for i in range(self.cb_sale_batch.count())
                 if isinstance(self.cb_sale_batch.itemData(i), dict)
                 and int(self.cb_sale_batch.itemData(i).get("id", -1)) == int(it["batch_id"])),
                -1,
            )
            if b_idx >= 0:
                self.cb_sale_batch.blockSignals(True)
                self.cb_sale_batch.setCurrentIndex(b_idx)
                self.cb_sale_batch.blockSignals(False)
                self._on_sale_batch_changed()
            self.cb_sale_qty.setCurrentText(str(int(it.get("qty") or 1)))
            self.pr_sale_suggest.set_value(int(it.get("suggested_unit_price") or 0))
            self.pr_sale_actual.set_value(int(it.get("actual_unit_price") or 0))
            self.ed_sale_serial.setText(str(it.get("serial_number") or ""))
            self.ed_sale_specs.setText(str(it.get("specifications") or ""))
            avail_c = self._decode_colors((self.cb_sale_batch.currentData() or {}).get("colors_json"))
            sel_c = list(it.get("colors") or [])
            self._populate_color_checklist(self.btn_sale_colors, list(dict.fromkeys(avail_c + sel_c)), selected=sel_c)
            self.ed_war_company.setText(str(it.get("warranty_company") or ""))
            self.dt_war_start.set_date(str(it.get("warranty_start") or ""))
            w_days = int(it.get("warranty_days") or (int(it.get("warranty_months") or 0) * 30))
            if w_days:
                w_idx = self.cb_war_months.findData(w_days)
                if w_idx >= 0:
                    self.cb_war_months.setCurrentIndex(w_idx)
            else:
                self.cb_war_months.setCurrentIndex(0)
            self.dt_war_end.set_date(str(it.get("warranty_end") or ""))
        finally:
            self._cart_loading["sale"] = False
        self._set_cart_dirty_state("sale", False)

    def _update_selected_sale_cart_item(self):
        idx = getattr(self, "_editing_sale_cart_idx", None)
        if idx is None or not (0 <= idx < len(self._sale_cart_items)):
            return
        prod = self.cb_sale_prod.currentData()
        batch = self.cb_sale_batch.currentData()
        if not prod or not batch:
            QMessageBox.warning(self, "خطا", "محموله دارای موجودی را انتخاب کنید.")
            return
        product_id = int(batch["product_id"]) if prod.get("_all_products") else int(prod["id"])
        if product_id != int(batch["product_id"]):
            QMessageBox.warning(self, "عدم تطابق کالا", "محموله انتخاب‌شده متعلق به کالای دیگری است.")
            return
        qty_to_sell = self.cb_sale_qty.get_qty()
        sale_colors = self._checked_colors(self.btn_sale_colors)
        if len(sale_colors) > qty_to_sell:
            QMessageBox.warning(self, "تعداد رنگ‌ها", "تعداد رنگ‌های انتخاب‌شده نمی‌تواند از تعداد فروش بیشتر باشد.")
            return
        act_u = self.pr_sale_actual.get_value()
        sug_u = self.pr_sale_suggest.get_value()
        if act_u != sug_u and not self._require_license_feature("price_edit"):
            return
        war_days = self._get_warranty_days()
        cur = self._sale_cart_items[idx]
        self._sale_cart_items[idx] = {
            **cur,
            "product_id": product_id,
            "product_label": self._format_product_picker_label(batch),
            "batch_id": int(batch["id"]),
            "batch_code": str(batch.get("purchase_invoice_code") or batch.get("batch_code") or ""),
            "qty": qty_to_sell,
            "suggested_unit_price": sug_u,
            "actual_unit_price": act_u,
            "line_total": act_u * qty_to_sell,
            "unit_cost_price": int(batch.get("unit_cost_price") or 0),
            "serial_number": self.ed_sale_serial.text().strip(),
            "specifications": self.ed_sale_specs.text().strip(),
            "colors": sale_colors,
            "warranty_company": self.ed_war_company.text().strip(),
            "warranty_start": self.dt_war_start.get_date(),
            "warranty_months": war_days // 30,
            "warranty_days": war_days,
            "warranty_end": self.dt_war_end.get_date(),
            "expected_batch_row_version": batch.get("row_version"),
        }
        self._editing_sale_cart_idx = None
        self._set_cart_dirty_state("sale", False)
        self._refresh_sale_cart_ui()
        inv_no = getattr(self, "_editing_sale_invoice_number", None)
        if inv_no and self._sale_cart_items:
            try:
                self._update_selected_sale()
            except Exception:
                pass

    def _stage_sale_item(self):
        if not self._require_license_feature("multi_item_invoices"):
            return
        prod = self.cb_sale_prod.currentData()
        batch = self.cb_sale_batch.currentData()
        if not prod or not batch:
            QMessageBox.warning(self, "خطا", "محموله دارای موجودی را انتخاب کنید.")
            return
        product_id = int(batch["product_id"]) if prod.get("_all_products") else int(prod["id"])
        if product_id != int(batch["product_id"]):
            QMessageBox.warning(self, "عدم تطابق کالا", "محموله انتخاب‌شده متعلق به کالای دیگری است.")
            return
        qty_to_sell = self.cb_sale_qty.get_qty()
        sale_colors = self._checked_colors(self.btn_sale_colors)
        if len(sale_colors) > qty_to_sell:
            QMessageBox.warning(self, "تعداد رنگ‌ها", "تعداد رنگ‌های انتخاب‌شده نمی‌تواند از تعداد فروش بیشتر باشد.")
            return
        act_u = self.pr_sale_actual.get_value()
        sug_u = self.pr_sale_suggest.get_value()
        if act_u != sug_u and not self._require_license_feature("price_edit"):
            return
        war_days = self._get_warranty_days()
        self._sale_cart_items.append({
            "product_id": product_id,
            "product_label": self._format_product_picker_label(batch),
            "batch_id": int(batch["id"]),
            "batch_code": str(batch.get("batch_code") or ""),
            "qty": qty_to_sell,
            "suggested_unit_price": sug_u,
            "actual_unit_price": act_u,
            "line_total": act_u * qty_to_sell,
            "unit_cost_price": int(batch.get("unit_cost_price") or 0),
            "serial_number": self.ed_sale_serial.text().strip(),
            "specifications": self.ed_sale_specs.text().strip(),
            "colors": sale_colors,
            "warranty_company": self.ed_war_company.text().strip(),
            "warranty_start": self.dt_war_start.get_date(),
            "warranty_months": war_days // 30,
            "warranty_days": war_days,
            "warranty_end": self.dt_war_end.get_date(),
            "expected_batch_row_version": batch.get("row_version"),
        })
        self.ed_sale_serial.clear()
        self.cb_sale_qty.setCurrentText("1")
        avail_colors = self._decode_colors((batch or {}).get("colors_json"))
        self._populate_color_checklist(self.btn_sale_colors, avail_colors, selected=[])
        self._refresh_sale_cart_ui()

    def _remove_selected_sale_cart_item(self):
        if not hasattr(self, "tbl_sale_cart"):
            return
        rows = sorted(self._get_selected_row_indices(self.tbl_sale_cart), reverse=True)
        if not rows:
            return
        for r in rows:
            if 0 <= r < len(self._sale_cart_items):
                self._sale_cart_items.pop(r)
        self._refresh_sale_cart_ui()

    def _on_sale_paid_edited(self, *_):
        if normalize_settlement_status_label(self.cb_sale_status.currentText()).startswith("تسویه شده"):
            self._sale_paid_manual = True
        self._recalc_sale_live()

    def _on_sale_status_changed(self, st):
        self._sale_paid_manual = False
        st_clean = str(st or "").strip().replace("\u200c", " ")
        is_unsettled = st_clean == "تسویه نشده"
        tot = self._sale_cart_grand_total()
        if st_clean == "تسویه شده":
            self.pr_sale_paid.set_value(tot)
        elif is_unsettled:
            self.pr_sale_paid.set_value(0)
            self._set_settlement_meta("sale", {})
        self._recalc_sale_live()

    def _recalc_sale_live(self):
        b = self.cb_sale_batch.currentData()
        cost_u = int(b["unit_cost_price"]) if b else 0
        sug_u = self.pr_sale_suggest.get_value()
        act_u = self.pr_sale_actual.get_value()
        qty = self.cb_sale_qty.get_qty()

        cur_status = self.cb_sale_status.currentText().strip()
        total_bill = self._sale_cart_grand_total()
        if cur_status.startswith("تسویه‌شده") or cur_status == "تسویه شده":
            if not getattr(self, "_sale_paid_manual", False):
                self.pr_sale_paid.blockSignals(True)
                self.pr_sale_paid.set_value(total_bill)
                self.pr_sale_paid.blockSignals(False)
        elif cur_status.replace("\u200c", " ").strip() == "تسویه نشده":
            self.pr_sale_paid.blockSignals(True)
            self.pr_sale_paid.set_value(0)
            self.pr_sale_paid.blockSignals(False)

        if getattr(self, "_sale_cart_items", None):
            profit_total = sum(
                (int(it.get("actual_unit_price") or 0) - int(it.get("unit_cost_price") or 0)) * int(it.get("qty") or 1)
                for it in self._sale_cart_items
            )
            diff_total = sum(
                (int(it.get("actual_unit_price") or 0) - int(it.get("suggested_unit_price") or 0)) * int(it.get("qty") or 1)
                for it in self._sale_cart_items
            )
        else:
            profit_total = (act_u - cost_u) * qty
            diff_total = (act_u - sug_u) * qty
        meta = getattr(self, "_settlement_dialog_meta", {}).get("sale", {})
        paid_val = self.pr_sale_paid.get_value() if hasattr(self, "pr_sale_paid") else total_bill
        var_info = evaluate_amount_variance(
            paid_val,
            total_bill,
            meta.get("variance_choice", ""),
            is_purchase=False,
            is_dark=getattr(self, "is_dark_theme", False),
        )
        if cur_status.startswith("تسویه‌نشده") or cur_status == "تسویه نشده":
            diff_txt = f"بدهی مشتری: {total_bill:,} تومان"
            color_css = "#dc2626"
        elif diff_total != 0:
            unit_var = evaluate_amount_variance(
                act_u * qty if not getattr(self, "_sale_cart_items", None) else total_bill,
                sug_u * qty if not getattr(self, "_sale_cart_items", None) else (total_bill - diff_total),
                meta.get("variance_choice", ""),
                is_purchase=False,
                is_dark=getattr(self, "is_dark_theme", False),
            )
            diff_txt = unit_var["label_fa"]
            color_css = unit_var["color_hex"] if profit_total >= 0 else "#dc2626"
        else:
            diff_txt = var_info["label_fa"]
            color_css = "#dc2626" if profit_total < 0 else var_info["color_hex"]

        self.lbl_sale_summary.setText(
            f"{diff_txt}   |   مبلغ کل فاکتور: {total_bill:,} تومان   |   سود فروش: {profit_total:,} تومان"
        )
        self.lbl_sale_summary.setStyleSheet(f"color: {color_css}; font-weight: bold;")

    def _get_warranty_days(self):
        """Return warranty duration in days for preset or manually typed values (REQ-1)."""
        curr_text = normalize_digits(self.cb_war_months.currentText()).strip()
        if not curr_text or curr_text == "0" or curr_text == "بدون گارانتی":
            return 0
        # If matches an exact preset item, return its associated data
        idx = self.cb_war_months.findText(curr_text)
        if idx >= 0:
            data = self.cb_war_months.itemData(idx)
            if data is not None:
                return max(0, int(data))
        # Otherwise parse custom entry
        match = re.search(r"\d+", curr_text)
        if not match:
            return 0
        amount = max(0, int(match.group(0)))
        if "سال" in curr_text or "y" in curr_text.lower():
            return amount * 365
        if "ماه" in curr_text or "m" in curr_text.lower():
            return amount * 30
        if "هفته" in curr_text or "w" in curr_text.lower():
            return amount * 7
        if "روز" in curr_text or "d" in curr_text.lower():
            return amount
        # Bare number without unit (e.g., 6, 12, 18, 24, 0)
        if amount <= 36:
            return amount * 30  # Months context in retail warranty
        return amount

    def _on_sale_date_changed(self, new_date: str):
        days = self._get_warranty_days()
        if not new_date:
            self._recalc_warranty_end()
            return
        cur_start = self.dt_war_start.get_date()
        synced = getattr(self, "_synced_sale_war_start", None)
        if (days > 0 and not cur_start) or (synced and cur_start == synced):
            self.dt_war_start.blockSignals(True)
            self.dt_war_start.set_date(new_date)
            self.dt_war_start.blockSignals(False)
            self._synced_sale_war_start = new_date
        self._recalc_warranty_end()

    def _recalc_warranty_end(self, *_):
        days = self._get_warranty_days()
        if not days:
            self.dt_war_start.blockSignals(True)
            self.dt_war_start.set_date("")
            self.dt_war_start.blockSignals(False)
            self._synced_sale_war_start = ""
            self.dt_war_end.set_date("")
            return
        base_date = self.dt_war_start.get_date()
        if not base_date and hasattr(self, "dt_sale_date"):
            sale_d = self.dt_sale_date.get_date()
            if sale_d:
                self.dt_war_start.blockSignals(True)
                self.dt_war_start.set_date(sale_d)
                self.dt_war_start.blockSignals(False)
                self._synced_sale_war_start = sale_d
                base_date = sale_d
        self.dt_war_end.set_date(
            add_jalali_days(base_date, days, cal_type=self.get_active_calendar())
            if base_date
            else ""
        )

    def _save_new_sale(self):
        if not self._require_license_write_allowed():
            return
        cart = list(getattr(self, "_sale_cart_items", []) or [])
        if not cart:
            prod = self.cb_sale_prod.currentData()
            batch = self.cb_sale_batch.currentData()
            if not prod or not batch:
                QMessageBox.warning(
                    self, "خطا", "محموله دارای موجودی را انتخاب کنید."
                )
                return
            product_id = int(batch["product_id"]) if prod.get("_all_products") else int(prod["id"])
            if product_id != int(batch["product_id"]):
                QMessageBox.warning(
                    self, "عدم تطابق کالا",
                    "محموله انتخاب‌شده متعلق به کالای دیگری است. لطفاً دوباره انتخاب کنید."
                )
                return
            qty_to_sell = self.cb_sale_qty.get_qty()
            sale_colors = self._checked_colors(self.btn_sale_colors)
            if len(sale_colors) > qty_to_sell:
                QMessageBox.warning(
                    self, "تعداد رنگ‌ها",
                    "تعداد رنگ‌های انتخاب‌شده نمی‌تواند از تعداد فروش بیشتر باشد."
                )
                return
            war_days = self._get_warranty_days()
            cart = [{
                "product_id": product_id,
                "batch_id": int(batch["id"]),
                "qty": qty_to_sell,
                "suggested_unit_price": self.pr_sale_suggest.get_value(),
                "actual_unit_price": self.pr_sale_actual.get_value(),
                "serial_number": self.ed_sale_serial.text().strip(),
                "specifications": self.ed_sale_specs.text().strip(),
                "colors": sale_colors,
                "warranty_company": self.ed_war_company.text().strip(),
                "warranty_start": self.dt_war_start.get_date(),
                "warranty_months": war_days // 30,
                "warranty_days": war_days,
                "warranty_end": self.dt_war_end.get_date(),
                "expected_batch_row_version": batch.get("row_version"),
            }]
            kept_all_prods = bool(prod.get("_all_products"))
            kept_prod_id = None if kept_all_prods else int(prod["id"])
            kept_batch_id = int(batch["id"])
            kept_actual = self.pr_sale_actual.get_value()
            kept_suggest = self.pr_sale_suggest.get_value()
            kept_serial = self.ed_sale_serial.text().strip()
            kept_specs = self.ed_sale_specs.text().strip()
            kept_war_company = self.ed_war_company.text().strip()
            was_multi_cart = False
        else:
            if len(cart) > 1 and not self._require_license_feature("multi_item_invoices"):
                return
            kept_all_prods = True
            kept_prod_id = None
            kept_batch_id = int(cart[-1]["batch_id"])
            kept_actual = int(cart[-1]["actual_unit_price"])
            kept_suggest = int(cart[-1]["suggested_unit_price"])
            kept_serial = str(cart[-1].get("serial_number") or "")
            kept_specs = str(cart[-1].get("specifications") or "")
            kept_war_company = str(cart[-1].get("warranty_company") or "")
            was_multi_cart = True

        sale_d = self.dt_sale_date.get_date() if hasattr(self, "dt_sale_date") else ""
        now_dt = f"{sale_d} {self.get_now_time_str()}".strip() if sale_d else self.get_now_datetime_str()
        kept_seller_id = self.cb_sale_seller.currentData()
        kept_paid = self.pr_sale_paid.get_value()
        kept_status = self.cb_sale_status.currentText().strip()
        kept_customer = self.ed_sale_customer.text().strip()
        kept_phone = self.ed_sale_phone.text().strip()
        selected_cust_id = getattr(self, "_selected_sale_customer_id", None)

        meta = self._get_settlement_meta("sale")
        if meta.get("settlement_status"):
            kept_status = str(meta.get("settlement_status"))
        is_unsettled = kept_status.replace("\u200c", " ").strip() == "تسویه نشده"
        subtype_val = str(meta.get("settlement_subtype") or "نقدی") if not is_unsettled else ""
        is_installment = (not is_unsettled) and ("اقساط" in subtype_val)
        if is_installment and not self._require_license_feature("installments"):
            return
        if any(int(it.get("actual_unit_price", 0)) != int(it.get("suggested_unit_price", 0)) for it in cart):
            if not self._require_license_feature("price_edit"):
                return
        is_check = (not is_unsettled) and ("چک" in subtype_val)
        if is_check and not self._require_license_feature("checks_manage"):
            return
        chk_due = str(meta.get("check_due_date") or "") if is_check else ""
        chk_status = str(meta.get("check_status") or "pending") if is_check else ""

        inst_plan_payload = meta.get("installment_plan") if is_installment else None
        if is_installment and not isinstance(inst_plan_payload, dict):
            inst_plan_payload = {
                "down_payment": self.pr_sale_paid.get_value(),
                "count": 4,
                "interval_days": 30,
                "start_due_date": sale_d or self.get_today_date_str(),
                "cal_type": self.get_active_calendar(),
                "first_installment_paid": True,
            }
        db_settlement_status = kept_status
        hdr_extra = self.pr_sale_extra.get_value() if hasattr(self, "pr_sale_extra") else 0
        hdr_extra_mode = self.cb_sale_extra_mode.currentData() if hasattr(self, "cb_sale_extra_mode") else "proportional"
        if hdr_extra > 0 and not self._require_license_feature("incidental_costs"):
            return
        op_name = str(self.active_employee.get("name") or "") if self.active_employee else "مدیر سیستم"
        inv_no = self.ed_sale_inv.text().strip()
        res_mode = None
        exp_ver = None

        try:
            while True:
                try:
                    self.db.add_sale_invoice(
                        inv_no,
                        cart,
                        seller_employee_id=kept_seller_id,
                        customer_name=kept_customer,
                        customer_phone=kept_phone,
                        customer_id=selected_cust_id,
                        sale_datetime=now_dt,
                        settlement_status=db_settlement_status,
                        settlement_subtype=subtype_val,
                        paid_amount=kept_paid,
                        payment_type=str(meta.get("payment_type") or ("installment" if is_installment else ("check" if is_check else ("partial" if kept_status == "تسویه جزئی" else "cash")))),
                        check_due_date=chk_due,
                        check_status=chk_status,
                        installment_plan=inst_plan_payload,
                        extra_cost_total=hdr_extra,
                        extra_cost_mode=hdr_extra_mode,
                        operator_name=op_name,
                        conflict_resolution=res_mode,
                        expected_existing_version=exp_ver,
                        enforce_unique_invoice=True,
                    )
                    break
                except DuplicateInvoiceConflictError as conflict:
                    choice = self._ask_duplicate_invoice_resolution(conflict)
                    if choice == "cancel":
                        return
                    res_mode = choice
                    exp_ver = conflict.existing_version if choice == "replace" else None
                except InsufficientStockError as stock_err:
                    self.refresh_all_data()
                    QMessageBox.warning(self, "کمبود موجودی", stock_err.message_fa)
                    return
                except ConcurrencyConflictError as conflict:
                    live = conflict.live_row
                    live_rem = int(live.get("remaining_qty", 0))
                    proceed = _ask_yes_no(
                        self,
                        "هشدار فروش هم‌زمان",
                        f"{conflict.message_fa}\n\nموجودی فعلی: {live_rem} عدد\n"
                        "آیا می‌خواهید با در نظر گرفتن موجودی جدید، فاکتور فروش را ثبت کنید؟",
                    )
                    if not proceed:
                        self.refresh_all_data()
                        return
                    for ln in cart:
                        if int(ln.get("batch_id", 0)) == int(conflict.record_id or 0):
                            ln["expected_batch_row_version"] = conflict.actual_version

            self.refresh_all_data()
            if was_multi_cart or is_installment or is_check:
                self._reset_sale_after_submit()
            else:
                self._restore_persistent_sale_form(
                    all_products=kept_all_prods,
                    prod_id=kept_prod_id,
                    batch_id=kept_batch_id,
                    seller_id=kept_seller_id,
                    qty=int(cart[-1]["qty"]),
                    actual_price=kept_actual,
                    suggest_price=kept_suggest,
                    paid_amount=kept_paid,
                    status=kept_status,
                    customer_name=kept_customer,
                    customer_phone=kept_phone,
                    war_company=kept_war_company,
                    sale_date=sale_d,
                    serial_number=kept_serial,
                    specifications=kept_specs,
                )
        except Exception as e:
            QMessageBox.critical(self, "خطا در ثبت فروش", str(e))

    def _restore_persistent_sale_form(
        self,
        *,
        all_products,
        prod_id,
        batch_id,
        seller_id,
        qty,
        actual_price,
        suggest_price,
        paid_amount,
        status,
        customer_name,
        customer_phone,
        war_company,
        sale_date,
        serial_number,
        specifications,
    ):
        """REQ-03: Keep sales form populated across rapid multi-sales, advance invoice/reset color+warranty & refresh live batch stock."""
        self.selected_sale_id = None
        self._selected_sale_row_version = None
        self.tbl_sales.clearSelection()

        self.cb_sale_prod.blockSignals(True)
        if all_products:
            self.cb_sale_prod.setCurrentIndex(0 if self.cb_sale_prod.count() else -1)
        elif prod_id is not None:
            for idx in range(self.cb_sale_prod.count()):
                data = self.cb_sale_prod.itemData(idx)
                if isinstance(data, dict) and int(data.get("id", -1)) == int(prod_id):
                    self.cb_sale_prod.setCurrentIndex(idx)
                    break
        self.cb_sale_prod.blockSignals(False)
        self._on_sale_prod_changed()

        live_batch = None
        for idx in range(self.cb_sale_batch.count()):
            b_data = self.cb_sale_batch.itemData(idx)
            if isinstance(b_data, dict) and int(b_data.get("id", -1)) == int(batch_id):
                self.cb_sale_batch.blockSignals(True)
                self.cb_sale_batch.setCurrentIndex(idx)
                self.cb_sale_batch.blockSignals(False)
                self._on_sale_batch_changed()
                live_batch = b_data
                break

        if seller_id is not None:
            for idx in range(self.cb_sale_seller.count()):
                if self.cb_sale_seller.itemData(idx) == seller_id:
                    self.cb_sale_seller.setCurrentIndex(idx)
                    break

        if live_batch is not None:
            live_rem = max(1, int(live_batch.get("remaining_qty", 1)))
            self.cb_sale_qty.setCurrentText(str(max(1, min(int(qty), live_rem))))
            self.pr_sale_suggest.set_value(int(live_batch.get("suggested_sell_price", suggest_price)))
            self.pr_sale_actual.set_value(actual_price)
            self.ed_sale_specs.setText(specifications)

        self.cb_sale_status.blockSignals(True)
        self.cb_sale_status.setCurrentText(status)
        self.cb_sale_status.blockSignals(False)
        self.pr_sale_paid.set_value(paid_amount)

        self.cb_sale_customer.blockSignals(True)
        self.ed_sale_customer.setText(customer_name)
        self.cb_sale_customer.blockSignals(False)
        self.ed_sale_phone.setText(customer_phone)
        self.ed_war_company.setText(war_company)
        self.ed_sale_serial.setText(serial_number)
        if sale_date and hasattr(self, "dt_sale_date"):
            self.dt_sale_date.blockSignals(True)
            self.dt_sale_date.set_date(sale_date)
            self.dt_sale_date.blockSignals(False)

        # Reset ONLY: شماره فاکتور، انتخاب رنگ، تاریخ شروع/اتمام/مدت گارانتی
        self.ed_sale_inv.clear()
        self._set_generated_code_placeholder(self.ed_sale_inv, "sales", "invoice_number", "INV-")
        avail_colors = self._decode_colors((self.cb_sale_batch.currentData() or {}).get("colors_json"))
        self._populate_color_checklist(self.btn_sale_colors, avail_colors, selected=[])

        self.cb_war_months.blockSignals(True)
        self.cb_war_months.setCurrentIndex(0)
        self.cb_war_months.blockSignals(False)
        self._synced_sale_war_start = None
        self.dt_war_start.blockSignals(True)
        self.dt_war_start.set_date("")
        self.dt_war_start.blockSignals(False)
        self.dt_war_end.set_date("")
        self._recalc_sale_live()

    def _get_batch_sale_specs(self, batch_id):
        with self.db.get_connection() as conn:
            row = conn.execute(
                "SELECT final_specs, initial_specs FROM batches WHERE id=?",
                (batch_id,),
            ).fetchone()
        return (row["final_specs"] or row["initial_specs"] or "") if row else ""

    def _on_sale_row_selected(self):
        if self._guard_unsaved_cart_report_pick(
            self.tbl_sales, getattr(self, "_sale_cart_items", []), "_editing_sale_invoice_number"
        ):
            return
        selected = self.tbl_sales.selectedItems()
        if not selected:
            self.selected_sale_id = None
            self._selected_sale_row_version = None
            self._editing_sale_invoice_number = None
            self._sale_cart_items = []
            self._refresh_sale_cart_ui()
            return
        row_index = selected[0].row()
        self.selected_sale_id = int(self.tbl_sales.item(row_index, 0).text())
        detail = self.db.get_sale_invoice_detail(self.selected_sale_id)
        if not detail or not detail.get("items"):
            return
        inv_items = detail["items"]
        self._editing_sale_invoice_number = detail.get("invoice_number") or None
        self._selected_sale_invoice_version = int(detail.get("row_version") or 1)
        sale = next((it for it in inv_items if int(it["id"]) == int(self.selected_sale_id)), inv_items[0])
        self._selected_sale_row_version = int(sale.get("row_version") or 1)
        self._selected_sale_customer_id = detail.get("customer_id")

        if len(inv_items) > 1:
            self._cart_loading["sale"] = True
            self._editing_sale_cart_idx = next(
                (i for i, it in enumerate(inv_items) if int(it["id"]) == int(self.selected_sale_id)),
                0,
            )
            self._sale_cart_items = [
                {
                    "product_id": int(it["product_id"]),
                    "product_label": self._format_product_picker_label(it),
                    "batch_id": int(it["batch_id"]),
                    "batch_code": str(it.get("purchase_invoice_code") or it.get("batch_code") or ""),
                    "qty": int(it["qty"]),
                    "suggested_unit_price": int(it["suggested_unit_price"]),
                    "actual_unit_price": int(it["actual_unit_price"]),
                    "line_total": int(it["total_amount"]),
                    "unit_cost_price": int(it.get("unit_cost_price") or 0),
                    "serial_number": str(it.get("serial_number") or ""),
                    "specifications": str(it.get("specifications") or ""),
                    "colors": self._decode_colors(it.get("colors_json")),
                    "warranty_company": str(it.get("warranty_company") or ""),
                    "warranty_start": str(it.get("warranty_start") or ""),
                    "warranty_months": int(it.get("warranty_months") or 0),
                    "warranty_days": int(it.get("warranty_days") or 0),
                    "warranty_end": str(it.get("warranty_end") or ""),
                    "notes": str(it.get("notes") or ""),
                }
                for it in inv_items
            ]
        else:
            self._sale_cart_items = []

        # Restore selectors in dependency order: product -> batches -> batch -> seller.
        product_index = next(
            (
                index for index in range(self.cb_sale_prod.count())
                if isinstance(self.cb_sale_prod.itemData(index), dict)
                and int(self.cb_sale_prod.itemData(index).get("id", 0))
                == int(sale["product_id"])
            ),
            -1,
        )
        if product_index < 0:
            product_data = {
                "id": int(sale["product_id"]), "code": sale.get("product_code") or "",
                "name": sale.get("product_name") or "", "category": sale.get("product_category") or "",
                "sub_category": sale.get("product_sub_category") or "", "brand": sale.get("product_brand") or "",
                "model": sale.get("product_model") or "", "specs_json": "{}",
                "description": "",
            }
            product_index = self.cb_sale_prod.count()
            self.cb_sale_prod.addItem(
                bidi_isolate_text(self._format_product_picker_label(product_data)),
                product_data,
            )
        self.cb_sale_prod.blockSignals(True)
        self.cb_sale_prod.setCurrentIndex(product_index)
        self.cb_sale_prod.blockSignals(False)
        self._on_sale_prod_changed(include_batch_id=int(sale["batch_id"]))

        batch_index = next(
            (
                index for index in range(self.cb_sale_batch.count())
                if isinstance(self.cb_sale_batch.itemData(index), dict)
                and int(self.cb_sale_batch.itemData(index).get("id", 0))
                == int(sale["batch_id"])
            ),
            -1,
        )
        if batch_index >= 0:
            self.cb_sale_batch.setCurrentIndex(batch_index)

        seller_id = detail.get("seller_employee_id")
        seller_index = self.cb_sale_seller.findData(seller_id)
        self.cb_sale_seller.setCurrentIndex(seller_index if seller_index >= 0 else -1)

        self.ed_sale_inv.setText(detail.get("invoice_number") or "")
        if hasattr(self, "cb_sale_customer"):
            self.cb_sale_customer.blockSignals(True)
            self.ed_sale_customer.setText(detail.get("customer_name") or "")
            self.cb_sale_customer.blockSignals(False)
        else:
            self.ed_sale_customer.setText(detail.get("customer_name") or "")
        self.ed_sale_phone.setText(detail.get("customer_phone") or "")
        self.cb_sale_qty.setCurrentText(str(sale["qty"]))
        self.pr_sale_suggest.set_value(int(sale["suggested_unit_price"] or 0))
        self.pr_sale_actual.set_value(int(sale["actual_unit_price"] or 0))
        if hasattr(self, "pr_sale_extra"):
            self.pr_sale_extra.blockSignals(True)
            self.pr_sale_extra.set_value(int(detail.get("extra_cost_total") or 0))
            self.pr_sale_extra.blockSignals(False)
        if hasattr(self, "cb_sale_extra_mode"):
            idx_em = self.cb_sale_extra_mode.findData(detail.get("extra_cost_mode") or "proportional")
            self.cb_sale_extra_mode.blockSignals(True)
            self.cb_sale_extra_mode.setCurrentIndex(idx_em if idx_em >= 0 else 0)
            self.cb_sale_extra_mode.setVisible(int(detail.get("extra_cost_total") or 0) > 0)
            self.cb_sale_extra_mode.blockSignals(False)
        st_text = normalize_settlement_status_label(
            detail.get("settlement_status") or "تسویه‌شده",
            detail.get("payment_type") or "",
            detail.get("paid_amount") or 0,
            detail.get("invoice_total") or 0,
        )
        self.cb_sale_status.blockSignals(True)
        self.cb_sale_status.setCurrentText(st_text)
        self.cb_sale_status.blockSignals(False)
        self._on_sale_status_changed(st_text)
        self._set_settlement_meta("sale", detail)
        self.pr_sale_paid.set_value(int(detail.get("paid_amount") or 0))
        self.ed_sale_serial.setText(sale.get("serial_number") or "")
        self.ed_sale_specs.setText(sale.get("specifications") or "")

        avail_colors = self._decode_colors((self.cb_sale_batch.currentData() or {}).get("colors_json"))
        sold_colors = self._decode_colors(sale.get("colors_json"))
        self._populate_color_checklist(
            self.btn_sale_colors, list(dict.fromkeys(avail_colors + sold_colors)),
            selected=sold_colors,
        )

        self.ed_war_company.setText(sale.get("warranty_company") or "")
        if hasattr(self, "dt_sale_date"):
            raw_sale_dt = str(detail.get("sale_datetime") or "").strip()
            sale_date_part = raw_sale_dt.split(" ", 1)[0] if raw_sale_dt else ""
            self.dt_sale_date.blockSignals(True)
            self.dt_sale_date.set_date(sale_date_part)
            self.dt_sale_date.blockSignals(False)
            self._synced_sale_war_start = sale_date_part or None
        self.dt_war_start.set_date(sale.get("warranty_start") or "")
        duration_days = int(sale.get("warranty_days") or (int(sale.get("warranty_months") or 0) * 30))
        if duration_days:
            index = self.cb_war_months.findData(duration_days)
            if index < 0:
                choices = [
                    (abs(int(self.cb_war_months.itemData(i)) - duration_days), i)
                    for i in range(1, self.cb_war_months.count())
                    if self.cb_war_months.itemData(i) is not None
                ]
                if choices:
                    index = min(choices)[1]
            if index >= 0:
                self.cb_war_months.setCurrentIndex(index)
        else:
            self.cb_war_months.setCurrentIndex(0)
        self.dt_war_end.set_date(sale.get("warranty_end") or "")
        self._refresh_sale_cart_ui()
        self._cart_loading["sale"] = False
        self._set_cart_dirty_state("sale", False)

    def _update_selected_sale(self):
        if not self._require_license_write_allowed():
            return
        if not self.selected_sale_id and not getattr(self, "_editing_sale_invoice_number", None):
            return
        hdr_extra = self.pr_sale_extra.get_value() if hasattr(self, "pr_sale_extra") else 0
        if hdr_extra > 0 and not self._require_license_feature("incidental_costs"):
            return
        inv_no = getattr(self, "_editing_sale_invoice_number", None) or self.ed_sale_inv.text().strip()
        if getattr(self, "_sale_cart_items", None) and inv_no:
            if len(self._sale_cart_items) > 1 and not self._require_license_feature("multi_item_invoices"):
                return
            if any(
                int(it.get("actual_unit_price", 0)) != int(it.get("suggested_unit_price", 0))
                for it in self._sale_cart_items
            ) and not self._require_license_feature("price_edit"):
                return
            try:
                sale_d = self.dt_sale_date.get_date() if hasattr(self, "dt_sale_date") else ""
                now_dt = f"{sale_d} {self.get_now_time_str()}".strip() if sale_d else self.get_now_datetime_str()
                meta = self._get_settlement_meta("sale")
                st_text = str(meta.get("settlement_status") or self.cb_sale_status.currentText().strip())
                is_unsettled = st_text.replace("\u200c", " ").strip() == "تسویه نشده"
                sub_val = str(meta.get("settlement_subtype") or "نقدی") if not is_unsettled else ""
                is_inst = (not is_unsettled) and ("اقساط" in sub_val)
                if is_inst and not self._require_license_feature("installments"):
                    return
                is_chk = (not is_unsettled) and ("چک" in sub_val)
                if is_chk and not self._require_license_feature("checks_manage"):
                    return
                inst_plan = meta.get("installment_plan") if is_inst else None
                if is_inst and not isinstance(inst_plan, dict):
                    inst_plan = {
                        "down_payment": self.pr_sale_paid.get_value(),
                        "count": 4,
                        "interval_days": 30,
                        "start_due_date": sale_d or self.get_today_date_str(),
                        "cal_type": self.get_active_calendar(),
                        "first_installment_paid": True,
                    }
                op_name = str(self.active_employee.get("name") or "") if self.active_employee else "مدیر سیستم"
                ukwargs = {
                    "seller_employee_id": self.cb_sale_seller.currentData(),
                    "customer_name": self.ed_sale_customer.text().strip(),
                    "customer_phone": self.ed_sale_phone.text().strip(),
                    "customer_id": getattr(self, "_selected_sale_customer_id", None),
                    "sale_datetime": now_dt,
                    "settlement_status": st_text,
                    "settlement_subtype": sub_val,
                    "paid_amount": self.pr_sale_paid.get_value(),
                    "payment_type": str(meta.get("payment_type") or ("installment" if is_inst else ("check" if is_chk else ("partial" if st_text == "تسویه جزئی" else "cash")))),
                    "check_due_date": str(meta.get("check_due_date") or "") if is_chk else "",
                    "check_status": str(meta.get("check_status") or "pending") if is_chk else "",
                    "installment_plan": inst_plan,
                    "extra_cost_total": hdr_extra,
                    "extra_cost_mode": (
                        self.cb_sale_extra_mode.currentData()
                        if hasattr(self, "cb_sale_extra_mode")
                        else "proportional"
                    ),
                    "operator_name": op_name,
                    "expected_existing_version": getattr(self, "_selected_sale_invoice_version", None),
                }
                try:
                    self.db.update_sale_invoice(inv_no, self._sale_cart_items, **ukwargs)
                except ConcurrencyConflictError as conflict:
                    choice = self._ask_concurrency_resolution(
                        "تعارض ویرایش هم‌زمان فاکتور فروش",
                        conflict,
                        [f"شماره فاکتور: {inv_no}"],
                    )
                    if choice == "reload":
                        self.refresh_all_data()
                        return
                    if choice == "overwrite":
                        ukwargs["expected_existing_version"] = conflict.actual_version
                        self.db.update_sale_invoice(inv_no, self._sale_cart_items, **ukwargs)
                    else:
                        return
                self._reset_sale_after_submit()
                self.refresh_all_data()
                QMessageBox.information(self, "اصلاح فروش", "فاکتور فروش با موفقیت اصلاح شد.")
                return
            except Exception as exc:
                QMessageBox.critical(self, "خطا", str(exc))
                return

        selected_colors = self._checked_colors(self.btn_sale_colors)
        if len(selected_colors) > self.cb_sale_qty.get_qty():
            QMessageBox.warning(
                self, "تعداد رنگ‌ها",
                "تعداد رنگ‌های انتخاب‌شده نمی‌تواند از تعداد فروش بیشتر باشد."
            )
            return
        try:
            sug_u_single = self.pr_sale_suggest.get_value()
            act_u_single = self.pr_sale_actual.get_value()
            if act_u_single != sug_u_single and not self._require_license_feature("price_edit"):
                return
            war_days = self._get_warranty_days()
            args = (
                self.selected_sale_id,
                self.cb_sale_seller.currentData(),
                self.ed_sale_customer.text().strip(),
                self.cb_sale_qty.get_qty(),
                self.pr_sale_suggest.get_value(),
                self.pr_sale_actual.get_value(),
                self.pr_sale_paid.get_value(),
                self.ed_war_company.text().strip(),
                self.dt_war_start.get_date(),
                war_days // 30,
                self.dt_war_end.get_date(),
                self.ed_sale_serial.text().strip(),
                "",
                self.cb_sale_status.currentText(),
            )
            kwargs = {
                "warranty_days": war_days,
                "specifications": self.ed_sale_specs.text().strip(),
                "colors": selected_colors,
                "customer_phone": self.ed_sale_phone.text().strip(),
                "customer_id": getattr(self, "_selected_sale_customer_id", None),
                "sale_datetime": (self.dt_sale_date.get_date() if hasattr(self, "dt_sale_date") else None),
                "expected_row_version": getattr(self, "_selected_sale_row_version", None),
            }
            try:
                self.db.update_sale(*args, **kwargs)
            except ConcurrencyConflictError as conflict:
                live = conflict.live_row
                choice = self._ask_concurrency_resolution(
                    "تعارض ویرایش هم‌زمان فاکتور فروش",
                    conflict,
                    [f"شماره فاکتور: {live.get('invoice_number', '')} | تعداد فعلی: {live.get('qty', '')}"],
                )
                if choice == "reload":
                    self.refresh_all_data()
                    return
                if choice == "overwrite":
                    kwargs["expected_row_version"] = conflict.actual_version
                    self.db.update_sale(*args, **kwargs)
                else:
                    return
            self.refresh_all_data()
            QMessageBox.information(self, "اصلاح فروش", "ردیف فروش با موفقیت اصلاح شد.")
        except Exception as e:
            QMessageBox.critical(self, "خطا", str(e))

    def _delete_selected_sale(self):
        if not self._require_license_feature("sales"):
            return
        if not self._require_license_write_allowed():
            return
        ids = self._selected_row_ids(self.tbl_sales)
        if not ids and self.selected_sale_id:
            ids = [int(self.selected_sale_id)]
        if not ids:
            return
        if len(ids) == 1:
            mode, inv_no = self._ask_single_or_full_invoice_delete("sale", ids[0])
            if mode == "cancel":
                return
            if mode == "full" and inv_no:
                try:
                    self.db.delete_full_invoice("sale", inv_no)
                    self._clear_sale_form()
                    self.refresh_all_data()
                except Exception as e:
                    QMessageBox.critical(self, "خطا در حذف فاکتور فروش", str(e))
                return
        prompt = (
            "آیا از حذف این فروش و بازگرداندن کالا به موجودی انبار اطمینان دارید؟"
            if len(ids) == 1
            else f"آیا از حذف {len(ids)} ردیف فروش و بازگشت کالاها به موجودی انبار اطمینان دارید؟"
        )
        if _ask_yes_no(self, "حذف فروش", prompt) is True:
            try:
                self.db.delete_sales_batch(ids)
                self._clear_sale_form()
                self.refresh_all_data()
            except Exception as e:
                QMessageBox.critical(self, "خطا در حذف فروش", str(e))

    # =========================================================================
    # ۴-ب. تب پیش‌فاکتور (صدور، ویرایش، چاپ و تبدیل اتمیک به فاکتور فروش/خدمات - REQ-04, REQ-07, REQ-13)
    # =========================================================================
    def _init_tab_proforma(self):
        tab = QWidget()
        layout = QVBoxLayout(tab)
        layout.setContentsMargins(12, 10, 12, 10)
        layout.setSpacing(8)
        self.selected_proforma_id = None
        self._selected_proforma_row_version = None
        self._pf_cart_items = []

        gb = QGroupBox("صدور و مدیریت پیش‌فاکتور (بدون کسر موجودی تا زمان تبدیل قطعی)")
        grid = QGridLayout(gb)
        grid.setContentsMargins(12, 16, 12, 10)
        grid.setHorizontalSpacing(10)
        grid.setVerticalSpacing(7)
        for col in (1, 3, 5):
            grid.setColumnStretch(col, 1)
        for col in (0, 2, 4):
            grid.setColumnStretch(col, 0)

        self.ed_pf_num = SmartLineEdit("")
        self.ed_pf_num.setPlaceholderText("PI-1001")
        self.ed_pf_num.setToolTip("در صورت خالی بودن، شناسه پیش‌فاکتور بعدی (PI-...) خودکار تخصیص می‌یابد.")
        self.cb_pf_prod = SearchableComboBox()
        self.cb_pf_prod.set_exact_enter_selection(True)
        self.cb_pf_prod.currentIndexChanged.connect(lambda _=0: self._on_pf_prod_changed(select_first=True))
        self.cb_pf_prod.activated.connect(lambda _=0: self._on_pf_prod_changed(select_first=True))
        self.cb_pf_batch = SearchableComboBox()
        self.cb_pf_batch.set_exact_enter_selection(True)
        self.cb_pf_batch.currentIndexChanged.connect(self._on_pf_batch_changed)
        self.cb_pf_seller = SearchableComboBox()
        self.cb_pf_seller.setEditable(False)

        self._selected_pf_customer_id = None
        self.cb_pf_customer = SearchableComboBox()
        self.cb_pf_customer.setLayoutDirection(Qt.RightToLeft)
        self.cb_pf_customer.view().setLayoutDirection(Qt.RightToLeft)
        self.cb_pf_customer.lineEdit().setPlaceholderText("نام مشتری را تایپ یا انتخاب کنید...")
        self.cb_pf_customer.activated.connect(self._on_pf_customer_activated)
        self.cb_pf_customer.lineEdit().textEdited.connect(lambda _t="": setattr(self, "_selected_pf_customer_id", None))
        self.ed_pf_customer = self.cb_pf_customer.lineEdit()
        self.ed_pf_phone = SmartLineEdit("")
        self.ed_pf_phone.setPlaceholderText("شماره تماس مشتری...")

        self.ed_pf_serial = SmartLineEdit("")
        self.ed_pf_serial.setPlaceholderText("اسکن بارکدخوان یا تایپ شماره سریال...")
        self.ed_pf_serial.returnPressed.connect(self._on_pf_serial_scanned)
        self.btn_pf_colors = ColorSelectionButton()
        self.ed_pf_specs = SmartLineEdit("مشخصات فنی کالا (اختیاری)...")
        self.ed_pf_specs.setLayoutDirection(Qt.LeftToRight)

        self.cb_pf_qty = QuantitySelector(100)
        self.cb_pf_qty.setEditable(0)
        self.cb_pf_qty.qtyChanged.connect(self._recalc_pf_live)
        self.pr_pf_actual = PriceInput(self.db)
        self.pr_pf_actual.valueChanged.connect(self._recalc_pf_live)
        for _sig in (
            self.cb_pf_prod.currentIndexChanged,
            self.cb_pf_batch.currentIndexChanged,
            self.pr_pf_actual.valueChanged,
            self.cb_pf_qty.qtyChanged,
            self.ed_pf_serial.textChanged,
            self.ed_pf_specs.textChanged,
            self.btn_pf_colors.colorsChanged,
        ):
            _sig.connect(lambda *_: self._mark_cart_dirty("pf"))
        self.pr_pf_suggest = PriceInput(self.db)
        self.pr_pf_suggest.setReadOnly(True)
        self.pr_pf_extra = PriceInput(self.db)
        self.pr_pf_extra.setToolTip("هزینه جانبی در سطح کل پیش‌فاکتور (روی تک‌تک اقلام تکرار نمی‌شود).")
        self.pf_extra_wrap, self.cb_pf_extra_mode = self._build_extra_cost_control(
            self.pr_pf_extra, self._refresh_pf_cart_ui
        )
        self.pr_pf_extra.valueChanged.connect(self._recalc_pf_live)

        self.cb_pf_status = QComboBox()
        self.cb_pf_status.addItems(["تسویه شده", "تسویه نشده"])
        self.cb_pf_status.currentTextChanged.connect(self._on_pf_status_changed)
        pf_st_wrap = QWidget()
        pf_st_h = QHBoxLayout(pf_st_wrap)
        pf_st_h.setContentsMargins(0, 0, 0, 0)
        pf_st_h.setSpacing(6)
        pf_st_h.addWidget(self.cb_pf_status, 1)
        self.btn_pf_settlement_dlg = QPushButton("جزئیات")
        self.btn_pf_settlement_dlg.setObjectName("btnSecondary")
        self.btn_pf_settlement_dlg.setToolTip("باز کردن پنجره جزئیات تسویه، روش پرداخت، چک، اقساط و ترکیبی")
        self.btn_pf_settlement_dlg.clicked.connect(lambda: self._open_settlement_dialog("pf"))
        pf_st_h.addWidget(self.btn_pf_settlement_dlg)

        self.pr_pf_paid = PriceInput(self.db)

        self.dt_pf_date = JalaliDateEdit(default_today=True)
        self.dt_pf_date.dateChanged.connect(self._on_pf_date_changed)
        self.dt_pf_valid_until = JalaliDateEdit(default_today=False)
        self.ed_pf_war_company = SmartLineEdit("شرکت گارانتی‌کننده")
        self.dt_pf_war_start = JalaliDateEdit(default_today=False)
        self.cb_pf_war_months = QComboBox()
        self.cb_pf_war_months.setEditable(True)
        self.cb_pf_war_months.setLineEdit(WarrantyLineEdit("مثلاً 1 سال یا 90 روز", self.cb_pf_war_months))
        self.cb_pf_war_months.setInsertPolicy(QComboBox.NoInsert)
        for label, days in (
            ("بدون گارانتی", 0), ("2 روز", 2), ("1 هفته", 7), ("2 هفته", 14),
            ("1 ماه", 30), ("2 ماه", 60), ("3 ماه", 90), ("6 ماه", 180),
            ("1 سال", 365), ("18 ماه", 540), ("2 سال", 730), ("3 سال", 1095),
        ):
            self.cb_pf_war_months.addItem(label, days)
        self.dt_pf_war_end = JalaliDateEdit(default_today=False)
        self._synced_pf_war_start = None
        self.dt_pf_war_start.dateChanged.connect(self._recalc_pf_warranty_end)
        self.cb_pf_war_months.currentIndexChanged.connect(self._recalc_pf_warranty_end)
        self.cb_pf_war_months.currentTextChanged.connect(self._recalc_pf_warranty_end)
        self.ed_pf_notes = SmartLineEdit("")
        self.ed_pf_notes.setPlaceholderText("توضیحات یا شرایط اعتبار پیش‌فاکتور...")
        for _sig in (
            self.pr_pf_paid.valueChanged,
            self.cb_pf_status.currentIndexChanged,
            self.ed_pf_notes.textChanged,
            self.ed_pf_war_company.textChanged,
            self.dt_pf_war_start.dateChanged,
            self.cb_pf_war_months.currentIndexChanged,
            self.cb_pf_war_months.currentTextChanged,
            self.dt_pf_war_end.dateChanged,
        ):
            _sig.connect(lambda *_: self._mark_cart_dirty("pf"))

        grid.addWidget(QLabel("شناسه پیش‌فاکتور:"), 0, 0)
        grid.addWidget(self.ed_pf_num, 0, 1)
        grid.addWidget(QLabel("انتخاب کالا:"), 0, 2)
        grid.addWidget(self.cb_pf_prod, 0, 3)
        grid.addWidget(QLabel("شماره سریال / بارکد:"), 0, 4)
        grid.addWidget(self.ed_pf_serial, 0, 5)

        grid.addWidget(QLabel("محموله مرجع:"), 1, 0)
        grid.addWidget(self.cb_pf_batch, 1, 1)
        grid.addWidget(QLabel("فروشنده:"), 1, 2)
        grid.addWidget(self.cb_pf_seller, 1, 3)
        grid.addWidget(QLabel("تعداد:"), 1, 4)
        grid.addWidget(self.cb_pf_qty, 1, 5)

        grid.addWidget(QLabel("قیمت واحد پیش‌فاکتور:"), 2, 0)
        grid.addWidget(self.pr_pf_actual, 2, 1)
        grid.addWidget(QLabel("قیمت واحد پیشنهادی:"), 2, 2)
        grid.addWidget(self.pr_pf_suggest, 2, 3)
        grid.addWidget(QLabel("هزینه جانبی فاکتور (تومان):"), 2, 4)
        grid.addWidget(self.pf_extra_wrap, 2, 5)

        grid.addWidget(QLabel("وضعیت تسویه:"), 3, 0)
        grid.addWidget(pf_st_wrap, 3, 1)
        grid.addWidget(QLabel("مبلغ دریافتی / پیش‌پرداخت:"), 3, 2)
        grid.addWidget(self.pr_pf_paid, 3, 3)
        grid.addWidget(QLabel("نام مشتری:"), 3, 4)
        grid.addWidget(self.cb_pf_customer, 3, 5)

        grid.addWidget(QLabel("شماره تماس:"), 4, 0)
        grid.addWidget(self.ed_pf_phone, 4, 1)
        grid.addWidget(QLabel("توضیحات:"), 4, 2)
        grid.addWidget(self.ed_pf_notes, 4, 3)
        self.lbl_pf_colors = QLabel("رنگ‌ها:")
        grid.addWidget(self.lbl_pf_colors, 4, 4)
        grid.addWidget(self.btn_pf_colors, 4, 5)

        grid.addWidget(QLabel("شرکت گارانتی:"), 5, 0)
        grid.addWidget(self.ed_pf_war_company, 5, 1)
        grid.addWidget(QLabel("شروع گارانتی:"), 5, 2)
        grid.addWidget(self.dt_pf_war_start, 5, 3)
        grid.addWidget(QLabel("مدت گارانتی:"), 5, 4)
        grid.addWidget(self.cb_pf_war_months, 5, 5)

        grid.addWidget(QLabel("انقضای گارانتی:"), 6, 0)
        grid.addWidget(self.dt_pf_war_end, 6, 1)
        grid.addWidget(QLabel("تاریخ صدور:"), 6, 2)
        grid.addWidget(self.dt_pf_date, 6, 3)
        grid.addWidget(QLabel("اعتبار تا تاریخ:"), 6, 4)
        grid.addWidget(self.dt_pf_valid_until, 6, 5)

        grid.addWidget(QLabel("مشخصات فنی:"), 7, 0)
        grid.addWidget(self.ed_pf_specs, 7, 1, 1, 5)

        self._editing_pf_cart_idx = None
        self.pf_cart_box = QGroupBox("اقلام افزوده‌شده به پیش‌فاکتور فعلی")
        pf_cl = QVBoxLayout(self.pf_cart_box)
        pf_cl.setContentsMargins(8, 12, 8, 6)
        pf_cl.setSpacing(4)
        self.tbl_pf_cart = self._create_table(
            ["ردیف", "شرح کالا / خدمت", "محموله / نوع", "تعداد", "قیمت واحد (تومان)", "هزینه جانبی", "جمع کل (تومان)", "توضیحات"]
        )
        self.tbl_pf_cart.setMinimumHeight(210)
        self.tbl_pf_cart.setMaximumHeight(285)
        self.tbl_pf_cart.itemSelectionChanged.connect(self._on_pf_cart_row_selected)
        pf_cl.addWidget(self.tbl_pf_cart)
        pf_cfoot = QHBoxLayout()
        self.lbl_pf_cart_total = QLabel("جمع کل پیش‌فاکتور: 0 تومان")
        self.btn_pf_cart_update = QPushButton("✏️ اعمال تغییرات")
        self.btn_pf_cart_update.setObjectName("btnSuccess")
        self.btn_pf_cart_update.setVisible(False)
        self.btn_pf_cart_update.clicked.connect(self._update_selected_pf_cart_item)
        self.btn_pf_cart_cancel = QPushButton("↩️ لغو تغییرات")
        self.btn_pf_cart_cancel.setObjectName("btnSecondary")
        self.btn_pf_cart_cancel.setVisible(False)
        self.btn_pf_cart_cancel.clicked.connect(lambda: self._cancel_cart_item_edit("pf"))
        btn_pf_cart_del = QPushButton("🗑️ حذف ردیف")
        btn_pf_cart_del.setObjectName("btnSecondary")
        btn_pf_cart_del.clicked.connect(self._remove_selected_pf_cart_item)
        pf_cfoot.addWidget(self.lbl_pf_cart_total, 1)
        pf_cfoot.addWidget(self.btn_pf_cart_update)
        pf_cfoot.addWidget(self.btn_pf_cart_cancel)
        pf_cfoot.addWidget(btn_pf_cart_del)
        pf_cl.addLayout(pf_cfoot)
        self.pf_cart_box.setVisible(False)

        self.lbl_pf_summary = QLabel("مبلغ کل پیش‌فاکتور: 0 تومان   |   تخفیف / تشدید: 0 تومان")
        self.lbl_pf_summary.setObjectName("saleSummary")
        grid.addWidget(self.lbl_pf_summary, 10, 0, 1, 6)

        layout.addWidget(gb)

        btn_row = QHBoxLayout()
        btn_clr = QPushButton("پاک کردن فرم")
        btn_clr.setObjectName("btnSecondary")
        btn_clr.clicked.connect(self._clear_proforma_form)
        btn_stage = QPushButton("➕ افزودن قلم به پیش‌فاکتور")
        btn_stage.setObjectName("btnSecondary")
        btn_stage.clicked.connect(self._stage_proforma_item)
        self.btn_pf_cart_popup = QPushButton("📋 اقلام فاکتور (0)")
        self.btn_pf_cart_popup.setObjectName("btnAccent")
        self.btn_pf_cart_popup.setVisible(False)
        self.btn_pf_cart_popup.clicked.connect(
            lambda: self._open_multi_item_cart_popup(
                "اقلام افزوده‌شده به پیش‌فاکتور فعلی",
                self.pf_cart_box,
                self._refresh_pf_cart_ui,
                key="proforma",
            )
        )
        self.btn_pf_save = QPushButton("✅ ثبت پیش‌فاکتور")
        self.btn_pf_save.clicked.connect(self._save_new_proforma)
        self.btn_pf_edit = QPushButton("✏️ ویرایش پیش‌فاکتور")
        self.btn_pf_edit.setObjectName("btnSuccess")
        self.btn_pf_edit.setVisible(False)
        self.btn_pf_edit.clicked.connect(self._update_selected_proforma)
        self.btn_pf_convert = QPushButton("🔄 تبدیل به فاکتور فروش")
        self.btn_pf_convert.setVisible(False)
        self.btn_pf_convert.clicked.connect(self._convert_selected_proforma_to_sale)
        self.btn_pf_del = QPushButton("🗑️ حذف پیش‌فاکتور")
        self.btn_pf_del.setObjectName("btnDanger")
        self.btn_pf_del.setVisible(False)
        self.btn_pf_del.clicked.connect(self._delete_selected_proforma)
        btn_row.addWidget(btn_clr)
        btn_row.addWidget(btn_stage)
        btn_row.addWidget(self.btn_pf_cart_popup)
        btn_row.addWidget(self.btn_pf_save)
        btn_row.addWidget(self.btn_pf_edit)
        btn_row.addWidget(self.btn_pf_convert)
        btn_row.addWidget(self.btn_pf_del)
        btn_row.addStretch()
        layout.addLayout(btn_row)

        self.tbl_proformas = self._create_table(
            [
                "شناسه",
                "شناسه پیش‌فاکتور",
                "تاریخ صدور",
                "اعتبار تا",
                "نام مشتری",
                "شماره تماس",
                "فروشنده",
                "تعداد اقلام",
                "جمع کل (تومان)",
                "وضعیت",
                "فاکتور مرتبط",
                "توضیحات",
            ]
        )
        self.tbl_proformas.setMinimumHeight(290)
        self.tbl_proformas.itemSelectionChanged.connect(self._on_proforma_selected)
        self._add_table_search(btn_row, self.tbl_proformas, "proformas", "🔍 جست‌وجو در پیش‌فاکتورها...")
        layout.addWidget(self.tbl_proformas, 1)

        self._add_scrollable_tab(tab, "📄 پیش‌فاکتور")

    def _on_pf_customer_activated(self, index: int):
        data = self.cb_pf_customer.itemData(index)
        if isinstance(data, dict) and data.get("id"):
            self._selected_pf_customer_id = int(data["id"])
            self.cb_pf_customer.blockSignals(True)
            self.ed_pf_customer.setText(str(data.get("name") or ""))
            self.cb_pf_customer.blockSignals(False)
            self.ed_pf_phone.setText(str(data.get("phone") or ""))

    def _on_pf_prod_changed(self, select_first: bool = False):
        prod = self.cb_pf_prod.currentData()
        self.cb_pf_batch.blockSignals(True)
        self.cb_pf_batch.clear()
        with self.db.get_connection() as conn:
            if prod and not prod.get("_all_products"):
                batches = conn.execute(
                    """SELECT b.*, p.code AS p_code, p.serial_number AS product_serial, p.brand, p.model, p.category, p.sub_category
                       FROM batches b JOIN products p ON p.id=b.product_id
                       WHERE b.product_id=? AND b.remaining_qty > 0
                       ORDER BY b.updated_at DESC, b.id DESC""",
                    (int(prod["id"]),),
                ).fetchall()
            else:
                batches = conn.execute(
                    """SELECT b.*, p.code AS p_code, p.serial_number AS product_serial, p.brand, p.model, p.category, p.sub_category
                       FROM batches b JOIN products p ON p.id=b.product_id
                       WHERE b.remaining_qty > 0
                       ORDER BY b.updated_at DESC, b.id DESC"""
                ).fetchall()
        for row in batches:
            b = dict(row)
            pinv_lbl = b.get("purchase_invoice_code") or b.get("batch_code") or "-"
            bm = " ".join(v for v in (str(b.get("brand") or "").strip(), str(b.get("model") or "").strip()) if v) or b.get("p_code")
            lbl = f"{pinv_lbl} | {bm} | موجودی: {b['remaining_qty']} | {int(b['suggested_sell_price']):,} ت"
            self.cb_pf_batch.addItem(bidi_isolate_text(lbl), b)
        if select_first and self.cb_pf_batch.count():
            self.cb_pf_batch.setCurrentIndex(0)
        else:
            self.cb_pf_batch.setCurrentIndex(-1)
        self.cb_pf_batch.blockSignals(False)
        self._on_pf_batch_changed()

    def _on_pf_batch_changed(self):
        b = self.cb_pf_batch.currentData()
        if isinstance(b, dict):
            sug = int(b.get("suggested_sell_price") or 0)
            self.pr_pf_suggest.set_value(sug)
            self.pr_pf_actual.set_value(sug)
            rem = max(1, int(b.get("remaining_qty") or 1))
            self.cb_pf_qty.set_max_qty(rem)
            batch_serial = str(b.get("serial_numbers") or b.get("product_serial") or "").strip()
            if hasattr(self, "ed_pf_serial"):
                if batch_serial:
                    self.ed_pf_serial.setText(batch_serial)
                elif (self.cb_pf_prod.currentData() or {}).get("_all_products"):
                    self.ed_pf_serial.clear()
            if hasattr(self, "ed_pf_specs"):
                self.ed_pf_specs.setText(str(b.get("final_specs") or b.get("initial_specs") or ""))
            if hasattr(self, "btn_pf_colors"):
                self._populate_color_checklist(self.btn_pf_colors, self._decode_colors(b.get("colors_json")))
        else:
            self.pr_pf_suggest.set_value(0)
            self.pr_pf_actual.set_value(0)
            if hasattr(self, "ed_pf_serial"):
                self.ed_pf_serial.clear()
            if hasattr(self, "ed_pf_specs"):
                self.ed_pf_specs.clear()
            if hasattr(self, "btn_pf_colors"):
                self._populate_color_checklist(self.btn_pf_colors, [])
        self._recalc_pf_live()

    def _on_pf_serial_scanned(self):
        """Barcode scanner / manual Enter handler for Proforma serial field."""
        if not self._require_license_feature("barcode_scanner"):
            return
        serial = self.ed_pf_serial.text().strip()
        if not serial:
            return
        res = self.db.lookup_by_serial_or_barcode(serial)
        product = res.get("product")
        matched_batch = res.get("matched_batch")
        if product:
            pid = int(product["id"])
            for i in range(self.cb_pf_prod.count()):
                d = self.cb_pf_prod.itemData(i)
                if isinstance(d, dict) and int(d.get("id", -1)) == pid:
                    self.cb_pf_prod.setCurrentIndex(i)
                    break
            if matched_batch is not None:
                bid = int(matched_batch["id"])
                for j in range(self.cb_pf_batch.count()):
                    bd = self.cb_pf_batch.itemData(j)
                    if isinstance(bd, dict) and int(bd.get("id", -1)) == bid:
                        self.cb_pf_batch.setCurrentIndex(j)
                        break

    def _get_pf_warranty_days(self) -> int:
        if not hasattr(self, "cb_pf_war_months"):
            return 0
        curr_text = normalize_digits(self.cb_pf_war_months.currentText()).strip()
        if not curr_text or curr_text == "0" or curr_text == "بدون گارانتی":
            return 0
        idx = self.cb_pf_war_months.findText(curr_text)
        if idx >= 0:
            data = self.cb_pf_war_months.itemData(idx)
            if data is not None:
                return max(0, int(data))
        m = re.search(r"\d+", curr_text)
        if not m:
            return 0
        amt = max(0, int(m.group(0)))
        if "سال" in curr_text or "y" in curr_text.lower():
            return amt * 365
        if "ماه" in curr_text or "m" in curr_text.lower():
            return amt * 30
        if "هفته" in curr_text or "w" in curr_text.lower():
            return amt * 7
        if "روز" in curr_text or "d" in curr_text.lower():
            return amt
        return amt * 30 if amt <= 36 else amt

    def _on_pf_date_changed(self, new_date: str):
        days = self._get_pf_warranty_days()
        if new_date and hasattr(self, "dt_pf_war_start"):
            cur_s = self.dt_pf_war_start.get_date()
            synced = getattr(self, "_synced_pf_war_start", None)
            if (days > 0 and not cur_s) or (synced and cur_s == synced):
                self.dt_pf_war_start.blockSignals(True)
                self.dt_pf_war_start.set_date(new_date)
                self.dt_pf_war_start.blockSignals(False)
                self._synced_pf_war_start = new_date
        self._recalc_pf_warranty_end()

    def _recalc_pf_warranty_end(self, *_):
        if not hasattr(self, "dt_pf_war_end"):
            return
        days = self._get_pf_warranty_days()
        if not days:
            self.dt_pf_war_start.blockSignals(True)
            self.dt_pf_war_start.set_date("")
            self.dt_pf_war_start.blockSignals(False)
            self._synced_pf_war_start = ""
            self.dt_pf_war_end.set_date("")
            return
        base_d = self.dt_pf_war_start.get_date()
        if not base_d and hasattr(self, "dt_pf_date"):
            pfd = self.dt_pf_date.get_date()
            if pfd:
                self.dt_pf_war_start.blockSignals(True)
                self.dt_pf_war_start.set_date(pfd)
                self.dt_pf_war_start.blockSignals(False)
                self._synced_pf_war_start = pfd
                base_d = pfd
        self.dt_pf_war_end.set_date(
            add_jalali_days(base_d, days, cal_type=self.get_active_calendar()) if base_d else ""
        )

    def _pf_cart_grand_total(self) -> int:
        hdr_extra = self.pr_pf_extra.get_value() if hasattr(self, "pr_pf_extra") else 0
        if getattr(self, "_pf_cart_items", None):
            return sum(int(it["qty"]) * int(it["actual_unit_price"]) for it in self._pf_cart_items) + hdr_extra
        return (self.pr_pf_actual.get_value() * self.cb_pf_qty.get_qty()) + hdr_extra

    def _on_pf_status_changed(self, st):
        st_clean = str(st or "").strip().replace("\u200c", " ")
        is_unsettled = st_clean == "تسویه نشده"
        tot = self._pf_cart_grand_total()
        if st_clean == "تسویه شده":
            self.pr_pf_paid.set_value(tot)
        elif is_unsettled:
            self.pr_pf_paid.set_value(0)
            self._set_settlement_meta("pf", {})
        self._recalc_pf_live()

    def _recalc_pf_live(self):
        if not hasattr(self, "lbl_pf_summary"):
            return
        total_bill = self._pf_cart_grand_total()
        cur_st = self.cb_pf_status.currentText().strip().replace("\u200c", " ") if hasattr(self, "cb_pf_status") else "تسویه شده"
        if cur_st == "تسویه نشده":
            self.pr_pf_paid.blockSignals(True)
            self.pr_pf_paid.set_value(0)
            self.pr_pf_paid.blockSignals(False)
        paid_val = self.pr_pf_paid.get_value() if hasattr(self, "pr_pf_paid") else total_bill
        meta = getattr(self, "_settlement_dialog_meta", {}).get("pf", {})
        var_info = evaluate_amount_variance(
            paid_val,
            total_bill,
            meta.get("variance_choice", ""),
            is_purchase=False,
            is_dark=getattr(self, "is_dark_theme", False),
        )
        self.lbl_pf_summary.setStyleSheet(f"font-weight: bold; color: {var_info['color_hex']};")
        self.lbl_pf_summary.setText(
            f"جمع کل پیش‌فاکتور: {total_bill:,} تومان | {var_info['label_fa']}"
        )

    def _refresh_pf_cart_ui(self):
        if hasattr(self, "pr_pf_extra"):
            multi_pf = len(self._pf_cart_items) > 1
            self.pr_pf_extra.setEnabled(not multi_pf)
            if hasattr(self, "cb_pf_extra_mode"):
                self.cb_pf_extra_mode.setEnabled(not multi_pf)
            if multi_pf:
                self.pr_pf_extra.setToolTip("در فاکتور چندقلمی، هزینه جانبی کل فاکتور را از پنجره «اقلام فاکتور» تنظیم کنید.")
        hdr_extra = self.pr_pf_extra.get_value() if hasattr(self, "pr_pf_extra") else 0
        mode = self.cb_pf_extra_mode.currentData() if hasattr(self, "cb_pf_extra_mode") else "proportional"
        weights = [int(it["qty"]) * int(it["actual_unit_price"]) for it in self._pf_cart_items]
        shares = allocate_extra_cost(hdr_extra, weights, mode)
        rows = []
        items_tot = 0
        for idx, (it, share) in enumerate(zip(self._pf_cart_items, shares), 1):
            line_tot = int(it["qty"]) * int(it["actual_unit_price"])
            items_tot += line_tot
            it["extra_cost_share"] = share
            kind = str(it.get("item_kind") or "product")
            title_lbl = it.get("service_name") or it.get("product_label") or "-"
            ref_lbl = "خدمت فنی" if kind == "service" else (it.get("batch_code") or "-")
            rows.append([
                idx,
                title_lbl,
                ref_lbl,
                int(it["qty"]),
                f"{int(it['actual_unit_price']):,}",
                f"{share:,}",
                f"{line_tot + share:,}",
                it.get("notes") or "-",
            ])
        tot = items_tot + hdr_extra
        self._editing_pf_cart_idx = self._populate_table_preserving_cart_selection(
            self.tbl_pf_cart,
            rows,
            getattr(self, "_editing_pf_cart_idx", None),
            getattr(self, "btn_pf_cart_update", None),
            getattr(self, "btn_pf_cart_cancel", None),
            dirty=getattr(self, "_cart_dirty", {}).get("pf", False),
        )
        self.lbl_pf_cart_total.setText(
            f"تعداد اقلام: {len(rows)} | هزینه جانبی فاکتور: {hdr_extra:,} ت | جمع کل پیش‌فاکتور: {tot:,} تومان"
        )
        in_popup = isinstance(self.pf_cart_box.parentWidget(), QDialog)
        self.pf_cart_box.setVisible(bool(rows) and in_popup)
        if hasattr(self, "btn_pf_cart_popup"):
            self.btn_pf_cart_popup.setText(f"📋 اقلام فاکتور ({len(rows)} قلم — {tot:,} ت)")
            self.btn_pf_cart_popup.setVisible(bool(rows))
        self._recalc_pf_live()

    def _on_pf_cart_row_selected(self):
        if self._guard_cart_selection_switch("pf", self.tbl_pf_cart, getattr(self, "_editing_pf_cart_idx", None)):
            return
        rows = self._get_selected_row_indices(self.tbl_pf_cart)
        if not rows or not (0 <= rows[0] < len(self._pf_cart_items)):
            self._editing_pf_cart_idx = None
            self._set_cart_dirty_state("pf", False)
            return
        idx = rows[0]
        self._editing_pf_cart_idx = idx
        it = self._pf_cart_items[idx]
        if not hasattr(self, "_cart_loading"):
            self._cart_loading = {}
        self._cart_loading["pf"] = True
        try:
            if str(it.get("item_kind") or "product") == "product":
                p_idx = next(
                    (i for i in range(self.cb_pf_prod.count())
                     if isinstance(self.cb_pf_prod.itemData(i), dict)
                     and int(self.cb_pf_prod.itemData(i).get("id", -1)) == int(it.get("product_id") or -1)),
                    -1,
                )
                if p_idx >= 0:
                    self.cb_pf_prod.blockSignals(True)
                    self.cb_pf_prod.setCurrentIndex(p_idx)
                    self.cb_pf_prod.blockSignals(False)
                    self._on_pf_prod_changed(select_first=False)
                b_idx = next(
                    (i for i in range(self.cb_pf_batch.count())
                     if isinstance(self.cb_pf_batch.itemData(i), dict)
                     and int(self.cb_pf_batch.itemData(i).get("id", -1)) == int(it.get("batch_id") or -1)),
                    -1,
                )
                if b_idx >= 0:
                    self.cb_pf_batch.blockSignals(True)
                    self.cb_pf_batch.setCurrentIndex(b_idx)
                    self.cb_pf_batch.blockSignals(False)
                    self._on_pf_batch_changed()
                self.ed_pf_serial.setText(str(it.get("serial_number") or ""))
                self.ed_pf_specs.setText(str(it.get("specifications") or ""))
                avail_c = self._decode_colors((self.cb_pf_batch.currentData() or {}).get("colors_json"))
                sel_c = list(it.get("colors") or [])
                self._populate_color_checklist(self.btn_pf_colors, list(dict.fromkeys(avail_c + sel_c)), selected=sel_c)
                self.ed_pf_war_company.setText(str(it.get("warranty_company") or ""))
                self.dt_pf_war_start.set_date(str(it.get("warranty_start") or ""))
                w_days = int(it.get("warranty_days") or (int(it.get("warranty_months") or 0) * 30))
                w_idx = self.cb_pf_war_months.findData(w_days) if w_days else 0
                if w_idx >= 0:
                    self.cb_pf_war_months.setCurrentIndex(w_idx)
                self.dt_pf_war_end.set_date(str(it.get("warranty_end") or ""))
            self.cb_pf_qty.setCurrentText(str(int(it.get("qty") or 1)))
            self.pr_pf_suggest.set_value(int(it.get("suggested_unit_price") or 0))
            self.pr_pf_actual.set_value(int(it.get("actual_unit_price") or 0))
            self.ed_pf_notes.setText(str(it.get("notes") or ""))
            if hasattr(self, "cb_pf_status"):
                st_val = str(it.get("settlement_status") or "تسویه‌شده").strip()
                self.cb_pf_status.blockSignals(True)
                idx_st = self.cb_pf_status.findText(st_val)
                self.cb_pf_status.setCurrentIndex(idx_st if idx_st >= 0 else 0)
                self.cb_pf_status.blockSignals(False)
                self._set_settlement_meta("pf", it)
                self.pr_pf_paid.blockSignals(True)
                self.pr_pf_paid.set_value(int(it.get("paid_amount") if it.get("paid_amount") is not None else int(it.get("qty") or 1) * int(it.get("actual_unit_price") or 0)))
                self.pr_pf_paid.blockSignals(False)
        finally:
            self._cart_loading["pf"] = False
        self._set_cart_dirty_state("pf", False)

    def _current_pf_item_settlement_meta(self, line_tot: int) -> dict:
        if not hasattr(self, "cb_pf_status"):
            return {
                "settlement_status": "تسویه‌شده",
                "settlement_subtype": "تسویه نقدی",
                "paid_amount": line_tot,
                "payment_type": "cash",
                "check_due_date": "",
            }
        meta = self._get_settlement_meta("pf")
        st_val = str(meta.get("settlement_status") or self.cb_pf_status.currentText().strip() or "تسویه شده")
        is_unsettled = st_val.replace("\u200c", " ").strip() == "تسویه نشده"
        sub_val = str(meta.get("settlement_subtype") or "نقدی") if not is_unsettled else ""
        if (not is_unsettled) and "اقساط" in sub_val:
            pt = "installment"
            paid = min(line_tot, self.pr_pf_paid.get_value())
        elif (not is_unsettled) and "چک" in sub_val:
            pt = "check"
            paid = line_tot
        elif is_unsettled:
            pt = "partial"
            paid = 0
        elif st_val == "تسویه جزئی":
            pt = "partial"
            paid = min(line_tot, self.pr_pf_paid.get_value())
            sub_val = sub_val or "نقدی"
        else:
            pt = str(meta.get("payment_type") or "cash")
            paid = min(line_tot, self.pr_pf_paid.get_value() or line_tot)
            sub_val = sub_val or "نقدی"
        chk_due = str(meta.get("check_due_date") or "") if pt == "check" else ""
        return {
            "settlement_status": st_val,
            "settlement_subtype": sub_val,
            "paid_amount": paid,
            "payment_type": pt,
            "check_due_date": chk_due,
        }

    def _update_selected_pf_cart_item(self):
        if not self._require_license_feature("proforma_invoices"):
            return
        if not self._require_license_write_allowed():
            return
        idx = getattr(self, "_editing_pf_cart_idx", None)
        if idx is None or not (0 <= idx < len(self._pf_cart_items)):
            return
        cur = self._pf_cart_items[idx]
        if str(cur.get("item_kind") or "product") == "service":
            q_s = self.cb_pf_qty.get_qty()
            act_s = self.pr_pf_actual.get_value()
            self._pf_cart_items[idx] = {
                **cur,
                "qty": q_s,
                "actual_unit_price": act_s,
                "suggested_unit_price": self.pr_pf_suggest.get_value() or act_s,
                "notes": self.ed_pf_notes.text().strip(),
                **self._current_pf_item_settlement_meta(q_s * act_s),
            }
        else:
            b = self.cb_pf_batch.currentData()
            if not isinstance(b, dict):
                QMessageBox.warning(self, "انتخاب کالا", "لطفاً یک محموله موجود انتخاب کنید.")
                return
            qty = self.cb_pf_qty.get_qty()
            pf_colors = self._checked_colors(self.btn_pf_colors) if hasattr(self, "btn_pf_colors") else []
            if len(pf_colors) > qty:
                QMessageBox.warning(self, "تعداد رنگ‌ها", "تعداد رنگ‌های انتخاب‌شده نمی‌تواند از تعداد بیشتر باشد.")
                return
            war_days = self._get_pf_warranty_days()
            bm = " ".join(v for v in (str(b.get("brand") or "").strip(), str(b.get("model") or "").strip()) if v) or b.get("p_code")
            self._pf_cart_items[idx] = {
                **cur,
                "product_id": int(b["product_id"]),
                "batch_id": int(b["id"]),
                "product_label": bm,
                "batch_code": str(b.get("purchase_invoice_code") or b.get("batch_code") or ""),
                "qty": qty,
                "suggested_unit_price": self.pr_pf_suggest.get_value(),
                "actual_unit_price": self.pr_pf_actual.get_value(),
                "serial_number": self.ed_pf_serial.text().strip(),
                "specifications": self.ed_pf_specs.text().strip(),
                "colors": pf_colors,
                "warranty_company": self.ed_pf_war_company.text().strip(),
                "warranty_start": self.dt_pf_war_start.get_date(),
                "warranty_months": war_days // 30,
                "warranty_days": war_days,
                "warranty_end": self.dt_pf_war_end.get_date(),
                "notes": self.ed_pf_notes.text().strip(),
                **self._current_pf_item_settlement_meta(qty * self.pr_pf_actual.get_value()),
            }
        self._editing_pf_cart_idx = None
        self._set_cart_dirty_state("pf", False)
        self._refresh_pf_cart_ui()
        if getattr(self, "selected_proforma_id", None) and self._pf_cart_items:
            try:
                self._update_selected_proforma()
            except Exception:
                pass

    def _stage_proforma_item(self):
        if not self._require_license_feature("proforma_invoices"):
            return
        if not self._require_license_write_allowed():
            return
        if not self._require_license_feature("multi_item_invoices"):
            return
        b = self.cb_pf_batch.currentData()
        if not isinstance(b, dict):
            QMessageBox.warning(self, "انتخاب کالا", "لطفاً یک محموله موجود را برای پیش‌فاکتور انتخاب کنید.")
            return
        qty = self.cb_pf_qty.get_qty()
        act_u = self.pr_pf_actual.get_value()
        sug_u = self.pr_pf_suggest.get_value()
        if act_u != sug_u and not self._require_license_feature("price_edit"):
            return
        pf_colors = self._checked_colors(self.btn_pf_colors) if hasattr(self, "btn_pf_colors") else []
        if len(pf_colors) > qty:
            QMessageBox.warning(self, "تعداد رنگ‌ها", "تعداد رنگ‌های انتخاب‌شده نمی‌تواند از تعداد بیشتر باشد.")
            return
        war_days = self._get_pf_warranty_days()
        bm = " ".join(v for v in (str(b.get("brand") or "").strip(), str(b.get("model") or "").strip()) if v) or b.get("p_code")
        self._pf_cart_items.append({
            "item_kind": "product",
            "product_id": int(b["product_id"]),
            "batch_id": int(b["id"]),
            "product_label": bm,
            "batch_code": str(b.get("purchase_invoice_code") or b.get("batch_code") or ""),
            "qty": qty,
            "suggested_unit_price": sug_u,
            "actual_unit_price": act_u,
            "serial_number": self.ed_pf_serial.text().strip() if hasattr(self, "ed_pf_serial") else "",
            "specifications": self.ed_pf_specs.text().strip() if hasattr(self, "ed_pf_specs") else "",
            "colors": pf_colors,
            "warranty_company": self.ed_pf_war_company.text().strip() if hasattr(self, "ed_pf_war_company") else "",
            "warranty_start": self.dt_pf_war_start.get_date() if hasattr(self, "dt_pf_war_start") else "",
            "warranty_months": war_days // 30,
            "warranty_days": war_days,
            "warranty_end": self.dt_pf_war_end.get_date() if hasattr(self, "dt_pf_war_end") else "",
            "notes": self.ed_pf_notes.text().strip(),
            **self._current_pf_item_settlement_meta(qty * act_u),
        })
        self.cb_pf_qty.setCurrentText("1")
        if hasattr(self, "ed_pf_serial"):
            self.ed_pf_serial.clear()
        self._refresh_pf_cart_ui()

    def _remove_selected_pf_cart_item(self):
        rows = sorted(self._get_selected_row_indices(self.tbl_pf_cart), reverse=True)
        if not rows:
            return
        for r in rows:
            if 0 <= r < len(self._pf_cart_items):
                self._pf_cart_items.pop(r)
        self._refresh_pf_cart_ui()

    def _clear_proforma_form(self):
        self.selected_proforma_id = None
        self._selected_proforma_row_version = None
        self._selected_pf_customer_id = None
        self._set_generated_code_placeholder(self.ed_pf_num, "proforma_invoices", "proforma_number", "PI-")
        self.cb_pf_customer.blockSignals(True)
        self.cb_pf_customer.setCurrentIndex(-1)
        self.cb_pf_customer.clearEditText()
        self.cb_pf_customer.blockSignals(False)
        self.ed_pf_phone.clear()
        if hasattr(self, "ed_pf_serial"):
            self.ed_pf_serial.clear()
        if hasattr(self, "ed_pf_specs"):
            self.ed_pf_specs.clear()
        if hasattr(self, "ed_pf_war_company"):
            self.ed_pf_war_company.clear()
        if hasattr(self, "cb_pf_war_months"):
            self.cb_pf_war_months.setCurrentIndex(0)
        if hasattr(self, "dt_pf_war_start"):
            self.dt_pf_war_start.set_date("")
        if hasattr(self, "dt_pf_war_end"):
            self.dt_pf_war_end.set_date("")
        self.ed_pf_notes.clear()
        self.dt_pf_date.set_date(self.get_today_date_str())
        self.dt_pf_valid_until.set_date("")
        self.cb_pf_qty.setCurrentText("1")
        if hasattr(self, "cb_pf_prod"):
            self.cb_pf_prod.blockSignals(True)
            self.cb_pf_prod.setCurrentIndex(0 if self.cb_pf_prod.count() else -1)
            self.cb_pf_prod.blockSignals(False)
            self._on_pf_prod_changed(select_first=False)
        if hasattr(self, "cb_pf_seller"):
            self._select_default_operator(self.cb_pf_seller)
        if hasattr(self, "pr_pf_actual"):
            self.pr_pf_actual.set_value(0)
        if hasattr(self, "pr_pf_suggest"):
            self.pr_pf_suggest.set_value(0)
        if hasattr(self, "btn_pf_colors"):
            self._populate_color_checklist(self.btn_pf_colors, self.catalog_config.get("colors") or [], selected=[])
        if hasattr(self, "pr_pf_extra"):
            self.pr_pf_extra.set_value(0)
        if hasattr(self, "cb_pf_extra_mode"):
            self.cb_pf_extra_mode.setCurrentIndex(0)
            self.cb_pf_extra_mode.setVisible(False)
        if hasattr(self, "cb_pf_status"):
            self.cb_pf_status.setCurrentIndex(0)
        self._set_settlement_meta("pf", {})
        if hasattr(self, "pr_pf_paid"):
            self.pr_pf_paid.set_value(0)
        self._editing_pf_cart_idx = None
        if hasattr(self, "btn_pf_cart_update"):
            self.btn_pf_cart_update.setVisible(False)
        # REQ-01: Never wipe self._pf_cart_items on «پاک کردن فرم»
        self._refresh_pf_cart_ui()
        self._update_proforma_action_buttons(None)
        self.tbl_proformas.clearSelection()

    def _update_proforma_action_buttons(self, detail=None):
        """REQ-04: Hide proforma edit/convert/delete buttons when no usable proforma is selected."""
        has_sel = bool(getattr(self, "selected_proforma_id", None)) and isinstance(detail, dict)
        is_converted = bool(detail and str(detail.get("status") or "").strip().lower() == "converted")
        if hasattr(self, "btn_pf_edit"):
            self.btn_pf_edit.setVisible(has_sel and not is_converted)
        if hasattr(self, "btn_pf_convert"):
            self.btn_pf_convert.setVisible(has_sel and not is_converted)
        if hasattr(self, "btn_pf_del"):
            self.btn_pf_del.setVisible(has_sel)

    def _reset_proforma_after_submit(self):
        self._pf_cart_items = []
        self._clear_proforma_form()

    def _collect_proforma_cart(self) -> list:
        cart = list(self._pf_cart_items or [])
        if cart:
            return cart
        b = self.cb_pf_batch.currentData()
        if not isinstance(b, dict):
            return []
        war_days = self._get_pf_warranty_days()
        return [{
            "item_kind": "product",
            "product_id": int(b["product_id"]),
            "batch_id": int(b["id"]),
            "qty": self.cb_pf_qty.get_qty(),
            "suggested_unit_price": self.pr_pf_suggest.get_value(),
            "actual_unit_price": self.pr_pf_actual.get_value(),
            "serial_number": self.ed_pf_serial.text().strip() if hasattr(self, "ed_pf_serial") else "",
            "specifications": self.ed_pf_specs.text().strip() if hasattr(self, "ed_pf_specs") else "",
            "colors": self._checked_colors(self.btn_pf_colors) if hasattr(self, "btn_pf_colors") else [],
            "warranty_company": self.ed_pf_war_company.text().strip() if hasattr(self, "ed_pf_war_company") else "",
            "warranty_start": self.dt_pf_war_start.get_date() if hasattr(self, "dt_pf_war_start") else "",
            "warranty_months": war_days // 30,
            "warranty_days": war_days,
            "warranty_end": self.dt_pf_war_end.get_date() if hasattr(self, "dt_pf_war_end") else "",
            "notes": self.ed_pf_notes.text().strip(),
            **self._current_pf_item_settlement_meta(self.cb_pf_qty.get_qty() * self.pr_pf_actual.get_value()),
        }]

    def _collect_proforma_payment_kwargs(self, pf_d: str) -> dict:
        hdr_extra = self.pr_pf_extra.get_value() if hasattr(self, "pr_pf_extra") else 0
        extra_mode = self.cb_pf_extra_mode.currentData() if hasattr(self, "cb_pf_extra_mode") else "proportional"
        if not hasattr(self, "cb_pf_status"):
            return {
                "extra_cost_total": hdr_extra,
                "extra_cost_mode": extra_mode,
                "payment_type": "cash",
                "settlement_status": "تسویه‌شده",
                "settlement_subtype": "تسویه نقدی",
                "paid_amount": None,
                "check_due_date": "",
                "check_status": "",
                "installment_plan": None,
            }
        meta = self._get_settlement_meta("pf")
        st_val = str(meta.get("settlement_status") or self.cb_pf_status.currentText().strip() or "تسویه شده")
        is_unsettled = st_val.replace("\u200c", " ").strip() == "تسویه نشده"
        sub_val = str(meta.get("settlement_subtype") or "نقدی") if not is_unsettled else ""
        is_inst = (not is_unsettled) and ("اقساط" in sub_val)
        is_chk = (not is_unsettled) and ("چک" in sub_val)
        ptype = str(meta.get("payment_type") or ("installment" if is_inst else ("check" if is_chk else ("partial" if is_unsettled or st_val == "تسویه جزئی" else "cash"))))
        paid_val = 0 if is_unsettled else self.pr_pf_paid.get_value()
        inst_plan = meta.get("installment_plan") if is_inst else None
        if is_inst and not isinstance(inst_plan, dict):
            inst_plan = {
                "down_payment": paid_val,
                "count": 4,
                "interval_days": 30,
                "start_due_date": pf_d,
                "first_installment_paid": True,
            }
        return {
            "extra_cost_total": hdr_extra,
            "extra_cost_mode": extra_mode,
            "payment_type": ptype,
            "settlement_status": st_val,
            "settlement_subtype": sub_val,
            "paid_amount": paid_val if (is_inst or is_unsettled or st_val == "تسویه جزئی" or paid_val > 0) else None,
            "check_due_date": str(meta.get("check_due_date") or "") if ptype == "check" else "",
            "check_status": str(meta.get("check_status") or "pending") if ptype == "check" else "",
            "installment_plan": inst_plan,
        }

    def _save_new_proforma(self):
        if not self._require_license_feature("proforma_invoices"):
            return
        if not self._require_license_write_allowed():
            return
        items = self._collect_proforma_cart()
        if not items:
            QMessageBox.warning(self, "انتخاب کالا", "حداقل یک قلم کالا یا خدمت برای پیش‌فاکتور انتخاب کنید.")
            return
        if len(items) > 1 and not self._require_license_feature("multi_item_invoices"):
            return
        if any(
            int(it.get("actual_unit_price", 0)) != int(it.get("suggested_unit_price", 0))
            for it in items
            if str(it.get("item_kind") or "product") != "service"
        ) and not self._require_license_feature("price_edit"):
            return
        hdr_extra = self.pr_pf_extra.get_value() if hasattr(self, "pr_pf_extra") else 0
        if hdr_extra > 0 and not self._require_license_feature("incidental_costs"):
            return
        pkwargs = self._collect_proforma_payment_kwargs(self.dt_pf_date.get_date() or self.get_today_date_str())
        if (
            pkwargs.get("payment_type") == "check"
            or any(str(it.get("payment_type") or "") == "check" for it in items)
        ) and not self._require_license_feature("checks_manage"):
            return
        if (
            pkwargs.get("payment_type") == "installment"
            or any(str(it.get("payment_type") or "") == "installment" for it in items)
        ):
            has_srv = any(str(it.get("item_kind") or "product") == "service" for it in items)
            has_prod = any(str(it.get("item_kind") or "product") != "service" for it in items)
            if (has_prod or not has_srv) and not self._require_license_feature("installments"):
                return
            if has_srv and not self._require_license_feature("service_installments"):
                return
        try:
            pf_d = self.dt_pf_date.get_date() or self.get_today_date_str()
            pf_dt = f"{pf_d} {self.get_now_time_str()}".strip()
            op = str(self.active_employee.get("name") or "") if self.active_employee else "مدیر سیستم"
            pkwargs = self._collect_proforma_payment_kwargs(pf_d)
            pf_no = self.db.add_proforma_invoice(
                self.ed_pf_num.text().strip(),
                items,
                customer_id=getattr(self, "_selected_pf_customer_id", None),
                customer_name=self.ed_pf_customer.text().strip() or "مشتری حضوری",
                customer_phone=self.ed_pf_phone.text().strip(),
                seller_employee_id=self.cb_pf_seller.currentData(),
                proforma_datetime=pf_dt,
                valid_until=self.dt_pf_valid_until.get_date(),
                notes=self.ed_pf_notes.text().strip(),
                operator_name=op,
                **pkwargs,
            )
            self._reset_proforma_after_submit()
            self.refresh_all_data()
            QMessageBox.information(self, "ثبت پیش‌فاکتور", f"پیش‌فاکتور با شناسه «{pf_no}» ثبت شد.")
        except Exception as exc:
            QMessageBox.critical(self, "خطا در ثبت پیش‌فاکتور", str(exc))

    def _on_proforma_selected(self):
        if self._guard_unsaved_cart_report_pick(
            self.tbl_proformas, getattr(self, "_pf_cart_items", []), "selected_proforma_id"
        ):
            return
        items = self.tbl_proformas.selectedItems()
        if not items:
            self.selected_proforma_id = None
            self._selected_proforma_row_version = None
            self._pf_cart_items = []
            self._refresh_pf_cart_ui()
            self._update_proforma_action_buttons(None)
            return
        r = items[0].row()
        pf_id = int(self.tbl_proformas.item(r, 0).text())
        detail = self.db.get_proforma_detail(pf_id)
        if not detail:
            return
        self.selected_proforma_id = pf_id
        self._selected_proforma_row_version = int(detail.get("row_version") or 1)
        self._selected_pf_customer_id = detail.get("customer_id")
        self.ed_pf_num.setText(str(detail.get("proforma_number") or ""))
        self.cb_pf_customer.blockSignals(True)
        self.ed_pf_customer.setText(str(detail.get("customer_name") or ""))
        self.cb_pf_customer.blockSignals(False)
        self.ed_pf_phone.setText(str(detail.get("customer_phone") or ""))
        self.ed_pf_notes.setText(str(detail.get("notes") or ""))
        raw_dt = str(detail.get("proforma_datetime") or "").strip()
        self.dt_pf_date.set_date(raw_dt.split(" ", 1)[0] if raw_dt else "")
        self.dt_pf_valid_until.set_date(str(detail.get("valid_until") or ""))
        s_idx = self.cb_pf_seller.findData(detail.get("seller_employee_id"))
        if s_idx >= 0:
            self.cb_pf_seller.setCurrentIndex(s_idx)
        if hasattr(self, "pr_pf_extra"):
            self.pr_pf_extra.blockSignals(True)
            self.pr_pf_extra.set_value(int(detail.get("extra_cost_total") or 0))
            self.pr_pf_extra.blockSignals(False)
        if hasattr(self, "cb_pf_extra_mode"):
            idx_em = self.cb_pf_extra_mode.findData(detail.get("extra_cost_mode") or "proportional")
            self.cb_pf_extra_mode.blockSignals(True)
            self.cb_pf_extra_mode.setCurrentIndex(idx_em if idx_em >= 0 else 0)
            self.cb_pf_extra_mode.setVisible(int(detail.get("extra_cost_total") or 0) > 0)
            self.cb_pf_extra_mode.blockSignals(False)
        if hasattr(self, "cb_pf_status"):
            hdr_st = normalize_settlement_status_label(
                detail.get("settlement_status") or "تسویه‌شده",
                detail.get("payment_type") or "",
                detail.get("paid_amount") or 0,
                detail.get("total_amount") or 0,
            )
            self.cb_pf_status.blockSignals(True)
            idx_hst = self.cb_pf_status.findText(hdr_st)
            self.cb_pf_status.setCurrentIndex(idx_hst if idx_hst >= 0 else 0)
            self.cb_pf_status.blockSignals(False)
            self._set_settlement_meta("pf", detail)
            self.pr_pf_paid.blockSignals(True)
            self.pr_pf_paid.set_value(int(detail.get("paid_amount") or 0))
            self.pr_pf_paid.blockSignals(False)
        self._pf_cart_items = []
        for it in detail.get("items", []):
            kind = str(it.get("item_kind") or "product")
            it_st_meta = {
                "settlement_status": str(it.get("settlement_status") or detail.get("settlement_status") or "تسویه‌شده"),
                "settlement_subtype": str(it.get("settlement_subtype") or detail.get("settlement_subtype") or "تسویه نقدی"),
                "paid_amount": int(it.get("paid_amount") if it.get("paid_amount") is not None else it.get("line_total") or 0),
                "payment_type": str(it.get("payment_type") or detail.get("payment_type") or "cash"),
                "check_due_date": str(it.get("check_due_date") or detail.get("check_due_date") or ""),
            }
            if kind == "service":
                self._pf_cart_items.append({
                    "item_kind": "service",
                    "service_id": it.get("service_id"),
                    "service_type": str(it.get("resolved_service_type") or it.get("service_type") or ""),
                    "service_name": str(it.get("resolved_service_name") or it.get("service_name") or ""),
                    "side_cost": int(it.get("side_cost") or 0),
                    "qty": int(it["qty"]),
                    "suggested_unit_price": int(it["suggested_unit_price"]),
                    "actual_unit_price": int(it["actual_unit_price"]),
                    "notes": str(it.get("notes") or ""),
                    **it_st_meta,
                })
            else:
                bm = " ".join(v for v in (str(it.get("product_brand") or "").strip(), str(it.get("product_model") or "").strip()) if v) or str(it.get("product_name") or "")
                self._pf_cart_items.append({
                    "item_kind": "product",
                    "product_id": int(it["product_id"]),
                    "batch_id": int(it["batch_id"]),
                    "product_label": bm,
                    "batch_code": str(it.get("purchase_invoice_code") or it.get("batch_code") or ""),
                    "qty": int(it["qty"]),
                    "suggested_unit_price": int(it["suggested_unit_price"]),
                    "actual_unit_price": int(it["actual_unit_price"]),
                    "serial_number": str(it.get("serial_number") or ""),
                    "specifications": str(it.get("specifications") or ""),
                    "colors": self._decode_colors(it.get("colors_json")),
                    "warranty_company": str(it.get("warranty_company") or ""),
                    "warranty_start": str(it.get("warranty_start") or ""),
                    "warranty_months": int(it.get("warranty_months") or 0),
                    "warranty_days": int(it.get("warranty_days") or 0),
                    "warranty_end": str(it.get("warranty_end") or ""),
                    "notes": str(it.get("notes") or ""),
                    **it_st_meta,
                })
        self._refresh_pf_cart_ui()
        self._update_proforma_action_buttons(detail)

    def _update_selected_proforma(self):
        if not self._require_license_feature("proforma_invoices"):
            return
        if not self._require_license_write_allowed():
            return
        if not self.selected_proforma_id:
            QMessageBox.warning(self, "انتخاب پیش‌فاکتور", "ابتدا یک پیش‌فاکتور را از جدول انتخاب کنید.")
            return
        items = self._collect_proforma_cart()
        if not items:
            return
        if len(items) > 1 and not self._require_license_feature("multi_item_invoices"):
            return
        if any(
            int(it.get("actual_unit_price", 0)) != int(it.get("suggested_unit_price", 0))
            for it in items
            if str(it.get("item_kind") or "product") != "service"
        ) and not self._require_license_feature("price_edit"):
            return
        hdr_extra = self.pr_pf_extra.get_value() if hasattr(self, "pr_pf_extra") else 0
        if hdr_extra > 0 and not self._require_license_feature("incidental_costs"):
            return
        pkwargs = self._collect_proforma_payment_kwargs(self.dt_pf_date.get_date() or self.get_today_date_str())
        if (
            pkwargs.get("payment_type") == "check"
            or any(str(it.get("payment_type") or "") == "check" for it in items)
        ) and not self._require_license_feature("checks_manage"):
            return
        if (
            pkwargs.get("payment_type") == "installment"
            or any(str(it.get("payment_type") or "") == "installment" for it in items)
        ):
            has_srv = any(str(it.get("item_kind") or "product") == "service" for it in items)
            has_prod = any(str(it.get("item_kind") or "product") != "service" for it in items)
            if (has_prod or not has_srv) and not self._require_license_feature("installments"):
                return
            if has_srv and not self._require_license_feature("service_installments"):
                return
        try:
            pf_d = self.dt_pf_date.get_date() or self.get_today_date_str()
            pf_dt = f"{pf_d} {self.get_now_time_str()}".strip()
            op = str(self.active_employee.get("name") or "") if self.active_employee else "مدیر سیستم"
            pkwargs = self._collect_proforma_payment_kwargs(pf_d)
            self.db.update_proforma_invoice(
                self.selected_proforma_id,
                self.ed_pf_num.text().strip(),
                items,
                customer_id=getattr(self, "_selected_pf_customer_id", None),
                customer_name=self.ed_pf_customer.text().strip(),
                customer_phone=self.ed_pf_phone.text().strip(),
                seller_employee_id=self.cb_pf_seller.currentData(),
                proforma_datetime=pf_dt,
                valid_until=self.dt_pf_valid_until.get_date(),
                notes=self.ed_pf_notes.text().strip(),
                operator_name=op,
                expected_row_version=self._selected_proforma_row_version,
                **pkwargs,
            )
            self._reset_proforma_after_submit()
            self.refresh_all_data()
            QMessageBox.information(self, "ویرایش شد", "پیش‌فاکتور با موفقیت به‌روزرسانی شد.")
        except Exception as exc:
            QMessageBox.critical(self, "خطا در ویرایش پیش‌فاکتور", str(exc))

    def _convert_selected_proforma_to_sale(self):
        if not self._require_license_feature("proforma_invoices"):
            return
        if not self._require_license_write_allowed():
            return
        ids = self._selected_row_ids(self.tbl_proformas)
        pf_id = ids[0] if ids else self.selected_proforma_id
        if not pf_id:
            QMessageBox.warning(self, "انتخاب پیش‌فاکتور", "ابتدا یک پیش‌فاکتور باز را از جدول انتخاب کنید.")
            return
        detail = self.db.get_proforma_detail(pf_id)
        if not detail:
            return
        if detail.get("status") != "open":
            QMessageBox.warning(self, "امکان تبدیل وجود ندارد", "فقط پیش‌فاکتورهای «باز» قابل تبدیل هستند.")
            return
        tot_bill = int(detail.get("total_amount") or 0)
        if not _ask_yes_no(
            self,
            "تأیید تبدیل پیش‌فاکتور",
            (
                f"آیا پیش‌فاکتور «{detail.get('proforma_number')}» به مبلغ کل {tot_bill:,} تومان "
                f"به فاکتور نهایی تبدیل شود؟\n\n"
                "وضعیت تسویه و مبلغ دریافتی هر ردیف عیناً از روی پیش‌فاکتور منتقل می‌شود."
            ),
            confirm_text="تبدیل به فاکتور نهایی",
            cancel_text="انصراف",
        ):
            return
        try:
            op = str(self.active_employee.get("name") or "") if self.active_employee else "مدیر سیستم"
            items_list = detail.get("items", [])
            has_check = (
                detail.get("payment_type") == "check"
                or detail.get("settlement_subtype") == "تسویه چکی"
                or any(str(it.get("payment_type") or "") == "check" or str(it.get("settlement_subtype") or "") == "تسویه چکی" for it in items_list)
            )
            if has_check and not self._require_license_feature("checks_manage"):
                return
            is_inst = (
                detail.get("payment_type") == "installment"
                or detail.get("settlement_subtype") == "تسویه اقساطی"
                or detail.get("settlement_status") == "فروش اقساطی"
            )
            if is_inst:
                has_srv = any(str(it.get("item_kind") or "product") == "service" for it in items_list)
                has_prod = any(str(it.get("item_kind") or "product") != "service" for it in items_list)
                if (has_prod or not has_srv) and not self._require_license_feature("installments"):
                    return
                if has_srv and not self._require_license_feature("service_installments"):
                    return
            sale_inv = self.db.convert_proforma_to_sale(
                pf_id,
                sale_datetime=self.get_now_datetime_str(),
                operator_name=op,
                expected_row_version=int(detail.get("row_version") or 1),
            )
            self._reset_proforma_after_submit()
            self.refresh_all_data()
            QMessageBox.information(self, "تبدیل موفق", f"پیش‌فاکتور با موفقیت به فاکتور «{sale_inv}» تبدیل شد.")
        except Exception as exc:
            QMessageBox.critical(self, "خطا در تبدیل پیش‌فاکتور", str(exc))

    def _delete_selected_proforma(self):
        if not self._require_license_feature("proforma_invoices"):
            return
        if not self._require_license_write_allowed():
            return
        ids = self._selected_row_ids(self.tbl_proformas)
        if not ids and self.selected_proforma_id:
            ids = [int(self.selected_proforma_id)]
        if not ids:
            return
        prompt = (
            "آیا از حذف این پیش‌فاکتور اطمینان دارید؟"
            if len(ids) == 1
            else f"آیا از حذف {len(ids)} پیش‌فاکتور انتخاب‌شده اطمینان دارید؟"
        )
        if _ask_yes_no(self, "حذف پیش‌فاکتور", prompt) is True:
            self.db.delete_proformas_batch(ids)
            self._reset_proforma_after_submit()
            self.refresh_all_data()

    def _refresh_proformas_table(self):
        if not hasattr(self, "tbl_proformas"):
            return
        st_fa = {"open": "باز", "converted": "تبدیل‌شده", "cancelled": "لغو شده"}
        rows = self.db.list_proforma_invoices(visible_employee_ids=self._visible_employee_ids())
        data = []
        for r in rows:
            rel_inv = " / ".join(v for v in (r.get("converted_sale_invoice") or "", r.get("converted_service_invoice") or "") if v) or "-"
            data.append([
                int(r["id"]),
                r.get("proforma_number") or "-",
                r.get("proforma_datetime") or "-",
                r.get("valid_until") or "-",
                r.get("customer_name") or "مشتری حضوری",
                r.get("customer_phone") or "-",
                r.get("seller_name") or "-",
                int(r.get("item_count") or 0),
                f"{int(r.get('total_amount') or 0):,}",
                st_fa.get(str(r.get("status") or "open"), r.get("status") or "-"),
                rel_inv,
                r.get("notes") or "-",
            ])
        self._populate_table_safely(self.tbl_proformas, data)

    # =========================================================================
    # ۵. تب مدیریت خدمات (بند ۴ و ۱۲)
    # =========================================================================
    def _init_tab_services(self):
        tab = QWidget()
        layout = QVBoxLayout(tab)
        layout.setContentsMargins(12, 10, 12, 10)
        layout.setSpacing(8)
        self.selected_srv_cat_id = None
        self.selected_srv_rec_id = None

        self.services_subtabs = QTabWidget()

        # زیرتب ۱: ثبت فاکتور خدمات برای مشتری (REQ-03)
        sub_rec = QWidget()
        v_rec_page = QVBoxLayout(sub_rec)
        v_rec_page.setContentsMargins(8, 8, 8, 8)
        v_rec_page.setSpacing(8)

        gb_rec = QGroupBox("ثبت فاکتور خدمات برای مشتری")
        grid_rec = QGridLayout(gb_rec)
        grid_rec.setContentsMargins(12, 16, 12, 10)
        grid_rec.setHorizontalSpacing(10)
        grid_rec.setVerticalSpacing(7)
        for col in (1, 3, 5):
            grid_rec.setColumnStretch(col, 1)

        self.ed_srv_inv = SmartLineEdit("")
        self.ed_srv_inv.setPlaceholderText("شناسه فاکتور خدمت (SINV-1001)...")
        self.ed_srv_inv.setToolTip("در صورت خالی بودن، شناسه فاکتور خدمت بعدی خودکار تخصیص می‌یابد.")
        self.cb_srv_select = SearchableComboBox()
        self.cb_srv_select.set_exact_enter_selection(True)
        self.cb_srv_select.currentIndexChanged.connect(self._on_srv_catalog_picked)
        self.cb_srv_seller = SearchableComboBox()
        self.cb_srv_seller.setEditable(False)
        self._selected_srv_customer_id = None
        self.cb_srv_customer = SearchableComboBox()
        self.cb_srv_customer.setLayoutDirection(Qt.RightToLeft)
        self.cb_srv_customer.view().setLayoutDirection(Qt.RightToLeft)
        self.cb_srv_customer.lineEdit().setPlaceholderText("نام مشتری را تایپ یا انتخاب کنید...")
        self.cb_srv_customer.activated.connect(self._on_srv_customer_activated)
        self.cb_srv_customer.lineEdit().textEdited.connect(lambda _t="": setattr(self, "_selected_srv_customer_id", None))
        self.ed_srv_cust = self.cb_srv_customer.lineEdit()
        self.ed_srv_phone = SmartLineEdit("")
        self.ed_srv_phone.setPlaceholderText("شماره تماس مشتری (اختیاری)...")
        self.pr_srv_fee = PriceInput(self.db)
        self.pr_srv_fee.setReadOnly(True)
        self.pr_srv_fee.setToolTip("این مبلغ از فهرست خدمات خوانده می‌شود. برای اعمال تخفیف یا تشدید، «مبلغ دریافتی» را تغییر دهید.")
        self.pr_srv_side = PriceInput(self.db)
        self.pr_srv_extra = PriceInput(self.db)
        self.pr_srv_extra.setToolTip("هزینه جانبی در سطح کل فاکتور خدمات (روی خدمات تکرار نمی‌شود).")
        self.srv_extra_wrap, self.cb_srv_extra_mode = self._build_extra_cost_control(
            self.pr_srv_extra, self._refresh_srv_cart_ui
        )
        self.pr_srv_extra.valueChanged.connect(self._recalc_srv_live_summary)
        self.cb_srv_status = QComboBox()
        self.cb_srv_status.addItems(["تسویه شده", "تسویه نشده"])
        self.cb_srv_status.currentTextChanged.connect(self._on_srv_status_changed)

        self.pr_srv_paid = PriceInput(self.db)
        self.ed_srv_desc = SmartLineEdit("توضیحات خدمات انجام شده...")

        self._srv_cart_items = []
        self._editing_srv_cart_idx = None
        self.srv_cart_box = QGroupBox("خدمات افزوده‌شده به فاکتور فعلی")
        sv_c_l = QVBoxLayout(self.srv_cart_box)
        sv_c_l.setContentsMargins(8, 12, 8, 6)
        sv_c_l.setSpacing(4)
        self.tbl_srv_cart = self._create_table(["ردیف", "خدمت", "هزینه خدمت", "هزینه مصرفی", "هزینه جانبی", "جمع کل (تومان)", "شرح"])
        self.tbl_srv_cart.setMinimumHeight(210)
        self.tbl_srv_cart.setMaximumHeight(285)
        self.tbl_srv_cart.itemSelectionChanged.connect(self._on_srv_cart_row_selected)
        sv_c_l.addWidget(self.tbl_srv_cart)
        sv_c_foot = QHBoxLayout()
        self.lbl_srv_cart_total = QLabel("جمع کل خدمات: 0 تومان")
        self.btn_sv_cart_update = QPushButton("✏️ اعمال تغییرات")
        self.btn_sv_cart_update.setObjectName("btnSuccess")
        self.btn_sv_cart_update.setVisible(False)
        self.btn_sv_cart_update.clicked.connect(self._update_selected_srv_cart_item)
        self.btn_sv_cart_cancel = QPushButton("↩️ لغو تغییرات")
        self.btn_sv_cart_cancel.setObjectName("btnSecondary")
        self.btn_sv_cart_cancel.setVisible(False)
        self.btn_sv_cart_cancel.clicked.connect(lambda: self._cancel_cart_item_edit("srv"))
        btn_sv_cart_del = QPushButton("🗑️ حذف ردیف")
        btn_sv_cart_del.setObjectName("btnSecondary")
        btn_sv_cart_del.clicked.connect(self._remove_selected_srv_cart_item)
        sv_c_foot.addWidget(self.lbl_srv_cart_total, 1)
        sv_c_foot.addWidget(self.btn_sv_cart_update)
        sv_c_foot.addWidget(self.btn_sv_cart_cancel)
        sv_c_foot.addWidget(btn_sv_cart_del)
        sv_c_l.addLayout(sv_c_foot)
        self.srv_cart_box.setVisible(False)

        self.lbl_srv_diff_summary = QLabel("تخفیف / تشدید: 0 تومان | سود خالص: 0 تومان")
        self.lbl_srv_diff_summary.setObjectName("saleSummary")

        self.pr_srv_paid.valueChanged.connect(self._recalc_srv_live_summary)
        self.pr_srv_side.valueChanged.connect(self._recalc_srv_live_summary)
        for _sig in (
            self.pr_srv_fee.valueChanged,
            self.pr_srv_side.valueChanged,
            self.pr_srv_paid.valueChanged,
            self.cb_srv_select.currentIndexChanged,
            self.ed_srv_desc.textChanged,
        ):
            _sig.connect(lambda *_: self._mark_cart_dirty("srv"))

        srv_st_wrap = QWidget()
        srv_st_h = QHBoxLayout(srv_st_wrap)
        srv_st_h.setContentsMargins(0, 0, 0, 0)
        srv_st_h.setSpacing(6)
        srv_st_h.addWidget(self.cb_srv_status, 1)
        self.btn_srv_settlement_dlg = QPushButton("جزئیات")
        self.btn_srv_settlement_dlg.setObjectName("btnSecondary")
        self.btn_srv_settlement_dlg.setToolTip("باز کردن پنجره جزئیات تسویه، روش پرداخت، چک، اقساط و ترکیبی")
        self.btn_srv_settlement_dlg.clicked.connect(lambda: self._open_settlement_dialog("srv"))
        srv_st_h.addWidget(self.btn_srv_settlement_dlg)

        self.sp_srv_qty = QSpinBox()
        self.sp_srv_qty.setRange(1, 999)
        self.sp_srv_qty.setValue(1)
        self.sp_srv_qty.valueChanged.connect(self._recalc_srv_live_summary)
        self.pr_srv_side.setVisible(False)

        grid_rec.addWidget(QLabel("شناسه فاکتور خدمت:"), 0, 0)
        grid_rec.addWidget(self.ed_srv_inv, 0, 1)
        grid_rec.addWidget(QLabel("انتخاب خدمت:"), 0, 2)
        grid_rec.addWidget(self.cb_srv_select, 0, 3)
        grid_rec.addWidget(QLabel("مسئول خدمت:"), 0, 4)
        grid_rec.addWidget(self.cb_srv_seller, 0, 5)

        grid_rec.addWidget(QLabel("تعداد:"), 1, 0)
        grid_rec.addWidget(self.sp_srv_qty, 1, 1)
        grid_rec.addWidget(QLabel("نام مشتری:"), 1, 2)
        grid_rec.addWidget(self.cb_srv_customer, 1, 3)
        grid_rec.addWidget(QLabel("شماره تماس مشتری:"), 1, 4)
        grid_rec.addWidget(self.ed_srv_phone, 1, 5)

        grid_rec.addWidget(QLabel("هزینه خدمت (تومان):"), 2, 0)
        grid_rec.addWidget(self.pr_srv_fee, 2, 1)
        grid_rec.addWidget(QLabel("هزینه جانبی فاکتور (تومان):"), 2, 2)
        grid_rec.addWidget(self.srv_extra_wrap, 2, 3)
        grid_rec.addWidget(QLabel("وضعیت تسویه:"), 2, 4)
        grid_rec.addWidget(srv_st_wrap, 2, 5)

        grid_rec.addWidget(QLabel("مبلغ دریافتی / پیش‌پرداخت:"), 3, 0)
        grid_rec.addWidget(self.pr_srv_paid, 3, 1)
        grid_rec.addWidget(QLabel("شرح خدمات:"), 3, 2)
        grid_rec.addWidget(self.ed_srv_desc, 3, 3, 1, 3)
        grid_rec.addWidget(self.lbl_srv_diff_summary, 4, 0, 1, 6)
        v_rec_page.addWidget(gb_rec)

        btn_rec_row = QHBoxLayout()
        btn_clr_srv = QPushButton("پاک کردن فرم")
        btn_clr_srv.setObjectName("btnSecondary")
        btn_clr_srv.clicked.connect(self._clear_service_rec_form)
        btn_stage_srv = QPushButton("➕ افزودن به فاکتور فعلی")
        btn_stage_srv.setObjectName("btnSecondary")
        btn_stage_srv.clicked.connect(self._stage_srv_item)
        self.btn_srv_cart_popup = QPushButton("📋 اقلام فاکتور (0)")
        self.btn_srv_cart_popup.setObjectName("btnSecondary")
        self.btn_srv_cart_popup.setVisible(False)
        self.btn_srv_cart_popup.clicked.connect(
            lambda: self._open_multi_item_cart_popup(
                "خدمات افزوده‌شده به فاکتور فعلی",
                self.srv_cart_box,
                self._refresh_srv_cart_ui,
            )
        )
        btn_add_srv_to_pf = QPushButton("➕ افزودن به پیش فاکتور")
        btn_add_srv_to_pf.setObjectName("btnSecondary")
        btn_add_srv_to_pf.setToolTip("افزودن خدمت یا اقلام خدمات فعلی به پیش‌فاکتور جدید (PI-) یا پیش‌فاکتور باز موجود")
        btn_add_srv_to_pf.clicked.connect(self._add_services_to_proforma)
        btn_add_srv = QPushButton("✅ ثبت فاکتور خدمات")
        btn_add_srv.clicked.connect(self._save_new_service_record)
        btn_edit_srv = QPushButton("✏️ ویرایش فاکتور خدمت")
        self.btn_srv_edit = btn_edit_srv
        btn_edit_srv.setObjectName("btnSuccess")
        btn_edit_srv.setVisible(False)
        btn_edit_srv.clicked.connect(self._update_selected_service_record)
        btn_del_srv = QPushButton("🗑️ حذف فاکتور خدمت")
        self.btn_srv_del = btn_del_srv
        btn_del_srv.setObjectName("btnDanger")
        btn_del_srv.setVisible(False)
        btn_del_srv.setToolTip("حذف فاکتور یا ردیف‌های خدمت")
        btn_del_srv.clicked.connect(self._delete_selected_service_record)
        btn_rec_row.addWidget(btn_clr_srv)
        btn_rec_row.addWidget(btn_stage_srv)
        btn_rec_row.addWidget(self.btn_srv_cart_popup)
        btn_rec_row.addWidget(btn_add_srv_to_pf)
        btn_rec_row.addWidget(btn_add_srv)
        btn_rec_row.addWidget(btn_edit_srv)
        btn_rec_row.addWidget(btn_del_srv)
        btn_rec_row.addStretch()
        v_rec_page.addLayout(btn_rec_row)

        self.tbl_services = self._create_table(
            [
                "شناسه",
                "شناسه فاکتور خدمت",
                "تاریخ و ساعت",
                "نوع خدمت",
                "نام خدمت",
                "مسئول خدمت",
                "مشتری",
                "هزینه خدمت (تومان)",
                "تخفیف / تشدید",
                "هزینه‌های جانبی (تومان)",
                "سود خالص خدمت (تومان)",
                "مبلغ دریافتی",
                "وضعیت تسویه",
                "شرح خدمات",
            ]
        )
        self.tbl_services.setMinimumHeight(290)
        self.tbl_services.itemSelectionChanged.connect(
            lambda: (
                self.btn_srv_edit.setVisible(bool(self.tbl_services.selectedItems())),
                self.btn_srv_del.setVisible(bool(self.tbl_services.selectedItems())),
            )
        )
        self.tbl_services.itemSelectionChanged.connect(self._on_srv_rec_selected)
        self._add_table_search(btn_rec_row, self.tbl_services, "service_records", "🔍 جست‌وجو در فاکتورهای خدمات...")
        v_rec_page.addWidget(self.tbl_services, 1)

        # زیرتب ۲: تعریف و مدیریت فهرست خدمات (REQ-03)
        sub_cat = QWidget()
        v_cat_page = QVBoxLayout(sub_cat)
        v_cat_page.setContentsMargins(8, 8, 8, 8)
        v_cat_page.setSpacing(8)

        gb_cat = QGroupBox("تعریف و مدیریت فهرست خدمات")
        grid_cat = QGridLayout(gb_cat)
        grid_cat.setContentsMargins(12, 16, 12, 10)
        grid_cat.setHorizontalSpacing(10)
        grid_cat.setVerticalSpacing(7)
        for col in (1, 3, 5):
            grid_cat.setColumnStretch(col, 1)

        self.cb_srv_type = QComboBox()
        self.cb_srv_type.addItems(self.catalog_config.get("service_types") or [])
        self.ed_srv_code = SmartLineEdit("")
        self.ed_srv_code.setPlaceholderText("کد خدمت (SVC-1001)...")
        self.ed_srv_code.setToolTip("در صورت خالی بودن، کد خدمت بعدی (SVC-...) خودکار تخصیص می‌یابد.")
        self.ed_srv_name = SmartLineEdit("")
        self.ed_srv_name.setPlaceholderText("عنوان خدمت (مثلاً نصب ویندوز، نصب آنتی‌ویروس...)")
        self.pr_srv_def_fee = PriceInput(self.db)
        self.pr_srv_def_side = PriceInput(self.db)

        grid_cat.addWidget(QLabel("نوع خدمت:"), 0, 0)
        grid_cat.addWidget(self.cb_srv_type, 0, 1)
        grid_cat.addWidget(QLabel("کد خدمت:"), 0, 2)
        grid_cat.addWidget(self.ed_srv_code, 0, 3)
        grid_cat.addWidget(QLabel("عنوان خدمت:"), 0, 4)
        grid_cat.addWidget(self.ed_srv_name, 0, 5)
        grid_cat.addWidget(QLabel("هزینه خدمت (تومان):"), 1, 0)
        grid_cat.addWidget(self.pr_srv_def_fee, 1, 1)
        grid_cat.addWidget(QLabel("هزینه جانبی پیش‌فرض:"), 1, 2)
        grid_cat.addWidget(self.pr_srv_def_side, 1, 3)
        v_cat_page.addWidget(gb_cat)

        cat_btns = QHBoxLayout()
        btn_clr_cat = QPushButton("پاک کردن فرم")
        btn_clr_cat.setObjectName("btnSecondary")
        btn_clr_cat.clicked.connect(self._clear_service_cat_form)
        btn_add_cat = QPushButton("➕ افزودن خدمت جدید")
        btn_add_cat.clicked.connect(self._add_new_service_tariff)
        btn_edit_cat = QPushButton("✏️ ویرایش خدمت")
        btn_edit_cat.setObjectName("btnSuccess")
        btn_edit_cat.clicked.connect(self._edit_selected_service_tariff)
        btn_del_cat = QPushButton("🗑️ حذف خدمت")
        btn_del_cat.setObjectName("btnDanger")
        btn_del_cat.setToolTip("حذف خدمت از فهرست خدمات")
        btn_del_cat.clicked.connect(self._delete_selected_service_tariff)
        cat_btns.addWidget(btn_clr_cat)
        cat_btns.addWidget(btn_add_cat)
        cat_btns.addWidget(btn_edit_cat)
        cat_btns.addWidget(btn_del_cat)
        cat_btns.addStretch()
        v_cat_page.addLayout(cat_btns)

        self.tbl_srv_catalog = self._create_table(
            ["شناسه", "کد خدمت", "نوع خدمت", "عنوان خدمت", "هزینه خدمت (تومان)", "هزینه جانبی پیش‌فرض"]
        )
        self.tbl_srv_catalog.setMinimumHeight(290)
        self.tbl_srv_catalog.itemSelectionChanged.connect(self._on_srv_catalog_table_selected)
        self._add_table_search(cat_btns, self.tbl_srv_catalog, "service_catalog", "🔍 جست‌وجو در فهرست تعرفه‌های خدمات...")
        v_cat_page.addWidget(self.tbl_srv_catalog, 1)

        self.services_subtabs.addTab(sub_rec, "🧾 ثبت فاکتور خدمات برای مشتری")
        self.services_subtabs.addTab(sub_cat, "🛠️ تعریف و مدیریت فهرست خدمات")
        layout.addWidget(self.services_subtabs, 1)

        self._add_scrollable_tab(tab, "🛠️ میز خدمت")

    def _clear_service_cat_form(self):
        self.selected_srv_cat_id = None
        self._set_generated_code_placeholder(self.ed_srv_code, "service_catalog", "code", "SVC-")
        self.cb_srv_type.setCurrentIndex(0)
        self.ed_srv_name.clear()
        self.pr_srv_def_fee.set_value(0)
        self.pr_srv_def_side.set_value(0)
        self.tbl_srv_catalog.clearSelection()

    def _on_srv_customer_activated(self, index: int):
        if not hasattr(self, "cb_srv_customer"):
            return
        data = self.cb_srv_customer.itemData(index)
        if isinstance(data, dict) and data.get("id"):
            self._selected_srv_customer_id = int(data["id"])
            self.cb_srv_customer.blockSignals(True)
            self.ed_srv_cust.setText(str(data.get("name") or ""))
            self.cb_srv_customer.blockSignals(False)
            if hasattr(self, "ed_srv_phone"):
                self.ed_srv_phone.setText(str(data.get("phone") or ""))

    def _clear_service_rec_form(self):
        self.selected_srv_rec_id = None
        self._selected_srv_rec_row_version = None
        self._editing_service_invoice_number = None
        self._selected_srv_invoice_version = None
        self._selected_srv_customer_id = None
        if hasattr(self, "ed_srv_inv"):
            self._set_generated_code_placeholder(self.ed_srv_inv, "service_records", "invoice_number", "SINV-")
        self.cb_srv_select.setCurrentIndex(-1)
        self.cb_srv_select.clearEditText()
        self.cb_srv_seller.setCurrentIndex(-1)
        self.cb_srv_seller.clearEditText()
        self._select_default_operator(self.cb_srv_seller)
        if hasattr(self, "cb_srv_customer"):
            self.cb_srv_customer.blockSignals(True)
            self.cb_srv_customer.setCurrentIndex(-1)
            self.cb_srv_customer.clearEditText()
            self.cb_srv_customer.blockSignals(False)
        else:
            self.ed_srv_cust.clear()
        if hasattr(self, "ed_srv_phone"):
            self.ed_srv_phone.clear()
        self.ed_srv_desc.clear()
        self.cb_srv_status.setCurrentIndex(0)
        self._set_settlement_meta("srv", {})
        if hasattr(self, "pr_srv_extra"):
            self.pr_srv_extra.set_value(0)
        if hasattr(self, "cb_srv_extra_mode"):
            self.cb_srv_extra_mode.setCurrentIndex(0)
            self.cb_srv_extra_mode.setVisible(False)
        self._editing_srv_cart_idx = None
        if hasattr(self, "btn_sv_cart_update"):
            self.btn_sv_cart_update.setVisible(False)
        # REQ-01: Never wipe self._srv_cart_items inside «پاک کردن فرم»
        self._refresh_srv_cart_ui()
        self.pr_srv_fee.set_value(0)
        self.pr_srv_side.set_value(0)
        self.pr_srv_paid.set_value(0)
        if hasattr(self, "sp_srv_qty"):
            self.sp_srv_qty.setValue(1)
        self.tbl_services.clearSelection()
        self._recalc_srv_live_summary()

    def _reset_service_after_submit(self):
        self._srv_cart_items = []
        self._clear_service_rec_form()

    def _srv_cart_fee_total(self) -> int:
        hdr_extra = self.pr_srv_extra.get_value() if hasattr(self, "pr_srv_extra") else 0
        if getattr(self, "_srv_cart_items", None):
            return sum(int(item["service_fee"]) for item in self._srv_cart_items) + hdr_extra
        qty = int(self.sp_srv_qty.value()) if hasattr(self, "sp_srv_qty") else 1
        return (self.pr_srv_fee.get_value() * max(1, qty)) + hdr_extra

    def _srv_cart_side_total(self) -> int:
        if getattr(self, "_srv_cart_items", None):
            return sum(int(item["side_cost"]) for item in self._srv_cart_items)
        return self.pr_srv_side.get_value()

    def _refresh_srv_cart_ui(self):
        if hasattr(self, "pr_srv_extra"):
            multi_sv = len(self._srv_cart_items) > 1
            self.pr_srv_extra.setEnabled(not multi_sv)
            if hasattr(self, "cb_srv_extra_mode"):
                self.cb_srv_extra_mode.setEnabled(not multi_sv)
            if multi_sv:
                self.pr_srv_extra.setToolTip("در فاکتور چندقلمی، هزینه جانبی کل فاکتور را از پنجره «اقلام فاکتور» تنظیم کنید.")
        if not hasattr(self, "tbl_srv_cart"):
            return
        hdr_extra = self.pr_srv_extra.get_value() if hasattr(self, "pr_srv_extra") else 0
        mode = self.cb_srv_extra_mode.currentData() if hasattr(self, "cb_srv_extra_mode") else "proportional"
        shares = allocate_extra_cost(hdr_extra, [int(it["service_fee"]) for it in self._srv_cart_items], mode)
        rows = []
        tot_fee = 0
        for idx, (item, share) in enumerate(zip(self._srv_cart_items, shares), 1):
            fee_v = int(item["service_fee"])
            tot_fee += fee_v
            item["extra_cost_share"] = share
            rows.append([
                idx,
                item.get("service_name") or "-",
                f"{fee_v:,}",
                f"{int(item['side_cost']):,}",
                f"{share:,}",
                f"{fee_v + share:,}",
                item.get("description") or "-",
            ])
        grand_tot = tot_fee + hdr_extra
        self._editing_srv_cart_idx = self._populate_table_preserving_cart_selection(
            self.tbl_srv_cart,
            rows,
            getattr(self, "_editing_srv_cart_idx", None),
            getattr(self, "btn_sv_cart_update", None),
            getattr(self, "btn_sv_cart_cancel", None),
            dirty=getattr(self, "_cart_dirty", {}).get("srv", False),
        )
        self.lbl_srv_cart_total.setText(
            f"تعداد خدمات: {len(rows)} | هزینه جانبی فاکتور: {hdr_extra:,} ت | جمع کل فاکتور: {grand_tot:,} تومان"
        )
        in_popup = isinstance(self.srv_cart_box.parentWidget(), QDialog)
        self.srv_cart_box.setVisible(bool(rows) and in_popup)
        if hasattr(self, "btn_srv_cart_popup"):
            self.btn_srv_cart_popup.setText(f"📋 اقلام فاکتور ({len(rows)} قلم — {grand_tot:,} ت)")
            self.btn_srv_cart_popup.setVisible(bool(rows))
        self._on_srv_status_changed(self.cb_srv_status.currentText())

    def _on_srv_cart_row_selected(self):
        if self._guard_cart_selection_switch("srv", self.tbl_srv_cart, getattr(self, "_editing_srv_cart_idx", None)):
            return
        rows = self._get_selected_row_indices(self.tbl_srv_cart)
        if not rows or not (0 <= rows[0] < len(self._srv_cart_items)):
            self._editing_srv_cart_idx = None
            self._set_cart_dirty_state("srv", False)
            return
        idx = rows[0]
        self._editing_srv_cart_idx = idx
        it = self._srv_cart_items[idx]
        if not hasattr(self, "_cart_loading"):
            self._cart_loading = {}
        self._cart_loading["srv"] = True
        try:
            s_name = str(it.get("service_name") or "")
            s_idx = -1
            if it.get("service_id") is not None:
                for i in range(self.cb_srv_select.count()):
                    cd = self.cb_srv_select.itemData(i)
                    if isinstance(cd, dict) and int(cd.get("id", -1)) == int(it["service_id"]):
                        s_idx = i
                        break
            if s_idx < 0 and s_name:
                s_idx = self.cb_srv_select.findText(s_name)
            if s_idx >= 0:
                self.cb_srv_select.blockSignals(True)
                self.cb_srv_select.setCurrentIndex(s_idx)
                self.cb_srv_select.blockSignals(False)
            qty_it = max(1, int(it.get("qty") or 1))
            if hasattr(self, "sp_srv_qty"):
                self.sp_srv_qty.setValue(qty_it)
            self.pr_srv_fee.set_value(int(it.get("service_fee") or 0) // qty_it if qty_it > 1 else int(it.get("service_fee") or 0))
            self.pr_srv_side.set_value(int(it.get("side_cost") or 0))
            self.ed_srv_desc.setText(str(it.get("description") or ""))
        finally:
            self._cart_loading["srv"] = False
        self._set_cart_dirty_state("srv", False)

    def _update_selected_srv_cart_item(self):
        idx = getattr(self, "_editing_srv_cart_idx", None)
        if idx is None or not (0 <= idx < len(self._srv_cart_items)):
            return
        d = self.cb_srv_select.currentData()
        cur = self._srv_cart_items[idx]
        qty = max(1, int(self.sp_srv_qty.value()) if hasattr(self, "sp_srv_qty") else 1)
        self._srv_cart_items[idx] = {
            **cur,
            "service_id": int(d["id"]) if isinstance(d, dict) and d.get("id") else cur.get("service_id"),
            "service_type": str(d.get("service_type") or "") if isinstance(d, dict) else str(cur.get("service_type") or "خدمات عمومی"),
            "service_name": str(d.get("name") or "") if isinstance(d, dict) else (self.cb_srv_select.currentText().strip() or cur.get("service_name") or "خدمت"),
            "qty": qty,
            "service_fee": self.pr_srv_fee.get_value() * qty,
            "side_cost": self.pr_srv_side.get_value(),
            "description": self.ed_srv_desc.text().strip(),
        }
        self._editing_srv_cart_idx = None
        self._set_cart_dirty_state("srv", False)
        self._refresh_srv_cart_ui()
        inv_no = getattr(self, "_editing_service_invoice_number", None)
        if inv_no and self._srv_cart_items:
            try:
                self._update_selected_service_record()
            except Exception:
                pass

    def _stage_srv_item(self):
        if not self._require_license_feature("multi_item_invoices"):
            return
        d = self.cb_srv_select.currentData()
        if not d:
            QMessageBox.warning(self, "خطا", "ابتدا یک خدمت از لیست انتخاب کنید.")
            return
        qty = max(1, int(self.sp_srv_qty.value()) if hasattr(self, "sp_srv_qty") else 1)
        self._srv_cart_items.append({
            "service_id": int(d["id"]),
            "service_type": str(d.get("service_type") or ""),
            "service_name": str(d.get("name") or ""),
            "qty": qty,
            "service_fee": self.pr_srv_fee.get_value() * qty,
            "side_cost": self.pr_srv_side.get_value(),
            "description": self.ed_srv_desc.text().strip(),
        })
        self.cb_srv_select.setCurrentIndex(-1)
        self.cb_srv_select.clearEditText()
        if hasattr(self, "sp_srv_qty"):
            self.sp_srv_qty.setValue(1)
        self.pr_srv_fee.set_value(0)
        self.pr_srv_side.set_value(0)
        self.ed_srv_desc.clear()
        self._refresh_srv_cart_ui()

    def _remove_selected_srv_cart_item(self):
        if not hasattr(self, "tbl_srv_cart"):
            return
        rows = sorted(self._get_selected_row_indices(self.tbl_srv_cart), reverse=True)
        if not rows:
            return
        for r in rows:
            if 0 <= r < len(self._srv_cart_items):
                self._srv_cart_items.pop(r)
        self._refresh_srv_cart_ui()

    def _recalc_srv_live_summary(self):
        if getattr(self, "_in_srv_recalc", False):
            return
        self._in_srv_recalc = True
        try:
            base_fee = self._srv_cart_fee_total()
            if hasattr(self, "cb_srv_status"):
                st_cur = self.cb_srv_status.currentText().strip().replace("\u200c", " ")
                if st_cur == "تسویه نشده":
                    self.pr_srv_paid.blockSignals(True)
                    self.pr_srv_paid.set_value(0)
                    self.pr_srv_paid.blockSignals(False)
            paid_val = self.pr_srv_paid.get_value()
            side = self._srv_cart_side_total()
            status = self.cb_srv_status.currentText()
            adjustment, receivable = service_financial_breakdown(
                base_fee, paid_val, status
            )
            meta = getattr(self, "_settlement_dialog_meta", {}).get("srv", {})
            var_info = evaluate_amount_variance(
                paid_val,
                base_fee,
                meta.get("variance_choice", ""),
                is_purchase=False,
                is_dark=getattr(self, "is_dark_theme", False),
            )
            net = paid_val - side
            self.lbl_srv_diff_summary.setText(
                f"{var_info['label_fa']}   |   "
                f"طلب/بدهی: {receivable:,} تومان   |   سود خالص خدمت: {net:,} تومان"
            )
            color = "#dc2626" if (net < 0 or receivable > 0) else var_info["color_hex"]
            self.lbl_srv_diff_summary.setStyleSheet(f"color: {color}; font-weight: bold;")
        finally:
            self._in_srv_recalc = False

    def _on_srv_status_changed(self, st):
        st_clean = str(st or "").strip().replace("\u200c", " ")
        is_unsettled = st_clean == "تسویه نشده"
        tot = self._srv_cart_fee_total()
        if st_clean == "تسویه شده":
            self.pr_srv_paid.set_value(tot)
        elif is_unsettled:
            self.pr_srv_paid.set_value(0)
            self._set_settlement_meta("srv", {})
        self._recalc_srv_live_summary()

    def _add_services_to_proforma(self):
        if not self._require_license_feature("proforma_invoices"):
            return
        if not self._require_license_write_allowed():
            return
        cart = list(getattr(self, "_srv_cart_items", []) or [])
        if len(cart) > 1 and not self._require_license_feature("multi_item_invoices"):
            return
        if not cart:
            d = self.cb_srv_select.currentData()
            if not d:
                QMessageBox.warning(self, "انتخاب خدمت", "ابتدا یک خدمت یا اقلام فاکتور خدمات را وارد کنید.")
                return
            qty = max(1, int(self.sp_srv_qty.value()) if hasattr(self, "sp_srv_qty") else 1)
            cart = [{
                "service_id": int(d["id"]),
                "service_type": str(d.get("service_type") or ""),
                "service_name": str(d.get("name") or ""),
                "qty": qty,
                "service_fee": self.pr_srv_fee.get_value() * qty,
                "side_cost": self.pr_srv_side.get_value(),
                "description": self.ed_srv_desc.text().strip(),
            }]
        hdr_extra = self.pr_srv_extra.get_value() if hasattr(self, "pr_srv_extra") else 0
        if hdr_extra > 0 and not self._require_license_feature("incidental_costs"):
            return
        open_pfs = self.db.list_proforma_invoices(status="open", visible_employee_ids=self._visible_employee_ids())
        dlg = QDialog(self)
        dlg.setWindowTitle("افزودن خدمت به پیش فاکتور")
        dlg.setLayoutDirection(Qt.RightToLeft)
        dlg.setMinimumWidth(440)
        fl = QFormLayout(dlg)
        cb_target = QComboBox()
        cb_target.setLayoutDirection(Qt.RightToLeft)
        # REQ-13: Strictly «پیش فاکتور جدید» at index 0
        cb_target.addItem("پیش فاکتور جدید", None)
        for pf in open_pfs:
            lbl = f"{pf['proforma_number']} — {pf.get('customer_name') or 'مشتری حضوری'} ({int(pf.get('total_amount') or 0):,} ت)"
            cb_target.addItem(bidi_isolate_text(lbl), int(pf["id"]))
        fl.addRow("مقصد پیش‌فاکتور:", cb_target)
        btns = QDialogButtonBox(QDialogButtonBox.Ok | QDialogButtonBox.Cancel)
        btns.button(QDialogButtonBox.Ok).setText("افزودن به پیش‌فاکتور")
        btns.button(QDialogButtonBox.Cancel).setText("انصراف")
        btns.setCenterButtons(True)
        btns.accepted.connect(dlg.accept)
        btns.rejected.connect(dlg.reject)
        fl.addRow(btns)
        apply_dialog_theme(dlg, is_dark=(self.db.cfg.get("theme", "light") == "dark"))
        if dlg.exec() != QDialog.Accepted:
            return
        try:
            op = str(self.active_employee.get("name") or "") if self.active_employee else "مدیر سیستم"
            target_pf_id = cb_target.currentData()
            res = self.db.append_services_to_proforma(
                target_pf_id,
                cart,
                customer_id=getattr(self, "_selected_srv_customer_id", None),
                customer_name=self.ed_srv_cust.text().strip() or "مشتری حضوری",
                customer_phone=self.ed_srv_phone.text().strip() if hasattr(self, "ed_srv_phone") else "",
                seller_employee_id=self.cb_srv_seller.currentData(),
                extra_cost_total=hdr_extra,
                extra_cost_mode=(
                    self.cb_srv_extra_mode.currentData()
                    if hasattr(self, "cb_srv_extra_mode")
                    else "proportional"
                ),
                operator_name=op,
            )
            self._reset_service_after_submit()
            self.refresh_all_data()
            QMessageBox.information(
                self,
                "افزوده شد",
                f"خدمات با موفقیت به پیش‌فاکتور «{res['proforma_number']}» اضافه شد.",
            )
        except Exception as exc:
            QMessageBox.critical(self, "خطا", str(exc))

    def _add_new_service_tariff(self):
        """Register a new tariff, explicitly handling duplicate codes and surfacing failures."""
        if not self._require_license_write_allowed():
            return
        name = self.ed_srv_name.text().strip()
        if not name:
            QMessageBox.warning(self, "خطا", "عنوان خدمت را وارد کنید.")
            return

        try:
            code = self.ed_srv_code.text().strip()
            duplicate = None
            if code:
                with self.db.get_connection() as conn:
                    duplicate = conn.execute(
                        "SELECT id FROM service_catalog WHERE code=?", (code,)
                    ).fetchone()

            target_id = None
            if duplicate:
                msg = QMessageBox(self)
                msg.setWindowTitle("کد خدمت تکراری")
                msg.setText(
                    f"کد {code} قبلاً ثبت شده است. اطلاعات خدمت قبلی جایگزین شود؟"
                )
                btn_replace = msg.addButton("جایگزین کردن", QMessageBox.AcceptRole)
                msg.addButton("انصراف", QMessageBox.RejectRole)
                _center_message_buttons(msg)
                msg.exec()
                if msg.clickedButton() != btn_replace:
                    return
                target_id = int(duplicate["id"])

            self.db.save_service_catalog(
                target_id,
                code,
                self.cb_srv_type.currentText(),
                name,
                self.pr_srv_def_fee.get_value(),
                self.pr_srv_def_side.get_value(),
                "",
            )
            self._clear_service_cat_form()
            self.refresh_all_data()
            QMessageBox.information(
                self, "ثبت شد", "خدمت جدید با موفقیت به فهرست خدمات افزوده شد."
            )
        except Exception as exc:
            QMessageBox.critical(self, "خطا در ثبت خدمت", str(exc))

    def _edit_selected_service_tariff(self):
        if not self._require_license_write_allowed():
            return
        if not self.selected_srv_cat_id:
            QMessageBox.warning(self, "انتخاب خدمت", "ابتدا یک خدمت را از جدول فهرست خدمات انتخاب کنید.")
            return
        name = self.ed_srv_name.text().strip()
        if not name:
            QMessageBox.warning(self, "خطا", "عنوان خدمت نمی‌تواند خالی باشد.")
            return
        try:
            self.db.save_service_catalog(
                self.selected_srv_cat_id,
                self.ed_srv_code.text().strip(),
                self.cb_srv_type.currentText(),
                name,
                self.pr_srv_def_fee.get_value(),
                self.pr_srv_def_side.get_value(),
                "",
            )
            self.refresh_all_data()
            QMessageBox.information(self, "ویرایش شد", "تعرفه خدمت بروزرسانی شد (سوابق قبلی تغییر نکردند).")
        except Exception as exc:
            QMessageBox.critical(self, "خطا در ویرایش خدمت", str(exc))

    def _delete_selected_service_tariff(self):
        if not self._require_license_write_allowed():
            return
        if not self.selected_srv_cat_id:
            return
        try:
            self.db.delete_service_catalog(self.selected_srv_cat_id)
            self.selected_srv_cat_id = None
            self.ed_srv_name.clear()
            self.refresh_all_data()
        except Exception as e:
            QMessageBox.warning(self, "خطا در حذف", str(e))

    def _on_srv_catalog_table_selected(self):
        items = self.tbl_srv_catalog.selectedItems()
        if not items:
            return
        r = items[0].row()
        self.selected_srv_cat_id = int(self.tbl_srv_catalog.item(r, 0).text())
        self.ed_srv_code.setText(self.tbl_srv_catalog.item(r, 1).text())
        self.cb_srv_type.setCurrentText(self.tbl_srv_catalog.item(r, 2).text())
        self.ed_srv_name.setText(self.tbl_srv_catalog.item(r, 3).text())
        self.pr_srv_def_fee.set_value(
            int(self.tbl_srv_catalog.item(r, 4).text().replace(",", ""))
        )
        self.pr_srv_def_side.set_value(
            int(self.tbl_srv_catalog.item(r, 5).text().replace(",", ""))
        )

    def _on_srv_catalog_picked(self):
        d = self.cb_srv_select.currentData()
        if not d:
            return
        self.pr_srv_fee.set_value(d["default_fee"])
        self.pr_srv_side.set_value(d["default_side_cost"])
        qty = max(1, int(self.sp_srv_qty.value()) if hasattr(self, "sp_srv_qty") else 1)
        if self.cb_srv_status.currentText().replace("\u200c", " ").strip() == "تسویه شده":
            self.pr_srv_paid.set_value(int(d["default_fee"]) * qty)

    def _save_new_service_record(self):
        if not self._require_license_write_allowed():
            return
        if not self._require_license_feature("services"):
            return
        cart = list(getattr(self, "_srv_cart_items", []) or [])
        if len(cart) > 1 and not self._require_license_feature("multi_item_invoices"):
            return
        if not cart:
            d = self.cb_srv_select.currentData()
            if not d:
                QMessageBox.warning(self, "خطا", "ابتدا یک خدمت از لیست انتخاب کنید.")
                return
            qty = max(1, int(self.sp_srv_qty.value()) if hasattr(self, "sp_srv_qty") else 1)
            cart = [{
                "service_id": int(d["id"]),
                "service_type": str(d.get("service_type") or ""),
                "service_name": str(d.get("name") or ""),
                "qty": qty,
                "service_fee": self.pr_srv_fee.get_value() * qty,
                "side_cost": self.pr_srv_side.get_value(),
                "description": self.ed_srv_desc.text().strip(),
            }]
        hdr_extra = self.pr_srv_extra.get_value() if hasattr(self, "pr_srv_extra") else 0
        if hdr_extra > 0 and not self._require_license_feature("incidental_costs"):
            return
        inv_no = self.ed_srv_inv.text().strip() if hasattr(self, "ed_srv_inv") else ""
        now_dt = self.get_now_datetime_str()
        meta = self._get_settlement_meta("srv")
        status_val = str(meta.get("settlement_status") or self.cb_srv_status.currentText().strip())
        is_unsettled = status_val.replace("\u200c", " ").strip() == "تسویه نشده"
        subtype_val = str(meta.get("settlement_subtype") or "نقدی") if not is_unsettled else ""
        is_installment = (not is_unsettled) and ("اقساط" in subtype_val)
        if is_installment and not self._require_license_feature("service_installments"):
            return
        is_chk = (not is_unsettled) and ("چک" in subtype_val)
        if is_chk and not self._require_license_feature("checks_manage"):
            return
        chk_due = str(meta.get("check_due_date") or "") if is_chk else ""
        chk_status = str(meta.get("check_status") or "pending") if is_chk else ""
        inst_plan = meta.get("installment_plan") if is_installment else None
        if is_installment and not isinstance(inst_plan, dict):
            inst_plan = {
                "down_payment": self.pr_srv_paid.get_value(),
                "count": 4,
                "interval_days": 30,
                "start_due_date": self.get_today_date_str(),
                "cal_type": self.get_active_calendar(),
                "first_installment_paid": True,
            }
        op_name = str(self.active_employee.get("name") or "") if self.active_employee else "مدیر سیستم"
        res_mode = None
        exp_ver = None
        try:
            while True:
                try:
                    self.db.add_service_invoice(
                        inv_no,
                        cart,
                        seller_employee_id=self.cb_srv_seller.currentData(),
                        technician_employee_id=self.cb_srv_seller.currentData(),
                        customer_id=getattr(self, "_selected_srv_customer_id", None),
                        customer_name=self.ed_srv_cust.text().strip(),
                        customer_phone=self.ed_srv_phone.text().strip() if hasattr(self, "ed_srv_phone") else "",
                        service_datetime=now_dt,
                        settlement_status=status_val,
                        settlement_subtype=subtype_val,
                        paid_amount=self.pr_srv_paid.get_value(),
                        payment_type=("installment" if is_installment else ("check" if is_chk else ("partial" if status_val == "تسویه جزئی" else "cash"))),
                        check_due_date=chk_due,
                        check_status=chk_status,
                        installment_plan=inst_plan,
                        extra_cost_total=hdr_extra,
                        extra_cost_mode=(
                            self.cb_srv_extra_mode.currentData()
                            if hasattr(self, "cb_srv_extra_mode")
                            else "proportional"
                        ),
                        operator_name=op_name,
                        conflict_resolution=res_mode,
                        expected_existing_version=exp_ver,
                        enforce_unique_invoice=True,
                    )
                    break
                except DuplicateInvoiceConflictError as conflict:
                    choice = self._ask_duplicate_invoice_resolution(conflict)
                    if choice == "cancel":
                        return
                    res_mode = choice
                    exp_ver = conflict.existing_version if choice == "replace" else None
            self.refresh_all_data()
            self._reset_service_after_submit()
        except Exception as exc:
            QMessageBox.critical(self, "خطا در ثبت خدمت", str(exc))

    def _on_srv_rec_selected(self):
        if self._guard_unsaved_cart_report_pick(
            self.tbl_services, getattr(self, "_srv_cart_items", []), "_editing_service_invoice_number"
        ):
            return
        items = self.tbl_services.selectedItems()
        if not items:
            self.selected_srv_rec_id = None
            self._selected_srv_rec_row_version = None
            self._editing_service_invoice_number = None
            self._selected_srv_invoice_version = None
            self._srv_cart_items = []
            self._refresh_srv_cart_ui()
            return
        r = items[0].row()
        self.selected_srv_rec_id = int(self.tbl_services.item(r, 0).text())
        detail = self.db.get_service_invoice_detail(self.selected_srv_rec_id)
        if not detail or not detail.get("items"):
            return
        inv_items = detail["items"]
        self._editing_service_invoice_number = detail.get("invoice_number") or None
        self._selected_srv_invoice_version = int(detail.get("row_version") or 1)
        self._selected_srv_customer_id = detail.get("customer_id")
        picked = next((it for it in inv_items if int(it["id"]) == int(self.selected_srv_rec_id)), inv_items[0])
        self._selected_srv_rec_row_version = int(picked.get("row_version") or 1)

        if len(inv_items) > 1:
            self._editing_srv_cart_idx = next(
                (i for i, it in enumerate(inv_items) if int(it["id"]) == int(self.selected_srv_rec_id)),
                0,
            )
            self._srv_cart_items = [
                {
                    "service_id": it.get("service_id"),
                    "service_type": str(it.get("service_type") or ""),
                    "service_name": str(it.get("service_name") or ""),
                    "service_fee": int(it["service_fee"]),
                    "side_cost": int(it.get("side_cost") or 0),
                    "qty": max(1, int(it.get("qty") or 1)),
                    "description": str(it.get("description") or ""),
                }
                for it in inv_items
            ]
        else:
            self._srv_cart_items = []

        if hasattr(self, "ed_srv_inv"):
            self.ed_srv_inv.setText(str(detail.get("invoice_number") or ""))
        if hasattr(self, "cb_srv_customer"):
            self.cb_srv_customer.blockSignals(True)
            self.ed_srv_cust.setText(str(detail.get("customer_name") or ""))
            self.cb_srv_customer.blockSignals(False)
        else:
            self.ed_srv_cust.setText(str(detail.get("customer_name") or ""))
        if hasattr(self, "ed_srv_phone"):
            self.ed_srv_phone.setText(str(detail.get("customer_phone") or ""))
        seller_idx = self.cb_srv_seller.findData(detail.get("seller_employee_id"))
        self.cb_srv_seller.setCurrentIndex(seller_idx if seller_idx >= 0 else -1)
        srv_id = picked.get("service_id")
        srv_name = str(picked.get("service_name") or "").strip()
        matched_idx = -1
        for i in range(self.cb_srv_select.count()):
            data = self.cb_srv_select.itemData(i)
            if isinstance(data, dict):
                if srv_id is not None and data.get("id") == srv_id:
                    matched_idx = i
                    break
                if srv_name and str(data.get("name") or "").strip() == srv_name:
                    matched_idx = i
                    break
            if srv_name and self.cb_srv_select.itemText(i).strip() == srv_name:
                matched_idx = i
                break
        if matched_idx != -1:
            self.cb_srv_select.setCurrentIndex(matched_idx)
        elif srv_name:
            idx = self.cb_srv_select.findText(srv_name, Qt.MatchContains)
            if idx != -1:
                self.cb_srv_select.setCurrentIndex(idx)
        self.pr_srv_fee.set_value(int(picked.get("service_fee") or 0))
        self.pr_srv_side.set_value(int(picked.get("side_cost") or 0))
        if hasattr(self, "pr_srv_extra"):
            self.pr_srv_extra.blockSignals(True)
            self.pr_srv_extra.set_value(int(detail.get("extra_cost_total") or 0))
            self.pr_srv_extra.blockSignals(False)
        if hasattr(self, "cb_srv_extra_mode"):
            idx_em = self.cb_srv_extra_mode.findData(detail.get("extra_cost_mode") or "proportional")
            self.cb_srv_extra_mode.blockSignals(True)
            self.cb_srv_extra_mode.setCurrentIndex(idx_em if idx_em >= 0 else 0)
            self.cb_srv_extra_mode.setVisible(int(detail.get("extra_cost_total") or 0) > 0)
            self.cb_srv_extra_mode.blockSignals(False)
        st_lbl = normalize_settlement_status_label(
            detail.get("settlement_status") or "تسویه‌شده",
            detail.get("payment_type") or "",
            detail.get("paid_amount") or 0,
            detail.get("invoice_total") or 0,
        )
        self.cb_srv_status.blockSignals(True)
        self.cb_srv_status.setCurrentText(st_lbl)
        self.cb_srv_status.blockSignals(False)
        self._on_srv_status_changed(st_lbl)
        self._set_settlement_meta("srv", detail)
        loaded_paid = int(detail.get("paid_amount") or 0)
        self.ed_srv_desc.setText(str(picked.get("description") or ""))
        self._refresh_srv_cart_ui()
        self.pr_srv_paid.set_value(loaded_paid)

    def _update_selected_service_record(self):
        if not self._require_license_write_allowed():
            return
        if not self._require_license_feature("services"):
            return
        if not self.selected_srv_rec_id and not getattr(self, "_editing_service_invoice_number", None):
            return
        hdr_extra = self.pr_srv_extra.get_value() if hasattr(self, "pr_srv_extra") else 0
        if hdr_extra > 0 and not self._require_license_feature("incidental_costs"):
            return
        inv_no = getattr(self, "_editing_service_invoice_number", None) or (
            self.ed_srv_inv.text().strip() if hasattr(self, "ed_srv_inv") else ""
        )
        meta = self._get_settlement_meta("srv")
        status_val = str(meta.get("settlement_status") or self.cb_srv_status.currentText().strip())
        is_unsettled = status_val.replace("\u200c", " ").strip() == "تسویه نشده"
        sub_val = str(meta.get("settlement_subtype") or "نقدی") if not is_unsettled else ""
        is_inst = (not is_unsettled) and ("اقساط" in sub_val)
        if is_inst and not self._require_license_feature("service_installments"):
            return
        if getattr(self, "_srv_cart_items", None) or is_inst or hdr_extra > 0:
            if not inv_no:
                return
            cart = list(getattr(self, "_srv_cart_items", []) or [])
            if len(cart) > 1 and not self._require_license_feature("multi_item_invoices"):
                return
            if not cart:
                d = self.cb_srv_select.currentData()
                qty = max(1, int(self.sp_srv_qty.value()) if hasattr(self, "sp_srv_qty") else 1)
                cart = [{
                    "service_id": int(d["id"]) if isinstance(d, dict) else None,
                    "service_type": str(d.get("service_type") or "") if isinstance(d, dict) else "خدمات عمومی",
                    "service_name": self.cb_srv_select.currentText().strip() or "خدمت",
                    "qty": qty,
                    "service_fee": self.pr_srv_fee.get_value() * qty,
                    "side_cost": self.pr_srv_side.get_value(),
                    "description": self.ed_srv_desc.text().strip(),
                }]
            is_chk = (not is_unsettled) and ("چک" in sub_val)
            if is_chk and not self._require_license_feature("checks_manage"):
                return
            inst_plan = meta.get("installment_plan") if is_inst else None
            if is_inst and not isinstance(inst_plan, dict):
                inst_plan = {
                    "down_payment": self.pr_srv_paid.get_value(),
                    "count": 4,
                    "interval_days": 30,
                    "start_due_date": self.get_today_date_str(),
                    "cal_type": self.get_active_calendar(),
                    "first_installment_paid": True,
                }
            op_name = str(self.active_employee.get("name") or "") if self.active_employee else "مدیر سیستم"
            ukwargs = {
                "seller_employee_id": self.cb_srv_seller.currentData(),
                "technician_employee_id": self.cb_srv_seller.currentData(),
                "customer_id": getattr(self, "_selected_srv_customer_id", None),
                "customer_name": self.ed_srv_cust.text().strip(),
                "customer_phone": self.ed_srv_phone.text().strip() if hasattr(self, "ed_srv_phone") else "",
                "service_datetime": self.get_now_datetime_str(),
                "settlement_status": status_val,
                "settlement_subtype": sub_val,
                "paid_amount": self.pr_srv_paid.get_value(),
                "payment_type": str(meta.get("payment_type") or ("installment" if is_inst else ("check" if is_chk else ("partial" if status_val == "تسویه جزئی" else "cash")))),
                "check_due_date": str(meta.get("check_due_date") or "") if is_chk else "",
                "check_status": str(meta.get("check_status") or "pending") if is_chk else "",
                "installment_plan": inst_plan,
                "extra_cost_total": hdr_extra,
                "extra_cost_mode": (
                    self.cb_srv_extra_mode.currentData()
                    if hasattr(self, "cb_srv_extra_mode")
                    else "proportional"
                ),
                "operator_name": op_name,
                "expected_existing_version": getattr(self, "_selected_srv_invoice_version", None),
            }
            try:
                self.db.update_service_invoice(inv_no, cart, **ukwargs)
            except ConcurrencyConflictError as conflict:
                choice = self._ask_concurrency_resolution(
                    "تعارض ویرایش هم‌زمان فاکتور خدمت",
                    conflict,
                    [f"شماره فاکتور: {inv_no}"],
                )
                if choice == "reload":
                    self.refresh_all_data()
                    return
                if choice == "overwrite":
                    ukwargs["expected_existing_version"] = conflict.actual_version
                    self.db.update_service_invoice(inv_no, cart, **ukwargs)
                else:
                    return
            except (ValueError, PermissionError, RuntimeError) as exc:
                QMessageBox.critical(self, "خطا در ویرایش فاکتور خدمت", str(exc))
                return
            self._reset_service_after_submit()
            self.refresh_all_data()
            return

        expected_rv = getattr(self, "_selected_srv_rec_row_version", None)
        try:
            self.db.update_service_record(
                self.selected_srv_rec_id,
                self.cb_srv_seller.currentData(),
                self.ed_srv_cust.text().strip(),
                self.pr_srv_fee.get_value(),
                self.pr_srv_side.get_value(),
                self.pr_srv_paid.get_value(),
                self.ed_srv_desc.text().strip(),
                self.cb_srv_status.currentText(),
                expected_row_version=expected_rv,
            )
        except ConcurrencyConflictError as conflict:
            live = conflict.live_row
            choice = self._ask_concurrency_resolution(
                "تعارض ویرایش هم‌زمان فاکتور خدمت",
                conflict,
                [f"مشتری زنده: {live.get('customer_name', '')} | مبلغ زنده: {live.get('service_fee', '')}"],
            )
            if choice == "reload":
                self.refresh_all_data()
                return
            if choice == "overwrite":
                self.db.update_service_record(
                    self.selected_srv_rec_id,
                    self.cb_srv_seller.currentData(),
                    self.ed_srv_cust.text().strip(),
                    self.pr_srv_fee.get_value(),
                    self.pr_srv_side.get_value(),
                    self.pr_srv_paid.get_value(),
                    self.ed_srv_desc.text().strip(),
                    self.cb_srv_status.currentText(),
                    expected_row_version=conflict.actual_version,
                )
            else:
                return
        except (ValueError, PermissionError, RuntimeError) as exc:
            QMessageBox.critical(self, "خطا در ویرایش خدمت", str(exc))
            return
        self.refresh_all_data()

    def _delete_selected_service_record(self):
        if not self._require_license_feature("services"):
            return
        if not self._require_license_write_allowed():
            return
        ids = self._selected_row_ids(self.tbl_services)
        if not ids and self.selected_srv_rec_id:
            ids = [int(self.selected_srv_rec_id)]
        if not ids:
            return
        if len(ids) == 1:
            mode, inv_no = self._ask_single_or_full_invoice_delete("service", ids[0])
            if mode == "cancel":
                return
            if mode == "full" and inv_no:
                self.db.delete_full_invoice("service", inv_no)
                self._reset_service_after_submit()
                self.refresh_all_data()
                return
        prompt = (
            "آیا از حذف این فاکتور خدمت اطمینان دارید؟"
            if len(ids) == 1
            else f"آیا از حذف {len(ids)} ردیف خدمت اطمینان دارید؟"
        )
        if _ask_yes_no(self, "تأیید حذف خدمت", prompt) is True:
            self.db.delete_service_records_batch(ids)
            self._reset_service_after_submit()
            self.refresh_all_data()

    # =========================================================================
    # ۶. تب ارتقای لپ‌تاپ (بند ۵: قرار گرفته بلافاصله بعد از تب مدیریت خدمات)
    # =========================================================================
    def _init_tab_upgrades(self):
        tab = QWidget()
        layout = QVBoxLayout(tab)

        gb = QGroupBox("ثبت ارتقای کالا (کسر خودکار قطعه مصرفی از انبار و ویرایش مشخصات فنی کالا)")
        grid = QGridLayout(gb)

        self.selected_upgrade_id = None
        self.cb_upg_target = SearchableComboBox()
        self.cb_upg_target.currentIndexChanged.connect(self._on_upg_target_changed)
        self.cb_upg_target_qty = QuantitySelector(50)
        self.cb_upg_target_qty.setEditable(0)
        self.cb_upg_part = SearchableComboBox()
        self.cb_upg_part.setEditable(True)
        self.cb_upg_part.setInsertPolicy(QComboBox.NoInsert)
        self.cb_upg_part.setToolTip("قطعه را از موجودی انتخاب کنید یا شرح قطعه را دستی وارد کنید.")
        self.cb_upg_part_qty = QuantitySelector(10)
        self.cb_upg_part_qty.setEditable(0)
        self.cb_upg_part.currentIndexChanged.connect(self._on_upg_part_changed)
        self.cb_upg_part.currentTextChanged.connect(self._on_upg_part_changed)
        self.cb_upg_target_qty.qtyChanged.connect(self._on_upg_part_changed)
        self.pr_upg_labor = PriceInput(self.db)
        self.ed_upg_new_specs = SmartLineEdit("مشخصات فنی کالا پس از ارتقا...")
        self.dt_upg_date = JalaliDateEdit(default_today=True)
        self.cb_upg_tech = SearchableComboBox()
        self.cb_upg_tech.setEditable(False)
        self.ed_upg_serial = SmartLineEdit("شماره سریال کالا")

        # مورد ۶: پیش‌فرض اضافه نشدن هزینه قطعه به قیمت کل محصول ارتقا یافته، مگر با فعال کردن تیک
        self.chk_upg_add_cost = QCheckBox(
            "افزودن هزینه قطعه مصرفی به بهای تمام‌شده و قیمت پیشنهادی کالای ارتقایافته"
        )
        self.chk_upg_add_cost.setChecked(False)
        self.chk_upg_consume_stock = QCheckBox(
            "کسر تعداد قطعه مصرفی از موجودی انبار"
        )
        self.chk_upg_consume_stock.setChecked(True)
        self.chk_upg_consume_stock.setToolTip(
            "در صورت غیرفعال بودن، مشخصات و هزینه ارتقا ثبت می‌شود اما موجودی فیزیکی قطعه تغییر نمی‌کند."
        )

        grid.addWidget(QLabel("محموله کالای هدف:"), 0, 0)
        grid.addWidget(self.cb_upg_target, 0, 1)
        grid.addWidget(QLabel("تعداد کالای هدف:"), 0, 2)
        grid.addWidget(self.cb_upg_target_qty, 0, 3)

        grid.addWidget(QLabel("قطعه مصرفی از انبار:"), 1, 0)
        grid.addWidget(self.cb_upg_part, 1, 1)
        grid.addWidget(QLabel("تعداد قطعه در هر کالا:"), 1, 2)
        grid.addWidget(self.cb_upg_part_qty, 1, 3)

        grid.addWidget(QLabel("اجرت ارتقا هر واحد:"), 2, 0)
        grid.addWidget(self.pr_upg_labor, 2, 1)
        grid.addWidget(QLabel("مشخصات جدید دستگاه:"), 2, 2)
        grid.addWidget(self.ed_upg_new_specs, 2, 3)

        grid.addWidget(QLabel("تاریخ ارتقا:"), 3, 0)
        grid.addWidget(self.dt_upg_date, 3, 1)
        grid.addWidget(QLabel("مسئول ارتقا:"), 3, 2)
        grid.addWidget(self.cb_upg_tech, 3, 3)

        grid.addWidget(QLabel("شماره سریال کالا:"), 4, 0)
        grid.addWidget(self.ed_upg_serial, 4, 1, 1, 3)
        grid.addWidget(self.chk_upg_add_cost, 5, 0, 1, 4)
        grid.addWidget(self.chk_upg_consume_stock, 6, 0, 1, 4)

        upg_btn_row = QHBoxLayout()
        btn_clear_upg = QPushButton("پاک کردن فرم")
        btn_clear_upg.setObjectName("btnSecondary")
        btn_clear_upg.clicked.connect(self._clear_upgrade_form)
        btn_upg = QPushButton("🔧 ثبت ارتقای جدید")
        btn_upg.clicked.connect(self._save_upgrade)
        btn_edit_upg = QPushButton("✏️ ویرایش ارتقا")
        btn_edit_upg.setObjectName("btnSuccess")
        btn_edit_upg.clicked.connect(self._save_upgrade)
        btn_revert_upg = QPushButton("🗑️ حذف ارتقا و بازگردانی موجودی")
        btn_revert_upg.setObjectName("btnDanger")
        btn_revert_upg.clicked.connect(self._revert_selected_upgrade)
        upg_btn_row.addWidget(btn_clear_upg)
        upg_btn_row.addWidget(btn_upg)
        upg_btn_row.addWidget(btn_edit_upg)
        upg_btn_row.addWidget(btn_revert_upg)
        upg_btn_row.addStretch()
        grid.addLayout(upg_btn_row, 7, 0, 1, 4)

        layout.addWidget(gb)

        self.tbl_upgrades = self._create_table(
            [
                "شناسه",
                "کد محموله کالا",
                "تعداد کالا",
                "کد محموله قطعه مصرفی",
                "تعداد کل قطعه مصرفی",
                "بهای واحد قطعه",
                "اجرت واحد",
                "مشخصات قبلی",
                "مشخصات جدید",
                "تاریخ ارتقا",
                "مسئول ارتقا",
                "دسته‌بندی کالای هدف",
                "برند کالای هدف",
                "مدل کالای هدف",
                "تأمین‌کننده کالای هدف",
                "قطعه مصرفی",
                "برند قطعه",
                "مدل قطعه",
                "تأمین‌کننده قطعه",
                "وضعیت کسر موجودی",
            ]
        )
        self.tbl_upgrades.setMinimumHeight(290)
        self.tbl_upgrades.itemSelectionChanged.connect(self._on_upgrade_selected)
        self._add_table_search(upg_btn_row, self.tbl_upgrades, "upgrades", "🔍 جست‌وجو در سوابق ارتقا...")
        layout.addWidget(self.tbl_upgrades, 1)
        self._add_scrollable_tab(tab, "🔧 ارتقای کالا")

    def _on_upg_target_changed(self):
        """مورد ۶: پر شدن خودکار کادر مشخصات جدید با مشخصات قبلی دستگاه جهت ویرایش راحت‌تر"""
        t_id = self.cb_upg_target.currentData()
        if not t_id:
            self.ed_upg_new_specs.clear()
            self.cb_upg_target_qty.set_max_qty(1)
            self._on_upg_part_changed()
            return
        with self.db.get_connection() as conn:
            row = conn.execute(
                """
                SELECT b.remaining_qty, b.final_specs, b.initial_specs,
                       p.specs_json, p.category
                FROM batches b JOIN products p ON b.product_id = p.id
                WHERE b.id = ?
            """,
                (t_id,),
            ).fetchone()
            if row:
                # Target stock is advisory for upgrade; allow an explicit quantity
                # and show a confirmation instead of disabling the operation.
                self.cb_upg_target_qty.set_max_qty(300)
                specs_txt = row["final_specs"] or row["initial_specs"] or ""
                if not specs_txt and row["specs_json"]:
                    try:
                        specs_dict = json.loads(row["specs_json"] or "{}")
                    except (TypeError, ValueError, json.JSONDecodeError):
                        specs_dict = {}
                    specs_txt = self._format_specs_for_display(specs_dict, row["category"])
                self.ed_upg_new_specs.setText(specs_txt or "")
                self._on_upg_part_changed()

    def _on_upg_part_changed(self, *_):
        # Inventory sufficiency is a confirmation decision during Save, not a
        # quantity-picker restriction: permit the requested quantity even at zero stock.
        self.cb_upg_part_qty.set_max_qty(300)
        self.cb_upg_part_qty.setEnabled(True)
        if hasattr(self, "chk_upg_consume_stock"):
            is_batch = (
                self.cb_upg_part.currentIndex() >= 0
                and self.cb_upg_part.currentData() is not None
            )
            self.chk_upg_consume_stock.setEnabled(is_batch)
            # Keep the default checked state even when manual parts disable stock deduction.
            # Manual parts have no batch inventory to consume, so the disabled flag is ignored.

    def _save_upgrade(self):
        if not self._require_license_write_allowed():
            return
        t_id = self.cb_upg_target.currentData()
        p_id = self.cb_upg_part.currentData()
        part_text = self.cb_upg_part.currentText().strip()
        combo_index = self.cb_upg_part.currentIndex()
        is_real_batch = (
            combo_index >= 0
            and combo_index < self.cb_upg_part.count()
            and self.cb_upg_part.itemText(combo_index) == part_text
            and self.cb_upg_part.currentData() is not None
        )
        p_id = self.cb_upg_part.currentData() if is_real_batch else None
        if not t_id or (p_id is None and not part_text):
            QMessageBox.warning(
                self, "اطلاعات ارتقا", "محموله کالای هدف و قطعه مصرفی (انتخابی یا شرح دستی) را مشخص کنید."
            )
            return
        if p_id is not None and int(t_id) == int(p_id):
            QMessageBox.warning(self, "انتخاب نامعتبر", "محموله هدف و قطعه مصرفی باید متفاوت باشند.")
            return
        try:
            was_edit = self.selected_upgrade_id is not None
            consume_stock = bool(self.chk_upg_consume_stock.isChecked())
            warning_messages = []
            part_row = None
            if p_id is not None:
                with self.db.get_connection() as conn:
                    part_row = conn.execute(
                        "SELECT remaining_qty, batch_code FROM batches WHERE id=?",
                        (p_id,),
                    ).fetchone()
                requested_parts = (
                    self.cb_upg_target_qty.get_qty()
                    * self.cb_upg_part_qty.get_qty()
                )
                if consume_stock and (
                    not part_row or int(part_row["remaining_qty"]) < requested_parts
                ):
                    warning_messages.append(
                        f"موجودی قطعه «{part_row['batch_code'] if part_row else part_text}» "
                        f"کافی نیست (موجودی: "
                        f"{int(part_row['remaining_qty']) if part_row else 0}، "
                        f"مقدار درخواستی: {requested_parts})."
                    )
            elif consume_stock:
                consume_stock = False

            if warning_messages and not _ask_yes_no(
                self, "موجودی قطعه مصرفی",
                "\n".join(warning_messages)
                + "\n\nآیا می‌خواهید مشخصات را اعمال کنید و بدون کسر موجودی ادامه دهید؟"
            ):
                return
            if warning_messages:
                consume_stock = False
            expected_rv = getattr(self, "_selected_upgrade_row_version", None) if self.selected_upgrade_id else None
            try:
                self.db.upgrade_batch_product(
                    t_id,
                    self.cb_upg_target_qty.get_qty(),
                    p_id,
                    self.cb_upg_part_qty.get_qty(),
                    self.pr_upg_labor.get_value(),
                    self.ed_upg_new_specs.text().strip(),
                    self.dt_upg_date.get_date(),
                    self.cb_upg_tech.currentData(),
                    self.ed_upg_serial.text().strip(),
                    "",
                    add_part_cost_to_product=self.chk_upg_add_cost.isChecked(),
                    upgrade_id=self.selected_upgrade_id,
                    manual_part_description=part_text if p_id is None else "",
                    consume_stock=consume_stock,
                    expected_row_version=expected_rv,
                )
            except ConcurrencyConflictError as conflict:
                choice = self._ask_concurrency_resolution("تعارض ویرایش هم‌زمان ارتقا", conflict)
                if choice == "reload":
                    self.refresh_all_data()
                    self._clear_upgrade_form()
                    return
                if choice == "overwrite":
                    self.db.upgrade_batch_product(
                        t_id,
                        self.cb_upg_target_qty.get_qty(),
                        p_id,
                        self.cb_upg_part_qty.get_qty(),
                        self.pr_upg_labor.get_value(),
                        self.ed_upg_new_specs.text().strip(),
                        self.dt_upg_date.get_date(),
                        self.cb_upg_tech.currentData(),
                        self.ed_upg_serial.text().strip(),
                        "",
                        add_part_cost_to_product=self.chk_upg_add_cost.isChecked(),
                        upgrade_id=self.selected_upgrade_id,
                        manual_part_description=part_text if p_id is None else "",
                        consume_stock=consume_stock,
                        expected_row_version=conflict.actual_version,
                    )
                else:
                    return
            self.refresh_all_data()
            self._clear_upgrade_form()
            QMessageBox.information(
                self, "ارتقای کالا",
                "اطلاعات ارتقا با موفقیت اصلاح شد." if was_edit else "ارتقای کالا با موفقیت ثبت شد."
            )
        except Exception as exc:
            QMessageBox.critical(self, "خطا در ارتقا", str(exc))

    def _clear_upgrade_form(self):
        self.selected_upgrade_id = None
        self._selected_upgrade_row_version = None
        self.tbl_upgrades.clearSelection()
        self.cb_upg_target.setCurrentIndex(-1)
        self.cb_upg_part.setCurrentIndex(-1)
        self.cb_upg_part.setEditText("")
        self.cb_upg_tech.setCurrentIndex(-1)
        self._select_default_operator(self.cb_upg_tech)
        self.cb_upg_target_qty.setCurrentText("1")
        self.cb_upg_part_qty.setCurrentText("1")
        self.cb_upg_part_qty.setEnabled(0)
        self.pr_upg_labor.set_value(0)
        self.ed_upg_new_specs.clear()
        self.ed_upg_serial.clear()
        self.chk_upg_add_cost.setChecked(False)
        self.chk_upg_consume_stock.setChecked(True)
        self.chk_upg_consume_stock.setEnabled(False)
        self.dt_upg_date.set_date(self.get_today_date_str())
        self._on_upg_target_changed()

    def _on_upgrade_selected(self):
        selected = self.tbl_upgrades.selectedItems()
        if not selected:
            return
        row_index = selected[0].row()
        self.selected_upgrade_id = int(self.tbl_upgrades.item(row_index, 0).text())
        with self.db.get_connection() as conn:
            upgrade = conn.execute(
                "SELECT id, target_batch_id, part_batch_id, technician_id, target_qty, part_qty_used, "
                "stock_deducted_qty, part_unit_cost, labor_cost_unit, added_cost_unit, "
                "upgrade_date, serial_number, manual_part_description, old_specs, new_specs, "
                "notes, created_at, updated_at, row_version FROM upgrades WHERE id=?",
                (self.selected_upgrade_id,)
            ).fetchone()
            self._selected_upgrade_row_version = int(upgrade["row_version"]) if upgrade else None
            related_batches = conn.execute(
                """SELECT b.id, b.batch_code, b.product_id, b.supplier_id, b.buyer_employee_id,
                          b.invoice_number, b.purchase_date, b.initial_qty, b.sold_qty,
                          b.returned_qty, b.remaining_qty, b.unit_purchase_price,
                          b.extra_cost_total, b.upgrade_cost_unit, b.unit_cost_price,
                          b.suggested_sell_price, b.profit_pct, b.paid_amount,
                          b.settlement_status, b.serial_numbers, b.colors_json,
                          b.initial_specs, b.final_specs, b.supplier_name_snapshot,
                          b.notes, b.created_at, b.updated_at,
                          p.code, p.name AS product_name, p.category, p.sub_category,
                          p.brand, p.model, p.specs_json
                   FROM batches b JOIN products p ON p.id=b.product_id
                   WHERE b.id=? OR (? IS NOT NULL AND b.id=?)""",
                (upgrade["target_batch_id"], upgrade["part_batch_id"], upgrade["part_batch_id"]),
            ).fetchall() if upgrade else []
        if not upgrade:
            self._clear_upgrade_form()
            return

        # Keep exhausted historical batches selectable: editing reverses their old consumption first.
        for batch in related_batches:
            batch_id = int(batch["id"])
            product_title = self._format_product_picker_label(dict(batch))
            label = f"{batch['batch_code']} | {product_title} | موجودی: {batch['remaining_qty']}"
            tooltip = (
                f"{label}\nمشخصات اولیه: {batch['initial_specs'] or '-'}\n"
                f"مشخصات نهایی: {batch['final_specs'] or '-'}\n"
                f"شماره سریال: {batch['serial_numbers'] or '-'}"
            )
            searchable = (
                f"{label} {batch['initial_specs'] or ''} {batch['final_specs'] or ''} "
                f"{batch['serial_numbers'] or ''}"
            ).strip()
            for combo in (self.cb_upg_target, self.cb_upg_part):
                if combo.findData(batch_id) < 0:
                    item_index = combo.count()
                    combo.addItem(label, batch_id)
                    combo.setItemSearchText(item_index, searchable)
                    combo.setItemData(item_index, bidi_isolate_text(tooltip), Qt.ToolTipRole)

        target_index = self.cb_upg_target.findData(int(upgrade["target_batch_id"]))
        part_index = self.cb_upg_part.findData(int(upgrade["part_batch_id"]))
        if target_index >= 0:
            self.cb_upg_target.setCurrentIndex(target_index)
        if part_index >= 0:
            self.cb_upg_part.setCurrentIndex(part_index)
        else:
            self.cb_upg_part.setCurrentIndex(-1)
            self.cb_upg_part.setEditText(upgrade["manual_part_description"] or "")

        target_qty = max(1, int(upgrade["target_qty"]))
        per_unit = max(1, int(upgrade["part_qty_used"]) // target_qty)
        self.cb_upg_target_qty.setCurrentText(str(target_qty))
        self.cb_upg_part_qty.set_max_qty(max(10, per_unit))
        self.cb_upg_part_qty.setCurrentText(str(per_unit))
        self.pr_upg_labor.set_value(int(upgrade["labor_cost_unit"]))
        self.ed_upg_new_specs.setText(upgrade["new_specs"] or "")
        self.dt_upg_date.set_date(upgrade["upgrade_date"])
        self.ed_upg_serial.setText(upgrade["serial_number"] or "")
        tech_idx = self.cb_upg_tech.findData(upgrade.get("technician_id"))
        if tech_idx >= 0:
            self.cb_upg_tech.setCurrentIndex(tech_idx)
        self.chk_upg_add_cost.setChecked(
            int(upgrade["added_cost_unit"] or 0) > int(upgrade["labor_cost_unit"] or 0)
        )
        self.chk_upg_consume_stock.setChecked(
            int(upgrade["stock_deducted_qty"] or 0) > 0
        )
        self.chk_upg_consume_stock.setEnabled(upgrade["part_batch_id"] is not None)


    def _revert_selected_upgrade(self):
        if not self._require_license_write_allowed():
            return
        ids = self._selected_row_ids(self.tbl_upgrades)
        if not ids:
            QMessageBox.warning(
                self, "انتخاب رکورد", "ابتدا یک یا چند ردیف ارتقا را از جدول پایین انتخاب کنید."
            )
            return
        prompt = (
            "آیا از برگشت این ارتقا، بازگرداندن قطعه به موجودی انبار و بازگشت مشخصات قبلی کالا اطمینان دارید؟"
            if len(ids) == 1
            else f"آیا از برگشت {len(ids)} رکورد ارتقای انتخاب‌شده و بازگشت قطعات به انبار اطمینان دارید؟"
        )
        if _ask_yes_no(self, "تأیید برگشت ارتقا", prompt) is True:
            try:
                self.db.revert_upgrades_batch(ids)
                self.refresh_all_data()
                self._clear_upgrade_form()
                QMessageBox.information(
                    self, "برگشت ارتقا", "ارتقاهای انتخاب‌شده با موفقیت به حالت قبل بازگردانده شدند."
                )
            except Exception as e:
                QMessageBox.critical(self, "خطا", str(e))


    # =========================================================================
    # ۷. تب تأمین‌کنندگان و بدهی‌ها (بند ۶: افزودن امکان اصلاح و حذف)
    # =========================================================================
    def _init_tab_suppliers_payments(self):
        tab = QWidget()
        layout = QVBoxLayout(tab)
        layout.setContentsMargins(12, 10, 12, 10)
        layout.setSpacing(8)
        self.selected_supplier_id = None
        self._selected_supplier_row_version = None
        self.selected_supplier_installment_id = None
        self._selected_supplier_installment_row_version = None

        self.suppliers_subtabs = QTabWidget()

        # زیرتب ۱: ثبت و فهرست تأمین‌کنندگان
        sub_sup_main = QWidget()
        v_main = QVBoxLayout(sub_sup_main)
        v_main.setContentsMargins(8, 8, 8, 8)
        v_main.setSpacing(8)

        sup_kpi_grid = QGridLayout()
        self.lbl_sup_kpi_total = self._make_stat_card(sup_kpi_grid, 0, 0, "تعداد کل تأمین‌کنندگان", "0", "primary")
        self.lbl_sup_kpi_debt = self._make_stat_card(sup_kpi_grid, 0, 1, "مجموع مانده بدهی به تأمین‌کنندگان (تومان)", "0", "danger")
        self.lbl_sup_kpi_overdue = self._make_stat_card(sup_kpi_grid, 0, 2, "اقساط معوق تأمین‌کنندگان", "0", "warning")
        self.lbl_sup_kpi_checks = self._make_stat_card(sup_kpi_grid, 0, 3, "چک‌های پرداختی در انتظار وصول", "0", "info")
        v_main.addLayout(sup_kpi_grid)

        gb_sup = QGroupBox("ثبت، ویرایش و حذف تأمین‌کنندگان (عمده‌فروشان)")
        v_sup = QVBoxLayout(gb_sup)
        h_sup = QHBoxLayout()
        self.ed_sup_name = SmartLineEdit("")
        self.ed_sup_name.setPlaceholderText("نام تأمین‌کننده / شرکت...")
        self.ed_sup_phone = SmartLineEdit("")
        self.ed_sup_phone.setPlaceholderText("تلفن تماس...")
        self.ed_sup_addr = SmartLineEdit("")
        self.ed_sup_addr.setPlaceholderText("آدرس یا توضیحات...")
        h_sup.addWidget(QLabel("نام تأمین‌کننده:"))
        h_sup.addWidget(self.ed_sup_name)
        h_sup.addWidget(QLabel("تلفن:"))
        h_sup.addWidget(self.ed_sup_phone)
        h_sup.addWidget(QLabel("آدرس / توضیحات:"))
        h_sup.addWidget(self.ed_sup_addr)
        v_sup.addLayout(h_sup)

        btn_sup_row = QHBoxLayout()
        btn_add_sup = QPushButton("➕ افزودن تأمین‌کننده")
        btn_add_sup.clicked.connect(self._add_supplier)
        btn_edit_sup = QPushButton("✏️ ویرایش تأمین‌کننده")
        btn_edit_sup.setObjectName("btnSuccess")
        btn_edit_sup.clicked.connect(self._update_supplier)
        btn_del_sup = QPushButton("🗑️ حذف تأمین‌کننده")
        btn_del_sup.setObjectName("btnDanger")
        btn_del_sup.clicked.connect(self._delete_supplier)
        btn_sup_row.addWidget(btn_add_sup)
        btn_sup_row.addWidget(btn_edit_sup)
        btn_sup_row.addWidget(btn_del_sup)
        btn_sup_row.addStretch()
        v_sup.addLayout(btn_sup_row)
        v_main.addWidget(gb_sup)

        self.tbl_suppliers = self._create_table(
            [
                "شناسه",
                "نام تأمین‌کننده",
                "تلفن تماس",
                "آدرس / توضیحات",
                "تعداد فاکتورهای خرید",
                "مجموع مبلغ خرید (تومان)",
                "مجموع پرداخت‌شده (تومان)",
                "مانده بدهی به تأمین‌کننده (تومان)",
                "اقساط معوق",
                "چک در انتظار وصول",
            ]
        )
        self.tbl_suppliers.setMinimumHeight(290)
        self.tbl_suppliers.itemSelectionChanged.connect(self._on_supplier_selected)
        self._add_table_search(btn_sup_row, self.tbl_suppliers, "suppliers", "🔍 جست‌وجو در تأمین‌کنندگان...")
        v_main.addWidget(self.tbl_suppliers, 1)

        # زیرتب ۲: سوابق خرید و اقساط تأمین‌کننده انتخابی + چک‌های پرداختی (REQ-06, REQ-15A)
        sub_sup_ledger = QWidget()
        v_ledger = QVBoxLayout(sub_sup_ledger)
        v_ledger.setContentsMargins(8, 8, 8, 8)
        v_ledger.setSpacing(8)
        sup_flt_row = QHBoxLayout()
        sup_flt_row.setSpacing(8)
        sup_flt_row.addWidget(QLabel("تأمین‌کننده:"))
        self.cb_sup_ledger_filter = SearchableComboBox()
        self.cb_sup_ledger_filter.addItem("همه", None)
        self.cb_sup_ledger_filter.setMinimumWidth(220)
        self.cb_sup_ledger_filter.currentIndexChanged.connect(self._on_sup_ledger_filter_changed)
        sup_flt_row.addWidget(self.cb_sup_ledger_filter)
        self.lbl_selected_supplier_banner = QLabel("نمایش سوابق همه تأمین‌کنندگان")
        self.lbl_selected_supplier_banner.setObjectName("reportSummary")
        sup_flt_row.addWidget(self.lbl_selected_supplier_banner, 1)
        v_ledger.addLayout(sup_flt_row)

        self.supplier_detail_tabs = QTabWidget()

        tab_sb = QWidget()
        v_sb = QVBoxLayout(tab_sb)
        self.tbl_supplier_batches = self._create_table(
            ["شناسه فاکتور خرید", "شناسه فاکتور تأمین‌کننده", "تاریخ خرید", "کالا", "تعداد", "مبلغ کل (تومان)", "پرداخت‌شده (تومان)", "نوع پرداخت", "وضعیت تسویه"]
        )
        self.tbl_supplier_batches.setMinimumHeight(220)
        v_sb.addWidget(self.tbl_supplier_batches)
        sb_bar = QHBoxLayout()
        self.btn_print_sup_batches = QPushButton("🖨️ چاپ")
        self.btn_print_sup_batches.setObjectName("btnPurple")
        self.btn_print_sup_batches.clicked.connect(
            lambda: self._print_detail_table(
                self.tbl_supplier_batches,
                "suppliers",
                "گزارش فاکتورهای خرید تأمین‌کننده",
                getattr(self, "lbl_selected_supplier_banner", None),
            )
        )
        sb_bar.addWidget(self.btn_print_sup_batches)
        sb_bar.addStretch(1)
        v_sb.addLayout(sb_bar)
        self.supplier_detail_tabs.addTab(tab_sb, "فاکتورها")

        tab_scash = QWidget()
        v_scash = QVBoxLayout(tab_scash)
        self.tbl_supplier_cash = self._create_table(
            ["شناسه فاکتور خرید", "تاریخ", "تأمین‌کننده", "مبلغ کل (تومان)", "پرداخت‌شده (تومان)", "وضعیت تسویه"]
        )
        self.tbl_supplier_cash.setMinimumHeight(220)
        v_scash.addWidget(self.tbl_supplier_cash)
        scash_bar = QHBoxLayout()
        self.btn_print_sup_cash = QPushButton("چاپ")
        self.btn_print_sup_cash.setObjectName("btnPurple")
        self.btn_print_sup_cash.clicked.connect(
            lambda: self._print_detail_table(
                self.tbl_supplier_cash,
                "batches",
                "گزارش خریدهای نقدی تأمین‌کننده",
                getattr(self, "lbl_selected_supplier_banner", None),
            )
        )
        scash_bar.addWidget(self.btn_print_sup_cash)
        scash_bar.addStretch(1)
        v_scash.addLayout(scash_bar)
        self.supplier_detail_tabs.addTab(tab_scash, "نقدی")

        tab_sc = QWidget()
        v_sc = QVBoxLayout(tab_sc)
        self.tbl_supplier_checks = self._create_table(
            ["شناسه چک", "شناسه فاکتور خرید", "تأمین‌کننده", "مبلغ چک (تومان)", "سررسید چک", "وضعیت چک", "تاریخ وصول"]
        )
        self.tbl_supplier_checks.setMinimumHeight(220)
        v_sc.addWidget(self.tbl_supplier_checks)
        sc_bar = QHBoxLayout()
        btn_sup_chk_clear = QPushButton("✅ وصول شد")
        btn_sup_chk_clear.setObjectName("btnSuccess")
        btn_sup_chk_clear.clicked.connect(lambda: self._update_selected_check_status(self.tbl_supplier_checks, "cleared"))
        btn_sup_chk_bounce = QPushButton("❌ برگشت خورد")
        btn_sup_chk_bounce.setObjectName("btnDanger")
        btn_sup_chk_bounce.clicked.connect(lambda: self._update_selected_check_status(self.tbl_supplier_checks, "bounced"))
        btn_sup_chk_change = QPushButton("🔄 تغییر وضعیت / روش پرداخت")
        btn_sup_chk_change.setObjectName("btnEdit")
        btn_sup_chk_change.clicked.connect(lambda: self._change_check_settlement_method(self.tbl_supplier_checks, is_purchase=True))
        self.btn_print_sup_checks = QPushButton("چاپ")
        self.btn_print_sup_checks.setObjectName("btnSecondary")
        self.btn_print_sup_checks.clicked.connect(
            lambda: self._print_detail_table(
                self.tbl_supplier_checks,
                "checks",
                "گزارش چک‌های پرداختی تأمین‌کننده",
                getattr(self, "lbl_selected_supplier_banner", None),
            )
        )
        sc_bar.addWidget(btn_sup_chk_clear)
        sc_bar.addWidget(btn_sup_chk_bounce)
        sc_bar.addWidget(btn_sup_chk_change)
        sc_bar.addWidget(self.btn_print_sup_checks)
        sc_bar.addStretch(1)
        v_sc.addLayout(sc_bar)
        self.supplier_detail_tabs.addTab(tab_sc, "چکی")

        tab_si = QWidget()
        v_si = QVBoxLayout(tab_si)
        self.tbl_supplier_installments = self._create_table(
            ["شناسه قسط", "شناسه فاکتور خرید", "شماره قسط", "سررسید", "مبلغ قسط (تومان)", "پرداختی (تومان)", "مانده قسط (تومان)", "وضعیت", "تاریخ پرداخت"]
        )
        self.tbl_supplier_installments.setMinimumHeight(220)
        self.tbl_supplier_installments.itemSelectionChanged.connect(self._on_supplier_installment_selected)
        v_si.addWidget(self.tbl_supplier_installments)

        sup_pay_bar = QHBoxLayout()
        self.pr_sup_inst_pay_amt = PriceInput(self.db)
        self.dt_sup_inst_pay_date = JalaliDateEdit(default_today=True)
        self.ed_sup_inst_pay_note = SmartLineEdit("")
        self.ed_sup_inst_pay_note.setPlaceholderText("یادداشت پرداخت قسط به تأمین‌کننده...")
        self.btn_pay_sup_inst = QPushButton("✅ ثبت پرداخت قسط تأمین‌کننده")
        self.btn_pay_sup_inst.setObjectName("btnSuccess")
        self.btn_pay_sup_inst.clicked.connect(self._pay_selected_supplier_installment)
        sup_pay_bar.addWidget(QLabel("مبلغ پرداخت (تومان):"))
        sup_pay_bar.addWidget(self.pr_sup_inst_pay_amt)
        sup_pay_bar.addWidget(QLabel("تاریخ پرداخت:"))
        sup_pay_bar.addWidget(self.dt_sup_inst_pay_date)
        sup_pay_bar.addWidget(self.ed_sup_inst_pay_note, 1)
        self.btn_print_sup_inst = QPushButton("چاپ")
        self.btn_print_sup_inst.setObjectName("btnSecondary")
        self.btn_print_sup_inst.clicked.connect(
            lambda: self._print_detail_table(
                self.tbl_supplier_installments,
                "suppliers",
                "دفتر اقساط تأمین‌کننده",
                getattr(self, "lbl_selected_supplier_banner", None),
            )
        )
        sup_pay_bar.addWidget(self.btn_pay_sup_inst)
        sup_pay_bar.addWidget(self.btn_print_sup_inst)
        v_si.addLayout(sup_pay_bar)
        self.supplier_detail_tabs.addTab(tab_si, "اقساطی")

        v_ledger.addWidget(self.supplier_detail_tabs, 1)

        self.suppliers_subtabs.addTab(sub_sup_main, "🏭 مدیریت و فهرست تأمین‌کنندگان")
        self.suppliers_subtabs.addTab(sub_sup_ledger, "📑 سوابق خرید، اقساط و چک‌های تأمین‌کنندگان")
        layout.addWidget(self.suppliers_subtabs, 1)
        self._add_scrollable_tab(tab, "🏭 تأمین‌کنندگان")

    def _add_supplier(self):
        if not self._require_license_write_allowed():
            return
        name = self.ed_sup_name.text().strip()
        if not name:
            QMessageBox.warning(self, "خطا", "نام تأمین‌کننده را وارد کنید.")
            return
        try:
            self.db.add_supplier(
                name,
                self.ed_sup_phone.text().strip(),
                self.ed_sup_addr.text().strip(),
                "",
            )
            self.ed_sup_name.clear()
            self.ed_sup_phone.clear()
            self.ed_sup_addr.clear()
            self.selected_supplier_id = None
            self.refresh_all_data()
        except Exception as e:
            QMessageBox.critical(self, "خطا در ثبت تأمین‌کننده", str(e))

    def _on_supplier_selected(self):
        items = self.tbl_suppliers.selectedItems()
        if not items:
            return
        r = items[0].row()
        self.selected_supplier_id = int(self.tbl_suppliers.item(r, 0).text())
        try:
            with self.db.get_connection() as conn:
                rv_row = conn.execute(
                    "SELECT row_version FROM suppliers WHERE id=?", (self.selected_supplier_id,)
                ).fetchone()
                self._selected_supplier_row_version = int(rv_row["row_version"]) if rv_row else None
        except Exception:
            self._selected_supplier_row_version = None
        self.ed_sup_name.setText(self.tbl_suppliers.item(r, 1).text())
        phone = self.tbl_suppliers.item(r, 2).text()
        addr = self.tbl_suppliers.item(r, 3).text()
        self.ed_sup_phone.setText("" if phone == "-" else phone)
        self.ed_sup_addr.setText("" if addr == "-" else addr)

    def _on_sup_ledger_filter_changed(self):
        if not hasattr(self, "cb_sup_ledger_filter"):
            return
        sid = self.cb_sup_ledger_filter.currentData()
        try:
            detail = self.db.get_supplier_purchases_and_installments(sid)
            self._populate_supplier_detail_tables(detail)
        except Exception:
            pass

    def _populate_supplier_detail_tables(self, data: dict):
        sup = data.get("supplier") or {}
        if hasattr(self, "lbl_selected_supplier_banner"):
            if not sup:
                self.lbl_selected_supplier_banner.setText("نمایش فاکتورها، اقساط و چک‌های همه تأمین‌کنندگان")
            else:
                sname = sup.get("name") or "-"
                sphone = sup.get("phone") or "-"
                self.lbl_selected_supplier_banner.setText(
                    f"تأمین‌کننده انتخابی: {sname}   |   تلفن: {sphone}"
                )
        if hasattr(self, "tbl_supplier_batches"):
            b_rows = []
            for b in data.get("batches", []):
                tot_amt = int(b.get("total_amount") or 0)
                paid_amt = int(b.get("paid_amount") or 0)
                st_norm = normalize_settlement_status_label(
                    b.get("settlement_status") or "", b.get("payment_type") or "", paid_amt, tot_amt
                )
                sub_norm = resolve_detailed_settlement_subtype(
                    b.get("payment_type") or "", st_norm, b.get("settlement_subtype") or "", is_purchase=True
                )
                b_rows.append([
                    b.get("purchase_invoice_code") or b.get("batch_code") or "-",
                    b.get("invoice_number") or "-",
                    b.get("purchase_date") or "-",
                    b.get("product_label") or "-",
                    int(b.get("initial_qty") or 0),
                    f"{tot_amt:,}",
                    f"{paid_amt:,}",
                    sub_norm,
                    st_norm,
                ])
            self._populate_table_safely(self.tbl_supplier_batches, b_rows, highlight_col=8)
        if hasattr(self, "tbl_supplier_cash"):
            cash_rows = []
            for b in data.get("batches", []):
                ptype = str(b.get("payment_type") or "").lower()
                sub = str(b.get("settlement_subtype") or "")
                if ptype == "cash" or "نقد" in sub:
                    tot_amt = int(b.get("total_amount") or 0)
                    paid_amt = int(b.get("paid_amount") or 0)
                    st_norm = normalize_settlement_status_label(
                        b.get("settlement_status") or "", ptype, paid_amt, tot_amt
                    )
                    cash_rows.append([
                        b.get("purchase_invoice_code") or b.get("batch_code") or "-",
                        b.get("purchase_date") or "-",
                        b.get("supplier_name") or (sup.get("name") if sup else "-") or "-",
                        f"{tot_amt:,}",
                        f"{paid_amt:,}",
                        st_norm,
                    ])
            self._populate_table_safely(self.tbl_supplier_cash, cash_rows, highlight_col=5)
        if hasattr(self, "tbl_supplier_installments"):
            st_fa = {"pending": "در انتظار", "partial": "پرداخت جزئی", "paid": "پرداخت‌شده"}
            i_rows = []
            for ins in data.get("installments", []):
                due_v = int(ins.get("due_amount") or 0)
                paid_v = int(ins.get("paid_amount") or 0)
                rem_v = max(0, due_v - paid_v)
                i_rows.append([
                    int(ins["id"]),
                    ins.get("purchase_invoice_code") or "-",
                    int(ins.get("installment_no") or 1),
                    ins.get("due_date") or "-",
                    f"{due_v:,}",
                    f"{paid_v:,}",
                    f"{rem_v:,}",
                    st_fa.get(str(ins.get("status") or "pending"), str(ins.get("status") or "-")),
                    ins.get("paid_date") or "-",
                ])
            self._populate_table_safely(self.tbl_supplier_installments, i_rows, highlight_col=7)
        if hasattr(self, "tbl_supplier_checks"):
            st_fa_map = {"pending": "در انتظار وصول", "cleared": "وصول شده", "bounced": "برگشتی"}
            chk_source = data.get("checks")
            if chk_source is None:
                all_chk = self.db.list_checks(direction="payable")
                sup_id = sup.get("id")
                sup_name = sup.get("name")
                chk_source = [
                    ch for ch in all_chk
                    if not sup_id or ch.get("supplier_id") == sup_id or ch.get("party_name") == sup_name
                ]
            chk_rows = []
            for ch in chk_source:
                st_code = str(ch.get("status") or "pending")
                chk_rows.append([
                    int(ch["id"]),
                    ch.get("invoice_number") or "-",
                    ch.get("party_name") or "-",
                    f"{int(ch.get('amount') or 0):,}",
                    ch.get("due_date") or "-",
                    st_fa_map.get(st_code, st_code),
                    ch.get("cleared_date") or "-",
                ])
            self._populate_table_safely(self.tbl_supplier_checks, chk_rows, highlight_col=5)

    def _on_supplier_installment_selected(self):
        items = self.tbl_supplier_installments.selectedItems()
        if not items:
            self.selected_supplier_installment_id = None
            self._selected_supplier_installment_row_version = None
            return
        r = items[0].row()
        iid = int(self.tbl_supplier_installments.item(r, 0).text())
        self.selected_supplier_installment_id = iid
        with self.db.get_connection() as conn:
            row = conn.execute(
                "SELECT due_amount, paid_amount, row_version FROM supplier_installment_payments WHERE id=?",
                (iid,),
            ).fetchone()
        if row:
            self._selected_supplier_installment_row_version = int(row["row_version"] or 1)
            self.pr_sup_inst_pay_amt.set_value(max(0, int(row["due_amount"]) - int(row["paid_amount"])))

    def _pay_selected_supplier_installment(self):
        if not self._require_license_feature("supplier_installments"):
            return
        if not self._require_license_write_allowed():
            return
        if not getattr(self, "selected_supplier_installment_id", None):
            QMessageBox.warning(self, "انتخاب قسط", "ابتدا یک قسط را از جدول اقساط تأمین‌کننده انتخاب کنید.")
            return
        amt = self.pr_sup_inst_pay_amt.get_value()
        if amt <= 0:
            QMessageBox.warning(self, "مبلغ نامعتبر", "مبلغ پرداخت قسط باید بزرگ‌تر از صفر باشد.")
            return
        p_date = self.dt_sup_inst_pay_date.get_date() or self.get_today_date_str()
        op = str(self.active_employee.get("name") or "") if self.active_employee else "مدیر سیستم"
        try:
            self.db.pay_supplier_installment(
                self.selected_supplier_installment_id,
                amt,
                p_date,
                notes=self.ed_sup_inst_pay_note.text().strip(),
                operator_name=op,
                expected_row_version=getattr(self, "_selected_supplier_installment_row_version", None),
            )
            self.ed_sup_inst_pay_note.clear()
            self.refresh_all_data()
            QMessageBox.information(self, "پرداخت ثبت شد", "پرداخت قسط تأمین‌کننده ثبت و با فاکتور خرید همگام شد.")
        except Exception as exc:
            QMessageBox.critical(self, "خطا در ثبت پرداخت قسط", str(exc))

    def _update_supplier(self):
        if not self._require_license_write_allowed():
            return
        if not self.selected_supplier_id:
            QMessageBox.warning(
                self, "انتخاب تأمین‌کننده", "ابتدا یک تأمین‌کننده را از جدول انتخاب کنید."
            )
            return
        name = self.ed_sup_name.text().strip()
        if not name:
            QMessageBox.warning(self, "خطا", "نام تأمین‌کننده نمی‌تواند خالی باشد.")
            return
        expected_rv = getattr(self, "_selected_supplier_row_version", None)
        try:
            try:
                self.db.update_supplier(
                    self.selected_supplier_id,
                    name,
                    self.ed_sup_phone.text().strip(),
                    self.ed_sup_addr.text().strip(),
                    "",
                    expected_row_version=expected_rv,
                )
            except ConcurrencyConflictError as conflict:
                live = conflict.live_row
                choice = self._ask_concurrency_resolution(
                    "تعارض ویرایش هم‌زمان تأمین‌کننده",
                    conflict,
                    [f"نام زنده: {live.get('name', '')} | تلفن زنده: {live.get('phone', '')}"],
                )
                if choice == "reload":
                    self.refresh_all_data()
                    return
                if choice == "overwrite":
                    self.db.update_supplier(
                        self.selected_supplier_id,
                        name,
                        self.ed_sup_phone.text().strip(),
                        self.ed_sup_addr.text().strip(),
                        "",
                        expected_row_version=conflict.actual_version,
                    )
                else:
                    return
            self.refresh_all_data()
            QMessageBox.information(
                self, "ذخیره شد", "اطلاعات تأمین‌کننده با موفقیت اصلاح شد."
            )
        except Exception as e:
            QMessageBox.critical(self, "خطا در ویرایش", str(e))

    def _delete_supplier(self):
        if not self._require_license_write_allowed():
            return
        ids = self._selected_row_ids(self.tbl_suppliers)
        if not ids and self.selected_supplier_id:
            ids = [int(self.selected_supplier_id)]
        if not ids:
            QMessageBox.warning(
                self, "انتخاب تأمین‌کننده", "ابتدا یک یا چند تأمین‌کننده را از جدول انتخاب کنید."
            )
            return
        msg = QMessageBox(self)
        msg.setWindowTitle("حذف تأمین‌کننده")
        msg.setText(
            "نحوه حذف را انتخاب کنید. در حالت حفظ سوابق، نام تأمین‌کننده در اطلاعات خریدهای گذشته باقی می‌ماند."
        )
        btn_cancel = msg.addButton("انصراف", QMessageBox.RejectRole)
        msg.addButton("حذف تأمین‌کننده بدون حذف داده‌های مربوط به آن", QMessageBox.AcceptRole)
        btn_delete_all = msg.addButton("حذف تأمین‌کننده و داده‌های مربوط به آن", QMessageBox.DestructiveRole)
        _center_message_buttons(msg)
        msg.exec()
        clicked = msg.clickedButton()
        if clicked == btn_cancel or clicked is None:
            return
        try:
            self.db.delete_suppliers_batch(
                ids,
                delete_related_data=(clicked == btn_delete_all),
            )
            self.selected_supplier_id = None
            self.ed_sup_name.clear()
            self.ed_sup_phone.clear()
            self.ed_sup_addr.clear()
            self.refresh_all_data()
        except Exception as e:
            QMessageBox.warning(self, "خطا در حذف", str(e))

    # =========================================================================
    # ۷-ب. تب مشتریان و دفتر اقساط (REQ-14)
    # =========================================================================
    def _init_tab_customers(self):
        tab = QWidget()
        layout = QVBoxLayout(tab)
        layout.setContentsMargins(12, 10, 12, 10)
        layout.setSpacing(8)
        self.selected_customer_id = None
        self._selected_customer_row_version = None
        self.selected_installment_id = None
        self._selected_installment_row_version = None

        self.customers_subtabs = QTabWidget()

        # زیرتب ۱: ثبت و فهرست مشتریان
        sub_c_main = QWidget()
        v_main = QVBoxLayout(sub_c_main)
        v_main.setContentsMargins(8, 8, 8, 8)
        v_main.setSpacing(8)

        # کارت‌های شاخص کلیدی مشتریان (KPIs) در بالای صفحه (REQ-10)
        cust_kpi_grid = QGridLayout()
        self.lbl_cust_kpi_total = self._make_stat_card(cust_kpi_grid, 0, 0, "تعداد کل مشتریان", "0", "primary")
        self.lbl_cust_kpi_debt = self._make_stat_card(cust_kpi_grid, 0, 1, "مجموع مانده بدهی مشتریان (تومان)", "0", "danger")
        self.lbl_cust_kpi_overdue = self._make_stat_card(cust_kpi_grid, 0, 2, "اقساط معوق / سررسید گذشته", "0", "warning")
        self.lbl_cust_kpi_checks = self._make_stat_card(cust_kpi_grid, 0, 3, "چک‌های مشتریان در انتظار وصول", "0", "info")
        v_main.addLayout(cust_kpi_grid)

        gb_cust = QGroupBox("ثبت، ویرایش و مدیریت حساب مشتریان")
        v_cust = QVBoxLayout(gb_cust)
        grid_cust = QGridLayout()
        grid_cust.setHorizontalSpacing(10)
        grid_cust.setVerticalSpacing(8)
        self.ed_cust_name = SmartLineEdit("")
        self.ed_cust_name.setPlaceholderText("نام و نام خانوادگی مشتری...")
        self.ed_cust_phone = SmartLineEdit("")
        self.ed_cust_phone.setPlaceholderText("شماره تماس (مثلاً ۰۹۱۲...)...")
        self.ed_cust_nid = SmartLineEdit("")
        self.ed_cust_nid.setPlaceholderText("کد ملی / شناسه (اختیاری)...")
        self.ed_cust_addr = SmartLineEdit("")
        self.ed_cust_addr.setPlaceholderText("آدرس...")
        self.ed_cust_notes = SmartLineEdit("")
        self.ed_cust_notes.setPlaceholderText("توضیحات...")
        grid_cust.addWidget(QLabel("نام مشتری:"), 0, 0)
        grid_cust.addWidget(self.ed_cust_name, 0, 1)
        grid_cust.addWidget(QLabel("شماره تماس:"), 0, 2)
        grid_cust.addWidget(self.ed_cust_phone, 0, 3)
        grid_cust.addWidget(QLabel("کد ملی:"), 0, 4)
        grid_cust.addWidget(self.ed_cust_nid, 0, 5)
        grid_cust.addWidget(QLabel("آدرس:"), 1, 0)
        grid_cust.addWidget(self.ed_cust_addr, 1, 1)
        grid_cust.addWidget(QLabel("توضیحات:"), 1, 2)
        grid_cust.addWidget(self.ed_cust_notes, 1, 3, 1, 3)
        for col in (1, 3, 5):
            grid_cust.setColumnStretch(col, 1)
        v_cust.addLayout(grid_cust)

        btn_cust_row = QHBoxLayout()
        btn_clr_cust = QPushButton("پاک کردن فرم")
        btn_clr_cust.setObjectName("btnSecondary")
        btn_clr_cust.clicked.connect(self._clear_customer_form)
        btn_add_cust = QPushButton("➕ افزودن مشتری")
        btn_add_cust.clicked.connect(self._add_customer)
        btn_edit_cust = QPushButton("✏️ ویرایش مشتری")
        btn_edit_cust.setObjectName("btnSuccess")
        btn_edit_cust.clicked.connect(self._update_customer)
        btn_del_cust = QPushButton("🗑️ حذف مشتری")
        btn_del_cust.setObjectName("btnDanger")
        btn_del_cust.setToolTip("حذف مشتری از فهرست مشتریان")
        btn_del_cust.clicked.connect(self._delete_customer)
        btn_cust_row.addWidget(btn_clr_cust)
        btn_cust_row.addWidget(btn_add_cust)
        btn_cust_row.addWidget(btn_edit_cust)
        btn_cust_row.addWidget(btn_del_cust)
        btn_cust_row.addStretch()
        v_cust.addLayout(btn_cust_row)
        v_main.addWidget(gb_cust)

        self.tbl_customers = self._create_table(
            [
                "شناسه",
                "نام مشتری",
                "شماره تماس",
                "کد ملی",
                "آدرس",
                "تعداد خرید",
                "جمع کل خرید (تومان)",
                "مجموع پرداختی (تومان)",
                "مانده بدهی (تومان)",
                "اقساط معوق",
                "چک در انتظار وصول",
            ]
        )
        self.tbl_customers.setMinimumHeight(290)
        self.tbl_customers.itemSelectionChanged.connect(self._on_customer_selected)
        self._add_table_search(btn_cust_row, self.tbl_customers, "customers", "🔍 جست‌وجو در مشتریان (نام، تلفن، کد ملی)...")
        v_main.addWidget(self.tbl_customers, 1)

        # زیرتب ۲: دفتر اقساط، فاکتورها و چک‌های مشتریان (REQ-06, REQ-15A)
        sub_c_ledger = QWidget()
        v_c_ledger = QVBoxLayout(sub_c_ledger)
        v_c_ledger.setContentsMargins(8, 8, 8, 8)
        v_c_ledger.setSpacing(8)
        cust_flt_row = QHBoxLayout()
        cust_flt_row.setSpacing(8)
        cust_flt_row.addWidget(QLabel("مشتری:"))
        self.cb_cust_ledger_filter = SearchableComboBox()
        self.cb_cust_ledger_filter.addItem("همه", None)
        self.cb_cust_ledger_filter.setMinimumWidth(220)
        self.cb_cust_ledger_filter.currentIndexChanged.connect(self._on_cust_ledger_filter_changed)
        cust_flt_row.addWidget(self.cb_cust_ledger_filter)
        self.lbl_selected_customer_banner = QLabel("نمایش سوابق همه مشتریان")
        self.lbl_selected_customer_banner.setObjectName("reportSummary")
        cust_flt_row.addWidget(self.lbl_selected_customer_banner, 1)
        v_c_ledger.addLayout(cust_flt_row)
        gb_ledger = QGroupBox("سوابق، اقساط و چک‌های مشتریان")
        v_ledger = QVBoxLayout(gb_ledger)
        self.cust_detail_tabs = QTabWidget()

        tab_csales = QWidget()
        v_sales = QVBoxLayout(tab_csales)
        self.tbl_cust_sales = self._create_table(
            ["شناسه فاکتور فروش", "تاریخ فروش", "کالا", "تعداد", "مبلغ کل (تومان)", "پرداختی (تومان)", "نوع فروش", "وضعیت تسویه"]
        )
        self.tbl_cust_sales.setMinimumHeight(220)
        v_sales.addWidget(self.tbl_cust_sales)
        cs_bar = QHBoxLayout()
        self.btn_print_cust_sales = QPushButton("🖨️ چاپ")
        self.btn_print_cust_sales.setObjectName("btnPurple")
        self.btn_print_cust_sales.clicked.connect(
            lambda: self._print_detail_table(
                self.tbl_cust_sales,
                "customers",
                "گزارش فاکتورهای مشتری",
                getattr(self, "lbl_selected_customer_banner", None),
            )
        )
        cs_bar.addWidget(self.btn_print_cust_sales)
        cs_bar.addStretch(1)
        v_sales.addLayout(cs_bar)
        self.cust_detail_tabs.addTab(tab_csales, "فاکتورها")

        tab_ccash = QWidget()
        v_ccash = QVBoxLayout(tab_ccash)
        self.tbl_cust_cash = self._create_table(
            ["شناسه فاکتور فروش", "تاریخ فروش", "مشتری", "مبلغ کل (تومان)", "پرداختی (تومان)", "وضعیت تسویه"]
        )
        self.tbl_cust_cash.setMinimumHeight(220)
        v_ccash.addWidget(self.tbl_cust_cash)
        ccash_bar = QHBoxLayout()
        self.btn_print_cust_cash = QPushButton("چاپ")
        self.btn_print_cust_cash.setObjectName("btnPurple")
        self.btn_print_cust_cash.clicked.connect(
            lambda: self._print_detail_table(
                self.tbl_cust_cash,
                "sales",
                "گزارش خریدهای نقدی مشتری",
                getattr(self, "lbl_selected_customer_banner", None),
            )
        )
        ccash_bar.addWidget(self.btn_print_cust_cash)
        ccash_bar.addStretch(1)
        v_ccash.addLayout(ccash_bar)
        self.cust_detail_tabs.addTab(tab_ccash, "نقدی")

        tab_cchk = QWidget()
        v_cchk = QVBoxLayout(tab_cchk)
        self.tbl_cust_checks = self._create_table(
            ["شناسه چک", "شناسه فاکتور فروش", "مبلغ چک (تومان)", "سررسید چک", "وضعیت چک", "تاریخ وصول", "توضیحات"]
        )
        self.tbl_cust_checks.setMinimumHeight(220)
        v_cchk.addWidget(self.tbl_cust_checks)
        chk_bar = QHBoxLayout()
        btn_cust_chk_clear = QPushButton("✅ وصول شد")
        btn_cust_chk_clear.setObjectName("btnSuccess")
        btn_cust_chk_clear.clicked.connect(lambda: self._update_selected_check_status(self.tbl_cust_checks, "cleared"))
        btn_cust_chk_bounce = QPushButton("❌ برگشت خورد")
        btn_cust_chk_bounce.setObjectName("btnDanger")
        btn_cust_chk_bounce.clicked.connect(lambda: self._update_selected_check_status(self.tbl_cust_checks, "bounced"))
        btn_cust_chk_change = QPushButton("🔄 تغییر وضعیت / روش پرداخت")
        btn_cust_chk_change.setObjectName("btnEdit")
        btn_cust_chk_change.clicked.connect(lambda: self._change_check_settlement_method(self.tbl_cust_checks, is_purchase=False))
        self.btn_print_cust_checks = QPushButton("چاپ")
        self.btn_print_cust_checks.setObjectName("btnSecondary")
        self.btn_print_cust_checks.clicked.connect(
            lambda: self._print_detail_table(
                self.tbl_cust_checks,
                "checks",
                "گزارش چک‌های مشتری",
                getattr(self, "lbl_selected_customer_banner", None),
            )
        )
        chk_bar.addWidget(btn_cust_chk_clear)
        chk_bar.addWidget(btn_cust_chk_bounce)
        chk_bar.addWidget(btn_cust_chk_change)
        chk_bar.addWidget(self.btn_print_cust_checks)
        chk_bar.addStretch(1)
        v_cchk.addLayout(chk_bar)
        self.cust_detail_tabs.addTab(tab_cchk, "چکی")

        tab_cinst = QWidget()
        v_inst = QVBoxLayout(tab_cinst)
        self.tbl_cust_installments = self._create_table(
            ["شناسه قسط", "شناسه فاکتور فروش", "شماره قسط", "سررسید", "مبلغ قسط (تومان)", "پرداختی (تومان)", "مانده قسط (تومان)", "وضعیت", "تاریخ پرداخت"]
        )
        self.tbl_cust_installments.setMinimumHeight(220)
        self.tbl_cust_installments.itemSelectionChanged.connect(self._on_installment_selected)
        v_inst.addWidget(self.tbl_cust_installments)

        pay_bar = QHBoxLayout()
        self.pr_inst_pay_amt = PriceInput(self.db)
        self.dt_inst_pay_date = JalaliDateEdit(default_today=True)
        self.ed_inst_pay_note = SmartLineEdit("")
        self.ed_inst_pay_note.setPlaceholderText("یادداشت پرداخت قسط...")
        self.btn_pay_inst = QPushButton("✅ ثبت پرداخت قسط")
        self.btn_pay_inst.setObjectName("btnSuccess")
        self.btn_pay_inst.clicked.connect(self._pay_selected_installment)
        pay_bar.addWidget(QLabel("مبلغ پرداخت (تومان):"))
        pay_bar.addWidget(self.pr_inst_pay_amt)
        pay_bar.addWidget(QLabel("تاریخ پرداخت:"))
        pay_bar.addWidget(self.dt_inst_pay_date)
        pay_bar.addWidget(self.ed_inst_pay_note, 1)
        self.btn_print_cust_inst = QPushButton("چاپ")
        self.btn_print_cust_inst.setObjectName("btnSecondary")
        self.btn_print_cust_inst.clicked.connect(
            lambda: self._print_detail_table(
                self.tbl_cust_installments,
                "customers",
                "دفتر اقساط مشتری",
                getattr(self, "lbl_selected_customer_banner", None),
            )
        )
        pay_bar.addWidget(self.btn_pay_inst)
        pay_bar.addWidget(self.btn_print_cust_inst)
        v_inst.addLayout(pay_bar)
        self.cust_detail_tabs.addTab(tab_cinst, "اقساطی")

        v_ledger.addWidget(self.cust_detail_tabs)
        v_c_ledger.addWidget(gb_ledger, 1)

        self.customers_subtabs.addTab(sub_c_main, "👥 فهرست و ثبت مشتریان")
        self.customers_subtabs.addTab(sub_c_ledger, "📅 دفتر اقساط، فاکتورها و چک‌ها")
        layout.addWidget(self.customers_subtabs, 1)
        self._add_scrollable_tab(tab, "🤝 مشتریان")

    def _clear_customer_form(self):
        self.selected_customer_id = None
        self._selected_customer_row_version = None
        self.selected_installment_id = None
        self._selected_installment_row_version = None
        self.ed_cust_name.clear()
        self.ed_cust_phone.clear()
        self.ed_cust_nid.clear()
        self.ed_cust_addr.clear()
        self.ed_cust_notes.clear()
        self.tbl_customers.clearSelection()

    def _add_customer(self):
        if not self._require_license_write_allowed():
            return
        name = self.ed_cust_name.text().strip()
        if not name:
            QMessageBox.warning(self, "خطا", "نام مشتری را وارد کنید.")
            return
        op = str(self.active_employee.get("name") or "") if self.active_employee else "مدیر سیستم"
        try:
            self.db.add_customer(
                name,
                phone=self.ed_cust_phone.text().strip(),
                national_id=self.ed_cust_nid.text().strip(),
                address=self.ed_cust_addr.text().strip(),
                notes=self.ed_cust_notes.text().strip(),
                operator_name=op,
            )
            self._clear_customer_form()
            self.refresh_all_data()
        except Exception as exc:
            QMessageBox.critical(self, "خطا در ثبت مشتری", str(exc))

    def _on_customer_selected(self):
        items = self.tbl_customers.selectedItems()
        if not items:
            return
        r = items[0].row()
        cid = int(self.tbl_customers.item(r, 0).text())
        self.selected_customer_id = cid
        data = self.db.get_customer_sales_and_installments(cid)
        cust = data.get("customer") or {}
        self._selected_customer_row_version = int(cust.get("row_version") or 1)
        self.ed_cust_name.setText(str(cust.get("name") or ""))
        self.ed_cust_phone.setText(str(cust.get("phone") or ""))
        self.ed_cust_nid.setText(str(cust.get("national_id") or ""))
        self.ed_cust_addr.setText(str(cust.get("address") or ""))
        self.ed_cust_notes.setText(str(cust.get("notes") or ""))

    def _on_cust_ledger_filter_changed(self):
        if not hasattr(self, "cb_cust_ledger_filter"):
            return
        cid = self.cb_cust_ledger_filter.currentData()
        try:
            self._populate_customer_detail_tables(self.db.get_customer_sales_and_installments(cid))
        except Exception:
            pass

    def _populate_customer_detail_tables(self, data: dict):
        cust = data.get("customer") or {}
        if hasattr(self, "lbl_selected_customer_banner"):
            if not cust:
                self.lbl_selected_customer_banner.setText("نمایش فاکتورها، اقساط و چک‌های همه مشتریان")
            else:
                cname = cust.get("name") or "-"
                cphone = cust.get("phone") or "-"
                self.lbl_selected_customer_banner.setText(
                    f"مشتری انتخابی: {cname}   |   تلفن: {cphone}"
                )
        sales_rows = []
        for s in data.get("sales", []):
            tot_amt = int(s.get("total_amount") or 0)
            paid_amt = int(s.get("paid_amount") or 0)
            st_norm = normalize_settlement_status_label(
                s.get("settlement_status") or "", s.get("payment_type") or "", paid_amt, tot_amt
            )
            sub_norm = resolve_detailed_settlement_subtype(
                s.get("payment_type") or "", st_norm, s.get("settlement_subtype") or ""
            )
            sales_rows.append([
                s.get("invoice_number") or "-",
                s.get("sale_datetime") or "-",
                s.get("product_label") or "-",
                int(s.get("qty") or 0),
                f"{tot_amt:,}",
                f"{paid_amt:,}",
                sub_norm,
                st_norm,
            ])
        self._populate_table_safely(self.tbl_cust_sales, sales_rows)
        if hasattr(self, "tbl_cust_cash"):
            cash_rows = []
            for s in data.get("sales", []):
                ptype = str(s.get("payment_type") or "").lower()
                sub = str(s.get("settlement_subtype") or "")
                if ptype == "cash" or "نقد" in sub:
                    tot_amt = int(s.get("total_amount") or 0)
                    paid_amt = int(s.get("paid_amount") or 0)
                    st_norm = normalize_settlement_status_label(
                        s.get("settlement_status") or "", ptype, paid_amt, tot_amt
                    )
                    cash_rows.append([
                        s.get("invoice_number") or "-",
                        s.get("sale_datetime") or "-",
                        s.get("customer_name") or (cust.get("name") if cust else "-") or "-",
                        f"{tot_amt:,}",
                        f"{paid_amt:,}",
                        st_norm,
                    ])
            self._populate_table_safely(self.tbl_cust_cash, cash_rows, highlight_col=5)

        today = self.get_today_date_str()[:10]
        inst_rows = []
        for ip in data.get("installments", []):
            due_amt = int(ip.get("due_amount") or 0)
            paid_amt = int(ip.get("paid_amount") or 0)
            rem_amt = max(0, due_amt - paid_amt)
            raw_st = str(ip.get("status") or "pending")
            due_d = str(ip.get("due_date") or "")
            if raw_st == "paid":
                st_fa = "پرداخت‌شده"
            elif today and due_d[:10] < today:
                st_fa = "معوق (گذشته از سررسید)"
            elif raw_st == "partial":
                st_fa = "پرداخت جزئی"
            else:
                st_fa = "در انتظار سررسید"
            inst_rows.append([
                int(ip["id"]),
                ip.get("invoice_number") or "-",
                int(ip.get("installment_no") or 1),
                due_d or "-",
                f"{due_amt:,}",
                f"{paid_amt:,}",
                f"{rem_amt:,}",
                st_fa,
                ip.get("paid_date") or "-",
            ])
        self._populate_table_safely(self.tbl_cust_installments, inst_rows)
        self.selected_installment_id = None
        self._selected_installment_row_version = None

        if hasattr(self, "tbl_cust_checks"):
            st_fa_map = {"pending": "در انتظار وصول", "cleared": "وصول شده", "bounced": "برگشتی"}
            chk_rows = []
            for ch in data.get("checks", []):
                st_code = str(ch.get("status") or "pending")
                chk_rows.append([
                    int(ch["id"]),
                    ch.get("invoice_number") or "-",
                    f"{int(ch.get('amount') or 0):,}",
                    ch.get("due_date") or "-",
                    st_fa_map.get(st_code, st_code),
                    ch.get("cleared_date") or "-",
                    ch.get("notes") or "-",
                ])
            self._populate_table_safely(self.tbl_cust_checks, chk_rows, highlight_col=4)

    def _update_selected_check_status(self, table: QTableWidget, new_status: str):
        if not self._require_license_write_allowed():
            return
        if not self._require_license_feature("checks_manage"):
            return
        items = table.selectedItems() if table is not None else []
        if not items:
            QMessageBox.warning(self, "انتخاب چک", "ابتدا یک چک را از جدول انتخاب کنید.")
            return
        r = items[0].row()
        cid = int(table.item(r, 0).text())
        op = str(self.active_employee.get("name") or "") if self.active_employee else "مدیر سیستم"
        c_date = self.get_today_date_str() if new_status == "cleared" else ""
        try:
            self.db.update_check_status(cid, new_status, cleared_date=c_date, operator_name=op)
            self.refresh_all_data()
        except Exception as exc:
            QMessageBox.warning(self, "خطا در تغییر وضعیت چک", str(exc))

    def _change_check_settlement_method(self, table: QTableWidget, *, is_purchase: bool = False):
        """Allow post-bounce/check re-settlement or switching both status and payment method (REQ-01 1-ت)."""
        if not self._require_license_write_allowed():
            return
        if not self._require_license_feature("checks_manage"):
            return
        items = table.selectedItems() if table is not None else []
        if not items:
            QMessageBox.warning(self, "انتخاب چک", "ابتدا یک چک را از جدول انتخاب کنید.")
            return
        r = items[0].row()
        cid = int(table.item(r, 0).text())
        inv_no = str(table.item(r, 1).text() if table.item(r, 1) else "").strip()
        amt_col = 3 if is_purchase else 2
        try:
            chk_amt = int(str(table.item(r, amt_col).text() or "0").replace(",", "").replace("٬", ""))
        except Exception:
            chk_amt = 0
        dlg = SettlementConfigDialog(
            self.db,
            total_amount=max(0, chk_amt),
            settlement_status="تسویه شده",
            settlement_subtype="نقدی",
            paid_amount=max(0, chk_amt),
            is_purchase=is_purchase,
            parent=self,
        )
        if dlg.exec() != QDialog.Accepted:
            return
        res = dlg.get_result()
        op = str(self.active_employee.get("name") or "") if self.active_employee else "مدیر سیستم"
        try:
            self.db.change_check_settlement_method(
                cid,
                invoice_number=inv_no,
                is_purchase=is_purchase,
                settlement_status=str(res.get("settlement_status") or "تسویه شده"),
                settlement_subtype=str(res.get("settlement_subtype") or "نقدی"),
                payment_type=str(res.get("payment_type") or "cash"),
                paid_amount=int(res.get("paid_amount") or 0),
                cleared_date=self.get_today_date_str(),
                operator_name=op,
            )
            self.refresh_all_data()
        except Exception as exc:
            QMessageBox.warning(self, "خطا در تغییر وضعیت چک", str(exc))

    def _update_customer(self):
        if not self._require_license_write_allowed():
            return
        if not self.selected_customer_id:
            QMessageBox.warning(self, "انتخاب مشتری", "ابتدا یک مشتری را از جدول انتخاب کنید.")
            return
        name = self.ed_cust_name.text().strip()
        if not name:
            QMessageBox.warning(self, "خطا", "نام مشتری نمی‌تواند خالی باشد.")
            return
        op = str(self.active_employee.get("name") or "") if self.active_employee else "مدیر سیستم"
        try:
            try:
                self.db.update_customer(
                    self.selected_customer_id,
                    name,
                    phone=self.ed_cust_phone.text().strip(),
                    national_id=self.ed_cust_nid.text().strip(),
                    address=self.ed_cust_addr.text().strip(),
                    notes=self.ed_cust_notes.text().strip(),
                    operator_name=op,
                    expected_row_version=self._selected_customer_row_version,
                )
            except ConcurrencyConflictError as conflict:
                choice = self._ask_concurrency_resolution("تعارض ویرایش هم‌زمان مشتری", conflict)
                if choice == "reload":
                    self.refresh_all_data()
                    return
                if choice == "overwrite":
                    self.db.update_customer(
                        self.selected_customer_id,
                        name,
                        phone=self.ed_cust_phone.text().strip(),
                        national_id=self.ed_cust_nid.text().strip(),
                        address=self.ed_cust_addr.text().strip(),
                        notes=self.ed_cust_notes.text().strip(),
                        operator_name=op,
                        expected_row_version=conflict.actual_version,
                    )
                else:
                    return
            self.refresh_all_data()
            QMessageBox.information(self, "ذخیره شد", "اطلاعات مشتری با موفقیت ویرایش شد.")
        except Exception as exc:
            QMessageBox.critical(self, "خطا در ویرایش مشتری", str(exc))

    def _delete_customer(self):
        if not self._require_license_write_allowed():
            return
        ids = self._selected_row_ids(self.tbl_customers)
        if not ids and self.selected_customer_id:
            ids = [int(self.selected_customer_id)]
        if not ids:
            QMessageBox.warning(self, "انتخاب مشتری", "ابتدا یک یا چند مشتری را از جدول انتخاب کنید.")
            return
        msg = QMessageBox(self)
        msg.setLayoutDirection(Qt.RightToLeft)
        msg.setWindowTitle("حذف مشتری")
        msg.setText(
            "نحوه حذف را انتخاب کنید. در حالت حفظ سوابق، فاکتورها و اقساط گذشته در سیستم باقی می‌مانند."
        )
        btn_cancel = msg.addButton("انصراف", QMessageBox.RejectRole)
        msg.addButton("حذف مشتری بدون حذف داده‌های مربوط به آن", QMessageBox.AcceptRole)
        btn_delete_all = msg.addButton("حذف مشتری و داده‌های مربوط به آن", QMessageBox.DestructiveRole)
        _center_message_buttons(msg)
        apply_dialog_theme(msg, is_dark=(self.db.cfg.get("theme", "light") == "dark"))
        msg.exec()
        clicked = msg.clickedButton()
        if clicked == btn_cancel or clicked is None:
            return
        try:
            self.db.delete_customers_batch(ids, delete_related_data=(clicked == btn_delete_all))
            self._clear_customer_form()
            self.refresh_all_data()
        except Exception as exc:
            QMessageBox.warning(self, "خطا در حذف مشتری", str(exc))

    def _on_installment_selected(self):
        items = self.tbl_cust_installments.selectedItems()
        if not items:
            self.selected_installment_id = None
            self._selected_installment_row_version = None
            return
        r = items[0].row()
        iid = int(self.tbl_cust_installments.item(r, 0).text())
        self.selected_installment_id = iid
        with self.db.get_connection() as conn:
            row = conn.execute(
                "SELECT due_amount, paid_amount, row_version FROM installment_payments WHERE id=?",
                (iid,),
            ).fetchone()
        if row:
            self._selected_installment_row_version = int(row["row_version"] or 1)
            rem = max(0, int(row["due_amount"]) - int(row["paid_amount"]))
            self.pr_inst_pay_amt.set_value(rem)

    def _pay_selected_installment(self):
        if not self._require_license_feature("installments"):
            return
        if not self._require_license_write_allowed():
            return
        if not self.selected_installment_id:
            QMessageBox.warning(self, "انتخاب قسط", "ابتدا یک قسط را از جدول اقساط مشتری انتخاب کنید.")
            return
        amt = self.pr_inst_pay_amt.get_value()
        if amt <= 0:
            QMessageBox.warning(self, "مبلغ نامعتبر", "مبلغ پرداخت قسط باید بزرگ‌تر از صفر باشد.")
            return
        p_date = self.dt_inst_pay_date.get_date() or self.get_today_date_str()
        op = str(self.active_employee.get("name") or "") if self.active_employee else "مدیر سیستم"
        try:
            self.db.pay_installment(
                self.selected_installment_id,
                amt,
                p_date,
                notes=self.ed_inst_pay_note.text().strip(),
                operator_name=op,
                expected_row_version=self._selected_installment_row_version,
            )
            self.ed_inst_pay_note.clear()
            self.refresh_all_data()
            QMessageBox.information(self, "پرداخت ثبت شد", "پرداخت قسط با موفقیت ثبت و با فاکتور همگام‌سازی شد.")
        except ConcurrencyConflictError as conflict:
            QMessageBox.warning(
                self,
                "تغییر هم‌زمان قسط",
                f"{conflict.message_fa}\nاطلاعات دفتر اقساط برای جلوگیری از ثبت تکراری بازخوانی شد.",
            )
            self.refresh_all_data()
        except Exception as exc:
            QMessageBox.warning(self, "خطا در ثبت پرداخت قسط", str(exc))

    def _refresh_customers_table(self):
        if not hasattr(self, "tbl_customers"):
            return
        today = self.get_today_date_str()[:10]
        rows = self.db.list_customers_with_ledgers(today_str=today)
        tot_debt = sum(int(r.get("remaining_debt") or 0) for r in rows)
        tot_overdue = sum(int(r.get("overdue_count") or 0) for r in rows)
        tot_pend_chk = sum(int(r.get("pending_checks_amount") or 0) for r in rows)
        tot_pend_chk_cnt = sum(int(r.get("pending_checks_count") or 0) for r in rows)
        if hasattr(self, "lbl_cust_kpi_total"):
            self.lbl_cust_kpi_total.setText(f"{len(rows):,}")
        if hasattr(self, "lbl_cust_kpi_debt"):
            self.lbl_cust_kpi_debt.setText(f"{tot_debt:,}")
            self.lbl_cust_kpi_debt.setStyleSheet(
                "color: #dc2626; font-size: 17px; font-weight: bold;"
                if tot_debt > 0 else "font-size: 17px; font-weight: bold;"
            )
        if hasattr(self, "lbl_cust_kpi_overdue"):
            self.lbl_cust_kpi_overdue.setText(f"{tot_overdue:,}")
            self.lbl_cust_kpi_overdue.setStyleSheet(
                "color: #dc2626; font-size: 17px; font-weight: bold;"
                if tot_overdue > 0 else "font-size: 17px; font-weight: bold;"
            )
        if hasattr(self, "lbl_cust_kpi_checks"):
            self.lbl_cust_kpi_checks.setText(f"{tot_pend_chk_cnt} چک ({tot_pend_chk:,} ت)")
        data = [
            [
                r["id"],
                r["name"],
                r.get("phone") or "-",
                r.get("national_id") or "-",
                r.get("address") or "-",
                int(r.get("invoice_count") or 0),
                f"{int(r.get('total_purchases') or 0):,}",
                f"{int(r.get('total_paid') or 0):,}",
                f"{int(r.get('remaining_debt') or 0):,}",
                int(r.get("overdue_count") or 0),
                f"{int(r.get('pending_checks_count') or 0)} ({int(r.get('pending_checks_amount') or 0):,})",
            ]
            for r in rows
        ]
        self._populate_table_safely(self.tbl_customers, data)
        ledger_cid = (
            self.cb_cust_ledger_filter.currentData()
            if hasattr(self, "cb_cust_ledger_filter")
            else self.selected_customer_id
        )
        try:
            self._populate_customer_detail_tables(self.db.get_customer_sales_and_installments(ledger_cid))
        except Exception:
            pass

    # =========================================================================
    # ۸. تب گزارش‌های جامع (بند ۳، ۹، ۱۰، ۱۳: ستون‌های کامل + نام‌گذاری خودکار RYYYYMMDD_N)
    # =========================================================================
    def _init_tab_reports(self):
        tab = QWidget()
        layout = QVBoxLayout(tab)

        gb_flt = QGroupBox(
            "فیلترهای هوشمند گزارش (با تغییر هر فیلتر، جدول گزارش بلافاصله بروزرسانی می‌شود)"
        )
        grid = QGridLayout(gb_flt)

        self.cb_rep_type = QComboBox()
        self._sync_reports_tab_combo()

        self.cb_rep_preset = QComboBox()
        self.cb_rep_preset.addItems(
            [
                "همه زمان‌ها",
                "امروز",
                "دیروز",
                "هفته گذشته",
                "یک ماه گذشته",
                "سال گذشته",
                "بازه انتخابی دستی",
            ]
        )
        self.cb_rep_preset.setCurrentText("همه زمان‌ها")

        self.dt_rep_from = JalaliDateEdit(default_today=False)
        self.dt_rep_from.set_date("1405/01/01")
        self.dt_rep_to = JalaliDateEdit(default_today=True)

        self.cb_rep_emp = SearchableComboBox()
        self.cb_rep_emp.setEditable(False)
        self.cb_rep_cat = SearchableComboBox()
        self.cb_rep_cat.setEditable(False)
        report_categories = (
            list(self.catalog_config.get("categories") or [])
        )
        self.cb_rep_cat.addItems(["همه دسته‌ها"] + report_categories)
        self.ed_rep_search = SmartLineEdit(
            "جست‌وجوی کد کالا، دسته‌بندی، زیرگروه (مثلاً کیبورد)، برند، مدل، فاکتور..."
        )
        self.cb_rep_sort = QComboBox()
        self.cb_rep_sort.addItem("آخرین ویرایش / ایجاد", "activity_desc")
        self.cb_rep_sort.addItem("اولین ویرایش / ایجاد", "activity_asc")
        self.cb_rep_sort.addItem("تاریخ تراکنش: جدیدترین", "transaction_desc")
        self.cb_rep_sort.addItem("تاریخ تراکنش: قدیمی‌ترین", "transaction_asc")
        self.cb_rep_sort.addItem("مبلغ / قیمت: بیشترین", "amount_desc")
        self.cb_rep_sort.addItem("مبلغ / قیمت: کمترین", "amount_asc")
        self.cb_rep_sort.addItem("وضعیت تسویه", "settlement_asc")
        self.cb_rep_sort.addItem("دسته‌بندی", "category_asc")
        self.cb_rep_sort.addItem("کاربر / مسئول", "user_asc")

        btn_exp_excel = QPushButton("📥 خروجی اکسل از این گزارش")
        btn_exp_excel.setObjectName("btnSuccess")
        btn_exp_excel.setToolTip(
            "ذخیره گزارش فعلی با تمامی ستون‌ها در فایل اکسل با نام‌گذاری خودکار روزانه"
        )
        btn_exp_excel.clicked.connect(self._export_current_report)

        grid.addWidget(QLabel("نوع گزارش:"), 0, 0)
        grid.addWidget(self.cb_rep_type, 0, 1)
        grid.addWidget(QLabel("بازه زمانی:"), 0, 2)
        grid.addWidget(self.cb_rep_preset, 0, 3)
        grid.addWidget(QLabel("از تاریخ:"), 0, 4)
        grid.addWidget(self.dt_rep_from, 0, 5)
        grid.addWidget(QLabel("تا تاریخ:"), 0, 6)
        grid.addWidget(self.dt_rep_to, 0, 7)

        grid.addWidget(QLabel("کاربر:"), 1, 0)
        grid.addWidget(self.cb_rep_emp, 1, 1)
        grid.addWidget(QLabel("دسته‌بندی:"), 1, 2)
        grid.addWidget(self.cb_rep_cat, 1, 3)
        grid.addWidget(QLabel("مرتب‌سازی بر اساس:"), 1, 4)
        grid.addWidget(self.cb_rep_sort, 1, 5, 1, 2)
        grid.addWidget(btn_exp_excel, 1, 7)

        layout.addWidget(gb_flt)

        self.lbl_rep_totals = QLabel("خلاصه مالی گزارش:")
        self.lbl_rep_totals.setObjectName("reportSummary")
        layout.addWidget(self.lbl_rep_totals)

        search_row = QHBoxLayout()
        search_row.setSpacing(6)
        search_row.addWidget(QLabel("جست‌وجو / فیلتر:"))
        search_row.addWidget(self.ed_rep_search, 1)
        self.tbl_report = self._create_table(["ستون ۱"])
        self.tbl_report.setMinimumHeight(290)
        search_row.addWidget(self._create_table_print_button(self.tbl_report, "reports"), 0)
        layout.addLayout(search_row)

        layout.addWidget(self.tbl_report, 1)

        self.cb_rep_type.currentIndexChanged.connect(self._update_report_live)
        self.cb_rep_sort.currentIndexChanged.connect(self._update_report_live)
        self.cb_rep_preset.currentIndexChanged.connect(self._on_rep_preset_changed)
        self._on_rep_preset_changed()
        self.dt_rep_from.dateChanged.connect(self._update_report_live)
        self.dt_rep_to.dateChanged.connect(self._update_report_live)
        self.cb_rep_emp.currentIndexChanged.connect(self._update_report_live)
        self.cb_rep_cat.currentTextChanged.connect(self._update_report_live)
        self._rep_search_timer = QTimer(self.ed_rep_search)
        self._rep_search_timer.setSingleShot(True)
        self._rep_search_timer.setInterval(150)
        self._rep_search_timer.timeout.connect(self._update_report_live)

        def _on_rep_search_changed(_text):
            if self.tbl_report.rowCount() > 500:
                self._rep_search_timer.start()
            else:
                self._rep_search_timer.stop()
                self._update_report_live()

        self.ed_rep_search.textChanged.connect(_on_rep_search_changed)

        self._add_scrollable_tab(tab, "📑 گزارش‌های جامع")

    # =========================================================================
    # ۸-ب. تب گزارش‌های نموداری (REQ-06 Native QPainter Interactive Charts)
    # =========================================================================
    def _init_tab_charts(self):
        tab = QWidget()
        layout = QVBoxLayout(tab)

        gb_cflt = QGroupBox("تنظیمات و فیلترهای گزارش‌های نموداری")
        grid = QGridLayout(gb_cflt)

        self.cb_chart_metric = QComboBox()
        chart_metrics = [
            ("پرفروش‌ترین کالاها (تعداد فروش)", "best_selling_qty"),
            ("پرفروش‌ترین کالاها (مبلغ فروش)", "best_selling_rev"),
            ("پرسودترین کالاها", "most_profitable"),
            ("روند فروش کل در طول زمان", "trend_rev"),
            ("روند سود خالص در طول زمان", "trend_profit"),
            ("فروش بر اساس دسته‌بندی کالا", "by_category"),
            ("مقایسه عملکرد فروشندگان", "by_seller"),
            ("نسبت فروش نقدی، اقساطی و وصول اقساط", "payment_mix"),
        ]
        for label, key in chart_metrics:
            self.cb_chart_metric.addItem(label, key)

        self.cb_chart_type = QComboBox()
        for label, ctype in (
            ("نمودار ستونی عمودی", "bar"),
            ("نمودار میله‌ای افقی", "hbar"),
            ("نمودار خطی روند", "line"),
            ("نمودار دایره‌ای / دونات", "donut"),
        ):
            self.cb_chart_type.addItem(label, ctype)

        self.cb_chart_preset = QComboBox()
        self.cb_chart_preset.addItems(
            ["همه زمان‌ها", "امروز", "هفته گذشته", "یک ماه گذشته", "سال گذشته", "بازه دستی"]
        )
        self.dt_chart_from = JalaliDateEdit(default_today=False)
        self.dt_chart_from.set_date("1400/01/01")
        self.dt_chart_to = JalaliDateEdit(default_today=True)

        self.cb_chart_top_n = QComboBox()
        for n, label in (
            (5, "۵ مورد برتر"),
            (10, "۱۰ مورد برتر"),
            (20, "۲۰ مورد برتر"),
            (999999, "همه"),
        ):
            self.cb_chart_top_n.addItem(label, n)
        self.cb_chart_top_n.setCurrentIndex(1)

        self.cb_chart_cat = SearchableComboBox()
        self.cb_chart_cat.setEditable(False)
        self.cb_chart_cat.addItems(["همه دسته‌ها"] + list(self.catalog_config.get("categories") or []))

        grid.addWidget(QLabel("شاخص تحلیلی:"), 0, 0)
        grid.addWidget(self.cb_chart_metric, 0, 1)
        grid.addWidget(QLabel("نوع نمودار:"), 0, 2)
        grid.addWidget(self.cb_chart_type, 0, 3)
        grid.addWidget(QLabel("تعداد اقلام برتر:"), 0, 4)
        grid.addWidget(self.cb_chart_top_n, 0, 5)

        grid.addWidget(QLabel("بازه زمانی:"), 1, 0)
        grid.addWidget(self.cb_chart_preset, 1, 1)
        grid.addWidget(QLabel("از تاریخ:"), 1, 2)
        grid.addWidget(self.dt_chart_from, 1, 3)
        grid.addWidget(QLabel("تا تاریخ:"), 1, 4)
        grid.addWidget(self.dt_chart_to, 1, 5)

        grid.addWidget(QLabel("دسته‌بندی:"), 2, 0)
        grid.addWidget(self.cb_chart_cat, 2, 1)

        chart_btns = QHBoxLayout()
        btn_chart_refresh = QPushButton("🔄 بروزرسانی نمودار")
        btn_chart_refresh.clicked.connect(self._refresh_charts_view)
        btn_chart_png = QPushButton("🖼️ ذخیره تصویر PNG")
        btn_chart_png.setObjectName("btnSecondary")
        btn_chart_png.clicked.connect(self._export_chart_png)
        btn_chart_print = QPushButton("🖨️ چاپ")
        btn_chart_print.setObjectName("btnPurple")
        btn_chart_print.clicked.connect(self._print_current_chart_report)
        chart_btns.addWidget(btn_chart_refresh)
        chart_btns.addWidget(btn_chart_png)
        chart_btns.addWidget(btn_chart_print)
        chart_btns.addStretch()
        grid.addLayout(chart_btns, 2, 2, 1, 4)
        for col in (1, 3, 5):
            grid.setColumnStretch(col, 1)
        layout.addWidget(gb_cflt)

        self.lbl_chart_kpis = QLabel("خلاصه آمار نمودار")
        self.lbl_chart_kpis.setObjectName("reportSummary")
        self.lbl_chart_kpis.setAlignment(Qt.AlignCenter)
        layout.addWidget(self.lbl_chart_kpis)

        self.chart_canvas = NativeChartWidget()
        self.chart_canvas.set_dark_theme(self.db.cfg.get("theme", "light") == "dark")
        layout.addWidget(self.chart_canvas, 3)

        self.tbl_charts_summary = self._create_table(["ردیف / عنوان", "مقدار اصلی", "جزئیات تکمیلی"])
        self.tbl_charts_summary.setMaximumHeight(190)
        layout.addWidget(self.tbl_charts_summary, 1)

        self.cb_chart_metric.currentIndexChanged.connect(self._on_chart_metric_auto_type)
        self.cb_chart_type.currentIndexChanged.connect(self._refresh_charts_view)
        self.cb_chart_preset.currentIndexChanged.connect(self._on_chart_preset_changed)
        self.cb_chart_top_n.currentIndexChanged.connect(self._refresh_charts_view)
        self.cb_chart_cat.currentIndexChanged.connect(self._refresh_charts_view)
        self.dt_chart_from.dateChanged.connect(self._refresh_charts_view)
        self.dt_chart_to.dateChanged.connect(self._refresh_charts_view)

        self._add_scrollable_tab(tab, "📊 گزارش‌های نموداری")

    def _on_chart_metric_auto_type(self):
        metric = self.cb_chart_metric.currentData()
        suggested = {
            "best_selling_qty": "bar",
            "best_selling_rev": "hbar",
            "most_profitable": "bar",
            "trend_rev": "line",
            "trend_profit": "line",
            "by_category": "donut",
            "by_seller": "hbar",
            "payment_mix": "donut",
        }.get(metric, "bar")
        idx = self.cb_chart_type.findData(suggested)
        if idx >= 0:
            self.cb_chart_type.blockSignals(True)
            self.cb_chart_type.setCurrentIndex(idx)
            self.cb_chart_type.blockSignals(False)
        self._refresh_charts_view()

    def _on_chart_preset_changed(self):
        preset = self.cb_chart_preset.currentText()
        cal = self.get_active_calendar()
        today_g = date.today()

        def _fmt_offset(days_ago: int) -> str:
            g = today_g - timedelta(days=days_ago)
            y, m, d = datetime_format.from_gregorian_date(g, cal)
            return f"{y:04d}/{m:02d}/{d:02d}"

        if preset == "همه زمان‌ها":
            self.dt_chart_from.set_date("1990/01/01" if cal == CALENDAR_GREGORIAN else "1400/01/01")
            self.dt_chart_to.set_date("2100/12/31" if cal == CALENDAR_GREGORIAN else "1600/12/29")
        elif preset == "امروز":
            s = _fmt_offset(0)
            self.dt_chart_from.set_date(s)
            self.dt_chart_to.set_date(s)
        elif preset == "هفته گذشته":
            self.dt_chart_from.set_date(_fmt_offset(7))
            self.dt_chart_to.set_date(_fmt_offset(0))
        elif preset == "یک ماه گذشته":
            self.dt_chart_from.set_date(_fmt_offset(30))
            self.dt_chart_to.set_date(_fmt_offset(0))
        elif preset == "سال گذشته":
            self.dt_chart_from.set_date(_fmt_offset(365))
            self.dt_chart_to.set_date(_fmt_offset(0))
        self._refresh_charts_view()

    def _refresh_charts_view(self):
        if not hasattr(self, "chart_canvas") or not hasattr(self, "db"):
            return
        if not self._is_license_feature_enabled("charts_analytics"):
            if hasattr(self, "tbl_charts_summary"):
                self._populate_table_safely(self.tbl_charts_summary, [])
            if hasattr(self, "lbl_chart_kpis"):
                self.lbl_chart_kpis.setText("گزارش‌های نموداری و تحلیلی در سطح لایسنس فعلی غیرفعال است.")
            return
        metric = self.cb_chart_metric.currentData() or "best_selling_qty"
        ctype = self.cb_chart_type.currentData() or "bar"
        top_n = int(self.cb_chart_top_n.currentData() or 10)
        cat = self.cb_chart_cat.currentText()
        d_from = self.dt_chart_from.get_date() if hasattr(self, "dt_chart_from") else ""
        d_to = self.dt_chart_to.get_date() if hasattr(self, "dt_chart_to") else ""
        vis_ids = self._visible_employee_ids()
        data = self.app_services.get_chart_analytics(
            date_from=d_from,
            date_to=d_to,
            category=cat,
            top_n=top_n,
            visible_employee_ids=vis_ids,
        )

        items = []
        unit = "تومان"
        if metric == "best_selling_qty":
            unit = "عدد"
            for r in data["best_selling"]:
                items.append({"label": r["label"], "value": r["qty"], "extra": f"فروش: {r['revenue']:,} ت | سود: {r['profit']:,} ت"})
        elif metric == "best_selling_rev":
            for r in data["best_selling"]:
                items.append({"label": r["label"], "value": r["revenue"], "extra": f"تعداد: {r['qty']:,} | سود: {r['profit']:,} ت"})
        elif metric == "most_profitable":
            for r in data["most_profitable"]:
                items.append({"label": r["label"], "value": r["profit"], "extra": f"فروش: {r['revenue']:,} ت | تعداد: {r['qty']:,}"})
        elif metric == "trend_rev":
            for r in data["time_trend"]:
                items.append({"label": r["date"], "value": r["revenue"], "extra": f"سود: {r['profit']:,} ت | تعداد: {r['qty']:,}"})
        elif metric == "trend_profit":
            for r in data["time_trend"]:
                items.append({"label": r["date"], "value": r["profit"], "extra": f"فروش: {r['revenue']:,} ت | تعداد: {r['qty']:,}"})
        elif metric == "by_category":
            for r in data["by_category"]:
                items.append({"label": r["label"], "value": r["revenue"], "extra": f"سود: {r['profit']:,} ت | تعداد: {r['qty']:,}"})
        elif metric == "by_seller":
            for r in data["by_seller"]:
                items.append({"label": r["label"], "value": r["revenue"], "extra": f"سود: {r['profit']:,} ت | {r['invoices']} فاکتور"})
        elif metric == "payment_mix":
            pm = data["payment_mix"]
            items = [
                {"label": "فروش نقدی", "value": pm.get("cash_total", 0), "extra": "تسویه کامل نقدی"},
                {"label": "اقساط وصول‌شده و پیش‌پرداخت", "value": pm.get("installment_collected", 0), "extra": "دریافت‌شده از اقساط"},
                {"label": "اقساط در جریان / معوق", "value": pm.get("installment_outstanding", 0), "extra": "مانده تعهدات اقساط"},
                {"label": "نسیه / تسویه‌نشده غیرقسطی", "value": pm.get("credit_outstanding", 0), "extra": "بدهی باز فاکتورها"},
            ]

        title = self.cb_chart_metric.currentText()
        subtitle = f"بازه: {d_from or 'ابتدا'} تا {d_to or 'اکنون'} | دسته‌بندی: {cat}"
        self.chart_canvas.set_data(
            title=title,
            subtitle=subtitle,
            chart_type=ctype,
            items=items,
            unit_label=unit,
            language=get_active_language(),
        )
        total_val = sum(float(x["value"]) for x in items)
        self.lbl_chart_kpis.setText(
            f"{title}   |   تعداد اقلام: {len(items)}   |   جمع کل شاخص: {int(round(total_val)):,} {unit}"
        )
        tbl_rows = [
            [x["label"], f"{int(round(float(x['value']))):,} {unit}", x.get("extra") or "-"]
            for x in items
        ]
        self._populate_table_safely(self.tbl_charts_summary, tbl_rows)

    def _export_chart_png(self):
        if not self._require_license_feature("charts_analytics"):
            return
        suggested_png = default_print_filename("Daqiq_Chart", "png", self.get_active_calendar())
        path, _ = QFileDialog.getSaveFileName(
            self, "ذخیره تصویر نمودار", suggested_png, "تصویر PNG (*.png)"
        )
        if not path:
            return
        try:
            png_bytes = self.chart_canvas.render_png_bytes(width=2400, height=1150, print_bw=False)
            with open(path, "wb") as f:
                f.write(png_bytes)
            QMessageBox.information(self, "ذخیره شد", f"تصویر با کیفیت بالای نمودار ذخیره شد:\n{path}")
        except Exception as exc:
            QMessageBox.critical(self, "خطا در ذخیره تصویر", str(exc))

    def _print_current_chart_report(self):
        if not self._require_license_feature("charts_analytics"):
            return None
        if not self._require_license_feature("print_invoices"):
            return None
        headers = [self.tbl_charts_summary.horizontalHeaderItem(c).text() for c in range(self.tbl_charts_summary.columnCount())]
        matrix = [
            [
                self.tbl_charts_summary.item(r, c).text() if self.tbl_charts_summary.item(r, c) else ""
                for c in range(self.tbl_charts_summary.columnCount())
            ]
            for r in range(self.tbl_charts_summary.rowCount())
        ]
        if not matrix:
            QMessageBox.information(self, "چاپ نمودار", "داده‌ای برای چاپ در نمودار فعلی وجود ندارد.")
            return None
        shop_info = {"shop_name": self.db.get_setting("shop_name", "فروشگاه دقیق"), "print_time": self.get_now_datetime_str()}
        chart_png = self.chart_canvas.render_png_bytes(width=2400, height=1150, print_bw=True)
        spec = build_section_table_spec(
            "charts",
            headers,
            matrix,
            report_title=self.cb_chart_metric.currentText(),
            summary_text=self.lbl_chart_kpis.text(),
            chart_png_bytes=chart_png,
            shop_info=shop_info,
        )
        def _render_chart(is_a5=True, _spec=spec):
            return render_spec_to_html(_spec, is_a5=is_a5)
        _render_chart.spec = spec
        dlg = PrintPreviewDialog(
            _render_chart,
            title=f"پیش‌نمایش چاپ — {spec.title}",
            default_paper="A5",
            word_export_guard=lambda: self._require_license_feature("word_export"),
            parent=self,
        )
        apply_dialog_theme(dlg, self.db.cfg.get("theme", "light") == "dark")
        self._last_print_preview_dialog = dlg
        dlg.exec()
        return dlg

    def _sync_reports_tab_combo(self):
        if not hasattr(self, "cb_rep_type"):
            return
        current_rep = self.cb_rep_type.currentText()
        self.cb_rep_type.blockSignals(True)
        self.cb_rep_type.clear()

        if self._is_scoped_access():
            permission = self._permission_policy(self.active_employee.get("permissions") or "")
            if "ثبت خرید و انبارداری" in permission:
                allowed_reports = [
                    "۲. گزارش کامل تمام خریدها (محموله‌ها)",
                    "۷. گزارش جامع عملکرد هر کاربر / فروشنده",
                ]
            elif "سرپرست عملیات" in permission:
                allowed_reports = [
                    "۱. گزارش کامل تمام فروش‌ها",
                    "۲. گزارش کامل تمام خریدها (محموله‌ها)",
                    "۱۲. گزارش کامل خدمات انجام‌شده",
                ]
            else:
                allowed_reports = [
                    "۱. گزارش کامل تمام فروش‌ها",
                    "۱۲. گزارش کامل خدمات انجام‌شده",
                ]
            self.cb_rep_type.addItems(allowed_reports)
        else:
            self.cb_rep_type.addItem("همه (گزارش جامع خرید، فروش و خدمات)")
            self.cb_rep_type.insertSeparator(self.cb_rep_type.count())
            self.cb_rep_type.addItems([
                "۱. گزارش کامل تمام فروش‌ها",
                "۱۱. گزارش تخفیف‌ها و تشدیدهای فروش",
                "۱۲. گزارش کامل خدمات انجام‌شده",
            ])
            self.cb_rep_type.insertSeparator(self.cb_rep_type.count())
            self.cb_rep_type.addItems([
                "۲. گزارش کامل تمام خریدها (محموله‌ها)",
                "۹. گزارش بدهی به تأمین‌کنندگان",
            ])
            self.cb_rep_type.insertSeparator(self.cb_rep_type.count())
            self.cb_rep_type.addItems([
                "۳. گزارش موجودی فعلی کالاها",
                "۴. گزارش موجودی و سود به تفکیک محموله",
                "۵. گزارش سود تجمعی هر کالا",
                "۶. گزارش سود و عملکرد هر محموله",
                "۸. گزارش کالاهای کم‌موجود (نیازمند خرید)",
            ])
            self.cb_rep_type.insertSeparator(self.cb_rep_type.count())
            self.cb_rep_type.addItem("۷. گزارش جامع عملکرد هر کاربر / فروشنده")
            self.cb_rep_type.addItem("۱۰. گزارش فاکتورهای تسویه‌نشده (طلب و بدهی)")
            self.cb_rep_type.addItem("۱۳. گزارش اقساط و بدهی مشتریان")
            self.cb_rep_type.addItem("۱۴. گزارش عملکرد بازه‌ای کاربران")
            self.cb_rep_type.addItem("۱۵. گزارش پیش‌فاکتورها")
            self.cb_rep_type.addItem("۱۶. گزارش اقساط تأمین‌کنندگان")

        custom_defs = self._get_custom_report_definitions()
        if custom_defs:
            self.cb_rep_type.insertSeparator(self.cb_rep_type.count())
            for name in custom_defs.keys():
                self.cb_rep_type.addItem(name)

        if current_rep:
            idx = self.cb_rep_type.findText(current_rep)
            if idx >= 0:
                self.cb_rep_type.setCurrentIndex(idx)
            else:
                self.cb_rep_type.setCurrentIndex(0)
        else:
            self.cb_rep_type.setCurrentIndex(0)
        self.cb_rep_type.blockSignals(False)

    def _on_rep_preset_changed(self):
        preset = self.cb_rep_preset.currentText()
        cal = self.get_active_calendar()
        self._sync_date_widgets_calendar()
        today_g = date.today()

        def _fmt_offset(days_ago: int) -> str:
            g = today_g - timedelta(days=days_ago)
            y, m, d = datetime_format.from_gregorian_date(g, cal)
            return f"{y:04d}/{m:02d}/{d:02d}"

        if preset == "همه زمان‌ها":
            if cal == CALENDAR_GREGORIAN:
                self.dt_rep_from.set_date("1990/01/01")
                self.dt_rep_to.set_date("2100/12/31")
            elif cal == CALENDAR_HIJRI:
                self.dt_rep_from.set_date("1430/01/01")
                self.dt_rep_to.set_date("1550/12/29")
            else:
                self.dt_rep_from.set_date("1400/01/01")
                self.dt_rep_to.set_date("1600/12/29")
        elif preset == "امروز":
            s = _fmt_offset(0)
            self.dt_rep_from.set_date(s)
            self.dt_rep_to.set_date(s)
        elif preset == "دیروز":
            s = _fmt_offset(1)
            self.dt_rep_from.set_date(s)
            self.dt_rep_to.set_date(s)
        elif preset == "هفته گذشته":
            self.dt_rep_from.set_date(_fmt_offset(7))
            self.dt_rep_to.set_date(_fmt_offset(0))
        elif preset == "یک ماه گذشته":
            self.dt_rep_from.set_date(_fmt_offset(30))
            self.dt_rep_to.set_date(_fmt_offset(0))
        elif preset == "سال گذشته":
            self.dt_rep_from.set_date(_fmt_offset(365))
            self.dt_rep_to.set_date(_fmt_offset(0))

        self._update_report_live()

    def _update_report_live(self):
        rep_type = self.cb_rep_type.currentText()
        active_cal = self.get_active_calendar()
        d_from = self.dt_rep_from.get_date()
        d_to = self.dt_rep_to.get_date()
        emp_id = self.cb_rep_emp.currentData()
        visible_employee_ids = self._visible_employee_ids()
        if visible_employee_ids is not None:
            emp_id = None

        def employee_is_visible(employee_id):
            return (
                visible_employee_ids is None
                or (employee_id is not None and int(employee_id) in visible_employee_ids)
            )

        def service_is_visible(seller_id, technician_id):
            return employee_is_visible(seller_id) or employee_is_visible(technician_id)

        cat = self.cb_rep_cat.currentText().strip()
        q_txt = self.ed_rep_search.text().strip().lower()

        headers = []
        rows_data = []
        summary_text = ""

        with self.db.get_connection() as conn:
            # ۰. گزارش جامع همه تراکنش‌ها با کامل‌ترین ستون‌ها (بند ۹)
            if rep_type.startswith("همه"):
                headers = list(REPORT_AVAILABLE_COLUMNS["همه (گزارش جامع خرید، فروش و خدمات)"])
                s_rows = conn.execute("""
                    SELECT 'فروش کالا' as t_type, s.invoice_number as ref, s.sale_datetime as dt,
                           COALESCE(s.updated_at, s.created_at) AS _activity_at,
                           p.code, p.category, p.sub_category, (p.brand || ' ' || p.model) as title,
                           COALESCE(NULLIF(s.specifications,''), NULLIF(b.final_specs,''), NULLIF(b.initial_specs,''), '') as specs,
                           e.id as emp_id, e.name as emp_name, s.customer_name as party,
                           s.qty, s.actual_unit_price as u_price, s.suggested_unit_price as sug_price,
                           (s.unit_cost_price * s.qty) as cost_total,
                           (s.total_amount + COALESCE(s.extra_cost_share, 0)) as amt,
                           s.paid_amount as paid, s.total_profit as prof, s.settlement_status as st,
                           s.payment_type as ptype, s.settlement_subtype as sub_st,
                           s.check_due_date as chk_due, s.check_status as chk_st
                    FROM sales s
                    JOIN products p ON s.product_id=p.id
                    LEFT JOIN batches b ON s.batch_id=b.id
                    LEFT JOIN employees e ON s.seller_employee_id=e.id
                """).fetchall()

                b_rows = conn.execute("""
                    SELECT 'خرید محموله' as t_type,
                           COALESCE(NULLIF(TRIM(b.purchase_invoice_code), ''), b.batch_code) as ref,
                           b.purchase_date as dt,
                           COALESCE(b.created_at, b.updated_at) AS _activity_at,
                           p.code, p.category, p.sub_category, (p.brand || ' ' || p.model) as title,
                           COALESCE(NULLIF(b.final_specs,''), NULLIF(b.initial_specs,''), '') as specs,
                           e.id as emp_id, e.name as emp_name, COALESCE(sup.name,b.supplier_name_snapshot) as party,
                           b.initial_qty as qty, b.unit_purchase_price as u_price, b.unit_purchase_price as sug_price,
                           b.extra_cost_total as cost_total,
                           (b.unit_purchase_price * b.initial_qty + b.extra_cost_total) as amt,
                           b.paid_amount as paid, 0 as prof, b.settlement_status as st,
                           b.payment_type as ptype, b.settlement_subtype as sub_st,
                           b.check_due_date as chk_due, b.check_status as chk_st
                    FROM batches b
                    JOIN products p ON b.product_id=p.id
                    LEFT JOIN employees e ON b.buyer_employee_id=e.id
                    LEFT JOIN suppliers sup ON b.supplier_id=sup.id
                """).fetchall()

                srv_rows = conn.execute("""
                    SELECT 'خدمات' as t_type, sr.invoice_number as ref, sr.service_datetime as dt,
                           COALESCE(sr.updated_at, sr.created_at) AS _activity_at,
                           COALESCE(sc.code, sr.invoice_number, '-') as code, 'خدمات' as category, sr.service_type as sub_category,
                           sr.service_name as title, COALESCE(sr.description, '') as specs, e.id as emp_id, e.name as emp_name,
                           sr.customer_name as party, 1 as qty, sr.service_fee as u_price,
                           sr.service_fee as sug_price, sr.side_cost as cost_total,
                           (sr.service_fee + COALESCE(sr.extra_cost_share, 0)) as amt, sr.paid_amount as paid,
                           sr.net_profit as prof, sr.settlement_status as st,
                           sr.payment_type as ptype, sr.settlement_subtype as sub_st,
                           sr.check_due_date as chk_due, sr.check_status as chk_st,
                           sr.technician_employee_id as technician_id
                    FROM service_records sr
                    LEFT JOIN service_catalog sc ON sc.id=sr.service_id
                    LEFT JOIN employees e ON sr.seller_employee_id=e.id
                """).fetchall()

                total_income = 0
                total_buy = 0
                total_profit = 0
                for r in list(s_rows) + list(b_rows) + list(srv_rows):
                    d_only = (r["dt"] or "")[:10]
                    if not datetime_format.is_date_in_range(d_only, d_from, d_to, active_cal):
                        continue
                    if r["t_type"] == "خدمات":
                        if not service_is_visible(r["emp_id"], r["technician_id"]):
                            continue
                    elif not employee_is_visible(r["emp_id"]):
                        continue
                    if emp_id and r["emp_id"] != emp_id:
                        continue
                    if cat and cat != "همه دسته‌ها" and r["category"] != cat:
                        continue
                    search_pool = f"{r['t_type']} {r['ref']} {r['code']} {r['category']} {r['sub_category']} {r['title']} {r['emp_name']} {r['party']}".lower()
                    if q_txt and q_txt not in search_pool:
                        continue

                    amt = int(r["amt"])
                    paid = int(r["paid"])
                    rem_balance = receivable_balance(amt, paid, r["st"])
                    prof = int(r["prof"])
                    if r["t_type"] == "فروش کالا":
                        diff_str = format_Signed_diff(r["u_price"], r["sug_price"], r["qty"])
                    elif r["t_type"] == "خدمات":
                        adjustment, rem_balance = service_financial_breakdown(
                            amt, paid, r["st"]
                        )
                        diff_str = (
                            f"تشدید: {abs(adjustment):,}"
                            if adjustment > 0
                            else (f"تخفیف: {abs(adjustment):,}" if adjustment < 0 else "0")
                        )
                    else:
                        diff_str = "0"

                    if r["t_type"] == "خرید محموله":
                        total_buy += amt
                    else:
                        total_income += amt
                        total_profit += prof

                    rows_data.append(
                        [
                            r["_activity_at"] or r["dt"] or "",
                            r["t_type"],
                            r["ref"],
                            r["dt"],
                            r["code"],
                            r["category"],
                            r["sub_category"] or "-",
                            r["title"].strip() or r["sub_category"],
                            r["specs"] or "-",
                            r["emp_name"] or "-",
                            r["party"] or "-",
                            r["qty"],
                            f"{int(r['u_price']):,}",
                            diff_str,
                            f"{int(r['cost_total']):,}",
                            f"{amt:,}",
                            f"{paid:,}",
                            f"{rem_balance:,}",
                            f"{prof:,}",
                            r["st"],
                            resolve_detailed_settlement_subtype(
                                r["ptype"] or "",
                                r["st"] or "",
                                r["sub_st"] or "",
                                is_purchase=(r["t_type"] == "خرید محموله"),
                            ),
                            r["chk_due"] or "-",
                            {"pending": "در انتظار وصول", "cleared": "وصول شده", "bounced": "برگشتی"}.get(str(r["chk_st"] or ""), "-"),
                        ]
                    )
                summary_text = (
                    f"مجموع فروش و خدمات: {total_income:,} تومان   |   "
                    f"مجموع خریدها: {total_buy:,} تومان   |   "
                    f"سود خالص کل: {total_profit:,} تومان"
                )

            # ۱. گزارش کامل تمام فروش‌ها / ۱۱. تخفیف‌ها و تشدیدهای فروش
            elif rep_type.startswith("۱."):
                headers = list(REPORT_AVAILABLE_COLUMNS["۱. گزارش کامل تمام فروش‌ها"])
                q = conn.execute("""
                    SELECT s.id, s.invoice_number, s.product_id, s.batch_id, s.seller_employee_id,
                           s.customer_name, s.customer_phone, s.qty, s.returned_qty, s.suggested_unit_price,
                           s.actual_unit_price, s.unit_cost_price, s.unit_discount, s.total_discount,
                           s.price_Markup_unit, s.unit_profit, s.total_profit, s.total_amount,
                           COALESCE(s.extra_cost_share, 0) AS extra_cost_share,
                           s.paid_amount, s.settlement_status, s.payment_type, s.settlement_subtype, s.check_due_date, s.check_status,
                           s.sale_datetime, s.warranty_company,
                           s.warranty_start, s.warranty_months, s.warranty_days, s.warranty_end,
                           s.serial_number, s.specifications, s.colors_json, s.notes,
                           s.created_at, s.updated_at, p.code, p.category, p.sub_category,
                           p.brand, p.model, b.batch_code, b.purchase_invoice_code,
                           b.invoice_number as supplier_invoice_number,
                           b.final_specs, b.initial_specs,
                           e.name as emp_name
                    FROM sales s
                    JOIN products p ON s.product_id=p.id
                    JOIN batches b ON s.batch_id=b.id
                    LEFT JOIN employees e ON s.seller_employee_id=e.id
                    ORDER BY s.updated_at DESC, s.id DESC
                """).fetchall()
                sum_sale, sum_prof, sum_disc = 0, 0, 0
                chk_fa_s = {"pending": "در انتظار وصول", "cleared": "وصول شده", "bounced": "برگشتی"}
                for r in q:
                    dt = (r["sale_datetime"] or "")[:10]
                    if not datetime_format.is_date_in_range(dt, d_from, d_to, active_cal):
                        continue
                    if not employee_is_visible(r["seller_employee_id"]):
                        continue
                    if emp_id and r["seller_employee_id"] != emp_id:
                        continue
                    if cat and cat != "همه دسته‌ها" and r["category"] != cat:
                        continue
                    search_pool = f"{r['invoice_number']} {r['code']} {r['supplier_invoice_number'] or ''} {r['serial_number'] or ''} {r['category']} {r['sub_category']} {r['brand']} {r['model']} {r['purchase_invoice_code'] or r['batch_code']} {r['customer_name'] or ''} {r['customer_phone'] or ''}".lower()
                    if q_txt and q_txt not in search_pool:
                        continue

                    extra_s = int(r["extra_cost_share"] or 0)
                    row_tot = int(r["total_amount"]) + extra_s
                    sum_sale += row_tot
                    sum_prof += int(r["total_profit"])
                    sum_disc += int(r["total_discount"])
                    rem_pay = receivable_balance(row_tot, r["paid_amount"], r["settlement_status"])
                    signed_str = format_Signed_diff(r["actual_unit_price"], r["suggested_unit_price"], r["qty"])
                    war_str = f"{r['warranty_company'] or ''} ({r['warranty_end'] or ''})".strip(" ()") or "-"
                    colors_disp = "، ".join(self._decode_colors(r["colors_json"])) or "-"
                    rows_data.append([
                        r["updated_at"] or r["sale_datetime"] or "",
                        int(r["id"]),
                        r["invoice_number"],
                        r["code"],
                        r["supplier_invoice_number"] or "-",
                        r["serial_number"] or "-",
                        f"{r['brand']} {r['model']}".strip() or r["sub_category"],
                        r["sale_datetime"],
                        r["purchase_invoice_code"] or r["batch_code"],
                        r["emp_name"] or "-",
                        r["customer_name"] or "-",
                        r["customer_phone"] or "-",
                        r["qty"],
                        f"{r['suggested_unit_price']:,}",
                        f"{r['actual_unit_price']:,}",
                        f"{r['unit_cost_price']:,}",
                        signed_str,
                        f"{r['unit_profit']:,}",
                        f"{r['total_profit']:,}",
                        f"{row_tot:,}",
                        f"{r['paid_amount']:,}",
                        f"{rem_pay:,}",
                        r["settlement_status"],
                        resolve_detailed_settlement_subtype(
                            r["payment_type"] if "payment_type" in r.keys() else "",
                            r["settlement_status"] or "",
                            r["settlement_subtype"] or "",
                            is_purchase=False,
                        ),
                        r["check_due_date"] or "-",
                        chk_fa_s.get(str(r["check_status"] or ""), "-"),
                        war_str,
                        colors_disp,
                        r["specifications"] or r["final_specs"] or r["initial_specs"] or "-",
                        r["notes"] or "-",
                        f"{extra_s:,}",
                    ])
                summary_text = (
                    f"تعداد ردیف فروش: {len(rows_data)}   |   "
                    f"مجموع فروش: {sum_sale:,} تومان   |   "
                    f"مجموع تخفیف‌ها: {sum_disc:,} تومان   |   "
                    f"سود کل فروش: {sum_prof:,} تومان"
                )

            elif rep_type.startswith("۱۱."):
                headers = list(REPORT_AVAILABLE_COLUMNS["۱۱. گزارش تخفیف‌ها و تشدیدهای فروش"])
                q = conn.execute("""
                    SELECT s.invoice_number, s.sale_datetime, s.qty, s.suggested_unit_price,
                           s.actual_unit_price, s.customer_name, s.seller_employee_id, s.updated_at,
                           p.code, p.category, p.sub_category, p.brand, p.model, e.name AS emp_name
                    FROM sales s
                    JOIN products p ON s.product_id=p.id
                    LEFT JOIN employees e ON s.seller_employee_id=e.id
                    ORDER BY s.updated_at DESC, s.id DESC
                """).fetchall()
                tot_disc_k, tot_markup_k = 0, 0
                for r in q:
                    dt = (r["sale_datetime"] or "")[:10]
                    if not datetime_format.is_date_in_range(dt, d_from, d_to, active_cal):
                        continue
                    if not employee_is_visible(r["seller_employee_id"]):
                        continue
                    if emp_id and r["seller_employee_id"] != emp_id:
                        continue
                    if cat and cat != "همه دسته‌ها" and r["category"] != cat:
                        continue
                    sug = int(r["suggested_unit_price"] or 0)
                    act = int(r["actual_unit_price"] or 0)
                    qty = int(r["qty"] or 0)
                    if act == sug:
                        continue
                    if q_txt and q_txt not in f"{r['invoice_number']} {r['code']} {r['brand']} {r['model']} {r['customer_name'] or ''}".lower():
                        continue
                    u_disc = max(0, sug - act)
                    t_disc = u_disc * qty
                    u_mark = max(0, act - sug)
                    t_mark = u_mark * qty
                    tot_disc_k += t_disc
                    tot_markup_k += t_mark
                    pct_eff = round(((act - sug) * 100.0 / sug), 1) if sug > 0 else 0.0
                    rows_data.append([
                        r["updated_at"] or r["sale_datetime"] or "",
                        r["invoice_number"],
                        r["sale_datetime"],
                        r["code"],
                        f"{r['brand']} {r['model']}".strip() or r["sub_category"],
                        r["emp_name"] or "-",
                        r["customer_name"] or "-",
                        qty,
                        f"{sug:,}",
                        f"{act:,}",
                        f"{u_disc:,}",
                        f"{t_disc:,}",
                        f"{u_mark:,}",
                        f"{t_mark:,}",
                        format_Signed_diff(act, sug, qty),
                        (f"تشدید {abs(pct_eff):.1f}%" if pct_eff > 0 else (f"تخفیف {abs(pct_eff):.1f}%" if pct_eff < 0 else "0.0%")),
                    ])
                summary_text = (
                    f"تعداد اقلام با تغییر قیمت: {len(rows_data)}   |   "
                    f"جمع تخفیف‌ها: {tot_disc_k:,} تومان   |   "
                    f"جمع تشدید قیمت: {tot_markup_k:,} تومان"
                )

            # ۲، ۴، ۶، ۹. گزارش کامل خریدها، موجودی/سود محموله‌ها و بدهی تأمین‌کنندگان
            elif (
                rep_type.startswith("۲.")
                or rep_type.startswith("۴.")
                or rep_type.startswith("۶.")
                or rep_type.startswith("۹.")
            ):
                if rep_type.startswith("۲."):
                    headers = list(REPORT_AVAILABLE_COLUMNS["۲. گزارش کامل تمام خریدها (محموله‌ها)"])
                elif rep_type.startswith("۴."):
                    headers = list(REPORT_AVAILABLE_COLUMNS["۴. گزارش موجودی و سود به تفکیک محموله"])
                elif rep_type.startswith("۶."):
                    headers = list(REPORT_AVAILABLE_COLUMNS["۶. گزارش سود و عملکرد هر محموله"])
                else:
                    headers = list(REPORT_AVAILABLE_COLUMNS["۹. گزارش بدهی به تأمین‌کنندگان"])
                q = conn.execute("""
                    SELECT b.id, b.batch_code, b.purchase_invoice_code, b.product_id, b.supplier_id, b.buyer_employee_id,
                           b.invoice_number, b.purchase_date, b.initial_qty, b.sold_qty, b.returned_qty,
                           b.remaining_qty, b.unit_purchase_price, b.extra_cost_total, b.upgrade_cost_unit,
                           b.unit_cost_price, b.suggested_sell_price, b.profit_pct, b.paid_amount,
                           b.settlement_status, b.payment_type, b.settlement_subtype, b.check_due_date, b.check_status,
                           b.serial_numbers, b.colors_json, b.initial_specs,
                           b.final_specs, b.supplier_name_snapshot, b.notes, b.created_at, b.updated_at,
                           p.code, p.category, p.sub_category, p.brand, p.model,
                           COALESCE(sup.name,b.supplier_name_snapshot) as sup_name, e.name as emp_name,
                           COALESCE((SELECT SUM(total_profit) FROM sales s WHERE s.batch_id=b.id), 0) as batch_profit,
                           COALESCE((SELECT SUM(total_amount) FROM sales s WHERE s.batch_id=b.id), 0) as batch_rev
                    FROM batches b
                    JOIN products p ON b.product_id=p.id
                    LEFT JOIN suppliers sup ON b.supplier_id=sup.id
                    LEFT JOIN employees e ON b.buyer_employee_id=e.id
                    ORDER BY b.updated_at DESC, b.id DESC
                """).fetchall()
                sum_buy, sum_debt, sum_b_prof = 0, 0, 0
                chk_fa_b = {"pending": "در انتظار وصول", "cleared": "وصول شده", "bounced": "برگشتی"}
                for r in q:
                    if not datetime_format.is_date_in_range(r["purchase_date"], d_from, d_to, active_cal):
                        continue
                    if not employee_is_visible(r["buyer_employee_id"]):
                        continue
                    if emp_id and r["buyer_employee_id"] != emp_id:
                        continue
                    if cat and cat != "همه دسته‌ها" and r["category"] != cat:
                        continue
                    pinv = r["purchase_invoice_code"] or r["batch_code"]
                    search_pool = f"{pinv} {r['batch_code']} {r['invoice_number'] or ''} {r['code']} {r['category']} {r['sub_category']} {r['brand']} {r['model']} {r['sup_name']}".lower()
                    if q_txt and q_txt not in search_pool:
                        continue

                    total_buy = (int(r["unit_purchase_price"]) * int(r["initial_qty"])) + int(r["extra_cost_total"])
                    debt = receivable_balance(total_buy, r["paid_amount"], r["settlement_status"])
                    if rep_type.startswith("۹.") and debt == 0:
                        continue
                    sum_buy += total_buy
                    sum_debt += debt
                    sum_b_prof += int(r["batch_profit"])
                    prod_title = f"{r['brand']} {r['model']}".strip() or r["sub_category"]
                    sort_ts = r["updated_at"] or r["purchase_date"] or ""
                    if rep_type.startswith("۲."):
                        colors_disp = "، ".join(self._decode_colors(r["colors_json"])) or "-"
                        specs_disp = " | ".join(
                            x for x in (r["final_specs"] or r["initial_specs"] or "", r["notes"] or "") if x and x != "-"
                        ) or "-"
                        rows_data.append([
                            sort_ts,
                            int(r["id"]),
                            pinv,
                            r["code"],
                            r["invoice_number"] or "-",
                            r["serial_numbers"] or "-",
                            prod_title,
                            r["sup_name"] or "-",
                            r["emp_name"] or "-",
                            r["purchase_date"],
                            int(r["initial_qty"]),
                            int(r["sold_qty"]),
                            int(r["remaining_qty"]),
                            f"{int(r['unit_purchase_price']):,}",
                            f"{int(r['extra_cost_total']):,}",
                            f"{int(r['upgrade_cost_unit']):,}",
                            f"{int(r['unit_cost_price']):,}",
                            f"{int(r['suggested_sell_price']):,}",
                            r["profit_pct"],
                            r["settlement_status"],
                            resolve_detailed_settlement_subtype(
                                r["payment_type"] if "payment_type" in r.keys() else "",
                                r["settlement_status"] or "",
                                r["settlement_subtype"] or "",
                                is_purchase=True,
                            ),
                            r["check_due_date"] or "-",
                            chk_fa_b.get(str(r["check_status"] or ""), "-"),
                            f"{int(r['paid_amount']):,}",
                            f"{debt:,}",
                            specs_disp,
                            f"{total_buy:,}",
                            colors_disp,
                        ])
                    elif rep_type.startswith("۴."):
                        inv_val = int(r["remaining_qty"]) * int(r["unit_cost_price"])
                        rows_data.append([
                            sort_ts,
                            pinv,
                            r["code"],
                            prod_title,
                            r["sup_name"] or "-",
                            int(r["initial_qty"]),
                            int(r["sold_qty"]),
                            int(r["remaining_qty"]),
                            f"{int(r['unit_cost_price']):,}",
                            f"{int(r['suggested_sell_price']):,}",
                            r["profit_pct"],
                            f"{inv_val:,}",
                            f"{int(r['batch_profit']):,}",
                        ])
                    elif rep_type.startswith("۶."):
                        tot_cost_all = int(r["initial_qty"]) * int(r["unit_cost_price"])
                        realized = int(r["batch_profit"])
                        pot_rem = (int(r["suggested_sell_price"]) - int(r["unit_cost_price"])) * int(r["remaining_qty"])
                        proj_tot = realized + pot_rem
                        roi_pct = round((realized * 100.0 / tot_cost_all), 1) if tot_cost_all > 0 else 0.0
                        rows_data.append([
                            sort_ts,
                            pinv,
                            r["code"],
                            prod_title,
                            r["sup_name"] or "-",
                            int(r["initial_qty"]),
                            int(r["sold_qty"]),
                            int(r["remaining_qty"]),
                            f"{tot_cost_all:,}",
                            f"{int(r['batch_rev']):,}",
                            f"{realized:,}",
                            f"{pot_rem:,}",
                            f"{proj_tot:,}",
                            f"{roi_pct:.1f}%",
                        ])
                    else:
                        rows_data.append([
                            sort_ts,
                            int(r["id"]),
                            pinv,
                            r["code"],
                            r["invoice_number"] or "-",
                            prod_title,
                            r["sup_name"] or "-",
                            r["purchase_date"],
                            f"{total_buy:,}",
                            f"{int(r['paid_amount']):,}",
                            f"{debt:,}",
                            r["settlement_status"],
                            resolve_detailed_settlement_subtype(
                                r["payment_type"] if "payment_type" in r.keys() else "",
                                r["settlement_status"] or "",
                                r["settlement_subtype"] or "",
                                is_purchase=True,
                            ),
                            r["check_due_date"] or "-",
                            chk_fa_b.get(str(r["check_status"] or ""), "-"),
                        ])
                summary_text = (
                    f"کل مبلغ خرید محموله‌ها: {sum_buy:,} تومان   |   "
                    f"سود تحقق‌یافته: {sum_b_prof:,} تومان   |   "
                    f"مانده بدهی به تأمین‌کنندگان: {sum_debt:,} تومان"
                )

            # ۳، ۵، ۸. گزارش موجودی و سود به تفکیک کالا
            elif (
                rep_type.startswith("۳.")
                or rep_type.startswith("۵.")
                or rep_type.startswith("۸.")
            ):
                if rep_type.startswith("۳."):
                    headers = list(REPORT_AVAILABLE_COLUMNS["۳. گزارش موجودی فعلی کالاها"])
                elif rep_type.startswith("۵."):
                    headers = list(REPORT_AVAILABLE_COLUMNS["۵. گزارش سود تجمعی هر کالا"])
                else:
                    headers = list(REPORT_AVAILABLE_COLUMNS["۸. گزارش کالاهای کم‌موجود (نیازمند خرید)"])
                if visible_employee_ids is None:
                    batch_owner_filter = ""
                    sale_owner_filter = ""
                    product_scope_params = ()
                elif visible_employee_ids:
                    scope_ids = tuple(sorted(visible_employee_ids))
                    scope_marks = ",".join("?" for _ in scope_ids)
                    batch_owner_filter = f" AND b.buyer_employee_id IN ({scope_marks})"
                    sale_owner_filter = f" AND s.seller_employee_id IN ({scope_marks})"
                    product_scope_params = (*scope_ids, *scope_ids, *scope_ids, *scope_ids, *scope_ids, *scope_ids, *scope_ids)
                else:
                    batch_owner_filter = " AND 0=1"
                    sale_owner_filter = " AND 0=1"
                    product_scope_params = ()
                q = conn.execute(f"""
                    SELECT p.id, p.code, p.serial_number, p.name, p.category, p.sub_category, p.brand, p.model,
                           p.specs_json, p.description, p.reorder_point, p.default_profit_pct,
                           p.is_active, p.created_at, p.updated_at,
                           COALESCE((SELECT SUM(initial_qty) FROM batches b WHERE b.product_id=p.id{batch_owner_filter}), 0) as init_qty,
                           COALESCE((SELECT SUM(remaining_qty) FROM batches b WHERE b.product_id=p.id{batch_owner_filter}), 0) as rem_qty,
                           COALESCE((SELECT SUM(sold_qty) FROM batches b WHERE b.product_id=p.id{batch_owner_filter}), 0) as s_qty,
                           COALESCE((SELECT AVG(unit_cost_price) FROM batches b WHERE b.product_id=p.id{batch_owner_filter}), 0) as avg_cost,
                           COALESCE((SELECT AVG(actual_unit_price) FROM sales s WHERE s.product_id=p.id{sale_owner_filter}), 0) as avg_sell,
                           COALESCE((SELECT SUM(total_amount) FROM sales s WHERE s.product_id=p.id{sale_owner_filter}), 0) as prod_rev,
                           COALESCE((SELECT SUM(total_profit) FROM sales s WHERE s.product_id=p.id{sale_owner_filter}), 0) as prod_prof
                    FROM products p
                    ORDER BY p.updated_at DESC, p.id DESC
                """, product_scope_params).fetchall()
                sum_stock, sum_prof = 0, 0
                for r in q:
                    if cat and cat != "همه دسته‌ها" and r["category"] != cat:
                        continue
                    rem = int(r["rem_qty"])
                    reorder = int(r["reorder_point"] or 0)
                    if rep_type.startswith("۸.") and rem > reorder:
                        continue
                    try:
                        specs = json.loads(r["specs_json"] or "{}")
                    except (TypeError, ValueError, json.JSONDecodeError):
                        specs = {}
                    specs_str = self._format_specs_for_display(specs, r["category"])
                    search_pool = f"{r['code']} {r['serial_number'] or ''} {r['category']} {r['sub_category']} {r['brand']} {r['model']} {specs_str}".lower()
                    if q_txt and q_txt not in search_pool:
                        continue

                    sum_stock += rem
                    sum_prof += int(r["prod_prof"])
                    st = "ناموجود" if rem <= 0 else ("کم‌موجود" if rem <= reorder else "موجود")
                    sort_ts = r["updated_at"] or ""
                    if rep_type.startswith("۳."):
                        rows_data.append([
                            sort_ts,
                            int(r["id"]),
                            r["code"],
                            r["serial_number"] or "-",
                            r["category"],
                            r["sub_category"],
                            r["brand"] or "-",
                            r["model"] or "-",
                            specs_str or "-",
                            rem,
                            int(r["s_qty"]),
                            reorder,
                            r["default_profit_pct"],
                            st,
                            r["description"] or "-",
                        ])
                    elif rep_type.startswith("۵."):
                        rows_data.append([
                            sort_ts,
                            r["code"],
                            r["category"],
                            r["sub_category"],
                            f"{r['brand']} {r['model']}".strip() or "-",
                            int(r["init_qty"]),
                            int(r["s_qty"]),
                            rem,
                            f"{int(round(r['avg_cost'] or 0)):,}",
                            f"{int(round(r['avg_sell'] or 0)):,}",
                            f"{int(r['prod_rev']):,}",
                            f"{int(r['prod_prof']):,}",
                        ])
                    else:
                        rows_data.append([
                            sort_ts,
                            r["code"],
                            r["category"],
                            r["sub_category"],
                            f"{r['brand']} {r['model']}".strip() or "-",
                            rem,
                            reorder,
                            max(0, reorder - rem),
                            st,
                        ])
                summary_text = (
                    f"تعداد کالاها: {len(rows_data)}   |   "
                    f"مجموع موجودی فیزیکی: {sum_stock:,} عدد   |   "
                    f"سود تجمعی کالاها: {sum_prof:,} تومان"
                )

            # ۷. گزارش جامع عملکرد هر کاربر
            elif rep_type.startswith("۷."):
                headers = list(REPORT_AVAILABLE_COLUMNS["۷. گزارش جامع عملکرد هر کاربر / فروشنده"])
                emps = self._execute_scoped_query(
                    conn,
                    "SELECT id, name, role, phone, is_active, permissions, password, created_at, updated_at "
                    "FROM employees ORDER BY COALESCE(updated_at, created_at) DESC, id DESC",
                    "id",
                ).fetchall()
                for e in emps:
                    if emp_id and e["id"] != emp_id:
                        continue
                    s_rows = [
                        r for r in conn.execute(
                            "SELECT sale_datetime, qty, total_amount, total_profit "
                            "FROM sales WHERE seller_employee_id=?",
                            (e["id"],),
                        ).fetchall()
                        if datetime_format.is_date_in_range(r["sale_datetime"], d_from, d_to, active_cal)
                    ]
                    s_stat = {
                        "cnt": len(s_rows),
                        "items_cnt": sum(int(r["qty"]) for r in s_rows),
                        "amt": sum(int(r["total_amount"]) for r in s_rows),
                        "prof": sum(int(r["total_profit"]) for r in s_rows),
                    }
                    srv_rows = [
                        r for r in conn.execute(
                            "SELECT service_datetime, service_fee, net_profit FROM service_records WHERE seller_employee_id=?",
                            (e["id"],),
                        ).fetchall()
                        if datetime_format.is_date_in_range(r["service_datetime"], d_from, d_to, active_cal)
                    ]
                    srv_stat = {
                        "cnt": len(srv_rows),
                        "rev": sum(int(r["service_fee"]) for r in srv_rows),
                        "prof": sum(int(r["net_profit"]) for r in srv_rows),
                    }
                    tot_emp_prof = int(s_stat["prof"]) + int(srv_stat["prof"])
                    rows_data.append(
                        [
                            e["updated_at"] or e["created_at"] or "",
                            int(e["id"]),
                            e["name"],
                            e["role"],
                            s_stat["cnt"],
                            s_stat["items_cnt"],
                            f"{int(s_stat['amt']):,}",
                            f"{int(s_stat['prof']):,}",
                            srv_stat["cnt"],
                            f"{int(srv_stat['rev']):,}",
                            f"{int(srv_stat['prof']):,}",
                            f"{tot_emp_prof:,}",
                        ]
                    )
                summary_text = "گزارش جامع عملکرد خرید، فروش و خدمات کارکنان در بازه زمانی انتخابی"

            # ۱۰. گزارش فاکتورهای تسویه‌نشده
            elif rep_type.startswith("۱۰."):
                headers = list(REPORT_AVAILABLE_COLUMNS["۱۰. گزارش فاکتورهای تسویه‌نشده (طلب و بدهی)"])
                sum_receivable, sum_payable = 0, 0
                chk_fa_u = {"pending": "در انتظار وصول", "cleared": "وصول شده", "bounced": "برگشتی"}
                for r in self._execute_scoped_query(conn, """
                    SELECT s.id, s.invoice_number, s.seller_employee_id,
                           s.customer_name, s.total_amount, COALESCE(s.extra_cost_share, 0) AS extra_cost_share,
                           s.paid_amount, s.settlement_status, s.payment_type, s.settlement_subtype,
                           s.check_due_date, s.check_status, s.sale_datetime,
                           s.updated_at, e.name as emp_name
                    FROM sales s LEFT JOIN employees e ON s.seller_employee_id=e.id
                    WHERE s.settlement_status != 'تسویه‌شده'
                """, "s.seller_employee_id").fetchall():
                    line_tot = int(r["total_amount"]) + int(r["extra_cost_share"] or 0)
                    rem_amt = receivable_balance(line_tot, r["paid_amount"], r["settlement_status"])
                    if rem_amt <= 0:
                        continue
                    dt = (r["sale_datetime"] or "")[:10]
                    if not datetime_format.is_date_in_range(dt, d_from, d_to, active_cal):
                        continue
                    if emp_id and r["seller_employee_id"] != emp_id:
                        continue
                    if q_txt and q_txt not in f"{r['invoice_number']} {r['customer_name']} {r['emp_name']}".lower():
                        continue
                    sum_receivable += rem_amt
                    rows_data.append([
                        r["updated_at"] or r["sale_datetime"] or "",
                        "فروش کالا (طلب از مشتری)",
                        r["invoice_number"],
                        r["sale_datetime"],
                        r["customer_name"] or "مشتری",
                        r["emp_name"] or "-",
                        f"{line_tot:,}",
                        f"{int(r['paid_amount']):,}",
                        f"{rem_amt:,}",
                        r["settlement_status"],
                        resolve_detailed_settlement_subtype(r["payment_type"] or "", r["settlement_status"] or "", r["settlement_subtype"] or "", is_purchase=False),
                        r["check_due_date"] or "-",
                        chk_fa_u.get(str(r["check_status"] or ""), "-"),
                    ])
                for r in self._execute_scoped_query(conn, """
                    SELECT b.id, b.batch_code, b.purchase_invoice_code, b.buyer_employee_id,
                           b.purchase_date, b.initial_qty, b.unit_purchase_price, b.extra_cost_total,
                           b.paid_amount, b.settlement_status, b.payment_type, b.settlement_subtype,
                           b.check_due_date, b.check_status, b.supplier_name_snapshot, b.updated_at,
                           COALESCE(sup.name,b.supplier_name_snapshot) as sup_name, e.name as emp_name
                    FROM batches b
                    LEFT JOIN suppliers sup ON b.supplier_id=sup.id LEFT JOIN employees e ON b.buyer_employee_id=e.id
                    WHERE b.settlement_status != 'تسویه‌شده'
                """, "b.buyer_employee_id").fetchall():
                    tot = (int(r["unit_purchase_price"]) * int(r["initial_qty"])) + int(r["extra_cost_total"])
                    rem_amt = receivable_balance(tot, r["paid_amount"], r["settlement_status"])
                    if rem_amt <= 0:
                        continue
                    dt = (r["purchase_date"] or "")[:10]
                    if not datetime_format.is_date_in_range(dt, d_from, d_to, active_cal):
                        continue
                    if emp_id and r["buyer_employee_id"] != emp_id:
                        continue
                    if q_txt and q_txt not in f"{r['purchase_invoice_code']} {r['batch_code']} {r['sup_name']} {r['emp_name']}".lower():
                        continue
                    sum_payable += rem_amt
                    rows_data.append([
                        r["updated_at"] or r["purchase_date"] or "",
                        "خرید محموله (بدهی به تأمین‌کننده)",
                        r["purchase_invoice_code"] or r["batch_code"],
                        r["purchase_date"],
                        r["sup_name"] or "تأمین‌کننده",
                        r["emp_name"] or "-",
                        f"{tot:,}",
                        f"{int(r['paid_amount']):,}",
                        f"{rem_amt:,}",
                        r["settlement_status"],
                        resolve_detailed_settlement_subtype(r["payment_type"] or "", r["settlement_status"] or "", r["settlement_subtype"] or "", is_purchase=True),
                        r["check_due_date"] or "-",
                        chk_fa_u.get(str(r["check_status"] or ""), "-"),
                    ])
                for r in self._execute_scoped_query(conn, """
                    SELECT sr.id, sr.invoice_number, sr.seller_employee_id, sr.technician_employee_id,
                           sr.customer_name, (sr.service_fee + COALESCE(sr.extra_cost_share, 0)) AS service_fee, sr.paid_amount, sr.settlement_status,
                           sr.payment_type, sr.settlement_subtype, sr.check_due_date, sr.check_status,
                           sr.service_datetime, sr.updated_at, e.name as emp_name
                    FROM service_records sr
                    LEFT JOIN employees e ON sr.seller_employee_id=e.id
                    WHERE sr.settlement_status != 'تسویه‌شده'
                """, "sr.seller_employee_id", "sr.technician_employee_id").fetchall():
                    rem_amt = receivable_balance(r["service_fee"], r["paid_amount"], r["settlement_status"])
                    if rem_amt <= 0:
                        continue
                    dt = (r["service_datetime"] or "")[:10]
                    if not datetime_format.is_date_in_range(dt, d_from, d_to, active_cal):
                        continue
                    if emp_id and r["seller_employee_id"] != emp_id and r["technician_employee_id"] != emp_id:
                        continue
                    if q_txt and q_txt not in f"{r['invoice_number']} {r['customer_name']} {r['emp_name']}".lower():
                        continue
                    sum_receivable += rem_amt
                    rows_data.append([
                        r["updated_at"] or r["service_datetime"] or "",
                        "فاکتور خدمات (طلب از مشتری)",
                        r["invoice_number"],
                        r["service_datetime"],
                        r["customer_name"] or "مشتری",
                        r["emp_name"] or "-",
                        f"{int(r['service_fee']):,}",
                        f"{int(r['paid_amount']):,}",
                        f"{rem_amt:,}",
                        r["settlement_status"],
                        resolve_detailed_settlement_subtype(r["payment_type"] or "", r["settlement_status"] or "", r["settlement_subtype"] or "", is_purchase=False),
                        r["check_due_date"] or "-",
                        chk_fa_u.get(str(r["check_status"] or ""), "-"),
                    ])
                summary_text = (
                    f"مجموع طلب از مشتریان: {sum_receivable:,} تومان   |   "
                    f"مجموع بدهی به تأمین‌کنندگان: {sum_payable:,} تومان"
                )

            # ۱۲. گزارش کامل خدمات انجام‌شده
            elif rep_type.startswith("۱۲."):
                headers = list(REPORT_AVAILABLE_COLUMNS["۱۲. گزارش کامل خدمات انجام‌شده"])
                q = conn.execute("""
                    SELECT sr.id, sr.invoice_number, sr.service_id, sr.seller_employee_id,
                           sr.technician_employee_id, sr.service_type, sr.service_name,
                           sr.customer_name, sr.historical_tariff, sr.service_fee, sr.side_cost,
                           COALESCE(sr.extra_cost_share, 0) AS extra_cost_share,
                           sr.paid_amount, sr.net_profit, sr.settlement_status, sr.service_datetime,
                           sr.description, sr.payment_type, sr.settlement_subtype, sr.check_due_date, sr.check_status,
                           sr.created_at, sr.updated_at,
                           COALESCE(sc.code, sr.invoice_number, '-') AS srv_code,
                           e.name as seller_name, tech.name as tech_name
                    FROM service_records sr
                    LEFT JOIN service_catalog sc ON sc.id=sr.service_id
                    LEFT JOIN employees e ON sr.seller_employee_id=e.id
                    LEFT JOIN employees tech ON sr.technician_employee_id=tech.id
                    ORDER BY sr.updated_at DESC, sr.id DESC
                """).fetchall()
                sum_fee, sum_side, sum_net, sum_adjustment, sum_receivable = 0, 0, 0, 0, 0
                chk_fa = {"pending": "در انتظار وصول", "cleared": "وصول شده", "bounced": "برگشتی"}
                for r in q:
                    dt = (r["service_datetime"] or "")[:10]
                    if not datetime_format.is_date_in_range(dt, d_from, d_to, active_cal):
                        continue
                    if not service_is_visible(r["seller_employee_id"], r["technician_employee_id"]):
                        continue
                    if emp_id and r["seller_employee_id"] != emp_id:
                        continue
                    if q_txt and q_txt not in f"{r['invoice_number']} {r['srv_code']} {r['service_name']} {r['customer_name']} {r['description']}".lower():
                        continue
                    srv_extra = int(r["side_cost"] or 0) + int(r["extra_cost_share"] or 0)
                    sum_fee += int(r["service_fee"])
                    sum_side += srv_extra
                    sum_net += int(r["net_profit"])
                    srv_bill = int(r["service_fee"]) + int(r["extra_cost_share"] or 0)
                    adjustment, rem_srv = service_financial_breakdown(
                        srv_bill, r["paid_amount"], r["settlement_status"]
                    )
                    sum_adjustment += adjustment
                    sum_receivable += rem_srv
                    adj_lbl_row = (
                        f"تشدید: {abs(adjustment):,}"
                        if adjustment > 0
                        else (f"تخفیف: {abs(adjustment):,}" if adjustment < 0 else "0")
                    )
                    rows_data.append([
                        r["updated_at"] or r["service_datetime"] or "",
                        int(r["id"]),
                        r["invoice_number"],
                        r["service_datetime"],
                        r["srv_code"] or "-",
                        r["service_type"],
                        r["service_name"],
                        r["seller_name"] or "-",
                        r["tech_name"] or "-",
                        r["customer_name"] or "-",
                        f"{int(r['historical_tariff'] or r['service_fee']):,}",
                        f"{int(r['service_fee']):,}",
                        f"{srv_extra:,}",
                        f"{int(r['paid_amount']):,}",
                        adj_lbl_row,
                        f"{rem_srv:,}",
                        r["settlement_status"],
                        resolve_detailed_settlement_subtype(
                            r["payment_type"] if "payment_type" in r.keys() else "",
                            r["settlement_status"] or "",
                            r["settlement_subtype"] or "",
                            is_purchase=False,
                        ),
                        r["check_due_date"] or "-",
                        chk_fa.get(str(r["check_status"] or ""), "-"),
                        f"{int(r['net_profit']):,}",
                        r["description"] or "-",
                    ])
                adj_lbl = (
                    f"تشدید: {abs(sum_adjustment):,} تومان"
                    if sum_adjustment > 0
                    else (f"تخفیف: {abs(sum_adjustment):,} تومان" if sum_adjustment < 0 else "تخفیف / تشدید: 0 تومان")
                )
                summary_text = (
                    f"کل هزینه خدمات: {sum_fee:,} تومان   |   "
                    f"{adj_lbl}   |   "
                    f"طلب خدمات: {sum_receivable:,} تومان   |   "
                    f"هزینه‌های جانبی: {sum_side:,} تومان   |   "
                    f"سود خالص خدمات: {sum_net:,} تومان"
                )

            # ۱۳. گزارش اقساط و بدهی مشتریان
            elif rep_type.startswith("۱۳."):
                headers = list(REPORT_AVAILABLE_COLUMNS["۱۳. گزارش اقساط و بدهی مشتریان"])
                q = conn.execute("""
                    SELECT ip.id, c.name AS cust_name, c.phone AS cust_phone,
                           COALESCE(s.invoice_number, sr.invoice_number, '-') AS invoice_number,
                           COALESCE(s.seller_employee_id, sr.seller_employee_id) AS owner_emp_id,
                           ip.installment_no, ip.due_date,
                           ip.due_amount, ip.paid_amount, ip.status, ip.updated_at,
                           pl.first_installment_paid
                    FROM installment_payments ip
                    JOIN installment_plans pl ON pl.id = ip.plan_id
                    LEFT JOIN customers c ON c.id = pl.customer_id
                    LEFT JOIN sales s ON s.id = pl.sale_id
                    LEFT JOIN service_records sr ON sr.id = pl.service_record_id
                    ORDER BY ip.due_date ASC, ip.id ASC
                """).fetchall()
                tot_due, tot_paid, tot_rem = 0, 0, 0
                today_s = self.get_today_date_str()[:10]
                for r in q:
                    if not employee_is_visible(r["owner_emp_id"]):
                        continue
                    if emp_id and r["owner_emp_id"] != emp_id:
                        continue
                    d_only = str(r["due_date"] or "")[:10]
                    if d_only and not datetime_format.is_date_in_range(d_only, d_from, d_to, active_cal):
                        continue
                    if q_txt and q_txt not in f"{r['cust_name']} {r['cust_phone']} {r['invoice_number']}".lower():
                        continue
                    due_v = int(r["due_amount"] or 0)
                    paid_v = int(r["paid_amount"] or 0)
                    rem_v = max(0, due_v - paid_v)
                    tot_due += due_v
                    tot_paid += paid_v
                    tot_rem += rem_v
                    st_raw = str(r["status"] or "pending")
                    st_label = "پرداخت‌شده" if st_raw == "paid" else ("معوق" if (today_s and d_only < today_s) else ("جزئی" if st_raw == "partial" else "در انتظار"))
                    rows_data.append([
                        r["updated_at"] or d_only or "",
                        int(r["id"]),
                        r["cust_name"] or "-",
                        r["cust_phone"] or "-",
                        r["invoice_number"] or "-",
                        int(r["installment_no"] or 1),
                        r["due_date"] or "-",
                        f"{due_v:,}",
                        f"{paid_v:,}",
                        f"{rem_v:,}",
                        st_label,
                        "بله" if int(r["first_installment_paid"] or 0) else "خیر",
                    ])
                summary_text = (
                    f"کل اقساط بازه: {tot_due:,} تومان   |   "
                    f"وصول‌شده: {tot_paid:,} تومان   |   "
                    f"مانده مطالبات اقساطی: {tot_rem:,} تومان"
                )

            # ۱۴. گزارش عملکرد بازه‌ای کاربران
            elif rep_type.startswith("۱۴."):
                headers = list(REPORT_AVAILABLE_COLUMNS["۱۴. گزارش عملکرد بازه‌ای کاربران"])
                perf_rows = self.app_services.get_employee_performance(
                    date_from=d_from,
                    date_to=d_to,
                    visible_employee_ids=self._visible_employee_ids(),
                )
                tot_rev_u, tot_prof_u = 0, 0
                for pr in perf_rows:
                    if emp_id and int(pr["employee_id"]) != int(emp_id):
                        continue
                    if q_txt and q_txt not in f"{pr['name']} {pr['role']}".lower():
                        continue
                    tot_rev_u += int(pr["sale_revenue"])
                    tot_prof_u += int(pr["total_profit"])
                    rows_data.append([
                        "",
                        pr["employee_id"],
                        pr["name"],
                        pr["role"],
                        pr["sale_invoices"],
                        pr["sale_qty"],
                        f"{pr['sale_revenue']:,}",
                        f"{pr['sale_discount']:,}",
                        f"{pr['sale_profit']:,}",
                        pr["service_count"],
                        f"{pr['service_revenue']:,}",
                        f"{pr['service_profit']:,}",
                        pr["upgrade_count"],
                        f"{pr['upgrade_labor']:,}",
                        f"{pr['installments_collected']:,}",
                        f"{pr['total_profit']:,}",
                    ])
                summary_text = (
                    f"تعداد کاربران: {len(rows_data)}   |   "
                    f"جمع فروش بازه: {tot_rev_u:,} تومان   |   "
                    f"مجموع سودآوری: {tot_prof_u:,} تومان"
                )

            # ۱۵. گزارش پیش‌فاکتورها
            elif rep_type.startswith("۱۵."):
                headers = list(REPORT_AVAILABLE_COLUMNS["۱۵. گزارش پیش‌فاکتورها"])
                pf_rows = self.app_services.list_proforma_invoices(
                    include_converted=True,
                    visible_employee_ids=self._visible_employee_ids(),
                )
                tot_pf = 0
                st_pf_fa = {"open": "باز", "converted": "تبدیل‌شده", "expired": "منقضی", "cancelled": "لغوشده"}
                for pf in pf_rows:
                    d_only = str(pf.get("proforma_datetime") or "")[:10]
                    if d_only and not datetime_format.is_date_in_range(d_only, d_from, d_to, active_cal):
                        continue
                    conv_inv = str(
                        pf.get("converted_sale_invoice")
                        or pf.get("converted_service_invoice")
                        or pf.get("converted_invoice_number")
                        or "-"
                    ).strip() or "-"
                    if q_txt and q_txt not in f"{pf.get('proforma_number')} {pf.get('customer_name')} {pf.get('customer_phone')} {conv_inv}".lower():
                        continue
                    tot_pf += int(pf.get("total_amount") or 0)
                    rows_data.append([
                        pf.get("updated_at") or pf.get("proforma_datetime") or "",
                        int(pf["id"]),
                        pf.get("proforma_number") or "-",
                        pf.get("proforma_datetime") or "-",
                        pf.get("valid_until") or "-",
                        pf.get("customer_name") or "-",
                        pf.get("customer_phone") or "-",
                        pf.get("seller_name") or "-",
                        int(pf.get("item_count") or 0),
                        f"{int(pf.get('total_amount') or 0):,}",
                        st_pf_fa.get(str(pf.get("status") or "open"), str(pf.get("status") or "open")),
                        conv_inv,
                        pf.get("notes") or "-",
                    ])
                summary_text = f"تعداد پیش‌فاکتور: {len(rows_data)}   |   جمع کل مبلغ پیش‌فاکتورها: {tot_pf:,} تومان"

            # ۱۶. گزارش اقساط تأمین‌کنندگان
            elif rep_type.startswith("۱۶."):
                headers = list(REPORT_AVAILABLE_COLUMNS["۱۶. گزارش اقساط تأمین‌کنندگان"])
                today_s = self.get_today_date_str()[:10]
                tot_due, tot_paid, tot_rem = 0, 0, 0
                si_rows = conn.execute("""
                    SELECT sp.id, sp.installment_no, sp.due_date, sp.due_amount, sp.paid_amount,
                           sp.status, sp.updated_at,
                           b.buyer_employee_id AS buyer_emp_id,
                           sup.name AS supplier_name, sup.phone AS supplier_phone,
                           COALESCE(NULLIF(TRIM(pl.purchase_invoice_code), ''), b.purchase_invoice_code, b.batch_code, '-') AS purchase_invoice_code,
                           COALESCE(b.invoice_number, '-') AS supplier_invoice_number
                    FROM supplier_installment_payments sp
                    JOIN supplier_installment_plans pl ON pl.id = sp.plan_id
                    LEFT JOIN suppliers sup ON sup.id = pl.supplier_id
                    LEFT JOIN batches b ON b.id = pl.batch_id
                    ORDER BY sp.due_date ASC, sp.id ASC
                """).fetchall()
                for si in si_rows:
                    if not employee_is_visible(si["buyer_emp_id"]):
                        continue
                    if emp_id and si["buyer_emp_id"] != emp_id:
                        continue
                    d_only = str(si["due_date"] or "")[:10]
                    if d_only and not datetime_format.is_date_in_range(d_only, d_from, d_to, active_cal):
                        continue
                    if q_txt and q_txt not in f"{si['supplier_name']} {si['purchase_invoice_code']} {si['supplier_invoice_number']}".lower():
                        continue
                    due_v = int(si["due_amount"] or 0)
                    paid_v = int(si["paid_amount"] or 0)
                    rem_v = max(0, due_v - paid_v)
                    tot_due += due_v
                    tot_paid += paid_v
                    tot_rem += rem_v
                    st_raw = str(si["status"] or "pending")
                    st_label = "پرداخت‌شده" if st_raw == "paid" else ("معوق" if (today_s and d_only < today_s) else ("جزئی" if st_raw == "partial" else "در انتظار"))
                    rows_data.append([
                        si["updated_at"] or si["due_date"] or "",
                        int(si["id"]),
                        si["supplier_name"] or "-",
                        si["supplier_phone"] or "-",
                        si["purchase_invoice_code"] or "-",
                        si["supplier_invoice_number"] or "-",
                        int(si["installment_no"] or 1),
                        si["due_date"] or "-",
                        f"{due_v:,}",
                        f"{paid_v:,}",
                        f"{rem_v:,}",
                        st_label,
                    ])
                summary_text = (
                    f"کل اقساط بازه: {tot_due:,} تومان   |   "
                    f"پرداخت‌شده: {tot_paid:,} تومان   |   "
                    f"مانده بدهی اقساط تأمین‌کننده: {tot_rem:,} تومان"
                )

            else:
                custom_defs = self._get_custom_report_definitions()
                exp_cfgs = self._get_report_excel_export_configs()
                if rep_type in custom_defs:
                    selected_cols = exp_cfgs.get(rep_type, custom_defs[rep_type])
                    headers = list(selected_cols)
                    joined_query = conn.execute("""
                        SELECT s.id as sale_id, s.invoice_number, s.sale_datetime, s.qty,
                               s.suggested_unit_price, s.actual_unit_price, s.unit_cost_price,
                               s.unit_discount, s.total_discount, s.price_Markup_unit,
                               s.unit_profit, s.total_profit, s.total_amount, COALESCE(s.extra_cost_share, 0) AS extra_cost_share, s.paid_amount,
                               s.settlement_status, s.payment_type, s.settlement_subtype, s.check_due_date, s.check_status,
                               s.warranty_company, s.warranty_end,
                               s.serial_number, s.customer_name, s.customer_phone,
                               s.specifications, s.colors_json, s.updated_at, s.seller_employee_id,
                               p.code as p_code, p.serial_number as prod_serial, p.category,
                               p.sub_category, p.brand, p.model, p.specs_json, p.description as prod_desc,
                               p.reorder_point, p.default_profit_pct,
                               b.batch_code, b.purchase_invoice_code, b.invoice_number as batch_inv, b.purchase_date,
                               b.initial_qty as batch_initial_qty, b.sold_qty as batch_sold_qty,
                               b.remaining_qty as batch_remaining_qty, b.unit_purchase_price,
                               b.extra_cost_total, b.upgrade_cost_unit, b.unit_cost_price as batch_unit_cost,
                               b.suggested_sell_price as batch_suggested_sell, b.profit_pct as batch_profit_pct,
                               b.paid_amount as batch_paid, b.settlement_status as batch_settlement, b.payment_type as batch_payment_type,
                               b.settlement_subtype as batch_subtype, b.check_due_date as batch_chk_due,
                               b.check_status as batch_chk_status,
                               b.serial_numbers as batch_serials, b.colors_json as batch_colors_json,
                               b.initial_specs as batch_initial_specs,
                               COALESCE(sup.name, b.supplier_name_snapshot) as sup_name,
                               e.name as emp_name,
                               buyer.name as buyer_name
                        FROM sales s
                        JOIN products p ON s.product_id=p.id
                        JOIN batches b ON s.batch_id=b.id
                        LEFT JOIN suppliers sup ON b.supplier_id=sup.id
                        LEFT JOIN employees e ON s.seller_employee_id=e.id
                        LEFT JOIN employees buyer ON b.buyer_employee_id=buyer.id
                        ORDER BY s.updated_at DESC, s.id DESC
                    """).fetchall()

                    for r in joined_query:
                        dt = (r["sale_datetime"] or "")[:10]
                        if not datetime_format.is_date_in_range(dt, d_from, d_to, active_cal):
                            continue
                        if not employee_is_visible(r["seller_employee_id"]):
                            continue
                        if emp_id and r["seller_employee_id"] != emp_id:
                            continue
                        if cat and cat != "همه دسته‌ها" and r["category"] != cat:
                            continue
                        search_haystack = f"{r['invoice_number']} {r['p_code']} {r['batch_inv'] or ''} {r['prod_serial'] or ''} {r['serial_number'] or ''} {r['customer_name'] or ''} {r['customer_phone'] or ''} {r['brand']} {r['model']} {r['purchase_invoice_code'] or r['batch_code']}".lower()
                        if q_txt and q_txt not in search_haystack:
                            continue

                        pinv_disp = r["purchase_invoice_code"] or r["batch_code"]
                        try:
                            _custom_specs = json.loads(r["specs_json"] or "{}")
                        except (TypeError, ValueError, json.JSONDecodeError):
                            _custom_specs = {}
                        val_map = {
                            "کد کالا": r["p_code"],
                            "شماره سریال": r["prod_serial"] or r["serial_number"] or "-",
                            "دسته‌بندی": r["category"],
                            "زیرمجموعه": r["sub_category"],
                            "برند": r["brand"],
                            "مدل": r["model"],
                            "مشخصات فنی": self._format_specs_for_display(_custom_specs, r["category"]),
                            "موجودی کل": r["batch_remaining_qty"],
                            "تعداد فروش": r["qty"],
                            "حداقل موجودی": r["reorder_point"],
                            "درصد سود (%)": r["default_profit_pct"],
                            "وضعیت موجودی": "موجود" if r["batch_remaining_qty"] > r["reorder_point"] else ("کم‌موجود" if r["batch_remaining_qty"] > 0 else "ناموجود"),
                            "توضیحات": r["prod_desc"] or "-",
                            "شناسه فاکتور خرید": pinv_disp,
                            "کد محموله": pinv_disp,
                            "شناسه فاکتور تأمین‌کننده": r["batch_inv"] or "-",
                            "تأمین‌کننده": r["sup_name"] or "-",
                            "مسئول خرید": r["buyer_name"] or "-",
                            "شماره فاکتور خرید": r["batch_inv"] or "-",
                            "تاریخ خرید": r["purchase_date"] or "-",
                            "ساعت خرید": (
                                r["purchase_date"].split(" ", 1)[1].strip()
                                if r["purchase_date"] and " " in r["purchase_date"]
                                else "-"
                            ),
                            "تعداد خرید": r["batch_initial_qty"],
                            "تعداد فروش محموله": r["batch_sold_qty"],
                            "موجودی فعلی محموله": r["batch_remaining_qty"],
                            "قیمت خرید واحد": f"{r['unit_purchase_price']:,}",
                            "هزینه جانبی کل": f"{r['extra_cost_total']:,}",
                            "هزینه ارتقا واحد": f"{r['upgrade_cost_unit']:,}",
                            "بهای تمام‌شده واحد": f"{r['batch_unit_cost']:,}",
                            "قیمت فروش پیشنهادی": f"{r['batch_suggested_sell']:,}",
                            "درصد سود (%) محموله": r["batch_profit_pct"],
                            "وضعیت تسویه خرید": r["batch_settlement"],
                            "نحوه تسویه خرید": resolve_detailed_settlement_subtype(
                                r["batch_payment_type"] if "batch_payment_type" in r.keys() else "",
                                r["batch_settlement"] or "",
                                r["batch_subtype"] or "",
                                is_purchase=True,
                            ),
                            "سررسید چک خرید": r["batch_chk_due"] or "-",
                            "وضعیت چک خرید": {"pending": "در انتظار وصول", "cleared": "وصول شده", "bounced": "برگشتی"}.get(str(r["batch_chk_status"] or ""), "-"),
                            "پرداخت‌شده خرید": f"{r['batch_paid']:,}",
                            "مانده بدهی خرید": f"{receivable_balance((r['unit_purchase_price'] * r['batch_initial_qty'] + r['extra_cost_total']), r['batch_paid'], r['batch_settlement']):,}",
                            "مشخصات فنی محموله": r["batch_initial_specs"] or "-",
                            "بهای کل محموله (تومان)": f"{(r['unit_purchase_price'] * r['batch_initial_qty'] + r['extra_cost_total']):,}",
                            "رنگ‌های محموله": "، ".join(self._decode_colors(r["batch_colors_json"])) or "-",
                            "شناسه فاکتور فروش": r["invoice_number"],
                            "شماره فاکتور فروش": r["invoice_number"],
                            "تاریخ و ساعت فروش": r["sale_datetime"],
                            "فروشنده": r["emp_name"] or "-",
                            "نام مشتری": r["customer_name"] or "-",
                            "شماره تماس مشتری": r["customer_phone"] or "-",
                            "تعداد فروش": r["qty"],
                            "قیمت پیشنهادی واحد فروش": f"{r['suggested_unit_price']:,}",
                            "قیمت فروش واحد": f"{r['actual_unit_price']:,}",
                            "تخفیف / تشدید": format_Signed_diff(r["actual_unit_price"], r["suggested_unit_price"], r["qty"]),
                            "بهای تمام‌شده واحد فروش": f"{r['unit_cost_price']:,}",
                            "سود هر واحد": f"{r['unit_profit']:,}",
                            "سود کل فروش": f"{r['total_profit']:,}",
                            "مبلغ کل فاکتور": f"{(int(r['total_amount'] or 0) + int(r['extra_cost_share'] or 0)):,}",
                            "دریافتی فروش": f"{r['paid_amount']:,}",
                            "مانده حساب فروش": f"{receivable_balance(int(r['total_amount'] or 0) + int(r['extra_cost_share'] or 0), r['paid_amount'], r['settlement_status']):,}",
                            "وضعیت تسویه فروش": r["settlement_status"],
                            "نحوه تسویه فروش": resolve_detailed_settlement_subtype(
                                r["payment_type"] if "payment_type" in r.keys() else "",
                                r["settlement_status"] or "",
                                r["settlement_subtype"] or "",
                                is_purchase=False,
                            ),
                            "سررسید چک فروش": r["check_due_date"] or "-",
                            "وضعیت چک فروش": {"pending": "در انتظار وصول", "cleared": "وصول شده", "bounced": "برگشتی"}.get(str(r["check_status"] or ""), "-"),
                            "گارانتی و انقضا": f"{r['warranty_company']} ({r['warranty_end']})".strip(" ()") or "-",
                            "شماره سریال فروخته‌شده": r["serial_number"] or "-",
                            "مشخصات فنی فروخته‌شده": r["specifications"] or "-",
                            "رنگ‌های فروخته‌شده": "، ".join(self._decode_colors(r["colors_json"])) or "-",
                        }
                        row_vals = [r["updated_at"] or r["sale_datetime"] or ""] + [str(val_map.get(col, "-")) for col in selected_cols]
                        rows_data.append(row_vals)
                    summary_text = f"گزارش سفارشی «{rep_type}» | تعداد ردیف‌ها: {len(rows_data)}"

        if rows_data:
            sort_mode = self.cb_rep_sort.currentData() or "activity_desc"
            rows_data.sort(
                key=_report_sort_key(rows_data, headers, sort_mode),
                reverse=sort_mode.endswith("_desc") or sort_mode == "activity_desc",
            )
            rows_data = [row[1:] for row in rows_data]
        self._current_report_raw_headers = list(headers)
        self.tbl_report.setSortingEnabled(False)
        self.tbl_report.clear()
        self.tbl_report.setColumnCount(len(headers))
        _rep_lang = get_active_language()
        self.tbl_report.setHorizontalHeaderLabels([tr(h, lang=_rep_lang) for h in headers])
        for idx, h_text in enumerate(headers):
            h_item = self.tbl_report.horizontalHeaderItem(idx)
            if h_item:
                h_item.setToolTip(h_text)
        self._populate_table_safely(self.tbl_report, rows_data)
        self.lbl_rep_totals.setText(summary_text)

    def _export_current_report(self):
        if not self._require_license_feature("excel_report_export"):
            return
        # بند ۹: نام‌گذاری خودکار فایل بر اساس تاریخ روز (مثلاً R14050809_115300.xlsx)
        default_path = get_next_excel_filename(
            os.path.expanduser("~"),
            "R",
            calendar_mode=self.get_active_calendar(),
            tz_name=self.get_active_timezone() if hasattr(self, "get_active_timezone") else None,
        )
        path, _ = QFileDialog.getSaveFileName(
            self,
            "ذخیره گزارش جامع در فایل اکسل",
            default_path,
            "Excel Files (*.xlsx)",
        )
        if not path:
            return
        _rep_lang = get_active_language()
        display_headers = [
            self.tbl_report.horizontalHeaderItem(i).text()
            for i in range(self.tbl_report.columnCount())
        ]
        raw_headers = list(getattr(self, "_current_report_raw_headers", []) or display_headers)
        if len(raw_headers) != len(display_headers):
            raw_headers = display_headers
        rows = []
        for r in range(self.tbl_report.rowCount()):
            rows.append(
                [
                    self.tbl_report.item(r, c).text()
                    if self.tbl_report.item(r, c)
                    else ""
                    for c in range(self.tbl_report.columnCount())
                ]
            )
        rep_type = self.cb_rep_type.currentText()
        try:
            export_configs = json.loads(self.db.get_setting("report_excel_export_configs", "{}") or "{}")
        except (TypeError, ValueError, json.JSONDecodeError):
            export_configs = {}

        headers = display_headers
        if rep_type in export_configs and export_configs[rep_type]:
            custom_columns = export_configs[rep_type]
            raw_to_idx = {h: idx for idx, h in enumerate(raw_headers)}
            valid_col_indices = [
                (display_headers[raw_to_idx[col_name]], raw_to_idx[col_name])
                for col_name in custom_columns
                if col_name in raw_to_idx
            ]
            if valid_col_indices:
                headers = [item[0] for item in valid_col_indices]
                selected_indices = [item[1] for item in valid_col_indices]
                rows = [[row[idx] for idx in selected_indices] for row in rows]

        export_table_to_excel(
            rep_type,
            headers,
            rows,
            path,
            summary_text=self.lbl_rep_totals.text(),
            shop_name=(self.db.get_setting("shop_name", "فروشگاه من") or "فروشگاه من").strip(),
            lang=_rep_lang,
        )
        QMessageBox.information(
            self, "خروجی اکسل", f"فایل گزارش با موفقیت ذخیره شد:\n{path}"
        )

    # =========================================================================
    # ۹. تب مدیریت کاربران (بند ۲ و ۱۱: رفع کامل باگ نمایش جدول کاربران)
    # =========================================================================
    def _init_tab_employees(self):
        tab = QWidget()
        layout = QVBoxLayout(tab)
        self.selected_emp_id = None

        gb = QGroupBox("مدیریت کاربران، نقش‌ها، سطوح دسترسی و رمز ورود")
        grid = QGridLayout(gb)

        self.ed_emp_name = SmartLineEdit("")
        self.ed_emp_name.setPlaceholderText("نام و نام خانوادگی کاربر...")
        self.cb_emp_role = QComboBox()
        self.cb_emp_role.addItems(
            ["مدیر", "فروشنده", "مسئول خرید", "تکنسین فنی"]
        )
        self.ed_emp_phone = SmartLineEdit("")
        self.ed_emp_phone.setPlaceholderText("شماره تماس...")
        self.ed_emp_pass = QLineEdit()
        self.ed_emp_pass.setEchoMode(QLineEdit.Password)
        self.ed_emp_pass.setPlaceholderText("رمز عبور جدید کاربر (در صورت نیاز)...")
        self.lbl_emp_pass = QLabel("رمز عبور:")
        self.cb_emp_perm = QComboBox()
        for access_level in self._get_access_levels():
            self.cb_emp_perm.addItem(access_level["name"], access_level["name"])
        self.chk_emp_active = QCheckBox("کاربر فعال است")
        self.chk_emp_active.setChecked(True)

        grid.addWidget(QLabel("نام کاربر:"), 0, 0)
        grid.addWidget(self.ed_emp_name, 0, 1)
        grid.addWidget(QLabel("نقش:"), 0, 2)
        grid.addWidget(self.cb_emp_role, 0, 3)
        grid.addWidget(QLabel("تلفن:"), 0, 4)
        grid.addWidget(self.ed_emp_phone, 0, 5)

        grid.addWidget(QLabel("سطح دسترسی:"), 1, 0)
        grid.addWidget(self.cb_emp_perm, 1, 1)
        grid.addWidget(self.lbl_emp_pass, 1, 2)
        grid.addWidget(self.ed_emp_pass, 1, 3)
        grid.addWidget(self.chk_emp_active, 1, 4, 1, 2, Qt.AlignRight)
        for col in (1, 3, 5):
            grid.setColumnStretch(col, 1)

        btn_row = QHBoxLayout()
        btn_clr_emp = QPushButton("پاک کردن فرم")
        btn_clr_emp.setObjectName("btnSecondary")
        btn_clr_emp.clicked.connect(self._clear_employee_form)
        btn_add = QPushButton("➕ افزودن کاربر جدید")
        btn_add.clicked.connect(self._add_employee)
        btn_edit = QPushButton("✏️ ویرایش کاربر")
        btn_edit.setObjectName("btnSuccess")
        btn_edit.clicked.connect(self._update_employee)
        btn_del = QPushButton("🗑️ حذف کاربر")
        btn_del.setObjectName("btnDanger")
        btn_del.clicked.connect(self._delete_employee)
        btn_row.addWidget(btn_clr_emp)
        btn_row.addWidget(btn_add)
        btn_row.addWidget(btn_edit)
        btn_row.addWidget(btn_del)
        self.btn_manage_emp_pass = QPushButton("🔑 تغییر / حذف رمز عبور")
        self.btn_manage_emp_pass.setObjectName("btnSecondary")
        self.btn_manage_emp_pass.setToolTip("تغییر یا حذف رمز عبور کاربر انتخاب‌شده با تأیید رمز فعلی")
        self.btn_manage_emp_pass.setVisible(False)
        self.btn_manage_emp_pass.clicked.connect(self._manage_employee_password)
        btn_row.addWidget(self.btn_manage_emp_pass)
        btn_row.addStretch()
        grid.addLayout(btn_row, 2, 0, 1, 6)

        self.employees_subtabs = QTabWidget()

        sub_emp_main = QWidget()
        v_emp_main = QVBoxLayout(sub_emp_main)
        v_emp_main.setContentsMargins(8, 8, 8, 8)
        v_emp_main.setSpacing(8)
        v_emp_main.addWidget(gb)

        self.tbl_employees = self._create_table(
            [
                "شناسه",
                "نام کاربر",
                "نقش",
                "تلفن تماس",
                "سطح دسترسی",
                "دارای رمز عبور",
                "وضعیت فعالیت",
                "تاریخ ایجاد",
                "تاریخ ویرایش",
                "آخرین ورود",
            ]
        )
        self.tbl_employees.setMinimumHeight(290)
        self.tbl_employees.itemSelectionChanged.connect(self._on_emp_selected)
        self._add_table_search(btn_row, self.tbl_employees, "employees", "🔍 جست‌وجو در کارکنان...")
        v_emp_main.addWidget(self.tbl_employees, 1)

        # زیرتب ۲: گزارش بازه‌ای عملکرد کاربران (REQ-06)
        sub_emp_perf = QWidget()
        v_emp_perf = QVBoxLayout(sub_emp_perf)
        v_emp_perf.setContentsMargins(8, 8, 8, 8)
        v_emp_perf.setSpacing(8)
        gb_perf = QGroupBox("📊 گزارش عملکرد کاربران (در بازه زمانی)")
        perf_v = QVBoxLayout(gb_perf)
        perf_flt = QHBoxLayout()
        self.cb_emp_perf_preset = QComboBox()
        self.cb_emp_perf_preset.addItems(["همه زمان‌ها", "امروز", "هفته گذشته", "یک ماه گذشته", "سال گذشته", "بازه دستی"])
        self.cb_emp_perf_preset.currentTextChanged.connect(self._on_emp_perf_preset_changed)
        self.dt_emp_perf_from = JalaliDateEdit(default_today=False)
        _emp_cal = self.get_active_calendar()
        self.dt_emp_perf_from.set_date("1400/01/01" if _emp_cal == "jalali" else ("1441/01/01" if _emp_cal == "hijri" else "2020/01/01"))
        self.dt_emp_perf_from.dateChanged.connect(self._refresh_employee_performance_table)
        self.dt_emp_perf_to = JalaliDateEdit(default_today=True)
        self.dt_emp_perf_to.dateChanged.connect(self._refresh_employee_performance_table)
        btn_perf_refresh = QPushButton("🔄 بروزرسانی")
        btn_perf_refresh.clicked.connect(self._refresh_employee_performance_table)
        btn_perf_excel = QPushButton("📤 خروجی اکسل")
        btn_perf_excel.setObjectName("btnSuccess")
        btn_perf_excel.clicked.connect(self._export_employee_performance_excel)
        perf_flt.addWidget(QLabel("بازه زمانی:"))
        perf_flt.addWidget(self.cb_emp_perf_preset)
        perf_flt.addWidget(QLabel("از تاریخ:"))
        perf_flt.addWidget(self.dt_emp_perf_from)
        perf_flt.addWidget(QLabel("تا تاریخ:"))
        perf_flt.addWidget(self.dt_emp_perf_to)
        perf_flt.addWidget(btn_perf_refresh)
        perf_flt.addWidget(btn_perf_excel)
        perf_v.addLayout(perf_flt)

        self.tbl_emp_performance = self._create_table(
            [
                "شناسه", "نام کاربر", "نقش", "تعداد فاکتور فروش", "تعداد اقلام فروش",
                "جمع فروش (تومان)", "تخفیف کل (تومان)", "سود فروش (تومان)", "تعداد خدمات",
                "درآمد خدمات (تومان)", "سود خدمات (تومان)", "تعداد ارتقا", "درآمد ارتقا (تومان)",
                "اقساط وصول‌شده (تومان)", "مجموع سودآوری (تومان)",
            ]
        )
        self.tbl_emp_performance.setMinimumHeight(290)
        self._add_table_search(perf_flt, self.tbl_emp_performance, "employee_performance", "🔍 جست‌وجو در عملکرد کاربران...")
        perf_v.addWidget(self.tbl_emp_performance, 1)
        v_emp_perf.addWidget(gb_perf, 1)

        self.employees_subtabs.addTab(sub_emp_main, "👥 مدیریت حساب کاربران")
        self.employees_subtabs.addTab(sub_emp_perf, "📊 عملکرد کاربران")
        layout.addWidget(self.employees_subtabs, 1)

        self._add_scrollable_tab(tab, "👤 مدیریت کاربران")

    def _on_emp_perf_preset_changed(self, preset: str):
        cal = self.get_active_calendar()
        today = self.get_today_date_str()
        def _off(days: int) -> str:
            return add_jalali_days(today, -days, cal_type=cal)
        if preset == "همه زمان‌ها":
            self.dt_emp_perf_from.set_date("1400/01/01" if cal == "jalali" else ("1441/01/01" if cal == "hijri" else "2020/01/01"))
            self.dt_emp_perf_to.set_date(today)
        elif preset == "امروز":
            self.dt_emp_perf_from.set_date(today)
            self.dt_emp_perf_to.set_date(today)
        elif preset == "هفته گذشته":
            self.dt_emp_perf_from.set_date(_off(7))
            self.dt_emp_perf_to.set_date(today)
        elif preset == "یک ماه گذشته":
            self.dt_emp_perf_from.set_date(_off(30))
            self.dt_emp_perf_to.set_date(today)
        elif preset == "سال گذشته":
            self.dt_emp_perf_from.set_date(_off(365))
            self.dt_emp_perf_to.set_date(today)
        self._refresh_employee_performance_table()

    def _refresh_employee_performance_table(self):
        if not hasattr(self, "tbl_emp_performance"):
            return
        if not self._is_license_feature_enabled("user_performance"):
            self._populate_table_safely(self.tbl_emp_performance, [])
            return
        d_from = self.dt_emp_perf_from.get_date() if hasattr(self, "dt_emp_perf_from") else ""
        d_to = self.dt_emp_perf_to.get_date() if hasattr(self, "dt_emp_perf_to") else ""
        rows = self.db.get_employee_performance_report(
            date_from=d_from,
            date_to=d_to,
            visible_employee_ids=self._visible_employee_ids(),
        )
        data = [
            [
                r["employee_id"],
                r["name"],
                r["role"],
                r["sale_invoices"],
                r["sale_qty"],
                f"{r['sale_revenue']:,}",
                f"{r['sale_discount']:,}",
                f"{r['sale_profit']:,}",
                r["service_count"],
                f"{r['service_revenue']:,}",
                f"{r['service_profit']:,}",
                r["upgrade_count"],
                f"{r['upgrade_labor']:,}",
                f"{r['installments_collected']:,}",
                f"{r['total_profit']:,}",
            ]
            for r in rows
        ]
        self._populate_table_safely(self.tbl_emp_performance, data)

    def _export_employee_performance_excel(self):
        if not self._require_license_feature("user_performance"):
            return
        if not self._require_license_feature("excel_report_export"):
            return
        if not hasattr(self, "tbl_emp_performance"):
            return
        default_path = get_next_excel_filename(os.path.expanduser("~"), "EMP_")
        path, _ = QFileDialog.getSaveFileName(
            self, "خروجی اکسل عملکرد کاربران", default_path, "Excel Files (*.xlsx)"
        )
        if not path:
            return
        headers = [
            self.tbl_emp_performance.horizontalHeaderItem(i).text()
            for i in range(self.tbl_emp_performance.columnCount())
        ]
        rows = [
            [
                self.tbl_emp_performance.item(r, c).text() if self.tbl_emp_performance.item(r, c) else ""
                for c in range(self.tbl_emp_performance.columnCount())
            ]
            for r in range(self.tbl_emp_performance.rowCount())
        ]
        d_from = self.dt_emp_perf_from.get_date() if hasattr(self, "dt_emp_perf_from") else ""
        d_to = self.dt_emp_perf_to.get_date() if hasattr(self, "dt_emp_perf_to") else ""
        export_table_to_excel(
            "گزارش بازه‌ای عملکرد کاربران",
            headers,
            rows,
            path,
            summary_text=f"بازه گزارش: {d_from} تا {d_to}",
            shop_name=(self.db.get_setting("shop_name", "فروشگاه من") or "فروشگاه من").strip(),
        )
        QMessageBox.information(self, "خروجی اکسل", f"فایل گزارش عملکرد کاربران ذخیره شد:\n{path}")

    def _clear_employee_form(self):
        self.selected_emp_id = None
        self.ed_emp_name.clear()
        self.ed_emp_phone.clear()
        self.ed_emp_pass.clear()
        self.ed_emp_pass.setPlaceholderText("رمز عبور جدید کاربر (در صورت نیاز)...")
        self.cb_emp_role.setCurrentIndex(0)
        self.cb_emp_perm.setCurrentIndex(0)
        self.chk_emp_active.setChecked(True)
        if hasattr(self, "btn_manage_emp_pass"):
            self.btn_manage_emp_pass.setVisible(False)
        if hasattr(self, "lbl_emp_pass"):
            self.lbl_emp_pass.setVisible(True)
        self.ed_emp_pass.setVisible(True)
        self.tbl_employees.clearSelection()

    def _add_employee(self):
        if not self._require_license_write_allowed():
            return
        name = self.ed_emp_name.text().strip()
        if not name:
            QMessageBox.warning(self, "خطا", "نام کاربر را وارد کنید.")
            return
        raw_pass = normalize_digits(self.ed_emp_pass.text().strip())
        if self.db.cfg.get("require_login_password", False) and self.chk_emp_active.isChecked() and not raw_pass:
            QMessageBox.warning(
                self, "رمز عبور لازم است",
                "تا زمانی که اجبار رمز عبور فعال است، کاربر فعال باید هنگام ثبت رمز تعیین کند."
            )
            return
        hashed = hash_password(raw_pass) if raw_pass else ""
        role_val = self.cb_emp_role.currentText()
        phone_val = self.ed_emp_phone.text().strip()
        perm_val = self.cb_emp_perm.currentText()
        is_act = 1 if self.chk_emp_active.isChecked() else 0
        try:
            def _tx(conn):
                conn.execute(
                    """
                    INSERT INTO employees (name, role, phone, password, permissions, is_active)
                    VALUES (?, ?, ?, ?, ?, ?)
                    """,
                    (name, role_val, phone_val, hashed, perm_val, is_act),
                )

            self.db.run_write_transaction(_tx)
            self.ed_emp_name.clear()
            self.ed_emp_phone.clear()
            self.ed_emp_pass.clear()
            self.refresh_all_data()
        except Exception as e:
            QMessageBox.critical(self, "خطا در ثبت کاربر", str(e))

    def _on_emp_selected(self):
        items = self.tbl_employees.selectedItems()
        if not items:
            self.selected_emp_id = None
            if hasattr(self, "btn_manage_emp_pass"):
                self.btn_manage_emp_pass.setVisible(False)
            if hasattr(self, "lbl_emp_pass"):
                self.lbl_emp_pass.setVisible(True)
            self.ed_emp_pass.setVisible(True)
            return
        r = items[0].row()
        self.selected_emp_id = int(self.tbl_employees.item(r, 0).text())
        with self.db.get_connection() as conn:
            emp = conn.execute(
                "SELECT id, name, role, phone, is_active, permissions, password, created_at, updated_at FROM employees WHERE id=?", (self.selected_emp_id,)
            ).fetchone()
            if emp:
                self.ed_emp_name.setText(emp["name"])
                self.cb_emp_role.setCurrentText(emp["role"])
                self.ed_emp_phone.setText(emp["phone"] or "")
                # مورد ۵: رمز عبور هرگز در فیلد بازخوانی و نمایش داده نمی‌شود
                self.ed_emp_pass.clear()
                self.cb_emp_perm.setCurrentText(emp["permissions"] or "")
                self.chk_emp_active.setChecked(emp["is_active"] == 1)
                has_pwd = bool(str(emp["password"] or "").strip())
                if hasattr(self, "btn_manage_emp_pass"):
                    self.btn_manage_emp_pass.setVisible(has_pwd)
                if hasattr(self, "lbl_emp_pass"):
                    self.lbl_emp_pass.setVisible(not has_pwd)
                self.ed_emp_pass.setVisible(not has_pwd)
                if not has_pwd:
                    self.ed_emp_pass.setPlaceholderText("تعیین رمز عبور برای این کاربر...")
                else:
                    self.ed_emp_pass.setPlaceholderText("رمز عبور جدید کاربر (در صورت نیاز)...")

    def _update_employee(self):
        if not self._require_license_write_allowed():
            return
        if not self.selected_emp_id:
            return
        edited_emp_id = int(self.selected_emp_id)
        new_raw = normalize_digits(self.ed_emp_pass.text().strip())
        emp_name = self.ed_emp_name.text().strip()
        emp_role = self.cb_emp_role.currentText()
        emp_phone = self.ed_emp_phone.text().strip()
        emp_perm = self.cb_emp_perm.currentText()
        is_act = 1 if self.chk_emp_active.isChecked() else 0

        with self.db.get_connection() as conn:
            emp = conn.execute(
                "SELECT password FROM employees WHERE id=?", (edited_emp_id,)
            ).fetchone()
            if not emp:
                return
            saved_hash = emp["password"] or ""
            if (
                self.db.cfg.get("require_login_password", False)
                and self.chk_emp_active.isChecked()
                and not saved_hash
                and not new_raw
            ):
                QMessageBox.warning(
                    self, "رمز عبور لازم است",
                    "این کاربر فعال باید پیش از ذخیره اطلاعات، رمز عبور دریافت کند."
                )
                return

        def _tx(conn):
            if new_raw and not saved_hash:
                conn.execute(
                    """
                    UPDATE employees SET name=?, role=?, phone=?, password=?, permissions=?, is_active=?
                    WHERE id=?
                    """,
                    (emp_name, emp_role, emp_phone, hash_password(new_raw), emp_perm, is_act, edited_emp_id),
                )
            else:
                conn.execute(
                    """
                    UPDATE employees SET name=?, role=?, phone=?, permissions=?, is_active=?
                    WHERE id=?
                    """,
                    (emp_name, emp_role, emp_phone, emp_perm, is_act, edited_emp_id),
                )

        try:
            self.db.run_write_transaction(_tx)
        except Exception as e:
            QMessageBox.critical(self, "خطا در ویرایش کاربر", str(e))
            return
        self.ed_emp_pass.clear()
        self.refresh_all_data()
        for r_idx in range(self.tbl_employees.rowCount()):
            cell = self.tbl_employees.item(r_idx, 0)
            if cell and cell.text().strip().isdigit() and int(cell.text().strip()) == edited_emp_id:
                self.tbl_employees.selectRow(r_idx)
                break
        self._on_emp_selected()
        QMessageBox.information(self, "ذخیره شد", "اطلاعات کاربر بروزرسانی شد.")

    def _manage_employee_password(self):
        """Open themed modal dialog to change or remove an employee's existing password."""
        if not self._require_license_write_allowed():
            return
        if not self.selected_emp_id:
            QMessageBox.warning(self, "انتخاب کاربر", "ابتدا کاربر موردنظر را انتخاب کنید.")
            return
        with self.db.get_connection() as conn:
            employee = conn.execute(
                "SELECT name, password FROM employees WHERE id=?", (self.selected_emp_id,)
            ).fetchone()
        if not employee or not employee["password"]:
            QMessageBox.information(self, "بدون رمز", "برای این کاربر رمزی ثبت نشده است.")
            return
        stored = employee["password"]

        dlg = QDialog(self)
        dlg.setWindowTitle(f"مدیریت رمز عبور — {employee['name']}")
        dlg.setLayoutDirection(Qt.RightToLeft)
        dlg.setMinimumWidth(400)
        lay = QVBoxLayout(dlg)
        lay.setContentsMargins(16, 14, 16, 14)
        lay.setSpacing(10)

        form = QFormLayout()
        form.setSpacing(8)
        ed_curr = QLineEdit()
        ed_curr.setEchoMode(QLineEdit.Password)
        ed_curr.setPlaceholderText("رمز عبور فعلی کاربر...")
        ed_new = QLineEdit()
        ed_new.setEchoMode(QLineEdit.Password)
        ed_new.setPlaceholderText("رمز عبور جدید...")
        ed_conf = QLineEdit()
        ed_conf.setEchoMode(QLineEdit.Password)
        ed_conf.setPlaceholderText("تکرار رمز عبور جدید...")
        form.addRow("رمز عبور فعلی:", ed_curr)
        form.addRow("رمز عبور جدید:", ed_new)
        form.addRow("تکرار رمز جدید:", ed_conf)
        lay.addLayout(form)

        btn_row = QHBoxLayout()
        btn_change = QPushButton("✅ ذخیره رمز جدید")
        btn_change.setObjectName("btnSuccess")
        btn_remove = QPushButton("🔓 حذف رمز عبور")
        btn_remove.setObjectName("btnDanger")
        btn_cancel = QPushButton("انصراف")
        btn_cancel.setObjectName("btnSecondary")
        btn_row.addWidget(btn_change)
        btn_row.addWidget(btn_remove)
        btn_row.addWidget(btn_cancel)
        lay.addLayout(btn_row)

        def _verify_current() -> bool:
            cur = normalize_digits(ed_curr.text().strip())
            if not cur:
                QMessageBox.warning(dlg, "رمز فعلی لازم است", "وارد کردن رمز عبور فعلی الزامی است.")
                return False
            if hash_password(cur) != stored and cur != stored:
                QMessageBox.warning(dlg, "رمز نادرست", "رمز عبور فعلی واردشده صحیح نیست.")
                return False
            return True

        def _do_change():
            if not self._require_license_write_allowed():
                return
            if not _verify_current():
                return
            n1 = normalize_digits(ed_new.text().strip())
            n2 = normalize_digits(ed_conf.text().strip())
            if not n1:
                QMessageBox.warning(dlg, "رمز جدید", "لطفاً رمز عبور جدید را وارد کنید.")
                return
            if n1 != n2:
                QMessageBox.warning(dlg, "عدم تطابق", "رمز عبور جدید و تکرار آن یکسان نیستند.")
                return
            self.db.run_write_transaction(
                lambda conn: conn.execute(
                    "UPDATE employees SET password=? WHERE id=?",
                    (hash_password(n1), self.selected_emp_id),
                )
            )
            dlg.accept()
            self.refresh_all_data()
            QMessageBox.information(self, "تغییر رمز", "رمز عبور کاربر با موفقیت تغییر یافت.")

        def _do_remove():
            if not self._require_license_write_allowed():
                return
            if not _verify_current():
                return
            self.db.run_write_transaction(
                lambda conn: conn.execute(
                    "UPDATE employees SET password='' WHERE id=?",
                    (self.selected_emp_id,),
                )
            )
            dlg.accept()
            self.refresh_all_data()
            self._on_emp_selected()
            QMessageBox.information(self, "رمز حذف شد", "رمز عبور کاربر پس از تأیید رمز فعلی حذف شد.")

        btn_change.clicked.connect(_do_change)
        btn_remove.clicked.connect(_do_remove)
        btn_cancel.clicked.connect(dlg.reject)
        apply_dialog_theme(dlg, parent=self)
        dlg.exec()

    def _delete_employee(self):
        """مورد ۳: پنجره سه‌گزینه‌ای حذف کاربر (تکی یا گروهی)"""
        if not self._require_license_write_allowed():
            return
        ids = self._selected_row_ids(self.tbl_employees)
        if not ids and self.selected_emp_id:
            ids = [int(self.selected_emp_id)]
        if not ids:
            QMessageBox.warning(self, "انتخاب کاربر", "ابتدا یک یا چند کاربر را از جدول انتخاب کنید.")
            return

        if self.active_employee and int(self.active_employee.get("id", -1)) in ids:
            QMessageBox.warning(
                self, "کاربر فعال",
                "حساب کاربری فعال را نمی‌توان از همان نشست حذف کرد. ابتدا با حساب مدیریتی دیگری وارد شوید."
            )
            return
        msg = QMessageBox(self)
        msg.setWindowTitle("حذف کاربر")
        msg.setText(
            f"روش حذف {'کاربر' if len(ids) == 1 else f'{len(ids)} کاربر انتخاب‌شده'} را انتخاب کنید."
        )
        btn_cancel = msg.addButton("انصراف", QMessageBox.RejectRole)
        btn_keep_data = msg.addButton(
            "فقط حذف کاربر", QMessageBox.AcceptRole
        )
        btn_del_data = msg.addButton(
            "حذف کاربر و داده های مربوط به آن", QMessageBox.DestructiveRole
        )
        _center_message_buttons(msg)
        msg.exec()

        clicked = msg.clickedButton()
        if clicked == btn_cancel or clicked is None:
            return

        delete_all = clicked == btn_del_data
        try:
            self.db.delete_employees_batch(ids, delete_related_data=delete_all)
            self.selected_emp_id = None
            self.ed_emp_name.clear()
            self.ed_emp_phone.clear()
            self.ed_emp_pass.clear()
            if hasattr(self, "btn_manage_emp_pass"):
                self.btn_manage_emp_pass.setVisible(False)
            if hasattr(self, "lbl_emp_pass"):
                self.lbl_emp_pass.setVisible(True)
            self.ed_emp_pass.setVisible(True)
            self.refresh_all_data()
            QMessageBox.information(self, "حذف شد", "عملیات حذف کاربر با موفقیت انجام شد.")
        except Exception as e:
            QMessageBox.critical(self, "خطا در حذف", str(e))

    # =========================================================================
    # موتور پیکربندی داینامیک خروجی اکسل گزارش‌ها (openpyxl)
    # =========================================================================
    def _build_report_export_config_page(self) -> QWidget:
        page = QWidget()
        page.setLayoutDirection(Qt.RightToLeft)
        page_layout = QVBoxLayout(page)
        page_layout.setContentsMargins(12, 12, 12, 12)
        page_layout.setSpacing(10)

        gb = QGroupBox("تنظیمات ستون‌ها و ترتیب خروجی اکسل گزارش‌ها")
        self.gb_report_export_cfg = gb
        self.report_export_page = page
        gb_layout = QVBoxLayout(gb)
        gb_layout.setContentsMargins(12, 12, 12, 12)
        gb_layout.setSpacing(10)

        hint = QLabel(
            "نوع گزارش موردنظر را انتخاب کنید. ستون‌های دلخواه را انتخاب کرده و با دکمه‌های «انتقال به بالا» و «انتقال به پایین» ترتیب نمایش آنها را در خروجی اکسل مشخص نمایید."
        )
        hint.setWordWrap(True)
        hint.setObjectName("settingsHint")
        gb_layout.addWidget(hint)

        # مدیریت گزارش‌های سفارشی (بند ۸)
        custom_rep_row = QHBoxLayout()
        custom_rep_row.setSpacing(8)
        lbl_custom_name = QLabel("نام گزارش سفارشی:")
        lbl_custom_name.setSizePolicy(QSizePolicy.Maximum, QSizePolicy.Fixed)
        self.ed_custom_report_name = QLineEdit()
        self.ed_custom_report_name.setPlaceholderText("نام گزارش دلخواه جدید یا نام جایگزین...")
        btn_add_custom_rep = QPushButton("➕ ایجاد گزارش جدید")
        btn_add_custom_rep.clicked.connect(self._add_custom_report)
        btn_rename_custom_rep = QPushButton("✏️ تغییر نام گزارش")
        btn_rename_custom_rep.setObjectName("btnSecondary")
        btn_rename_custom_rep.clicked.connect(self._rename_custom_report)
        btn_delete_custom_rep = QPushButton("🗑️ حذف گزارش")
        btn_delete_custom_rep.setObjectName("btnDanger")
        btn_delete_custom_rep.clicked.connect(self._delete_custom_report)

        custom_rep_row.addWidget(lbl_custom_name)
        custom_rep_row.addWidget(self.ed_custom_report_name, 1)
        custom_rep_row.addWidget(btn_add_custom_rep)
        custom_rep_row.addWidget(btn_rename_custom_rep)
        custom_rep_row.addWidget(btn_delete_custom_rep)
        gb_layout.addLayout(custom_rep_row)

        type_row = QHBoxLayout()
        type_row.setSpacing(8)
        lbl_type = QLabel("نوع گزارش:")
        lbl_type.setSizePolicy(QSizePolicy.Maximum, QSizePolicy.Fixed)
        self.cb_report_export_type = QComboBox()
        self.cb_report_export_type.setMinimumHeight(32)
        self.cb_report_export_type.addItem("تعریف گزارش جدید")
        for report_type in REPORT_AVAILABLE_COLUMNS.keys():
            self.cb_report_export_type.addItem(report_type)
        custom_defs = self._get_custom_report_definitions()
        for name in custom_defs.keys():
            self.cb_report_export_type.addItem(name)
        type_row.addWidget(lbl_type)
        type_row.addWidget(self.cb_report_export_type, 1)
        gb_layout.addLayout(type_row)

        cols_container = QHBoxLayout()
        cols_container.setSpacing(10)

        self.lst_report_export_columns = SmoothScrollListWidget()
        self.lst_report_export_columns.enable_row_toggle = True
        self.lst_report_export_columns.setMinimumHeight(240)
        self.lst_report_export_columns.setMaximumHeight(350)
        self.lst_report_export_columns.itemClicked.connect(self._on_report_export_col_clicked)
        cols_container.addWidget(self.lst_report_export_columns, 1)

        btn_box = QVBoxLayout()
        btn_box.setSpacing(8)
        btn_box.setAlignment(Qt.AlignTop)

        btn_up = QPushButton("⬆️ انتقال به بالا")
        btn_up.setObjectName("btnSecondary")
        btn_up.setMinimumHeight(32)
        btn_up.clicked.connect(self._move_report_export_col_up)

        btn_down = QPushButton("⬇️ انتقال به پایین")
        btn_down.setObjectName("btnSecondary")
        btn_down.setMinimumHeight(32)
        btn_down.clicked.connect(self._move_report_export_col_down)

        btn_select_all = QPushButton("انتخاب همه")
        btn_select_all.setMinimumHeight(32)
        btn_select_all.clicked.connect(lambda: self._set_all_report_export_cols(True))

        btn_deselect_all = QPushButton("لغو انتخاب همه")
        btn_deselect_all.setMinimumHeight(32)
        btn_deselect_all.clicked.connect(lambda: self._set_all_report_export_cols(False))

        btn_reset_default = QPushButton("بازنشانی به پیش‌فرض")
        btn_reset_default.setObjectName("btnDanger")
        btn_reset_default.setMinimumHeight(32)
        btn_reset_default.clicked.connect(self._reset_report_export_cols_default)

        btn_save_report_cfg = QPushButton("✏️ ویرایش لیست گزارش")
        btn_save_report_cfg.setObjectName("btnSuccess")
        btn_save_report_cfg.setMinimumHeight(36)
        btn_save_report_cfg.clicked.connect(self._save_report_export_config_ui)

        btn_box.addWidget(btn_up)
        btn_box.addWidget(btn_down)
        btn_box.addWidget(btn_select_all)
        btn_box.addWidget(btn_deselect_all)
        btn_box.addWidget(btn_reset_default)
        btn_box.addWidget(btn_save_report_cfg)
        btn_box.addStretch(1)

        cols_container.addLayout(btn_box)
        gb_layout.addLayout(cols_container)

        page_layout.addWidget(gb)
        page_layout.addStretch(1)

        self.cb_report_export_type.currentTextChanged.connect(self._load_report_export_columns_ui)
        self._load_report_export_columns_ui(self.cb_report_export_type.currentText())

        return page

    def _on_report_export_col_clicked(self, item):
        if item is not None:
            item.setCheckState(Qt.Unchecked if item.checkState() == Qt.Checked else Qt.Checked)

    def _get_custom_report_definitions(self):
        if getattr(self, "_custom_report_draft_definitions", None) is not None:
            return self._custom_report_draft_definitions
        try:
            return json.loads(self.db.get_setting("custom_report_definitions", "{}") or "{}")
        except Exception:
            return {}

    def _get_report_excel_export_configs(self):
        if getattr(self, "_report_export_draft_configs", None) is not None:
            return self._report_export_draft_configs
        try:
            return json.loads(self.db.get_setting("report_excel_export_configs", "{}") or "{}")
        except (TypeError, ValueError, json.JSONDecodeError):
            return {}

    def _save_custom_report_definitions(self, defs: dict):
        self._custom_report_draft_definitions = defs

    def _refresh_report_export_types_combo(self):
        current = self.cb_report_export_type.currentText()
        self.cb_report_export_type.blockSignals(True)
        self.cb_report_export_type.clear()
        self.cb_report_export_type.addItem("تعریف گزارش جدید")
        for report_type in REPORT_AVAILABLE_COLUMNS.keys():
            self.cb_report_export_type.addItem(report_type)
        custom_defs = self._get_custom_report_definitions()
        for name in custom_defs.keys():
            self.cb_report_export_type.addItem(name)
        if current and self.cb_report_export_type.findText(current) >= 0:
            self.cb_report_export_type.setCurrentText(current)
        else:
            self.cb_report_export_type.setCurrentIndex(0)
        self.cb_report_export_type.blockSignals(False)
        self._load_report_export_columns_ui(self.cb_report_export_type.currentText())
        self._sync_reports_tab_combo()

    def _add_custom_report(self):
        if not self._require_license_write_allowed():
            return
        if not self._require_license_feature("report_builder"):
            return
        name = self.ed_custom_report_name.text().strip()
        if not name:
            QMessageBox.warning(self, "نام گزارش", "لطفاً نام گزارش را وارد کنید.")
            return
        if name in REPORT_AVAILABLE_COLUMNS or name == "تعریف گزارش جدید":
            QMessageBox.warning(self, "نام تکراری", "این نام متعلق به یکی از گزارش‌های سیستمی است.")
            return
        custom_defs = self._get_custom_report_definitions()
        if name in custom_defs:
            QMessageBox.warning(self, "نام تکراری", "گزارشی با این نام قبلاً ایجاد شده است.")
            return
        selected_cols = []
        for i in range(self.lst_report_export_columns.count()):
            item = self.lst_report_export_columns.item(i)
            if item.checkState() == Qt.Checked:
                selected_cols.append(item.text())
        custom_defs[name] = selected_cols if selected_cols else list(ALL_SYSTEM_COLUMNS)
        self._save_custom_report_definitions(custom_defs)
        self.ed_custom_report_name.clear()
        self._refresh_report_export_types_combo()
        self.cb_report_export_type.setCurrentText(name)
        QMessageBox.information(
            self, "گزارش جدید",
            f"گزارش سفارشی «{name}» در پیش‌نویس ایجاد شد. برای ذخیره نهایی، دکمه «ذخیره تنظیمات» را بزنید."
        )

    def _rename_custom_report(self):
        if not self._require_license_write_allowed():
            return
        if not self._require_license_feature("report_builder"):
            return
        current_name = self.cb_report_export_type.currentText()
        if current_name in REPORT_AVAILABLE_COLUMNS or current_name == "تعریف گزارش جدید":
            QMessageBox.warning(self, "عدم امکان تغییر نام", "این مورد قابل تغییر نام نیست.")
            return
        new_name = self.ed_custom_report_name.text().strip()
        if not new_name:
            QMessageBox.warning(self, "نام گزارش", "لطفاً نام جدید گزارش را وارد کنید.")
            return
        if new_name == current_name:
            return
        if new_name in REPORT_AVAILABLE_COLUMNS or new_name == "تعریف گزارش جدید":
            QMessageBox.warning(self, "نام تکراری", "این نام متعلق به گزارش‌های سیستمی است.")
            return
        custom_defs = self._get_custom_report_definitions()
        if new_name in custom_defs:
            QMessageBox.warning(self, "نام تکراری", "گزارشی با این نام از قبل وجود دارد.")
            return
        custom_defs[new_name] = custom_defs.pop(current_name, list(ALL_SYSTEM_COLUMNS))
        self._save_custom_report_definitions(custom_defs)
        exp_cfgs = self._get_report_excel_export_configs()
        if current_name in exp_cfgs:
            exp_cfgs[new_name] = exp_cfgs.pop(current_name)
            self._report_export_draft_configs = exp_cfgs
        self.ed_custom_report_name.clear()
        self._refresh_report_export_types_combo()
        self.cb_report_export_type.setCurrentText(new_name)
        QMessageBox.information(self, "تغییر نام", f"نام گزارش به «{new_name}» تغییر یافت (در انتظار ذخیره تنظیمات).")

    def _delete_custom_report(self):
        if not self._require_license_write_allowed():
            return
        if not self._require_license_feature("report_builder"):
            return
        current_name = self.cb_report_export_type.currentText()
        if current_name in REPORT_AVAILABLE_COLUMNS or current_name == "تعریف گزارش جدید":
            QMessageBox.warning(self, "عدم امکان حذف", "این مورد قابل حذف نیست.")
            return
        if _ask_yes_no(self, "حذف گزارش", f"آیا از حذف گزارش سفارشی «{current_name}» اطمینان دارید؟") is True:
            custom_defs = self._get_custom_report_definitions()
            custom_defs.pop(current_name, None)
            self._save_custom_report_definitions(custom_defs)
            exp_cfgs = self._get_report_excel_export_configs()
            exp_cfgs.pop(current_name, None)
            self._report_export_draft_configs = exp_cfgs
            self.ed_custom_report_name.clear()
            self._refresh_report_export_types_combo()
            QMessageBox.information(self, "حذف گزارش", f"گزارش «{current_name}» حذف شد (در انتظار ذخیره تنظیمات).")

    def _load_report_export_columns_ui(self, report_type=None):
        if not report_type:
            report_type = self.cb_report_export_type.currentText()
        if not report_type:
            return

        if report_type == "تعریف گزارش جدید":
            self.lst_report_export_columns.clear()
            for col in ALL_SYSTEM_COLUMNS:
                item = QListWidgetItem(col)
                item.setFlags(item.flags() | Qt.ItemIsUserCheckable)
                item.setCheckState(Qt.Checked)
                self.lst_report_export_columns.addItem(item)
            return

        custom_defs = self._get_custom_report_definitions()
        if report_type in REPORT_AVAILABLE_COLUMNS:
            all_columns = list(REPORT_AVAILABLE_COLUMNS.get(report_type, []))
        else:
            all_columns = list(custom_defs.get(report_type, ALL_SYSTEM_COLUMNS))
            added_set = set(all_columns)
            for c in ALL_SYSTEM_COLUMNS:
                if c not in added_set:
                    all_columns.append(c)

        export_configs = self._get_report_excel_export_configs()

        self.lst_report_export_columns.clear()
        saved_enabled = None
        if report_type in export_configs and isinstance(export_configs[report_type], list):
            saved_enabled = export_configs[report_type]
        elif report_type in custom_defs and isinstance(custom_defs[report_type], list):
            saved_enabled = custom_defs[report_type]

        if saved_enabled:
            added = set()
            for col in saved_enabled:
                if col in all_columns:
                    item = QListWidgetItem(col)
                    item.setFlags(item.flags() | Qt.ItemIsUserCheckable)
                    item.setCheckState(Qt.Checked)
                    self.lst_report_export_columns.addItem(item)
                    added.add(col)
            for col in all_columns:
                if col not in added:
                    item = QListWidgetItem(col)
                    item.setFlags(item.flags() | Qt.ItemIsUserCheckable)
                    item.setCheckState(Qt.Unchecked)
                    self.lst_report_export_columns.addItem(item)
        else:
            for col in all_columns:
                item = QListWidgetItem(col)
                item.setFlags(item.flags() | Qt.ItemIsUserCheckable)
                item.setCheckState(Qt.Checked)
                self.lst_report_export_columns.addItem(item)

    def _move_report_export_col_up(self):
        row = self.lst_report_export_columns.currentRow()
        if row > 0:
            item = self.lst_report_export_columns.takeItem(row)
            self.lst_report_export_columns.insertItem(row - 1, item)
            self.lst_report_export_columns.setCurrentRow(row - 1)
            self._save_report_export_config_internal()
            if hasattr(self, "_update_report_live"):
                self._update_report_live()

    def _move_report_export_col_down(self):
        row = self.lst_report_export_columns.currentRow()
        if 0 <= row < self.lst_report_export_columns.count() - 1:
            item = self.lst_report_export_columns.takeItem(row)
            self.lst_report_export_columns.insertItem(row + 1, item)
            self.lst_report_export_columns.setCurrentRow(row + 1)
            self._save_report_export_config_internal()
            if hasattr(self, "_update_report_live"):
                self._update_report_live()

    def _move_inventory_export_col_up(self):
        if not hasattr(self, "lst_inventory_export_columns"):
            return
        row = self.lst_inventory_export_columns.currentRow()
        if row > 0:
            item = self.lst_inventory_export_columns.takeItem(row)
            self.lst_inventory_export_columns.insertItem(row - 1, item)
            self.lst_inventory_export_columns.setCurrentRow(row - 1)

    def _move_inventory_export_col_down(self):
        if not hasattr(self, "lst_inventory_export_columns"):
            return
        row = self.lst_inventory_export_columns.currentRow()
        if 0 <= row < self.lst_inventory_export_columns.count() - 1:
            item = self.lst_inventory_export_columns.takeItem(row)
            self.lst_inventory_export_columns.insertItem(row + 1, item)
            self.lst_inventory_export_columns.setCurrentRow(row + 1)

    def _set_all_inventory_export_cols(self, checked: bool):
        if not hasattr(self, "lst_inventory_export_columns"):
            return
        st = Qt.Checked if checked else Qt.Unchecked
        for i in range(self.lst_inventory_export_columns.count()):
            self.lst_inventory_export_columns.item(i).setCheckState(st)

    def _reset_inventory_export_cols_default(self):
        default_keys = {"code", "batch_code", "category", "subcategory", "brand_model", "specs"}
        self._populate_inventory_export_columns_ui(selected_keys=default_keys)

    def _populate_inventory_export_columns_ui(self, items_or_keys=None, selected_keys=None):
        if not hasattr(self, "lst_inventory_export_columns"):
            return
        self.lst_inventory_export_columns.clear()

        all_cols = INVENTORY_EXPORT_AVAILABLE_COLUMNS
        col_map = dict(all_cols)

        if items_or_keys is not None and isinstance(items_or_keys, list) and items_or_keys and isinstance(items_or_keys[0], tuple):
            added_keys = set()
            for key, text, is_checked in items_or_keys:
                if key in col_map:
                    it = QListWidgetItem(text or col_map[key])
                    it.setData(Qt.UserRole, key)
                    it.setFlags(it.flags() | Qt.ItemIsUserCheckable | Qt.ItemIsDragEnabled)
                    it.setCheckState(Qt.Checked if is_checked else Qt.Unchecked)
                    self.lst_inventory_export_columns.addItem(it)
                    added_keys.add(key)
            for key, text in all_cols:
                if key not in added_keys:
                    it = QListWidgetItem(text)
                    it.setData(Qt.UserRole, key)
                    it.setFlags(it.flags() | Qt.ItemIsUserCheckable | Qt.ItemIsDragEnabled)
                    it.setCheckState(Qt.Unchecked)
                    self.lst_inventory_export_columns.addItem(it)
            return

        if items_or_keys is None:
            raw = self.db.get_setting("colleague_inventory_export_columns", "[]")
            try:
                saved_keys = json.loads(raw or "[]")
            except Exception:
                saved_keys = []
            if not saved_keys:
                saved_keys = ["code", "batch_code", "category", "subcategory", "brand_model", "specs"]
        else:
            saved_keys = list(items_or_keys)

        active_checked = set(selected_keys) if selected_keys is not None else set(saved_keys)

        added_keys = set()
        for key in saved_keys:
            if key in col_map:
                it = QListWidgetItem(col_map[key])
                it.setData(Qt.UserRole, key)
                it.setFlags(it.flags() | Qt.ItemIsUserCheckable | Qt.ItemIsDragEnabled)
                it.setCheckState(Qt.Checked if key in active_checked else Qt.Unchecked)
                self.lst_inventory_export_columns.addItem(it)
                added_keys.add(key)

        for key, text in all_cols:
            if key not in added_keys:
                it = QListWidgetItem(text)
                it.setData(Qt.UserRole, key)
                it.setFlags(it.flags() | Qt.ItemIsUserCheckable | Qt.ItemIsDragEnabled)
                it.setCheckState(Qt.Checked if key in active_checked else Qt.Unchecked)
                self.lst_inventory_export_columns.addItem(it)

    def _get_selected_inventory_export_columns(self) -> list:
        if not hasattr(self, "lst_inventory_export_columns"):
            raw = self.db.get_setting("colleague_inventory_export_columns", "[]")
            try:
                return json.loads(raw or "[]")
            except Exception:
                return ["code", "batch_code", "category", "subcategory", "brand_model", "specs"]
        result = []
        for i in range(self.lst_inventory_export_columns.count()):
            it = self.lst_inventory_export_columns.item(i)
            if it.checkState() == Qt.Checked:
                result.append(it.data(Qt.UserRole))
        return result

    def _set_all_report_export_cols(self, checked: bool):
        state = Qt.Checked if checked else Qt.Unchecked
        for i in range(self.lst_report_export_columns.count()):
            self.lst_report_export_columns.item(i).setCheckState(state)

    def _reset_report_export_cols_default(self):
        report_type = self.cb_report_export_type.currentText()
        if report_type == "تعریف گزارش جدید":
            self._load_report_export_columns_ui(report_type)
            return
        exp_cfgs = self._get_report_excel_export_configs()
        if report_type in exp_cfgs:
            exp_cfgs.pop(report_type, None)
            self._report_export_draft_configs = exp_cfgs
        custom_defs = self._get_custom_report_definitions()
        if report_type in custom_defs:
            custom_defs[report_type] = list(ALL_SYSTEM_COLUMNS)
            self._save_custom_report_definitions(custom_defs)
        self._load_report_export_columns_ui(report_type)
        QMessageBox.information(
            self, "بازنشانی تنظیمات", f"تنظیمات خروجی اکسل برای «{report_type}» به حالت پیش‌فرض بازگشت (در انتظار ذخیره تنظیمات)."
        )

    def _save_report_export_config_internal(self):
        if not hasattr(self, "cb_report_export_type") or not hasattr(self, "lst_report_export_columns"):
            return
        report_type = self.cb_report_export_type.currentText()
        if not report_type or report_type == "تعریف گزارش جدید":
            return
        ordered_enabled = []
        for i in range(self.lst_report_export_columns.count()):
            item = self.lst_report_export_columns.item(i)
            if item.checkState() == Qt.Checked:
                ordered_enabled.append(item.text())
        export_configs = dict(self._get_report_excel_export_configs())
        if ordered_enabled:
            export_configs[report_type] = ordered_enabled
        else:
            export_configs.pop(report_type, None)
        self._report_export_draft_configs = export_configs
        custom_defs = dict(self._get_custom_report_definitions())
        if report_type in custom_defs:
            custom_defs[report_type] = ordered_enabled
            self._save_custom_report_definitions(custom_defs)

    def _commit_report_export_settings(self):
        self._save_report_export_config_internal()
        if getattr(self, "_report_export_draft_configs", None) is not None:
            self.db.set_setting("report_excel_export_configs", json.dumps(self._report_export_draft_configs, ensure_ascii=False))
        if getattr(self, "_custom_report_draft_definitions", None) is not None:
            self.db.set_setting("custom_report_definitions", json.dumps(self._custom_report_draft_definitions, ensure_ascii=False))

    def _save_report_export_config_ui(self):
        if not self._require_license_write_allowed():
            return
        if not self._require_license_feature("report_builder"):
            return
        report_type = self.cb_report_export_type.currentText()
        if report_type == "تعریف گزارش جدید":
            QMessageBox.information(
                self, "انتخاب گزارش",
                "لطفاً ابتدا نام گزارش دلخواه را وارد کرده و دکمهٔ «ایجاد گزارش جدید» را بزنید."
            )
            return
        ordered_enabled = []
        for i in range(self.lst_report_export_columns.count()):
            item = self.lst_report_export_columns.item(i)
            if item.checkState() == Qt.Checked:
                ordered_enabled.append(item.text())
        if not ordered_enabled:
            QMessageBox.warning(
                self, "خطا در تنظیم ستون‌ها", "دست‌کم یک ستون باید برای خروجی اکسل انتخاب شود."
            )
            return
        self._commit_report_export_settings()
        if hasattr(self, "_update_report_live"):
            self._update_report_live()
        QMessageBox.information(
            self, "ویرایش لیست گزارش", f"تنظیمات ستون‌ها و ترتیب خروجی اکسل برای «{report_type}» ذخیره شد."
        )

    # =========================================================================
    # ۱۰. تب تنظیمات و پشتیبان‌گیری
    # =========================================================================
    def _init_tab_settings(self):
        def labeled_field(caption, field_widget):
            wrapper = QWidget()
            wrapper.setLayoutDirection(Qt.RightToLeft)
            field_layout = QVBoxLayout(wrapper)
            field_layout.setContentsMargins(0, 0, 0, 0)
            field_layout.setSpacing(3)
            caption_label = QLabel(caption)
            caption_label.setAlignment(Qt.AlignRight | Qt.AlignVCenter)
            caption_label.setFixedHeight(22)
            caption_label.setSizePolicy(QSizePolicy.Preferred, QSizePolicy.Fixed)
            field_layout.addWidget(caption_label)
            field_layout.addWidget(field_widget)
            field_layout.setAlignment(Qt.AlignTop)
            wrapper.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Maximum)
            return wrapper

        tab = QWidget()
        layout = QVBoxLayout(tab)
        layout.setContentsMargins(12, 12, 12, 12)
        layout.setSpacing(10)
        layout.setAlignment(Qt.AlignTop)

        self.lbl_app_version = QLabel(f"دقیق | نسخه برنامه: {APP_VERSION}")
        self.lbl_app_version.setObjectName("appVersion")
        self.lbl_app_version.setAlignment(Qt.AlignCenter)

        btn_license_mgmt = QPushButton("📜 مدیریت و وضعیت لایسنس")
        self.btn_settings_license_mgmt = btn_license_mgmt
        btn_license_mgmt.setObjectName("btnSettingsLicense")
        btn_license_mgmt.setToolTip(
            "مشاهده مشخصات لایسنس فعال، کپی شناسه سخت‌افزاری دستگاه، و وارد کردن لایسنس جدید"
        )
        btn_license_mgmt.clicked.connect(self._open_license_dialog)

        btn_export_req = QPushButton("💾 دریافت فایل مشخصات سیستم (.daqreq)")
        self.btn_settings_export_req = btn_export_req
        btn_export_req.setObjectName("btnSettingsLicense")
        btn_export_req.setToolTip(
            "ایجاد و ذخیره فایل مشخصات سخت‌افزاری (.daqreq) برای ارسال به پشتیبانی"
        )
        btn_export_req.clicked.connect(self._export_device_request_from_settings)

        gb_login_policy = QGroupBox("سیاست ورود و احراز هویت کارکنان")
        self.gb_login_policy = gb_login_policy
        gb_login_policy.setLayoutDirection(Qt.RightToLeft)
        gb_login_policy.setAlignment(Qt.AlignRight)
        login_policy_layout = QVBoxLayout(gb_login_policy)
        login_policy_layout.setContentsMargins(15, 15, 15, 15)
        login_policy_layout.setSpacing(8)
        self.chk_req_pass = QCheckBox(
            "اجبار ورود با رمز عبور برای تمام کارکنان فعال"
        )
        self.chk_req_pass.setLayoutDirection(Qt.RightToLeft)
        self.chk_req_pass.toggled.connect(self._confirm_password_policy_change)
        self.chk_req_pass.setToolTip(
            "در حالت فعال، ورود کارکنان تنها با رمز عبور شخصی امکان‌پذیر است."
        )
        security_hint = QLabel(
            "در حالت فعال، همه کارکنان فعال باید با رمز عبور شخصی وارد شوند."
        )
        security_hint.setWordWrap(True)
        security_hint.setLayoutDirection(Qt.RightToLeft)
        security_hint.setAlignment(Qt.AlignRight | Qt.AlignVCenter)
        self.lbl_login_policy_hint = security_hint
        security_hint.setObjectName("settingsHint")
        login_policy_layout.addWidget(self.chk_req_pass)
        login_policy_layout.addWidget(security_hint)

        # مدیریت رمز عبور پایگاه داده با استاندارد بین‌المللی SQLCipher AES-256
        gb_db_pwd = QGroupBox("مدیریت رمز عبور و رمزنگاری پایگاه داده (SQLCipher AES-256)")
        db_pwd_layout = QVBoxLayout(gb_db_pwd)
        db_pwd_layout.setContentsMargins(15, 15, 15, 15)
        db_pwd_layout.setSpacing(12)

        self.lbl_db_pwd_status = QLabel()
        self.lbl_db_pwd_status.setWordWrap(False)
        self.lbl_db_pwd_status.setStyleSheet("font-weight: bold; font-size: 11pt;")
        self.lbl_db_pwd_status.setAlignment(Qt.AlignRight | Qt.AlignVCenter)

        db_pwd_btn_row = QHBoxLayout()
        db_pwd_btn_row.setSpacing(10)
        self.btn_set_db_pwd = QPushButton("🔑 تعیین رمز عبور دیتابیس")
        self.btn_set_db_pwd.setMinimumHeight(36)
        self.btn_set_db_pwd.setMinimumWidth(160)
        self.btn_set_db_pwd.clicked.connect(self._on_set_db_password_clicked)

        self.btn_change_db_pwd = QPushButton("✏️ تغییر رمز عبور")
        self.btn_change_db_pwd.setObjectName("btnSecondary")
        self.btn_change_db_pwd.setMinimumHeight(36)
        self.btn_change_db_pwd.setMinimumWidth(140)
        self.btn_change_db_pwd.clicked.connect(self._on_change_db_password_clicked)

        self.btn_remove_db_pwd = QPushButton("🔓 حذف رمز عبور")
        self.btn_remove_db_pwd.setObjectName("btnDanger")
        self.btn_remove_db_pwd.setMinimumHeight(36)
        self.btn_remove_db_pwd.setMinimumWidth(140)
        self.btn_remove_db_pwd.clicked.connect(self._on_remove_db_password_clicked)

        db_pwd_btn_row.addStretch()
        db_pwd_btn_row.addWidget(self.btn_set_db_pwd)
        db_pwd_btn_row.addWidget(self.btn_change_db_pwd)
        db_pwd_btn_row.addWidget(self.btn_remove_db_pwd)
        db_pwd_btn_row.addStretch()

        self.chk_db_req_startup_pass = QCheckBox("درخواست رمز دیتابیس هنگام ورود به برنامه")
        self.chk_db_req_startup_pass.toggled.connect(self._on_db_startup_password_toggled)
        self.chk_db_req_startup_pass.setToolTip(
            "در صورت فعال بودن، در هر بار اجرای برنامه، قبل از دسترسی به اطلاعات رمز دیتابیس درخواست می‌شود."
        )

        db_pwd_layout.addWidget(self.lbl_db_pwd_status)
        db_pwd_layout.addLayout(db_pwd_btn_row)
        db_pwd_layout.addWidget(self.chk_db_req_startup_pass)

        self.security_subtabs = QTabWidget()
        sec_login_page = QWidget()
        sec_login_lay = QVBoxLayout(sec_login_page)
        sec_login_lay.addWidget(gb_login_policy)
        sec_login_lay.addStretch(1)
        sec_dbpwd_page = QWidget()
        sec_dbpwd_lay = QVBoxLayout(sec_dbpwd_page)
        sec_dbpwd_lay.addWidget(gb_db_pwd)
        sec_dbpwd_lay.addStretch(1)
        self.security_subtabs.addTab(sec_login_page, "👤 سیاست ورود کارکنان")
        self.security_subtabs.addTab(sec_dbpwd_page, "🛡️ رمزنگاری پایگاه داده (SQLCipher)")

        gb_access_levels = QGroupBox("مدیریت سطوح دسترسی")
        self.gb_access_levels = gb_access_levels
        access_layout = QGridLayout(gb_access_levels)
        self.cb_cfg_access_level = QComboBox()
        self.ed_cfg_access_level = SmartLineEdit()
        self.ed_cfg_access_level.setPlaceholderText("نام سطح دسترسی جدید یا نام جایگزین...")
        self.cb_cfg_access_policy = QComboBox()
        for access_level in DEFAULT_ACCESS_LEVELS:
            self.cb_cfg_access_policy.addItem(
                access_level["name"], access_level["policy"]
            )
        access_layout.addWidget(QLabel("سطح:"), 0, 0)
        access_layout.addWidget(self.cb_cfg_access_level, 0, 1)
        access_layout.addWidget(QLabel("نام سطح دسترسی:"), 1, 0)
        access_layout.addWidget(self.ed_cfg_access_level, 1, 1)
        access_layout.addWidget(QLabel("مجوزها:"), 2, 0)
        access_layout.addWidget(self.cb_cfg_access_policy, 2, 1)

        permissions_scroll = SmoothScrollArea()
        permissions_scroll.setMaximumHeight(360)
        permissions_container = QWidget()
        permissions_grid = QGridLayout(permissions_container)
        self.access_permission_checks = {}
        for group_index, (group_title, module, actions) in enumerate(PERMISSION_GROUPS):
            group = QGroupBox(group_title)
            group_layout = QGridLayout(group)
            for action_index, (action, label_text) in enumerate(actions):
                key = f"{module}.{action}"
                checkbox = QCheckBox(label_text)
                self.access_permission_checks[key] = checkbox
                group_layout.addWidget(checkbox, action_index // 3, action_index % 3)
            permissions_grid.addWidget(group, group_index // 2, group_index % 2)
        permissions_scroll.setWidget(permissions_container)
        permissions_scroll.setWidgetResizable(True)
        access_layout.addWidget(permissions_scroll, 4, 0, 1, 2)

        scope_group = QGroupBox("دامنه مشاهده اطلاعات کاربران")
        scope_layout = QGridLayout(scope_group)
        self.cb_cfg_data_scope_mode = QComboBox()
        self.cb_cfg_data_scope_mode.addItem("همه کاربران (دسترسی نامحدود)", "all")
        self.cb_cfg_data_scope_mode.addItem("فقط اطلاعات خود کاربر", "self")
        self.cb_cfg_data_scope_mode.addItem("بر اساس سطوح دسترسی منتخب", "access_levels")
        self.cb_cfg_data_scope_mode.addItem("بر اساس کاربران منتخب", "users")
        self.lst_cfg_scope_levels = SmoothScrollListWidget()
        self.lst_cfg_scope_levels.setMaximumHeight(120)
        self.lst_cfg_scope_users = SmoothScrollListWidget()
        self.lst_cfg_scope_users.setMaximumHeight(120)
        self.scope_levels_container = QWidget()
        scope_levels_layout = QVBoxLayout(self.scope_levels_container)
        scope_levels_layout.setContentsMargins(0, 0, 0, 0)
        scope_levels_layout.addWidget(QLabel("سطوح دسترسی مجاز:"))
        scope_levels_layout.addWidget(self.lst_cfg_scope_levels)
        self.scope_users_container = QWidget()
        scope_users_layout = QVBoxLayout(self.scope_users_container)
        scope_users_layout.setContentsMargins(0, 0, 0, 0)
        scope_users_layout.addWidget(QLabel("کاربران مجاز:"))
        scope_users_layout.addWidget(self.lst_cfg_scope_users)
        scope_layout.addWidget(QLabel("نوع دامنه:"), 0, 0)
        scope_layout.addWidget(self.cb_cfg_data_scope_mode, 0, 1)
        scope_layout.addWidget(self.scope_levels_container, 1, 0, 1, 2)
        scope_layout.addWidget(self.scope_users_container, 2, 0, 1, 2)
        access_layout.addWidget(scope_group, 5, 0, 1, 2)
        self.cb_cfg_data_scope_mode.currentIndexChanged.connect(
            self._on_data_scope_mode_changed
        )
        self._on_data_scope_mode_changed()
        self.cb_cfg_access_policy.currentIndexChanged.connect(
            self._on_permission_preset_changed
        )
        access_buttons = QHBoxLayout()
        btn_add_access = QPushButton("افزودن سطح")
        btn_add_access.clicked.connect(self._add_access_level)
        btn_edit_access = QPushButton("ویرایش سطح")
        btn_edit_access.setObjectName("btnSecondary")
        btn_edit_access.clicked.connect(self._update_access_level)
        btn_delete_access = QPushButton("حذف سطح")
        btn_delete_access.setObjectName("btnDanger")
        btn_delete_access.clicked.connect(self._delete_access_level)
        access_buttons.addWidget(btn_add_access)
        access_buttons.addWidget(btn_edit_access)
        access_buttons.addWidget(btn_delete_access)
        access_layout.addLayout(access_buttons, 6, 0, 1, 2)
        self.cb_cfg_access_level.currentIndexChanged.connect(
            self._on_access_level_selected
        )
        self._refresh_access_level_settings_combo()

        gb_gen = QGroupBox("تنظیمات عمومی فروش و نمایش")
        self.gb_gen = gb_gen
        f_gen = QFormLayout(gb_gen)
        f_gen.setContentsMargins(12, 12, 12, 10)
        f_gen.setHorizontalSpacing(14)
        f_gen.setVerticalSpacing(8)

        self.sp_set_profit = QSpinBox()
        self.sp_set_profit.setRange(0, 300)
        self.sp_default_min_inventory = QSpinBox()
        self.sp_default_min_inventory.setRange(0, 1000)
        self.sp_default_min_inventory.setValue(int(self.db.cfg.get("default_min_inventory", 1)))
        self.sp_default_min_inventory.setToolTip("حداقل موجودی پیش‌فرض هنگام ثبت کالاهای جدید در سیستم")
        self.cb_zero_count = QComboBox()
        self.cb_zero_count.addItem("بدون صفر اضافی (۰)", "0")
        self.cb_zero_count.addItem("افزودن ۱ صفر (×۱۰)", "1")
        self.cb_zero_count.addItem("افزودن ۲ صفر (×۱۰۰)", "2")
        self.cb_zero_count.addItem("افزودن ۳ صفر (×۱٬۰۰۰)", "3")
        self.cb_zero_count.addItem("افزودن ۴ صفر (×۱۰٬۰۰۰)", "4")
        persian_digits = str.maketrans("0123456789", "۰۱۲۳۴۵۶۷۸۹")
        for zeros in (5, 6, 7, 8, 9, 10, 11, 12):
            label = f"افزودن {zeros} صفر (×{10 ** zeros:,})".translate(persian_digits)
            self.cb_zero_count.addItem(label, str(zeros))

        self.cb_win_mode = QComboBox()
        self.cb_win_mode.addItem("تمام‌صفحه", "1")
        self.cb_win_mode.addItem("پنجره معمولی", "0")
        self.ed_shop_name = SmartLineEdit(preserve_persian_digits=True)
        self.ed_shop_name.setPlaceholderText("نام فروشگاه را وارد کنید...")
        self.ed_shop_name.setAlignment(Qt.AlignCenter)
        self.ed_shop_name.setLayoutDirection(Qt.RightToLeft)

        self.cb_calendar_format = QComboBox()
        self.cb_calendar_format.addItem("شمسی", "jalali")
        self.cb_calendar_format.addItem("قمری", "hijri")
        self.cb_calendar_format.addItem("میلادی", "gregorian")
        self.cb_calendar_format.setToolTip("انتخاب تقویم نمایشی تاریخ‌ها (شمسی، قمری یا میلادی)")

        self.cb_time_format = QComboBox()
        self.cb_time_format.addItem("۲۴ ساعته", "24h")
        self.cb_time_format.addItem("۱۲ ساعته (AM / PM)", "12h")
        self.cb_time_format.setToolTip("انتخاب قالب نمایش ساعت در برنامه و گزارش‌ها")

        self.cb_language = QComboBox()
        self.cb_language.addItem("فارسی (RTL)", "fa")
        self.cb_language.addItem("English (LTR)", "en")
        self.cb_language.setToolTip("انتخاب زبان رابط کاربری و چاپ (فارسی / انگلیسی)")

        self.cb_timezone = QComboBox()
        self.cb_timezone.setMaxVisibleItems(20)
        _tz_lang = get_active_language()
        for tz_val, tz_label_fa, tz_label_en in datetime_format.TIMEZONE_CHOICES:
            self.cb_timezone.addItem(tz_label_en if _tz_lang == "en" else tz_label_fa, tz_val)
        self.cb_timezone.setToolTip("موقعیت زمانی برای تبدیل زمان‌های ذخیره‌شده GMT به وقت محلی")

        from utils.ntp_sync import NTP_PRESET_SERVERS

        self.chk_ntp_enabled = QCheckBox("همگام‌سازی خودکار ساعت اینترنتی (NTP)")
        self.chk_ntp_enabled.setToolTip("تنظیم خودکار ساعت در پس‌زمینه بدون ایجاد کندی در حالت آفلاین")
        self.cb_ntp_server = QComboBox()
        self.cb_ntp_server.setEditable(True)
        for s_lbl, s_val in NTP_PRESET_SERVERS:
            self.cb_ntp_server.addItem(s_lbl, s_val)
        self.cb_ntp_server.setToolTip("انتخاب یا وارد کردن نشانی سرور همگام‌سازی زمان اینترنتی (NTP)")
        self.btn_ntp_sync_now = QPushButton("همگام‌سازی اکنون")
        self.btn_ntp_sync_now.setObjectName("btnSecondary")
        self.btn_ntp_sync_now.setToolTip("بررسی و همگام‌سازی فوری ساعت با سرور NTP انتخاب‌شده")
        self.btn_ntp_sync_now.clicked.connect(lambda: self._trigger_ntp_sync(manual=True))
        self.lbl_ntp_status = QLabel("")
        self.lbl_ntp_status.setObjectName("settingsHint")
        ntp_row = QWidget()
        ntp_h = QHBoxLayout(ntp_row)
        ntp_h.setContentsMargins(0, 0, 0, 0)
        ntp_h.setSpacing(6)
        ntp_h.addWidget(self.chk_ntp_enabled)
        ntp_h.addWidget(self.cb_ntp_server, 1)
        ntp_h.addWidget(self.btn_ntp_sync_now)

        f_gen.addRow("درصد سود پیش‌فرض فروشگاه (%):", self.sp_set_profit)
        f_gen.addRow("حداقل موجودی پیش‌فرض کالاها:", self.sp_default_min_inventory)
        f_gen.addRow("تعداد صفرهای اضافی قیمت:", self.cb_zero_count)
        f_gen.addRow("حالت باز شدن پنجره:", self.cb_win_mode)
        f_gen.addRow("نام فروشگاه:", self.ed_shop_name)
        f_gen.addRow("زبان برنامه:", self.cb_language)
        f_gen.addRow("قالب تقویم:", self.cb_calendar_format)
        f_gen.addRow("قالب ساعت:", self.cb_time_format)
        f_gen.addRow("موقعیت زمانی (Timezone):", self.cb_timezone)
        f_gen.addRow("ساعت اینترنتی (NTP):", ntp_row)
        f_gen.addRow("", self.lbl_ntp_status)

        # Per-database product taxonomy and catalog customization.
        self.catalog_tabs = QTabWidget()
        products_page = QWidget()

        gb_categories = QGroupBox("دسته‌بندی‌های اصلی")
        self.gb_categories = gb_categories
        categories_layout = QVBoxLayout(gb_categories)
        categories_layout.setContentsMargins(10, 10, 10, 10)
        categories_layout.setSpacing(8)
        self.cb_cfg_category = QComboBox()
        self.ed_cfg_category = SmartLineEdit()
        self.ed_cfg_category.setPlaceholderText("نام فارسی دسته‌بندی اصلی را وارد کنید...")
        self.ed_cfg_category.textChanged.connect(
            lambda _: getattr(self, "_catalog_settings_state", None) and self._catalog_settings_state.capture_from_window(self)
        )
        cat_btn_row = QHBoxLayout()
        btn_add_category = QPushButton("افزودن")
        btn_add_category.clicked.connect(self._add_catalog_category)
        btn_rename_category = QPushButton("تغییر نام")
        btn_rename_category.setObjectName("btnSecondary")
        btn_rename_category.clicked.connect(self._rename_catalog_category)
        btn_delete_category = QPushButton("حذف")
        btn_delete_category.setObjectName("btnDanger")
        btn_delete_category.clicked.connect(self._delete_catalog_category)
        cat_btn_row.addWidget(btn_add_category)
        cat_btn_row.addWidget(btn_rename_category)
        cat_btn_row.addWidget(btn_delete_category)
        lbl_category_current = QLabel("دسته‌بندی اصلی:")
        lbl_category_current.setAlignment(Qt.AlignRight | Qt.AlignVCenter)
        lbl_category_new = QLabel("نام جدید یا نام جایگزین:")
        lbl_category_new.setAlignment(Qt.AlignRight | Qt.AlignVCenter)
        categories_layout.addWidget(labeled_field("دسته‌بندی اصلی:", self.cb_cfg_category))
        categories_layout.addWidget(labeled_field("نام جدید یا نام جایگزین:", self.ed_cfg_category))
        categories_layout.addLayout(cat_btn_row)

        gb_subcategories = QGroupBox("زیرمجموعه‌های دستهٔ انتخاب‌شده")
        self.gb_subcategories = gb_subcategories
        sub_layout = QVBoxLayout(gb_subcategories)
        sub_layout.setContentsMargins(10, 10, 10, 10)
        sub_layout.setSpacing(8)
        self.lst_cfg_subcategories = SmoothScrollListWidget()
        self.lst_cfg_subcategories.setVerticalScrollMode(QAbstractItemView.ScrollPerPixel)
        self.lst_cfg_subcategories.verticalScrollBar().setSingleStep(18)
        self.lst_cfg_subcategories.setMinimumHeight(174)
        self.lst_cfg_subcategories.setMaximumHeight(234)
        self.ed_cfg_subcategory = SmartLineEdit()
        self.ed_cfg_subcategory.setPlaceholderText("نام زیرمجموعه را وارد کنید؛ مثلاً صفحه‌نمایش یا پردازنده...")
        self.ed_cfg_subcategory.textChanged.connect(
            lambda _: getattr(self, "_catalog_settings_state", None) and self._catalog_settings_state.capture_from_window(self)
        )
        sub_btn_row = QHBoxLayout()
        btn_add_sub = QPushButton("افزودن")
        btn_add_sub.setProperty("catalogAction", "addSubcategory")
        btn_add_sub.clicked.connect(self._add_catalog_subcategory)
        btn_rename_sub = QPushButton("تغییر نام")
        btn_rename_sub.setObjectName("btnSecondary")
        btn_rename_sub.setProperty("catalogAction", "renameSubcategory")
        btn_rename_sub.clicked.connect(self._rename_catalog_subcategory)
        btn_delete_sub = QPushButton("حذف")
        btn_delete_sub.setObjectName("btnDanger")
        btn_delete_sub.setProperty("catalogAction", "deleteSubcategory")
        btn_delete_sub.clicked.connect(self._delete_catalog_subcategory)
        sub_btn_row.addWidget(btn_add_sub)
        sub_btn_row.addWidget(btn_rename_sub)
        sub_btn_row.addWidget(btn_delete_sub)
        sub_layout.addWidget(QLabel("فهرست زیرمجموعه‌ها:"))
        sub_layout.addWidget(self.lst_cfg_subcategories)
        sub_layout.addWidget(labeled_field("نام زیرمجموعه:", self.ed_cfg_subcategory))
        self.ed_subcategory_caption = QLineEdit()
        self.ed_subcategory_caption.setPlaceholderText("عنوان دلخواه؛ مانند نوع دستگاه")
        subcaption_editor = QWidget()
        subcaption_row = QHBoxLayout(subcaption_editor)
        subcaption_row.setContentsMargins(0, 0, 0, 0)
        subcaption_row.setSpacing(8)
        subcaption_row.addWidget(self.ed_subcategory_caption, 1)
        self.btn_rename_subcaption = QPushButton("تغییر نام عنوان")
        self.btn_rename_subcaption.setObjectName("btnSecondary")
        self.btn_rename_subcaption.clicked.connect(lambda: self._save_subcategory_caption(show_warning=True))
        subcaption_row.addWidget(self.btn_rename_subcaption)
        sub_layout.addWidget(
            labeled_field("عنوان فیلد زیرمجموعه:", subcaption_editor)
        )
        sub_layout.addLayout(sub_btn_row)

        gb_attributes = QGroupBox("مشخصات فنی سفارشی")
        self.gb_attributes = gb_attributes
        attr_layout = QVBoxLayout(gb_attributes)
        gb_attributes.setLayoutDirection(Qt.RightToLeft)
        attr_layout.setContentsMargins(12, 12, 12, 12)
        attr_layout.setSpacing(9)
        self.lst_cfg_attributes = SmoothScrollListWidget()
        self.lst_cfg_attributes.setVerticalScrollMode(QAbstractItemView.ScrollPerPixel)
        self.lst_cfg_attributes.verticalScrollBar().setSingleStep(18)
        self.lst_cfg_attributes.setMinimumHeight(192)
        self.lst_cfg_attributes.setMaximumHeight(252)
        self.lst_cfg_attributes.setSizePolicy(
            QSizePolicy.Expanding, QSizePolicy.Fixed
        )
        self.ed_cfg_attribute_name = SmartLineEdit()
        self.ed_cfg_attribute_name.setMinimumHeight(32)
        self.ed_cfg_attribute_name.setPlaceholderText(
            "نام فارسی ویژگی؛ مثلاً پردازنده، ظرفیت رم یا نوع پنل"
        )
        self.ed_cfg_attribute_name.textChanged.connect(
            lambda _: getattr(self, "_catalog_settings_state", None) and self._catalog_settings_state.capture_from_window(self)
        )
        self.ed_cfg_attribute_label = SmartLineEdit()
        self.ed_cfg_attribute_label.setMinimumHeight(32)
        self.ed_cfg_attribute_label.setPlaceholderText(
            "عنوان انگلیسی برای نمایش؛ مثلاً CPU یا RAM. در صورت نیاز می‌توانید خالی بگذارید."
        )
        self.lbl_cfg_attribute_help = QLabel(
            "راهنما: نام ویژگی را فارسی بنویسید و در عنوان، معادل انگلیسی آن را وارد کنید؛ "
            "مثلاً «پردازنده» با عنوان «CPU». برای کنار هم نمایش‌دادن مقدار دو ویژگی، "
            "نام ویژگی اصلی را با علامت @ بنویسید؛ مثلاً «@ظرفیت رم». "
            "نمونه خروجی: RAM: 8GB DDR4"
        )
        self.lbl_cfg_attribute_help.setWordWrap(True)
        self.lbl_cfg_attribute_help.setObjectName("settingsHint")
        self.lbl_cfg_attribute_help.setMinimumHeight(38)
        self.attr_values_widget = DynamicAttributeValuesWidget()
        self.ed_cfg_attribute_values = self.attr_values_widget
        self.attr_values_widget.valuesChanged.connect(
            lambda: getattr(self, "_catalog_settings_state", None) and self._catalog_settings_state.capture_from_window(self)
        )
        self.cb_cfg_attribute_subcategory = QComboBox()
        self.cb_cfg_attribute_subcategory.addItem("همهٔ زیرمجموعه‌ها", "")
        self.cb_cfg_attribute_subcategory.setMinimumHeight(32)
        lbl_scope = QLabel("دامنه زیرمجموعه:")
        lbl_scope.setAlignment(Qt.AlignRight | Qt.AlignVCenter)
        lbl_scope.setSizePolicy(QSizePolicy.Maximum, QSizePolicy.Fixed)
        attr_layout.addWidget(
            labeled_field("دامنه زیرمجموعه:", self.cb_cfg_attribute_subcategory)
        )

        self.lst_cfg_attributes.currentItemChanged.connect(
            self._on_catalog_attribute_selected
        )
        attr_btn_row = QHBoxLayout()
        attr_btn_row.setSpacing(8)
        btn_add_attr = QPushButton("افزودن ویژگی")
        btn_add_attr.clicked.connect(self._add_catalog_attribute)
        btn_update_attr = QPushButton("ویرایش")
        btn_update_attr.setObjectName("btnSecondary")
        btn_update_attr.clicked.connect(self._update_catalog_attribute)
        btn_delete_attr = QPushButton("حذف ویژگی")
        btn_delete_attr.setObjectName("btnDanger")
        btn_delete_attr.clicked.connect(self._delete_catalog_attribute)
        attr_btn_row.addWidget(btn_add_attr)
        attr_btn_row.addWidget(btn_update_attr)
        attr_btn_row.addWidget(btn_delete_attr)

        lbl_attribute_list = QLabel("فهرست ویژگی‌های تعریف‌شده:")
        lbl_attribute_list.setAlignment(Qt.AlignRight | Qt.AlignVCenter)
        lbl_attribute_list.setSizePolicy(QSizePolicy.Maximum, QSizePolicy.Fixed)
        attr_layout.addWidget(lbl_attribute_list)
        attr_layout.addWidget(self.lst_cfg_attributes)

        lbl_attribute_name = QLabel("نام ویژگی (فارسی):")
        lbl_attribute_name.setAlignment(Qt.AlignRight | Qt.AlignVCenter)
        lbl_attribute_title = QLabel("عنوان نمایشی (انگلیسی، اختیاری):")
        lbl_attribute_title.setAlignment(Qt.AlignRight | Qt.AlignVCenter)
        lbl_attribute_values = QLabel("مقادیر پیشنهادی:")
        lbl_attribute_values.setAlignment(Qt.AlignRight | Qt.AlignVCenter)
        for label_widget in (
            lbl_attribute_name, lbl_attribute_title, lbl_attribute_values,
        ):
            label_widget.setSizePolicy(QSizePolicy.Maximum, QSizePolicy.Fixed)

        attribute_grid = QGridLayout()
        attribute_grid.setContentsMargins(0, 0, 0, 0)
        attribute_grid.setHorizontalSpacing(10)
        attribute_grid.setVerticalSpacing(8)
        attribute_grid.setColumnStretch(1, 1)
        attribute_grid.setColumnStretch(3, 1)
        attribute_grid.addWidget(
            labeled_field("نام ویژگی (فارسی):", self.ed_cfg_attribute_name), 0, 0, 1, 2
        )
        attribute_grid.addWidget(
            labeled_field("عنوان نمایشی (انگلیسی، اختیاری):", self.ed_cfg_attribute_label),
            0, 2, 1, 2,
        )
        attribute_grid.addWidget(
            labeled_field("مقادیر پیشنهادی:", self.attr_values_widget), 1, 0, 1, 4
        )
        attribute_grid.addWidget(self.lbl_cfg_attribute_help, 2, 0, 1, 4)
        attribute_grid.addLayout(attr_btn_row, 3, 0, 1, 4)
        attr_layout.addLayout(attribute_grid)

        gb_colors = QGroupBox("رنگ‌های قابل انتخاب کالا")
        self.gb_colors = gb_colors
        colors_layout = QVBoxLayout(gb_colors)
        colors_layout.setContentsMargins(10, 10, 10, 10)
        colors_layout.setSpacing(8)
        self.lst_cfg_colors = SmoothScrollListWidget()
        self.lst_cfg_colors.setVerticalScrollMode(QAbstractItemView.ScrollPerPixel)
        self.lst_cfg_colors.verticalScrollBar().setSingleStep(18)
        self.lst_cfg_colors.setMinimumHeight(174)
        self.lst_cfg_colors.setMaximumHeight(234)
        self.ed_cfg_color = SmartLineEdit()
        self.ed_cfg_color.setPlaceholderText("نام رنگ را وارد کنید؛ مثلاً سبز، ذغالی یا نقره‌ای...")
        self.ed_cfg_color.textChanged.connect(
            lambda _: getattr(self, "_catalog_settings_state", None) and self._catalog_settings_state.capture_from_window(self)
        )
        color_btn_row = QHBoxLayout()
        btn_add_color = QPushButton("افزودن رنگ")
        btn_add_color.clicked.connect(self._add_catalog_color)
        btn_rename_color = QPushButton("تغییر نام")
        btn_rename_color.setObjectName("btnSecondary")
        btn_rename_color.clicked.connect(self._rename_catalog_color)
        btn_delete_color = QPushButton("حذف رنگ")
        btn_delete_color.setObjectName("btnDanger")
        btn_delete_color.clicked.connect(self._delete_catalog_color)
        color_btn_row.addWidget(btn_add_color)
        color_btn_row.addWidget(btn_rename_color)
        color_btn_row.addWidget(btn_delete_color)
        lbl_color_name = QLabel("نام رنگ:")
        lbl_color_name.setAlignment(Qt.AlignRight | Qt.AlignVCenter)
        colors_layout.addWidget(QLabel("فهرست رنگ‌های تعریف‌شده:"))
        colors_layout.addWidget(self.lst_cfg_colors)
        colors_layout.addWidget(labeled_field("نام رنگ:", self.ed_cfg_color))
        self.ed_color_field_caption = SmartLineEdit()
        self.ed_color_field_caption.setPlaceholderText("عنوان فیلد رنگ در فرم‌ها؛ پیش‌فرض: رنگ‌ها:")
        self.ed_color_btn_caption = SmartLineEdit()
        self.ed_color_btn_caption.setPlaceholderText("متن دکمه انتخاب رنگ؛ پیش‌فرض: انتخاب رنگ")
        color_cap_widget = QWidget()
        color_cap_row = QHBoxLayout(color_cap_widget)
        color_cap_row.setContentsMargins(0, 0, 0, 0)
        color_cap_row.setSpacing(8)
        self.btn_save_color_captions = QPushButton("ثبت عناوین رنگ")
        self.btn_save_color_captions.setObjectName("btnSecondary")
        self.btn_save_color_captions.clicked.connect(self._save_color_captions_draft)
        color_cap_row.addWidget(self.ed_color_field_caption, 1)
        color_cap_row.addWidget(self.ed_color_btn_caption, 1)
        color_cap_row.addWidget(self.btn_save_color_captions)
        colors_layout.addWidget(labeled_field("عنوان فیلد / دکمه رنگ:", color_cap_widget))
        colors_layout.addLayout(color_btn_row)

        # چیدمان دو ستونه ارگونومیک راست‌به‌چپ مدیریت کالاها (بند ۹)
        # ستون راست (کانتینر اصلی ۱): دسته‌بندی‌ها، زیرمجموعه‌ها و رنگ‌ها به‌صورت عمودی و فضای گسترده
        # ستون چپ (کانتینر اصلی ۲): مشخصات فنی سفارشی با فضای بزرگ، اسکرول نرم و اشغال کامل ارتفاع
        products_page.setLayoutDirection(Qt.RightToLeft)
        products_page.setMinimumHeight(650)
        prod_page_layout = QVBoxLayout(products_page)
        prod_page_layout.setContentsMargins(10, 10, 10, 10)
        prod_page_layout.setSpacing(12)

        prod_actions_bar = QHBoxLayout()
        btn_clear_prod_tax = QPushButton("🗑️ پاک کردن فهرست‌های کالا")
        self.btn_clear_prod_tax = btn_clear_prod_tax
        btn_clear_prod_tax.setObjectName("btnDanger")
        btn_clear_prod_tax.setToolTip("پاک کردن کلیه دسته‌بندی‌ها، زیرمجموعه‌ها، مشخصات فنی و رنگ‌های کالا از پیش‌نویس")
        btn_clear_prod_tax.clicked.connect(self._clear_product_taxonomy)

        btn_import_prod_tax = QPushButton("📥 بارگذاری کالاها از فایل JSON")
        self.btn_import_prod_tax = btn_import_prod_tax
        btn_import_prod_tax.setObjectName("btnSecondary")
        btn_import_prod_tax.setToolTip("بارگذاری ساختار کالا از فایل taxonomy.json خارجی بدون تغییر خدمات")
        btn_import_prod_tax.clicked.connect(self._import_product_taxonomy)

        self.btn_export_prod_tax_section = QPushButton("📤 خروجی JSON همین بخش")
        self.btn_export_prod_tax_section.setObjectName("btnSecondary")
        self.btn_export_prod_tax_section.setToolTip("خروجی گرفتن از دسته‌بندی‌ها، زیرمجموعه‌ها، مشخصات و رنگ‌های کالا در قالب فایل JSON")
        self.btn_export_prod_tax_section.clicked.connect(self._export_product_taxonomy_section)

        self.btn_export_prod_tax_full = QPushButton("📦 خروجی جامع JSON")
        self.btn_export_prod_tax_full.setObjectName("btnSecondary")
        self.btn_export_prod_tax_full.setToolTip("خروجی گرفتن از ساختار کامل کالاها و انواع خدمات در یک فایل جامع default_taxonomy.json")
        self.btn_export_prod_tax_full.clicked.connect(self._export_comprehensive_taxonomy)

        prod_actions_bar.addWidget(btn_clear_prod_tax)
        prod_actions_bar.addWidget(btn_import_prod_tax)
        prod_actions_bar.addWidget(self.btn_export_prod_tax_section)
        prod_actions_bar.addWidget(self.btn_export_prod_tax_full)
        prod_actions_bar.addStretch()
        prod_page_layout.addLayout(prod_actions_bar)

        right_col_widget = QWidget()
        right_col_widget.setLayoutDirection(Qt.RightToLeft)
        right_col_layout = QVBoxLayout(right_col_widget)
        right_col_layout.setContentsMargins(0, 0, 0, 0)
        right_col_layout.setSpacing(14)
        gb_categories.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Preferred)
        gb_subcategories.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Preferred)
        gb_colors.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Preferred)
        right_col_layout.addWidget(gb_categories)
        right_col_layout.addWidget(gb_subcategories)
        right_col_layout.addWidget(gb_colors)
        right_col_layout.addStretch(1)

        right_col_scroll = SmoothScrollArea()
        right_col_scroll.setWidget(right_col_widget)
        right_col_scroll.setWidgetResizable(True)
        right_col_scroll.setFrameShape(QScrollArea.NoFrame)
        right_col_scroll.setMinimumWidth(400)

        gb_attributes.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Expanding)
        left_col_scroll = SmoothScrollArea()
        left_col_scroll.setWidget(gb_attributes)
        left_col_scroll.setWidgetResizable(True)
        left_col_scroll.setFrameShape(QScrollArea.NoFrame)
        left_col_scroll.setMinimumWidth(480)

        cols_layout = QHBoxLayout()
        cols_layout.setSpacing(16)
        cols_layout.addWidget(right_col_scroll, 1)
        cols_layout.addWidget(left_col_scroll, 1)
        prod_page_layout.addLayout(cols_layout, 1)

        self.cb_cfg_category.currentTextChanged.connect(
            self._refresh_catalog_management_lists
        )
        self.cb_cfg_category.currentTextChanged.connect(
            self._on_catalog_category_selected
        )
        self.cb_cfg_category.currentTextChanged.connect(
            self._load_subcategory_caption
        )
        self.cb_cfg_attribute_subcategory.currentIndexChanged.connect(
            self._refresh_catalog_attribute_list
        )
        self.lst_cfg_subcategories.currentItemChanged.connect(
            self._on_catalog_subcategory_selected
        )
        self.lst_cfg_colors.currentItemChanged.connect(
            self._on_catalog_color_selected
        )

        # Service types are managed beside the product catalog, not in a separate
        # application tab. Existing service records retain their stored snapshots.
        service_page = QWidget()
        service_page_layout = QVBoxLayout(service_page)

        service_actions_bar = QHBoxLayout()
        btn_clear_serv_tax = QPushButton("🗑️ پاک کردن فهرست انواع خدمت")
        self.btn_clear_serv_tax = btn_clear_serv_tax
        btn_clear_serv_tax.setObjectName("btnDanger")
        btn_clear_serv_tax.setToolTip("پاک کردن کلیه انواع خدمت از پیش‌نویس")
        btn_clear_serv_tax.clicked.connect(self._clear_service_taxonomy)

        btn_import_serv_tax = QPushButton("📥 بارگذاری خدمات از فایل JSON")
        self.btn_import_serv_tax = btn_import_serv_tax
        btn_import_serv_tax.setObjectName("btnSecondary")
        btn_import_serv_tax.setToolTip("بارگذاری انواع خدمت از فایل taxonomy.json خارجی بدون تغییر کالاها")
        btn_import_serv_tax.clicked.connect(self._import_service_taxonomy)

        self.btn_export_serv_tax_section = QPushButton("📤 خروجی JSON همین بخش")
        self.btn_export_serv_tax_section.setObjectName("btnSecondary")
        self.btn_export_serv_tax_section.setToolTip("خروجی گرفتن از فهرست انواع خدمات در قالب فایل JSON")
        self.btn_export_serv_tax_section.clicked.connect(self._export_service_taxonomy_section)

        self.btn_export_serv_tax_full = QPushButton("📦 خروجی جامع JSON")
        self.btn_export_serv_tax_full.setObjectName("btnSecondary")
        self.btn_export_serv_tax_full.setToolTip("خروجی گرفتن از ساختار کامل کالاها و انواع خدمات در یک فایل جامع default_taxonomy.json")
        self.btn_export_serv_tax_full.clicked.connect(self._export_comprehensive_taxonomy)

        service_actions_bar.addWidget(btn_clear_serv_tax)
        service_actions_bar.addWidget(btn_import_serv_tax)
        service_actions_bar.addWidget(self.btn_export_serv_tax_section)
        service_actions_bar.addWidget(self.btn_export_serv_tax_full)
        service_actions_bar.addStretch()
        service_page_layout.addLayout(service_actions_bar)

        gb_service_types = QGroupBox("مدیریت انواع خدمت")
        self.gb_service_types = gb_service_types
        service_types_layout = QVBoxLayout(gb_service_types)
        self.lst_cfg_service_types = SmoothScrollListWidget()
        self.lst_cfg_service_types.setVerticalScrollMode(QAbstractItemView.ScrollPerPixel)
        self.lst_cfg_service_types.verticalScrollBar().setSingleStep(18)
        self.lst_cfg_service_types.setMaximumHeight(220)
        self.ed_cfg_service_type = SmartLineEdit()
        self.ed_cfg_service_type.setPlaceholderText("نوع خدمت را وارد کنید؛ مثلاً سخت‌افزاری یا نرم‌افزاری...")
        self.lst_cfg_service_types.currentItemChanged.connect(
            self._on_catalog_service_type_selected
        )
        service_type_buttons = QHBoxLayout()
        btn_add_service_type = QPushButton("افزودن نوع خدمت")
        btn_add_service_type.clicked.connect(self._add_catalog_service_type)
        btn_edit_service_type = QPushButton("ویرایش نوع خدمت")
        btn_edit_service_type.setObjectName("btnSecondary")
        btn_edit_service_type.clicked.connect(self._rename_catalog_service_type)
        btn_delete_service_type = QPushButton("حذف نوع خدمت")
        btn_delete_service_type.setObjectName("btnDanger")
        btn_delete_service_type.clicked.connect(self._delete_catalog_service_type)
        service_type_buttons.addWidget(btn_add_service_type)
        service_type_buttons.addWidget(btn_edit_service_type)
        service_type_buttons.addWidget(btn_delete_service_type)
        lbl_service_type = QLabel("نام نوع خدمت:")
        lbl_service_type.setAlignment(Qt.AlignRight | Qt.AlignVCenter)
        service_types_layout.addWidget(QLabel("فهرست انواع خدمت:"))
        service_types_layout.addWidget(self.lst_cfg_service_types)
        service_types_layout.addWidget(
            labeled_field("نام نوع خدمت:", self.ed_cfg_service_type)
        )
        service_types_layout.addLayout(service_type_buttons)
        service_page_layout.addWidget(gb_service_types)
        service_page_layout.addStretch()
        self.catalog_tabs.addTab(products_page, "📦 مدیریت کالاها")
        self.catalog_tabs.addTab(service_page, "🛠️ مدیریت خدمات")

        gb_inventory_export = QGroupBox("تنظیم ستون‌های خروجی موجودی همکار")
        self.gb_inventory_export = gb_inventory_export
        inventory_export_layout = QVBoxLayout(gb_inventory_export)
        inventory_export_layout.setContentsMargins(12, 12, 12, 12)
        inventory_export_layout.setSpacing(10)

        inv_hint = QLabel(
            "ستون‌های موردنظر برای خروجی موجودی همکار را انتخاب کرده و با دکمه‌های «انتقال به بالا» و «انتقال به پایین» یا جابجایی با ماوس ترتیب آنها را مشخص نمایید."
        )
        inv_hint.setWordWrap(True)
        inv_hint.setObjectName("settingsHint")
        inventory_export_layout.addWidget(inv_hint)

        inv_cols_container = QHBoxLayout()
        inv_cols_container.setSpacing(10)

        self.lst_inventory_export_columns = SmoothScrollListWidget()
        self.lst_inventory_export_columns.enable_row_toggle = True
        self.lst_inventory_export_columns.setMinimumHeight(240)
        self.lst_inventory_export_columns.setMaximumHeight(350)
        self.lst_inventory_export_columns.setDragDropMode(QAbstractItemView.InternalMove)
        self.lst_inventory_export_columns.setDefaultDropAction(Qt.MoveAction)
        inv_cols_container.addWidget(self.lst_inventory_export_columns, 1)

        inv_btn_box = QVBoxLayout()
        inv_btn_box.setSpacing(8)
        inv_btn_box.setAlignment(Qt.AlignTop)

        btn_inv_up = QPushButton("⬆️ انتقال به بالا")
        btn_inv_up.setObjectName("btnSecondary")
        btn_inv_up.setMinimumHeight(32)
        btn_inv_up.clicked.connect(self._move_inventory_export_col_up)

        btn_inv_down = QPushButton("⬇️ انتقال به پایین")
        btn_inv_down.setObjectName("btnSecondary")
        btn_inv_down.setMinimumHeight(32)
        btn_inv_down.clicked.connect(self._move_inventory_export_col_down)

        btn_inv_select_all = QPushButton("انتخاب همه")
        btn_inv_select_all.setMinimumHeight(32)
        btn_inv_select_all.clicked.connect(lambda: self._set_all_inventory_export_cols(True))

        btn_inv_deselect_all = QPushButton("لغو انتخاب همه")
        btn_inv_deselect_all.setMinimumHeight(32)
        btn_inv_deselect_all.clicked.connect(lambda: self._set_all_inventory_export_cols(False))

        btn_inv_reset = QPushButton("بازنشانی به پیش‌فرض")
        btn_inv_reset.setObjectName("btnDanger")
        btn_inv_reset.setMinimumHeight(32)
        btn_inv_reset.clicked.connect(self._reset_inventory_export_cols_default)

        inv_btn_box.addWidget(btn_inv_up)
        inv_btn_box.addWidget(btn_inv_down)
        inv_btn_box.addWidget(btn_inv_select_all)
        inv_btn_box.addWidget(btn_inv_deselect_all)
        inv_btn_box.addWidget(btn_inv_reset)
        inv_btn_box.addStretch(1)

        inv_cols_container.addLayout(inv_btn_box)
        inventory_export_layout.addLayout(inv_cols_container)

        self.inventory_export_column_checks = _InventoryColumnChecksProxy(self)
        self._populate_inventory_export_columns_ui()
        inventory_export_page = QWidget()
        inventory_export_page_layout = QVBoxLayout(inventory_export_page)
        inventory_export_page_layout.addWidget(gb_inventory_export)
        inventory_export_page_layout.addStretch(1)

        access_management_page = QWidget()
        access_management_page_layout = QVBoxLayout(access_management_page)
        access_management_page_layout.addWidget(gb_access_levels)
        access_management_page_layout.addStretch(1)

        self.catalog_tabs.addTab(inventory_export_page, "📊 تنظیمات خروجی موجودی همکار")
        report_export_page = self._build_report_export_config_page()
        self.catalog_tabs.addTab(report_export_page, "📑 تنظیمات خروجی اکسل گزارش‌ها")
        self.catalog_tabs.addTab(access_management_page, "🔐 مدیریت سطوح دسترسی")
        self.catalog_tabs.currentChanged.connect(self._on_catalog_subtab_changed)

        self.db_subtabs = QTabWidget()
        db_conn_box = QGroupBox("پایگاه دادهٔ فعال و اتصال")
        self.gb_db = db_conn_box
        f_db = QFormLayout(db_conn_box)
        f_db.setContentsMargins(12, 12, 12, 10)
        f_db.setHorizontalSpacing(14)
        f_db.setVerticalSpacing(8)

        self.lbl_active_db_path = QLabel()
        self.lbl_active_db_path.setObjectName("activeDbPath")
        self.lbl_active_db_path.setWordWrap(False)
        self.lbl_active_db_path.setLayoutDirection(Qt.LeftToRight)
        self.lbl_active_db_path.setAlignment(Qt.AlignLeft | Qt.AlignVCenter)
        self.lbl_active_db_path.setTextInteractionFlags(Qt.TextSelectableByMouse)
        self.lbl_active_db_path.setFrameShape(QLabel.StyledPanel)
        self.lbl_active_db_path.setFrameShadow(QLabel.Sunken)
        self.lbl_active_db_path.setMargin(8)

        self.lst_recent_databases = SmoothScrollListWidget()
        self.lst_recent_databases.setObjectName("recentDatabasesList")
        self.lst_recent_databases.setMouseTracking(True)
        self.lst_recent_databases.setVerticalScrollMode(QAbstractItemView.ScrollPerPixel)
        self.lst_recent_databases.verticalScrollBar().setSingleStep(18)
        self.lst_recent_databases.setMinimumHeight(120)
        self.lst_recent_databases.setMaximumHeight(220)
        self.lst_recent_databases.setSpacing(4)
        self.lst_recent_databases.setUniformItemSizes(True)
        self.lst_recent_databases.setToolTip(
            "برای اتصال از دکمهٔ «اتصال» استفاده کنید؛ علامت × فقط مسیر را از فهرست حذف می‌کند و فایل را پاک نمی‌کند."
        )

        db_btn_row = QHBoxLayout()
        btn_new_db = QPushButton("ایجاد پایگاه داده")
        self.btn_new_db = btn_new_db
        btn_new_db.clicked.connect(self._create_and_connect_new_db)
        btn_open_existing_db = QPushButton("اتصال به پایگاه دادهٔ موجود")
        self.btn_open_existing_db = btn_open_existing_db
        btn_open_existing_db.setObjectName("btnSecondary")
        btn_open_existing_db.clicked.connect(self._connect_existing_db)
        btn_open_db_dir = QPushButton("باز کردن پوشه")
        self.btn_open_db_dir = btn_open_db_dir
        btn_open_db_dir.clicked.connect(self._open_db_folder)
        db_btn_row.addWidget(btn_new_db)
        db_btn_row.addWidget(btn_open_existing_db)
        db_btn_row.addWidget(btn_open_db_dir)

        self.chk_auto_bk = QCheckBox("پشتیبان‌گیری خودکار دوره‌ای فعال باشد")
        self.ed_auto_bk_dir = QLineEdit()
        self.ed_auto_bk_dir.setPlaceholderText("مسیر پوشه پشتیبان‌گیری...")
        btn_browse_bk_dir = QPushButton("انتخاب پوشه...")
        btn_browse_bk_dir.setObjectName("btnSecondary")
        btn_browse_bk_dir.clicked.connect(self._browse_auto_backup_dir)
        auto_bk_dir_row = QHBoxLayout()
        auto_bk_dir_row.addWidget(self.ed_auto_bk_dir, 1)
        auto_bk_dir_row.addWidget(btn_browse_bk_dir)

        self.sp_bk_interval = SelectAllSpinBox()
        self.sp_bk_interval.setRange(1, 1440)
        self.sp_bk_interval.setSuffix(" دقیقه")
        self.sp_bk_interval.setKeyboardTracking(False)
        self.sp_bk_interval.setButtonSymbols(QSpinBox.NoButtons)

        self.sp_bk_retention = SelectAllSpinBox()
        self.sp_bk_retention.setRange(1, 100)
        self.sp_bk_retention.setSuffix(" نسخه")
        self.sp_bk_retention.setKeyboardTracking(False)
        self.sp_bk_retention.setButtonSymbols(QSpinBox.NoButtons)
        self.sp_bk_retention.setToolTip(
            "نسخهٔ جدید ابتدا در پوشهٔ Backups ساخته و بررسی می‌شود؛ سپس نسخه‌های قدیمی‌تر از سقف تعیین‌شده حذف می‌شوند."
        )

        bk_btn_row = QHBoxLayout()
        btn_manual_bk = QPushButton("پشتیبان‌گیری دستی")
        self.btn_manual_bk = btn_manual_bk
        btn_manual_bk.setObjectName("btnSuccess")
        btn_manual_bk.clicked.connect(self._do_manual_backup)
        btn_restore_bk = QPushButton("بازیابی پشتیبان")
        self.btn_restore_bk = btn_restore_bk
        btn_restore_bk.setObjectName("btnDanger")
        btn_restore_bk.clicked.connect(self._do_restore_backup)
        bk_btn_row.addWidget(btn_manual_bk)
        bk_btn_row.addWidget(btn_restore_bk)

        self.lbl_last_backup = QLabel()
        self.lbl_last_backup.setWordWrap(True)
        self.lbl_last_backup.setObjectName("settingsHint")

        f_db.addRow("مسیر پایگاه دادهٔ فعال:", self.lbl_active_db_path)
        f_db.addRow("فهرست پایگاه‌های داده:", self.lst_recent_databases)
        f_db.addRow(db_btn_row)

        gb_auto_bk = QGroupBox("پشتیبان‌گیری خودکار و بازیابی")
        f_bk = QFormLayout(gb_auto_bk)
        f_bk.setContentsMargins(12, 12, 12, 10)
        f_bk.setHorizontalSpacing(14)
        f_bk.setVerticalSpacing(8)
        f_bk.addRow(self.chk_auto_bk)
        f_bk.addRow("پوشه پشتیبان‌گیری خودکار:", auto_bk_dir_row)
        f_bk.addRow("فاصلهٔ پشتیبان‌گیری خودکار:", self.sp_bk_interval)
        f_bk.addRow("حداکثر نسخه‌های پشتیبان خودکار:", self.sp_bk_retention)
        f_bk.addRow(bk_btn_row)
        f_bk.addRow(self.lbl_last_backup)

        db_conn_page = QWidget()
        db_conn_lay = QVBoxLayout(db_conn_page)
        db_conn_lay.addWidget(db_conn_box)
        db_conn_lay.addStretch(1)
        db_bk_page = QWidget()
        db_bk_lay = QVBoxLayout(db_bk_page)
        db_bk_lay.addWidget(gb_auto_bk)
        db_bk_lay.addStretch(1)
        self.db_subtabs.addTab(db_conn_page, "🗄️ پایگاه داده و اتصال")
        self.db_subtabs.addTab(db_bk_page, "♻️ پشتیبان‌گیری و بازیابی")

        gb_about_lic = QGroupBox("اطلاعات نسخه و مدیریت لایسنس نرم‌افزار")
        about_lay = QVBoxLayout(gb_about_lic)
        about_lay.setContentsMargins(16, 16, 16, 16)
        about_lay.setSpacing(14)
        about_lay.addWidget(self.lbl_app_version)
        lic_btn_row = QHBoxLayout()
        lic_btn_row.setSpacing(12)
        lic_btn_row.addWidget(self.btn_settings_license_mgmt)
        lic_btn_row.addWidget(self.btn_settings_export_req)
        about_lay.addLayout(lic_btn_row)
        about_lay.addStretch(1)

        def _wrap_settings_subtab(*widgets):
            page = QWidget()
            p_lay = QVBoxLayout(page)
            p_lay.setContentsMargins(10, 10, 10, 10)
            p_lay.setSpacing(10)
            p_lay.setAlignment(Qt.AlignTop)
            for w in widgets:
                p_lay.addWidget(w)
            p_lay.addStretch(1)
            page.setMinimumWidth(860)
            sc = SmoothScrollArea()
            sc.setWidget(page)
            return sc

        self.settings_subtabs = QTabWidget()
        self.settings_subtabs.addTab(_wrap_settings_subtab(gb_gen), "🎨 عمومی و نمایش")
        self.settings_subtabs.addTab(_wrap_settings_subtab(self.security_subtabs), "🔐 امنیت و رمز عبور")
        self.settings_subtabs.addTab(_wrap_settings_subtab(self.catalog_tabs), "📦 کالاها، خدمات و دسترسی‌ها")
        self.settings_subtabs.addTab(_wrap_settings_subtab(self.db_subtabs), "💾 پایگاه داده و پشتیبان‌گیری")
        self.settings_subtabs.addTab(_wrap_settings_subtab(gb_about_lic), "ℹ️ نسخه و لایسنس")
        layout.addWidget(self.settings_subtabs, 1)

        settings_container = QWidget()
        settings_container_layout = QVBoxLayout(settings_container)
        settings_container_layout.setContentsMargins(0, 0, 0, 0)
        settings_container_layout.setSpacing(0)

        tab.setMinimumWidth(940)
        settings_container_layout.addWidget(tab, 1)

        floating_bar = QWidget()
        floating_bar.setObjectName("floatingSettingsBar")
        floating_bar.setLayoutDirection(Qt.RightToLeft)
        floating_layout = QHBoxLayout(floating_bar)
        floating_layout.setContentsMargins(16, 8, 16, 8)
        floating_layout.setSpacing(12)

        btn_save_set = QPushButton("💾 ذخیره تنظیمات")
        self.btn_save_settings = btn_save_set
        btn_save_set.setMinimumHeight(42)
        btn_save_set.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Fixed)
        btn_save_set.clicked.connect(self._save_general_settings)

        btn_cancel_set = QPushButton("انصراف")
        self.btn_cancel_settings = btn_cancel_set
        btn_cancel_set.setObjectName("btnSecondary")
        btn_cancel_set.setMinimumHeight(42)
        btn_cancel_set.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Fixed)
        btn_cancel_set.clicked.connect(self._rollback_settings)

        floating_layout.addWidget(btn_save_set, 1)
        floating_layout.addWidget(btn_cancel_set, 1)

        settings_container_layout.addWidget(floating_bar, 0)

        self._settings_tab_index = self.tabs.addTab(settings_container, "⚙️ تنظیمات")
        self._load_general_settings_form()

    def _load_general_settings_form(self):
        self._staged_db_password_action = None
        self._staged_db_startup_prompt = None
        cfg = self.db.cfg
        self.chk_req_pass.blockSignals(True)
        self.chk_req_pass.setChecked(bool(cfg.get("require_login_password", False)))
        self.chk_req_pass.blockSignals(False)
        self.sp_set_profit.setValue(int(float(cfg.get("default_profit_pct", 20))))
        if hasattr(self, "sp_default_min_inventory"):
            self.sp_default_min_inventory.setValue(int(cfg.get("default_min_inventory", 1)))

        zero_count = str(cfg.get("zero_append_count", 3))
        zero_index = self.cb_zero_count.findData(zero_count)
        self.cb_zero_count.setCurrentIndex(zero_index if zero_index >= 0 else 0)
        self.cb_win_mode.setCurrentIndex(
            0 if bool(cfg.get("default_window_maximized", True)) else 1
        )
        self.ed_shop_name.setText(
            self.db.get_setting("shop_name", "فروشگاه من") or "فروشگاه من"
        )
        if hasattr(self, "cb_calendar_format"):
            active_cal = self.db.get_setting("calendar_format", "jalali") or "jalali"
            cal_idx = self.cb_calendar_format.findData(active_cal)
            self.cb_calendar_format.setCurrentIndex(cal_idx if cal_idx >= 0 else 0)
        if hasattr(self, "cb_time_format"):
            active_time = self.db.get_setting("time_format", "24h") or "24h"
            time_idx = self.cb_time_format.findData(active_time)
            self.cb_time_format.setCurrentIndex(time_idx if time_idx >= 0 else 0)
        if hasattr(self, "cb_language"):
            active_lang = self.db.get_setting("language", "") or cfg.get("language", "fa") or "fa"
            lang_idx = self.cb_language.findData("en" if str(active_lang).lower() == "en" else "fa")
            self.cb_language.setCurrentIndex(lang_idx if lang_idx >= 0 else 0)
        if hasattr(self, "cb_timezone"):
            active_tz = self.db.get_setting("timezone", "") or cfg.get("timezone", datetime_format.DEFAULT_TIMEZONE) or datetime_format.DEFAULT_TIMEZONE
            tz_idx = self.cb_timezone.findData(active_tz)
            self.cb_timezone.setCurrentIndex(tz_idx if tz_idx >= 0 else 0)
        if hasattr(self, "chk_ntp_enabled"):
            self.chk_ntp_enabled.setChecked(bool(cfg.get("ntp_enabled", True)))
        if hasattr(self, "cb_ntp_server"):
            srv = str(self.db.get_setting("ntp_server", "") or cfg.get("ntp_server", "") or "")
            srv_idx = self.cb_ntp_server.findData(srv)
            if srv_idx >= 0:
                self.cb_ntp_server.setCurrentIndex(srv_idx)
            else:
                self.cb_ntp_server.setEditText(srv)
        try:
            selected_export_columns = json.loads(
                self.db.get_setting("colleague_inventory_export_columns", "[]") or "[]"
            )
        except (TypeError, ValueError, json.JSONDecodeError):
            selected_export_columns = []
        if not selected_export_columns:
            selected_export_columns = [
                "code", "batch_code", "category", "subcategory", "brand_model", "specs",
            ]
        if hasattr(self, "_populate_inventory_export_columns_ui"):
            self._populate_inventory_export_columns_ui(selected_export_columns)
        elif hasattr(self, "inventory_export_column_checks"):
            for key, checkbox in self.inventory_export_column_checks.items():
                checkbox.setChecked(key in selected_export_columns)
        if hasattr(self, "ed_color_field_caption") and hasattr(self, "ed_color_btn_caption"):
            draft_cc = getattr(self, "_color_captions_draft", None)
            if isinstance(draft_cc, tuple) and len(draft_cc) == 2:
                c_ft, c_bt = draft_cc
            else:
                c_ft = self.db.get_setting("color_field_title", "رنگ‌ها:") or "رنگ‌ها:"
                c_bt = self.db.get_setting("color_button_text", "انتخاب رنگ") or "انتخاب رنگ"
            self.ed_color_field_caption.setText(str(c_ft))
            self.ed_color_btn_caption.setText(str(c_bt))
        self._load_subcategory_caption(
            self.cb_cfg_category.currentText()
        )
        self.chk_auto_bk.setChecked(bool(self.db.get_db_config("auto_backup_enabled", True)))
        if hasattr(self, "ed_auto_bk_dir"):
            self.ed_auto_bk_dir.setText(self.db.get_automatic_backup_directory())
        try:
            backup_interval = int(self.db.get_db_config("auto_backup_interval_min", 60))
        except (TypeError, ValueError):
            backup_interval = 60
        self.sp_bk_interval.setValue(max(1, min(1440, backup_interval)))
        self.sp_bk_retention.setValue(
            max(1, min(100, int(self.db.get_db_config("auto_backup_retention_count", 10))))
        )
        last_backup = cfg.get("last_backup_time", "ثبت نشده")
        warning = cfg.get("last_backup_warning", "")
        self.lbl_last_backup.setText(
            f"آخرین پشتیبان‌گیری: {last_backup}" + (f"\n{warning}" if warning else "")
        )
        self.lbl_last_backup.setToolTip(
            warning or f"مسیر نسخه‌های خودکار: {self.db.get_automatic_backup_directory()}"
        )
        self.lbl_active_db_path.setText(self.db.db_path)
        self._refresh_multi_db_combo()
        self._load_catalog_customization_form()
        self._refresh_db_password_status()
        self._refresh_report_export_types_combo()

    def _browse_auto_backup_dir(self):
        current_dir = self.ed_auto_bk_dir.text().strip() or self.db.get_automatic_backup_directory()
        selected_dir = QFileDialog.getExistingDirectory(
            self,
            "انتخاب پوشه پشتیبان‌گیری خودکار",
            current_dir,
            QFileDialog.ShowDirsOnly | QFileDialog.DontResolveSymlinks,
        )
        if selected_dir:
            self.ed_auto_bk_dir.setText(os.path.abspath(selected_dir))

    def _refresh_db_password_status(self):
        if not hasattr(self, "lbl_db_pwd_status"):
            return
        self._updating_db_pwd_ui = True
        try:
            if self._staged_db_password_action:
                action = self._staged_db_password_action.get("action")
                if action == "set":
                    self.lbl_db_pwd_status.setText("🔒 وضعیت: رمز عبور جدید تعیین شده است (ذخیره‌نشده - نیازمند «ذخیره تنظیمات»).")
                    self.lbl_db_pwd_status.setStyleSheet("font-weight: bold; color: #e65100;")
                    self.btn_set_db_pwd.setVisible(False)
                    self.btn_change_db_pwd.setVisible(True)
                    self.btn_remove_db_pwd.setVisible(True)
                    self.chk_db_req_startup_pass.setEnabled(True)
                    req = self._staged_db_startup_prompt if self._staged_db_startup_prompt is not None else self._staged_db_password_action.get("req_startup", True)
                    self.chk_db_req_startup_pass.setChecked(bool(req))
                    return
                elif action == "change":
                    self.lbl_db_pwd_status.setText("🔒 وضعیت: رمز عبور تغییر یافته است (ذخیره‌نشده - نیازمند «ذخیره تنظیمات»).")
                    self.lbl_db_pwd_status.setStyleSheet("font-weight: bold; color: #e65100;")
                    self.btn_set_db_pwd.setVisible(False)
                    self.btn_change_db_pwd.setVisible(True)
                    self.btn_remove_db_pwd.setVisible(True)
                    self.chk_db_req_startup_pass.setEnabled(True)
                    req = self._staged_db_startup_prompt if self._staged_db_startup_prompt is not None else self.db.is_startup_password_prompt_required()
                    self.chk_db_req_startup_pass.setChecked(bool(req))
                    return
                elif action == "remove":
                    self.lbl_db_pwd_status.setText("🔓 وضعیت: رمز عبور حذف خواهد شد (ذخیره‌نشده - نیازمند «ذخیره تنظیمات»).")
                    self.lbl_db_pwd_status.setStyleSheet("font-weight: bold; color: #e65100;")
                    self.btn_set_db_pwd.setVisible(True)
                    self.btn_change_db_pwd.setVisible(False)
                    self.btn_remove_db_pwd.setVisible(False)
                    self.chk_db_req_startup_pass.setEnabled(False)
                    self.chk_db_req_startup_pass.setChecked(False)
                    return

            is_protected = self.db.is_password_protected()
            if is_protected:
                req_startup = self._staged_db_startup_prompt if self._staged_db_startup_prompt is not None else self.db.is_startup_password_prompt_required()
                if self._staged_db_startup_prompt is not None and self._staged_db_startup_prompt != self.db.is_startup_password_prompt_required():
                    self.lbl_db_pwd_status.setText("🔒 وضعیت: پایگاه داده با رمز عبور محافظت می‌شود (تنظیم درخواست ورود در انتظار «ذخیره تنظیمات»).")
                    self.lbl_db_pwd_status.setStyleSheet("font-weight: bold; color: #e65100;")
                else:
                    self.lbl_db_pwd_status.setText("🔒 وضعیت: پایگاه داده با رمز عبور محافظت می‌شود.")
                    self.lbl_db_pwd_status.setStyleSheet("font-weight: bold; color: #2e7d32;")
                self.btn_set_db_pwd.setVisible(False)
                self.btn_change_db_pwd.setVisible(True)
                self.btn_remove_db_pwd.setVisible(True)
                self.chk_db_req_startup_pass.setEnabled(True)
                self.chk_db_req_startup_pass.setChecked(bool(req_startup))
            else:
                self.lbl_db_pwd_status.setText("🔓 وضعیت: پایگاه داده فاقد رمز عبور است.")
                self.lbl_db_pwd_status.setStyleSheet("font-weight: bold; color: #757575;")
                self.btn_set_db_pwd.setVisible(True)
                self.btn_change_db_pwd.setVisible(False)
                self.btn_remove_db_pwd.setVisible(False)
                self.chk_db_req_startup_pass.setEnabled(False)
                self.chk_db_req_startup_pass.setChecked(False)
        finally:
            self._updating_db_pwd_ui = False

    def _on_db_startup_password_toggled(self, checked):
        if getattr(self, "_updating_db_pwd_ui", False):
            return
        is_prot = (self._staged_db_password_action and self._staged_db_password_action.get("action") in ("set", "change")) or (self.db.is_password_protected() and not (self._staged_db_password_action and self._staged_db_password_action.get("action") == "remove"))
        if not is_prot:
            return
        self._staged_db_startup_prompt = bool(checked)
        self._refresh_db_password_status()

    def _on_set_db_password_clicked(self):
        if not self._require_license_feature("database_encryption"):
            return
        dialog = QDialog(self)
        dialog.setWindowTitle("تعیین رمز عبور پایگاه داده")
        dialog.setLayoutDirection(Qt.RightToLeft)
        dialog.setFixedWidth(480)
        d_layout = QVBoxLayout(dialog)
        d_layout.setContentsMargins(20, 20, 20, 20)
        d_layout.setSpacing(14)

        form = QFormLayout()
        form.setLabelAlignment(Qt.AlignRight)
        form.setHorizontalSpacing(15)
        form.setVerticalSpacing(12)
        ed_new = QLineEdit()
        ed_new.setEchoMode(QLineEdit.Password)
        ed_new.setPlaceholderText("رمز عبور جدید پایگاه داده...")
        ed_confirm = QLineEdit()
        ed_confirm.setEchoMode(QLineEdit.Password)
        ed_confirm.setPlaceholderText("تکرار رمز عبور جدید...")
        chk_show = QCheckBox("نمایش رمز عبور")
        chk_req_startup = QCheckBox("درخواست رمز عبور در زمان ورود به برنامه")
        chk_req_startup.setChecked(True)

        def toggle_show(state):
            mode = QLineEdit.Normal if state else QLineEdit.Password
            ed_new.setEchoMode(mode)
            ed_confirm.setEchoMode(mode)

        chk_show.toggled.connect(toggle_show)

        form.addRow("رمز عبور جدید:", ed_new)
        form.addRow("تکرار رمز عبور:", ed_confirm)
        form.addRow("", chk_show)
        form.addRow("", chk_req_startup)
        d_layout.addLayout(form)

        btn_row = QHBoxLayout()
        btn_ok = QPushButton("💾 ثبت رمز عبور")
        btn_ok.setObjectName("btnSuccess")
        btn_cancel = QPushButton("انصراف")
        btn_cancel.setObjectName("btnSecondary")
        btn_cancel.clicked.connect(dialog.reject)

        def do_set():
            p1 = ed_new.text().strip()
            p2 = ed_confirm.text().strip()
            if not p1:
                QMessageBox.warning(dialog, "خطا", "رمز عبور نمی‌تواند خالی باشد.")
                ed_new.setFocus()
                return
            if p1 != p2:
                QMessageBox.warning(dialog, "خطا", "تکرار رمز عبور با رمز عبور واردشده همخوانی ندارد.")
                ed_confirm.setFocus()
                return
            self._staged_db_password_action = {
                "action": "set",
                "new_pwd": p1,
                "req_startup": chk_req_startup.isChecked(),
            }
            if self._staged_db_startup_prompt is None:
                self._staged_db_startup_prompt = chk_req_startup.isChecked()
            self._refresh_db_password_status()
            QMessageBox.information(self, "آماده ذخیره", "رمز عبور جدید ثبت شد. برای اعمال نهایی دکمه «ذخیره تنظیمات» را بزنید.")
            dialog.accept()

        btn_ok.clicked.connect(do_set)
        btn_row.addWidget(btn_ok)
        btn_row.addWidget(btn_cancel)
        d_layout.addLayout(btn_row)
        apply_dialog_theme(dialog, parent=self)
        dialog.exec()

    def _on_change_db_password_clicked(self):
        if not self._require_license_feature("database_encryption"):
            return
        dialog = QDialog(self)
        dialog.setWindowTitle("تغییر رمز عبور پایگاه داده")
        dialog.setLayoutDirection(Qt.RightToLeft)
        dialog.setFixedWidth(480)
        d_layout = QVBoxLayout(dialog)
        d_layout.setContentsMargins(20, 20, 20, 20)
        d_layout.setSpacing(14)

        form = QFormLayout()
        form.setLabelAlignment(Qt.AlignRight)
        form.setHorizontalSpacing(15)
        form.setVerticalSpacing(12)
        ed_old = QLineEdit()
        ed_old.setEchoMode(QLineEdit.Password)
        ed_old.setPlaceholderText("رمز عبور فعلی پایگاه داده...")
        ed_new = QLineEdit()
        ed_new.setEchoMode(QLineEdit.Password)
        ed_new.setPlaceholderText("رمز عبور جدید پایگاه داده...")
        ed_confirm = QLineEdit()
        ed_confirm.setEchoMode(QLineEdit.Password)
        ed_confirm.setPlaceholderText("تکرار رمز عبور جدید...")
        chk_show = QCheckBox("نمایش رمزهای عبور")

        def toggle_show(state):
            mode = QLineEdit.Normal if state else QLineEdit.Password
            ed_old.setEchoMode(mode)
            ed_new.setEchoMode(mode)
            ed_confirm.setEchoMode(mode)

        chk_show.toggled.connect(toggle_show)

        form.addRow("رمز عبور فعلی:", ed_old)
        form.addRow("رمز عبور جدید:", ed_new)
        form.addRow("تکرار رمز عبور جدید:", ed_confirm)
        form.addRow("", chk_show)
        d_layout.addLayout(form)

        btn_row = QHBoxLayout()
        btn_ok = QPushButton("💾 تغییر رمز")
        btn_ok.setObjectName("btnSuccess")
        btn_cancel = QPushButton("انصراف")
        btn_cancel.setObjectName("btnSecondary")
        btn_cancel.clicked.connect(dialog.reject)

        def do_change():
            p_old = ed_old.text().strip()
            p1 = ed_new.text().strip()
            p2 = ed_confirm.text().strip()
            if not p_old:
                QMessageBox.warning(dialog, "خطا", "رمز عبور فعلی نمی‌تواند خالی باشد.")
                ed_old.setFocus()
                return
            effective_pwd_match = False
            if self._staged_db_password_action and self._staged_db_password_action.get("action") in ("set", "change"):
                effective_pwd_match = (p_old == self._staged_db_password_action.get("new_pwd"))
            else:
                effective_pwd_match = self.db.verify_database_password(p_old)
            if not effective_pwd_match:
                QMessageBox.warning(dialog, "خطا", "رمز عبور فعلی نادرست است.")
                ed_old.setFocus()
                return
            if not p1:
                QMessageBox.warning(dialog, "خطا", "رمز عبور جدید نمی‌تواند خالی باشد.")
                ed_new.setFocus()
                return
            if p1 != p2:
                QMessageBox.warning(dialog, "خطا", "تکرار رمز عبور با رمز عبور جدید همخوانی ندارد.")
                ed_confirm.setFocus()
                return
            if self._staged_db_password_action and self._staged_db_password_action.get("action") == "set":
                self._staged_db_password_action["new_pwd"] = p1
            else:
                orig_old = self._staged_db_password_action.get("old_pwd", p_old) if self._staged_db_password_action else p_old
                self._staged_db_password_action = {
                    "action": "change",
                    "old_pwd": orig_old,
                    "new_pwd": p1,
                }
            self._refresh_db_password_status()
            QMessageBox.information(self, "آماده ذخیره", "رمز عبور جدید ثبت شد. برای اعمال نهایی دکمه «ذخیره تنظیمات» را بزنید.")
            dialog.accept()

        btn_ok.clicked.connect(do_change)
        btn_row.addWidget(btn_ok)
        btn_row.addWidget(btn_cancel)
        d_layout.addLayout(btn_row)
        apply_dialog_theme(dialog, parent=self)
        dialog.exec()

    def _on_remove_db_password_clicked(self):
        if not self._require_license_feature("database_encryption"):
            return
        dialog = QDialog(self)
        dialog.setWindowTitle("حذف رمز عبور پایگاه داده")
        dialog.setLayoutDirection(Qt.RightToLeft)
        dialog.setFixedWidth(480)
        d_layout = QVBoxLayout(dialog)
        d_layout.setContentsMargins(20, 20, 20, 20)
        d_layout.setSpacing(14)

        form = QFormLayout()
        form.setLabelAlignment(Qt.AlignRight)
        form.setHorizontalSpacing(15)
        form.setVerticalSpacing(12)
        ed_cur = QLineEdit()
        ed_cur.setEchoMode(QLineEdit.Password)
        ed_cur.setPlaceholderText("رمز عبور فعلی پایگاه داده...")
        chk_show = QCheckBox("نمایش رمز عبور")

        def toggle_show(state):
            mode = QLineEdit.Normal if state else QLineEdit.Password
            ed_cur.setEchoMode(mode)

        chk_show.toggled.connect(toggle_show)

        form.addRow("رمز عبور فعلی:", ed_cur)
        form.addRow("", chk_show)
        d_layout.addLayout(form)

        btn_row = QHBoxLayout()
        btn_ok = QPushButton("🔓 حذف رمز عبور")
        btn_ok.setObjectName("btnDanger")
        btn_cancel = QPushButton("انصراف")
        btn_cancel.setObjectName("btnSecondary")
        btn_cancel.clicked.connect(dialog.reject)

        def do_remove():
            p_cur = ed_cur.text().strip()
            if not p_cur:
                QMessageBox.warning(dialog, "خطا", "رمز عبور فعلی نمی‌تواند خالی باشد.")
                ed_cur.setFocus()
                return
            effective_pwd_match = False
            if self._staged_db_password_action and self._staged_db_password_action.get("action") in ("set", "change"):
                effective_pwd_match = (p_cur == self._staged_db_password_action.get("new_pwd"))
            else:
                effective_pwd_match = self.db.verify_database_password(p_cur)
            if not effective_pwd_match:
                QMessageBox.warning(dialog, "خطا", "رمز عبور فعلی نادرست است.")
                ed_cur.setFocus()
                return
            if not _ask_yes_no(
                dialog,
                "تأیید حذف رمز",
                "آیا مطمئن هستید که می‌خواهید رمز عبور پایگاه داده را حذف کنید؟\nدر این صورت فایل پایگاه داده بدون رمز قابل بازگشایی خواهد بود.",
            ):
                return
            if not self.db.is_password_protected():
                self._staged_db_password_action = None
                self._staged_db_startup_prompt = None
            else:
                orig_pwd = self._staged_db_password_action.get("old_pwd", p_cur) if (self._staged_db_password_action and self._staged_db_password_action.get("action") == "change") else p_cur
                # Stage removal instead of decrypting immediately on disk (REQ-4)
                self._staged_db_password_action = {"action": "remove", "pwd": orig_pwd}
                self._staged_db_startup_prompt = None
            self._refresh_db_password_status()
            QMessageBox.information(
                dialog,
                "حذف رمز عبور",
                "درخواست حذف رمز عبور ثبت شد.\nبرای اعمال نهایی روی فایل پایگاه داده، روی «ذخیره تنظیمات» کلیک کنید."
            )
            dialog.accept()

        btn_ok.clicked.connect(do_remove)
        btn_row.addWidget(btn_ok)
        btn_row.addWidget(btn_cancel)
        d_layout.addLayout(btn_row)
        apply_dialog_theme(dialog, parent=self)
        dialog.exec()

    def _deduplicate_catalog_draft(self):
        """Collapse visually identical Persian catalogue names while tracking DB renames."""
        for category, values in list(self._taxonomy_draft.get("subcategories", {}).items()):
            seen = {}
            unique = []
            for value in values:
                key = normalize_catalog_label(value)
                if not key:
                    continue
                if key in seen:
                    canonical = seen[key]
                    if value != canonical:
                        self._pending_subcategory_renames.append((category, value, canonical))
                        for definition in self._taxonomy_draft.get("attributes", {}).get(category, []):
                            if normalize_catalog_label(definition.get("subcategory") or "") == key:
                                definition["subcategory"] = canonical
                    continue
                seen[key] = value
                unique.append(value)
            self._taxonomy_draft["subcategories"][category] = unique

        for category, definitions in list(self._taxonomy_draft.get("attributes", {}).items()):
            seen = {}
            unique = []
            for definition in definitions:
                name = str(definition.get("name") or "").strip()
                scope = str(definition.get("subcategory") or "").strip()
                key = (normalize_catalog_label(name), normalize_catalog_label(scope))
                if not key[0]:
                    continue
                existing = seen.get(key)
                if existing is None:
                    seen[key] = definition
                    unique.append(definition)
                    continue
                old_name = name
                canonical_name = str(existing.get("name") or "").strip()
                if old_name != canonical_name:
                    self._pending_attribute_renames.append(
                        (category, old_name, canonical_name, scope, scope)
                    )
                merged_values = list(existing.get("values") or []) + list(definition.get("values") or [])
                existing["values"] = list(dict.fromkeys(
                    str(value).strip() for value in merged_values if str(value).strip()
                ))
                if not str(existing.get("label") or "").strip():
                    existing["label"] = definition.get("label") or ""
            self._taxonomy_draft["attributes"][category] = unique

    @staticmethod
    def _merge_default_catalog_subcategories(config):
        merged = copy.deepcopy(config) if isinstance(config, dict) else {}
        categories = list(merged.get("categories") or [])
        subcategories = merged.setdefault("subcategories", {})
        attributes = merged.setdefault("attributes", {})
        for category in list(subcategories) + list(attributes):
            if category and category not in categories:
                categories.append(category)
        merged["categories"] = categories

        # Recover subcategories from attribute definitions
        for category, definitions in attributes.items():
            if not isinstance(definitions, list):
                continue
            values = subcategories.setdefault(category, [])
            known = {normalize_catalog_label(value) for value in values}
            for definition in definitions:
                scope = str(definition.get("subcategory") or "").strip()
                key = normalize_catalog_label(scope)
                if key and key not in known:
                    values.append(scope)
                    known.add(key)

        # Canonicalize attribute names & display titles
        name_aliases = {
            "cpu": "پردازنده", "processor": "پردازنده",
            "ram": "ظرفیت رم", "ramcapacity": "ظرفیت رم",
            "ramtype": "نسل رم", "ddrversion": "نسخه DDR",
            "storage": "حافظه داخلی", "internalstorage": "حافظه داخلی",
            "gpu": "پردازنده گرافیکی", "graphicsprocessor": "پردازنده گرافیکی",
            "display": "صفحه‌نمایش", "capacity": "ظرفیت",
            "interface": "نوع رابط", "socket": "نوع سوکت",
            "connectivity": "نوع اتصال / پورت",
            "مشخصه": "مشخصات", "specification": "مشخصات",
            "specifications": "مشخصات", "additionaldetails": "مشخصات تکمیلی",
            "size": "سایز", "panel": "نوع پنل", "paneltype": "نوع پنل",
            "refreshrate": "نرخ نوسازی", "ports": "درگاه‌ها",
            "voltage": "ولتاژ", "currentpower": "آمپر و توان",
            "connector": "نوع سوکت", "networkstandard": "استاندارد شبکه",
            "portcount": "تعداد درگاه", "printtechnology": "فناوری چاپ",
            "printcolor": "نوع چاپ", "printtype": "نوع چاپ",
            "frequency": "فرکانس", "bus": "فرکانس",
            "tdp": "توان طراحی حرارتی", "vram": "حافظه گرافیکی",
            "ramfrequency": "فرکانس", "memoryfrequency": "فرکانس",
            "resolution": "وضوح تصویر", "screensize": "سایز",
            "graphic": "پردازنده گرافیکی", "graphiccard": "پردازنده گرافیکی",
            "نوعram": "نسل رم",
            "warranty": "گارانتی", "serialnumber": "شماره سریال",
            "model": "مدل", "brand": "برند",
        }
        display_titles = {
            normalize_catalog_label(name): title
            for name, title in {
                "پردازنده": "CPU", "ظرفیت رم": "RAM Capacity",
                "نسل رم": "RAM Type", "نسخه DDR": "DDR Version",
                "حافظه داخلی": "Storage", "پردازنده گرافیکی": "GPU",
                "صفحه‌نمایش": "Display", "ظرفیت": "Capacity",
                "نوع رابط": "Interface", "نوع سوکت": "Socket",
                "نوع اتصال / پورت": "Connectivity", "مشخصات": "Specifications",
                "مشخصات تکمیلی": "Additional Specifications",
                "سایز": "Size", "نوع پنل": "Panel Type",
                "نرخ نوسازی": "Refresh Rate", "درگاه‌ها": "Ports",
                "ولتاژ": "Voltage", "آمپر و توان": "Current / Power",
                "استاندارد شبکه": "Network Standard", "تعداد درگاه": "Port Count",
                "فناوری چاپ": "Print Technology", "نوع چاپ": "Print Type",
                "فرکانس": "Frequency", "وضوح تصویر": "Resolution",
                "توان طراحی حرارتی": "TDP", "حافظه گرافیکی": "VRAM",
                "گارانتی": "Warranty", "شماره سریال": "Serial Number",
                "مدل": "Model", "برند": "Brand",
            }.items()
        }
        generic_titles = {
            "specification", "specifications", "additional details",
            "additional detail", "additional specifications",
        }
        for category, definitions in list(attributes.items()):
            if not isinstance(definitions, list):
                definitions = []
            for item in definitions:
                if not isinstance(item, dict):
                    continue
                raw_name = str(item.get("name") or "").strip()
                normalized_name = normalize_catalog_label(raw_name)
                if normalized_name in name_aliases:
                    item["name"] = name_aliases[normalized_name]
                name = str(item.get("name") or "").strip()
                raw_label = str(item.get("label") or "").strip()
                expected_title = display_titles.get(normalize_catalog_label(name))
                if expected_title and (
                    not raw_label
                    or raw_label.casefold() in generic_titles
                    or normalize_catalog_label(raw_label) ==
                       normalize_catalog_label("Additional Details")
                    or raw_label != expected_title
                ):
                    item["label"] = expected_title
                elif (
                    not raw_label
                    or raw_label.casefold() in generic_titles
                    or normalize_catalog_label(raw_label) ==
                       normalize_catalog_label("Additional Details")
                ):
                    item["label"] = "Technical Specifications"
            attributes[category] = definitions

        # Deduplicate subcategories for each category
        for category in categories:
            current = subcategories.setdefault(category, [])
            deduped = []
            seen_keys = set()
            for val in current:
                k = normalize_catalog_label(val)
                if k and k not in seen_keys:
                    seen_keys.add(k)
                    deduped.append(val)
            subcategories[category] = deduped

        merged["attributes"] = attributes
        merged["subcategories"] = subcategories
        return merged

    @staticmethod
    def _enforce_other_subcategory_attribute_contract(config):
        """Deduplicate subcategories and categories, keeping «سایر موارد» strictly last."""
        if not isinstance(config, dict):
            return config
        categories = list(config.get("categories") or [])
        subcategories = config.setdefault("subcategories", {})
        attributes = config.setdefault("attributes", {})
        other_key = normalize_catalog_label("سایر موارد")
        spec_keys = {
            normalize_catalog_label("مشخصات"),
            normalize_catalog_label("مشخصه"),
            normalize_catalog_label("specification"),
            normalize_catalog_label("specifications"),
        }

        # Keep «سایر موارد» strictly last in categories list
        clean_categories = []
        has_other_category = False
        other_category_label = "سایر موارد"
        for cat in categories:
            cat_key = normalize_catalog_label(cat)
            if cat_key == other_key:
                has_other_category = True
                other_category_label = cat
            elif cat and cat not in clean_categories:
                clean_categories.append(cat)
        if has_other_category:
            clean_categories.append(other_category_label)
        config["categories"] = clean_categories
        categories = clean_categories

        for category in categories:
            values = subcategories.setdefault(category, [])
            has_other = False
            other_label = "سایر موارد"
            unique_values = []
            seen = set()
            for value in values:
                key = normalize_catalog_label(value)
                if not key or key in seen:
                    continue
                seen.add(key)
                if key == other_key or "سایرموارد" in key:
                    has_other = True
                    other_label = value
                else:
                    unique_values.append(value)
            if has_other:
                unique_values.append(other_label)
            subcategories[category] = unique_values

            if has_other:
                definitions = attributes.setdefault(category, [])
                retained = []
                spec_values = []
                for item in definitions:
                    if not isinstance(item, dict):
                        continue
                    item_sub_key = normalize_catalog_label(item.get("subcategory") or "")
                    if item_sub_key != other_key and "سایرموارد" not in item_sub_key:
                        retained.append(item)
                        continue
                    if normalize_catalog_label(item.get("name") or "") in spec_keys:
                        spec_values.extend(item.get("values") or [])
                retained.append({
                    "name": "مشخصات",
                    "label": "Specifications",
                    "values": list(dict.fromkeys(
                        str(value).strip() for value in spec_values
                        if str(value).strip()
                    )),
                    "subcategory": other_label,
                })
                attributes[category] = retained

        config["attributes"] = attributes
        config["subcategories"] = subcategories
        return config

    def _set_default_subcategory_removed(self, category, value, removed=True):
        pass

    def _merge_product_subcategories_into_draft(self):
        """Expose categories/subcategories already referenced by persisted products."""
        with self.db.get_connection() as conn:
            rows = conn.execute(
                """
                SELECT DISTINCT category, sub_category
                FROM products
                WHERE TRIM(COALESCE(category, '')) <> ''
                   OR TRIM(COALESCE(sub_category, '')) <> ''
                ORDER BY category COLLATE NOCASE, sub_category COLLATE NOCASE
                """
            ).fetchall()

        categories = self._taxonomy_draft.setdefault("categories", [])
        subcategories = self._taxonomy_draft.setdefault("subcategories", {})
        for row in rows:
            raw_category = str(row["category"] or "").strip()
            raw_subcategory = str(row["sub_category"] or "").strip()
            category = next(
                (
                    value for value in categories
                    if normalize_catalog_label(value)
                    == normalize_catalog_label(raw_category)
                ),
                raw_category,
            )
            if not category:
                continue
            if category not in categories:
                categories.append(category)
            values = subcategories.setdefault(category, [])
            if raw_subcategory and not any(
                normalize_catalog_label(value)
                == normalize_catalog_label(raw_subcategory)
                for value in values
            ):
                values.append(raw_subcategory)

    def _merge_builtin_product_features_into_draft(self):
        """No-op: All taxonomy and attributes are loaded strictly from config/seed."""
        pass

    def _merge_persisted_product_spec_fields_into_draft(self):
        """Recover feature keys saved on products but missing from the settings catalogue."""
        with self.db.get_connection() as conn:
            rows = conn.execute(
                """
                SELECT category, sub_category, specs_json
                FROM products
                WHERE TRIM(COALESCE(category, '')) <> ''
                ORDER BY category COLLATE NOCASE, sub_category COLLATE NOCASE, id
                """
            ).fetchall()

        attributes = self._taxonomy_draft.setdefault("attributes", {})
        for row in rows:
            category = str(row["category"] or "").strip()
            scope = str(row["sub_category"] or "").strip()
            if not category or normalize_catalog_label(scope) == normalize_catalog_label("سایر موارد"):
                continue
            try:
                specs = json.loads(row["specs_json"] or "{}")
            except (TypeError, ValueError, json.JSONDecodeError):
                continue
            if not isinstance(specs, dict):
                continue
            definitions = attributes.setdefault(category, [])
            for raw_name in specs:
                name = str(raw_name or "").strip()
                name_key = normalize_catalog_label(name)
                if not name_key:
                    continue
                if any(
                    normalize_catalog_label(item.get("name")) == name_key
                    and (
                        not str(item.get("subcategory") or "").strip()
                        or normalize_catalog_label(item.get("subcategory"))
                        == normalize_catalog_label(scope)
                    )
                    for item in definitions
                ):
                    continue
                definitions.append({
                    "name": name,
                    "label": "",
                    "values": [],
                    "subcategory": scope,
                })

    def _add_or_rename_catalog_subcategory(self):
        """Apply subcategory create/rename and field-caption changes from one action."""
        selected = self.lst_cfg_subcategories.currentItem()
        new_name = self.ed_cfg_subcategory.text().strip()
        if selected is None and new_name:
            self._add_catalog_subcategory()
        elif selected is not None and new_name and new_name != selected.text():
            self._rename_catalog_subcategory()
        self._save_subcategory_caption(show_warning=False)

    def _load_catalog_customization_form(self):
        stored = self.db.get_product_catalog_config()
        self._taxonomy_draft = self._merge_default_catalog_subcategories(stored)
        self._merge_product_subcategories_into_draft()
        self._taxonomy_draft = self._merge_default_catalog_subcategories(
            self._taxonomy_draft
        )
        self._pending_category_renames = []
        self._pending_subcategory_renames = []
        self._pending_attribute_renames = []
        self._pending_color_renames = []
        self._pending_service_type_renames = []

        # Compare raw stored definitions with the draft. Queue JSON
        # key changes so product values are preserved when settings are saved.
        original_attributes = stored.get("attributes", {}) if isinstance(stored, dict) else {}
        localized_attributes = self._taxonomy_draft.get("attributes", {})
        other_key = normalize_catalog_label("سایر موارد")
        for category, original_definitions in original_attributes.items():
            localized_definitions = localized_attributes.get(category, [])
            if not isinstance(original_definitions, list):
                continue
            scopes = []
            for definition in original_definitions:
                scope = str(definition.get("subcategory") or "")
                scope_key = normalize_catalog_label(scope)
                if scope_key != other_key and scope_key not in scopes:
                    scopes.append(scope_key)
            for scope_key in scopes:
                originals = [
                    item for item in original_definitions
                    if normalize_catalog_label(item.get("subcategory") or "") == scope_key
                ]
                localized = [
                    item for item in localized_definitions
                    if normalize_catalog_label(item.get("subcategory") or "") == scope_key
                ]
                for original, localized_item in zip(originals, localized):
                    old_name = str(original.get("name") or "").strip()
                    new_name = str(localized_item.get("name") or "").strip()
                    if old_name and new_name and old_name != new_name:
                        scope = str(original.get("subcategory") or "")
                        self._pending_attribute_renames.append(
                            (category, old_name, new_name, scope, scope)
                        )

        self._merge_builtin_product_features_into_draft()
        self._merge_persisted_product_spec_fields_into_draft()
        self._deduplicate_catalog_draft()
        self._taxonomy_draft = self._enforce_other_subcategory_attribute_contract(
            self._taxonomy_draft
        )

        self.catalog_config = copy.deepcopy(self._taxonomy_draft)

        self.cb_cfg_category.blockSignals(True)
        self.cb_cfg_category.clear()
        self.cb_cfg_category.addItems(self._taxonomy_draft.get("categories", []))
        self.cb_cfg_category.blockSignals(False)
        if self.cb_cfg_category.count():
            self.cb_cfg_category.setCurrentIndex(0)
        self._load_subcategory_caption(self.cb_cfg_category.currentText())
        self._refresh_catalog_management_lists()
        if hasattr(self, "specs_widget"):
            current_category = self.cb_prod_cat.currentText()
            if current_category:
                self._configure_product_specs(current_category)

    def _refresh_catalog_management_lists(self, *_):
        if not hasattr(self, "_taxonomy_draft"):
            return
        category = self.cb_cfg_category.currentText().strip()
        self.lst_cfg_subcategories.clear()
        subcategories = self._taxonomy_draft["subcategories"].get(category, [])
        subcategories = list(dict.fromkeys(
            value for value in subcategories if normalize_catalog_label(value)
        ))
        unique_subcategories = []
        seen_subcategory_keys = set()
        for value in subcategories:
            key = normalize_catalog_label(value)
            if key not in seen_subcategory_keys:
                seen_subcategory_keys.add(key)
                unique_subcategories.append(value)
                self.lst_cfg_subcategories.addItem(value)
        subcategories = unique_subcategories

        current_scope = self.cb_cfg_attribute_subcategory.currentData() or ""
        self.cb_cfg_attribute_subcategory.blockSignals(True)
        self.cb_cfg_attribute_subcategory.clear()
        self.cb_cfg_attribute_subcategory.addItem("همهٔ زیرمجموعه‌ها", "")
        for value in subcategories:
            self.cb_cfg_attribute_subcategory.addItem(value, value)
        scope_index = self.cb_cfg_attribute_subcategory.findData(current_scope)
        self.cb_cfg_attribute_subcategory.setCurrentIndex(
            scope_index if scope_index >= 0 else 0
        )
        self.cb_cfg_attribute_subcategory.blockSignals(False)
        self._refresh_catalog_attribute_list()
        self.lst_cfg_colors.clear()
        for color in self._taxonomy_draft["colors"]:
            self.lst_cfg_colors.addItem(color)
        self.lst_cfg_service_types.clear()
        for service_type in self._taxonomy_draft.get("service_types", []):
            self.lst_cfg_service_types.addItem(service_type)

    def _refresh_catalog_attribute_list(self, *_):
        if not hasattr(self, "_taxonomy_draft"):
            return
        category = self.cb_cfg_category.currentText().strip()
        selected_scope = normalize_catalog_label(
            self.cb_cfg_attribute_subcategory.currentData() or ""
        )
        self.lst_cfg_attributes.clear()
        seen = set()
        for definition_index, definition in enumerate(
            self._taxonomy_draft.get("attributes", {}).get(category, [])
        ):
            scope = str(definition.get("subcategory") or "").strip()
            scope_key = normalize_catalog_label(scope)
            feature_key = normalize_catalog_label(definition.get("name") or "")
            identity = (feature_key, scope_key)
            if not feature_key or identity in seen:
                continue
            if selected_scope and scope_key and scope_key != selected_scope:
                continue
            seen.add(identity)
            values = "، ".join(definition.get("values", []))
            display_scope = scope or "همهٔ زیرمجموعه‌ها"
            title = str(definition.get("label") or "").strip()
            title_text = f"  ← عنوان: {title}" if title else ""
            entry = QListWidgetItem(
                f"{definition['name']}{title_text}"
                + (f" — {values}" if values else "")
                + f"  [{display_scope}]"
            )
            entry.setData(Qt.UserRole, definition_index)
            entry.setToolTip(mixed_bidi_tooltip(
                f"ویژگی: {definition.get('name', '')}\n"
                f"عنوان نمایشی: {title or '-'}\n"
                f"محدوده: {display_scope}\n"
                f"مقادیر پیشنهادی: {values or '-'}"
            ))
            self.lst_cfg_attributes.addItem(entry)

    def _on_catalog_category_selected(self, category):
        if category:
            self.ed_cfg_category.setText(category)

    def _on_catalog_subcategory_selected(self, current, _previous=None):
        if current:
            self.ed_cfg_subcategory.setText(current.text())

    def _on_catalog_color_selected(self, current, _previous=None):
        if current:
            self.ed_cfg_color.setText(current.text())

    def _on_catalog_service_type_selected(self, current, _previous=None):
        if current:
            self.ed_cfg_service_type.setText(current.text())

    def _add_catalog_service_type(self):
        name = self.ed_cfg_service_type.text().strip()
        if not name:
            return
        values = self._taxonomy_draft.setdefault("service_types", [])
        existing = next(
            (value for value in values
             if normalize_catalog_label(value) == normalize_catalog_label(name)),
            None,
        )
        if existing is not None:
            QMessageBox.information(
                self, "نوع خدمت تکراری",
                f"این نام با «{existing}» یکسان است؛ از همان مورد استفاده کنید."
            )
            return
        values.append(name)
        self.ed_cfg_service_type.clear()
        self._refresh_catalog_management_lists()

    def _rename_catalog_service_type(self):
        selected = self.lst_cfg_service_types.currentItem()
        new_name = self.ed_cfg_service_type.text().strip()
        if not selected or not new_name:
            QMessageBox.information(self, "انتخاب نوع خدمت", "ابتدا یک نوع خدمت را انتخاب کنید.")
            return
        old_name = selected.text()
        if old_name == new_name:
            return
        values = self._taxonomy_draft.setdefault("service_types", [])
        duplicate = next(
            (value for value in values
             if value != old_name
             and normalize_catalog_label(value) == normalize_catalog_label(new_name)),
            None,
        )
        if duplicate is not None:
            QMessageBox.warning(
                self, "نام تکراری",
                f"نوع خدمت «{duplicate}» از قبل وجود دارد."
            )
            return
        values[values.index(old_name)] = new_name

        # Collapse chained renames into one database update.
        source_name = old_name
        for index, (source, target) in enumerate(self._pending_service_type_renames):
            if target == old_name:
                source_name = source
                self._pending_service_type_renames.pop(index)
                break
        self._pending_service_type_renames.append((source_name, new_name))
        self.ed_cfg_service_type.clear()
        self._refresh_catalog_management_lists()

    def _delete_catalog_service_type(self):
        selected = self.lst_cfg_service_types.currentItem()
        if not selected:
            return
        name = selected.text()
        source_names = [name]
        current_name = name
        for old_name, new_name in reversed(self._pending_service_type_renames):
            if current_name == new_name:
                if old_name not in source_names:
                    source_names.append(old_name)
                current_name = old_name
        marks = ",".join("?" for _ in source_names)
        with self.db.get_connection() as conn:
            used = conn.execute(
                f"SELECT COUNT(*) FROM service_catalog WHERE service_type IN ({marks})",
                tuple(source_names),
            ).fetchone()[0]
        if used:
            QMessageBox.warning(
                self, "نوع خدمت در حال استفاده است",
                "این نوع خدمت در تعرفه‌های ثبت‌شده استفاده شده است. برای حفظ سوابق، ابتدا خدمات وابسته را تغییر دهید."
            )
            return
        self._taxonomy_draft["service_types"] = [
            value for value in self._taxonomy_draft.get("service_types", [])
            if value != name
        ]
        self._pending_service_type_renames = [
            (old_name, new_name)
            for old_name, new_name in self._pending_service_type_renames
            if new_name != name
        ]
        self.ed_cfg_service_type.clear()
        self._refresh_catalog_management_lists()

    def _add_catalog_category(self):
        name = self.ed_cfg_category.text().strip()
        if not name:
            return
        categories = self._taxonomy_draft["categories"]
        existing = next(
            (value for value in categories
             if normalize_catalog_label(value) == normalize_catalog_label(name)),
            None,
        )
        if existing is not None:
            QMessageBox.information(
                self, "دسته‌بندی موجود است",
                f"این نام با دسته‌بندی «{existing}» یکسان است."
            )
            return
        categories.append(name)
        self.cb_cfg_category.addItem(name)
        self.cb_cfg_category.setCurrentText(name)
        self.ed_cfg_category.clear()

    def _rename_catalog_category(self):
        old = self.cb_cfg_category.currentText().strip()
        new = self.ed_cfg_category.text().strip()
        if not old or not new or old == new:
            return
        duplicate = next(
            (value for value in self._taxonomy_draft["categories"]
             if value != old
             and normalize_catalog_label(value) == normalize_catalog_label(new)),
            None,
        )
        if duplicate is not None:
            QMessageBox.warning(
                self, "نام تکراری",
                f"دسته‌بندی «{duplicate}» از قبل وجود دارد."
            )
            return
        index = self._taxonomy_draft["categories"].index(old)
        self._taxonomy_draft["categories"][index] = new
        if old in self._taxonomy_draft["subcategories"]:
            self._taxonomy_draft["subcategories"][new] = self._taxonomy_draft["subcategories"].pop(old)
        if old in self._taxonomy_draft["attributes"]:
            self._taxonomy_draft["attributes"][new] = self._taxonomy_draft["attributes"].pop(old)
        self._pending_category_renames.append((old, new))
        self._pending_subcategory_renames = [
            (new if category == old else category, old_sub, new_sub)
            for category, old_sub, new_sub in self._pending_subcategory_renames
        ]
        self._pending_attribute_renames = [
            (new if category == old else category, old_name, new_name, old_scope, new_scope)
            for category, old_name, new_name, old_scope, new_scope
            in self._pending_attribute_renames
        ]
        self.cb_cfg_category.setItemText(self.cb_cfg_category.currentIndex(), new)
        self.ed_cfg_category.clear()
        self._refresh_catalog_management_lists()

    def _delete_catalog_category(self):
        category = self.cb_cfg_category.currentText().strip()
        if not category:
            return
        source_categories = {category}
        current_category = category
        for old_category, new_category in reversed(self._pending_category_renames):
            if current_category == new_category:
                source_categories.add(old_category)
                current_category = old_category
        category_marks = ",".join("?" for _ in source_categories)
        with self.db.get_connection() as conn:
            used = conn.execute(
                f"SELECT COUNT(*) FROM products WHERE category IN ({category_marks})",
                tuple(source_categories),
            ).fetchone()[0]
        if used:
            QMessageBox.warning(
                self, "دسته‌بندی در حال استفاده است",
                "برای حفظ سوابق کالاها، این دسته‌بندی حذف نمی‌شود. در صورت نیاز نام آن را تغییر دهید."
            )
            return
        self._taxonomy_draft["categories"].remove(category)
        self._taxonomy_draft["subcategories"].pop(category, None)
        self._taxonomy_draft["attributes"].pop(category, None)
        self.cb_cfg_category.removeItem(self.cb_cfg_category.currentIndex())
        self._refresh_catalog_management_lists()

    def _add_catalog_subcategory(self):
        category = self.cb_cfg_category.currentText().strip()
        name = self.ed_cfg_subcategory.text().strip()
        if not category or not name:
            return
        values = self._taxonomy_draft["subcategories"].setdefault(category, [])
        self._set_default_subcategory_removed(category, name, removed=False)
        existing = next(
            (value for value in values
             if normalize_catalog_label(value) == normalize_catalog_label(name)),
            None,
        )
        if existing is not None:
            QMessageBox.information(
                self, "زیرمجموعه موجود است",
                f"این نام با زیرمجموعهٔ «{existing}» یکسان است."
            )
        else:
            values.append(name)
        self.ed_cfg_subcategory.clear()
        self._merge_builtin_product_features_into_draft()
        self._refresh_catalog_management_lists()

    def _rename_catalog_subcategory(self):
        category = self.cb_cfg_category.currentText().strip()
        item = self.lst_cfg_subcategories.currentItem()
        new = self.ed_cfg_subcategory.text().strip()
        if not item or not new:
            return
        old = item.text()
        if old == new:
            return
        values = self._taxonomy_draft["subcategories"].setdefault(category, [])
        new_key = normalize_catalog_label(new)
        duplicate = next(
            (value for value in values
             if value != old and normalize_catalog_label(value) == new_key),
            None,
        )
        if duplicate is not None:
            # The target spelling is already represented; merge this alias into it.
            values.remove(old)
            canonical = duplicate
        else:
            values[values.index(old)] = new
            canonical = new
        self._set_default_subcategory_removed(category, old, removed=True)
        self._set_default_subcategory_removed(category, canonical, removed=False)
        self._pending_subcategory_renames.append((category, old, canonical))
        self._pending_attribute_renames = [
            (
                pending_category,
                old_name,
                new_name,
                canonical if normalize_catalog_label(old_scope) == normalize_catalog_label(old) else old_scope,
                canonical if normalize_catalog_label(new_scope) == normalize_catalog_label(old) else new_scope,
            )
            for pending_category, old_name, new_name, old_scope, new_scope
            in self._pending_attribute_renames
        ]
        for definition in self._taxonomy_draft["attributes"].get(category, []):
            if normalize_catalog_label(definition.get("subcategory") or "") == normalize_catalog_label(old):
                definition["subcategory"] = canonical
        self.ed_cfg_subcategory.clear()
        self._merge_builtin_product_features_into_draft()
        self._refresh_catalog_management_lists()

    def _delete_catalog_subcategory(self):
        category = self.cb_cfg_category.currentText().strip()
        item = self.lst_cfg_subcategories.currentItem()
        if not item:
            return
        name = item.text()
        source_categories = {category}
        current_category = category
        for old_category, new_category in reversed(self._pending_category_renames):
            if current_category == new_category:
                source_categories.add(old_category)
                current_category = old_category

        source_subcategories = {name}
        current_subcategory = name
        for pending_category, old_subcategory, new_subcategory in reversed(
            self._pending_subcategory_renames
        ):
            if pending_category in source_categories and current_subcategory == new_subcategory:
                source_subcategories.add(old_subcategory)
                current_subcategory = old_subcategory

        predicates = []
        parameters = []
        for source_category in source_categories:
            for source_subcategory in source_subcategories:
                predicates.append("(category=? AND sub_category=?)")
                parameters.extend((source_category, source_subcategory))
        with self.db.get_connection() as conn:
            used = conn.execute(
                "SELECT COUNT(*) FROM products WHERE " + " OR ".join(predicates),
                tuple(parameters),
            ).fetchone()[0]
        if used:
            QMessageBox.warning(
                self, "زیرمجموعه در حال استفاده است",
                "برای حفظ سوابق کالاها، این زیرمجموعه حذف نمی‌شود. ابتدا کالاهای مرتبط را اصلاح کنید."
            )
            return
        linked_attributes = [
            definition for definition in self._taxonomy_draft["attributes"].get(category, [])
            if normalize_catalog_label(definition.get("subcategory") or "")
                == normalize_catalog_label(name)
        ]
        if linked_attributes:
            QMessageBox.warning(
                self, "زیرمجموعه دارای ویژگی است",
                "ابتدا ویژگی‌های فنی متصل به این زیرمجموعه را حذف یا به زیرمجموعهٔ دیگری منتقل کنید."
            )
            return
        values = self._taxonomy_draft["subcategories"].get(category, [])
        if name in values:
            values.remove(name)
        self._set_default_subcategory_removed(category, name, removed=True)
        self._refresh_catalog_management_lists()

    def _add_catalog_attribute(self):
        category = self.cb_cfg_category.currentText().strip()
        name = self.ed_cfg_attribute_name.text().strip()
        if not category or not name:
            QMessageBox.warning(self, "نام ویژگی لازم است", "نام مشخصهٔ فنی را وارد کنید.")
            return
        definitions = self._taxonomy_draft["attributes"].setdefault(category, [])
        selected_scope = self.cb_cfg_attribute_subcategory.currentData() or ""
        if any(
            normalize_catalog_label(item.get("name")) == normalize_catalog_label(name)
            and normalize_catalog_label(item.get("subcategory") or "")
                == normalize_catalog_label(selected_scope)
            for item in definitions
        ):
            QMessageBox.warning(
                self, "ویژگی تکراری",
                "این مشخصه قبلاً برای همین زیرمجموعه ثبت شده است."
            )
            return
        values = self.attr_values_widget.get_values()
        definitions.append({
            "name": name,
            "label": self.ed_cfg_attribute_label.text().strip(),
            "values": list(dict.fromkeys(values)),
            "subcategory": selected_scope,
        })
        self.ed_cfg_attribute_name.clear()
        self.ed_cfg_attribute_label.clear()
        self.attr_values_widget.clear()
        self._refresh_catalog_management_lists()

    def _on_catalog_attribute_selected(self, current, _previous=None):
        if not current:
            return
        category = self.cb_cfg_category.currentText().strip()
        definition_index = current.data(Qt.UserRole)
        definitions = self._taxonomy_draft["attributes"].get(category, [])
        definition = (
            definitions[definition_index]
            if isinstance(definition_index, int) and 0 <= definition_index < len(definitions)
            else None
        )
        if definition:
            self.ed_cfg_attribute_name.setText(definition["name"])
            self.ed_cfg_attribute_label.setText(definition.get("label", ""))
            self.attr_values_widget.set_values(definition.get("values", []))
            # Selecting a feature populates its editor without changing the active filter.

    def _update_catalog_attribute(self):
        category = self.cb_cfg_category.currentText().strip()
        selected = self.lst_cfg_attributes.currentItem()
        if not selected:
            QMessageBox.information(
                self, "انتخاب ویژگی", "ابتدا ویژگی موردنظر را از فهرست انتخاب کنید."
            )
            return

        definition_index = selected.data(Qt.UserRole)
        definitions = self._taxonomy_draft["attributes"].setdefault(category, [])
        if not isinstance(definition_index, int) or not 0 <= definition_index < len(definitions):
            return

        current = definitions[definition_index]
        old_name = str(current.get("name") or "").strip()
        old_scope = str(current.get("subcategory") or "").strip()
        new_name = self.ed_cfg_attribute_name.text().strip() or old_name
        new_scope = self.cb_cfg_attribute_subcategory.currentData() or old_scope
        if not new_name:
            QMessageBox.warning(self, "نام ویژگی لازم است", "نام ویژگی را وارد کنید.")
            return

        new_key = normalize_catalog_label(new_name)
        new_scope_key = normalize_catalog_label(new_scope)
        duplicate_indexes = [
            index for index, item in enumerate(definitions)
            if index != definition_index
            and normalize_catalog_label(item.get("name")) == new_key
            and normalize_catalog_label(item.get("subcategory") or "") == new_scope_key
        ]

        widget_values = self.attr_values_widget.get_values()
        merged_values = list(widget_values)
        for index in duplicate_indexes:
            duplicate = definitions[index]
            duplicate_name = str(duplicate.get("name") or "").strip()
            duplicate_scope = str(duplicate.get("subcategory") or "").strip()
            merged_values.extend(duplicate.get("values") or [])
            if duplicate_name and duplicate_name != new_name:
                self._pending_attribute_renames.append(
                    (category, duplicate_name, new_name, duplicate_scope, new_scope)
                )

        # Remove aliases from the draft so the configuration itself, not just
        # the rendered form, contains one canonical feature definition.
        for index in sorted(duplicate_indexes, reverse=True):
            definitions.pop(index)
            if index < definition_index:
                definition_index -= 1
        current = definitions[definition_index]

        new_values = list(dict.fromkeys(
            str(value).strip() for value in merged_values if str(value).strip()
        ))

        if old_name != new_name or old_scope != new_scope:
            self._pending_attribute_renames.append(
                (category, old_name, new_name, old_scope, new_scope)
            )
        current["name"] = new_name
        current["label"] = self.ed_cfg_attribute_label.text().strip()
        current.pop("display_name", None)
        current["values"] = new_values
        current["subcategory"] = new_scope
        self._refresh_catalog_management_lists()

    def _delete_catalog_attribute(self):
        category = self.cb_cfg_category.currentText().strip()
        item = self.lst_cfg_attributes.currentItem()
        if not item:
            return
        definition_index = item.data(Qt.UserRole)
        definitions = self._taxonomy_draft["attributes"].get(category, [])
        if isinstance(definition_index, int) and 0 <= definition_index < len(definitions):
            removed = definitions.pop(definition_index)
            removed_name = removed.get("name", "")
            self._pending_attribute_renames = [
                pending for pending in self._pending_attribute_renames
                if not (pending[0] == category and pending[2] == removed_name)
            ]
        self._refresh_catalog_management_lists()

    def _add_catalog_color(self):
        color = self.ed_cfg_color.text().strip()
        if not color:
            return
        existing = next(
            (value for value in self._taxonomy_draft["colors"]
             if normalize_catalog_label(value) == normalize_catalog_label(color)),
            None,
        )
        if existing is not None:
            QMessageBox.information(
                self, "رنگ تکراری",
                f"رنگ «{existing}» از قبل در فهرست وجود دارد."
            )
            return
        self._taxonomy_draft["colors"].append(color)
        self.ed_cfg_color.clear()
        self._refresh_catalog_management_lists()

    def _rename_catalog_color(self):
        item = self.lst_cfg_colors.currentItem()
        new_name = self.ed_cfg_color.text().strip()
        if not item or not new_name:
            return
        old_name = item.text()
        if new_name == old_name:
            return
        duplicate = next(
            (value for value in self._taxonomy_draft["colors"]
             if value != old_name
             and normalize_catalog_label(value) == normalize_catalog_label(new_name)),
            None,
        )
        if duplicate is not None:
            QMessageBox.warning(
                self, "نام تکراری",
                f"رنگ «{duplicate}» از قبل وجود دارد."
            )
            return
        index = self._taxonomy_draft["colors"].index(old_name)
        self._taxonomy_draft["colors"][index] = new_name
        self._pending_color_renames.append((old_name, new_name))
        self.ed_cfg_color.clear()
        self._refresh_catalog_management_lists()

    def _delete_catalog_color(self):
        item = self.lst_cfg_colors.currentItem()
        if item:
            color = item.text()
            color_key = normalize_catalog_label(color)
            self._taxonomy_draft["colors"] = [
                value for value in self._taxonomy_draft["colors"]
                if normalize_catalog_label(value) != color_key
            ]
            self._refresh_catalog_management_lists()

    def _refresh_catalog_draft_ui(self):
        """Refresh Settings draft UI controls strictly from in-memory draft without mutating live forms."""
        if not hasattr(self, "_taxonomy_draft"):
            return
        self.cb_cfg_category.blockSignals(True)
        self.cb_cfg_category.clear()
        self.cb_cfg_category.addItems(self._taxonomy_draft.get("categories", []))
        self.cb_cfg_category.blockSignals(False)
        if self.cb_cfg_category.count():
            self.cb_cfg_category.setCurrentIndex(0)
        self._load_subcategory_caption(self.cb_cfg_category.currentText())
        if hasattr(self, "ed_color_field_caption") and hasattr(self, "ed_color_btn_caption"):
            draft_cc = getattr(self, "_color_captions_draft", None)
            if isinstance(draft_cc, tuple) and len(draft_cc) == 2:
                self.ed_color_field_caption.setText(str(draft_cc[0]))
                self.ed_color_btn_caption.setText(str(draft_cc[1]))
        self._refresh_catalog_management_lists()

    def _clear_product_taxonomy(self):
        """Action 1 (REQ-3): Clear all product taxonomy lists from in-memory draft (services untouched)."""
        if not _ask_yes_no(
            self,
            "تأیید پاک کردن فهرست‌های کالا",
            "آیا مطمئن هستید که می‌خواهید تمام دسته‌بندی‌ها، زیرمجموعه‌ها، مشخصات فنی و رنگ‌های کالا را از پیش‌نویس پاک کنید؟\n"
            "این تغییر فقط در پیش‌نویس تنظیمات اعمال می‌شود و تا زمان کلیک روی «ذخیره تنظیمات» در پایگاه داده ذخیره نخواهد شد."
        ):
            return
        self._taxonomy_draft["categories"] = []
        self._taxonomy_draft["subcategories"] = {}
        self._taxonomy_draft["attributes"] = {}
        self._taxonomy_draft["colors"] = []
        self._subcategory_labels_draft = {}
        self._color_captions_draft = ("رنگ‌ها:", "انتخاب رنگ")
        self._refresh_catalog_draft_ui()

    def _import_product_taxonomy(self, import_path=None):
        """Action 2 (REQ-3): Scoped manual JSON import for product taxonomy only (services untouched)."""
        if not import_path and not self._require_license_write_allowed():
            return
        if not import_path and not self._require_license_feature("taxonomy_import_export"):
            return
        if import_path:
            path = import_path
        else:
            path, _ = QFileDialog.getOpenFileName(
                self,
                "انتخاب فایل ساختار کالا (JSON)",
                "",
                "JSON Files (*.json);;All Files (*.*)",
            )
        if not path:
            return
        try:
            with open(path, "r", encoding="utf-8") as f:
                data = json.load(f)
            if not isinstance(data, dict):
                raise ValueError("محتوای فایل JSON باید یک شیء (Object) معتبر باشد.")

            categories = data.get("categories", [])
            subcategories = data.get("subcategories", {})
            attributes = data.get("attributes", {})
            colors = data.get("colors", [])

            if not isinstance(categories, list) or not isinstance(subcategories, dict) or not isinstance(attributes, dict):
                raise ValueError("قالب فایل ساختار کالا معتبر نیست (باید شامل categories، subcategories و attributes باشد).")

            self._taxonomy_draft["categories"] = list(categories)
            self._taxonomy_draft["subcategories"] = {k: list(v) for k, v in subcategories.items() if isinstance(v, list)}
            self._taxonomy_draft["attributes"] = copy.deepcopy(attributes)
            if isinstance(colors, list):
                self._taxonomy_draft["colors"] = list(colors)
            c_ft = str(data.get("color_field_title") or "").strip()
            c_bt = str(data.get("color_button_text") or "").strip()
            if c_ft or c_bt:
                cur_ft = self.ed_color_field_caption.text().strip() if hasattr(self, "ed_color_field_caption") else "رنگ‌ها:"
                cur_bt = self.ed_color_btn_caption.text().strip() if hasattr(self, "ed_color_btn_caption") else "انتخاب رنگ"
                self._color_captions_draft = (c_ft or cur_ft or "رنگ‌ها:", c_bt or cur_bt or "انتخاب رنگ")
            sub_lbls = data.get("subcategory_field_labels")
            if isinstance(sub_lbls, dict):
                self._subcategory_labels_draft = {str(k): str(v) for k, v in sub_lbls.items() if str(k).strip() and str(v).strip()}

            self._taxonomy_draft = self._merge_default_catalog_subcategories(self._taxonomy_draft)
            self._taxonomy_draft = self._enforce_other_subcategory_attribute_contract(self._taxonomy_draft)

            self._refresh_catalog_draft_ui()
            if not import_path:
                QMessageBox.information(
                    self,
                    "بارگذاری ساختار کالا",
                    "ساختار کالاها با موفقیت در پیش‌نویس بارگذاری شد.\nبرای اعمال نهایی، روی «ذخیره تنظیمات» کلیک کنید."
                )
        except Exception as e:
            if not import_path:
                QMessageBox.critical(self, "خطا در بارگذاری فایل ساختار", f"فایل انتخاب‌شده نامعتبر است یا قابل خواندن نیست:\n{e}")
            else:
                raise

    def _clear_service_taxonomy(self):
        """Action 1 (REQ-3): Clear all service types from in-memory draft (products untouched)."""
        if not _ask_yes_no(
            self,
            "تأیید پاک کردن فهرست انواع خدمت",
            "آیا مطمئن هستید که می‌خواهید تمام انواع خدمت را از پیش‌نویس پاک کنید؟\n"
            "این تغییر فقط در پیش‌نویس تنظیمات اعمال می‌شود و تا زمان کلیک روی «ذخیره تنظیمات» در پایگاه داده ذخیره نخواهد شد."
        ):
            return
        self._taxonomy_draft["service_types"] = []
        self._refresh_catalog_draft_ui()

    def _import_service_taxonomy(self, import_path=None):
        """Action 2 (REQ-3): Scoped manual JSON import for service types only (products untouched)."""
        if not import_path and not self._require_license_write_allowed():
            return
        if not import_path and not self._require_license_feature("taxonomy_import_export"):
            return
        if import_path:
            path = import_path
        else:
            path, _ = QFileDialog.getOpenFileName(
                self,
                "انتخاب فایل ساختار خدمات (JSON)",
                "",
                "JSON Files (*.json);;All Files (*.*)",
            )
        if not path:
            return
        try:
            with open(path, "r", encoding="utf-8") as f:
                data = json.load(f)
            if not isinstance(data, dict):
                raise ValueError("محتوای فایل JSON باید یک شیء (Object) معتبر باشد.")

            service_types = data.get("service_types")
            if service_types is None:
                service_types = data.get("نوع خدمت", [])
            if not isinstance(service_types, list):
                raise ValueError("قالب بخش خدمات معتبر نیست (باید آرایه‌ای از نام انواع خدمت باشد).")

            self._taxonomy_draft["service_types"] = [str(st).strip() for st in service_types if str(st).strip()]
            self._refresh_catalog_draft_ui()
            if not import_path:
                QMessageBox.information(
                    self,
                    "بارگذاری انواع خدمت",
                    "فهرست انواع خدمت با موفقیت در پیش‌نویس بارگذاری شد.\nبرای اعمال نهایی، روی «ذخیره تنظیمات» کلیک کنید."
                )
        except Exception as e:
            if not import_path:
                QMessageBox.critical(self, "خطا در بارگذاری فایل خدمات", f"فایل انتخاب‌شده نامعتبر است یا قابل خواندن نیست:\n{e}")
            else:
                raise

    def _export_product_taxonomy_section(self, export_path=None):
        """REQ-1: Scoped JSON export for product taxonomy only (categories, subcategories, attributes, colors)."""
        if not export_path and not self._require_license_feature("taxonomy_import_export"):
            return None
        if export_path:
            path = export_path
        else:
            path, _ = QFileDialog.getSaveFileName(
                self,
                "ذخیره ساختار کالا در فایل JSON",
                "product_taxonomy.json",
                "JSON Files (*.json);;All Files (*.*)",
            )
        if not path:
            return None
        try:
            payload = {
                "categories": list(self._taxonomy_draft.get("categories") or []),
                "subcategories": copy.deepcopy(self._taxonomy_draft.get("subcategories") or {}),
                "attributes": copy.deepcopy(self._taxonomy_draft.get("attributes") or {}),
                "colors": list(self._taxonomy_draft.get("colors") or []),
            }
            c_ft = self.ed_color_field_caption.text().strip() if hasattr(self, "ed_color_field_caption") else (self.db.get_setting("color_field_title", "") or "")
            c_bt = self.ed_color_btn_caption.text().strip() if hasattr(self, "ed_color_btn_caption") else (self.db.get_setting("color_button_text", "") or "")
            if c_ft:
                payload["color_field_title"] = c_ft
            if c_bt:
                payload["color_button_text"] = c_bt
            sub_lbls = getattr(self, "_subcategory_labels_draft", None)
            if not isinstance(sub_lbls, dict):
                try:
                    sub_lbls = json.loads(self.db.get_setting("subcategory_field_labels", "{}") or "{}")
                except Exception:
                    sub_lbls = {}
            if isinstance(sub_lbls, dict) and sub_lbls:
                payload["subcategory_field_labels"] = sub_lbls
            with open(path, "w", encoding="utf-8") as f:
                json.dump(payload, f, ensure_ascii=False, indent=2)
            if not export_path:
                QMessageBox.information(
                    self,
                    "خروجی ساختار کالا",
                    f"فایل ساختار کالا با موفقیت ذخیره شد:\n{path}"
                )
            return path
        except Exception as e:
            if not export_path:
                QMessageBox.critical(self, "خطا در ذخیره فایل", f"ذخیره فایل با خطا مواجه شد:\n{e}")
                return None
            else:
                raise

    def _export_service_taxonomy_section(self, export_path=None):
        """REQ-1: Scoped JSON export for service types only (service_types)."""
        if not export_path and not self._require_license_feature("taxonomy_import_export"):
            return None
        if export_path:
            path = export_path
        else:
            path, _ = QFileDialog.getSaveFileName(
                self,
                "ذخیره انواع خدمت در فایل JSON",
                "service_taxonomy.json",
                "JSON Files (*.json);;All Files (*.*)",
            )
        if not path:
            return None
        try:
            payload = {
                "service_types": list(self._taxonomy_draft.get("service_types") or []),
            }
            with open(path, "w", encoding="utf-8") as f:
                json.dump(payload, f, ensure_ascii=False, indent=2)
            if not export_path:
                QMessageBox.information(
                    self,
                    "خروجی انواع خدمت",
                    f"فایل انواع خدمت با موفقیت ذخیره شد:\n{path}"
                )
            return path
        except Exception as e:
            if not export_path:
                QMessageBox.critical(self, "خطا در ذخیره فایل", f"ذخیره فایل با خطا مواجه شد:\n{e}")
                return None
            else:
                raise

    def _export_comprehensive_taxonomy(self, export_path=None):
        """REQ-1: Comprehensive JSON export of products and services matching default_taxonomy.json schema."""
        if not export_path and not self._require_license_feature("taxonomy_import_export"):
            return None
        if export_path:
            path = export_path
        else:
            path, _ = QFileDialog.getSaveFileName(
                self,
                "ذخیره فهرست جامع ساختار کالا و خدمات در فایل JSON",
                "default_taxonomy.json",
                "JSON Files (*.json);;All Files (*.*)",
            )
        if not path:
            return None
        try:
            payload = {
                "categories": list(self._taxonomy_draft.get("categories") or []),
                "subcategories": copy.deepcopy(self._taxonomy_draft.get("subcategories") or {}),
                "attributes": copy.deepcopy(self._taxonomy_draft.get("attributes") or {}),
                "colors": list(self._taxonomy_draft.get("colors") or []),
                "service_types": list(self._taxonomy_draft.get("service_types") or []),
            }
            c_ft = self.ed_color_field_caption.text().strip() if hasattr(self, "ed_color_field_caption") else (self.db.get_setting("color_field_title", "") or "")
            c_bt = self.ed_color_btn_caption.text().strip() if hasattr(self, "ed_color_btn_caption") else (self.db.get_setting("color_button_text", "") or "")
            if c_ft:
                payload["color_field_title"] = c_ft
            if c_bt:
                payload["color_button_text"] = c_bt
            sub_lbls = getattr(self, "_subcategory_labels_draft", None)
            if not isinstance(sub_lbls, dict):
                try:
                    sub_lbls = json.loads(self.db.get_setting("subcategory_field_labels", "{}") or "{}")
                except Exception:
                    sub_lbls = {}
            if isinstance(sub_lbls, dict) and sub_lbls:
                payload["subcategory_field_labels"] = sub_lbls
            with open(path, "w", encoding="utf-8") as f:
                json.dump(payload, f, ensure_ascii=False, indent=2)
            if not export_path:
                QMessageBox.information(
                    self,
                    "خروجی جامع ساختار",
                    f"فایل جامع ساختار کالا و خدمات با موفقیت ذخیره شد:\n{path}"
                )
            return path
        except Exception as e:
            if not export_path:
                QMessageBox.critical(self, "خطا در ذخیره فایل", f"ذخیره فایل با خطا مواجه شد:\n{e}")
                return None
            else:
                raise

    def _on_save_settings_clicked(self):
        return self._save_general_settings()

    def _on_cancel_settings_clicked(self):
        return self._rollback_settings()

    def _apply_product_catalog_config(self):
        self.catalog_config = self._effective_product_catalog_config()
        categories = list(self.catalog_config.get("categories") or [])
        categories = list(dict.fromkeys(categories))
        colors = self.catalog_config.get("colors") or []
        current_category = self.cb_prod_cat.currentText() if hasattr(self, "cb_prod_cat") else ""
        if hasattr(self, "cb_prod_cat"):
            self.cb_prod_cat.blockSignals(True)
            self.cb_prod_cat.clear()
            self.cb_prod_cat.addItems(categories)
            if current_category:
                self.cb_prod_cat.setCurrentText(current_category)
            self.cb_prod_cat.blockSignals(False)
        if hasattr(self, "btn_batch_colors"):
            selected_colors = self._checked_colors(self.btn_batch_colors)
            self._populate_color_checklist(self.btn_batch_colors, colors, selected_colors)
        c_field_title = self.db.get_setting("color_field_title", "") or ""
        c_btn_text = self.db.get_setting("color_button_text", "") or ""
        c_field_title = str(c_field_title).strip()
        c_btn_text = str(c_btn_text).strip()
        if c_field_title:
            lbl_text = c_field_title if c_field_title.endswith((":", "：")) else f"{c_field_title}:"
            for attr in ("lbl_batch_colors", "lbl_sale_colors", "lbl_pf_colors"):
                if hasattr(self, attr):
                    getattr(self, attr).setText(lbl_text)
        for btn_attr in ("btn_batch_colors", "btn_sale_colors", "btn_pf_colors"):
            if hasattr(self, btn_attr):
                getattr(self, btn_attr).set_button_title(c_btn_text or "انتخاب رنگ")
        if hasattr(self, "cb_rep_cat"):
            current_report_category = self.cb_rep_cat.currentText()
            self.cb_rep_cat.blockSignals(True)
            self.cb_rep_cat.clear()
            self.cb_rep_cat.addItem("همه دسته‌ها")
            self.cb_rep_cat.addItems(categories)
            report_index = self.cb_rep_cat.findText(current_report_category)
            self.cb_rep_cat.setCurrentIndex(report_index if report_index >= 0 else 0)
            self.cb_rep_cat.blockSignals(False)
        if hasattr(self, "specs_widget"):
            self._configure_product_specs(self.cb_prod_cat.currentText())
        if hasattr(self, "cb_srv_type"):
            current_type = self.cb_srv_type.currentText()
            self.cb_srv_type.blockSignals(True)
            self.cb_srv_type.clear()
            self.cb_srv_type.addItems(
                self.catalog_config.get("service_types") or []
            )
            if current_type and self.cb_srv_type.findText(current_type) >= 0:
                self.cb_srv_type.setCurrentText(current_type)
            self.cb_srv_type.blockSignals(False)

    def _effective_product_catalog_config(self):
        """Return the configured catalogue plus active subcategories."""
        stored = self.db.get_product_catalog_config()
        return self._merge_default_catalog_subcategories(stored)

    def _save_color_captions_draft(self):
        field_title = self.ed_color_field_caption.text().strip() if hasattr(self, "ed_color_field_caption") else ""
        btn_text = self.ed_color_btn_caption.text().strip() if hasattr(self, "ed_color_btn_caption") else ""
        self._color_captions_draft = (field_title or "رنگ‌ها:", btn_text or "انتخاب رنگ")
        if getattr(self, "_catalog_settings_state", None) is not None:
            self._catalog_settings_state.capture_from_window(self)
        QMessageBox.information(
            self,
            "ثبت موقت",
            "عناوین رنگ در پیش‌نویس ثبت شد. برای اعمال دائمی دکمه «ذخیره تنظیمات» را بزنید.",
        )

    def _load_subcategory_caption(self, category):
        draft = getattr(self, "_subcategory_labels_draft", None)
        if isinstance(draft, dict):
            labels = draft
        else:
            raw = self.db.get_setting("subcategory_field_labels", "{}")
            try:
                labels = json.loads(raw or "{}")
            except (TypeError, ValueError, json.JSONDecodeError):
                labels = {}
        self.ed_subcategory_caption.setText(
            str(labels.get(category, "زیرمجموعه"))
            if isinstance(labels, dict) else "زیرمجموعه"
        )

    def _save_subcategory_caption(self, show_warning=True):
        category = self.cb_cfg_category.currentText().strip()
        caption = self.ed_subcategory_caption.text().strip()
        if not category or not caption:
            if show_warning:
                QMessageBox.warning(self, "عنوان فیلد", "دسته‌بندی و عنوان فیلد را وارد کنید.")
            return False
        labels = getattr(self, "_subcategory_labels_draft", None)
        if not isinstance(labels, dict):
            raw = self.db.get_setting("subcategory_field_labels", "{}")
            try:
                labels = json.loads(raw or "{}")
            except (TypeError, ValueError, json.JSONDecodeError):
                labels = {}
            if not isinstance(labels, dict):
                labels = {}
        labels[category] = caption
        self._subcategory_labels_draft = dict(labels)
        if getattr(self, "_catalog_settings_state", None) is not None:
            self._catalog_settings_state.capture_from_window(self)
        return True

    def _configure_product_specs(self, category):
        if not hasattr(self, "specs_widget"):
            return
        category = (category or "").strip()
        previous_category = str(
            getattr(self.specs_widget, "current_category", "") or ""
        ).strip()
        previous_subcategory = (
            self.specs_widget.get_sub_category()
            if self.specs_widget.cb_sub is not None else ""
        )
        # The widget invokes this callback after category-specific built-in controls
        # have been rebuilt; a parent currentIndexChanged slot can run too early.
        self.specs_widget.set_custom_field_callback(
            self._apply_custom_specs_for_subcategory
        )
        self.specs_widget.set_category(category)
        if isinstance(getattr(self, "_subcategory_labels_draft", None), dict):
            custom_labels = self._subcategory_labels_draft
        else:
            raw_labels = self.db.get_setting("subcategory_field_labels", "{}")
            try:
                custom_labels = json.loads(raw_labels or "{}")
            except (TypeError, ValueError, json.JSONDecodeError):
                custom_labels = {}
        custom_caption = (
            custom_labels.get(category, "زیرمجموعه")
            if isinstance(custom_labels, dict) else "زیرمجموعه"
        )
        self.specs_widget.set_subcategory_label(custom_caption)
        if hasattr(self, "catalog_config"):
            subcategories = self.catalog_config.get("subcategories", {}).get(category)
            self.specs_widget.apply_custom_catalog(subcategories, [])

            combo = self.specs_widget.cb_sub
            is_other_category = (normalize_catalog_label(category) == normalize_catalog_label("سایر موارد"))
            if combo is not None:
                combo.setEditable(is_other_category)
                if is_other_category:
                    combo.setToolTip("زیرمجموعه را انتخاب کنید یا نام دلخواه را تایپ کنید")
                else:
                    combo.setToolTip("زیرمجموعه را از فهرست انتخاب کنید")
                if combo.count():
                    target_index = -1
                    if (
                        normalize_catalog_label(previous_category)
                        == normalize_catalog_label(category)
                        and normalize_catalog_label(previous_subcategory)
                    ):
                        previous_key = normalize_catalog_label(previous_subcategory)
                        target_index = next(
                            (
                                index for index in range(combo.count())
                                if normalize_catalog_label(combo.itemText(index)) == previous_key
                            ),
                            -1,
                        )
                    if target_index < 0:
                        target_index = 0
                    if combo.currentIndex() != target_index:
                        combo.setCurrentIndex(target_index)

            self._apply_custom_specs_for_subcategory()

    def _apply_custom_specs_for_subcategory(self, *_):
        if not hasattr(self, "specs_widget") or self.specs_widget.cb_sub is None:
            return
        category = (self.cb_prod_cat.currentText() or "").strip()
        # SearchableComboBox normalizes Latin text to uppercase when reading its
        # Python-level currentText(). Match scopes case-insensitively so stored labels
        # such as "Graphic Card" remain compatible with the visible "GRAPHIC CARD".
        subcategory = QComboBox.currentText(self.specs_widget.cb_sub).strip()
        definitions = self.catalog_config.get("attributes", {}).get(category, [])
        is_other_category = (normalize_catalog_label(category) == normalize_catalog_label("سایر موارد"))
        is_other_subcategory = (
            normalize_catalog_label(subcategory) == normalize_catalog_label("سایر موارد")
            or "سایر موارد" in subcategory
            or "(other)" in subcategory.lower()
        )
        is_other = is_other_category or is_other_subcategory
        if is_other:
            for k in list(self.specs_widget.fields.keys()):
                if normalize_catalog_label(k) != normalize_catalog_label("مشخصات"):
                    w = self.specs_widget.fields.pop(k, None)
                    if w:
                        try:
                            row, _ = self.specs_widget.form_layout.getWidgetPosition(w)
                            if row >= 0:
                                self.specs_widget.form_layout.removeRow(row)
                        except Exception:
                            pass
                        try:
                            if hasattr(self.specs_widget, "sub_layout") and self.specs_widget.sub_layout:
                                row, _ = self.specs_widget.sub_layout.getWidgetPosition(w)
                                if row >= 0:
                                    self.specs_widget.sub_layout.removeRow(row)
                        except Exception:
                            pass
            applicable = [{"name": "مشخصات", "display_name": "Specifications", "values": []}]
        else:
            applicable = [
                item for item in definitions
                if not str(item.get("subcategory") or "").strip()
                or str(item.get("subcategory") or "").strip().casefold() == subcategory.casefold()
                or normalize_catalog_label(item.get("subcategory") or "") == normalize_catalog_label(subcategory)
            ]
            # Ensure universal "مشخصات" is always strictly the very last field
            specs_item = next((item for item in applicable if normalize_catalog_label(item.get("name") or "") == normalize_catalog_label("مشخصات")), None)
            applicable = [item for item in applicable if normalize_catalog_label(item.get("name") or "") != normalize_catalog_label("مشخصات")]
            if specs_item is not None:
                applicable.append(specs_item)
            else:
                applicable.append({"name": "مشخصات", "display_name": "Specifications", "values": []})
        self.specs_widget.apply_custom_catalog(None, applicable)

    def _refresh_multi_db_combo(self):
        self._refresh_recent_database_list()

    def _refresh_recent_database_list(self):
        self.lst_recent_databases.clear()
        recents = self.db.cfg.get("recent_databases", [])
        active_path = os.path.abspath(self.db.db_path)
        ordered = []
        seen_norm = set()
        for path in [active_path] + list(recents):
            if not path:
                continue
            abs_p = os.path.abspath(path)
            norm_p = os.path.normcase(abs_p)
            if norm_p not in seen_norm and os.path.isfile(abs_p):
                seen_norm.add(norm_p)
                ordered.append(abs_p)
        self.db.cfg["recent_databases"] = ordered

        for database_path in ordered:
            row_item = QListWidgetItem()
            row_widget = QWidget()
            row_widget.setObjectName("databaseRecentRow")
            row_widget.setAttribute(Qt.WA_StyledBackground, True)
            row_widget.setAttribute(Qt.WA_Hover, True)
            row_widget.setMouseTracking(True)
            row_layout = QHBoxLayout(row_widget)
            row_widget.setMinimumHeight(48)
            row_layout.setContentsMargins(8, 7, 8, 7)
            row_layout.setSpacing(10)

            is_active = os.path.normcase(database_path) == os.path.normcase(active_path)
            database_label = QLabel(os.path.basename(database_path))
            database_label.setToolTip(database_path)
            database_label.setMinimumWidth(100)
            database_label.setMinimumHeight(32)
            database_label.setAlignment(Qt.AlignLeft | Qt.AlignVCenter)
            database_label.setLayoutDirection(Qt.LeftToRight)
            database_label.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Preferred)
            if is_active:
                database_label.setStyleSheet("font-weight: bold; color: #059669;")

            if is_active:
                active_badge = QLabel("فعال / متصل")
                active_badge.setObjectName("databaseActiveBadge")
                active_badge.setAlignment(Qt.AlignCenter)
                active_badge.setFixedSize(96, 32)
                active_badge.setStyleSheet(
                    "QLabel { color: #047857; background: rgba(16,185,129,0.12); "
                    "border: 1px solid #10b981; border-radius: 6px; "
                    "padding: 4px 8px; font-size: 11px; font-weight: bold; }"
                )
                row_layout.addWidget(active_badge)
            else:
                btn_connect = QPushButton("اتصال")
                btn_connect.setMinimumSize(84, 32)
                btn_connect.setSizePolicy(QSizePolicy.Fixed, QSizePolicy.Fixed)
                btn_connect.clicked.connect(
                    lambda checked=False, target=database_path: self._switch_to_database_path(target)
                )
                row_layout.addWidget(btn_connect)

            btn_remove = QToolButton()
            btn_remove.setText("×")
            btn_remove.setToolTip("حذف مسیر از فهرست؛ فایل پایگاه داده پاک نمی‌شود")
            btn_remove.setFixedSize(32, 32)
            btn_remove.setEnabled(not is_active)
            btn_remove.setStyleSheet(
                "QToolButton { color: #dc2626; font-size: 16px; font-weight: bold; "
                "padding: 0px; margin: 0px; border: 1px solid #cbd5e1; "
                "border-radius: 5px; background: palette(base); }"
                "QToolButton:hover { background: rgba(220,38,38,0.12); border-color: #dc2626; }"
            )
            btn_remove.clicked.connect(
                lambda checked=False, target=database_path: self._remove_recent_database(target)
            )

            row_layout.addWidget(database_label, 1)
            row_layout.addWidget(btn_remove, 0, Qt.AlignVCenter)
            row_item.setSizeHint(row_widget.sizeHint().expandedTo(
                row_widget.minimumSizeHint()
            ))
            self.lst_recent_databases.addItem(row_item)
            self.lst_recent_databases.setItemWidget(row_item, row_widget)

        save_app_config(self.db.cfg)

    def _remove_recent_database(self, database_path):
        active = os.path.normcase(os.path.abspath(self.db.db_path))
        target = os.path.normcase(os.path.abspath(database_path))
        if target == active:
            QMessageBox.information(
                self, "پایگاه دادهٔ فعال",
                "پایگاه دادهٔ فعال را نمی‌توان از فهرست حذف کرد."
            )
            return
        self.db.cfg["recent_databases"] = [
            path for path in self.db.cfg.get("recent_databases", [])
            if os.path.normcase(os.path.abspath(path)) != target
            and os.path.isfile(path)
        ]
        dbs = self.db.cfg.get("databases", {})
        if target in dbs:
            dbs.pop(target, None)
        SecureCredentialStore.purge_database_credential(database_path)
        save_app_config(self.db.cfg)
        self._refresh_recent_database_list()


    def _switch_to_database_path(self, target_path: str, *, create_if_missing=False):
        if not target_path:
            return
        target_path = os.path.abspath(os.path.expanduser(target_path))
        if self.db and os.path.normcase(os.path.abspath(self.db.db_path)) == os.path.normcase(target_path):
            return

        if os.path.isfile(target_path):
            if not _is_valid_sqlite_database_file(target_path):
                QMessageBox.warning(
                    self, "پایگاه داده نامعتبر",
                    "فایل انتخاب‌شده یک پایگاه دادهٔ سالم SQLite نیست."
                )
                return
            if create_if_missing:
                QMessageBox.warning(
                    self, "فایل از قبل وجود دارد",
                    "برای ایجاد پایگاه دادهٔ جدید، مسیر دیگری انتخاب کنید یا از گزینهٔ اتصال استفاده کنید."
                )
                return
        elif not create_if_missing:
            QMessageBox.warning(
                self, "فایل پیدا نشد",
                "فایل پایگاه دادهٔ انتخاب‌شده پیدا نشد؛ این مسیر از فهرست به‌صورت فایل جدید ساخته نمی‌شود."
            )
            return

        old_db = self.db
        previous_employee = self.active_employee

        try:
            os.makedirs(os.path.dirname(target_path) or ".", exist_ok=True)
            if create_if_missing:
                new_db = create_and_initialize_database(target_path)
            else:
                probe_db = DatabaseManager(target_path)
                pwd = None
                if probe_db.is_password_protected() and not probe_db.can_auto_unlock_locally():
                    unlocked = False
                    for _ in range(3):
                        p, ok = _prompt_database_password(self, "رمز عبور این پایگاه داده را وارد کنید:")
                        if not ok:
                            break
                        if probe_db.verify_database_password(p):
                            pwd = p
                            unlocked = True
                            break
                        else:
                            QMessageBox.warning(self, "رمز نادرست", "رمز عبور واردشده برای پایگاه داده صحیح نیست.")
                    if not unlocked:
                        probe_db.close()
                        return
                probe_db.close()
                new_db = DatabaseManager(target_path, password=pwd)

            selected_employee, accepted = _resolve_startup_employee(new_db, self)
            if not accepted:
                try:
                    new_db.close()
                except Exception:
                    pass
                self.active_employee = previous_employee
                self._refresh_multi_db_combo()
                self._restart_backup_timer()
                return

            if old_db:
                try:
                    old_db.sync_database()
                    old_db.close()
                except Exception:
                    pass

            new_db.cfg["db_path"] = target_path
            new_db.cfg["backup_dir"] = os.path.dirname(target_path) or "."
            recents = [
                os.path.abspath(path) for path in new_db.cfg.get("recent_databases", [])
                if path and os.path.normcase(os.path.abspath(path)) != os.path.normcase(target_path)
                and os.path.isfile(path)
            ]
            new_db.cfg["recent_databases"] = [target_path] + recents
            save_app_config(new_db.cfg)
            self.db = new_db
            self._staged_db_password_action = None
            self._staged_db_startup_prompt = None
        except Exception as exc:
            QMessageBox.critical(self, "خطا در اتصال", f"اتصال به پایگاه داده انجام نشد.\n{exc}")
            self._refresh_multi_db_combo()
            return

        for pop_dlg in list(getattr(self, "_cart_popups", {}).values()):
            try:
                if _qt_is_valid(pop_dlg):
                    pop_dlg.close()
            except RuntimeError:
                pass
        for cart_attr in ("_batch_cart_items", "_sale_cart_items", "_pf_cart_items", "_srv_cart_items"):
            if hasattr(self, cart_attr):
                setattr(self, cart_attr, [])
        for sel_attr in (
            "selected_product_id",
            "selected_batch_id",
            "selected_sale_id",
            "selected_proforma_id",
            "selected_srv_rec_id",
            "selected_upgrade_id",
            "selected_supplier_id",
            "selected_customer_id",
        ):
            if hasattr(self, sel_attr):
                setattr(self, sel_attr, None)

        self.active_employee = selected_employee
        shop_name = (self.db.get_setting("shop_name", "فروشگاه من") or "فروشگاه من").strip()
        if shop_name and shop_name != "فروشگاه من":
            try:
                self.db.cfg["last_store_name"] = shop_name
                save_app_config(self.db.cfg)
            except Exception:
                pass
        self.setWindowTitle(_window_title(shop_name))
        if hasattr(self, "lbl_store_name"):
            self.lbl_store_name.setText(bidi_isolate_text(f"دقیق | {shop_name}"))
            self.lbl_store_name.setToolTip(f"نام فروشگاه: {shop_name}")

        self.catalog_config = self._effective_product_catalog_config()
        self._apply_product_catalog_config()
        if hasattr(self, "_apply_employee_permissions"):
            self._apply_employee_permissions(select_first_unlocked=True)
        if hasattr(self, "_update_active_user_badge"):
            self._update_active_user_badge()
        if hasattr(self, "_sync_all_default_operators"):
            self._sync_all_default_operators()
        if hasattr(self, "_sync_date_widgets_calendar"):
            self._sync_date_widgets_calendar()
        if hasattr(self, "_refresh_db_password_status"):
            self._refresh_db_password_status()
        self._refresh_multi_db_combo()
        self._restart_backup_timer()
        self.refresh_all_data()
        self._load_general_settings_form()
        if create_if_missing:
            QMessageBox.information(
                self, "ایجاد پایگاه داده",
                f"پایگاه دادهٔ جدید با موفقیت ایجاد و متصل شد:\n{target_path}"
            )
        else:
            QMessageBox.information(
                self, "تغییر پایگاه داده",
                f"برنامه به پایگاه دادهٔ زیر متصل شد:\n{target_path}"
            )

    def _create_and_connect_new_db(self):
        if not self._require_license_feature("multi_database"):
            return
        if not self._require_license_write_allowed():
            return
        base_dir = os.path.dirname(os.path.abspath(self.db.db_path)) if self.db and self.db.db_path else None
        default_path = resolve_new_database_filename(base_dir)
        new_path, _ = QFileDialog.getSaveFileName(
            self, "ایجاد فایل پایگاه دادهٔ جدید", default_path,
            "پایگاه داده SQLite (*.db)"
        )
        if new_path:
            self._switch_to_database_path(new_path, create_if_missing=True)

    def _connect_existing_db(self):
        if not self._require_license_feature("multi_database"):
            return
        if not self._require_license_write_allowed():
            return
        ext_path, _ = QFileDialog.getOpenFileName(
            self, "انتخاب فایل پایگاه دادهٔ موجود", "",
            "پایگاه داده SQLite (*.db *.sqlite *.sqlite3)"
        )
        if ext_path:
            self._switch_to_database_path(ext_path)

    def _confirm_password_policy_change(self, enabled):
        """Ask for explicit confirmation at the moment password enforcement is enabled."""
        if not enabled or bool(self.db.cfg.get("require_login_password", False)):
            return
        with self.db.get_connection() as conn:
            user_count = conn.execute(
                "SELECT COUNT(*) FROM employees"
            ).fetchone()[0]
            missing_passwords = conn.execute(
                """SELECT name FROM employees
                   WHERE is_active=1 AND (password IS NULL OR TRIM(password)='')
                   ORDER BY updated_at DESC, id DESC"""
            ).fetchall()
            active_user_count = conn.execute(
                "SELECT COUNT(*) FROM employees WHERE is_active=1"
            ).fetchone()[0]
        if user_count == 0:
            QMessageBox.information(
                self, "کاربری ثبت نشده",
                "برای فعال‌کردن اجبار ورود با رمز عبور، ابتدا حداقل یک کاربر در بخش «مدیریت کاربران» ثبت کنید."
            )
            self.chk_req_pass.blockSignals(True)
            self.chk_req_pass.setChecked(False)
            self.chk_req_pass.blockSignals(False)
            return
        if active_user_count == 0:
            impact_text = (
                "در حال حاضر کاربر فعالی وجود ندارد. این الزام برای کاربران فعال‌شده در آینده اعمال خواهد شد."
            )
        elif missing_passwords:
            names = "\n".join(f"• {row['name']}" for row in missing_passwords)
            impact_text = (
                "کارکنان زیر رمز عبور ندارند و پس از فعال‌سازی این قابلیت تا زمان تعریف رمز "
                "نمی‌توانند وارد برنامه شوند:\n\n"
                f"{names}"
            )
        else:
            impact_text = (
                "تمام کارکنان فعال در حال حاضر رمز عبور دارند و با فعال‌سازی این گزینه "
                "ورود همهٔ آن‌ها با رمز عبور انجام خواهد شد."
            )
        message = (
            f"{impact_text}\n\n"
            "آیا از فعال‌کردن اجبار ورود با رمز عبور اطمینان دارید؟"
        )
        if not _ask_yes_no(self, "تأیید اجبار ورود با رمز عبور", message):
            self.chk_req_pass.blockSignals(True)
            self.chk_req_pass.setChecked(False)
            self.chk_req_pass.blockSignals(False)

    def _save_general_settings(self):
        if not self._require_license_write_allowed():
            return
        effective_password_policy = self.chk_req_pass.isChecked()

        # Check calendar/time format change
        current_stored_cal = self.db.get_setting("calendar_format", "jalali") or "jalali"
        current_stored_time = self.db.get_setting("time_format", "24h") or "24h"
        current_stored_tz = self.db.get_setting("timezone", datetime_format.DEFAULT_TIMEZONE) or datetime_format.DEFAULT_TIMEZONE
        target_cal = self.cb_calendar_format.currentData() if hasattr(self, "cb_calendar_format") else current_stored_cal
        target_time = self.cb_time_format.currentData() if hasattr(self, "cb_time_format") else current_stored_time
        target_tz = self.cb_timezone.currentData() if hasattr(self, "cb_timezone") else current_stored_tz

        cal_time_changed = (
            target_cal != current_stored_cal
            or target_time != current_stored_time
            or target_tz != current_stored_tz
        )

        if cal_time_changed:
            if not self._require_license_feature("custom_calendar_formats"):
                return
            dlg = DatetimeMigrationChoiceDialog(
                from_cal=current_stored_cal,
                to_cal=target_cal,
                from_time=current_stored_time,
                to_time=target_time,
                from_tz=current_stored_tz,
                to_tz=target_tz,
                parent=self,
            )
            dlg.exec()
            if dlg.choice == DatetimeMigrationChoiceDialog.CANCEL:
                return
            # Display preference change only: canonical UTC Gregorian records are never rewritten.

        try:
            # Apply taxonomy edits and persist the new configuration atomically.
            # Existing product rows are renamed only after the explicit Save action.
            with self.db.get_connection() as conn:
                for old_category, new_category in self._pending_category_renames:
                    conn.execute(
                        "UPDATE products SET category=? WHERE category=?",
                        (new_category, old_category),
                    )

                # Match subcategory aliases by normalized Persian spelling so
                # existing rows with/without ZWNJ are moved to one canonical label.
                for category, old_subcategory, new_subcategory in self._pending_subcategory_renames:
                    rows = conn.execute(
                        "SELECT id, sub_category FROM products WHERE category=?",
                        (category,),
                    ).fetchall()
                    for row in rows:
                        if normalize_catalog_label(row["sub_category"]) == normalize_catalog_label(old_subcategory):
                            conn.execute(
                                "UPDATE products SET sub_category=? WHERE id=?",
                                (new_subcategory, row["id"]),
                            )

                for category, old_name, new_name, old_scope, new_scope in self._pending_attribute_renames:
                    if not old_name or not new_name or old_name == new_name:
                        continue
                    product_rows = conn.execute(
                        "SELECT id, sub_category, specs_json FROM products WHERE category=?",
                        (category,),
                    ).fetchall()
                    old_scope_key = normalize_catalog_label(old_scope)
                    new_scope_key = normalize_catalog_label(new_scope)
                    relevant_scope_keys = {key for key in (old_scope_key, new_scope_key) if key}
                    old_name_key = normalize_catalog_label(old_name)
                    new_name_key = normalize_catalog_label(new_name)
                    for product_row in product_rows:
                        if relevant_scope_keys and normalize_catalog_label(product_row["sub_category"]) not in relevant_scope_keys:
                            continue
                        try:
                            specs = json.loads(product_row["specs_json"] or "{}")
                        except (TypeError, ValueError, json.JSONDecodeError):
                            continue
                        if not isinstance(specs, dict):
                            continue
                        matching_keys = [
                            key for key in specs
                            if normalize_catalog_label(key) == old_name_key
                        ]
                        if not matching_keys and old_name_key == new_name_key:
                            matching_keys = [
                                key for key in specs
                                if normalize_catalog_label(key) == new_name_key
                            ]
                        if not matching_keys:
                            continue
                        values = [specs[key] for key in matching_keys]
                        if new_name in specs and new_name not in matching_keys:
                            values.append(specs[new_name])
                        text_values = list(dict.fromkeys(
                            str(value).strip() for value in values
                            if value is not None and str(value).strip()
                        ))
                        for key in matching_keys:
                            specs.pop(key, None)
                        if text_values:
                            specs[new_name] = " ".join(text_values)
                        conn.execute(
                            "UPDATE products SET specs_json=? WHERE id=?",
                            (json.dumps(specs, ensure_ascii=False), product_row["id"]),
                        )

                # Colour is a batch attribute. Keep each invoice's own colour snapshot,
                # while applying a catalogue rename consistently to existing records.
                if self._pending_color_renames:
                    for table_name in ("batches", "sales"):
                        rows = conn.execute(
                            f"SELECT id, colors_json FROM {table_name}"
                        ).fetchall()
                        for row in rows:
                            try:
                                colors = json.loads(row["colors_json"] or "[]")
                            except (TypeError, ValueError, json.JSONDecodeError):
                                colors = []
                            if not isinstance(colors, list):
                                continue
                            changed = False
                            renamed = []
                            for color in colors:
                                value = str(color).strip()
                                for old_color, new_color in self._pending_color_renames:
                                    if normalize_catalog_label(value) == normalize_catalog_label(old_color):
                                        value = new_color
                                        changed = True
                                        break
                                renamed.append(value)
                            unique_colors = []
                            seen_color_keys = set()
                            for color in renamed:
                                key = normalize_catalog_label(color)
                                if key and key not in seen_color_keys:
                                    unique_colors.append(color)
                                    seen_color_keys.add(key)
                            if changed or unique_colors != colors:
                                conn.execute(
                                    f"UPDATE {table_name} SET colors_json=? WHERE id=?",
                                    (json.dumps(unique_colors, ensure_ascii=False), row["id"]),
                                )

                for old_type, new_type in self._pending_service_type_renames:
                    conn.execute(
                        "UPDATE service_catalog SET service_type=? WHERE service_type=?",
                        (new_type, old_type),
                    )
                self.db.save_product_catalog_config(self._taxonomy_draft, conn=conn)

                shop_name = self.ed_shop_name.text().strip() or "فروشگاه من"
                selected_export_columns = self._get_selected_inventory_export_columns()
                if not selected_export_columns:
                    raise ValueError("برای خروجی موجودی همکار دست‌کم یک ستون را انتخاب کنید.")
                self.db.set_setting("shop_name", shop_name, conn=conn)
                self.db.set_setting(
                    "colleague_inventory_export_columns",
                    json.dumps(selected_export_columns, ensure_ascii=False),
                    conn=conn,
                )
                self.db.set_setting("calendar_format", target_cal, conn=conn)
                self.db.set_setting("time_format", target_time, conn=conn)
                target_lang = self.cb_language.currentData() if hasattr(self, "cb_language") else "fa"
                target_lang = "en" if str(target_lang).lower() == "en" else "fa"
                self.db.set_setting("language", target_lang, conn=conn)
                self.db.set_setting("timezone", target_tz, conn=conn)
                ntp_en = bool(self.chk_ntp_enabled.isChecked()) if hasattr(self, "chk_ntp_enabled") else True
                if hasattr(self, "cb_ntp_server"):
                    nd = self.cb_ntp_server.currentData()
                    ntp_srv = str(nd) if isinstance(nd, str) else self.cb_ntp_server.currentText().strip()
                else:
                    ntp_srv = ""
                self.db.set_setting("ntp_enabled", "1" if ntp_en else "0", conn=conn)
                self.db.set_setting("ntp_server", ntp_srv, conn=conn)
                if hasattr(self, "ed_subcategory_caption") and self.cb_cfg_category.currentText().strip():
                    sub_cap_val = self.ed_subcategory_caption.text().strip()
                    if sub_cap_val:
                        cur_sub_draft = getattr(self, "_subcategory_labels_draft", None)
                        if not isinstance(cur_sub_draft, dict):
                            try:
                                cur_sub_draft = json.loads(self.db.get_setting("subcategory_field_labels", "{}") or "{}")
                            except Exception:
                                cur_sub_draft = {}
                        if isinstance(cur_sub_draft, dict):
                            cur_sub_draft[self.cb_cfg_category.currentText().strip()] = sub_cap_val
                            self._subcategory_labels_draft = cur_sub_draft
                if isinstance(getattr(self, "_subcategory_labels_draft", None), dict):
                    self.db.set_setting(
                        "subcategory_field_labels",
                        json.dumps(self._subcategory_labels_draft, ensure_ascii=False),
                        conn=conn,
                    )
                if hasattr(self, "ed_color_field_caption") and hasattr(self, "ed_color_btn_caption"):
                    c_ft_val = self.ed_color_field_caption.text().strip()
                    c_bt_val = self.ed_color_btn_caption.text().strip()
                    if c_ft_val or c_bt_val:
                        self._color_captions_draft = (c_ft_val or "رنگ‌ها:", c_bt_val or "انتخاب رنگ")
                draft_cc = getattr(self, "_color_captions_draft", None)
                if isinstance(draft_cc, tuple) and len(draft_cc) == 2:
                    self.db.set_setting("color_field_title", draft_cc[0], conn=conn)
                    self.db.set_setting("color_button_text", draft_cc[1], conn=conn)
                for old_lvl, new_lvl in (getattr(self, "_pending_access_level_emp_renames", None) or []):
                    conn.execute(
                        "UPDATE employees SET permissions=? WHERE permissions=?",
                        (new_lvl, old_lvl),
                    )
                conn.commit()
            if isinstance(getattr(self, "_access_levels_draft", None), list):
                self._persist_access_levels(self._access_levels_draft, commit=True)
            self._pending_access_level_emp_renames = []
            self._subcategory_labels_draft = None
            self._color_captions_draft = None
            self._save_report_export_config_internal()
            self._commit_report_export_settings()

            self.db.cfg["default_profit_pct"] = self.sp_set_profit.value()
            if hasattr(self, "sp_default_min_inventory"):
                self.db.cfg["default_min_inventory"] = self.sp_default_min_inventory.value()
            self.db.cfg["zero_append_count"] = int(self.cb_zero_count.currentData())
            self.db.cfg["default_window_maximized"] = self.cb_win_mode.currentData() == "1"
            self.db.cfg["require_login_password"] = effective_password_policy
            self.db.cfg["last_store_name"] = shop_name
            self.db.cfg["calendar_type"] = target_cal
            self.db.cfg["time_format"] = target_time
            self.db.cfg["language"] = target_lang
            self.db.cfg["timezone"] = target_tz
            self.db.cfg["ntp_enabled"] = ntp_en
            self.db.cfg["ntp_server"] = ntp_srv
            self.db.cfg["app_version"] = APP_VERSION
            self.db.set_db_config("auto_backup_enabled", self.chk_auto_bk.isChecked(), persist=False)
            self.db.set_db_config("auto_backup_interval_min", self.sp_bk_interval.value(), persist=False)
            self.db.set_db_config("auto_backup_retention_count", self.sp_bk_retention.value(), persist=False)
            if hasattr(self, "ed_auto_bk_dir") and self.ed_auto_bk_dir.text().strip():
                try:
                    self.db.set_automatic_backup_directory(self.ed_auto_bk_dir.text().strip(), persist=False)
                except Exception as bke:
                    QMessageBox.warning(self, "خطای پوشه پشتیبان‌گیری", str(bke))
            else:
                self.db.cfg["backup_dir"] = os.path.dirname(os.path.abspath(self.db.db_path)) or "."

            if self._staged_db_password_action:
                action = self._staged_db_password_action.get("action")
                busy_dlg = None
                try:
                    if hasattr(self, "btn_save_settings"):
                        self.btn_save_settings.setEnabled(False)
                    if hasattr(self, "btn_cancel_settings"):
                        self.btn_cancel_settings.setEnabled(False)
                    QApplication.setOverrideCursor(Qt.WaitCursor)
                    busy_dlg = QDialog(self)
                    busy_dlg.setWindowTitle("اعمال تنظیمات امنیتی")
                    busy_dlg.setWindowModality(Qt.WindowModal)
                    busy_dlg.setLayoutDirection(Qt.RightToLeft)
                    busy_dlg.setFixedSize(380, 110)
                    busy_l = QVBoxLayout(busy_dlg)
                    busy_l.setContentsMargins(16, 16, 16, 16)
                    busy_l.setSpacing(10)
                    lbl_busy = QLabel("لطفاً چند لحظه صبر کنید...\nدر حال اعمال رمز عبور و ذخیره تنظیمات...")
                    lbl_busy.setAlignment(Qt.AlignCenter)
                    lbl_busy.setStyleSheet("font-size: 10pt; font-weight: bold; color: #0284c7;")
                    busy_l.addWidget(lbl_busy)
                    apply_dialog_theme(busy_dlg, parent=self)
                    busy_dlg.show()
                    QApplication.processEvents()

                    if action == "set":
                        req = self._staged_db_startup_prompt if self._staged_db_startup_prompt is not None else self._staged_db_password_action.get("req_startup", True)
                        self.db.set_database_password(self._staged_db_password_action["new_pwd"], require_startup_prompt=bool(req))
                    elif action == "change":
                        self.db.change_database_password(
                            self._staged_db_password_action["old_pwd"],
                            self._staged_db_password_action["new_pwd"],
                        )
                        if self._staged_db_startup_prompt is not None:
                            self.db.set_startup_password_prompt_required(self._staged_db_startup_prompt)
                    elif action == "remove":
                        self.db.remove_database_password(self._staged_db_password_action["pwd"])
                    self._staged_db_password_action = None
                finally:
                    if busy_dlg:
                        busy_dlg.close()
                    QApplication.restoreOverrideCursor()
                    if hasattr(self, "btn_save_settings"):
                        self.btn_save_settings.setEnabled(True)
                    if hasattr(self, "btn_cancel_settings"):
                        self.btn_cancel_settings.setEnabled(True)
            elif self._staged_db_startup_prompt is not None and self.db.is_password_protected():
                self.db.set_startup_password_prompt_required(self._staged_db_startup_prompt)
            self._staged_db_startup_prompt = None

            self.db._merge_disk_databases_into_cfg()
            save_app_config(self.db.cfg)
        except Exception as exc:
            QMessageBox.critical(self, "خطا در ذخیره تنظیمات", str(exc))
            return

        self.setWindowTitle(_window_title(shop_name))
        if hasattr(self, "lbl_store_name"):
            self.lbl_store_name.setText(bidi_isolate_text(f"دقیق | {shop_name}"))
            self.lbl_store_name.setToolTip(f"نام فروشگاه: {shop_name}")

        set_active_language(target_lang)
        apply_language_to_widget_tree(self, target_lang)
        app_inst = QApplication.instance()
        if app_inst is not None:
            app_inst.setLayoutDirection(Qt.LeftToRight if target_lang == "en" else Qt.RightToLeft)
        self._apply_product_catalog_config()
        self._sync_date_widgets_calendar()
        self._update_clock()
        self.refresh_all_data()
        if hasattr(self, "_on_rep_preset_changed"):
            self._on_rep_preset_changed()
        if self._pending_category_renames or self._pending_subcategory_renames:
            self._clear_batch_form()
            self._clear_sale_form()
            self._clear_upgrade_form()
        self._refresh_multi_db_combo()
        self._restart_backup_timer()
        self._refresh_visual_layout()
        self._load_general_settings_form()
        self._settings_snapshot = SettingsSnapshot(self)
        if hasattr(self, "_catalog_settings_state") and self._catalog_settings_state is not None:
            self._catalog_settings_state.capture_from_window(self)
        QMessageBox.information(
            self, "ذخیره تنظیمات", "تنظیمات با موفقیت ذخیره شدند."
        )

    def _open_db_folder(self):
        folder = os.path.dirname(os.path.abspath(self.db.db_path))
        if sys.platform == "win32":
            os.startfile(folder)
        else:
            subprocess.Popen(["xdg-open", folder])

    def _do_manual_backup(self):
        if not self._require_license_feature("manual_backup_restore"):
            return
        path, _ = QFileDialog.getSaveFileName(
            self,
            "ذخیره فایل پشتیبان",
            f"Backup_{self.get_today_date_str().replace('/', '')}.db",
            "پایگاه داده SQLite (*.db)",
        )
        if not path:
            return
        try:
            saved_path = self.db.create_backup(target_file=path)
            self.lbl_last_backup.setText(
                f"آخرین پشتیبان‌گیری: {self.db.cfg.get('last_backup_time')}"
            )
            QMessageBox.information(
                self, "پشتیبان‌گیری", f"نسخه پشتیبان به‌صورت امن ذخیره شد:\n{saved_path}"
            )
        except Exception as exc:
            QMessageBox.critical(self, "خطا در پشتیبان‌گیری", str(exc))


    def _do_restore_backup(self):
        if not self._require_license_feature("manual_backup_restore"):
            return
        if not self._require_license_write_allowed():
            return
        path, _ = QFileDialog.getOpenFileName(
            self, "انتخاب فایل پشتیبان", "", "پایگاه داده SQLite (*.db)"
        )
        if path:
            if (
                _ask_yes_no(
                    self,
                    "تأیید بازیابی",
                    "آیا از بازیابی اطلاعات مطمئن هستید؟ (از پایگاه دادهٔ فعلی به‌صورت خودکار نسخهٔ پشتیبان تهیه می‌شود)",
                )
                is True
            ):
                self.db.restore_backup(path)
                self.refresh_all_data()
                QMessageBox.information(
                    self, "بازیابی موفق", "اطلاعات با موفقیت بازیابی شدند."
                )

    # =========================================================================
    # متدهای بازخوانی و پر کردن امن جداول (رفع کامل باگ بند ۱۱)
    # =========================================================================
    def refresh_all_data(self):
        self._refresh_combos()
        self._refresh_products_table()
        self._refresh_batches_table()
        self._refresh_sales_table()
        self._refresh_proformas_table()
        self._refresh_upgrades_table()
        self._refresh_services_table()
        self._refresh_suppliers_table()
        self._refresh_customers_table()
        self._refresh_employees_table()
        self._refresh_dashboard()
        self._sync_reports_tab_combo()
        self._update_report_live()
        self._refresh_charts_view()
        self._apply_employee_permissions()
        if self._tables_auto_fit:
            self._reapply_auto_table_widths()

    def _refresh_combos(self):
        with self.db.get_connection() as conn:
            prods = conn.execute(
                """SELECT id, code, name, category, sub_category, brand, model, specs_json, description,
                      reorder_point, default_profit_pct, is_active, created_at, updated_at FROM products WHERE is_active=1 ORDER BY updated_at DESC, id DESC"""
            ).fetchall()
            emps = conn.execute(
                "SELECT id, name, role, phone, is_active, permissions, password, created_at, updated_at FROM employees WHERE is_active=1 ORDER BY updated_at DESC, id DESC"
            ).fetchall()
            visible_employee_ids = self._visible_employee_ids()
            if visible_employee_ids is not None:
                emps = [
                    employee for employee in emps
                    if int(employee["id"]) in visible_employee_ids
                ]
                if visible_employee_ids:
                    allowed_ids = tuple(sorted(visible_employee_ids))
                    marks = ",".join("?" for _ in allowed_ids)
                    sups = conn.execute(
                        f"""SELECT DISTINCT s.id, s.name, s.phone, s.address, s.notes, s.created_at, s.updated_at
                            FROM suppliers s JOIN batches b ON b.supplier_id=s.id
                            WHERE b.buyer_employee_id IN ({marks})
                            ORDER BY s.updated_at DESC, s.id DESC""",
                        allowed_ids,
                    ).fetchall()
                else:
                    sups = []
            else:
                sups = conn.execute(
                    "SELECT id, name, phone, address, notes, created_at, updated_at "
                    "FROM suppliers ORDER BY updated_at DESC, id DESC"
                ).fetchall()
            srvs = conn.execute(
                """SELECT id, code, service_type, name, default_fee, default_side_cost, description,
                      is_active, created_at, updated_at FROM service_catalog WHERE is_active=1 ORDER BY updated_at DESC, id DESC"""
            ).fetchall()
            batches = conn.execute(
                """
                SELECT b.id, b.batch_code, b.product_id, b.supplier_id, b.buyer_employee_id,
                       b.invoice_number, b.purchase_date, b.initial_qty, b.sold_qty, b.returned_qty,
                       b.remaining_qty, b.unit_purchase_price, b.extra_cost_total, b.upgrade_cost_unit,
                       b.unit_cost_price, b.suggested_sell_price, b.profit_pct, b.paid_amount,
                       b.settlement_status, b.serial_numbers, b.colors_json, b.initial_specs,
                       b.final_specs, b.supplier_name_snapshot, b.notes, b.created_at, b.updated_at,
                       p.code AS p_code, p.category, p.sub_category, p.brand, p.model
                FROM batches b
                JOIN products p ON b.product_id=p.id
                ORDER BY b.updated_at DESC, b.id DESC
            """
            ).fetchall()
            if visible_employee_ids is not None:
                batches = [
                    batch for batch in batches
                    if batch["buyer_employee_id"] is not None
                    and int(batch["buyer_employee_id"]) in visible_employee_ids
                ]
            # Keep products with historical sales selectable for invoice editing.
            sale_product_ids = {row["product_id"] for row in batches}

        # بند ۳: قرار دادن دسته‌بندی و زیرگروه در متن آیتم‌های کمبوباکس کالا برای جست‌وجوی مستقیم (مثلاً تایپ «کیبورد»)
        self.cb_batch_prod.blockSignals(True)
        self.cb_sale_prod.blockSignals(True)
        self.cb_batch_prod.clear()
        self.cb_sale_prod.clear()
        self.cb_sale_prod.addItem("همه کالاها", {"_all_products": True})
        self.cb_sale_prod.setItemSearchText(0, "همه کالاها همه محصولات تمام کالاها")
        for product_row in prods:
            product = dict(product_row)
            try:
                specs = json.loads(product.get("specs_json") or "{}")
            except (TypeError, ValueError, json.JSONDecodeError):
                specs = {}
            if not isinstance(specs, dict):
                specs = {}
            specs_short = self._format_specs_for_display(specs, product.get("category"))
            product_description = str(product.get("description") or "")
            visible_label = bidi_isolate_text(self._format_product_picker_label(product))
            product_hover = (
                f"کد کالا: {product.get('code') or '-'}\n"
                f"دسته‌بندی اصلی: {product.get('category') or '-'}\n"
                f"زیرمجموعه: {product.get('sub_category') or '-'}\n"
                f"برند: {product.get('brand') or '-'}\n"
                f"مدل: {product.get('model') or '-'}\n"
                f"مشخصات نهایی:\n{self._format_specs_for_tooltip(specs, product.get('category')) or '-'}\n"
                f"توضیحات: {product_description or '-'}"
            )
            batch_index = self.cb_batch_prod.count()
            self.cb_batch_prod.addItem(visible_label, product)
            self.cb_batch_prod.setItemExactCode(batch_index, str(product.get("code") or ""))
            self.cb_batch_prod.setItemSearchText(
                batch_index,
                f"{product['category']} {product['sub_category']} {product['code']} "
                f"{product['brand']} {product['model']} {specs_short} {product_description}",
            )
            self.cb_batch_prod.setItemData(
                batch_index, bidi_isolate_text(product_hover), Qt.ToolTipRole
            )

            if int(product["id"]) in sale_product_ids:
                sale_label = bidi_isolate_text(self._format_product_picker_label(product))
                sale_index = self.cb_sale_prod.count()
                self.cb_sale_prod.addItem(sale_label, product)
                self.cb_sale_prod.setItemExactCode(sale_index, str(product.get("code") or ""))
                self.cb_sale_prod.setItemSearchText(
                    sale_index,
                    f"{product['category']} {product['sub_category']} {product['code']} "
                    f"{product['brand']} {product['model']} {specs_short} {product_description}",
                )
                self.cb_sale_prod.setItemData(
                    sale_index, bidi_isolate_text(product_hover), Qt.ToolTipRole
                )
        self.cb_batch_prod.blockSignals(False)
        self.cb_sale_prod.blockSignals(False)
        if self.cb_batch_prod.count():
            self.cb_batch_prod.setCurrentIndex(0)
            self._on_batch_prod_changed()
        self.cb_sale_prod.setCurrentIndex(0)
        self._on_sale_prod_changed()

        for cb in (
            self.cb_batch_buyer,
            self.cb_sale_seller,
            self.cb_upg_tech,
            self.cb_srv_seller,
        ):
            cb.clear()
            for e in emps:
                cb.addItem(e["name"], e["id"])
            self._select_default_operator(cb)

        self.cb_rep_emp.blockSignals(True)
        self.cb_rep_emp.clear()
        self.cb_rep_emp.addItem("همه کارکنان", None)
        for e in emps:
            self.cb_rep_emp.addItem(e["name"], e["id"])
        self.cb_rep_emp.blockSignals(False)

        self.cb_batch_supplier.clear()
        for supplier_row in sups:
            supplier = dict(supplier_row)
            index = self.cb_batch_supplier.count()
            self.cb_batch_supplier.addItem(supplier["name"], supplier["id"])
            supplier_details = " | ".join(
                value for value in (
                    supplier.get("phone") or "",
                    supplier.get("address") or "",
                    supplier.get("notes") or "",
                ) if value
            )
            self.cb_batch_supplier.setItemData(
                index,
                f"{supplier['name']}\n{supplier_details}".strip(),
                Qt.ToolTipRole,
            )

        self.cb_srv_select.blockSignals(True)
        self.cb_srv_select.clear()
        for service_row in srvs:
            service = dict(service_row)
            label = (
                f"{service['name']} | {service['service_type']} | "
                f"{service['default_fee']:,} تومان"
            )
            index = self.cb_srv_select.count()
            self.cb_srv_select.addItem(bidi_isolate_text(label), service)
            self.cb_srv_select.setItemExactCode(index, str(service.get("code") or ""))
            self.cb_srv_select.setItemSearchText(
                index,
                f"{service['code']} {service['name']} {service['service_type']} "
                f"{service.get('description') or ''}",
            )
            self.cb_srv_select.setItemData(
                index,
                f"{label}\nکد خدمت: {service['code']}\nشرح: {service.get('description') or '-'}",
                Qt.ToolTipRole,
            )
        self.cb_srv_select.blockSignals(False)
        if srvs:
            self._on_srv_catalog_picked()

        self.cb_upg_target.clear()
        self.cb_upg_part.clear()
        for batch_row in batches:
            batch = dict(batch_row)
            product_title = self._format_product_picker_label(batch)
            label = (
                f"{batch['batch_code']} | {product_title} | "
                f"موجودی: {batch['remaining_qty']}"
            )
            searchable = (
                f"{label} {batch.get('initial_specs') or ''} "
                f"{batch.get('final_specs') or ''} {batch.get('serial_numbers') or ''}"
            ).strip()
            final_specs_dict, _tokens = self._parse_batch_specifications(
                batch.get("final_specs") or batch.get("initial_specs") or ""
            )
            final_specs_text = self._format_specs_for_display(
                final_specs_dict, batch.get("category")
            )
            tooltip = (
                f"کد محموله: {batch['batch_code']}\n"
                f"کد کالا: {batch.get('p_code') or '-'}\n"
                f"دسته‌بندی اصلی: {batch.get('category') or '-'}\n"
                f"زیرمجموعه: {batch.get('sub_category') or '-'}\n"
                f"برند: {batch.get('brand') or '-'}\n"
                f"مدل: {batch.get('model') or '-'}\n"
                f"موجودی: {batch['remaining_qty']}\n"
                f"قیمت پیشنهادی: {int(batch['suggested_sell_price']):,} تومان\n"
                f"مشخصات نهایی:\n{self._format_specs_for_tooltip(final_specs_dict, batch.get('category')) or final_specs_text or '-'}\n"
                f"شماره سریال: {batch.get('serial_numbers') or '-'}"
            )
            for combo in (self.cb_upg_target, self.cb_upg_part):
                item_index = combo.count()
                combo.addItem(bidi_isolate_text(label), batch["id"])
                combo.setItemSearchText(item_index, searchable)
                combo.setItemData(item_index, bidi_isolate_text(tooltip), Qt.ToolTipRole)
        self._on_upg_target_changed()

        if not self.selected_product_id and not self.ed_prod_code.text().strip():
            self.ed_prod_code.setPlaceholderText(self.db.generate_next_code("products", "code", "SKU-", 1001))
        if not self.selected_batch_id and not self.ed_batch_code.text().strip():
            self.ed_batch_code.setPlaceholderText(self.db.generate_next_code("batches", "purchase_invoice_code", "PINV-", 1001))
        if not self.selected_sale_id and not self.ed_sale_inv.text().strip():
            self.ed_sale_inv.setPlaceholderText(self.db.generate_next_code("sales", "invoice_number", "INV-", 1001))
        if not self.selected_srv_cat_id and not self.ed_srv_code.text().strip():
            self.ed_srv_code.setPlaceholderText(self.db.generate_next_code("service_catalog", "code", "SVC-", 1001))
        if not self.selected_srv_rec_id and hasattr(self, "ed_srv_inv") and not self.ed_srv_inv.text().strip():
            self.ed_srv_inv.setPlaceholderText(self.db.generate_next_code("service_records", "invoice_number", "SINV-", 1001))
        if hasattr(self, "ed_pf_num") and not getattr(self, "selected_proforma_id", None) and not self.ed_pf_num.text().strip():
            self.ed_pf_num.setPlaceholderText(self.db.generate_next_code("proforma_invoices", "proforma_number", "PI-", 1001))

        if hasattr(self, "cb_sup_ledger_filter"):
            kept_sid = self.cb_sup_ledger_filter.currentData()
            self.cb_sup_ledger_filter.blockSignals(True)
            self.cb_sup_ledger_filter.clear()
            self.cb_sup_ledger_filter.addItem("همه", None)
            for idx_s, srow in enumerate(sups, start=1):
                sdict = dict(srow)
                self.cb_sup_ledger_filter.addItem(sdict["name"], sdict["id"])
                self.cb_sup_ledger_filter.setItemSearchText(idx_s, f"{sdict['name']} {sdict.get('phone') or ''}")
            sel_s_idx = self.cb_sup_ledger_filter.findData(kept_sid) if kept_sid is not None else 0
            self.cb_sup_ledger_filter.setCurrentIndex(sel_s_idx if sel_s_idx >= 0 else 0)
            self.cb_sup_ledger_filter.blockSignals(False)

        if hasattr(self, "cb_pf_prod"):
            self.cb_pf_prod.blockSignals(True)
            self.cb_pf_prod.clear()
            self.cb_pf_prod.addItem("همه کالاها", {"_all_products": True})
            for idx_p in range(1, self.cb_sale_prod.count()):
                self.cb_pf_prod.addItem(self.cb_sale_prod.itemText(idx_p), self.cb_sale_prod.itemData(idx_p))
                _tip = self.cb_sale_prod.itemData(idx_p, Qt.ToolTipRole)
                if _tip:
                    self.cb_pf_prod.setItemData(idx_p, _tip, Qt.ToolTipRole)
                _stxt = self.cb_sale_prod.itemSearchText(idx_p) if hasattr(self.cb_sale_prod, "itemSearchText") else ""
                if _stxt and hasattr(self.cb_pf_prod, "setItemSearchText"):
                    self.cb_pf_prod.setItemSearchText(idx_p, _stxt)
                _ex = self.cb_sale_prod.itemExactCode(idx_p) if hasattr(self.cb_sale_prod, "itemExactCode") else ""
                if _ex and hasattr(self.cb_pf_prod, "setItemExactCode"):
                    self.cb_pf_prod.setItemExactCode(idx_p, _ex)
            self.cb_pf_prod.blockSignals(False)
            self._on_pf_prod_changed(select_first=False)
        if hasattr(self, "cb_pf_seller"):
            self.cb_pf_seller.clear()
            for e in emps:
                self.cb_pf_seller.addItem(e["name"], e["id"])
            self._select_default_operator(self.cb_pf_seller)

        if hasattr(self, "cb_sale_customer"):
            kept_txt = self.ed_sale_customer.text() if hasattr(self, "ed_sale_customer") else ""
            kept_pf_txt = self.ed_pf_customer.text() if hasattr(self, "ed_pf_customer") else ""
            kept_srv_txt = self.ed_srv_cust.text() if hasattr(self, "ed_srv_cust") else ""
            self.cb_sale_customer.blockSignals(True)
            self.cb_sale_customer.clear()
            if hasattr(self, "cb_pf_customer"):
                self.cb_pf_customer.blockSignals(True)
                self.cb_pf_customer.clear()
            if hasattr(self, "cb_srv_customer"):
                self.cb_srv_customer.blockSignals(True)
                self.cb_srv_customer.clear()
            with self.db.get_connection() as conn:
                custs = conn.execute("SELECT id, name, phone FROM customers ORDER BY updated_at DESC, id DESC").fetchall()
            for idx_c, crow in enumerate(custs):
                cdict = dict(crow)
                lbl = f"{cdict['name']} ({cdict['phone']})" if cdict.get("phone") else cdict["name"]
                self.cb_sale_customer.addItem(bidi_isolate_text(lbl), cdict)
                self.cb_sale_customer.setItemSearchText(idx_c, f"{cdict['name']} {cdict.get('phone') or ''}")
                if hasattr(self, "cb_pf_customer"):
                    self.cb_pf_customer.addItem(bidi_isolate_text(lbl), cdict)
                    self.cb_pf_customer.setItemSearchText(idx_c, f"{cdict['name']} {cdict.get('phone') or ''}")
                if hasattr(self, "cb_srv_customer"):
                    self.cb_srv_customer.addItem(bidi_isolate_text(lbl), cdict)
                    self.cb_srv_customer.setItemSearchText(idx_c, f"{cdict['name']} {cdict.get('phone') or ''}")
            self.cb_sale_customer.setCurrentIndex(-1)
            if kept_txt:
                self.ed_sale_customer.setText(kept_txt)
            else:
                self.cb_sale_customer.clearEditText()
            self.cb_sale_customer.blockSignals(False)
            if hasattr(self, "cb_pf_customer"):
                self.cb_pf_customer.setCurrentIndex(-1)
                if kept_pf_txt:
                    self.ed_pf_customer.setText(kept_pf_txt)
                else:
                    self.cb_pf_customer.clearEditText()
                self.cb_pf_customer.blockSignals(False)
            if hasattr(self, "cb_srv_customer"):
                self.cb_srv_customer.setCurrentIndex(-1)
                if kept_srv_txt:
                    self.ed_srv_cust.setText(kept_srv_txt)
                else:
                    self.cb_srv_customer.clearEditText()
                self.cb_srv_customer.blockSignals(False)

            if hasattr(self, "cb_cust_ledger_filter"):
                kept_cid = self.cb_cust_ledger_filter.currentData()
                self.cb_cust_ledger_filter.blockSignals(True)
                self.cb_cust_ledger_filter.clear()
                self.cb_cust_ledger_filter.addItem("همه", None)
                for idx_cl, crow in enumerate(custs, start=1):
                    cdict = dict(crow)
                    lbl = f"{cdict['name']} ({cdict['phone']})" if cdict.get("phone") else cdict["name"]
                    self.cb_cust_ledger_filter.addItem(bidi_isolate_text(lbl), cdict["id"])
                    self.cb_cust_ledger_filter.setItemSearchText(idx_cl, f"{cdict['name']} {cdict.get('phone') or ''}")
                sel_c_idx = self.cb_cust_ledger_filter.findData(kept_cid) if kept_cid is not None else 0
                self.cb_cust_ledger_filter.setCurrentIndex(sel_c_idx if sel_c_idx >= 0 else 0)
                self.cb_cust_ledger_filter.blockSignals(False)

        if hasattr(self, "cb_chart_cat"):
            cur_ccat = self.cb_chart_cat.currentText()
            self.cb_chart_cat.blockSignals(True)
            self.cb_chart_cat.clear()
            self.cb_chart_cat.addItems(["همه دسته‌ها"] + list(self.catalog_config.get("categories") or []))
            c_idx = self.cb_chart_cat.findText(cur_ccat)
            if c_idx >= 0:
                self.cb_chart_cat.setCurrentIndex(c_idx)
            self.cb_chart_cat.blockSignals(False)

    def _refresh_products_table(self):
        q = self.ed_prod_search.text().strip().lower()
        with self.db.get_connection() as conn:
            batch_scope, scope_params = self._employee_scope_filter("b.buyer_employee_id")
            batch_join = "LEFT JOIN batches b ON p.id = b.product_id"
            if batch_scope is not None:
                batch_join += f" AND {batch_scope}"
            rows = conn.execute(f"""
                SELECT p.id, p.code, p.name, p.category, p.sub_category, p.brand, p.model,
                       p.specs_json, p.description, p.reorder_point, p.default_profit_pct,
                       p.is_active, p.serial_number, p.created_at, p.updated_at,
                       COALESCE(SUM(b.remaining_qty), 0) as rem_qty,
                       COALESCE(SUM(b.sold_qty), 0) as sold_qty
                FROM products p
                {batch_join}
                GROUP BY p.id ORDER BY p.updated_at DESC, p.id DESC
            """, scope_params).fetchall()

        data = []
        for r in rows:
            specs = json.loads(r["specs_json"] or "{}")
            specs_str = self._format_specs_for_display(specs, r["category"])
            search_pool = f"{r['code']} {r['serial_number'] or ''} {r['category']} {r['sub_category']} {r['brand']} {r['model']} {specs_str} {r['description']}".lower()
            if q and q not in search_pool:
                continue
            rem = int(r["rem_qty"])
            st = (
                "ناموجود"
                if rem <= 0
                else ("کم‌موجود" if rem <= r["reorder_point"] else "موجود")
            )
            data.append(
                [
                    r["id"],
                    r["code"],
                    r["serial_number"] or "",
                    r["category"],
                    r["sub_category"],
                    r["brand"],
                    r["model"],
                    specs_str,
                    rem,
                    r["sold_qty"],
                    r["reorder_point"],
                    r["default_profit_pct"],
                    st,
                    r["description"],
                ]
            )
        self._populate_table_safely(self.tbl_products, data, highlight_col=12)

    def _refresh_batches_table(self):
        with self.db.get_connection() as conn:
            rows = self._execute_scoped_query(conn, """
                SELECT b.id, b.batch_code, b.purchase_invoice_code, b.product_id, b.supplier_id, b.buyer_employee_id,
                       b.invoice_number, b.purchase_date, b.initial_qty, b.sold_qty, b.returned_qty,
                       b.remaining_qty, b.unit_purchase_price, b.extra_cost_total, b.upgrade_cost_unit,
                       b.unit_cost_price, b.suggested_sell_price, b.profit_pct, b.paid_amount,
                       b.settlement_status, b.payment_type, b.settlement_subtype, b.check_due_date, b.check_status,
                       b.serial_numbers, b.colors_json, b.initial_specs,
                       b.final_specs, b.supplier_name_snapshot, b.notes, b.created_at, b.updated_at,
                       p.code as p_code, p.category, p.sub_category, p.brand, p.model,
                       COALESCE(sup.name,b.supplier_name_snapshot) as sup_name, e.name as emp_name
                FROM batches b
                JOIN products p ON b.product_id=p.id
                LEFT JOIN suppliers sup ON b.supplier_id=sup.id
                LEFT JOIN employees e ON b.buyer_employee_id=e.id
                ORDER BY b.updated_at DESC, b.id DESC
            """, "b.buyer_employee_id").fetchall()
        rows = sorted(
            [dict(r) for r in rows],
            key=lambda r: (datetime_format.chronological_sort_key(r.get("updated_at") or r.get("created_at") or r.get("purchase_date")) or (-1, 0, 0, 0, 0, 0), int(r.get("id") or 0)),
            reverse=True,
        )
        data = []
        for r in rows:
            tot_bill = (r["unit_purchase_price"] * r["initial_qty"]) + r["extra_cost_total"]
            debt = receivable_balance(
                tot_bill, r["paid_amount"], r["settlement_status"]
            )
            prod_title = self._format_product_picker_label(dict(r))
            data.append(
                [
                    r["id"],
                    r["purchase_invoice_code"] or r["batch_code"],
                    r["p_code"],
                    r["invoice_number"] or "-",
                    r["serial_numbers"] or "-",
                    prod_title,
                    r["sup_name"] or "-",
                    r["emp_name"] or "-",
                    r["purchase_date"],
                    r["initial_qty"],
                    r["sold_qty"],
                    r["remaining_qty"],
                    f"{r['unit_purchase_price']:,}",
                    f"{r['extra_cost_total']:,}",
                    f"{r['upgrade_cost_unit']:,}",
                    f"{r['unit_cost_price']:,}",
                    f"{r['suggested_sell_price']:,}",
                    r["profit_pct"],
                    r["settlement_status"],
                    f"{r['paid_amount']:,}",
                    f"{debt:,}",
                    resolve_detailed_settlement_subtype(
                        str(r.get("payment_type") or ""),
                        str(r.get("settlement_status") or ""),
                        str(r.get("settlement_subtype") or ""),
                        is_purchase=True,
                    ),
                    r.get("check_due_date") or "-",
                    {"pending": "در انتظار پرداخت", "cleared": "پاس شده", "bounced": "برگشتی"}.get(str(r.get("check_status") or ""), "-") if str(r.get("payment_type") or "") in ("check", "partial") else "-",
                    r["initial_specs"] or "-",
                    f"{tot_bill:,}",
                    "، ".join(self._decode_colors(r["colors_json"])) or "-",
                ]
            )
        self._populate_table_safely(self.tbl_batches, data, highlight_col=18)

    def _refresh_sales_table(self):
        with self.db.get_connection() as conn:
            rows = self._execute_scoped_query(conn, """
                SELECT s.id, s.invoice_number, s.product_id, s.batch_id, s.seller_employee_id,
                       s.customer_name, s.customer_phone, s.qty, s.returned_qty, s.suggested_unit_price,
                       s.actual_unit_price, s.unit_cost_price, s.unit_discount, s.total_discount,
                       s.price_Markup_unit, s.unit_profit, s.total_profit, s.total_amount,
                       s.paid_amount, s.settlement_status, s.sale_datetime, s.warranty_company,
                       s.warranty_start, s.warranty_months, s.warranty_days, s.warranty_end,
                       s.serial_number, s.specifications, s.colors_json, s.notes,
                       s.created_at, s.updated_at, p.code as p_code, p.category,
                       p.sub_category, p.brand, p.model, b.batch_code, b.purchase_invoice_code,
                       b.invoice_number AS supplier_invoice_number, b.final_specs,
                       b.initial_specs, e.name as emp_name
                FROM sales s
                JOIN products p ON s.product_id=p.id
                JOIN batches b ON s.batch_id=b.id
                LEFT JOIN employees e ON s.seller_employee_id=e.id
                ORDER BY s.updated_at DESC, s.id DESC
            """, "s.seller_employee_id").fetchall()
        rows = sorted(
            [dict(r) for r in rows],
            key=lambda r: (datetime_format.chronological_sort_key(r.get("updated_at") or r.get("created_at") or r.get("sale_datetime")) or (-1, 0, 0, 0, 0, 0), int(r.get("id") or 0)),
            reverse=True,
        )
        data = []
        for r in rows:
            war_str = (
                f"{r['warranty_company']} ({r['warranty_end']})".strip()
                if r["warranty_company"] or r["warranty_end"]
                or r["warranty_months"] or r["warranty_days"]
                else ""
            )
            product_prefix = str(r["sub_category"] or r["category"] or "").strip()
            brand_model = " ".join(
                value for value in (str(r["brand"] or "").strip(), str(r["model"] or "").strip())
                if value
            )
            prod_title = " | ".join(
                value for value in (product_prefix, brand_model) if value
            )
            signed_diff = format_Signed_diff(
                r["actual_unit_price"], r["suggested_unit_price"], r["qty"]
            )
            data.append(
                [
                    r["id"],
                    r["invoice_number"],
                    r["p_code"],
                    r["supplier_invoice_number"] or "-",
                    r["serial_number"] or "",
                    prod_title,
                    r["sale_datetime"],
                    r["purchase_invoice_code"] or r["batch_code"],
                    r["emp_name"],
                    r["customer_name"] or "",
                    r["customer_phone"] or "",
                    r["qty"],
                    f"{r['suggested_unit_price']:,}",
                    f"{r['actual_unit_price']:,}",
                    signed_diff,
                    f"{r['unit_cost_price']:,}",
                    f"{r['unit_profit']:,}",
                    f"{r['total_profit']:,}",
                    f"{r['total_amount']:,}",
                    f"{r['paid_amount']:,}",
                    r["settlement_status"],
                    war_str,
                    r["specifications"] or r["final_specs"] or r["initial_specs"] or "-",
                    "، ".join(self._decode_colors(r["colors_json"])) or "-",
                ]
            )
        self._populate_table_safely(self.tbl_sales, data, highlight_col=20)

    def _refresh_upgrades_table(self):
        with self.db.get_connection() as conn:
            rows = self._execute_scoped_query(conn, """
                SELECT u.id, u.target_batch_id, u.part_batch_id, u.technician_id, u.target_qty,
                       u.part_qty_used, u.stock_deducted_qty, u.part_unit_cost, u.labor_cost_unit,
                       u.added_cost_unit, u.upgrade_date, u.serial_number, u.manual_part_description,
                       u.old_specs, u.new_specs, u.notes, u.created_at, u.updated_at,
                       b1.batch_code AS t_code,
                       b2.batch_code AS p_code,
                       p1.category AS target_category,
                       p1.brand AS target_brand,
                       p1.model AS target_model,
                       COALESCE(sup1.name, b1.supplier_name_snapshot) AS target_supplier,
                       p2.sub_category AS part_subcategory,
                       p2.brand AS part_brand,
                       p2.model AS part_model,
                       COALESCE(sup2.name, b2.supplier_name_snapshot) AS part_supplier,
                       e.name AS tech_name
                FROM upgrades u
                JOIN batches b1 ON u.target_batch_id=b1.id
                JOIN products p1 ON b1.product_id=p1.id
                LEFT JOIN batches b2 ON u.part_batch_id=b2.id
                LEFT JOIN products p2 ON b2.product_id=p2.id
                LEFT JOIN suppliers sup1 ON b1.supplier_id=sup1.id
                LEFT JOIN suppliers sup2 ON b2.supplier_id=sup2.id
                LEFT JOIN employees e ON u.technician_id=e.id
                ORDER BY u.updated_at DESC, u.id DESC
            """, "u.technician_id", "b1.buyer_employee_id").fetchall()
        rows = sorted(
            [dict(r) for r in rows],
            key=lambda r: (datetime_format.chronological_sort_key(r.get("updated_at") or r.get("created_at") or r.get("upgrade_date")) or (-1, 0, 0, 0, 0, 0), int(r.get("id") or 0)),
            reverse=True,
        )
        data = []
        for r in rows:
            data.append(
                [
                    r["id"],
                    r["t_code"],
                    r["target_qty"],
                    r["p_code"],
                    r["part_qty_used"],
                    f"{r['part_unit_cost']:,}",
                    f"{r['labor_cost_unit']:,}",
                    r["old_specs"],
                    r["new_specs"],
                    r["upgrade_date"],
                    r["tech_name"] or "-",
                    r["target_category"] or "-",
                    r["target_brand"] or "-",
                    r["target_model"] or "-",
                    r["target_supplier"] or "-",
                    r["p_code"] or r["manual_part_description"] or r["part_subcategory"] or "-",
                    r["part_brand"] or "-",
                    r["part_model"] or "-",
                    r["part_supplier"] or "-",
                    "کسر شد" if int(r["stock_deducted_qty"] or 0) > 0 else "بدون کسر موجودی",
                ]
            )
        self._populate_table_safely(self.tbl_upgrades, data)

    def _refresh_services_table(self):
        with self.db.get_connection() as conn:
            cat_rows = conn.execute(
                """SELECT id, code, service_type, name, default_fee, default_side_cost, description,
                      is_active, created_at, updated_at FROM service_catalog WHERE is_active=1 ORDER BY updated_at DESC, id DESC"""
            ).fetchall()
            rec_rows = self._execute_scoped_query(conn, """
                SELECT sr.id, sr.invoice_number, sr.service_id, sr.seller_employee_id,
                       sr.technician_employee_id, sr.service_type, sr.service_name,
                       sr.customer_name, sr.historical_tariff, sr.service_fee, sr.side_cost,
                       sr.paid_amount, sr.net_profit, sr.settlement_status, sr.service_datetime,
                       COALESCE(sr.extra_cost_share, 0) AS extra_cost_share,
                       sr.description, sr.created_at, sr.updated_at, e.name as emp_name
                FROM service_records sr
                LEFT JOIN employees e ON sr.seller_employee_id=e.id
                ORDER BY sr.updated_at DESC, sr.id DESC
            """, "sr.seller_employee_id", "sr.technician_employee_id").fetchall()
        cat_rows = sorted(
            [dict(r) for r in cat_rows],
            key=lambda r: (datetime_format.chronological_sort_key(r.get("updated_at") or r.get("created_at")) or (-1, 0, 0, 0, 0, 0), int(r.get("id") or 0)),
            reverse=True,
        )
        rec_rows = sorted(
            [dict(r) for r in rec_rows],
            key=lambda r: (datetime_format.chronological_sort_key(r.get("updated_at") or r.get("created_at") or r.get("service_datetime")) or (-1, 0, 0, 0, 0, 0), int(r.get("id") or 0)),
            reverse=True,
        )

        cat_data = [
            [
                r["id"],
                r["code"],
                r["service_type"],
                r["name"],
                f"{r['default_fee']:,}",
                f"{r['default_side_cost']:,}",
            ]
            for r in cat_rows
        ]
        self._populate_table_safely(self.tbl_srv_catalog, cat_data)

        rec_data = [
            [
                r["id"],
                r["invoice_number"],
                r["service_datetime"],
                r["service_type"],
                r["service_name"],
                r["emp_name"],
                r["customer_name"] or "-",
                f"{r['service_fee']:,}",
                (
                    f"تشدید: {int(srv_diff):,}"
                    if (srv_diff := (
                        int(r["paid_amount"] or 0)
                        - (int(r["service_fee"] or 0) + int(r.get("extra_cost_share") or 0))
                        if normalize_settlement_status_label(r["settlement_status"]) == "تسویه شده"
                        else 0
                    )) > 0
                    else (f"تخفیف: {abs(int(srv_diff)):,}" if srv_diff < 0 else "0")
                ),
                f"{r['side_cost']:,}",
                f"{r['net_profit']:,}",
                f"{r['paid_amount']:,}",
                r["settlement_status"],
                r["description"],
            ]
            for r in rec_rows
        ]
        self._populate_table_safely(self.tbl_services, rec_data, highlight_col=8)

    def _refresh_suppliers_table(self):
        today = self.get_today_date_str()[:10]
        rows = self.db.list_suppliers_with_ledgers(today_str=today)
        tot_debt = sum(int(r.get("remaining_debt") or 0) for r in rows)
        tot_overdue = sum(int(r.get("overdue_count") or 0) for r in rows)
        tot_pend_chk = sum(int(r.get("pending_checks_amount") or 0) for r in rows)
        tot_pend_chk_cnt = sum(int(r.get("pending_checks_count") or 0) for r in rows)
        if hasattr(self, "lbl_sup_kpi_total"):
            self.lbl_sup_kpi_total.setText(f"{len(rows):,}")
        if hasattr(self, "lbl_sup_kpi_debt"):
            self.lbl_sup_kpi_debt.setText(f"{tot_debt:,}")
            self.lbl_sup_kpi_debt.setStyleSheet(
                "color: #dc2626; font-size: 17px; font-weight: bold;"
                if tot_debt > 0 else "font-size: 17px; font-weight: bold;"
            )
        if hasattr(self, "lbl_sup_kpi_overdue"):
            self.lbl_sup_kpi_overdue.setText(f"{tot_overdue:,}")
            self.lbl_sup_kpi_overdue.setStyleSheet(
                "color: #dc2626; font-size: 17px; font-weight: bold;"
                if tot_overdue > 0 else "font-size: 17px; font-weight: bold;"
            )
        if hasattr(self, "lbl_sup_kpi_checks"):
            self.lbl_sup_kpi_checks.setText(f"{tot_pend_chk_cnt} چک ({tot_pend_chk:,} ت)")
        data = []
        for r in rows:
            debt = int(r.get("remaining_debt") or 0)
            ov_cnt = int(r.get("overdue_count") or 0)
            op_cnt = int(r.get("open_installments") or 0)
            inst_txt = f"{ov_cnt} معوق / {op_cnt} باز" if op_cnt > 0 else "0"
            data.append(
                [
                    r["id"],
                    r["name"],
                    r["phone"] or "-",
                    r["address"] or "-",
                    int(r.get("invoice_count") or 0),
                    f"{int(r.get('total_purchases') or 0):,}",
                    f"{int(r.get('total_paid') or 0):,}",
                    f"{debt:,}",
                    inst_txt,
                    int(r.get("pending_checks_count") or 0),
                ]
            )
        self._populate_table_safely(self.tbl_suppliers, data)
        ledger_sid = (
            self.cb_sup_ledger_filter.currentData()
            if hasattr(self, "cb_sup_ledger_filter")
            else getattr(self, "selected_supplier_id", None)
        )
        try:
            det = self.db.get_supplier_purchases_and_installments(ledger_sid)
            self._populate_supplier_detail_tables(det)
        except Exception:
            pass

    def _refresh_employees_table(self):
        cal = self.get_active_calendar()
        tf = self.get_active_time_format()
        with self.db.get_connection() as conn:
            rows = self._execute_scoped_query(
                conn,
                "SELECT id, name, role, phone, is_active, permissions, password, created_at, updated_at, last_login_at "
                "FROM employees ORDER BY COALESCE(updated_at, created_at) DESC, id DESC",
                "id",
            ).fetchall()
        data = [
            [
                r["id"],
                r["name"],
                r["role"],
                r["phone"] or "-",
                r["permissions"],
                "بله" if r["password"] else "خیر",
                "فعال" if r["is_active"] else "غیرفعال",
                format_iso_to_jalali(r["created_at"], cal_type=cal, time_fmt=tf),
                format_iso_to_jalali(r["updated_at"], cal_type=cal, time_fmt=tf),
                format_iso_to_jalali(r["last_login_at"], cal_type=cal, time_fmt=tf),
            ]
            for r in rows
        ]
        self._populate_table_safely(self.tbl_employees, data)
        self._refresh_employee_performance_table()

    def _refresh_dashboard(self):
        today = self.get_today_date_str()
        visible_employee_ids = self._visible_employee_ids()
        scoped = visible_employee_ids is not None
        permissions = self._permission_policy(self.active_employee.get("permissions") or "") if scoped and self.active_employee else ""
        sales_role = "فروش و خدمات" in permissions
        warehouse_role = "ثبت خرید و انبارداری" in permissions

        with self.db.get_connection() as conn:
            if scoped:
                ids = tuple(sorted(visible_employee_ids))
                if ids:
                    marks = ",".join("?" for _ in ids)
                    sales_today = (
                        {"cnt": 0, "amt": 0, "prof": 0}
                        if warehouse_role else conn.execute(
                            f"""SELECT COUNT(*) AS cnt,
                                COALESCE(SUM(total_amount),0) AS amt,
                                COALESCE(SUM(total_profit),0) AS prof
                                FROM sales
                                WHERE substr(sale_datetime,1,10)=?
                                  AND seller_employee_id IN ({marks})""",
                            (today, *ids),
                        ).fetchone()
                    )
                    service_profit_today = (
                        0 if warehouse_role else conn.execute(
                            f"""SELECT COALESCE(SUM(net_profit),0)
                                FROM service_records
                                WHERE substr(service_datetime,1,10)=?
                                  AND (seller_employee_id IN ({marks})
                                       OR technician_employee_id IN ({marks}))""",
                            (today, *ids, *ids),
                        ).fetchone()[0]
                    )
                    purchase_today = (
                        0 if sales_role else conn.execute(
                            f"""SELECT COALESCE(SUM(unit_purchase_price*initial_qty+extra_cost_total),0)
                                FROM batches WHERE substr(purchase_date,1,10)=? AND buyer_employee_id IN ({marks})""",
                            (today, *ids),
                        ).fetchone()[0]
                    )
                    employee_performance = conn.execute(
                        f"""SELECT e.name, COUNT(s.id) AS cnt,
                            COALESCE(SUM(s.total_amount),0) AS amt,
                            COALESCE(SUM(s.total_discount),0) AS disc,
                            COALESCE(SUM(s.total_profit),0) AS prof
                            FROM employees e LEFT JOIN sales s ON e.id=s.seller_employee_id
                            WHERE e.id IN ({marks}) GROUP BY e.id
                            ORDER BY e.name COLLATE NOCASE""",
                        ids,
                    ).fetchall()
                    total_stock = conn.execute(
                        f"SELECT COALESCE(SUM(remaining_qty),0) FROM batches WHERE buyer_employee_id IN ({marks})",
                        ids,
                    ).fetchone()[0]
                    supplier_debt = conn.execute(
                        f"""SELECT COALESCE(SUM(CASE
                            WHEN settlement_status IN ('تسویه جزئی', 'تسویه‌نشده', 'خرید اقساطی') OR payment_type = 'installment'
                            THEN MAX(0, unit_purchase_price*initial_qty
                                     + COALESCE(extra_cost_total,0)-COALESCE(paid_amount,0))
                            ELSE 0 END),0)
                            FROM batches WHERE buyer_employee_id IN ({marks})""",
                        ids,
                    ).fetchone()[0]
                    low_products = conn.execute(
                        f"""SELECT p.code,p.category,p.sub_category,p.brand,p.model,p.specs_json,p.reorder_point,
                            COALESCE(SUM(b.remaining_qty),0) AS rem,
                            COALESCE((
                                SELECT GROUP_CONCAT(batch_code, ', ')
                                FROM (
                                    SELECT batch_code FROM batches b2
                                    WHERE b2.product_id=p.id AND b2.buyer_employee_id IN ({marks})
                                    ORDER BY b2.updated_at DESC, b2.id DESC
                                )
                            ), '') AS batch_codes
                            FROM products p LEFT JOIN batches b
                              ON b.product_id=p.id AND b.buyer_employee_id IN ({marks})
                            GROUP BY p.id HAVING rem<=p.reorder_point
                            ORDER BY p.updated_at DESC, p.id DESC""",
                        (*ids, *ids),
                    ).fetchall()
                else:
                    sales_today = {"cnt": 0, "amt": 0, "prof": 0}
                    service_profit_today = purchase_today = total_stock = supplier_debt = 0
                    employee_performance = []
                    low_products = []
            else:
                sales_today = conn.execute(
                    """SELECT COUNT(*) AS cnt, COALESCE(SUM(total_amount),0) AS amt,
                       COALESCE(SUM(total_profit),0) AS prof
                       FROM sales WHERE substr(sale_datetime,1,10)=?""",
                    (today,),
                ).fetchone()
                purchase_today = conn.execute(
                    """SELECT COALESCE(SUM(unit_purchase_price*initial_qty+extra_cost_total),0)
                       FROM batches WHERE substr(purchase_date,1,10)=?""",
                    (today,),
                ).fetchone()[0]
                service_profit_today = conn.execute(
                    """SELECT COALESCE(SUM(net_profit),0) FROM service_records
                       WHERE substr(service_datetime,1,10)=?""",
                    (today,),
                ).fetchone()[0]
                total_stock = conn.execute(
                    "SELECT COALESCE(SUM(remaining_qty),0) FROM batches"
                ).fetchone()[0]
                supplier_debt = conn.execute(
                    """SELECT COALESCE(SUM(
                           CASE
                               WHEN settlement_status IN ('تسویه جزئی', 'تسویه‌نشده', 'خرید اقساطی') OR payment_type = 'installment'
                               THEN MAX(
                                   0,
                                   unit_purchase_price*initial_qty
                                   + COALESCE(extra_cost_total, 0)
                                   - COALESCE(paid_amount, 0)
                               )
                               ELSE 0
                           END
                       ), 0) FROM batches"""
                ).fetchone()[0]
                low_products = conn.execute(
                    """SELECT p.code,p.category,p.sub_category,p.brand,p.model,p.specs_json,p.reorder_point,
                        COALESCE(SUM(b.remaining_qty),0) AS rem,
                        COALESCE((
                            SELECT GROUP_CONCAT(batch_code, ', ')
                            FROM (
                                SELECT batch_code FROM batches b2
                                WHERE b2.product_id=p.id
                                ORDER BY b2.updated_at DESC, b2.id DESC
                            )
                        ), '') AS batch_codes
                        FROM products p LEFT JOIN batches b ON p.id=b.product_id
                        GROUP BY p.id HAVING rem<=p.reorder_point
                        ORDER BY p.updated_at DESC, p.id DESC"""
                ).fetchall()
                employee_performance = conn.execute(
                    """SELECT e.name, COUNT(s.id) AS cnt,
                       COALESCE(SUM(s.total_amount),0) AS amt,
                       COALESCE(SUM(s.total_discount),0) AS disc,
                       COALESCE(SUM(s.total_profit),0) AS prof
                       FROM employees e LEFT JOIN sales s ON e.id=s.seller_employee_id
                       GROUP BY e.id ORDER BY e.updated_at DESC, e.id DESC"""
                ).fetchall()

        if scoped and warehouse_role:
            sales_today = {"cnt": 0, "amt": 0, "prof": 0}
            service_profit_today = 0

        dashboard_values = (
            (self.lbl_dash_sales_today, int(sales_today["amt"]), "#1d4ed8"),
            (self.lbl_dash_profit_today, int(sales_today["prof"]), "#059669"),
            (self.lbl_dash_buy_today, int(purchase_today), "#b45309"),
            (self.lbl_dash_srv_profit, int(service_profit_today), "#059669"),
        )
        for label, amount, default_color in dashboard_values:
            label.setText(f"{amount:,}")
            if amount == 0:
                label.setStyleSheet("background: transparent; font-size: 18px; font-weight: bold;")
            else:
                color = "#dc2626" if amount < 0 else default_color
                label.setStyleSheet(
                    f"color: {color}; background: transparent; "
                    "font-size: 18px; font-weight: bold;"
                )
        self.lbl_dash_count_today.setText(str(sales_today["cnt"]))

        self.lbl_dash_total_stock.setText("—" if total_stock is None else f"{int(total_stock):,}")
        self.lbl_dash_low_stock.setText("—" if low_products is None else str(len(low_products)))
        s_debt_val = max(0, int(supplier_debt)) if supplier_debt is not None else 0
        self.lbl_dash_unpaid_supplier.setText(
            "—" if supplier_debt is None else f"{s_debt_val:,}"
        )
        self.lbl_dash_unpaid_supplier.setStyleSheet(
            "color: #dc2626; background: transparent; font-size: 18px; font-weight: bold;"
            if s_debt_val > 0 else "background: transparent; font-size: 18px; font-weight: bold;"
        )
        try:
            inst_ov = self.db.get_installments_overview(today)
            c_debt_val = int(inst_ov.get("total_receivables", inst_ov.get("total_customer_debt", 0)))
            self.lbl_dash_cust_debt.setText(f"{c_debt_val:,}")
            self.lbl_dash_cust_debt.setStyleSheet(
                "color: #dc2626; background: transparent; font-size: 18px; font-weight: bold;"
                if c_debt_val > 0 else "background: transparent; font-size: 18px; font-weight: bold;"
            )
            ov_cnt = int(inst_ov.get("overdue_count", 0))
            self.lbl_dash_overdue_inst.setText(
                f"{ov_cnt} قسط ({int(inst_ov.get('overdue_amount', 0)):,} ت)"
            )
            self.lbl_dash_overdue_inst.setStyleSheet(
                "color: #dc2626; background: transparent; font-size: 16px; font-weight: bold;"
                if ov_cnt > 0 else "background: transparent; font-size: 16px; font-weight: bold;"
            )
        except Exception:
            if hasattr(self, "lbl_dash_cust_debt"):
                self.lbl_dash_cust_debt.setText("0")
            if hasattr(self, "lbl_dash_overdue_inst"):
                self.lbl_dash_overdue_inst.setText("0")
        try:
            chk_ov = self.db.get_checks_overview(today)
            if hasattr(self, "lbl_dash_recv_checks"):
                rc = int(chk_ov.get("receivable_pending_count", 0))
                ra = int(chk_ov.get("receivable_pending_amount", 0))
                ro = int(chk_ov.get("receivable_overdue_count", 0))
                self.lbl_dash_recv_checks.setText(f"{rc} چک ({ra:,} ت)")
                self.lbl_dash_recv_checks.setStyleSheet(
                    "color: #dc2626; background: transparent; font-size: 16px; font-weight: bold;"
                    if ro > 0 else "background: transparent; font-size: 16px; font-weight: bold;"
                )
            if hasattr(self, "lbl_dash_pay_checks"):
                pc = int(chk_ov.get("payable_pending_count", 0))
                pa = int(chk_ov.get("payable_pending_amount", 0))
                po = int(chk_ov.get("payable_overdue_count", 0))
                self.lbl_dash_pay_checks.setText(f"{pc} چک ({pa:,} ت)")
                self.lbl_dash_pay_checks.setStyleSheet(
                    "color: #dc2626; background: transparent; font-size: 16px; font-weight: bold;"
                    if po > 0 else "background: transparent; font-size: 16px; font-weight: bold;"
                )
        except Exception:
            if hasattr(self, "lbl_dash_recv_checks"):
                self.lbl_dash_recv_checks.setText("0 چک")
            if hasattr(self, "lbl_dash_pay_checks"):
                self.lbl_dash_pay_checks.setText("0 چک")

        low_data = []
        for row in low_products:
            status = "ناموجود" if int(row["rem"]) == 0 else "کم‌موجود"
            brand_model = f"{row['brand']} {row['model']}".strip()
            product_details = " / ".join(
                value for value in (
                    row["sub_category"] or "",
                    row["category"] or "",
                    brand_model,
                ) if value
            ) or "-"
            try:
                product_specs = json.loads(row["specs_json"] or "{}")
            except (TypeError, ValueError, json.JSONDecodeError):
                product_specs = {}
            specs_text = self._format_specs_for_display(
                product_specs if isinstance(product_specs, dict) else {},
                row["category"],
            )
            low_data.append([
                row["code"], row["batch_codes"] or "-", product_details,
                specs_text or "-", row["rem"], row["reorder_point"], status,
            ])
        self._populate_table_safely(self.tbl_dash_low, low_data, highlight_col=6)

        employee_data = [[
            row["name"], row["cnt"], f"{int(row['amt']):,}",
            f"{int(row['disc']):,}", f"{int(row['prof']):,}",
        ] for row in employee_performance]
        self._populate_table_safely(self.tbl_dash_emp, employee_data)




def _run_smoke_launch_db(app: QApplication, db_path: str, mode: str = "create") -> int:
    """Non-interactive post-DB MainWindow launch verification for compiled-binary CI tests.

    Never unlocks interactive user usage: destroys MainWindow and exits after 1.5s Qt event loop.
    """
    from types import SimpleNamespace

    smoke_mode = (mode or "create").strip().lower()
    if smoke_mode not in ("create", "existing"):
        print(f"DAQIQ_SMOKE_LAUNCH_ERROR: Invalid --smoke-launch-mode: {mode!r}", file=sys.stderr, flush=True)
        return 1

    target_db = os.path.abspath(os.path.expanduser(db_path))
    db = None
    win = None
    try:
        dlg = DatabaseBootstrapDialog(target_db)
        if smoke_mode == "existing":
            dlg.rb_existing.setChecked(True)
        else:
            dlg.rb_create.setChecked(True)
        dlg.ed_path.setText(target_db)
        dlg._validate_and_accept()
        if dlg.result() != QDialog.Accepted or not dlg.selected_path:
            print("DAQIQ_SMOKE_LAUNCH_ERROR: DatabaseBootstrapDialog validation failed.", file=sys.stderr, flush=True)
            return 1
        chosen = os.path.abspath(dlg.selected_path)
        if smoke_mode == "create" or not os.path.isfile(chosen):
            created = create_and_initialize_database(chosen)
            try:
                created.close()
            except Exception:
                pass
        dlg.close()

        db = DatabaseManager(chosen)
        if db.is_password_protected():
            print("DAQIQ_SMOKE_LAUNCH_ERROR: Password-protected DB rejected in non-interactive smoke mode.", file=sys.stderr, flush=True)
            return 1
        active_emp, accepted = _resolve_startup_employee(db)
        if not accepted:
            print("DAQIQ_SMOKE_LAUNCH_ERROR: Employee login required in smoke DB.", file=sys.stderr, flush=True)
            return 1

        # Strictly ephemeral, input-locked, self-terminating smoke entitlement; never usable interactively.
        smoke_res = ValidationResult(
            status=ValidationStatus.VALID,
            is_valid=True,
            license=None,
            message_fa="smoke-check",
        )
        smoke_svc = SimpleNamespace(
            check_license=lambda force_reload=False: smoke_res,
            is_feature_enabled=lambda _feat: True,
            is_write_allowed=lambda: True,
            get_hardware_fingerprint=lambda: "fp_v1:smoke",
            get_active_key_fingerprints=lambda: [],
            store_name_provider=None,
        )

        win = MainWindow(db, active_emp, license_service=smoke_svc)
        win.setEnabled(False)
        win.setAttribute(Qt.WA_TransparentForMouseEvents, True)
        win.setAttribute(Qt.WA_ShowWithoutActivating, True)
        win.setFocusPolicy(Qt.NoFocus)
        global _ACTIVE_MAIN_WINDOW
        _ACTIVE_MAIN_WINDOW = win
        win.show()

        import threading
        watchdog = threading.Timer(6.0, lambda: os._exit(2))
        watchdog.daemon = True
        watchdog.start()

        smoke_state = {"ok": False, "err": ""}

        def _finish_smoke():
            try:
                if win is None or not win.isVisible():
                    smoke_state["err"] = "MainWindow is not visible after 1.5s event loop."
                elif win.tabs.count() < 10:
                    smoke_state["err"] = f"Unexpected tab count: {win.tabs.count()}"
                else:
                    smoke_state["ok"] = True
            except Exception as exc:
                smoke_state["err"] = repr(exc)
            finally:
                try:
                    if win is not None:
                        win.close()
                except Exception:
                    pass
                app.quit()

        QTimer.singleShot(1500, _finish_smoke)
        try:
            app.exec()
        finally:
            watchdog.cancel()
        app.setQuitOnLastWindowClosed(True)

        if not smoke_state["ok"]:
            print(f"DAQIQ_SMOKE_LAUNCH_ERROR: {smoke_state['err']}", file=sys.stderr, flush=True)
            return 1

        print(
            f"DAQIQ_SMOKE_LAUNCH_OK: mode={smoke_mode} visible=True tabs={win.tabs.count()} db={chosen}",
            flush=True,
        )
        return 0
    except Exception as exc:
        write_crash_log(type(exc), exc, exc.__traceback__, context="smoke_launch_db")
        print(f"DAQIQ_SMOKE_LAUNCH_ERROR: {type(exc).__name__}: {exc}", file=sys.stderr, flush=True)
        return 1
    finally:
        _ACTIVE_MAIN_WINDOW = None
        if db is not None:
            try:
                db.close()
            except Exception:
                pass


def main():
    if "--print-paths" in sys.argv[1:]:
        try:
            print(format_resolved_paths_report(), flush=True)
        except OSError:
            pass
        sys.exit(0)

    install_native_fault_and_qt_loggers()

    smoke_log_file = None
    if os.environ.get("DAQIQ_SMOKE_TEST") == "1":
        try:
            smoke_log_file = os.environ.get("DAQIQ_SMOKE_LOG_PATH")
            if not smoke_log_file:
                exe_dir = str(get_executable_dir())
                smoke_log_file = os.path.join(exe_dir, "smoke_test.log")
            with open(smoke_log_file, "a", encoding="utf-8") as f:
                f.write("STEP 1: Entered main()\n")
        except Exception:
            pass

    if sys.platform == "win32":
        try:
            import ctypes
            from ctypes import wintypes

            fn = ctypes.windll.shell32.SetCurrentProcessExplicitAppUserModelID
            fn.argtypes = [wintypes.LPCWSTR]
            fn.restype = ctypes.c_long
            fn(f"ouncommono.Daqiq.{APP_VERSION}")
        except Exception:
            pass

    # Configure Qt library paths and platform plugins for Nuitka onefile and standalone
    try:
        import PySide6
        pyside_dir = os.path.dirname(PySide6.__file__)
        for sub in ["qt-plugins", "plugins", ""]:
            cand = os.path.join(pyside_dir, sub) if sub else pyside_dir
            if os.path.isdir(cand):
                QCoreApplication.addLibraryPath(cand)
                p_cand = os.path.join(cand, "platforms")
                if os.path.isdir(p_cand):
                    os.environ["QT_QPA_PLATFORM_PLUGIN_PATH"] = p_cand
    except Exception:
        pass

    app = QApplication.instance() or QApplication(sys.argv)
    app.setLayoutDirection(Qt.RightToLeft)
    font = QFont("Tahoma", 10)
    app.setFont(font)
    install_global_exception_hooks()
    app.setQuitOnLastWindowClosed(False)
    if not getattr(app, "_daqiq_msg_polisher", None):
        polisher = _MessageBoxPolisher(app)
        app.installEventFilter(polisher)
        app._daqiq_msg_polisher = polisher

    # Automated compiled-binary E2E launch smoke verification (--smoke-launch-db)
    if "--smoke-launch-db" in sys.argv[1:]:
        args = sys.argv[1:]
        idx = args.index("--smoke-launch-db")
        smoke_db = args[idx + 1] if idx + 1 < len(args) else ""
        smoke_mode = "create"
        if "--smoke-launch-mode" in args:
            m_idx = args.index("--smoke-launch-mode")
            if m_idx + 1 < len(args):
                smoke_mode = args[m_idx + 1]
        rc = _run_smoke_launch_db(app, smoke_db, mode=smoke_mode)
        app.setQuitOnLastWindowClosed(True)
        sys.exit(rc)

    if smoke_log_file:
        try:
            with open(smoke_log_file, "a", encoding="utf-8") as f:
                f.write("STEP 2: QApplication initialized\n")
        except Exception:
            pass

    icon_path = resource_path("assets/daqiq_logo.png")
    if os.path.exists(icon_path):
        app.setWindowIcon(QIcon(icon_path))

    # Startup Offline Ed25519 Licensing Gate (Pre-DB, Pre-Login, Pre-MainWindow)
    license_service = LicenseService(app_version=APP_VERSION)
    if smoke_log_file:
        try:
            with open(smoke_log_file, "a", encoding="utf-8") as f:
                f.write("STEP 3: LicenseService instantiated\n")
        except Exception:
            pass

    val_res = license_service.check_license()
    if smoke_log_file:
        try:
            with open(smoke_log_file, "a", encoding="utf-8") as f:
                f.write(f"STEP 4: check_license completed ({val_res.status.value})\n")
        except Exception:
            pass

    if os.environ.get("DAQIQ_SMOKE_TEST") == "1":
        print(f"DAQIQ_SMOKE_TEST: Startup licensing gate successfully executed ({val_res.status.value}). Exiting.", flush=True)
        if smoke_log_file:
            try:
                with open(smoke_log_file, "a", encoding="utf-8") as f:
                    f.write("STEP 5: Clean exit sys.exit(0)\n")
            except Exception:
                pass
        app.setQuitOnLastWindowClosed(True)
        sys.exit(0)

    exit_code = 0
    try:
        if not val_res.is_valid:
            startup_cfg = load_app_config()
            startup_dark = startup_cfg.get("theme", "light") == "dark"
            dlg_icon = resource_path("assets/daqiq_logo.svg")
            if not os.path.exists(dlg_icon):
                dlg_icon = icon_path
            dlg = LicenseDialog(
                service=license_service,
                icon_path=dlg_icon if os.path.exists(dlg_icon) else None,
                is_dark_theme=startup_dark,
                is_startup_gate=True,
            )
            if dlg.exec() != QDialog.Accepted:
                app.setQuitOnLastWindowClosed(True)
                sys.exit(0)
            val_res = license_service.check_license(force_reload=True)
            if not val_res.is_valid:
                app.setQuitOnLastWindowClosed(True)
                sys.exit(0)

        selected_db_path = select_startup_database_path()
        if not selected_db_path:
            app.setQuitOnLastWindowClosed(True)
            sys.exit(0)
        db = DatabaseManager(selected_db_path)

        # Database Password Startup Check (Item 13, REQ-5)
        if db.is_password_protected() and not db.can_auto_unlock_locally():
            unlocked = False
            for _ in range(3):
                pwd, ok = _prompt_database_password(None, "رمز عبور پایگاه داده را وارد کنید:")
                if not ok:
                    break
                if db.verify_database_password(pwd):
                    unlocked = True
                    break
                else:
                    QMessageBox.warning(None, "رمز نادرست", "رمز عبور واردشده برای پایگاه داده صحیح نیست.")
            if not unlocked:
                app.setQuitOnLastWindowClosed(True)
                sys.exit(0)

        active_emp = None
        active_emp, accepted = _resolve_startup_employee(db)
        if not accepted:
            app.setQuitOnLastWindowClosed(True)
            sys.exit(0)

        win = MainWindow(db, active_emp, license_service=license_service)
        global _ACTIVE_MAIN_WINDOW
        _ACTIVE_MAIN_WINDOW = win
        if bool(db.cfg.get("default_window_maximized", True)):
            win.showMaximized()
        else:
            win.show()
        app.processEvents()
        app.setQuitOnLastWindowClosed(True)
        exit_code = app.exec()
    except Exception as exc:
        app.setQuitOnLastWindowClosed(True)
        handle_unhandled_exception(
            type(exc),
            exc,
            exc.__traceback__,
            context="main.startup",
            show_dialog=True,
        )
        sys.exit(1)
    finally:
        _ACTIVE_MAIN_WINDOW = None

    sys.exit(exit_code)


if __name__ == "__main__":
    main()
