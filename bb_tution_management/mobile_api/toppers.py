# Copyright (c) 2026, Maha Raja  and contributors
# For license information, please see license.txt

"""Screen: Rank & Toppers (class rank in the child's standard and batch).

    GET toppers.get_rank?student=&period=week&week=2026-12-07
    GET toppers.get_rank?student=&period=month&month=2026-11
    GET toppers.get_topper_photo?student=&topper=&period=&week=&month=

The child is ranked against the other active students of the same standard
and enrolled batch (e.g. 10TH, Batch I) on VLP points for the period, the
academy's own calculation:

    Total points = Study + Test - Discipline mistakes - Critical mistakes

    Study        Excellent 10, Completed 5, Incomplete 0 (per study graded)
    Test         the marks obtained, added in full
    Discipline   -10 per mistake; -1 when every reason on it is a Behaviour
                 Reason ticked "Parents Informed"
    Critical     -100 per mistake

Rules that keep the rank fair:
  * A student is ranked once they have a graded Study or Test in the period.
  * Students who skipped a Test or Study, or studied other portions in place of
    the common one ("In place of ..." rows; school-exam preparation, another
    book), still earn their points and a rank, but cannot be the winner: the
    toppers are the best *eligible* students.
  * Equal points share a rank (1, 2, 2, 4). Ties are listed by more test
    marks, then name.
  * `out_of` counts only ranked students.

Boys and girls are never mixed: a boy is ranked only among the boys of his
group and a girl only among the girls (a student with no gender recorded falls
back to the whole group). Parents see their own child's rank and points
breakdown plus the first-rank student of the same gender (name, photo and
points only -- never other children's marks list). Students are recorded as
"Boys"/"Girls".

period: "week" (default; Monday to Sunday, `week` is any date in it, default
this week) or "month" (`month` picks which, default this month). "year" (the
academic year to date) is still accepted for older app builds.
"""

from collections import defaultdict

import frappe
from frappe import _
from frappe.utils import add_days, cint, flt, getdate, today

from bb_tution_management.mobile_api.utils import (
	child_card,
	get_child,
	month_range,
	parent_api,
	pct,
	recent_months,
)

PERIODS = ("week", "month", "year")
GENDERS = ("Boys", "Girls")

STUDY_POINTS = {"Excellent": 10, "Completed": 5, "Incomplete": 0}
DISCIPLINE_POINTS = 10
DISCIPLINE_INFORMED_POINTS = 1
CRITICAL_POINTS = 100
# rows a teacher saved for what a skipped student did instead (see bb_academy/performance.py)
INSTEAD_PREFIX = "In place of "


def week_range(week=None):
	"""Any date in the week (or nothing, for this week) -> (Monday, Sunday capped at today)."""
	try:
		anchor = getdate(week) if week else getdate(today())
	except Exception:
		frappe.throw(_("Week must be a date like 2026-12-07."))
	monday = add_days(anchor, -anchor.weekday())
	if monday > getdate(today()):
		frappe.throw(_("That week has not started yet."))
	return monday, min(add_days(monday, 6), getdate(today()))


def recent_weeks(count=8):
	"""[{week: Monday ISO, label: "1 Dec - 7 Dec"}] newest first, for week pickers."""
	monday = add_days(getdate(today()), -getdate(today()).weekday())
	out = []
	for i in range(count):
		start = add_days(monday, -7 * i)
		end = add_days(start, 6)
		out.append({"week": str(start), "label": f"{start.day} {start:%b} - {end.day} {end:%b}"})
	return out


def _period_range(child, period, month=None, week=None):
	if period not in PERIODS:
		frappe.throw(_("Period must be week or month."))
	if period == "week":
		return week_range(week)
	if period == "month":
		return month_range(month)

	start = None
	academic_year = frappe.db.get_value("Student", child.name, "academic_year")
	if academic_year:
		start = frappe.db.get_value("Academic Year", academic_year, "start_date")
	if not start:
		frappe.throw(_("The academic year for this student is not set."))
	return getdate(start), getdate(today())


def _group(child):
	"""(standard, batch, gender) the child is ranked in: the enrolled batch, not a
	temporary attendance batch, and only students of the child's own gender."""
	standard, batch, gender = frappe.db.get_value("Student", child.name, ["standard", "current_batch", "gender"])
	return standard, batch, gender if gender in GENDERS else None


def _blank(s):
	return frappe._dict(
		student=s.name,
		student_name=s.student_name,
		gender=s.gender,
		image=s.image,
		study_points=0,
		studies=0,
		excellent=0,
		completed=0,
		incomplete=0,
		test_marks=0.0,
		test_total=0.0,
		tests=0,
		discipline=0,
		discipline_informed=0,
		discipline_points=0,
		critical=0,
		critical_points=0,
		skipped=0,
		other_portions=0,
	)


def class_ranking(standard, batch, gender, from_date, to_date):
	"""Every active student of the group (of `gender`, when given) with their VLP
	points and rank, best first."""
	filters = {"status": "Active", "standard": standard, "current_batch": batch}
	if gender:
		filters["gender"] = gender
	students = frappe.get_all(
		"Student",
		filters=filters,
		fields=["name", "student_name", "gender", "image"],
	)
	by_student = {s.name: _blank(s) for s in students}
	if by_student:
		rows = frappe.db.sql(
			"""
			SELECT name, student, category, result, IFNULL(skipped, 0) AS skipped,
				marks_obtained, total_marks, remarks
			FROM `tabStudent Performance Tracker`
			WHERE student IN %(students)s AND date BETWEEN %(from_date)s AND %(to_date)s
				AND category IN ('Study', 'Test', 'Behaviour')
			""",
			{"students": tuple(by_student), "from_date": from_date, "to_date": to_date},
			as_dict=True,
		)
		behaviour = [r.name for r in rows if r.category == "Behaviour" and r.result == "Discipline"]
		informed = _informed_only(behaviour)
		for r in rows:
			_score(by_student[r.student], r, informed)

	ranked, unranked = [], []
	for r in by_student.values():
		r.points = r.study_points + r.test_marks - r.discipline_points - r.critical_points
		r.points = int(r.points) if float(r.points).is_integer() else round(r.points, 1)
		r.percentage = pct(r.test_marks, r.test_total)
		r.eligible = not (r.skipped or r.other_portions)
		(ranked if r.studies or r.tests else unranked).append(r)

	ranked.sort(key=lambda r: (-r.points, -r.test_marks, (r.student_name or "").lower()))
	_assign_ranks(ranked, "rank")
	for gender in GENDERS:
		_assign_ranks([r for r in ranked if r.gender == gender], "gender_rank")

	return frappe._dict(ranked=ranked, unranked=unranked, by_student=by_student)


def _informed_only(tracker_names):
	"""Discipline rows whose every reason is a Behaviour Reason ticked Parents Informed."""
	if not tracker_names:
		return set()
	reasons = defaultdict(list)
	for parent, flag in frappe.db.sql(
		"""
		SELECT i.parent, IFNULL(b.parents_informed, 0)
		FROM `tabStudent Behaviour Reason Item` i
		LEFT JOIN `tabBehaviour Reason` b ON b.name = i.behaviour_reason
		WHERE i.parent IN %(names)s
		""",
		{"names": tuple(tracker_names)},
	):
		reasons[parent].append(cint(flag))
	return {p for p, flags in reasons.items() if flags and all(flags)}


def _score(acc, r, informed):
	if (r.remarks or "").startswith(INSTEAD_PREFIX):
		acc.other_portions += 1
	if r.category in ("Study", "Test") and (r.skipped or r.result == "Skipped"):
		acc.skipped += 1
		return
	if r.category == "Study" and r.result in STUDY_POINTS:
		acc.studies += 1
		acc.study_points += STUDY_POINTS[r.result]
		acc[r.result.lower()] += 1
	elif r.category == "Test" and r.marks_obtained is not None and flt(r.total_marks) > 0:
		acc.tests += 1
		acc.test_marks += flt(r.marks_obtained)
		acc.test_total += flt(r.total_marks)
	elif r.category == "Behaviour" and r.result == "Discipline":
		acc.discipline += 1
		if r.name in informed:
			acc.discipline_informed += 1
			acc.discipline_points += DISCIPLINE_INFORMED_POINTS
		else:
			acc.discipline_points += DISCIPLINE_POINTS
	elif r.category == "Behaviour" and r.result == "Critical":
		acc.critical += 1
		acc.critical_points += CRITICAL_POINTS


def _assign_ranks(rows, field):
	"""Competition ranking: equal points share a rank (1, 2, 2, 4)."""
	for i, r in enumerate(rows):
		r[field] = rows[i - 1][field] if i and r.points == rows[i - 1].points else i + 1


def breakdown(r):
	"""How a student's total was reached, for the "how points are counted" card."""
	return {
		"study_points": r.study_points,
		"excellent": r.excellent,
		"completed": r.completed,
		"incomplete": r.incomplete,
		"test_marks": int(r.test_marks) if float(r.test_marks).is_integer() else r.test_marks,
		"tests": r.tests,
		"discipline": r.discipline,
		"discipline_parents_informed": r.discipline_informed,
		"discipline_points": -r.discipline_points,
		"critical": r.critical,
		"critical_points": -r.critical_points,
	}


def not_eligible_reason(r):
	if r.skipped:
		return _("Skipped {0} test/study this period, so cannot be the winner.").format(r.skipped)
	if r.other_portions:
		return _("Studied other portions this period, so cannot be the winner.")
	return None


def _photo_query(period, month, week):
	if period == "week":
		return f"&period=week&week={week}"
	return f"&period={period}" + (f"&month={month}" if month else "")


def _topper_card(row, child, period, month, week=None):
	if not row:
		return None
	photo = None
	if row.image:
		photo = (
			"/api/method/bb_tution_management.mobile_api.toppers.get_topper_photo"
			f"?student={child.name}&topper={row.student}" + _photo_query(period, month, week)
		)
	return {
		"student": row.student,
		"student_name": (row.student_name or "").strip(),
		"gender": row.gender,
		"points": row.points,
		"percentage": row.percentage,
		"tests": row.tests,
		"is_my_child": row.student == child.name,
		"photo": photo,
	}


def _toppers(ranking):
	"""Winners are the best students who sat the common test and study."""
	eligible = [r for r in ranking.ranked if r.eligible]
	first = eligible[0] if eligible else None
	by_gender = {g: next((r for r in eligible if r.gender == g), None) for g in GENDERS}
	return first, by_gender


def rank_summary(child, period="week", month=None, week=None):
	"""Everything the Rank screen and the Home rank card show for one child."""
	from_date, to_date = _period_range(child, period, month, week)
	standard, batch, gender = _group(child)
	ranking = class_ranking(standard, batch, gender, from_date, to_date)
	# Early in a week nothing is graded yet: unless a week was picked, show the last one.
	showing_last_week = False
	if period == "week" and not week and not ranking.ranked:
		from_date, to_date = week_range(add_days(from_date, -7))
		ranking = class_ranking(standard, batch, gender, from_date, to_date)
		showing_last_week = True
	month_key = from_date.strftime("%Y-%m") if period == "month" else None
	week_key = str(from_date) if period == "week" else None

	me = next((r for r in ranking.ranked if r.student == child.name), None)
	mine = None
	if me:
		same_gender = [r for r in ranking.ranked if r.gender == me.gender]
		better = [r for r in ranking.ranked if r.points > me.points]
		next_up = better[-1] if better else None
		mine = {
			"rank": me.rank,
			"out_of": len(ranking.ranked),
			"points": me.points,
			"breakdown": breakdown(me),
			"percentage": me.percentage,
			"tests": me.tests,
			"marks_obtained": me.test_marks,
			"total_marks": me.test_total,
			"gender_rank": me.gender_rank if me.gender in GENDERS else None,
			"gender_out_of": len(same_gender) if me.gender in GENDERS else None,
			"behind_topper": round(ranking.ranked[0].points - me.points, 1),
			# How far to the next rank up, for "12 more points to reach rank 3".
			"next_rank": next_up.rank if next_up else None,
			"behind_next_rank": round(next_up.points - me.points, 1) if next_up else None,
			"eligible_for_winner": me.eligible,
			"not_eligible_reason": not_eligible_reason(me),
		}

	row = ranking.by_student.get(child.name)
	if mine:
		reason = None
	elif not row:
		reason = _("Ranks are shown only for active students.")
	else:
		reason = _("No study or test marks yet in this period.")

	first, by_gender = _toppers(ranking)
	return {
		"student": child_card(child),
		"group": {"standard": standard, "batch": batch, "gender": gender, "students": len(ranking.ranked) + len(ranking.unranked)},
		"period": period,
		"week": week_key,
		"showing_last_week": showing_last_week,
		"month": month_key,
		"weeks": recent_weeks(8),
		"months": recent_months(12),
		"from_date": from_date,
		"to_date": to_date,
		"my_rank": mine,
		"not_ranked_reason": reason,
		"topper": _topper_card(first, child, period, month_key, week_key),
		# Only the child's own gender: boys and girls are never shown together.
		"toppers_by_gender": {
			"boys": _topper_card(by_gender["Boys"], child, period, month_key, week_key) if gender == "Boys" else None,
			"girls": _topper_card(by_gender["Girls"], child, period, month_key, week_key) if gender == "Girls" else None,
		},
		"rules": {
			"study": STUDY_POINTS,
			"test": "marks obtained",
			"discipline": -DISCIPLINE_POINTS,
			"discipline_parents_informed": -DISCIPLINE_INFORMED_POINTS,
			"critical": -CRITICAL_POINTS,
		},
	}


@frappe.whitelist(allow_guest=True, methods=["GET"])
@parent_api
def get_rank(student, period="week", month=None, week=None):
	return rank_summary(get_child(student), period, month, week)


@frappe.whitelist(allow_guest=True, methods=["GET"])
@parent_api
def get_topper_photo(student, topper, period="week", month=None, week=None):
	"""Photo of a first-rank student, only while they top the child's class."""
	from bb_tution_management.mobile_api.profile import stream_photo

	child = get_child(student)
	from_date, to_date = _period_range(child, period, month, week)
	standard, batch, gender = _group(child)
	first, _by_gender = _toppers(class_ranking(standard, batch, gender, from_date, to_date))
	allowed = {first.student} if first else set()
	if topper not in allowed:
		frappe.throw(_("This photo is not available."), frappe.PermissionError)
	stream_photo(topper)
