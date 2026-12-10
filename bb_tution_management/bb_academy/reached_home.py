# Copyright (c) 2026, Maha Raja  and contributors
# For license information, please see license.txt

"""Office view of the parent app's Reached Home confirmations.

    bb_tution_management.bb_academy.reached_home.get_reached_home_board

Lists every student who attended on a date with the time their tuition ended,
whether a parent has confirmed they reached home, and who is overdue -- so
the office knows whom to call. `has_app` tells apart a parent who has not
tapped yet from one who has never signed in to the app.
"""

import frappe
from frappe import _
from frappe.utils import getdate, today

from bb_tution_management.mobile_api.reached_home import day_state
from bb_tution_management.mobile_api.utils import (
	MOBILE_FIELDS,
	normalize_mobile,
	reached_home_columns,
	reached_home_enabled,
	relation_of,
	student_batch,
)

ATTENDED = ("Present", "Late", "Early Outs")


@frappe.whitelist()
def get_reached_home_board(date=None, standard=None, batch=None):
	if not frappe.has_permission("Student Reached Home", "read"):
		frappe.throw(_("Not permitted"), frappe.PermissionError)

	date = getdate(date or today())
	filters = {"attendance_date": date, "status": ["in", ATTENDED]}
	if standard:
		filters["standard"] = standard
	attended = frappe.get_all("Student Attendance", filters=filters, pluck="student")
	if not attended:
		return {"date": date, "summary": {}, "students": []}

	students = frappe.get_all(
		"Student",
		filters={"name": ["in", attended]},
		fields=[
			"name",
			"student_name",
			"standard",
			"gender",
			"current_batch",
			"attendance_batch",
			"attendance_batch_set",
			"preferred_whatsapp_number",
			*[col for col, _r in MOBILE_FIELDS],
			*reached_home_columns(),
		],
	)

	app_numbers = set(
		frappe.get_all("Parent App Session", filters={"revoked": 0}, pluck="mobile", distinct=True)
	)

	out = []
	for s in students:
		if batch and student_batch(s) != batch:
			continue
		if not reached_home_enabled(s):
			continue
		numbers = {normalize_mobile(s.get(col)) for col, _r in MOBILE_FIELDS} - {""}
		s.relation = relation_of(s, next(iter(numbers), ""))
		state = day_state(s, date)
		out.append(
			{
				"student": s.name,
				"student_name": s.student_name,
				"standard": s.standard,
				"batch": student_batch(s),
				"tuition_end_time": state["early_out_time"] or state["tuition_end_time"],
				"state": state["state"],
				"confirmed_at": state["confirmed_at"],
				"minutes_after_end": state["minutes_after_end"],
				"location_check": state["location_check"],
				"overdue_at": state["overdue_at"],
				"has_app": bool(numbers & app_numbers),
				"contact": s.preferred_whatsapp_number,
			}
		)

	order = {"overdue": 0, "missed": 1, "pending": 2, "not_yet": 3, "confirmed": 4}
	out.sort(key=lambda r: (order.get(r["state"], 5), r["tuition_end_time"] or "", r["student_name"] or ""))

	summary = {}
	for row in out:
		summary[row["state"]] = summary.get(row["state"], 0) + 1
	summary["without_app"] = sum(1 for r in out if not r["has_app"])

	return {"date": date, "summary": summary, "students": out}
