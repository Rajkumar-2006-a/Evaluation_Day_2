"""Reproducible portal role and home-page configuration for Pixtron."""

from __future__ import annotations

import frappe

from pixtron.portal.auth import CUSTOMER_ROLE, DEALER_ROLE, PORTAL_BASE_ROUTE

ADMIN_ROLE = "Pixtron Admin"
ADMIN_DASHBOARD_ROUTE = "/pixtron-portal/admin-dashboard"


def ensure_portal_configuration() -> None:
	"""Ensure portal roles and home pages exist consistently across sites.

	Never grants Pixtron Admin or Pixtron Dealer to existing customer users.
	"""
	if not frappe.db.exists("Role", DEALER_ROLE):
		frappe.get_doc(
			{
				"doctype": "Role",
				"role_name": DEALER_ROLE,
				"desk_access": 0,
				"home_page": PORTAL_BASE_ROUTE,
			}
		).insert(ignore_permissions=True)
	else:
		frappe.db.set_value("Role", DEALER_ROLE, "home_page", PORTAL_BASE_ROUTE, update_modified=False)

	if not frappe.db.exists("Role", ADMIN_ROLE):
		frappe.get_doc(
			{
				"doctype": "Role",
				"role_name": ADMIN_ROLE,
				"desk_access": 1,
				"home_page": ADMIN_DASHBOARD_ROUTE,
			}
		).insert(ignore_permissions=True)
	else:
		frappe.db.set_value(
			"Role",
			ADMIN_ROLE,
			{"desk_access": 1, "home_page": ADMIN_DASHBOARD_ROUTE},
			update_modified=False,
		)

	if frappe.db.exists("Role", CUSTOMER_ROLE):
		frappe.db.set_value("Role", CUSTOMER_ROLE, "home_page", PORTAL_BASE_ROUTE, update_modified=False)
