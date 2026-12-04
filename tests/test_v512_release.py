"""Comprehensive v5.1.2 release test suite covering Phases 2-5 (REQ-00..REQ-04)."""

import json
from pathlib import Path

import pytest
from PySide6.QtCore import QEvent, QPointF, Qt
from PySide6.QtGui import QMouseEvent
from PySide6.QtWidgets import QApplication, QMessageBox

import database as db_mod
import main as main_mod
from database import DatabaseManager, validate_schema_column_order
from licensing.device_identity import create_device_request_dict
from licensing.license_models import ValidationStatus
from licensing.license_policy import ALL_LICENSE_FEATURES
from scripts.build_nuitka import _to_pe_version_4part
from utils import datetime_format
from utils.printing import (
    build_sales_invoice_spec,
    build_section_table_spec,
)
from utils_and_widgets import PriceInput, QuantitySelector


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
        license = type(
            "_Lic",
            (),
            {
                "payload": type(
                    "_P",
                    (),
                    {
                        "license_type": "perpetual",
                        "customer_name": "تست",
                        "expiry_warning_days": 14,
                        "features": {k: True for k in ALL_LICENSE_FEATURES},
                    },
                )()
            },
        )()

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


def _seed_store(tmp_path, monkeypatch, db_name="v512.db"):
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


def test_v512_version_and_pe_4part_metadata(tmp_path, monkeypatch):
    monkeypatch.setattr(db_mod, "CONFIG_FILE", str(tmp_path / "app_config.json"))
    assert Path("VERSION").read_text(encoding="utf-8").strip() in ("5.1.2", "5.1.3", "5.1.4", "5.1.5")
    assert db_mod.get_live_app_version() in ("5.1.2", "5.1.3", "5.1.4", "5.1.5")
    assert main_mod.APP_VERSION in ("5.1.2", "5.1.3", "5.1.4", "5.1.5")
    assert create_device_request_dict(store_name="دقیق")["app_version"] in ("5.1.2", "5.1.3", "5.1.4", "5.1.5")
    cfg_disk = json.loads(Path("app_config.json").read_text(encoding="utf-8"))
    assert cfg_disk["app_version"] in ("5.1.2", "5.1.3", "5.1.4", "5.1.5")
    assert _to_pe_version_4part("5.1.2") == "5.1.2.0"
    assert _to_pe_version_4part("5.1.2.4") == "5.1.2.4"


def test_v512_phase2_db_indexes_audit_timestamps_and_defaults(tmp_path, monkeypatch):
    db, p1, _, sup_id, emp_id, cust_id = _seed_store(tmp_path, monkeypatch, "v512_db.db")
    with db.get_connection() as conn:
        validate_schema_column_order(conn)
        idx_names = {
            r["name"]
            for r in conn.execute("SELECT name FROM sqlite_master WHERE type='index'").fetchall()
        }
        for expected_idx in (
            "idx_service_records_cust_dt",
            "idx_service_records_cust_phone",
            "idx_proforma_items_prod",
            "idx_proforma_items_batch",
            "idx_audit_logs_activity",
        ):
            assert expected_idx in idx_names

        # System audit timestamps are excluded from calendar migration
        discovered = datetime_format.discover_datetime_columns(conn)
        for tbl_spec in discovered.values():
            for forbidden in ("created_at", "updated_at", "last_modified_at", "last_login_at"):
                assert forbidden not in tbl_spec["datetime_cols"]
                assert forbidden not in tbl_spec["date_cols"]

    # Float default_profit_pct preserved by reconcile_app_config
    rec, _ = db_mod.reconcile_app_config({"default_profit_pct": 17.5})
    assert rec["default_profit_pct"] == pytest.approx(17.5)

    # Empty sale_datetime / service_datetime default to active calendar/time format
    b_code = db.add_purchase_invoice(
        "SUP-512-1",
        [{"product_id": p1, "initial_qty": 3, "unit_purchase_price": 5_000_000, "suggested_sell_price": 6_000_000}],
        supplier_id=sup_id,
        buyer_employee_id=emp_id,
        purchase_date="1405/08/01 09:00:00",
        paid_amount=15_000_000,
    )
    with db.get_connection() as conn:
        bid = int(conn.execute("SELECT id FROM batches WHERE invoice_number=?", (b_code,)).fetchone()["id"])
    sinv = db.add_sale_invoice(
        "INV-512-DEF",
        [{"product_id": p1, "batch_id": bid, "qty": 1, "suggested_unit_price": 6_000_000, "actual_unit_price": 6_000_000}],
        seller_employee_id=emp_id,
        customer_name="مشتری تست",
        customer_id=cust_id,
        sale_datetime="",
        paid_amount=6_000_000,
    )
    srv_inv = db.add_service_invoice(
        "SINV-512-DEF",
        [{"service_type": "نرم‌افزاری", "service_name": "نصب", "service_fee": 200_000, "side_cost": 0}],
        seller_employee_id=emp_id,
        technician_employee_id=emp_id,
        service_datetime="",
        paid_amount=200_000,
    )
    with db.get_connection() as conn:
        srow = conn.execute("SELECT id, sale_datetime, created_at FROM sales WHERE invoice_number=?", (sinv,)).fetchone()
        srv_row = conn.execute("SELECT service_datetime FROM service_records WHERE invoice_number=?", (srv_inv,)).fetchone()
        assert bool(srow["sale_datetime"].strip())
        assert bool(srv_row["service_datetime"].strip())
        orig_created = srow["created_at"]

    # Calendar migration must NOT overwrite created_at
    datetime_format.migrate_database_datetime(db, "gregorian", "24h", create_backup=False)
    with db.get_connection() as conn:
        after_created = conn.execute("SELECT created_at FROM sales WHERE id=?", (srow["id"],)).fetchone()["created_at"]
        assert after_created == orig_created


def test_v512_phase3_strict_newest_first_ordering_and_reports(tmp_path, monkeypatch, qapp):
    # Millisecond precision in chronological_sort_key
    k1 = datetime_format.chronological_sort_key("2026-12-02 01:15:03.100")
    k2 = datetime_format.chronological_sort_key("2026-12-02 01:15:03.250")
    assert k1 is not None and k2 is not None and k2 > k1

    db, p1, p2, sup_id, emp_id, cust_id = _seed_store(tmp_path, monkeypatch, "v512_order.db")
    today_d = datetime_format.get_today_date("jalali")
    # Interleave 1) purchase -> 2) multi-item sale -> 3) service -> 4) newer 1-item sale
    b1 = db.add_purchase_invoice(
        "SUP-ORD-1",
        [{"product_id": p1, "initial_qty": 5, "unit_purchase_price": 4_000_000, "suggested_sell_price": 5_000_000}],
        supplier_id=sup_id,
        buyer_employee_id=emp_id,
        purchase_date=f"{today_d} 08:00:00",
        paid_amount=20_000_000,
    )
    with db.get_connection() as conn:
        bid = int(conn.execute("SELECT id FROM batches WHERE invoice_number=?", (b1,)).fetchone()["id"])
        conn.execute("UPDATE batches SET created_at='2026-12-02 08:00:00.100', updated_at='2026-12-02 08:00:00.100' WHERE id=?", (bid,))
        conn.commit()

    db.add_sale_invoice(
        "INV-ORD-MULTI",
        [
            {"product_id": p1, "batch_id": bid, "qty": 1, "suggested_unit_price": 5_000_000, "actual_unit_price": 5_000_000},
            {"product_id": p1, "batch_id": bid, "qty": 1, "suggested_unit_price": 5_000_000, "actual_unit_price": 5_000_000},
        ],
        seller_employee_id=emp_id,
        customer_name="مشتری ۱",
        customer_id=cust_id,
        sale_datetime=f"{today_d} 09:00:00",
        paid_amount=10_000_000,
    )
    db.add_service_invoice(
        "SINV-ORD-1",
        [{"service_type": "فنی", "service_name": "تست", "service_fee": 300_000, "side_cost": 0}],
        seller_employee_id=emp_id,
        technician_employee_id=emp_id,
        service_datetime=f"{today_d} 10:00:00",
        paid_amount=300_000,
    )
    db.add_sale_invoice(
        "INV-ORD-NEWEST",
        [{"product_id": p1, "batch_id": bid, "qty": 1, "suggested_unit_price": 5_000_000, "actual_unit_price": 5_000_000}],
        seller_employee_id=emp_id,
        customer_name="مشتری جدید",
        customer_id=cust_id,
        sale_datetime=f"{today_d} 11:00:00",
        paid_amount=5_000_000,
    )
    with db.get_connection() as conn:
        conn.execute("UPDATE sales SET updated_at='2026-12-02 09:00:00.200' WHERE invoice_number='INV-ORD-MULTI'")
        conn.execute("UPDATE service_records SET updated_at='2026-12-02 10:00:00.300' WHERE invoice_number='SINV-ORD-1'")
        conn.execute("UPDATE sales SET updated_at='2026-12-02 11:00:00.400' WHERE invoice_number='INV-ORD-NEWEST'")
        conn.commit()

    # Add a brand-new employee (updated_at is NULL on insert)
    db.add_employee("کاربر جدیدتر", "فروشنده", "09120000099", "فروشنده")

    win = main_mod.MainWindow(db, license_service=_full_license_service())
    try:
        win.refresh_all_data()
        # Newly created employee appears at Row 0 of tbl_employees
        assert win.tbl_employees.item(0, 1).text() == "کاربر جدیدتر"

        # Comprehensive Report "همه" must show newest record strictly at Row 0
        win.cb_rep_type.setCurrentText("همه (گزارش جامع خرید، فروش و خدمات)")
        win._update_report_live()
        rep_headers = [win.tbl_report.horizontalHeaderItem(c).text() for c in range(win.tbl_report.columnCount())]
        ref_col = next(i for i, h in enumerate(rep_headers) if "فاکتور" in h or "مرجع" in h)
        assert win.tbl_report.item(0, ref_col).text() == "INV-ORD-NEWEST"
        assert win.tbl_report.item(1, ref_col).text() == "SINV-ORD-1"
    finally:
        win.close()


def test_v512_phase4_proforma_convert_widgets_and_theme_sync(tmp_path, monkeypatch, qapp):
    db, p1, _, sup_id, emp_id, cust_id = _seed_store(tmp_path, monkeypatch, "v512_p4.db")
    b_code = db.add_purchase_invoice(
        "SUP-PF-512",
        [{"product_id": p1, "initial_qty": 2, "unit_purchase_price": 4_000_000, "suggested_sell_price": 5_000_000}],
        supplier_id=sup_id,
        buyer_employee_id=emp_id,
        purchase_date="1405/08/01 10:00:00",
        paid_amount=8_000_000,
    )
    with db.get_connection() as conn:
        bid = int(conn.execute("SELECT id FROM batches WHERE invoice_number=?", (b_code,)).fetchone()["id"])
    pf_no = db.add_proforma_invoice(
        "PI-512",
        [
            {
                "item_kind": "product",
                "product_id": p1,
                "batch_id": bid,
                "qty": 1,
                "suggested_unit_price": 5_000_000,
                "actual_unit_price": 5_000_000,
                "settlement_status": "تسویه‌شده",
                "paid_amount": 5_000_000,
                "payment_type": "cash",
            }
        ],
        customer_id=cust_id,
        customer_name="مشتری تست",
        seller_employee_id=emp_id,
        proforma_datetime="1405/08/02 10:00:00",
    )
    with db.get_connection() as conn:
        pf_id = int(conn.execute("SELECT id FROM proforma_invoices WHERE proforma_number=?", (pf_no,)).fetchone()["id"])

    # PriceInput cursor preservation & QuantitySelector single emission
    pr = PriceInput(db)
    pr.setText("1,234,567")
    pr.setCursorPosition(3)
    ev = QMouseEvent(QEvent.MouseButtonPress, QPointF(5, 5), Qt.LeftButton, Qt.LeftButton, Qt.NoModifier)
    pr.mousePressEvent(ev)
    assert pr.selectedText() == ""  # No forced selectAll on mouse click

    qty_sel = QuantitySelector(50)
    emitted = []
    qty_sel.qtyChanged.connect(emitted.append)
    qty_sel._on_change("۱۲")
    assert len(emitted) == 1 and emitted[0] == 12

    win = main_mod.MainWindow(db, license_service=_full_license_service())
    try:
        # Cart popup WA_DeleteOnClose + _has_unsaved_active_form_edits proforma guard
        pop = win._open_multi_item_cart_popup("اقلام فاکتور خرید", win.batch_cart_box, key="batch")
        assert pop.testAttribute(Qt.WA_DeleteOnClose) is True
        pop.close()

        win.selected_proforma_id = pf_id
        assert win._has_unsaved_active_form_edits() is True

        # Proforma conversion no longer crashes with AttributeError: _ask_yes_no
        monkeypatch.setattr(main_mod, "_ask_yes_no", lambda *a, **k: True)
        monkeypatch.setattr(main_mod.QMessageBox, "information", staticmethod(lambda *a, **k: QMessageBox.Ok))
        win._convert_selected_proforma_to_sale()
        det = db.get_proforma_detail(pf_id)
        assert det["status"] == "converted"
        assert bool(det["converted_sale_invoice"])
    finally:
        win.close()


def test_v512_phase5_print_header_sync_and_extra_cost_mode(tmp_path, monkeypatch, qapp):
    # section_table_spec maps suppliers, customers, employees, service_catalog headers accurately
    sup_spec = build_section_table_spec(
        "suppliers",
        ["شناسه", "نام تأمین‌کننده", "تلفن تماس", "تعداد فاکتورهای خرید", "مجموع مبلغ خرید (تومان)", "مجموع پرداخت‌شده (تومان)", "مانده بدهی (تومان)"],
        [["1", "تأمین‌کننده الف", "09120000001", "7", "10,000,000", "6,000,000", "4,000,000"]],
        shop_info={"shop_name": "دقیق"},
    )
    assert sup_spec.rows[0][3] == "۷"

    cust_spec = build_section_table_spec(
        "customers",
        ["شناسه", "نام مشتری", "شماره تماس", "تعداد خرید", "جمع کل خرید (تومان)", "مجموع پرداختی (تومان)", "مانده بدهی (تومان)", "اقساط معوق"],
        [["1", "مشتری الف", "09120000002", "3", "5,000,000", "4,000,000", "1,000,000", "2"]],
        shop_info={"shop_name": "دقیق"},
    )
    assert cust_spec.rows[0][7] == "۲"

    emp_spec = build_section_table_spec(
        "employees",
        ["شناسه", "نام کاربر", "نقش", "تلفن تماس", "سطح دسترسی", "وضعیت فعالیت", "تاریخ ایجاد"],
        [["1", "علی", "فروشنده", "09120000003", "فروش", "فعال", "1405/08/01"]],
        shop_info={"shop_name": "دقیق"},
    )
    assert emp_spec.rows[0][2] == "فروشنده"

    # build_sales_invoice_spec does NOT double-count proportional extra_cost_total
    sale_spec = build_sales_invoice_spec(
        [
            {
                "invoice_number": "INV-EX-512",
                "product_title": "Asus G102",
                "qty": 1,
                "actual_unit_price": 10_000_000,
                "total_amount": 10_000_000,
                "paid_amount": 10_000_000,
                "settlement_status": "تسویه‌شده",
                "hdr_extra_cost_total": 500_000,
                "hdr_extra_cost_mode": "proportional",
                "customer_name": "مشتری",
                "sale_datetime": "1405/08/01 10:00",
            }
        ],
        {"shop_name": "دقیق"},
    )
    assert all(k != "هزینه جانبی فاکتور" for k, _ in sale_spec.summary_pairs)

    # _build_print_builder_for_selection("upgrades", ...) scrapes tbl_upgrades headers accurately
    db, *_ = _seed_store(tmp_path, monkeypatch, "v512_print.db")
    win = main_mod.MainWindow(db, license_service=_full_license_service())
    try:
        from PySide6.QtWidgets import QTableWidget, QTableWidgetItem
        tbl = QTableWidget(1, 9)
        headers = [
            "شناسه", "تاریخ ارتقا", "کد محموله کالا", "تعداد کالا",
            "قطعه مصرفی", "بهای واحد قطعه", "اجرت واحد", "مجموع هزینه ارتقا (تومان)", "مسئول ارتقا",
        ]
        tbl.setHorizontalHeaderLabels(headers)
        vals = ["1", "1405/08/05", "PINV-1001", "2", "SSD 1TB", "3,000,000", "500,000", "7,000,000", "رضا"]
        for c, v in enumerate(vals):
            tbl.setItem(0, c, QTableWidgetItem(v))
        tbl.selectRow(0)
        _, builder = win._build_print_builder_for_selection("upgrades", tbl, [0])
        spec = builder.spec
        assert spec.rows[0][1] == "۱۴۰۵/۰۸/۰۵"
        assert spec.rows[0][2] == "SSD 1TB"
        assert spec.rows[0][4] == "۲"
        assert spec.rows[0][5] == "۷٬۰۰۰٬۰۰۰"
    finally:
        win.close()
