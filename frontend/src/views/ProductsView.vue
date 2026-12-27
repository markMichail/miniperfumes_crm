<script setup>
import { computed, onMounted, reactive, ref } from "vue";
import PageHeader from "../components/PageHeader.vue";
import StatusPill from "../components/StatusPill.vue";
import { callCrmApi, makeIdempotencyKey } from "../lib/api";
import { hasPerm } from "../lib/context";

const activeTab = ref("products");
const products = ref([]);
const presets = ref([]);
const templates = ref([]);
const loading = ref(true);
const search = ref("");
const category = ref("");
const statusFilter = ref("active");
const notice = ref("");
const errorMsg = ref("");

const showProductModal = ref(false);
const productForm = reactive({
  item_code: "",
  item_name: "",
  custom_type: "Pocket",
  custom_range: "Standard",
  custom_box_qty: 24,
  barcode: "",
  price_sek: 45,
  price_dkk: 32,
  is_active: true,
});

const selectedCodes = ref([]);
const bulkMode = ref(false);
const bulkRows = ref([]);

const showScannerModal = ref(false);
const scanCode = ref("");
const scanResult = ref(null);

const historyPreset = ref(null);
const presetHistory = ref([]);

async function loadAll() {
  loading.value = true;
  errorMsg.value = "";
  try {
    const [p, t, pr] = await Promise.all([
      callCrmApi("miniperfumes_crm.api.products.list_products", { include_inactive: 1 }, { httpMethod: "GET" }),
      callCrmApi("miniperfumes_crm.api.presets.list_stand_templates", {}, { httpMethod: "GET" }),
      callCrmApi("miniperfumes_crm.api.presets.list_presets", { include_inactive: 1 }, { httpMethod: "GET" }),
    ]);
    products.value = p || [];
    templates.value = t || [];
    presets.value = pr || [];
  } catch (err) {
    errorMsg.value = err?.message || "Kunde inte hämta katalogdata.";
  } finally {
    loading.value = false;
  }
}

const activeProductsCount = computed(() => products.value.filter((p) => p.is_active).length);

const filteredProducts = computed(() => {
  const q = search.value.trim().toLowerCase();
  return products.value.filter((p) => {
    if (statusFilter.value === "active" && !p.is_active) return false;
    if (category.value === "Niche") {
      if ((p.custom_range || "Standard") !== "Niche") return false;
    } else if (category.value && p.custom_type !== category.value) {
      return false;
    }
    if (!q) return true;
    return (
      String(p.item_code || "").toLowerCase().includes(q) ||
      String(p.item_name || "").toLowerCase().includes(q) ||
      String(p.barcode || "").toLowerCase().includes(q)
    );
  });
});

function toggleSelectAllFiltered() {
  if (selectedCodes.value.length === filteredProducts.value.length) {
    selectedCodes.value = [];
  } else {
    selectedCodes.value = filteredProducts.value.map((p) => p.item_code);
  }
}

function openProductModal(row = null) {
  if (row) {
    Object.assign(productForm, {
      item_code: row.item_code,
      item_name: row.item_name,
      custom_type: row.custom_type || "Pocket",
      custom_range: row.custom_range || "Standard",
      custom_box_qty: Number(row.custom_box_qty || 0),
      barcode: row.barcode || "",
      price_sek: Number(row.price_sek || 0),
      price_dkk: Number(row.price_dkk || 0),
      is_active: Boolean(row.is_active),
    });
  } else {
    Object.assign(productForm, {
      item_code: "",
      item_name: "",
      custom_type: "Pocket",
      custom_range: "Standard",
      custom_box_qty: 24,
      barcode: "",
      price_sek: 45,
      price_dkk: 32,
      is_active: true,
    });
  }
  showProductModal.value = true;
}

async function submitProduct() {
  errorMsg.value = "";
  notice.value = "";
  try {
    await callCrmApi("miniperfumes_crm.api.products.save_product", {
      product_data: {
        ...productForm,
        is_active: productForm.is_active ? 1 : 0,
      },
      idempotency_key: makeIdempotencyKey("prod"),
    });
    showProductModal.value = false;
    notice.value = `Produkt ${productForm.item_code} sparad.`;
    await loadAll();
  } catch (err) {
    errorMsg.value = err?.message || "Kunde inte spara produkt.";
  }
}

function startBulkEdit() {
  bulkRows.value = products.value
    .filter((p) => selectedCodes.value.includes(p.item_code))
    .map((p) => ({
      item_code: p.item_code,
      item_name: p.item_name,
      custom_range: p.custom_range || "Standard",
      barcode: p.barcode || "",
      price_sek: Number(p.price_sek || 0),
      price_dkk: Number(p.price_dkk || 0),
      expected_modified: p.modified,
    }));
  bulkMode.value = true;
}

async function commitBulkEdit() {
  errorMsg.value = "";
  notice.value = "";
  try {
    const res = await callCrmApi("miniperfumes_crm.api.products.bulk_update_products", {
      rows: bulkRows.value,
      idempotency_key: makeIdempotencyKey("bulk"),
    });
    bulkMode.value = false;
    selectedCodes.value = [];
    notice.value = `Massredigering sparad atomärt (${res.updated_count} produkter).`;
    await loadAll();
  } catch (err) {
    errorMsg.value = err?.message || "Massredigering avvisades (inga rader sparades).";
  }
}

async function saveTemplate(tpl) {
  errorMsg.value = "";
  notice.value = "";
  try {
    await callCrmApi("miniperfumes_crm.api.presets.update_stand_template", {
      template_name: tpl.name,
      updates: {
        custom_saleable_qty: Number(tpl.custom_saleable_qty || 0),
        custom_tester_qty: Number(tpl.custom_tester_qty || 0),
        custom_stand_value_sek: Number(tpl.custom_stand_value_sek || 0),
        custom_stand_value_dkk: Number(tpl.custom_stand_value_dkk || 0),
      },
    });
    notice.value = `Ställmall ${tpl.name} uppdaterad.`;
    await loadAll();
  } catch (err) {
    errorMsg.value = err?.message || "Kunde inte uppdatera ställmall.";
  }
}

async function openPresetHistory(preset) {
  historyPreset.value = preset;
  try {
    presetHistory.value = await callCrmApi(
      "miniperfumes_crm.api.presets.get_preset_version_history",
      { order_preset: preset.name },
      { httpMethod: "GET" }
    );
  } catch {
    presetHistory.value = [];
  }
}

async function runBarcodeLookup() {
  if (!scanCode.value.trim()) return;
  try {
    scanResult.value = await callCrmApi(
      "miniperfumes_crm.api.presets.resolve_barcode_api",
      { barcode: scanCode.value.trim() },
      { httpMethod: "GET" }
    );
  } catch (err) {
    scanResult.value = { found: false, error: err?.message };
  }
}

onMounted(loadAll);
</script>

<template>
  <!-- 1-to-1 DESIGNFÖRSLAG 10 · 19 Produkter & priser (PDF p. 31) -->
  <div class="space-y-6">
    <PageHeader
      eyebrow="Ditt sortiment, dina förval"
      title="Produkter & priser"
      subtitle="Ändra priser, välj dofter och förbered ställen inför nästa säljdag."
    >
      <template #actions>
        <button type="button" class="mp-btn-secondary" @click="showScannerModal = true">Testa streckkod</button>
        <button
          v-if="activeTab === 'products' && hasPerm('can_edit_products_prices_presets')"
          type="button"
          class="mp-btn-primary"
          @click="openProductModal()"
        >
          + Ny produkt
        </button>
      </template>
    </PageHeader>

    <!-- Horizontal Summary Strip Bar matching PDF p. 31 -->
    <div class="mp-card px-6 py-4 flex flex-wrap items-center justify-between gap-4 text-[13.5px]">
      <div class="flex flex-wrap items-center gap-6 divide-x divide-[#efefe9]">
        <div>
          <span class="text-[#8b8e83] mr-2">Produkter</span>
          <strong class="text-[#111827] tabular-nums">{{ activeProductsCount }} aktiva</strong>
        </div>
        <div class="pl-6">
          <span class="text-[#8b8e83] mr-2">Förvalda ställ</span>
          <strong class="text-[#111827] tabular-nums">{{ presets.length }} förval</strong>
        </div>
        <div class="pl-6">
          <span class="text-[#8b8e83] mr-2">Prislistor</span>
          <strong class="text-[#111827]">SEK &amp; DKK</strong>
        </div>
      </div>
      <span class="text-[12px] text-[#8b8e83]">Prisändringar gäller endast nya dokument · historiska order förblir låsta</span>
    </div>

    <!-- Soft Lime Pill Tabs -->
    <div class="flex flex-wrap gap-2">
      <button
        v-for="tab in [
          { id: 'products', label: 'Produkter' },
          { id: 'presets', label: 'Förvalda ställ' },
          { id: 'templates', label: 'Ställmallar' },
        ]"
        :key="tab.id"
        type="button"
        @click="activeTab = tab.id"
        :class="['mp-tab-pill', activeTab === tab.id ? 'mp-tab-pill-active' : 'mp-tab-pill-idle']"
      >
        {{ tab.label }}
      </button>
    </div>

    <div v-if="notice" class="bg-[#f2f6dc] border border-[#dce4a8] text-[#3f4a14] text-[13px] px-4 py-3 rounded-xl">{{ notice }}</div>
    <div v-if="errorMsg" class="bg-red-50 border border-red-200 text-red-700 text-[13px] px-4 py-3 rounded-xl whitespace-pre-line">{{ errorMsg }}</div>

    <!-- TAB 1: PRODUCTS -->
    <div v-if="activeTab === 'products'" class="mp-card overflow-hidden">
      <!-- Filter Toolbar -->
      <div class="p-5 space-y-3.5 border-b border-[#f0f0eb]">
        <div class="flex flex-wrap items-center gap-3">
          <input v-model="search" type="search" placeholder="Sök kod, doftnamn eller streckkod…" class="mp-input flex-1 min-w-[220px]" />
          <select v-model="statusFilter" class="mp-input w-44">
            <option value="active">Visa: Aktiva</option>
            <option value="all">Visa: Alla</option>
          </select>
        </div>

        <div class="flex flex-wrap items-center justify-between gap-2">
          <div class="flex flex-wrap gap-1.5">
            <button
              v-for="cat in [
                { val: '', label: 'Alla' },
                { val: 'Pocket', label: 'Pocket' },
                { val: 'Mini', label: 'Mini' },
                { val: 'Niche', label: 'Niche' },
              ]"
              :key="cat.label"
              type="button"
              @click="category = cat.val"
              :class="['px-3.5 py-1.5 rounded-xl text-[12.5px] font-medium transition-colors', category === cat.val ? 'bg-[#eff4cf] text-[#111827] font-semibold' : 'text-[#64685d] hover:bg-[#f5f5f2]']"
            >
              {{ cat.label }}
            </button>
          </div>
          <span class="text-[12px] text-[#8b8e83]">{{ filteredProducts.length }} träffar</span>
        </div>
      </div>

      <!-- Pale Sage Selection / Bulk Edit Bar (PDF p. 31) -->
      <div class="bg-[#f4f6e9] border-b border-[#e5eac6] px-5 py-3 flex flex-wrap items-center justify-between gap-3 text-[13px]">
        <label class="inline-flex items-center gap-2.5 cursor-pointer font-medium text-[#3f4a14]">
          <input
            type="checkbox"
            class="w-4 h-4 rounded accent-[#111827]"
            :checked="filteredProducts.length > 0 && selectedCodes.length === filteredProducts.length"
            @change="toggleSelectAllFiltered"
          />
          <span>{{ selectedCodes.length ? `${selectedCodes.length} valda` : `Markera alla ${filteredProducts.length} träffar` }}</span>
        </label>
        <button
          v-if="hasPerm('can_edit_products_prices_presets')"
          type="button"
          :disabled="!selectedCodes.length"
          class="mp-btn-sm disabled:opacity-40"
          @click="startBulkEdit"
        >
          Massredigera ({{ selectedCodes.length }})
        </button>
      </div>

      <!-- Inline Atomic Bulk Editor -->
      <div v-if="bulkMode" class="p-5 bg-[#fafaf6] border-b border-[#e5eac6] space-y-3">
        <div class="flex items-center justify-between">
          <div class="font-semibold text-[14px]">Atomär massredigering ({{ bulkRows.length }} valda produkter)</div>
          <div class="flex gap-2">
            <button type="button" class="mp-btn-sm" @click="bulkMode = false">Avbryt</button>
            <button type="button" class="mp-btn-primary py-1.5 text-xs" @click="commitBulkEdit">Spara alla ändringar</button>
          </div>
        </div>
        <div class="overflow-x-auto">
          <table class="w-full text-[12.5px] text-left">
            <thead>
              <tr class="text-[#8b8e83] border-b border-[#e8e8e2]">
                <th class="py-2 pr-2">Kod</th>
                <th class="py-2 pr-2">Serie</th>
                <th class="py-2 pr-2">Streckkod</th>
                <th class="py-2 pr-2">SEK</th>
                <th class="py-2">DKK</th>
              </tr>
            </thead>
            <tbody class="divide-y divide-[#efefe9]">
              <tr v-for="r in bulkRows" :key="r.item_code">
                <td class="py-2 pr-2 font-semibold">{{ r.item_code }}</td>
                <td class="py-2 pr-2">
                  <select v-model="r.custom_range" class="mp-input h-9 text-xs">
                    <option value="Standard">Standard</option>
                    <option value="Niche">Niche</option>
                  </select>
                </td>
                <td class="py-2 pr-2"><input v-model="r.barcode" class="mp-input h-9 text-xs w-40" /></td>
                <td class="py-2 pr-2"><input v-model.number="r.price_sek" type="number" class="mp-input h-9 text-xs w-24" /></td>
                <td class="py-2"><input v-model.number="r.price_dkk" type="number" class="mp-input h-9 text-xs w-24" /></td>
              </tr>
            </tbody>
          </table>
        </div>
      </div>

      <!-- Product Table -->
      <div class="overflow-x-auto">
        <table class="w-full text-[13.5px] text-left border-collapse">
          <thead>
            <tr class="text-[11.5px] text-[#8b8e83] border-b border-[#efefe9]">
              <th class="py-3 pl-5 pr-2 w-8"></th>
              <th class="py-3 pr-3 font-medium">Produkt</th>
              <th class="py-3 pr-3 font-medium">Kategori / serie</th>
              <th class="py-3 pr-3 font-medium">Streckkod</th>
              <th class="py-3 pr-3 text-right font-medium">SEK</th>
              <th class="py-3 pr-3 text-right font-medium">DKK</th>
              <th class="py-3 pr-3 font-medium">Status</th>
              <th class="py-3 pr-5 text-right font-medium"></th>
            </tr>
          </thead>
          <tbody class="divide-y divide-[#f2f2ec]">
            <tr v-if="loading"><td colspan="8" class="py-8 text-center text-[#7c7f74]">Laddar produkter…</td></tr>
            <tr v-for="p in filteredProducts" :key="p.item_code" class="hover:bg-[#fafaf8]">
              <td class="py-3.5 pl-5 pr-2">
                <input type="checkbox" :value="p.item_code" v-model="selectedCodes" class="w-4 h-4 rounded accent-[#111827]" />
              </td>
              <td class="py-3.5 pr-3">
                <div class="font-semibold text-[#111827]">{{ p.item_code }}</div>
                <div class="text-[12px] text-[#7c7f74]">{{ p.item_name }}</div>
              </td>
              <td class="py-3.5 pr-3 text-[12.5px] text-[#5c6055]">{{ p.custom_type }} · {{ p.custom_range || "Standard" }}</td>
              <td class="py-3.5 pr-3 text-[12px] font-mono text-[#5c6055]">{{ p.barcode || "—" }}</td>
              <td class="py-3.5 pr-3 text-right font-semibold tabular-nums">{{ p.price_sek }} kr</td>
              <td class="py-3.5 pr-3 text-right font-semibold tabular-nums">{{ p.price_dkk }} kr</td>
              <td class="py-3.5 pr-3">
                <StatusPill :tone="p.is_active ? 'sage' : 'neutral'">{{ p.is_active ? "Aktiv" : "Inaktiv" }}</StatusPill>
              </td>
              <td class="py-3.5 pr-5 text-right">
                <button v-if="hasPerm('can_edit_products_prices_presets')" type="button" class="mp-btn-sm" @click="openProductModal(p)">
                  Redigera
                </button>
              </td>
            </tr>
          </tbody>
        </table>
      </div>
    </div>

    <!-- TAB 2: PRESETS -->
    <div v-else-if="activeTab === 'presets'" class="grid grid-cols-1 md:grid-cols-2 gap-4">
      <div v-for="pr in presets" :key="pr.name" class="mp-card p-5 space-y-3">
        <div class="flex items-start justify-between gap-2">
          <div>
            <div class="font-semibold text-[15px] text-[#111827]">{{ pr.preset_name }}</div>
            <div class="text-[12.5px] text-[#7c7f74]">{{ pr.container_template }} · {{ pr.available_for }}</div>
          </div>
          <StatusPill tone="sage">{{ pr.custom_current_barcode || "Ej versionerad" }}</StatusPill>
        </div>
        <div class="text-[13px] text-[#4f5249] flex justify-between pt-2 border-t border-[#f0f0eb]">
          <span class="tabular-nums">SEK: <strong>{{ pr.custom_price }} kr</strong> · DKK: <strong>{{ pr.custom_price_dkk }} kr</strong></span>
          <span>{{ (pr.preset_items || []).length }} fack</span>
        </div>
        <div class="flex justify-end">
          <button type="button" class="mp-btn-sm" @click="openPresetHistory(pr)">Streckkodshistorik</button>
        </div>
      </div>
    </div>

    <!-- TAB 3: STAND TEMPLATES -->
    <div v-else class="grid grid-cols-1 md:grid-cols-2 gap-4">
      <div v-for="tpl in templates" :key="tpl.name" class="mp-card p-5 space-y-4">
        <div class="flex items-center justify-between border-b border-[#f0f0eb] pb-3">
          <div>
            <div class="font-semibold text-[15px] text-[#111827]">{{ tpl.template_name }}</div>
            <div class="text-[12.5px] text-[#7c7f74]">
              {{ tpl.item_type }} · {{ tpl.slots }} fack × {{ tpl.slot_size }} = <strong>{{ tpl.total_capacity }} st totalt</strong>
            </div>
          </div>
          <StatusPill tone="neutral">{{ tpl.available_for }}</StatusPill>
        </div>
        <div class="grid grid-cols-2 gap-3">
          <div>
            <label class="mp-label">Säljbara st</label>
            <input v-model.number="tpl.custom_saleable_qty" type="number" class="mp-input h-10" />
          </div>
          <div>
            <label class="mp-label">Testare st</label>
            <input v-model.number="tpl.custom_tester_qty" type="number" class="mp-input h-10" />
          </div>
          <div>
            <label class="mp-label">Ställvärde SEK</label>
            <input v-model.number="tpl.custom_stand_value_sek" type="number" class="mp-input h-10" />
          </div>
          <div>
            <label class="mp-label">Ställvärde DKK</label>
            <input v-model.number="tpl.custom_stand_value_dkk" type="number" class="mp-input h-10" />
          </div>
        </div>
        <div class="flex justify-end">
          <button v-if="hasPerm('can_edit_products_prices_presets')" type="button" class="mp-btn-primary py-2 text-xs" @click="saveTemplate(tpl)">
            Spara mall
          </button>
        </div>
      </div>
    </div>

    <div class="mp-footer-strip">
      <span>MiniPerfumes.se · Produkter &amp; priser</span>
      <span>SEK och DKK anges separat · Ingen valutaväxling</span>
    </div>

    <!-- Modal: Single Product Editor -->
    <div v-if="showProductModal" class="fixed inset-0 bg-black/40 z-50 flex items-center justify-center p-4">
      <div class="bg-white rounded-2xl max-w-md w-full p-6 space-y-4">
        <h2 class="text-lg font-bold">Produktredigerare</h2>
        <input v-model="productForm.item_code" placeholder="Artikelkod *" class="mp-input" />
        <input v-model="productForm.item_name" placeholder="Produktnamn *" class="mp-input" />
        <div class="grid grid-cols-2 gap-3">
          <select v-model="productForm.custom_type" class="mp-input">
            <option value="Pocket">Pocket</option>
            <option value="Mini">Mini</option>
          </select>
          <select v-model="productForm.custom_range" class="mp-input">
            <option value="Standard">Standard</option>
            <option value="Niche">Niche</option>
          </select>
        </div>
        <input v-model="productForm.barcode" placeholder="Unik streckkod (EAN)" class="mp-input" />
        <div class="grid grid-cols-2 gap-3">
          <div>
            <label class="mp-label">Pris SEK (oberoende)</label>
            <input v-model.number="productForm.price_sek" type="number" class="mp-input" />
          </div>
          <div>
            <label class="mp-label">Pris DKK (oberoende)</label>
            <input v-model.number="productForm.price_dkk" type="number" class="mp-input" />
          </div>
        </div>
        <div class="flex justify-end gap-2 pt-2">
          <button type="button" class="mp-btn-secondary" @click="showProductModal = false">Avbryt</button>
          <button type="button" class="mp-btn-primary" @click="submitProduct">Spara produkt</button>
        </div>
      </div>
    </div>

    <!-- Modal: Barcode Tester -->
    <div v-if="showScannerModal" class="fixed inset-0 bg-black/40 z-50 flex items-center justify-center p-4">
      <div class="bg-white rounded-2xl max-w-md w-full p-6 space-y-4">
        <div class="flex items-center justify-between">
          <h2 class="text-lg font-bold">Handskanner / streckkodssökning</h2>
          <button type="button" class="mp-btn-sm" @click="showScannerModal = false">Stäng</button>
        </div>
        <div class="flex gap-2">
          <input v-model="scanCode" placeholder="Skanna eller skriv kod (t.ex. MP-STAND-000001)" class="mp-input flex-1" @keyup.enter="runBarcodeLookup" />
          <button type="button" class="mp-btn-primary" @click="runBarcodeLookup">Sök</button>
        </div>
        <pre v-if="scanResult" class="bg-[#fafaf8] border border-[#e8e8e2] rounded-xl p-3 text-xs overflow-auto max-h-60">{{ JSON.stringify(scanResult, null, 2) }}</pre>
      </div>
    </div>

    <!-- Modal: Preset History -->
    <div v-if="historyPreset" class="fixed inset-0 bg-black/40 z-50 flex items-center justify-center p-4">
      <div class="bg-white rounded-2xl max-w-lg w-full p-6 space-y-4">
        <div class="flex items-center justify-between border-b border-[#efefe9] pb-3">
          <h2 class="text-lg font-bold">Permanenta versioner — {{ historyPreset.preset_name }}</h2>
          <button type="button" class="mp-btn-sm" @click="historyPreset = null">Stäng</button>
        </div>
        <div v-if="!presetHistory.length" class="text-xs text-[#7c7f74]">Inga versioner skapade ännu.</div>
        <ul v-else class="divide-y divide-[#f2f2ec]">
          <li v-for="v in presetHistory" :key="v.name" class="py-3 flex items-center justify-between text-[13px]">
            <div>
              <div class="font-mono font-semibold text-[#111827]">{{ v.config_barcode }} (v{{ v.version_number }})</div>
              <div class="text-[12px] text-[#7c7f74]">{{ v.container_template }} · SEK {{ v.price_sek }} / DKK {{ v.price_dkk }}</div>
            </div>
            <StatusPill :tone="v.is_current ? 'sage' : 'neutral'">
              {{ v.is_current ? "Aktiv" : "Historisk (bevarad)" }}
            </StatusPill>
          </li>
        </ul>
      </div>
    </div>
  </div>
</template>
