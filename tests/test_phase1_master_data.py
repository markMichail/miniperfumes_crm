from __future__ import annotations

import json
import pathlib
import unittest
from types import SimpleNamespace

from tests.frappe_stub import install_frappe_stub

frappe = install_frappe_stub()

from miniperfumes_crm import hooks  # noqa: E402
from miniperfumes_crm.api.customers import (  # noqa: E402
    add_shop_to_company,
    check_company_duplicate,
    create_company_and_first_shop,
    get_customer_profile,
    list_customers,
    resolve_shop_contact,
    update_company_fields,
    update_shop_fields,
)
from miniperfumes_crm.api.presets import (  # noqa: E402
    get_preset_version_history,
    resolve_barcode_api,
    save_preset,
    update_stand_template,
)
from miniperfumes_crm.api.products import (  # noqa: E402
    bulk_update_products,
    list_products,
    save_product,
)
from miniperfumes_crm.miniperfumes_crm.doctype.customer_company.customer_company import (  # noqa: E402
    normalize_org_no,
)
from miniperfumes_crm.miniperfumes_crm.doctype.preset_configuration_version.preset_configuration_version import (  # noqa: E402
    PresetConfigurationVersion,
)
from miniperfumes_crm.permissions.constants import ROLE_TEMPLATE_DEFAULTS  # noqa: E402
from miniperfumes_crm.utils.backfill_customers import (  # noqa: E402
    plan_customer_company_backfill,
    run_customer_company_backfill,
)
from miniperfumes_crm.utils.product_rules import validate_item_master_rules  # noqa: E402
from miniperfumes_crm.utils.stand_rules import (  # noqa: E402
    seed_standard_stand_capacities,
    validate_container_template_split,
)


class TestPhase1MasterData(unittest.TestCase):
    def setUp(self):
        frappe.db.reset()
        frappe.conf = {"enable_crm_outbound_email": 0}
        frappe.session.user = "Administrator"
        self._seed_perm("admin@miniperfumes.se", "Administrator")
        self._seed_perm("sales1@miniperfumes.se", "Salesperson")
        self._seed_perm("warehouse@miniperfumes.se", "Warehouse")

    def _seed_perm(self, user: str, role_template: str, **overrides):
        frappe.db.tables["CRM User Permission"][user] = {
            "name": user,
            "user": user,
            "role_template": role_template,
            "assigned_van": "Van - Sales 1 - LV",
            "is_active": 1,
            **ROLE_TEMPLATE_DEFAULTS[role_template],
            **overrides,
        }

    # --- 1.1 Two-Tier Customers & Option A Backfill ---
    def test_org_no_normalization_and_duplicate_check(self):
        self.assertEqual(normalize_org_no("SE 559324-2182"), "5593242182")
        self.assertEqual(normalize_org_no("DK-12 34 56 78"), "12345678")
        self.assertEqual(normalize_org_no("   "), "")

        frappe.session.user = "sales1@miniperfumes.se"
        created = create_company_and_first_shop(
            company_data={
                "company_name": "Blomobox Hyllie AB",
                "country": "Sweden",
                "org_no": "559324-2182",
                "billing_contact": "Anna Ek",
                "billing_email": "billing@blomobox.se",
                "billing_phone": "+46701112233",
            },
            shop_data={
                "shop_name": "Blomobox Väla",
                "custom_city": "Helsingborg",
                "email_id": "vala@blomobox.se",
                "mobile_no": "+46709998877",
            },
        )
        self.assertTrue(created["company"])
        self.assertEqual(created["shop"], "Blomobox Väla")

        # Duplicate check matches regardless of spacing/hyphens/SE prefix
        dup = check_company_duplicate("Sweden", "SE 559324 2182")
        self.assertTrue(dup["duplicate_found"])
        self.assertEqual(dup["company"]["name"], created["company"])
        self.assertEqual(len(dup["shops"]), 1)

        # Creating duplicate company is blocked -> forces explicit add_shop_to_company
        with self.assertRaises(frappe.ValidationError):
            create_company_and_first_shop(
                company_data={"company_name": "Blomobox Duplicate", "country": "Sweden", "org_no": "5593242182"},
                shop_data={"shop_name": "Blomobox Hyllie"},
            )

        # Explicit second shop under same company succeeds
        second = add_shop_to_company(
            company_name=created["company"],
            shop_data={"shop_name": "Blomobox Hyllie", "custom_city": "Malmö"},
        )
        self.assertEqual(second["company"], created["company"])

        # Contact-link toggle is OFF by default; turning it ON inherits company contact only
        prof_off = get_customer_profile("Blomobox Väla")
        self.assertFalse(prof_off["effective_contact"]["inherited_from_company"])
        self.assertEqual(prof_off["effective_contact"]["email"], "vala@blomobox.se")
        self.assertEqual(len(prof_off["sibling_shops"]), 2)

        update_shop_fields("Blomobox Väla", {"custom_use_company_contact": 1, "custom_opening_hours": "10-19"})
        prof_on = get_customer_profile("Blomobox Väla")
        self.assertTrue(prof_on["effective_contact"]["inherited_from_company"])
        self.assertEqual(prof_on["effective_contact"]["email"], "billing@blomobox.se")
        self.assertEqual(prof_on["shop"]["custom_opening_hours"], "10-19")

        # Inline company edit tracks changes and does not break shop links
        comp_res = update_company_fields(created["company"], {"billing_email": "finance@blomobox.se"})
        self.assertIn("billing_email", comp_res["changed_fields"])

        # Shared read visibility across all shops + search by normalized org_no
        found = list_customers(search="559324-2182")
        self.assertEqual(len(found), 2)

    def test_option_a_customer_company_backfill(self):
        # Seed 2 shops sharing org_no (with hyphen variation) + 2 unrelated shops with blank org_no
        frappe.db.tables["Customer"] = {
            "Dammfri handlaren": {
                "name": "Dammfri handlaren",
                "customer_name": "Dammfri handlaren",
                "custom_organization_number": "890425-2577",
                "territory": "Sweden",
                "customer_group": "Seller",
            },
            "Noor Ewazzada": {
                "name": "Noor Ewazzada",
                "customer_name": "Noor Ewazzada",
                "custom_organization_number": "8904252577",
                "territory": "Sweden",
                "customer_group": "Tester",
            },
            "Blank Shop A": {
                "name": "Blank Shop A",
                "customer_name": "Blank Shop A",
                "custom_organization_number": "",
                "territory": "Sweden",
                "customer_group": "Tester",
            },
            "Blank Shop B": {
                "name": "Blank Shop B",
                "customer_name": "Blank Shop B",
                "custom_organization_number": None,
                "territory": "Denmark",
                "customer_group": "Seller",
            },
        }

        dry = run_customer_company_backfill(dry_run=True)
        self.assertTrue(dry["dry_run"])
        self.assertEqual(dry["companies_planned"], 3)  # 1 shared + 2 separate blank-org
        self.assertEqual(dry["multi_shop_groups"], 1)
        self.assertEqual(dry["blank_org_companies"], 2)
        self.assertEqual(len(frappe.db.tables["Customer Company"]), 0)

        live = run_customer_company_backfill(dry_run=False)
        self.assertEqual(live["created_companies"], 3)
        self.assertEqual(live["linked_shops"], 4)

        # Shared org_no shops point to the exact same company
        c1 = frappe.db.tables["Customer"]["Dammfri handlaren"]["custom_company"]
        c2 = frappe.db.tables["Customer"]["Noor Ewazzada"]["custom_company"]
        self.assertEqual(c1, c2)
        self.assertEqual(frappe.db.tables["Customer"]["Dammfri handlaren"]["custom_crm_status"], "Återförsäljare")
        self.assertEqual(frappe.db.tables["Customer"]["Noor Ewazzada"]["custom_crm_status"], "Test")

        # Blank-org shops NEVER merge together and are flagged needs_org_no_review=1
        cb1 = frappe.db.tables["Customer"]["Blank Shop A"]["custom_company"]
        cb2 = frappe.db.tables["Customer"]["Blank Shop B"]["custom_company"]
        self.assertNotEqual(cb1, cb2)
        self.assertEqual(frappe.db.tables["Customer Company"][cb1]["needs_org_no_review"], 1)
        self.assertEqual(frappe.db.tables["Customer Company"][cb2]["needs_org_no_review"], 1)
        self.assertEqual(frappe.db.tables["Customer Company"][cb2]["currency"], "DKK")

        # Re-running backfill is completely idempotent
        second_run = run_customer_company_backfill(dry_run=False)
        self.assertEqual(second_run["created_companies"], 0)
        self.assertEqual(second_run["linked_shops"], 0)

    # --- 1.2 Products, Category Immutability, Independent SEK/DKK & Atomic Bulk Edit ---
    def test_products_independent_prices_category_lock_and_atomic_bulk_edit(self):
        frappe.session.user = "admin@miniperfumes.se"

        save_product(
            {
                "item_code": "POCKET-101",
                "item_name": "101 Pocket – 18 ml",
                "custom_type": "Pocket",
                "custom_range": "Standard",
                "custom_box_qty": 24,
                "barcode": "7350000001011",
                "price_sek": 45,
                "price_dkk": 32,
                "is_active": 1,
            }
        )
        save_product(
            {
                "item_code": "MINI-202",
                "item_name": "202 Mini – 25 ml",
                "custom_type": "Mini",
                "custom_range": "Niche",
                "custom_box_qty": 12,
                "barcode": "7350000002025",
                "price_sek": 89,
                "price_dkk": 63,
                "is_active": 1,
            }
        )
        frappe.db.tables["Item"]["POCKET-101"]["modified"] = "2026-12-27 00:00:00"
        frappe.db.tables["Item"]["MINI-202"]["modified"] = "2026-12-27 00:00:00"

        # Independent SEK & DKK pricing returned cleanly
        items = {p["item_code"]: p for p in list_products()}
        self.assertEqual(items["POCKET-101"]["price_sek"], 45.0)
        self.assertEqual(items["POCKET-101"]["price_dkk"], 32.0)
        self.assertEqual(items["MINI-202"]["custom_range"], "Niche")

        # Mark POCKET-101 as referenced in a Sales Order Item -> category change MUST fail
        frappe.db.tables["Sales Order Item"]["SOI-1"] = {"name": "SOI-1", "item_code": "POCKET-101"}
        with self.assertRaises(frappe.ValidationError):
            save_product({"item_code": "POCKET-101", "custom_type": "Mini"})

        # Atomic bulk update: if row 2 has stale timestamp or duplicate barcode, row 1 MUST NOT be saved
        with self.assertRaises(frappe.ValidationError):
            bulk_update_products(
                [
                    {
                        "item_code": "POCKET-101",
                        "price_sek": 50,
                        "expected_modified": "2026-12-27 00:00:00",
                    },
                    {
                        "item_code": "MINI-202",
                        "price_sek": 95,
                        "expected_modified": "2020-01-01 00:00:00",  # stale!
                    },
                ]
            )
        # Verify row 1 price remained untouched (zero partial save)
        self.assertEqual(
            {p["item_code"]: p for p in list_products()}["POCKET-101"]["price_sek"],
            45.0,
        )

        # Valid atomic bulk update commits both rows and returns field-level before/after audit
        res = bulk_update_products(
            [
                {
                    "item_code": "POCKET-101",
                    "price_sek": 48,
                    "price_dkk": 34,
                    "expected_modified": "2026-12-27 00:00:00",
                },
                {
                    "item_code": "MINI-202",
                    "price_sek": 92,
                    "expected_modified": "2026-12-27 00:00:00",
                },
            ]
        )
        self.assertEqual(res["updated_count"], 2)
        audit_map = {a["item_code"]: a["changes"] for a in res["audit"]}
        self.assertEqual(audit_map["POCKET-101"]["price_sek"], {"before": 45.0, "after": 48.0})
        self.assertEqual(audit_map["POCKET-101"]["price_dkk"], {"before": 32.0, "after": 34.0})

    # --- 1.3 Stand Templates & 1.4 Permanent Preset Configuration Barcodes ---
    def test_stand_template_split_and_permanent_preset_barcodes(self):
        frappe.session.user = "admin@miniperfumes.se"

        # Seed existing Container Template matching staging Pocket Small Stand (6 x 8 = 48)
        frappe.db.tables["Container Template"]["Pocket Small Stand"] = {
            "name": "Pocket Small Stand",
            "template_name": "Pocket Small Stand",
            "item_type": "Pocket",
            "slots": 6,
            "slot_size": 8,
            "total_capacity": 48,
            "is_active": 1,
        }

        # Invalid split (40 + 6 != 48) rejected
        with self.assertRaises(frappe.ValidationError):
            update_stand_template(
                "Pocket Small Stand",
                {"custom_saleable_qty": 40, "custom_tester_qty": 6},
            )

        # Structural slots cannot be edited via update_stand_template
        with self.assertRaises(frappe.ValidationError):
            update_stand_template("Pocket Small Stand", {"slots": 8})

        # Standard seed applies 42 + 6 = 48 cleanly
        seeded = seed_standard_stand_capacities(dry_run=False)
        self.assertEqual(len(seeded["templates"]), 1)
        self.assertEqual(frappe.db.tables["Container Template"]["Pocket Small Stand"]["custom_saleable_qty"], 42)
        self.assertEqual(frappe.db.tables["Container Template"]["Pocket Small Stand"]["custom_tester_qty"], 6)

        # Create two items
        save_product({"item_code": "POCKET-001", "item_name": "001", "custom_type": "Pocket", "barcode": "EAN-001", "price_sek": 45})
        save_product({"item_code": "POCKET-002", "item_name": "002", "custom_type": "Pocket", "barcode": "EAN-002", "price_sek": 45})

        # Create preset v1 -> mints permanent barcode MP-STAND-000001
        v1 = save_preset(
            {
                "name": "Pocket Litet 1",
                "preset_name": "Pocket Litet 1",
                "container_template": "Pocket Small Stand",
                "custom_pricing_mode": "Fixed",
                "custom_price": 2160,
                "custom_price_dkk": 1536,
                "preset_items": [
                    {"slot_number": 1, "item": "POCKET-001", "custom_slot_qty": 8, "custom_tester_qty": 1},
                ],
            }
        )
        self.assertTrue(v1["minted"])
        self.assertEqual(v1["version_number"], 1)
        self.assertEqual(v1["config_barcode"], "MP-STAND-000001")

        # Metadata-only edit (changing label) keeps existing v1 barcode!
        v1_meta = save_preset(
            {
                "name": "Pocket Litet 1",
                "preset_name": "Pocket Litet 1 (Renamed)",
                "preset_items": [
                    {"slot_number": 1, "item": "POCKET-001", "custom_slot_qty": 8, "custom_tester_qty": 1},
                ],
            }
        )
        self.assertFalse(v1_meta["minted"])
        self.assertEqual(v1_meta["config_barcode"], "MP-STAND-000001")

        # Physical scent change retires v1 and mints NEW permanent barcode MP-STAND-000002
        v2 = save_preset(
            {
                "name": "Pocket Litet 1",
                "preset_items": [
                    {"slot_number": 1, "item": "POCKET-002", "custom_slot_qty": 8, "custom_tester_qty": 1},
                ],
            }
        )
        self.assertTrue(v2["minted"])
        self.assertEqual(v2["version_number"], 2)
        self.assertEqual(v2["config_barcode"], "MP-STAND-000002")
        self.assertEqual(v2["superseded_barcode"], "MP-STAND-000001")

        # Unified barcode lookup resolves Item, current v2 preset, AND historical v1 preset!
        res_item = resolve_barcode_api("EAN-001")
        self.assertEqual(res_item["kind"], "item")
        self.assertEqual(res_item["item"]["item_code"], "POCKET-001")

        res_v1 = resolve_barcode_api("MP-STAND-000001")
        self.assertEqual(res_v1["kind"], "preset_version")
        self.assertFalse(res_v1["preset_version"]["is_current"])
        self.assertEqual(res_v1["preset_version"]["slots"][0]["item_code"], "POCKET-001")

        res_v2 = resolve_barcode_api("MP-STAND-000002")
        self.assertEqual(res_v2["kind"], "preset_version")
        self.assertTrue(res_v2["preset_version"]["is_current"])
        self.assertEqual(res_v2["preset_version"]["slots"][0]["item_code"], "POCKET-002")

        # Product cannot steal a historical preset barcode!
        with self.assertRaises(frappe.ValidationError):
            save_product({"item_code": "POCKET-003", "item_name": "003", "custom_type": "Pocket", "barcode": "MP-STAND-000001"})

        # Preset Configuration Version controller enforces strict immutability & blocks deletion
        before_doc = PresetConfigurationVersion(
            name=v1["version"],
            order_preset="Pocket Litet 1",
            version_number=1,
            config_barcode="MP-STAND-000001",
            contents_hash="abc",
            container_template="Pocket Small Stand",
            slots=[{"slot_number": 1, "item_code": "POCKET-001", "qty": 8, "tester_qty": 1}],
        )
        mutated = PresetConfigurationVersion(
            name=v1["version"],
            order_preset="Pocket Litet 1",
            version_number=1,
            config_barcode="MP-STAND-999999",
            contents_hash="abc",
            container_template="Pocket Small Stand",
            slots=[{"slot_number": 1, "item_code": "POCKET-001", "qty": 8, "tester_qty": 1}],
        )
        mutated._is_new = False
        mutated._before_save = before_doc
        with self.assertRaises(frappe.ValidationError):
            mutated.validate()
        with self.assertRaises(frappe.ValidationError):
            mutated.on_trash()

        history = get_preset_version_history("Pocket Litet 1")
        self.assertEqual([h["version_number"] for h in history], [2, 1])

    def test_phase1_rbac_enforcement_and_fixture_integrity(self):
        # Warehouse user lacks can_edit_customers and can_edit_products_prices_presets
        frappe.session.user = "warehouse@miniperfumes.se"
        with self.assertRaises(frappe.PermissionError):
            create_company_and_first_shop({"company_name": "X", "country": "Sweden"}, {"shop_name": "Y"})
        with self.assertRaises(frappe.PermissionError):
            save_product({"item_code": "MINI-999", "item_name": "Test"})
        with self.assertRaises(frappe.PermissionError):
            bulk_update_products([{"item_code": "MINI-999", "price_sek": 10}])
        with self.assertRaises(frappe.PermissionError):
            save_preset({"name": "P1"})

        # Verify all Phase 1 DocType JSONs and fixture whitelist match 1-to-1
        root = pathlib.Path(__file__).resolve().parent.parent
        for rel in (
            "miniperfumes_crm/miniperfumes_crm/doctype/customer_company/customer_company.json",
            "miniperfumes_crm/miniperfumes_crm/doctype/customer_shop_photo/customer_shop_photo.json",
            "miniperfumes_crm/miniperfumes_crm/doctype/preset_version_slot/preset_version_slot.json",
            "miniperfumes_crm/miniperfumes_crm/doctype/preset_configuration_version/preset_configuration_version.json",
        ):
            p = root / rel
            self.assertTrue(p.exists(), f"Missing {rel}")
            json.loads(p.read_text())

        cf_data = json.loads((root / "miniperfumes_crm" / "fixtures" / "custom_field.json").read_text())
        self.assertEqual(
            {item["name"] for item in cf_data},
            set(hooks.CUSTOM_FIELD_NAMES),
        )


if __name__ == "__main__":
    unittest.main()
