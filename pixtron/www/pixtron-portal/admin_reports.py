"""Reports & Exports hub (/pixtron-portal/admin-reports)."""

from __future__ import annotations

from pixtron.portal.admin.auth import get_notification_badge_count, require_admin_access
from pixtron.portal.admin.reports import get_reports_catalog

no_cache = 1


def get_context(context):
	admin_ctx = require_admin_access(redirect=True, redirect_to="/pixtron-portal/admin-reports")
	context.title = "Reports - Pixtron Admin"
	context.page_heading = "Reports & Exports"
	context.active_nav = "admin_reports"
	context.no_breadcrumbs = 1
	context.admin_ctx = admin_ctx
	context.notif_count = get_notification_badge_count(admin_ctx)
	context.rep = get_reports_catalog()
	return context
