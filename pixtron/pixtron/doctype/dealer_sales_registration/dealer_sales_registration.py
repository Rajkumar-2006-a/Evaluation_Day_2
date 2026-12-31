"""Controller and strict server-side validations for Dealer Sales Registration.

Note: Dealer-to-customer sales are external retail transactions. Submitting this DocType
never creates ERPNext Sales Invoices, Stock Entries, Delivery Notes, or GL entries,
and never overwrites the original Pixtron-to-dealer delivery history.
"""

from __future__ import annotations

import re

import frappe
from frappe import _
from frappe.model.document import Document
from frappe.utils import flt, getdate, today, validate_email_address

PHONE_DIGITS_RE = re.compile(r"\D+")


class DealerSalesRegistration(Document):
	def validate(self):
		self._validate_and_populate_dealer()
		receipt = self._validate_and_populate_product()
		self._validate_customer_details()
		self._validate_sales_details(receipt.get("received_date"))
		self._prevent_duplicate_active_sale()

	def before_submit(self):
		# Row-level lock prevents concurrent duplicate sales submissions for the same serial
		frappe.db.sql(
			"SELECT name FROM `tabSerial No` WHERE name = %s FOR UPDATE",
			(self.serial_number,),
		)
		self._prevent_duplicate_active_sale()

	def before_cancel(self):
		# Prevent cancelling a sale while an active Warranty register record is linked
		if self.warranty_registration and frappe.db.exists("Warranty register", self.warranty_registration):
			frappe.throw(
				_(
					"Cannot cancel sale {0} because Warranty Registration {1} is already linked. "
					"Please resolve the linked warranty first."
				).format(self.name, self.warranty_registration)
			)

	def _validate_and_populate_dealer(self):
		if not self.dealer:
			frappe.throw(_("Dealer is required."), frappe.ValidationError)

		dealer_row = frappe.db.get_value(
			"Customer",
			self.dealer,
			["name", "customer_name", "custom_is_dealer", "disabled"],
			as_dict=True,
		)
		if not dealer_row or not dealer_row.custom_is_dealer:
			frappe.throw(_("Selected Customer is not an authorized Pixtron dealer."), frappe.ValidationError)
		if dealer_row.disabled:
			frappe.throw(_("Selected dealer account is disabled."), frappe.ValidationError)

		self.dealer_name = dealer_row.customer_name or dealer_row.name
		if not self.registered_by:
			self.registered_by = frappe.session.user

	def _validate_and_populate_product(self) -> dict:
		if not self.serial_number:
			frappe.throw(_("Serial Number is required."), frappe.ValidationError)

		serial = frappe.db.get_value(
			"Serial No",
			self.serial_number,
			["name", "item_code", "item_name", "status", "customer", "posting_date"],
			as_dict=True,
		)
		if not serial:
			frappe.throw(_("Serial Number {0} does not exist.").format(self.serial_number), frappe.DoesNotExistError)

		if serial.status != "Delivered":
			frappe.throw(
				_("Serial Number {0} is not available for dealer sale (current status: {1}).").format(
					self.serial_number, serial.status
				),
				frappe.ValidationError,
			)

		# Resolve latest submitted Delivery Note vs Return state using Serial and Batch Bundle
		bundle_info = _get_latest_delivery_info(self.serial_number)
		if bundle_info:
			if bundle_info.get("is_returned"):
				frappe.throw(
					_("Serial Number {0} was returned to Pixtron and cannot be sold.").format(self.serial_number),
					frappe.ValidationError,
				)
			if bundle_info.get("customer") != self.dealer:
				frappe.throw(
					_("Serial Number {0} does not belong to your dealer account.").format(self.serial_number),
					frappe.PermissionError,
				)
			delivery_note = bundle_info.get("delivery_note")
			received_date = bundle_info.get("posting_date")
		else:
			if serial.customer != self.dealer:
				frappe.throw(
					_("Serial Number {0} does not belong to your dealer account.").format(self.serial_number),
					frappe.PermissionError,
				)
			delivery_note = None
			received_date = serial.posting_date

		self.item_code = serial.item_code
		self.product_name = serial.item_name or serial.item_code
		self.delivery_note = delivery_note

		return {"received_date": received_date}

	def _validate_customer_details(self):
		self.customer_name = (self.customer_name or "").strip()
		if len(self.customer_name) < 2:
			frappe.throw(_("Please enter a valid customer name."), frappe.ValidationError)

		self.customer_email = (self.customer_email or "").strip().lower()
		validate_email_address(self.customer_email, throw=True)

		digits = PHONE_DIGITS_RE.sub("", self.mobile_number or "")
		if len(digits) < 7 or len(digits) > 15:
			frappe.throw(_("Please enter a valid mobile number (7 to 15 digits)."), frappe.ValidationError)

	def _validate_sales_details(self, received_date):
		if not self.purchase_date:
			frappe.throw(_("Purchase Date is required."), frappe.ValidationError)

		pdate = getdate(self.purchase_date)
		if pdate > getdate(today()):
			frappe.throw(_("Purchase Date cannot be in the future."), frappe.ValidationError)

		if received_date and pdate < getdate(received_date):
			frappe.throw(
				_("Purchase Date ({0}) cannot be earlier than dealer receipt date ({1}).").format(
					pdate, getdate(received_date)
				),
				frappe.ValidationError,
			)

		if flt(self.selling_price) <= 0:
			frappe.throw(_("Selling Price must be greater than zero."), frappe.ValidationError)

	def _prevent_duplicate_active_sale(self):
		existing = frappe.get_all(
			"Dealer Sales Registration",
			filters={
				"serial_number": self.serial_number,
				"docstatus": ["in", [0, 1]],
				"name": ["!=", self.name or ""],
			},
			fields=["name"],
			limit=1,
		)
		if existing:
			frappe.throw(
				_("A sale is already registered for Serial Number {0} ({1}).").format(
					self.serial_number, existing[0].name
				),
				frappe.DuplicateEntryError,
			)

		# Respect legacy Warranty register records without a Dealer Sales Registration
		if not self.warranty_registration:
			legacy_wr = frappe.db.exists("Warranty register", {"serial_no": self.serial_number})
			if legacy_wr:
				frappe.throw(
					_(
						"Serial Number {0} already has a warranty registration ({1}) and is classified as sold."
					).format(self.serial_number, legacy_wr),
					frappe.DuplicateEntryError,
				)


def _get_latest_delivery_info(serial_no: str) -> dict | None:
	"""Return latest submitted Delivery Note / return info for a serial via Serial and Batch Bundle."""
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
			DN.name.as_("delivery_note"),
			DN.customer,
			DN.posting_date,
			DN.is_return,
			SBB.type_of_transaction,
			SBB.posting_datetime,
		)
		.where(SBE.serial_no == serial_no)
		.where(SBB.voucher_type == "Delivery Note")
		.where(SBB.docstatus == 1)
		.where(DN.docstatus == 1)
		.orderby(SBB.posting_datetime, order=frappe.qb.desc)
		.limit(1)
		.run(as_dict=True)
	)
	if not rows:
		return None
	top = rows[0]
	return {
		"delivery_note": top.delivery_note,
		"customer": top.customer,
		"posting_date": top.posting_date,
		"is_returned": bool(top.is_return) or top.type_of_transaction == "Inward",
	}
