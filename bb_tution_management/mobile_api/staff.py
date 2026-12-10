# Copyright (c) 2026, Maha Raja  and contributors
# For license information, please see license.txt

"""Staff side of the app: start and end a class, then watch who reached home.

    POST staff.login            username / email / mobile + desk password -> token
    POST staff.logout
    GET  staff.get_options      standards, batches and today's class sessions
    GET  staff.get_board        one standard + batch on a day: the class session
                                and every student's Reached Home state
    POST staff.start_class      Class Started for a standard + batch, today
    POST staff.end_class        Class Ended; parents can now confirm Reached Home
    POST staff.extend_class     Class runs past its timetable end: not ended
                                automatically, staff end it with end_class
    POST staff.unextend_class   Undo extend_class

Classes end on their own at the timetable end time (scheduler); end_class is
for Extended classes, or for ending one early.

Staff sign in with their own desk (Frappe User) password. The user must be
enabled and hold one of STAFF_ROLES (site config parent_app.staff_roles
overrides the list). The app sends the token in `X-Staff-Token`; a parent
token is never accepted here, nor a staff token on the parent endpoints.

Once a class is ended, `minutes_after_end` on each confirmation is the time
the child took to get home, counted from the moment staff tapped Class Ended.
"""

import functools

import frappe
from frappe import _
from frappe.utils import (
	add_to_date,
	cint,
	get_datetime,
	get_fullname,
	getdate,
	now_datetime,
	today,
)

from bb_tution_management.bb_academy.class_session import end_session, extend_session, start_session, unextend_session
from bb_tution_management.mobile_api.auth import _hit
from bb_tution_management.mobile_api.reached_home import day_state, get_class_session
from bb_tution_management.mobile_api.utils import (
	MOBILE_FIELDS,
	VISIBLE_STATUSES,
	hash_token,
	new_token,
	normalize_mobile,
	reached_home_columns,
	reached_home_enabled,
	relation_of,
	student_batch,
)

STAFF_TOKEN_HEADER = "X-Staff-Token"
STAFF_SESSION = "Staff App Session"
CLASS_SESSION = "Class Session"

DEFAULT_STAFF_ROLES = ("System Manager", "Teacher", "Receptionist", "Attendance Manager")

# Staff phones are shared less than parents' but are still phones: a month,
# sliding forward with use.
SESSION_DAYS = 30
TOUCH_EVERY_MINUTES = 30

MAX_PASSWORD_FAILURES = 5
PASSWORD_LOCK_SECONDS = 900
LOGIN_LIMITS_PER_IP = [(30, 3600)]


# ---------------------------------------------------------------------------
# who is calling
# ---------------------------------------------------------------------------


def staff_roles():
	roles = (frappe.conf.get("parent_app") or {}).get("staff_roles")
	return tuple(roles) if roles else DEFAULT_STAFF_ROLES


def _is_staff(user):
	if not user or user == "Guest":
		return False
	enabled, user_type = frappe.db.get_value("User", user, ["enabled", "user_type"]) or (0, None)
	if not cint(enabled) or user_type != "System User":
		return False
	return bool(set(frappe.get_roles(user)) & set(staff_roles()))


def get_staff_session():
	"""The Staff App Session for this request, or raise 401."""
	if getattr(frappe.local, "staff_app_session", None):
		return frappe.local.staff_app_session

	token = (frappe.get_request_header(STAFF_TOKEN_HEADER) or "").strip()
	if not token:
		raise frappe.AuthenticationError(_("Please sign in again."))

	session = frappe.db.get_value(
		STAFF_SESSION,
		{"token_hash": hash_token(token)},
		["name", "user", "revoked", "expires_on", "last_active"],
		as_dict=True,
	)
	if not session or cint(session.revoked) or get_datetime(session.expires_on) < now_datetime():
		raise frappe.AuthenticationError(_("Your sign-in has expired. Please sign in again."))
	if not _is_staff(session.user):
		raise frappe.AuthenticationError(_("This account can no longer use the staff app."))

	now = now_datetime()
	if not session.last_active or get_datetime(session.last_active) < add_to_date(now, minutes=-TOUCH_EVERY_MINUTES):
		frappe.db.set_value(
			STAFF_SESSION,
			session.name,
			{"last_active": now, "expires_on": add_to_date(now, days=SESSION_DAYS)},
			update_modified=False,
		)
		frappe.db.commit()

	frappe.local.staff_app_session = session
	return session


def staff_api(fn):
	"""Guard for every signed-in staff endpoint (they are allow_guest, as the
	app does not hold a desk cookie)."""

	@functools.wraps(fn)
	def wrapper(*args, **kwargs):
		get_staff_session()
		return fn(*args, **kwargs)

	return wrapper


def current_user():
	return get_staff_session().user


def _staff_card(user):
	return {"user": user, "full_name": get_fullname(user)}


# ---------------------------------------------------------------------------
# sign in / out
# ---------------------------------------------------------------------------


def _resolve_user(login_id):
	"""A User from what staff type: their user id, email, username or mobile."""
	login_id = (login_id or "").strip()
	if not login_id or login_id.lower() == "guest":
		return None
	user = frappe.db.get_value("User", {"name": login_id}) or frappe.db.get_value(
		"User", {"email": login_id}
	) or frappe.db.get_value("User", {"username": login_id})
	if not user:
		mobile = normalize_mobile(login_id)
		if mobile:
			user = frappe.db.get_value("User", {"mobile_no": ["like", f"%{mobile}"], "enabled": 1})
	return user


@frappe.whitelist(allow_guest=True, methods=["POST"])
def login(username, password, device_id=None, device_name=None, platform=None, app_version=None):
	from frappe.utils.password import check_password

	_hit(f"staff-login-ip:{frappe.local.request_ip}", LOGIN_LIMITS_PER_IP)

	wrong = _("Username or password is incorrect.")
	user = _resolve_user(username)
	failures_key = frappe.cache.make_key(f"staff_app:pwfail:{user or (username or '').strip().lower()}")
	if cint(frappe.cache.get(failures_key)) >= MAX_PASSWORD_FAILURES:
		frappe.throw(
			_("Too many wrong passwords. Try again in 15 minutes."),
			frappe.RateLimitExceededError,
		)

	try:
		if not user:
			raise frappe.AuthenticationError
		check_password(user, password or "", delete_tracker_cache=False)
	except frappe.AuthenticationError:
		count = frappe.cache.incr(failures_key)
		if count == 1:
			frappe.cache.expire(failures_key, PASSWORD_LOCK_SECONDS)
		frappe.throw(wrong, frappe.AuthenticationError)

	frappe.cache.delete(failures_key)
	if not _is_staff(user):
		frappe.throw(
			_("This account is not allowed to use the staff app. Ask the admin for the Teacher role."),
			frappe.AuthenticationError,
		)

	if device_id:
		for old in frappe.get_all(
			STAFF_SESSION, {"user": user, "device_id": device_id, "revoked": 0}, pluck="name"
		):
			frappe.db.set_value(STAFF_SESSION, old, "revoked", 1, update_modified=False)

	token = new_token()
	now = now_datetime()
	frappe.get_doc(
		{
			"doctype": STAFF_SESSION,
			"user": user,
			"token_hash": hash_token(token),
			"expires_on": add_to_date(now, days=SESSION_DAYS),
			"last_active": now,
			"device_id": (device_id or "")[:140],
			"device_name": (device_name or "")[:140],
			"platform": (platform or "")[:40],
			"app_version": (app_version or "")[:40],
		}
	).insert(ignore_permissions=True)
	frappe.db.commit()

	return {
		"token": token,
		"token_header": STAFF_TOKEN_HEADER,
		"role": "staff",
		"expires_in_days": SESSION_DAYS,
		"staff": _staff_card(user),
	}


@frappe.whitelist(allow_guest=True, methods=["POST"])
@staff_api
def logout():
	session = get_staff_session()
	frappe.db.set_value(STAFF_SESSION, session.name, "revoked", 1, update_modified=False)
	frappe.db.commit()
	return {"ok": True}


# ---------------------------------------------------------------------------
# class sessions
# ---------------------------------------------------------------------------


def _session_out(session):
	if not session:
		return None
	duration = None
	if session.started_at and session.ended_at:
		duration = max(0, int((get_datetime(session.ended_at) - get_datetime(session.started_at)).total_seconds() // 60))
	return {
		"name": session.name,
		"status": session.status,
		"started_at": session.started_at,
		"started_by": get_fullname(session.started_by) if session.started_by else None,
		"ended_at": session.ended_at,
		"ended_by": get_fullname(session.ended_by) if session.ended_by else None,
		"duration_minutes": duration,
		"extended": bool(session.get("extended")),
		"auto_ended": bool(session.get("auto_ended")),
	}


def _check_standard_batch(standard, batch):
	if not standard or not frappe.db.exists("Standard", standard):
		frappe.throw(_("Choose a standard."))
	if not batch or not frappe.db.exists("Batch", batch):
		frappe.throw(_("Choose a batch."))


@frappe.whitelist(allow_guest=True, methods=["GET"])
@staff_api
def get_options():
	standards = frappe.get_all(
		"Standard", filters={"is_active": 1}, fields=["name"], order_by="academic_order asc, name asc", pluck="name"
	)
	batches = frappe.get_all(
		"Batch", filters={"is_active": 1}, fields=["name"], order_by="display_order asc, name asc", pluck="name"
	)
	sessions = frappe.get_all(
		CLASS_SESSION,
		filters={"date": today()},
		fields=["name", "standard", "batch", "gender", "status", "started_at", "ended_at", "started_by", "ended_by", "extended", "auto_ended"],
		order_by="modified desc",
	)
	return {
		"staff": _staff_card(current_user()),
		"today": getdate(today()),
		"standards": standards,
		"batches": batches,
		"sessions": [dict(_session_out(s), standard=s.standard, batch=s.batch, gender=s.gender) for s in sessions],
	}


@frappe.whitelist(allow_guest=True, methods=["POST"])
@staff_api
def start_class(standard, batch, gender=None):
	"""Idempotent: starting a class that is already running returns it.
	gender (Boys/Girls) is optional: without it the class covers both."""
	start_session(standard, batch, gender or None, user=current_user())
	frappe.db.commit()
	return get_board(standard, batch)


@frappe.whitelist(allow_guest=True, methods=["POST"])
@staff_api
def end_class(standard, batch, gender=None):
	"""Opens Reached Home for every parent in this standard + batch (+ gender).
	Idempotent: ending a class twice keeps the first end time."""
	end_session(standard, batch, gender or None, user=current_user())
	frappe.db.commit()
	return get_board(standard, batch)


@frappe.whitelist(allow_guest=True, methods=["POST"])
@staff_api
def extend_class(standard, batch, gender=None):
	"""The class runs past its timetable end: the scheduler will not end it.
	Staff end it with end_class when it is over."""
	extend_session(standard, batch, gender or None, user=current_user())
	frappe.db.commit()
	return get_board(standard, batch)


@frappe.whitelist(allow_guest=True, methods=["POST"])
@staff_api
def unextend_class(standard, batch, gender=None):
	"""Undo extend_class: the class ends at its timetable time again."""
	unextend_session(standard, batch, gender or None)
	frappe.db.commit()
	return get_board(standard, batch)


# ---------------------------------------------------------------------------
# the board
# ---------------------------------------------------------------------------

# Most urgent first.
_ORDER = {"overdue": 0, "pending": 1, "missed": 2, "not_yet": 3, "confirmed": 4, "not_applicable": 5}


@frappe.whitelist(allow_guest=True, methods=["GET"])
@staff_api
def get_board(standard, batch, date=None):
	_check_standard_batch(standard, batch)
	date = getdate(date or today())
	if date > getdate(today()):
		frappe.throw(_("That day has not come yet."))

	students = frappe.get_all(
		"Student",
		filters={"standard": standard, "status": ["in", VISIBLE_STATUSES]},
		fields=[
			"name",
			"student_name",
			"gender",
			"standard",
			"current_batch",
			"attendance_batch",
			"attendance_batch_set",
			*[col for col, _r in MOBILE_FIELDS],
			*reached_home_columns(),
		],
		order_by="student_name asc",
	)
	# Students with Reached Home turned off on their record are not tracked here.
	students = [s for s in students if student_batch(s) == batch and reached_home_enabled(s)]

	numbers_of = {
		s.name: [n for n in (normalize_mobile(s.get(col)) for col, _r in MOBILE_FIELDS) if n] for s in students
	}
	all_numbers = sorted({n for nums in numbers_of.values() for n in nums})
	app_numbers = (
		set(
			frappe.get_all(
				"Parent App Session",
				filters={"revoked": 0, "mobile": ["in", all_numbers]},
				pluck="mobile",
				distinct=True,
			)
		)
		if all_numbers
		else set()
	)
	confirmations = {
		r.student: r
		for r in frappe.get_all(
			"Student Reached Home",
			filters={"date": date, "student": ["in", [s.name for s in students] or [""]]},
			fields=["student", "confirmed_by_relation", "distance_from_home", "voice_note"],
		)
	}

	rows, minutes = [], []
	for s in students:
		numbers = numbers_of[s.name]
		s.relation = relation_of(s, numbers[0] if numbers else "")
		state = day_state(s, date)
		confirmation = confirmations.get(s.name)
		if state["minutes_after_end"] is not None:
			minutes.append(cint(state["minutes_after_end"]))
		rows.append(
			{
				"student": s.name,
				"student_name": (s.student_name or "").strip(),
				"gender": s.gender,
				"attendance_status": state["attendance_status"],
				"state": state["state"],
				"message": state["message"],
				"confirmed_at": state["confirmed_at"],
				"minutes_after_end": state["minutes_after_end"],
				"confirmed_by_relation": confirmation.confirmed_by_relation if confirmation else None,
				"location_check": state["location_check"],
				"distance_from_home": confirmation.distance_from_home if confirmation else None,
				"voice_note": confirmation.voice_note if confirmation else None,
				"early_out_time": state["early_out_time"],
				"overdue_at": state["overdue_at"],
				"has_app": bool(set(numbers) & app_numbers),
				"contact": s.preferred_whatsapp_number or next(
					(s.get(col) for col, _r in MOBILE_FIELDS if s.get(col)), None
				),
			}
		)

	rows.sort(key=lambda r: (_ORDER.get(r["state"], 6), r["student_name"]))

	def count(*states):
		return sum(1 for r in rows if r["state"] in states)

	return {
		"date": date,
		"is_today": date == getdate(today()),
		"standard": standard,
		"batch": batch,
		"class_session": _session_out(get_class_session(standard, batch, date)),
		"summary": {
			"total": len(rows),
			"reached": count("confirmed"),
			"waiting": count("pending", "overdue"),
			"overdue": count("overdue"),
			"not_yet": count("not_yet"),
			"missed": count("missed"),
			"absent": sum(
				1 for r in rows if r["state"] == "not_applicable" and r["attendance_status"] in ("Absent", "Discontinued")
			),
			"not_applicable": count("not_applicable"),
			"without_app": sum(1 for r in rows if not r["has_app"]),
			"average_minutes": round(sum(minutes) / len(minutes)) if minutes else None,
			"longest_minutes": max(minutes) if minutes else None,
		},
		"students": rows,
	}
