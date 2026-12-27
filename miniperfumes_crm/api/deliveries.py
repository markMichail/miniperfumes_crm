from __future__ import annotations

import json
from typing import Any

import frappe

from miniperfumes_crm.permissions.guard import require_crm_permission
from miniperfumes_crm.utils.doc_helpers import set_child_rows
from miniperfumes_crm.utils.idempotency import run_idempotent
from miniperfumes_crm.utils.reservations import (
    ACTIVE_RESERVATION_STATUSES,
    get_available_qty,
)
from miniperfumes_crm.utils.warehouses import (
    COMPANY_NAME,
    GOODS_IN_TRANSIT_WAREHOUSE,
    MAIN_SALEABLE_WAREHOUSE,
    ON_TRIAL_WAREHOUSE,
)


def _parse_json(value: Any) -> Any:
    if isinstance(value, str):
        return json.loads(value)
    return value


def _now_str() -> str:
    utils = getattr(frappe, "utils", None)
    if utils and hasattr(utils, "now_datetime"):
        return str(utils.now_datetime())
    return "2026-12-27 00:00:00"


def _today_str() -> str:
    utils = getattr(frappe, "utils", None)
    if utils and hasattr(utils, "today"):
        return str(utils.today())
    return "2026-12-27"


def _post_transfer(source_wh: str, target_wh: str, items: list[dict[str, Any]], remarks: str) -> Any:
    se = frappe.new_doc("Stock Entry")
    se.purpose = "Material Transfer"
    se.stock_entry_type = "Material Transfer"
    se.company = COMPANY_NAME
    se.remarks = remarks
    set_child_rows(
        se,
        "items",
        [
            {
                "item_code": r["item_code"],
                "qty": float(r["qty"]),
                "s_warehouse": source_wh,
                "t_warehouse": target_wh,
                "uom": "Nos",
                "stock_uom": "Nos",
                "conversion_factor": 1,
                "allow_zero_valuation_rate": 1,
            }
            for r in items
        ],
    )
    se.insert(ignore_permissions=True)
    if hasattr(se, "submit"):
        se.submit()
    return se


@frappe.whitelist()
@require_crm_permission("can_manage_deliveries", "can_view_stock", "can_create_edit_forms", require_all=False)
def list_deliveries_overview(status: str | None = None) -> dict[str, Any]:
    """Return active reservations and delivery dispatches for the `Att leverera` worklist (View 18)."""
    disp_filters: dict[str, Any] = {}
    if status:
        disp_filters["status"] = status
    dispatches = frappe.get_all(
        "CRM Delivery Dispatch",
        filters=disp_filters,
        fields=[
            "name",
            "sales_order",
            "order_type",
            "customer",
            "source_warehouse",
            "delivery_method",
            "dispatch_date",
            "dispatched_by",
            "status",
            "received_at",
            "received_by",
            "delivery_note",
            "comments",
        ],
        order_by="dispatch_date desc",
        limit_page_length=100,
    )
    reservations = frappe.get_all(
        "CRM Stock Reservation",
        filters={"status": ["in", list(ACTIVE_RESERVATION_STATUSES)]},
        fields=[
            "name",
            "sales_order",
            "order_type",
            "item_code",
            "warehouse",
            "reserved_qty",
            "delivered_qty",
            "remaining_qty",
            "status",
        ],
        order_by="sales_order asc",
        limit_page_length=200,
    )
    return {"dispatches": dispatches, "reservations": reservations}


@frappe.whitelist()
@require_crm_permission("can_create_edit_forms", "can_manage_deliveries", require_all=False)
def reserve_order_stock(
    sales_order: str,
    items: list[dict[str, Any]] | str,
    source_warehouse: str | None = None,
    order_type: str = "Sales Order",
    idempotency_key: str | None = None,
) -> dict[str, Any]:
    """Reserve available saleable stock for a V2 order without displacing earlier reservations (Rev. 21 p. 87)."""
    parsed_items = _parse_json(items) or []
    if not parsed_items:
        frappe.throw("At least one item is required to reserve stock.")

    wh = (source_warehouse or MAIN_SALEABLE_WAREHOUSE).strip()
    payload = {
        "sales_order": sales_order,
        "order_type": order_type,
        "source_warehouse": wh,
        "items": parsed_items,
    }

    def _reserve() -> dict[str, Any]:
        created: list[dict[str, Any]] = []
        shortages: list[dict[str, Any]] = []

        for row in parsed_items:
            item_code = (row.get("item_code") or "").strip()
            req_qty = float(row.get("qty") or 0)
            req_testers = float(row.get("tester_qty") or 0)
            if not item_code or req_qty <= 0:
                frappe.throw(f"Invalid reservation item row: {row}")

            available = get_available_qty(item_code, wh)
            to_reserve = min(req_qty, available)
            shortage = round(req_qty - to_reserve, 6)

            if to_reserve > 0:
                res_doc = frappe.new_doc("CRM Stock Reservation")
                res_doc.sales_order = sales_order
                res_doc.order_type = order_type
                res_doc.item_code = item_code
                res_doc.warehouse = wh
                res_doc.reserved_qty = to_reserve
                res_doc.reserved_tester_qty = min(req_testers, to_reserve)
                res_doc.delivered_qty = 0.0
                res_doc.cancelled_qty = 0.0
                res_doc.insert(ignore_permissions=True)
                created.append(
                    {
                        "reservation": res_doc.name,
                        "item_code": item_code,
                        "reserved_qty": to_reserve,
                    }
                )

            if shortage > 0:
                shortages.append(
                    {
                        "item_code": item_code,
                        "requested_qty": req_qty,
                        "reserved_qty": to_reserve,
                        "shortage_qty": shortage,
                    }
                )

        return {
            "sales_order": sales_order,
            "warehouse": wh,
            "reservations": created,
            "shortages": shortages,
        }

    if idempotency_key:
        return run_idempotent(
            idempotency_key=idempotency_key,
            endpoint="miniperfumes_crm.api.deliveries.reserve_order_stock",
            payload=payload,
            handler=_reserve,
            required_permission="can_create_edit_forms",
        )
    return _reserve()


@frappe.whitelist()
@require_crm_permission("can_manage_deliveries")
def dispatch_order(
    sales_order: str,
    customer: str,
    items: list[dict[str, Any]] | str,
    source_warehouse: str | None = None,
    order_type: str = "Sales Order",
    delivery_method: str = "",
    comments: str = "",
    atomic_on_spot_receipt: int = 0,
    idempotency_key: str | None = None,
) -> dict[str, Any]:
    """Step 1 of Two-Step Delivery (Rev. 21 pp. 87–89): dispatch full or partial qty to `Goods In Transit - LV`.

    For signed on-spot handovers (`atomic_on_spot_receipt=1`), confirms shop receipt immediately.
    Never restarts a Trial Order's signed start/end date.
    """
    parsed_items = _parse_json(items) or []
    if not parsed_items:
        frappe.throw("At least one item is required for dispatch.")

    wh = (source_warehouse or MAIN_SALEABLE_WAREHOUSE).strip()
    payload = {
        "sales_order": sales_order,
        "customer": customer,
        "source_warehouse": wh,
        "order_type": order_type,
        "delivery_method": delivery_method,
        "comments": comments,
        "atomic_on_spot_receipt": int(atomic_on_spot_receipt or 0),
        "items": parsed_items,
    }

    def _dispatch() -> dict[str, Any]:
        # Validate stock availability (excluding THIS order's own reservations, protecting all OTHER orders!)
        normalized_items: list[dict[str, Any]] = []
        for idx, row in enumerate(parsed_items, 1):
            item_code = (row.get("item_code") or "").strip()
            qty = float(row.get("qty") or 0)
            testers = float(row.get("tester_qty") or 0)
            if not item_code or qty <= 0:
                frappe.throw(f"Row {idx}: valid item_code and qty > 0 required.")
            if testers < 0 or testers > qty:
                frappe.throw(f"Row {idx} ({item_code}): tester_qty must be between 0 and qty.")

            usable = get_available_qty(item_code, wh, exclude_sales_order=sales_order)
            if qty > usable + 1e-6:
                frappe.throw(
                    f"Cannot dispatch {qty} of '{item_code}' from '{wh}': "
                    f"only {usable} available after protecting other orders' reservations."
                )

            normalized_items.append(
                {
                    "item_code": item_code,
                    "item_name": row.get("item_name") or item_code,
                    "so_detail": row.get("so_detail") or "",
                    "qty": qty,
                    "tester_qty": testers,
                    "received_qty": 0.0,
                    "received_tester_qty": 0.0,
                }
            )

        # Move physical stock Source -> Goods In Transit - LV
        se = _post_transfer(
            wh,
            GOODS_IN_TRANSIT_WAREHOUSE,
            normalized_items,
            f"CRM Dispatch for {sales_order} ({order_type}) -> Transit | {comments or ''}".strip(),
        )

        # Consume matching reservations for this order
        for row in normalized_items:
            _consume_reservation(sales_order, row["item_code"], wh, row["qty"])

        user = getattr(getattr(frappe, "session", None), "user", None) or "Administrator"
        disp = frappe.new_doc("CRM Delivery Dispatch")
        disp.sales_order = sales_order
        disp.order_type = order_type
        disp.customer = customer
        disp.source_warehouse = wh
        disp.transit_warehouse = GOODS_IN_TRANSIT_WAREHOUSE
        disp.delivery_method = delivery_method
        disp.dispatch_date = _today_str()
        disp.dispatched_by = user
        disp.status = "Dispatched"
        disp.dispatch_stock_entry = se.name
        disp.comments = comments
        set_child_rows(disp, "items", normalized_items)
        disp.insert(ignore_permissions=True)

        result: dict[str, Any] = {
            "reference_doctype": "CRM Delivery Dispatch",
            "reference_name": disp.name,
            "dispatch": disp.name,
            "status": disp.status,
            "dispatch_stock_entry": se.name,
        }

        if int(atomic_on_spot_receipt or 0) == 1:
            rec = _confirm_receipt_internal(disp.name, received_items=None, comments=comments)
            result.update(rec)

        return result

    if idempotency_key:
        return run_idempotent(
            idempotency_key=idempotency_key,
            endpoint="miniperfumes_crm.api.deliveries.dispatch_order",
            payload=payload,
            handler=_dispatch,
            required_permission="can_manage_deliveries",
        )
    return _dispatch()


def _consume_reservation(sales_order: str, item_code: str, warehouse: str, qty: float) -> None:
    res_rows = frappe.get_all(
        "CRM Stock Reservation",
        filters={
            "sales_order": sales_order,
            "item_code": item_code,
            "warehouse": warehouse,
            "status": ["in", list(ACTIVE_RESERVATION_STATUSES)],
        },
        fields=["name", "remaining_qty"],
        order_by="name asc",
    )
    left = float(qty)
    for r in res_rows:
        if left <= 1e-6:
            break
        res_doc = frappe.get_doc("CRM Stock Reservation", r["name"])
        rem = float(res_doc.get("remaining_qty") or 0)
        take = min(left, rem)
        if take > 0:
            res_doc.delivered_qty = round(float(res_doc.get("delivered_qty") or 0) + take, 6)
            res_doc.save(ignore_permissions=True)
            left = round(left - take, 6)


def _confirm_receipt_internal(
    dispatch_name: str,
    received_items: list[dict[str, Any]] | None = None,
    comments: str = "",
) -> dict[str, Any]:
    disp = frappe.get_doc("CRM Delivery Dispatch", dispatch_name)
    if disp.get("status") != "Dispatched":
        frappe.throw(
            f"Dispatch '{dispatch_name}' cannot confirm shop receipt from status '{disp.get('status')}'."
        )

    rec_override = {
        r["item_code"]: {
            "qty": float(r["received_qty"]),
            "tester_qty": float(r.get("received_tester_qty") or 0),
        }
        for r in (received_items or [])
    }

    move_items: list[dict[str, Any]] = []
    for row in disp.get("items") or []:
        ic = row.get("item_code")
        dispatched_qty = float(row.get("qty") or 0)
        dispatched_testers = float(row.get("tester_qty") or 0)
        if ic in rec_override:
            rec_qty = rec_override[ic]["qty"]
            rec_testers = rec_override[ic]["tester_qty"]
        else:
            rec_qty = dispatched_qty
            rec_testers = dispatched_testers

        if rec_qty < 0 or rec_qty > dispatched_qty + 1e-6:
            frappe.throw(
                f"Confirmed received qty ({rec_qty}) for '{ic}' cannot exceed dispatched qty ({dispatched_qty})."
            )
        if rec_testers < 0 or rec_testers > rec_qty + 1e-6:
            frappe.throw(f"Confirmed received testers ({rec_testers}) cannot exceed received qty ({rec_qty}).")

        if hasattr(row, "set"):
            row.set("received_qty", rec_qty)
            row.set("received_tester_qty", rec_testers)
        else:
            row["received_qty"] = rec_qty
            row["received_tester_qty"] = rec_testers

        if rec_qty > 0:
            move_items.append({"item_code": ic, "qty": rec_qty, "so_detail": row.get("so_detail") or ""})

    user = getattr(getattr(frappe, "session", None), "user", None) or "Administrator"
    transit_wh = disp.get("transit_warehouse") or GOODS_IN_TRANSIT_WAREHOUSE
    order_type = disp.get("order_type") or "Sales Order"

    receipt_se_name = None
    dn_name = None

    if move_items:
        if order_type == "Trial Order":
            se = _post_transfer(
                transit_wh,
                ON_TRIAL_WAREHOUSE,
                move_items,
                f"CRM Shop Receipt for Trial Order {disp.sales_order} ({dispatch_name})",
            )
            receipt_se_name = se.name
        else:
            dn = frappe.new_doc("Delivery Note")
            dn.customer = disp.customer
            dn.company = COMPANY_NAME
            dn.set_warehouse = transit_wh
            dn.custom_crm_version = "v2"
            set_child_rows(
                dn,
                "items",
                [
                    {
                        "item_code": m["item_code"],
                        "qty": m["qty"],
                        "warehouse": transit_wh,
                        "against_sales_order": disp.sales_order,
                        "so_detail": m["so_detail"],
                        "uom": "Nos",
                        "stock_uom": "Nos",
                        "conversion_factor": 1,
                    }
                    for m in move_items
                ],
            )
            dn.insert(ignore_permissions=True)
            if hasattr(dn, "submit"):
                dn.submit()
            dn_name = dn.name

    disp.status = "Received"
    disp.received_by = user
    disp.received_at = _now_str()
    disp.receipt_stock_entry = receipt_se_name
    disp.delivery_note = dn_name
    if comments:
        disp.comments = ((disp.get("comments") or "") + "\n" + comments).strip()
    disp.save(ignore_permissions=True)

    return {
        "reference_doctype": "CRM Delivery Dispatch",
        "reference_name": disp.name,
        "dispatch": disp.name,
        "status": "Received",
        "receipt_stock_entry": receipt_se_name,
        "delivery_note": dn_name,
    }


@frappe.whitelist()
@require_crm_permission("can_manage_deliveries")
def confirm_shop_receipt(
    dispatch_name: str,
    received_items: list[dict[str, Any]] | str | None = None,
    comments: str = "",
    idempotency_key: str | None = None,
) -> dict[str, Any]:
    """Step 2 of Two-Step Delivery (BUILD GAP, p. 88): confirm actual shop receipt.

    Only confirmed received quantities on Trial Orders become settleable.
    """
    parsed_items = _parse_json(received_items) if received_items is not None else None
    payload = {
        "dispatch_name": dispatch_name,
        "received_items": parsed_items,
        "comments": comments,
    }

    def _confirm() -> dict[str, Any]:
        return _confirm_receipt_internal(dispatch_name, received_items=parsed_items, comments=comments)

    if idempotency_key:
        return run_idempotent(
            idempotency_key=idempotency_key,
            endpoint="miniperfumes_crm.api.deliveries.confirm_shop_receipt",
            payload=payload,
            handler=_confirm,
            required_permission="can_manage_deliveries",
        )
    return _confirm()


@frappe.whitelist()
@require_crm_permission("can_create_edit_forms", "can_manage_deliveries", "can_view_stock", require_all=False)
def get_settleable_trial_qty(sales_order: str) -> dict[str, dict[str, float]]:
    """Return ONLY confirmed shop-received quantities for a Trial Order (Rev. 21 pp. 13, 88).

    Goods still in `Goods In Transit - LV` (`status == 'Dispatched'`) are strictly excluded.
    """
    dispatches = frappe.get_all(
        "CRM Delivery Dispatch",
        filters={
            "sales_order": sales_order,
            "status": ["in", ["Received", "Corrected"]],
        },
        fields=["name"],
    )
    totals: dict[str, dict[str, float]] = {}
    for row in dispatches:
        disp = frappe.get_doc("CRM Delivery Dispatch", row["name"])
        for it in disp.get("items") or []:
            ic = it.get("item_code")
            rec = float(it.get("received_qty") or 0)
            rec_t = float(it.get("received_tester_qty") or 0)
            entry = totals.setdefault(ic, {"received_qty": 0.0, "received_tester_qty": 0.0})
            entry["received_qty"] = round(entry["received_qty"] + rec, 6)
            entry["received_tester_qty"] = round(entry["received_tester_qty"] + rec_t, 6)
    return totals


@frappe.whitelist()
@require_crm_permission("can_manage_deliveries")
def cancel_undelivered_reservations(
    sales_order: str,
    reason: str = "",
    idempotency_key: str | None = None,
) -> dict[str, Any]:
    """Cancel ONLY undelivered quantities and release their reservations (Rev. 21 p. 89)."""
    payload = {"sales_order": sales_order, "reason": reason}

    def _cancel() -> dict[str, Any]:
        rows = frappe.get_all(
            "CRM Stock Reservation",
            filters={
                "sales_order": sales_order,
                "status": ["in", list(ACTIVE_RESERVATION_STATUSES)],
            },
            fields=["name"],
        )
        released: list[dict[str, Any]] = []
        for r in rows:
            doc = frappe.get_doc("CRM Stock Reservation", r["name"])
            rem = float(doc.get("remaining_qty") or 0)
            if rem > 0:
                doc.cancelled_qty = round(float(doc.get("cancelled_qty") or 0) + rem, 6)
                doc.save(ignore_permissions=True)
                released.append(
                    {
                        "reservation": doc.name,
                        "item_code": doc.item_code,
                        "released_qty": rem,
                        "kept_delivered_qty": float(doc.get("delivered_qty") or 0),
                    }
                )
        return {
            "sales_order": sales_order,
            "reason": reason,
            "released": released,
        }

    if idempotency_key:
        return run_idempotent(
            idempotency_key=idempotency_key,
            endpoint="miniperfumes_crm.api.deliveries.cancel_undelivered_reservations",
            payload=payload,
            handler=_cancel,
            required_permission="can_manage_deliveries",
        )
    return _cancel()


@frappe.whitelist()
@require_crm_permission("can_manage_deliveries")
def correct_delivery(
    dispatch_name: str,
    adjustments: list[dict[str, Any]] | str,
    reason: str,
    idempotency_key: str | None = None,
) -> dict[str, Any]:
    """Audited compensating delivery correction (Rev. 21 p. 89).

    Repairs an erroneous recorded delivery with a compensating Stock Entry and
    mandatory reason — never fabricates a customer return.
    `adjustments`: list of `{item_code, corrected_received_qty}`.
    """
    clean_reason = (reason or "").strip()
    if not clean_reason:
        frappe.throw("A mandatory reason is required for a delivery correction.")
    parsed_adj = _parse_json(adjustments) or []
    if not parsed_adj:
        frappe.throw("At least one item adjustment is required.")

    payload = {"dispatch_name": dispatch_name, "adjustments": parsed_adj, "reason": clean_reason}

    def _correct() -> dict[str, Any]:
        disp = frappe.get_doc("CRM Delivery Dispatch", dispatch_name)
        if disp.get("status") not in ("Received", "Corrected"):
            frappe.throw("Only confirmed deliveries can receive a compensating delivery correction.")

        adj_map = {a["item_code"]: float(a["corrected_received_qty"]) for a in parsed_adj}
        source_wh = disp.source_warehouse
        order_type = disp.get("order_type") or "Sales Order"

        receipt_back_items: list[dict[str, Any]] = []
        issue_extra_items: list[dict[str, Any]] = []

        for row in disp.get("items") or []:
            ic = row.get("item_code")
            if ic not in adj_map:
                continue

            old_rec = float(row.get("received_qty") or 0)
            new_rec = adj_map[ic]
            dispatched_qty = float(row.get("qty") or 0)
            if new_rec < 0 or new_rec > dispatched_qty + 1e-6:
                frappe.throw(
                    f"Corrected received qty ({new_rec}) for '{ic}' must be between 0 and dispatched qty ({dispatched_qty})."
                )
            diff = round(new_rec - old_rec, 6)
            if hasattr(row, "set"):
                row.set("received_qty", new_rec)
            else:
                row["received_qty"] = new_rec

            if diff < 0:
                receipt_back_items.append({"item_code": ic, "qty": abs(diff)})
            elif diff > 0:
                issue_extra_items.append({"item_code": ic, "qty": diff})

        correction_entries: list[str] = []
        if receipt_back_items:
            if order_type == "Trial Order":
                se = _post_transfer(
                    ON_TRIAL_WAREHOUSE,
                    source_wh,
                    receipt_back_items,
                    f"CRM Compensating Delivery Correction ({dispatch_name}) | Reason: {clean_reason}",
                )
            else:
                se = frappe.new_doc("Stock Entry")
                se.purpose = "Material Receipt"
                se.stock_entry_type = "Material Receipt"
                se.company = COMPANY_NAME
                se.remarks = f"CRM Compensating Delivery Correction ({dispatch_name}) | Reason: {clean_reason}"
                set_child_rows(
                    se,
                    "items",
                    [
                        {
                            "item_code": r["item_code"],
                            "qty": r["qty"],
                            "t_warehouse": source_wh,
                            "uom": "Nos",
                            "stock_uom": "Nos",
                            "conversion_factor": 1,
                            "allow_zero_valuation_rate": 1,
                        }
                        for r in receipt_back_items
                    ],
                )
                se.insert(ignore_permissions=True)
                if hasattr(se, "submit"):
                    se.submit()
            correction_entries.append(se.name)

        if issue_extra_items:
            if order_type == "Trial Order":
                se = _post_transfer(
                    source_wh,
                    ON_TRIAL_WAREHOUSE,
                    issue_extra_items,
                    f"CRM Compensating Delivery Correction ({dispatch_name}) | Reason: {clean_reason}",
                )
            else:
                se = frappe.new_doc("Stock Entry")
                se.purpose = "Material Issue"
                se.stock_entry_type = "Material Issue"
                se.company = COMPANY_NAME
                se.remarks = f"CRM Compensating Delivery Correction ({dispatch_name}) | Reason: {clean_reason}"
                set_child_rows(
                    se,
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
                        for r in issue_extra_items
                    ],
                )
                se.insert(ignore_permissions=True)
                if hasattr(se, "submit"):
                    se.submit()
            correction_entries.append(se.name)

        disp.status = "Corrected"
        disp.correction_reason = clean_reason
        if correction_entries:
            disp.correction_stock_entry = correction_entries[-1]
        disp.save(ignore_permissions=True)

        return {
            "reference_doctype": "CRM Delivery Dispatch",
            "reference_name": disp.name,
            "dispatch": disp.name,
            "status": "Corrected",
            "correction_entries": correction_entries,
            "fabricated_customer_return": False,
        }

    if idempotency_key:
        return run_idempotent(
            idempotency_key=idempotency_key,
            endpoint="miniperfumes_crm.api.deliveries.correct_delivery",
            payload=payload,
            handler=_correct,
            required_permission="can_manage_deliveries",
        )
    return _correct()
