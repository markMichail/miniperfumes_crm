from __future__ import annotations

import frappe
from frappe.model.document import Document


class CRMStockReservation(Document):
    def validate(self):
        reserved = float(self.reserved_qty or 0)
        testers = float(self.reserved_tester_qty or 0)
        delivered = float(self.delivered_qty or 0)
        cancelled = float(self.cancelled_qty or 0)

        if reserved <= 0:
            frappe.throw("Reserved quantity must be greater than 0.")
        if testers < 0 or testers > reserved:
            frappe.throw("Included tester quantity must be between 0 and reserved quantity.")
        if delivered < 0 or cancelled < 0:
            frappe.throw("Delivered and cancelled quantities cannot be negative.")
        if delivered + cancelled > reserved + 1e-6:
            frappe.throw("Delivered + cancelled quantity cannot exceed reserved quantity.")

        remaining = max(0.0, round(reserved - delivered - cancelled, 6))
        self.remaining_qty = remaining

        if remaining == 0:
            if delivered > 0:
                self.status = "Fulfilled"
            else:
                self.status = "Cancelled"
        elif delivered > 0:
            self.status = "Partially Delivered"
        else:
            self.status = "Active"
