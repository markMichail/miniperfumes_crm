<script setup>
import { onMounted, ref } from "vue";
import PageHeader from "../components/PageHeader.vue";
import StatusPill from "../components/StatusPill.vue";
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
  <div class="space-y-6">
    <PageHeader
      eyebrow="E-postkö & logg"
      title="Utskickshistorik"
      subtitle="Full spårbarhet över mottagare, bilagor och idempotenta omförsök."
    >
      <template #actions>
        <button type="button" class="mp-btn-secondary" @click="loadLogs">Uppdatera</button>
      </template>
    </PageHeader>

    <div class="rounded-xl bg-[#f4f6e9] border border-[#e3e8c6] px-4 py-3 text-[13px] text-[#4c5627]">
      Alla utskick är skyddade av dubbel kill-switch och dedupliceringsnyckel. Ett omförsök skapar aldrig dubbletter av order, fakturaunderlag eller lagerrörelser.
    </div>

    <div v-if="notice" class="bg-[#f2f6dc] border border-[#dce4a8] text-[#3f4a14] text-[13px] px-4 py-3 rounded-xl">{{ notice }}</div>
    <div v-if="errorMsg" class="bg-red-50 border border-red-200 text-red-700 text-[13px] px-4 py-3 rounded-xl">{{ errorMsg }}</div>

    <div class="mp-card p-6">
      <div v-if="loading" class="text-sm text-[#7c7f74] py-6">Laddar utskick…</div>
      <div v-else-if="!logs.length" class="text-sm text-[#7c7f74] py-6">
        Inga utskick loggade ännu.
      </div>
      <div v-else class="divide-y divide-[#f2f2ec]">
        <div v-for="row in logs" :key="row.name" class="py-4 flex flex-wrap items-center justify-between gap-3">
          <div class="min-w-0">
            <div class="font-semibold text-[14px] text-[#111827]">{{ row.subject }}</div>
            <div class="text-[12.5px] text-[#7c7f74] mt-0.5">
              Till: {{ row.to_recipients || "—" }} · Referens: {{ row.source_name }} · Försök: {{ row.retry_count }}
            </div>
          </div>
          <div class="flex items-center gap-2 shrink-0">
            <StatusPill v-if="Number(row.has_pdf_attachment)" tone="neutral">PDF</StatusPill>
            <StatusPill :tone="row.status === 'Queued' || row.status === 'Sent' ? 'sage' : 'amber'">
              {{ row.status }}
            </StatusPill>
            <button type="button" class="mp-btn-sm" @click="retryLog(row.name)">Försök igen</button>
          </div>
        </div>
      </div>
    </div>

    <div class="mp-footer-strip">
      <span>MiniPerfumes.se · Utskickshistorik</span>
      <span>Idempotent kölogg · Intern fakturabasis läcker aldrig till kund</span>
    </div>
  </div>
</template>
