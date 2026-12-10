# Copyright (c) 2026, Maha Raja  and contributors
# For license information, please see license.txt

"""Screen: Performance (daily classwork: Study, Class, Home Work).

    GET performance.get_performance?student=&month=2026-11

Tests and Behaviour have their own screens; this one shows the day-to-day
work. One card per category (how many days went well) and a day-by-day feed
with what was covered.
"""

import frappe
from frappe.utils import cint

from bb_tution_management.bb_academy.performance_config import LOW_RESULTS, SKIP_RESULT
from bb_tution_management.bb_academy.student_profile import _get_performance
from bb_tution_management.bb_academy.syllabus import lesson_titles, syllabus_lessons, syllabus_of, syllabus_text
from bb_tution_management.mobile_api.utils import (
	child_card,
	get_child,
	month_range,
	parent_api,
	pct,
	recent_months,
)

CATEGORIES = ["Study", "Class", "H.W"]
LABELS = {"Study": "Study", "Class": "Class", "H.W": "Home Work"}
GOOD_RESULTS = {"Excellent", "Completed", "Attended", "Done"}


def result_style(result):
	if result in LOW_RESULTS:
		return "danger"
	if result == SKIP_RESULT:
		return "muted"
	if result in ("Excellent", "Full Mark", "Good"):
		return "success"
	return "info"


@frappe.whitelist(allow_guest=True, methods=["GET"])
@parent_api
def get_performance(student, month=None):
	child = get_child(student)
	from_date, to_date = month_range(month)

	summary = _get_performance(child.name, from_date, to_date)
	cards = []
	for cat in summary["categories"]:
		if cat["name"] not in CATEGORIES:
			continue
		skipped = next((r["count"] for r in cat["results"] if r["result"] == SKIP_RESULT), 0)
		counted = cat["entries"] - skipped
		cards.append(
			{
				"category": cat["name"],
				"label": LABELS[cat["name"]],
				"entries": counted,
				"concerns": cat["concerns"],
				"score": pct(counted - cat["concerns"], counted),
				"results": [
					{**r, "style": result_style(r["result"])}
					for r in cat["results"]
					if r["count"] and r["result"] != SKIP_RESULT
				],
			}
		)

	rows = frappe.db.sql(
		"""
		SELECT name, date, category, result, subject, remarks
		FROM `tabStudent Performance Tracker`
		WHERE student = %(student)s AND category IN %(categories)s
			AND date BETWEEN %(from_date)s AND %(to_date)s
			AND IFNULL(result, '') NOT IN ('', %(skip)s)
		ORDER BY date DESC, FIELD(category, 'Study', 'Class', 'H.W')
		""",
		{
			"student": child.name,
			"categories": tuple(CATEGORIES),
			"from_date": from_date,
			"to_date": to_date,
			"skip": SKIP_RESULT,
		},
		as_dict=True,
	)
	syllabus = syllabus_of("Student Performance Tracker", [r.name for r in rows])
	titles = lesson_titles([n for blocks in syllabus.values() for n in syllabus_lessons(blocks)])

	feed = {}
	for row in rows:
		blocks = syllabus.get(row.name, [])
		feed.setdefault(str(row.date), []).append(
			{
				"category": row.category,
				"label": LABELS[row.category],
				"result": row.result,
				"style": result_style(row.result),
				"is_concern": row.result in LOW_RESULTS,
				"covered": syllabus_text(blocks, titles) or row.subject or "",
				"remarks": row.remarks or "",
			}
		)

	total = sum(c["entries"] for c in cards)
	concerns = sum(c["concerns"] for c in cards)
	return {
		"student": child_card(child),
		"month": from_date.strftime("%Y-%m"),
		"months": recent_months(12),
		"overall_score": pct(total - concerns, total),
		"cards": cards,
		"days": [{"date": d, "entries": e} for d, e in feed.items()],
	}
