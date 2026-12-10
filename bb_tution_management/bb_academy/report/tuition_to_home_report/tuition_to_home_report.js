// Copyright (c) 2026, Maha Raja  and contributors
// For license information, please see license.txt

const TTH_STATUS_COLOR = {
	"On Time": "green",
	"Took Longer": "orange",
	"Very Late": "red",
	"Not Confirmed": "red",
	"Waiting": "blue",
};

frappe.query_reports["Tuition to Home Report"] = {
	filters: [
		{ fieldname: "from_date", label: __("From Date"), fieldtype: "Date", default: frappe.datetime.add_days(frappe.datetime.get_today(), -6), reqd: 1 },
		{ fieldname: "to_date", label: __("To Date"), fieldtype: "Date", default: frappe.datetime.get_today(), reqd: 1 },
		{ fieldname: "standard", label: __("Standard"), fieldtype: "Link", options: "Standard" },
		{ fieldname: "batch", label: __("Batch"), fieldtype: "Link", options: "Batch" },
		{ fieldname: "gender", label: __("Gender"), fieldtype: "Select", options: "\nBoys\nGirls" },
		{ fieldname: "student", label: __("Student"), fieldtype: "Link", options: "Student" },
		{
			fieldname: "extra_minutes", label: __("Flag If Over Average By (Min)"), fieldtype: "Int", default: 15,
			description: __("A day is 'Took Longer' when the student took this many minutes more than their own average."),
		},
		{ fieldname: "include_not_confirmed", label: __("Include Not Confirmed Days"), fieldtype: "Check", default: 1 },
		{ fieldname: "only_flagged", label: __("Only Flagged"), fieldtype: "Check", default: 0 },
	],
	formatter(value, row, column, data, default_formatter) {
		value = default_formatter(value, row, column, data);
		if (!data) return value;
		if (column.fieldname === "status" && data.status) {
			const color = TTH_STATUS_COLOR[data.status] || "gray";
			return `<span class="indicator-pill ${color}">${value}</span>`;
		}
		if (column.fieldname === "extra_minutes" && data.extra_minutes > 0) {
			return `<span style="color: var(--red-600); font-weight: 600;">+${value}</span>`;
		}
		if (column.fieldname === "voice_note" && data.voice_note) {
			const url = encodeURI(data.voice_note);
			return `<a href="${url}" target="_blank" rel="noopener">${__("Play")}</a>`;
		}
		if (column.fieldname === "location_check" && data.location_check === "Voice note") {
			return `<span style="color: var(--orange-600);">${value}</span>`;
		}
		if (column.fieldname === "location_check" && data.location_check === "Away from home") {
			return `<span style="color: var(--red-600);">${value}</span>`;
		}
		return value;
	},
};
