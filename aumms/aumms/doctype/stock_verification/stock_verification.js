// Copyright (c) 2027, efeone and contributors
// For license information, please see license.txt

frappe.ui.form.on('Stock Verification', {
	scan_barcode(frm) {
		let value = (frm.doc.scan_barcode || '').trim();
		if (!value) return;
		// the AuMMS QR code holds JSON with the item code, a plain barcode is the code itself
		let code = value;
		try {
			let data = JSON.parse(value);
			code = (data && data.item_code) || value;
		} catch (e) {}
		frm.add_child('scanned_items', { item_code: code });
		frm.refresh_field('scanned_items');
		frm.set_value('scan_barcode', '');
		frappe.show_alert({ message: __('Scanned {0}', [code]), indicator: 'green' }, 2);
	}
});
