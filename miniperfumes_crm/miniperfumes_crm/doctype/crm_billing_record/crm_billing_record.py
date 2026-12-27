from __future__ import annotations

import frappe
from frappe.model.document import Document


class CRMBillingRecord(Document):
    def validate(self):
        if float(self.net_total or 0) < 0:
            frappe.throw("Billing net_total cannot be negative.")
        if float(self.paid_amount or 0) < 0:
            frappe.throw("Paid amount cannot be negative.")
