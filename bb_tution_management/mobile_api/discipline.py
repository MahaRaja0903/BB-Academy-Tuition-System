# Copyright (c) 2026, Maha Raja  and contributors
# For license information, please see license.txt

"""Screen: Discipline (monthly mistake tally, academy follow-up, permissions).

    GET discipline.get_discipline?student=
    GET discipline.get_pending_meetings?student=   meetings still owed (also on Home)

Built on Student Mistake Record: each month the academy counts a child's
Test / Study / Behaviour mistakes, and at 3, 5 and 10 it calls the parent,
asks for a meeting, then reviews by category. The parent sees the count,
where it stands against those steps, and what has been done -- never staff
notes, which are written for colleagues.
"""

import frappe
from frappe.utils import add_months, get_first_day, getdate, today

from bb_tution_management.bb_academy.mistakes import (
	THRESHOLD_CALL,
	THRESHOLD_CATEGORY,
	THRESHOLD_MEETING,
)
from bb_tution_management.mobile_api.reached_home import _time_str
from bb_tution_management.mobile_api.utils import child_card, get_child, parent_api

MONTHS_SHOWN = 6

LEVEL_TEXT = {
	"Call": "The academy will call you about this month's mistakes.",
	"Parent Meeting": "The academy has asked to meet you.",
	"Category Review": "The academy is reviewing your child's progress closely.",
}


def _level(count):
	if count >= THRESHOLD_CATEGORY:
		return "danger"
	if count >= THRESHOLD_MEETING:
		return "warning"
	if count >= THRESHOLD_CALL:
		return "info"
	return "success"


@frappe.whitelist(allow_guest=True, methods=["GET"])
@parent_api
def get_discipline(student):
	child = get_child(student)
	since = get_first_day(add_months(getdate(today()), -(MONTHS_SHOWN - 1)))

	records = frappe.get_all(
		"Student Mistake Record",
		filters={"student": child.name, "month_start": [">=", since]},
		fields=[
			"month_start",
			"month_label",
			"mistake_count",
			"test_count",
			"study_count",
			"behaviour_count",
			"action_level",
			"status",
			"call_required",
			"call_done",
			"called_on",
			"meeting_required",
			"meeting_done",
			"meeting_on",
			"last_mistake_on",
		],
		order_by="month_start desc",
	)

	months = []
	for r in records:
		follow_up = []
		if r.call_done:
			follow_up.append({"step": "Call", "done": True, "on": r.called_on})
		elif r.call_required:
			follow_up.append({"step": "Call", "done": False, "on": None})
		if r.meeting_done:
			follow_up.append({"step": "Parent meeting", "done": True, "on": r.meeting_on})
		elif r.meeting_required:
			follow_up.append({"step": "Parent meeting", "done": False, "on": None})

		months.append(
			{
				"month": getdate(r.month_start).strftime("%Y-%m"),
				"label": r.month_label,
				"mistakes": r.mistake_count,
				"breakdown": {"test": r.test_count, "study": r.study_count, "behaviour": r.behaviour_count},
				"style": _level(max(r.test_count or 0, r.study_count or 0, r.behaviour_count or 0)),
				"message": LEVEL_TEXT.get(r.action_level) if r.status == "Open" else None,
				"closed": r.status == "Closed",
				"follow_up": follow_up,
				"last_mistake_on": r.last_mistake_on,
			}
		)

	current_key = getdate(today()).strftime("%Y-%m")
	current = next((m for m in months if m["month"] == current_key), None)

	late_permissions = frappe.get_all(
		"Late Permission",
		filters={"student": child.name, "date": [">=", since]},
		fields=["date", "time", "late_reason"],
		order_by="date desc",
		limit=30,
	)
	for row in late_permissions:
		row.time = _time_str(row.time)

	return {
		"student": child_card(child),
		"thresholds": {"call": THRESHOLD_CALL, "meeting": THRESHOLD_MEETING, "review": THRESHOLD_CATEGORY},
		"this_month": current
		or {"month": current_key, "mistakes": 0, "style": "success", "message": None, "follow_up": []},
		"months": months,
		"late_permissions": late_permissions,
		"discipline_permissions": frappe.get_all(
			"Discipline Permission",
			filters={"student": child.name, "to_date": [">=", since]},
			fields=["from_date", "to_date", "remarks"],
			order_by="from_date desc",
			limit=30,
		),
	}


def pending_meetings(child):
	"""Parent meetings the academy has asked for that the parent has not had yet.

	Home shows each one until the staff record that the parent came in
	(`meeting_done`). Two things call the parents in, both at 5:

	  mistakes     5 in any one of Test / Study / Behaviour this month
	               (Student Mistake Record).
	  attendance   5 Absent + Late days this month (Attendance Parent Meeting).

	Only the current month counts: a meeting missed in November is not
	carried into December.

	The photo and staff notes the staff need to close a record are theirs:
	once the parent has met the staff, the card goes.
	"""
	from bb_tution_management.bb_academy.attendance_calls import (
		MEETING_DOCTYPE,
		MEETING_THRESHOLD,
		_month_rows,
		meeting_name,
	)

	meetings = []
	month_start = get_first_day(getdate(today()))

	records = frappe.get_all(
		"Student Mistake Record",
		filters={
			"student": child.name,
			"month_start": month_start,
			"status": "Open",
			"meeting_required": 1,
			"meeting_done": 0,
		},
		fields=[
			"month_start",
			"month_label",
			"test_count",
			"study_count",
			"behaviour_count",
			"parents_informed",
			"parents_informed_on",
		],
		order_by="month_start desc",
	)
	for r in records:
		counts = {"test": r.test_count or 0, "study": r.study_count or 0, "behaviour": r.behaviour_count or 0}
		meetings.append(
			{
				"kind": "mistakes",
				"month": getdate(r.month_start).strftime("%Y-%m"),
				"label": r.month_label,
				# The categories that reached the meeting threshold, worst first,
				# each with its count: [{"category": "test", "count": 6}].
				"categories": [
					{"category": k, "count": v}
					for k, v in sorted(counts.items(), key=lambda kv: -kv[1])
					if v >= THRESHOLD_MEETING
				],
				"count": max(counts.values()),
				"informed": bool(r.parents_informed),
				"informed_on": r.parents_informed_on,
			}
		)

	absent_late = len(_month_rows(month_start, student=child.name))
	if absent_late >= MEETING_THRESHOLD:
		meeting = frappe.db.get_value(
			MEETING_DOCTYPE,
			meeting_name(child.name, month_start),
			["parents_informed", "parents_informed_on", "meeting_done"],
			as_dict=True,
		)
		if not (meeting and meeting.meeting_done):
			meetings.append(
				{
					"kind": "attendance",
					"month": month_start.strftime("%Y-%m"),
					"label": month_start.strftime("%B %Y"),
					"categories": [],
					"count": absent_late,
					"informed": bool(meeting and meeting.parents_informed),
					"informed_on": meeting.parents_informed_on if meeting else None,
				}
			)

	return meetings


@frappe.whitelist(allow_guest=True, methods=["GET"])
@parent_api
def get_pending_meetings(student):
	"""The same list Home shows in get_dashboard's `parent_meetings`."""
	return {"meetings": pending_meetings(get_child(student))}
