<script setup>
defineProps({
  eyebrow: { type: String, default: "" },
  title: { type: String, required: true },
  subtitle: { type: String, default: "" },
  showDot: { type: Boolean, default: true },
});
</script>

<template>
  <div class="flex flex-wrap items-end justify-between gap-4 pt-1">
    <div>
      <div
        v-if="eyebrow"
        class="text-[11px] font-semibold tracking-[0.14em] uppercase text-[#8b8e83]"
      >
        {{ eyebrow }}
      </div>
      <h1 class="text-[30px] font-bold tracking-[-0.025em] text-[#111827] leading-tight mt-1">
        {{ title }}<span v-if="showDot" class="text-[#b8cf30]">.</span>
      </h1>
      <p v-if="subtitle" class="text-[14px] text-[#75786d] mt-1">
        {{ subtitle }}
      </p>
    </div>
    <div v-if="$slots.actions" class="flex flex-wrap items-center gap-2.5">
      <slot name="actions" />
    </div>
  </div>
</template>
