"""Supplier and component analytics backend for Pixtron Admin Portal."""

from __future__ import annotations

from typing import Any

import frappe
from frappe.utils import flt

from pixtron.portal.admin.auth import require_admin_access

CATEGORIES = [
	("Open Cell Panel", ["panel", "open cell", "display"]),
	("Mainboard", ["mainboard", "motherboard", "pcb"]),
	("Power Supply Board", ["power", "psu", "supply"]),
	("LED Strips", ["led", "backlight"]),
	("Speakers", ["speaker", "audio"]),
	("Cabinet", ["cabinet", "body", "housing", "bezel"]),
]


def _classify_component(name: str) -> str:
	low = (name or "").lower()
	for label, keywords in CATEGORIES:
		if any(kw in low for kw in keywords):
			return label
	return "Other components"


def get_suppliers_data() -> dict[str, Any]:
	require_admin_access()

	suppliers = frappe.get_all("Supplier", fields=["name", "supplier_name", "supplier_group", "disabled"], order_by="supplier_name asc")
	pos = frappe.get_all("Purchase Order", filters={"docstatus": 1}, fields=["name", "supplier", "transaction_date", "grand_total", "status"], order_by="transaction_date desc", limit=25)
	prs = frappe.get_all("Purchase Receipt", filters={"docstatus": 1}, fields=["name", "supplier", "posting_date", "grand_total", "status"], order_by="posting_date desc", limit=25)
	pis = frappe.get_all("Purchase Invoice", filters={"docstatus": 1}, fields=["name", "supplier", "posting_date", "grand_total", "outstanding_amount", "status"], order_by="posting_date desc", limit=25)

	sup_stats = frappe.db.sql(
		"""
		SELECT supplier,
		       COUNT(*) AS invoice_count,
		       COALESCE(SUM(base_grand_total), 0) AS total_purchase,
		       COALESCE(SUM(outstanding_amount), 0) AS outstanding
		FROM `tabPurchase Invoice`
		WHERE docstatus = 1
		GROUP BY supplier
		""",
		as_dict=True,
	)
	stat_map = {r.supplier: r for r in sup_stats}

	# Rejected qty on Purchase Receipts (only actual recorded rejected_qty)
	rej_rows = frappe.db.sql(
		"""
		SELECT pr.supplier, COALESCE(SUM(pri.rejected_qty), 0) AS rej_qty, COALESCE(SUM(pri.qty), 0) AS total_qty
		FROM `tabPurchase Receipt` pr
		JOIN `tabPurchase Receipt Item` pri ON pri.parent = pr.name
		WHERE pr.docstatus = 1
		GROUP BY pr.supplier
		""",
		as_dict=True,
	)
	rej_map = {r.supplier: r for r in rej_rows}

	supplier_rows = []
	for s in suppliers:
		st = stat_map.get(s.name, {})
		rj = rej_map.get(s.name, {})
		total_q = flt(rj.get("total_qty"))
		rej_q = flt(rj.get("rej_qty"))
		supplier_rows.append(
			{
				"name": s.name,
				"supplier_name": s.supplier_name,
				"supplier_group": s.supplier_group or "—",
				"total_purchase": round(flt(st.get("total_purchase")), 2),
				"outstanding": round(flt(st.get("outstanding")), 2),
				"invoice_count": int(st.get("invoice_count") or 0),
				"received_qty": total_q,
				"rejected_qty": rej_q,
				"defect_rate": round((rej_q / total_q) * 100, 2) if total_q > 0 else None,
			}
		)

	# Component purchase history & category grouping
	comp_rows = frappe.db.sql(
		"""
		SELECT pri.item_code, pri.item_name, pr.supplier,
		       COALESCE(SUM(pri.qty), 0) AS qty,
		       COALESCE(AVG(pri.base_rate), 0) AS avg_rate,
		       COALESCE(SUM(pri.base_amount), 0) AS amount,
		       COALESCE(SUM(pri.rejected_qty), 0) AS rejected_qty
		FROM `tabPurchase Receipt` pr
		JOIN `tabPurchase Receipt Item` pri ON pri.parent = pr.name
		WHERE pr.docstatus = 1
		GROUP BY pri.item_code, pri.item_name, pr.supplier
		ORDER BY amount DESC
		LIMIT 40
		""",
		as_dict=True,
	)
	cat_totals: dict[str, dict[str, Any]] = {}
	for r in comp_rows:
		cat = _classify_component(f"{r.item_code} {r.item_name}")
		r["category"] = cat
		if cat not in cat_totals:
			cat_totals[cat] = {"category": cat, "qty": 0.0, "amount": 0.0}
		cat_totals[cat]["qty"] += flt(r.qty)
		cat_totals[cat]["amount"] += flt(r.amount)

	return {
		"summary": {
			"total_suppliers": len(suppliers),
			"total_pos": len(pos),
			"total_prs": len(prs),
			"total_purchased": round(sum(r["total_purchase"] for r in supplier_rows), 2),
			"outstanding": round(sum(r["outstanding"] for r in supplier_rows), 2),
			"total_rejected": sum(r["rejected_qty"] for r in supplier_rows),
		},
		"suppliers": supplier_rows,
		"components": comp_rows,
		"categories": sorted(cat_totals.values(), key=lambda x: x["amount"], reverse=True),
		"purchase_orders": pos,
		"purchase_receipts": prs,
		"purchase_invoices": pis,
		"traceability_note": "Supplier failure/defect rates reflect recorded Purchase Receipt rejected quantities only. Field component failure attribution requires serial-level component-to-TV mapping.",
	}
