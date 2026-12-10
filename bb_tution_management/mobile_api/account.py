# Copyright (c) 2026, Maha Raja  and contributors
# For license information, please see license.txt

"""Screen: Settings / Account (signed-in devices, push token, sign out all).

    GET  account.get_account
    POST account.update_device         push token / app version after an update
    POST account.logout_all_devices
"""

import frappe
from frappe.utils import cint

from bb_tution_management.mobile_api.auth import app_settings
from bb_tution_management.mobile_api.utils import (
	child_card,
	children,
	current_mobile,
	get_session,
	mask_mobile,
	parent_api,
)


@frappe.whitelist(allow_guest=True, methods=["GET"])
@parent_api
def get_account():
	session = get_session()
	devices = frappe.get_all(
		"Parent App Session",
		filters={"mobile": current_mobile(), "revoked": 0},
		fields=["name", "device_name", "platform", "app_version", "last_active"],
		order_by="last_active desc",
	)
	return {
		"mobile": mask_mobile(current_mobile()),
		"children": [child_card(k) for k in children()],
		"devices": [{**d, "this_device": d.name == session.name} for d in devices],
		"support_mobile": app_settings().support_mobile,
	}


@frappe.whitelist(allow_guest=True, methods=["POST"])
@parent_api
def update_device(push_token=None, app_version=None, device_name=None):
	"""The app calls this on every launch; FCM tokens rotate."""
	values = {}
	if push_token is not None:
		values["push_token"] = push_token
	if app_version:
		values["app_version"] = app_version[:40]
	if device_name:
		values["device_name"] = device_name[:140]
	if values:
		frappe.db.set_value("Parent App Session", get_session().name, values, update_modified=False)
		frappe.db.commit()
	return {"ok": True}


@frappe.whitelist(allow_guest=True, methods=["POST"])
@parent_api
def logout_all_devices():
	"""For a lost phone: signs this number out everywhere, this phone included."""
	names = frappe.get_all(
		"Parent App Session", filters={"mobile": current_mobile(), "revoked": 0}, pluck="name"
	)
	for name in names:
		frappe.db.set_value("Parent App Session", name, "revoked", 1, update_modified=False)
	frappe.db.commit()
	return {"signed_out": cint(len(names))}
