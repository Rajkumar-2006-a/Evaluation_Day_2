"""Warranty management backend module for Pixtron Admin Portal."""

from __future__ import annotations

from typing import Any

import frappe
from frappe.utils import add_days, getdate, today

from pixtron.portal.admin.auth import require_admin_access


def get_warranty_data(search: str = "", status: str = "", dealer: str = "") -> dict[str, Any]:
	require_admin_access()
	t = today()
	t_dt = getdate(t)
	soon = add_days(t, 30)

	wrs = frappe.get_all(
		"Warranty register",
		fields=["name", "enter_your_name", "serial_no", "product", "customer_email_address", "purchase_date", "address_of_the_customer", "creation"],
		order_by="creation desc",
	)
	sn_names = list({w.serial_no for w in wrs if w.serial_no})
	sn_map = {}
	if sn_names:
		for s in frappe.get_all(
			"Serial No",
			filters={"name": ["in", sn_names]},
			fields=["name", "item_code", "item_name", "customer", "warranty_expiry_date", "warranty_period", "status"],
		):
			sn_map[s.name] = s

	rows = []
	active_cnt = expiring_cnt = expired_cnt = unknown_cnt = 0
	for w in wrs:
		sn = sn_map.get(w.serial_no, {})
		exp = sn.get("warranty_expiry_date")
		if exp:
			days_left = (getdate(exp) - t_dt).days
			if days_left < 0:
				w_status, color = "Expired", "red"
				expired_cnt += 1
			elif days_left <= 30:
				w_status, color = "Expiring Soon", "orange"
				expiring_cnt += 1
			else:
				w_status, color = "Active", "green"
				active_cnt += 1
		else:
			days_left = None
			w_status, color = "Unknown", "grey"
			unknown_cnt += 1

		rows.append(
			{
				"name": w.name,
				"serial_no": w.serial_no,
				"product": sn.get("item_name") or w.product or sn.get("item_code") or "—",
				"customer_name": w.enter_your_name,
				"customer_email": w.customer_email_address,
				"dealer": sn.get("customer") or "Direct / Unknown",
				"purchase_date": str(w.purchase_date) if w.purchase_date else None,
				"expiry_date": str(exp) if exp else None,
				"days_left": days_left,
				"status": w_status,
				"color": color,
			}
		)

	pending_dsr = []
	if frappe.db.exists("DocType", "Dealer Sales Registration"):
		for d in frappe.get_all(
			"Dealer Sales Registration",
			filters={"docstatus": 1, "warranty_registration": ["is", "not set"]},
			fields=["name", "serial_number", "product_name", "dealer_name", "customer_name", "customer_email", "purchase_date"],
			order_by="purchase_date desc",
		):
			pending_dsr.append(
				{
					"name": d.name,
					"serial_no": d.serial_number,
					"product": d.product_name,
					"customer_name": d.customer_name,
					"customer_email": d.customer_email,
					"dealer": d.dealer_name,
					"purchase_date": str(d.purchase_date) if d.purchase_date else None,
					"expiry_date": None,
					"days_left": None,
					"status": "Registration Pending",
					"color": "orange",
				}
			)

	all_rows = rows + pending_dsr
	q = (search or "").strip().lower()
	if q:
		all_rows = [
			r for r in all_rows
			if q in (r["serial_no"] or "").lower()
			or q in (r["customer_name"] or "").lower()
			or q in (r["customer_email"] or "").lower()
			or q in (r["name"] or "").lower()
		]
	if status:
		all_rows = [r for r in all_rows if r["status"] == status]
	if dealer:
		all_rows = [r for r in all_rows if r["dealer"] == dealer]

	claims = frappe.get_all(
		"Warranty Claim",
		fields=["name", "serial_no", "item_code", "customer", "status", "warranty_amc_status", "complaint_date", "resolution_date"],
		order_by="complaint_date desc",
		limit=50,
	)
	dealer_options = frappe.get_all("Customer", filters={"custom_is_dealer": 1}, pluck="name", order_by="name asc")

	return {
		"summary": {
			"total_registrations": len(wrs),
			"active": active_cnt,
			"expiring_30d": expiring_cnt,
			"expired": expired_cnt,
			"unknown": unknown_cnt,
			"pending_registrations": len(pending_dsr),
			"total_claims": len(claims),
			"open_claims": sum(1 for c in claims if c.status in ("Open", "Work In Progress", "Replied")),
			"closed_claims": sum(1 for c in claims if c.status == "Closed"),
		},
		"registrations": all_rows,
		"claims": claims,
		"dealer_options": dealer_options,
		"filters": {"search": search, "status": status, "dealer": dealer},
	}
