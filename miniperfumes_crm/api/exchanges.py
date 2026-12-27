from __future__ import annotations

import datetime
import json
from typing import Any

import frappe

from miniperfumes_crm.api.orders import create_document_snapshot
from miniperfumes_crm.permissions.guard import require_crm_permission
from miniperfumes_crm.utils.doc_helpers import set_child_rows
from miniperfumes_crm.utils.form_rules import (
    compute_signed_content_hash,
    resolve_or_create_visit,
    validate_signature_block,
)
from miniperfumes_crm.utils.idempotency import run_idempotent
from miniperfumes_crm.utils.reservations import get_available_qty
from miniperfumes_crm.utils.warehouses import (
    COMPANY_NAME,
    MAIN_SALEABLE_WAREHOUSE,
    resolve_condition_warehouse,
)


def _parse_json(value: Any) -> Any:
    if isinstance(value, str):
        return json.loads(value)
    return value


def _today() -> str:
    utils = getattr(frappe, "utils", None)
    if utils and hasattr(utils, "today"):
        return str(utils.today())
    return datetime.date.today().isoformat()


def _resolve_item_base_category(item_code: str, provided_type: str | None) -> str:
    cat = (provided_type or frappe.db.get_value("Item", item_code, "custom_type") or "").strip()
    if cat not in ("Pocket", "Mini"):
        frappe.throw(f"Item '{item_code}' must belong to base category Pocket or Mini (got '{cat}').")
    return cat


@frappe.whitelist()
@require_crm_permission("can_create_edit_forms")
def confirm_product_exchange(
    exchange_data: dict[str, Any] | str,
    idempotency_key: str | None = None,
) -> dict[str, Any]:
    """Confirm a V2 Product Exchange (`Byte`, Rev. 21 pp. 18–20 & Visual Ref p. 13).

    - Equal quantities strictly within Pocket or within Mini (`Niche` stays inside base category).
    - Strictly ZERO monetary difference (paid replacements require a separate Sales Order).
    - Records outgoing and incoming stock legs separately; damaged returns route to per-location
      Damaged warehouse (e.g. `Bil 1 · Skadade`) and are unavailable for sale.
    """
    data = _parse_json(exchange_data) or {}

    def _confirm() -> dict[str, Any]:
        customer = (data.get("customer") or "").strip()
        if not customer or not frappe.db.exists("Customer", customer):
            frappe.throw("Valid Customer (Shop) is required for an exchange.")

        if float(data.get("monetary_difference") or 0.0) != 0.0:
            frappe.throw("Exchanges must have zero monetary difference. Paid replacements require a Sales Order.")

        out_items = data.get("outgoing_items") or []
        in_items = data.get("incoming_items") or []
        if not out_items or not in_items:
            frappe.throw("Both outgoing and incoming items are required for an exchange.")

        source_wh = (data.get("source_warehouse") or MAIN_SALEABLE_WAREHOUSE).strip()
        return_loc = (data.get("return_location") or source_wh).strip()
        exchange_date = (data.get("exchange_date") or _today())[:10]

        out_totals = {"Pocket": 0.0, "Mini": 0.0}
        in_totals = {"Pocket": 0.0, "Mini": 0.0}
        normalized_out: list[dict[str, Any]] = []
        normalized_in: list[dict[str, Any]] = []

        for row in out_items:
            ic = (row.get("item_code") or "").strip()
            qty = float(row.get("qty") or 0)
            if qty <= 0:
                frappe.throw(f"Outgoing item '{ic}' quantity must be > 0.")
            cat = _resolve_item_base_category(ic, row.get("item_type") or row.get("custom_type"))
            avail = get_available_qty(ic, source_wh)
            if qty > avail + 1e-6:
                frappe.throw(
                    f"Insufficient unreserved stock in '{source_wh}' for outgoing exchange item '{ic}' "
                    f"(requested {qty}, available {avail})."
                )
            out_totals[cat] = round(out_totals[cat] + qty, 6)
            normalized_out.append(
                {
                    "item_code": ic,
                    "item_name": row.get("item_name") or ic,
                    "item_type": cat,
                    "qty": qty,
                }
            )

        for row in in_items:
            ic = (row.get("item_code") or "").strip()
            qty = float(row.get("qty") or 0)
            if qty <= 0:
                frappe.throw(f"Incoming item '{ic}' quantity must be > 0.")
            cat = _resolve_item_base_category(ic, row.get("item_type") or row.get("custom_type"))
            in_totals[cat] = round(in_totals[cat] + qty, 6)
            normalized_in.append(
                {
                    "item_code": ic,
                    "item_name": row.get("item_name") or ic,
                    "item_type": cat,
                    "qty": qty,
                    "is_tester": 1 if int(row.get("is_tester") or 0) else 0,
                    "is_damaged": 1 if int(row.get("is_damaged") or 0) else 0,
                    "damage_reason": (row.get("damage_reason") or "").strip(),
                }
            )

        if abs(out_totals["Pocket"] - in_totals["Pocket"]) > 1e-6:
            frappe.throw(
                f"Pocket exchange quantities must match exactly (in={in_totals['Pocket']}, out={out_totals['Pocket']})."
            )
        if abs(out_totals["Mini"] - in_totals["Mini"]) > 1e-6:
            frappe.throw(
                f"Mini exchange quantities must match exactly (in={in_totals['Mini']}, out={out_totals['Mini']})."
            )

        content_hash = compute_signed_content_hash(
            {
                "form_type": "Exchange",
                "customer": customer,
                "outgoing_items": normalized_out,
                "incoming_items": normalized_in,
            }
        )
        validate_signature_block(
            content_hash=content_hash,
            signed_content_hash=data.get("signed_content_hash"),
            signer_role=data.get("signer_role") or "Customer",
            signer_name=data.get("signer_name") or "",
            customer_signature=data.get("customer_signature"),
            seller_signature=data.get("seller_signature"),
            require_signature=bool(data.get("require_signature", True)),
        )

        # Leg 1: Outgoing Stock Entry (Material Issue from source_wh)
        se_out = frappe.new_doc("Stock Entry")
        se_out.purpose = "Material Issue"
        se_out.stock_entry_type = "Material Issue"
        se_out.company = COMPANY_NAME
        se_out.remarks = f"CRM Exchange OUT to {customer}"
        set_child_rows(
            se_out,
            "items",
            [
                {
                    "item_code": r["item_code"],
                    "qty": r["qty"],
                    "s_warehouse": source_wh,
                    "uom": "Nos",
                    "stock_uom": "Nos",
                    "conversion_factor": 1,
                    "allow_zero_valuation_rate": 1,
                }
                for r in normalized_out
            ],
        )
        se_out.insert(ignore_permissions=True)
        if hasattr(se_out, "submit"):
            se_out.submit()

        # Leg 2: Incoming Stock Entry (Material Receipt routed per condition into return_loc)
        in_se_items: list[dict[str, Any]] = []
        for r in normalized_in:
            if r["is_damaged"]:
                cond = "Damaged"
            elif r["is_tester"]:
                cond = "Tester"
            else:
                cond = "Saleable"
            target_wh = resolve_condition_warehouse(return_loc, cond)
            in_se_items.append(
                {
                    "item_code": r["item_code"],
                    "qty": r["qty"],
                    "t_warehouse": target_wh,
                    "uom": "Nos",
                    "stock_uom": "Nos",
                    "conversion_factor": 1,
                    "allow_zero_valuation_rate": 1,
                }
            )

        se_in = frappe.new_doc("Stock Entry")
        se_in.purpose = "Material Receipt"
        se_in.stock_entry_type = "Material Receipt"
        se_in.company = COMPANY_NAME
        se_in.remarks = f"CRM Exchange IN from {customer} -> {return_loc}"
        set_child_rows(se_in, "items", in_se_items)
        se_in.insert(ignore_permissions=True)
        if hasattr(se_in, "submit"):
            se_in.submit()

        linked_visit = resolve_or_create_visit(
            customer=customer,
            visit_mode=data.get("visit_mode") or "none",
            existing_visit=data.get("existing_visit"),
            visit_date=data.get("visit_date") or exchange_date,
            visit_time=data.get("visit_time"),
            notes=data.get("seller_comment") or "",
        )

        company_id = frappe.db.get_value("Customer", customer, "custom_company")
        country = frappe.db.get_value("Customer", customer, "territory") or "Sweden"
        currency = "DKK" if country == "Denmark" else "SEK"
        language = "DA" if country == "Denmark" else "SV"

        exch = frappe.new_doc("Product Exchange")
        exch.customer = customer
        exch.company = company_id
        exch.exchange_date = exchange_date
        exch.source_warehouse = source_wh
        exch.return_location = return_loc
        exch.linked_visit = linked_visit
        exch.outgoing_stock_entry = se_out.name
        exch.incoming_stock_entry = se_in.name
        exch.monetary_difference = 0.0
        exch.status = "Confirmed"
        exch.seller_comment = data.get("seller_comment") or ""
        set_child_rows(exch, "outgoing_items", normalized_out)
        set_child_rows(exch, "incoming_items", normalized_in)
        exch.insert(ignore_permissions=True)

        snap = create_document_snapshot(
            form_type="Exchange",
            source_doctype="Product Exchange",
            source_name=exch.name,
            revision_number=1,
            customer=customer,
            company=company_id,
            language=language,
            currency=currency,
            signer_role=data.get("signer_role") or "Customer",
            signer_name=data.get("signer_name") or "",
            customer_signature=data.get("customer_signature"),
            seller_signature=data.get("seller_signature"),
            content_hash=content_hash,
            snapshot_payload={
                "exchange_name": exch.name,
                "customer": customer,
                "exchange_date": exchange_date,
                "outgoing_items": normalized_out,
                "incoming_items": normalized_in,
                "monetary_difference": 0.0,
            },
        )
        frappe.db.set_value("Product Exchange", exch.name, "snapshot_ref", snap.name)

        return {
            "reference_doctype": "Product Exchange",
            "reference_name": exch.name,
            "exchange": exch.name,
            "monetary_difference": 0.0,
            "outgoing_stock_entry": se_out.name,
            "incoming_stock_entry": se_in.name,
            "snapshot": snap.name,
            "linked_visit": linked_visit,
        }

    if idempotency_key:
        return run_idempotent(
            idempotency_key=idempotency_key,
            endpoint="miniperfumes_crm.api.exchanges.confirm_product_exchange",
            payload=data,
            handler=_confirm,
            required_permission="can_create_edit_forms",
        )
    return _confirm()
