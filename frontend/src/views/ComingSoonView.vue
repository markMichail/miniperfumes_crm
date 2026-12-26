<script setup>
import { useRoute, useRouter } from "vue-router";
import { Badge, Button } from "frappe-ui";

const route = useRoute();
const router = useRouter();
</script>

<template>
  <div class="bg-white border border-[#e5e6df] rounded-xl p-6 max-w-2xl space-y-3">
    <Badge theme="gray" variant="subtle">{{ route.meta?.phase || "Kommande fas" }}</Badge>
    <h1 class="text-2xl font-bold tracking-tight">{{ route.meta?.title }}</h1>
    <p class="text-sm text-[#4a4d45] leading-relaxed">
      {{ route.meta?.description }}
    </p>
    <div class="pt-2">
      <Button variant="subtle" @click="router.push('/')">← Tillbaka till Hem</Button>
    </div>
  </div>
</template>
