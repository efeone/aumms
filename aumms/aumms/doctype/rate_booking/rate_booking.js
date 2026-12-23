// Copyright (c) 2026, efeone and contributors
// For license information, please see license.txt

frappe.ui.form.on('Rate Booking', {
	refresh: function(frm) {
		set_status_indicator(frm);
		show_day_rate(frm);
		add_booking_buttons(frm);
	},
	item_type: function(frm) {
		show_day_rate(frm);
	},
	purity: function(frm) {
		show_day_rate(frm);
	},
	booking_date: function(frm) {
		show_day_rate(frm);
	}
});

function set_status_indicator(frm) {
	if (frm.is_new()) {
		return;
	}
	const colors = { 'Draft': 'red', 'Booked': 'blue', 'Billed': 'green', 'Expired': 'grey', 'Cancelled': 'grey' };
	frm.page.set_indicator(__(frm.doc.status), colors[frm.doc.status] || 'grey');
}

/* Before the advance is collected the rate follows the day's board rate, so it is shown
   to the counter while the booking is made. */
function show_day_rate(frm) {
	frm.set_intro('');
	if (frm.doc.status !== 'Draft' || !frm.doc.item_type || !frm.doc.purity || !frm.doc.booking_date) {
		return;
	}
	frappe.call({
		method: 'aumms.aumms.doctype.customer_scheme.customer_scheme.get_scheme_board_rate',
		args: { item_type: frm.doc.item_type, purity: frm.doc.purity, posting_date: frm.doc.booking_date }
	}).then(r => {
		frm.set_intro(r.message
			? __('Board rate of {0} {1} on this day: {2}. It is locked when the advance is collected.', [frm.doc.purity, frm.doc.item_type, format_currency(r.message)])
			: __('No board rate of {0} {1} on this day.', [frm.doc.purity, frm.doc.item_type]),
			r.message ? 'blue' : 'red');
	});
}

function add_booking_buttons(frm) {
	if (frm.is_new() || frm.is_dirty()) {
		return;
	}
	if (frm.doc.status === 'Draft') {
		frm.add_custom_button(__('Collect Advance'), () => {
			frappe.prompt([
				{ fieldname: 'mode_of_payment', label: __('Mode of Payment'), fieldtype: 'Link', options: 'Mode of Payment', reqd: 1 },
				{ fieldname: 'posting_date', label: __('Posting Date'), fieldtype: 'Date', default: frm.doc.booking_date, reqd: 1 }
			], values => {
				frm.call({ method: 'collect_advance', doc: frm.doc, args: values, freeze: true }).then(r => {
					frappe.show_alert({ message: __('Advance received in {0}. The rate is booked.', [r.message]), indicator: 'green' });
					frm.reload_doc();
				});
			}, __('Collect {0}', [format_currency(frm.doc.advance_amount)]), __('Collect'));
		}).addClass('btn-primary');
	}
	if (frm.doc.status === 'Booked') {
		frm.add_custom_button(__('Bill at Booked Rate'), () => {
			frappe.new_doc('Jewellery Invoice', {
				customer: frm.doc.customer,
				transaction_type: 'Sales',
				rate_booking: frm.doc.name
			});
		}).addClass('btn-primary');
	}
	if (['Draft', 'Booked', 'Expired'].includes(frm.doc.status)) {
		frm.add_custom_button(__('Cancel Booking'), () => {
			const note = frm.doc.advance_payment ? __(' The advance stays on the customer\'s account.') : '';
			frappe.confirm(__('Cancel Rate Booking {0}?', [frm.doc.name]) + note, () => {
				frm.call({ method: 'cancel_booking', doc: frm.doc, freeze: true }).then(() => frm.reload_doc());
			});
		});
	}
}
