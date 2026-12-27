<script setup>
import { computed, onMounted, ref } from "vue";
import { useRouter } from "vue-router";
import { callCrmApi } from "../lib/api";
import { crmState } from "../lib/context";
import { clearFormDraft, listSavedDrafts } from "../lib/drafts";

const router = useRouter();
const loading = ref(true);
const dashboard = ref({
  kpis: { followups_today: 0, active_trials: 0, orders_to_deliver: 0 },
  planned_followups: [],
  recent_activity: [],
  van: { warehouse: "Van - Sales 1 - LV", pocket_qty: 0, mini_qty: 0 },
});

const formCards = [
  { id: "trial", title: "Testorder", subtitle: "Placera ett testställ", icon: "plus" },
  { id: "sales", title: "Försäljningsorder", subtitle: "Ställ, lådor & påfyllnad", icon: "doc" },
  { id: "settlement", title: "Testavstämning", subtitle: "Följ upp en aktiv test", icon: "check" },
  { id: "exchange", title: "Byte", subtitle: "Byt inom samma kategori", icon: "swap" },
];

const drafts = computed(() => listSavedDrafts());

const formattedSwedishDate = computed(() => {
  try {
    return new Intl.DateTimeFormat("sv-SE", {
      weekday: "long",
      day: "numeric",
      month: "long",
    })
      .format(new Date())
      .toUpperCase();
  } catch {
    return "ARBETSDAGENS ÖVERSIKT";
  }
});

const shortVanLabel = computed(() => {
  const wh = dashboard.value.van?.warehouse || crmState.context?.assigned_van || "Bil 1";
  const m = String(wh).match(/Sales\s+(\d+)/i);
  return m ? `Bil ${m[1]}` : wh.replace(/\s*-\s*LV$/, "");
});

async function loadDashboard() {
  loading.value = true;
  try {
    const res = await callCrmApi(
      "miniperfumes_crm.api.bootstrap.get_home_dashboard",
      {},
      { httpMethod: "GET" }
    );
    if (res) {
      dashboard.value = res;
      crmState.ordersToDeliverCount = Number(res.kpis?.orders_to_deliver || 0);
    }
  } catch {
    // Offline fallback
  } finally {
    loading.value = false;
  }
}

function openForm(formId) {
  router.push({ path: "/forsaljning", query: { tab: formId } });
}

function activityDotClass(kind) {
  if (kind === "Sales Order" || kind === "Trial Order") return "bg-[#bed433]";
  if (kind === "Trial Settlement") return "bg-[#4f8a4b]";
  return "bg-[#d69e2e]";
}

onMounted(loadDashboard);
</script>

<template>
  <!-- 1-to-1 DESIGNFÖRSLAG 10 · 02 Hem - arbetsdagens översikt -->
  <div class="space-y-7">
    <!-- Greeting Header -->
    <div class="flex flex-wrap items-start justify-between gap-4">
      <div>
        <div class="text-[11px] font-semibold tracking-[0.14em] uppercase text-[#8b8e83]">
          {{ formattedSwedishDate }}
        </div>
        <h1 class="text-[32px] font-bold tracking-[-0.025em] text-[#111827] leading-tight mt-1">
          Hej {{ crmState.context?.user?.full_name || "Användare" }}<span class="text-[#b8cf30]">.</span>
        </h1>
        <p class="text-[14px] text-[#75786d] mt-1">Din arbetsdag börjar här.</p>
      </div>

      <button type="button" class="mp-btn-secondary" @click="router.push('/karta')">
        <svg class="w-4 h-4 text-[#55594f]" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.6" stroke-linecap="round" stroke-linejoin="round"><path d="m3 6 6-2 6 2 6-2v14l-6 2-6-2-6 2V6z"/><path d="M9 4v14M15 6v14"/></svg>
        <span>Öppna kartan</span>
      </button>
    </div>

    <!-- Vad vill du göra? + 4 compact icon-tile Form Cards -->
    <section class="space-y-3">
      <div class="flex flex-wrap items-baseline justify-between gap-2">
        <h2 class="text-[14.5px] font-semibold text-[#111827]">Vad vill du göra?</h2>
        <span class="text-[12.5px] text-[#8b8e83]">Öppna ett formulär och välj kund</span>
      </div>

      <div class="grid grid-cols-1 sm:grid-cols-2 xl:grid-cols-4 gap-4">
        <button
          v-for="card in formCards"
          :key="card.id"
          type="button"
          class="text-left mp-card hover:border-[#bed433] px-4 py-4 flex items-center gap-3.5 transition-all group"
          @click="openForm(card.id)"
        >
          <div class="w-10 h-10 rounded-xl bg-[#f1f6d6] text-[#5e6e18] flex items-center justify-center shrink-0 group-hover:bg-[#e8f0bd] transition-colors">
            <svg v-if="card.icon === 'plus'" class="w-4 h-4" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round"><path d="M12 5v14M5 12h14"/></svg>
            <svg v-else-if="card.icon === 'doc'" class="w-4 h-4" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round"><rect x="4" y="3" width="16" height="18" rx="2"/><path d="M8 8h8M8 12h8M8 16h5"/></svg>
            <svg v-else-if="card.icon === 'check'" class="w-4 h-4" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round"><path d="m5 13 4 4L19 7"/></svg>
            <svg v-else class="w-4 h-4" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round"><path d="M7 16V4m0 0L3 8m4-4 4 4M17 8v12m0 0 4-4m-4 4-4-4"/></svg>
          </div>
          <div class="min-w-0">
            <div class="text-[14px] font-semibold text-[#111827] truncate">{{ card.title }}</div>
            <div class="text-[12px] text-[#7c7f74] truncate mt-0.5">{{ card.subtitle }}</div>
          </div>
        </button>
      </div>
    </section>

    <!-- Exact 4 KPI Stat Cards -->
    <section class="grid grid-cols-1 sm:grid-cols-2 xl:grid-cols-4 gap-4">
      <button type="button" class="text-left mp-card hover:border-[#bed433] p-5 transition-colors" @click="router.push('/kunder')">
        <div class="flex items-center justify-between text-[12.5px] text-[#7c7f74]">
          <span>Uppföljningar idag</span>
          <svg class="w-4 h-4 text-[#a4a79c]" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.6"><circle cx="12" cy="12" r="9"/><path d="M12 7v5l3 2"/></svg>
        </div>
        <div class="mt-3.5 flex items-baseline gap-2.5">
          <span class="text-[30px] font-bold leading-none text-[#111827] tabular-nums">
            {{ loading ? "…" : dashboard.kpis.followups_today }}
          </span>
          <span class="text-[12px] text-[#8b8e83]">Att följa upp</span>
        </div>
      </button>

      <button type="button" class="text-left mp-card hover:border-[#bed433] p-5 transition-colors" @click="openForm('settlement')">
        <div class="flex items-center justify-between text-[12.5px] text-[#7c7f74]">
          <span>Tester att följa upp</span>
          <svg class="w-4 h-4 text-[#a4a79c]" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.6"><rect x="4" y="3" width="16" height="18" rx="2"/><path d="M8 8h8M8 12h8M8 16h4"/></svg>
        </div>
        <div class="mt-3.5 flex items-baseline gap-2.5">
          <span class="text-[30px] font-bold leading-none text-[#111827] tabular-nums">
            {{ loading ? "…" : dashboard.kpis.active_trials }}
          </span>
          <span class="text-[12px] text-[#8b8e83]">Aktiva tester</span>
        </div>
      </button>

      <button type="button" class="text-left mp-card hover:border-[#bed433] p-5 transition-colors" @click="router.push('/leveranser')">
        <div class="flex items-center justify-between text-[12.5px] text-[#7c7f74]">
          <span>Order att leverera</span>
          <svg class="w-4 h-4 text-[#a4a79c]" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.6"><path d="M3 6h11v10H3z"/><path d="M14 10h4l3 3v3h-7z"/><circle cx="7.5" cy="17.5" r="1.8"/><circle cx="17.5" cy="17.5" r="1.8"/></svg>
        </div>
        <div class="mt-3.5 flex items-baseline gap-2.5">
          <span class="text-[30px] font-bold leading-none text-[#111827] tabular-nums">
            {{ loading ? "…" : dashboard.kpis.orders_to_deliver }}
          </span>
          <span class="text-[12px] text-[#8b8e83]">Öppna order</span>
        </div>
      </button>

      <button type="button" class="text-left mp-card hover:border-[#bed433] p-5 transition-colors" @click="openForm(drafts[0]?.formType || 'sales')">
        <div class="flex items-center justify-between text-[12.5px] text-[#7c7f74]">
          <span>Sparade utkast</span>
          <svg class="w-4 h-4 text-[#a4a79c]" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.6"><path d="M14 3H6a2 2 0 0 0-2 2v14a2 2 0 0 0 2 2h12a2 2 0 0 0 2-2V9z"/><path d="M14 3v6h6"/></svg>
        </div>
        <div class="mt-3.5 flex items-baseline gap-2.5">
          <span class="text-[30px] font-bold leading-none text-[#111827] tabular-nums">{{ drafts.length }}</span>
          <span class="text-[12px] text-[#8b8e83]">Fortsätt senare</span>
        </div>
      </button>
    </section>

    <!-- Asymmetric 8 / 4 Lower Grid -->
    <section class="grid grid-cols-1 lg:grid-cols-12 gap-5 items-start">
      <div class="lg:col-span-8 space-y-5">
        <div class="mp-card p-6">
          <div class="flex items-start justify-between gap-2 pb-4">
            <div>
              <h2 class="text-[15.5px] font-semibold text-[#111827]">Planerade uppföljningar</h2>
              <p class="text-[12.5px] text-[#8b8e83] mt-0.5">Butiker att kontakta eller besöka.</p>
            </div>
            <button
              type="button"
              class="text-[13px] font-medium text-[#111827] hover:text-[#6d7c1e] inline-flex items-center gap-1"
              @click="router.push('/kunder')"
            >
              <span>→</span>
              <span>Visa alla</span>
            </button>
          </div>

          <div class="overflow-x-auto">
            <table class="w-full text-left border-collapse">
              <thead>
                <tr class="border-b border-[#efefe9] text-[11.5px] font-medium text-[#8b8e83]">
                  <th class="pb-2.5 font-medium">Butik</th>
                  <th class="pb-2.5 font-medium">Aktuellt</th>
                  <th class="pb-2.5 font-medium">Senaste besök</th>
                  <th class="pb-2.5 text-right font-medium"></th>
                </tr>
              </thead>
              <tbody class="divide-y divide-[#f2f2ec] text-[13.5px]">
                <tr v-if="!dashboard.planned_followups.length">
                  <td colspan="4" class="py-7 text-[13.5px] text-[#8b8e83]">
                    Inga planerade uppföljningar ännu. Ange uppföljningsdatum på ett kundkort.
                  </td>
                </tr>
                <tr v-for="shop in dashboard.planned_followups" :key="shop.name">
                  <td class="py-3.5 pr-3">
                    <div class="font-semibold text-[#111827]">{{ shop.shop_name }}</div>
                    <div class="text-[12px] text-[#8b8e83]">
                      {{ shop.city || "—" }}<span v-if="shop.sales_person"> · {{ shop.sales_person }}</span>
                    </div>
                  </td>
                  <td class="py-3.5 pr-3">
                    <span class="inline-block px-2.5 py-1 rounded-lg bg-[#f4f4ef] text-[12px] text-[#4f5249] font-medium tabular-nums">
                      {{ shop.followup_date }}
                    </span>
                  </td>
                  <td class="py-3.5 pr-3 text-[12.5px] text-[#6b6e65] tabular-nums">
                    {{ shop.last_visit || "—" }}
                  </td>
                  <td class="py-3.5 text-right">
                    <button
                      type="button"
                      class="mp-btn-sm"
                      @click="router.push({ path: '/kunder', query: { shop: shop.name } })"
                    >
                      Öppna
                    </button>
                  </td>
                </tr>
              </tbody>
            </table>
          </div>

          <div class="pt-4 mt-2 border-t border-[#f2f2ec] flex flex-wrap items-center justify-between gap-2 text-[12.5px]">
            <span class="text-[#94978c]">Visar upp till 3 butiker med uppföljningsdatum</span>
            <button
              type="button"
              class="inline-flex items-center gap-1.5 font-medium text-[#111827] hover:text-[#6d7c1e]"
              @click="router.push('/karta')"
            >
              <svg class="w-3.5 h-3.5" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.7"><path d="m3 6 6-2 6 2 6-2v14l-6 2-6-2-6 2V6z"/></svg>
              <span>Visa på kartan</span>
            </button>
          </div>
        </div>

        <div class="mp-card p-6">
          <div class="flex items-start justify-between gap-2 mb-4">
            <div>
              <h2 class="text-[15.5px] font-semibold text-[#111827]">Fortsätt där du slutade</h2>
              <p class="text-[12.5px] text-[#8b8e83] mt-0.5">Dina sparade lokala utkast.</p>
            </div>
            <span class="px-2.5 py-1 rounded-lg bg-[#f3f3ee] text-[12px] font-medium text-[#52554c]">
              {{ drafts.length }} utkast
            </span>
          </div>

          <div v-if="!drafts.length" class="text-[13.5px] text-[#8b8e83] py-3">
            Inga sparade utkast på den här enheten. Lokala utkast påverkar aldrig lager eller bekräftad försäljning.
          </div>
          <div v-else class="space-y-2.5">
            <div
              v-for="d in drafts"
              :key="d.formType"
              class="flex items-center justify-between gap-3 p-3.5 rounded-xl border border-[#eeeee8] bg-[#fcfcfa]"
            >
              <div class="flex items-center gap-3 min-w-0">
                <div class="w-9 h-9 rounded-xl bg-[#f1f1ec] text-[#6b6e65] flex items-center justify-center shrink-0">
                  <svg class="w-4 h-4" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.6"><rect x="4" y="3" width="16" height="18" rx="2"/><path d="M8 8h8M8 12h8M8 16h5"/></svg>
                </div>
                <div class="min-w-0">
                  <div class="text-[13.5px] font-semibold text-[#111827] truncate">{{ d.label || d.formType }}</div>
                  <div class="text-[12px] text-[#8b8e83] truncate">
                    {{ d.customer || "Ingen butik vald" }} · {{ (d.items || []).length }} rader
                  </div>
                </div>
              </div>
              <div class="flex items-center gap-2 shrink-0">
                <button type="button" class="mp-btn-sm" @click="openForm(d.formType)">
                  <span>→</span>
                  <span>Fortsätt</span>
                </button>
                <button
                  type="button"
                  class="text-[12px] text-[#8b8e83] hover:text-red-600 px-1.5"
                  @click="clearFormDraft(d.formType)"
                >
                  Rensa
                </button>
              </div>
            </div>
          </div>
        </div>
      </div>

      <div class="lg:col-span-4 space-y-5">
        <div class="mp-card p-6">
          <h2 class="text-[15.5px] font-semibold text-[#111827]">Senaste händelser</h2>
          <p class="text-[12.5px] text-[#8b8e83] mt-0.5 mb-5">Din senaste aktivitet.</p>

          <div v-if="!dashboard.recent_activity.length" class="text-[13.5px] text-[#8b8e83] py-4">
            Inga bekräftade dokument ännu.
          </div>
          <ol v-else class="space-y-4">
            <li
              v-for="(act, idx) in dashboard.recent_activity.slice(0, 5)"
              :key="idx"
              class="flex items-start gap-3"
            >
              <span :class="['w-2 h-2 rounded-full mt-1.5 shrink-0', activityDotClass(act.kind)]" />
              <div class="min-w-0">
                <div class="text-[13.5px] font-semibold text-[#111827] leading-snug">{{ act.title }}</div>
                <div class="text-[12px] text-[#6b6e65] truncate mt-0.5">{{ act.reference }}</div>
                <div class="text-[11px] text-[#9b9e93] mt-0.5 tabular-nums">{{ act.timestamp }}</div>
              </div>
            </li>
          </ol>
        </div>

        <button
          type="button"
          class="w-full text-left bg-[#f2f6dc] border border-[#e0e8b8] hover:border-[#bed433] rounded-2xl p-6 transition-colors"
          @click="router.push('/lager')"
        >
          <div class="flex items-center justify-between gap-2">
            <div class="flex items-center gap-2 text-[14px] font-semibold text-[#111827]">
              <svg class="w-4 h-4 text-[#5e6e18]" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.7"><path d="M3 6h11v10H3z"/><path d="M14 10h4l3 3v3h-7z"/><circle cx="7.5" cy="17.5" r="1.8"/><circle cx="17.5" cy="17.5" r="1.8"/></svg>
              <span>Din bil</span>
            </div>
            <span class="px-2.5 py-0.5 rounded-lg bg-[#e6ecbf] text-[11.5px] font-semibold text-[#4a5514]">
              {{ shortVanLabel }}
            </span>
          </div>

          <div class="mt-5 flex items-end gap-9">
            <div>
              <div class="text-[30px] font-bold leading-none text-[#111827] tabular-nums">
                {{ loading ? "…" : dashboard.van.pocket_qty }}
              </div>
              <div class="text-[12px] text-[#6d7354] mt-1.5">Pocket (st)</div>
            </div>
            <div>
              <div class="text-[30px] font-bold leading-none text-[#111827] tabular-nums">
                {{ loading ? "…" : dashboard.van.mini_qty }}
              </div>
              <div class="text-[12px] text-[#6d7354] mt-1.5">Mini (st)</div>
            </div>
          </div>
        </button>
      </div>
    </section>
  </div>
</template>
