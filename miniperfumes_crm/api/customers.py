from __future__ import annotations

import json
from typing import Any

import frappe

from miniperfumes_crm.miniperfumes_crm.doctype.customer_company.customer_company import (
    COUNTRY_DEFAULTS,
    normalize_country,
    normalize_org_no,
)
from miniperfumes_crm.permissions.guard import require_crm_permission
from miniperfumes_crm.utils.idempotency import run_idempotent

ALLOWED_COMPANY_EDIT_FIELDS: tuple[str, ...] = (
    "company_name",
    "country",
    "org_no",
    "billing_contact",
    "billing_email",
    "billing_phone",
    "billing_address",
)

ALLOWED_SHOP_EDIT_FIELDS: tuple[str, ...] = (
    "custom_store_name",
    "customer_name",
    "custom_use_company_contact",
    "custom_crm_status",
    "custom_assigned_sales_person",
    "custom_city",
    "custom_state",
    "custom_last_physical_count_date",
    "custom_latitude",
    "custom_longitude",
    "custom_geocode_verified",
    "custom_opening_hours",
    "custom_best_visit_time",
    "custom_contact_availability",
    "custom_parking_entrance",
    "custom_next_action_note",
    "custom_next_action_owner",
    "custom_next_followup_date",
    "email_id",
    "mobile_no",
)


def _parse_json_arg(value: Any) -> dict[str, Any]:
    if value is None:
        return {}
    if isinstance(value, str):
        return json.loads(value)
    if isinstance(value, dict):
        return value
    frappe.throw("Expected a JSON object.")
    return {}


def resolve_shop_contact(shop: dict[str, Any], company: dict[str, Any] | None) -> dict[str, Any]:
    """Resolve effective shop contact details per Rev. 21 p. 21.

    `custom_use_company_contact` is OFF by default. When enabled, contact person,
    phone, and email inherit from the parent `Customer Company` while shop name
    and delivery address always remain distinct.
    """
    use_company = bool(int(shop.get("custom_use_company_contact") or 0))
    if use_company and company:
        return {
            "contact_person": company.get("billing_contact") or "",
            "email": company.get("billing_email") or "",
            "phone": company.get("billing_phone") or "",
            "inherited_from_company": True,
        }
    return {
        "contact_person": shop.get("customer_primary_contact") or shop.get("shop_contact_person") or "",
        "email": shop.get("email_id") or "",
        "phone": shop.get("mobile_no") or "",
        "inherited_from_company": False,
    }


@frappe.whitelist()
@require_crm_permission("can_view_customers")
def check_company_duplicate(country: str, org_no: str) -> dict[str, Any]:
    """Check for an existing `Customer Company` by normalized `country + org_no` (Rev. 21 p. 25)."""
    norm_country = normalize_country(country)
    norm_org = normalize_org_no(org_no, norm_country)
    if not norm_org:
        return {"duplicate_found": False, "company": None, "shops": []}

    company = frappe.db.get_value(
        "Customer Company",
        {"country": norm_country, "normalized_org_no": norm_org},
        [
            "name",
            "company_name",
            "country",
            "org_no",
            "normalized_org_no",
            "currency",
            "default_price_list",
            "billing_contact",
            "billing_email",
            "billing_phone",
            "billing_address",
        ],
        as_dict=True,
    )
    if not company:
        return {"duplicate_found": False, "company": None, "shops": []}

    shops = frappe.get_all(
        "Customer",
        filters={"custom_company": company["name"]},
        fields=[
            "name",
            "customer_name",
            "custom_store_name",
            "custom_city",
            "custom_crm_status",
            "custom_assigned_sales_person",
        ],
        order_by="customer_name asc",
    )
    return {
        "duplicate_found": True,
        "company": company,
        "shops": shops,
    }


@frappe.whitelist()
@require_crm_permission("can_edit_customers")
def create_company_and_first_shop(
    company_data: dict[str, Any] | str,
    shop_data: dict[str, Any] | str,
    idempotency_key: str | None = None,
) -> dict[str, Any]:
    """Create a new `Customer Company` and its first `Customer` (Shop).

    Blocks automatic duplicate creation when `country + org_no` already exists,
    forcing an explicit choice to use an existing shop or call `add_shop_to_company`.
    """
    comp_in = _parse_json_arg(company_data)
    shop_in = _parse_json_arg(shop_data)

    country = normalize_country(comp_in.get("country"))
    org_no = (comp_in.get("org_no") or "").strip()
    norm_org = normalize_org_no(org_no, country)
    company_name = (comp_in.get("company_name") or "").strip()
    shop_name = (shop_in.get("shop_name") or shop_in.get("custom_store_name") or "").strip()

    if not company_name:
        frappe.throw("Company name is required.")
    if not shop_name:
        frappe.throw("Shop name is required.")

    payload = {"company_data": comp_in, "shop_data": shop_in}

    def _create() -> dict[str, Any]:
        if norm_org:
            dup = check_company_duplicate(country=country, org_no=org_no)
            if dup["duplicate_found"]:
                frappe.throw(
                    f"Company with {country} Org. No '{org_no}' already exists ({dup['company']['name']}). "
                    "Select an existing shop or add a new shop to that company."
                )

        currency, price_list = COUNTRY_DEFAULTS[country]
        comp_doc = frappe.new_doc("Customer Company")
        comp_doc.company_name = company_name
        comp_doc.country = country
        comp_doc.org_no = org_no
        comp_doc.normalized_org_no = norm_org
        comp_doc.currency = currency
        comp_doc.default_price_list = price_list
        comp_doc.billing_contact = comp_in.get("billing_contact") or ""
        comp_doc.billing_email = comp_in.get("billing_email") or ""
        comp_doc.billing_phone = comp_in.get("billing_phone") or ""
        comp_doc.billing_address = comp_in.get("billing_address") or ""
        comp_doc.needs_org_no_review = 0 if norm_org else 1
        comp_doc.insert(ignore_permissions=True)

        shop_doc = _insert_shop_for_company(comp_doc, shop_in)
        return {
            "reference_doctype": "Customer",
            "reference_name": shop_doc.name,
            "company": comp_doc.name,
            "shop": shop_doc.name,
        }

    if idempotency_key:
        return run_idempotent(
            idempotency_key=idempotency_key,
            endpoint="miniperfumes_crm.api.customers.create_company_and_first_shop",
            payload=payload,
            handler=_create,
            required_permission="can_edit_customers",
        )
    return _create()


@frappe.whitelist()
@require_crm_permission("can_edit_customers")
def add_shop_to_company(
    company_name: str,
    shop_data: dict[str, Any] | str,
    idempotency_key: str | None = None,
) -> dict[str, Any]:
    """Explicitly add an additional Shop (`Customer`) to an existing `Customer Company`."""
    shop_in = _parse_json_arg(shop_data)
    if not frappe.db.exists("Customer Company", company_name):
        frappe.throw(f"Customer Company '{company_name}' does not exist.")

    payload = {"company_name": company_name, "shop_data": shop_in}

    def _add() -> dict[str, Any]:
        comp_doc = frappe.get_doc("Customer Company", company_name)
        shop_doc = _insert_shop_for_company(comp_doc, shop_in)
        return {
            "reference_doctype": "Customer",
            "reference_name": shop_doc.name,
            "company": comp_doc.name,
            "shop": shop_doc.name,
        }

    if idempotency_key:
        return run_idempotent(
            idempotency_key=idempotency_key,
            endpoint="miniperfumes_crm.api.customers.add_shop_to_company",
            payload=payload,
            handler=_add,
            required_permission="can_edit_customers",
        )
    return _add()


def _insert_shop_for_company(comp_doc: Any, shop_in: dict[str, Any]) -> Any:
    shop_name = (shop_in.get("shop_name") or shop_in.get("custom_store_name") or "").strip()
    if not shop_name:
        frappe.throw("Shop name is required.")

    country = normalize_country(getattr(comp_doc, "country", "Sweden"))
    currency, price_list = COUNTRY_DEFAULTS[country]

    shop_doc = frappe.new_doc("Customer")
    shop_doc.customer_name = shop_name
    shop_doc.custom_store_name = shop_name
    shop_doc.custom_company = comp_doc.name
    shop_doc.custom_organization_number = getattr(comp_doc, "org_no", "") or ""
    shop_doc.territory = country
    shop_doc.default_currency = currency
    shop_doc.default_price_list = price_list
    shop_doc.customer_group = shop_in.get("customer_group") or "Tester"
    shop_doc.custom_crm_status = shop_in.get("custom_crm_status") or "Ingen status"
    shop_doc.custom_use_company_contact = 1 if int(shop_in.get("custom_use_company_contact") or 0) else 0
    shop_doc.custom_city = shop_in.get("custom_city") or ""
    shop_doc.custom_state = shop_in.get("custom_state") or ""
    shop_doc.custom_assigned_sales_person = (
        shop_in.get("custom_assigned_sales_person")
        or getattr(getattr(frappe, "session", None), "user", None)
    )
    shop_doc.email_id = shop_in.get("email_id") or ""
    shop_doc.mobile_no = shop_in.get("mobile_no") or ""
    shop_doc.custom_opening_hours = shop_in.get("custom_opening_hours") or ""
    shop_doc.custom_best_visit_time = shop_in.get("custom_best_visit_time") or ""
    shop_doc.custom_contact_availability = shop_in.get("custom_contact_availability") or ""
    shop_doc.custom_parking_entrance = shop_in.get("custom_parking_entrance") or ""
    shop_doc.insert(ignore_permissions=True)
    return shop_doc


@frappe.whitelist()
@require_crm_permission("can_view_customers")
def list_customers(
    search: str | None = None,
    country: str | None = None,
    crm_status: str | None = None,
    assigned_sales_person: str | None = None,
    limit: int = 100,
) -> list[dict[str, Any]]:
    """Shared read-all shop directory (`alla säljare kan se kunderna`, View 08 p. 15)."""
    filters: dict[str, Any] = {}
    if country:
        filters["territory"] = normalize_country(country)
    if crm_status:
        filters["custom_crm_status"] = crm_status
    if assigned_sales_person:
        filters["custom_assigned_sales_person"] = assigned_sales_person

    rows = frappe.get_all(
        "Customer",
        filters=filters,
        fields=[
            "name",
            "customer_name",
            "custom_store_name",
            "custom_company",
            "custom_organization_number",
            "territory",
            "default_currency",
            "custom_crm_status",
            "custom_city",
            "custom_assigned_sales_person",
            "custom_next_followup_date",
        ],
        order_by="customer_name asc",
        limit_page_length=int(limit or 100),
    )

    if search and search.strip():
        needle = search.strip().lower()
        norm_needle = normalize_org_no(search)
        rows = [
            r
            for r in rows
            if needle in str(r.get("customer_name") or "").lower()
            or needle in str(r.get("custom_store_name") or "").lower()
            or needle in str(r.get("custom_city") or "").lower()
            or (norm_needle and norm_needle in normalize_org_no(r.get("custom_organization_number")))
        ]
    return rows


@frappe.whitelist()
@require_crm_permission("can_view_customers")
def get_customer_profile(customer: str) -> dict[str, Any]:
    """Return full Company + Shop + sibling shops + resolved contact profile."""
    shop = frappe.get_doc("Customer", customer).as_dict()
    company_id = shop.get("custom_company")
    company = frappe.get_doc("Customer Company", company_id).as_dict() if company_id else None
    sibling_shops = (
        frappe.get_all(
            "Customer",
            filters={"custom_company": company_id},
            fields=["name", "customer_name", "custom_store_name", "custom_city", "custom_crm_status"],
            order_by="customer_name asc",
        )
        if company_id
        else []
    )
    return {
        "shop": shop,
        "company": company,
        "sibling_shops": sibling_shops,
        "effective_contact": resolve_shop_contact(shop, company),
    }


@frappe.whitelist()
@require_crm_permission("can_edit_customers")
def update_company_fields(company_name: str, updates: dict[str, Any] | str) -> dict[str, Any]:
    """Inline auto-save for `Customer Company` (never rewrites issued/signed documents)."""
    data = _parse_json_arg(updates)
    doc = frappe.get_doc("Customer Company", company_name)
    changed: dict[str, dict[str, Any]] = {}

    for field, value in data.items():
        if field not in ALLOWED_COMPANY_EDIT_FIELDS:
            frappe.throw(f"Field '{field}' is not editable on Customer Company.")
        old_val = getattr(doc, field, None)
        if old_val != value:
            setattr(doc, field, value)
            changed[field] = {"before": old_val, "after": value}

    if changed:
        doc.save(ignore_permissions=True)

    return {
        "company": doc.name,
        "saved": True,
        "changed_fields": changed,
    }


@frappe.whitelist()
@require_crm_permission("can_edit_customers")
def update_shop_fields(customer: str, updates: dict[str, Any] | str) -> dict[str, Any]:
    """Inline auto-save for `Customer` (Shop) (never rewrites issued/signed documents)."""
    data = _parse_json_arg(updates)
    doc = frappe.get_doc("Customer", customer)
    changed: dict[str, dict[str, Any]] = {}

    for field, value in data.items():
        if field not in ALLOWED_SHOP_EDIT_FIELDS:
            frappe.throw(f"Field '{field}' is not editable on Customer (Shop).")
        if field == "custom_use_company_contact":
            value = 1 if int(value or 0) else 0
        old_val = getattr(doc, field, None)
        if old_val != value:
            setattr(doc, field, value)
            changed[field] = {"before": old_val, "after": value}

    if changed:
        doc.save(ignore_permissions=True)

    return {
        "shop": doc.name,
        "saved": True,
        "changed_fields": changed,
    }
