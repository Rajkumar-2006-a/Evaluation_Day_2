"""Sales & Revenue Analytics page (/pixtron-portal/admin-sales)."""

from __future__ import annotations

import frappe

from pixtron.portal.admin.auth import get_notification_badge_count, require_admin_access
from pixtron.portal.admin.sales import get_sales_data

no_cache = 1


def get_context(context):
	admin_ctx = require_admin_access(redirect=True, redirect_to="/pixtron-portal/admin-sales")
	context.title = "Sales & Revenue - Pixtron Admin"
	context.page_heading = "Sales & Revenue Analytics"
	context.active_nav = "admin_sales"
	context.no_breadcrumbs = 1
	context.admin_ctx = admin_ctx
	context.notif_count = get_notification_badge_count(admin_ctx)
	context.s = get_sales_data(
		period=frappe.form_dict.get("period") or "all",
		from_date=frappe.form_dict.get("from_date"),
		to_date=frappe.form_dict.get("to_date"),
	)
	return context
