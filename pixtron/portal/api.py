"""Whitelisted API endpoints for the Pixtron Customer & Dealer Self-Service Portal."""

from __future__ import annotations

import frappe
from frappe import _

from pixtron.portal.auth import (
	get_portal_user_context,
	require_authenticated_user,
	verify_customer_serial_ownership,
	verify_dealer_serial_ownership,
)
from pixtron.portal.customer import (
	create_customer_service_request,
	get_customer_dashboard_data,
	get_customer_service_history_data,
	get_customer_warranties_data,
	get_my_products_data,
	get_product_details_data,
	get_product_eligibility_data,
	get_product_timeline_data,
	get_service_requests_page_data,
	get_warranty_details_data,
)
from pixtron.portal.dealer import (
	build_inventory_csv,
	build_sales_csv,
	get_available_serial_numbers_data,
	get_dealer_dashboard_data,
	get_dealer_inventory_data,
	get_dealer_invoice_file,
	get_dealer_performance_data,
	get_dealer_product_details_data,
	get_dealer_sale_details_data,
	get_dealer_sales_history_data,
	get_pending_warranties_data,
	register_dealer_sale_data,
	register_dealer_warranty_data,
)


@frappe.whitelist()
def get_my_portal_identity() -> dict:
	"""Return the authenticated session user's portal identity and accessible modes.

	Never accepts user or email arguments from the client.
	"""
	require_authenticated_user()
	return get_portal_user_context()


@frappe.whitelist()
def verify_serial_access(serial_no: str, mode: str = "customer") -> dict:
	"""Verify whether the authenticated user owns/can access ``serial_no`` for the given portal mode."""
	require_authenticated_user()

	if mode == "customer":
		record = verify_customer_serial_ownership(serial_no)
	elif mode == "dealer":
		record = verify_dealer_serial_ownership(serial_no)
	else:
		frappe.throw(_("Invalid access mode."), frappe.ValidationError)

	return {
		"authorized": True,
		"mode": mode,
		"serial_no": record.name,
		"item_code": record.item_code,
		"status": record.status,
	}


@frappe.whitelist()
def get_customer_dashboard() -> dict:
	"""Return dashboard summary cards, recent products, expirations, and service activity."""
	return get_customer_dashboard_data()


@frappe.whitelist()
def get_my_products(
	search: str = "",
	warranty_status: str = "",
	sort_by: str = "warranty_expiry_asc",
	page: int = 1,
	page_size: int = 12,
) -> dict:
	"""Return paginated, filtered, sorted products owned by the authenticated customer."""
	return get_my_products_data(
		search=search,
		warranty_status=warranty_status,
		sort_by=sort_by,
		page=page,
		page_size=page_size,
	)


@frappe.whitelist()
def get_product_details(serial_no: str) -> dict:
	"""Return full customer-facing details for an owned serial number."""
	return get_product_details_data(serial_no)


@frappe.whitelist()
def get_product_timeline(serial_no: str) -> list:
	"""Return factual chronological lifecycle timeline for an owned serial number."""
	return get_product_timeline_data(serial_no)


@frappe.whitelist()
def get_warranty_details(serial_no: str) -> dict:
	"""Return warranty calculation details for an owned serial number."""
	return get_warranty_details_data(serial_no)


@frappe.whitelist()
def get_customer_warranties(
	search: str = "",
	warranty_status: str = "",
	page: int = 1,
	page_size: int = 20,
) -> dict:
	"""Return warranty tracking records for all products owned by the authenticated customer."""
	return get_customer_warranties_data(
		search=search,
		warranty_status=warranty_status,
		page=page,
		page_size=page_size,
	)


@frappe.whitelist()
def get_customer_service_history(serial_no: str) -> dict:
	"""Return customer-facing warranty claims and maintenance visit history for an owned serial."""
	return get_customer_service_history_data(serial_no)


@frappe.whitelist()
def get_product_eligibility(serial_no: str) -> dict:
	"""Return server-computed warranty and installation action eligibility for an owned serial."""
	return get_product_eligibility_data(serial_no)


@frappe.whitelist()
def get_customer_service_requests() -> dict:
	"""Return customer-owned products and Warranty Claim service requests."""
	return get_service_requests_page_data()


@frappe.whitelist()
def create_service_request(
	serial_no: str,
	description: str,
	contact_mobile: str = "",
	service_address: str = "",
	image_name: str = "",
	image_data: str = "",
) -> dict:
	"""Create a Warranty Claim service request for a verified customer-owned serial number."""
	return create_customer_service_request(
		serial_no=serial_no,
		description=description,
		contact_mobile=contact_mobile,
		service_address=service_address,
		image_name=image_name,
		image_data=image_data,
	)


# ==================================================
# PHASE 4 — DEALER PORTAL APIs
# ==================================================


@frappe.whitelist()
def get_dealer_dashboard() -> dict:
	return get_dealer_dashboard_data()


@frappe.whitelist()
def get_dealer_inventory(
	search: str = "",
	item_code: str = "",
	status: str = "",
	from_date: str = "",
	to_date: str = "",
	sort_by: str = "received_desc",
	page: int = 1,
	page_size: int = 20,
) -> dict:
	return get_dealer_inventory_data(
		search=search,
		item_code=item_code,
		status=status,
		from_date=from_date,
		to_date=to_date,
		sort_by=sort_by,
		page=page,
		page_size=page_size,
	)


@frappe.whitelist()
def get_dealer_product_details(serial_no: str) -> dict:
	return get_dealer_product_details_data(serial_no)


@frappe.whitelist()
def get_available_serial_numbers(search: str = "") -> list:
	return get_available_serial_numbers_data(search=search)


@frappe.whitelist(methods=["POST"])
def register_dealer_sale(
	serial_no: str,
	customer_name: str,
	customer_email: str,
	mobile_number: str,
	purchase_date: str,
	selling_price: float,
	address: str = "",
	invoice_number: str = "",
	remarks: str = "",
	invoice_file_name: str = "",
	invoice_file_data: str = "",
	register_warranty_now: int = 0,
) -> dict:
	return register_dealer_sale_data(
		serial_no=serial_no,
		customer_name=customer_name,
		customer_email=customer_email,
		mobile_number=mobile_number,
		purchase_date=purchase_date,
		selling_price=selling_price,
		address=address,
		invoice_number=invoice_number,
		remarks=remarks,
		invoice_file_name=invoice_file_name,
		invoice_file_data=invoice_file_data,
		register_warranty_now=register_warranty_now,
	)


@frappe.whitelist()
def get_dealer_sales_history(
	search: str = "",
	item_code: str = "",
	warranty_status: str = "",
	from_date: str = "",
	to_date: str = "",
	page: int = 1,
	page_size: int = 20,
) -> dict:
	return get_dealer_sales_history_data(
		search=search,
		item_code=item_code,
		warranty_status=warranty_status,
		from_date=from_date,
		to_date=to_date,
		page=page,
		page_size=page_size,
	)


@frappe.whitelist()
def get_dealer_sale_details(sale_id: str) -> dict:
	return get_dealer_sale_details_data(sale_id)


@frappe.whitelist(methods=["POST"])
def register_dealer_warranty(serial_no: str, purchase_date: str = "") -> dict:
	return register_dealer_warranty_data(serial_no=serial_no, purchase_date=purchase_date or None)


@frappe.whitelist()
def get_pending_warranties() -> list:
	return get_pending_warranties_data()


@frappe.whitelist()
def get_dealer_performance() -> dict:
	return get_dealer_performance_data()


@frappe.whitelist()
def export_dealer_inventory(search: str = "", item_code: str = "", status: str = "", from_date: str = "", to_date: str = "") -> None:
	csv_content = build_inventory_csv(
		search=search, item_code=item_code, status=status, from_date=from_date, to_date=to_date
	)
	frappe.response["filename"] = "pixtron-dealer-inventory.csv"
	frappe.response["filecontent"] = csv_content
	frappe.response["type"] = "download"


@frappe.whitelist()
def export_dealer_sales(search: str = "", item_code: str = "", warranty_status: str = "", from_date: str = "", to_date: str = "") -> None:
	csv_content = build_sales_csv(
		search=search, item_code=item_code, warranty_status=warranty_status, from_date=from_date, to_date=to_date
	)
	frappe.response["filename"] = "pixtron-dealer-sales-history.csv"
	frappe.response["filecontent"] = csv_content
	frappe.response["type"] = "download"


@frappe.whitelist()
def download_dealer_invoice(sale_id: str) -> None:
	filename, content = get_dealer_invoice_file(sale_id)
	frappe.response["filename"] = filename
	frappe.response["filecontent"] = content
	frappe.response["type"] = "download"
