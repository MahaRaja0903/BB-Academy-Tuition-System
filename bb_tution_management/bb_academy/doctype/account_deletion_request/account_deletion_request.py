# Copyright (c) 2026, BB Academy and contributors
# For license information, please see license.txt

from frappe.model.document import Document


class AccountDeletionRequest(Document):
	# Created by guests through
	# bb_tution_management.mobile_api.account_deletion.submit_request
	# (the public /delete-account page). The office closes the parent's app
	# account, then marks the request Completed.
	pass
