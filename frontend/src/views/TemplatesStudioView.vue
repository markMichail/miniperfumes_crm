<script setup>
import { onMounted, reactive, ref } from "vue";
import { Badge, Button } from "frappe-ui";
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

// PDF Layout Editor state
const pdfForm = reactive({
  language: "SV",
  variant: "Customer Confirmation",
  title: "Bekräftelse {{order_ref}}",
  font_family: "Inter",
  accent_color: "#b5c935",
  visible_fields: ["order_ref", "signed_date", "customer_name", "company_name", "net_total"],
  section_order: ["Header", "Customer", "Items", "Totals", "Signature"],
  text_blocks: [{ heading: "Tack för din order", body: "Hej {{customer_name}}, bifogat finner du bekräftelse för {{order_ref}}." }],
});
const pdfTemplates = ref([]);
const livePreview = ref(null);

// Email Template Editor state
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

// Event Rules state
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
      template_data: {
        form_type: selectedForm.value,
        ...pdfForm,
      },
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
      rule_data: {
        form_type: selectedForm.value,
        ...ruleForm,
        is_enabled: ruleForm.is_enabled ? 1 : 0,
      },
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
  <div class="space-y-4">
    <div>
      <div class="text-xs font-semibold uppercase tracking-wider text-[#8a8d82]">Studio</div>
      <h1 class="text-2xl font-bold tracking-tight">Dokument &amp; utskick.</h1>
    </div>

    <div v-if="notice" class="bg-[#f3f6df] border border-[#dce4a8] text-xs px-3.5 py-2.5 rounded-xl">{{ notice }}</div>
    <div v-if="errorMsg" class="bg-red-50 border border-red-200 text-red-700 text-xs px-3.5 py-2.5 rounded-xl">{{ errorMsg }}</div>

    <!-- 4 Form Selector Cards -->
    <div class="grid grid-cols-2 lg:grid-cols-4 gap-3">
      <button
        v-for="ft in FORM_TYPES"
        :key="ft"
        type="button"
        @click="selectedForm = ft; loadAll()"
        :class="['text-left p-3.5 rounded-2xl border transition-colors', selectedForm === ft ? 'bg-[#f3f6df] border-[#bdd03b] font-semibold' : 'bg-white border-[#e7e8e0]']"
      >
        <div class="text-sm">{{ ft }}</div>
        <div class="text-[11px] text-[#6b6e65] mt-0.5">SV &amp; DA mallar</div>
      </button>
    </div>

    <!-- Studio Sub-Tabs -->
    <div class="flex gap-2">
      <button type="button" @click="studioTab = 'pdf'" :class="['px-3.5 py-1.5 rounded-xl text-xs font-medium', studioTab === 'pdf' ? 'bg-[#1c1e1a] text-white' : 'bg-white border border-[#e5e6df]']">1. PDF-layout (No-code)</button>
      <button type="button" @click="studioTab = 'email'" :class="['px-3.5 py-1.5 rounded-xl text-xs font-medium', studioTab === 'email' ? 'bg-[#1c1e1a] text-white' : 'bg-white border border-[#e5e6df]']">2. E-postmallar</button>
      <button type="button" @click="studioTab = 'rules'" :class="['px-3.5 py-1.5 rounded-xl text-xs font-medium', studioTab === 'rules' ? 'bg-[#1c1e1a] text-white' : 'bg-white border border-[#e5e6df]']">3. Händelseregler</button>
    </div>

    <!-- 1. Split-Pane PDF Layout Studio -->
    <div v-if="studioTab === 'pdf'" class="grid grid-cols-1 lg:grid-cols-12 gap-5 items-start">
      <div class="lg:col-span-6 bg-white border border-[#e7e8e0] rounded-2xl p-5 space-y-4 text-xs">
        <div class="grid grid-cols-2 gap-3">
          <label class="block">
            <span class="text-[#6b6e65]">Språk</span>
            <select v-model="pdfForm.language" class="mt-1 w-full rounded-lg border border-[#e5e6df] px-2.5 py-1.5 text-sm">
              <option value="SV">Svenska (SV)</option>
              <option value="DA">Danska (DA)</option>
            </select>
          </label>
          <label class="block">
            <span class="text-[#6b6e65]">Variant</span>
            <select v-model="pdfForm.variant" class="mt-1 w-full rounded-lg border border-[#e5e6df] px-2.5 py-1.5 text-sm">
              <option value="Customer Confirmation">Kundbekräftelse</option>
              <option value="Admin Invoice Basis">Internt fakturaunderlag (Admin)</option>
            </select>
          </label>
        </div>

        <label class="block">
          <span class="text-[#6b6e65]">Rubrik</span>
          <input v-model="pdfForm.title" class="mt-1 w-full rounded-lg border border-[#e5e6df] px-3 py-1.5 text-sm" />
        </label>

        <div>
          <div class="font-semibold mb-1.5">Synliga fält (interna fält &amp; BCC filtreras bort på kund-PDF)</div>
          <div class="grid grid-cols-2 gap-1.5">
            <label v-for="f in ALL_FIELDS" :key="f.key" class="flex items-center gap-1.5">
              <input type="checkbox" :checked="pdfForm.visible_fields.includes(f.key)" @change="toggleField(f.key)" />
              <span>{{ f.label }}</span>
            </label>
          </div>
        </div>

        <div>
          <div class="font-semibold mb-1.5">Sektionsordning</div>
          <div class="space-y-1">
            <div v-for="(sec, idx) in pdfForm.section_order" :key="sec" class="px-3 py-1.5 rounded-lg bg-[#f8f8f5] flex items-center justify-between">
              <span>{{ idx + 1 }}. {{ sec }}</span>
              <div class="flex gap-1">
                <button type="button" class="px-1.5 border rounded bg-white" @click="moveSection(idx, -1)">↑</button>
                <button type="button" class="px-1.5 border rounded bg-white" @click="moveSection(idx, 1)">↓</button>
              </div>
            </div>
          </div>
        </div>

        <div class="flex gap-2 pt-2">
          <Button variant="subtle" @click="savePdf(false)">Spara utkast</Button>
          <button type="button" class="px-4 py-2 rounded-xl bg-[#1c1e1a] text-white font-medium" @click="savePdf(true)">
            Publicera för nya dokument
          </button>
        </div>
      </div>

      <!-- Live Sanitized PDF Preview -->
      <div class="lg:col-span-6 bg-white border border-[#e7e8e0] rounded-2xl p-6 space-y-3 text-xs">
        <div class="flex items-center justify-between border-b border-[#efefe9] pb-3">
          <div>
            <div class="text-[10px] uppercase tracking-wider text-[#8a8d82]">Förhandsvisning ({{ pdfForm.language }})</div>
            <div class="text-lg font-bold">{{ livePreview?.title || pdfForm.title }}</div>
          </div>
          <Badge theme="gray" variant="subtle">{{ pdfForm.variant }}</Badge>
        </div>
        <div class="space-y-2">
          <div v-for="sec in pdfForm.section_order" :key="sec" class="p-3 rounded-xl bg-[#fafaf7] border border-[#eeeee8]">
            <div class="font-semibold text-[#1c1e1a]">{{ sec }}</div>
            <div v-if="sec === 'Customer'" class="text-[#6b6e65] mt-1">Exempelbutiken Malmö · Exempelbolaget AB</div>
            <div v-else-if="sec === 'Totals'" class="text-[#6b6e65] mt-1">Netto: 1 080 {{ pdfForm.language === "DA" ? "DKK" : "SEK" }}</div>
            <div v-else class="text-[#8a8d82] mt-0.5">Visas enligt valda fält ({{ pdfForm.visible_fields.length }} st)</div>
          </div>
        </div>
        <div class="text-[11px] text-[#8a8d82] pt-2">
          Sparade versioner för {{ selectedForm }}: {{ pdfTemplates.length }} st
        </div>
      </div>
    </div>

    <!-- 2. Email Template Editor -->
    <div v-else-if="studioTab === 'email'" class="grid grid-cols-1 lg:grid-cols-12 gap-5 items-start">
      <div class="lg:col-span-7 bg-white border border-[#e7e8e0] rounded-2xl p-5 space-y-3 text-xs">
        <div class="grid grid-cols-2 gap-3">
          <label class="block">
            <span class="text-[#6b6e65]">Meddelandenyckel</span>
            <input v-model="emailForm.message_key" class="mt-1 w-full rounded-lg border border-[#e5e6df] px-3 py-1.5 text-sm" />
          </label>
          <label class="block">
            <span class="text-[#6b6e65]">Språk</span>
            <select v-model="emailForm.language" class="mt-1 w-full rounded-lg border border-[#e5e6df] px-2.5 py-1.5 text-sm">
              <option value="SV">SV</option>
              <option value="DA">DA</option>
            </select>
          </label>
        </div>

        <label class="inline-flex items-center gap-2 font-medium">
          <input v-model="emailForm.is_admin_invoice_basis" type="checkbox" />
          <span>Endast internt fakturaunderlag (skickas strikt enbart till Admin-e-post)</span>
        </label>

        <div class="grid grid-cols-1 sm:grid-cols-3 gap-2">
          <input v-model="emailForm.to_tokens" placeholder="Till (t.ex. customer_email)" class="rounded-lg border border-[#e5e6df] px-2.5 py-1.5" />
          <input v-model="emailForm.cc_tokens" placeholder="Kopia (CC)" class="rounded-lg border border-[#e5e6df] px-2.5 py-1.5" />
          <input v-model="emailForm.bcc_tokens" placeholder="Dold kopia (BCC)" class="rounded-lg border border-[#e5e6df] px-2.5 py-1.5" />
        </div>

        <input v-model="emailForm.subject_template" placeholder="Ämnesrad" class="w-full rounded-lg border border-[#e5e6df] px-3 py-1.5 text-sm" />

        <div class="flex flex-wrap gap-1">
          <button v-for="tok in TOKENS" :key="tok" type="button" class="px-2 py-0.5 rounded bg-[#f3f6df] border border-[#dce4a8]" @click="insertToken(tok)">
            + {{ tok }}
          </button>
        </div>

        <textarea v-model="emailForm.body_template" rows="6" class="w-full rounded-lg border border-[#e5e6df] px-3 py-2 text-sm" />

        <button type="button" class="px-4 py-2 rounded-xl bg-[#1c1e1a] text-white font-medium" @click="saveEmailTpl">
          Spara e-postmall
        </button>
      </div>

      <div class="lg:col-span-5 bg-white border border-[#e7e8e0] rounded-2xl p-5 space-y-2 text-xs">
        <h3 class="font-semibold text-sm">Sparade e-postmallar ({{ emailTemplates.length }})</h3>
        <div v-if="!emailTemplates.length" class="text-[#6b6e65]">Inga sparade ännu.</div>
        <div v-for="et in emailTemplates" :key="et.name" class="p-3 rounded-xl border border-[#efefe9]">
          <div class="font-semibold">{{ et.message_key }} ({{ et.language }})</div>
          <div class="text-[#6b6e65] truncate">{{ et.subject_template }}</div>
        </div>
      </div>
    </div>

    <!-- 3. Event Sending Rules -->
    <div v-else class="grid grid-cols-1 lg:grid-cols-12 gap-5 items-start">
      <div class="lg:col-span-5 bg-white border border-[#e7e8e0] rounded-2xl p-5 space-y-3 text-xs">
        <h3 class="font-semibold text-sm">Ny utskicksregel</h3>
        <input v-model="ruleForm.rule_name" placeholder="Regelnamn" class="w-full rounded-lg border border-[#e5e6df] px-3 py-1.5 text-sm" />
        <select v-model="ruleForm.email_template" class="w-full rounded-lg border border-[#e5e6df] px-3 py-1.5 text-sm">
          <option value="">Välj e-postmall…</option>
          <option v-for="et in emailTemplates" :key="et.name" :value="et.name">{{ et.message_key }} ({{ et.language }})</option>
        </select>
        <div class="grid grid-cols-2 gap-2">
          <select v-model="ruleForm.event_name" class="rounded-lg border border-[#e5e6df] px-2.5 py-1.5 text-sm">
            <option value="on_confirm">Vid bekräftelse</option>
            <option value="on_amend">Vid ny revision</option>
            <option value="on_dispatch">Vid utskick</option>
          </select>
          <select v-model="ruleForm.country" class="rounded-lg border border-[#e5e6df] px-2.5 py-1.5 text-sm">
            <option value="Any">Alla länder</option>
            <option value="Sweden">Sverige</option>
            <option value="Denmark">Danmark</option>
          </select>
        </div>
        <button type="button" class="px-4 py-2 rounded-xl bg-[#1c1e1a] text-white font-medium" @click="saveRule">
          Spara regel
        </button>
      </div>

      <div class="lg:col-span-7 bg-white border border-[#e7e8e0] rounded-2xl p-5 space-y-2 text-xs">
        <h3 class="font-semibold text-sm">Aktiva &amp; pausade regler ({{ emailRules.length }})</h3>
        <div v-if="!emailRules.length" class="text-[#6b6e65]">Inga regler ännu.</div>
        <div v-for="r in emailRules" :key="r.name" class="p-3 rounded-xl border border-[#efefe9] flex items-center justify-between gap-2">
          <div>
            <div class="font-semibold text-sm">{{ r.rule_name }}</div>
            <div class="text-[#6b6e65]">{{ r.event_name }} · {{ r.country }} · Mall: {{ r.email_template }}</div>
          </div>
          <div class="flex items-center gap-2">
            <Badge :theme="Number(r.is_enabled) ? 'green' : 'gray'" variant="subtle">
              {{ Number(r.is_enabled) ? "Aktiv" : "Pausad" }}
            </Badge>
            <Button size="sm" variant="subtle" @click="toggleRuleEnabled(r)">
              {{ Number(r.is_enabled) ? "Pausa" : "Aktivera" }}
            </Button>
          </div>
        </div>
      </div>
    </div>
  </div>
</template>