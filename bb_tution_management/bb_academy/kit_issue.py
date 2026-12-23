"""Kit Issue: the active students still owed part of their admission kit.

The kit (Uniform, Game Card, Bag, File) lives in the Student's `kit_items`
table (Student Kit Item). This screen lists every active student with at
least one item not yet Given, by standard and batch, and lets staff mark
items Given one tap at a time. A student drops off the list once all four
are Given.

Updates write the child rows directly instead of saving the whole Student:
Student.validate re-fetches fees and payment details, which a kit hand-over
must not touch. The parent's `modified` is bumped so a Student form left
open elsewhere cannot save stale kit rows over this change, and every change
is logged as a comment on the Student.
"""

import frappe
from frappe import _
from frappe.utils import cint, getdate, today

from bb_tution_management.bb_academy.doctype.student_kit_item.student_kit_item import KIT_ITEMS

GIVEN, NOT_GIVEN = "Given", "Not Given"
CHILD = "Student Kit Item"


def _guard(ptype):
	if not frappe.has_permission("Student", ptype):
		frappe.throw(_("Not permitted to {0} Students").format(ptype), frappe.PermissionError)


def _kit_rows(students):
	rows = {}
	if not students:
		return rows
	for row in frappe.get_all(
		CHILD,
		filters={"parenttype": "Student", "parentfield": "kit_items", "parent": ["in", students]},
		fields=["name", "parent", "item", "size", "count", "status", "given_date", "remarks"],
		order_by="idx asc",
	):
		rows.setdefault(row.parent, {}).setdefault(row.item, row)
	return rows


def _items(rows):
	"""All four items in KIT_ITEMS order, filling in ones with no row yet."""
	out = []
	for item in KIT_ITEMS:
		row = rows.get(item) or {}
		out.append(
			{
				"item": item,
				"status": row.get("status") or "",
				"size": row.get("size") or "",
				"count": cint(row.get("count")) or None,
				"given_date": row.get("given_date"),
				"remarks": row.get("remarks") or "",
			}
		)
	return out


def _is_complete(items):
	return all(i["status"] == GIVEN for i in items)


@frappe.whitelist()
def get_pending_kits(standard=None, batch=None):
	_guard("read")

	filters = {"status": "Active"}
	if standard:
		filters["standard"] = standard
	if batch:
		filters["current_batch"] = batch

	students = frappe.get_all(
		"Student",
		filters=filters,
		fields=["name", "student_name", "standard", "current_batch", "gender", "image"],
		order_by="standard asc, current_batch asc, student_name asc",
	)
	kit = _kit_rows([s.name for s in students])

	out = []
	item_counts = {item: 0 for item in KIT_ITEMS}
	for s in students:
		items = _items(kit.get(s.name, {}))
		if _is_complete(items):
			continue
		for i in items:
			if i["status"] != GIVEN:
				item_counts[i["item"]] += 1
		out.append(
			{
				"student": s.name,
				"student_name": s.student_name,
				"standard": s.standard,
				"batch": s.current_batch,
				"gender": s.gender,
				"image": s.image,
				"items": items,
			}
		)

	return {
		"rows": out,
		"total_students": len(students),
		"pending_by_item": item_counts,
		"items": list(KIT_ITEMS),
	}


@frappe.whitelist(methods=["POST"])
def mark_kit(student, items, size=None):
	"""Mark one or more kit items Given for a student.

	`items` is an item name or a JSON list of them. `size` is the uniform
	size, required when the Uniform is marked Given and none is on record.
	"""
	_guard("write")
	if not frappe.has_permission("Student", "write", doc=student):
		frappe.throw(_("Not permitted to update {0}").format(student), frappe.PermissionError)

	items = frappe.parse_json(items) if isinstance(items, str) and items.startswith("[") else items
	if isinstance(items, str):
		items = [items]
	items = [i for i in (items or []) if i]
	unknown = [i for i in items if i not in KIT_ITEMS]
	if unknown or not items:
		frappe.throw(_("Unknown kit item: {0}").format(", ".join(unknown) or "—"))

	if frappe.db.get_value("Student", student, "status") is None:
		frappe.throw(_("Student {0} not found").format(student), frappe.DoesNotExistError)

	size = (size or "").strip()
	existing = _kit_rows([student]).get(student, {})

	if "Uniform" in items and not size and not (existing.get("Uniform") or {}).get("size"):
		frappe.throw(_("Enter the Uniform size before marking it Given."), title=_("Uniform Size Needed"))

	date = getdate(today())
	changed = []
	for item in items:
		row = existing.get(item)
		updates = {"status": GIVEN}
		if item == "Uniform" and size:
			updates["size"] = size
		if row:
			if row.status == GIVEN and not (item == "Uniform" and size and size != row.size):
				continue
			if row.status != GIVEN:
				updates["given_date"] = date
			frappe.db.set_value(CHILD, row.name, updates)
		else:
			child = frappe.new_doc(CHILD)
			child.update(
				{
					**updates,
					"given_date": date,
					"item": item,
					"parent": student,
					"parenttype": "Student",
					"parentfield": "kit_items",
					"idx": KIT_ITEMS.index(item) + 1,
				}
			)
			child.db_insert()
		changed.append(f"{item} (size {size})" if item == "Uniform" and size else item)

	if changed:
		# Bump the parent so an open Student form must reload before saving.
		frappe.db.set_value("Student", student, "modified_by", frappe.session.user)
		frappe.get_doc("Student", student).add_comment(
			"Info", _("Kit marked Given: {0}").format(", ".join(changed))
		)

	items_now = _items(_kit_rows([student]).get(student, {}))
	return {"student": student, "items": items_now, "complete": _is_complete(items_now)}
