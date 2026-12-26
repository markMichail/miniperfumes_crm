from __future__ import annotations

from typing import Any

import frappe

from miniperfumes_crm.utils.barcodes import assert_barcode_globally_unique

VALID_ITEM_TYPES = ("Pocket", "Mini")
VALID_ITEM_RANGES = ("Standard", "Niche")

ITEM_REFERENCE_TABLES: tuple[tuple[str, str], ...] = (
    ("Sales Order Item", "item_code"),
    ("Delivery Note Item", "item_code"),
    ("Order Preset Item", "item"),
    ("Preset Version Slot", "item_code"),
)


def is_item_referenced(item_code: str) -> bool:
    for dt, field in ITEM_REFERENCE_TABLES:
        if frappe.db.get_value(dt, {field: item_code}, "name"):
            return True
    return False


def validate_item_master_rules(doc: Any, method: str | None = None) -> None:
    """Validate Rev. 21 product identity & barcode rules on `Item`."""
    custom_type = (doc.get("custom_type") or "").strip()
    if custom_type and custom_type not in VALID_ITEM_TYPES:
        frappe.throw(f"Invalid product category '{custom_type}'. Expected Pocket or Mini.")

    custom_range = (doc.get("custom_range") or "").strip()
    if custom_range and custom_range not in VALID_ITEM_RANGES:
        frappe.throw(f"Invalid product range '{custom_range}'. Expected Standard or Niche.")

    # Prevent silently repurposing an existing Item's base category once referenced (Rev. 21 p. 49)
    if not doc.is_new():
        before = doc.get_doc_before_save()
        if before:
            old_type = (before.get("custom_type") or "").strip()
            if old_type and custom_type != old_type and is_item_referenced(doc.name):
                frappe.throw(
                    f"Item '{doc.name}' is already referenced in orders or presets; "
                    f"category cannot be changed from '{old_type}' to '{custom_type}'."
                )

    seen_in_doc: set[str] = set()
    for row in doc.get("barcodes") or []:
        code = (row.get("barcode") or "").strip()
        if not code:
            continue
        if code in seen_in_doc:
            frappe.throw(f"Duplicate barcode '{code}' listed twice on Item '{doc.get('name') or doc.get('item_code')}'.")
        seen_in_doc.add(code)
        assert_barcode_globally_unique(code, exclude_item=doc.get("name") or doc.get("item_code"))
