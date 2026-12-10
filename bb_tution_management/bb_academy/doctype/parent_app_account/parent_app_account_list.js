// Copyright (c) 2026, Maha Raja  and contributors
// For license information, please see license.txt

frappe.listview_settings["Parent App Account"] = {
	onload(list) {
		list.page.add_inner_button(__("Create for All Parents"), () => {
			frappe.confirm(
				__("Create an account with a new password for every active student's WhatsApp number that has none yet?"),
				() => {
					frappe.call({
						method: "bb_tution_management.bb_academy.doctype.parent_app_account.parent_app_account.create_accounts_for_parents",
						freeze: true,
					}).then((r) => {
						const rows = r.message.created;
						list.refresh();
						if (!rows.length) {
							frappe.msgprint(__("Every parent already has an account."));
							return;
						}
						// Passwords are shown only now: hand them out from this file.
						const csv = [["Mobile", "Parent", "Students", "Password"]]
							.concat(rows.map((x) => [x.mobile, x.parent_name || "", x.students, x.password]))
							.map((row) => row.map((c) => `"${String(c).replace(/"/g, '""')}"`).join(","))
							.join("\n");
						const a = document.createElement("a");
						a.href = URL.createObjectURL(new Blob([csv], { type: "text/csv" }));
						a.download = `parent-app-passwords-${frappe.datetime.get_today()}.csv`;
						a.click();
						frappe.msgprint(
							__("{0} accounts created. Their passwords were downloaded as a CSV file: keep it safe and delete it once handed out.", [rows.length])
						);
					});
				}
			);
		});
	},
};
