# Copyright (c) 2026, Maha Raja  and contributors
# For license information, please see license.txt

from frappe.model.document import Document


class StaffAppSession(Document):
	"""A staff member signed in to the app. Only a hash of the token is stored;
	tick Revoked to sign that phone out."""
