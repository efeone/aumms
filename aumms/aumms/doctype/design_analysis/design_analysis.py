# Copyright (c) 2023, efeone and contributors
# For license information, please see license.txt

import frappe
from frappe import _
from frappe.model import no_value_fields, table_fields
from frappe.model.document import Document
from frappe.utils import flt
from frappe.model.naming import append_number_if_name_exists
from frappe.desk.form.assign_to import add as add_assign
from aumms.aumms.utils import create_notification_log

# statuses a design is decided with, set by a Supervisor only
DECISION_STATUSES = ('Approved', 'Rejected')
# statuses after which the approved design is not changed any more
APPROVED_STATUSES = ('Approved', 'BOM Created', 'Work Order Created')
# fields still written once the design is approved, by the BOM and Work Order steps
FIELDS_AFTER_APPROVAL = ('status', 'bom_created', 'bom_no', 'assigned_person', 'comment')

class DesignAnalysis(Document):
    def autoname(self):
          if self.customer_name:
               # a second analysis of the same item for the customer on the day gets a number
               self.name = append_number_if_name_exists(self.doctype, self.customer_name + '-' + self.item_code + '-' + frappe.utils.today())

    def validate(self):
        self.validate_approval()

    def validate_approval(self):
        '''
            Method to hold the approval on the server, the buttons on the form being only
            a screen check

            Only a Supervisor approves or rejects a design, and an approved design is what
            the BOM is made from, so it is not changed after that.
        '''
        before = self.get_doc_before_save()
        old_status = before.status if before else None
        if self.status in DECISION_STATUSES and self.status != old_status:
            if not {'Supervisor', 'System Manager'} & set(frappe.get_roles()):
                frappe.throw(_('Only a Supervisor can set a Design Analysis to {0}.').format(_(self.status)), frappe.PermissionError)

        if old_status not in APPROVED_STATUSES:
            return
        for df in self.meta.fields:
            if df.fieldname in FIELDS_AFTER_APPROVAL or (df.fieldtype in no_value_fields and df.fieldtype not in table_fields):
                continue
            if df.fieldtype in table_fields:
                changed = get_rows(self, df.fieldname) != get_rows(before, df.fieldname)
            else:
                changed = self.has_value_changed(df.fieldname)
            if changed:
                frappe.throw(_('{0} cannot be changed, the design is already {1}.').format(_(df.label), _(old_status)))
    def on_update(self):
        # Design Request is optional on an analysis
        if not self.design_request:
            return
        design_request_doc = frappe.get_doc("Design Request", self.design_request)
        design_request_doc.status = self.status
        # only the read only status is copied from the analysis the user is allowed to save,
        # so a user without write on Design Request is not stopped by it
        design_request_doc.save(ignore_permissions=True)

    @frappe.whitelist()
    def create_bom_function(self, assign_to):
        # the BOM and the Stock Entry are saved with ignore_permissions, so the user has to be
        # one who can change this analysis, not only read it
        self.check_permission("write")
        bom = frappe.new_doc('BOM')
        bom.item = self.item
        for row in self.verified_item:
            bom_row = bom.append('items')
            bom_row.item_code = row.item
            bom_row.uom = row.unit_of_measure
            bom_row.qty = row.quantity
        bom.flags.ignore_mandatory = True
        bom.save(ignore_permissions=True)
        assign_to_list = [assign_to]
        add_assign({
                "assign_to": assign_to_list,
                "doctype": bom.doctype,
                "name": bom.name
            })
        s_warehouse = frappe.get_single("AuMMS Settings").get("default_warehouse")
        t_warehouse = frappe.get_value("Smith", {"email" : assign_to}, "warehouse")
        if not t_warehouse:
            frappe.throw(_("Set the Warehouse of the Smith with email {0} to move the metal to them.").format(assign_to))
        stock_entry = frappe.new_doc("Stock Entry")
        stock_entry.company = frappe.db.get_value("Warehouse", t_warehouse, "company")
        stock_entry.stock_entry_type = "Material Transfer"
        for row in self.verified_item:
            items_row = stock_entry.append('items')
            items_row.item_code = row.item
            items_row.s_warehouse = s_warehouse
            items_row.t_warehouse = t_warehouse
            items_row.qty = row.quantity
            items_row.allow_zero_valuation_rate = 1
        stock_entry.submit()
        frappe.msgprint("BOM Created", indicator="green", alert=1)
        frappe.msgprint("Stock Entry Created", indicator="green", alert=1)
        #Send system notification and email to assignee
        subject = "New BOM request received"
        content = "You've been assigned a new BOM for work order creation. Please review it at your earliest convenience."
        create_notification_log("BOM", bom.name, assign_to, subject, content)
        return bom.name

def get_rows(doc, fieldname):
    ''' Method to read a table as plain values, to tell whether it was changed '''
    skip = ('name', 'idx', 'owner', 'creation', 'modified', 'modified_by', 'parent', 'parentfield', 'parenttype', 'doctype', 'docstatus')
    return [{key: value for key, value in row.as_dict().items() if key not in skip and not key.startswith('__')} for row in doc.get(fieldname)]

@frappe.whitelist()
def head_of_smith_user_query(doctype, txt, searchfield, start, page_len, filters):
    frappe.has_permission("Design Analysis", "read", throw=True)
    return frappe.db.sql("""
        SELECT
            u.name
        FROM
            `tabUser`u ,
            `tabHas Role` r
        WHERE
            u.name = r.parent and
            r.role = 'Head of Smith' and
            u.enabled = 1 and
            u.name like %s
    """, ("%" + txt + "%"))

@frappe.whitelist()
def create_aumms_item_from_design_analysis(weight, item, item_group, purity, gold_weight=None):
    #Calculate Item Code to set as docname, from the approved weight
    weight = flt(weight)
    if weight <= 0:
        frappe.throw(_("Please set the Approver Weight before approving."))
    weight = int(weight*1000)
    weight_with_zero = str(weight).zfill(6)
    doc_name = item + '-' + weight_with_zero
    # Create a new Aumms Item document
    aumms_item = frappe.get_doc({
        "doctype": "AuMMS Item",
        "item_name": item,
        "item_code": doc_name,
        "item_group": item_group,
        "purity": purity,
        "gold_weight": flt(gold_weight)
    })

    # Save the Aumms Item document
    aumms_item.insert()

    frappe.msgprint("AuMMS Item Created: {}".format(aumms_item.name), indicator="green", alert=1)

    return aumms_item.name

@frappe.whitelist()
def fetch_design_details(parent):
	frappe.has_permission('Design Request', 'read', parent, throw=True)
	design_details = frappe.get_all(
		'Design Details',
		filters={'parenttype': 'Design Request', 'parent': parent},
		fields=['material', 'item_type', 'purity', 'unit_of_measure', 'quantity', 'is_customer_provided']
	)

	return design_details

@frappe.whitelist()
def supervisor_user_query(doctype, txt, searchfield, start, page_len, filters):
    frappe.has_permission("Design Analysis", "read", throw=True)
    return frappe.db.sql("""
        SELECT
            u.name
        FROM
            `tabUser`u ,
            `tabHas Role` r
        WHERE
            u.name = r.parent and
            r.role = 'Supervisor' and
            u.enabled = 1 and
            u.name like %s
    """, ("%" + txt + "%"))

@frappe.whitelist()
def create_design_request(design_analysis):
    # The Design Request is saved with ignore_permissions, so the rights are checked here
    frappe.has_permission('Design Analysis', 'read', design_analysis, throw=True)
    frappe.has_permission('Design Request', 'create', throw=True)
    doc = frappe.get_doc('Design Analysis', design_analysis)
    if doc.dr_required_check == 1:
        for design_detail in doc.design_details:
            # the material is the title of the request, a row without one cannot be requested
            if design_detail.dr_required == 1 and design_detail.material:
                design_request = frappe.new_doc('Design Request')
                design_request.customer = doc.customer_name
                design_request.mobile_no = doc.mobile_no
                design_request.design_title = design_detail.material
                design_request.delivery_date = frappe.utils.today()
                design_request.flags.ignore_mandatory = True
                design_request.save(ignore_permissions=True)
                frappe.msgprint("Design Request Created for the material {}".format(design_request.design_title), indicator="green", alert=1)

@frappe.whitelist()
def assign_design_analysis(doctype, docname, assign_to):
    frappe.has_permission(doctype, 'write', docname, throw=True)
    assign_to_list = [assign_to]
    add_assign({
    "assign_to": assign_to_list,
    "doctype": doctype,
    "name": docname
    })
