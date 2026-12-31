import frappe
from frappe.utils import add_days,getdate,today



#for installation request
@frappe.whitelist()
def validate_serial_no(serial):
    res= frappe.db.get_value('Serial No',serial,['status', 'item_code'],as_dict=True)
    if res and res.status == 'Delivered':
        return { 'status': True,'item': res.item_code}
    return {'status': False}

# for warranty register 
@frappe.whitelist()
def find(serial_no):
    doc = frappe.db.get_value("Serial No",serial_no,"status")
    return {"status": doc}

#to send mail 
def remainder():
    tommorow=add_days(today(),1)
    doc=frappe.db.get_list('Serial No',fields=['name','custom_customer_email'],filters={'status':'Delivered','warranty_expiry_date':tommorow})
    for i in doc:
        if i.custom_customer_email:
            frappe.sendmail(
                recipients=[i.custom_customer_email],
                subject="Warranty Expiry Reminder",
                message=f"""Dear Customer,<br><br>
                Your product {i.name} warranty will expire tomorrow.
                <br><br>
                Please take necessary action.""")

class WarrantyClaimMixin:
    def get_serial_no_ownership_warning(self):
        delivered_customer = frappe.db.get_value("Serial No",self.serial_no,"customer")
        if delivered_customer:
            is_dealer = frappe.db.get_value("Customer",delivered_customer,"custom_is_dealer")
            if is_dealer:
                return None
            return super().get_serial_no_ownership_warning()