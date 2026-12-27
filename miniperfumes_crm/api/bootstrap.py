from __future__ import annotations

import json
from typing import Any

import frappe

from miniperfumes_crm.miniperfumes_crm.doctype.miniperfumes_settings.miniperfumes_settings import (
    parse_allowed_trial_days,
)
from miniperfumes_crm.permissions.constants import CRM_PERMISSION_FIELDS, ROLE_TEMPLATE_DEFAULTS
from miniperfumes_crm.permissions.guard import (
    get_user_permission_profile,
    require_crm_permission,
)
from miniperfumes_crm.utils.email_guard import is_outbound_email_allowed
from miniperfumes_crm.utils.idempotency import run_idempotent


@frappe.whitelist()
def get_crm_context() -> dict[str, Any]:
    """Bootstrap endpoint for the `/crm` Vue 3 + Frappe UI SPA."""
    user = getattr(getattr(frappe, "session", None), "user", None) or "Guest"
    if user == "Guest":
        frappe.throw("Authentication required.", frappe.PermissionError)

    profile = get_user_permission_profile(user)
    full_name = frappe.db.get_value("User", user, "full_name") or user

    default_wh = (
        frappe.db.get_single_value("MiniPerfumes Settings", "default_warehouse")
        or "Main warehouse - LV"
    )
    raw_trial_days = (
        frappe.db.get_single_value("MiniPerfumes Settings", "allowed_trial_days")
        or "30,60"
    )
    sales_days = int(
        frappe.db.get_single_value("MiniPerfumes Settings", "default_sales_payment_days") or 30
    )
    settlement_days = int(
        frappe.db.get_single_value("MiniPerfumes Settings", "default_settlement_payment_days")
        or 10
    )

    admin_email = frappe.db.get_single_value("MiniPerfumes Settings", "admin_email") or ""
    delivery_manager_email = (
        frappe.db.get_single_value("MiniPerfumes Settings", "delivery_manager_email") or ""
    )

    return {
        "user": {
            "email": user,
            "full_name": full_name,
        },
        "is_active": profile["is_active"],
        "role_template": profile["role_template"],
        "assigned_van": profile["assigned_van"],
        "permissions": profile["permissions"],
        "settings": {
            "default_warehouse": default_wh,
            "allowed_trial_days": parse_allowed_trial_days(raw_trial_days),
            "default_sales_payment_days": sales_days,
            "default_settlement_payment_days": settlement_days,
            "admin_email": admin_email,
            "delivery_manager_email": delivery_manager_email,
            "outbound_email_enabled": is_outbound_email_allowed(),
        },
    }


@frappe.whitelist()
@require_crm_permission("can_manage_settings")
def save_settings(
    default_warehouse: str | None = None,
    allowed_trial_days: str | None = None,
    default_sales_payment_days: int | None = None,
    default_settlement_payment_days: int | None = None,
    admin_email: str | None = None,
    delivery_manager_email: str | None = None,
) -> dict[str, Any]:
    """Update non-mail MiniPerfumes Settings fields from View 31 (email kill-switch stays safeguarded)."""
    doc = frappe.get_doc("MiniPerfumes Settings", "MiniPerfumes Settings")
    if default_warehouse is not None:
        doc.default_warehouse = default_warehouse
    if allowed_trial_days is not None:
        parsed = parse_allowed_trial_days(allowed_trial_days)
        doc.allowed_trial_days = ",".join(str(d) for d in parsed)
    if default_sales_payment_days is not None:
        doc.default_sales_payment_days = int(default_sales_payment_days)
    if default_settlement_payment_days is not None:
        doc.default_settlement_payment_days = int(default_settlement_payment_days)
    if admin_email is not None:
        doc.admin_email = admin_email.strip()
    if delivery_manager_email is not None:
        doc.delivery_manager_email = delivery_manager_email.strip()
    doc.save(ignore_permissions=True)
    return {
        "saved": True,
        "default_warehouse": doc.default_warehouse,
        "allowed_trial_days": parse_allowed_trial_days(doc.allowed_trial_days),
        "default_sales_payment_days": doc.default_sales_payment_days,
        "default_settlement_payment_days": doc.default_settlement_payment_days,
        "admin_email": doc.admin_email,
        "delivery_manager_email": doc.delivery_manager_email,
        "outbound_email_enabled": is_outbound_email_allowed(),
    }


@frappe.whitelist()
@require_crm_permission("can_manage_users")
def list_system_users() -> list[dict[str, Any]]:
    """Return active System Users so admins can assign CRM permissions (View 30 / 64)."""
    return frappe.get_all(
        "User",
        filters={"enabled": 1, "user_type": "System User"},
        fields=["name", "full_name", "email"],
        order_by="full_name asc",
    )


@frappe.whitelist()
def get_home_dashboard() -> dict[str, Any]:
    """Live Home dashboard payload matching View 02 (`02 Hem - arbetsdagens översikt`)."""
    user = getattr(getattr(frappe, "session", None), "user", None) or "Guest"
    if user == "Guest":
        frappe.throw("Authentication required.", frappe.PermissionError)

    profile = get_user_permission_profile(user)
    today = str(getattr(getattr(frappe, "utils", None), "today", lambda: "2026-12-27")())

    # 1. Planned follow-ups & followups today
    customers = frappe.get_all(
        "Customer",
        fields=[
            "name",
            "customer_name",
            "custom_store_name",
            "custom_city",
            "territory",
            "custom_assigned_sales_person",
            "custom_next_followup_date",
        ],
        limit_page_length=500,
    )
    visits = frappe.get_all(
        "Customer Visit",
        fields=["customer", "visit_date"],
        order_by="visit_date desc",
        limit_page_length=500,
    )
    last_visit_map: dict[str, str] = {}
    for v in visits:
        if v.get("customer") and v["customer"] not in last_visit_map:
            last_visit_map[v["customer"]] = str(v.get("visit_date") or "")

    with_followup = [c for c in customers if c.get("custom_next_followup_date")]
    with_followup.sort(key=lambda c: str(c.get("custom_next_followup_date")))
    followups_today = sum(1 for c in with_followup if str(c.get("custom_next_followup_date")) <= today)
    planned_followups = [
        {
            "name": c["name"],
            "shop_name": c.get("custom_store_name") or c.get("customer_name") or c["name"],
            "city": c.get("custom_city") or c.get("territory") or "",
            "sales_person": c.get("custom_assigned_sales_person") or "",
            "followup_date": str(c.get("custom_next_followup_date") or ""),
            "last_visit": last_visit_map.get(c["name"], "—"),
        }
        for c in with_followup[:3]
    ]

    # 2. Active trials (V2 Customer Stand Custody)
    try:
        v2_stands = frappe.get_all(
            "Customer Stand Custody",
            filters={"custody_status": ["in", ["Pending Dispatch", "Dispatched", "On Trial"]]},
            fields=["source_order"],
        )
    except Exception:
        v2_stands = []
    open_trial_orders = {s["source_order"] for s in v2_stands if s.get("source_order")}
    active_trials_count = len(open_trial_orders)

    # 3. Orders to deliver (open dispatches + active reservations)
    dispatches = frappe.get_all(
        "CRM Delivery Dispatch",
        filters={"status": "Dispatched"},
        fields=["sales_order"],
    )
    active_res = frappe.get_all(
        "CRM Stock Reservation",
        filters={"status": ["in", ["Active", "Partially Delivered"]]},
        fields=["sales_order"],
    )
    orders_to_deliver_count = len(
        {r["sales_order"] for r in dispatches if r.get("sales_order")}
        | {r["sales_order"] for r in active_res if r.get("sales_order")}
    )

    # 4. Recent accepted activity feed (`Senaste händelser`)
    try:
        snaps = frappe.get_all(
            "Document Snapshot",
            fields=["name", "form_type", "source_name", "confirmed_at", "customer"],
            order_by="confirmed_at desc",
            limit_page_length=8,
        )
    except Exception:
        snaps = []
    recent_activity = [
        {
            "title": {
                "Sales Order": "Försäljningsorder bekräftad",
                "Trial Order": "Testorder bekräftad",
                "Trial Settlement": "Testavstämning bekräftad",
                "Exchange": "Byte bekräftat",
            }.get(s.get("form_type"), "Dokument bekräftat"),
            "reference": s.get("source_name"),
            "timestamp": str(s.get("confirmed_at") or ""),
            "kind": s.get("form_type"),
        }
        for s in snaps
    ]

    # 5. Your van (`Din bil`) Pocket & Mini totals
    van_wh = profile.get("assigned_van") or "Van - Sales 1 - LV"
    van_bins = frappe.get_all("Bin", filters={"warehouse": van_wh}, fields=["item_code", "actual_qty"])
    item_types = {
        it["item_code"]: it.get("custom_type")
        for it in frappe.get_all("Item", fields=["item_code", "custom_type"])
    }
    van_pocket = 0
    van_mini = 0
    for b in van_bins:
        q = int(round(float(b.get("actual_qty") or 0)))
        t = item_types.get(b.get("item_code"))
        if t == "Pocket":
            van_pocket += q
        elif t == "Mini":
            van_mini += q

    return {
        "kpis": {
            "followups_today": followups_today,
            "active_trials": active_trials_count,
            "orders_to_deliver": orders_to_deliver_count,
        },
        "planned_followups": planned_followups,
        "recent_activity": recent_activity,
        "van": {
            "warehouse": van_wh,
            "pocket_qty": van_pocket,
            "mini_qty": van_mini,
        },
    }


@frappe.whitelist()
@require_crm_permission("can_manage_users")
def list_user_permissions() -> list[dict[str, Any]]:
    """Return all CRM User Permission records for View 30."""
    fields = ["name", "user", "role_template", "assigned_van", "is_active", *CRM_PERMISSION_FIELDS]
    return frappe.get_all("CRM User Permission", fields=fields, order_by="user asc")


@frappe.whitelist()
@require_crm_permission("can_manage_users")
def save_user_permission(
    user: str,
    role_template: str = "Salesperson",
    assigned_van: str | None = None,
    is_active: int = 1,
    permissions: dict[str, Any] | None = None,
    idempotency_key: str | None = None,
) -> dict[str, Any]:
    """Create or update a user's 13 CRM permission flags (View 30 / 64)."""
    if isinstance(permissions, str):
        permissions = json.loads(permissions)

    if role_template not in ROLE_TEMPLATE_DEFAULTS:
        frappe.throw(f"Invalid role_template: {role_template}")

    payload = {
        "user": user,
        "role_template": role_template,
        "assigned_van": assigned_van,
        "is_active": int(is_active),
        "permissions": permissions or {},
    }

    def _apply() -> dict[str, Any]:
        if frappe.db.exists("CRM User Permission", user):
            doc = frappe.get_doc("CRM User Permission", user)
        else:
            doc = frappe.new_doc("CRM User Permission")
            doc.user = user

        doc.role_template = role_template
        doc.assigned_van = assigned_van
        doc.is_active = 1 if int(is_active) else 0

        if permissions is not None:
            for field in CRM_PERMISSION_FIELDS:
                if field in permissions:
                    setattr(doc, field, 1 if int(permissions[field] or 0) else 0)
        elif doc.is_new():
            doc.apply_role_template_defaults()

        doc.save(ignore_permissions=True)
        return {
            "reference_doctype": "CRM User Permission",
            "reference_name": doc.name,
            "profile": get_user_permission_profile(user),
        }

    if idempotency_key:
        return run_idempotent(
            idempotency_key=idempotency_key,
            endpoint="miniperfumes_crm.api.bootstrap.save_user_permission",
            payload=payload,
            handler=_apply,
            required_permission="can_manage_users",
        )
    return _apply()
