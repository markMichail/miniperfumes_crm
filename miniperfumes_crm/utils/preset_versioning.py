from __future__ import annotations

import hashlib
import json
from typing import Any

import frappe

from miniperfumes_crm.utils.barcodes import assert_barcode_globally_unique
from miniperfumes_crm.utils.doc_helpers import set_child_rows


def normalize_preset_slots(
    slots: list[dict[str, Any]],
    default_slot_size: int = 0,
    default_tester_per_slot: int = 0,
) -> list[dict[str, Any]]:
    normalized: list[dict[str, Any]] = []
    for idx, row in enumerate(slots, 1):
        slot_number = int(row.get("slot_number") or idx)
        item_code = (row.get("item_code") or row.get("item") or "").strip()
        if not item_code:
            frappe.throw(f"Slot #{slot_number} is missing an item.")
        qty = int(row.get("qty") or row.get("custom_slot_qty") or default_slot_size or 0)
        testers = int(
            row.get("tester_qty")
            if row.get("tester_qty") is not None
            else (
                row.get("custom_tester_qty")
                if row.get("custom_tester_qty") is not None
                else default_tester_per_slot
            )
        )
        if qty <= 0:
            frappe.throw(f"Slot #{slot_number} ({item_code}) must have quantity > 0.")
        if testers < 0 or testers > qty:
            frappe.throw(f"Slot #{slot_number} ({item_code}) invalid tester qty {testers} for qty {qty}.")
        normalized.append(
            {
                "slot_number": slot_number,
                "item_code": item_code,
                "item_name": row.get("item_name") or item_code,
                "item_type": row.get("item_type") or row.get("custom_type") or "",
                "qty": qty,
                "tester_qty": testers,
            }
        )
    normalized.sort(key=lambda r: (r["slot_number"], r["item_code"]))
    return normalized


def compute_preset_contents_hash(container_template: str, slots: list[dict[str, Any]]) -> str:
    canonical_slots = [
        [int(s["slot_number"]), str(s["item_code"]), int(s["qty"]), int(s["tester_qty"])]
        for s in sorted(slots, key=lambda r: (int(r["slot_number"]), str(r["item_code"])))
    ]
    payload = {
        "container_template": str(container_template or "").strip(),
        "slots": canonical_slots,
    }
    raw = json.dumps(payload, sort_keys=True, separators=(",", ":"))
    return hashlib.sha256(raw.encode("utf-8")).hexdigest()


def generate_next_config_barcode() -> str:
    """Mint the next unique printable permanent stand configuration barcode (`MP-STAND-######`)."""
    existing = frappe.get_all(
        "Preset Configuration Version",
        fields=["config_barcode"],
    )
    max_seq = 0
    for row in existing:
        code = str(row.get("config_barcode") or "")
        if code.startswith("MP-STAND-"):
            suffix = code.replace("MP-STAND-", "", 1)
            if suffix.isdigit():
                max_seq = max(max_seq, int(suffix))

    seq = max_seq + 1
    while True:
        candidate = f"MP-STAND-{seq:06d}"
        try:
            assert_barcode_globally_unique(candidate)
            return candidate
        except Exception:
            seq += 1


def ensure_preset_version(
    preset_doc: Any,
    *,
    manual_barcode: str | None = None,
) -> dict[str, Any]:
    """Ensure `preset_doc` has a current immutable `Preset Configuration Version`.

    - If physical filled contents (`contents_hash`) match the current version, keeps
      the existing permanent barcode unchanged.
    - If physical filled contents changed (or no version exists yet), retires the
      previous version (`is_current = 0`, preserving its barcode forever) and mints
      a brand-new immutable version + permanent configuration barcode.
    """
    raw_items = preset_doc.get("preset_items") or []
    if not raw_items:
        return {"minted": False, "version": None, "config_barcode": None}

    tpl_name = preset_doc.get("container_template") or ""
    tpl_meta = (
        frappe.db.get_value(
            "Container Template",
            tpl_name,
            ["slots", "slot_size", "custom_tester_qty"],
            as_dict=True,
        )
        or {}
    )
    slot_count = int(tpl_meta.get("slots") or len(raw_items) or 1)
    default_slot_size = int(tpl_meta.get("slot_size") or 1)
    default_testers_per_slot = int(tpl_meta.get("custom_tester_qty") or 0) // max(slot_count, 1)

    normalized_slots = normalize_preset_slots(
        raw_items,
        default_slot_size=default_slot_size,
        default_tester_per_slot=default_testers_per_slot,
    )
    contents_hash = compute_preset_contents_hash(tpl_name, normalized_slots)

    existing_versions = frappe.get_all(
        "Preset Configuration Version",
        filters={"order_preset": preset_doc.name},
        fields=["name", "version_number", "config_barcode", "contents_hash", "is_current"],
        order_by="version_number desc",
    )

    current_ver = next((v for v in existing_versions if int(v.get("is_current") or 0) == 1), None)
    if current_ver and current_ver.get("contents_hash") == contents_hash:
        # Physical contents unchanged -> retain existing permanent barcode
        frappe.db.set_value(
            "Order Preset",
            preset_doc.name,
            {
                "custom_current_version": current_ver["name"],
                "custom_current_barcode": current_ver["config_barcode"],
            },
            update_modified=False,
        )
        return {
            "minted": False,
            "version": current_ver["name"],
            "version_number": int(current_ver["version_number"] or 1),
            "config_barcode": current_ver["config_barcode"],
        }

    # Physical contents changed (or first version) -> retire current & mint new permanent barcode
    next_version_number = max((int(v.get("version_number") or 0) for v in existing_versions), default=0) + 1

    if manual_barcode and manual_barcode.strip():
        config_barcode = manual_barcode.strip()
        assert_barcode_globally_unique(config_barcode)
    else:
        config_barcode = generate_next_config_barcode()

    if current_ver:
        frappe.db.set_value(
            "Preset Configuration Version",
            current_ver["name"],
            "is_current",
            0,
            update_modified=False,
        )

    pv = frappe.new_doc("Preset Configuration Version")
    pv.order_preset = preset_doc.name
    pv.version_number = next_version_number
    pv.config_barcode = config_barcode
    pv.contents_hash = contents_hash
    pv.container_template = tpl_name
    pv.pricing_mode = preset_doc.get("custom_pricing_mode") or "Fixed"
    pv.price_sek = float(preset_doc.get("custom_price") or 0)
    pv.price_dkk = float(preset_doc.get("custom_price_dkk") or 0)
    pv.is_current = 1
    set_child_rows(pv, "slots", normalized_slots)
    pv.insert(ignore_permissions=True)

    frappe.db.set_value(
        "Order Preset",
        preset_doc.name,
        {
            "custom_current_version": pv.name,
            "custom_current_barcode": pv.config_barcode,
        },
        update_modified=False,
    )

    return {
        "minted": True,
        "version": pv.name,
        "version_number": next_version_number,
        "config_barcode": pv.config_barcode,
        "superseded_version": current_ver["name"] if current_ver else None,
        "superseded_barcode": current_ver["config_barcode"] if current_ver else None,
    }


def ensure_preset_version_on_update(doc: Any, method: str | None = None) -> None:
    """Frappe `doc_events` hook on `Order Preset.on_update`."""
    if not (doc.get("preset_items") or []):
        return
    ensure_preset_version(doc)
