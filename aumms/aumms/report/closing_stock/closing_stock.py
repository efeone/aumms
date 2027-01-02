# Copyright (c) 2027, efeone and contributors
# For license information, please see license.txt

import frappe
from frappe import _
from frappe.utils import cint, flt, nowdate

TOTALS = ('pieces', 'gross', 'net', 'diamond', 'value')


def execute(filters=None):
	filters = frappe._dict(filters or {})
	return get_columns(), get_data(filters)


def get_columns():
	return [
		{'label': _('Item Group / Category'), 'fieldname': 'item', 'fieldtype': 'Data', 'width': 240},
		{'label': _('Pieces'), 'fieldname': 'pieces', 'fieldtype': 'Int', 'width': 90},
		{'label': _('Gross Wt (g)'), 'fieldname': 'gross', 'fieldtype': 'Float', 'precision': 3, 'width': 120},
		{'label': _('Net Wt (g)'), 'fieldname': 'net', 'fieldtype': 'Float', 'precision': 3, 'width': 120},
		{'label': _('Diamond (ct)'), 'fieldname': 'diamond', 'fieldtype': 'Float', 'precision': 3, 'width': 120},
		{'label': _('Stock Value'), 'fieldname': 'value', 'fieldtype': 'Currency', 'width': 150},
	]


def get_data(filters):
	"""
		Method to get the pieces in stock on a date, by item group and then category.

		Only items kept in stock as pieces are counted, metal kept by weight is not a piece.
	"""
	conditions, values = '', {'as_on': filters.as_on or nowdate(), 'company': filters.company}
	if filters.warehouse:
		lft, rgt = frappe.db.get_value('Warehouse', filters.warehouse, ['lft', 'rgt'])
		conditions += ' and sle.warehouse in (select name from `tabWarehouse` where lft >= %(lft)s and rgt <= %(rgt)s)'
		values.update({'lft': lft, 'rgt': rgt})
	pieces = frappe.db.sql(f"""
		select tag.item_group, ifnull(tag.item_category, '') as category, tag.weight_per_unit as gross, tag.gold_weight as net,
			ifnull(diamond.carats, 0) as diamond, sum(sle.actual_qty) as qty, sum(sle.stock_value_difference) as value
		from `tabStock Ledger Entry` sle
		join `tabAuMMS Item` tag on tag.item = sle.item_code
		left join (
			select stone.parent, sum(stone.stone_weight) as carats
			from `tabStone Details` stone join `tabStone Type` stone_type on stone_type.name = stone.stone_type
			where stone.parenttype = 'AuMMS Item' and stone_type.is_diamond = 1
			group by stone.parent
		) diamond on diamond.parent = tag.name
		where sle.is_cancelled = 0 and sle.posting_date <= %(as_on)s and sle.company = %(company)s {conditions}
			and ifnull(tag.weight_uom, '') != ifnull(tag.stock_uom, '')
		group by tag.name
		having sum(sle.actual_qty) > 0""", values, as_dict=True)

	groups = {}
	for piece in pieces:
		category = groups.setdefault(piece.item_group or _('Not Set'), {}).setdefault(piece.category, dict.fromkeys(TOTALS, 0))
		qty = flt(piece.qty)
		category['pieces'] += cint(qty)
		category['gross'] += flt(piece.gross) * qty
		category['net'] += flt(piece.net) * qty
		category['diamond'] += flt(piece.diamond) * qty
		category['value'] += flt(piece.value)

	data, grand = [], dict.fromkeys(TOTALS, 0)
	for group in sorted(groups):
		total = dict.fromkeys(TOTALS, 0)
		for category in groups[group].values():
			for key in TOTALS:
				total[key] += category[key]
				grand[key] += category[key]
		data.append(dict(total, item=group, indent=0, bold=1))
		for category in sorted(groups[group]):
			data.append(dict(groups[group][category], item=category or _('No Category'), indent=1))
	if data:
		data.append(dict(grand, item=_('Total'), indent=0, bold=1))
	return data
