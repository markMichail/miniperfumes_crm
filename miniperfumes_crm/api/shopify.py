from __future__ import annotations

import json
from typing import Any

import frappe

from miniperfumes_crm.permissions.guard import require_crm_permission
from miniperfumes_crm.utils.reservations import get_reserved_qty_map
from miniperfumes_crm.utils.warehouses import MAIN_SALEABLE_WAREHOUSE


def is_shopify_sync_enabled() -> bool:
    """Live external Shopify push stays disabled until explicitly opted in via site_config."""
    try:
        return int((getattr(frappe, "conf", None) or {}).get("enable_crm_shopify_sync") or 0) == 1
    except (TypeError, ValueError):
        return False


def compute_shopify_available_stock(item_codes: list[str] | None = None) -> dict[str, Any]:
    """Authoritative online saleable availability for Shopify (Rev. 21 p. 40).

    Includes ONLY `Main warehouse - LV` Saleable physical stock minus active reservations
    on `Main warehouse - LV`. Strictly excludes Vans, Trials (`On Trial - LV`),
    Testers (`* - Testers - LV`), Damaged (`* - Damaged - LV`), and `Goods In Transit - LV`.
    """
    bin_filters: dict[str, Any] = {"warehouse": MAIN_SALEABLE_WAREHOUSE}
    if item_codes:
        bin_filters["item_code"] = ["in", list(item_codes)]

    bins = {
        b["item_code"]: float(b.get("actual_qty") or 0.0)
        for b in frappe.get_all("Bin", filters=bin_filters, fields=["item_code", "actual_qty"])
    }
    reserved_map = get_reserved_qty_map(warehouse=MAIN_SALEABLE_WAREHOUSE)

    codes = list(item_codes) if item_codes else sorted(set(bins.keys()) | {ic for (ic, _) in reserved_map.keys()})
    items: list[dict[str, Any]] = []
    for code in codes:
        physical = bins.get(code, 0.0)
        reserved = reserved_map.get((code, MAIN_SALEABLE_WAREHOUSE), 0.0)
        online_available = max(0.0, round(physical - reserved, 6))
        items.append(
            {
                "item_code": code,
                "warehouse": MAIN_SALEABLE_WAREHOUSE,
                "physical_saleable_qty": physical,
                "reserved_qty": reserved,
                "shopify_available_qty": online_available,
            }
        )

    return {
        "warehouse": MAIN_SALEABLE_WAREHOUSE,
        "live_push_enabled": is_shopify_sync_enabled(),
        "items": items,
    }


@frappe.whitelist()
@require_crm_permission(
    "can_view_stock",
    "can_edit_products_prices_presets",
    "can_manage_settings",
    require_all=False,
)
def get_shopify_available_stock(item_codes: list[str] | str | None = None) -> dict[str, Any]:
    if isinstance(item_codes, str):
        item_codes = json.loads(item_codes)
    return compute_shopify_available_stock(item_codes=item_codes)
