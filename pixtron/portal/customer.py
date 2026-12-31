"""Backend data layer for the Pixtron Customer Portal.

All functions derive user identity from ``frappe.session.user`` via ``pixtron.portal.auth``
and strictly return only customer-facing fields. No supplier details, BOMs, valuation rates,
internal costs, or internal technician remarks are ever exposed.
"""

from __future__ import annotations

from typing import Any

import frappe
from frappe import _
from frappe.query_builder.functions import Lower, Trim
from frappe.utils import add_days, cint, date_diff, getdate, today

from pixtron.portal.auth import (
	normalize_email,
	require_customer_access,
	verify_customer_serial_ownership,
)

EXPIRING_SOON_DAYS = 30
ACTIVE_INSTALLATION_STATUSES = ("Pending", "Approved", "Scheduled", "In Progress")
REOPENABLE_INSTALLATION_STATUSES = ("Rejected", "Cancelled")

STATUS_COLOR_MAP = {
	"Active": "green",
	"Expiring Soon": "orange",
	"Expired": "red",
	"Not Registered": "grey",
	"Unknown": "grey",
}

SERIAL_CUSTOMER_FIELDS = [
	"name",
	"item_code",
	"item_name",
	"status",
	"customer",
	"custom_customer_email",
	"work_order",
	"reference_doctype",
	"reference_name",
	"posting_date",
	"creation",
	"warranty_period",
	"warranty_expiry_date",
	"amc_expiry_date",
	"maintenance_status",
]


def calculate_warranty_info(
	warranty_expiry_date: Any = None,
	warranty_period: Any = None,
	purchase_date: Any = None,
	has_registration: bool = False,
) -> dict[str, Any]:
	"""Compute centralized warranty status, remaining days, dates, and progress bar metrics.

	Rules:
	- Active: > 30 days remaining (green)
	- Expiring Soon: 0 to 30 days remaining (orange)
	- Expired: expiry date < today (red)
	- Not Registered: no warranty registration exists (grey)
	- Unknown: required warranty dates are missing or invalid (grey)
	"""
	if not has_registration and not warranty_expiry_date:
		return {
			"status": "Not Registered",
			"color": STATUS_COLOR_MAP["Not Registered"],
			"start_date": None,
			"expiry_date": None,
			"duration_days": cint(warranty_period) or None,
			"remaining_days": None,
			"elapsed_days": None,
			"progress_percent": 0,
			"is_under_warranty": False,
		}

	expiry = None
	if warranty_expiry_date:
		try:
			expiry = getdate(warranty_expiry_date)
		except Exception:
			expiry = None

	start = None
	if purchase_date:
		try:
			start = getdate(purchase_date)
		except Exception:
			start = None

	duration_days = cint(warranty_period) or None
	if not start and expiry and duration_days and duration_days > 0:
		start = add_days(expiry, -duration_days)
	if not expiry and start and duration_days and duration_days > 0:
		expiry = add_days(start, duration_days)

	if not expiry:
		return {
			"status": "Unknown",
			"color": STATUS_COLOR_MAP["Unknown"],
			"start_date": str(start) if start else None,
			"expiry_date": None,
			"duration_days": duration_days,
			"remaining_days": None,
			"elapsed_days": None,
			"progress_percent": 0,
			"is_under_warranty": False,
		}

	today_date = getdate(today())
	remaining_days = date_diff(expiry, today_date)

	if start and expiry >= start:
		total_days = max(date_diff(expiry, start), 1)
		elapsed_days = min(max(date_diff(today_date, start), 0), total_days)
		progress_percent = round((elapsed_days / total_days) * 100)
	elif duration_days and duration_days > 0:
		total_days = duration_days
		elapsed_days = min(max(total_days - max(remaining_days, 0), 0), total_days)
		progress_percent = round((elapsed_days / total_days) * 100)
	else:
		elapsed_days = None
		progress_percent = 100 if remaining_days < 0 else 0

	if remaining_days < 0:
		status = "Expired"
		is_under_warranty = False
		progress_percent = 100
	elif remaining_days <= EXPIRING_SOON_DAYS:
		status = "Expiring Soon"
		is_under_warranty = True
	else:
		status = "Active"
		is_under_warranty = True

	return {
		"status": status,
		"color": STATUS_COLOR_MAP[status],
		"start_date": str(start) if start else None,
		"expiry_date": str(expiry),
		"duration_days": duration_days,
		"remaining_days": remaining_days,
		"elapsed_days": elapsed_days,
		"progress_percent": max(0, min(100, progress_percent)),
		"is_under_warranty": is_under_warranty,
	}


def _fetch_customer_serial_rows(user_email: str) -> list[dict[str, Any]]:
	"""Fetch all Serial No records strictly matching the authenticated customer's email."""
	email = normalize_email(user_email)
	if not email or email == "guest":
		return []

	SerialNo = frappe.qb.DocType("Serial No")
	cols = [getattr(SerialNo, f) for f in SERIAL_CUSTOMER_FIELDS]
	return (
		frappe.qb.from_(SerialNo)
		.select(*cols)
		.where(Lower(Trim(SerialNo.custom_customer_email)) == email)
		.orderby(SerialNo.name, order=frappe.qb.asc)
		.run(as_dict=True)
	)


def _fetch_items_map(item_codes: list[str]) -> dict[str, dict[str, Any]]:
	if not item_codes:
		return {}
	unique = list(dict.fromkeys(c for c in item_codes if c))
	if not unique:
		return {}
	rows = frappe.get_all(
		"Item",
		filters={"name": ["in", unique]},
		fields=["name", "item_name", "image", "warranty_period"],
	)
	return {r.name: r for r in rows}


def compute_product_eligibility(
	warranty_status: str | None,
	is_warranty_registered: bool,
	installation_status: str | None,
) -> dict[str, bool]:
	"""Compute authoritative server-side action eligibility flags for a single serial number."""
	registered = bool(is_warranty_registered)
	inst_status = (installation_status or "Not Requested").strip()
	inst_completed = inst_status == "Completed"
	can_track = (not inst_completed) and (inst_status in ACTIVE_INSTALLATION_STATUSES)
	can_request = (
		(not inst_completed)
		and (not can_track)
		and (inst_status in ("Not Requested", "", *REOPENABLE_INSTALLATION_STATUSES))
	)
	can_register = (not registered) and (warranty_status != "Expired")
	can_service = registered or (warranty_status in ("Active", "Expiring Soon", "Expired"))

	return {
		"is_warranty_registered": registered,
		"is_installation_completed": inst_completed,
		"can_register_warranty": can_register,
		"can_request_installation": can_request,
		"can_track_installation": can_track,
		"can_request_service": can_service,
	}


def _fetch_all_registered_serials(serial_nos: list[str]) -> set[str]:
	"""Return serial numbers that have ANY Warranty register record (boolean existence only)."""
	if not serial_nos:
		return set()
	WR = frappe.qb.DocType("Warranty register")
	rows = (
		frappe.qb.from_(WR)
		.select(WR.serial_no)
		.where(WR.serial_no.isin(serial_nos))
		.distinct()
		.run(pluck=True)
	)
	return set(rows or [])


def _fetch_registrations_map(serial_nos: list[str], user_email: str) -> dict[str, dict[str, Any]]:
	"""Return latest Warranty register record per serial belonging to the authenticated customer."""
	if not serial_nos:
		return {}
	email = normalize_email(user_email)
	WR = frappe.qb.DocType("Warranty register")
	rows = (
		frappe.qb.from_(WR)
		.select(WR.name, WR.serial_no, WR.purchase_date, WR.product, WR.creation)
		.where(WR.serial_no.isin(serial_nos))
		.where(Lower(Trim(WR.customer_email_address)) == email)
		.orderby(WR.creation, order=frappe.qb.desc)
		.run(as_dict=True)
	)
	result: dict[str, dict[str, Any]] = {}
	for r in rows:
		if r.serial_no not in result:
			result[r.serial_no] = r
	return result


def _fetch_installations_map(serial_nos: list[str]) -> tuple[dict[str, list[dict]], dict[str, dict]]:
	"""Fetch Installation Request and Installation Completion records for verified serials."""
	if not serial_nos:
		return {}, {}
	reqs = frappe.get_all(
		"Installation Request",
		filters={"serial_number": ["in", serial_nos]},
		fields=[
			"name",
			"serial_number",
			"status",
			"preferred_date",
			"installation_date",
			"assigned_technican",
			"creation",
		],
		order_by="creation desc",
	)
	req_ids = [r.name for r in reqs]
	tech_ids = list({r.assigned_technican for r in reqs if r.assigned_technican})
	tech_map = {}
	if tech_ids:
		for t in frappe.get_all(
			"Installation Team",
			filters={"name": ["in", tech_ids]},
			fields=["name", "technician_name"],
		):
			tech_map[t.name] = t.technician_name

	comp_map: dict[str, dict] = {}
	if req_ids:
		for c in frappe.get_all(
			"Installation Completion",
			filters={"request": ["in", req_ids]},
			fields=["name", "request", "completed_on", "customer_rating"],
			order_by="completed_on desc",
		):
			if c.request not in comp_map:
				comp_map[c.request] = {
					"name": c.name,
					"request": c.request,
					"completed_on": str(c.completed_on) if c.completed_on else None,
					"customer_rating": c.customer_rating,
				}

	by_serial: dict[str, list[dict]] = {}
	for r in reqs:
		comp = comp_map.get(r.name)
		entry = {
			"name": r.name,
			"serial_no": r.serial_number,
			"status": r.status or "Pending",
			"preferred_date": str(r.preferred_date) if r.preferred_date else None,
			"installation_date": str(r.installation_date) if r.installation_date else None,
			"technician_name": tech_map.get(r.assigned_technican) if r.assigned_technican else None,
			"created_on": str(r.creation) if r.creation else None,
			"completed_on": comp["completed_on"] if comp else None,
			"customer_rating": comp["customer_rating"] if comp else None,
		}
		by_serial.setdefault(r.serial_number, []).append(entry)

	return by_serial, comp_map


def _fetch_claims_by_serial(serial_nos: list[str]) -> dict[str, list[dict[str, Any]]]:
	if not serial_nos:
		return {}
	rows = frappe.get_all(
		"Warranty Claim",
		filters={"serial_no": ["in", serial_nos]},
		fields=[
			"name",
			"serial_no",
			"status",
			"complaint_date",
			"warranty_amc_status",
			"complaint",
			"resolution_date",
			"resolution_details",
			"creation",
		],
		order_by="complaint_date desc, creation desc",
	)
	by_serial: dict[str, list[dict[str, Any]]] = {}
	for r in rows:
		by_serial.setdefault(r.serial_no, []).append(
			{
				"name": r.name,
				"serial_no": r.serial_no,
				"status": r.status or "Open",
				"complaint_date": str(r.complaint_date) if r.complaint_date else None,
				"warranty_amc_status": r.warranty_amc_status or "",
				"complaint_summary": frappe.utils.strip_html(r.complaint or "").strip(),
				"resolution_date": str(r.resolution_date) if r.resolution_date else None,
				"resolution_details": (r.resolution_details or "").strip() if r.status == "Closed" else None,
				"created_on": str(r.creation) if r.creation else None,
			}
		)
	return by_serial


def _fetch_visits_by_serial(serial_nos: list[str]) -> dict[str, list[dict[str, Any]]]:
	"""Fetch customer-safe Maintenance Visit entries linked to the verified serial numbers.

	Internal technician remarks (``work_done``) and internal Material Request IDs are omitted.
	"""
	if not serial_nos:
		return {}
	MVP = frappe.qb.DocType("Maintenance Visit Purpose")
	MV = frappe.qb.DocType("Maintenance Visit")
	rows = (
		frappe.qb.from_(MVP)
		.join(MV)
		.on(MV.name == MVP.parent)
		.select(
			MV.name,
			MV.mntc_date,
			MV.completion_status,
			MV.custom_does_it_need_any_replacement,
			MV.creation,
			MVP.serial_no,
			MVP.prevdoc_doctype,
			MVP.prevdoc_docname,
		)
		.where(MVP.serial_no.isin(serial_nos))
		.where(MV.docstatus != 2)
		.orderby(MV.mntc_date, order=frappe.qb.desc)
		.orderby(MV.creation, order=frappe.qb.desc)
		.run(as_dict=True)
	)
	by_serial: dict[str, list[dict[str, Any]]] = {}
	seen: set[tuple[str, str]] = set()
	for r in rows:
		key = (r.serial_no, r.name)
		if key in seen:
			continue
		seen.add(key)
		by_serial.setdefault(r.serial_no, []).append(
			{
				"name": r.name,
				"serial_no": r.serial_no,
				"visit_date": str(r.mntc_date) if r.mntc_date else None,
				"completion_status": r.completion_status or "Partially Completed",
				"replacement_required": bool(r.custom_does_it_need_any_replacement),
				"linked_claim": r.prevdoc_docname if r.prevdoc_doctype == "Warranty Claim" else None,
				"created_on": str(r.creation) if r.creation else None,
			}
		)
	return by_serial


def _fetch_dealer_names_map(customer_ids: list[str]) -> dict[str, str]:
	unique = list(dict.fromkeys(c for c in customer_ids if c))
	if not unique:
		return {}
	rows = frappe.get_all(
		"Customer",
		filters={"name": ["in", unique], "custom_is_dealer": 1},
		fields=["name", "customer_name"],
	)
	return {r.name: (r.customer_name or r.name) for r in rows}


def _fetch_serial_bundle_events(serial_no: str) -> dict[str, Any]:
	"""Return customer-safe manufacturing & dealer delivery dates from Serial and Batch Bundle."""
	SBE = frappe.qb.DocType("Serial and Batch Entry")
	SBB = frappe.qb.DocType("Serial and Batch Bundle")
	rows = (
		frappe.qb.from_(SBE)
		.join(SBB)
		.on(SBB.name == SBE.parent)
		.select(SBB.voucher_type, SBB.posting_datetime, SBB.type_of_transaction)
		.where(SBE.serial_no == serial_no)
		.where(SBB.docstatus == 1)
		.orderby(SBB.posting_datetime, order=frappe.qb.asc)
		.run(as_dict=True)
	)
	manufactured_at = None
	delivered_to_dealer_at = None
	for r in rows:
		dt = str(r.posting_datetime) if r.posting_datetime else None
		if not dt:
			continue
		if r.voucher_type == "Stock Entry" and r.type_of_transaction == "Inward" and not manufactured_at:
			manufactured_at = dt
		elif r.voucher_type == "Delivery Note" and r.type_of_transaction == "Outward" and not delivered_to_dealer_at:
			delivered_to_dealer_at = dt
	return {
		"manufactured_at": manufactured_at,
		"delivered_to_dealer_at": delivered_to_dealer_at,
	}


def _build_product_card(
	serial_row: dict[str, Any],
	items_map: dict[str, dict[str, Any]],
	reg_map: dict[str, dict[str, Any]],
	inst_map: dict[str, list[dict[str, Any]]],
	dealer_map: dict[str, str],
	all_registered_serials: set[str] | None = None,
) -> dict[str, Any]:
	item = items_map.get(serial_row.item_code, {})
	reg = reg_map.get(serial_row.name)
	is_registered = bool(reg) or (
		serial_row.name in all_registered_serials if all_registered_serials is not None else False
	)
	installations = inst_map.get(serial_row.name, [])
	latest_inst = _pick_effective_installation(installations)
	inst_status = latest_inst["status"] if latest_inst else "Not Requested"

	warranty_period = serial_row.warranty_period or item.get("warranty_period")
	warranty = calculate_warranty_info(
		warranty_expiry_date=serial_row.warranty_expiry_date,
		warranty_period=warranty_period,
		purchase_date=reg.purchase_date if reg else None,
		has_registration=is_registered,
	)
	eligibility = compute_product_eligibility(
		warranty_status=warranty["status"],
		is_warranty_registered=is_registered,
		installation_status=inst_status,
	)

	return {
		"serial_no": serial_row.name,
		"item_code": serial_row.item_code,
		"product_name": serial_row.item_name or item.get("item_name") or serial_row.item_code,
		"image": item.get("image") or None,
		"dealer_name": dealer_map.get(serial_row.customer) if serial_row.customer else None,
		"purchase_date": str(reg.purchase_date) if reg and reg.purchase_date else None,
		"registration_id": reg.name if reg else None,
		"registration_date": str(reg.creation.date()) if reg and reg.creation else None,
		"warranty_status": warranty["status"],
		"warranty_color": warranty["color"],
		"warranty_start_date": warranty["start_date"],
		"warranty_expiry_date": warranty["expiry_date"],
		"warranty_duration_days": warranty["duration_days"],
		"remaining_days": warranty["remaining_days"],
		"progress_percent": warranty["progress_percent"],
		"is_under_warranty": warranty["is_under_warranty"],
		"installation_status": inst_status,
		"installation_request_id": latest_inst["name"] if latest_inst else None,
		**eligibility,
	}


def _pick_effective_installation(installations: list[dict[str, Any]]) -> dict[str, Any] | None:
	"""Pick the most authoritative installation record (Completed > active > latest)."""
	if not installations:
		return None
	for inst in installations:
		if inst.get("status") == "Completed":
			return inst
	for inst in installations:
		if inst.get("status") in ACTIVE_INSTALLATION_STATUSES:
			return inst
	return installations[0]


def _summarize_action_flags(products: list[dict[str, Any]]) -> dict[str, Any]:
	"""Aggregate global sidebar & quick-action visibility flags without extra queries."""
	if not products:
		return {
			"has_products": False,
			"any_can_register_warranty": True,
			"any_can_request_installation": False,
			"any_can_track_installation": False,
			"any_can_request_service": False,
			"all_warranties_registered": False,
			"all_installations_completed": False,
			"first_track_serial": None,
			"first_request_install_serial": None,
		}

	track_serial = next((p["serial_no"] for p in products if p.get("can_track_installation")), None)
	req_install_serial = next((p["serial_no"] for p in products if p.get("can_request_installation")), None)

	return {
		"has_products": True,
		"any_can_register_warranty": any(p.get("can_register_warranty") for p in products),
		"any_can_request_installation": any(p.get("can_request_installation") for p in products),
		"any_can_track_installation": any(p.get("can_track_installation") for p in products),
		"any_can_request_service": any(p.get("can_request_service") for p in products),
		"all_warranties_registered": all(p.get("is_warranty_registered") for p in products),
		"all_installations_completed": all(p.get("is_installation_completed") for p in products),
		"first_track_serial": track_serial,
		"first_request_install_serial": req_install_serial,
	}


def get_customer_action_summary(user: str | None = None) -> dict[str, Any]:
	"""Return lightweight global action-visibility flags for sidebar/mobile navigation."""
	ctx = require_customer_access() if user is None else {"user": user}
	serial_rows = _fetch_customer_serial_rows(ctx["user"])
	if not serial_rows:
		return _summarize_action_flags([])

	serial_nos = [r.name for r in serial_rows]
	all_registered = _fetch_all_registered_serials(serial_nos)
	inst_map, _ = _fetch_installations_map(serial_nos)

	products: list[dict[str, Any]] = []
	for r in serial_rows:
		is_reg = r.name in all_registered
		w = calculate_warranty_info(
			warranty_expiry_date=r.warranty_expiry_date,
			warranty_period=r.warranty_period,
			has_registration=is_reg,
		)
		eff_inst = _pick_effective_installation(inst_map.get(r.name, []))
		inst_status = eff_inst["status"] if eff_inst else "Not Requested"
		flags = compute_product_eligibility(w["status"], is_reg, inst_status)
		products.append({"serial_no": r.name, **flags})

	return _summarize_action_flags(products)


def _build_timeline_events(
	serial_row: dict[str, Any],
	reg: dict[str, Any] | None,
	installations: list[dict[str, Any]],
	claims: list[dict[str, Any]],
	visits: list[dict[str, Any]],
	bundle_events: dict[str, Any],
	dealer_name: str | None,
) -> list[dict[str, Any]]:
	"""Build a strictly factual, chronological product lifecycle timeline."""
	events: list[dict[str, Any]] = []

	# 1. Manufactured (from Stock Entry Inward or Serial No posting_date / Work Order)
	mfg_date = bundle_events.get("manufactured_at")
	if not mfg_date and serial_row.reference_doctype == "Stock Entry" and serial_row.posting_date:
		mfg_date = str(serial_row.posting_date)
	if mfg_date:
		events.append(
			{
				"key": "manufactured",
				"title": "Manufactured",
				"date": mfg_date,
				"status": "Completed",
				"description": f"{serial_row.item_name or serial_row.item_code} assembled at Pixtron.",
				"category": "manufacturing",
			}
		)

	# 2. Delivered to Dealer (from Outward Delivery Note; never treated as customer purchase)
	if bundle_events.get("delivered_to_dealer_at"):
		dealer_label = f" to {dealer_name}" if dealer_name else " to authorized dealer"
		events.append(
			{
				"key": "delivered_to_dealer",
				"title": "Delivered to Dealer",
				"date": bundle_events["delivered_to_dealer_at"],
				"status": "Completed",
				"description": f"Dispatched from Pixtron{dealer_label}.",
				"category": "delivery",
			}
		)

	# 3. Purchased by Customer (from Warranty register.purchase_date)
	if reg and reg.purchase_date:
		events.append(
			{
				"key": "purchased",
				"title": "Purchased by Customer",
				"date": str(reg.purchase_date),
				"status": "Completed",
				"description": "Recorded customer purchase date.",
				"category": "purchase",
			}
		)

	# 4. Warranty Registered (from Warranty register.creation)
	if reg and reg.creation:
		events.append(
			{
				"key": "warranty_registered",
				"title": "Warranty Registered",
				"date": str(reg.creation),
				"status": "Registered",
				"description": f"Warranty registration {reg.name} submitted.",
				"category": "warranty",
			}
		)

	# 5-7. Installation events
	for inst in installations:
		if inst.get("created_on"):
			events.append(
				{
					"key": "installation_requested",
					"title": "Installation Requested",
					"date": inst["created_on"],
					"status": inst["status"],
					"description": f"Installation request {inst['name']} raised.",
					"category": "installation",
				}
			)
		if inst.get("installation_date"):
			tech = f" · Technician: {inst['technician_name']}" if inst.get("technician_name") else ""
			events.append(
				{
					"key": "installation_scheduled",
					"title": "Installation Scheduled",
					"date": inst["installation_date"],
					"status": inst["status"],
					"description": f"Scheduled date for {inst['name']}{tech}.",
					"category": "installation",
				}
			)
		if inst.get("completed_on"):
			events.append(
				{
					"key": "installation_completed",
					"title": "Installation Completed",
					"date": inst["completed_on"],
					"status": "Completed",
					"description": f"Installation for {inst['name']} marked completed.",
					"category": "installation",
				}
			)

	# 8 & 10. Warranty Claims & Resolution
	for claim in claims:
		if claim.get("complaint_date"):
			events.append(
				{
					"key": "claim_raised",
					"title": "Warranty Claim Raised",
					"date": claim["complaint_date"],
					"status": claim["status"],
					"description": f"Claim {claim['name']} ({claim['warranty_amc_status'] or claim['status']}).",
					"category": "service",
				}
			)
		if claim.get("status") == "Closed" and claim.get("resolution_date"):
			events.append(
				{
					"key": "repair_completed",
					"title": "Repair Completed",
					"date": claim["resolution_date"],
					"status": "Closed",
					"description": f"Warranty claim {claim['name']} resolved and closed.",
					"category": "service",
				}
			)

	# 9 & 10. Maintenance Visits & Replacement indicator
	for visit in visits:
		if visit.get("visit_date"):
			note = "Replacement requested during visit." if visit.get("replacement_required") else "Service visit recorded."
			events.append(
				{
					"key": "maintenance_visit",
					"title": "Maintenance Visit",
					"date": visit["visit_date"],
					"status": visit["completion_status"],
					"description": f"Visit {visit['name']} · {note}",
					"category": "service",
				}
			)
			if visit.get("replacement_required") and visit.get("completion_status") == "Fully Completed":
				events.append(
					{
						"key": "replacement_completed",
						"title": "Replacement Completed",
						"date": visit["visit_date"],
						"status": "Completed",
						"description": f"Component replacement completed under visit {visit['name']}.",
						"category": "service",
					}
				)

	# Chronological sort by date prefix (YYYY-MM-DD HH:MM:SS or YYYY-MM-DD)
	events.sort(key=lambda e: (str(e.get("date") or ""), e.get("key") or ""))
	return events


def get_customer_dashboard_data() -> dict[str, Any]:
	"""Return aggregated dashboard data for the authenticated customer."""
	ctx = require_customer_access()
	serial_rows = _fetch_customer_serial_rows(ctx["user"])
	serial_nos = [r.name for r in serial_rows]

	items_map = _fetch_items_map([r.item_code for r in serial_rows])
	reg_map = _fetch_registrations_map(serial_nos, ctx["user"])
	all_registered = _fetch_all_registered_serials(serial_nos)
	inst_map, _ = _fetch_installations_map(serial_nos)
	dealer_map = _fetch_dealer_names_map([r.customer for r in serial_rows if r.customer])
	claims_map = _fetch_claims_by_serial(serial_nos)

	products = [
		_build_product_card(r, items_map, reg_map, inst_map, dealer_map, all_registered) for r in serial_rows
	]
	actions = _summarize_action_flags(products)

	active_count = sum(1 for p in products if p["warranty_status"] == "Active")
	expiring_count = sum(1 for p in products if p["warranty_status"] == "Expiring Soon")
	expired_count = sum(1 for p in products if p["warranty_status"] == "Expired")

	pending_installations = 0
	for serial_insts in inst_map.values():
		pending_installations += sum(1 for i in serial_insts if i["status"] in ACTIVE_INSTALLATION_STATUSES)

	recent_services: list[dict[str, Any]] = []
	open_claims = 0
	for serial_claims in claims_map.values():
		for c in serial_claims:
			if c["status"] in ("Open", "Work In Progress"):
				open_claims += 1
			recent_services.append(
				{
					"type": "Warranty Claim",
					"id": c["name"],
					"serial_no": c["serial_no"],
					"date": c["complaint_date"] or c["created_on"],
					"status": c["status"],
					"summary": c["complaint_summary"][:120] if c["complaint_summary"] else "Service claim raised",
				}
			)

	for serial_insts in inst_map.values():
		for i in serial_insts:
			recent_services.append(
				{
					"type": "Installation Request",
					"id": i["name"],
					"serial_no": i["serial_no"],
					"date": i["completed_on"] or i["installation_date"] or i["created_on"],
					"status": i["status"],
					"summary": f"Installation {i['status'].lower()}",
				}
			)

	recent_services.sort(key=lambda x: str(x.get("date") or ""), reverse=True)

	recent_products = sorted(
		products,
		key=lambda p: str(p.get("purchase_date") or p.get("registration_date") or ""),
		reverse=True,
	)[:4]

	upcoming_expirations = sorted(
		[
			p
			for p in products
			if p["remaining_days"] is not None and 0 <= p["remaining_days"] <= EXPIRING_SOON_DAYS
		],
		key=lambda p: p["remaining_days"],
	)[:5]

	# Choose a single primary action based on actual product eligibility
	if not products or actions["any_can_register_warranty"]:
		primary_action = {
			"label": "Register Warranty",
			"href": "/register-warranty",
		}
	elif actions["any_can_request_installation"]:
		primary_action = {
			"label": "Request Installation",
			"href": "/installation-request",
		}
	elif actions["any_can_track_installation"] and actions["first_track_serial"]:
		primary_action = {
			"label": "Track Installation",
			"href": f"/pixtron-portal/product-details?serial_no={frappe.utils.quote(actions['first_track_serial'])}#installation",
		}
	else:
		primary_action = {
			"label": "Warranty Tracking",
			"href": "/pixtron-portal/warranty-tracking",
		}

	return {
		"summary": {
			"total_products": len(products),
			"active_warranties": active_count,
			"expiring_soon": expiring_count,
			"expired_warranties": expired_count,
			"pending_installations": pending_installations,
			"open_warranty_claims": open_claims,
		},
		"primary_action": primary_action,
		"actions": actions,
		"products": products,
		"recent_products": recent_products,
		"upcoming_expirations": upcoming_expirations,
		"recent_services": recent_services[:6],
	}


def get_my_products_data(
	search: str = "",
	warranty_status: str = "",
	sort_by: str = "warranty_expiry_asc",
	page: int = 1,
	page_size: int = 12,
) -> dict[str, Any]:
	"""Return paginated, filtered, sorted customer products."""
	ctx = require_customer_access()
	serial_rows = _fetch_customer_serial_rows(ctx["user"])
	serial_nos = [r.name for r in serial_rows]

	items_map = _fetch_items_map([r.item_code for r in serial_rows])
	reg_map = _fetch_registrations_map(serial_nos, ctx["user"])
	all_registered = _fetch_all_registered_serials(serial_nos)
	inst_map, _ = _fetch_installations_map(serial_nos)
	dealer_map = _fetch_dealer_names_map([r.customer for r in serial_rows if r.customer])

	products = [
		_build_product_card(r, items_map, reg_map, inst_map, dealer_map, all_registered) for r in serial_rows
	]
	actions = _summarize_action_flags(products)

	q = (search or "").strip().lower()
	if q:
		products = [
			p
			for p in products
			if q in (p["product_name"] or "").lower()
			or q in (p["serial_no"] or "").lower()
			or q in (p["item_code"] or "").lower()
		]

	ws = (warranty_status or "").strip()
	if ws:
		products = [p for p in products if p["warranty_status"] == ws]

	if sort_by == "name_asc":
		products.sort(key=lambda p: (p["product_name"] or "").lower())
	elif sort_by == "purchase_desc":
		products.sort(key=lambda p: str(p["purchase_date"] or ""), reverse=True)
	elif sort_by == "remaining_desc":
		products.sort(key=lambda p: p["remaining_days"] if p["remaining_days"] is not None else -999999, reverse=True)
	else:  # warranty_expiry_asc
		products.sort(key=lambda p: str(p["warranty_expiry_date"] or "9999-12-31"))

	page = max(cint(page) or 1, 1)
	page_size = min(max(cint(page_size) or 12, 1), 50)
	total = len(products)
	total_pages = max((total + page_size - 1) // page_size, 1)
	page = min(page, total_pages)
	start = (page - 1) * page_size

	return {
		"items": products[start : start + page_size],
		"total": total,
		"page": page,
		"page_size": page_size,
		"total_pages": total_pages,
		"actions": actions,
	}


def get_product_details_data(serial_no: str) -> dict[str, Any]:
	"""Return complete customer-safe product details for an owned serial number."""
	ctx = require_customer_access()
	verify_customer_serial_ownership(serial_no, ctx["user"])

	SerialNo = frappe.qb.DocType("Serial No")
	cols = [getattr(SerialNo, f) for f in SERIAL_CUSTOMER_FIELDS]
	rows = (
		frappe.qb.from_(SerialNo)
		.select(*cols)
		.where(SerialNo.name == serial_no.strip())
		.run(as_dict=True)
	)
	if not rows:
		frappe.throw(_("Serial Number not found."), frappe.DoesNotExistError)
	serial_row = rows[0]

	items_map = _fetch_items_map([serial_row.item_code])
	reg_map = _fetch_registrations_map([serial_row.name], ctx["user"])
	all_registered = _fetch_all_registered_serials([serial_row.name])
	inst_map, _ = _fetch_installations_map([serial_row.name])
	claims_map = _fetch_claims_by_serial([serial_row.name])
	visits_map = _fetch_visits_by_serial([serial_row.name])
	dealer_map = _fetch_dealer_names_map([serial_row.customer] if serial_row.customer else [])
	bundle_events = _fetch_serial_bundle_events(serial_row.name)

	reg = reg_map.get(serial_row.name)
	is_registered = bool(reg) or (serial_row.name in all_registered)
	item = items_map.get(serial_row.item_code, {})
	dealer_name = dealer_map.get(serial_row.customer) if serial_row.customer else None
	installations = inst_map.get(serial_row.name, [])
	effective_inst = _pick_effective_installation(installations)
	inst_status = effective_inst["status"] if effective_inst else "Not Requested"
	claims = claims_map.get(serial_row.name, [])
	visits = visits_map.get(serial_row.name, [])

	warranty = calculate_warranty_info(
		warranty_expiry_date=serial_row.warranty_expiry_date,
		warranty_period=serial_row.warranty_period or item.get("warranty_period"),
		purchase_date=reg.purchase_date if reg else None,
		has_registration=is_registered,
	)
	eligibility = compute_product_eligibility(
		warranty_status=warranty["status"],
		is_warranty_registered=is_registered,
		installation_status=inst_status,
	)

	timeline = _build_timeline_events(
		serial_row=serial_row,
		reg=reg,
		installations=installations,
		claims=claims,
		visits=visits,
		bundle_events=bundle_events,
		dealer_name=dealer_name,
	)

	mfg_date = bundle_events.get("manufactured_at")
	if not mfg_date and serial_row.reference_doctype == "Stock Entry" and serial_row.posting_date:
		mfg_date = str(serial_row.posting_date)

	replacements = [v for v in visits if v.get("replacement_required")]

	return {
		"product": {
			"serial_no": serial_row.name,
			"item_code": serial_row.item_code,
			"product_name": serial_row.item_name or item.get("item_name") or serial_row.item_code,
			"image": item.get("image") or None,
			"manufacturing_date": mfg_date[:10] if mfg_date else None,
			"purchase_date": str(reg.purchase_date) if reg and reg.purchase_date else None,
			"dealer_name": dealer_name,
		},
		"warranty": {
			**warranty,
			"registration_id": reg.name if reg else None,
			"registration_date": str(reg.creation.date()) if reg and reg.creation else None,
		},
		"installation": effective_inst,
		"installations": installations,
		"eligibility": eligibility,
		"service_history": {
			"claims": claims,
			"visits": visits,
			"replacements": replacements,
			"current_status": claims[0]["status"] if claims else ("No Active Claims"),
		},
		"timeline": timeline,
	}


def get_product_eligibility_data(serial_no: str) -> dict[str, Any]:
	"""Return authoritative eligibility flags for an owned serial number."""
	details = get_product_details_data(serial_no)
	return {
		"serial_no": details["product"]["serial_no"],
		"warranty_status": details["warranty"]["status"],
		"installation_status": details["installation"]["status"] if details["installation"] else "Not Requested",
		**details["eligibility"],
	}


def get_product_timeline_data(serial_no: str) -> list[dict[str, Any]]:
	return get_product_details_data(serial_no)["timeline"]


def get_warranty_details_data(serial_no: str) -> dict[str, Any]:
	data = get_product_details_data(serial_no)
	return {
		"product": data["product"],
		"warranty": data["warranty"],
	}


def get_customer_warranties_data(
	search: str = "",
	warranty_status: str = "",
	page: int = 1,
	page_size: int = 20,
) -> dict[str, Any]:
	result = get_my_products_data(
		search=search,
		warranty_status=warranty_status,
		sort_by="warranty_expiry_asc",
		page=page,
		page_size=page_size,
	)
	return result


def get_customer_service_history_data(serial_no: str) -> dict[str, Any]:
	return get_product_details_data(serial_no)["service_history"]


ALLOWED_IMAGE_EXTENSIONS = (".png", ".jpg", ".jpeg", ".webp")
MAX_SERVICE_IMAGE_BYTES = 5 * 1024 * 1024  # 5 MB


def _get_or_create_end_customer(user_email: str, serial_no: str, reg: dict[str, Any] | None = None) -> str:
	"""Resolve an existing non-dealer Customer for the authenticated user, or create one."""
	email = normalize_email(user_email)
	Customer = frappe.qb.DocType("Customer")

	# 1. Match by non-dealer Customer.email_id
	existing = (
		frappe.qb.from_(Customer)
		.select(Customer.name)
		.where(Customer.custom_is_dealer == 0)
		.where(Lower(Trim(Customer.email_id)) == email)
		.run(pluck=True)
	)
	if existing:
		return existing[0]

	# 2. Match by non-dealer Customer.custom_purchased_product_sn
	by_sn = frappe.db.get_value(
		"Customer",
		{"custom_is_dealer": 0, "custom_purchased_product_sn": serial_no},
		"name",
	)
	if by_sn:
		return by_sn

	# 3. Create end-customer record safely for this verified owner
	reg_name = None
	if reg:
		reg_name = reg.get("enter_your_name")
	else:
		reg_name = frappe.db.get_value(
			"Warranty register",
			{"serial_no": serial_no},
			"enter_your_name",
			order_by="creation desc",
		)
	user_full_name = frappe.db.get_value("User", user_email, "full_name")
	customer_name = (reg_name or user_full_name or user_email.split("@")[0]).strip()

	# Avoid colliding with an existing dealer Customer of the same name
	if frappe.db.exists("Customer", customer_name):
		existing_is_dealer = frappe.db.get_value("Customer", customer_name, "custom_is_dealer")
		if not existing_is_dealer:
			return customer_name
		customer_name = f"{customer_name} ({user_email.split('@')[0]})"

	doc = frappe.get_doc(
		{
			"doctype": "Customer",
			"customer_name": customer_name,
			"customer_type": "Individual",
			"custom_is_dealer": 0,
			"custom_purchased_product_sn": serial_no,
			"email_id": user_email,
		}
	)
	doc.insert(ignore_permissions=True)
	return doc.name


def get_service_requests_page_data() -> dict[str, Any]:
	"""Return customer products, default address, and previous Warranty Claim requests."""
	ctx = require_customer_access()
	serial_rows = _fetch_customer_serial_rows(ctx["user"])
	serial_nos = [r.name for r in serial_rows]

	items_map = _fetch_items_map([r.item_code for r in serial_rows])
	reg_map = _fetch_registrations_map(serial_nos, ctx["user"])
	all_registered = _fetch_all_registered_serials(serial_nos)
	inst_map, _ = _fetch_installations_map(serial_nos)
	dealer_map = _fetch_dealer_names_map([r.customer for r in serial_rows if r.customer])
	claims_map = _fetch_claims_by_serial(serial_nos)

	products = [
		_build_product_card(r, items_map, reg_map, inst_map, dealer_map, all_registered) for r in serial_rows
	]
	product_by_serial = {p["serial_no"]: p for p in products}

	# Fetch customer address from latest Warranty register (scoped to session email)
	default_address = ""
	if serial_nos:
		addr = frappe.db.get_value(
			"Warranty register",
			{"serial_no": ["in", serial_nos], "customer_email_address": ctx["user"]},
			"address_of_the_customer",
			order_by="creation desc",
		)
		default_address = (addr or "").strip()

	requests: list[dict[str, Any]] = []
	for sn, claims in claims_map.items():
		prod = product_by_serial.get(sn, {})
		for c in claims:
			requests.append(
				{
					**c,
					"product_name": prod.get("product_name") or sn,
					"item_code": prod.get("item_code") or "",
				}
			)
	requests.sort(key=lambda r: str(r.get("complaint_date") or r.get("created_on") or ""), reverse=True)

	return {
		"products": products,
		"requests": requests,
		"default_address": default_address,
		"actions": _summarize_action_flags(products),
	}


def create_customer_service_request(
	serial_no: str,
	description: str,
	contact_mobile: str = "",
	service_address: str = "",
	image_name: str = "",
	image_data: str = "",
) -> dict[str, Any]:
	"""Create a Warranty Claim service request for a verified customer-owned serial number."""
	import base64
	import os

	ctx = require_customer_access()
	serial_record = verify_customer_serial_ownership(serial_no, ctx["user"])

	clean_desc = (description or "").strip()
	if len(clean_desc) < 5:
		frappe.throw(
			_("Please describe the issue (at least 5 characters)."),
			frappe.ValidationError,
		)

	company = frappe.db.get_single_value("Global Defaults", "default_company")
	if not company:
		companies = frappe.get_all("Company", limit=1, pluck="name")
		company = companies[0] if companies else None
	if not company:
		frappe.throw(_("Company configuration is missing. Please contact support."))

	# Validate optional image before creating the claim
	file_bytes = None
	safe_filename = ""
	if image_name and image_data:
		ext = os.path.splitext(image_name.strip())[1].lower()
		if ext not in ALLOWED_IMAGE_EXTENSIONS:
			frappe.throw(
				_("Unsupported image format. Please upload a PNG, JPG, or WEBP image."),
				frappe.ValidationError,
			)
		raw_b64 = image_data.split(",", 1)[1] if "," in image_data else image_data
		try:
			file_bytes = base64.b64decode(raw_b64, validate=True)
		except Exception:
			frappe.throw(_("Invalid image upload data."), frappe.ValidationError)
		if len(file_bytes) > MAX_SERVICE_IMAGE_BYTES:
			frappe.throw(_("Image must be 5 MB or smaller."), frappe.ValidationError)
		safe_filename = os.path.basename(image_name.strip())

	customer_name = _get_or_create_end_customer(ctx["user"], serial_record.name)
	user_full_name = frappe.db.get_value("User", ctx["user"], "full_name") or ctx["user"]
	safe_html_desc = frappe.utils.escape_html(clean_desc).replace("\n", "<br>")

	claim = frappe.get_doc(
		{
			"doctype": "Warranty Claim",
			"company": company,
			"customer": customer_name,
			"serial_no": serial_record.name,
			"item_code": serial_record.item_code,
			"item_name": serial_record.item_name,
			"warranty_expiry_date": serial_record.warranty_expiry_date,
			"amc_expiry_date": serial_record.amc_expiry_date,
			"complaint_date": today(),
			"status": "Open",
			"complaint": f"<p>{safe_html_desc}</p>",
			"contact_email": ctx["user"],
			"contact_mobile": (contact_mobile or "").strip(),
			"service_address": (service_address or "").strip(),
			"complaint_raised_by": user_full_name,
		}
	)
	claim.flags.ignore_permissions = True
	claim.insert(ignore_permissions=True)

	attachment_url = None
	if file_bytes and safe_filename:
		file_doc = frappe.get_doc(
			{
				"doctype": "File",
				"file_name": safe_filename,
				"attached_to_doctype": "Warranty Claim",
				"attached_to_name": claim.name,
				"content": file_bytes,
				"is_private": 1,
			}
		)
		file_doc.insert(ignore_permissions=True)
		attachment_url = file_doc.file_url

	return {
		"name": claim.name,
		"serial_no": claim.serial_no,
		"status": claim.status,
		"warranty_amc_status": claim.warranty_amc_status,
		"complaint_date": str(claim.complaint_date),
		"complaint_summary": clean_desc,
		"attachment_url": attachment_url,
	}
