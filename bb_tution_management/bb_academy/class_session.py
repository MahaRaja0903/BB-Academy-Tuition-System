# Copyright (c) 2026, Maha Raja  and contributors
# For license information, please see license.txt

"""Tuition class start / end, by standard + batch + gender.

Marking a class ended is what opens Reached Home in the parent app for the
students of that class (mobile_api/reached_home.py). Used by the Tuition Class
bar on the Attendance Manager page and by the staff app (mobile_api/staff.py).

Classes end on their own at the timetable end time (auto_end_due_classes, run
by the scheduler every minute). Staff only step in for a class that runs late:
they mark it Extended, the scheduler leaves it alone, and they tap End Class
when it is really over.
"""

import json

import frappe
from frappe import _
from frappe.utils import add_to_date, cint, get_datetime, get_fullname, getdate, now_datetime, today

from bb_tution_management.mobile_api.reached_home import _time_str, get_batch_timing, get_class_session

CLASS_SESSION = "Class Session"
GENDERS = ("Boys", "Girls")


# ---------------------------------------------------------------------------
# core (no permission checks: callers check)
# ---------------------------------------------------------------------------


def _check(standard, batch, gender=None):
	if not standard or not frappe.db.exists("Standard", standard):
		frappe.throw(_("Choose a standard."))
	if not batch or not frappe.db.exists("Batch", batch):
		frappe.throw(_("Choose a batch."))
	if gender and gender not in GENDERS:
		frappe.throw(_("Gender must be Boys or Girls."))


def _ended_msg(standard, batch, session):
	return _("Class for {0} {1} already ended at {2} today.").format(
		standard, batch, get_datetime(session.ended_at).strftime("%I:%M %p")
	)


def start_session(standard, batch, gender=None, user=None):
	"""Idempotent: starting a class that is already running keeps it."""
	_check(standard, batch, gender)
	date = getdate(today())
	session = get_class_session(standard, batch, date, gender)
	if session:
		if session.status == "Ended":
			frappe.throw(_ended_msg(standard, batch, session))
		return session.name
	doc = frappe.get_doc(
		{
			"doctype": CLASS_SESSION,
			"standard": standard,
			"batch": batch,
			"gender": gender or None,
			"date": date,
			"status": "Started",
			"started_at": now_datetime(),
			"started_by": user or frappe.session.user,
		}
	).insert(ignore_permissions=True)
	return doc.name


def end_session(standard, batch, gender=None, user=None, require_start=True, ended_at=None, auto=False):
	"""Opens Reached Home for the class. Idempotent: ending twice keeps the
	first end time. require_start=False lets the office end a class nobody
	marked as started.

	auto=True is the scheduler ending the class at its timetable time
	(`ended_at`): no user is recorded and the row is flagged auto_ended."""
	_check(standard, batch, gender)
	date = getdate(today())
	session = get_class_session(standard, batch, date, gender)
	now = get_datetime(ended_at) if ended_at else now_datetime()
	user = None if auto else (user or frappe.session.user)
	if not session:
		if require_start:
			frappe.throw(_("Tap Class Started first."))
		# Nobody tapped Started: take the timetable start (started_by stays
		# empty to show it was not tapped).
		timing = get_batch_timing(standard, batch, date, gender)
		started_at = get_datetime(f"{date} {timing.start_time}") if timing else None
		if not started_at or started_at > now:
			started_at = now
		doc = frappe.get_doc(
			{
				"doctype": CLASS_SESSION,
				"standard": standard,
				"batch": batch,
				"gender": gender or None,
				"date": date,
				"status": "Ended",
				"started_at": started_at,
				"ended_at": now,
				"ended_by": user,
				"auto_ended": 1 if auto else 0,
				"duration_minutes": max(0, int((now - started_at).total_seconds() // 60)),
			}
		).insert(ignore_permissions=True)
		return doc.name
	if session.status != "Ended":
		duration = (
			max(0, int((now - get_datetime(session.started_at)).total_seconds() // 60))
			if session.started_at
			else 0
		)
		frappe.db.set_value(
			CLASS_SESSION,
			session.name,
			{"status": "Ended", "ended_at": now, "ended_by": user, "auto_ended": 1 if auto else 0, "duration_minutes": duration},
		)
	return session.name


def _timetable_end(standard, batch, date, gender=None):
	"""Today's timetabled end of this class as a datetime, or None."""
	timing = get_batch_timing(standard, batch, date, gender)
	if not timing or not timing.end_time:
		return None
	return get_datetime(f"{date} {timing.end_time}")


def extend_session(standard, batch, gender=None, user=None):
	"""Staff: this class runs past its timetable end. The scheduler will not
	end it; staff end it with End Class. Starts the class if nobody had."""
	_check(standard, batch, gender)
	user = user or frappe.session.user
	date = getdate(today())
	session = get_class_session(standard, batch, date, gender)
	if session and session.status == "Ended":
		frappe.throw(_ended_msg(standard, batch, session) + " " + _("Reopen it to extend it."))
	if not session:
		start_session(standard, batch, gender, user=user)
		session = get_class_session(standard, batch, date, gender)
		# Nobody tapped Started: keep started_by empty, like end_session does.
		timing = get_batch_timing(standard, batch, date, gender)
		started_at = get_datetime(f"{date} {timing.start_time}") if timing and timing.start_time else None
		values = {"started_by": None}
		if started_at and started_at <= now_datetime():
			values["started_at"] = started_at
		frappe.db.set_value(CLASS_SESSION, session.name, values)
	frappe.db.set_value(CLASS_SESSION, session.name, {"extended": 1, "extended_by": user})
	return session.name


def unextend_session(standard, batch, gender=None):
	"""Undo Extended: the class goes back to ending at its timetable time
	(at once, if that time has passed)."""
	_check(standard, batch, gender)
	session = get_class_session(standard, batch, getdate(today()), gender)
	if session and session.status != "Ended" and session.extended:
		frappe.db.set_value(CLASS_SESSION, session.name, {"extended": 0, "extended_by": None})


def reopen_session(standard, batch, gender=None):
	"""Undo a Class Ended tapped by mistake -- only while no parent of the
	class has confirmed Reached Home yet."""
	_check(standard, batch, gender)
	date = getdate(today())
	session = get_class_session(standard, batch, date, gender)
	if not session or session.status != "Ended":
		return
	# Reopened after its timetable end: the class is running late, so mark it
	# Extended or the scheduler would end it again within a minute.
	ends = _timetable_end(standard, batch, date, session.gender or gender)
	late = bool(ends and now_datetime() >= ends)
	confirmed = frappe.db.sql(
		"""
		SELECT COUNT(*) FROM `tabStudent Reached Home` r
		JOIN `tabStudent` s ON s.name = r.student
		WHERE r.date = %(date)s AND r.standard = %(standard)s AND r.batch = %(batch)s
			AND (%(gender)s = '' OR s.gender = %(gender)s)
		""",
		{"date": date, "standard": standard, "batch": batch, "gender": session.gender or ""},
	)[0][0]
	if confirmed:
		frappe.throw(
			_("{0} parent(s) have already confirmed Reached Home for this class, so it can't be reopened.").format(
				confirmed
			)
		)
	if not session.started_by and not late:
		# Ended straight away by the office: nothing to go back to.
		frappe.delete_doc(CLASS_SESSION, session.name, ignore_permissions=True, force=True)
		return
	values = {"status": "Started", "ended_at": None, "ended_by": None, "auto_ended": 0, "duration_minutes": 0}
	if late:
		values.update(extended=1, extended_by=frappe.session.user)
	frappe.db.set_value(CLASS_SESSION, session.name, values)


# ---------------------------------------------------------------------------
# Attendance Manager: Tuition Class bar
# ---------------------------------------------------------------------------


def _can_view():
	if not frappe.has_permission("Student Attendance", "read"):
		frappe.throw(_("No permission to read attendance"), frappe.PermissionError)


def _can_edit():
	if not frappe.has_permission("Student Attendance", "write"):
		frappe.throw(_("No permission to mark classes"), frappe.PermissionError)


def _genders_arg(genders):
	if isinstance(genders, str):
		genders = json.loads(genders) if genders.strip().startswith("[") else genders.split(",")
	genders = [g.strip() for g in (genders or []) if g and g.strip()]
	return genders or [None]


def _student_counts(standard, batch):
	rows = frappe.db.sql(
		"""
		SELECT IFNULL(gender, '') AS gender, COUNT(*) AS n FROM `tabStudent`
		WHERE status = 'Active' AND standard = %(standard)s
			AND IF(IFNULL(attendance_batch_set, 0) = 1, attendance_batch, current_batch) = %(batch)s
		GROUP BY IFNULL(gender, '')
		""",
		{"standard": standard, "batch": batch},
		as_dict=True,
	)
	return {r.gender: r.n for r in rows}


@frappe.whitelist()
def get_classes(standard, batch, date=None, gender=None):
	"""The day's classes for a standard + batch: one card per timetable slot.
	Boys and girls who share a slot (and session) share a card."""
	_can_view()
	_check(standard, batch, gender)
	date = getdate(date or today())
	counts = _student_counts(standard, batch)

	genders = [gender] if gender else [g for g in GENDERS if counts.get(g) or get_batch_timing(standard, batch, date, g)]

	cards = {}
	for g in genders:
		timing = get_batch_timing(standard, batch, date, g)
		session = get_class_session(standard, batch, date, g)
		key = (
			_time_str(timing.start_time) if timing else None,
			_time_str(timing.end_time) if timing else None,
			session.name if session else None,
		)
		card = cards.get(key)
		if not card:
			card = cards[key] = {
				"genders": [],
				"students": 0,
				"timing_start": key[0],
				"timing_end": key[1],
				"session": session.name if session else None,
				"status": session.status if session else "Not Started",
				"started_at": session.started_at if session else None,
				"started_by": get_fullname(session.started_by) if session and session.started_by else None,
				"ended_at": session.ended_at if session else None,
				"ended_by": get_fullname(session.ended_by) if session and session.ended_by else None,
				"extended": bool(session and session.extended),
				"auto_ended": bool(session and session.auto_ended),
			}
		card["genders"].append(g)
		card["students"] += counts.get(g, 0)

	out = sorted(cards.values(), key=lambda c: (c["timing_start"] or "99", c["genders"]))
	return {"date": date, "is_today": date == getdate(today()), "classes": out}


@frappe.whitelist(methods=["POST"])
def start_classes(standard, batch, genders=None):
	_can_edit()
	for g in _genders_arg(genders):
		start_session(standard, batch, g)
	frappe.db.commit()
	return get_classes(standard, batch)


@frappe.whitelist(methods=["POST"])
def end_classes(standard, batch, genders=None):
	_can_edit()
	for g in _genders_arg(genders):
		end_session(standard, batch, g, require_start=False)
	frappe.db.commit()
	return get_classes(standard, batch)


@frappe.whitelist(methods=["POST"])
def reopen_classes(standard, batch, genders=None):
	_can_edit()
	for g in _genders_arg(genders):
		reopen_session(standard, batch, g)
	frappe.db.commit()
	return get_classes(standard, batch)


@frappe.whitelist(methods=["POST"])
def extend_classes(standard, batch, genders=None):
	_can_edit()
	for g in _genders_arg(genders):
		extend_session(standard, batch, g)
	frappe.db.commit()
	return get_classes(standard, batch)


@frappe.whitelist(methods=["POST"])
def unextend_classes(standard, batch, genders=None):
	_can_edit()
	for g in _genders_arg(genders):
		unextend_session(standard, batch, g)
	frappe.db.commit()
	return get_classes(standard, batch)


# ---------------------------------------------------------------------------
# Attendance dashboard: End Class (every standard + batch + gender at once)
# ---------------------------------------------------------------------------

# A class counts as "going on now" from its timetabled start (plus this many minutes before)
# until this long after its timetabled end (staff often end a little late).
ONGOING_BEFORE_MINUTES = 0
ONGOING_AFTER_MINUTES = 180

ATTENDED = ("Present", "Late", "Early Outs")


def _holiday_for(standard, batch, date):
	"""A holiday that covers this standard + batch today, if any."""
	return frappe.db.sql(
		"""
		SELECT name FROM `tabAttendance Holiday`
		WHERE holiday_date = %(date)s AND (
			scope = 'Entire School'
			OR (scope = 'Standard' AND standard = %(standard)s)
			OR (scope = 'Standard + Batch' AND standard = %(standard)s AND batch = %(batch)s))
		LIMIT 1
		""",
		{"date": date, "standard": standard, "batch": batch},
	)


@frappe.whitelist()
def get_today_classes():
	"""Every class of today, one row per standard + batch + gender, with its
	timetable slot, head count, today's attendance and Class Session status.

	`ongoing` marks the classes running now (or started and not yet ended):
	the End Class dialog offers those first."""
	_can_view()
	date = getdate(today())
	now = now_datetime()

	groups = frappe.db.sql(
		"""
		SELECT s.standard,
			IF(IFNULL(s.attendance_batch_set, 0) = 1, s.attendance_batch, s.current_batch) AS batch,
			IFNULL(s.gender, '') AS gender,
			COUNT(*) AS students,
			SUM(a.status IN %(attended)s) AS attended
		FROM `tabStudent` s
		LEFT JOIN `tabStudent Attendance` a ON a.student = s.name AND a.attendance_date = %(date)s
		WHERE s.status = 'Active' AND IFNULL(s.standard, '') != ''
		GROUP BY 1, 2, 3
		HAVING IFNULL(batch, '') != ''
		""",
		{"date": date, "attended": ATTENDED},
		as_dict=True,
	)

	out = []
	for g in groups:
		gender = g.gender if g.gender in GENDERS else None
		timing = get_batch_timing(g.standard, g.batch, date, gender)
		session = get_class_session(g.standard, g.batch, date, gender)
		if not timing and not session and not g.attended:
			continue  # no class for this group today
		if _holiday_for(g.standard, g.batch, date) and not session and not g.attended:
			continue

		status = session.status if session else "Not Started"
		ongoing = status == "Started"
		if status == "Not Started" and timing and timing.start_time and timing.end_time:
			starts = get_datetime(f"{date} {timing.start_time}")
			ends = get_datetime(f"{date} {timing.end_time}")
			ongoing = (
				add_to_date(starts, minutes=-ONGOING_BEFORE_MINUTES)
				<= now
				<= add_to_date(ends, minutes=ONGOING_AFTER_MINUTES)
			)
		elif status == "Not Started" and not timing:
			# Attendance taken but no timetable row: treat as running today.
			ongoing = bool(g.attended)

		out.append(
			{
				"key": f"{g.standard}|{g.batch}|{gender or ''}",
				"standard": g.standard,
				"batch": g.batch,
				"gender": gender,
				"students": cint(g.students),
				"attended": cint(g.attended),
				"timing_start": _time_str(timing.start_time) if timing else None,
				"timing_end": _time_str(timing.end_time) if timing else None,
				"status": status,
				"ongoing": ongoing,
				"started_at": session.started_at if session else None,
				"ended_at": session.ended_at if session else None,
				"ended_by": get_fullname(session.ended_by) if session and session.ended_by else None,
				"extended": bool(session and session.extended),
				"auto_ended": bool(session and session.auto_ended),
			}
		)

	out.sort(key=lambda c: (c["timing_end"] or "99", c["standard"], c["batch"], c["gender"] or ""))
	return {"date": date, "now": now, "classes": out}


def _classes_arg(classes):
	if isinstance(classes, str):
		classes = json.loads(classes)
	picked = []
	for c in classes or []:
		gender = (c.get("gender") or "").strip() or None
		picked.append((c.get("standard"), c.get("batch"), gender))
	if not picked:
		frappe.throw(_("Choose at least one class."))
	return picked


@frappe.whitelist(methods=["POST"])
def end_selected_classes(classes):
	"""End several classes at once. `classes` = [{standard, batch, gender}].
	Ending opens Reached Home in the parent app for those students."""
	_can_edit()
	picked = _classes_arg(classes)
	for standard, batch, gender in picked:
		end_session(standard, batch, gender, require_start=False)
	frappe.db.commit()
	result = get_today_classes()
	result["ended"] = len(picked)
	return result


@frappe.whitelist(methods=["POST"])
def reopen_selected_classes(classes):
	"""Undo End Class (refused once a parent of that class has confirmed)."""
	_can_edit()
	for standard, batch, gender in _classes_arg(classes):
		reopen_session(standard, batch, gender)
	frappe.db.commit()
	return get_today_classes()


@frappe.whitelist(methods=["POST"])
def extend_selected_classes(classes):
	"""Mark classes Extended: they run past the timetable, so they are not
	ended automatically. Staff end them with End Class."""
	_can_edit()
	for standard, batch, gender in _classes_arg(classes):
		extend_session(standard, batch, gender)
	frappe.db.commit()
	return get_today_classes()


@frappe.whitelist(methods=["POST"])
def unextend_selected_classes(classes):
	_can_edit()
	for standard, batch, gender in _classes_arg(classes):
		unextend_session(standard, batch, gender)
	frappe.db.commit()
	return get_today_classes()


# ---------------------------------------------------------------------------
# Scheduler: end every class at its timetable end time
# ---------------------------------------------------------------------------


def auto_end_due_classes():
	"""Ends today's classes whose timetable end time has passed, stamped with
	that end time. Skipped: classes staff marked Extended, classes already
	ended, and classes that did not run (no session and nobody present, e.g. a
	holiday). Runs every minute (hooks.py)."""
	date = getdate(today())
	now = now_datetime()

	groups = frappe.db.sql(
		"""
		SELECT s.standard,
			IF(IFNULL(s.attendance_batch_set, 0) = 1, s.attendance_batch, s.current_batch) AS batch,
			IFNULL(s.gender, '') AS gender,
			SUM(a.status IN %(attended)s) AS attended
		FROM `tabStudent` s
		LEFT JOIN `tabStudent Attendance` a ON a.student = s.name AND a.attendance_date = %(date)s
		WHERE s.status = 'Active' AND IFNULL(s.standard, '') != ''
		GROUP BY 1, 2, 3
		HAVING IFNULL(batch, '') != ''
		""",
		{"date": date, "attended": ATTENDED},
		as_dict=True,
	)

	ended = 0
	for g in groups:
		gender = g.gender if g.gender in GENDERS else None
		ends = _timetable_end(g.standard, g.batch, date, gender)
		if not ends or now < ends:
			continue
		session = get_class_session(g.standard, g.batch, date, gender)
		if session and (session.status == "Ended" or session.extended):
			continue
		if not session and not cint(g.attended):
			continue  # the class did not run today
		try:
			end_session(g.standard, g.batch, gender, require_start=False, ended_at=ends, auto=True)
			frappe.db.commit()
			ended += 1
		except Exception:
			frappe.db.rollback()
			frappe.log_error(
				title="Auto end class failed",
				message=f"{g.standard} {g.batch} {gender or ''}\n{frappe.get_traceback()}",
			)
	return ended
