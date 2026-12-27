<script setup>
import { computed } from "vue";

const props = defineProps({
  tone: { type: String, default: "neutral" }, // sage | amber | neutral | rose | sky
});

const toneClass = computed(() => {
  switch (props.tone) {
    case "sage":
      return "bg-[#eff4cf] text-[#4b5915]";
    case "amber":
      return "bg-[#fef3d6] text-[#8a5a08]";
    case "rose":
      return "bg-[#fde8e8] text-[#9b2c2c]";
    case "sky":
      return "bg-[#e7f1fb] text-[#1e4e79]";
    default:
      return "bg-[#f1f1ec] text-[#4f5249]";
  }
});
</script>

<template>
  <span :class="['inline-flex items-center px-2.5 py-1 rounded-lg text-[11.5px] font-medium whitespace-nowrap', toneClass]">
    <slot />
  </span>
</template>
