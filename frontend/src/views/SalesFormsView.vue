<script setup>
import { computed, onMounted, reactive, ref, watch } from "vue";
import { useRoute } from "vue-router";
import PageHeader from "../components/PageHeader.vue";
import StepCard from "../components/StepCard.vue";
import StatusPill from "../components/StatusPill.vue";
import { callCrmApi, makeIdempotencyKey } from "../lib/api";
import { crmState } from "../lib/context";
import { clearFormDraft, getFormDraft, saveFormDraft } from "../lib/drafts";

const route = useRoute();
const TABS = [
  { id: "trial", label: "Testorder", subtitle: "En enkel start för nästa återförsäljare.", summaryTitle: "Provöversikt", cta: "Bekräfta & spara testorder" },
  { id: "sales", label: "Försäljningsorder", subtitle: "Ställ, lådor och påfyllnad med 30 dagar netto.", summaryTitle: "Orderöversikt", cta: "Bekräfta & spara försäljningsorder" },
  { id: "settlement", label: "Testavstämning", subtitle: "Stäm av mottagna testvaror i sex tydliga kolumner.", summaryTitle: "Avstämningsöversikt", cta: "Bekräfta & spara avstämning" },
  { id: "exchange", label: "Byte", subtitle: "Lika antal inom Pocket eller Mini utan mellanskillnad.", summaryTitle: "Bytesöversikt", cta: "Bekräfta & spara byte" },
];

const activeTab = ref(String(route.query.tab || "trial"));
const currentTabMeta = computed(() => TABS.find((t) => t.id === activeTab.value) || TABS[0]);

const customers = ref([]);
const products = ref([]);
const presets = ref([]);
const openStands = ref([]);
const settleableMap = ref({});
const showCustomerDetails = ref(false);
const showStockCheck = ref(false);
const stockOverview = ref([]);
const showPreviewModal = ref(false);

const selectedItemCode = ref("");
const addQty = ref(12);
const addTesters = ref(0);
const selectedPresetName = ref("");

const mixedBox = reactive({ category: "Pocket", itemA: "", itemB: "" });

const barcodeInput = ref("");
const barcodeConfirm = ref(null);

const exInItemCode = ref("");
const exInQty = ref(1);
const exInTester = ref(false);
const exInDamaged = ref(false);
const exInReason = ref("");

const visitMode = ref("new");
const visitDate = ref(new Date().toISOString().slice(0, 10));
const visitTime = ref("");

const sigCanvas = ref(null);
const isDrawing = ref(false);
const signerRole = ref("Customer");
const signerName = ref("");
const reviewConfirmed = ref(false);
const signatureDataUrl = ref("");
const signedSnapshotKey = ref("");

const submitting = ref(false);
const notice = ref("");
const errorMsg = ref("");
const savedDraftBanner = ref(null);
const lastConfirmed = ref(null);
const showHistoryModal = ref(false);
const historyRows = ref([]);

const draft = reactive({
  customer: String(route.query.shop || ""),
  signed_date: new Date().toISOString().slice(0, 10),
  salesperson_name: "",
  order_source: "Butiksbesök",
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
  trial_order: "",
  settled_stands: [],
  settlement_rows: [],
  incoming_items: [],
});

const selectedShop = computed(() => customers.value.find((c) => c.name === draft.customer));

const totals = computed(() => {
  let pocketQty = 0;
  let miniQty = 0;
  let pocketTesters = 0;
  let miniTesters = 0;
  let gross = 0;
  for (const row of draft.items) {
    const qty = Number(row.qty || 0);
    const testers = Number(row.tester_qty || 0);
    const rate = Number(row.rate || 0);
    if (row.custom_type === "Pocket") {
      pocketQty += qty;
      pocketTesters += testers;
    } else if (row.custom_type === "Mini") {
      miniQty += qty;
      miniTesters += testers;
    }
    gross += qty * rate;
  }
  const afterFixed = Math.max(0, gross - Number(draft.fixed_discount || 0));
  const pctDisc = Math.round(afterFixed * (Number(draft.pct_discount || 0) / 100) * 100) / 100;
  const net = Math.round((afterFixed - pctDisc) * 100) / 100;
  return {
    pocketQty,
    miniQty,
    pocketTesters,
    miniTesters,
    testers: pocketTesters + miniTesters,
    gross: Math.round(gross * 100) / 100,
    pctDisc,
    net,
  };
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
  ctx.strokeStyle = "#111827";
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
  saveFormDraft(activeTab.value, { label: currentTabMeta.value.label, ...JSON.parse(JSON.stringify(draft)) });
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
  const slots = pr.preset_items || pr.items || [];
  draft.stands.push({
    container_template: pr.container_template || "Pocket Small Stand",
    stand_label: pr.preset_name || pr.name,
    slots,
  });
  for (const s of slots) {
    const ic = s.item_code || s.item;
    const prod = products.value.find((p) => p.item_code === ic);
    const rate = prod ? (draft.currency === "DKK" ? Number(prod.price_dkk || 0) : Number(prod.price_sek || 0)) : 0;
    draft.items.push({
      item_code: ic,
      item_name: prod?.item_name || ic,
      custom_type: prod?.custom_type || "Pocket",
      qty: Number(s.custom_slot_qty || s.qty || 6),
      tester_qty: Number(s.custom_tester_qty || s.tester_qty || 0),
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
    const res = await callCrmApi("miniperfumes_crm.api.presets.resolve_barcode_api", { barcode: code }, { httpMethod: "GET" });
    if (res?.found && res.kind === "item" && res.item) {
      const it = res.item;
      barcodeConfirm.value = {
        item_code: it.item_code || it.name,
        item_name: it.item_name || it.item_code,
        custom_type: it.custom_type || "Pocket",
        rate: draft.currency === "DKK" ? Number(it.price_dkk || 0) : Number(it.price_sek || 0),
        qty: 12,
        tester_qty: 0,
      };
      barcodeInput.value = "";
    } else if (res?.found && res.kind === "preset_version" && res.preset_version) {
      const pv = res.preset_version;
      draft.stands.push({
        container_template: pv.container_template || "Pocket Small Stand",
        stand_label: `${pv.order_preset} (${pv.config_barcode})`,
        slots: pv.slots || [],
      });
      for (const s of pv.slots || []) {
        const prod = products.value.find((p) => p.item_code === s.item_code);
        const rate = prod ? (draft.currency === "DKK" ? Number(prod.price_dkk || 0) : Number(prod.price_sek || 0)) : 0;
        draft.items.push({
          item_code: s.item_code,
          item_name: s.item_name || prod?.item_name || s.item_code,
          custom_type: s.item_type || prod?.custom_type || "Pocket",
          qty: Number(s.qty || 6),
          tester_qty: Number(s.tester_qty || 0),
          rate,
        });
      }
      barcodeInput.value = "";
      notice.value = `Ställstreckkod ${pv.config_barcode} inläst (${pv.order_preset}).`;
      saveLocalDraft();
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

async function toggleInlineStockCheck() {
  showStockCheck.value = !showStockCheck.value;
  if (showStockCheck.value) {
    try {
      const res = await callCrmApi(
        "miniperfumes_crm.api.stock.get_stock_overview",
        { location: draft.warehouse, condition: "Saleable" },
        { httpMethod: "GET" }
      );
      stockOverview.value = res?.items || [];
    } catch {
      stockOverview.value = [];
    }
  }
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
          signed_date: draft.signed_date,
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
          signed_date: draft.signed_date,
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
  draft.salesperson_name = crmState.context?.user?.full_name || "";
  const [c, p, pr] = await Promise.all([
    callCrmApi("miniperfumes_crm.api.customers.list_customers", { limit: 300 }, { httpMethod: "GET" }).catch(() => []),
    callCrmApi("miniperfumes_crm.api.products.list_products", {}, { httpMethod: "GET" }).catch(() => []),
    callCrmApi("miniperfumes_crm.api.presets.list_presets", {}, { httpMethod: "GET" }).catch(() => []),
  ]);
  customers.value = c || [];
  products.value = p || [];
  presets.value = pr || [];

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
      // ignore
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
  <div class="space-y-6">
    <!-- Page Header (DESIGNFÖRSLAG 10) -->
    <PageHeader
      eyebrow="Skapa formulär"
      :title="currentTabMeta.label"
      :subtitle="currentTabMeta.subtitle"
    >
      <template #actions>
        <button type="button" class="mp-btn-secondary" @click="openHistory">Dokumenthistorik</button>
        <button type="button" class="mp-btn-secondary" @click="startFreshDraft">Tomt formulär</button>
        <button type="button" class="mp-btn-secondary" @click="saveLocalDraft">Spara utkast</button>
      </template>
    </PageHeader>

    <!-- Underline Lime Tab Bar (DESIGNFÖRSLAG 10) -->
    <div class="border-b border-[#e8e8e2] flex flex-wrap gap-7">
      <button
        v-for="tab in TABS"
        :key="tab.id"
        type="button"
        @click="activeTab = tab.id"
        :class="[
          'pb-3 text-[14px] transition-colors border-b-2 -mb-[1px]',
          activeTab === tab.id
            ? 'border-[#b8cf30] text-[#111827] font-semibold'
            : 'border-transparent text-[#7c7f74] hover:text-[#111827] font-medium',
        ]"
      >
        {{ tab.label }}
      </button>
    </div>

    <!-- Saved Draft Prompt (View 48) -->
    <div v-if="savedDraftBanner" class="bg-[#f2f6dc] border border-[#dce4a8] rounded-2xl px-5 py-4 flex flex-wrap items-center justify-between gap-3 text-[13.5px]">
      <div>
        <strong>Sparat utkast hittades</strong> för {{ savedDraftBanner.customer || "valt formulär" }} ({{ (savedDraftBanner.items || []).length }} rader).
      </div>
      <div class="flex gap-2">
        <button type="button" class="mp-btn-sm" @click="startFreshDraft">Börja nytt</button>
        <button type="button" class="mp-btn-primary py-1.5 text-xs" @click="continueDraft">Fortsätt utkast</button>
      </div>
    </div>

    <div v-if="notice" class="bg-[#f2f6dc] border border-[#dce4a8] text-[#3f4a14] text-[13px] px-4 py-3 rounded-xl">{{ notice }}</div>
    <div v-if="errorMsg" class="bg-red-50 border border-red-200 text-red-700 text-[13px] px-4 py-3 rounded-xl">{{ errorMsg }}</div>

    <!-- Two-Column DESIGNFÖRSLAG 10 Layout (8 / 4) -->
    <div class="grid grid-cols-1 lg:grid-cols-12 gap-6 items-start">
      <div class="lg:col-span-8 space-y-5">
        <!-- STEP 1: Kund & butik -->
        <StepCard
          step="1"
          title="Kund & butik"
          subtitle="Sök och välj en butik. Företaget kopplas automatiskt."
        >
          <div>
            <label class="mp-label">Butik *</label>
            <select v-model="draft.customer" class="mp-input">
              <option value="">Välj butik…</option>
              <option v-for="c in customers" :key="c.name" :value="c.name">
                {{ c.custom_store_name || c.customer_name }} ({{ c.custom_city || c.territory }})
              </option>
            </select>
          </div>

          <!-- Linked Company Preview Card (exact DESIGNFÖRSLAG 10 motif) -->
          <div v-if="selectedShop" class="rounded-xl border border-[#ecece6] bg-[#fafaf8] p-4 space-y-3">
            <div class="flex flex-wrap items-center justify-between gap-3">
              <div class="flex items-center gap-3 min-w-0">
                <div class="w-9 h-9 rounded-xl bg-[#eeeee8] text-[#3c4037] text-xs font-bold flex items-center justify-center shrink-0">
                  {{ selectedShop.territory === "Denmark" ? "DK" : "SE" }}
                </div>
                <div class="min-w-0">
                  <div class="text-[14px] font-semibold text-[#111827] truncate">
                    {{ selectedShop.custom_store_name || selectedShop.customer_name }}
                  </div>
                  <div class="text-[12px] text-[#7c7f74] truncate">
                    {{ selectedShop.custom_organization_number || "Org.nr ej angivet" }} · {{ selectedShop.custom_city || selectedShop.territory }} · {{ selectedShop.territory === "Denmark" ? "Danmark" : "Sverige" }}
                  </div>
                </div>
              </div>
              <StatusPill tone="sage">
                {{ draft.currency }} · {{ draft.currency === "DKK" ? "Dansk prislista" : "Svensk prislista" }}
              </StatusPill>
            </div>

            <button
              type="button"
              class="text-[12.5px] font-medium text-[#5c6055] hover:text-[#111827] inline-flex items-center gap-1"
              @click="showCustomerDetails = !showCustomerDetails"
            >
              <span>{{ showCustomerDetails ? "▾" : "▸" }}</span>
              <span>Visa kunduppgifter</span>
            </button>

            <div v-if="showCustomerDetails" class="pt-2 border-t border-[#e8e8e2] grid grid-cols-1 sm:grid-cols-2 gap-2 text-[12.5px] text-[#5c6055]">
              <div><span class="text-[#8b8e83]">E-post:</span> {{ selectedShop.email_id || "—" }}</div>
              <div><span class="text-[#8b8e83]">Telefon:</span> {{ selectedShop.mobile_no || "—" }}</div>
              <div><span class="text-[#8b8e83]">Status:</span> {{ selectedShop.custom_crm_status || "Ingen status" }}</div>
              <div><span class="text-[#8b8e83]">Uppföljning:</span> {{ selectedShop.custom_next_followup_date || "—" }}</div>
            </div>
          </div>

          <!-- Metadata Grid matching PDF -->
          <div class="grid grid-cols-1 sm:grid-cols-2 gap-4">
            <div>
              <label class="mp-label">Datum</label>
              <input v-model="draft.signed_date" type="date" class="mp-input" />
            </div>
            <div>
              <label class="mp-label">Säljarens namn</label>
              <input v-model="draft.salesperson_name" class="mp-input" />
            </div>
            <div>
              <label class="mp-label">{{ activeTab === "settlement" ? "Returer tas emot i" : "Utlämningslager" }}</label>
              <select v-if="activeTab !== 'settlement'" v-model="draft.warehouse" class="mp-input">
                <option v-for="loc in (crmState.locations.length ? crmState.locations : [{ name: 'Main warehouse - LV' }])" :key="loc.name" :value="loc.name">
                  {{ loc.name }}
                </option>
              </select>
              <select v-else v-model="draft.return_location" class="mp-input">
                <option v-for="loc in (crmState.locations.length ? crmState.locations : [{ name: 'Main warehouse - LV' }])" :key="loc.name" :value="loc.name">
                  {{ loc.name }}
                </option>
              </select>
            </div>
            <div>
              <label class="mp-label">Orderkälla</label>
              <select v-model="draft.order_source" class="mp-input">
                <option value="Butiksbesök">Butiksbesök</option>
                <option value="Telefon">Telefon</option>
                <option value="E-post">E-post</option>
                <option value="Mässa">Mässa</option>
              </select>
            </div>
            <div v-if="activeTab === 'trial' || activeTab === 'sales'">
              <label class="mp-label">Leverans</label>
              <select v-model="draft.delivery_method" class="mp-input">
                <option value="Levererat på plats">Levererat på plats</option>
                <option value="Skickas med frakt">Skickas med frakt (PostNord / lager)</option>
                <option value="Levereras senare">Levereras senare</option>
              </select>
            </div>
            <div v-if="activeTab === 'trial'">
              <label class="mp-label">Testperiod</label>
              <select v-model.number="draft.trial_days" class="mp-input">
                <option v-for="d in (crmState.context?.settings?.allowed_trial_days || [30, 60])" :key="d" :value="d">
                  {{ d }} dagar
                </option>
              </select>
            </div>
          </div>

          <!-- Soft Olive Trial Clock Info Banner -->
          <div v-if="activeTab === 'trial'" class="rounded-xl bg-[#f4f6e9] border border-[#e3e8c6] px-4 py-3 text-[12.5px] text-[#4c5627]">
            Testperioden börjar på det signerade testorderdatumet. Leverans ändrar inte perioden.
          </div>

          <!-- Koppla till besök -->
          <div class="pt-4 border-t border-[#f0f0eb] space-y-3">
            <div>
              <label class="mp-label">Koppla till besök</label>
              <select v-model="visitMode" class="mp-input">
                <option value="new">Nytt besök (sparas vid bekräftelse)</option>
                <option value="none">Ingen besökskoppling</option>
              </select>
            </div>
            <div v-if="visitMode === 'new'" class="grid grid-cols-1 sm:grid-cols-2 gap-4">
              <div>
                <label class="mp-label">Besöksdatum</label>
                <input v-model="visitDate" type="date" class="mp-input" />
              </div>
              <div>
                <label class="mp-label">Klockslag · svensk/dansk tid (valfritt)</label>
                <input v-model="visitTime" type="time" class="mp-input" />
              </div>
            </div>
          </div>
        </StepCard>

        <!-- STEP 2A: Produkter & ställ (Trial / Sales / Exchange OUT) -->
        <StepCard
          v-if="activeTab !== 'settlement'"
          step="2"
          :title="activeTab === 'exchange' ? 'Utgående produkter (till butik)' : 'Produkter & ställ'"
          :subtitle="activeTab === 'exchange' ? 'Välj vilka produkter kunden får med sig.' : 'Lägg till förvalda ställ, blandlådor eller enskilda dofter.'"
        >
          <template #headerRight>
            <button type="button" class="mp-btn-sm" @click="toggleInlineStockCheck">
              {{ showStockCheck ? "Dölj lagersaldo" : "Lager för ordern" }}
            </button>
          </template>

          <!-- Collapsible Inline Stock Check -->
          <div v-if="showStockCheck" class="rounded-xl bg-[#fafaf8] border border-[#e8e8e2] p-4 text-[12.5px] space-y-2">
            <div class="font-semibold text-[#111827]">Tillgängligt i {{ draft.warehouse }}</div>
            <div v-if="!stockOverview.length" class="text-[#7c7f74]">Inga lagersaldon hittades.</div>
            <div v-else class="grid grid-cols-2 sm:grid-cols-3 gap-2 max-h-40 overflow-y-auto">
              <div v-for="st in stockOverview.slice(0, 18)" :key="st.item_code" class="flex justify-between bg-white px-2.5 py-1.5 rounded-lg border border-[#efefe9]">
                <span class="truncate">{{ st.item_code }}</span>
                <strong class="tabular-nums">{{ st.available_qty }}</strong>
              </div>
            </div>
          </div>

          <!-- Barcode Quick Scan Bar -->
          <form class="flex flex-wrap gap-2.5" @submit.prevent="lookupBarcode">
            <input
              v-model="barcodeInput"
              placeholder="Skanna eller skriv streckkod (produkt eller ställ)…"
              class="mp-input flex-1 min-w-[220px]"
            />
            <button type="submit" class="mp-btn-secondary">Läs streckkod</button>
          </form>

          <!-- Preset Stand & Mixed Box Builders (clean, spacious, ZERO clipped labels) -->
          <div v-if="activeTab === 'trial' || activeTab === 'sales'" class="space-y-4">
            <div class="rounded-xl bg-[#fafaf8] border border-[#ecece6] p-4 space-y-3">
              <div class="text-[12.5px] font-semibold text-[#111827]">Förvalt ställpaket (Preset)</div>
              <div class="flex flex-wrap gap-2.5">
                <select v-model="selectedPresetName" class="mp-input flex-1 min-w-[220px]">
                  <option value="">Välj förvalt ställ…</option>
                  <option v-for="pr in presets" :key="pr.name" :value="pr.name">
                    {{ pr.preset_name || pr.name }} ({{ pr.container_template }})
                  </option>
                </select>
                <button type="button" class="mp-btn-secondary" @click="addPresetStand">+ Lägg till ställ</button>
              </div>
            </div>

            <div class="rounded-xl bg-[#fafaf8] border border-[#ecece6] p-4 space-y-3">
              <div class="text-[12.5px] font-semibold text-[#111827]">Blandlåda (Pocket 12+12 eller Mini 6+6)</div>
              <div class="grid grid-cols-1 sm:grid-cols-3 gap-3">
                <select v-model="mixedBox.category" class="mp-input">
                  <option value="Pocket">Pocket (12 + 12)</option>
                  <option value="Mini">Mini (6 + 6)</option>
                </select>
                <select v-model="mixedBox.itemA" class="mp-input">
                  <option value="">Välj doft A…</option>
                  <option v-for="p in products.filter((x) => x.custom_type === mixedBox.category)" :key="p.item_code" :value="p.item_code">
                    {{ p.item_code }} — {{ p.item_name }}
                  </option>
                </select>
                <select v-model="mixedBox.itemB" class="mp-input">
                  <option value="">Välj doft B…</option>
                  <option v-for="p in products.filter((x) => x.custom_type === mixedBox.category)" :key="p.item_code" :value="p.item_code">
                    {{ p.item_code }} — {{ p.item_name }}
                  </option>
                </select>
              </div>
              <div class="flex justify-end">
                <button type="button" class="mp-btn-secondary" @click="addMixedBox">+ Lägg till blandlåda</button>
              </div>
            </div>
          </div>

          <!-- Single Product Adder -->
          <div class="grid grid-cols-1 sm:grid-cols-12 gap-3 items-end">
            <div class="sm:col-span-6">
              <label class="mp-label">Enskild produkt</label>
              <select v-model="selectedItemCode" class="mp-input">
                <option value="">Välj produkt…</option>
                <option v-for="p in products" :key="p.item_code" :value="p.item_code">
                  {{ p.item_code }} — {{ p.item_name }} ({{ draft.currency === "DKK" ? p.price_dkk : p.price_sek }} {{ draft.currency }})
                </option>
              </select>
            </div>
            <div class="sm:col-span-2">
              <label class="mp-label">Antal</label>
              <input v-model.number="addQty" type="number" min="1" class="mp-input" />
            </div>
            <div v-if="activeTab !== 'exchange'" class="sm:col-span-2">
              <label class="mp-label">Testare</label>
              <input v-model.number="addTesters" type="number" min="0" class="mp-input" />
            </div>
            <div :class="activeTab === 'exchange' ? 'sm:col-span-4' : 'sm:col-span-2'">
              <button type="button" class="mp-btn-primary w-full h-11" @click="addItemLine">+ Lägg till</button>
            </div>
          </div>

          <!-- Itemized Table -->
          <div v-if="draft.items.length" class="overflow-x-auto pt-2">
            <table class="w-full text-left border-collapse text-[13.5px]">
              <thead>
                <tr class="border-b border-[#efefe9] text-[11.5px] text-[#8b8e83]">
                  <th class="pb-2.5 font-medium">Produkt</th>
                  <th class="pb-2.5 font-medium text-right">Antal</th>
                  <th v-if="activeTab !== 'exchange'" class="pb-2.5 font-medium text-right">Testare</th>
                  <th v-if="activeTab !== 'exchange'" class="pb-2.5 font-medium text-right">Pris</th>
                  <th class="pb-2.5 text-right"></th>
                </tr>
              </thead>
              <tbody class="divide-y divide-[#f2f2ec]">
                <tr v-for="(row, idx) in draft.items" :key="idx">
                  <td class="py-3 pr-3">
                    <div class="font-semibold text-[#111827]">{{ row.item_code }}</div>
                    <div class="text-[12px] text-[#7c7f74]">{{ row.item_name }} · {{ row.custom_type }}</div>
                  </td>
                  <td class="py-3 px-2 text-right font-semibold tabular-nums">{{ row.qty }} st</td>
                  <td v-if="activeTab !== 'exchange'" class="py-3 px-2 text-right text-[#6b6e65] tabular-nums">{{ row.tester_qty }} st</td>
                  <td v-if="activeTab !== 'exchange'" class="py-3 px-2 text-right tabular-nums">{{ row.rate }} {{ draft.currency }}</td>
                  <td class="py-3 pl-2 text-right">
                    <button type="button" class="text-[12px] text-[#9b2c2c] hover:underline" @click="removeLine(idx)">Ta bort</button>
                  </td>
                </tr>
              </tbody>
            </table>
          </div>
        </StepCard>

        <!-- STEP 2B: Exchange Incoming Items -->
        <StepCard
          v-if="activeTab === 'exchange'"
          step="3"
          title="Inkommande produkter (från butik)"
          subtitle="Antalet måste matcha exakt inom Pocket och inom Mini."
        >
          <template #headerRight>
            <StatusPill :tone="exchangeBalance.balanced ? 'sage' : 'amber'">
              Pocket {{ exchangeBalance.outP }}/{{ exchangeBalance.inP }} · Mini {{ exchangeBalance.outM }}/{{ exchangeBalance.inM }}
            </StatusPill>
          </template>

          <div class="grid grid-cols-1 sm:grid-cols-12 gap-3 items-end">
            <div class="sm:col-span-5">
              <label class="mp-label">Returprodukt</label>
              <select v-model="exInItemCode" class="mp-input">
                <option value="">Välj produkt…</option>
                <option v-for="p in products" :key="p.item_code" :value="p.item_code">{{ p.item_code }} — {{ p.item_name }} ({{ p.custom_type }})</option>
              </select>
            </div>
            <div class="sm:col-span-2">
              <label class="mp-label">Antal</label>
              <input v-model.number="exInQty" type="number" min="1" class="mp-input" />
            </div>
            <div class="sm:col-span-3 flex items-center gap-4 h-11 text-[13px]">
              <label class="inline-flex items-center gap-1.5 cursor-pointer"><input v-model="exInTester" type="checkbox" /> Testare</label>
              <label class="inline-flex items-center gap-1.5 cursor-pointer"><input v-model="exInDamaged" type="checkbox" /> Skadad</label>
            </div>
            <div class="sm:col-span-2">
              <button type="button" class="mp-btn-primary w-full h-11" @click="addExchangeIncoming">+ Retur</button>
            </div>
          </div>

          <div v-if="exInDamaged">
            <label class="mp-label">Skadeorsak (routas till skadat lager)</label>
            <input v-model="exInReason" placeholder="T.ex. Tillverkningsfel eller trasig spray" class="mp-input" />
          </div>

          <div v-if="draft.incoming_items.length" class="divide-y divide-[#f2f2ec] text-[13.5px]">
            <div v-for="(row, idx) in draft.incoming_items" :key="idx" class="py-3 flex items-center justify-between gap-2">
              <div class="flex items-center gap-2 flex-wrap">
                <strong class="text-[#111827]">{{ row.item_code }}</strong>
                <span class="text-[#7c7f74]">({{ row.custom_type }}) · {{ row.qty }} st</span>
                <StatusPill v-if="row.is_damaged" tone="rose">Skadad</StatusPill>
                <StatusPill v-else-if="row.is_tester" tone="amber">Testare</StatusPill>
              </div>
              <button type="button" class="text-[12px] text-[#9b2c2c] hover:underline" @click="draft.incoming_items.splice(idx, 1)">Ta bort</button>
            </div>
          </div>
        </StepCard>

        <!-- STEP 2C: Trial Settlement 6 Swedish Buckets -->
        <StepCard
          v-if="activeTab === 'settlement'"
          step="2"
          title="Stäm av mottagna testvaror"
          subtitle="Endast varor som bekräftats mottagna i butik kan stämmas av."
        >
          <div class="flex flex-wrap gap-3">
            <select v-model="draft.trial_order" class="mp-input flex-1 min-w-[220px]">
              <option value="">Välj aktiv testorder…</option>
              <option v-for="ord in [...new Set(openStands.map((s) => s.source_order))]" :key="ord" :value="ord">{{ ord }}</option>
            </select>
            <button type="button" class="mp-btn-secondary" @click="loadSettleableTrialRows">Hämta mottagna varor</button>
          </div>

          <div v-if="openStands.length" class="space-y-2 text-[13px]">
            <div class="font-medium text-[#5c6055]">Markera ställ som avslutas nu (övriga ställ förblir öppna med ursprungligt slutdatum):</div>
            <div class="flex flex-wrap gap-2">
              <label v-for="st in openStands" :key="st.name" class="inline-flex items-center gap-2 px-3 py-2 rounded-xl border border-[#e8e8e2] bg-[#fafaf8] cursor-pointer">
                <input type="checkbox" :value="st.name" v-model="draft.settled_stands" />
                <span><strong>{{ st.stand_label }}</strong> (slut {{ st.trial_end_date }})</span>
              </label>
            </div>
          </div>

          <div v-if="draft.settlement_rows.length" class="overflow-x-auto">
            <table class="w-full text-[12.5px] text-left border-collapse">
              <thead>
                <tr class="text-[#8b8e83] border-b border-[#efefe9]">
                  <th class="py-2.5 pr-2 font-medium">Produkt</th>
                  <th class="py-2.5 pr-2 font-medium">Mottaget</th>
                  <th class="py-2.5 pr-1 font-medium">Sålt/behålls</th>
                  <th class="py-2.5 pr-1 font-medium">Retur säljb.</th>
                  <th class="py-2.5 pr-1 font-medium">Retur test.</th>
                  <th class="py-2.5 pr-1 font-medium">Skadade</th>
                  <th class="py-2.5 pr-1 font-medium">Saknas</th>
                  <th class="py-2.5 font-medium">Kvar test</th>
                </tr>
              </thead>
              <tbody class="divide-y divide-[#f2f2ec]">
                <tr v-for="r in draft.settlement_rows" :key="r.item_code">
                  <td class="py-2.5 pr-2 font-semibold">{{ r.item_code }}</td>
                  <td class="py-2.5 pr-2 font-bold tabular-nums">{{ r.received_qty }}</td>
                  <td class="py-2 pr-1"><input v-model.number="r.qty_sold_retained" type="number" min="0" class="w-16 h-9 rounded-lg border border-[#e1e2da] px-2" /></td>
                  <td class="py-2 pr-1"><input v-model.number="r.qty_returned_saleable" type="number" min="0" class="w-16 h-9 rounded-lg border border-[#e1e2da] px-2" /></td>
                  <td class="py-2 pr-1"><input v-model.number="r.qty_returned_testers" type="number" min="0" class="w-16 h-9 rounded-lg border border-[#e1e2da] px-2" /></td>
                  <td class="py-2 pr-1"><input v-model.number="r.qty_damaged_return" type="number" min="0" class="w-16 h-9 rounded-lg border border-[#e1e2da] px-2" /></td>
                  <td class="py-2 pr-1"><input v-model.number="r.qty_missing" type="number" min="0" class="w-16 h-9 rounded-lg border border-[#e1e2da] px-2" /></td>
                  <td class="py-2"><input v-model.number="r.qty_remaining_on_trial" type="number" min="0" class="w-16 h-9 rounded-lg border border-[#e1e2da] px-2" /></td>
                </tr>
              </tbody>
            </table>
          </div>
        </StepCard>

        <!-- STEP 3: Rabatt & kommentar (Trial & Sales) -->
        <StepCard
          v-if="activeTab === 'trial' || activeTab === 'sales'"
          step="3"
          title="Rabatt & kommentar"
          subtitle="Fast rabattbelopp dras alltid först, därefter procentrabatt på återstoden."
        >
          <div class="grid grid-cols-1 sm:grid-cols-2 gap-4">
            <div>
              <label class="mp-label">1. Fast rabattbelopp ({{ draft.currency }})</label>
              <input v-model.number="draft.fixed_discount" type="number" min="0" class="mp-input" />
            </div>
            <div>
              <label class="mp-label">2. Procentrabatt på återstoden</label>
              <div class="flex items-center gap-2">
                <button
                  v-for="pct in [0, 5, 10]"
                  :key="pct"
                  type="button"
                  @click="draft.pct_discount = pct"
                  :class="['h-11 px-3.5 rounded-xl border text-[13.5px] font-medium transition-colors', draft.pct_discount === pct ? 'bg-[#eff4cf] border-[#b8cf30] text-[#111827] font-semibold' : 'bg-white border-[#e1e2da] text-[#5c6055]']"
                >
                  {{ pct }} %
                </button>
                <input v-model.number="draft.pct_discount" type="number" min="0" max="100" class="mp-input w-20 text-center" />
              </div>
            </div>
          </div>

          <div>
            <label class="mp-label">Kommentar (intern / följer med besöket)</label>
            <textarea v-model="draft.comment" rows="2" placeholder="Valfri anteckning…" class="mp-textarea" />
          </div>
        </StepCard>

        <!-- STEP 4: Signering & bekräftelse -->
        <StepCard
          :step="activeTab === 'settlement' ? 3 : 4"
          title="Signering & bekräftelse"
          subtitle="Kontrollera uppgifterna, skriv under och lås dokumentet."
        >
          <template #headerRight>
            <div class="inline-flex p-1 rounded-xl bg-[#f3f3ee]">
              <button type="button" @click="signerRole = 'Customer'" :class="['px-3 py-1.5 rounded-lg text-[12.5px] font-medium transition-colors', signerRole === 'Customer' ? 'bg-white text-[#111827] shadow-sm' : 'text-[#6b6e65]']">Kunden</button>
              <button type="button" @click="signerRole = 'Salesperson'" :class="['px-3 py-1.5 rounded-lg text-[12.5px] font-medium transition-colors', signerRole === 'Salesperson' ? 'bg-white text-[#111827] shadow-sm' : 'text-[#6b6e65]']">Säljaren</button>
            </div>
          </template>

          <div v-if="signatureInvalidated" class="rounded-xl bg-[#fef3d6] border border-[#f5d58c] text-[#7a4f06] text-[13px] px-4 py-3">
            Innehållet har ändrats efter signering. Kontrollera dokumentet, rensa signaturen och skriv under igen.
          </div>

          <div>
            <label class="mp-label">Namnförtydligande *</label>
            <input v-model="signerName" placeholder="För- och efternamn" class="mp-input" />
          </div>

          <div class="space-y-2">
            <div class="flex items-center justify-between text-[12.5px] text-[#6b6e65]">
              <span>{{ signerRole === "Customer" ? "Kundens underskrift" : "Säljarens underskrift" }}</span>
              <button type="button" class="underline hover:text-[#111827]" @click="clearSignature">Rensa signatur</button>
            </div>
            <canvas
              ref="sigCanvas"
              width="560"
              height="136"
              class="w-full h-[136px] rounded-xl border border-dashed border-[#cfd2c5] bg-[#fafaf8] touch-none cursor-crosshair"
              @mousedown="startDraw"
              @mousemove="moveDraw"
              @mouseup="endDraw"
              @mouseleave="endDraw"
              @touchstart.prevent="startDraw"
              @touchmove.prevent="moveDraw"
              @touchend.prevent="endDraw"
            />
          </div>

          <label class="flex items-center gap-2.5 text-[13.5px] text-[#111827] cursor-pointer pt-1">
            <input v-model="reviewConfirmed" type="checkbox" class="w-4 h-4 rounded accent-[#111827]" />
            <span>Jag har kontrollerat uppgifterna ovan och bekräftar dokumentet.</span>
          </label>
        </StepCard>
      </div>

      <!-- Sticky Right Summary Panel (EXACT DESIGNFÖRSLAG 10 Olive Header + White Breakdown) -->
      <aside class="lg:col-span-4 mp-card overflow-hidden lg:sticky lg:top-20">
        <div class="bg-[#f2f6dc] border-b border-[#e2e9bc] px-6 py-5">
          <div class="text-[10.5px] font-semibold tracking-[0.14em] uppercase text-[#6a762b]">
            Din översikt
          </div>
          <h3 class="text-[19px] font-bold text-[#111827] mt-0.5">{{ currentTabMeta.summaryTitle }}</h3>
        </div>

        <div class="p-6 space-y-5">
          <dl v-if="activeTab === 'trial' || activeTab === 'sales'" class="text-[13.5px] space-y-2.5">
            <div class="flex justify-between gap-2">
              <dt class="text-[#7c7f74]">Ställ</dt>
              <dd class="font-semibold text-[#111827] tabular-nums">{{ draft.stands.length }} st</dd>
            </div>
            <div class="flex justify-between gap-2">
              <dt class="text-[#7c7f74]">Antal</dt>
              <dd class="font-semibold text-[#111827] tabular-nums text-right">Pocket {{ totals.pocketQty }} st · Mini {{ totals.miniQty }} st</dd>
            </div>
            <div class="flex justify-between gap-2">
              <dt class="text-[#7c7f74]">Varav testare</dt>
              <dd class="font-medium text-[#4f5249] tabular-nums text-right">Pocket {{ totals.pocketTesters }} st · Mini {{ totals.miniTesters }} st</dd>
            </div>

            <div class="border-t border-[#f0f0eb] pt-3 mt-3 space-y-2">
              <div class="flex justify-between gap-2">
                <dt class="text-[#7c7f74]">Varuvärde</dt>
                <dd class="font-medium text-[#111827] tabular-nums">{{ totals.gross }} {{ draft.currency }}</dd>
              </div>
              <div class="flex justify-between gap-2">
                <dt class="text-[#7c7f74]">Fast rabatt</dt>
                <dd class="text-[#6b6e65] tabular-nums">−{{ draft.fixed_discount }} {{ draft.currency }}</dd>
              </div>
              <div class="flex justify-between gap-2">
                <dt class="text-[#7c7f74]">Procentrabatt ({{ draft.pct_discount }} %)</dt>
                <dd class="text-[#6b6e65] tabular-nums">−{{ totals.pctDisc }} {{ draft.currency }}</dd>
              </div>
            </div>

            <div class="border-t border-[#e8e8e2] pt-3.5 mt-3.5 flex items-baseline justify-between gap-2">
              <dt class="font-semibold text-[#111827]">{{ activeTab === "trial" ? "Testvaruvärde" : "Totalt exkl. moms" }}</dt>
              <dd class="text-[22px] font-bold text-[#111827] tabular-nums">{{ totals.net }} {{ draft.currency }}</dd>
            </div>

            <div class="border-t border-[#f0f0eb] pt-3 mt-3 space-y-1.5 text-[12.5px]">
              <div class="flex justify-between gap-2">
                <dt class="text-[#7c7f74]">Utlämningslager</dt>
                <dd class="font-medium text-[#111827] truncate">{{ draft.warehouse }}</dd>
              </div>
              <div class="flex justify-between gap-2">
                <dt class="text-[#7c7f74]">Leverans</dt>
                <dd class="font-medium text-[#111827]">{{ draft.delivery_method }}</dd>
              </div>
              <div class="flex justify-between gap-2">
                <dt class="text-[#7c7f74]">{{ activeTab === "trial" ? "Testperiod" : "Betalningsvillkor" }}</dt>
                <dd class="font-medium text-[#111827]">{{ activeTab === "trial" ? `${draft.trial_days} dagar från signering` : "30 dagar netto" }}</dd>
              </div>
            </div>
          </dl>

          <dl v-else-if="activeTab === 'settlement'" class="text-[13.5px] space-y-2.5">
            <div class="flex items-baseline justify-between gap-2">
              <dt class="font-semibold text-[#111827]">Att fakturera</dt>
              <dd class="text-[22px] font-bold text-[#111827] tabular-nums">{{ settlementChargeableTotal }} {{ draft.currency }}</dd>
            </div>
            <div class="text-[12.5px] text-[#7c7f74]">Betalningsvillkor: 10 dagar netto. Påfyllnad skapas som separat försäljningsorder.</div>
          </dl>

          <dl v-else class="text-[13.5px] space-y-2.5">
            <div class="flex justify-between"><dt class="text-[#7c7f74]">Mellanskillnad</dt><dd class="text-[20px] font-bold tabular-nums">0 {{ draft.currency }}</dd></div>
            <div class="flex justify-between items-center">
              <dt class="text-[#7c7f74]">Kategoribalans</dt>
              <dd><StatusPill :tone="exchangeBalance.balanced ? 'sage' : 'amber'">{{ exchangeBalance.balanced ? "Balanserad ✓" : "Måste matcha" }}</StatusPill></dd>
            </div>
          </dl>

          <div class="space-y-2.5 pt-2">
            <button type="button" class="mp-btn-secondary w-full py-2.5" @click="showPreviewModal = true">
              Förhandsgranska
            </button>
            <button
              type="button"
              :disabled="submitting"
              class="mp-btn-primary w-full py-3"
              @click="confirmCurrentForm"
            >
              {{ submitting ? "Bekräftar…" : currentTabMeta.cta }}
            </button>
          </div>

          <div v-if="lastConfirmed" class="rounded-xl bg-[#f2f6dc] border border-[#dce4a8] p-3.5 text-[12.5px] space-y-1 text-[#3f4a14]">
            <div class="font-semibold">Bekräftad: {{ lastConfirmed.reference_name }}</div>
            <div>Låst snapshot: {{ lastConfirmed.snapshot }}</div>
            <div v-if="lastConfirmed.billing_record">Fakturaunderlag: {{ lastConfirmed.billing_record }}</div>
          </div>
        </div>
      </aside>
    </div>

    <div class="mp-footer-strip">
      <span>MiniPerfumes.se · {{ currentTabMeta.label }}</span>
      <span>Utkast påverkar ej lager · Låst snapshot sparas vid bekräftelse</span>
    </div>

    <!-- Preview Modal -->
    <div v-if="showPreviewModal" class="fixed inset-0 bg-black/40 z-50 flex items-center justify-center p-4">
      <div class="bg-white rounded-2xl max-w-xl w-full p-6 space-y-4 max-h-[85vh] overflow-y-auto">
        <div class="flex items-center justify-between border-b border-[#efefe9] pb-3">
          <div>
            <div class="text-[11px] uppercase tracking-wider text-[#8b8e83]">Förhandsvisning</div>
            <h3 class="text-lg font-bold">{{ currentTabMeta.label }} — {{ selectedShop?.custom_store_name || draft.customer || "Ingen butik vald" }}</h3>
          </div>
          <button type="button" class="mp-btn-sm" @click="showPreviewModal = false">Stäng</button>
        </div>
        <div class="text-[13px] space-y-2">
          <div><strong>Datum:</strong> {{ draft.signed_date }} · <strong>Valuta:</strong> {{ draft.currency }}</div>
          <div><strong>Leverans:</strong> {{ draft.delivery_method }} ({{ draft.warehouse }})</div>
          <div class="pt-2 border-t border-[#efefe9]">
            <div v-for="(r, i) in draft.items" :key="i" class="flex justify-between py-1">
              <span>{{ r.item_code }} ({{ r.qty }} st)</span>
              <span class="tabular-nums">{{ r.qty * r.rate }} {{ draft.currency }}</span>
            </div>
          </div>
          <div class="pt-2 border-t border-[#efefe9] flex justify-between font-bold text-base">
            <span>Netto exkl. moms</span>
            <span class="tabular-nums">{{ totals.net }} {{ draft.currency }}</span>
          </div>
        </div>
      </div>
    </div>

    <!-- Barcode Quantity Confirmation Modal -->
    <div v-if="barcodeConfirm" class="fixed inset-0 bg-black/40 z-50 flex items-center justify-center p-4">
      <div class="bg-white rounded-2xl max-w-sm w-full p-6 space-y-4">
        <h3 class="font-bold text-base">Bekräfta antal från streckkod</h3>
        <div class="text-[13px] text-[#6b6e65]">{{ barcodeConfirm.item_code }} · {{ barcodeConfirm.item_name }}</div>
        <div class="grid grid-cols-2 gap-3">
          <div>
            <label class="mp-label">Antal</label>
            <input v-model.number="barcodeConfirm.qty" type="number" min="1" class="mp-input" />
          </div>
          <div>
            <label class="mp-label">Varav testare</label>
            <input v-model.number="barcodeConfirm.tester_qty" type="number" min="0" class="mp-input" />
          </div>
        </div>
        <div class="flex justify-end gap-2 pt-2">
          <button type="button" class="mp-btn-secondary" @click="barcodeConfirm = null">Avbryt</button>
          <button type="button" class="mp-btn-primary" @click="confirmBarcodeQty">Lägg till</button>
        </div>
      </div>
    </div>

    <!-- Document History Modal -->
    <div v-if="showHistoryModal" class="fixed inset-0 bg-black/40 z-50 flex items-center justify-center p-4">
      <div class="bg-white rounded-2xl max-w-2xl w-full p-6 space-y-4 max-h-[85vh] overflow-y-auto">
        <div class="flex items-center justify-between border-b border-[#efefe9] pb-3">
          <h2 class="font-bold text-lg">Dokumenthistorik (låsta versioner)</h2>
          <button type="button" class="mp-btn-sm" @click="showHistoryModal = false">Stäng</button>
        </div>
        <div v-if="!historyRows.length" class="text-sm text-[#7c7f74] py-4">Inga bekräftade dokument ännu.</div>
        <div v-else class="divide-y divide-[#f2f2ec] text-[13px]">
          <div v-for="h in historyRows" :key="h.name" class="py-3 flex items-center justify-between gap-2">
            <div>
              <div class="font-semibold text-[#111827]">{{ h.source_name }} · Rev {{ h.revision_number }} ({{ h.form_type }})</div>
              <div class="text-[12px] text-[#7c7f74]">{{ h.customer }} · {{ h.confirmed_at }} · Signerad av {{ h.signer_name }}</div>
            </div>
            <StatusPill tone="neutral">{{ h.currency }} · {{ h.language }}</StatusPill>
          </div>
        </div>
      </div>
    </div>
  </div>
</template>
