import { createRouter, createWebHistory } from 'vue-router'

// 路由表見 SPEC §9.2
export const router = createRouter({
  history: createWebHistory(import.meta.env.BASE_URL),
  routes: [
    { path: '/', name: 'market', component: () => import('@/views/MarketView.vue') },
    { path: '/industries/:code', name: 'industry', component: () => import('@/views/IndustryView.vue') },
    { path: '/screener', name: 'screener', component: () => import('@/views/ScreenerView.vue') },
    { path: '/watchlist', name: 'watchlist', component: () => import('@/views/WatchlistView.vue') },
    { path: '/stocks/:symbol', name: 'stock', component: () => import('@/views/StockView.vue') },
    {
      path: '/stocks/:symbol/announcements/:id',
      name: 'announcement',
      component: () => import('@/views/AnnouncementView.vue'),
    },
    { path: '/:pathMatch(.*)*', name: 'not-found', component: () => import('@/views/NotFoundView.vue') },
  ],
  scrollBehavior: (_to, _from, saved) => saved ?? { top: 0 },
})
