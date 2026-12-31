"""Serial Number & Product Traceability backend for Pixtron Admin Portal.

Strictly displays ONLY factual linked records. Never fabricates or infers
component-to-finished-product mappings from shared batch Stock Entries.
"""

from __future__ import annotations

from typing import Any

import frappe
from frappe.utils import today

from pixtron.portal.admin.auth import require_admin_access


def get_traceability_data(serial_no: str = "") -> dict[str, Any]:
	require_admin_access()
	serial_no = (serial_no or "").strip()

	recent_serials = frappe.get_all(
		"Serial No",
		filters={"item_code": ["not like", "RM-%"]},
		fields=["name", "item_code", "status", "customer"],
		order_by="name asc",
		limit=25,
	)

	if not serial_no:
		return {"serial_no": "", "found": False, "recent_serials": recent_serials}

	sn = frappe.db.get_value(
		"Serial No",
		serial_no,
		[
			"name",
			"item_code",
			"item_name",
			"status",
			"warehouse",
			"customer",
			"custom_customer_email",
			"warranty_period",
			"warranty_expiry_date",
			"posting_date",
			"creation",
		],
		as_dict=True,
	)
	if not sn:
		return {"serial_no": serial_no, "found": False, "recent_serials": recent_serials}

	timeline: list[dict[str, Any]] = []
	mfg_info: dict[str, Any] = {
		"work_order": None,
		"bom_no": None,
		"stock_entry": None,
		"component_mapping": "Component mapping unavailable",
		"components": [],
	}

	# Inspect Serial and Batch Bundle links for exact voucher history
	bundles = frappe.db.sql(
		"""
		SELECT sbb.voucher_type, sbb.voucher_no, sbb.type_of_transaction,
		       sbb.posting_datetime, sbb.warehouse
		FROM `tabSerial and Batch Entry` sbe
		JOIN `tabSerial and Batch Bundle` sbb ON sbb.name = sbe.parent
		WHERE sbe.serial_no = %s AND sbb.docstatus = 1
		ORDER BY sbb.posting_datetime ASC
		""",
		(sn.name,),
		as_dict=True,
	)
	for b in bundles:
		label = f"{b.voucher_type}: {b.voucher_no}"
		if b.voucher_type == "Stock Entry":
			se = frappe.db.get_value(
				"Stock Entry",
				b.voucher_no,
				["purpose", "work_order", "bom_no", "to_warehouse", "posting_date"],
				as_dict=True,
			)
			if se and se.purpose == "Manufacture":
				mfg_info["stock_entry"] = b.voucher_no
				mfg_info["work_order"] = se.work_order
				mfg_info["bom_no"] = se.bom_no
				timeline.append(
					{
						"date": str(se.posting_date or b.posting_datetime)[:10],
						"stage": "Manufactured",
						"ref": b.voucher_no,
						"detail": f"Work Order {se.work_order or 'N/A'} · BOM {se.bom_no or 'N/A'} · {se.to_warehouse or ''}",
						"color": "blue",
						"href": f"/app/stock-entry/{frappe.utils.quote(b.voucher_no)}",
					}
				)
		elif b.voucher_type == "Delivery Note":
			dn = frappe.db.get_value("Delivery Note", b.voucher_no, ["customer", "posting_date", "is_return"], as_dict=True)
			if dn:
				timeline.append(
					{
						"date": str(dn.posting_date or b.posting_datetime)[:10],
						"stage": "Dealer Return" if dn.is_return else "Delivered to Dealer",
						"ref": b.voucher_no,
						"detail": f"Customer/Dealer: {dn.customer}",
						"color": "red" if dn.is_return else "blue",
						"href": f"/app/delivery-note/{frappe.utils.quote(b.voucher_no)}",
					}
				)
		elif b.voucher_type == "Purchase Receipt":
			pr = frappe.db.get_value("Purchase Receipt", b.voucher_no, ["supplier", "posting_date"], as_dict=True)
			if pr:
				timeline.append(
					{
						"date": str(pr.posting_date or b.posting_datetime)[:10],
						"stage": "Component Received",
						"ref": b.voucher_no,
						"detail": f"Supplier: {pr.supplier}",
						"color": "blue",
						"href": f"/app/purchase-receipt/{frappe.utils.quote(b.voucher_no)}",
					}
				)

	# Dealer Sales Registration
	dsrs = []
	if frappe.db.exists("DocType", "Dealer Sales Registration"):
		dsrs = frappe.get_all(
			"Dealer Sales Registration",
			filters={"serial_number": sn.name, "docstatus": 1},
			fields=["name", "dealer_name", "customer_name", "purchase_date", "selling_price"],
		)
		for d in dsrs:
			timeline.append(
				{
					"date": str(d.purchase_date),
					"stage": "Sold by Dealer",
					"ref": d.name,
					"detail": f"{d.dealer_name} → {d.customer_name} (₹{d.selling_price:,.0f})",
					"color": "green",
					"href": f"/app/dealer-sales-registration/{frappe.utils.quote(d.name)}",
				}
			)

	# Warranty Registration
	wrs = frappe.get_all(
		"Warranty register",
		filters={"serial_no": sn.name},
		fields=["name", "enter_your_name", "customer_email_address", "purchase_date"],
	)
	for w in wrs:
		timeline.append(
			{
				"date": str(w.purchase_date or ""),
				"stage": "Warranty Registered",
				"ref": w.name,
				"detail": f"{w.enter_your_name} ({w.customer_email_address or 'N/A'})",
				"color": "green",
				"href": f"/app/warranty-register/{frappe.utils.quote(w.name)}",
			}
		)

	# Installations
	irs = frappe.get_all(
		"Installation Request",
		filters={"serial_number": sn.name},
		fields=["name", "customer_name", "status", "installation_date", "preferred_date"],
	)
	for ir in irs:
		timeline.append(
			{
				"date": str(ir.installation_date or ir.preferred_date or ""),
				"stage": f"Installation ({ir.status})",
				"ref": ir.name,
				"detail": f"Customer: {ir.customer_name}",
				"color": "green" if ir.status == "Completed" else "orange",
				"href": f"/app/installation-request/{frappe.utils.quote(ir.name)}",
			}
		)
		comps = frappe.get_all("Installation Completion", filters={"request": ir.name}, fields=["name", "completed_on", "remark", "customer_rating"])
		for comp in comps:
			timeline.append(
				{
					"date": str(comp.completed_on)[:10] if comp.completed_on else "",
					"stage": "Installation Completed",
					"ref": comp.name,
					"detail": f"Remark: {comp.remark or '—'}" + (f" · Rating: {round(comp.customer_rating * 5, 1)}/5" if comp.customer_rating else ""),
					"color": "green",
					"href": f"/app/installation-completion/{frappe.utils.quote(comp.name)}",
				}
			)

	# Warranty Claims
	claims = frappe.get_all(
		"Warranty Claim",
		filters={"serial_no": sn.name},
		fields=["name", "status", "complaint_date", "resolution_date", "warranty_amc_status"],
	)
	for c in claims:
		timeline.append(
			{
				"date": str(c.complaint_date or ""),
				"stage": f"Warranty Claim ({c.status})",
				"ref": c.name,
				"detail": f"{c.warranty_amc_status or 'Warranty'}",
				"color": "green" if c.status == "Closed" else "red",
				"href": f"/app/warranty-claim/{frappe.utils.quote(c.name)}",
			}
		)

	# Quality Inspection (if any exact serial link exists)
	qis = frappe.get_all(
		"Quality Inspection",
		filters={"item_serial_no": sn.name},
		fields=["name", "status", "report_date", "inspection_type"],
	)
	for q in qis:
		timeline.append(
			{
				"date": str(q.report_date or ""),
				"stage": f"Quality Inspection ({q.status})",
				"ref": q.name,
				"detail": q.inspection_type or "",
				"color": "green" if q.status == "Accepted" else "red",
				"href": f"/app/quality-inspection/{frappe.utils.quote(q.name)}",
			}
		)

	timeline.sort(key=lambda e: e.get("date") or "")

	# Explicit truthful note about component serial mapping
	mfg_info["component_mapping"] = (
		"Component mapping unavailable — finished-product serials are not individually linked to consumed component serials in batch Manufacture Stock Entries."
	)

	w_status = "Unknown"
	if sn.warranty_expiry_date:
		w_status = "Active" if str(sn.warranty_expiry_date) >= today() else "Expired"
	elif not wrs:
		w_status = "Not Registered"

	return {
		"serial_no": sn.name,
		"found": True,
		"serial": sn,
		"warranty_status": w_status,
		"mfg_info": mfg_info,
		"timeline": timeline,
		"recent_serials": recent_serials,
	}
