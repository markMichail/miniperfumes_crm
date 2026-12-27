from __future__ import annotations

import json
import re
from typing import Any

import frappe

from miniperfumes_crm.permissions.guard import require_crm_permission
from miniperfumes_crm.utils.email_guard import send_crm_email

TOKEN_PATTERN = re.compile(r"\{\{\s*([a-zA-Z0-9_.-]+)\s*\}\}")

# Sensitive internal fields NEVER allowed in customer-facing PDFs (Rev. 21 p. 61)
INTERNAL_FORBIDDEN_PDF_FIELDS = frozenset(
    {
        "internal_notes",
        "warehouse_notes",
        "seller_comment",
        "bcc",
        "bcc_recipients",
        "admin_email",
        "private_recipients",
    }
)


def _parse_json(value: Any, default: Any = None) -> Any:
    if value is None or value == "":
        return default if default is not None else {}
    if isinstance(value, str):
        return json.loads(value)
    return value


def render_template_tokens(template_str: str, context: dict[str, Any]) -> str:
    """Replace `{{key}}` tokens preserving original template key identifiers."""
    def _replace(match: re.Match) -> str:
        key = match.group(1)
        val = context.get(key)
        return "" if val is None else str(val)

    return TOKEN_PATTERN.sub(_replace, str(template_str or ""))


def build_token_context_from_snapshot(snapshot_payload: dict[str, Any]) -> dict[str, Any]:
    cust = snapshot_payload.get("customer_snapshot") or {}
    comp = snapshot_payload.get("company_snapshot") or {}
    totals = snapshot_payload.get("totals") or {}
    return {
        "order_ref": snapshot_payload.get("order_name")
        or snapshot_payload.get("settlement_name")
        or snapshot_payload.get("exchange_name")
        or "",
        "form_type": snapshot_payload.get("form_type") or "",
        "signed_date": snapshot_payload.get("signed_date") or snapshot_payload.get("settlement_date") or "",
        "trial_days": snapshot_payload.get("trial_days") or "",
        "trial_end_date": snapshot_payload.get("trial_end_date") or "",
        "customer_name": cust.get("store_name") or cust.get("name") or snapshot_payload.get("customer") or "",
        "customer_city": cust.get("city") or "",
        "customer_email": cust.get("email") or "",
        "company_name": comp.get("company_name") or "",
        "org_no": comp.get("org_no") or "",
        "company_billing_email": comp.get("billing_email") or "",
        "currency": snapshot_payload.get("currency") or "SEK",
        "pocket_qty": totals.get("pocket_qty", 0),
        "mini_qty": totals.get("mini_qty", 0),
        "tester_qty": totals.get("tester_qty", 0),
        "net_total": totals.get("net_total", snapshot_payload.get("chargeable_net_total", 0)),
        "gross_total": totals.get("gross_total", 0),
        "delivery_method": snapshot_payload.get("delivery_method") or "",
    }


def resolve_deduplicated_recipients(
    *,
    to_tokens: list[str],
    cc_tokens: list[str],
    bcc_tokens: list[str],
    token_context: dict[str, Any],
    is_admin_invoice_basis: bool = False,
) -> dict[str, list[str]]:
    """Resolve and deduplicate To/CC/BCC emails (Rev. 21 pp. 61, 103).

    When `is_admin_invoice_basis` is True, strictly restricts recipients to Admin Email
    so internal invoice basis notices can NEVER leak to customers.
    """
    admin_email = (frappe.db.get_single_value("MiniPerfumes Settings", "admin_email") or "").strip()
    delivery_email = (
        frappe.db.get_single_value("MiniPerfumes Settings", "delivery_manager_email") or ""
    ).strip()

    if is_admin_invoice_basis:
        return {
            "to": [admin_email] if admin_email else [],
            "cc": [],
            "bcc": [],
        }

    lookup = {
        "customer_email": token_context.get("customer_email") or "",
        "company_billing_email": token_context.get("company_billing_email") or "",
        "admin_email": admin_email,
        "delivery_manager_email": delivery_email,
        "salesperson_email": getattr(getattr(frappe, "session", None), "user", "") or "",
    }

    seen: set[str] = set()

    def _resolve_list(tokens: list[str]) -> list[str]:
        out: list[str] = []
        for raw in tokens or []:
            tok = str(raw or "").strip()
            email = lookup.get(tok, tok).strip()
            if not email or "@" not in email:
                continue
            low = email.lower()
            if low not in seen:
                seen.add(low)
                out.append(email)
        return out

    return {
        "to": _resolve_list(to_tokens),
        "cc": _resolve_list(cc_tokens),
        "bcc": _resolve_list(bcc_tokens),
    }


def render_sanitized_pdf_preview(
    template_doc: dict[str, Any],
    snapshot_payload: dict[str, Any],
) -> dict[str, Any]:
    """Render live document preview from snapshot data while strictly stripping internal/BCC fields."""
    is_customer_doc = template_doc.get("variant") != "Admin Invoice Basis"
    ctx = build_token_context_from_snapshot(snapshot_payload)
    visible_fields = _parse_json(template_doc.get("visible_fields_json"), [])
    if is_customer_doc:
        visible_fields = [f for f in visible_fields if f not in INTERNAL_FORBIDDEN_PDF_FIELDS]

    sections = _parse_json(template_doc.get("section_order_json"), [])
    text_blocks = _parse_json(template_doc.get("text_blocks_json"), [])
    rendered_blocks = [
        {
            "heading": render_template_tokens(b.get("heading", ""), ctx),
            "body": render_template_tokens(b.get("body", ""), ctx),
        }
        for b in text_blocks
        if not (is_customer_doc and b.get("internal_only"))
    ]

    return {
        "title": render_template_tokens(template_doc.get("title") or "", ctx),
        "language": template_doc.get("language") or "SV",
        "variant": template_doc.get("variant") or "Customer Confirmation",
        "font_family": template_doc.get("font_family") or "Inter",
        "accent_color": template_doc.get("accent_color") or "#b5c935",
        "visible_fields": visible_fields,
        "section_order": sections,
        "text_blocks": rendered_blocks,
        "context": {k: v for k, v in ctx.items() if not (is_customer_doc and k in INTERNAL_FORBIDDEN_PDF_FIELDS)},
        "items": snapshot_payload.get("items") or [],
        "totals": snapshot_payload.get("totals") or {},
    }


@frappe.whitelist()
@require_crm_permission("can_edit_documents_emails")
def list_document_templates(form_type: str | None = None, language: str | None = None) -> list[dict[str, Any]]:
    filters: dict[str, Any] = {}
    if form_type:
        filters["form_type"] = form_type
    if language:
        filters["language"] = language
    return frappe.get_all(
        "CRM Document Template",
        filters=filters,
        fields=[
            "name",
            "form_type",
            "variant",
            "language",
            "title",
            "status",
            "version_number",
            "font_family",
            "accent_color",
            "visible_fields_json",
            "section_order_json",
            "text_blocks_json",
        ],
        order_by="version_number desc",
    )


@frappe.whitelist()
@require_crm_permission("can_edit_documents_emails")
def save_document_template(template_data: dict[str, Any] | str, publish: int = 0) -> dict[str, Any]:
    """Save Draft or Apply (publish new version for future docs; never alters historical signed PDFs)."""
    data = _parse_json(template_data, {})
    form_type = data.get("form_type") or "Sales Order"
    variant = data.get("variant") or "Customer Confirmation"
    language = data.get("language") or "SV"

    existing = frappe.get_all(
        "CRM Document Template",
        filters={"form_type": form_type, "variant": variant, "language": language},
        fields=["name", "version_number", "status"],
        order_by="version_number desc",
    )

    if int(publish or 0) == 1:
        # Archive previous published version, publish new incremented version for future docs only
        next_ver = max((int(r.get("version_number") or 0) for r in existing), default=0) + 1
        for r in existing:
            if r.get("status") == "Published":
                frappe.db.set_value("CRM Document Template", r["name"], "status", "Archived")
        doc = frappe.new_doc("CRM Document Template")
        doc.version_number = next_ver
        doc.status = "Published"
    else:
        draft_row = next((r for r in existing if r.get("status") == "Draft"), None)
        if draft_row:
            doc = frappe.get_doc("CRM Document Template", draft_row["name"])
        else:
            doc = frappe.new_doc("CRM Document Template")
            doc.version_number = max((int(r.get("version_number") or 0) for r in existing), default=0) + 1
            doc.status = "Draft"

    doc.form_type = form_type
    doc.variant = variant
    doc.language = language
    doc.title = data.get("title") or f"{form_type} ({language})"
    doc.font_family = data.get("font_family") or "Inter"
    doc.accent_color = data.get("accent_color") or "#b5c935"
    doc.visible_fields_json = json.dumps(data.get("visible_fields") or [], ensure_ascii=False)
    doc.section_order_json = json.dumps(data.get("section_order") or [], ensure_ascii=False)
    doc.text_blocks_json = json.dumps(data.get("text_blocks") or [], ensure_ascii=False)
    doc.save(ignore_permissions=True)

    return {
        "template": doc.name,
        "status": doc.status,
        "version_number": doc.version_number,
        "historical_pdfs_untouched": True,
    }


@frappe.whitelist()
@require_crm_permission("can_edit_documents_emails")
def preview_document_template(template_name: str, snapshot_name: str | None = None) -> dict[str, Any]:
    tpl = frappe.get_doc("CRM Document Template", template_name).as_dict()
    if snapshot_name and frappe.db.exists("Document Snapshot", snapshot_name):
        snap = frappe.get_doc("Document Snapshot", snapshot_name)
        payload = json.loads(snap.get("snapshot_json") or "{}")
    else:
        payload = {
            "order_name": "MPS-SAMPLE-01",
            "form_type": tpl.get("form_type"),
            "signed_date": "2026-12-27",
            "currency": "DKK" if tpl.get("language") == "DA" else "SEK",
            "customer_snapshot": {"store_name": "Exempelbutiken Malmö", "city": "Malmö", "email": "shop@example.test"},
            "company_snapshot": {"company_name": "Exempelbolaget AB", "org_no": "559000-0000"},
            "items": [{"item_code": "POCKET-383", "item_name": "383 Pocket", "qty": 24, "tester_qty": 0, "rate": 45}],
            "totals": {"pocket_qty": 24, "mini_qty": 0, "tester_qty": 0, "gross_total": 1080, "net_total": 1080},
        }
    return render_sanitized_pdf_preview(tpl, payload)


@frappe.whitelist()
@require_crm_permission("can_edit_documents_emails")
def list_email_templates(form_type: str | None = None) -> list[dict[str, Any]]:
    filters: dict[str, Any] = {}
    if form_type:
        filters["form_type"] = form_type
    return frappe.get_all(
        "CRM Email Template",
        filters=filters,
        fields=[
            "name",
            "form_type",
            "message_key",
            "language",
            "is_admin_invoice_basis",
            "attach_pdf",
            "is_active",
            "to_tokens_json",
            "cc_tokens_json",
            "bcc_tokens_json",
            "subject_template",
            "body_template",
        ],
        order_by="form_type asc",
    )


@frappe.whitelist()
@require_crm_permission("can_edit_documents_emails")
def save_email_template(template_data: dict[str, Any] | str) -> dict[str, Any]:
    data = _parse_json(template_data, {})
    name = data.get("name")
    if name and frappe.db.exists("CRM Email Template", name):
        doc = frappe.get_doc("CRM Email Template", name)
    else:
        doc = frappe.new_doc("CRM Email Template")

    doc.form_type = data.get("form_type") or "Sales Order"
    doc.message_key = data.get("message_key") or "confirmation"
    doc.language = data.get("language") or "SV"
    doc.is_admin_invoice_basis = 1 if int(data.get("is_admin_invoice_basis") or 0) else 0
    doc.attach_pdf = 1 if int(data.get("attach_pdf", 1)) else 0
    doc.is_active = 1 if int(data.get("is_active", 1)) else 0
    doc.to_tokens_json = json.dumps(data.get("to_tokens") or ["customer_email"])
    doc.cc_tokens_json = json.dumps(data.get("cc_tokens") or [])
    doc.bcc_tokens_json = json.dumps(data.get("bcc_tokens") or [])
    doc.subject_template = data.get("subject_template") or "Bekräftelse {{order_ref}}"
    doc.body_template = data.get("body_template") or "Hej {{customer_name}}, din order {{order_ref}} är bekräftad."
    doc.save(ignore_permissions=True)
    return {"email_template": doc.name, "saved": True}


@frappe.whitelist()
@require_crm_permission("can_edit_documents_emails")
def list_email_rules(form_type: str | None = None) -> list[dict[str, Any]]:
    filters: dict[str, Any] = {}
    if form_type:
        filters["form_type"] = form_type
    return frappe.get_all(
        "CRM Email Rule",
        filters=filters,
        fields=["name", "rule_name", "form_type", "email_template", "event_name", "delivery_method", "country", "is_enabled"],
        order_by="rule_name asc",
    )


@frappe.whitelist()
@require_crm_permission("can_edit_documents_emails")
def save_email_rule(rule_data: dict[str, Any] | str) -> dict[str, Any]:
    data = _parse_json(rule_data, {})
    name = data.get("name")
    if name and frappe.db.exists("CRM Email Rule", name):
        doc = frappe.get_doc("CRM Email Rule", name)
    else:
        doc = frappe.new_doc("CRM Email Rule")

    doc.rule_name = data.get("rule_name") or "New Rule"
    doc.form_type = data.get("form_type") or "Sales Order"
    doc.email_template = data.get("email_template")
    doc.event_name = data.get("event_name") or "on_confirm"
    doc.delivery_method = data.get("delivery_method") or "Any"
    doc.country = data.get("country") or "Any"
    doc.is_enabled = 1 if int(data.get("is_enabled", 1)) else 0
    doc.save(ignore_permissions=True)
    return {"email_rule": doc.name, "saved": True}


def _rule_matches(rule: dict[str, Any], *, form_type: str, event_name: str, delivery_method: str, country: str) -> bool:
    if not int(rule.get("is_enabled") or 0):
        return False
    if rule.get("form_type") != form_type or rule.get("event_name") != event_name:
        return False
    if rule.get("delivery_method") not in ("Any", "", None) and rule.get("delivery_method") != delivery_method:
        return False
    if rule.get("country") not in ("Any", "", None) and rule.get("country") != country:
        return False
    return True


@frappe.whitelist()
@require_crm_permission("can_edit_documents_emails")
def dispatch_event_emails(
    snapshot_name: str,
    event_name: str = "on_confirm",
    delivery_method: str = "Levererat på plats",
    country: str = "Sweden",
) -> dict[str, Any]:
    """Evaluate enabled event rules for an accepted snapshot with strict deduplication & kill-switch.

    Overlapping rules targeting the same `(snapshot, message_key)` NEVER double-send.
    Outbound email is strictly gated by `email_guard.send_crm_email`.
    """
    snap = frappe.get_doc("Document Snapshot", snapshot_name)
    payload = json.loads(snap.get("snapshot_json") or "{}")
    ctx = build_token_context_from_snapshot(payload)
    lang = snap.get("language") or ("DA" if country == "Denmark" else "SV")

    rules = frappe.get_all(
        "CRM Email Rule",
        filters={"form_type": snap.form_type, "event_name": event_name, "is_enabled": 1},
        fields=["name", "rule_name", "form_type", "email_template", "event_name", "delivery_method", "country", "is_enabled"],
    )

    logs_created: list[dict[str, Any]] = []
    skipped_duplicates: list[str] = []

    for rule in rules:
        if not _rule_matches(rule, form_type=snap.form_type, event_name=event_name, delivery_method=delivery_method, country=country):
            continue
        tpl_name = rule.get("email_template")
        if not tpl_name or not frappe.db.exists("CRM Email Template", tpl_name):
            continue
        tpl = frappe.get_doc("CRM Email Template", tpl_name).as_dict()
        if not int(tpl.get("is_active") or 0):
            continue
        if tpl.get("language") and tpl.get("language") != lang:
            continue

        # Dedup key uses (source_name, revision, event, message_key) so overlapping rules cannot double-send!
        dedup_key = f"{snap.source_name}:rev{snap.revision_number}:{event_name}:{tpl.get('message_key')}"
        if frappe.db.exists("CRM Email Log", {"dedup_key": dedup_key}) or frappe.db.get_value(
            "CRM Email Log", {"dedup_key": dedup_key}, "name"
        ):
            skipped_duplicates.append(dedup_key)
            continue

        resolved = resolve_deduplicated_recipients(
            to_tokens=_parse_json(tpl.get("to_tokens_json"), []),
            cc_tokens=_parse_json(tpl.get("cc_tokens_json"), []),
            bcc_tokens=_parse_json(tpl.get("bcc_tokens_json"), []),
            token_context=ctx,
            is_admin_invoice_basis=bool(int(tpl.get("is_admin_invoice_basis") or 0)),
        )
        subject = render_template_tokens(tpl.get("subject_template") or "", ctx)
        body = render_template_tokens(tpl.get("body_template") or "", ctx)

        send_res = send_crm_email(
            recipients=resolved["to"],
            cc=resolved["cc"],
            bcc=resolved["bcc"],
            subject=subject,
            message=body,
            reference_doctype=snap.source_doctype,
            reference_name=snap.source_name,
        )

        log_status = "Queued" if send_res.get("sent") else "Blocked (Kill-Switch)"
        log = frappe.new_doc("CRM Email Log")
        log.dedup_key = dedup_key
        log.source_doctype = snap.source_doctype
        log.source_name = snap.source_name
        log.snapshot_ref = snap.name
        log.email_rule = rule["name"]
        log.email_template = tpl_name
        log.to_recipients = ", ".join(resolved["to"])
        log.cc_recipients = ", ".join(resolved["cc"])
        log.bcc_recipients = ", ".join(resolved["bcc"])
        log.subject = subject
        log.body_preview = body
        log.has_pdf_attachment = 1 if int(tpl.get("attach_pdf") or 0) else 0
        log.status = log_status
        log.retry_count = 0
        log.insert(ignore_permissions=True)
        logs_created.append({"log": log.name, "status": log_status, "to": resolved["to"]})

    return {
        "snapshot": snapshot_name,
        "logs": logs_created,
        "skipped_duplicates": skipped_duplicates,
    }


@frappe.whitelist()
@require_crm_permission("can_edit_documents_emails")
def list_email_logs(limit: int = 100) -> list[dict[str, Any]]:
    return frappe.get_all(
        "CRM Email Log",
        fields=[
            "name",
            "dedup_key",
            "source_name",
            "snapshot_ref",
            "to_recipients",
            "cc_recipients",
            "subject",
            "has_pdf_attachment",
            "status",
            "retry_count",
            "last_error",
        ],
        order_by="name desc",
        limit_page_length=int(limit or 100),
    )


@frappe.whitelist()
@require_crm_permission("can_edit_documents_emails")
def retry_email_log(log_name: str) -> dict[str, Any]:
    """Idempotent retry reusing the exact original `CRM Email Log` identity (Rev. 21 p. 63).

    NEVER creates a duplicate order, billing record, or stock movement.
    """
    log = frappe.get_doc("CRM Email Log", log_name)
    to_list = [e.strip() for e in str(log.get("to_recipients") or "").split(",") if e.strip()]
    cc_list = [e.strip() for e in str(log.get("cc_recipients") or "").split(",") if e.strip()]
    bcc_list = [e.strip() for e in str(log.get("bcc_recipients") or "").split(",") if e.strip()]

    send_res = send_crm_email(
        recipients=to_list,
        cc=cc_list,
        bcc=bcc_list,
        subject=log.subject,
        message=log.body_preview or "",
        reference_doctype=log.source_doctype,
        reference_name=log.source_name,
    )
    log.retry_count = int(log.get("retry_count") or 0) + 1
    log.status = "Queued" if send_res.get("sent") else "Blocked (Kill-Switch)"
    log.save(ignore_permissions=True)
    return {
        "log": log.name,
        "dedup_key": log.dedup_key,
        "status": log.status,
        "retry_count": log.retry_count,
    }
