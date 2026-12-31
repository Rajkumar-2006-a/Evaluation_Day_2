"""Warranty Tracking page (/pixtron-portal/warranty-tracking)."""

from __future__ import annotations

import frappe

from pixtron.portal.auth import require_customer_access
from pixtron.portal.customer import get_customer_warranties_data

no_cache = 1


def get_context(context):
	portal_ctx = require_customer_access(redirect=True, redirect_to="/pixtron-portal/warranty-tracking")
	search = frappe.form_dict.get("search", "")
	warranty_status = frappe.form_dict.get("warranty_status", "")
	page = frappe.form_dict.get("page", 1)

	warranties = get_customer_warranties_data(
		search=search,
		warranty_status=warranty_status,
		page=page,
		page_size=20,
	)

	context.title = "Warranty Tracking - Pixtron"
	context.page_heading = "Warranty Tracking"
	context.active_nav = "warranty"
	context.no_breadcrumbs = 1
	context.portal = portal_ctx
	context.warranties = warranties
	context.actions = warranties["actions"]
	context.filters = {
		"search": search,
		"warranty_status": warranty_status,
	}
	return context
