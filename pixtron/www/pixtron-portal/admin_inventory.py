"""Inventory Management page (/pixtron-portal/admin-inventory)."""

from __future__ import annotations

import frappe

from pixtron.portal.admin.auth import get_notification_badge_count, require_admin_access
from pixtron.portal.admin.inventory import get_inventory_data

no_cache = 1


def get_context(context):
	admin_ctx = require_admin_access(redirect=True, redirect_to="/pixtron-portal/admin-inventory")
	data = get_inventory_data(
		search=frappe.form_dict.get("search") or "",
		warehouse=frappe.form_dict.get("warehouse") or "",
		item_group=frappe.form_dict.get("item_group") or "",
	)
	context.title = "Inventory - Pixtron Admin"
	context.page_heading = "Inventory Management"
	context.active_nav = "admin_inventory"
	context.no_breadcrumbs = 1
	context.admin_ctx = admin_ctx
	context.notif_count = get_notification_badge_count(admin_ctx)
	context.inv = data
	return context
