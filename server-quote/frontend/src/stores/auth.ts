/**
 * Pinia auth store — JWT token + user info management.
 */
import { defineStore } from 'pinia'
import { ref, computed } from 'vue'
import { api } from '@/composables/useApi'

export interface UserInfo {
  id: string
  email: string
  role: 'admin' | 'manager' | 'sales'
  tenant_id: string
  is_active: boolean
}

export const useAuthStore = defineStore('auth', () => {
  const token = ref<string | null>(localStorage.getItem('access_token'))
  const user = ref<UserInfo | null>(null)

  const isAuthenticated = computed(() => !!token.value)
  const isAdmin = computed(() => user.value?.role === 'admin')
  const isManager = computed(() =>
    user.value?.role === 'admin' || user.value?.role === 'manager'
  )
  const tenantId = computed(() => user.value?.tenant_id ?? null)

  async function login(email: string, password: string): Promise<void> {
    // OAuth2PasswordRequestForm requires application/x-www-form-urlencoded
    const formData = new URLSearchParams()
    formData.append('username', email)
    formData.append('password', password)

    const { data } = await api.post('/api/v1/auth/login', formData, {
      headers: { 'Content-Type': 'application/x-www-form-urlencoded' },
    })

    token.value = data.access_token
    localStorage.setItem('access_token', data.access_token)
    // Also store role for non-JWT endpoints that still read X-User-Role
    await fetchMe()
    if (user.value?.role) {
      localStorage.setItem('user_role', user.value.role)
    }
  }

  async function fetchMe(): Promise<void> {
    const { data } = await api.get('/api/v1/auth/me')
    user.value = data
  }

  function logout(): void {
    token.value = null
    user.value = null
    localStorage.removeItem('access_token')
    localStorage.removeItem('user_role')
  }

  // Rehydrate on store init if token exists in localStorage
  if (token.value) {
    fetchMe().catch(() => {
      // Token expired or invalid — clear it silently
      logout()
    })
  }

  return {
    token,
    user,
    isAuthenticated,
    isAdmin,
    isManager,
    tenantId,
    login,
    logout,
    fetchMe,
  }
})
