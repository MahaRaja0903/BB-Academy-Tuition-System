# Copyright (c) 2026, BB Academy and contributors
# For license information, please see license.txt

"""Online fee payment through Razorpay, for the parent app.

    1. create_order     the parent picks what to pay; the server works out the
                        amount itself, checks a Fee Invoice for it would pass,
                        and opens a Razorpay order (a Fee Online Payment row).
    2. Razorpay checkout runs in the app.
    3. complete_payment the app (or the webhook, or the hourly check) reports
                        the payment; the server fetches it from Razorpay, and
                        once it is captured for the order's exact amount
                        creates and submits the Fee Invoice.

complete_payment is idempotent and locks the Fee Online Payment row, so the
app, the webhook and the hourly check can all report the same payment and
only one invoice is made. Money taken but not invoiced (the fees changed at
the counter meanwhile, say) leaves the row as Needs Attention for the office.

The API Key and Secret live in Razorpay Settings (Payments app); the switch
and the webhook secret in BB Academy Settings.
"""

import hashlib
import hmac
import json

import frappe
from frappe import _
from frappe.utils import add_to_date, cint, flt, now_datetime, today

from bb_tution_management.bb_academy.doctype.fee_invoice.fee_invoice import (
	NO_FEES,
	PAID_BY_STARTING_PAYMENT,
	REFUNDED,
	STARTING_PAYMENT,
	get_advance_months,
	get_payment_row,
)

DOCTYPE = "Fee Online Payment"
PAYMENT_METHOD = "Razorpay"
CURRENCY = "INR"

# An order nobody paid is given up on after this long.
ORDER_TTL_HOURS = 48


class OnlinePaymentError(frappe.ValidationError):
	pass


# ---------------------------------------------------------------------------
# settings
# ---------------------------------------------------------------------------


def razorpay_keys():
	"""(key_id, key_secret) from Razorpay Settings, or None when not set up."""
	if not frappe.db.exists("DocType", "Razorpay Settings"):
		return None
	settings = frappe.get_single("Razorpay Settings")
	key = (settings.api_key or "").strip()
	secret = settings.get_password("api_secret", raise_exception=False) if key else None
	return (key, secret.strip()) if key and secret else None


def is_enabled():
	return bool(
		cint(frappe.db.get_single_value("BB Academy Settings", "enable_online_fee_payment"))
		and razorpay_keys()
	)


def _client():
	import razorpay

	keys = razorpay_keys()
	if not keys:
		frappe.throw(_("Online payment is not available right now. Please pay at the academy office."))
	return razorpay.Client(auth=keys)


def _paise(amount):
	return int(round(flt(amount) * 100))


# ---------------------------------------------------------------------------
# what can be paid
# ---------------------------------------------------------------------------


def _advance_months_blocked(student_doc):
	"""Months the starting payment pays for in advance, while it is still
	open: they are settled by paying the starting payment, never on their own
	(FeeInvoice.validate_starting_payment_months)."""
	starting_row = get_payment_row(student_doc, STARTING_PAYMENT)
	starting_open = (
		flt(student_doc.starting_payment) > 0
		and starting_row is not None
		and starting_row.status not in (REFUNDED, NO_FEES)
		and flt(starting_row.pending) > 0
	)
	return {m for m in get_advance_months(student_doc) if m} if starting_open else set()


def payable_labels(student_doc, months):
	"""Labels of the fee_months rows a parent may pay online, oldest first.

	Paid in order: a later month can only be paid along with every month
	before it, which the app enforces and create_order checks again.
	"""
	if cint(student_doc.yearly_fees_student):
		return []

	blocked = _advance_months_blocked(student_doc)
	invoiced = set(
		frappe.db.sql_list(
			"""select distinct d.month from `tabFees Invoice Details` d
			join `tabFee Invoice` i on i.name = d.parent and d.parenttype = 'Fee Invoice'
			where i.student = %s and i.docstatus != 2""",
			student_doc.name,
		)
	)
	seen = set()
	out = []
	for m in months:
		if m["outstanding"] < 1:
			continue
		if m["month"] in blocked and m["paid"] <= 0:
			continue
		# Already on an invoice with nothing pending on the ledger: the ledger
		# is out of step and FeeInvoice.validate_duplicate_invoice would refuse
		# it, so the office settles it, not the app.
		row = get_payment_row(student_doc, m["month"])
		if m["month"] in invoiced and m["month"] != STARTING_PAYMENT and not (row and flt(row.pending) > 0):
			continue
		# A 13-month year repeats a month name; an invoice row names only the
		# month, so the later one waits until the earlier one is settled.
		if m["month"] in seen:
			continue
		seen.add(m["month"])
		out.append(m["label"])
	return out


def online_payment_info(student_doc, months):
	"""The `online_payment` block of fees.get_fees."""
	if not is_enabled():
		return {"enabled": False}
	info = {"enabled": True, "gateway": PAYMENT_METHOD, "payable": payable_labels(student_doc, months)}
	if cint(student_doc.yearly_fees_student):
		info["yearly_amount"] = round(flt(student_doc.yearly_fees_pending_amount))
	return info


def _invoice_rows(student_doc, months, labels):
	"""(Fees Details rows, total) for the chosen labels, amounts from the server."""
	from bb_tution_management.mobile_api.fees import fee_months  # noqa: avoid import cycle

	if cint(student_doc.yearly_fees_student):
		amount = round(flt(student_doc.yearly_fees_pending_amount))
		if amount < 1:
			frappe.throw(_("The yearly fees are already fully paid."), OnlinePaymentError)
		return [], amount

	months = months if months is not None else fee_months(student_doc)
	payable = payable_labels(student_doc, months)
	labels = [lb for lb in (labels or []) if lb]
	if not labels:
		frappe.throw(_("Choose the months to pay."), OnlinePaymentError)
	if len(set(labels)) != len(labels) or set(labels) - set(payable):
		frappe.throw(_("The fees have changed. Pull down to refresh and try again."), OnlinePaymentError)
	if payable[: len(labels)] != [lb for lb in payable if lb in labels]:
		frappe.throw(_("Pay the earlier months first."), OnlinePaymentError)

	by_label = {m["label"]: m for m in months}
	rows, total = [], 0
	for label in payable[: len(labels)]:
		m = by_label[label]
		row = get_payment_row(student_doc, m["month"])
		billed = flt(row.amount_need_to_pay) if row and flt(row.amount_need_to_pay) else flt(m["amount"])
		need = round(billed - (flt(row.amount_paid) if row else 0))
		pay = min(round(m["outstanding"]), need)
		rows.append({"month": m["month"], "amount_need_to_pay": need, "paid_amount": pay})
		total += pay
	if total < 1:
		frappe.throw(_("Nothing is due for the chosen months."), OnlinePaymentError)
	return rows, total


def _build_invoice(student, rows, amount, remark=None):
	invoice = frappe.new_doc("Fee Invoice")
	invoice.student = student
	invoice.invoice_date = today()
	invoice.payment_method = PAYMENT_METHOD
	invoice.paid_amount = amount
	invoice.monthly_fee = amount
	for row in rows:
		invoice.append("fees_details", dict(row, remarks=remark))
	return invoice


# ---------------------------------------------------------------------------
# 1. order
# ---------------------------------------------------------------------------


def create_order(student_doc, labels, mobile=None, months=None):
	if not is_enabled():
		frappe.throw(_("Online payment is not available right now. Please pay at the academy office."))

	rows, amount = _invoice_rows(student_doc, months, labels)

	# Fail now, not after the money is taken, if the invoice would not pass.
	_build_invoice(student_doc.name, rows, amount).run_method("validate")

	payment = frappe.get_doc(
		{
			"doctype": DOCTYPE,
			"student": student_doc.name,
			"parent_mobile": mobile,
			"status": "Created",
			"amount": amount,
			"currency": CURRENCY,
			"is_yearly": cint(student_doc.yearly_fees_student),
			"months": "\n".join(r["month"] for r in rows),
		}
	).insert(ignore_permissions=True)

	try:
		order = _client().order.create(
			{
				"amount": _paise(amount),
				"currency": CURRENCY,
				"receipt": payment.name,
				"payment_capture": 1,
				"notes": {
					"student": student_doc.name,
					"student_name": student_doc.student_name or "",
					"fee_online_payment": payment.name,
				},
			}
		)
	except Exception:
		traceback = frappe.get_traceback()
		# Drop the half-made row; keep the reason (a throw rolls back again).
		frappe.db.rollback()
		frappe.log_error(title="Razorpay order failed", message=traceback)
		frappe.db.commit()
		frappe.throw(_("Could not start the payment. Please try again in a moment."))

	payment.db_set("razorpay_order_id", order["id"])
	frappe.db.commit()

	key_id = razorpay_keys()[0]
	what = _("Yearly fees") if payment.is_yearly else ", ".join(
		_(m) for m in (payment.months or "").split("\n") if m
	)
	return {
		"payment": payment.name,
		"key": key_id,
		"order_id": order["id"],
		"amount": _paise(amount),
		"currency": CURRENCY,
		"name": frappe.db.get_single_value("Website Settings", "app_name") or "BB Academy",
		"description": f"{student_doc.student_name or student_doc.name} · {what}"[:250],
		"prefill": {"contact": mobile or "", "name": student_doc.student_name or ""},
	}


# ---------------------------------------------------------------------------
# 2. payment -> invoice
# ---------------------------------------------------------------------------


def verify_signature(order_id, payment_id, signature):
	keys = razorpay_keys()
	if not keys or not signature:
		return False
	expected = hmac.new(keys[1].encode(), f"{order_id}|{payment_id}".encode(), hashlib.sha256).hexdigest()
	return hmac.compare_digest(expected, signature)


def _captured_payment(client, payment, payment_id=None):
	"""The captured Razorpay payment for this order, or None.

	Asked of Razorpay with the secret key, so nothing the phone sent is taken
	on trust. An authorized-but-not-captured payment is captured here.
	"""
	candidates = []
	if payment_id:
		candidates.append(client.payment.fetch(payment_id))
	else:
		candidates.extend(client.order.payments(payment.razorpay_order_id).get("items", []))

	for p in candidates:
		if p.get("order_id") != payment.razorpay_order_id:
			continue
		if int(p.get("amount") or 0) != _paise(payment.amount) or p.get("currency") != payment.currency:
			continue
		if p.get("status") == "authorized":
			p = client.payment.capture(p["id"], p["amount"], {"currency": p["currency"]})
		if p.get("status") == "captured":
			return p
	return None


def complete_payment(order_id, payment_id=None, confirmed_by="App"):
	"""Settle a Razorpay order: check it is paid, then invoice it once.

	Returns the Fee Online Payment, whatever state it ends in.
	"""
	name = frappe.db.get_value(DOCTYPE, {"razorpay_order_id": order_id})
	if not name:
		frappe.throw(_("Payment not found."), frappe.DoesNotExistError)

	# One caller at a time; the others wait and then see it done.
	frappe.db.sql(f"select name from `tab{DOCTYPE}` where name=%s for update", name)
	payment = frappe.get_doc(DOCTYPE, name)
	if payment.status in ("Invoiced", "Needs Attention"):
		return payment

	if payment.status != "Paid":
		captured = _captured_payment(_client(), payment, payment_id)
		if not captured:
			return payment
		payment.razorpay_payment_id = captured["id"]
		payment.payment_method_detail = captured.get("method")
		payment.paid_on = now_datetime()
		payment.status = "Paid"
		payment.confirmed_by = confirmed_by
		payment.save(ignore_permissions=True)
		# The money is in: record that before anything else can go wrong.
		frappe.db.commit()
		frappe.db.sql(f"select name from `tab{DOCTYPE}` where name=%s for update", name)

	_make_invoice(payment)
	payment.save(ignore_permissions=True)
	frappe.db.commit()
	return payment


def _make_invoice(payment):
	"""Create and submit the Fee Invoice for a captured payment.

	The amounts are worked out again now, as the counter may have taken money
	for these months since the order was made; if they no longer match what
	was paid, the office sorts it out (Needs Attention) rather than guessing.
	"""
	from bb_tution_management.mobile_api.fees import fee_months

	user = frappe.session.user
	frappe.db.savepoint("fee_online_payment")
	try:
		# Staff see who made the invoice in the Desk; not "Guest".
		frappe.set_user("Administrator")
		student_doc = frappe.get_doc("Student", payment.student)
		months = fee_months(student_doc)
		if payment.is_yearly:
			rows, amount = [], round(flt(payment.amount))
			if round(flt(student_doc.yearly_fees_pending_amount)) < amount:
				raise OnlinePaymentError(_("Yearly fees pending is now less than the amount paid."))
		else:
			wanted = [m for m in (payment.months or "").split("\n") if m]
			labels = []
			for month in wanted:
				match = next((m["label"] for m in months if m["month"] == month and m["outstanding"] >= 1
					and m["label"] not in labels), None)
				if not match:
					raise OnlinePaymentError(_("{0} is no longer due.").format(month))
				labels.append(match)
			rows, amount = _invoice_rows(student_doc, months, labels)
			if round(amount) != round(flt(payment.amount)):
				raise OnlinePaymentError(
					_("The fees changed after payment: {0} due now, {1} paid.").format(amount, payment.amount)
				)

		remark = f"Razorpay {payment.razorpay_payment_id}"
		invoice = _build_invoice(payment.student, rows, amount, remark=remark)
		invoice.flags.ignore_permissions = True
		invoice.insert()
		invoice.submit()
		payment.fee_invoice = invoice.name
		payment.status = "Invoiced"
		payment.error = None
	except Exception as e:
		frappe.db.rollback(save_point="fee_online_payment")
		payment.status = "Needs Attention"
		payment.error = frappe.get_traceback() if not isinstance(e, frappe.ValidationError) else str(e)
		frappe.log_error(
			title="Online fee payment not invoiced", reference_doctype=DOCTYPE, reference_name=payment.name
		)
	finally:
		frappe.set_user(user)


def payment_result(payment):
	"""What the app shows after a payment."""
	return {
		"payment": payment.name,
		"status": payment.status,
		"amount": flt(payment.amount),
		"receipt_no": payment.fee_invoice,
		"download": (
			f"/api/method/bb_tution_management.mobile_api.fees.download_receipt"
			f"?student={payment.student}&receipt_no={payment.fee_invoice}"
			if payment.fee_invoice
			else None
		),
	}


# ---------------------------------------------------------------------------
# 3. webhook and the hourly check: payments the app never reported
# ---------------------------------------------------------------------------


@frappe.whitelist(allow_guest=True, methods=["POST"])
def razorpay_webhook():
	"""Razorpay -> payment.captured / order.paid. Signed with the webhook secret."""
	secret = frappe.get_single("BB Academy Settings").get_password(
		"razorpay_webhook_secret", raise_exception=False
	)
	body = frappe.request.get_data() or b""
	signature = frappe.get_request_header("X-Razorpay-Signature") or ""
	expected = hmac.new((secret or "").encode(), body, hashlib.sha256).hexdigest()
	if not secret or not hmac.compare_digest(expected, signature):
		raise frappe.PermissionError("Bad signature")

	event = json.loads(body)
	if event.get("event") not in ("payment.captured", "order.paid"):
		return "ignored"
	entity = (event.get("payload", {}).get("payment") or {}).get("entity") or {}
	order_id = entity.get("order_id")
	if not order_id or not frappe.db.exists(DOCTYPE, {"razorpay_order_id": order_id}):
		return "ignored"
	complete_payment(order_id, entity.get("id"), confirmed_by="Webhook")
	return "ok"


def reconcile_pending():
	"""Hourly: settle orders paid but never reported, retire stale ones."""
	if not razorpay_keys():
		return
	cutoff = add_to_date(now_datetime(), hours=-ORDER_TTL_HOURS)
	for row in frappe.get_all(
		DOCTYPE,
		filters={"status": ["in", ["Created", "Paid"]], "razorpay_order_id": ["is", "set"]},
		fields=["name", "razorpay_order_id", "creation", "status"],
	):
		try:
			payment = complete_payment(row.razorpay_order_id, confirmed_by="Hourly check")
			if payment.status == "Created" and payment.creation < cutoff:
				payment.db_set("status", "Expired")
				frappe.db.commit()
		except Exception:
			frappe.db.rollback()
			frappe.log_error(title="Online fee payment check failed", reference_doctype=DOCTYPE,
				reference_name=row.name)
