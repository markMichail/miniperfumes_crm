<script setup>
defineProps({
  step: { type: [String, Number], required: true },
  title: { type: String, required: true },
  subtitle: { type: String, default: "" },
});
</script>

<template>
  <section class="mp-card overflow-hidden">
    <div class="px-6 py-5 border-b border-[#f0f0eb] flex flex-wrap items-center justify-between gap-3">
      <div class="flex items-start gap-3.5">
        <div class="w-7 h-7 rounded-lg bg-[#eff4cf] text-[#556419] font-bold text-[12.5px] flex items-center justify-center shrink-0 mt-0.5">
          {{ step }}
        </div>
        <div>
          <h2 class="text-[15.5px] font-semibold text-[#111827] leading-snug">{{ title }}</h2>
          <p v-if="subtitle" class="text-[12.5px] text-[#7c7f74] mt-0.5">{{ subtitle }}</p>
        </div>
      </div>
      <div v-if="$slots.headerRight" class="shrink-0">
        <slot name="headerRight" />
      </div>
    </div>
    <div class="p-6 space-y-5">
      <slot />
    </div>
  </section>
</template>
