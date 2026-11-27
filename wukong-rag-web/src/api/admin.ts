/** 管理员用户管理接口（角色/密级以 ID 为准，中文名由后端派生）。 */
import http from './http'

export const ADMIN_ENDPOINT = '/admin'

export interface AccessOption {
  id: string
  name: string
  description?: string
}

export interface AccessMeta {
  roles: AccessOption[]
  clearances: AccessOption[]
  departments: AccessOption[]
}

export interface AdminUser {
  id: string
  username: string
  displayName: string
  role: string
  roles: string[]
  departmentId: string | null
  departmentName: string | null
  clearance: string | null
  clearanceName: string | null
  createdAt: string | null
}

export interface AdminUserPage {
  items: AdminUser[]
  total: number
}

export interface AdminUserUpdate {
  roles?: string[]
  clearance?: string
  department_id?: string
}

export async function getAdminUsers(keyword = ''): Promise<AdminUserPage> {
  const params: Record<string, string> = {}
  if (keyword.trim()) params.keyword = keyword.trim()
  const { data } = await http.get<AdminUserPage>(`${ADMIN_ENDPOINT}/users`, { params })
  return { items: data.items ?? [], total: data.total ?? 0 }
}

export async function getAccessMeta(): Promise<AccessMeta> {
  const { data } = await http.get<AccessMeta>(`${ADMIN_ENDPOINT}/access-meta`)
  return data
}

export async function updateAdminUser(
  userId: string,
  payload: AdminUserUpdate
): Promise<AdminUser> {
  const { data } = await http.patch<AdminUser>(`${ADMIN_ENDPOINT}/users/${userId}`, payload)
  return data
}
