from __future__ import annotations

import frappe
from frappe.model.document import Document


class DocumentSnapshot(Document):
    """Immutable historical confirmation record (Rev. 21 pp. 30, 80).

    Once created, a snapshot cannot be modified or deleted. Amendments create a
    new linked Document Snapshot with incremented revision_number.
    """

    def validate(self):
        if not self.is_new():
            frappe.throw(
                f"Document Snapshot '{self.name}' is immutable and cannot be modified. "
                "Create a linked revision instead."
            )

    def on_trash(self):
        frappe.throw("Document Snapshots cannot be deleted to preserve audit history.")
