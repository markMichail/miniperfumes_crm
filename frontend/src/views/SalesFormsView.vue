<script setup>
import { computed, onMounted, reactive, ref, watch } from "vue";
import { useRoute } from "vue-router";
import { Badge, Button } from "frappe-ui";
import { callCrmApi, makeIdempotencyKey } from "../lib/api";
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
const openStands = ref([]);
const settleableMap = ref({});

const selectedItemCode = ref("");
const addQty = ref(12);
const addTesters = ref(0);
const selectedPresetName = ref("");

// Mixed Box Builder (Pocket 12+12, Mini 6+6)
const mixedBox = reactive({ category: "Pocket", itemA: "", itemB: "" });

// Barcode quick-scan + quantity confirmation modal (Rev. 21 p. 71)
const barcodeInput = ref("");
const barcodeConfirm = ref(null);

// Exchange incoming selector
const exInItemCode = ref("");
const exInQty = ref(1);
const exInTester = ref(false);
const exInDamaged = ref(false);
const exInReason = ref("");

// Visit linking (`Koppla till besök`)
const visitMode = ref("none");
const visitDate = ref(new Date().toISOString().slice(0, 10));
const visitTime = ref("");

// Signature canvas & content-hash re-sign guard
const sigCanvas = ref(null);
const isDrawing = ref(false);
const signerRole = ref("Customer");
const signerName = ref("");
const reviewConfirmed = ref(false);
const signatureDataUrl = ref("");
const signedSnapshotKey = ref("");

// Confirmation & Document History state
const submitting = ref(false);
const notice = ref("");
const errorMsg = ref("");
const savedDraftBanner = ref(null);
const lastConfirmed = ref(null);
const showHistoryModal = ref(false);
const historyRows = ref([]);

const draft = reactive({
  customer: String(route.query.shop || ""),
  currency: "SEK",
  trial_days: 30,
  delivery_method: "Levererat på plats",
  warehouse: "Main warehouse - LV",
  return_location: "Main warehouse - LV",
  fixed_discount: 0,
  pct_discount: 0,
  comment: "",
  items: [],
  stands: [],
  // Settlement fields
  trial_order: "",
  settled_stands: [],
  settlement_rows: [],
  // Exchange fields
  incoming_items: [],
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
  const afterFixed = Math.max(0, gross - Number(draft.fixed_discount || 0));
  const pctDisc = Math.round(afterFixed * (Number(draft.pct_discount || 0) / 100) * 100) / 100;
  const net = Math.round((afterFixed - pctDisc) * 100) / 100;
  return { pocketQty, miniQty, testers, gross: Math.round(gross * 100) / 100, pctDisc, net };
});

const settlementChargeableTotal = computed(() => {
  let sum = 0;
  for (const r of draft.settlement_rows) {
    sum += (Number(r.qty_sold_retained || 0) + Number(r.qty_missing || 0)) * Number(r.original_net_unit_rate || 0);
  }
  return Math.round(sum * 100) / 100;
});

const exchangeBalance = computed(() => {
  const outP = draft.items.filter((i) => i.custom_type === "Pocket").reduce((s, i) => s + Number(i.qty || 0), 0);
  const outM = draft.items.filter((i) => i.custom_type === "Mini").reduce((s, i) => s + Number(i.qty || 0), 0);
  const inP = draft.incoming_items.filter((i) => i.custom_type === "Pocket").reduce((s, i) => s + Number(i.qty || 0), 0);
  const inM = draft.incoming_items.filter((i) => i.custom_type === "Mini").reduce((s, i) => s + Number(i.qty || 0), 0);
  return { outP, outM, inP, inM, balanced: outP === inP && outM === inM && outP + outM > 0 };
});

// Deterministic key of current form contents -> detects edits AFTER signature!
const currentContentKey = computed(() =>
  JSON.stringify({
    tab: activeTab.value,
    customer: draft.customer,
    trial_days: draft.trial_days,
    fixed_discount: draft.fixed_discount,
    pct_discount: draft.pct_discount,
    items: draft.items,
    settlement_rows: draft.settlement_rows,
    incoming_items: draft.incoming_items,
  })
);

const signatureInvalidated = computed(
  () => Boolean(signatureDataUrl.value && signedSnapshotKey.value && signedSnapshotKey.value !== currentContentKey.value)
);

function startDraw(e) {
  const canvas = sigCanvas.value;
  if (!canvas) return;
  isDrawing.value = true;
  const ctx = canvas.getContext("2d");
  const rect = canvas.getBoundingClientRect();
  const pt = e.touches ? e.touches[0] : e;
  ctx.lineWidth = 2;
  ctx.lineCap = "round";
  ctx.strokeStyle = "#1c1e1a";
  ctx.beginPath();
  ctx.moveTo(pt.clientX - rect.left, pt.clientY - rect.top);
}

function moveDraw(e) {
  if (!isDrawing.value || !sigCanvas.value) return;
  const canvas = sigCanvas.value;
  const ctx = canvas.getContext("2d");
  const rect = canvas.getBoundingClientRect();
  const pt = e.touches ? e.touches[0] : e;
  ctx.lineTo(pt.clientX - rect.left, pt.clientY - rect.top);
  ctx.stroke();
}

function endDraw() {
  if (!isDrawing.value || !sigCanvas.value) return;
  isDrawing.value = false;
  signatureDataUrl.value = sigCanvas.value.toDataURL("image/png");
  signedSnapshotKey.value = currentContentKey.value;
}

function clearSignature() {
  if (sigCanvas.value) {
    const ctx = sigCanvas.value.getContext("2d");
    ctx.clearRect(0, 0, sigCanvas.value.width, sigCanvas.value.height);
  }
  signatureDataUrl.value = "";
  signedSnapshotKey.value = "";
}

function loadTabDraft() {
  savedDraftBanner.value = getFormDraft(activeTab.value);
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
    stands: Array.isArray(savedDraftBanner.value.stands) ? [...savedDraftBanner.value.stands] : [],
    incoming_items: Array.isArray(savedDraftBanner.value.incoming_items) ? [...savedDraftBanner.value.incoming_items] : [],
  });
  savedDraftBanner.value = null;
}

function startFreshDraft() {
  clearFormDraft(activeTab.value);
  draft.items = [];
  draft.stands = [];
  draft.incoming_items = [];
  draft.settlement_rows = [];
  draft.settled_stands = [];
  draft.fixed_discount = 0;
  draft.pct_discount = 0;
  draft.comment = "";
  clearSignature();
  reviewConfirmed.value = false;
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

function addPresetStand() {
  const pr = presets.value.find((p) => p.name === selectedPresetName.value);
  if (!pr) return;
  const slots = pr.items || [];
  draft.stands.push({
    container_template: pr.container_template || "Pocket Small Stand",
    stand_label: pr.preset_name || pr.name,
    slots,
  });
  for (const s of slots) {
    const prod = products.value.find((p) => p.item_code === s.item_code);
    const rate = prod ? (draft.currency === "DKK" ? Number(prod.price_dkk || 0) : Number(prod.price_sek || 0)) : 0;
    draft.items.push({
      item_code: s.item_code,
      item_name: prod?.item_name || s.item_code,
      custom_type: prod?.custom_type || "Pocket",
      qty: Number(s.qty || 6),
      tester_qty: Number(s.tester_qty || 0),
      rate,
    });
  }
  notice.value = `Ställ "${pr.preset_name || pr.name}" tillagt.`;
  saveLocalDraft();
}

function addMixedBox() {
  const half = mixedBox.category === "Pocket" ? 12 : 6;
  const pA = products.value.find((p) => p.item_code === mixedBox.itemA);
  const pB = products.value.find((p) => p.item_code === mixedBox.itemB);
  if (!pA || !pB) {
    errorMsg.value = "Välj två dofter för blandlådan.";
    return;
  }
  errorMsg.value = "";
  for (const prod of [pA, pB]) {
    const rate = draft.currency === "DKK" ? Number(prod.price_dkk || 0) : Number(prod.price_sek || 0);
    draft.items.push({
      item_code: prod.item_code,
      item_name: prod.item_name,
      custom_type: prod.custom_type,
      qty: half,
      tester_qty: 0,
      rate,
    });
  }
  notice.value = `Blandlåda (${mixedBox.category} ${half}+${half}) tillagd.`;
  saveLocalDraft();
}

async function lookupBarcode() {
  const code = barcodeInput.value.trim();
  if (!code) return;
  errorMsg.value = "";
  try {
    const res = await callCrmApi("miniperfumes_crm.api.products.scan_barcode", { barcode: code }, { httpMethod: "GET" });
    if (res?.found && res.target_doctype === "Item") {
      const prod = products.value.find((p) => p.item_code === res.target_name);
      barcodeConfirm.value = {
        item_code: res.target_name,
        item_name: prod?.item_name || res.target_name,
        custom_type: prod?.custom_type || "Pocket",
        rate: prod ? (draft.currency === "DKK" ? Number(prod.price_dkk || 0) : Number(prod.price_sek || 0)) : 0,
        qty: 12,
        tester_qty: 0,
      };
      barcodeInput.value = "";
    } else {
      errorMsg.value = `Streckkod "${code}" hittades inte.`;
    }
  } catch (err) {
    errorMsg.value = err?.message || "Kunde inte läsa streckkod.";
  }
}

function confirmBarcodeQty() {
  if (!barcodeConfirm.value) return;
  draft.items.push({ ...barcodeConfirm.value });
  barcodeConfirm.value = null;
  saveLocalDraft();
}

function addExchangeIncoming() {
  const prod = products.value.find((p) => p.item_code === exInItemCode.value);
  if (!prod || exInQty.value <= 0) return;
  draft.incoming_items.push({
    item_code: prod.item_code,
    item_name: prod.item_name,
    custom_type: prod.custom_type,
    qty: Number(exInQty.value),
    is_tester: exInTester.value ? 1 : 0,
    is_damaged: exInDamaged.value ? 1 : 0,
    damage_reason: exInReason.value,
  });
  exInReason.value = "";
  saveLocalDraft();
}

function removeLine(idx) {
  draft.items.splice(idx, 1);
  saveLocalDraft();
}

async function loadOpenTrialsForCustomer() {
  if (!draft.customer) {
    openStands.value = [];
    return;
  }
  try {
    openStands.value = await callCrmApi(
      "miniperfumes_crm.api.orders.list_customer_stands",
      { customer: draft.customer, open_trials_only: 1 },
      { httpMethod: "GET" }
    );
  } catch {
    openStands.value = [];
  }
}

async function loadSettleableTrialRows() {
  if (!draft.trial_order) return;
  errorMsg.value = "";
  try {
    const map = await callCrmApi(
      "miniperfumes_crm.api.deliveries.get_settleable_trial_qty",
      { sales_order: draft.trial_order },
      { httpMethod: "GET" }
    );
    settleableMap.value = map || {};
    draft.settlement_rows = Object.entries(map || {}).map(([ic, info]) => {
      const prod = products.value.find((p) => p.item_code === ic);
      const rate = prod ? (draft.currency === "DKK" ? Number(prod.price_dkk || 0) : Number(prod.price_sek || 0)) : 0;
      const qty = Number(info.received_qty || 0);
      return {
        item_code: ic,
        item_name: prod?.item_name || ic,
        received_qty: qty,
        qty_sold_retained: qty,
        qty_returned_saleable: 0,
        qty_returned_testers: 0,
        qty_damaged_return: 0,
        qty_missing: 0,
        qty_remaining_on_trial: 0,
        original_net_unit_rate: rate,
      };
    });
    if (!draft.settlement_rows.length) {
      errorMsg.value = "Inga mottagna varor finns ännu för denna testorder. Bekräfta butiksmottagning under Att leverera först.";
    }
  } catch (err) {
    errorMsg.value = err?.message || "Kunde inte hämta avstämningsbara antal.";
  }
}

async function confirmCurrentForm() {
  errorMsg.value = "";
  notice.value = "";
  if (!draft.customer) {
    errorMsg.value = "Välj kund/butik först.";
    return;
  }
  if (!reviewConfirmed.value) {
    errorMsg.value = "Bekräfta att uppgifterna är kontrollerade innan signering.";
    return;
  }
  if (!signerName.value.trim() || !signatureDataUrl.value) {
    errorMsg.value = "Namnförtydligande och digital signatur krävs.";
    return;
  }
  if (signatureInvalidated.value) {
    errorMsg.value = "Innehållet har ändrats efter signering. Rensa och skriv under igen.";
    return;
  }

  submitting.value = true;
  try {
    const sigFields = {
      signer_role: signerRole.value,
      signer_name: signerName.value.trim(),
      customer_signature: signerRole.value === "Customer" ? signatureDataUrl.value : "",
      seller_signature: signerRole.value === "Salesperson" ? signatureDataUrl.value : "",
      visit_mode: visitMode.value,
      visit_date: visitDate.value,
      visit_time: visitTime.value,
      seller_comment: draft.comment,
    };

    let res;
    if (activeTab.value === "trial") {
      res = await callCrmApi("miniperfumes_crm.api.orders.confirm_trial_order", {
        order_data: {
          customer: draft.customer,
          trial_days: draft.trial_days,
          delivery_method: draft.delivery_method,
          source_warehouse: draft.warehouse,
          fixed_discount: draft.fixed_discount,
          percentage_discount: draft.pct_discount,
          items: draft.items,
          stands: draft.stands,
          ...sigFields,
        },
        idempotency_key: makeIdempotencyKey("trial"),
      });
    } else if (activeTab.value === "sales") {
      res = await callCrmApi("miniperfumes_crm.api.orders.confirm_sales_order", {
        order_data: {
          customer: draft.customer,
          delivery_method: draft.delivery_method,
          source_warehouse: draft.warehouse,
          fixed_discount: draft.fixed_discount,
          percentage_discount: draft.pct_discount,
          items: draft.items,
          stands: draft.stands,
          ...sigFields,
        },
        idempotency_key: makeIdempotencyKey("sales"),
      });
    } else if (activeTab.value === "settlement") {
      res = await callCrmApi("miniperfumes_crm.api.settlements.confirm_trial_settlement", {
        settlement_data: {
          trial_order: draft.trial_order,
          customer: draft.customer,
          currency: draft.currency,
          return_location: draft.return_location,
          settled_stands: draft.settled_stands,
          items: draft.settlement_rows,
          ...sigFields,
        },
        idempotency_key: makeIdempotencyKey("settle"),
      });
    } else {
      res = await callCrmApi("miniperfumes_crm.api.exchanges.confirm_product_exchange", {
        exchange_data: {
          customer: draft.customer,
          source_warehouse: draft.warehouse,
          return_location: draft.return_location,
          outgoing_items: draft.items,
          incoming_items: draft.incoming_items,
          monetary_difference: 0,
          ...sigFields,
        },
        idempotency_key: makeIdempotencyKey("exchange"),
      });
    }

    lastConfirmed.value = res;
    notice.value = `Bekräftat! Referens: ${res.reference_name} · Låst snapshot: ${res.snapshot}`;
    clearFormDraft(activeTab.value);
    clearSignature();
    reviewConfirmed.value = false;
  } catch (err) {
    errorMsg.value = err?.message || "Kunde inte bekräfta formuläret.";
  } finally {
    submitting.value = false;
  }
}

async function openHistory() {
  showHistoryModal.value = true;
  try {
    historyRows.value = await callCrmApi(
      "miniperfumes_crm.api.orders.get_document_history",
      draft.customer ? { customer: draft.customer } : {},
      { httpMethod: "GET" }
    );
  } catch {
    historyRows.value = [];
  }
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

  // Support reorder prefill via query param
  if (route.query.reorder) {
    try {
      const reorder = await callCrmApi("miniperfumes_crm.api.orders.prepare_reorder_draft", {
        source_name: String(route.query.reorder),
      });
      if (reorder) {
        activeTab.value = "sales";
        draft.customer = reorder.customer || draft.customer;
        draft.currency = reorder.currency || "SEK";
        draft.items = reorder.items || [];
        notice.value = `Beställ igen laddad från ${reorder.source_order} med aktuella katalogpriser.`;
      }
    } catch {
      // Ignore if unavailable
    }
  }
}

watch(
  () => draft.customer,
  () => {
    const s = selectedShop.value;
    if (s) {
      draft.currency = s.territory === "Denmark" ? "DKK" : "SEK";
    }
    loadOpenTrialsForCustomer();
  }
);

watch(activeTab, loadTabDraft);

onMounted(() => {
  loadMasterOptions();
  loadTabDraft();
  if (draft.customer) loadOpenTrialsForCustomer();
});
</script>

<template>
  <div class="space-y-4">
    <div class="flex flex-wrap items-end justify-between gap-3">
      <div>
        <div class="text-xs font-semibold uppercase tracking-wider text-[#8a8d82]">Försäljning</div>
        <h1 class="text-2xl font-bold tracking-tight">
          {{ TABS.find((t) => t.id === activeTab)?.label }}
        </h1>
      </div>
      <div class="flex flex-wrap gap-2">
        <Button variant="subtle" @click="openHistory">Dokumenthistorik</Button>
        <Button variant="subtle" @click="startFreshDraft">Tomt formulär</Button>
        <Button variant="subtle" @click="saveLocalDraft">Spara utkast</Button>
      </div>
    </div>

    <!-- 4 Form Tabs -->
    <div class="flex flex-wrap gap-2">
      <button
        v-for="tab in TABS"
        :key="tab.id"
        type="button"
        @click="activeTab = tab.id"
        :class="['px-3.5 py-1.5 rounded-xl text-sm font-medium', activeTab === tab.id ? 'bg-[#1c1e1a] text-white' : 'bg-white border border-[#e5e6df]']"
      >
        {{ tab.label }}
      </button>
    </div>

    <!-- Saved Draft Prompt (View 48) -->
    <div v-if="savedDraftBanner" class="bg-[#f3f6df] border border-[#dce4a8] rounded-xl p-4 flex flex-wrap items-center justify-between gap-2 text-sm">
      <div>
        <strong>Sparat utkast hittades</strong> för {{ savedDraftBanner.customer || "valt formulär" }} ({{ (savedDraftBanner.items || []).length }} rader).
      </div>
      <div class="flex gap-2">
        <Button size="sm" variant="subtle" @click="startFreshDraft">Börja nytt</Button>
        <Button size="sm" variant="solid" @click="continueDraft">Fortsätt utkast</Button>
      </div>
    </div>

    <div v-if="notice" class="bg-[#f3f6df] border border-[#dce4a8] text-xs px-3.5 py-2.5 rounded-xl">{{ notice }}</div>
    <div v-if="errorMsg" class="bg-red-50 border border-red-200 text-red-700 text-xs px-3.5 py-2.5 rounded-xl">{{ errorMsg }}</div>

    <!-- Two-Column DESIGNFÖRSLAG 10 Layout -->
    <div class="grid grid-cols-1 lg:grid-cols-12 gap-5 items-start">
      <div class="lg:col-span-8 space-y-4">
        <!-- 1. Customer & Delivery -->
        <div class="bg-white border border-[#e7e8e0] rounded-2xl p-5 space-y-3 text-sm">
          <h2 class="font-semibold">1. Kund, butik &amp; leverans</h2>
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
              <span class="text-xs text-[#6b6e65]">{{ activeTab === "settlement" ? "Returlager" : "Lager för utleverans" }}</span>
              <select v-if="activeTab !== 'settlement'" v-model="draft.warehouse" class="mt-1 w-full rounded-lg border border-[#e5e6df] px-3 py-1.5">
                <option v-for="loc in (crmState.locations.length ? crmState.locations : [{ name: 'Main warehouse - LV' }])" :key="loc.name" :value="loc.name">
                  {{ loc.name }}
                </option>
              </select>
              <select v-else v-model="draft.return_location" class="mt-1 w-full rounded-lg border border-[#e5e6df] px-3 py-1.5">
                <option v-for="loc in (crmState.locations.length ? crmState.locations : [{ name: 'Main warehouse - LV' }])" :key="loc.name" :value="loc.name">
                  {{ loc.name }}
                </option>
              </select>
            </label>
          </div>

          <div v-if="activeTab === 'trial' || activeTab === 'sales'" class="grid grid-cols-1 sm:grid-cols-2 gap-3 pt-1">
            <label class="block">
              <span class="text-xs text-[#6b6e65]">Leveranssätt</span>
              <select v-model="draft.delivery_method" class="mt-1 w-full rounded-lg border border-[#e5e6df] px-3 py-1.5">
                <option value="Levererat på plats">Levererat på plats (direkt mottaget)</option>
                <option value="Skickas (PostNord / lager)">Skickas (PostNord / lager · 2-stegs leverans)</option>
              </select>
            </label>
            <div v-if="activeTab === 'trial'" class="text-xs">
              <span class="text-[#6b6e65] block mb-1.5">Testperiod (startar från signeringsdatum)</span>
              <div class="flex gap-2">
                <button
                  v-for="d in (crmState.context?.settings?.allowed_trial_days || [30, 60])"
                  :key="d"
                  type="button"
                  @click="draft.trial_days = d"
                  :class="['px-3 py-1.5 rounded-lg border', draft.trial_days === d ? 'bg-[#1c1e1a] text-white border-[#1c1e1a]' : 'border-[#e5e6df]']"
                >
                  {{ d }} dagar
                </button>
              </div>
            </div>
          </div>

          <!-- Koppla till besök -->
          <div class="pt-3 border-t border-[#efefe9] grid grid-cols-1 sm:grid-cols-3 gap-3 text-xs">
            <label class="block">
              <span class="text-[#6b6e65]">Koppla till besök</span>
              <select v-model="visitMode" class="mt-1 w-full rounded-lg border border-[#e5e6df] px-2.5 py-1.5 text-sm">
                <option value="none">Ingen besökskoppling</option>
                <option value="new">Skapa nytt kundbesök</option>
              </select>
            </label>
            <label v-if="visitMode === 'new'" class="block">
              <span class="text-[#6b6e65]">Besöksdatum</span>
              <input v-model="visitDate" type="date" class="mt-1 w-full rounded-lg border border-[#e5e6df] px-2.5 py-1.5 text-sm" />
            </label>
            <label v-if="visitMode === 'new'" class="block">
              <span class="text-[#6b6e65]">Tid (valfri)</span>
              <input v-model="visitTime" type="time" class="mt-1 w-full rounded-lg border border-[#e5e6df] px-2.5 py-1.5 text-sm" />
            </label>
          </div>
        </div>

        <!-- 2A. Products / Presets / Mixed Box / Barcode (Trial, Sales, Exchange OUT) -->
        <div v-if="activeTab !== 'settlement'" class="bg-white border border-[#e7e8e0] rounded-2xl p-5 space-y-4 text-sm">
          <div class="flex flex-wrap items-center justify-between gap-2">
            <h2 class="font-semibold">
              {{ activeTab === "exchange" ? "2. Utgående produkter (till butik)" : "2. Produkter, ställ & streckkod" }}
            </h2>
            <form class="flex gap-1.5" @submit.prevent="lookupBarcode">
              <input
                v-model="barcodeInput"
                placeholder="Skanna streckkod…"
                class="rounded-lg border border-[#e5e6df] px-2.5 py-1 text-xs w-44"
              />
              <Button size="sm" variant="subtle" @click="lookupBarcode">Skanna</Button>
            </form>
          </div>

          <!-- Preset Stand & Mixed Box Quick Builders -->
          <div v-if="activeTab === 'trial' || activeTab === 'sales'" class="grid grid-cols-1 md:grid-cols-2 gap-3 p-3 rounded-xl bg-[#f8f8f5] border border-[#ecece6] text-xs">
            <div class="space-y-1.5">
              <div class="font-semibold text-[#4a4d45]">Förvalt ställpaket (Preset)</div>
              <div class="flex gap-1.5">
                <select v-model="selectedPresetName" class="flex-1 rounded-lg border border-[#e5e6df] bg-white px-2 py-1">
                  <option value="">Välj preset…</option>
                  <option v-for="pr in presets" :key="pr.name" :value="pr.name">{{ pr.preset_name || pr.name }}</option>
                </select>
                <Button size="sm" variant="subtle" @click="addPresetStand">+ Ställ</Button>
              </div>
            </div>

            <div class="space-y-1.5">
              <div class="font-semibold text-[#4a4d45]">Blandlåda (Pocket 12+12 / Mini 6+6)</div>
              <div class="flex gap-1.5">
                <select v-model="mixedBox.category" class="w-24 rounded-lg border border-[#e5e6df] bg-white px-2 py-1">
                  <option value="Pocket">Pocket</option>
                  <option value="Mini">Mini</option>
                </select>
                <select v-model="mixedBox.itemA" class="flex-1 rounded-lg border border-[#e5e6df] bg-white px-1.5 py-1">
                  <option value="">Doft A…</option>
                  <option v-for="p in products.filter((x) => x.custom_type === mixedBox.category)" :key="p.item_code" :value="p.item_code">{{ p.item_code }}</option>
                </select>
                <select v-model="mixedBox.itemB" class="flex-1 rounded-lg border border-[#e5e6df] bg-white px-1.5 py-1">
                  <option value="">Doft B…</option>
                  <option v-for="p in products.filter((x) => x.custom_type === mixedBox.category)" :key="p.item_code" :value="p.item_code">{{ p.item_code }}</option>
                </select>
                <Button size="sm" variant="subtle" @click="addMixedBox">+</Button>
              </div>
            </div>
          </div>

          <!-- Single Product Adder -->
          <div class="grid grid-cols-1 sm:grid-cols-12 gap-2">
            <select v-model="selectedItemCode" class="sm:col-span-6 rounded-lg border border-[#e5e6df] px-3 py-1.5">
              <option value="">Välj produkt…</option>
              <option v-for="p in products" :key="p.item_code" :value="p.item_code">
                {{ p.item_code }} — {{ p.item_name }} ({{ draft.currency === "DKK" ? p.price_dkk : p.price_sek }} {{ draft.currency }})
              </option>
            </select>
            <input v-model.number="addQty" type="number" min="1" placeholder="Antal" class="sm:col-span-2 rounded-lg border border-[#e5e6df] px-2.5 py-1.5" />
            <input v-if="activeTab !== 'exchange'" v-model.number="addTesters" type="number" min="0" placeholder="Testare" class="sm:col-span-2 rounded-lg border border-[#e5e6df] px-2.5 py-1.5" />
            <button type="button" class="sm:col-span-2 px-3 py-1.5 rounded-lg bg-[#1c1e1a] text-white text-xs font-medium" @click="addItemLine">
              + Lägg till
            </button>
          </div>

          <div v-if="draft.items.length" class="divide-y divide-[#efefe9]">
            <div v-for="(row, idx) in draft.items" :key="idx" class="py-2 flex items-center justify-between gap-2 text-xs">
              <div>
                <div class="font-medium">{{ row.item_code }} · {{ row.item_name }}</div>
                <div class="text-[#6b6e65]">
                  {{ row.custom_type }} · {{ row.qty }} st
                  <span v-if="activeTab !== 'exchange'"> (varav {{ row.tester_qty }} testare) × {{ row.rate }} {{ draft.currency }}</span>
                </div>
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

        <!-- 2B. Exchange Incoming Items -->
        <div v-if="activeTab === 'exchange'" class="bg-white border border-[#e7e8e0] rounded-2xl p-5 space-y-3 text-sm">
          <div class="flex items-center justify-between">
            <h2 class="font-semibold">3. Inkommande produkter (från butik)</h2>
            <Badge :theme="exchangeBalance.balanced ? 'green' : 'orange'" variant="subtle">
              Pocket {{ exchangeBalance.outP }}/{{ exchangeBalance.inP }} · Mini {{ exchangeBalance.outM }}/{{ exchangeBalance.inM }}
            </Badge>
          </div>
          <div class="grid grid-cols-1 sm:grid-cols-12 gap-2 text-xs">
            <select v-model="exInItemCode" class="sm:col-span-4 rounded-lg border border-[#e5e6df] px-2.5 py-1.5 text-sm">
              <option value="">Välj returprodukt…</option>
              <option v-for="p in products" :key="p.item_code" :value="p.item_code">{{ p.item_code }} ({{ p.custom_type }})</option>
            </select>
            <input v-model.number="exInQty" type="number" min="1" class="sm:col-span-2 rounded-lg border border-[#e5e6df] px-2 py-1.5 text-sm" />
            <label class="sm:col-span-2 flex items-center gap-1"><input v-model="exInTester" type="checkbox" /> Testare</label>
            <label class="sm:col-span-2 flex items-center gap-1"><input v-model="exInDamaged" type="checkbox" /> Skadad</label>
            <button type="button" class="sm:col-span-2 px-3 py-1.5 rounded-lg bg-[#1c1e1a] text-white font-medium" @click="addExchangeIncoming">+ Retur</button>
          </div>
          <input v-if="exInDamaged" v-model="exInReason" placeholder="Skadeorsak (t.ex. tillverkningsfel / trasig spray)" class="w-full rounded-lg border border-[#e5e6df] px-3 py-1.5 text-xs" />

          <div v-if="draft.incoming_items.length" class="divide-y divide-[#efefe9]">
            <div v-for="(row, idx) in draft.incoming_items" :key="idx" class="py-2 flex items-center justify-between text-xs">
              <div>
                <strong>{{ row.item_code }}</strong> ({{ row.custom_type }}) · {{ row.qty }} st
                <Badge v-if="row.is_damaged" theme="red" variant="subtle" class="ml-1">Skadad</Badge>
                <Badge v-else-if="row.is_tester" theme="orange" variant="subtle" class="ml-1">Testare</Badge>
              </div>
              <button type="button" class="text-red-600 hover:underline" @click="draft.incoming_items.splice(idx, 1)">Ta bort</button>
            </div>
          </div>
        </div>

        <!-- 2C. Trial Settlement 6 Swedish Buckets (View 06 / 10) -->
        <div v-if="activeTab === 'settlement'" class="bg-white border border-[#e7e8e0] rounded-2xl p-5 space-y-4 text-sm">
          <h2 class="font-semibold">2. Välj aktiv testorder &amp; stäm av 6 kolumner</h2>
          <div class="flex flex-wrap gap-2">
            <select v-model="draft.trial_order" class="flex-1 rounded-lg border border-[#e5e6df] px-3 py-1.5">
              <option value="">Välj testorder…</option>
              <option v-for="ord in [...new Set(openStands.map((s) => s.source_order))]" :key="ord" :value="ord">{{ ord }}</option>
            </select>
            <Button variant="subtle" @click="loadSettleableTrialRows">Hämta mottagna varor</Button>
          </div>

          <div v-if="openStands.length" class="space-y-1 text-xs">
            <div class="font-medium text-[#6b6e65]">Markera ställ som avslutas i denna avstämning (övriga förblir öppna):</div>
            <div class="flex flex-wrap gap-2">
              <label v-for="st in openStands" :key="st.name" class="inline-flex items-center gap-1.5 px-2.5 py-1 rounded-lg border border-[#e5e6df] bg-[#f8f8f5]">
                <input type="checkbox" :value="st.name" v-model="draft.settled_stands" />
                <span>{{ st.stand_label }} (slut {{ st.trial_end_date }})</span>
              </label>
            </div>
          </div>

          <div v-if="draft.settlement_rows.length" class="overflow-x-auto">
            <table class="w-full text-xs text-left">
              <thead class="text-[#6b6e65] border-b border-[#efefe9]">
                <tr>
                  <th class="py-2 pr-2">Produkt</th>
                  <th class="py-2 pr-1">Mottaget</th>
                  <th class="py-2 pr-1">Sålda/kvar</th>
                  <th class="py-2 pr-1">Retur säljb.</th>
                  <th class="py-2 pr-1">Retur test.</th>
                  <th class="py-2 pr-1">Skadade</th>
                  <th class="py-2 pr-1">Saknas</th>
                  <th class="py-2">Kvar test</th>
                </tr>
              </thead>
              <tbody class="divide-y divide-[#f1f1eb]">
                <tr v-for="r in draft.settlement_rows" :key="r.item_code">
                  <td class="py-2 pr-2 font-medium">{{ r.item_code }}</td>
                  <td class="py-2 pr-1 font-semibold">{{ r.received_qty }}</td>
                  <td class="py-1.5 pr-1"><input v-model.number="r.qty_sold_retained" type="number" min="0" class="w-14 rounded border border-[#e5e6df] px-1.5 py-1" /></td>
                  <td class="py-1.5 pr-1"><input v-model.number="r.qty_returned_saleable" type="number" min="0" class="w-14 rounded border border-[#e5e6df] px-1.5 py-1" /></td>
                  <td class="py-1.5 pr-1"><input v-model.number="r.qty_returned_testers" type="number" min="0" class="w-14 rounded border border-[#e5e6df] px-1.5 py-1" /></td>
                  <td class="py-1.5 pr-1"><input v-model.number="r.qty_damaged_return" type="number" min="0" class="w-14 rounded border border-[#e5e6df] px-1.5 py-1" /></td>
                  <td class="py-1.5 pr-1"><input v-model.number="r.qty_missing" type="number" min="0" class="w-14 rounded border border-[#e5e6df] px-1.5 py-1" /></td>
                  <td class="py-1.5"><input v-model.number="r.qty_remaining_on_trial" type="number" min="0" class="w-14 rounded border border-[#e5e6df] px-1.5 py-1" /></td>
                </tr>
              </tbody>
            </table>
          </div>
        </div>

        <!-- 3. Signature Block & Review Gate -->
        <div class="bg-white border border-[#e7e8e0] rounded-2xl p-5 space-y-3 text-sm">
          <div class="flex items-center justify-between">
            <h2 class="font-semibold">Signering &amp; bekräftelse</h2>
            <div class="flex gap-1.5 text-xs">
              <button type="button" @click="signerRole = 'Customer'" :class="['px-2.5 py-1 rounded-lg border', signerRole === 'Customer' ? 'bg-[#1c1e1a] text-white border-[#1c1e1a]' : 'border-[#e5e6df]']">Kunden</button>
              <button type="button" @click="signerRole = 'Salesperson'" :class="['px-2.5 py-1 rounded-lg border', signerRole === 'Salesperson' ? 'bg-[#1c1e1a] text-white border-[#1c1e1a]' : 'border-[#e5e6df]']">Säljaren</button>
            </div>
          </div>

          <div v-if="signatureInvalidated" class="bg-amber-50 border border-amber-300 text-amber-900 text-xs px-3 py-2 rounded-lg">
            Innehållet har ändrats efter signering. Rensa signaturen och skriv under igen innan bekräftelse.
          </div>

          <div class="grid grid-cols-1 sm:grid-cols-2 gap-3">
            <label class="block text-xs">
              <span class="text-[#6b6e65]">Namnförtydligande *</span>
              <input v-model="signerName" placeholder="För- och efternamn" class="mt-1 w-full rounded-lg border border-[#e5e6df] px-3 py-1.5 text-sm" />
            </label>
            <label class="block text-xs">
              <span class="text-[#6b6e65]">Kommentar (valfri)</span>
              <input v-model="draft.comment" placeholder="Anteckning…" class="mt-1 w-full rounded-lg border border-[#e5e6df] px-3 py-1.5 text-sm" />
            </label>
          </div>

          <div class="space-y-1.5">
            <div class="flex items-center justify-between text-xs text-[#6b6e65]">
              <span>Digital signatur ({{ signerRole === "Customer" ? "Kund" : "Säljare" }})</span>
              <button type="button" class="underline hover:text-[#1c1e1a]" @click="clearSignature">Rensa signatur</button>
            </div>
            <canvas
              ref="sigCanvas"
              width="520"
              height="120"
              class="w-full h-[120px] rounded-xl border border-dashed border-[#cfd1c6] bg-[#fafaf7] touch-none cursor-crosshair"
              @mousedown="startDraw"
              @mousemove="moveDraw"
              @mouseup="endDraw"
              @mouseleave="endDraw"
              @touchstart.prevent="startDraw"
              @touchmove.prevent="moveDraw"
              @touchend.prevent="endDraw"
            />
          </div>

          <label class="flex items-center gap-2 text-xs font-medium cursor-pointer pt-1">
            <input v-model="reviewConfirmed" type="checkbox" />
            <span>Jag har kontrollerat artiklar, antal, rabatt och villkor och bekräftar dokumentet.</span>
          </label>
        </div>
      </div>

      <!-- Sticky Right Summary Card -->
      <aside class="lg:col-span-4 bg-white border border-[#e7e8e0] rounded-2xl p-5 space-y-3 lg:sticky lg:top-20">
        <div class="text-[11px] uppercase tracking-wider text-[#8a8d82]">Översikt</div>
        <h3 class="font-bold text-lg">{{ TABS.find((t) => t.id === activeTab)?.label }}</h3>

        <dl v-if="activeTab === 'trial' || activeTab === 'sales'" class="text-sm space-y-1.5 pt-2 border-t border-[#efefe9]">
          <div class="flex justify-between"><dt class="text-[#6b6e65]">Pocket totalt</dt><dd class="font-medium">{{ totals.pocketQty }} st</dd></div>
          <div class="flex justify-between"><dt class="text-[#6b6e65]">Mini totalt</dt><dd class="font-medium">{{ totals.miniQty }} st</dd></div>
          <div class="flex justify-between"><dt class="text-[#6b6e65]">Varav testare</dt><dd class="font-medium">{{ totals.testers }} st</dd></div>
          <div class="flex justify-between"><dt class="text-[#6b6e65]">Fysiska ställ</dt><dd class="font-medium">{{ draft.stands.length }} st</dd></div>
          <div class="flex justify-between pt-2 border-t border-[#efefe9]"><dt class="text-[#6b6e65]">Brutto</dt><dd>{{ totals.gross }} {{ draft.currency }}</dd></div>
          <div class="flex justify-between"><dt class="text-[#6b6e65]">Fast rabatt</dt><dd>−{{ draft.fixed_discount }} {{ draft.currency }}</dd></div>
          <div class="flex justify-between"><dt class="text-[#6b6e65]">Rabatt ({{ draft.pct_discount }} %)</dt><dd>−{{ totals.pctDisc }} {{ draft.currency }}</dd></div>
          <div class="flex justify-between font-bold text-base pt-2 border-t border-[#efefe9]">
            <dt>Netto exkl. moms</dt>
            <dd>{{ totals.net }} {{ draft.currency }}</dd>
          </div>
          <div class="text-[11px] text-[#8a8d82]">
            {{ activeTab === "sales" ? "Betalningsvillkor: 30 dagar netto · 1 internt fakturaunderlag" : `Testperiod: ${draft.trial_days} dagar från signering` }}
          </div>
        </dl>

        <dl v-else-if="activeTab === 'settlement'" class="text-sm space-y-1.5 pt-2 border-t border-[#efefe9]">
          <div class="flex justify-between font-bold text-base">
            <dt>Att fakturera (10 dgr netto)</dt>
            <dd>{{ settlementChargeableTotal }} {{ draft.currency }}</dd>
          </div>
          <div class="text-[11px] text-[#8a8d82]">Påfyllnadsrader läggs i en separat försäljningsorder.</div>
        </dl>

        <dl v-else class="text-sm space-y-1.5 pt-2 border-t border-[#efefe9]">
          <div class="flex justify-between"><dt class="text-[#6b6e65]">Mellanskillnad</dt><dd class="font-bold">0 {{ draft.currency }}</dd></div>
          <div class="flex justify-between"><dt class="text-[#6b6e65]">Balans</dt><dd :class="exchangeBalance.balanced ? 'text-green-700 font-semibold' : 'text-amber-700'">{{ exchangeBalance.balanced ? "Balanserad ✓" : "Måste matcha" }}</dd></div>
        </dl>

        <button
          type="button"
          :disabled="submitting"
          class="w-full py-2.5 px-4 rounded-xl bg-[#1c1e1a] text-white text-sm font-semibold hover:bg-[#31342d] disabled:opacity-40 transition-colors"
          @click="confirmCurrentForm"
        >
          {{ submitting ? "Bekräftar…" : "Bekräfta & lås dokument" }}
        </button>

        <div v-if="lastConfirmed" class="bg-[#f3f6df] border border-[#dce4a8] rounded-xl p-3 text-xs space-y-1">
          <div class="font-semibold">Bekräftad: {{ lastConfirmed.reference_name }}</div>
          <div>Snapshot: {{ lastConfirmed.snapshot }}</div>
          <div v-if="lastConfirmed.billing_record">Fakturaunderlag: {{ lastConfirmed.billing_record }}</div>
        </div>
      </aside>
    </div>

    <!-- Barcode Quantity Confirmation Modal (Rev. 21 p. 71) -->
    <div v-if="barcodeConfirm" class="fixed inset-0 bg-black/40 z-50 flex items-center justify-center p-4">
      <div class="bg-white rounded-2xl max-w-sm w-full p-5 space-y-3">
        <h3 class="font-bold text-base">Bekräfta antal från streckkod</h3>
        <div class="text-xs text-[#6b6e65]">{{ barcodeConfirm.item_code }} · {{ barcodeConfirm.item_name }}</div>
        <div class="grid grid-cols-2 gap-2 text-xs">
          <label class="block">
            <span>Antal</span>
            <input v-model.number="barcodeConfirm.qty" type="number" min="1" class="mt-1 w-full rounded-lg border border-[#e5e6df] px-2.5 py-1.5 text-sm" />
          </label>
          <label class="block">
            <span>Varav testare</span>
            <input v-model.number="barcodeConfirm.tester_qty" type="number" min="0" class="mt-1 w-full rounded-lg border border-[#e5e6df] px-2.5 py-1.5 text-sm" />
          </label>
        </div>
        <div class="flex justify-end gap-2 pt-2">
          <Button variant="subtle" @click="barcodeConfirm = null">Avbryt</Button>
          <Button variant="solid" @click="confirmBarcodeQty">Lägg till</Button>
        </div>
      </div>
    </div>

    <!-- Document History Modal -->
    <div v-if="showHistoryModal" class="fixed inset-0 bg-black/40 z-50 flex items-center justify-center p-4">
      <div class="bg-white rounded-2xl max-w-2xl w-full p-6 space-y-4 max-h-[85vh] overflow-y-auto">
        <div class="flex items-center justify-between">
          <h2 class="font-bold text-lg">Dokumenthistorik (låsta versioner)</h2>
          <button type="button" class="text-sm text-[#6b6e65]" @click="showHistoryModal = false">Stäng</button>
        </div>
        <div v-if="!historyRows.length" class="text-sm text-[#6b6e65]">Inga bekräftade dokument ännu.</div>
        <div v-else class="divide-y divide-[#efefe9] text-xs">
          <div v-for="h in historyRows" :key="h.name" class="py-2.5 flex items-center justify-between gap-2">
            <div>
              <div class="font-semibold">{{ h.source_name }} · Rev {{ h.revision_number }} ({{ h.form_type }})</div>
              <div class="text-[#6b6e65]">{{ h.customer }} · {{ h.confirmed_at }} · Signerad av {{ h.signer_name }}</div>
            </div>
            <Badge theme="gray" variant="subtle">{{ h.currency }} · {{ h.language }}</Badge>
          </div>
        </div>
      </div>
    </div>
  </div>
</template>