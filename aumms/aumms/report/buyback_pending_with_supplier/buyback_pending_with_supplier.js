// Copyright (c) 2026, efeone and contributors
// For license information, please see license.txt

frappe.query_reports['Buyback Pending with Supplier'] = {
	'filters': [
		{'fieldname': 'supplier', 'label': __('Supplier'), 'fieldtype': 'Link', 'options': 'Supplier'}
	]
};
