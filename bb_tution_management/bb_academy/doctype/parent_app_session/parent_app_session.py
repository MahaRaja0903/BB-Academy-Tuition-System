# Copyright (c) 2026, Maha Raja  and contributors
# For license information, please see license.txt

from frappe.model.document import Document


class ParentAppSession(Document):
	"""A signed-in parent app install. Only a hash of the token is stored; tick
	Revoked to sign that phone out."""
