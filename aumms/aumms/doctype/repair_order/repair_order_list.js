// Copyright (c) 2027, efeone and contributors
// For license information, please see license.txt

frappe.listview_settings['Repair Order'] = {
	add_fields: ['status'],
	get_indicator: function(doc) {
		const colors = { 'Received': 'orange', 'With Smith': 'blue', 'Ready': 'purple', 'Delivered': 'green' };
		return [__(doc.status), colors[doc.status] || 'grey', 'status,=,' + doc.status];
	}
};
