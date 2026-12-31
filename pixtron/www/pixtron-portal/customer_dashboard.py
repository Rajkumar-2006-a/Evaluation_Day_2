"""Customer Dashboard page (/pixtron-portal/customer-dashboard)."""

from __future__ import annotations

from pixtron.portal.auth import require_customer_access
from pixtron.portal.customer import get_customer_dashboard_data

no_cache = 1


def get_context(context):
	portal_ctx = require_customer_access(redirect=True, redirect_to="/pixtron-portal/customer-dashboard")
	dashboard = get_customer_dashboard_data()

	context.title = "Customer Dashboard - Pixtron"
	context.page_heading = "Customer Dashboard"
	context.active_nav = "dashboard"
	context.no_breadcrumbs = 1
	context.portal = portal_ctx
	context.dashboard = dashboard
	context.actions = dashboard["actions"]
	return context
