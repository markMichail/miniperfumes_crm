<script setup>
import { computed, onMounted, ref } from "vue";
import { Badge, Button } from "frappe-ui";
import { callCrmApi } from "./lib/api";

const loading = ref(true);
const error = ref(null);
const context = ref(null);
const activeNav = ref("home");

const workspaceNav = [
  { id: "home", label: "Hem", perm: null },
  { id: "sales", label: "Försäljning", perm: "can_create_edit_forms" },
  { id: "customers", label: "Kunder", perm: "can_view_customers" },
  { id: "map", label: "Karta & besök", perm: "can_view_customers" },
  { id: "stock", label: "Lager", perm: "can_view_stock" },
  { id: "deliveries", label: "Att leverera", perm: "can_manage_deliveries" },
  { id: "products", label: "Produkter & priser", perm: "can_edit_products_prices_presets" },
  { id: "reports", label: "Rapporter", perm: "can_view_team_reports" },
  { id: "templates", label: "Dokument & utskick", perm: "can_edit_documents_emails" },
  { id: "email_history", label: "Utskickshistorik", perm: "can_edit_documents_emails" },
];

const adminNav = [
  { id: "users", label: "Användare", perm: "can_manage_users" },
  { id: "settings", label: "Inställningar", perm: "can_manage_settings" },
];

const perms = computed(() => context.value?.permissions || {});
const visibleWorkspaceNav = computed(() =>
  workspaceNav.filter((item) => !item.perm || perms.value[item.perm])
);
const visibleAdminNav = computed(() =>
  adminNav.filter((item) => !item.perm || perms.value[item.perm])
);

async function loadContext() {
  loading.value = true;
  error.value = null;
  try {
    context.value = await callCrmApi(
      "miniperfumes_crm.api.bootstrap.get_crm_context",
      {},
      { httpMethod: "GET" }
    );
  } catch (err) {
    error.value = err?.message || "Kunde inte läsa CRM-kontext.";
  } finally {
    loading.value = false;
  }
}

onMounted(loadContext);
</script>

<template>
  <div class="min-h-screen flex bg-[#f5f5f2] text-[#1c1e1a]">
    <!-- Persistent Swedish Sidebar (DESIGNFÖRSLAG 10) -->
    <aside class="w-60 shrink-0 bg-white border-r border-[#e5e6df] flex flex-col justify-between p-4">
      <div>
        <div class="flex items-center gap-2.5 px-2 pb-5 border-b border-[#e5e6df]">
          <div class="w-8 h-8 rounded-full bg-[#b5c935] text-[#1c1e1a] font-bold flex items-center justify-center text-sm">
            m.
          </div>
          <div>
            <div class="text-sm font-semibold leading-tight">MiniPerfumes.se</div>
            <div class="text-[10px] tracking-wider uppercase text-[#6b6e65]">Team &amp; Butik</div>
          </div>
        </div>

        <div class="mt-5">
          <div class="px-2 mb-2 text-[10px] font-semibold tracking-wider uppercase text-[#6b6e65]">
            Arbetsplats
          </div>
          <nav class="space-y-0.5">
            <button
              v-for="item in visibleWorkspaceNav"
              :key="item.id"
              type="button"
              @click="activeNav = item.id"
              :class="[
                'w-full text-left px-3 py-2 rounded-lg text-sm transition-colors',
                activeNav === item.id
                  ? 'bg-[#f3f6df] text-[#1c1e1a] font-semibold'
                  : 'text-[#4a4d45] hover:bg-[#f5f5f2]',
              ]"
            >
              {{ item.label }}
            </button>
          </nav>
        </div>

        <div v-if="visibleAdminNav.length" class="mt-6">
          <div class="px-2 mb-2 text-[10px] font-semibold tracking-wider uppercase text-[#6b6e65]">
            Administration
          </div>
          <nav class="space-y-0.5">
            <button
              v-for="item in visibleAdminNav"
              :key="item.id"
              type="button"
              @click="activeNav = item.id"
              :class="[
                'w-full text-left px-3 py-2 rounded-lg text-sm transition-colors',
                activeNav === item.id
                  ? 'bg-[#f3f6df] text-[#1c1e1a] font-semibold'
                  : 'text-[#4a4d45] hover:bg-[#f5f5f2]',
              ]"
            >
              {{ item.label }}
            </button>
          </nav>
        </div>
      </div>

      <div class="pt-4 border-t border-[#e5e6df] text-xs text-[#6b6e65]">
        <div class="font-medium text-[#1c1e1a]">{{ context?.user?.full_name || "Användare" }}</div>
        <div>{{ context?.role_template || "Fas 0" }}</div>
      </div>
    </aside>

    <!-- Main Workspace -->
    <main class="flex-1 flex flex-col">
      <header class="h-14 bg-white border-b border-[#e5e6df] px-6 flex items-center justify-between">
        <div class="text-sm font-medium text-[#6b6e65]">
          MiniPerfumes CRM v2 · Fas 0 Grundstruktur
        </div>
        <div class="flex items-center gap-3">
          <Badge
            :theme="context?.settings?.outbound_email_enabled ? 'orange' : 'green'"
            variant="subtle"
          >
            {{ context?.settings?.outbound_email_enabled ? "Utskick på" : "Utskick avstängt (säkert läge)" }}
          </Badge>
          <Button variant="subtle" size="sm" @click="loadContext">Uppdatera</Button>
        </div>
      </header>

      <section class="p-6 max-w-5xl w-full space-y-4">
        <div v-if="loading" class="bg-white border border-[#e5e6df] rounded-xl p-6 text-sm text-[#6b6e65]">
          Laddar CRM-kontext...
        </div>

        <div v-else-if="error" class="bg-white border border-red-200 rounded-xl p-6 text-sm text-red-700">
          {{ error }}
        </div>

        <div v-else class="grid grid-cols-1 md:grid-cols-2 gap-4">
          <div class="bg-white border border-[#e5e6df] rounded-xl p-5">
            <h2 class="text-base font-semibold mb-2">Systeminställningar (Fas 0)</h2>
            <dl class="text-sm space-y-1.5 text-[#4a4d45]">
              <div class="flex justify-between">
                <dt>Standardlager</dt>
                <dd class="font-medium text-[#1c1e1a]">{{ context?.settings?.default_warehouse }}</dd>
              </div>
              <div class="flex justify-between">
                <dt>Tillåtna testperioder (dagar)</dt>
                <dd class="font-medium text-[#1c1e1a]">{{ (context?.settings?.allowed_trial_days || []).join(", ") }}</dd>
              </div>
              <div class="flex justify-between">
                <dt>Tilldelad bil</dt>
                <dd class="font-medium text-[#1c1e1a]">{{ context?.assigned_van || "Ej vald" }}</dd>
              </div>
            </dl>
          </div>

          <div class="bg-white border border-[#e5e6df] rounded-xl p-5">
            <h2 class="text-base font-semibold mb-2">Aktiva serverbehörigheter</h2>
            <div class="flex flex-wrap gap-1.5">
              <Badge
                v-for="(allowed, key) in perms"
                :key="key"
                :theme="allowed ? 'green' : 'gray'"
                variant="subtle"
              >
                {{ key }}
              </Badge>
            </div>
          </div>
        </div>
      </section>
    </main>
  </div>
</template>
