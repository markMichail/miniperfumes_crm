import { reactive } from "vue";
import { callCrmApi } from "./api";

export const crmState = reactive({
  loading: true,
  error: null,
  context: null,
  locations: [],
  ordersToDeliverCount: 0,
  online: typeof navigator !== "undefined" ? navigator.onLine : true,
  globalSearch: "",
});

if (typeof window !== "undefined") {
  window.addEventListener("online", () => {
    crmState.online = true;
  });
  window.addEventListener("offline", () => {
    crmState.online = false;
  });
}

export async function refreshCrmContext() {
  crmState.loading = true;
  crmState.error = null;
  try {
    const ctx = await callCrmApi("miniperfumes_crm.api.bootstrap.get_crm_context", {}, { httpMethod: "GET" });
    crmState.context = ctx;
    if (ctx?.permissions?.can_view_stock || ctx?.permissions?.can_manage_settings || ctx?.permissions?.can_manage_users) {
      try {
        crmState.locations = await callCrmApi(
          "miniperfumes_crm.api.stock.list_physical_locations",
          {},
          { httpMethod: "GET" }
        );
      } catch {
        crmState.locations = [{ name: "Main warehouse - LV", warehouse_name: "Main warehouse" }];
      }
    }
    try {
      const dash = await callCrmApi("miniperfumes_crm.api.bootstrap.get_home_dashboard", {}, { httpMethod: "GET" });
      crmState.ordersToDeliverCount = Number(dash?.kpis?.orders_to_deliver || 0);
    } catch {
      crmState.ordersToDeliverCount = 0;
    }
  } catch (err) {
    crmState.error = err?.message || "Kunde inte ladda CRM-kontext.";
  } finally {
    crmState.loading = false;
  }
}

export function hasPerm(key) {
  if (!key) return true;
  return Boolean(crmState.context?.permissions?.[key]);
}
