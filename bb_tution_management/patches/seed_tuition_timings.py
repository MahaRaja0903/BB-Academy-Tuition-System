"""Seed BB Academy Settings > Tuition Timings from the client's timetable
(Dec 2026), and drop the old standalone Batch Timing doctype it replaces.
Skips seeding if the table already has rows, so office edits are kept."""

import frappe

# (start, end, gender, [(standard, [batches])])
TIMETABLE = [
	("05:45", "07:15", "Boys", [("10TH", ["I"]), ("12TH Science", ["I"])]),
	("06:00", "07:30", "Girls", [("10TH", ["I"]), ("12TH Science", ["I"]), ("12TH Commerce", ["I"])]),
	("06:15", "07:45", "Boys", [(std, ["III", "IV"]) for std in ("6TH", "7TH", "8TH", "9TH")]),
	("16:30", "18:00", "Boys", [(std, ["I", "II"]) for std in ("6TH", "7TH", "8TH", "9TH")]),
	("17:00", "18:30", "Girls", [("6TH", ["I", "II", "III"]), ("7TH", ["I", "II", "III"])]),
	(
		"18:15",
		"19:45",
		"Girls",
		[
			("8TH", ["I", "II", "III"]),
			("9TH", ["I", "II", "III"]),
			("10TH", ["II", "III", "IV"]),
			("11TH Science", ["I", "II", "III"]),
			("11TH Commerce", ["I", "II", "III"]),
			("12TH Science", ["II", "III"]),
			("12TH Commerce", ["II", "III"]),
		],
	),
	(
		"20:00",
		"21:30",
		"Boys",
		[
			("10TH", ["II", "III", "IV"]),
			("11TH Science", ["I", "II", "III"]),
			("11TH Commerce", ["I", "II", "III"]),
			("12TH Science", ["II", "III"]),
			("12TH Commerce", ["I", "II", "III"]),
		],
	),
]


def execute():
	frappe.reload_doc("bb_academy", "doctype", "tuition_timing")
	frappe.reload_doc("bb_academy", "doctype", "bb_academy_settings")

	settings = frappe.get_single("BB Academy Settings")
	if not settings.tuition_timings:
		for start, end, gender, groups in TIMETABLE:
			for standard, batches in groups:
				if not frappe.db.exists("Standard", standard):
					continue
				for batch in batches:
					if frappe.db.exists("Batch", batch):
						settings.append(
							"tuition_timings",
							{
								"standard": standard,
								"batch": batch,
								"gender": gender,
								"weekday": "All Days",
								"start_time": start,
								"end_time": end,
							},
						)
		settings.save(ignore_permissions=True)

	if frappe.db.exists("DocType", "Batch Timing") and not frappe.db.count("Batch Timing"):
		frappe.delete_doc("DocType", "Batch Timing", force=True, ignore_missing=True)
