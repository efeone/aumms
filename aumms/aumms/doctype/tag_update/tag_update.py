# Copyright (c) 2027, efeone and contributors
# For license information, please see license.txt

import frappe
from frappe import _
from frappe.model.document import Document
from frappe.utils import flt, get_link_to_form

# each new weight and the field it changes on the tag, with the field its old value is kept in
WEIGHTS = (
	('new_gold_weight', 'gold_weight', 'current_gold_weight', 'Net Wt'),
	('new_gross_weight', 'weight_per_unit', 'current_gross_weight', 'Gross Wt'),
	('new_stone_weight', 'stone_weight', 'current_stone_weight', 'Stone Wt'),
)


class TagUpdate(Document):
	def validate(self):
		self.validate_new_weights()

	def before_submit(self):
		self.validate_tag_in_stock()
		self.set_current_weights()
		self.validate_new_weights()

	def on_submit(self):
		self.update_tag({tag_field: self.get(new) for new, tag_field, current, label in WEIGHTS if self.get(new)})

	def before_cancel(self):
		self.validate_no_later_update()

	def on_cancel(self):
		# the weights this update changed go back to what they were before it
		self.update_tag({tag_field: self.get(current) for new, tag_field, current, label in WEIGHTS if self.get(new)})

	def validate_new_weights(self):
		''' Method to check the new weights make sense '''
		if not any(self.get(new) for new, tag_field, current, label in WEIGHTS):
			frappe.throw(_('Enter at least one new weight.'), title=_('Nothing to Update'))
		for new, tag_field, current, label in WEIGHTS:
			if self.get(new) is not None and self.get(new) != '' and flt(self.get(new)) < 0:
				frappe.throw(_('New {0} must be more than zero.').format(_(label)))
		net = flt(self.new_gold_weight or self.current_gold_weight, 3)
		gross = flt(self.new_gross_weight or self.current_gross_weight, 3)
		if gross and net > gross:
			frappe.throw(_('Net Wt {0} cannot be more than Gross Wt {1}.').format(net, gross), title=_('Invalid Weights'))

	def validate_tag_in_stock(self):
		''' Method to allow updates only on pieces still in stock, not on sold ones '''
		item = frappe.db.get_value('AuMMS Item', self.item, ['disabled', 'item'], as_dict=True)
		in_stock = flt(frappe.db.sql('''select sum(actual_qty) from `tabBin` where item_code = %s''', item.item or self.item)[0][0])
		if item.disabled or in_stock <= 0:
			frappe.throw(_('Tag {0} is not in stock. Only pieces in stock can be updated.').format(frappe.bold(self.item)), title=_('Tag Not in Stock'))

	def set_current_weights(self):
		''' Method to keep the weights the tag has right now, so a cancel can put them back '''
		values = frappe.db.get_value('AuMMS Item', self.item, [tag_field for new, tag_field, current, label in WEIGHTS], as_dict=True)
		for new, tag_field, current, label in WEIGHTS:
			self.set(current, flt(values.get(tag_field)))

	def validate_no_later_update(self):
		''' Method to keep the history in order: a later update of the same tag is cancelled first '''
		later = frappe.db.get_value('Tag Update', {'item': self.item, 'docstatus': 1, 'name': ['!=', self.name],
			'creation': ['>', self.creation]}, 'name')
		if later:
			frappe.throw(_('Cancel the later {0} of this tag first.').format(get_link_to_form('Tag Update', later)))

	def update_tag(self, values):
		'''
			Method to write the weights on the AuMMS Item and its Item.

			frappe.db.set_value is used so that AuMMS Item.on_update does not run, the same
			way AuMMS flags a sold piece.
		'''
		values = {k: flt(v) for k, v in values.items()}
		if not values:
			return
		frappe.db.set_value('AuMMS Item', self.item, values)
		item = frappe.db.get_value('AuMMS Item', self.item, 'item')
		if item and frappe.db.exists('Item', item):
			frappe.db.set_value('Item', item, values)
