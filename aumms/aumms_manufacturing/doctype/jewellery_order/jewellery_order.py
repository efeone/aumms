# Copyright (c) 2024, efeone and contributors
# For license information, please see license.txt
import frappe
from frappe import _
from frappe.model.document import Document
from frappe.model.naming import make_autoname
from frappe.utils import cint, flt

class JewelleryOrder(Document):
	def validate(self):
		self.calculate_available_item_totals()

	def on_submit(self):
		self.validate_jewellery_order_items()
		self.create_manufacturing_request()
		self.update_progress()

	def on_cancel(self):
		self.update_progress()

	def before_insert(self):
		self.update_jewellery_order_items()

	def autoname(self):
		if self.order_from == "Customer Jewellery Order":
			naming_series ='JO-CJO-' + '.####'
			self.name = make_autoname(naming_series)
		elif self.order_from == "Jewellery Stock Request":
			naming_series ='JO-JSR-' + '.####'
			self.name = make_autoname(naming_series)

	def calculate_available_item_totals(self):
		"""
			method to total the weight of the order and of the items already in stock

			The totals are read off the rows rather than keyed in, so they are worked out here
			and not on the desk. A form that recomputed them on every reload would go dirty
			without the user having touched it.
		"""
		available_items = [item for item in self.jewellery_order_items if item.is_available]
		self.total_weight = sum(flt(item.weight) for item in self.jewellery_order_items)
		self.weight_of_available_item = sum(flt(item.weight) for item in available_items)
		self.available_item_quantity = len(available_items)

	def update_jewellery_order_items(self):
		if self.docstatus == 0:
			current_rows = len(self.jewellery_order_items)
			required_rows = cint(self.quantity)
			rows_to_add = required_rows - current_rows
			if rows_to_add > 0:
				for _ in range(rows_to_add):
					self.append('jewellery_order_items', {
						'item': '',
						# a blank weight is left for the rows to be filled in
						'weight': flt(self.expected_total_weight) / required_rows
					})
			elif rows_to_add < 0:
				self.jewellery_order_items = self.jewellery_order_items[:required_rows]
		if not self.jewellery_order_items:
			frappe.throw(_("Jewellery Order Items table is Mandatory."))

	def validate_jewellery_order_items(self):
		if len(self.jewellery_order_items) == 0:
			frappe.throw(_("The Jewellery Order Items table cannot be empty."))

	def create_manufacturing_request(self):
		"""Create Manufacturing Request For Jewellery Order"""
		manufacturing_request_exists = frappe.db.exists('Manufacturing Request', {"jewellery_order": self.name})
		warehouse = frappe.get_single("AuMMS Settings").get("default_warehouse")
		if not warehouse:
			frappe.throw(_("Please Set the Smith Warehouse in AuMMS Settings"))
		if not manufacturing_request_exists:
			manufacturing_request_count = 0
			for item in self.jewellery_order_items:
				if item.is_available == 0:
					new_manufacturing_request = frappe.new_doc('Manufacturing Request')
					new_manufacturing_request.request_from = "Jewellery Order"
					new_manufacturing_request.jewellery_order = self.name
					new_manufacturing_request.design = self.design
					new_manufacturing_request.required_date = self.required_date
					new_manufacturing_request.uom = self.uom
					new_manufacturing_request.weight_uom = self.weight_uom
					new_manufacturing_request.expected_weight = item.weight
					new_manufacturing_request.purity = self.purity
					new_manufacturing_request.type = self.type
					new_manufacturing_request.quantity = 1
					new_manufacturing_request.category = self.category
					new_manufacturing_request.design_description = self.design_description
					new_manufacturing_request.keep_metal_ledger = True
					new_manufacturing_request.jewellery_order_item = item.name
					new_manufacturing_request.supervisor_warehouse = warehouse
					new_manufacturing_request.insert(ignore_permissions=True)
					manufacturing_request_count += 1
					frappe.db.set_value(item.doctype, item.name, 'requested_for_manufacturing', 1)
			frappe.msgprint(f"{manufacturing_request_count} Manufacturing Request Created.", indicator="green", alert=1)

		else:
			frappe.throw(_('Manufacturing request for Jewellery Order {0} already exists'.format(self.name)))


	def update_progress(self):
		"""
			method to work out how far the order has got, and carry it up to the customer order

			The order is made when every row not picked from stock has its request
			submitted, and billed when every one of those requests is billed. It is read
			off the requests each time rather than switched on and off a step at a time.
		"""
		status, finished = self.get_progress()
		self.db_set({'status': status, 'finished': finished})
		self.update_customer_jewellery_order()

	def get_progress(self):
		"""
			method to read the order's status off its requests
			output: tuple of the status and whether the order is made
		"""
		if self.docstatus == 0:
			return 'Draft', 0
		if self.docstatus == 2:
			return 'Cancelled', 0

		rows_to_make = [row.name for row in self.jewellery_order_items if not row.is_available]
		requests = frappe.get_all(
			'Manufacturing Request',
			filters = {'jewellery_order': self.name, 'docstatus': ['<', 2]},
			fields = ['jewellery_order_item', 'docstatus', 'status']
		)
		made = {request.jewellery_order_item for request in requests if request.docstatus == 1}
		billed = {request.jewellery_order_item for request in requests if request.status == 'Completed'}
		started = any(request.status in ('Manufacturing', 'Manufactured', 'Completed') for request in requests)

		if all(row in made for row in rows_to_make):
			if rows_to_make and all(row in billed for row in rows_to_make):
				return 'Invoiced', 1
			return 'Ready', 1
		if started or made:
			return 'In Manufacturing', 0
		return 'Pending', 0

	def update_customer_jewellery_order(self):
		"""
			method to flag the customer order row this order makes, and move that order on
		"""
		if not self.customer_jewellery_order or not frappe.db.exists('Customer Jewellery Order', self.customer_jewellery_order):
			return
		if self.customer_jewellery_order_item and frappe.db.exists('Customer Jewellery Order Detail', self.customer_jewellery_order_item):
			frappe.db.set_value(
				'Customer Jewellery Order Detail', self.customer_jewellery_order_item,
				'jewellery_order_finished', self.finished
			)
		frappe.get_doc('Customer Jewellery Order', self.customer_jewellery_order).update_progress()
