# Copyright (c) 2024, efeone and contributors
# For license information, please see license.txt
import frappe
from frappe import _
from frappe.model.document import Document
from frappe.desk.form.assign_to import add as add_assignment
from frappe.utils import flt, get_link_to_form, nowdate, time_diff_in_hours

from aumms.aumms.utils import (
	cancel_metal_ledger_entries,
	create_notification_log,
	get_board_rate,
	get_metal_balance_qty,
	repost_metal_ledger_balance,
)

class ManufacturingRequest(Document):
	def autoname(self):
		if self.request_from == "Jewellery Order":
			self.title = f"{self.purity}  {self.expected_weight} {self.uom}  {self.type}  {self.category}"
		elif self.request_from == "Raw Material Request" :
			self.title = f"{self.purity}  {self.expected_weight} {self.uom}  {self.type}"

	def before_insert(self):
		if self.amended_from:
			self.reset_amended_copy()
		self.update_manufacturing_stages()

	def reset_amended_copy(self):
		'''
			method to start an amended copy over

			The copy keeps the stages and smiths of the cancelled request, but none of the
			work done on it, which was undone with the cancel.
		'''
		for fieldname in ('manufacture_stock_entry', 'buy_back_stock_entry', 'jewellery_invoice', 'product'):
			self.set(fieldname, None)
		self.finished = 0
		for stage in self.manufacturing_stages:
			for fieldname in ('completed', 'job_card_created', 'raw_material_bundle_created', 'raw_material_available', 'previous_stage_completed', 'previous_stage_weight'):
				stage.set(fieldname, 0)
			stage.previous_stage_product = None

	def validate(self):
		# the document is not written yet, so the status is set on it rather than db_set
		self.status = self.get_status()

	def before_submit(self):
		self.validate_stage_documents()
		self.send_notification_to_owner()

	def before_cancel(self):
		# the bundles, job cards and raw material requests point at the request and stay
		# submitted through its cancel, the request undoing the stock they fed. They are
		# cancelled after it.
		self.ignore_linked_doctypes = ('Raw Material Bundle', 'Jewellery Job Card', 'Raw Material Request', 'Metal Ledger Entry')

	def on_update_after_submit(self):
		self.mark_as_finished()

	def on_submit(self):
		self.manufacturing_request_finished(finished = 1)
		self.manufacture_finished_good()
		self.set_status()

	def on_cancel(self):
		self.validate_jewellery_invoice()
		self.manufacturing_request_finished(finished = 0)
		self.cancel_stock_entries()
		cancel_metal_ledger_entries(self)
		self.set_status()

	def validate_jewellery_invoice(self):
		"""
			method to stop a request being cancelled under a standing invoice

			Cancelling takes the finished piece back out of the store, which is the stock the
			invoice sells, so the invoice is cancelled first.
		"""
		if not self.jewellery_invoice:
			return

		if frappe.db.get_value('Jewellery Invoice', self.jewellery_invoice, 'docstatus') == 1:
			frappe.throw(
				_('Cancel {0} before this request is cancelled.').format(
					get_link_to_form('Jewellery Invoice', self.jewellery_invoice)
				)
			)

	def validate_stage_documents(self):
		"""
			method to stop a request being submitted before its stages are documented

			Submitting makes the piece out of the raw materials the bundles issued, so a stage
			left undocumented is a piece made out of metal nobody was given. Every gap is
			reported at once rather than one at a time, the stages being worked in parallel.
		"""
		pending = self.get_pending_stage_documents()
		if not pending:
			return

		frappe.throw(
			msg = _('Submit the following before {0} is submitted:').format(frappe.bold(self.name)) + '<ul>' + ''.join(
				'<li>{0}: {1}</li>'.format(frappe.bold(row['stage']), row['message']) for row in pending
			) + '</ul>',
			title = _('Stage Documents Pending')
		)

	@frappe.whitelist()
	def get_pending_stage_documents(self):
		"""
			method to list what the stages are still waiting on to be submitted
			output: list of dicts of the stage, the document wanting and why it is wanting

			A stage is worked on the strength of two documents: the bundle that puts the metal
			in the smith's hands and the job card that records what he did with it. Neither
			counts until it is submitted, a draft being a document only started.

			The form asks for this list too, so what it offers and what a submit allows are
			read off the one method and cannot fall out of step.
		"""
		pending = []
		for stage in self.manufacturing_stages:
			# a stage taking its metal from the stage before it is never bundled, the metal
			# having already been handed on, which is why it is offered no bundle button
			if not stage.is_raw_material_from_previous_stage_only:
				pending += self.get_pending_stage_document(
					'Raw Material Bundle', {'manufacturing_stage': stage.name}, stage.manufacturing_stage
				)
			pending += self.get_pending_stage_document(
				'Jewellery Job Card',
				{'manufacturing_request': self.name, 'manufacturing_stage': stage.manufacturing_stage},
				stage.manufacturing_stage
			)
		return pending

	def get_pending_stage_document(self, doctype, filters, stage):
		"""
			method to say whether one of a stage's documents stands submitted
			args:
				doctype: the doctype the stage is documented on
				filters: what ties a document of that doctype to the stage
				stage: the manufacturing stage the document belongs to
			output: list of the one pending dict, else an empty list

			A bundle is tied to the stage row it was raised from and a job card to the stage
			it works, so the two are looked up on filters of their own rather than on one
			shared between them.

			A cancelled document is passed over rather than reported, the stage being back to
			having none of that document, and its amendment is picked up in its place.
		"""
		if frappe.db.exists(doctype, dict(filters, docstatus = 1)):
			return []

		draft = frappe.db.get_value(doctype, dict(filters, docstatus = 0), 'name')
		return [{
			'stage': stage,
			'doctype': doctype,
			'document': draft,
			'message': _('{0} is not submitted.').format(get_link_to_form(doctype, draft)) if draft
				else _('No {0} is created.').format(_(doctype))
		}]

	def get_last_stage(self):
		"""
			method to get the stage row that finishes the piece
			output: the last Manufacturing Request Stage row, else None

			The stages run in grid order and the metal is handed on from one smith to the
			next, so it is the last of them who holds the finished piece.
		"""
		return self.manufacturing_stages[-1] if self.manufacturing_stages else None

	def get_smith_warehouse(self):
		"""
			method to get the warehouse the finished piece is made in and bought back from
		"""
		last_stage = self.get_last_stage()
		smith_warehouse = last_stage.smith_warehouse if last_stage else None
		if not smith_warehouse:
			frappe.throw(
				_('Set Smith Warehouse on the last stage of {0} to move the finished goods.').format(
					frappe.bold(self.name)
				)
			)
		return smith_warehouse

	def manufacture_finished_good(self):
		"""
			method to turn the raw materials held by the smith into the finished piece

			The raw materials were transferred to the smith and are still on his books. A
			plain receipt of the piece would leave them there and count the same metal twice,
			so the two legs are written as one Manufacture entry.
		"""
		if not self.product:
			frappe.throw(
				_('No product on {0}. Submit the last stage job card first, it is what names the finished item.').format(
					frappe.bold(self.name)
				)
			)

		smith_warehouse = self.get_smith_warehouse()
		raw_materials = self.get_raw_materials_consumed()
		if not raw_materials:
			frappe.throw(
				_('No submitted Raw Material Bundle for {0}, so there is nothing for the piece to be made of.').format(
					frappe.bold(self.name)
				)
			)

		stock_entry = frappe.new_doc('Stock Entry')
		stock_entry.stock_entry_type = 'Manufacture'
		# purpose opens on the first of its options and is only fetched from the type after
		# validation has run, so it is set here or the entry is validated as a Material Issue
		stock_entry.purpose = 'Manufacture'
		stock_entry.company = frappe.defaults.get_defaults().company

		for raw_material in raw_materials:
			stock_entry.append('items', {
				'item_code': raw_material.item,
				's_warehouse': raw_material.warehouse,
				'qty': raw_material.required_quantity,
				'allow_zero_valuation_rate': 1
			})

		# an independent Manufacture entry is never auto flagged, the finished row says so itself
		stock_entry.append('items', {
			'item_code': self.product,
			't_warehouse': smith_warehouse,
			'qty': self.quantity or 1,
			'is_finished_item': 1
		})

		stock_entry.insert(ignore_permissions = True)
		stock_entry.submit()

		self.db_set({
			'manufacture_stock_entry': stock_entry.name,
			'posting_date': stock_entry.posting_date,
			'posting_time': stock_entry.posting_time
		})
		frappe.msgprint(
			msg = _('Stock Entry {0} is created.').format(
				get_link_to_form('Stock Entry', stock_entry.name)
			),
			indicator = 'green',
			alert = 1
		)

	def get_raw_materials_consumed(self):
		"""
			method to get the raw materials the smiths were issued for this request
			output: list of dicts of the item, the warehouse holding it and the quantity

			A bundle row names the warehouse the material was picked from, which is where it
			no longer is. The bundle moved it on to the smith of the stage it was raised
			against, so that is the warehouse it is consumed out of. A bundle is raised per
			stage, and each stage has its own smith, so the warehouse is resolved per bundle
			rather than one standing for the whole request.
		"""
		bundles = frappe.get_all(
			'Raw Material Bundle',
			filters = {'manufacturing_request': self.name, 'docstatus': 1},
			fields = ['name', 'manufacturing_stage']
		)

		raw_materials = []
		for bundle in bundles:
			smith_warehouse = frappe.db.get_value(
				'Manufacturing Request Stage', bundle.manufacturing_stage, 'smith_warehouse'
			)
			if not smith_warehouse:
				frappe.throw(
					_('No Smith Warehouse on the stage of {0}, so its raw materials cannot be traced.').format(
						get_link_to_form('Raw Material Bundle', bundle.name)
					)
				)
			for row in frappe.get_all(
				'Raw Material Details',
				filters = {'parent': bundle.name, 'parenttype': 'Raw Material Bundle'},
				fields = ['item', 'required_quantity']
			):
				raw_materials.append(frappe._dict({
					'item': row.item,
					'warehouse': smith_warehouse,
					'required_quantity': row.required_quantity
				}))
		return raw_materials

	@frappe.whitelist()
	def buy_back_finished_good(self):
		"""
			method to take the finished piece back from the smith into the store

			The metal left the ledger when the raw material went out to the smith. It comes
			back in as the finished piece, so the ledger is written inbound against the same
			smith and the balance closes.
		"""
		# the Stock Entry is made with ignore_permissions, so only those who run the
		# manufacturing, and not everyone who can read the request, may move the piece
		frappe.has_permission('Manufacturing Request', 'submit', throw=True)
		if self.buy_back_stock_entry:
			frappe.throw(
				_('Finished goods are already bought back on {0}.').format(
					get_link_to_form('Stock Entry', self.buy_back_stock_entry)
				)
			)
		if not self.supervisor_warehouse:
			frappe.throw(_('Set Supervisor Warehouse to buy the finished goods back.'))

		smith_warehouse = self.get_smith_warehouse()

		stock_entry = frappe.new_doc('Stock Entry')
		stock_entry.stock_entry_type = 'Material Transfer'
		stock_entry.purpose = 'Material Transfer'
		stock_entry.company = frappe.defaults.get_defaults().company
		stock_entry.append('items', {
			'item_code': self.product,
			's_warehouse': smith_warehouse,
			't_warehouse': self.supervisor_warehouse,
			'qty': self.quantity or 1,
			'allow_zero_valuation_rate': 1
		})
		stock_entry.insert(ignore_permissions = True)
		stock_entry.submit()

		self.db_set({
			'buy_back_stock_entry': stock_entry.name,
			'posting_date': stock_entry.posting_date,
			'posting_time': stock_entry.posting_time
		})
		self.create_metal_ledger_entry()

		frappe.msgprint(
			msg = _('Stock Entry {0} is created.').format(
				get_link_to_form('Stock Entry', stock_entry.name)
			),
			indicator = 'green',
			alert = 1
		)
		return stock_entry.name

	def get_customer_jewellery_order(self):
		"""
			method to get the order the customer placed for the piece
			output: name of the Customer Jewellery Order, else None

			Only a request raised for a Jewellery Order is made against an order of someone's,
			one raised for a Raw Material Request being made for stock. That order is placed
			on a Customer Jewellery Order, which is what the customer agreed to.
		"""
		if not self.jewellery_order:
			return None
		return frappe.db.get_value(
			'Jewellery Order', self.jewellery_order, 'customer_jewellery_order'
		)

	def get_customer(self):
		"""
			method to get the customer the piece is made for
			output: name of the Customer, else None
		"""
		customer_jewellery_order = self.get_customer_jewellery_order()
		if not customer_jewellery_order:
			return None
		return frappe.db.get_value('Customer Jewellery Order', customer_jewellery_order, 'customer')

	@frappe.whitelist()
	def create_jewellery_invoice(self):
		"""
			method to bill the customer for the piece this request made
			output: name of the Jewellery Invoice

			The invoice is left in draft. Submitting it raises the Sales Order and the rest
			of the sales chain, and the making charge, the discount and the taxes are the
			shop's to settle with the customer before that.
		"""
		# the invoice is made with ignore_permissions, so the right to make one is checked here
		frappe.has_permission('Jewellery Invoice', 'create', throw=True)
		if self.jewellery_invoice and frappe.db.get_value('Jewellery Invoice', self.jewellery_invoice, 'docstatus') != 2:
			frappe.throw(
				_('{0} is already invoiced by {1}.').format(
					frappe.bold(self.name), get_link_to_form('Jewellery Invoice', self.jewellery_invoice)
				)
			)
		if not self.buy_back_stock_entry:
			frappe.throw(_('Buy the finished goods back from the smith before they are invoiced.'))

		customer = self.get_customer()
		if not customer:
			frappe.throw(
				_('No customer behind {0}. Only a request made for a Jewellery Order is invoiced from here.').format(
					frappe.bold(self.name)
				)
			)

		aumms_item = frappe.get_doc('AuMMS Item', self.product)
		self.validate_invoice_item(aumms_item)

		invoice = frappe.new_doc('Jewellery Invoice')
		invoice.customer = customer
		invoice.company = frappe.defaults.get_defaults().company
		invoice.transaction_type = 'Sales'
		invoice.transaction_date = nowdate()
		invoice.delivery_date = nowdate()
		# the form fills the default template in on a new invoice, and the taxes are worked
		# out from it when the invoice validates
		invoice.sales_taxes_and_charges_template = frappe.db.get_value(
			'Sales Taxes and Charges Template',
			{'company': invoice.company, 'is_default': 1, 'disabled': 0},
			'name'
		)
		# an invoice row is priced by the weight of a single piece, so a request that made
		# more than one is billed a row for each of them
		item_row = self.get_jewellery_invoice_item(aumms_item, nowdate())
		for piece in range(self.quantity or 1):
			invoice.append('items', item_row)
		for stone in aumms_item.stone_details:
			invoice.append('stone_details', {
				'item_name': stone.item_name,
				'stone_type': stone.stone_type,
				'stone_weight': stone.stone_weight,
				'stone_charge': stone.stone_charge
			})
		# the invoice is a draft for the shop to finish with the customer, so a field a site
		# has made mandatory, a branch say, is asked for when it is submitted and not here
		invoice.flags.ignore_mandatory = True
		invoice.insert(ignore_permissions = True)
		set_invoice_weight_and_amount(invoice)

		self.db_set('jewellery_invoice', invoice.name)
		self.set_status()
		frappe.msgprint(
			msg = _('Jewellery Invoice {0} is created.').format(
				get_link_to_form('Jewellery Invoice', invoice.name)
			),
			indicator = 'green',
			alert = 1
		)
		return invoice.name

	def validate_invoice_item(self, aumms_item):
		"""
			method to make sure the finished item can be billed as it stands
			args:
				aumms_item: the AuMMS Item document of the product

			An invoice row takes its units from the item every time it is saved, so a unit
			set on the row here is written back over by the blank one on the item and the row
			is turned away as incomplete. The item is the only place they can be put right.
		"""
		for fieldname, label in (('stock_uom', _('Stock UOM')), ('weight_uom', _('Weight UOM'))):
			if not aumms_item.get(fieldname):
				frappe.throw(
					_('Set {0} on Item {1} to invoice it.').format(
						frappe.bold(label), get_link_to_form('AuMMS Item', aumms_item.name)
					)
				)

	def get_jewellery_invoice_item(self, aumms_item, transaction_date):
		"""
			method to make the invoice row for one finished piece
			args:
				aumms_item: the AuMMS Item document of the product
				transaction_date: the date the piece is priced on
			output: dict of the Jewellery Invoice Item row

			The row is filled in from the item the way the form fills it in when the item is
			picked, and the framework writes the same values over it again as the invoice
			saves. What is set here and nowhere else is the board rate of the day, the
			delivery date, and the weight of a piece the item was never weighed for.
		"""
		gold_weight = flt(aumms_item.gold_weight) or flt(self.weight) / (self.quantity or 1)

		return {
			'item_code': aumms_item.name,
			'item_name': aumms_item.item_name,
			'item_type': aumms_item.item_type,
			'purity': aumms_item.purity,
			'is_purity_item': aumms_item.is_purity_item,
			'stock_uom': aumms_item.stock_uom,
			'uom': aumms_item.weight_uom,
			'uom_conversion_factor': 1,
			'board_rate': get_board_rate(
				aumms_item.item_type, aumms_item.purity, aumms_item.stock_uom, transaction_date
			),
			'making_charge_based_on': aumms_item.making_charge_based_on,
			'making_charge_percentage': aumms_item.making_charge_percentage,
			'is_fixed_making_charge': aumms_item.making_charge,
			'gold_weight': gold_weight,
			'net_weight': flt(aumms_item.weight_per_unit) or gold_weight,
			'has_stone': aumms_item.has_stone,
			'stone_weight': aumms_item.stone_weight,
			'stone_charge': aumms_item.stone_charge,
			'under_manufacturing': aumms_item.under_manufacturing,
			'qty': 1,
			'stock_qty': 1,
			'delivery_date': transaction_date
		}

	def create_metal_ledger_entry(self):
		"""
			method to bring the metal of the finished piece back into the metal ledger
		"""
		if not frappe.db.exists('AuMMS Item', self.product):
			frappe.throw(
				_('Item {0} has no AuMMS Item, so its purity and type cannot be posted to the Metal Ledger.').format(
					frappe.bold(self.product)
				)
			)
		aumms_item_doc = frappe.get_doc('AuMMS Item', self.product)

		weight_uom = aumms_item_doc.weight_uom or self.weight_uom
		if not weight_uom:
			frappe.throw(
				_('Set Weight UOM on Item {0} to keep a Metal Ledger for it.').format(
					get_link_to_form('AuMMS Item', aumms_item_doc.name)
				)
			)

		# the piece is weighed off the item master, the request weight only stands in for it
		metal_qty = flt(aumms_item_doc.gold_weight) * flt(self.quantity or 1) or flt(self.weight)
		last_stage = self.get_last_stage()
		smith = last_stage.smith if last_stage else None

		balance_qty = get_metal_balance_qty(
			aumms_item_doc.item_type, aumms_item_doc.purity, weight_uom,
			self.posting_date, self.posting_time
		)
		frappe.get_doc({
			'doctype': 'Metal Ledger Entry',
			'posting_date': self.posting_date,
			'posting_time': self.posting_time,
			'voucher_type': self.doctype,
			'voucher_no': self.name,
			'company': frappe.defaults.get_defaults().company,
			'party_type': 'Smith' if smith else None,
			'party': smith,
			'item_code': self.product,
			'item_name': aumms_item_doc.item_name,
			'stock_uom': weight_uom,
			'item_type': aumms_item_doc.item_type,
			'purity': aumms_item_doc.purity,
			'purity_percentage': aumms_item_doc.purity_percentage,
			'in_qty': metal_qty,
			'out_qty': 0,
			'balance_qty': balance_qty + metal_qty
		}).insert(ignore_permissions = 1)

		repost_metal_ledger_balance(
			aumms_item_doc.item_type, aumms_item_doc.purity, weight_uom,
			self.posting_date, self.posting_time
		)
		frappe.msgprint(
			msg = _('Metal Ledger Entry is created.'),
			indicator = 'green',
			alert = 1
		)

	def cancel_stock_entries(self):
		"""
			method to unwind the stock this request moved

			The buy back is undone before the manufacture, or the piece would be cancelled
			out of the smith's warehouse while the store still holds it.
		"""
		for fieldname in ('buy_back_stock_entry', 'manufacture_stock_entry'):
			stock_entry_name = self.get(fieldname)
			if not stock_entry_name:
				continue
			stock_entry = frappe.get_doc('Stock Entry', stock_entry_name)
			if stock_entry.docstatus == 1:
				# the entry was made for the request with ignore_permissions, so it is undone
				# the same way by whoever may cancel the request
				stock_entry.flags.ignore_permissions = True
				stock_entry.cancel()
				frappe.msgprint(
					msg = _('Stock Entry {0} is cancelled.').format(
						get_link_to_form('Stock Entry', stock_entry.name)
					),
					indicator = 'orange',
					alert = 1
				)

	def update_manufacturing_stages(self):
		# an amended copy already has its stages
		if self.category and not self.manufacturing_stages:
			category_doc = frappe.get_doc('Item Category', self.category)
			# stages are optional on a category, a shop that only sells keeps none
			if not category_doc.stages:
				frappe.throw(_('Set Manufacturing Stages on Item Category {0} before it is manufactured.').format(
					get_link_to_form('Item Category', self.category)))
			for stage in category_doc.stages:
				self.append('manufacturing_stages', {
					'manufacturing_stage': stage.stage,
					'expected_execution_time': stage.required_time,
					'workstation': stage.default_workstation,
					'is_raw_material_from_previous_stage_only': stage.is_raw_material_from_previous_stage
				})

	def send_notification_to_owner(self):
		for stage in self.manufacturing_stages:
			if stage.smith:
				subject = "Manufacturing Stage Assigned"
				content = f"Manufacturing Stage {stage.manufacturing_stage} is Assigned to {stage.smith}"
				for_user = self.owner
				create_notification_log(self.doctype, self.name, for_user, subject, content, 'Alert')


	def mark_as_finished(self):
		finished=1
		for stage in self.manufacturing_stages:
			if not stage.completed:
				finished = 0
				break
		frappe.db.set_value('Manufacturing Request', self.name, 'finished', finished)
		self.set_status()

	def set_status(self):
		"""
			method to write how far the request has got

			This is the only writer of status, and it is called from every point the request
			moves on, the status being read off the request rather than set by hand.
		"""
		self.db_set('status', self.get_status())
		self.update_jewellery_order_progress()

	def update_jewellery_order_progress(self):
		"""
			method to carry the request's progress up to the order it was raised for

			The Jewellery Order and the Customer Jewellery Order above it read how far they
			have got off their requests, so they are worked out again each time a request moves.
		"""
		if self.jewellery_order and frappe.db.exists('Jewellery Order', self.jewellery_order):
			frappe.get_doc('Jewellery Order', self.jewellery_order).update_progress()

	def get_status(self):
		"""
			method to work out how far the request has got
			output: one of the Status options

			A request raised for a Raw Material Request is made for stock and is never
			invoiced, so Manufactured is the end of its life.
		"""
		if self.docstatus == 2:
			return 'Cancelled'
		if self.is_invoiced():
			return 'Completed'
		if self.docstatus == 1 or self.is_finished():
			return 'Manufactured'
		if self.is_started():
			return 'Manufacturing'
		return 'Pending'

	def is_invoiced(self):
		"""
			method to say whether the piece is billed to the customer
			output: True if a submitted invoice stands against the request

			The invoice is left in draft to be settled with the customer, and the piece is
			billed only once it is submitted. A cancelled one does not count either.
		"""
		if not self.jewellery_invoice:
			return False
		return frappe.db.get_value('Jewellery Invoice', self.jewellery_invoice, 'docstatus') == 1

	def is_finished(self):
		"""
			method to say whether the smiths are done with the piece
			output: True if every stage is completed

			A request without stages is not finished by having none of them, it is one that
			has not been given the stages it is to be made in.
		"""
		if not self.manufacturing_stages:
			return False
		return all(stage.completed for stage in self.manufacturing_stages)

	def is_started(self):
		"""
			method to say whether the piece is being worked on
			output: True if any stage has been taken up

			A stage is taken up when its raw material is bundled out to the smith or its job
			card is raised, both of which happen before the smith has anything to complete.
		"""
		return any(
			stage.raw_material_bundle_created or stage.job_card_created or stage.completed
			for stage in self.manufacturing_stages
		)

	def manufacturing_request_finished(self, finished):
		"""
			method to flag the order row this request makes as made, or as not made again

			The request carries the name of the row it was raised for, so two rows of the
			same weight are never taken for one another.
		"""
		if self.jewellery_order_item and frappe.db.exists('Jewellery Order Item', self.jewellery_order_item):
			frappe.db.set_value('Jewellery Order Item', self.jewellery_order_item, 'manufacturing_request_finished', finished)

	@frappe.whitelist()
	def update_previous_stage(self, idx):
		for stage in self.manufacturing_stages:
			if stage.idx == idx:
				if stage.previous_stage_completed:
					prev_row = stage.idx - 1
					for row in self.manufacturing_stages:
						if row.idx == prev_row:
							return row.manufacturing_stage

	@frappe.whitelist()
	def update_previous_stage_weight(self, idx):
		for stage in self.manufacturing_stages:
			if stage.idx == idx:
				if stage.previous_stage_completed:
					prev_row = stage.idx - 1
					for row in self.manufacturing_stages:
						if row.idx == prev_row:
							return row.weight

	@frappe.whitelist()
	def create_jewellery_job_card(self, stage_row_id):
		# the job card is saved with ignore_permissions, so the right to make one is checked here
		frappe.has_permission('Jewellery Job Card', 'create', throw=True)
		first_stage, last_stage = False, False
		if self.manufacturing_stages:
			first_stage = self.manufacturing_stages[0].name
			last_stage = self.manufacturing_stages[-1].name
		stage = frappe.get_doc('Manufacturing Request Stage', stage_row_id)
		# a cancelled job card is done with, the stage can be given a new one
		jewellery_job_card_exists = frappe.db.exists('Jewellery Job Card', {
			'manufacturing_request': self.name,
			'manufacturing_stage': stage.manufacturing_stage,
			'docstatus': ['<', 2]
		})

		if not jewellery_job_card_exists:
			# the stage holds the Smith, whose user is on the Employee record or the Smith itself
			smith = frappe.db.get_value('Smith', stage.smith, ['employee', 'email'], as_dict=1) or frappe._dict()
			smith_email = (smith.employee and frappe.db.get_value('Employee', smith.employee, 'user_id')) or smith.email
			if smith_email and not frappe.db.exists('User', smith_email):
				smith_email = None
			new_jewellery_job_card = frappe.new_doc('Jewellery Job Card')
			new_jewellery_job_card.manufacturing_request = self.name
			new_jewellery_job_card.smith = stage.smith
			new_jewellery_job_card.work_station = stage.workstation
			new_jewellery_job_card.required_date = self.required_date
			new_jewellery_job_card.purity = self.purity
			new_jewellery_job_card.expected_weight = self.expected_weight
			new_jewellery_job_card.product_weight = self.expected_weight #TODO : Remove this line as it is repeated
			new_jewellery_job_card.uom = self.uom
			# the job card raises the item the piece is booked and billed as, which is weighed
			# in this unit, and is left without one when the request is not asked for it
			new_jewellery_job_card.weight_uom = self.weight_uom or self.uom
			new_jewellery_job_card.type = self.type
			new_jewellery_job_card.category = self.category
			new_jewellery_job_card.smith_warehouse = stage.smith_warehouse
			new_jewellery_job_card.expected_execution_time = stage.expected_execution_time
			new_jewellery_job_card.manufacturing_stage = stage.manufacturing_stage
			new_jewellery_job_card.stage = stage.manufacturing_stage
			new_jewellery_job_card.supervisor_warehouse = self.supervisor_warehouse
			new_jewellery_job_card.raw_material_from_previous_stage_only = stage.is_raw_material_from_previous_stage_only
			new_jewellery_job_card.keep_metal_ledger = 1
			if first_stage == stage_row_id:
				new_jewellery_job_card.is_first_stage = 1
			if last_stage == stage_row_id:
				new_jewellery_job_card.is_last_stage = 1
			new_jewellery_job_card.flags.ignore_mandatory = True
			new_jewellery_job_card.save(ignore_permissions=True)
			frappe.db.set_value(stage.doctype, stage.name, 'job_card_created', 1)
			# the row this request holds is the one the status is read off, and the value was
			# written to the stage row on its own
			stage_row = self.get('manufacturing_stages', {'name': stage_row_id})
			if stage_row:
				stage_row[0].job_card_created = 1
			self.set_status()
			if smith_email:
				add_assignment({
					"doctype": new_jewellery_job_card.doctype,
					"name": new_jewellery_job_card.name,
					"assign_to": [smith_email]
				})
			frappe.msgprint("Jewellery Job Card Created.", indicator="green", alert=1)
		else:
			frappe.throw(_("Job card already exists for this stage"))


def set_invoice_weight_and_amount(invoice):
	"""
		method to total the weight and the amount of a Jewellery Invoice
		args:
			invoice: the Jewellery Invoice document, priced and saved

		The invoice keeps these totals from the form, which adds them up as the rows are
		keyed in. An invoice made here is never keyed in, so they are added up once the
		rows have been priced by its own validation.
	"""
	total_gold_amount = sum(flt(item.amount) for item in invoice.items)
	invoice.db_set({
		'total_gold_weight': sum(flt(item.gold_weight) for item in invoice.items),
		'total_gold_amount': total_gold_amount,
		'balance_amount': total_gold_amount
	})


@frappe.whitelist()
def get_smith_payable(manufacturing_request, smith):
	"""
		method to work out what a smith is owed for a manufacturing request
		args:
			manufacturing_request: name of the Manufacturing Request
			smith: name of the Smith who did the work
		output: dict of the hours worked, the hourly rate and the amount they come to

		The hours are added up from the start and end times rather than read off the job
		card, the duration there being written by the browser. Nothing else in the app
		prices a smith's work, so this stands as a suggestion and not as the charge.
	"""
	job_cards = frappe.get_all(
		'Jewellery Job Card',
		filters = {
			'manufacturing_request': manufacturing_request,
			'smith': smith,
			'docstatus': 1
		},
		pluck = 'name'
	)

	hours = 0
	for job_card in job_cards:
		for row in frappe.get_all(
			'Job Time',
			filters = {'parent': job_card, 'parenttype': 'Jewellery Job Card'},
			fields = ['start_time', 'end_time']
		):
			if row.start_time and row.end_time:
				hours += time_diff_in_hours(row.end_time, row.start_time)

	# the smith's rate and hours are for those who settle the smith
	frappe.has_permission('Smith Settlement', 'create', throw=True)
	hourly_rate = flt(frappe.db.get_value('Smith', smith, 'hourly_rate'))
	return {
		'hours': hours,
		'hourly_rate': hourly_rate,
		'payable_amount': flt(hours * hourly_rate, 2)
	}
