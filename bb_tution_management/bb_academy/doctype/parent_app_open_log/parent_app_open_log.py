# Copyright (c) 2026, Maha Raja  and contributors
# For license information, please see license.txt

from frappe.model.document import Document


class ParentAppOpenLog(Document):
	"""One row each time a parent opens (or comes back to) the parent app.

	Written only by mobile_api.activity.record_open; read by the Parent App
	Activity report."""
