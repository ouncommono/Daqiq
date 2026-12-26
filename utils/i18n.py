"""Central bilingual message-ID catalog, accounting glossary, and RTL/LTR UI translator for Daqiq v5.1.6.

Rules (§6.7):
- Default language is Persian (``fa``); English (``en``) is switchable from Settings.
- Consistent accounting glossary across all modules, ledgers, charts, exports, and print.
- Dynamic user/catalogue data from ``default_taxonomy.json`` (categories, subcategories,
  attributes, colors, service types) and technical identifiers (SKU, invoice numbers,
  serial numbers, model names) are intentionally excluded from translation.
"""

from __future__ import annotations

import re
from typing import Any, Dict, Iterable, Optional, Set

LANG_FA = "fa"
LANG_EN = "en"
DEFAULT_LANGUAGE = LANG_FA

# Authoritative 1:1 Message-ID -> {fa, en} catalog (tabs, buttons, forms, accounting glossary, reports, print, licensing)
MESSAGES: Dict[str, Dict[str, str]] = {
    # App & Top Bar
    "app.title_prefix": {"fa": "دقیق", "en": "Daqiq"},
    "app.window_title": {"fa": "دقیق | سیستم جامع مدیریت فروشگاه و حسابداری", "en": "Daqiq | Retail & Accounting Management"},
    "topbar.export_partner": {"fa": "📤 خروجی موجودی همکار", "en": "📤 Partner Inventory Export"},
    "topbar.switch_user": {"fa": "🔑 تغییر کاربر", "en": "🔑 Switch User"},
    "topbar.theme_dark": {"fa": "🌙 حالت تاریک", "en": "🌙 Dark Mode"},
    "topbar.theme_light": {"fa": "☀️ حالت روشن", "en": "☀️ Light Mode"},
    "topbar.table_autosize": {"fa": "↔️ تنظیم عرض ستون‌ها", "en": "↔️ Fit Table Columns"},
    "topbar.table_reset": {"fa": "↔️ بازنشانی عرض ستون‌ها", "en": "↔️ Reset Column Widths"},

    # Main Navigation Tabs
    "tab.dashboard": {"fa": "🏠 داشبورد", "en": "🏠 Dashboard"},
    "tab.products": {"fa": "📦 مدیریت کالاها", "en": "📦 Product Management"},
    "tab.batches": {"fa": "🛒 خرید و محموله‌ها", "en": "🛒 Purchases & Batches"},
    "tab.sales": {"fa": "💰 فروش", "en": "💰 Sales"},
    "tab.proforma": {"fa": "📝 پیش‌فاکتور", "en": "📝 Proforma"},
    "tab.services": {"fa": "🔧 میز خدمات", "en": "🔧 Service Desk"},
    "tab.upgrades": {"fa": "⚡ ارتقای کالا", "en": "⚡ Product Upgrades"},
    "tab.suppliers": {"fa": "🏭 تأمین‌کنندگان", "en": "🏭 Suppliers"},
    "tab.customers": {"fa": "👥 مشتریان", "en": "👥 Customers"},
    "tab.reports": {"fa": "📊 گزارش‌های جامع", "en": "📊 Comprehensive Reports"},
    "tab.charts": {"fa": "📈 گزارش‌های نموداری", "en": "📈 Chart Reports"},
    "tab.employees": {"fa": "👤 مدیریت کاربران", "en": "👤 User Management"},
    "tab.settings": {"fa": "⚙️ تنظیمات", "en": "⚙️ Settings"},

    # Authoritative Accounting & Settlement Glossary
    "acc.settled": {"fa": "تسویه شده", "en": "Settled"},
    "acc.unsettled": {"fa": "تسویه نشده", "en": "Unsettled"},
    "acc.partial": {"fa": "تسویه ناقص", "en": "Partially Settled"},
    "acc.pending_pay": {"fa": "در انتظار پرداخت", "en": "Pending Payment"},
    "acc.pending_clear": {"fa": "در انتظار وصول", "en": "Pending Clearing"},
    "acc.due_now": {"fa": "موعد پرداخت", "en": "Due Now"},
    "acc.overdue": {"fa": "تاخیر در پرداخت", "en": "Overdue"},
    "acc.cleared": {"fa": "وصول شده", "en": "Cleared"},
    "acc.bounced": {"fa": "برگشتی", "en": "Bounced"},
    "acc.markup": {"fa": "تشدید", "en": "Markup"},
    "acc.discount": {"fa": "تخفیف", "en": "Discount"},
    "acc.credit": {"fa": "طلب", "en": "Credit"},
    "acc.debt": {"fa": "بدهی", "en": "Debt"},
    "acc.paid": {"fa": "پرداخت شده", "en": "Paid"},
    "acc.remaining": {"fa": "مانده", "en": "Remaining"},
    "acc.cash": {"fa": "نقدی", "en": "Cash"},
    "acc.check": {"fa": "چکی", "en": "Cheque"},
    "acc.installment": {"fa": "اقساطی", "en": "Installment"},
    "acc.mixed": {"fa": "ترکیبی", "en": "Mixed"},

    # Print / Export Captions (§6.10 exact "چاپ" / "Print")
    "action.print": {"fa": "چاپ", "en": "Print"},
    "action.details": {"fa": "جزئیات", "en": "Details"},
    "action.save_settings": {"fa": "💾 ذخیره تنظیمات", "en": "💾 Save Settings"},
    "action.cancel": {"fa": "انصراف", "en": "Cancel"},
    "action.close": {"fa": "بستن", "en": "Close"},
    "action.check_now": {"fa": "بررسی اکنون", "en": "Check Now"},
    "action.add": {"fa": "افزودن", "en": "Add"},
    "action.edit": {"fa": "ویرایش", "en": "Edit"},
    "action.delete": {"fa": "حذف", "en": "Delete"},
    "action.clear_form": {"fa": "پاک کردن فرم", "en": "Clear Form"},
    "action.add_to_cart": {"fa": "➕ افزودن به فاکتور فعلی", "en": "➕ Add to Current Invoice"},
    "action.cart_items": {"fa": "📋 اقلام فاکتور", "en": "📋 Invoice Items"},

    # Ancillary cost modes
    "extra.equal": {"fa": "تقسیم مساوی", "en": "Equal Split (Per Unit)"},
    "extra.proportional": {"fa": "تقسیم متناسب با ارزش کالا", "en": "Proportional to Item Value"},
    "extra.separate": {"fa": "درج در فاکتور بدون افزایش قیمت", "en": "Invoice-Level Only (No Unit Cost Increase)"},

    # Ledger subtabs (§3.7 exact order)
    "ledger.invoices": {"fa": "فاکتورها", "en": "Invoices"},
    "ledger.cash": {"fa": "نقدی", "en": "Cash"},
    "ledger.checks": {"fa": "چکی", "en": "Cheques"},
    "ledger.installments": {"fa": "اقساطی", "en": "Installments"},
}

# Comprehensive exact Persian -> English phrase map for UI widgets, columns, statuses, dialogs, reports & print
_FA_TO_EN_PHRASES: Dict[str, str] = {
    # Settlement & timing
    "تسویه شده": "Settled",
    "تسویه‌شده": "Settled",
    "تسویه نشده": "Unsettled",
    "تسویه‌نشده": "Unsettled",
    "تسویه ناقص": "Partially Settled",
    "تسویه جزئی": "Partially Settled",
    "در انتظار وصول": "Pending Clearing",
    "در انتظار پرداخت": "Pending Payment",
    "موعد پرداخت": "Due Now",
    "تاخیر در پرداخت": "Overdue",
    "وصول شده": "Cleared",
    "وصول‌شده": "Cleared",
    "برگشتی": "Bounced",
    "تشدید": "Markup",
    "تخفیف": "Discount",
    "طلب": "Credit",
    "بدهی": "Debt",
    "پرداخت شده": "Paid",
    "پرداخت‌شده": "Paid",
    "مانده": "Remaining",
    "مانده حساب": "Account Balance",
    "نقدی": "Cash",
    "چکی": "Cheque",
    "اقساطی": "Installment",
    "ترکیبی": "Mixed",

    # Exact print button (§6.10)
    "چاپ": "Print",
    "چاپ نهایی": "Print",
    "پیش‌نمایش چاپ": "Print Preview",
    "پیش‌نمایش و چاپ سیاه‌وسفید A4 / A5 ردیف‌های انتخاب‌شده": "B&W A4 / A5 print preview for selected rows",
    "تغییر به پوسته روشن برنامه": "Switch to light theme",
    "تغییر به پوسته تاریک برنامه": "Switch to dark theme",
    "بازگردانی عرض ستون‌های تمام جدول‌ها به اندازه پیش‌فرض": "Reset all table column widths to default",
    "تنظیم خودکار عرض ستون‌ها متناسب با محتوای تمام جدول‌ها": "Auto-fit all table column widths to content",
    "اندازه کاغذ:": "Paper Size:",
    "جهت صفحه:": "Orientation:",
    "عمودی": "Portrait",
    "افقی": "Landscape",
    "بستن": "Close",
    "− کوچکنمایی": "- Zoom Out",
    "+ بزرگنمایی": "+ Zoom In",
    "تناسب با عرض": "Fit Width",
    "📝 خروجی Word (.docx)": "📝 Export Word (.docx)",
    "📄 ذخیره PDF": "📄 Save PDF",

    # Common buttons
    "جزئیات": "Details",
    "پاک کردن فرم": "Clear Form",
    "افزودن": "Add",
    "ویرایش": "Edit",
    "حذف": "Delete",
    "تغییر نام": "Rename",
    "انصراف": "Cancel",
    "ذخیره": "Save",
    "تأیید": "Confirm",
    "بررسی اکنون": "Check Now",
    "بازنشانی به پیش‌فرض": "Reset to Default",
    "بازنشانی پیش‌فرض": "Reset Default",
    "انتخاب همه": "Select All",
    "لغو انتخاب همه": "Deselect All",
    "⬆️ انتقال به بالا": "⬆️ Move Up",
    "⬇️ انتقال به پایین": "⬇️ Move Down",
    "➕ افزودن کالای جدید": "➕ Add New Product",
    "✏️ ویرایش کالا": "✏️ Edit Product",
    "🗑️ حذف کالا": "🗑️ Delete Product",
    "✅ ثبت خرید": "✅ Record Purchase",
    "✏️ ویرایش خرید": "✏️ Edit Purchase",
    "🗑️ حذف خرید": "🗑️ Delete Purchase",
    "✅ ثبت فروش": "✅ Record Sale",
    "✏️ ویرایش فروش": "✏️ Edit Sale",
    "🗑️ حذف فروش": "🗑️ Delete Sale",
    "✅ ثبت پیش‌فاکتور": "✅ Record Proforma",
    "✏️ ویرایش پیش‌فاکتور": "✏️ Edit Proforma",
    "🗑️ حذف پیش‌فاکتور": "🗑️ Delete Proforma",
    "✅ ثبت فاکتور خدمات": "✅ Record Service Invoice",
    "✏️ ویرایش فاکتور خدمات": "✏️ Edit Service Invoice",
    "🗑️ حذف فاکتور خدمات": "🗑️ Delete Service Invoice",
    "✅ ثبت ارتقای جدید": "✅ Record Upgrade",
    "✏️ ویرایش ارتقا": "✏️ Edit Upgrade",
    "🗑️ حذف ارتقا": "🗑️ Delete Upgrade",
    "➕ افزودن تأمین‌کننده": "➕ Add Supplier",
    "✏️ ویرایش تأمین‌کننده": "✏️ Edit Supplier",
    "🗑️ حذف تأمین‌کننده": "🗑️ Delete Supplier",
    "➕ افزودن مشتری": "➕ Add Customer",
    "✏️ ویرایش مشتری": "✏️ Edit Customer",
    "🗑️ حذف مشتری": "🗑️ Delete Customer",
    "➕ افزودن کاربر جدید": "➕ Add New User",
    "✏️ ویرایش کاربر": "✏️ Edit User",
    "🗑️ حذف کاربر": "🗑️ Delete User",
    "➕ افزودن به فاکتور فعلی": "➕ Add to Current Invoice",
    "📋 اقلام فاکتور": "📋 Invoice Items",
    "💾 ذخیره تنظیمات": "💾 Save Settings",

    # Navigation tabs
    "🏠 داشبورد": "🏠 Dashboard",
    "📦 مدیریت کالاها": "📦 Product Management",
    "🛒 خرید و محموله‌ها": "🛒 Purchases & Batches",
    "💰 فروش": "💰 Sales",
    "📝 پیش‌فاکتور": "📝 Proforma",
    "🔧 میز خدمات": "🔧 Service Desk",
    "⚡ ارتقای کالا": "⚡ Product Upgrades",
    "🏭 تأمین‌کنندگان": "🏭 Suppliers",
    "👥 مشتریان": "👥 Customers",
    "📊 گزارش‌های جامع": "📊 Comprehensive Reports",
    "📈 گزارش‌های نموداری": "📈 Chart Reports",
    "👤 مدیریت کاربران": "👤 User Management",
    "⚙️ تنظیمات": "⚙️ Settings",

    # Subtabs
    "فاکتورها": "Invoices",
    "اقساطی": "Installments",
    "چکی": "Cheques",
    "نقدی": "Cash",
    "🧾 ثبت فاکتور خدمات برای مشتری": "🧾 Service Invoice Entry",
    "🛠️ تعریف و مدیریت فهرست خدمات": "🛠️ Service Catalogue Management",
    "🏭 مدیریت و فهرست تأمین‌کنندگان": "🏭 Supplier Directory",
    "📑 سوابق خرید، اقساط و چک‌های تأمین‌کنندگان": "📑 Supplier Ledger, Cheques & Installments",
    "👥 فهرست و ثبت مشتریان": "👥 Customer Directory",
    "📅 دفتر اقساط، فاکتورها و چک‌ها": "📅 Customer Ledger, Cheques & Installments",
    "👥 مدیریت حساب کاربران": "👥 User Accounts",
    "📊 عملکرد کاربران": "📊 User Performance",
    "🎨 عمومی و نمایش": "🎨 General & Display",
    "🔐 امنیت و رمز عبور": "🔐 Security & Password",
    "📦 کالاها، خدمات و دسترسی‌ها": "📦 Catalog, Services & Permissions",
    "💾 پایگاه داده و پشتیبان‌گیری": "💾 Database & Backup",
    "ℹ️ نسخه و لایسنس": "ℹ️ Version & License",
    "👤 سیاست ورود کارکنان": "👤 Staff Login Policy",
    "🛡️ رمزنگاری پایگاه داده (SQLCipher)": "🛡️ Database Encryption (SQLCipher)",
    "🛠️ مدیریت خدمات": "🛠️ Service Types",
    "📊 تنظیمات خروجی موجودی همکار": "📊 Partner Export Settings",
    "📑 تنظیمات خروجی اکسل گزارش‌ها": "📑 Report Excel Export Settings",
    "🔐 مدیریت سطوح دسترسی": "🔐 Access Level Permissions",
    "🗄️ پایگاه داده و اتصال": "🗄️ Database & Connection",
    "♻️ پشتیبان‌گیری و بازیابی": "♻️ Backup & Restore",

    # Dashboard & Common Headers
    "فروش امروز (تومان)": "Today's Sales (Toman)",
    "سود فروش امروز (تومان)": "Today's Sales Profit (Toman)",
    "تعداد فروش امروز": "Today's Sales Count",
    "خرید امروز (تومان)": "Today's Purchases (Toman)",
    "کل موجودی انبار (عدد)": "Total Inventory (Units)",
    "کالاهای کم‌موجود": "Low-Stock Items",
    "بدهی به تأمین‌کنندگان": "Supplier Payables",
    "سود خدمات امروز": "Today's Service Profit",
    "مطالبات مشتریان و اقساط": "Customer Receivables",
    "اقساط سررسید گذشته": "Overdue Installments",
    "چک‌های مشتریان در انتظار وصول": "Pending Customer Cheques",
    "چک‌های پرداختی در انتظار وصول": "Pending Payable Cheques",
    "⚠️ هشدار موجودی (کالاهای نیازمند خرید مجدد)": "⚠️ Low Stock Alerts",
    "👥 عملکرد فروشندگان": "👥 Seller Performance",

    # Ancillary cost modes
    "تقسیم مساوی": "Equal Split (Per Unit)",
    "تقسیم متناسب با ارزش کالا": "Proportional to Item Value",
    "درج در فاکتور بدون افزایش قیمت": "Invoice-Level Only (No Unit Cost Increase)",

    # Common column headers across reports & tables
    "شناسه": "ID",
    "ردیف": "Row",
    "کد کالا": "Product Code",
    "نام کالا": "Product Name",
    "دسته‌بندی": "Category",
    "زیرمجموعه": "Subcategory",
    "برند": "Brand",
    "مدل": "Model",
    "برند و مدل": "Brand & Model",
    "شماره سریال": "Serial Number",
    "تعداد": "Qty",
    "تعداد اولیه": "Initial Qty",
    "تعداد فروخته‌شده": "Sold Qty",
    "تعداد مرجوعی": "Returned Qty",
    "موجودی فعلی": "Current Stock",
    "موجودی کل": "Total Stock",
    "قیمت خرید واحد": "Unit Purchase Price",
    "قیمت پیشنهادی واحد": "Proposed Unit Price",
    "قیمت فروش واحد": "Actual Sale Unit Price",
    "قیمت واحد پیش فاکتور": "Proforma Unit Price",
    "بهای تمام‌شده واحد": "Unit Cost Price",
    "هزینه جانبی": "Ancillary Cost",
    "مبلغ دریافتی": "Amount Received",
    "مبلغ پرداختی": "Amount Paid",
    "مبلغ پرداخت شده": "Paid Amount",
    "مبلغ پیش پرداخت": "Down Payment",
    "تاریخ ثبت / ایجاد": "Created At",
    "تاریخ ایجاد": "Created Date",
    "تاریخ ویرایش": "Updated At",
    "آخرین ویرایش": "Last Updated",
    "تاریخ تراکنش": "Transaction Date",
    "وضعیت تسویه": "Settlement Status",
    "وضعیت زمان‌بندی": "Timing Status",
    "تلفن": "Phone",
    "شماره تماس": "Phone",
    "تلفن تماس": "Phone",
    "یادداشت": "Notes",
    "توضیحات": "Notes",

    # Settings & NTP labels
    "تنظیمات عمومی فروش و نمایش": "General Sales & Display Settings",
    "زبان برنامه (Language):": "Application Language:",
    "درصد سود پیش‌فرض فروشگاه (%):": "Default Profit Margin (%):",
    "حداقل موجودی پیش‌فرض کالاها:": "Default Reorder Point:",
    "تعداد صفرهای اضافی قیمت:": "Extra Price Zeros:",
    "حالت باز شدن پنجره:": "Window Mode:",
    "نام فروشگاه:": "Store Name:",
    "قالب تقویم (نمایشی):": "Calendar Format (Display):",
    "قالب ساعت (نمایشی):": "Time Format (Display):",
    "منطقه زمانی نمایش (ساعت و گزارش‌ها):": "Display Timezone (Clock & Reports):",
    "منطقه زمانی پیش‌فرض تراکنش‌ها (فقط رکوردهای جدید):": "Default Business / Due Timezone (New Records Only):",
    "منطقه زمانی نمایش / پیش‌فرض جدید:": "Display / Default Business Timezone:",
    "ساعت شبکه (NTP):": "Network Time (NTP):",
    "سرور ارجح / بررسی اکنون:": "Preferred NTP Server / Check Now:",
    "فهرست سرورهای NTP:": "NTP Server List:",
    "وضعیت NTP:": "NTP Status:",

    # Comprehensive Reports titles (REPORT_AVAILABLE_COLUMNS)
    "همه (گزارش جامع خرید، فروش و خدمات)": "All (Comprehensive Purchases, Sales & Services Report)",
    "۱. گزارش جامع فروش": "1. Comprehensive Sales Report",
    "۱. گزارش کامل تمام فروش‌ها": "1. Complete Sales Report",
    "۲. گزارش کامل تمام خریدها (محموله‌ها)": "2. Complete Purchases (Batches) Report",
    "۳. گزارش موجودی فعلی کالاها": "3. Current Inventory Stock Report",
    "۴. گزارش موجودی و سود به تفکیک محموله": "4. Stock & Profit by Batch Report",
    "۵. گزارش سود تجمعی هر کالا": "5. Cumulative Profit by Product Report",
    "۶. گزارش سود و عملکرد هر محموله": "6. Profit & Performance by Batch Report",
    "۷. گزارش جامع عملکرد هر کاربر / فروشنده": "7. Comprehensive User / Seller Performance Report",
    "۸. گزارش کالاهای کم‌موجود (نیازمند خرید)": "8. Low-Stock Items (Reorder Needed) Report",
    "۹. گزارش بدهی به تأمین‌کنندگان": "9. Supplier Payables Report",
    "۱۰. گزارش فاکتورهای تسویه‌نشده (طلب و بدهی)": "10. Unsettled Invoices (Credits & Debts) Report",
    "۱۱. گزارش تخفیف‌ها و تشدیدهای فروش": "11. Sales Discounts & Markups Report",
    "۱۲. گزارش کامل خدمات انجام‌شده": "12. Complete Performed Services Report",
    "۱۳. گزارش اقساط و بدهی مشتریان": "13. Customer Installments & Debts Report",
    "۱۴. گزارش عملکرد بازه‌ای کاربران": "14. Period User Performance Report",
    "۱۵. گزارش پیش‌فاکتورها": "15. Proforma Invoices Report",
    "۱۶. گزارش اقساط تأمین‌کنندگان": "16. Supplier Installments Report",

    # Complete report & system columns (REPORT_AVAILABLE_COLUMNS + ALL_SYSTEM_COLUMNS)
    "زمان ثبت": "Record Created At",
    "نوع عملیات": "Operation Type",
    "شماره فاکتور / محموله": "Invoice / Batch No.",
    "تاریخ و ساعت": "Date & Time",
    "کد کالا / خدمت": "Product / Service Code",
    "برند و مدل / عنوان": "Brand & Model / Title",
    "مشخصات کالا": "Product Specs",
    "مشخصات فنی": "Technical Specs",
    "مشخصات فنی / توضیحات": "Technical Specs / Notes",
    "کاربر ثبت‌کننده": "Recorded By",
    "مشتری / تأمین‌کننده": "Customer / Supplier",
    "طرف حساب (مشتری / تأمین‌کننده)": "Counterparty (Customer / Supplier)",
    "مسئول / کاربر": "Operator / User",
    "مبلغ واحد (تومان)": "Unit Amount (Toman)",
    "تخفیف (تومان)": "Discount (Toman)",
    "تشدید (تومان)": "Markup (Toman)",
    "طلب (تومان)": "Credit (Toman)",
    "بدهی (تومان)": "Debt (Toman)",
    "پرداخت شده (تومان)": "Paid (Toman)",
    "پرداخت‌شده (تومان)": "Paid (Toman)",
    "مانده (تومان)": "Remaining (Toman)",
    "بهای تمام‌شده / هزینه جانبی": "Unit Cost / Ancillary Cost",
    "مبلغ کل (تومان)": "Total Amount (Toman)",
    "سود خالص (تومان)": "Net Profit (Toman)",
    "نحوه تسویه": "Settlement Method",
    "سررسید چک": "Cheque Due Date",
    "وضعیت چک": "Cheque Status",
    "شناسه فاکتور فروش": "Sales Invoice ID",
    "شناسه فاکتور تأمین‌کننده": "Supplier Invoice ID",
    "شناسه فاکتور خرید": "Purchase Invoice ID",
    "شناسه فاکتور خدمت": "Service Invoice ID",
    "شناسه پیش‌فاکتور": "Proforma ID",
    "شناسه محموله": "Batch ID",
    "کد محموله": "Batch Code",
    "کد خدمت": "Service Code",
    "نوع خدمت": "Service Type",
    "عنوان خدمت": "Service Title",
    "عنوان کالا": "Product Title",
    "تاریخ و ساعت فروش": "Sale Date & Time",
    "تاریخ فروش": "Sale Date",
    "تاریخ خرید": "Purchase Date",
    "تاریخ": "Date",
    "تاریخ سررسید": "Due Date",
    "تاریخ اعتبار": "Valid Until",
    "فروشنده": "Seller",
    "مسئول خرید": "Buyer",
    "تأمین‌کننده": "Supplier",
    "نام مشتری": "Customer Name",
    "مشتری": "Customer",
    "شماره تماس مشتری": "Customer Phone",
    "تلفن مشتری": "Customer Phone",
    "نام تأمین‌کننده": "Supplier Name",
    "تلفن تأمین‌کننده": "Supplier Phone",
    "سود واحد": "Unit Profit",
    "سود هر واحد": "Unit Profit",
    "سود کل": "Total Profit",
    "مبلغ کل فاکتور": "Invoice Total",
    "گارانتی": "Warranty",
    "گارانتی و انقضا": "Warranty & Expiry",
    "رنگ‌ها": "Colors",
    "هزینه جانبی سهم ردیف": "Line Ancillary Share",
    "تخفیف واحد": "Unit Discount",
    "تخفیف کل": "Total Discount",
    "تشدید واحد": "Unit Markup",
    "تشدید کل": "Total Markup",
    "نوع تعدیل قیمت": "Price Adjustment Type",
    "درصد اثر بر قیمت (%)": "Price Impact (%)",
    "ثبت‌کننده / پذیرش": "Intake / Recorded By",
    "کارشناس / تکنسین": "Technician / Specialist",
    "تعرفه مرجع واحد": "Reference Unit Tariff",
    "تعرفه مرجع": "Reference Tariff",
    "اجرت واحد": "Unit Service Fee",
    "اجرت کل (تومان)": "Total Service Fee (Toman)",
    "اجرت دریافتی": "Received Fee",
    "هزینه جانبی خدمت": "Service Ancillary Cost",
    "دریافتی خدمت": "Service Received",
    "مانده طلب خدمت": "Service Remaining",
    "وضعیت تسویه خدمت": "Service Settlement Status",
    "نحوه تسویه خدمت": "Service Settlement Method",
    "سود خالص خدمت": "Net Service Profit",
    "شرح خدمت": "Service Description",
    "تعداد خرید": "Purchased Qty",
    "تعداد فروش": "Sold Qty",
    "هزینه جانبی کل": "Total Ancillary Cost",
    "هزینه ارتقا واحد": "Unit Upgrade Cost",
    "قیمت فروش پیشنهادی": "Proposed Sale Price",
    "درصد سود (%)": "Profit Margin (%)",
    "بهای کل محموله (تومان)": "Total Batch Cost (Toman)",
    "رنگ‌های محموله": "Batch Colors",
    "حداقل موجودی": "Minimum Stock",
    "وضعیت موجودی": "Stock Status",
    "ارزش ریالی موجودی (تومان)": "Inventory Valuation (Toman)",
    "سود محقق‌شده (تومان)": "Realized Profit (Toman)",
    "کل تعداد خریداری‌شده": "Total Purchased Qty",
    "کل تعداد فروخته‌شده": "Total Sold Qty",
    "میانگین بهای تمام‌شده": "Average Unit Cost",
    "میانگین قیمت فروش": "Average Sale Price",
    "کل درآمد فروش (تومان)": "Total Sales Revenue (Toman)",
    "سود ناخالص تجمعی (تومان)": "Cumulative Gross Profit (Toman)",
    "موجودی باقی‌مانده": "Remaining Stock",
    "کل بهای تمام‌شده محموله": "Total Batch Cost",
    "کل درآمد حاصل از فروش": "Total Sales Revenue",
    "سود محقق‌شده فعلی": "Current Realized Profit",
    "سود بالقوه موجودی باقی‌مانده": "Potential Remaining Stock Profit",
    "کل سود پیش‌بینی‌شده محموله": "Total Projected Batch Profit",
    "درصد بازدهی سرمایه (%)": "ROI (%)" ,
    "حداقل موجودی (حد سفارش)": "Reorder Point",
    "کسری موجودی": "Stock Shortage",
    "وضعیت": "Status",
    "شناسه کاربر": "User ID",
    "نام کاربر / همکار": "User / Staff Name",
    "نام کاربر": "User Name",
    "نقش سازمانی": "Role",
    "نقش": "Role",
    "تعداد فاکتورهای فروش": "Sales Invoices Count",
    "تعداد فاکتور فروش": "Sales Invoices",
    "تعداد اقلام فروخته‌شده": "Items Sold Qty",
    "تعداد اقلام فروش": "Items Sold",
    "مبلغ کل فروش (تومان)": "Total Sales (Toman)",
    "جمع فروش (تومان)": "Sales Sum (Toman)",
    "سود حاصل از فروش (تومان)": "Sales Profit (Toman)",
    "سود فروش (تومان)": "Period Sales Profit (Toman)",
    "تعداد خدمات ثبت‌شده": "Recorded Services",
    "تعداد خدمات": "Services Count",
    "درآمد خدمات (تومان)": "Service Revenue (Toman)",
    "سود خالص خدمات (تومان)": "Net Service Profit (Toman)",
    "سود خدمات (تومان)": "Service Profit (Toman)",
    "تعداد ارتقا": "Upgrades Count",
    "درآمد ارتقا (تومان)": "Upgrade Revenue (Toman)",
    "اقساط وصول‌شده (تومان)": "Collected Installments (Toman)",
    "مجموع سودآوری برای فروشگاه (تومان)": "Total Store Profitability (Toman)",
    "مجموع سودآوری (تومان)": "Total Profitability (Toman)",
    "نوع فاکتور": "Invoice Type",
    "شناسه قسط": "Installment ID",
    "شماره فاکتور": "Invoice No.",
    "شماره قسط": "Installment No.",
    "مبلغ قسط (تومان)": "Installment Amount (Toman)",
    "قسط اول هنگام خرید": "First Installment at Purchase",
    "تعداد اقلام": "Items Count",
    "هزینه جانبی (تومان)": "Ancillary Cost (Toman)",
    "جمع کل (تومان)": "Grand Total (Toman)",
    "شماره قبض خدمت": "Service Ticket No.",
    "تاریخ و ساعت خدمت": "Service Date & Time",
    "تعداد فروش محموله": "Batch Sold Qty",
    "موجودی فعلی محموله": "Batch Current Stock",
    "درصد سود (%) محموله": "Batch Margin (%)",
    "وضعیت تسویه خرید": "Purchase Settlement Status",
    "پرداخت‌شده خرید": "Purchase Paid",
    "مانده بدهی خرید": "Purchase Remaining Debt",
    "مشخصات فنی محموله": "Batch Technical Specs",
    "نحوه تسویه خرید": "Purchase Settlement Method",
    "سررسید چک خرید": "Purchase Cheque Due Date",
    "وضعیت چک خرید": "Purchase Cheque Status",
    "قیمت پیشنهادی واحد فروش": "Proposed Sale Unit Price",
    "بهای تمام‌شده واحد فروش": "Sold Unit Cost",
    "سود کل فروش": "Total Sale Profit",
    "دریافتی فروش": "Sale Received",
    "وضعیت تسویه فروش": "Sale Settlement Status",
    "نحوه تسویه فروش": "Sale Settlement Method",
    "سررسید چک فروش": "Sale Cheque Due Date",
    "وضعیت چک فروش": "Sale Cheque Status",
    "شماره سریال فروخته‌شده": "Sold Serial Number",
    "مشخصات فنی فروخته‌شده": "Sold Technical Specs",
    "رنگ‌های فروخته‌شده": "Sold Colors",

    # Emoji-variant tabs, buttons & table headers synced with main.py
    "🔧 ارتقای کالا": "🔧 Product Upgrades",
    "🔧 ثبت ارتقای جدید": "🔧 Record New Upgrade",
    "🗑️ حذف ارتقا و بازگردانی موجودی": "🗑️ Delete Upgrade & Restore Stock",
    "🤝 مشتریان": "🤝 Customers",
    "📑 گزارش‌های جامع": "📑 Comprehensive Reports",
    "📊 گزارش‌های نموداری": "📊 Chart Reports",
    "افزودن به پیش‌فاکتور": "Add to Proforma",
    "💵 ثبت پرداخت نقدی": "💵 Record Cash Payment",
    "✅ نهایی‌سازی نقدی زمان‌بندی‌شده": "✅ Finalize Scheduled Cash",
    "❌ لغو موعد": "❌ Cancel Scheduled Cash",
    "↩️ ابطال / برگشت پرداخت": "↩️ Reverse / Void Payment",
    "✅ وصول شد": "✅ Mark Cleared",
    "❌ برگشت خورد": "❌ Mark Bounced",
    "⏳ در انتظار وصول": "⏳ Mark Pending Clearing",
    "🔄 جبران چک برگشتی": "🔄 Recover Bounced Cheque",
    "✅ ثبت پرداخت قسط تأمین‌کننده": "✅ Record Supplier Installment Payment",
    "✅ ثبت پرداخت قسط": "✅ Record Installment Payment",
    "📥 خروجی اکسل از این گزارش": "📥 Export Report to Excel",
    "🔄 بروزرسانی نمودار": "🔄 Refresh Chart",
    "🖼️ ذخیره تصویر PNG": "🖼️ Save PNG Image",
    "🔄 بروزرسانی": "🔄 Refresh",
    "📤 خروجی اکسل": "📤 Export Excel",
    "🔑 تغییر / حذف رمز عبور": "🔑 Change / Remove Password",
    "➕ ایجاد گزارش جدید": "➕ Create New Report",
    "✏️ تغییر نام گزارش": "✏️ Rename Report",
    "🗑️ حذف گزارش": "🗑️ Delete Report",
    "✏️ ویرایش لیست گزارش": "✏️ Edit Report Columns",
    "کد محموله کالا": "Product Batch Code",
    "تعداد کالا": "Product Qty",
    "کد محموله قطعه مصرفی": "Part Batch Code",
    "تعداد کل قطعه مصرفی": "Part Total Qty",
    "بهای واحد قطعه": "Unit Part Cost",
    "مشخصات قبلی": "Previous Specs",
    "مشخصات جدید": "New Specs",
    "تاریخ ارتقا": "Upgrade Date",
    "مسئول ارتقا": "Upgrade Technician",
    "وضعیت کسر موجودی": "Stock Deduction Status",
    "شناسه رویداد": "Event ID",
    "نوع / وضعیت": "Type / Status",
    "مبلغ (تومان)": "Amount (Toman)",
    "موعد / زمان‌بندی": "Due / Timing",
    "اپراتور": "Operator",
    "کد پیگیری": "Reference Code",
    "شناسه چک": "Cheque ID",
    "شماره چک": "Cheque No.",
    "مبلغ چک (تومان)": "Cheque Amount (Toman)",
    "زمان‌بندی وصول": "Clearing Timing",
    "تاریخ وصول": "Clearing Date",
    "پرداختی (تومان)": "Amount Paid (Toman)",
    "مانده قسط (تومان)": "Installment Remaining (Toman)",
    "تاریخ پرداخت": "Payment Date",
    "مانده و جهت حساب": "Balance & Direction",
    "زمان‌بندی پرداخت": "Payment Timing",
    "سطح دسترسی": "Access Level",
    "دارای رمز عبور": "Password Set",
    "وضعیت فعالیت": "Active Status",
    "آخرین ورود": "Last Login",
    "جزییات تسویه و مؤلفه‌های پرداخت": "Settlement & Payment Details",
    # Settings & preset combos
    "شمسی": "Jalali (Solar)",
    "قمری": "Hijri (Lunar)",
    "میلادی": "Gregorian",
    "۲۴ ساعته": "24-Hour",
    "۱۲ ساعته (AM / PM)": "12-Hour (AM / PM)",
    "همه زمان‌ها": "All Time",
    "امروز": "Today",
    "هفته گذشته": "Past Week",
    "یک ماه گذشته": "Past Month",
    "سال گذشته": "Past Year",
    "بازه دستی": "Custom Range",
    "خودکار (اولویت سرورهای داخلی ایران)": "Auto (Iran Primary Priority)",
    "تومان": "Toman",
}

for _mid, _pair in MESSAGES.items():
    _fa = _pair.get("fa", "").strip()
    _en = _pair.get("en", "").strip()
    if _fa and _en and _fa not in _FA_TO_EN_PHRASES:
        _FA_TO_EN_PHRASES[_fa] = _en

_EN_TO_FA_PHRASES: Dict[str, str] = {}
for _fa, _en in _FA_TO_EN_PHRASES.items():
    if _en not in _EN_TO_FA_PHRASES:
        _EN_TO_FA_PHRASES[_en] = _fa


def normalize_language(lang: Optional[str]) -> str:
    raw = str(lang or DEFAULT_LANGUAGE).strip().lower()
    return LANG_EN if raw in ("en", "english", "en-us", "en_us") else LANG_FA


def t(message_id: str, lang: Optional[str] = None, **kwargs: Any) -> str:
    """Resolve message by canonical ID in active language (`fa` default or `en`)."""
    clean_lang = normalize_language(lang)
    entry = MESSAGES.get(message_id)
    if not entry:
        text = message_id
    else:
        text = entry.get(clean_lang) or entry.get(LANG_FA) or message_id
    if kwargs:
        try:
            text = text.format(**kwargs)
        except Exception:
            pass
    return text


def translate_ui_text(
    text: Optional[str],
    target_lang: str,
    *,
    excluded_values: Optional[Iterable[str]] = None,
) -> str:
    """Translate an app-owned caption/header/label deterministically while preserving taxonomy & SKUs."""
    raw = "" if text is None else str(text)
    stripped = raw.strip()
    if not stripped:
        return raw
    lang = normalize_language(target_lang)
    if excluded_values:
        excl = {str(x).strip() for x in excluded_values if str(x or "").strip()}
        if stripped in excl:
            return raw

    # Never translate pure codes, SKUs, invoice/serial numbers, or numbers
    if re.fullmatch(r"[A-Za-z0-9\-_.:/+,%\s]+", stripped):
        if lang == LANG_FA and stripped in _EN_TO_FA_PHRASES:
            return _EN_TO_FA_PHRASES[stripped]
        if lang == LANG_EN:
            return raw

    if lang == LANG_EN:
        if stripped in _FA_TO_EN_PHRASES:
            return _FA_TO_EN_PHRASES[stripped]
        if stripped.endswith(":") and stripped[:-1].strip() in _FA_TO_EN_PHRASES:
            return _FA_TO_EN_PHRASES[stripped[:-1].strip()] + ":"
        return raw

    # lang == LANG_FA (restore canonical Persian if switched back from English)
    if stripped in _EN_TO_FA_PHRASES:
        return _EN_TO_FA_PHRASES[stripped]
    if stripped.endswith(":") and stripped[:-1].strip() in _EN_TO_FA_PHRASES:
        return _EN_TO_FA_PHRASES[stripped[:-1].strip()] + ":"
    return raw


def register_dynamic_pair(fa_text: str, en_text: str) -> None:
    """Register additional deterministic Persian/English UI caption pairs."""
    fa = str(fa_text or "").strip()
    en = str(en_text or "").strip()
    if fa and en:
        _FA_TO_EN_PHRASES[fa] = en
        _EN_TO_FA_PHRASES.setdefault(en, fa)


def collect_taxonomy_exclusions(catalog_config: Optional[Dict[str, Any]]) -> Set[str]:
    """Return set of taxonomy terms from default_taxonomy.json/DB that MUST NEVER be translated."""
    excl: Set[str] = set()
    if not isinstance(catalog_config, dict):
        return excl
    for cat in catalog_config.get("categories") or []:
        if cat:
            excl.add(str(cat).strip())
    for vals in (catalog_config.get("subcategories") or {}).values():
        if isinstance(vals, list):
            for v in vals:
                if v:
                    excl.add(str(v).strip())
    for defs in (catalog_config.get("attributes") or {}).values():
        if isinstance(defs, list):
            for d in defs:
                if isinstance(d, dict):
                    if d.get("name"):
                        excl.add(str(d["name"]).strip())
                    for v in d.get("values") or []:
                        if v:
                            excl.add(str(v).strip())
    for col in catalog_config.get("colors") or []:
        if col:
            excl.add(str(col).strip())
    for st in catalog_config.get("service_types") or []:
        if st:
            excl.add(str(st).strip())
    return excl
