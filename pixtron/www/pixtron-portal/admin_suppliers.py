"""Supplier & Component Analytics page (/pixtron-portal/admin-suppliers)."""

from __future__ import annotations

from pixtron.portal.admin.auth import get_notification_badge_count, require_admin_access
from pixtron.portal.admin.suppliers import get_suppliers_data

no_cache = 1


def get_context(context):
	admin_ctx = require_admin_access(redirect=True, redirect_to="/pixtron-portal/admin-suppliers")
	context.title = "Suppliers - Pixtron Admin"
	context.page_heading = "Supplier & Component Analytics"
	context.active_nav = "admin_suppliers"
	context.no_breadcrumbs = 1
	context.admin_ctx = admin_ctx
	context.notif_count = get_notification_badge_count(admin_ctx)
	context.sp = get_suppliers_data()
	return context
