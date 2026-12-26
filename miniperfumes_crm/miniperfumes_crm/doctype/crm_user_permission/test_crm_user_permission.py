from __future__ import annotations

from frappe.tests.utils import FrappeTestCase

from miniperfumes_crm.permissions.constants import CRM_PERMISSION_FIELDS, ROLE_TEMPLATE_DEFAULTS


class TestCRMUserPermission(FrappeTestCase):
    def test_permission_constants_complete(self):
        self.assertEqual(len(CRM_PERMISSION_FIELDS), 13)
        for role_name, defaults in ROLE_TEMPLATE_DEFAULTS.items():
            self.assertEqual(set(defaults.keys()), set(CRM_PERMISSION_FIELDS), role_name)
