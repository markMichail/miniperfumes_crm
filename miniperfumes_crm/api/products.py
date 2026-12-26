from __future__ import annotations

import json
from typing import Any

import frappe

from miniperfumes_crm.permissions.guard import require_crm_permission
from miniperfumes_crm.utils.barcodes import assert_barcode_globally_unique
from miniperfumes_crm.utils.idempotency import run_idempotent
from miniperfumes_crm.utils.product_rules import (
    VALID_ITEM_RANGES,
    VALID_ITEM_TYPES,
    is_item_referenced,
)

SEK_PRICE_LIST = "Standard Selling"
DKK_PRICE_LIST = "Standard Selling - DKK"


def _parse_json(value: Any) -> Any:
    if isinstance(value, str):
        return json.loads(value)
    return value


def _upsert_item_price(item_code: str, price_list: str, currency: str, rate: float) -> dict[str, Any]:
    existing_name = frappe.db.get_value(
        "Item Price",
        {"item_code": item_code, "price_list": price_list},
        "name",
    )
    if existing_name:
        old_rate = float(frappe.db.get_value("Item Price", existing_name, "price_list_rate") or 0)
        if old_rate != rate:
            frappe.db.set_value("Item Price", existing_name, "price_list_rate", rate)
        return {"before": old_rate, "after": rate}

    doc = frappe.new_doc("Item Price")
    doc.item_code = item_code
    doc.price_list = price_list
    doc.currency = currency
    doc.selling = 1
    doc.price_list_rate = rate
    doc.insert(ignore_permissions=True)
    return {"before": None, "after": rate}


def _set_primary_barcode(item_doc: Any, barcode: str) -> dict[str, Any]:
    clean = (barcode or "").strip()
    existing_rows = item_doc.get("barcodes") or []
    old_code = existing_rows[0].get("barcode") if existing_rows else ""
    if old_code == clean:
        return {"before": old_code, "after": clean}

    if clean:
        exclude = item_doc.get("name") or item_doc.get("item_code")
        assert_barcode_globally_unique(clean, exclude_item=exclude)

    if hasattr(item_doc, "set"):
        item_doc.set("barcodes", [{"barcode": clean}] if clean else [])
    else:
        item_doc.barcodes = [{"barcode": clean}] if clean else []
    return {"before": old_code, "after": clean}


@frappe.whitelist()
@require_crm_permission(
    "can_view_stock",
    "can_create_edit_forms",
    "can_edit_products_prices_presets",
    require_all=False,
)
def list_products(
    search: str | None = None,
    category: str | None = None,
    item_range: str | None = None,
    include_inactive: int = 0,
) -> list[dict[str, Any]]:
    """Return product catalogue with independent SEK and DKK prices (no auto FX)."""
    filters: dict[str, Any] = {}
    if not int(include_inactive or 0):
        filters["disabled"] = 0
    if category:
        filters["custom_type"] = category
    if item_range:
        filters["custom_range"] = item_range

    items = frappe.get_all(
        "Item",
        filters=filters,
        fields=[
            "name",
            "item_code",
            "item_name",
            "custom_type",
            "custom_range",
            "custom_box_qty",
            "image",
            "disabled",
            "modified",
        ],
        order_by="item_code asc",
    )

    sek_prices = {
        r["item_code"]: float(r["price_list_rate"] or 0)
        for r in frappe.get_all(
            "Item Price",
            filters={"price_list": SEK_PRICE_LIST},
            fields=["item_code", "price_list_rate"],
        )
    }
    dkk_prices = {
        r["item_code"]: float(r["price_list_rate"] or 0)
        for r in frappe.get_all(
            "Item Price",
            filters={"price_list": DKK_PRICE_LIST},
            fields=["item_code", "price_list_rate"],
        )
    }
    barcode_map: dict[str, str] = {}
    for row in frappe.get_all("Item Barcode", fields=["parent", "barcode"]):
        barcode_map.setdefault(row["parent"], row["barcode"])

    result: list[dict[str, Any]] = []
    needle = (search or "").strip().lower()
    for it in items:
        code = it["item_code"]
        bcode = barcode_map.get(code, "")
        if needle and not (
            needle in code.lower()
            or needle in str(it.get("item_name") or "").lower()
            or needle in bcode.lower()
        ):
            continue
        result.append(
            {
                **it,
                "barcode": bcode,
                "price_sek": sek_prices.get(code, 0.0),
                "price_dkk": dkk_prices.get(code, 0.0),
                "is_active": not bool(int(it.get("disabled") or 0)),
            }
        )
    return result


@frappe.whitelist()
@require_crm_permission("can_edit_products_prices_presets")
def save_product(product_data: dict[str, Any] | str, idempotency_key: str | None = None) -> dict[str, Any]:
    """Create or update a single product with independent SEK/DKK prices (Views 20, 67)."""
    data = _parse_json(product_data) or {}
    item_code = (data.get("item_code") or "").strip()
    if not item_code:
        frappe.throw("Item code is required.")

    def _save() -> dict[str, Any]:
        is_existing = bool(frappe.db.exists("Item", item_code))
        if is_existing:
            doc = frappe.get_doc("Item", item_code)
            old_type = (doc.get("custom_type") or "").strip()
            new_type = (data.get("custom_type") or old_type).strip()
            if old_type and new_type != old_type and is_item_referenced(item_code):
                frappe.throw(
                    f"Item '{item_code}' is referenced in existing orders/presets and cannot change category."
                )
        else:
            doc = frappe.new_doc("Item")
            doc.item_code = item_code
            doc.item_group = data.get("item_group") or "All Item Groups"
            doc.stock_uom = "Nos"
            doc.is_stock_item = 1

        if "item_name" in data and data["item_name"] is not None:
            doc.item_name = str(data["item_name"]).strip()
        if "custom_type" in data and data["custom_type"]:
            if data["custom_type"] not in VALID_ITEM_TYPES:
                frappe.throw(f"Invalid category '{data['custom_type']}'.")
            doc.custom_type = data["custom_type"]
        if "custom_range" in data and data["custom_range"]:
            if data["custom_range"] not in VALID_ITEM_RANGES:
                frappe.throw(f"Invalid range '{data['custom_range']}'.")
            doc.custom_range = data["custom_range"]
        if "custom_box_qty" in data and data["custom_box_qty"] is not None:
            doc.custom_box_qty = int(data["custom_box_qty"])
        if "image" in data:
            doc.image = data["image"]
        if "is_active" in data:
            doc.disabled = 0 if int(data["is_active"] or 0) else 1

        if "barcode" in data:
            _set_primary_barcode(doc, str(data["barcode"] or ""))

        if is_existing:
            doc.save(ignore_permissions=True)
        else:
            doc.insert(ignore_permissions=True)

        if "price_sek" in data and data["price_sek"] is not None:
            rate_sek = float(data["price_sek"])
            if rate_sek < 0:
                frappe.throw("SEK price cannot be negative.")
            _upsert_item_price(item_code, SEK_PRICE_LIST, "SEK", rate_sek)

        if "price_dkk" in data and data["price_dkk"] is not None:
            rate_dkk = float(data["price_dkk"])
            if rate_dkk < 0:
                frappe.throw("DKK price cannot be negative.")
            _upsert_item_price(item_code, DKK_PRICE_LIST, "DKK", rate_dkk)

        return {
            "reference_doctype": "Item",
            "reference_name": doc.name,
            "item_code": doc.name,
        }

    if idempotency_key:
        return run_idempotent(
            idempotency_key=idempotency_key,
            endpoint="miniperfumes_crm.api.products.save_product",
            payload=data,
            handler=_save,
            required_permission="can_edit_products_prices_presets",
        )
    return _save()


@frappe.whitelist()
@require_crm_permission("can_edit_products_prices_presets")
def bulk_update_products(
    rows: list[dict[str, Any]] | str,
    idempotency_key: str | None = None,
) -> dict[str, Any]:
    """Atomic bulk product editor (Views 47, 68, 69 | Rev. 21 pp. 91, 113).

    Rejects invalid, duplicate, or stale rows up front and rolls back completely
    on any failure — never partially saving a failed batch.
    """
    parsed_rows = _parse_json(rows) or []
    if not isinstance(parsed_rows, list) or not parsed_rows:
        frappe.throw("At least one product row is required for bulk update.")

    def _run_batch() -> dict[str, Any]:
        # Phase A: Full pre-flight validation (zero writes before all rows pass!)
        errors: list[str] = []
        batch_barcodes: dict[str, str] = {}
        loaded_docs: dict[str, Any] = {}

        for idx, row in enumerate(parsed_rows, 1):
            item_code = (row.get("item_code") or "").strip()
            if not item_code or not frappe.db.exists("Item", item_code):
                errors.append(f"Row {idx}: Item '{item_code}' does not exist.")
                continue

            doc = frappe.get_doc("Item", item_code)
            loaded_docs[item_code] = doc

            expected_mod = row.get("expected_modified")
            if expected_mod and str(doc.get("modified") or "") != str(expected_mod):
                errors.append(
                    f"Row {idx} ({item_code}): Stale record — modified by another user since loading."
                )

            if "custom_type" in row and row["custom_type"]:
                if row["custom_type"] not in VALID_ITEM_TYPES:
                    errors.append(f"Row {idx} ({item_code}): Invalid category '{row['custom_type']}'.")
                elif (
                    doc.get("custom_type")
                    and row["custom_type"] != doc.get("custom_type")
                    and is_item_referenced(item_code)
                ):
                    errors.append(
                        f"Row {idx} ({item_code}): Category cannot be changed on a referenced product."
                    )

            if "custom_range" in row and row["custom_range"] not in VALID_ITEM_RANGES:
                errors.append(f"Row {idx} ({item_code}): Invalid range '{row['custom_range']}'.")

            for price_field in ("price_sek", "price_dkk"):
                if price_field in row and row[price_field] is not None:
                    try:
                        val = float(row[price_field])
                        if val < 0:
                            errors.append(f"Row {idx} ({item_code}): {price_field} cannot be negative.")
                    except (TypeError, ValueError):
                        errors.append(f"Row {idx} ({item_code}): {price_field} must be numeric.")

            if "barcode" in row and row["barcode"]:
                bcode = str(row["barcode"]).strip()
                if bcode in batch_barcodes and batch_barcodes[bcode] != item_code:
                    errors.append(
                        f"Row {idx} ({item_code}): Duplicate barcode '{bcode}' inside batch (conflicts with {batch_barcodes[bcode]})."
                    )
                else:
                    batch_barcodes[bcode] = item_code
                    try:
                        assert_barcode_globally_unique(bcode, exclude_item=item_code)
                    except Exception as exc:
                        errors.append(f"Row {idx} ({item_code}): {exc}")

        if errors:
            frappe.throw("Bulk product update rejected:\n" + "\n".join(errors))

        # Phase B: Atomic commit under savepoint
        savepoint = "crm_bulk_product_edit"
        if hasattr(frappe.db, "savepoint"):
            frappe.db.savepoint(savepoint)

        actor = getattr(getattr(frappe, "session", None), "user", None) or "Administrator"
        audit_entries: list[dict[str, Any]] = []

        try:
            for row in parsed_rows:
                item_code = row["item_code"].strip()
                doc = loaded_docs[item_code]
                item_changes: dict[str, dict[str, Any]] = {}

                for field in ("item_name", "custom_type", "custom_range", "image"):
                    if field in row and row[field] is not None and doc.get(field) != row[field]:
                        item_changes[field] = {"before": doc.get(field), "after": row[field]}
                        setattr(doc, field, row[field])

                if "custom_box_qty" in row and row["custom_box_qty"] is not None:
                    new_box = int(row["custom_box_qty"])
                    if int(doc.get("custom_box_qty") or 0) != new_box:
                        item_changes["custom_box_qty"] = {
                            "before": int(doc.get("custom_box_qty") or 0),
                            "after": new_box,
                        }
                        doc.custom_box_qty = new_box

                if "is_active" in row and row["is_active"] is not None:
                    new_disabled = 0 if int(row["is_active"] or 0) else 1
                    if int(doc.get("disabled") or 0) != new_disabled:
                        item_changes["disabled"] = {
                            "before": int(doc.get("disabled") or 0),
                            "after": new_disabled,
                        }
                        doc.disabled = new_disabled

                if "barcode" in row:
                    b_diff = _set_primary_barcode(doc, str(row["barcode"] or ""))
                    if b_diff["before"] != b_diff["after"]:
                        item_changes["barcode"] = b_diff

                if item_changes:
                    doc.save(ignore_permissions=True)

                if "price_sek" in row and row["price_sek"] is not None:
                    p_diff = _upsert_item_price(item_code, SEK_PRICE_LIST, "SEK", float(row["price_sek"]))
                    if p_diff["before"] != p_diff["after"]:
                        item_changes["price_sek"] = p_diff

                if "price_dkk" in row and row["price_dkk"] is not None:
                    p_diff = _upsert_item_price(item_code, DKK_PRICE_LIST, "DKK", float(row["price_dkk"]))
                    if p_diff["before"] != p_diff["after"]:
                        item_changes["price_dkk"] = p_diff

                audit_entries.append(
                    {
                        "item_code": item_code,
                        "actor": actor,
                        "changes": item_changes,
                    }
                )
        except Exception:
            if hasattr(frappe.db, "rollback"):
                frappe.db.rollback(save_point=savepoint)
            raise

        return {
            "updated_count": len(audit_entries),
            "actor": actor,
            "audit": audit_entries,
        }

    if idempotency_key:
        return run_idempotent(
            idempotency_key=idempotency_key,
            endpoint="miniperfumes_crm.api.products.bulk_update_products",
            payload=parsed_rows,
            handler=_run_batch,
            required_permission="can_edit_products_prices_presets",
        )
    return _run_batch()
