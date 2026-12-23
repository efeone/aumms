// Copyright (c) 2026, efeone and contributors
// For license information, please see license.txt

const BUYBACK_COLORS = { 'Draft': 'red', 'Credit Pending': 'orange', 'Used on Bill': 'green', 'Paid Out': 'green', 'Cancelled': 'grey' };

frappe.ui.form.on('Diamond Buyback', {
	refresh: function(frm) {
		if (!frm.is_new()) {
			frm.page.set_indicator(__(frm.doc.status), BUYBACK_COLORS[frm.doc.status] || 'grey');
		}
		frm.set_df_property('scan_tag', 'hidden', frm.doc.docstatus !== 0);
		frm.set_intro(frm.doc.docstatus === 0
			? __("Scan each piece the customer brings back. On save its bill and supplier are found, and a price suggested: the metal at the day's board rate less the deduction, plus a share of what was paid for the stones.")
			: '', 'blue');
		if (frm.doc.docstatus === 0) {
			frm.add_custom_button(__("Pick from Customer's Purchases"), () => pick_pieces(frm));
			return;
		}
		if (frm.doc.docstatus !== 1) {
			return;
		}
		if (frm.doc.status === 'Credit Pending') {
			frm.add_custom_button(__('Use on New Bill'), () => {
				frappe.new_doc('Jewellery Invoice', {
					customer: frm.doc.customer,
					transaction_type: 'Sales',
					diamond_buyback: frm.doc.name
				});
			}).addClass('btn-primary');
		}
		add_new_diamonds_buttons(frm);
		const in_stock = (frm.doc.items || []).filter(row => row.stock_status === 'In Buyback Stock');
		if (in_stock.length) {
			frm.add_custom_button(__('Return to Supplier'), () => return_to_supplier(frm, in_stock), __('Pieces'));
			frm.add_custom_button(__('Move Back to Showroom'), () => {
				frappe.confirm(__('Keep {0} piece(s) and put them back on sale?', [in_stock.length]), () => {
					frm.call({ method: 'move_to_showroom', doc: frm.doc, args: { rows: in_stock.map(row => row.name) }, freeze: true }).then(r => {
						frappe.show_alert({ message: __('Back on sale: {0}', [r.message]), indicator: 'green' });
						frm.reload_doc();
					});
				});
			}, __('Pieces'));
		}
	},
	customer: function(frm) {
		frm.set_value('items', (frm.doc.items || []).filter(row => row.tag));
	},
	scan_tag: function(frm) {
		if (frm.doc.scan_tag && frm.doc.customer) {
			frm.save();
		}
	}
});

/* For a piece whose tag is lost, the stone pieces this customer bought are listed and the
   ticked ones added. Saving fills in their bill, supplier and price. */
function pick_pieces(frm) {
	if (!frm.doc.customer) {
		frappe.msgprint(__('Pick the customer first.'));
		return;
	}
	frappe.call({ method: 'aumms.aumms.doctype.diamond_buyback.diamond_buyback.get_customer_pieces', args: { customer: frm.doc.customer } }).then(r => {
		const have = new Set((frm.doc.items || []).map(row => row.tag));
		const rows = (r.message || []).filter(row => !have.has(row.tag));
		if (!rows.length) {
			frappe.msgprint(__('{0} has no stone pieces bought here that can be bought back.', [frm.doc.customer_name || frm.doc.customer]));
			return;
		}
		const dialog = new frappe.ui.Dialog({
			title: __('Pieces bought by {0}', [frm.doc.customer_name || frm.doc.customer]),
			size: 'extra-large',
			fields: [
				{ fieldname: 'help', fieldtype: 'HTML', options: `<p class="text-muted small">${__('Tick the pieces the customer has brought back. Only pieces still sold and not on a buyback already are listed.')}</p>` },
				{
					fieldname: 'pieces', fieldtype: 'Table', cannot_add_rows: 1, cannot_delete_rows: 1, in_place_edit: 1, data: rows,
					fields: [
						{ fieldname: 'tag', label: __('Tag'), fieldtype: 'Data', read_only: 1, in_list_view: 1, columns: 3 },
						{ fieldname: 'invoice', label: __('Sold on Invoice'), fieldtype: 'Data', read_only: 1, in_list_view: 1, columns: 2 },
						{ fieldname: 'sold_on', label: __('Date'), fieldtype: 'Date', read_only: 1, in_list_view: 1, columns: 2 },
						{ fieldname: 'gold_weight', label: __('Metal Weight'), fieldtype: 'Float', read_only: 1, in_list_view: 1, columns: 1 },
						{ fieldname: 'stone_weight', label: __('Stone Weight'), fieldtype: 'Float', read_only: 1, in_list_view: 1, columns: 1 },
						{ fieldname: 'amount', label: __('Sold For'), fieldtype: 'Currency', read_only: 1, in_list_view: 1, columns: 1 }
					]
				}
			],
			primary_action_label: __('Add Pieces'),
			primary_action() {
				const picked = dialog.fields_dict.pieces.grid.get_selected_children();
				if (!picked.length) {
					frappe.msgprint(__('Tick at least one piece.'));
					return;
				}
				(frm.doc.items || []).filter(row => !row.tag).forEach(row => frappe.model.clear_doc(row.doctype, row.name));
				picked.forEach(piece => frm.add_child('items', { tag: piece.tag }));
				frm.refresh_field('items');
				dialog.hide();
				frm.save();
			}
		});
		dialog.show();
	});
}

function return_to_supplier(frm, in_stock) {
	const dialog = new frappe.ui.Dialog({
		title: __('Return to Supplier'),
		size: 'large',
		fields: [
			{ fieldname: 'posting_date', label: __('Date'), fieldtype: 'Date', reqd: 1, default: frappe.datetime.get_today() },
			{
				fieldname: 'settlement', label: __('Supplier Settles By'), fieldtype: 'Select', options: 'New Diamonds\nMoney', reqd: 1, default: 'New Diamonds',
				description: __('New Diamonds: the amount is kept as credit with the supplier until the new pieces come. Money: the supplier pays now.')
			},
			{ fieldname: 'column_break_mode', fieldtype: 'Column Break' },
			{
				fieldname: 'mode_of_payment', label: __('Received By'), fieldtype: 'Link', options: 'Mode of Payment',
				depends_on: "eval:doc.settlement=='Money'", mandatory_depends_on: "eval:doc.settlement=='Money'"
			},
			{ fieldname: 'section_break_rows', fieldtype: 'Section Break' },
			{ fieldname: 'help', fieldtype: 'HTML', options: `<p class="text-muted small">${__('Enter what each supplier agreed to pay. Leave a row at 0 to keep it out of this return.')}</p>` },
			{
				fieldname: 'rows', fieldtype: 'Table', cannot_add_rows: 1, cannot_delete_rows: 1, in_place_edit: 1,
				data: in_stock.map(row => ({
					name: row.name, tag: row.tag, supplier: row.supplier, paid: row.buyback_amount,
					expected: row.expected_supplier_amount, agreed: row.expected_supplier_amount
				})),
				fields: [
					{ fieldname: 'name', fieldtype: 'Data', hidden: 1 },
					{ fieldname: 'tag', label: __('Tag'), fieldtype: 'Data', read_only: 1, in_list_view: 1, columns: 3 },
					{ fieldname: 'supplier', label: __('Supplier'), fieldtype: 'Data', read_only: 1, in_list_view: 1, columns: 2 },
					{ fieldname: 'paid', label: __('Paid Customer'), fieldtype: 'Currency', read_only: 1, in_list_view: 1, columns: 1 },
					{ fieldname: 'expected', label: __('Expected'), fieldtype: 'Currency', read_only: 1, in_list_view: 1, columns: 2 },
					{ fieldname: 'agreed', label: __('Agreed'), fieldtype: 'Currency', in_list_view: 1, columns: 2 }
				]
			}
		],
		primary_action_label: __('Return and Credit Supplier'),
		primary_action(values) {
			const rows = (values.rows || []).filter(row => row.agreed > 0).map(row => ({ name: row.name, agreed: row.agreed }));
			if (!rows.length) {
				frappe.msgprint(__('Enter an agreed amount for at least one piece.'));
				return;
			}
			dialog.disable_primary_action();
			frm.call({
				method: 'return_to_supplier', doc: frm.doc, freeze: true, freeze_message: __('Returning to supplier...'),
				args: { rows: rows, settlement: values.settlement, posting_date: values.posting_date, mode_of_payment: values.mode_of_payment }
			}).then(r => {
				dialog.hide();
				frappe.show_alert({ message: __('Returned: {0}', [r.message.join(', ')]), indicator: 'green' }, 7);
				frm.reload_doc();
			}).catch(() => dialog.enable_primary_action());
		}
	});
	dialog.show();
}

function add_new_diamonds_buttons(frm) {
	const waiting = (frm.doc.items || []).filter(row => row.settlement_status === 'New Diamonds Pending');
	if (waiting.length) {
		frm.add_custom_button(__('Record New Diamonds'), () => {
			const suppliers = [...new Set(waiting.map(row => row.supplier))];
			const dialog = new frappe.ui.Dialog({
				title: __('New Diamonds from Supplier'),
				fields: [
					{
						fieldname: 'help', fieldtype: 'HTML',
						options: `<p class="text-muted small">${__('Enter the new pieces as a Jewellery Receipt from the supplier first, then pick it here. Waiting: {0}',
							[waiting.map(row => row.tag + ' (' + format_currency(row.agreed_supplier_amount) + ')').join(', ')])}</p>`
					},
					{
						fieldname: 'jewellery_receipt', label: __('Jewellery Receipt'), fieldtype: 'Link', options: 'Jewellery Receipt', reqd: 1,
						get_query: () => ({ filters: { docstatus: 1, supplier: ['in', suppliers] } })
					}
				],
				primary_action_label: __('Record'),
				primary_action(values) {
					frm.call({
						method: 'record_new_diamonds', doc: frm.doc, freeze: true,
						args: { jewellery_receipt: values.jewellery_receipt, rows: waiting.map(row => row.name) }
					}).then(r => {
						dialog.hide();
						frappe.msgprint({ title: __('New Diamonds Recorded'), message: r.message, indicator: 'green' });
						frm.reload_doc();
					});
				}
			});
			dialog.show();
		}, __('Pieces'));
	}
	if ((frm.doc.items || []).some(row => row.settlement_status === 'New Diamonds Received' && !row.credit_adjustment)) {
		frm.add_custom_button(__('Adjust Supplier Credit'), () => {
			frm.call({ method: 'adjust_supplier_credit', doc: frm.doc, freeze: true }).then(r => {
				frappe.msgprint(r.message);
				frm.reload_doc();
			});
		}, __('Pieces'));
	}
}
