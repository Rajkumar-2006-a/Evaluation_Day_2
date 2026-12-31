"""Notification & Alert Center (/pixtron-portal/admin-notifications)."""

from __future__ import annotations

from pixtron.portal.admin.auth import get_notification_badge_count, require_admin_access
from pixtron.portal.admin.notifications import get_notifications_data

no_cache = 1


def get_context(context):
	admin_ctx = require_admin_access(redirect=True, redirect_to="/pixtron-portal/admin-notifications")
	context.title = "Notifications - Pixtron Admin"
	context.page_heading = "Notifications & Alert Center"
	context.active_nav = "admin_notifications"
	context.no_breadcrumbs = 1
	context.admin_ctx = admin_ctx
	context.notif_count = get_notification_badge_count(admin_ctx)
	context.n = get_notifications_data()
	return context
