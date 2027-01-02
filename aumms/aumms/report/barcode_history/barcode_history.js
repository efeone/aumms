// Copyright (c) 2027, efeone and contributors
// For license information, please see license.txt

frappe.query_reports['Barcode History'] = {
	'filters': [
		{'fieldname': 'tag', 'label': __('Tag'), 'fieldtype': 'Link', 'options': 'AuMMS Item', 'reqd': 1}
	]
};
