<script setup>
import { computed, onMounted, reactive, ref } from "vue";
import { useRoute } from "vue-router";
import PageHeader from "../components/PageHeader.vue";
import StatusPill from "../components/StatusPill.vue";
import { callCrmApi, makeIdempotencyKey } from "../lib/api";
import { crmState, hasPerm } from "../lib/context";

const route = useRoute();
const activeTab = ref(route.query.tab === "tasks" ? "tasks" : "stock");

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

const showReceiveModal = ref(false);
const showTransferModal = ref(false);
const showCountModal = ref(false);
const receiveForm = reactive({ item_code: "", qty: 1, condition: "Saleable", reference: "", comments: "" });
const transferForm = reactive({ target_location: "Van - Sales 1 - LV", target_condition: "Saleable", item_code: "", qty: 1, comments: "" });
const countForm = reactive({ item_code: "", expected_current_qty: 0, counted_qty: 0, reason: "" });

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

const kpis = computed(() => {
  let physical = 0;
  let reserved = 0;
  let available = 0;
  for (const row of stockData.value.items || []) {
    physical += Number(row.physical_qty || 0);
    reserved += Number(row.reserved_qty || 0);
    available += Number(row.available_qty || 0);
  }
  return {
    physical,
    reserved,
    available,
    openTasks: tasks.value.filter((t) => t.status !== "Done").length,
  };
});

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
  <div class="space-y-6">
    <PageHeader
      eyebrow="Full kontroll på varje flaska"
      title="Lager"
      subtitle="Saldon, reservationer, tillgängligt per plats & skick samt interna lageruppgifter."
    >
      <template #actions>
        <button
          v-if="hasPerm('can_record_stock_movements') && activeTab === 'stock'"
          type="button"
          class="mp-btn-secondary"
          @click="showTransferModal = true"
        >
          Flytta varor
        </button>
        <button
          v-if="hasPerm('can_record_stock_movements') && activeTab === 'stock'"
          type="button"
          class="mp-btn-primary"
          @click="showReceiveModal = true"
        >
          + Registrera inleverans
        </button>
        <button
          v-if="hasPerm('can_record_stock_movements') && activeTab === 'tasks'"
          type="button"
          class="mp-btn-primary"
          @click="showTaskModal = true"
        >
          + Ny lageruppgift
        </button>
      </template>
    </PageHeader>

    <!-- 4 KPI Cards (DESIGNFÖRSLAG 10) -->
    <div class="grid grid-cols-2 lg:grid-cols-4 gap-4">
      <div class="mp-card p-5">
        <div class="text-[12.5px] text-[#7c7f74]">Fysiskt i vald plats</div>
        <div class="text-[28px] font-bold text-[#111827] mt-2 tabular-nums">{{ kpis.physical }}</div>
      </div>
      <div class="mp-card p-5">
        <div class="text-[12.5px] text-[#7c7f74]">Reserverat</div>
        <div class="text-[28px] font-bold text-[#8a5a08] mt-2 tabular-nums">{{ kpis.reserved }}</div>
      </div>
      <div class="mp-card p-5">
        <div class="text-[12.5px] text-[#7c7f74]">Tillgängligt</div>
        <div class="text-[28px] font-bold text-[#111827] mt-2 tabular-nums">{{ kpis.available }}</div>
      </div>
      <div class="mp-card p-5">
        <div class="text-[12.5px] text-[#7c7f74]">Öppna lageruppgifter</div>
        <div class="text-[28px] font-bold text-[#111827] mt-2 tabular-nums">{{ kpis.openTasks }}</div>
      </div>
    </div>

    <!-- Soft Lime Pill Tabs -->
    <div class="flex flex-wrap gap-2">
      <button
        type="button"
        @click="activeTab = 'stock'"
        :class="['mp-tab-pill', activeTab === 'stock' ? 'mp-tab-pill-active' : 'mp-tab-pill-idle']"
      >
        Lagersaldo
      </button>
      <button
        type="button"
        @click="activeTab = 'tasks'"
        :class="['mp-tab-pill', activeTab === 'tasks' ? 'mp-tab-pill-active' : 'mp-tab-pill-idle']"
      >
        Lageruppgifter ({{ kpis.openTasks }})
      </button>
    </div>

    <div v-if="notice" class="bg-[#f2f6dc] border border-[#dce4a8] text-[#3f4a14] text-[13px] px-4 py-3 rounded-xl">{{ notice }}</div>
    <div v-if="errorMsg" class="bg-red-50 border border-red-200 text-red-700 text-[13px] px-4 py-3 rounded-xl whitespace-pre-line">{{ errorMsg }}</div>

    <!-- TAB 1: STOCK OVERVIEW -->
    <div v-if="activeTab === 'stock'" class="mp-card p-6 space-y-5">
      <div class="grid grid-cols-1 sm:grid-cols-2 lg:grid-cols-5 gap-3">
        <select v-model="location" class="mp-input" @change="loadStock">
          <option v-for="loc in locations" :key="loc.name" :value="loc.name">{{ loc.name }}</option>
        </select>
        <select v-model="condition" class="mp-input" @change="loadStock">
          <option value="Saleable">Säljbart</option>
          <option value="Tester">Testare</option>
          <option value="Damaged">Skadat</option>
          <option value="Transit">I transit</option>
          <option value="Trial">På test hos butik</option>
        </select>
        <select v-model="category" class="mp-input" @change="loadStock">
          <option value="">Alla kategorier</option>
          <option value="Pocket">Pocket</option>
          <option value="Mini">Mini</option>
        </select>
        <select v-model="balanceFilter" class="mp-input" @change="loadStock">
          <option value="all">Alla saldon</option>
          <option value="in_stock">I lager (&gt;0)</option>
          <option value="low_stock">Lågt saldo (&lt;20)</option>
          <option value="out_of_stock">Slut (0)</option>
        </select>
        <input v-model="search" type="search" placeholder="Sök artikel…" class="mp-input" @input="loadStock" />
      </div>

      <div class="rounded-xl bg-[#f4f6e9] border border-[#e3e8c6] px-4 py-2.5 text-[12.5px] text-[#4c5627] flex flex-wrap items-center justify-between gap-2">
        <span>Aktivt lagerställe: <strong>{{ stockData.warehouse }}</strong></span>
        <span v-if="location === 'Main warehouse - LV' && condition === 'Saleable'">
          Shopify delar endast <strong>Main warehouse - LV (Säljbart minus reservationer)</strong>.
        </span>
      </div>

      <div class="overflow-x-auto">
        <table class="w-full text-[13.5px] text-left border-collapse">
          <thead>
            <tr class="text-[11.5px] text-[#8b8e83] border-b border-[#efefe9]">
              <th class="py-3 pr-3 font-medium">Artikel</th>
              <th class="py-3 pr-3 font-medium">Kategori</th>
              <th class="py-3 pr-3 text-right font-medium">Fysiskt</th>
              <th class="py-3 pr-3 text-right font-medium">Reserverat</th>
              <th class="py-3 pr-3 text-right font-medium">Tillgängligt</th>
              <th v-if="location === 'Main warehouse - LV' && condition === 'Saleable'" class="py-3 pr-3 text-right font-medium">Shopify</th>
              <th class="py-3 text-right font-medium">Åtgärd</th>
            </tr>
          </thead>
          <tbody class="divide-y divide-[#f2f2ec]">
            <tr v-if="loadingStock">
              <td colspan="7" class="py-8 text-center text-[#7c7f74]">Laddar lager…</td>
            </tr>
            <tr v-for="row in stockData.items" :key="row.item_code" class="hover:bg-[#fafaf8]">
              <td class="py-3.5 pr-3">
                <div class="font-semibold text-[#111827]">{{ row.item_code }}</div>
                <div class="text-[12px] text-[#7c7f74]">{{ row.item_name }}</div>
              </td>
              <td class="py-3.5 pr-3">
                <StatusPill tone="neutral">{{ row.custom_type }} · {{ row.custom_range || "Standard" }}</StatusPill>
              </td>
              <td class="py-3.5 pr-3 text-right font-medium tabular-nums">{{ row.physical_qty }}</td>
              <td class="py-3.5 pr-3 text-right text-[#8a5a08] tabular-nums">{{ row.reserved_qty }}</td>
              <td class="py-3.5 pr-3 text-right font-bold text-[#111827] tabular-nums">{{ row.available_qty }}</td>
              <td v-if="location === 'Main warehouse - LV' && condition === 'Saleable'" class="py-3.5 pr-3 text-right">
                <StatusPill tone="sage">{{ shopifyMap[row.item_code] ?? row.available_qty }}</StatusPill>
              </td>
              <td class="py-3.5 text-right">
                <button v-if="hasPerm('can_record_stock_movements')" type="button" class="mp-btn-sm" @click="openCountModal(row)">
                  Redigera saldo
                </button>
              </td>
            </tr>
          </tbody>
        </table>
      </div>
    </div>

    <!-- TAB 2: WAREHOUSE TASKS -->
    <div v-else class="space-y-4">
      <div class="rounded-xl bg-[#f4f6e9] border border-[#e3e8c6] px-4 py-3 text-[13px] text-[#4c5627]">
        Interna lageruppgifter. En uppgift eller klarmarkering skapar <strong>aldrig</strong> lagerrörelser automatiskt.
      </div>
      <div v-if="loadingTasks" class="mp-card p-6 text-sm text-[#7c7f74]">Laddar uppgifter…</div>
      <div v-else-if="!tasks.length" class="mp-card p-6 text-sm text-[#7c7f74]">Inga lageruppgifter ännu.</div>
      <div v-for="task in tasks" :key="task.name" class="mp-card p-5 space-y-3">
        <div class="flex flex-wrap items-start justify-between gap-3">
          <div>
            <div class="font-semibold text-[15px] text-[#111827]">{{ task.title }}</div>
            <div class="text-[12px] text-[#7c7f74] mt-0.5">
              {{ task.warehouse || "Valfritt lager" }} · Ansvarig: {{ task.assigned_to || "Ej tilldelad" }} · Förfaller: {{ task.due_date || "—" }}
            </div>
            <p v-if="task.instructions" class="text-[13.5px] mt-2 text-[#42463d]">{{ task.instructions }}</p>
          </div>
          <select :value="task.status" class="mp-input w-36 h-9 text-[12.5px]" @change="changeTaskStatus(task.name, $event.target.value)">
            <option value="To do">Att göra</option>
            <option value="Ongoing">Pågår</option>
            <option value="Done">Klar</option>
          </select>
        </div>
        <div class="flex gap-2.5 pt-3 border-t border-[#f0f0eb]">
          <input
            v-model="commentInputs[task.name]"
            placeholder="Lägg till intern kommentar…"
            class="mp-input h-10 text-[13px] flex-1"
            @keyup.enter="addComment(task.name)"
          />
          <button type="button" class="mp-btn-secondary h-10 text-xs" @click="addComment(task.name)">Kommentera</button>
        </div>
      </div>
    </div>

    <div class="mp-footer-strip">
      <span>MiniPerfumes.se · Lager</span>
      <span>Saldokorrigering anger nytt räknat totalsaldo · Bilar, testare &amp; skadat är separerade från Shopify</span>
    </div>

    <!-- Modals -->
    <div v-if="showReceiveModal" class="fixed inset-0 bg-black/40 z-50 flex items-center justify-center p-4">
      <div class="bg-white rounded-2xl max-w-md w-full p-6 space-y-4">
        <h2 class="text-lg font-bold">Registrera inleverans ({{ location }})</h2>
        <select v-model="receiveForm.item_code" class="mp-input">
          <option value="">Välj artikel…</option>
          <option v-for="row in stockData.items" :key="row.item_code" :value="row.item_code">
            {{ row.item_code }} — {{ row.item_name }}
          </option>
        </select>
        <div class="grid grid-cols-2 gap-3">
          <input v-model.number="receiveForm.qty" type="number" min="1" placeholder="Antal" class="mp-input" />
          <select v-model="receiveForm.condition" class="mp-input">
            <option value="Saleable">Säljbart</option>
            <option value="Tester">Testare</option>
            <option value="Damaged">Skadat</option>
          </select>
        </div>
        <input v-model="receiveForm.reference" placeholder="Referens / följesedel" class="mp-input" />
        <textarea v-model="receiveForm.comments" placeholder="Kommentar" class="mp-textarea" rows="2" />
        <div class="flex justify-end gap-2 pt-2">
          <button type="button" class="mp-btn-secondary" @click="showReceiveModal = false">Stäng</button>
          <button type="button" class="mp-btn-primary" @click="submitReceive">Bokför inleverans</button>
        </div>
      </div>
    </div>

    <div v-if="showTransferModal" class="fixed inset-0 bg-black/40 z-50 flex items-center justify-center p-4">
      <div class="bg-white rounded-2xl max-w-md w-full p-6 space-y-4">
        <h2 class="text-lg font-bold">Flytta varor från {{ location }}</h2>
        <select v-model="transferForm.item_code" class="mp-input">
          <option value="">Välj artikel…</option>
          <option v-for="row in stockData.items" :key="row.item_code" :value="row.item_code">
            {{ row.item_code }} — {{ row.item_name }} (Tillg: {{ row.available_qty }})
          </option>
        </select>
        <input v-model.number="transferForm.qty" type="number" min="1" placeholder="Antal" class="mp-input" />
        <div class="grid grid-cols-2 gap-3">
          <select v-model="transferForm.target_location" class="mp-input">
            <option v-for="loc in locations" :key="loc.name" :value="loc.name">{{ loc.name }}</option>
          </select>
          <select v-model="transferForm.target_condition" class="mp-input">
            <option value="Saleable">Säljbart</option>
            <option value="Tester">Testare</option>
            <option value="Damaged">Skadat</option>
          </select>
        </div>
        <textarea v-model="transferForm.comments" placeholder="Kommentar" class="mp-textarea" rows="2" />
        <div class="flex justify-end gap-2 pt-2">
          <button type="button" class="mp-btn-secondary" @click="showTransferModal = false">Stäng</button>
          <button type="button" class="mp-btn-primary" @click="submitTransfer">Bekräfta flytt</button>
        </div>
      </div>
    </div>

    <div v-if="showCountModal" class="fixed inset-0 bg-black/40 z-50 flex items-center justify-center p-4">
      <div class="bg-white rounded-2xl max-w-md w-full p-6 space-y-4">
        <h2 class="text-lg font-bold">Redigera saldo — {{ countForm.item_code }}</h2>
        <p class="text-[13px] text-[#7c7f74]">
          Ange det <strong>nya räknade totalsaldot</strong> (inte förändring). Nuvarande saldo: <strong>{{ countForm.expected_current_qty }}</strong>.
        </p>
        <input v-model.number="countForm.counted_qty" type="number" min="0" class="mp-input" />
        <input v-model="countForm.reason" placeholder="Obligatorisk orsak *" class="mp-input" />
        <div class="flex justify-end gap-2 pt-2">
          <button type="button" class="mp-btn-secondary" @click="showCountModal = false">Avbryt</button>
          <button type="button" class="mp-btn-primary" @click="submitCountCorrection">Spara räknat saldo</button>
        </div>
      </div>
    </div>

    <div v-if="showTaskModal" class="fixed inset-0 bg-black/40 z-50 flex items-center justify-center p-4">
      <div class="bg-white rounded-2xl max-w-md w-full p-6 space-y-4">
        <h2 class="text-lg font-bold">Skapa lageruppgift</h2>
        <input v-model="taskForm.title" placeholder="Rubrik *" class="mp-input" />
        <textarea v-model="taskForm.instructions" placeholder="Instruktioner (internt)" rows="3" class="mp-textarea" />
        <div class="grid grid-cols-2 gap-3">
          <input v-model="taskForm.assigned_to" placeholder="Ansvarig e-post" class="mp-input" />
          <input v-model="taskForm.due_date" type="date" class="mp-input" />
        </div>
        <div class="flex justify-end gap-2 pt-2">
          <button type="button" class="mp-btn-secondary" @click="showTaskModal = false">Avbryt</button>
          <button type="button" class="mp-btn-primary" @click="submitTask">Skapa uppgift</button>
        </div>
      </div>
    </div>
  </div>
</template>
