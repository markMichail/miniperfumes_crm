from __future__ import annotations

import hashlib
import json
from typing import Any, Callable

import frappe

from miniperfumes_crm.permissions.guard import assert_crm_permission


def compute_request_hash(payload: Any) -> str:
    canonical = json.dumps(payload, sort_keys=True, separators=(",", ":"), default=str)
    return hashlib.sha256(canonical.encode("utf-8")).hexdigest()


def run_idempotent(
    *,
    idempotency_key: str,
    endpoint: str,
    payload: Any,
    handler: Callable[[], dict[str, Any]],
    required_permission: str | None = None,
    user: str | None = None,
) -> dict[str, Any]:
    """Execute `handler` at most once per `(idempotency_key, user, endpoint, payload)`.

    Always re-validates live user permissions BEFORE returning any cached replay
    (Rev. 21 p. 66: offline replay must respect current permissions).
    """
    resolved_user = user or getattr(getattr(frappe, "session", None), "user", None) or "Guest"
    if resolved_user == "Guest":
        frappe.throw("Authentication required.", frappe.PermissionError)

    if required_permission:
        assert_crm_permission(required_permission, user=resolved_user)

    key = (idempotency_key or "").strip()
    if not key:
        frappe.throw("Idempotency key is required.")

    req_hash = compute_request_hash(payload)

    existing = frappe.db.get_value(
        "CRM Idempotency Key",
        key,
        ["name", "user", "endpoint", "request_hash", "status", "response_json"],
        as_dict=True,
    )

    if existing:
        if (
            existing.get("user") != resolved_user
            or existing.get("endpoint") != endpoint
            or existing.get("request_hash") != req_hash
        ):
            frappe.throw(
                "Idempotency key conflict: key already used for a different user, endpoint, or payload."
            )

        status = existing.get("status")
        if status == "Completed":
            stored = json.loads(existing.get("response_json") or "{}")
            return {**stored, "_replayed": True}
        if status == "In Progress":
            frappe.throw("A request with this idempotency key is currently in progress.")

        # Previous attempt failed: reuse the existing key record safely
        key_name = existing["name"]
        frappe.db.set_value(
            "CRM Idempotency Key",
            key_name,
            {"status": "In Progress", "error_message": None},
        )
    else:
        key_doc = frappe.new_doc("CRM Idempotency Key")
        key_doc.idempotency_key = key
        key_doc.user = resolved_user
        key_doc.endpoint = endpoint
        key_doc.request_hash = req_hash
        key_doc.status = "In Progress"
        key_doc.insert(ignore_permissions=True)
        key_name = key_doc.name

    try:
        result = handler()
        if not isinstance(result, dict):
            result = {"result": result}

        frappe.db.set_value(
            "CRM Idempotency Key",
            key_name,
            {
                "status": "Completed",
                "response_json": json.dumps(result, default=str),
                "reference_doctype": result.get("reference_doctype"),
                "reference_name": result.get("reference_name"),
                "error_message": None,
            },
        )
        return {**result, "_replayed": False}
    except Exception as exc:
        frappe.db.set_value(
            "CRM Idempotency Key",
            key_name,
            {
                "status": "Failed",
                "error_message": str(exc)[:140],
            },
        )
        raise
