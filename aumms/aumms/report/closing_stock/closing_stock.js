// Copyright (c) 2027, efeone and contributors
// For license information, please see license.txt

frappe.query_reports['Closing Stock'] = {
	'filters': [
		{'fieldname': 'company', 'label': __('Company'), 'fieldtype': 'Link', 'options': 'Company', 'reqd': 1, 'default': frappe.defaults.get_user_default('Company')},
		{'fieldname': 'as_on', 'label': __('As On'), 'fieldtype': 'Date', 'reqd': 1, 'default': frappe.datetime.get_today()},
		{'fieldname': 'warehouse', 'label': __('Warehouse'), 'fieldtype': 'Link', 'options': 'Warehouse', 'get_query': () => ({ filters: { company: frappe.query_report.get_filter_value('company') } })}
	]
};
