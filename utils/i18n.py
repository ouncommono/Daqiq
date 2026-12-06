"""Unified Bilingual Accounting Terminology & Runtime i18n Engine for Daqiq (fa / en)."""

from __future__ import annotations

import re
from typing import Dict, Optional

SUPPORTED_LANGUAGES = ("fa", "en")
DEFAULT_LANGUAGE = "fa"
LANGUAGE_NAMES = {
    "fa": "فارسی (Persian - RTL)",
    "en": "English (LTR)",
}

_ACTIVE_LANGUAGE: str = DEFAULT_LANGUAGE


def normalize_language(lang: Optional[str]) -> str:
    val = str(lang or DEFAULT_LANGUAGE).strip().lower()
    if val in ("en", "english", "en-us", "en_us"):
        return "en"
    return "fa"


def set_active_language(lang: Optional[str]) -> str:
    global _ACTIVE_LANGUAGE
    _ACTIVE_LANGUAGE = normalize_language(lang)
    return _ACTIVE_LANGUAGE


def get_active_language(db=None) -> str:
    if db is not None:
        try:
            cfg = getattr(db, "cfg", None)
            if isinstance(cfg, dict) and cfg.get("language"):
                return normalize_language(cfg.get("language"))
            getter = getattr(db, "get_setting", None)
            if callable(getter):
                val = getter("language", "")
                if val:
                    return normalize_language(val)
        except Exception:
            pass
    return _ACTIVE_LANGUAGE


# Unified Persian -> English dictionary covering tabs, sub-tabs, fields, buttons,
# statuses, reports, settings, print templates, and licensing dialogs.
TRANSLATIONS_EN: Dict[str, str] = {
    # App & Top Bar
    "دقیق": "Daqiq",
    "حالت تیره": "Dark Mode",
    "حالت روشن": "Light Mode",
    "تنظیم عرض ستون‌ها": "Fit Columns",
    "عرض پیش‌فرض ستون‌ها": "Default Columns",
    "خروجی موجودی همکار": "Partner Inventory Export",
    "تغییر کاربر": "Switch User",
    "کاربر فعال:": "Active User:",
    "تمدید / مدیریت لایسنس": "Renew / Manage License",

    # Sidebar Tabs
    "📊 داشبورد": "📊 Dashboard",
    "داشبورد": "Dashboard",
    "📦 مدیریت کالاها": "📦 Products",
    "مدیریت کالاها": "Products",
    "📥 ثبت خرید و محموله‌ها": "📥 Purchases",
    "ثبت خرید و محموله‌ها": "Purchases",
    "ثبت خرید و محموله ها": "Purchases",
    "🧾 ثبت فروش": "🧾 Sales",
    "ثبت فروش": "Sales",
    "📋 پیش‌فاکتور": "📋 Proforma",
    "پیش‌فاکتور": "Proforma",
    "پیش فاکتور": "Proforma",
    "🛠️ میز خدمت": "🛠️ Service Desk",
    "میز خدمت": "Service Desk",
    "🔧 ارتقای کالا": "🔧 Upgrades",
    "ارتقای کالا": "Upgrades",
    "🏭 تأمین‌کنندگان": "🏭 Suppliers",
    "تأمین‌کنندگان": "Suppliers",
    "تامین کنندگان": "Suppliers",
    "🤝 مشتریان": "🤝 Customers",
    "مشتریان": "Customers",
    "📈 گزارش‌های جامع": "📈 Reports",
    "گزارش‌های جامع": "Reports",
    "گزارش های جامع": "Reports",
    "📊 گزارش‌های نموداری": "📊 Charts",
    "گزارش‌های نموداری": "Charts",
    "گزارش های نموداری": "Charts",
    "👥 مدیریت کاربران": "👥 Users & Roles",
    "مدیریت کاربران": "Users & Roles",
    "⚙️ تنظیمات": "⚙️ Settings",
    "تنظیمات": "Settings",

    # Common Buttons
    "چاپ": "Print",
    "🖨️ چاپ": "Print",
    "🖨️ چاپ نهایی": "Print",
    "پاک کردن فرم": "Clear Form",
    "ذخیره تنظیمات": "Save Settings",
    "انصراف": "Cancel",
    "تأیید": "OK",
    "تأیید و اعمال": "Apply",
    "بستن": "Close",
    "بله": "Yes",
    "خیر": "No",
    "افزودن": "Add",
    "تغییر نام": "Rename",
    "حذف": "Delete",
    "ویرایش": "Edit",
    "جزئیات": "Details",
    "خروجی اکسل": "Export Excel",
    "افزودن به فاکتور فعلی": "Add to Current Invoice",
    "اقلام فاکتور": "Invoice Items",
    "افزودن به پیش‌فاکتور": "Add to Proforma",
    "افزودن به پیش فاکتور": "Add to Proforma",
    "تبدیل به فاکتور فروش": "Convert to Sales Invoice",

    # Create / Edit Buttons
    "افزودن کالای جدید": "Add New Product",
    "ویرایش کالای انتخاب‌شده": "Edit Selected Product",
    "ثبت خرید": "Record Purchase",
    "ویرایش خرید انتخاب‌شده": "Edit Selected Purchase",
    "ثبت فروش": "Record Sale",
    "ویرایش فروش انتخاب‌شده": "Edit Selected Sale",
    "ثبت پیش‌فاکتور": "Save Proforma",
    "ویرایش پیش‌فاکتور": "Edit Proforma",
    "ثبت فاکتور خدمات": "Record Service Invoice",
    "ویرایش فاکتور خدمات": "Edit Service Invoice",
    "ثبت ارتقای جدید": "Record Upgrade",
    "افزودن تأمین‌کننده": "Add Supplier",
    "ویرایش تأمین‌کننده": "Edit Supplier",
    "افزودن مشتری": "Add Customer",
    "ویرایش مشتری": "Edit Customer",
    "افزودن کاربر": "Add User",
    "ویرایش کاربر": "Edit User",

    # Settlement & Payment Terminology (REQ-01, REQ-02)
    "تسویه شده": "Settled",
    "تسویه‌شده": "Settled",
    "تسویه نشده": "Unsettled",
    "تسویه‌نشده": "Unsettled",
    "تسویه ناقص": "Partially Settled",
    "تسویه جزئی": "Partially Settled",
    "نقدی": "Cash",
    "تسویه نقدی": "Cash",
    "چکی": "Check",
    "تسویه چکی": "Check",
    "اقساطی": "Installment",
    "تسویه اقساطی": "Installment",
    "ترکیبی": "Split / Mixed",
    "ترکیبی (چندروشی)": "Split / Mixed",
    "در انتظار وصول": "Pending",
    "در انتظار پرداخت": "Pending",
    "در انتظار سررسید": "Pending",
    "موعد پرداخت": "Due Today",
    "تاخیر در پرداخت": "Overdue",
    "تأخیر در پرداخت": "Overdue",
    "وصول شده": "Cleared",
    "برگشت خورده": "Bounced",
    "برگشتی": "Bounced",
    "تشدید": "Surcharge",
    "تخفیف": "Discount",
    "بدهی": "Payable / Debt",
    "طلب": "Receivable / Credit",
    "وضعیت تسویه:": "Settlement Status:",
    "روش پرداخت:": "Payment Method:",
    "نوع / روش پرداخت:": "Payment Method:",
    "مبلغ دریافتی:": "Amount Received:",
    "مبلغ پرداختی:": "Amount Paid:",
    "مبلغ پرداخت‌شده:": "Amount Paid:",
    "مبلغ پیش‌پرداخت:": "Down Payment:",

    # Incidental Cost Modes (REQ-03)
    "هزینه جانبی:": "Incidental Cost:",
    "هزینه جانبی": "Incidental Cost",
    "تقسیم مساوی": "Equal Split",
    "تقسیم متناسب با ارزش کالا": "Proportional to Item Value",
    "درج در فاکتور بدون افزایش قیمت": "Record on Invoice Only",

    # Ledger Tabs (REQ-01ح)
    "فاکتورها": "Invoices",
    "فاکتورهای خرید": "Invoices",
    "فاکتورهای فروش": "Invoices",
    "اسناد نقدی": "Cash",
    "چک‌ها": "Checks",
    "اقساط": "Installments",

    # Settings Sub-tabs & General Settings (REQ-05ج, REQ-07الف)
    "تنظیمات عمومی و نمایش": "General & Display Settings",
    "تنظیمات عمومی فروش و نمایش": "General & Display Settings",
    "امنیت و رمزنگاری": "Security & Encryption",
    "مدیریت کالاها، خدمات و خروجی‌ها": "Catalog, Services & Exports",
    "تنظیمات مدیریت کالاها": "Product Catalog Settings",
    "تنظیمات مدیریت خدمات": "Service Catalog Settings",
    "تنظیمات زیرمجموعه‌های دسته انتخاب‌شده": "Selected Category Subcategories",
    "رنگ‌های قابل انتخاب کالا": "Selectable Product Colors",
    "تنظیمات خروجی همکار": "Partner Export Settings",
    "تنظیمات خروجی اکسل گزارش‌ها": "Report Excel Export Settings",
    "مدیریت سطوح دسترسی": "Access Levels Management",
    "پایگاه داده و پشتیبان‌گیری": "Database & Backup",
    "نسخه و لایسنس": "Version & License",
    "زبان برنامه:": "Application Language:",
    "قالب تقویم:": "Calendar Format:",
    "قالب ساعت:": "Time Format:",
    "موقعیت زمانی:": "Timezone:",
    "همگام‌سازی خودکار ساعت (NTP):": "Auto NTP Time Sync:",
    "سرور NTP:": "NTP Server:",
    "لینک سرور NTP دلخواه:": "Custom NTP Server:",
    "بررسی و همگام‌سازی اکنون": "Sync Now",
    "درصد سود پیش‌فرض فروشگاه (%):": "Default Store Profit (%):",
    "حداقل موجودی پیش‌فرض کالاها:": "Default Reorder Point:",
    "تعداد صفرهای اضافی قیمت:": "Auto-Append Price Zeros:",
    "حالت باز شدن پنجره:": "Window Startup Mode:",
    "نام فروشگاه:": "Store Name:",
    "شمسی": "Jalali (Solar)",
    "قمری": "Hijri (Lunar)",
    "میلادی": "Gregorian",
    "۲۴ ساعته": "24-Hour",
    "۱۲ ساعته (AM / PM)": "12-Hour (AM / PM)",
    "تمام‌صفحه": "Maximized",
    "پنجره معمولی": "Normal Window",

    # Print / Preview / Export
    "پیش‌نمایش چاپ": "Print Preview",
    "اندازه کاغذ:": "Paper Size:",
    "جهت صفحه:": "Orientation:",
    "عمودی": "Portrait",
    "افقی": "Landscape",
    "− کوچکنمایی": "− Zoom Out",
    "+ بزرگنمایی": "+ Zoom In",
    "تناسب با عرض": "Fit Width",
    "📝 خروجی Word (.docx)": "📝 Export Word (.docx)",
    "📄 ذخیره PDF": "📄 Save PDF",
    "فاکتور فروش": "Sales Invoice",
    "پیش‌فاکتور فروش": "Proforma Invoice",
    "رسید خرید و ثبت محموله": "Purchase & Stock-In Receipt",
    "فاکتور خدمات و تعمیرات": "Service & Repair Invoice",
    "رسید ارتقای کالا": "Hardware Upgrade Receipt",
    "تاریخ چاپ:": "Print Date:",
    "ردیف": "#",
    "شرح کالا": "Item Description",
    "گارانتی": "Warranty",
    "تعداد": "Qty",
    "فی (تومان)": "Unit Price",
    "مبلغ کل (تومان)": "Line Total",
    "توضیحات:": "Notes:",
    "زبان برنامه:": "Language:",
    "موقعیت زمانی (Timezone):": "Timezone:",
    "ساعت اینترنتی (NTP):": "Internet Time (NTP):",
    "همگام‌سازی خودکار ساعت اینترنتی (NTP)": "Auto-sync Internet Time (NTP)",
    "همگام‌سازی اکنون": "Sync Now",
    "جزئیات تسویه و روش پرداخت": "Settlement & Payment Details",
    "نقدی": "Cash",
    "چکی": "Check",
    "اقساطی": "Installment",
    "ترکیبی": "Mixed",
    "تسویه شده": "Settled",
    "تسویه نشده": "Unsettled",
    "تسویه ناقص": "Partial Settlement",
    "در انتظار وصول": "Pending Clearance",
    "در انتظار پرداخت": "Pending Payment",
    "موعد پرداخت": "Due Today",
    "تاخیر در پرداخت": "Overdue",
    "📊 تنظیمات خروجی موجودی همکار": "📊 Partner Inventory Export Settings",
    "تنظیم ستون‌های خروجی موجودی همکار": "Configure Partner Inventory Export Columns",
    "تنظیمات ستون‌های خروجی اکسل گزارش‌ها": "Report Excel Export Column Settings",
    "مدیریت سطوح دسترسی": "Access Level Management",
    "نحوه تسویه": "Settlement Method",
    "سررسید چک": "Check Due Date",
    "وضعیت چک": "Check Status",
    "وضعیت تسویه خرید": "Purchase Settlement Status",
    "نحوه تسویه خرید": "Purchase Settlement Method",
    "سررسید چک خرید": "Purchase Check Due Date",
    "مبلغ پرداخت‌شده به تأمین‌کننده": "Paid to Supplier",
    "سوابق گارانتی فروش": "Sales Warranty History",
    "زمان ثبت محموله": "Batch Created At",
    "آخرین ویرایش محموله": "Batch Updated At",
    "هزینه‌های اضافی محموله": "Batch Extra Costs",
    "هزینه ارتقای واحد": "Unit Upgrade Cost",
    "مشخصات فنی کالا": "Product Technical Specs",
    "مشخصات فنی محموله": "Batch Technical Specs",
    "توضیحات کالا": "Product Description",
    "حد سفارش مجدد": "Reorder Point",
    "تعداد اولیه": "Initial Qty",
    "تعداد فروخته‌شده": "Sold Qty",
    "تعداد مرجوعی": "Returned Qty",
    "موجودی فعلی": "Current Stock",
    "یادداشت محموله": "Batch Notes",
    "قیمت فروش (پیشنهادی)": "Suggested Sell Price",
    "بهای تمام‌شده واحد": "Unit Cost Price",
}

# Build reverse lookup (EN -> FA) for lossless switching back to Persian
_EN_TO_FA: Dict[str, str] = {}
for _fa, _en in TRANSLATIONS_EN.items():
    _EN_TO_FA.setdefault(_en, _fa)


def tr(text: str, lang: Optional[str] = None) -> str:
    """Translate a UI string to the target language ('fa' or 'en')."""
    if not text:
        return text
    target = normalize_language(lang) if lang is not None else get_active_language()
    raw = str(text)
    stripped = raw.strip()
    if target == "en":
        if stripped in TRANSLATIONS_EN:
            return TRANSLATIONS_EN[stripped]
        # Try without trailing colon
        if stripped.endswith((":", "：")):
            base = stripped[:-1].strip()
            if base in TRANSLATIONS_EN:
                res = TRANSLATIONS_EN[base]
                return res if res.endswith(":") else f"{res}:"
            if f"{base}:" in TRANSLATIONS_EN:
                return TRANSLATIONS_EN[f"{base}:"]
        return raw
    # Target is 'fa': restore from EN if needed
    if stripped in _EN_TO_FA:
        return _EN_TO_FA[stripped]
    return raw


def _translate_text_for_lang(original_fa: str, lang: str) -> str:
    if lang == "fa":
        return original_fa
    return tr(original_fa, "en")


def apply_language_to_widget_tree(root, lang: Optional[str] = None) -> None:
    """Recursively apply language and layout direction to a Qt widget tree without losing original keys."""
    from PySide6.QtCore import Qt
    from PySide6.QtWidgets import (
        QAbstractButton,
        QGroupBox,
        QLabel,
        QLineEdit,
        QTabWidget,
        QTableWidget,
        QWidget,
    )

    target = normalize_language(lang) if lang is not None else get_active_language()
    direction = Qt.LeftToRight if target == "en" else Qt.RightToLeft

    try:
        root.setLayoutDirection(direction)
    except Exception:
        pass

    def _sync_prop_text(w, getter, setter, prop_name: str):
        try:
            cur = getter() or ""
            orig = w.property(prop_name)
            if orig is None:
                orig = _EN_TO_FA.get(cur.strip(), cur)
                w.setProperty(prop_name, orig)
            new_val = _translate_text_for_lang(str(orig), target)
            if new_val != cur:
                setter(new_val)
        except Exception:
            pass

    for w in [root] + root.findChildren(QWidget):
        if isinstance(w, (QLabel, QAbstractButton)):
            _sync_prop_text(w, w.text, w.setText, "_i18n_fa_text")
        elif isinstance(w, QGroupBox):
            _sync_prop_text(w, w.title, w.setTitle, "_i18n_fa_title")
        elif isinstance(w, QLineEdit):
            _sync_prop_text(w, w.placeholderText, w.setPlaceholderText, "_i18n_fa_ph")
        elif isinstance(w, QTabWidget):
            orig_tabs = w.property("_i18n_fa_tabs")
            if orig_tabs is None:
                orig_tabs = [w.tabText(i) for i in range(w.count())]
                w.setProperty("_i18n_fa_tabs", orig_tabs)
            for i in range(min(w.count(), len(orig_tabs))):
                w.setTabText(i, _translate_text_for_lang(str(orig_tabs[i]), target))
        elif isinstance(w, QTableWidget):
            orig_hdrs = w.property("_i18n_fa_headers")
            if orig_hdrs is None and w.columnCount() > 0:
                orig_hdrs = [
                    w.horizontalHeaderItem(c).text() if w.horizontalHeaderItem(c) else ""
                    for c in range(w.columnCount())
                ]
                w.setProperty("_i18n_fa_headers", orig_hdrs)
            if isinstance(orig_hdrs, list):
                for c in range(min(w.columnCount(), len(orig_hdrs))):
                    item = w.horizontalHeaderItem(c)
                    if item is not None and orig_hdrs[c]:
                        item.setText(_translate_text_for_lang(str(orig_hdrs[c]), target))
        # Tooltips (skip sidebar items per REQ-07ب)
        try:
            if w.objectName() != "hoverSidebarItem":
                cur_tip = w.toolTip() or ""
                if cur_tip:
                    orig_tip = w.property("_i18n_fa_tip")
                    if orig_tip is None:
                        orig_tip = _EN_TO_FA.get(cur_tip.strip(), cur_tip)
                        w.setProperty("_i18n_fa_tip", orig_tip)
                    w.setToolTip(_translate_text_for_lang(str(orig_tip), target))
        except Exception:
            pass
