/**
 * 智能助手 —— 会话与消息（真实接口）
 *
 *   GET    /api/chat/sessions                      -> ChatSession[]
 *   POST   /api/chat/sessions        { title }     -> ChatSession
 *   DELETE /api/chat/sessions/{id}                 -> { deleted: true }
 *   GET    /api/chat/sessions/{id}/messages        -> ChatMessage[]
 */
import http from './http'

export const CHAT_ENDPOINT = '/chat'

/** 回答里附带的引用片段（用于「引用溯源」展示） */
export interface ChatCitation {
  id: string
  /** 命中的文件名 */
  title: string
  /** 切片号 */
  chunkNo?: number
  /** 片段摘要（部分后端返回可选） */
  snippet?: string
  /** 排序分（RRF / 精排），不直接当相似度展示 */
  score: number
  /** BGE + Milvus 余弦相似度，0 ~ 1 */
  similarity?: number
  /** cosine | rerank | fusion */
  scoreType?: 'cosine' | 'rerank' | 'fusion'
}

export interface ChatMessage {
  id: string
  sessionId: string
  role: 'user' | 'assistant'
  /** 用户消息为纯文本，助手消息为 Markdown */
  content: string
  createdAt: string
  citations?: ChatCitation[]
}

export interface ChatSession {
  id: string
  title: string
  createdAt: string
  updatedAt: string
}

/** 会话列表 */
export async function fetchSessions(): Promise<ChatSession[]> {
  const { data } = await http.get<ChatSession[] | { items: ChatSession[] }>(`${CHAT_ENDPOINT}/sessions`)
  return Array.isArray(data) ? data : (data.items ?? [])
}

/** 新建会话 */
export async function createSession(title = '新对话'): Promise<ChatSession> {
  const { data } = await http.post<ChatSession>(`${CHAT_ENDPOINT}/sessions`, { title })
  return data
}

/** 删除会话 */
export async function deleteSession(sessionId: string): Promise<{ deleted: boolean }> {
  await http.delete(`${CHAT_ENDPOINT}/sessions/${sessionId}`)
  return { deleted: true }
}

/** 某个会话的消息列表 */
export async function fetchMessages(sessionId: string): Promise<ChatMessage[]> {
  const { data } = await http.get<ChatMessage[] | { items: ChatMessage[] }>(
    `${CHAT_ENDPOINT}/sessions/${sessionId}/messages`,
  )
  return Array.isArray(data) ? data : (data.items ?? [])
}
