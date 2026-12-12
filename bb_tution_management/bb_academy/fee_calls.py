"""Pending Fee Calls: active students who still owe fees after the due date.

A month falls due on the student's fees_due_date (a 30/31 due day lands on the
month's last day in shorter months; a student without a due day is counted as
due at the month's end). Once that day has passed, any month that is not
settled is listed:

- Not Paid -- nothing paid into the month yet.
- Balance  -- part paid; the rest is still owed.

The starting payment counts from the admission date. Scholarship students and
months marked No Fees / Reserved / Not Joined / Refunded are left out.
"""

from calendar import monthrange
from datetime import date

import frappe
from frappe.utils import add_months, cint, date_diff, flt, getdate, today

from bb_tution_management.bb_academy.doctype.fee_invoice.fee_invoice import (
	MONTH_NAMES,
	NO_FEES,
	RESERVED,
	SETTLED_STATUSES,
	STARTING_PAYMENT,
	get_month_amount,
)
from bb_tution_management.bb_academy.pending_calls import _phones

NOT_PAID, BALANCE = "Not Paid", "Balance"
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


def _overdue_rows(student, on_date):
	"""(row, due_date) for each payment row whose due date has passed."""
	# The k-th "April" row belongs to the k-th April of the academic year.
	by_name = {}
	for first in _academic_month_dates(student.academic_year):
		by_name.setdefault(MONTH_NAMES[first.month - 1], []).append(first)

	seen = {}
	for row in student.get("payment_details", []):
		if row.month == STARTING_PAYMENT:
			due = getdate(student.admission_date) if student.admission_date else None
		else:
			index = seen.get(row.month, 0)
			seen[row.month] = index + 1
			firsts = by_name.get(row.month) or []
			due = _due_date(firsts[index], student.fees_due_date) if index < len(firsts) else None
		if due and due < on_date:
			yield row, due


@frappe.whitelist()
def get_pending_fee_calls(standard=None, batch=None):
	_guard()
	on_date = getdate(today())

	filters = {"status": "Active", "scholarship_student": 0}
	if standard:
		filters["standard"] = standard
	if batch:
		filters["current_batch"] = batch

	students = []
	for name in frappe.get_all("Student", filters=filters, pluck="name", order_by="student_name asc"):
		student = frappe.get_doc("Student", name)
		months = []
		for row, due in _overdue_rows(student, on_date):
			if row.status in SKIP_STATUSES:
				continue
			billable = flt(row.amount_need_to_pay) or get_month_amount(student, row.month)
			paid = flt(row.amount_paid)
			owed = round(max(0.0, billable - paid - flt(row.discount_amount)))
			if owed <= 0:
				continue
			months.append(
				{
					"month": row.month if row.month == STARTING_PAYMENT else f"{row.month} {due.year}",
					"due_date": due,
					"days_overdue": date_diff(on_date, due),
					"kind": BALANCE if paid > 0 else NOT_PAID,
					"billable": round(billable),
					"paid": round(paid),
					"owed": owed,
				}
			)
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
				"not_paid_amount": sum(m["owed"] for m in months if m["kind"] == NOT_PAID),
				"balance_amount": sum(m["owed"] for m in months if m["kind"] == BALANCE),
				"has_not_paid": any(m["kind"] == NOT_PAID for m in months),
				"has_balance": any(m["kind"] == BALANCE for m in months),
				"max_days_overdue": max(m["days_overdue"] for m in months),
			}
		)

	students.sort(key=lambda s: (-s["max_days_overdue"], s["student_name"] or ""))
	return {"on_date": on_date, "students": students}
