"""Comprehensive verification suite for Daqiq v5.0.3 (REQ-01 through REQ-24)."""

from __future__ import annotations

import datetime
import hashlib
import json
import os
from unittest.mock import MagicMock
import zipfile
from pathlib import Path

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

import pytest
from PySide6.QtCore import QItemSelectionModel, Qt
from PySide6.QtWidgets import QApplication, QMessageBox

import database as db_mod
from database import DatabaseManager, allocate_extra_cost, receivable_balance
import exporter
import main as main_mod
from licensing import (
    ALL_LICENSE_FEATURES,
    CustomerInfo,
    LicenseEnvelope,
    LicensePayload,
    ValidationResult,
    ValidationStatus,
    create_device_request_dict,
)
from utils.printing import (
    build_proforma_invoice_spec,
    build_purchase_voucher_spec,
    build_sales_invoice_spec,
    build_service_or_upgrade_spec,
    export_spec_to_docx,
    render_html_to_pdf,
    render_spec_to_html,
)


@pytest.fixture(scope="module")
def qapp():
    app = QApplication.instance()
    if app is None:
        app = QApplication(["daqiq-v503-test"])
    app.setLayoutDirection(Qt.RightToLeft)
    return app


def _prod_id(db: DatabaseManager, code: str) -> int:
    with db.get_connection() as conn:
        return int(conn.execute("SELECT id FROM products WHERE code=?", (code,)).fetchone()[0])


def _seed_store(tmp_path: Path, monkeypatch, name: str = "v503.db"):
    monkeypatch.setattr(db_mod, "CONFIG_FILE", str(tmp_path / "app_config.json"))
    db = DatabaseManager(str(tmp_path / name))
    c1 = db.add_product("PRD-1", "لپ‌تاپ ASUS VivoBook", "لپ‌تاپ", "اداری", "ASUS", "VivoBook 15", {}, "", 1, 20, serial_number="SN-PROD-1")
    c2 = db.add_product("PRD-2", "ماوس Logitech G102", "لوازم جانبی", "ماوس", "Logitech", "G102", {}, "", 2, 25, serial_number="SN-PROD-2")
    p1 = _prod_id(db, c1)
    p2 = _prod_id(db, c2)
    sup_id = db.get_or_create_supplier("پخش آوا")
    emp_id = db.add_employee("مدیر تست", "مدیر", phone="09120000001")
    cust_id = db.add_customer("مشتری نمونه", phone="09121112233")
    return db, p1, p2, sup_id, emp_id, cust_id


def _full_license_service(disabled_features: set[str] | None = None):
    disabled = set(disabled_features or ())
    feats = {k: (k not in disabled) for k in ALL_LICENSE_FEATURES}
    svc = MagicMock()
    svc.is_feature_enabled.side_effect = lambda feat: feats.get(feat, False)
    svc.is_write_allowed.return_value = True
    svc.get_support_phone.return_value = "09120000000"
    now_utc = datetime.datetime.now(datetime.timezone.utc)
    payload = LicensePayload(
        format_version=1,
        product_id="daqiq.desktop",
        license_id="lic-v503-test",
        key_id="daqiq-prod-v1",
        customer=CustomerInfo(name="فروشگاه دقیق ۵.۰.۳"),
        license_type="subscription",
        issued_at=(now_utc - datetime.timedelta(days=5)).strftime("%Y-%m-%dT%H:%M:%SZ"),
        not_before=(now_utc - datetime.timedelta(days=5)).strftime("%Y-%m-%dT%H:%M:%SZ"),
        expires_at=(now_utc + datetime.timedelta(days=30)).strftime("%Y-%m-%dT%H:%M:%SZ"),
        max_devices=1,
        device_fingerprints=["fp_v1:mock"],
        features=feats,
    )
    env = LicenseEnvelope(1, "Ed25519", "daqiq-prod-v1", payload, "sig")
    res = ValidationResult(
        status=ValidationStatus.VALID,
        is_valid=True,
        license=env,
        message_fa="لایسنس معتبر است.",
    )
    svc.check_license.return_value = res
    return svc


def test_v503_version_packaging_and_distinct_icons(tmp_path, monkeypatch):
    monkeypatch.setattr(db_mod, "CONFIG_FILE", str(tmp_path / "app_config.json"))
    assert Path("VERSION").read_text(encoding="utf-8").strip() in ("5.0.3", "5.1.0", "5.1.1", "5.1.2", "5.1.3", "5.1.4", "5.1.5")
    assert db_mod.get_live_app_version() in ("5.0.3", "5.1.0", "5.1.1", "5.1.2", "5.1.3", "5.1.4", "5.1.5")
    assert main_mod.APP_VERSION in ("5.0.3", "5.1.0", "5.1.1", "5.1.2", "5.1.3", "5.1.4", "5.1.5")
    assert create_device_request_dict(store_name="دقیق")["app_version"] in ("5.0.3", "5.1.0", "5.1.1", "5.1.2", "5.1.3", "5.1.4", "5.1.5")

    cfg_root = db_mod.load_app_config()
    assert cfg_root["app_version"] in ("5.0.3", "5.1.0", "5.1.1", "5.1.2", "5.1.3", "5.1.4", "5.1.5")
    assert cfg_root["config_schema_version"] == 2
    assert isinstance(cfg_root.get("recent_databases"), list)

    # REQ-21: Main Daqiq executable must use daqiq_logo.ico, never daqiq_troubleshooter.ico
    build_src = Path("scripts/build_nuitka.py").read_text(encoding="utf-8")
    main_sec, ts_sec = build_src.split("def build_troubleshooter", 1)
    assert "daqiq_logo.ico" in main_sec
    assert "daqiq_troubleshooter.ico" not in main_sec
    assert "daqiq_troubleshooter.ico" in ts_sec

    h_main = hashlib.sha256(Path("assets/daqiq_logo.ico").read_bytes()).hexdigest()
    h_ts = hashlib.sha256(Path("assets/daqiq_troubleshooter.ico").read_bytes()).hexdigest()
    assert h_main != h_ts

    ci_txt = Path(".github/workflows/ci.yml").read_text(encoding="utf-8")
    assert "actions/checkout@v7" in ci_txt
    assert "actions/setup-python@v7" in ci_txt
    assert "actions/upload-artifact@v7" in ci_txt
    assert "actions/download-artifact@v8" in ci_txt
    assert "daqiq_logo.ico" in ci_txt


def test_v503_req05_incidental_cost_3_modes_across_all_modules(tmp_path, monkeypatch):
    # Pure largest-remainder conservation
    assert allocate_extra_cost(100, [1, 2, 3], "proportional") == [17, 33, 50]
    assert sum(allocate_extra_cost(100, [1, 2, 3], "proportional")) == 100
    assert allocate_extra_cost(100, [10, 20, 30], "equal") == [34, 33, 33]
    assert allocate_extra_cost(100, [10, 20, 30], "separate") == [0, 0, 0]

    db, p1, p2, sup_id, emp_id, cust_id = _seed_store(tmp_path, monkeypatch, "extra3.db")

    # 1. Purchase in proportional vs separate -> zero COGS inflation in separate, zero double count
    pinv_prop = db.add_purchase_invoice(
        "SUP-PROP",
        [
            {"product_id": p1, "initial_qty": 2, "unit_purchase_price": 10_000_000, "extra_cost_total": 0, "suggested_sell_price": 12_000_000, "profit_pct": 20},
            {"product_id": p2, "initial_qty": 2, "unit_purchase_price": 5_000_000, "extra_cost_total": 0, "suggested_sell_price": 6_000_000, "profit_pct": 20},
        ],
        supplier_id=sup_id,
        buyer_employee_id=emp_id,
        purchase_date="1405/08/01 10:00",
        extra_cost_total=300_000,
        extra_cost_mode="proportional",
        paid_amount=30_300_000,
        settlement_status="تسویه‌شده",
    )
    det_prop = db.get_purchase_invoice_detail(pinv_prop)
    assert det_prop["extra_cost_mode"] == "proportional"
    assert sum(int(it["extra_cost_total"]) for it in det_prop["items"]) == 300_000
    assert det_prop["total_amount"] == 30_300_000

    pinv_sep = db.add_purchase_invoice(
        "SUP-SEP",
        [
            {"product_id": p1, "initial_qty": 1, "unit_purchase_price": 10_000_000, "extra_cost_total": 0, "suggested_sell_price": 12_000_000, "profit_pct": 20},
            {"product_id": p2, "initial_qty": 1, "unit_purchase_price": 5_000_000, "extra_cost_total": 0, "suggested_sell_price": 6_000_000, "profit_pct": 20},
        ],
        supplier_id=sup_id,
        buyer_employee_id=emp_id,
        purchase_date="1405/08/02 10:00",
        extra_cost_total=450_000,
        extra_cost_mode="separate",
        paid_amount=15_450_000,
        settlement_status="تسویه‌شده",
    )
    det_sep = db.get_purchase_invoice_detail(pinv_sep)
    assert det_sep["extra_cost_mode"] == "separate"
    assert all(int(it["extra_cost_total"]) == 0 for it in det_sep["items"])
    assert det_sep["items"][0]["unit_cost_price"] == 10_000_000
    assert det_sep["extra_cost_total"] == 450_000
    assert det_sep["total_amount"] == 15_450_000

    with db.get_connection() as conn:
        batches = conn.execute("SELECT id, product_id FROM batches WHERE purchase_invoice_code=? OR invoice_number=? ORDER BY id ASC", (pinv_sep, pinv_sep)).fetchall()
        b1, b2 = int(batches[0]["id"]), int(batches[1]["id"])

    # 2. Sale in equal mode
    inv_eq = db.add_sale_invoice(
        "",
        [
            {"product_id": p1, "batch_id": b1, "qty": 1, "suggested_unit_price": 12_000_000, "actual_unit_price": 12_000_000},
            {"product_id": p2, "batch_id": b2, "qty": 1, "suggested_unit_price": 6_000_000, "actual_unit_price": 6_000_000},
        ],
        seller_employee_id=emp_id,
        customer_id=cust_id,
        customer_name="مشتری نمونه",
        sale_datetime="1405/08/03 11:00",
        extra_cost_total=200_000,
        extra_cost_mode="equal",
        paid_amount=18_200_000,
        settlement_status="تسویه‌شده",
    )
    sdet = db.get_sale_invoice_detail(inv_eq)
    assert sdet["extra_cost_mode"] == "equal"
    assert [int(it["extra_cost_share"]) for it in sdet["items"]] == [100_000, 100_000]
    assert sdet["total_amount"] == 18_200_000

    # 3. Service in separate mode
    srv_inv = db.add_service_invoice(
        "",
        [
            {"service_id": None, "service_type": "نصب", "service_name": "نصب سیستم", "service_fee": 400_000, "side_cost": 0},
            {"service_id": None, "service_type": "تعمیر", "service_name": "تست سخت‌افزار", "service_fee": 200_000, "side_cost": 0},
        ],
        seller_employee_id=emp_id,
        technician_employee_id=emp_id,
        customer_id=cust_id,
        customer_name="مشتری نمونه",
        service_datetime="1405/08/04 12:00",
        extra_cost_total=150_000,
        extra_cost_mode="separate",
        paid_amount=750_000,
        settlement_status="تسویه‌شده",
    )
    srv_det = db.get_service_invoice_detail(srv_inv)
    assert srv_det["extra_cost_mode"] == "separate"
    assert all(int(it["extra_cost_share"]) == 0 for it in srv_det["items"])
    assert srv_det["total_amount"] == 750_000

    # 4. Proforma extra_cost_mode persists across update & conversion
    with db.get_connection() as conn:
        b1p = int(conn.execute("SELECT id FROM batches WHERE (purchase_invoice_code=? OR invoice_number=?) AND product_id=?", (pinv_prop, pinv_prop, p1)).fetchone()[0])
    pf_no = db.add_proforma_invoice(
        "",
        [{"item_kind": "product", "product_id": p1, "batch_id": b1p, "qty": 1, "suggested_unit_price": 12_000_000, "actual_unit_price": 12_000_000}],
        customer_id=cust_id,
        customer_name="مشتری نمونه",
        seller_employee_id=emp_id,
        proforma_datetime="1405/08/05 12:00",
        extra_cost_total=250_000,
        extra_cost_mode="separate",
    )
    pf_row = db.list_proforma_invoices(search_text=pf_no, include_converted=True)[0]
    pf_det = db.get_proforma_detail(int(pf_row["id"]))
    assert pf_det["extra_cost_mode"] == "separate"
    assert pf_det["extra_cost_total"] == 250_000
    assert pf_det["total_amount"] == 12_250_000


def test_v503_req11_installment_status_persistence_and_exporter(tmp_path, monkeypatch):
    db, p1, p2, sup_id, emp_id, cust_id = _seed_store(tmp_path, monkeypatch, "inst503.db")

    pinv = db.add_purchase_invoice(
        "SUP-INST",
        [{"product_id": p1, "initial_qty": 2, "unit_purchase_price": 10_000_000, "extra_cost_total": 0, "suggested_sell_price": 12_000_000, "profit_pct": 20}],
        supplier_id=sup_id,
        buyer_employee_id=emp_id,
        purchase_date="1405/08/01 10:00",
        payment_type="installment",
        settlement_status="خرید اقساطی",
        paid_amount=4_000_000,
        installment_plan={"count": 4, "down_payment": 4_000_000, "start_due_date": "1405/09/01", "interval_days": 30},
    )
    with db.get_connection() as conn:
        b_row = conn.execute("SELECT id, settlement_status, payment_type FROM batches WHERE purchase_invoice_code=? OR invoice_number=?", (pinv, pinv)).fetchone()
    assert b_row["settlement_status"] == "تسویه جزئی"
    assert b_row["payment_type"] == "installment"
    assert receivable_balance(20_000_000, 4_000_000, "تسویه جزئی") == 16_000_000

    # Export Excel preserves اقساطی settlement info
    xl_path = tmp_path / "inv_inst.xlsx"
    exporter.export_safe_inventory_excel(db, str(xl_path), included_columns=["code", "purchase_status", "settlement_subtype"])
    import openpyxl
    wb = openpyxl.load_workbook(xl_path)
    ws = wb.active
    vals = [ws.cell(r, 3).value for r in range(1, ws.max_row + 1)]
    assert any("اقساطی" in str(v or "") for v in vals)

    inv_s = db.add_sale_invoice(
        "",
        [{"product_id": p1, "batch_id": int(b_row["id"]), "qty": 1, "suggested_unit_price": 12_000_000, "actual_unit_price": 12_000_000}],
        seller_employee_id=emp_id,
        customer_id=cust_id,
        customer_name="مشتری نمونه",
        sale_datetime="1405/08/02 10:00",
        payment_type="installment",
        settlement_status="فروش اقساطی",
        paid_amount=2_000_000,
        installment_plan={"count": 4, "down_payment": 2_000_000, "start_due_date": "1405/09/02", "interval_days": 30},
    )
    with db.get_connection() as conn:
        s_row = conn.execute("SELECT settlement_status FROM sales WHERE invoice_number=?", (inv_s,)).fetchone()
    assert s_row["settlement_status"] == "فروش اقساطی"
    assert receivable_balance(12_000_000, 2_000_000, "فروش اقساطی") == 10_000_000


def test_v503_req17_req19_print_word_bidi_and_all_reports(qapp, tmp_path, monkeypatch):
    db, p1, p2, sup_id, emp_id, cust_id = _seed_store(tmp_path, monkeypatch, "rep503.db")

    # Seed purchase, sale, service, proforma so all 17 reports run with live data
    pinv = db.add_purchase_invoice(
        "SUP-R",
        [{"product_id": p1, "initial_qty": 3, "unit_purchase_price": 10_000_000, "extra_cost_total": 0, "suggested_sell_price": 12_500_000, "profit_pct": 25}],
        supplier_id=sup_id, buyer_employee_id=emp_id, purchase_date="1405/08/01 10:00",
        paid_amount=30_000_000, settlement_status="تسویه‌شده",
    )
    with db.get_connection() as conn:
        b_id = int(conn.execute("SELECT id FROM batches WHERE purchase_invoice_code=? OR invoice_number=?", (pinv, pinv)).fetchone()[0])
    db.add_sale_invoice(
        "",
        [{"product_id": p1, "batch_id": b_id, "qty": 1, "suggested_unit_price": 12_500_000, "actual_unit_price": 12_000_000}],
        seller_employee_id=emp_id, customer_id=cust_id, customer_name="مشتری نمونه",
        sale_datetime="1405/08/02 14:35", extra_cost_total=100_000, extra_cost_mode="separate",
        paid_amount=12_100_000, settlement_status="تسویه‌شده",
    )
    db.add_service_invoice(
        "",
        [{"service_id": None, "service_type": "نصب", "service_name": "نصب ویندوز", "service_fee": 500_000, "side_cost": 50_000}],
        seller_employee_id=emp_id, technician_employee_id=emp_id, customer_id=cust_id,
        customer_name="مشتری نمونه", service_datetime="1405/08/03 15:00",
        paid_amount=500_000, settlement_status="تسویه‌شده",
    )
    db.add_proforma_invoice(
        "",
        [{"item_kind": "product", "product_id": p1, "batch_id": b_id, "qty": 1, "suggested_unit_price": 12_500_000, "actual_unit_price": 12_500_000}],
        customer_id=cust_id, customer_name="مشتری نمونه", seller_employee_id=emp_id,
        proforma_datetime="1405/08/04 16:00", valid_until="1405/08/14",
        extra_cost_total=50_000, extra_cost_mode="separate",
    )

    # REQ-17: HTML visual RTL reversal, zero U+2066..U+2069, Word tables & PDF
    spec_s = build_sales_invoice_spec([{
        "invoice_number": "INV-1001",
        "brand": "ASUS",
        "model": "VivoBook 15",
        "qty": 1,
        "actual_unit_price": 12_000_000,
        "total_amount": 12_000_000,
        "paid_amount": 12_100_000,
        "hdr_extra_cost_total": 100_000,
        "hdr_paid_amount": 12_100_000,
        "hdr_total_amount": 12_100_000,
        "sale_datetime": "1405/11/23 14:35",
        "customer_name": "مشتری نمونه",
    }], {"shop_name": "فروشگاه دقیق", "print_time": "1405/11/23 14:40"})

    html_out = render_spec_to_html(spec_s, is_a5=True)
    assert not any(ch in html_out for ch in ("\u2066", "\u2067", "\u2068", "\u2069"))
    assert "هزینه جانبی فاکتور" in html_out
    assert html_out.index("مبلغ کل (تومان)") < html_out.index("ردیف")

    pdf_p = tmp_path / "req17.pdf"
    render_html_to_pdf(html_out, str(pdf_p), paper_size="A5")
    assert pdf_p.read_bytes().startswith(b"%PDF-")

    docx_p = tmp_path / "req17.docx"
    export_spec_to_docx(spec_s, str(docx_p), paper_size="A5")
    with zipfile.ZipFile(docx_p, "r") as zf:
        doc_xml = zf.read("word/document.xml").decode("utf-8")
    assert not any(ch in doc_xml for ch in ("\u2066", "\u2067", "\u2068", "\u2069"))
    assert "<w:tblCellMar>" in doc_xml
    assert doc_xml.count("<w:tblGrid>") >= 4

    # Check Proforma, Purchase, Service specs render cleanly with separate extra cost
    for sp in (
        build_proforma_invoice_spec([{"proforma_number": "PI-1001", "brand": "ASUS", "model": "VivoBook 15", "qty": 1, "actual_unit_price": 12_500_000, "line_total": 12_500_000, "hdr_extra_cost_total": 50_000}], {"print_time": "1405/08/04 16:00"}),
        build_purchase_voucher_spec([{"purchase_invoice_code": pinv, "initial_qty": 3, "unit_purchase_price": 10_000_000, "total_bill": 30_000_000, "paid_amount": 30_000_000, "hdr_extra_cost_mode": "separate", "hdr_extra_cost_total": 100_000, "hdr_total_amount": 30_100_000, "hdr_paid_amount": 30_100_000}], {"print_time": "1405/08/01 10:00"}),
        build_service_or_upgrade_spec("services", [{"invoice_number": "SRV-1001", "service_name": "نصب", "service_fee": 500_000, "paid_amount": 500_000, "hdr_extra_cost_mode": "separate", "hdr_extra_cost_total": 50_000, "hdr_total_amount": 550_000, "hdr_paid_amount": 550_000}], {"print_time": "1405/08/03 15:00"}),
    ):
        assert not any(ch in render_spec_to_html(sp) for ch in ("\u2066", "\u2067", "\u2068", "\u2069"))

    # REQ-19: Verify EVERY report in REPORT_AVAILABLE_COLUMNS matches live table headers 100%
    win = main_mod.MainWindow(db, license_service=_full_license_service())
    win.show()
    qapp.processEvents()
    try:
        win.dt_rep_from.set_date("1400/01/01")
        win.dt_rep_to.set_date("1410/01/01")
        for rep_name, expected_cols in main_mod.REPORT_AVAILABLE_COLUMNS.items():
            idx = win.cb_rep_type.findText(rep_name)
            assert idx >= 0, f"Report missing from dropdown: {rep_name}"
            win.cb_rep_type.setCurrentIndex(idx)
            win._update_report_live()
            actual_cols = [
                win.tbl_report.horizontalHeaderItem(c).text()
                for c in range(win.tbl_report.columnCount())
            ]
            assert actual_cols == list(expected_cols), f"Header mismatch in {rep_name}"
    finally:
        win.close()


def test_v503_ui_forms_sidebar_cart_edit_and_security_guards(qapp, tmp_path, monkeypatch):
    monkeypatch.setattr(QMessageBox, "warning", staticmethod(lambda *a, **k: QMessageBox.Ok))
    monkeypatch.setattr(QMessageBox, "critical", staticmethod(lambda *a, **k: QMessageBox.Ok))
    monkeypatch.setattr(QMessageBox, "information", staticmethod(lambda *a, **k: QMessageBox.Ok))
    monkeypatch.setattr(QMessageBox, "exec", lambda self: QMessageBox.Ok)

    db, p1, p2, sup_id, emp_id, cust_id = _seed_store(tmp_path, monkeypatch, "ui503.db")
    win = main_mod.MainWindow(db, license_service=_full_license_service())
    win.show()
    qapp.processEvents()
    try:
        # REQ-02: Tight sidebar width + RLM prefix + unique icons + btn_renew_banner dimensions
        assert win.tabs.EXPANDED_WIDTH == 224
        assert 150 <= win.tabs._compute_expanded_width() < 224
        win.tabs._expand_sidebar()
        for idx, btn in enumerate(win.tabs._buttons):
            if idx < len(win.tabs._labels):
                assert btn.text().startswith("\u200f")
        assert win.btn_renew_banner.minimumWidth() >= 144 and win.btn_renew_banner.width() >= 144

        # REQ-11 / v5.1.5 REQ-01چ: Old inline installment boxes deleted; SettlementConfigDialog handles installments
        assert hasattr(win, "btn_sale_settlement_dlg") and hasattr(win, "btn_batch_settlement_dlg") and hasattr(win, "btn_srv_settlement_dlg")
        assert not hasattr(win, "sp_inst_count") and not hasattr(win, "sp_batch_inst_count") and not hasattr(win, "sp_srv_inst_count")

        # REQ-04 / REQ-05: Proforma settlement controls & 3-mode extra cost hidden at 0
        assert hasattr(win, "cb_pf_status")
        assert hasattr(win, "pr_pf_paid")
        assert win.cb_pf_extra_mode.isHidden()
        win.pr_pf_extra.set_value(100_000)
        assert not win.cb_pf_extra_mode.isHidden()

        # REQ-01: Serial autofill under همه کالاها
        pinv = db.add_purchase_invoice(
            "SUP-AUTO",
            [{"product_id": p1, "initial_qty": 2, "unit_purchase_price": 9_000_000, "extra_cost_total": 0, "suggested_sell_price": 11_000_000, "profit_pct": 22, "serial_numbers": "SN-BATCH-77"}],
            supplier_id=sup_id, buyer_employee_id=emp_id, purchase_date="1405/08/01 09:00",
            paid_amount=18_000_000, settlement_status="تسویه‌شده",
        )
        win.refresh_all_data()
        win.cb_sale_prod.setCurrentIndex(0)  # همه کالاها
        assert win.cb_sale_batch.count() >= 1
        win.ed_sale_serial.clear()
        win._on_sale_batch_changed()
        assert win.ed_sale_serial.text().strip() in ("SN-BATCH-77", "SN-PROD-1")

        # REQ-03: Stage two sale items, click row 0 -> loads & updates cleanly
        sales_idx = win._tab_indices.get("sales", 3) if hasattr(win, "_tab_indices") else 3
        win.tabs.setCurrentIndex(sales_idx)
        win.pr_sale_actual.set_value(11_000_000)
        win._stage_sale_item()
        win.pr_sale_actual.set_value(11_500_000)
        win._stage_sale_item()
        assert len(win._sale_cart_items) == 2
        qapp.processEvents()
        win.tbl_sale_cart.setCurrentCell(0, 0, QItemSelectionModel.ClearAndSelect | QItemSelectionModel.Rows)
        assert win._editing_sale_cart_idx == 0
        win.pr_sale_actual.set_value(11_200_000)
        win._update_selected_sale_cart_item()
        assert win._sale_cart_items[0]["actual_unit_price"] == 11_200_000

        # REQ-11: Independent Supplier/Customer ledger filters don't follow table clicks
        win.cb_sup_ledger_filter.setCurrentIndex(0)
        win.tbl_suppliers.selectRow(0)
        assert win.cb_sup_ledger_filter.currentIndex() == 0
        win.cb_cust_ledger_filter.setCurrentIndex(0)
        win.tbl_customers.selectRow(0)
        assert win.cb_cust_ledger_filter.currentIndex() == 0

        # REQ-20: Security enforcement when restricted features are disabled
        win.license_service = _full_license_service(
            {"multi_item_invoices", "checks_manage", "price_edit", "user_performance", "charts_analytics"}
        )
        win._apply_employee_permissions()
        assert not win.employees_subtabs.isTabEnabled(1)

        pre_len = len(win._sale_cart_items)
        win._stage_sale_item()
        assert len(win._sale_cart_items) == pre_len  # multi_item_invoices blocked

        win.pr_sale_suggest.set_value(11_000_000)
        win.pr_sale_actual.set_value(9_000_000)
        win._sale_cart_items = []
        win._save_new_sale()
        with db.get_connection() as conn:
            assert conn.execute("SELECT COUNT(*) FROM sales").fetchone()[0] == 0  # price_edit blocked

        assert win._print_current_chart_report() is None  # charts_analytics blocked

        # REQ-20: Read-only grace period blocks direct employee writes
        win.license_service = _full_license_service()
        win.license_service.is_write_allowed.return_value = False
        db.set_read_only_mode(True, "expired")
        with db.get_connection() as conn:
            emp_before = conn.execute("SELECT COUNT(*) FROM employees").fetchone()[0]
        win.ed_emp_name.setText("کاربر غیرمجاز")
        win._add_employee()
        with db.get_connection() as conn:
            emp_after = conn.execute("SELECT COUNT(*) FROM employees").fetchone()[0]
        assert emp_after == emp_before
    finally:
        win.close()
