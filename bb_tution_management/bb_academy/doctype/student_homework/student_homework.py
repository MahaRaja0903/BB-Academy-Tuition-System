# Copyright (c) 2026, Maha Raja  and contributors
# For license information, please see license.txt

import frappe
from frappe.model.document import Document
from frappe.utils import getdate


class StudentHomework(Document):
	def validate(self):
		self.title = (self.title or "").strip()
		self.gender = self.gender or "All"
		if self.due_date and getdate(self.due_date) < getdate(self.homework_date):
			frappe.throw("Due Date cannot be before the Homework Date.", title="Invalid Dates")
		if not self.assigned_by:
			self.assigned_by = frappe.session.user

		from bb_tution_management.bb_academy.homework import count_students

		self.student_count = count_students(self.standard, self.batch, self.gender)
