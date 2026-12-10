# Copyright (c) 2026, Maha Raja  and contributors
# For license information, please see license.txt

"""Screen: Reached Home (the big button on Home, plus its history page).

    GET  reached_home.get_status       today's state for one child
    POST reached_home.confirm          parent taps "Reached Home"
    POST reached_home.confirm_with_voice   not at home (relative's house, phone
                                       elsewhere): a recorded voice note counts
    GET  reached_home.get_history      a month of confirmations

When does the button open?
    Staff tap Class Started and Class Ended for a standard + batch in the staff
    app (mobile_api/staff.py), which writes a Class Session. The button opens
    the moment the class is ended and stays open until midnight; "minutes to
    home" is counted from that moment. Until then the parent sees "class is
    going on". A child marked Early Outs opens it from their early-out time.

    Site config parent_app.reached_home_gate = "timing" switches back to the
    Tuition Timing rule (BB Academy Settings): open LEEWAY_MINUTES before the
    timetabled end.

Per student: the Student checkbox "Enable Reached Home (Mobile App)" (on by
default). Unticked, the state is "disabled": the app hides the card, confirm
refuses, and the staff/office boards leave the child out.

When is there nothing to confirm?
    A holiday for the child, a day they were marked Absent, or a day with no
    class (no timing for that weekday and no attendance).

The app should schedule a local notification at `remind_at` so the parent is
nudged even if they never open the app; that needs no server push.
"""

import datetime

import frappe
from frappe import _
from frappe.utils import (
	add_to_date,
	cint,
	flt,
	format_time,
	get_datetime,
	getdate,
	now_datetime,
	today,
)

from bb_tution_management.mobile_api.utils import (
	child_card,
	current_mobile,
	distance_m,
	valid_coordinates,
	get_child,
	get_session,
	month_range,
	parent_api,
	reached_home_enabled,
	student_batch,
)

LEEWAY_MINUTES = 30
# After tuition ends, how long before the office board shows a child as
# overdue. The app shows the same wording so parent and office agree.
OVERDUE_AFTER_MINUTES = 60

NOT_ATTENDED = ("Absent", "Discontinued")

# Phone within this distance of the home pin counts as "At home". Generous,
# because indoor GPS drifts.
AT_HOME_RADIUS_M = 200


def location_mode():
	"""parent_app.reached_home_location: "record" (default) checks and stores
	the phone's position but never blocks; "required" refuses a tap away from
	home; "off" ignores location."""
	mode = (frappe.conf.get("parent_app") or {}).get("reached_home_location") or "record"
	return mode if mode in ("off", "record", "required") else "record"


def gate_on_class_end():
	"""True (default): Reached Home opens when staff mark the class ended.
	Inert until the Class Session table exists, so this file can be deployed
	before `bench migrate`."""
	if (frappe.conf.get("parent_app") or {}).get("reached_home_gate") == "timing":
		return False
	return _class_session_table()


_HAS_CLASS_SESSION = False


def _class_session_table():
	global _HAS_CLASS_SESSION
	if not _HAS_CLASS_SESSION:
		_HAS_CLASS_SESSION = bool(frappe.db.table_exists("Class Session"))
	return _HAS_CLASS_SESSION


def get_class_session(standard, batch, date, gender=None):
	"""The day's Class Session for a standard + batch, or None.

	With a gender: that gender's session, or the shared (no gender) one.
	Without: the shared one first, else any of the day's sessions."""
	if not (standard and batch) or not _class_session_table():
		return None
	rows = frappe.db.sql(
		"""
		SELECT name, gender, status, started_at, ended_at, started_by, ended_by, extended, auto_ended
		FROM `tabClass Session`
		WHERE standard = %(standard)s AND batch = %(batch)s AND date = %(date)s
			AND (%(gender)s = '' OR IFNULL(gender, '') = '' OR gender = %(gender)s)
		ORDER BY IFNULL(gender, '') = %(gender)s DESC, creation ASC
		LIMIT 1
		""",
		{"standard": standard, "batch": batch, "date": getdate(date), "gender": gender or ""},
		as_dict=True,
	)
	return rows[0] if rows else None


def check_location(student, latitude, longitude):
	"""(location_check, distance in metres) for a tap at this position."""
	if location_mode() == "off":
		return None, None
	home = frappe.db.get_value("Student", student, ["latitude", "longitude"], as_dict=True)
	if not valid_coordinates(home.latitude, home.longitude):
		return "Home not set", None
	if not valid_coordinates(latitude, longitude):
		return "No phone location", None
	metres = distance_m(latitude, longitude, home.latitude, home.longitude)
	return ("At home" if metres <= AT_HOME_RADIUS_M else "Away from home"), metres


# ---------------------------------------------------------------------------
# timing and day state (also used by home.py and the staff board)
# ---------------------------------------------------------------------------


def _as_time(value):
	"""DB Time columns arrive as timedelta; turn them into datetime.time."""
	if value is None or value == "":
		return None
	if isinstance(value, datetime.timedelta):
		return (datetime.datetime.min + value).time()
	if isinstance(value, datetime.time):
		return value
	return get_datetime(f"2000-01-01 {value}").time()


def _time_str(value):
	value = _as_time(value)
	return value.strftime("%H:%M") if value else None


def get_batch_timing(standard, batch, date, gender=None):
	"""The child's row in BB Academy Settings > Tuition Timings.

	Standard and batch must match. Among the matches, a row for the child's
	gender beats a row with no gender, and a row for this weekday beats an
	All Days row."""
	if not (standard and batch):
		return None
	weekday = getdate(date).strftime("%A")
	rows = frappe.db.sql(
		"""
		SELECT name, gender, weekday, start_time, end_time
		FROM `tabTuition Timing`
		WHERE parenttype = 'BB Academy Settings' AND parentfield = 'tuition_timings'
			AND standard = %(standard)s AND batch = %(batch)s
			AND (IFNULL(gender, '') = '' OR gender = %(gender)s)
			AND weekday IN (%(weekday)s, 'All Days')
		ORDER BY IFNULL(gender, '') = '' ASC, weekday = 'All Days' ASC, idx ASC
		LIMIT 1
		""",
		{"standard": standard, "batch": batch, "gender": gender or "", "weekday": weekday},
		as_dict=True,
	)
	if not rows:
		return None
	row = rows[0]
	return frappe._dict(
		name=row.name,
		start_time=_as_time(row.start_time),
		end_time=_as_time(row.end_time),
	)


def _holiday(child, date, batch):
	holiday = frappe.db.sql(
		"""
		SELECT holiday_type, reason FROM `tabAttendance Holiday`
		WHERE holiday_date = %(date)s AND (
			scope = 'Entire School'
			OR (scope = 'Standard' AND standard = %(standard)s)
			OR (scope = 'Standard + Batch' AND standard = %(standard)s AND batch = %(batch)s)
		)
		LIMIT 1
		""",
		{"date": date, "standard": child.standard, "batch": batch},
		as_dict=True,
	)
	if holiday:
		return holiday[0].reason or holiday[0].holiday_type

	personal = frappe.db.get_value(
		"Student Holiday",
		{"student": child.name, "from_date": ["<=", date], "to_date": [">=", date]},
		"reason",
	)
	return personal or None


def day_state(child, date=None):
	"""Everything the Reached Home card needs for one child on one day."""
	date = getdate(date or today())
	if not reached_home_enabled(child):
		# Turned off on the Student: the app hides the card and the boards skip them.
		return {
			"date": date,
			"state": "disabled",
			"message": _("Reached Home is not enabled for {0}.").format((child.student_name or "").strip()),
			"enabled": False,
			"can_confirm": False,
			"location_mode": location_mode(),
			**{
				k: None
				for k in (
					"tuition_start_time", "tuition_end_time", "early_out_time", "attendance_status",
					"class_started_at", "class_ended_at", "available_from", "remind_at", "overdue_at",
					"confirmed_at", "minutes_after_end", "location_check",
				)
			},
		}
	now = now_datetime()
	batch = student_batch(child)
	timing = get_batch_timing(child.standard, batch, date, child.get("gender"))
	gated = gate_on_class_end()
	session = get_class_session(child.standard, batch, date, child.get("gender")) if gated else None
	class_ended_at = get_datetime(session.ended_at) if session and session.ended_at else None

	attendance = frappe.db.get_value(
		"Student Attendance",
		{"student": child.name, "attendance_date": date},
		["status", "early_out_time"],
		as_dict=True,
	)
	confirmation = frappe.db.get_value(
		"Student Reached Home",
		{"student": child.name, "date": date},
		["confirmed_at", "minutes_after_end", "confirmed_by_relation", "location_check", "distance_from_home"],
		as_dict=True,
	)

	end_time = timing.end_time if timing else None
	early_out = (
		_as_time(attendance.early_out_time)
		if attendance and attendance.status == "Early Outs" and attendance.early_out_time
		else None
	)

	state = {
		"date": date,
		"tuition_start_time": _time_str(timing.start_time) if timing else None,
		"tuition_end_time": _time_str(end_time),
		"early_out_time": _time_str(early_out),
		"attendance_status": attendance.status if attendance else None,
		"class_started_at": session.started_at if session else None,
		"class_ended_at": class_ended_at,
		"available_from": None,
		"remind_at": None,
		"overdue_at": None,
		"confirmed_at": None,
		"minutes_after_end": None,
		"location_check": None,
		"location_mode": location_mode(),
		"can_confirm": False,
		"enabled": True,
	}

	def done(code, message, **extra):
		state.update(extra)
		state.update({"state": code, "message": message})
		return state

	if confirmation:
		return done(
			"confirmed",
			_("Reached home at {0}").format(get_datetime(confirmation.confirmed_at).strftime("%I:%M %p")),
			confirmed_at=confirmation.confirmed_at,
			minutes_after_end=confirmation.minutes_after_end,
			location_check=confirmation.location_check,
		)

	holiday = _holiday(child, date, batch)
	if holiday and not attendance:
		return done("not_applicable", _("Holiday today: {0}").format(holiday))
	if attendance and attendance.status in NOT_ATTENDED:
		return done("not_applicable", _("Marked {0} today.").format(_(attendance.status).lower()))
	if not timing and not attendance and not session:
		return done("not_applicable", _("No class today."))

	if gated and not early_out:
		# The class ends when staff say so, not when the timetable says.
		if not class_ended_at:
			if date < getdate(today()):
				return done("missed", _("Reached Home was not confirmed on this day."))
			if session:
				return done(
					"not_yet",
					_("Class is going on (started at {0}). You can confirm once the class ends.").format(
						get_datetime(session.started_at).strftime("%I:%M %p")
					),
				)
			return done("not_yet", _("You can confirm once the academy marks today's class as ended."))
		ends_at = opens_at = class_ended_at
		state["tuition_end_time"] = class_ended_at.strftime("%H:%M")
	else:
		ends_at = get_datetime(f"{date} {early_out or end_time}") if (early_out or end_time) else None
		opens_at = (
			ends_at if early_out else add_to_date(ends_at, minutes=-LEEWAY_MINUTES)
		) if ends_at else None

	state["available_from"] = opens_at
	state["remind_at"] = add_to_date(ends_at, minutes=20) if ends_at else None
	state["overdue_at"] = add_to_date(ends_at, minutes=OVERDUE_AFTER_MINUTES) if ends_at else None

	if date < getdate(today()):
		return done("missed", _("Reached Home was not confirmed on this day."))
	if opens_at and now < opens_at:
		return done(
			"not_yet",
			_("Tuition ends at {0}. You can confirm after that.").format(ends_at.strftime("%I:%M %p")),
		)

	overdue = bool(state["overdue_at"] and now > state["overdue_at"])
	return done(
		"overdue" if overdue else "pending",
		_("Has {0} reached home? Tap to let the academy know.").format(
			(child.student_name or "").strip()
		),
		can_confirm=True,
	)


# ---------------------------------------------------------------------------
# endpoints
# ---------------------------------------------------------------------------


@frappe.whitelist(allow_guest=True, methods=["GET"])
@parent_api
def get_status(student):
	child = get_child(student)
	return {"student": child_card(child), "reached_home": day_state(child)}


@frappe.whitelist(allow_guest=True, methods=["POST"])
@parent_api
def confirm(student, latitude=None, longitude=None):
	"""Idempotent: a second tap (or a retried request on a bad network)
	returns the first confirmation instead of failing."""
	child = get_child(student)
	state = day_state(child)

	if state["state"] == "confirmed":
		return {"student": child_card(child), "reached_home": state}
	if not state["can_confirm"]:
		frappe.throw(state["message"])

	check, metres = check_location(child.name, latitude, longitude)
	if location_mode() == "required":
		if check == "No phone location":
			frappe.throw(_("Turn on location so the academy can see {0} is home.").format(child.student_name))
		if check == "Away from home":
			frappe.throw(
				_("Your phone is {0} m from the home location saved for {1}. Tap again once you are home.").format(
					metres, child.student_name
				)
			)

	_record(child, state, latitude, longitude, check, metres)
	frappe.db.commit()
	return {"student": child_card(child), "reached_home": day_state(child)}


# A voice note is a few seconds of speech ("she is at her aunt's house"):
# AAC at 32 kbps is ~240 KB a minute, so 2 MB is plenty.
VOICE_NOTE_MAX_BYTES = 2 * 1024 * 1024
VOICE_NOTE_MAX_SECONDS = 120
VOICE_NOTE_EXTENSIONS = ("m4a", "aac", "mp4", "ogg", "opus", "webm", "wav", "mp3", "3gp", "amr")


@frappe.whitelist(allow_guest=True, methods=["POST"])
@parent_api
def confirm_with_voice(student, latitude=None, longitude=None, duration=None):
	"""Reached Home when the geofence can't vouch for it: the child went to a
	relative's house, or the phone isn't at home. The parent records a short
	voice note (multipart field `voice_note`) and it counts as reached home,
	whatever the location mode. The position is still stored when the phone
	has one, so the office can see where the note came from.

	Idempotent like confirm: if today is already confirmed, the note is
	dropped and the first confirmation is returned."""
	child = get_child(student)
	state = day_state(child)

	if state["state"] == "confirmed":
		return {"student": child_card(child), "reached_home": state}
	if not state["can_confirm"]:
		frappe.throw(state["message"])

	upload = frappe.request.files.get("voice_note") if frappe.request else None
	if not upload:
		frappe.throw(_("Record a voice note first."))
	content = upload.stream.read(VOICE_NOTE_MAX_BYTES + 1)
	if not content:
		frappe.throw(_("The voice note is empty. Please record it again."))
	if len(content) > VOICE_NOTE_MAX_BYTES:
		frappe.throw(_("The voice note is too long. Please keep it under a minute."))
	ext = (upload.filename or "").rsplit(".", 1)[-1].lower()
	if ext not in VOICE_NOTE_EXTENSIONS:
		ext = "m4a"

	_check, metres = check_location(child.name, latitude, longitude)
	seconds = min(max(cint(duration), 0), VOICE_NOTE_MAX_SECONDS) or None
	doc = _record(child, state, latitude, longitude, "Voice note", metres, voice_seconds=seconds)

	file = frappe.get_doc(
		{
			"doctype": "File",
			"file_name": f"reached-home-{child.name}-{state['date']}.{ext}",
			"content": content,
			"is_private": 1,
			"attached_to_doctype": "Student Reached Home",
			"attached_to_name": doc.name,
			"attached_to_field": "voice_note",
		}
	).insert(ignore_permissions=True)
	doc.db_set("voice_note", file.file_url, update_modified=False)
	frappe.db.commit()

	return {"student": child_card(child), "reached_home": day_state(child)}


def _record(child, state, latitude, longitude, check, metres, voice_seconds=None):
	"""Insert today's Student Reached Home row. The caller commits."""
	now = now_datetime()
	ends_at = None
	if state["class_ended_at"] and not state["early_out_time"]:
		ends_at = get_datetime(state["class_ended_at"])
	elif state["early_out_time"] or state["tuition_end_time"]:
		ends_at = get_datetime(f"{state['date']} {state['early_out_time'] or state['tuition_end_time']}")

	doc = frappe.get_doc(
		{
			"doctype": "Student Reached Home",
			"student": child.name,
			"standard": child.standard,
			"batch": student_batch(child),
			"date": state["date"],
			"tuition_end_time": state["early_out_time"] or state["tuition_end_time"],
			"confirmed_at": now,
			"minutes_after_end": max(0, int((now - ends_at).total_seconds() // 60)) if ends_at else None,
			"confirmed_by_mobile": current_mobile(),
			"confirmed_by_relation": child.relation,
			"app_session": get_session().name,
			"latitude": flt(latitude) or None,
			"longitude": flt(longitude) or None,
			"location_check": check,
			"distance_from_home": metres,
			"voice_note_seconds": voice_seconds,
		}
	).insert(ignore_permissions=True)
	return doc


@frappe.whitelist(allow_guest=True, methods=["GET"])
@parent_api
def get_history(student, month=None):
	child = get_child(student)
	from_date, to_date = month_range(month)

	rows = frappe.get_all(
		"Student Reached Home",
		filters={"student": child.name, "date": ["between", [from_date, to_date]]},
		fields=[
			"date",
			"confirmed_at",
			"tuition_end_time",
			"minutes_after_end",
			"confirmed_by_relation",
			"location_check",
			"distance_from_home",
		],
		order_by="date desc",
	)
	for row in rows:
		row.tuition_end_time = _time_str(row.tuition_end_time)
		# Late = past the point the office board shows the child as overdue,
		# so the parent's report and the office agree on which days were late.
		row.is_late = row.minutes_after_end is not None and cint(row.minutes_after_end) > OVERDUE_AFTER_MINUTES

	minutes = [cint(r.minutes_after_end) for r in rows if r.minutes_after_end is not None]
	return {
		"student": child_card(child),
		"month": from_date.strftime("%Y-%m"),
		"confirmed_days": len(rows),
		"average_minutes_to_home": round(sum(minutes) / len(minutes)) if minutes else None,
		"longest_minutes_to_home": max(minutes) if minutes else None,
		"late_after_minutes": OVERDUE_AFTER_MINUTES,
		"late_days": sum(1 for r in rows if r.is_late),
		"days": rows,
	}
