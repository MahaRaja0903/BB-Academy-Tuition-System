app_name = "bb_tution_management"
app_title = "Bb Tution Management"
app_publisher = "Maha Raja "
app_description = "This app is used for the Black Building Academy Tution Fees Management "
app_email = "vijaymaharajan38@gmail.com"
app_license = "mit"

# Apps
# ------------------

# required_apps = []

# Each item in the list will be shown as an app in the apps page
# add_to_apps_screen = [
# 	{
# 		"name": "bb_tution_management",
# 		"logo": "/assets/bb_tution_management/logo.png",
# 		"title": "Bb Tution Management",
# 		"route": "/bb_tution_management",
# 		"has_permission": "bb_tution_management.api.permission.has_app_permission"
# 	}
# ]

# Includes in <head>
# ------------------

# include js, css files in header of desk.html
app_include_css = "/assets/bb_tution_management/css/bb_tution_management.css"
app_include_js = "/assets/bb_tution_management/js/bb_tution_management.js"

# include js, css files in header of web template
web_include_css = "/assets/bb_tution_management/css/bb_tution_management.css"
web_include_js = "/assets/bb_tution_management/js/bb_tution_management.js"

# include custom scss in every website theme (without file extension ".scss")
# website_theme_scss = "bb_tution_management/public/scss/website"

# include js, css files in header of web form
# webform_include_js = {"doctype": "public/js/doctype.js"}
# webform_include_css = {"doctype": "public/css/doctype.css"}

# include js in page
# page_js = {"page" : "public/js/file.js"}

# include js in doctype views
# doctype_js = {"doctype" : "public/js/doctype.js"}
# doctype_list_js = {"doctype" : "public/js/doctype_list.js"}
# doctype_tree_js = {"doctype" : "public/js/doctype_tree.js"}
# doctype_calendar_js = {"doctype" : "public/js/doctype_calendar.js"}

# Svg Icons
# ------------------
# include app icons in desk
# app_include_icons = "bb_tution_management/public/icons.svg"

# Home Pages
# ----------

# application home page (will override Website Settings)
# home_page = "login"

# website user home page (by Role)
# role_home_page = {
# 	"Role": "home_page"
# }

# Generators
# ----------

# automatically create page for each record of this doctype
# website_generators = ["Web Page"]

# Jinja
# ----------

# add methods and filters to jinja environment
# jinja = {
# 	"methods": "bb_tution_management.utils.jinja_methods",
# 	"filters": "bb_tution_management.utils.jinja_filters"
# }

# Installation
# ------------

# before_install = "bb_tution_management.install.before_install"
# after_install = "bb_tution_management.install.after_install"
after_migrate = "bb_tution_management.bb_academy.setup.setup_bb_academy"


# Uninstallation
# ------------

# before_uninstall = "bb_tution_management.uninstall.before_uninstall"
# after_uninstall = "bb_tution_management.uninstall.after_uninstall"

# Integration Setup
# ------------------
# To set up dependencies/integrations with other apps
# Name of the app being installed is passed as an argument

# before_app_install = "bb_tution_management.utils.before_app_install"
# after_app_install = "bb_tution_management.utils.after_app_install"

# Integration Cleanup
# -------------------
# To clean up dependencies/integrations with other apps
# Name of the app being uninstalled is passed as an argument

# before_app_uninstall = "bb_tution_management.utils.before_app_uninstall"
# after_app_uninstall = "bb_tution_management.utils.after_app_uninstall"

# Desk Notifications
# ------------------
# See frappe.core.notifications.get_notification_config

# notification_config = "bb_tution_management.notifications.get_notification_config"

# Permissions
# -----------
# Permissions evaluated in scripted ways

# permission_query_conditions = {
# 	"Event": "frappe.desk.doctype.event.event.get_permission_query_conditions",
# }
#
# has_permission = {
# 	"Event": "frappe.desk.doctype.event.event.has_permission",
# }

# DocType Class
# ---------------
# Override standard doctype classes

# override_doctype_class = {
# 	"ToDo": "custom_app.overrides.CustomToDo"
# }

# Document Events
# ---------------
# Hook on document methods and events

# A graded mistake has to move the student's monthly follow-up record with it,
# whether it was entered from the Performance Manager, the desk, or a bulk save.
# Hanging it off the tracker rather than off each save path means no caller can
# forget it.
doc_events = {
	"Student Performance Tracker": {
		"after_insert": "bb_tution_management.bb_academy.mistakes.sync_from_tracker",
		"on_update": "bb_tution_management.bb_academy.mistakes.sync_from_tracker",
		"after_delete": "bb_tution_management.bb_academy.mistakes.sync_from_tracker",
	},
	# frappe_whatsapp's record of each API send -> WhatsApp Message Log
	"WhatsApp Message": {
		"on_update": "bb_tution_management.bb_academy.doctype.whatsapp_message_log.whatsapp_message_log.sync_from_whatsapp_message",
	},
}

# doc_events = {
# 	"*": {
# 		"on_update": "method",
# 		"on_cancel": "method",
# 		"on_trash": "method"
# 	}
# }

# Scheduled Tasks
# ---------------

scheduler_events = {
	"cron": {
		# Every minute: end each class at its timetable end time, unless staff
		# marked it Extended (class_session.auto_end_due_classes).
		"* * * * *": [
			"bb_tution_management.bb_academy.class_session.auto_end_due_classes",
		],
		# One-off: 5:30 PM IST on 23 Sep 2026 only (see missing_details.SEND_ON)
		"30 17 23 9 *": [
			"bb_tution_management.bb_academy.missing_details.send_scheduled",
		],
		# 12:00 PM daily: WhatsApp fee reminder to students due yesterday (fee_reminder.py)
		"0 12 * * *": [
			"bb_tution_management.bb_academy.fee_reminder.send_scheduled",
		],
	},
	"hourly": [
		# Razorpay payments the app never confirmed -> Fee Invoice (online_fee_payment.py)
		"bb_tution_management.bb_academy.online_fee_payment.reconcile_pending",
	],
	"daily": [
		"bb_tution_management.bb_academy.doctype.student.student.check_attendance_batch_expiry",
		# Self-heal: doc_events keep the records live, this catches anything
		# written around them (imports, patches, direct SQL).
		"bb_tution_management.bb_academy.mistakes.sync_current_month",
	],
	"monthly": [
		# "bb_tution_management.bb_academy.doctype.fee_invoice.fee_invoice.auto_generate_monthly_invoices"
	]
}

# Testing
# -------

# before_tests = "bb_tution_management.install.before_tests"

# Overriding Methods
# ------------------------------
#
# override_whitelisted_methods = {
# 	"frappe.desk.doctype.event.event.get_events": "bb_tution_management.event.get_events"
# }
#
# each overriding function accepts a `data` argument;
# generated from the base implementation of the doctype dashboard,
# along with any modifications made in other Frappe apps
# override_doctype_dashboards = {
# 	"Task": "bb_tution_management.task.get_dashboard_data"
# }

# exempt linked doctypes from being automatically cancelled
#
# auto_cancel_exempted_doctypes = ["Auto Repeat"]

# Ignore links to specified DocTypes when deleting documents
# -----------------------------------------------------------

# ignore_links_on_delete = ["Communication", "ToDo"]
ignore_links_on_delete = ["Student Behaviour Reason Item"]

# Request Events
# ----------------
# before_request = ["bb_tution_management.utils.before_request"]
# after_request = ["bb_tution_management.utils.after_request"]

# Job Events
# ----------
# before_job = ["bb_tution_management.utils.before_job"]
# after_job = ["bb_tution_management.utils.after_job"]

# User Data Protection
# --------------------

# user_data_fields = [
# 	{
# 		"doctype": "{doctype_1}",
# 		"filter_by": "{filter_by}",
# 		"redact_fields": ["{field_1}", "{field_2}"],
# 		"partial": 1,
# 	},
# 	{
# 		"doctype": "{doctype_2}",
# 		"filter_by": "{filter_by}",
# 		"partial": 1,
# 	},
# 	{
# 		"doctype": "{doctype_3}",
# 		"strict": False,
# 	},
# 	{
# 		"doctype": "{doctype_4}"
# 	}
# ]

# Authentication and authorization
# --------------------------------

# auth_hooks = [
# 	"bb_tution_management.auth.validate"
# ]

# Automatically update python controller files with type annotations for this app.
# export_python_type_annotations = True

# default_log_clearing_doctypes = {
# 	"Logging DocType Name": 30  # days to retain logs
# }


# No Workspace fixture. The BB Academy workspace is a standard one, defined
# once at bb_academy/workspace/bb_academy/bb_academy.json and synced from there
# on migrate. It used to be exported as a fixture as well, and because fixtures
# are applied *after* the module sync, that stale copy silently stamped over the
# real definition on every migrate -- which is how the Attendance cards kept
# disappearing from the workspace. Don't re-add it.

website_route_rules = [
	{'from_route': '/attendance_manager/<path:app_path>', 'to_route': 'attendance_manager'},
]

# "/me" is served by bb_tution_management/www/me.html — a module chooser that
# replaces Frappe's stock "My Account" page. Keep short aliases pointing at it.
website_redirects = [
    {"source": "/modules", "target": "/me"},
    {"source": "/module-selection", "target": "/me"},
    # The Student Location Map is a desk page, so it really lives at
    # /app/student-location-map. This keeps the short /student-location-map
    # URL working for anyone who bookmarks or is sent the plain route.
    {"source": "/student-location-map", "target": "/app/student-location-map"},
]

# Set default home page after login
boot_session = "bb_tution_management.boot.boot_session"