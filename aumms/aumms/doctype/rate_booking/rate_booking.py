# Copyright (c) 2026, efeone and contributors
# For license information, please see license.txt

import frappe
from frappe import _
from frappe.model.document import Document
from frappe.utils import add_days, cint, flt, get_link_to_form, getdate, nowdate

# the terms of the booking, fixed once the advance locks the rate
LOCKED_FIELDS = ('customer', 'booking_date', 'item_type', 'purity', 'booked_weight', 'board_rate', 'advance_amount')


class RateBooking(Document):
	def before_validate(self):
		self.set_defaults()

	def validate(self):
		self.validate_terms_locked()
		if self.status == 'Draft':
			self.set_booked_rate()
		self.set_amounts()

	def on_trash(self):
		if self.advance_payment:
			frappe.throw(_('An advance is collected against {0}. Cancel the booking instead of deleting it.').format(
				frappe.bold(self.name)
			))

	def set_defaults(self):
		''' Method to fill the metal and terms from AuMMS Settings when left empty '''
		settings = frappe.get_cached_doc('AuMMS Settings')
		self.status = self.status or 'Draft'
		self.booking_date = self.booking_date or nowdate()
		self.item_type = self.item_type or settings.scheme_metal_item_type
		self.purity = self.purity or settings.scheme_metal_purity
		if self.status == 'Draft' and not self.advance_percent:
			self.advance_percent = flt(settings.rate_booking_advance_percent)
		if not self.valid_till and cint(settings.rate_booking_validity_days):
			self.valid_till = add_days(self.booking_date, cint(settings.rate_booking_validity_days))

	def validate_terms_locked(self):
		''' Method to keep the booked terms as they were when the advance was collected '''
		if self.is_new() or self.status == 'Draft':
			return
		before = self.get_doc_before_save()
		if not before:
			return
		for fieldname in LOCKED_FIELDS:
			df = self.meta.get_field(fieldname)
			if normalise(df, self.get(fieldname)) != normalise(df, before.get(fieldname)):
				frappe.throw(_('{0} cannot be changed once the rate is booked.').format(_(df.label)))

	def set_booked_rate(self):
		''' Method to take the board rate of the booking day, the rate the customer books '''
		from aumms.aumms.doctype.customer_scheme.customer_scheme import get_scheme_board_rate

		self.board_rate = get_scheme_board_rate(self.item_type, self.purity, self.booking_date)
		if not self.board_rate:
			frappe.throw(_('No Board Rate for {0} {1} on {2} to book.').format(
				self.purity, self.item_type, frappe.format_value(self.booking_date, {'fieldtype': 'Date'})
			))
		if self.valid_till and getdate(self.valid_till) < getdate(self.booking_date):
			frappe.throw(_('Rate Valid Till cannot be before the Booking Date.'))

	def set_amounts(self):
		''' Method to work out the booking value and, before it is collected, the advance '''
		if flt(self.booked_weight) <= 0:
			frappe.throw(_('Booked Weight must be greater than zero.'))
		self.booking_value = flt(flt(self.booked_weight) * flt(self.board_rate), self.precision('booking_value'))
		if self.status == 'Draft' and flt(self.advance_percent):
			self.advance_amount = flt(self.booking_value * flt(self.advance_percent) / 100, self.precision('advance_amount'))

	@frappe.whitelist()
	def collect_advance(self, mode_of_payment, posting_date=None):
		"""
			method to take the booking advance and lock the rate
			args:
				mode_of_payment: how the customer paid
				posting_date: the day it was paid, the booking day when not given
			output: name of the Payment Entry

			The advance waits on the customer's account, the same as any advance, and
			is counted against the bill the booking is used on.
		"""
		self.check_permission('write')
		if self.status != 'Draft':
			frappe.throw(_('Rate Booking {0} is already {1}.').format(frappe.bold(self.name), self.status))
		if flt(self.advance_amount) <= 0:
			frappe.throw(_('Set the Advance Amount to collect.'))

		from erpnext.accounts.party import get_party_account
		from aumms.aumms.doctype.jewellery_invoice.jewellery_invoice import get_mode_of_payment_account

		company = frappe.defaults.get_defaults().company
		posting_date = posting_date or self.booking_date
		payment_entry = frappe.get_doc({
			'doctype': 'Payment Entry',
			'payment_type': 'Receive',
			'company': company,
			'posting_date': posting_date,
			'mode_of_payment': mode_of_payment,
			'party_type': 'Customer',
			'party': self.customer,
			'paid_from': get_party_account('Customer', self.customer, company),
			'paid_to': get_mode_of_payment_account(mode_of_payment, company),
			'paid_amount': flt(self.advance_amount),
			'received_amount': flt(self.advance_amount),
			'reference_no': self.name,
			'reference_date': posting_date,
			'remarks': _('Rate booking advance {0}: {1} of {2} {3} at {4}').format(
				self.name, self.booked_weight, self.purity, self.item_type,
				frappe.format_value(self.board_rate, {'fieldtype': 'Currency'})
			)
		})
		payment_entry.insert(ignore_permissions=True)
		payment_entry.submit()
		self.db_set({'status': 'Booked', 'advance_payment': payment_entry.name})
		return payment_entry.name

	@frappe.whitelist()
	def cancel_booking(self):
		"""
			method to call the booking off

			An advance already collected stays on the customer's account for a later bill.
		"""
		self.check_permission('write')
		if self.status not in ('Draft', 'Booked', 'Expired'):
			frappe.throw(_('Rate Booking {0} is {1} and cannot be cancelled.').format(frappe.bold(self.name), self.status))
		self.db_set('status', 'Cancelled')

	def validate_usable(self, invoice):
		"""
			method to make sure the booking can be billed on a bill
			args:
				invoice: the Jewellery Invoice it is billed on
		"""
		if self.customer != invoice.customer:
			frappe.throw(_('Rate Booking {0} belongs to {1}, not to the customer of this bill.').format(
				frappe.bold(self.name), self.customer_name or self.customer
			))
		if not (self.status == 'Booked' or (self.status == 'Billed' and self.jewellery_invoice == invoice.name)):
			frappe.throw(_('Rate Booking {0} is {1} and cannot be billed.').format(frappe.bold(self.name), self.status))
		if self.valid_till and getdate(invoice.transaction_date or nowdate()) > getdate(self.valid_till):
			frappe.throw(_('Rate Booking {0} expired on {1}.').format(
				frappe.bold(self.name), frappe.format_value(self.valid_till, {'fieldtype': 'Date'})
			))


def normalise(df, value):
	''' Method to bring a value to its field's type, a date set from the desk arriving as text '''
	if df.fieldtype == 'Date':
		return getdate(value) if value else None
	if df.fieldtype in ('Currency', 'Float', 'Int', 'Percent'):
		return flt(value)
	return value


def get_market_rate(item, on_date):
	''' Method to get the day's board rate of an invoice row, the rate it would be billed at '''
	from aumms.aumms.doctype.customer_scheme.customer_scheme import get_scheme_board_rate

	rate = get_scheme_board_rate(item.item_type, item.purity, on_date)
	if not rate:
		frappe.throw(_('Row {0}: no Board Rate for {1} {2} on {3}.').format(
			item.idx, item.purity, item.item_type, frappe.format_value(on_date, {'fieldtype': 'Date'})
		))
	return rate


def apply_rate_booking(invoice):
	"""
		method to bill the booked metal of a Jewellery Invoice at the booked rate
		args:
			invoice: the Jewellery Invoice, before its items are priced

		Rows of the booked metal and purity take the booked rate on their weight, until
		the booked weight is used up, and the day's rate on the rest. The day's rate is
		read again each time, so saving the bill twice does not book the rate twice, and
		taking the booking off puts the rows back on the day's rate.
	"""
	on_date = invoice.transaction_date or nowdate()
	before = invoice.get_doc_before_save()
	if not invoice.rate_booking:
		invoice.rate_booking_details = None
		if before and before.get('rate_booking'):
			for item in invoice.items:
				if item.item_type and item.purity and flt(item.gold_weight):
					item.board_rate = get_market_rate(item, on_date)
		return
	if invoice.transaction_type == 'Purchase':
		frappe.throw(_('A rate booking is billed on a Sales or Exchange bill only.'))

	booking = frappe.get_doc('Rate Booking', invoice.rate_booking)
	booking.validate_usable(invoice)
	left, used, saved = flt(booking.booked_weight), 0, 0
	for item in invoice.items:
		if item.item_type != booking.item_type or item.purity != booking.purity or not flt(item.gold_weight):
			continue
		market = get_market_rate(item, on_date)
		if left <= 0:
			item.board_rate = market
			continue
		booked = min(flt(booking.board_rate), market)
		weight = min(flt(item.gold_weight), left)
		item.board_rate = flt((booked * weight + market * (flt(item.gold_weight) - weight)) / flt(item.gold_weight), item.precision('board_rate'))
		left -= weight
		used += weight
		saved += (market - booked) * weight

	money = lambda value: frappe.format_value(value, {'fieldtype': 'Currency'})
	invoice.rate_booking_details = _('{0}: {1} of {2} booked at {3} billed, saving {4} in the item rates').format(
		booking.name, flt(used, 3), flt(booking.booked_weight, 3), money(booking.board_rate), money(saved)
	)


def bill_rate_booking(invoice):
	"""
		method to mark the booking of a submitted Jewellery Invoice billed

		Its advance is counted against the bill from then on.
	"""
	if not invoice.rate_booking:
		return
	booking = frappe.get_doc('Rate Booking', invoice.rate_booking)
	if booking.status != 'Booked':
		return
	if booking.advance_payment:
		frappe.db.set_value('Payment Entry', booking.advance_payment, 'jewellery_invoice', invoice.name)
	booking.db_set({'status': 'Billed', 'jewellery_invoice': invoice.name})


def release_rate_booking(invoice):
	"""
		method to give the booking back when its bill is cancelled

		The advance comes off the bill and the booking can be billed again.
	"""
	if not invoice.rate_booking:
		return
	booking = frappe.get_doc('Rate Booking', invoice.rate_booking)
	if booking.status != 'Billed' or booking.jewellery_invoice != invoice.name:
		return
	if booking.advance_payment:
		frappe.db.set_value('Payment Entry', booking.advance_payment, 'jewellery_invoice', None)
	booking.db_set({'status': 'Booked', 'jewellery_invoice': None})


def payment_entry_on_cancel(doc, method=None):
	"""
		method to take a booking back to Draft when its advance is cancelled

		Without the advance the rate is not locked, so a booking not yet billed has to
		be collected again. A billed one stays billed at the rate it was billed at.
	"""
	for name in frappe.get_all('Rate Booking', filters={'advance_payment': doc.name}, pluck='name'):
		booking = frappe.get_doc('Rate Booking', name)
		values = {'advance_payment': None}
		if booking.status == 'Booked':
			values['status'] = 'Draft'
		booking.db_set(values)
		frappe.msgprint(_('The advance of Rate Booking {0} is cancelled.').format(get_link_to_form('Rate Booking', name)), alert=True)


def expire_rate_bookings():
	"""
		method run every day to close the bookings whose rate is no longer valid

		An advance already collected stays on the customer's account for a later bill.
	"""
	for name in frappe.get_all('Rate Booking', filters={
		'status': ['in', ('Draft', 'Booked')],
		'valid_till': ['<', getdate(nowdate())]
	}, pluck='name'):
		frappe.db.set_value('Rate Booking', name, 'status', 'Expired', update_modified=False)
