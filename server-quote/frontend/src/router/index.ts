import { createRouter, createWebHistory } from 'vue-router'

const router = createRouter({
  history: createWebHistory(),
  routes: [
    {
      path: '/',
      redirect: '/configurator',
    },
    {
      path: '/configurator',
      name: 'Configurator',
      component: () => import('@/components/configurator/ServerConfigurator.vue'),
    },
    {
      path: '/quotes',
      name: 'Quotes',
      component: () => import('@/components/QuoteList.vue'),
    },
  ],
})

export default router
