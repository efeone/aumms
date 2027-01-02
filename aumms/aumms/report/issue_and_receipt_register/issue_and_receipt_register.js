// Copyright (c) 2027, efeone and contributors
// For license information, please see license.txt

frappe.query_reports['Issue and Receipt Register'] = {
	'filters': [
		{'fieldname': 'company', 'label': __('Company'), 'fieldtype': 'Link', 'options': 'Company', 'reqd': 1, 'default': frappe.defaults.get_user_default('Company')},
		{'fieldname': 'kind', 'label': __('Type'), 'fieldtype': 'Select', 'options': ['All', 'Approval', 'Supplier', 'Repair'], 'default': 'All'},
		{'fieldname': 'pending_only', 'label': __('Pending Only'), 'fieldtype': 'Check'}
	]
};
