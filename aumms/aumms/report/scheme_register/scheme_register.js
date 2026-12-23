// Copyright (c) 2026, efeone and contributors
// For license information, please see license.txt

frappe.query_reports['Scheme Register'] = {
	'filters': [
		{'fieldname': 'customer', 'label': __('Customer'), 'fieldtype': 'Link', 'options': 'Customer'},
		{'fieldname': 'scheme_plan', 'label': __('Plan'), 'fieldtype': 'Link', 'options': 'Scheme Plan'},
		{'fieldname': 'scheme_type', 'label': __('Type'), 'fieldtype': 'Select', 'options': ['', 'Weight', 'Cash', 'Family']},
		{'fieldname': 'status', 'label': __('Status'), 'fieldtype': 'Select', 'options': ['', 'Active', 'Overdue', 'Matured', 'Redeemed', 'Closed to Advance']},
		{'fieldname': 'from_date', 'label': __('Started From'), 'fieldtype': 'Date'},
		{'fieldname': 'to_date', 'label': __('Started To'), 'fieldtype': 'Date'}
	]
};
