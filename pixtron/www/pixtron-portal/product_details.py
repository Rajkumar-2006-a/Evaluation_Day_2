"""Product Details & Serial Number Lifecycle Timeline page (/pixtron-portal/product-details)."""

from __future__ import annotations

import frappe

from pixtron.portal.auth import require_customer_access
from pixtron.portal.customer import get_customer_action_summary, get_product_details_data

no_cache = 1


def get_context(context):
	serial_no = (frappe.form_dict.get("serial_no") or "").strip()
	portal_ctx = require_customer_access(
		redirect=True,
		redirect_to=f"/pixtron-portal/product-details?serial_no={serial_no}" if serial_no else "/pixtron-portal/my-products",
	)

	context.title = "Product Details - Pixtron"
	context.page_heading = "Product Details"
	context.active_nav = "products"
	context.no_breadcrumbs = 1
	context.portal = portal_ctx
	context.actions = get_customer_action_summary(portal_ctx["user"])
	context.details = None
	context.error_message = None

	if not serial_no:
		context.error_message = "No serial number was specified. Please select a product from My Products."
		return context

	try:
		context.details = get_product_details_data(serial_no)
		context.page_heading = f"{context.details['product']['product_name']}"
	except frappe.PermissionError:
		context.error_message = "You do not have permission to view this product."
	except frappe.DoesNotExistError:
		context.error_message = "The requested serial number could not be found."
	except Exception:
		frappe.log_error(title="Pixtron Portal Product Details Error")
		context.error_message = "Unable to load product details right now. Please try again."

	return context
