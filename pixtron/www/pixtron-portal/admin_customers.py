"""Customer Management page (/pixtron-portal/admin-customers)."""

from __future__ import annotations

import frappe

from pixtron.portal.admin.auth import get_notification_badge_count, require_admin_access
from pixtron.portal.admin.customers import get_customers_data

no_cache = 1


def get_context(context):
	admin_ctx = require_admin_access(redirect=True, redirect_to="/pixtron-portal/admin-customers")
	context.title = "Customers - Pixtron Admin"
	context.page_heading = "Customer Management"
	context.active_nav = "admin_customers"
	context.no_breadcrumbs = 1
	context.admin_ctx = admin_ctx
	context.notif_count = get_notification_badge_count(admin_ctx)
	context.c = get_customers_data(
		search=frappe.form_dict.get("search") or "",
		page=int(frappe.form_dict.get("page") or 1),
	)
	return context
