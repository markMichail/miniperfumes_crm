<script setup>
import { computed, onMounted, reactive, ref, watch } from "vue";
import { useRoute } from "vue-router";
import { Badge, Button } from "frappe-ui";
import { callCrmApi } from "../lib/api";
import { crmState } from "../lib/context";
import { clearFormDraft, getFormDraft, saveFormDraft } from "../lib/drafts";

const route = useRoute();
const TABS = [
  { id: "trial", label: "Testorder" },
  { id: "sales", label: "Försäljningsorder" },
  { id: "settlement", label: "Testavstämning" },
  { id: "exchange", label: "Byte" },
];

const activeTab = ref(String(route.query.tab || "sales"));
const customers = ref([]);
const products = ref([]);
const presets = ref([]);
const selectedItemCode = ref("");
const addQty = ref(12);
const addTesters = ref(0);
const notice = ref("");
const savedDraftBanner = ref(null);

const draft = reactive({
  customer: String(route.query.shop || ""),
  currency: "SEK",
  trial_days: 30,
  delivery_method: "Levererat på plats",
  warehouse: "Main warehouse - LV",
  fixed_discount: 0,
  pct_discount: 0,
  comment: "",
  items: [],
});

const selectedShop = computed(() => customers.value.find((c) => c.name === draft.customer));

const totals = computed(() => {
  let pocketQty = 0;
  let miniQty = 0;
  let testers = 0;
  let gross = 0;
  for (const row of draft.items) {
    const qty = Number(row.qty || 0);
    const rate = Number(row.rate || 0);
    if (row.custom_type === "Pocket") pocketQty += qty;
    if (row.custom_type === "Mini") miniQty += qty;
    testers += Number(row.tester_qty || 0);
    gross += qty * rate;
  }
  // Rev. 21 p. 10: Deduct fixed amount FIRST, then apply percentage to remainder
  const afterFixed = Math.max(0, gross - Number(draft.fixed_discount || 0));
  const pctDisc = Math.round(afterFixed * (Number(draft.pct_discount || 0) / 100) * 100) / 100;
  const net = Math.round((afterFixed - pctDisc) * 100) / 100;
  return { pocketQty, miniQty, testers, gross: Math.round(gross * 100) / 100, pctDisc, net };
});

function loadTabDraft() {
  const existing = getFormDraft(activeTab.value);
  savedDraftBanner.value = existing;
}

function continueDraft() {
  if (!savedDraftBanner.value) return;
  Object.assign(draft, {
    customer: savedDraftBanner.value.customer || "",
    currency: savedDraftBanner.value.currency || "SEK",
    trial_days: savedDraftBanner.value.trial_days || 30,
    delivery_method: savedDraftBanner.value.delivery_method || "Levererat på plats",
    warehouse: savedDraftBanner.value.warehouse || "Main warehouse - LV",
    fixed_discount: Number(savedDraftBanner.value.fixed_discount || 0),
    pct_discount: Number(savedDraftBanner.value.pct_discount || 0),
    comment: savedDraftBanner.value.comment || "",
    items: Array.isArray(savedDraftBanner.value.items) ? [...savedDraftBanner.value.items] : [],
  });
  savedDraftBanner.value = null;
}

function startFreshDraft() {
  clearFormDraft(activeTab.value);
  draft.items = [];
  draft.fixed_discount = 0;
  draft.pct_discount = 0;
  draft.comment = "";
  savedDraftBanner.value = null;
}

function saveLocalDraft() {
  const label = TABS.find((t) => t.id === activeTab.value)?.label || activeTab.value;
  saveFormDraft(activeTab.value, { label, ...JSON.parse(JSON.stringify(draft)) });
  notice.value = "Utkast sparat lokalt på enheten (påverkar ej lager eller utskick).";
}

function addItemLine() {
  const prod = products.value.find((p) => p.item_code === selectedItemCode.value);
  if (!prod || addQty.value <= 0) return;
  const rate = draft.currency === "DKK" ? Number(prod.price_dkk || 0) : Number(prod.price_sek || 0);
  draft.items.push({
    item_code: prod.item_code,
    item_name: prod.item_name,
    custom_type: prod.custom_type,
    qty: Number(addQty.value),
    tester_qty: Number(addTesters.value || 0),
    rate,
  });
  saveLocalDraft();
}

function removeLine(idx) {
  draft.items.splice(idx, 1);
  saveLocalDraft();
}

async function loadMasterOptions() {
  const [c, p, pr] = await Promise.all([
    callCrmApi("miniperfumes_crm.api.customers.list_customers", { limit: 300 }, { httpMethod: "GET" }).catch(() => []),
    callCrmApi("miniperfumes_crm.api.products.list_products", {}, { httpMethod: "GET" }).catch(() => []),
    callCrmApi("miniperfumes_crm.api.presets.list_presets", {}, { httpMethod: "GET" }).catch(() => []),
  ]);
  customers.value = c || [];
  products.value = p || [];
  presets.value = pr || [];
}

watch(
  () => draft.customer,
  () => {
    const s = selectedShop.value;
    if (s) {
      draft.currency = s.territory === "Denmark" ? "DKK" : "SEK";
    }
  }
);

watch(activeTab, loadTabDraft);

onMounted(() => {
  loadMasterOptions();
  loadTabDraft();
});
</script>

<template>
  <div class="space-y-4">
    <div class="flex flex-wrap items-end justify-between gap-3">
      <div>
        <div class="text-xs font-semibold uppercase tracking-wider text-[#6b6e65]">Försäljning</div>
        <h1 class="text-2xl font-bold tracking-tight">
          {{ TABS.find((t) => t.id === activeTab)?.label }}
        </h1>
      </div>
      <div class="flex gap-2">
        <Button variant="subtle" @click="startFreshDraft">Tomt formulär</Button>
        <Button variant="subtle" @click="saveLocalDraft">Spara lokalt utkast</Button>
      </div>
    </div>

    <!-- 4 Form Tabs -->
    <div class="flex flex-wrap gap-2">
      <button
        v-for="tab in TABS"
        :key="tab.id"
        type="button"
        @click="activeTab = tab.id"
        :class="['px-3.5 py-1.5 rounded-lg text-sm font-medium', activeTab === tab.id ? 'bg-[#1c1e1a] text-white' : 'bg-white border border-[#e5e6df]']"
      >
        {{ tab.label }}
      </button>
    </div>

    <!-- Saved Draft Prompt (View 48) -->
    <div v-if="savedDraftBanner" class="bg-[#f3f6df] border border-[#dce4a8] rounded-xl p-4 flex flex-wrap items-center justify-between gap-2 text-sm">
      <div>
        <strong>Sparat utkast hittades</strong> för {{ savedDraftBanner.customer || "vald form" }} ({{ (savedDraftBanner.items || []).length }} rader).
      </div>
      <div class="flex gap-2">
        <Button size="sm" variant="subtle" @click="startFreshDraft">Börja nytt</Button>
        <Button size="sm" variant="solid" @click="continueDraft">Fortsätt utkast</Button>
      </div>
    </div>

    <div v-if="notice" class="bg-[#f3f6df] border border-[#dce4a8] text-xs px-3 py-2 rounded-lg">{{ notice }}</div>

    <!-- Two-Column DESIGNFÖRSLAG 10 Layout -->
    <div class="grid grid-cols-1 lg:grid-cols-12 gap-4 items-start">
      <div class="lg:col-span-8 space-y-4">
        <div class="bg-white border border-[#e5e6df] rounded-xl p-5 space-y-3 text-sm">
          <h2 class="font-semibold">1. Kund &amp; butik</h2>
          <div class="grid grid-cols-1 sm:grid-cols-2 gap-3">
            <label class="block">
              <span class="text-xs text-[#6b6e65]">Välj kund / butik *</span>
              <select v-model="draft.customer" class="mt-1 w-full rounded-lg border border-[#e5e6df] px-3 py-1.5">
                <option value="">Välj butik…</option>
                <option v-for="c in customers" :key="c.name" :value="c.name">
                  {{ c.custom_store_name || c.customer_name }} ({{ c.custom_city || c.territory }})
                </option>
              </select>
            </label>
            <label class="block">
              <span class="text-xs text-[#6b6e65]">Lager för utleverans</span>
              <select v-model="draft.warehouse" class="mt-1 w-full rounded-lg border border-[#e5e6df] px-3 py-1.5">
                <option v-for="loc in (crmState.locations.length ? crmState.locations : [{ name: 'Main warehouse - LV' }])" :key="loc.name" :value="loc.name">
                  {{ loc.name }}
                </option>
              </select>
            </label>
          </div>
          <div v-if="activeTab === 'trial'" class="flex items-center gap-2 text-xs pt-1">
            <span class="text-[#6b6e65]">Testperiod (startar vid signering):</span>
            <button
              v-for="d in (crmState.context?.settings?.allowed_trial_days || [30, 60])"
              :key="d"
              type="button"
              @click="draft.trial_days = d"
              :class="['px-2.5 py-1 rounded border', draft.trial_days === d ? 'bg-[#1c1e1a] text-white border-[#1c1e1a]' : 'border-[#e5e6df]']"
            >
              {{ d }} dagar
            </button>
          </div>
        </div>

        <div class="bg-white border border-[#e5e6df] rounded-xl p-5 space-y-3 text-sm">
          <h2 class="font-semibold">2. Produkter</h2>
          <div class="grid grid-cols-1 sm:grid-cols-12 gap-2">
            <select v-model="selectedItemCode" class="sm:col-span-6 rounded-lg border border-[#e5e6df] px-3 py-1.5">
              <option value="">Välj produkt…</option>
              <option v-for="p in products" :key="p.item_code" :value="p.item_code">
                {{ p.item_code }} — {{ p.item_name }} ({{ draft.currency === "DKK" ? p.price_dkk : p.price_sek }} {{ draft.currency }})
              </option>
            </select>
            <input v-model.number="addQty" type="number" min="1" placeholder="Antal" class="sm:col-span-2 rounded-lg border border-[#e5e6df] px-2.5 py-1.5" />
            <input v-model.number="addTesters" type="number" min="0" placeholder="Testare" class="sm:col-span-2 rounded-lg border border-[#e5e6df] px-2.5 py-1.5" />
            <button type="button" class="sm:col-span-2 px-3 py-1.5 rounded-lg bg-[#1c1e1a] text-white text-xs font-medium" @click="addItemLine">
              + Lägg till
            </button>
          </div>

          <div v-if="draft.items.length" class="divide-y divide-[#efefe9] pt-2">
            <div v-for="(row, idx) in draft.items" :key="idx" class="py-2 flex items-center justify-between gap-2 text-xs">
              <div>
                <div class="font-medium">{{ row.item_code }} · {{ row.item_name }}</div>
                <div class="text-[#6b6e65]">{{ row.custom_type }} · {{ row.qty }} st (varav {{ row.tester_qty }} testare) × {{ row.rate }} {{ draft.currency }}</div>
              </div>
              <button type="button" class="text-red-600 hover:underline" @click="removeLine(idx)">Ta bort</button>
            </div>
          </div>

          <!-- Rev. 21 Discount Controls (Fixed first, then % on remainder) -->
          <div v-if="activeTab === 'sales' || activeTab === 'trial'" class="pt-3 border-t border-[#efefe9] grid grid-cols-1 sm:grid-cols-2 gap-3">
            <label class="block text-xs">
              <span class="text-[#6b6e65]">1. Fast rabattbelopp ({{ draft.currency }}) — dras först</span>
              <input v-model.number="draft.fixed_discount" type="number" min="0" class="mt-1 w-full rounded-lg border border-[#e5e6df] px-3 py-1.5 text-sm" />
            </label>
            <div class="text-xs">
              <span class="text-[#6b6e65]">2. Procentrabatt på återstoden</span>
              <div class="flex items-center gap-1.5 mt-1">
                <button
                  v-for="pct in [0, 5, 10]"
                  :key="pct"
                  type="button"
                  @click="draft.pct_discount = pct"
                  :class="['px-2.5 py-1.5 rounded border text-xs', draft.pct_discount === pct ? 'bg-[#1c1e1a] text-white border-[#1c1e1a]' : 'border-[#e5e6df]']"
                >
                  {{ pct }} %
                </button>
                <input v-model.number="draft.pct_discount" type="number" min="0" max="100" class="w-16 rounded border border-[#e5e6df] px-2 py-1 text-sm" />
              </div>
            </div>
          </div>
        </div>
      </div>

      <!-- Sticky Right Summary Card -->
      <aside class="lg:col-span-4 bg-white border border-[#e5e6df] rounded-xl p-5 space-y-3 lg:sticky lg:top-20">
        <div class="text-[11px] uppercase tracking-wider text-[#6b6e65]">Översikt</div>
        <h3 class="font-bold text-lg">{{ TABS.find((t) => t.id === activeTab)?.label }}</h3>

        <dl class="text-sm space-y-1.5 pt-2 border-t border-[#efefe9]">
          <div class="flex justify-between"><dt class="text-[#6b6e65]">Pocket totalt</dt><dd class="font-medium">{{ totals.pocketQty }} st</dd></div>
          <div class="flex justify-between"><dt class="text-[#6b6e65]">Mini totalt</dt><dd class="font-medium">{{ totals.miniQty }} st</dd></div>
          <div class="flex justify-between"><dt class="text-[#6b6e65]">Varav testare</dt><dd class="font-medium">{{ totals.testers }} st</dd></div>
          <div class="flex justify-between pt-2 border-t border-[#efefe9]"><dt class="text-[#6b6e65]">Brutto</dt><dd>{{ totals.gross }} {{ draft.currency }}</dd></div>
          <div class="flex justify-between"><dt class="text-[#6b6e65]">Fast rabatt</dt><dd>−{{ draft.fixed_discount }} {{ draft.currency }}</dd></div>
          <div class="flex justify-between"><dt class="text-[#6b6e65]">Rabatt ({{ draft.pct_discount }} %)</dt><dd>−{{ totals.pctDisc }} {{ draft.currency }}</dd></div>
          <div class="flex justify-between font-bold text-base pt-2 border-t border-[#efefe9]">
            <dt>Netto exkl. moms</dt>
            <dd>{{ totals.net }} {{ draft.currency }}</dd>
          </div>
        </dl>

        <div class="bg-[#f8f8f5] border border-[#e5e6df] rounded-lg p-3 text-xs text-[#4a4d45]">
          <strong>Fas 3 kopplas här:</strong> Slutlig bekräftelse med signatur, ställinnehav (`Customer Stand Custody`), låsta PDF-snapshots och fakturaunderlag aktiveras när Fas 3 byggs. Lokala utkast sparas redan idag.
        </div>
      </aside>
    </div>
  </div>
</template>
