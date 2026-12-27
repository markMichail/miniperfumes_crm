<script setup>
import { computed, onMounted, ref } from "vue";
import { useRoute, useRouter } from "vue-router";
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
  { id: "deliveries", to: "/leveranser", label: "Att leverera", perm: "can_manage_deliveries", showDeliverBadge: true },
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
const isHome = computed(() => activeNav.value === "home");
const currentPageTitle = computed(() => route.meta?.title || "Hem");

const contextualStatus = computed(() => {
  switch (activeNav.value) {
    case "sales":
      return "Utkast på enheten · ej skickat";
    case "customers":
    case "map":
      return "Alla kunder · hela teamet";
    case "products":
      return "SEK & DKK separat · ingen valutaväxling";
    case "email_history":
    case "templates":
      return crmState.context?.settings?.outbound_email_enabled ? "Utskick aktiverat" : "Utskick pausat (säkert läge)";
    default:
      return crmState.online ? "Synkad med ERPNext" : "Offline · lokalt läge";
  }
});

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
  <div class="min-h-screen flex bg-[#f7f7f5] text-[#111827] antialiased">
    <!-- Mobile backdrop -->
    <div
      v-if="mobileMenuOpen"
      class="fixed inset-0 bg-black/30 z-30 lg:hidden"
      @click="mobileMenuOpen = false"
    />

    <!-- Persistent Crisp White Sidebar (DESIGNFÖRSLAG 10) -->
    <aside
      :class="[
        'fixed lg:static inset-y-0 left-0 z-40 w-[240px] shrink-0 bg-white border-r border-[#ecece6] flex flex-col justify-between px-4 py-5 transition-transform lg:translate-x-0',
        mobileMenuOpen ? 'translate-x-0' : '-translate-x-full',
      ]"
    >
      <div class="overflow-y-auto pr-0.5">
        <button
          type="button"
          class="w-full flex items-center gap-2.5 px-2 pb-6 text-left"
          @click="navigate('/')"
        >
          <div class="w-8 h-8 rounded-full bg-[#bed433] text-[#111827] font-bold flex items-center justify-center text-[14px] shrink-0">
            m.
          </div>
          <div>
            <div class="text-[13.5px] font-semibold leading-tight text-[#111827]">MiniPerfumes.se</div>
            <div class="text-[9.5px] tracking-[0.15em] uppercase text-[#8b8e83] mt-0.5">Team &amp; Butik</div>
          </div>
        </button>

        <div class="mt-1">
          <div class="px-2.5 mb-2 text-[10px] font-semibold tracking-[0.13em] uppercase text-[#96998e]">
            Arbetsplats
          </div>
          <nav class="space-y-0.5">
            <button
              v-for="item in visibleWorkspaceNav"
              :key="item.id"
              type="button"
              @click="navigate(item.to)"
              :class="[
                'w-full text-left px-3 py-2 rounded-xl text-[13.5px] transition-colors flex items-center justify-between gap-2',
                activeNav === item.id
                  ? 'bg-[#f1f6d6] text-[#111827] font-semibold'
                  : 'text-[#55594f] hover:bg-[#f5f5f2] hover:text-[#111827]',
              ]"
            >
              <span class="flex items-center gap-2.5 min-w-0">
                <svg v-if="item.id === 'home'" class="w-[16px] h-[16px] shrink-0" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.6" stroke-linecap="round" stroke-linejoin="round"><path d="M3 10.5 12 3l9 7.5"/><path d="M5 9.5V20h14V9.5"/><path d="M9.5 20v-6h5v6"/></svg>
                <svg v-else-if="item.id === 'sales'" class="w-[16px] h-[16px] shrink-0" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.6" stroke-linecap="round" stroke-linejoin="round"><rect x="4" y="3" width="16" height="18" rx="2"/><path d="M8 8h8M8 12h8M8 16h5"/></svg>
                <svg v-else-if="item.id === 'customers'" class="w-[16px] h-[16px] shrink-0" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.6" stroke-linecap="round" stroke-linejoin="round"><circle cx="9" cy="8" r="3"/><path d="M3 19a6 6 0 0 1 12 0"/><circle cx="17" cy="9" r="2.5"/><path d="M16.5 14a4.5 4.5 0 0 1 4.5 5"/></svg>
                <svg v-else-if="item.id === 'map'" class="w-[16px] h-[16px] shrink-0" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.6" stroke-linecap="round" stroke-linejoin="round"><path d="m3 6 6-2 6 2 6-2v14l-6 2-6-2-6 2V6z"/><path d="M9 4v14M15 6v14"/></svg>
                <svg v-else-if="item.id === 'stock'" class="w-[16px] h-[16px] shrink-0" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.6" stroke-linecap="round" stroke-linejoin="round"><path d="m12 3 9 4.5-9 4.5-9-4.5L12 3z"/><path d="M3 7.5v9L12 21l9-4.5v-9"/><path d="M12 12v9"/></svg>
                <svg v-else-if="item.id === 'deliveries'" class="w-[16px] h-[16px] shrink-0" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.6" stroke-linecap="round" stroke-linejoin="round"><path d="M3 6h11v10H3z"/><path d="M14 10h4l3 3v3h-7z"/><circle cx="7.5" cy="17.5" r="1.8"/><circle cx="17.5" cy="17.5" r="1.8"/></svg>
                <svg v-else-if="item.id === 'products'" class="w-[16px] h-[16px] shrink-0" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.6" stroke-linecap="round" stroke-linejoin="round"><rect x="4" y="4" width="7" height="7" rx="1.5"/><rect x="13" y="4" width="7" height="7" rx="1.5"/><rect x="4" y="13" width="7" height="7" rx="1.5"/><rect x="13" y="13" width="7" height="7" rx="1.5"/></svg>
                <svg v-else-if="item.id === 'reports'" class="w-[16px] h-[16px] shrink-0" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.6" stroke-linecap="round" stroke-linejoin="round"><rect x="4" y="4" width="16" height="16" rx="2"/><path d="M8 15v-3M12 15V9M16 15v-5"/></svg>
                <svg v-else-if="item.id === 'templates'" class="w-[16px] h-[16px] shrink-0" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.6" stroke-linecap="round" stroke-linejoin="round"><path d="M14 3H6a2 2 0 0 0-2 2v14a2 2 0 0 0 2 2h12a2 2 0 0 0 2-2V9z"/><path d="M14 3v6h6M8 13h8M8 17h5"/></svg>
                <svg v-else class="w-[16px] h-[16px] shrink-0" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.6" stroke-linecap="round" stroke-linejoin="round"><path d="M18 8a6 6 0 1 0-12 0c0 7-3 8-3 8h18s-3-1-3-8"/><path d="M10.3 20a2 2 0 0 0 3.4 0"/></svg>
                <span class="truncate">{{ item.label }}</span>
              </span>
              <span
                v-if="item.showDeliverBadge && crmState.ordersToDeliverCount > 0"
                class="text-[11px] font-semibold px-1.5 py-0.5 rounded-md bg-[#eeeee8] text-[#4a4d45] tabular-nums"
              >
                {{ crmState.ordersToDeliverCount }}
              </span>
            </button>
          </nav>
        </div>

        <div v-if="visibleAdminNav.length" class="mt-6">
          <div class="px-2.5 mb-2 text-[10px] font-semibold tracking-[0.13em] uppercase text-[#96998e]">
            Administration
          </div>
          <nav class="space-y-0.5">
            <button
              v-for="item in visibleAdminNav"
              :key="item.id"
              type="button"
              @click="navigate(item.to)"
              :class="[
                'w-full text-left px-3 py-2 rounded-xl text-[13.5px] transition-colors flex items-center gap-2.5',
                activeNav === item.id
                  ? 'bg-[#f1f6d6] text-[#111827] font-semibold'
                  : 'text-[#55594f] hover:bg-[#f5f5f2] hover:text-[#111827]',
              ]"
            >
              <svg v-if="item.id === 'users'" class="w-[16px] h-[16px] shrink-0" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.6" stroke-linecap="round" stroke-linejoin="round"><circle cx="12" cy="12" r="9"/><path d="m9 12 2 2 4-4"/></svg>
              <svg v-else class="w-[16px] h-[16px] shrink-0" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.6" stroke-linecap="round" stroke-linejoin="round"><circle cx="12" cy="12" r="3"/><path d="M19.4 15a1.65 1.65 0 0 0 .33 1.82l.06.06a2 2 0 1 1-2.83 2.83l-.06-.06a1.65 1.65 0 0 0-1.82-.33 1.65 1.65 0 0 0-1 1.51V21a2 2 0 1 1-4 0v-.09A1.65 1.65 0 0 0 9 19.4a1.65 1.65 0 0 0-1.82.33l-.06.06a2 2 0 1 1-2.83-2.83l.06-.06a1.65 1.65 0 0 0 .33-1.82 1.65 1.65 0 0 0-1.51-1H3a2 2 0 1 1 0-4h.09A1.65 1.65 0 0 0 4.6 9a1.65 1.65 0 0 0-.33-1.82l-.06-.06a2 2 0 1 1 2.83-2.83l.06.06a1.65 1.65 0 0 0 1.82.33H9a1.65 1.65 0 0 0 1-1.51V3a2 2 0 1 1 4 0v.09a1.65 1.65 0 0 0 1 1.51 1.65 1.65 0 0 0 1.82-.33l.06-.06a2 2 0 1 1 2.83 2.83l-.06.06a1.65 1.65 0 0 0-.33 1.82V9a1.65 1.65 0 0 0 1.51 1H21a2 2 0 1 1 0 4h-.09a1.65 1.65 0 0 0-1.51 1z"/></svg>
              <span>{{ item.label }}</span>
            </button>
          </nav>
        </div>
      </div>

      <div class="pt-4 border-t border-[#f0f0eb] space-y-3">
        <div class="px-2 text-[11px] text-[#7c7f74] leading-snug">
          <div class="flex items-center gap-1.5">
            <span class="text-[#78911b]">✓</span>
            <span>{{ crmState.online ? "Synkad med ERPNext" : "Offline · lokala utkast" }}</span>
          </div>
          <div class="text-[10px] text-[#9b9e93] pl-4 mt-0.5">
            {{ crmState.context?.settings?.outbound_email_enabled ? "Utskick aktiverat" : "Utskick avstängt (säkert läge)" }}
          </div>
        </div>

        <div class="px-1.5 flex items-center justify-between gap-2">
          <div class="flex items-center gap-2.5 min-w-0">
            <div class="w-8 h-8 rounded-full bg-[#efefe9] text-[#111827] text-xs font-semibold flex items-center justify-center shrink-0">
              {{ userInitials }}
            </div>
            <div class="min-w-0 text-xs">
              <div class="font-semibold text-[#111827] truncate">
                {{ crmState.context?.user?.full_name || "Användare" }}
              </div>
              <div class="text-[11px] text-[#7c7f74] truncate">
                {{ crmState.context?.role_template || "CRM" }}
              </div>
            </div>
          </div>
          <a
            href="/app"
            title="Öppna ERPNext Desk"
            class="p-1.5 rounded-lg text-[#7c7f74] hover:text-[#111827] hover:bg-[#f1f1ec] shrink-0"
          >
            <svg class="w-4 h-4" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.7" stroke-linecap="round" stroke-linejoin="round"><path d="M9 21H5a2 2 0 0 1-2-2V5a2 2 0 0 1 2-2h4"/><path d="M16 17l5-5-5-5"/><path d="M21 12H9"/></svg>
          </a>
        </div>
      </div>
    </aside>

    <!-- Main Workspace -->
    <div class="flex-1 flex flex-col min-w-0">
      <!-- HOME Top Bar (seamless canvas search + online + bell + avatar) -->
      <header
        v-if="isHome"
        class="h-16 bg-[#f7f7f5] px-5 lg:px-9 flex items-center justify-between gap-4 sticky top-0 z-20"
      >
        <div class="flex items-center gap-3 flex-1 max-w-md">
          <button
            type="button"
            class="lg:hidden px-3 py-1.5 rounded-xl bg-white border border-[#e5e6df] text-xs font-medium"
            @click="mobileMenuOpen = !mobileMenuOpen"
          >
            Meny
          </button>
          <form class="flex-1 relative" @submit.prevent="submitGlobalSearch">
            <svg class="w-4 h-4 text-[#8d9084] absolute left-3.5 top-1/2 -translate-y-1/2 pointer-events-none" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round"><circle cx="11" cy="11" r="7"/><path d="m20 20-3.5-3.5"/></svg>
            <input
              v-model="searchInput"
              type="search"
              placeholder="Sök butik, företag, org.nr eller order..."
              class="w-full rounded-xl border border-transparent bg-[#ededeb] pl-10 pr-3.5 py-2 text-[13.5px] placeholder-[#8a8d82] focus:outline-none focus:border-[#bed433] focus:bg-white transition-colors"
            />
          </form>
        </div>

        <div class="flex items-center gap-4 shrink-0">
          <div class="flex items-center gap-1.5 text-[12.5px] text-[#6b6e65]">
            <span :class="['w-2 h-2 rounded-full', crmState.online ? 'bg-[#6aa84f]' : 'bg-amber-500']" />
            <span>{{ crmState.online ? "Online" : "Offline" }}</span>
          </div>
          <button
            type="button"
            title="Uppdatera data"
            class="p-1.5 rounded-lg text-[#52554c] hover:bg-[#e8e8e2] transition-colors"
            @click="refreshCrmContext"
          >
            <svg class="w-[18px] h-[18px]" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.6" stroke-linecap="round" stroke-linejoin="round"><path d="M18 8a6 6 0 1 0-12 0c0 7-3 8-3 8h18s-3-1-3-8"/><path d="M10.3 20a2 2 0 0 0 3.4 0"/></svg>
          </button>
          <div class="w-8 h-8 rounded-full bg-[#e6e7e0] text-[#111827] text-xs font-semibold flex items-center justify-center">
            {{ userInitials }}
          </div>
        </div>
      </header>

      <!-- SUB-PAGE Top Breadcrumb Bar (DESIGNFÖRSLAG 10 crisp white header) -->
      <header
        v-else
        class="h-14 bg-white border-b border-[#ecece6] px-5 lg:px-9 flex items-center justify-between gap-4 sticky top-0 z-20"
      >
        <div class="flex items-center gap-2.5 text-[13px] min-w-0">
          <button
            type="button"
            class="lg:hidden px-2.5 py-1 rounded-lg border border-[#e5e6df] text-xs font-medium"
            @click="mobileMenuOpen = !mobileMenuOpen"
          >
            Meny
          </button>
          <button type="button" class="text-[#7c7f74] hover:text-[#111827]" @click="navigate('/')">
            Hem
          </button>
          <span class="text-[#c5c7be]">/</span>
          <span class="font-medium text-[#111827] truncate">{{ currentPageTitle }}</span>
        </div>

        <div class="flex items-center gap-3 shrink-0">
          <span class="hidden sm:inline-flex items-center gap-1.5 px-3 py-1 rounded-full bg-[#f5f5f2] text-[11.5px] font-medium text-[#5c6055]">
            <span :class="['w-1.5 h-1.5 rounded-full', crmState.online ? 'bg-[#78911b]' : 'bg-amber-500']" />
            {{ contextualStatus }}
          </span>
          <button
            type="button"
            title="Uppdatera"
            class="p-1.5 rounded-lg text-[#6b6e65] hover:bg-[#f2f2ee]"
            @click="refreshCrmContext"
          >
            <svg class="w-4 h-4" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.7" stroke-linecap="round" stroke-linejoin="round"><path d="M21 12a9 9 0 1 1-2.64-6.36"/><path d="M21 3v6h-6"/></svg>
          </button>
        </div>
      </header>

      <main class="flex-1 px-5 py-6 lg:px-9 lg:py-7 max-w-[1280px] w-full mx-auto">
        <div v-if="crmState.loading" class="mp-card p-6 text-sm text-[#6b6e65]">
          Laddar MiniPerfumes CRM...
        </div>
        <div v-else-if="crmState.error" class="bg-white border border-red-200 rounded-2xl p-6 text-sm text-red-700">
          {{ crmState.error }}
        </div>
        <router-view v-else />
      </main>
    </div>
  </div>
</template>
