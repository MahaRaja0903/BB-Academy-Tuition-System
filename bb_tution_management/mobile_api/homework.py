# Copyright (c) 2026, Maha Raja  and contributors
# For license information, please see license.txt

"""Screen: Homework (what the academy has set for the child).

    GET homework.get_homework?student=&month=

Homework is given on the Attendance Manager's Homework screen to a group of
students picked by standard, batch and gender (bb_academy/homework.py). A
child sees every homework whose allocation matches their standard, the batch
they sit in today, and their gender.

`upcoming` is homework not yet due (due today or later; homework without a due
date counts as due on the day it was given), so the parent sees what still has
to be done at a glance. `homework` is everything given in the chosen month.
"""

import frappe
from frappe.utils import add_days, date_diff, getdate, today

from bb_tution_management.bb_academy.homework import homework_for_student
from bb_tution_management.mobile_api.utils import (
	child_card,
	get_child,
	month_key,
	month_range,
	parent_api,
	recent_months,
	student_batch,
)

# How far back `upcoming` looks for homework that is still not due.
UPCOMING_LOOKBACK_DAYS = 30


def _due_label(due, today_date):
	days = date_diff(due, today_date)
	if days == 0:
		return "Due today"
	if days == 1:
		return "Due tomorrow"
	if days < 0:
		return "Past due date"
	return f"Due {due.strftime('%d %b')}"


def _item(row, today_date):
	due = getdate(row.due_date or row.homework_date)
	return {
		"id": row.name,
		"date": str(row.homework_date),
		"due_date": str(due),
		"subject": row.subject,
		"title": row.title,
		"description": row.description or "",
		"due_label": _due_label(due, today_date),
		"is_due": date_diff(due, today_date) >= 0,
		"is_today": getdate(row.homework_date) == today_date,
	}


@frappe.whitelist(allow_guest=True, methods=["GET"])
@parent_api
def get_homework(student, month=None):
	child = get_child(student)
	today_date = getdate(today())
	first, last = month_range(month)
	args = (child.standard, student_batch(child), child.gender)

	upcoming = [
		_item(r, today_date)
		for r in homework_for_student(*args, from_date=add_days(today_date, -UPCOMING_LOOKBACK_DAYS))
	]
	upcoming = [h for h in upcoming if h["is_due"]]
	upcoming.sort(key=lambda h: (h["due_date"], h["subject"] or ""))

	homework = [_item(r, today_date) for r in homework_for_student(*args, from_date=first, to_date=last)]

	return {
		"student": child_card(child),
		"month": month_key(first),
		"months": recent_months(),
		"upcoming": upcoming,
		"homework": homework,
	}
