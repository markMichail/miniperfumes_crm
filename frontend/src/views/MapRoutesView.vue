<script setup>
import { onMounted, reactive, ref } from "vue";
import { useRouter } from "vue-router";
import { Badge, Button } from "frappe-ui";
import { callCrmApi } from "../lib/api";
import { hasPerm } from "../lib/context";

const router = useRouter();
const shops = ref([]);
const loading = ref(true);
const search = ref("");
const country = ref("");
const crmStatus = ref("");

// Selected route stops persist across filter changes (Rev. 21 p. 36)
const selectedStops = ref([]);
const startAddress = ref("");
const endAddress = ref("");
const routePlan = ref(null);
const notice = ref("");
const errorMsg = ref("");

// Geocode editor modal
const geoEdit = reactive({ open: false, customer: "", label: "", latitude: 0, longitude: 0 });

async function loadShops() {
  loading.value = true;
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
  <div class="space-y-4">
    <div class="flex flex-wrap items-end justify-between gap-3">
      <div>
        <div class="text-xs font-semibold uppercase tracking-wider text-[#8a8d82]">Besöksplanering</div>
        <h1 class="text-2xl font-bold tracking-tight">Karta &amp; besök.</h1>
      </div>
      <div class="text-xs text-[#6b6e65]">
        {{ selectedStops.length }} valda stopp i rutten (bevaras när du filtrerar)
      </div>
    </div>

    <div v-if="notice" class="bg-[#f3f6df] border border-[#dce4a8] text-xs px-3.5 py-2.5 rounded-xl">{{ notice }}</div>
    <div v-if="errorMsg" class="bg-red-50 border border-red-200 text-red-700 text-xs px-3.5 py-2.5 rounded-xl">{{ errorMsg }}</div>

    <div class="grid grid-cols-1 lg:grid-cols-12 gap-5 items-start">
      <!-- Left: Filterable Shop List -->
      <div class="lg:col-span-7 bg-white border border-[#e7e8e0] rounded-2xl p-5 space-y-3">
        <div class="grid grid-cols-1 sm:grid-cols-3 gap-2">
          <input v-model="search" placeholder="Sök butik eller ort…" class="rounded-lg border border-[#e5e6df] px-3 py-1.5 text-sm" @input="loadShops" />
          <select v-model="country" class="rounded-lg border border-[#e5e6df] px-2.5 py-1.5 text-sm" @change="loadShops">
            <option value="">Alla länder</option>
            <option value="Sweden">Sverige</option>
            <option value="Denmark">Danmark</option>
          </select>
          <select v-model="crmStatus" class="rounded-lg border border-[#e5e6df] px-2.5 py-1.5 text-sm" @change="loadShops">
            <option value="">Alla statusar</option>
            <option value="Test">Test</option>
            <option value="Återförsäljare">Återförsäljare</option>
            <option value="Ingen status">Ingen status</option>
          </select>
        </div>

        <div v-if="loading" class="text-sm text-[#6b6e65] py-4">Laddar butiker…</div>
        <div v-else class="divide-y divide-[#f1f1eb] max-h-[65vh] overflow-y-auto">
          <div v-for="s in shops" :key="s.name" class="py-3 flex flex-wrap items-center justify-between gap-2 text-xs">
            <label class="flex items-start gap-2.5 cursor-pointer min-w-0">
              <input type="checkbox" :checked="isSelected(s.name)" class="mt-0.5" @change="toggleStop(s)" />
              <div class="min-w-0">
                <div class="font-semibold text-sm text-[#1c1e1a] truncate">
                  {{ s.custom_store_name || s.customer_name }}
                </div>
                <div class="text-[#6b6e65]">
                  {{ s.custom_city || s.territory }}
                  <span v-if="s.custom_next_followup_date"> · Uppföljning {{ s.custom_next_followup_date }}</span>
                </div>
              </div>
            </label>
            <div class="flex items-center gap-1.5 shrink-0">
              <Badge v-if="s.has_open_trial" theme="orange" variant="subtle">Aktiv test</Badge>
              <Badge :theme="s.geocode_verified ? 'green' : 'gray'" variant="subtle">
                {{ s.geocode_verified ? "GPS ✓" : "Ej verifierad" }}
              </Badge>
              <Button v-if="hasPerm('can_edit_customers')" size="sm" variant="subtle" @click="openGeocodeModal(s)">GPS</Button>
              <Button size="sm" variant="subtle" @click="router.push({ path: '/kunder', query: { shop: s.name } })">Kort</Button>
            </div>
          </div>
        </div>
      </div>

      <!-- Right: Route Builder & Chunked Google Maps Navigation -->
      <div class="lg:col-span-5 bg-white border border-[#e7e8e0] rounded-2xl p-5 space-y-4">
        <h2 class="font-semibold text-base">Ruttplanerare</h2>
        <div class="grid grid-cols-1 gap-2 text-xs">
          <input v-model="startAddress" placeholder="Startadress (valfri, t.ex. Malmö C)" class="rounded-lg border border-[#e5e6df] px-3 py-1.5 text-sm" />
          <input v-model="endAddress" placeholder="Slutadress (valfri)" class="rounded-lg border border-[#e5e6df] px-3 py-1.5 text-sm" />
        </div>

        <div v-if="!selectedStops.length" class="text-xs text-[#6b6e65] py-3">
          Bocka i butiker till vänster för att lägga till stopp i din rutt.
        </div>
        <ol v-else class="space-y-1.5 text-xs">
          <li v-for="(stop, idx) in selectedStops" :key="stop.name" class="p-2.5 rounded-xl bg-[#f8f8f5] border border-[#ecece6] flex items-center justify-between gap-2">
            <div class="min-w-0">
              <span class="font-bold mr-1.5">{{ idx + 1 }}.</span>
              <span class="font-medium">{{ stop.label }}</span>
              <span class="text-[#6b6e65]"> ({{ stop.city }})</span>
            </div>
            <div class="flex items-center gap-1 shrink-0">
              <button type="button" class="px-1.5 py-0.5 rounded border border-[#e5e6df] bg-white" @click="moveStop(idx, -1)">↑</button>
              <button type="button" class="px-1.5 py-0.5 rounded border border-[#e5e6df] bg-white" @click="moveStop(idx, 1)">↓</button>
              <button type="button" class="px-1.5 py-0.5 text-red-600" @click="selectedStops.splice(idx, 1)">×</button>
            </div>
          </li>
        </ol>

        <button
          type="button"
          class="w-full py-2.5 rounded-xl bg-[#1c1e1a] text-white text-sm font-semibold hover:bg-[#31342d]"
          @click="generateRoute"
        >
          Skapa Google Maps-rutt
        </button>

        <div v-if="routePlan" class="pt-3 border-t border-[#efefe9] space-y-2.5 text-xs">
          <div class="font-semibold">
            Beräknad fågelväg: {{ routePlan.estimated_straight_line_km }} km
          </div>
          <div class="space-y-1.5">
            <a
              v-for="sec in routePlan.navigation_sections"
              :key="sec.section"
              :href="sec.google_maps_url"
              target="_blank"
              rel="noopener"
              class="block w-full text-center py-2 px-3 rounded-xl bg-[#f3f6df] border border-[#dce4a8] text-[#1c1e1a] font-semibold hover:bg-[#eaf1c4]"
            >
              Öppna etapp {{ sec.section }} i Google Maps ({{ sec.stops_count }} punkter) ↗
            </a>
          </div>
        </div>
      </div>
    </div>

    <!-- Geocode Verification Modal -->
    <div v-if="geoEdit.open" class="fixed inset-0 bg-black/40 z-50 flex items-center justify-center p-4">
      <div class="bg-white rounded-2xl max-w-sm w-full p-5 space-y-3 text-sm">
        <h3 class="font-bold">Verifiera koordinater — {{ geoEdit.label }}</h3>
        <label class="block text-xs">
          <span>Latitud</span>
          <input v-model.number="geoEdit.latitude" type="number" step="0.0001" class="mt-1 w-full rounded-lg border border-[#e5e6df] px-3 py-1.5 text-sm" />
        </label>
        <label class="block text-xs">
          <span>Longitud</span>
          <input v-model.number="geoEdit.longitude" type="number" step="0.0001" class="mt-1 w-full rounded-lg border border-[#e5e6df] px-3 py-1.5 text-sm" />
        </label>
        <div class="flex justify-end gap-2 pt-2">
          <Button variant="subtle" @click="geoEdit.open = false">Avbryt</Button>
          <Button variant="solid" @click="saveGeocode">Spara &amp; verifiera</Button>
        </div>
      </div>
    </div>
  </div>
</template>