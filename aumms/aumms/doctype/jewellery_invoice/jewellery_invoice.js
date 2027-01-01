// Copyright (c) 2023, efeone and contributors
// For license information, please see license.txt

frappe.ui.form.on('Jewellery Invoice', {
	setup: function(frm) {
		set_filters(frm);
		// the request shown under Connections made this piece, it is not raised from the invoice
		frm.can_make_methods = { 'Manufacturing Request': () => false };
	},
	transaction_date: function(frm) {
		if (frm.doc.transaction_date ) {
			frm.doc.items.forEach((child) => {
				set_item_details(frm, child);
			});
			// the old gold is bought at the rate of the new date too
			(frm.doc.old_jewellery_items || []).forEach((child) => {
				set_old_gold_rate(frm, child.doctype, child.name);
			});
		}
	},
	customer: function(frm) {
		//method for setting the customer type
		if (frm.doc.customer) {
			frappe.call({
				method : 'aumms.aumms.doc_events.sales_order.set_customer_type',
				args : {
					customer: frm.doc.customer
				},
				callback : function(r) {
					if (r.message) {
						if(frm.doc.items){
							frm.doc.items.forEach((child) => {
								child.customer_type = r.message
							});
						}
					}
				}
			})
		}
	},

	delivery_date: function(frm){
		if(frm.doc.delivery_date){
			set_missing_delivery_dates(frm);
		}
	},
	onload: function(frm){
		set_default_taxes_template(frm);
	},
	company: function(frm){
		set_default_taxes_template(frm);
	},
	refresh: function(frm){
		hide_stone_details_add_row(frm);
		if(frm.doc.docstatus===1){
			create_custom_buttons(frm);
		}
	},
	onload_post_render: function(frm){
		remove_previous_links(frm);
	},
	transaction_type: function(frm){
		set_net_weight_and_amount(frm);
	},
	sales_taxes_and_charges_template: function(frm) {
		if (frm.doc.sales_taxes_and_charges_template) {
				frappe.call({
						method: 'aumms.aumms.doctype.jewellery_invoice.jewellery_invoice.get_sales_taxes_and_charges_details',
						args: {
								//Tax is charged on the net total, so any discount comes off before the rate
								sales_taxes_and_charges_template: frm.doc.sales_taxes_and_charges_template,
								total_gold_amount : flt(frm.doc.total_gold_amount) - flt(frm.doc.discount_amount),
								jewellery_invoice: frm.doc.name
						},
						callback: function(response) {
								if (response.message) {
										frm.clear_table("custom_sales_taxes_and_charges");
										var total_taxes_and_charges = 0
										response.message.forEach(function(tax) {
												frm.add_child("custom_sales_taxes_and_charges", {
														charge_type: tax.charge_type,
														account_head: tax.account_head,
														description: tax.description,
														rate: tax.rate,
														tax_amount: tax.tax_amount,
														included_in_print_rate: tax.included_in_print_rate,
														total : tax.total
												});
												total_taxes_and_charges += tax.tax_amount
										});
										frm.set_value('custom_total_taxes_and_charges', total_taxes_and_charges)
										frm.refresh_field('custom_total_taxes_and_charges');
										frm.refresh_field("custom_sales_taxes_and_charges");
								}
						}
				});
		}
	},
	scan_barcode(frm) {
		const scanned = (frm.doc.scan_barcode || "").trim();
		if (!scanned) return;
		let payload;
		try {
			payload = JSON.parse(scanned);
		} catch (e) {
			payload = {
				item_code: scanned
			};
		}
		if (!payload.item_code) {
			frappe.show_alert({
				message: __("Scanned code has no item_code"),
				indicator: "red"
			});
			frm.set_value("scan_barcode", "");
			return;
		}
		frappe.call({
			method: "aumms.aumms.doctype.jewellery_invoice.jewellery_invoice.get_scanned_item_details",
			args: {
				item_code: payload.item_code,
				company: frm.doc.company,
				customer: frm.doc.customer,
				posting_date: frm.doc.transaction_date
			},
			freeze: true,
			callback(r) {
				if (r.message) {
					add_scanned_item(frm, r.message, payload);
				} else {
					frappe.show_alert({
						message: __("No details returned for scanned item"),
						indicator: "red"
					});
				}
				frm.set_value("scan_barcode", "");
			},
			error(err) {
				console.error(
					"Error fetching scanned item:",
					err
				);
				frm.set_value("scan_barcode", "");
			}
		});
	}
});

frappe.ui.form.on('Old Jewellery Item', {
	item_code: function(frm, cdt, cdn) {
		set_old_gold_rate(frm, cdt, cdn);
	},
	// the rate is of the purity bought, so it is fetched again when the purity is changed
	purity: function(frm, cdt, cdn) {
		set_old_gold_rate(frm, cdt, cdn);
	},
	weight: function(frm, cdt, cdn){
		let d = locals[cdt][cdn];
		let total_old_gold_weight;
		if (d.weight){
			frappe.model.set_value(cdt, cdn, 'amount', d.weight * d.rate);
			frm.refresh_field('old_jewellery_items');
			if(frm.doc.total_old_gold_weight){
				total_old_gold_weight = frm.doc.total_old_gold_weight
			}
			total_old_gold_weight = total_old_gold_weight + d.weight;
			frm.set_value('total_old_gold_weight', total_old_gold_weight);
		}
	},
	rate: function(frm, cdt, cdn){
		let d = locals[cdt][cdn];
		if (d.rate){
			//set amount with rate * weight
			frappe.model.set_value(cdt, cdn, 'amount', d.weight * d.rate);
			frm.refresh_field('old_jewellery_items');
		}
	},
	amount: function(frm){
		set_net_weight_and_amount(frm);
	},
	old_jewellery_items_add: function(frm){
		set_net_weight_and_amount(frm);
	},
	old_jewellery_items_remove: function(frm){
		set_net_weight_and_amount(frm);
	},
});

let set_old_gold_rate = function(frm, cdt, cdn) {
	let d = locals[cdt][cdn];

	if (d.item_code && d.purity && d.stock_uom) {

		frappe.call({
			method: 'aumms.aumms.utils.get_board_rate',
			args: {
					'item_type': d.item_type,
					'date': frm.doc.transaction_date,
					'purity': d.purity,
					'stock_uom': d.stock_uom
			},
			callback: function(r) {
				if (r.message) {
					let board_rate = r.message
					frappe.model.set_value(cdt, cdn, 'board_rate', board_rate);
					frappe.model.set_value(cdt, cdn, 'rate', board_rate)
					frm.refresh_field('old_jewellery_items');
				}
			}
		});
	}
}

function add_scanned_item(frm, d, scanned) {
    if (!d || !d.item_code) {
        frappe.show_alert({
            message: __("Invalid AuMMS Item"),
            indicator: "red"
        });
        return;
    }

    // ---------------------------------------------------------
    // Each piece is unique, scanning it again must not add it twice
    // ---------------------------------------------------------

    const existing = (frm.doc.items || []).find(
        row => row.item_code === d.item_code
    );

    if (existing) {
        frappe.show_alert({
            message: __("{0} is already added", [
                d.item_code
            ]),
            indicator: "orange"
        });

        return;
    }

    // ---------------------------------------------------------
    // Find blank row
    // ---------------------------------------------------------

    let row = (frm.doc.items || []).find(
        row => !row.item_code
    );
    if (!row) {
        row = frm.add_child("items");
    }

    // ---------------------------------------------------------
    // Get child table fields
    // ---------------------------------------------------------

    const child_dt = frm.fields_dict.items.grid.doctype;

    const valid_fields = new Set(
        frappe.get_meta(child_dt).fields.map(
            field => field.fieldname
        )
    );

    const candidate = {
        item_name: d.item_name,
        description: d.description,
        item_group: d.item_group,
        item_type: d.item_type,
        is_purity_item: d.is_purity_item,
        purity: d.purity,
        stock_uom: d.stock_uom,
        uom: d.uom,
        conversion_factor: d.conversion_factor || 1,
        gold_weight: d.gold_weight,
        stone_weight: d.stone_weight,
        net_weight: d.net_weight,
        weight_uom: d.weight_uom,
        purity_percentage: d.purity_percentage,
        making_charge_based_on: d.making_charge_based_on,
        making_charge_percentage: d.making_charge_percentage,
        making_charge: d.making_charge,
        stone_charge: d.stone_charge,
        rate: d.rate || 0,
        price_list_rate: d.price_list_rate || 0,
        qty: 1,
    };

    for (const [fieldname, value] of Object.entries(candidate)) {
        if (
            fieldname === "item_code" ||
            value === undefined ||
            value === null
        ) {
            continue;
        }
        if (valid_fields.has(fieldname)) {
            frappe.model.set_value(
                row.doctype,
                row.name,
                fieldname,
                value
            );
        } else {
            console.warn(
                "Field not found in child table:",
                fieldname
            );
        }
    }
    if (valid_fields.has("item_code")) {
        frappe.model.set_value(
            row.doctype,
            row.name,
            "item_code",
            d.item_code
        );
    }
    frm.refresh_field("items");

    frappe.show_alert({
        message: __("Added {0}", [
            d.item_name || d.item_code
        ]),
        indicator: "green"
    });
}
frappe.ui.form.on('Jewellery Invoice Item', {

	gold_weight: function(frm, cdt, cdn){
		let d = locals[cdt][cdn];
		let total_gold_weight;
		if (d.gold_weight){
			//set amount_with_out_making_charge while changing gold_weight
			frappe.model.set_value(d.doctype, d.name, 'amount_with_out_making_charge', d.gold_weight * d.board_rate);
			frappe.model.set_value(d.doctype, d.name, 'net_amount_with_out_making_charge', d.amount_with_out_making_charge + d.stone_charge);
			//set amount with rate * gold_weight
			frappe.model.set_value(d.doctype, d.name, 'amount', d.gold_weight * d.rate);
			frm.refresh_field('items');
			if(frm.doc.total_gold_weight){
				total_gold_weight = frm.doc.total_gold_weight
			}
			total_gold_weight = total_gold_weight + d.gold_weight;
			frm.set_value('total_gold_weight', total_gold_weight);
		}
	},
	rate: function(frm, cdt, cdn){
		let d = locals[cdt][cdn];
		if (d.rate){
			//set amount with rate * gold_weight
			frappe.model.set_value(d.doctype, d.name, 'amount', d.gold_weight * d.rate);
			frm.refresh_field('items');
		}
	},
	amount: function(frm, cdt, cdn) {
		set_net_weight_and_amount(frm);
		// set_totals(frm);
	},
	making_charge_percentage: function(frm, cdt, cdn){
		let d = locals[cdt][cdn];
		set_making_charge(d);
		frm.refresh_field('items')
	},
	amount_with_out_making_charge: function(frm, cdt, cdn){
		let d = locals[cdt][cdn];
		if (d.amount_with_out_making_charge){
			frappe.model.set_value(d.doctype, d.name, 'net_amount_with_out_making_charge', d.amount_with_out_making_charge + d.stone_charge);
			set_making_charge(d);
			let rate = (d.net_amount_with_out_making_charge + d.making_charge)/d.gold_weight
			if (rate)
			{
				//set rate by the change of amount_with_out_making_charge
				frappe.model.set_value(d.doctype, d.name, 'rate', rate);
			}
		}
		frm.refresh_field('items');
	},
	net_amount_with_out_making_charge: function(frm, cdt, cdn){
		let d = locals[cdt][cdn];
		if(d.net_amount_with_out_making_charge){
			let rate = (d.net_amount_with_out_making_charge + d.making_charge)/d.gold_weight
			if (rate)
			{
				//set rate by the change of amount_with_out_making_charge
				frappe.model.set_value(d.doctype, d.name, 'rate', rate);
			}
		}
		frm.refresh_field('items');
	},
	making_charge:function(frm, cdt, cdn) {
		let d = locals[cdt][cdn];
		if(d.making_charge) {
			let rate = (d.net_amount_with_out_making_charge + d.making_charge)/d.gold_weight
			if (rate)
			{
				//set rate by the change of making_charge
				frappe.model.set_value(d.doctype, d.name, 'rate', rate);
				frm.refresh_field('items');
			}
		}
	},
	stone_charge:function(frm, cdt,cdn){
		let d = locals[cdt][cdn];
		if(d.stone_charge){
			frappe.model.set_value(d.doctype, d.name, 'net_amount_with_out_making_charge', d.amount_with_out_making_charge + d.stone_charge);
			frm.refresh_field('items');
		}
	},
	conversion_factor:function(frm, cdt,cdn){
		let d = locals[cdt][cdn];
		if(d.conversion_factor){
			var rate = d.board_rate * d.conversion_factor;
			//set rate by the change of conversion_factor
			frappe.model.set_value(d.doctype, d.name, 'rate', rate);
			frm.refresh_field('items');
		}
	},
	items_add: function(frm, cdt, cdn) {
		let child = locals[cdt][cdn]
		if(frm.doc.customer) {
			set_board_rate_read_only(frm, cdt, cdn);
		}
		if(frm.doc.delivery_date){
			frappe.model.set_value(child.doctype, child.name, 'delivery_date', frm.doc.delivery_date);
		}
		frm.refresh_field('items');
		// set_totals(frm);
		set_net_weight_and_amount(frm);
	},
	items_remove: function(frm, cdt, cdn) {
		// set_totals(frm);
		set_net_weight_and_amount(frm);
		fetch_and_add_stone_details(frm);
	}
});

let set_item_details = function(frm, child) {
	//function to get item get_item_details
	if(child.item_type){
		frappe.call({
				method : 'aumms.aumms.utils.get_board_rate',
				args: {
					item_type: child.item_type,
					date: frm.doc.transaction_date,
					stock_uom: child.stock_uom,
					purity: child.purity
				},
				callback : function(r) {
					if (r.message) {
						frappe.model.set_value(child.doctype, child.name, 'board_rate', r.message)
						frappe.model.set_value(child.doctype, child.name, 'amount_with_out_making_charge', (child.gold_weight * r.message))
						frappe.model.set_value(child.doctype, child.name, 'net_amount_with_out_making_charge', (child.amount_with_out_making_charge + child.stone_charge))
						frappe.model.set_value(child.doctype, child.name, 'rate', (child.net_amount_with_out_making_charge + child.making_charge)/child.gold_weight)
						frm.refresh_field('items');
					}
				}
		})
	}
}

let set_board_rate_read_only = function (frm, cdt, cdn) {
	//method for setting the customer type
	let child = locals[cdt][cdn]
		frappe.call({
				method : 'aumms.aumms.doc_events.sales_order.set_customer_type',
				args : {
					customer: frm.doc.customer
				},
				callback : function(r) {
					if (r.message) {
						child.customer_type = r.message
						frm.refresh_field('items');
					}
				}
		})
}

let set_filters = function(frm){
	frm.set_query('item_code', 'items', () => {
		return {
			filters: {
				disabled: 0,
				is_stone_item: 0,
				is_sales_item: 1
			}
		}
	});
	frm.set_query('stock_uom', 'items', () => {
		return {
			filters: {
				is_purity_uom: 1,
				enabled: 1
			}
		}
	});
	frm.set_query('item_code', 'old_jewellery_items', () => {
		return {
			filters: {
				disabled: 0,
				item_group: 'AuMMS Old Gold',
				is_purchase_item: 1
			}
		}
	});
}


let hide_stone_details_add_row = function(frm){
	//Stone rows come from the item, they are never keyed in by hand
	let grid = frm.get_field('stone_details').grid;
	grid.cannot_add_rows = true;
	grid.refresh();
}

let set_default_taxes_template = function(frm){
	//Only fill in a template that has not been chosen yet, never replace one
	if(!frm.is_new() || frm.doc.sales_taxes_and_charges_template || !frm.doc.company){
		return;
	}
	frappe.db.get_value('Sales Taxes and Charges Template', {
		company: frm.doc.company,
		is_default: 1,
		disabled: 0
	}, 'name').then(r => {
		if(r.message && r.message.name){
			frm.set_value('sales_taxes_and_charges_template', r.message.name);
		}
	});
}

let set_net_weight_and_amount = function(frm) {
	let total_old_gold_weight = 0;
	let total_gold_weight = 0;
	let total_old_gold_amount = 0;
	let total_gold_amount = 0; 
	let balance_amount = 0;

	if (frm.doc.items) {
		frm.doc.items.forEach((child) => {
			if (child.gold_weight) {
				total_gold_weight += child.gold_weight;
			}
			if (typeof child.amount === 'number' && !isNaN(child.amount)) { // Check if amount is a valid number
				total_gold_amount += child.amount; // Calculate total_gold_amount
			}
		});
	}

	if (frm.doc.transaction_type !== 'Sales' && frm.doc.old_jewellery_items) {
		frm.doc.old_jewellery_items.forEach((child) => {
			if (child.weight) {
				total_old_gold_weight += child.weight;
			}
			if (typeof child.amount === 'number' && !isNaN(child.amount)) { // Check if amount is a valid number
				total_old_gold_amount += child.amount;
			}
		});
	}

	balance_amount = total_gold_amount - total_old_gold_amount;

	// Set values in the form
	frm.set_value('total_gold_weight', total_gold_weight);
	frm.set_value('total_gold_amount', total_gold_amount);
	frm.set_value('total_old_gold_weight', total_old_gold_weight);
	frm.set_value('total_old_gold_amount', total_old_gold_amount);
	frm.set_value('balance_amount', balance_amount);
	
	frm.refresh_fields();
}


let set_missing_delivery_dates = function(frm){
	if(frm.doc.items){
		frm.doc.items.forEach((child) => {
			if(!child.delivery_date){
				child.delivery_date = frm.doc.delivery_date;
			}
		});
	}
	frm.refresh_fields('items');
}

let create_custom_buttons = function(frm){
	let outstanding_amount = flt(frm.doc.outstanding_amount);
	if(Math.abs(outstanding_amount) > 0.005){
		//A positive outstanding is received from the customer, a negative one is paid back
		//Receive Payment takes several Modes of Payment at once, Pay Customer (refund) takes one
		let label = outstanding_amount > 0 ? __('Receive Payment') : __('Pay Customer');
		frm.add_custom_button(label, () => {
			if (outstanding_amount > 0) {
				make_multiple_payment(frm);
			} else {
				make_payment(frm);
			}
		}, 'Create');
	}
	if (frm.doc.sales_order && !frm.doc.sales_invoice) {
		frm.add_custom_button('Invoice', () => {
				// Create Sales Invoice
				frappe.call('aumms.aumms.doctype.jewellery_invoice.jewellery_invoice.create_sales_invoice', {
						source_name: frm.doc.sales_order,
						jewellery_invoice: frm.doc.name,
						sales_taxes_and_charges_template : frm.doc.sales_taxes_and_charges_template,
						keep_metal_ledger : 1
				}).then(r => {
						frm.reload_doc();
				});
		}, 'Create');
	}

	if(frm.doc.sales_invoice && !frm.doc.delivery_note && !frm.doc.delivered){
		frm.add_custom_button('Delivery Note', () => {
			//Delivery Note creation method
			frappe.call('aumms.aumms.doctype.jewellery_invoice.jewellery_invoice.create_delivery_note', {
				source_name: frm.doc.sales_invoice,
				jewellery_invoice: frm.doc.name
			}).then(r => {
				frm.reload_doc();
			});;
		}, 'Create');
	}
	if(frm.doc.sales_order && !frm.doc.sales_invoice && !frm.doc.delivery_note){
		frm.add_custom_button('Invoice and Delivery', () => {
			//Invoice and Deliver
			frappe.call('aumms.aumms.doctype.jewellery_invoice.jewellery_invoice.create_sales_invoice', {
				source_name: frm.doc.sales_order,
				jewellery_invoice: frm.doc.name,
				sales_taxes_and_charges_template : frm.doc.sales_taxes_and_charges_template,
				update_stock: 1,
				keep_metal_ledger :1
			}).then(r => {
				frm.reload_doc();
			});;
		}, 'Create');
	}

	if(frm.doc.sales_order && !frm.doc.sales_invoice){
		frm.add_custom_button('Get Customer Advances', () => {
			//To get customer advances
			get_customer_advances(frm);
		});
	}
}

let make_payment = function(frm){
	let outstanding_amount = flt(frm.doc.outstanding_amount);
	let due = Math.abs(outstanding_amount);
	let direction = outstanding_amount > 0
		? __('Receivable from customer: {0}', [format_currency(due, frm.doc.currency)])
		: __('Refund due to customer: {0}', [format_currency(due, frm.doc.currency)]);
	let d = new frappe.ui.Dialog({
		title: outstanding_amount > 0 ? __('Receive Payment') : __('Pay Customer'),
		fields: [
			{
				fieldname: 'direction',
				fieldtype: 'HTML',
				options: `<p class="text-muted">${direction}</p>`
			},
			{
					label: 'Mode of Payment',
					fieldname: 'mode_of_payment',
					fieldtype: 'Link',
					options: 'Mode of Payment',
					reqd: 1,
					onchange: function() {
						//Ask for a reference by the type of the mode, not by its name
						let mode_of_payment = d.get_value('mode_of_payment');
						if (!mode_of_payment) {
							d.set_value('mode_of_payment_type', '');
							return;
						}
						frappe.db.get_value('Mode of Payment', mode_of_payment, 'type').then(r => {
							d.set_value('mode_of_payment_type', (r.message && r.message.type) || '');
						});
					}
			},
			{
					fieldname: 'mode_of_payment_type',
					fieldtype: 'Data',
					hidden: 1
			},
			{
					label:"Cheque/Reference No",
					fieldname: 'reference_no',
					fieldtype: 'Data',
					mandatory_depends_on: 'eval:doc.mode_of_payment_type && doc.mode_of_payment_type!==\'Cash\'',
					depends_on: 'eval:doc.mode_of_payment_type && doc.mode_of_payment_type!==\'Cash\''
			},
			{
					label:"Cheque/Reference Date",
					fieldname: 'reference_date',
					fieldtype: 'Date',
					mandatory_depends_on: 'eval:doc.mode_of_payment_type && doc.mode_of_payment_type!==\'Cash\'',
					depends_on: 'eval:doc.mode_of_payment_type && doc.mode_of_payment_type!==\'Cash\''
			},
			{
				label: 'Posting Date',
				fieldname: 'posting_date',
				fieldtype: 'Date'
			},
			{
				label: 'Payment Amount',
				fieldname: 'amount',
				fieldtype: 'Currency',
				default: due,
				reqd: 1,
				onchange: function(){
					d.set_value('balance', due - flt(d.get_value('amount')));
				}
			},
			{
				label: 'Balance Amount',
				fieldname: 'balance',
				fieldtype: 'Currency',
				default: 0,
				read_only: 1
			}
		],
		primary_action_label: 'Submit',
		primary_action(values) {//Create Payment Entry
			let amount = flt(values.amount);
			if (!amount || amount <= 0) {
				frappe.msgprint(__('Enter a payment amount.'));
				return;
			}
			if (amount > due + 0.005) {
				frappe.msgprint(__('Amount of payment cannot exceed {0}', [format_currency(due, frm.doc.currency)]));
				return;
			}
			frappe.call({
				method: 'aumms.aumms.doctype.jewellery_invoice.jewellery_invoice.create_payment_entry',
				args: {
					'mode_of_payment':values.mode_of_payment,
					'amount': amount,
					'docname': frm.doc.name,
					'reference_no': values.reference_no,
					'reference_date': values.reference_date,
					'posting_date': values.posting_date
				},
				btn: $('.primary-action'),
				freeze: true,
				callback: function(r) {
					//Keep the dialog open when the server rejected the amount
					if (r.message){
						d.hide();
						frm.reload_doc()
					}
				}
			})
		}
	});
	d.show();
}

let make_multiple_payment = function(frm){
	//Read the balance from the server, a payment made after the form loaded is not in frm.doc yet
	frappe.db.get_value('Jewellery Invoice', frm.doc.name, ['rounded_total', 'grand_total', 'outstanding_amount']).then((r) => {
		let fresh = r.message || {};
		let outstanding_amount = flt(fresh.outstanding_amount);
		if (outstanding_amount !== flt(frm.doc.outstanding_amount)) {
			frm.reload_doc();
		}
		if (outstanding_amount <= 0.005) {
			frappe.msgprint(__('Nothing is left to pay on this bill.'));
			return;
		}
		frappe.call({
			method: 'aumms.aumms.doctype.jewellery_invoice.jewellery_invoice.get_payment_modes',
			args: { jewellery_invoice: frm.doc.name }
		}).then((res) => {
			multiple_payment_dialog(frm, flt(fresh.rounded_total || fresh.grand_total), outstanding_amount, res.message || []);
		});
	});
}

let multiple_payment_dialog = function(frm, grand_total, outstanding_amount, modes){
	//One card per Mode of Payment, the "+ <mode>" buttons add a card, Submit makes one Payment Entry per card
	let info = {};
	modes.forEach((mode) => info[mode.name] = mode);
	let is_cash = (mode) => !info[mode].is_bank;
	let skip_reference = (mode) => !!info[mode].skip_reference;
	let currency = frm.doc.currency;
	let row_id = 0;
	let rows = {}, buttons = {}, added = new Set();

	let d = new frappe.ui.Dialog({
		title: __('Receive Payment'),
		size: 'large',
		fields: [
			{
				label: __('Posting Date'),
				fieldname: 'posting_date',
				fieldtype: 'Date',
				default: frappe.datetime.get_today(),
				reqd: 1
			},
			{
				fieldname: 'column_break',
				fieldtype: 'Column Break'
			},
			{
				label: __('Customer'),
				fieldname: 'customer',
				fieldtype: 'Data',
				default: frm.doc.customer_name || frm.doc.customer,
				read_only: 1
			},
			{
				fieldname: 'section_break',
				fieldtype: 'Section Break'
			},
			{
				fieldname: 'payments_html',
				fieldtype: 'HTML'
			}
		],
		primary_action_label: __('Submit Payment'),
		primary_action(values) {
			let payments = [];
			let total = 0;
			for (let row of Object.values(rows)) {
				let mode = row.mode;
				let amount = flt(row.controls.amount.get_value());
				let reference_no = row.controls.reference_no.get_value();
				let reference_date = row.controls.reference_date.get_value();
				if (amount <= 0) {
					frappe.msgprint(__('Amount must be greater than 0 for {0}', [mode]));
					return;
				}
				if (!is_cash(mode) && !skip_reference(mode) && (!reference_no || !reference_date)) {
					frappe.msgprint(__('Reference No and Date are required for {0}', [mode]));
					return;
				}
				total += amount;
				payments.push({
					mode_of_payment: mode,
					amount: amount,
					is_bank: info[mode].is_bank ? 1 : 0,
					reference_no: is_cash(mode) ? '' : reference_no,
					reference_date: is_cash(mode) ? '' : (reference_date || values.posting_date)
				});
			}
			if (!payments.length) {
				frappe.msgprint(__('Add at least one Mode of Payment.'));
				return;
			}
			if (total > outstanding_amount + 0.005) {
				frappe.msgprint(__('Total payment cannot exceed the Balance to Pay ({0})', [format_currency(outstanding_amount, currency)]));
				return;
			}
			d.disable_primary_action();
			frappe.call({
				method: 'aumms.aumms.doctype.jewellery_invoice.jewellery_invoice.create_multiple_payment_entries',
				args: {
					jewellery_invoice: frm.doc.name,
					payments: JSON.stringify(payments),
					posting_date: values.posting_date
				},
				freeze: true,
				freeze_message: __('Recording payments...')
			}).then((r) => {
				d.hide();
				frappe.msgprint({
					title: __('Payment Recorded'),
					indicator: 'green',
					message: __('Payment Entries created: {0}', [(r.message || []).join(', ')])
				});
				frm.reload_doc();
			}).catch(() => d.enable_primary_action());
		}
	});

	//Layout: totals on top, scrolling payment cards, mode buttons at the bottom
	let $body = d.fields_dict.payments_html.$wrapper;
	$body.html(`
		<div class="payment-head" style="display:grid;grid-template-columns:1fr 1fr;gap:15px;padding-bottom:10px;border-bottom:1px solid var(--border-color);margin-bottom:10px;"></div>
		<div class="payment-scroll" style="max-height:320px;overflow-y:auto;padding:2px 2px 4px;"><div class="payment-rows"></div></div>
		<div style="padding-top:10px;border-top:1px solid var(--border-color);margin-top:10px;">
			<div class="text-muted small" style="margin-bottom:6px;">${__('Add a payment mode')}</div>
			<div class="payment-mode-buttons" style="display:flex;flex-wrap:wrap;gap:6px;"></div>
		</div>`);
	let $head = $body.find('.payment-head');
	let $scroll = $body.find('.payment-scroll');
	let $rows = $body.find('.payment-rows');
	let $buttons = $body.find('.payment-mode-buttons');

	let grand_total_control = frappe.ui.form.make_control({
		parent: $head,
		df: { fieldname: 'grand_total', fieldtype: 'Currency', label: __('Grand Total'), read_only: 1 },
		render_input: true
	});
	grand_total_control.set_value(grand_total);
	let balance_control = frappe.ui.form.make_control({
		parent: $head,
		df: { fieldname: 'balance_to_pay', fieldtype: 'Currency', label: __('Balance to Pay'), read_only: 1 },
		render_input: true
	});
	balance_control.set_value(outstanding_amount);
	if (outstanding_amount < grand_total - 0.005) {
		$head.append(`<div style="grid-column:1/-1;font-size:12px;color:var(--text-muted);">
			${__('Already settled on this bill (old gold or earlier payments): {0}', [format_currency(grand_total - outstanding_amount, currency)])}</div>`);
	}

	modes.forEach((mode) => {
		let $button = $(`<button type="button" class="btn btn-default btn-sm payment-mode" data-mode="${frappe.utils.escape_html(mode.name)}">+ ${frappe.utils.escape_html(mode.name)}</button>`);
		$buttons.append($button);
		buttons[mode.name] = $button;
	});
	let set_button_disabled = (mode, disabled) => {
		if (buttons[mode]) {
			buttons[mode].prop('disabled', disabled).css({ opacity: disabled ? 0.4 : 1 });
		}
	};
	let get_paid = () => Object.values(rows).reduce((total, row) => total + flt(row.controls.amount.get_value()), 0);
	let refresh_balance = () => {
		let balance = flt(outstanding_amount - get_paid(), 2);
		balance_control.set_value(balance);
		modes.forEach((mode) => {
			if (!added.has(mode.name)) {
				set_button_disabled(mode.name, balance <= 0);
			}
		});
	};
	$buttons.on('click', '.payment-mode', function() {
		if ($(this).prop('disabled')) return;
		add_payment_row($(this).data('mode'), Math.max(outstanding_amount - get_paid(), 0));
	});

	let add_payment_row = (mode, amount_to_fill) => {
		let id = ++row_id;
		let $card = $(`<div style="border:1px solid var(--border-color);border-radius:var(--border-radius);padding:10px 12px;margin-bottom:8px;position:relative;">
			<button type="button" class="payment-remove" title="${__('Remove')}" style="position:absolute;top:8px;right:8px;background:#e24c4c22;color:#e24c4c;border:none;border-radius:var(--border-radius);width:22px;height:22px;line-height:1;cursor:pointer;">✕</button>
			<div class="payment-fields" style="display:grid;grid-template-columns:1fr 1fr;gap:10px;padding-right:26px;"></div></div>`);
		$rows.append($card);
		let $fields = $card.find('.payment-fields');
		let make = (df) => frappe.ui.form.make_control({ parent: $fields, df: df, render_input: true });

		let mode_control = make({ fieldname: 'mode_of_payment', fieldtype: 'Data', label: __('Mode of Payment'), read_only: 1 });
		mode_control.set_value(mode);
		let amount = make({
			fieldname: 'amount',
			fieldtype: 'Currency',
			label: __('Amount'),
			reqd: 1,
			onchange: () => {
				let others = Object.entries(rows)
					.filter(([key]) => Number(key) !== id)
					.reduce((total, [, row]) => total + flt(row.controls.amount.get_value()), 0);
				if (others + flt(amount.get_value()) > outstanding_amount + 0.005) {
					frappe.show_alert({
						message: __('Total payment cannot exceed the Balance to Pay ({0})', [format_currency(outstanding_amount, currency)]),
						indicator: 'red'
					});
					amount.set_value(Math.max(outstanding_amount - others, 0));
				}
				refresh_balance();
			}
		});
		let reference_no = make({
			fieldname: 'reference_no',
			fieldtype: 'Data',
			label: skip_reference(mode) ? __('Reference No (optional)') : __('Reference No')
		});
		let reference_date = make({ fieldname: 'reference_date', fieldtype: 'Date', label: __('Reference Date') });
		reference_date.set_value(frappe.datetime.get_today());
		[reference_no, reference_date].forEach((control) => {
			control.df.hidden = is_cash(mode);
			control.df.reqd = !is_cash(mode) && !skip_reference(mode);
			control.refresh();
		});

		rows[id] = { mode: mode, controls: { amount, reference_no, reference_date } };
		added.add(mode);
		set_button_disabled(mode, true);
		$card.find('.payment-remove').on('click', () => {
			$card.remove();
			delete rows[id];
			added.delete(mode);
			set_button_disabled(mode, false);
			refresh_balance();
		});
		amount.set_value(amount_to_fill);
		refresh_balance();
		setTimeout(() => {
			$scroll.animate({ scrollTop: $scroll.prop('scrollHeight') }, 200, () => amount.$input && amount.$input.trigger('focus'));
		}, 50);
	};

	d.show();
	//The first Cash type mode is filled with the full balance to start with, as it is the most common
	let cash_mode = modes.find((mode) => mode.type === 'Cash');
	if (cash_mode) {
		add_payment_row(cash_mode.name, outstanding_amount);
	}
}

let remove_previous_links = function(frm){
	if(frm.is_new()){
		frm.set_value('sales_order', );
		frm.set_value('sales_invoice', );
		frm.set_value('delivery_note', );
		frm.set_value('purchase_receipt', );
		frm.set_value('purchase_invoice', );
		// an amended copy starts over, nothing of it is delivered or paid yet
		frm.set_value('delivered', 0);
		frm.set_value('paid_amount', 0);
		frm.set_value('outstanding_amount', 0);
		frm.set_value('status', 'Estimate');
		frm.refresh_fields();
	}
}

let get_customer_advances= function(frm){
	// the advances are one set of payments held against a single purity, so they are fetched
	// once, not once per item, which cleared the table and saved the form again for each item
	let child = (frm.doc.items || []).find((item) => item.item_type);
	if (!child) return;
	{
		frappe.call('aumms.aumms.utils.get_advances_payments_against_so_in_gold', {
			sales_order: frm.doc.sales_order,
			item_type: child.item_type,
			purity: child.purity,
			stock_uom: child.stock_uom
		}).then(r => {
			if(r.message){
				frm.clear_table('customer_advances');
				let total_advance_received = 0;
				let total_qty_obtained = 0;
				let purity = '';
				let uom = '';
				r.message.forEach((advance) => {
					frm.add_child('customer_advances', {
						'reference': advance.payment_entry,
						'posting_date': advance.posting_date,
						'item_type': advance.item_type,
						'purity': advance.purity,
						'amount': advance.amount,
						'board_rate': advance.board_rate,
						'stock_uom': advance.stock_uom,
						'qty_obtained': advance.qty_obtained
					});
					purity = advance.purity;
					uom = advance.stock_uom;
					total_advance_received = total_advance_received + (advance.amount);
					total_qty_obtained = total_qty_obtained + (advance.qty_obtained);
				});
				frm.set_value('total_advance_received', total_advance_received);
				frm.set_value('total_qty_obtained', total_qty_obtained);
				frm.set_value('uom', uom);
				frm.set_value('purity', purity);
				frm.save_or_update();
			}
		});
	}
}



// code to fetch the Item details

frappe.ui.form.on('Jewellery Invoice Item', {
	item_code: function(frm, cdt, cdn) {
		let d = locals[cdt][cdn];

		if (d.item_code) {
			
			if (frm.doc.delivery_date) {
				frappe.model.set_value(d.doctype, d.name, 'delivery_date', frm.doc.delivery_date);
			}

			// Step 1: Fetch making_charge
			fetch_and_set_making_charge(frm, d);

			// Step 2: Fetch item details for purity items
			if (d.is_purity_item) {
				frappe.call({
					method: 'aumms.aumms.doc_events.sales_order.get_item_details',
					args: {
						'item_code': d.item_code,
						'item_type': d.item_type,
						'date': frm.doc.transaction_date,
						'purity': d.purity,
						'stock_uom': d.stock_uom
					},
					callback: function(r) {
						if (r.message) {
							frappe.model.set_value(d.doctype, d.name, 'gold_weight', r.message['gold_weight']);
							frappe.model.set_value(d.doctype, d.name, 'stone_weight', r.message['stone_weight']);
							frappe.model.set_value(d.doctype, d.name, 'net_weight', r.message['net_weight']);
							frappe.model.set_value(d.doctype, d.name, 'stone_charge', r.message['stone_charge']);
							frappe.model.set_value(d.doctype, d.name, 'making_charge_percentage', r.message['making_charge_percentage']);
							frappe.model.set_value(d.doctype, d.name, 'board_rate', r.message['board_rate']);
							frappe.model.set_value(d.doctype, d.name, 'making_charge_based_on', r.message['making_charge_based_on']);

							// Calculate amount without making charge
							let amount_without_making_charge = r.message['gold_weight'] * r.message['board_rate'];
							frappe.model.set_value(d.doctype, d.name, 'amount_with_out_making_charge', amount_without_making_charge);

							// Calculate net amount without making charge
							let net_amount_without_making_charge = amount_without_making_charge + r.message['stone_charge'];
							frappe.model.set_value(d.doctype, d.name, 'net_amount_with_out_making_charge', net_amount_without_making_charge);

							// Set rate using the making_charge already fetched earlier
							let making_charge = d.making_charge || 0;
							let total_rate = (net_amount_without_making_charge + making_charge) / r.message['gold_weight'];
							frappe.model.set_value(d.doctype, d.name, 'rate', total_rate);

							frm.refresh_field('items');
						}
					}
				});
			}

			// Step 3: Fetch board_rate
			if (d.purity && d.stock_uom) {
				frappe.call({
					method: 'aumms.aumms.utils.get_board_rate',
					args: {
						'item_type': d.item_type,
						'date': frm.doc.transaction_date,
						'purity': d.purity,
						'stock_uom': d.stock_uom
					},
					callback: function(r) {
						if (r.message) {
							let board_rate = r.message;
							frappe.model.set_value(d.doctype, d.name, 'board_rate', board_rate);
							frm.refresh_field('items');
						}
					}
				});
			}
		}
	}
});

// // discount

frappe.ui.form.on('Stone Details - 2', {
	discount: function(frm, cdt, cdn) {
			calculate_discount_and_total(frm, cdt, cdn);
	},
	stone_weight: function(frm, cdt, cdn) {
		calculate_discount_and_total(frm, cdt, cdn);
	}

});

function calculate_discount_and_total(frm, cdt, cdn) {
	let row = locals[cdt][cdn];
	let final_amount;
	
	if (row.discount && flt(row.discount) !== 0) {
			final_amount = flt(row.stone_charge) * (1 - flt(row.discount) / 100);
	} else {
			final_amount = flt(row.stone_charge);
	}

	// Update the row's final amount
	frappe.model.set_value(cdt, cdn, 'custom_discount_final', final_amount);

	// Calculate total by checking each row
	let total = frm.doc.stone_details.reduce((sum, r) => {
			if (r.discount && flt(r.discount) !== 0) {
					return sum + flt(r.stone_charge) * (1 - flt(r.discount) / 100);
			} else {
					return sum + flt(r.stone_charge);
			}
	}, 0);

	frm.set_value('custom_discount_final', total);
	frm.refresh_fields(['stone_details', 'custom_discount_final']);
}




// code to set Grand Total 

frappe.ui.form.on('Jewellery Invoice', {
	items: {
		board_rate: calculate_total,
		gold_weight: calculate_total,
		making_charge: calculate_total,
		items_add: calculate_total,
		items_remove: calculate_total
	},
	custom_discount_final: function(frm) {
			calculate_total(frm);
	},
	discount_amount: function(frm) {
		calculate_total(frm);
	},
	custom_total_taxes_and_charges: function(frm) {
		calculate_total(frm);
	},
	disable_rounded_total: function(frm) {
		calculate_total(frm);
	},
	total_gold_amount: function(frm) {
		calculate_total(frm);
	}
});

function calculate_total(frm) {
	//Mirrors set_total_amount on the server. item.amount already carries the board rate,
	//the stone charge and the making charge, so it is the one figure to total.
	let total_amount = 0;
	let total_making_charge = 0;

	(frm.doc.items || []).forEach(function(item) {
			total_amount += flt(item.amount);
			total_making_charge += flt(item.making_charge);
	});

	let net_total = total_amount - flt(frm.doc.discount_amount);
	let grand_total = net_total + flt(frm.doc.custom_total_taxes_and_charges);

	frm.set_value('total_making_charge', total_making_charge);
	frm.set_value('grand_total', grand_total);
	if (frm.doc.disable_rounded_total) {
		frm.set_value('rounded_total', grand_total);
		frm.set_value('rounding_adjustment', 0);
	} else {
		let rounded_total = Math.round(grand_total);
		frm.set_value('rounded_total', rounded_total);
		//Only the difference made by rounding belongs here
		frm.set_value('rounding_adjustment', flt(rounded_total - grand_total, precision('rounding_adjustment')));
	}
}

//  code for stone details and discount
frappe.ui.form.on('Jewellery Invoice Item', {
	item_code: function(frm, cdt, cdn) {
			let row = locals[cdt][cdn];
			if (!row.item_code) return;
			
			fetch_and_add_stone_details(frm, row);
	}
});

// Fetch stone details from AuMMS Item
function fetch_and_add_stone_details(frm, row) {
	// the table lists the stones of the items now on the invoice, so it is built again from
	// them rather than added to, which left the stones of changed or removed items behind
	let item_codes = [...new Set((frm.doc.items || []).map((item) => item.item_code).filter(Boolean))];
	Promise.all(item_codes.map((item_code) => frappe.db.get_doc("AuMMS Item", item_code))).then((items) => {
			frm.clear_table('stone_details');
			items.forEach((item) => {
					add_stone_details_to_table(frm, item.name, item.stone_details || []);
			});
			frm.refresh_field('stone_details');

			if (frm.doc.customer) {
					apply_pricing_rules(frm);
			}
	});
}

// Add stone details to child table
function add_stone_details_to_table(frm, item_code, stone_details) {
	stone_details.forEach(function(row) {
			let child = frm.add_child('stone_details');
			child.item_code = item_code;
			child.item_name = row.item_name;
			child.stone_type = row.stone_type;
			child.stone_weight = row.stone_weight;
			child.stone_charge = row.stone_charge;
	});

	frm.refresh_field('stone_details');
}

// Apply pricing rules based on customer

function apply_pricing_rules(frm) {
	frappe.call({
			method: "aumms.aumms.doctype.jewellery_invoice.jewellery_invoice.get_pricing_rule_and_items",
			args: {
					customer: frm.doc.customer
			},
			callback: function(r) {
					let discount_percentage = 0;
					let rule_items = [];

					if (r.message) {
							discount_percentage = r.message.discount_percentage || 0;
							rule_items = r.message.rule_items || [];
					}

					update_stone_discounts(frm, discount_percentage, rule_items);
			}
	});
}

// Update discounts 
function update_stone_discounts(frm, discount_percentage, rule_items) {
	frm.doc.stone_details.forEach(function(stone) {

			let matched_item = rule_items.find(function(item) {
					return item.item_code === stone.item_name;
			});
			
			// Apply discount if matched; otherwise, set discount to 0
			frappe.model.set_value(
					stone.doctype, 
					stone.name, 
					'discount', 
					matched_item ? discount_percentage : 0
			);
	});

	frm.refresh_field('stone_details');
}

//  fetch making charge
frappe.ui.form.on('Jewellery Invoice Item', {
	item_code: function(frm, cdt, cdn) {
			let row = locals[cdt][cdn];
			if (!row.item_code) {
					frappe.msgprint('Please select an Item Code');
					return;
			}
			
			fetch_and_set_making_charge(frm, row);
	}
});

function fetch_and_set_making_charge(frm, row) {
	frappe.call({
			method: "aumms.aumms.doctype.jewellery_invoice.jewellery_invoice.get_making_charge",
			args: {
					item_code: row.item_code
			},
			callback: function(r) {
					if (!r.message) {
							return;
					}

					update_making_charge(frm, row, r.message);
			},
	});
}

// Update the making charge in the row
function update_making_charge(frm, row, making_charge) {
	//Keep the fetched amount, it is what a Fixed making charge is read from
	frappe.model.set_value(row.doctype, row.name, 'is_fixed_making_charge', making_charge);
	set_making_charge(row);
	frm.refresh_field('items');
}

// Set the making charge of a row from whichever basis the item uses
function set_making_charge(row) {
	//A Fixed making charge is an amount on the item, a Percentage one is worked out per row.
	//Applying the percentage formula to a Fixed item multiplies by a zero percentage and
	//silently wipes the charge, which then goes missing from the totals.
	let making_charge = row.making_charge_based_on === 'Fixed'
		? flt(row.is_fixed_making_charge)
		: flt(row.amount_with_out_making_charge) * flt(row.making_charge_percentage) * 0.01;
	frappe.model.set_value(row.doctype, row.name, 'making_charge', making_charge);
}

// code for discounted amount
frappe.ui.form.on("Stone Details - 2", {
	stone_charge: function(frm, cdt, cdn) {
		calculate_discounted_stone_charge_and_print(frm);
	},
	stone_details_add: function(frm) {
		calculate_discounted_stone_charge_and_print(frm);
	},
	custom_discount_final: function(frm) {
		calculate_discounted_stone_charge_and_print(frm);
	}
});

function calculate_discounted_stone_charge_and_print(frm) {
	let total_stone_charge = 0;

	if (frm.doc.stone_details && frm.doc.stone_details.length) {
		frm.doc.stone_details.forEach(row => {
			let stone_charge = row.stone_charge || 0;
			total_stone_charge += stone_charge ;
		});
	}
	let discount = total_stone_charge - frm.doc.custom_discount_final || 0;

	frm.set_value("discount_amount", discount);
}
