from __future__ import annotations

from frappe.tests.utils import FrappeTestCase

from miniperfumes_crm.utils.warehouses import ON_TRIAL_WAREHOUSE, resolve_condition_warehouse


class TestCRMDeliveryDispatch(FrappeTestCase):
    def test_trial_warehouse_resolution(self):
        self.assertEqual(resolve_condition_warehouse("Main warehouse - LV", "Trial"), ON_TRIAL_WAREHOUSE)
