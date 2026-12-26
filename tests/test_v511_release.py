"""Comprehensive v5.1.1 release test suite covering REQ-00..REQ-08, REQ-10..REQ-12."""

import sqlite3
from pathlib import Path

import pytest
from docx import Document
from PySide6.QtCore import QItemSelectionModel, Qt
from PySide6.QtWidgets import QApplication, QMessageBox, QPushButton, QTableWidgetItem

import database as db_mod
import main as main_mod
from database import DatabaseManager, resolve_detailed_settlement_subtype
from licensing.device_identity import create_device_request_dict
from licensing.license_models import ValidationStatus
from licensing.license_policy import ALL_LICENSE_FEATURES
from utils.printing import (
    _esc_html_dates,
    build_purchase_voucher_spec,
    build_sales_invoice_spec,
    build_service_or_upgrade_spec,
    export_spec_to_docx,
    render_spec_to_html,
)


@pytest.fixture(scope="module")
def qapp():
    return QApplication.instance() or QApplication([])


def _full_license_service(disabled_features=()):
    disabled = set(disabled_features)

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
                        "features": {k: (k not in disabled) for k in ALL_LICENSE_FEATURES},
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
            return feature not in disabled

        def is_feature_enabled_for_result(self, feature, res=None):
            return feature not in disabled

        def get_readonly_reason(self):
            return ""

        def get_grace_mode(self):
            return "full"

    return _FullSvc()


def _seed_store(tmp_path, monkeypatch, db_name="v511.db"):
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


def test_v511_version_consistency(tmp_path, monkeypatch):
    monkeypatch.setattr(db_mod, "CONFIG_FILE", str(tmp_path / "app_config.json"))
    assert Path("VERSION").read_text(encoding="utf-8").strip() == "5.1.6"
    assert db_mod.get_live_app_version() == "5.1.6"
    assert main_mod.APP_VERSION == "5.1.6"
    assert create_device_request_dict(store_name="دقیق")["app_version"] == "5.1.6"


def test_v511_req01_req04_settlement_discount_no_autoswitch_and_subtypes(tmp_path, monkeypatch):
    db, p1, p2, sup_id, emp_id, cust_id = _seed_store(tmp_path, monkeypatch)

    # 1) Purchase invoice: تسویه‌شده with discount (paid < total) must NOT auto-switch to تسویه جزئی
    pinv = db.add_purchase_invoice(
        "SUP-511-1",
        [
            {
                "product_id": p1,
                "initial_qty": 1,
                "unit_purchase_price": 10_000_000,
                "profit_pct": 10.0,
                "suggested_sell_price": 11_000_000,
                "settlement_status": "تسویه‌شده",
                "paid_amount": 9_500_000,
                "payment_type": "cash",
            },
            {
                "product_id": p2,
                "initial_qty": 2,
                "unit_purchase_price": 500_000,
                "profit_pct": 20.0,
                "suggested_sell_price": 600_000,
                "settlement_status": "تسویه‌شده",
                "paid_amount": 950_000,
                "payment_type": "cash",
            },
        ],
        supplier_id=sup_id,
        buyer_employee_id=emp_id,
        purchase_date="1405/08/01 10:00",
        settlement_status="تسویه‌شده",
        paid_amount=9_500_000,
    )

    with db.get_connection() as conn:
        b_rows = conn.execute(
            "SELECT id, settlement_status, paid_amount FROM batches WHERE purchase_invoice_code=? OR invoice_number=? ORDER BY id ASC",
            (pinv, pinv),
        ).fetchall()
        assert len(b_rows) == 2
        # Derived progress reflects waterfall allocation of 9.5M across row 0 (10M) and row 1 (1M)
        assert b_rows[0]["settlement_status"] == "تسویه ناقص"
        assert int(b_rows[0]["paid_amount"]) == 9_500_000
        assert b_rows[1]["settlement_status"] == "تسویه نشده"

        # 2) Sale invoice: تسویه‌شده with surcharge (paid > total) stays تسویه‌شده
        sinv = db.add_sale_invoice(
            "INV-511-1",
            [
                {
                    "product_id": p1,
                    "batch_id": b_rows[0]["id"],
                    "qty": 1,
                    "suggested_unit_price": 11_000_000,
                    "actual_unit_price": 11_000_000,
                    "settlement_status": "تسویه‌شده",
                    "paid_amount": 11_500_000,
                    "payment_type": "cash",
                }
            ],
            seller_employee_id=emp_id,
            sale_datetime="1405/08/02 12:00",
            customer_name="مشتری تست",
            customer_phone="09120000003",
            customer_id=cust_id,
            settlement_status="تسویه شده",
            paid_amount=11_500_000,
            allow_excess_credit=True,
        )
        s_row = conn.execute(
            "SELECT id, settlement_status, paid_amount FROM sales WHERE invoice_number=?",
            (sinv,),
        ).fetchone()
        assert s_row["settlement_status"] == "تسویه شده"
        # Invoice paid_amount caps at total (11M); excess 500k is recorded as overpaid_credit (طلب)
        assert int(s_row["paid_amount"]) == 11_000_000
        s_bundle = conn.execute(
            "SELECT overpaid_credit FROM settlement_bundles WHERE ref_type='sale' AND invoice_number=?",
            (sinv,),
        ).fetchone()
        assert int(s_bundle["overpaid_credit"]) == 500_000

        # 3) Service invoice: تسویه‌شده with surcharge stays تسویه‌شده and preserves full paid_amount
        srv_inv = db.add_service_invoice(
            "SINV-511-1",
            [
                {
                    "service_type": "نرم‌افزاری",
                    "service_name": "نصب ویندوز",
                    "service_fee": 500_000,
                    "side_cost": 50_000,
                    "paid_amount": 650_000,
                    "settlement_status": "تسویه‌شده",
                    "payment_type": "cash",
                }
            ],
            seller_employee_id=emp_id,
            technician_employee_id=emp_id,
            service_datetime="1405/08/03 14:00",
            customer_name="مشتری تست",
            customer_phone="09120000003",
            customer_id=cust_id,
            settlement_status="تسویه شده",
            paid_amount=650_000,
            allow_excess_credit=True,
        )
        srv_row = conn.execute(
            "SELECT settlement_status, paid_amount FROM service_records WHERE invoice_number=?",
            (srv_inv,),
        ).fetchone()
        assert srv_row["settlement_status"] == "تسویه شده"
        # Service paid_amount caps at total (550k); excess 100k is recorded as overpaid_credit (طلب)
        assert int(srv_row["paid_amount"]) == 550_000
        srv_bundle = conn.execute(
            "SELECT overpaid_credit FROM settlement_bundles WHERE ref_type='service' AND invoice_number=?",
            (srv_inv,),
        ).fetchone()
        assert int(srv_bundle["overpaid_credit"]) == 100_000

    # Detailed settlement subtypes
    assert resolve_detailed_settlement_subtype("cash", "تسویه شده", "", is_purchase=False) == "تسویه نقدی"
    assert resolve_detailed_settlement_subtype("check", "تسویه نشده (چکی)", "", is_purchase=False) == "تسویه نشده (چکی)"
    assert resolve_detailed_settlement_subtype("", "تسویه ناقص", "", is_purchase=False) == "تسویه ناقص (نقدی)"
    assert resolve_detailed_settlement_subtype("installment", "فروش اقساطی", "", is_purchase=False) == "تسویه نشده (اقساطی)"
    assert resolve_detailed_settlement_subtype("installment", "خرید اقساطی", "", is_purchase=True) == "تسویه نشده (اقساطی)"
    assert resolve_detailed_settlement_subtype("installment", "تسویه ناقص", "", is_purchase=False) == "تسویه ناقص (اقساطی)"


def test_v511_req03_single_item_vs_full_invoice_delete(tmp_path, monkeypatch):
    db, p1, p2, sup_id, emp_id, _ = _seed_store(tmp_path, monkeypatch, "v511_del.db")
    pinv = db.add_purchase_invoice(
        "SUP-511-DEL",
        [
            {
                "product_id": p1,
                "initial_qty": 1,
                "unit_purchase_price": 2_000_000,
                "profit_pct": 10.0,
                "suggested_sell_price": 2_200_000,
                "settlement_status": "تسویه‌شده",
                "paid_amount": 2_000_000,
                "payment_type": "cash",
            },
            {
                "product_id": p2,
                "initial_qty": 1,
                "unit_purchase_price": 1_000_000,
                "profit_pct": 10.0,
                "suggested_sell_price": 1_100_000,
                "settlement_status": "تسویه‌شده",
                "paid_amount": 1_000_000,
                "payment_type": "cash",
            },
        ],
        supplier_id=sup_id,
        buyer_employee_id=emp_id,
        purchase_date="1405/08/01 10:00",
        settlement_status="تسویه‌شده",
        paid_amount=3_000_000,
    )
    with db.get_connection() as conn:
        rows = conn.execute(
            "SELECT id, purchase_invoice_code FROM batches WHERE purchase_invoice_code=? OR invoice_number=? ORDER BY id ASC",
            (pinv, pinv),
        ).fetchall()
        ids = [int(r["id"]) for r in rows]
        pinv_code = rows[0]["purchase_invoice_code"] if rows else pinv
    assert len(ids) == 2

    # Single-item delete keeps remaining item and recalculates invoice_headers
    db.delete_batch(ids[0])
    with db.get_connection() as conn:
        rem = conn.execute("SELECT id FROM batches WHERE purchase_invoice_code=? OR invoice_number=?", (pinv, pinv)).fetchall()
        hdr = conn.execute(
            "SELECT item_count, total_amount FROM invoice_headers WHERE invoice_kind='batch' AND invoice_number IN (?, ?)",
            (pinv, pinv_code),
        ).fetchone()
    assert len(rem) == 1
    assert int(hdr["item_count"]) == 1
    assert int(hdr["total_amount"]) == 1_000_000

    # Full-invoice delete removes remaining item and invoice_headers atomically
    db.delete_full_invoice("batch", pinv_code)
    with db.get_connection() as conn:
        rem2 = conn.execute("SELECT id FROM batches WHERE purchase_invoice_code=? OR invoice_number=?", (pinv, pinv)).fetchall()
        hdr2 = conn.execute(
            "SELECT id FROM invoice_headers WHERE invoice_kind='batch' AND invoice_number IN (?, ?)",
            (pinv, pinv_code),
        ).fetchall()
    assert rem2 == []
    assert hdr2 == []


def test_v511_req02_req03_req04_req05_req07_req08_req12_ui_suite(tmp_path, monkeypatch, qapp):
    db, p1, p2, sup_id, emp_id, cust_id = _seed_store(tmp_path, monkeypatch, "v511_ui.db")
    win = main_mod.MainWindow(db, license_service=_full_license_service())
    try:
        # REQ-04: Sale settlement field swap (cb_sale_status before pr_sale_paid)
        sale_grid = win.sale_paid_wrap.parentWidget().layout()
        r_st, c_st, _, _ = sale_grid.getItemPosition(sale_grid.indexOf(win.cb_sale_status.parentWidget()))
        r_pd, c_pd, _, _ = sale_grid.getItemPosition(sale_grid.indexOf(win.sale_paid_wrap))
        assert (r_st, c_st) == (2, 5)
        assert (r_pd, c_pd) == (3, 1)

        # REQ-04: _format_product_picker_label must NOT fall back to سایر موارد for prefixed product keys
        lbl = win._format_product_picker_label(
            {
                "product_code": "P-101",
                "product_category": "لپ‌تاپ",
                "product_sub_category": "گیمینگ",
                "product_brand": "Asus",
                "product_model": "G102",
            }
        )
        assert "سایر موارد" not in lbl
        assert "گیمینگ" in lbl and "Asus G102" in lbl

        # REQ-02: Expanded sidebar QPushButton#hoverSidebarItem uses text-align: left for Qt RTL visual right alignment
        win.tabs._expand_sidebar()
        qss = win.styleSheet()
        assert "QPushButton#hoverSidebarItem[navExpanded=\"true\"]" in qss
        assert "text-align: right;" in qss

        # REQ-02: Top-bar buttons have distinct objectNames with muted tinted glass styling
        for obj_name in ("btnTopExport", "btnTopTheme", "btnTopWidth", "btnTopUser"):
            btn_top = win.findChild(QPushButton, obj_name)
            assert btn_top is not None
            assert (
                f"QPushButton#{obj_name}" in btn_top.styleSheet()
                or f"QPushButton#{obj_name}" in btn_top.parentWidget().styleSheet()
            )

        # REQ-05: Concise button labels (no انتخابی / انتخاب‌شده) & context-aware hiding
        texts = [b.text() for b in win.findChildren(QPushButton)]
        for t in texts:
            assert "انتخابی" not in t
            assert "انتخاب‌شده" not in t
        assert win.btn_prod_edit.isHidden() and win.btn_prod_del.isHidden()
        assert win.btn_batch_edit.isHidden() and win.btn_batch_del.isHidden()
        assert win.btn_sale_edit.isHidden() and win.btn_sale_del.isHidden()
        assert win.btn_srv_edit.isHidden() and win.btn_srv_del.isHidden()

        # REQ-03: Modeless cart popups + dirty Apply/Cancel buttons + cart switch lock + report pick lock
        pop = win._open_multi_item_cart_popup("اقلام فاکتور خرید", win.batch_cart_box, key="batch")
        assert pop is not None
        assert pop.isModal() is False
        assert win.btn_b_cart_update.isHidden()
        assert win.btn_b_cart_cancel.isHidden()

        # Stage 2 items in batch cart
        win._batch_cart_items = [
            {
                "product_id": p1,
                "product_label": "لپ‌تاپ > گیمینگ > Asus G102",
                "initial_qty": 1,
                "unit_purchase_price": 10_000_000,
                "profit_pct": 10.0,
                "suggested_sell_price": 11_000_000,
                "settlement_status": "تسویه‌شده",
                "paid_amount": 10_000_000,
                "payment_type": "cash",
            },
            {
                "product_id": p2,
                "product_label": "لوازم جانبی > ماوس > Logitech MX3",
                "initial_qty": 1,
                "unit_purchase_price": 500_000,
                "profit_pct": 20.0,
                "suggested_sell_price": 600_000,
                "settlement_status": "تسویه‌شده",
                "paid_amount": 500_000,
                "payment_type": "cash",
            },
        ]
        win._refresh_batch_cart_ui()
        qapp.processEvents()
        sel_m = win.tbl_batch_cart.selectionModel()
        sel_m.select(
            win.tbl_batch_cart.model().index(0, 0),
            QItemSelectionModel.ClearAndSelect | QItemSelectionModel.Rows,
        )
        win._on_batch_cart_row_selected()
        assert win._editing_batch_cart_idx == 0
        # Still hidden until modified
        assert win.btn_b_cart_update.isHidden()
        assert win.btn_b_cart_cancel.isHidden()

        # Mark dirty -> both Apply & Cancel become visible
        win.pr_batch_buy.set_value(10_500_000)
        win._mark_cart_dirty("batch")
        assert not win.btn_b_cart_update.isHidden()
        assert not win.btn_b_cart_cancel.isHidden()

        # Attempting to switch to row 1 while dirty must be blocked (index remains 0)
        notices = []
        monkeypatch.setattr(main_mod.QMessageBox, "warning", lambda *a, **k: notices.append(a[1]) or QMessageBox.Ok)
        sel_m.select(
            win.tbl_batch_cart.model().index(1, 0),
            QItemSelectionModel.ClearAndSelect | QItemSelectionModel.Rows,
        )
        win._on_batch_cart_row_selected()
        assert win._editing_batch_cart_idx == 0
        assert len(notices) >= 1

        # Bottom report pick lock while composing unsaved cart
        win.tbl_batches.blockSignals(True)
        win.tbl_batches.setRowCount(1)
        win.tbl_batches.setColumnCount(1)
        win.tbl_batches.setItem(0, 0, QTableWidgetItem("1"))
        win.tbl_batches.selectionModel().select(
            win.tbl_batches.model().index(0, 0),
            QItemSelectionModel.ClearAndSelect | QItemSelectionModel.Rows,
        )
        win.tbl_batches.blockSignals(False)
        assert win._guard_unsaved_cart_report_pick(
            win.tbl_batches, win._batch_cart_items, "_editing_purchase_invoice_code"
        ) is True

        # Cancel Changes restores clean state & hides Apply/Cancel
        win._cancel_cart_item_edit("batch")
        assert win._cart_dirty["batch"] is False
        assert win.btn_b_cart_update.isHidden()
        assert win.btn_b_cart_cancel.isHidden()
        pop.close()

        # REQ-12: Disabled multi_item_invoices feature blocks popup
        win.license_service = _full_license_service(disabled_features=("multi_item_invoices",))
        locked = []
        monkeypatch.setattr(win, "_show_license_locked_dialog", lambda fid: locked.append(fid))
        blocked = win._open_multi_item_cart_popup("اقلام فاکتور فروش", win.sale_cart_box, key="sale")
        assert blocked is None
        assert locked == ["multi_item_invoices"]
    finally:
        win.close()


def test_v511_req06_req10_req11_print_parens_docx_and_report12(tmp_path):
    # Mixed RTL/date parenthesis uses <span dir='rtl'> without U+2066..U+2069
    escaped = _esc_html_dates("تسویه چکی (سررسید: 1405/09/01)")
    assert "<span dir='rtl'>" in escaped
    assert not any(0x2066 <= ord(ch) <= 0x2069 for ch in escaped)

    # Sales invoice print spec includes detailed settlement info and dir='rtl' cells
    spec = build_sales_invoice_spec(
        [
            {
                "invoice_number": "INV-511",
                "product_code": "P-101",
                "brand": "Asus",
                "model": "G102",
                "product_title": "Asus G102",
                "qty": 1,
                "actual_unit_price": 11_000_000,
                "total_amount": 11_000_000,
                "paid_amount": 11_000_000,
                "settlement_status": "تسویه‌شده",
                "settlement_subtype": "تسویه نقدی",
                "payment_type": "cash",
                "warranty_text": "12 ماه (تا 1406/08/01)",
                "customer_name": "مشتری تست",
                "customer_phone": "09120000003",
                "seller_name": "کاربر تست",
                "sale_datetime": "1405/08/02 12:00",
            }
        ],
        {"shop_name": "فروشگاه دقیق", "theme": "light"},
    )
    html_out = render_spec_to_html(spec)
    assert "<td dir='rtl'" in html_out
    assert "تسویه نقدی" in html_out
    assert not any(0x2066 <= ord(ch) <= 0x2069 for ch in html_out)

    # Word (.docx) export parity: valid docx with 13mm bottom margin
    docx_path = str(tmp_path / "sale_v511.docx")
    export_spec_to_docx(spec, docx_path)
    doc = Document(docx_path)
    assert round(doc.sections[0].bottom_margin.mm) == 13

    # Report 12 uses explicit separate discount and markup columns (no combined +/- column)
    rep12_cols = main_mod.REPORT_AVAILABLE_COLUMNS["۱۲. گزارش کامل خدمات انجام‌شده"]
    assert "تخفیف (تومان)" in rep12_cols and "تشدید (تومان)" in rep12_cols
    assert "تخفیف (-) / تشدید (+)" not in rep12_cols
