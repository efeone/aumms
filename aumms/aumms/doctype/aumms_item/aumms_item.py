# Copyright (c) 2023, efeone and contributors
# For license information, please see license.txt

import json

import frappe
from frappe import _
from frappe.model.document import Document
from frappe.utils import flt, getdate
from erpnext.stock.doctype.item.item import get_uom_conv_factor
from aumms.aumms.doc_events.item import create_qr
from frappe.utils import strip

# Fields used to map AuMMS Item to Item
aumms_item_fields = [
    "item_code",
    "item_name",
    "item_type",
    "stock_uom",
    "disabled",
    "is_stock_item",
    "making_charge_based_on",
    "making_charge_percentage",
    "making_charge",
    "purity",
    "purity_percentage",
    "is_purity_item",
    "description",
    "weight_per_unit",
    "weight_uom",
    "is_purchase_item",
    "purchase_uom",
    "is_sales_item",
    "sales_uom",
    "gold_weight",
    "has_stone",
    "stone_weight",
    "stone_charge",
]


class AuMMSItem(Document):
    def validate(self):
        self.validate_gold_weight()
        """ Method to validate Item name and Item Code """
        """
		self.validate_stone_weight()
		self.validate_stone_charge()"""

        if self.is_new():
            self.validate_item_name()
            self.validate_item_code()
        self.validate_gross_wt_stone_wt_and_charge()

    """def validate_stone_weight(self):
		if not self.stone_weight and self.is_stone_item:
			frappe.throw(_('Please Enter Stone weight'))

	def validate_stone_charge(self):
		if not self.stone_charge and self.is_stone_item:
			frappe.throw(_('Please Enter Stone Charge'))"""

    def autoname(self):
        if frappe.db.get_default("item_naming_by") == "Naming Series":
            from frappe.model.naming import set_name_by_naming_series

            set_name_by_naming_series(self)
            self.item_code = self.name

        self.item_code = strip(self.item_code)
        self.name = self.item_code

    def before_save(self):
        create_qr(self)

    def validate_gold_weight(self):
        if not self.gold_weight and not self.is_stone_item:
            frappe.throw("Gold Weight is mandatory")

    def after_insert(self):
        """Method to create Item from AuMMS Item"""
        self.create_or_update_item()

    def on_update(self):
        """Method to update created Item on changes of AuMMS Item"""
        self.create_or_update_item(self.item)

    def validate_item_name(self):
        """Method to validate AuMMS Item Name wrt to Item Name"""
        if self.item_name:
            if frappe.db.exists("Item", {"item_name": self.item_name}):
                frappe.throw(
                    "Item already exists with Item Name `{0}`.".format(
                        frappe.bold(self.item_name)
                    )
                )

    def validate_gross_wt_stone_wt_and_charge(self):
        """Method to validate AuMMS Item calculate missing wrt to Item Name"""
        for fieldname in ("gold_weight", "stone_weight", "weight_per_unit"):
            if flt(self.get(fieldname)) < 0:
                frappe.throw(_("{0} cannot be negative.").format(self.meta.get_label(fieldname)))
        for row in self.stone_details:
            if flt(row.stone_weight) < 0:
                frappe.throw(_("Row {0}: Stone Weight cannot be negative.").format(row.idx))

        # totals are worked out on every save, so an import or an API edit keeps them right
        stone_weight_in_weight_uom = flt(self.stone_weight)
        if self.has_stone and self.stone_details:
            stone_charge = 0
            stone_weight = 0
            stone_weight_in_weight_uom = 0
            for item in self.stone_details:
                stone_charge = +stone_charge + flt(item.stone_charge)
                stone_weight = +stone_weight + flt(item.stone_weight)
                stone_weight_in_weight_uom += flt(item.stone_weight) * self.get_stone_conversion_factor(item.item_name)
            self.stone_weight = stone_weight
            self.stone_charge = stone_charge

        if self.gold_weight:
            # a stone weighed in carat is turned to the gold weight uom before it is added
            self.weight_per_unit = flt(self.gold_weight) + (stone_weight_in_weight_uom if self.has_stone else 0)

    def get_stone_conversion_factor(self, stone_item):
        """Method to get the factor that turns a stone's weight into the weight uom of this item"""
        stone_uom = stone_item and frappe.db.get_value("AuMMS Item", stone_item, "weight_uom")
        if not stone_uom or not self.weight_uom or stone_uom == self.weight_uom:
            return 1
        return flt(get_uom_conv_factor(stone_uom, self.weight_uom)) or 1

    def validate_item_code(self):
        """Method to validate AuMMS Item Code wrt to Item Code"""
        if self.item_code:
            if frappe.db.exists("Item", {"item_code": self.item_code}):
                frappe.throw(
                    "Item already exists with Item Code `{0}`.".format(
                        frappe.bold(self.item_code)
                    )
                )

    def create_or_update_item(self, item=None):
        """Method to create or update Item from AuMMS Item"""
        item_group = frappe.db.get_value(
            "AuMMS Item Group", self.item_group, "item_group"
        )
        if not item:
            # Case of new Item
            if not frappe.db.exists("Item", self.name):
                # Creating new Item object
                item_doc = frappe.new_doc("Item")
            else:
                # Case of exception
                return 0
        else:
            # Case of existing Item
            if frappe.db.exists("Item", item):
                # Creating existing Item object
                item_doc = frappe.get_doc("Item", item)
            else:
                # Case of exception
                return 0

        # Check Item Group existance and set Item Group
        if item_group:
            item_doc.set("item_group", item_group)

        # Set values to Item from AuMMS Item
        for aumms_item_field in aumms_item_fields:
            item_doc.set(aumms_item_field, self.get(aumms_item_field))

        item_doc.is_aumms_item = 1
        item_doc.custom_is_raw_material = self.is_raw_material

        # Clear and Set UOMs to Item
        item_doc.uoms = []
        for uom in self.uoms:
            row = item_doc.append("uoms")
            row.uom = uom.uom
            row.conversion_factor = uom.conversion_factor

        if not item:
            # Case of new Item
            item_doc.insert(ignore_permissions=True)
            # Set Item Group link to AuMMS Item Group
            frappe.db.set_value("AuMMS Item", self.name, "item", item_doc.name)
        elif frappe.db.exists("Item", item):
            # case of updating existing Item
            item_doc.save(ignore_permissions=True)


@frappe.whitelist()
def create_opening_stock_from_list(item_list_json):
    item_list = json.loads(item_list_json)
    # Check before queueing, so the user is told now and not in a failed background job
    frappe.has_permission("Stock Reconciliation", "create", throw=True)
    for item in item_list:
        frappe.has_permission("AuMMS Item", "read", item, throw=True)
    validate_opening_stock(item_list)
    frappe.enqueue(
        create_opening_stock,
        queue="default",
        timeout=6000,
        job_name="Opening Stock Creation",
        at_front=True,
        item_list=item_list,
    )
    return "Opening stock creation has been enqueued."



@frappe.whitelist()
def create_opening_stock(item_list, board_rate=None):
    """
    Function to create Opening Stock 
    """
    # The list view sends many items, the form one
    if isinstance(item_list, str):
        item_list = [item_list]

    # The Stock Reconciliation is inserted with ignore_permissions, so the rights are checked here
    frappe.has_permission("Stock Reconciliation", "create", throw=True)
    for item in item_list:
        frappe.has_permission("AuMMS Item", "read", item, throw=True)
    validate_opening_stock(item_list)

    warehouse = frappe.db.exists("Warehouse", {"name": ["like", "%Stores%"]})
    account = frappe.db.exists("Account", {"name": ["like", "%Temporary Opening%"]})

    if not warehouse or not account:
        frappe.throw("Required Warehouse or Account not found.")

    current_date = getdate()

    # Fetch the actual board rate value using the `board_rate` field from the selected Board Rate document
    if board_rate:
        board_rate_value = frappe.db.get_value("Board Rate", board_rate, "board_rate")
        board_rate = float(board_rate_value) if board_rate_value else 0
    else:
        board_rate = 0

    try:
        doc = frappe.new_doc("Stock Reconciliation")
        doc.purpose = "Opening Stock"
        # the opening gold has to reach the metal ledger when the reconciliation is submitted
        doc.keep_metal_ledger = 1
        doc.expense_account = account
        doc.date = current_date

        for item in item_list:
            aumms_item = frappe.get_doc("AuMMS Item", item)
            doc.append(
                "items",
                {
                    "item_code": aumms_item.item_code,
                    "warehouse": warehouse,
                    "qty": 1,
                    "valuation_rate": board_rate * aumms_item.gold_weight,
                },
            )
        
        
        doc.insert(ignore_permissions=True)
        return doc.name  

    except Exception as e:
        frappe.log_error(frappe.get_traceback(), "Opening Stock Creation Error")
        frappe.throw(_("An error occurred while creating the Opening Stock: {0}").format(str(e)))


def validate_opening_stock(item_list):
    ''' Method to stop a second opening stock for a piece that is already in stock or has one '''
    for item in item_list:
        item_code = frappe.db.get_value("AuMMS Item", item, "item_code") or item
        if frappe.db.exists("Stock Ledger Entry", {"item_code": item_code, "is_cancelled": 0}) or frappe.db.exists(
            "Stock Reconciliation Item", {"item_code": item_code, "docstatus": ["<", 2]}
        ):
            frappe.throw(_("Item {0} already has stock or an Opening Stock entry.").format(item_code))
