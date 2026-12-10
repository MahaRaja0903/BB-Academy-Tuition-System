# Copyright (c) 2026, Maha Raja  and contributors
# For license information, please see license.txt

"""Screen: Fees (summary card, month-wise list, receipts with PDF download).

    GET fees.get_fees            summary + every month of the academic year
    GET fees.get_receipts        paid invoices, newest first
    GET fees.download_receipt    the receipt PDF (Fee Invoice Modern Print)
    POST fees.start_payment      open a Razorpay order for the chosen months
    POST fees.confirm_payment    after checkout: verify, invoice, return the receipt

The Student's own total_pending_amount covers the whole academic year,
months not yet due included. Shown raw it would tell a parent in June that
they owe for next March, so this screen splits it: `due_now` is what has
fallen due by today, `upcoming` the rest.
"""

import calendar
import datetime

import frappe
from frappe import _
from frappe.utils import cint, flt, getdate, today

from bb_tution_management.bb_academy.doctype.fee_invoice.fee_invoice import (
	MONTH_NAMES,
	NO_FEES,
	PAID_BY_STARTING_PAYMENT,
	REFUNDED,
	STARTING_PAYMENT,
	WHATSAPP_PRINT_FORMAT,
	get_month_amount,
)
from bb_tution_management.bb_academy import online_fee_payment
from bb_tution_management.mobile_api.utils import child_card, current_mobile, get_child, parent_api

RECEIPT_PRINT_FORMAT = WHATSAPP_PRINT_FORMAT

# Parent-facing wording for each Student Payment Detail status.
CLOSED_STATUSES = {
	"Paid": "Paid",
	PAID_BY_STARTING_PAYMENT: "Covered by starting payment",
	REFUNDED: "Refunded",
	NO_FEES: "No fee",
}


def _academic_calendar(academic_year):
	"""[(month name, year, month number)] in order across the academic year."""
	if not academic_year:
		return []
	start, end = frappe.db.get_value("Academic Year", academic_year, ["start_date", "end_date"]) or (
		None,
		None,
	)
	if not start or not end:
		return []
	start, end = getdate(start), getdate(end)
	out, y, m = [], start.year, start.month
	while (y, m) <= (end.year, end.month):
		out.append((MONTH_NAMES[m - 1], y, m))
		y, m = (y + 1, 1) if m == 12 else (y, m + 1)
	return out


def _due_date(year, month, due_day):
	last = calendar.monthrange(year, month)[1]
	return datetime.date(year, month, min(max(cint(due_day), 1), last))


def _next_slot(slots, month_name, fallback):
	"""The next unused (year, month) of the academic year for this month name."""
	if slots.get(month_name):
		return slots[month_name].pop(0)
	if month_name in MONTH_NAMES:
		return fallback.year, MONTH_NAMES.index(month_name) + 1
	return fallback.year, fallback.month


def fee_months(student_doc):
	"""Each payment row with its real calendar month, due date and what is
	still owed. Rows repeat a month name when the academic year runs 13 months
	(April to April), so they are matched to the calendar in order."""
	slots = {}
	for name, year, month in _academic_calendar(student_doc.academic_year):
		slots.setdefault(name, []).append((year, month))

	today_ = getdate(today())
	joined = getdate(student_doc.get("rejoined_date") or student_doc.admission_date or None) \
		if (student_doc.get("rejoined_date") or student_doc.admission_date) else None
	rows = []
	for row in student_doc.get("payment_details", []):
		if row.status == "Not Joined":
			continue

		if row.month == STARTING_PAYMENT:
			label = _("Starting Payment")
			due = getdate(student_doc.admission_date) if student_doc.admission_date else today_
			sort_key = (0, 0)
		else:
			year, month = _next_slot(slots, row.month, today_)
			label = f"{row.month} {year}"
			due = _due_date(year, month, student_doc.fees_due_date)
			# A joining (or rejoining) month falls due on the day they joined,
			# not on a due day that came before they were on the roll.
			if joined and (joined.year, joined.month) == (year, month):
				due = max(due, joined)
			sort_key = (year, month)

		if row.status in CLOSED_STATUSES:
			outstanding = 0.0
			status = CLOSED_STATUSES[row.status]
		else:
			billable = flt(row.amount_need_to_pay) or get_month_amount(student_doc, row.month)
			outstanding = max(0.0, billable - flt(row.amount_paid) - flt(row.discount_amount))
			if outstanding <= 0:
				status = "Paid"
			elif due > today_:
				status = "Upcoming"
			elif flt(row.amount_paid) > 0:
				status = "Partially paid"
			elif due < today_:
				status = "Overdue"
			else:
				status = "Due today"

		rows.append(
			{
				"month": row.month,
				"label": label,
				"due_date": due,
				"amount": flt(row.amount_need_to_pay) or get_month_amount(student_doc, row.month),
				"paid": flt(row.amount_paid),
				"discount": flt(row.discount_amount) + flt(row.coupon_amount),
				"outstanding": outstanding,
				"paid_on": row.date,
				"status": status,
				"is_due": bool(outstanding and due <= today_),
				"_sort": sort_key,
			}
		)

	rows.sort(key=lambda r: r.pop("_sort"))
	return rows


def fee_summary(student_doc, months=None):
	"""The numbers on the Fees card (and on Home)."""
	months = months if months is not None else fee_months(student_doc)
	due_now = sum(m["outstanding"] for m in months if m["is_due"])
	upcoming = [m for m in months if m["outstanding"] and not m["is_due"]]
	overdue = [m for m in months if m["status"] == "Overdue"]
	unpaid = [m for m in months if m["is_due"]]

	summary = {
		"monthly_fee": flt(student_doc.monthly_fee),
		"due_day": cint(student_doc.fees_due_date) or None,
		"total_paid": flt(student_doc.total_paid_amount),
		"due_now": due_now,
		"overdue_months": len(overdue),
		"upcoming_total": sum(m["outstanding"] for m in upcoming),
		"next_due": (
			{"label": upcoming[0]["label"], "due_date": upcoming[0]["due_date"], "amount": upcoming[0]["outstanding"]}
			if upcoming
			else None
		),
		# The earliest month still unpaid past its due date, so Home can say
		# when the money was due.
		"oldest_due": (
			{"label": unpaid[0]["label"], "due_date": unpaid[0]["due_date"], "amount": unpaid[0]["outstanding"]}
			if unpaid
			else None
		),
		"scholarship": cint(student_doc.scholarship_student),
		"yearly_plan": None,
	}

	if cint(student_doc.yearly_fees_student):
		summary["yearly_plan"] = {
			"amount": flt(student_doc.yearly_fees_amount),
			"pending": flt(student_doc.yearly_fees_pending_amount),
			"payments": [
				{"date": r.payment_date, "amount": flt(r.amount_paid)}
				for r in student_doc.get("yearly_payment_details", [])
			],
		}
		summary["due_now"] = flt(student_doc.yearly_fees_pending_amount)

	return summary


# ---------------------------------------------------------------------------
# endpoints
# ---------------------------------------------------------------------------


@frappe.whitelist(allow_guest=True, methods=["GET"])
@parent_api
def get_fees(student):
	child = get_child(student)
	doc = frappe.get_doc("Student", child.name)
	months = fee_months(doc)
	return {
		"student": child_card(child),
		"academic_year": doc.academic_year,
		"summary": fee_summary(doc, months),
		"months": months,
		"recent_receipts": _receipts(child.name, limit=3),
		"online_payment": online_fee_payment.online_payment_info(doc, months),
	}


@frappe.whitelist(allow_guest=True, methods=["POST"])
@parent_api
def start_payment(student, months=None):
	"""months: the labels from get_fees `online_payment.payable` (a prefix of
	it), as a list or a JSON string. Ignored for a yearly fees student, who
	pays what is pending. Returns the Razorpay checkout options."""
	child = get_child(student)
	if isinstance(months, str):
		months = frappe.parse_json(months) if months.strip().startswith("[") else [months]
	doc = frappe.get_doc("Student", child.name)
	return online_fee_payment.create_order(doc, months or [], mobile=current_mobile())


@frappe.whitelist(allow_guest=True, methods=["POST"])
@parent_api
def confirm_payment(student, order_id, payment_id=None, signature=None):
	"""Called when checkout reports success (and again to check on a payment
	whose confirmation was lost). The server asks Razorpay itself, so this is
	safe to call any number of times."""
	child = get_child(student)
	payment = frappe.db.get_value(
		online_fee_payment.DOCTYPE, {"razorpay_order_id": order_id}, ["name", "student"], as_dict=True
	)
	if not payment or payment.student != child.name:
		raise frappe.PermissionError(_("Payment not found."))
	if payment_id and signature and not online_fee_payment.verify_signature(order_id, payment_id, signature):
		frappe.throw(_("The payment could not be verified. If money was taken, it will be settled within an hour."))
	doc = online_fee_payment.complete_payment(order_id, payment_id, confirmed_by="App")
	return online_fee_payment.payment_result(doc)


def _receipts(student, limit=50, start=0):
	invoices = frappe.get_all(
		"Fee Invoice",
		filters={"student": student, "docstatus": 1},
		fields=[
			"name",
			"invoice_date",
			"grand_total",
			"paid_amount",
			"discount_amount",
			"coupon_amount",
			"payment_method",
			"no_fee",
		],
		order_by="invoice_date desc, creation desc",
		limit_start=cint(start),
		limit_page_length=cint(limit),
	)
	if not invoices:
		return []

	months = {}
	for row in frappe.get_all(
		"Fees Invoice Details",
		filters={"parenttype": "Fee Invoice", "parent": ["in", [i.name for i in invoices]]},
		fields=["parent", "month"],
		order_by="idx asc",
	):
		months.setdefault(row.parent, []).append(row.month)

	return [
		{
			"receipt_no": inv.name,
			"date": inv.invoice_date,
			"amount": flt(inv.paid_amount) or flt(inv.grand_total),
			"discount": flt(inv.discount_amount) + flt(inv.coupon_amount),
			"payment_method": inv.payment_method,
			"months": months.get(inv.name, []),
			"no_fee": cint(inv.no_fee),
			"download": f"/api/method/bb_tution_management.mobile_api.fees.download_receipt"
			f"?student={student}&receipt_no={inv.name}",
		}
		for inv in invoices
	]


@frappe.whitelist(allow_guest=True, methods=["GET"])
@parent_api
def get_receipts(student, start=0, limit=20):
	child = get_child(student)
	return {
		"student": child_card(child),
		"receipts": _receipts(child.name, limit=min(cint(limit) or 20, 100), start=start),
	}


@frappe.whitelist(allow_guest=True, methods=["GET"])
@parent_api
def download_receipt(student, receipt_no):
	"""Streams the PDF. The app saves it to Downloads and opens a share sheet."""
	child = get_child(student)
	invoice = frappe.db.get_value("Fee Invoice", receipt_no, ["student", "docstatus"], as_dict=True)
	if not invoice or invoice.student != child.name or invoice.docstatus != 1:
		raise frappe.PermissionError(_("Receipt not found."))

	# get_print checks the session user's print permission; the parent is a
	# Guest whose access was checked above.
	frappe.flags.ignore_print_permissions = True
	try:
		pdf = frappe.get_print("Fee Invoice", receipt_no, print_format=RECEIPT_PRINT_FORMAT, as_pdf=True)
	finally:
		frappe.flags.ignore_print_permissions = False

	frappe.local.response.filename = f"Receipt-{receipt_no.replace('/', '-')}.pdf"
	frappe.local.response.filecontent = pdf
	frappe.local.response.type = "pdf"
