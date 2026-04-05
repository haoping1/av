<template>
  <div class="login-wrapper">
    <el-card class="login-card" shadow="always">
      <template #header>
        <div class="login-title">
          <h2>服务器整机选型报价系统</h2>
          <p>Server Configuration &amp; Quotation System</p>
        </div>
      </template>

      <el-form
        ref="formRef"
        :model="form"
        :rules="rules"
        label-width="0"
        @submit.prevent="handleLogin"
      >
        <el-form-item prop="email">
          <el-input
            v-model="form.email"
            type="email"
            size="large"
            placeholder="邮箱地址"
            :prefix-icon="User"
            clearable
            @keyup.enter="handleLogin"
          />
        </el-form-item>
        <el-form-item prop="password">
          <el-input
            v-model="form.password"
            type="password"
            size="large"
            placeholder="密码"
            :prefix-icon="Lock"
            show-password
            @keyup.enter="handleLogin"
          />
        </el-form-item>

        <el-alert
          v-if="error"
          :title="error"
          type="error"
          show-icon
          :closable="false"
          class="mb-12"
        />

        <el-button
          type="primary"
          size="large"
          class="full-width"
          :loading="loading"
          native-type="submit"
          @click="handleLogin"
        >
          登 录
        </el-button>
      </el-form>

      <div class="demo-hint">
        <el-divider>演示账号</el-divider>
        <div class="demo-accounts">
          <div
            v-for="acc in DEMO_ACCOUNTS"
            :key="acc.email"
            class="demo-account"
            @click="fillDemo(acc)"
          >
            <el-tag :type="acc.type" size="small">{{ acc.role }}</el-tag>
            <span>{{ acc.email }}</span>
          </div>
        </div>
      </div>
    </el-card>
  </div>
</template>

<script setup lang="ts">
import { ref, reactive } from 'vue'
import { useRouter, useRoute } from 'vue-router'
import { User, Lock } from '@element-plus/icons-vue'
import { useAuthStore } from '@/stores/auth'

const router = useRouter()
const route = useRoute()
const authStore = useAuthStore()

const form = reactive({ email: '', password: '' })
const loading = ref(false)
const error = ref<string | null>(null)
const formRef = ref()

const rules = {
  email: [{ required: true, message: '请输入邮箱', trigger: 'blur' }],
  password: [{ required: true, message: '请输入密码', trigger: 'blur' }],
}

const DEMO_ACCOUNTS = [
  { email: 'admin@demo.com', password: 'admin123', role: 'Admin', type: 'danger' as const },
  { email: 'manager@demo.com', password: 'manager123', role: 'Manager', type: 'warning' as const },
  { email: 'sales@demo.com', password: 'sales123', role: 'Sales', type: 'info' as const },
]

function fillDemo(acc: { email: string; password: string }) {
  form.email = acc.email
  form.password = acc.password
}

async function handleLogin() {
  if (!form.email || !form.password) return
  loading.value = true
  error.value = null
  try {
    await authStore.login(form.email, form.password)
    const redirect = (route.query.redirect as string) || '/configurator'
    router.push(redirect)
  } catch (e: any) {
    error.value = e.response?.data?.detail ?? '登录失败，请检查邮箱和密码'
  } finally {
    loading.value = false
  }
}
</script>

<style scoped>
.login-wrapper {
  display: flex;
  justify-content: center;
  align-items: center;
  min-height: 100vh;
  background: linear-gradient(135deg, #667eea 0%, #764ba2 100%);
}
.login-card {
  width: 400px;
}
.login-title {
  text-align: center;
}
.login-title h2 {
  margin: 0 0 4px;
  font-size: 18px;
}
.login-title p {
  margin: 0;
  font-size: 12px;
  color: #909399;
}
.full-width { width: 100%; }
.mb-12 { margin-bottom: 12px; }
.demo-hint { margin-top: 16px; }
.demo-accounts { display: flex; flex-direction: column; gap: 6px; }
.demo-account {
  display: flex;
  align-items: center;
  gap: 8px;
  padding: 4px 8px;
  border-radius: 4px;
  cursor: pointer;
  font-size: 12px;
  color: #606266;
  transition: background 0.2s;
}
.demo-account:hover { background: #f5f7fa; }
</style>
