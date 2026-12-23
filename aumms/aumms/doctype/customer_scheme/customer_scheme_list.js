// Copyright (c) 2026, efeone and contributors
// For license information, please see license.txt

frappe.listview_settings['Customer Scheme'] = {
	add_fields: ['status'],
	get_indicator: function(doc) {
		const colors = { 'Active': 'blue', 'Overdue': 'red', 'Matured': 'green', 'Redeemed': 'grey', 'Closed to Advance': 'orange' };
		return [__(doc.status), colors[doc.status] || 'grey', 'status,=,' + doc.status];
	}
};
