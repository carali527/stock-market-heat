<script setup lang="ts">
import { formatDate } from '@/utils/format'

// SPEC §3.1：非當日的資料一律標示資料日期
defineProps<{ asOf: string }>()
</script>

<template>
  <span class="text-xs text-neutral-500">資料截至 {{ formatDate(asOf) }} 收盤</span>
</template>
