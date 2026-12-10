# Copyright (c) 2026, Maha Raja  and contributors
# For license information, please see license.txt

"""Screen: Behaviour (good days vs remarks, most common reasons, incident list).

    GET behaviour.get_behaviour?student=&month=2026-11

Every class day the teacher grades behaviour Good, Discipline or Critical.
The screen leads with the good days so it reads as encouragement first.
"""

import frappe
from frappe.utils import cint

from bb_tution_management.bb_academy.student_profile import _get_behaviour_incidents
from bb_tution_management.mobile_api.utils import (
	child_card,
	get_child,
	month_range,
	parent_api,
	pct,
	recent_months,
)

STYLE = {"Good": "success", "Discipline": "warning", "Critical": "danger"}


@frappe.whitelist(allow_guest=True, methods=["GET"])
@parent_api
def get_behaviour(student, month=None):
	child = get_child(student)
	from_date, to_date = month_range(month)

	counts = dict(
		frappe.db.sql(
			"""
			SELECT result, COUNT(name) FROM `tabStudent Performance Tracker`
			WHERE student = %(student)s AND category = 'Behaviour'
				AND date BETWEEN %(from_date)s AND %(to_date)s
			GROUP BY result
			""",
			{"student": child.name, "from_date": from_date, "to_date": to_date},
		)
	)
	good, discipline, critical = (cint(counts.get(k)) for k in ("Good", "Discipline", "Critical"))
	graded = good + discipline + critical

	data = _get_behaviour_incidents(child.name, from_date, to_date)
	if graded == 0:
		rating = None
	elif critical == 0 and pct(good, graded) >= 95:
		rating = {"key": "excellent", "label": "Excellent behaviour"}
	elif critical == 0 and pct(good, graded) >= 85:
		rating = {"key": "good", "label": "Good behaviour"}
	else:
		rating = {"key": "attention", "label": "Needs attention"}

	return {
		"student": child_card(child),
		"month": from_date.strftime("%Y-%m"),
		"months": recent_months(12),
		"summary": {
			"graded_days": graded,
			"good_days": good,
			"discipline_days": discipline,
			"critical_days": critical,
			"good_percentage": pct(good, graded),
			"rating": rating,
		},
		"top_reasons": data["reason_counts"][:5],
		"incidents": [{**i, "style": STYLE.get(i["result"], "warning")} for i in data["incidents"]],
	}
