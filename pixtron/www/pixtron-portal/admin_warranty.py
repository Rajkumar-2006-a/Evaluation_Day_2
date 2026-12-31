"""Warranty Management page (/pixtron-portal/admin-warranty)."""

from __future__ import annotations

import frappe

from pixtron.portal.admin.auth import get_notification_badge_count, require_admin_access
from pixtron.portal.admin.warranty import get_warranty_data

no_cache = 1


def get_context(context):
	admin_ctx = require_admin_access(redirect=True, redirect_to="/pixtron-portal/admin-warranty")
	context.title = "Warranty Management - Pixtron Admin"
	context.page_heading = "Warranty Management"
	context.active_nav = "admin_warranty"
	context.no_breadcrumbs = 1
	context.admin_ctx = admin_ctx
	context.notif_count = get_notification_badge_count(admin_ctx)
	context.w = get_warranty_data(
		search=frappe.form_dict.get("search") or "",
		status=frappe.form_dict.get("status") or "",
		dealer=frappe.form_dict.get("dealer") or "",
	)
	return context
