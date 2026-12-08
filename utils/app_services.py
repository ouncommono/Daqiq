"""Application-Service & Repository API Contracts for Daqiq v5.1.5.

Provides UI/report/export consumers with a clean, Qt-free, SQL-free boundary
over pure domain calculations (`utils.settlement_engine`) and persistence (`DatabaseManager`).
"""

from __future__ import annotations

from typing import Any, Callable, Dict, Optional, Sequence

from utils.settlement_engine import (
    DomainValidationError,
    ValidationResult,
    allocate_incidental_cost_per_unit,
    calculate_invoice_totals,
    compute_party_ledger_summary,
    compute_receivable_balance,
    compute_service_breakdown,
    evaluate_amount_variance,
    evaluate_settlement_status,
    reconcile_payment_components,
)


class AuthorizationError(PermissionError):
    """Raised when an employee permission scope or license gate rejects an operation."""


class ApplicationServices:
    """Unified application-service facade enforcing domain math, validation, and auth gates."""

    def __init__(
        self,
        db: Any,
        *,
        write_guard: Optional[Callable[[], None]] = None,
        feature_guard: Optional[Callable[[str], None]] = None,
    ):
        self.db = db
        self._write_guard = write_guard
        self._feature_guard = feature_guard

    def _require_write(self, feature_key: str = "") -> None:
        if callable(self._write_guard):
            self._write_guard()
        if feature_key and callable(self._feature_guard):
            self._feature_guard(feature_key)

    # --- Pure Domain Evaluation ---
    def calculate_invoice(
        self,
        lines: Sequence[Dict[str, Any]],
        *,
        total_extra: int = 0,
        extra_mode: str = "proportional",
        actual_paid: Optional[int] = None,
        variance_choice: str = "",
        is_purchase: bool = False,
        is_dark: bool = False,
    ) -> Dict[str, Any]:
        return calculate_invoice_totals(
            lines,
            total_extra=total_extra,
            extra_mode=extra_mode,
            actual_paid=actual_paid,
            variance_choice=variance_choice,
            is_purchase=is_purchase,
            is_dark=is_dark,
        )

    def evaluate_settlement(self, **kwargs) -> Dict[str, Any]:
        return evaluate_settlement_status(**kwargs)

    def validate_mixed_components(
        self,
        total_amount: int,
        components: Sequence[Dict[str, Any]],
        variance_choice: str = "",
    ) -> ValidationResult:
        return reconcile_payment_components(total_amount, components, variance_choice=variance_choice)

    def evaluate_variance(self, actual: int, reference: int, choice: str = "", **kwargs) -> Dict[str, Any]:
        return evaluate_amount_variance(actual, reference, choice, **kwargs)

    def allocate_incidental_cost(self, total_extra: int, items: Sequence[Dict[str, Any]], mode: str = "proportional"):
        return allocate_incidental_cost_per_unit(total_extra, items, mode=mode)

    # --- Command Contracts (Enforce Write + Feature Guards) ---
    def create_purchase_invoice(self, *args, **kwargs):
        self._require_write("purchases")
        return self.db.add_purchase_invoice(*args, **kwargs)

    def update_purchase_invoice(self, *args, **kwargs):
        self._require_write("purchases")
        return self.db.update_purchase_invoice(*args, **kwargs)

    def update_batch(self, *args, **kwargs):
        self._require_write("purchases")
        return self.db.update_batch(*args, **kwargs)

    def recalculate_purchase_extra_cost(self, *args, **kwargs):
        self._require_write("purchases")
        return self.db.recalculate_purchase_extra_cost(*args, **kwargs)

    def create_sale_invoice(self, *args, **kwargs):
        self._require_write("sales")
        return self.db.add_sale_invoice(*args, **kwargs)

    def update_sale_invoice(self, *args, **kwargs):
        self._require_write("sales")
        return self.db.update_sale_invoice(*args, **kwargs)

    def update_sale(self, *args, **kwargs):
        self._require_write("sales")
        return self.db.update_sale(*args, **kwargs)

    def create_service_invoice(self, *args, **kwargs):
        self._require_write("services")
        return self.db.add_service_invoice(*args, **kwargs)

    def update_service_invoice(self, *args, **kwargs):
        self._require_write("services")
        return self.db.update_service_invoice(*args, **kwargs)

    def update_service_record(self, *args, **kwargs):
        self._require_write("services")
        return self.db.update_service_record(*args, **kwargs)

    def create_proforma_invoice(self, *args, **kwargs):
        self._require_write("proforma")
        return self.db.add_proforma_invoice(*args, **kwargs)

    def update_proforma_invoice(self, *args, **kwargs):
        self._require_write("proforma")
        return self.db.update_proforma_invoice(*args, **kwargs)

    def append_services_to_proforma(self, *args, **kwargs):
        self._require_write("proforma")
        return self.db.append_services_to_proforma(*args, **kwargs)

    def convert_proforma_to_sale(self, *args, **kwargs):
        self._require_write("proforma")
        return self.db.convert_proforma_to_sale(*args, **kwargs)

    def clear_or_bounce_check(self, *args, **kwargs):
        self._require_write()
        return self.db.update_check_status(*args, **kwargs)

    def change_check_payment_method(self, *args, **kwargs):
        self._require_write()
        return self.db.change_check_settlement_method(*args, **kwargs)

    def pay_customer_installment(self, *args, **kwargs):
        self._require_write("customers")
        return self.db.pay_installment(*args, **kwargs)

    def pay_supplier_installment(self, *args, **kwargs):
        self._require_write("suppliers_payments")
        return self.db.pay_supplier_installment(*args, **kwargs)

    # --- Query Read-Model Contracts ---
    def get_invoice_detail(self, kind: str, invoice_number: str) -> Optional[Dict[str, Any]]:
        if kind == "batch":
            return self.db.get_purchase_invoice_detail(invoice_number)
        if kind == "sale":
            return self.db.get_sale_invoice_detail(invoice_number)
        if kind == "service":
            return self.db.get_service_invoice_detail(invoice_number)
        if kind == "proforma":
            return self.db.get_proforma_detail(invoice_number)
        raise DomainValidationError("kind", f"نوع فاکتور نامعتبر: {kind}")

    def get_supplier_ledger_bundle(self, supplier_id: int, filter_mode: str = "all") -> Dict[str, Any]:
        return self.db.get_supplier_purchases_and_installments(supplier_id, filter_mode=filter_mode)

    def get_customer_ledger_bundle(self, customer_id: int, filter_mode: str = "all") -> Dict[str, Any]:
        return self.db.get_customer_sales_and_installments(customer_id, filter_mode=filter_mode)

    def summarize_party_ledger(self, invoices: Sequence[Dict[str, Any]], *, is_purchase: bool = False) -> Dict[str, int]:
        return compute_party_ledger_summary(invoices, is_purchase=is_purchase)

    def get_chart_analytics(
        self,
        *,
        date_from: str = "",
        date_to: str = "",
        seller_employee_id: Optional[int] = None,
        category: str = "",
        top_n: int = 10,
        visible_employee_ids: Optional[set] = None,
    ) -> Dict[str, Any]:
        """Read-model contract for native QPainter analytics charts."""
        return self.db.get_chart_analytics_data(
            date_from=date_from,
            date_to=date_to,
            seller_employee_id=seller_employee_id,
            category=category,
            top_n=top_n,
            visible_employee_ids=visible_employee_ids,
        )

    def get_employee_performance(
        self,
        *,
        date_from: str = "",
        date_to: str = "",
        visible_employee_ids: Optional[set] = None,
    ) -> list[Dict[str, Any]]:
        """Read-model contract for interval employee performance reports."""
        return self.db.get_employee_performance_report(
            date_from=date_from,
            date_to=date_to,
            visible_employee_ids=visible_employee_ids,
        )

    def list_proforma_invoices(
        self,
        *,
        status: Optional[str] = None,
        include_converted: bool = True,
        visible_employee_ids: Optional[set] = None,
    ) -> list[Dict[str, Any]]:
        """Read-model contract for proforma invoice ledgers and reports."""
        return self.db.list_proforma_invoices(
            status=status,
            include_converted=include_converted,
            visible_employee_ids=visible_employee_ids,
        )

    @staticmethod
    def sort_report_records_utc(records: Sequence[Dict[str, Any]]) -> list[Dict[str, Any]]:
        """Sort report records deterministically by canonical UTC updated/created instant and ID."""
        return sorted(
            records,
            key=lambda r: (str(r.get("updated_at") or r.get("created_at") or ""), int(r.get("id") or 0)),
            reverse=True,
        )

    def verify_database_consistency(self) -> Dict[str, Any]:
        """Run read-only physical database consistency invariant checks."""
        return self.db.verify_database_consistency()


__all__ = [
    "ApplicationServices",
    "AuthorizationError",
    "DomainValidationError",
    "ValidationResult",
    "compute_receivable_balance",
    "compute_service_breakdown",
]
