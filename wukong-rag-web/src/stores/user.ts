/**
 * 登录态（Pinia）
 *
 * 只做三件事：持有当前用户、执行登录、执行退出。
 * token 的读写都在 api/auth.ts 里，这里不重复实现，避免两处状态不一致。
 */
import { computed, ref } from 'vue'
import { defineStore } from 'pinia'

import {
  clearSession,
  fetchCurrentUser,
  isAuthenticated,
  login as apiLogin,
  logout as apiLogout,
  MOCK_DEPARTMENTS,
  readCurrentUser,
  register as apiRegister,
  saveCurrentUser,
  type AuthUser,
  type LoginPayload,
  type RegisterPayload,
} from '@/api/auth'
import type { ApiError } from '@/api/http'

const errorTextOf = (error: unknown, fallback: string): string => {
  if (error && typeof error === 'object' && 'friendlyMessage' in error) {
    const message = (error as ApiError).friendlyMessage
    if (message) return message
  }
  if (error instanceof Error && error.message) return error.message
  return fallback
}

/**
 * 登录 / 注册的 mock 开关（只影响认证，其它模块仍看 VITE_USE_MOCK）：
 * - VITE_USE_MOCK_AUTH=true  强制走 mock 账号；
 * - VITE_USE_MOCK_AUTH=false 强制走真实后端（便于和后端联调）；
 * - 未设置时跟随 VITE_USE_MOCK（项目默认 mock）。
 */
const resolveAuthMockMode = (): boolean => {
  const authFlag = import.meta.env.VITE_USE_MOCK_AUTH
  if (authFlag === 'true') return true
  if (authFlag === 'false') return false
  return import.meta.env.VITE_USE_MOCK !== 'false'
}

export const useUserStore = defineStore('user', () => {
  const user = ref<AuthUser | null>(readCurrentUser())
  const loading = ref(false)
  const error = ref('')
  const mockMode = ref(resolveAuthMockMode())

  const logged = computed(() => isAuthenticated() && user.value !== null)
  const initials = computed(() => (user.value?.displayName ?? '悟').slice(0, 1))
  const isAdmin = computed(() => user.value?.roles?.includes('admin') ?? false)

  /** 登录成功返回 true；失败把文案写进 error 并返回 false */
  async function login(payload: LoginPayload): Promise<boolean> {
    if (loading.value) return false
    loading.value = true
    error.value = ''
    try {
      user.value = await apiLogin(payload, mockMode.value)
      return true
    } catch (err) {
      error.value = errorTextOf(err, '登录失败，请稍后重试')
      return false
    } finally {
      loading.value = false
    }
  }

  /** 注册成功即自动登录；失败把文案写进 error 并返回 false */
  async function register(payload: RegisterPayload): Promise<boolean> {
    if (loading.value) return false
    loading.value = true
    error.value = ''
    try {
      user.value = await apiRegister(payload, mockMode.value)
      return true
    } catch (err) {
      error.value = errorTextOf(err, '注册失败，请稍后重试')
      return false
    } finally {
      loading.value = false
    }
  }

  async function logout(): Promise<void> {    loading.value = true
    try {
      await apiLogout(mockMode.value)
    } finally {
      clearSession()
      user.value = null
      loading.value = false
    }
  }

  /** 刷新后与后端核对一次登录态（mock 模式直接用本地缓存） */
  async function restore(): Promise<void> {
    if (!isAuthenticated()) {
      user.value = null
      return
    }
    try {
      user.value = await fetchCurrentUser(mockMode.value)
    } catch {
      user.value = readCurrentUser()
    }
  }

  /** 切换工作部门：更新当前用户并落盘（token 不变） */
  function setDepartment(departmentId: string): void {
    const department = MOCK_DEPARTMENTS.find((item) => item.id === departmentId)
    if (!department || !user.value) return
    user.value = {
      ...user.value,
      departmentId: department.id,
      departmentName: department.name,
    }
    saveCurrentUser(user.value)
  }

  return {
    user,
    loading,
    error,
    mockMode,
    logged,
    initials,
    isAdmin,
    login,
    register,
    logout,
    restore,
    setDepartment,
  }
})
