"""Dealer management backend module for Pixtron Admin Portal."""

from __future__ import annotations

from typing import Any

import frappe
from frappe import _
from frappe.utils import flt

from pixtron.portal.admin.auth import require_admin_access
from pixtron.portal.dealer import _fetch_dealer_inventory_rows


def get_dealers_data(search: str = "") -> dict[str, Any]:
	require_admin_access()
	filters: dict[str, Any] = {"custom_is_dealer": 1}
	dealers = frappe.get_all(
		"Customer",
		filters=filters,
		fields=["name", "customer_name", "email_id", "mobile_no", "primary_address", "disabled", "territory", "creation"],
		order_by="customer_name asc",
	)

	q = (search or "").strip().lower()
	if q:
		dealers = [
			d for d in dealers
			if q in (d.name or "").lower()
			or q in (d.customer_name or "").lower()
			or q in (d.email_id or "").lower()
			or q in (d.territory or "").lower()
		]

	dealer_names = [d.name for d in dealers]
	inv_by_dealer: dict[str, list[dict[str, Any]]] = {n: [] for n in dealer_names}
	if dealer_names:
		all_inv = _fetch_dealer_inventory_rows(dealer_names)
		for row in all_inv:
			dl = row.get("dealer")
			if dl in inv_by_dealer:
				inv_by_dealer[dl].append(row)

	# Outstanding payable to Pixtron & last invoice date
	inv_stats = {}
	if dealer_names:
		rows = frappe.db.sql(
			"""
			SELECT customer,
			       COALESCE(SUM(base_grand_total), 0) AS pixtron_sales,
			       COALESCE(SUM(outstanding_amount), 0) AS outstanding,
			       MAX(posting_date) AS last_tx
			FROM `tabSales Invoice`
			WHERE docstatus = 1 AND customer IN %(dealers)s
			GROUP BY customer
			""",
			{"dealers": tuple(dealer_names)},
			as_dict=True,
		)
		inv_stats = {r.customer: r for r in rows}

	# Check portal access status for dealer emails
	user_emails = list({(d.email_id or "").strip().lower() for d in dealers if d.email_id})
	dealer_role_users = set()
	existing_users = set()
	if user_emails:
		existing_users = {
			u.lower()
			for u in frappe.get_all("User", filters={"name": ["in", user_emails]}, pluck="name")
		}
		dealer_role_users = {
			r.parent.lower()
			for r in frappe.get_all(
				"Has Role",
				filters={"role": "Pixtron Dealer", "parenttype": "User", "parent": ["in", list(existing_users)]},
				fields=["parent"],
			)
		}

	items = []
	for d in dealers:
		rows = inv_by_dealer.get(d.name, [])
		received = sum(1 for r in rows if r["inventory_status"] != "Returned")
		available = sum(1 for r in rows if r["inventory_status"] == "Available")
		sold_rows = [r for r in rows if r["inventory_status"] == "Sold"]
		reg_war = sum(1 for r in sold_rows if r["warranty_reg_id"])
		pend_war = sum(1 for r in sold_rows if not r["warranty_reg_id"])
		retail_rev = sum(flt(r["selling_price"]) for r in sold_rows if r["selling_price"] is not None)
		st = inv_stats.get(d.name, {})
		em = (d.email_id or "").strip().lower()
		has_user = em in existing_users
		has_portal_role = em in dealer_role_users

		items.append(
			{
				"name": d.name,
				"customer_name": d.customer_name,
				"email_id": d.email_id or "",
				"mobile_no": d.mobile_no or "",
				"location": d.territory or d.primary_address or "—",
				"disabled": bool(d.disabled),
				"total_received": received,
				"available_stock": available,
				"total_retail_sales": len(sold_rows),
				"registered_warranties": reg_war,
				"pending_warranties": pend_war,
				"recorded_retail_revenue": round(retail_rev, 2),
				"pixtron_sales": round(flt(st.get("pixtron_sales")), 2),
				"outstanding": round(flt(st.get("outstanding")), 2),
				"last_tx_date": str(st.get("last_tx")) if st.get("last_tx") else None,
				"has_user": has_user,
				"has_portal_role": has_portal_role,
			}
		)

	return {"dealers": items, "total": len(items), "search": search}


def get_dealer_detail_data(dealer_name: str) -> dict[str, Any]:
	require_admin_access()
	d = frappe.db.get_value(
		"Customer",
		dealer_name,
		["name", "customer_name", "email_id", "mobile_no", "primary_address", "territory", "disabled", "custom_is_dealer"],
		as_dict=True,
	)
	if not d or not d.custom_is_dealer:
		frappe.throw(_("Dealer not found."), frappe.DoesNotExistError)

	inventory = _fetch_dealer_inventory_rows([dealer_name])
	delivery_notes = frappe.get_all(
		"Delivery Note",
		filters={"customer": dealer_name, "docstatus": 1},
		fields=["name", "posting_date", "base_grand_total", "status", "is_return"],
		order_by="posting_date desc",
		limit=20,
	)
	invoices = frappe.get_all(
		"Sales Invoice",
		filters={"customer": dealer_name, "docstatus": 1},
		fields=["name", "posting_date", "due_date", "base_grand_total", "outstanding_amount", "status"],
		order_by="posting_date desc",
		limit=20,
	)
	retail_sales = [r for r in inventory if r["inventory_status"] == "Sold"]
	available_serials = [r for r in inventory if r["inventory_status"] == "Available"]

	return {
		"dealer": d,
		"delivery_notes": delivery_notes,
		"invoices": invoices,
		"retail_sales": retail_sales,
		"available_serials": available_serials,
	}


def create_dealer_record(
	customer_name: str,
	email_id: str = "",
	mobile_no: str = "",
	territory: str = "",
) -> dict[str, Any]:
	require_admin_access()
	name = (customer_name or "").strip()
	if not name:
		frappe.throw(_("Dealer name is required."), frappe.ValidationError)
	if frappe.db.exists("Customer", name):
		frappe.throw(_("Customer {0} already exists.").format(name), frappe.DuplicateEntryError)

	doc = frappe.get_doc(
		{
			"doctype": "Customer",
			"customer_name": name,
			"customer_type": "Company",
			"custom_is_dealer": 1,
			"email_id": (email_id or "").strip(),
			"mobile_no": (mobile_no or "").strip(),
			"territory": territory or None,
		}
	)
	doc.insert()
	return {"name": doc.name, "customer_name": doc.customer_name}


def toggle_dealer_portal_access(dealer_name: str, enable: int = 1) -> dict[str, Any]:
	require_admin_access()
	email = (frappe.db.get_value("Customer", dealer_name, "email_id") or "").strip()
	if not email or " " in email:
		frappe.throw(_("Dealer {0} does not have a valid email address ({1}).").format(dealer_name, email), frappe.ValidationError)
	if not frappe.db.exists("User", email):
		frappe.throw(_("No User account exists for {0}. Please create the Website User first.").format(email), frappe.DoesNotExistError)

	user_doc = frappe.get_doc("User", email)
	has_role = any(r.role == "Pixtron Dealer" for r in user_doc.roles)
	if int(enable):
		if not has_role:
			user_doc.append("roles", {"role": "Pixtron Dealer"})
			user_doc.save()
		action = "enabled"
	else:
		if has_role:
			user_doc.roles = [r for r in user_doc.roles if r.role != "Pixtron Dealer"]
			user_doc.save()
		action = "revoked"
	return {"user": email, "dealer": dealer_name, "status": action}
