<script setup lang="ts">
import { reactive, ref } from 'vue'
import { useRoute, useRouter } from 'vue-router'
import { ElMessage } from 'element-plus'
import { Icon } from '@iconify/vue'

import { DEMO_ACCOUNT } from '@/api/auth'
import AuthShell from '@/components/auth/AuthShell.vue'
import { useUserStore } from '@/stores/user'

defineOptions({ name: 'LoginView' })

const route = useRoute()
const router = useRouter()
const userStore = useUserStore()

const form = reactive({ username: '', password: '' })
const submitting = ref(false)

/** 演示账号一键填入，省得手打 */
const fillDemo = () => {
  form.username = DEMO_ACCOUNT.username
  form.password = DEMO_ACCOUNT.password
}

/** 注册成功后带着 redirect 回到登录页，登录后仍能原路返回 */
const registerTarget = () => {
  const redirect = typeof route.query.redirect === 'string' ? route.query.redirect : ''
  return redirect ? { path: '/register', query: { redirect } } : { path: '/register' }
}

const submit = async () => {
  if (submitting.value) return
  if (!form.username.trim()) {
    ElMessage.warning('请输入账号')
    return
  }
  if (!form.password) {
    ElMessage.warning('请输入密码')
    return
  }

  submitting.value = true
  try {
    const ok = await userStore.login({ username: form.username, password: form.password })
    if (!ok) {
      ElMessage.error(userStore.error || '登录失败，请稍后重试')
      return
    }
    ElMessage.success(`欢迎回来，${userStore.user?.displayName ?? form.username}`)
    const redirect = typeof route.query.redirect === 'string' ? route.query.redirect : '/kb'
    await router.replace(redirect.startsWith('/') ? redirect : '/kb')
  } finally {
    submitting.value = false
  }
}
</script>

<template>
  <AuthShell>
    <h2 class="login__title">欢迎登录</h2>

    <form class="login__fields" @submit.prevent="submit">
      <div class="login__row">
        <label class="login__label" for="login-username">账号</label>
        <el-input
          id="login-username"
          v-model="form.username"
          size="large"
          placeholder="请输入账号名称"
          autocomplete="username"
          :disabled="submitting"
        />
      </div>

      <div class="login__row">
        <label class="login__label" for="login-password">密码</label>
        <el-input
          id="login-password"
          v-model="form.password"
          type="password"
          size="large"
          placeholder="请输入密码"
          autocomplete="current-password"
          show-password
          :disabled="submitting"
          @keyup.enter="submit"
        />
      </div>

      <p class="login__forgot" @click="ElMessage.info('请联系系统管理员重置密码')">
        忘记密码请联系管理员
      </p>

      <button class="login__submit" type="submit" :disabled="submitting">
        {{ submitting ? '登录中…' : '登 录' }}
      </button>
    </form>

    <p class="login__foot">
      没有账号？
      <RouterLink class="login__link" :to="registerTarget()">现在去注册</RouterLink>
    </p>

    <p v-if="userStore.mockMode" class="login__hint" title="点击填入测试账号" @click="fillDemo">
      <Icon icon="mdi:key-outline" />
      测试账号：{{ DEMO_ACCOUNT.username }} 密码：{{ DEMO_ACCOUNT.password }}
    </p>
  </AuthShell>
</template>

<style scoped lang="scss">
@use '../assets/styles/variables' as *;

.login__title {
  margin: 0 0 36px;
  font-size: 26px;
  font-weight: 600;
  text-align: center;
  color: #2563eb;
  letter-spacing: 0.04em;
}

.login__row {
  display: flex;
  align-items: center;
  gap: 12px;
  margin-bottom: 18px;
}

.login__label {
  flex: 0 0 40px;
  font-size: 13px;
  color: #334155;
  white-space: nowrap;
}

.login__fields :deep(.el-input__wrapper) {
  min-height: 40px;
  border-radius: 2px;
  box-shadow: 0 0 0 1px #cbd5e1 inset;
  background: $bg-card;

  &.is-focus,
  &:hover {
    box-shadow: 0 0 0 1px #2563eb inset;
  }
}

.login__fields :deep(.el-input__inner) {
  font-size: 13px;
}

.login__forgot {
  margin: -6px 0 18px;
  font-size: 12px;
  text-align: right;
  color: #2563eb;
  cursor: pointer;

  &:hover {
    text-decoration: underline;
  }
}

.login__submit {
  width: 100%;
  height: 44px;
  border: none;
  border-radius: 2px;
  background: #2563eb;
  color: #fff;
  font-size: 16px;
  letter-spacing: 0.3em;
  cursor: pointer;
  transition: background 0.15s ease;

  &:hover:not(:disabled) {
    background: #1d4ed8;
  }

  &:disabled {
    background: #93b4f5;
    cursor: not-allowed;
  }
}

.login__foot {
  margin: 18px 0 0;
  font-size: 12px;
  text-align: center;
  color: #64748b;
}

.login__link {
  color: #2563eb;
  text-decoration: none;

  &:hover {
    text-decoration: underline;
  }
}

.login__hint {
  display: flex;
  align-items: center;
  justify-content: center;
  gap: 4px;
  margin: 10px 0 0;
  font-size: 12px;
  color: #94a3b8;
  cursor: pointer;
  user-select: none;

  &:hover {
    color: #2563eb;
  }
}
</style>
