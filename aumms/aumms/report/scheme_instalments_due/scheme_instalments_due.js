// Copyright (c) 2026, efeone and contributors
// For license information, please see license.txt

frappe.query_reports['Scheme Instalments Due'] = {
	'filters': [
		{'fieldname': 'upto_date', 'label': __('Due Up To'), 'fieldtype': 'Date', 'default': frappe.datetime.get_today(), 'reqd': 1},
		{'fieldname': 'customer', 'label': __('Customer'), 'fieldtype': 'Link', 'options': 'Customer'},
		{'fieldname': 'scheme_plan', 'label': __('Plan'), 'fieldtype': 'Link', 'options': 'Scheme Plan'}
	]
};
