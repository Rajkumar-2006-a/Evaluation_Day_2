"""Notification & Alert Center for the Pixtron Admin Portal."""

from __future__ import annotations

from typing import Any

import frappe
from frappe.utils import add_days, today

from pixtron.portal.admin.auth import require_admin_access


def get_notifications_data() -> dict[str, Any]:
	ctx = require_admin_access()
	alerts: list[dict[str, Any]] = []
	t = today()
	soon = add_days(t, 30)

	# 1. Low stock items (actual_qty <= reorder_level or <= 5 for FG/RM)
	low_bins = frappe.db.sql(
		"""
		SELECT b.item_code, i.item_name, i.item_group, b.warehouse, b.actual_qty
		FROM `tabBin` b
		JOIN `tabItem` i ON i.name = b.item_code
		WHERE b.actual_qty <= 5 AND i.is_stock_item = 1 AND i.disabled = 0
		ORDER BY b.actual_qty ASC
		LIMIT 10
		""",
		as_dict=True,
	)
	for b in low_bins:
		alerts.append(
			{
				"category": "Low Inventory",
				"severity": "red" if b.actual_qty <= 0 else "orange",
				"title": f"{b.item_name} ({b.actual_qty:g} left)",
				"detail": f"{b.warehouse} · {b.item_group}",
				"href": f"/pixtron-portal/admin-inventory?search={frappe.utils.quote(b.item_code)}",
				"date": t,
			}
		)

	# 2. Pending / In-progress Work Orders
	pending_wos = frappe.get_all(
		"Work Order",
		filters={"docstatus": 1, "status": ["in", ["Not Started", "In Process"]]},
		fields=["name", "production_item", "qty", "produced_qty", "status", "modified"],
		order_by="modified desc",
		limit=10,
	)
	for wo in pending_wos:
		alerts.append(
			{
				"category": "Production Order",
				"severity": "blue",
				"title": f"{wo.name} — {wo.production_item} ({wo.status})",
				"detail": f"{wo.produced_qty:g} / {wo.qty:g} produced",
				"href": f"/pixtron-portal/admin-manufacturing",
				"date": str(wo.modified)[:10],
			}
		)

	# 3. Pending dealer warranty registrations
	if frappe.db.exists("DocType", "Dealer Sales Registration"):
		pend_dsr = frappe.get_all(
			"Dealer Sales Registration",
			filters={"docstatus": 1, "warranty_registration": ["is", "not set"]},
			fields=["name", "serial_number", "dealer_name", "purchase_date"],
			order_by="purchase_date desc",
			limit=10,
		)
		for d in pend_dsr:
			alerts.append(
				{
					"category": "Pending Warranty",
					"severity": "orange",
					"title": f"{d.serial_number} sold by {d.dealer_name}",
					"detail": f"Sale {d.name} awaiting warranty registration",
					"href": "/pixtron-portal/admin-warranty?status=Registration%20Pending",
					"date": str(d.purchase_date or t),
				}
			)

	# 4. Open Warranty Claims
	open_claims = frappe.get_all(
		"Warranty Claim",
		filters={"status": ["in", ["Open", "Work In Progress", "Replied"]]},
		fields=["name", "serial_no", "customer", "status", "complaint_date"],
		order_by="complaint_date desc",
		limit=10,
	)
	for wc in open_claims:
		alerts.append(
			{
				"category": "Warranty Claim",
				"severity": "red" if wc.status == "Open" else "orange",
				"title": f"{wc.name} — {wc.customer} ({wc.status})",
				"detail": f"Serial: {wc.serial_no or 'N/A'}",
				"href": "/pixtron-portal/admin-services",
				"date": str(wc.complaint_date or t),
			}
		)

	# 5. Pending Installation Requests
	pend_ir = frappe.get_all(
		"Installation Request",
		filters={"status": ["in", ["Pending", "Approved", "Scheduled"]]},
		fields=["name", "customer_name", "product", "serial_number", "status", "preferred_date"],
		order_by="preferred_date asc",
		limit=10,
	)
	for ir in pend_ir:
		overdue = ir.preferred_date and str(ir.preferred_date) < t and ir.status != "Completed"
		alerts.append(
			{
				"category": "Installation Request",
				"severity": "red" if overdue else "blue",
				"title": f"{ir.name} — {ir.customer_name} ({'Overdue' if overdue else ir.status})",
				"detail": f"{ir.product} · {ir.serial_number}",
				"href": f"/pixtron-portal/admin-installations?status={frappe.utils.quote(ir.status)}",
				"date": str(ir.preferred_date or t),
			}
		)

	# 6. Pending replacement / incomplete maintenance visits
	mvs = frappe.get_all(
		"Maintenance Visit",
		filters={"completion_status": "Partially Completed"},
		fields=["name", "customer", "mntc_date", "custom_does_it_need_any_replacement", "custom_material_request"],
		order_by="mntc_date asc",
		limit=10,
	)
	for mv in mvs:
		overdue = mv.mntc_date and str(mv.mntc_date) < t
		alerts.append(
			{
				"category": "Maintenance / Replacement",
				"severity": "red" if overdue else "orange",
				"title": f"{mv.name} — {mv.customer}" + (" (Replacement Needed)" if mv.custom_does_it_need_any_replacement else ""),
				"detail": f"MR: {mv.custom_material_request or 'None'} · {'Overdue' if overdue else 'In Progress'}",
				"href": "/pixtron-portal/admin-services",
				"date": str(mv.mntc_date or t),
			}
		)

	# 7. Warranties expiring within 30 days
	expiring = frappe.get_all(
		"Serial No",
		filters={"warranty_expiry_date": ["between", [t, soon]]},
		fields=["name", "item_code", "custom_customer_email", "warranty_expiry_date"],
		order_by="warranty_expiry_date asc",
		limit=10,
	)
	for sn in expiring:
		alerts.append(
			{
				"category": "Expiring Warranty",
				"severity": "orange",
				"title": f"{sn.name} expires {sn.warranty_expiry_date}",
				"detail": f"{sn.item_code} · {sn.custom_customer_email or 'No customer email'}",
				"href": f"/pixtron-portal/admin-traceability?serial_no={frappe.utils.quote(sn.name)}",
				"date": str(sn.warranty_expiry_date),
			}
		)

	# 8. Outstanding Dealer Invoices
	out_inv = frappe.get_all(
		"Sales Invoice",
		filters={"docstatus": 1, "outstanding_amount": [">", 0]},
		fields=["name", "customer", "outstanding_amount", "due_date"],
		order_by="due_date asc",
		limit=10,
	)
	for si in out_inv:
		alerts.append(
			{
				"category": "Outstanding Payment",
				"severity": "orange",
				"title": f"{si.name} — {si.customer}",
				"detail": f"Outstanding ₹{si.outstanding_amount:,.0f} · Due {si.due_date or 'N/A'}",
				"href": "/pixtron-portal/admin-sales",
				"date": str(si.due_date or t),
			}
		)

	# 9. Recent Error Logs (only System Manager / Administrator)
	if ctx["is_system_manager"]:
		errs = frappe.get_all(
			"Error Log",
			fields=["name", "method", "creation"],
			order_by="creation desc",
			limit=5,
		)
		for err in errs:
			alerts.append(
				{
					"category": "System Error",
					"severity": "red",
					"title": (err.method or "Error Log Entry")[:80],
					"detail": f"Log ID: {err.name}",
					"href": f"/app/error-log/{frappe.utils.quote(err.name)}",
					"date": str(err.creation)[:10],
				}
			)

	by_cat: dict[str, int] = {}
	for a in alerts:
		by_cat[a["category"]] = by_cat.get(a["category"], 0) + 1

	return {
		"alerts": alerts,
		"total": len(alerts),
		"by_category": by_cat,
	}
