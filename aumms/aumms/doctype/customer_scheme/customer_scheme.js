// Copyright (c) 2026, efeone and contributors
// For license information, please see license.txt

frappe.ui.form.on('Customer Scheme', {
	setup: function(frm) {
		frm.set_query('scheme_plan', () => {
			return { filters: { disabled: 0 } };
		});
	},
	refresh: function(frm) {
		set_status_indicator(frm);
		add_collect_instalment_button(frm);
	},
	scheme_plan: function(frm) {
		if (!frm.doc.scheme_plan) {
			return;
		}
		frappe.db.get_value('Scheme Plan', frm.doc.scheme_plan, 'min_instalment').then(r => {
			if (!frm.doc.monthly_amount && r.message) {
				frm.set_value('monthly_amount', r.message.min_instalment);
			}
		});
		reset_instalments(frm);
	},
	start_date: function(frm) {
		reset_instalments(frm);
	}
});

/* The instalments are laid out from the plan and the start date on save, so a change
   to either before anything is paid lays them out again. */
function reset_instalments(frm) {
	if ((frm.doc.instalments || []).some(row => row.status === 'Paid')) {
		return;
	}
	frm.clear_table('instalments');
	frm.refresh_field('instalments');
}

function set_status_indicator(frm) {
	if (frm.is_new()) {
		return;
	}
	const colors = { 'Active': 'blue', 'Overdue': 'red', 'Matured': 'green' };
	frm.page.set_indicator(__(frm.doc.status), colors[frm.doc.status] || 'grey');
}

/* An instalment is collected into a saved scheme that still has one to pay. */
function add_collect_instalment_button(frm) {
	if (frm.is_new() || frm.is_dirty() || !['Active', 'Overdue'].includes(frm.doc.status) || !frm.doc.next_due_date) {
		return;
	}
	frm.add_custom_button(__('Collect Instalment'), () => collect_instalment_dialog(frm)).addClass('btn-primary');
}

function collect_instalment_dialog(frm) {
	const dialog = new frappe.ui.Dialog({
		title: __('Collect Instalment'),
		fields: [
			{ fieldname: 'amount', label: __('Amount'), fieldtype: 'Currency', reqd: 1, default: frm.doc.next_due_amount },
			{ fieldname: 'mode_of_payment', label: __('Mode of Payment'), fieldtype: 'Link', options: 'Mode of Payment', reqd: 1,
				get_query: () => ({ filters: { enabled: 1 } }) },
			{ fieldname: 'posting_date', label: __('Date'), fieldtype: 'Date', reqd: 1, default: frappe.datetime.get_today() },
			{ fieldname: 'rate_info', fieldtype: 'HTML' }
		],
		primary_action_label: __('Collect'),
		primary_action: function(values) {
			dialog.disable_primary_action();
			frm.call({
				method: 'collect_instalment',
				doc: frm.doc,
				args: values,
				freeze: true,
				freeze_message: __('Recording the instalment...')
			}).then(r => {
				dialog.hide();
				const result = r.message;
				let message = __('Instalment {0} received on {1}.', [result.instalment, result.journal_entry]);
				if (result.metal_weight) {
					message += ' ' + __('{0} of metal saved at {1}.', [result.metal_weight, format_currency(result.board_rate)]);
				}
				frappe.show_alert({ message: message, indicator: 'green' }, 7);
				frm.reload_doc();
			}).catch(() => dialog.enable_primary_action());
		}
	});

	/* A weight scheme saves metal at the day's board rate, so the rate and the weight the
	   amount buys are shown before the instalment is collected. */
	if (frm.doc.scheme_type === 'Weight') {
		const show_rate = () => {
			frappe.call({
				method: 'aumms.aumms.doctype.customer_scheme.customer_scheme.get_scheme_board_rate',
				args: {
					item_type: frm.doc.metal_item_type,
					purity: frm.doc.metal_purity,
					posting_date: dialog.get_value('posting_date')
				}
			}).then(r => {
				const rate = flt(r.message), amount = flt(dialog.get_value('amount'));
				dialog.fields_dict.rate_info.$wrapper.html(rate
					? `<div class="text-muted small">${__('Board Rate')} (${frm.doc.metal_purity}): <b>${format_currency(rate)}</b>
						&middot; ${__('Metal saved')}: <b>${flt(amount / rate, 3)}</b></div>`
					: `<div class="text-danger small">${__('No Board Rate for {0} on this date.', [frm.doc.metal_purity])}</div>`);
			});
		};
		dialog.fields_dict.amount.df.onchange = show_rate;
		dialog.fields_dict.posting_date.df.onchange = show_rate;
		show_rate();
	}
	dialog.show();
}
