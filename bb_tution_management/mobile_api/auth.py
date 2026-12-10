# Copyright (c) 2026, Maha Raja  and contributors
# For license information, please see license.txt

"""Screen: Splash + Login + Change Password.

    GET  auth.get_app_config        splash: login mode, force-update, maintenance
    POST auth.login                 mobile + password -> session token + children
    POST auth.change_password       signed in: current + new password
    POST auth.logout                ends this phone's session

    POST auth.send_otp / auth.verify_otp   OTP sign-in, off for now
                                           (parent_app.otp_enabled = 1 turns it on)

Passwords: the office creates a Parent App Account per mobile number and sets
or generates the password in the desk (Parent App Account > Password). The
parent can change it from the app at any time. It is hashed into __Auth like a
Frappe user's password. A forgotten password is reset by the office, which
also signs that number out of every phone.

OTP (later): the code goes out on WhatsApp through the Cloud API directly, not
as a WhatsApp Message record, so it never sits in a table staff can read. It
lives only in Redis, hashed, for OTP_TTL seconds.

Site config (all optional) -- `bench --site <site> set-config -p parent_app '{...}'`:

    {
      "otp_enabled": 0,                   1 = OTP sign-in instead of passwords
      "otp_template": "parent_app_otp",   WhatsApp *Authentication* template
      "otp_language": "en",
      "min_version": "1.0.0",             older apps are told to update
      "latest_version": "1.0.0",
      "maintenance": 0,
      "support_mobile": "9xxxxxxxxx",
      "demo_mobile": "9000000000",        Play Store reviewer, OTP mode only
      "demo_otp": "246810"                (password mode: give Google a normal account)
    }
"""

import hmac
import json
import secrets

import frappe
import requests
from frappe import _
from frappe.utils import add_to_date, cint, now_datetime

from bb_tution_management.mobile_api.utils import (
	API_VERSION,
	SESSION_DAYS,
	ACCOUNT_DOCTYPE,
	child_card,
	get_session,
	hash_token,
	mask_mobile,
	new_token,
	normalize_mobile,
	parent_api,
	otp_login_enabled,
	parent_name_for,
	revoke_sessions,
	set_account_password,
	students_for_mobile,
	validate_new_password,
)

OTP_LENGTH = 6
OTP_TTL = 300  # seconds a code stays valid
MAX_VERIFY_ATTEMPTS = 5
RESEND_AFTER = 30  # seconds before the app may ask for another code

# (limit, window seconds) -- per number, and per IP so one phone cannot walk
# through the parent list.
SEND_LIMITS_PER_MOBILE = [(3, 600), (10, 86400)]
SEND_LIMITS_PER_IP = [(20, 3600)]

# Password sign-in: wrong passwords per number before a 15 minute lock, and
# attempts of any kind per IP.
MAX_PASSWORD_FAILURES = 5
PASSWORD_LOCK_SECONDS = 900
LOGIN_LIMITS_PER_IP = [(30, 3600)]


def app_settings():
	defaults = {
		"otp_template": "parent_app_otp",
		"otp_language": "en",
		"min_version": "1.0.0",
		"latest_version": "1.0.0",
		"maintenance": 0,
		"support_mobile": "",
		"demo_mobile": "",
		"demo_otp": "",
	}
	defaults.update(frappe.conf.get("parent_app") or {})
	return frappe._dict(defaults)


# ---------------------------------------------------------------------------
# splash
# ---------------------------------------------------------------------------


@frappe.whitelist(allow_guest=True, methods=["GET"])
def get_app_config():
	"""Called before anything else. The app compares its own version with
	min_version and blocks with an Update screen if it is older."""
	settings = app_settings()
	return {
		"api_version": API_VERSION,
		"min_version": settings.min_version,
		"latest_version": settings.latest_version,
		"maintenance": cint(settings.maintenance),
		"support_mobile": settings.support_mobile,
		"academy_name": "BB Academy",
		"login_mode": "otp" if otp_login_enabled() else "password",
		"forgot_password": _("Forgot your password? Call the academy office and they will reset it."),
		"otp_length": OTP_LENGTH,
		"resend_after": RESEND_AFTER,
	}


# ---------------------------------------------------------------------------
# rate limiting
# ---------------------------------------------------------------------------


def _hit(key, limits):
	"""Count one attempt against every (limit, window); throw if any is full."""
	for limit, window in limits:
		bucket = frappe.cache.make_key(f"parent_app:rl:{key}:{window}")
		count = frappe.cache.incr(bucket)
		if count == 1:
			frappe.cache.expire(bucket, window)
		if count > limit:
			frappe.throw(_("Too many attempts. Please try again later."), frappe.RateLimitExceededError)


def _require_otp_mode():
	if not otp_login_enabled():
		frappe.throw(_("Sign in with your mobile number and password."))


def _failures_key(mobile):
	return frappe.cache.make_key(f"parent_app:pwfail:{mobile}")


# ---------------------------------------------------------------------------
# password sign-in
# ---------------------------------------------------------------------------


@frappe.whitelist(allow_guest=True, methods=["POST"])
def login(
	mobile,
	password,
	device_id=None,
	device_name=None,
	platform=None,
	app_version=None,
	push_token=None,
):
	from frappe.utils.password import check_password

	mobile = normalize_mobile(mobile)
	if not mobile:
		frappe.throw(_("Enter a valid 10 digit mobile number."))
	if cint(app_settings().maintenance):
		frappe.throw(_("The app is under maintenance. Please try again shortly."))

	_hit(f"login-ip:{frappe.local.request_ip}", LOGIN_LIMITS_PER_IP)

	failures_key = _failures_key(mobile)
	if cint(frappe.cache.get(failures_key)) >= MAX_PASSWORD_FAILURES:
		frappe.throw(
			_("Too many wrong passwords. Try again in 15 minutes or call the academy."),
			frappe.RateLimitExceededError,
		)

	# One message for every failure, so the screen does not reveal which
	# numbers have accounts.
	wrong = _("Mobile number or password is incorrect.")
	account = frappe.db.get_value(
		ACCOUNT_DOCTYPE, mobile, ["enabled", "password_set", "must_change_password"], as_dict=True
	)
	try:
		if not account or not cint(account.password_set):
			raise frappe.AuthenticationError
		check_password(mobile, password or "", doctype=ACCOUNT_DOCTYPE, fieldname="password",
			delete_tracker_cache=False)
	except frappe.AuthenticationError:
		count = frappe.cache.incr(failures_key)
		if count == 1:
			frappe.cache.expire(failures_key, PASSWORD_LOCK_SECONDS)
		frappe.throw(wrong, frappe.AuthenticationError)

	frappe.cache.delete(failures_key)

	if not cint(account.enabled):
		frappe.throw(_("This account is disabled. Please contact the academy."), frappe.AuthenticationError)

	kids = students_for_mobile(mobile)
	if not kids:
		frappe.throw(
			_("No students are linked to this number any more. Please contact the academy."),
			frappe.AuthenticationError,
		)

	frappe.db.set_value(ACCOUNT_DOCTYPE, mobile, "last_login", now_datetime(), update_modified=False)
	return _start_session(
		mobile,
		kids,
		device_id=device_id,
		device_name=device_name,
		platform=platform,
		app_version=app_version,
		push_token=push_token,
		must_change_password=account.must_change_password,
	)


@frappe.whitelist(allow_guest=True, methods=["POST"])
@parent_api
def change_password(current_password, new_password):
	"""Any time, from Settings. Other phones on this number are signed out;
	this one stays signed in."""
	from frappe.utils.password import check_password

	session = get_session()
	_hit(f"chpw:{session.mobile}", [(10, 3600)])
	try:
		check_password(session.mobile, current_password or "", doctype=ACCOUNT_DOCTYPE,
			fieldname="password", delete_tracker_cache=False)
	except frappe.AuthenticationError:
		frappe.throw(_("Current password is incorrect."))

	if current_password == new_password:
		frappe.throw(_("New password must be different from the current one."))
	validate_new_password(new_password, session.mobile)

	set_account_password(session.mobile, new_password, "Parent", must_change=0)
	signed_out = revoke_sessions(session.mobile, keep=session.name)
	frappe.db.commit()
	return {"ok": True, "other_devices_signed_out": signed_out}


def _otp_key(mobile):
	return f"parent_app:otp:{mobile}"


# ---------------------------------------------------------------------------
# send / verify
# ---------------------------------------------------------------------------


@frappe.whitelist(allow_guest=True, methods=["POST"])
def send_otp(mobile):
	_require_otp_mode()
	mobile = normalize_mobile(mobile)
	if not mobile:
		frappe.throw(_("Enter a valid 10 digit mobile number."))

	settings = app_settings()
	if cint(settings.maintenance):
		frappe.throw(_("The app is under maintenance. Please try again shortly."))

	_hit(f"ip:{frappe.local.request_ip}", SEND_LIMITS_PER_IP)

	if not students_for_mobile(mobile):
		frappe.throw(
			_("This number is not registered with BB Academy. Please contact the office to update it.")
		)

	existing = frappe.cache.get_value(_otp_key(mobile))
	if existing and (now_datetime().timestamp() - existing["sent_at"]) < RESEND_AFTER:
		frappe.throw(_("Please wait a few seconds before asking for a new code."))

	_hit(f"mobile:{mobile}", SEND_LIMITS_PER_MOBILE)

	is_demo = settings.demo_mobile and normalize_mobile(settings.demo_mobile) == mobile
	otp = str(settings.demo_otp) if is_demo else "".join(
		str(secrets.randbelow(10)) for _i in range(OTP_LENGTH)
	)

	frappe.cache.set_value(
		_otp_key(mobile),
		{"hash": hash_token(otp), "attempts": 0, "sent_at": now_datetime().timestamp()},
		expires_in_sec=OTP_TTL,
	)

	if not is_demo:
		_send_whatsapp_otp(mobile, otp, settings)

	return {
		"sent_to": mask_mobile(mobile),
		"channel": "whatsapp",
		"expires_in": OTP_TTL,
		"resend_after": RESEND_AFTER,
	}


def _send_whatsapp_otp(mobile, otp, settings):
	"""Authentication-category template: the code fills the body {{1}} and the
	Copy Code button, which Meta requires for that category."""
	from bb_tution_management.bb_academy.missing_details import get_whatsapp_account

	account = frappe.get_doc("WhatsApp Account", get_whatsapp_account())

	template_name, language = settings.otp_template, settings.otp_language
	template = frappe.db.get_value(
		"WhatsApp Templates",
		{"template_name": settings.otp_template},
		["actual_name", "language_code"],
		as_dict=True,
	)
	if template:
		template_name = template.actual_name or template_name
		language = template.language_code or language

	payload = {
		"messaging_product": "whatsapp",
		"to": f"91{mobile}",
		"type": "template",
		"template": {
			"name": template_name,
			"language": {"code": language},
			"components": [
				{"type": "body", "parameters": [{"type": "text", "text": otp}]},
				{
					"type": "button",
					"sub_type": "url",
					"index": "0",
					"parameters": [{"type": "text", "text": otp}],
				},
			],
		},
	}

	response = None
	try:
		response = requests.post(
			f"{account.url}/{account.version}/{account.phone_id}/messages",
			headers={
				"Authorization": f"Bearer {account.get_password('token')}",
				"Content-Type": "application/json",
			},
			data=json.dumps(payload),
			timeout=15,
		)
		response.raise_for_status()
	except Exception:
		frappe.cache.delete_value(_otp_key(mobile))
		# Logged without the payload: it carries the code.
		frappe.log_error(
			f"OTP to {mask_mobile(mobile)} failed: "
			f"{(response.text if response is not None else '')[:500]}",
			"Parent App OTP",
		)
		frappe.throw(_("Could not send the code on WhatsApp. Please try again."))


@frappe.whitelist(allow_guest=True, methods=["POST"])
def verify_otp(
	mobile,
	otp,
	device_id=None,
	device_name=None,
	platform=None,
	app_version=None,
	push_token=None,
):
	_require_otp_mode()
	mobile = normalize_mobile(mobile)
	key = _otp_key(mobile)
	state = frappe.cache.get_value(key) if mobile else None

	if not state:
		frappe.throw(_("The code has expired. Please ask for a new one."), frappe.AuthenticationError)

	if not hmac.compare_digest(state["hash"], hash_token(str(otp or "").strip())):
		state["attempts"] += 1
		if state["attempts"] >= MAX_VERIFY_ATTEMPTS:
			frappe.cache.delete_value(key)
			frappe.throw(_("Too many wrong codes. Please ask for a new one."), frappe.AuthenticationError)
		frappe.cache.set_value(key, state, expires_in_sec=OTP_TTL)
		frappe.throw(
			_("Wrong code. {0} attempts left.").format(MAX_VERIFY_ATTEMPTS - state["attempts"]),
			frappe.AuthenticationError,
		)

	frappe.cache.delete_value(key)

	kids = students_for_mobile(mobile)
	if not kids:
		frappe.throw(_("No students are linked to this number any more."), frappe.AuthenticationError)

	return _start_session(
		mobile,
		kids,
		device_id=device_id,
		device_name=device_name,
		platform=platform,
		app_version=app_version,
		push_token=push_token,
	)


def _start_session(
	mobile,
	kids,
	device_id=None,
	device_name=None,
	platform=None,
	app_version=None,
	push_token=None,
	must_change_password=0,
):
	"""Issue a token for this phone and return the Login response."""
	# One session per device: signing in again on the same phone replaces it.
	if device_id:
		for old in frappe.get_all(
			"Parent App Session", {"mobile": mobile, "device_id": device_id, "revoked": 0}, pluck="name"
		):
			frappe.db.set_value("Parent App Session", old, "revoked", 1, update_modified=False)

	token = new_token()
	now = now_datetime()
	frappe.get_doc(
		{
			"doctype": "Parent App Session",
			"mobile": mobile,
			"token_hash": hash_token(token),
			"expires_on": add_to_date(now, days=SESSION_DAYS),
			"last_active": now,
			"device_id": (device_id or "")[:140],
			"device_name": (device_name or "")[:140],
			"platform": (platform or "")[:40],
			"app_version": (app_version or "")[:40],
			"push_token": push_token,
		}
	).insert(ignore_permissions=True)
	frappe.db.commit()

	first = kids[0]
	return {
		"token": token,
		"token_header": "X-Parent-Token",
		"expires_in_days": SESSION_DAYS,
		"parent": {
			"mobile": mask_mobile(mobile),
			"name": (parent_name_for(first, first.relation) or "").strip() or None,
			"relation": first.relation,
		},
		"must_change_password": cint(must_change_password),
		"children": [child_card(k) for k in kids],
	}


@frappe.whitelist(allow_guest=True, methods=["POST"])
@parent_api
def logout():
	session = get_session()
	frappe.db.set_value("Parent App Session", session.name, "revoked", 1, update_modified=False)
	frappe.db.commit()
	return {"ok": True}
