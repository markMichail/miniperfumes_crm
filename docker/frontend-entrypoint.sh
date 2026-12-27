#!/bin/sh
set -e

APP_PUBLIC="/home/frappe/frappe-bench/apps/miniperfumes_crm/miniperfumes_crm/public"
ASSETS_DIR="/home/frappe/frappe-bench/sites/assets"
TARGET_LINK="${ASSETS_DIR}/miniperfumes_crm"

if [ -d "$APP_PUBLIC" ]; then
  mkdir -p "$ASSETS_DIR"
  ln -sfn "$APP_PUBLIC" "$TARGET_LINK"
  echo "[miniperfumes_crm] Linked ${TARGET_LINK} -> ${APP_PUBLIC}"
  ls -la "${TARGET_LINK}/frontend/assets/" || true
fi

exec "__ORIG_ENTRYPOINT__" "$@"
