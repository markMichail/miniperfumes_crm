from __future__ import annotations

import json
import pathlib
import unittest

from tests.frappe_stub import install_frappe_stub

frappe = install_frappe_stub()

from miniperfumes_crm.api.deliveries import (  # noqa: E402
    cancel_undelivered_reservations,
    confirm_shop_receipt,
    correct_delivery,
    dispatch_order,
    get_settleable_trial_qty,
    reserve_order_stock,
)
from miniperfumes_crm.api.shopify import get_shopify_available_stock  # noqa: E402
from miniperfumes_crm.api.stock import (  # noqa: E402
    correct_stock_count,
    get_stock_overview,
    receive_stock,
    transfer_stock,
)
from miniperfumes_crm.api.warehouse_tasks import (  # noqa: E402
    add_warehouse_task_comment,
    create_warehouse_task,
    list_warehouse_tasks,
    update_warehouse_task_status,
)
from miniperfumes_crm.permissions.constants import ROLE_TEMPLATE_DEFAULTS  # noqa: E402
from miniperfumes_crm.utils.reservations import get_physical_qty, get_reserved_qty  # noqa: E402
from miniperfumes_crm.utils.warehouses import (  # noqa: E402
    GOODS_IN_TRANSIT_WAREHOUSE,
    MAIN_SALEABLE_WAREHOUSE,
    ON_TRIAL_WAREHOUSE,
    resolve_condition_warehouse,
    setup_condition_warehouses,
)


class TestPhase2InventoryAndDeliveries(unittest.TestCase):
    def setUp(self):
        frappe.db.reset()
        frappe.conf = {"enable_crm_outbound_email": 0}
        frappe.session.user = "Administrator"
        self._seed_perm("admin@miniperfumes.se", "Administrator")
        self._seed_perm("sales1@miniperfumes.se", "Salesperson")
        self._seed_perm("warehouse@miniperfumes.se", "Warehouse")

        # Seed sample items
        frappe.db.tables["Item"]["POCKET-001"] = {
            "name": "POCKET-001",
            "item_code": "POCKET-001",
            "item_name": "001 Pocket",
            "custom_type": "Pocket",
            "custom_range": "Standard",
            "disabled": 0,
        }
        frappe.db.tables["Item"]["MINI-002"] = {
            "name": "MINI-002",
            "item_code": "MINI-002",
            "item_name": "002 Mini",
            "custom_type": "Mini",
            "custom_range": "Niche",
            "disabled": 0,
        }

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

    def test_condition_warehouse_resolution_and_dry_run_setup(self):
        self.assertEqual(resolve_condition_warehouse("Main warehouse - LV", "Saleable"), "Main warehouse - LV")
        self.assertEqual(resolve_condition_warehouse("Main warehouse - LV", "Tester"), "Main warehouse - Testers - LV")
        self.assertEqual(resolve_condition_warehouse("Main warehouse - LV", "Damaged"), "Main warehouse - Damaged - LV")
        self.assertEqual(resolve_condition_warehouse("Van - Sales 1 - LV", "Damaged"), "Van - Sales 1 - Damaged - LV")
        self.assertEqual(resolve_condition_warehouse("Main warehouse - LV", "Transit"), GOODS_IN_TRANSIT_WAREHOUSE)
        self.assertEqual(resolve_condition_warehouse("Main warehouse - LV", "Trial"), ON_TRIAL_WAREHOUSE)

        dry = setup_condition_warehouses(dry_run=True)
        self.assertTrue(dry["dry_run"])
        self.assertEqual(len(dry["to_create"]), 12)  # 5 locations x 2 (Tester/Damaged) + Transit + Trial
        self.assertEqual(len(frappe.db.tables["Warehouse"]), 0)

        live = setup_condition_warehouses(dry_run=False)
        self.assertEqual(len(live["created"]), 12)
        self.assertIn("Van - Sales 1 - Damaged - LV", live["created"])

        # Idempotent re-run creates 0
        again = setup_condition_warehouses(dry_run=False)
        self.assertEqual(len(again["created"]), 0)
        self.assertEqual(len(again["already_existing"]), 12)

    def test_receive_transfer_reservation_protection_and_count_correction(self):
        frappe.session.user = "warehouse@miniperfumes.se"

        # Receive 50 into Main warehouse Saleable (idempotent)
        r1 = receive_stock(
            location=MAIN_SALEABLE_WAREHOUSE,
            items=[{"item_code": "POCKET-001", "qty": 50, "condition": "Saleable"}],
            reference="PO-001",
            idempotency_key="recv-1",
        )
        self.assertFalse(r1["auto_allocated"])
        self.assertEqual(get_physical_qty("POCKET-001", MAIN_SALEABLE_WAREHOUSE), 50.0)

        # Replay same idempotency key -> does NOT double-receive!
        r2 = receive_stock(
            location=MAIN_SALEABLE_WAREHOUSE,
            items=[{"item_code": "POCKET-001", "qty": 50, "condition": "Saleable"}],
            reference="PO-001",
            idempotency_key="recv-1",
        )
        self.assertTrue(r2["_replayed"])
        self.assertEqual(get_physical_qty("POCKET-001", MAIN_SALEABLE_WAREHOUSE), 50.0)

        # Reserve 40 units for Order 1
        res1 = reserve_order_stock(
            sales_order="MPS-001",
            items=[{"item_code": "POCKET-001", "qty": 40}],
            source_warehouse=MAIN_SALEABLE_WAREHOUSE,
        )
        self.assertEqual(res1["shortages"], [])

        # Order 2 requests 20 -> gets only 10 reserved, 10 shortage (protects Order 1!)
        res2 = reserve_order_stock(
            sales_order="MPS-002",
            items=[{"item_code": "POCKET-001", "qty": 20}],
            source_warehouse=MAIN_SALEABLE_WAREHOUSE,
        )
        self.assertEqual(res2["reservations"][0]["reserved_qty"], 10.0)
        self.assertEqual(res2["shortages"][0]["shortage_qty"], 10.0)

        # New receipt of 30 units MUST NOT auto-allocate to Order 2's shortage!
        receive_stock(
            location=MAIN_SALEABLE_WAREHOUSE,
            items=[{"item_code": "POCKET-001", "qty": 30, "condition": "Saleable"}],
        )
        self.assertEqual(get_physical_qty("POCKET-001", MAIN_SALEABLE_WAREHOUSE), 80.0)
        self.assertEqual(get_reserved_qty("POCKET-001", MAIN_SALEABLE_WAREHOUSE), 50.0)

        # Transferring 35 exceeds unreserved available (30) -> MUST fail to protect reservations!
        with self.assertRaises(frappe.ValidationError):
            transfer_stock(
                source_location=MAIN_SALEABLE_WAREHOUSE,
                target_location="Van - Sales 1 - LV",
                items=[{"item_code": "POCKET-001", "qty": 35}],
            )

        # Transferring 20 into Van 1 Saleable succeeds atomically (OUT 20 + IN 20)
        transfer_stock(
            source_location=MAIN_SALEABLE_WAREHOUSE,
            target_location="Van - Sales 1 - LV",
            items=[{"item_code": "POCKET-001", "qty": 20}],
        )
        self.assertEqual(get_physical_qty("POCKET-001", MAIN_SALEABLE_WAREHOUSE), 60.0)
        self.assertEqual(get_physical_qty("POCKET-001", "Van - Sales 1 - LV"), 20.0)

        # Count-not-delta correction: stale expected_current_qty rejected (zero stock change!)
        with self.assertRaises(frappe.ValidationError):
            correct_stock_count(
                location="Van - Sales 1 - LV",
                item_code="POCKET-001",
                counted_qty=18,
                expected_current_qty=99,  # stale!
                reason="Physical count",
            )
        self.assertEqual(get_physical_qty("POCKET-001", "Van - Sales 1 - LV"), 20.0)

        # Missing reason rejected
        with self.assertRaises(frappe.ValidationError):
            correct_stock_count(
                location="Van - Sales 1 - LV",
                item_code="POCKET-001",
                counted_qty=18,
                expected_current_qty=20,
                reason="   ",
            )

        # Valid count correction: 20 -> 18 posts -2 Material Issue
        corr = correct_stock_count(
            location="Van - Sales 1 - LV",
            item_code="POCKET-001",
            counted_qty=18,
            expected_current_qty=20,
            reason="Cycle count shrinkage",
        )
        self.assertEqual(corr["delta"], -2.0)
        self.assertEqual(get_physical_qty("POCKET-001", "Van - Sales 1 - LV"), 18.0)

    def test_two_step_delivery_receipt_gate_cancel_and_compensating_correction(self):
        frappe.session.user = "warehouse@miniperfumes.se"

        receive_stock(
            location=MAIN_SALEABLE_WAREHOUSE,
            items=[{"item_code": "POCKET-001", "qty": 100, "condition": "Saleable"}],
        )
        reserve_order_stock(
            sales_order="TMP-001",
            order_type="Trial Order",
            items=[{"item_code": "POCKET-001", "qty": 48, "tester_qty": 6}],
            source_warehouse=MAIN_SALEABLE_WAREHOUSE,
        )

        # Step 1: Partial dispatch of 24 (including 3 testers) -> Goods In Transit - LV
        d1 = dispatch_order(
            sales_order="TMP-001",
            customer="Shop Malmö",
            order_type="Trial Order",
            source_warehouse=MAIN_SALEABLE_WAREHOUSE,
            items=[{"item_code": "POCKET-001", "qty": 24, "tester_qty": 3}],
        )
        self.assertEqual(d1["status"], "Dispatched")
        self.assertEqual(get_physical_qty("POCKET-001", MAIN_SALEABLE_WAREHOUSE), 76.0)
        self.assertEqual(get_physical_qty("POCKET-001", GOODS_IN_TRANSIT_WAREHOUSE), 24.0)
        self.assertEqual(get_reserved_qty("POCKET-001", MAIN_SALEABLE_WAREHOUSE), 24.0)

        # BUILD GAP p. 88: While in transit, settleable trial qty MUST be 0!
        self.assertEqual(get_settleable_trial_qty("TMP-001"), {})

        # Step 2: Confirm shop receipt -> moves Transit -> On Trial - LV and unlocks settleable qty!
        rec = confirm_shop_receipt(d1["dispatch"])
        self.assertEqual(rec["status"], "Received")
        self.assertEqual(get_physical_qty("POCKET-001", GOODS_IN_TRANSIT_WAREHOUSE), 0.0)
        self.assertEqual(get_physical_qty("POCKET-001", ON_TRIAL_WAREHOUSE), 24.0)
        settleable = get_settleable_trial_qty("TMP-001")
        self.assertEqual(settleable["POCKET-001"]["received_qty"], 24.0)
        self.assertEqual(settleable["POCKET-001"]["received_tester_qty"], 3.0)

        # Cancelling undelivered releases ONLY remaining 24 (never cancels delivered 24!)
        canc = cancel_undelivered_reservations("TMP-001", reason="Shop cancelled second stand")
        self.assertEqual(canc["released"][0]["released_qty"], 24.0)
        self.assertEqual(canc["released"][0]["kept_delivered_qty"], 24.0)
        self.assertEqual(get_reserved_qty("POCKET-001", MAIN_SALEABLE_WAREHOUSE), 0.0)

        # Audited compensating delivery correction (over-recorded 24, actual was 20 -> returns 4 to Main)
        fix = correct_delivery(
            dispatch_name=d1["dispatch"],
            adjustments=[{"item_code": "POCKET-001", "corrected_received_qty": 20}],
            reason="Packing miscount verified with shop",
        )
        self.assertFalse(fix["fabricated_customer_return"])
        self.assertEqual(get_physical_qty("POCKET-001", ON_TRIAL_WAREHOUSE), 20.0)
        self.assertEqual(get_physical_qty("POCKET-001", MAIN_SALEABLE_WAREHOUSE), 80.0)
        self.assertEqual(get_settleable_trial_qty("TMP-001")["POCKET-001"]["received_qty"], 20.0)

        # Sales Order receipt creates v2 Delivery Note
        d_so = dispatch_order(
            sales_order="MPS-100",
            customer="Shop Malmö",
            order_type="Sales Order",
            source_warehouse=MAIN_SALEABLE_WAREHOUSE,
            items=[{"item_code": "POCKET-001", "qty": 10}],
            atomic_on_spot_receipt=1,
        )
        self.assertEqual(d_so["status"], "Received")
        self.assertTrue(d_so["delivery_note"])
        dn_row = frappe.db.tables["Delivery Note"][d_so["delivery_note"]]
        self.assertEqual(dn_row["custom_crm_version"], "v2")

    def test_warehouse_tasks_never_touch_stock_and_shopify_pool_isolation(self):
        frappe.session.user = "warehouse@miniperfumes.se"

        # Seed stock across ALL locations & conditions
        receive_stock(MAIN_SALEABLE_WAREHOUSE, [{"item_code": "POCKET-001", "qty": 100, "condition": "Saleable"}])
        receive_stock(MAIN_SALEABLE_WAREHOUSE, [{"item_code": "POCKET-001", "qty": 50, "condition": "Tester"}])
        receive_stock(MAIN_SALEABLE_WAREHOUSE, [{"item_code": "POCKET-001", "qty": 20, "condition": "Damaged"}])
        receive_stock("Van - Sales 1 - LV", [{"item_code": "POCKET-001", "qty": 40, "condition": "Saleable"}])
        receive_stock("Van - Sales 1 - LV", [{"item_code": "POCKET-001", "qty": 10, "condition": "Damaged"}])
        receive_stock(MAIN_SALEABLE_WAREHOUSE, [{"item_code": "POCKET-001", "qty": 15, "condition": "Transit"}])
        receive_stock(MAIN_SALEABLE_WAREHOUSE, [{"item_code": "POCKET-001", "qty": 60, "condition": "Trial"}])

        # Reserve 30 on Main warehouse
        reserve_order_stock("MPS-500", [{"item_code": "POCKET-001", "qty": 30}], source_warehouse=MAIN_SALEABLE_WAREHOUSE)

        # Shopify available MUST be ONLY Main Saleable (100) - Main Reserved (30) = 70!
        shopify = get_shopify_available_stock(["POCKET-001"])
        self.assertFalse(shopify["live_push_enabled"])
        self.assertEqual(shopify["items"][0]["shopify_available_qty"], 70.0)

        # Stock Overview reflects exact physical/reserved/available
        ov = get_stock_overview(location=MAIN_SALEABLE_WAREHOUSE, condition="Saleable")
        p_row = next(r for r in ov["items"] if r["item_code"] == "POCKET-001")
        self.assertEqual((p_row["physical_qty"], p_row["reserved_qty"], p_row["available_qty"]), (100.0, 30.0, 70.0))

        # Warehouse Task lifecycle MUST NOT create any Stock Entry
        se_count_before = len(frappe.db.tables["Stock Entry"])
        t = create_warehouse_task(title="Pack stand for Malmö", instructions="Internal only", assigned_to="warehouse@miniperfumes.se")
        add_warehouse_task_comment(t["task"], "Packed 6 slots")
        done = update_warehouse_task_status(t["task"], "Done")
        self.assertEqual(done["status"], "Done")
        self.assertEqual(len(list_warehouse_tasks(status="Done")), 1)
        self.assertEqual(len(frappe.db.tables["Stock Entry"]), se_count_before)

    def test_phase2_rbac_and_doctype_schemas(self):
        # Salesperson lacks can_record_stock_movements & can_manage_deliveries -> 403
        frappe.session.user = "sales1@miniperfumes.se"
        with self.assertRaises(frappe.PermissionError):
            receive_stock(MAIN_SALEABLE_WAREHOUSE, [{"item_code": "POCKET-001", "qty": 5}])
        with self.assertRaises(frappe.PermissionError):
            transfer_stock(MAIN_SALEABLE_WAREHOUSE, "Van - Sales 1 - LV", [{"item_code": "POCKET-001", "qty": 5}])
        with self.assertRaises(frappe.PermissionError):
            correct_stock_count(MAIN_SALEABLE_WAREHOUSE, "POCKET-001", 10, 10, "Audit")
        with self.assertRaises(frappe.PermissionError):
            dispatch_order("MPS-1", "Shop A", [{"item_code": "POCKET-001", "qty": 1}])

        root = pathlib.Path(__file__).resolve().parent.parent
        for rel in (
            "miniperfumes_crm/miniperfumes_crm/doctype/crm_stock_reservation/crm_stock_reservation.json",
            "miniperfumes_crm/miniperfumes_crm/doctype/crm_delivery_dispatch/crm_delivery_dispatch.json",
            "miniperfumes_crm/miniperfumes_crm/doctype/crm_delivery_dispatch_item/crm_delivery_dispatch_item.json",
            "miniperfumes_crm/miniperfumes_crm/doctype/warehouse_task/warehouse_task.json",
            "miniperfumes_crm/miniperfumes_crm/doctype/warehouse_task_comment/warehouse_task_comment.json",
        ):
            p = root / rel
            self.assertTrue(p.exists(), f"Missing {rel}")
            json.loads(p.read_text())


if __name__ == "__main__":
    unittest.main()
