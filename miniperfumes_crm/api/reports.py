from __future__ import annotations

import base64
import json
from typing import Any

import frappe

from miniperfumes_crm.permissions.guard import require_crm_permission
from miniperfumes_crm.utils.xlsx_writer import build_xlsx_bytes

REPORT_COLUMNS: dict[str, str] = {
    "source_name": "Referens",
    "form_type": "Typ",
    "revision_number": "Revision",
    "date": "Datum",
    "customer": "Butik",
    "company": "Företag",
    "country": "Land",
    "salesperson": "Säljare",
    "currency": "Valuta",
    "net_total": "Netto",
    "pocket_qty": "Pocket (st)",
    "mini_qty": "Mini (st)",
    "order_status": "Orderstatus",
    "delivery_status": "Leveransstatus",
    "payment_status": "Betalningsstatus",
    "fortnox_invoice_ref": "Fortnox ref",
}

DEFAULT_REPORT_COLUMN_ORDER: list[str] = [
    "source_name",
    "form_type",
    "revision_number",
    "date",
    "customer",
    "country",
    "salesperson",
    "currency",
    "net_total",
    "order_status",
    "delivery_status",
    "payment_status",
]


def _parse_json(value: Any, default: Any = None) -> Any:
    if value is None or value == "":
        return default
    if isinstance(value, str):
        return json.loads(value)
    return value


def _compute_order_report_rows(
    *,
    report_tab: str = "all",
    date_from: str | None = None,
    date_to: str | None = None,
    salesperson: str | None = None,
    country: str | None = None,
    search: str | None = None,
) -> dict[str, Any]:
    """Rev. 21 pp. 54–57 report engine.

    - Counts confirmed Sales Orders and chargeable Trial Settlements ONCE per latest revision.
    - Excludes Trial Order placements, Exchanges, and drafts from Sales totals.
    - Keeps SEK and DKK strictly separate (never summed together).
    - Exposes order_status, delivery_status, and payment_status separately.
    """
    snaps = frappe.get_all(
        "Document Snapshot",
        fields=[
            "name",
            "form_type",
            "source_doctype",
            "source_name",
            "revision_number",
            "customer",
            "company",
            "currency",
            "confirmed_by",
            "confirmed_at",
            "snapshot_json",
        ],
        order_by="revision_number desc",
        limit_page_length=1000,
    )

    # Keep ONLY latest revision per source_name so amendments never double-count!
    latest_by_source: dict[str, dict[str, Any]] = {}
    for s in snaps:
        src = s.get("source_name")
        if not src:
            continue
        existing = latest_by_source.get(src)
        if not existing or int(s.get("revision_number") or 0) > int(existing.get("revision_number") or 0):
            latest_by_source[src] = s

    billing_by_source = {
        b["source_name"]: b
        for b in frappe.get_all(
            "CRM Billing Record",
            fields=["name", "source_name", "payment_status", "fortnox_invoice_ref", "net_total"],
            limit_page_length=1000,
        )
    }

    dispatches_by_so: dict[str, list[str]] = {}
    for d in frappe.get_all("CRM Delivery Dispatch", fields=["sales_order", "status"], limit_page_length=1000):
        dispatches_by_so.setdefault(d["sales_order"], []).append(d["status"])

    customer_country = {
        c["name"]: (c.get("territory") or "Sweden")
        for c in frappe.get_all("Customer", fields=["name", "territory"], limit_page_length=1000)
    }

    tab_filter_map = {
        "sales": {"Sales Order", "Trial Settlement"},
        "trials": {"Trial Order"},
        "settlements": {"Trial Settlement"},
        "exchanges": {"Exchange"},
    }
    allowed_types = tab_filter_map.get(report_tab)

    rows: list[dict[str, Any]] = []
    sales_totals = {"SEK": 0.0, "DKK": 0.0}
    sales_counts = {"SEK": 0, "DKK": 0}
    needle = (search or "").strip().lower()

    for src, snap in sorted(latest_by_source.items(), key=lambda kv: str(kv[1].get("confirmed_at") or ""), reverse=True):
        form_type = snap.get("form_type") or ""
        if allowed_types and form_type not in allowed_types:
            continue

        payload = _parse_json(snap.get("snapshot_json"), {}) or {}
        doc_date = (
            payload.get("signed_date")
            or payload.get("settlement_date")
            or payload.get("exchange_date")
            or str(snap.get("confirmed_at") or "")[:10]
        )[:10]
        if date_from and doc_date < date_from[:10]:
            continue
        if date_to and doc_date > date_to[:10]:
            continue

        actor = snap.get("confirmed_by") or ""
        if salesperson and actor != salesperson:
            continue

        cust = snap.get("customer") or ""
        doc_country = (payload.get("company_snapshot") or {}).get("country") or customer_country.get(cust, "Sweden")
        if country and doc_country != country:
            continue

        if needle and not (
            needle in src.lower()
            or needle in cust.lower()
            or needle in str(snap.get("company") or "").lower()
        ):
            continue

        totals = payload.get("totals") or {}
        currency = snap.get("currency") or ("DKK" if doc_country == "Denmark" else "SEK")

        if form_type == "Sales Order":
            net_total = float(totals.get("net_total") or 0.0)
        elif form_type == "Trial Settlement":
            net_total = float(payload.get("chargeable_net_total") or 0.0)
        else:
            # Trial placements and Exchanges are strictly excluded from monetary sales totals
            net_total = 0.0

        # Separate delivery status
        d_statuses = dispatches_by_so.get(src, [])
        if form_type in ("Trial Settlement", "Exchange"):
            delivery_status = "N/A"
        elif not d_statuses:
            delivery_status = "Pending Dispatch"
        elif all(st in ("Received", "Corrected") for st in d_statuses):
            delivery_status = "Delivered"
        else:
            delivery_status = "In Transit / Partial"

        # Separate payment status
        bill = billing_by_source.get(src)
        payment_status = bill["payment_status"] if bill else ("Not Billable" if net_total == 0 else "Unpaid")
        fortnox_ref = bill.get("fortnox_invoice_ref") if bill else ""

        is_countable_sale = (form_type == "Sales Order") or (
            form_type == "Trial Settlement" and net_total > 0
        )
        if is_countable_sale and currency in sales_totals:
            sales_totals[currency] = round(sales_totals[currency] + net_total, 2)
            sales_counts[currency] += 1

        rows.append(
            {
                "source_name": src,
                "form_type": form_type,
                "revision_number": int(snap.get("revision_number") or 1),
                "date": doc_date,
                "customer": cust,
                "company": snap.get("company") or "",
                "country": doc_country,
                "salesperson": actor,
                "currency": currency,
                "net_total": net_total,
                "pocket_qty": float(totals.get("pocket_qty") or 0),
                "mini_qty": float(totals.get("mini_qty") or 0),
                "order_status": "Confirmed" if int(snap.get("revision_number") or 1) == 1 else f"Amended (v{snap.get('revision_number')})",
                "delivery_status": delivery_status,
                "payment_status": payment_status,
                "fortnox_invoice_ref": fortnox_ref or "",
                "counts_as_sale": is_countable_sale,
            }
        )

    return {
        "rows": rows,
        "sales_totals_by_currency": sales_totals,
        "sales_counts_by_currency": sales_counts,
        "available_columns": [{"key": k, "label": v} for k, v in REPORT_COLUMNS.items()],
        "default_columns": DEFAULT_REPORT_COLUMN_ORDER,
    }


@frappe.whitelist()
@require_crm_permission("can_view_team_reports")
def get_order_report(
    report_tab: str = "all",
    date_from: str | None = None,
    date_to: str | None = None,
    salesperson: str | None = None,
    country: str | None = None,
    search: str | None = None,
) -> dict[str, Any]:
    return _compute_order_report_rows(
        report_tab=report_tab,
        date_from=date_from,
        date_to=date_to,
        salesperson=salesperson,
        country=country,
        search=search,
    )


@frappe.whitelist()
@require_crm_permission("can_view_team_reports")
def list_saved_report_views(report_type: str = "orders") -> list[dict[str, Any]]:
    user = getattr(getattr(frappe, "session", None), "user", None)
    return frappe.get_all(
        "CRM Saved Report View",
        filters={"user": user, "report_type": report_type},
        fields=["name", "view_name", "report_type", "filters_json", "columns_json", "is_default"],
        order_by="view_name asc",
    )


@frappe.whitelist()
@require_crm_permission("can_view_team_reports")
def save_report_view(
    view_name: str,
    report_type: str = "orders",
    filters: dict[str, Any] | str | None = None,
    columns: list[str] | str | None = None,
) -> dict[str, Any]:
    """Save or update a named report view (display choices only, Rev. 21 p. 117)."""
    clean_name = (view_name or "").strip()
    if not clean_name:
        frappe.throw("View name is required.")

    user = getattr(getattr(frappe, "session", None), "user", None) or "Administrator"
    parsed_filters = _parse_json(filters, {}) or {}
    parsed_columns = _parse_json(columns, DEFAULT_REPORT_COLUMN_ORDER) or DEFAULT_REPORT_COLUMN_ORDER

    existing_name = frappe.db.get_value(
        "CRM Saved Report View",
        {"user": user, "report_type": report_type, "view_name": clean_name},
        "name",
    )
    if existing_name:
        doc = frappe.get_doc("CRM Saved Report View", existing_name)
    else:
        doc = frappe.new_doc("CRM Saved Report View")
        doc.user = user
        doc.report_type = report_type
        doc.view_name = clean_name

    doc.filters_json = json.dumps(parsed_filters, ensure_ascii=False)
    doc.columns_json = json.dumps(parsed_columns, ensure_ascii=False)
    doc.save(ignore_permissions=True)
    return {"view": doc.name, "view_name": doc.view_name, "updated_existing": bool(existing_name)}


@frappe.whitelist()
@require_crm_permission("can_view_team_reports", "can_export_excel", require_all=True)
def export_report_excel(
    report_tab: str = "all",
    date_from: str | None = None,
    date_to: str | None = None,
    salesperson: str | None = None,
    country: str | None = None,
    search: str | None = None,
    columns: list[str] | str | None = None,
) -> dict[str, Any]:
    """Export Excel (`.xlsx`) matching exact active filters, selected columns, and column order (Rev. 21 p. 116)."""
    selected_cols = _parse_json(columns, DEFAULT_REPORT_COLUMN_ORDER) or DEFAULT_REPORT_COLUMN_ORDER
    valid_cols = [c for c in selected_cols if c in REPORT_COLUMNS]
    if not valid_cols:
        valid_cols = list(DEFAULT_REPORT_COLUMN_ORDER)

    report = _compute_order_report_rows(
        report_tab=report_tab,
        date_from=date_from,
        date_to=date_to,
        salesperson=salesperson,
        country=country,
        search=search,
    )
    headers = [REPORT_COLUMNS[c] for c in valid_cols]
    matrix = [[row.get(c, "") for c in valid_cols] for row in report["rows"]]

    xlsx_bytes = build_xlsx_bytes(sheet_name=f"Report_{report_tab}", headers=headers, rows=matrix)
    return {
        "filename": f"miniperfumes_report_{report_tab}.xlsx",
        "columns": valid_cols,
        "headers": headers,
        "row_count": len(matrix),
        "content_base64": base64.b64encode(xlsx_bytes).decode("ascii"),
    }
