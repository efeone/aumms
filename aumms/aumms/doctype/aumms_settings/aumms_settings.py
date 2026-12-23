# Copyright (c) 2023, efeone and contributors
# For license information, please see license.txt

import frappe
from frappe import _
from frappe.model.document import Document

class AuMMSSettings(Document):
	def validate(self):
		self.validate_board_rate_purities()

	def validate_board_rate_purities(self):
		"""
			method to make sure the purities priced off each other are enough to price one

			A Board Rate is spread from its own purity to the others listed, so the list
			needs at least two purities for a rate to be worked out at all.
		"""
		if not self.create_board_rates_for_other_purities:
			return
		purities = {row.purity for row in self.board_rate_purities}
		if len(purities) < 2:
			frappe.throw(
				_('Select at least two Purities to create Board Rates for other purities.'),
				title = _('Purities Missing')
			)
