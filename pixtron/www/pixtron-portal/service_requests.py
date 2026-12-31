"""Customer Service Requests page (/pixtron-portal/service-requests)."""

from __future__ import annotations

import frappe

from pixtron.portal.auth import require_customer_access
from pixtron.portal.customer import get_service_requests_page_data

no_cache = 1


def get_context(context):
	selected_serial = (frappe.form_dict.get("serial_no") or "").strip()
	portal_ctx = require_customer_access(
		redirect=True,
		redirect_to="/pixtron-portal/service-requests",
	)
	data = get_service_requests_page_data()

	valid_serials = {p["serial_no"] for p in data["products"]}
	if selected_serial and selected_serial not in valid_serials:
		selected_serial = ""
	if not selected_serial and data["products"]:
		selected_serial = data["products"][0]["serial_no"]

	context.title = "Service Requests - Pixtron"
	context.page_heading = "Service Requests"
	context.active_nav = "claims"
	context.portal = portal_ctx
	context.actions = data["actions"]
	context.products = data["products"]
	context.requests = data["requests"]
	context.default_address = data["default_address"]
	context.selected_serial = selected_serial
	return context
