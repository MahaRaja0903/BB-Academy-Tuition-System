// Copyright (c) 2026, Maha Raja  and contributors
// For license information, please see license.txt

const PAA_STATUS_COLOR = {
	"Daily": "green",
	"Active": "blue",
	"Never Opened": "orange",
};

frappe.query_reports["Parent App Activity"] = {
	filters: [
		{ fieldname: "from_date", label: __("From Date"), fieldtype: "Date", default: frappe.datetime.add_days(frappe.datetime.get_today(), -6), reqd: 1 },
		{ fieldname: "to_date", label: __("To Date"), fieldtype: "Date", default: frappe.datetime.get_today(), reqd: 1 },
		{
			fieldname: "view", label: __("View"), fieldtype: "Select", options: "Parent\nStudent", default: "Parent",
			description: __("Student: one row per student, so families who never installed the app show up too."),
		},
		{ fieldname: "status", label: __("Status"), fieldtype: "Select", options: "\nDaily\nActive\nInactive (7+ days)\nNever Opened" },
		{ fieldname: "standard", label: __("Standard"), fieldtype: "Link", options: "Standard" },
		{ fieldname: "batch", label: __("Batch"), fieldtype: "Link", options: "Batch" },
		{ fieldname: "student", label: __("Student"), fieldtype: "Link", options: "Student" },
		{ fieldname: "mobile", label: __("Mobile"), fieldtype: "Data" },
	],
	formatter(value, row, column, data, default_formatter) {
		value = default_formatter(value, row, column, data);
		if (!data) return value;
		if (column.fieldname === "status" && data.status) {
			const color = PAA_STATUS_COLOR[data.status] || "red";
			return `<span class="indicator-pill ${color}">${value}</span>`;
		}
		if (column.fieldname === "days_since" && data.days_since >= 7) {
			return `<span style="color: var(--red-600); font-weight: 600;">${value}</span>`;
		}
		return value;
	},
};
