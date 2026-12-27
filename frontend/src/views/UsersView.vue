<script setup>
import { computed, onMounted, reactive, ref } from "vue";
import PageHeader from "../components/PageHeader.vue";
import StatusPill from "../components/StatusPill.vue";
import { callCrmApi, makeIdempotencyKey } from "../lib/api";
import { crmState } from "../lib/context";

const PERM_LABELS = [
  { key: "can_view_customers", label: "Visa kunder" },
  { key: "can_edit_customers", label: "Redigera kunder" },
  { key: "can_create_edit_forms", label: "Skapa och redigera formulär" },
  { key: "can_view_stock", label: "Visa lager" },
  { key: "can_record_stock_movements", label: "Registrera lagerrörelser" },
  { key: "can_manage_deliveries", label: "Hantera leveranser" },
  { key: "can_edit_products_prices_presets", label: "Redigera produkter, priser och paket" },
  { key: "can_view_team_reports", label: "Visa hela teamets rapporter" },
  { key: "can_export_excel", label: "Exportera Excel" },
  { key: "can_record_invoices_payments", label: "Registrera fakturor och betalningar" },
  { key: "can_edit_documents_emails", label: "Redigera dokument och e-post" },
  { key: "can_manage_settings", label: "Hantera inställningar" },
  { key: "can_manage_users", label: "Hantera användare" },
];

const TEMPLATE_DEFAULTS = {
  Administrator: Object.fromEntries(PERM_LABELS.map((p) => [p.key, true])),
  Salesperson: {
    can_view_customers: true,
    can_edit_customers: true,
    can_create_edit_forms: true,
    can_view_stock: true,
  },
  Warehouse: {
    can_view_customers: true,
    can_view_stock: true,
    can_record_stock_movements: true,
    can_manage_deliveries: true,
  },
};

const systemUsers = ref([]);
const permRecords = ref([]);
const selectedUser = ref("");
const saving = ref(false);
const notice = ref("");
const errorMsg = ref("");

const form = reactive({
  role_template: "Salesperson",
  assigned_van: "",
  is_active: true,
  permissions: Object.fromEntries(PERM_LABELS.map((p) => [p.key, false])),
});

const locations = computed(() => crmState.locations || []);

async function loadUsers() {
  try {
    const [users, perms] = await Promise.all([
      callCrmApi("miniperfumes_crm.api.bootstrap.list_system_users", {}, { httpMethod: "GET" }),
      callCrmApi("miniperfumes_crm.api.bootstrap.list_user_permissions", {}, { httpMethod: "GET" }),
    ]);
    systemUsers.value = users || [];
    permRecords.value = perms || [];
    if (!selectedUser.value && systemUsers.value.length) {
      selectUser(systemUsers.value[0].name);
    }
  } catch (err) {
    errorMsg.value = err?.message || "Kunde inte hämta användare.";
  }
}

function selectUser(email) {
  selectedUser.value = email;
  notice.value = "";
  errorMsg.value = "";
  const rec = permRecords.value.find((p) => p.user === email);
  if (rec) {
    form.role_template = rec.role_template || "Salesperson";
    form.assigned_van = rec.assigned_van || "";
    form.is_active = Boolean(Number(rec.is_active));
    for (const item of PERM_LABELS) {
      form.permissions[item.key] = Boolean(Number(rec[item.key] || 0));
    }
  } else {
    form.role_template = "Salesperson";
    form.assigned_van = "";
    form.is_active = true;
    applyTemplate("Salesperson");
  }
}

function applyTemplate(tpl) {
  form.role_template = tpl;
  const defs = TEMPLATE_DEFAULTS[tpl] || {};
  for (const item of PERM_LABELS) {
    form.permissions[item.key] = Boolean(defs[item.key]);
  }
}

async function savePermissions() {
  if (!selectedUser.value) return;
  saving.value = true;
  errorMsg.value = "";
  notice.value = "";
  try {
    const numericPerms = Object.fromEntries(
      PERM_LABELS.map((p) => [p.key, form.permissions[p.key] ? 1 : 0])
    );
    await callCrmApi("miniperfumes_crm.api.bootstrap.save_user_permission", {
      user: selectedUser.value,
      role_template: form.role_template,
      assigned_van: form.assigned_van || null,
      is_active: form.is_active ? 1 : 0,
      permissions: numericPerms,
      idempotency_key: makeIdempotencyKey("uperm"),
    });
    notice.value = `Behörigheter uppdaterade för ${selectedUser.value} (kontrolleras på servern).`;
    await loadUsers();
  } catch (err) {
    errorMsg.value = err?.message || "Kunde inte spara behörigheter.";
  } finally {
    saving.value = false;
  }
}

onMounted(loadUsers);
</script>

<template>
  <div class="space-y-6">
    <PageHeader
      eyebrow="Administration"
      title="Användare & behörigheter"
      subtitle="13 granulära serverkontrollerade rättigheter och tilldelad säljbil per användare."
    />

    <div v-if="notice" class="bg-[#f2f6dc] border border-[#dce4a8] text-[#3f4a14] text-[13px] px-4 py-3 rounded-xl">{{ notice }}</div>
    <div v-if="errorMsg" class="bg-red-50 border border-red-200 text-red-700 text-[13px] px-4 py-3 rounded-xl">{{ errorMsg }}</div>

    <div class="grid grid-cols-1 lg:grid-cols-12 gap-6 items-start">
      <div class="lg:col-span-4 mp-card p-4 divide-y divide-[#f2f2ec]">
        <button
          v-for="u in systemUsers"
          :key="u.name"
          type="button"
          @click="selectUser(u.name)"
          :class="[
            'w-full text-left py-3 px-3 rounded-xl my-1 transition-colors',
            selectedUser === u.name ? 'bg-[#f1f6d6]' : 'hover:bg-[#f7f7f4]',
          ]"
        >
          <div class="font-semibold text-[14px] text-[#111827]">{{ u.full_name || u.name }}</div>
          <div class="text-[12px] text-[#7c7f74]">{{ u.email || u.name }}</div>
        </button>
      </div>

      <div class="lg:col-span-8 mp-card p-6 space-y-5">
        <div class="flex flex-wrap items-center justify-between gap-2 pb-4 border-b border-[#f0f0eb]">
          <div>
            <h2 class="font-semibold text-[16px] text-[#111827]">{{ selectedUser || "Välj användare" }}</h2>
            <p class="text-[12.5px] text-[#7c7f74]">Alla 13 kryssrutor upprätthålls på servern, för privata filer och vid offline-synk.</p>
          </div>
          <StatusPill :tone="form.is_active ? 'sage' : 'neutral'">
            {{ form.is_active ? "Aktiv i CRM" : "Inaktiverad" }}
          </StatusPill>
        </div>

        <div class="grid grid-cols-1 sm:grid-cols-3 gap-4">
          <div>
            <label class="mp-label">Rollmall</label>
            <select :value="form.role_template" class="mp-input" @change="applyTemplate($event.target.value)">
              <option value="Administrator">Administratör</option>
              <option value="Salesperson">Säljare</option>
              <option value="Warehouse">Lager</option>
            </select>
          </div>
          <div>
            <label class="mp-label">Tilldelad bil (Din bil)</label>
            <select v-model="form.assigned_van" class="mp-input">
              <option value="">Ingen tilldelad</option>
              <option v-for="loc in locations" :key="loc.name" :value="loc.name">{{ loc.name }}</option>
            </select>
          </div>
          <label class="flex items-end pb-3 gap-2.5 text-[13.5px] font-medium cursor-pointer">
            <input v-model="form.is_active" type="checkbox" class="w-4 h-4 rounded accent-[#111827]" />
            <span>Aktiv CRM-åtkomst</span>
          </label>
        </div>

        <div class="grid grid-cols-1 sm:grid-cols-2 gap-2.5 pt-2 border-t border-[#f0f0eb]">
          <label
            v-for="p in PERM_LABELS"
            :key="p.key"
            class="flex items-center gap-3 p-3 rounded-xl border border-[#ecece6] hover:bg-[#fafaf8] cursor-pointer text-[13.5px]"
          >
            <input v-model="form.permissions[p.key]" type="checkbox" class="w-4 h-4 rounded accent-[#111827]" />
            <span>{{ p.label }}</span>
          </label>
        </div>

        <div class="flex justify-end pt-2">
          <button type="button" :disabled="saving || !selectedUser" class="mp-btn-primary" @click="savePermissions">
            {{ saving ? "Sparar…" : "Uppdatera behörigheter" }}
          </button>
        </div>
      </div>
    </div>

    <div class="mp-footer-strip">
      <span>MiniPerfumes.se · Användare</span>
      <span>Ändringshistorik loggas automatiskt per användare</span>
    </div>
  </div>
</template>
