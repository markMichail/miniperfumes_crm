# Stage 1: Build Vue 3 + Frappe UI (/crm) SPA bundle
FROM node:22-alpine AS frontend-builder

WORKDIR /app/frontend
COPY frontend/package.json frontend/package-lock.json ./
RUN npm ci --no-audit --no-fund
COPY frontend/ ./
RUN mkdir -p /app/miniperfumes_crm/public/frontend && npm run build

# Stage 2: Layer miniperfumes_crm onto official ERPNext v16.28.0
FROM frappe/erpnext:v16.28.0

USER frappe
WORKDIR /home/frappe/frappe-bench

COPY --chown=frappe:frappe . /home/frappe/frappe-bench/apps/miniperfumes_crm
COPY --from=frontend-builder --chown=frappe:frappe \
    /app/miniperfumes_crm/public/frontend \
    /home/frappe/frappe-bench/apps/miniperfumes_crm/miniperfumes_crm/public/frontend

RUN /home/frappe/frappe-bench/env/bin/pip install --no-cache-dir -e \
    /home/frappe/frappe-bench/apps/miniperfumes_crm

# Auto-link miniperfumes_crm frontend assets on every container start (after sites volume mounts)
USER root
COPY docker/frontend-entrypoint.sh /tmp/frontend-entrypoint.sh
RUN ORIG="$(command -v nginx-entrypoint.sh)" \
    && mv "$ORIG" "${ORIG}.orig" \
    && sed "s|__ORIG_ENTRYPOINT__|${ORIG}.orig|g" /tmp/frontend-entrypoint.sh > "$ORIG" \
    && chmod +x "$ORIG" \
    && rm -f /tmp/frontend-entrypoint.sh
USER frappe
