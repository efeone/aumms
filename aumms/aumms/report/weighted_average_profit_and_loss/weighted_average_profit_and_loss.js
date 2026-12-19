// Copyright (c) 2026, efeone and contributors
// For license information, please see license.txt

frappe.query_reports['Weighted Average Profit and Loss'] = {
	onload (report) {
		// the report needs a metal, so the first metal Item Type is picked when none was given
		if (!frappe.query_report.get_filter_value('item_type')) {
			frappe.db.get_list('Item Type', { filters: { is_purity_item: 1 }, order_by: 'creation asc', limit: 1 })
			.then(rows => {
				if (rows.length) {
					frappe.query_report.set_filter_value('item_type', rows[0].name)
				}
			})
		}
	},
	'filters': [
		{
			'fieldname': 'company',
			'label': __('Company'),
			'fieldtype': 'Link',
			'options': 'Company',
			'default': frappe.defaults.get_user_default('Company'),
			'reqd': 1
		},
		{
			'fieldname': 'from_date',
			'label': __('From Date'),
			'fieldtype': 'Date',
			'default': erpnext.utils.get_fiscal_year(frappe.datetime.get_today(), true)[1],
			'reqd': 1
		},
		{
			'fieldname': 'to_date',
			'label': __('To Date'),
			'fieldtype': 'Date',
			'default': frappe.datetime.get_today(),
			'reqd': 1
		},
		{
			'fieldname': 'item_type',
			'label': __('Item Type'),
			'fieldtype': 'Link',
			'options': 'Item Type',
			'get_query': function() {
				return {
					'filters': {
						'is_purity_item': 1
					}
				}
			}
		},
		{
			'fieldname': 'purity',
			'label': __('Purity'),
			'fieldtype': 'Link',
			'options': 'Purity'
		}
	],
	'formatter': function (value, row, column, data, default_formatter) {
		// quantities and rates of different purities do not add up, so the total row leaves them blank
		if (data && data.bold && ['opening_qty', 'purchased_qty', 'average_cost', 'sold_qty', 'profit_in_metal', 'other_qty', 'closing_qty'].includes(column.fieldname)) {
			return '';
		}
		value = default_formatter(value, row, column, data);
		if (['gross_profit', 'margin'].includes(column.fieldname) && data && flt(data[column.fieldname]) < 0) {
			value = "<span style='color:red'>" + value + "</span>";
		}
		if (data && data.bold) {
			value = '<b>' + value + '</b>';
		}
		return value;
	}
};
