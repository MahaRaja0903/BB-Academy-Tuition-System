// Copyright (c) 2026, Maha Raja  and contributors
// For license information, please see license.txt

const PAA = "bb_tution_management.bb_academy.doctype.parent_app_account.parent_app_account";

function show_password(frm, r) {
	frappe.msgprint({
		title: __("Password for {0}", [r.mobile]),
		indicator: "green",
		message: `<p>${__("Give this to the parent. It will not be shown again.")}</p>
			<p style="font-size:22px;font-family:monospace;letter-spacing:2px">${frappe.utils.escape_html(r.password)}</p>`,
	});
	frm.reload_doc();
}

frappe.ui.form.on("Parent App Account", {
	refresh(frm) {
		if (frm.is_new()) return;

		frm.add_custom_button(__("Set Password"), () => {
			const d = new frappe.ui.Dialog({
				title: __("Set Password"),
				fields: [
					{ fieldname: "new_password", fieldtype: "Password", label: __("New Password"), reqd: 1 },
					{ fieldname: "must_change", fieldtype: "Check", label: __("Ask parent to change it after signing in") },
				],
				primary_action_label: __("Save"),
				primary_action(v) {
					frappe.call({ method: `${PAA}.set_password`, args: { account: frm.doc.name, ...v } }).then(() => {
						d.hide();
						frappe.show_alert({ message: __("Password updated. The parent's phones were signed out."), indicator: "green" });
						frm.reload_doc();
					});
				},
			});
			d.show();
		}, __("Password"));

		frm.add_custom_button(__("Generate Password"), () => {
			frappe.confirm(__("Generate a new password? The parent will be signed out of the app."), () => {
				frappe.call({ method: `${PAA}.generate_account_password`, args: { account: frm.doc.name } })
					.then((r) => show_password(frm, r.message));
			});
		}, __("Password"));
	},
});
