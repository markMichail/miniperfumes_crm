from __future__ import annotations

from collections import defaultdict
from typing import Any

import frappe

from miniperfumes_crm.miniperfumes_crm.doctype.customer_company.customer_company import (
    COUNTRY_DEFAULTS,
    normalize_country,
    normalize_org_no,
)


def map_legacy_group_to_crm_status(customer_group: str | None) -> str:
    grp = (customer_group or "").strip().lower()
    if grp == "tester":
        return "Test"
    if grp == "seller":
        return "Återförsäljare"
    return "Ingen status"


def plan_customer_company_backfill(customers: list[dict[str, Any]]) -> dict[str, Any]:
    """Pure planner for Option A Customer → Customer Company backfill.

    - Customers with a non-empty `org_no` group by `(normalized_country, normalized_org_no)`.
    - Customers with a blank `org_no` receive a 1-to-1 `Customer Company` flagged
      `needs_org_no_review = 1` so unrelated shops are never merged.
    - Existing `Customer` records are never renamed, deleted, or merged.
    """
    grouped: dict[tuple[str, str], list[dict[str, Any]]] = defaultdict(list)
    blank_org_customers: list[dict[str, Any]] = []

    for cust in customers:
        country = normalize_country(cust.get("territory"))
        norm_org = normalize_org_no(cust.get("custom_organization_number"), country)
        if norm_org:
            grouped[(country, norm_org)].append(cust)
        else:
            blank_org_customers.append(cust)

    companies_to_create: list[dict[str, Any]] = []
    for (country, norm_org), members in sorted(grouped.items()):
        primary = members[0]
        currency, price_list = COUNTRY_DEFAULTS[country]
        companies_to_create.append(
            {
                "country": country,
                "org_no": (primary.get("custom_organization_number") or "").strip(),
                "normalized_org_no": norm_org,
                "company_name": (primary.get("customer_name") or primary.get("name") or "").strip(),
                "currency": currency,
                "default_price_list": price_list,
                "billing_email": primary.get("email_id") or "",
                "billing_phone": primary.get("mobile_no") or "",
                "needs_org_no_review": 0,
                "shop_names": [m["name"] for m in members],
            }
        )

    for cust in blank_org_customers:
        country = normalize_country(cust.get("territory"))
        currency, price_list = COUNTRY_DEFAULTS[country]
        companies_to_create.append(
            {
                "country": country,
                "org_no": "",
                "normalized_org_no": "",
                "company_name": (cust.get("customer_name") or cust.get("name") or "").strip(),
                "currency": currency,
                "default_price_list": price_list,
                "billing_email": cust.get("email_id") or "",
                "billing_phone": cust.get("mobile_no") or "",
                "needs_org_no_review": 1,
                "shop_names": [cust["name"]],
            }
        )

    return {
        "total_customers": len(customers),
        "companies_planned": len(companies_to_create),
        "multi_shop_groups": sum(1 for c in companies_to_create if len(c["shop_names"]) > 1),
        "blank_org_companies": len(blank_org_customers),
        "companies": companies_to_create,
    }


def run_customer_company_backfill(dry_run: bool = True) -> dict[str, Any]:
    """Idempotent, reversible Option A backfill for staging/production cutover.

    Run via bench execute:
      bench --site <staging> execute miniperfumes_crm.utils.backfill_customers.run_customer_company_backfill --kwargs "{'dry_run': True}"
    """
    customers = frappe.get_all(
        "Customer",
        fields=[
            "name",
            "customer_name",
            "custom_store_name",
            "custom_organization_number",
            "custom_company",
            "custom_crm_status",
            "customer_group",
            "territory",
            "email_id",
            "mobile_no",
        ],
        order_by="name asc",
    )

    unlinked = [c for c in customers if not c.get("custom_company")]
    plan = plan_customer_company_backfill(unlinked)

    if dry_run:
        return {"dry_run": True, **plan}

    created_companies = 0
    linked_shops = 0
    cust_map = {c["name"]: c for c in customers}

    for entry in plan["companies"]:
        comp_id = None
        if entry["normalized_org_no"]:
            comp_id = frappe.db.get_value(
                "Customer Company",
                {
                    "country": entry["country"],
                    "normalized_org_no": entry["normalized_org_no"],
                },
                "name",
            )

        if not comp_id:
            comp_doc = frappe.new_doc("Customer Company")
            comp_doc.company_name = entry["company_name"]
            comp_doc.country = entry["country"]
            comp_doc.org_no = entry["org_no"]
            comp_doc.normalized_org_no = entry["normalized_org_no"]
            comp_doc.currency = entry["currency"]
            comp_doc.default_price_list = entry["default_price_list"]
            comp_doc.billing_email = entry["billing_email"]
            comp_doc.billing_phone = entry["billing_phone"]
            comp_doc.needs_org_no_review = entry["needs_org_no_review"]
            comp_doc.insert(ignore_permissions=True)
            comp_id = comp_doc.name
            created_companies += 1

        for shop_name in entry["shop_names"]:
            cust_row = cust_map.get(shop_name, {})
            updates: dict[str, Any] = {"custom_company": comp_id}
            if not cust_row.get("custom_crm_status") or cust_row.get("custom_crm_status") == "Ingen status":
                updates["custom_crm_status"] = map_legacy_group_to_crm_status(
                    cust_row.get("customer_group")
                )
            frappe.db.set_value("Customer", shop_name, updates, update_modified=False)
            linked_shops += 1

    return {
        "dry_run": False,
        "created_companies": created_companies,
        "linked_shops": linked_shops,
        **plan,
    }
