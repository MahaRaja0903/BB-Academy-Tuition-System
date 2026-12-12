"""Read-only masters for the BB Schedule app (bb_schedular).

bb_schedular keeps no copy of this data: it reads standards, subjects, batches, lessons and
portions from here on every (cached) request. While the two apps are on different sites it
calls over HTTP with an API key / secret of a user on this site:

    POST https://bbacademy.dreamtechsolution.com/api/method/bb_tution_management.schedule_api.get_masters
    Authorization: token <api_key>:<api_secret>

Once both apps are on one site it calls ``build_masters`` directly.
That user needs read access to Standard, Subject, Lesson, Portion, Batch and Student.
"""

import frappe
from frappe import _

DOCTYPES = ("Standard", "Subject", "Lesson", "Portion", "Batch", "Student")
GENDERS = ("Boys", "Girls")


def _check_access():
	if frappe.session.user == "Guest":
		raise frappe.AuthenticationError(_("Login required"))
	for doctype in DOCTYPES:
		if not frappe.has_permission(doctype, "read"):
			raise frappe.PermissionError(_("No read permission on {0}").format(doctype))


@frappe.whitelist(methods=["GET", "POST"])
def get_masters() -> dict:
	"""Everything the schedule needs to plan and track classes.

	- standards: active standards with the subjects taught in each
	  (Subject.standard_applicable plus subjects that have lessons for the standard)
	- batches: each standard + Batch + gender that has active students, the unit a
	  weekly plan is made for; ``name`` is "STANDARD|BATCH|GENDER"
	- lessons: active lessons, each with ``portions``: the portions that subject uses in
	  performance records (all active portions when it has none yet)
	"""
	_check_access()
	return build_masters()


def build_masters() -> dict:
	"""``get_masters`` without the permission check, for callers on the same site."""

	standards = frappe.get_all(
		"Standard",
		filters={"is_active": 1},
		fields=["name", "group", "academic_order"],
		order_by="academic_order asc, name asc",
	)
	std_names = {s.name for s in standards}

	lessons = frappe.get_all(
		"Lesson",
		filters={"disabled": 0, "standard": ("in", list(std_names) or [""])},
		fields=["name", "lesson_name", "standard", "subject", "lesson_order"],
		order_by="standard asc, subject asc, lesson_order asc, creation asc",
	)

	taught: dict[str, set] = {}
	for row in frappe.get_all(
		"Standard Detail",
		filters={"parenttype": "Subject", "parentfield": "standard_applicable"},
		fields=["parent", "standard"],
	):
		taught.setdefault(row.standard, set()).add(row.parent)
	for l in lessons:
		taught.setdefault(l.standard, set()).add(l.subject)
	for s in standards:
		s["subjects"] = sorted(taught.get(s.name, ()))

	portions = frappe.get_all(
		"Portion", filters={"disabled": 0}, fields=["name"], order_by="portion_order asc, name asc", pluck="name"
	)
	order = {p: i for i, p in enumerate(portions)}
	used: dict[str, set] = {}
	for row in frappe.db.sql(
		"""select distinct subject, `portion` from `tabPortion Item`
		where ifnull(subject, '') != '' and ifnull(`portion`, '') != ''""",
		as_dict=True,
	):
		if row.portion in order:
			used.setdefault(row.subject, set()).add(row.portion)
	subject_portions = {s: sorted(p, key=order.get) for s, p in used.items()}

	batch_order = {
		b.name: b.display_order
		for b in frappe.get_all("Batch", filters={"is_active": 1}, fields=["name", "display_order"])
	}
	groups = frappe.db.sql(
		"""select standard, current_batch as batch, gender, count(*) as students
		from tabStudent
		where status = 'Active' and ifnull(current_batch, '') != '' and gender in %(genders)s
		group by standard, current_batch, gender""",
		{"genders": GENDERS},
		as_dict=True,
	)
	std_order = {s.name: i for i, s in enumerate(standards)}
	batches = [
		{
			"name": f"{g.standard}|{g.batch}|{g.gender}",
			"standard": g.standard,
			"batch_name": g.batch,
			"gender": g.gender,
			"students": g.students,
		}
		for g in groups
		if g.standard in std_names and g.batch in batch_order
	]
	batches.sort(key=lambda b: (std_order[b["standard"]], batch_order[b["batch_name"]] or 0, b["batch_name"], b["gender"]))

	return {
		"standards": standards,
		"subjects": sorted({s for subjects in taught.values() for s in subjects}),
		"batches": batches,
		"lessons": [
			{
				"name": l.name,
				"title": (l.lesson_name or l.name).strip(),
				"standard": l.standard,
				"subject": l.subject,
				"order": l.lesson_order or 0,
				"portions": subject_portions.get(l.subject) or portions,
			}
			for l in lessons
		],
		"portions": portions,
	}
