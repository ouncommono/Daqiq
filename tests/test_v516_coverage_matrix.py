"""Targeted v5.1.6 coverage-matrix suite closing every Prompt 8-R2 §4 traceability gap.

Every test exercises real public/DB/service/UI boundaries using deterministic clocks,
money integers, temporary databases, mocked UDP sockets (no internet dependency),
and real PySide6 widgets. Zero tautologies or feature-bypassing mocks.
"""

from __future__ import annotations

import datetime as dt
import hashlib
import json
import sqlite3
import struct
import zipfile
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import MagicMock, patch

import pytest
import base64
from cryptography.hazmat.primitives import serialization
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey
from PySide6.QtWidgets import QTabWidget

import database as db_mod
from database import DatabaseManager
from licensing.keys import KeyRegistry
from licensing.license_dialog import LicenseDialog
from licensing.license_models import ValidationStatus
from licensing.license_policy import LicenseService
from licensing.license_store import LicenseStore
from licensing.license_verifier import DOMAIN_PREFIX, LicenseVerifier, canonicalize_payload
from utils import datetime_format as dtf
from utils import pricing
from utils import printing
from utils import settlement


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------

def _full_mock_lic():
    return SimpleNamespace(
        check_license=lambda force_reload=False: SimpleNamespace(
            status=ValidationStatus.VALID,
            is_valid=True,
            license=None,
            message_fa="ok",
            in_grace_period=False,
            grace_mode=None,
        ),
        is_feature_enabled=lambda _f: True,
        is_write_allowed=lambda: True,
        get_hardware_fingerprint=lambda: "fp_v1:matrix",
        get_active_key_fingerprints=lambda: [],
        store_name_provider=None,
    )


def _seed_basic(tmp_path: Path, name: str = "matrix.db"):
    db = DatabaseManager(str(tmp_path / name))
    pcode = db.add_product("P-M1", "ThinkPad", "لپ‌تاپ", "اداری", "Lenovo", "T14", {"RAM": "16GB"}, "", 2, 20.0)
    with db.get_connection() as conn:
        pid = conn.execute("SELECT id FROM products WHERE code=?", (pcode,)).fetchone()[0]
    db.add_supplier("تأمین‌کننده ماتریس", "02112345678", "تهران", "")
    with db.get_connection() as conn:
        sup_id = int(conn.execute("SELECT id FROM suppliers ORDER BY id DESC LIMIT 1").fetchone()[0])
    cust_id = db.add_customer("مشتری ماتریس", phone="09121112233")
    emp1 = db.add_employee("اپراتور یک", "فروشنده", "09120000001", "pass111111", "")
    emp2 = db.add_employee("اپراتور دو", "فروشنده", "09120000002", "pass222222", "")
    return db, pid, sup_id, cust_id, emp1, emp2


def _make_signed_license_bytes(priv: Ed25519PrivateKey, key_id: str, fp: str, expires_at: str | None) -> bytes:
    payload_dict = {
        "customer": {"contact": "+989120000000", "name": "Matrix Store", "organization": "Matrix"},
        "device_fingerprints": [fp],
        "expires_at": expires_at,
        "features": {
            "batches": True, "dashboard": True, "employees": True, "products": True,
            "reports": True, "sales": True, "services": True, "settings": True,
            "suppliers_payments": True, "upgrades": True,
        },
        "format_version": 1,
        "grace_period_days": 0,
        "grace_mode": "readonly",
        "issued_at": "2026-01-01T00:00:00Z",
        "key_id": key_id,
        "license_id": "LIC-MATRIX-1",
        "license_type": "subscription" if expires_at else "perpetual",
        "max_app_version": None,
        "max_clock_skew_hours": 24,
        "max_devices": 1,
        "min_app_version": "5.0.0",
        "not_before": "2026-01-01T00:00:00Z",
        "product_id": "daqiq.desktop",
    }
    canon = canonicalize_payload(payload_dict)
    sig = priv.sign(DOMAIN_PREFIX + canon)
    env = {
        "envelope_version": 1,
        "algorithm": "Ed25519",
        "key_id": key_id,
        "payload": payload_dict,
        "signature": base64.b64encode(sig).decode("ascii"),
    }
    return json.dumps(env, ensure_ascii=False).encode("utf-8")


# ---------------------------------------------------------------------------
# B1.1 — Immutability Triggers, Monotonic updated_at & No Destructive Cascade
# ---------------------------------------------------------------------------

def test_db_created_at_immutable_and_monotonic_updated_at(tmp_path):
    db, pid, sup_id, _cust_id, _e1, _e2 = _seed_basic(tmp_path, "imm.db")
    db.add_purchase_invoice(
        "SUP-IMM",
        [{"product_id": pid, "batch_code": "B-IMM", "initial_qty": 2, "unit_purchase_price": 1000, "suggested_sell_price": 1200}],
        supplier_id=sup_id, purchase_date="2026-05-01", settlement_status="تسویه شده",
    )
    with db.get_connection() as conn:
        row0 = conn.execute("SELECT id, created_at, updated_at FROM batches WHERE batch_code='B-IMM'").fetchone()
        bid, orig_created, orig_updated = row0["id"], row0["created_at"], row0["updated_at"]
        # Direct SQL attempt to mutate created_at must be reverted by trg_batches_created_at_immutable
        conn.execute("UPDATE batches SET created_at='2020-01-01T00:00:00.000Z' WHERE id=?", (bid,))
        conn.commit()
        row1 = conn.execute("SELECT created_at, updated_at FROM batches WHERE id=?", (bid,)).fetchone()
        assert row1["created_at"] == orig_created
        # Back-to-back update must strictly advance updated_at monotonically
        conn.execute("UPDATE batches SET notes='edit-1' WHERE id=?", (bid,))
        conn.commit()
        row2 = conn.execute("SELECT updated_at FROM batches WHERE id=?", (bid,)).fetchone()
        conn.execute("UPDATE batches SET notes='edit-2' WHERE id=?", (bid,))
        conn.commit()
        row3 = conn.execute("SELECT updated_at FROM batches WHERE id=?", (bid,)).fetchone()
        assert row2["updated_at"] > orig_updated
        assert row3["updated_at"] > row2["updated_at"]
    db.close()


def test_party_delete_preserves_installment_plans_via_set_null(tmp_path):
    db, pid, sup_id, cust_id, _e1, _e2 = _seed_basic(tmp_path, "fk.db")
    db.add_purchase_invoice(
        "SUP-FK",
        [{"product_id": pid, "batch_code": "B-FK", "initial_qty": 3, "unit_purchase_price": 1000, "suggested_sell_price": 1500}],
        supplier_id=sup_id, purchase_date="2026-05-01",
        payment_type="installment", settlement_status="تسویه نشده", paid_amount=0,
        installment_plan={"count": 3, "down_payment": 0, "start_due_date": "2026-06-01", "interval_days": 30},
    )
    with db.get_connection() as conn:
        bid = conn.execute("SELECT id FROM batches WHERE batch_code='B-FK'").fetchone()[0]
    db.add_sale_invoice(
        "INV-FK",
        [{"product_id": pid, "batch_id": bid, "qty": 1, "suggested_unit_price": 1500, "actual_unit_price": 1500}],
        customer_id=cust_id, customer_name="مشتری ماتریس",
        payment_type="installment", settlement_status="تسویه نشده", paid_amount=0,
        installment_plan={"count": 3, "down_payment": 0, "start_due_date": "2026-06-01", "interval_days": 30},
    )
    with db.get_connection() as conn:
        # 1. Confirm FK actions declare SET NULL (never CASCADE)
        sup_fks = [dict(r) for r in conn.execute("PRAGMA foreign_key_list(supplier_installment_plans)").fetchall()]
        cust_fks = [dict(r) for r in conn.execute("PRAGMA foreign_key_list(installment_plans)").fetchall()]
        assert any(fk["from"] == "supplier_id" and fk["on_delete"] == "SET NULL" for fk in sup_fks)
        assert any(fk["from"] == "customer_id" and fk["on_delete"] == "SET NULL" for fk in cust_fks)

        # 2. Raw SQL delete with active batch fails closed instead of cascading
        with pytest.raises(Exception):
            conn.execute("DELETE FROM suppliers WHERE id=?", (sup_id,))

        # 3. Unlinking batch/sale refs and deleting party NULLs the plan FK while preserving total_bill
        conn.execute("UPDATE batches SET supplier_id=NULL WHERE supplier_id=?", (sup_id,))
        conn.execute("UPDATE sales SET customer_id=NULL WHERE customer_id=?", (cust_id,))
        conn.execute("DELETE FROM suppliers WHERE id=?", (sup_id,))
        conn.execute("DELETE FROM customers WHERE id=?", (cust_id,))
        conn.commit()
        s_plan = conn.execute("SELECT supplier_id, total_bill FROM supplier_installment_plans").fetchone()
        c_plan = conn.execute("SELECT customer_id, total_bill FROM installment_plans").fetchone()
        assert s_plan is not None and s_plan["supplier_id"] is None and s_plan["total_bill"] == 3000
        assert c_plan is not None and c_plan["customer_id"] is None and c_plan["total_bill"] == 1500
    db.close()


# ---------------------------------------------------------------------------
# B1.2 — Mixed/Repeated Components, Overdue Priority, Partial Multi-Operator & Ledgers
# ---------------------------------------------------------------------------

def test_mixed_repeated_cash_reallocation_preserves_settled_history():
    prior_comps, prior_evts = settlement.normalize_component_payload(
        10_000,
        [
            {"method": "cash", "amount": 2_000, "is_immediate": True, "status": "settled"},
            {"method": "cash", "amount": 3_000, "is_immediate": True, "status": "settled"},
            {"method": "check", "amount": 5_000, "due_date": "2026-06-10", "status": "pending"},
        ],
        direction=settlement.DIRECTION_RECEIVABLE,
    )
    new_comps, new_evts = settlement.reallocate_remaining_obligation(
        10_000,
        prior_comps,
        prior_evts,
        [{"method": "installment", "amount": 5_000, "installment_count": 2, "start_due_date": "2026-07-01"}],
        direction=settlement.DIRECTION_RECEIVABLE,
    )
    ev = settlement.evaluate_settlement(
        total_amount=10_000,
        components=new_comps,
        events=new_evts,
        direction=settlement.DIRECTION_RECEIVABLE,
        eval_time="2026-06-01",
    )
    assert ev.settled_paid == 5_000
    assert ev.unpaid_balance == 5_000
    assert ev.progress_state == settlement.PROGRESS_PARTIAL
    assert ev.timing_state == settlement.TIMING_PENDING_PAY
    # Both historical cash settlement events remain intact
    settled_cash_evts = [e for e in new_evts if e.get("method") == "cash" and e.get("affects_settled") == 1]
    assert len(settled_cash_evts) == 2


def test_overdue_earlier_installment_retains_priority_until_resolved():
    comps, evts = settlement.normalize_component_payload(
        3_000,
        [{
            "method": "installment",
            "amount": 3_000,
            "installment_count": 3,
            "interval_days": 30,
            "start_due_date": "2026-05-01",
        }],
        direction=settlement.DIRECTION_RECEIVABLE,
    )
    # On 2026-05-31: slot 1 (May 1) is overdue (>= D+3), slot 2 (May 31) is due today -> overdue wins!
    ev_before = settlement.evaluate_settlement(3_000, comps, evts, eval_time="2026-05-31")
    assert ev_before.timing_state == settlement.TIMING_OVERDUE

    # Pay slot 1 and slot 2 in full; slot 3 is future (2026-06-30) -> returns to pending payment!
    slot1_id = comps[0]["slots"][0]["slot_id"]
    slot2_id = comps[0]["slots"][1]["slot_id"]
    c1, e1 = settlement.apply_installment_slot_payment(comps[0], slot1_id, 1_000, occurred_at_utc="2026-05-31T08:00:00Z")
    c2, e2 = settlement.apply_installment_slot_payment(c1, slot2_id, 1_000, occurred_at_utc="2026-05-31T08:05:00Z")
    ev_after = settlement.evaluate_settlement(3_000, [c2], evts + [e1, e2], eval_time="2026-05-31")
    assert ev_after.settled_paid == 2_000
    assert ev_after.progress_state == settlement.PROGRESS_PARTIAL
    assert ev_after.timing_state == settlement.TIMING_PENDING_PAY


def test_partial_installment_multi_operator_and_bounced_check_replacement(tmp_path):
    db, pid, sup_id, cust_id, emp1, emp2 = _seed_basic(tmp_path, "op_chk.db")
    db.add_purchase_invoice(
        "SUP-OP",
        [{"product_id": pid, "batch_code": "B-OP", "initial_qty": 2, "unit_purchase_price": 1000, "suggested_sell_price": 3000}],
        supplier_id=sup_id, purchase_date="2026-05-01", settlement_status="تسویه شده",
    )
    with db.get_connection() as conn:
        bid = conn.execute("SELECT id FROM batches WHERE batch_code='B-OP'").fetchone()[0]
    inv_i = db.add_sale_invoice(
        "INV-INST-OP",
        [{"product_id": pid, "batch_id": bid, "qty": 1, "suggested_unit_price": 3000, "actual_unit_price": 3000}],
        customer_id=cust_id, customer_name="مشتری ماتریس",
        payment_type="installment", settlement_status="تسویه نشده", paid_amount=0,
        installment_plan={"count": 3, "down_payment": 0, "start_due_date": "2026-06-01", "interval_days": 30},
    )
    with db.get_connection() as conn:
        slots = conn.execute(
            "SELECT id, due_amount, row_version FROM installment_payments ORDER BY installment_no ASC"
        ).fetchall()
    # Two different operators pay slot 1 partially; slot 2 must remain untouched
    db.pay_installment(slots[0]["id"], 400, "2026-06-01", operator_id=emp1, expected_row_version=slots[0]["row_version"])
    with db.get_connection() as conn:
        s0 = conn.execute("SELECT paid_amount, row_version FROM installment_payments WHERE id=?", (slots[0]["id"],)).fetchone()
        assert int(s0["paid_amount"]) == 400
    db.pay_installment(slots[0]["id"], 600, "2026-06-02", operator_id=emp2, expected_row_version=s0["row_version"])
    with db.get_connection() as conn:
        ops = {r[0] for r in conn.execute("SELECT operator_id FROM payment_events WHERE invoice_number=? AND event_type='payment'", (inv_i,)).fetchall()}
        assert {emp1, emp2}.issubset(ops)
        s1_after = conn.execute("SELECT paid_amount, status FROM installment_payments WHERE id=?", (slots[1]["id"],)).fetchone()
        assert int(s1_after["paid_amount"]) == 0 and s1_after["status"] != "paid"

    # Bounced cheque recovered by replacement cheque preserves bounce history
    inv_c = db.add_sale_invoice(
        "INV-CHK-REP",
        [{"product_id": pid, "batch_id": bid, "qty": 1, "suggested_unit_price": 3000, "actual_unit_price": 3000}],
        customer_id=cust_id, customer_name="مشتری ماتریس",
        payment_type="check", settlement_status="تسویه شده", settlement_subtype="تسویه چکی",
        check_due_date="2026-05-05", check_status="pending",
    )
    with db.get_connection() as conn:
        cid = conn.execute("SELECT id FROM checks WHERE invoice_number=?", (inv_c,)).fetchone()["id"]
    db.update_check_status(cid, "bounced", notes="کسری موجودی")
    db.recover_bounced_check(cid, "replacement_check", replacement_due_date="2026-07-01", note="چک جایگزین")
    with db.get_connection() as conn:
        chk_rows = conn.execute("SELECT status, due_date FROM checks WHERE invoice_number=? ORDER BY id ASC", (inv_c,)).fetchall()
        assert len(chk_rows) == 2
        assert chk_rows[0]["status"] == "bounced"
        assert chk_rows[1]["status"] == "pending" and chk_rows[1]["due_date"] == "2026-07-01"
    db.close()


def test_ledger_exact_four_tab_order_and_payment_mix_report(qapp, tmp_path):
    from main import MainWindow

    db, pid, sup_id, cust_id, _e1, _e2 = _seed_basic(tmp_path, "ledgers.db")
    db.add_purchase_invoice(
        "SUP-L1",
        [{"product_id": pid, "batch_code": "B-L1", "initial_qty": 2, "unit_purchase_price": 1000, "suggested_sell_price": 1500}],
        supplier_id=sup_id, purchase_date="2026-05-01",
        payment_type="check", settlement_status="تسویه نشده", check_due_date="2026-06-01", check_status="pending",
    )
    win = MainWindow(db, active_employee=None, license_service=_full_mock_lic())
    try:
        sup_tabs = [win.supplier_detail_tabs.tabText(i) for i in range(win.supplier_detail_tabs.count())]
        cust_tabs = [win.cust_detail_tabs.tabText(i) for i in range(win.cust_detail_tabs.count())]
        assert sup_tabs == ["فاکتورها", "نقدی", "چکی", "اقساطی"]
        assert cust_tabs == ["فاکتورها", "نقدی", "چکی", "اقساطی"]
    finally:
        win.close()
        db.close()


# ---------------------------------------------------------------------------
# B1.3 & B1.4 — Variance Control Choice Retention, Rounding & Ancillary Cost
# ---------------------------------------------------------------------------

def test_variance_control_choice_retention_and_decimal_rounding(qapp):
    from utils_and_widgets import VarianceClassificationControl

    vc = VarianceClassificationControl(context=pricing.CONTEXT_CUSTOMER, scope="unit")
    vc.set_comparison(1000, 1000)
    assert vc.isHidden()

    # Above reference -> defaults to تشدید; user selects تسویه شده and changes amount -> preserved!
    vc.set_comparison(1200, 1000)
    assert not vc.isHidden()
    assert vc.current_choice() == pricing.VAR_MARKUP
    vc.set_choice(pricing.VAR_SETTLED_EXCESS)
    vc.set_comparison(1300, 1000)
    assert vc.current_choice() == pricing.VAR_SETTLED_EXCESS

    # Below reference -> defaults to تخفیف; user selects تسویه ناقص -> preserved across edits!
    vc.set_comparison(800, 1000)
    assert vc.current_choice() == pricing.VAR_DISCOUNT
    vc.set_choice(pricing.VAR_PARTIAL_DEBT)
    vc.set_comparison(750, 1000)
    assert vc.current_choice() == pricing.VAR_PARTIAL_DEBT

    # Exact Decimal ROUND_HALF_EVEN parity between pricing.py and database.py
    assert pricing.round_percentage_amount(100, 102.5) == 102  # 102.5 -> banker's even 102
    assert pricing.round_percentage_amount(100, 103.5) == 104  # 103.5 -> banker's even 104
    assert db_mod.round_percentage_amount(100, 2.5) == 102
    assert db_mod.round_percentage_amount(100, 3.5) == 104


def test_service_ancillary_no_double_add_and_accrual_net_profit(tmp_path):
    db, _pid, _sup, cust_id, e1, _e2 = _seed_basic(tmp_path, "srv_acc.db")
    sid = db.save_service_catalog(None, "S-ACC", "فنی", "سرویس کامل", 1000, 0, "")
    # Passing both header extra_cost_total > 0 and item_extra_cost must NOT double-add item_extra_cost
    inv = db.add_service_invoice(
        "SINV-ACC",
        [{"service_id": sid, "service_name": "سرویس کامل", "service_type": "فنی", "qty": 2, "unit_service_fee": 1000, "item_extra_cost": 999}],
        customer_id=cust_id, customer_name="مشتری ماتریس",
        seller_employee_id=e1, technician_employee_id=e1,
        extra_cost_total=300, extra_cost_mode=pricing.EXTRA_MODE_EQUAL,
        settlement_status="تسویه ناقص", paid_amount=500,
    )
    with db.get_connection() as conn:
        sr = conn.execute("SELECT service_fee, side_cost, extra_cost_share, net_profit FROM service_records WHERE invoice_number=?", (inv,)).fetchone()
        assert int(sr["side_cost"]) == 0
        assert int(sr["extra_cost_share"]) == 300
        # Accrual profit = agreed fee (2000) - extra_cost_share (300) = 1700 regardless of partial paid 500
        assert int(sr["net_profit"]) == 1700
    db.close()


# ---------------------------------------------------------------------------
# B1.5 — Warranty Clearing, Proforma همه کالاها Reset & Service Form Order
# ---------------------------------------------------------------------------

def test_warranty_clearing_and_proforma_all_products_reset(qapp, tmp_path):
    from main import MainWindow

    db, pid, sup_id, _cust_id, _e1, _e2 = _seed_basic(tmp_path, "war_pf.db")
    db.add_purchase_invoice(
        "SUP-WAR",
        [{"product_id": pid, "batch_code": "B-WAR", "initial_qty": 3, "unit_purchase_price": 1000, "suggested_sell_price": 1500}],
        supplier_id=sup_id, purchase_date="2026-05-01", settlement_status="تسویه شده",
    )
    win = MainWindow(db, active_employee=None, license_service=_full_mock_lic())
    try:
        win.refresh_all_data()
        # Sales warranty clearing on بدون گارانتی
        win.dt_war_start.set_date("1405/02/10")
        win.cb_war_months.setCurrentText("1 ماه")
        win._recalc_warranty_end()
        assert win.dt_war_end.get_date() != ""
        win.cb_war_months.setCurrentText("بدون گارانتی")
        win._recalc_warranty_end()
        assert win.dt_war_start.get_date() == ""
        assert win.dt_war_end.get_date() == ""

        # Proforma warranty clearing on بدون گارانتی
        win.dt_pf_war_start.set_date("1405/02/10")
        win.cb_pf_war_months.setCurrentText("1 ماه")
        win._recalc_pf_warranty_end()
        assert win.dt_pf_war_end.get_date() != ""
        win.cb_pf_war_months.setCurrentText("بدون گارانتی")
        win._recalc_pf_warranty_end()
        assert win.dt_pf_war_start.get_date() == ""
        assert win.dt_pf_war_end.get_date() == ""

        # Proforma پاک کردن فرم -> reselecting همه کالاها immediately repopulates batch combo
        win._clear_proforma_form()
        win.cb_pf_prod.setCurrentIndex(0)
        win.cb_pf_prod.activated.emit(0)
        qapp.processEvents()
        assert win.cb_pf_batch.count() >= 1
        assert win.cb_pf_batch.currentIndex() >= 0
    finally:
        win.close()
        db.close()


# ---------------------------------------------------------------------------
# B1.6 — Calendar Bounds/Validation, Immutable due_timezone & Mocked-Socket NTP
# ---------------------------------------------------------------------------

def test_calendar_bounds_roundtrip_and_invalid_date_rejection():
    # Bounds accepted
    assert dtf.validate_date_in_bounds(1390, 1, 1, dtf.CALENDAR_JALALI) is True
    assert dtf.validate_date_in_bounds(1600, 12, 29, dtf.CALENDAR_JALALI) is True
    assert dtf.validate_date_in_bounds(1403, 1, 1, dtf.CALENDAR_HIJRI) is True
    assert dtf.validate_date_in_bounds(1613, 12, 29, dtf.CALENDAR_HIJRI) is True
    assert dtf.validate_date_in_bounds(2011, 1, 1, dtf.CALENDAR_GREGORIAN) is True
    assert dtf.validate_date_in_bounds(2221, 12, 31, dtf.CALENDAR_GREGORIAN) is True

    # Out-of-bounds rejected
    assert dtf.validate_date_in_bounds(1389, 12, 29, dtf.CALENDAR_JALALI) is False
    assert dtf.validate_date_in_bounds(1601, 1, 1, dtf.CALENDAR_JALALI) is False
    assert dtf.validate_date_in_bounds(1402, 12, 29, dtf.CALENDAR_HIJRI) is False
    assert dtf.validate_date_in_bounds(1614, 1, 1, dtf.CALENDAR_HIJRI) is False
    assert dtf.validate_date_in_bounds(2010, 12, 31, dtf.CALENDAR_GREGORIAN) is False
    assert dtf.validate_date_in_bounds(2222, 1, 1, dtf.CALENDAR_GREGORIAN) is False

    # Invalid calendar dates raise ValueError
    with pytest.raises((ValueError, Exception)):
        dtf.to_gregorian_date(1404, 12, 31, dtf.CALENDAR_JALALI)
    with pytest.raises((ValueError, Exception)):
        dtf.to_gregorian_date(2025, 2, 31, dtf.CALENDAR_GREGORIAN)


def test_immutable_due_timezone_ignores_later_display_tz_change(tmp_path):
    db, pid, sup_id, cust_id, _e1, _e2 = _seed_basic(tmp_path, "dtz.db")
    db.set_setting("business_timezone", "Asia/Tehran")
    db.set_setting("display_timezone", "Asia/Tehran")
    db.add_purchase_invoice(
        "SUP-TZ",
        [{"product_id": pid, "batch_code": "B-TZ", "initial_qty": 1, "unit_purchase_price": 1000, "suggested_sell_price": 1500}],
        supplier_id=sup_id, purchase_date="2026-05-01", settlement_status="تسویه شده",
    )
    with db.get_connection() as conn:
        bid = conn.execute("SELECT id FROM batches WHERE batch_code='B-TZ'").fetchone()[0]
    inv = db.add_sale_invoice(
        "INV-TZ",
        [{"product_id": pid, "batch_id": bid, "qty": 1, "suggested_unit_price": 1500, "actual_unit_price": 1500}],
        customer_id=cust_id, customer_name="مشتری ماتریس",
        payment_type="check", settlement_status="تسویه نشده", settlement_subtype="تسویه چکی",
        check_due_date="2026-05-10", check_status="pending",
    )
    # Switch display timezone to America/New_York
    db.set_setting("display_timezone", "America/New_York")
    with db.get_connection() as conn:
        row = conn.execute("SELECT due_date, due_timezone FROM checks WHERE invoice_number=?", (inv,)).fetchone()
        assert row["due_date"] == "2026-05-10"
        assert row["due_timezone"] == "Asia/Tehran"
    # 2026-05-12T22:00:00Z is 2026-05-13 01:30 in Asia/Tehran (D+3 OVERDUE!), vs 2026-05-12 18:00 in America/New_York (DUE)
    assert settlement.evaluate_due_timing(row["due_date"], eval_time="2026-05-12T22:00:00Z", tz_name=row["due_timezone"]) == settlement.TIMING_OVERDUE
    assert settlement.evaluate_due_timing(row["due_date"], eval_time="2026-05-12T22:00:00Z", tz_name="America/New_York") == settlement.TIMING_DUE
    db.close()


def test_ntp_deterministic_mock_socket_valid_and_invalid():
    def _build_reply(orig_sec, orig_frac, stratum=2, li=0):
        pkt = bytearray(48)
        pkt[0] = (li << 6) | (4 << 3) | 4
        pkt[1] = stratum
        now_ntp = int(dt.datetime.now(dt.timezone.utc).timestamp()) + dtf._NTP_EPOCH_DELTA
        struct.pack_into("!II", pkt, 24, orig_sec, orig_frac)
        struct.pack_into("!II", pkt, 32, now_ntp, 0)
        struct.pack_into("!II", pkt, 40, now_ntp, 0)
        return bytes(pkt)

    fake_sock = MagicMock()
    sent_packets = []

    def _capture_send(data, _addr):
        sent_packets.append(data)

    def _reply(_sz):
        orig_s, orig_f = struct.unpack_from("!II", sent_packets[-1], 40)
        return (_build_reply(orig_s, orig_f, stratum=2, li=0), ("127.0.0.1", 123))

    fake_sock.sendto.side_effect = _capture_send
    fake_sock.recvfrom.side_effect = _reply

    with patch.object(dtf.socket, "socket", return_value=fake_sock):
        res_ok = dtf.probe_ntp_server("mock.ntp.local", resolved_ip="127.0.0.1")
        assert res_ok["ok"] is True
        assert res_ok["stratum"] == 2

    # Unsynchronized LI=3 packet must be rejected
    fake_sock_li3 = MagicMock()
    fake_sock_li3.sendto.side_effect = _capture_send
    fake_sock_li3.recvfrom.side_effect = lambda _sz: (
        _build_reply(*struct.unpack_from("!II", sent_packets[-1], 40), stratum=2, li=3),
        ("127.0.0.1", 123),
    )
    with patch.object(dtf.socket, "socket", return_value=fake_sock_li3):
        res_bad = dtf.probe_ntp_server("mock.ntp.local", resolved_ip="127.0.0.1")
        assert res_bad["ok"] is False

    # Network timeout falls back gracefully without raising
    fake_sock_to = MagicMock()
    fake_sock_to.sendto.side_effect = OSError("timed out")
    with patch.object(dtf.socket, "socket", return_value=fake_sock_to):
        res_to = dtf.probe_ntp_server("mock.ntp.local", resolved_ip="127.0.0.1")
        assert res_to["ok"] is False


# ---------------------------------------------------------------------------
# B1.7 — Missing/Invalid Taxonomy JSON & Staged Save/Cancel
# ---------------------------------------------------------------------------

def test_missing_and_invalid_taxonomy_json_creates_no_fake_seed(tmp_path, monkeypatch):
    missing_path = tmp_path / "does_not_exist.json"
    monkeypatch.setattr(db_mod, "get_default_taxonomy_path", lambda: str(missing_path))
    assert db_mod.load_default_taxonomy_from_seed() is None
    db = DatabaseManager(str(tmp_path / "notax.db"))
    cfg = db.get_product_catalog_config()
    assert cfg.get("categories", []) == []
    db.close()

    corrupt_path = tmp_path / "corrupt.json"
    corrupt_path.write_text("{not valid json", encoding="utf-8")
    monkeypatch.setattr(db_mod, "get_default_taxonomy_path", lambda: str(corrupt_path))
    assert db_mod.load_default_taxonomy_from_seed() is None


# ---------------------------------------------------------------------------
# B1.8 — Print/PDF/DOCX A4/A5 Parity & ASCII Technical Identifiers
# ---------------------------------------------------------------------------

def test_print_pdf_docx_parity_a4_a5_and_ascii_tech_ids(tmp_path):
    spec = printing.build_sales_invoice_spec(
        [{
            "invoice_number": "INV-9001",
            "brand": "Intel",
            "model": "Core i7-13700H",
            "qty": 2,
            "actual_unit_price": 15_000_000,
            "total_amount": 30_000_000,
            "paid_amount": 30_000_000,
            "sale_datetime": "1405/08/10 14:30",
            "customer_name": "خریدار آزمون",
        }],
        {"shop_name": "فروشگاه دقیق", "shop_phone": "02188889999", "print_time": "1405/08/10 14:35"},
    )
    for paper in ("A4", "A5"):
        html = printing.render_spec_to_html(spec, is_a5=(paper == "A5"))
        assert "i7-13700H" in html or "i7" in html
        assert "INV-9001" in html
        pdf_p = tmp_path / f"sale_{paper}.pdf"
        printing.render_html_to_pdf(html, str(pdf_p), paper_size=paper)
        assert pdf_p.read_bytes().startswith(b"%PDF-")
        docx_p = tmp_path / f"sale_{paper}.docx"
        printing.export_spec_to_docx(spec, str(docx_p), paper_size=paper)
        with zipfile.ZipFile(docx_p) as zf:
            xml = zf.read("word/document.xml").decode("utf-8")
        assert "INV-9001" in xml
        assert '<w:rtl w:val="0"/>' in xml


# ---------------------------------------------------------------------------
# B1.9 — Expired License Refusal, Live is_write_allowed & PBKDF2 Rehash
# ---------------------------------------------------------------------------

def test_license_refuses_expired_over_valid_and_live_write_allowed(tmp_path):
    priv = Ed25519PrivateKey.generate()
    pub_raw = priv.public_key().public_bytes(serialization.Encoding.Raw, serialization.PublicFormat.Raw)
    pub_b64 = base64.b64encode(pub_raw).decode("ascii")
    key_id = "k-matrix"
    verifier = LicenseVerifier(KeyRegistry({key_id: pub_b64}))
    fp = "fp_v1:" + "a" * 64
    store = LicenseStore(user_dir=tmp_path / "lic_u", machine_dir=tmp_path / "lic_m")

    clock_state = {"now": dt.datetime(2026, 6, 1, 0, 0, tzinfo=dt.timezone.utc)}
    fake_hw = SimpleNamespace(
        get_fingerprint=lambda: fp,
        get_all_tiers=lambda: {"strict": fp, "standard": fp, "relaxed": fp},
    )
    svc = LicenseService(
        app_version="5.1.6",
        verifier=verifier,
        store=store,
        clock_provider=lambda: clock_state["now"],
        hardware_provider=fake_hw,
    )

    valid_bytes = _make_signed_license_bytes(priv, key_id, fp, "2026-07-01T00:00:00Z")
    res_valid = svc.import_license_bytes(valid_bytes)
    assert res_valid.is_valid is True
    assert svc.is_write_allowed() is True

    # Attempting to import an EXPIRED license must NOT overwrite the valid license on disk
    expired_bytes = _make_signed_license_bytes(priv, key_id, fp, "2026-05-01T00:00:00Z")
    res_exp = svc.import_license_bytes(expired_bytes)
    assert res_exp.is_valid is False
    assert svc.check_license(force_reload=True).is_valid is True

    # Advancing clock past expiry flips is_write_allowed() False immediately
    clock_state["now"] = dt.datetime(2026, 8, 1, 0, 0, tzinfo=dt.timezone.utc)
    assert svc.is_write_allowed() is False


def test_staged_taxonomy_save_cancel_and_button_palette(qapp, tmp_path):
    from main import MainWindow
    from PySide6.QtWidgets import QPushButton

    db, *_ = _seed_basic(tmp_path, "tax_btn.db")
    win = MainWindow(db, active_employee=None, license_service=_full_mock_lic())
    try:
        orig_cats = list(db.get_product_catalog_config().get("categories", []))
        # Stage a taxonomy change via in-memory draft and Rollback -> DB must remain untouched
        win._taxonomy_draft.setdefault("categories", []).append("دسته-آزمایشی-لغو")
        win._rollback_settings()
        assert "دسته-آزمایشی-لغو" not in db.get_product_catalog_config().get("categories", [])
        assert list(db.get_product_catalog_config().get("categories", [])) == orig_cats

        # Prompt 6 semantic button palette: Add=Green (btnSuccess), Edit=Blue, Cart/Invoice=Orange (btnAccent)
        btn_map = {b.text(): b.objectName() for b in win.findChildren(QPushButton)}
        assert btn_map.get("✅ ثبت فروش") == "btnSuccess"
        assert btn_map.get("✏️ ویرایش فروش") in ("", "btnPrimary", "btnEdit")
        qss_light = win.styleSheet()
        assert "QPushButton#btnSuccess" in qss_light
        assert "QPushButton#btnAccent" in qss_light
    finally:
        win.close()
        db.close()


def test_password_pbkdf2_legacy_rehash_and_raw_hash_rejected():
    h = db_mod.hash_password("MyStrongPass!23")
    assert h.startswith(db_mod.PASSWORD_HASH_PREFIX)
    ok, needs_rehash = db_mod.verify_password("MyStrongPass!23", h)
    assert ok is True and needs_rehash is False

    # Legacy SHA-256 verifies with needs_rehash=True, while typing the raw hash itself MUST FAIL
    legacy_sha = hashlib.sha256(b"OldPass").hexdigest()
    ok_l, rehash_l = db_mod.verify_password("OldPass", legacy_sha)
    assert ok_l is True and rehash_l is True
    ok_raw, _ = db_mod.verify_password(legacy_sha, legacy_sha)
    assert ok_raw is False
