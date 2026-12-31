"""Inventory management backend module (separates company warehouse stock vs dealer-delivered)."""

from __future__ import annotations

import csv
import io
from typing import Any

import frappe
from frappe.utils import date_diff, flt, getdate, today

from pixtron.portal.admin.auth import get_admin_filter_options, require_admin_access, resolve_company_filter


def get_inventory_data(
	search: str = "",
	warehouse: str = "",
	item_group: str = "",
	company: str | None = None,
) -> dict[str, Any]:
	ctx = require_admin_access()
	active_company = resolve_company_filter(company, ctx)
	filter_opts = get_admin_filter_options(ctx, active_company)
	t = getdate(today())

	where = ["1=1"]
	params: list[Any] = []
	if active_company:
		where.append("w.company = %s")
		params.append(active_company)
	if warehouse:
		where.append("b.warehouse = %s")
		params.append(warehouse)
	if item_group:
		where.append("i.item_group = %s")
		params.append(item_group)
	if search:
		like = f"%{search.strip()}%"
		where.append("(b.item_code LIKE %s OR i.item_name LIKE %s)")
		params.extend([like, like])

	bins = frappe.db.sql(
		f"""
		SELECT b.item_code, i.item_name, i.item_group, b.warehouse,
		       b.actual_qty, b.reserved_qty, b.projected_qty, b.valuation_rate, b.stock_value
		FROM `tabBin` b
		JOIN `tabItem` i ON i.name = b.item_code
		JOIN `tabWarehouse` w ON w.name = b.warehouse
		WHERE {' AND '.join(where)}
		ORDER BY i.item_group ASC, b.actual_qty DESC
		""",
		tuple(params),
		as_dict=True,
	)

	fg_qty = sum(flt(r.actual_qty) for r in bins if r.item_group == "Products")
	rm_qty = sum(flt(r.actual_qty) for r in bins if r.item_group == "Raw Material")
	spare_qty = sum(flt(r.actual_qty) for r in bins if r.item_group in ("Sub Assemblies", "Consumable"))
	total_val = sum(flt(r.stock_value) for r in bins)
	low_stock = [r for r in bins if 0 < flt(r.actual_qty) <= 10]
	out_of_stock = [r for r in bins if flt(r.actual_qty) <= 0]

	# Warehouse summary
	wh_summary: dict[str, dict[str, Any]] = {}
	for r in bins:
		if r.warehouse not in wh_summary:
			wh_summary[r.warehouse] = {"warehouse": r.warehouse, "qty": 0.0, "value": 0.0, "items": 0}
		wh_summary[r.warehouse]["qty"] += flt(r.actual_qty)
		wh_summary[r.warehouse]["value"] += flt(r.stock_value)
		wh_summary[r.warehouse]["items"] += 1

	# Serial ownership split: company-owned warehouse stock vs delivered to dealers
	serial_where = ["1=1"]
	serial_params: list[Any] = []
	if search:
		like = f"%{search.strip()}%"
		serial_where.append("(sn.name LIKE %s OR sn.item_code LIKE %s OR COALESCE(sn.customer, '') LIKE %s)")
		serial_params.extend([like, like, like])

	serial_counts = frappe.db.sql(
		f"""
		SELECT status, IF(COALESCE(customer, '') = '', 'Company Warehouse', 'Delivered to Customer/Dealer') AS holder,
		       COUNT(*) AS cnt
		FROM `tabSerial No`
		GROUP BY status, holder
		""",
		as_dict=True,
	)

	dealer_delivered = frappe.db.sql(
		"""
		SELECT sn.name, sn.item_code, sn.item_name, sn.customer, sn.status, sn.posting_date, sn.warranty_expiry_date
		FROM `tabSerial No` sn
		JOIN `tabCustomer` c ON c.name = sn.customer
		WHERE c.custom_is_dealer = 1
		ORDER BY sn.name ASC
		LIMIT 50
		""",
		as_dict=True,
	)

	company_serials = frappe.get_all(
		"Serial No",
		filters={"status": "Active", "customer": ["is", "not set"]},
		fields=["name", "item_code", "item_name", "warehouse", "posting_date"],
		order_by="name asc",
		limit=50,
	)
	for s in company_serials:
		s["age_days"] = max(date_diff(t, getdate(s.posting_date)), 0) if s.posting_date else None

	# Recent Stock Movements
	movements = frappe.get_all(
		"Stock Ledger Entry",
		filters={"is_cancelled": 0},
		fields=["name", "posting_date", "item_code", "warehouse", "voucher_type", "voucher_no", "actual_qty", "valuation_rate"],
		order_by="posting_date desc, posting_time desc",
		limit=30,
	)

	item_groups = frappe.get_all("Item Group", filters={"is_group": 0}, pluck="name", order_by="name asc")

	return {
		"summary": {
			"fg_qty": int(fg_qty),
			"rm_qty": int(rm_qty),
			"spare_qty": int(spare_qty),
			"total_valuation": round(total_val, 2),
			"low_stock_count": len(low_stock),
			"out_of_stock_count": len(out_of_stock),
			"dealer_delivered_count": len(dealer_delivered),
			"company_active_serials": frappe.db.count("Serial No", {"status": "Active", "customer": ["is", "not set"]}),
		},
		"bins": bins,
		"warehouse_summary": sorted(wh_summary.values(), key=lambda x: x["value"], reverse=True),
		"serial_counts": serial_counts,
		"dealer_delivered_serials": dealer_delivered,
		"company_serials": company_serials,
		"movements": movements,
		"low_stock_items": low_stock + out_of_stock,
		"filter_options": {
			"warehouses": filter_opts["warehouses"],
			"item_groups": item_groups,
		},
		"filters": {"search": search, "warehouse": warehouse, "item_group": item_group},
	}


def export_inventory_csv(search: str = "", warehouse: str = "", item_group: str = "") -> str:
	data = get_inventory_data(search=search, warehouse=warehouse, item_group=item_group)
	buf = io.StringIO()
	w = csv.writer(buf)
	w.writerow(["Item Code", "Item Name", "Item Group", "Warehouse", "Actual Qty", "Reserved Qty", "Projected Qty", "Valuation Rate", "Stock Value"])
	for r in data["bins"]:
		w.writerow([r.item_code, r.item_name, r.item_group, r.warehouse, r.actual_qty, r.reserved_qty, r.projected_qty, r.valuation_rate, r.stock_value])
	return buf.getvalue()
