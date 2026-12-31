"""Dealer Management page (/pixtron-portal/admin-dealers)."""

from __future__ import annotations

import frappe

from pixtron.portal.admin.auth import get_notification_badge_count, require_admin_access
from pixtron.portal.admin.dealers import get_dealers_data

no_cache = 1


def get_context(context):
	admin_ctx = require_admin_access(redirect=True, redirect_to="/pixtron-portal/admin-dealers")
	context.title = "Dealers - Pixtron Admin"
	context.page_heading = "Dealer Management"
	context.active_nav = "admin_dealers"
	context.no_breadcrumbs = 1
	context.admin_ctx = admin_ctx
	context.notif_count = get_notification_badge_count(admin_ctx)
	context.dl = get_dealers_data(search=frappe.form_dict.get("search") or "")
	return context
