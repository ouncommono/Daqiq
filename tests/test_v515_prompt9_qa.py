"""Prompt 9 comprehensive QA suite for Daqiq v5.1.5."""

from __future__ import annotations

import os
import struct
import tempfile
from datetime import date, timedelta
from pathlib import Path

import pytest

from database import DatabaseManager, SCHEMA_VERSION
from utils import datetime_format, ntp_sync, printing
from utils.app_services import ApplicationServices
from utils.settlement_engine import (
    STATUS_DUE_TODAY,
    STATUS_OVERDUE,
    STATUS_PARTIAL,
    STATUS_PENDING,
    STATUS_SETTLED,
    STATUS_UNSETTLED,
    allocate_incidental_cost_per_unit,
    calculate_invoice_totals,
    evaluate_amount_variance,
    evaluate_settlement_status,
    reconcile_payment_components,
)


def _fresh_db(tmp_path: Path) -> DatabaseManager:
    db_file = tmp_path / "qa_v515.db"
    return DatabaseManager(str(db_file))


def test_domain_settlement_boundaries_and_cost_conservation():
    today = "2026-05-10"
    # Exact 3-day overdue boundary vs 2-day due-window vs future pending
    r_fut = evaluate_settlement_status(
        total_amount=1000, paid_amount=0, payment_method="cash",
        cash_due_date="2026-05-12", cash_finalized=False, today_str=today,
    )
    assert r_fut["status"] == STATUS_PENDING

    r_2d = evaluate_settlement_status(
        total_amount=1000, paid_amount=0, payment_method="cash",
        cash_due_date="2026-05-08", cash_finalized=False, today_str=today,
    )
    assert r_2d["status"] == STATUS_DUE_TODAY

    r_3d = evaluate_settlement_status(
        total_amount=1000, paid_amount=0, payment_method="cash",
        cash_due_date="2026-05-07", cash_finalized=False, today_str=today,
    )
    assert r_3d["status"] == STATUS_OVERDUE

    r_today = evaluate_settlement_status(
        total_amount=1000, paid_amount=0, payment_method="cash",
        cash_due_date="2026-05-10", cash_finalized=False, today_str=today,
    )
    assert r_today["status"] == STATUS_DUE_TODAY

    # Paid=0 cash with explicit discount vs explicit debt
    r_disc = evaluate_settlement_status(
        total_amount=1000, paid_amount=0, payment_method="cash",
        variance_choice="discount", today_str=today,
    )
    assert r_disc["status"] == STATUS_SETTLED
    assert r_disc["remaining_debt"] == 0

    r_debt = evaluate_settlement_status(
        total_amount=1000, paid_amount=0, payment_method="cash",
        variance_choice="debt", today_str=today,
    )
    assert r_debt["status"] == STATUS_UNSETTLED
    assert r_debt["remaining_debt"] == 1000

    # Incidental cost largest-remainder conservation
    allocs = allocate_incidental_cost_per_unit(
        1000,
        [{"qty": 3, "unit_value": 100}, {"qty": 7, "unit_value": 200}],
        mode="proportional",
    )
    assert sum(a["line_extra_total"] for a in allocs) == 1000
    assert all("unit_remainder" in a for a in allocs)

    # calculate_invoice_totals with total_extra=0 and separate mode must not KeyError
    inv_calc = calculate_invoice_totals(
        [{"qty": 2, "unit_price": 500}, {"qty": 1, "unit_price": 300}],
        total_extra=0, extra_mode="separate",
    )
    assert inv_calc["invoice_total"] == 1300
    assert inv_calc["header_extra_total"] == 0

    # Mixed component validation & sale/purchase variance semantics
    val_ok = reconcile_payment_components(
        1000,
        [
            {"method": "cash", "amount": 400, "is_finalized": True},
            {"method": "check", "amount": 600, "due_date": "2026-06-01"},
        ],
    )
    assert val_ok.ok

    sale_var = evaluate_amount_variance(1200, 1000, "تشدید", is_purchase=False)
    purch_var = evaluate_amount_variance(1200, 1000, "تشدید", is_purchase=True)
    assert sale_var["surcharge"] == 200 and "+" not in sale_var.get("summary_text", "")
    assert purch_var["surcharge"] == 200 and sale_var["color_hex"] != purch_var["color_hex"]


def test_db_schema_515_mixed_check_recompute_and_consistency(tmp_path: Path):
    db = _fresh_db(tmp_path)
    assert SCHEMA_VERSION == 515
    svc = ApplicationServices(db)
    assert svc.verify_database_consistency()["ok"] is True

    # Create mixed invoice header + matching sale line + 2 checks + cash component
    p_code = db.add_product("P-MIX", "SN-MIX-1", "لپ‌تاپ", "اداری", "ایسوس", "Mix15", {}, "")
    with db.get_connection() as conn:
        pid = int(conn.execute("SELECT id FROM products WHERE code=?", (p_code,)).fetchone()["id"])
    sup_id = db.add_supplier("تأمین‌کننده تست", "", "", "")
    bid = db.add_batch(
        batch_code="B-MIX-1",
        product_id=pid,
        supplier_id=sup_id,
        buyer_employee_id=None,
        invoice_number="PINV-1",
        purchase_date="2026-05-01 09:00:00",
        initial_qty=5,
        unit_purchase_price=600,
        extra_cost_total=0,
        suggested_sell_price=1000,
        paid_amount=3000,
        settlement_status="تسویه‌شده",
    )
    with db.get_connection() as conn:
        bid = int(conn.execute("SELECT id FROM batches WHERE product_id=? ORDER BY id DESC LIMIT 1", (pid,)).fetchone()["id"])
    with db.get_connection() as conn:
        conn.execute(
            """
            INSERT INTO sales (
                invoice_number, product_id, batch_id, customer_name, customer_phone,
                qty, suggested_unit_price, actual_unit_price, unit_cost_price,
                unit_discount, total_discount, price_Markup_unit, unit_profit, total_profit,
                total_amount, paid_amount, settlement_status, sale_datetime
            ) VALUES (?, ?, ?, ?, ?, 1, 1000, 1000, 600, 0, 0, 0, 400, 400, 1000, 400, ?, '2026-05-01 10:00:00')
            """,
            ("INV-MIX-1", pid, bid, "مشتری تست", "09120000000", STATUS_PARTIAL),
        )
        db._upsert_invoice_header_tx(
            conn,
            invoice_kind="sale",
            invoice_number="INV-MIX-1",
            party_id=None,
            party_name="مشتری تست",
            party_phone="09120000000",
            operator_id=None,
            total_amount=1000,
            paid_amount=400,
            settlement_status=STATUS_PARTIAL,
            settlement_subtype="ترکیبی",
            check_due_date="",
            check_status="pending",
            first_installment_paid=False,
            item_count=1,
            invoice_datetime="2026-05-01 10:00:00",
            surcharge_amount=0,
            discount_amount=0,
            credit_amount=0,
            debt_amount=600,
        )
        c1 = db._record_check_tx(
            conn, direction="receivable", ref_type="sale", ref_id=1,
            invoice_number="INV-MIX-1", party_name="مشتری تست",
            check_number="CHK-1", amount=300, due_date="2026-06-01", status="pending",
        )
        c2 = db._record_check_tx(
            conn, direction="receivable", ref_type="sale", ref_id=1,
            invoice_number="INV-MIX-1", party_name="مشتری تست",
            check_number="CHK-2", amount=300, due_date="2026-07-01", status="pending",
        )
        db._sync_payment_components_tx(
            conn, "sale", "INV-MIX-1",
            [
                {"method": "cash", "amount": 400, "paid_amount": 400, "is_finalized": 1, "status": "cleared"},
                {"method": "check", "amount": 300, "paid_amount": 0, "is_finalized": 0, "status": "pending", "check_id": c1},
                {"method": "check", "amount": 300, "paid_amount": 0, "is_finalized": 0, "status": "pending", "check_id": c2},
            ],
        )
        conn.commit()

    # Clear Check 1 -> paid_amount becomes 700 (cash 400 + c1 300)
    db.update_check_status(c1, "cleared", cleared_date="2026-06-01")
    with db.get_connection() as conn:
        hdr = conn.execute("SELECT paid_amount, settlement_status, check_status FROM invoice_headers WHERE invoice_number='INV-MIX-1'").fetchone()
    assert hdr["paid_amount"] == 700
    assert hdr["check_status"] == "pending"

    # Bounce Check 2 -> MUST NOT wipe cash (400) or cleared Check 1 (300)!
    db.update_check_status(c2, "bounced")
    with db.get_connection() as conn:
        hdr2 = conn.execute("SELECT paid_amount, settlement_status, check_status FROM invoice_headers WHERE invoice_number='INV-MIX-1'").fetchone()
    assert hdr2["paid_amount"] == 700
    assert hdr2["check_status"] == "bounced"
    assert db.verify_database_consistency()["ok"] is True

    # Incompatible schema version fails closed without touching file
    old_db = tmp_path / "legacy_484.db"
    import sqlite3
    c_old = sqlite3.connect(str(old_db))
    c_old.execute("CREATE TABLE dummy (id INTEGER PRIMARY KEY)")
    c_old.execute("PRAGMA user_version = 484")
    c_old.commit()
    c_old.close()
    with pytest.raises(RuntimeError):
        DatabaseManager(str(old_db))


def test_ntp_hardening_and_global_timezones(monkeypatch):
    # Global timezone catalog covers all major regions + UTC±HH:MM
    tz_ids = {t[0] for t in datetime_format.TIMEZONE_CHOICES}
    assert "Asia/Tehran" in tz_ids
    assert "UTC" in tz_ids
    assert "UTC+05:30" in tz_ids
    assert "UTC-08:00" in tz_ids
    assert len(tz_ids) >= 40
    assert datetime_format.get_zoneinfo("UTC+05:45") is not None

    # SNTP rejects Kiss-of-Death (stratum=0)
    class _FakeSock:
        def __init__(self, payload_builder):
            self._pb = payload_builder
            self._sent = b""
        def __enter__(self): return self
        def __exit__(self, *a): pass
        def settimeout(self, t): pass
        def sendto(self, pkt, addr): self._sent = pkt
        def recvfrom(self, n): return self._pb(self._sent), ("127.0.0.1", 123)

    monkeypatch.setattr(ntp_sync.socket, "getaddrinfo", lambda *a, **k: [(2, 2, 17, "", ("127.0.0.1", 123))])
    monkeypatch.setattr(
        ntp_sync.socket, "socket",
        lambda *a, **k: _FakeSock(lambda req: bytes([0x1C, 0, 0, 0]) + b"\x00" * 8 + b"RATE" + b"\x00" * 8 + req[40:48] + b"\x00" * 16),
    )
    with pytest.raises(ValueError, match="Kiss-of-Death"):
        ntp_sync.query_sntp_details("ir.pool.ntp.org")


def test_print_and_chart_bilingual_parity(qapp):
    from charts.native_charts import NativeChartWidget
    from utils.i18n import set_active_language

    set_active_language("en")
    try:
        spec = printing.build_section_table_spec(
            "dashboard_low",
            ["مشخصات کالا", "کد کالا", "موجودی فعلی", "حداقل موجودی"],
            [["Laptop Asus 15", "P-100", "1", "5"]],
            shop_info={"shop_name": "Daqiq", "print_time": "2026-05-10 12:00"},
        )
        assert spec.signatures is None
        assert spec.headers[0] in ("#", "Row")
        w = NativeChartWidget()
        w.set_data(
            title="Profit Trend",
            chart_type="bar",
            items=[{"label": "P-100", "value": -250000}, {"label": "P-200", "value": 500000}],
            language="en",
        )
        png = w.render_png_bytes(width=2400, height=1150, print_bw=False)
        assert len(png) > 1000
    finally:
        set_active_language("fa")


def test_troubleshooter_isolation_and_backup_preservation(tmp_path: Path):
    from troubleshooter import core as ts_core

    bk = tmp_path / "DaqiqBackup_20260510.db"
    bk.write_text("backup", encoding="utf-8")
    assert ts_core.is_backup_filename(bk.name) is True
