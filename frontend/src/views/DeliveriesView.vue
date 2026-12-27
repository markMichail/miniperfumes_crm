<script setup>
import { computed, onMounted, reactive, ref } from "vue";
import PageHeader from "../components/PageHeader.vue";
import StatusPill from "../components/StatusPill.vue";
import { callCrmApi, makeIdempotencyKey } from "../lib/api";
import { crmState, hasPerm } from "../lib/context";

const data = ref({ dispatches: [], reservations: [] });
const loading = ref(true);
const search = ref("");
const statusFilter = ref("all");
const notice = ref("");
const errorMsg = ref("");

const showDispatchModal = ref(false);
const dispatchForm = reactive({
  sales_order: "",
  customer: "",
  order_type: "Sales Order",
  source_warehouse: "Main warehouse - LV",
  item_code: "",
  qty: 1,
  tester_qty: 0,
  atomic_on_spot_receipt: false,
  comments: "",
});

const kpis = computed(() => {
  const disps = data.value.dispatches || [];
  const res = data.value.reservations || [];
  const openOrders = new Set([
    ...res.map((r) => r.sales_order),
    ...disps.filter((d) => d.status === "Dispatched").map((d) => d.sales_order),
  ]).size;
  const inTransit = disps.filter((d) => d.status === "Dispatched").length;
  const delivered = disps.filter((d) => d.status === "Received" || d.status === "Corrected").length;
  return { openOrders, inTransit, delivered };
});

const filteredDispatches = computed(() => {
  const q = search.value.trim().toLowerCase();
  return (data.value.dispatches || []).filter((d) => {
    if (statusFilter.value === "open" && d.status !== "Dispatched") return false;
    if (statusFilter.value === "received" && d.status !== "Received" && d.status !== "Corrected") return false;
    if (!q) return true;
    return (
      String(d.sales_order || "").toLowerCase().includes(q) ||
      String(d.customer || "").toLowerCase().includes(q) ||
      String(d.name || "").toLowerCase().includes(q)
    );
  });
});

async function loadOverview() {
  loading.value = true;
  errorMsg.value = "";
  try {
    data.value = await callCrmApi("miniperfumes_crm.api.deliveries.list_deliveries_overview", {}, { httpMethod: "GET" });
    crmState.ordersToDeliverCount = kpis.value.openOrders;
  } catch (err) {
    errorMsg.value = err?.message || "Kunde inte hämta leveranser.";
  } finally {
    loading.value = false;
  }
}

async function submitDispatch() {
  errorMsg.value = "";
  notice.value = "";
  try {
    const res = await callCrmApi("miniperfumes_crm.api.deliveries.dispatch_order", {
      sales_order: dispatchForm.sales_order,
      customer: dispatchForm.customer,
      order_type: dispatchForm.order_type,
      source_warehouse: dispatchForm.source_warehouse,
      items: [{ item_code: dispatchForm.item_code, qty: Number(dispatchForm.qty), tester_qty: Number(dispatchForm.tester_qty || 0) }],
      atomic_on_spot_receipt: dispatchForm.atomic_on_spot_receipt ? 1 : 0,
      comments: dispatchForm.comments,
      idempotency_key: makeIdempotencyKey("disp"),
    });
    showDispatchModal.value = false;
    notice.value = `Sändning skapad: ${res.dispatch} (${res.status}).`;
    await loadOverview();
  } catch (err) {
    errorMsg.value = err?.message || "Kunde inte skicka leverans.";
  }
}

async function confirmReceipt(dispatchName) {
  errorMsg.value = "";
  notice.value = "";
  try {
    const res = await callCrmApi("miniperfumes_crm.api.deliveries.confirm_shop_receipt", {
      dispatch_name: dispatchName,
      idempotency_key: makeIdempotencyKey("rcpt"),
    });
    notice.value = `Mottagning bekräftad i butik (${res.dispatch}).`;
    await loadOverview();
  } catch (err) {
    errorMsg.value = err?.message || "Kunde inte bekräfta mottagning.";
  }
}

async function cancelUndelivered(salesOrder) {
  errorMsg.value = "";
  notice.value = "";
  try {
    await callCrmApi("miniperfumes_crm.api.deliveries.cancel_undelivered_reservations", {
      sales_order: salesOrder,
      reason: "Avbokad från Att leverera",
      idempotency_key: makeIdempotencyKey("canc"),
    });
    notice.value = `Olevererade reservationer släppta för ${salesOrder}.`;
    await loadOverview();
  } catch (err) {
    errorMsg.value = err?.message;
  }
}

onMounted(loadOverview);
</script>

<template>
  <!-- 1-to-1 DESIGNFÖRSLAG 10 · 18 Att leverera (PDF p. 30) -->
  <div class="space-y-6">
    <PageHeader
      eyebrow="Tydlig uppföljning"
      title="Att leverera"
      subtitle="Öppna order ligger kvar tills ni bekräftar leveransen eller annullerar."
    >
      <template #actions>
        <button
          v-if="hasPerm('can_manage_deliveries')"
          type="button"
          class="mp-btn-primary"
          @click="showDispatchModal = true"
        >
          + Registrera leverans
        </button>
      </template>
    </PageHeader>

    <!-- Exact 3 KPI Stat Cards matching PDF p. 30 -->
    <div class="grid grid-cols-1 sm:grid-cols-3 gap-4">
      <div class="mp-card p-6">
        <div class="text-[13px] text-[#7c7f74]">Öppna order</div>
        <div class="text-[32px] font-bold text-[#111827] mt-2 leading-none tabular-nums">{{ kpis.openOrders }}</div>
      </div>
      <div class="mp-card p-6">
        <div class="text-[13px] text-[#7c7f74]">I transit / under plockning</div>
        <div class="text-[32px] font-bold text-[#111827] mt-2 leading-none tabular-nums">{{ kpis.inTransit }}</div>
      </div>
      <div class="mp-card p-6">
        <div class="text-[13px] text-[#7c7f74]">Levererade</div>
        <div class="text-[32px] font-bold text-[#111827] mt-2 leading-none tabular-nums">{{ kpis.delivered }}</div>
      </div>
    </div>

    <div v-if="notice" class="bg-[#f2f6dc] border border-[#dce4a8] text-[#3f4a14] text-[13px] px-4 py-3 rounded-xl">{{ notice }}</div>
    <div v-if="errorMsg" class="bg-red-50 border border-red-200 text-red-700 text-[13px] px-4 py-3 rounded-xl whitespace-pre-line">{{ errorMsg }}</div>

    <!-- Dispatches Card matching PDF p. 30 -->
    <div class="mp-card p-6 space-y-5">
      <div class="flex flex-wrap items-end gap-3">
        <div class="flex-1 min-w-[220px]">
          <label class="mp-label">Sök order, butik, företag eller org.nr</label>
          <input v-model="search" type="search" placeholder="Sök…" class="mp-input" />
        </div>
        <div class="w-44">
          <label class="mp-label">Orderstatus</label>
          <select v-model="statusFilter" class="mp-input">
            <option value="all">Alla</option>
            <option value="open">Öppen / i transit</option>
            <option value="received">Levererad</option>
          </select>
        </div>
        <button type="button" class="mp-btn-secondary h-11" @click="loadOverview">Uppdatera</button>
      </div>

      <div v-if="loading" class="text-sm text-[#7c7f74] py-6">Laddar leveranser…</div>
      <div v-else-if="!filteredDispatches.length" class="text-sm text-[#7c7f74] py-6">
        Inga registrerade sändningar matchar filtret.
      </div>
      <div v-else class="overflow-x-auto">
        <table class="w-full text-[13.5px] text-left border-collapse">
          <thead>
            <tr class="text-[12px] text-[#8b8e83] border-b border-[#efefe9] bg-[#fafaf8]">
              <th class="py-3 px-3 font-medium rounded-tl-xl">Order</th>
              <th class="py-3 px-3 font-medium">Butik</th>
              <th class="py-3 px-3 font-medium">Status</th>
              <th class="py-3 px-3 font-medium">Leveransstatus</th>
              <th class="py-3 px-3 font-medium">Lager</th>
              <th class="py-3 px-3 text-right font-medium rounded-tr-xl">Åtgärd</th>
            </tr>
          </thead>
          <tbody class="divide-y divide-[#f2f2ec]">
            <tr v-for="d in filteredDispatches" :key="d.name" class="hover:bg-[#fafaf8]">
              <td class="py-4 px-3">
                <div class="font-semibold text-[#111827]">{{ d.sales_order }}</div>
                <div class="text-[12px] text-[#8b8e83] mt-0.5">{{ d.order_type }} · {{ d.name }}</div>
              </td>
              <td class="py-4 px-3">
                <div class="font-semibold text-[#111827]">{{ d.customer }}</div>
              </td>
              <td class="py-4 px-3">
                <StatusPill :tone="d.status === 'Received' ? 'sage' : d.status === 'Dispatched' ? 'amber' : 'neutral'">
                  {{ d.status === "Dispatched" ? "I transit" : d.status === "Received" ? "Mottagen" : d.status }}
                </StatusPill>
              </td>
              <td class="py-4 px-3">
                <div class="font-medium text-[#111827]">{{ d.status === "Received" ? "Bekräftad i butik" : "Väntar på mottagning" }}</div>
                <div class="text-[12px] text-[#8b8e83]">{{ d.received_at || "Datum inte bekräftat" }}</div>
              </td>
              <td class="py-4 px-3 text-[13px] text-[#4f5249]">{{ d.source_warehouse || "Huvudlager" }}</td>
              <td class="py-4 px-3 text-right">
                <button
                  v-if="d.status === 'Dispatched' && hasPerm('can_manage_deliveries')"
                  type="button"
                  class="mp-btn-primary py-1.5 px-3 text-xs"
                  @click="confirmReceipt(d.name)"
                >
                  Bekräfta mottagning
                </button>
                <span v-else class="text-[12px] text-[#8b8e83]">Klar ✓</span>
              </td>
            </tr>
          </tbody>
        </table>
      </div>
    </div>

    <!-- Active Reservations Card -->
    <div class="mp-card p-6 space-y-4">
      <div class="flex items-center justify-between">
        <div>
          <h2 class="text-[15.5px] font-semibold text-[#111827]">Aktiva reservationer</h2>
          <p class="text-[12.5px] text-[#7c7f74]">Tidigare ordrar skyddas mot överbokning. Avbokning släpper endast olevererat antal.</p>
        </div>
        <StatusPill tone="neutral">{{ data.reservations.length }} rader</StatusPill>
      </div>
      <div v-if="!data.reservations.length" class="text-sm text-[#7c7f74] py-2">Inga öppna reservationer.</div>
      <div v-else class="overflow-x-auto">
        <table class="w-full text-[13.5px] text-left border-collapse">
          <thead>
            <tr class="text-[11.5px] text-[#8b8e83] border-b border-[#efefe9]">
              <th class="py-2.5 pr-3 font-medium">Order</th>
              <th class="py-2.5 pr-3 font-medium">Artikel</th>
              <th class="py-2.5 pr-3 font-medium">Lager</th>
              <th class="py-2.5 pr-3 text-right font-medium">Reserverat</th>
              <th class="py-2.5 pr-3 text-right font-medium">Kvar</th>
              <th class="py-2.5 text-right font-medium">Åtgärd</th>
            </tr>
          </thead>
          <tbody class="divide-y divide-[#f2f2ec]">
            <tr v-for="r in data.reservations" :key="r.name">
              <td class="py-3 pr-3 font-semibold">{{ r.sales_order }}</td>
              <td class="py-3 pr-3">{{ r.item_code }}</td>
              <td class="py-3 pr-3 text-[12.5px] text-[#6b6e65]">{{ r.warehouse }}</td>
              <td class="py-3 pr-3 text-right tabular-nums">{{ r.reserved_qty }}</td>
              <td class="py-3 pr-3 text-right font-bold tabular-nums">{{ r.remaining_qty }}</td>
              <td class="py-3 text-right">
                <button v-if="hasPerm('can_manage_deliveries')" type="button" class="mp-btn-sm" @click="cancelUndelivered(r.sales_order)">
                  Släpp olevererat
                </button>
              </td>
            </tr>
          </tbody>
        </table>
      </div>
    </div>

    <div class="mp-footer-strip">
      <span>Frakt bokas i ert separata fraktsystem. Fakturaunderlaget följer hela ordern redan vid bekräftelsen. Order-, leverans- och betalningsstatus hanteras var för sig.</span>
    </div>

    <!-- Modal: Dispatch -->
    <div v-if="showDispatchModal" class="fixed inset-0 bg-black/40 z-50 flex items-center justify-center p-4">
      <div class="bg-white rounded-2xl max-w-md w-full p-6 space-y-4">
        <h2 class="text-lg font-bold">Registrera sändning / leverans</h2>
        <input v-model="dispatchForm.sales_order" placeholder="Ordernummer (t.ex. MPS-001 / TMP-001)" class="mp-input" />
        <input v-model="dispatchForm.customer" placeholder="Butik (Customer name)" class="mp-input" />
        <div class="grid grid-cols-2 gap-3">
          <select v-model="dispatchForm.order_type" class="mp-input">
            <option value="Sales Order">Försäljningsorder</option>
            <option value="Trial Order">Testorder</option>
          </select>
          <select v-model="dispatchForm.source_warehouse" class="mp-input">
            <option v-for="loc in (crmState.locations.length ? crmState.locations : [{ name: 'Main warehouse - LV' }])" :key="loc.name" :value="loc.name">
              {{ loc.name }}
            </option>
          </select>
        </div>
        <input v-model="dispatchForm.item_code" placeholder="Artikelkod" class="mp-input" />
        <div class="grid grid-cols-2 gap-3">
          <input v-model.number="dispatchForm.qty" type="number" min="1" placeholder="Antal" class="mp-input" />
          <input v-model.number="dispatchForm.tester_qty" type="number" min="0" placeholder="Varav testare" class="mp-input" />
        </div>
        <label class="inline-flex items-center gap-2 text-[13px] cursor-pointer">
          <input v-model="dispatchForm.atomic_on_spot_receipt" type="checkbox" class="w-4 h-4 rounded accent-[#111827]" />
          <span>Levererat på plats (bekräfta mottagning direkt)</span>
        </label>
        <div class="flex justify-end gap-2 pt-2">
          <button type="button" class="mp-btn-secondary" @click="showDispatchModal = false">Avbryt</button>
          <button type="button" class="mp-btn-primary" @click="submitDispatch">Skicka</button>
        </div>
      </div>
    </div>
  </div>
</template>
