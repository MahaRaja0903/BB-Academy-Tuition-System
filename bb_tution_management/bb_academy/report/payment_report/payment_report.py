# Copyright (c) 2026, BB Academy and contributors
# For license information, please see license.txt

import json

import frappe
from frappe import _
from frappe.utils import flt

from bb_tution_management.bb_academy.doctype.fee_invoice.fee_invoice import (
	SPLIT_UP,
	STARTING_PAYMENT,
)

# A yearly-fee invoice has no month rows: it is paid against the student's
# yearly fee as a whole, so it is labelled as such rather than as a month.
YEARLY_FEE = "Yearly Fee"

# The forms the money can come in as. The Fee Invoice records which one was used;
# invoices taken before that field existed carry nothing against it, and all of
# those were collected in cash.
CASH = "Cash"
GPAY = "GPAY"
SCANNER = "Scanner"
PAYMENT_MODES = (CASH, GPAY, SCANNER)


def execute(filters=None):
	filters = frappe._dict(filters or {})

	rows = get_data(filters)
	totals = get_totals(rows)

	# Only ever needed to add the modes up; it is not a column.
	for row in rows:
		row.pop("mode_amounts", None)

	return get_columns(), rows + get_summary_rows(totals), None, None, get_report_summary(totals)


def get_columns():
	return [
		{"fieldname": "fee_invoice", "label": _("Fee Invoice"), "fieldtype": "Link", "options": "Fee Invoice", "width": 140},
		{"fieldname": "student_name", "label": _("Student Name"), "fieldtype": "Data", "width": 300, "sticky": 1, "freeze": 1},
		{"fieldname": "standard", "label": _("Standard"), "fieldtype": "Data", "width": 140},
		{"fieldname": "amount_paid", "label": _("Amount Paid"), "fieldtype": "Currency", "width": 140},
		{"fieldname": "balance_amount", "label": _("Balance Amount"), "fieldtype": "Currency", "width": 150},
		{"fieldname": "discount_amount", "label": _("Discount Amount"), "fieldtype": "Currency", "width": 140},
		{"fieldname": "coupon_amount", "label": _("Coupon Amount"), "fieldtype": "Currency", "width": 140},
		{"fieldname": "payment_type", "label": _("Payment Type"), "fieldtype": "Data", "width": 250},
		{"fieldname": "payment_method", "label": _("Payment Method"), "fieldtype": "Data", "width": 140},
		{"fieldname": "payment_time", "label": _("Payment Time"), "fieldtype": "Data", "width": 180},
	]


def as_list(value):
	"""A MultiSelectList filter arrives as a list, but as JSON text over the API
	and as a bare string when only one value was picked."""
	if not value:
		return []

	if isinstance(value, str):
		value = value.strip()
		if not value.startswith("["):
			return [value]
		try:
			value = json.loads(value)
		except ValueError:
			return []

	return [v for v in value if v]


def get_conditions(filters, values):
	conditions = []

	if filters.get("from_date"):
		conditions.append("fi.invoice_date >= %(from_date)s")
		values["from_date"] = filters.get("from_date")

	if filters.get("to_date"):
		conditions.append("fi.invoice_date <= %(to_date)s")
		values["to_date"] = filters.get("to_date")

	standards = as_list(filters.get("standard"))
	if standards:
		conditions.append("s.standard in %(standards)s")
		values["standards"] = standards

	batches = as_list(filters.get("batch"))
	if batches:
		conditions.append("s.current_batch in %(batches)s")
		values["batches"] = batches

	if filters.get("gender"):
		conditions.append("s.gender = %(gender)s")
		values["gender"] = filters.get("gender")

	return (" and " + " and ".join(conditions)) if conditions else ""


def get_mode_amounts(invoice):
	"""How the invoice's paid amount came in, split across the payment modes.

	A Split Up invoice records the split against its Grand Total, so a part
	payment is shared out in that same proportion -- the modes always add back
	up to what was actually paid. Any other invoice came in as the single mode
	named on it, and an invoice from before the Payment Method field existed
	came in as cash.
	"""
	paid = flt(invoice.paid_amount)
	method = invoice.payment_method

	if method == SPLIT_UP:
		parts = [flt(invoice.cash), flt(invoice.gpay), flt(invoice.scanner)]
		recorded = sum(parts)

		if recorded > 0:
			if abs(recorded - paid) >= 0.01:
				# Shared out in the recorded proportion, with the rounding
				# remainder left on the last mode so the parts still add up.
				shared = [flt(paid * part / recorded, 2) for part in parts[:-1]]
				parts = shared + [flt(paid - sum(shared), 2)]

			return dict(zip(PAYMENT_MODES, parts))

		# Split Up with nothing recorded against it -- read it as cash rather
		# than dropping the payment out of the mode totals altogether.
		method = CASH

	amounts = {mode: 0.0 for mode in PAYMENT_MODES}
	amounts[method if method in (GPAY, SCANNER) else CASH] = paid

	return amounts


def get_data(filters):
	values = {"starting_payment": STARTING_PAYMENT}
	where_clause = get_conditions(filters, values)

	invoices = frappe.db.sql(
		"""
		select
			fi.name,
			fi.invoice_date,
			fi.creation,
			s.student_name,
			s.gender,
			s.standard,
			s.current_batch as batch,
			s.reason_for_discounting_starting_amount,
			s.reason_for_discounting_monthly_fees,
			fi.discount_amount,
			fi.coupon_amount,
			fi.monthly_fee,
			fi.paid_amount,
			fi.balance_amount,
			fi.payment_method,
			fi.cash,
			fi.gpay,
			fi.scanner,
			ifnull(fi.no_fee, 0) as no_fee,
			fi.no_fee_reason,
			ifnull(fi.is_starting_fee, 0) as is_starting_fee,
			ifnull(fi.yearly_fees_student, 0) as yearly_fees_student,
			-- A yearly fee paid in parts: every part after the first clears
			-- the balance left by the earlier ones.
			exists (
				select 1 from `tabFee Invoice` pfi
				where pfi.student = fi.student
					and pfi.docstatus = 1
					and ifnull(pfi.yearly_fees_student, 0) = 1
					and pfi.name != fi.name
					and pfi.creation < fi.creation
					and pfi.invoice_date > date_sub(fi.invoice_date, interval 1 year)
			) as yearly_balance,
			(
				select group_concat(fd.month order by fd.idx asc separator ', ')
				from `tabFees Invoice Details` fd
				where fd.parent = fi.name
					and fd.parenttype = 'Fee Invoice'
			) as payment_types,
			exists (
				select 1 from `tabFees Invoice Details` fd
				where fd.parent = fi.name
					and fd.parenttype = 'Fee Invoice'
					and fd.month = %(starting_payment)s
			) as has_starting_row,
			exists (
				select 1 from `tabFees Invoice Details` fd
				where fd.parent = fi.name
					and fd.parenttype = 'Fee Invoice'
					and fd.month != %(starting_payment)s
			) as has_monthly_row,
			(
				select group_concat(distinct fd.month order by fd.idx asc separator ', ')
				from `tabFees Invoice Details` fd
				where fd.parent = fi.name
					and fd.parenttype = 'Fee Invoice'
					and exists (
						select 1
						from `tabFees Invoice Details` pd
						inner join `tabFee Invoice` pfi on pfi.name = pd.parent
						where pd.parenttype = 'Fee Invoice'
							and pd.month = fd.month
							and pfi.student = fi.student
							and pfi.docstatus = 1
							and pfi.name != fi.name
							and pfi.creation < fi.creation
							and pfi.invoice_date > date_sub(fi.invoice_date, interval 1 year)
					)
			) as balance_months
		from `tabFee Invoice` fi
		inner join `tabStudent` s on s.name = fi.student
		where fi.docstatus = 1
			{where_clause}
		order by fi.creation desc
		""".format(where_clause=where_clause),
		values,
		as_dict=True,
	)

	fee_type = filters.get("fee_type")
	payment_method = filters.get("payment_method")

	data = []
	for invoice in invoices:
		is_yearly = bool(invoice.yearly_fees_student)
		has_starting = bool(invoice.is_starting_fee or invoice.has_starting_row)
		has_monthly = bool(
			invoice.has_monthly_row
			or (not is_yearly and not invoice.is_starting_fee and not invoice.payment_types)
		)

		if fee_type == STARTING_PAYMENT and not has_starting:
			continue
		if fee_type == "Monthly" and not has_monthly:
			continue
		if fee_type == YEARLY_FEE and not is_yearly:
			continue

		amounts = get_mode_amounts(invoice)

		# Filtering by a mode keeps every payment that came in that way, a Split
		# Up that was partly collected in it included.
		if payment_method and flt(amounts.get(payment_method)) <= 0:
			continue
		
		balance_months = invoice.balance_months or ""
		if is_yearly:
			payment_type_label = YEARLY_FEE
			# Tagged as a balance payment the same way a part-paid month is.
			balance_months = YEARLY_FEE if invoice.yearly_balance else ""
		elif invoice.payment_types:
			payment_type_label = invoice.payment_types
		else:
			payment_type_label = "Starting Payment" if invoice.is_starting_fee else "Monthly"

		data.append(
			frappe._dict(
				fee_invoice=invoice.name,
				student_name=invoice.student_name,
				fee_reason=get_fee_reason(invoice, has_starting, has_monthly),
				has_starting_payment=int(has_starting),
				balance_months=balance_months,
				# A No Fee invoice waives its months; it is tagged on the name
				# the way a balance is.
				no_fee=int(invoice.no_fee),
				no_fee_reason=invoice.no_fee_reason or "",
				# What a No Fee invoice let off: its Actual Amount, the fee the
				# waived months would otherwise have cost.
				no_fee_amount=flt(invoice.monthly_fee) if invoice.no_fee else 0.0,
				gender=invoice.gender,
				# The batch has no column of its own; it rides on the standard,
				# as in "10TH - I".
				standard=" - ".join(filter(None, [invoice.standard, invoice.batch])),
				payment_method=invoice.payment_method,
				payment_type=payment_type_label,
				payment_time=invoice.creation.strftime("%I:%M %p").lower() if invoice.creation else "",
				discount_amount=flt(invoice.discount_amount),
				coupon_amount=flt(invoice.coupon_amount),
				amount_paid=flt(invoice.paid_amount),
				balance_amount=flt(invoice.balance_amount),
				mode_amounts=amounts,
			)
		)

	return data


def get_fee_reason(invoice, has_starting, has_monthly):
	"""Why this student's fee was edited away from the standard amount.

	A staff member can override either fee on the Student with "Edit Fees
	Amount", and the reason they gave is what explains an invoice that comes in
	lower than the Standard / Fee Structure says it should. Only the reasons
	that bear on what this invoice was actually collected for are shown, so a
	monthly payment does not carry the note about a discounted joining fee.
	"""
	reasons = []

	if has_starting and invoice.reason_for_discounting_starting_amount:
		reasons.append(
			"{0}: {1}".format(
				_("Starting Payment"),
				invoice.reason_for_discounting_starting_amount.strip(),
			)
		)

	if has_monthly and invoice.reason_for_discounting_monthly_fees:
		reasons.append(
			"{0}: {1}".format(
				_("Monthly Fee"),
				invoice.reason_for_discounting_monthly_fees.strip(),
			)
		)

	return " | ".join(reasons)


def get_totals(rows):
	totals = frappe._dict(
		final_total=0.0,
		final_count=len(rows),
		balance_total=0.0,
		balance_count=0,
		discount_total=0.0,
		discount_count=0,
		coupon_total=0.0,
		coupon_count=0,
		no_fee_total=0.0,
		no_fee_count=0,
		mode_totals={mode: 0.0 for mode in PAYMENT_MODES},
		mode_counts={mode: 0 for mode in PAYMENT_MODES},
	)

	for row in rows:
		totals.final_total += flt(row.amount_paid)

		if flt(row.balance_amount) > 0:
			totals.balance_total += flt(row.balance_amount)
			totals.balance_count += 1

		if flt(row.discount_amount) > 0:
			totals.discount_total += flt(row.discount_amount)
			totals.discount_count += 1

		if flt(row.coupon_amount) > 0:
			totals.coupon_total += flt(row.coupon_amount)
			totals.coupon_count += 1

		if row.no_fee:
			totals.no_fee_total += flt(row.no_fee_amount)
			totals.no_fee_count += 1

		for mode, amount in row.mode_amounts.items():
			if flt(amount) > 0:
				totals.mode_totals[mode] += flt(amount)
				totals.mode_counts[mode] += 1

	return totals


def get_summary_rows(totals):
	"""The totals repeated at the foot of the table, so they travel with an
	export or a print the way the summary cards above it do not.

	Each count rides in its own row's label -- the amount columns are money, and
	a count formatted as money reads as an amount."""
	summary = [
		frappe._dict(
			student_name=_("Final Total (Count: {0})").format(totals.final_count),
			amount_paid=totals.final_total,
			is_summary=1,
		),
		frappe._dict(
			student_name=_("Balance Total (Count: {0})").format(totals.balance_count),
			balance_amount=totals.balance_total,
			is_summary=1,
		),
		frappe._dict(
			student_name=_("Discount Total (Count: {0})").format(totals.discount_count),
			discount_amount=totals.discount_total,
			is_summary=1,
		),
		frappe._dict(
			student_name=_("Coupon Total (Count: {0})").format(totals.coupon_count),
			coupon_amount=totals.coupon_total,
			is_summary=1,
		),
		frappe._dict(
			student_name=_("No Fee Total (Count: {0})").format(totals.no_fee_count),
			amount_paid=totals.no_fee_total,
			is_summary=1,
		),
	]

	for mode in PAYMENT_MODES:
		summary.append(
			frappe._dict(
				student_name=_("{0} Total (Count: {1})").format(
					_(mode), totals.mode_counts[mode]
				),
				amount_paid=totals.mode_totals[mode],
				is_summary=1,
			)
		)

	# A blank line so the totals read as a block of their own rather than as
	# another student's payment.
	return [frappe._dict(is_summary=1)] + summary


def get_report_summary(totals):
	"""The figures behind the summary cards. Each one names the card it sits on,
	which the report's script uses to draw a card per pair of total and count."""
	currency = frappe.db.get_default("currency") or "INR"

	def money(card, label, value, indicator="Blue"):
		return {
			"card": card,
			"label": label,
			"value": value,
			"datatype": "Currency",
			"currency": currency,
			"indicator": indicator,
		}

	def count(card, label, value):
		return {"card": card, "label": label, "value": value, "datatype": "Int", "indicator": "Grey"}

	return [
		money("received", _("Final Total"), totals.final_total, "Green"),
		count("received", _("Final Count"), totals.final_count),
		money("balance", _("Balance Total"), totals.balance_total, "Red" if totals.balance_total else "Green"),
		count("balance", _("Balance Count"), totals.balance_count),
		money("discount", _("Discount Total"), totals.discount_total),
		count("discount", _("Discount Count"), totals.discount_count),
		money("coupon", _("Coupon Total"), totals.coupon_total),
		count("coupon", _("Coupon Count"), totals.coupon_count),
		money("no_fee", _("No Fee Total"), totals.no_fee_total, "Orange"),
		count("no_fee", _("No Fee Count"), totals.no_fee_count),
		money("cash", _("Cash Total"), totals.mode_totals[CASH]),
		count("cash", _("Cash Count"), totals.mode_counts[CASH]),
		money("gpay", _("GPay Total"), totals.mode_totals[GPAY]),
		count("gpay", _("GPay Count"), totals.mode_counts[GPAY]),
		money("scanner", _("Scanner Total"), totals.mode_totals[SCANNER]),
		count("scanner", _("Scanner Count"), totals.mode_counts[SCANNER]),
	]
