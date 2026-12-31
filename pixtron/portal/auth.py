"""Server-side authentication, identity resolution, and ownership guards for the Pixtron Portal.

All identity and authorization checks strictly derive from ``frappe.session.user``.
Email addresses or customer names passed from the browser are never trusted for access control.
"""

from __future__ import annotations

from urllib.parse import quote

import frappe
from frappe import _
from frappe.query_builder.functions import Lower, Trim

CUSTOMER_ROLE = "End Customer"
DEALER_ROLE = "Pixtron Dealer"
PORTAL_BASE_ROUTE = "/pixtron-portal"
CUSTOMER_DASHBOARD_ROUTE = "/pixtron-portal/customer-dashboard"
DEALER_DASHBOARD_ROUTE = "/pixtron-portal/dealer-dashboard"


def normalize_email(value: str | None) -> str:
	"""Return a stripped, lower-cased email string for exact comparisons."""
	return (value or "").strip().lower()


def _resolve_session_user(user: str | None = None) -> str:
	"""Resolve user strictly from the active session unless called internally by server code."""
	if user is None:
		return frappe.session.user
	return user


def is_guest(user: str | None = None) -> bool:
	"""Return True if the user is unauthenticated Guest."""
	return _resolve_session_user(user) == "Guest"


def is_system_manager(user: str | None = None) -> bool:
	"""Return True if the user holds the System Manager role."""
	resolved = _resolve_session_user(user)
	if resolved == "Guest":
		return False
	if resolved == "Administrator":
		return True
	return "System Manager" in frappe.get_roles(resolved)


def require_authenticated_user(redirect: bool = False, redirect_to: str = PORTAL_BASE_ROUTE) -> str:
	"""Ensure the caller is logged in. Raises PermissionError or sets redirect flag for Guests."""
	user = frappe.session.user
	if user == "Guest":
		if redirect:
			frappe.local.flags.redirect_location = f"/login?redirect-to={quote(redirect_to, safe='')}"
			raise frappe.Redirect
		frappe.throw(_("Please log in to access the Pixtron Portal."), frappe.PermissionError)
	return user


def get_dealer_customers(user: str | None = None) -> list[str]:
	"""Return all Customer names flagged ``custom_is_dealer = 1`` linked to the user's email.

	Mapping priority:
	1. Primary: ``Customer.email_id`` (exact case-insensitive trimmed match).
	2. Fallback: ``Contact`` linked to ``Customer`` via ``Dynamic Link`` matching
	   ``Contact.user``, ``Contact.email_id``, or child table ``Contact Email``.
	"""
	resolved = _resolve_session_user(user)
	email = normalize_email(resolved)
	if not email or resolved == "Guest":
		return []

	Customer = frappe.qb.DocType("Customer")

	# 1. Primary mapping: Customer.email_id
	primary_rows = (
		frappe.qb.from_(Customer)
		.select(Customer.name)
		.where(Customer.custom_is_dealer == 1)
		.where(Customer.disabled == 0)
		.where(Lower(Trim(Customer.email_id)) == email)
		.run(pluck=True)
	)

	matched: list[str] = list(dict.fromkeys(primary_rows or []))

	# 2. Fallback mapping: Contacts linked to dealer Customers
	if not matched:
		matched = _get_dealer_customers_via_contact(email)

	return matched


def _get_dealer_customers_via_contact(email: str) -> list[str]:
	"""Find dealer Customers linked via Contact (user, email_id, or Contact Email)."""
	Customer = frappe.qb.DocType("Customer")
	DynamicLink = frappe.qb.DocType("Dynamic Link")
	Contact = frappe.qb.DocType("Contact")
	ContactEmail = frappe.qb.DocType("Contact Email")

	# Match Contact.user or Contact.email_id
	contact_rows = (
		frappe.qb.from_(Customer)
		.join(DynamicLink)
		.on(
			(DynamicLink.link_doctype == "Customer")
			& (DynamicLink.link_name == Customer.name)
			& (DynamicLink.parenttype == "Contact")
		)
		.join(Contact)
		.on(Contact.name == DynamicLink.parent)
		.select(Customer.name)
		.where(Customer.custom_is_dealer == 1)
		.where(Customer.disabled == 0)
		.where((Lower(Trim(Contact.user)) == email) | (Lower(Trim(Contact.email_id)) == email))
		.distinct()
		.run(pluck=True)
	)

	# Match Contact Email child rows
	child_rows = (
		frappe.qb.from_(Customer)
		.join(DynamicLink)
		.on(
			(DynamicLink.link_doctype == "Customer")
			& (DynamicLink.link_name == Customer.name)
			& (DynamicLink.parenttype == "Contact")
		)
		.join(ContactEmail)
		.on(ContactEmail.parent == DynamicLink.parent)
		.select(Customer.name)
		.where(Customer.custom_is_dealer == 1)
		.where(Customer.disabled == 0)
		.where(Lower(Trim(ContactEmail.email_id)) == email)
		.distinct()
		.run(pluck=True)
	)

	return list(dict.fromkeys([*(contact_rows or []), *(child_rows or [])]))


def get_customer_serial_nos(user: str | None = None) -> list[str]:
	"""Return Serial No names registered to the authenticated customer's email."""
	resolved = _resolve_session_user(user)
	email = normalize_email(resolved)
	if not email or resolved == "Guest":
		return []

	SerialNo = frappe.qb.DocType("Serial No")
	rows = (
		frappe.qb.from_(SerialNo)
		.select(SerialNo.name)
		.where(Lower(Trim(SerialNo.custom_customer_email)) == email)
		.orderby(SerialNo.name, order=frappe.qb.asc)
		.run(pluck=True)
	)
	return list(rows or [])


def get_dealer_serial_nos(user: str | None = None, dealer_customers: list[str] | None = None) -> list[str]:
	"""Return Serial No names assigned to the authenticated dealer's Customer records."""
	resolved = _resolve_session_user(user)
	if resolved == "Guest":
		return []

	customers = dealer_customers if dealer_customers is not None else get_dealer_customers(resolved)
	if not customers:
		return []

	SerialNo = frappe.qb.DocType("Serial No")
	rows = (
		frappe.qb.from_(SerialNo)
		.select(SerialNo.name)
		.where(SerialNo.customer.isin(customers))
		.orderby(SerialNo.name, order=frappe.qb.asc)
		.run(pluck=True)
	)
	return list(rows or [])


def get_portal_user_context(user: str | None = None) -> dict:
	"""Build a server-verified identity summary for the current session user."""
	resolved = _resolve_session_user(user)
	if resolved == "Guest":
		return {
			"user": "Guest",
			"full_name": "Guest",
			"is_guest": True,
			"is_system_manager": False,
			"has_customer_role": False,
			"has_dealer_role": False,
			"dealer_customers": [],
			"customer_product_count": 0,
			"dealer_product_count": 0,
			"is_customer": False,
			"is_dealer": False,
			"user_type": "guest",
			"default_route": "/login",
			"dealer_role_missing": False,
		}

	roles = set(frappe.get_roles(resolved))
	has_customer_role = CUSTOMER_ROLE in roles
	has_dealer_role = DEALER_ROLE in roles
	sys_mgr = resolved == "Administrator" or "System Manager" in roles

	dealer_customers = get_dealer_customers(resolved)
	customer_serials = get_customer_serial_nos(resolved)
	dealer_serials = get_dealer_serial_nos(resolved, dealer_customers=dealer_customers)

	# Dealer portal access requires explicit Pixtron Dealer role AND linked dealer Customer record
	is_dealer = bool(dealer_customers) and has_dealer_role
	dealer_role_missing = bool(dealer_customers) and not has_dealer_role

	# Customer portal access: End Customer role OR registered Serial Nos matching session email
	is_customer = has_customer_role or bool(customer_serials)

	if is_dealer and is_customer:
		user_type = "both"
		default_route = PORTAL_BASE_ROUTE
	elif is_dealer:
		user_type = "dealer"
		default_route = DEALER_DASHBOARD_ROUTE
	elif is_customer:
		user_type = "customer"
		default_route = CUSTOMER_DASHBOARD_ROUTE
	else:
		user_type = "unassigned"
		default_route = PORTAL_BASE_ROUTE

	full_name = frappe.db.get_value("User", resolved, "full_name") or resolved

	return {
		"user": resolved,
		"full_name": full_name,
		"is_guest": False,
		"is_system_manager": sys_mgr,
		"has_customer_role": has_customer_role,
		"has_dealer_role": has_dealer_role,
		"dealer_customers": dealer_customers,
		"customer_product_count": len(customer_serials),
		"dealer_product_count": len(dealer_serials),
		"is_customer": is_customer,
		"is_dealer": is_dealer,
		"user_type": user_type,
		"default_route": default_route,
		"dealer_role_missing": dealer_role_missing,
	}


def get_portal_home_page(user: str | None = None) -> str | None:
	"""Hook for ``get_website_user_home_page``. Routes Pixtron portal users cleanly."""
	resolved = _resolve_session_user(user)
	if not resolved or resolved == "Guest":
		return None

	roles = set(frappe.get_roles(resolved))
	if "Pixtron Admin" in roles and "System Manager" not in roles and resolved != "Administrator":
		return "pixtron-portal/admin-dashboard"

	ctx = get_portal_user_context(resolved)
	if ctx["user_type"] in ("customer", "dealer", "both"):
		return ctx["default_route"].strip("/")
	return None


def require_customer_access(redirect: bool = False, redirect_to: str = CUSTOMER_DASHBOARD_ROUTE) -> dict:
	"""Enforce that the session user is authorized to access the Customer Portal."""
	require_authenticated_user(redirect=redirect, redirect_to=redirect_to)
	ctx = get_portal_user_context()
	if not (ctx["is_customer"] or ctx["is_system_manager"]):
		if redirect:
			frappe.local.flags.redirect_location = PORTAL_BASE_ROUTE
			raise frappe.Redirect
		frappe.throw(_("You are not authorized to access Customer Portal resources."), frappe.PermissionError)
	return ctx


def require_dealer_access(redirect: bool = False, redirect_to: str = DEALER_DASHBOARD_ROUTE) -> dict:
	"""Enforce that the session user is authorized to access the Dealer Portal."""
	require_authenticated_user(redirect=redirect, redirect_to=redirect_to)
	ctx = get_portal_user_context()
	if not ctx["is_dealer"]:
		if redirect:
			frappe.local.flags.redirect_location = PORTAL_BASE_ROUTE
			raise frappe.Redirect
		frappe.throw(_("You are not authorized to access Dealer Portal resources."), frappe.PermissionError)
	return ctx


def verify_customer_serial_ownership(serial_no: str, user: str | None = None) -> dict:
	"""Verify that ``serial_no`` exists and belongs to the authenticated customer's email."""
	if not serial_no or not isinstance(serial_no, str):
		frappe.throw(_("Serial Number is required."), frappe.ValidationError)

	resolved = _resolve_session_user(user)
	if resolved == "Guest":
		frappe.throw(_("Authentication required."), frappe.PermissionError)

	record = frappe.db.get_value(
		"Serial No",
		serial_no.strip(),
		[
			"name",
			"item_code",
			"item_name",
			"status",
			"customer",
			"custom_customer_email",
			"warranty_period",
			"warranty_expiry_date",
			"amc_expiry_date",
		],
		as_dict=True,
	)
	if not record:
		frappe.throw(_("Serial Number not found."), frappe.DoesNotExistError)

	if normalize_email(record.custom_customer_email) != normalize_email(resolved):
		frappe.throw(
			_("You do not have permission to access this Serial Number."),
			frappe.PermissionError,
		)

	return record


def verify_dealer_serial_ownership(serial_no: str, user: str | None = None) -> dict:
	"""Verify that ``serial_no`` exists and belongs to one of the authenticated dealer's Customers."""
	if not serial_no or not isinstance(serial_no, str):
		frappe.throw(_("Serial Number is required."), frappe.ValidationError)

	resolved = _resolve_session_user(user)
	if resolved == "Guest":
		frappe.throw(_("Authentication required."), frappe.PermissionError)

	ctx = get_portal_user_context(resolved)
	if not ctx["is_dealer"]:
		frappe.throw(_("Dealer portal access is required."), frappe.PermissionError)

	record = frappe.db.get_value(
		"Serial No",
		serial_no.strip(),
		[
			"name",
			"item_code",
			"item_name",
			"status",
			"customer",
			"custom_customer_email",
			"warranty_period",
			"warranty_expiry_date",
			"amc_expiry_date",
		],
		as_dict=True,
	)
	if not record:
		frappe.throw(_("Serial Number not found."), frappe.DoesNotExistError)

	if record.customer not in ctx["dealer_customers"]:
		frappe.throw(
			_("You do not have permission to access this Serial Number."),
			frappe.PermissionError,
		)

	return record
