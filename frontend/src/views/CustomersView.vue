<script setup>
import { computed, onMounted, reactive, ref, watch } from "vue";
import { useRoute, useRouter } from "vue-router";
import PageHeader from "../components/PageHeader.vue";
import StatusPill from "../components/StatusPill.vue";
import { callCrmApi, makeIdempotencyKey } from "../lib/api";
import { hasPerm } from "../lib/context";

const route = useRoute();
const router = useRouter();

const customers = ref([]);
const loadingList = ref(true);
const search = ref(String(route.query.q || ""));
const countryFilter = ref("");
const statusFilter = ref("");

const selectedShopName = ref(String(route.query.shop || ""));
const profile = ref(null);
const loadingProfile = ref(false);
const activeSubTab = ref("overview");
const saveNotice = ref("");
const saveError = ref("");

const customerStands = ref([]);
const customerDocs = ref([]);
const customerBills = ref([]);
const billingScope = ref("shop");
const countForm = reactive({ item_code: "", qty: 12, notes: "" });
const allProducts = ref([]);

const showNewModal = ref(false);
const dupResult = ref(null);
const creating = ref(false);
const newForm = reactive({
  company_name: "",
  country: "Sweden",
  org_no: "",
  billing_contact: "",
  billing_email: "",
  billing_phone: "",
  billing_address: "",
  shop_name: "",
  custom_city: "",
  email_id: "",
  mobile_no: "",
  custom_use_company_contact: false,
});

const showAddShopModal = ref(false);
const addShopForm = reactive({
  shop_name: "",
  custom_city: "",
  email_id: "",
  mobile_no: "",
  custom_use_company_contact: false,
});

async function loadCustomers() {
  loadingList.value = true;
  try {
    customers.value = await callCrmApi(
      "miniperfumes_crm.api.customers.list_customers",
      {
        search: search.value || undefined,
        country: countryFilter.value || undefined,
        crm_status: statusFilter.value || undefined,
        limit: 300,
      },
      { httpMethod: "GET" }
    );
    if (!selectedShopName.value && customers.value.length) {
      await selectShop(customers.value[0].name);
    } else if (selectedShopName.value) {
      await selectShop(selectedShopName.value);
    }
  } finally {
    loadingList.value = false;
  }
}

async function selectShop(name) {
  selectedShopName.value = name;
  loadingProfile.value = true;
  saveNotice.value = "";
  saveError.value = "";
  try {
    profile.value = await callCrmApi(
      "miniperfumes_crm.api.customers.get_customer_profile",
      { customer: name },
      { httpMethod: "GET" }
    );
    await loadCustomerActivity(name, profile.value?.company?.name);
  } catch (err) {
    saveError.value = err?.message || "Kunde inte öppna kundkort.";
  } finally {
    loadingProfile.value = false;
  }
}

async function loadCustomerActivity(shopName, companyName) {
  const [st, docs, bills] = await Promise.all([
    callCrmApi("miniperfumes_crm.api.orders.list_customer_stands", { customer: shopName }, { httpMethod: "GET" }).catch(() => []),
    callCrmApi("miniperfumes_crm.api.orders.get_document_history", { customer: shopName }, { httpMethod: "GET" }).catch(() => []),
    callCrmApi(
      "miniperfumes_crm.api.orders.list_billing_records",
      billingScope.value === "company" && companyName ? { company: companyName } : { customer: shopName },
      { httpMethod: "GET" }
    ).catch(() => []),
  ]);
  customerStands.value = st || [];
  customerDocs.value = docs || [];
  customerBills.value = bills || [];
}

async function toggleBillingScope(scope) {
  billingScope.value = scope;
  if (profile.value?.shop?.name) {
    customerBills.value = await callCrmApi(
      "miniperfumes_crm.api.orders.list_billing_records",
      scope === "company" && profile.value?.company?.name
        ? { company: profile.value.company.name }
        : { customer: profile.value.shop.name },
      { httpMethod: "GET" }
    ).catch(() => []);
  }
}

async function saveBillingUpdate(bill, patch) {
  saveNotice.value = "Sparar fakturauppgift…";
  try {
    await callCrmApi("miniperfumes_crm.api.orders.update_billing_record", {
      billing_name: bill.name,
      ...patch,
    });
    saveNotice.value = "Fakturastatus uppdaterad ✓";
    await toggleBillingScope(billingScope.value);
  } catch (err) {
    saveError.value = err?.message || "Kunde inte uppdatera faktura.";
  }
}

async function submitPhysicalCount() {
  if (!profile.value?.shop?.name || !countForm.item_code) return;
  try {
    const res = await callCrmApi("miniperfumes_crm.api.routes.record_physical_shop_count", {
      customer: profile.value.shop.name,
      items: [{ item_code: countForm.item_code, qty: countForm.qty }],
      notes: countForm.notes,
    });
    saveNotice.value = `Fysisk butiksräkning sparad (${res.count_date}) ✓`;
    countForm.notes = "";
    await selectShop(profile.value.shop.name);
  } catch (err) {
    saveError.value = err?.message || "Kunde inte spara fysisk räkning.";
  }
}

const salesHistoryTotals = computed(() => {
  const byCurr = { SEK: 0, DKK: 0 };
  const seen = new Set();
  for (const d of customerDocs.value) {
    if (seen.has(d.source_name)) continue;
    seen.add(d.source_name);
    try {
      const payload = JSON.parse(d.snapshot_json || "{}");
      if (d.form_type === "Sales Order") {
        byCurr[d.currency] = Math.round(((byCurr[d.currency] || 0) + Number(payload.totals?.net_total || 0)) * 100) / 100;
      } else if (d.form_type === "Trial Settlement") {
        byCurr[d.currency] = Math.round(((byCurr[d.currency] || 0) + Number(payload.chargeable_net_total || 0)) * 100) / 100;
      }
    } catch {
      // ignore
    }
  }
  return byCurr;
});

async function saveCompanyField(field, value) {
  if (!profile.value?.company?.name || !hasPerm("can_edit_customers")) return;
  saveNotice.value = "Sparar…";
  saveError.value = "";
  try {
    await callCrmApi("miniperfumes_crm.api.customers.update_company_fields", {
      company_name: profile.value.company.name,
      updates: { [field]: value },
    });
    saveNotice.value = "Sparat ✓ (påverkar ej tidigare bekräftade dokument)";
    await selectShop(selectedShopName.value);
  } catch (err) {
    saveNotice.value = "";
    saveError.value = err?.message || "Kunde inte spara företagsuppgift.";
  }
}

async function saveShopField(field, value) {
  if (!profile.value?.shop?.name || !hasPerm("can_edit_customers")) return;
  saveNotice.value = "Sparar…";
  saveError.value = "";
  try {
    await callCrmApi("miniperfumes_crm.api.customers.update_shop_fields", {
      customer: profile.value.shop.name,
      updates: { [field]: value },
    });
    saveNotice.value = "Sparat ✓";
    await selectShop(selectedShopName.value);
  } catch (err) {
    saveNotice.value = "";
    saveError.value = err?.message || "Kunde inte spara butiksuppgift.";
  }
}

async function runDuplicateCheck() {
  if (!newForm.org_no.trim()) {
    dupResult.value = null;
    return;
  }
  try {
    dupResult.value = await callCrmApi(
      "miniperfumes_crm.api.customers.check_company_duplicate",
      { country: newForm.country, org_no: newForm.org_no },
      { httpMethod: "GET" }
    );
  } catch {
    dupResult.value = null;
  }
}

async function submitNewCompanyAndShop() {
  creating.value = true;
  saveError.value = "";
  try {
    const res = await callCrmApi("miniperfumes_crm.api.customers.create_company_and_first_shop", {
      company_data: {
        company_name: newForm.company_name,
        country: newForm.country,
        org_no: newForm.org_no,
        billing_contact: newForm.billing_contact,
        billing_email: newForm.billing_email,
        billing_phone: newForm.billing_phone,
        billing_address: newForm.billing_address,
      },
      shop_data: {
        shop_name: newForm.shop_name,
        custom_city: newForm.custom_city,
        email_id: newForm.email_id,
        mobile_no: newForm.mobile_no,
        custom_use_company_contact: newForm.custom_use_company_contact ? 1 : 0,
      },
      idempotency_key: makeIdempotencyKey("new-cust"),
    });
    showNewModal.value = false;
    dupResult.value = null;
    await loadCustomers();
    await selectShop(res.shop);
  } catch (err) {
    saveError.value = err?.message || "Kunde inte skapa kund.";
  } finally {
    creating.value = false;
  }
}

async function addShopUnderDuplicateCompany(companyId) {
  creating.value = true;
  saveError.value = "";
  try {
    const res = await callCrmApi("miniperfumes_crm.api.customers.add_shop_to_company", {
      company_name: companyId,
      shop_data: {
        shop_name: newForm.shop_name || addShopForm.shop_name,
        custom_city: newForm.custom_city || addShopForm.custom_city,
        email_id: newForm.email_id || addShopForm.email_id,
        mobile_no: newForm.mobile_no || addShopForm.mobile_no,
        custom_use_company_contact: (newForm.custom_use_company_contact || addShopForm.custom_use_company_contact) ? 1 : 0,
      },
      idempotency_key: makeIdempotencyKey("add-shop"),
    });
    showNewModal.value = false;
    showAddShopModal.value = false;
    dupResult.value = null;
    await loadCustomers();
    await selectShop(res.shop);
  } catch (err) {
    saveError.value = err?.message || "Kunde inte lägga till butik.";
  } finally {
    creating.value = false;
  }
}

const mapsUrl = computed(() => {
  const s = profile.value?.shop;
  if (!s) return "#";
  const q = encodeURIComponent([s.custom_store_name || s.customer_name, s.custom_city, s.territory].filter(Boolean).join(", "));
  return `https://www.google.com/maps/search/?api=1&query=${q}`;
});

const whatsappUrl = computed(() => {
  const raw = profile.value?.effective_contact?.phone || "";
  const digits = raw.replace(/[^0-9]/g, "");
  return digits ? `https://wa.me/${digits}` : "#";
});

watch(
  () => route.query.q,
  (val) => {
    if (val !== undefined) {
      search.value = String(val || "");
      loadCustomers();
    }
  }
);

onMounted(() => {
  loadCustomers();
  callCrmApi("miniperfumes_crm.api.products.list_products", {}, { httpMethod: "GET" })
    .then((p) => { allProducts.value = p || []; })
    .catch(() => {});
});
</script>

<template>
  <div class="space-y-6">
    <PageHeader
      eyebrow="Ditt kundregister"
      title="Kunder"
      subtitle="Företag och butiker samlade på ett ställe · alla säljare kan se kunderna."
    >
      <template #actions>
        <button
          v-if="hasPerm('can_edit_customers')"
          type="button"
          class="mp-btn-primary"
          @click="showNewModal = true"
        >
          + Ny kund
        </button>
      </template>
    </PageHeader>

    <div class="grid grid-cols-1 lg:grid-cols-12 gap-6 items-start">
      <!-- Left Shop Directory -->
      <div class="lg:col-span-4 mp-card p-5 space-y-3.5">
        <input
          v-model="search"
          type="search"
          placeholder="Sök butik, org.nr eller ort…"
          class="mp-input"
          @input="loadCustomers"
        />
        <div class="grid grid-cols-2 gap-2.5">
          <select v-model="countryFilter" class="mp-input h-10 text-[13px]" @change="loadCustomers">
            <option value="">Alla länder</option>
            <option value="Sweden">Sverige</option>
            <option value="Denmark">Danmark</option>
          </select>
          <select v-model="statusFilter" class="mp-input h-10 text-[13px]" @change="loadCustomers">
            <option value="">Alla statusar</option>
            <option value="Test">Test</option>
            <option value="Återförsäljare">Återförsäljare</option>
            <option value="Ingen status">Ingen status</option>
          </select>
        </div>
        <div class="text-[12px] text-[#8b8e83] flex items-center justify-between">
          <span>{{ customers.length }} butiker</span>
          <span>Delat register</span>
        </div>

        <div class="max-h-[65vh] overflow-y-auto divide-y divide-[#f2f2ec] -mx-5 px-3">
          <div v-if="loadingList" class="py-6 px-2 text-xs text-[#8b8e83]">Laddar butiker…</div>
          <button
            v-for="c in customers"
            :key="c.name"
            type="button"
            @click="selectShop(c.name)"
            :class="[
              'w-full text-left py-3 px-3 rounded-xl transition-colors my-1 flex items-start gap-3',
              selectedShopName === c.name ? 'bg-[#f1f6d6]' : 'hover:bg-[#f7f7f4]',
            ]"
          >
            <div class="w-8 h-8 rounded-lg bg-[#efefe9] text-[#3f423a] text-[11px] font-bold flex items-center justify-center shrink-0 mt-0.5">
              {{ c.territory === "Denmark" ? "DK" : "SE" }}
            </div>
            <div class="min-w-0 flex-1">
              <div class="flex items-center justify-between gap-2">
                <div class="font-semibold text-[13.5px] text-[#111827] truncate">{{ c.custom_store_name || c.customer_name }}</div>
                <span class="text-[11px] text-[#7c7f74] shrink-0">{{ c.custom_crm_status || "Ingen" }}</span>
              </div>
              <div class="text-[12px] text-[#7c7f74] truncate mt-0.5">
                {{ c.custom_city || c.territory }} · {{ c.custom_organization_number || "Saknar org.nr" }}
              </div>
            </div>
          </button>
        </div>
      </div>

      <!-- Right Shop & Company Profile -->
      <div class="lg:col-span-8 space-y-5">
        <div v-if="saveNotice" class="bg-[#f2f6dc] border border-[#dce4a8] text-[#3f4a14] text-[13px] px-4 py-3 rounded-xl">
          {{ saveNotice }}
        </div>
        <div v-if="saveError" class="bg-red-50 border border-red-200 text-red-700 text-[13px] px-4 py-3 rounded-xl whitespace-pre-line">
          {{ saveError }}
        </div>

        <div v-if="loadingProfile" class="mp-card p-6 text-sm text-[#7c7f74]">
          Laddar kundkort…
        </div>

        <template v-else-if="profile?.shop">
          <!-- Shop Header Card -->
          <div class="mp-card p-6 space-y-5">
            <div class="flex flex-wrap items-start justify-between gap-4">
              <div class="flex items-start gap-3.5">
                <div class="w-11 h-11 rounded-2xl bg-[#f1f6d6] text-[#4f5d15] font-bold text-sm flex items-center justify-center shrink-0">
                  {{ profile.shop.territory === "Denmark" ? "DK" : "SE" }}
                </div>
                <div>
                  <div class="text-[11px] font-semibold uppercase tracking-[0.13em] text-[#8b8e83]">Kundkort</div>
                  <h2 class="text-[22px] font-bold text-[#111827] leading-tight mt-0.5">
                    {{ profile.shop.custom_store_name || profile.shop.customer_name }}
                  </h2>
                  <div class="text-[13px] text-[#75786d] mt-0.5">
                    {{ profile.company?.company_name || "Ej kopplat företag" }}
                    <span v-if="profile.company?.org_no"> · {{ profile.company.org_no }}</span>
                  </div>
                </div>
              </div>

              <div class="flex flex-wrap gap-2">
                <a v-if="profile.effective_contact?.phone" :href="'tel:' + profile.effective_contact.phone" class="mp-btn-sm">Ring</a>
                <a v-if="profile.effective_contact?.phone" :href="whatsappUrl" target="_blank" rel="noopener" class="mp-btn-sm">WhatsApp</a>
                <a :href="mapsUrl" target="_blank" rel="noopener" class="mp-btn-sm">Vägbeskrivning ↗</a>
              </div>
            </div>

            <div class="flex flex-wrap gap-2 pt-4 border-t border-[#f0f0eb]">
              <button type="button" class="mp-btn-sm" @click="router.push({ path: '/forsaljning', query: { tab: 'trial', shop: profile.shop.name } })">Testorder →</button>
              <button type="button" class="mp-btn-sm" @click="router.push({ path: '/forsaljning', query: { tab: 'sales', shop: profile.shop.name } })">Försäljningsorder →</button>
              <button type="button" class="mp-btn-sm" @click="router.push({ path: '/forsaljning', query: { tab: 'settlement', shop: profile.shop.name } })">Testavstämning →</button>
              <button type="button" class="mp-btn-sm" @click="router.push({ path: '/forsaljning', query: { tab: 'exchange', shop: profile.shop.name } })">Byte →</button>
            </div>
          </div>

          <!-- Company Billing Section -->
          <div v-if="profile.company" class="mp-card p-6 space-y-4">
            <div class="flex flex-wrap items-center justify-between gap-2 pb-3 border-b border-[#f0f0eb]">
              <div>
                <div class="text-[11px] font-semibold uppercase tracking-[0.13em] text-[#8b8e83]">Faktureringsuppgifter</div>
                <h3 class="text-[15.5px] font-semibold text-[#111827]">Företag</h3>
              </div>
              <StatusPill tone="sage">
                {{ profile.company.currency }} · {{ profile.company.country === "Denmark" ? "Dansk prislista" : "Svensk prislista" }}
              </StatusPill>
            </div>
            <div class="grid grid-cols-1 sm:grid-cols-2 gap-4">
              <div>
                <label class="mp-label">Företagsnamn</label>
                <input :value="profile.company.company_name" :disabled="!hasPerm('can_edit_customers')" class="mp-input" @change="saveCompanyField('company_name', $event.target.value)" />
              </div>
              <div>
                <label class="mp-label">Organisationsnummer / CVR</label>
                <input :value="profile.company.org_no" :disabled="!hasPerm('can_edit_customers')" class="mp-input" @change="saveCompanyField('org_no', $event.target.value)" />
              </div>
              <div>
                <label class="mp-label">E-post för dokument och fakturor</label>
                <input :value="profile.company.billing_email" :disabled="!hasPerm('can_edit_customers')" class="mp-input" @change="saveCompanyField('billing_email', $event.target.value)" />
              </div>
              <div>
                <label class="mp-label">Kontaktperson (företag)</label>
                <input :value="profile.company.billing_contact" :disabled="!hasPerm('can_edit_customers')" class="mp-input" @change="saveCompanyField('billing_contact', $event.target.value)" />
              </div>
            </div>
          </div>

          <!-- Shop & 5 Sub-Tabs Card -->
          <div class="mp-card p-6 space-y-5">
            <div class="flex flex-wrap items-center justify-between gap-2 pb-3 border-b border-[#f0f0eb]">
              <div>
                <div class="text-[11px] font-semibold uppercase tracking-[0.13em] text-[#8b8e83]">Butiker under företaget</div>
                <h3 class="text-[15.5px] font-semibold text-[#111827]">Butik &amp; kontakt</h3>
              </div>
              <button
                v-if="profile.company && hasPerm('can_edit_customers')"
                type="button"
                class="mp-btn-sm"
                @click="showAddShopModal = true"
              >
                + Lägg till butik
              </button>
            </div>

            <div v-if="(profile.sibling_shops || []).length > 1" class="flex flex-wrap gap-2">
              <button
                v-for="sib in profile.sibling_shops"
                :key="sib.name"
                type="button"
                @click="selectShop(sib.name)"
                :class="['mp-tab-pill text-xs py-1.5 px-3', sib.name === profile.shop.name ? 'mp-tab-pill-active' : 'bg-[#f5f5f2] text-[#5c6055]']"
              >
                {{ sib.custom_store_name || sib.customer_name }}
              </button>
            </div>

            <div class="grid grid-cols-1 sm:grid-cols-2 gap-4">
              <div>
                <label class="mp-label">Butikens namn enligt skylten</label>
                <input :value="profile.shop.custom_store_name" :disabled="!hasPerm('can_edit_customers')" class="mp-input" @change="saveShopField('custom_store_name', $event.target.value)" />
              </div>
              <div>
                <label class="mp-label">Ort</label>
                <input :value="profile.shop.custom_city" :disabled="!hasPerm('can_edit_customers')" class="mp-input" @change="saveShopField('custom_city', $event.target.value)" />
              </div>
              <div>
                <label class="mp-label">Kundstatus · väljs manuellt</label>
                <select :value="profile.shop.custom_crm_status || 'Ingen status'" :disabled="!hasPerm('can_edit_customers')" class="mp-input" @change="saveShopField('custom_crm_status', $event.target.value)">
                  <option value="Ingen status">Ingen status</option>
                  <option value="Test">Test</option>
                  <option value="Återförsäljare">Återförsäljare</option>
                </select>
              </div>
              <div>
                <label class="mp-label">Nästa uppföljning</label>
                <input type="date" :value="profile.shop.custom_next_followup_date || ''" :disabled="!hasPerm('can_edit_customers')" class="mp-input" @change="saveShopField('custom_next_followup_date', $event.target.value)" />
              </div>
            </div>

            <label class="inline-flex items-center gap-2.5 text-[13px] font-medium text-[#111827] cursor-pointer">
              <input
                type="checkbox"
                class="w-4 h-4 rounded accent-[#111827]"
                :checked="Boolean(Number(profile.shop.custom_use_company_contact || 0))"
                :disabled="!hasPerm('can_edit_customers')"
                @change="saveShopField('custom_use_company_contact', $event.target.checked ? 1 : 0)"
              />
              <span>Använd företagets kontaktuppgifter (länkar kontaktperson, telefon och e-post)</span>
            </label>

            <div class="grid grid-cols-1 sm:grid-cols-2 gap-4">
              <div>
                <label class="mp-label">Butikens e-post</label>
                <input :value="profile.effective_contact?.email" :disabled="!hasPerm('can_edit_customers') || profile.effective_contact?.inherited_from_company" class="mp-input" @change="saveShopField('email_id', $event.target.value)" />
              </div>
              <div>
                <label class="mp-label">Butikens telefon</label>
                <input :value="profile.effective_contact?.phone" :disabled="!hasPerm('can_edit_customers') || profile.effective_contact?.inherited_from_company" class="mp-input" @change="saveShopField('mobile_no', $event.target.value)" />
              </div>
            </div>

            <!-- 5 Customer Sub-Tabs (Lime Underline Style) -->
            <div class="pt-3">
              <div class="flex flex-wrap gap-6 border-b border-[#e8e8e2] mb-5 text-[13.5px]">
                <button
                  v-for="tab in [
                    { id: 'overview', label: 'Översikt' },
                    { id: 'stands', label: 'Produkter & ställ' },
                    { id: 'orders', label: 'Order & dokument' },
                    { id: 'invoices', label: 'Fakturor' },
                    { id: 'history', label: 'Säljhistorik' },
                  ]"
                  :key="tab.id"
                  type="button"
                  @click="activeSubTab = tab.id"
                  :class="[
                    'pb-3 border-b-2 -mb-[1px] transition-colors',
                    activeSubTab === tab.id ? 'border-[#b8cf30] text-[#111827] font-semibold' : 'border-transparent text-[#7c7f74] hover:text-[#111827]',
                  ]"
                >
                  {{ tab.label }}
                </button>
              </div>

              <!-- Tab 1: Översikt -->
              <div v-if="activeSubTab === 'overview'" class="space-y-5">
                <div>
                  <label class="mp-label">Nästa åtgärd</label>
                  <input :value="profile.shop.custom_next_action_note || ''" placeholder="Vad ska göras?" :disabled="!hasPerm('can_edit_customers')" class="mp-input" @change="saveShopField('custom_next_action_note', $event.target.value)" />
                </div>
                <div class="space-y-3">
                  <div class="flex items-center justify-between">
                    <span class="text-[11.5px] font-semibold uppercase tracking-[0.12em] text-[#8b8e83]">Besöksinformation</span>
                    <StatusPill tone="neutral">Internt</StatusPill>
                  </div>
                  <div class="grid grid-cols-1 sm:grid-cols-2 gap-3.5">
                    <input :value="profile.shop.custom_opening_hours || ''" placeholder="Öppettider" :disabled="!hasPerm('can_edit_customers')" class="mp-input" @change="saveShopField('custom_opening_hours', $event.target.value)" />
                    <input :value="profile.shop.custom_best_visit_time || ''" placeholder="Bästa tid för besök" :disabled="!hasPerm('can_edit_customers')" class="mp-input" @change="saveShopField('custom_best_visit_time', $event.target.value)" />
                    <input :value="profile.shop.custom_contact_availability || ''" placeholder="Kontaktpersonens tillgänglighet" :disabled="!hasPerm('can_edit_customers')" class="mp-input" @change="saveShopField('custom_contact_availability', $event.target.value)" />
                    <input :value="profile.shop.custom_parking_entrance || ''" placeholder="Parkering & entré" :disabled="!hasPerm('can_edit_customers')" class="mp-input" @change="saveShopField('custom_parking_entrance', $event.target.value)" />
                  </div>
                </div>
              </div>

              <!-- Tab 2: Produkter & ställ -->
              <div v-else-if="activeSubTab === 'stands'" class="space-y-4 text-[13px]">
                <div class="flex flex-wrap items-center justify-between gap-2">
                  <span class="font-semibold text-[#111827]">Fysiska ställ i butiken ({{ customerStands.length }})</span>
                  <span class="text-[#7c7f74]">Senaste fysiska räkning: <strong>{{ profile.shop.custom_last_physical_count_date || "Ej utförd" }}</strong></span>
                </div>
                <div v-if="!customerStands.length" class="text-[#7c7f74] py-2">Inga registrerade v2-ställ ännu.</div>
                <div v-else class="space-y-2.5">
                  <div v-for="st in customerStands" :key="st.name" class="p-4 rounded-xl border border-[#ecece6] flex flex-wrap items-center justify-between gap-2">
                    <div>
                      <div class="font-semibold text-[#111827]">{{ st.stand_label }} · {{ st.container_template }}</div>
                      <div class="text-[12px] text-[#7c7f74]">Order: {{ st.source_order }} <span v-if="st.trial_end_date">· Test slut {{ st.trial_end_date }}</span></div>
                    </div>
                    <StatusPill :tone="st.custody_status === 'On Trial' ? 'amber' : 'sage'">{{ st.custody_status }}</StatusPill>
                  </div>
                </div>

                <div class="p-4 rounded-xl bg-[#fafaf8] border border-[#ecece6] space-y-3">
                  <div class="font-semibold text-[#111827]">Registrera separat fysisk butiksräkning</div>
                  <div class="grid grid-cols-1 sm:grid-cols-12 gap-2.5">
                    <select v-model="countForm.item_code" class="sm:col-span-5 mp-input h-10 text-[13px]">
                      <option value="">Välj produkt…</option>
                      <option v-for="p in allProducts" :key="p.item_code" :value="p.item_code">{{ p.item_code }} — {{ p.item_name }}</option>
                    </select>
                    <input v-model.number="countForm.qty" type="number" min="0" class="sm:col-span-2 mp-input h-10 text-[13px]" />
                    <input v-model="countForm.notes" placeholder="Notering…" class="sm:col-span-3 mp-input h-10 text-[13px]" />
                    <button type="button" class="sm:col-span-2 mp-btn-primary h-10 py-0 text-xs" @click="submitPhysicalCount">Spara</button>
                  </div>
                </div>
              </div>

              <!-- Tab 3: Order & dokument -->
              <div v-else-if="activeSubTab === 'orders'" class="space-y-2.5 text-[13px]">
                <div v-if="!customerDocs.length" class="text-[#7c7f74] py-2">Inga bekräftade dokument ännu.</div>
                <div v-for="doc in customerDocs" :key="doc.name" class="p-4 rounded-xl border border-[#ecece6] flex flex-wrap items-center justify-between gap-2">
                  <div>
                    <div class="font-semibold text-[#111827]">{{ doc.source_name }} · Rev {{ doc.revision_number }}</div>
                    <div class="text-[12px] text-[#7c7f74]">{{ doc.form_type }} · {{ doc.confirmed_at }} · Signerad av {{ doc.signer_name }}</div>
                  </div>
                  <div class="flex items-center gap-2">
                    <StatusPill tone="neutral">{{ doc.currency }}</StatusPill>
                    <button
                      v-if="doc.form_type === 'Sales Order' || doc.form_type === 'Trial Order'"
                      type="button"
                      class="mp-btn-sm"
                      @click="router.push({ path: '/forsaljning', query: { tab: 'sales', reorder: doc.source_name } })"
                    >
                      Beställ igen
                    </button>
                  </div>
                </div>
              </div>

              <!-- Tab 4: Fakturor -->
              <div v-else-if="activeSubTab === 'invoices'" class="space-y-4 text-[13px]">
                <div class="flex flex-wrap items-center justify-between gap-2">
                  <div class="inline-flex p-1 rounded-xl bg-[#f3f3ee]">
                    <button type="button" @click="toggleBillingScope('shop')" :class="['px-3 py-1.5 rounded-lg text-xs font-medium', billingScope === 'shop' ? 'bg-white text-[#111827] shadow-sm' : 'text-[#6b6e65]']">Denna butik</button>
                    <button v-if="profile.company" type="button" @click="toggleBillingScope('company')" :class="['px-3 py-1.5 rounded-lg text-xs font-medium', billingScope === 'company' ? 'bg-white text-[#111827] shadow-sm' : 'text-[#6b6e65]']">Hela företaget</button>
                  </div>
                  <span class="text-[12px] text-[#8b8e83]">Manuell Fortnox-uppföljning (blockerar ej sälj)</span>
                </div>
                <div v-if="!customerBills.length" class="text-[#7c7f74] py-2">Inga interna fakturaunderlag ännu.</div>
                <div v-for="b in customerBills" :key="b.name" class="p-4 rounded-xl border border-[#ecece6] space-y-3">
                  <div class="flex flex-wrap items-center justify-between gap-2">
                    <div>
                      <div class="font-semibold text-[#111827] tabular-nums">{{ b.source_name }} · {{ b.net_total }} {{ b.currency }}</div>
                      <div class="text-[12px] text-[#7c7f74]">Fakturadatum {{ b.invoice_date }} · Förfall {{ b.due_date }} ({{ b.payment_terms_days }} dgr netto)</div>
                    </div>
                    <StatusPill :tone="b.payment_status === 'Paid' ? 'sage' : b.payment_status === 'Partially Paid' ? 'amber' : 'neutral'">{{ b.payment_status }}</StatusPill>
                  </div>
                  <div v-if="hasPerm('can_record_invoices_payments')" class="grid grid-cols-1 sm:grid-cols-3 gap-2.5">
                    <input :value="b.fortnox_invoice_ref || ''" placeholder="Fortnox fakturanr" class="mp-input h-10 text-[13px]" @change="saveBillingUpdate(b, { fortnox_invoice_ref: $event.target.value })" />
                    <select :value="b.payment_status" class="mp-input h-10 text-[13px]" @change="saveBillingUpdate(b, { payment_status: $event.target.value })">
                      <option value="Unpaid">Obetald</option>
                      <option value="Partially Paid">Delbetald</option>
                      <option value="Paid">Betald</option>
                    </select>
                    <input type="number" :value="b.paid_amount || 0" placeholder="Betalt belopp" class="mp-input h-10 text-[13px]" @change="saveBillingUpdate(b, { paid_amount: Number($event.target.value) })" />
                  </div>
                </div>
              </div>

              <!-- Tab 5: Säljhistorik -->
              <div v-else class="space-y-4">
                <div class="grid grid-cols-1 sm:grid-cols-2 gap-4">
                  <div class="p-4 rounded-xl bg-[#fafaf8] border border-[#ecece6]">
                    <div class="text-[12px] text-[#7c7f74]">Bekräftad försäljning (SEK)</div>
                    <div class="text-[24px] font-bold text-[#111827] mt-1 tabular-nums">{{ salesHistoryTotals.SEK }} SEK</div>
                  </div>
                  <div class="p-4 rounded-xl bg-[#fafaf8] border border-[#ecece6]">
                    <div class="text-[12px] text-[#7c7f74]">Bekräftad försäljning (DKK)</div>
                    <div class="text-[24px] font-bold text-[#111827] mt-1 tabular-nums">{{ salesHistoryTotals.DKK }} DKK</div>
                  </div>
                </div>
                <div class="text-[12px] text-[#8b8e83]">Räknar endast bekräftade försäljningsorder och debiterbara testavstämningar (senaste revision).</div>
              </div>
            </div>
          </div>
        </template>
      </div>
    </div>

    <div class="mp-footer-strip">
      <span>MiniPerfumes.se · Kunder</span>
      <span>Redigeringar sparas direkt · Påverkar aldrig tidigare bekräftade dokument</span>
    </div>

    <!-- Modal: New Company + First Shop -->
    <div v-if="showNewModal" class="fixed inset-0 bg-black/40 z-50 flex items-center justify-center p-4">
      <div class="bg-white rounded-2xl max-w-xl w-full p-6 space-y-5 max-h-[90vh] overflow-y-auto">
        <div class="flex items-center justify-between border-b border-[#efefe9] pb-3">
          <h2 class="text-lg font-bold">Ny kund — företag &amp; första butik</h2>
          <button type="button" class="mp-btn-sm" @click="showNewModal = false">Stäng</button>
        </div>

        <div class="grid grid-cols-1 sm:grid-cols-2 gap-4">
          <div>
            <label class="mp-label">Land *</label>
            <select v-model="newForm.country" class="mp-input" @change="runDuplicateCheck">
              <option value="Sweden">Sverige (SEK)</option>
              <option value="Denmark">Danmark (DKK)</option>
            </select>
          </div>
          <div>
            <label class="mp-label">Org.nr / CVR</label>
            <input v-model="newForm.org_no" class="mp-input" @blur="runDuplicateCheck" />
          </div>
        </div>

        <div v-if="dupResult?.duplicate_found" class="bg-[#fef3d6] border border-[#f5d58c] rounded-xl p-4 space-y-2 text-[12.5px]">
          <div class="font-semibold text-[#7a4f06]">
            Företaget finns redan: {{ dupResult.company.company_name }} ({{ dupResult.company.org_no }})
          </div>
          <div class="text-[#7a4f06]">
            Befintliga butiker:
            <span v-for="s in dupResult.shops" :key="s.name" class="inline-block mr-2 underline cursor-pointer" @click="showNewModal = false; selectShop(s.name)">
              {{ s.custom_store_name || s.customer_name }}
            </span>
          </div>
          <button type="button" class="mp-btn-primary py-1.5 text-xs" @click="addShopUnderDuplicateCompany(dupResult.company.name)">
            Lägg till ny butik under {{ dupResult.company.company_name }}
          </button>
        </div>

        <div class="grid grid-cols-1 sm:grid-cols-2 gap-4">
          <div>
            <label class="mp-label">Företagsnamn *</label>
            <input v-model="newForm.company_name" class="mp-input" />
          </div>
          <div>
            <label class="mp-label">Faktura e-post</label>
            <input v-model="newForm.billing_email" class="mp-input" />
          </div>
          <div>
            <label class="mp-label">Första butikens namn *</label>
            <input v-model="newForm.shop_name" class="mp-input" />
          </div>
          <div>
            <label class="mp-label">Ort</label>
            <input v-model="newForm.custom_city" class="mp-input" />
          </div>
        </div>

        <div class="flex justify-end gap-2 pt-2">
          <button type="button" class="mp-btn-secondary" @click="showNewModal = false">Avbryt</button>
          <button type="button" :disabled="creating || dupResult?.duplicate_found" class="mp-btn-primary" @click="submitNewCompanyAndShop">
            {{ creating ? "Skapar…" : "Skapa kund" }}
          </button>
        </div>
      </div>
    </div>

    <!-- Modal: Add Shop -->
    <div v-if="showAddShopModal" class="fixed inset-0 bg-black/40 z-50 flex items-center justify-center p-4">
      <div class="bg-white rounded-2xl max-w-md w-full p-6 space-y-4">
        <h2 class="text-lg font-bold">Lägg till butik under {{ profile?.company?.company_name }}</h2>
        <div class="space-y-3">
          <input v-model="addShopForm.shop_name" placeholder="Butikens namn *" class="mp-input" />
          <input v-model="addShopForm.custom_city" placeholder="Ort" class="mp-input" />
          <input v-model="addShopForm.email_id" placeholder="Butikens e-post" class="mp-input" />
          <input v-model="addShopForm.mobile_no" placeholder="Butikens telefon" class="mp-input" />
        </div>
        <div class="flex justify-end gap-2 pt-2">
          <button type="button" class="mp-btn-secondary" @click="showAddShopModal = false">Avbryt</button>
          <button type="button" :disabled="creating" class="mp-btn-primary" @click="addShopUnderDuplicateCompany(profile.company.name)">Spara butik</button>
        </div>
      </div>
    </div>
  </div>
</template>
