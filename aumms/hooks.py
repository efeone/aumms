
app_name = "aumms"
app_title = "AuMMS"
app_publisher = "efeone"
app_description = "AuMMS is an Frappe App to facilitate the Operations in Gold Manufacturing"
app_email = "info@efeone.com"
app_license = "MIT"

# Includes in <head>
# ------------------

# include js, css files in header of desk.html
# app_include_css = "/assets/aumms/css/aumms.css"
# app_include_js = "/assets/aumms/js/aumms.js"

# include js, css files in header of web template
# web_include_css = "/assets/aumms/css/aumms.css"
# web_include_js = "/assets/aumms/js/aumms.js"

# include custom scss in every website theme (without file extension ".scss")
# website_theme_scss = "aumms/public/scss/website"

# include js, css files in header of web form
# webform_include_js = {"doctype": "public/js/doctype.js"}
# webform_include_css = {"doctype": "public/css/doctype.css"}

# include js in page
# page_js = {"page" : "public/js/file.js"}

# include js in doctype views
doctype_js = {
	'Item': 'public/js/item.js',
	'Sales Invoice':'public/js/sales_invoice.js',
	'Item Group': 'public/js/item_group.js',
	'Purchase Receipt': 'public/js/purchase_receipt.js',
	'Purchase Invoice': 'public/js/purchase_invoice.js',
	'Stock Settings': 'public/js/stock_settings.js',
	'Purchase Order': 'public/js/purchase_order.js',
	'Sales Order' : 'public/js/sales_order.js',
	'Delivery Note' : 'public/js/delivery_note.js',
    'Job Card' : 'public/js/job_card.js'

	}
# doctype_list_js = {"doctype" : "public/js/doctype_list.js"}
# doctype_tree_js = {"doctype" : "public/js/doctype_tree.js"}
# doctype_calendar_js = {"doctype" : "public/js/doctype_calendar.js"}

# Home Pages
# ----------

# application home page (will override Website Settings)
# home_page = "login"

# website user home page (by Role)
# role_home_page = {
#	"Role": "home_page"
# }

# Generators
# ----------

# automatically create page for each record of this doctype
# website_generators = ["Web Page"]

# Jinja
# ----------

# add methods and filters to jinja environment
# jinja = {
#	"methods": "aumms.utils.jinja_methods",
#	"filters": "aumms.utils.jinja_filters"
# }

# Installation
# ------------

# before_install = "aumms.install.before_install"


after_install = [
		'aumms.setup.setup_aumms_defaults',
        'aumms.setup.after_install'
	]

after_migrate = [
		'aumms.setup.setup_aumms_defaults',
		'aumms.aumms.utils.increase_precision',
        'aumms.setup.after_migrate'
       
	]


# Uninstallation
# ------------

fixtures = [
	{
		"dt": "Role",
		"filters": [["name", "in", ["Design Analyst", "Supervisor","Smith","Head of Smith", "AuMMS Manager", "Sales Officer", "Sales Manager"]]]
	},
	{
		"dt":"Designation",
		"filters":[["name","in",["Smith"]]]
	},
	{
		"dt":"Email Template",
		"filters":[["name","in",["Design Request Assignment"]]]
	},
	{
		"dt":"Workflow",
		"filters":[["name","in",["Feasibility check"]]]
	},
	{
		"dt":"Workflow Action Master",
		"filters":[["name","in",["Submit for Feasibility check", "Approve", "Reject", "Submit", "Cancel"]]]
	},
	{
		"dt":"Workflow State",
		"filters":[["name","in",["Draft", "Submitted for feasibility", "Feasible", "Not Feasible", "Submitted", "Cancelled"]]]
	}
]

# before_uninstall = "aumms.uninstall.before_uninstall"
# after_uninstall = "aumms.uninstall.after_uninstall"

# Desk Notifications
# ------------------
# See frappe.core.notifications.get_notification_config

# notification_config = "aumms.notifications.get_notification_config"

# Permissions
# -----------
# Permissions evaluated in scripted ways

# permission_query_conditions = {
#	"Event": "frappe.desk.doctype.event.event.get_permission_query_conditions",
# }
#
# has_permission = {
#	"Event": "frappe.desk.doctype.event.event.has_permission",
# }

# DocType Class
# ---------------
# Override standard doctype classes

# override_doctype_class = {
#	"ToDo": "custom_app.overrides.CustomToDo"
# }

# Document Events
# ---------------
# Hook on document methods and events

doc_events = {
	'Item': {
        'validate': 'aumms.aumms.doc_events.item.validate_item',
		'before_save': [
			'aumms.aumms.doc_events.item.check_conversion_factor_for_uom',
			'aumms.aumms.doc_events.item.create_qr'
		],
		'on_update': 'aumms.aumms.doc_events.item.update_uoms_table'
	},
	'Purchase Receipt': {
		'on_submit': [
			'aumms.aumms.utils.create_metal_ledger_entries',
			'aumms.aumms.doc_events.purchase_receipt.purchase_receipt_on_submit'
			],
		'on_cancel': 'aumms.aumms.utils.cancel_metal_ledger_entries'
	},
	'Sales Invoice': {
		'on_submit': [
			  'aumms.aumms.utils.create_metal_ledger_entries',
			  'aumms.aumms.doc_events.sales_invoice.sales_return_on_submit'
		],
		'on_cancel': [
			'aumms.aumms.utils.cancel_metal_ledger_entries',
			'aumms.aumms.doc_events.sales_invoice.sales_invoice_on_cancel',
			'aumms.aumms.doc_events.sales_invoice.sales_return_on_cancel'
		]
	},
	'Delivery Note': {
		'on_submit': [
			'aumms.aumms.utils.create_metal_ledger_entries',
			'aumms.aumms.doc_events.delivery_note.sales_return_on_submit'
		],
		'on_cancel': [
			'aumms.aumms.utils.cancel_metal_ledger_entries',
			'aumms.aumms.doc_events.delivery_note.delivery_note_on_cancel',
			'aumms.aumms.doc_events.delivery_note.sales_return_on_cancel'
		]
	},
	'Stock Entry': {
		'validate': 'aumms.aumms.doc_events.stock_entry.stock_entry_validate',
		'on_submit': 'aumms.aumms.doc_events.stock_entry.stock_entry_on_submit',
		'on_cancel': 'aumms.aumms.doc_events.stock_entry.stock_entry_on_cancel'
	},
	'Stock Settings' : {
		'validate': 'aumms.aumms.doc_events.stock_settings.disable_price_list_default'
	},
	'Item Price':{
		'validate': 'aumms.aumms.doc_events.item_price.check_is_purity'
	},
	'Journal Entry': {
		'on_cancel': 'aumms.aumms.doctype.customer_scheme.customer_scheme.journal_entry_on_cancel'
	},
	'Payment Entry':{
		'on_submit': 'aumms.aumms.doc_events.payment_entry.payment_entry_on_submit',
		'on_cancel': [
			'aumms.aumms.doc_events.payment_entry.payment_entry_on_cancel',
			'aumms.aumms.doctype.customer_scheme.customer_scheme.payment_entry_on_cancel',
			'aumms.aumms.doctype.rate_booking.rate_booking.payment_entry_on_cancel',
			'aumms.aumms.doctype.diamond_buyback.diamond_buyback.payment_entry_on_cancel'
		]
	},
    'Work Order':{
        'after_insert' : 'aumms.aumms.doc_events.work_order.change_design_analysis_status'
	},
    'Stock Reconciliation': {
		'on_submit': 'aumms.aumms.doc_events.stock_reconciliation.create_mle_against_sr',
		'on_cancel': 'aumms.aumms.doc_events.stock_reconciliation.reverse_mle_against_sr',
	}
}

# Scheduled Tasks
# ---------------

scheduler_events = {
	'daily': [
		'aumms.aumms.doctype.customer_scheme.customer_scheme.update_scheme_statuses',
		'aumms.aumms.doctype.rate_booking.rate_booking.expire_rate_bookings'
	]
}

# scheduler_events = {
#	"all": [
#		"aumms.tasks.all"
#	],
#	"daily": [
#		"aumms.tasks.daily"
#	],
#	"hourly": [
#		"aumms.tasks.hourly"
#	],
#	"weekly": [
#		"aumms.tasks.weekly"
#	],
#	"monthly": [
#		"aumms.tasks.monthly"
#	],
# }

# Testing
# -------

# before_tests = "aumms.install.before_tests"

# Overriding Methods
# ------------------------------
#
# override_whitelisted_methods = {
#	"frappe.desk.doctype.event.event.get_events": "aumms.event.get_events"
# }
override_whitelisted_methods = {
	# a sold piece has its Item disabled, which ERPNext would refuse on the return
	'erpnext.accounts.doctype.sales_invoice.sales_invoice.make_sales_return': 'aumms.aumms.doc_events.sales_invoice.make_sales_invoice_return',
	'erpnext.stock.doctype.delivery_note.delivery_note.make_sales_return': 'aumms.aumms.doc_events.sales_invoice.make_delivery_note_return'
}
#
# each overriding function accepts a `data` argument;
# generated from the base implementation of the doctype dashboard,
# along with any modifications made in other Frappe apps
# override_doctype_dashboards = {
#	"Task": "aumms.task.get_dashboard_data"
# }

# exempt linked doctypes from being automatically cancelled
#
# auto_cancel_exempted_doctypes = ["Auto Repeat"]

# Ignore links to specified DocTypes when deleting documents
# -----------------------------------------------------------

# ignore_links_on_delete = ["Communication", "ToDo"]


# User Data Protection
# --------------------

# user_data_fields = [
#	{
#		"doctype": "{doctype_1}",
#		"filter_by": "{filter_by}",
#		"redact_fields": ["{field_1}", "{field_2}"],
#		"partial": 1,
#	},
#	{
#		"doctype": "{doctype_2}",
#		"filter_by": "{filter_by}",
#		"partial": 1,
#	},
#	{
#		"doctype": "{doctype_3}",
#		"strict": False,
#	},
#	{
#		"doctype": "{doctype_4}"
#	}
# ]

# Authentication and authorization
# --------------------------------

# auth_hooks = [
#	"aumms.auth.validate"
# ]
