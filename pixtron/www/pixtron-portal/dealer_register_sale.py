"""Register New Sale page (/pixtron-portal/dealer-register-sale)."""

from __future__ import annotations

import frappe
from frappe.utils import today

from pixtron.portal.auth import require_dealer_access
from pixtron.portal.dealer import get_available_serial_numbers_data

no_cache = 1


def get_context(context):
	portal_ctx = require_dealer_access(redirect=True, redirect_to="/pixtron-portal/dealer-register-sale")
	available = get_available_serial_numbers_data()
	preselect = (frappe.form_dict.get("serial_no") or "").strip()

	context.title = "Register New Sale - Pixtron Dealer Portal"
	context.page_heading = "Register New Sale"
	context.active_nav = "dealer_register_sale"
	context.portal_mode = "dealer"
	context.no_breadcrumbs = 1
	context.portal = portal_ctx
	context.available_serials = available
	context.preselect_serial = preselect if any(r["serial_no"] == preselect for r in available) else ""
	context.today_date = today()
	return context
