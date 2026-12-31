"""Server-side authorization, company scoping, and filter helpers for Pixtron Admin Portal."""

from __future__ import annotations

from datetime import date
from typing import Any
from urllib.parse import quote

import frappe
from frappe import _
from frappe.utils import add_days, add_months, get_first_day, get_last_day, getdate, today

ADMIN_ROLE = "Pixtron Admin"
ADMIN_DASHBOARD_ROUTE = "/pixtron-portal/admin-dashboard"
PORTAL_BASE_ROUTE = "/pixtron-portal"


def is_admin_user(user: str | None = None) -> bool:
	"""Return True strictly for Administrator, System Manager, or Pixtron Admin."""
	resolved = user or frappe.session.user
	if not resolved or resolved == "Guest":
		return False
	if resolved == "Administrator":
		return True
	roles = set(frappe.get_roles(resolved))
	return ADMIN_ROLE in roles or "System Manager" in roles


def get_allowed_companies(user: str | None = None) -> list[str]:
	"""Return Companies the user is authorized to inspect (respects User Permissions)."""
	resolved = user or frappe.session.user
	if not resolved or resolved == "Guest":
		return []

	if resolved == "Administrator":
		return frappe.get_all("Company", pluck="name", order_by="name asc")

	permitted = frappe.get_all(
		"User Permission",
		filters={"user": resolved, "allow": "Company"},
		pluck="for_value",
	)
	if permitted:
		return sorted(set(permitted))

	return frappe.get_all("Company", pluck="name", order_by="name asc")


def get_admin_context(user: str | None = None) -> dict[str, Any]:
	resolved = user or frappe.session.user
	roles = set(frappe.get_roles(resolved)) if resolved and resolved != "Guest" else set()
	full_name = frappe.db.get_value("User", resolved, "full_name") or resolved
	companies = get_allowed_companies(resolved)
	is_sys_mgr = resolved == "Administrator" or "System Manager" in roles
	return {
		"user": resolved,
		"full_name": full_name,
		"is_admin": True,
		"is_system_manager": is_sys_mgr,
		"has_desk_access": True,
		"allowed_companies": companies,
		"default_company": companies[0] if companies else None,
		"roles": sorted(r for r in roles if r not in ("All", "Guest")),
	}


def require_admin_access(redirect: bool = False, redirect_to: str = ADMIN_DASHBOARD_ROUTE) -> dict[str, Any]:
	"""Guard every Admin Portal page and API against Guest, customer, and dealer access."""
	user = frappe.session.user
	if user == "Guest":
		if redirect:
			frappe.local.flags.redirect_location = f"/login?redirect-to={quote(redirect_to, safe='')}"
			raise frappe.Redirect
		frappe.throw(_("Please log in to access the Pixtron Admin Portal."), frappe.PermissionError)

	if not is_admin_user(user):
		if redirect:
			frappe.local.flags.redirect_location = PORTAL_BASE_ROUTE
			raise frappe.Redirect
		frappe.throw(_("You are not authorized to access the Pixtron Admin Portal."), frappe.PermissionError)

	return get_admin_context(user)


def resolve_company_filter(company: str | None, ctx: dict[str, Any]) -> str | None:
	"""Validate requested company against the user's authorized companies."""
	allowed = ctx.get("allowed_companies") or []
	if not company:
		return allowed[0] if allowed else None
	company = company.strip()
	if company not in allowed:
		frappe.throw(_("You do not have permission to view data for company {0}.").format(company), frappe.PermissionError)
	return company


def resolve_date_range(
	period: str = "all",
	from_date: str | None = None,
	to_date: str | None = None,
) -> tuple[str | None, str | None, str]:
	"""Return (start_date_iso, end_date_iso, normalized_period)."""
	t = getdate(today())
	p = (period or "all").strip().lower()

	if p == "custom" and (from_date or to_date):
		f_iso = str(getdate(from_date)) if from_date else None
		t_iso = str(getdate(to_date)) if to_date else str(t)
		return f_iso, t_iso, "custom"
	if p == "today":
		return str(t), str(t), "today"
	if p == "last_7_days":
		return str(add_days(t, -6)), str(t), "last_7_days"
	if p == "this_month":
		return str(get_first_day(t)), str(get_last_day(t)), "this_month"
	if p == "last_month":
		prev = add_months(t, -1)
		return str(get_first_day(prev)), str(get_last_day(prev)), "last_month"
	if p == "this_quarter":
		q_month = ((t.month - 1) // 3) * 3 + 1
		q_start = date(t.year, q_month, 1)
		q_end = get_last_day(add_months(q_start, 2))
		return str(q_start), str(q_end), "this_quarter"
	if p == "this_fy":
		fy = frappe.get_all(
			"Fiscal Year",
			filters={"year_start_date": ["<=", str(t)], "year_end_date": [">=", str(t)], "disabled": 0},
			fields=["year_start_date", "year_end_date"],
			limit=1,
		)
		if fy:
			return str(fy[0].year_start_date), str(fy[0].year_end_date), "this_fy"
		return f"{t.year}-04-01", f"{t.year + 1}-03-31", "this_fy"
	return None, None, "all"


def get_admin_filter_options(ctx: dict[str, Any], company: str | None = None) -> dict[str, Any]:
	"""Return authorized filter options for Admin Portal dropdowns."""
	active_company = resolve_company_filter(company, ctx) if company else ctx.get("default_company")
	wh_filters: dict[str, Any] = {"is_group": 0}
	if active_company:
		wh_filters["company"] = active_company
	warehouses = frappe.get_all("Warehouse", filters=wh_filters, fields=["name", "warehouse_name"], order_by="name asc")
	models = frappe.get_all(
		"Item",
		filters={"item_group": "Products", "disabled": 0},
		fields=["name", "item_name"],
		order_by="item_name asc",
	)
	return {
		"companies": ctx.get("allowed_companies") or [],
		"active_company": active_company,
		"warehouses": warehouses,
		"models": models,
	}


def build_monthly_buckets(months: int = 6) -> list[dict[str, str]]:
	t = getdate(today())
	buckets = []
	for offset in range(months - 1, -1, -1):
		dt = add_months(t, -offset)
		buckets.append({"key": dt.strftime("%Y-%m"), "label": dt.strftime("%b %Y")})
	return buckets


def get_notification_badge_count(ctx: dict[str, Any] | None = None) -> int:
	"""Cheap live count of actionable alerts for the sidebar badge."""
	count = 0
	count += frappe.db.count("Installation Request", {"status": "Pending"})
	count += frappe.db.count("Warranty Claim", {"status": ["in", ["Open", "Work In Progress"]]})
	count += frappe.db.count("Maintenance Visit", {"completion_status": "Partially Completed"})
	if frappe.db.exists("DocType", "Dealer Sales Registration"):
		count += frappe.db.count(
			"Dealer Sales Registration",
			{"docstatus": 1, "warranty_registration": ["is", "not set"]},
		)
	# Expiring warranties within 30 days
	t = today()
	soon = add_days(t, 30)
	count += frappe.db.count("Serial No", {"warranty_expiry_date": ["between", [t, soon]]})
	return int(count)
