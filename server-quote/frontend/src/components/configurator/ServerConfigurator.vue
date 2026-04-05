<template>
  <div class="configurator-layout">
    <!-- ================================================================
         LEFT PANEL: Platform selection + component category tree
    ================================================================ -->
    <div class="panel panel-left">
      <div class="panel-header">
        <el-icon><Monitor /></el-icon>
        <span>平台 &amp; 配件选择</span>
      </div>

      <!-- Platform selector -->
      <div class="section">
        <div class="section-title">准系统平台</div>
        <el-select
          v-model="selectedPlatformId"
          placeholder="选择服务器平台"
          filterable
          class="full-width"
          @change="onPlatformChange"
        >
          <el-option
            v-for="p in store.platforms"
            :key="p.id"
            :label="`${p.name} (${p.form_factor}, ${p.socket_type})`"
            :value="p.id"
          />
        </el-select>
        <div v-if="store.selectedPlatform" class="platform-info">
          <el-tag size="small">{{ store.selectedPlatform.socket_count }}路</el-tag>
          <el-tag size="small" type="info">{{ store.selectedPlatform.dimm_slots }} DIMM槽</el-tag>
          <el-tag size="small" type="success">{{ store.selectedPlatform.max_tdp_watts }}W TDP</el-tag>
        </div>
      </div>

      <!-- Natural language input -->
      <div class="section">
        <div class="section-title">自然语言配置解析</div>
        <el-input
          v-model="store.nlInput"
          type="textarea"
          :rows="3"
          placeholder="例如：双路至强 w9-6414U，256GB DDR5，4块3.84TB NVMe U.2，双 100G 网卡"
          :disabled="!store.selectedPlatform"
        />
        <el-button
          type="primary"
          size="small"
          class="mt-8"
          :loading="store.nlLoading"
          :disabled="!store.selectedPlatform || !store.nlInput.trim()"
          @click="store.parseNaturalLanguage()"
        >
          <el-icon><MagicStick /></el-icon>解析并填充配置
        </el-button>
        <div v-if="store.nlAmbiguities.length" class="ambiguity-list">
          <el-icon><InfoFilled /></el-icon>
          <span v-for="a in store.nlAmbiguities" :key="a" class="ambiguity-item">{{ a }}</span>
        </div>
      </div>

      <!-- Component category tree -->
      <div class="section">
        <div class="section-title">添加配件</div>
        <el-collapse v-model="openCategories" accordion>
          <el-collapse-item
            v-for="cat in categories"
            :key="cat.type"
            :title="cat.label"
            :name="cat.type"
            @click="onCategoryOpen(cat.type)"
          >
            <div v-if="compSearch.loading.value" class="loading-slot">
              <el-skeleton :rows="3" animated />
            </div>
            <template v-else>
              <div
                v-for="comp in compSearch.components.value"
                :key="comp.id"
                class="comp-row"
                @click="addToConfig(comp)"
              >
                <div class="comp-info">
                  <span class="comp-sku">{{ comp.sku }}</span>
                  <span class="comp-name">{{ comp.model_name }}</span>
                </div>
                <div class="comp-meta">
                  <el-tag v-if="comp.tdp_watts" size="small" type="warning">{{ comp.tdp_watts }}W</el-tag>
                  <el-button size="small" type="primary" link>
                    <el-icon><Plus /></el-icon>
                  </el-button>
                </div>
              </div>
              <div v-if="!compSearch.components.value.length" class="empty-hint">
                暂无可用配件
              </div>
            </template>
          </el-collapse-item>
        </el-collapse>
      </div>
    </div>

    <!-- ================================================================
         CENTER PANEL: Configuration list with validation highlighting
    ================================================================ -->
    <div class="panel panel-center">
      <div class="panel-header">
        <el-icon><List /></el-icon>
        <span>当前配置</span>
        <el-badge
          v-if="errorCount > 0"
          :value="errorCount"
          type="danger"
          class="ml-auto"
        />
        <el-badge
          v-else-if="warnCount > 0"
          :value="warnCount"
          type="warning"
          class="ml-auto"
        />
        <el-tag v-else-if="store.validationResult?.is_valid" type="success" class="ml-auto">
          <el-icon><Check /></el-icon>校验通过
        </el-tag>
      </div>

      <!-- Validation spinner -->
      <el-alert
        v-if="store.validationLoading"
        title="正在校验配置..."
        type="info"
        :closable="false"
        show-icon
      />

      <!-- Component table -->
      <el-empty v-if="!store.lineItems.length" description="请从左侧选择配件" />

      <div v-else class="config-table">
        <div
          v-for="item in store.lineItems"
          :key="item.component.id"
          class="config-row"
          :class="store.getRowClass(item.component.sku)"
        >
          <div class="row-main">
            <el-tag size="small" :type="typeColor(item.component.component_type)">
              {{ item.component.component_type }}
            </el-tag>
            <div class="row-details">
              <span class="row-sku">{{ item.component.sku }}</span>
              <span class="row-name">{{ item.component.model_name }}</span>
            </div>
            <div class="row-controls">
              <el-input-number
                v-model="item.quantity"
                :min="1"
                :max="32"
                size="small"
                controls-position="right"
                @change="onQuantityChange(item.component.id, $event)"
              />
              <el-button
                type="danger"
                link
                size="small"
                @click="store.removeComponent(item.component.id)"
              >
                <el-icon><Delete /></el-icon>
              </el-button>
            </div>
          </div>

          <!-- Validation issues for this row -->
          <div v-if="store.issuesBySku.get(item.component.sku)?.length" class="row-issues">
            <div
              v-for="issue in store.issuesBySku.get(item.component.sku)"
              :key="issue.code"
              class="issue-item"
              :class="`issue-${issue.severity.toLowerCase()}`"
            >
              <el-icon><WarningFilled v-if="issue.severity === 'ERROR'" /><Warning v-else-if="issue.severity === 'WARNING'" /><InfoFilled v-else /></el-icon>
              <span>{{ issue.message }}</span>
              <span v-if="issue.suggestion" class="issue-suggestion">→ {{ issue.suggestion }}</span>
            </div>
          </div>
        </div>
      </div>

      <!-- Power gauge -->
      <div v-if="store.validationResult" class="power-gauge">
        <div class="gauge-title">
          <el-icon><Odometer /></el-icon>功耗监控
        </div>
        <el-progress
          :percentage="powerPct"
          :color="powerColor"
          :format="() => `${store.totalTdp}W / ${store.selectedPlatform?.max_tdp_watts}W`"
        />
        <div class="gauge-details">
          <span>含25%冗余: {{ store.validationResult.power_audit.required_with_overhead_watts }}W</span>
          <span v-if="store.validationResult.power_audit.headroom_pct !== null">
            PSU余量: {{ store.validationResult.power_audit.headroom_pct?.toFixed(1) }}%
          </span>
        </div>

        <!-- Memory topology -->
        <div class="gauge-title mt-12">
          <el-icon><Grid /></el-icon>内存拓扑
        </div>
        <el-descriptions :column="2" size="small" border>
          <el-descriptions-item label="内存通道">
            {{ store.validationResult.memory_topology.total_channels }}
          </el-descriptions-item>
          <el-descriptions-item label="已填槽位">
            {{ store.validationResult.memory_topology.populated_slots }}
          </el-descriptions-item>
          <el-descriptions-item label="总容量">
            {{ store.validationResult.memory_topology.total_capacity_gb }} GB
          </el-descriptions-item>
          <el-descriptions-item label="带宽效率">
            <span :class="store.validationResult.memory_topology.efficiency_pct < 100 ? 'warn-text' : ''">
              {{ store.validationResult.memory_topology.efficiency_pct }}%
            </span>
          </el-descriptions-item>
        </el-descriptions>
      </div>

      <!-- Customer info -->
      <div class="section mt-16">
        <div class="section-title">客户信息</div>
        <el-form label-width="80px" size="small">
          <el-form-item label="客户名称" required>
            <el-input v-model="store.customerName" placeholder="必填" />
          </el-form-item>
          <el-form-item label="联系方式">
            <el-input v-model="store.customerContact" />
          </el-form-item>
          <el-form-item label="项目名称">
            <el-input v-model="store.customerProject" />
          </el-form-item>
        </el-form>
      </div>
    </div>

    <!-- ================================================================
         RIGHT PANEL: Real-time quote panel (margin slider, totals, export)
    ================================================================ -->
    <div class="panel panel-right">
      <div class="panel-header">
        <el-icon><Money /></el-icon>
        <span>报价面板</span>
      </div>

      <!-- Margin slider -->
      <div class="section">
        <div class="section-title">
          毛利率调整
          <span :class="['margin-value', !store.isMarginsafe ? 'margin-danger' : '']">
            {{ (store.userMarginPct * 100).toFixed(1) }}%
          </span>
        </div>
        <el-slider
          v-model="marginPctDisplay"
          :min="floorMarginDisplay"
          :max="60"
          :step="0.5"
          :marks="sliderMarks"
          :color="store.isMarginsafe ? '#409eff' : '#f56c6c'"
          @change="onMarginChange"
        />
        <el-alert
          v-if="!store.isMarginsafe"
          title="毛利率低于底线，报价单将被锁定并需要审批"
          type="error"
          :closable="false"
          show-icon
          class="mt-8"
        />
      </div>

      <!-- Price breakdown -->
      <div class="section">
        <div class="section-title">价格汇总</div>
        <el-descriptions :column="1" size="small" border>
          <el-descriptions-item label="底线毛利率">
            {{ (store.floorMarginPct * 100).toFixed(1) }}%
          </el-descriptions-item>
          <el-descriptions-item label="报价金额（含税）">
            <span class="price-total">¥ {{ grandTotalFormatted }}</span>
          </el-descriptions-item>
          <el-descriptions-item label="税额 (13%)">
            ¥ {{ taxAmountFormatted }}
          </el-descriptions-item>
          <el-descriptions-item label="组件数量">
            {{ store.lineItems.length }} 种 / {{ totalQty }} 件
          </el-descriptions-item>
          <el-descriptions-item label="总功耗">
            {{ store.totalTdp }} W
          </el-descriptions-item>
        </el-descriptions>
      </div>

      <!-- Validation summary -->
      <div v-if="store.validationResult" class="section">
        <div class="section-title">校验摘要</div>
        <div class="issue-summary">
          <el-tag v-if="errorCount" type="danger">{{ errorCount }} 个错误</el-tag>
          <el-tag v-if="warnCount" type="warning">{{ warnCount }} 个警告</el-tag>
          <el-tag v-if="infoCount" type="info">{{ infoCount }} 个提示</el-tag>
          <el-tag v-if="!errorCount && !warnCount" type="success">一切正常</el-tag>
        </div>
      </div>

      <!-- Export / Submit buttons -->
      <div class="section action-section">
        <el-button
          type="primary"
          class="full-width"
          :disabled="!canSubmit"
          :loading="submitting"
          @click="handleSubmit"
        >
          <el-icon><DocumentAdd /></el-icon>
          生成报价单
        </el-button>
        <el-button
          class="full-width mt-8"
          :disabled="!store.validationResult || !store.isMarginsafe"
          @click="handleExportPdf"
        >
          <el-icon><Download /></el-icon>
          导出 PDF
        </el-button>
        <el-button
          class="full-width mt-8"
          :disabled="!store.lineItems.length"
          @click="handleExportExcel"
        >
          <el-icon><Grid /></el-icon>
          导出 Excel
        </el-button>
      </div>
    </div>

    <!-- Submit result dialog -->
    <el-dialog v-model="showResult" title="报价单已生成" width="400px">
      <div class="result-content">
        <el-result icon="success" :title="lastQuoteNo" :sub-title="`含税总价: ¥ ${grandTotalFormatted}`" />
      </div>
      <template #footer>
        <el-button type="primary" @click="showResult = false">确认</el-button>
      </template>
    </el-dialog>
  </div>
</template>

<script setup lang="ts">
import { ref, computed, onMounted, watch } from 'vue'
import { ElMessage } from 'element-plus'
import { useConfiguratorStore } from '@/stores/configurator'
import { useComponentSearch } from '@/composables/useComponentSearch'
import { useValidation } from '@/composables/useApi'
import type { ComponentItem } from '@/stores/configurator'

const store = useConfiguratorStore()
const compSearch = useComponentSearch()

// Platform selection
const selectedPlatformId = ref<string | null>(null)

// Category definitions
const categories = [
  { type: 'CPU',  label: '处理器 (CPU)' },
  { type: 'RAM',  label: '内存 (RAM)' },
  { type: 'DISK', label: '存储 (Disk)' },
  { type: 'GPU',  label: 'GPU 加速卡' },
  { type: 'NIC',  label: '网络适配器 (NIC)' },
  { type: 'RAID', label: 'RAID/HBA 控制器' },
  { type: 'PSU',  label: '电源模块 (PSU)' },
]
const openCategories = ref<string[]>([])

// Margin slider (percent × 10 for step precision)
const marginPctDisplay = ref(Math.round(store.userMarginPct * 100))
const floorMarginDisplay = computed(() => Math.round(store.floorMarginPct * 100))
const sliderMarks = computed(() => ({
  [floorMarginDisplay.value]: `底线 ${floorMarginDisplay.value}%`,
}))

// Submission
const submitting = ref(false)
const showResult = ref(false)
const lastQuoteNo = ref('')

// Computed helpers
const errorCount = computed(() =>
  store.validationResult?.issues.filter(i => i.severity === 'ERROR').length ?? 0
)
const warnCount = computed(() =>
  store.validationResult?.issues.filter(i => i.severity === 'WARNING').length ?? 0
)
const infoCount = computed(() =>
  store.validationResult?.issues.filter(i => i.severity === 'INFO').length ?? 0
)
const totalQty = computed(() =>
  store.lineItems.reduce((s, li) => s + li.quantity, 0)
)
const canSubmit = computed(() =>
  store.lineItems.length > 0 && !!store.customerName && !!store.selectedPlatform
)
const powerPct = computed(() => {
  if (!store.selectedPlatform) return 0
  return Math.min(100, Math.round(store.totalTdp / store.selectedPlatform.max_tdp_watts * 100))
})
const powerColor = computed(() =>
  powerPct.value > 90 ? '#f56c6c' : powerPct.value > 70 ? '#e6a23c' : '#67c23a'
)
const grandTotalFormatted = computed(() =>
  store.grandTotal.toLocaleString('zh-CN', { minimumFractionDigits: 2 })
)
const taxAmountFormatted = computed(() =>
  (store.subtotalCost / (1 - store.userMarginPct) * 0.13).toLocaleString('zh-CN', {
    minimumFractionDigits: 2,
  })
)

// Debounced validation
const { debouncedTrigger } = useValidation(() => store.triggerValidation(), 500)

// Watch for config changes → debounce validate
watch(() => store.lineItems, debouncedTrigger, { deep: true })

onMounted(() => {
  store.loadPlatforms()
})

function onPlatformChange(id: string) {
  const p = store.platforms.find(pl => pl.id === id)
  if (p) store.selectPlatform(p)
}

function onCategoryOpen(type: string) {
  compSearch.loadComponents(type, store.selectedPlatform)
}

function addToConfig(comp: ComponentItem) {
  store.addComponent(comp)
}

function onQuantityChange(id: string, qty: number) {
  store.updateQuantity(id, qty)
}

function onMarginChange(val: number) {
  store.userMarginPct = val / 100
}

function typeColor(type: string): '' | 'success' | 'warning' | 'danger' | 'info' {
  const map: Record<string, '' | 'success' | 'warning' | 'danger' | 'info'> = {
    CPU: 'danger', RAM: 'success', DISK: '', GPU: 'warning', NIC: 'info', RAID: 'info', PSU: 'success',
  }
  return map[type] ?? ''
}

async function handleSubmit() {
  submitting.value = true
  try {
    const result = await store.submitQuote()
    if (result) {
      lastQuoteNo.value = result.quote_no
      showResult.value = true
    }
  } finally {
    submitting.value = false
  }
}

function handleExportPdf() {
  if (!store.lastQuoteId) {
    ElMessage.warning('请先生成报价单')
    return
  }
  window.open(`/api/v1/quotes/${store.lastQuoteId}/export/pdf`, '_blank')
}

function handleExportExcel() {
  if (!store.lastQuoteId) {
    ElMessage.warning('请先生成报价单')
    return
  }
  window.open(`/api/v1/quotes/${store.lastQuoteId}/export/excel`, '_blank')
}
</script>

<style scoped>
.configurator-layout {
  display: flex;
  height: 100vh;
  gap: 0;
  background: #f0f2f5;
}

.panel {
  display: flex;
  flex-direction: column;
  background: #fff;
  overflow-y: auto;
  border-right: 1px solid #e4e7ed;
}

.panel-left  { width: 280px; flex-shrink: 0; }
.panel-center { flex: 1; }
.panel-right { width: 300px; flex-shrink: 0; border-right: none; }

.panel-header {
  display: flex;
  align-items: center;
  gap: 8px;
  padding: 16px;
  font-size: 15px;
  font-weight: 600;
  border-bottom: 1px solid #e4e7ed;
  position: sticky;
  top: 0;
  background: #fff;
  z-index: 10;
}

.section {
  padding: 12px 16px;
  border-bottom: 1px solid #f0f0f0;
}

.section-title {
  font-size: 12px;
  color: #909399;
  margin-bottom: 8px;
  font-weight: 600;
  text-transform: uppercase;
  display: flex;
  align-items: center;
  gap: 6px;
}

.platform-info {
  display: flex;
  gap: 4px;
  flex-wrap: wrap;
  margin-top: 8px;
}

.full-width { width: 100%; }
.mt-8 { margin-top: 8px; }
.mt-12 { margin-top: 12px; }
.mt-16 { margin-top: 16px; }
.ml-auto { margin-left: auto; }

/* Category tree */
.comp-row {
  display: flex;
  align-items: center;
  justify-content: space-between;
  padding: 6px 4px;
  border-radius: 4px;
  cursor: pointer;
  transition: background 0.2s;
}
.comp-row:hover { background: #f5f7fa; }
.comp-info { display: flex; flex-direction: column; }
.comp-sku { font-size: 12px; font-weight: 600; color: #303133; }
.comp-name { font-size: 11px; color: #909399; }
.comp-meta { display: flex; align-items: center; gap: 4px; }
.loading-slot { padding: 8px; }
.empty-hint { font-size: 12px; color: #c0c4cc; text-align: center; padding: 8px; }

/* Config table */
.config-table { padding: 8px 16px; }
.config-row {
  padding: 10px 8px;
  border-radius: 6px;
  margin-bottom: 6px;
  border: 1px solid transparent;
  transition: all 0.2s;
}
.row-main {
  display: flex;
  align-items: center;
  gap: 8px;
}
.row-details {
  display: flex;
  flex-direction: column;
  flex: 1;
  min-width: 0;
}
.row-sku { font-size: 13px; font-weight: 600; }
.row-name {
  font-size: 12px;
  color: #606266;
  white-space: nowrap;
  overflow: hidden;
  text-overflow: ellipsis;
}
.row-controls { display: flex; align-items: center; gap: 4px; }

/* Validation highlight */
.row-error  { background: #fff0f0; border-left: 3px solid #f56c6c; }
.row-warning { background: #fffbe6; border-left: 3px solid #e6a23c; }

.row-issues { padding: 6px 0 2px 4px; }
.issue-item {
  display: flex;
  align-items: flex-start;
  gap: 4px;
  font-size: 11px;
  line-height: 1.4;
  padding: 2px 0;
}
.issue-error   { color: #f56c6c; }
.issue-warning { color: #e6a23c; }
.issue-info    { color: #909399; }
.issue-suggestion { color: #909399; font-style: italic; }

/* Power gauge */
.power-gauge {
  padding: 12px 16px;
  border-top: 1px solid #f0f0f0;
}
.gauge-title {
  display: flex;
  align-items: center;
  gap: 6px;
  font-size: 12px;
  color: #909399;
  font-weight: 600;
  margin-bottom: 8px;
}
.gauge-details {
  display: flex;
  justify-content: space-between;
  font-size: 11px;
  color: #909399;
  margin-top: 4px;
}

/* Margin slider */
.margin-value {
  margin-left: auto;
  font-size: 16px;
  font-weight: 700;
  color: #303133;
}
.margin-danger {
  color: #f56c6c;
  animation: pulse 1s infinite;
}
@keyframes pulse {
  0%   { opacity: 1; }
  50%  { opacity: 0.5; }
  100% { opacity: 1; }
}

/* Price total */
.price-total {
  font-size: 18px;
  font-weight: 700;
  color: #303133;
}

/* Action buttons */
.action-section { display: flex; flex-direction: column; }

/* Issue summary */
.issue-summary { display: flex; gap: 6px; flex-wrap: wrap; }

/* Ambiguity list */
.ambiguity-list {
  margin-top: 6px;
  font-size: 11px;
  color: #909399;
  display: flex;
  flex-direction: column;
  gap: 2px;
}
.ambiguity-item::before { content: "• "; }

.warn-text { color: #e6a23c; }
</style>
