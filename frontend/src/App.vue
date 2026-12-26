<script setup>
import { computed, onMounted, ref } from "vue";
import { useRoute, useRouter } from "vue-router";
import { Badge, Button } from "frappe-ui";
import { crmState, hasPerm, refreshCrmContext } from "./lib/context";

const route = useRoute();
const router = useRouter();
const mobileMenuOpen = ref(false);
const searchInput = ref("");

const workspaceNav = [
  { id: "home", to: "/", label: "Hem", perm: null },
  { id: "sales", to: "/forsaljning", label: "Försäljning", perm: "can_create_edit_forms" },
  { id: "customers", to: "/kunder", label: "Kunder", perm: "can_view_customers" },
  { id: "map", to: "/karta", label: "Karta & besök", perm: "can_view_customers" },
  { id: "stock", to: "/lager", label: "Lager", perm: "can_view_stock" },
  { id: "deliveries", to: "/leveranser", label: "Att leverera", perm: "can_manage_deliveries" },
  { id: "products", to: "/produkter", label: "Produkter & priser", perm: "can_edit_products_prices_presets" },
  { id: "reports", to: "/rapporter", label: "Rapporter", perm: "can_view_team_reports" },
  { id: "templates", to: "/dokument", label: "Dokument & utskick", perm: "can_edit_documents_emails" },
  { id: "email_history", to: "/utskick", label: "Utskickshistorik", perm: "can_edit_documents_emails" },
];

const adminNav = [
  { id: "users", to: "/anvandare", label: "Användare", perm: "can_manage_users" },
  { id: "settings", to: "/installningar", label: "Inställningar", perm: "can_manage_settings" },
];

const visibleWorkspaceNav = computed(() => workspaceNav.filter((item) => hasPerm(item.perm)));
const visibleAdminNav = computed(() => adminNav.filter((item) => hasPerm(item.perm)));
const activeNav = computed(() => route.meta?.nav || "home");
const userInitials = computed(() => {
  const name = crmState.context?.user?.full_name || "U";
  return name
    .split(/\s+/)
    .map((p) => p[0])
    .join("")
    .slice(0, 2)
    .toUpperCase();
});

function navigate(to) {
  mobileMenuOpen.value = false;
  router.push(to);
}

function submitGlobalSearch() {
  const q = searchInput.value.trim();
  crmState.globalSearch = q;
  if (q) {
    router.push({ path: "/kunder", query: { q } });
  }
}

onMounted(refreshCrmContext);
</script>

<template>
  <div class="min-h-screen flex bg-[#f5f5f2] text-[#1c1e1a]">
    <!-- Mobile backdrop -->
    <div
      v-if="mobileMenuOpen"
      class="fixed inset-0 bg-black/30 z-30 lg:hidden"
      @click="mobileMenuOpen = false"
    />

    <!-- Persistent Swedish Sidebar (DESIGNFÖRSLAG 10) -->
    <aside
      :class="[
        'fixed lg:static inset-y-0 left-0 z-40 w-60 shrink-0 bg-white border-r border-[#e5e6df] flex flex-col justify-between p-4 transition-transform lg:translate-x-0',
        mobileMenuOpen ? 'translate-x-0' : '-translate-x-full',
      ]"
    >
      <div class="overflow-y-auto">
        <button
          type="button"
          class="w-full flex items-center gap-2.5 px-2 pb-5 border-b border-[#e5e6df] text-left"
          @click="navigate('/')"
        >
          <div class="w-8 h-8 rounded-full bg-[#b5c935] text-[#1c1e1a] font-bold flex items-center justify-center text-sm shrink-0">
            m.
          </div>
          <div>
            <div class="text-sm font-semibold leading-tight">MiniPerfumes.se</div>
            <div class="text-[10px] tracking-wider uppercase text-[#6b6e65]">Team &amp; Butik</div>
          </div>
        </button>

        <div class="mt-5">
          <div class="px-2 mb-2 text-[10px] font-semibold tracking-wider uppercase text-[#6b6e65]">
            Arbetsplats
          </div>
          <nav class="space-y-0.5">
            <button
              v-for="item in visibleWorkspaceNav"
              :key="item.id"
              type="button"
              @click="navigate(item.to)"
              :class="[
                'w-full text-left px-3 py-2 rounded-lg text-sm transition-colors flex items-center justify-between',
                activeNav === item.id
                  ? 'bg-[#f3f6df] text-[#1c1e1a] font-semibold'
                  : 'text-[#4a4d45] hover:bg-[#f5f5f2]',
              ]"
            >
              <span>{{ item.label }}</span>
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
              @click="navigate(item.to)"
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

      <div class="pt-4 border-t border-[#e5e6df] flex items-center justify-between gap-2">
        <div class="flex items-center gap-2.5 min-w-0">
          <div class="w-8 h-8 rounded-full bg-[#f3f6df] border border-[#dce4a8] text-[#1c1e1a] text-xs font-semibold flex items-center justify-center shrink-0">
            {{ userInitials }}
          </div>
          <div class="min-w-0 text-xs">
            <div class="font-medium text-[#1c1e1a] truncate">
              {{ crmState.context?.user?.full_name || "Användare" }}
            </div>
            <div class="text-[#6b6e65] truncate">
              {{ crmState.context?.role_template || "CRM" }}
            </div>
          </div>
        </div>
        <a
          href="/app"
          title="Öppna ERPNext Desk"
          class="text-[11px] text-[#6b6e65] hover:text-[#1c1e1a] shrink-0"
        >
          Desk
        </a>
      </div>
    </aside>

    <!-- Main Workspace -->
    <div class="flex-1 flex flex-col min-w-0">
      <header class="h-14 bg-white border-b border-[#e5e6df] px-4 lg:px-6 flex items-center justify-between gap-3 sticky top-0 z-20">
        <div class="flex items-center gap-3 flex-1 max-w-xl">
          <button
            type="button"
            class="lg:hidden px-2 py-1.5 rounded-lg border border-[#e5e6df] text-xs font-medium"
            @click="mobileMenuOpen = !mobileMenuOpen"
          >
            Meny
          </button>
          <form class="flex-1" @submit.prevent="submitGlobalSearch">
            <input
              v-model="searchInput"
              type="search"
              placeholder="Sök butik, företag, org.nr eller order..."
              class="w-full rounded-lg border border-[#e5e6df] bg-[#f8f8f5] px-3 py-1.5 text-sm focus:outline-none focus:border-[#b5c935] focus:bg-white"
            />
          </form>
        </div>

        <div class="flex items-center gap-2 shrink-0">
          <Badge :theme="crmState.online ? 'green' : 'orange'" variant="subtle">
            {{ crmState.online ? "Online" : "Offline" }}
          </Badge>
          <Badge
            :theme="crmState.context?.settings?.outbound_email_enabled ? 'orange' : 'gray'"
            variant="subtle"
            class="hidden sm:inline-flex"
          >
            {{ crmState.context?.settings?.outbound_email_enabled ? "Utskick på" : "Utskick avstängt" }}
          </Badge>
          <Button variant="subtle" size="sm" @click="refreshCrmContext">Uppdatera</Button>
        </div>
      </header>

      <main class="flex-1 p-4 lg:p-6 max-w-7xl w-full mx-auto">
        <div v-if="crmState.loading" class="bg-white border border-[#e5e6df] rounded-xl p-6 text-sm text-[#6b6e65]">
          Laddar MiniPerfumes CRM...
        </div>
        <div v-else-if="crmState.error" class="bg-white border border-red-200 rounded-xl p-6 text-sm text-red-700">
          {{ crmState.error }}
        </div>
        <router-view v-else />
      </main>
    </div>
  </div>
</template>
