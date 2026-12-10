# Copyright (c) 2026, Maha Raja  and contributors
# For license information, please see license.txt

import frappe
from frappe.model.document import Document

# Rolling window, so the average follows a family's current route (new home,
# new school) instead of being anchored by last year's trips.
AVERAGE_OVER_DAYS = 30


class StudentReachedHome(Document):
	"""One row per student per day, written when a parent taps Reached Home in
	the parent app (bb_tution_management.mobile_api.reached_home)."""

	def on_update(self):
		update_student_average(self.student)

	def on_trash(self):
		update_student_average(self.student, exclude=self.name)


def update_student_average(student, exclude=None):
	"""Student.average_minutes_to_home = mean minutes_after_end of the last
	AVERAGE_OVER_DAYS confirmations."""
	if not student:
		return
	minutes = frappe.db.sql(
		"""
		SELECT minutes_after_end FROM `tabStudent Reached Home`
		WHERE student = %(student)s AND minutes_after_end IS NOT NULL AND name != %(exclude)s
		ORDER BY date DESC
		LIMIT %(limit)s
		""",
		{"student": student, "exclude": exclude or "", "limit": AVERAGE_OVER_DAYS},
		pluck=True,
	)
	frappe.db.set_value(
		"Student",
		student,
		{
			"average_minutes_to_home": round(sum(minutes) / len(minutes)) if minutes else 0,
			"reached_home_trips": len(minutes),
		},
		update_modified=False,
	)
