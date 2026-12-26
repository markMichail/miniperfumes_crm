# Legacy ERPNext Baseline Audit (`erpnext-staging` / `lavendria AB`)

Read-only snapshot exported during Phase 0 before introducing `miniperfumes_crm`.

## Environment Summary
- **Frappe**: `16.27.0`
- **ERPNext**: `16.28.0`
- **Company**: `lavendria AB` (`SEK`, Sweden)
- **Staging Outbound Email**: `Noreply` (`noreply@miniperfumes.se`) — `enable_outgoing = 0`, `default_outgoing = 0`

## Exported Counts
- **Custom DocTypes**: 14 (`custom_doctypes.json`)
- **Server Scripts**: 34 (31 enabled) (`server_scripts.json`)
- **Client Scripts**: 13 (12 enabled) (`client_scripts.json`)
- **Custom Fields**: 100 (`custom_fields.json`)
- **Print Formats (non-standard)**: 6 (`print_formats.json`)
- **Property Setters**: 300 (`property_setters.json`)

## Non-Breaking Coexistence Gate (`custom_crm_version`)
All existing records leave `custom_crm_version` blank (`""`) so legacy Desk flows continue untouched.
During Phase 3+ cutover, conflicting legacy Server Scripts on `Sales Order`, `Delivery Note`, and `Test Settlement`
will be gated at the top of each script with:
```python
if doc.get("custom_crm_version") == "v2":
    return
```

### Server Scripts Inventory
| Name | Type | DocType | Event / API | Enabled |
| :--- | :--- | :--- | :--- | :---: |
| `Auto Create Sales Partner On User Save` | DocType Event | User | After Save | Yes |
| `confirm_delivery_note` | API | - | confirm_delivery_note | Yes |
| `Container Template Calculation` | DocType Event | Container Template | Before Validate | Yes |
| `Customer Business Rules` | DocType Event | Customer | Before Validate | Yes |
| `Customer City Sync Handler` | DocType Event | Customer | After Save | Yes |
| `Customer Stock Balance on Delivery Note` | DocType Event | Delivery Note | After Submit | Yes |
| `Customer Stock Balance on Delivery Note Cancel` | DocType Event | Delivery Note | After Cancel | Yes |
| `Customer Stock Balance on Sales Order Return` | DocType Event | Sales Order | After Submit | Yes |
| `Customer Upgrade Request Handler` | DocType Event | Customer Upgrade Request | Before Validate | Yes |
| `Customer Visit Permission Query` | Permission Query | Customer Visit | Before Insert | Yes |
| `Customer Visit Reminder Scheduler` | Scheduler Event | - | Before Insert | Yes |
| `Delivery Note Auto Submit on Insert` | DocType Event | Delivery Note | After Insert | No |
| `Delivery Note Ignore Expense Account Handler` | DocType Event | Delivery Note | Before Save | Yes |
| `Delivery Note Submit Email Handler` | DocType Event | Delivery Note | After Submit | Yes |
| `Get Order Presets API` | API | - | get_order_presets | Yes |
| `Get Sales Users API` | API | - | get_sales_users | Yes |
| `Main Warehouse Low Stock Email Alert` | DocType Event | Stock Ledger Entry | After Insert | Yes |
| `Perfume Sales Order Business Rules` | DocType Event | Sales Order | Before Validate | Yes |
| `Perfume Sales Order Submit Gate` | DocType Event | Sales Order | Before Submit | Yes |
| `Sales Invoice Submit Admin Email` | DocType Event | Sales Invoice | After Submit | Yes |
| `Sales Order Auto Create Delivery Note on Submit` | DocType Event | Sales Order | After Submit | Yes |
| `Sales Order Auto Receive Van Return on Submit` | DocType Event | Sales Order | After Submit | Yes |
| `Sales Order Auto Submit for Sellers` | DocType Event | Sales Order | After Save | Yes |
| `Sales Order Dynamic Naming Series` | DocType Event | Sales Order | Before Insert | Yes |
| `Sales Order Submit Email Handler` | DocType Event | Sales Order | After Submit | Yes |
| `Sales Order Totals Calculator` | DocType Event | Sales Order | Before Validate | No |
| `Sync City From Address to Customer` | DocType Event | Address | After Save | Yes |
| `Test Settlement API` | API | - | test_settlement_api | Yes |
| `Test Settlement Business Rules` | DocType Event | Test Settlement | Before Validate | Yes |
| `Test Settlement On Cancel` | DocType Event | Test Settlement | After Cancel | Yes |
| `Test Settlement On Submit` | DocType Event | Test Settlement | After Submit | Yes |
| `Update item price rate` | DocType Event | Item | After Save | No |
| `Van Stock Fulfillment Check` | DocType Event | Sales Order | Before Submit | Yes |
| `Warehouse Business Rules` | DocType Event | Warehouse | Before Validate | Yes |
