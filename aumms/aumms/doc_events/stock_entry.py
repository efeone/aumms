import frappe
from frappe import _

from aumms.aumms.utils import (
	cancel_metal_ledger_entries, get_metal_balance_qty, get_metal_qty, repost_metal_ledger_balance
)

# Stock Entry Types for pieces and metal that leave the shop for a while, with the party
# each one is with. The purpose is what ERPNext does with the stock.
JEWELLERY_STOCK_ENTRY_TYPES = {
	'Metal Issue': 'Material Issue',
	'Approval Issue': 'Material Transfer',
	'Approval Receipt': 'Material Transfer',
	'Supplier Issue': 'Material Transfer',
	'Supplier Receipt': 'Material Transfer',
}
CUSTOMER_TYPES = ('Approval Issue', 'Approval Receipt')
SUPPLIER_TYPES = ('Metal Issue', 'Supplier Issue', 'Supplier Receipt')
DUE_BACK_TYPES = ('Approval Issue', 'Supplier Issue')


def stock_entry_validate(doc, method=None):
	''' Method to check the party and due date a jewellery stock movement needs '''
	entry_type = doc.stock_entry_type
	if entry_type in CUSTOMER_TYPES and not doc.get('jewellery_customer'):
		frappe.throw(_('Customer is required for {0}.').format(_(entry_type)), title=_('Missing Customer'))
	if entry_type in SUPPLIER_TYPES and not doc.get('jewellery_supplier'):
		frappe.throw(_('Supplier is required for {0}.').format(_(entry_type)), title=_('Missing Supplier'))
	if entry_type in DUE_BACK_TYPES and not doc.get('due_back_date'):
		frappe.throw(_('Due Back date is required for {0}.').format(_(entry_type)), title=_('Missing Due Back'))


def stock_entry_on_submit(doc, method=None):
	if doc.stock_entry_type == 'Metal Issue':
		create_metal_issue_ledger_entries(doc)


def stock_entry_on_cancel(doc, method=None):
	if doc.stock_entry_type == 'Metal Issue':
		cancel_metal_ledger_entries(doc)


def create_metal_issue_ledger_entries(doc):
	'''
		Method to take the metal sent out, for example to a refiner, off the metal ledger.

		One entry per row whose item is an AuMMS Item with a purity, held against the
		supplier it went to. Other rows move stock only.
	'''
	series = set()
	for row in doc.items:
		if not frappe.db.exists('AuMMS Item', row.item_code):
			continue
		aumms_item = frappe.get_doc('AuMMS Item', row.item_code)
		if not aumms_item.purity:
			continue
		# a Stock Entry row holds its stock quantity as transfer_qty
		metal_qty, weight_uom = get_metal_qty(aumms_item, frappe._dict(stock_qty=row.transfer_qty))
		balance_qty = get_metal_balance_qty(aumms_item.item_type, aumms_item.purity, weight_uom, doc.posting_date, doc.posting_time)
		frappe.get_doc({
			'doctype': 'Metal Ledger Entry',
			'posting_date': doc.posting_date,
			'posting_time': doc.posting_time,
			'voucher_type': doc.doctype,
			'voucher_no': doc.name,
			'company': doc.company,
			'party_type': 'Supplier',
			'party': doc.jewellery_supplier,
			'item_code': row.item_code,
			'item_name': row.item_name,
			'stock_uom': weight_uom,
			'purity': aumms_item.purity,
			'purity_percentage': aumms_item.purity_percentage,
			'item_type': aumms_item.item_type,
			'batch_no': row.batch_no,
			'in_qty': 0,
			'out_qty': metal_qty,
			'balance_qty': balance_qty - metal_qty,
			'amount': row.amount,
			'entry_type': 'Metal Issue',
		}).insert(ignore_permissions=True)
		series.add((aumms_item.item_type, aumms_item.purity, weight_uom))

	# a back dated issue lands before entries already posted, so their balance is rewritten too
	for item_type, purity, stock_uom in series:
		repost_metal_ledger_balance(item_type, purity, stock_uom, doc.posting_date, doc.posting_time)
	if series:
		frappe.msgprint(_('Metal Ledger Entry is created.'), indicator='green', alert=1)
