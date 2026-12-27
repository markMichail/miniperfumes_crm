from __future__ import annotations

from typing import Any

import frappe

V2_GUARD_MARKER = "# miniperfumes_crm v2 guard"
V2_GUARD_SNIPPET = (
    "# miniperfumes_crm v2 guard (non-breaking)\n"
    'if doc.get("custom_crm_version") == "v2":\n'
    "    return\n\n"
)

CONFLICTING_LEGACY_SCRIPTS: tuple[str, ...] = (
    "Perfume Sales Order Business Rules",
    "Perfume Sales Order Submit Gate",
    "Sales Order Auto Submit for Sellers",
    "Sales Order Auto Create Delivery Note on Submit",
    "Sales Order Auto Receive Van Return on Submit",
    "Sales Order Submit Email Handler",
    "Van Stock Fulfillment Check",
    "Delivery Note Submit Email Handler",
)


def apply_v2_legacy_script_guards(dry_run: bool = True) -> dict[str, Any]:
    """Safely prepend a 2-line `custom_crm_version == 'v2'` early-return guard to
    legacy Server Scripts so legacy Desk orders remain 100% untouched while V2 orders
    run exclusively through `miniperfumes_crm`."""
    planned: list[str] = []
    already_guarded: list[str] = []
    missing: list[str] = []

    for script_name in CONFLICTING_LEGACY_SCRIPTS:
        if not frappe.db.exists("Server Script", script_name):
            missing.append(script_name)
            continue
        body = frappe.db.get_value("Server Script", script_name, "script") or ""
        if V2_GUARD_MARKER in body:
            already_guarded.append(script_name)
            continue
        planned.append(script_name)
        if not dry_run:
            frappe.db.set_value("Server Script", script_name, "script", V2_GUARD_SNIPPET + body)

    return {
        "dry_run": dry_run,
        "to_guard": planned,
        "already_guarded": already_guarded,
        "missing": missing,
    }
