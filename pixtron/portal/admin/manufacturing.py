"""Manufacturing management backend module for Pixtron Admin Portal."""

from __future__ import annotations

from typing import Any

import frappe
from frappe.utils import flt

from pixtron.portal.admin.auth import require_admin_access, resolve_company_filter


def get_manufacturing_data(company: str | None = None) -> dict[str, Any]:
	ctx = require_admin_access()
	active_company = resolve_company_filter(company, ctx)

	wo_filters: dict[str, Any] = {"docstatus": 1}
	if active_company:
		wo_filters["company"] = active_company

	work_orders = frappe.get_all(
		"Work Order",
		filters=wo_filters,
		fields=[
			"name",
			"production_item",
			"item_name",
			"bom_no",
			"qty",
			"produced_qty",
			"status",
			"fg_warehouse",
			"wip_warehouse",
			"planned_start_date",
			"actual_start_date",
			"actual_end_date",
		],
		order_by="creation desc",
		limit=50,
	)

	total_manufactured = sum(flt(w.produced_qty) for w in work_orders)
	completed_wos = sum(1 for w in work_orders if w.status == "Completed")
	pending_wos = sum(1 for w in work_orders if w.status == "Not Started")
	wip_wos = sum(1 for w in work_orders if w.status == "In Process")

	# Model-wise production
	model_map: dict[str, dict[str, Any]] = {}
	for w in work_orders:
		key = w.production_item
		if key not in model_map:
			model_map[key] = {"item_code": key, "item_name": w.item_name or key, "planned": 0.0, "produced": 0.0}
		model_map[key]["planned"] += flt(w.qty)
		model_map[key]["produced"] += flt(w.produced_qty)

	# Manufacturing stock entries & cost
	se_filters: dict[str, Any] = {"docstatus": 1, "purpose": ["in", ["Manufacture", "Material Transfer for Manufacture"]]}
	if active_company:
		se_filters["company"] = active_company
	stock_entries = frappe.get_all(
		"Stock Entry",
		filters=se_filters,
		fields=[
			"name",
			"stock_entry_type",
			"purpose",
			"work_order",
			"posting_date",
			"total_incoming_value",
			"total_outgoing_value",
			"fg_completed_qty",
		],
		order_by="posting_date desc, creation desc",
		limit=40,
	)
	mfg_cost = sum(flt(se.total_outgoing_value) for se in stock_entries if se.purpose == "Manufacture")

	# Raw material consumption from submitted Manufacture Stock Entries
	rm_consumption = frappe.db.sql(
		"""
		SELECT sed.item_code, sed.item_name, COALESCE(SUM(sed.qty), 0) AS qty,
		       COALESCE(SUM(sed.amount), 0) AS amount, sed.uom
		FROM `tabStock Entry` se
		JOIN `tabStock Entry Detail` sed ON sed.parent = se.name
		WHERE se.docstatus = 1 AND se.purpose = 'Manufacture'
		  AND sed.s_warehouse IS NOT NULL AND sed.s_warehouse != ''
		GROUP BY sed.item_code, sed.item_name, sed.uom
		ORDER BY amount DESC
		LIMIT 20
		""",
		as_dict=True,
	)

	boms = frappe.get_all(
		"BOM",
		filters={"docstatus": 1, "is_active": 1},
		fields=["name", "item", "item_name", "quantity", "total_cost", "is_default"],
		order_by="creation desc",
		limit=20,
	)
	production_plans = frappe.get_all(
		"Production Plan",
		fields=["name", "posting_date", "status", "total_planned_qty", "total_produced_qty"],
		order_by="creation desc",
		limit=20,
	)
	job_cards = frappe.get_all(
		"Job Card",
		fields=["name", "work_order", "operation", "workstation", "status", "total_completed_qty", "total_time_in_mins"],
		order_by="creation desc",
		limit=25,
	)
	workstations = frappe.get_all(
		"Workstation",
		fields=["name", "workstation_name", "hour_rate", "status"],
		order_by="name asc",
	)
	qi_rows = frappe.get_all(
		"Quality Inspection",
		fields=["name", "item_code", "inspection_type", "status", "report_date", "reference_name"],
		order_by="report_date desc",
		limit=20,
	)
	rejected_qi = sum(1 for q in qi_rows if q.status == "Rejected")

	return {
		"summary": {
			"total_manufactured": int(total_manufactured),
			"work_orders": len(work_orders),
			"completed_wos": completed_wos,
			"pending_wos": pending_wos,
			"wip_wos": wip_wos,
			"manufacturing_cost": round(mfg_cost, 2),
			"production_plans": len(production_plans),
			"quality_inspections": len(qi_rows),
			"rejected_qi": rejected_qi,
		},
		"work_orders": work_orders,
		"model_production": sorted(model_map.values(), key=lambda x: x["produced"], reverse=True),
		"stock_entries": stock_entries,
		"rm_consumption": rm_consumption,
		"boms": boms,
		"production_plans": production_plans,
		"job_cards": job_cards,
		"workstations": workstations,
		"quality_inspections": qi_rows,
	}
