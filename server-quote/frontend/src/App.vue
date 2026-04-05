<template>
  <el-config-provider :locale="zhCn">
    <!-- Authenticated layout with navbar -->
    <template v-if="authStore.isAuthenticated">
      <el-container style="height: 100vh; flex-direction: column;">
        <el-header height="52px" class="app-header">
          <div class="nav-left">
            <span class="brand">⚙ 服务器报价系统</span>
            <router-link to="/configurator" class="nav-link" active-class="nav-link--active">
              配置器
            </router-link>
            <router-link to="/quotes" class="nav-link" active-class="nav-link--active">
              报价列表
            </router-link>
          </div>
          <div class="nav-right">
            <el-tag :type="roleTagType" size="small">{{ authStore.user?.role }}</el-tag>
            <span class="user-email">{{ authStore.user?.email }}</span>
            <el-button link size="small" @click="handleLogout">退出</el-button>
          </div>
        </el-header>
        <el-main style="padding: 0; overflow: hidden;">
          <router-view />
        </el-main>
      </el-container>
    </template>

    <!-- Unauthenticated: render route directly (login page) -->
    <router-view v-else />
  </el-config-provider>
</template>

<script setup lang="ts">
import { computed } from 'vue'
import { useRouter } from 'vue-router'
import zhCn from 'element-plus/es/locale/lang/zh-cn'
import { useAuthStore } from '@/stores/auth'

const authStore = useAuthStore()
const router = useRouter()

const roleTagType = computed(() => {
  const m: Record<string, '' | 'success' | 'warning' | 'danger' | 'info'> = {
    admin: 'danger', manager: 'warning', sales: 'info',
  }
  return m[authStore.user?.role ?? ''] ?? ''
})

function handleLogout() {
  authStore.logout()
  router.push('/login')
}
</script>

<style>
.app-header {
  background: #fff;
  border-bottom: 1px solid #e4e7ed;
  display: flex;
  align-items: center;
  justify-content: space-between;
  padding: 0 24px;
  flex-shrink: 0;
}
.nav-left { display: flex; align-items: center; gap: 24px; }
.nav-right { display: flex; align-items: center; gap: 12px; }
.brand { font-size: 15px; font-weight: 700; color: #409eff; }
.nav-link {
  font-size: 14px;
  color: #606266;
  text-decoration: none;
  padding: 4px 0;
  border-bottom: 2px solid transparent;
  transition: all 0.2s;
}
.nav-link:hover { color: #409eff; }
.nav-link--active { color: #409eff; border-bottom-color: #409eff; font-weight: 600; }
.user-email { font-size: 13px; color: #606266; }
</style>
