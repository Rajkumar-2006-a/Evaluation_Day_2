"""Dealer Sales History page (/pixtron-portal/dealer-sales-history)."""

from __future__ import annotations

import frappe

from pixtron.portal.auth import require_dealer_access
from pixtron.portal.dealer import get_dealer_sales_history_data

no_cache = 1


def get_context(context):
	portal_ctx = require_dealer_access(redirect=True, redirect_to="/pixtron-portal/dealer-sales-history")

	search = frappe.form_dict.get("search") or ""
	item_code = frappe.form_dict.get("item_code") or ""
	warranty_status = frappe.form_dict.get("warranty_status") or ""
	from_date = frappe.form_dict.get("from_date") or ""
	to_date = frappe.form_dict.get("to_date") or ""
	page = frappe.form_dict.get("page") or 1

	sales = get_dealer_sales_history_data(
		search=search,
		item_code=item_code,
		warranty_status=warranty_status,
		from_date=from_date,
		to_date=to_date,
		page=page,
		page_size=20,
	)

	context.title = "Sales History - Pixtron Dealer Portal"
	context.page_heading = "Sales History"
	context.active_nav = "dealer_sales_history"
	context.portal_mode = "dealer"
	context.no_breadcrumbs = 1
	context.portal = portal_ctx
	context.sales = sales
	context.filters = {
		"search": search,
		"item_code": item_code,
		"warranty_status": warranty_status,
		"from_date": from_date,
		"to_date": to_date,
	}
	return context
