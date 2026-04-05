/**
 * Composable: search components by type, filtered by selected platform.
 */
import { ref } from 'vue'
import { api } from './useApi'
import type { ComponentItem, Platform } from '@/stores/configurator'

export function useComponentSearch() {
  const components = ref<ComponentItem[]>([])
  const loading = ref(false)

  async function loadComponents(type: string, platform?: Platform | null) {
    loading.value = true
    try {
      const params: Record<string, string> = { component_type: type }
      if (platform && type === 'CPU') {
        params.platform_id = platform.id
      }
      const { data } = await api.get<ComponentItem[]>('/api/v1/components', { params })
      components.value = data
    } finally {
      loading.value = false
    }
  }

  return { components, loading, loadComponents }
}
