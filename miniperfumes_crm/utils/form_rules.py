from __future__ import annotations

import datetime
import hashlib
import json
from typing import Any

import frappe

# Standard mixed box capacities (Rev. 21 p. 73)
STANDARD_MIXED_BOX_RULES: dict[str, tuple[int, int]] = {
    "Pocket": (12, 12),
    "Mini": (6, 6),
}


def calculate_v2_order_totals(
    items: list[dict[str, Any]],
    *,
    fixed_discount: float = 0.0,
    percentage_discount: float = 0.0,
    physical_stands_count: int = 0,
) -> dict[str, Any]:
    """Rev. 21 pp. 6 & 10 order calculator.

    - Keeps Pocket and Mini totals strictly separate.
    - Testers are included in item quantity AND broken out separately.
    - Physical stands are counted separately.
    - Fixed discount is deducted FIRST, then percentage discount applied to remainder.
    - Zero automatic tester allowance.
    """
    fixed_disc = float(fixed_discount or 0.0)
    pct_disc = float(percentage_discount or 0.0)
    if fixed_disc < 0:
        frappe.throw("Fixed discount amount cannot be negative.")
    if pct_disc < 0 or pct_disc > 100:
        frappe.throw("Percentage discount must be between 0 and 100.")

    pocket_qty = 0.0
    mini_qty = 0.0
    total_testers = 0.0
    gross_total = 0.0

    for row in items or []:
        qty = float(row.get("qty") or 0.0)
        testers = float(row.get("tester_qty") or 0.0)
        rate = float(row.get("rate") or 0.0)
        cat = (row.get("custom_type") or row.get("item_type") or "").strip()

        if qty <= 0:
            frappe.throw(f"Item '{row.get('item_code')}' must have quantity > 0.")
        if testers < 0 or testers > qty:
            frappe.throw(f"Item '{row.get('item_code')}' testers ({testers}) must be between 0 and qty ({qty}).")
        if rate < 0:
            frappe.throw(f"Item '{row.get('item_code')}' rate cannot be negative.")

        if cat == "Pocket":
            pocket_qty += qty
        elif cat == "Mini":
            mini_qty += qty
        total_testers += testers
        gross_total += qty * rate

    gross_total = round(gross_total, 2)
    after_fixed = round(max(0.0, gross_total - fixed_disc), 2)
    pct_discount_amount = round(after_fixed * (pct_disc / 100.0), 2)
    net_total = round(max(0.0, after_fixed - pct_discount_amount), 2)

    return {
        "pocket_qty": round(pocket_qty, 6),
        "mini_qty": round(mini_qty, 6),
        "total_qty": round(pocket_qty + mini_qty, 6),
        "tester_qty": round(total_testers, 6),
        "physical_stands_count": int(physical_stands_count or 0),
        "gross_total": gross_total,
        "fixed_discount": round(fixed_disc, 2),
        "after_fixed_discount": after_fixed,
        "percentage_discount": pct_disc,
        "percentage_discount_amount": pct_discount_amount,
        "total_discount": round(gross_total - net_total, 2),
        "net_total": net_total,
    }


def validate_mixed_box(category: str, slot_a_qty: int, slot_b_qty: int) -> None:
    """Validate standard mixed box split: Pocket 12+12, Mini 6+6 (Rev. 21 p. 73)."""
    if category not in STANDARD_MIXED_BOX_RULES:
        frappe.throw(f"Invalid mixed box category '{category}'. Expected Pocket or Mini.")
    expected = STANDARD_MIXED_BOX_RULES[category]
    if (int(slot_a_qty), int(slot_b_qty)) != expected:
        frappe.throw(
            f"Standard mixed box for {category} must be {expected[0]}+{expected[1]} "
            f"(got {slot_a_qty}+{slot_b_qty})."
        )


def compute_signed_content_hash(payload: dict[str, Any]) -> str:
    """Deterministic SHA-256 of signed order/settlement/exchange contents to enforce re-signing on edits."""
    raw = json.dumps(payload, sort_keys=True, separators=(",", ":"), default=str)
    return hashlib.sha256(raw.encode("utf-8")).hexdigest()


def add_days_iso(date_str: str, days: int) -> str:
    d = datetime.date.fromisoformat(str(date_str)[:10])
    return (d + datetime.timedelta(days=int(days))).isoformat()


def validate_signature_block(
    *,
    content_hash: str,
    signed_content_hash: str | None,
    signer_role: str,
    signer_name: str,
    customer_signature: str | None,
    seller_signature: str | None,
    require_signature: bool = True,
) -> None:
    """Enforce Rev. 21 dual signature & content-change re-sign guard."""
    if not require_signature:
        return
    if signer_role not in ("Customer", "Salesperson"):
        frappe.throw("Signer role must be 'Customer' or 'Salesperson'.")
    if not (signer_name or "").strip():
        frappe.throw("Printed name (Namnförtydligande) is required before confirmation.")
    active_sig = customer_signature if signer_role == "Customer" else seller_signature
    if not (active_sig or "").strip():
        frappe.throw("Digital signature is required before confirmation.")
    if signed_content_hash and signed_content_hash != content_hash:
        frappe.throw(
            "Innehållet har ändrats efter signering. Kontrollera dokumentet och skriv under igen."
        )


def resolve_or_create_visit(
    *,
    customer: str,
    visit_mode: str = "none",
    existing_visit: str | None = None,
    visit_date: str | None = None,
    visit_time: str | None = None,
    notes: str = "",
) -> str | None:
    """Multi-form Customer Visit linking (`Koppla till besök`, Visual Ref pp. 5, 8, 10, 13)."""
    mode = (visit_mode or "none").strip().lower()
    if mode == "none":
        return None
    if mode == "existing" and existing_visit:
        if not frappe.db.exists("Customer Visit", existing_visit):
            frappe.throw(f"Linked Customer Visit '{existing_visit}' does not exist.")
        return existing_visit
    if mode == "new":
        user = getattr(getattr(frappe, "session", None), "user", None) or "Administrator"
        v = frappe.new_doc("Customer Visit")
        v.customer = customer
        v.sales_person = user
        v.visit_date = visit_date or datetime.date.today().isoformat()
        v.notes = (f"[{visit_time}] {notes}" if visit_time else notes).strip()
        v.insert(ignore_permissions=True)
        return v.name
    return None
