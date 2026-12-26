from __future__ import annotations

import frappe
from frappe.model.document import Document

from miniperfumes_crm.utils.barcodes import assert_barcode_globally_unique


IMMUTABLE_FIELDS = (
    "order_preset",
    "version_number",
    "config_barcode",
    "contents_hash",
    "container_template",
)


class PresetConfigurationVersion(Document):
    def validate(self):
        self.config_barcode = (self.config_barcode or "").strip()
        if not self.config_barcode:
            frappe.throw("Permanent configuration barcode is required.")

        for slot in self.get("slots") or []:
            qty = int(slot.get("qty") or 0)
            testers = int(slot.get("tester_qty") or 0)
            if qty <= 0:
                frappe.throw(f"Slot #{slot.get('slot_number')} must have Total Qty > 0.")
            if testers < 0 or testers > qty:
                frappe.throw(
                    f"Slot #{slot.get('slot_number')} Included Testers ({testers}) must be between 0 and Total Qty ({qty})."
                )

        if self.is_new():
            assert_barcode_globally_unique(self.config_barcode, exclude_preset_version=self.name)
            return

        # Locked immutable once minted (Rev. 21 pp. 50, 93): only `is_current` may change.
        before = self.get_doc_before_save()
        if before:
            for field in IMMUTABLE_FIELDS:
                if getattr(before, field, None) != getattr(self, field, None):
                    frappe.throw(
                        f"Preset Configuration Version '{self.name}' is immutable: '{field}' cannot be changed. "
                        "Mint a new version instead."
                    )

            old_slots = [
                (
                    int(s.get("slot_number") or 0),
                    s.get("item_code"),
                    int(s.get("qty") or 0),
                    int(s.get("tester_qty") or 0),
                )
                for s in (before.get("slots") or [])
            ]
            new_slots = [
                (
                    int(s.get("slot_number") or 0),
                    s.get("item_code"),
                    int(s.get("qty") or 0),
                    int(s.get("tester_qty") or 0),
                )
                for s in (self.get("slots") or [])
            ]
            if old_slots != new_slots:
                frappe.throw(
                    f"Preset Configuration Version '{self.name}' slots are immutable. Mint a new version instead."
                )

    def on_trash(self):
        frappe.throw(
            "Preset Configuration Versions cannot be deleted because historical barcodes must remain resolvable."
        )
