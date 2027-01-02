import frappe
from frappe import _
from frappe.utils import cint
from aumms.aumms.doctype.jewellery_invoice.jewellery_invoice import set_aumms_items_disabled, set_items_disabled
from aumms.aumms.utils import *

def sales_invoice_on_cancel(doc, method=None):
    '''
        Method to put a sold jewellery piece back on sale when the sale is cancelled.

        Hooked on the Sales Invoice rather than on the Jewellery Invoice, so cancelling
        the invoice on its own works the same way as cancelling it through the
        Jewellery Invoice.
    '''
    jewellery_invoice = frappe.db.get_value('Jewellery Invoice', {'sales_invoice': doc.name}, 'name')
    if jewellery_invoice:
        set_aumms_items_disabled(jewellery_invoice, 0)
        set_items_disabled(jewellery_invoice, 0)

@frappe.whitelist()
def make_sales_invoice_return(source_name, target_doc=None):
    ''' Method to make a Sales Invoice return, after letting its sold pieces through '''
    from erpnext.accounts.doctype.sales_invoice.sales_invoice import make_sales_return
    enable_sold_items_for_return('Sales Invoice', source_name)
    return make_sales_return(source_name, target_doc)

@frappe.whitelist()
def make_delivery_note_return(source_name, target_doc=None):
    ''' Method to make a Delivery Note return, after letting its sold pieces through '''
    from erpnext.stock.doctype.delivery_note.delivery_note import make_sales_return
    enable_sold_items_for_return('Delivery Note', source_name)
    return make_sales_return(source_name, target_doc)

def enable_sold_items_for_return(doctype, source_name):
    '''
        Method to let a sold piece be returned.

        ERPNext refuses a disabled Item on any selling document, and a sold piece has its
        Item disabled, so not even the return form could be made. Only the Item is enabled
        here. The AuMMS Item stays disabled until the return is submitted, so the piece is
        still kept out of a new Jewellery Invoice while the return is a draft.
    '''
    source = frappe.get_doc(doctype, source_name)
    source.check_permission('read')
    if not frappe.has_permission(doctype, 'create'):
        frappe.throw(_('Not permitted to create a {0} return.').format(_(doctype)), frappe.PermissionError)
    if source.docstatus != 1 or (doctype == 'Sales Invoice' and not source.update_stock):
        return
    for aumms_item, item in get_returned_tags(source):
        if frappe.db.get_value('Item', item, 'disabled'):
            frappe.db.set_value('Item', item, 'disabled', 0)

def sales_return_on_submit(doc, method=None):
    '''
        Method to put a returned jewellery piece back on sale.

        A sold piece has its AuMMS Item and Item disabled, so it can't be billed twice.
        A return that brings it back into stock enables both again.
    '''
    if is_stock_return(doc):
        set_returned_tags_disabled(doc, 0)

def sales_return_on_cancel(doc, method=None):
    ''' Method to take the piece off sale again when its return is cancelled '''
    if is_stock_return(doc):
        set_returned_tags_disabled(doc, 1)

def is_stock_return(doc):
    '''
        Method to tell if a return brings the pieces back into stock. A Sales Invoice
        return only does so with Update Stock, a credit note alone leaves the stock as it is.
    '''
    if not doc.get('is_return'):
        return False
    return doc.doctype == 'Delivery Note' or bool(doc.get('update_stock'))

def set_returned_tags_disabled(doc, disabled):
    '''
        Method to set disabled on the AuMMS Item and the Item of every returned piece.

        Rows whose item is not an AuMMS Item are left alone. frappe.db.set_value is used
        so that AuMMS Item.on_update does not run, the same as when the piece was sold.
    '''
    for aumms_item, item in get_returned_tags(doc):
        frappe.db.set_value('AuMMS Item', aumms_item, 'disabled', cint(disabled))
        frappe.db.set_value('Item', item, 'disabled', cint(disabled))

def get_returned_tags(doc):
    ''' Method to get the (AuMMS Item, Item) pairs of the pieces on a return '''
    item_codes = list({row.item_code for row in doc.items if row.item_code})
    if not item_codes:
        return []
    return frappe.get_all('AuMMS Item', filters={'item': ['in', item_codes]}, fields=['name', 'item'], as_list=True)

@frappe.whitelist()
def get_item_details(item_code, item_type, date, time, purity, stock_uom):
    ''' Method for fetching qty, making_charge_percentage, making_charge & board_rate '''
    item_details = { 'qty':0, 'making_charge_percentage':0, 'making_charge':0,  'board_rate':0  }
    if item_code:
        item_doc = frappe.get_doc('Item', item_code)
        item_details['making_charge_based_on'] = item_doc.making_charge_based_on
        item_details['qty'] = item_doc.weight_per_unit
        item_details['making_charge_percentage'] = item_doc.making_charge_percentage
        item_details['making_charge'] = item_doc.making_charge
        item_details['board_rate'] = get_board_rate(item_type, purity, stock_uom, date, time)
    return item_details

@frappe.whitelist()
def check_is_purity_item(item_type):
    ''' Method for fetching items with is_purity_item as 1 '''
    is_purity = ''
    if frappe.db.exists('Item Type', {'name': item_type, 'is_purity_item': 1}):
        is_purity = frappe.db.get_value('Item Type', {'name': item_type , 'is_purity_item': 1}, 'is_purity_item')
    return is_purity

@frappe.whitelist()
def set_customer_type (customer):
    ''' Method for setting customer type in sales invoice item'''
    if frappe.db.exists('Customer', customer, 'customer_type'):
        customer_type = frappe.db.get_value('Customer', customer, 'customer_type')
    return customer_type
