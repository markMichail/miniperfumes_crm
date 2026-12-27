from __future__ import annotations

import base64
import io
import json
import pathlib
import unittest
import zipfile

from tests.frappe_stub import install_frappe_stub

frappe = install_frappe_stub()

from miniperfumes_crm.api.bootstrap import get_home_dashboard
from miniperfumes_crm.api.deliveries import confirm_shop_receipt, dispatch_order
from miniperfumes_crm.api.exchanges import confirm_product_exchange
from miniperfumes_crm.api.orders import (
    amend_confirmed_document,
    confirm_sales_order,
    confirm_trial_order,
    get_document_history,
    list_billing_records,
    list_customer_stands,
    prepare_reorder_draft,
    update_billing_record,
)
from miniperfumes_crm.api.reports import (
    export_report_excel,
    get_order_report,
    list_saved_report_views,
    save_report_view,
)
from miniperfumes_crm.api.routes import (
    build_route_plan,
    list_map_shops,
    record_physical_shop_count,
    update_shop_geocode,
)
from miniperfumes_crm.api.settlements import confirm_trial_settlement
from miniperfumes_crm.api.templates import (
    dispatch_event_emails,
    list_email_logs,
    preview_document_template,
    render_sanitized_pdf_preview,
    resolve_deduplicated_recipients,
    retry_email_log,
    save_document_template,
    save_email_rule,
    save_email_template,
)
from miniperfumes_crm.utils.form_rules import (
    calculate_v2_order_totals,
    compute_signed_content_hash,
    validate_mixed_box,
)
from miniperfumes_crm.utils.legacy_guards import apply_v2_legacy_script_guards
from miniperfumes_crm.utils.warehouses import (
    MAIN_SALEABLE_WAREHOUSE,
    ON_TRIAL_WAREHOUSE,
    resolve_condition_warehouse,
)


def _seed_base_data():
    frappe.db.reset()
    frappe._sent_emails.clear()
    frappe.conf["enable_crm_outbound_email"] = 0
    frappe.session.user = "admin@miniperfumes.se"

    # Companies & Customers (SE + DK)
    frappe.db.tables["Customer Company"]["COMP-SE"] = {
        "name": "COMP-SE",
        "company_name": "Exempelbolaget AB",
        "org_no": "559000-0001",
        "country": "Sweden",
        "billing_email": "billing@exempel.se",
    }
    frappe.db.tables["Customer Company"]["COMP-DK"] = {
        "name": "COMP-DK",
        "company_name": "Dansk Butik ApS",
        "org_no": "12345678",
        "country": "Denmark",
        "billing_email": "faktura@dansk.dk",
    }
    frappe.db.tables["Customer"]["SHOP-SE"] = {
        "name": "SHOP-SE",
        "customer_name": "Exempelbutiken Malmö",
        "custom_store_name": "Exempelbutiken Malmö",
        "custom_company": "COMP-SE",
        "custom_city": "Malmö",
        "territory": "Sweden",
        "email_id": "shop@exempel.se",
        "custom_crm_status": "Active",
        "custom_next_followup_date": "2026-12-27",
        "custom_latitude": 55.605,
        "custom_longitude": 13.0038,
        "custom_geocode_verified": 1,
    }
    frappe.db.tables["Customer"]["SHOP-DK"] = {
        "name": "SHOP-DK",
        "customer_name": "København Parfume",
        "custom_store_name": "København Parfume",
        "custom_company": "COMP-DK",
        "custom_city": "København",
        "territory": "Denmark",
        "email_id": "butik@dansk.dk",
        "custom_crm_status": "Active",
        "custom_latitude": 55.6761,
        "custom_longitude": 12.5683,
        "custom_geocode_verified": 1,
    }

    # Items (Pocket + Mini) and Prices (SEK + DKK)
    for code, itype, sek, dkk in (
        ("POCKET-383", "Pocket", 50.0, 40.0),
        ("POCKET-446", "Pocket", 50.0, 40.0),
        ("MINI-001", "Mini", 100.0, 80.0),
        ("MINI-002", "Mini", 100.0, 80.0),
    ):
        frappe.db.tables["Item"][code] = {
            "name": code,
            "item_code": code,
            "item_name": code,
            "custom_type": itype,
        }
        frappe.db.tables["Item Price"][f"{code}-SEK"] = {
            "name": f"{code}-SEK",
            "item_code": code,
            "price_list": "Standard Selling",
            "price_list_rate": sek,
        }
        frappe.db.tables["Item Price"][f"{code}-DKK"] = {
            "name": f"{code}-DKK",
            "item_code": code,
            "price_list": "Standard Selling - DKK",
            "price_list_rate": dkk,
        }
        # Stock in Main & Van 1
        for wh in (MAIN_SALEABLE_WAREHOUSE, "Van - Sales 1 - LV"):
            key = f"{code}::{wh}"
            frappe.db.tables["Bin"][key] = {
                "name": key,
                "item_code": code,
                "warehouse": wh,
                "actual_qty": 200.0,
            }


class TestPhase3FormsAndBusinessRules(unittest.TestCase):
    def setUp(self):
        _seed_base_data()

    def test_discount_order_fixed_first_then_percentage(self):
        totals = calculate_v2_order_totals(
            [{"item_code": "POCKET-383", "custom_type": "Pocket", "qty": 20, "rate": 50.0}],
            fixed_discount=200.0,
            percentage_discount=10.0,
        )
        # 1000 - 200 = 800; 10% of 800 = 80 -> net 720 (NOT 1000 - 200 - 100 = 700)
        self.assertEqual(totals["gross_total"], 1000.0)
        self.assertEqual(totals["after_fixed_discount"], 800.0)
        self.assertEqual(totals["percentage_discount_amount"], 80.0)
        self.assertEqual(totals["net_total"], 720.0)

    def test_mixed_box_rules_pocket_and_mini(self):
        validate_mixed_box("Pocket", 12, 12)
        validate_mixed_box("Mini", 6, 6)
        with self.assertRaises(frappe.ValidationError):
            validate_mixed_box("Pocket", 10, 14)

    def test_trial_order_validation_clock_and_shop_receipt_gate_and_partial_settlement(self):
        # 45 days is rejected (only 30, 60 allowed)
        with self.assertRaises(frappe.ValidationError):
            confirm_trial_order(
                {
                    "customer": "SHOP-SE",
                    "trial_days": 45,
                    "signed_date": "2026-12-01",
                    "signer_name": "Kund Test",
                    "customer_signature": "data:image/png;base64,SIG",
                    "items": [{"item_code": "POCKET-383", "qty": 20, "rate": 50.0}],
                }
            )

        # Confirmed 30-day Trial Order dispatched via PostNord (in transit — NOT yet received!)
        res = confirm_trial_order(
            {
                "customer": "SHOP-SE",
                "trial_days": 30,
                "signed_date": "2026-12-01",
                "delivery_method": "Skickas (PostNord / lager)",
                "source_warehouse": MAIN_SALEABLE_WAREHOUSE,
                "signer_name": "Anna Kund",
                "customer_signature": "data:image/png;base64,SIG",
                "visit_mode": "new",
                "items": [
                    {"item_code": "POCKET-383", "custom_type": "Pocket", "qty": 20, "tester_qty": 2, "rate": 50.0}
                ],
                "stands": [
                    {"container_template": "Pocket Small Stand", "stand_label": "Stand A"},
                    {"container_template": "Pocket Small Stand", "stand_label": "Stand B"},
                ],
            }
        )
        self.assertEqual(res["trial_end_date"], "2026-12-31")
        self.assertEqual(len(res["stands"]), 2)
        self.assertIsNone(res["billing_record"])  # Trial placement does NOT create billing record
        self.assertIsNotNone(res["linked_visit"])

        # Dispatch to transit (still NOT received by shop)
        disp = dispatch_order(
            sales_order=res["sales_order"],
            customer="SHOP-SE",
            order_type="Trial Order",
            source_warehouse=MAIN_SALEABLE_WAREHOUSE,
            delivery_method="Skickas (PostNord / lager)",
            items=[{"item_code": "POCKET-383", "qty": 20, "tester_qty": 2}],
            atomic_on_spot_receipt=0,
        )

        # Shop Receipt Gate MUST block settlement while in transit!
        with self.assertRaises(frappe.ValidationError):
            confirm_trial_settlement(
                {
                    "trial_order": res["sales_order"],
                    "customer": "SHOP-SE",
                    "signer_name": "Anna Kund",
                    "customer_signature": "data:image/png;base64,SIG",
                    "items": [{"item_code": "POCKET-383", "qty_sold_retained": 20}],
                }
            )

        # Confirm Shop Receipt -> goods move to On Trial - LV
        confirm_shop_receipt(disp["dispatch"])

        # Refill lines inside settlement MUST be blocked
        with self.assertRaises(frappe.ValidationError):
            confirm_trial_settlement(
                {
                    "trial_order": res["sales_order"],
                    "customer": "SHOP-SE",
                    "refill_items": [{"item_code": "POCKET-446", "qty": 12}],
                    "items": [{"item_code": "POCKET-383", "qty_sold_retained": 20}],
                }
            )

        # Partial Settlement #1: settle Stand A only (10 sold, 1 returned saleable, 1 tester, 1 damaged, 1 missing, 6 remaining)
        stand_a, stand_b = res["stands"]
        set1 = confirm_trial_settlement(
            {
                "trial_order": res["sales_order"],
                "customer": "SHOP-SE",
                "settlement_date": "2026-12-20",
                "return_location": "Van - Sales 1 - LV",
                "signer_name": "Anna Kund",
                "customer_signature": "data:image/png;base64,SIG",
                "settled_stands": [stand_a],
                "items": [
                    {
                        "item_code": "POCKET-383",
                        "qty_sold_retained": 10,
                        "qty_returned_saleable": 1,
                        "qty_returned_testers": 1,
                        "qty_damaged_return": 1,
                        "qty_missing": 1,
                        "qty_remaining_on_trial": 6,
                    }
                ],
            }
        )
        # Chargeable = (10 sold + 1 missing) * 50 SEK = 550 SEK, Net 10 due 2026-12-30
        self.assertEqual(set1["chargeable_net_total"], 550.0)
        bill = frappe.get_doc("CRM Billing Record", set1["billing_record"])
        self.assertEqual(bill.payment_terms_days, 10)
        self.assertEqual(bill.due_date, "2026-12-30")

        # Verify damaged return went to Van 1 Damaged warehouse (separate from saleable!)
        van1_dmg = resolve_condition_warehouse("Van - Sales 1 - LV", "Damaged")
        self.assertEqual(frappe.db.tables["Bin"][f"POCKET-383::{van1_dmg}"]["actual_qty"], 1.0)

        # Stand A settled, Stand B STILL open with original trial end date 2026-12-31
        stands_after = {s["name"]: s for s in list_customer_stands(customer="SHOP-SE")}
        self.assertEqual(stands_after[stand_a]["custody_status"], "Settled - Owned")
        self.assertEqual(stands_after[stand_b]["custody_status"], "Pending Dispatch")
        self.assertEqual(stands_after[stand_b]["trial_end_date"], "2026-12-31")

        # Partial Settlement #2: only the remaining 6 pcs can be reconciled (no double-charge!)
        set2 = confirm_trial_settlement(
            {
                "trial_order": res["sales_order"],
                "customer": "SHOP-SE",
                "settlement_date": "2026-12-27",
                "return_location": MAIN_SALEABLE_WAREHOUSE,
                "signer_name": "Anna Kund",
                "customer_signature": "data:image/png;base64,SIG",
                "settled_stands": [stand_b],
                "items": [
                    {
                        "item_code": "POCKET-383",
                        "qty_sold_retained": 4,
                        "qty_returned_saleable": 2,
                        "qty_returned_testers": 0,
                        "qty_damaged_return": 0,
                        "qty_missing": 0,
                        "qty_remaining_on_trial": 0,
                    }
                ],
            }
        )
        self.assertEqual(set2["chargeable_net_total"], 200.0)
        self.assertEqual(frappe.db.tables["Bin"][f"POCKET-383::{ON_TRIAL_WAREHOUSE}"]["actual_qty"], 0.0)

    def test_sales_order_net30_immutable_snapshot_amendment_and_reorder(self):
        so_res = confirm_sales_order(
            {
                "customer": "SHOP-SE",
                "signed_date": "2026-12-01",
                "source_warehouse": MAIN_SALEABLE_WAREHOUSE,
                "delivery_method": "Levererat på plats",
                "signer_name": "Butikschef",
                "customer_signature": "data:image/png;base64,SIG",
                "fixed_discount": 100.0,
                "percentage_discount": 10.0,
                "items": [{"item_code": "MINI-001", "custom_type": "Mini", "qty": 10, "rate": 100.0}],
            }
        )
        # (1000 - 100) * 0.9 = 810 SEK, Net 30 due 2026-12-31
        self.assertEqual(so_res["totals"]["net_total"], 810.0)
        bill = frappe.get_doc("CRM Billing Record", so_res["billing_record"])
        self.assertEqual(bill.payment_terms_days, 30)
        self.assertEqual(bill.due_date, "2026-12-31")

        # Update billing record manually (Fortnox ref + Paid)
        update_billing_record(bill.name, fortnox_invoice_ref="FNX-2026-88", payment_status="Paid", paid_amount=810.0)
        bills = list_billing_records(company="COMP-SE")
        self.assertEqual(bills[0]["fortnox_invoice_ref"], "FNX-2026-88")

        # Snapshot is strictly immutable
        snap_doc = frappe.get_doc("Document Snapshot", so_res["snapshot"])
        snap_doc.signer_name = "Tampered"
        with self.assertRaises(frappe.ValidationError):
            snap_doc.save()

        # Amendment creates linked Revision 2 without overwriting Revision 1
        amend = amend_confirmed_document(
            source_name=so_res["sales_order"],
            updated_payload={"items": [{"item_code": "MINI-001", "custom_type": "Mini", "qty": 12, "rate": 100.0}]},
            amendment_reason="Kund lade till 2 st",
            signer_name="Butikschef",
            customer_signature="data:image/png;base64,SIG2",
        )
        self.assertEqual(amend["revision_number"], 2)
        self.assertEqual(amend["amended_from_snapshot"], so_res["snapshot"])
        hist = get_document_history(source_name=so_res["sales_order"])
        self.assertEqual(len(hist), 2)

        # Reorder uses CURRENT catalogue prices (bump MINI-001 to 115 SEK first)
        frappe.db.tables["Item Price"]["MINI-001-SEK"]["price_list_rate"] = 115.0
        draft = prepare_reorder_draft(so_res["sales_order"])
        self.assertEqual(draft["items"][0]["rate"], 115.0)

    def test_content_hash_resign_guard(self):
        with self.assertRaises(frappe.ValidationError):
            confirm_sales_order(
                {
                    "customer": "SHOP-SE",
                    "signed_date": "2026-12-01",
                    "signer_name": "Test",
                    "customer_signature": "data:image/png;base64,SIG",
                    "signed_content_hash": "stale-hash-from-before-edit",
                    "items": [{"item_code": "POCKET-383", "qty": 5, "rate": 50.0}],
                }
            )

    def test_product_exchange_equal_qty_zero_money_and_damaged_routing(self):
        # Cross-category Pocket vs Mini rejected
        with self.assertRaises(frappe.ValidationError):
            confirm_product_exchange(
                {
                    "customer": "SHOP-SE",
                    "source_warehouse": "Van - Sales 1 - LV",
                    "signer_name": "Kund",
                    "customer_signature": "data:image/png;base64,SIG",
                    "outgoing_items": [{"item_code": "POCKET-383", "qty": 2}],
                    "incoming_items": [{"item_code": "MINI-001", "qty": 2}],
                }
            )

        # Non-zero monetary difference rejected
        with self.assertRaises(frappe.ValidationError):
            confirm_product_exchange(
                {
                    "customer": "SHOP-SE",
                    "monetary_difference": 50.0,
                    "outgoing_items": [{"item_code": "POCKET-383", "qty": 2}],
                    "incoming_items": [{"item_code": "POCKET-446", "qty": 2}],
                }
            )

        # Valid Pocket<->Pocket exchange with damaged return routed to Van 1 Damaged
        ex = confirm_product_exchange(
            {
                "customer": "SHOP-SE",
                "source_warehouse": "Van - Sales 1 - LV",
                "return_location": "Van - Sales 1 - LV",
                "signer_name": "Kund",
                "customer_signature": "data:image/png;base64,SIG",
                "outgoing_items": [{"item_code": "POCKET-383", "qty": 3}],
                "incoming_items": [{"item_code": "POCKET-446", "qty": 3, "is_damaged": 1, "damage_reason": "Trasig spray"}],
            }
        )
        self.assertEqual(ex["monetary_difference"], 0.0)
        van1_dmg = resolve_condition_warehouse("Van - Sales 1 - LV", "Damaged")
        self.assertEqual(frappe.db.tables["Bin"][f"POCKET-446::{van1_dmg}"]["actual_qty"], 3.0)
        self.assertEqual(frappe.db.tables["Bin"]["POCKET-383::Van - Sales 1 - LV"]["actual_qty"], 197.0)

    def test_legacy_server_script_guards_and_home_dashboard(self):
        frappe.db.tables["Server Script"]["Perfume Sales Order Business Rules"] = {
            "name": "Perfume Sales Order Business Rules",
            "script": "frappe.msgprint('legacy')",
        }
        dry = apply_v2_legacy_script_guards(dry_run=True)
        self.assertIn("Perfume Sales Order Business Rules", dry["to_guard"])
        self.assertNotIn("custom_crm_version", frappe.db.tables["Server Script"]["Perfume Sales Order Business Rules"]["script"])

        applied = apply_v2_legacy_script_guards(dry_run=False)
        self.assertIn("Perfume Sales Order Business Rules", applied["to_guard"])
        self.assertIn("custom_crm_version", frappe.db.tables["Server Script"]["Perfume Sales Order Business Rules"]["script"])

        dash = get_home_dashboard()
        self.assertEqual(dash["kpis"]["followups_today"], 1)
        self.assertEqual(len(dash["planned_followups"]), 1)
        self.assertGreater(dash["van"]["pocket_qty"], 0)


class TestPhase4TemplatesAndEmailGuard(unittest.TestCase):
    def setUp(self):
        _seed_base_data()

    def test_pdf_draft_vs_publish_and_leak_sanitizer(self):
        d1 = save_document_template(
            {
                "form_type": "Sales Order",
                "language": "SV",
                "title": "Orderbekräftelse {{order_ref}}",
                "visible_fields": ["order_ref", "customer_name", "internal_notes", "bcc_recipients"],
                "text_blocks": [
                    {"heading": "Tack", "body": "Hej {{customer_name}}"},
                    {"heading": "Hemligt", "body": "Internal", "internal_only": True},
                ],
            },
            publish=0,
        )
        self.assertEqual(d1["status"], "Draft")

        p1 = save_document_template(
            {
                "form_type": "Sales Order",
                "language": "SV",
                "title": "Orderbekräftelse {{order_ref}}",
                "visible_fields": ["order_ref", "customer_name", "internal_notes", "bcc_recipients"],
                "text_blocks": [
                    {"heading": "Tack", "body": "Hej {{customer_name}}"},
                    {"heading": "Hemligt", "body": "Internal", "internal_only": True},
                ],
            },
            publish=1,
        )
        self.assertEqual(p1["status"], "Published")
        preview = preview_document_template(p1["template"])
        self.assertNotIn("internal_notes", preview["visible_fields"])
        self.assertNotIn("bcc_recipients", preview["visible_fields"])
        self.assertEqual(len(preview["text_blocks"]), 1)

    def test_recipient_dedup_admin_invoice_basis_and_kill_switch_and_retry(self):
        rec = resolve_deduplicated_recipients(
            to_tokens=["customer_email", "shop@exempel.se"],
            cc_tokens=["customer_email", "company_billing_email"],
            bcc_tokens=["admin_email", "billing@exempel.se"],
            token_context={"customer_email": "shop@exempel.se", "company_billing_email": "billing@exempel.se"},
        )
        self.assertEqual(rec["to"], ["shop@exempel.se"])
        self.assertEqual(rec["cc"], ["billing@exempel.se"])
        self.assertEqual(rec["bcc"], ["admin@miniperfumes.se"])

        # Admin-only invoice basis NEVER leaks to customer
        admin_only = resolve_deduplicated_recipients(
            to_tokens=["customer_email"],
            cc_tokens=["company_billing_email"],
            bcc_tokens=[],
            token_context={"customer_email": "shop@exempel.se"},
            is_admin_invoice_basis=True,
        )
        self.assertEqual(admin_only["to"], ["admin@miniperfumes.se"])
        self.assertEqual(admin_only["cc"], [])

        # Confirm a Sales Order to get a real snapshot
        so = confirm_sales_order(
            {
                "customer": "SHOP-SE",
                "signed_date": "2026-12-27",
                "signer_name": "Kund",
                "customer_signature": "data:image/png;base64,SIG",
                "items": [{"item_code": "POCKET-383", "qty": 10, "rate": 50.0}],
            }
        )
        tpl = save_email_template(
            {
                "form_type": "Sales Order",
                "message_key": "customer_confirmation",
                "language": "SV",
                "to_tokens": ["customer_email"],
                "subject_template": "Bekräftelse {{order_ref}}",
                "body_template": "Hej {{customer_name}}",
            }
        )
        # Create TWO overlapping rules targeting the same message_key
        save_email_rule({"rule_name": "Rule A", "form_type": "Sales Order", "email_template": tpl["email_template"], "event_name": "on_confirm"})
        save_email_rule({"rule_name": "Rule B", "form_type": "Sales Order", "email_template": tpl["email_template"], "event_name": "on_confirm"})

        res = dispatch_event_emails(so["snapshot"], event_name="on_confirm", country="Sweden")
        self.assertEqual(len(res["logs"]), 1)
        self.assertEqual(len(res["skipped_duplicates"]), 1)
        self.assertEqual(res["logs"][0]["status"], "Blocked (Kill-Switch)")
        # CRITICAL: ZERO real emails sent!
        self.assertEqual(len(frappe._sent_emails), 0)

        # Idempotent retry reuses the exact same log identity
        ret = retry_email_log(res["logs"][0]["log"])
        self.assertEqual(ret["retry_count"], 1)
        self.assertEqual(len(list_email_logs()), 1)
        self.assertEqual(len(frappe._sent_emails), 0)


class TestPhase5ReportsAndRoutes(unittest.TestCase):
    def setUp(self):
        _seed_base_data()

    def test_report_sales_definition_separate_currencies_and_xlsx_export(self):
        # 1) Swedish Sales Order (500 SEK) -> then amended to 600 SEK (must count 600 ONCE, never 1100!)
        so_se = confirm_sales_order(
            {
                "customer": "SHOP-SE",
                "signed_date": "2026-12-10",
                "signer_name": "Kund SE",
                "customer_signature": "data:image/png;base64,SIG",
                "items": [{"item_code": "POCKET-383", "qty": 10, "rate": 50.0}],
            }
        )
        amend_confirmed_document(
            source_name=so_se["sales_order"],
            updated_payload={"items": [{"item_code": "POCKET-383", "qty": 12, "rate": 50.0}]},
            amendment_reason="Uppdaterat antal",
            signer_name="Kund SE",
            customer_signature="data:image/png;base64,SIG2",
        )
        # 2) Danish Sales Order (400 DKK)
        confirm_sales_order(
            {
                "customer": "SHOP-DK",
                "signed_date": "2026-12-11",
                "signer_name": "Kund DK",
                "customer_signature": "data:image/png;base64,SIG",
                "items": [{"item_code": "POCKET-383", "qty": 10, "rate": 40.0}],
            }
        )
        # 3) Trial Order (must be excluded from sales totals!)
        confirm_trial_order(
            {
                "customer": "SHOP-SE",
                "trial_days": 30,
                "signed_date": "2026-12-12",
                "signer_name": "Kund SE",
                "customer_signature": "data:image/png;base64,SIG",
                "items": [{"item_code": "POCKET-383", "qty": 20, "rate": 50.0}],
            }
        )
        # 4) Exchange (must be excluded from sales totals!)
        confirm_product_exchange(
            {
                "customer": "SHOP-SE",
                "source_warehouse": "Van - Sales 1 - LV",
                "signer_name": "Kund SE",
                "customer_signature": "data:image/png;base64,SIG",
                "outgoing_items": [{"item_code": "POCKET-383", "qty": 2}],
                "incoming_items": [{"item_code": "POCKET-446", "qty": 2}],
            }
        )

        rep = get_order_report(report_tab="all")
        self.assertEqual(rep["sales_totals_by_currency"]["SEK"], 600.0)
        self.assertEqual(rep["sales_totals_by_currency"]["DKK"], 400.0)
        self.assertEqual(rep["sales_counts_by_currency"]["SEK"], 1)
        self.assertEqual(rep["sales_counts_by_currency"]["DKK"], 1)

        # Saved report view update-by-name
        v1 = save_report_view("Min vy", filters={"country": "Sweden"}, columns=["source_name", "net_total"])
        v2 = save_report_view("Min vy", filters={"country": "Sweden"}, columns=["source_name", "currency", "net_total"])
        self.assertFalse(v1["updated_existing"])
        self.assertTrue(v2["updated_existing"])
        self.assertEqual(len(list_saved_report_views()), 1)

        # Valid OOXML .xlsx export honoring exact custom columns
        exp = export_report_excel(columns=["source_name", "currency", "net_total"])
        raw = base64.b64decode(exp["content_base64"])
        with zipfile.ZipFile(io.BytesIO(raw)) as zf:
            names = zf.namelist()
            self.assertIn("xl/worksheets/sheet1.xml", names)
            xml_text = zf.read("xl/worksheets/sheet1.xml").decode("utf-8")
            self.assertIn("Referens", xml_text)
            self.assertIn("Valuta", xml_text)
            self.assertIn("Netto", xml_text)

        # Permission guard: sales user without can_export_excel is blocked
        frappe.db.tables["CRM User Permission"]["sales1@miniperfumes.se"] = {
            "name": "sales1@miniperfumes.se",
            "user": "sales1@miniperfumes.se",
            "is_active": 1,
            "can_view_team_reports": 1,
            "can_export_excel": 0,
        }
        frappe.session.user = "sales1@miniperfumes.se"
        with self.assertRaises(frappe.PermissionError):
            export_report_excel()

    def test_routes_geocode_and_physical_shop_count(self):
        shops = list_map_shops()
        self.assertEqual(len(shops), 2)

        update_shop_geocode("SHOP-SE", 55.605, 13.0038, verified=1)
        route = build_route_plan(["SHOP-SE", "SHOP-DK"], start_address="Malmö C")
        self.assertGreater(route["estimated_straight_line_km"], 20.0)
        self.assertEqual(len(route["navigation_sections"]), 1)
        self.assertIn("google.com/maps/dir", route["navigation_sections"][0]["google_maps_url"])

        cnt = record_physical_shop_count("SHOP-SE", [{"item_code": "POCKET-383", "qty": 18}], count_date="2026-12-27")
        self.assertEqual(cnt["counted_items"], 1)
        self.assertEqual(frappe.db.get_value("Customer", "SHOP-SE", "custom_last_physical_count_date"), "2026-12-27")

    def test_all_doctype_jsons_parse_cleanly(self):
        root = pathlib.Path("/Users/markmichail/Techorus/miniperfumes_crm/miniperfumes_crm/miniperfumes_crm/doctype")
        json_files = list(root.glob("*/*.json"))
        self.assertGreaterEqual(len(json_files), 20)
        for jf in json_files:
            parsed = json.loads(jf.read_text(encoding="utf-8"))
            self.assertEqual(parsed.get("doctype"), "DocType", f"Invalid DocType JSON: {jf}")
            self.assertTrue(parsed.get("name"), f"Missing name in {jf}")


if __name__ == "__main__":
    unittest.main()
