# Copyright (c) 2026, Maha Raja  and contributors
# For license information, please see license.txt

import frappe
from frappe import _
from frappe.model.document import Document


class ClassSession(Document):
	"""One row per standard + batch (+ gender) + day, written when staff mark
	Class Started / Class Ended (Attendance Manager, or the staff app). Parents
	can confirm Reached Home only after the class is ended.

	Gender is empty when boys and girls share the class; a gendered row covers
	only that gender. The two can't both exist for the same day."""

	def autoname(self):
		parts = ("CLS", self.standard, self.batch, self.gender, str(self.date))
		self.name = "-".join(p for p in parts if p)

	def validate(self):
		clash = frappe.db.sql(
			"""
			SELECT name FROM `tabClass Session`
			WHERE standard = %(standard)s AND batch = %(batch)s AND date = %(date)s
				AND name != %(name)s
				AND (%(gender)s = '' OR IFNULL(gender, '') = '' OR gender = %(gender)s)
			LIMIT 1
			""",
			{
				"standard": self.standard,
				"batch": self.batch,
				"date": self.date,
				"name": self.name or "",
				"gender": self.gender or "",
			},
		)
		if clash:
			frappe.throw(
				_("A class session already covers {0} {1} {2} on this day: {3}").format(
					self.standard, self.batch, self.gender or _("(boys and girls)"), clash[0][0]
				)
			)
