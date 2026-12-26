from __future__ import annotations

from frappe.tests.utils import FrappeTestCase

from miniperfumes_crm.miniperfumes_crm.doctype.miniperfumes_settings.miniperfumes_settings import (
    parse_allowed_trial_days,
)


class TestMiniPerfumesSettings(FrappeTestCase):
    def test_parse_allowed_trial_days(self):
        self.assertEqual(parse_allowed_trial_days("30, 60"), [30, 60])
        self.assertEqual(parse_allowed_trial_days("30,60,30"), [30, 60])
