# Copyright (c) 2026, Maha Raja  and contributors
# For license information, please see license.txt

"""Screen: Home (child switcher + today at a glance).

    GET home.get_children                  the switcher chips (cheap)
    GET home.get_dashboard?student=        everything on Home for one child
                                           (incl. parent_meetings: see discipline.pending_meetings)

Brothers and sisters share one login: get_children lists every child on the
parent's number and the app shows them as chips at the top of Home. Picking a
chip reloads get_dashboard for that child; the other screens take the same
`student` parameter.
"""

import frappe
from frappe.utils import flt, get_first_day, getdate, today

from bb_tution_management.bb_academy.student_profile import _get_attendance, _get_holidays
from bb_tution_management.mobile_api.discipline import pending_meetings
from bb_tution_management.mobile_api.fees import fee_summary
from bb_tution_management.mobile_api.reached_home import day_state
from bb_tution_management.mobile_api.toppers import rank_summary
from bb_tution_management.mobile_api.utils import (
	valid_coordinates,
	child_card,
	children,
	current_mobile,
	get_child,
	mask_mobile,
	parent_api,
	parent_name_for,
	pct,
	student_batch,
)


@frappe.whitelist(allow_guest=True, methods=["GET"])
@parent_api
def get_children():
	kids = children()
	first = kids[0] if kids else frappe._dict()
	return {
		"parent": {
			"mobile": mask_mobile(current_mobile()),
			"name": (parent_name_for(first, first.get("relation")) or "").strip() or None,
		},
		"children": [
			{**child_card(k), "reached_home": day_state(k)["state"]} for k in kids
		],
	}


@frappe.whitelist(allow_guest=True, methods=["GET"])
@parent_api
def get_dashboard(student=None):
	"""`student` may be left out when there is only one child."""
	kids = children()
	child = get_child(student or (kids[0].name if len(kids) == 1 else None))
	date = getdate(today())
	month_start = get_first_day(date)

	today_att = frappe.db.get_value(
		"Student Attendance",
		{"student": child.name, "attendance_date": date},
		["status", "remarks"],
		as_dict=True,
	)
	month_att = _get_attendance(
		child.name, month_start, date, _get_holidays(month_start, date, child.standard, student_batch(child))
	)

	latest_test = frappe.db.sql(
		"""
		SELECT name, date, result, subject, marks_obtained, total_marks
		FROM `tabStudent Performance Tracker`
		WHERE student = %(student)s AND category = 'Test' AND result NOT IN ('', 'Skipped')
		ORDER BY date DESC, creation DESC LIMIT 1
		""",
		{"student": child.name},
		as_dict=True,
	)
	latest_test = latest_test[0] if latest_test else None

	behaviour = dict(
		frappe.db.sql(
			"""
			SELECT result, COUNT(name) FROM `tabStudent Performance Tracker`
			WHERE student = %(student)s AND category = 'Behaviour' AND date >= %(since)s
			GROUP BY result
			""",
			{"student": child.name, "since": month_start},
		)
	)
	behaviour_days = sum(behaviour.values())

	mistakes = frappe.db.get_value(
		"Student Mistake Record",
		{"student": child.name, "month_start": month_start},
		["mistake_count", "action_level", "status"],
		as_dict=True,
	)

	fees = fee_summary(frappe.get_doc("Student", child.name))

	return {
		"student": child_card(child),
		"siblings": [child_card(k) for k in kids if k.name != child.name],
		"date": date,
		"reached_home": day_state(child, date),
		# Home shows the class rank card right below Reached Home: this week's VLP points.
		"rank": _rank_card(child),
		# Home shows a "Set your home location" banner until this is true.
		# Home shows a "Meet the staff" card for each until the staff record the meeting.
		"parent_meetings": pending_meetings(child),
		"home_location_set": valid_coordinates(
			*frappe.db.get_value("Student", child.name, ["latitude", "longitude"])
		),
		"today": {
			"attendance": today_att.status if today_att else None,
			"remarks": today_att.remarks if today_att else None,
		},
		"cards": {
			"attendance": {
				"percentage": month_att["percentage"],
				"band": month_att["band"],
				"present": month_att["attended"],
				"working_days": month_att["school_days"],
			},
			"latest_test": {
				"test_id": latest_test.name,
				"date": latest_test.date,
				"subject": latest_test.subject,
				"result": latest_test.result,
				"marks": f"{flt(latest_test.marks_obtained):g}/{flt(latest_test.total_marks):g}"
				if latest_test.total_marks
				else None,
			}
			if latest_test
			else None,
			"behaviour": {
				"good_percentage": pct(behaviour.get("Good", 0), behaviour_days),
				"remarks": behaviour.get("Discipline", 0) + behaviour.get("Critical", 0),
			},
			"discipline": {
				"mistakes_this_month": mistakes.mistake_count if mistakes else 0,
				"needs_attention": bool(mistakes and mistakes.status == "Open" and mistakes.action_level),
			},
			"fees": {
				"due_now": fees["due_now"],
				"overdue_months": fees["overdue_months"],
				"next_due": fees["next_due"],
				"oldest_due": fees["oldest_due"],
			},
		},
	}


def _rank_card(child):
	"""This week's class rank, compact: the full screen is toppers.get_rank."""
	try:
		r = rank_summary(child, "week")
	except frappe.ValidationError:
		return None  # no standard/batch or academic year: the app just hides the card
	mine = r["my_rank"]
	topper = r["topper"]
	return {
		"period": "week",
		"week": r["week"],
		"showing_last_week": r["showing_last_week"],
		"from_date": r["from_date"],
		"to_date": r["to_date"],
		"group": r["group"],
		"rank": mine["rank"] if mine else None,
		"out_of": mine["out_of"] if mine else None,
		"points": mine["points"] if mine else None,
		"gender_rank": mine["gender_rank"] if mine else None,
		"gender_out_of": mine["gender_out_of"] if mine else None,
		"next_rank": mine["next_rank"] if mine else None,
		"behind_next_rank": mine["behind_next_rank"] if mine else None,
		"eligible_for_winner": mine["eligible_for_winner"] if mine else None,
		"not_ranked_reason": r["not_ranked_reason"],
		"topper": {k: topper[k] for k in ("student_name", "gender", "points", "is_my_child", "photo")}
		if topper
		else None,
	}
