// Copyright (c) 2026, Maha Raja  and contributors
// For license information, please see license.txt

frappe.query_reports["Winner Leaderboard"] = {
	filters: [
		{
			fieldname: "period",
			label: "Period",
			fieldtype: "Select",
			options: "Weekly\nMonthly",
			default: "Weekly",
			reqd: 1,
		},
		{
			fieldname: "date",
			label: "Week / Month Of",
			fieldtype: "Date",
			default: frappe.datetime.get_today(),
			reqd: 1,
			description: "Any date in the week (Mon–Sun) or month",
		},
		{ fieldname: "standard", label: "Standard", fieldtype: "Link", options: "Standard" },
		{ fieldname: "batch", label: "Batch", fieldtype: "Link", options: "Batch" },
		{
			fieldname: "gender",
			label: "Gender",
			fieldtype: "Select",
			options: "\nBoys\nGirls",
		},
	],

	tree: true,
	name_field: "student",
	parent_field: "parent_group",

	formatter(value, row, column, data, default_formatter) {
		value = default_formatter(value, row, column, data);
		if (!data) return value;

		if (data.is_group) {
			return `<b>${value}</b>`;
		}

		if (column.fieldname === "medal" && data.medal) {
			return `<span style="font-size: 16px;">${data.medal}</span>`;
		}
		if (column.fieldname === "total") {
			const color = data.winner_rank ? "var(--green-600)" : "inherit";
			return `<span style="font-weight: 700; color: ${color};">${value}</span>`;
		}
		if (column.fieldname === "discipline_points" && data.discipline_points) {
			return `<span style="color: var(--red-600); font-weight: 600;">-${value}</span>`;
		}
		if (column.fieldname === "status") {
			if (data.winner_rank) {
				return `<span class="indicator-pill green">${value}</span>`;
			}
			if (data.eligible) {
				return `<span class="indicator-pill blue">${value}</span>`;
			}
			return `<span class="indicator-pill gray">${value}</span>`;
		}
		if (
			["incomplete", "fail", "absent", "black_mark", "cross_rules"].includes(column.fieldname) &&
			data[column.fieldname]
		) {
			return `<span style="color: var(--red-600); font-weight: 600;">${value}</span>`;
		}
		if (data.winner_rank && column.fieldname === "student_name") {
			return `<b>${value}</b>`;
		}
		return value;
	},
};
