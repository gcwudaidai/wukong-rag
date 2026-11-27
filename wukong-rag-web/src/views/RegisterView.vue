<script setup lang="ts">
import { reactive, ref } from 'vue'
import { useRoute, useRouter } from 'vue-router'
import { ElMessage } from 'element-plus'

import { MOCK_DEPARTMENTS } from '@/api/auth'
import AuthShell from '@/components/auth/AuthShell.vue'
import { useUserStore } from '@/stores/user'

defineOptions({ name: 'RegisterView' })

const route = useRoute()
const router = useRouter()
const userStore = useUserStore()

const form = reactive({
  username: '',
  displayName: '',
  departmentId: MOCK_DEPARTMENTS[0].id as string,
  password: '',
  confirmPassword: '',
})
const submitting = ref(false)

/** 登录页传过来的 redirect 原样带回去，注册完登录仍能原路返回 */
const redirectOf = (): string => {
  const value = route.query.redirect
  return typeof value === 'string' && value.startsWith('/') ? value : ''
}

const loginTarget = () => {
  const redirect = redirectOf()
  return redirect ? { path: '/login', query: { redirect } } : { path: '/login' }
}

const submit = async () => {
  if (submitting.value) return

  // 前端先挡一遍空值，具体的格式/重复校验交给 api（与后端规则保持一致）
  if (!form.username.trim()) {
    ElMessage.warning('请输入账号')
    return
  }
  if (!form.password) {
    ElMessage.warning('请输入密码')
    return
  }
  if (!form.confirmPassword) {
    ElMessage.warning('请再次输入密码')
    return
  }
  if (form.password !== form.confirmPassword) {
    ElMessage.warning('两次输入的密码不一致')
    return
  }

  submitting.value = true
  try {
    const ok = await userStore.register({ ...form })
    if (!ok) {
      ElMessage.error(userStore.error || '注册失败，请稍后重试')
      return
    }
    ElMessage.success(`注册成功，欢迎加入，${userStore.user?.displayName ?? form.username}`)
    const redirect = redirectOf()
    await router.replace(redirect || '/kb')
  } finally {
    submitting.value = false
  }
}
</script>

<template>
  <AuthShell subtitle="注册即开通 · 一键进入工作台">
    <h2 class="reg__title">注册账号</h2>

    <form class="reg__fields" @submit.prevent="submit">
      <div class="reg__row">
        <label class="reg__label" for="reg-username">账号</label>
        <el-input
          id="reg-username"
          v-model="form.username"
          size="large"
          maxlength="20"
          placeholder="3~20 位字母、数字或下划线"
          autocomplete="username"
          :disabled="submitting"
        />
      </div>

      <div class="reg__row">
        <label class="reg__label" for="reg-display">显示名</label>
        <el-input
          id="reg-display"
          v-model="form.displayName"
          size="large"
          maxlength="20"
          placeholder="选填，默认与账号相同"
          :disabled="submitting"
        />
      </div>

      <div class="reg__row">
        <label class="reg__label" for="reg-department">部门</label>
        <el-select
          id="reg-department"
          v-model="form.departmentId"
          size="large"
          placeholder="请选择部门"
          :disabled="submitting"
        >
          <el-option
            v-for="item in MOCK_DEPARTMENTS"
            :key="item.id"
            :label="item.name"
            :value="item.id"
          />
        </el-select>
      </div>

      <div class="reg__row">
        <label class="reg__label" for="reg-password">密码</label>
        <el-input
          id="reg-password"
          v-model="form.password"
          type="password"
          size="large"
          maxlength="32"
          placeholder="6~32 位"
          autocomplete="new-password"
          show-password
          :disabled="submitting"
        />
      </div>

      <div class="reg__row">
        <label class="reg__label" for="reg-confirm">确认密码</label>
        <el-input
          id="reg-confirm"
          v-model="form.confirmPassword"
          type="password"
          size="large"
          maxlength="32"
          placeholder="请再次输入密码"
          autocomplete="new-password"
          show-password
          :disabled="submitting"
          @keyup.enter="submit"
        />
      </div>

      <button class="reg__submit" type="submit" :disabled="submitting">
        {{ submitting ? '注册中…' : '注 册' }}
      </button>
    </form>

    <p class="reg__foot">
      已有账号？
      <RouterLink class="reg__link" :to="loginTarget()">去登录</RouterLink>
    </p>

    <p class="reg__tip">
      注册后自动登录并进入知识库；{{
        userStore.mockMode ? '演示模式下账号只在本次会话内有效。' : '账号将保存到后端数据库。'
      }}
    </p>
  </AuthShell>
</template>

<style scoped lang="scss">
@use '../assets/styles/variables' as *;

.reg__title {
  margin: 0 0 28px;
  font-size: 26px;
  font-weight: 600;
  text-align: center;
  color: #2563eb;
  letter-spacing: 0.04em;
}

.reg__row {
  display: flex;
  align-items: center;
  gap: 12px;
  margin-bottom: 16px;
}

.reg__label {
  flex: 0 0 56px;
  font-size: 13px;
  color: #334155;
  white-space: nowrap;
}

.reg__fields :deep(.el-input__wrapper),
.reg__fields :deep(.el-select__wrapper) {
  min-height: 40px;
  border-radius: 2px;
  box-shadow: 0 0 0 1px #cbd5e1 inset;
  background: $bg-card;

  &.is-focus,
  &:hover {
    box-shadow: 0 0 0 1px #2563eb inset;
  }
}

.reg__fields :deep(.el-input__inner),
.reg__fields :deep(.el-select__placeholder) {
  font-size: 13px;
}

.reg__fields :deep(.el-select) {
  flex: 1;
  min-width: 0;
}

.reg__submit {
  width: 100%;
  height: 44px;
  margin-top: 6px;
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

.reg__foot {
  margin: 18px 0 0;
  font-size: 12px;
  text-align: center;
  color: #64748b;
}

.reg__link {
  color: #2563eb;
  text-decoration: none;

  &:hover {
    text-decoration: underline;
  }
}

.reg__tip {
  margin: 10px 0 0;
  font-size: 12px;
  line-height: 1.6;
  text-align: center;
  color: #94a3b8;
}
</style>
