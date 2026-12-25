"""Comprehensive v5.1.0 release test suite covering REQ-00..REQ-12."""

import base64
import json
import sqlite3
from datetime import datetime, timedelta, timezone
from pathlib import Path

import pytest
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey
from PySide6.QtCore import QItemSelectionModel, Qt
from PySide6.QtWidgets import QApplication, QMessageBox, QPushButton, QSizePolicy

import database as db_mod
import exporter as exp_mod
import main as main_mod
from database import DatabaseManager, resolve_detailed_settlement_subtype, validate_schema_column_order
from licensing.device_identity import get_system_hardware_fingerprint
from licensing.license_dialog import LicenseDialog
from licensing.license_models import (
    CustomerInfo,
    LicensePayload,
    ValidationStatus,
)
from licensing.license_policy import ALL_LICENSE_FEATURES, LicenseService
from licensing.license_store import LicenseStore
from licensing.license_verifier import DOMAIN_PREFIX, LicenseVerifier, canonicalize_payload
from utils.printing import (
    _esc_html_dates,
    build_purchase_voucher_spec,
    export_spec_to_docx,
    render_spec_to_html,
)


@pytest.fixture(scope="module")
def qapp():
    return QApplication.instance() or QApplication([])


def _full_license_service():
    class _FullRes:
        status = ValidationStatus.VALID
        is_valid = True
        in_grace_period = False
        grace_mode = "full"
        days_remaining = 365
        is_trial = False
        message_fa = "لایسنس معتبر"
        license = type("_Lic", (), {"payload": type("_P", (), {"license_type": "perpetual", "customer_name": "تست", "expiry_warning_days": 14, "features": {k: True for k in ALL_LICENSE_FEATURES}})()})()

    class _FullSvc:
        def check_license(self, force_refresh=False):
            return _FullRes()

        def is_write_allowed(self):
            return True

        def is_feature_enabled(self, feature):
            return True

        def is_feature_enabled_for_result(self, feature, res=None):
            return True

        def get_readonly_reason(self):
            return ""

        def get_grace_mode(self):
            return "full"

    return _FullSvc()


def _seed_store(tmp_path, monkeypatch, db_name="v510.db"):
    monkeypatch.setattr(db_mod, "CONFIG_FILE", str(tmp_path / "app_config.json"))
    db = DatabaseManager(str(tmp_path / db_name))
    c1 = db.add_product("P-101", "لپ‌تاپ ایسوس", "لپ‌تاپ", "گیمینگ", "Asus", "G102", {}, "")
    c2 = db.add_product("P-102", "ماوس لاجیتک", "لوازم جانبی", "ماوس", "Logitech", "MX3", {}, "")
    db.add_supplier("تأمین‌کننده تست", "09120000001", "تهران", "")
    db.add_employee("کاربر تست", "مدیر", "09120000002", "مدیر کل")
    db.add_customer("مشتری تست", "09120000003", "")
    with db.get_connection() as conn:
        p1 = int(conn.execute("SELECT id FROM products WHERE code=?", (c1,)).fetchone()["id"])
        p2 = int(conn.execute("SELECT id FROM products WHERE code=?", (c2,)).fetchone()["id"])
        sup_id = int(conn.execute("SELECT id FROM suppliers ORDER BY id DESC LIMIT 1").fetchone()["id"])
        emp_id = int(conn.execute("SELECT id FROM employees ORDER BY id DESC LIMIT 1").fetchone()["id"])
        cust_id = int(conn.execute("SELECT id FROM customers ORDER BY id DESC LIMIT 1").fetchone()["id"])
    return db, p1, p2, sup_id, emp_id, cust_id


def test_v510_req00_version_and_proforma_items_additive_upgrade(tmp_path, monkeypatch):
    monkeypatch.setattr(db_mod, "CONFIG_FILE", str(tmp_path / "app_config.json"))
    assert Path("VERSION").read_text(encoding="utf-8").strip() == "5.1.6"
    assert db_mod.get_live_app_version() == "5.1.6"
    assert main_mod.APP_VERSION == "5.1.6"

    # Simulate a v5.0.3 database without the 6 new v5.1.0 proforma_items settlement columns
    db_path = tmp_path / "upgrade_503_to_510.db"
    db0 = DatabaseManager(str(db_path))
    db0.close()
    raw = sqlite3.connect(str(db_path))
    raw.executescript("""
        PRAGMA foreign_keys = OFF;
        CREATE TABLE _pfi_503 AS SELECT
            id, proforma_id, line_no, product_id, batch_id, qty,
            suggested_unit_price, actual_unit_price, line_total,
            serial_number, warranty_company, warranty_start,
            warranty_months, warranty_days, warranty_end,
            specifications, colors_json, notes, created_at,
            updated_at, row_version, item_kind, service_id,
            service_type, service_name, side_cost, extra_cost_share
        FROM proforma_items;
        DROP TABLE proforma_items;
        ALTER TABLE _pfi_503 RENAME TO proforma_items;
        PRAGMA foreign_keys = ON;
    """)
    raw.commit()
    raw.close()

    # v5.1.6 intentionally refuses incompatible legacy schemas without mutating them
    before_bytes = db_path.read_bytes()
    with pytest.raises(db_mod.IncompatibleDatabaseError):
        DatabaseManager(str(db_path))
    assert db_path.read_bytes() == before_bytes


def test_v510_req01_detailed_settlements_across_db_exporter_and_reports(tmp_path, monkeypatch, qapp):
    db, p1, p2, sup_id, emp_id, cust_id = _seed_store(tmp_path, monkeypatch, "req01.db")

    assert resolve_detailed_settlement_subtype("cash", "تسویه شده", "") == "تسویه نقدی"
    assert resolve_detailed_settlement_subtype("check", "تسویه شده", "") == "تسویه چکی"
    assert resolve_detailed_settlement_subtype("partial", "تسویه ناقص", "") == "تسویه ناقص (نقدی)"
    assert resolve_detailed_settlement_subtype("installment", "فروش اقساطی", "") == "تسویه نشده (اقساطی)"
    assert resolve_detailed_settlement_subtype("installment", "خرید اقساطی", "", is_purchase=True) == "تسویه نشده (اقساطی)"
    assert resolve_detailed_settlement_subtype("installment", "تسویه ناقص", "") == "تسویه ناقص (اقساطی)"

    # Partial purchase & installment purchase
    b_part = db.add_purchase_invoice(
        "SUP-PART",
        [{"product_id": p1, "initial_qty": 2, "unit_purchase_price": 5_000_000, "suggested_sell_price": 6_000_000}],
        supplier_id=sup_id, buyer_employee_id=emp_id, purchase_date="1405/08/01 10:00",
        paid_amount=3_000_000, payment_type="partial",
    )
    b_inst = db.add_purchase_invoice(
        "SUP-INST",
        [{"product_id": p2, "initial_qty": 2, "unit_purchase_price": 1_000_000, "suggested_sell_price": 1_500_000}],
        supplier_id=sup_id, buyer_employee_id=emp_id, purchase_date="1405/08/01 10:05",
        paid_amount=500_000, payment_type="installment",
        installment_plan={"down_payment": 500_000, "count": 4, "interval_days": 30, "start_due_date": "1405/09/01"},
    )
    with db.get_connection() as conn:
        st_part = conn.execute("SELECT settlement_subtype FROM batches WHERE purchase_invoice_code=? OR invoice_number=?", (b_part, b_part)).fetchone()[0]
        st_inst = conn.execute("SELECT settlement_subtype FROM batches WHERE purchase_invoice_code=? OR invoice_number=?", (b_inst, b_inst)).fetchone()[0]
        assert st_part == "تسویه ناقص (نقدی)"
        assert st_inst == "تسویه ناقص (اقساطی)"

    # Verify exporter maps partial & installment purchase cleanly
    xlsx_path = str(tmp_path / "inv_export.xlsx")
    exp_mod.export_safe_inventory_excel(db, xlsx_path)
    assert Path(xlsx_path).is_file()

    # Verify Report 0, 9, 10 columns include نحوه تسویه
    assert "نحوه تسویه" in main_mod.REPORT_AVAILABLE_COLUMNS["همه (گزارش جامع خرید، فروش و خدمات)"]
    assert "نحوه تسویه" in main_mod.REPORT_AVAILABLE_COLUMNS["۹. گزارش بدهی به تأمین‌کنندگان"]
    assert "نحوه تسویه" in main_mod.REPORT_AVAILABLE_COLUMNS["۱۰. گزارش فاکتورهای تسویه‌نشده (طلب و بدهی)"]
    assert "نحوه تسویه خدمت" in main_mod.ALL_SYSTEM_COLUMNS

    win = main_mod.MainWindow(db, license_service=_full_license_service())
    try:
        win.refresh_all_data()
        win.cb_rep_type.setCurrentText("همه (گزارش جامع خرید، فروش و خدمات)")
        win._update_report_live()
        rep_headers = [win.tbl_report.horizontalHeaderItem(c).text() for c in range(win.tbl_report.columnCount())]
        assert "نحوه تسویه" in rep_headers
        sub_col = rep_headers.index("نحوه تسویه")
        sub_vals = {win.tbl_report.item(r, sub_col).text() for r in range(win.tbl_report.rowCount())}
        assert "تسویه ناقص (نقدی)" in sub_vals
        assert "تسویه ناقص (اقساطی)" in sub_vals
    finally:
        win.close()


def test_v510_req03_req04_req05_req06_cart_popup_proforma_and_mode_switch(tmp_path, monkeypatch, qapp):
    monkeypatch.setattr(QMessageBox, "warning", staticmethod(lambda *a, **k: QMessageBox.Ok))
    monkeypatch.setattr(QMessageBox, "information", staticmethod(lambda *a, **k: QMessageBox.Ok))
    db, p1, p2, sup_id, emp_id, cust_id = _seed_store(tmp_path, monkeypatch, "req0306.db")

    win = main_mod.MainWindow(db, license_service=_full_license_service())
    win.show()
    qapp.processEvents()
    try:
        # REQ-06: Inline cart boxes are NOT embedded in Purchase/Sales/Services main tabs; popup buttons exist
        assert win.batch_cart_box.isHidden()
        assert win.sale_cart_box.isHidden()
        assert win.srv_cart_box.isHidden()
        assert hasattr(win, "btn_batch_cart_popup")
        assert hasattr(win, "btn_sale_cart_popup")
        assert hasattr(win, "btn_srv_cart_popup")

        # REQ-05: Per-option hover tooltips on extra cost mode dropdown
        for idx in range(3):
            tip = str(win.cb_batch_extra_mode.itemData(idx, Qt.ToolTipRole) or "")
            assert len(tip) > 10

        # REQ-03 & REQ-05: Mode 1 -> Mode 3 recalculation drops extra share & keeps suggested price editable
        win.pr_batch_buy.set_value(10_000_000)
        win.pr_batch_extra.set_value(2_000_000)
        win.cb_batch_qty.setCurrentText("2")
        win.cb_batch_extra_mode.setCurrentIndex(0)  # proportional
        sug_mode1 = win.pr_batch_suggest.get_value()
        win.cb_batch_extra_mode.setCurrentIndex(2)  # separate (Mode 3)
        sug_mode3 = win.pr_batch_suggest.get_value()
        assert sug_mode3 < sug_mode1
        assert not win.pr_batch_suggest.isReadOnly()

        # REQ-03: Selection-drop & revert bug fixed when refreshing cart UI
        win._stage_batch_item()
        win._stage_batch_item()
        assert len(win._batch_cart_items) == 2
        win.batch_cart_box.show()
        win.tbl_batch_cart.setCurrentCell(0, 0)
        sel_m = win.tbl_batch_cart.selectionModel()
        if sel_m is not None:
            sel_m.select(
                win.tbl_batch_cart.model().index(0, 0),
                QItemSelectionModel.ClearAndSelect | QItemSelectionModel.Rows,
            )
        win._on_batch_cart_row_selected()
        assert win._editing_batch_cart_idx == 0
        win._refresh_batch_cart_ui()
        assert win._editing_batch_cart_idx == 0
        win.batch_cart_box.hide()

        # REQ-04: Proforma has cb_pf_status & pr_pf_paid, extra cost after valid_until, & per-item conversion
        assert hasattr(win, "cb_pf_status") and hasattr(win, "pr_pf_paid")
        pf_grid = win.dt_pf_valid_until.parentWidget().layout()
        r_v, c_v, _, _ = pf_grid.getItemPosition(pf_grid.indexOf(win.dt_pf_valid_until))
        r_e, c_e, _, _ = pf_grid.getItemPosition(pf_grid.indexOf(win._pf_extra_outer))
        assert r_e == r_v and c_e > c_v

        # Seed a batch and create a multi-item proforma with per-item settlements
        b_code = db.add_purchase_invoice(
            "SUP-PF",
            [{"product_id": p1, "initial_qty": 5, "unit_purchase_price": 8_000_000, "suggested_sell_price": 10_000_000}],
            supplier_id=sup_id, buyer_employee_id=emp_id, purchase_date="1405/08/01 09:00",
            paid_amount=40_000_000,
        )
        with db.get_connection() as conn:
            bid = conn.execute("SELECT id FROM batches WHERE purchase_invoice_code=? OR invoice_number=?", (b_code, b_code)).fetchone()[0]
        pf_no = db.add_proforma_invoice(
            "PI-510",
            [
                {
                    "item_kind": "product", "product_id": p1, "batch_id": bid, "qty": 1,
                    "suggested_unit_price": 10_000_000, "actual_unit_price": 10_000_000,
                    "settlement_status": "تسویه‌شده", "paid_amount": 10_000_000, "payment_type": "cash",
                },
                {
                    "item_kind": "product", "product_id": p1, "batch_id": bid, "qty": 1,
                    "suggested_unit_price": 10_000_000, "actual_unit_price": 10_000_000,
                    "settlement_status": "تسویه جزئی", "paid_amount": 4_000_000, "payment_type": "partial",
                },
            ],
            customer_id=cust_id, customer_name="مشتری تست", seller_employee_id=emp_id,
            proforma_datetime="1405/08/02 11:00",
        )
        with db.get_connection() as conn:
            pf_id = conn.execute("SELECT id FROM proforma_invoices WHERE proforma_number=?", (pf_no,)).fetchone()[0]
        sale_inv = db.convert_proforma_to_sale(pf_id, sale_datetime="1405/08/02 12:00")
        with db.get_connection() as conn:
            sale_rows = conn.execute(
                "SELECT paid_amount, settlement_status FROM sales WHERE invoice_number=? ORDER BY id ASC",
                (sale_inv,),
            ).fetchall()
            assert [(int(r["paid_amount"]), r["settlement_status"]) for r in sale_rows] == [
                (10_000_000, "تسویه شده"),
                (4_000_000, "تسویه ناقص"),
            ]
    finally:
        win.close()


def test_v510_req02_req07_req08_req09_req11_ui_theme_banner_and_dialogs(tmp_path, monkeypatch, qapp):
    db, *_ = _seed_store(tmp_path, monkeypatch, "ui510.db")
    db.cfg["theme"] = "dark"
    db_mod.save_app_config(db.cfg)
    win = main_mod.MainWindow(db, license_service=_full_license_service())
    win.show()
    qapp.processEvents()
    try:
        # REQ-02 & REQ-09: Strictly RTL expanded sidebar + distinct Dark theme rail palette
        assert win.tabs.layoutDirection() == Qt.RightToLeft
        win.tabs._expand_sidebar()
        for btn in win.tabs._buttons:
            assert btn.layoutDirection() == Qt.RightToLeft
            assert btn.text().startswith("\u200f")
        assert "#162238" in win.styleSheet()

        # REQ-07: Diverse button roles (btnAccent, btnPurple, btnSuccess, btnDanger, primary blue)
        assert "QPushButton#btnAccent" in win.styleSheet()
        assert "QPushButton#btnPurple" in win.styleSheet()
        sale_btns = {b.text(): b.objectName() for b in win.findChildren(QPushButton)}
        assert sale_btns.get("✅ ثبت فروش") == "btnSuccess"  # Prompt 6: Add = Green
        assert sale_btns.get("✏️ ویرایش فروش") in ("", "btnPrimary", "btnEdit")  # Prompt 6: Edit = Blue
        assert sale_btns.get("🗑️ حذف فروش (برگشت کالا به انبار)") == "btnDanger"

        # REQ-08: تمدید لایسنس stretched horizontally and vertically centered
        assert win.btn_renew_banner.minimumWidth() >= 144
        assert win.btn_renew_banner.sizePolicy().horizontalPolicy() == QSizePolicy.Preferred

        # REQ-11: _center_message_buttons enforces RTL and >= 96px unclipped buttons
        mb = QMessageBox(QMessageBox.Question, "تأیید", "آیا از حذف مطمئن هستید؟", QMessageBox.Yes | QMessageBox.No, win)
        main_mod._center_message_buttons(mb)
        assert mb.layoutDirection() == Qt.RightToLeft
        for b in mb.findChildren(QPushButton):
            assert b.minimumWidth() >= 96
    finally:
        win.close()


def test_v510_req10_print_brand_model_and_clean_rtl_parens(tmp_path):
    spec = build_purchase_voucher_spec(
        [
            {
                "purchase_invoice_code": "PINV-1001",
                "invoice_number": "SUP-9",
                "purchase_date": "1405/08/01 10:00",
                "supplier_name": "تأمین‌کننده",
                "product_title": "Asus G102",
                "initial_qty": 1,
                "unit_purchase_price": 10_000_000,
                "total_bill": 10_000_000,
                "paid_amount": 10_000_000,
                "settlement_status": "تسویه‌شده",
                "settlement_subtype": "تسویه چکی",
                "check_due_date": "1405/09/01",
            }
        ],
        {"shop_name": "فروشگاه دقیق", "theme": "light"},
    )
    html_out = render_spec_to_html(spec)
    import re as _re
    assert "Asus G102" in _re.sub(r"<[^>]+>", "", html_out)
    assert "<bdo dir='ltr'" in html_out
    assert "برند کالا + مدل کالا" not in html_out
    assert not any(0x2066 <= ord(ch) <= 0x2069 for ch in html_out)

    # Mixed RTL/date parenthesis gets <span dir='rtl'> without U+2066..U+2069
    escaped = _esc_html_dates("تسویه چکی (سررسید: 1405/09/01)")
    assert "<span dir='rtl'>" in escaped
    assert "<bdo dir='ltr'" in escaped
    assert not any(0x2066 <= ord(ch) <= 0x2069 for ch in escaped)

    docx_path = str(tmp_path / "purchase_v510.docx")
    export_spec_to_docx(spec, docx_path)
    assert Path(docx_path).is_file()


def test_v510_req12_authentic_expired_license_import_warns_and_locks(tmp_path, monkeypatch, qapp):
    priv = Ed25519PrivateKey.generate()
    pub_bytes = priv.public_key().public_bytes_raw()

    fp = get_system_hardware_fingerprint()
    now = datetime.now(timezone.utc)
    pdict = {
        "format_version": 1,
        "product_id": "daqiq.desktop",
        "license_id": "LIC-EXP-510",
        "key_id": "test-injected-key",
        "customer": {"name": "فروشگاه منقضی", "organization": None, "contact": "09120000000"},
        "license_type": "subscription",
        "issued_at": (now - timedelta(days=400)).strftime("%Y-%m-%dT%H:%M:%SZ"),
        "not_before": (now - timedelta(days=400)).strftime("%Y-%m-%dT%H:%M:%SZ"),
        "expires_at": (now - timedelta(days=30)).strftime("%Y-%m-%dT%H:%M:%SZ"),
        "max_devices": 1,
        "device_fingerprints": [fp],
        "features": {k: True for k in ALL_LICENSE_FEATURES},
        "grace_period_days": 0,
        "grace_mode": "readonly",
    }
    sig = base64.b64encode(priv.sign(DOMAIN_PREFIX + canonicalize_payload(pdict))).decode("ascii")
    lic_bytes = json.dumps(
        {
            "envelope_version": 1,
            "algorithm": "Ed25519",
            "key_id": "test-injected-key",
            "payload": pdict,
            "signature": sig,
        }
    ).encode("utf-8")

    store = LicenseStore(
        machine_dir=str(tmp_path / "lic_store" / "machine"),
        user_dir=str(tmp_path / "lic_store" / "user"),
    )
    verifier = LicenseVerifier(public_key_bytes=pub_bytes)
    svc = LicenseService(store=store, verifier=verifier, app_version="5.1.1")

    # v5.1.6 security hardening: refuse persisting an EXPIRED license over storage
    res = svc.import_license_bytes(lic_bytes)
    assert res.status == ValidationStatus.EXPIRED
    assert res.is_valid is False
    assert svc.is_write_allowed() is False
    assert store.load_license_bytes() is None

    # Forged signature MUST still be rejected and NOT persisted
    forged = json.dumps(
        {
            "envelope_version": 1,
            "algorithm": "Ed25519",
            "key_id": "test-injected-key",
            "payload": pdict,
            "signature": "AAAA" * 16,
        }
    ).encode("utf-8")
    store2 = LicenseStore(
        machine_dir=str(tmp_path / "lic_store_forged" / "machine"),
        user_dir=str(tmp_path / "lic_store_forged" / "user"),
    )
    svc2 = LicenseService(store=store2, verifier=verifier, app_version="5.1.1")
    bad_res = svc2.import_license_bytes(forged)
    assert bad_res.status == ValidationStatus.INVALID_SIGNATURE
    assert store2.load_license_bytes() is None

    # LicenseDialog shows immediate warning for expired authentic license
    dlg = LicenseDialog(service=svc, is_startup_gate=False)
    notices = []
    monkeypatch.setattr(dlg, "_show_notice", lambda title, msg, kind="info", **_k: notices.append((title, kind)) or True)
    lic_file = tmp_path / "expired.dlic"
    lic_file.write_bytes(lic_bytes)
    dlg._import_from_path(str(lic_file))
    assert notices and notices[0][1] == "warning"
    dlg.close()
