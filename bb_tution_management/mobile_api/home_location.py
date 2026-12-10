# Copyright (c) 2026, Maha Raja  and contributors
# For license information, please see license.txt

"""Screen: Home Location (a map with a pin the parent drags onto their house).

    GET  home_location.get_home_location?student=
    POST home_location.set_home_location   student, latitude, longitude,
                                           accuracy (metres, from the phone),
                                           also_for (JSON list of sibling IDs)

The pin is written to Student.latitude / longitude, the same fields the
office's Student Location Map reads, so a parent filling it in also fills the
map. Reached Home compares the phone's position with it (reached_home.py).

The parent can change it at any time; every change is logged as a comment on
the Student with the old and new values, so the office can see who moved it.
"""

import json

import frappe
from frappe import _
from frappe.utils import flt

from bb_tution_management.mobile_api.utils import (
	child_card,
	children,
	current_mobile,
	distance_m,
	get_child,
	mask_mobile,
	parent_api,
	tuition_location,
	valid_coordinates,
)

# A phone fix worse than this is a guess, not a house.
MAX_ACCURACY_M = 100
# Pins this close to the academy were almost certainly dropped from the
# academy itself, waiting for pick-up.
MIN_DISTANCE_FROM_TUITION_M = 150


def _location(student):
	row = frappe.db.get_value(
		"Student", student, ["latitude", "longitude", "address", "area", "street_name"], as_dict=True
	)
	is_set = valid_coordinates(row.latitude, row.longitude)
	return {
		"is_set": is_set,
		"latitude": flt(row.latitude) if is_set else None,
		"longitude": flt(row.longitude) if is_set else None,
		"address": row.address,
		"area": row.area,
		"street": row.street_name,
	}


@frappe.whitelist(allow_guest=True, methods=["GET"])
@parent_api
def get_home_location(student):
	child = get_child(student)
	tuition = tuition_location()
	home = _location(child.name)
	return {
		"student": child_card(child),
		"home": home,
		"tuition": {"latitude": tuition[0], "longitude": tuition[1]} if tuition else None,
		"distance_from_tuition_m": distance_m(home["latitude"], home["longitude"], *tuition)
		if tuition and home["is_set"]
		else None,
		# Siblings the app can offer "Use the same home for ..." for.
		"siblings": [
			{**child_card(k), "home_set": _location(k.name)["is_set"]} for k in children() if k.name != child.name
		],
		"rules": {"max_accuracy_m": MAX_ACCURACY_M, "min_distance_from_tuition_m": MIN_DISTANCE_FROM_TUITION_M},
	}


@frappe.whitelist(allow_guest=True, methods=["POST"])
@parent_api
def set_home_location(student, latitude, longitude, accuracy=None, also_for=None):
	child = get_child(student)
	lat, lng = flt(latitude), flt(longitude)
	if not valid_coordinates(lat, lng):
		frappe.throw(_("That location is not valid. Please place the pin on your house."))
	if accuracy not in (None, "") and flt(accuracy) > MAX_ACCURACY_M:
		frappe.throw(
			_("Your phone's location is not accurate enough ({0} m). Move near a window or drag the pin onto your house.").format(
				round(flt(accuracy))
			)
		)

	tuition = tuition_location()
	if tuition and distance_m(lat, lng, *tuition) < MIN_DISTANCE_FROM_TUITION_M:
		frappe.throw(_("This pin is at the academy. Please set it from home, or drag the pin onto your house."))

	if isinstance(also_for, str):
		also_for = json.loads(also_for or "[]")
	targets = [child] + [get_child(s) for s in (also_for or []) if s != child.name]

	who = f"{child.relation} ({mask_mobile(current_mobile())})"
	for target in targets:
		old = _location(target.name)
		frappe.db.set_value(
			"Student",
			target.name,
			{"latitude": f"{lat:.7f}", "longitude": f"{lng:.7f}"},
		)
		before = f"{old['latitude']}, {old['longitude']}" if old["is_set"] else _("not set")
		frappe.get_doc("Student", target.name).add_comment(
			"Info",
			_("Home location set from the parent app by {0}: {1} → {2:.7f}, {3:.7f}").format(who, before, lat, lng),
		)
	frappe.db.commit()

	return {
		"updated": [t.name for t in targets],
		"home": _location(child.name),
	}
