/**
 * Pinia store — server configurator state.
 *
 * Manages:
 * - Selected platform + components
 * - Real-time validation results
 * - Pricing calculations
 * - Quote submission
 */
import { defineStore } from 'pinia'
import { ref, computed } from 'vue'
import type { Ref } from 'vue'
import { api } from '@/composables/useApi'

// ---------------------------------------------------------------------------
// Types
// ---------------------------------------------------------------------------

export interface Platform {
  id: string
  name: string
  form_factor: string
  socket_type: string
  socket_count: number
  dimm_slots: number
  memory_channels_per_cpu: number
  max_memory_speed: number
  max_tdp_watts: number
  pcie_slots: PcieSlot[]
  storage_bays: Record<string, number>
  psu_redundancy: boolean
}

export interface PcieSlot {
  slot_id: string
  gen: number
  width: string
  bifurcation: string | null
}

export interface ComponentItem {
  id: string
  sku: string
  manufacturer: string
  model_name: string
  component_type: string
  interface_spec: Record<string, unknown>
  tdp_watts: number
  form_factor: string | null
}

export interface LineItem {
  component: ComponentItem
  quantity: number
  unit_price: number
  line_discount_pct: number
}

export interface ValidationIssue {
  severity: 'ERROR' | 'WARNING' | 'INFO'
  code: string
  message: string
  affected_components: string[]
  suggestion: string | null
}

export interface ValidationResult {
  is_valid: boolean
  issues: ValidationIssue[]
  power_audit: {
    total_tdp_watts: number
    required_with_overhead_watts: number
    psu_rated_watts: number | null
    headroom_pct: number | null
  }
  memory_topology: {
    total_channels: number
    populated_slots: number
    max_bandwidth_gbps: number
    efficiency_pct: number
    total_capacity_gb: number
  }
}

export interface PriceInfo {
  subtotal_price: number
  overall_margin_pct: number
  floor_margin_pct: number
  tax_amount: number
  grand_total: number
  approval_required: boolean
}

// ---------------------------------------------------------------------------
// Store
// ---------------------------------------------------------------------------

export const useConfiguratorStore = defineStore('configurator', () => {
  // --- State ---
  const platforms: Ref<Platform[]> = ref([])
  const selectedPlatform: Ref<Platform | null> = ref(null)
  const lineItems: Ref<LineItem[]> = ref([])
  const validationResult: Ref<ValidationResult | null> = ref(null)
  const validationLoading = ref(false)
  const floorMarginPct = ref(0.08)
  const userMarginPct = ref(0.15)
  const customerName = ref('')
  const customerContact = ref('')
  const customerProject = ref('')

  // NL parser state
  const nlInput = ref('')
  const nlLoading = ref(false)
  const nlAmbiguities: Ref<string[]> = ref([])

  // Last submitted quote (for export buttons)
  const lastQuoteId = ref<string | null>(null)
  const lastQuoteNo = ref<string | null>(null)

  // --- Computed ---
  const totalTdp = computed(() =>
    lineItems.value.reduce((sum, li) => sum + li.component.tdp_watts * li.quantity, 0)
  )

  const subtotalCost = computed(() =>
    lineItems.value.reduce((sum, li) => sum + li.unit_price * li.quantity, 0)
  )

  const grandTotal = computed(() => {
    const price = subtotalCost.value / (1 - userMarginPct.value)
    return price * 1.13 // 13% VAT
  })

  const isMarginsafe = computed(() => userMarginPct.value >= floorMarginPct.value)

  // Issues indexed by SKU for row highlighting
  const issuesBySku = computed(() => {
    const map = new Map<string, ValidationIssue[]>()
    if (!validationResult.value) return map
    for (const issue of validationResult.value.issues) {
      for (const sku of issue.affected_components) {
        const existing = map.get(sku) ?? []
        map.set(sku, [...existing, issue])
      }
    }
    return map
  })

  // --- Actions ---
  async function loadPlatforms() {
    const { data } = await api.get<Platform[]>('/api/v1/platforms')
    platforms.value = data
  }

  function selectPlatform(platform: Platform) {
    selectedPlatform.value = platform
    lineItems.value = []
    validationResult.value = null
  }

  function addComponent(component: ComponentItem, quantity = 1) {
    const existing = lineItems.value.find(li => li.component.id === component.id)
    if (existing) {
      existing.quantity += quantity
    } else {
      lineItems.value.push({
        component,
        quantity,
        unit_price: 0,
        line_discount_pct: 0,
      })
    }
  }

  function removeComponent(componentId: string) {
    lineItems.value = lineItems.value.filter(li => li.component.id !== componentId)
  }

  function updateQuantity(componentId: string, quantity: number) {
    const item = lineItems.value.find(li => li.component.id === componentId)
    if (item) {
      item.quantity = Math.max(1, quantity)
    }
  }

  function updateUnitPrice(componentId: string, price: number) {
    const item = lineItems.value.find(li => li.component.id === componentId)
    if (item) item.unit_price = price
  }

  async function triggerValidation() {
    if (!selectedPlatform.value || lineItems.value.length === 0) return

    validationLoading.value = true
    try {
      const { data } = await api.post<ValidationResult>('/api/v1/validate', {
        platform_id: selectedPlatform.value.id,
        components: lineItems.value.map(li => ({
          component_id: li.component.id,
          quantity: li.quantity,
        })),
      })
      validationResult.value = data
    } finally {
      validationLoading.value = false
    }
  }

  async function parseNaturalLanguage() {
    if (!nlInput.value.trim()) return
    nlLoading.value = true
    try {
      const { data } = await api.post('/api/v1/parse-nl', { description: nlInput.value })
      nlAmbiguities.value = data.ambiguities ?? []
      // Auto-add matched components to line items
      for (const match of data.matched ?? []) {
        if (match.component_id) {
          addComponent({
            id: match.component_id,
            sku: match.sku,
            manufacturer: '',
            model_name: match.model_name,
            component_type: match.type,
            interface_spec: match.attributes ?? {},
            tdp_watts: 0,
            form_factor: null,
          }, match.quantity)
        }
      }
    } finally {
      nlLoading.value = false
    }
  }

  async function submitQuote(): Promise<{ quote_no: string; grand_total: number } | null> {
    if (!selectedPlatform.value || !customerName.value) return null

    // Step 1: Create draft quote
    const createRes = await api.post('/api/v1/quotes', {
      customer_name: customerName.value,
      customer_contact: customerContact.value || null,
      customer_project: customerProject.value || null,
      platform_id: selectedPlatform.value.id,
      line_items: lineItems.value.map(li => ({
        component_id: li.component.id,
        quantity: li.quantity,
        unit_price: li.unit_price > 0 ? li.unit_price : 0.01,
        line_discount_pct: li.line_discount_pct,
      })),
    })
    const quoteId: string = createRes.data.id

    // Step 2: Submit → generate snapshot + pricing + validation
    await api.post(`/api/v1/quotes/${quoteId}/submit`)

    // Store for export buttons
    lastQuoteId.value = quoteId
    lastQuoteNo.value = createRes.data.quote_no

    return { quote_no: createRes.data.quote_no, grand_total: grandTotal.value }
  }

  function getRowClass(sku: string): string {
    const issues = issuesBySku.value.get(sku) ?? []
    if (issues.some(i => i.severity === 'ERROR')) return 'row-error'
    if (issues.some(i => i.severity === 'WARNING')) return 'row-warning'
    return ''
  }

  return {
    // State
    platforms,
    selectedPlatform,
    lineItems,
    validationResult,
    lastQuoteId,
    lastQuoteNo,
    validationLoading,
    floorMarginPct,
    userMarginPct,
    customerName,
    customerContact,
    customerProject,
    nlInput,
    nlLoading,
    nlAmbiguities,
    // Computed
    totalTdp,
    subtotalCost,
    grandTotal,
    isMarginsafe,
    issuesBySku,
    // Actions
    loadPlatforms,
    selectPlatform,
    addComponent,
    removeComponent,
    updateQuantity,
    updateUnitPrice,
    triggerValidation,
    parseNaturalLanguage,
    submitQuote,
    getRowClass,
  }
})
