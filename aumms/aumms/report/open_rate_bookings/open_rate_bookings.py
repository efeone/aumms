# Copyright (c) 2026, efeone and contributors
# For license information, please see license.txt

import frappe
from frappe import _
from frappe.utils import date_diff, flt, nowdate

from aumms.aumms.doctype.customer_scheme.customer_scheme import get_scheme_board_rate


def execute(filters=None):
	filters = frappe._dict(filters or {})
	data = get_data(filters)
	return get_columns(), data, None, None, get_summary(data)


def get_data(filters):
	""" Method to get the bookings with what the booked rate is worth against today's rate """
	conditions = {'status': filters.get('status') or 'Booked'}
	if filters.get('customer'):
		conditions['customer'] = filters.get('customer')
	rows = frappe.get_all('Rate Booking', filters=conditions, order_by='valid_till asc, name asc', fields=[
		'name', 'customer', 'customer_name', 'booking_date', 'item_type', 'purity', 'booked_weight', 'board_rate',
		'advance_amount', 'valid_till', 'status', 'jewellery_invoice'
	])
	today = nowdate()
	rates = {}
	for row in rows:
		key = (row.item_type, row.purity)
		if key not in rates:
			rates[key] = get_scheme_board_rate(row.item_type, row.purity, today)
		row.today_rate = rates[key]
		row.rate_difference = flt((flt(row.today_rate) - flt(row.board_rate)) * flt(row.booked_weight), 2) if row.today_rate else None
		row.days_left = date_diff(row.valid_till, today) if row.valid_till else None
	return rows


def get_columns():
	return [
		{'label': _('Booking'), 'fieldname': 'name', 'fieldtype': 'Link', 'options': 'Rate Booking', 'width': 130},
		{'label': _('Customer'), 'fieldname': 'customer', 'fieldtype': 'Link', 'options': 'Customer', 'width': 160},
		{'label': _('Booked On'), 'fieldname': 'booking_date', 'fieldtype': 'Date', 'width': 100},
		{'label': _('Item Type'), 'fieldname': 'item_type', 'fieldtype': 'Link', 'options': 'Item Type', 'width': 90},
		{'label': _('Purity'), 'fieldname': 'purity', 'fieldtype': 'Link', 'options': 'Purity', 'width': 80},
		{'label': _('Weight'), 'fieldname': 'booked_weight', 'fieldtype': 'Float', 'precision': 3, 'width': 90},
		{'label': _('Booked Rate'), 'fieldname': 'board_rate', 'fieldtype': 'Currency', 'width': 110},
		{'label': _("Today's Rate"), 'fieldname': 'today_rate', 'fieldtype': 'Currency', 'width': 110},
		{'label': _('Rate Difference'), 'fieldname': 'rate_difference', 'fieldtype': 'Currency', 'width': 130},
		{'label': _('Advance'), 'fieldname': 'advance_amount', 'fieldtype': 'Currency', 'width': 110},
		{'label': _('Valid Till'), 'fieldname': 'valid_till', 'fieldtype': 'Date', 'width': 100},
		{'label': _('Days Left'), 'fieldname': 'days_left', 'fieldtype': 'Int', 'width': 85},
		{'label': _('Status'), 'fieldname': 'status', 'fieldtype': 'Data', 'width': 90},
		{'label': _('Invoice'), 'fieldname': 'jewellery_invoice', 'fieldtype': 'Link', 'options': 'Jewellery Invoice', 'width': 140},
	]


def get_summary(data):
	return [
		{'label': _('Bookings'), 'value': len(data), 'datatype': 'Int'},
		{'label': _('Weight Booked'), 'value': flt(sum(flt(row.booked_weight) for row in data), 3), 'datatype': 'Float'},
		{'label': _('Advance Held'), 'value': sum(flt(row.advance_amount) for row in data), 'datatype': 'Currency'},
		{'label': _('Rate Difference'), 'value': sum(flt(row.rate_difference) for row in data), 'datatype': 'Currency',
			'indicator': 'Red' if sum(flt(row.rate_difference) for row in data) > 0 else 'Green'},
	]
