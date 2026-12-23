# Copyright (c) 2026, efeone and contributors
# For license information, please see license.txt

import frappe
from frappe import _
from frappe.utils import flt


def execute(filters=None):
	filters = frappe._dict(filters or {})
	data = get_data(filters)
	return get_columns(), data, None, get_chart(data), get_summary(data)


def get_data(filters):
	""" Method to get every piece bought back, with what it cost and what the supplier gave for it """
	conditions = ['buyback.docstatus = 1']
	for key, column in (('customer', 'buyback.customer'), ('supplier', 'item.supplier'), ('stock_status', 'item.stock_status'), ('mode', 'buyback.mode')):
		if filters.get(key):
			conditions.append('{0} = %({1})s'.format(column, key))
	if filters.get('from_date'):
		conditions.append('buyback.posting_date >= %(from_date)s')
	if filters.get('to_date'):
		conditions.append('buyback.posting_date <= %(to_date)s')
	return frappe.db.sql("""
		select
			buyback.name as buyback, buyback.posting_date, buyback.customer, buyback.mode, buyback.status,
			item.tag, item.stone_summary, item.gold_weight, item.original_invoice, item.supplier, item.purchase_stone_cost,
			item.suggested_amount, item.buyback_amount, item.expected_supplier_amount, item.agreed_supplier_amount, item.margin,
			item.stock_status, item.settlement_type, item.settlement_status, item.replacement_receipt, item.replacement_value
		from `tabDiamond Buyback` buyback
		join `tabDiamond Buyback Item` item on item.parent = buyback.name and item.parenttype = 'Diamond Buyback'
		where {conditions}
		order by buyback.posting_date desc, buyback.name desc, item.idx asc
	""".format(conditions=' and '.join(conditions)), filters, as_dict=True)


def get_columns():
	return [
		{'label': _('Buyback'), 'fieldname': 'buyback', 'fieldtype': 'Link', 'options': 'Diamond Buyback', 'width': 130},
		{'label': _('Date'), 'fieldname': 'posting_date', 'fieldtype': 'Date', 'width': 100},
		{'label': _('Customer'), 'fieldname': 'customer', 'fieldtype': 'Link', 'options': 'Customer', 'width': 150},
		{'label': _('Mode'), 'fieldname': 'mode', 'fieldtype': 'Data', 'width': 85},
		{'label': _('Tag'), 'fieldname': 'tag', 'fieldtype': 'Link', 'options': 'Item', 'width': 200},
		{'label': _('Stones'), 'fieldname': 'stone_summary', 'fieldtype': 'Data', 'width': 170},
		{'label': _('Metal Weight'), 'fieldname': 'gold_weight', 'fieldtype': 'Float', 'precision': 3, 'width': 100},
		{'label': _('Sold On'), 'fieldname': 'original_invoice', 'fieldtype': 'Link', 'options': 'Jewellery Invoice', 'width': 140},
		{'label': _('Supplier'), 'fieldname': 'supplier', 'fieldtype': 'Link', 'options': 'Supplier', 'width': 160},
		{'label': _('Paid for Stones'), 'fieldname': 'purchase_stone_cost', 'fieldtype': 'Currency', 'width': 120},
		{'label': _('Suggested'), 'fieldname': 'suggested_amount', 'fieldtype': 'Currency', 'width': 110},
		{'label': _('Paid Customer'), 'fieldname': 'buyback_amount', 'fieldtype': 'Currency', 'width': 120},
		{'label': _('Supplier Expected'), 'fieldname': 'expected_supplier_amount', 'fieldtype': 'Currency', 'width': 130},
		{'label': _('Supplier Agreed'), 'fieldname': 'agreed_supplier_amount', 'fieldtype': 'Currency', 'width': 125},
		{'label': _('Margin'), 'fieldname': 'margin', 'fieldtype': 'Currency', 'width': 100},
		{'label': _('Stock'), 'fieldname': 'stock_status', 'fieldtype': 'Data', 'width': 140},
		{'label': _('Supplier Settles By'), 'fieldname': 'settlement_type', 'fieldtype': 'Data', 'width': 130},
		{'label': _('Settlement'), 'fieldname': 'settlement_status', 'fieldtype': 'Data', 'width': 160},
		{'label': _('New Diamonds Receipt'), 'fieldname': 'replacement_receipt', 'fieldtype': 'Link', 'options': 'Jewellery Receipt', 'width': 140},
		{'label': _('New Diamonds Value'), 'fieldname': 'replacement_value', 'fieldtype': 'Currency', 'width': 130},
	]


def get_chart(data):
	counts = {}
	for row in data:
		status = row.stock_status or _('Not Set')
		counts[status] = counts.get(status, 0) + 1
	if not counts:
		return None
	return {'data': {'labels': list(counts), 'datasets': [{'name': _('Pieces'), 'values': list(counts.values())}]}, 'type': 'donut'}


def get_summary(data):
	returned = [row for row in data if row.stock_status == 'Returned to Supplier']
	margin = sum(flt(row.margin) for row in returned)
	return [
		{'label': _('Pieces Bought Back'), 'value': len(data), 'datatype': 'Int'},
		{'label': _('Paid to Customers'), 'value': sum(flt(row.buyback_amount) for row in data), 'datatype': 'Currency'},
		{'label': _('Recovered from Suppliers'), 'value': sum(flt(row.agreed_supplier_amount) for row in returned), 'datatype': 'Currency'},
		{'label': _('Margin on Returns'), 'value': margin, 'datatype': 'Currency', 'indicator': 'Green' if margin >= 0 else 'Red'},
	]
