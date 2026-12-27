from __future__ import annotations

import datetime
import json
from typing import Any

import frappe

from miniperfumes_crm.api.deliveries import get_settleable_trial_qty
from miniperfumes_crm.api.orders import create_document_snapshot
from miniperfumes_crm.permissions.guard import require_crm_permission
from miniperfumes_crm.utils.doc_helpers import set_child_rows
from miniperfumes_crm.utils.form_rules import (
    add_days_iso,
    compute_signed_content_hash,
    resolve_or_create_visit,
    validate_signature_block,
)
from miniperfumes_crm.utils.idempotency import run_idempotent
from miniperfumes_crm.utils.warehouses import (
    COMPANY_NAME,
    MAIN_SALEABLE_WAREHOUSE,
    ON_TRIAL_WAREHOUSE,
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


def _get_previously_settled_map(trial_order: str) -> dict[str, float]:
    """Sum quantities already permanently accounted for in prior settlements (never double-charge!)."""
    prior_settlements = frappe.get_all(
        "CRM Trial Settlement",
        filters={"trial_order": trial_order, "status": ["in", ["Confirmed", "Amended"]]},
        fields=["name"],
    )
    totals: dict[str, float] = {}
    for row in prior_settlements:
        doc = frappe.get_doc("CRM Trial Settlement", row["name"])
        for it in doc.get("items") or []:
            ic = it.get("item_code")
            accounted = (
                float(it.get("qty_sold_retained") or 0)
                + float(it.get("qty_returned_saleable") or 0)
                + float(it.get("qty_returned_testers") or 0)
                + float(it.get("qty_damaged_return") or 0)
                + float(it.get("qty_missing") or 0)
            )
            totals[ic] = round(totals.get(ic, 0.0) + accounted, 6)
    return totals


def _get_original_net_unit_rates(trial_order: str) -> dict[str, float]:
    """Preserve original net unit prices and allocated discounts from the signed Trial Order snapshot."""
    snaps = frappe.get_all(
        "Document Snapshot",
        filters={"source_name": trial_order},
        fields=["name"],
        order_by="revision_number desc",
        limit_page_length=1,
    )
    if not snaps:
        return {}
    snap = frappe.get_doc("Document Snapshot", snaps[0]["name"])
    payload = json.loads(snap.get("snapshot_json") or "{}")
    totals = payload.get("totals") or {}
    gross = float(totals.get("gross_total") or 0.0)
    net = float(totals.get("net_total") or 0.0)
    discount_factor = (net / gross) if gross > 0 else 1.0

    rates: dict[str, float] = {}
    for row in payload.get("items") or []:
        ic = row["item_code"]
        raw_rate = float(row.get("rate") or 0.0)
        rates[ic] = round(raw_rate * discount_factor, 4)
    return rates


@frappe.whitelist()
@require_crm_permission("can_create_edit_forms")
def confirm_trial_settlement(
    settlement_data: dict[str, Any] | str,
    idempotency_key: str | None = None,
) -> dict[str, Any]:
    """Confirm a V2 Trial Settlement (`Provavstämning`, Rev. 21 pp. 13–17 & Visual Ref p. 10).

    - Strictly enforces Shop Receipt Gate: only goods confirmed received by the shop may be settled.
    - Supports partial / per-stand settlement leaving other stands open with their original end date.
    - Reconciles all 6 buckets: sold/retained, returned saleable, returned testers, damaged, missing, remaining.
    - Preserves original net prices & allocated discounts; never charges any piece twice.
    - Creates 1 Net-10 internal billing record if chargeable total > 0.
    - Blocks refill lines (refill must be a separate Sales Order).
    """
    data = _parse_json(settlement_data) or {}

    def _confirm() -> dict[str, Any]:
        if data.get("refill_items"):
            frappe.throw(
                "Refill items cannot be included in a Trial Settlement. "
                "Settle the stand first, then create a separate Sales Order for the refill."
            )

        trial_order = (data.get("trial_order") or "").strip()
        customer = (data.get("customer") or "").strip()
        if not trial_order or not customer:
            frappe.throw("Both trial_order and customer are required.")

        items = data.get("items") or []
        if not items:
            frappe.throw("At least one item row is required to settle a trial.")

        # Shop Receipt Gate (BUILD GAP p. 88)
        settleable_map = get_settleable_trial_qty(trial_order)
        if not settleable_map:
            frappe.throw(
                f"Trial order '{trial_order}' has no confirmed shop-received quantities yet. "
                "Dispatch to transit alone is insufficient; confirm shop receipt before settling."
            )

        prev_settled_map = _get_previously_settled_map(trial_order)
        orig_rates = _get_original_net_unit_rates(trial_order)

        settlement_date = (data.get("settlement_date") or _today())[:10]
        return_location = (data.get("return_location") or MAIN_SALEABLE_WAREHOUSE).strip()
        currency = data.get("currency") or "SEK"
        language = "DA" if currency == "DKK" else "SV"

        reconciled_rows: list[dict[str, Any]] = []
        return_transfers: list[dict[str, Any]] = []
        chargeable_total = 0.0

        for idx, row in enumerate(items, 1):
            ic = (row.get("item_code") or "").strip()
            received_qty = float((settleable_map.get(ic) or {}).get("received_qty") or 0.0)
            prev_settled = float(prev_settled_map.get(ic) or 0.0)
            available_to_reconcile = round(received_qty - prev_settled, 6)

            if available_to_reconcile <= 0:
                frappe.throw(
                    f"Row {idx} ({ic}): no remaining received trial quantity available to settle "
                    f"(received={received_qty}, previously_settled={prev_settled})."
                )

            sold = float(row.get("qty_sold_retained") or 0.0)
            ret_sale = float(row.get("qty_returned_saleable") or 0.0)
            ret_test = float(row.get("qty_returned_testers") or 0.0)
            damaged = float(row.get("qty_damaged_return") or 0.0)
            missing = float(row.get("qty_missing") or 0.0)
            remaining = float(row.get("qty_remaining_on_trial") or 0.0)

            for lbl, val in (
                ("sold/retained", sold),
                ("returned saleable", ret_sale),
                ("returned testers", ret_test),
                ("damaged return", damaged),
                ("missing", missing),
                ("remaining", remaining),
            ):
                if val < 0:
                    frappe.throw(f"Row {idx} ({ic}): {lbl} cannot be negative.")

            accounted_now = round(sold + ret_sale + ret_test + damaged + missing + remaining, 6)
            if abs(accounted_now - available_to_reconcile) > 1e-6:
                frappe.throw(
                    f"Row {idx} ({ic}): reconciled sum ({accounted_now}) must equal "
                    f"remaining received trial qty ({available_to_reconcile})."
                )

            unit_rate = float(orig_rates.get(ic, row.get("original_net_unit_rate") or 0.0))
            line_chargeable = round((sold + missing) * unit_rate, 2)
            chargeable_total = round(chargeable_total + line_chargeable, 2)

            reconciled_rows.append(
                {
                    "item_code": ic,
                    "item_name": row.get("item_name") or ic,
                    "item_type": row.get("item_type") or "",
                    "stand_custody": row.get("stand_custody") or None,
                    "received_qty": received_qty,
                    "previously_settled_qty": prev_settled,
                    "qty_sold_retained": sold,
                    "qty_returned_saleable": ret_sale,
                    "qty_returned_testers": ret_test,
                    "qty_damaged_return": damaged,
                    "qty_missing": missing,
                    "qty_remaining_on_trial": remaining,
                    "original_net_unit_rate": unit_rate,
                    "chargeable_amount": line_chargeable,
                }
            )

            # Route returns per condition out of On Trial - LV into return_location
            if ret_sale > 0:
                return_transfers.append(
                    {
                        "item_code": ic,
                        "qty": ret_sale,
                        "s_warehouse": ON_TRIAL_WAREHOUSE,
                        "t_warehouse": resolve_condition_warehouse(return_location, "Saleable"),
                        "uom": "Nos",
                        "stock_uom": "Nos",
                        "conversion_factor": 1,
                        "allow_zero_valuation_rate": 1,
                    }
                )
            if ret_test > 0:
                return_transfers.append(
                    {
                        "item_code": ic,
                        "qty": ret_test,
                        "s_warehouse": ON_TRIAL_WAREHOUSE,
                        "t_warehouse": resolve_condition_warehouse(return_location, "Tester"),
                        "uom": "Nos",
                        "stock_uom": "Nos",
                        "conversion_factor": 1,
                        "allow_zero_valuation_rate": 1,
                    }
                )
            if damaged > 0:
                return_transfers.append(
                    {
                        "item_code": ic,
                        "qty": damaged,
                        "s_warehouse": ON_TRIAL_WAREHOUSE,
                        "t_warehouse": resolve_condition_warehouse(return_location, "Damaged"),
                        "uom": "Nos",
                        "stock_uom": "Nos",
                        "conversion_factor": 1,
                        "allow_zero_valuation_rate": 1,
                    }
                )

        # Signature & content-hash validation
        content_hash = compute_signed_content_hash(
            {
                "form_type": "Trial Settlement",
                "trial_order": trial_order,
                "customer": customer,
                "items": reconciled_rows,
                "chargeable_net_total": chargeable_total,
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

        # Consume sold/missing from On Trial - LV via Material Issue
        consumed_rows = [
            {
                "item_code": r["item_code"],
                "qty": round(r["qty_sold_retained"] + r["qty_missing"], 6),
                "s_warehouse": ON_TRIAL_WAREHOUSE,
                "uom": "Nos",
                "stock_uom": "Nos",
                "conversion_factor": 1,
                "allow_zero_valuation_rate": 1,
            }
            for r in reconciled_rows
            if (r["qty_sold_retained"] + r["qty_missing"]) > 0
        ]
        if consumed_rows:
            se_out = frappe.new_doc("Stock Entry")
            se_out.purpose = "Material Issue"
            se_out.stock_entry_type = "Material Issue"
            se_out.company = COMPANY_NAME
            se_out.remarks = f"CRM Trial Settlement sold/missing consumption ({trial_order})"
            set_child_rows(se_out, "items", consumed_rows)
            se_out.insert(ignore_permissions=True)
            if hasattr(se_out, "submit"):
                se_out.submit()

        return_se_name = None
        if return_transfers:
            se_ret = frappe.new_doc("Stock Entry")
            se_ret.purpose = "Material Transfer"
            se_ret.stock_entry_type = "Material Transfer"
            se_ret.company = COMPANY_NAME
            se_ret.remarks = f"CRM Trial Settlement returns ({trial_order}) -> {return_location}"
            set_child_rows(se_ret, "items", return_transfers)
            se_ret.insert(ignore_permissions=True)
            if hasattr(se_ret, "submit"):
                se_ret.submit()
            return_se_name = se_ret.name

        linked_visit = resolve_or_create_visit(
            customer=customer,
            visit_mode=data.get("visit_mode") or "none",
            existing_visit=data.get("existing_visit"),
            visit_date=data.get("visit_date") or settlement_date,
            visit_time=data.get("visit_time"),
            notes=data.get("seller_comment") or "",
        )

        company_id = frappe.db.get_value("Customer", customer, "custom_company")

        # Create CRM Trial Settlement document
        tset = frappe.new_doc("CRM Trial Settlement")
        tset.trial_order = trial_order
        tset.customer = customer
        tset.company = company_id
        tset.currency = currency
        tset.settlement_date = settlement_date
        tset.return_location = return_location
        tset.linked_visit = linked_visit
        tset.return_stock_entry = return_se_name
        tset.revision_number = 1
        tset.status = "Confirmed"
        tset.chargeable_net_total = chargeable_total
        tset.seller_comment = data.get("seller_comment") or ""
        set_child_rows(tset, "items", reconciled_rows)
        tset.insert(ignore_permissions=True)

        # Partial Trial Settlement: update ONLY explicitly settled stands (other stands stay On Trial!)
        settled_stand_ids = data.get("settled_stands") or []
        for st_entry in settled_stand_ids:
            if isinstance(st_entry, str):
                stand_id, new_status = st_entry, "Settled - Owned"
            else:
                stand_id = st_entry["stand_custody"]
                new_status = st_entry.get("custody_status") or "Settled - Owned"
            if frappe.db.exists("Customer Stand Custody", stand_id):
                frappe.db.set_value(
                    "Customer Stand Custody",
                    stand_id,
                    {"custody_status": new_status, "linked_settlement": tset.name},
                )

        # Chargeable settlement uses Net 10 days from invoice date (Rev. 21 p. 13)
        billing_name = None
        if chargeable_total > 0:
            terms = int(
                frappe.db.get_single_value("MiniPerfumes Settings", "default_settlement_payment_days")
                or 10
            )
            bill = frappe.new_doc("CRM Billing Record")
            bill.source_doctype = "CRM Trial Settlement"
            bill.source_name = tset.name
            bill.customer = customer
            bill.company = company_id
            bill.currency = currency
            bill.net_total = chargeable_total
            bill.invoice_date = settlement_date
            bill.payment_terms_days = terms
            bill.due_date = add_days_iso(settlement_date, terms)
            bill.payment_status = "Unpaid"
            bill.paid_amount = 0.0
            bill.insert(ignore_permissions=True)
            billing_name = bill.name
            frappe.db.set_value("CRM Trial Settlement", tset.name, "billing_record", billing_name)

        snap = create_document_snapshot(
            form_type="Trial Settlement",
            source_doctype="CRM Trial Settlement",
            source_name=tset.name,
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
                "settlement_name": tset.name,
                "trial_order": trial_order,
                "customer": customer,
                "settlement_date": settlement_date,
                "currency": currency,
                "chargeable_net_total": chargeable_total,
                "items": reconciled_rows,
                "billing_record": billing_name,
                "settled_stands": settled_stand_ids,
            },
        )
        frappe.db.set_value("CRM Trial Settlement", tset.name, "snapshot_ref", snap.name)

        return {
            "reference_doctype": "CRM Trial Settlement",
            "reference_name": tset.name,
            "settlement": tset.name,
            "trial_order": trial_order,
            "chargeable_net_total": chargeable_total,
            "billing_record": billing_name,
            "return_stock_entry": return_se_name,
            "snapshot": snap.name,
            "linked_visit": linked_visit,
        }

    if idempotency_key:
        return run_idempotent(
            idempotency_key=idempotency_key,
            endpoint="miniperfumes_crm.api.settlements.confirm_trial_settlement",
            payload=data,
            handler=_confirm,
            required_permission="can_create_edit_forms",
        )
    return _confirm()
