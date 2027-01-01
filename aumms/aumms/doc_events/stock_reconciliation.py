import frappe
from frappe import _
from frappe.utils import flt

from aumms.aumms.utils import (
	cancel_metal_ledger_entries,
	get_metal_aumms_item,
	get_metal_balance_qty,
	get_metal_qty,
	repost_metal_ledger_balance,
)


def insert_metal_ledger_entry(doc, item, aumms_item_doc):
	"""
	Method to post the metal a reconciliation row adds or takes away

	The row sets the stock to its qty, so the metal moved is the difference from the qty
	that stood before it, not the gold weight of one piece.
	"""
	qty_difference = flt(item.qty) - flt(item.current_qty)
	if not qty_difference:
		return None

	metal_qty, weight_uom = get_metal_qty(aumms_item_doc, frappe._dict(stock_qty=abs(qty_difference)))
	balance_qty = get_metal_balance_qty(
		aumms_item_doc.item_type, aumms_item_doc.purity, weight_uom, doc.posting_date, doc.posting_time
	)
	in_qty = metal_qty if qty_difference > 0 else 0
	out_qty = metal_qty if qty_difference < 0 else 0

	fields = {
		"doctype": "Metal Ledger Entry",
		"posting_date": doc.posting_date,
		"posting_time": doc.posting_time,
		"voucher_type": doc.doctype,
		"voucher_no": doc.name,
		"company": frappe.defaults.get_defaults().company,
		"item_code": item.item_code,
		"item_name": item.item_name,
		"stock_uom": weight_uom,
		"purity": aumms_item_doc.purity,
		"purity_percentage": aumms_item_doc.purity_percentage,
		"board_rate": item.valuation_rate,
		"batch_no": item.batch_no,
		"item_type": aumms_item_doc.item_type,
		"in_qty": in_qty,
		"out_qty": out_qty,
		"balance_qty": balance_qty + in_qty - out_qty,
		"amount": flt(item.amount_difference),
		"incoming_rate" if in_qty else "outgoing_rate": item.valuation_rate,
		"entry_type": "Opening Stock" if doc.purpose == "Opening Stock" else None,
	}

	frappe.get_doc(fields).insert(ignore_permissions=1)
	return (aumms_item_doc.item_type, aumms_item_doc.purity, weight_uom)


def create_mle_against_sr(doc, method=None):
	"""
	Method to create metal ledger entries on submit.
	"""
	if not doc.keep_metal_ledger:
		return

	metal_ledger_series = set()
	for item in doc.items:
		aumms_item_doc = get_metal_aumms_item(item.item_code)
		# a row that is not metal has no place on the metal ledger
		if not aumms_item_doc:
			continue
		series = insert_metal_ledger_entry(doc, item, aumms_item_doc)
		if series:
			metal_ledger_series.add(series)

	# a back dated reconciliation lands before entries already posted, so their balance is rewritten
	for item_type, purity, stock_uom in metal_ledger_series:
		repost_metal_ledger_balance(item_type, purity, stock_uom, doc.posting_date, doc.posting_time)

	if metal_ledger_series:
		frappe.msgprint(_("Metal Ledger Entry is created."), indicator="green", alert=1)


def reverse_mle_against_sr(doc, method=None):
	"""
	Method to cancel metal ledger entries on cancel, the way the other vouchers cancel theirs.
	"""
	cancel_metal_ledger_entries(doc, method)
