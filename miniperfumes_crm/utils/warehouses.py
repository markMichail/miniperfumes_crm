from __future__ import annotations

from typing import Any

import frappe

COMPANY_NAME = "lavendria AB"
COMPANY_ABBR = "LV"
PARENT_WAREHOUSE = "All Warehouses - LV"

MAIN_SALEABLE_WAREHOUSE = "Main warehouse - LV"
GOODS_IN_TRANSIT_WAREHOUSE = "Goods In Transit - LV"
ON_TRIAL_WAREHOUSE = "On Trial - LV"

PHYSICAL_LOCATIONS: tuple[str, ...] = (
    "Main warehouse - LV",
    "Van - Sales 1 - LV",
    "Van - Sales 2 - LV",
    "Van - Sales 3 - LV",
    "Van - Sales 4 - LV",
)

VALID_CONDITIONS: tuple[str, ...] = (
    "Saleable",
    "Tester",
    "Damaged",
    "Transit",
    "Trial",
)


def _strip_company_suffix(warehouse_name: str) -> str:
    suffix = f" - {COMPANY_ABBR}"
    if warehouse_name.endswith(suffix):
        return warehouse_name[: -len(suffix)]
    return warehouse_name


def resolve_condition_warehouse(location: str | None, condition: str = "Saleable") -> str:
    """Resolve `(physical_location, condition)` to its canonical ERPNext Warehouse name.

    Examples:
      ("Main warehouse - LV", "Saleable") -> "Main warehouse - LV"
      ("Main warehouse - LV", "Tester")   -> "Main warehouse - Testers - LV"
      ("Main warehouse - LV", "Damaged")  -> "Main warehouse - Damaged - LV"
      ("Van - Sales 1 - LV", "Damaged")   -> "Van - Sales 1 - Damaged - LV"  (Bil 1 · Skadade)
      (any, "Transit")                    -> "Goods In Transit - LV"
      (any, "Trial")                      -> "On Trial - LV"
    """
    cond = (condition or "Saleable").strip()
    if cond not in VALID_CONDITIONS:
        frappe.throw(f"Invalid stock condition '{cond}'. Expected one of: {', '.join(VALID_CONDITIONS)}.")

    if cond == "Transit":
        return GOODS_IN_TRANSIT_WAREHOUSE
    if cond == "Trial":
        return ON_TRIAL_WAREHOUSE

    loc = (location or MAIN_SALEABLE_WAREHOUSE).strip()
    if cond == "Saleable":
        return loc

    base = _strip_company_suffix(loc)
    if cond == "Tester":
        return f"{base} - Testers - {COMPANY_ABBR}"
    if cond == "Damaged":
        return f"{base} - Damaged - {COMPANY_ABBR}"

    return loc


def list_all_condition_warehouses_spec() -> list[dict[str, str]]:
    """Return the complete list of additive condition/lifecycle warehouses to provision."""
    specs: list[dict[str, str]] = []
    for loc in PHYSICAL_LOCATIONS:
        base = _strip_company_suffix(loc)
        specs.append(
            {
                "name": f"{base} - Testers - {COMPANY_ABBR}",
                "warehouse_name": f"{base} - Testers",
                "location": loc,
                "condition": "Tester",
            }
        )
        specs.append(
            {
                "name": f"{base} - Damaged - {COMPANY_ABBR}",
                "warehouse_name": f"{base} - Damaged",
                "location": loc,
                "condition": "Damaged",
            }
        )
    specs.append(
        {
            "name": GOODS_IN_TRANSIT_WAREHOUSE,
            "warehouse_name": "Goods In Transit",
            "location": GOODS_IN_TRANSIT_WAREHOUSE,
            "condition": "Transit",
        }
    )
    specs.append(
        {
            "name": ON_TRIAL_WAREHOUSE,
            "warehouse_name": "On Trial",
            "location": ON_TRIAL_WAREHOUSE,
            "condition": "Trial",
        }
    )
    return specs


def setup_condition_warehouses(dry_run: bool = True) -> dict[str, Any]:
    """Reversible, dry-run-first helper creating additive condition/lifecycle warehouses
    under `All Warehouses - LV` without altering existing Saleable warehouses."""
    specs = list_all_condition_warehouses_spec()
    missing: list[dict[str, str]] = []
    already_existing: list[str] = []

    for spec in specs:
        if frappe.db.exists("Warehouse", spec["name"]):
            already_existing.append(spec["name"])
        else:
            missing.append(spec)

    if dry_run:
        return {
            "dry_run": True,
            "to_create": missing,
            "already_existing": already_existing,
        }

    created: list[str] = []
    for spec in missing:
        wh = frappe.new_doc("Warehouse")
        wh.warehouse_name = spec["warehouse_name"]
        wh.company = COMPANY_NAME
        wh.parent_warehouse = PARENT_WAREHOUSE
        wh.is_group = 0
        wh.insert(ignore_permissions=True)
        created.append(wh.name)

    return {
        "dry_run": False,
        "created": created,
        "already_existing": already_existing,
    }
