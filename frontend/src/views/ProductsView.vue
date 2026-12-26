<script setup>
import { computed, onMounted, reactive, ref } from "vue";
import { Badge, Button } from "frappe-ui";
import { callCrmApi, makeIdempotencyKey } from "../lib/api";
import { hasPerm } from "../lib/context";

const activeTab = ref("products");
const products = ref([]);
const presets = ref([]);
const templates = ref([]);
const loading = ref(true);
const search = ref("");
const category = ref("");
const notice = ref("");
const errorMsg = ref("");

// Single product modal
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

// Atomic Bulk Editor (View 47)
const selectedCodes = ref([]);
const bulkMode = ref(false);
const bulkRows = ref([]);

// Barcode scanner lookup modal (View 36)
const showScannerModal = ref(false);
const scanCode = ref("");
const scanResult = ref(null);

// Preset version history modal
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

const filteredProducts = computed(() => {
  const q = search.value.trim().toLowerCase();
  return products.value.filter((p) => {
    if (category.value && p.custom_type !== category.value) return false;
    if (!q) return true;
    return (
      String(p.item_code || "").toLowerCase().includes(q) ||
      String(p.item_name || "").toLowerCase().includes(q) ||
      String(p.barcode || "").toLowerCase().includes(q)
    );
  });
});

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
  <div class="space-y-4">
    <div class="flex flex-wrap items-end justify-between gap-3">
      <div>
        <div class="text-xs font-semibold uppercase tracking-wider text-[#6b6e65]">Katalog, ställ &amp; priser</div>
        <h1 class="text-2xl font-bold tracking-tight">Produkter &amp; priser.</h1>
      </div>
      <div class="flex flex-wrap gap-2">
        <Button variant="subtle" @click="showScannerModal = true">Testa streckkod</Button>
        <Button
          v-if="activeTab === 'products' && selectedCodes.length && hasPerm('can_edit_products_prices_presets')"
          variant="subtle"
          @click="startBulkEdit"
        >
          Massredigera ({{ selectedCodes.length }})
        </Button>
        <button
          v-if="activeTab === 'products' && hasPerm('can_edit_products_prices_presets')"
          type="button"
          class="px-4 py-2 rounded-lg bg-[#1c1e1a] text-white text-sm font-medium"
          @click="openProductModal()"
        >
          + Ny produkt
        </button>
      </div>
    </div>

    <div class="flex gap-2">
      <button
        v-for="tab in [
          { id: 'products', label: `Produkter (${products.length})` },
          { id: 'presets', label: `Förvalda ställ (${presets.length})` },
          { id: 'templates', label: `Ställmallar (${templates.length})` },
        ]"
        :key="tab.id"
        type="button"
        @click="activeTab = tab.id"
        :class="['px-3.5 py-1.5 rounded-lg text-sm font-medium', activeTab === tab.id ? 'bg-[#1c1e1a] text-white' : 'bg-white border border-[#e5e6df]']"
      >
        {{ tab.label }}
      </button>
    </div>

    <div v-if="notice" class="bg-[#f3f6df] border border-[#dce4a8] text-xs px-3 py-2 rounded-lg">{{ notice }}</div>
    <div v-if="errorMsg" class="bg-red-50 border border-red-200 text-red-700 text-xs px-3 py-2 rounded-lg whitespace-pre-line">{{ errorMsg }}</div>

    <!-- TAB 1: PRODUCTS -->
    <div v-if="activeTab === 'products'" class="bg-white border border-[#e5e6df] rounded-xl p-4 space-y-4">
      <div class="flex flex-wrap gap-2.5">
        <input v-model="search" type="search" placeholder="Sök kod, namn eller streckkod…" class="flex-1 min-w-[200px] rounded-lg border border-[#e5e6df] px-3 py-1.5 text-sm" />
        <select v-model="category" class="rounded-lg border border-[#e5e6df] px-3 py-1.5 text-sm">
          <option value="">Alla kategorier</option>
          <option value="Pocket">Pocket</option>
          <option value="Mini">Mini</option>
        </select>
      </div>

      <!-- Inline Atomic Bulk Editor -->
      <div v-if="bulkMode" class="bg-[#f8f8f5] border border-[#dce4a8] rounded-xl p-4 space-y-3">
        <div class="flex items-center justify-between">
          <div class="font-semibold text-sm">Atomär massredigering ({{ bulkRows.length }} valda produkter)</div>
          <div class="flex gap-2">
            <Button size="sm" variant="subtle" @click="bulkMode = false">Avbryt</Button>
            <button type="button" class="px-3 py-1.5 rounded-lg bg-[#1c1e1a] text-white text-xs font-medium" @click="commitBulkEdit">
              Spara alla ändringar
            </button>
          </div>
        </div>
        <div class="overflow-x-auto">
          <table class="w-full text-xs text-left">
            <thead>
              <tr class="text-[#6b6e65] border-b border-[#e5e6df]">
                <th class="py-1.5 pr-2">Kod</th>
                <th class="py-1.5 pr-2">Serie</th>
                <th class="py-1.5 pr-2">Streckkod</th>
                <th class="py-1.5 pr-2">SEK</th>
                <th class="py-1.5">DKK</th>
              </tr>
            </thead>
            <tbody class="divide-y divide-[#efefe9]">
              <tr v-for="r in bulkRows" :key="r.item_code">
                <td class="py-1.5 pr-2 font-medium">{{ r.item_code }}</td>
                <td class="py-1.5 pr-2">
                  <select v-model="r.custom_range" class="rounded border border-[#e5e6df] px-2 py-1">
                    <option value="Standard">Standard</option>
                    <option value="Niche">Niche</option>
                  </select>
                </td>
                <td class="py-1.5 pr-2"><input v-model="r.barcode" class="rounded border border-[#e5e6df] px-2 py-1 w-36" /></td>
                <td class="py-1.5 pr-2"><input v-model.number="r.price_sek" type="number" class="rounded border border-[#e5e6df] px-2 py-1 w-20" /></td>
                <td class="py-1.5"><input v-model.number="r.price_dkk" type="number" class="rounded border border-[#e5e6df] px-2 py-1 w-20" /></td>
              </tr>
            </tbody>
          </table>
        </div>
      </div>

      <div class="overflow-x-auto">
        <table class="w-full text-sm text-left">
          <thead class="text-xs uppercase text-[#6b6e65] border-b border-[#e5e6df]">
            <tr>
              <th class="py-2 pr-2 w-8"></th>
              <th class="py-2 pr-3">Artikel</th>
              <th class="py-2 pr-3">Kategori / Serie</th>
              <th class="py-2 pr-3">Streckkod</th>
              <th class="py-2 pr-3 text-right">SEK</th>
              <th class="py-2 pr-3 text-right">DKK</th>
              <th class="py-2 text-right">Åtgärd</th>
            </tr>
          </thead>
          <tbody class="divide-y divide-[#efefe9]">
            <tr v-if="loading"><td colspan="7" class="py-6 text-center text-[#6b6e65]">Laddar produkter…</td></tr>
            <tr v-for="p in filteredProducts" :key="p.item_code" class="hover:bg-[#f8f8f5]">
              <td class="py-2 pr-2">
                <input type="checkbox" :value="p.item_code" v-model="selectedCodes" />
              </td>
              <td class="py-2 pr-3">
                <div class="font-medium">{{ p.item_code }}</div>
                <div class="text-xs text-[#6b6e65]">{{ p.item_name }}</div>
              </td>
              <td class="py-2 pr-3 text-xs">{{ p.custom_type }} · {{ p.custom_range || "Standard" }}</td>
              <td class="py-2 pr-3 text-xs font-mono">{{ p.barcode || "—" }}</td>
              <td class="py-2 pr-3 text-right font-medium">{{ p.price_sek }} kr</td>
              <td class="py-2 pr-3 text-right font-medium">{{ p.price_dkk }} kr</td>
              <td class="py-2 text-right">
                <Button v-if="hasPerm('can_edit_products_prices_presets')" size="sm" variant="subtle" @click="openProductModal(p)">
                  Redigera
                </Button>
              </td>
            </tr>
          </tbody>
        </table>
      </div>
    </div>

    <!-- TAB 2: PRESETS -->
    <div v-else-if="activeTab === 'presets'" class="grid grid-cols-1 md:grid-cols-2 gap-4">
      <div v-for="pr in presets" :key="pr.name" class="bg-white border border-[#e5e6df] rounded-xl p-4 space-y-2.5">
        <div class="flex items-start justify-between gap-2">
          <div>
            <div class="font-semibold">{{ pr.preset_name }}</div>
            <div class="text-xs text-[#6b6e65]">{{ pr.container_template }} · {{ pr.available_for }}</div>
          </div>
          <Badge theme="gray" variant="subtle">{{ pr.custom_current_barcode || "Ej versionerad" }}</Badge>
        </div>
        <div class="text-xs text-[#4a4d45] flex justify-between">
          <span>SEK: <strong>{{ pr.custom_price }} kr</strong> · DKK: <strong>{{ pr.custom_price_dkk }} kr</strong></span>
          <span>{{ (pr.preset_items || []).length }} fack</span>
        </div>
        <div class="flex justify-end pt-1">
          <Button size="sm" variant="subtle" @click="openPresetHistory(pr)">Streckkodshistorik</Button>
        </div>
      </div>
    </div>

    <!-- TAB 3: STAND TEMPLATES -->
    <div v-else class="grid grid-cols-1 md:grid-cols-2 gap-4">
      <div v-for="tpl in templates" :key="tpl.name" class="bg-white border border-[#e5e6df] rounded-xl p-4 space-y-3 text-sm">
        <div class="flex items-center justify-between">
          <div>
            <div class="font-semibold">{{ tpl.template_name }}</div>
            <div class="text-xs text-[#6b6e65]">
              {{ tpl.item_type }} · {{ tpl.slots }} fack × {{ tpl.slot_size }} = <strong>{{ tpl.total_capacity }} st totalt</strong>
            </div>
          </div>
          <Badge theme="gray" variant="subtle">{{ tpl.available_for }}</Badge>
        </div>
        <div class="grid grid-cols-2 gap-2 text-xs">
          <label>
            <span class="text-[#6b6e65]">Säljbara st</span>
            <input v-model.number="tpl.custom_saleable_qty" type="number" class="mt-1 w-full rounded border border-[#e5e6df] px-2 py-1" />
          </label>
          <label>
            <span class="text-[#6b6e65]">Testare st</span>
            <input v-model.number="tpl.custom_tester_qty" type="number" class="mt-1 w-full rounded border border-[#e5e6df] px-2 py-1" />
          </label>
          <label>
            <span class="text-[#6b6e65]">Ställvärde SEK</span>
            <input v-model.number="tpl.custom_stand_value_sek" type="number" class="mt-1 w-full rounded border border-[#e5e6df] px-2 py-1" />
          </label>
          <label>
            <span class="text-[#6b6e65]">Ställvärde DKK</span>
            <input v-model.number="tpl.custom_stand_value_dkk" type="number" class="mt-1 w-full rounded border border-[#e5e6df] px-2 py-1" />
          </label>
        </div>
        <div class="flex justify-end">
          <Button v-if="hasPerm('can_edit_products_prices_presets')" size="sm" variant="solid" @click="saveTemplate(tpl)">
            Spara mall
          </Button>
        </div>
      </div>
    </div>

    <!-- Modal: Single Product Editor -->
    <div v-if="showProductModal" class="fixed inset-0 bg-black/40 z-50 flex items-center justify-center p-4">
      <div class="bg-white rounded-2xl max-w-md w-full p-6 space-y-3 text-sm">
        <h2 class="text-lg font-bold">Produktredigerare</h2>
        <input v-model="productForm.item_code" placeholder="Artikelkod *" class="w-full rounded-lg border border-[#e5e6df] px-3 py-1.5" />
        <input v-model="productForm.item_name" placeholder="Produktnamn *" class="w-full rounded-lg border border-[#e5e6df] px-3 py-1.5" />
        <div class="grid grid-cols-2 gap-2">
          <select v-model="productForm.custom_type" class="rounded-lg border border-[#e5e6df] px-3 py-1.5">
            <option value="Pocket">Pocket</option>
            <option value="Mini">Mini</option>
          </select>
          <select v-model="productForm.custom_range" class="rounded-lg border border-[#e5e6df] px-3 py-1.5">
            <option value="Standard">Standard</option>
            <option value="Niche">Niche</option>
          </select>
        </div>
        <input v-model="productForm.barcode" placeholder="Unik streckkod (EAN)" class="w-full rounded-lg border border-[#e5e6df] px-3 py-1.5" />
        <div class="grid grid-cols-2 gap-2">
          <label class="text-xs">
            Pris SEK (oberoende)
            <input v-model.number="productForm.price_sek" type="number" class="mt-1 w-full rounded-lg border border-[#e5e6df] px-3 py-1.5 text-sm" />
          </label>
          <label class="text-xs">
            Pris DKK (oberoende)
            <input v-model.number="productForm.price_dkk" type="number" class="mt-1 w-full rounded-lg border border-[#e5e6df] px-3 py-1.5 text-sm" />
          </label>
        </div>
        <div class="flex justify-end gap-2 pt-2">
          <Button variant="subtle" @click="showProductModal = false">Avbryt</Button>
          <button type="button" class="px-4 py-2 rounded-lg bg-[#1c1e1a] text-white text-sm font-medium" @click="submitProduct">
            Spara produkt
          </button>
        </div>
      </div>
    </div>

    <!-- Modal: Barcode Lookup Tester -->
    <div v-if="showScannerModal" class="fixed inset-0 bg-black/40 z-50 flex items-center justify-center p-4">
      <div class="bg-white rounded-2xl max-w-md w-full p-6 space-y-3 text-sm">
        <div class="flex items-center justify-between">
          <h2 class="text-lg font-bold">Handskanner / streckkodssökning</h2>
          <button type="button" class="text-xs text-[#6b6e65]" @click="showScannerModal = false">Stäng</button>
        </div>
        <div class="flex gap-2">
          <input v-model="scanCode" placeholder="Skanna eller skriv kod (t.ex. MP-STAND-000001)" class="flex-1 rounded-lg border border-[#e5e6df] px-3 py-1.5" @keyup.enter="runBarcodeLookup" />
          <Button variant="solid" @click="runBarcodeLookup">Sök</Button>
        </div>
        <pre v-if="scanResult" class="bg-[#f8f8f5] border border-[#e5e6df] rounded-lg p-3 text-xs overflow-auto max-h-60">{{ JSON.stringify(scanResult, null, 2) }}</pre>
      </div>
    </div>

    <!-- Modal: Preset Permanent Barcode History -->
    <div v-if="historyPreset" class="fixed inset-0 bg-black/40 z-50 flex items-center justify-center p-4">
      <div class="bg-white rounded-2xl max-w-lg w-full p-6 space-y-3 text-sm">
        <div class="flex items-center justify-between">
          <h2 class="text-lg font-bold">Permanenta versioner — {{ historyPreset.preset_name }}</h2>
          <button type="button" class="text-xs text-[#6b6e65]" @click="historyPreset = null">Stäng</button>
        </div>
        <div v-if="!presetHistory.length" class="text-xs text-[#6b6e65]">Inga versioner skapade ännu.</div>
        <ul v-else class="divide-y divide-[#efefe9]">
          <li v-for="v in presetHistory" :key="v.name" class="py-2 flex items-center justify-between text-xs">
            <div>
              <div class="font-mono font-semibold">{{ v.config_barcode }} (v{{ v.version_number }})</div>
              <div class="text-[#6b6e65]">{{ v.container_template }} · SEK {{ v.price_sek }} / DKK {{ v.price_dkk }}</div>
            </div>
            <Badge :theme="v.is_current ? 'green' : 'gray'" variant="subtle">
              {{ v.is_current ? "Aktiv" : "Historisk (bevarad)" }}
            </Badge>
          </li>
        </ul>
      </div>
    </div>
  </div>
</template>
