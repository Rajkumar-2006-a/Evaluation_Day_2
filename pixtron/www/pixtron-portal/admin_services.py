"""Service & Maintenance Management page (/pixtron-portal/admin-services)."""

from __future__ import annotations

from pixtron.portal.admin.auth import get_notification_badge_count, require_admin_access
from pixtron.portal.admin.services import get_services_data

no_cache = 1


def get_context(context):
	admin_ctx = require_admin_access(redirect=True, redirect_to="/pixtron-portal/admin-services")
	context.title = "Service Management - Pixtron Admin"
	context.page_heading = "Service & Maintenance Management"
	context.active_nav = "admin_services"
	context.no_breadcrumbs = 1
	context.admin_ctx = admin_ctx
	context.notif_count = get_notification_badge_count(admin_ctx)
	context.sv = get_services_data()
	return context
