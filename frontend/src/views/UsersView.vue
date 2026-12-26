<script setup>
import { computed, onMounted, reactive, ref } from "vue";
import { Badge, Button } from "frappe-ui";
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
  <div class="space-y-4">
    <div>
      <div class="text-xs font-semibold uppercase tracking-wider text-[#6b6e65]">Administration</div>
      <h1 class="text-2xl font-bold tracking-tight">Användare &amp; behörigheter.</h1>
    </div>

    <div v-if="notice" class="bg-[#f3f6df] border border-[#dce4a8] text-xs px-3 py-2 rounded-lg">{{ notice }}</div>
    <div v-if="errorMsg" class="bg-red-50 border border-red-200 text-red-700 text-xs px-3 py-2 rounded-lg">{{ errorMsg }}</div>

    <div class="grid grid-cols-1 lg:grid-cols-12 gap-4 items-start">
      <!-- User List -->
      <div class="lg:col-span-4 bg-white border border-[#e5e6df] rounded-xl p-4 divide-y divide-[#efefe9]">
        <button
          v-for="u in systemUsers"
          :key="u.name"
          type="button"
          @click="selectUser(u.name)"
          :class="[
            'w-full text-left py-2.5 px-2.5 rounded-lg my-0.5 transition-colors',
            selectedUser === u.name ? 'bg-[#f3f6df]' : 'hover:bg-[#f8f8f5]',
          ]"
        >
          <div class="font-medium text-sm">{{ u.full_name || u.name }}</div>
          <div class="text-xs text-[#6b6e65]">{{ u.email || u.name }}</div>
        </button>
      </div>

      <!-- 13 Checkboxes Editor -->
      <div class="lg:col-span-8 bg-white border border-[#e5e6df] rounded-xl p-5 space-y-4">
        <div class="flex flex-wrap items-center justify-between gap-2">
          <div>
            <h2 class="font-semibold text-base">{{ selectedUser || "Välj användare" }}</h2>
            <p class="text-xs text-[#6b6e65]">Alla 13 kryssrutor upprätthålls på servern, för privata filer och vid offline-synk.</p>
          </div>
          <Badge :theme="form.is_active ? 'green' : 'gray'" variant="subtle">
            {{ form.is_active ? "Aktiv i CRM" : "Inaktiverad" }}
          </Badge>
        </div>

        <div class="grid grid-cols-1 sm:grid-cols-3 gap-3 text-sm">
          <label class="block">
            <span class="text-xs text-[#6b6e65]">Rollmall</span>
            <select
              :value="form.role_template"
              class="mt-1 w-full rounded-lg border border-[#e5e6df] px-3 py-1.5"
              @change="applyTemplate($event.target.value)"
            >
              <option value="Administrator">Administratör</option>
              <option value="Salesperson">Säljare</option>
              <option value="Warehouse">Lager</option>
            </select>
          </label>
          <label class="block">
            <span class="text-xs text-[#6b6e65]">Tilldelad bil (Din bil)</span>
            <select v-model="form.assigned_van" class="mt-1 w-full rounded-lg border border-[#e5e6df] px-3 py-1.5">
              <option value="">Ingen tilldelad</option>
              <option v-for="loc in locations" :key="loc.name" :value="loc.name">{{ loc.name }}</option>
            </select>
          </label>
          <label class="flex items-end pb-2 gap-2 text-xs font-medium cursor-pointer">
            <input v-model="form.is_active" type="checkbox" />
            <span>Aktiv CRM-åtkomst</span>
          </label>
        </div>

        <div class="grid grid-cols-1 sm:grid-cols-2 gap-2 pt-2 border-t border-[#efefe9]">
          <label
            v-for="p in PERM_LABELS"
            :key="p.key"
            class="flex items-center gap-2.5 p-2.5 rounded-lg border border-[#efefe9] hover:bg-[#f8f8f5] cursor-pointer text-sm"
          >
            <input v-model="form.permissions[p.key]" type="checkbox" />
            <span>{{ p.label }}</span>
          </label>
        </div>

        <div class="flex justify-end pt-2">
          <button
            type="button"
            :disabled="saving || !selectedUser"
            class="px-4 py-2 rounded-lg bg-[#1c1e1a] text-white text-sm font-medium disabled:opacity-40"
            @click="savePermissions"
          >
            {{ saving ? "Sparar…" : "Uppdatera behörigheter" }}
          </button>
        </div>
      </div>
    </div>
  </div>
</template>
