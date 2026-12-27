from __future__ import annotations

import copy
import sys
import types
from types import SimpleNamespace
from typing import Any


def install_frappe_stub():
    """Install (or return existing) in-memory Frappe stub for fast standalone unit tests."""
    existing = sys.modules.get("frappe")
    if existing is not None and getattr(existing, "_is_mp_stub", False):
        return existing

    class PermissionError(Exception):
        pass

    class ValidationError(Exception):
        pass

    CHILD_TABLE_FIELDS = frozenset(
        {"items", "outgoing_items", "incoming_items", "barcodes", "slots", "comments", "preset_items"}
    )

    class Document:
        def __init__(self, **kwargs):
            self._is_new = False
            self._before_save = None
            for k, v in kwargs.items():
                if k in CHILD_TABLE_FIELDS and isinstance(v, list):
                    wrapped = [
                        (r if isinstance(r, Document) else Document(**copy.deepcopy(r)))
                        if isinstance(r, (dict, Document))
                        else r
                        for r in v
                    ]
                    setattr(self, k, wrapped)
                else:
                    setattr(self, k, v)

        def is_new(self) -> bool:
            return bool(self._is_new)

        def get(self, key: str, default: Any = None) -> Any:
            return getattr(self, key, default)

        def set(self, key: str, value: Any) -> None:
            if key in CHILD_TABLE_FIELDS and isinstance(value, list):
                wrapped = []
                for r in value:
                    if isinstance(r, Document):
                        wrapped.append(r)
                    elif isinstance(r, dict):
                        child = Document(**copy.deepcopy(r))
                        child._is_new = True
                        wrapped.append(child)
                    else:
                        wrapped.append(r)
                setattr(self, key, wrapped)
            else:
                setattr(self, key, value)

        def append(self, key: str, value: dict[str, Any] | Document) -> "Document":
            existing = getattr(self, key, None)
            if existing is None:
                existing = []
                setattr(self, key, existing)
            child = value if isinstance(value, Document) else Document(**copy.deepcopy(value))
            child._is_new = True
            existing.append(child)
            return child

        def __getitem__(self, key: str) -> Any:
            return getattr(self, key)

        def get_doc_before_save(self):
            return self._before_save

        def as_dict(self) -> dict[str, Any]:
            out: dict[str, Any] = {}
            for k, v in self.__dict__.items():
                if k.startswith("_"):
                    continue
                if isinstance(v, list):
                    out[k] = [r.as_dict() if isinstance(r, Document) else copy.deepcopy(r) for r in v]
                else:
                    out[k] = copy.deepcopy(v)
            return out

    def _assert_real_frappe_child_rows(doc_obj: Any) -> None:
        """Mirror real Frappe 16: raw dicts in child tables crash with `'dict' object has no attribute 'is_new'`."""
        for field in CHILD_TABLE_FIELDS:
            rows = getattr(doc_obj, field, None)
            if isinstance(rows, list):
                for row in rows:
                    row.is_new()

    def _matches_filters(row: dict[str, Any], filters: dict[str, Any] | None) -> bool:
        if not filters:
            return True
        for k, expected in filters.items():
            actual = row.get(k)
            if isinstance(expected, (list, tuple)) and len(expected) == 2:
                op, val = expected
                if op == "!=":
                    if actual == val:
                        return False
                elif op == "in":
                    if actual not in val:
                        return False
                elif op == "=":
                    if actual != val:
                        return False
            else:
                if actual != expected:
                    return False
        return True

    class FakeDB:
        def __init__(self):
            self._savepoints: dict[str, tuple[dict, dict, dict]] = {}
            self._seq: dict[str, int] = {}
            self.reset()

        def reset(self):
            self._savepoints = {}
            self._seq = {}
            self.tables: dict[str, dict[str, dict[str, Any]]] = {
                "User": {
                    "admin@miniperfumes.se": {"name": "admin@miniperfumes.se", "full_name": "Askar", "enabled": 1},
                    "sales1@miniperfumes.se": {"name": "sales1@miniperfumes.se", "full_name": "Miros", "enabled": 1},
                    "warehouse@miniperfumes.se": {"name": "warehouse@miniperfumes.se", "full_name": "Lager", "enabled": 1},
                    "disabled@miniperfumes.se": {"name": "disabled@miniperfumes.se", "full_name": "Disabled", "enabled": 0},
                },
                "CRM User Permission": {},
                "CRM Idempotency Key": {},
                "Customer Company": {},
                "Customer": {},
                "Item": {},
                "Item Barcode": {},
                "Item Price": {},
                "Container Template": {},
                "Order Preset": {},
                "Order Preset Item": {},
                "Preset Configuration Version": {},
                "Preset Version Slot": {},
                "Sales Order Item": {},
                "Delivery Note Item": {},
                "Warehouse": {},
                "Bin": {},
                "Stock Entry": {},
                "Delivery Note": {},
                "CRM Stock Reservation": {},
                "CRM Delivery Dispatch": {},
                "Warehouse Task": {},
                "Sales Order": {},
                "Customer Visit": {},
                "Server Script": {},
                "Customer Stand Custody": {},
                "CRM Billing Record": {},
                "CRM Trial Settlement": {},
                "Product Exchange": {},
                "Document Snapshot": {},
                "CRM Document Template": {},
                "CRM Email Template": {},
                "CRM Email Rule": {},
                "CRM Email Log": {},
                "CRM Saved Report View": {},
            }
            self.singles: dict[str, dict[str, Any]] = {
                "MiniPerfumes Settings": {
                    "default_warehouse": "Main warehouse - LV",
                    "allowed_trial_days": "30,60",
                    "default_sales_payment_days": 30,
                    "default_settlement_payment_days": 10,
                    "admin_email": "admin@miniperfumes.se",
                    "delivery_manager_email": "delivery@miniperfumes.se",
                    "enable_outbound_email": 0,
                }
            }

        def next_name(self, doctype: str, prefix: str) -> str:
            self._seq[doctype] = self._seq.get(doctype, 0) + 1
            return f"{prefix}-{self._seq[doctype]:05d}"

        def savepoint(self, name: str):
            self._savepoints[name] = (
                copy.deepcopy(self.tables),
                copy.deepcopy(self.singles),
                copy.deepcopy(self._seq),
            )

        def rollback(self, save_point: str | None = None):
            if save_point and save_point in self._savepoints:
                tables, singles, seq = self._savepoints[save_point]
                self.tables = copy.deepcopy(tables)
                self.singles = copy.deepcopy(singles)
                self._seq = copy.deepcopy(seq)

        def get_single_value(self, doctype: str, fieldname: str):
            return self.singles.get(doctype, {}).get(fieldname)

        def exists(self, doctype: str, name_or_filters: str | dict[str, Any]) -> bool:
            table = self.tables.get(doctype, {})
            if isinstance(name_or_filters, dict):
                return any(_matches_filters(row, name_or_filters) for row in table.values())
            return name_or_filters in table

        def get_value(self, doctype: str, filters, fieldname, as_dict: bool = False):
            table = self.tables.get(doctype, {})
            row = None
            if isinstance(filters, str):
                row = table.get(filters)
            elif isinstance(filters, dict):
                for candidate in table.values():
                    if _matches_filters(candidate, filters):
                        row = candidate
                        break
            if row is None:
                return None
            if isinstance(fieldname, (list, tuple)):
                result = {f: row.get(f) for f in fieldname}
                return result if as_dict else tuple(result[f] for f in fieldname)
            return row.get(fieldname)

        def set_value(self, doctype: str, name: str, field_or_dict, value: Any = None, update_modified: bool = True):
            row = self.tables.setdefault(doctype, {}).setdefault(name, {"name": name})
            if isinstance(field_or_dict, dict):
                row.update(field_or_dict)
            else:
                row[field_or_dict] = value

    fake_db = FakeDB()
    sent_emails: list[dict] = []
    user_roles: dict[str, list[str]] = {
        "admin@miniperfumes.se": ["System Manager"],
        "sales1@miniperfumes.se": ["Sales Person"],
        "warehouse@miniperfumes.se": ["Stock User"],
        "disabled@miniperfumes.se": ["Sales Person"],
    }

    frappe_mod = types.ModuleType("frappe")
    frappe_mod._is_mp_stub = True
    frappe_mod.PermissionError = PermissionError
    frappe_mod.ValidationError = ValidationError
    frappe_mod.db = fake_db
    frappe_mod.conf = {"enable_crm_outbound_email": 0}
    frappe_mod.session = SimpleNamespace(user="Administrator")
    frappe_mod._sent_emails = sent_emails
    frappe_mod._user_roles = user_roles

    def _throw(msg, exc=ValidationError):
        raise exc(msg)

    def _whitelist(*args, **kwargs):
        def _dec(fn):
            return fn
        return _dec

    def _get_roles(user=None):
        return list(user_roles.get(user or frappe_mod.session.user, []))

    def _sync_child_tables(doctype: str, name: str, data: dict[str, Any]):
        if doctype == "Item" and "barcodes" in data:
            # Replace Item Barcode rows for this parent
            ib = fake_db.tables.setdefault("Item Barcode", {})
            for k in [k for k, v in ib.items() if v.get("parent") == name]:
                del ib[k]
            for idx, b in enumerate(data.get("barcodes") or [], 1):
                code = (b.get("barcode") or "").strip()
                if code:
                    row_id = f"{name}-BC-{idx}"
                    ib[row_id] = {"name": row_id, "parent": name, "barcode": code}
        if doctype == "Preset Configuration Version" and "slots" in data:
            pvs = fake_db.tables.setdefault("Preset Version Slot", {})
            for k in [k for k, v in pvs.items() if v.get("parent") == name]:
                del pvs[k]
            for idx, s in enumerate(data.get("slots") or [], 1):
                row_id = f"{name}-SLOT-{idx}"
                pvs[row_id] = {"name": row_id, "parent": name, **s}

    def _adjust_bin(item_code: str, warehouse: str, delta: float):
        key = f"{item_code}::{warehouse}"
        bins = fake_db.tables.setdefault("Bin", {})
        row = bins.setdefault(key, {"name": key, "item_code": item_code, "warehouse": warehouse, "actual_qty": 0.0})
        new_qty = round(float(row["actual_qty"]) + float(delta), 6)
        if new_qty < -1e-6:
            raise ValidationError(f"Negative stock not allowed for {item_code} in {warehouse} ({new_qty})")
        row["actual_qty"] = max(0.0, new_qty)

    def _apply_stock_movement(doctype: str, data: dict[str, Any]):
        if doctype == "Stock Entry":
            for it in data.get("items") or []:
                ic = it["item_code"]
                qty = float(it["qty"])
                if it.get("s_warehouse"):
                    _adjust_bin(ic, it["s_warehouse"], -qty)
                if it.get("t_warehouse"):
                    _adjust_bin(ic, it["t_warehouse"], qty)
        elif doctype == "Delivery Note":
            for it in data.get("items") or []:
                ic = it["item_code"]
                qty = float(it["qty"])
                wh = it.get("warehouse") or data.get("set_warehouse")
                if wh:
                    _adjust_bin(ic, wh, -qty)

    def _apply_doctype_validate(doctype: str, doc_obj: Any):
        if doctype == "CRM Stock Reservation":
            reserved = float(doc_obj.get("reserved_qty") or 0)
            testers = float(doc_obj.get("reserved_tester_qty") or 0)
            delivered = float(doc_obj.get("delivered_qty") or 0)
            cancelled = float(doc_obj.get("cancelled_qty") or 0)
            if reserved <= 0:
                raise ValidationError("Reserved quantity must be > 0.")
            if testers < 0 or testers > reserved:
                raise ValidationError("Invalid tester qty.")
            if delivered + cancelled > reserved + 1e-6:
                raise ValidationError("Delivered + cancelled exceeds reserved.")
            rem = max(0.0, round(reserved - delivered - cancelled, 6))
            doc_obj.remaining_qty = rem
            if rem == 0:
                doc_obj.status = "Fulfilled" if delivered > 0 else "Cancelled"
            elif delivered > 0:
                doc_obj.status = "Partially Delivered"
            else:
                doc_obj.status = "Active"
        elif doctype == "Warehouse Task":
            if not (doc_obj.get("title") or "").strip():
                raise ValidationError("Task title is required.")
        elif doctype == "Document Snapshot":
            if not doc_obj.is_new():
                raise ValidationError("Document Snapshot is immutable and cannot be edited. Create a new revision instead.")

    def _make_doc_wrapper(doctype: str, initial: dict[str, Any] | None = None, is_new: bool = True):
        class _Doc(Document):
            def insert(self, ignore_permissions=False):
                _assert_real_frappe_child_rows(self)
                data = self.as_dict()
                if doctype == "CRM Idempotency Key":
                    name = data.get("idempotency_key")
                elif doctype == "CRM User Permission":
                    name = data.get("user")
                elif doctype == "Item":
                    name = data.get("item_code") or data.get("name")
                elif doctype == "Customer":
                    name = data.get("name") or data.get("customer_name")
                elif doctype == "Order Preset":
                    name = data.get("name") or data.get("preset_name")
                elif doctype == "Warehouse":
                    wh_name = data.get("warehouse_name") or data.get("name")
                    name = wh_name if str(wh_name).endswith(" - LV") else f"{wh_name} - LV"
                elif doctype == "Customer Company":
                    name = data.get("name") or fake_db.next_name(doctype, "COMP")
                elif doctype == "Preset Configuration Version":
                    name = data.get("name") or fake_db.next_name(doctype, "PCV")
                elif doctype == "CRM Stock Reservation":
                    name = data.get("name") or fake_db.next_name(doctype, "CRES")
                elif doctype == "CRM Delivery Dispatch":
                    name = data.get("name") or fake_db.next_name(doctype, "CDISP")
                elif doctype == "Warehouse Task":
                    name = data.get("name") or fake_db.next_name(doctype, "WTASK")
                elif doctype == "Stock Entry":
                    name = data.get("name") or fake_db.next_name(doctype, "MAT-STE")
                elif doctype == "Delivery Note":
                    name = data.get("name") or fake_db.next_name(doctype, "MAT-DN")
                elif doctype == "Sales Order":
                    prefix = "TMP" if "TMP" in str(data.get("naming_series") or "") else "MPS"
                    name = data.get("name") or fake_db.next_name(doctype, prefix)
                elif doctype == "Customer Visit":
                    name = data.get("name") or fake_db.next_name(doctype, "VISIT")
                elif doctype == "Customer Stand Custody":
                    name = data.get("name") or fake_db.next_name(doctype, "CSTND")
                elif doctype == "CRM Billing Record":
                    name = data.get("name") or fake_db.next_name(doctype, "CBILL")
                elif doctype == "CRM Trial Settlement":
                    name = data.get("name") or fake_db.next_name(doctype, "CSET")
                elif doctype == "Product Exchange":
                    name = data.get("name") or fake_db.next_name(doctype, "CEXCH")
                elif doctype == "Document Snapshot":
                    name = data.get("name") or fake_db.next_name(doctype, "DSNAP")
                elif doctype == "CRM Document Template":
                    name = data.get("name") or fake_db.next_name(doctype, "CDTPL")
                elif doctype == "CRM Email Template":
                    name = data.get("name") or fake_db.next_name(doctype, "CETPL")
                elif doctype == "CRM Email Rule":
                    name = data.get("name") or fake_db.next_name(doctype, "CERUL")
                elif doctype == "CRM Email Log":
                    name = data.get("name") or fake_db.next_name(doctype, "CELOG")
                elif doctype == "CRM Saved Report View":
                    name = data.get("name") or fake_db.next_name(doctype, "CRVIEW")
                else:
                    name = data.get("name") or fake_db.next_name(doctype, "DOC")

                self.name = name
                _apply_doctype_validate(doctype, self)
                if hasattr(self, "validate"):
                    self.validate()
                data = self.as_dict()
                data["name"] = name

                if name in fake_db.tables.setdefault(doctype, {}):
                    raise ValidationError(f"Duplicate primary key: {name}")
                fake_db.tables[doctype][name] = copy.deepcopy(data)
                _sync_child_tables(doctype, name, data)
                self._is_new = False
                self._before_save = _Doc(**copy.deepcopy(data))
                return self

            def save(self, ignore_permissions=False):
                if self._is_new:
                    return self.insert(ignore_permissions=ignore_permissions)
                _assert_real_frappe_child_rows(self)
                _apply_doctype_validate(doctype, self)
                if hasattr(self, "validate"):
                    self.validate()
                data = self.as_dict()
                fake_db.tables.setdefault(doctype, {})[self.name] = copy.deepcopy(data)
                _sync_child_tables(doctype, self.name, data)
                self._before_save = _Doc(**copy.deepcopy(data))
                return self

            def submit(self):
                self.docstatus = 1
                data = self.as_dict()
                _apply_stock_movement(doctype, data)
                fake_db.tables.setdefault(doctype, {})[self.name] = copy.deepcopy(data)
                return self

        d = _Doc(**copy.deepcopy(initial or {}))
        d._doctype = doctype
        d._is_new = is_new
        if not is_new and initial is not None:
            d._before_save = _Doc(**copy.deepcopy(initial))
        return d

    def _new_doc(doctype: str):
        return _make_doc_wrapper(doctype, initial={}, is_new=True)

    def _get_doc(doctype: str, name: str):
        table = fake_db.tables.get(doctype, {})
        if name not in table:
            raise ValidationError(f"{doctype} '{name}' not found")
        return _make_doc_wrapper(doctype, initial=table[name], is_new=False)

    def _get_all(
        doctype: str,
        filters: dict[str, Any] | None = None,
        fields: list[str] | None = None,
        order_by: str | None = None,
        limit_page_length: int | None = None,
    ):
        rows = [
            copy.deepcopy(r)
            for r in fake_db.tables.get(doctype, {}).values()
            if _matches_filters(r, filters)
        ]
        if order_by:
            parts = order_by.strip().split()
            key_field = parts[0]
            reverse = len(parts) > 1 and parts[1].lower() == "desc"
            rows.sort(key=lambda r: (r.get(key_field) is None, r.get(key_field)), reverse=reverse)
        if limit_page_length is not None:
            rows = rows[: int(limit_page_length)]
        if fields:
            return [{f: r.get(f) for f in fields} for r in rows]
        return rows

    def _sendmail(**kwargs):
        sent_emails.append(kwargs)

    frappe_mod.throw = _throw
    frappe_mod.whitelist = _whitelist
    frappe_mod.get_roles = _get_roles
    frappe_mod.new_doc = _new_doc
    frappe_mod.get_doc = _get_doc
    frappe_mod.get_all = _get_all
    frappe_mod.sendmail = _sendmail

    model_mod = types.ModuleType("frappe.model")
    doc_mod = types.ModuleType("frappe.model.document")
    doc_mod.Document = Document

    sys.modules["frappe"] = frappe_mod
    sys.modules["frappe.model"] = model_mod
    sys.modules["frappe.model.document"] = doc_mod
    return frappe_mod
