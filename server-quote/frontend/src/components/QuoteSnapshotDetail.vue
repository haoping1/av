<template>
  <div class="detail-page">
    <!-- Back + Header -->
    <div class="detail-header">
      <el-button link :icon="ArrowLeft" @click="$router.push('/quotes')">返回列表</el-button>

      <template v-if="quoteDetail">
        <div class="title-row">
          <h2>{{ quoteDetail.quote_no }}</h2>
          <el-tag :type="statusColor(quoteDetail.status)" size="large">
            {{ statusLabel(quoteDetail.status) }}
          </el-tag>
          <el-tag v-if="quoteDetail.pdf_locked" type="danger">已锁定</el-tag>
        </div>

        <div class="meta-row">
          <span>客户：{{ quoteDetail.customer_name }}</span>
          <span v-if="quoteDetail.customer_project">项目：{{ quoteDetail.customer_project }}</span>
          <span v-if="quoteDetail.valid_until">有效期：{{ formatDate(quoteDetail.valid_until) }}</span>
          <span>配件数量：{{ quoteDetail.line_item_count }} 种</span>
        </div>
      </template>

      <div class="header-actions">
        <!-- Approve button for pending quotes -->
        <el-button
          v-if="canApprove"
          type="success"
          :loading="approving"
          @click="handleApprove"
        >
          <el-icon><Check /></el-icon>审批通过
        </el-button>

        <!-- Export buttons (enabled after snapshot exists) -->
        <el-button
          :disabled="!snapshot || !!snapshot?.financials?.approval_required && snapshot?.financials?.approval_status !== 'APPROVED'"
          @click="handleExport('pdf')"
        >
          <el-icon><Document /></el-icon>导出 PDF
        </el-button>
        <el-button :disabled="!snapshot" @click="handleExport('excel')">
          <el-icon><Grid /></el-icon>导出 Excel
        </el-button>
      </div>
    </div>

    <div v-if="loading" class="loading-wrapper">
      <el-skeleton :rows="10" animated />
    </div>

    <template v-else-if="snapshot">
      <!-- Line Items Table -->
      <el-card class="section-card" shadow="never">
        <template #header>
          <span class="card-title"><el-icon><List /></el-icon>配件明细</span>
        </template>
        <el-table :data="snapshot.line_items" border stripe size="small">
          <el-table-column prop="seq" label="#" width="50" align="center" />
          <el-table-column prop="component_type" label="类型" width="80">
            <template #default="{ row }">
              <el-tag size="small" :type="typeColor(row.component_type)">{{ row.component_type }}</el-tag>
            </template>
          </el-table-column>
          <el-table-column prop="sku" label="SKU" width="180" />
          <el-table-column prop="model" label="型号" min-width="200" />
          <el-table-column prop="quantity" label="数量" width="70" align="center" />
          <el-table-column label="单价" width="120" align="right">
            <template #default="{ row }">¥ {{ fmt(row.unit_price) }}</template>
          </el-table-column>
          <el-table-column label="小计" width="130" align="right">
            <template #default="{ row }">¥ {{ fmt(row.line_total) }}</template>
          </el-table-column>
          <!-- Admin-only columns -->
          <template v-if="isAdmin">
            <el-table-column label="单位成本" width="120" align="right">
              <template #default="{ row }">¥ {{ fmt(row.unit_cost) }}</template>
            </el-table-column>
            <el-table-column label="行毛利率" width="90" align="right">
              <template #default="{ row }">{{ pct(row.margin_pct) }}</template>
            </el-table-column>
          </template>
        </el-table>
      </el-card>

      <!-- Financials -->
      <el-card class="section-card" shadow="never">
        <template #header>
          <span class="card-title"><el-icon><Money /></el-icon>财务汇总</span>
        </template>
        <el-descriptions :column="2" border size="small">
          <el-descriptions-item v-if="isAdmin" label="合计成本">
            ¥ {{ fmt(snapshot.financials.subtotal_cost) }}
          </el-descriptions-item>
          <el-descriptions-item label="合计报价">
            ¥ {{ fmt(snapshot.financials.subtotal_price) }}
          </el-descriptions-item>
          <el-descriptions-item v-if="isAdmin" label="综合毛利率">
            <span :class="marginClass(snapshot.financials.overall_margin_pct)">
              {{ pct(snapshot.financials.overall_margin_pct) }}
            </span>
          </el-descriptions-item>
          <el-descriptions-item label="底线毛利率">
            {{ pct(snapshot.financials.floor_margin_pct) }}
          </el-descriptions-item>
          <el-descriptions-item label="折扣">
            {{ pct(snapshot.financials.discount_pct) }}
          </el-descriptions-item>
          <el-descriptions-item label="税额 (13%)">
            ¥ {{ fmt(snapshot.financials.tax_amount) }}
          </el-descriptions-item>
          <el-descriptions-item label="含税总价">
            <span class="grand-total">¥ {{ fmt(snapshot.financials.grand_total) }}</span>
          </el-descriptions-item>
          <el-descriptions-item label="审批状态">
            <el-tag
              :type="snapshot.financials.approval_required ? 'warning' : 'success'"
              size="small"
            >
              {{ snapshot.financials.approval_status }}
            </el-tag>
          </el-descriptions-item>
        </el-descriptions>
      </el-card>

      <!-- Validation Report -->
      <el-card class="section-card" shadow="never">
        <template #header>
          <span class="card-title">
            <el-icon><CircleCheck v-if="snapshot.validation_report.is_valid" /><CircleClose v-else /></el-icon>
            硬件校验报告
            <el-tag :type="snapshot.validation_report.is_valid ? 'success' : 'danger'" size="small" class="ml-8">
              {{ snapshot.validation_report.is_valid ? '通过' : '存在错误' }}
            </el-tag>
          </span>
        </template>

        <!-- Power Audit -->
        <div class="sub-section">
          <div class="sub-title"><el-icon><Odometer /></el-icon>功耗审计</div>
          <el-descriptions :column="2" border size="small">
            <el-descriptions-item label="总 TDP">
              {{ snapshot.validation_report.power_audit.total_tdp_watts }} W
            </el-descriptions-item>
            <el-descriptions-item label="含冗余系数 (×1.25)">
              {{ snapshot.validation_report.power_audit.required_with_overhead_watts }} W
            </el-descriptions-item>
            <el-descriptions-item label="PSU 额定">
              {{ snapshot.validation_report.power_audit.psu_rated_watts ?? '—' }} W
            </el-descriptions-item>
            <el-descriptions-item label="PSU 余量">
              <span :class="snapshot.validation_report.power_audit.headroom_pct !== null && snapshot.validation_report.power_audit.headroom_pct < 10 ? 'warn-text' : ''">
                {{ snapshot.validation_report.power_audit.headroom_pct?.toFixed(1) ?? '—' }}%
              </span>
            </el-descriptions-item>
          </el-descriptions>
        </div>

        <!-- Memory Topology -->
        <div class="sub-section">
          <div class="sub-title"><el-icon><Grid /></el-icon>内存拓扑</div>
          <el-descriptions :column="2" border size="small">
            <el-descriptions-item label="总通道数">
              {{ snapshot.validation_report.memory_topology.total_channels }}
            </el-descriptions-item>
            <el-descriptions-item label="已插槽位">
              {{ snapshot.validation_report.memory_topology.populated_slots }}
            </el-descriptions-item>
            <el-descriptions-item label="总容量">
              {{ snapshot.validation_report.memory_topology.total_capacity_gb }} GB
            </el-descriptions-item>
            <el-descriptions-item label="带宽效率">
              <span :class="snapshot.validation_report.memory_topology.efficiency_pct < 100 ? 'warn-text' : 'ok-text'">
                {{ snapshot.validation_report.memory_topology.efficiency_pct }}%
              </span>
            </el-descriptions-item>
          </el-descriptions>
        </div>

        <!-- Issues list -->
        <div v-if="snapshot.validation_report.issues.length" class="sub-section">
          <div class="sub-title"><el-icon><Warning /></el-icon>校验问题</div>
          <div
            v-for="issue in snapshot.validation_report.issues"
            :key="issue.code"
            class="issue-row"
            :class="`issue-${issue.severity.toLowerCase()}`"
          >
            <el-tag
              :type="issue.severity === 'ERROR' ? 'danger' : issue.severity === 'WARNING' ? 'warning' : 'info'"
              size="small"
            >{{ issue.severity }}</el-tag>
            <span class="issue-msg">{{ issue.message }}</span>
            <span v-if="issue.suggestion" class="issue-hint">→ {{ issue.suggestion }}</span>
          </div>
        </div>
        <el-empty v-else description="无校验问题" :image-size="60" />
      </el-card>
    </template>

    <el-empty v-else-if="!loading" description="暂无快照，请先提交报价单" />
  </div>
</template>

<script setup lang="ts">
import { ref, computed, onMounted } from 'vue'
import { useRoute } from 'vue-router'
import { ElMessage } from 'element-plus'
import { ArrowLeft } from '@element-plus/icons-vue'
import { api } from '@/composables/useApi'

const route = useRoute()
const quoteId = route.params.id as string

// Simple role detection — replaced by auth store in Task D
const userRole = ref(localStorage.getItem('user_role') ?? 'sales')
const isAdmin = computed(() => userRole.value === 'admin' || userRole.value === 'manager')
const canApprove = computed(() =>
  isAdmin.value && quoteDetail.value?.status === 'PENDING_APPROVAL'
)

interface QuoteDetail {
  id: string; quote_no: string; customer_name: string; customer_project: string | null
  customer_contact: string | null; status: string; platform_id: string
  line_item_count: number; grand_total: string | null; valid_until: string | null
  approval_required: boolean | null; pdf_locked: boolean | null
  created_at: string; updated_at: string
}

const quoteDetail = ref<QuoteDetail | null>(null)
const snapshot = ref<any>(null)
const loading = ref(true)
const approving = ref(false)

async function loadData() {
  loading.value = true
  try {
    const [detailRes, snapRes] = await Promise.allSettled([
      api.get(`/api/v1/quotes/${quoteId}`),
      api.get(`/api/v1/quotes/${quoteId}/snapshot`),
    ])
    if (detailRes.status === 'fulfilled') quoteDetail.value = detailRes.value.data
    if (snapRes.status === 'fulfilled') snapshot.value = snapRes.value.data
  } finally {
    loading.value = false
  }
}

async function handleApprove() {
  approving.value = true
  try {
    await api.post(`/api/v1/quotes/${quoteId}/approve`)
    ElMessage.success('报价单已审批通过')
    await loadData()
  } catch (e: any) {
    ElMessage.error(e.response?.data?.detail ?? '审批失败')
  } finally {
    approving.value = false
  }
}

function handleExport(type: 'pdf' | 'excel') {
  const ext = type === 'pdf' ? 'pdf' : 'excel'
  window.open(`/api/v1/quotes/${quoteId}/export/${ext}`, '_blank')
}

// Formatters
function fmt(v: string | number | null | undefined): string {
  if (v == null) return '—'
  return Number(v).toLocaleString('zh-CN', { minimumFractionDigits: 2 })
}
function pct(v: string | number | null | undefined): string {
  if (v == null) return '—'
  return (Number(v) * 100).toFixed(2) + '%'
}
function formatDate(iso: string): string {
  return new Date(iso).toLocaleDateString('zh-CN')
}
function statusColor(s: string): '' | 'success' | 'warning' | 'danger' | 'info' {
  const m: Record<string, '' | 'success' | 'warning' | 'danger' | 'info'> = {
    DRAFT: 'info', PENDING_APPROVAL: 'warning', APPROVED: 'success',
    EXPIRED: 'danger', ORDERED: '',
  }
  return m[s] ?? ''
}
function statusLabel(s: string): string {
  const m: Record<string, string> = {
    DRAFT: '草稿', PENDING_APPROVAL: '待审批', APPROVED: '已审批', EXPIRED: '已过期', ORDERED: '已下单',
  }
  return m[s] ?? s
}
function typeColor(t: string): '' | 'success' | 'warning' | 'danger' | 'info' {
  const m: Record<string, '' | 'success' | 'warning' | 'danger' | 'info'> = {
    CPU: 'danger', RAM: 'success', DISK: '', GPU: 'warning', NIC: 'info', RAID: 'info', PSU: 'success',
  }
  return m[t] ?? ''
}
function marginClass(v: string | null): string {
  if (!v) return ''
  return Number(v) < 0.08 ? 'danger-text' : 'ok-text'
}

onMounted(loadData)
</script>

<style scoped>
.detail-page { padding: 24px; max-width: 1200px; margin: 0 auto; }
.detail-header {
  background: #fff; border-radius: 8px; padding: 16px 20px;
  margin-bottom: 16px; border: 1px solid #e4e7ed;
}
.title-row { display: flex; align-items: center; gap: 12px; margin: 8px 0 4px; }
.title-row h2 { margin: 0; }
.meta-row { display: flex; gap: 24px; font-size: 13px; color: #606266; }
.header-actions { display: flex; gap: 8px; margin-top: 12px; }

.section-card { margin-bottom: 16px; }
.card-title { display: flex; align-items: center; gap: 6px; font-weight: 600; }
.ml-8 { margin-left: 8px; }

.sub-section { margin-bottom: 16px; }
.sub-title {
  display: flex; align-items: center; gap: 6px;
  font-size: 13px; font-weight: 600; color: #606266;
  margin-bottom: 8px;
}

.issue-row {
  display: flex; align-items: flex-start; gap: 8px; padding: 6px 8px;
  border-radius: 4px; margin-bottom: 4px; font-size: 12px; line-height: 1.5;
}
.issue-error   { background: #fff0f0; }
.issue-warning { background: #fffbe6; }
.issue-info    { background: #f4f4f5; }
.issue-msg { flex: 1; }
.issue-hint { color: #909399; font-style: italic; }

.grand-total { font-size: 18px; font-weight: 700; color: #303133; }
.warn-text { color: #e6a23c; font-weight: 600; }
.ok-text { color: #67c23a; font-weight: 600; }
.danger-text { color: #f56c6c; font-weight: 600; }
.loading-wrapper { padding: 40px; }
</style>
