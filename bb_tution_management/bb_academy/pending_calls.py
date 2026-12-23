"""Pending Call Works: the students whose parents are owed a phone call.

A student lands on the list once they have THRESHOLD mistakes in any one
category -- H.W, Test, Study, Class or Behaviour -- and leaves it the moment
staff log the call. Each category keeps its own count.

The count also restarts on the 1st of every month (see count_from), the same
as Attendance Call Works. Within the month, what restarts it is the call itself: a Parent Call Log records the exact
mistakes it told the parents about, and only mistakes no call has covered are
counted. So a student who misses home work twice after the call is on 2, not
on 2 plus everything before it. Nothing is stored about the count -- it is
derived live every time, so re-grading a row corrects the list with it.

A mistake is a tracker row graded with one of LOW_RESULTS (Skipped never
counts). Absent and Late days have their own screen, by priority within the
month: see attendance_calls.py.
"""

import json

import frappe
from frappe.utils import add_months, cint, flt, get_datetime, get_first_day, getdate, now_datetime, today

from bb_tution_management.bb_academy.performance_config import LOW_RESULTS

DOCTYPE = "Parent Call Log"
TRACKER = "Student Performance Tracker"

# The order the screen shows them in.
CATEGORIES = ["H.W", "Test", "Study", "Class", "Behaviour"]

DEFAULT_THRESHOLD = 3

# Priority bands of a count: (first count in the band, label), lowest first.
# Attendance Call Works lists students by them; both screens use them to tag a
# band the count went past without anyone calling.
PRIORITIES = [(3, "Normal"), (6, "Important"), (10, "High Priority")]


def priority_level(count):
	"""0 below the first band, else 1, 2 or 3."""
	return sum(1 for start, _label in PRIORITIES if count >= start)


def priority_label(level):
	return PRIORITIES[level - 1][1] if level else None


def missed_calls(level, called_level=0, floor=0):
	"""The bands between the last one called and the current one: the count
	reached each of them and moved on with no call made. Bands starting below
	`floor` were never owed a call."""
	return [
		{"from": start, "label": label}
		for start, label in PRIORITIES[called_level : max(level - 1, called_level)]
		if start >= floor
	]


def _setting(fieldname):
	"""The raw stored value, or None. get_single_value casts an unset Date to
	0001-01-01, which would read as "count from the beginning of time"."""
	row = frappe.db.sql(
		"SELECT value FROM `tabSingles` WHERE doctype = 'BB Academy Settings' AND field = %s",
		fieldname,
	)
	return row[0][0] if row and row[0][0] else None


def threshold():
	value = cint(_setting("pending_call_threshold"))
	return value if value > 0 else DEFAULT_THRESHOLD


def count_from():
	"""Mistakes before this date are history the screen never reaches back to.

	Every month starts again at zero: the floor is the 1st of the current month,
	so last month's uncalled mistakes do not follow the student into this one.
	The "Count Mistakes From" setting can only move the start later within the
	month (say, to skip days graded before the screen went live), never earlier.
	"""
	month_start = get_first_day(getdate(today()))
	value = _setting("pending_calls_from")
	return max(getdate(value), month_start) if value else month_start


def _guard(ptype="read"):
	if not frappe.has_permission(DOCTYPE, ptype):
		frappe.throw(
			frappe._("Not permitted to {0} Parent Call Logs").format(ptype),
			frappe.PermissionError,
		)


# Which screen a call was logged from. Call status: an answered call, a ring
# nobody picked up (covers nothing, the student stays listed), or a Close
# (covers the same rows a call would, with nobody spoken to).
CALL_FOR = ("Attendance", "Pending Calls", "Mistakes", "Fees")
ATTENDED, NOT_ATTENDED, CLOSED = "Attended", "Not Attended", "Closed"


def not_attended_counts(students, call_for, month_start=None):
	"""Calls from one screen nobody picked up, per student, in the month."""
	students = [s for s in (students or []) if s]
	if not students:
		return {}
	first_day = get_first_day(getdate(month_start or today()))
	return {
		row.student: cint(row.n)
		for row in frappe.db.sql(
			"""
			SELECT student, COUNT(name) AS n
			FROM `tabParent Call Log`
			WHERE student IN %(students)s AND call_for = %(call_for)s
				AND call_status = %(status)s
				AND called_on >= %(first_day)s AND called_on < %(next_month)s
			GROUP BY student
			""",
			{
				"students": tuple(students),
				"call_for": call_for,
				"status": NOT_ATTENDED,
				"first_day": first_day,
				"next_month": add_months(first_day, 1),
			},
			as_dict=True,
		)
	}


def new_call_log(student, call_status, call_for, rows=(), **fields):
	"""Insert one Parent Call Log pinning `rows` (dicts of item fields)."""
	doc = frappe.new_doc(DOCTYPE)
	doc.student = student
	doc.call_status = call_status
	doc.call_for = call_for
	doc.called_on = get_datetime(fields.pop("called_on")) if fields.get("called_on") else now_datetime()
	fields.pop("called_on", None)
	for key, value in fields.items():
		doc.set(key, value)
	for row in rows:
		doc.append("mistakes", row)
	doc.insert(ignore_permissions=True)
	return doc


@frappe.whitelist()
def log_not_attended(student, call_for, called_on=None, called_by=None, spoken_to=None, call_notes=None):
	"""A call nobody picked up. Nothing is pinned, so the student stays on
	the list; the attempt is counted on the card."""
	_guard("create")
	if call_for not in CALL_FOR:
		frappe.throw(frappe._("Unknown call screen {0}.").format(call_for))
	if not called_by:
		frappe.throw(frappe._("Say who made the call."))
	doc = new_call_log(
		student,
		NOT_ATTENDED,
		call_for,
		called_on=called_on,
		called_by=called_by,
		spoken_to=spoken_to or None,
		call_notes=call_notes,
	)
	return {
		"name": doc.name,
		"not_attended": not_attended_counts([student], call_for, doc.called_on).get(student, 0),
	}


def _uncovered_mistakes(student=None, standard=None, batch=None, gender=None, categories=None):
	"""Every mistake since `count_from()` that no call has told the parents about.

	Only Active students: a discontinued student's parents are not called about
	home work.
	"""
	categories = [c for c in (categories or CATEGORIES) if c in CATEGORIES]
	if not categories:
		return []

	values = {"from_date": count_from()}
	student_conditions = ["s.status = 'Active'"]
	for field, column, value in (
		("student", "s.name", student),
		("standard", "s.standard", standard),
		("batch", "s.current_batch", batch),
		("gender", "s.gender", gender),
	):
		if value:
			student_conditions.append(f"{column} = %({field})s")
			values[field] = value
	student_where = " AND ".join(student_conditions)

	values["categories"] = tuple(categories)
	values["low_results"] = tuple(LOW_RESULTS)
	rows = frappe.db.sql(
		f"""
		SELECT %(tracker)s AS reference_doctype, t.name AS reference_name,
			t.student, t.category, t.date, t.result, t.subject, t.remarks,
			t.marks_obtained, t.total_marks
		FROM `tabStudent Performance Tracker` t
		INNER JOIN `tabStudent` s ON s.name = t.student
		WHERE {student_where}
			AND t.date >= %(from_date)s
			AND t.category IN %(categories)s
			AND t.result IN %(low_results)s
			AND NOT EXISTS (
				SELECT 1 FROM `tabParent Call Log Item` i
				WHERE i.reference_name = t.name AND i.reference_doctype = %(tracker)s
			)
		""",
		{**values, "tracker": TRACKER},
		as_dict=True,
	)

	rows.sort(key=lambda r: (getdate(r.date), r.reference_name))
	return rows


def _details(row):
	"""One short line saying what the mistake was."""
	if row.get("total_marks"):
		text = f"{flt(row.marks_obtained):g} / {flt(row.total_marks):g}"
		return f"{row.subject} · {text}" if row.get("subject") else text
	return row.get("subject") or ""


def _phones(student):
	"""Numbers to ring, the family's preferred one first."""
	numbers = [
		("Father", student.father_mobile_number),
		("Mother", student.mother_mobile_number),
		("Guardian", student.guardian_mobile_number),
	]
	numbers = [{"label": label, "number": number} for label, number in numbers if number]
	preferred = student.preferred_mobile_number
	numbers.sort(key=lambda p: 0 if p["label"] == preferred else 1)
	return numbers


@frappe.whitelist()
def get_pending_calls(standard=None, batch=None, gender=None):
	"""Students with at least one category at or over the threshold."""
	_guard("read")

	limit = threshold()
	by_student = {}
	for row in _uncovered_mistakes(standard=standard, batch=batch, gender=gender):
		by_student.setdefault(row.student, {}).setdefault(row.category, []).append(row)

	pending = {}
	for student, by_category in by_student.items():
		due = {c: rows for c, rows in by_category.items() if len(rows) >= limit}
		if due:
			pending[student] = by_category

	if not pending:
		return {"records": [], "threshold": limit, "count_from": count_from()}

	students = {
		s.name: s
		for s in frappe.get_all(
			"Student",
			filters={"name": ["in", list(pending)]},
			fields=[
				"name",
				"student_name",
				"standard",
				"current_batch",
				"gender",
				"image",
				"father_name",
				"mother_name",
				"guardian_name",
				"father_mobile_number",
				"mother_mobile_number",
				"guardian_mobile_number",
				"preferred_mobile_number",
			],
		)
	}

	last_calls = {}
	for call in frappe.db.sql(
		"""
		SELECT student, called_on, called_by, spoken_to, categories, call_status
		FROM `tabParent Call Log`
		WHERE student IN %(students)s AND IFNULL(call_status, 'Attended') != %(not_attended)s
			AND IFNULL(call_for, '') != 'Fees'
		ORDER BY called_on DESC
		""",
		{"students": tuple(pending), "not_attended": NOT_ATTENDED},
		as_dict=True,
	):
		last_calls.setdefault(call.student, call)

	not_attended = not_attended_counts(list(pending), "Pending Calls")

	records = []
	for student_id, by_category in pending.items():
		student = students.get(student_id)
		if not student:
			continue

		categories = []
		for category in CATEGORIES:
			rows = by_category.get(category, [])
			if not rows:
				continue
			categories.append(
				{
					"category": category,
					"count": len(rows),
					"due": len(rows) >= limit,
					# The day the count reached the threshold: how long the
					# family has been waiting for the call.
					"due_since": getdate(rows[limit - 1].date) if len(rows) >= limit else None,
					"last_mistake_on": getdate(rows[-1].date),
					"priority": priority_label(priority_level(len(rows))) if len(rows) >= limit else None,
					"missed": missed_calls(priority_level(len(rows)), floor=limit) if len(rows) >= limit else [],
				}
			)

		due_since = min(c["due_since"] for c in categories if c["due"])
		records.append(
			{
				"student": student_id,
				"student_name": student.student_name,
				"standard": student.standard,
				"batch": student.current_batch,
				"gender": student.gender,
				"image": student.image,
				"father_name": student.father_name,
				"mother_name": student.mother_name,
				"guardian_name": student.guardian_name,
				"phones": _phones(student),
				"categories": categories,
				"due_categories": [c["category"] for c in categories if c["due"]],
				"total_mistakes": sum(c["count"] for c in categories),
				"due_since": due_since,
				"days_pending": (getdate(today()) - due_since).days,
				"last_call": last_calls.get(student_id),
				"not_attended": not_attended.get(student_id, 0),
			}
		)

	# Longest-waiting family first.
	records.sort(key=lambda r: (r["due_since"], -r["total_mistakes"], r["student_name"] or ""))
	return {"records": records, "threshold": limit, "count_from": count_from()}


@frappe.whitelist()
def get_student_mistakes(student):
	"""The uncovered mistakes behind one student's counts, newest first."""
	_guard("read")

	rows = _uncovered_mistakes(student=student)
	for row in rows:
		row["details"] = _details(row)
	rows.reverse()
	return {"mistakes": rows}


@frappe.whitelist()
def log_call(
	student,
	categories,
	spoken_to=None,
	spoken_to_name=None,
	called_on=None,
	called_by=None,
	call_notes=None,
):
	"""Record the call home. Every mistake not yet covered in the chosen
	categories is pinned to it, so each of their counts starts again at zero.

	The mistakes are read here, not sent by the browser: the call covers what
	was on file when it was logged, including a grade entered while the dialog
	was open.
	"""
	_guard("create")

	if isinstance(categories, str):
		categories = json.loads(categories)
	categories = [c for c in (categories or []) if c in CATEGORIES]
	if not categories:
		frappe.throw(frappe._("Pick at least one category the parents were told about."))
	if not spoken_to:
		frappe.throw(frappe._("Say whom you spoke to."))
	if not called_by:
		frappe.throw(frappe._("Say who made the call."))
	if not (call_notes or "").strip():
		frappe.throw(frappe._("Write down what was spoken."))

	rows = _uncovered_mistakes(student=student, categories=categories)
	if not rows:
		frappe.throw(frappe._("There are no pending mistakes in those categories to inform."))

	doc = new_call_log(
		student,
		ATTENDED,
		"Pending Calls",
		_items(rows),
		spoken_to=spoken_to,
		spoken_to_name=spoken_to_name,
		called_on=called_on,
		called_by=called_by,
		call_notes=call_notes,
	)
	return {"name": doc.name, "mistakes": len(rows)}


def _items(rows):
	return [
		{
			"category": row.category,
			"mistake_date": row.date,
			"result": row.result,
			"details": _details(row)[:140],
			"reference_doctype": row.reference_doctype,
			"reference_name": row.reference_name,
		}
		for row in rows
	]


@frappe.whitelist()
def close_student(student, call_notes=None):
	"""Take the student off the list without a call: every uncovered mistake
	is pinned to a Closed log, so the counts start again from zero."""
	_guard("create")

	rows = _uncovered_mistakes(student=student)
	if not rows:
		frappe.throw(frappe._("There are no pending mistakes to close."))

	doc = new_call_log(student, CLOSED, "Pending Calls", _items(rows), call_notes=call_notes)
	return {"name": doc.name, "mistakes": len(rows)}


def _resolve_month(month):
	if not month:
		return get_first_day(getdate(today()))
	if isinstance(month, str) and len(month) == 7:
		return get_first_day(getdate(f"{month}-01"))
	return get_first_day(getdate(month))


@frappe.whitelist()
def get_call_history(month=None, standard=None, batch=None, gender=None):
	"""Calls made in one month, newest first. Calls only about attendance
	belong to Attendance Call Works and are left out."""
	_guard("read")

	first_day = _resolve_month(month)
	values = {
		"first_day": first_day,
		"next_month": add_months(first_day, 1),
		"doctype": DOCTYPE,
		"categories": tuple(CATEGORIES),
		"not_attended": NOT_ATTENDED,
	}
	conditions = [
		"c.called_on >= %(first_day)s",
		"c.called_on < %(next_month)s",
		"""(EXISTS (
			SELECT 1 FROM `tabParent Call Log Item` i
			WHERE i.parent = c.name AND i.parenttype = %(doctype)s AND i.category IN %(categories)s
		) OR (c.call_for = 'Pending Calls' AND c.call_status = %(not_attended)s))""",
	]
	for field, column, value in (
		("standard", "c.standard", standard),
		("batch", "c.batch", batch),
		("gender", "s.gender", gender),
	):
		if value:
			conditions.append(f"{column} = %({field})s")
			values[field] = value

	calls = frappe.db.sql(
		f"""
		SELECT c.name, c.student, c.student_name, c.standard, c.batch, s.gender, s.image,
			c.called_on, c.called_by, c.spoken_to, c.spoken_to_name, c.call_notes,
			c.categories, c.mistake_count, IFNULL(c.call_status, 'Attended') AS call_status, c.owner
		FROM `tabParent Call Log` c
		LEFT JOIN `tabStudent` s ON s.name = c.student
		WHERE {" AND ".join(conditions)}
		ORDER BY c.called_on DESC
		""",
		values,
		as_dict=True,
	)

	if calls:
		counts = frappe.db.sql(
			"""
			SELECT parent, category, COUNT(name) AS mistakes
			FROM `tabParent Call Log Item`
			WHERE parenttype = %(doctype)s AND parent IN %(parents)s
			GROUP BY parent, category
			""",
			{"doctype": DOCTYPE, "parents": tuple(c.name for c in calls)},
			as_dict=True,
		)
		by_parent = {}
		for row in counts:
			by_parent.setdefault(row.parent, {})[row.category] = row.mistakes
		for call in calls:
			found = by_parent.get(call.name, {})
			call["breakdown"] = [
				{"category": c, "count": found[c]} for c in CATEGORIES if c in found
			]
			call["closed_by"] = frappe.utils.get_fullname(call.owner)

	return {"calls": calls}
