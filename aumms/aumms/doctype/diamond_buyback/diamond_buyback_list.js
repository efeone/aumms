// Copyright (c) 2026, efeone and contributors
// For license information, please see license.txt

frappe.listview_settings['Diamond Buyback'] = {
	add_fields: ['status'],
	get_indicator: function(doc) {
		const colors = { 'Draft': 'red', 'Credit Pending': 'orange', 'Used on Bill': 'green', 'Paid Out': 'green', 'Cancelled': 'grey' };
		return [__(doc.status), colors[doc.status] || 'grey', 'status,=,' + doc.status];
	}
};
