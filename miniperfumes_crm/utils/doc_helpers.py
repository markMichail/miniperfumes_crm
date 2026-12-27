from __future__ import annotations

from typing import Any


def set_child_rows(doc: Any, fieldname: str, rows: list[dict[str, Any]]) -> None:
    """Safely replace a Frappe child table using `.set(..., [])` + `.append(...)`.

    In real Frappe 16, assigning plain Python dicts directly (`doc.items = [{...}]`)
    crashes with `'dict' object has no attribute 'is_new'`. Always use `append()`.
    """
    if hasattr(doc, "set"):
        doc.set(fieldname, [])
    else:
        setattr(doc, fieldname, [])

    for row in rows or []:
        data = row.as_dict() if hasattr(row, "as_dict") else dict(row)
        if hasattr(doc, "append"):
            doc.append(fieldname, data)
        else:
            existing = getattr(doc, fieldname, None)
            if existing is None:
                existing = []
                setattr(doc, fieldname, existing)
            existing.append(data)


def append_child_row(doc: Any, fieldname: str, row: dict[str, Any]) -> None:
    """Safely append one row to a Frappe child table."""
    data = row.as_dict() if hasattr(row, "as_dict") else dict(row)
    if hasattr(doc, "append"):
        doc.append(fieldname, data)
    else:
        existing = list(getattr(doc, fieldname, None) or [])
        existing.append(data)
        setattr(doc, fieldname, existing)
