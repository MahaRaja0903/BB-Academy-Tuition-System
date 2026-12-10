# Copyright (c) 2026, BB Academy and contributors
# For license information, please see license.txt

import frappe
from frappe.model.document import Document
from frappe.utils import today

# Items handed to every new student at admission, in display order.
KIT_ITEMS = ("Uniform", "Game Card", "Bag", "File")


class StudentKitItem(Document):
	pass


def ensure_kit_rows(doc, fieldname="kit_items"):
	"""Make sure the parent has exactly one row per kit item, in KIT_ITEMS order."""
	rows = {}
	for row in doc.get(fieldname) or []:
		if row.item in KIT_ITEMS and row.item not in rows:
			rows[row.item] = row
	doc.set(fieldname, [])
	for idx, item in enumerate(KIT_ITEMS, start=1):
		row = doc.append(fieldname, rows.get(item) or {"item": item})
		row.idx = idx


def normalise_kit_rows(doc, fieldname="kit_items"):
	"""Stamp a given date on items marked Given, clear it on the rest."""
	for row in doc.get(fieldname) or []:
		if row.status == "Given":
			row.given_date = row.given_date or today()
		else:
			row.given_date = None
		if row.size:
			row.size = row.size.strip()


def validate_kit_complete(doc, fieldname="kit_items"):
	"""Every item must be marked Given / Not Given, and the uniform needs a size."""
	from frappe import _

	missing = [row.item for row in doc.get(fieldname) or [] if not row.status]
	if missing:
		frappe.throw(
			_("Kit Checklist: mark {0} as Given or Not Given before submitting.").format(
				", ".join(frappe.bold(m) for m in missing)
			),
			title=_("Kit Checklist Incomplete"),
		)
	for row in doc.get(fieldname) or []:
		if row.item == "Uniform" and not row.size:
			frappe.throw(
				_("Kit Checklist: enter the Uniform size before submitting."),
				title=_("Kit Checklist Incomplete"),
			)


def pending_kit_items(doc, fieldname="kit_items"):
	return [row.item for row in doc.get(fieldname) or [] if row.status == "Not Given"]
