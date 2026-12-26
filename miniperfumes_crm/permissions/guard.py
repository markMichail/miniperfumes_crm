from __future__ import annotations

from functools import wraps
from typing import Any, Callable

import frappe

from miniperfumes_crm.permissions.constants import CRM_PERMISSION_FIELDS


def _resolve_user(user: str | None = None) -> str:
    return user or getattr(getattr(frappe, "session", None), "user", None) or "Guest"


def _is_system_manager(user: str) -> bool:
    if user == "Administrator":
        return True
    try:
        roles = frappe.get_roles(user) or []
    except Exception:
        roles = []
    return "System Manager" in roles


def get_user_permission_profile(user: str | None = None) -> dict[str, Any]:
    """Return resolved server-side permission profile for `user`."""
    resolved_user = _resolve_user(user)
    if resolved_user == "Guest":
        return {
            "user": "Guest",
            "is_active": False,
            "role_template": None,
            "assigned_van": None,
            "has_explicit_profile": False,
            "permissions": {field: False for field in CRM_PERMISSION_FIELDS},
        }

    # Administrator always has full access
    if resolved_user == "Administrator":
        return {
            "user": "Administrator",
            "is_active": True,
            "role_template": "Administrator",
            "assigned_van": None,
            "has_explicit_profile": False,
            "permissions": {field: True for field in CRM_PERMISSION_FIELDS},
        }

    # Check if User account itself is disabled
    user_enabled = frappe.db.get_value("User", resolved_user, "enabled")
    if user_enabled is not None and int(user_enabled) == 0:
        return {
            "user": resolved_user,
            "is_active": False,
            "role_template": None,
            "assigned_van": None,
            "has_explicit_profile": False,
            "permissions": {field: False for field in CRM_PERMISSION_FIELDS},
        }

    fields = ["name", "role_template", "assigned_van", "is_active", *CRM_PERMISSION_FIELDS]
    record = frappe.db.get_value(
        "CRM User Permission",
        {"user": resolved_user},
        fields,
        as_dict=True,
    )

    if record:
        is_active = bool(int(record.get("is_active") or 0))
        permissions = {
            field: bool(is_active and int(record.get(field) or 0))
            for field in CRM_PERMISSION_FIELDS
        }
        return {
            "user": resolved_user,
            "is_active": is_active,
            "role_template": record.get("role_template"),
            "assigned_van": record.get("assigned_van"),
            "has_explicit_profile": True,
            "permissions": permissions,
        }

    # Fallback before profiles are seeded: System Manager retains admin access; all others fail closed.
    if _is_system_manager(resolved_user):
        return {
            "user": resolved_user,
            "is_active": True,
            "role_template": "Administrator",
            "assigned_van": None,
            "has_explicit_profile": False,
            "permissions": {field: True for field in CRM_PERMISSION_FIELDS},
        }

    return {
        "user": resolved_user,
        "is_active": False,
        "role_template": None,
        "assigned_van": None,
        "has_explicit_profile": False,
        "permissions": {field: False for field in CRM_PERMISSION_FIELDS},
    }


def has_crm_permission(permission_key: str, user: str | None = None) -> bool:
    if permission_key not in CRM_PERMISSION_FIELDS:
        raise ValueError(f"Unknown CRM permission key: {permission_key}")
    profile = get_user_permission_profile(user)
    return bool(profile["is_active"] and profile["permissions"].get(permission_key, False))


def has_any_crm_permission(permission_keys: tuple[str, ...] | list[str], user: str | None = None) -> bool:
    profile = get_user_permission_profile(user)
    if not profile["is_active"]:
        return False
    for key in permission_keys:
        if key not in CRM_PERMISSION_FIELDS:
            raise ValueError(f"Unknown CRM permission key: {key}")
        if profile["permissions"].get(key, False):
            return True
    return False


def assert_crm_permission(permission_key: str, user: str | None = None) -> None:
    if not has_crm_permission(permission_key, user=user):
        resolved_user = _resolve_user(user)
        frappe.throw(
            f"User '{resolved_user}' does not have required CRM permission: {permission_key}",
            frappe.PermissionError,
        )


def require_crm_permission(*permission_keys: str, require_all: bool = True) -> Callable:
    """Decorator enforcing server-side CRM permissions on whitelisted endpoints."""
    for key in permission_keys:
        if key not in CRM_PERMISSION_FIELDS:
            raise ValueError(f"Unknown CRM permission key: {key}")

    def decorator(fn: Callable) -> Callable:
        @wraps(fn)
        def wrapper(*args, **kwargs):
            user = _resolve_user()
            if user == "Guest":
                frappe.throw("Authentication required.", frappe.PermissionError)

            if require_all:
                for key in permission_keys:
                    assert_crm_permission(key, user=user)
            else:
                if not has_any_crm_permission(permission_keys, user=user):
                    frappe.throw(
                        f"User '{user}' lacks any of required CRM permissions: {', '.join(permission_keys)}",
                        frappe.PermissionError,
                    )
            return fn(*args, **kwargs)

        return wrapper

    return decorator
