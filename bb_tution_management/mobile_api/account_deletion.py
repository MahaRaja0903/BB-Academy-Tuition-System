"""Public account deletion requests (Google Play "Delete account" URL).

Called by the guest page www/delete-account.html. Anyone can submit, so the
endpoint is POST-only, rate limited per IP, and stores nothing but the
Account Deletion Request record. The office does the actual deletion.
"""

import frappe
from frappe import _
from frappe.rate_limiter import rate_limit
from frappe.utils import add_days, now_datetime, strip_html

from bb_tution_management.mobile_api.utils import normalize_mobile

MAX_NAME = 140
MAX_REASON = 1000


@frappe.whitelist(allow_guest=True, methods=["POST"])
@rate_limit(limit=5, seconds=60 * 60)
def submit_request(full_name=None, phone=None, reason=None, website=None):
	# `website` is a hidden honeypot field: people never fill it, bots do.
	# Answer as if it worked so the bot learns nothing.
	if website:
		return {"ok": True}

	full_name = strip_html(full_name or "").strip()
	reason = strip_html(reason or "").strip()
	mobile = normalize_mobile(phone)

	if len(full_name) < 2:
		frappe.throw(_("Please enter your full name."), title=_("Missing name"))
	if len(full_name) > MAX_NAME:
		frappe.throw(_("Name is too long."), title=_("Invalid name"))
	if not mobile or not mobile.isdigit() or mobile[0] not in "6789":
		frappe.throw(_("Please enter a valid 10-digit mobile number."), title=_("Invalid phone"))
	reason = reason[:MAX_REASON]

	# One open request per number per week is enough; repeat submits just
	# confirm again instead of piling up duplicates for the office.
	if frappe.db.exists(
		"Account Deletion Request",
		{"phone": mobile, "status": "Pending", "creation": (">", add_days(now_datetime(), -7))},
	):
		return {"ok": True}

	frappe.get_doc(
		{
			"doctype": "Account Deletion Request",
			"full_name": full_name,
			"phone": mobile,
			"reason": reason,
			"status": "Pending",
		}
	).insert(ignore_permissions=True)
	return {"ok": True}
