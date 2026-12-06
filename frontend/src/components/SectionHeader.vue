<script setup lang="ts">
import type { Component } from 'vue'

defineProps<{ title: string; subtitle?: string; icon?: Component }>()
</script>

<template>
  <div class="flex flex-wrap items-start justify-between gap-3">
    <div>
      <h2 class="flex items-center gap-2 text-lg font-bold">
        <component :is="icon" v-if="icon" :size="20" class="text-brand-600 dark:text-brand-100" />
        {{ title }}
      </h2>
      <p v-if="subtitle" class="mt-0.5 text-xs text-neutral-500" :class="icon ? 'pl-7' : ''">{{ subtitle }}</p>
    </div>
    <slot />
  </div>
</template>
