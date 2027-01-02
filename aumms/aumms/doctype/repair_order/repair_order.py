# Copyright (c) 2027, efeone and contributors
# For license information, please see license.txt

import frappe
from frappe import _
from frappe.model.document import Document
from frappe.utils import flt, formatdate, getdate

# the dates a piece goes through, each one no earlier than the one before it
DATE_ORDER = (('received_on', 'Received On'), ('sent_on', 'Sent On'), ('returned_on', 'Returned On'), ('delivered_on', 'Delivered On'))


class RepairOrder(Document):
	def before_validate(self):
		if not self.company:
			self.company = frappe.defaults.get_user_default('Company') or frappe.db.get_single_value('Global Defaults', 'default_company')

	def validate(self):
		self.validate_dates()
		self.set_status()
		self.warn_weight_loss()

	def validate_dates(self):
		''' Method to keep the dates in the order the piece goes through them '''
		previous = None
		for fieldname, label in DATE_ORDER:
			value = self.get(fieldname)
			if not value:
				continue
			if previous and getdate(value) < getdate(self.get(previous[0])):
				frappe.throw(_('{0} ({1}) cannot be before {2} ({3}).').format(
					_(label), formatdate(value), _(previous[1]), formatdate(self.get(previous[0]))), title=_('Dates Out of Order'))
			previous = (fieldname, label)
		if self.returned_on and not self.sent_on:
			frappe.throw(_('Set Sent On before Returned On.'), title=_('Dates Out of Order'))
		if self.expected_on and self.sent_on and getdate(self.expected_on) < getdate(self.sent_on):
			frappe.throw(_('Expected Back cannot be before Sent On.'), title=_('Dates Out of Order'))

	def set_status(self):
		''' Method to set the status from the dates. It is never set by hand. '''
		if self.delivered_on:
			self.status = 'Delivered'
		elif self.returned_on:
			self.status = 'Ready'
		elif self.sent_on:
			self.status = 'With Smith'
		else:
			self.status = 'Received'

	def warn_weight_loss(self):
		''' Method to warn when the piece comes back lighter than it was received '''
		if self.weight_returned and self.weight_received and flt(self.weight_returned, 3) < flt(self.weight_received, 3):
			frappe.msgprint(_('Weight Returned {0} g is less than Weight Received {1} g, a loss of {2} g.').format(
				flt(self.weight_returned, 3), flt(self.weight_received, 3), flt(self.weight_received - self.weight_returned, 3)),
				title=_('Weight Loss'), indicator='orange')
