# Copyright (c) 2026, Maha Raja  and contributors
# For license information, please see license.txt

"""Parent App Activity: how often each parent opens the parent app, so the
office can call the families who have stopped checking on their child.

Two views:
  Parent   one row per parent number (signed-up accounts, plus any number
           that has opened the app)
  Student  one row per on-roll student: the app use of every number on that
           student, so families who never installed the app show up too

Opens come from Parent App Open Log (mobile_api.activity.record_open).
"""

import frappe
from frappe import _
from frappe.utils import add_days, cint, date_diff, getdate, now_datetime, today

from bb_tution_management.mobile_api.activity import AWAY_REMINDER_DAYS
from bb_tution_management.mobile_api.utils import (
	ACCOUNT_DOCTYPE,
	MOBILE_FIELDS,
	VISIBLE_STATUSES,
	normalize_mobile,
	parent_name_for,
	relation_of,
	student_batch,
)

DAILY = "Daily"
ACTIVE = "Active"
INACTIVE = f"Inactive ({AWAY_REMINDER_DAYS}+ days)"
NEVER = "Never Opened"

# Opened on at least this share of the days in the period -> Daily.
DAILY_SHARE = 0.8


def execute(filters=None):
	filters = frappe._dict(filters or {})
	if not (filters.from_date and filters.to_date):
		frappe.throw(_("From Date and To Date are required."))
	if getdate(filters.from_date) > getdate(filters.to_date):
		frappe.throw(_("From Date must be on or before To Date."))

	stats = _open_stats(filters)
	students = _students()
	if (filters.view or "Parent") == "Student":
		rows = _student_rows(filters, students, stats)
	else:
		rows = _parent_rows(filters, students, stats)

	if filters.status:
		rows = [r for r in rows if r["status"] == filters.status]

	# Worst first: never opened, then the longest away.
	rows.sort(key=lambda r: (r["days_since"] is None, r["days_since"] or 0), reverse=True)
	return _columns(filters), rows, None, _chart(filters), _summary(rows)


# ---------------------------------------------------------------------------
# data
# ---------------------------------------------------------------------------


def _open_stats(filters):
	"""mobile -> {last_open, opens, days:set, reminders} (period counts, all-time last open)."""
	stats = {}

	def entry(mobile):
		return stats.setdefault(mobile, frappe._dict(last_open=None, opens=0, days=set(), reminders=0))

	for row in frappe.db.sql(
		"""SELECT mobile, MAX(opened_at) AS last_open FROM `tabParent App Open Log` GROUP BY mobile""",
		as_dict=True,
	):
		entry(row.mobile).last_open = row.last_open

	for row in frappe.db.sql(
		"""
		SELECT mobile, DATE(opened_at) AS day, COUNT(*) AS opens, SUM(reminder_shown) AS reminders
		FROM `tabParent App Open Log`
		WHERE opened_at >= %(from_date)s AND opened_at < %(to_next)s
		GROUP BY mobile, DATE(opened_at)
		""",
		{"from_date": filters.from_date, "to_next": add_days(filters.to_date, 1)},
		as_dict=True,
	):
		e = entry(row.mobile)
		e.opens += cint(row.opens)
		e.reminders += cint(row.reminders)
		e.days.add(row.day)
	return stats


def _students():
	cols = ", ".join(f"`{c}`" for c, _r in MOBILE_FIELDS)
	rows = frappe.db.sql(
		f"""
		SELECT name, student_name, standard, current_batch, attendance_batch, attendance_batch_set,
			father_name, mother_name, guardian_name, relation_with_guardian, {cols}
		FROM `tabStudent`
		WHERE status IN %(statuses)s
		ORDER BY standard, student_name
		""",
		{"statuses": VISIBLE_STATUSES},
		as_dict=True,
	)
	for s in rows:
		s.batch = student_batch(s)
		s.mobiles = {m for m in (normalize_mobile(s.get(c)) for c, _r in MOBILE_FIELDS) if m}
	return rows


def _matches(student, filters):
	if filters.standard and student.standard != filters.standard:
		return False
	if filters.batch and student.batch != filters.batch:
		return False
	if filters.student and student.name != filters.student:
		return False
	return True


def _period_days(filters):
	return date_diff(filters.to_date, filters.from_date) + 1


def _measure(filters, mobiles, stats):
	"""App use of one or more numbers (a family) over the period."""
	entries = [stats[m] for m in mobiles if m in stats]
	last = max((e.last_open for e in entries if e.last_open), default=None)
	days = set().union(*(e.days for e in entries)) if entries else set()
	since = date_diff(now_datetime(), last) if last else None

	if last is None:
		status = NEVER
	elif since >= AWAY_REMINDER_DAYS:
		status = INACTIVE
	elif len(days) >= DAILY_SHARE * _period_days(filters):
		status = DAILY
	else:
		status = ACTIVE

	return {
		"last_open": last,
		"days_since": since,
		"active_days": len(days),
		"opens": sum(e.opens for e in entries),
		"reminders": sum(e.reminders for e in entries),
		"status": status,
	}


def _parent_rows(filters, students, stats):
	by_mobile = {}
	for s in students:
		for m in s.mobiles:
			by_mobile.setdefault(m, []).append(s)

	accounts = {
		a.name: a
		for a in frappe.get_all(ACCOUNT_DOCTYPE, fields=["name", "parent_name", "enabled"])
	}
	mobiles = set(stats) | {normalize_mobile(m) for m in accounts}
	mobiles.discard("")
	signed_in = set(
		frappe.get_all(
			"Parent App Session",
			filters={"revoked": 0, "expires_on": [">", now_datetime()]},
			pluck="mobile",
			distinct=True,
		)
	)
	wanted_mobile = normalize_mobile(filters.mobile) if filters.mobile else None

	rows = []
	for mobile in mobiles:
		if wanted_mobile and mobile != wanted_mobile:
			continue
		kids = by_mobile.get(mobile, [])
		if (filters.standard or filters.batch or filters.student) and not any(_matches(k, filters) for k in kids):
			continue
		account = accounts.get(mobile)
		first = kids[0] if kids else frappe._dict()
		relation = relation_of(first, mobile) if kids else None
		rows.append(
			{
				"mobile": mobile,
				"parent_name": (account and account.parent_name) or parent_name_for(first, relation) or "",
				"relation": relation,
				"children": ", ".join(f"{k.student_name} ({k.standard or '-'})" for k in kids),
				"signed_in": cint(mobile in signed_in),
				**_measure(filters, [mobile], stats),
			}
		)
	return rows


def _student_rows(filters, students, stats):
	wanted_mobile = normalize_mobile(filters.mobile) if filters.mobile else None
	rows = []
	for s in students:
		if not _matches(s, filters) or (wanted_mobile and wanted_mobile not in s.mobiles):
			continue
		used = sorted(m for m in s.mobiles if stats.get(m) and stats[m].last_open)
		rows.append(
			{
				"student": s.name,
				"student_name": s.student_name,
				"standard": s.standard,
				"batch": s.batch,
				"parent_name": s.father_name or s.mother_name or s.guardian_name or "",
				"mobile": ", ".join(sorted(s.mobiles)),
				"used_by": ", ".join(f"{relation_of(s, m)} ({m})" for m in used),
				**_measure(filters, s.mobiles, stats),
			}
		)
	return rows


# ---------------------------------------------------------------------------
# output
# ---------------------------------------------------------------------------


def _columns(filters):
	measure = [
		{"fieldname": "status", "label": _("Status"), "fieldtype": "Data", "width": 150},
		{"fieldname": "last_open", "label": _("Last Opened"), "fieldtype": "Datetime", "width": 160},
		{"fieldname": "days_since", "label": _("Days Since"), "fieldtype": "Int", "width": 95},
		{"fieldname": "active_days", "label": _("Days Opened"), "fieldtype": "Int", "width": 105},
		{"fieldname": "opens", "label": _("Opens"), "fieldtype": "Int", "width": 80},
		{"fieldname": "reminders", "label": _("Away Popups"), "fieldtype": "Int", "width": 105},
	]
	if (filters.view or "Parent") == "Student":
		return [
			{"fieldname": "student", "label": _("Student"), "fieldtype": "Link", "options": "Student", "width": 120},
			{"fieldname": "student_name", "label": _("Student Name"), "fieldtype": "Data", "width": 170},
			{"fieldname": "standard", "label": _("Standard"), "fieldtype": "Link", "options": "Standard", "width": 90},
			{"fieldname": "batch", "label": _("Batch"), "fieldtype": "Link", "options": "Batch", "width": 100},
			{"fieldname": "parent_name", "label": _("Parent"), "fieldtype": "Data", "width": 140},
			*measure,
			{"fieldname": "used_by", "label": _("Opened By"), "fieldtype": "Data", "width": 200},
			{"fieldname": "mobile", "label": _("Numbers"), "fieldtype": "Data", "width": 200},
		]
	return [
		{"fieldname": "mobile", "label": _("Mobile"), "fieldtype": "Data", "width": 115},
		{"fieldname": "parent_name", "label": _("Parent"), "fieldtype": "Data", "width": 150},
		{"fieldname": "relation", "label": _("Relation"), "fieldtype": "Data", "width": 85},
		*measure,
		{"fieldname": "signed_in", "label": _("Signed In"), "fieldtype": "Check", "width": 85},
		{"fieldname": "children", "label": _("Children"), "fieldtype": "Data", "width": 260},
	]


def _chart(filters):
	"""Parents who opened the app, day by day."""
	counts = {
		getdate(r.day): cint(r.parents)
		for r in frappe.db.sql(
			"""
			SELECT DATE(opened_at) AS day, COUNT(DISTINCT mobile) AS parents
			FROM `tabParent App Open Log`
			WHERE opened_at >= %(from_date)s AND opened_at < %(to_next)s
			GROUP BY DATE(opened_at)
			""",
			{"from_date": filters.from_date, "to_next": add_days(filters.to_date, 1)},
			as_dict=True,
		)
	}
	# A long period charts its last 92 days.
	days = min(_period_days(filters), 92)
	start = getdate(add_days(filters.to_date, 1 - days))
	labels, values = [], []
	for i in range(days):
		d = getdate(add_days(start, i))
		labels.append(d.strftime("%d %b"))
		values.append(counts.get(d, 0))
	return {
		"data": {"labels": labels, "datasets": [{"name": _("Parents opened the app"), "values": values}]},
		"type": "bar",
		"colors": ["#2f54c8"],
	}


def _summary(rows):
	def count(status):
		return sum(1 for r in rows if r["status"] == status)

	return [
		{"label": _("Total"), "value": len(rows), "indicator": "Blue", "datatype": "Int"},
		{"label": _("Daily"), "value": count(DAILY), "indicator": "Green", "datatype": "Int"},
		{"label": _("Active"), "value": count(ACTIVE), "indicator": "Green", "datatype": "Int"},
		{"label": _(INACTIVE), "value": count(INACTIVE), "indicator": "Red", "datatype": "Int"},
		{"label": _("Never Opened"), "value": count(NEVER), "indicator": "Orange", "datatype": "Int"},
	]
