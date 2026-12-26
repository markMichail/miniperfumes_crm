from __future__ import annotations

import json
import pathlib
import sys
import types
import unittest
from types import SimpleNamespace


def _install_frappe_stub():
    """Install a lightweight in-memory Frappe stub so Phase 0 logic can be tested without a bench."""

    class PermissionError(Exception):
        pass

    class ValidationError(Exception):
        pass

    class Document:
        def __init__(self, **kwargs):
            for k, v in kwargs.items():
                setattr(self, k, v)

    class FakeDB:
        def __init__(self):
            self.reset()

        def reset(self):
            self.tables: dict[str, dict[str, dict]] = {
                "User": {
                    "admin@miniperfumes.se": {"name": "admin@miniperfumes.se", "full_name": "Askar", "enabled": 1},
                    "sales1@miniperfumes.se": {"name": "sales1@miniperfumes.se", "full_name": "Miros", "enabled": 1},
                    "warehouse@miniperfumes.se": {"name": "warehouse@miniperfumes.se", "full_name": "Lager", "enabled": 1},
                    "disabled@miniperfumes.se": {"name": "disabled@miniperfumes.se", "full_name": "Disabled", "enabled": 0},
                },
                "CRM User Permission": {},
                "CRM Idempotency Key": {},
            }
            self.singles: dict[str, dict] = {
                "MiniPerfumes Settings": {
                    "default_warehouse": "Main warehouse - LV",
                    "allowed_trial_days": "30,60",
                    "default_sales_payment_days": 30,
                    "default_settlement_payment_days": 10,
                    "enable_outbound_email": 0,
                }
            }

        def get_single_value(self, doctype: str, fieldname: str):
            return self.singles.get(doctype, {}).get(fieldname)

        def exists(self, doctype: str, name: str) -> bool:
            return name in self.tables.get(doctype, {})

        def get_value(self, doctype: str, filters, fieldname, as_dict: bool = False):
            table = self.tables.get(doctype, {})
            row = None
            if isinstance(filters, str):
                row = table.get(filters)
            elif isinstance(filters, dict):
                for candidate in table.values():
                    if all(candidate.get(k) == v for k, v in filters.items()):
                        row = candidate
                        break
            if row is None:
                return None
            if isinstance(fieldname, (list, tuple)):
                result = {f: row.get(f) for f in fieldname}
                return result if as_dict else tuple(result[f] for f in fieldname)
            return row.get(fieldname)

        def set_value(self, doctype: str, name: str, values: dict):
            row = self.tables.setdefault(doctype, {}).setdefault(name, {"name": name})
            row.update(values)

    fake_db = FakeDB()
    sent_emails: list[dict] = []
    user_roles: dict[str, list[str]] = {
        "admin@miniperfumes.se": ["System Manager"],
        "sales1@miniperfumes.se": ["Sales Person"],
        "warehouse@miniperfumes.se": ["Stock User"],
        "disabled@miniperfumes.se": ["Sales Person"],
    }

    frappe_mod = types.ModuleType("frappe")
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

    def _new_doc(doctype):
        class _NewDoc:
            def __init__(self):
                self._doctype = doctype
                self._is_new = True

            def is_new(self):
                return self._is_new

            def insert(self, ignore_permissions=False):
                data = {k: v for k, v in self.__dict__.items() if not k.startswith("_")}
                name = data.get("idempotency_key") or data.get("user") or "DOC-1"
                data["name"] = name
                self.name = name
                self._is_new = False
                if name in fake_db.tables.setdefault(doctype, {}):
                    raise ValidationError(f"Duplicate primary key: {name}")
                fake_db.tables[doctype][name] = data
                return self

            def save(self, ignore_permissions=False):
                return self.insert(ignore_permissions=ignore_permissions)

        return _NewDoc()

    def _sendmail(**kwargs):
        sent_emails.append(kwargs)

    frappe_mod.throw = _throw
    frappe_mod.whitelist = _whitelist
    frappe_mod.get_roles = _get_roles
    frappe_mod.new_doc = _new_doc
    frappe_mod.sendmail = _sendmail

    model_mod = types.ModuleType("frappe.model")
    doc_mod = types.ModuleType("frappe.model.document")
    doc_mod.Document = Document

    sys.modules["frappe"] = frappe_mod
    sys.modules["frappe.model"] = model_mod
    sys.modules["frappe.model.document"] = doc_mod
    return frappe_mod


frappe = _install_frappe_stub()

from miniperfumes_crm.api.bootstrap import get_crm_context  # noqa: E402
from miniperfumes_crm.miniperfumes_crm.doctype.miniperfumes_settings.miniperfumes_settings import (  # noqa: E402
    parse_allowed_trial_days,
)
from miniperfumes_crm.permissions.constants import (  # noqa: E402
    CRM_PERMISSION_FIELDS,
    ROLE_TEMPLATE_DEFAULTS,
)
from miniperfumes_crm.permissions.file_access import has_file_permission  # noqa: E402
from miniperfumes_crm.permissions.guard import (  # noqa: E402
    has_crm_permission,
    require_crm_permission,
)
from miniperfumes_crm.utils.email_guard import (  # noqa: E402
    is_outbound_email_allowed,
    send_crm_email,
)
from miniperfumes_crm.utils.idempotency import run_idempotent  # noqa: E402


class TestPhase0SecurityAndPrimitives(unittest.TestCase):
    def setUp(self):
        frappe.db.reset()
        frappe.conf = {"enable_crm_outbound_email": 0}
        frappe.session.user = "Administrator"
        frappe._sent_emails.clear()

    def _seed_user_perm(self, user: str, role_template: str = "Salesperson", is_active: int = 1, **overrides):
        row = {
            "name": user,
            "user": user,
            "role_template": role_template,
            "assigned_van": "Van - Sales 1 - LV",
            "is_active": is_active,
            **ROLE_TEMPLATE_DEFAULTS[role_template],
            **overrides,
        }
        frappe.db.tables["CRM User Permission"][user] = row

    def test_all_13_permissions_defined_and_enforced(self):
        self.assertEqual(len(CRM_PERMISSION_FIELDS), 13)

        # Every single one of the 13 flags must be strictly enforced by @require_crm_permission
        for perm in CRM_PERMISSION_FIELDS:
            @require_crm_permission(perm)
            def _protected():
                return {"ok": True}

            # Grant ONLY this permission -> succeeds
            self._seed_user_perm(
                "sales1@miniperfumes.se",
                role_template="Salesperson",
                **{f: (1 if f == perm else 0) for f in CRM_PERMISSION_FIELDS},
            )
            frappe.session.user = "sales1@miniperfumes.se"
            self.assertEqual(_protected(), {"ok": True})

            # Revoke this permission -> 403 PermissionError
            frappe.db.tables["CRM User Permission"]["sales1@miniperfumes.se"][perm] = 0
            with self.assertRaises(frappe.PermissionError):
                _protected()

    def test_guest_disabled_and_inactive_users_denied(self):
        @require_crm_permission("can_view_customers")
        def _view_customers():
            return True

        # Guest denied
        frappe.session.user = "Guest"
        with self.assertRaises(frappe.PermissionError):
            _view_customers()

        # Disabled User denied even if CRM profile exists
        self._seed_user_perm("disabled@miniperfumes.se", role_template="Administrator", is_active=1)
        frappe.session.user = "disabled@miniperfumes.se"
        with self.assertRaises(frappe.PermissionError):
            _view_customers()

        # Inactive CRM User Permission denied
        self._seed_user_perm("sales1@miniperfumes.se", role_template="Administrator", is_active=0)
        frappe.session.user = "sales1@miniperfumes.se"
        with self.assertRaises(frappe.PermissionError):
            _view_customers()

        # User without explicit profile and without System Manager role fails closed
        frappe.db.tables["CRM User Permission"].pop("sales1@miniperfumes.se", None)
        self.assertFalse(has_crm_permission("can_view_customers", user="sales1@miniperfumes.se"))

    def test_private_file_access_control(self):
        public_doc = SimpleNamespace(is_private=0, attached_to_doctype="Sales Order")
        self.assertIsNone(has_file_permission(public_doc, user="sales1@miniperfumes.se"))

        unrelated_doc = SimpleNamespace(is_private=1, attached_to_doctype="Journal Entry")
        self.assertIsNone(has_file_permission(unrelated_doc, user="sales1@miniperfumes.se"))

        private_snapshot = SimpleNamespace(is_private=1, attached_to_doctype="Document Snapshot")
        self.assertFalse(has_file_permission(private_snapshot, user="Guest"))

        self._seed_user_perm("sales1@miniperfumes.se", role_template="Salesperson", can_view_customers=1)
        self.assertTrue(has_file_permission(private_snapshot, user="sales1@miniperfumes.se"))

        # Revoke customer/form/doc permissions -> denied
        self._seed_user_perm(
            "sales1@miniperfumes.se",
            role_template="Salesperson",
            can_view_customers=0,
            can_create_edit_forms=0,
            can_edit_documents_emails=0,
        )
        self.assertFalse(has_file_permission(private_snapshot, user="sales1@miniperfumes.se"))

    def test_idempotency_replay_conflict_retry_and_permission_recheck(self):
        self._seed_user_perm("sales1@miniperfumes.se", role_template="Salesperson", can_create_edit_forms=1)
        frappe.session.user = "sales1@miniperfumes.se"

        calls = {"count": 0}

        def _create_order():
            calls["count"] += 1
            return {"reference_doctype": "Sales Order", "reference_name": f"MPS-000{calls['count']}"}

        # First call executes handler
        res1 = run_idempotent(
            idempotency_key="key-100",
            endpoint="create_order",
            payload={"customer": "Shop A", "qty": 12},
            handler=_create_order,
            required_permission="can_create_edit_forms",
        )
        self.assertEqual(calls["count"], 1)
        self.assertFalse(res1["_replayed"])
        self.assertEqual(res1["reference_name"], "MPS-0001")

        # Second call with same key & payload replays without re-running handler
        res2 = run_idempotent(
            idempotency_key="key-100",
            endpoint="create_order",
            payload={"qty": 12, "customer": "Shop A"},
            handler=_create_order,
            required_permission="can_create_edit_forms",
        )
        self.assertEqual(calls["count"], 1)
        self.assertTrue(res2["_replayed"])
        self.assertEqual(res2["reference_name"], "MPS-0001")

        # Same key with different payload -> conflict error
        with self.assertRaises(frappe.ValidationError):
            run_idempotent(
                idempotency_key="key-100",
                endpoint="create_order",
                payload={"customer": "Shop A", "qty": 99},
                handler=_create_order,
                required_permission="can_create_edit_forms",
            )

        # Permission revoked before offline replay -> rejected with 403!
        frappe.db.tables["CRM User Permission"]["sales1@miniperfumes.se"]["can_create_edit_forms"] = 0
        with self.assertRaises(frappe.PermissionError):
            run_idempotent(
                idempotency_key="key-100",
                endpoint="create_order",
                payload={"customer": "Shop A", "qty": 12},
                handler=_create_order,
                required_permission="can_create_edit_forms",
            )

        # Failed attempt can be safely retried with same key once fixed
        frappe.db.tables["CRM User Permission"]["sales1@miniperfumes.se"]["can_create_edit_forms"] = 1
        fail_once = {"should_fail": True}

        def _flaky():
            if fail_once["should_fail"]:
                fail_once["should_fail"] = False
                raise RuntimeError("Transient error")
            return {"ok": True}

        with self.assertRaises(RuntimeError):
            run_idempotent(
                idempotency_key="key-retry",
                endpoint="flaky",
                payload={"x": 1},
                handler=_flaky,
                required_permission="can_create_edit_forms",
            )
        recovered = run_idempotent(
            idempotency_key="key-retry",
            endpoint="flaky",
            payload={"x": 1},
            handler=_flaky,
            required_permission="can_create_edit_forms",
        )
        self.assertTrue(recovered["ok"])
        self.assertFalse(recovered["_replayed"])

    def test_dual_outbound_email_kill_switch(self):
        # Default: both off -> blocked
        self.assertFalse(is_outbound_email_allowed())
        res = send_crm_email(recipients=["test@example.com"], subject="Test", message="Body")
        self.assertFalse(res["sent"])
        self.assertTrue(res["blocked_by_kill_switch"])
        self.assertEqual(len(frappe._sent_emails), 0)

        # Only site_config on -> still blocked
        frappe.conf["enable_crm_outbound_email"] = 1
        self.assertFalse(is_outbound_email_allowed())

        # Only settings on -> still blocked
        frappe.conf["enable_crm_outbound_email"] = 0
        frappe.db.singles["MiniPerfumes Settings"]["enable_outbound_email"] = 1
        self.assertFalse(is_outbound_email_allowed())

        # Both explicitly enabled -> allowed
        frappe.conf["enable_crm_outbound_email"] = 1
        self.assertTrue(is_outbound_email_allowed())
        res_ok = send_crm_email(recipients=["test@example.com"], subject="Test", message="Body")
        self.assertTrue(res_ok["sent"])
        self.assertEqual(len(frappe._sent_emails), 1)

    def test_trial_days_parser_and_bootstrap_context(self):
        self.assertEqual(parse_allowed_trial_days("30, 60"), [30, 60])
        with self.assertRaises(frappe.ValidationError):
            parse_allowed_trial_days("30,abc")
        with self.assertRaises(frappe.ValidationError):
            parse_allowed_trial_days("0,60")

        frappe.session.user = "Guest"
        with self.assertRaises(frappe.PermissionError):
            get_crm_context()

        self._seed_user_perm("sales1@miniperfumes.se", role_template="Salesperson")
        frappe.session.user = "sales1@miniperfumes.se"
        ctx = get_crm_context()
        self.assertEqual(ctx["user"]["full_name"], "Miros")
        self.assertEqual(ctx["assigned_van"], "Van - Sales 1 - LV")
        self.assertEqual(ctx["settings"]["allowed_trial_days"], [30, 60])
        self.assertFalse(ctx["settings"]["outbound_email_enabled"])
        self.assertTrue(ctx["permissions"]["can_create_edit_forms"])
        self.assertFalse(ctx["permissions"]["can_manage_users"])

    def test_json_schemas_and_fixtures_valid(self):
        root = pathlib.Path(__file__).resolve().parent.parent
        json_paths = [
            root / "docker" / "apps.json",
            root / "miniperfumes_crm" / "fixtures" / "custom_field.json",
            root / "miniperfumes_crm" / "miniperfumes_crm" / "doctype" / "miniperfumes_settings" / "miniperfumes_settings.json",
            root / "miniperfumes_crm" / "miniperfumes_crm" / "doctype" / "crm_user_permission" / "crm_user_permission.json",
            root / "miniperfumes_crm" / "miniperfumes_crm" / "doctype" / "crm_idempotency_key" / "crm_idempotency_key.json",
        ]
        for p in json_paths:
            self.assertTrue(p.exists(), f"Missing {p}")
            data = json.loads(p.read_text())
            self.assertIsNotNone(data)

        # Verify custom_field fixture strictly contains our 3 additive custom_crm_version fields
        cf_data = json.loads((root / "miniperfumes_crm" / "fixtures" / "custom_field.json").read_text())
        self.assertEqual(
            {item["name"] for item in cf_data},
            {
                "Sales Order-custom_crm_version",
                "Delivery Note-custom_crm_version",
                "Test Settlement-custom_crm_version",
            },
        )


if __name__ == "__main__":
    unittest.main()
