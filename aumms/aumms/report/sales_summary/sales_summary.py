# Copyright (c) 2027, efeone and contributors
# For license information, please see license.txt

import frappe
from frappe import _
from frappe.utils import flt

PERIOD_FORMATS = {'Daily': '%%Y-%%m-%%d', 'Monthly': '%%Y-%%m', 'Yearly': '%%Y'}
TOTALS = ('bills', 'returns', 'pieces', 'gold', 'diamond', 'net', 'tax', 'total')


def execute(filters=None):
	filters = frappe._dict(filters or {})
	return get_columns(), get_data(filters)


def get_columns():
	return [
		{'label': _('Period'), 'fieldname': 'period', 'fieldtype': 'Data', 'width': 110},
		{'label': _('Bills'), 'fieldname': 'bills', 'fieldtype': 'Int', 'width': 70},
		{'label': _('Returns'), 'fieldname': 'returns', 'fieldtype': 'Int', 'width': 80},
		{'label': _('Pieces (net)'), 'fieldname': 'pieces', 'fieldtype': 'Float', 'precision': 0, 'width': 100},
		{'label': _('Gold Wt (g)'), 'fieldname': 'gold', 'fieldtype': 'Float', 'precision': 3, 'width': 110},
		{'label': _('Diamond (ct)'), 'fieldname': 'diamond', 'fieldtype': 'Float', 'precision': 3, 'width': 110},
		{'label': _('Sales (before Tax)'), 'fieldname': 'net', 'fieldtype': 'Currency', 'width': 150},
		{'label': _('Tax'), 'fieldname': 'tax', 'fieldtype': 'Currency', 'width': 120},
		{'label': _('Total'), 'fieldname': 'total', 'fieldtype': 'Currency', 'width': 140},
	]


def get_data(filters):
	""" Method to get the sales per day, month or year. A return counts against its period. """
	period_format = PERIOD_FORMATS.get(filters.period or 'Daily', PERIOD_FORMATS['Daily'])
	bills = frappe.db.sql(f"""
		select date_format(bill.posting_date, '{period_format}') as period, bill.is_return, bill.net_total,
			bill.total_taxes_and_charges as tax, bill.rounded_total, bill.grand_total,
			sum(row.qty) as pieces, sum(ifnull(tag.gold_weight, 0) * row.qty) as gold,
			sum(ifnull(diamond.carats, 0) * row.qty) as diamond
		from `tabSales Invoice` bill
		join `tabSales Invoice Item` row on row.parent = bill.name
		left join `tabAuMMS Item` tag on tag.item = row.item_code
		left join (
			select stone.parent, sum(stone.stone_weight) as carats
			from `tabStone Details` stone join `tabStone Type` stone_type on stone_type.name = stone.stone_type
			where stone.parenttype = 'AuMMS Item' and stone_type.is_diamond = 1
			group by stone.parent
		) diamond on diamond.parent = tag.name
		where bill.docstatus = 1 and bill.company = %(company)s and bill.posting_date between %(from_date)s and %(to_date)s
		group by bill.name""", {'company': filters.company, 'from_date': filters.from_date, 'to_date': filters.to_date}, as_dict=True)
	periods = {}
	for bill in bills:
		period = periods.setdefault(bill.period, dict(dict.fromkeys(TOTALS, 0), period=bill.period))
		period['returns' if bill.is_return else 'bills'] += 1
		period['pieces'] += flt(bill.pieces)
		period['gold'] += flt(bill.gold)
		period['diamond'] += flt(bill.diamond)
		period['net'] += flt(bill.net_total)
		period['tax'] += flt(bill.tax)
		period['total'] += flt(bill.rounded_total or bill.grand_total)
	return [periods[key] for key in sorted(periods)]
