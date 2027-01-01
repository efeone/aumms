# Copyright (c) 2024, efeone and contributors
# For license information, please see license.txt
import frappe
from frappe import _
from frappe.model.document import Document
from frappe.utils import flt, get_link_to_form

class JewelleryJobCard(Document):
	def before_insert(self):
		self.update_item_table()

	def on_submit(self):
		self.mark_as_completed(completed=1)
		self.update_product()
		self.create_item()

	def before_cancel(self):
		self.validate_manufacturing_request_not_submitted()

	def on_cancel(self):
		self.mark_as_completed(completed=0)
		self.clear_product()
		self.reset_job_card_created()

	def reset_job_card_created(self):
		''' Method to let the stage be given a new job card once this one is cancelled '''
		for stage_row in frappe.get_all('Manufacturing Request Stage', filters={
			'parent': self.manufacturing_request,
			'parenttype': 'Manufacturing Request',
			'manufacturing_stage': self.stage
		}, pluck='name'):
			frappe.db.set_value('Manufacturing Request Stage', stage_row, 'job_card_created', 0)

	def update_item_table(self):
		"""
			method to list the raw materials this stage was given

			A bundle is raised per stage, so the job card is filled from the submitted
			bundles of its own stage only, not from whichever bundle of the request comes first.
		"""
		bundles = frappe.get_all(
			'Raw Material Bundle',
			filters = {
				'manufacturing_request': self.manufacturing_request,
				'stage': self.stage,
				'docstatus': 1
			},
			pluck = 'name',
			order_by = 'creation asc'
		)
		# an amended job card comes with the rows of the cancelled one, it is filled afresh
		self.set('item_details', [])
		for bundle in bundles:
			for item in frappe.get_all(
				'Raw Material Details',
				filters = {'parent': bundle, 'parenttype': 'Raw Material Bundle'},
				fields = ['item', 'required_quantity', 'required_weight'],
				order_by = 'idx asc'
			):
				self.append('item_details', {
					'item': item.item,
					'quantity': item.required_quantity,
					'weight': item.required_weight
				})

	def validate_manufacturing_request_not_submitted(self):
		"""
			method to stop a stage being undone under a piece that is already made

			Submitting the request turns the raw materials into the finished piece, so the
			request is cancelled first and the job card after it.
		"""
		if frappe.db.get_value('Manufacturing Request', self.manufacturing_request, 'docstatus') == 1:
			frappe.throw(
				_('Cancel {0} before this job card is cancelled, the piece is already made from it.').format(
					get_link_to_form('Manufacturing Request', self.manufacturing_request)
				)
			)

	def mark_as_completed(self, completed):
		if frappe.db.exists('Manufacturing Request', self.manufacturing_request):
			manufacturing_request = frappe.get_doc('Manufacturing Request', self.manufacturing_request)
			if manufacturing_request:
				stages = manufacturing_request.manufacturing_stages
				for idx, stage in enumerate(stages):
					if stage.manufacturing_stage == self.stage:
						stage.completed = completed
						frappe.db.set_value('Manufacturing Request Stage', stage.name, 'completed', completed)
						# the next stage can start once this one is done, and not before
						if idx + 1 < len(stages):
							stages[idx + 1].previous_stage_completed = completed
							frappe.db.set_value('Manufacturing Request Stage', stages[idx + 1].name, 'previous_stage_completed', completed)
						manufacturing_request.mark_as_finished()
						break

	def update_product(self):
		"""
			method to write the weight this stage handed back onto the request
		"""
		if not frappe.db.exists('Manufacturing Request', self.manufacturing_request):
			return
		manufacturing_request = frappe.get_doc('Manufacturing Request', self.manufacturing_request)
		for stage in manufacturing_request.manufacturing_stages:
			if stage.manufacturing_stage == self.stage:
				frappe.db.set_value('Manufacturing Request Stage', stage.name, 'weight', self.product_weight)
				frappe.db.set_value('Manufacturing Request', self.manufacturing_request, 'weight', self.product_weight)
				break

	def get_item_code(self):
		"""
			method to name the item the finished piece is stocked and billed as
			output: item code as <category>-<weight>-<manufacturing request>

			The request is part of the name, so two pieces of the same category and weight
			never compete for one name. The name is given once and never changed, a rename
			committing on its own and leaving a half done submit behind when anything after
			it fails.
		"""
		weight = '{0:g}'.format(flt(self.product_weight, 3))
		return f"{self.category}-{weight}-{self.manufacturing_request}"

	def create_item(self):
		"""
			method to raise the item for the finished piece

			The piece only has its final weight when the last stage hands it back, so the
			item is raised there. A job card submitted again after a cancel finds the item
			it raised before and brings it up to date instead of raising a second one.
		"""
		if not self.is_last_stage:
			return
		if not flt(self.product_weight):
			frappe.throw(_('Enter the Product Weight the smith handed back before submitting the last stage.'))

		item_group = frappe.db.get_single_value('AuMMS Settings', 'item_group')
		if not item_group:
			frappe.throw(_("Please Set Item Group in AuMMS Settings"))

		item_code = self.get_item_code()
		if frappe.db.exists('AuMMS Item', item_code):
			new_item = frappe.get_doc('AuMMS Item', item_code)
		else:
			new_item = frappe.new_doc('AuMMS Item')
			new_item.item_code = item_code

		# an AuMMS Item name is held unique as well as its code, so it carries the request too
		new_item.item_name = f"{self.purity} {self.type} {self.category} {self.product_weight} {self.manufacturing_request}"
		new_item.item_type = self.type
		new_item.item_group = item_group
		new_item.stock_uom = self.uom
		# a piece is raised to be sold, and is sold by the weight it is stocked in, so
		# the selling unit needs no conversion of its own
		new_item.weight_uom = self.weight_uom or self.uom
		new_item.is_sales_item = True
		new_item.sales_uom = self.uom
		new_item.item_category = self.category
		new_item.purity = self.purity
		self.set_making_charge(new_item)
		new_item.gold_weight = self.product_weight
		new_item.weight_per_unit = self.product_weight
		new_item.is_stock_item = True
		new_item.is_raw_material = False
		new_item.disabled = 0
		new_item.save(ignore_permissions=True)

		frappe.db.set_value('Manufacturing Request', self.manufacturing_request, 'product', new_item.name)
		self.db_set('product', new_item.name)
		frappe.msgprint(
			_('Item {0} is created for the finished piece.').format(get_link_to_form('AuMMS Item', new_item.name)),
			indicator="green", alert=1
		)

	def clear_product(self):
		"""
			method to take the finished item off a request whose last stage is undone

			The request can only be submitted with a product, so it is cleared here and set
			again when the last stage is submitted once more.
		"""
		if not self.is_last_stage or not self.product:
			return
		if frappe.db.get_value('Manufacturing Request', self.manufacturing_request, 'product') == self.product:
			frappe.db.set_value('Manufacturing Request', self.manufacturing_request, 'product', None)

	def set_making_charge(self, new_item):
		"""
			method to put the making charge the customer agreed to on the piece
			args:
				new_item: the AuMMS Item document being raised for the piece

			The charge is settled with the customer when the order is taken, and the piece is
			billed on what the item carries, so the two are the same charge. A piece made for
			stock is charged for by the shop and is left to be priced on its own.
		"""
		making_charge_percentage = self.get_making_charge_percentage()
		if not making_charge_percentage:
			return

		new_item.making_charge_based_on = 'Percentage'
		new_item.making_charge_percentage = making_charge_percentage

	def get_making_charge_percentage(self):
		"""
			method to get the making charge the customer was quoted
			output: the percentage on the Customer Jewellery Order, else None
		"""
		if not frappe.db.exists('Manufacturing Request', self.manufacturing_request):
			return None

		manufacturing_request = frappe.get_doc('Manufacturing Request', self.manufacturing_request)
		customer_jewellery_order = manufacturing_request.get_customer_jewellery_order()
		if not customer_jewellery_order:
			return None
		return frappe.db.get_value(
			'Customer Jewellery Order', customer_jewellery_order, 'making_chargein_percentage'
		)
