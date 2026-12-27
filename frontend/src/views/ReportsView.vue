<script setup>
import { onMounted, reactive, ref } from "vue";
import { Badge, Button } from "frappe-ui";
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
  <div class="space-y-4">
    <div class="flex flex-wrap items-end justify-between gap-3">
      <div>
        <div class="text-xs font-semibold uppercase tracking-wider text-[#8a8d82]">Uppföljning</div>
        <h1 class="text-2xl font-bold tracking-tight">Rapporter.</h1>
      </div>
      <div class="flex flex-wrap gap-2">
        <Button variant="subtle" @click="showColPicker = !showColPicker">Kolumner ({{ selectedColumns.length }})</Button>
        <button
          v-if="hasPerm('can_export_excel')"
          type="button"
          class="px-4 py-2 rounded-xl bg-[#1c1e1a] text-white text-sm font-medium hover:bg-[#31342d]"
          @click="downloadExcel"
        >
          Exportera Excel (.xlsx)
        </button>
      </div>
    </div>

    <div v-if="notice" class="bg-[#f3f6df] border border-[#dce4a8] text-xs px-3.5 py-2.5 rounded-xl">{{ notice }}</div>
    <div v-if="errorMsg" class="bg-red-50 border border-red-200 text-red-700 text-xs px-3.5 py-2.5 rounded-xl">{{ errorMsg }}</div>

    <!-- Separate SEK & DKK Sales Totals (Rev. 21: NEVER sum SEK and DKK together!) -->
    <div class="grid grid-cols-1 sm:grid-cols-2 gap-3.5">
      <div class="bg-white border border-[#e7e8e0] rounded-2xl p-4">
        <div class="text-xs text-[#8a8d82]">Bekräftad försäljning · Sverige (SEK)</div>
        <div class="text-2xl font-bold mt-1">{{ report.sales_totals_by_currency.SEK }} SEK</div>
        <div class="text-[11px] text-[#6b6e65] mt-0.5">{{ report.sales_counts_by_currency.SEK }} order/avstämningar (senaste revision, exkl. tester &amp; byten)</div>
      </div>
      <div class="bg-white border border-[#e7e8e0] rounded-2xl p-4">
        <div class="text-xs text-[#8a8d82]">Bekräftad försäljning · Danmark (DKK)</div>
        <div class="text-2xl font-bold mt-1">{{ report.sales_totals_by_currency.DKK }} DKK</div>
        <div class="text-[11px] text-[#6b6e65] mt-0.5">{{ report.sales_counts_by_currency.DKK }} order/avstämningar (senaste revision, exkl. tester &amp; byten)</div>
      </div>
    </div>

    <!-- Tabs + Filters + Saved Views -->
    <div class="bg-white border border-[#e7e8e0] rounded-2xl p-4 space-y-3">
      <div class="flex flex-wrap gap-2">
        <button
          v-for="t in TABS"
          :key="t.id"
          type="button"
          @click="reportTab = t.id; loadReport()"
          :class="['px-3 py-1.5 rounded-lg text-xs font-medium', reportTab === t.id ? 'bg-[#1c1e1a] text-white' : 'bg-[#f5f5f2] text-[#4a4d45]']"
        >
          {{ t.label }}
        </button>
      </div>

      <div class="grid grid-cols-1 sm:grid-cols-5 gap-2 text-xs">
        <input v-model="filters.search" placeholder="Sök referens eller butik…" class="sm:col-span-2 rounded-lg border border-[#e5e6df] px-3 py-1.5 text-sm" @input="loadReport" />
        <input v-model="filters.date_from" type="date" class="rounded-lg border border-[#e5e6df] px-2.5 py-1.5 text-sm" @change="loadReport" />
        <input v-model="filters.date_to" type="date" class="rounded-lg border border-[#e5e6df] px-2.5 py-1.5 text-sm" @change="loadReport" />
        <select v-model="filters.country" class="rounded-lg border border-[#e5e6df] px-2.5 py-1.5 text-sm" @change="loadReport">
          <option value="">Alla länder</option>
          <option value="Sweden">Sverige</option>
          <option value="Denmark">Danmark</option>
        </select>
      </div>

      <!-- Saved Views Bar -->
      <div class="flex flex-wrap items-center justify-between gap-2 pt-2 border-t border-[#f1f1eb] text-xs">
        <div class="flex flex-wrap items-center gap-1.5">
          <span class="text-[#8a8d82]">Mina sparade vyer:</span>
          <button
            v-for="v in savedViews"
            :key="v.name"
            type="button"
            class="px-2.5 py-1 rounded-lg border border-[#e5e6df] hover:border-[#b5c935]"
            @click="applySavedView(v)"
          >
            {{ v.view_name }}
          </button>
          <span v-if="!savedViews.length" class="text-[#9b9e93]">Inga ännu</span>
        </div>
        <div class="flex items-center gap-1.5">
          <input v-model="saveViewName" placeholder="Namn på ny vy…" class="rounded-lg border border-[#e5e6df] px-2.5 py-1 text-xs" />
          <Button size="sm" variant="subtle" @click="saveCurrentView">Spara vy</Button>
        </div>
      </div>

      <!-- Column Picker & Order Editor -->
      <div v-if="showColPicker" class="p-3 rounded-xl bg-[#f8f8f5] border border-[#ecece6] space-y-2 text-xs">
        <div class="font-semibold">Välj och ordna kolumner (gäller även Excel-export):</div>
        <div class="flex flex-wrap gap-2">
          <label v-for="c in report.available_columns" :key="c.key" class="inline-flex items-center gap-1 px-2 py-1 rounded bg-white border border-[#e5e6df]">
            <input type="checkbox" :checked="selectedColumns.includes(c.key)" @change="toggleColumn(c.key)" />
            <span>{{ c.label }}</span>
          </label>
        </div>
        <div class="flex flex-wrap gap-1.5 pt-1">
          <div v-for="(key, idx) in selectedColumns" :key="key" class="inline-flex items-center gap-1 px-2 py-1 rounded-lg bg-[#f3f6df] border border-[#dce4a8]">
            <span>{{ idx + 1 }}. {{ colLabel(key) }}</span>
            <button type="button" @click="moveColumn(idx, -1)">←</button>
            <button type="button" @click="moveColumn(idx, 1)">→</button>
          </div>
        </div>
      </div>
    </div>

    <!-- Report Table -->
    <div class="bg-white border border-[#e7e8e0] rounded-2xl p-4 overflow-x-auto">
      <div v-if="loading" class="text-sm text-[#6b6e65] py-4">Laddar rader…</div>
      <div v-else-if="!report.rows.length" class="text-sm text-[#6b6e65] py-4">Inga dokument matchar filtret.</div>
      <table v-else class="w-full text-xs text-left border-collapse">
        <thead>
          <tr class="border-b border-[#eeeee8] text-[#8a8d82]">
            <th v-for="col in selectedColumns" :key="col" class="py-2.5 pr-3 font-medium whitespace-nowrap">
              {{ colLabel(col) }}
            </th>
          </tr>
        </thead>
        <tbody class="divide-y divide-[#f1f1eb]">
          <tr v-for="row in report.rows" :key="row.source_name">
            <td v-for="col in selectedColumns" :key="col" class="py-2.5 pr-3 whitespace-nowrap">
              <Badge v-if="col === 'payment_status' || col === 'delivery_status'" theme="gray" variant="subtle">{{ row[col] }}</Badge>
              <span v-else>{{ row[col] }}</span>
            </td>
          </tr>
        </tbody>
      </table>
    </div>
  </div>
</template>