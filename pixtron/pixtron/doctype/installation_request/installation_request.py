# Copyright (c) 2026, Rajkumar and contributors
# For license information, please see license.txt

import frappe
from frappe import _
from frappe.model.document import Document

ACTIVE_INSTALLATION_STATUSES = ("Pending", "Approved", "Scheduled", "In Progress")


class InstallationRequest(Document):
	def validate(self):
		if not self.is_new() or not self.serial_number:
			return

		existing = frappe.get_all(
			"Installation Request",
			filters={"serial_number": self.serial_number},
			fields=["name", "status"],
		)
		for row in existing:
			if row.status == "Completed":
				frappe.throw(
					_("Installation is already completed for Serial No {0} ({1}).").format(
						self.serial_number, row.name
					)
				)
			if row.status in ACTIVE_INSTALLATION_STATUSES:
				frappe.throw(
					_("An active installation request ({0} - {1}) already exists for Serial No {2}.").format(
						row.name, row.status, self.serial_number
					)
				)
