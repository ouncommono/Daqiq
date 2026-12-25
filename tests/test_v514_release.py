"""Daqiq v5.1.4 hotfix & completion test suite: static AST gates, SettlementConfigDialog, Qt lifecycle, and unmocked full-UI crawl."""
from __future__ import annotations

import ast
import json
import os
import pathlib
import sys

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from PySide6.QtWidgets import QApplication, QMainWindow

import database as db_mod
import main as main_mod
from licensing.device_identity import create_device_request_dict
from utils_and_widgets import SettlementConfigDialog, qt_is_valid


def _ensure_qapp() -> QApplication:
    app = QApplication.instance()
    if app is None:
        app = QApplication(sys.argv[:1])
    return app


def test_v514_version_consistency():
    assert pathlib.Path("VERSION").read_text(encoding="utf-8").strip() == "5.1.6"
    assert db_mod.get_live_app_version() == "5.1.6"
    assert main_mod.APP_VERSION == "5.1.6"
    assert create_device_request_dict(store_name="دقیق")["app_version"] == "5.1.6"


def test_v514_static_mainwindow_method_resolution():
    src = pathlib.Path("main.py").read_text(encoding="utf-8")
    tree = ast.parse(src, filename="main.py")
    mw = next(n for n in tree.body if isinstance(n, ast.ClassDef) and n.name == "MainWindow")
    methods = {n.name for n in mw.body if isinstance(n, (ast.FunctionDef, ast.AsyncFunctionDef))}
    attrs = set(methods)
    for n in ast.walk(mw):
        if isinstance(n, ast.Assign):
            for t in n.targets:
                if isinstance(t, ast.Attribute) and isinstance(t.value, ast.Name) and t.value.id == "self":
                    attrs.add(t.attr)
        elif isinstance(n, ast.AnnAssign) and isinstance(n.target, ast.Attribute) and isinstance(n.target.value, ast.Name) and n.target.value.id == "self":
            attrs.add(n.target.attr)
    qt_attrs = set(dir(QMainWindow))
    missing = [
        (n.lineno, n.func.attr)
        for n in ast.walk(mw)
        if isinstance(n, ast.Call)
        and isinstance(n.func, ast.Attribute)
        and isinstance(n.func.value, ast.Name)
        and n.func.value.id == "self"
        and n.func.attr not in attrs
        and n.func.attr not in qt_attrs
    ]
    assert not missing, f"Unresolved MainWindow self.method() calls: {missing}"
    assert callable(getattr(main_mod, "_qt_is_valid", None))
    assert callable(getattr(main_mod, "build_proforma_invoice_spec", None))
    assert hasattr(main_mod.MainWindow, "_build_print_shop_info")


def test_v514_settlement_config_dialog_all_scenarios(tmp_path):
    _ensure_qapp()
    db = db_mod.DatabaseManager(str(tmp_path / "settle_dlg.db"))

    # 1. Partial Installment under تسویه ناقص
    dlg1 = SettlementConfigDialog(db, total_amount=10_000_000, settlement_status="تسویه ناقص", settlement_subtype="تسویه اقساطی", paid_amount=2_000_000)
    res1 = dlg1.get_result()
    assert res1["settlement_status"] == "تسویه ناقص"
    assert res1["settlement_subtype"] == "تسویه ناقص (اقساطی)"
    assert res1["payment_type"] == "installment"
    assert res1["paid_amount"] == 2_000_000
    dlg1.close()

    # 2. Multi-check under تسویه شده (cleared checks via unified component composer)
    dlg2 = SettlementConfigDialog(db, total_amount=8_000_000, settlement_status="تسویه شده", settlement_subtype="تسویه چکی", paid_amount=8_000_000)
    dlg2._clear_all_components()
    dlg2.pr_chk_amt.set_value(4_000_000)
    dlg2.cb_chk_status.setCurrentIndex(dlg2.cb_chk_status.findData("cleared"))
    dlg2._add_check_component()
    dlg2.pr_chk_amt.set_value(4_000_000)
    dlg2.cb_chk_status.setCurrentIndex(dlg2.cb_chk_status.findData("cleared"))
    dlg2._add_check_component()
    res2 = dlg2.get_result()
    assert res2["settlement_status"] == "تسویه شده"
    assert res2["payment_type"] == "check"
    assert len(res2["checks"]) == 2
    dlg2.close()

    # 3. Split / Mixed payment (نقدی + چکی در انتظار وصول + اقساطی): pending cheque is NOT finalized paid cash
    dlg3 = SettlementConfigDialog(db, total_amount=12_000_000, settlement_status="تسویه ناقص", settlement_subtype="ترکیبی (چندروشی)")
    dlg3._clear_all_components()
    dlg3.pr_cash_amt.set_value(3_000_000)
    dlg3._add_cash_component()
    dlg3.pr_chk_amt.set_value(4_000_000)
    dlg3.cb_chk_status.setCurrentIndex(dlg3.cb_chk_status.findData("pending"))
    dlg3._add_check_component()
    dlg3.pr_inst_amt.set_value(5_000_000)
    dlg3.pr_inst_down.set_value(0)
    dlg3._add_installment_component()
    res3 = dlg3.get_result()
    assert res3["paid_amount"] == 3_000_000
    assert "نقدی" in res3["settlement_subtype"] and "چکی" in res3["settlement_subtype"] and "اقساطی" in res3["settlement_subtype"]
    assert res3["split_breakdown"] == {"cash": 3_000_000, "check": 4_000_000, "installment": 5_000_000}
    dlg3.close()


def test_v514_full_ui_crawl_zero_crashes(tmp_path, monkeypatch):
    app = _ensure_qapp()
    monkeypatch.setattr(main_mod.QMessageBox, "information", lambda *a, **k: None)
    monkeypatch.setattr(main_mod.QMessageBox, "warning", lambda *a, **k: None)

    db = db_mod.DatabaseManager(str(tmp_path / "crawl.db"))
    sup_id = db.add_supplier("تأمین‌کننده تست", "09121112233", "تهران", "")
    cust_id = db.add_customer("مشتری تست", "09123334455", "", "", "")
    emp_id = db.add_employee("فروشنده اول", "فروشنده", "09120001122", "فروشنده")
    db.add_product("P1", "گوشی A55", "موبایل", "گوشی", "Samsung", "A55", {}, "", reorder_point=1)
    with db.get_connection() as conn:
        pid = int(conn.execute("SELECT id FROM products WHERE code='P1'").fetchone()[0])

    db.add_purchase_invoice(
        "PINV-CRAWL",
        [{"product_id": pid, "initial_qty": 5, "unit_purchase_price": 10_000_000, "suggested_sell_price": 12_000_000}],
        supplier_id=sup_id,
        buyer_employee_id=emp_id,
        purchase_date="1404/02/01 10:00:00",
        settlement_status="تسویه جزئی",
        settlement_subtype="تسویه چکی",
        paid_amount=4_000_000,
        payment_type="check",
        check_due_date="1404/03/01",
    )
    with db.get_connection() as conn:
        bid = int(conn.execute("SELECT id FROM batches ORDER BY id DESC LIMIT 1").fetchone()[0])

    db.add_sale_invoice(
        "INV-CRAWL",
        [{"product_id": pid, "batch_id": bid, "qty": 1, "suggested_unit_price": 12_000_000, "actual_unit_price": 12_000_000}],
        seller_employee_id=emp_id,
        customer_id=cust_id,
        customer_name="مشتری تست",
        sale_datetime="1404/02/02 11:00:00",
        settlement_status="تسویه جزئی",
        settlement_subtype="تسویه اقساطی",
        paid_amount=3_000_000,
        payment_type="installment",
        installment_plan={"count": 3, "down_payment": 3_000_000, "interval_days": 30, "start_due_date": "1404/03/02"},
    )
    pf_num = db.add_proforma_invoice(
        "PF-CRAWL",
        [{"item_kind": "product", "product_id": pid, "batch_id": bid, "qty": 1, "suggested_unit_price": 12_000_000, "actual_unit_price": 12_000_000}],
        proforma_datetime="1404/02/03 12:00:00",
        customer_id=cust_id,
        customer_name="مشتری تست",
    )
    assert pf_num == "PF-CRAWL"

    win = main_mod.MainWindow(db)
    try:
        win.refresh_all_data()
        # 1. Crawl all main tabs + toggle theme repeatedly
        for idx in range(win.tabs.count()):
            win.tabs.setCurrentIndex(idx)
            app.processEvents()
        win._toggle_theme()
        win._toggle_theme()
        win.refresh_all_data()

        # 2. Open & close modeless multi-item cart popup repeatedly + toggle theme (libshiboken stress)
        pop = win._open_multi_item_cart_popup("سبد تست", win.batch_cart_box, key="batch")
        assert pop is not None and qt_is_valid(pop)
        win._toggle_theme()
        pop.close()
        app.processEvents()
        assert qt_is_valid(win.tbl_batch_cart)
        assert qt_is_valid(win.btn_b_cart_update)
        win._refresh_batch_cart_ui()
        win._apply_employee_permissions()

        # 3. Open SettlementConfigDialog on all 4 tabs
        for k in ("batch", "sale", "pf", "srv"):
            sdlg = win._open_settlement_dialog(k, exec_dialog=False)
            assert sdlg is not None and qt_is_valid(sdlg)
            sdlg.close()

        # 4. Proforma print spec + Supplier/Customer print builder paths
        assert win.tbl_proformas.rowCount() >= 1
        win.tbl_proformas.selectRow(0)
        title_pf, builder_pf = win._build_print_builder_for_selection("proforma", win.tbl_proformas, [0])
        assert title_pf and "<!DOCTYPE html>" in builder_pf(is_a5=True)

        shop_info = win._build_print_shop_info()
        assert shop_info["shop_name"]
    finally:
        win.close()
        app.processEvents()
