import frappe

from bb_tution_management.mobile_api.auth import app_settings

# Public "Delete your account" page for the BB Academy Parent app. This is the
# account deletion URL given to Google Play (Data safety > Delete account URL).
# Guests can open it; the form posts to
# bb_tution_management.mobile_api.account_deletion.submit_request.

no_cache = 1
sitemap = 1

# Must match the Play Store listing exactly.
APP_NAME = "BB Academy Parent"
DEVELOPER_NAME = "BB Academy"


def get_context(context):
	context.no_cache = 1
	context.title = f"Delete your account · {APP_NAME}"
	context.app_name = APP_NAME
	context.developer_name = DEVELOPER_NAME

	mobile = (app_settings().support_mobile or "").strip()
	context.support_mobile = mobile
	context.support_tel = "".join(ch for ch in mobile if ch.isdigit() or ch == "+")
	return context
