<script setup>
import { onMounted, reactive, ref } from "vue";
import PageHeader from "../components/PageHeader.vue";
import StatusPill from "../components/StatusPill.vue";
import { callCrmApi } from "../lib/api";
import { hasPerm } from "../lib/context";

const TABS = [
  { id: "all", label: "Alla dokument" },
  { id: "sales", label: "Försäljning" },
  { id: "trials", label: "Testorder" },
  { id: "settlements", label: "Testavstämningar" },
  { id: "exchanges", label: "Byten" },
];

const reportTab = ref("all");
const filters = reactive({ date_from: "", date_to: "", country: "", search: "" });
const report = ref({
  rows: [],
  sales_totals_by_currency: { SEK: 0, DKK: 0 },
  sales_counts_by_currency: { SEK: 0, DKK: 0 },
  available_columns: [],
  default_columns: [],
});
const selectedColumns = ref([]);
const savedViews = ref([]);
const saveViewName = ref("");
const showColPicker = ref(false);
const loading = ref(true);
const notice = ref("");
const errorMsg = ref("");

async function loadReport() {
  loading.value = true;
  errorMsg.value = "";
  try {
    const res = await callCrmApi(
      "miniperfumes_crm.api.reports.get_order_report",
      {
        report_tab: reportTab.value,
        date_from: filters.date_from || undefined,
        date_to: filters.date_to || undefined,
        country: filters.country || undefined,
        search: filters.search || undefined,
      },
      { httpMethod: "GET" }
    );
    report.value = res;
    if (!selectedColumns.value.length) {
      selectedColumns.value = [...(res.default_columns || [])];
    }
  } catch (err) {
    errorMsg.value = err?.message || "Kunde inte ladda rapport.";
  } finally {
    loading.value = false;
  }
}

async function loadSavedViews() {
  try {
    savedViews.value = await callCrmApi(
      "miniperfumes_crm.api.reports.list_saved_report_views",
      { report_type: "orders" },
      { httpMethod: "GET" }
    );
  } catch {
    savedViews.value = [];
  }
}

function toggleColumn(key) {
  const idx = selectedColumns.value.indexOf(key);
  if (idx >= 0) {
    if (selectedColumns.value.length > 1) selectedColumns.value.splice(idx, 1);
  } else {
    selectedColumns.value.push(key);
  }
}

function moveColumn(idx, dir) {
  const next = idx + dir;
  if (next < 0 || next >= selectedColumns.value.length) return;
  const arr = [...selectedColumns.value];
  [arr[idx], arr[next]] = [arr[next], arr[idx]];
  selectedColumns.value = arr;
}

async function saveCurrentView() {
  if (!saveViewName.value.trim()) return;
  try {
    await callCrmApi("miniperfumes_crm.api.reports.save_report_view", {
      view_name: saveViewName.value.trim(),
      report_type: "orders",
      filters: { report_tab: reportTab.value, ...filters },
      columns: selectedColumns.value,
    });
    notice.value = `Vy "${saveViewName.value.trim()}" sparad ✓`;
    saveViewName.value = "";
    await loadSavedViews();
  } catch (err) {
    errorMsg.value = err?.message || "Kunde inte spara vy.";
  }
}

function applySavedView(v) {
  try {
    const f = JSON.parse(v.filters_json || "{}");
    const cols = JSON.parse(v.columns_json || "[]");
    if (f.report_tab) reportTab.value = f.report_tab;
    filters.date_from = f.date_from || "";
    filters.date_to = f.date_to || "";
    filters.country = f.country || "";
    filters.search = f.search || "";
    if (cols.length) selectedColumns.value = cols;
    loadReport();
  } catch {
    // ignore
  }
}

async function downloadExcel() {
  errorMsg.value = "";
  try {
    const res = await callCrmApi("miniperfumes_crm.api.reports.export_report_excel", {
      report_tab: reportTab.value,
      date_from: filters.date_from || undefined,
      date_to: filters.date_to || undefined,
      country: filters.country || undefined,
      search: filters.search || undefined,
      columns: selectedColumns.value,
    });
    const bin = atob(res.content_base64);
    const bytes = new Uint8Array(bin.length);
    for (let i = 0; i < bin.length; i++) bytes[i] = bin.charCodeAt(i);
    const blob = new Blob([bytes], { type: "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet" });
    const url = URL.createObjectURL(blob);
    const a = document.createElement("a");
    a.href = url;
    a.download = res.filename || "miniperfumes_rapport.xlsx";
    a.click();
    URL.revokeObjectURL(url);
    notice.value = `Excel exporterad (${res.row_count} rader, ${res.columns.length} kolumner).`;
  } catch (err) {
    errorMsg.value = err?.message || "Excel-export nekades eller misslyckades.";
  }
}

function colLabel(key) {
  return report.value.available_columns.find((c) => c.key === key)?.label || key;
}

onMounted(() => {
  loadReport();
  loadSavedViews();
});
</script>

<template>
  <div class="space-y-6">
    <PageHeader
      eyebrow="Uppföljning & nyckeltal"
      title="Rapporter"
      subtitle="Bekräftad försäljning och avstämningar · SEK och DKK redovisas alltid separat."
    >
      <template #actions>
        <button type="button" class="mp-btn-secondary" @click="showColPicker = !showColPicker">
          Välj kolumner ({{ selectedColumns.length }})
        </button>
        <button v-if="hasPerm('can_export_excel')" type="button" class="mp-btn-primary" @click="downloadExcel">
          Exportera Excel (.xlsx)
        </button>
      </template>
    </PageHeader>

    <div v-if="notice" class="bg-[#f2f6dc] border border-[#dce4a8] text-[#3f4a14] text-[13px] px-4 py-3 rounded-xl">{{ notice }}</div>
    <div v-if="errorMsg" class="bg-red-50 border border-red-200 text-red-700 text-[13px] px-4 py-3 rounded-xl">{{ errorMsg }}</div>

    <!-- Separate SEK & DKK Sales Totals -->
    <div class="grid grid-cols-1 sm:grid-cols-2 gap-4">
      <div class="mp-card p-6">
        <div class="text-[12.5px] text-[#7c7f74]">Bekräftad försäljning · Sverige (SEK)</div>
        <div class="text-[30px] font-bold text-[#111827] mt-2 leading-none tabular-nums">
          {{ report.sales_totals_by_currency.SEK }} SEK
        </div>
        <div class="text-[12px] text-[#8b8e83] mt-2">
          {{ report.sales_counts_by_currency.SEK }} order/avstämningar · senaste revision · exkl. tester &amp; byten
        </div>
      </div>
      <div class="mp-card p-6">
        <div class="text-[12.5px] text-[#7c7f74]">Bekräftad försäljning · Danmark (DKK)</div>
        <div class="text-[30px] font-bold text-[#111827] mt-2 leading-none tabular-nums">
          {{ report.sales_totals_by_currency.DKK }} DKK
        </div>
        <div class="text-[12px] text-[#8b8e83] mt-2">
          {{ report.sales_counts_by_currency.DKK }} order/avstämningar · senaste revision · exkl. tester &amp; byten
        </div>
      </div>
    </div>

    <!-- Soft Lime Pill Tabs -->
    <div class="flex flex-wrap gap-2">
      <button
        v-for="t in TABS"
        :key="t.id"
        type="button"
        @click="reportTab = t.id; loadReport()"
        :class="['mp-tab-pill', reportTab === t.id ? 'mp-tab-pill-active' : 'mp-tab-pill-idle']"
      >
        {{ t.label }}
      </button>
    </div>

    <!-- Filters, Saved Views & Column Picker Card -->
    <div class="mp-card p-5 space-y-4">
      <div class="grid grid-cols-1 sm:grid-cols-5 gap-3">
        <input v-model="filters.search" placeholder="Sök referens eller butik…" class="sm:col-span-2 mp-input" @input="loadReport" />
        <input v-model="filters.date_from" type="date" class="mp-input" @change="loadReport" />
        <input v-model="filters.date_to" type="date" class="mp-input" @change="loadReport" />
        <select v-model="filters.country" class="mp-input" @change="loadReport">
          <option value="">Alla länder</option>
          <option value="Sweden">Sverige</option>
          <option value="Denmark">Danmark</option>
        </select>
      </div>

      <div class="flex flex-wrap items-center justify-between gap-3 pt-3 border-t border-[#f0f0eb] text-[12.5px]">
        <div class="flex flex-wrap items-center gap-2">
          <span class="text-[#8b8e83]">Mina sparade vyer:</span>
          <button v-for="v in savedViews" :key="v.name" type="button" class="mp-btn-sm" @click="applySavedView(v)">
            {{ v.view_name }}
          </button>
          <span v-if="!savedViews.length" class="text-[#9b9e93]">Inga ännu</span>
        </div>
        <div class="flex items-center gap-2">
          <input v-model="saveViewName" placeholder="Namn på ny vy…" class="mp-input h-9 text-xs w-44" />
          <button type="button" class="mp-btn-sm h-9" @click="saveCurrentView">Spara vy</button>
        </div>
      </div>

      <div v-if="showColPicker" class="p-4 rounded-xl bg-[#fafaf8] border border-[#ecece6] space-y-3 text-[12.5px]">
        <div class="font-semibold text-[#111827]">Välj och ordna kolumner (gäller även Excel-export):</div>
        <div class="flex flex-wrap gap-2">
          <label v-for="c in report.available_columns" :key="c.key" class="inline-flex items-center gap-1.5 px-2.5 py-1.5 rounded-lg bg-white border border-[#e5e6df] cursor-pointer">
            <input type="checkbox" :checked="selectedColumns.includes(c.key)" @change="toggleColumn(c.key)" />
            <span>{{ c.label }}</span>
          </label>
        </div>
        <div class="flex flex-wrap gap-2 pt-1">
          <div v-for="(key, idx) in selectedColumns" :key="key" class="inline-flex items-center gap-1.5 px-2.5 py-1 rounded-lg bg-[#eff4cf] text-[#3f4a14] font-medium">
            <span>{{ idx + 1 }}. {{ colLabel(key) }}</span>
            <button type="button" @click="moveColumn(idx, -1)">←</button>
            <button type="button" @click="moveColumn(idx, 1)">→</button>
          </div>
        </div>
      </div>
    </div>

    <!-- Report Table -->
    <div class="mp-card overflow-hidden">
      <div v-if="loading" class="p-6 text-sm text-[#7c7f74]">Laddar rader…</div>
      <div v-else-if="!report.rows.length" class="p-6 text-sm text-[#7c7f74]">Inga dokument matchar filtret.</div>
      <div v-else class="overflow-x-auto">
        <table class="w-full text-[13px] text-left border-collapse">
          <thead>
            <tr class="border-b border-[#efefe9] bg-[#fafaf8] text-[11.5px] text-[#8b8e83]">
              <th v-for="col in selectedColumns" :key="col" class="py-3 px-4 font-medium whitespace-nowrap">
                {{ colLabel(col) }}
              </th>
            </tr>
          </thead>
          <tbody class="divide-y divide-[#f2f2ec]">
            <tr v-for="row in report.rows" :key="row.source_name" class="hover:bg-[#fafaf8]">
              <td v-for="col in selectedColumns" :key="col" class="py-3.5 px-4 whitespace-nowrap tabular-nums">
                <StatusPill v-if="col === 'payment_status' || col === 'delivery_status'" tone="neutral">{{ row[col] }}</StatusPill>
                <span v-else :class="col === 'source_name' ? 'font-semibold text-[#111827]' : ''">{{ row[col] }}</span>
              </td>
            </tr>
          </tbody>
        </table>
      </div>
    </div>

    <div class="mp-footer-strip">
      <span>MiniPerfumes.se · Rapporter</span>
      <span>Order-, leverans- och betalningsstatus redovisas var för sig · Excel-export matchar aktiv vy</span>
    </div>
  </div>
</template>
