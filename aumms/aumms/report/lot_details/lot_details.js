// Copyright (c) 2027, efeone and contributors
// For license information, please see license.txt

frappe.query_reports['Lot Details'] = {
	'filters': [
		{'fieldname': 'company', 'label': __('Company'), 'fieldtype': 'Link', 'options': 'Company', 'reqd': 1, 'default': frappe.defaults.get_user_default('Company')},
		{'fieldname': 'lot', 'label': __('Lot'), 'fieldtype': 'Link', 'options': 'Jewellery Receipt'},
		{'fieldname': 'supplier', 'label': __('Supplier'), 'fieldtype': 'Link', 'options': 'Supplier'}
	]
};
