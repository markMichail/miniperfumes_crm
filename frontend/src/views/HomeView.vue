<script setup>
import { computed, onMounted, ref } from "vue";
import { useRouter } from "vue-router";
import { Badge, Button } from "frappe-ui";
import { callCrmApi } from "../lib/api";
import { crmState, hasPerm } from "../lib/context";
import { clearFormDraft, listSavedDrafts } from "../lib/drafts";

const router = useRouter();
const customerCount = ref(0);
const followups = ref([]);
const openTasksCount = ref(0);
const openDeliveriesCount = ref(0);
const vanTotals = ref({ pocket: 0, mini: 0, total: 0 });
const loading = ref(true);

const formCards = [
  { id: "trial", title: "Testorder", subtitle: "30 eller 60 dagars testperiod med ställ", badge: "TMP" },
  { id: "sales", title: "Försäljningsorder", subtitle: "Direktförsäljning & påfyllnad · 30 dgr netto", badge: "MPS" },
  { id: "settlement", title: "Testavstämning", subtitle: "Stäm av sålt, returer & skadade · 10 dgr netto", badge: "TST" },
  { id: "exchange", title: "Byte", subtitle: "Lika antal inom Pocket eller Mini utan mellanskillnad", badge: "BYTE" },
];

const drafts = computed(() => listSavedDrafts());
const assignedVan = computed(() => crmState.context?.assigned_van || "Van - Sales 1 - LV");

async function loadDashboard() {
  loading.value = true;
  const tasks = [];

  if (hasPerm("can_view_customers")) {
    tasks.push(
      callCrmApi("miniperfumes_crm.api.customers.list_customers", { limit: 300 }, { httpMethod: "GET" })
        .then((rows) => {
          customerCount.value = rows.length;
          followups.value = rows
            .filter((r) => r.custom_next_followup_date)
            .sort((a, b) => String(a.custom_next_followup_date).localeCompare(String(b.custom_next_followup_date)))
            .slice(0, 6);
        })
        .catch(() => {})
    );
  }

  if (hasPerm("can_view_stock")) {
    tasks.push(
      callCrmApi("miniperfumes_crm.api.warehouse_tasks.list_warehouse_tasks", {}, { httpMethod: "GET" })
        .then((rows) => {
          openTasksCount.value = rows.filter((t) => t.status !== "Done").length;
        })
        .catch(() => {})
    );

    tasks.push(
      callCrmApi(
        "miniperfumes_crm.api.stock.get_stock_overview",
        { location: assignedVan.value, condition: "Saleable" },
        { httpMethod: "GET" }
      )
        .then((res) => {
          let pocket = 0;
          let mini = 0;
          for (const it of res?.items || []) {
            if (it.custom_type === "Pocket") pocket += Number(it.physical_qty || 0);
            if (it.custom_type === "Mini") mini += Number(it.physical_qty || 0);
          }
          vanTotals.value = { pocket, mini, total: pocket + mini };
        })
        .catch(() => {})
    );
  }

  if (hasPerm("can_manage_deliveries") || hasPerm("can_view_stock")) {
    tasks.push(
      callCrmApi("miniperfumes_crm.api.deliveries.list_deliveries_overview", {}, { httpMethod: "GET" })
        .then((res) => {
          openDeliveriesCount.value = (res?.dispatches || []).filter((d) => d.status === "Dispatched").length;
        })
        .catch(() => {})
    );
  }

  await Promise.all(tasks);
  loading.value = false;
}

function openForm(formId) {
  router.push({ path: "/forsaljning", query: { tab: formId } });
}

onMounted(loadDashboard);
</script>

<template>
  <div class="space-y-6">
    <!-- Header -->
    <div class="flex flex-wrap items-end justify-between gap-3">
      <div>
        <div class="text-xs font-semibold uppercase tracking-wider text-[#6b6e65]">Arbetsdagens översikt</div>
        <h1 class="text-2xl font-bold tracking-tight mt-0.5">
          Hej {{ crmState.context?.user?.full_name || "" }}.
        </h1>
      </div>
      <div class="flex gap-2">
        <Button v-if="hasPerm('can_edit_customers')" variant="subtle" @click="router.push('/kunder')">
          + Ny kund
        </Button>
        <button
          v-if="hasPerm('can_create_edit_forms')"
          type="button"
          class="px-4 py-2 rounded-lg bg-[#1c1e1a] text-white text-sm font-medium hover:bg-[#31342d]"
          @click="openForm('sales')"
        >
          Ny försäljningsorder
        </button>
      </div>
    </div>

    <!-- 4 Core Form Launchers -->
    <div class="grid grid-cols-1 sm:grid-cols-2 xl:grid-cols-4 gap-3.5">
      <button
        v-for="card in formCards"
        :key="card.id"
        type="button"
        class="text-left bg-white border border-[#e5e6df] hover:border-[#b5c935] rounded-xl p-4 transition-all group"
        @click="openForm(card.id)"
      >
        <div class="flex items-center justify-between mb-2">
          <span class="text-xs font-semibold px-2 py-0.5 rounded bg-[#f3f6df] text-[#1c1e1a]">
            {{ card.badge }}
          </span>
          <span class="text-xs text-[#6b6e65] group-hover:text-[#1c1e1a]">Öppna →</span>
        </div>
        <div class="font-semibold text-base">{{ card.title }}</div>
        <div class="text-xs text-[#6b6e65] mt-1 leading-relaxed">{{ card.subtitle }}</div>
      </button>
    </div>

    <!-- KPI Cards -->
    <div class="grid grid-cols-2 lg:grid-cols-4 gap-3.5">
      <button
        type="button"
        class="text-left bg-white border border-[#e5e6df] rounded-xl p-4 hover:border-[#b5c935]"
        @click="router.push('/kunder')"
      >
        <div class="text-xs text-[#6b6e65]">Butiker i registret</div>
        <div class="text-2xl font-bold mt-1">{{ loading ? "…" : customerCount }}</div>
      </button>

      <button
        type="button"
        class="text-left bg-white border border-[#e5e6df] rounded-xl p-4 hover:border-[#b5c935]"
        @click="router.push('/leveranser')"
      >
        <div class="text-xs text-[#6b6e65]">Sändningar i transit</div>
        <div class="text-2xl font-bold mt-1">{{ loading ? "…" : openDeliveriesCount }}</div>
      </button>

      <button
        type="button"
        class="text-left bg-white border border-[#e5e6df] rounded-xl p-4 hover:border-[#b5c935]"
        @click="router.push({ path: '/lager', query: { tab: 'tasks' } })"
      >
        <div class="text-xs text-[#6b6e65]">Öppna lageruppgifter</div>
        <div class="text-2xl font-bold mt-1">{{ loading ? "…" : openTasksCount }}</div>
      </button>

      <button
        type="button"
        class="text-left bg-white border border-[#e5e6df] rounded-xl p-4 hover:border-[#b5c935]"
        @click="router.push('/lager')"
      >
        <div class="text-xs text-[#6b6e65]">Din bil ({{ assignedVan }})</div>
        <div class="text-sm font-semibold mt-1.5">
          Pocket: {{ vanTotals.pocket }} st · Mini: {{ vanTotals.mini }} st
        </div>
        <div class="text-xs text-[#6b6e65] mt-0.5">Visa lagersaldo →</div>
      </button>
    </div>

    <!-- Lower Grid: Planned Followups + Offline Drafts -->
    <div class="grid grid-cols-1 lg:grid-cols-2 gap-4">
      <div class="bg-white border border-[#e5e6df] rounded-xl p-5">
        <div class="flex items-center justify-between mb-3">
          <h2 class="font-semibold text-base">Planerade uppföljningar</h2>
          <button
            type="button"
            class="text-xs text-[#6b6e65] hover:text-[#1c1e1a]"
            @click="router.push('/kunder')"
          >
            Visa alla →
          </button>
        </div>
        <div v-if="!followups.length" class="text-sm text-[#6b6e65] py-4">
          Inga planerade uppföljningar ännu. Ange "Nästa uppföljning" på ett kundkort.
        </div>
        <ul v-else class="divide-y divide-[#efefe9]">
          <li
            v-for="shop in followups"
            :key="shop.name"
            class="py-2.5 flex items-center justify-between gap-2 text-sm"
          >
            <div>
              <div class="font-medium">{{ shop.custom_store_name || shop.customer_name }}</div>
              <div class="text-xs text-[#6b6e65]">
                {{ shop.custom_city || shop.territory }} · {{ shop.custom_assigned_sales_person || "Ej tilldelad" }}
              </div>
            </div>
            <div class="flex items-center gap-2">
              <Badge theme="gray" variant="subtle">{{ shop.custom_next_followup_date }}</Badge>
              <Button size="sm" variant="subtle" @click="router.push({ path: '/kunder', query: { shop: shop.name } })">
                Öppna
              </Button>
            </div>
          </li>
        </ul>
      </div>

      <div class="bg-white border border-[#e5e6df] rounded-xl p-5">
        <div class="flex items-center justify-between mb-3">
          <h2 class="font-semibold text-base">Fortsätt där du slutade</h2>
          <Badge theme="gray" variant="subtle">Lokala utkast</Badge>
        </div>
        <div v-if="!drafts.length" class="text-sm text-[#6b6e65] py-4">
          Inga sparade lokala utkast på den här enheten. Utkast påverkar aldrig lager eller utskick.
        </div>
        <ul v-else class="divide-y divide-[#efefe9]">
          <li
            v-for="d in drafts"
            :key="d.formType"
            class="py-2.5 flex items-center justify-between gap-2 text-sm"
          >
            <div>
              <div class="font-medium capitalize">{{ d.label || d.formType }}</div>
              <div class="text-xs text-[#6b6e65]">
                {{ d.customer || "Ingen butik vald" }} · {{ (d.items || []).length }} rader
              </div>
            </div>
            <div class="flex items-center gap-2">
              <Button size="sm" variant="subtle" @click="openForm(d.formType)">Fortsätt</Button>
              <button
                type="button"
                class="text-xs text-red-600 hover:underline"
                @click="clearFormDraft(d.formType)"
              >
                Rensa
              </button>
            </div>
          </li>
        </ul>
      </div>
    </div>
  </div>
</template>
