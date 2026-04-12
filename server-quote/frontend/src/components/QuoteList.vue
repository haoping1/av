<template>
  <div class="quote-list-page">
    <div class="page-header">
      <h2>报价单列表</h2>
      <div class="header-actions">
        <el-select
          v-model="statusFilter"
          clearable
          placeholder="状态筛选"
          style="width: 140px"
          @change="loadQuotes(1)"
        >
          <el-option v-for="s in STATUS_OPTIONS" :key="s.value" :label="s.label" :value="s.value" />
        </el-select>
        <el-button :icon="Refresh" @click="loadQuotes(currentPage)" :loading="loading" />
        <el-button type="primary" @click="$router.push('/configurator')">
          <el-icon><Plus /></el-icon>新建报价
        </el-button>
      </div>
    </div>

    <el-table
      v-loading="loading"
      :data="quotes"
      stripe
      border
      style="width: 100%"
      empty-text="暂无报价单"
    >
      <el-table-column prop="quote_no" label="报价单号" width="160" fixed />
      <el-table-column prop="customer_name" label="客户名称" min-width="120" />
      <el-table-column prop="customer_project" label="项目" min-width="120">
        <template #default="{ row }">{{ row.customer_project || '—' }}</template>
      </el-table-column>
      <el-table-column prop="status" label="状态" width="130">
        <template #default="{ row }">
          <el-tag :type="statusColor(row.status)" size="small">{{ statusLabel(row.status) }}</el-tag>
          <el-tag v-if="row.pdf_locked" type="danger" size="small" class="ml-4">锁定</el-tag>
        </template>
      </el-table-column>
      <el-table-column label="含税总价" width="140" align="right">
        <template #default="{ row }">
          <span v-if="row.grand_total" class="price-cell">
            ¥ {{ Number(row.grand_total).toLocaleString('zh-CN', { minimumFractionDigits: 2 }) }}
          </span>
          <span v-else class="empty-cell">—</span>
        </template>
      </el-table-column>
      <el-table-column label="有效期" width="110">
        <template #default="{ row }">
          <span v-if="row.valid_until">{{ formatDate(row.valid_until) }}</span>
          <span v-else class="empty-cell">—</span>
        </template>
      </el-table-column>
      <el-table-column label="创建时间" width="140">
        <template #default="{ row }">{{ formatDateTime(row.created_at) }}</template>
      </el-table-column>
      <el-table-column label="操作" width="180" fixed="right">
        <template #default="{ row }">
          <el-button size="small" type="primary" @click="$router.push('/quotes/' + row.id)">
            查看详情
          </el-button>
        </template>
      </el-table-column>
    </el-table>

    <div class="pagination-wrapper">
      <el-pagination
        v-model:current-page="currentPage"
        v-model:page-size="pageSize"
        :total="total"
        :page-sizes="[10, 20, 50]"
        layout="total, sizes, prev, pager, next"
        background
        @current-change="loadQuotes"
        @size-change="loadQuotes(1)"
      />
    </div>
  </div>
</template>

<script setup lang="ts">
import { ref, onMounted } from 'vue'
import { Refresh } from '@element-plus/icons-vue'
import { api } from '@/composables/useApi'

interface QuoteListItem {
  id: string
  quote_no: string
  customer_name: string
  customer_project: string | null
  status: string
  grand_total: string | null
  valid_until: string | null
  approval_required: boolean | null
  pdf_locked: boolean | null
  created_at: string
}

const quotes = ref<QuoteListItem[]>([])
const loading = ref(false)
const total = ref(0)
const currentPage = ref(1)
const pageSize = ref(20)
const statusFilter = ref<string | null>(null)

const STATUS_OPTIONS = [
  { value: 'DRAFT',            label: '草稿' },
  { value: 'PENDING_APPROVAL', label: '待审批' },
  { value: 'APPROVED',         label: '已审批' },
  { value: 'EXPIRED',          label: '已过期' },
  { value: 'ORDERED',          label: '已下单' },
]

async function loadQuotes(page = 1) {
  loading.value = true
  currentPage.value = page
  try {
    const params: Record<string, unknown> = {
      page,
      page_size: pageSize.value,
    }
    if (statusFilter.value) params.status = statusFilter.value

    const { data } = await api.get('/api/v1/quotes', { params })
    quotes.value = data.items ?? []
    total.value = data.total ?? 0
  } finally {
    loading.value = false
  }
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
    DRAFT: '草稿', PENDING_APPROVAL: '待审批', APPROVED: '已审批',
    EXPIRED: '已过期', ORDERED: '已下单',
  }
  return m[s] ?? s
}

function formatDate(iso: string): string {
  return new Date(iso).toLocaleDateString('zh-CN')
}

function formatDateTime(iso: string): string {
  return new Date(iso).toLocaleString('zh-CN', { dateStyle: 'short', timeStyle: 'short' })
}

onMounted(() => loadQuotes())
</script>

<style scoped>
.quote-list-page {
  padding: 24px;
  max-width: 1400px;
  margin: 0 auto;
}
.page-header {
  display: flex;
  align-items: center;
  justify-content: space-between;
  margin-bottom: 16px;
}
h2 { margin: 0; }
.header-actions { display: flex; gap: 8px; align-items: center; }
.pagination-wrapper { display: flex; justify-content: flex-end; margin-top: 16px; }
.price-cell { font-weight: 600; color: #303133; }
.empty-cell { color: #c0c4cc; }
.ml-4 { margin-left: 4px; }
</style>
