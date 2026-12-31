"""Whitelisted APIs for the Pixtron Admin Portal (strictly authorized, zero allow_guest)."""

from __future__ import annotations

import frappe

from pixtron.portal.admin.customers import get_customer_detail_data, get_customers_data
from pixtron.portal.admin.dashboard import get_dashboard_data
from pixtron.portal.admin.dealers import (
	create_dealer_record,
	get_dealer_detail_data,
	get_dealers_data,
	toggle_dealer_portal_access,
)
from pixtron.portal.admin.installations import get_installations_data, update_installation_action
from pixtron.portal.admin.inventory import export_inventory_csv, get_inventory_data
from pixtron.portal.admin.manufacturing import get_manufacturing_data
from pixtron.portal.admin.notifications import get_notifications_data
from pixtron.portal.admin.reports import build_report_csv, get_reports_catalog
from pixtron.portal.admin.sales import get_sales_data
from pixtron.portal.admin.services import get_services_data, update_warranty_claim_status
from pixtron.portal.admin.suppliers import get_suppliers_data
from pixtron.portal.admin.traceability import get_traceability_data
from pixtron.portal.admin.warranty import get_warranty_data


@frappe.whitelist()
def get_admin_dashboard(period: str = "all", from_date: str = "", to_date: str = "", company: str = "", warehouse: str = "", model: str = "") -> dict:
	return get_dashboard_data(period=period, from_date=from_date or None, to_date=to_date or None, company=company or None, warehouse=warehouse or None, model=model or None)


@frappe.whitelist()
def get_admin_manufacturing(company: str = "") -> dict:
	return get_manufacturing_data(company=company or None)


@frappe.whitelist()
def get_admin_inventory(search: str = "", warehouse: str = "", item_group: str = "", company: str = "") -> dict:
	return get_inventory_data(search=search, warehouse=warehouse, item_group=item_group, company=company or None)


@frappe.whitelist()
def download_admin_inventory_csv(search: str = "", warehouse: str = "", item_group: str = "") -> None:
	content = export_inventory_csv(search=search, warehouse=warehouse, item_group=item_group)
	frappe.response["filename"] = "pixtron-admin-inventory.csv"
	frappe.response["filecontent"] = content
	frappe.response["type"] = "download"


@frappe.whitelist()
def get_admin_dealers(search: str = "") -> dict:
	return get_dealers_data(search=search)


@frappe.whitelist()
def get_admin_dealer_detail(dealer_name: str) -> dict:
	return get_dealer_detail_data(dealer_name)


@frappe.whitelist(methods=["POST"])
def create_admin_dealer(customer_name: str, email_id: str = "", mobile_no: str = "", territory: str = "") -> dict:
	return create_dealer_record(customer_name=customer_name, email_id=email_id, mobile_no=mobile_no, territory=territory)


@frappe.whitelist(methods=["POST"])
def manage_dealer_portal_access(dealer_name: str, enable: int = 1) -> dict:
	return toggle_dealer_portal_access(dealer_name=dealer_name, enable=enable)


@frappe.whitelist()
def get_admin_customers(search: str = "", page: int = 1, page_size: int = 20) -> dict:
	return get_customers_data(search=search, page=page, page_size=page_size)


@frappe.whitelist()
def get_admin_customer_detail(customer_name: str) -> dict:
	return get_customer_detail_data(customer_name)


@frappe.whitelist()
def get_admin_sales(period: str = "all", from_date: str = "", to_date: str = "", company: str = "") -> dict:
	return get_sales_data(period=period, from_date=from_date or None, to_date=to_date or None, company=company or None)


@frappe.whitelist()
def get_admin_warranty(search: str = "", status: str = "", dealer: str = "") -> dict:
	return get_warranty_data(search=search, status=status, dealer=dealer)


@frappe.whitelist()
def get_admin_installations(status: str = "", search: str = "") -> dict:
	return get_installations_data(status=status, search=search)


@frappe.whitelist(methods=["POST"])
def update_admin_installation(request_id: str, status: str = "", assigned_technician: str = "", installation_date: str = "") -> dict:
	return update_installation_action(
		request_id=request_id,
		status=status or None,
		assigned_technician=assigned_technician or None,
		installation_date=installation_date or None,
	)


@frappe.whitelist()
def get_admin_services() -> dict:
	return get_services_data()


@frappe.whitelist(methods=["POST"])
def update_admin_claim_status(claim_id: str, status: str) -> dict:
	return update_warranty_claim_status(claim_id=claim_id, status=status)


@frappe.whitelist()
def get_admin_traceability(serial_no: str = "") -> dict:
	return get_traceability_data(serial_no=serial_no)


@frappe.whitelist()
def get_admin_suppliers() -> dict:
	return get_suppliers_data()


@frappe.whitelist()
def get_admin_notifications() -> dict:
	return get_notifications_data()


@frappe.whitelist()
def get_admin_reports() -> dict:
	return get_reports_catalog()


@frappe.whitelist()
def export_admin_report(report_id: str) -> None:
	filename, content = build_report_csv(report_id)
	frappe.response["filename"] = filename
	frappe.response["filecontent"] = content
	frappe.response["type"] = "download"
