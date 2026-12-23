# Copyright (c) 2026, efeone and contributors
# For license information, please see license.txt

import frappe
from frappe import _
from frappe.utils import flt, getdate, nowdate


def execute(filters=None):
	"""
		The money paid into schemes is held for the customers until a scheme is redeemed
		or moved to advance. The report shows what is held per plan as on a day, and
		checks it against the balance of the scheme deposit account.
	"""
	filters = frappe._dict(filters or {})
	data, total, ledger_balance = get_data(filters)
	return get_columns(), data, None, get_chart(data), get_summary(total, ledger_balance)


def get_data(filters):
	upto = getdate(filters.get('upto_date') or nowdate())
	collected = frappe.db.sql("""
		select scheme.scheme_plan, sum(instalment.amount) as amount
		from `tabCustomer Scheme` scheme
		join `tabCustomer Scheme Instalment` instalment
			on instalment.parent = scheme.name and instalment.parenttype = 'Customer Scheme'
		where instalment.status = 'Paid' and instalment.paid_date <= %(upto)s
		group by scheme.scheme_plan
	""", {'upto': upto}, as_dict=True)
	collected = {row.scheme_plan: flt(row.amount) for row in collected}

	plans = {}
	schemes = frappe.get_all('Customer Scheme', filters={'start_date': ['<=', upto]},
		fields=['scheme_plan', 'total_paid', 'total_weight', 'closed_on'])
	for scheme in schemes:
		plan = plans.setdefault(scheme.scheme_plan, frappe._dict(
			scheme_plan=scheme.scheme_plan, open_schemes=0, collected=collected.get(scheme.scheme_plan, 0), released=0, metal_owed=0
		))
		# a scheme closed after the day was still open on it
		if scheme.closed_on and getdate(scheme.closed_on) <= upto:
			plan.released += flt(scheme.total_paid)
		else:
			plan.open_schemes += 1
			plan.metal_owed += flt(scheme.total_weight)

	data, total = [], frappe._dict(scheme_plan=_('Total'), open_schemes=0, collected=0, released=0, balance=0, metal_owed=0, bold=1)
	for plan in sorted(plans.values(), key=lambda row: row.scheme_plan or ''):
		plan.balance = flt(plan.collected - plan.released, 2)
		plan.metal_owed = flt(plan.metal_owed, 3)
		for key in ('open_schemes', 'collected', 'released', 'balance', 'metal_owed'):
			total[key] += plan[key]
		data.append(plan)
	total.metal_owed = flt(total.metal_owed, 3)
	if data:
		data.append(total)
	return data, total, get_ledger_balance(upto)


def get_ledger_balance(upto):
	""" Method to get the balance of the scheme deposit account as on a day, None when it is not set """
	account = frappe.db.get_single_value('AuMMS Settings', 'scheme_deposit_account')
	if not account:
		return None
	balance = frappe.db.sql("""
		select sum(credit) - sum(debit) from `tabGL Entry`
		where account = %(account)s and is_cancelled = 0 and posting_date <= %(upto)s
	""", {'account': account, 'upto': upto})
	return flt(balance[0][0]) if balance else 0


def get_columns():
	return [
		{'label': _('Plan'), 'fieldname': 'scheme_plan', 'fieldtype': 'Link', 'options': 'Scheme Plan', 'width': 200},
		{'label': _('Open Schemes'), 'fieldname': 'open_schemes', 'fieldtype': 'Int', 'width': 120},
		{'label': _('Instalments Collected'), 'fieldname': 'collected', 'fieldtype': 'Currency', 'width': 170},
		{'label': _('Redeemed / Moved to Advance'), 'fieldname': 'released', 'fieldtype': 'Currency', 'width': 210},
		{'label': _('Held for Customers'), 'fieldname': 'balance', 'fieldtype': 'Currency', 'width': 160},
		{'label': _('Metal Owed on Weight Schemes'), 'fieldname': 'metal_owed', 'fieldtype': 'Float', 'precision': 3, 'width': 210},
	]


def get_chart(data):
	rows = [row for row in data if not row.get('bold')]
	if not rows:
		return None
	return {
		'data': {'labels': [row.scheme_plan for row in rows], 'datasets': [{'name': _('Held for Customers'), 'values': [row.balance for row in rows]}]},
		'type': 'bar'
	}


def get_summary(total, ledger_balance):
	summary = [
		{'label': _('Held for Customers'), 'value': total.balance, 'datatype': 'Currency', 'indicator': 'Blue'},
		{'label': _('Metal Owed'), 'value': total.metal_owed, 'datatype': 'Float'},
	]
	if ledger_balance is not None:
		matches = abs(flt(ledger_balance) - flt(total.balance)) < 0.01
		summary.append({'label': _('Deposit Account Balance'), 'value': ledger_balance, 'datatype': 'Currency',
			'indicator': 'Green' if matches else 'Red'})
	return summary
