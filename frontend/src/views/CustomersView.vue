<script setup>
import { computed, onMounted, reactive, ref, watch } from "vue";
import { useRoute, useRouter } from "vue-router";
import { Badge, Button } from "frappe-ui";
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

// Live Customer Sub-Tab state (Phase 3 & 5)
const customerStands = ref([]);
const customerDocs = ref([]);
const customerBills = ref([]);
const billingScope = ref("shop");
const countForm = reactive({ item_code: "", qty: 12, notes: "" });
const allProducts = ref([]);

// New Company + First Shop modal (View 09)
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

// Add Shop to existing Company modal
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
      // ignore malformed snapshot json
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
  <div class="space-y-4">
    <div class="flex flex-wrap items-end justify-between gap-3">
      <div>
        <div class="text-xs font-semibold uppercase tracking-wider text-[#6b6e65]">Ditt kundregister</div>
        <h1 class="text-2xl font-bold tracking-tight">Kunder.</h1>
      </div>
      <button
        v-if="hasPerm('can_edit_customers')"
        type="button"
        class="px-4 py-2 rounded-lg bg-[#1c1e1a] text-white text-sm font-medium hover:bg-[#31342d]"
        @click="showNewModal = true"
      >
        + Ny kund
      </button>
    </div>

    <div class="grid grid-cols-1 lg:grid-cols-12 gap-4 items-start">
      <!-- Left Shop Directory -->
      <div class="lg:col-span-4 bg-white border border-[#e5e6df] rounded-xl p-4 space-y-3">
        <input
          v-model="search"
          type="search"
          placeholder="Namn, org.nr, ort…"
          class="w-full rounded-lg border border-[#e5e6df] px-3 py-1.5 text-sm"
          @input="loadCustomers"
        />
        <div class="grid grid-cols-2 gap-2">
          <select v-model="countryFilter" class="rounded-lg border border-[#e5e6df] px-2 py-1.5 text-xs" @change="loadCustomers">
            <option value="">Alla länder</option>
            <option value="Sweden">Sverige</option>
            <option value="Denmark">Danmark</option>
          </select>
          <select v-model="statusFilter" class="rounded-lg border border-[#e5e6df] px-2 py-1.5 text-xs" @change="loadCustomers">
            <option value="">Alla statusar</option>
            <option value="Test">Test</option>
            <option value="Återförsäljare">Återförsäljare</option>
            <option value="Ingen status">Ingen status</option>
          </select>
        </div>
        <div class="text-[11px] text-[#6b6e65]">
          {{ customers.length }} butiker · alla säljare kan se kunderna
        </div>

        <div class="max-h-[65vh] overflow-y-auto divide-y divide-[#efefe9] -mx-4 px-4">
          <div v-if="loadingList" class="py-6 text-xs text-[#6b6e65]">Laddar butiker…</div>
          <button
            v-for="c in customers"
            :key="c.name"
            type="button"
            @click="selectShop(c.name)"
            :class="[
              'w-full text-left py-2.5 px-2.5 rounded-lg transition-colors my-0.5',
              selectedShopName === c.name ? 'bg-[#f3f6df]' : 'hover:bg-[#f8f8f5]',
            ]"
          >
            <div class="flex items-center justify-between gap-2">
              <span class="text-[10px] font-semibold px-1.5 py-0.5 rounded bg-[#efefe9]">
                {{ c.territory === "Denmark" ? "DK" : "SE" }}
              </span>
              <span class="text-[11px] text-[#6b6e65]">{{ c.custom_crm_status || "Ingen status" }}</span>
            </div>
            <div class="font-medium text-sm mt-1 truncate">{{ c.custom_store_name || c.customer_name }}</div>
            <div class="text-xs text-[#6b6e65] truncate">
              {{ c.custom_city || c.territory }} · {{ c.custom_organization_number || "Saknar org.nr" }}
            </div>
          </button>
        </div>
      </div>

      <!-- Right Shop & Company Profile -->
      <div class="lg:col-span-8 space-y-4">
        <div v-if="saveNotice" class="bg-[#f3f6df] border border-[#dce4a8] text-[#1c1e1a] text-xs px-3 py-2 rounded-lg">
          {{ saveNotice }}
        </div>
        <div v-if="saveError" class="bg-red-50 border border-red-200 text-red-700 text-xs px-3 py-2 rounded-lg whitespace-pre-line">
          {{ saveError }}
        </div>

        <div v-if="loadingProfile" class="bg-white border border-[#e5e6df] rounded-xl p-6 text-sm text-[#6b6e65]">
          Laddar kundkort…
        </div>

        <template v-else-if="profile?.shop">
          <!-- Shop Header Card -->
          <div class="bg-white border border-[#e5e6df] rounded-xl p-5 space-y-4">
            <div class="flex flex-wrap items-start justify-between gap-3">
              <div>
                <div class="text-[11px] uppercase tracking-wider text-[#6b6e65]">Kundkort</div>
                <h2 class="text-xl font-bold">{{ profile.shop.custom_store_name || profile.shop.customer_name }}</h2>
                <div class="text-xs text-[#6b6e65]">
                  {{ profile.company?.company_name || "Ej kopplat företag (kör backfill)" }}
                  <span v-if="profile.company?.org_no"> · {{ profile.company.org_no }}</span>
                </div>
              </div>
              <div class="flex flex-wrap gap-2">
                <a
                  v-if="profile.effective_contact?.phone"
                  :href="'tel:' + profile.effective_contact.phone"
                  class="px-3 py-1.5 rounded-lg border border-[#e5e6df] text-xs font-medium hover:bg-[#f5f5f2]"
                >
                  Ring
                </a>
                <a
                  v-if="profile.effective_contact?.phone"
                  :href="whatsappUrl"
                  target="_blank"
                  rel="noopener"
                  class="px-3 py-1.5 rounded-lg border border-[#e5e6df] text-xs font-medium hover:bg-[#f5f5f2]"
                >
                  WhatsApp
                </a>
                <a
                  :href="mapsUrl"
                  target="_blank"
                  rel="noopener"
                  class="px-3 py-1.5 rounded-lg border border-[#e5e6df] text-xs font-medium hover:bg-[#f5f5f2]"
                >
                  Vägbeskrivning
                </a>
              </div>
            </div>

            <!-- Open Form Shortcuts -->
            <div class="flex flex-wrap gap-2 pt-2 border-t border-[#efefe9]">
              <Button size="sm" variant="subtle" @click="router.push({ path: '/forsaljning', query: { tab: 'trial', shop: profile.shop.name } })">Testorder →</Button>
              <Button size="sm" variant="subtle" @click="router.push({ path: '/forsaljning', query: { tab: 'sales', shop: profile.shop.name } })">Försäljningsorder →</Button>
              <Button size="sm" variant="subtle" @click="router.push({ path: '/forsaljning', query: { tab: 'settlement', shop: profile.shop.name } })">Testavstämning →</Button>
              <Button size="sm" variant="subtle" @click="router.push({ path: '/forsaljning', query: { tab: 'exchange', shop: profile.shop.name } })">Byte →</Button>
            </div>
          </div>

          <!-- Company Billing Section -->
          <div v-if="profile.company" class="bg-white border border-[#e5e6df] rounded-xl p-5 space-y-3">
            <div class="flex items-center justify-between">
              <div>
                <div class="text-[11px] uppercase tracking-wider text-[#6b6e65]">Faktureringsuppgifter</div>
                <h3 class="font-semibold">Företag</h3>
              </div>
              <Badge theme="gray" variant="subtle">
                {{ profile.company.currency }} · {{ profile.company.country === "Denmark" ? "Dansk prislista" : "Svensk prislista" }}
              </Badge>
            </div>
            <div class="grid grid-cols-1 sm:grid-cols-2 gap-3 text-sm">
              <label class="block">
                <span class="text-xs text-[#6b6e65]">Företagsnamn</span>
                <input
                  :value="profile.company.company_name"
                  :disabled="!hasPerm('can_edit_customers')"
                  class="mt-1 w-full rounded-lg border border-[#e5e6df] px-3 py-1.5 text-sm"
                  @change="saveCompanyField('company_name', $event.target.value)"
                />
              </label>
              <label class="block">
                <span class="text-xs text-[#6b6e65]">Organisationsnummer / CVR</span>
                <input
                  :value="profile.company.org_no"
                  :disabled="!hasPerm('can_edit_customers')"
                  class="mt-1 w-full rounded-lg border border-[#e5e6df] px-3 py-1.5 text-sm"
                  @change="saveCompanyField('org_no', $event.target.value)"
                />
              </label>
              <label class="block">
                <span class="text-xs text-[#6b6e65]">E-post för dokument och fakturor</span>
                <input
                  :value="profile.company.billing_email"
                  :disabled="!hasPerm('can_edit_customers')"
                  class="mt-1 w-full rounded-lg border border-[#e5e6df] px-3 py-1.5 text-sm"
                  @change="saveCompanyField('billing_email', $event.target.value)"
                />
              </label>
              <label class="block">
                <span class="text-xs text-[#6b6e65]">Kontaktperson (företag)</span>
                <input
                  :value="profile.company.billing_contact"
                  :disabled="!hasPerm('can_edit_customers')"
                  class="mt-1 w-full rounded-lg border border-[#e5e6df] px-3 py-1.5 text-sm"
                  @change="saveCompanyField('billing_contact', $event.target.value)"
                />
              </label>
            </div>
          </div>

          <!-- Shop & Contact Section -->
          <div class="bg-white border border-[#e5e6df] rounded-xl p-5 space-y-4">
            <div class="flex flex-wrap items-center justify-between gap-2">
              <div>
                <div class="text-[11px] uppercase tracking-wider text-[#6b6e65]">Butiker under företaget</div>
                <h3 class="font-semibold">Butik &amp; kontakt</h3>
              </div>
              <Button
                v-if="profile.company && hasPerm('can_edit_customers')"
                size="sm"
                variant="subtle"
                @click="showAddShopModal = true"
              >
                + Lägg till butik
              </Button>
            </div>

            <!-- Sibling Shops -->
            <div v-if="(profile.sibling_shops || []).length > 1" class="flex flex-wrap gap-1.5">
              <button
                v-for="sib in profile.sibling_shops"
                :key="sib.name"
                type="button"
                @click="selectShop(sib.name)"
                :class="[
                  'px-3 py-1 rounded-lg text-xs border transition-colors',
                  sib.name === profile.shop.name
                    ? 'bg-[#1c1e1a] text-white border-[#1c1e1a]'
                    : 'bg-white text-[#1c1e1a] border-[#e5e6df] hover:bg-[#f5f5f2]',
                ]"
              >
                {{ sib.custom_store_name || sib.customer_name }}
              </button>
            </div>

            <div class="grid grid-cols-1 sm:grid-cols-2 gap-3 text-sm">
              <label class="block">
                <span class="text-xs text-[#6b6e65]">Butikens namn enligt skylten</span>
                <input
                  :value="profile.shop.custom_store_name"
                  :disabled="!hasPerm('can_edit_customers')"
                  class="mt-1 w-full rounded-lg border border-[#e5e6df] px-3 py-1.5 text-sm"
                  @change="saveShopField('custom_store_name', $event.target.value)"
                />
              </label>
              <label class="block">
                <span class="text-xs text-[#6b6e65]">Ort</span>
                <input
                  :value="profile.shop.custom_city"
                  :disabled="!hasPerm('can_edit_customers')"
                  class="mt-1 w-full rounded-lg border border-[#e5e6df] px-3 py-1.5 text-sm"
                  @change="saveShopField('custom_city', $event.target.value)"
                />
              </label>
              <label class="block">
                <span class="text-xs text-[#6b6e65]">Kundstatus · väljs manuellt</span>
                <select
                  :value="profile.shop.custom_crm_status || 'Ingen status'"
                  :disabled="!hasPerm('can_edit_customers')"
                  class="mt-1 w-full rounded-lg border border-[#e5e6df] px-3 py-1.5 text-sm"
                  @change="saveShopField('custom_crm_status', $event.target.value)"
                >
                  <option value="Ingen status">Ingen status</option>
                  <option value="Test">Test</option>
                  <option value="Återförsäljare">Återförsäljare</option>
                </select>
              </label>
              <label class="block">
                <span class="text-xs text-[#6b6e65]">Nästa uppföljning</span>
                <input
                  type="date"
                  :value="profile.shop.custom_next_followup_date || ''"
                  :disabled="!hasPerm('can_edit_customers')"
                  class="mt-1 w-full rounded-lg border border-[#e5e6df] px-3 py-1.5 text-sm"
                  @change="saveShopField('custom_next_followup_date', $event.target.value)"
                />
              </label>
            </div>

            <label class="inline-flex items-center gap-2 text-xs font-medium cursor-pointer">
              <input
                type="checkbox"
                :checked="Boolean(Number(profile.shop.custom_use_company_contact || 0))"
                :disabled="!hasPerm('can_edit_customers')"
                @change="saveShopField('custom_use_company_contact', $event.target.checked ? 1 : 0)"
              />
              <span>Använd företagets kontaktuppgifter (länkar kontaktperson, telefon och e-post)</span>
            </label>

            <div class="grid grid-cols-1 sm:grid-cols-2 gap-3 text-sm">
              <label class="block">
                <span class="text-xs text-[#6b6e65]">Butikens e-post</span>
                <input
                  :value="profile.effective_contact?.email"
                  :disabled="!hasPerm('can_edit_customers') || profile.effective_contact?.inherited_from_company"
                  class="mt-1 w-full rounded-lg border border-[#e5e6df] px-3 py-1.5 text-sm disabled:bg-[#f5f5f2]"
                  @change="saveShopField('email_id', $event.target.value)"
                />
              </label>
              <label class="block">
                <span class="text-xs text-[#6b6e65]">Butikens telefon</span>
                <input
                  :value="profile.effective_contact?.phone"
                  :disabled="!hasPerm('can_edit_customers') || profile.effective_contact?.inherited_from_company"
                  class="mt-1 w-full rounded-lg border border-[#e5e6df] px-3 py-1.5 text-sm disabled:bg-[#f5f5f2]"
                  @change="saveShopField('mobile_no', $event.target.value)"
                />
              </label>
            </div>

            <!-- 5 Customer Sub-Tabs (DESIGNFÖRSLAG 10) -->
            <div class="border-t border-[#efefe9] pt-4">
              <div class="flex flex-wrap gap-2 border-b border-[#efefe9] pb-2 mb-4 text-xs font-medium">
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
                    'px-2.5 py-1 rounded-md',
                    activeSubTab === tab.id ? 'bg-[#f3f6df] text-[#1c1e1a] font-semibold' : 'text-[#6b6e65] hover:text-[#1c1e1a]',
                  ]"
                >
                  {{ tab.label }}
                </button>
              </div>

              <!-- Overview Tab: Next Action + 4 Internal Besöksinformation fields -->
              <div v-if="activeSubTab === 'overview'" class="space-y-4">
                <div>
                  <div class="text-xs font-semibold uppercase tracking-wider text-[#6b6e65] mb-2">Nästa åtgärd</div>
                  <input
                    :value="profile.shop.custom_next_action_note || ''"
                    placeholder="Vad ska göras?"
                    :disabled="!hasPerm('can_edit_customers')"
                    class="w-full rounded-lg border border-[#e5e6df] px-3 py-1.5 text-sm"
                    @change="saveShopField('custom_next_action_note', $event.target.value)"
                  />
                </div>
                <div>
                  <div class="flex items-center justify-between mb-2">
                    <span class="text-xs font-semibold uppercase tracking-wider text-[#6b6e65]">Besöksinformation</span>
                    <Badge theme="gray" variant="subtle">Internt</Badge>
                  </div>
                  <div class="grid grid-cols-1 sm:grid-cols-2 gap-3 text-sm">
                    <input
                      :value="profile.shop.custom_opening_hours || ''"
                      placeholder="Öppettider"
                      :disabled="!hasPerm('can_edit_customers')"
                      class="rounded-lg border border-[#e5e6df] px-3 py-1.5 text-sm"
                      @change="saveShopField('custom_opening_hours', $event.target.value)"
                    />
                    <input
                      :value="profile.shop.custom_best_visit_time || ''"
                      placeholder="Bästa tid för besök"
                      :disabled="!hasPerm('can_edit_customers')"
                      class="rounded-lg border border-[#e5e6df] px-3 py-1.5 text-sm"
                      @change="saveShopField('custom_best_visit_time', $event.target.value)"
                    />
                    <input
                      :value="profile.shop.custom_contact_availability || ''"
                      placeholder="Kontaktpersonens tillgänglighet"
                      :disabled="!hasPerm('can_edit_customers')"
                      class="rounded-lg border border-[#e5e6df] px-3 py-1.5 text-sm"
                      @change="saveShopField('custom_contact_availability', $event.target.value)"
                    />
                    <input
                      :value="profile.shop.custom_parking_entrance || ''"
                      placeholder="Parkering & entré"
                      :disabled="!hasPerm('can_edit_customers')"
                      class="rounded-lg border border-[#e5e6df] px-3 py-1.5 text-sm"
                      @change="saveShopField('custom_parking_entrance', $event.target.value)"
                    />
                  </div>
                </div>
              </div>

              <!-- Tab 2: Produkter & ställ (Independent Stand Custody + Physical Shop Count) -->
              <div v-else-if="activeSubTab === 'stands'" class="space-y-4 text-xs">
                <div class="flex items-center justify-between">
                  <span class="font-semibold text-[#1c1e1a]">Fysiska ställ i butiken ({{ customerStands.length }})</span>
                  <span class="text-[#6b6e65]">Senaste fysiska räkning: {{ profile.shop.custom_last_physical_count_date || "Ej utförd" }}</span>
                </div>
                <div v-if="!customerStands.length" class="text-[#6b6e65] py-2">Inga registrerade v2-ställ ännu.</div>
                <div v-else class="space-y-2">
                  <div v-for="st in customerStands" :key="st.name" class="p-3 rounded-xl border border-[#efefe9] flex flex-wrap items-center justify-between gap-2">
                    <div>
                      <div class="font-semibold text-sm">{{ st.stand_label }} · {{ st.container_template }}</div>
                      <div class="text-[#6b6e65]">Order: {{ st.source_order }} <span v-if="st.trial_end_date">· Test slut {{ st.trial_end_date }}</span></div>
                    </div>
                    <Badge :theme="st.custody_status === 'On Trial' ? 'orange' : 'green'" variant="subtle">{{ st.custody_status }}</Badge>
                  </div>
                </div>

                <div class="p-3 rounded-xl bg-[#f8f8f5] border border-[#ecece6] space-y-2">
                  <div class="font-semibold text-[#1c1e1a]">Registrera separat fysisk butiksräkning</div>
                  <div class="grid grid-cols-1 sm:grid-cols-12 gap-2">
                    <select v-model="countForm.item_code" class="sm:col-span-5 rounded-lg border border-[#e5e6df] bg-white px-2 py-1.5">
                      <option value="">Välj produkt…</option>
                      <option v-for="p in allProducts" :key="p.item_code" :value="p.item_code">{{ p.item_code }} — {{ p.item_name }}</option>
                    </select>
                    <input v-model.number="countForm.qty" type="number" min="0" class="sm:col-span-2 rounded-lg border border-[#e5e6df] bg-white px-2 py-1.5" />
                    <input v-model="countForm.notes" placeholder="Notering…" class="sm:col-span-3 rounded-lg border border-[#e5e6df] bg-white px-2 py-1.5" />
                    <Button class="sm:col-span-2" size="sm" variant="solid" @click="submitPhysicalCount">Spara</Button>
                  </div>
                </div>
              </div>

              <!-- Tab 3: Order & dokument (Immutable Revisions + Beställ igen) -->
              <div v-else-if="activeSubTab === 'orders'" class="space-y-2 text-xs">
                <div v-if="!customerDocs.length" class="text-[#6b6e65] py-2">Inga bekräftade dokument ännu.</div>
                <div v-for="doc in customerDocs" :key="doc.name" class="p-3 rounded-xl border border-[#efefe9] flex flex-wrap items-center justify-between gap-2">
                  <div>
                    <div class="font-semibold text-sm">{{ doc.source_name }} · Rev {{ doc.revision_number }}</div>
                    <div class="text-[#6b6e65]">{{ doc.form_type }} · {{ doc.confirmed_at }} · Signerad av {{ doc.signer_name }}</div>
                  </div>
                  <div class="flex items-center gap-2">
                    <Badge theme="gray" variant="subtle">{{ doc.currency }}</Badge>
                    <Button
                      v-if="doc.form_type === 'Sales Order' || doc.form_type === 'Trial Order'"
                      size="sm"
                      variant="subtle"
                      @click="router.push({ path: '/forsaljning', query: { tab: 'sales', reorder: doc.source_name } })"
                    >
                      Beställ igen
                    </Button>
                  </div>
                </div>
              </div>

              <!-- Tab 4: Fakturor (Shop / Company Scope + Manual Fortnox Ref & Payment Status) -->
              <div v-else-if="activeSubTab === 'invoices'" class="space-y-3 text-xs">
                <div class="flex items-center justify-between">
                  <div class="flex gap-1.5">
                    <button type="button" @click="toggleBillingScope('shop')" :class="['px-2.5 py-1 rounded-lg border', billingScope === 'shop' ? 'bg-[#1c1e1a] text-white border-[#1c1e1a]' : 'border-[#e5e6df]']">Denna butik</button>
                    <button v-if="profile.company" type="button" @click="toggleBillingScope('company')" :class="['px-2.5 py-1 rounded-lg border', billingScope === 'company' ? 'bg-[#1c1e1a] text-white border-[#1c1e1a]' : 'border-[#e5e6df]']">Hela företaget</button>
                  </div>
                  <span class="text-[#6b6e65]">Manuell Fortnox-uppföljning (blockerar ej sälj)</span>
                </div>
                <div v-if="!customerBills.length" class="text-[#6b6e65] py-2">Inga interna fakturaunderlag ännu.</div>
                <div v-for="b in customerBills" :key="b.name" class="p-3 rounded-xl border border-[#efefe9] space-y-2">
                  <div class="flex flex-wrap items-center justify-between gap-2">
                    <div>
                      <div class="font-semibold text-sm">{{ b.source_name }} · {{ b.net_total }} {{ b.currency }}</div>
                      <div class="text-[#6b6e65]">Fakturadatum {{ b.invoice_date }} · Förfall {{ b.due_date }} ({{ b.payment_terms_days }} dgr netto)</div>
                    </div>
                    <Badge :theme="b.payment_status === 'Paid' ? 'green' : b.payment_status === 'Partially Paid' ? 'orange' : 'gray'" variant="subtle">{{ b.payment_status }}</Badge>
                  </div>
                  <div v-if="hasPerm('can_record_invoices_payments')" class="grid grid-cols-1 sm:grid-cols-3 gap-2 pt-1">
                    <input
                      :value="b.fortnox_invoice_ref || ''"
                      placeholder="Fortnox fakturanr"
                      class="rounded-lg border border-[#e5e6df] px-2.5 py-1"
                      @change="saveBillingUpdate(b, { fortnox_invoice_ref: $event.target.value })"
                    />
                    <select
                      :value="b.payment_status"
                      class="rounded-lg border border-[#e5e6df] px-2.5 py-1"
                      @change="saveBillingUpdate(b, { payment_status: $event.target.value })"
                    >
                      <option value="Unpaid">Obetald</option>
                      <option value="Partially Paid">Delbetald</option>
                      <option value="Paid">Betald</option>
                    </select>
                    <input
                      type="number"
                      :value="b.paid_amount || 0"
                      placeholder="Betalt belopp"
                      class="rounded-lg border border-[#e5e6df] px-2.5 py-1"
                      @change="saveBillingUpdate(b, { paid_amount: Number($event.target.value) })"
                    />
                  </div>
                </div>
              </div>

              <!-- Tab 5: Säljhistorik (Strict SEK / DKK Separation) -->
              <div v-else class="space-y-3 text-xs">
                <div class="grid grid-cols-2 gap-3">
                  <div class="p-3 rounded-xl bg-[#f8f8f5] border border-[#ecece6]">
                    <div class="text-[#6b6e65]">Bekräftad försäljning (SEK)</div>
                    <div class="text-xl font-bold mt-1">{{ salesHistoryTotals.SEK }} SEK</div>
                  </div>
                  <div class="p-3 rounded-xl bg-[#f8f8f5] border border-[#ecece6]">
                    <div class="text-[#6b6e65]">Bekräftad försäljning (DKK)</div>
                    <div class="text-xl font-bold mt-1">{{ salesHistoryTotals.DKK }} DKK</div>
                  </div>
                </div>
                <div class="text-[#6b6e65]">Räknar endast bekräftade försäljningsorder och debiterbara testavstämningar (senaste revision).</div>
              </div>
            </div>
          </div>
        </template>
      </div>
    </div>

    <!-- Modal: New Company + First Shop (View 09) -->
    <div v-if="showNewModal" class="fixed inset-0 bg-black/40 z-50 flex items-center justify-center p-4">
      <div class="bg-white rounded-2xl max-w-xl w-full p-6 space-y-4 max-h-[90vh] overflow-y-auto">
        <div class="flex items-center justify-between">
          <h2 class="text-lg font-bold">Ny kund — företag &amp; första butik</h2>
          <button type="button" class="text-sm text-[#6b6e65]" @click="showNewModal = false">Stäng</button>
        </div>

        <div class="grid grid-cols-1 sm:grid-cols-2 gap-3 text-sm">
          <label class="block">
            <span class="text-xs text-[#6b6e65]">Land *</span>
            <select v-model="newForm.country" class="mt-1 w-full rounded-lg border border-[#e5e6df] px-3 py-1.5" @change="runDuplicateCheck">
              <option value="Sweden">Sverige (SEK)</option>
              <option value="Denmark">Danmark (DKK)</option>
            </select>
          </label>
          <label class="block">
            <span class="text-xs text-[#6b6e65]">Org.nr / CVR</span>
            <input v-model="newForm.org_no" class="mt-1 w-full rounded-lg border border-[#e5e6df] px-3 py-1.5" @blur="runDuplicateCheck" />
          </label>
        </div>

        <!-- Duplicate Detection Banner (Rev. 21 p. 25) -->
        <div v-if="dupResult?.duplicate_found" class="bg-amber-50 border border-amber-300 rounded-xl p-4 space-y-2 text-xs">
          <div class="font-semibold text-amber-900">
            Företaget finns redan: {{ dupResult.company.company_name }} ({{ dupResult.company.org_no }})
          </div>
          <div class="text-amber-800">
            Befintliga butiker:
            <span v-for="s in dupResult.shops" :key="s.name" class="inline-block mr-2 underline cursor-pointer" @click="showNewModal = false; selectShop(s.name)">
              {{ s.custom_store_name || s.customer_name }}
            </span>
          </div>
          <div class="pt-1">
            <Button size="sm" variant="solid" @click="addShopUnderDuplicateCompany(dupResult.company.name)">
              Lägg till ny butik under {{ dupResult.company.company_name }}
            </Button>
          </div>
        </div>

        <div class="grid grid-cols-1 sm:grid-cols-2 gap-3 text-sm">
          <label class="block">
            <span class="text-xs text-[#6b6e65]">Företagsnamn *</span>
            <input v-model="newForm.company_name" class="mt-1 w-full rounded-lg border border-[#e5e6df] px-3 py-1.5" />
          </label>
          <label class="block">
            <span class="text-xs text-[#6b6e65]">Faktura e-post</span>
            <input v-model="newForm.billing_email" class="mt-1 w-full rounded-lg border border-[#e5e6df] px-3 py-1.5" />
          </label>
          <label class="block">
            <span class="text-xs text-[#6b6e65]">Första butikens namn *</span>
            <input v-model="newForm.shop_name" class="mt-1 w-full rounded-lg border border-[#e5e6df] px-3 py-1.5" />
          </label>
          <label class="block">
            <span class="text-xs text-[#6b6e65]">Ort</span>
            <input v-model="newForm.custom_city" class="mt-1 w-full rounded-lg border border-[#e5e6df] px-3 py-1.5" />
          </label>
        </div>

        <div class="flex justify-end gap-2 pt-2">
          <Button variant="subtle" @click="showNewModal = false">Avbryt</Button>
          <button
            type="button"
            :disabled="creating || dupResult?.duplicate_found"
            class="px-4 py-2 rounded-lg bg-[#1c1e1a] text-white text-sm font-medium disabled:opacity-40"
            @click="submitNewCompanyAndShop"
          >
            {{ creating ? "Skapar…" : "Skapa kund" }}
          </button>
        </div>
      </div>
    </div>

    <!-- Modal: Add Shop to Existing Company -->
    <div v-if="showAddShopModal" class="fixed inset-0 bg-black/40 z-50 flex items-center justify-center p-4">
      <div class="bg-white rounded-2xl max-w-md w-full p-6 space-y-4">
        <h2 class="text-lg font-bold">Lägg till butik under {{ profile?.company?.company_name }}</h2>
        <div class="space-y-3 text-sm">
          <input v-model="addShopForm.shop_name" placeholder="Butikens namn *" class="w-full rounded-lg border border-[#e5e6df] px-3 py-1.5" />
          <input v-model="addShopForm.custom_city" placeholder="Ort" class="w-full rounded-lg border border-[#e5e6df] px-3 py-1.5" />
          <input v-model="addShopForm.email_id" placeholder="Butikens e-post" class="w-full rounded-lg border border-[#e5e6df] px-3 py-1.5" />
          <input v-model="addShopForm.mobile_no" placeholder="Butikens telefon" class="w-full rounded-lg border border-[#e5e6df] px-3 py-1.5" />
        </div>
        <div class="flex justify-end gap-2">
          <Button variant="subtle" @click="showAddShopModal = false">Avbryt</Button>
          <button
            type="button"
            :disabled="creating"
            class="px-4 py-2 rounded-lg bg-[#1c1e1a] text-white text-sm font-medium"
            @click="addShopUnderDuplicateCompany(profile.company.name)"
          >
            Spara butik
          </button>
        </div>
      </div>
    </div>
  </div>
</template>
