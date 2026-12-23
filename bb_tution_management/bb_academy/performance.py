"""Whitelisted API behind the Student Performance Manager PWA.

Deliberately shaped like bb_academy/attendance.py — same Standard / Batch /
Gender / date filters, same holiday short-circuit, same "one call loads the
whole screen" payload — so the two pages behave identically to the teacher.

The one structural difference: performance is graded per *category*
(Study, Class, Test, H.W, Behaviour), and only students the attendance register
already marked Present that day are listed. Test is graded per *test*: a batch
can sit several on one day, one per Subject + Lesson + Portion combination.
"""

import json

import frappe
from frappe.utils import cint, flt, get_first_day, get_last_day, getdate, today

from bb_tution_management.bb_academy.attendance import (
	_student_batch_on,
	batch_on_date_sql,
	get_day_context,
	get_holiday_details,
)
from bb_tution_management.bb_academy.late_permission import permitted_reasons_map
from bb_tution_management.bb_academy.syllabus import (
	blocks_for_group,
	doc_syllabus,
	has_syllabus,
	lesson_titles,
	parse_syllabus,
	set_syllabus,
	syllabus_lessons,
	syllabus_of,
	syllabus_text,
	validate_subject,
	validate_syllabus,
)
from bb_tution_management.bb_tution_management.doctype.group.group import (
	allowed_subjects,
	get_groups_for_standard,
	group_subject_rules,
)
from bb_tution_management.bb_tution_management.doctype.lesson.lesson import (
	lesson_docname,
	lessons_for,
)
from bb_tution_management.bb_tution_management.doctype.portion.portion import (
	portions as portion_master,
)
from bb_tution_management.bb_tution_management.doctype.subject.subject import (
	subjects_for_standard,
)
from bb_tution_management.bb_academy.performance_config import (
	CATEGORIES,
	CATEGORY_RESULTS,
	LOW_RESULTS,
	PRESENT_STATUSES,
	REASON_REQUIRED_RESULTS,
	SKIP_RESULT,
	categories_for_standard,
	category_config,
	default_pass_marks,
	derive_test_result,
	GENDERS,
	is_multi_session,
	pick_scope,
	scope_label,
	session_docname,
)

# The setup fields that live directly on the session row. The syllabus
# (subjects, lessons, portions) is child tables, read and written via syllabus.py.
SESSION_FIELDS = (
	"subject",
	"test_key",
	"total_questions",
	"total_marks",
	"pass_marks",
	"no_session",
	"no_session_reason",
)


# ---------------------------------------------------------------------------
# helpers
# ---------------------------------------------------------------------------


def _validate_category(category):
	if category not in CATEGORIES:
		frappe.throw(
			f"Invalid category: {category}. Must be one of {', '.join(CATEGORIES)}.",
			title="Invalid Category",
		)


def _validate_result(category, result):
	allowed = CATEGORY_RESULTS[category]
	if result not in allowed:
		frappe.throw(
			f"{result or 'No result'} is not a valid {category} result. "
			f"Choose one of {', '.join(allowed)}.",
			title="Invalid Result",
		)


def _parse_list(value):
	"""Accept a JSON string (what frappe-ui sends) or an already-decoded list."""
	if not value:
		return []
	if isinstance(value, str):
		value = json.loads(value)
	if not isinstance(value, (list, tuple)):
		frappe.throw("Expected a list of values.")
	return [v for v in value if v]


def _gender(value):
	"""'Boys' / 'Girls', or None for the whole batch."""
	value = (value or "").strip()
	if not value:
		return None
	if value not in GENDERS:
		frappe.throw(f"Invalid gender: {value}. Must be one of {', '.join(GENDERS)}.")
	return value


def _session_name(performance_date, standard, batch, category, gender=None, group=None):
	return session_docname(performance_date, standard, batch, category, _gender(gender), group or None)


def _scope_label(batch, gender=None, group=None):
	""""III", "III Boys", "III Business Maths" — how a session's scope reads in a message."""
	return scope_label(batch, gender, group)


def _group(standard, value):
	"""The Group a setup is scoped to — 11th / 12th only, None everywhere else."""
	value = (value or "").strip()
	if not value or not _is_group_standard(standard):
		return None
	return value


def _student_scope(standard, gender, group):
	"""(gender, group) of one student, as the setup rows are keyed."""
	return (gender if gender in GENDERS else None, _group(standard, group))


def _day_scopes(performance_date, standard, batch, category):
	"""{(gender, group): name} of the day's once-a-day setup rows for a batch."""
	rows = frappe.get_all(
		"Student Performance Session",
		filters={
			"date": getdate(performance_date),
			"standard": standard,
			"batch": batch,
			"category": category,
		},
		fields=["name", "gender", "subject_group"],
	)
	return {(r.gender or None, r.subject_group or None): r.name for r in rows}


def _load_session(name):
	session = frappe.db.get_value(
		"Student Performance Session",
		name,
		["name", "date", "standard", "batch", "gender", "subject_group", "category", *SESSION_FIELDS],
		as_dict=True,
	)
	if not session:
		return None
	session["gender"] = session.gender or None
	session["group"] = session.pop("subject_group", None) or None
	session["syllabus"] = syllabus_of("Student Performance Session", [name]).get(name, [])
	return session


def _no_session_row(performance_date, standard, batch, category, gender=None):
	"""The "No Test" row that applies to this gender: its own first, then the
	whole batch's. None when a Test may be held."""
	gender = _gender(gender)
	scopes = [gender, None] if gender else [None]
	for scope in scopes:
		name = _session_name(performance_date, standard, batch, category, scope)
		if cint(frappe.db.get_value("Student Performance Session", name, "no_session")):
			return _load_session(name)
	return None


def _get_session(
	performance_date, standard, batch, category, session_name=None, gender=None, group=None
):
	"""The setup row the day's grades hang off.

	Study / Class / H.W / Behaviour have one per batch per day, plus optionally
	one per gender and, in 11th / 12th, one per Group: Boys and Girls, or the
	Business Maths and Computer Application groups, of one batch do not always
	follow the same schedule. The most specific row wins (see scope_chain).
	A Test has one per combination, so the caller names which (`session_name`);
	without one, only the day's "No Test" row can come back.
	"""
	gender = _gender(gender)
	if is_multi_session(category):
		if session_name:
			session = _load_session(session_name)
			if (
				not session
				or session.category != category
				or getdate(session.date) != getdate(performance_date)
				or session.standard != standard
				or session.batch != batch
			):
				frappe.throw(
					"That Test is not set for this batch on this date. Reload and pick it again.",
					title="Test Not Found",
				)
			if gender and session.gender and session.gender != gender:
				frappe.throw(
					f"That Test is for {session.gender} only, not {gender}.",
					title="Test Not Found",
				)
			# "No Test" for this gender beats a whole-batch Test the other
			# gender is sitting.
			if gender and not session.gender:
				own = _no_session_row(performance_date, standard, batch, category, gender)
				if own and own.gender:
					return own
			return session

		return _no_session_row(performance_date, standard, batch, category, gender)

	day = _day_scopes(performance_date, standard, batch, category)
	name = pick_scope(day, gender, _group(standard, group))
	return _load_session(name) if name else None


def _own_session_genders(performance_date, standard, batch, category, no_session_only=False):
	"""The genders with a row of their own for this day (not the whole batch's)."""
	return [
		g
		for g in GENDERS
		if (
			cint(frappe.db.get_value(
				"Student Performance Session",
				_session_name(performance_date, standard, batch, category, g),
				"no_session",
			))
			if no_session_only
			else frappe.db.exists(
				"Student Performance Session",
				_session_name(performance_date, standard, batch, category, g),
			)
		)
	]


def _require_test(session, category):
	"""A Test grade must belong to one Test — the combination is what it scored."""
	if is_multi_session(category) and (not session or cint(session.get("no_session"))):
		frappe.throw(
			"Add the Test first — pick its Subject, Lesson and Portion — then grade it.",
			title="Pick a Test",
		)


def _row_filters(student, performance_date, category, session):
	"""How one student's row for this category is found: by date for the
	once-a-day categories, by the Test it belongs to for Test."""
	if is_multi_session(category):
		return {"student": student, "category": category, "session": session.name if session else ""}
	return {"student": student, "date": getdate(performance_date), "category": category}


def _list_tests(performance_date, standard, batch, category="Test", gender=None):
	"""Every Test set for this batch on this date, oldest first, with how many
	students each has graded so far.

	With a gender: the whole-batch Tests plus that gender's own, and none at
	all on a day "No Test" is set for it. Without: every Test of the day."""
	gender = _gender(gender)
	if gender and _no_session_row(performance_date, standard, batch, category, gender):
		return []

	names = frappe.db.sql_list(
		f"""
		SELECT name FROM `tabStudent Performance Session`
		WHERE date = %(date)s AND standard = %(standard)s AND batch = %(batch)s
			AND category = %(category)s AND IFNULL(no_session, 0) = 0
			{"AND IFNULL(gender, '') IN ('', %(gender)s)" if gender else ""}
		ORDER BY creation ASC
		""",
		{
			"date": getdate(performance_date),
			"standard": standard,
			"batch": batch,
			"category": category,
			"gender": gender,
		},
	)
	if not names:
		return []

	syllabus = syllabus_of("Student Performance Session", names)
	titles = lesson_titles(
		[lesson for blocks in syllabus.values() for lesson in syllabus_lessons(blocks)]
	)
	graded = dict(
		frappe.db.sql(
			"""
			SELECT session, COUNT(name) FROM `tabStudent Performance Tracker`
			WHERE session IN %(names)s GROUP BY session
			""",
			{"names": tuple(names)},
		)
	)

	tests = []
	for name in names:
		row = frappe.db.get_value(
			"Student Performance Session",
			name,
			["name", "subject", "gender", "test_key", "total_marks", "pass_marks"],
			as_dict=True,
		)
		row["gender"] = row.gender or None
		row["syllabus"] = syllabus.get(name, [])
		row["label"] = syllabus_text(row["syllabus"], titles) or row.subject or name
		if row.gender:
			row["label"] += f" ({row.gender})"
		row["graded"] = cint(graded.get(name))
		tests.append(row)
	return tests


def _session_payload(doc):
	"""The session as the PWA reads it back, the syllabus regrouped into blocks."""
	return {
		"name": doc.name,
		"date": doc.date,
		"standard": doc.standard,
		"batch": doc.batch,
		"gender": doc.get("gender") or None,
		"group": doc.get("subject_group") or None,
		"category": doc.category,
		**{field: doc.get(field) for field in SESSION_FIELDS},
		"syllabus": doc_syllabus(doc),
	}


def _delete_no_session_row(performance_date, standard, batch, category, gender=None):
	"""Adding a Test is the teacher saying a test was held after all."""
	name = _session_name(performance_date, standard, batch, category, gender)
	if cint(frappe.db.get_value("Student Performance Session", name, "no_session")):
		frappe.delete_doc("Student Performance Session", name, ignore_permissions=True)


def _new_session_doc(performance_date, standard, batch, category, gender=None, group=None):
	doc = frappe.new_doc("Student Performance Session")
	doc.date = getdate(performance_date)
	doc.standard = standard
	doc.batch = batch
	doc.gender = _gender(gender)
	doc.subject_group = group or None
	doc.category = category
	return doc


def _lift_no_test_for(performance_date, standard, batch, category, gender):
	"""A Test is being held for `gender`: drop its own "No Test", and narrow a
	whole-batch "No Test" down to the other gender, which still has none."""
	_delete_no_session_row(performance_date, standard, batch, category, gender)
	batch_name = _session_name(performance_date, standard, batch, category)
	batch_row = frappe.db.get_value(
		"Student Performance Session", batch_name, ["no_session", "no_session_reason"], as_dict=True
	)
	if not batch_row or not cint(batch_row.no_session):
		return
	for other in GENDERS:
		if other == gender:
			continue
		if not frappe.db.exists(
			"Student Performance Session",
			_session_name(performance_date, standard, batch, category, other),
		):
			doc = _new_session_doc(performance_date, standard, batch, category, other)
			doc.no_session = 1
			doc.no_session_reason = batch_row.no_session_reason
			doc.insert(ignore_permissions=True)
	frappe.delete_doc("Student Performance Session", batch_name, ignore_permissions=True)


def _graded_count(performance_date, standard, batch, category, genders):
	"""Rows already graded for this day among students of `genders`."""
	if not genders:
		return 0
	return frappe.db.sql(
		"""
		SELECT COUNT(t.name)
		FROM `tabStudent Performance Tracker` t
		INNER JOIN `tabStudent` s ON s.name = t.student
		WHERE t.date = %(date)s AND t.category = %(category)s
			AND t.standard = %(standard)s AND t.batch = %(batch)s
			AND IFNULL(s.gender, '') IN %(genders)s
		""",
		{
			"date": getdate(performance_date),
			"category": category,
			"standard": standard,
			"batch": batch,
			# A student with no gender set follows the whole batch.
			"genders": tuple(genders) + (("",) if set(genders) == set(GENDERS) else ()),
		},
	)[0][0]


def _guard_session_planned(session, category, performance_date):
	"""Refuse to grade a day management planned nothing for.

	"No Test" is a statement about the whole batch (or one gender of it), so a
	single grade slipping in afterwards would contradict the card the screen is
	showing everyone else.
	"""
	if session and cint(session.get("no_session")):
		frappe.throw(
			f"No {category} was planned for "
			f"{_scope_label(session.get('batch'), session.get('gender'), session.get('group'))} "
			f"on {getdate(performance_date)}. "
			f"Undo \"No {category}\" first if one was held after all.",
			title=f"No {category} Planned",
		)


def _guard_writable(performance_date, standard, batch):
	"""Everything the save paths must agree on before touching a row."""
	if not frappe.has_permission("Student Performance Tracker", "write"):
		frappe.throw("No permission to write performance records")

	if getdate(performance_date) > getdate(today()):
		frappe.throw("Cannot record performance for future dates")

	holiday = get_holiday_details(performance_date, standard, batch)
	if holiday:
		frappe.throw("Cannot record performance on a holiday")


def _is_present(student, performance_date):
	status = frappe.db.get_value(
		"Student Attendance",
		{"student": student, "attendance_date": getdate(performance_date)},
		"status",
	)
	return status in PRESENT_STATUSES


def _group_filter(standard, session, rules, params):
	"""SQL that leaves out the students whose group takes none of the subjects
	the session is on. Nothing is narrowed before a subject is picked, or for a
	student with no group set."""
	subjects = [b["subject"] for b in (session or {}).get("syllabus") or [] if b["subject"]]
	if not rules or not subjects:
		return ""

	groups = frappe.db.sql_list(
		"""
		SELECT DISTINCT `group` FROM `tabStudent`
		WHERE standard = %(standard)s AND IFNULL(`group`, '') != ''
		""",
		{"standard": standard},
	)
	excluded = [g for g in groups if not allowed_subjects(subjects, g, rules)]
	if not excluded:
		return ""

	params["excluded_groups"] = tuple(excluded)
	return "AND IFNULL(s.`group`, '') NOT IN %(excluded_groups)s"


def _blank_monthly_counts(category):
	return {result: 0 for result in CATEGORY_RESULTS[category]}


# ---------------------------------------------------------------------------
# read
# ---------------------------------------------------------------------------


@frappe.whitelist()
def get_performance_meta(standard=None):
	"""Category option lists, so the PWA never drifts from the server's rules."""
	names = categories_for_standard(standard)

	return {
		"categories": [
			{
				"name": category,
				"results": CATEGORY_RESULTS[category],
				**category_config(category),
			}
			for category in names
		],
		"reason_required_results": REASON_REQUIRED_RESULTS,
		"present_statuses": PRESENT_STATUSES,
		"skip_result": SKIP_RESULT,
	}


def _is_group_standard(standard):
	"""Only 11th / 12th split a batch by Group (Biology / Computer Science ...)."""
	return (standard or "").strip().startswith(("11", "12"))


@frappe.whitelist()
def get_groups(standard=None):
	"""The Groups of an 11th / 12th standard, for the PWA's Group filter.
	Every other standard gets none, so the filter stays hidden there."""
	if not _is_group_standard(standard):
		return []
	return get_groups_for_standard(standard)


@frappe.whitelist()
def get_behaviour_reasons():
	"""The Behaviour Reason master list, minus anything switched off."""
	if not frappe.has_permission("Behaviour Reason", "read"):
		return []

	reasons = frappe.get_all(
		"Behaviour Reason",
		filters={"disabled": 0},
		fields=["name", "reason_name", "severity", "display_order", "description"],
		order_by="reason_name asc",
		limit_page_length=0,
	)
	# Reasons not yet given a Display Order go after the numbered ones.
	reasons.sort(key=lambda r: (not r.display_order, r.display_order or 0))
	return reasons


@frappe.whitelist()
def get_subjects(standard=None):
	"""Subjects the standard is taught, for the Subject dropdown on the PWA."""
	if not frappe.has_permission("Subject", "read"):
		return []

	return subjects_for_standard(standard)


@frappe.whitelist()
def get_lessons(standard=None, subject=None, include=None, txt=None):
	"""Lessons mapped to this standard + subject, for the Lesson picker.

	`include` is the list already picked on the record, so a lesson that has
	since been disabled still comes back and keeps its chip labelled.
	"""
	if not frappe.has_permission("Lesson", "read"):
		return []
	if not standard or not subject:
		return []

	if include and isinstance(include, str) and include.strip().startswith("["):
		include = _parse_list(include)

	return lessons_for(standard, subject, txt=txt, include=include)


@frappe.whitelist()
def get_portions(include=None):
	"""The Portion master — the same 1M / 2M / 5M list for every standard."""
	if not frappe.has_permission("Portion", "read"):
		return []

	return portion_master(include=_parse_list(include))


@frappe.whitelist()
def get_performance_students(
	standard, batch, category, performance_date, gender=None, session_name=None, group=None
):
	if not frappe.has_permission("Student Performance Tracker", "read"):
		frappe.throw("No permission to read performance records")

	_validate_category(category)
	date_obj = getdate(performance_date)
	gender = _gender(gender)

	# A Special Class Day cancels the holiday for this scope, so the day then
	# loads and grades exactly like an ordinary one.
	day = get_day_context(date_obj, standard, batch)
	if day["holiday"]:
		return {
			"holiday": day["holiday"],
			"special_class": None,
			"students": [],
			"summary": {},
			"session": None,
			"tests": [],
			"total_students": 0,
			"attendance_marked": 0,
		}

	params = {
		"standard": standard,
		"batch": batch,
		"date": date_obj,
		"gender": gender,
		"group": group,
		"present": tuple(PRESENT_STATUSES),
	}
	# 11th / 12th: the teacher picks one Group (Biology, Computer Science ...)
	# to grade that group's students against their own subject.
	group = _group(standard, group)
	params["group"] = group
	picked_group_filter = " AND s.`group` = %(group)s" if group else ""

	multi = is_multi_session(category)
	tests = _list_tests(date_obj, standard, batch, category, gender) if multi else []
	if multi and session_name and session_name not in {t.name for t in tests}:
		# The Test was removed or edited away by someone else — fall back to
		# "pick a Test" instead of erroring the whole screen.
		session_name = None
	session = _get_session(date_obj, standard, batch, category, session_name, gender, group)
	cfg = category_config(category)

	# Boys and Girls of a batch can run on different schedules, so either may
	# carry its own setup / "No Test" row for the day. With "All", the genders'
	# own rows are reported (`gender_sessions`, read by older app builds) and,
	# for Test, a gender with nothing planned is left off the list.
	gender_sessions = []
	excluded_genders = []
	if not gender:
		for g in _own_session_genders(date_obj, standard, batch, category):
			own = _load_session(_session_name(date_obj, standard, batch, category, g))
			gender_sessions.append(
				{
					"gender": g,
					"no_session": cint(own.no_session),
					"no_session_reason": own.no_session_reason,
				}
			)
			if cint(own.no_session):
				excluded_genders.append(g)
		# A Test set for one gender only lists that gender's students.
		if multi and session and session.get("gender"):
			params["gender"] = session.gender
	gender_filter = " AND s.gender = %(gender)s" if params["gender"] else ""
	if multi and excluded_genders and not params["gender"]:
		params["excluded_genders"] = tuple(excluded_genders)
		gender_filter += " AND IFNULL(s.gender, '') NOT IN %(excluded_genders)s"

	# Study / Class / H.W / Behaviour: every student follows the most specific
	# row of the day — their gender + group, their group, their gender, then
	# the whole batch. Resolve it once per (gender, group) pair on the roster:
	# a pair whose row says "No Study" is left off the list, and the rows
	# narrower than what the screen picked are named so the teacher can see why.
	pair_sessions = {}
	scope_sessions = []
	if not multi:
		loaded = {
			scope: _load_session(name)
			for scope, name in _day_scopes(date_obj, standard, batch, category).items()
		}
		pairs = frappe.db.sql(
			"""
			SELECT DISTINCT IFNULL(gender, ''), IFNULL(`group`, '')
			FROM `tabStudent` WHERE standard = %(standard)s AND status = 'Active'
			""",
			{"standard": standard},
		)
		excluded_pairs = []
		for raw_gender, raw_group in pairs:
			scope = _student_scope(standard, raw_gender, raw_group)
			if gender and scope[0] != gender:
				continue
			if group and scope[1] != group:
				continue
			row = pick_scope(loaded, *scope)
			pair_sessions[(raw_gender, raw_group)] = row
			if row and cint(row.no_session):
				excluded_pairs.append((raw_gender, raw_group))
			if row and (not session or row.name != session.name):
				if row.name not in {x["name"] for x in scope_sessions}:
					scope_sessions.append(
						{
							"name": row.name,
							"gender": row.gender,
							"group": row.group,
							"label": " ".join(filter(None, [row.group, row.gender])) or "Whole batch",
							"no_session": cint(row.no_session),
							"no_session_reason": row.no_session_reason,
						}
					)
		if excluded_pairs:
			conditions = []
			for i, (raw_gender, raw_group) in enumerate(excluded_pairs):
				params[f"xg{i}"] = raw_gender
				params[f"xp{i}"] = raw_group
				conditions.append(
					f"(IFNULL(s.gender, '') = %(xg{i})s AND IFNULL(s.`group`, '') = %(xp{i})s)"
				)
			gender_filter += f" AND NOT ({' OR '.join(conditions)})"

	# 11th / 12th: a Biology Test lists only the Biology group, not Computer
	# Science. Students of a group taking none of the set subjects drop out.
	group_rules = group_subject_rules(standard) if cfg["uses_syllabus"] else {}
	group_filter = _group_filter(standard, session, group_rules, params)

	# The batch a student is counted under is the one they sat in on this date,
	# exactly as the attendance register resolves it: a student moved from
	# Batch II to Batch I today still belongs to Batch II on earlier days, so
	# they must not show up as Pending in Batch I's past performance.
	roster_filter = f"""
		s.status = 'Active'
		AND s.standard = %(standard)s
		AND {batch_on_date_sql("s", "date")} = %(batch)s
		AND s.admission_date <= %(date)s
		{gender_filter}
		{picked_group_filter}
		{group_filter}
	"""

	# Two counts the empty state needs to tell "attendance not taken yet" apart
	# from "attendance taken, nobody was present".
	total_students = frappe.db.sql(
		f"SELECT COUNT(s.name) FROM `tabStudent` s WHERE {roster_filter}", params
	)[0][0]

	attendance_marked = frappe.db.sql(
		f"""
		SELECT COUNT(a.name)
		FROM `tabStudent` s
		INNER JOIN `tabStudent Attendance` a
			ON a.student = s.name AND a.attendance_date = %(date)s
		WHERE {roster_filter}
		""",
		params,
	)[0][0]

	students = frappe.db.sql(
		f"""
		SELECT
			s.name, s.student_name, s.gender, s.image, s.admission_date,
			s.date_of_birth, s.attendance_batch_set, s.current_batch, s.`group`,
			a.status AS attendance_status
		FROM `tabStudent` s
		INNER JOIN `tabStudent Attendance` a
			ON a.student = s.name AND a.attendance_date = %(date)s
		WHERE {roster_filter}
			AND a.status IN %(present)s
		ORDER BY TRIM(SUBSTRING_INDEX(s.student_name, '.', -1)) ASC
		""",
		params,
		as_dict=True,
	)

	summary = {result: 0 for result in CATEGORY_RESULTS[category]}
	summary["pending"] = 0
	summary["total"] = len(students)

	if not students:
		return {
			"holiday": None,
			"special_class": day["special_class"],
			"students": [],
			"summary": summary,
			"session": session,
			"tests": tests,
			"category": category,
			"config": cfg,
			"results": CATEGORY_RESULTS[category],
			"lesson_titles": lesson_titles(syllabus_lessons(session["syllabus"] if session else [])),
			"group_subjects": group_rules,
			"gender_sessions": gender_sessions,
			"scope_sessions": scope_sessions,
			"total_students": total_students,
			"attendance_marked": attendance_marked,
		}

	student_ids = [s.name for s in students]

	# A Test's rows are the ones graded against that Test; with no Test picked
	# yet there is nothing to show against.
	row_scope = "AND session = %(session)s" if multi else ""
	records = frappe.db.sql(
		f"""
		SELECT
			`name`, `student`, `result`, `skipped`, `subject`,
			`total_questions`, `total_marks`, `pass_marks`, `marks_obtained`, `remarks`
		FROM `tabStudent Performance Tracker`
		WHERE date = %(date)s AND category = %(category)s AND student IN %(students)s
			{row_scope}
		""",
		{
			"date": date_obj,
			"category": category,
			"students": tuple(student_ids),
			"session": session.name if session else "",
		},
		as_dict=True,
	)
	record_map = {r.student: r for r in records}
	record_names = [r.name for r in records]

	row_syllabus_map = syllabus_of("Student Performance Tracker", record_names)
	session_syllabus = session["syllabus"] if session else []
	titles = lesson_titles(
		[name for blocks in row_syllabus_map.values() for name in syllabus_lessons(blocks)]
		+ syllabus_lessons(session_syllabus)
		+ [n for gs in pair_sessions.values() if gs for n in syllabus_lessons(gs["syllabus"])]
	)

	reason_map = {}
	if record_names:
		reason_rows = frappe.db.sql(
			"""
			SELECT parent, behaviour_reason
			FROM `tabStudent Behaviour Reason Item`
			WHERE parenttype = 'Student Performance Tracker' AND parent IN %(parents)s
			ORDER BY idx ASC
			""",
			{"parents": tuple(record_names)},
			as_dict=True,
		)
		for row in reason_rows:
			reason_map.setdefault(row.parent, []).append(row.behaviour_reason)

	# Behaviour points the parents asked leave for are excused today; the PWA
	# shows them and keeps them out of the reason picker.
	permitted_map = permitted_reasons_map(student_ids, date_obj) if category == "Behaviour" else {}

	# Month-to-date tally per grade, so each row can carry "Full Mark 4 · Fail 1"
	# instead of one opaque concern count.
	monthly = frappe.db.sql(
		"""
		SELECT student, result, COUNT(name) AS entries
		FROM `tabStudent Performance Tracker`
		WHERE date BETWEEN %(first_day)s AND %(last_day)s
			AND category = %(category)s
			AND student IN %(students)s
		GROUP BY student, result
		""",
		{
			"first_day": get_first_day(date_obj),
			"last_day": get_last_day(date_obj),
			"category": category,
			"students": tuple(student_ids),
		},
		as_dict=True,
	)

	monthly_map = {}
	for row in monthly:
		counts = monthly_map.setdefault(row.student, _blank_monthly_counts(category))
		if row.result in counts:
			counts[row.result] += cint(row.entries)

	instead_map = _instead_entries(
		[r.student for r in records if cint(r.skipped)], date_obj, category
	)
	titles.update(
		lesson_titles(
			[
				lesson
				for entries in instead_map.values()
				for e in entries
				for lesson in syllabus_lessons(e["syllabus"])
			]
		)
	)

	result_students = []
	for s in students:
		record = record_map.get(s.name)
		# The setup this student inherits: the most specific row for their
		# gender and group (a Test row is the one Test being graded).
		own_session = pair_sessions.get((s.gender or "", s.group or "")) or session
		counts = monthly_map.get(s.name) or _blank_monthly_counts(category)

		if record and record.result in summary:
			summary[record.result] += 1
		else:
			summary["pending"] += 1

		is_birthday = bool(
			s.date_of_birth
			and s.date_of_birth.month == date_obj.month
			and s.date_of_birth.day == date_obj.day
		)

		# A row that never had its own syllabus shows what the batch was set up to cover.
		# Either way it shows only the subjects the student's group takes; a row
		# saved before the group split keeps its subjects if none would be left.
		row_syllabus = row_syllabus_map.get(record.name) if record else None
		if not row_syllabus:
			row_syllabus = own_session["syllabus"] if own_session else []
		row_syllabus = blocks_for_group(row_syllabus, s.group, group_rules) or row_syllabus

		result_students.append(
			{
				"student_id": s.name,
				"student_name": s.student_name,
				"gender": s.gender,
				"group": s.group or "",
				"image": s.image or "",
				"attendance_status": s.attendance_status,
				"is_birthday": is_birthday,
				"is_temporary": bool(s.attendance_batch_set == 1 and s.current_batch != batch),
				"original_batch": s.current_batch,
				"result": record.result if record else None,
				"skipped": cint(record.skipped) if record else 0,
				"marks_obtained": flt(record.marks_obtained) if record else None,
				"syllabus": row_syllabus,
				"total_questions": cint(record.total_questions)
				if record
				else cint(own_session.total_questions if own_session else 0),
				"total_marks": flt(record.total_marks)
				if record
				else flt(own_session.total_marks if own_session else 0),
				"pass_marks": flt(record.pass_marks)
				if record
				else flt(own_session.pass_marks if own_session else 0),
				"behaviour_reasons": reason_map.get(record.name, []) if record else [],
				"permitted_reasons": permitted_map.get(s.name, []),
				"remarks": (record.remarks if record else "") or "",
				"instead": instead_map.get(s.name, []) if record and cint(record.skipped) else [],
				"monthly_counts": counts,
				"monthly_low": sum(counts.get(r, 0) for r in LOW_RESULTS),
				"monthly_graded": sum(counts.values()),
			}
		)

	return {
		"holiday": None,
		"special_class": day["special_class"],
		"students": result_students,
		"summary": summary,
		"session": session,
		"tests": tests,
		"category": category,
		"config": cfg,
		"results": CATEGORY_RESULTS[category],
		"lesson_titles": titles,
		"group_subjects": group_rules,
		"gender_sessions": gender_sessions,
		"scope_sessions": scope_sessions,
		"total_students": total_students,
		"attendance_marked": attendance_marked,
	}


# ---------------------------------------------------------------------------
# write — batch setup
# ---------------------------------------------------------------------------


@frappe.whitelist()
def save_performance_session(
	standard,
	batch,
	category,
	performance_date,
	syllabus=None,
	subject=None,
	lessons=None,
	portions=None,
	total_questions=None,
	total_marks=None,
	pass_marks=None,
	apply_to_all=0,
	session_name=None,
	gender=None,
	group=None,
):
	"""Store the setup that every student of this batch inherits for the day.

	`gender` (Boys / Girls) stores it for that gender only, overriding the
	whole-batch setup for them — the two do not always share a schedule.
	`group` (11th / 12th, Study / Class / H.W / Behaviour) does the same for
	one Group: Business Maths can study one subject while Computer
	Application studies another.

	`syllabus` is one block per subject the class covered, each with its own
	lessons and portions. `apply_to_all` pushes the new setup onto the rows
	already graded today — without it, only rows saved from now on pick it up.

	For Test, each call is one test: `session_name` edits an existing one,
	leaving it out adds a new one. The same Subject + Lesson + Portion
	combination cannot be added twice for a batch on one day.
	"""
	if not frappe.has_permission("Student Performance Session", "create"):
		frappe.throw("No permission to save the performance setup")

	_validate_category(category)
	_guard_writable(performance_date, standard, batch)
	gender = _gender(gender)
	group = None if is_multi_session(category) else _group(standard, group)

	blocks = parse_syllabus(syllabus, subject, lessons, portions) or []
	validate_syllabus(blocks, standard)

	multi = is_multi_session(category)
	if multi:
		if len(blocks) > 1:
			frappe.throw(
				"A Test covers one subject. Save this one, then add another Test for the next subject.",
				title="One Subject Per Test",
			)
		if not blocks or not blocks[0]["subject"]:
			frappe.throw("Pick the Subject this Test is on.", title="Subject Required")

	date_obj = getdate(performance_date)
	total_marks = flt(total_marks)
	# Half the paper passes unless the teacher typed their own pass mark.
	pass_marks = flt(pass_marks) if pass_marks not in (None, "") else 0
	if total_marks and not pass_marks:
		pass_marks = default_pass_marks(total_marks)

	values = {
		"total_questions": cint(total_questions),
		"total_marks": total_marks,
		"pass_marks": pass_marks,
	}

	if multi:
		existing = (
			_get_session(date_obj, standard, batch, category, session_name, gender)
			if session_name
			else None
		)
		if existing and cint(existing.get("no_session")):
			existing = None
		name = existing.name if existing else None
		if gender:
			_lift_no_test_for(date_obj, standard, batch, category, gender)
		else:
			_delete_no_session_row(date_obj, standard, batch, category)
	else:
		name = _session_name(date_obj, standard, batch, category, gender, group)

	if name and frappe.db.exists("Student Performance Session", name):
		doc = frappe.get_doc("Student Performance Session", name)
	else:
		doc = _new_session_doc(date_obj, standard, batch, category, gender, group)

	old_key = doc.get("test_key")
	doc.update(values)
	# Entering a setup is the teacher saying the session did happen, so it
	# cancels an earlier "No Study / No Test" for the day.
	doc.no_session = 0
	set_syllabus(doc, blocks)
	doc.save()

	updated = 0
	# A Test's combination is what its rows were graded on, so editing it moves
	# every graded row with it, asked or not.
	if cint(apply_to_all) or (multi and old_key and old_key != doc.test_key):
		updated = _apply_session_to_students(doc)

	return {
		"status": "success",
		"session": _session_payload(doc),
		"updated_students": updated,
	}


def _graded_rows(performance_date, standard, batch, category):
	"""The day's graded rows of a batch, with each student's gender and group."""
	return frappe.db.sql(
		"""
		SELECT t.name, s.gender, s.`group`
		FROM `tabStudent Performance Tracker` t
		INNER JOIN `tabStudent` s ON s.name = t.student
		WHERE t.date = %(date)s AND t.category = %(category)s
			AND t.standard = %(standard)s AND t.batch = %(batch)s
		""",
		{"date": getdate(performance_date), "category": category, "standard": standard, "batch": batch},
		as_dict=True,
	)


def _apply_session_to_students(session):
	"""Re-stamp today's already-graded rows with the batch setup.

	Marks above a newly lowered Total Marks are clamped rather than rejected —
	aborting the whole apply because one student's old score no longer fits
	would leave the batch half-updated.
	"""
	cfg = category_config(session.category)
	session_syllabus = doc_syllabus(session)

	if is_multi_session(session.category):
		names = frappe.get_all("Student Performance Tracker", filters={"session": session.name}, pluck="name")
	else:
		# A setup re-stamps only the rows of students it is the setup for: a
		# Boys or a Business Maths setup leaves the other students alone, and
		# the whole batch's leaves alone those with a setup of their own.
		day = _day_scopes(session.date, session.standard, session.batch, session.category)
		names = [
			r.name
			for r in _graded_rows(session.date, session.standard, session.batch, session.category)
			if pick_scope(day, *_student_scope(session.standard, r.gender, r.group)) == session.name
		]

	for name in names:
		doc = frappe.get_doc("Student Performance Tracker", name)
		doc.session = session.name

		if cfg["uses_syllabus"]:
			set_syllabus(doc, session_syllabus)
		if cfg["uses_questions"]:
			doc.total_questions = session.total_questions
		if cfg["uses_marks"]:
			doc.total_marks = session.total_marks
			doc.pass_marks = session.pass_marks
			if session.total_marks and flt(doc.marks_obtained) > flt(session.total_marks):
				doc.marks_obtained = session.total_marks
			# Only re-grade rows that actually carry marks. A row the teacher
			# graded by hand without entering a score must keep that grade —
			# deriving from a blank score would flip every one of them to Fail.
			# A skipped student is left alone: they never sat the paper.
			if flt(doc.marks_obtained) and not doc.skipped:
				derived = derive_test_result(doc.marks_obtained, doc.total_marks, doc.pass_marks)
				if derived:
					doc.result = derived

		doc.save()

	return len(names)


@frappe.whitelist()
def set_no_session(
	standard, batch, category, performance_date, no_session=1, reason=None, gender=None, group=None
):
	"""Record that management planned no Study / Test for this batch on this date.

	It is the counterpart of the per-student skip: one student being excused is a
	skip, the whole batch never sitting it is a day that was never planned. The
	flag lives on the same session row the setup does, so the day carries one
	record either way.

	`gender` (Boys / Girls) sets it for that gender only: 10th B1 Boys may have
	no class on a day 10th B1 Girls do. Without it, it covers every gender that
	has no row of its own for the day.

	`group` (11th / 12th, not Test) sets it for one Group only: Business Maths
	may have no Study on a day Computer Application does. With a gender too, it
	is that gender of that group.
	"""
	if not frappe.has_permission("Student Performance Session", "create"):
		frappe.throw("No permission to change the performance setup")

	_validate_category(category)
	if not category_config(category)["uses_skip"]:
		frappe.throw(f"{category} cannot be marked as not planned.", title="Cannot Skip")

	_guard_writable(performance_date, standard, batch)

	date_obj = getdate(performance_date)
	flag = cint(no_session)
	gender = _gender(gender)
	multi = is_multi_session(category)
	if not multi:
		return _set_no_session_scoped(
			date_obj, standard, batch, category, flag, reason, gender, _group(standard, group)
		)

	# The genders this change speaks for. For a Test only a gender's own "No
	# Test" counts as its own row; a Test it sits does not shield it.
	if gender:
		covered = [gender]
	else:
		own = _own_session_genders(date_obj, standard, batch, category, no_session_only=multi)
		covered = [g for g in GENDERS if g not in own]

	if flag:
		# Results and "nothing was planned" cannot both be true for the day.
		# Refusing is safer than deleting grades somebody already recorded.
		graded = _graded_count(date_obj, standard, batch, category, covered)
		if graded:
			hint = "" if gender else " To mark it for Boys or Girls only, pick the Gender first."
			frappe.throw(
				f"{graded} student(s) of {_scope_label(batch, gender)} already have a {category} "
				f"result on {date_obj}. Clear those first.{hint}",
				title=f"No {category} Not Set",
			)

	name = _session_name(date_obj, standard, batch, category, gender)

	if multi:
		if not flag:
			# The "No Test" row carries nothing else, so undoing it removes it —
			# and a whole-batch one narrows to the gender still without a Test.
			if gender:
				_lift_no_test_for(date_obj, standard, batch, category, gender)
			else:
				_delete_no_session_row(date_obj, standard, batch, category)
			return {"status": "success", "session": None}
		# Nothing was graded (checked above), so the Tests these genders were
		# set to sit were never held — drop them along with the flag going up.
		# A whole-batch Test stays when only one gender is marked: the other
		# gender may still be sitting it.
		for test in _list_tests(date_obj, standard, batch, category):
			if (test.gender in covered) or (not test.gender and not gender):
				frappe.delete_doc("Student Performance Session", test.name)

	if frappe.db.exists("Student Performance Session", name):
		doc = frappe.get_doc("Student Performance Session", name)
	else:
		doc = _new_session_doc(date_obj, standard, batch, category, gender)

	doc.no_session = flag
	doc.no_session_reason = (reason or "").strip() if flag else None
	doc.save()

	return {"status": "success", "session": _session_payload(doc)}


def _set_no_session_scoped(date_obj, standard, batch, category, flag, reason, gender, group):
	""""No Study / No Class / No H.W" for the whole batch, one gender, one
	Group, or one gender of one Group.

	It covers the students this row becomes the most specific one for — so a
	Business Maths "No Study" leaves Computer Application's Study alone."""
	name = _session_name(date_obj, standard, batch, category, gender, group)
	day = _day_scopes(date_obj, standard, batch, category)
	label = _scope_label(batch, gender, group)

	if flag:
		# Results and "nothing was planned" cannot both be true for the day.
		# Refusing is safer than deleting grades somebody already recorded.
		with_row = {**day, (gender, group): name}
		graded = sum(
			1
			for r in _graded_rows(date_obj, standard, batch, category)
			if pick_scope(with_row, *_student_scope(standard, r.gender, r.group)) == name
		)
		if graded:
			hint = ""
			if not gender and not group:
				hint = (
					" If only some students had no "
					f"{category}, pick their Gender or Group first and mark it for them only."
				)
			frappe.throw(
				f"{graded} student(s) of {label} already have a {category} result on "
				f"{date_obj}. Clear those first.{hint}",
				title=f"No {category} Not Set",
			)

	if frappe.db.exists("Student Performance Session", name):
		doc = frappe.get_doc("Student Performance Session", name)
	else:
		doc = _new_session_doc(date_obj, standard, batch, category, gender, group)

	if not flag and (gender or group):
		# Undone: a row with no setup of its own goes away, and these students
		# follow the broader row again — unless that one says "No ..." too, in
		# which case the row stays to say this part of the batch did have it.
		parent = pick_scope({k: v for k, v in day.items() if k != (gender, group)}, gender, group)
		parent_planned_nothing = parent and cint(
			frappe.db.get_value("Student Performance Session", parent, "no_session")
		)
		holds_setup = has_syllabus(doc) or doc.total_marks or doc.total_questions
		if not parent_planned_nothing and not holds_setup:
			if not doc.is_new():
				frappe.delete_doc("Student Performance Session", name)
			return {
				"status": "success",
				"session": _get_session(date_obj, standard, batch, category, gender=gender, group=group),
			}

	doc.no_session = flag
	doc.no_session_reason = (reason or "").strip() if flag else None
	doc.save()

	return {"status": "success", "session": _session_payload(doc)}


@frappe.whitelist()
def clear_performance_session(
	standard, batch, category, performance_date, session_name=None, gender=None, group=None
):
	"""Delete the batch setup for a day. The graded rows keep their own copy.

	A Test with graded rows is refused instead — its rows are only findable
	through it."""
	if not frappe.has_permission("Student Performance Session", "delete"):
		frappe.throw("No permission to clear the performance setup")

	_validate_category(category)
	if is_multi_session(category):
		session = _get_session(performance_date, standard, batch, category, session_name)
		name = session.name if session else None
		if name and frappe.db.count("Student Performance Tracker", {"session": name}):
			frappe.throw(
				"Students are already graded on this Test. Clear their grades first.",
				title="Test Has Grades",
			)
	else:
		name = _session_name(performance_date, standard, batch, category, gender, _group(standard, group))
	if name and frappe.db.exists("Student Performance Session", name):
		frappe.delete_doc("Student Performance Session", name)

	return {"status": "success"}


# ---------------------------------------------------------------------------
# write — per student
# ---------------------------------------------------------------------------


def _apply_values(doc, category, session, values):
	"""Write one payload onto a tracker doc, defaulting from the batch setup."""
	cfg = category_config(category)

	def pick(field):
		"""Explicit value wins, then whatever this row already holds, then the
		batch setup.

		The middle step is what makes a per-student override stick: re-tapping a
		grade button sends no marks or totals, and falling straight through to
		the batch setup would silently undo the manual change.
		"""
		if values.get(field) not in (None, ""):
			return values[field]
		current = doc.get(field)
		if current not in (None, "", 0):
			return current
		if session:
			return session.get(field)
		return None

	if cfg["uses_syllabus"]:
		# The same precedence for the syllabus, but child tables need the "was it
		# sent at all" test doing by hand — an empty list is a real instruction to
		# clear what the row holds. Re-tapping a grade sends nothing, so a
		# per-student syllabus survives it.
		if is_multi_session(category):
			# A Test row always carries its Test's combination — that is what
			# the student was scored on.
			set_syllabus(doc, session.get("syllabus") or [])
		elif values.get("syllabus") is not None:
			set_syllabus(doc, values["syllabus"])
		elif not has_syllabus(doc) and session:
			set_syllabus(doc, session.get("syllabus") or [])

	if cfg["uses_questions"]:
		doc.total_questions = cint(pick("total_questions"))
	if cfg["uses_marks"]:
		doc.total_marks = flt(pick("total_marks"))
		doc.pass_marks = flt(pick("pass_marks"))
		if values.get("marks_obtained") is not None:
			doc.marks_obtained = flt(values["marks_obtained"])

	if cfg["uses_reasons"] and values.get("result") in REASON_REQUIRED_RESULTS:
		doc.behaviour_reasons = []
		for reason in _parse_list(values.get("behaviour_reasons")):
			doc.append("behaviour_reasons", {"behaviour_reason": reason})

	if values.get("remarks") is not None:
		doc.remarks = values["remarks"]

	doc.result = values["result"]
	doc.skipped = 1 if values["result"] == SKIP_RESULT else 0
	doc.session = session.name if session else None


def _upsert_tracker(student, performance_date, category, session, values, standard=None, batch=None):
	"""Create or update the single row for this student+date+category (+Test).

	The document name is deterministic, so two teachers saving the same student
	at once collide on the primary key instead of writing two rows: the loser
	rolls back its insert and updates the winner's row.
	"""
	date_obj = getdate(performance_date)
	filters = _row_filters(student, date_obj, category, session)

	name = frappe.db.get_value("Student Performance Tracker", filters, "name")
	if name:
		doc = frappe.get_doc("Student Performance Tracker", name)
		_apply_values(doc, category, session, values)
		doc.save()
		return doc

	doc = frappe.new_doc("Student Performance Tracker")
	doc.student = student
	doc.date = date_obj
	doc.category = category
	doc.standard = standard
	doc.batch = batch
	_apply_values(doc, category, session, values)

	save_point = "perf_upsert"
	frappe.db.savepoint(save_point)
	try:
		doc.insert()
		return doc
	except frappe.DuplicateEntryError:
		frappe.db.rollback(save_point=save_point)

	name = frappe.db.get_value("Student Performance Tracker", filters, "name")
	if not name:
		frappe.throw(
			f"Could not save {category} performance for {student} on {date_obj}.",
			title="Performance Not Saved",
		)

	doc = frappe.get_doc("Student Performance Tracker", name)
	_apply_values(doc, category, session, values)
	doc.save()
	return doc


def _monthly_stats(student, performance_date, category):
	"""This month's tally per grade for one student, for the row's stat chips."""
	date_obj = getdate(performance_date)
	rows = frappe.db.sql(
		"""
		SELECT result, COUNT(name) AS entries
		FROM `tabStudent Performance Tracker`
		WHERE date BETWEEN %(first_day)s AND %(last_day)s
			AND category = %(category)s AND student = %(student)s
		GROUP BY result
		""",
		{
			"first_day": get_first_day(date_obj),
			"last_day": get_last_day(date_obj),
			"category": category,
			"student": student,
		},
		as_dict=True,
	)

	counts = _blank_monthly_counts(category)
	for row in rows:
		if row.result in counts:
			counts[row.result] += cint(row.entries)

	return {
		"monthly_counts": counts,
		"monthly_low": sum(counts.get(r, 0) for r in LOW_RESULTS),
		"monthly_graded": sum(counts.values()),
	}


@frappe.whitelist()
def save_student_performance(
	student,
	performance_date,
	category,
	result=None,
	marks_obtained=None,
	behaviour_reasons=None,
	remarks=None,
	syllabus=None,
	subject=None,
	lessons=None,
	portions=None,
	total_questions=None,
	total_marks=None,
	pass_marks=None,
	skipped=None,
	standard=None,
	batch=None,
	session_name=None,
):
	_validate_category(category)

	stu = frappe.db.get_value(
		"Student",
		student,
		["name", "standard", "gender", "group", "current_batch", "attendance_batch", "attendance_batch_set"],
		as_dict=True,
	)
	if not stu:
		frappe.throw(f"Student {student} not found")

	standard = standard or stu.standard
	batch = batch or _student_batch_on(stu, performance_date)

	_guard_writable(performance_date, standard, batch)

	if not _is_present(student, performance_date):
		frappe.throw(
			f"{stu.name} is not marked Present on {getdate(performance_date)}. "
			"Mark attendance first — performance is only recorded for students who attended.",
			title="Student Not Present",
		)

	session = _get_session(
		performance_date, standard, batch, category, session_name, stu.gender, stu.group
	)
	_guard_session_planned(session, category, performance_date)
	_require_test(session, category)
	cfg = category_config(category)

	# Numbers arrive over HTTP as strings; a cleared input arrives as "".
	marks_obtained = flt(marks_obtained) if marks_obtained not in (None, "") else None

	if cint(skipped):
		# An excused student is graded Skipped whatever else was sent, and the
		# marks are dropped — there is no paper to score.
		if not cfg["uses_skip"]:
			frappe.throw(f"{category} cannot be skipped.", title="Cannot Skip")
		result = SKIP_RESULT
		marks_obtained = None

	if result == SKIP_RESULT and not (remarks or "").strip():
		frappe.throw(
			"Remarks are required when a student skips — say why they were excused.",
			title="Remarks Required",
		)

	# A test row saved with marks but no explicit grade is graded from the marks;
	# tapping a grade button still overrides whatever the marks imply.
	if cfg["uses_marks"] and marks_obtained is not None and not result:
		against_total = total_marks if total_marks is not None else (session.total_marks if session else 0)
		against_pass = pass_marks if pass_marks is not None else (session.pass_marks if session else 0)
		result = derive_test_result(marks_obtained, against_total, against_pass)

		if not result:
			# Nothing to grade against — say which knob is missing rather than
			# letting _validate_result complain about a blank result.
			frappe.throw(
				f"Set Total Marks for this {category} before entering a student's marks — "
				"there is nothing to grade against yet.",
				title="Total Marks Not Set",
			)

	_validate_result(category, result)

	blocks = parse_syllabus(syllabus, subject, lessons, portions)
	if blocks is not None:
		validate_syllabus(blocks, standard)

	values = {
		"result": result,
		"marks_obtained": marks_obtained,
		"behaviour_reasons": behaviour_reasons,
		"remarks": remarks,
		"syllabus": blocks,
		"total_questions": total_questions,
		"total_marks": total_marks,
		"pass_marks": pass_marks,
	}

	doc = _upsert_tracker(student, performance_date, category, session, values, standard, batch)

	return {
		"status": "success",
		"name": doc.name,
		"result": doc.result,
		"skipped": cint(doc.skipped),
		"marks_obtained": flt(doc.marks_obtained),
		"remarks": doc.remarks or "",
		"behaviour_reasons": [r.behaviour_reason for r in (doc.behaviour_reasons or [])],
		"syllabus": doc_syllabus(doc),
		"session": doc.session,
		**_monthly_stats(student, performance_date, category),
	}


@frappe.whitelist()
def clear_student_performance(
	student, performance_date, category, standard=None, batch=None, session_name=None
):
	"""Drop one student's grade for a day, putting the row back to Pending.

	Un-ticking "Skip Test / Study" has to land somewhere, and the honest place is
	nowhere: the student is simply not graded yet.
	"""
	_validate_category(category)

	if not frappe.has_permission("Student Performance Tracker", "delete"):
		frappe.throw("No permission to clear performance records")

	stu = frappe.db.get_value(
		"Student",
		student,
		["name", "standard", "gender", "group", "current_batch", "attendance_batch", "attendance_batch_set"],
		as_dict=True,
	)
	if not stu:
		frappe.throw(f"Student {student} not found")

	standard = standard or stu.standard
	batch = batch or _student_batch_on(stu, performance_date)
	_guard_writable(performance_date, standard, batch)

	session = _get_session(
		performance_date, standard, batch, category, session_name, stu.gender, stu.group
	)
	_require_test(session, category)
	name = frappe.db.get_value(
		"Student Performance Tracker",
		_row_filters(student, performance_date, category, session),
		"name",
	)
	if name:
		frappe.delete_doc("Student Performance Tracker", name, ignore_permissions=False)

	return {
		"status": "success",
		"cleared": bool(name),
		**_monthly_stats(student, performance_date, category),
	}


# What a skipped student can be recorded as having done instead.
INSTEAD_CATEGORIES = ["Study", "Test"]


def _instead_options(category, standard):
	"""The categories a skip of `category` can point at. Itself only when the
	day can hold several of it — a skipped Test can be another Test sat."""
	offered = categories_for_standard(standard)
	return [
		c
		for c in INSTEAD_CATEGORIES
		if c in offered and (c != category or is_multi_session(category))
	]


def _instead_remarks_prefix(category):
	"""How the row saved in place of a skipped `category` is told apart."""
	return f"In place of {category}:"


def _instead_entries(student_ids, performance_date, category):
	"""What each skipped student did in place of `category` that day — the
	Study or Test rows the skip modal saved — keyed by student."""
	if not student_ids:
		return {}
	rows = frappe.db.sql(
		"""
		SELECT `name`, `student`, `category`, `result`, `marks_obtained`, `total_marks`
		FROM `tabStudent Performance Tracker`
		WHERE date = %(date)s AND student IN %(students)s AND category IN %(categories)s
			AND IFNULL(skipped, 0) = 0 AND remarks LIKE %(prefix)s
		ORDER BY creation ASC
		""",
		{
			"date": getdate(performance_date),
			"students": tuple(student_ids),
			"categories": tuple(INSTEAD_CATEGORIES),
			"prefix": _instead_remarks_prefix(category) + "%",
		},
		as_dict=True,
	)
	syllabus = syllabus_of("Student Performance Tracker", [r.name for r in rows])
	out = {}
	for r in rows:
		out.setdefault(r.student, []).append(
			{
				"category": r.category,
				"result": r.result,
				"marks_obtained": flt(r.marks_obtained) if r.marks_obtained is not None else None,
				"total_marks": flt(r.total_marks),
				"syllabus": syllabus.get(r.name, []),
			}
		)
	return out


@frappe.whitelist()
def get_student_entry(
	student,
	performance_date,
	category,
	standard=None,
	batch=None,
	session_name=None,
	exclude_session=None,
):
	"""One student's row for a day in some other category, for the skip modal.

	Falls back to that category's batch setup, so a Test the student sat instead
	opens on the day's Total Marks rather than a blank paper. `exclude_session`
	leaves out the Test being skipped when the student sat another one.
	"""
	_validate_category(category)

	stu = frappe.db.get_value(
		"Student",
		student,
		["name", "standard", "gender", "group", "current_batch", "attendance_batch", "attendance_batch_set"],
		as_dict=True,
	)
	if not stu:
		frappe.throw(f"Student {student} not found")

	standard = standard or stu.standard
	batch = batch or _student_batch_on(stu, performance_date)

	# A Test sat instead has to be one of the day's Tests — the modal lists them
	# and opens on the first unless one is picked.
	tests = []
	if is_multi_session(category):
		tests = _list_tests(performance_date, standard, batch, category, stu.gender)
		if exclude_session:
			tests = [t for t in tests if t.name != exclude_session]
		if session_name not in {t.name for t in tests}:
			session_name = tests[0].name if tests else None
	session = _get_session(
		performance_date, standard, batch, category, session_name, stu.gender, stu.group
	)

	name = None
	if session or not is_multi_session(category):
		name = frappe.db.get_value(
			"Student Performance Tracker",
			_row_filters(student, performance_date, category, session),
			"name",
		)
	if name:
		doc = frappe.get_doc("Student Performance Tracker", name)
		return {
			"exists": True,
			"result": doc.result,
			"skipped": cint(doc.skipped),
			"syllabus": doc_syllabus(doc),
			"total_marks": flt(doc.total_marks),
			"pass_marks": flt(doc.pass_marks),
			"marks_obtained": flt(doc.marks_obtained),
			"no_session": cint(session.get("no_session")) if session else 0,
			"tests": tests,
			"session_name": session.name if session else None,
		}

	return {
		"exists": False,
		"result": None,
		"skipped": 0,
		"syllabus": session.get("syllabus") if session else [],
		"total_marks": flt(session.get("total_marks")) if session else 0,
		"pass_marks": flt(session.get("pass_marks")) if session else 0,
		"marks_obtained": None,
		"no_session": cint(session.get("no_session")) if session else 0,
		"tests": tests,
		"session_name": session.name if session else None,
	}


@frappe.whitelist()
def skip_student_performance(
	student,
	performance_date,
	category,
	remarks,
	syllabus=None,
	subject=None,
	lessons=None,
	portions=None,
	instead_category=None,
	instead_result=None,
	instead_marks_obtained=None,
	instead_total_marks=None,
	standard=None,
	batch=None,
	session_name=None,
	instead_session_name=None,
):
	"""Skip one student out of `category`, and optionally record what they did
	instead — a Study grade or a Test score — in that category's own row.

	Both writes share the request's transaction, so a bad Test score never
	leaves a skip behind without the entry it was meant to explain.
	"""
	res = save_student_performance(
		student,
		performance_date,
		category,
		skipped=1,
		remarks=remarks,
		syllabus=syllabus,
		subject=subject,
		lessons=lessons,
		portions=portions,
		standard=standard,
		batch=batch,
		session_name=session_name,
	)

	if not instead_category:
		return res

	standard = standard or frappe.db.get_value("Student", student, "standard")
	if instead_category not in _instead_options(category, standard):
		frappe.throw(
			f"{instead_category} cannot be recorded in place of {category}.",
			title="Invalid Choice",
		)

	if instead_category == category and instead_session_name in (None, "", session_name):
		frappe.throw(
			f"Pick another {category} — the student cannot sit the one they skipped.",
			title="Invalid Choice",
		)

	instead_cfg = category_config(instead_category)
	if instead_total_marks in (None, "") or not instead_cfg["uses_marks"]:
		instead_total_marks = None
	has_marks = instead_marks_obtained not in (None, "")
	if instead_cfg["uses_marks"]:
		if not has_marks and not instead_result:
			frappe.throw(
				f"Enter the marks {instead_category} was scored at, or pick a grade.",
				title="Marks Required",
			)
	elif not instead_result:
		frappe.throw(f"Pick a {instead_category} grade.", title="Grade Required")

	instead = save_student_performance(
		student,
		performance_date,
		instead_category,
		result=instead_result or None,
		marks_obtained=instead_marks_obtained if instead_cfg["uses_marks"] else None,
		total_marks=instead_total_marks,
		pass_marks=default_pass_marks(instead_total_marks) if instead_total_marks else None,
		remarks=f"{_instead_remarks_prefix(category)} {remarks.strip()}",
		syllabus=syllabus,
		subject=subject,
		lessons=lessons,
		portions=portions,
		standard=standard,
		batch=batch,
		session_name=instead_session_name,
	)
	res["instead"] = {
		"category": instead_category,
		"result": instead["result"],
		"marks_obtained": instead["marks_obtained"],
		"total_marks": flt(frappe.db.get_value("Student Performance Tracker", instead["name"], "total_marks")),
		"syllabus": instead["syllabus"],
	}
	return res


@frappe.whitelist()
def save_bulk_performance(
	students,
	standard,
	batch,
	performance_date,
	category,
	result,
	behaviour_reasons=None,
	marks_obtained=None,
	remarks=None,
	session_name=None,
):
	_validate_category(category)
	_validate_result(category, result)
	_guard_writable(performance_date, standard, batch)

	if result == SKIP_RESULT and not (remarks or "").strip():
		frappe.throw(
			"Remarks are required when students skip — say why they were excused.",
			title="Remarks Required",
		)

	students = _parse_list(students)
	if not students:
		frappe.throw("No students selected")

	date_obj = getdate(performance_date)

	# One query instead of one per student: anyone missing from this set was not
	# marked Present and is skipped rather than silently graded.
	present = set(
		frappe.get_all(
			"Student Attendance",
			filters={
				"student": ["in", students],
				"attendance_date": date_obj,
				"status": ["in", PRESENT_STATUSES],
			},
			pluck="student",
		)
	)

	# Boys and Girls, and the Groups of 11th / 12th, can follow different
	# setups, so each is checked against its own before anyone is graded.
	scopes = {
		name: (gender or None, group or None)
		for name, gender, group in frappe.get_all(
			"Student",
			filters={"name": ["in", students]},
			fields=["name", "gender", "group"],
			as_list=True,
		)
	}
	sessions = {}
	for scope in {scopes.get(st, (None, None)) for st in students if st in present}:
		sessions[scope] = _get_session(date_obj, standard, batch, category, session_name, *scope)
		_guard_session_planned(sessions[scope], category, date_obj)
		_require_test(sessions[scope], category)
	values = {
		"result": result,
		"marks_obtained": marks_obtained,
		"behaviour_reasons": behaviour_reasons,
		"remarks": remarks,
	}

	saved, skipped_students = [], []
	for student in students:
		if student not in present:
			skipped_students.append(student)
			continue
		session = sessions[scopes.get(student, (None, None))]
		_upsert_tracker(student, date_obj, category, session, values, standard, batch)
		saved.append(student)

	return {
		"status": "success",
		"count": len(saved),
		"saved": saved,
		"skipped": skipped_students,
	}


@frappe.whitelist()
def add_behaviour_reason(reason_name, severity="Both", description=None):
	"""Add to the Behaviour Reason master straight from the PWA.

	Teachers hit a reason the master does not cover mid-session; without this
	they would have to leave for the desk and lose the marking they were doing.
	"""
	if not frappe.has_permission("Behaviour Reason", "create"):
		frappe.throw("No permission to add a behaviour reason")

	reason_name = (reason_name or "").strip()
	if not reason_name:
		frappe.throw("Reason cannot be blank")

	existing = frappe.db.get_value(
		"Behaviour Reason", {"reason_name": reason_name}, ["name", "reason_name", "severity"], as_dict=True
	)
	if existing:
		return existing

	doc = frappe.get_doc(
		{
			"doctype": "Behaviour Reason",
			"reason_name": reason_name,
			"severity": severity if severity in ("Both", "Discipline", "Critical") else "Both",
			"description": description,
		}
	).insert()

	return {"name": doc.name, "reason_name": doc.reason_name, "severity": doc.severity}


@frappe.whitelist()
def add_subject(subject_name, standard):
	"""Add a subject for this standard straight from the PWA, for the same reason
	as `add_lesson`: a class on a subject the master does not offer yet should
	not send the teacher off the screen mid-marking.

	A subject already in the master is reused — if it is not offered to this
	standard yet, the standard is added to its Standard Applicable list."""
	subject_name = (subject_name or "").strip()
	if not subject_name:
		frappe.throw("Subject cannot be blank")
	if not standard:
		frappe.throw("Pick the Standard the subject is taught in first.")

	if frappe.db.exists("Subject", subject_name):
		if subject_name in subjects_for_standard(standard):
			return subject_name
		if not frappe.has_permission("Subject", "write"):
			frappe.throw("No permission to add a subject")
		doc = frappe.get_doc("Subject", subject_name)
		doc.append("standard_applicable", {"standard": standard})
		doc.save()
		return doc.name

	if not frappe.has_permission("Subject", "create"):
		frappe.throw("No permission to add a subject")

	doc = frappe.get_doc(
		{
			"doctype": "Subject",
			"subject_name": subject_name,
			"standard_applicable": [{"standard": standard}],
		}
	).insert()

	return doc.name


@frappe.whitelist()
def add_lesson(lesson_name, subject, standard, lesson_order=None):
	"""Add to the Lesson master straight from the PWA, for the same reason
	`add_behaviour_reason` exists: the lesson taught today is often not in the
	master yet, and leaving the screen loses the marking in progress."""
	if not frappe.has_permission("Lesson", "create"):
		frappe.throw("No permission to add a lesson")

	lesson_name = (lesson_name or "").strip()
	if not lesson_name:
		frappe.throw("Lesson cannot be blank")
	if not subject or not standard:
		frappe.throw("Pick the Subject and Standard the lesson belongs to first.")

	validate_subject(subject, standard)

	name = lesson_docname(lesson_name, subject, standard)
	if frappe.db.exists("Lesson", name):
		return frappe.db.get_value(
			"Lesson", name, ["name", "lesson_name", "subject", "standard"], as_dict=True
		)

	doc = frappe.get_doc(
		{
			"doctype": "Lesson",
			"lesson_name": lesson_name,
			"subject": subject,
			"standard": standard,
			"lesson_order": cint(lesson_order),
		}
	).insert()

	return {
		"name": doc.name,
		"lesson_name": doc.lesson_name,
		"subject": doc.subject,
		"standard": doc.standard,
	}


@frappe.whitelist()
def add_portion(portion_name, portion_order=None):
	"""Add to the shared Portion master from the PWA."""
	if not frappe.has_permission("Portion", "create"):
		frappe.throw("No permission to add a portion")

	portion_name = (portion_name or "").strip()
	if not portion_name:
		frappe.throw("Portion cannot be blank")

	if frappe.db.exists("Portion", portion_name):
		return frappe.db.get_value(
			"Portion", portion_name, ["name", "portion_name", "portion_order"], as_dict=True
		)

	doc = frappe.get_doc(
		{
			"doctype": "Portion",
			"portion_name": portion_name,
			"portion_order": cint(portion_order),
		}
	).insert()

	return {
		"name": doc.name,
		"portion_name": doc.portion_name,
		"portion_order": doc.portion_order,
	}
