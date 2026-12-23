# Copyright (c) 2026, efeone and contributors
# For license information, please see license.txt

import frappe
from frappe import _
from frappe.utils import date_diff, flt, nowdate


def execute(filters=None):
	filters = frappe._dict(filters or {})
	data = get_data(filters)
	return get_columns(), data, None, get_chart(data), get_summary(data)


def get_data(filters):
	""" Method to get the pieces still to go back to a supplier, and those waiting for new diamonds """
	conditions = ['buyback.docstatus = 1', "(item.stock_status = 'In Buyback Stock' or item.settlement_status = 'New Diamonds Pending')"]
	if filters.get('supplier'):
		conditions.append('item.supplier = %(supplier)s')
	rows = frappe.db.sql("""
		select
			item.supplier, buyback.name as buyback, buyback.posting_date, item.tag, item.stone_summary, item.gold_weight,
			item.buyback_amount, item.expected_supplier_amount, item.agreed_supplier_amount, item.stock_status,
			item.settlement_status, item.settled_on
		from `tabDiamond Buyback` buyback
		join `tabDiamond Buyback Item` item on item.parent = buyback.name and item.parenttype = 'Diamond Buyback'
		where {conditions}
		order by item.supplier, buyback.posting_date
	""".format(conditions=' and '.join(conditions)), filters, as_dict=True)
	today = nowdate()
	for row in rows:
		if row.settlement_status == 'New Diamonds Pending':
			row.waiting_for = _('New diamonds from supplier')
			row.due = flt(row.agreed_supplier_amount)
			row.days = date_diff(today, row.settled_on)
		else:
			row.waiting_for = _('Return to supplier')
			row.due = flt(row.expected_supplier_amount)
			row.days = date_diff(today, row.posting_date)
		row.expected_margin = flt(row.due - flt(row.buyback_amount), 2)
	return rows


def get_columns():
	return [
		{'label': _('Supplier'), 'fieldname': 'supplier', 'fieldtype': 'Link', 'options': 'Supplier', 'width': 170},
		{'label': _('Buyback'), 'fieldname': 'buyback', 'fieldtype': 'Link', 'options': 'Diamond Buyback', 'width': 130},
		{'label': _('Date'), 'fieldname': 'posting_date', 'fieldtype': 'Date', 'width': 100},
		{'label': _('Days Pending'), 'fieldname': 'days', 'fieldtype': 'Int', 'width': 100},
		{'label': _('Tag'), 'fieldname': 'tag', 'fieldtype': 'Link', 'options': 'Item', 'width': 200},
		{'label': _('Stones'), 'fieldname': 'stone_summary', 'fieldtype': 'Data', 'width': 170},
		{'label': _('Metal Weight'), 'fieldname': 'gold_weight', 'fieldtype': 'Float', 'precision': 3, 'width': 100},
		{'label': _('Paid Customer'), 'fieldname': 'buyback_amount', 'fieldtype': 'Currency', 'width': 120},
		{'label': _('Waiting For'), 'fieldname': 'waiting_for', 'fieldtype': 'Data', 'width': 190},
		{'label': _('Due from Supplier'), 'fieldname': 'due', 'fieldtype': 'Currency', 'width': 130},
		{'label': _('Expected Margin'), 'fieldname': 'expected_margin', 'fieldtype': 'Currency', 'width': 125},
	]


def get_chart(data):
	by_supplier = {}
	for row in data:
		by_supplier[row.supplier or _('No Supplier')] = by_supplier.get(row.supplier or _('No Supplier'), 0) + flt(row.due)
	if not by_supplier:
		return None
	return {'data': {'labels': list(by_supplier), 'datasets': [{'name': _('Due from Supplier'), 'values': list(by_supplier.values())}]}, 'type': 'bar'}


def get_summary(data):
	waiting = [row for row in data if row.settlement_status == 'New Diamonds Pending']
	return [
		{'label': _('Pieces Not Yet Returned'), 'value': len(data) - len(waiting), 'datatype': 'Int'},
		{'label': _('New Diamonds Due'), 'value': sum(flt(row.due) for row in waiting), 'datatype': 'Currency'},
		{'label': _('Total Due from Suppliers'), 'value': sum(flt(row.due) for row in data), 'datatype': 'Currency'},
	]
