"""Manufacturing Management page (/pixtron-portal/admin-manufacturing)."""

from __future__ import annotations

from pixtron.portal.admin.auth import get_notification_badge_count, require_admin_access
from pixtron.portal.admin.manufacturing import get_manufacturing_data

no_cache = 1


def get_context(context):
	admin_ctx = require_admin_access(redirect=True, redirect_to="/pixtron-portal/admin-manufacturing")
	context.title = "Manufacturing - Pixtron Admin"
	context.page_heading = "Manufacturing Management"
	context.active_nav = "admin_manufacturing"
	context.no_breadcrumbs = 1
	context.admin_ctx = admin_ctx
	context.notif_count = get_notification_badge_count(admin_ctx)
	context.m = get_manufacturing_data()
	return context
