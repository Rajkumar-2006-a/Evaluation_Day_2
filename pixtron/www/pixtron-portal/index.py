"""Router landing page for /pixtron-portal."""

from __future__ import annotations

import frappe

from pixtron.portal.admin.auth import ADMIN_DASHBOARD_ROUTE, is_admin_user
from pixtron.portal.auth import get_portal_user_context, require_authenticated_user

no_cache = 1


def get_context(context):
	require_authenticated_user(redirect=True, redirect_to="/pixtron-portal")
	portal_ctx = get_portal_user_context()
	admin_flag = is_admin_user()

	context.title = "Pixtron Portal"
	context.no_breadcrumbs = 1
	context.portal = portal_ctx
	context.is_admin = admin_flag

	# Direct routing when landing on /pixtron-portal without ?choose=1
	if not frappe.form_dict.get("choose"):
		if admin_flag:
			frappe.local.flags.redirect_location = ADMIN_DASHBOARD_ROUTE
			raise frappe.Redirect
		if portal_ctx["user_type"] == "dealer":
			frappe.local.flags.redirect_location = portal_ctx["default_route"]
			raise frappe.Redirect
		if portal_ctx["user_type"] == "customer":
			frappe.local.flags.redirect_location = portal_ctx["default_route"]
			raise frappe.Redirect

	return context
