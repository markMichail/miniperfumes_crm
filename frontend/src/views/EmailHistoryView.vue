<script setup>
import { onMounted, ref } from "vue";
import { Badge, Button } from "frappe-ui";
import { callCrmApi } from "../lib/api";

const logs = ref([]);
const loading = ref(true);
const notice = ref("");
const errorMsg = ref("");

async function loadLogs() {
  loading.value = true;
  try {
    logs.value = await callCrmApi("miniperfumes_crm.api.templates.list_email_logs", { limit: 100 }, { httpMethod: "GET" });
  } catch (err) {
    errorMsg.value = err?.message || "Kunde inte ladda utskickshistorik.";
  } finally {
    loading.value = false;
  }
}

async function retryLog(logName) {
  errorMsg.value = "";
  try {
    const res = await callCrmApi("miniperfumes_crm.api.templates.retry_email_log", { log_name: logName });
    notice.value = `Omförsök loggat på ${res.log} (status: ${res.status}, försök #${res.retry_count}). Inga dubbla dokument skapades.`;
    await loadLogs();
  } catch (err) {
    errorMsg.value = err?.message || "Omförsök misslyckades.";
  }
}

onMounted(loadLogs);
</script>

<template>
  <div class="space-y-4">
    <div class="flex items-end justify-between gap-3">
      <div>
        <div class="text-xs font-semibold uppercase tracking-wider text-[#8a8d82]">E-postkö &amp; logg</div>
        <h1 class="text-2xl font-bold tracking-tight">Utskickshistorik.</h1>
      </div>
      <Button variant="subtle" @click="loadLogs">Uppdatera</Button>
    </div>

    <div v-if="notice" class="bg-[#f3f6df] border border-[#dce4a8] text-xs px-3.5 py-2.5 rounded-xl">{{ notice }}</div>
    <div v-if="errorMsg" class="bg-red-50 border border-red-200 text-red-700 text-xs px-3.5 py-2.5 rounded-xl">{{ errorMsg }}</div>

    <div class="bg-white border border-[#e7e8e0] rounded-2xl p-5">
      <div v-if="loading" class="text-sm text-[#6b6e65] py-4">Laddar utskick…</div>
      <div v-else-if="!logs.length" class="text-sm text-[#6b6e65] py-4">
        Inga utskick loggade ännu. Alla utskick är skyddade av dubbel kill-switch tills ni väljer att aktivera e-post.
      </div>
      <div v-else class="divide-y divide-[#f1f1eb] text-xs">
        <div v-for="row in logs" :key="row.name" class="py-3 flex flex-wrap items-center justify-between gap-3">
          <div class="min-w-0">
            <div class="font-semibold text-sm text-[#1c1e1a]">{{ row.subject }}</div>
            <div class="text-[#6b6e65]">
              Till: {{ row.to_recipients || "—" }} · Referens: {{ row.source_name }} · Försök: {{ row.retry_count }}
            </div>
          </div>
          <div class="flex items-center gap-2 shrink-0">
            <Badge v-if="Number(row.has_pdf_attachment)" theme="gray" variant="subtle">PDF</Badge>
            <Badge :theme="row.status === 'Queued' || row.status === 'Sent' ? 'green' : 'orange'" variant="subtle">
              {{ row.status }}
            </Badge>
            <Button size="sm" variant="subtle" @click="retryLog(row.name)">Försök igen</Button>
          </div>
        </div>
      </div>
    </div>
  </div>
</template>