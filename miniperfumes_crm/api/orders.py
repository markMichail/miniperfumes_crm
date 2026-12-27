from __future__ import annotations

import datetime
import json
from typing import Any

import frappe

from miniperfumes_crm.api.deliveries import dispatch_order, reserve_order_stock
from miniperfumes_crm.miniperfumes_crm.doctype.miniperfumes_settings.miniperfumes_settings import (
    parse_allowed_trial_days,
)
from miniperfumes_crm.permissions.guard import require_crm_permission
from miniperfumes_crm.utils.doc_helpers import set_child_rows
from miniperfumes_crm.utils.form_rules import (
    add_days_iso,
    calculate_v2_order_totals,
    compute_signed_content_hash,
    resolve_or_create_visit,
    validate_signature_block,
)
from miniperfumes_crm.utils.idempotency import run_idempotent
from miniperfumes_crm.utils.warehouses import COMPANY_NAME, MAIN_SALEABLE_WAREHOUSE


def _parse_json(value: Any) -> Any:
    if isinstance(value, str):
        return json.loads(value)
    return value


def _today() -> str:
    utils = getattr(frappe, "utils", None)
    if utils and hasattr(utils, "today"):
        return str(utils.today())
    return datetime.date.today().isoformat()


def _now() -> str:
    utils = getattr(frappe, "utils", None)
    if utils and hasattr(utils, "now_datetime"):
        return str(utils.now_datetime())
    return datetime.datetime.now().strftime("%Y-%m-%d %H:%M:%S")


def _freeze_customer_snapshot(customer_name: str) -> tuple[dict[str, Any], dict[str, Any] | None]:
    shop = frappe.get_doc("Customer", customer_name).as_dict()
    comp_id = shop.get("custom_company")
    company = frappe.get_doc("Customer Company", comp_id).as_dict() if comp_id and frappe.db.exists("Customer Company", comp_id) else None
    return shop, company


def create_document_snapshot(
    *,
    form_type: str,
    source_doctype: str,
    source_name: str,
    revision_number: int,
    customer: str,
    company: str | None,
    language: str,
    currency: str,
    signer_role: str,
    signer_name: str,
    customer_signature: str | None,
    seller_signature: str | None,
    content_hash: str,
    snapshot_payload: dict[str, Any],
    amended_from_snapshot: str | None = None,
    amendment_reason: str = "",
) -> Any:
    user = getattr(getattr(frappe, "session", None), "user", None) or "Administrator"
    snap = frappe.new_doc("Document Snapshot")
    snap.form_type = form_type
    snap.source_doctype = source_doctype
    snap.source_name = source_name
    snap.revision_number = int(revision_number)
    snap.amended_from_snapshot = amended_from_snapshot
    snap.amendment_reason = amendment_reason
    snap.customer = customer
    snap.company = company
    snap.language = language or "SV"
    snap.currency = currency or "SEK"
    snap.confirmed_by = user
    snap.confirmed_at = _now()
    snap.signer_role = signer_role
    snap.signer_name = signer_name
    snap.customer_signature = customer_signature or ""
    snap.seller_signature = seller_signature or ""
    snap.content_hash = content_hash
    snap.snapshot_json = json.dumps(snapshot_payload, ensure_ascii=False, default=str)
    snap.insert(ignore_permissions=True)
    return snap


def _confirm_order_core(
    *,
    is_trial: bool,
    order_data: dict[str, Any],
) -> dict[str, Any]:
    customer = (order_data.get("customer") or "").strip()
    if not customer or not frappe.db.exists("Customer", customer):
        frappe.throw(f"Valid Customer (Shop) is required (got '{customer}').")

    items = order_data.get("items") or []
    if not items:
        frappe.throw("At least one item is required to confirm an order.")

    stands = order_data.get("stands") or []
    signed_date = (order_data.get("signed_date") or _today())[:10]
    source_wh = (order_data.get("source_warehouse") or MAIN_SALEABLE_WAREHOUSE).strip()
    raw_delivery = (order_data.get("delivery_method") or "Levererat på plats").strip()
    delivery_method = (
        "Levererat på plats"
        if raw_delivery in ("Levererat på plats", "Levereras direkt")
        else ("Levereras senare" if raw_delivery == "Levereras senare" else "Skickas med frakt")
    )
    is_on_spot = delivery_method == "Levererat på plats"

    shop_snap, comp_snap = _freeze_customer_snapshot(customer)
    country = (comp_snap or {}).get("country") or shop_snap.get("territory") or "Sweden"
    currency = "DKK" if country == "Denmark" else "SEK"
    language = "DA" if country == "Denmark" else "SV"
    price_list = "Standard Selling - DKK" if currency == "DKK" else "Standard Selling"

    trial_days = 0
    trial_end_date = None
    if is_trial:
        raw_allowed = frappe.db.get_single_value("MiniPerfumes Settings", "allowed_trial_days") or "30,60"
        allowed_days = parse_allowed_trial_days(raw_allowed)
        trial_days = int(order_data.get("trial_days") or allowed_days[0])
        if trial_days not in allowed_days:
            frappe.throw(
                f"Trial duration {trial_days} days is not approved. Allowed durations: {allowed_days}."
            )
        # Rev. 21 p. 6: Trial clock starts strictly on signed order date, never delivery date
        trial_end_date = add_days_iso(signed_date, trial_days)

    totals = calculate_v2_order_totals(
        items,
        fixed_discount=float(order_data.get("fixed_discount") or 0.0),
        percentage_discount=float(order_data.get("percentage_discount") or 0.0),
        physical_stands_count=len(stands) if stands else int(order_data.get("physical_stands_count") or 0),
    )

    hash_payload = {
        "form_type": "Trial Order" if is_trial else "Sales Order",
        "customer": customer,
        "currency": currency,
        "trial_days": trial_days,
        "items": [
            {
                "item_code": r["item_code"],
                "qty": float(r["qty"]),
                "tester_qty": float(r.get("tester_qty") or 0),
                "rate": float(r.get("rate") or 0),
            }
            for r in items
        ],
        "fixed_discount": totals["fixed_discount"],
        "percentage_discount": totals["percentage_discount"],
    }
    content_hash = compute_signed_content_hash(hash_payload)

    validate_signature_block(
        content_hash=content_hash,
        signed_content_hash=order_data.get("signed_content_hash"),
        signer_role=order_data.get("signer_role") or "Customer",
        signer_name=order_data.get("signer_name") or "",
        customer_signature=order_data.get("customer_signature"),
        seller_signature=order_data.get("seller_signature"),
        require_signature=bool(order_data.get("require_signature", True)),
    )

    # Link or create Customer Visit on confirmation (`Koppla till besök`)
    linked_visit = resolve_or_create_visit(
        customer=customer,
        visit_mode=order_data.get("visit_mode") or "none",
        existing_visit=order_data.get("existing_visit"),
        visit_date=order_data.get("visit_date") or signed_date,
        visit_time=order_data.get("visit_time"),
        notes=order_data.get("seller_comment") or "",
    )

    # Create ERPNext Sales Order tagged strictly as v2 (bypassing legacy scripts)
    so = frappe.new_doc("Sales Order")
    so.customer = customer
    so.company = COMPANY_NAME
    so.transaction_date = signed_date
    so.delivery_date = signed_date
    so.currency = currency
    so.selling_price_list = price_list
    if currency != "SEK":
        so.conversion_rate = float(order_data.get("conversion_rate") or 1.0)
        so.plc_conversion_rate = float(order_data.get("conversion_rate") or 1.0)
    so.set_warehouse = source_wh
    so.custom_crm_version = "v2"
    so.custom_approval_status = "Approved"
    so.custom_order_type = "Test order" if is_trial else "Direct sales order"
    so.naming_series = "TMP.YY.MM.DD.##" if is_trial else "MPS.YY.MM.DD.##"
    so.custom_delivery_method = delivery_method
    so.custom_discount_amount = totals["fixed_discount"]
    pct_int = int(round(totals["percentage_discount"]))
    so.custom_discount_percentage = f"{pct_int}%" if pct_int in (0, 5, 10) else "0%"
    so.apply_discount_on = "Net Total"
    so.discount_amount = totals["total_discount"]
    so.net_total = totals["net_total"]
    so.grand_total = totals["net_total"]
    so.custom_linked_visit = linked_visit
    so.custom_signer_name = order_data.get("signer_name") or ""
    so.custom_seller_comment = order_data.get("seller_comment") or ""
    set_child_rows(
        so,
        "items",
        [
            {
                "item_code": r["item_code"],
                "item_name": r.get("item_name") or r["item_code"],
                "qty": float(r["qty"]),
                "rate": float(r.get("rate") or 0),
                "warehouse": source_wh,
                "uom": "Nos",
                "stock_uom": "Nos",
                "conversion_factor": 1,
            }
            for r in items
        ],
    )
    so.insert(ignore_permissions=True)
    if hasattr(so, "submit"):
        so.submit()

    # Reserve stock via Phase 2 engine (protects earlier orders, reports shortages)
    order_type_label = "Trial Order" if is_trial else "Sales Order"
    res_info = reserve_order_stock(
        sales_order=so.name,
        order_type=order_type_label,
        source_warehouse=source_wh,
        items=[
            {
                "item_code": r["item_code"],
                "qty": float(r["qty"]),
                "tester_qty": float(r.get("tester_qty") or 0),
            }
            for r in items
        ],
    )

    dispatch_info = None
    if is_on_spot and not res_info.get("shortages"):
        dispatch_info = dispatch_order(
            sales_order=so.name,
            customer=customer,
            order_type=order_type_label,
            source_warehouse=source_wh,
            delivery_method=delivery_method,
            items=[
                {
                    "item_code": r["item_code"],
                    "item_name": r.get("item_name") or r["item_code"],
                    "qty": float(r["qty"]),
                    "tester_qty": float(r.get("tester_qty") or 0),
                }
                for r in items
            ],
            atomic_on_spot_receipt=1,
        )

    # Create independent physical stand custody rows (Rev. 21 pp. 6, 27)
    created_stands: list[str] = []
    for idx, st in enumerate(stands, 1):
        sc = frappe.new_doc("Customer Stand Custody")
        sc.customer = customer
        sc.company = (comp_snap or {}).get("name")
        sc.source_order = so.name
        sc.order_type = order_type_label
        sc.container_template = st.get("container_template") or "Pocket Small Stand"
        sc.stand_label = st.get("stand_label") or f"{sc.container_template} #{idx}"
        sc.trial_start_date = signed_date if is_trial else None
        sc.trial_days = trial_days if is_trial else 0
        sc.trial_end_date = trial_end_date
        sc.custody_status = (
            ("On Trial" if dispatch_info else "Pending Dispatch")
            if is_trial
            else "Settled - Owned"
        )
        sc.stand_value = float(st.get("stand_value") or 0)
        sc.currency = currency
        sc.slots_json = json.dumps(st.get("slots") or [], ensure_ascii=False)
        sc.insert(ignore_permissions=True)
        created_stands.append(sc.name)

    # Sales Order confirmation creates EXACTLY ONE internal billing record for full order (Net 30)
    billing_name = None
    if not is_trial:
        sales_days = int(
            frappe.db.get_single_value("MiniPerfumes Settings", "default_sales_payment_days") or 30
        )
        bill = frappe.new_doc("CRM Billing Record")
        bill.source_doctype = "Sales Order"
        bill.source_name = so.name
        bill.customer = customer
        bill.company = (comp_snap or {}).get("name")
        bill.currency = currency
        bill.net_total = totals["net_total"]
        bill.invoice_date = signed_date
        bill.payment_terms_days = sales_days
        bill.due_date = add_days_iso(signed_date, sales_days)
        bill.payment_status = "Unpaid"
        bill.paid_amount = 0.0
        bill.insert(ignore_permissions=True)
        billing_name = bill.name

    # Freeze immutable Document Snapshot
    snapshot_payload = {
        "order_name": so.name,
        "form_type": order_type_label,
        "signed_date": signed_date,
        "trial_days": trial_days if is_trial else None,
        "trial_end_date": trial_end_date,
        "delivery_method": delivery_method,
        "source_warehouse": source_wh,
        "currency": currency,
        "language": language,
        "customer_snapshot": {
            "name": shop_snap.get("name"),
            "store_name": shop_snap.get("custom_store_name") or shop_snap.get("customer_name"),
            "city": shop_snap.get("custom_city"),
            "email": shop_snap.get("email_id"),
            "phone": shop_snap.get("mobile_no"),
        },
        "company_snapshot": (
            {
                "name": comp_snap.get("name"),
                "company_name": comp_snap.get("company_name"),
                "org_no": comp_snap.get("org_no"),
                "country": comp_snap.get("country"),
                "billing_email": comp_snap.get("billing_email"),
            }
            if comp_snap
            else None
        ),
        "items": items,
        "stands": stands,
        "totals": totals,
        "billing_record": billing_name,
        "linked_visit": linked_visit,
    }
    snap = create_document_snapshot(
        form_type=order_type_label,
        source_doctype="Sales Order",
        source_name=so.name,
        revision_number=1,
        customer=customer,
        company=(comp_snap or {}).get("name"),
        language=language,
        currency=currency,
        signer_role=order_data.get("signer_role") or "Customer",
        signer_name=order_data.get("signer_name") or "",
        customer_signature=order_data.get("customer_signature"),
        seller_signature=order_data.get("seller_signature"),
        content_hash=content_hash,
        snapshot_payload=snapshot_payload,
    )

    return {
        "reference_doctype": "Sales Order",
        "reference_name": so.name,
        "sales_order": so.name,
        "order_type": order_type_label,
        "currency": currency,
        "language": language,
        "signed_date": signed_date,
        "trial_days": trial_days if is_trial else None,
        "trial_end_date": trial_end_date,
        "totals": totals,
        "stands": created_stands,
        "reservations": res_info,
        "dispatch": dispatch_info,
        "billing_record": billing_name,
        "linked_visit": linked_visit,
        "snapshot": snap.name,
    }


@frappe.whitelist()
@require_crm_permission("can_create_edit_forms")
def confirm_trial_order(order_data: dict[str, Any] | str, idempotency_key: str | None = None) -> dict[str, Any]:
    """Confirm a V2 Trial Order (`Provorder`, Rev. 21 pp. 6–9)."""
    parsed = _parse_json(order_data) or {}
    if idempotency_key:
        return run_idempotent(
            idempotency_key=idempotency_key,
            endpoint="miniperfumes_crm.api.orders.confirm_trial_order",
            payload=parsed,
            handler=lambda: _confirm_order_core(is_trial=True, order_data=parsed),
            required_permission="can_create_edit_forms",
        )
    return _confirm_order_core(is_trial=True, order_data=parsed)


@frappe.whitelist()
@require_crm_permission("can_create_edit_forms")
def confirm_sales_order(order_data: dict[str, Any] | str, idempotency_key: str | None = None) -> dict[str, Any]:
    """Confirm a V2 Sales Order (`Försäljningsorder`, Rev. 21 pp. 10–12)."""
    parsed = _parse_json(order_data) or {}
    if idempotency_key:
        return run_idempotent(
            idempotency_key=idempotency_key,
            endpoint="miniperfumes_crm.api.orders.confirm_sales_order",
            payload=parsed,
            handler=lambda: _confirm_order_core(is_trial=False, order_data=parsed),
            required_permission="can_create_edit_forms",
        )
    return _confirm_order_core(is_trial=False, order_data=parsed)


@frappe.whitelist()
@require_crm_permission("can_create_edit_forms")
def amend_confirmed_document(
    source_name: str,
    updated_payload: dict[str, Any] | str,
    amendment_reason: str,
    signer_role: str = "Customer",
    signer_name: str = "",
    customer_signature: str | None = None,
    seller_signature: str | None = None,
    signed_content_hash: str | None = None,
    idempotency_key: str | None = None,
) -> dict[str, Any]:
    """Create a new linked revision `Document Snapshot` without overwriting earlier versions (Rev. 21 pp. 30, 80)."""
    clean_reason = (amendment_reason or "").strip()
    if not clean_reason:
        frappe.throw("Amendment reason is required.")
    parsed_updates = _parse_json(updated_payload) or {}

    def _amend() -> dict[str, Any]:
        prior = frappe.get_all(
            "Document Snapshot",
            filters={"source_name": source_name},
            fields=["name", "revision_number"],
            order_by="revision_number desc",
            limit_page_length=1,
        )
        if not prior:
            frappe.throw(f"No existing Document Snapshot found for '{source_name}'.")

        latest_doc = frappe.get_doc("Document Snapshot", prior[0]["name"])
        base_payload = json.loads(latest_doc.get("snapshot_json") or "{}")
        merged = {**base_payload, **parsed_updates}

        if "items" in merged and latest_doc.get("form_type") in ("Trial Order", "Sales Order"):
            merged["totals"] = calculate_v2_order_totals(
                merged["items"],
                fixed_discount=float(
                    parsed_updates.get(
                        "fixed_discount",
                        (base_payload.get("totals") or {}).get("fixed_discount", 0.0),
                    )
                ),
                percentage_discount=float(
                    parsed_updates.get(
                        "percentage_discount",
                        (base_payload.get("totals") or {}).get("percentage_discount", 0.0),
                    )
                ),
                physical_stands_count=len(merged.get("stands") or []),
            )

        content_hash = compute_signed_content_hash(merged)
        validate_signature_block(
            content_hash=content_hash,
            signed_content_hash=signed_content_hash,
            signer_role=signer_role,
            signer_name=signer_name,
            customer_signature=customer_signature,
            seller_signature=seller_signature,
            require_signature=True,
        )

        new_rev = int(latest_doc.get("revision_number") or 1) + 1
        snap = create_document_snapshot(
            form_type=latest_doc.form_type,
            source_doctype=latest_doc.source_doctype,
            source_name=source_name,
            revision_number=new_rev,
            customer=latest_doc.customer,
            company=latest_doc.company,
            language=latest_doc.language,
            currency=latest_doc.currency,
            signer_role=signer_role,
            signer_name=signer_name,
            customer_signature=customer_signature,
            seller_signature=seller_signature,
            content_hash=content_hash,
            snapshot_payload=merged,
            amended_from_snapshot=latest_doc.name,
            amendment_reason=clean_reason,
        )

        # Keep single Sales Order billing record synced to latest revision net_total if applicable
        if latest_doc.form_type == "Sales Order" and merged.get("billing_record") and merged.get("totals"):
            frappe.db.set_value(
                "CRM Billing Record",
                merged["billing_record"],
                "net_total",
                merged["totals"]["net_total"],
            )

        return {
            "reference_doctype": "Document Snapshot",
            "reference_name": snap.name,
            "snapshot": snap.name,
            "revision_number": new_rev,
            "amended_from_snapshot": latest_doc.name,
        }

    if idempotency_key:
        return run_idempotent(
            idempotency_key=idempotency_key,
            endpoint="miniperfumes_crm.api.orders.amend_confirmed_document",
            payload={"source_name": source_name, "updates": parsed_updates, "reason": clean_reason},
            handler=_amend,
            required_permission="can_create_edit_forms",
        )
    return _amend()


@frappe.whitelist()
@require_crm_permission("can_create_edit_forms")
def prepare_reorder_draft(source_name: str) -> dict[str, Any]:
    """Start a fresh editable Sales Order draft using CURRENT catalogue prices (Rev. 21 p. 30)."""
    snaps = frappe.get_all(
        "Document Snapshot",
        filters={"source_name": source_name},
        fields=["name"],
        order_by="revision_number desc",
        limit_page_length=1,
    )
    if not snaps:
        frappe.throw(f"Order '{source_name}' has no saved snapshot.")

    snap = frappe.get_doc("Document Snapshot", snaps[0]["name"])
    payload = json.loads(snap.get("snapshot_json") or "{}")
    currency = snap.currency or "SEK"
    price_list = "Standard Selling - DKK" if currency == "DKK" else "Standard Selling"

    fresh_items: list[dict[str, Any]] = []
    for row in payload.get("items") or []:
        ic = row["item_code"]
        current_rate = frappe.db.get_value(
            "Item Price",
            {"item_code": ic, "price_list": price_list},
            "price_list_rate",
        )
        fresh_items.append(
            {
                "item_code": ic,
                "item_name": row.get("item_name") or ic,
                "custom_type": row.get("custom_type") or "",
                "qty": float(row.get("qty") or 0),
                "tester_qty": float(row.get("tester_qty") or 0),
                "rate": float(current_rate if current_rate is not None else row.get("rate") or 0),
            }
        )

    return {
        "customer": snap.customer,
        "currency": currency,
        "source_order": source_name,
        "items": fresh_items,
    }


@frappe.whitelist()
@require_crm_permission("can_view_customers")
def get_document_history(source_name: str | None = None, customer: str | None = None) -> list[dict[str, Any]]:
    filters: dict[str, Any] = {}
    if source_name:
        filters["source_name"] = source_name
    if customer:
        filters["customer"] = customer
    return frappe.get_all(
        "Document Snapshot",
        filters=filters,
        fields=[
            "name",
            "form_type",
            "source_doctype",
            "source_name",
            "revision_number",
            "amended_from_snapshot",
            "amendment_reason",
            "customer",
            "company",
            "language",
            "currency",
            "confirmed_by",
            "confirmed_at",
            "signer_role",
            "signer_name",
            "snapshot_json",
        ],
        order_by="confirmed_at desc",
        limit_page_length=200,
    )


@frappe.whitelist()
@require_crm_permission("can_view_customers")
def list_billing_records(customer: str | None = None, company: str | None = None) -> list[dict[str, Any]]:
    """Support Shop OR Company scope view for internal billing records (View 12, p. 34)."""
    filters: dict[str, Any] = {}
    if company:
        filters["company"] = company
    elif customer:
        filters["customer"] = customer
    return frappe.get_all(
        "CRM Billing Record",
        filters=filters,
        fields=[
            "name",
            "source_doctype",
            "source_name",
            "customer",
            "company",
            "currency",
            "net_total",
            "invoice_date",
            "payment_terms_days",
            "due_date",
            "fortnox_invoice_ref",
            "payment_status",
            "paid_amount",
            "paid_date",
            "payment_notes",
        ],
        order_by="invoice_date desc",
        limit_page_length=200,
    )


@frappe.whitelist()
@require_crm_permission("can_record_invoices_payments")
def update_billing_record(
    billing_name: str,
    fortnox_invoice_ref: str | None = None,
    payment_status: str | None = None,
    paid_amount: float | None = None,
    paid_date: str | None = None,
    payment_notes: str | None = None,
) -> dict[str, Any]:
    """Manually record Fortnox invoice reference & payment state (never blocks sales)."""
    doc = frappe.get_doc("CRM Billing Record", billing_name)
    if fortnox_invoice_ref is not None:
        doc.fortnox_invoice_ref = fortnox_invoice_ref.strip()
    if payment_status is not None:
        doc.payment_status = payment_status
    if paid_amount is not None:
        doc.paid_amount = float(paid_amount)
    if paid_date is not None:
        doc.paid_date = paid_date
    if payment_notes is not None:
        doc.payment_notes = payment_notes
    doc.save(ignore_permissions=True)
    return {"billing_record": doc.name, "saved": True, "payment_status": doc.payment_status}


@frappe.whitelist()
@require_crm_permission("can_view_customers")
def list_customer_stands(customer: str | None = None, open_trials_only: int = 0) -> list[dict[str, Any]]:
    """List physical stands independently of perfume qty; open trials stay findable regardless of shop status."""
    filters: dict[str, Any] = {}
    if customer:
        filters["customer"] = customer
    if int(open_trials_only or 0):
        filters["custody_status"] = ["in", ["Pending Dispatch", "Dispatched", "On Trial"]]
    return frappe.get_all(
        "Customer Stand Custody",
        filters=filters,
        fields=[
            "name",
            "customer",
            "company",
            "source_order",
            "order_type",
            "container_template",
            "stand_label",
            "trial_start_date",
            "trial_days",
            "trial_end_date",
            "custody_status",
            "linked_settlement",
            "stand_value",
            "currency",
        ],
        order_by="trial_end_date asc",
        limit_page_length=200,
    )
