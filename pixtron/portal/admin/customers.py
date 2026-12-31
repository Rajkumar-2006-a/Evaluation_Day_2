"""End-customer management backend module (strictly distinguished from dealers)."""

from __future__ import annotations

from typing import Any

import frappe
from frappe import _

from pixtron.portal.admin.auth import require_admin_access


def get_customers_data(search: str = "", page: int = 1, page_size: int = 20) -> dict[str, Any]:
	require_admin_access()
	customers = frappe.get_all(
		"Customer",
		filters={"custom_is_dealer": 0},
		fields=["name", "customer_name", "email_id", "mobile_no", "primary_address", "custom_purchased_product_sn", "disabled", "creation"],
		order_by="customer_name asc",
	)

	warranties = frappe.get_all(
		"Warranty register",
		fields=["name", "enter_your_name", "serial_no", "customer_email_address", "purchase_date", "address_of_the_customer"],
		order_by="creation desc",
	)
	serial_rows = frappe.get_all(
		"Serial No",
		fields=["name", "item_code", "item_name", "customer", "custom_customer_email", "warranty_expiry_date", "status"],
	)
	sn_by_name = {s.name: s for s in serial_rows}
	sn_by_email: dict[str, list[dict[str, Any]]] = {}
	for s in serial_rows:
		em = (s.custom_customer_email or "").strip().lower()
		if em:
			sn_by_email.setdefault(em, []).append(s)

	installs = frappe.get_all(
		"Installation Request",
		fields=["name", "serial_number", "email", "status"],
	)
	ir_by_sn = {ir.serial_number: ir for ir in installs if ir.serial_number}

	claims = frappe.get_all("Warranty Claim", fields=["name", "customer", "serial_no", "status"])
	open_claims_by_cust: dict[str, int] = {}
	for c in claims:
		if c.status in ("Open", "Work In Progress", "Replied"):
			open_claims_by_cust[c.customer] = open_claims_by_cust.get(c.customer, 0) + 1

	rows = []
	for cust in customers:
		em = (cust.email_id or "").strip().lower()
		# Match serials by explicit SN link or email
		linked_sns = list(sn_by_email.get(em, []))
		if cust.custom_purchased_product_sn and cust.custom_purchased_product_sn in sn_by_name:
			s_obj = sn_by_name[cust.custom_purchased_product_sn]
			if s_obj not in linked_sns:
				linked_sns.append(s_obj)

		# Fallback match via Warranty register name
		wr_match = [w for w in warranties if w.enter_your_name == cust.customer_name or (em and (w.customer_email_address or "").strip().lower() == em)]
		if not em and wr_match:
			em_display = wr_match[0].customer_email_address or ""
		else:
			em_display = cust.email_id or ""

		assoc_dealers = sorted({s.customer for s in linked_sns if s.customer})
		first_sn = linked_sns[0] if linked_sns else None
		ir_status = ir_by_sn[first_sn.name].status if (first_sn and first_sn.name in ir_by_sn) else "—"
		war_status = "Active" if (first_sn and first_sn.warranty_expiry_date and str(first_sn.warranty_expiry_date) >= frappe.utils.today()) else ("Expired" if (first_sn and first_sn.warranty_expiry_date) else "Not Registered")

		rows.append(
			{
				"name": cust.name,
				"customer_name": cust.customer_name,
				"email": em_display or "—",
				"mobile_no": cust.mobile_no or "—",
				"address": (cust.primary_address or (wr_match[0].address_of_the_customer if wr_match else "")) or "—",
				"registered_products": len(linked_sns),
				"serial_nos": [s.name for s in linked_sns],
				"associated_dealer": ", ".join(assoc_dealers) or "Direct / Unknown",
				"warranty_status": war_status,
				"installation_status": ir_status,
				"open_complaints": open_claims_by_cust.get(cust.name, 0),
			}
		)

	q = (search or "").strip().lower()
	if q:
		rows = [
			r for r in rows
			if q in r["customer_name"].lower()
			or q in r["email"].lower()
			or any(q in sn.lower() for sn in r["serial_nos"])
		]

	page = max(int(page or 1), 1)
	page_size = min(max(int(page_size or 20), 1), 100)
	total = len(rows)
	total_pages = max((total + page_size - 1) // page_size, 1)
	page = min(page, total_pages)
	start = (page - 1) * page_size

	return {
		"customers": rows[start : start + page_size],
		"total": total,
		"page": page,
		"total_pages": total_pages,
		"search": search,
	}


def get_customer_detail_data(customer_name: str) -> dict[str, Any]:
	require_admin_access()
	cust = frappe.db.get_value(
		"Customer",
		customer_name,
		["name", "customer_name", "email_id", "mobile_no", "primary_address", "custom_purchased_product_sn", "custom_is_dealer"],
		as_dict=True,
	)
	if not cust or cust.custom_is_dealer:
		frappe.throw(_("End customer not found."), frappe.DoesNotExistError)

	warranties = frappe.get_all(
		"Warranty register",
		filters={"enter_your_name": cust.customer_name},
		fields=["name", "serial_no", "customer_email_address", "purchase_date", "address_of_the_customer"],
		order_by="creation desc",
	)
	serial_names = list({w.serial_no for w in warranties if w.serial_no})
	if cust.custom_purchased_product_sn:
		serial_names.append(cust.custom_purchased_product_sn)
	serial_names = list(dict.fromkeys(serial_names))

	serials = (
		frappe.get_all(
			"Serial No",
			filters={"name": ["in", serial_names]},
			fields=["name", "item_code", "item_name", "customer", "status", "warranty_expiry_date", "custom_customer_email"],
		)
		if serial_names
		else []
	)
	installs = (
		frappe.get_all(
			"Installation Request",
			filters={"serial_number": ["in", serial_names]},
			fields=["name", "serial_number", "product", "status", "installation_date", "assigned_technican"],
		)
		if serial_names
		else []
	)
	claims = frappe.get_all(
		"Warranty Claim",
		filters={"customer": cust.name},
		fields=["name", "serial_no", "status", "warranty_amc_status", "complaint_date", "resolution_date"],
		order_by="complaint_date desc",
	)
	visits = frappe.get_all(
		"Maintenance Visit",
		filters={"customer": cust.name},
		fields=["name", "mntc_date", "completion_status", "custom_does_it_need_any_replacement", "custom_material_request"],
		order_by="mntc_date desc",
	)
	completions = (
		frappe.get_all(
			"Installation Completion",
			filters={"request": ["in", [i.name for i in installs]]},
			fields=["name", "request", "completed_on", "remark", "customer_rating"],
		)
		if installs
		else []
	)

	return {
		"customer": cust,
		"serials": serials,
		"warranties": warranties,
		"installations": installs,
		"completions": completions,
		"claims": claims,
		"visits": visits,
	}
