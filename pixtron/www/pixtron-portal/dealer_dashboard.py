"""Dealer Dashboard page (/pixtron-portal/dealer-dashboard)."""

from __future__ import annotations

from pixtron.portal.auth import require_dealer_access
from pixtron.portal.dealer import get_dealer_dashboard_data

no_cache = 1


def get_context(context):
	portal_ctx = require_dealer_access(redirect=True, redirect_to="/pixtron-portal/dealer-dashboard")
	dashboard = get_dealer_dashboard_data()

	context.title = "Dealer Dashboard - Pixtron"
	context.page_heading = "Dealer Dashboard"
	context.active_nav = "dealer_dashboard"
	context.portal_mode = "dealer"
	context.no_breadcrumbs = 1
	context.portal = portal_ctx
	context.dashboard = dashboard
	return context
