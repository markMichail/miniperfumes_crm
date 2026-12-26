# MiniPerfumes CRM (`miniperfumes_crm`)

Custom Frappe v16 / ERPNext 16 application implementing the **MiniPerfumes.se CRM v2** specification (Master Review Rules Rev. 21 & `DESIGNFÖRSLAG 10`) alongside `lavendria AB`'s existing ERPNext Desk configuration.

## Phase 0 Contents
- **Legacy Baseline Audit** (`docs/legacy_audit/`): Read-only export of existing staging Server Scripts, Client Scripts, Custom DocTypes, Custom Fields, Print Formats, and Property Setters.
- **Core DocTypes**:
  - `MiniPerfumes Settings` (Single DocType — default warehouse, `30,60` trial days, payment terms `30`/`10`, admin/delivery emails, outbound email master switch defaulting to `0`)
  - `CRM User Permission` (13 granular server-enforced permission checkboxes, role template, `assigned_van`, change tracking enabled)
  - `CRM Idempotency Key` (offline replay & retry deduplication store)
- **Non-Breaking Version Gate (`fixtures/custom_field.json`)**: Adds optional `custom_crm_version` (`""` legacy / `"v2"`) to `Sales Order`, `Delivery Note`, and `Test Settlement` without altering existing legacy records.
- **Server-Side Security & Guards**:
  - `miniperfumes_crm.permissions.guard.require_crm_permission` decorator
  - Private `File` permission hook (`miniperfumes_crm.permissions.file_access.has_file_permission`)
  - `miniperfumes_crm.utils.idempotency.run_idempotent` with live permission re-check on replay
  - `miniperfumes_crm.utils.email_guard` dual outbound email kill-switch
- **Vue 3 + Frappe UI Shell** (`frontend/` → served at `/crm`): Swedish `DESIGNFÖRSLAG 10` shell connected to `miniperfumes_crm.api.bootstrap.get_crm_context`.

## Self-Hosted Docker (`frappe_docker`) Build & Staging Install

1. Encode `docker/apps.json`:
   ```bash
   export APPS_JSON_BASE64=$(base64 -w 0 docker/apps.json)
   ```
   *(On macOS use `base64 -i docker/apps.json | tr -d '\n'`.)*

2. Build custom image with `frappe_docker`:
   ```bash
   docker build \
     --build-arg FRAPPE_PATH=https://github.com/frappe/frappe \
     --build-arg FRAPPE_BRANCH=version-16 \
     --build-arg APPS_JSON_BASE64=$APPS_JSON_BASE64 \
     --tag miniperfumes-erpnext:v16-crm \
     --file images/custom/Containerfile .
   ```

3. Build the Vue 3 frontend bundle (if not built in the Containerfile):
   ```bash
   cd apps/miniperfumes_crm/frontend && npm ci && npm run build
   ```

4. Install on the **staging** site only (verify `enable_outgoing = 0` on `Email Account` `Noreply` first!):
   ```bash
   bench --site <staging-site> install-app miniperfumes_crm
   bench --site <staging-site> migrate
   bench --site <staging-site> clear-cache
   ```

## Running Tests

### Standalone unit tests (no bench required)
```bash
python3 -m unittest discover -s tests -v
```

### Inside Frappe bench (staging/dev)
```bash
bench --site <staging-site> run-tests --app miniperfumes_crm
```
