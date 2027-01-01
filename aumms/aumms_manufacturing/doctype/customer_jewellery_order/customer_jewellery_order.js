frappe.ui.form.on("Customer Jewellery Order", {
  onload: function(frm){
    /* Remembered for rows added from here on. Saved rows are left untouched, or the
       form would go dirty on every reload; validate backfills those on the server. */
    frappe.db.get_single_value('AuMMS Settings', 'purity_uom').then(purity_uom => {
      frm.__purity_uom = purity_uom;
    });
  },
  refresh: function(frm){
    frm.set_query('stock_uom','order_items',() => {
      return {
        filters: {
          "is_purity_uom": 1
        }
      }
    })
  },
  purity : function(frm){
    frm.events.update_order_item_table(frm);
  },
  making_chargein_percentage : function(frm){
    frm.events.update_order_item_table(frm);
  },
  type : function(frm){
    frm.events.update_order_item_table(frm);
  },
  update_order_item_table: function update_order_item_table(frm){
    if(frm.doc.order_items){
      frm.doc.order_items.forEach(function(item){
        frappe.model.set_value(item.doctype, item.name, 'purity', frm.doc.purity);
        frappe.model.set_value(item.doctype, item.name, 'making_chargein_percentage', frm.doc.making_chargein_percentage);
        frappe.model.set_value(item.doctype, item.name, 'item_type', frm.doc.type);
        frappe.model.set_value(item.doctype, item.name, 'weight_uom', frm.__purity_uom);
      });
    }
    frm.refresh_fields();
  }
});

frappe.ui.form.on("Customer Jewellery Order Detail", {
  purity: function(frm, cdt, cdn){
    get_board_rate(frm, cdt, cdn)
  },
  item_type: function(frm, cdt, cdn){
    get_board_rate(frm, cdt, cdn)
  },
  stock_uom: function(frm, cdt, cdn){
    get_board_rate(frm, cdt, cdn)
  },
  qty: function (frm, cdt, cdn) {
    let d = locals[cdt][cdn];
    calculate_amount(frm, cdt, cdn);
    calculate_totals(frm, cdt, cdn);
  },
  board_rate: function (frm, cdt, cdn) {
    let d = locals[cdt][cdn];
    calculate_amount(frm, cdt, cdn);
  },
  weight: function (frm, cdt, cdn) {
    let d = locals[cdt][cdn];
    calculate_amount(frm, cdt, cdn);
    calculate_totals(frm);
  },
  making_chargein_percentage:function (frm, cdt, cdn){
    let d = locals[cdt][cdn];
    calculate_amount(frm, cdt, cdn);
    calculate_totals(frm);
  },
  order_items_remove: function (frm, cdt, cdn) {
    calculate_totals(frm)
  },
  order_items_add : function(frm, cdt, cdn){
    frm.events.update_order_item_table(frm);
    //The weight uom is the purity uom the business weighs its metal in
    if(frm.__purity_uom){
      frappe.model.set_value(cdt, cdn, 'weight_uom', frm.__purity_uom);
      //The stock uom is a purity uom too, so a new row starts from the same one
      //instead of the site's default stock uom, which is not a purity uom
      frappe.model.set_value(cdt, cdn, 'stock_uom', frm.__purity_uom);
    }
  },
  amount: function(frm, cdt, cdn){
    calculate_totals(frm);
  }
});

function get_board_rate(frm, cdt, cdn){
  var d=locals[cdt][cdn];
  if(d.item_type && d.purity && d.stock_uom){
    frappe.call({
      method: 'aumms.aumms.utils.get_board_rate',
      args: {
          'item_type': d.item_type,
          'date': frappe.datetime.get_today(),
          'purity': d.purity,
          'stock_uom': d.stock_uom
      },
      callback: function(r) {
        if (r.message) {
          let board_rate = r.message
          console.log(board_rate);
          frappe.model.set_value(cdt, cdn, 'board_rate', board_rate);
          frm.refresh_field('order_items');
        }
      }
    });
  }
}

function calculate_amount(frm, cdt, cdn){
  var child=locals[cdt][cdn];
  if(child.qty && child.weight && child.board_rate){
    frappe.model.set_value(cdt, cdn, 'amount_without_making_charge', child.qty * child.weight * child.board_rate);
  }
  else {
    frappe.model.set_value(cdt, cdn, 'amount_without_making_charge', 0);
  }
  // the making charge is a percentage of the metal value, and without one the amount is the metal value
  frappe.model.set_value(cdt, cdn, 'amount', flt(child.amount_without_making_charge) * (1 + flt(child.making_chargein_percentage) / 100));
  frm.refresh_field('order_item');
}

function calculate_totals(frm , cdt, cdn) {
  var total_weightage = 0;
  var total_amount = 0;
  var total_making_charge = 0
  frm.doc.order_items.forEach(function (d) {
    total_weightage += d.weight * d.qty;
    total_amount += d.amount;
    // the making charge of every line, not the percentage of the last one
    total_making_charge += flt(d.amount_without_making_charge) * flt(d.making_chargein_percentage) / 100;

  });
  frm.set_value("expected_total_weight", total_weightage);
  frm.set_value("expected_total_amount", total_amount);
  frm.set_value("expected_making_charge", total_making_charge);
};
