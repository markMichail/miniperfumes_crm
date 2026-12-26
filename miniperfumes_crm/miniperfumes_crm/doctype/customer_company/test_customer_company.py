from __future__ import annotations

from frappe.tests.utils import FrappeTestCase

from miniperfumes_crm.miniperfumes_crm.doctype.customer_company.customer_company import (
    normalize_country,
    normalize_org_no,
)


class TestCustomerCompany(FrappeTestCase):
    def test_normalization(self):
        self.assertEqual(normalize_country("dk"), "Denmark")
        self.assertEqual(normalize_org_no("SE 559324-2182"), "5593242182")
