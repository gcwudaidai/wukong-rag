/**
 * 审计日志接口封装
 *
 * 一条日志 = 「时间 / 动作 / 操作者 / 状态 / 详情」。
 * 动作是带命名空间的字符串（http.get、http.post…），详情含 path / method / latency_ms / ip。
 */
import http from './http'

export const AUDIT_ENDPOINT = '/audit/logs'

export interface AuditDetail {
  path: string
  method: string
  latency_ms: number
  ip: string
}

export interface AuditLog {
  id: string
  /** ISO 时间 */
  time: string
  /** 动作，如 http.get / http.post */
  action: string
  /** 操作者 */
  actor: string
  /** HTTP 状态码 */
  status: number
  detail: AuditDetail
}

export interface AuditActionCount {
  action: string
  count: number
}

export interface AuditStats {
  /** 当前筛选条件下的总条数 */
  total: number
  /** 出现过的动作种类数量 */
  actionTypes: number
  /** 按动作拆分的条数（多的在前） */
  byAction: AuditActionCount[]
  /** 按天聚合（服务端按 Asia/Shanghai 切日） */
  byDay?: Array<{ date: string; count: number }>
  /** 按路径聚合 */
  byPath?: Array<{ path: string; count: number }>
}

export interface AuditQuery {
  /** 动作关键字：匹配 action / detail.path / detail.method（如 qa、http.post、eval） */
  action?: string
  /** 操作者关键字 */
  actor?: string
  /** 起始日期（YYYY-MM-DD，含当天） */
  startDate?: string
  /** 结束日期（YYYY-MM-DD，含当天） */
  endDate?: string
  page?: number
  pageSize?: number
}

export interface AuditPage {
  total: number
  items: AuditLog[]
  stats: AuditStats
}

/** 状态码归类：4xx/3xx 当 other，只用于配色 */
export const statusClassOf = (status: number): '2xx' | '4xx' | '5xx' | 'other' => {
  if (status >= 200 && status < 300) return '2xx'
  if (status >= 400 && status < 500) return '4xx'
  if (status >= 500) return '5xx'
  return 'other'
}

export const isErrorStatus = (status: number): boolean => status >= 400

export async function getAuditLogs(query: AuditQuery = {}): Promise<AuditPage> {
  const { data } = await http.get<AuditPage>(AUDIT_ENDPOINT, {
    params: {
      action: query.action || undefined,
      actor: query.actor || undefined,
      start_date: query.startDate || undefined,
      end_date: query.endDate || undefined,
      page: query.page ?? 1,
      page_size: query.pageSize ?? 20,
    },
  })
  return data
}

export async function getAuditStats(query: Omit<AuditQuery, 'page' | 'pageSize'> = {}): Promise<AuditStats> {
  const { data } = await http.get<AuditStats>(`${AUDIT_ENDPOINT.replace(/\/logs$/, '')}/stats`, {
    params: {
      action: query.action || undefined,
      actor: query.actor || undefined,
      start_date: query.startDate || undefined,
      end_date: query.endDate || undefined,
    },
  })
  return data
}
