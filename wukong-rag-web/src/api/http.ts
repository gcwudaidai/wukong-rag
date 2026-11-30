import axios from 'axios'
import type { AxiosError, AxiosInstance, AxiosResponse, InternalAxiosRequestConfig } from 'axios'
import { ElMessage } from 'element-plus'

/** 本地存放业务 token 的 localStorage 键名 */
export const TOKEN_STORAGE_KEY = 'rag_token'
/** 本地缓存当前登录用户的键名（与 auth.ts 的 clearSession 保持一致） */
export const USER_STORAGE_KEY = 'rag_user'
/** 三级兜底的开发态默认 token（后端需放行，否则请用 .env 覆盖） */
export const FALLBACK_TOKEN = 'dev-token'
/** 请求超时：2 分钟 */
export const REQUEST_TIMEOUT = 120_000

/** 401 时由应用层注册的「跳登录页」回调（main.ts 里绑定到 router） */
let unauthorizedHandler: (() => void) | null = null
/** 并发请求同时 401 时只处理一次 */
let unauthorizedHandledAt = 0
const UNAUTHORIZED_THROTTLE = 1500

/** 注册登录态失效处理（传 null 取消）；返回取消函数 */
export function onUnauthorized(handler: (() => void) | null): void {
  unauthorizedHandler = handler
}

/** 判断一个错误是不是「登录态失效」（HTTP 401） */
export function isUnauthorized(error: unknown): boolean {
  return (error as AxiosError | undefined)?.response?.status === 401
}

/** 清掉本地登录缓存（token + 用户），避免拿着过期 token 反复重试 */
export function clearAuthStorage(): void {
  try {
    if (typeof localStorage === 'undefined') return
    localStorage.removeItem(TOKEN_STORAGE_KEY)
    localStorage.removeItem(USER_STORAGE_KEY)
  } catch {
    // 无痕模式下会抛异常，忽略
  }
}

/** 读取 localStorage 中的 token；无痕模式 / SSR 下 localStorage 可能不可用 */
function readStoredToken(): string {
  try {
    if (typeof localStorage === 'undefined') return ''
    return localStorage.getItem(TOKEN_STORAGE_KEY) ?? ''
  } catch {
    return ''
  }
}

/**
 * 解析本次请求应携带的 token。
 * 优先级：VITE_API_TOKEN 环境变量 > localStorage 的 rag_token > 'dev-token'
 * 每次请求都重新解析，登录后写入 localStorage 即刻生效，无需刷新页面。
 */
export function resolveToken(): string {
  const envToken = import.meta.env.VITE_API_TOKEN?.trim()
  if (envToken) return envToken

  const storedToken = readStoredToken().trim()
  if (storedToken) return storedToken

  return FALLBACK_TOKEN
}

/** 登录成功后写入 token（传 null 表示退出登录），后续请求自动生效 */
export function setToken(token: string | null): void {
  try {
    if (typeof localStorage === 'undefined') return
    if (token) localStorage.setItem(TOKEN_STORAGE_KEY, token)
    else localStorage.removeItem(TOKEN_STORAGE_KEY)
  } catch {
    // 无痕模式下写入会抛异常，忽略即可
  }
}

/** 携带了 friendlyMessage 的 axios 错误：catch 里可直接弹这句话，不必重复分析 */
export interface ApiError extends AxiosError {
  /** 已通过 ElMessage 弹出过的用户可读文案 */
  friendlyMessage: string
}

/**
 * 从失败响应中提取用户可读的错误文案。
 * 兼容：
 * 1. 纯字符串响应体（如网关直接返回文案）；
 * 2. FastAPI 的 { detail: string }；
 * 3. FastAPI 校验错误的 { detail: [{ msg: string }, ...] }（多条用「；」拼接）；
 * 另外兜底 message / error 字段、超时、取消、网络不通与纯状态码。
 */
export function extractErrorMessage(error: AxiosError): string {
  const { response } = error

  // 没有响应：超时 / 被取消 / 网络不通（axios 默认英文文案，这里换成中文）
  if (!response) {
    switch (error.code) {
      case 'ECONNABORTED':
      case 'ETIMEDOUT':
        return '请求超时（超过 2 分钟），请稍后重试'
      case 'ERR_CANCELED':
        return '请求已取消'
      case 'ERR_NETWORK':
        return '网络异常，无法连接服务器，请确认后端服务已启动'
      case 'ERR_BAD_RESPONSE':
        return '服务响应格式异常，无法解析返回内容'
      default:
        return error.message?.trim() || '网络异常，无法连接服务器'
    }
  }

  const body: unknown = response.data

  // 1. 纯字符串（过长或 HTML 错误页不透出，避免把网关页面糊到用户脸上）
  if (typeof body === 'string') {
    const text = body.trim()
    if (text && text.length <= 200 && !text.startsWith('<')) return text
  }

  // 2 / 3. FastAPI { detail: string } 与 { detail: [{ msg }] }，并兼容 message / error 字段
  if (body && typeof body === 'object') {
    const record = body as Record<string, unknown>
    const message = pickMessage(record.detail) ?? pickMessage(record.message) ?? pickMessage(record.error)
    if (message) return message
  }

  const statusText = response.statusText ? ` ${response.statusText}` : ''
  return `请求失败（HTTP ${response.status}${statusText}）`
}

/** 从 detail 里挖文案：字符串直接用，数组逐项取 msg 后拼接，对象取 msg / message */
function pickMessage(value: unknown): string | null {
  if (typeof value === 'string') {
    const text = value.trim()
    return text || null
  }
  if (Array.isArray(value)) {
    const parts = value.map((item) => pickMessage(item)).filter((item): item is string => Boolean(item))
    return parts.length ? parts.join('；') : null
  }
  if (value && typeof value === 'object') {
    const record = value as Record<string, unknown>
    return pickMessage(record.msg) ?? pickMessage(record.message)
  }
  return null
}

/**
 * 全局 axios 实例
 * baseURL 为 /api，开发环境由 vite server.proxy 转发到 http://localhost:8000
 * 成功时返回完整 AxiosResponse（data / status / headers 都在），不自动解包，类型与运行时一致。
 */
const http: AxiosInstance = axios.create({
  baseURL: '/api',
  timeout: REQUEST_TIMEOUT,
  headers: { 'Content-Type': 'application/json' },
})

http.interceptors.request.use((config: InternalAxiosRequestConfig) => {
  // 每次请求都写入 headers.token，覆盖外部传入值，保证登录态切换即时生效
  config.headers.set('token', resolveToken())
  return config
})

http.interceptors.response.use(
  (response: AxiosResponse) => response,
  (error: AxiosError) => {
    const expired = error.response?.status === 401
    const message = expired ? '登录已过期，请重新登录' : extractErrorMessage(error)
    ;(error as ApiError).friendlyMessage = message

    if (expired) {
      // 先清缓存再跳转：否则路由守卫会因为 localStorage 还有 token 把人挡在 /login 外
      clearAuthStorage()
      const now = Date.now()
      if (now - unauthorizedHandledAt > UNAUTHORIZED_THROTTLE) {
        unauthorizedHandledAt = now
        try {
          ElMessage.warning({ message, grouping: true })
        } catch {
          // SSR / 单测下无弹窗，忽略
        }
        try {
          unauthorizedHandler?.()
        } catch {
          // 回调内部异常不应影响请求本身的 reject
        }
      }
      return Promise.reject(error as ApiError)
    }

    try {
      // grouping: 短时间内重复的同一句话只弹一次，避免并发请求刷屏
      ElMessage.error({ message, grouping: true })
    } catch {
      // 无 DOM 环境（SSR / 单测）下弹窗不可用，但不该影响请求本身的 reject
    }

    return Promise.reject(error as ApiError)
  },
)

export default http
