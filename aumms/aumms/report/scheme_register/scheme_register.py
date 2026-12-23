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
	""" Method to get every scheme, with how far it is paid """
	conditions = {}
	for fieldname in ('customer', 'scheme_plan', 'scheme_type', 'status'):
		if filters.get(fieldname):
			conditions[fieldname] = filters.get(fieldname)
	if filters.get('from_date') and filters.get('to_date'):
		conditions['start_date'] = ['between', (filters.from_date, filters.to_date)]
	rows = frappe.get_all('Customer Scheme', filters=conditions, order_by='start_date asc, name asc', fields=[
		'name', 'customer', 'customer_name', 'scheme_plan', 'scheme_type', 'start_date', 'maturity_date', 'monthly_amount',
		'duration_months', 'instalments_paid', 'total_paid', 'total_weight', 'average_rate', 'next_due_date', 'status',
		'benefit_amount', 'redeemed_invoice', 'closed_on'
	])
	for row in rows:
		row.progress = '{0} / {1}'.format(row.instalments_paid or 0, row.duration_months or 0)
	return rows


def get_columns():
	return [
		{'label': _('Scheme'), 'fieldname': 'name', 'fieldtype': 'Link', 'options': 'Customer Scheme', 'width': 130},
		{'label': _('Customer'), 'fieldname': 'customer', 'fieldtype': 'Link', 'options': 'Customer', 'width': 160},
		{'label': _('Plan'), 'fieldname': 'scheme_plan', 'fieldtype': 'Link', 'options': 'Scheme Plan', 'width': 160},
		{'label': _('Type'), 'fieldname': 'scheme_type', 'fieldtype': 'Data', 'width': 80},
		{'label': _('Start'), 'fieldname': 'start_date', 'fieldtype': 'Date', 'width': 100},
		{'label': _('Maturity'), 'fieldname': 'maturity_date', 'fieldtype': 'Date', 'width': 100},
		{'label': _('Monthly'), 'fieldname': 'monthly_amount', 'fieldtype': 'Currency', 'width': 110},
		{'label': _('Paid'), 'fieldname': 'progress', 'fieldtype': 'Data', 'width': 70},
		{'label': _('Total Paid'), 'fieldname': 'total_paid', 'fieldtype': 'Currency', 'width': 120},
		{'label': _('Metal Saved'), 'fieldname': 'total_weight', 'fieldtype': 'Float', 'precision': 3, 'width': 100},
		{'label': _('Average Rate'), 'fieldname': 'average_rate', 'fieldtype': 'Currency', 'width': 110},
		{'label': _('Next Due'), 'fieldname': 'next_due_date', 'fieldtype': 'Date', 'width': 100},
		{'label': _('Status'), 'fieldname': 'status', 'fieldtype': 'Data', 'width': 120},
		{'label': _('Benefit'), 'fieldname': 'benefit_amount', 'fieldtype': 'Currency', 'width': 110},
		{'label': _('Redeemed On'), 'fieldname': 'redeemed_invoice', 'fieldtype': 'Link', 'options': 'Jewellery Invoice', 'width': 140},
		{'label': _('Closed On'), 'fieldname': 'closed_on', 'fieldtype': 'Date', 'width': 100},
	]


def get_chart(data):
	counts = {}
	for row in data:
		counts[row.status] = counts.get(row.status, 0) + 1
	if not counts:
		return None
	return {
		'data': {'labels': [_(status) for status in counts], 'datasets': [{'name': _('Schemes'), 'values': list(counts.values())}]},
		'type': 'donut'
	}


def get_summary(data):
	return [
		{'label': _('Schemes'), 'value': len(data), 'datatype': 'Int'},
		{'label': _('Total Collected'), 'value': sum(flt(row.total_paid) for row in data), 'datatype': 'Currency'},
		{'label': _('Metal Saved'), 'value': flt(sum(flt(row.total_weight) for row in data), 3), 'datatype': 'Float'},
	]
