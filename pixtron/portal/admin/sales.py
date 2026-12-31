"""Sales & revenue analytics backend (strictly separates Pixtron vs Dealer retail revenue)."""

from __future__ import annotations

from typing import Any

import frappe
from frappe.utils import flt

from pixtron.portal.admin.auth import (
	build_monthly_buckets,
	require_admin_access,
	resolve_company_filter,
	resolve_date_range,
)


def get_sales_data(
	period: str = "all",
	from_date: str | None = None,
	to_date: str | None = None,
	company: str | None = None,
) -> dict[str, Any]:
	ctx = require_admin_access()
	active_company = resolve_company_filter(company, ctx)
	start_dt, end_dt, norm_period = resolve_date_range(period, from_date, to_date)

	where = ["si.docstatus = 1"]
	params: list[Any] = []
	if active_company:
		where.append("si.company = %s")
		params.append(active_company)
	if start_dt:
		where.append("si.posting_date >= %s")
		params.append(start_dt)
	if end_dt:
		where.append("si.posting_date <= %s")
		params.append(end_dt)
	w_sql = " AND ".join(where)

	# 1. Pixtron to Dealer vs Direct Customer (NEVER adds dealer retail revenue)
	split_rows = frappe.db.sql(
		f"""
		SELECT c.custom_is_dealer AS is_dealer,
		       COUNT(DISTINCT si.name) AS invoices,
		       COALESCE(SUM(CASE WHEN si.is_return = 0 THEN si.base_grand_total ELSE 0 END), 0) AS gross_sales,
		       COALESCE(SUM(CASE WHEN si.is_return = 1 THEN ABS(si.base_grand_total) ELSE 0 END), 0) AS returns_amt,
		       COALESCE(SUM(si.base_grand_total), 0) AS net_grand_total,
		       COALESCE(SUM(si.base_net_total), 0) AS net_ex_tax,
		       COALESCE(SUM(si.outstanding_amount), 0) AS outstanding
		FROM `tabSales Invoice` si
		JOIN `tabCustomer` c ON c.name = si.customer
		WHERE {w_sql}
		GROUP BY c.custom_is_dealer
		""",
		tuple(params),
		as_dict=True,
	)
	dealer_sales_row = next((r for r in split_rows if r.is_dealer), {})
	direct_sales_row = next((r for r in split_rows if not r.is_dealer), {})

	pixtron_to_dealer_rev = flt(dealer_sales_row.get("net_grand_total"))
	pixtron_direct_rev = flt(direct_sales_row.get("net_grand_total"))
	total_company_rev = pixtron_to_dealer_rev + pixtron_direct_rev
	total_returns = flt(dealer_sales_row.get("returns_amt")) + flt(direct_sales_row.get("returns_amt"))
	total_outstanding = flt(dealer_sales_row.get("outstanding")) + flt(direct_sales_row.get("outstanding"))

	# Payments received
	pe_where = ["docstatus = 1", "payment_type = 'Receive'"]
	pe_params: list[Any] = []
	if active_company:
		pe_where.append("company = %s")
		pe_params.append(active_company)
	if start_dt:
		pe_where.append("posting_date >= %s")
		pe_params.append(start_dt)
	if end_dt:
		pe_where.append("posting_date <= %s")
		pe_params.append(end_dt)
	payments_received = flt(
		frappe.db.sql(
			f"SELECT COALESCE(SUM(base_paid_amount), 0) FROM `tabPayment Entry` WHERE {' AND '.join(pe_where)}",
			tuple(pe_params),
		)[0][0]
	)

	# 3. Dealer to End Customer Retail Sales (SEPARATE reporting bucket!)
	retail_count = 0
	retail_revenue = 0.0
	if frappe.db.exists("DocType", "Dealer Sales Registration"):
		r_where = ["docstatus = 1"]
		r_params: list[Any] = []
		if start_dt:
			r_where.append("purchase_date >= %s")
			r_params.append(start_dt)
		if end_dt:
			r_where.append("purchase_date <= %s")
			r_params.append(end_dt)
		r_row = frappe.db.sql(
			f"SELECT COUNT(*) AS cnt, COALESCE(SUM(selling_price), 0) AS rev FROM `tabDealer Sales Registration` WHERE {' AND '.join(r_where)}",
			tuple(r_params),
			as_dict=True,
		)[0]
		retail_count = int(r_row.cnt or 0)
		retail_revenue = flt(r_row.rev)

	# Approximate gross profit from Sales Invoice Items vs Item valuation rate (disclosed as estimate)
	cogs = flt(
		frappe.db.sql(
			f"""
			SELECT COALESCE(SUM(sii.qty * COALESCE(
				(SELECT b.valuation_rate FROM `tabBin` b WHERE b.item_code = sii.item_code AND b.valuation_rate > 0 LIMIT 1),
				i.valuation_rate, 0
			)), 0)
			FROM `tabSales Invoice` si
			JOIN `tabSales Invoice Item` sii ON sii.parent = si.name
			JOIN `tabItem` i ON i.name = sii.item_code
			WHERE {w_sql}
			""",
			tuple(params),
		)[0][0]
	)
	net_ex_tax = flt(dealer_sales_row.get("net_ex_tax")) + flt(direct_sales_row.get("net_ex_tax"))
	gross_profit = net_ex_tax - cogs if cogs > 0 else None

	# Best-selling models (Pixtron invoices)
	model_sales = frappe.db.sql(
		f"""
		SELECT sii.item_code, sii.item_name, COALESCE(SUM(sii.qty), 0) AS qty,
		       COALESCE(SUM(sii.base_net_amount), 0) AS revenue
		FROM `tabSales Invoice` si
		JOIN `tabSales Invoice Item` sii ON sii.parent = si.name
		WHERE {w_sql}
		GROUP BY sii.item_code, sii.item_name
		ORDER BY revenue DESC
		LIMIT 10
		""",
		tuple(params),
		as_dict=True,
	)

	# Dealer-wise sales
	dealer_sales = frappe.db.sql(
		f"""
		SELECT si.customer, COUNT(*) AS invoices,
		       COALESCE(SUM(si.base_grand_total), 0) AS revenue,
		       COALESCE(SUM(si.outstanding_amount), 0) AS outstanding
		FROM `tabSales Invoice` si
		JOIN `tabCustomer` c ON c.name = si.customer
		WHERE {w_sql} AND c.custom_is_dealer = 1
		GROUP BY si.customer
		ORDER BY revenue DESC
		""",
		tuple(params),
		as_dict=True,
	)

	# Territory / region-wise sales
	region_sales = frappe.db.sql(
		f"""
		SELECT COALESCE(c.territory, 'Unspecified') AS region,
		       COALESCE(SUM(si.base_grand_total), 0) AS revenue,
		       COUNT(*) AS invoices
		FROM `tabSales Invoice` si
		JOIN `tabCustomer` c ON c.name = si.customer
		WHERE {w_sql}
		GROUP BY region
		ORDER BY revenue DESC
		""",
		tuple(params),
		as_dict=True,
	)

	# Monthly trend
	buckets = build_monthly_buckets(6)
	m_rows = frappe.db.sql(
		"""
		SELECT DATE_FORMAT(posting_date, '%%Y-%%m') AS ym, COALESCE(SUM(base_grand_total), 0) AS rev
		FROM `tabSales Invoice` WHERE docstatus = 1 GROUP BY ym
		""",
		as_dict=True,
	)
	m_map = {r.ym: flt(r.rev) for r in m_rows}
	monthly_trend = [{"label": b["label"], "value": m_map.get(b["key"], 0.0)} for b in buckets]

	# Recent documents
	invoices = frappe.get_all(
		"Sales Invoice",
		filters={"docstatus": 1},
		fields=["name", "customer", "posting_date", "base_grand_total", "outstanding_amount", "status", "is_return"],
		order_by="posting_date desc, creation desc",
		limit=20,
	)
	sales_orders = frappe.get_all(
		"Sales Order",
		filters={"docstatus": 1},
		fields=["name", "customer", "transaction_date", "base_grand_total", "status"],
		order_by="transaction_date desc",
		limit=15,
	)
	delivery_notes = frappe.get_all(
		"Delivery Note",
		filters={"docstatus": 1},
		fields=["name", "customer", "posting_date", "base_grand_total", "status", "is_return"],
		order_by="posting_date desc",
		limit=15,
	)

	return {
		"summary": {
			"total_company_revenue": round(total_company_rev, 2),
			"pixtron_to_dealer_revenue": round(pixtron_to_dealer_rev, 2),
			"pixtron_to_dealer_invoices": int(dealer_sales_row.get("invoices") or 0),
			"pixtron_direct_revenue": round(pixtron_direct_rev, 2),
			"pixtron_direct_invoices": int(direct_sales_row.get("invoices") or 0),
			"dealer_retail_count": retail_count,
			"dealer_retail_revenue": round(retail_revenue, 2),
			"payments_received": round(payments_received, 2),
			"outstanding": round(total_outstanding, 2),
			"returns_amount": round(total_returns, 2),
			"gross_profit_estimate": round(gross_profit, 2) if gross_profit is not None else None,
			"sales_orders_count": frappe.db.count("Sales Order", {"docstatus": 1}),
			"delivery_notes_count": frappe.db.count("Delivery Note", {"docstatus": 1}),
			"sales_invoices_count": frappe.db.count("Sales Invoice", {"docstatus": 1}),
		},
		"model_sales": model_sales,
		"dealer_sales": dealer_sales,
		"region_sales": region_sales,
		"monthly_trend": monthly_trend,
		"invoices": invoices,
		"sales_orders": sales_orders,
		"delivery_notes": delivery_notes,
		"filters": {"period": norm_period, "from_date": start_dt or "", "to_date": end_dt or ""},
	}
