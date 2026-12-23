// Copyright (c) 2026, efeone and contributors
// For license information, please see license.txt

frappe.query_reports['Scheme Deposits'] = {
	'filters': [
		{'fieldname': 'upto_date', 'label': __('As On'), 'fieldtype': 'Date', 'default': frappe.datetime.get_today(), 'reqd': 1}
	]
};
