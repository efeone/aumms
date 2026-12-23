# Copyright (c) 2026, efeone and contributors
# For license information, please see license.txt

import frappe
from frappe import _
from frappe.model.document import Document
from frappe.utils import add_months, cint, date_diff, flt, get_link_to_form, getdate, nowdate

from aumms.aumms.doctype.jewellery_invoice.jewellery_invoice import get_mode_of_payment_account

# the terms an instalment is collected on, fixed once money is paid into the scheme
LOCKED_FIELDS = ('customer', 'scheme_plan', 'monthly_amount', 'start_date')


class CustomerScheme(Document):
	def validate(self):
		self.set_plan_details()
		self.validate_terms_locked()
		self.validate_monthly_amount()
		self.validate_members()
		self.set_instalments()
		self.set_totals()
		self.set_status()

	def on_trash(self):
		if self.get_paid_instalments():
			frappe.throw(_('{0} has instalments paid into it and cannot be deleted.').format(frappe.bold(self.name)))

	def set_plan_details(self):
		"""
			method to copy the plan's terms onto the scheme

			A weight scheme saves metal of the kind AuMMS Settings names, so that metal is
			stamped on the scheme when it is opened and kept, the setting being free to
			change for schemes opened later.
		"""
		plan = frappe.get_cached_doc('Scheme Plan', self.scheme_plan)
		if self.is_new() and plan.disabled:
			frappe.throw(_('Scheme Plan {0} is disabled.').format(frappe.bold(plan.name)))
		self.scheme_type = plan.scheme_type
		self.duration_months = plan.duration_months
		self.maturity_date = add_months(self.start_date, cint(plan.duration_months))

		if self.scheme_type == 'Weight' and not (self.metal_item_type and self.metal_purity):
			settings = frappe.get_cached_doc('AuMMS Settings')
			if not (settings.scheme_metal_item_type and settings.scheme_metal_purity):
				frappe.throw(_('Set Weight Scheme Metal and Weight Scheme Purity in AuMMS Settings to open a weight scheme.'))
			self.metal_item_type = settings.scheme_metal_item_type
			self.metal_purity = settings.scheme_metal_purity

	def validate_terms_locked(self):
		"""
			method to keep the terms a scheme was paid into on from being changed
		"""
		if self.is_new() or not self.get_paid_instalments():
			return
		before = self.get_doc_before_save()
		if not before:
			return
		changed = [
			self.meta.get_label(field) for field in LOCKED_FIELDS
			if normalise(self.meta.get_field(field), self.get(field)) != normalise(self.meta.get_field(field), before.get(field))
		]
		if changed:
			frappe.throw(_('{0} cannot be changed once an instalment is paid.').format(', '.join(changed)))

	def validate_monthly_amount(self):
		if flt(self.monthly_amount) <= 0:
			frappe.throw(_('Monthly Amount must be greater than zero.'))
		min_instalment = flt(frappe.get_cached_value('Scheme Plan', self.scheme_plan, 'min_instalment'))
		if min_instalment and flt(self.monthly_amount) < min_instalment:
			frappe.throw(_('Monthly Amount for {0} must be at least {1}.').format(
				frappe.bold(self.scheme_plan), frappe.format_value(min_instalment, {'fieldtype': 'Currency'})
			))

	def validate_members(self):
		if self.scheme_type == 'Family' and not self.members:
			frappe.throw(_('Add the family members who pay into a Family scheme.'))

	def set_instalments(self):
		"""
			method to lay out the instalments the scheme is paid in

			One instalment falls due each month from the start date. A paid instalment is
			left as it was paid, and the ones still pending follow the monthly amount.
		"""
		if not self.instalments:
			for month in range(cint(self.duration_months)):
				self.append('instalments', {
					'due_date': add_months(self.start_date, month),
					'amount': self.monthly_amount,
					'status': 'Pending'
				})
		for idx, row in enumerate(self.instalments, start=1):
			row.instalment_no = idx
			if row.status != 'Paid':
				row.amount = self.monthly_amount

	def set_totals(self):
		paid = self.get_paid_instalments()
		pending = [row for row in self.instalments if row.status != 'Paid']
		self.instalments_paid = len(paid)
		self.total_paid = sum(flt(row.amount) for row in paid)
		self.total_weight = flt(sum(flt(row.metal_weight) for row in paid), 3)
		self.average_rate = flt(self.total_paid / self.total_weight, 2) if self.total_weight else 0
		self.next_due_date = pending[0].due_date if pending else None
		self.next_due_amount = flt(pending[0].amount) if pending else 0

	def set_status(self):
		"""
			method to work out where the scheme stands from its instalments

			A scheme is Matured once every instalment is paid, and Overdue while its
			oldest unpaid instalment is more than the grace days past its due date.
		"""
		self.status = self.get_status()

	def get_status(self):
		pending = [row for row in self.instalments if row.status != 'Paid']
		if not pending:
			return 'Matured'
		grace_days = cint(frappe.db.get_single_value('AuMMS Settings', 'scheme_grace_days'))
		if date_diff(getdate(nowdate()), getdate(pending[0].due_date)) > grace_days:
			return 'Overdue'
		return 'Active'

	def get_paid_instalments(self):
		return [row for row in self.instalments if row.status == 'Paid']

	@frappe.whitelist()
	def collect_instalment(self, mode_of_payment, amount=None, posting_date=None):
		"""
			method to take the next instalment into the scheme
			args:
				mode_of_payment: how the customer paid
				amount: the amount paid, the instalment's own amount when not given
				posting_date: the day it was paid, today when not given
			output: dict of the Journal Entry and what the instalment bought

			The money is held for the customer until the scheme is redeemed, so it is
			posted to the scheme deposit account and not to sales. A weight scheme turns
			the instalment into metal at the board rate of the day it is paid.
		"""
		self.check_permission('write')
		if self.status not in ('Active', 'Overdue'):
			frappe.throw(_('{0} is {1}. Instalments are collected on an Active or Overdue scheme only.').format(
				frappe.bold(self.name), self.status
			))
		pending = [row for row in self.instalments if row.status != 'Paid']
		if not pending:
			frappe.throw(_('Every instalment of {0} is already paid.').format(frappe.bold(self.name)))
		row = pending[0]

		posting_date = posting_date or nowdate()
		amount = flt(amount) or flt(row.amount)
		if amount <= 0:
			frappe.throw(_('The amount collected must be greater than zero.'))

		company = frappe.defaults.get_defaults().company
		deposit_account = get_scheme_deposit_account(company)
		payment_account = get_mode_of_payment_account(mode_of_payment, company)

		board_rate, metal_weight = 0, 0
		if self.scheme_type == 'Weight':
			board_rate = get_scheme_board_rate(self.metal_item_type, self.metal_purity, posting_date)
			if not board_rate:
				frappe.throw(_('No Board Rate for {0} {1} on {2}, so the instalment cannot be turned into metal.').format(
					self.metal_purity, self.metal_item_type, frappe.format_value(posting_date, {'fieldtype': 'Date'})
				))
			metal_weight = flt(amount / board_rate, 3)

		remark = _('Instalment {0} of {1} on {2} ({3}) for {4}').format(
			row.instalment_no, len(self.instalments), self.name, self.scheme_plan, self.customer_name or self.customer
		)
		if metal_weight:
			remark += _(', {0} of {1} {2} at {3}').format(
				metal_weight, self.metal_purity, self.metal_item_type, frappe.format_value(board_rate, {'fieldtype': 'Currency'})
			)

		journal_entry = frappe.get_doc({
			'doctype': 'Journal Entry',
			'voucher_type': 'Journal Entry',
			'company': company,
			'posting_date': posting_date,
			'cheque_no': self.name,
			'cheque_date': posting_date,
			'mode_of_payment': mode_of_payment,
			'user_remark': remark,
			'accounts': [
				{'account': payment_account, 'debit_in_account_currency': amount},
				{'account': deposit_account, 'credit_in_account_currency': amount}
			]
		})
		journal_entry.insert(ignore_permissions=True)
		journal_entry.submit()

		row.update({
			'status': 'Paid',
			'amount': amount,
			'paid_date': posting_date,
			'board_rate': board_rate,
			'metal_weight': metal_weight,
			'mode_of_payment': mode_of_payment,
			'journal_entry': journal_entry.name
		})
		self.save(ignore_permissions=True)

		return {
			'journal_entry': journal_entry.name,
			'instalment': row.instalment_no,
			'board_rate': board_rate,
			'metal_weight': metal_weight,
			'status': self.status
		}


def normalise(df, value):
	''' Method to bring a value to its field's type, a date set from the desk arriving as text '''
	if df.fieldtype == 'Date':
		return getdate(value) if value else None
	if df.fieldtype in ('Currency', 'Float', 'Int'):
		return flt(value)
	return value


def get_scheme_deposit_account(company):
	"""
		method to get the account scheme instalments are held in
		output: name of the account, checked to be a liability of the company
	"""
	account = frappe.db.get_single_value('AuMMS Settings', 'scheme_deposit_account')
	if not account:
		frappe.throw(_('Set Scheme Deposit Account in AuMMS Settings to collect scheme instalments.'))
	details = frappe.get_cached_value('Account', account, ['company', 'root_type', 'is_group'], as_dict=True)
	if details.company != company or details.root_type != 'Liability' or details.is_group:
		frappe.throw(_('Scheme Deposit Account {0} must be a Liability ledger of {1}.').format(frappe.bold(account), company))
	return account


@frappe.whitelist()
def get_scheme_board_rate(item_type, purity, posting_date=None):
	"""
		method to get the board rate an instalment buys metal at
		output: the latest submitted rate of the day, else 0

		A board rate is set for a day, the same as it is for billing, so a day without
		one has no rate rather than borrowing an older one.
	"""
	rate = frappe.get_all(
		'Board Rate',
		filters={'item_type': item_type, 'purity': purity, 'date': getdate(posting_date or nowdate()), 'docstatus': 1},
		fields=['board_rate'],
		order_by='time desc, creation desc',
		limit=1
	)
	return flt(rate[0].board_rate) if rate else 0


def journal_entry_on_cancel(doc, method=None):
	"""
		method to put an instalment back to pending when its Journal Entry is cancelled

		The Journal Entry is the receipt of the instalment, so without it the instalment
		was never paid and the scheme's totals and status are worked out again.
	"""
	rows = frappe.get_all(
		'Customer Scheme Instalment',
		filters={'journal_entry': doc.name, 'parenttype': 'Customer Scheme'},
		fields=['parent', 'name']
	)
	for row in rows:
		scheme = frappe.get_doc('Customer Scheme', row.parent)
		instalment = scheme.get('instalments', {'name': row.name})[0]
		instalment.update({
			'status': 'Pending',
			'paid_date': None,
			'board_rate': 0,
			'metal_weight': 0,
			'mode_of_payment': None,
			'journal_entry': None
		})
		scheme.flags.ignore_permissions = True
		scheme.save()
		frappe.msgprint(
			_('Instalment {0} of {1} is pending again.').format(instalment.instalment_no, get_link_to_form('Customer Scheme', scheme.name)),
			alert=True
		)
