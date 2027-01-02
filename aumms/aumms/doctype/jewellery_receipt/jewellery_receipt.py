import frappe
from frappe.model.document import Document
from frappe.utils import cint, getdate, nowdate, nowtime

class JewelleryReceipt(Document):

	def autoname(self):
		"""
		Set a unique item code by checking existing AuMMS Items and current item details.
		"""
		existing_item_codes = frappe.get_all("AuMMS Item", pluck="item_code")

		for idx, item_detail in enumerate(self.get("item_details"), start=1):

			item_code_parts = [self.item_category, str(item_detail.gold_weight)]

			if item_detail.has_stone:
				for stone in self.item_wise_stone_details:
					if cint(stone.reference) == item_detail.idx:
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
		self.validate_date()

	def before_save(self):
		total_gold_weight = 0
		for item in self.item_details:
			total_gold_weight += item.gold_weight
		self.total_gold_weight = total_gold_weight

	def on_submit(self):
		self.create_item()
		self.create_purchase_receipt()
		self.make_form_read_only(['aumms_item', 'purchase_receipt', 'metal_ledger'])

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
					if cint(stone.reference) == item_detail.idx:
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
		# the stock and the accounts come in on the receipt's own date, not on the day it is submitted
		if self.date and getdate(self.date) != getdate(nowdate()):
			purchase_receipt.set_posting_time = 1
			purchase_receipt.posting_date = self.date
			purchase_receipt.posting_time = nowtime()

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

	@frappe.whitelist()
	def calculate_item_details(self):
		for item_detail in self.get("item_details"):
			board_rate = self.board_rate or 0
			stone_charge = item_detail.stone_charge or 0
			gold_weight = item_detail.gold_weight or 0
			making_chargein_percentage = item_detail.making_chargein_percentage or 0

			if item_detail.has_stone:
				item_detail.amount_without_making_charge = (gold_weight * board_rate) + stone_charge
			else:
				item_detail.amount_without_making_charge = gold_weight * board_rate

			item_detail.making_charge = item_detail.amount_without_making_charge * (making_chargein_percentage / 100)
			item_detail.amount = item_detail.amount_without_making_charge + item_detail.making_charge
