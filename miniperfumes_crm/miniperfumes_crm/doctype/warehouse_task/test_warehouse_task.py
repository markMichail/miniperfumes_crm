from __future__ import annotations

from frappe.tests.utils import FrappeTestCase

from miniperfumes_crm.miniperfumes_crm.doctype.warehouse_task.warehouse_task import VALID_TASK_STATUSES


class TestWarehouseTask(FrappeTestCase):
    def test_valid_statuses(self):
        self.assertEqual(VALID_TASK_STATUSES, ("To do", "Ongoing", "Done"))
