"""One-time: mark every kit item (Uniform, Game Card, Bag, File) as Given for
every existing Student. Size, count and remarks already entered are kept;
the uniform size and count are filled in by staff afterwards.

Writes the child rows directly so Student.validate (fees, payment rows,
batch tracking) does not run for hundreds of records.
"""

import frappe
from frappe.utils import today

from bb_tution_management.bb_academy.doctype.student_kit_item.student_kit_item import KIT_ITEMS


def execute():
	date = today()
	students = frappe.get_all("Student", pluck="name")
	rows = frappe.get_all(
		"Student Kit Item",
		filters={"parenttype": "Student", "parentfield": "kit_items"},
		fields=["name", "parent", "item", "status", "given_date"],
		order_by="idx asc",
	)
	by_student = {}
	for row in rows:
		by_student.setdefault(row.parent, {}).setdefault(row.item, row)

	inserted = updated = 0
	for student in students:
		existing = by_student.get(student, {})
		for idx, item in enumerate(KIT_ITEMS, start=1):
			row = existing.get(item)
			if row:
				if row.status != "Given" or not row.given_date:
					frappe.db.set_value(
						"Student Kit Item",
						row.name,
						{"status": "Given", "given_date": row.given_date or date},
						update_modified=False,
					)
					updated += 1
				continue
			frappe.get_doc({
				"doctype": "Student Kit Item",
				"parent": student,
				"parenttype": "Student",
				"parentfield": "kit_items",
				"idx": idx,
				"item": item,
				"status": "Given",
				"given_date": date,
			}).db_insert()
			inserted += 1

	print(f"Student kit: {len(students)} students, {inserted} rows added, {updated} rows marked Given")
