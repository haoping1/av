/**
 * Centralised axios instance with interceptors.
 */
import axios from 'axios'

export const api = axios.create({
  baseURL: '/',
  timeout: 30000,
  headers: {
    'Content-Type': 'application/json',
    'X-User-Role': 'sales',   // override in real auth layer
  },
})

api.interceptors.response.use(
  res => res,
  err => {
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
