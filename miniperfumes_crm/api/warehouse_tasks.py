from __future__ import annotations

from typing import Any

import frappe

from miniperfumes_crm.miniperfumes_crm.doctype.warehouse_task.warehouse_task import (
    VALID_TASK_STATUSES,
)
from miniperfumes_crm.permissions.guard import require_crm_permission
from miniperfumes_crm.utils.doc_helpers import append_child_row, set_child_rows


def _now_str() -> str:
    utils = getattr(frappe, "utils", None)
    if utils and hasattr(utils, "now_datetime"):
        return str(utils.now_datetime())
    return "2026-12-27 00:00:00"


@frappe.whitelist()
@require_crm_permission("can_view_stock", "can_record_stock_movements", "can_manage_deliveries", require_all=False)
def list_warehouse_tasks(status: str | None = None, assigned_to: str | None = None) -> list[dict[str, Any]]:
    filters: dict[str, Any] = {}
    if status:
        filters["status"] = status
    if assigned_to:
        filters["assigned_to"] = assigned_to
    return frappe.get_all(
        "Warehouse Task",
        filters=filters,
        fields=[
            "name",
            "title",
            "status",
            "assigned_to",
            "due_date",
            "warehouse",
            "item_code",
            "instructions",
            "completed_by",
            "completed_at",
        ],
        order_by="due_date asc",
    )


@frappe.whitelist()
@require_crm_permission("can_record_stock_movements", "can_manage_deliveries", require_all=False)
def create_warehouse_task(
    title: str,
    instructions: str = "",
    assigned_to: str | None = None,
    due_date: str | None = None,
    warehouse: str | None = None,
    item_code: str | None = None,
    reference_doctype: str | None = None,
    reference_name: str | None = None,
) -> dict[str, Any]:
    """Create an internal warehouse task. Strictly never creates any stock movement."""
    doc = frappe.new_doc("Warehouse Task")
    doc.title = (title or "").strip()
    doc.instructions = instructions
    doc.status = "To do"
    doc.assigned_to = assigned_to
    doc.due_date = due_date
    doc.warehouse = warehouse
    doc.item_code = item_code
    doc.reference_doctype = reference_doctype
    doc.reference_name = reference_name
    set_child_rows(doc, "comments", [])
    doc.insert(ignore_permissions=True)
    return {"task": doc.name, "status": doc.status}


@frappe.whitelist()
@require_crm_permission("can_record_stock_movements", "can_manage_deliveries", require_all=False)
def update_warehouse_task_status(task_name: str, status: str) -> dict[str, Any]:
    """Update task status (`To do` / `Ongoing` / `Done`). Strictly never creates any stock movement."""
    if status not in VALID_TASK_STATUSES:
        frappe.throw(f"Invalid status '{status}'.")
    doc = frappe.get_doc("Warehouse Task", task_name)
    user = getattr(getattr(frappe, "session", None), "user", None) or "Administrator"
    doc.status = status
    if status == "Done":
        doc.completed_by = user
        doc.completed_at = _now_str()
    else:
        doc.completed_by = None
        doc.completed_at = None
    doc.save(ignore_permissions=True)
    return {
        "task": doc.name,
        "status": doc.status,
        "completed_by": doc.completed_by,
        "completed_at": doc.completed_at,
    }


@frappe.whitelist()
@require_crm_permission("can_record_stock_movements", "can_manage_deliveries", require_all=False)
def add_warehouse_task_comment(task_name: str, message: str) -> dict[str, Any]:
    """Append an internal timestamped comment. Strictly never creates any stock movement."""
    clean = (message or "").strip()
    if not clean:
        frappe.throw("Comment message cannot be empty.")
    doc = frappe.get_doc("Warehouse Task", task_name)
    user = getattr(getattr(frappe, "session", None), "user", None) or "Administrator"
    ts = _now_str()
    append_child_row(doc, "comments", {"comment_by": user, "commented_at": ts, "message": clean})
    doc.save(ignore_permissions=True)
    return {"task": doc.name, "comment_count": len(doc.get("comments") or []), "comment_by": user, "commented_at": ts}
