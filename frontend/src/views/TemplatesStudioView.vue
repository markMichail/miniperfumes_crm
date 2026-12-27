<script setup>
import { onMounted, reactive, ref } from "vue";
import PageHeader from "../components/PageHeader.vue";
import StatusPill from "../components/StatusPill.vue";
import { callCrmApi } from "../lib/api";

const FORM_TYPES = ["Trial Order", "Sales Order", "Trial Settlement", "Exchange"];
const TOKENS = ["{{order_ref}}", "{{customer_name}}", "{{company_name}}", "{{signed_date}}", "{{trial_end_date}}", "{{net_total}}", "{{currency}}"];
const ALL_FIELDS = [
  { key: "order_ref", label: "Ordernummer" },
  { key: "signed_date", label: "Signeringsdatum" },
  { key: "customer_name", label: "Butiksnamn" },
  { key: "company_name", label: "Företagsnamn" },
  { key: "org_no", label: "Org.nr / CVR" },
  { key: "trial_end_date", label: "Testperiod slutdatum" },
  { key: "delivery_method", label: "Leveranssätt" },
  { key: "net_total", label: "Nettobelopp" },
];

const studioTab = ref("pdf");
const selectedForm = ref("Sales Order");
const notice = ref("");
const errorMsg = ref("");

const pdfForm = reactive({
  language: "SV",
  variant: "Customer Confirmation",
  title: "Bekräftelse {{order_ref}}",
  font_family: "Inter",
  accent_color: "#b8cf30",
  visible_fields: ["order_ref", "signed_date", "customer_name", "company_name", "net_total"],
  section_order: ["Header", "Customer", "Items", "Totals", "Signature"],
  text_blocks: [{ heading: "Tack för din order", body: "Hej {{customer_name}}, bifogat finner du bekräftelse för {{order_ref}}." }],
});
const pdfTemplates = ref([]);
const livePreview = ref(null);

const emailTemplates = ref([]);
const emailForm = reactive({
  name: "",
  message_key: "customer_confirmation",
  language: "SV",
  is_admin_invoice_basis: false,
  attach_pdf: true,
  is_active: true,
  to_tokens: "customer_email",
  cc_tokens: "company_billing_email",
  bcc_tokens: "",
  subject_template: "Bekräftelse {{order_ref}} — MiniPerfumes.se",
  body_template: "Hej {{customer_name}},\n\nDin order {{order_ref}} ({{net_total}} {{currency}}) är bekräftad.",
});

const emailRules = ref([]);
const ruleForm = reactive({
  rule_name: "Bekräftelse vid signering (SE)",
  email_template: "",
  event_name: "on_confirm",
  delivery_method: "Any",
  country: "Sweden",
  is_enabled: true,
});

async function loadAll() {
  const [dt, et, er] = await Promise.all([
    callCrmApi("miniperfumes_crm.api.templates.list_document_templates", { form_type: selectedForm.value }, { httpMethod: "GET" }).catch(() => []),
    callCrmApi("miniperfumes_crm.api.templates.list_email_templates", { form_type: selectedForm.value }, { httpMethod: "GET" }).catch(() => []),
    callCrmApi("miniperfumes_crm.api.templates.list_email_rules", { form_type: selectedForm.value }, { httpMethod: "GET" }).catch(() => []),
  ]);
  pdfTemplates.value = dt || [];
  emailTemplates.value = et || [];
  emailRules.value = er || [];
  if (emailTemplates.value.length && !ruleForm.email_template) {
    ruleForm.email_template = emailTemplates.value[0].name;
  }
}

function toggleField(key) {
  const idx = pdfForm.visible_fields.indexOf(key);
  if (idx >= 0) pdfForm.visible_fields.splice(idx, 1);
  else pdfForm.visible_fields.push(key);
}

function moveSection(idx, dir) {
  const next = idx + dir;
  if (next < 0 || next >= pdfForm.section_order.length) return;
  const arr = [...pdfForm.section_order];
  [arr[idx], arr[next]] = [arr[next], arr[idx]];
  pdfForm.section_order = arr;
}

async function savePdf(publish) {
  errorMsg.value = "";
  try {
    const res = await callCrmApi("miniperfumes_crm.api.templates.save_document_template", {
      template_data: { form_type: selectedForm.value, ...pdfForm },
      publish: publish ? 1 : 0,
    });
    notice.value = publish
      ? `Publicerad version ${res.version_number} för nya dokument (historiska PDF:er förblir orörda).`
      : `Utkast sparat (version ${res.version_number}).`;
    await loadAll();
    livePreview.value = await callCrmApi("miniperfumes_crm.api.templates.preview_document_template", {
      template_name: res.template,
    });
  } catch (err) {
    errorMsg.value = err?.message || "Kunde inte spara dokumentmall.";
  }
}

function insertToken(tok) {
  emailForm.body_template = `${emailForm.body_template} ${tok}`;
}

async function saveEmailTpl() {
  errorMsg.value = "";
  try {
    await callCrmApi("miniperfumes_crm.api.templates.save_email_template", {
      template_data: {
        name: emailForm.name || undefined,
        form_type: selectedForm.value,
        message_key: emailForm.message_key,
        language: emailForm.language,
        is_admin_invoice_basis: emailForm.is_admin_invoice_basis ? 1 : 0,
        attach_pdf: emailForm.attach_pdf ? 1 : 0,
        is_active: emailForm.is_active ? 1 : 0,
        to_tokens: emailForm.to_tokens.split(",").map((s) => s.trim()).filter(Boolean),
        cc_tokens: emailForm.cc_tokens.split(",").map((s) => s.trim()).filter(Boolean),
        bcc_tokens: emailForm.bcc_tokens.split(",").map((s) => s.trim()).filter(Boolean),
        subject_template: emailForm.subject_template,
        body_template: emailForm.body_template,
      },
    });
    notice.value = "E-postmall sparad ✓ (inga mejl skickas när kill-switchen är av).";
    await loadAll();
  } catch (err) {
    errorMsg.value = err?.message || "Kunde inte spara e-postmall.";
  }
}

async function saveRule() {
  errorMsg.value = "";
  try {
    await callCrmApi("miniperfumes_crm.api.templates.save_email_rule", {
      rule_data: { form_type: selectedForm.value, ...ruleForm, is_enabled: ruleForm.is_enabled ? 1 : 0 },
    });
    notice.value = "Utskicksregel sparad ✓";
    await loadAll();
  } catch (err) {
    errorMsg.value = err?.message || "Kunde inte spara regel.";
  }
}

async function toggleRuleEnabled(r) {
  await callCrmApi("miniperfumes_crm.api.templates.save_email_rule", {
    rule_data: { ...r, is_enabled: Number(r.is_enabled) ? 0 : 1 },
  });
  await loadAll();
}

onMounted(loadAll);
</script>

<template>
  <div class="space-y-6">
    <PageHeader
      eyebrow="Mallar & automation"
      title="Dokument & utskick"
      subtitle="Anpassa svenska och danska PDF-mallar, e-posttexter och händelseregler utan kod."
    />

    <div v-if="notice" class="bg-[#f2f6dc] border border-[#dce4a8] text-[#3f4a14] text-[13px] px-4 py-3 rounded-xl">{{ notice }}</div>
    <div v-if="errorMsg" class="bg-red-50 border border-red-200 text-red-700 text-[13px] px-4 py-3 rounded-xl">{{ errorMsg }}</div>

    <!-- 4 Form Selector Cards -->
    <div class="grid grid-cols-2 lg:grid-cols-4 gap-3.5">
      <button
        v-for="ft in FORM_TYPES"
        :key="ft"
        type="button"
        @click="selectedForm = ft; loadAll()"
        :class="['text-left p-4 rounded-2xl border transition-all', selectedForm === ft ? 'bg-[#f2f6dc] border-[#bed433] font-semibold shadow-sm' : 'mp-card hover:border-[#d5dcc0]']"
      >
        <div class="text-[14.5px] text-[#111827]">{{ ft }}</div>
        <div class="text-[12px] text-[#7c7f74] mt-0.5">SV &amp; DA mallar</div>
      </button>
    </div>

    <!-- Soft Lime Sub-Tabs -->
    <div class="flex flex-wrap gap-2">
      <button type="button" @click="studioTab = 'pdf'" :class="['mp-tab-pill', studioTab === 'pdf' ? 'mp-tab-pill-active' : 'mp-tab-pill-idle']">1. PDF-layout</button>
      <button type="button" @click="studioTab = 'email'" :class="['mp-tab-pill', studioTab === 'email' ? 'mp-tab-pill-active' : 'mp-tab-pill-idle']">2. E-postmallar</button>
      <button type="button" @click="studioTab = 'rules'" :class="['mp-tab-pill', studioTab === 'rules' ? 'mp-tab-pill-active' : 'mp-tab-pill-idle']">3. Händelseregler</button>
    </div>

    <!-- 1. Split-Pane PDF Layout Studio -->
    <div v-if="studioTab === 'pdf'" class="grid grid-cols-1 lg:grid-cols-12 gap-6 items-start">
      <div class="lg:col-span-6 mp-card p-6 space-y-5">
        <div class="grid grid-cols-2 gap-3.5">
          <div>
            <label class="mp-label">Språk</label>
            <select v-model="pdfForm.language" class="mp-input">
              <option value="SV">Svenska (SV)</option>
              <option value="DA">Danska (DA)</option>
            </select>
          </div>
          <div>
            <label class="mp-label">Variant</label>
            <select v-model="pdfForm.variant" class="mp-input">
              <option value="Customer Confirmation">Kundbekräftelse</option>
              <option value="Admin Invoice Basis">Internt fakturaunderlag (Admin)</option>
            </select>
          </div>
        </div>

        <div>
          <label class="mp-label">Rubrik</label>
          <input v-model="pdfForm.title" class="mp-input" />
        </div>

        <div class="space-y-2">
          <div class="text-[12.5px] font-semibold text-[#111827]">Synliga fält (interna fält &amp; BCC filtreras bort på kund-PDF)</div>
          <div class="grid grid-cols-2 gap-2 text-[13px]">
            <label v-for="f in ALL_FIELDS" :key="f.key" class="flex items-center gap-2 cursor-pointer">
              <input type="checkbox" :checked="pdfForm.visible_fields.includes(f.key)" class="w-4 h-4 rounded accent-[#111827]" @change="toggleField(f.key)" />
              <span>{{ f.label }}</span>
            </label>
          </div>
        </div>

        <div class="space-y-2">
          <div class="text-[12.5px] font-semibold text-[#111827]">Sektionsordning</div>
          <div class="space-y-1.5 text-[13px]">
            <div v-for="(sec, idx) in pdfForm.section_order" :key="sec" class="px-3.5 py-2.5 rounded-xl bg-[#fafaf8] border border-[#ecece6] flex items-center justify-between">
              <span class="font-medium">{{ idx + 1 }}. {{ sec }}</span>
              <div class="flex gap-1.5">
                <button type="button" class="mp-btn-sm px-2 py-1" @click="moveSection(idx, -1)">↑</button>
                <button type="button" class="mp-btn-sm px-2 py-1" @click="moveSection(idx, 1)">↓</button>
              </div>
            </div>
          </div>
        </div>

        <div class="flex flex-wrap gap-2.5 pt-2">
          <button type="button" class="mp-btn-secondary" @click="savePdf(false)">Spara utkast</button>
          <button type="button" class="mp-btn-primary" @click="savePdf(true)">Publicera för nya dokument</button>
        </div>
      </div>

      <!-- Paper Live Preview -->
      <div class="lg:col-span-6 mp-card p-7 space-y-4">
        <div class="flex items-start justify-between border-b border-[#efefe9] pb-4">
          <div class="flex items-center gap-3">
            <div class="w-8 h-8 rounded-full bg-[#bed433] text-[#111827] font-bold flex items-center justify-center text-xs">m.</div>
            <div>
              <div class="text-[10.5px] uppercase tracking-wider text-[#8b8e83]">Förhandsvisning ({{ pdfForm.language }})</div>
              <div class="text-[18px] font-bold text-[#111827]">{{ livePreview?.title || pdfForm.title }}</div>
            </div>
          </div>
          <StatusPill tone="neutral">{{ pdfForm.variant }}</StatusPill>
        </div>

        <div class="space-y-2.5 text-[13px]">
          <div v-for="sec in pdfForm.section_order" :key="sec" class="p-3.5 rounded-xl bg-[#fafaf8] border border-[#ecece6]">
            <div class="font-semibold text-[#111827]">{{ sec }}</div>
            <div v-if="sec === 'Customer'" class="text-[#6b6e65] mt-1">Exempelbutiken Malmö · Exempelbolaget AB</div>
            <div v-else-if="sec === 'Totals'" class="text-[#6b6e65] mt-1 tabular-nums">Netto: 1 080 {{ pdfForm.language === "DA" ? "DKK" : "SEK" }}</div>
            <div v-else class="text-[#8b8e83] mt-0.5">Visas enligt valda fält ({{ pdfForm.visible_fields.length }} st)</div>
          </div>
        </div>
        <div class="text-[12px] text-[#8b8e83] pt-2">
          Sparade mallversioner för {{ selectedForm }}: {{ pdfTemplates.length }} st
        </div>
      </div>
    </div>

    <!-- 2. Email Template Editor -->
    <div v-else-if="studioTab === 'email'" class="grid grid-cols-1 lg:grid-cols-12 gap-6 items-start">
      <div class="lg:col-span-7 mp-card p-6 space-y-4">
        <div class="grid grid-cols-2 gap-3.5">
          <div>
            <label class="mp-label">Meddelandenyckel</label>
            <input v-model="emailForm.message_key" class="mp-input" />
          </div>
          <div>
            <label class="mp-label">Språk</label>
            <select v-model="emailForm.language" class="mp-input">
              <option value="SV">SV</option>
              <option value="DA">DA</option>
            </select>
          </div>
        </div>

        <label class="inline-flex items-center gap-2.5 text-[13px] font-medium cursor-pointer">
          <input v-model="emailForm.is_admin_invoice_basis" type="checkbox" class="w-4 h-4 rounded accent-[#111827]" />
          <span>Endast internt fakturaunderlag (skickas strikt enbart till Admin-e-post)</span>
        </label>

        <div class="grid grid-cols-1 sm:grid-cols-3 gap-3">
          <input v-model="emailForm.to_tokens" placeholder="Till (customer_email)" class="mp-input" />
          <input v-model="emailForm.cc_tokens" placeholder="Kopia (CC)" class="mp-input" />
          <input v-model="emailForm.bcc_tokens" placeholder="Dold kopia (BCC)" class="mp-input" />
        </div>

        <div>
          <label class="mp-label">Ämnesrad</label>
          <input v-model="emailForm.subject_template" class="mp-input" />
        </div>

        <div class="flex flex-wrap gap-1.5">
          <button v-for="tok in TOKENS" :key="tok" type="button" class="px-2.5 py-1 rounded-lg bg-[#eff4cf] text-[#3f4a14] text-xs font-medium hover:bg-[#e5edb8]" @click="insertToken(tok)">
            + {{ tok }}
          </button>
        </div>

        <textarea v-model="emailForm.body_template" rows="6" class="mp-textarea" />

        <button type="button" class="mp-btn-primary" @click="saveEmailTpl">Spara e-postmall</button>
      </div>

      <div class="lg:col-span-5 mp-card p-6 space-y-3">
        <h3 class="font-semibold text-[15px]">Sparade e-postmallar ({{ emailTemplates.length }})</h3>
        <div v-if="!emailTemplates.length" class="text-[13px] text-[#7c7f74]">Inga sparade ännu.</div>
        <div v-for="et in emailTemplates" :key="et.name" class="p-3.5 rounded-xl border border-[#ecece6] bg-[#fafaf8]">
          <div class="font-semibold text-[13.5px] text-[#111827]">{{ et.message_key }} ({{ et.language }})</div>
          <div class="text-[12px] text-[#7c7f74] truncate mt-0.5">{{ et.subject_template }}</div>
        </div>
      </div>
    </div>

    <!-- 3. Event Rules -->
    <div v-else class="grid grid-cols-1 lg:grid-cols-12 gap-6 items-start">
      <div class="lg:col-span-5 mp-card p-6 space-y-4">
        <h3 class="font-semibold text-[15px]">Ny utskicksregel</h3>
        <input v-model="ruleForm.rule_name" placeholder="Regelnamn" class="mp-input" />
        <select v-model="ruleForm.email_template" class="mp-input">
          <option value="">Välj e-postmall…</option>
          <option v-for="et in emailTemplates" :key="et.name" :value="et.name">{{ et.message_key }} ({{ et.language }})</option>
        </select>
        <div class="grid grid-cols-2 gap-3">
          <select v-model="ruleForm.event_name" class="mp-input">
            <option value="on_confirm">Vid bekräftelse</option>
            <option value="on_amend">Vid ny revision</option>
            <option value="on_dispatch">Vid utskick</option>
          </select>
          <select v-model="ruleForm.country" class="mp-input">
            <option value="Any">Alla länder</option>
            <option value="Sweden">Sverige</option>
            <option value="Denmark">Danmark</option>
          </select>
        </div>
        <button type="button" class="mp-btn-primary w-full" @click="saveRule">Spara regel</button>
      </div>

      <div class="lg:col-span-7 mp-card p-6 space-y-3">
        <h3 class="font-semibold text-[15px]">Aktiva &amp; pausade regler ({{ emailRules.length }})</h3>
        <div v-if="!emailRules.length" class="text-[13px] text-[#7c7f74]">Inga regler ännu.</div>
        <div v-for="r in emailRules" :key="r.name" class="p-4 rounded-xl border border-[#ecece6] flex items-center justify-between gap-3">
          <div>
            <div class="font-semibold text-[14px] text-[#111827]">{{ r.rule_name }}</div>
            <div class="text-[12px] text-[#7c7f74]">{{ r.event_name }} · {{ r.country }} · Mall: {{ r.email_template }}</div>
          </div>
          <div class="flex items-center gap-2 shrink-0">
            <StatusPill :tone="Number(r.is_enabled) ? 'sage' : 'neutral'">
              {{ Number(r.is_enabled) ? "Aktiv" : "Pausad" }}
            </StatusPill>
            <button type="button" class="mp-btn-sm" @click="toggleRuleEnabled(r)">
              {{ Number(r.is_enabled) ? "Pausa" : "Aktivera" }}
            </button>
          </div>
        </div>
      </div>
    </div>

    <div class="mp-footer-strip">
      <span>MiniPerfumes.se · Dokument &amp; utskick</span>
      <span>Malländringar påverkar aldrig tidigare signerade dokument</span>
    </div>
  </div>
</template>
