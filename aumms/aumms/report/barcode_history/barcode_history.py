# Copyright (c) 2027, efeone and contributors
# For license information, please see license.txt

import frappe
from frappe import _
from frappe.utils import get_datetime, getdate

STOCK_EVENTS = {'Purchase Receipt': _('Stock received'), 'Delivery Note': _('Delivered'), 'Stock Reconciliation': _('Stock count')}


def execute(filters=None):
	filters = frappe._dict(filters or {})
	if not filters.tag:
		return get_columns(), []
	return get_columns(), get_data(filters.tag)


def get_columns():
	return [
		{'label': _('Date'), 'fieldname': 'date', 'fieldtype': 'Date', 'width': 100},
		{'label': _('Event'), 'fieldname': 'event', 'fieldtype': 'Data', 'width': 200},
		{'label': _('Document Type'), 'fieldname': 'document_type', 'fieldtype': 'Link', 'options': 'DocType', 'width': 150},
		{'label': _('Document'), 'fieldname': 'document', 'fieldtype': 'Dynamic Link', 'options': 'document_type', 'width': 180},
		{'label': _('Customer / Supplier'), 'fieldname': 'party', 'fieldtype': 'Data', 'width': 180},
		{'label': _('Details'), 'fieldname': 'details', 'fieldtype': 'Data', 'width': 260},
	]


def get_data(tag):
	""" Method to get the whole life of one tag, oldest first """
	item = frappe.db.get_value('AuMMS Item', tag, 'item') or tag
	events = []

	for row in frappe.db.sql("""select receipt.name, receipt.date, receipt.supplier, receipt.creation
		from `tabJewellery Item Receipt` piece join `tabJewellery Receipt` receipt on receipt.name = piece.parent
		where piece.item_code = %s and receipt.docstatus = 1""", tag, as_dict=True):
		events.append((event_time(row.date, row.creation), 0, row.date, _('Tag created at inward'), 'Jewellery Receipt', row.name, row.supplier, ''))

	entries = frappe.db.sql("""select posting_date, posting_time, voucher_type, voucher_no, warehouse, actual_qty, creation
		from `tabStock Ledger Entry` where item_code = %s and is_cancelled = 0
		order by posting_date, posting_time, creation""", item, as_dict=True)
	parties = get_voucher_details(entries)
	for row in entries:
		detail = parties.get((row.voucher_type, row.voucher_no), {})
		event = detail.get('event') or STOCK_EVENTS.get(row.voucher_type) or _(row.voucher_type)
		where = (_('in {0}') if row.actual_qty > 0 else _('out of {0}')).format(row.warehouse)
		events.append((get_datetime('{0} {1}'.format(row.posting_date, row.posting_time)), 1, row.posting_date, event,
			row.voucher_type, row.voucher_no, detail.get('party') or '', where))

	for row in frappe.get_all('Tag Update', filters={'item': tag, 'docstatus': 1}, fields=['name', 'update_date', 'reason', 'remarks', 'creation']):
		events.append((event_time(row.update_date, row.creation), 2,
			row.update_date, _('Tag updated: {0}').format(_(row.reason)), 'Tag Update', row.name, '', row.remarks or ''))

	for row in frappe.db.sql("""select verification.name, verification.verification_date, verification.creation, scan.result, 'scan' as kind
		from `tabStock Verification Scan` scan join `tabStock Verification` verification on verification.name = scan.parent
		where scan.item_code = %(tag)s
		union all
		select verification.name, verification.verification_date, verification.creation, null, 'missing'
		from `tabStock Verification Missing` missing join `tabStock Verification` verification on verification.name = missing.parent
		where missing.item_code = %(tag)s""", {'tag': tag}, as_dict=True):
		scanned = row.kind == 'scan'
		events.append((event_time(row.verification_date, row.creation), 3, row.verification_date,
			_('Scanned in stock check') if scanned else _('Missing in stock check'), 'Stock Verification', row.name, '',
			_(row.result) if scanned else _('Not scanned')))

	events.sort(key=lambda event: (event[0], event[1]))
	return [dict(zip(('date', 'event', 'document_type', 'document', 'party', 'details'), event[2:])) for event in events]


def event_time(date, creation):
	""" Method to place a record that keeps only a date: at the time it was made when made that day, else at the start of the day """
	return get_datetime(creation) if getdate(creation) == getdate(date) else get_datetime(date)


def get_voucher_details(entries):
	""" Method to get the event and party of every voucher in one query per doctype """
	names = {}
	for row in entries:
		names.setdefault(row.voucher_type, set()).add(row.voucher_no)
	details = {}
	if names.get('Stock Entry'):
		for row in frappe.get_all('Stock Entry', filters={'name': ['in', list(names['Stock Entry'])]},
			fields=['name', 'stock_entry_type', 'jewellery_customer', 'jewellery_supplier']):
			details[('Stock Entry', row.name)] = {'event': _(row.stock_entry_type), 'party': row.jewellery_customer or row.jewellery_supplier}
	for doctype, party_field, sold, returned in (
		('Sales Invoice', 'customer', _('Sold'), _('Returned by customer')),
		('Delivery Note', 'customer', _('Delivered'), _('Returned by customer')),
		('Purchase Receipt', 'supplier', _('Stock received'), _('Returned to supplier'))):
		if names.get(doctype):
			for row in frappe.get_all(doctype, filters={'name': ['in', list(names[doctype])]}, fields=['name', party_field + ' as party', 'is_return']):
				details[(doctype, row.name)] = {'event': returned if row.is_return else sold, 'party': row.party}
	return details
