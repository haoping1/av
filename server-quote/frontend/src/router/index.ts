import { createRouter, createWebHistory } from 'vue-router'

const router = createRouter({
  history: createWebHistory(),
  routes: [
    {
      path: '/login',
      name: 'Login',
      component: () => import('@/components/LoginPage.vue'),
      meta: { public: true },
    },
    {
      path: '/',
      redirect: '/configurator',
    },
    {
      path: '/configurator',
      name: 'Configurator',
      component: () => import('@/components/configurator/ServerConfigurator.vue'),
      meta: { requiresAuth: true },
    },
    {
      path: '/quotes',
      name: 'Quotes',
      component: () => import('@/components/QuoteList.vue'),
      meta: { requiresAuth: true },
    },
    {
      path: '/quotes/:id',
      name: 'QuoteDetail',
      component: () => import('@/components/QuoteSnapshotDetail.vue'),
      meta: { requiresAuth: true },
    },
  ],
})

// Navigation guard — redirect unauthenticated users to /login
router.beforeEach((to, _from, next) => {
  const token = localStorage.getItem('access_token')
  const isPublic = to.meta.public === true

  if (!isPublic && !token) {
    next({ name: 'Login', query: { redirect: to.fullPath } })
  } else if (to.name === 'Login' && token) {
    next({ name: 'Configurator' })
  } else {
    next()
  }
})

export default router
