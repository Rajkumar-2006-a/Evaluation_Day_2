"""Dealer Inventory page (/pixtron-portal/dealer-inventory)."""

from __future__ import annotations

import frappe

from pixtron.portal.auth import require_dealer_access
from pixtron.portal.dealer import get_dealer_inventory_data

no_cache = 1


def get_context(context):
	portal_ctx = require_dealer_access(redirect=True, redirect_to="/pixtron-portal/dealer-inventory")

	search = frappe.form_dict.get("search") or ""
	item_code = frappe.form_dict.get("item_code") or ""
	status = frappe.form_dict.get("status") or ""
	from_date = frappe.form_dict.get("from_date") or ""
	to_date = frappe.form_dict.get("to_date") or ""
	sort_by = frappe.form_dict.get("sort_by") or "received_desc"
	page = frappe.form_dict.get("page") or 1

	inventory = get_dealer_inventory_data(
		search=search,
		item_code=item_code,
		status=status,
		from_date=from_date,
		to_date=to_date,
		sort_by=sort_by,
		page=page,
		page_size=20,
	)

	context.title = "My Inventory - Pixtron Dealer Portal"
	context.page_heading = "My Inventory"
	context.active_nav = "dealer_inventory"
	context.portal_mode = "dealer"
	context.no_breadcrumbs = 1
	context.portal = portal_ctx
	context.inventory = inventory
	context.filters = {
		"search": search,
		"item_code": item_code,
		"status": status,
		"from_date": from_date,
		"to_date": to_date,
		"sort_by": sort_by,
	}
	return context
