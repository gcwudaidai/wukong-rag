/**
 * 工单中心接口封装（固定走真实后端，baseURL = /api）
 *
 * 后端约定：
 *   GET    /api/orders?status=&keyword=&page=&page_size=   -> OrderPage
 *   POST   /api/orders        { title, description, priority, assignee_id } -> OrderItem
 *   PATCH  /api/orders/{id}/status   { status }            -> OrderItem
 *   POST   /api/orders/{id}/comments { content }           -> OrderComment
 *   GET    /api/orders/{id}/events                          -> OrderEvent[]
 *   GET    /api/orders/assignees                            -> OrderAssignee[]
 */
import http from './http'

export const ORDERS_ENDPOINT = '/orders'
export const ASSIGNEES_ENDPOINT = '/orders/assignees'

/** 工单状态：待处理 → 处理中 → 已解决 → 已关闭；已解决/已关闭可以重开 */
export type OrderStatus = 'pending' | 'processing' | 'resolved' | 'closed'

export type OrderPriority = 'low' | 'medium' | 'high' | 'urgent'

export interface OrderAssignee {
  id: string
  name: string
}

export interface OrderItem {
  id: string
  /** 展示用编号，如 WO-20261121-61B184 */
  code: string
  title: string
  description: string
  status: OrderStatus
  priority: OrderPriority
  assigneeId: string
  assigneeName: string
  /** 提交人 */
  reporter: string
  createdAt: string
  updatedAt: string
}

export interface OrderComment {
  id: string
  orderId: string
  author: string
  content: string
  createdAt: string
}

export type OrderEventType = 'created' | 'status' | 'reopened' | 'comment' | 'assignee'

export interface OrderEvent {
  id: string
  orderId: string
  type: OrderEventType
  /** 状态流转的起点/终点 */
  from?: OrderStatus
  to?: OrderStatus
  actor: string
  /** 评论正文或补充说明 */
  content?: string
  createdAt: string
}

export interface OrderQuery {
  status?: OrderStatus | 'all'
  keyword?: string
  page?: number
  pageSize?: number
}

export interface OrderCounts {
  all: number
  pending: number
  processing: number
  resolved: number
  closed: number
}

export interface OrderPage {
  total: number
  items: OrderItem[]
  /** 各状态数量，用于 tab 上的角标 */
  counts: OrderCounts
}

export interface CreateOrderPayload {
  title: string
  description: string
  priority: OrderPriority
  assigneeId: string
}

export const STATUS_META: Record<OrderStatus, { label: string; tone: string }> = {
  pending: { label: '待处理', tone: 'pending' },
  processing: { label: '处理中', tone: 'processing' },
  resolved: { label: '已解决', tone: 'resolved' },
  closed: { label: '已关闭', tone: 'closed' },
}

export const PRIORITY_META: Record<OrderPriority, { label: string; tone: string; weight: number }> = {
  low: { label: '低', tone: 'low', weight: 1 },
  medium: { label: '中', tone: 'medium', weight: 2 },
  high: { label: '高', tone: 'high', weight: 3 },
  urgent: { label: '紧急', tone: 'urgent', weight: 4 },
}

/** 允许的状态流转（重开 = 回到 pending） */
export const STATUS_FLOW: Record<OrderStatus, OrderStatus[]> = {
  pending: ['processing'],
  processing: ['resolved'],
  resolved: ['closed', 'pending'],
  closed: ['pending'],
}

export const STATUS_ACTIONS: Record<OrderStatus, Array<{ to: OrderStatus; label: string; primary?: boolean }>> = {
  pending: [{ to: 'processing', label: '开始处理', primary: true }],
  processing: [{ to: 'resolved', label: '标记已解决', primary: true }],
  resolved: [
    { to: 'closed', label: '关闭工单', primary: true },
    { to: 'pending', label: '重新打开' },
  ],
  closed: [{ to: 'pending', label: '重新打开' }],
}

/** 状态筛选 tab 的顺序 */
export const STATUS_TABS: Array<{ key: OrderStatus | 'all'; label: string }> = [
  { key: 'all', label: '全部' },
  { key: 'pending', label: '待处理' },
  { key: 'processing', label: '处理中' },
  { key: 'resolved', label: '已解决' },
  { key: 'closed', label: '已关闭' },
]

const countByStatus = (orders: OrderItem[]): OrderCounts => ({
  all: orders.length,
  pending: orders.filter((item) => item.status === 'pending').length,
  processing: orders.filter((item) => item.status === 'processing').length,
  resolved: orders.filter((item) => item.status === 'resolved').length,
  closed: orders.filter((item) => item.status === 'closed').length,
})

export async function getAssignees(): Promise<OrderAssignee[]> {
  const { data } = await http.get<OrderAssignee[]>(ASSIGNEES_ENDPOINT)
  return data
}

export async function getOrders(query: OrderQuery = {}): Promise<OrderPage> {
  const { status = 'all', keyword = '', page = 1, pageSize = 10 } = query
  const { data } = await http.get<OrderPage>(ORDERS_ENDPOINT, {
    params: {
      status: status === 'all' ? undefined : status,
      keyword: keyword || undefined,
      page,
      page_size: pageSize,
    },
  })
  const items = data.items ?? []
  // 后端正常都会返回 counts；缺省时用当前页兜底，避免页面崩掉
  return { total: data.total ?? items.length, items, counts: data.counts ?? countByStatus(items) }
}

export async function createOrder(payload: CreateOrderPayload): Promise<OrderItem> {
  const title = payload.title.trim()
  if (!title) throw new Error('请输入工单标题')
  if (title.length > 100) throw new Error('标题最多 100 个字符')
  if (!payload.assigneeId) throw new Error('请选择处理人')

  const { data } = await http.post<OrderItem>(ORDERS_ENDPOINT, {
    title,
    description: payload.description.trim(),
    priority: payload.priority,
    assignee_id: payload.assigneeId,
  })
  return data
}

export async function updateStatus(orderId: string, next: OrderStatus): Promise<OrderItem> {
  const { data } = await http.patch<OrderItem>(`${ORDERS_ENDPOINT}/${orderId}/status`, {
    status: next,
  })
  return data
}

export async function addComment(orderId: string, content: string): Promise<OrderComment> {
  const text = content.trim()
  if (!text) throw new Error('评论内容不能为空')
  if (text.length > 1000) throw new Error('评论最多 1000 个字符')

  const { data } = await http.post<OrderComment>(`${ORDERS_ENDPOINT}/${orderId}/comments`, {
    content: text,
  })
  return data
}

/** 时间线事件，新的在前 */
export async function getEvents(orderId: string): Promise<OrderEvent[]> {
  const { data } = await http.get<OrderEvent[]>(`${ORDERS_ENDPOINT}/${orderId}/events`)
  return data
}
