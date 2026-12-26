from __future__ import annotations

from typing import Any

import frappe


def _to_int(val: Any) -> int:
    try:
        return int(val or 0)
    except (TypeError, ValueError):
        return 0


def is_outbound_email_allowed() -> bool:
    """Dual kill-switch: outbound CRM email is blocked unless BOTH
    site_config.json (`enable_crm_outbound_email=1`) AND
    `MiniPerfumes Settings.enable_outbound_email=1` are explicitly enabled.
    """
    site_flag = _to_int((getattr(frappe, "conf", None) or {}).get("enable_crm_outbound_email"))
    if site_flag != 1:
        return False

    settings_flag = _to_int(
        frappe.db.get_single_value("MiniPerfumes Settings", "enable_outbound_email")
    )
    return settings_flag == 1


def send_crm_email(
    *,
    recipients: list[str],
    subject: str,
    message: str,
    cc: list[str] | None = None,
    bcc: list[str] | None = None,
    attachments: list[dict[str, Any]] | None = None,
    reference_doctype: str | None = None,
    reference_name: str | None = None,
    sender: str | None = None,
) -> dict[str, Any]:
    """Safe wrapper around `frappe.sendmail` that respects the dual outbound kill-switch."""
    if not is_outbound_email_allowed():
        return {
            "sent": False,
            "blocked_by_kill_switch": True,
            "recipients": recipients,
            "subject": subject,
        }

    frappe.sendmail(
        recipients=recipients,
        cc=cc or [],
        bcc=bcc or [],
        sender=sender,
        subject=subject,
        message=message,
        attachments=attachments or [],
        reference_doctype=reference_doctype,
        reference_name=reference_name,
        now=False,
    )
    return {
        "sent": True,
        "blocked_by_kill_switch": False,
        "recipients": recipients,
        "subject": subject,
    }
