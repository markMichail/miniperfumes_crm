from __future__ import annotations

from frappe.tests.utils import FrappeTestCase

from miniperfumes_crm.utils.warehouses import resolve_condition_warehouse


class TestCRMStockReservation(FrappeTestCase):
    def test_condition_warehouse_paths(self):
        self.assertEqual(resolve_condition_warehouse("Van - Sales 1 - LV", "Damaged"), "Van - Sales 1 - Damaged - LV")
        self.assertEqual(resolve_condition_warehouse("Main warehouse - LV", "Transit"), "Goods In Transit - LV")
