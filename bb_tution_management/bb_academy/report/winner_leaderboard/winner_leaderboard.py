# Copyright (c) 2026, Maha Raja  and contributors
# For license information, please see license.txt

"""Game Card winners: a weekly / monthly leaderboard per Standard + Batch + Gender.

The academy's Game Card calculation, as management wrote it:

    WON                 Study  Excellent 10, Completed 5
                        Test   Full Mark 10, Pass Mark 5   (every test counts)
    HOME WORK DONE      H.W Done 10
    DISCIPLINE MISTAKE  Cross (Behaviour "Discipline") 1 per rule number ticked
                        Black mark (Behaviour "Critical") 5 each
    TOTAL               Won + Home Work Done - Discipline Mistake

Winners list:
  * Only students with no Incomplete study, no Absent day, no Fail and no
    discipline mistake make the winners list; the highest totals win.
  * 3 winners for every 15 students in the group (at least 1).
  * Exceptions -- taken only when the student's total is the highest of the
    whole group ("All total compare pannumbodhu first vandha"):
      - every study Excellent and every test Full Mark, but one day Absent;
      - every study Excellent and every test Full Mark, but one discipline
        mistake (a cross; a black mark never qualifies);
      - Batch III / IV students with one Fail.

Boys and girls are never mixed: each Standard + Batch + Gender is its own
leaderboard, the same grouping the parent app's Rank screen uses.
"""

import math
from collections import defaultdict

import frappe
from frappe import _
from frappe.utils import add_days, cint, get_first_day, get_last_day, getdate, today

WON_POINTS = {
	"Study": {"Excellent": 10, "Completed": 5},
	"Test": {"Full Mark": 10, "Pass Mark": 5},
}
HOMEWORK_POINTS = 10
CROSS_POINTS_PER_RULE = 1
BLACK_MARK_POINTS = 5

STUDENTS_PER_BLOCK = 15
WINNERS_PER_BLOCK = 3

# Batches whose students may still win with one Fail, if they top the group.
FAIL_EXCEPTION_BATCHES = ("III", "IV")

GENDERS = ("Boys", "Girls")
MEDALS = {1: "🥇", 2: "🥈", 3: "🥉"}


def execute(filters=None):
	filters = frappe._dict(filters or {})
	from_date, to_date = period_range(filters.get("period") or "Weekly", filters.get("date"))

	groups = build_leaderboards(from_date, to_date, filters)
	data = []
	for key in sorted(groups, key=_group_sort_key):
		board = groups[key]
		data.append(_group_header(board))
		data.extend(board.rows)

	message = _podium_html(groups, from_date, to_date)
	return get_columns(), data, message, None, _summary(groups)


# -----------------------------------------------------------------------------
# Period
# -----------------------------------------------------------------------------


def period_range(period, date=None):
	"""Weekly: Monday to Sunday of the week holding `date`. Monthly: that month.
	The end is capped at today so a running period has no future days."""
	anchor = getdate(date or today())
	if period == "Monthly":
		start, end = get_first_day(anchor), get_last_day(anchor)
	else:
		start = add_days(anchor, -anchor.weekday())
		end = add_days(start, 6)
	if start > getdate(today()):
		frappe.throw(_("That period has not started yet."))
	return start, min(end, getdate(today()))


# -----------------------------------------------------------------------------
# Calculation
# -----------------------------------------------------------------------------


def _blank(s):
	return frappe._dict(
		student=s.name,
		student_name=(s.student_name or "").strip(),
		standard=s.standard,
		batch=s.current_batch,
		gender=s.gender if s.gender in GENDERS else None,
		excellent=0,
		completed=0,
		incomplete=0,
		full_mark=0,
		pass_mark=0,
		fail=0,
		studies=0,
		tests=0,
		hw_done=0,
		hw_not_done=0,
		cross=0,
		cross_rules=0,
		black_mark=0,
		absent=0,
	)


def build_leaderboards(from_date, to_date, filters):
	student_filters = {"status": "Active"}
	if filters.get("standard"):
		student_filters["standard"] = filters.standard
	if filters.get("batch"):
		student_filters["current_batch"] = filters.batch
	if filters.get("gender"):
		student_filters["gender"] = filters.gender

	students = frappe.get_all(
		"Student",
		filters=student_filters,
		fields=["name", "student_name", "standard", "current_batch", "gender"],
	)
	by_student = {s.name: _blank(s) for s in students}
	if by_student:
		_load_performance(by_student, from_date, to_date)
		_load_absents(by_student, from_date, to_date)

	groups = {}
	for acc in by_student.values():
		_totals(acc)
		key = (acc.standard or "", acc.batch or "", acc.gender or "")
		groups.setdefault(key, frappe._dict(standard=key[0], batch=key[1], gender=key[2], rows=[]))
		groups[key].rows.append(acc)

	for board in groups.values():
		_rank(board)
	return groups


def _load_performance(by_student, from_date, to_date):
	params = {"students": tuple(by_student), "from_date": from_date, "to_date": to_date}
	rows = frappe.db.sql(
		"""
		SELECT name, student, category, result, IFNULL(skipped, 0) AS skipped
		FROM `tabStudent Performance Tracker`
		WHERE student IN %(students)s AND date BETWEEN %(from_date)s AND %(to_date)s
			AND category IN ('Study', 'Test', 'H.W', 'Behaviour')
		""",
		params,
		as_dict=True,
	)

	crosses = [r.name for r in rows if r.category == "Behaviour" and r.result == "Discipline"]
	rules_on = defaultdict(int)
	if crosses:
		for parent, count in frappe.db.sql(
			"""
			SELECT parent, COUNT(*) FROM `tabStudent Behaviour Reason Item`
			WHERE parent IN %(names)s GROUP BY parent
			""",
			{"names": tuple(crosses)},
		):
			rules_on[parent] = cint(count)

	for r in rows:
		acc = by_student[r.student]
		if r.skipped or r.result == "Skipped":
			continue
		if r.category == "Study":
			if r.result == "Excellent":
				acc.excellent += 1
			elif r.result == "Completed":
				acc.completed += 1
			elif r.result == "Incomplete":
				acc.incomplete += 1
			acc.studies += 1
		elif r.category == "Test":
			if r.result == "Full Mark":
				acc.full_mark += 1
			elif r.result == "Pass Mark":
				acc.pass_mark += 1
			elif r.result == "Fail":
				acc.fail += 1
			acc.tests += 1
		elif r.category == "H.W":
			if r.result == "Done":
				acc.hw_done += 1
			elif r.result == "Not Done":
				acc.hw_not_done += 1
		elif r.category == "Behaviour":
			if r.result == "Discipline":
				acc.cross += 1
				# A cross with no rule ticked still costs its one point.
				acc.cross_rules += max(rules_on.get(r.name, 0), 1)
			elif r.result == "Critical":
				acc.black_mark += 1


def _load_absents(by_student, from_date, to_date):
	for student, count in frappe.db.sql(
		"""
		SELECT student, COUNT(*) FROM `tabStudent Attendance`
		WHERE student IN %(students)s AND attendance_date BETWEEN %(from_date)s AND %(to_date)s
			AND status = 'Absent' AND docstatus < 2
		GROUP BY student
		""",
		{"students": tuple(by_student), "from_date": from_date, "to_date": to_date},
	):
		by_student[student].absent = cint(count)


def _totals(acc):
	acc.won = (acc.excellent + acc.full_mark) * 10 + (acc.completed + acc.pass_mark) * 5
	acc.homework_points = acc.hw_done * HOMEWORK_POINTS
	acc.cross_points = acc.cross_rules * CROSS_POINTS_PER_RULE
	acc.black_mark_points = acc.black_mark * BLACK_MARK_POINTS
	acc.discipline_points = acc.cross_points + acc.black_mark_points
	acc.total = acc.won + acc.homework_points - acc.discipline_points
	acc.graded = bool(acc.studies or acc.tests)


def _eligibility(acc):
	"""("eligible" | "exception" | "out", reason).

	"exception" students win only when their total tops the whole group."""
	if not acc.graded:
		return "out", _("No study or test graded")

	perfect = acc.studies and acc.excellent == acc.studies and acc.full_mark == acc.tests and not acc.incomplete
	problems = []
	if acc.incomplete:
		problems.append(_("{0} Incomplete").format(acc.incomplete))
	if acc.fail:
		problems.append(_("{0} Fail").format(acc.fail))
	if acc.absent:
		problems.append(_("{0} Absent").format(acc.absent))
	if acc.cross:
		problems.append(_("{0} Discipline").format(acc.cross))
	if acc.black_mark:
		problems.append(_("{0} Black Mark").format(acc.black_mark))

	if not problems:
		return "eligible", None

	reason = ", ".join(problems)
	if acc.black_mark or acc.incomplete:
		return "out", reason

	# Only one slip, of a kind management excused.
	if acc.absent == 1 and not acc.fail and not acc.cross and perfect:
		return "exception", _("All Excellent & Full Mark, 1 Absent")
	if acc.cross == 1 and not acc.fail and not acc.absent and perfect:
		return "exception", _("All Excellent & Full Mark, 1 Discipline")
	if acc.fail == 1 and not acc.absent and not acc.cross and acc.batch in FAIL_EXCEPTION_BATCHES:
		return "exception", _("Batch {0}: 1 Fail").format(acc.batch)
	return "out", reason


def winner_slots(student_count):
	"""3 winners for every 15 students, at least one."""
	return max(1, int(math.floor(student_count * WINNERS_PER_BLOCK / STUDENTS_PER_BLOCK + 0.5)))


def _rank(board):
	rows = board.rows
	rows.sort(key=lambda r: (-r.total, -r.won, -r.homework_points, r.discipline_points, r.student_name.lower()))
	top_total = max((r.total for r in rows if r.graded), default=None)

	board.student_count = len(rows)
	board.slots = winner_slots(len(rows))

	for i, r in enumerate(rows):
		r.position = rows[i - 1].position if i and r.total == rows[i - 1].total else i + 1
		state, note = _eligibility(r)
		if state == "exception" and r.total != top_total:
			state, note = "out", note + " " + _("(not top total)")
		r.eligible = state in ("eligible", "exception")
		r.note = note

	winners = [r for r in rows if r.eligible]
	board.winners = []
	for r in winners:
		if len(board.winners) < board.slots:
			r.winner_rank = len(board.winners) + 1
			board.winners.append(r)
		# A student level on total with the last winner shares the place.
		elif board.winners and r.total == board.winners[-1].total:
			r.winner_rank = board.winners[-1].winner_rank
			board.winners.append(r)

	for r in rows:
		r.indent = 1
		r.group_label = ""
		r.winner_rank = r.get("winner_rank")
		r.medal = MEDALS.get(r.winner_rank, "🏅") if r.winner_rank else ""
		r.status = (
			_("Winner #{0}").format(r.winner_rank)
			if r.winner_rank
			else (_("Eligible") if r.eligible else _("Not Eligible"))
		)


# -----------------------------------------------------------------------------
# Output
# -----------------------------------------------------------------------------


def _group_sort_key(key):
	standard, batch, gender = key
	cache = frappe.flags.winner_leaderboard_order
	if not cache:
		cache = frappe.flags.winner_leaderboard_order = {}
		cache["standard"] = dict(frappe.get_all("Standard", fields=["name", "academic_order"], as_list=True))
		cache["batch"] = dict(frappe.get_all("Batch", fields=["name", "display_order"], as_list=True))
	return (
		cint(cache["standard"].get(standard)) or 999,
		standard,
		cint(cache["batch"].get(batch)) or 999,
		batch,
		gender,
	)


def _group_title(board):
	parts = [board.standard or _("No Standard"), _("Batch {0}").format(board.batch or "-")]
	if board.gender:
		parts.append(board.gender)
	return " · ".join(parts)


def _group_header(board):
	return {
		"indent": 0,
		"is_group": 1,
		"group_label": _group_title(board),
		"student_name": _("{0} students · {1} winner places").format(board.student_count, board.slots),
	}


def get_columns():
	return [
		{"fieldname": "group_label", "label": _("Group"), "fieldtype": "Data", "width": 200},
		{"fieldname": "position", "label": _("Pos"), "fieldtype": "Int", "width": 60},
		{"fieldname": "medal", "label": "", "fieldtype": "Data", "width": 45},
		{"fieldname": "student", "label": _("Student"), "fieldtype": "Link", "options": "Student", "width": 120},
		{"fieldname": "student_name", "label": _("Student Name"), "fieldtype": "Data", "width": 200},
		{"fieldname": "total", "label": _("Total"), "fieldtype": "Int", "width": 80},
		{"fieldname": "won", "label": _("Won"), "fieldtype": "Int", "width": 70},
		{"fieldname": "homework_points", "label": _("H.W Done"), "fieldtype": "Int", "width": 85},
		{"fieldname": "discipline_points", "label": _("Discipline Mistake"), "fieldtype": "Int", "width": 130},
		{"fieldname": "status", "label": _("Status"), "fieldtype": "Data", "width": 110},
		{"fieldname": "note", "label": _("Why"), "fieldtype": "Data", "width": 260},
		{"fieldname": "excellent", "label": _("Excellent"), "fieldtype": "Int", "width": 85},
		{"fieldname": "completed", "label": _("Completed"), "fieldtype": "Int", "width": 90},
		{"fieldname": "incomplete", "label": _("Incomplete"), "fieldtype": "Int", "width": 95},
		{"fieldname": "full_mark", "label": _("Full Mark"), "fieldtype": "Int", "width": 85},
		{"fieldname": "pass_mark", "label": _("Pass Mark"), "fieldtype": "Int", "width": 85},
		{"fieldname": "fail", "label": _("Fail"), "fieldtype": "Int", "width": 60},
		{"fieldname": "hw_done", "label": _("H.W Done (count)"), "fieldtype": "Int", "width": 120},
		{"fieldname": "cross_rules", "label": _("Cross Rules"), "fieldtype": "Int", "width": 95},
		{"fieldname": "black_mark", "label": _("Black Marks"), "fieldtype": "Int", "width": 100},
		{"fieldname": "absent", "label": _("Absent"), "fieldtype": "Int", "width": 70},
	]


def _summary(groups):
	students = sum(b.student_count for b in groups.values())
	winners = sum(len(b.winners) for b in groups.values())
	return [
		{"label": _("Leaderboards"), "value": len(groups), "datatype": "Int", "indicator": "Blue"},
		{"label": _("Students"), "value": students, "datatype": "Int", "indicator": "Gray"},
		{"label": _("Winners"), "value": winners, "datatype": "Int", "indicator": "Green"},
	]


def _podium_html(groups, from_date, to_date):
	esc = frappe.utils.escape_html
	cards = []
	for key in sorted(groups, key=_group_sort_key):
		board = groups[key]
		if board.winners:
			items = "".join(
				'<div class="wl-row wl-r{rank}"><span class="wl-medal">{medal}</span>'
				'<span class="wl-name">{name}</span><span class="wl-pts">{total}</span></div>'.format(
					rank=min(w.winner_rank, 4),
					medal=w.medal,
					name=esc(w.student_name),
					total=w.total,
				)
				for w in board.winners
			)
		else:
			items = '<div class="wl-empty">{0}</div>'.format(_("No eligible winner"))
		cards.append(
			'<div class="wl-card"><div class="wl-title">{title}</div>'
			'<div class="wl-sub">{count} students · {slots} places</div>{items}</div>'.format(
				title=esc(_group_title(board)), count=board.student_count, slots=board.slots, items=items
			)
		)

	if not cards:
		return '<div class="text-muted">{0}</div>'.format(_("No active students match these filters."))

	return """
<style>
.wl-head{{font-weight:600;margin-bottom:8px;color:var(--text-muted)}}
.wl-grid{{display:grid;grid-template-columns:repeat(auto-fill,minmax(230px,1fr));gap:12px}}
.wl-card{{border:1px solid var(--border-color);border-radius:10px;padding:12px;background:var(--card-bg)}}
.wl-title{{font-weight:700}}
.wl-sub{{font-size:11px;color:var(--text-muted);margin-bottom:8px}}
.wl-row{{display:flex;align-items:center;gap:8px;padding:5px 8px;border-radius:6px;margin-top:4px}}
.wl-r1{{background:#fef3c7}}.wl-r2{{background:#f1f5f9}}.wl-r3{{background:#ffedd5}}.wl-r4{{background:var(--subtle-fg)}}
.wl-medal{{font-size:18px}}.wl-name{{flex:1;font-weight:600;color:#1f2937}}
.wl-pts{{font-weight:700;color:#1f2937}}
.wl-empty{{font-size:12px;color:var(--text-muted)}}
</style>
<div class="wl-head">🏆 {label}</div>
<div class="wl-grid">{cards}</div>
""".format(
		label=_("Winners {0} to {1}").format(
			frappe.utils.formatdate(from_date), frappe.utils.formatdate(to_date)
		),
		cards="".join(cards),
	)
