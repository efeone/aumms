// Copyright (c) 2027, efeone and contributors
// For license information, please see license.txt

frappe.query_reports['Sales Summary'] = {
	'filters': [
		{'fieldname': 'company', 'label': __('Company'), 'fieldtype': 'Link', 'options': 'Company', 'reqd': 1, 'default': frappe.defaults.get_user_default('Company')},
		{'fieldname': 'from_date', 'label': __('From Date'), 'fieldtype': 'Date', 'reqd': 1, 'default': frappe.datetime.month_start()},
		{'fieldname': 'to_date', 'label': __('To Date'), 'fieldtype': 'Date', 'reqd': 1, 'default': frappe.datetime.get_today()},
		{'fieldname': 'period', 'label': __('Period'), 'fieldtype': 'Select', 'options': ['Daily', 'Monthly', 'Yearly'], 'default': 'Daily'}
	]
};
