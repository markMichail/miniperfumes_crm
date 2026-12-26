<script setup>
import { computed, onMounted, reactive, ref } from "vue";
import { Badge } from "frappe-ui";
import { callCrmApi } from "../lib/api";
import { crmState, refreshCrmContext } from "../lib/context";

const saving = ref(false);
const notice = ref("");
const errorMsg = ref("");

const form = reactive({
  default_warehouse: "Main warehouse - LV",
  allowed_trial_days: "30,60",
  default_sales_payment_days: 30,
  default_settlement_payment_days: 10,
  admin_email: "",
  delivery_manager_email: "",
});

const locations = computed(() =>
  crmState.locations.length ? crmState.locations : [{ name: "Main warehouse - LV" }]
);

function syncFromContext() {
  const s = crmState.context?.settings;
  if (!s) return;
  form.default_warehouse = s.default_warehouse || "Main warehouse - LV";
  form.allowed_trial_days = (s.allowed_trial_days || [30, 60]).join(",");
  form.default_sales_payment_days = s.default_sales_payment_days ?? 30;
  form.default_settlement_payment_days = s.default_settlement_payment_days ?? 10;
  form.admin_email = s.admin_email || "";
  form.delivery_manager_email = s.delivery_manager_email || "";
}

async function save() {
  saving.value = true;
  notice.value = "";
  errorMsg.value = "";
  try {
    await callCrmApi("miniperfumes_crm.api.bootstrap.save_settings", { ...form });
    await refreshCrmContext();
    syncFromContext();
    notice.value = "Inställningar sparade.";
  } catch (err) {
    errorMsg.value = err?.message || "Kunde inte spara inställningar.";
  } finally {
    saving.value = false;
  }
}

onMounted(syncFromContext);
</script>

<template>
  <div class="space-y-4 max-w-3xl">
    <div>
      <div class="text-xs font-semibold uppercase tracking-wider text-[#6b6e65]">Administration</div>
      <h1 class="text-2xl font-bold tracking-tight">Inställningar.</h1>
    </div>

    <div v-if="notice" class="bg-[#f3f6df] border border-[#dce4a8] text-xs px-3 py-2 rounded-lg">{{ notice }}</div>
    <div v-if="errorMsg" class="bg-red-50 border border-red-200 text-red-700 text-xs px-3 py-2 rounded-lg">{{ errorMsg }}</div>

    <div class="bg-white border border-[#e5e6df] rounded-xl p-5 space-y-4 text-sm">
      <div class="flex items-center justify-between pb-3 border-b border-[#efefe9]">
        <div>
          <div class="font-semibold">E-postskydd (Kill-Switch)</div>
          <div class="text-xs text-[#6b6e65]">Kräver både site_config och inställning innan V2-utskick kan gå iväg.</div>
        </div>
        <Badge :theme="crmState.context?.settings?.outbound_email_enabled ? 'orange' : 'green'" variant="subtle">
          {{ crmState.context?.settings?.outbound_email_enabled ? "Utskick aktiverat" : "Avstängt (säkert)" }}
        </Badge>
      </div>

      <div class="grid grid-cols-1 sm:grid-cols-2 gap-4">
        <label class="block">
          <span class="text-xs text-[#6b6e65]">Standardlager för nya formulär</span>
          <select v-model="form.default_warehouse" class="mt-1 w-full rounded-lg border border-[#e5e6df] px-3 py-1.5">
            <option v-for="loc in locations" :key="loc.name" :value="loc.name">{{ loc.name }}</option>
          </select>
        </label>
        <label class="block">
          <span class="text-xs text-[#6b6e65]">Tillåtna testperioder (dagar, godkänt: 30,60)</span>
          <input v-model="form.allowed_trial_days" class="mt-1 w-full rounded-lg border border-[#e5e6df] px-3 py-1.5" />
        </label>
        <label class="block">
          <span class="text-xs text-[#6b6e65]">Betalningsvillkor försäljningsorder (dagar netto)</span>
          <input v-model.number="form.default_sales_payment_days" type="number" min="1" class="mt-1 w-full rounded-lg border border-[#e5e6df] px-3 py-1.5" />
        </label>
        <label class="block">
          <span class="text-xs text-[#6b6e65]">Betalningsvillkor testavstämning (dagar netto)</span>
          <input v-model.number="form.default_settlement_payment_days" type="number" min="1" class="mt-1 w-full rounded-lg border border-[#e5e6df] px-3 py-1.5" />
        </label>
        <label class="block">
          <span class="text-xs text-[#6b6e65]">Admin e-post (fakturaunderlag)</span>
          <input v-model="form.admin_email" type="email" class="mt-1 w-full rounded-lg border border-[#e5e6df] px-3 py-1.5" />
        </label>
        <label class="block">
          <span class="text-xs text-[#6b6e65]">Leveransansvarig e-post</span>
          <input v-model="form.delivery_manager_email" type="email" class="mt-1 w-full rounded-lg border border-[#e5e6df] px-3 py-1.5" />
        </label>
      </div>

      <div class="flex justify-end pt-2">
        <button
          type="button"
          :disabled="saving"
          class="px-4 py-2 rounded-lg bg-[#1c1e1a] text-white text-sm font-medium disabled:opacity-40"
          @click="save"
        >
          {{ saving ? "Sparar…" : "Spara inställningar" }}
        </button>
      </div>
    </div>
  </div>
</template>
