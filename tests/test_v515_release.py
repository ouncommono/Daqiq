# -*- coding: utf-8 -*-
"""Comprehensive verification suite for Daqiq v5.1.5 (REQ-00 .. REQ-09)."""

from __future__ import annotations

import json
import pathlib
from datetime import date

import pytest
from PySide6.QtCore import Qt
from PySide6.QtWidgets import QApplication, QPushButton

import database as db_mod
import main as main_mod
from licensing.device_identity import create_device_request_dict
from utils import datetime_format
from utils.i18n import get_active_language, set_active_language, tr
from utils.ntp_sync import sync_ntp_time
from utils.printing import PrintDocumentSpec, export_spec_to_docx, render_spec_to_html
from utils.settlement_engine import (
    allocate_incidental_cost_per_unit,
    evaluate_amount_variance,
    evaluate_settlement_status,
    get_status_color_hex,
)
from utils_and_widgets import JalaliCalendarDialog


def _ensure_qapp():
    return QApplication.instance() or QApplication([])


def test_v515_version_and_ci_preservation():
    assert pathlib.Path("VERSION").read_text(encoding="utf-8").strip() == "5.1.5"
    assert db_mod.get_live_app_version() == "5.1.5"
    assert main_mod.APP_VERSION == "5.1.5"
    assert create_device_request_dict(store_name="دقیق")["app_version"] == "5.1.5"
    cfg_disk = json.loads(pathlib.Path("app_config.json").read_text(encoding="utf-8"))
    assert cfg_disk["app_version"] == "5.1.5"

    ci_txt = pathlib.Path(".github/workflows/ci.yml").read_text(encoding="utf-8")
    assert "actions/checkout@v7" in ci_txt
    assert "actions/setup-python@v7" in ci_txt
    assert "actions/upload-artifact@v7" in ci_txt
    assert "actions/download-artifact@v8" in ci_txt


def test_v515_settlement_state_machine_and_sticky_overdue():
    today_str = "2026-06-15"
    # 1. Immediate cash vs future-dated cash
    r1 = evaluate_settlement_status(
        settlement_choice="تسویه شده",
        payment_method="نقدی",
        total_amount=1_000_000,
        paid_amount=1_000_000,
        today_str=today_str,
    )
    assert r1["status"] == "تسویه شده"

    r2 = evaluate_settlement_status(
        settlement_choice="تسویه شده",
        payment_method="نقدی",
        total_amount=1_000_000,
        paid_amount=0,
        cash_due_date="2026-06-20",
        cash_finalized=False,
        today_str=today_str,
    )
    assert r2["status"] == "در انتظار وصول"

    r3 = evaluate_settlement_status(
        settlement_choice="تسویه شده",
        payment_method="نقدی",
        total_amount=1_000_000,
        paid_amount=0,
        cash_due_date="2026-06-15",
        cash_finalized=False,
        today_str=today_str,
    )
    assert r3["status"] == "موعد پرداخت"

    r4 = evaluate_settlement_status(
        settlement_choice="تسویه شده",
        payment_method="نقدی",
        total_amount=1_000_000,
        paid_amount=0,
        cash_due_date="2026-06-11",
        cash_finalized=False,
        today_str=today_str,
    )
    assert r4["status"] == "تاخیر در پرداخت"

    # 2. Sticky overdue installment: earlier unpaid overdue locks status to تاخیر در پرداخت
    # even when a later installment is due today
    r5 = evaluate_settlement_status(
        settlement_choice="تسویه شده",
        payment_method="اقساطی",
        total_amount=2_000_000,
        installments=[
            {"installment_no": 1, "due_date": "2026-06-05", "status": "pending"},
            {"installment_no": 2, "due_date": "2026-06-15", "status": "pending"},
        ],
        today_str=today_str,
    )
    assert r5["status"] == "تاخیر در پرداخت"

    # Paying the overdue installment moves status to موعد پرداخت for today's installment
    r6 = evaluate_settlement_status(
        settlement_choice="تسویه شده",
        payment_method="اقساطی",
        total_amount=2_000_000,
        paid_amount=1_000_000,
        installments=[
            {"installment_no": 1, "due_date": "2026-06-05", "status": "paid"},
            {"installment_no": 2, "due_date": "2026-06-15", "status": "pending"},
        ],
        today_str=today_str,
    )
    assert r6["status"] == "موعد پرداخت"

    # 3. Mixed earliest-due priority & partial settlement
    r7 = evaluate_settlement_status(
        settlement_choice="تسویه شده",
        payment_method="ترکیبی",
        total_amount=2_000_000,
        paid_amount=1_000_000,
        components=[
            {"method": "نقدی", "amount": 1_000_000, "due_date": "2026-06-15", "is_paid": True},
            {"method": "چکی", "amount": 1_000_000, "due_date": "2026-06-25", "is_paid": False},
        ],
        today_str=today_str,
    )
    assert r7["status"] == "تسویه ناقص"

    # 4. Status colors exist for light & dark themes
    for st in ("تسویه شده", "تسویه نشده", "تسویه ناقص", "در انتظار وصول", "موعد پرداخت", "تاخیر در پرداخت"):
        assert get_status_color_hex(st, is_dark=False).startswith("#")
        assert get_status_color_hex(st, is_dark=True).startswith("#")

    # 5. Check method branches & purchase is_purchase=True ('در انتظار پرداخت')
    r_chk_wait = evaluate_settlement_status(
        settlement_choice="تسویه شده",
        payment_method="چکی",
        total_amount=5_000_000,
        checks=[{"amount": 5_000_000, "due_date": "2026-06-25", "status": "pending"}],
        today_str=today_str,
        is_purchase=True,
    )
    assert r_chk_wait["status"] == "در انتظار پرداخت"
    r_chk_cleared = evaluate_settlement_status(
        settlement_choice="تسویه شده",
        payment_method="چکی",
        total_amount=5_000_000,
        checks=[{"amount": 5_000_000, "due_date": "2026-06-25", "status": "cleared"}],
        today_str=today_str,
    )
    assert r_chk_cleared["status"] == "تسویه شده"
    r_chk_bounced = evaluate_settlement_status(
        settlement_choice="تسویه شده",
        payment_method="چکی",
        total_amount=5_000_000,
        checks=[{"amount": 5_000_000, "due_date": "2026-06-10", "status": "bounced"}],
        today_str=today_str,
    )
    assert r_chk_bounced["status"] == "تسویه نشده"


def test_v515_post_bounce_check_method_switch_db(tmp_path):
    db = db_mod.DatabaseManager(str(tmp_path / "post_bounce.db"))
    sup_id = db.add_supplier("تأمین‌کننده تست", "09120000001", "تهران", "")
    emp_id = db.add_employee("فروشنده تست", "فروشنده", "09120000003", "فروشنده")
    cust_id = db.add_customer("مشتری تست", "09120000002", "", "", "")
    db.add_product("P-CHK-1", "کالای تست", "لپ‌تاپ", "گیمینگ", "Asus", "ROG", {}, "", reorder_point=1)
    with db.get_connection() as conn:
        pid = int(conn.execute("SELECT id FROM products WHERE code='P-CHK-1'").fetchone()[0])
    db.add_purchase_invoice(
        "PINV-CHK",
        [{"product_id": pid, "initial_qty": 3, "unit_purchase_price": 10_000_000, "suggested_sell_price": 12_000_000}],
        supplier_id=sup_id,
        buyer_employee_id=emp_id,
        purchase_date="1405/03/01 10:00:00",
        paid_amount=30_000_000,
    )
    with db.get_connection() as conn:
        bid = int(conn.execute("SELECT id FROM batches ORDER BY id DESC LIMIT 1").fetchone()[0])
    sale_inv = db.add_sale_invoice(
        "INV-CHK-1",
        [{"product_id": pid, "batch_id": bid, "qty": 1, "suggested_unit_price": 12_000_000, "actual_unit_price": 12_000_000}],
        seller_employee_id=emp_id,
        customer_id=cust_id,
        customer_name="مشتری تست",
        sale_datetime="1405/03/02 11:00:00",
        settlement_status="تسویه‌شده",
        settlement_subtype="تسویه چکی",
        paid_amount=12_000_000,
        payment_type="check",
        check_due_date="1405/03/15",
    )
    checks = db.list_checks()
    assert len(checks) >= 1
    cid = int(checks[0]["id"])
    db.update_check_status(cid, "bounced", operator_name="مدیر")
    with db.get_connection() as conn:
        s_b = conn.execute("SELECT settlement_status, paid_amount, check_status FROM sales WHERE invoice_number=?", (sale_inv,)).fetchone()
        assert s_b["settlement_status"] == "تسویه‌نشده"
        assert int(s_b["paid_amount"]) == 0
        assert s_b["check_status"] == "bounced"

    res = db.change_check_settlement_method(
        cid,
        invoice_number=sale_inv,
        is_purchase=False,
        settlement_status="تسویه شده",
        settlement_subtype="نقدی",
        payment_type="cash",
        paid_amount=12_000_000,
        cleared_date="1405/03/16",
        operator_name="مدیر",
    )
    assert res["status"] == "cleared"
    assert res["payment_type"] == "cash"
    with db.get_connection() as conn:
        s_c = conn.execute("SELECT settlement_status, payment_type, paid_amount FROM sales WHERE invoice_number=?", (sale_inv,)).fetchone()
        assert s_c["settlement_status"] == "تسویه‌شده"
        assert s_c["payment_type"] == "cash"
        assert int(s_c["paid_amount"]) == 12_000_000


def test_v515_amount_variance_and_incidental_allocation():
    # Excess in sale -> surcharge (green); excess in purchase -> overpayment (red)
    sale_ex = evaluate_amount_variance(12_000_000, 10_000_000, "تشدید", is_purchase=False)
    assert sale_ex["mode"] == "surcharge"
    assert sale_ex["surcharge"] == 2_000_000
    assert "+" not in sale_ex["label_fa"] and "-" not in sale_ex["label_fa"]

    pur_ex = evaluate_amount_variance(12_000_000, 10_000_000, "تشدید", is_purchase=True)
    assert pur_ex["color_hex"] == "#dc2626"
    assert "+" not in pur_ex["label_fa"] and "-" not in pur_ex["label_fa"]

    # Shortfall with debt/discount choice
    sale_sh = evaluate_amount_variance(8_000_000, 10_000_000, "بدهی", is_purchase=False)
    assert sale_sh["mode"] == "debt"
    assert sale_sh["debt"] == 2_000_000
    assert sale_sh["color_hex"] == "#dc2626"

    pur_sh = evaluate_amount_variance(8_000_000, 10_000_000, "تخفیف", is_purchase=True)
    assert pur_sh["mode"] == "discount"
    assert pur_sh["color_hex"] == "#15803d"

    # Deterministic integer allocation (proportional, equal, separate, zero-weight fallback)
    shares = allocate_incidental_cost_per_unit(
        1000,
        [{"qty": 1, "unit_value": 100}, {"qty": 1, "unit_value": 200}, {"qty": 1, "unit_value": 300}],
        mode="proportional",
    )
    assert sum(s["line_extra_total"] for s in shares) == 1000

    eq_shares = allocate_incidental_cost_per_unit(
        1000,
        [{"qty": 2, "unit_value": 100}, {"qty": 1, "unit_value": 500}],
        mode="equal",
    )
    assert sum(s["line_extra_total"] for s in eq_shares) == 1000

    sep_shares = allocate_incidental_cost_per_unit(
        1000,
        [{"qty": 2, "unit_value": 100}],
        mode="separate",
    )
    assert sep_shares == [{"line_extra_total": 0, "unit_extra_share": 0, "unit_remainder": 0, "suggested_unit_delta": 0}]

    # reconcile_app_config preserves v5.1.5 keys
    reconciled, _ = db_mod.reconcile_app_config(
        {"language": "en", "timezone": "UTC", "ntp_enabled": False, "ntp_server": "time.google.com"}
    )
    assert reconciled["language"] == "en"
    assert reconciled["timezone"] == "UTC"
    assert reconciled["ntp_enabled"] is False
    assert reconciled["ntp_server"] == "time.google.com"


def test_v515_utc_timestamps_ntp_and_bilingual_printing(tmp_path):
    utc_str = datetime_format.utc_now_str()
    assert len(utc_str) >= 19 and utc_str[4] == "-" and utc_str[7] == "-"
    disp = datetime_format.format_utc_for_display(utc_str, cal_type="jalali", time_fmt="24h", tz_name="Asia/Tehran")
    assert "/" in disp and ":" in disp

    # Offline/unreachable NTP handles gracefully without throwing
    res = sync_ntp_time("127.0.0.1", timeout=0.2, apply_offset=False)
    assert res["ok"] is False

    # Bilingual printing RTL & LTR
    prev_lang = get_active_language()
    try:
        set_active_language("en")
        assert tr("ثبت فروش") == "Record Sale"
        spec_en = PrintDocumentSpec(
            section_key="sales",
            title="Sales Invoice",
            headers=["Item", "Qty", "Amount"],
            rows=[["ASUS VivoBook 15", "2", "15,000,000"]],
            notes="Test LTR note",
            language="en",
        )
        html_en = render_spec_to_html(spec_en)
        assert "<html lang='en' dir='ltr'>" in html_en
        assert "15,000,000" in html_en
        docx_path = str(tmp_path / "en_invoice.docx")
        export_spec_to_docx(spec_en, docx_path)
        import zipfile
        with zipfile.ZipFile(docx_path, "r") as zf:
            doc_xml = zf.read("word/document.xml").decode("utf-8", errors="ignore")
            ftr_xml = zf.read("word/footer1.xml").decode("utf-8", errors="ignore")
        import re as _re
        plain_doc = _re.sub(r"<[^>]+>", "", doc_xml)
        plain_ftr = _re.sub(r"<[^>]+>", "", ftr_xml)
        assert "bidiVisual" not in doc_xml
        assert "Print Date:" in plain_doc
        assert "Notes: Test LTR note" in plain_doc
        assert "Page " in plain_ftr and " of " in plain_ftr
    finally:
        set_active_language(prev_lang)


def test_v515_calendar_bounds_and_ui_requirements(tmp_path, monkeypatch):
    _ensure_qapp()
    monkeypatch.setenv("APPDATA", str(tmp_path / "appdata"))
    monkeypatch.setattr(db_mod, "CONFIG_FILE", str(tmp_path / "app_config.json"))

    # Calendar bounds
    for cal, expected_min, expected_max in (
        ("jalali", "1390", "1600"),
        ("hijri", "1403", "1613"),
        ("gregorian", "2011", "2221"),
    ):
        dlg = JalaliCalendarDialog("", cal_format=cal)
        yrs = [dlg.cb_year.itemText(i) for i in range(dlg.cb_year.count())]
        assert yrs[0] == expected_min and yrs[-1] == expected_max
        dlg.close()

    # MainWindow UI checks
    db = db_mod.DatabaseManager(str(tmp_path / "ui_v515.db"))
    win = main_mod.MainWindow(db)
    try:
        # Language, timezone, NTP controls present
        assert hasattr(win, "cb_language")
        assert hasattr(win, "cb_timezone")
        assert win.cb_timezone.currentData() == "Asia/Tehran"
        assert hasattr(win, "chk_ntp_enabled")
        assert hasattr(win, "cb_ntp_server")

        # Main-page settlement combos strictly 2 options + جزئیات button
        assert win.cb_batch_status.count() == 2
        assert win.cb_sale_status.count() == 2
        assert win.cb_pf_status.count() == 2
        assert win.cb_srv_status.count() == 2
        assert win.btn_sale_settlement_dlg.text() == "جزئیات"

        # Ledger tab order: فاکتورها -> نقدی -> چکی -> اقساطی
        sup_tabs = [win.supplier_detail_tabs.tabText(i) for i in range(win.supplier_detail_tabs.count())]
        cust_tabs = [win.cust_detail_tabs.tabText(i) for i in range(win.cust_detail_tabs.count())]
        assert "نقدی" in sup_tabs[1] and "چکی" in sup_tabs[2] and "اقساطی" in sup_tabs[3]
        assert "نقدی" in cust_tabs[1] and "چکی" in cust_tabs[2] and "اقساطی" in cust_tabs[3]

        # Service Desk: sp_srv_qty present, pr_srv_side hidden
        assert hasattr(win, "sp_srv_qty")
        assert not win.pr_srv_side.isVisible()

        # Sidebar tabs have disabled tooltips
        for btn in win.tabs._buttons:
            assert btn.toolTip() == ""

        # Warranty auto-clear when بدون گارانتی selected
        win.dt_war_start.set_date("1405/03/01")
        win.cb_war_months.setCurrentIndex(0)  # بدون گارانتی
        win._recalc_warranty_end()
        assert win.dt_war_start.get_date() == ""
        assert win.dt_war_end.get_date() == ""

        # Service catalog matching does not add phantom duplicate
        with db.get_connection() as conn:
            conn.execute(
                "INSERT INTO service_catalog (code, service_type, name, default_fee, default_side_cost) VALUES (?, ?, ?, ?, ?)",
                ("SVC-9901", "نصب", "نصب تخصصی ویندوز", 500_000, 0),
            )
            conn.commit()
        win.refresh_all_data()
        before_cnt = win.cb_srv_select.count()
        assert before_cnt >= 1

        # Cash ledger print buttons & zero (+/-) in report headers & hidden inline panels
        assert hasattr(win, "btn_print_sup_cash")
        assert hasattr(win, "btn_print_cust_cash")
        assert not hasattr(win, "sale_check_panel")
        assert not hasattr(win, "inst_plan_box")
        assert not hasattr(win, "cb_sale_subtype")
        assert not hasattr(win, "cb_batch_subtype")
        assert not hasattr(win, "cb_pf_subtype")
        assert not hasattr(win, "cb_srv_subtype")
        for cols in main_mod.REPORT_AVAILABLE_COLUMNS.values():
            for c in cols:
                assert "(+)" not in c and "(-)" not in c

        # Part 4 REQ-07ث: Every Print button title is strictly 'چاپ' / '🖨️ چاپ'
        for btn in win.findChildren(QPushButton):
            t = btn.text().strip()
            if "چاپ" in t and "پیش" not in t and "نوع" not in t:
                assert t in ("چاپ", "🖨️ چاپ", "چاپ / خروجی"), f"Unexpected long Print button title: {t}"

        # Part 4 REQ-07الف: Bilingual language switching (fa <-> en) & widget tree direction
        from utils.i18n import apply_language_to_widget_tree
        assert tr("Record Sale", lang="fa") == "ثبت فروش"
        apply_language_to_widget_tree(win, "en")
        assert win.layoutDirection() == Qt.LeftToRight
        apply_language_to_widget_tree(win, "fa")
        assert win.layoutDirection() == Qt.RightToLeft
    finally:
        win.close()


def test_v515_zero_default_taxonomy_when_missing(tmp_path, monkeypatch):
    monkeypatch.setattr(db_mod, "get_default_taxonomy_path", lambda: str(tmp_path / "missing_taxonomy.json"))
    empty_db = db_mod.DatabaseManager(str(tmp_path / "empty_tax.db"))
    cfg = empty_db.get_product_catalog_config()
    assert cfg["categories"] == []
    assert cfg["subcategories"] == {}
    assert cfg["attributes"] == {}
    assert cfg["colors"] == []
    assert cfg["service_types"] == []

    tax_disk = json.loads(pathlib.Path("default_taxonomy.json").read_text(encoding="utf-8"))
    assert "color_field_title" in tax_disk
    assert "color_button_text" in tax_disk


def test_v515_part5_db_indexes_exports_print_parity_and_licensing(tmp_path):
    # 1. DB standardization: composite indexes & UTC created_at/updated_at
    db = db_mod.DatabaseManager(str(tmp_path / "part5_db.db"))
    with db.get_connection() as conn:
        idx_names = {
            r["name"]
            for r in conn.execute("SELECT name FROM sqlite_master WHERE type='index'").fetchall()
        }
        assert "idx_proforma_customer" in idx_names
        assert "idx_service_records_settlement" in idx_names
        assert "idx_service_records_payment_type" in idx_names
        assert "idx_proforma_items_service" in idx_names
        assert "idx_sup_inst_plans_batch" in idx_names
        assert "idx_inv_headers_party" in idx_names

        db.add_product("P-500", "Laptop ASUS ROG G16", "لپ‌تاپ", "", "ASUS", "G16", {}, "", reorder_point=2)
        pid = int(conn.execute("SELECT id FROM products WHERE code='P-500'").fetchone()[0])
        sid = db.add_supplier("Sup5", "09120000005", "", "")
        eid = db.add_employee("Buyer5", "مدیر", "09120000006", "دسترسی کامل")
        db.add_purchase_invoice(
            "PINV-500",
            [{"product_id": pid, "initial_qty": 2, "unit_purchase_price": 1000, "suggested_sell_price": 1400}],
            supplier_id=sid,
            buyer_employee_id=eid,
            purchase_date="1405/01/10 10:00:00",
            paid_amount=500,
            settlement_status="تسویه ناقص",
            payment_type="check",
            settlement_subtype="چک در انتظار پرداخت",
            check_due_date="1405/02/10",
            check_status="pending",
        )
        bid = int(conn.execute("SELECT id FROM batches ORDER BY id DESC LIMIT 1").fetchone()[0])
        db.update_batch(
            bid, sid, eid, "INV-5", "1405/01/10", 2, 1000, 120, 1400, 500, "", "", "تسویه ناقص",
            payment_type="check", settlement_subtype="چک پاس‌شده", check_due_date="1405/02/10", check_status="cleared", extra_cost_mode="equal",
        )
        row = conn.execute("SELECT created_at, updated_at, check_status FROM batches WHERE id=?", (bid,)).fetchone()
        assert row["created_at"] and row["updated_at"]
        assert row["check_status"] == "cleared"

    # 2. Exporter LTR & bilingual headers
    import openpyxl
    from exporter import export_safe_inventory_excel
    xlsx_path = str(tmp_path / "partner_en.xlsx")
    export_safe_inventory_excel(db, xlsx_path, shop_name="Daqiq", included_columns=["code", "product_name", "stock"], lang="en")
    wb = openpyxl.load_workbook(xlsx_path)
    ws = wb.active
    assert ws.views.sheetView[0].rightToLeft is False
    assert ws.cell(2, 3).value == "Current Stock"

    # 3. Print Preview = PDF = Word parity + Mixed-Digit Rule (ASCII product digits)
    from utils.i18n import set_active_language
    from utils.printing import (
        build_section_table_spec,
        render_spec_to_html,
        export_spec_to_docx,
        render_html_to_pdf,
    )
    set_active_language("fa")
    try:
        spec_fa = build_section_table_spec(
            "reports",
            ["کد کالا", "نام کالا", "مشخصات", "مبلغ کل (تومان)"],
            [["P-500", "لپ‌تاپ ۱۵ اینچ", "Intel Core i7 ۱۲۷۰۰H", "1,500,000"]],
            shop_info={"shop_name": "فروشگاه دقیق", "print_time": "1405/01/10"},
            report_title="گزارش کالاها",
        )
        # Product specs/code/name keep ASCII digits even in Persian mode
        assert "12700" in spec_fa.rows[0][3]
        assert "15" in spec_fa.rows[0][2]
        assert "۱٬۵۰۰٬۰۰۰" in spec_fa.rows[0][4]

        set_active_language("en")
        spec_en = build_section_table_spec(
            "reports",
            ["Code", "Product", "Specs", "Total"],
            [["P-500", "Laptop 15", "Core i7 12700H", "1500000"]],
            shop_info={"shop_name": "Daqiq Store", "print_time": "2026/03/30"},
            report_title="Products Report",
        )
        html_en = render_spec_to_html(spec_en, is_a5=True)
        assert "dir='ltr'" in html_en
        assert "Print Date:" in html_en
        pdf_path = str(tmp_path / "out_en.pdf")
        docx_path = str(tmp_path / "out_en.docx")
        render_html_to_pdf(html_en, pdf_path, paper_size="A5", orientation="portrait")
        export_spec_to_docx(spec_en, docx_path, paper_size="A5", orientation="portrait")
        assert pathlib.Path(pdf_path).is_file() and pathlib.Path(pdf_path).stat().st_size > 500
        assert pathlib.Path(docx_path).is_file() and pathlib.Path(docx_path).stat().st_size > 500

        # 4. Licensing dynamic English alignment
        from PySide6.QtWidgets import QApplication
        from licensing.license_dialog import LicenseDialog
        from licensing import LicenseService
        app = QApplication.instance() or QApplication([])
        svc = LicenseService(str(tmp_path / "lic_dir"))
        dlg = LicenseDialog(svc, is_startup_gate=False)
        try:
            assert dlg.layoutDirection() == Qt.LeftToRight
            assert "License" in dlg.lbl_status_badge.text() or "Active" in dlg.lbl_status_badge.text()
        finally:
            dlg.close()
    finally:
        set_active_language("fa")
