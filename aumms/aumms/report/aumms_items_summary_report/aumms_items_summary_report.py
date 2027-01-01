# Copyright (c) 2024, efeone and contributors
# For license information, please see license.txt

import frappe
from frappe import _

def execute(filters=None):
    if not filters:
        filters = {}

    if "item_code" not in filters:
        filters["item_code"] = None

    columns = get_columns(filters)
    data = get_data(filters)
    return columns, data

def get_columns(filters):
    columns = [

        {
            "label": _("Item Group"),
            "fieldname": "item_group",
            "fieldtype": "Link",
            "options": "AuMMS Item Group",
            "width": 180
        },
        {
            "label": _("Item Code"),
            "fieldname": "item_code",
            "fieldtype": "Data",
            "width": 250
        },
        {
            "label": _("Item Count"),
            "fieldname": "item_count",
            "fieldtype": "Int",
            "width": 120
        },
        {
            "label": _("Item Group Count"),
            "fieldname": "item_group_count",
            "fieldtype": "Int",
            "width": 150
        },
    ]
    return columns

def get_data(filters):
    # query = """
    #     SELECT
    #         ai.item_group,
    #         ai.item_code,
    #         item_counts.item_count
    #     FROM
    #         `tabAuMMS Item` ai
    #     JOIN
    #         (SELECT item_group, COUNT(*) AS item_count
    #          FROM `tabAuMMS Item`
    #          GROUP BY item_group) AS item_counts
    #     ON ai.item_group = item_counts.item_group
    #     WHERE 1=1
    # """
    query = """
        SELECT
            CASE WHEN ROW_NUMBER() OVER (PARTITION BY grouped_items.item_group ORDER BY ai.item_code) = 1
                 THEN grouped_items.item_group
                 ELSE ''
            END AS item_group,
            CASE WHEN ROW_NUMBER() OVER (PARTITION BY grouped_items.item_group ORDER BY ai.item_code) = 1
                 THEN grouped_items.item_group_count
                 ELSE NULL
            END AS item_group_count,
            ai.item_code,
            COUNT(*) AS item_count
        FROM
            (SELECT
                 item_group,
                 COUNT(*) AS item_group_count
             FROM
                 `tabAuMMS Item`
             WHERE
                 disabled = 0
             GROUP BY
                 item_group) AS grouped_items
        JOIN
            `tabAuMMS Item` AS ai
        ON
            grouped_items.item_group = ai.item_group
    """

    # filter values are passed as query parameters, never put into the query text
    # a sold piece is disabled and is no longer in the summary
    conditions = ["ai.disabled = 0"]
    values = {}
    if filters.get("item_code"):
        conditions.append("ai.item_code LIKE %(item_code)s")
        values["item_code"] = "%{0}%".format(filters.get("item_code"))

    if filters.get("item_group"):
        conditions.append("ai.item_group = %(item_group)s")
        values["item_group"] = filters.get("item_group")

    query += " WHERE " + " AND ".join(conditions)

    query += " GROUP BY ai.item_code"

    data = frappe.db.sql(query, values, as_dict=True)

    return data
