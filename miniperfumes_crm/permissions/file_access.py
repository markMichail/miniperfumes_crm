from __future__ import annotations

from typing import Any

import frappe

from miniperfumes_crm.permissions.guard import (
    get_user_permission_profile,
    has_any_crm_permission,
)

# Private files attached to these DocTypes are guarded by server-side CRM permissions.
CRM_PRIVATE_FILE_PERMISSIONS: dict[str, tuple[str, ...]] = {
    "Customer": ("can_view_customers", "can_edit_customers"),
    "Customer Company": ("can_view_customers", "can_edit_customers"),
    "Customer Visit": ("can_view_customers", "can_create_edit_forms"),
    "Customer Agreement": ("can_view_customers", "can_create_edit_forms"),
    "Sales Order": ("can_create_edit_forms", "can_manage_deliveries", "can_view_customers"),
    "Delivery Note": ("can_manage_deliveries", "can_create_edit_forms", "can_view_customers"),
    "Test Settlement": ("can_create_edit_forms", "can_view_customers"),
    "Product Exchange": ("can_create_edit_forms", "can_manage_deliveries", "can_view_stock"),
    "Document Snapshot": ("can_create_edit_forms", "can_view_customers", "can_edit_documents_emails"),
    "CRM Document Template": ("can_edit_documents_emails",),
    "CRM Email Template": ("can_edit_documents_emails",),
    "CRM Email Log": ("can_edit_documents_emails",),
    "MiniPerfumes Settings": ("can_manage_settings",),
}


def has_file_permission(doc: Any, ptype: str = "read", user: str | None = None) -> bool | None:
    """Frappe `has_permission` hook for `File`.

    Returns:
      - `None` to defer to standard Frappe/ERPNext permission rules for public files
        or files outside CRM-managed DocTypes (preserving legacy Desk behavior).
      - `True`/`False` for private files attached to CRM-managed DocTypes.
    """
    if not doc or not int(getattr(doc, "is_private", 0) or 0):
        return None

    attached_dt = getattr(doc, "attached_to_doctype", None)
    if attached_dt not in CRM_PRIVATE_FILE_PERMISSIONS:
        return None

    resolved_user = user or getattr(getattr(frappe, "session", None), "user", None) or "Guest"
    if resolved_user == "Guest":
        return False

    profile = get_user_permission_profile(resolved_user)
    # Defer for legacy Desk users who do not yet have a CRM User Permission record
    # unless they are explicitly inactive or have a CRM User Permission profile.
    if not profile["has_explicit_profile"] and resolved_user != "Administrator":
        # Non-System Manager without CRM profile accessing strictly V2 DocTypes is denied
        v2_only_doctypes = {
            "Document Snapshot",
            "Product Exchange",
            "CRM Document Template",
            "CRM Email Template",
            "CRM Email Log",
            "MiniPerfumes Settings",
            "Customer Company",
        }
        if attached_dt in v2_only_doctypes:
            return has_any_crm_permission(CRM_PRIVATE_FILE_PERMISSIONS[attached_dt], user=resolved_user)
        return None

    required = CRM_PRIVATE_FILE_PERMISSIONS[attached_dt]
    return has_any_crm_permission(required, user=resolved_user)
