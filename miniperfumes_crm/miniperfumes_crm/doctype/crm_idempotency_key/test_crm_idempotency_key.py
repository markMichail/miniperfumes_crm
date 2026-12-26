from __future__ import annotations

from frappe.tests.utils import FrappeTestCase

from miniperfumes_crm.utils.idempotency import compute_request_hash


class TestCRMIdempotencyKey(FrappeTestCase):
    def test_canonical_hash_stability(self):
        h1 = compute_request_hash({"b": 2, "a": 1})
        h2 = compute_request_hash({"a": 1, "b": 2})
        self.assertEqual(h1, h2)
