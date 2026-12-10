# Copyright (c) 2026, Maha Raja  and contributors
# For license information, please see license.txt

"""Shared plumbing for the parent app API: who is calling, which children they
may see, and small formatting helpers every screen uses.

How a parent is identified
--------------------------
A parent signs in with a mobile number and a one-time code (auth.py). The
number is the account: every Student whose father, mother, guardian or
WhatsApp number matches it is that parent's child. Brothers and sisters at the
tuition therefore appear under one login with no extra setup, and when the
office corrects a number on the Student the app follows on the next request.

Each request carries the session token in the `X-Parent-Token` header. The
`Authorization` header is deliberately not used: Frappe reads it itself and
rejects any Bearer token it did not issue.
"""

import functools
import hashlib
import secrets

import frappe
from frappe import _
from frappe.utils import (
	add_days,
	add_to_date,
	cint,
	get_datetime,
	get_first_day,
	get_last_day,
	getdate,
	now_datetime,
	today,
)

API_VERSION = "1.0"
TOKEN_HEADER = "X-Parent-Token"

# Sign-ins last six months and slide forward with use, so a parent who opens
# the app every week is never asked for a code again.
SESSION_DAYS = 180

# last_active is written at most this often, so reading screens does not turn
# every request into a database write.
TOUCH_EVERY_MINUTES = 30

# Only students currently on the roll show up in the app.
VISIBLE_STATUSES = ("Active", "Suspended")

# Student fields that may hold a parent's number, and who that number belongs to.
MOBILE_FIELDS = [
	("father_mobile_number", "Father"),
	("mother_mobile_number", "Mother"),
	("guardian_mobile_number", "Guardian"),
	("preferred_whatsapp_number", "Parent"),
]

# Student checkbox (default on): show Reached Home for this child in the app
# and track their trip home on the staff and office boards.
REACHED_HOME_FIELD = "enable_reached_home"


def reached_home_columns():
	"""[REACHED_HOME_FIELD] once the column exists, else []: lets this code run
	before `bench migrate` adds it (everyone is then treated as enabled)."""
	return [REACHED_HOME_FIELD] if frappe.db.has_column("Student", REACHED_HOME_FIELD) else []


def reached_home_enabled(student):
	"""A student row/doc without the field (older schema) counts as enabled."""
	value = student.get(REACHED_HOME_FIELD)
	return True if value is None else bool(cint(value))


# ---------------------------------------------------------------------------
# numbers and tokens
# ---------------------------------------------------------------------------


def normalize_mobile(number):
	"""The last 10 digits: the numbers on file mix 98xxx, 9198xxx and +91 98xxx."""
	digits = "".join(ch for ch in str(number or "") if ch.isdigit())
	return digits[-10:] if len(digits) >= 10 else ""


def mask_mobile(mobile):
	mobile = normalize_mobile(mobile)
	return f"{mobile[:2]}******{mobile[-2:]}" if mobile else ""


def hash_token(token):
	return hashlib.sha256((token or "").encode()).hexdigest()


def new_token():
	return secrets.token_urlsafe(32)


# ---------------------------------------------------------------------------
# children of a number
# ---------------------------------------------------------------------------


def _sql_mobile(column):
	"""A column reduced to its last 10 digits inside SQL."""
	cleaned = f"IFNULL(s.`{column}`, '')"
	for ch in (" ", "-", "+", "(", ")"):
		cleaned = f"REPLACE({cleaned}, '{ch}', '')"
	return f"RIGHT({cleaned}, 10)"


def students_for_mobile(mobile):
	"""Every on-roll student linked to this number, with how the caller is
	related to each (a mother may be the father's number on one child)."""
	mobile = normalize_mobile(mobile)
	if not mobile:
		return []

	matches = " OR ".join(f"{_sql_mobile(col)} = %(mobile)s" for col, _ in MOBILE_FIELDS)
	rows = frappe.db.sql(
		f"""
		SELECT s.name, s.student_name, s.gender, s.image, s.status, s.standard, s.date_of_birth,
			s.current_batch, s.attendance_batch, s.attendance_batch_set,
			s.father_name, s.mother_name, s.guardian_name, s.relation_with_guardian,
			{", ".join(f"s.`{col}`" for col in [c for c, _ in MOBILE_FIELDS] + reached_home_columns())}
		FROM `tabStudent` s
		WHERE s.status IN %(statuses)s AND ({matches})
		ORDER BY s.admission_date ASC, s.name ASC
		""",
		{"mobile": mobile, "statuses": VISIBLE_STATUSES},
		as_dict=True,
	)

	for row in rows:
		row.relation = relation_of(row, mobile)
	return rows


def relation_of(student, mobile):
	for column, relation in MOBILE_FIELDS:
		if normalize_mobile(student.get(column)) == mobile:
			if relation == "Guardian" and student.get("relation_with_guardian"):
				return student.relation_with_guardian
			return relation
	return "Parent"


def parent_name_for(student, relation):
	"""Name to greet the caller by, from the first child's record."""
	if relation == "Father":
		return student.get("father_name")
	if relation == "Mother":
		return student.get("mother_name")
	if relation == "Parent":
		return student.get("father_name") or student.get("mother_name")
	return student.get("guardian_name")


def student_batch(student):
	"""The batch the student actually sits in today (a temporary attendance
	batch wins over the enrolled one) -- same rule as the staff screens."""
	return student.attendance_batch if cint(student.get("attendance_batch_set")) else student.current_batch


# ---------------------------------------------------------------------------
# session
# ---------------------------------------------------------------------------


def _token_from_request():
	token = frappe.get_request_header(TOKEN_HEADER) or ""
	return token.strip()


def get_session():
	"""The Parent App Session for this request, or raise 401."""
	if getattr(frappe.local, "parent_app_session", None):
		return frappe.local.parent_app_session

	token = _token_from_request()
	if not token:
		raise frappe.AuthenticationError(_("Please sign in again."))

	session = frappe.db.get_value(
		"Parent App Session",
		{"token_hash": hash_token(token)},
		["name", "mobile", "revoked", "expires_on", "last_active"],
		as_dict=True,
	)
	if not session or cint(session.revoked) or get_datetime(session.expires_on) < now_datetime():
		raise frappe.AuthenticationError(_("Your sign-in has expired. Please sign in again."))

	# A disabled (or deleted, in password mode) account ends every session at once.
	account = frappe.db.get_value(ACCOUNT_DOCTYPE, session.mobile, ["enabled"], as_dict=True)
	if (account and not cint(account.enabled)) or (not account and not otp_login_enabled()):
		raise frappe.AuthenticationError(_("This account is disabled. Please contact the academy."))

	_touch(session)
	frappe.local.parent_app_session = session
	return session


def otp_login_enabled():
	"""Password sign-in is the default; OTP comes back with parent_app.otp_enabled = 1."""
	return cint((frappe.conf.get("parent_app") or {}).get("otp_enabled"))


def _touch(session):
	now = now_datetime()
	if session.last_active and get_datetime(session.last_active) > add_to_date(
		now, minutes=-TOUCH_EVERY_MINUTES
	):
		return
	frappe.db.set_value(
		"Parent App Session",
		session.name,
		{"last_active": now, "expires_on": add_to_date(now, days=SESSION_DAYS)},
		update_modified=False,
	)
	# Read endpoints are GETs and Frappe does not commit those by itself.
	frappe.db.commit()


def parent_api(fn):
	"""Guard for every signed-in endpoint.

	The endpoints are whitelisted with allow_guest (a parent is not a Frappe
	User), so this decorator *is* the authentication. It also resolves the
	caller's children once per request into frappe.local.parent_children.
	"""

	@functools.wraps(fn)
	def wrapper(*args, **kwargs):
		session = get_session()
		frappe.local.parent_children = students_for_mobile(session.mobile)
		return fn(*args, **kwargs)

	return wrapper


def current_mobile():
	return get_session().mobile


def children():
	return getattr(frappe.local, "parent_children", None) or []


def get_child(student):
	"""The student, if this parent may see them; else 403.

	Checked on every call rather than trusted from sign-in, so a number removed
	from a Student loses access immediately.
	"""
	if not student:
		frappe.throw(_("Choose a student."), frappe.ValidationError)
	for child in children():
		if child.name == student:
			return child
	raise frappe.PermissionError(_("This student is not linked to your mobile number."))


# ---------------------------------------------------------------------------
# small helpers
# ---------------------------------------------------------------------------


def month_range(month=None):
	"""'2026-11' (or nothing, for this month) -> (first day, last day).

	The last day is capped at today so a running month is not shown as days
	that have not happened yet.
	"""
	try:
		anchor = getdate(f"{month}-01") if month else getdate(today())
	except Exception:
		frappe.throw(_("Month must look like 2026-11."))
	first, last = get_first_day(anchor), get_last_day(anchor)
	if first > getdate(today()):
		frappe.throw(_("That month has not started yet."))
	return first, min(last, getdate(today()))


def month_key(date):
	return getdate(date).strftime("%Y-%m")


def recent_months(count=6):
	"""['2026-12', '2026-11', ...] newest first, for month pickers."""
	months, d = [], get_first_day(getdate(today()))
	for _i in range(count):
		months.append(month_key(d))
		d = get_first_day(add_days(d, -1))
	return months


def pct(part, whole):
	return round((part / whole) * 100, 1) if whole else 0.0


def photo_url(student):
	"""Student photos are private files, so the app fetches them through
	profile.get_photo with its token rather than by file URL."""
	if not student.get("image"):
		return None
	return f"/api/method/bb_tution_management.mobile_api.profile.get_photo?student={student.name}"


def child_card(child):
	"""The compact student object every screen uses in its header."""
	return {
		"student": child.name,
		"student_name": (child.student_name or "").strip(),
		"standard": child.standard,
		"batch": student_batch(child),
		"gender": child.gender,
		"status": child.status,
		"relation": child.relation,
		"photo": photo_url(child),
		"reached_home_enabled": reached_home_enabled(child),
		# The app wishes the child a happy birthday on Home on the day.
		"date_of_birth": str(child.date_of_birth) if child.get("date_of_birth") else None,
	}


# ---------------------------------------------------------------------------
# passwords (login by mobile + password; see auth.login)
# ---------------------------------------------------------------------------

ACCOUNT_DOCTYPE = "Parent App Account"
MIN_PASSWORD_LENGTH = 6

# No 0/O, 1/l/I: these passwords are read out over the counter or the phone.
_PASSWORD_ALPHABET = "abcdefghjkmnpqrstuvwxyzABCDEFGHJKLMNPQRSTUVWXYZ23456789"


def generate_password(length=8):
	return "".join(secrets.choice(_PASSWORD_ALPHABET) for _i in range(length))


def validate_new_password(password, mobile=None):
	password = password or ""
	if len(password) < MIN_PASSWORD_LENGTH:
		frappe.throw(_("Password must be at least {0} characters.").format(MIN_PASSWORD_LENGTH))
	if len(set(password)) < 3:
		frappe.throw(_("Password is too easy to guess. Use a mix of letters and numbers."))
	if mobile and normalize_mobile(password) == normalize_mobile(mobile):
		frappe.throw(_("Password cannot be your mobile number."))
	if password in ("123456", "1234567", "12345678", "password", "abcdef", "abc123", "111111"):
		frappe.throw(_("Password is too easy to guess. Use a mix of letters and numbers."))


def set_account_password(mobile, password, set_by, must_change=0):
	"""Hash the password into __Auth (as Frappe does for users) and sign the
	number out of every phone, so a reset by the office takes effect at once."""
	from frappe.utils.password import update_password

	validate_new_password(password, mobile)
	update_password(mobile, password, doctype=ACCOUNT_DOCTYPE, fieldname="password")
	frappe.db.set_value(
		ACCOUNT_DOCTYPE,
		mobile,
		{
			"password_set": 1,
			"password_set_on": now_datetime(),
			"password_set_by": set_by,
			"must_change_password": cint(must_change),
		},
	)


def revoke_sessions(mobile, keep=None):
	filters = {"mobile": mobile, "revoked": 0}
	if keep:
		filters["name"] = ["!=", keep]
	names = frappe.get_all("Parent App Session", filters=filters, pluck="name")
	for name in names:
		frappe.db.set_value("Parent App Session", name, "revoked", 1, update_modified=False)
	return len(names)


# ---------------------------------------------------------------------------
# locations
# ---------------------------------------------------------------------------


def valid_coordinates(latitude, longitude):
	"""Both set and in range; 0 is how an empty Student location is stored."""
	from frappe.utils import flt

	lat, lng = flt(latitude), flt(longitude)
	return bool(lat and lng and -90 <= lat <= 90 and -180 <= lng <= 180)


def distance_m(lat1, lng1, lat2, lng2):
	"""Great-circle distance in metres."""
	import math

	from frappe.utils import flt

	lat1, lng1, lat2, lng2 = (math.radians(flt(v)) for v in (lat1, lng1, lat2, lng2))
	a = math.sin((lat2 - lat1) / 2) ** 2 + math.cos(lat1) * math.cos(lat2) * math.sin((lng2 - lng1) / 2) ** 2
	return round(6371000 * 2 * math.asin(math.sqrt(a)))


def tuition_location():
	settings = frappe.get_cached_doc("BB Academy Settings")
	lat, lng = settings.get("tuition_latitude"), settings.get("tuition_longitude")
	return (float(lat), float(lng)) if valid_coordinates(lat, lng) else None
