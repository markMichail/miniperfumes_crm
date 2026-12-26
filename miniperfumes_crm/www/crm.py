from __future__ import annotations

import hashlib
from pathlib import Path

import frappe

no_cache = 1


def _asset_version() -> str:
    js_path = Path(frappe.get_app_path("miniperfumes_crm", "public", "frontend", "assets", "crm.js"))
    if js_path.exists():
        return hashlib.sha256(js_path.read_bytes()).hexdigest()[:10]
    return "dev"


def get_context(context):
    if frappe.session.user == "Guest":
        frappe.local.flags.redirect_location = "/login?redirect-to=/crm"
        raise frappe.Redirect

    context.no_cache = 1
    context.csrf_token = frappe.sessions.get_csrf_token()
    context.asset_version = _asset_version()
    context.title = "MiniPerfumes.se CRM"
    return context
