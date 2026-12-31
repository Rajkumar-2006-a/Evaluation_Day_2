"""Installation Management page (/pixtron-portal/admin-installations)."""

from __future__ import annotations

import frappe

from pixtron.portal.admin.auth import get_notification_badge_count, require_admin_access
from pixtron.portal.admin.installations import get_installations_data

no_cache = 1


def get_context(context):
	admin_ctx = require_admin_access(redirect=True, redirect_to="/pixtron-portal/admin-installations")
	context.title = "Installations - Pixtron Admin"
	context.page_heading = "Installation Management"
	context.active_nav = "admin_installations"
	context.no_breadcrumbs = 1
	context.admin_ctx = admin_ctx
	context.notif_count = get_notification_badge_count(admin_ctx)
	context.inst = get_installations_data(
		status=frappe.form_dict.get("status") or "",
		search=frappe.form_dict.get("search") or "",
	)
	return context
