# Copyright (c) 2027, efeone and contributors
# For license information, please see license.txt

import frappe
from frappe import _


def execute(filters=None):
	filters = frappe._dict(filters or {})
	return get_columns(), get_data(filters)


def get_columns():
	return [
		{'label': _('Lot'), 'fieldname': 'lot', 'fieldtype': 'Link', 'options': 'Jewellery Receipt', 'width': 120},
		{'label': _('Date'), 'fieldname': 'date', 'fieldtype': 'Date', 'width': 100},
		{'label': _('Supplier'), 'fieldname': 'supplier', 'fieldtype': 'Link', 'options': 'Supplier', 'width': 160},
		{'label': _('Category'), 'fieldname': 'category', 'fieldtype': 'Data', 'width': 140},
		{'label': _('Purity'), 'fieldname': 'purity', 'fieldtype': 'Data', 'width': 70},
		{'label': _('Pieces'), 'fieldname': 'pieces', 'fieldtype': 'Int', 'width': 70},
		{'label': _('Gross Wt (g)'), 'fieldname': 'gross', 'fieldtype': 'Float', 'precision': 3, 'width': 110},
		{'label': _('Net Wt (g)'), 'fieldname': 'net', 'fieldtype': 'Float', 'precision': 3, 'width': 100},
		{'label': _('Stones (ct)'), 'fieldname': 'stone', 'fieldtype': 'Float', 'precision': 3, 'width': 100},
		{'label': _('Cost'), 'fieldname': 'value', 'fieldtype': 'Currency', 'width': 130},
		{'label': _('Sold'), 'fieldname': 'sold', 'fieldtype': 'Int', 'width': 60},
		{'label': _('In Stock'), 'fieldname': 'in_stock', 'fieldtype': 'Int', 'width': 80},
	]


def get_data(filters):
	""" Method to get each lot (Jewellery Receipt) with how many of its pieces are sold """
	conditions, values = '', {'company': filters.company}
	for fieldname, column in (('lot', 'receipt.name'), ('supplier', 'receipt.supplier')):
		if filters.get(fieldname):
			conditions += f' and {column} = %({fieldname})s'
			values[fieldname] = filters.get(fieldname)
	return frappe.db.sql(f"""
		select receipt.name as lot, receipt.date, receipt.supplier, receipt.item_category as category, upper(ifnull(receipt.purity, '')) as purity,
			count(piece.name) as pieces, sum(ifnull(piece.net_weight, 0)) as gross, sum(ifnull(piece.gold_weight, 0)) as net,
			sum(ifnull(piece.stone_weight, 0)) as stone, sum(ifnull(piece.amount, 0)) as value,
			sum(ifnull(tag.disabled, 0)) as sold, count(piece.name) - sum(ifnull(tag.disabled, 0)) as in_stock
		from `tabJewellery Receipt` receipt
		join `tabJewellery Item Receipt` piece on piece.parent = receipt.name and piece.parenttype = 'Jewellery Receipt'
		left join `tabAuMMS Item` tag on tag.name = piece.item_code
		where receipt.docstatus = 1 and receipt.company = %(company)s {conditions}
		group by receipt.name
		order by receipt.date, receipt.name""", values, as_dict=True)
