from __future__ import annotations

app_name = "miniperfumes_crm"
app_title = "MiniPerfumes CRM"
app_publisher = "Lavendria AB / MiniPerfumes.se"
app_description = "MiniPerfumes.se CRM v2 — Field CRM, inventory, and template studio on ERPNext 16"
app_email = "noreply@miniperfumes.se"
app_license = "MIT"
required_apps = ["frappe", "erpnext"]

# Route all /crm/* SPA subpaths to miniperfumes_crm/www/crm.html
website_route_rules = [
    {"from_route": "/crm/<path:app_path>", "to_route": "crm"},
]

# Server-side private file access control (Rev. 21 p. 66)
has_permission = {
    "File": "miniperfumes_crm.permissions.file_access.has_file_permission",
}

# Additive document validation hooks (preserving legacy Desk behavior)
doc_events = {
    "Item": {
        "validate": "miniperfumes_crm.utils.product_rules.validate_item_master_rules",
    },
    "Container Template": {
        "validate": "miniperfumes_crm.utils.stand_rules.validate_container_template_split",
    },
    "Order Preset": {
        "on_update": "miniperfumes_crm.utils.preset_versioning.ensure_preset_version_on_update",
    },
}

# Strictly scoped fixtures so bench migrate never touches legacy Custom Fields
CUSTOM_FIELD_NAMES = [
    # Phase 0 — Non-breaking version gate
    "Sales Order-custom_crm_version",
    "Delivery Note-custom_crm_version",
    "Test Settlement-custom_crm_version",
    # Phase 1 — Customer (Shop) additive fields
    "Customer-custom_company",
    "Customer-custom_use_company_contact",
    "Customer-custom_crm_status",
    "Customer-custom_last_physical_count_date",
    "Customer-custom_latitude",
    "Customer-custom_longitude",
    "Customer-custom_geocode_verified",
    "Customer-custom_opening_hours",
    "Customer-custom_best_visit_time",
    "Customer-custom_contact_availability",
    "Customer-custom_parking_entrance",
    "Customer-custom_next_action_note",
    "Customer-custom_next_action_owner",
    "Customer-custom_next_followup_date",
    "Customer-custom_shop_photos",
    # Phase 1 — Item additive fields
    "Item-custom_range",
    "Item-custom_box_qty",
    # Phase 1 — Container Template additive fields
    "Container Template-custom_saleable_qty",
    "Container Template-custom_tester_qty",
    "Container Template-custom_stand_value_sek",
    "Container Template-custom_stand_value_dkk",
    # Phase 1 — Order Preset & Item additive fields
    "Order Preset-custom_pricing_mode",
    "Order Preset-custom_current_version",
    "Order Preset-custom_current_barcode",
    "Order Preset-custom_visible_forms",
    "Order Preset Item-custom_slot_qty",
    "Order Preset Item-custom_tester_qty",
]

fixtures = [
    {
        "dt": "Custom Field",
        "filters": [["name", "in", CUSTOM_FIELD_NAMES]],
    }
]
