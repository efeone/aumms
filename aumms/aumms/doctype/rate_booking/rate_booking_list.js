// Copyright (c) 2026, efeone and contributors
// For license information, please see license.txt

frappe.listview_settings['Rate Booking'] = {
	add_fields: ['status'],
	get_indicator: function(doc) {
		const colors = { 'Draft': 'red', 'Booked': 'blue', 'Billed': 'green', 'Expired': 'grey', 'Cancelled': 'grey' };
		return [__(doc.status), colors[doc.status] || 'grey', 'status,=,' + doc.status];
	}
};
