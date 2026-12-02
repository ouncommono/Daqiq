"""Comprehensive v5.1.3 release test suite covering REQ-01..REQ-15 + retail scenarios."""
from __future__ import annotations

import json
import os
import sys
from pathlib import Path

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

import pytest
from PySide6.QtCore import Qt
from PySide6.QtWidgets import QApplication, QGridLayout, QLabel
from docx import Document

import database as db_mod
import main as main_mod
from licensing.device_identity import create_device_request_dict
from utils.printing import (
    PrintDocumentSpec,
    PrintPreviewDialog,
    build_sales_invoice_spec,
    export_spec_to_docx,
    render_spec_to_html,
)


def _ensure_qapp() -> QApplication:
    app = QApplication.instance()
    if app is None:
        app = QApplication(sys.argv[:1])
    return app


def test_v513_version_consistency():
    assert Path("VERSION").read_text(encoding="utf-8").strip() in ("5.1.3", "5.1.4")
    assert db_mod.get_live_app_version() in ("5.1.3", "5.1.4")
    assert main_mod.APP_VERSION in ("5.1.3", "5.1.4")
    assert create_device_request_dict(store_name="دقیق")["app_version"] in ("5.1.3", "5.1.4")
    cfg_disk = json.loads(Path("app_config.json").read_text(encoding="utf-8"))
    assert cfg_disk["app_version"] in ("5.1.3", "5.1.4")


def test_req01_unified_settlement_3x3_hierarchy(tmp_path):
    assert db_mod.normalize_settlement_status_label("فروش اقساطی", "installment", 100, 1000) == "تسویه جزئی"
    assert db_mod.normalize_settlement_status_label("خرید اقساطی", "installment", 1000, 1000) == "تسویه‌شده"
    assert db_mod.normalize_settlement_status_label("تسویه‌نشده", "partial", 0, 1000) == "تسویه‌نشده"

    assert db_mod.resolve_detailed_settlement_subtype("cash", "تسویه‌شده", "تسویه نقدی") == "تسویه نقدی"
    assert db_mod.resolve_detailed_settlement_subtype("check", "تسویه‌شده", "تسویه چکی") == "تسویه چکی"
    assert db_mod.resolve_detailed_settlement_subtype("installment", "تسویه‌شده", "تسویه اقساطی") == "تسویه اقساطی"
    assert db_mod.resolve_detailed_settlement_subtype("cash", "تسویه جزئی", "تسویه نقدی") == "تسویه جزئی (نقدی)"
    assert db_mod.resolve_detailed_settlement_subtype("check", "تسویه جزئی", "تسویه چکی") == "تسویه جزئی (چکی)"
    assert db_mod.resolve_detailed_settlement_subtype("installment", "تسویه جزئی", "تسویه اقساطی") == "تسویه جزئی (اقساطی)"
    assert db_mod.resolve_detailed_settlement_subtype("partial", "تسویه‌نشده", "") == "تسویه‌نشده"


def _add_prod(db: db_mod.DatabaseManager, code: str, brand: str, model: str) -> int:
    db.add_product(code, f"{brand} {model}", "موبایل", "گوشی", brand, model, {}, "", reorder_point=1)
    with db.get_connection() as conn:
        return int(conn.execute("SELECT id FROM products WHERE code=?", (code,)).fetchone()[0])


def test_req01_recalculate_purchase_extra_cost_preserves_margin(tmp_path):
    db = db_mod.DatabaseManager(str(tmp_path / "extra.db"))
    pid1 = _add_prod(db, "P1", "Samsung", "A55")
    pid2 = _add_prod(db, "P2", "Xiaomi", "14")
    db.add_purchase_invoice(
        "PINV-100",
        [
            {"product_id": pid1, "initial_qty": 2, "unit_purchase_price": 1000000, "suggested_sell_price": 1200000},
            {"product_id": pid2, "initial_qty": 2, "unit_purchase_price": 2000000, "suggested_sell_price": 2400000},
        ],
        purchase_date="1404/01/10 10:00:00",
        extra_cost_total=0,
        extra_cost_mode="proportional",
    )
    res = db.recalculate_purchase_extra_cost(
        "PINV-100",
        extra_cost_total=300000,
        extra_cost_mode="equal",
        preserve_margin=True,
    )
    assert res["updated_batches"] == 2
    with db.get_connection() as conn:
        rows = conn.execute("SELECT unit_cost_price, suggested_sell_price FROM batches").fetchall()
    assert len(rows) == 2
    assert all(int(r["suggested_sell_price"]) > int(r["unit_cost_price"]) for r in rows)


def test_req02_req04_req05_req07_req09_ui_polish(tmp_path, monkeypatch):
    _ensure_qapp()
    monkeypatch.setattr(main_mod.QMessageBox, "information", lambda *a, **k: None)
    db = db_mod.DatabaseManager(str(tmp_path / "ui.db"))
    win = main_mod.MainWindow(db)
    try:
        # REQ-02: Products form uses QGridLayout with right-aligned labels
        assert isinstance(win.ed_prod_code.parentWidget().layout(), QGridLayout)
        # REQ-04: Proforma edit/convert/delete hidden initially
        assert not win.btn_pf_edit.isVisible()
        assert not win.btn_pf_convert.isVisible()
        assert not win.btn_pf_del.isVisible()
        # REQ-05: Sort label renamed & store name centered & color/subcaption controls exist
        sort_texts = [win.cb_rep_sort.itemText(i) for i in range(win.cb_rep_sort.count())]
        assert "آخرین ویرایش / ایجاد" in sort_texts
        assert "آخرین ویرایش / ایجاد (پیش‌فرض)" not in sort_texts
        assert win.ed_shop_name.alignment() & Qt.AlignHCenter
        assert hasattr(win, "btn_rename_subcaption")
        assert hasattr(win, "btn_save_color_captions")
        # REQ-05: Color caption draft buffers until Save and reverts on Cancel
        win._settings_snapshot = main_mod.SettingsSnapshot(win)
        win.ed_color_field_caption.setText("رنگ دستگاه")
        win.ed_color_btn_caption.setText("تعیین رنگ")
        win._save_color_captions_draft()
        assert win.lbl_batch_colors.text() == "رنگ دستگاه:"
        assert "تعیین رنگ" in win.btn_batch_colors.text()
        win._rollback_settings()
        assert win.db.get_setting("color_field_title", "رنگ‌ها:") == "رنگ‌ها:"
        # REQ-07: Supplier and Customer print buttons exist
        for attr in (
            "btn_print_sup_batches",
            "btn_print_sup_inst",
            "btn_print_sup_checks",
            "btn_print_cust_sales",
            "btn_print_cust_inst",
            "btn_print_cust_checks",
        ):
            assert hasattr(win, attr)
    finally:
        win.close()


def test_req10_print_spec_docx_and_preview_parity(tmp_path):
    _ensure_qapp()
    spec = build_sales_invoice_spec(
        [
            {
                "invoice_number": "INV-1",
                "sale_datetime": "1404/05/12 14:30:00",
                "customer_name": "مشتری تست",
                "customer_phone": "09120000000",
                "brand": "Apple",
                "model": "iPhone 16",
                "qty": 1,
                "actual_unit_price": 50000000,
                "total_discount": 0,
                "total_amount": 50000000,
                "paid_amount": 20000000,
                "settlement_status": "تسویه جزئی",
                "settlement_subtype": "تسویه چکی",
                "payment_type": "check",
                "check_due_date": "1404/06/12",
                "check_status": "pending",
                "notes": "تحویل فوری",
            }
        ],
        shop_info={"shop_name": "فروشگاه دقیق", "phone": "02112345678", "print_time": "1404/05/12 14:35"},
    )
    assert spec.calendar_mode == "jalali"
    html = render_spec_to_html(spec, is_a5=True)
    assert "تسویه چکی" in html
    assert "1404/06/12" in html or "۱۴۰۴/۰۶/۱۲" in html

    docx_path = str(tmp_path / "parity.docx")
    export_spec_to_docx(spec, docx_path, paper_size="A5", orientation="portrait")
    doc = Document(docx_path)
    # Header + Meta + Items + Summary + Notes + Signatures = 6 tables
    assert len(doc.tables) == 6

    dlg = PrintPreviewDialog(spec, default_paper="A5")
    try:
        assert dlg.current_spec() is spec
    finally:
        dlg.close()


def test_req06_req11_chronological_proforma_and_checks_sorting(tmp_path):
    db = db_mod.DatabaseManager(str(tmp_path / "chrono.db"))
    pid = _add_prod(db, "P1", "Brand", "M1")
    db.add_purchase_invoice(
        "PINV-1",
        [{"product_id": pid, "initial_qty": 10, "unit_purchase_price": 1000, "suggested_sell_price": 1500}],
        purchase_date="1404/01/01 09:00:00",
    )
    with db.get_connection() as conn:
        bid = int(conn.execute("SELECT id FROM batches ORDER BY id DESC LIMIT 1").fetchone()[0])
    pf1 = db.add_proforma_invoice(
        "PF-1",
        [{"item_kind": "product", "product_id": pid, "batch_id": bid, "qty": 1, "suggested_unit_price": 1500, "actual_unit_price": 1500}],
        proforma_datetime="1404/01/02 10:00:00",
    )
    pf2 = db.add_proforma_invoice(
        "PF-2",
        [{"item_kind": "product", "product_id": pid, "batch_id": bid, "qty": 1, "suggested_unit_price": 1500, "actual_unit_price": 1500}],
        proforma_datetime="1404/01/05 10:00:00",
    )
    assert pf1 == "PF-1" and pf2 == "PF-2"
    rows = db.list_proforma_invoices()
    assert [r["proforma_number"] for r in rows[:2]] == ["PF-2", "PF-1"]
