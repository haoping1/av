<template>
  <div class="quote-list-page">
    <div class="page-header">
      <h2>报价单列表</h2>
      <el-button type="primary" @click="$router.push('/configurator')">
        <el-icon><Plus /></el-icon>新建报价
      </el-button>
    </div>

    <el-table :data="quotes" stripe border style="width: 100%">
      <el-table-column prop="quote_no" label="报价单号" width="160" />
      <el-table-column prop="customer_name" label="客户名称" />
      <el-table-column prop="status" label="状态" width="140">
        <template #default="{ row }">
          <el-tag :type="statusColor(row.status)">{{ statusLabel(row.status) }}</el-tag>
        </template>
      </el-table-column>
      <el-table-column prop="created_at" label="创建时间" width="180">
        <template #default="{ row }">
          {{ new Date(row.created_at).toLocaleString('zh-CN') }}
        </template>
      </el-table-column>
      <el-table-column label="操作" width="160">
        <template #default="{ row }">
          <el-button size="small" @click="viewSnapshot(row.id)">查看快照</el-button>
        </template>
      </el-table-column>
    </el-table>
  </div>
</template>

<script setup lang="ts">
import { ref, onMounted } from 'vue'
import { api } from '@/composables/useApi'

const quotes = ref<any[]>([])

onMounted(async () => {
  const { data } = await api.get('/api/v1/quotes')
  quotes.value = data
})

function statusColor(status: string): '' | 'success' | 'warning' | 'danger' | 'info' {
  const map: Record<string, '' | 'success' | 'warning' | 'danger' | 'info'> = {
    DRAFT: 'info',
    PENDING_APPROVAL: 'warning',
    APPROVED: 'success',
    EXPIRED: 'danger',
    ORDERED: '',
  }
  return map[status] ?? ''
}

function statusLabel(status: string): string {
  const map: Record<string, string> = {
    DRAFT: '草稿',
    PENDING_APPROVAL: '待审批',
    APPROVED: '已审批',
    EXPIRED: '已过期',
    ORDERED: '已下单',
  }
  return map[status] ?? status
}

async function viewSnapshot(quoteId: string) {
  const { data } = await api.get(`/api/v1/quotes/${quoteId}/snapshot`)
  console.log('Snapshot:', data)
}
</script>

<style scoped>
.quote-list-page {
  padding: 24px;
  max-width: 1200px;
  margin: 0 auto;
}
.page-header {
  display: flex;
  align-items: center;
  justify-content: space-between;
  margin-bottom: 16px;
}
h2 { margin: 0; }
</style>
