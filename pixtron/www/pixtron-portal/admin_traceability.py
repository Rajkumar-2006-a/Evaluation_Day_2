"""Product Traceability page (/pixtron-portal/admin-traceability)."""

from __future__ import annotations

import frappe

from pixtron.portal.admin.auth import get_notification_badge_count, require_admin_access
from pixtron.portal.admin.traceability import get_traceability_data

no_cache = 1


def get_context(context):
	admin_ctx = require_admin_access(redirect=True, redirect_to="/pixtron-portal/admin-traceability")
	serial_no = frappe.form_dict.get("serial_no") or ""
	context.title = "Product Traceability - Pixtron Admin"
	context.page_heading = "Serial Number & Product Traceability"
	context.active_nav = "admin_traceability"
	context.no_breadcrumbs = 1
	context.admin_ctx = admin_ctx
	context.notif_count = get_notification_badge_count(admin_ctx)
	context.t = get_traceability_data(serial_no)
	return context
