"""Pending Fee Calls: active students who still owe fees after the due date.

A month falls due on the student's fees_due_date (a 30/31 due day lands on the
month's last day in shorter months; a student without a due day is counted as
due at the month's end). Once that day has passed, any month that is not
settled is listed:

- Not Paid -- nothing paid into the month yet.
- Balance  -- part paid; the rest is still owed.

Each owed line is also one of three fee types, which the page filters by:

- Monthly Fee   -- a month of the monthly fee.
- Starting Fees -- the starting payment, due from the admission date.
- Yearly        -- a yearly-fees student's unpaid yearly amount, due from the
                   admission date. Their monthly rows are not billed, so only
                   the yearly pending amount is chased.

Scholarship students and months marked No Fees / Reserved / Not Joined /
Refunded are left out.

Discontinued students are listed too (flagged, so the page can show them as
Discontinue Pending Fees). Their months up to the one they left in are owed as
usual; the month they left in is owed in full if they attended even one class
in it (Present, Late or Early Out), and falls due on the day they left if that
is earlier than the due day. Months after they left are not owed.

Every fee call is a Parent Call Log with call_for "Fees": an answered call
(whom they spoke to, when they will pay and what was said) or a Not Attended ring nobody picked
up (pending_calls.log_not_attended). A call does not take the student off
the list -- only paying does -- so each card carries its call trail.

A parent's complaint taken on a fee call is a Parent Complaint raised from
"Fees" (complaints.raise_complaint) and followed up on Complaint Calls.
"""

from calendar import monthrange
from datetime import date

import frappe
from frappe.utils import add_months, cint, date_diff, flt, get_first_day, get_fullname, getdate, today

from bb_tution_management.bb_academy.doctype.fee_invoice.fee_invoice import (
	MONTH_NAMES,
	NO_FEES,
	RESERVED,
	SETTLED_STATUSES,
	STARTING_PAYMENT,
	get_month_amount,
)
from bb_tution_management.bb_academy.pending_calls import (
	ATTENDED,
	NOT_ATTENDED,
	_phones,
	new_call_log,
	not_attended_counts,
)
from bb_tution_management.bb_academy.pending_calls import _guard as _guard_calls

FEES = "Fees"
# Calls listed on a card, newest first.
CARD_CALLS = 10

NOT_PAID, BALANCE = "Not Paid", "Balance"
ACTIVE, DISCONTINUED = "Active", "Discontinued"
# Attendance that counts as having come to class.
ATTENDED_STATUSES = ("Present", "Late", "Early Outs")
MONTHLY, STARTING, YEARLY = "Monthly Fee", "Starting Fees", "Yearly"
SKIP_STATUSES = set(SETTLED_STATUSES) | {NO_FEES, RESERVED}


def _guard():
	if not frappe.has_permission("Student", "read"):
		frappe.throw(frappe._("Not permitted to read Students"), frappe.PermissionError)


def _academic_month_dates(academic_year):
	"""First day of each month of the academic year, in order."""
	if not academic_year:
		return []
	ay = frappe.get_cached_doc("Academic Year", academic_year)
	if not ay.start_date or not ay.end_date:
		return []
	start = getdate(ay.start_date).replace(day=1)
	end = getdate(ay.end_date)
	months = []
	current = start
	while current <= end:
		months.append(current)
		current = getdate(add_months(current, 1))
	return months


def _due_date(first_of_month, due_day):
	last = monthrange(first_of_month.year, first_of_month.month)[1]
	day = min(cint(due_day), last) if cint(due_day) > 0 else last
	return date(first_of_month.year, first_of_month.month, day)


def _attended_days(student, first, last):
	return frappe.db.count(
		"Student Attendance",
		{
			"student": student,
			"attendance_date": ["between", [first, last]],
			"status": ["in", ATTENDED_STATUSES],
		},
	)


def _overdue_rows(student, on_date, left=None):
	"""(row, due_date, attended) for each payment row whose due date has passed.

	`left` is a discontinued student's discontinue date: later months are
	skipped, and the month they left in counts only if they attended a class
	in it (`attended` is that count, else None)."""
	# The k-th "April" row belongs to the k-th April of the academic year.
	by_name = {}
	for first in _academic_month_dates(student.academic_year):
		by_name.setdefault(MONTH_NAMES[first.month - 1], []).append(first)

	left_month = get_first_day(left) if left else None
	seen = {}
	for row in student.get("payment_details", []):
		attended = None
		if row.month == STARTING_PAYMENT:
			due = getdate(student.admission_date) if student.admission_date else None
		else:
			index = seen.get(row.month, 0)
			seen[row.month] = index + 1
			firsts = by_name.get(row.month) or []
			if index >= len(firsts):
				continue
			first = firsts[index]
			due = _due_date(first, student.fees_due_date)
			if left_month:
				if first > left_month:
					continue
				if first == left_month:
					attended = _attended_days(student.name, first, left)
					if not attended:
						continue
					due = min(due, left)
		if due and due < on_date:
			yield row, due, attended


@frappe.whitelist()
def get_pending_fee_calls(standard=None, batch=None):
	_guard()
	on_date = getdate(today())

	filters = {"status": ["in", [ACTIVE, DISCONTINUED]], "scholarship_student": 0}
	if standard:
		filters["standard"] = standard
	if batch:
		filters["current_batch"] = batch

	students = []
	for name in frappe.get_all("Student", filters=filters, pluck="name", order_by="student_name asc"):
		student = frappe.get_doc("Student", name)
		discontinued = student.status == DISCONTINUED
		left = getdate(student.discontinued__date) if discontinued and student.discontinued__date else None
		if discontinued and not left:
			# No date to stop at: every later month would read as owed.
			continue
		if cint(student.yearly_fees_student):
			months = _yearly_owed(student, on_date)
		else:
			months = _monthly_owed(student, on_date, left)
		if not months:
			continue

		months.sort(key=lambda m: m["due_date"])
		info = frappe._dict(student.as_dict())
		students.append(
			{
				"student": student.name,
				"student_name": student.student_name,
				"standard": student.standard,
				"batch": student.current_batch,
				"gender": student.gender,
				"image": student.image,
				"father_name": student.father_name,
				"mother_name": student.mother_name,
				"guardian_name": student.guardian_name,
				"phones": _phones(info),
				"fees_due_date": cint(student.fees_due_date),
				"months": months,
				"total_owed": sum(m["owed"] for m in months),
				"yearly_fees_student": cint(student.yearly_fees_student),
				"discontinued": int(discontinued),
				"discontinued_date": left,
				"max_days_overdue": max(m["days_overdue"] for m in months),
			}
		)

	_attach_calls(students)
	students.sort(key=lambda s: (-s["max_days_overdue"], s["student_name"] or ""))
	return {"on_date": on_date, "students": students}


def _attach_calls(students):
	"""Each student's fee calls (newest first), last call, and this month's
	unanswered rings."""
	ids = [s["student"] for s in students]
	calls = {}
	if ids:
		for call in frappe.db.sql(
			"""
			SELECT name, student, called_on, called_by, spoken_to, spoken_to_name, expected_pay_date, call_notes,
				IFNULL(call_status, 'Attended') AS call_status
			FROM `tabParent Call Log`
			WHERE student IN %(students)s AND call_for = %(call_for)s
			ORDER BY called_on DESC, creation DESC
			""",
			{"students": tuple(ids), "call_for": FEES},
			as_dict=True,
		):
			calls.setdefault(call.student, []).append(call)
	missed = not_attended_counts(ids, FEES)
	from bb_tution_management.bb_academy.complaints import open_complaints

	complaints = open_complaints(ids, complaint_for=FEES) if ids else {}
	for s in students:
		mine = calls.get(s["student"], [])
		s["calls"] = mine[:CARD_CALLS]
		s["call_count"] = len(mine)
		s["last_call"] = mine[0] if mine else None
		s["not_attended"] = missed.get(s["student"], 0)
		s["open_complaints"] = complaints.get(s["student"], 0)


@frappe.whitelist()
def log_fee_call(
	student, spoken_to=None, expected_pay_date=None, called_on=None, called_by=None, call_notes=None
):
	"""An answered fee call: whom they spoke to, when they will pay and what was said."""
	_guard_calls("create")
	if not spoken_to:
		frappe.throw(frappe._("Say whom you spoke to."))
	if not expected_pay_date:
		frappe.throw(frappe._("Say when they will pay (Expected Pay Date)."))
	if not called_by:
		frappe.throw(frappe._("Say who made the call."))
	if not (call_notes or "").strip():
		frappe.throw(frappe._("Write down what was spoken."))
	doc = new_call_log(
		student,
		ATTENDED,
		FEES,
		spoken_to=spoken_to,
		expected_pay_date=getdate(expected_pay_date),
		called_on=called_on,
		called_by=called_by,
		call_notes=call_notes,
	)
	return {"name": doc.name}


@frappe.whitelist()
def get_fee_call_history(month=None, standard=None, batch=None):
	"""Fee calls in one month, answered and not, newest first."""
	_guard_calls("read")
	first_day = get_first_day(getdate(f"{month}-01" if month and len(month) == 7 else (month or today())))
	values = {"first_day": first_day, "next_month": add_months(first_day, 1), "call_for": FEES}
	conditions = ["c.call_for = %(call_for)s", "c.called_on >= %(first_day)s", "c.called_on < %(next_month)s"]
	for field, column, value in (("standard", "c.standard", standard), ("batch", "c.batch", batch)):
		if value:
			conditions.append(f"{column} = %({field})s")
			values[field] = value
	calls = frappe.db.sql(
		f"""
		SELECT c.name, c.student, c.student_name, c.standard, c.batch, s.image, s.status AS student_status,
			c.called_on, c.called_by, c.spoken_to, c.spoken_to_name, c.expected_pay_date, c.call_notes,
			IFNULL(c.call_status, 'Attended') AS call_status, c.owner
		FROM `tabParent Call Log` c
		LEFT JOIN `tabStudent` s ON s.name = c.student
		WHERE {" AND ".join(conditions)}
		ORDER BY c.called_on DESC, c.creation DESC
		""",
		values,
		as_dict=True,
	)
	for call in calls:
		call["logged_by"] = get_fullname(call.pop("owner"))
	return {
		"calls": calls,
		"attended": sum(1 for c in calls if c.call_status == ATTENDED),
		"not_attended": sum(1 for c in calls if c.call_status == NOT_ATTENDED),
	}


def _owed_line(label, fee_type, due, billable, paid, owed, on_date):
	return {
		"month": label,
		"fee_type": fee_type,
		"due_date": due,
		"days_overdue": date_diff(on_date, due),
		"kind": BALANCE if paid > 0 else NOT_PAID,
		"billable": round(billable),
		"paid": round(paid),
		"owed": owed,
	}


def _monthly_owed(student, on_date, left=None):
	"""Overdue starting payment and monthly fee lines of a monthly student."""
	months = []
	for row, due, attended in _overdue_rows(student, on_date, left):
		if row.status in SKIP_STATUSES:
			continue
		billable = flt(row.amount_need_to_pay) or get_month_amount(student, row.month)
		paid = flt(row.amount_paid)
		owed = round(max(0.0, billable - paid - flt(row.discount_amount)))
		if owed <= 0:
			continue
		starting = row.month == STARTING_PAYMENT
		line = _owed_line(
			row.month if starting else f"{row.month} {due.year}",
			STARTING if starting else MONTHLY,
			due,
			billable,
			paid,
			owed,
			on_date,
		)
		# The month they left in: owed in full for the classes they came to.
		line["left_month_attended"] = attended
		months.append(line)
	return months


def _yearly_owed(student, on_date):
	"""The unpaid yearly amount of a yearly-fees student, once admitted."""
	owed = round(flt(student.yearly_fees_pending_amount))
	if owed <= 0 or not student.admission_date:
		return []
	due = getdate(student.admission_date)
	if due >= on_date:
		return []
	billable = flt(student.yearly_fees_amount) or owed
	paid = sum(flt(r.amount_paid) for r in student.get("yearly_payment_details", []))
	return [_owed_line("Yearly Fees", YEARLY, due, billable, paid, owed, on_date)]
