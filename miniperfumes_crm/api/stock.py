from __future__ import annotations

import json
from typing import Any

import frappe

from miniperfumes_crm.permissions.guard import require_crm_permission
from miniperfumes_crm.utils.doc_helpers import set_child_rows
from miniperfumes_crm.utils.idempotency import run_idempotent
from miniperfumes_crm.utils.reservations import (
    get_available_qty,
    get_physical_qty,
    get_reserved_qty_map,
)
from miniperfumes_crm.utils.warehouses import (
    COMPANY_NAME,
    MAIN_SALEABLE_WAREHOUSE,
    resolve_condition_warehouse,
)


def _parse_json(value: Any) -> Any:
    if isinstance(value, str):
        return json.loads(value)
    return value


def _create_and_submit_stock_entry(
    *,
    purpose: str,
    items: list[dict[str, Any]],
    posting_date: str | None = None,
    remarks: str = "",
) -> Any:
    se = frappe.new_doc("Stock Entry")
    se.purpose = purpose
    se.stock_entry_type = purpose
    se.company = COMPANY_NAME
    if posting_date:
        se.set_posting_time = 1
        se.posting_date = posting_date
    se.remarks = remarks
    set_child_rows(se, "items", items)
    se.insert(ignore_permissions=True)
    if hasattr(se, "submit"):
        se.submit()
    return se


@frappe.whitelist()
@require_crm_permission("can_view_stock", "can_manage_settings", "can_manage_users", require_all=False)
def list_physical_locations() -> list[dict[str, str]]:
    """Return selectable physical warehouses for dropdowns across Stock, Users, and Settings."""
    rows = frappe.get_all(
        "Warehouse",
        filters={"is_group": 0},
        fields=["name", "warehouse_name"],
        order_by="name asc",
    )
    return [
        r
        for r in rows
        if not any(
            suffix in str(r.get("name") or "")
            for suffix in (" - Testers - ", " - Damaged - ", "Goods In Transit", "On Trial")
        )
    ]


@frappe.whitelist()
@require_crm_permission("can_view_stock")
def get_stock_overview(
    location: str | None = None,
    condition: str = "Saleable",
    category: str | None = None,
    balance_filter: str = "all",
    search: str | None = None,
) -> dict[str, Any]:
    """Return per-item physical, reserved, and available stock for a `(location, condition)`."""
    target_wh = resolve_condition_warehouse(location or MAIN_SALEABLE_WAREHOUSE, condition)

    item_filters: dict[str, Any] = {"disabled": 0}
    if category:
        item_filters["custom_type"] = category

    items = frappe.get_all(
        "Item",
        filters=item_filters,
        fields=["name", "item_code", "item_name", "custom_type", "custom_range", "image"],
        order_by="item_code asc",
    )
    bins = {
        b["item_code"]: float(b.get("actual_qty") or 0.0)
        for b in frappe.get_all(
            "Bin",
            filters={"warehouse": target_wh},
            fields=["item_code", "actual_qty"],
        )
    }
    reserved_map = get_reserved_qty_map(warehouse=target_wh)

    needle = (search or "").strip().lower()
    rows: list[dict[str, Any]] = []
    for it in items:
        code = it["item_code"]
        if needle and needle not in code.lower() and needle not in str(it.get("item_name") or "").lower():
            continue
        physical = bins.get(code, 0.0)
        reserved = reserved_map.get((code, target_wh), 0.0)
        available = max(0.0, round(physical - reserved, 6))

        if balance_filter == "in_stock" and physical <= 0:
            continue
        if balance_filter == "low_stock" and not (0 < available < 20):
            continue
        if balance_filter == "out_of_stock" and available > 0:
            continue

        rows.append(
            {
                "item_code": code,
                "item_name": it.get("item_name"),
                "custom_type": it.get("custom_type"),
                "custom_range": it.get("custom_range") or "Standard",
                "warehouse": target_wh,
                "condition": condition,
                "physical_qty": physical,
                "reserved_qty": reserved,
                "available_qty": available,
            }
        )

    return {
        "warehouse": target_wh,
        "location": location or MAIN_SALEABLE_WAREHOUSE,
        "condition": condition,
        "items": rows,
    }


@frappe.whitelist()
@require_crm_permission("can_record_stock_movements")
def receive_stock(
    location: str,
    items: list[dict[str, Any]] | str,
    arrival_date: str | None = None,
    reference: str | None = None,
    comments: str = "",
    idempotency_key: str | None = None,
) -> dict[str, Any]:
    """Post a confirmed stock receipt exactly once (Rev. 21 pp. 42, 46, 110).

    NEVER auto-allocates newly received stock to waiting/unfulfilled orders.
    """
    parsed_items = _parse_json(items) or []
    if not isinstance(parsed_items, list) or not parsed_items:
        frappe.throw("At least one item is required to receive stock.")

    payload = {
        "location": location,
        "items": parsed_items,
        "arrival_date": arrival_date,
        "reference": reference,
        "comments": comments,
    }

    def _post() -> dict[str, Any]:
        se_items: list[dict[str, Any]] = []
        for idx, row in enumerate(parsed_items, 1):
            item_code = (row.get("item_code") or "").strip()
            qty = float(row.get("qty") or 0)
            cond = row.get("condition") or "Saleable"
            if not item_code:
                frappe.throw(f"Row {idx}: item_code is required.")
            if qty <= 0:
                frappe.throw(f"Row {idx} ({item_code}): quantity must be greater than 0.")
            target_wh = resolve_condition_warehouse(location, cond)
            se_items.append(
                {
                    "item_code": item_code,
                    "qty": qty,
                    "t_warehouse": target_wh,
                    "uom": "Nos",
                    "stock_uom": "Nos",
                    "conversion_factor": 1,
                    "allow_zero_valuation_rate": 1,
                }
            )

        remarks = f"CRM Receive Stock | Ref: {reference or '-'} | {comments or ''}".strip()
        se = _create_and_submit_stock_entry(
            purpose="Material Receipt",
            items=se_items,
            posting_date=arrival_date,
            remarks=remarks,
        )
        return {
            "reference_doctype": "Stock Entry",
            "reference_name": se.name,
            "stock_entry": se.name,
            "auto_allocated": False,
            "item_count": len(se_items),
        }

    if idempotency_key:
        return run_idempotent(
            idempotency_key=idempotency_key,
            endpoint="miniperfumes_crm.api.stock.receive_stock",
            payload=payload,
            handler=_post,
            required_permission="can_record_stock_movements",
        )
    return _post()


@frappe.whitelist()
@require_crm_permission("can_record_stock_movements")
def transfer_stock(
    source_location: str,
    target_location: str,
    items: list[dict[str, Any]] | str,
    source_condition: str = "Saleable",
    target_condition: str = "Saleable",
    comments: str = "",
    idempotency_key: str | None = None,
) -> dict[str, Any]:
    """Atomic linked OUT + IN stock transfer protecting active reservations (Rev. 21 pp. 43, 111)."""
    parsed_items = _parse_json(items) or []
    if not isinstance(parsed_items, list) or not parsed_items:
        frappe.throw("At least one item is required to transfer stock.")

    source_wh = resolve_condition_warehouse(source_location, source_condition)
    target_wh = resolve_condition_warehouse(target_location, target_condition)
    if source_wh == target_wh:
        frappe.throw("Source and destination location/condition must be different.")

    payload = {
        "source_wh": source_wh,
        "target_wh": target_wh,
        "items": parsed_items,
        "comments": comments,
    }

    def _transfer() -> dict[str, Any]:
        # Aggregate requested qty per item so duplicate lines cannot bypass reservation protection
        req_by_item: dict[str, float] = {}
        for idx, row in enumerate(parsed_items, 1):
            item_code = (row.get("item_code") or "").strip()
            qty = float(row.get("qty") or 0)
            if not item_code:
                frappe.throw(f"Row {idx}: item_code is required.")
            if qty <= 0:
                frappe.throw(f"Row {idx} ({item_code}): transfer qty must be > 0.")
            req_by_item[item_code] = round(req_by_item.get(item_code, 0.0) + qty, 6)

        for item_code, total_qty in req_by_item.items():
            available = get_available_qty(item_code, source_wh)
            if total_qty > available + 1e-6:
                frappe.throw(
                    f"Insufficient unreserved stock in '{source_wh}' for '{item_code}'. "
                    f"Requested: {total_qty}, Available (excluding reservations): {available}."
                )

        se_items = [
            {
                "item_code": item_code,
                "qty": total_qty,
                "s_warehouse": source_wh,
                "t_warehouse": target_wh,
                "uom": "Nos",
                "stock_uom": "Nos",
                "conversion_factor": 1,
                "allow_zero_valuation_rate": 1,
            }
            for item_code, total_qty in req_by_item.items()
        ]

        remarks = f"CRM Transfer | {source_wh} -> {target_wh} | {comments or ''}".strip()
        se = _create_and_submit_stock_entry(
            purpose="Material Transfer",
            items=se_items,
            remarks=remarks,
        )
        return {
            "reference_doctype": "Stock Entry",
            "reference_name": se.name,
            "stock_entry": se.name,
            "source_warehouse": source_wh,
            "target_warehouse": target_wh,
            "transferred_items": req_by_item,
        }

    if idempotency_key:
        return run_idempotent(
            idempotency_key=idempotency_key,
            endpoint="miniperfumes_crm.api.stock.transfer_stock",
            payload=payload,
            handler=_transfer,
            required_permission="can_record_stock_movements",
        )
    return _transfer()


@frappe.whitelist()
@require_crm_permission("can_record_stock_movements")
def correct_stock_count(
    location: str,
    item_code: str,
    counted_qty: float,
    expected_current_qty: float,
    reason: str,
    condition: str = "Saleable",
    idempotency_key: str | None = None,
) -> dict[str, Any]:
    """Count-not-delta stock correction with optimistic concurrency check (Rev. 21 p. 85).

    Rejects stale counts (leaving stock unchanged) and requires a mandatory reason.
    """
    clean_item = (item_code or "").strip()
    clean_reason = (reason or "").strip()
    if not clean_item:
        frappe.throw("Item code is required.")
    if not clean_reason:
        frappe.throw("A mandatory reason is required for a stock count correction.")

    new_total = float(counted_qty)
    expected_total = float(expected_current_qty)
    if new_total < 0:
        frappe.throw("Counted total cannot be negative.")

    target_wh = resolve_condition_warehouse(location, condition)
    payload = {
        "warehouse": target_wh,
        "item_code": clean_item,
        "counted_qty": new_total,
        "expected_current_qty": expected_total,
        "reason": clean_reason,
    }

    def _correct() -> dict[str, Any]:
        actual_before = get_physical_qty(clean_item, target_wh)
        if abs(actual_before - expected_total) > 1e-6:
            frappe.throw(
                f"Stale stock count for '{clean_item}' in '{target_wh}': "
                f"expected current balance {expected_total}, actual current balance is {actual_before}. "
                "Refresh stock before saving."
            )

        delta = round(new_total - actual_before, 6)
        if abs(delta) <= 1e-6:
            return {
                "warehouse": target_wh,
                "item_code": clean_item,
                "previous_qty": actual_before,
                "counted_qty": new_total,
                "delta": 0.0,
                "stock_entry": None,
                "reason": clean_reason,
            }

        if delta > 0:
            purpose = "Material Receipt"
            row = {
                "item_code": clean_item,
                "qty": delta,
                "t_warehouse": target_wh,
                "uom": "Nos",
                "stock_uom": "Nos",
                "conversion_factor": 1,
                "allow_zero_valuation_rate": 1,
            }
        else:
            purpose = "Material Issue"
            row = {
                "item_code": clean_item,
                "qty": abs(delta),
                "s_warehouse": target_wh,
                "uom": "Nos",
                "stock_uom": "Nos",
                "conversion_factor": 1,
                "allow_zero_valuation_rate": 1,
            }

        remarks = (
            f"CRM Count Correction | {target_wh} | {clean_item}: {actual_before} -> {new_total} "
            f"(delta {delta:+g}) | Reason: {clean_reason}"
        )
        se = _create_and_submit_stock_entry(
            purpose=purpose,
            items=[row],
            remarks=remarks,
        )
        return {
            "reference_doctype": "Stock Entry",
            "reference_name": se.name,
            "stock_entry": se.name,
            "warehouse": target_wh,
            "item_code": clean_item,
            "previous_qty": actual_before,
            "counted_qty": new_total,
            "delta": delta,
            "reason": clean_reason,
        }

    if idempotency_key:
        return run_idempotent(
            idempotency_key=idempotency_key,
            endpoint="miniperfumes_crm.api.stock.correct_stock_count",
            payload=payload,
            handler=_correct,
            required_permission="can_record_stock_movements",
        )
    return _correct()
