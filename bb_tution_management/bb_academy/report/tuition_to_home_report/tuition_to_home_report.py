# Copyright (c) 2026, Maha Raja  and contributors
# For license information, please see license.txt

"""Tuition to Home: when each student left tuition (class ended, or their
early-out time) and when the parent confirmed Reached Home, against the
student's own average -- so a child who keeps taking much longer than usual,
or never confirms, stands out."""

import frappe
from frappe import _
from frappe.utils import add_to_date, cint, get_datetime, getdate, now_datetime, today

from bb_tution_management.mobile_api.reached_home import OVERDUE_AFTER_MINUTES, _as_time
from bb_tution_management.mobile_api.utils import REACHED_HOME_FIELD, reached_home_columns

# Below this many counted days the average is too thin to judge against.
MIN_DAYS_FOR_AVERAGE = 3
ATTENDED = ("Present", "Late", "Early Outs")
FLAGGED = ("Took Longer", "Very Late", "Not Confirmed")


def execute(filters=None):
	filters = frappe._dict(filters or {})
	if not (filters.from_date and filters.to_date):
		frappe.throw(_("From Date and To Date are required."))
	if getdate(filters.from_date) > getdate(filters.to_date):
		frappe.throw(_("From Date must be on or before To Date."))

	extra = cint(filters.extra_minutes) if filters.extra_minutes not in (None, "") else 15
	rows = _confirmed(filters, extra)
	if cint(filters.include_not_confirmed):
		rows += _not_confirmed(filters)

	if cint(filters.only_flagged):
		rows = [r for r in rows if r["status"] in FLAGGED or r.get("location_check") in ("Away from home", "Voice note")]

	rows.sort(key=lambda r: (r["standard"] or "", r["batch"] or "", r["student_name"] or ""))
	rows.sort(key=lambda r: str(r["date"]), reverse=True)
	return _columns(), rows, None, None, _summary(rows)


# Most Student Attendance rows carry no batch: fall back to the batch the
# student sits in (a temporary attendance batch wins, as on the staff screens).
ATTENDANCE_BATCH = (
	"COALESCE(NULLIF(a.batch, ''), IF(IFNULL(s.attendance_batch_set, 0) = 1, s.attendance_batch, s.current_batch))"
)


def _conditions(filters, alias, batch_expr=None):
	cond, values = [], {"from_date": filters.from_date, "to_date": filters.to_date}
	for key in ("standard", "batch", "student"):
		if filters.get(key):
			column = batch_expr if (key == "batch" and batch_expr) else f"{alias}.{key}"
			cond.append(f"{column} = %({key})s")
			values[key] = filters.get(key)
	if filters.gender:
		cond.append("s.gender = %(gender)s")
		values["gender"] = filters.gender
	return (" AND " + " AND ".join(cond)) if cond else "", values


def _confirmed(filters, extra):
	cond, values = _conditions(filters, "r")
	data = frappe.db.sql(
		f"""
		SELECT r.date, r.student, s.student_name, r.standard, r.batch, s.gender,
			r.tuition_end_time, r.confirmed_at, r.minutes_after_end,
			r.location_check, r.distance_from_home, r.confirmed_by_relation, r.voice_note,
			s.average_minutes_to_home, s.reached_home_trips
		FROM `tabStudent Reached Home` r
		JOIN `tabStudent` s ON s.name = r.student
		WHERE r.date BETWEEN %(from_date)s AND %(to_date)s {cond}
		""",
		values,
		as_dict=True,
	)
	rows = []
	for d in data:
		minutes = d.minutes_after_end
		avg = d.average_minutes_to_home if cint(d.reached_home_trips) >= MIN_DAYS_FOR_AVERAGE else None
		over = (minutes - avg) if (minutes is not None and avg is not None) else None
		if minutes is not None and minutes >= OVERDUE_AFTER_MINUTES:
			status = "Very Late"
		elif over is not None and over > extra:
			status = "Took Longer"
		else:
			status = "On Time"
		rows.append(
			{
				"date": d.date,
				"student": d.student,
				"student_name": d.student_name,
				"standard": d.standard,
				"batch": d.batch,
				"gender": d.gender,
				"left_at": d.tuition_end_time,
				"reached_at": get_datetime(d.confirmed_at).time() if d.confirmed_at else None,
				"minutes_taken": minutes,
				"average_minutes": avg,
				"extra_minutes": over,
				"status": status,
				"location_check": d.location_check,
				"distance_from_home": d.distance_from_home,
				"confirmed_by": d.confirmed_by_relation,
				"voice_note": d.voice_note,
			}
		)
	return rows


def _sessions(filters):
	"""(standard, batch, date) -> {gender or '': ended_at} for the range."""
	out = {}
	if not frappe.db.table_exists("Class Session"):
		return out
	for s in frappe.get_all(
		"Class Session",
		filters={"date": ["between", [filters.from_date, filters.to_date]], "status": "Ended"},
		fields=["standard", "batch", "date", "gender", "ended_at"],
	):
		out.setdefault((s.standard, s.batch, str(s.date)), {})[s.gender or ""] = s.ended_at
	return out


def _not_confirmed(filters):
	"""Attended days, with the class marked ended, but no Reached Home row."""
	cond, values = _conditions(filters, "a", ATTENDANCE_BATCH)
	# A student with Reached Home turned off has no button, so no missing tap.
	if reached_home_columns():
		cond += f" AND IFNULL(s.`{REACHED_HOME_FIELD}`, 1) = 1"
	data = frappe.db.sql(
		f"""
		SELECT a.attendance_date AS date, a.student, s.student_name, a.standard,
			{ATTENDANCE_BATCH} AS batch, s.gender,
			a.status, a.early_out_time, s.average_minutes_to_home, s.reached_home_trips
		FROM `tabStudent Attendance` a
		JOIN `tabStudent` s ON s.name = a.student
		LEFT JOIN `tabStudent Reached Home` r ON r.student = a.student AND r.date = a.attendance_date
		WHERE a.attendance_date BETWEEN %(from_date)s AND %(to_date)s
			AND a.status IN %(attended)s AND r.name IS NULL {cond}
		""",
		dict(values, attended=ATTENDED),
		as_dict=True,
	)
	sessions = _sessions(filters)
	now, this_day = now_datetime(), getdate(today())
	rows = []
	for d in data:
		day = getdate(d.date)
		# Only days the class was marked ended: before that the parent had
		# no button to tap, so a missing tap means nothing.
		ended = sessions.get((d.standard, d.batch, str(day)), {})
		ended_at = ended.get(d.gender or "") or ended.get("")
		if not ended_at:
			continue
		if d.status == "Early Outs" and d.early_out_time:
			left = get_datetime(f"{day} {_as_time(d.early_out_time)}")
		else:
			left = get_datetime(ended_at)

		if day == this_day and now < add_to_date(left, minutes=OVERDUE_AFTER_MINUTES):
			status = "Waiting"
		else:
			status = "Not Confirmed"

		avg = d.average_minutes_to_home if cint(d.reached_home_trips) >= MIN_DAYS_FOR_AVERAGE else None
		rows.append(
			{
				"date": day,
				"student": d.student,
				"student_name": d.student_name,
				"standard": d.standard,
				"batch": d.batch,
				"gender": d.gender,
				"left_at": left.time().replace(microsecond=0) if left else None,
				"reached_at": None,
				"minutes_taken": None,
				"average_minutes": avg,
				"extra_minutes": None,
				"status": status,
				"location_check": None,
				"distance_from_home": None,
				"confirmed_by": None,
			}
		)
	return rows


def _columns():
	return [
		{"fieldname": "date", "label": _("Date"), "fieldtype": "Date", "width": 100},
		{"fieldname": "student", "label": _("Student"), "fieldtype": "Link", "options": "Student", "width": 110},
		{"fieldname": "student_name", "label": _("Student Name"), "fieldtype": "Data", "width": 170},
		{"fieldname": "standard", "label": _("Standard"), "fieldtype": "Link", "options": "Standard", "width": 110},
		{"fieldname": "batch", "label": _("Batch"), "fieldtype": "Link", "options": "Batch", "width": 70},
		{"fieldname": "gender", "label": _("Gender"), "fieldtype": "Data", "width": 70},
		{"fieldname": "left_at", "label": _("Left Tuition At"), "fieldtype": "Time", "width": 110},
		{"fieldname": "reached_at", "label": _("Reached Home At"), "fieldtype": "Time", "width": 120},
		{"fieldname": "minutes_taken", "label": _("Minutes Taken"), "fieldtype": "Int", "width": 110},
		{"fieldname": "average_minutes", "label": _("Usual (Avg) Minutes"), "fieldtype": "Int", "width": 130},
		{"fieldname": "extra_minutes", "label": _("Over Usual By"), "fieldtype": "Int", "width": 110},
		{"fieldname": "status", "label": _("Status"), "fieldtype": "Data", "width": 120},
		{"fieldname": "location_check", "label": _("Location"), "fieldtype": "Data", "width": 130},
		{"fieldname": "distance_from_home", "label": _("Distance From Home (m)"), "fieldtype": "Int", "width": 150},
		{"fieldname": "confirmed_by", "label": _("Confirmed By"), "fieldtype": "Data", "width": 110},
		{"fieldname": "voice_note", "label": _("Voice Note"), "fieldtype": "Data", "width": 100},
	]


def _summary(rows):
	taken = [r["minutes_taken"] for r in rows if r["minutes_taken"] is not None]

	def count(*statuses):
		return sum(1 for r in rows if r["status"] in statuses)

	return [
		{"label": _("Reached Home"), "value": len(taken), "indicator": "Green", "datatype": "Int"},
		{
			"label": _("Average Minutes"),
			"value": round(sum(taken) / len(taken)) if taken else 0,
			"indicator": "Blue",
			"datatype": "Int",
		},
		{"label": _("Took Longer"), "value": count("Took Longer"), "indicator": "Orange", "datatype": "Int"},
		{"label": _("Very Late (60+ min)"), "value": count("Very Late"), "indicator": "Red", "datatype": "Int"},
		{"label": _("Not Confirmed"), "value": count("Not Confirmed"), "indicator": "Red", "datatype": "Int"},
	]
