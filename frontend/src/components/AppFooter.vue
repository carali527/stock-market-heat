<script setup lang="ts">
// 每一頁固定顯示的免責聲明與資料來源（SPEC §3.1）
const sources = ['臺灣證券交易所', '證券櫃檯買賣中心', '富果 Fugle', '鉅亨網', 'Yahoo 股市']
</script>

<template>
  <footer class="border-t border-neutral-200 bg-white dark:border-neutral-800 dark:bg-neutral-950">
    <div class="mx-auto max-w-6xl px-4 py-6 text-xs leading-relaxed text-neutral-500">
      <p>本網站資訊僅供參考，不構成任何投資建議。投資前請自行判斷並承擔風險。</p>
      <p class="mt-1">資料來源：{{ sources.join('、') }}</p>
    </div>
  </footer>
</template>
