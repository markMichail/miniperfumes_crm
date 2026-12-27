from __future__ import annotations

import datetime
import json
import math
from typing import Any
from urllib.parse import quote_plus

import frappe

from miniperfumes_crm.permissions.guard import require_crm_permission


def _parse_json(value: Any, default: Any = None) -> Any:
    if value is None or value == "":
        return default
    if isinstance(value, str):
        return json.loads(value)
    return value


def _haversine_km(lat1: float, lon1: float, lat2: float, lon2: float) -> float:
    r = 6371.0
    p1, p2 = math.radians(lat1), math.radians(lat2)
    dp = math.radians(lat2 - lat1)
    dl = math.radians(lon2 - lon1)
    a = math.sin(dp / 2) ** 2 + math.cos(p1) * math.cos(p2) * math.sin(dl / 2) ** 2
    return round(2 * r * math.asin(math.sqrt(a)), 2)


@frappe.whitelist()
@require_crm_permission("can_view_customers")
def list_map_shops(
    country: str | None = None,
    crm_status: str | None = None,
    search: str | None = None,
) -> list[dict[str, Any]]:
    """Return shops with geocoding status, follow-up date, and open-trial indicator (View 13)."""
    filters: dict[str, Any] = {}
    if country:
        filters["territory"] = country
    if crm_status:
        filters["custom_crm_status"] = crm_status

    shops = frappe.get_all(
        "Customer",
        filters=filters,
        fields=[
            "name",
            "customer_name",
            "custom_store_name",
            "custom_city",
            "territory",
            "custom_crm_status",
            "custom_assigned_sales_person",
            "custom_next_followup_date",
            "custom_last_physical_count_date",
            "custom_latitude",
            "custom_longitude",
            "custom_geocode_verified",
        ],
        order_by="customer_name asc",
        limit_page_length=500,
    )

    try:
        open_trial_shops = {
            s["customer"]
            for s in frappe.get_all(
                "Customer Stand Custody",
                filters={"custody_status": ["in", ["Pending Dispatch", "Dispatched", "On Trial"]]},
                fields=["customer"],
            )
        }
    except Exception:
        open_trial_shops = set()

    needle = (search or "").strip().lower()
    result: list[dict[str, Any]] = []
    for s in shops:
        if needle and needle not in str(s.get("custom_store_name") or s.get("customer_name") or "").lower() and needle not in str(s.get("custom_city") or "").lower():
            continue
        result.append(
            {
                **s,
                "has_open_trial": s["name"] in open_trial_shops,
                "geocode_verified": bool(int(s.get("custom_geocode_verified") or 0)),
            }
        )
    return result


@frappe.whitelist()
@require_crm_permission("can_edit_customers")
def update_shop_geocode(
    customer: str,
    latitude: float,
    longitude: float,
    verified: int = 1,
) -> dict[str, Any]:
    lat = float(latitude)
    lng = float(longitude)
    if not (-90.0 <= lat <= 90.0) or not (-180.0 <= lng <= 180.0):
        frappe.throw("Invalid latitude/longitude coordinates.")

    frappe.db.set_value(
        "Customer",
        customer,
        {
            "custom_latitude": lat,
            "custom_longitude": lng,
            "custom_geocode_verified": 1 if int(verified or 0) else 0,
        },
    )
    return {"customer": customer, "latitude": lat, "longitude": lng, "verified": bool(int(verified or 0))}


@frappe.whitelist()
@require_crm_permission("can_view_customers")
def build_route_plan(
    stop_customers: list[str] | str,
    start_address: str = "",
    end_address: str = "",
) -> dict[str, Any]:
    """Build ordered route plan with distance estimates and chunked Google Maps navigation links (View 13)."""
    stops_in = _parse_json(stop_customers, []) or []
    if not stops_in:
        frappe.throw("Select at least one shop stop to build a route.")

    stops: list[dict[str, Any]] = []
    for cust_name in stops_in:
        row = frappe.db.get_value(
            "Customer",
            cust_name,
            ["name", "customer_name", "custom_store_name", "custom_city", "territory", "custom_latitude", "custom_longitude"],
            as_dict=True,
        )
        if not row:
            continue
        lat = row.get("custom_latitude")
        lng = row.get("custom_longitude")
        has_coords = lat is not None and lng is not None and (float(lat) != 0.0 or float(lng) != 0.0)
        query = (
            f"{lat},{lng}"
            if has_coords
            else ", ".join(filter(None, [row.get("custom_store_name") or row.get("customer_name"), row.get("custom_city"), row.get("territory")]))
        )
        stops.append(
            {
                "customer": row["name"],
                "label": row.get("custom_store_name") or row.get("customer_name"),
                "city": row.get("custom_city") or "",
                "latitude": float(lat) if has_coords else None,
                "longitude": float(lng) if has_coords else None,
                "nav_query": query,
            }
        )

    total_km = 0.0
    for i in range(1, len(stops)):
        a, b = stops[i - 1], stops[i]
        if a["latitude"] is not None and b["latitude"] is not None:
            total_km = round(total_km + _haversine_km(a["latitude"], a["longitude"], b["latitude"], b["longitude"]), 2)

    # Chunk into navigation sections (max 8 waypoints per Google Maps URL)
    points: list[str] = []
    if start_address.strip():
        points.append(start_address.strip())
    points.extend(s["nav_query"] for s in stops)
    if end_address.strip():
        points.append(end_address.strip())

    nav_sections: list[dict[str, Any]] = []
    chunk_size = 9
    idx = 0
    sec_num = 1
    while idx < len(points):
        sub = points[idx : idx + chunk_size]
        if len(sub) == 1:
            url = f"https://www.google.com/maps/search/?api=1&query={quote_plus(sub[0])}"
        else:
            origin = quote_plus(sub[0])
            dest = quote_plus(sub[-1])
            waypoints = "|".join(quote_plus(p) for p in sub[1:-1])
            url = f"https://www.google.com/maps/dir/?api=1&origin={origin}&destination={dest}"
            if waypoints:
                url += f"&waypoints={waypoints}"
        nav_sections.append({"section": sec_num, "stops_count": len(sub), "google_maps_url": url})
        if idx + chunk_size >= len(points):
            break
        idx += chunk_size - 1
        sec_num += 1

    return {
        "stops": stops,
        "estimated_straight_line_km": total_km,
        "navigation_sections": nav_sections,
    }


@frappe.whitelist()
@require_crm_permission("can_create_edit_forms")
def record_physical_shop_count(
    customer: str,
    items: list[dict[str, Any]] | str,
    count_date: str | None = None,
    notes: str = "",
) -> dict[str, Any]:
    """Record a separate last physical shop count + date (Rev. 21 p. 27: distinct from delivery history)."""
    parsed_items = _parse_json(items, []) or []
    if not parsed_items:
        frappe.throw("At least one counted item is required.")

    c_date = (count_date or datetime.date.today().isoformat())[:10]
    user = getattr(getattr(frappe, "session", None), "user", None) or "Administrator"

    visit = frappe.new_doc("Customer Visit")
    visit.customer = customer
    visit.sales_person = user
    visit.visit_date = c_date
    visit.notes = f"[Physical Count] {notes}".strip()
    visit.insert(ignore_permissions=True)

    frappe.db.set_value("Customer", customer, "custom_last_physical_count_date", c_date)
    return {
        "customer": customer,
        "visit": visit.name,
        "count_date": c_date,
        "counted_items": len(parsed_items),
    }
