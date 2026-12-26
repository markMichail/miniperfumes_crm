from __future__ import annotations

from typing import Any

import frappe


def assert_barcode_globally_unique(
    barcode: str,
    *,
    exclude_item: str | None = None,
    exclude_preset_version: str | None = None,
) -> None:
    """Enforce global barcode uniqueness across `Item Barcode` AND `Preset Configuration Version`."""
    code = (barcode or "").strip()
    if not code:
        return

    item_filters: dict[str, Any] = {"barcode": code}
    if exclude_item:
        item_filters["parent"] = ["!=", exclude_item]
    item_conflict = frappe.db.get_value("Item Barcode", item_filters, "parent")
    if item_conflict:
        frappe.throw(f"Barcode '{code}' is already assigned to Item '{item_conflict}'.")

    pv_filters: dict[str, Any] = {"config_barcode": code}
    if exclude_preset_version:
        pv_filters["name"] = ["!=", exclude_preset_version]
    pv_conflict = frappe.db.get_value("Preset Configuration Version", pv_filters, "name")
    if pv_conflict:
        frappe.throw(
            f"Barcode '{code}' is already assigned to permanent Preset Configuration Version '{pv_conflict}'."
        )


def resolve_barcode(barcode: str) -> dict[str, Any]:
    """Unified lookup for camera, handheld scanner, and manual entry (Rev. 21 pp. 50, 74, 93).

    Resolves both individual products (`Item Barcode`) and filled stand presets
    (`Preset Configuration Version`, including historical `is_current=0` versions).
    """
    code = (barcode or "").strip()
    if not code:
        return {"found": False, "kind": None}

    # 1. Check Item Barcode (or direct Item Code match)
    item_code = frappe.db.get_value("Item Barcode", {"barcode": code}, "parent")
    if not item_code and frappe.db.exists("Item", code):
        item_code = code

    if item_code:
        item = frappe.db.get_value(
            "Item",
            item_code,
            [
                "name",
                "item_code",
                "item_name",
                "custom_type",
                "custom_range",
                "custom_box_qty",
                "image",
                "disabled",
            ],
            as_dict=True,
        )
        if item:
            price_sek = frappe.db.get_value(
                "Item Price",
                {"item_code": item_code, "price_list": "Standard Selling"},
                "price_list_rate",
            )
            price_dkk = frappe.db.get_value(
                "Item Price",
                {"item_code": item_code, "price_list": "Standard Selling - DKK"},
                "price_list_rate",
            )
            return {
                "found": True,
                "kind": "item",
                "barcode": code,
                "item": {
                    **item,
                    "price_sek": float(price_sek or 0),
                    "price_dkk": float(price_dkk or 0),
                },
            }

    # 2. Check Preset Configuration Version (current AND historical permanent codes)
    pv_name = frappe.db.get_value("Preset Configuration Version", {"config_barcode": code}, "name")
    if pv_name:
        pv_doc = frappe.get_doc("Preset Configuration Version", pv_name)
        slots = [
            {
                "slot_number": int(s.get("slot_number") or 0),
                "item_code": s.get("item_code"),
                "item_name": s.get("item_name"),
                "item_type": s.get("item_type"),
                "qty": int(s.get("qty") or 0),
                "tester_qty": int(s.get("tester_qty") or 0),
            }
            for s in (pv_doc.get("slots") or [])
        ]
        return {
            "found": True,
            "kind": "preset_version",
            "barcode": code,
            "preset_version": {
                "name": pv_doc.name,
                "order_preset": pv_doc.order_preset,
                "version_number": int(pv_doc.version_number or 1),
                "config_barcode": pv_doc.config_barcode,
                "container_template": pv_doc.container_template,
                "pricing_mode": pv_doc.pricing_mode,
                "price_sek": float(pv_doc.price_sek or 0),
                "price_dkk": float(pv_doc.price_dkk or 0),
                "is_current": bool(int(pv_doc.is_current or 0)),
                "slots": slots,
            },
        }

    return {"found": False, "kind": None, "barcode": code}
