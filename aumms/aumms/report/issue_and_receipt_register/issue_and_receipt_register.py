# Copyright (c) 2027, efeone and contributors
# For license information, please see license.txt

import frappe
from frappe import _
from frappe.utils import get_datetime

# each kind of movement: the issue, the receipt that closes it and the party field
MOVEMENTS = {
	'Approval': ('Approval Issue', 'Approval Receipt', 'jewellery_customer'),
	'Supplier': ('Supplier Issue', 'Supplier Receipt', 'jewellery_supplier'),
}


def execute(filters=None):
	filters = frappe._dict(filters or {})
	kind = filters.kind or 'All'
	data = []
	for label, (issue_type, receipt_type, party_field) in MOVEMENTS.items():
		if kind in ('All', label):
			data += get_stock_movements(filters, label, issue_type, receipt_type, party_field)
	if kind in ('All', 'Repair'):
		data += get_repairs(filters)
	if filters.pending_only:
		data = [row for row in data if row['status'] == 'Pending']
	return get_columns(), data


def get_columns():
	return [
		{'label': _('Type'), 'fieldname': 'kind', 'fieldtype': 'Data', 'width': 90},
		{'label': _('Customer / Supplier'), 'fieldname': 'party', 'fieldtype': 'Data', 'width': 180},
		{'label': _('Piece'), 'fieldname': 'piece', 'fieldtype': 'Data', 'width': 240},
		{'label': _('Issued On'), 'fieldname': 'issued_on', 'fieldtype': 'Date', 'width': 100},
		{'label': _('Issue Type'), 'fieldname': 'issue_doctype', 'fieldtype': 'Link', 'options': 'DocType', 'hidden': 1},
		{'label': _('Issue / Order'), 'fieldname': 'issue_doc', 'fieldtype': 'Dynamic Link', 'options': 'issue_doctype', 'width': 160},
		{'label': _('Due Back'), 'fieldname': 'due', 'fieldtype': 'Date', 'width': 100},
		{'label': _('Received On'), 'fieldname': 'received_on', 'fieldtype': 'Date', 'width': 110},
		{'label': _('Receipt / Smith'), 'fieldname': 'receipt_doc', 'fieldtype': 'Data', 'width': 160},
		{'label': _('Status'), 'fieldname': 'status', 'fieldtype': 'Data', 'width': 100},
	]


def get_stock_movements(filters, label, issue_type, receipt_type, party_field):
	"""
		Method to get every piece issued, with the receipt that brought it back.

		A piece comes back on the first receipt of the same item from the same party on or
		after the day it went out. Each receipt row closes one issue only.
	"""
	rows = frappe.db.sql(f"""
		select entry.name, entry.stock_entry_type, entry.posting_date, entry.posting_time, entry.{party_field} as party,
			entry.due_back_date, detail.item_code, detail.idx
		from `tabStock Entry` entry join `tabStock Entry Detail` detail on detail.parent = entry.name
		where entry.docstatus = 1 and entry.company = %(company)s and entry.stock_entry_type in %(types)s
		order by entry.posting_date, entry.posting_time, entry.name, detail.idx""",
		{'company': filters.company, 'types': (issue_type, receipt_type)}, as_dict=True)
	receipts = {}
	for row in rows:
		if row.stock_entry_type == receipt_type:
			receipts.setdefault((row.item_code, row.party), []).append(row)
	data = []
	for row in rows:
		if row.stock_entry_type != issue_type:
			continue
		issued = get_datetime('{0} {1}'.format(row.posting_date, row.posting_time))
		waiting = receipts.get((row.item_code, row.party), [])
		back = next((receipt for receipt in waiting
			if get_datetime('{0} {1}'.format(receipt.posting_date, receipt.posting_time)) >= issued), None)
		if back:
			waiting.remove(back)
		data.append({'kind': _(label), 'party': row.party, 'piece': row.item_code, 'issued_on': row.posting_date,
			'issue_doctype': 'Stock Entry', 'issue_doc': row.name, 'due': row.due_back_date,
			'received_on': back.posting_date if back else None, 'receipt_doc': back.name if back else None,
			'status': 'Returned' if back else 'Pending'})
	return data


def get_repairs(filters):
	""" Method to get the repair orders, pending until the piece is delivered back to the customer """
	data = []
	for row in frappe.get_all('Repair Order', filters={'company': filters.company}, order_by='received_on asc, name asc',
		fields=['name', 'customer', 'item_description', 'sent_on', 'expected_on', 'returned_on', 'smith', 'status']):
		data.append({'kind': _('Repair'), 'party': row.customer, 'piece': row.item_description, 'issued_on': row.sent_on,
			'issue_doctype': 'Repair Order', 'issue_doc': row.name, 'due': row.expected_on, 'received_on': row.returned_on,
			'receipt_doc': row.smith, 'status': 'Returned' if row.status == 'Delivered' else 'Pending'})
	return data
