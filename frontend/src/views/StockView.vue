<script setup>
import { computed, onMounted, reactive, ref } from "vue";
import { useRoute } from "vue-router";
import { Badge, Button } from "frappe-ui";
import { callCrmApi, makeIdempotencyKey } from "../lib/api";
import { crmState, hasPerm } from "../lib/context";

const route = useRoute();
const activeTab = ref(route.query.tab === "tasks" ? "tasks" : "stock");

// Stock overview state
const location = ref("Main warehouse - LV");
const condition = ref("Saleable");
const category = ref("");
const balanceFilter = ref("all");
const search = ref("");
const stockData = ref({ warehouse: "Main warehouse - LV", items: [] });
const shopifyMap = ref({});
const loadingStock = ref(false);
const notice = ref("");
const errorMsg = ref("");

// Modals
const showReceiveModal = ref(false);
const showTransferModal = ref(false);
const showCountModal = ref(false);
const receiveForm = reactive({ item_code: "", qty: 1, condition: "Saleable", reference: "", comments: "" });
const transferForm = reactive({ target_location: "Van - Sales 1 - LV", target_condition: "Saleable", item_code: "", qty: 1, comments: "" });
const countForm = reactive({ item_code: "", expected_current_qty: 0, counted_qty: 0, reason: "" });

// Warehouse tasks state
const tasks = ref([]);
const loadingTasks = ref(false);
const showTaskModal = ref(false);
const taskForm = reactive({ title: "", instructions: "", assigned_to: "", due_date: "", warehouse: "Main warehouse - LV" });
const commentInputs = reactive({});

const locations = computed(() =>
  crmState.locations.length
    ? crmState.locations
    : [{ name: "Main warehouse - LV", warehouse_name: "Main warehouse" }]
);

async function loadStock() {
  loadingStock.value = true;
  errorMsg.value = "";
  try {
    stockData.value = await callCrmApi(
      "miniperfumes_crm.api.stock.get_stock_overview",
      {
        location: location.value,
        condition: condition.value,
        category: category.value || undefined,
        balance_filter: balanceFilter.value,
        search: search.value || undefined,
      },
      { httpMethod: "GET" }
    );
    if (location.value === "Main warehouse - LV" && condition.value === "Saleable") {
      const sh = await callCrmApi("miniperfumes_crm.api.shopify.get_shopify_available_stock", {}, { httpMethod: "GET" });
      shopifyMap.value = Object.fromEntries((sh?.items || []).map((i) => [i.item_code, i.shopify_available_qty]));
    } else {
      shopifyMap.value = {};
    }
  } catch (err) {
    errorMsg.value = err?.message || "Kunde inte hämta lagersaldo.";
  } finally {
    loadingStock.value = false;
  }
}

async function submitReceive() {
  errorMsg.value = "";
  notice.value = "";
  try {
    const res = await callCrmApi("miniperfumes_crm.api.stock.receive_stock", {
      location: location.value,
      items: [{ item_code: receiveForm.item_code, qty: Number(receiveForm.qty), condition: receiveForm.condition }],
      reference: receiveForm.reference,
      comments: receiveForm.comments,
      idempotency_key: makeIdempotencyKey("recv"),
    });
    showReceiveModal.value = false;
    notice.value = `Inleverans bokförd (${res.stock_entry}).`;
    await loadStock();
  } catch (err) {
    errorMsg.value = err?.message || "Kunde inte bokföra inleverans.";
  }
}

async function submitTransfer() {
  errorMsg.value = "";
  notice.value = "";
  try {
    const res = await callCrmApi("miniperfumes_crm.api.stock.transfer_stock", {
      source_location: location.value,
      target_location: transferForm.target_location,
      source_condition: condition.value,
      target_condition: transferForm.target_condition,
      items: [{ item_code: transferForm.item_code, qty: Number(transferForm.qty) }],
      comments: transferForm.comments,
      idempotency_key: makeIdempotencyKey("xfer"),
    });
    showTransferModal.value = false;
    notice.value = `Överföring genomförd (${res.stock_entry}).`;
    await loadStock();
  } catch (err) {
    errorMsg.value = err?.message || "Överföring blockerad.";
  }
}

function openCountModal(row) {
  countForm.item_code = row.item_code;
  countForm.expected_current_qty = Number(row.physical_qty || 0);
  countForm.counted_qty = Number(row.physical_qty || 0);
  countForm.reason = "";
  showCountModal.value = true;
}

async function submitCountCorrection() {
  errorMsg.value = "";
  notice.value = "";
  try {
    const res = await callCrmApi("miniperfumes_crm.api.stock.correct_stock_count", {
      location: location.value,
      condition: condition.value,
      item_code: countForm.item_code,
      counted_qty: Number(countForm.counted_qty),
      expected_current_qty: Number(countForm.expected_current_qty),
      reason: countForm.reason,
      idempotency_key: makeIdempotencyKey("count"),
    });
    showCountModal.value = false;
    notice.value = `Saldo justerat för ${res.item_code}: ${res.previous_qty} → ${res.counted_qty}.`;
    await loadStock();
  } catch (err) {
    errorMsg.value = err?.message || "Saldokorrigering misslyckades.";
  }
}

async function loadTasks() {
  loadingTasks.value = true;
  try {
    tasks.value = await callCrmApi("miniperfumes_crm.api.warehouse_tasks.list_warehouse_tasks", {}, { httpMethod: "GET" });
  } catch (err) {
    errorMsg.value = err?.message || "Kunde inte hämta lageruppgifter.";
  } finally {
    loadingTasks.value = false;
  }
}

async function submitTask() {
  errorMsg.value = "";
  try {
    await callCrmApi("miniperfumes_crm.api.warehouse_tasks.create_warehouse_task", { ...taskForm });
    showTaskModal.value = false;
    taskForm.title = "";
    taskForm.instructions = "";
    await loadTasks();
  } catch (err) {
    errorMsg.value = err?.message || "Kunde inte skapa uppgift.";
  }
}

async function changeTaskStatus(taskName, status) {
  try {
    await callCrmApi("miniperfumes_crm.api.warehouse_tasks.update_warehouse_task_status", {
      task_name: taskName,
      status,
    });
    await loadTasks();
  } catch (err) {
    errorMsg.value = err?.message;
  }
}

async function addComment(taskName) {
  const msg = (commentInputs[taskName] || "").trim();
  if (!msg) return;
  try {
    await callCrmApi("miniperfumes_crm.api.warehouse_tasks.add_warehouse_task_comment", {
      task_name: taskName,
      message: msg,
    });
    commentInputs[taskName] = "";
    notice.value = "Kommentar sparad (påverkar ej lagersaldo).";
    await loadTasks();
  } catch (err) {
    errorMsg.value = err?.message;
  }
}

onMounted(() => {
  loadStock();
  loadTasks();
});
</script>

<template>
  <div class="space-y-4">
    <div class="flex flex-wrap items-end justify-between gap-3">
      <div>
        <div class="text-xs font-semibold uppercase tracking-wider text-[#6b6e65]">Lager &amp; uppgifter</div>
        <h1 class="text-2xl font-bold tracking-tight">Lager.</h1>
      </div>
      <div class="flex flex-wrap gap-2">
        <Button v-if="hasPerm('can_record_stock_movements') && activeTab === 'stock'" variant="subtle" @click="showTransferModal = true">
          Flytta varor
        </Button>
        <button
          v-if="hasPerm('can_record_stock_movements') && activeTab === 'stock'"
          type="button"
          class="px-4 py-2 rounded-lg bg-[#1c1e1a] text-white text-sm font-medium"
          @click="showReceiveModal = true"
        >
          + Registrera inleverans
        </button>
        <button
          v-if="hasPerm('can_record_stock_movements') && activeTab === 'tasks'"
          type="button"
          class="px-4 py-2 rounded-lg bg-[#1c1e1a] text-white text-sm font-medium"
          @click="showTaskModal = true"
        >
          + Ny lageruppgift
        </button>
      </div>
    </div>

    <!-- Tabs -->
    <div class="flex gap-2">
      <button
        type="button"
        @click="activeTab = 'stock'"
        :class="['px-3.5 py-1.5 rounded-lg text-sm font-medium', activeTab === 'stock' ? 'bg-[#1c1e1a] text-white' : 'bg-white border border-[#e5e6df]']"
      >
        Lagersaldo
      </button>
      <button
        type="button"
        @click="activeTab = 'tasks'"
        :class="['px-3.5 py-1.5 rounded-lg text-sm font-medium', activeTab === 'tasks' ? 'bg-[#1c1e1a] text-white' : 'bg-white border border-[#e5e6df]']"
      >
        Lageruppgifter ({{ tasks.filter((t) => t.status !== 'Done').length }})
      </button>
    </div>

    <div v-if="notice" class="bg-[#f3f6df] border border-[#dce4a8] text-xs px-3 py-2 rounded-lg">{{ notice }}</div>
    <div v-if="errorMsg" class="bg-red-50 border border-red-200 text-red-700 text-xs px-3 py-2 rounded-lg whitespace-pre-line">{{ errorMsg }}</div>

    <!-- TAB 1: STOCK OVERVIEW -->
    <div v-if="activeTab === 'stock'" class="bg-white border border-[#e5e6df] rounded-xl p-4 space-y-4">
      <div class="grid grid-cols-1 sm:grid-cols-2 lg:grid-cols-5 gap-2.5 text-sm">
        <select v-model="location" class="rounded-lg border border-[#e5e6df] px-3 py-1.5" @change="loadStock">
          <option v-for="loc in locations" :key="loc.name" :value="loc.name">{{ loc.name }}</option>
        </select>
        <select v-model="condition" class="rounded-lg border border-[#e5e6df] px-3 py-1.5" @change="loadStock">
          <option value="Saleable">Säljbart</option>
          <option value="Tester">Testare</option>
          <option value="Damaged">Skadat</option>
          <option value="Transit">I transit</option>
          <option value="Trial">På test hos butik</option>
        </select>
        <select v-model="category" class="rounded-lg border border-[#e5e6df] px-3 py-1.5" @change="loadStock">
          <option value="">Alla kategorier</option>
          <option value="Pocket">Pocket</option>
          <option value="Mini">Mini</option>
        </select>
        <select v-model="balanceFilter" class="rounded-lg border border-[#e5e6df] px-3 py-1.5" @change="loadStock">
          <option value="all">Alla saldon</option>
          <option value="in_stock">I lager (&gt;0)</option>
          <option value="low_stock">Lågt saldo (&lt;20)</option>
          <option value="out_of_stock">Slut (0)</option>
        </select>
        <input v-model="search" type="search" placeholder="Sök artikel…" class="rounded-lg border border-[#e5e6df] px-3 py-1.5" @input="loadStock" />
      </div>

      <div class="text-xs text-[#6b6e65] flex flex-wrap items-center justify-between gap-2">
        <span>Aktivt lagerställe: <strong>{{ stockData.warehouse }}</strong></span>
        <span v-if="location === 'Main warehouse - LV' && condition === 'Saleable'">
          Shopify delar endast <strong>Main warehouse - LV (Säljbart minus reservationer)</strong>.
        </span>
      </div>

      <div class="overflow-x-auto">
        <table class="w-full text-sm text-left">
          <thead class="text-xs uppercase text-[#6b6e65] border-b border-[#e5e6df]">
            <tr>
              <th class="py-2 pr-3">Artikel</th>
              <th class="py-2 pr-3">Kategori</th>
              <th class="py-2 pr-3 text-right">Fysiskt</th>
              <th class="py-2 pr-3 text-right">Reserverat</th>
              <th class="py-2 pr-3 text-right">Tillgängligt</th>
              <th v-if="location === 'Main warehouse - LV' && condition === 'Saleable'" class="py-2 pr-3 text-right">Shopify</th>
              <th class="py-2 text-right">Åtgärd</th>
            </tr>
          </thead>
          <tbody class="divide-y divide-[#efefe9]">
            <tr v-if="loadingStock">
              <td colspan="7" class="py-6 text-center text-[#6b6e65]">Laddar lager…</td>
            </tr>
            <tr v-for="row in stockData.items" :key="row.item_code" class="hover:bg-[#f8f8f5]">
              <td class="py-2.5 pr-3">
                <div class="font-medium">{{ row.item_code }}</div>
                <div class="text-xs text-[#6b6e65]">{{ row.item_name }}</div>
              </td>
              <td class="py-2.5 pr-3 text-xs">{{ row.custom_type }} · {{ row.custom_range }}</td>
              <td class="py-2.5 pr-3 text-right font-medium">{{ row.physical_qty }}</td>
              <td class="py-2.5 pr-3 text-right text-amber-700">{{ row.reserved_qty }}</td>
              <td class="py-2.5 pr-3 text-right font-semibold">{{ row.available_qty }}</td>
              <td v-if="location === 'Main warehouse - LV' && condition === 'Saleable'" class="py-2.5 pr-3 text-right">
                <Badge theme="green" variant="subtle">{{ shopifyMap[row.item_code] ?? row.available_qty }}</Badge>
              </td>
              <td class="py-2.5 text-right">
                <Button v-if="hasPerm('can_record_stock_movements')" size="sm" variant="subtle" @click="openCountModal(row)">
                  Redigera saldo
                </Button>
              </td>
            </tr>
          </tbody>
        </table>
      </div>
    </div>

    <!-- TAB 2: WAREHOUSE TASKS -->
    <div v-else class="space-y-3">
      <div class="bg-[#f3f6df] border border-[#dce4a8] rounded-xl px-4 py-2.5 text-xs text-[#1c1e1a]">
        Interna lageruppgifter. En uppgift eller klarmarkering skapar <strong>aldrig</strong> lagerrörelser automatiskt.
      </div>
      <div v-if="loadingTasks" class="bg-white border border-[#e5e6df] rounded-xl p-6 text-sm text-[#6b6e65]">Laddar uppgifter…</div>
      <div v-else-if="!tasks.length" class="bg-white border border-[#e5e6df] rounded-xl p-6 text-sm text-[#6b6e65]">Inga lageruppgifter ännu.</div>
      <div v-for="task in tasks" :key="task.name" class="bg-white border border-[#e5e6df] rounded-xl p-4 space-y-2.5">
        <div class="flex flex-wrap items-start justify-between gap-2">
          <div>
            <div class="font-semibold">{{ task.title }}</div>
            <div class="text-xs text-[#6b6e65]">
              {{ task.warehouse || "Valfritt lager" }} · Ansvarig: {{ task.assigned_to || "Ej tilldelad" }} · Förfaller: {{ task.due_date || "—" }}
            </div>
            <p v-if="task.instructions" class="text-sm mt-1 text-[#3a3d36]">{{ task.instructions }}</p>
          </div>
          <select
            :value="task.status"
            class="rounded-lg border border-[#e5e6df] px-2.5 py-1 text-xs font-medium"
            @change="changeTaskStatus(task.name, $event.target.value)"
          >
            <option value="To do">Att göra</option>
            <option value="Ongoing">Pågår</option>
            <option value="Done">Klar</option>
          </select>
        </div>
        <div class="flex gap-2 pt-2 border-t border-[#efefe9]">
          <input
            v-model="commentInputs[task.name]"
            placeholder="Lägg till intern kommentar…"
            class="flex-1 rounded-lg border border-[#e5e6df] px-3 py-1 text-xs"
            @keyup.enter="addComment(task.name)"
          />
          <Button size="sm" variant="subtle" @click="addComment(task.name)">Kommentera</Button>
        </div>
      </div>
    </div>

    <!-- Modal: Receive Stock -->
    <div v-if="showReceiveModal" class="fixed inset-0 bg-black/40 z-50 flex items-center justify-center p-4">
      <div class="bg-white rounded-2xl max-w-md w-full p-6 space-y-3 text-sm">
        <h2 class="text-lg font-bold">Registrera inleverans ({{ location }})</h2>
        <input v-model="receiveForm.item_code" placeholder="Artikelkod (t.ex. POCKET-369)" class="w-full rounded-lg border border-[#e5e6df] px-3 py-1.5" />
        <div class="grid grid-cols-2 gap-2">
          <input v-model.number="receiveForm.qty" type="number" min="1" placeholder="Antal" class="rounded-lg border border-[#e5e6df] px-3 py-1.5" />
          <select v-model="receiveForm.condition" class="rounded-lg border border-[#e5e6df] px-3 py-1.5">
            <option value="Saleable">Säljbart</option>
            <option value="Tester">Testare</option>
            <option value="Damaged">Skadat</option>
          </select>
        </div>
        <input v-model="receiveForm.reference" placeholder="Referens / följesedel" class="w-full rounded-lg border border-[#e5e6df] px-3 py-1.5" />
        <textarea v-model="receiveForm.comments" placeholder="Kommentar" class="w-full rounded-lg border border-[#e5e6df] px-3 py-1.5" rows="2" />
        <div class="flex justify-end gap-2 pt-2">
          <Button variant="subtle" @click="showReceiveModal = false">Stäng</Button>
          <button type="button" class="px-4 py-2 rounded-lg bg-[#1c1e1a] text-white text-sm font-medium" @click="submitReceive">
            Bokför inleverans
          </button>
        </div>
      </div>
    </div>

    <!-- Modal: Transfer Stock -->
    <div v-if="showTransferModal" class="fixed inset-0 bg-black/40 z-50 flex items-center justify-center p-4">
      <div class="bg-white rounded-2xl max-w-md w-full p-6 space-y-3 text-sm">
        <h2 class="text-lg font-bold">Flytta varor från {{ location }} ({{ condition }})</h2>
        <input v-model="transferForm.item_code" placeholder="Artikelkod" class="w-full rounded-lg border border-[#e5e6df] px-3 py-1.5" />
        <input v-model.number="transferForm.qty" type="number" min="1" placeholder="Antal" class="w-full rounded-lg border border-[#e5e6df] px-3 py-1.5" />
        <div class="grid grid-cols-2 gap-2">
          <select v-model="transferForm.target_location" class="rounded-lg border border-[#e5e6df] px-3 py-1.5">
            <option v-for="loc in locations" :key="loc.name" :value="loc.name">{{ loc.name }}</option>
          </select>
          <select v-model="transferForm.target_condition" class="rounded-lg border border-[#e5e6df] px-3 py-1.5">
            <option value="Saleable">Säljbart</option>
            <option value="Tester">Testare</option>
            <option value="Damaged">Skadat</option>
          </select>
        </div>
        <textarea v-model="transferForm.comments" placeholder="Kommentar" class="w-full rounded-lg border border-[#e5e6df] px-3 py-1.5" rows="2" />
        <div class="flex justify-end gap-2 pt-2">
          <Button variant="subtle" @click="showTransferModal = false">Stäng</Button>
          <button type="button" class="px-4 py-2 rounded-lg bg-[#1c1e1a] text-white text-sm font-medium" @click="submitTransfer">
            Bekräfta flytt
          </button>
        </div>
      </div>
    </div>

    <!-- Modal: Count-Not-Delta Correction (View 41) -->
    <div v-if="showCountModal" class="fixed inset-0 bg-black/40 z-50 flex items-center justify-center p-4">
      <div class="bg-white rounded-2xl max-w-md w-full p-6 space-y-3 text-sm">
        <h2 class="text-lg font-bold">Redigera saldo — {{ countForm.item_code }}</h2>
        <p class="text-xs text-[#6b6e65]">
          Ange det <strong>nya räknade totalsaldot</strong> (inte förändring). Nuvarande saldo: <strong>{{ countForm.expected_current_qty }}</strong>.
        </p>
        <input v-model.number="countForm.counted_qty" type="number" min="0" class="w-full rounded-lg border border-[#e5e6df] px-3 py-1.5" />
        <input v-model="countForm.reason" placeholder="Obligatorisk orsak *" class="w-full rounded-lg border border-[#e5e6df] px-3 py-1.5" />
        <div class="flex justify-end gap-2 pt-2">
          <Button variant="subtle" @click="showCountModal = false">Avbryt</Button>
          <button type="button" class="px-4 py-2 rounded-lg bg-[#1c1e1a] text-white text-sm font-medium" @click="submitCountCorrection">
            Spara räknat saldo
          </button>
        </div>
      </div>
    </div>

    <!-- Modal: New Warehouse Task (View 42) -->
    <div v-if="showTaskModal" class="fixed inset-0 bg-black/40 z-50 flex items-center justify-center p-4">
      <div class="bg-white rounded-2xl max-w-md w-full p-6 space-y-3 text-sm">
        <h2 class="text-lg font-bold">Skapa lageruppgift</h2>
        <input v-model="taskForm.title" placeholder="Rubrik *" class="w-full rounded-lg border border-[#e5e6df] px-3 py-1.5" />
        <textarea v-model="taskForm.instructions" placeholder="Instruktioner (internt)" rows="3" class="w-full rounded-lg border border-[#e5e6df] px-3 py-1.5" />
        <div class="grid grid-cols-2 gap-2">
          <input v-model="taskForm.assigned_to" placeholder="Ansvarig e-post" class="rounded-lg border border-[#e5e6df] px-3 py-1.5" />
          <input v-model="taskForm.due_date" type="date" class="rounded-lg border border-[#e5e6df] px-3 py-1.5" />
        </div>
        <div class="flex justify-end gap-2 pt-2">
          <Button variant="subtle" @click="showTaskModal = false">Avbryt</Button>
          <button type="button" class="px-4 py-2 rounded-lg bg-[#1c1e1a] text-white text-sm font-medium" @click="submitTask">
            Skapa uppgift
          </button>
        </div>
      </div>
    </div>
  </div>
</template>
