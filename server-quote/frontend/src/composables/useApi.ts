/**
 * Centralised axios instance with interceptors.
 */
import axios from 'axios'

export const api = axios.create({
  baseURL: '/',
  timeout: 30000,
  headers: {
    'Content-Type': 'application/json',
    // X-User-Role removed — injected dynamically via request interceptor from auth store
  },
})

// Inject JWT Bearer token on every request
api.interceptors.request.use(config => {
  // Lazy import to avoid circular dependency at module init time
  const token = localStorage.getItem('access_token')
  if (token) {
    config.headers = config.headers ?? {}
    config.headers.Authorization = `Bearer ${token}`
  }
  // Forward role for endpoints still using X-User-Role (graceful degradation)
  const role = localStorage.getItem('user_role') ?? 'sales'
  config.headers['X-User-Role'] = role
  return config
})

// Handle auth errors globally
api.interceptors.response.use(
  res => res,
  err => {
    if (err.response?.status === 401) {
      // Clear stale token and redirect to login
      localStorage.removeItem('access_token')
      localStorage.removeItem('user_role')
      if (window.location.pathname !== '/login') {
        window.location.href = `/login?redirect=${encodeURIComponent(window.location.pathname)}`
      }
    }
    const msg = err.response?.data?.detail ?? err.message
    console.error('[API Error]', msg)
    return Promise.reject(err)
  },
)

/**
 * Debounce helper for reactive validation triggers.
 */
export function debounce<T extends (...args: unknown[]) => void>(fn: T, ms: number): T {
  let timer: ReturnType<typeof setTimeout>
  return ((...args: unknown[]) => {
    clearTimeout(timer)
    timer = setTimeout(() => fn(...args), ms)
  }) as T
}

/**
 * Composable: debounced real-time validation.
 */
export function useValidation(triggerFn: () => Promise<void>, delay = 500) {
  const debouncedTrigger = debounce(async () => {
    await triggerFn()
  }, delay)

  return { debouncedTrigger }
}
