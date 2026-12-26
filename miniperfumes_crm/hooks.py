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

# Strictly scoped fixtures so bench migrate never touches legacy Custom Fields
fixtures = [
    {
        "dt": "Custom Field",
        "filters": [
            [
                "name",
                "in",
                [
                    "Sales Order-custom_crm_version",
                    "Delivery Note-custom_crm_version",
                    "Test Settlement-custom_crm_version",
                ],
            ]
        ],
    }
]
