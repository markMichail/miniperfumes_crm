from __future__ import annotations

from typing import Any

import frappe

# Rev. 21 p. 52 standard capacities: (saleable_qty, tester_qty) -> matches existing total_capacity
STANDARD_STAND_CAPACITIES: dict[str, tuple[int, int]] = {
    "Pocket Small Stand": (42, 6),   # 48 total (6 slots x 8)
    "Pocket Large Stand": (63, 9),   # 72 total (9 slots x 8)
    "Mini Small Stand": (30, 6),     # 36 total (6 slots x 6)
    "Mini Large Stand": (45, 9),     # 54 total (9 slots x 6)
    "Pocket Box": (24, 0),           # 24 total (2 slots x 12)
    "Mini Box": (12, 0),             # 12 total (2 slots x 6)
}


def validate_container_template_split(doc: Any, method: str | None = None) -> None:
    """Validate additive saleable + tester split without modifying legacy capacity fields."""
    slots = int(doc.get("slots") or 0)
    slot_size = int(doc.get("slot_size") or 0)
    total_capacity = int(doc.get("total_capacity") or (slots * slot_size))

    saleable = int(doc.get("custom_saleable_qty") or 0)
    testers = int(doc.get("custom_tester_qty") or 0)

    if saleable < 0 or testers < 0:
        frappe.throw("Saleable quantity and tester quantity must be non-negative.")

    # Only enforce sum when either additive split field has been populated
    if (saleable > 0 or testers > 0) and (saleable + testers != total_capacity):
        frappe.throw(
            f"Container Template '{doc.name}': Saleable ({saleable}) + Testers ({testers}) "
            f"must equal total capacity ({total_capacity})."
        )

    for field in ("custom_stand_value_sek", "custom_stand_value_dkk"):
        if float(doc.get(field) or 0) < 0:
            frappe.throw(f"Physical stand value ({field}) cannot be negative.")


def seed_standard_stand_capacities(dry_run: bool = True) -> dict[str, Any]:
    """Safely populate Rev. 21 saleable+tester splits on existing `Container Template` rows
    without touching `slots`, `slot_size`, `total_capacity`, or `item_type`."""
    planned: list[dict[str, Any]] = []
    for tpl_name, (saleable, testers) in STANDARD_STAND_CAPACITIES.items():
        if not frappe.db.exists("Container Template", tpl_name):
            continue
        total = int(frappe.db.get_value("Container Template", tpl_name, "total_capacity") or 0)
        if total != saleable + testers:
            continue
        planned.append(
            {
                "template": tpl_name,
                "total_capacity": total,
                "custom_saleable_qty": saleable,
                "custom_tester_qty": testers,
            }
        )
        if not dry_run:
            frappe.db.set_value(
                "Container Template",
                tpl_name,
                {
                    "custom_saleable_qty": saleable,
                    "custom_tester_qty": testers,
                },
                update_modified=False,
            )

    return {"dry_run": dry_run, "templates": planned}
