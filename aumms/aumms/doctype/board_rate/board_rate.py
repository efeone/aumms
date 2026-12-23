# Copyright (c) 2023, efeone and contributors
# For license information, please see license.txt

import frappe
from frappe.model.document import Document
from frappe import _
from frappe.utils import flt, fmt_money, get_link_to_form

class BoardRate(Document):
	def validate(self):
		# check uom is a purity uom
		if self.uom:
			uom_is_a_purity_uom(self.uom)

		# check validation over date
		time_validation_for_boardrate(self.date, self.time, self.item_type, self.purity)

	def before_insert(self):
		# set title for board_rate
		self.set_title()

	def on_submit(self):
		self.create_rates_for_other_purities()

	def on_cancel(self):
		self.cancel_rates_created_from_this()

	def get_linked_purities(self):
		"""
			method to get the purities priced off this rate
			output: list of purity names, else an empty list

			Purities carry no metal of their own, so AuMMS Settings lists the ones that
			are priced from each other. A rate is only spread to the others when its own
			purity is one of them, which keeps a gold rate from pricing a silver purity.
		"""
		settings = frappe.get_cached_doc('AuMMS Settings')
		if not settings.create_board_rates_for_other_purities:
			return []
		purities = [row.purity for row in settings.board_rate_purities]
		return purities if self.purity in purities else []

	def create_rates_for_other_purities(self):
		"""
			method to raise the board rates of the other purities from this one

			A purity is priced in proportion to its fineness, so each rate is this rate
			divided by this purity and multiplied by the other. A rate raised here is
			never spread again, and a purity already priced at this date and time, draft
			or submitted, is left as it is.
		"""
		if self.created_from or flt(self.board_rate) <= 0:
			return
		purities = self.get_linked_purities()
		if not purities:
			return

		source_percentage = flt(frappe.db.get_value('Purity', self.purity, 'purity_percentage'))
		if source_percentage <= 0:
			return

		created = []
		for purity in purities:
			if purity == self.purity:
				continue
			if frappe.db.exists('Board Rate', {
				'item_type': self.item_type,
				'purity': purity,
				'date': self.date,
				'time': self.time,
				'docstatus': ['<', 2]
			}):
				continue
			target_percentage = flt(frappe.db.get_value('Purity', purity, 'purity_percentage'))
			if target_percentage <= 0:
				continue

			board_rate = frappe.get_doc({
				'doctype': 'Board Rate',
				'naming_series': self.naming_series,
				'item_type': self.item_type,
				'purity': purity,
				'uom': self.uom,
				'date': self.date,
				'time': self.time,
				'is_purity_item': self.is_purity_item,
				'board_rate': flt(flt(self.board_rate) / source_percentage * target_percentage, self.precision('board_rate')),
				'created_from': self.name
			})
			board_rate.insert(ignore_permissions = True)
			board_rate.submit()
			created.append(board_rate)

		if created:
			frappe.msgprint(
				_('Board Rates created from {0} {1}:').format(self.purity, fmt_money(self.board_rate, currency = self.get_currency()))
				+ '<br>' + '<br>'.join(
					'{0} {1} ({2})'.format(
						rate.purity, fmt_money(rate.board_rate, currency = self.get_currency()),
						get_link_to_form('Board Rate', rate.name)
					) for rate in created
				),
				indicator = 'green',
				alert = True
			)

	def cancel_rates_created_from_this(self):
		"""
			method to take back the rates this rate priced

			They stand on this rate alone, so they go with it. A rate already cancelled on
			its own is passed over.
		"""
		for name in frappe.get_all(
			'Board Rate',
			filters = {'created_from': self.name, 'docstatus': 1},
			pluck = 'name'
		):
			frappe.get_doc('Board Rate', name).cancel()

	def get_currency(self):
		''' Method to get the currency the rate is quoted in, the default company's '''
		company = frappe.defaults.get_defaults().company
		return frappe.get_cached_value('Company', company, 'default_currency') if company else None

	def set_title(self):
		# set title for board_rate
		self.title = self.item_type + '-' + self.purity + '-' + str(self.board_rate)

def uom_is_a_purity_uom(uom):
	"""
	function to check uom is a purity uom
		args:
			uom: name of uom document
		output: a message iff uom is not a purity uom
	"""
	if not frappe.db.exists('UOM', {'name': uom, 'is_purity_uom': 1}):
		frappe.throw(_('{} is not a purity uom'.format(uom)))

def time_validation_for_boardrate(date, time, item_type, purity):
	"""
	function to validate date for board rate over item type
	"""

	if frappe.db.exists('Board Rate', {'date': date, 'time': time, 'item_type': item_type,'purity': purity, 'docstatus': 1}):
		frappe.throw(_("{0} {1}'s  board rate is already set on {2} at {3} ".format(purity,item_type,  date, time)))
