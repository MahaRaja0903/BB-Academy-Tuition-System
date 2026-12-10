import frappe

from bb_tution_management.mobile_api.auth import app_settings

# Public privacy policy for the BB Academy Parent app. This is the URL given to
# Google Play and the App Store, and the app's Settings > Privacy policy link.
# Open it with ?embed=1 inside the app to drop the brand header (the app shows
# its own app bar).

no_cache = 1
sitemap = 1

EFFECTIVE_DATE = "7 December 2026"


def get_context(context):
	context.no_cache = 1
	context.title = "Privacy Policy · BB Academy Parent"
	context.app_name = frappe.db.get_single_value("Website Settings", "app_name") or "BB Academy"
	context.effective_date = EFFECTIVE_DATE
	context.embed = frappe.form_dict.get("embed") in ("1", "true", "yes")

	mobile = (app_settings().support_mobile or "").strip()
	context.support_mobile = mobile
	context.support_tel = "".join(ch for ch in mobile if ch.isdigit() or ch == "+")

	contact = frappe.get_cached_doc("Contact Us Settings")
	context.support_email = contact.get("email_id") or ""
	context.address = ", ".join(
		p for p in (contact.get("address_line1"), contact.get("address_line2"), contact.get("city")) if p
	)
	return context
