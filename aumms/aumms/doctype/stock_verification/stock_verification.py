# Copyright (c) 2027, efeone and contributors
# For license information, please see license.txt

import frappe
from frappe import _
from frappe.model.document import Document
from frappe.utils import flt

OK, ELSEWHERE, TWICE = 'OK', 'Not in this counter', 'Scanned twice'


class StockVerification(Document):
	def before_validate(self):
		self.set_tags_from_item_codes()

	def set_tags_from_item_codes(self):
		''' Method to read a scanned Item code, as the QR code holds, as the AuMMS Item it belongs to '''
		codes = {row.item_code for row in self.scanned_items if row.item_code}
		if not codes:
			return
		tags = set(frappe.get_all('AuMMS Item', filters={'name': ['in', list(codes)]}, pluck='name'))
		by_item = dict(frappe.get_all('AuMMS Item', filters={'item': ['in', list(codes - tags)]}, fields=['item', 'name'], as_list=True)) if codes - tags else {}
		for row in self.scanned_items:
			if row.item_code not in tags and row.item_code in by_item:
				row.item_code = by_item[row.item_code]

	def validate(self):
		self.compare_with_stock()

	def compare_with_stock(self):
		'''
			Method to compare the scanned tags with the pieces in stock in the warehouse.

			Each scan is OK, Not in this counter or Scanned twice. A piece in stock that
			was not scanned is listed as missing.
		'''
		expected = get_pieces_in_stock(self.warehouse)
		details = get_tag_details([row.item_code for row in self.scanned_items] + list(expected))
		seen = set()
		for row in self.scanned_items:
			row.item_category, row.gold_weight = details.get(row.item_code, (None, 0))
			if row.item_code in seen:
				row.result = TWICE
			elif row.item_code in expected:
				row.result = OK
			else:
				row.result = ELSEWHERE
			seen.add(row.item_code)

		self.set('missing_items', [])
		for tag in sorted(expected - seen):
			category, weight = details.get(tag, (None, 0))
			self.append('missing_items', {'item_code': tag, 'item_category': category, 'gold_weight': weight})

		self.expected_count = len(expected)
		self.scanned_count = len(seen)
		self.missing_count = len(self.missing_items)
		self.unexpected_count = len({row.item_code for row in self.scanned_items if row.result == ELSEWHERE})


def get_pieces_in_stock(warehouse):
	'''
		Method to get the AuMMS Items in stock in a warehouse, limited to the item groups set
		in AuMMS Settings. With none set, every AuMMS Item counts.
	'''
	groups = [row.item_group for row in frappe.get_single('AuMMS Settings').get('stock_verification_item_groups') or []]
	conditions, values = '', {'warehouse': warehouse}
	if groups:
		conditions = 'and tag.item_group in %(groups)s'
		values['groups'] = tuple(groups)
	return set(frappe.db.sql_list(f'''
		select tag.name from `tabAuMMS Item` tag
		join `tabBin` bin on bin.item_code = tag.item
		where bin.warehouse = %(warehouse)s and bin.actual_qty > 0 {conditions}''', values))


def get_tag_details(tags):
	''' Method to get the category and net weight of the tags, in one query '''
	tags = list({tag for tag in tags if tag})
	if not tags:
		return {}
	return {row.name: (row.item_category, flt(row.gold_weight)) for row in frappe.get_all('AuMMS Item',
		filters={'name': ['in', tags]}, fields=['name', 'item_category', 'gold_weight'])}
