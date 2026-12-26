from __future__ import annotations

import json
from typing import Any

import frappe

from miniperfumes_crm.permissions.guard import require_crm_permission
from miniperfumes_crm.utils.barcodes import resolve_barcode
from miniperfumes_crm.utils.idempotency import run_idempotent
from miniperfumes_crm.utils.preset_versioning import ensure_preset_version
from miniperfumes_crm.utils.stand_rules import validate_container_template_split


def _parse_json(value: Any) -> Any:
    if isinstance(value, str):
        return json.loads(value)
    return value


@frappe.whitelist()
@require_crm_permission(
    "can_create_edit_forms",
    "can_view_stock",
    "can_edit_products_prices_presets",
    require_all=False,
)
def resolve_barcode_api(barcode: str) -> dict[str, Any]:
    """Unified barcode lookup endpoint for camera, handheld scanner, and manual entry."""
    return resolve_barcode(barcode)


@frappe.whitelist()
@require_crm_permission(
    "can_create_edit_forms",
    "can_edit_products_prices_presets",
    require_all=False,
)
def list_stand_templates() -> list[dict[str, Any]]:
    return frappe.get_all(
        "Container Template",
        fields=[
            "name",
            "template_name",
            "custom_swedish_label",
            "item_type",
            "slots",
            "slot_size",
            "total_capacity",
            "custom_saleable_qty",
            "custom_tester_qty",
            "custom_stand_value_sek",
            "custom_stand_value_dkk",
            "available_for",
            "allow_mixed_items",
            "is_active",
        ],
        order_by="template_name asc",
    )


@frappe.whitelist()
@require_crm_permission("can_edit_products_prices_presets")
def update_stand_template(
    template_name: str,
    updates: dict[str, Any] | str,
) -> dict[str, Any]:
    """Update additive stand template properties (saleable/tester split, stand values, label)."""
    data = _parse_json(updates) or {}
    doc = frappe.get_doc("Container Template", template_name)

    allowed = (
        "custom_swedish_label",
        "custom_saleable_qty",
        "custom_tester_qty",
        "custom_stand_value_sek",
        "custom_stand_value_dkk",
        "available_for",
        "is_active",
    )
    for field, val in data.items():
        if field not in allowed:
            frappe.throw(
                f"Field '{field}' cannot be edited on Container Template via this endpoint "
                "(structural slots/slot_size/item_type are locked once used in orders)."
            )
        setattr(doc, field, val)

    validate_container_template_split(doc)
    doc.save(ignore_permissions=True)
    return {"template": doc.name, "saved": True}


@frappe.whitelist()
@require_crm_permission(
    "can_create_edit_forms",
    "can_edit_products_prices_presets",
    require_all=False,
)
def list_presets(include_inactive: int = 0) -> list[dict[str, Any]]:
    filters: dict[str, Any] = {}
    if not int(include_inactive or 0):
        filters["is_active"] = 1
    rows = frappe.get_all(
        "Order Preset",
        filters=filters,
        fields=[
            "name",
            "preset_name",
            "container_template",
            "category",
            "custom_price",
            "custom_price_dkk",
            "custom_pricing_mode",
            "custom_current_version",
            "custom_current_barcode",
            "available_for",
            "is_active",
        ],
        order_by="preset_name asc",
    )
    enriched: list[dict[str, Any]] = []
    for row in rows:
        doc = frappe.get_doc("Order Preset", row["name"])
        slots = [
            {
                "slot_number": int(it.get("slot_number") or 0),
                "item": it.get("item"),
                "item_name": it.get("item_name"),
                "custom_type": it.get("custom_type"),
                "custom_slot_qty": int(it.get("custom_slot_qty") or 0),
                "custom_tester_qty": int(it.get("custom_tester_qty") or 0),
            }
            for it in (doc.get("preset_items") or [])
        ]
        enriched.append({**row, "preset_items": slots})
    return enriched


@frappe.whitelist()
@require_crm_permission(
    "can_create_edit_forms",
    "can_edit_products_prices_presets",
    require_all=False,
)
def get_preset_version_history(order_preset: str) -> list[dict[str, Any]]:
    return frappe.get_all(
        "Preset Configuration Version",
        filters={"order_preset": order_preset},
        fields=[
            "name",
            "order_preset",
            "version_number",
            "config_barcode",
            "contents_hash",
            "container_template",
            "pricing_mode",
            "price_sek",
            "price_dkk",
            "is_current",
        ],
        order_by="version_number desc",
    )


@frappe.whitelist()
@require_crm_permission("can_edit_products_prices_presets")
def save_preset(
    preset_data: dict[str, Any] | str,
    manual_barcode: str | None = None,
    idempotency_key: str | None = None,
) -> dict[str, Any]:
    """Create or update an `Order Preset` and mint a new permanent barcode if contents changed."""
    data = _parse_json(preset_data) or {}
    preset_name = (data.get("name") or data.get("preset_name") or "").strip()
    if not preset_name:
        frappe.throw("Preset name is required.")

    def _save() -> dict[str, Any]:
        is_existing = bool(frappe.db.exists("Order Preset", preset_name))
        if is_existing:
            doc = frappe.get_doc("Order Preset", preset_name)
        else:
            doc = frappe.new_doc("Order Preset")
            doc.preset_name = data.get("preset_name") or preset_name

        for field in (
            "preset_name",
            "container_template",
            "category",
            "custom_price",
            "custom_price_dkk",
            "custom_pricing_mode",
            "available_for",
            "custom_visible_forms",
            "is_active",
        ):
            if field in data and data[field] is not None:
                setattr(doc, field, data[field])

        if "preset_items" in data and data["preset_items"] is not None:
            if hasattr(doc, "set"):
                doc.set("preset_items", data["preset_items"])
            else:
                doc.preset_items = data["preset_items"]

        if is_existing:
            doc.save(ignore_permissions=True)
        else:
            doc.insert(ignore_permissions=True)

        version_info = ensure_preset_version(doc, manual_barcode=manual_barcode)
        return {
            "reference_doctype": "Order Preset",
            "reference_name": doc.name,
            "preset": doc.name,
            **version_info,
        }

    if idempotency_key:
        return run_idempotent(
            idempotency_key=idempotency_key,
            endpoint="miniperfumes_crm.api.presets.save_preset",
            payload={"preset_data": data, "manual_barcode": manual_barcode},
            handler=_save,
            required_permission="can_edit_products_prices_presets",
        )
    return _save()
