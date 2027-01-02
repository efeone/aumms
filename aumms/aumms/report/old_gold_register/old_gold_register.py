# Copyright (c) 2027, efeone and contributors
# For license information, please see license.txt

import frappe
from frappe import _
from frappe.utils import flt

# the AuMMS Item Group old gold taken from customers is kept in, created by AuMMS itself
OLD_GOLD_ITEM_GROUP = 'AuMMS Old Gold'


def execute(filters=None):
	filters = frappe._dict(filters or {})
	return get_columns(), get_data(filters)


def get_columns():
	return [
		{'label': _('Date'), 'fieldname': 'date', 'fieldtype': 'Date', 'width': 100},
		{'label': _('Bill'), 'fieldname': 'bill', 'fieldtype': 'Link', 'options': 'Jewellery Invoice', 'width': 170},
		{'label': _('Customer'), 'fieldname': 'customer', 'fieldtype': 'Data', 'width': 190},
		{'label': _('Exchange / Purchase'), 'fieldname': 'how', 'fieldtype': 'Data', 'width': 140},
		{'label': _('Purity'), 'fieldname': 'purity', 'fieldtype': 'Data', 'width': 80},
		{'label': _('Weight (g)'), 'fieldname': 'weight', 'fieldtype': 'Float', 'precision': 3, 'width': 100},
		{'label': _('Board Rate'), 'fieldname': 'rate', 'fieldtype': 'Currency', 'width': 110},
		{'label': _('Value Paid'), 'fieldname': 'amount', 'fieldtype': 'Currency', 'width': 130},
		{'label': _('Voucher Type'), 'fieldname': 'voucher_type', 'fieldtype': 'Data', 'hidden': 1},
		{'label': _('Receipt'), 'fieldname': 'receipt', 'fieldtype': 'Dynamic Link', 'options': 'voucher_type', 'width': 170},
	]


def get_data(filters):
	""" Method to get all old gold taken in, with the bill it came in on """
	rows = frappe.db.sql("""
		select mle.posting_date as date, bill.name as bill, ifnull(bill.customer, receipt.supplier) as customer,
			bill.transaction_type as how, upper(ifnull(mle.purity, '')) as purity, mle.in_qty as weight,
			mle.board_rate as rate, mle.amount, mle.voucher_type, mle.voucher_no as receipt
		from `tabMetal Ledger Entry` mle
		join `tabAuMMS Item` tag on tag.name = mle.item_code
		left join `tabPurchase Receipt` receipt on receipt.name = mle.voucher_no and mle.voucher_type = 'Purchase Receipt'
		left join `tabJewellery Invoice` bill on bill.purchase_receipt = mle.voucher_no and bill.docstatus = 1
		where tag.item_group = %(group)s and mle.is_cancelled = 0 and mle.company = %(company)s
			and mle.posting_date between %(from_date)s and %(to_date)s
		order by mle.posting_date, mle.posting_time, mle.creation""",
		{'group': OLD_GOLD_ITEM_GROUP, 'company': filters.company, 'from_date': filters.from_date, 'to_date': filters.to_date}, as_dict=True)
	for row in rows:
		row.amount = abs(flt(row.amount))
	return rows
