"""Service & maintenance management backend module for Pixtron Admin Portal."""

from __future__ import annotations

import re
from typing import Any

import frappe
from frappe import _
from frappe.utils import date_diff, getdate

from pixtron.portal.admin.auth import require_admin_access

TAG_RE = re.compile(r"<[^>]+>")


def get_services_data() -> dict[str, Any]:
	require_admin_access()

	claims = frappe.get_all(
		"Warranty Claim",
		fields=[
			"name",
			"serial_no",
			"item_code",
			"customer",
			"status",
			"warranty_amc_status",
			"complaint",
			"complaint_date",
			"resolution_date",
			"resolution_details",
		],
		order_by="complaint_date desc, creation desc",
		limit=50,
	)
	res_days = []
	for c in claims:
		c["complaint_plain"] = " ".join(TAG_RE.sub(" ", c.complaint or "").split())[:140]
		if c.complaint_date and c.resolution_date:
			res_days.append(max(date_diff(getdate(c.resolution_date), getdate(c.complaint_date)), 0))
	avg_res_days = round(sum(res_days) / len(res_days), 1) if res_days else None

	visits = frappe.get_all(
		"Maintenance Visit",
		fields=[
			"name",
			"customer",
			"mntc_date",
			"completion_status",
			"maintenance_type",
			"custom_does_it_need_any_replacement",
			"custom_material_request",
		],
		order_by="mntc_date desc, creation desc",
		limit=50,
	)

	material_requests = frappe.get_all(
		"Material Request",
		fields=["name", "material_request_type", "transaction_date", "status", "docstatus"],
		order_by="transaction_date desc",
		limit=30,
	)

	replacement_items = []
	if frappe.db.exists("DocType", "Replacement Item"):
		replacement_items = frappe.get_all(
			"Replacement Item",
			fields=["parent", "item_code", "item_name", "quantity"],
			limit=50,
		)

	return {
		"summary": {
			"open_claims": sum(1 for c in claims if c.status in ("Open", "Work In Progress", "Replied")),
			"total_claims": len(claims),
			"closed_claims": sum(1 for c in claims if c.status == "Closed"),
			"total_visits": len(visits),
			"pending_visits": sum(1 for v in visits if v.completion_status != "Fully Completed"),
			"replacement_requests": sum(1 for v in visits if v.custom_does_it_need_any_replacement),
			"material_requests": len(material_requests),
			"avg_resolution_days": avg_res_days,
		},
		"claims": claims,
		"visits": visits,
		"material_requests": material_requests,
		"replacement_items": replacement_items,
	}


def update_warranty_claim_status(claim_id: str, status: str) -> dict[str, Any]:
	"""Update Warranty Claim status using standard Frappe controller validation."""
	require_admin_access()
	allowed = {"Open", "Work In Progress", "Closed", "Cancelled", "Replied"}
	if status not in allowed:
		frappe.throw(_("Invalid Warranty Claim status."), frappe.ValidationError)
	if not frappe.db.exists("Warranty Claim", claim_id):
		frappe.throw(_("Warranty Claim {0} not found.").format(claim_id), frappe.DoesNotExistError)

	doc = frappe.get_doc("Warranty Claim", claim_id)
	doc.status = status
	doc.save()
	return {"name": doc.name, "status": doc.status}
