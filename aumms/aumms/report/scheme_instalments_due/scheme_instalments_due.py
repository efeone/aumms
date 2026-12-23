# Copyright (c) 2026, efeone and contributors
# For license information, please see license.txt

import frappe
from frappe import _
from frappe.utils import date_diff, flt, getdate, nowdate


def execute(filters=None):
	filters = frappe._dict(filters or {})
	data = get_data(filters)
	return get_columns(), data, None, None, get_summary(data)


def get_data(filters):
	""" Method to get the unpaid instalments of open schemes falling due up to a day """
	upto = getdate(filters.get('upto_date') or nowdate())
	values = {'upto': upto, 'customer': filters.get('customer'), 'scheme_plan': filters.get('scheme_plan')}
	conditions = ''
	if filters.get('customer'):
		conditions += ' and scheme.customer = %(customer)s'
	if filters.get('scheme_plan'):
		conditions += ' and scheme.scheme_plan = %(scheme_plan)s'
	rows = frappe.db.sql("""
		select
			scheme.name as scheme, scheme.customer, scheme.customer_name, scheme.scheme_plan,
			instalment.instalment_no, instalment.due_date, instalment.amount, customer.mobile_no
		from `tabCustomer Scheme` scheme
		join `tabCustomer Scheme Instalment` instalment
			on instalment.parent = scheme.name and instalment.parenttype = 'Customer Scheme'
		left join `tabCustomer` customer on customer.name = scheme.customer
		where scheme.status in ('Active', 'Overdue') and instalment.status = 'Pending'
			and instalment.due_date <= %(upto)s {conditions}
		order by instalment.due_date asc, scheme.name asc
	""".format(conditions=conditions), values, as_dict=True)
	for row in rows:
		row.days_late = max(0, date_diff(upto, row.due_date))
	return rows


def get_columns():
	return [
		{'label': _('Due Date'), 'fieldname': 'due_date', 'fieldtype': 'Date', 'width': 100},
		{'label': _('Days Late'), 'fieldname': 'days_late', 'fieldtype': 'Int', 'width': 90},
		{'label': _('Scheme'), 'fieldname': 'scheme', 'fieldtype': 'Link', 'options': 'Customer Scheme', 'width': 130},
		{'label': _('Customer'), 'fieldname': 'customer', 'fieldtype': 'Link', 'options': 'Customer', 'width': 160},
		{'label': _('Customer Name'), 'fieldname': 'customer_name', 'fieldtype': 'Data', 'width': 160},
		{'label': _('Mobile'), 'fieldname': 'mobile_no', 'fieldtype': 'Data', 'width': 120},
		{'label': _('Plan'), 'fieldname': 'scheme_plan', 'fieldtype': 'Link', 'options': 'Scheme Plan', 'width': 160},
		{'label': _('Instalment'), 'fieldname': 'instalment_no', 'fieldtype': 'Int', 'width': 90},
		{'label': _('Amount'), 'fieldname': 'amount', 'fieldtype': 'Currency', 'width': 120},
	]


def get_summary(data):
	return [
		{'label': _('Instalments Due'), 'value': len(data), 'datatype': 'Int'},
		{'label': _('Amount Due'), 'value': sum(flt(row.amount) for row in data), 'datatype': 'Currency', 'indicator': 'Red'},
	]
