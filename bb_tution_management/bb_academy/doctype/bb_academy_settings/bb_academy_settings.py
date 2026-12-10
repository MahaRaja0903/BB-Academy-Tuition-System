# Copyright (c) 2026, Maha Raja  and contributors
# For license information, please see license.txt

import frappe
from frappe import _
from frappe.model.document import Document
from frappe.utils import to_timedelta


class BBAcademySettings(Document):
	def validate(self):
		self.validate_tuition_timings()

	def validate_tuition_timings(self):
		seen = {}
		for row in self.tuition_timings:
			if row.start_time and row.end_time and to_timedelta(row.end_time) <= to_timedelta(row.start_time):
				frappe.throw(_("Tuition Timings row {0}: End Time must be after Start Time.").format(row.idx))
			key = (row.standard, row.batch, row.gender or "", row.weekday)
			if key in seen:
				frappe.throw(
					_("Tuition Timings rows {0} and {1} are for the same standard, batch, gender and day.").format(
						seen[key], row.idx
					)
				)
			seen[key] = row.idx
