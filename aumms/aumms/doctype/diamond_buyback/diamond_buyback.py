# Copyright (c) 2026, efeone and contributors
# For license information, please see license.txt

import json

import frappe
from frappe import _
from frappe.model.document import Document
from frappe.utils import cint, flt, get_link_to_form, getdate, nowdate, nowtime


class DiamondBuyback(Document):
	"""
		A customer brings back a stone or diamond piece sold earlier. It is bought back at
		the metal's board rate less a deduction plus a share of what was paid the supplier
		for its stones, and is then returned to the supplier or put back on sale.
	"""

	def before_validate(self):
		self.add_scanned_tag()

	def validate(self):
		if self.docstatus == 1:
			return
		self.company = self.company or frappe.defaults.get_user_default('Company') or frappe.defaults.get_defaults().company
		settings = get_buyback_settings()
		self.validate_pieces()
		above_suggested = []
		for row in self.items:
			self.set_piece_details(row)
			self.set_piece_price(row, settings)
			if flt(row.buyback_amount) > flt(row.suggested_amount) + 1:
				above_suggested.append(row.tag)
		self.validate_above_suggested(above_suggested, settings)
		self.set_totals()
		self.status = 'Draft'

	def before_submit(self):
		get_buyback_settings(required=True)
		if self.mode == 'Cash' and not self.mode_of_payment:
			frappe.throw(_('Set how the customer is paid.'))

	def on_submit(self):
		settings = get_buyback_settings(required=True)
		stock_entry = self.make_receipt_stock_entry(settings)
		values = {'receipt_stock_entry': stock_entry, 'stock_status': 'In Buyback Stock', 'status': 'Credit Pending'}
		if self.mode == 'Cash':
			values['payment_journal'] = self.make_cash_payout(settings)
			values['status'] = 'Paid Out'
		for row in self.items:
			row.db_set('stock_status', 'In Buyback Stock')
		self.db_set(values)

	def before_cancel(self):
		if self.status == 'Used on Bill':
			frappe.throw(_('This buyback is used on {0}. Cancel that bill first.').format(
				get_link_to_form('Jewellery Invoice', self.jewellery_invoice)
			))
		for row in self.items:
			if row.stock_status and row.stock_status != 'In Buyback Stock':
				frappe.throw(_('Tag {0} is already {1}. Undo that first.').format(frappe.bold(row.tag), row.stock_status))

	def on_cancel(self):
		from aumms.aumms.utils import cancel_metal_ledger_entries

		if self.payment_journal and frappe.db.get_value('Journal Entry', self.payment_journal, 'docstatus') == 1:
			frappe.get_doc('Journal Entry', self.payment_journal).cancel()
		if self.receipt_stock_entry and frappe.db.get_value('Stock Entry', self.receipt_stock_entry, 'docstatus') == 1:
			stock_entry = frappe.get_doc('Stock Entry', self.receipt_stock_entry)
			stock_entry.cancel()
			cancel_metal_ledger_entries(stock_entry)
		for row in self.items:
			# the piece is with the customer again, sold
			set_tag_disabled(row.tag, 1)
			row.db_set('stock_status', '')
		self.db_set({'status': 'Cancelled', 'stock_status': ''})

	def add_scanned_tag(self):
		''' Method to add the scanned tag as a row and drop rows left without a tag '''
		if self.scan_tag:
			tag = self.scan_tag.strip()
			if not frappe.db.exists('Item', tag):
				frappe.throw(_('No item with tag {0}.').format(frappe.bold(tag)))
			if tag not in [row.tag for row in self.items]:
				self.append('items', {'tag': tag})
			self.scan_tag = None
		self.items = [row for row in self.items if row.tag]
		for idx, row in enumerate(self.items, 1):
			row.idx = idx

	def validate_pieces(self):
		''' Method to make sure each piece was sold and is not bought back already '''
		if not self.items:
			frappe.throw(_('Scan at least one tag.'))
		seen = set()
		for row in self.items:
			if row.tag in seen:
				frappe.throw(_('Tag {0} is added twice.').format(frappe.bold(row.tag)))
			seen.add(row.tag)
			other = frappe.db.sql("""
				select buyback.name from `tabDiamond Buyback Item` item
				join `tabDiamond Buyback` buyback on buyback.name = item.parent
				where item.tag = %s and buyback.docstatus < 2 and buyback.name != %s
					and ifnull(item.stock_status, '') != 'Back in Showroom'
				limit 1
			""", (row.tag, self.name or ''))
			if other:
				frappe.throw(_('Tag {0} is already on buyback {1}.').format(frappe.bold(row.tag), get_link_to_form('Diamond Buyback', other[0][0])))
			# a sold piece is disabled, so one still enabled is in stock and was never sold
			if not frappe.db.get_value('Item', row.tag, 'disabled'):
				frappe.throw(_('Tag {0} is in stock, not sold, so it cannot be bought back.').format(frappe.bold(row.tag)))

	def set_piece_details(self, row):
		''' Method to fetch the sale, the purchase and the stones of a piece '''
		sale = frappe.db.sql("""
			select invoice.name, invoice.customer, invoice.transaction_date, item.stone_charge
			from `tabJewellery Invoice Item` item
			join `tabJewellery Invoice` invoice on invoice.name = item.parent
			where item.item_code = %s and invoice.docstatus = 1 and invoice.transaction_type != 'Purchase'
			order by invoice.transaction_date desc, invoice.creation desc
			limit 1
		""", row.tag, as_dict=True)
		if not sale:
			frappe.throw(_('Tag {0} was not sold on a Jewellery Invoice. Only pieces sold here can be bought back.').format(frappe.bold(row.tag)))
		sale = sale[0]
		row.update({
			'original_invoice': sale.name,
			'sold_on': sale.transaction_date,
			'original_customer': sale.customer,
			'sale_stone_charge': sale.stone_charge
		})
		if sale.customer != self.customer and not row.remarks:
			row.remarks = _('Sold to {0}').format(frappe.db.get_value('Customer', sale.customer, 'customer_name') or sale.customer)

		purchase = frappe.db.sql("""
			select receipt.name, receipt.supplier, item.stone_charge
			from `tabJewellery Item Receipt` item
			join `tabJewellery Receipt` receipt on receipt.name = item.parent
			where item.item_code = %s and receipt.docstatus = 1
			order by receipt.date desc, receipt.creation desc
			limit 1
		""", row.tag, as_dict=True)
		if purchase:
			row.jewellery_receipt = purchase[0].name
			row.supplier = purchase[0].supplier
			if not flt(row.purchase_stone_cost):
				row.purchase_stone_cost = purchase[0].stone_charge

		item = frappe.db.get_value('Item', row.tag, ['item_type', 'purity', 'gold_weight'], as_dict=True)
		row.item_type = item.item_type
		row.purity = item.purity
		row.gold_weight = flt(item.gold_weight, 3)

	def set_piece_price(self, row, settings):
		"""
			method to work out what the piece is worth to the customer and to the supplier

			The customer gets the metal at the day's board rate less the deduction and a
			share of the stone cost, diamonds and other stones at their own shares. The
			supplier is expected to take the metal at the full rate and refund its share
			of the stone cost.
		"""
		from aumms.aumms.doctype.customer_scheme.customer_scheme import get_scheme_board_rate

		diamond, other, parts, carats = 0, 0, [], 0
		if frappe.db.exists('AuMMS Item', row.tag):
			for stone in frappe.get_doc('AuMMS Item', row.tag).stone_details:
				parts.append('{0} {1}'.format(stone.item_name or stone.stone_type or _('Stone'), flt(stone.stone_weight, 3)))
				carats += flt(stone.stone_weight)
				if is_diamond(stone.stone_type):
					diamond += flt(stone.stone_charge)
				else:
					other += flt(stone.stone_charge)
		row.stone_summary = ', '.join(parts)
		row.stone_weight = flt(carats, 3)
		diamond_share = diamond / (diamond + other) if (diamond + other) else 1
		cost = flt(row.purchase_stone_cost)

		row.board_rate = get_scheme_board_rate(row.item_type, row.purity, self.posting_date) if row.item_type and row.purity else 0
		if row.gold_weight and not row.board_rate:
			frappe.throw(_('No Board Rate for {0} {1} on {2}.').format(
				row.purity, row.item_type, frappe.format_value(self.posting_date, {'fieldtype': 'Date'})
			))
		row.gold_value = flt(row.gold_weight * row.board_rate * (100 - flt(settings.buyback_gold_deduction_percent)) / 100, 2)
		row.stone_value = flt(cost * (
			diamond_share * flt(settings.buyback_diamond_percent) + (1 - diamond_share) * flt(settings.buyback_other_stone_percent)
		) / 100, 2)
		row.suggested_amount = flt(row.gold_value + row.stone_value, 0)
		row.expected_supplier_amount = flt(row.gold_weight * row.board_rate + cost * flt(settings.buyback_supplier_expected_percent) / 100, 0)
		if not flt(row.buyback_amount):
			row.buyback_amount = row.suggested_amount

	def validate_above_suggested(self, tags, settings):
		''' Method to let only the set role pay a customer more than the suggested price '''
		role = settings.buyback_above_suggested_role
		if tags and role and role not in frappe.get_roles():
			frappe.throw(_('The buyback price is above the suggested price for {0}. Only a {1} can approve that.').format(
				', '.join(tags), role
			))

	def set_totals(self):
		self.total_suggested = sum(flt(row.suggested_amount) for row in self.items)
		self.total_amount = sum(flt(row.buyback_amount) for row in self.items)
		self.total_expected_supplier = sum(flt(row.expected_supplier_amount) for row in self.items)
		self.expected_margin = flt(self.total_expected_supplier - self.total_amount, 2)

	def make_receipt_stock_entry(self, settings):
		"""
			method to take the pieces back into stock at the price paid for them
			output: name of the Stock Entry

			The stock comes in against the buyback payable account, which the customer is
			paid from in cash or by credit on a new bill.
		"""
		for row in self.items:
			set_tag_disabled(row.tag, 0)
		stock_entry = frappe.get_doc({
			'doctype': 'Stock Entry',
			'stock_entry_type': 'Material Receipt',
			'purpose': 'Material Receipt',
			'company': self.company,
			'posting_date': self.posting_date,
			'set_posting_time': 1,
			'remarks': _('Diamond buyback {0} from {1}').format(self.name, self.customer_name or self.customer),
			'items': [{
				'item_code': row.tag,
				'qty': 1,
				't_warehouse': settings.buyback_warehouse,
				'basic_rate': flt(row.buyback_amount),
				'allow_zero_valuation_rate': 0 if flt(row.buyback_amount) else 1,
				'expense_account': settings.buyback_payable_account
			} for row in self.items]
		})
		stock_entry.insert(ignore_permissions=True)
		stock_entry.submit()
		for row in self.items:
			make_metal_ledger_entry(stock_entry, row, 'Customer', self.customer, row.gold_weight, 0)
		return stock_entry.name

	def make_cash_payout(self, settings):
		''' Method to pay the customer the buyback price now, output: name of the Journal Entry '''
		from aumms.aumms.doctype.jewellery_invoice.jewellery_invoice import get_mode_of_payment_account

		journal_entry = frappe.get_doc({
			'doctype': 'Journal Entry',
			'voucher_type': 'Journal Entry',
			'company': self.company,
			'posting_date': self.posting_date,
			'mode_of_payment': self.mode_of_payment,
			'cheque_no': self.name,
			'cheque_date': self.posting_date,
			'user_remark': _('Diamond buyback {0} paid to {1}').format(self.name, self.customer_name or self.customer),
			'accounts': [
				{'account': settings.buyback_payable_account, 'debit_in_account_currency': self.total_amount},
				{'account': get_mode_of_payment_account(self.mode_of_payment, self.company), 'credit_in_account_currency': self.total_amount}
			]
		})
		journal_entry.insert(ignore_permissions=True)
		journal_entry.submit()
		return journal_entry.name

	def get_rows(self, names, **conditions):
		''' Method to get the picked rows that meet the conditions '''
		names = json.loads(names) if isinstance(names, str) else (names or [])
		return [row for row in self.items if row.name in names and all(row.get(k) == v for k, v in conditions.items())]

	@frappe.whitelist()
	def return_to_supplier(self, rows, settlement='New Diamonds', posting_date=None, mode_of_payment=None):
		"""
			method to send pieces back to their supplier
			args:
				rows: list of dicts of the row name and the amount the supplier agreed to
				settlement: Money when the supplier pays now, New Diamonds when the supplier
					gives new pieces worth the amount later
				posting_date: the day they go back
				mode_of_payment: how the supplier pays, for Money
			output: list of lines saying what was settled with each supplier
		"""
		self.check_permission('write')
		if self.docstatus != 1:
			frappe.throw(_('Submit the buyback first.'))
		if settlement not in ('Money', 'New Diamonds'):
			frappe.throw(_('The supplier settles by Money or New Diamonds.'))
		if settlement == 'Money' and not mode_of_payment:
			frappe.throw(_('Set how the supplier pays.'))
		rows = json.loads(rows) if isinstance(rows, str) else rows
		agreed = {row.get('name'): flt(row.get('agreed')) for row in rows if flt(row.get('agreed')) > 0}
		posting_date = posting_date or nowdate()
		settings = get_buyback_settings(required=True)

		by_supplier = {}
		for row in self.get_rows(list(agreed), stock_status='In Buyback Stock'):
			if not row.supplier:
				frappe.throw(_('Tag {0} has no supplier on record.').format(frappe.bold(row.tag)))
			validate_not_sold_again(row, self.posting_date)
			by_supplier.setdefault(row.supplier, []).append(row)
		if not by_supplier:
			frappe.throw(_('Pick at least one piece still in buyback stock, with the amount its supplier agreed to.'))

		from erpnext.accounts.party import get_party_account
		from aumms.aumms.doctype.jewellery_invoice.jewellery_invoice import get_mode_of_payment_account

		money = lambda value: frappe.format_value(value, {'fieldtype': 'Currency'})
		done = []
		for supplier, pieces in by_supplier.items():
			total = flt(sum(agreed[row.name] for row in pieces), 2)
			tags = ', '.join(row.tag for row in pieces)
			stock_entry = frappe.get_doc({
				'doctype': 'Stock Entry',
				'stock_entry_type': 'Material Issue',
				'purpose': 'Material Issue',
				'company': self.company,
				'posting_date': posting_date,
				'set_posting_time': 1,
				'remarks': _('Buyback {0}: returned to {1}').format(self.name, supplier),
				'items': [{
					'item_code': row.tag,
					'qty': 1,
					's_warehouse': settings.buyback_warehouse,
					'expense_account': settings.buyback_margin_account
				} for row in pieces]
			})
			stock_entry.insert(ignore_permissions=True)
			stock_entry.submit()

			if settlement == 'Money':
				first = {'account': get_mode_of_payment_account(mode_of_payment, self.company), 'debit_in_account_currency': total}
				note = _('{0} paid {1} by {2} for {3}').format(supplier, money(total), mode_of_payment, tags)
			else:
				first = {
					'account': get_party_account('Supplier', supplier, self.company),
					'party_type': 'Supplier',
					'party': supplier,
					'debit_in_account_currency': total
				}
				note = _('{0} takes back {1} and owes new diamonds worth {2}').format(supplier, tags, money(total))
			journal_entry = frappe.get_doc({
				'doctype': 'Journal Entry',
				'voucher_type': 'Journal Entry',
				'company': self.company,
				'posting_date': posting_date,
				'mode_of_payment': mode_of_payment if settlement == 'Money' else None,
				'cheque_no': self.name,
				'cheque_date': posting_date,
				'user_remark': _('Buyback {0}: {1}').format(self.name, note),
				'accounts': [first, {'account': settings.buyback_margin_account, 'credit_in_account_currency': total}]
			})
			journal_entry.insert(ignore_permissions=True)
			journal_entry.submit()

			for row in pieces:
				make_metal_ledger_entry(stock_entry, row, 'Supplier', supplier, 0, row.gold_weight)
				set_tag_disabled(row.tag, 1)
				row.db_set({
					'stock_status': 'Returned to Supplier',
					'agreed_supplier_amount': agreed[row.name],
					'margin': flt(agreed[row.name] - flt(row.buyback_amount), 2),
					'settled_on': posting_date,
					'supplier_stock_entry': stock_entry.name,
					'supplier_journal': journal_entry.name,
					'settlement_type': settlement,
					'settlement_status': 'Money Received' if settlement == 'Money' else 'New Diamonds Pending'
				})
			done.append(_('{0}: {1} {2}').format(supplier, money(total), _('received') if settlement == 'Money' else _('in new diamonds, pending')))
		self.update_stock_totals()
		return done

	@frappe.whitelist()
	def move_to_showroom(self, rows, posting_date=None):
		"""
			method to keep pieces and put them back on sale
			output: name of the Stock Entry
		"""
		self.check_permission('write')
		pieces = self.get_rows(rows, stock_status='In Buyback Stock')
		if not pieces:
			frappe.throw(_('Pick at least one piece still in buyback stock.'))
		settings = get_buyback_settings(required=True)
		showroom = frappe.db.get_single_value('AuMMS Settings', 'default_warehouse')
		if not showroom:
			frappe.throw(_('Set the Default Warehouse in AuMMS Settings to put pieces back on sale.'))
		posting_date = posting_date or nowdate()
		stock_entry = frappe.get_doc({
			'doctype': 'Stock Entry',
			'stock_entry_type': 'Material Transfer',
			'purpose': 'Material Transfer',
			'company': self.company,
			'posting_date': posting_date,
			'set_posting_time': 1,
			'remarks': _('Buyback {0}: kept and put back on sale').format(self.name),
			'items': [{
				'item_code': row.tag,
				'qty': 1,
				's_warehouse': settings.buyback_warehouse,
				't_warehouse': showroom
			} for row in pieces]
		})
		stock_entry.insert(ignore_permissions=True)
		stock_entry.submit()
		for row in pieces:
			row.db_set({'stock_status': 'Back in Showroom', 'settled_on': posting_date, 'supplier_stock_entry': stock_entry.name})
		self.update_stock_totals()
		return stock_entry.name

	@frappe.whitelist()
	def record_new_diamonds(self, jewellery_receipt, rows):
		"""
			method to record the new pieces a supplier gave in place of returned ones
			args:
				jewellery_receipt: the submitted Jewellery Receipt of the new pieces
				rows: names of the rows they settle
			output: a message of what is left to pay either way
		"""
		self.check_permission('write')
		receipt = frappe.db.get_value('Jewellery Receipt', jewellery_receipt, ['supplier', 'docstatus'], as_dict=True)
		if not receipt or receipt.docstatus != 1:
			frappe.throw(_('Pick a submitted Jewellery Receipt.'))
		pieces = self.get_rows(rows, settlement_status='New Diamonds Pending')
		if not pieces:
			frappe.throw(_('Pick at least one piece waiting for new diamonds.'))
		for row in pieces:
			if row.supplier != receipt.supplier:
				frappe.throw(_('Receipt {0} is from {1}, but {2} went back to {3}.').format(
					jewellery_receipt, receipt.supplier, row.tag, row.supplier
				))
		value = flt(sum(flt(row.amount) for row in frappe.get_all(
			'Jewellery Item Receipt', filters={'parent': jewellery_receipt, 'parenttype': 'Jewellery Receipt'}, fields=['amount']
		)), 2)
		credit = flt(sum(flt(row.agreed_supplier_amount) for row in pieces), 2)
		for row in pieces:
			row.db_set({'settlement_status': 'New Diamonds Received', 'replacement_receipt': jewellery_receipt, 'replacement_value': value})

		money = lambda amount: frappe.format_value(amount, {'fieldtype': 'Currency'})
		difference = flt(value - credit, 2)
		if difference > 0:
			message = _('New diamonds worth {0} received on {1}. The credit of {2} is used, and {3} is paid the balance {4} on the purchase bill.').format(
				money(value), jewellery_receipt, money(credit), receipt.supplier, money(difference))
		elif difference < 0:
			message = _('New diamonds worth {0} received on {1}. {2} still owes {3}.').format(
				money(value), jewellery_receipt, receipt.supplier, money(-difference))
		else:
			message = _('New diamonds worth {0} received on {1}. The credit is fully used.').format(money(value), jewellery_receipt)
		notes = self.adjust_credit(pieces)
		return ' '.join([message] + notes)

	@frappe.whitelist()
	def adjust_supplier_credit(self):
		''' Method to set the credit of pieces settled by new diamonds against their purchase bill once it is made '''
		self.check_permission('write')
		notes = self.adjust_credit([row for row in self.items if row.settlement_status == 'New Diamonds Received' and not row.credit_adjustment])
		return ' '.join(notes) or _('Nothing to adjust.')

	def adjust_credit(self, pieces):
		"""
			method to set each piece's supplier credit against the purchase bill of its new diamonds
			output: list of lines saying what was done

			The credit sits on the supplier's account as a debit from the return, so it is
			reconciled with the bill and only the balance is left to pay.
		"""
		from erpnext.accounts.party import get_party_account

		money = lambda amount: frappe.format_value(amount, {'fieldtype': 'Currency'})
		notes = []
		for row in pieces:
			if row.credit_adjustment or not row.replacement_receipt or not row.supplier_journal:
				continue
			item_codes = frappe.get_all('Jewellery Item Receipt', filters={'parent': row.replacement_receipt, 'parenttype': 'Jewellery Receipt'}, pluck='item_code')
			bills = frappe.db.sql("""
				select distinct invoice.name, invoice.outstanding_amount
				from `tabPurchase Invoice` invoice
				join `tabPurchase Invoice Item` item on item.parent = invoice.name
				where invoice.docstatus = 1 and invoice.supplier = %s and invoice.outstanding_amount > 0 and item.item_code in %s
			""", (row.supplier, tuple(item_codes) or ('',)), as_dict=True)
			if not bills:
				notes.append(_('No purchase bill yet for {0}; use Adjust Supplier Credit once it is made.').format(row.replacement_receipt))
				continue
			amount = min(flt(row.agreed_supplier_amount), flt(bills[0].outstanding_amount))
			reconciliation = frappe.get_doc({
				'doctype': 'Payment Reconciliation',
				'company': self.company,
				'party_type': 'Supplier',
				'party': row.supplier,
				'receivable_payable_account': get_party_account('Supplier', row.supplier, self.company)
			})
			reconciliation.get_unreconciled_entries()
			payments = [entry.as_dict() for entry in reconciliation.payments if entry.reference_name == row.supplier_journal]
			invoices = [entry.as_dict() for entry in reconciliation.invoices if entry.invoice_number == bills[0].name]
			if not payments or not invoices:
				notes.append(_('Could not match the credit {0} with bill {1}; use Payment Reconciliation.').format(row.supplier_journal, bills[0].name))
				continue
			payments[0]['amount'] = amount
			reconciliation.allocate_entries({'payments': payments, 'invoices': invoices})
			reconciliation.reconcile()
			row.db_set('credit_adjustment', bills[0].name)
			left = frappe.db.get_value('Purchase Invoice', bills[0].name, 'outstanding_amount')
			notes.append(_('{0} credit used on bill {1}; balance payable {2}.').format(money(amount), bills[0].name, money(left)))
		return notes

	def update_stock_totals(self):
		''' Method to sum up the returned pieces and set how much of the buyback is still in stock '''
		self.reload()
		returned = [row for row in self.items if row.stock_status == 'Returned to Supplier']
		in_stock = [row for row in self.items if row.stock_status == 'In Buyback Stock']
		self.db_set({
			'total_agreed_supplier': sum(flt(row.agreed_supplier_amount) for row in returned),
			'actual_margin': sum(flt(row.margin) for row in returned),
			'stock_status': 'In Buyback Stock' if len(in_stock) == len(self.items) else ('Partly Settled' if in_stock else 'Closed')
		})


def get_buyback_settings(required=False):
	''' Method to get AuMMS Settings, checked to hold what a buyback posts to when required '''
	settings = frappe.get_cached_doc('AuMMS Settings')
	if required:
		for fieldname in ('buyback_warehouse', 'buyback_payable_account', 'buyback_margin_account'):
			if not settings.get(fieldname):
				frappe.throw(_('Set {0} in AuMMS Settings.').format(_(settings.meta.get_label(fieldname))))
	return settings


def is_diamond(stone_type):
	''' Method to tell a diamond from other stones, by the flag on its Stone Type or by its name '''
	if not stone_type:
		return False
	if frappe.db.get_value('Stone Type', stone_type, 'is_diamond'):
		return True
	return 'diamond' in stone_type.lower()


def set_tag_disabled(tag, disabled):
	''' Method to mark a piece sold (disabled) or in stock, on the Item and its AuMMS Item '''
	frappe.db.set_value('Item', tag, 'disabled', disabled)
	if frappe.db.exists('AuMMS Item', tag):
		frappe.db.set_value('AuMMS Item', tag, 'disabled', disabled)


def make_metal_ledger_entry(stock_entry, row, party_type, party, in_qty, out_qty):
	''' Method to post the metal of a bought back or returned piece to the metal ledger '''
	from aumms.aumms.utils import get_metal_balance_qty, repost_metal_ledger_balance

	if not frappe.db.exists('AuMMS Item', row.tag):
		return
	item = frappe.get_cached_doc('AuMMS Item', row.tag)
	qty = flt(in_qty) or flt(out_qty)
	if not item.item_type or not item.purity or not qty:
		return
	weight_uom = item.weight_uom or frappe.db.get_single_value('AuMMS Settings', 'metal_ledger_uom') or 'Gram'
	posting_time = stock_entry.posting_time or nowtime()
	balance = get_metal_balance_qty(item.item_type, item.purity, weight_uom, stock_entry.posting_date, posting_time)
	amount = flt(qty * flt(row.board_rate), 2)
	frappe.get_doc({
		'doctype': 'Metal Ledger Entry',
		'item_code': row.tag,
		'item_name': item.item_name,
		'posting_date': stock_entry.posting_date,
		'posting_time': posting_time,
		'voucher_type': 'Stock Entry',
		'voucher_no': stock_entry.name,
		'party_type': party_type,
		'party': party,
		'company': stock_entry.company,
		'stock_uom': weight_uom,
		'item_type': item.item_type,
		'purity': item.purity,
		'purity_percentage': item.purity_percentage,
		'board_rate': row.board_rate,
		'in_qty': flt(in_qty),
		'out_qty': flt(out_qty),
		'balance_qty': flt(balance + flt(in_qty) - flt(out_qty), 3),
		'incoming_rate': amount if in_qty else 0,
		'outgoing_rate': amount if out_qty else 0,
		'amount': amount
	}).insert(ignore_permissions=True)
	repost_metal_ledger_balance(item.item_type, item.purity, weight_uom, stock_entry.posting_date, posting_time)


def validate_not_sold_again(row, bought_back_on):
	''' Method to stop a piece going back to the supplier once it is billed again after the buyback '''
	billed = frappe.db.sql("""
		select invoice.name from `tabJewellery Invoice Item` item
		join `tabJewellery Invoice` invoice on invoice.name = item.parent
		where item.item_code = %s and invoice.docstatus = 1 and invoice.transaction_type != 'Purchase'
			and invoice.name != %s and invoice.transaction_date >= %s
		limit 1
	""", (row.tag, row.original_invoice or '', getdate(bought_back_on)))
	if billed:
		frappe.throw(_('Tag {0} is billed again on {1}, so it cannot go back to the supplier.').format(
			frappe.bold(row.tag), get_link_to_form('Jewellery Invoice', billed[0][0])
		))


def validate_not_in_buyback_stock(invoice):
	''' Method to stop a bought back piece being billed before it is put back on sale '''
	if invoice.transaction_type == 'Purchase':
		return
	tags = [item.item_code for item in invoice.items if item.item_code]
	if not tags:
		return
	held = frappe.db.sql("""
		select item.tag, buyback.name from `tabDiamond Buyback Item` item
		join `tabDiamond Buyback` buyback on buyback.name = item.parent
		where buyback.docstatus = 1 and item.stock_status = 'In Buyback Stock' and item.tag in %s
	""", (tuple(tags),))
	if held:
		frappe.throw(_('Tag {0} is in buyback stock on {1}. Move it back to the showroom before billing it.').format(
			frappe.bold(held[0][0]), get_link_to_form('Diamond Buyback', held[0][1])
		))


def apply_buyback_credit(invoice):
	"""
		method to check the buyback credit a Jewellery Invoice uses, once its totals are worked out

		The whole credit is paid onto the bill, together with any scheme redeemed on it,
		so the bill has to be at least that much.
	"""
	invoice.buyback_credit = 0
	if not invoice.diamond_buyback:
		return
	if invoice.transaction_type == 'Purchase':
		frappe.throw(_('A buyback credit is used on a Sales or Exchange bill only.'))
	buyback = frappe.db.get_value('Diamond Buyback', invoice.diamond_buyback,
		['customer', 'customer_name', 'status', 'mode', 'total_amount', 'jewellery_invoice', 'docstatus'], as_dict=True)
	if buyback.docstatus != 1:
		frappe.throw(_('Buyback {0} is not submitted.').format(frappe.bold(invoice.diamond_buyback)))
	if buyback.customer != invoice.customer:
		frappe.throw(_('Buyback {0} belongs to {1}, not to the customer of this bill.').format(
			frappe.bold(invoice.diamond_buyback), buyback.customer_name or buyback.customer
		))
	if buyback.mode != 'Exchange':
		frappe.throw(_('Buyback {0} was paid out in cash.').format(frappe.bold(invoice.diamond_buyback)))
	if not (buyback.status == 'Credit Pending' or (buyback.status == 'Used on Bill' and buyback.jewellery_invoice == invoice.name)):
		frappe.throw(_('Buyback {0} is {1} and cannot be used.').format(frappe.bold(invoice.diamond_buyback), buyback.status))
	invoice.buyback_credit = flt(buyback.total_amount)

	scheme_balance = flt(frappe.db.get_value('Customer Scheme', invoice.customer_scheme, 'total_paid')) if invoice.customer_scheme else 0
	bill_total = flt(invoice.rounded_total or invoice.grand_total)
	if bill_total < flt(invoice.buyback_credit + scheme_balance, 2):
		money = lambda value: frappe.format_value(value, {'fieldtype': 'Currency'})
		frappe.throw(_('The bill total {0} is less than the credit {1} paid onto it. Add items, or pay the buyback out in cash.').format(
			money(bill_total), money(invoice.buyback_credit + scheme_balance)
		))


def use_buyback_credit(invoice):
	"""
		method to pay the buyback credit onto a submitted Jewellery Invoice

		The credit moves off the buyback payable account onto the customer's account and
		is allocated to the bill's Sales Order, the same as a payment at the counter.
	"""
	if not invoice.diamond_buyback:
		return
	buyback = frappe.get_doc('Diamond Buyback', invoice.diamond_buyback)
	if buyback.status != 'Credit Pending':
		return
	from erpnext.accounts.party import get_party_account
	from aumms.aumms.doctype.jewellery_invoice.jewellery_invoice import get_sales_reference

	settings = get_buyback_settings(required=True)
	amount = flt(buyback.total_amount)
	posting_date = invoice.transaction_date or nowdate()
	payment_entry = frappe.get_doc({
		'doctype': 'Payment Entry',
		'payment_type': 'Receive',
		'company': buyback.company,
		'posting_date': posting_date,
		'party_type': 'Customer',
		'party': invoice.customer,
		'paid_from': get_party_account('Customer', invoice.customer, buyback.company),
		'paid_to': settings.buyback_payable_account,
		'paid_amount': amount,
		'received_amount': amount,
		'source_exchange_rate': 1,
		'target_exchange_rate': 1,
		'reference_no': buyback.name,
		'reference_date': posting_date,
		'jewellery_invoice': invoice.name,
		'remarks': _('Diamond buyback {0} used on {1}').format(buyback.name, invoice.name)
	})
	reference = get_sales_reference(invoice)
	if reference and flt(reference.outstanding) > 0:
		payment_entry.append('references', {
			'reference_doctype': reference.doctype,
			'reference_name': reference.name,
			'allocated_amount': min(amount, flt(reference.outstanding))
		})
	payment_entry.insert(ignore_permissions=True)
	payment_entry.submit()
	buyback.db_set({'status': 'Used on Bill', 'jewellery_invoice': invoice.name, 'credit_payment': payment_entry.name})


def release_buyback_credit(invoice):
	"""
		method to give the buyback credit back when the bill it was used on is cancelled

		Its payment is cancelled with the bill, so the credit can be used on another one.
	"""
	if not invoice.diamond_buyback:
		return
	buyback = frappe.db.get_value('Diamond Buyback', invoice.diamond_buyback, ['jewellery_invoice', 'credit_payment'], as_dict=True)
	if not buyback or buyback.jewellery_invoice != invoice.name or not buyback.credit_payment:
		return
	if frappe.db.get_value('Payment Entry', buyback.credit_payment, 'docstatus') == 1:
		# the cancel hook of the Payment Entry puts the buyback back to Credit Pending
		frappe.get_doc('Payment Entry', buyback.credit_payment).cancel()


def payment_entry_on_cancel(doc, method=None):
	''' Method to put a buyback back to Credit Pending when the payment that used its credit is cancelled '''
	for name in frappe.get_all('Diamond Buyback', filters={'credit_payment': doc.name, 'docstatus': 1}, pluck='name'):
		frappe.db.set_value('Diamond Buyback', name, {'status': 'Credit Pending', 'jewellery_invoice': None, 'credit_payment': None})
		frappe.msgprint(_('The credit of buyback {0} can be used again.').format(get_link_to_form('Diamond Buyback', name)), alert=True)


@frappe.whitelist()
def get_customer_pieces(customer):
	"""
		method to list the stone pieces a customer bought that can be bought back
		output: list of dicts of the tag, the bill and what it was sold for

		For a piece whose tag is lost: pieces still sold and not on a buyback already.
	"""
	frappe.has_permission('Diamond Buyback', 'create', throw=True)
	return frappe.db.sql("""
		select item.item_code as tag, invoice.name as invoice, invoice.transaction_date as sold_on,
			item.gold_weight, item.stone_weight, item.amount
		from `tabJewellery Invoice Item` item
		join `tabJewellery Invoice` invoice on invoice.name = item.parent
		join `tabItem` tag on tag.name = item.item_code
		where invoice.customer = %(customer)s and invoice.docstatus = 1 and invoice.transaction_type != 'Purchase'
			and item.has_stone = 1 and tag.disabled = 1
			and not exists (
				select 1 from `tabDiamond Buyback Item` bought
				join `tabDiamond Buyback` buyback on buyback.name = bought.parent
				where bought.tag = item.item_code and buyback.docstatus < 2
					and ifnull(bought.stock_status, '') != 'Back in Showroom'
			)
		order by invoice.transaction_date desc
	""", {'customer': customer}, as_dict=True)
