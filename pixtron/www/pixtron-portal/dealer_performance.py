"""Dealer Performance page (/pixtron-portal/dealer-performance)."""

from __future__ import annotations

from pixtron.portal.auth import require_dealer_access
from pixtron.portal.dealer import get_dealer_performance_data

no_cache = 1


def get_context(context):
	portal_ctx = require_dealer_access(redirect=True, redirect_to="/pixtron-portal/dealer-performance")
	perf = get_dealer_performance_data()

	context.title = "Dealer Performance - Pixtron Dealer Portal"
	context.page_heading = "Dealer Performance"
	context.active_nav = "dealer_performance"
	context.portal_mode = "dealer"
	context.no_breadcrumbs = 1
	context.portal = portal_ctx
	context.perf = perf
	return context
