"""Reports hub & permission-aware CSV export backend for Pixtron Admin Portal."""

from __future__ import annotations

import csv
import io
from typing import Any

import frappe
from frappe import _

from pixtron.portal.admin.auth import require_admin_access

REPORT_CATALOG = [
	{"id": "dealer_sales", "title": "Dealer Sales Report", "desc": "Pixtron-to-Dealer submitted invoices & balances", "desk_route": "/app/query-report/Dealer%20Wise%20Sales%20Report", "exportable": True},
	{"id": "customer_sales", "title": "Customer Sales Report", "desc": "Direct customer invoices and Dealer Retail Sales (DSR)", "desk_route": "/app/sales-invoice", "exportable": True},
	{"id": "manufacturing", "title": "Manufacturing Report", "desc": "Submitted Work Orders, planned vs produced qty & status", "desk_route": "/app/work-order", "exportable": True},
	{"id": "inventory", "title": "Inventory Report", "desc": "Warehouse Bin quantities, reserved/projected qty & valuation", "desk_route": "/app/query-report/Stock%20Balance", "exportable": True},
	{"id": "warranty", "title": "Warranty Report", "desc": "Registered customer warranties and expiry dates", "desk_route": "/app/warranty-register", "exportable": True},
	{"id": "warranty_claims", "title": "Warranty Claim Report", "desc": "Warranty claims, statuses, complaint & resolution dates", "desk_route": "/app/warranty-claim", "exportable": True},
	{"id": "installations", "title": "Installation Report", "desc": "Installation requests, assigned technicians & completion", "desk_route": "/app/installation-request", "exportable": True},
	{"id": "service_cost", "title": "Service Cost Report", "desc": "Maintenance visits & linked material requests", "desk_route": "/app/maintenance-visit", "exportable": True},
	{"id": "technician_perf", "title": "Technician Performance Report", "desc": "Installation count & completion ratings per team", "desk_route": "/app/installation-team", "exportable": True},
	{"id": "supplier_perf", "title": "Supplier Performance Report", "desc": "Purchase Receipts, total value & rejected quantities", "desk_route": "/app/purchase-receipt", "exportable": True},
	{"id": "component_failure", "title": "Component Failure Report", "desc": "Recorded receipt rejections (field mapping unavailable)", "desk_route": "/app/quality-inspection", "exportable": False},
	{"id": "product_profit", "title": "Product Profitability Report", "desc": "Open ERPNext Gross Profit report for exact COGS", "desk_route": "/app/query-report/Gross%20Profit", "exportable": False},
]


def get_reports_catalog() -> dict[str, Any]:
	require_admin_access()
	return {"reports": REPORT_CATALOG}


def build_report_csv(report_id: str) -> tuple[str, str]:
	require_admin_access()
	buf = io.StringIO()
	w = csv.writer(buf)

	if report_id == "dealer_sales":
		rows = frappe.db.sql(
			"""
			SELECT si.name, si.customer, si.posting_date, si.base_grand_total, si.outstanding_amount, si.status
			FROM `tabSales Invoice` si JOIN `tabCustomer` c ON c.name = si.customer
			WHERE si.docstatus = 1 AND c.custom_is_dealer = 1 ORDER BY si.posting_date DESC
			""",
			as_dict=True,
		)
		w.writerow(["Invoice", "Dealer", "Date", "Grand Total", "Outstanding", "Status"])
		for r in rows:
			w.writerow([r.name, r.customer, r.posting_date, r.base_grand_total, r.outstanding_amount, r.status])
		return "pixtron-dealer-sales.csv", buf.getvalue()

	if report_id == "customer_sales":
		rows = frappe.get_all("Dealer Sales Registration", filters={"docstatus": 1}, fields=["name", "dealer_name", "serial_number", "customer_name", "purchase_date", "selling_price", "warranty_status"])
		w.writerow(["DSR ID", "Dealer", "Serial", "Customer", "Purchase Date", "Selling Price", "Warranty Status"])
		for r in rows:
			w.writerow([r.name, r.dealer_name, r.serial_number, r.customer_name, r.purchase_date, r.selling_price, r.warranty_status])
		return "pixtron-dealer-retail-sales.csv", buf.getvalue()

	if report_id == "manufacturing":
		rows = frappe.get_all("Work Order", filters={"docstatus": 1}, fields=["name", "production_item", "bom_no", "qty", "produced_qty", "status", "fg_warehouse"])
		w.writerow(["Work Order", "Item", "BOM", "Planned Qty", "Produced Qty", "Status", "FG Warehouse"])
		for r in rows:
			w.writerow([r.name, r.production_item, r.bom_no, r.qty, r.produced_qty, r.status, r.fg_warehouse])
		return "pixtron-manufacturing.csv", buf.getvalue()

	if report_id == "inventory":
		rows = frappe.db.sql(
			"""
			SELECT b.item_code, i.item_name, i.item_group, b.warehouse, b.actual_qty, b.reserved_qty, b.projected_qty, b.valuation_rate, b.stock_value
			FROM `tabBin` b JOIN `tabItem` i ON i.name = b.item_code ORDER BY b.warehouse, b.item_code
			""",
			as_dict=True,
		)
		w.writerow(["Item Code", "Item Name", "Item Group", "Warehouse", "Actual Qty", "Reserved Qty", "Projected Qty", "Valuation Rate", "Stock Value"])
		for r in rows:
			w.writerow([r.item_code, r.item_name, r.item_group, r.warehouse, r.actual_qty, r.reserved_qty, r.projected_qty, r.valuation_rate, r.stock_value])
		return "pixtron-inventory.csv", buf.getvalue()

	if report_id == "warranty":
		rows = frappe.get_all("Warranty register", fields=["name", "enter_your_name", "serial_no", "customer_email_address", "purchase_date"])
		w.writerow(["ID", "Customer", "Serial No", "Email", "Purchase Date"])
		for r in rows:
			w.writerow([r.name, r.enter_your_name, r.serial_no, r.customer_email_address, r.purchase_date])
		return "pixtron-warranties.csv", buf.getvalue()

	if report_id == "warranty_claims":
		rows = frappe.get_all("Warranty Claim", fields=["name", "serial_no", "customer", "status", "warranty_amc_status", "complaint_date", "resolution_date"])
		w.writerow(["Claim", "Serial No", "Customer", "Status", "Warranty Status", "Complaint Date", "Resolution Date"])
		for r in rows:
			w.writerow([r.name, r.serial_no, r.customer, r.status, r.warranty_amc_status, r.complaint_date, r.resolution_date])
		return "pixtron-warranty-claims.csv", buf.getvalue()

	if report_id == "installations":
		rows = frappe.get_all("Installation Request", fields=["name", "customer_name", "serial_number", "product", "status", "preferred_date", "installation_date", "assigned_technican"])
		w.writerow(["ID", "Customer", "Serial No", "Product", "Status", "Preferred Date", "Scheduled Date", "Technician ID"])
		for r in rows:
			w.writerow([r.name, r.customer_name, r.serial_number, r.product, r.status, r.preferred_date, r.installation_date, r.assigned_technican])
		return "pixtron-installations.csv", buf.getvalue()

	if report_id == "service_cost":
		rows = frappe.get_all("Maintenance Visit", fields=["name", "customer", "mntc_date", "completion_status", "custom_does_it_need_any_replacement", "custom_material_request"])
		w.writerow(["Visit", "Customer", "Date", "Status", "Replacement Needed", "Material Request"])
		for r in rows:
			w.writerow([r.name, r.customer, r.mntc_date, r.completion_status, r.custom_does_it_need_any_replacement, r.custom_material_request])
		return "pixtron-maintenance-visits.csv", buf.getvalue()

	if report_id == "technician_perf":
		rows = frappe.db.sql(
			"""
			SELECT t.technician_name, COUNT(ir.name) AS assigned,
			       SUM(CASE WHEN ir.status='Completed' THEN 1 ELSE 0 END) AS completed,
			       AVG(ic.customer_rating) AS avg_rating
			FROM `tabInstallation Team` t
			LEFT JOIN `tabInstallation Request` ir ON ir.assigned_technican = t.name
			LEFT JOIN `tabInstallation Completion` ic ON ic.request = ir.name
			GROUP BY t.name, t.technician_name
			""",
			as_dict=True,
		)
		w.writerow(["Technician", "Assigned", "Completed", "Avg Rating (0-5)"])
		for r in rows:
			w.writerow([r.technician_name, r.assigned, r.completed, round((r.avg_rating or 0) * 5, 2) if r.avg_rating else ""])
		return "pixtron-technician-performance.csv", buf.getvalue()

	if report_id == "supplier_perf":
		rows = frappe.db.sql(
			"""
			SELECT pr.supplier, COUNT(DISTINCT pr.name) AS receipts,
			       COALESCE(SUM(pri.qty), 0) AS qty, COALESCE(SUM(pri.rejected_qty), 0) AS rejected,
			       COALESCE(SUM(pri.base_amount), 0) AS value
			FROM `tabPurchase Receipt` pr JOIN `tabPurchase Receipt Item` pri ON pri.parent = pr.name
			WHERE pr.docstatus = 1 GROUP BY pr.supplier
			""",
			as_dict=True,
		)
		w.writerow(["Supplier", "Receipts", "Qty Received", "Rejected Qty", "Total Value"])
		for r in rows:
			w.writerow([r.supplier, r.receipts, r.qty, r.rejected, r.value])
		return "pixtron-supplier-performance.csv", buf.getvalue()

	frappe.throw(_("Export not available for report: {0}").format(report_id), frappe.ValidationError)
