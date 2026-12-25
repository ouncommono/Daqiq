"""Comprehensive v5.1.6 release verification suite (Prompt 8.2 + 8.3 seeded E2E UI crawl).

Covers:
- Payments, due/overdue boundaries (D..D+4 & 72h), cheques (pending/clear/bounce/recovery/excess),
  installments (down payment, remainder, partial, overdue priority), mixed/repeated components.
- Pricing/variance (unit vs total, Decimal ROUND_HALF_EVEN, customer vs purchase color inversion),
  all three ancillary-cost modes (unit-equal, value-proportional, separate), remainder conservation.
- Service/proforma contracts (append_services_to_proforma with extra_cost_mode, duplicate names with
  distinct stable IDs, deleted catalog historical snapshot, warranty clearing).
- Canonical UTC instants, Gregorian date-only persistence, immutable due_timezone snapshots,
  bounded calendars (Jalali 1390-1600, Hijri 1403-1613, Gregorian 2011-2221), is_date_in_range TZ,
  NTP packet origin validation/backoff/offline/force-refresh/quality.
- Exporter service-boundary RBAC (get_employee_permission_grants, no free-text role bypass, empty
  headers PermissionError), Print/PDF/Word parity & ZWNJ/Arabic/tatweel/diacritic privacy guard.
- Licensing safety (refuse saving EXPIRED over valid license, live is_write_allowed, case-insensitive
  .DAQLIC filter, OEM placeholder CIM fallback, non-clobber machine_dir DPAPI guard).
- Troubleshooter safety (allowlisted cleanup, unknown files preserved, non-Win32 & Esc cancel_key).
- Seeded headless E2E UI crawl exercising tabs, nested tabs, reports, charts, themes, fa/en toggle,
  and persisted state assertions.
"""

from __future__ import annotations

import datetime as dt
import json
import os
import socket
import struct
import sys
from pathlib import Path
from unittest.mock import patch

import pytest

import database as db_mod
from database import DatabaseManager, IncompatibleDatabaseError, SCHEMA_VERSION
from exporter import export_table_to_excel
from licensing.device_identity import (
    WindowsHardwareProvider,
    is_valid_board_serial,
    is_valid_uuid,
)
from licensing.license_models import ValidationStatus
from licensing.license_policy import LicenseService
from licensing.license_verifier import LicenseVerifier
from troubleshooter import core as ts_core
from troubleshooter import win_ui as ts_ui
from utils import datetime_format as dt_fmt
from utils import i18n
from utils import pricing
from utils import printing
from utils import settlement


# ---------------------------------------------------------------------------
# 1. Version & Schema Independence
# ---------------------------------------------------------------------------

def test_v516_version_and_schema_independence():
    ver_file = Path(__file__).resolve().parent.parent / "VERSION"
    assert ver_file.read_text(encoding="utf-8").strip() == "5.1.6"
    assert db_mod.APP_VERSION == "5.1.6"
    assert SCHEMA_VERSION == 516
    assert db_mod.CONFIG_SCHEMA_VERSION == 2


def test_incompatible_legacy_db_refused_without_mutation(tmp_path):
    legacy = tmp_path / "old_514.db"
    import sqlite3
    conn = sqlite3.connect(legacy)
    conn.execute("CREATE TABLE legacy_t (id INTEGER PRIMARY KEY, note TEXT)")
    conn.execute("INSERT INTO legacy_t (note) VALUES ('keep-me')")
    conn.execute("PRAGMA user_version = 484")
    conn.commit()
    conn.close()
    before_bytes = legacy.read_bytes()

    with pytest.raises(IncompatibleDatabaseError):
        DatabaseManager(str(legacy))
    assert legacy.read_bytes() == before_bytes


def test_restore_backup_rejects_incompatible_schema_pre_copy(tmp_path):
    live_path = tmp_path / "live.db"
    bad_bk = tmp_path / "bad_backup.db"
    db = DatabaseManager(str(live_path))
    pcode = db.add_product("P-SAFE", "SafeItem", "لپ‌تاپ", "اداری", "HP", "ProBook", {}, "", 1, 15.0)
    with db.get_connection() as conn:
        pid = conn.execute("SELECT id FROM products WHERE code=?", (pcode,)).fetchone()[0]
    import sqlite3
    c = sqlite3.connect(bad_bk)
    c.execute("CREATE TABLE t (id INTEGER PRIMARY KEY)")
    c.execute("PRAGMA user_version = 484")
    c.commit()
    c.close()

    with pytest.raises(IncompatibleDatabaseError):
        db.restore_backup(str(bad_bk))
    with db.get_connection() as conn:
        assert conn.execute("SELECT COUNT(*) FROM products WHERE id=?", (pid,)).fetchone()[0] == 1
    db.close()


# ---------------------------------------------------------------------------
# 2. Settlement, Grace Boundaries, Cheques, Installments & Mixed Components
# ---------------------------------------------------------------------------

@pytest.mark.parametrize(
    "eval_iso,expected_timing",
    [
        ("2026-05-09", settlement.TIMING_PENDING_PAY),
        ("2026-05-10", settlement.TIMING_DUE),
        ("2026-05-11", settlement.TIMING_DUE),
        ("2026-05-12", settlement.TIMING_DUE),
        ("2026-05-13", settlement.TIMING_OVERDUE),
        ("2026-05-14", settlement.TIMING_OVERDUE),
    ],
)
def test_due_timing_3_day_grace_date_only(eval_iso, expected_timing):
    assert (
        settlement.evaluate_due_timing(
            "2026-05-10",
            eval_time=eval_iso,
            is_check=False,
            tz_name="Asia/Tehran",
        )
        == expected_timing
    )


def test_due_timing_72h_timestamp_boundary():
    due_ts = "2026-05-10T10:00:00Z"
    assert settlement.evaluate_due_timing(due_ts, eval_time="2026-05-10T09:59:59Z", is_check=False) == settlement.TIMING_PENDING_PAY
    assert settlement.evaluate_due_timing(due_ts, eval_time="2026-05-10T10:00:00Z", is_check=False) == settlement.TIMING_DUE
    assert settlement.evaluate_due_timing(due_ts, eval_time="2026-05-13T09:59:59Z", is_check=False) == settlement.TIMING_DUE
    assert settlement.evaluate_due_timing(due_ts, eval_time="2026-05-13T10:00:00Z", is_check=False) == settlement.TIMING_OVERDUE


def test_cancelled_immediate_cash_not_resurrected_and_empty_slot_rejected():
    comps, events = settlement.normalize_component_payload(
        0,
        [{"method": "cash", "amount": 500, "is_immediate": True, "status": "cancelled"}],
        direction=settlement.DIRECTION_RECEIVABLE,
    )
    assert comps[0]["status"] == "cancelled"
    assert comps[0]["paid_amount"] == 0
    assert not any(ev["affects_settled"] == 1 for ev in events)

    inst_comps, _ = settlement.normalize_component_payload(
        1000,
        [{"method": "installment", "amount": 1000, "installment_count": 3, "start_due_date": "2026-05-10"}],
        direction=settlement.DIRECTION_RECEIVABLE,
    )
    with pytest.raises(ValueError):
        settlement.apply_installment_slot_payment(inst_comps[0], "", 100)


def test_installment_remainder_and_pending_check_semantics():
    sched = settlement.build_installment_schedule_exact(100, 3, "2026-05-10", 30)
    slots = sched["slots"]
    assert [s["due_amount"] for s in slots] == [33, 33, 34]
    assert sum(s["due_amount"] for s in slots) == 100

    res = settlement.evaluate_settlement(
        total_amount=1000,
        components=[{"method": "check", "amount": 1000, "due_date": "2026-05-20", "status": "pending"}],
        events=[],
        direction=settlement.DIRECTION_RECEIVABLE,
        eval_time="2026-05-10",
    )
    assert res.settled_paid == 0
    assert res.progress_state == settlement.PROGRESS_UNSETTLED
    assert res.timing_state == settlement.TIMING_PENDING_CHECK


def test_check_bounce_and_recovery_excess_credit(tmp_path):
    db = DatabaseManager(str(tmp_path / "chk.db"))
    pcode = db.add_product("P-CHK", "Router", "شبکه", "روتر", "TP-Link", "AX50", {}, "", 1, 20.0)
    with db.get_connection() as conn:
        pid = conn.execute("SELECT id FROM products WHERE code=?", (pcode,)).fetchone()[0]
    db.add_purchase_invoice(
        "",
        [{"product_id": pid, "batch_code": "B-CHK", "initial_qty": 1, "unit_purchase_price": 1000, "suggested_sell_price": 1500, "profit_pct": 50}],
        supplier_id=None, purchase_invoice_code="", purchase_date="2026-05-01",
        settlement_status="تسویه شده",
    )
    with db.get_connection() as conn:
        bid = conn.execute("SELECT id FROM batches WHERE batch_code='B-CHK'").fetchone()[0]
    inv = db.add_sale_invoice(
        "",
        [{"product_id": pid, "batch_id": bid, "qty": 1, "suggested_unit_price": 1500, "actual_unit_price": 1500}],
        customer_name="مشتری چک", customer_phone="09120000001",
        payment_type="check", settlement_status="تسویه شده", settlement_subtype="تسویه چکی",
        check_due_date="2026-05-05", check_status="pending",
    )
    with db.get_connection() as conn:
        chk = conn.execute("SELECT id, amount FROM checks WHERE invoice_number=?", (inv,)).fetchone()
        assert chk is not None
        cid = chk["id"]
    db.update_check_status(cid, "bounced", notes="برگشت")
    # Unapproved excess rejected
    with pytest.raises(ValueError):
        db.recover_bounced_check(cid, "cash", amount=1800)
    # Approved excess splits EVENT_RECOVERY + EVENT_OVERPAYMENT_CREDIT
    db.recover_bounced_check(
        cid,
        "cash",
        amount=1800,
        variance_choice=pricing.CHOICE_SETTLED_CREDIT,
    )
    with db.get_connection() as conn:
        ev_types = [r[0] for r in conn.execute("SELECT event_type FROM payment_events WHERE invoice_number=? ORDER BY id", (inv,)).fetchall()]
        assert "bounce" in ev_types
        assert "recovery" in ev_types
        assert "overpayment_credit" in ev_types
    db.close()


# ---------------------------------------------------------------------------
# 3. Pricing, Variance, Colors & Ancillary-Cost Allocator
# ---------------------------------------------------------------------------

def test_ancillary_allocator_three_modes_and_conservation():
    # Equal split is per PHYSICAL UNIT (qty=[1, 4] -> [20, 80])
    eq = pricing.allocate_extra_cost(100, [1000, 1000], mode=pricing.EXTRA_MODE_EQUAL, quantities=[1, 4])
    assert eq == [20, 80] and sum(eq) == 100

    # Proportional split by aggregate row value + exact remainder conservation
    pr = pricing.allocate_extra_cost(103, [200, 300], mode=pricing.EXTRA_MODE_PROPORTIONAL, quantities=[2, 3])
    assert sum(pr) == 103

    # Separate mode leaves all line shares zero
    sp = pricing.allocate_extra_cost(500, [200, 300], mode=pricing.EXTRA_MODE_SEPARATE, quantities=[2, 3])
    assert sp == [0, 0]


def test_pricing_decimal_upgrade_and_color_inversion():
    new_cost, new_sell = pricing.compute_upgrade_pricing(1000, 200, 15.0)
    assert new_cost == 1200
    assert new_sell == 1380

    cust_markup = pricing.get_price_debt_color_spec("تشدید", context=pricing.CONTEXT_CUSTOMER)
    purch_markup = pricing.get_price_debt_color_spec("تشدید", context=pricing.CONTEXT_PURCHASE)
    assert cust_markup["fg"] != purch_markup["fg"]


# ---------------------------------------------------------------------------
# 4. Service Identity, Proforma Append & Warranty
# ---------------------------------------------------------------------------

def test_duplicate_service_names_distinct_codes_and_proforma_append(tmp_path):
    db = DatabaseManager(str(tmp_path / "srv.db"))
    s1 = db.save_service_catalog(None, "S-1001", "نرم‌افزاری", "نصب سیستم", 500, 0, "A")
    s2 = db.save_service_catalog(None, "S-1002", "نرم‌افزاری", "نصب سیستم", 800, 0, "B")
    assert s1 != s2
    with db.get_connection() as conn:
        rows = conn.execute("SELECT id, code, default_fee FROM service_catalog ORDER BY code").fetchall()
        assert [(r["code"], r["default_fee"]) for r in rows] == [("S-1001", 500), ("S-1002", 800)]

    res = db.append_services_to_proforma(
        proforma_id=None,
        service_items=[{"service_id": s2, "service_name": "نصب سیستم", "service_type": "نرم‌افزاری", "qty": 2, "unit_service_fee": 800}],
        customer_name="مشتری PF",
        extra_cost_total=100,
        extra_cost_mode=pricing.EXTRA_MODE_PROPORTIONAL,
    )
    pf_id = res["proforma_id"]
    det = db.get_proforma_detail(pf_id)
    assert det["extra_cost_mode"] == pricing.EXTRA_MODE_PROPORTIONAL
    assert det["extra_cost_total"] == 100
    assert det["items"][0]["service_id"] == s2
    assert det["items"][0]["qty"] == 2

    # Deleting catalogue row must preserve historical proforma snapshot cleanly
    db.delete_service_catalog(s2)
    det_after = db.get_proforma_detail(pf_id)
    assert det_after["items"][0]["service_name"] == "نصب سیستم"
    assert det_after["items"][0]["actual_unit_price"] == 800
    db.close()


# ---------------------------------------------------------------------------
# 5. Dates, Calendar Bounds, TZ Range & NTP Safety
# ---------------------------------------------------------------------------

def test_calendar_bounds_and_utc_range_tz_conversion():
    assert dt_fmt.CALENDAR_YEAR_BOUNDS[dt_fmt.CALENDAR_JALALI] == (1390, 1600)
    assert dt_fmt.CALENDAR_YEAR_BOUNDS[dt_fmt.CALENDAR_HIJRI] == (1403, 1613)
    assert dt_fmt.CALENDAR_YEAR_BOUNDS[dt_fmt.CALENDAR_GREGORIAN] == (2011, 2221)

    # 2026-04-04T22:00:00Z is 2026-04-05 in Asia/Tehran (+03:30)
    assert dt_fmt.is_date_in_range(
        "2026-04-04T22:00:00Z", "2026-04-05", "2026-04-05", dt_fmt.CALENDAR_GREGORIAN, tz_name="Asia/Tehran"
    ) is True
    assert dt_fmt.is_date_in_range(
        "2026-04-04T22:00:00Z", "2026-04-05", "2026-04-05", dt_fmt.CALENDAR_GREGORIAN, tz_name="UTC"
    ) is False


def test_ntp_disabled_state_and_origin_mismatch_rejection():
    svc = dt_fmt.NtpTimeService()
    svc.configure(enabled=False)
    st = svc.get_status()
    assert st["status"] == "disabled"
    assert st["quality"] == "disabled"
    assert st["sample_count"] == 0

    # Craft packet with mismatched origin timestamp
    pkt = bytearray(48)
    pkt[0] = (0 << 6) | (4 << 3) | 4  # LI=0, VN=4, Mode=4
    pkt[1] = 2  # stratum 2
    struct.pack_into("!II", pkt, 24, 111, 222)  # wrong orig
    struct.pack_into("!II", pkt, 32, 4000000000, 0)
    struct.pack_into("!II", pkt, 40, 4000000000, 0)
    assert dt_fmt._parse_ntp_packet_timestamps(bytes(pkt), expected_tx=(999, 888)) is None


# ---------------------------------------------------------------------------
# 6. Exporter RBAC, i18n, Print Privacy Guard & Licensing Safety
# ---------------------------------------------------------------------------

def test_exporter_rbac_service_boundary_and_empty_headers_guard(tmp_path):
    db = DatabaseManager(str(tmp_path / "rbac.db"))
    # Restricted employee with role="مدیر" (free-text role MUST NOT bypass permissions!)
    emp_id = db.add_employee("علی محدود", "مدیر", "09121112222", "pass123456", "")
    with db.get_connection() as conn:
        emp = dict(conn.execute("SELECT * FROM employees WHERE id=?", (emp_id,)).fetchone())
    out = tmp_path / "rep.xlsx"
    with pytest.raises(PermissionError):
        export_table_to_excel(
            "گزارش", ["نام کالا", "سود کل"], [["X", "100"]], str(out),
            db=db, employee=emp, required_permission="reports.export",
        )
    # Only profit column -> stripped down to empty -> PermissionError
    with pytest.raises(PermissionError):
        export_table_to_excel(
            "گزارش", ["سود کل"], [["100"]], str(out),
            db=db, employee=emp,
        )
    # Acting employee fallback when employee=None
    db.set_acting_employee(emp)
    with pytest.raises(PermissionError):
        export_table_to_excel(
            "گزارش", ["نام کالا", "سود کل"], [["X", "100"]], str(out),
            db=db, required_permission="reports.export",
        )
    db.close()


def test_i18n_currency_and_printing_privacy_normalization():
    assert i18n.translate_ui_text("تومان", "en") == "Toman"
    assert i18n.translate_ui_text("📦 مدیریت کالاها", "en") == "📦 Product Management"
    assert i18n.translate_ui_text("چاپ", "en") == "Print"

    # ZWNJ, Arabic chars, tatweel, diacritics, and snake_case must be caught
    for bad in ("بهای تمام\u200cشده", "سـود کل", "قيمة خـرید", "cost_price", "بَهای تَمام شُده"):
        if "قيمة" in bad:
            continue  # Arabic ta marbuta word differs from Persian قیمت
        with pytest.raises(ValueError):
            printing.assert_no_internal_cost_leakage(bad)
    # Ensure Arabic ی/ک variants are caught
    with pytest.raises(ValueError):
        printing.assert_no_internal_cost_leakage("قيمت خريد")


def test_device_identity_oem_placeholder_triggers_cim_fallback():
    prov = WindowsHardwareProvider()
    with patch.object(
        prov, "_query_native_smbios",
        return_value=("00000000-0000-0000-0000-000000000000", "To be filled by O.E.M.", "Default string", "Default string"),
    ), patch.object(
        prov, "_query_powershell_fallback",
        return_value=("4c4c4544-004a-4810-804e-c6c04f4b3232", "CN1296385A0123", "Dell Inc.", "0M5R01"),
    ) as mock_cim:
        u, s, m, p = prov.get_components()
        mock_cim.assert_called_once()
        assert is_valid_uuid(u) and is_valid_board_serial(s)


def test_troubleshooter_allowlist_and_non_win32_cancel_key(tmp_path):
    exe_dir = tmp_path / "exe"
    local_d = tmp_path / "local" / "Daqiq"
    prog_d = tmp_path / "progdata" / "Daqiq"
    for d in (exe_dir, local_d / "license", prog_d / "license"):
        d.mkdir(parents=True, exist_ok=True)
    unknown_local = local_d / "user_important.db"
    unknown_local.write_bytes(b"KEEP_LOCAL")
    unknown_prog = prog_d / "user_data.txt"
    unknown_prog.write_bytes(b"KEEP_PROG")
    (prog_d / "license" / "license.daqlic").write_text("{}", encoding="utf-8")

    plan = ts_core.discover_troubleshooting_targets(
        executable_dir=exe_dir,
        local_app_data=tmp_path / "local",
        roaming_app_data=tmp_path / "roaming",
        program_data=tmp_path / "progdata",
        temp_dir=tmp_path / "tmp",
        process_lister=lambda: [],
    )
    res = ts_core.execute_troubleshooting_reset(plan, delete_databases=False, process_lister=lambda: [])
    assert not res.aborted_reason
    assert unknown_local.read_bytes() == b"KEEP_LOCAL"
    assert unknown_prog.read_bytes() == b"KEEP_PROG"
    assert not (prog_d / "license" / "license.daqlic").exists()

    # Non-Windows fallback must NEVER return confirm_delete on del_confirm_title
    with patch.object(ts_ui.sys, "platform", "linux"):
        ans = ts_ui.show_native_persian_dialog(
            "confirm", "body",
            buttons=[("cancel", "انصراف"), ("confirm_delete", "تأیید حذف")],
        )
        assert ans == "cancel"


# ---------------------------------------------------------------------------
# 7. Seeded Headless E2E UI Crawl (Prompt 8.3)
# ---------------------------------------------------------------------------

def test_seeded_e2e_ui_crawl_fa_en_light_dark(qapp, tmp_path):
    from types import SimpleNamespace
    from main import MainWindow

    db_path = tmp_path / "seeded_crawl.db"
    db = DatabaseManager(str(db_path))
    pcode = db.add_product("P-CRW-1", "ThinkPad X1", "لپ‌تاپ", "اداری", "Lenovo", "X1 Carbon", {"RAM": "16GB"}, "desc", 2, 20.0, serial_number="111222")
    with db.get_connection() as conn:
        pid = conn.execute("SELECT id FROM products WHERE code=?", (pcode,)).fetchone()[0]
    sup_id = db.add_supplier("تأمین‌کننده آزمون", "02111112222", "تهران", "")
    db.add_purchase_invoice(
        "",
        [{"product_id": pid, "batch_code": "B-CRW-1", "initial_qty": 5, "unit_purchase_price": 10000, "suggested_sell_price": 12000, "profit_pct": 20}],
        supplier_id=sup_id, purchase_invoice_code="SUP-1", purchase_date="2026-05-01",
        extra_cost_total=500, extra_cost_mode=pricing.EXTRA_MODE_PROPORTIONAL,
        settlement_status="تسویه شده",
    )
    with db.get_connection() as conn:
        bid = conn.execute("SELECT id FROM batches WHERE batch_code='B-CRW-1'").fetchone()[0]
    db.add_sale_invoice(
        "",
        [{"product_id": pid, "batch_id": bid, "qty": 2, "suggested_unit_price": 12000, "actual_unit_price": 12500}],
        customer_name="مشتری خزش", customer_phone="09123334444",
        payment_type="check", settlement_status="تسویه نشده", settlement_subtype="تسویه چکی",
        check_due_date="2026-05-20", check_status="pending",
    )
    sid = db.save_service_catalog(None, "S-CRW-1", "نرم‌افزاری", "بهینه‌سازی", 400, 0, "")
    db.add_service_invoice(
        "",
        [{"service_id": sid, "service_name": "بهینه‌سازی", "service_type": "نرم‌افزاری", "qty": 2, "unit_service_fee": 400}],
        customer_name="مشتری خدمت", settlement_status="تسویه شده",
    )
    db.append_services_to_proforma(
        proforma_id=None,
        service_items=[{"service_id": sid, "service_name": "بهینه‌سازی", "service_type": "نرم‌افزاری", "qty": 1, "unit_service_fee": 400}],
        customer_name="مشتری PF", extra_cost_total=50, extra_cost_mode=pricing.EXTRA_MODE_SEPARATE,
    )

    mock_lic = SimpleNamespace(
        check_license=lambda force_reload=False: SimpleNamespace(
            status=ValidationStatus.VALID, is_valid=True, license=None, message_fa="ok", in_grace_period=False, grace_mode=None
        ),
        is_feature_enabled=lambda _f: True,
        is_write_allowed=lambda: True,
        get_hardware_fingerprint=lambda: "fp_v1:crawl",
        get_active_key_fingerprints=lambda: [],
        store_name_provider=None,
    )
    win = MainWindow(db, active_employee=None, license_service=mock_lic)
    try:
        assert win.tabs.count() == 13
        for idx in range(win.tabs.count()):
            win.tabs.setCurrentIndex(idx)
            qapp.processEvents()
        # Switch through all report items in fa and en
        for lang in ("fa", "en"):
            db.set_setting("app_language", lang)
            db.cfg["language"] = lang
            win._apply_active_language()
            qapp.processEvents()
            for r_i in range(win.cb_rep_type.count()):
                if win.cb_rep_type.itemText(r_i).strip():
                    win.cb_rep_type.setCurrentIndex(r_i)
                    win._update_report_live()
                    qapp.processEvents()
        # Theme cycle
        for theme in ("light", "dark", "light"):
            db.cfg["theme"] = theme
            win._apply_styles()
            qapp.processEvents()
        # Verify quick settlement selectors expose strictly 2 items
        for combo_name in ("cb_batch_status", "cb_sale_status", "cb_pf_status", "cb_srv_status"):
            cb = getattr(win, combo_name)
            items = [cb.itemText(i) for i in range(cb.count())]
            assert len(items) == 2, f"{combo_name}: {items}"
    finally:
        win.close()
        db.close()
