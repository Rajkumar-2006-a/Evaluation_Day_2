"""Dealer Warranty Registration page (/pixtron-portal/dealer-warranty)."""

from __future__ import annotations

import frappe

from pixtron.portal.auth import require_dealer_access
from pixtron.portal.dealer import get_dealer_sales_history_data, get_pending_warranties_data

no_cache = 1


def get_context(context):
	portal_ctx = require_dealer_access(redirect=True, redirect_to="/pixtron-portal/dealer-warranty")
	pending = get_pending_warranties_data()
	all_sales = get_dealer_sales_history_data(page=1, page_size=50)
	registered = [r for r in all_sales["items"] if r["warranty_reg_id"]]
	preselect = (frappe.form_dict.get("serial_no") or "").strip()

	context.title = "Warranty Registration - Pixtron Dealer Portal"
	context.page_heading = "Warranty Registration"
	context.active_nav = "dealer_warranty"
	context.portal_mode = "dealer"
	context.no_breadcrumbs = 1
	context.portal = portal_ctx
	context.pending = pending
	context.registered = registered
	context.preselect_serial = preselect if any(r["serial_no"] == preselect for r in pending) else ""
	return context
