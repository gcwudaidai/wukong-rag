/**
 * 登录鉴权（mock 优先）
 *
 * - 登录成功后把 token 写进 localStorage（键名与 http.ts 一致），后续所有 axios 请求
 *   与流式问答（chat.ts 里的 resolveToken）都会自动带上；
 * - 同时把用户信息存一份在 localStorage，用来在刷新后恢复登录态、给顶栏显示名字；
 * - 真实模式下对应 POST /api/auth/login、GET /api/auth/me、POST /api/auth/logout。
 */
import http, { setToken, TOKEN_STORAGE_KEY, USER_STORAGE_KEY } from './http'

export const AUTH_ENDPOINT = '/auth'
/** 用户信息缓存的 localStorage 键名（与 http.ts 的 clearAuthStorage 共用同一个键） */
export { USER_STORAGE_KEY }

export interface LoginPayload {
  username: string
  password: string
}

/** 注册表单。confirmPassword 只在前端校验用，不会发给后端 */
export interface RegisterPayload {
  username: string
  password: string
  confirmPassword: string
  displayName?: string
  departmentId?: string
}

export interface AuthUser {
  id: string
  username: string
  displayName: string
  /** 中文角色名，由后端根据 roles 派生 */
  role: string
  /** 角色 ID 列表，权限判断以此为准 */
  roles?: string[]
  departmentId: string
  departmentName: string
  /** 密级 ID，权限判断以此为准 */
  clearance?: string
  /** 中文密级名，由后端根据 clearance 派生 */
  clearanceName?: string
}

/** 注册时可选部门（真实模式由后端提供，这里给 mock 兜底） */
/** 部门静态配置：与后端 app/core/departments.py 保持一致 */
export const DEPARTMENTS = [
  { id: 'dept_wukong', name: '悟空 RAG 工作台' },
  { id: 'dept_cs', name: '客户成功部' },
  { id: 'dept_legal', name: '法务部' },
  { id: 'dept_ops', name: '运维部' },
] as const

/** 兼容旧命名；新代码优先使用 DEPARTMENTS */
export const MOCK_DEPARTMENTS = DEPARTMENTS

const MOCK_ACCOUNTS: Array<AuthUser & { password: string }> = [
  {
    id: 'u_admin',
    username: 'admin',
    password: '123456',
    displayName: '管理员',
    role: '系统管理员',
    roles: ['admin', 'user'],
    clearance: 'regulation',
    clearanceName: '法规',
    departmentId: 'dept_wukong',
    departmentName: '悟空 RAG 工作台',
  },
  {
    id: 'u_front',
    username: 'front',
    password: '123456',
    displayName: '前台',
    role: '业务用户',
    roles: ['user'],
    clearance: 'internal',
    clearanceName: '内部',
    departmentId: 'dept_cs',
    departmentName: '客户成功部',
  },
]

const delay = (ms: number): Promise<void> => new Promise((resolve) => setTimeout(resolve, ms))

/** 运行期账号表：内置账号 + 本次会话里新注册的账号（刷新后回到内置账号） */
const mockAccounts: Array<AuthUser & { password: string }> = MOCK_ACCOUNTS.map((item) => ({ ...item }))

const readJson = (key: string): string => {
  try {
    if (typeof localStorage === 'undefined') return ''
    return localStorage.getItem(key) ?? ''
  } catch {
    return ''
  }
}

const writeJson = (key: string, value: string | null): void => {
  try {
    if (typeof localStorage === 'undefined') return
    if (value === null) localStorage.removeItem(key)
    else localStorage.setItem(key, value)
  } catch {
    /* 无痕模式下静默失败 */
  }
}

/** 当前是否已登录：token 存在 **且** 用户信息能正常解析（缓存被改坏时按未登录处理） */
export function isAuthenticated(): boolean {
  return readJson(TOKEN_STORAGE_KEY) !== '' && readCurrentUser() !== null
}

/** 读取本地缓存的用户信息（未登录 / 数据损坏时返回 null） */
export function readCurrentUser(): AuthUser | null {
  const raw = readJson(USER_STORAGE_KEY)
  if (!raw) return null
  try {
    const parsed: unknown = JSON.parse(raw)
    if (!parsed || typeof parsed !== 'object') return null
    const record = parsed as Record<string, unknown>
    if (typeof record.username !== 'string' || typeof record.displayName !== 'string') return null
    return {
      id: String(record.id ?? record.username),
      username: record.username,
      displayName: record.displayName,
      role: String(record.role ?? '用户'),
      roles: Array.isArray(record.roles) ? record.roles.map(String) : undefined,
      departmentId: String(record.departmentId ?? ''),
      departmentName: String(record.departmentName ?? ''),
      clearance: typeof record.clearance === 'string' ? record.clearance : undefined,
      clearanceName: typeof record.clearanceName === 'string' ? record.clearanceName : undefined,
    }
  } catch {
    return null
  }
}

/** 清空本地登录态（token + 用户信息） */
export function clearSession(): void {
  setToken(null)
  writeJson(USER_STORAGE_KEY, null)
}

function persistSession(token: string, user: AuthUser): void {
  setToken(token)
  writeJson(USER_STORAGE_KEY, JSON.stringify(user))
}

/**
 * 只更新本地缓存的用户信息（例如在工作台里切换部门），token 不动。
 * mock 模式下同步改内存账号表，避免「切完部门再登录又变回去」。
 */
export function saveCurrentUser(user: AuthUser): void {
  writeJson(USER_STORAGE_KEY, JSON.stringify(user))
  const mockItem = mockAccounts.find((item) => item.username === user.username)
  if (mockItem) {
    mockItem.departmentId = user.departmentId
    mockItem.departmentName = user.departmentName
  }
}

/**
 * 登录。mock 模式用内置账号校验，真实模式打后端。
 * 失败时抛中文错误文案，由页面自己弹提示。
 */
export async function login(payload: LoginPayload, useMock = true): Promise<AuthUser> {
  const username = payload.username.trim()
  const password = payload.password

  if (!username) throw new Error('请输入账号')
  if (!password) throw new Error('请输入密码')

  if (!useMock) {
    const { data } = await http.post<{ token: string; user: AuthUser }>(`${AUTH_ENDPOINT}/login`, {
      username,
      password,
    })
    persistSession(data.token, data.user)
    return data.user
  }

  await delay(480)
  const account = mockAccounts.find(
    (item) => item.username.toLowerCase() === username.toLowerCase() && item.password === password,
  )
  if (!account) throw new Error('账号或密码错误，请重新输入')

  const { password: _password, ...user } = account
  persistSession(`mock-token-${user.username}-${Date.now()}`, user)
  return user
}

/**
 * 注册。校验规则与后端保持一致（账号 3~20 位字母数字下划线、密码 6~32 位、两次一致），
 * 成功后**直接登录**（写入 token + 用户信息），页面跳回知识库即可。
 */
export async function register(payload: RegisterPayload, useMock = true): Promise<AuthUser> {
  const username = payload.username.trim()
  const displayName = payload.displayName?.trim() ?? ''
  const { password, confirmPassword } = payload
  const departmentId = payload.departmentId || MOCK_DEPARTMENTS[0].id

  if (!username) throw new Error('请输入账号')
  if (!/^[a-zA-Z0-9_]{3,20}$/.test(username)) {
    throw new Error('账号需为 3~20 位字母、数字或下划线')
  }
  if (!password) throw new Error('请输入密码')
  if (password.length < 6 || password.length > 32) throw new Error('密码需为 6~32 位')
  if (password !== confirmPassword) throw new Error('两次输入的密码不一致')
  if (displayName.length > 20) throw new Error('显示名最多 20 个字符')

  if (!useMock) {
    const { data } = await http.post<{ token: string; user: AuthUser }>(
      `${AUTH_ENDPOINT}/register`,
      { username, password, display_name: displayName, department_id: departmentId },
    )
    persistSession(data.token, data.user)
    return data.user
  }

  await delay(560)
  if (mockAccounts.some((item) => item.username.toLowerCase() === username.toLowerCase())) {
    throw new Error('账号已存在，请直接登录')
  }

  const department =
    MOCK_DEPARTMENTS.find((item) => item.id === departmentId) ?? MOCK_DEPARTMENTS[0]
  const user: AuthUser = {
    id: `u_${username.toLowerCase()}`,
    username,
    displayName: displayName || username,
    role: '业务用户',
    departmentId: department.id,
    departmentName: department.name,
  }
  mockAccounts.push({ ...user, password })
  persistSession(`mock-token-${user.username}-${Date.now()}`, user)
  return user
}

/** 刷新页面时向后端确认登录态（真实模式用；mock 直接返回本地缓存） */
export async function fetchCurrentUser(useMock = true): Promise<AuthUser | null> {
  if (useMock) return readCurrentUser()
  const { data } = await http.get<AuthUser>(`${AUTH_ENDPOINT}/me`)
  if (data) writeJson(USER_STORAGE_KEY, JSON.stringify(data))
  return data
}

/** 退出登录：通知后端（失败也继续清本地） */
export async function logout(useMock = true): Promise<void> {
  try {
    if (!useMock) await http.post(`${AUTH_ENDPOINT}/logout`)
  } catch {
    /* 后端不可用时仍然要能退出 */
  } finally {
    clearSession()
  }
}

/** 演示用的测试账号（登录页底部提示用） */
export const DEMO_ACCOUNT = { username: 'admin', password: '123456' }

/** 仅测试用：把运行期账号表恢复到初始状态（内置两个账号） */
export function resetMockAccounts(): void {
  mockAccounts.splice(0, mockAccounts.length, ...MOCK_ACCOUNTS.map((item) => ({ ...item })))
}
