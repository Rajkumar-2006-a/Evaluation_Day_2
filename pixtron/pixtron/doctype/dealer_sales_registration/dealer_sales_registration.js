// Copyright (c) 2026, Rajkumar and contributors
// For license information, please see license.txt

frappe.ui.form.on("Dealer Sales Registration", {
	refresh(frm) {
		frm.set_query("dealer", function () {
			return { filters: { custom_is_dealer: 1 } };
		});
	},
});
