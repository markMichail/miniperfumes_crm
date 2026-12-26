from __future__ import annotations

from frappe.tests.utils import FrappeTestCase

from miniperfumes_crm.utils.preset_versioning import compute_preset_contents_hash


class TestPresetConfigurationVersion(FrappeTestCase):
    def test_contents_hash_determinism(self):
        h1 = compute_preset_contents_hash(
            "Pocket Small Stand",
            [
                {"slot_number": 2, "item_code": "POCKET-002", "qty": 8, "tester_qty": 1},
                {"slot_number": 1, "item_code": "POCKET-001", "qty": 8, "tester_qty": 1},
            ],
        )
        h2 = compute_preset_contents_hash(
            "Pocket Small Stand",
            [
                {"slot_number": 1, "item_code": "POCKET-001", "qty": 8, "tester_qty": 1},
                {"slot_number": 2, "item_code": "POCKET-002", "qty": 8, "tester_qty": 1},
            ],
        )
        self.assertEqual(h1, h2)
