# Copyright (c) 2023, efeone and contributors
# For license information, please see license.txt

import frappe
from frappe.model.document import Document
from frappe.model.naming import append_number_if_name_exists
from frappe.desk.form.assign_to import add as add_assign
from aumms.aumms.utils import create_notification_log

class DesignRequest(Document):
		
	def autoname(self):
		if self.customer_name:
			# a second request of the same title for the customer on the day gets a number
			self.name = append_number_if_name_exists(self.doctype, self.customer + '-' + self.design_title + '-' + frappe.utils.today())

@frappe.whitelist()
def design_analyst_user_query(doctype, txt, searchfield, start, page_len, filters):
    frappe.has_permission("Design Request", "read", throw=True)
    return frappe.db.sql("""
        SELECT
            u.name
        FROM
            `tabUser`u ,
            `tabHas Role` r
        WHERE
            u.name = r.parent and
            r.role = 'Design Analyst' and
            u.enabled = 1 and
            u.name like %s
    """, ("%" + txt + "%"))

@frappe.whitelist()
def assign_design_request(doctype, docname, assign_to):
	frappe.has_permission(doctype, 'write', docname, throw=True)
	assign_to_list = [assign_to]
	add_assign({
				"assign_to": assign_to_list,
				"doctype": doctype,
				"name": docname
			})
	frappe.db.set_value(doctype, docname, 'assigned_person', assign_to)
	frappe.db.commit()
	
	#Send system notification and email to assignee
	subject = "New design request received"
	content = "You've been assigned a new design request for analysis. Please review it at your earliest convenience."
	create_notification_log(doctype, docname, assign_to, subject, content)