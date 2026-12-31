"""Backend business logic for the Pixtron Dealer Self-Service Portal.

All functions strictly derive dealer identity from ``frappe.session.user`` via
``pixtron.portal.auth.require_dealer_access`` and verify ownership on every request.
No BOMs, manufacturing costs, supplier details, or other dealers' records are ever exposed.
"""

from __future__ import annotations

import base64
import csv
import io
import os
from collections import defaultdict
from typing import Any

import frappe
from frappe import _
from frappe.utils import add_months, cint, date_diff, flt, getdate, today

from pixtron.portal.auth import require_dealer_access, verify_dealer_serial_ownership
from pixtron.portal.customer import calculate_warranty_info

ALLOWED_INVOICE_EXTS = (".pdf", ".png", ".jpg", ".jpeg", ".webp")
MAX_INVOICE_BYTES = 5 * 1024 * 1024  # 5 MB


def _fetch_dealer_bundle_map(dealer_customers: list[str]) -> dict[str, dict[str, Any]]:
	"""Map serial_no -> latest submitted Delivery Note / Return info for authorized dealers."""
	if not dealer_customers:
		return {}

	SBE = frappe.qb.DocType("Serial and Batch Entry")
	SBB = frappe.qb.DocType("Serial and Batch Bundle")
	DN = frappe.qb.DocType("Delivery Note")

	rows = (
		frappe.qb.from_(SBE)
		.join(SBB)
		.on(SBB.name == SBE.parent)
		.join(DN)
		.on(DN.name == SBB.voucher_no)
		.select(
			SBE.serial_no,
			DN.name.as_("delivery_note"),
			DN.customer.as_("dealer"),
			DN.posting_date,
			DN.is_return,
			SBB.type_of_transaction,
			SBB.posting_datetime,
		)
		.where(SBB.voucher_type == "Delivery Note")
		.where(SBB.docstatus == 1)
		.where(DN.docstatus == 1)
		.where(DN.customer.isin(dealer_customers))
		.orderby(SBB.posting_datetime, order=frappe.qb.desc)
		.run(as_dict=True)
	)

	result: dict[str, dict[str, Any]] = {}
	for r in rows:
		# Latest submitted transaction wins (return overrides earlier outward delivery)
		if r.serial_no not in result:
			result[r.serial_no] = {
				"delivery_note": r.delivery_note,
				"dealer": r.dealer,
				"received_date": str(r.posting_date) if r.posting_date else None,
				"is_returned": bool(r.is_return) or r.type_of_transaction == "Inward",
				"posting_datetime": str(r.posting_datetime) if r.posting_datetime else None,
			}
	return result


def _fetch_dealer_sales_map(dealer_customers: list[str]) -> dict[str, dict[str, Any]]:
	"""Return latest active (submitted) Dealer Sales Registration per serial for these dealers."""
	if not dealer_customers:
		return {}
	rows = frappe.get_all(
		"Dealer Sales Registration",
		filters={"dealer": ["in", dealer_customers], "docstatus": 1},
		fields=[
			"name",
			"dealer",
			"dealer_name",
			"serial_number",
			"item_code",
			"product_name",
			"delivery_note",
			"customer_name",
			"mobile_number",
			"customer_email",
			"address",
			"purchase_date",
			"selling_price",
			"invoice_number",
			"invoice_attachment",
			"remarks",
			"warranty_registration",
			"warranty_status",
			"creation",
		],
		order_by="purchase_date desc, creation desc",
	)
	out: dict[str, dict[str, Any]] = {}
	for r in rows:
		if r.serial_number not in out:
			out[r.serial_number] = r
	return out


def _fetch_warranty_reg_map(serial_nos: list[str]) -> dict[str, dict[str, Any]]:
	"""Return latest Warranty register record per serial (batched)."""
	if not serial_nos:
		return {}
	rows = frappe.get_all(
		"Warranty register",
		filters={"serial_no": ["in", serial_nos]},
		fields=[
			"name",
			"serial_no",
			"enter_your_name",
			"customer_email_address",
			"address_of_the_customer",
			"purchase_date",
			"creation",
		],
		order_by="creation desc",
	)
	out: dict[str, dict[str, Any]] = {}
	for r in rows:
		if r.serial_no not in out:
			out[r.serial_no] = r
	return out


def _fetch_items_map(item_codes: list[str]) -> dict[str, dict[str, Any]]:
	unique = list(dict.fromkeys(c for c in item_codes if c))
	if not unique:
		return {}
	rows = frappe.get_all(
		"Item",
		filters={"name": ["in", unique]},
		fields=["name", "item_name", "image", "warranty_period"],
	)
	return {r.name: r for r in rows}


def _fetch_dealer_inventory_rows(dealer_customers: list[str]) -> list[dict[str, Any]]:
	"""Assemble unified, strictly authorized inventory rows for the dealer."""
	if not dealer_customers:
		return []

	bundle_map = _fetch_dealer_bundle_map(dealer_customers)
	serial_from_serials = frappe.get_all(
		"Serial No",
		filters={"customer": ["in", dealer_customers]},
		fields=[
			"name",
			"item_code",
			"item_name",
			"status",
			"customer",
			"custom_customer_email",
			"warranty_period",
			"warranty_expiry_date",
			"posting_date",
		],
	)
	serial_map = {s.name: s for s in serial_from_serials}

	# Include any returned serials whose Serial No.customer was cleared by a Delivery Note return
	missing_bundle_sns = [sn for sn in bundle_map if sn not in serial_map]
	if missing_bundle_sns:
		extra = frappe.get_all(
			"Serial No",
			filters={"name": ["in", missing_bundle_sns]},
			fields=[
				"name",
				"item_code",
				"item_name",
				"status",
				"customer",
				"custom_customer_email",
				"warranty_period",
				"warranty_expiry_date",
				"posting_date",
			],
		)
		for s in extra:
			# Double-check ownership via bundle_map
			if s.name in bundle_map and bundle_map[s.name]["dealer"] in dealer_customers:
				serial_map[s.name] = s

	all_serials = sorted(serial_map.keys())
	if not all_serials:
		return []

	items_map = _fetch_items_map([serial_map[sn].item_code for sn in all_serials])
	sales_map = _fetch_dealer_sales_map(dealer_customers)
	wr_map = _fetch_warranty_reg_map(all_serials)
	today_dt = getdate(today())

	inventory: list[dict[str, Any]] = []
	for sn in all_serials:
		s = serial_map[sn]
		item = items_map.get(s.item_code, {})
		bundle = bundle_map.get(sn)
		sale = sales_map.get(sn)
		wr = wr_map.get(sn)

		is_returned = bool(bundle and bundle.get("is_returned"))
		is_legacy_sale = bool(wr and not sale)
		is_sold = bool(sale or is_legacy_sale)

		if is_returned:
			inv_status = "Returned"
		elif is_sold:
			inv_status = "Sold"
		elif s.status == "Delivered":
			inv_status = "Available"
		else:
			inv_status = "Returned" if s.status == "Active" else (s.status or "Unavailable")

		received_date = (bundle or {}).get("received_date") or (str(s.posting_date) if s.posting_date else None)
		stock_ageing_days = None
		if received_date and inv_status == "Available":
			try:
				stock_ageing_days = max(date_diff(today_dt, getdate(received_date)), 0)
			except Exception:
				stock_ageing_days = None

		purchase_date = (
			str(sale.purchase_date) if sale and sale.purchase_date else (str(wr.purchase_date) if wr and wr.purchase_date else None)
		)

		warranty_info = calculate_warranty_info(
			warranty_expiry_date=s.warranty_expiry_date,
			warranty_period=s.warranty_period or item.get("warranty_period"),
			purchase_date=purchase_date,
			has_registration=bool(wr),
		)
		if not wr and inv_status == "Sold":
			warranty_status = "Registration Pending"
			warranty_color = "orange"
		elif not wr:
			warranty_status = "Registration Pending" if inv_status == "Available" else "Unknown"
			warranty_color = "grey"
		else:
			warranty_status = warranty_info["status"]
			warranty_color = warranty_info["color"]

		# Conditional action flags enforced on both frontend and backend
		can_register_sale = inv_status == "Available"
		can_register_warranty = (
			inv_status == "Sold"
			and not wr
			and warranty_status != "Expired"
			and bool(sale)
		)
		can_view_sale = bool(sale or is_legacy_sale)
		can_view_warranty = bool(wr)

		inventory.append(
			{
				"serial_no": sn,
				"item_code": s.item_code,
				"product_name": s.item_name or item.get("item_name") or s.item_code,
				"image": item.get("image") or None,
				"dealer": (bundle or {}).get("dealer") or s.customer,
				"delivery_note": (bundle or {}).get("delivery_note"),
				"received_date": received_date,
				"stock_ageing_days": stock_ageing_days,
				"inventory_status": inv_status,
				"is_legacy_sale": is_legacy_sale,
				"sale_id": sale.name if sale else None,
				"purchase_date": purchase_date,
				"selling_price": flt(sale.selling_price) if sale else None,
				"invoice_number": sale.invoice_number if sale else None,
				"customer_name": (sale.customer_name if sale else (wr.enter_your_name if wr else None)),
				"warranty_reg_id": wr.name if wr else None,
				"warranty_status": warranty_status,
				"warranty_color": warranty_color,
				"warranty_expiry_date": warranty_info["expiry_date"],
				"warranty_remaining_days": warranty_info["remaining_days"],
				"warranty_duration_days": warranty_info["duration_days"],
				"can_register_sale": can_register_sale,
				"can_register_warranty": can_register_warranty,
				"can_view_sale": can_view_sale,
				"can_view_warranty": can_view_warranty,
			}
		)

	return inventory


def _mask_phone(phone: str | None) -> str:
	if not phone:
		return ""
	digits = "".join(ch for ch in phone if ch.isdigit())
	if len(digits) <= 4:
		return phone
	return f"{'*' * (len(digits) - 4)}{digits[-4:]}"


def _build_monthly_series(sales: list[dict[str, Any]], months: int = 6) -> list[dict[str, Any]]:
	"""Aggregate sold units & recorded revenue by YYYY-MM for the last ``months`` months."""
	today_dt = getdate(today())
	buckets: dict[str, dict[str, Any]] = {}
	keys: list[str] = []
	for offset in range(months - 1, -1, -1):
		dt = add_months(today_dt, -offset)
		key = dt.strftime("%Y-%m")
		keys.append(key)
		buckets[key] = {"month": key, "label": dt.strftime("%b %Y"), "units": 0, "revenue": 0.0}

	for row in sales:
		pdate = row.get("purchase_date")
		if not pdate:
			continue
		key = str(pdate)[:7]
		if key in buckets:
			buckets[key]["units"] += 1
			if row.get("selling_price") is not None:
				buckets[key]["revenue"] += flt(row["selling_price"])

	return [buckets[k] for k in keys]


def _build_product_sales_series(sales: list[dict[str, Any]]) -> list[dict[str, Any]]:
	counts: dict[str, dict[str, Any]] = {}
	for row in sales:
		key = row.get("item_code") or "Unknown"
		if key not in counts:
			counts[key] = {
				"item_code": key,
				"product_name": row.get("product_name") or key,
				"units": 0,
				"revenue": 0.0,
			}
		counts[key]["units"] += 1
		if row.get("selling_price") is not None:
			counts[key]["revenue"] += flt(row["selling_price"])
	return sorted(counts.values(), key=lambda x: x["units"], reverse=True)


def get_dealer_dashboard_data() -> dict[str, Any]:
	"""Return aggregated Dealer Dashboard metrics, charts, and recent activity."""
	ctx = require_dealer_access()
	inventory = _fetch_dealer_inventory_rows(ctx["dealer_customers"])

	total_received = sum(1 for r in inventory if r["inventory_status"] != "Returned")
	available = [r for r in inventory if r["inventory_status"] == "Available"]
	sold = [r for r in inventory if r["inventory_status"] == "Sold"]
	warranty_registered = [r for r in sold if r["warranty_reg_id"]]
	pending_warranty = [r for r in sold if not r["warranty_reg_id"]]

	current_month = today()[:7]
	month_revenue = sum(
		flt(r["selling_price"])
		for r in sold
		if r["purchase_date"] and str(r["purchase_date"])[:7] == current_month and r["selling_price"] is not None
	)
	has_incomplete_revenue = any(r["selling_price"] is None for r in sold)

	recent_sales = sorted(
		sold,
		key=lambda r: str(r["purchase_date"] or ""),
		reverse=True,
	)[:6]
	recent_received = sorted(
		[r for r in inventory if r["received_date"]],
		key=lambda r: str(r["received_date"] or ""),
		reverse=True,
	)[:6]

	return {
		"summary": {
			"total_received": total_received,
			"available_stock": len(available),
			"total_sold": len(sold),
			"warranty_registered": len(warranty_registered),
			"pending_warranties": len(pending_warranty),
			"current_month_revenue": round(month_revenue, 2),
			"returned_count": sum(1 for r in inventory if r["inventory_status"] == "Returned"),
			"has_incomplete_revenue": has_incomplete_revenue,
		},
		"charts": {
			"monthly_sales": _build_monthly_series(sold, 6),
			"product_sales": _build_product_sales_series(sold),
		},
		"recent_sales": recent_sales,
		"recent_received": recent_received,
		"pending_warranty_items": pending_warranty[:5],
		"dealer_customers": ctx["dealer_customers"],
	}


def get_dealer_inventory_data(
	search: str = "",
	item_code: str = "",
	status: str = "",
	from_date: str = "",
	to_date: str = "",
	sort_by: str = "received_desc",
	page: int = 1,
	page_size: int = 20,
) -> dict[str, Any]:
	"""Return filtered, sorted, paginated inventory for the authenticated dealer."""
	ctx = require_dealer_access()
	rows = _fetch_dealer_inventory_rows(ctx["dealer_customers"])

	all_items = sorted(
		{(r["item_code"], r["product_name"]) for r in rows},
		key=lambda x: x[1],
	)

	q = (search or "").strip().lower()
	if q:
		rows = [
			r for r in rows
			if q in (r["serial_no"] or "").lower()
			or q in (r["product_name"] or "").lower()
			or q in (r["item_code"] or "").lower()
			or q in (r["delivery_note"] or "").lower()
		]

	if item_code:
		rows = [r for r in rows if r["item_code"] == item_code]
	if status:
		rows = [r for r in rows if r["inventory_status"] == status]
	if from_date:
		rows = [r for r in rows if r["received_date"] and str(r["received_date"]) >= str(from_date)]
	if to_date:
		rows = [r for r in rows if r["received_date"] and str(r["received_date"]) <= str(to_date)]

	if sort_by == "serial_asc":
		rows.sort(key=lambda r: r["serial_no"])
	elif sort_by == "ageing_desc":
		rows.sort(key=lambda r: r["stock_ageing_days"] if r["stock_ageing_days"] is not None else -1, reverse=True)
	elif sort_by == "status_asc":
		rows.sort(key=lambda r: (r["inventory_status"], r["serial_no"]))
	else:
		rows.sort(key=lambda r: (str(r["received_date"] or ""), r["serial_no"]), reverse=True)

	page = max(cint(page) or 1, 1)
	page_size = min(max(cint(page_size) or 20, 1), 100)
	total = len(rows)
	total_pages = max((total + page_size - 1) // page_size, 1)
	page = min(page, total_pages)
	start = (page - 1) * page_size

	return {
		"items": rows[start : start + page_size],
		"total": total,
		"page": page,
		"page_size": page_size,
		"total_pages": total_pages,
		"product_options": [{"item_code": c, "product_name": n} for c, n in all_items],
	}


def get_dealer_product_details_data(serial_no: str) -> dict[str, Any]:
	"""Return dealer-safe product details for a serial owned by the authenticated dealer."""
	ctx = require_dealer_access()
	verify_dealer_serial_ownership(serial_no, ctx["user"])
	rows = _fetch_dealer_inventory_rows(ctx["dealer_customers"])
	match = next((r for r in rows if r["serial_no"] == serial_no.strip()), None)
	if not match:
		frappe.throw(_("Product not found in your dealer inventory."), frappe.DoesNotExistError)
	return match


def get_available_serial_numbers_data(search: str = "") -> list[dict[str, Any]]:
	"""Return only Available (unsold, non-returned) serials owned by the authenticated dealer."""
	ctx = require_dealer_access()
	rows = _fetch_dealer_inventory_rows(ctx["dealer_customers"])
	avail = [r for r in rows if r["can_register_sale"]]
	q = (search or "").strip().lower()
	if q:
		avail = [
			r for r in avail
			if q in r["serial_no"].lower() or q in (r["product_name"] or "").lower() or q in (r["item_code"] or "").lower()
		]
	return avail


def register_dealer_sale_data(
	serial_no: str,
	customer_name: str,
	customer_email: str,
	mobile_number: str,
	purchase_date: str,
	selling_price: Any,
	address: str = "",
	invoice_number: str = "",
	remarks: str = "",
	invoice_file_name: str = "",
	invoice_file_data: str = "",
	register_warranty_now: Any = 0,
) -> dict[str, Any]:
	"""Create & submit a Dealer Sales Registration for an authorized available serial."""
	ctx = require_dealer_access()
	serial_record = verify_dealer_serial_ownership(serial_no, ctx["user"])

	# Resolve exact owning dealer Customer for this serial
	bundle_map = _fetch_dealer_bundle_map(ctx["dealer_customers"])
	owning_dealer = (bundle_map.get(serial_record.name) or {}).get("dealer") or serial_record.customer
	if owning_dealer not in ctx["dealer_customers"]:
		frappe.throw(_("Serial Number does not belong to your dealer account."), frappe.PermissionError)

	# Validate optional invoice attachment before creating records
	file_bytes = None
	safe_filename = ""
	if invoice_file_name and invoice_file_data:
		ext = os.path.splitext(invoice_file_name.strip())[1].lower()
		if ext not in ALLOWED_INVOICE_EXTS:
			frappe.throw(
				_("Unsupported invoice format. Allowed: PDF, PNG, JPG, WEBP."),
				frappe.ValidationError,
			)
		raw_b64 = invoice_file_data.split(",", 1)[1] if "," in invoice_file_data else invoice_file_data
		try:
			file_bytes = base64.b64decode(raw_b64, validate=True)
		except Exception:
			frappe.throw(_("Invalid invoice attachment data."), frappe.ValidationError)
		if len(file_bytes) > MAX_INVOICE_BYTES:
			frappe.throw(_("Invoice file must be 5 MB or smaller."), frappe.ValidationError)
		safe_filename = os.path.basename(invoice_file_name.strip())

	doc = frappe.get_doc(
		{
			"doctype": "Dealer Sales Registration",
			"dealer": owning_dealer,
			"registered_by": ctx["user"],
			"serial_number": serial_record.name,
			"customer_name": customer_name,
			"customer_email": customer_email,
			"mobile_number": mobile_number,
			"address": address,
			"purchase_date": purchase_date,
			"selling_price": flt(selling_price),
			"invoice_number": (invoice_number or "").strip(),
			"remarks": (remarks or "").strip(),
			"warranty_status": "Registration Pending",
		}
	)
	doc.flags.ignore_permissions = True
	doc.insert(ignore_permissions=True)
	doc.submit()

	if file_bytes and safe_filename:
		file_doc = frappe.get_doc(
			{
				"doctype": "File",
				"file_name": safe_filename,
				"attached_to_doctype": "Dealer Sales Registration",
				"attached_to_name": doc.name,
				"content": file_bytes,
				"is_private": 1,
			}
		)
		file_doc.insert(ignore_permissions=True)
		frappe.db.set_value(
			"Dealer Sales Registration",
			doc.name,
			"invoice_attachment",
			file_doc.file_url,
			update_modified=False,
		)

	warranty_result = None
	if cint(register_warranty_now):
		warranty_result = register_dealer_warranty_data(
			serial_no=doc.serial_number,
			purchase_date=str(doc.purchase_date),
		)

	return {
		"sale_id": doc.name,
		"serial_no": doc.serial_number,
		"product_name": doc.product_name,
		"customer_name": doc.customer_name,
		"purchase_date": str(doc.purchase_date),
		"selling_price": flt(doc.selling_price),
		"warranty_status": warranty_result["warranty_status"] if warranty_result else "Registration Pending",
		"warranty_reg_id": warranty_result["warranty_reg_id"] if warranty_result else None,
	}


def _ensure_end_customer_for_warranty(customer_name: str, customer_email: str, serial_no: str) -> None:
	"""Pre-create end-customer record safely so Warranty register.after_insert() won't hit perm errors."""
	if not frappe.db.exists("Customer", {"customer_name": customer_name}):
		cust = frappe.get_doc(
			{
				"doctype": "Customer",
				"customer_name": customer_name,
				"customer_type": "Individual",
				"custom_is_dealer": 0,
				"custom_purchased_product_sn": serial_no,
				"email_id": customer_email,
			}
		)
		cust.insert(ignore_permissions=True)


def register_dealer_warranty_data(serial_no: str, purchase_date: str | None = None) -> dict[str, Any]:
	"""Register end-customer warranty reusing existing Warranty register DocType."""
	ctx = require_dealer_access()
	verify_dealer_serial_ownership(serial_no, ctx["user"])

	sales_map = _fetch_dealer_sales_map(ctx["dealer_customers"])
	sale = sales_map.get(serial_no.strip())
	if not sale:
		frappe.throw(
			_("Please register the customer sale before registering warranty for {0}.").format(serial_no),
			frappe.ValidationError,
		)

	existing_wr = frappe.db.exists("Warranty register", {"serial_no": sale.serial_number})
	if existing_wr:
		frappe.throw(
			_("Warranty is already registered for {0} ({1}).").format(sale.serial_number, existing_wr),
			frappe.DuplicateEntryError,
		)

	# Ensure Customer exists cleanly before Warranty register inserts
	_ensure_end_customer_for_warranty(sale.customer_name, sale.customer_email, sale.serial_number)

	actual_purchase_date = str(purchase_date or sale.purchase_date)
	wr = frappe.get_doc(
		{
			"doctype": "Warranty register",
			"enter_your_name": sale.customer_name,
			"serial_no": sale.serial_number,
			"warrenty_status": "Delivered",
			"address_of_the_customer": sale.address or "",
			"customer_email_address": sale.customer_email,
			"purchase_date": actual_purchase_date,
		}
	)
	wr.flags.ignore_permissions = True
	wr.insert(ignore_permissions=True)

	# Compute resulting warranty status & link back to Dealer Sales Registration
	serial_info = frappe.db.get_value(
		"Serial No",
		sale.serial_number,
		["warranty_expiry_date", "warranty_period"],
		as_dict=True,
	)
	w_info = calculate_warranty_info(
		warranty_expiry_date=serial_info.warranty_expiry_date if serial_info else None,
		warranty_period=serial_info.warranty_period if serial_info else None,
		purchase_date=actual_purchase_date,
		has_registration=True,
	)

	frappe.db.set_value(
		"Dealer Sales Registration",
		sale.name,
		{
			"warranty_registration": wr.name,
			"warranty_status": w_info["status"],
		},
		update_modified=False,
	)

	return {
		"warranty_reg_id": wr.name,
		"sale_id": sale.name,
		"serial_no": sale.serial_number,
		"warranty_status": w_info["status"],
		"warranty_expiry_date": w_info["expiry_date"],
	}


def get_pending_warranties_data() -> list[dict[str, Any]]:
	"""Return sold dealer products that do not yet have a Warranty register record."""
	ctx = require_dealer_access()
	rows = _fetch_dealer_inventory_rows(ctx["dealer_customers"])
	return [r for r in rows if r["can_register_warranty"]]


def get_dealer_sales_history_data(
	search: str = "",
	item_code: str = "",
	warranty_status: str = "",
	from_date: str = "",
	to_date: str = "",
	page: int = 1,
	page_size: int = 20,
) -> dict[str, Any]:
	"""Return authorized dealer sales history (both new DSR and clearly marked legacy sales)."""
	ctx = require_dealer_access()
	inv = _fetch_dealer_inventory_rows(ctx["dealer_customers"])
	sales_map = _fetch_dealer_sales_map(ctx["dealer_customers"])
	sold = [r for r in inv if r["inventory_status"] == "Sold"]

	all_items = sorted({(r["item_code"], r["product_name"]) for r in sold}, key=lambda x: x[1])

	rows: list[dict[str, Any]] = []
	for r in sold:
		dsr = sales_map.get(r["serial_no"])
		rows.append(
			{
				"sale_id": dsr.name if dsr else None,
				"is_legacy": not bool(dsr),
				"serial_no": r["serial_no"],
				"item_code": r["item_code"],
				"product_name": r["product_name"],
				"customer_name": r["customer_name"] or "—",
				"purchase_date": r["purchase_date"],
				"selling_price": r["selling_price"],
				"invoice_number": dsr.invoice_number if dsr else None,
				"has_invoice": bool(dsr and dsr.invoice_attachment),
				"warranty_reg_id": r["warranty_reg_id"],
				"warranty_status": r["warranty_status"],
				"warranty_color": r["warranty_color"],
				"can_register_warranty": r["can_register_warranty"],
			}
		)

	q = (search or "").strip().lower()
	if q:
		rows = [
			r for r in rows
			if q in (r["serial_no"] or "").lower()
			or q in (r["product_name"] or "").lower()
			or q in (r["customer_name"] or "").lower()
			or q in (r["sale_id"] or "").lower()
			or q in (r["invoice_number"] or "").lower()
		]
	if item_code:
		rows = [r for r in rows if r["item_code"] == item_code]
	if warranty_status:
		rows = [r for r in rows if r["warranty_status"] == warranty_status]
	if from_date:
		rows = [r for r in rows if r["purchase_date"] and str(r["purchase_date"]) >= str(from_date)]
	if to_date:
		rows = [r for r in rows if r["purchase_date"] and str(r["purchase_date"]) <= str(to_date)]

	rows.sort(key=lambda r: (str(r["purchase_date"] or ""), r["serial_no"]), reverse=True)

	page = max(cint(page) or 1, 1)
	page_size = min(max(cint(page_size) or 20, 1), 100)
	total = len(rows)
	total_pages = max((total + page_size - 1) // page_size, 1)
	page = min(page, total_pages)
	start = (page - 1) * page_size

	return {
		"items": rows[start : start + page_size],
		"total": total,
		"page": page,
		"page_size": page_size,
		"total_pages": total_pages,
		"product_options": [{"item_code": c, "product_name": n} for c, n in all_items],
	}


def get_dealer_sale_details_data(sale_id: str) -> dict[str, Any]:
	"""Return authorized Dealer Sales Registration details (with masked customer mobile)."""
	ctx = require_dealer_access()
	sale = frappe.db.get_value(
		"Dealer Sales Registration",
		sale_id,
		[
			"name",
			"dealer",
			"dealer_name",
			"serial_number",
			"item_code",
			"product_name",
			"delivery_note",
			"customer_name",
			"mobile_number",
			"customer_email",
			"address",
			"purchase_date",
			"selling_price",
			"invoice_number",
			"invoice_attachment",
			"remarks",
			"warranty_registration",
			"warranty_status",
			"docstatus",
		],
		as_dict=True,
	)
	if not sale:
		frappe.throw(_("Sale record not found."), frappe.DoesNotExistError)
	if sale.dealer not in ctx["dealer_customers"]:
		frappe.throw(_("You do not have permission to view this sale."), frappe.PermissionError)

	return {
		"sale_id": sale.name,
		"dealer_name": sale.dealer_name,
		"serial_no": sale.serial_number,
		"item_code": sale.item_code,
		"product_name": sale.product_name,
		"delivery_note": sale.delivery_note,
		"customer_name": sale.customer_name,
		"mobile_masked": _mask_phone(sale.mobile_number),
		"customer_email": sale.customer_email,
		"purchase_date": str(sale.purchase_date) if sale.purchase_date else None,
		"selling_price": flt(sale.selling_price),
		"invoice_number": sale.invoice_number,
		"has_invoice": bool(sale.invoice_attachment),
		"invoice_url": f"/api/method/pixtron.portal.api.download_dealer_invoice?sale_id={frappe.utils.quote(sale.name)}"
		if sale.invoice_attachment
		else None,
		"remarks": sale.remarks,
		"warranty_registration": sale.warranty_registration,
		"warranty_status": sale.warranty_status,
	}


def get_dealer_invoice_file(sale_id: str) -> tuple[str, bytes]:
	"""Validate dealer ownership and return (filename, bytes) for private invoice download."""
	ctx = require_dealer_access()
	sale = frappe.db.get_value(
		"Dealer Sales Registration",
		sale_id,
		["name", "dealer", "invoice_attachment"],
		as_dict=True,
	)
	if not sale or not sale.invoice_attachment:
		frappe.throw(_("Invoice attachment not found."), frappe.DoesNotExistError)
	if sale.dealer not in ctx["dealer_customers"]:
		frappe.throw(_("You do not have permission to download this invoice."), frappe.PermissionError)

	file_doc = frappe.get_doc("File", {"file_url": sale.invoice_attachment})
	return file_doc.file_name, file_doc.get_content()


def get_dealer_performance_data() -> dict[str, Any]:
	"""Compute dealer sales analytics, revenue growth, stock ageing, and warranty completion."""
	ctx = require_dealer_access()
	inv = _fetch_dealer_inventory_rows(ctx["dealer_customers"])
	sold = [r for r in inv if r["inventory_status"] == "Sold"]
	available = [r for r in inv if r["inventory_status"] == "Available"]

	total_revenue = sum(flt(r["selling_price"]) for r in sold if r["selling_price"] is not None)
	has_incomplete_revenue = any(r["selling_price"] is None for r in sold)

	this_month = today()[:7]
	prev_month = add_months(getdate(today()), -1).strftime("%Y-%m")

	current_month_sales = sum(1 for r in sold if r["purchase_date"] and str(r["purchase_date"])[:7] == this_month)
	previous_month_sales = sum(1 for r in sold if r["purchase_date"] and str(r["purchase_date"])[:7] == prev_month)
	current_month_revenue = sum(
		flt(r["selling_price"])
		for r in sold
		if r["purchase_date"] and str(r["purchase_date"])[:7] == this_month and r["selling_price"] is not None
	)

	if previous_month_sales > 0:
		growth_pct = round(((current_month_sales - previous_month_sales) / previous_month_sales) * 100, 1)
	else:
		growth_pct = None

	registered_count = sum(1 for r in sold if r["warranty_reg_id"])
	warranty_pct = round((registered_count / len(sold)) * 100, 1) if sold else 0.0

	# Stock ageing buckets for Available stock
	ageing = {"0–30 days": 0, "31–60 days": 0, "61–90 days": 0, "90+ days": 0}
	for r in available:
		d = r["stock_ageing_days"] or 0
		if d <= 30:
			ageing["0–30 days"] += 1
		elif d <= 60:
			ageing["31–60 days"] += 1
		elif d <= 90:
			ageing["61–90 days"] += 1
		else:
			ageing["90+ days"] += 1

	return {
		"summary": {
			"total_sold": len(sold),
			"total_revenue": round(total_revenue, 2),
			"has_incomplete_revenue": has_incomplete_revenue,
			"current_month_sales": current_month_sales,
			"current_month_revenue": round(current_month_revenue, 2),
			"previous_month_sales": previous_month_sales,
			"monthly_growth_pct": growth_pct,
			"available_stock": len(available),
			"warranty_registered": registered_count,
			"warranty_pending": len(sold) - registered_count,
			"warranty_completion_pct": warranty_pct,
		},
		"charts": {
			"monthly_sales": _build_monthly_series(sold, 6),
			"product_sales": _build_product_sales_series(sold),
			"inventory_split": {"sold": len(sold), "available": len(available)},
			"warranty_split": {"registered": registered_count, "pending": len(sold) - registered_count},
		},
		"stock_ageing": [{"bucket": k, "count": v} for k, v in ageing.items()],
	}


def build_inventory_csv(**filters) -> str:
	data = get_dealer_inventory_data(**filters, page=1, page_size=100)
	buf = io.StringIO()
	writer = csv.writer(buf)
	writer.writerow([
		"Serial Number",
		"Item Code",
		"Product Name",
		"Delivery Note",
		"Received Date",
		"Stock Ageing (Days)",
		"Inventory Status",
		"Warranty Status",
	])
	for r in data["items"]:
		writer.writerow([
			r["serial_no"],
			r["item_code"],
			r["product_name"],
			r["delivery_note"] or "",
			r["received_date"] or "",
			r["stock_ageing_days"] if r["stock_ageing_days"] is not None else "",
			r["inventory_status"],
			r["warranty_status"],
		])
	return buf.getvalue()


def build_sales_csv(**filters) -> str:
	data = get_dealer_sales_history_data(**filters, page=1, page_size=100)
	buf = io.StringIO()
	writer = csv.writer(buf)
	writer.writerow([
		"Sale ID",
		"Type",
		"Serial Number",
		"Product Name",
		"Customer Name",
		"Purchase Date",
		"Selling Price",
		"Invoice Number",
		"Warranty Status",
	])
	for r in data["items"]:
		writer.writerow([
			r["sale_id"] or "Legacy",
			"Legacy" if r["is_legacy"] else "Dealer Sale",
			r["serial_no"],
			r["product_name"],
			r["customer_name"],
			r["purchase_date"] or "",
			r["selling_price"] if r["selling_price"] is not None else "",
			r["invoice_number"] or "",
			r["warranty_status"],
		])
	return buf.getvalue()
