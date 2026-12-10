# Copyright (c) 2026, Maha Raja  and contributors
# For license information, please see license.txt

"""Screen: Tests (marks list, subject-wise averages, one test's detail).

    GET class_tests.get_tests?student=&month=2026-11
    GET class_tests.get_test?student=&test_id=

(Named class_tests, not tests, so Frappe's test runner never picks it up.)
"""

import frappe
from frappe import _
from frappe.utils import flt

from bb_tution_management.bb_academy.performance_config import SKIP_RESULT
from bb_tution_management.bb_academy.student_profile import _get_test_breakdown
from bb_tution_management.bb_academy.syllabus import lesson_titles, syllabus_lessons, syllabus_of, syllabus_text
from bb_tution_management.mobile_api.utils import (
	child_card,
	get_child,
	month_range,
	parent_api,
	pct,
	recent_months,
)

RESULT_STYLE = {"Full Mark": "success", "Pass Mark": "info", "Fail": "danger"}


def _rows(student, from_date=None, to_date=None, name=None):
	conditions = ["p.student = %(student)s", "p.category = 'Test'", "IFNULL(p.result, '') != ''"]
	params = {"student": student}
	if name:
		conditions.append("p.name = %(name)s")
		params["name"] = name
	else:
		conditions.append("p.date BETWEEN %(from_date)s AND %(to_date)s")
		params.update(from_date=from_date, to_date=to_date)

	return frappe.db.sql(
		f"""
		SELECT p.name, p.date, p.result, p.subject, p.marks_obtained, p.total_marks,
			p.pass_marks, p.total_questions, p.remarks
		FROM `tabStudent Performance Tracker` p
		WHERE {" AND ".join(conditions)}
		ORDER BY p.date DESC, p.creation DESC
		""",
		params,
		as_dict=True,
	)


def _shape(rows):
	syllabus = syllabus_of("Student Performance Tracker", [r.name for r in rows])
	titles = lesson_titles([n for blocks in syllabus.values() for n in syllabus_lessons(blocks)])
	out = []
	for row in rows:
		blocks = syllabus.get(row.name, [])
		skipped = row.result == SKIP_RESULT
		has_marks = bool(row.total_marks) and not skipped
		out.append(
			{
				"test_id": row.name,
				"date": row.date,
				"subjects": [b["subject"] for b in blocks if b["subject"]] or ([row.subject] if row.subject else []),
				"covered": syllabus_text(blocks, titles),
				"result": "Not taken" if skipped else row.result,
				"style": "muted" if skipped else RESULT_STYLE.get(row.result, "info"),
				"marks_obtained": flt(row.marks_obtained) if has_marks else None,
				"total_marks": flt(row.total_marks) if has_marks else None,
				"pass_marks": flt(row.pass_marks) if has_marks else None,
				"percentage": pct(flt(row.marks_obtained), flt(row.total_marks)) if has_marks else None,
				"remarks": row.remarks or "",
			}
		)
	return out


@frappe.whitelist(allow_guest=True, methods=["GET"])
@parent_api
def get_tests(student, month=None):
	child = get_child(student)
	from_date, to_date = month_range(month)

	tests = _shape(_rows(child.name, from_date, to_date))
	sat = [t for t in tests if t["result"] != "Not taken"]
	with_marks = [t for t in sat if t["total_marks"]]
	breakdown = _get_test_breakdown(child.name, from_date, to_date)

	return {
		"student": child_card(child),
		"month": from_date.strftime("%Y-%m"),
		"months": recent_months(12),
		"summary": {
			"tests_taken": len(sat),
			"not_taken": len(tests) - len(sat),
			"full_marks": sum(1 for t in sat if t["result"] == "Full Mark"),
			"passed": sum(1 for t in sat if t["result"] in ("Full Mark", "Pass Mark")),
			"failed": sum(1 for t in sat if t["result"] == "Fail"),
			"pass_rate": pct(sum(1 for t in sat if t["result"] != "Fail"), len(sat)),
			"average_percentage": pct(
				sum(t["marks_obtained"] for t in with_marks), sum(t["total_marks"] for t in with_marks)
			)
			if with_marks
			else None,
		},
		"by_subject": [
			{
				"subject": s["subject"],
				"tests": s["sat"],
				"passed": s["passed"],
				"failed": s["failed"],
				"average_percentage": s["percentage"],
			}
			for s in breakdown["by_subject"]
		],
		"tests": tests,
	}


@frappe.whitelist(allow_guest=True, methods=["GET"])
@parent_api
def get_test(student, test_id):
	child = get_child(student)
	rows = _rows(child.name, name=test_id)
	if not rows:
		raise frappe.PermissionError(_("Test not found."))
	return {"student": child_card(child), "test": _shape(rows)[0]}
