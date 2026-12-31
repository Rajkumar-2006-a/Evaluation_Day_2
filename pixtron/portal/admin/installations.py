"""Installation management backend module (list + calendar + workflow actions)."""

from __future__ import annotations

from typing import Any

import frappe
from frappe import _
from frappe.utils import today

from pixtron.portal.admin.auth import require_admin_access


def get_installations_data(status: str = "", search: str = "") -> dict[str, Any]:
	require_admin_access()
	t = today()

	teams = frappe.get_all("Installation Team", fields=["name", "technician_name", "mobile_number"], order_by="technician_name asc")
	team_map = {tm.name: tm for tm in teams}

	requests = frappe.get_all(
		"Installation Request",
		fields=[
			"name",
			"customer_name",
			"mobile_number",
			"email",
			"product",
			"serial_number",
			"preferred_date",
			"installation_date",
			"installation_address",
			"status",
			"assigned_technican",
			"technician_mobile",
			"creation",
		],
		order_by="creation desc",
	)
	completions = frappe.get_all(
		"Installation Completion",
		fields=["name", "request", "completed_on", "remark", "customer_rating"],
	)
	comp_map = {c.request: c for c in completions}

	overdue_cnt = 0
	status_counts: dict[str, int] = {
		"Pending": 0,
		"Approved": 0,
		"Scheduled": 0,
		"Completed": 0,
		"Rejected": 0,
	}
	rows = []
	for ir in requests:
		st = ir.status or "Pending"
		status_counts[st] = status_counts.get(st, 0) + 1
		sched = ir.installation_date or ir.preferred_date
		is_overdue = bool(sched and str(sched) < t and st not in ("Completed", "Rejected"))
		if is_overdue:
			overdue_cnt += 1
		tm = team_map.get(ir.assigned_technican)
		comp = comp_map.get(ir.name)
		rows.append(
			{
				"name": ir.name,
				"customer_name": ir.customer_name,
				"mobile_number": ir.mobile_number,
				"email": ir.email,
				"product": ir.product,
				"serial_no": ir.serial_number,
				"preferred_date": str(ir.preferred_date) if ir.preferred_date else None,
				"installation_date": str(ir.installation_date) if ir.installation_date else None,
				"installation_address": ir.installation_address,
				"status": st,
				"is_overdue": is_overdue,
				"assigned_technician_id": ir.assigned_technican,
				"technician_name": tm.technician_name if tm else None,
				"technician_mobile": ir.technician_mobile or (tm.mobile_number if tm else None),
				"completed_on": str(comp.completed_on)[:16] if (comp and comp.completed_on) else None,
				"rating": round((comp.customer_rating or 0) * 5, 1) if (comp and comp.customer_rating) else None,
				"remark": comp.remark if comp else None,
			}
		)

	filtered = rows
	if status:
		filtered = [r for r in filtered if r["status"] == status]
	q = (search or "").strip().lower()
	if q:
		filtered = [
			r for r in filtered
			if q in (r["name"] or "").lower()
			or q in (r["customer_name"] or "").lower()
			or q in (r["serial_no"] or "").lower()
			or q in (r["product"] or "").lower()
		]

	# Calendar items sorted by scheduled/preferred date
	calendar_events = sorted(
		[r for r in rows if r["installation_date"] or r["preferred_date"]],
		key=lambda r: r["installation_date"] or r["preferred_date"] or "",
	)

	return {
		"summary": {
			"total": len(requests),
			"pending": status_counts.get("Pending", 0),
			"approved": status_counts.get("Approved", 0),
			"scheduled": status_counts.get("Scheduled", 0),
			"completed": status_counts.get("Completed", 0),
			"rejected": status_counts.get("Rejected", 0),
			"overdue": overdue_cnt,
		},
		"requests": filtered,
		"calendar_events": calendar_events,
		"teams": teams,
		"filters": {"status": status, "search": search},
	}


def update_installation_action(
	request_id: str,
	status: str | None = None,
	assigned_technician: str | None = None,
	installation_date: str | None = None,
) -> dict[str, Any]:
	"""Update Installation Request using standard Frappe document validation."""
	require_admin_access()
	if not frappe.db.exists("Installation Request", request_id):
		frappe.throw(_("Installation Request {0} not found.").format(request_id), frappe.DoesNotExistError)

	allowed_statuses = {"Pending", "Approved", "Rejected", "Scheduled", "Completed"}
	doc = frappe.get_doc("Installation Request", request_id)
	if status:
		if status not in allowed_statuses:
			frappe.throw(_("Invalid installation status: {0}").format(status), frappe.ValidationError)
		doc.status = status
	if assigned_technician:
		if not frappe.db.exists("Installation Team", assigned_technician):
			frappe.throw(_("Installation Team {0} not found.").format(assigned_technician), frappe.DoesNotExistError)
		doc.assigned_technican = assigned_technician
		doc.technician_mobile = frappe.db.get_value("Installation Team", assigned_technician, "mobile_number")
	if installation_date:
		doc.installation_date = installation_date

	doc.save()
	return {
		"name": doc.name,
		"status": doc.status,
		"assigned_technican": doc.assigned_technican,
		"installation_date": str(doc.installation_date) if doc.installation_date else None,
	}
