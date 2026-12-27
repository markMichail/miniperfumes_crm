<script setup>
import { onMounted, reactive, ref } from "vue";
import { useRouter } from "vue-router";
import PageHeader from "../components/PageHeader.vue";
import StatusPill from "../components/StatusPill.vue";
import { callCrmApi } from "../lib/api";
import { hasPerm } from "../lib/context";

const router = useRouter();
const shops = ref([]);
const loading = ref(true);
const search = ref("");
const country = ref("");
const crmStatus = ref("");

const selectedStops = ref([]);
const startAddress = ref("");
const endAddress = ref("");
const routePlan = ref(null);
const notice = ref("");
const errorMsg = ref("");

const geoEdit = reactive({ open: false, customer: "", label: "", latitude: 0, longitude: 0 });

async function loadShops() {
  loading.value = true;
  errorMsg.value = "";
  try {
    shops.value = await callCrmApi(
      "miniperfumes_crm.api.routes.list_map_shops",
      {
        search: search.value || undefined,
        country: country.value || undefined,
        crm_status: crmStatus.value || undefined,
      },
      { httpMethod: "GET" }
    );
  } catch (err) {
    shops.value = [];
    errorMsg.value = err?.message || "Kunde inte hämta butiker för kartan.";
  } finally {
    loading.value = false;
  }
}

function toggleStop(shop) {
  const idx = selectedStops.value.findIndex((s) => s.name === shop.name);
  if (idx >= 0) {
    selectedStops.value.splice(idx, 1);
  } else {
    selectedStops.value.push({
      name: shop.name,
      label: shop.custom_store_name || shop.customer_name,
      city: shop.custom_city || shop.territory,
    });
  }
}

function isSelected(name) {
  return selectedStops.value.some((s) => s.name === name);
}

function moveStop(idx, dir) {
  const next = idx + dir;
  if (next < 0 || next >= selectedStops.value.length) return;
  const arr = [...selectedStops.value];
  [arr[idx], arr[next]] = [arr[next], arr[idx]];
  selectedStops.value = arr;
}

async function generateRoute() {
  errorMsg.value = "";
  notice.value = "";
  if (!selectedStops.value.length) {
    errorMsg.value = "Välj minst en butik i listan för att skapa en rutt.";
    return;
  }
  try {
    routePlan.value = await callCrmApi("miniperfumes_crm.api.routes.build_route_plan", {
      stop_customers: selectedStops.value.map((s) => s.name),
      start_address: startAddress.value,
      end_address: endAddress.value,
    });
    notice.value = `Rutt skapad med ${routePlan.value.stops.length} stopp.`;
  } catch (err) {
    errorMsg.value = err?.message || "Kunde inte bygga rutt.";
  }
}

function openGeocodeModal(shop) {
  geoEdit.open = true;
  geoEdit.customer = shop.name;
  geoEdit.label = shop.custom_store_name || shop.customer_name;
  geoEdit.latitude = Number(shop.custom_latitude || 55.605);
  geoEdit.longitude = Number(shop.custom_longitude || 13.0038);
}

async function saveGeocode() {
  try {
    await callCrmApi("miniperfumes_crm.api.routes.update_shop_geocode", {
      customer: geoEdit.customer,
      latitude: geoEdit.latitude,
      longitude: geoEdit.longitude,
      verified: 1,
    });
    geoEdit.open = false;
    notice.value = `Koordinater verifierade för ${geoEdit.label} ✓`;
    await loadShops();
  } catch (err) {
    errorMsg.value = err?.message || "Kunde inte spara koordinater.";
  }
}

onMounted(loadShops);
</script>

<template>
  <div class="space-y-6">
    <PageHeader
      eyebrow="Besöksplanering"
      title="Karta & besök"
      subtitle="Filtrera butiker och bygg din rutt. Valda stopp bevaras när du ändrar filter."
    >
      <template #actions>
        <StatusPill tone="sage">{{ selectedStops.length }} valda stopp</StatusPill>
      </template>
    </PageHeader>

    <div v-if="notice" class="bg-[#f2f6dc] border border-[#dce4a8] text-[#3f4a14] text-[13px] px-4 py-3 rounded-xl">{{ notice }}</div>
    <div v-if="errorMsg" class="bg-red-50 border border-red-200 text-red-700 text-[13px] px-4 py-3 rounded-xl">{{ errorMsg }}</div>

    <div class="grid grid-cols-1 lg:grid-cols-12 gap-6 items-start">
      <!-- Left: Filterable Shop List -->
      <div class="lg:col-span-7 mp-card p-6 space-y-4">
        <div class="grid grid-cols-1 sm:grid-cols-3 gap-3">
          <input v-model="search" placeholder="Sök butik eller ort…" class="mp-input" @input="loadShops" />
          <select v-model="country" class="mp-input" @change="loadShops">
            <option value="">Alla länder</option>
            <option value="Sweden">Sverige</option>
            <option value="Denmark">Danmark</option>
          </select>
          <select v-model="crmStatus" class="mp-input" @change="loadShops">
            <option value="">Alla statusar</option>
            <option value="Test">Test</option>
            <option value="Återförsäljare">Återförsäljare</option>
            <option value="Ingen status">Ingen status</option>
          </select>
        </div>

        <div v-if="loading" class="text-sm text-[#7c7f74] py-6">Laddar butiker…</div>
        <div v-else-if="!shops.length" class="text-sm text-[#7c7f74] py-6">Inga butiker matchar sökningen eller filtret.</div>
        <div v-else class="divide-y divide-[#f2f2ec] max-h-[64vh] overflow-y-auto">
          <div v-for="s in shops" :key="s.name" class="py-3.5 flex flex-wrap items-center justify-between gap-3">
            <label class="flex items-start gap-3 cursor-pointer min-w-0">
              <input type="checkbox" :checked="isSelected(s.name)" class="w-4 h-4 mt-1 rounded accent-[#111827]" @change="toggleStop(s)" />
              <div class="min-w-0">
                <div class="font-semibold text-[14px] text-[#111827] truncate">
                  {{ s.custom_store_name || s.customer_name }}
                </div>
                <div class="text-[12px] text-[#7c7f74]">
                  {{ s.custom_city || s.territory }}
                  <span v-if="s.custom_next_followup_date"> · Uppföljning {{ s.custom_next_followup_date }}</span>
                </div>
              </div>
            </label>
            <div class="flex items-center gap-2 shrink-0">
              <StatusPill v-if="s.has_open_trial" tone="amber">Aktiv test</StatusPill>
              <StatusPill :tone="s.geocode_verified ? 'sage' : 'neutral'">
                {{ s.geocode_verified ? "GPS ✓" : "Ej verifierad" }}
              </StatusPill>
              <button v-if="hasPerm('can_edit_customers')" type="button" class="mp-btn-sm" @click="openGeocodeModal(s)">GPS</button>
              <button type="button" class="mp-btn-sm" @click="router.push({ path: '/kunder', query: { shop: s.name } })">Kort</button>
            </div>
          </div>
        </div>
      </div>

      <!-- Right: Route Builder (Olive Header matching DESIGNFÖRSLAG 10) -->
      <aside class="lg:col-span-5 mp-card overflow-hidden lg:sticky lg:top-20">
        <div class="bg-[#f2f6dc] border-b border-[#e2e9bc] px-6 py-5">
          <div class="text-[10.5px] font-semibold tracking-[0.14em] uppercase text-[#6a762b]">Din besöksrutt</div>
          <h2 class="text-[19px] font-bold text-[#111827] mt-0.5">Ruttplanerare</h2>
        </div>

        <div class="p-6 space-y-4">
          <div class="space-y-3">
            <div>
              <label class="mp-label">Startadress (valfri)</label>
              <input v-model="startAddress" placeholder="T.ex. Malmö C" class="mp-input" />
            </div>
            <div>
              <label class="mp-label">Slutadress (valfri)</label>
              <input v-model="endAddress" placeholder="T.ex. Huvudlager" class="mp-input" />
            </div>
          </div>

          <div v-if="!selectedStops.length" class="text-[13px] text-[#7c7f74] py-3">
            Bocka i butiker till vänster för att lägga till stopp i din rutt.
          </div>
          <ol v-else class="space-y-2 text-[13px]">
            <li v-for="(stop, idx) in selectedStops" :key="stop.name" class="p-3 rounded-xl bg-[#fafaf8] border border-[#ecece6] flex items-center justify-between gap-2">
              <div class="min-w-0">
                <span class="font-bold text-[#5e6e18] mr-1.5">{{ idx + 1 }}.</span>
                <span class="font-semibold text-[#111827]">{{ stop.label }}</span>
                <span class="text-[#7c7f74]"> ({{ stop.city }})</span>
              </div>
              <div class="flex items-center gap-1 shrink-0">
                <button type="button" class="mp-btn-sm px-2 py-1" @click="moveStop(idx, -1)">↑</button>
                <button type="button" class="mp-btn-sm px-2 py-1" @click="moveStop(idx, 1)">↓</button>
                <button type="button" class="px-2 py-1 text-[#9b2c2c] font-bold" @click="selectedStops.splice(idx, 1)">×</button>
              </div>
            </li>
          </ol>

          <button type="button" class="mp-btn-primary w-full py-3" @click="generateRoute">
            Skapa Google Maps-rutt
          </button>

          <div v-if="routePlan" class="pt-4 border-t border-[#f0f0eb] space-y-2.5 text-[13px]">
            <div class="font-semibold text-[#111827]">
              Beräknad fågelväg: <span class="tabular-nums">{{ routePlan.estimated_straight_line_km }} km</span>
            </div>
            <div class="space-y-2">
              <a
                v-for="sec in routePlan.navigation_sections"
                :key="sec.section"
                :href="sec.google_maps_url"
                target="_blank"
                rel="noopener"
                class="block w-full text-center py-2.5 px-4 rounded-xl bg-[#eff4cf] border border-[#dce4a8] text-[#111827] font-semibold hover:bg-[#e5edb8] transition-colors"
              >
                Öppna etapp {{ sec.section }} i Google Maps ({{ sec.stops_count }} punkter) ↗
              </a>
            </div>
          </div>
        </div>
      </aside>
    </div>

    <div class="mp-footer-strip">
      <span>MiniPerfumes.se · Karta &amp; besök</span>
      <span>Verifierade koordinater och etappindelad Google Maps-navigering</span>
    </div>

    <!-- Geocode Modal -->
    <div v-if="geoEdit.open" class="fixed inset-0 bg-black/40 z-50 flex items-center justify-center p-4">
      <div class="bg-white rounded-2xl max-w-sm w-full p-6 space-y-4">
        <h3 class="font-bold text-base">Verifiera koordinater — {{ geoEdit.label }}</h3>
        <div>
          <label class="mp-label">Latitud</label>
          <input v-model.number="geoEdit.latitude" type="number" step="0.0001" class="mp-input" />
        </div>
        <div>
          <label class="mp-label">Longitud</label>
          <input v-model.number="geoEdit.longitude" type="number" step="0.0001" class="mp-input" />
        </div>
        <div class="flex justify-end gap-2 pt-2">
          <button type="button" class="mp-btn-secondary" @click="geoEdit.open = false">Avbryt</button>
          <button type="button" class="mp-btn-primary" @click="saveGeocode">Spara &amp; verifiera</button>
        </div>
      </div>
    </div>
  </div>
</template>
