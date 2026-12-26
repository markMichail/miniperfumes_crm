from __future__ import annotations

import frappe
from frappe.model.document import Document

VALID_TASK_STATUSES = ("To do", "Ongoing", "Done")


class WarehouseTask(Document):
    """Internal warehouse task tracker (Rev. 21 pp. 44–45, 86).

    STRICT BOUNDARY: Saving, commenting on, or completing a Warehouse Task
    must NEVER create any Stock Entry, Stock Ledger Entry, or reservation change.
    """

    def validate(self):
        if not (self.title or "").strip():
            frappe.throw("Task title is required.")
        if self.status not in VALID_TASK_STATUSES:
            frappe.throw(f"Invalid Warehouse Task status '{self.status}'.")
