<script setup>
import { onMounted, reactive, ref } from "vue";
import { Badge, Button } from "frappe-ui";
import { callCrmApi, makeIdempotencyKey } from "../lib/api";
import { crmState, hasPerm } from "../lib/context";

const data = ref({ dispatches: [], reservations: [] });
const loading = ref(true);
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

async function loadOverview() {
  loading.value = true;
  errorMsg.value = "";
  try {
    data.value = await callCrmApi("miniperfumes_crm.api.deliveries.list_deliveries_overview", {}, { httpMethod: "GET" });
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
  <div class="space-y-4">
    <div class="flex flex-wrap items-end justify-between gap-3">
      <div>
        <div class="text-xs font-semibold uppercase tracking-wider text-[#6b6e65]">Leverans &amp; reservationer</div>
        <h1 class="text-2xl font-bold tracking-tight">Att leverera.</h1>
      </div>
      <button
        v-if="hasPerm('can_manage_deliveries')"
        type="button"
        class="px-4 py-2 rounded-lg bg-[#1c1e1a] text-white text-sm font-medium"
        @click="showDispatchModal = true"
      >
        + Registrera leverans
      </button>
    </div>

    <div v-if="notice" class="bg-[#f3f6df] border border-[#dce4a8] text-xs px-3 py-2 rounded-lg">{{ notice }}</div>
    <div v-if="errorMsg" class="bg-red-50 border border-red-200 text-red-700 text-xs px-3 py-2 rounded-lg whitespace-pre-line">{{ errorMsg }}</div>

    <!-- Dispatches (Two-step Transit -> Shop Receipt) -->
    <div class="bg-white border border-[#e5e6df] rounded-xl p-5 space-y-3">
      <div class="flex items-center justify-between">
        <h2 class="font-semibold">Sändningar (Transit → Mottaget i butik)</h2>
        <Badge theme="gray" variant="subtle">{{ data.dispatches.length }} st</Badge>
      </div>
      <div v-if="loading" class="text-sm text-[#6b6e65]">Laddar…</div>
      <div v-else-if="!data.dispatches.length" class="text-sm text-[#6b6e65]">Inga registrerade V2-sändningar ännu.</div>
      <div v-else class="overflow-x-auto">
        <table class="w-full text-sm text-left">
          <thead class="text-xs uppercase text-[#6b6e65] border-b border-[#e5e6df]">
            <tr>
              <th class="py-2 pr-3">Sändning</th>
              <th class="py-2 pr-3">Order</th>
              <th class="py-2 pr-3">Butik</th>
              <th class="py-2 pr-3">Typ</th>
              <th class="py-2 pr-3">Status</th>
              <th class="py-2 text-right">Åtgärd</th>
            </tr>
          </thead>
          <tbody class="divide-y divide-[#efefe9]">
            <tr v-for="d in data.dispatches" :key="d.name">
              <td class="py-2.5 pr-3 font-medium">{{ d.name }}</td>
              <td class="py-2.5 pr-3">{{ d.sales_order }}</td>
              <td class="py-2.5 pr-3">{{ d.customer }}</td>
              <td class="py-2.5 pr-3 text-xs">{{ d.order_type }}</td>
              <td class="py-2.5 pr-3">
                <Badge :theme="d.status === 'Received' ? 'green' : d.status === 'Dispatched' ? 'orange' : 'gray'" variant="subtle">
                  {{ d.status }}
                </Badge>
              </td>
              <td class="py-2.5 text-right">
                <Button
                  v-if="d.status === 'Dispatched' && hasPerm('can_manage_deliveries')"
                  size="sm"
                  variant="solid"
                  @click="confirmReceipt(d.name)"
                >
                  Bekräfta mottagning
                </Button>
                <span v-else class="text-xs text-[#6b6e65]">{{ d.received_at || "—" }}</span>
              </td>
            </tr>
          </tbody>
        </table>
      </div>
    </div>

    <!-- Active Reservations -->
    <div class="bg-white border border-[#e5e6df] rounded-xl p-5 space-y-3">
      <div class="flex items-center justify-between">
        <h2 class="font-semibold">Aktiva reservationer</h2>
        <Badge theme="gray" variant="subtle">{{ data.reservations.length }} rader</Badge>
      </div>
      <div v-if="!data.reservations.length" class="text-sm text-[#6b6e65]">Inga öppna reservationer.</div>
      <div v-else class="overflow-x-auto">
        <table class="w-full text-sm text-left">
          <thead class="text-xs uppercase text-[#6b6e65] border-b border-[#e5e6df]">
            <tr>
              <th class="py-2 pr-3">Order</th>
              <th class="py-2 pr-3">Artikel</th>
              <th class="py-2 pr-3">Lager</th>
              <th class="py-2 pr-3 text-right">Reserverat</th>
              <th class="py-2 pr-3 text-right">Kvar</th>
              <th class="py-2 text-right">Åtgärd</th>
            </tr>
          </thead>
          <tbody class="divide-y divide-[#efefe9]">
            <tr v-for="r in data.reservations" :key="r.name">
              <td class="py-2.5 pr-3 font-medium">{{ r.sales_order }}</td>
              <td class="py-2.5 pr-3">{{ r.item_code }}</td>
              <td class="py-2.5 pr-3 text-xs">{{ r.warehouse }}</td>
              <td class="py-2.5 pr-3 text-right">{{ r.reserved_qty }}</td>
              <td class="py-2.5 pr-3 text-right font-semibold">{{ r.remaining_qty }}</td>
              <td class="py-2.5 text-right">
                <Button
                  v-if="hasPerm('can_manage_deliveries')"
                  size="sm"
                  variant="subtle"
                  @click="cancelUndelivered(r.sales_order)"
                >
                  Släpp olevererat
                </Button>
              </td>
            </tr>
          </tbody>
        </table>
      </div>
    </div>

    <!-- Modal: Dispatch -->
    <div v-if="showDispatchModal" class="fixed inset-0 bg-black/40 z-50 flex items-center justify-center p-4">
      <div class="bg-white rounded-2xl max-w-md w-full p-6 space-y-3 text-sm">
        <h2 class="text-lg font-bold">Registrera sändning / leverans</h2>
        <input v-model="dispatchForm.sales_order" placeholder="Ordernummer (t.ex. MPS-001 / TMP-001)" class="w-full rounded-lg border border-[#e5e6df] px-3 py-1.5" />
        <input v-model="dispatchForm.customer" placeholder="Butik (Customer name)" class="w-full rounded-lg border border-[#e5e6df] px-3 py-1.5" />
        <div class="grid grid-cols-2 gap-2">
          <select v-model="dispatchForm.order_type" class="rounded-lg border border-[#e5e6df] px-3 py-1.5">
            <option value="Sales Order">Försäljningsorder</option>
            <option value="Trial Order">Testorder</option>
          </select>
          <select v-model="dispatchForm.source_warehouse" class="rounded-lg border border-[#e5e6df] px-3 py-1.5">
            <option v-for="loc in (crmState.locations.length ? crmState.locations : [{ name: 'Main warehouse - LV' }])" :key="loc.name" :value="loc.name">
              {{ loc.name }}
            </option>
          </select>
        </div>
        <input v-model="dispatchForm.item_code" placeholder="Artikelkod" class="w-full rounded-lg border border-[#e5e6df] px-3 py-1.5" />
        <div class="grid grid-cols-2 gap-2">
          <input v-model.number="dispatchForm.qty" type="number" min="1" placeholder="Antal" class="rounded-lg border border-[#e5e6df] px-3 py-1.5" />
          <input v-model.number="dispatchForm.tester_qty" type="number" min="0" placeholder="Varav testare" class="rounded-lg border border-[#e5e6df] px-3 py-1.5" />
        </div>
        <label class="inline-flex items-center gap-2 text-xs">
          <input v-model="dispatchForm.atomic_on_spot_receipt" type="checkbox" />
          <span>Levererat på plats (bekräfta mottagning direkt)</span>
        </label>
        <div class="flex justify-end gap-2 pt-2">
          <Button variant="subtle" @click="showDispatchModal = false">Avbryt</Button>
          <button type="button" class="px-4 py-2 rounded-lg bg-[#1c1e1a] text-white text-sm font-medium" @click="submitDispatch">
            Skicka
          </button>
        </div>
      </div>
    </div>
  </div>
</template>
