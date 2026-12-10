# Copyright (c) 2026, Maha Raja  and contributors
# For license information, please see license.txt

"""Screen: Student Profile (details, class timing, contacts on file).

    GET profile.get_profile?student=
    GET profile.get_photo?student=      the photo bytes (photos are private files)
"""

import os

import frappe
from frappe import _
from frappe.utils import add_days, getdate

from bb_tution_management.bb_academy.student_profile import _age
from bb_tution_management.mobile_api.reached_home import _time_str, get_batch_timing
from bb_tution_management.mobile_api.utils import (
	child_card,
	get_child,
	mask_mobile,
	parent_api,
	student_batch,
)

WEEKDAYS = ["Monday", "Tuesday", "Wednesday", "Thursday", "Friday", "Saturday", "Sunday"]


def _week_timings(standard, batch, gender):
	"""One row per weekday that has a class, for the timing table."""
	week = []
	monday = getdate("2026-01-05")  # any Monday: the lookup only needs the weekday
	for offset, day in enumerate(WEEKDAYS):
		timing = get_batch_timing(standard, batch, add_days(monday, offset), gender)
		if timing:
			week.append({"day": day, "start": _time_str(timing.start_time), "end": _time_str(timing.end_time)})
	return week


@frappe.whitelist(allow_guest=True, methods=["GET"])
@parent_api
def get_profile(student):
	child = get_child(student)
	s = frappe.db.get_value(
		"Student",
		child.name,
		[
			"admission_number",
			"admission_date",
			"date_of_birth",
			"blood_group",
			"academic_year",
			"school_name",
			"group",
			"father_name",
			"father_mobile_number",
			"father_occupation",
			"mother_name",
			"mother_mobile_number",
			"mother_occupation",
			"guardian_name",
			"guardian_mobile_number",
			"relation_with_guardian",
			"address",
			"area",
			"skills_any",
			"achievement",
		],
		as_dict=True,
	)
	batch = student_batch(child)

	contacts = [
		{"relation": "Father", "name": s.father_name, "mobile": mask_mobile(s.father_mobile_number), "occupation": s.father_occupation},
		{"relation": "Mother", "name": s.mother_name, "mobile": mask_mobile(s.mother_mobile_number), "occupation": s.mother_occupation},
		{"relation": s.relation_with_guardian or "Guardian", "name": s.guardian_name, "mobile": mask_mobile(s.guardian_mobile_number), "occupation": None},
	]

	return {
		"student": child_card(child),
		"details": {
			"admission_number": s.admission_number or child.name,
			"admission_date": s.admission_date,
			"date_of_birth": s.date_of_birth,
			"age": _age(s.date_of_birth),
			"blood_group": s.blood_group,
			"academic_year": s.academic_year,
			"school": s.school_name,
			"group": s.group,
			"address": s.address,
			"area": s.area,
			"skills": s.skills_any,
			"achievements": s.achievement,
		},
		"class": {
			"standard": child.standard,
			"batch": batch,
			"temporary_batch": bool(child.attendance_batch_set and child.attendance_batch != child.current_batch),
			"timings": _week_timings(child.standard, batch, child.get("gender")),
		},
		"contacts": [c for c in contacts if c["name"] or c["mobile"]],
		"update_note": _("To change any detail, please contact the academy office."),
	}


@frappe.whitelist(allow_guest=True, methods=["GET"])
@parent_api
def get_photo(student):
	stream_photo(get_child(student).name)


def stream_photo(student_name):
	"""Send a student's private photo as the response. Callers must check the
	parent may see this student first."""
	image = frappe.db.get_value("Student", student_name, "image")
	if not image:
		raise frappe.DoesNotExistError(_("No photo."))

	file_name = frappe.db.get_value("File", {"file_url": image}, "name")
	if not file_name:
		raise frappe.DoesNotExistError(_("No photo."))
	content = frappe.get_doc("File", file_name).get_content()

	ext = os.path.splitext(image)[1].lower() or ".jpg"
	frappe.local.response.filename = f"{student_name}{ext}"
	frappe.local.response.filecontent = content
	frappe.local.response.type = "download"
	frappe.local.response.display_content_as = "inline"
