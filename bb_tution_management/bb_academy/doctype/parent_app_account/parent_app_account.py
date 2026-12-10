# Copyright (c) 2026, Maha Raja  and contributors
# For license information, please see license.txt

"""A parent's sign-in for the parent app: one per mobile number.

The office creates the account and sets (or generates) the password, the parent
can change it from the app at any time. The password is hashed into __Auth
exactly like a Frappe user's, never stored on this document. Which children the
parent sees is not stored here either: it follows the mobile numbers on the
Student records (mobile_api.utils.students_for_mobile).
"""

import frappe
from frappe import _
from frappe.model.document import Document
from frappe.utils import cint
from frappe.utils.password import delete_all_passwords_for

from bb_tution_management.mobile_api.utils import (
	ACCOUNT_DOCTYPE,
	generate_password,
	normalize_mobile,
	parent_name_for,
	revoke_sessions,
	set_account_password,
	students_for_mobile,
)


class ParentAppAccount(Document):
	def before_insert(self):
		# Runs before naming (field:mobile), so the name is the clean 10 digits.
		self.mobile = normalize_mobile(self.mobile) or self.mobile

	def validate(self):
		mobile = normalize_mobile(self.mobile)
		if not mobile:
			frappe.throw(_("Enter a valid 10 digit mobile number."))
		self.mobile = mobile

		kids = students_for_mobile(mobile)
		if not kids:
			frappe.throw(
				_("No active student has {0} as a Father, Mother, Guardian or WhatsApp number.").format(mobile)
			)
		self.linked_students = "\n".join(f"{k.name}: {(k.student_name or '').strip()} ({k.standard})" for k in kids)
		if not self.parent_name:
			self.parent_name = (parent_name_for(kids[0], kids[0].relation) or "").strip() or None

	def on_update(self):
		if self.has_value_changed("enabled") and not cint(self.enabled):
			revoke_sessions(self.name)

	def on_trash(self):
		delete_all_passwords_for(ACCOUNT_DOCTYPE, self.name)
		revoke_sessions(self.name)


def _check_write(account=None):
	if not frappe.has_permission(ACCOUNT_DOCTYPE, "write", account):
		frappe.throw(_("Not permitted"), frappe.PermissionError)


@frappe.whitelist(methods=["POST"])
def set_password(account, new_password, must_change=0):
	"""Desk: staff type the password they will give the parent."""
	_check_write(account)
	set_account_password(account, new_password, frappe.session.user, must_change)
	signed_out = revoke_sessions(account)
	return {"signed_out": signed_out}


@frappe.whitelist(methods=["POST"])
def generate_account_password(account, must_change=0):
	"""Desk: a random 8-character password, shown to staff once."""
	_check_write(account)
	password = generate_password()
	set_account_password(account, password, frappe.session.user, must_change)
	revoke_sessions(account)
	return {"mobile": account, "password": password}


@frappe.whitelist(methods=["POST"])
def create_accounts_for_parents(must_change=0):
	"""Desk list button: an account with a generated password for every
	active student's WhatsApp number that has none yet.

	Returns the new passwords once so the office can hand them out; they are
	not recoverable afterwards (only reset).
	"""
	if not frappe.has_permission(ACCOUNT_DOCTYPE, "create"):
		frappe.throw(_("Not permitted"), frappe.PermissionError)

	numbers = {
		normalize_mobile(n)
		for n in frappe.get_all(
			"Student",
			filters={"status": ["in", ["Active", "Suspended"]]},
			pluck="preferred_whatsapp_number",
		)
	} - {""}
	existing = set(frappe.get_all(ACCOUNT_DOCTYPE, pluck="name"))

	created = []
	for mobile in sorted(numbers - existing):
		doc = frappe.get_doc({"doctype": ACCOUNT_DOCTYPE, "mobile": mobile, "enabled": 1}).insert()
		password = generate_password()
		set_account_password(mobile, password, frappe.session.user, must_change)
		created.append(
			{
				"mobile": mobile,
				"parent_name": doc.parent_name,
				"students": doc.linked_students.replace("\n", "; "),
				"password": password,
			}
		)

	return {"created": created, "skipped_existing": len(numbers & existing)}
