// Copyright (c) 2026, efeone and contributors
// For license information, please see license.txt

frappe.query_reports['Open Rate Bookings'] = {
	'filters': [
		{'fieldname': 'status', 'label': __('Status'), 'fieldtype': 'Select', 'options': ['Booked', 'Draft', 'Billed', 'Expired', 'Cancelled'], 'default': 'Booked'},
		{'fieldname': 'customer', 'label': __('Customer'), 'fieldtype': 'Link', 'options': 'Customer'}
	]
};
