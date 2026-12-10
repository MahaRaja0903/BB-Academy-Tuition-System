# Copyright (c) 2026, Maha Raja  and contributors
# For license information, please see license.txt

"""Screen: Attendance (month calendar, summary ring, 6-month trend).

    GET attendance.get_attendance?student=&month=2026-11

Numbers come from the same helpers as the staff Student Profile screen, so a
parent and the office always see the same percentage.
"""

import frappe
from frappe.utils import add_months, get_first_day, getdate

from bb_tution_management.bb_academy.student_profile import (
	_get_attendance,
	_get_holidays,
	_monthly_attendance,
)
from bb_tution_management.mobile_api.reached_home import _time_str
from bb_tution_management.mobile_api.utils import (
	child_card,
	get_child,
	month_range,
	parent_api,
	recent_months,
	student_batch,
)

# Colour keys the app maps to its palette, so wording can change server-side.
STATUS_STYLE = {
	"Present": "success",
	"Late": "warning",
	"Early Outs": "info",
	"Absent": "danger",
	"Holiday": "muted",
	"Discontinued": "muted",
}


@frappe.whitelist(allow_guest=True, methods=["GET"])
@parent_api
def get_attendance(student, month=None):
	child = get_child(student)
	from_date, to_date = month_range(month)

	holidays = _get_holidays(from_date, to_date, child.standard, student_batch(child))
	data = _get_attendance(child.name, from_date, to_date, holidays)

	extra = {
		str(r.attendance_date): r
		for r in frappe.get_all(
			"Student Attendance",
			filters={"student": child.name, "attendance_date": ["between", [from_date, to_date]]},
			fields=["attendance_date", "early_out_time", "early_out_reason"],
		)
	}

	days = []
	for day in data["days"]:
		row = extra.get(str(day["date"]))
		days.append(
			{
				"date": day["date"],
				"status": day["status"],
				"style": STATUS_STYLE.get(day["status"], "muted"),
				"remarks": day["remarks"],
				"early_out_time": _time_str(row.early_out_time) if row else None,
				"early_out_reason": row.early_out_reason if row else None,
			}
		)

	trend_from = get_first_day(add_months(getdate(from_date), -5))
	return {
		"student": child_card(child),
		"month": from_date.strftime("%Y-%m"),
		"months": recent_months(12),
		"summary": {
			"working_days": data["school_days"],
			"attended": data["attended"],
			"present": data["present"],
			"absent": data["absent"],
			"late": data["late"],
			"early_outs": data["early_outs"],
			"percentage": data["percentage"],
			"band": data["band"],
			"current_streak": data["current_streak"],
			"best_streak": data["best_streak"],
		},
		"days": days,
		"trend": _monthly_attendance(child.name, trend_from, to_date),
	}
