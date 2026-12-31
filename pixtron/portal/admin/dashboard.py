"""Main Admin Dashboard KPIs, chart data, and recent activity aggregations."""

from __future__ import annotations

import re
from collections import Counter
from typing import Any

import frappe
from frappe.utils import add_days, flt, get_first_day, get_last_day, today

from pixtron.portal.admin.auth import (
	build_monthly_buckets,
	get_admin_filter_options,
	require_admin_access,
	resolve_company_filter,
	resolve_date_range,
)

TAG_RE = re.compile(r"<[^>]+>")


def _strip_html(text: str | None) -> str:
	if not text:
		return ""
	return " ".join(TAG_RE.sub(" ", text).split())


def get_dashboard_data(
	period: str = "all",
	from_date: str | None = None,
	to_date: str | None = None,
	company: str | None = None,
	warehouse: str | None = None,
	model: str | None = None,
) -> dict[str, Any]:
	ctx = require_admin_access()
	active_company = resolve_company_filter(company, ctx)
	start_dt, end_dt, norm_period = resolve_date_range(period, from_date, to_date)
	filter_opts = get_admin_filter_options(ctx, active_company)
	t = today()
	soon = add_days(t, 30)
	month_start = str(get_first_day(t))
	month_end = str(get_last_day(t))

	# 1. Company Revenue (submitted Sales Invoices net of returns — NEVER adds dealer retail revenue)
	si_where = ["si.docstatus = 1"]
	si_params: list[Any] = []
	if active_company:
		si_where.append("si.company = %s")
		si_params.append(active_company)
	if start_dt:
		si_where.append("si.posting_date >= %s")
		si_params.append(start_dt)
	if end_dt:
		si_where.append("si.posting_date <= %s")
		si_params.append(end_dt)

	if model:
		si_sql = f"""
			SELECT COALESCE(SUM(sii.base_net_amount), 0) AS revenue,
			       COUNT(DISTINCT si.name) AS inv_count
			FROM `tabSales Invoice` si
			JOIN `tabSales Invoice Item` sii ON sii.parent = si.name
			WHERE {' AND '.join(si_where)} AND sii.item_code = %s
		"""
		si_row = frappe.db.sql(si_sql, tuple(si_params + [model]), as_dict=True)[0]
	else:
		si_sql = f"""
			SELECT COALESCE(SUM(si.base_net_total), 0) AS net_revenue,
			       COALESCE(SUM(si.base_grand_total), 0) AS revenue,
			       COALESCE(SUM(si.outstanding_amount), 0) AS outstanding,
			       COUNT(*) AS inv_count
			FROM `tabSales Invoice` si
			WHERE {' AND '.join(si_where)}
		"""
		si_row = frappe.db.sql(si_sql, tuple(si_params), as_dict=True)[0]

	total_revenue = flt(si_row.get("revenue"))

	# Monthly revenue (always current month for KPI card)
	m_where = ["docstatus = 1", "posting_date BETWEEN %s AND %s"]
	m_params: list[Any] = [month_start, month_end]
	if active_company:
		m_where.append("company = %s")
		m_params.append(active_company)
	monthly_revenue = flt(
		frappe.db.sql(
			f"SELECT COALESCE(SUM(base_grand_total), 0) FROM `tabSales Invoice` WHERE {' AND '.join(m_where)}",
			tuple(m_params),
		)[0][0]
	)

	# 2. Manufacturing (submitted Manufacture Stock Entries / Work Orders)
	wo_where = ["docstatus = 1"]
	wo_params: list[Any] = []
	if active_company:
		wo_where.append("company = %s")
		wo_params.append(active_company)
	if model:
		wo_where.append("production_item = %s")
		wo_params.append(model)
	if warehouse:
		wo_where.append("fg_warehouse = %s")
		wo_params.append(warehouse)
	if start_dt:
		wo_where.append("DATE(COALESCE(actual_end_date, planned_start_date, creation)) >= %s")
		wo_params.append(start_dt)
	if end_dt:
		wo_where.append("DATE(COALESCE(actual_end_date, planned_start_date, creation)) <= %s")
		wo_params.append(end_dt)

	tvs_manufactured = flt(
		frappe.db.sql(
			f"SELECT COALESCE(SUM(produced_qty), 0) FROM `tabWork Order` WHERE {' AND '.join(wo_where)}",
			tuple(wo_params),
		)[0][0]
	)

	# 3. TVs sold by Pixtron (submitted Delivery Note qty for Products item group, net of returns)
	dn_where = ["dn.docstatus = 1", "i.item_group = 'Products'"]
	dn_params: list[Any] = []
	if active_company:
		dn_where.append("dn.company = %s")
		dn_params.append(active_company)
	if model:
		dn_where.append("dni.item_code = %s")
		dn_params.append(model)
	if warehouse:
		dn_where.append("dni.warehouse = %s")
		dn_params.append(warehouse)
	if start_dt:
		dn_where.append("dn.posting_date >= %s")
		dn_params.append(start_dt)
	if end_dt:
		dn_where.append("dn.posting_date <= %s")
		dn_params.append(end_dt)

	tvs_sold_pixtron = flt(
		frappe.db.sql(
			f"""
			SELECT COALESCE(SUM(dni.qty), 0)
			FROM `tabDelivery Note` dn
			JOIN `tabDelivery Note Item` dni ON dni.parent = dn.name
			JOIN `tabItem` i ON i.name = dni.item_code
			WHERE {' AND '.join(dn_where)}
			""",
			tuple(dn_params),
		)[0][0]
	)

	# 4. Dealer Retail Sales (DSR count — strictly separate from Pixtron revenue)
	dealer_retail_count = 0
	dealer_retail_revenue = 0.0
	if frappe.db.exists("DocType", "Dealer Sales Registration"):
		dsr_where = ["docstatus = 1"]
		dsr_params: list[Any] = []
		if model:
			dsr_where.append("item_code = %s")
			dsr_params.append(model)
		if start_dt:
			dsr_where.append("purchase_date >= %s")
			dsr_params.append(start_dt)
		if end_dt:
			dsr_where.append("purchase_date <= %s")
			dsr_params.append(end_dt)
		dsr_row = frappe.db.sql(
			f"SELECT COUNT(*) AS cnt, COALESCE(SUM(selling_price), 0) AS rev FROM `tabDealer Sales Registration` WHERE {' AND '.join(dsr_where)}",
			tuple(dsr_params),
			as_dict=True,
		)[0]
		dealer_retail_count = int(dsr_row.cnt or 0)
		dealer_retail_revenue = flt(dsr_row.rev)

	# 5. Available Finished Goods (company warehouse Bin qty for Products)
	bin_where = ["i.item_group = 'Products'"]
	bin_params: list[Any] = []
	if warehouse:
		bin_where.append("b.warehouse = %s")
		bin_params.append(warehouse)
	if model:
		bin_where.append("b.item_code = %s")
		bin_params.append(model)
	if active_company:
		bin_where.append("w.company = %s")
		bin_params.append(active_company)
	fg_available = flt(
		frappe.db.sql(
			f"""
			SELECT COALESCE(SUM(b.actual_qty), 0)
			FROM `tabBin` b
			JOIN `tabItem` i ON i.name = b.item_code
			JOIN `tabWarehouse` w ON w.name = b.warehouse
			WHERE {' AND '.join(bin_where)}
			""",
			tuple(bin_params),
		)[0][0]
	)

	# 6. Customers & Dealers (distinct)
	total_dealers = frappe.db.count("Customer", {"custom_is_dealer": 1, "disabled": 0})
	total_customers = frappe.db.count("Customer", {"custom_is_dealer": 0, "disabled": 0})

	# 7. Warranties
	wr_total = frappe.db.count("Warranty register")
	active_warranties = frappe.db.count("Serial No", {"warranty_expiry_date": [">=", t]})
	expiring_30d = frappe.db.count("Serial No", {"warranty_expiry_date": ["between", [t, soon]]})
	expired_warranties = frappe.db.count("Serial No", {"warranty_expiry_date": ["<", t]})
	# Ensure Serial No without warranty_expiry_date isn't counted
	pending_warranties = 0
	if frappe.db.exists("DocType", "Dealer Sales Registration"):
		pending_warranties = frappe.db.count(
			"Dealer Sales Registration",
			{"docstatus": 1, "warranty_registration": ["is", "not set"]},
		)

	# 8. Installations, Claims, Service Requests
	pending_installations = frappe.db.count("Installation Request", {"status": ["in", ["Pending", "Approved", "Scheduled"]]})
	open_claims = frappe.db.count("Warranty Claim", {"status": ["in", ["Open", "Work In Progress", "Replied"]]})
	pending_services = frappe.db.count("Maintenance Visit", {"completion_status": "Partially Completed"})

	# --- CHARTS ---
	buckets = build_monthly_buckets(6)
	month_keys = {b["key"] for b in buckets}

	# Chart 1: Monthly Revenue Trend
	rev_rows = frappe.db.sql(
		"""
		SELECT DATE_FORMAT(posting_date, '%%Y-%%m') AS ym, COALESCE(SUM(base_grand_total), 0) AS total
		FROM `tabSales Invoice`
		WHERE docstatus = 1
		GROUP BY ym
		""",
		as_dict=True,
	)
	rev_by_m = {r.ym: flt(r.total) for r in rev_rows}
	monthly_revenue_chart = [
		{"label": b["label"], "key": b["key"], "value": rev_by_m.get(b["key"], 0.0)} for b in buckets
	]

	# Chart 2 & 8: Monthly Production vs Sales
	prod_rows = frappe.db.sql(
		"""
		SELECT DATE_FORMAT(COALESCE(actual_end_date, planned_start_date, creation), '%%Y-%%m') AS ym,
		       COALESCE(SUM(produced_qty), 0) AS qty
		FROM `tabWork Order`
		WHERE docstatus = 1
		GROUP BY ym
		""",
		as_dict=True,
	)
	prod_by_m = {r.ym: flt(r.qty) for r in prod_rows}

	sold_rows = frappe.db.sql(
		"""
		SELECT DATE_FORMAT(dn.posting_date, '%%Y-%%m') AS ym, COALESCE(SUM(dni.qty), 0) AS qty
		FROM `tabDelivery Note` dn
		JOIN `tabDelivery Note Item` dni ON dni.parent = dn.name
		JOIN `tabItem` i ON i.name = dni.item_code
		WHERE dn.docstatus = 1 AND i.item_group = 'Products'
		GROUP BY ym
		""",
		as_dict=True,
	)
	sold_by_m = {r.ym: flt(r.qty) for r in sold_rows}
	mfg_vs_sales = [
		{
			"label": b["label"],
			"manufactured": prod_by_m.get(b["key"], 0.0),
			"sold": sold_by_m.get(b["key"], 0.0),
		}
		for b in buckets
	]

	# Chart 3: Model-wise sales distribution (Pixtron DN)
	model_sales = frappe.db.sql(
		"""
		SELECT dni.item_code, dni.item_name, COALESCE(SUM(dni.qty), 0) AS qty, COALESCE(SUM(dni.base_net_amount), 0) AS amount
		FROM `tabDelivery Note` dn
		JOIN `tabDelivery Note Item` dni ON dni.parent = dn.name
		JOIN `tabItem` i ON i.name = dni.item_code
		WHERE dn.docstatus = 1 AND i.item_group = 'Products'
		GROUP BY dni.item_code, dni.item_name
		ORDER BY qty DESC
		LIMIT 8
		""",
		as_dict=True,
	)

	# Chart 4: Dealer-wise sales performance (Pixtron invoiced sales)
	dealer_sales = frappe.db.sql(
		"""
		SELECT si.customer AS dealer, COALESCE(SUM(si.base_grand_total), 0) AS revenue, COUNT(*) AS invoices
		FROM `tabSales Invoice` si
		JOIN `tabCustomer` c ON c.name = si.customer
		WHERE si.docstatus = 1 AND c.custom_is_dealer = 1
		GROUP BY si.customer
		ORDER BY revenue DESC
		LIMIT 8
		""",
		as_dict=True,
	)

	# Chart 5: Warranty status distribution
	warranty_dist = [
		{"label": "Active (>30d)", "value": max(active_warranties - expiring_30d, 0), "color": "green"},
		{"label": "Expiring (≤30d)", "value": expiring_30d, "color": "orange"},
		{"label": "Expired", "value": expired_warranties, "color": "red"},
		{"label": "Pending", "value": pending_warranties, "color": "grey"},
	]

	# Chart 6: Service request / Warranty Claim status distribution
	claim_rows = frappe.db.sql(
		"SELECT status, COUNT(*) AS cnt FROM `tabWarranty Claim` GROUP BY status", as_dict=True
	)
	mv_rows = frappe.db.sql(
		"SELECT completion_status AS status, COUNT(*) AS cnt FROM `tabMaintenance Visit` GROUP BY completion_status",
		as_dict=True,
	)
	service_status = [
		{"label": f"Claim: {r.status}", "value": r.cnt} for r in claim_rows
	] + [{"label": f"Visit: {r.status}", "value": r.cnt} for r in mv_rows]

	# Chart 7: Inventory distribution by item group
	inv_dist = frappe.db.sql(
		"""
		SELECT i.item_group, COALESCE(SUM(b.actual_qty), 0) AS qty, COALESCE(SUM(b.stock_value), 0) AS value
		FROM `tabBin` b
		JOIN `tabItem` i ON i.name = b.item_code
		GROUP BY i.item_group
		ORDER BY value DESC
		""",
		as_dict=True,
	)

	# --- ADDITIONAL LISTS ---
	recent_sales = frappe.get_all(
		"Sales Invoice",
		filters={"docstatus": 1},
		fields=["name", "customer", "posting_date", "base_grand_total", "outstanding_amount", "status"],
		order_by="posting_date desc, creation desc",
		limit=6,
	)
	recent_warranties = frappe.get_all(
		"Warranty register",
		fields=["name", "enter_your_name", "serial_no", "purchase_date", "customer_email_address"],
		order_by="creation desc",
		limit=6,
	)
	recent_dealer_tx = frappe.get_all(
		"Delivery Note",
		filters={"docstatus": 1},
		fields=["name", "customer", "posting_date", "base_grand_total", "status"],
		order_by="posting_date desc, creation desc",
		limit=6,
	)
	low_stock_alerts = frappe.db.sql(
		"""
		SELECT b.item_code, i.item_name, b.warehouse, b.actual_qty, i.item_group
		FROM `tabBin` b
		JOIN `tabItem` i ON i.name = b.item_code
		WHERE b.actual_qty <= 10 AND i.is_stock_item = 1 AND i.disabled = 0
		ORDER BY b.actual_qty ASC
		LIMIT 6
		""",
		as_dict=True,
	)
	expiring_warranty_list = frappe.get_all(
		"Serial No",
		filters={"warranty_expiry_date": ["between", [t, soon]]},
		fields=["name", "item_code", "custom_customer_email", "warranty_expiry_date"],
		order_by="warranty_expiry_date asc",
		limit=6,
	)
	recent_services = frappe.get_all(
		"Maintenance Visit",
		fields=["name", "customer", "mntc_date", "completion_status", "custom_does_it_need_any_replacement"],
		order_by="mntc_date desc, creation desc",
		limit=6,
	)

	# Frequently reported complaints from Warranty Claims
	complaint_texts = frappe.get_all("Warranty Claim", pluck="complaint", limit=100)
	words = Counter()
	for txt in complaint_texts:
		clean = _strip_html(txt).strip().lower()
		if clean:
			words[clean[:60]] += 1
	frequent_complaints = [{"issue": k, "count": v} for k, v in words.most_common(5)]

	# Pending approvals summary
	pending_approvals = [
		{"label": "Pending Installation Requests", "count": frappe.db.count("Installation Request", {"status": "Pending"}), "href": "/pixtron-portal/admin-installations?status=Pending"},
		{"label": "Open Warranty Claims", "count": open_claims, "href": "/pixtron-portal/admin-services"},
		{"label": "Pending Replacement Visits", "count": frappe.db.count("Maintenance Visit", {"custom_does_it_need_any_replacement": 1, "completion_status": "Partially Completed"}), "href": "/pixtron-portal/admin-services"},
		{"label": "Pending Dealer Warranties", "count": pending_warranties, "href": "/pixtron-portal/admin-warranty?status=Registration%20Pending"},
	]

	return {
		"filters": {
			"period": norm_period,
			"from_date": start_dt or "",
			"to_date": end_dt or "",
			"company": active_company or "",
			"warehouse": warehouse or "",
			"model": model or "",
		},
		"filter_options": filter_opts,
		"kpis": {
			"total_revenue": round(total_revenue, 2),
			"monthly_revenue": round(monthly_revenue, 2),
			"tvs_manufactured": int(tvs_manufactured),
			"tvs_sold_pixtron": int(tvs_sold_pixtron),
			"dealer_retail_sales": dealer_retail_count,
			"dealer_retail_revenue": round(dealer_retail_revenue, 2),
			"available_fg": int(fg_available),
			"total_customers": total_customers,
			"total_dealers": total_dealers,
			"active_warranties": active_warranties,
			"pending_installations": pending_installations,
			"open_warranty_claims": open_claims,
			"pending_service_requests": pending_services,
			"total_warranties": wr_total,
			"expiring_30d": expiring_30d,
			"expired_warranties": expired_warranties,
		},
		"charts": {
			"monthly_revenue": monthly_revenue_chart,
			"mfg_vs_sales": mfg_vs_sales,
			"model_sales": model_sales,
			"dealer_sales": dealer_sales,
			"warranty_dist": warranty_dist,
			"service_status": service_status,
			"inv_dist": inv_dist,
		},
		"recent_sales": recent_sales,
		"recent_warranties": recent_warranties,
		"recent_dealer_tx": recent_dealer_tx,
		"pending_approvals": pending_approvals,
		"low_stock_alerts": low_stock_alerts,
		"expiring_warranties": expiring_warranty_list,
		"recent_services": recent_services,
		"top_dealers": dealer_sales[:5],
		"frequent_complaints": frequent_complaints,
	}
