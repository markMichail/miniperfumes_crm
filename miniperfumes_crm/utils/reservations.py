from __future__ import annotations

from typing import Any

import frappe

ACTIVE_RESERVATION_STATUSES = ("Active", "Partially Delivered")


def get_physical_qty(item_code: str, warehouse: str) -> float:
    val = frappe.db.get_value(
        "Bin",
        {"item_code": item_code, "warehouse": warehouse},
        "actual_qty",
    )
    return float(val or 0.0)


def get_reserved_qty(
    item_code: str,
    warehouse: str,
    *,
    exclude_sales_order: str | None = None,
) -> float:
    rows = frappe.get_all(
        "CRM Stock Reservation",
        filters={
            "item_code": item_code,
            "warehouse": warehouse,
            "status": ["in", list(ACTIVE_RESERVATION_STATUSES)],
        },
        fields=["sales_order", "remaining_qty"],
    )
    total = 0.0
    for row in rows:
        if exclude_sales_order and row.get("sales_order") == exclude_sales_order:
            continue
        total += float(row.get("remaining_qty") or 0.0)
    return round(total, 6)


def get_available_qty(
    item_code: str,
    warehouse: str,
    *,
    exclude_sales_order: str | None = None,
) -> float:
    """Available = Physical Saleable Stock - Active Reservations (never negative)."""
    physical = get_physical_qty(item_code, warehouse)
    reserved = get_reserved_qty(item_code, warehouse, exclude_sales_order=exclude_sales_order)
    return max(0.0, round(physical - reserved, 6))


def get_reserved_qty_map(warehouse: str | None = None) -> dict[tuple[str, str], float]:
    filters: dict[str, Any] = {
        "status": ["in", list(ACTIVE_RESERVATION_STATUSES)],
    }
    if warehouse:
        filters["warehouse"] = warehouse

    rows = frappe.get_all(
        "CRM Stock Reservation",
        filters=filters,
        fields=["item_code", "warehouse", "remaining_qty"],
    )
    totals: dict[tuple[str, str], float] = {}
    for row in rows:
        key = (row["item_code"], row["warehouse"])
        totals[key] = round(totals.get(key, 0.0) + float(row.get("remaining_qty") or 0.0), 6)
    return totals
