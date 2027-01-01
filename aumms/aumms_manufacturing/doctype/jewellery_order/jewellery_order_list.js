// Copyright (c) 2024, efeone and contributors
// For license information, please see license.txt

/* The order's status is read off its Manufacturing Requests, so the list shows that rather
   than whether the order itself is submitted. Draft and Cancelled are claimed here too,
   being returned before the indicator is asked for on a submittable doctype. */
frappe.listview_settings['Jewellery Order'] = {
	add_fields: ['status'],
	has_indicator_for_draft: 1,
	has_indicator_for_cancelled: 1,
	get_indicator: function(doc) {
		const status_colors = {
			'Draft': 'red',
			'Pending': 'grey',
			'In Manufacturing': 'orange',
			'Ready': 'blue',
			'Invoiced': 'green',
			'Cancelled': 'red'
		};
		if (!doc.status) {
			return;
		}
		return [__(doc.status), status_colors[doc.status], 'status,=,' + doc.status];
	}
};
