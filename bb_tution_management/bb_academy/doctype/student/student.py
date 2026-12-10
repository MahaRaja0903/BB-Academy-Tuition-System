# Copyright (c) 2026, BB Academy and contributors
# For license information, please see license.txt

import frappe
from frappe.model.document import Document
from frappe import _
from frappe.utils import flt, getdate

from bb_tution_management.bb_academy.doctype.fee_structure.fee_structure import get_monthly_fee
from bb_tution_management.bb_academy.doctype.fee_invoice.fee_invoice import update_student_totals
from bb_tution_management.bb_academy.doctype.student_kit_item.student_kit_item import (
	ensure_kit_rows,
	normalise_kit_rows,
)


MONTH_NAMES = [
	"January", "February", "March", "April", "May", "June",
	"July", "August", "September", "October", "November", "December"
]

# Map month name -> 1-based month number
MONTH_NUMBER = {name: idx + 1 for idx, name in enumerate(MONTH_NAMES)}

# Editable fee field -> (field holding the reason for the change, fields the
# fee is normally derived from). Used by the "Edit Fees Amount" button.
EDITABLE_FEES = {
	"starting_payment": {
		"reason_field": "reason_for_discounting_starting_amount",
		"source_fields": ("standard",),
	},
	"monthly_fee": {
		"reason_field": "reason_for_discounting_monthly_fees",
		"source_fields": ("standard", "current_batch"),
	},
}


class Student(Document):
	def validate(self):
		self.fetch_academic_year()
		self.fetch_starting_payment()
		self.fetch_monthly_fee()
		self.populate_payment_details()
		self.update_scholarship_payment_details()
		self.validate_map_coordinates()
		self.set_preferred_whatsapp_number()
		ensure_kit_rows(self)
		normalise_kit_rows(self)
		update_student_totals(self)

	def validate_map_coordinates(self):
		"""Range-check the manually entered map coordinates.

		Both fields are optional -- a student whose location has not been
		surveyed yet simply carries no coordinates, and Frappe stores an unset
		Float as 0.0, so 0 is read as "not set" here and everywhere the map
		reads these fields. Nothing is ever computed or corrected: the values
		are exactly what the administrator typed.
		"""
		for fieldname, limit in (("latitude", 90), ("longitude", 180)):
			value = flt(self.get(fieldname))
			if not value:
				continue
			if not -limit <= value <= limit:
				frappe.throw(
					_("{0} must be between {1} and {2}.").format(
						_(self.meta.get_label(fieldname)), -limit, limit
					),
					title=_("Invalid Coordinates"),
				)

	def before_save(self):
		self.track_batch_change()
		self.track_rejoin()
		self.tag_absences_while_discontinued()

	def update_scholarship_payment_details(self):
		"""When scholarship_student is checked, set all 'Not Paid' statuses in payment_details to 'Paid'."""
		if self.scholarship_student:
			for row in self.get("payment_details", []):
				if row.status == "Not Paid":
					row.status = "Paid"


	def after_insert(self):
		self.create_referral_coupon_code()

	def create_referral_coupon_code(self):
		if not self.referred_by:
			return

		if not frappe.db.exists("Student", self.referred_by):
			return

		referring_student = frappe.get_doc("Student", self.referred_by)

		academic_year_name = referring_student.academic_year or self.academic_year
		valid_till = None
		if academic_year_name:
			valid_till = frappe.db.get_value("Academic Year", academic_year_name, "end_date")

		coupon = frappe.get_doc({
			"doctype": "Referral Coupon Code",
			"student_id": referring_student.name,
			"student_name": referring_student.student_name,
			"referred_for_student": self.name,
			"referred_for_student_name": self.student_name,
			"amount": 500,
			"valid_till": valid_till,
		})
		coupon.insert(ignore_permissions=True)  # after_insert appends to student's coupon_code_details

	def populate_payment_details(self):
		"""Auto-populate payment_details months based on academic year and admission date.

		- Months before the student's admission_date month -> status "Not Joined"
		- Months from admission_date month onward          -> status "Not Paid"

		Only runs when the academic_year or admission_date has changed, or when
		the payment_details table is empty. Existing rows with status other than
		"Not Joined" / "Not Paid" (i.e. already Paid / Partial) are preserved.
		"""
		if not self.academic_year or not self.admission_date:
			return

		# ----- determine if we need to rebuild -----
		needs_rebuild = False

		if not self.payment_details:
			needs_rebuild = True

		if not self.is_new():
			doc_before = self.get_doc_before_save()
			if doc_before:
				if (doc_before.academic_year != self.academic_year
						or str(doc_before.admission_date) != str(self.admission_date)):
					needs_rebuild = True
		else:
			# New document – always populate
			needs_rebuild = True

		if not needs_rebuild:
			return

		# ----- fetch academic year start/end dates -----
		ay = frappe.get_cached_doc("Academic Year", self.academic_year)
		if not ay.start_date or not ay.end_date:
			return

		start_date = getdate(ay.start_date)
		end_date = getdate(ay.end_date)

		total_months = (end_date.year - start_date.year) * 12 + (end_date.month - start_date.month) + 1
		if total_months <= 0:
			return

		# Build ordered list of month numbers from start_date to end_date
		# e.g. June(6) to March(3) -> [6,7,8,9,10,11,12,1,2,3]
		academic_months = []
		m = start_date.month
		for _ in range(total_months):
			academic_months.append(m)
			m = m % 12 + 1  # next month, wrapping Dec(12)->Jan(1)

		# ----- admission month -----
		ad_date = getdate(self.admission_date)
		admission_month_num = ad_date.month  # 1-based

		# ----- build a lookup of existing rows we want to keep -----
		existing = {}
		starting_payment_row = None
		for row in (self.payment_details or []):
			if row.month == "Starting Payment":
				starting_payment_row = row
				continue
			month_num = MONTH_NUMBER.get(row.month)
			if month_num and row.status not in (None, "", "Not Joined", "Not Paid"):
				# Preserve rows that have meaningful status (Paid, Partial, etc.)
				if month_num not in existing:
					existing[month_num] = []
				existing[month_num].append(row)

		# ----- rebuild the table -----
		self.payment_details = []
		
		# Add starting payment row if applicable
		if self.starting_payment:
			if starting_payment_row:
				self.append("payment_details", {
					"month": starting_payment_row.month,
					"date": starting_payment_row.date,
					"status": starting_payment_row.status,
					"amount_need_to_pay": starting_payment_row.amount_need_to_pay,
					"amount_paid": starting_payment_row.amount_paid,
					"pending": starting_payment_row.pending,
					"coupon_amount": starting_payment_row.coupon_amount,
				})
			else:
				self.append("payment_details", {
					"month": "Starting Payment",
					"status": "Not Paid",
					"amount_need_to_pay": self.starting_payment,
					"pending": self.starting_payment
				})

		for idx, month_num in enumerate(academic_months):
			month_name = MONTH_NAMES[month_num - 1]

			if month_num in existing and len(existing[month_num]) > 0:
				# Keep the existing row data intact
				kept = existing[month_num].pop(0)
				self.append("payment_details", {
					"month": kept.month,
					"date": kept.date,
					"status": kept.status,
					"amount_need_to_pay": kept.amount_need_to_pay,
					"amount_paid": kept.amount_paid,
					"pending": kept.pending,
					"coupon_amount": kept.coupon_amount,
				})
			else:
				# Determine if the student had joined by this month
				if True:
					month_pos = idx
					admission_pos = (ad_date.year - start_date.year) * 12 + (ad_date.month - start_date.month)

					if month_pos < admission_pos:
						status = "Not Joined"
					else:
						status = "Not Paid"
				else:
					status = "Not Paid"

				self.append("payment_details", {
					"month": month_name,
					"status": status,
				})

	def create_starting_fee_invoice(self):
		if not self.starting_payment:
			return

		# Check if starting fee invoice already exists
		existing = frappe.db.exists(
			"Fee Invoice",
			{
				"student": self.name,
				"is_starting_fee": 1,
				"docstatus": ["!=", 2]
			}
		)
		if existing:
			return

		from frappe.utils import today, add_days
		ad_date = getdate(self.admission_date or today())
		invoice = frappe.get_doc({
			"doctype": "Fee Invoice",
			"student": self.name,
			"fee_month": "Starting Payment",
			"invoice_date": today(),
			"due_date": add_days(today(), 10),
			"is_starting_fee": 1,
			"monthly_fee": self.starting_payment
		})
		invoice.insert(ignore_permissions=True)
		invoice.submit()

	def has_manual_fee(self, fee_field):
		"""True when this fee was set by hand via "Edit Fees Amount" and should
		not be pulled back from the Standard / Fee Structure.

		The override is dropped as soon as one of the fields the fee is derived
		from changes -- a discount agreed for one standard/batch does not carry
		over to another.
		"""
		if self.flags.get("ignore_fee_fetch"):
			return True

		config = EDITABLE_FEES[fee_field]
		if not self.get(config["reason_field"]):
			return False

		doc_before = None if self.is_new() else self.get_doc_before_save()
		if not doc_before:
			return False

		return all(doc_before.get(f) == self.get(f) for f in config["source_fields"])

	def fetch_academic_year(self):
		if not self.standard:
			self.academic_year = None
			return

		active_academic_years = frappe.get_all("Academic Year", filters={"is_active": 1}, pluck="name")
		if not active_academic_years:
			return

		academic_year = frappe.db.get_value(
			"Standard Detail",
			{
				"parent": ["in", active_academic_years],
				"parenttype": "Academic Year",
				"parentfield": "standard_applicable",
				"standard": self.standard
			},
			"parent"
		)

		if academic_year:
			self.academic_year = academic_year

	def fetch_starting_payment(self):
		if not self.standard:
			return

		if not self.is_new():
			doc_before = self.get_doc_before_save()
			if doc_before and doc_before.standard == self.standard:
				return

		if self.has_manual_fee("starting_payment"):
			return

		# Any manual amount has been superseded -- drop the reason that went with it.
		self.reason_for_discounting_starting_amount = None

		starting_payment = frappe.db.get_value("Standard", self.standard, "starting_payment")
		if starting_payment is not None:
			self.starting_payment = starting_payment

	def fetch_monthly_fee(self):
		if not (self.standard and self.current_batch):
			return

		if self.has_manual_fee("monthly_fee"):
			return

		# Any manual amount has been superseded -- drop the reason that went with it.
		self.reason_for_discounting_monthly_fees = None

		# "standard" on Fee Structure is a Table MultiSelect, so it lives in
		# the Standard Detail child table, not as a column on tabFee Structure.
		monthly_fee = get_monthly_fee(self.standard, self.current_batch)
		if monthly_fee is not None:
			self.monthly_fee = monthly_fee

	def track_batch_change(self):
		if self.is_new() or getattr(self.flags, "ignore_batch_history", False):
			return

		doc_before_save = self.get_doc_before_save()
		if not doc_before_save or doc_before_save.current_batch == self.current_batch:
			return

		previous_batch = doc_before_save.current_batch
		new_batch = self.current_batch

		# Both batches are required on a transition, so a student being moved
		# into their first batch has nothing to record.
		if not (previous_batch and new_batch):
			return

		transition = frappe.get_doc({
			"doctype": "Student Batch Transition",
			"student": self.name,
			"previous_batch": previous_batch,
			"new_batch": new_batch,
			"effective_date": frappe.utils.today(),
			"reason": _("Batch updated for student {0} from {1} to {2} by {3}").format(
				self.student_name, previous_batch, new_batch, frappe.session.user
			),
		})
		# The batch is already being changed on this document -- don't let the
		# transition turn around and save the Student again.
		transition.flags.ignore_student_update = True
		transition.insert(ignore_permissions=True)

		frappe.msgprint(
			_("Student batch change recorded in Student Batch Transition {0}, from {1} to {2}.").format(
				frappe.utils.get_link_to_form("Student Batch Transition", transition.name),
				previous_batch,
				new_batch,
			)
		)

	def track_rejoin(self):
		if self.is_new():
			return

		doc_before = self.get_doc_before_save()
		if not doc_before:
			return

		if doc_before.status == "Discontinued" and self.status == "Active":
			if not self.rejoined_date:
				frappe.throw(_("Rejoined Date is mandatory when changing status from Discontinued to Active."))
			
			rejoin_log = frappe.get_doc({
				"doctype": "Student Rejoin Log",
				"student": self.name,
				"student_name": self.student_name,
				"rejoined_date": self.rejoined_date,
				"discontinued_date": doc_before.discontinued__date,
				"discontinue_reason_category": doc_before.discontinue_reason_category,
				"discontinued_reason": doc_before.discontinued_reason
			})
			rejoin_log.insert(ignore_permissions=True)
			
			frappe.msgprint(_("Student Rejoin Log created successfully."))

			# The days in between show as "Discontinued", not Absent.
			if doc_before.discontinued__date:
				from bb_tution_management.bb_academy.discontinue import tag_discontinued_absences

				tag_discontinued_absences(
					self.name,
					doc_before.discontinued__date,
					frappe.utils.add_days(self.rejoined_date, -1),
				)

			# The Discontinued Date stays on the Student so it still shows after
			# the rejoin; the reason is cleared for the next spell (both are in
			# the Rejoin Log). Nothing reads the date unless status is Discontinued.
			self.discontinue_reason_category = None
			self.discontinued_reason = None

		elif doc_before.status != "Discontinued" and self.status == "Discontinued":
			# Discontinued again after a rejoin: the old date is still on the
			# form and must be replaced by the new one.
			if (
				self.rejoined_date
				and self.discontinued__date
				and frappe.utils.getdate(self.discontinued__date) <= frappe.utils.getdate(self.rejoined_date)
			):
				frappe.throw(
					_("Discontinued Date ({0}) must be after the Rejoined Date ({1}).").format(
						frappe.format(self.discontinued__date, {"fieldtype": "Date"}),
						frappe.format(self.rejoined_date, {"fieldtype": "Date"}),
					)
				)

	def tag_absences_while_discontinued(self):
		"""Discontinuing (or moving the discontinued date earlier) re-tags the Absent
		rows already marked from that date on as Discontinued."""
		if self.status != "Discontinued" or not self.discontinued__date:
			return

		doc_before = None if self.is_new() else self.get_doc_before_save()
		if (
			doc_before
			and doc_before.status == "Discontinued"
			and doc_before.discontinued__date
			and frappe.utils.getdate(doc_before.discontinued__date) <= frappe.utils.getdate(self.discontinued__date)
		):
			return

		from bb_tution_management.bb_academy.discontinue import tag_discontinued_absences

		tag_discontinued_absences(self.name, self.discontinued__date)

	def set_preferred_whatsapp_number(self):
		if self.preferred_mobile_number == "Father":
			phone = self.father_mobile_number
		elif self.preferred_mobile_number == "Mother":
			phone = self.mother_mobile_number
		elif self.preferred_mobile_number == "Guardian":
			phone = self.guardian_mobile_number
		else:
			phone = self.father_mobile_number or self.mother_mobile_number or self.guardian_mobile_number
		if phone:
			phone = str(phone).strip()
			if len(phone) == 10 and phone.isdigit():
				phone = "91" + phone
			self.preferred_whatsapp_number = phone
		else:
			self.preferred_whatsapp_number = None


@frappe.whitelist()
def get_editable_fees(student):
	"""Current fee amounts and the reason recorded against each, for the
	"Edit Fees Amount" dialog."""
	doc = frappe.get_doc("Student", student)
	doc.check_permission("read")

	return {
		fee_field: {
			"amount": flt(doc.get(fee_field)),
			"reason": doc.get(config["reason_field"]),
		}
		for fee_field, config in EDITABLE_FEES.items()
	}


@frappe.whitelist()
def update_fee_amount(student, fee_type, new_amount, reason):
	"""Set the starting payment or monthly fee on a Student to a manually
	agreed amount, recording why it was changed."""
	config = EDITABLE_FEES.get(fee_type)
	if not config:
		frappe.throw(_("{0} is not an editable fee.").format(fee_type))

	reason = (reason or "").strip()
	if not reason:
		frappe.throw(_("A reason is required to change the fees amount."))

	new_amount = flt(new_amount)
	if new_amount < 0:
		frappe.throw(_("Fees amount cannot be negative."))

	doc = frappe.get_doc("Student", student)
	doc.check_permission("write")

	old_amount = flt(doc.get(fee_type))
	doc.set(fee_type, new_amount)
	doc.set(config["reason_field"], reason)

	# Keep validate() from pulling the amount back from the Standard / Fee Structure.
	doc.flags.ignore_fee_fetch = True
	doc.save()

	return {
		"fee_type": fee_type,
		"old_amount": old_amount,
		"new_amount": flt(doc.get(fee_type)),
		"reason": reason,
	}

@frappe.whitelist()
def get_academic_year_for_standard(standard):
	if not standard:
		return None

	active_academic_years = frappe.get_all("Academic Year", filters={"is_active": 1}, pluck="name")
	if not active_academic_years:
		return None

	academic_year = frappe.db.get_value(
		"Standard Detail",
		{
			"parent": ["in", active_academic_years],
			"parenttype": "Academic Year",
			"parentfield": "standard_applicable",
			"standard": standard
		},
		"parent"
	)
	return academic_year


def check_attendance_batch_expiry():
	"""
	Check all students with attendance_batch_set=1.
	If today is past attendance_batch_end_date, reset the flags and clear the dates.
	"""
	from frappe.utils import today, getdate
	current_date = getdate(today())
	
	students_to_reset = frappe.get_all(
		"Student",
		filters={
			"attendance_batch_set": 1,
			"attendance_batch_end_date": ["<", current_date]
		}
	)
	
	for student in students_to_reset:
		doc = frappe.get_doc("Student", student.name)
		doc.attendance_batch_set = 0
		doc.attendance_batch = None
		doc.attendance_batch_start_date = None
		doc.attendance_batch_end_date = None
		# Skip tracking batch change or fee updates for this background task if possible
		doc.flags.ignore_batch_history = True
		doc.flags.ignore_fee_fetch = True
		doc.save(ignore_permissions=True)


