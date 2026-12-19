# Copyright (c) 2026, efeone and contributors
# For license information, please see license.txt

import frappe
from frappe import _
from frappe.utils import flt, getdate

TOTAL_FIELDS = ['opening_value', 'purchase_cost', 'sales_value', 'metal_value', 'making_value', 'cost_of_sales', 'gross_profit', 'closing_value']


def execute(filters=None):
	'''
		Profit and Loss of a metal by the weighted average method, one row per purity.

		Average cost per unit = (opening stock value + purchase cost in the period) / (opening qty + purchased qty).
		Cost of sales = qty sold x average cost, and gross profit = sales value - cost of sales.
		Profit in metal = gross profit / the latest Board Rate of that purity on the To Date.
	'''
	filters = frappe._dict(filters or {})
	validate_filters(filters)
	columns = get_columns()
	data, totals = get_data(filters)
	if not data:
		return columns, []
	data.append(get_total_row(totals))
	return columns, data, get_message(), get_chart(data[:-1]), get_summary(totals)


def validate_filters(filters):
	if not filters.item_type:
		# the report needs a metal, so the first metal Item Type is taken when none was given
		filters.item_type = frappe.db.get_value('Item Type', {'is_purity_item': 1}, 'name', order_by='creation asc')
		if not filters.item_type:
			frappe.throw(_('Create an Item Type with Is Purity Item ticked first.'))
	if not filters.from_date or not filters.to_date:
		frappe.throw(_('Select a From Date and a To Date.'))
	if getdate(filters.from_date) > getdate(filters.to_date):
		frappe.throw(_('From Date cannot be after To Date.'))


def get_purity_movements(filters):
	'''
		Metal Ledger Entries of the Item Type up to the To Date, added up per purity by the database.
		Entries before the From Date make up the opening stock.

		Quantities and amounts keep their sign, so returns reduce what they return: a sales return
		has a negative out qty and amount, a purchase return a negative in qty and a positive amount.
		A Purchase Receipt amount is posted negative, so its cost is the amount with the sign turned.

		A Delivery Note is left out when the Sales Invoice it was made against has entries of its own,
		so metal billed and delivered on both is taken out once.
	'''
	conditions = ['mle.is_cancelled = 0', 'mle.item_type = %(item_type)s', 'mle.posting_date <= %(to_date)s']
	if filters.company:
		# AuMMS stamps an entry with the default company, which can be empty
		conditions.append("(mle.company = %(company)s or ifnull(mle.company, '') = '')")
	if filters.purity:
		conditions.append('mle.purity = %(purity)s')

	return frappe.db.sql('''
		select
			ifnull(mle.purity, '') as purity,
			sum(if(mle.posting_date < %(from_date)s, mle.in_qty - mle.out_qty, 0)) as opening_qty,
			sum(if(mle.posting_date < %(from_date)s and mle.voucher_type = 'Purchase Receipt', mle.in_qty, 0)) as opening_purchased_qty,
			sum(if(mle.posting_date < %(from_date)s and mle.voucher_type = 'Purchase Receipt', -ifnull(mle.amount, 0), 0)) as opening_purchase_cost,
			sum(if(mle.posting_date >= %(from_date)s and mle.voucher_type = 'Purchase Receipt', mle.in_qty, 0)) as purchased_qty,
			sum(if(mle.posting_date >= %(from_date)s and mle.voucher_type = 'Purchase Receipt', -ifnull(mle.amount, 0), 0)) as purchase_cost,
			sum(if(mle.posting_date >= %(from_date)s and mle.voucher_type != 'Purchase Receipt', mle.in_qty, 0)) as other_in_qty,
			sum(if(mle.posting_date >= %(from_date)s and mle.voucher_type in ('Sales Invoice', 'Delivery Note'), mle.out_qty, 0)) as sold_qty,
			sum(if(mle.posting_date >= %(from_date)s and mle.voucher_type in ('Sales Invoice', 'Delivery Note'), ifnull(mle.amount, 0), 0)) as sales_value,
			sum(if(mle.posting_date >= %(from_date)s and mle.voucher_type in ('Sales Invoice', 'Delivery Note'), mle.out_qty * ifnull(mle.board_rate, 0), 0)) as metal_value,
			sum(if(mle.posting_date >= %(from_date)s and mle.voucher_type not in ('Sales Invoice', 'Delivery Note'), mle.out_qty, 0)) as other_out_qty
		from
			`tabMetal Ledger Entry` mle
		where
			{conditions}
			and not (
				mle.voucher_type = 'Delivery Note'
				and exists (
					select 1
					from `tabDelivery Note Item` dni
					inner join `tabMetal Ledger Entry` sinv_mle
						on sinv_mle.voucher_type = 'Sales Invoice'
						and sinv_mle.voucher_no = dni.against_sales_invoice
						and sinv_mle.is_cancelled = 0
					where dni.parent = mle.voucher_no
				)
			)
		group by
			ifnull(mle.purity, '')
		order by
			purity
	'''.format(conditions=' and '.join(conditions)), filters, as_dict=True)


def get_latest_board_rates(item_type, purities, to_date):
	'''
		The latest submitted Board Rate of each purity on or before the To Date, in one query.
	'''
	if not purities:
		return {}
	board_rates = {}
	for row in frappe.get_all('Board Rate',
		filters={'item_type': item_type, 'purity': ['in', purities], 'docstatus': 1, 'date': ['<=', to_date]},
		fields=['purity', 'board_rate'], order_by='date desc, time desc, creation desc'):
		board_rates.setdefault(row.purity, flt(row.board_rate))
	return board_rates


def get_data(filters):
	movements = get_purity_movements(filters)
	board_rates = get_latest_board_rates(filters.item_type, [row.purity for row in movements if row.purity], filters.to_date)

	data = []
	totals = frappe._dict({field: 0 for field in TOTAL_FIELDS})
	for row in movements:
		row = frappe._dict({key: (value if key == 'purity' else flt(value)) for key, value in row.items()})
		# opening stock is valued at the average purchase cost before the From Date
		opening_rate = row.opening_purchase_cost / row.opening_purchased_qty if row.opening_purchased_qty > 0 else 0
		opening_value = row.opening_qty * opening_rate
		total_qty = row.opening_qty + row.purchased_qty
		average_cost = (opening_value + row.purchase_cost) / total_qty if total_qty > 0 else 0
		cost_of_sales = row.sold_qty * average_cost
		gross_profit = row.sales_value - cost_of_sales
		closing_qty = row.opening_qty + row.purchased_qty + row.other_in_qty - row.sold_qty - row.other_out_qty
		board_rate = board_rates.get(row.purity)

		result = frappe._dict({
			'purity': row.purity or _('Not Set'),
			'opening_qty': row.opening_qty,
			'opening_value': opening_value,
			'purchased_qty': row.purchased_qty,
			'purchase_cost': row.purchase_cost,
			'average_cost': average_cost,
			'sold_qty': row.sold_qty,
			'metal_value': row.metal_value,
			'making_value': row.sales_value - row.metal_value,
			'sales_value': row.sales_value,
			'cost_of_sales': cost_of_sales,
			'gross_profit': gross_profit,
			'margin': (gross_profit / row.sales_value * 100) if row.sales_value else 0,
			'profit_in_metal': (gross_profit / board_rate) if board_rate else 0,
			'other_qty': row.other_in_qty - row.other_out_qty,
			'closing_qty': closing_qty,
			'closing_value': closing_qty * average_cost
		})
		data.append(result)
		for field in TOTAL_FIELDS:
			totals[field] += flt(result.get(field))
	return data, totals


def get_total_row(totals):
	row = frappe._dict(totals)
	row.purity = _('Total')
	row.margin = (totals.gross_profit / totals.sales_value * 100) if totals.sales_value else 0
	row.bold = 1
	return row


def get_columns():
	return [
		{'label': _('Purity'), 'fieldname': 'purity', 'fieldtype': 'Data', 'width': 90},
		{'label': _('Opening Qty'), 'fieldname': 'opening_qty', 'fieldtype': 'Float', 'precision': 3, 'width': 110},
		{'label': _('Opening Value'), 'fieldname': 'opening_value', 'fieldtype': 'Currency', 'width': 140},
		{'label': _('Purchased Qty'), 'fieldname': 'purchased_qty', 'fieldtype': 'Float', 'precision': 3, 'width': 120},
		{'label': _('Purchase Cost'), 'fieldname': 'purchase_cost', 'fieldtype': 'Currency', 'width': 140},
		{'label': _('Weighted Avg Cost / Unit'), 'fieldname': 'average_cost', 'fieldtype': 'Currency', 'width': 170},
		{'label': _('Sold Qty'), 'fieldname': 'sold_qty', 'fieldtype': 'Float', 'precision': 3, 'width': 100},
		{'label': _('Metal Value Sold'), 'fieldname': 'metal_value', 'fieldtype': 'Currency', 'width': 140},
		{'label': _('Making & Other'), 'fieldname': 'making_value', 'fieldtype': 'Currency', 'width': 130},
		{'label': _('Sales Value'), 'fieldname': 'sales_value', 'fieldtype': 'Currency', 'width': 140},
		{'label': _('Cost of Sales'), 'fieldname': 'cost_of_sales', 'fieldtype': 'Currency', 'width': 140},
		{'label': _('Gross Profit'), 'fieldname': 'gross_profit', 'fieldtype': 'Currency', 'width': 140},
		{'label': _('Margin %'), 'fieldname': 'margin', 'fieldtype': 'Percent', 'width': 90},
		{'label': _('Profit in Metal Qty'), 'fieldname': 'profit_in_metal', 'fieldtype': 'Float', 'precision': 3, 'width': 140},
		{'label': _('Other Movements Qty'), 'fieldname': 'other_qty', 'fieldtype': 'Float', 'precision': 3, 'width': 150},
		{'label': _('Closing Qty'), 'fieldname': 'closing_qty', 'fieldtype': 'Float', 'precision': 3, 'width': 110},
		{'label': _('Closing Value at Avg Cost'), 'fieldname': 'closing_value', 'fieldtype': 'Currency', 'width': 180}
	]


def get_message():
	return _('<b>Weighted average method.</b> Average cost per unit = (opening stock value + purchase cost in the period) / '
		'(opening qty + purchased qty), per purity. Cost of sales = qty sold x average cost. '
		'Gross profit = sales value - cost of sales. Profit in metal = gross profit / the latest Board Rate of that purity on the To Date. '
		'Opening stock is valued at the average purchase cost before the From Date. Returns reduce the sales or purchases they return. '
		'Other movements (manufacturing, smith issues, adjustments) are counted in qty only, at average cost, and carry no sales value.')


def get_chart(data):
	return {
		'data': {
			'labels': [row.purity for row in data],
			'datasets': [{'name': _('Gross Profit'), 'values': [row.gross_profit for row in data]}]
		},
		'type': 'bar',
		'fieldtype': 'Currency'
	}


def get_summary(totals):
	margin = (totals.gross_profit / totals.sales_value * 100) if totals.sales_value else 0
	return [
		{'label': _('Sales Value'), 'value': totals.sales_value, 'datatype': 'Currency'},
		{'label': _('Cost of Sales'), 'value': totals.cost_of_sales, 'datatype': 'Currency'},
		{'label': _('Gross Profit'), 'value': totals.gross_profit, 'datatype': 'Currency',
			'indicator': 'Green' if totals.gross_profit >= 0 else 'Red'},
		{'label': _('Margin %'), 'value': flt(margin, 2), 'datatype': 'Percent'}
	]
