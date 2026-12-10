frappe.listview_settings["Fee Online Payment"] = {
	get_indicator(doc) {
		const colour = {
			Created: "gray",
			Paid: "orange",
			Invoiced: "green",
			"Needs Attention": "red",
			Expired: "darkgrey",
		}[doc.status];
		return [__(doc.status), colour || "gray", "status,=," + doc.status];
	},
};
