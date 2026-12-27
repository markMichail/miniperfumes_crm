<script setup>
import { computed, onMounted, reactive, ref } from "vue";
import PageHeader from "../components/PageHeader.vue";
import StatusPill from "../components/StatusPill.vue";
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
    notice.value = "Inställningar sparade ✓";
  } catch (err) {
    errorMsg.value = err?.message || "Kunde inte spara inställningar.";
  } finally {
    saving.value = false;
  }
}

onMounted(syncFromContext);
</script>

<template>
  <div class="space-y-6 max-w-4xl">
    <PageHeader
      eyebrow="Administration"
      title="Inställningar"
      subtitle="Standardlager, godkända testperioder, betalningsvillkor och interna e-postmottagare."
    />

    <div v-if="notice" class="bg-[#f2f6dc] border border-[#dce4a8] text-[#3f4a14] text-[13px] px-4 py-3 rounded-xl">{{ notice }}</div>
    <div v-if="errorMsg" class="bg-red-50 border border-red-200 text-red-700 text-[13px] px-4 py-3 rounded-xl">{{ errorMsg }}</div>

    <div class="mp-card p-6 space-y-6">
      <div class="flex flex-wrap items-center justify-between gap-3 pb-5 border-b border-[#f0f0eb]">
        <div>
          <div class="font-semibold text-[15px] text-[#111827]">E-postskydd (Kill-Switch)</div>
          <div class="text-[12.5px] text-[#7c7f74] mt-0.5">Kräver både site_config och inställning innan V2-utskick kan gå iväg.</div>
        </div>
        <StatusPill :tone="crmState.context?.settings?.outbound_email_enabled ? 'amber' : 'sage'">
          {{ crmState.context?.settings?.outbound_email_enabled ? "Utskick aktiverat" : "Avstängt (säkert läge)" }}
        </StatusPill>
      </div>

      <div class="grid grid-cols-1 sm:grid-cols-2 gap-4">
        <div>
          <label class="mp-label">Standardlager för nya formulär</label>
          <select v-model="form.default_warehouse" class="mp-input">
            <option v-for="loc in locations" :key="loc.name" :value="loc.name">{{ loc.name }}</option>
          </select>
        </div>
        <div>
          <label class="mp-label">Tillåtna testperioder (dagar, godkänt: 30,60)</label>
          <input v-model="form.allowed_trial_days" class="mp-input" />
        </div>
        <div>
          <label class="mp-label">Betalningsvillkor försäljningsorder (dagar netto)</label>
          <input v-model.number="form.default_sales_payment_days" type="number" min="1" class="mp-input" />
        </div>
        <div>
          <label class="mp-label">Betalningsvillkor testavstämning (dagar netto)</label>
          <input v-model.number="form.default_settlement_payment_days" type="number" min="1" class="mp-input" />
        </div>
        <div>
          <label class="mp-label">Admin e-post (fakturaunderlag)</label>
          <input v-model="form.admin_email" type="email" class="mp-input" />
        </div>
        <div>
          <label class="mp-label">Leveransansvarig e-post</label>
          <input v-model="form.delivery_manager_email" type="email" class="mp-input" />
        </div>
      </div>

      <div class="flex justify-end pt-2">
        <button type="button" :disabled="saving" class="mp-btn-primary" @click="save">
          {{ saving ? "Sparar…" : "Spara inställningar" }}
        </button>
      </div>
    </div>

    <div class="mp-footer-strip">
      <span>MiniPerfumes.se · Inställningar</span>
      <span>Ändringar gäller framtida formulär</span>
    </div>
  </div>
</template>
