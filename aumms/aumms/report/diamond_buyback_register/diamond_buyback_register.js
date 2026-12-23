// Copyright (c) 2026, efeone and contributors
// For license information, please see license.txt

frappe.query_reports['Diamond Buyback Register'] = {
	'filters': [
		{'fieldname': 'from_date', 'label': __('From Date'), 'fieldtype': 'Date'},
		{'fieldname': 'to_date', 'label': __('To Date'), 'fieldtype': 'Date'},
		{'fieldname': 'customer', 'label': __('Customer'), 'fieldtype': 'Link', 'options': 'Customer'},
		{'fieldname': 'supplier', 'label': __('Supplier'), 'fieldtype': 'Link', 'options': 'Supplier'},
		{'fieldname': 'mode', 'label': __('Mode'), 'fieldtype': 'Select', 'options': ['', 'Exchange', 'Cash']},
		{'fieldname': 'stock_status', 'label': __('Stock'), 'fieldtype': 'Select', 'options': ['', 'In Buyback Stock', 'Returned to Supplier', 'Back in Showroom']}
	]
};
