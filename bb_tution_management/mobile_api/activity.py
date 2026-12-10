# Copyright (c) 2026, Maha Raja  and contributors
# For license information, please see license.txt

"""App opens: how often each parent actually looks at the app.

    POST activity.record_open      the app calls this on launch and on every
                                   return to the foreground

Each call writes one Parent App Open Log row (the Parent App Activity report
reads them) and tells the app whether to show the "you have not checked on
your child for a week" popup on Home.

A phone that flips between apps would log dozens of opens an hour, so a call
within DEDUPE_MINUTES of the last logged open on the same session is not a new
open: nothing is written and no popup is asked for.
"""

import frappe
from frappe.utils import add_to_date, cint, date_diff, get_datetime, now_datetime

from bb_tution_management.mobile_api.utils import (
	children,
	get_session,
	parent_api,
	parent_name_for,
)

LOG_DOCTYPE = "Parent App Open Log"

# Away this many days or more -> the app shows the reminder popup.
AWAY_REMINDER_DAYS = 7

# Opens on the same session closer together than this count as one.
DEDUPE_MINUTES = 10


def last_open(mobile):
	"""When this number last opened the app (any phone), or None."""
	return frappe.db.get_value(LOG_DOCTYPE, {"mobile": mobile}, "opened_at", order_by="opened_at desc")


@frappe.whitelist(allow_guest=True, methods=["POST"])
@parent_api
def record_open(platform=None, app_version=None, device_name=None):
	session = get_session()
	now = now_datetime()

	recent = frappe.db.exists(
		LOG_DOCTYPE,
		{"session": session.name, "opened_at": [">", add_to_date(now, minutes=-DEDUPE_MINUTES)]},
	)
	if recent:
		return {"recorded": False, "days_away": 0, "show_reminder": False, "reminder_days": AWAY_REMINDER_DAYS}

	previous = last_open(session.mobile)
	# Calendar days, so Monday evening -> next Monday morning is 7, not 6.
	days_away = date_diff(now, get_datetime(previous)) if previous else None
	show = days_away is not None and days_away >= AWAY_REMINDER_DAYS

	kids = children()
	first = kids[0] if kids else frappe._dict()
	frappe.get_doc(
		{
			"doctype": LOG_DOCTYPE,
			"mobile": session.mobile,
			"parent_name": (parent_name_for(first, first.get("relation")) or "").strip()[:140] or None,
			"opened_at": now,
			"days_away": days_away,
			"reminder_shown": cint(show),
			"session": session.name,
			"platform": (platform or "")[:40],
			"app_version": (app_version or "")[:40],
			"device_name": (device_name or "")[:140],
		}
	).insert(ignore_permissions=True)
	frappe.db.commit()

	return {
		"recorded": True,
		"days_away": days_away,
		"last_opened": previous,
		"show_reminder": show,
		"reminder_days": AWAY_REMINDER_DAYS,
	}
