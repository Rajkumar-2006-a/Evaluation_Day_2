"""Admin Dashboard page (/pixtron-portal/admin-dashboard)."""

from __future__ import annotations

import frappe

from pixtron.portal.admin.auth import get_notification_badge_count, require_admin_access
from pixtron.portal.admin.dashboard import get_dashboard_data

no_cache = 1


def get_context(context):
	admin_ctx = require_admin_access(redirect=True, redirect_to="/pixtron-portal/admin-dashboard")
	data = get_dashboard_data(
		period=frappe.form_dict.get("period") or "all",
		from_date=frappe.form_dict.get("from_date"),
		to_date=frappe.form_dict.get("to_date"),
		company=frappe.form_dict.get("company"),
		warehouse=frappe.form_dict.get("warehouse"),
		model=frappe.form_dict.get("model"),
	)
	context.title = "Admin Dashboard - Pixtron"
	context.page_heading = "Executive Dashboard"
	context.active_nav = "admin_dashboard"
	context.no_breadcrumbs = 1
	context.admin_ctx = admin_ctx
	context.notif_count = get_notification_badge_count(admin_ctx)
	context.d = data
	return context
