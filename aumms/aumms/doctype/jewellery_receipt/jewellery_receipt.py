import frappe
from frappe import _
from frappe.model.document import Document
from frappe.utils import flt

from erpnext.stock.doctype.item.item import get_uom_conv_factor

class JewelleryReceipt(Document):

	def autoname(self):
		"""
		Set a unique item code by checking existing AuMMS Items and current item details.
		"""
		self.set_item_codes()

	def before_insert(self):
		# Frappe names an amended copy from the original and skips autoname, so the rows would
		# keep the item codes of the cancelled receipt. Those items still exist (disabled), so
		# the copy needs fresh codes or creating its items fails.
		if self.amended_from:
			for item_detail in self.get("item_details"):
				item_detail.item_code = None
			self.set_item_codes()

	def set_item_codes(self):
		"""
		Set a unique item code by checking existing AuMMS Items and current item details.
		"""
		existing_item_codes = frappe.get_all("AuMMS Item", pluck="item_code")

		for idx, item_detail in enumerate(self.get("item_details"), start=1):

			item_code_parts = [self.item_category, str(item_detail.gold_weight)]

			if item_detail.has_stone:
				for stone in self.item_wise_stone_details:
					if str(stone.reference) == str(item_detail.idx):
						item_code_parts.append(stone.stone)

			base_item_code = "-".join(item_code_parts)

			unique_item_code = base_item_code
			counter = 1

			while unique_item_code in existing_item_codes or any(
				row.item_code == unique_item_code for row in self.get("item_details") if row != item_detail
			):
				counter += 1
				unique_item_code = f"{base_item_code}-{counter}"

			item_detail.item_code = unique_item_code

	def validate(self):
		# rows added or weights changed after the first save need their codes set again
		self.set_item_codes()
		self.validate_date()

	def before_save(self):
		total_gold_weight = 0
		for item in self.item_details:
			total_gold_weight += item.gold_weight
		self.total_gold_weight = total_gold_weight

	def on_submit(self):
		self.create_item()
		purchase_receipt = self.create_purchase_receipt()
		self.db_set('purchase_receipt', purchase_receipt)
		self.make_form_read_only(['aumms_item', 'metal_ledger'])

	def before_cancel(self):
		''' Method to stop the cancel before anything is undone if the goods can no longer be reversed '''
		purchase_receipt = self.get_purchase_receipt()
		if purchase_receipt:
			purchase_invoices = frappe.get_all('Purchase Invoice Item', filters={
				'purchase_receipt': purchase_receipt,
				'docstatus': 1
			}, pluck='parent', distinct=True)
			if purchase_invoices:
				frappe.throw(_('Cancel Purchase Invoice {0} made against Purchase Receipt {1} before cancelling this Jewellery Receipt.').format(
					', '.join(purchase_invoices), purchase_receipt))

		item_codes = [row.item_code for row in self.get('item_details') if row.item_code]
		if item_codes:
			moved = frappe.get_all('Stock Ledger Entry', filters={
				'item_code': ['in', item_codes],
				'is_cancelled': 0,
				'voucher_no': ['!=', purchase_receipt or '']
			}, fields=['item_code', 'voucher_type', 'voucher_no'], limit=1)
			if moved:
				frappe.throw(_('Item {0} is already used in {1} {2}, so this Jewellery Receipt cannot be cancelled.').format(
					moved[0].item_code, moved[0].voucher_type, moved[0].voucher_no))

	def on_cancel(self):
		''' Method to undo what the receipt made: its Purchase Receipt and the items '''
		purchase_receipt = self.get_purchase_receipt()
		if purchase_receipt and frappe.db.get_value('Purchase Receipt', purchase_receipt, 'docstatus') == 1:
			# cancelled with the user's own rights, the Purchase Receipt cancel reverses stock,
			# accounts and the metal ledger
			frappe.get_doc('Purchase Receipt', purchase_receipt).cancel()
		self.disable_items()

	def get_purchase_receipt(self):
		'''
			Method to get the Purchase Receipt this receipt made

			Receipts made before the link was stored are matched through their item codes,
			which are unique to each piece.
		'''
		if self.get('purchase_receipt'):
			return self.purchase_receipt
		item_codes = [row.item_code for row in self.get('item_details') if row.item_code]
		if not item_codes:
			return None
		purchase_receipts = frappe.get_all('Purchase Receipt Item', filters={
			'item_code': ['in', item_codes],
			'docstatus': 1
		}, pluck='parent', distinct=True)
		purchase_receipts = [name for name in purchase_receipts
			if frappe.db.get_value('Purchase Receipt', name, 'supplier') == self.supplier]
		return purchase_receipts[0] if len(purchase_receipts) == 1 else None

	def disable_items(self):
		''' Method to disable the AuMMS Items and Items made by the receipt, kept for their history '''
		for row in self.get('item_details'):
			if not row.item_code:
				continue
			if frappe.db.exists('AuMMS Item', row.item_code):
				frappe.db.set_value('AuMMS Item', row.item_code, 'disabled', 1)
			if frappe.db.exists('Item', row.item_code):
				frappe.db.set_value('Item', row.item_code, 'disabled', 1)

	def validate_date(self):
		self.calculate_item_details()

	def make_form_read_only(self, fields):
		for field in fields:
			self.set(field, 'read_only', 1)

	def create_item(self):
		for item_detail in self.get("item_details"):
			aumms_item = frappe.new_doc('AuMMS Item')
			aumms_item.item_code = item_detail.item_code
			aumms_item.item_name = item_detail.item_code
			aumms_item.purity = self.purity
			aumms_item.item_group = self.item_group
			aumms_item.item_type = self.item_type
			aumms_item.weight_per_unit = item_detail.net_weight
			aumms_item.weight_uom = item_detail.uom
			aumms_item.has_stone = item_detail.has_stone
			aumms_item.gold_weight = item_detail.gold_weight
			aumms_item.item_category = item_detail.item_category
			aumms_item.is_purchase_item = 1
			aumms_item.stock_uom = "Nos"
			aumms_item.is_sales_item = 1 if item_detail.is_sales_item else 0
			aumms_item.sales_uom = "Nos" if item_detail.is_sales_item else ""

			if item_detail.hallmarked:
				aumms_item.hallmarked = 1
				aumms_item.huid = item_detail.huid

			# Add only the relevant stone details based on the reference
			if item_detail.has_stone:
				for stone in self.item_wise_stone_details:
					if str(stone.reference) == str(item_detail.idx):
						aumms_item.append("stone_details", {
							"stone_weight": stone.stone_weight,
							"stone_charge": stone.rate * stone.stone_weight,
							"item_name": stone.stone,
							"stone_type": stone.stone
						})

			aumms_item.insert(ignore_permissions=True)
			frappe.msgprint('AuMMS Item Created.', indicator="green", alert=1)

	def create_purchase_receipt(self):
		purchase_receipt = frappe.new_doc('Purchase Receipt')
		purchase_receipt.supplier = self.supplier
		purchase_receipt.keep_metal_ledger = 1
		purchase_receipt.company = self.company
		# the goods are received on the receipt date, so stock and accounts are posted on it
		if self.date:
			purchase_receipt.set_posting_time = 1
			purchase_receipt.posting_date = self.date

		for item_detail in self.get("item_details"):
			purchase_receipt.append('items', {
				'item_code': item_detail.item_code,
				'item_name': item_detail.item_code,
				'board_rate': self.board_rate or 0,
				'qty': 1,
				'uom': "Nos",
				'stock_uom': "Nos",
				"weight_per_unit": item_detail.gold_weight,
				"weight_uom": item_detail.uom,
				'base_rate': item_detail.amount,
				'rate': item_detail.amount,
				'making_charge': item_detail.making_charge or 0,
				'stone_weight': item_detail.stone_weight or 0,
				'stone_charge': item_detail.stone_charge or 0,
			})
		purchase_receipt.insert(ignore_permissions=True)
		purchase_receipt.submit()
		frappe.msgprint('Purchase Receipt created.', indicator="green", alert=1)
		return purchase_receipt.name

	@frappe.whitelist()
	def calculate_item_details(self):
		for item_detail in self.get("item_details"):
			self.set_stone_weight_and_charge(item_detail)
			board_rate = self.board_rate or 0
			stone_charge = item_detail.stone_charge or 0
			gold_weight = item_detail.gold_weight or 0
			making_chargein_percentage = item_detail.making_chargein_percentage or 0

			if item_detail.has_stone:
				item_detail.amount_without_making_charge = (gold_weight * board_rate) + stone_charge
			else:
				item_detail.amount_without_making_charge = gold_weight * board_rate

			# making charge is on the gold, the stones are charged on their own
			item_detail.making_charge = (gold_weight * board_rate) * (making_chargein_percentage / 100)
			item_detail.amount = item_detail.amount_without_making_charge + item_detail.making_charge

	def set_stone_weight_and_charge(self, item_detail):
		'''
			Method to total the stones of an item on the server, so a removed stone or a row
			saved by import or API gives the same weight and charge as the form

			A stone is weighed in its own uom, often carat, so it is converted to the uom of
			the gold weight before it is added to it.
		'''
		stone_weight = 0
		stone_charge = 0
		if item_detail.has_stone:
			for stone in self.get("item_wise_stone_details"):
				if str(stone.reference) != str(item_detail.idx):
					continue
				conversion_factor = 1
				if stone.uom and item_detail.uom and stone.uom != item_detail.uom:
					conversion_factor = flt(get_uom_conv_factor(stone.uom, item_detail.uom)) or 1
				stone_weight += flt(stone.stone_weight) * conversion_factor
				stone_charge += flt(stone.rate) * flt(stone.stone_weight)
		item_detail.stone_weight_gold_weight_uom = stone_weight
		item_detail.stone_charge = stone_charge
		item_detail.net_weight = flt(item_detail.gold_weight) + stone_weight
