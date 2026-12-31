"""My Products page (/pixtron-portal/my-products)."""

from __future__ import annotations

import frappe

from pixtron.portal.auth import require_customer_access
from pixtron.portal.customer import get_my_products_data

no_cache = 1


def get_context(context):
	portal_ctx = require_customer_access(redirect=True, redirect_to="/pixtron-portal/my-products")
	search = frappe.form_dict.get("search", "")
	warranty_status = frappe.form_dict.get("warranty_status", "")
	sort_by = frappe.form_dict.get("sort_by", "warranty_expiry_asc")
	page = frappe.form_dict.get("page", 1)

	result = get_my_products_data(
		search=search,
		warranty_status=warranty_status,
		sort_by=sort_by,
		page=page,
		page_size=12,
	)

	context.title = "My Products - Pixtron"
	context.page_heading = "My Products"
	context.active_nav = "products"
	context.no_breadcrumbs = 1
	context.portal = portal_ctx
	context.products = result
	context.actions = result["actions"]
	context.filters = {
		"search": search,
		"warranty_status": warranty_status,
		"sort_by": sort_by,
	}
	return context
