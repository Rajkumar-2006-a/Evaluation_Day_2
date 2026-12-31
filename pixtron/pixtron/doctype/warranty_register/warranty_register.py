
import frappe
from frappe import _
from frappe.model.document import Document
from frappe.utils import add_days, get_url, getdate, today


class Warrantyregister(Document):

    def validate(self):
        doc = frappe.db.exists("Serial No", self.serial_no)
        if not doc:
            frappe.throw(_("Invalid Serial No. Please enter a valid Serial No"))

        if self.is_new():
            existing = frappe.db.exists("Warranty register", {"serial_no": self.serial_no})
            if existing:
                frappe.throw(
                    _("Warranty is already registered for Serial No {0} ({1}).").format(
                        self.serial_no, existing
                    )
                )

            expiry_date = frappe.db.get_value("Serial No", self.serial_no, "warranty_expiry_date")
            if expiry_date and getdate(expiry_date) < getdate(today()):
                frappe.throw(
                    _("Warranty for Serial No {0} has already expired on {1} and cannot be re-registered.").format(
                        self.serial_no, expiry_date
                    )
                )

    def before_save(self):
        doc = frappe.get_doc("Serial No", self.serial_no)
        doc.custom_customer_email = self.customer_email_address
        doc.warranty_expiry_date = add_days(
            self.purchase_date, doc.warranty_period
        )
        doc.save(ignore_permissions=bool(self.flags.ignore_permissions))
	
    def after_insert(self):
        user = frappe.db.exists("Customer", {"customer_name": self.enter_your_name})
        if not user:
            doc=frappe.new_doc("Customer")
            doc.email=self.customer_email_address
            doc.customer_name=self.enter_your_name
            doc.custom_purchased_product_sn=self.serial_no
            doc.insert(ignore_permissions=bool(self.flags.ignore_permissions))
            frappe.sendmail(
                recipients=[self.customer_email_address],
                subject="Welcome to Pixtron",
                message=f"""
                <h3>Thanks for buying our product!</h3>
                <p>If you need installation, please fill out the form
                below. Our team will contact you shortly.</p>
                <a href="{get_url()}/installation-request/list">Request Installation</a>
                <br><br>
                Regards,<br>
                Team Pixtron"""
            )
    @frappe.whitelist()
    def find(self):
        status = frappe.db.get_value("Serial No",self.serial_no, "status")
        return {"status": status}
