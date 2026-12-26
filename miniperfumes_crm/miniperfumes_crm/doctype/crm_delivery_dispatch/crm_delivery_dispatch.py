from __future__ import annotations

import frappe
from frappe.model.document import Document


class CRMDeliveryDispatch(Document):
    def validate(self):
        items = self.get("items") or []
        if not items:
            frappe.throw("At least one item is required for a delivery dispatch.")
        for row in items:
            qty = float(row.get("qty") or 0)
            testers = float(row.get("tester_qty") or 0)
            rec_qty = float(row.get("received_qty") or 0)
            if qty <= 0:
                frappe.throw(f"Dispatched quantity must be > 0 for item '{row.get('item_code')}'.")
            if testers < 0 or testers > qty:
                frappe.throw(f"Included testers ({testers}) cannot exceed dispatched qty ({qty}).")
            if rec_qty < 0 or rec_qty > qty:
                frappe.throw(f"Received qty ({rec_qty}) cannot exceed dispatched qty ({qty}).")
