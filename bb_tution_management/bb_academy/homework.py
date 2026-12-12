"""Homework: the Attendance Manager's Homework screen.

Staff give one homework to a group of students picked by Standard, Batch and
Gender. Batch may be left blank (every batch of the standard) and Gender may be
"All". Each homework is one Student Homework record; it is not copied onto each
student. The parent app works out on each request which homework applies to a
child (see `homework_for_student`), so a student who changes batch sees the
new batch's homework straight away.

A student's batch is the one they actually sit in: a temporary attendance batch
wins over the enrolled one, the same rule the attendance screens use.
"""

import frappe
from frappe.utils import add_days, cint, getdate, today

DOCTYPE = "Student Homework"
GENDERS = ("All", "Boys", "Girls")

# Same rule as mobile_api.utils.student_batch, written as SQL.
_EFFECTIVE_BATCH = (
	"IF(IFNULL(s.attendance_batch_set, 0) = 1 AND IFNULL(s.attendance_batch, '') != '', "
	"s.attendance_batch, s.current_batch)"
)


def _guard(perm="read"):
	if not frappe.has_permission(DOCTYPE, perm):
		frappe.throw(frappe._("Not permitted to {0} homework").format(perm), frappe.PermissionError)


def _student_conditions(standard, batch, gender):
	conditions = ["s.status = 'Active'", "s.standard = %(standard)s"]
	values = {"standard": standard}
	if batch:
		conditions.append(f"{_EFFECTIVE_BATCH} = %(batch)s")
		values["batch"] = batch
	if gender and gender != "All":
		conditions.append("s.gender = %(gender)s")
		values["gender"] = gender
	return " AND ".join(conditions), values


def count_students(standard, batch=None, gender="All"):
	"""Active students a homework with this allocation reaches."""
	if not standard:
		return 0
	where, values = _student_conditions(standard, batch, gender)
	return cint(frappe.db.sql(f"SELECT COUNT(*) FROM `tabStudent` s WHERE {where}", values)[0][0])


def homework_for_student(standard, batch, gender, from_date=None, to_date=None, limit=None):
	"""Homework allocated to a student with this standard / batch / gender,
	newest first. Used by the parent app."""
	if not standard or not frappe.db.table_exists(DOCTYPE):
		return []
	conditions = [
		"standard = %(standard)s",
		"(IFNULL(batch, '') = '' OR batch = %(batch)s)",
		"(IFNULL(gender, 'All') = 'All' OR gender = %(gender)s)",
	]
	values = {"standard": standard, "batch": batch or "", "gender": gender or ""}
	if from_date:
		conditions.append("homework_date >= %(from_date)s")
		values["from_date"] = getdate(from_date)
	if to_date:
		conditions.append("homework_date <= %(to_date)s")
		values["to_date"] = getdate(to_date)
	return frappe.db.sql(
		f"""
		SELECT name, homework_date, due_date, subject, title, description
		FROM `tab{DOCTYPE}`
		WHERE {" AND ".join(conditions)}
		ORDER BY homework_date DESC, creation DESC
		{f"LIMIT {cint(limit)}" if limit else ""}
		""",
		values,
		as_dict=True,
	)


# ---------------------------------------------------------------------------
# screen endpoints
# ---------------------------------------------------------------------------


@frappe.whitelist()
def get_homework_list(from_date=None, to_date=None, standard=None, batch=None, gender=None):
	"""Homework given between two dates (default: the last 7 days)."""
	_guard()
	to_date = getdate(to_date or today())
	from_date = getdate(from_date or add_days(to_date, -6))
	filters = {"homework_date": ["between", [from_date, to_date]]}
	if standard:
		filters["standard"] = standard
	if batch:
		filters["batch"] = batch
	if gender and gender != "All":
		filters["gender"] = gender
	rows = frappe.get_all(
		DOCTYPE,
		filters=filters,
		fields=[
			"name",
			"homework_date",
			"due_date",
			"subject",
			"title",
			"description",
			"standard",
			"batch",
			"gender",
			"student_count",
			"assigned_by",
		],
		order_by="homework_date desc, creation desc",
		limit_page_length=0,
	)
	users = {r.assigned_by for r in rows if r.assigned_by}
	names = (
		dict(frappe.get_all("User", filters={"name": ["in", list(users)]}, fields=["name", "full_name"], as_list=True))
		if users
		else {}
	)
	for r in rows:
		r.assigned_by_name = names.get(r.assigned_by) or r.assigned_by
	return {"from_date": str(from_date), "to_date": str(to_date), "homework": rows}


@frappe.whitelist()
def get_student_count(standard=None, batch=None, gender="All"):
	"""How many students the allocation on the form reaches, before saving."""
	_guard()
	return {"count": count_students(standard, batch, gender)}


@frappe.whitelist(methods=["POST"])
def save_homework(data):
	"""Create a homework, or update one when data carries its name."""
	data = frappe.parse_json(data) or {}
	name = data.get("name")
	_guard("write" if name else "create")

	if (data.get("gender") or "All") not in GENDERS:
		frappe.throw(frappe._("Gender must be All, Boys or Girls."))

	values = {
		"homework_date": data.get("homework_date") or today(),
		"due_date": data.get("due_date") or None,
		"subject": data.get("subject") or None,
		"title": (data.get("title") or "").strip(),
		"description": (data.get("description") or "").strip(),
		"standard": data.get("standard"),
		"batch": data.get("batch") or None,
		"gender": data.get("gender") or "All",
	}
	if name:
		doc = frappe.get_doc(DOCTYPE, name)
		doc.update(values)
		doc.save()
	else:
		doc = frappe.get_doc({"doctype": DOCTYPE, **values})
		doc.insert()
	return {"name": doc.name, "student_count": doc.student_count}


@frappe.whitelist(methods=["POST"])
def delete_homework(name):
	_guard("delete")
	frappe.delete_doc(DOCTYPE, name)
	return {"ok": True}
