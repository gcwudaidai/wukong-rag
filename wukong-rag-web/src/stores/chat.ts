/**
 * 智能助手会话状态（Pinia）
 *
 * 统一管理：会话列表、当前会话、消息流、发送状态。
 * 组件只负责「展示 + 触发动作」，数据流转都收在这里，方便后续接真实接口。
 */
import { computed, ref } from 'vue'
import { defineStore } from 'pinia'

import { streamAnswer } from '@/api/chat'
import {
  createSession as apiCreateSession,
  deleteSession as apiDeleteSession,
  fetchMessages,
  fetchSessions,
  type ChatMessage,
  type ChatSession,
} from '@/api/chatSessions'
import type { ApiError } from '@/api/http'
import { useKnowledgeStore } from '@/stores/knowledge'

export type SessionGroupKey = 'today' | 'yesterday' | 'earlier'

export interface SessionGroup {
  key: SessionGroupKey
  label: string
  items: ChatSession[]
}

const startOfDay = (value: Date): number => {
  const date = new Date(value)
  date.setHours(0, 0, 0, 0)
  return date.getTime()
}

/** 把会话时间归到「今天 / 昨天 / 更早」三档 */
export const sessionDayKey = (iso: string): SessionGroupKey => {
  const diffDays = Math.round((startOfDay(new Date()) - startOfDay(new Date(iso))) / 86_400_000)
  if (diffDays <= 0) return 'today'
  if (diffDays === 1) return 'yesterday'
  return 'earlier'
}

const GROUP_LABELS: Record<SessionGroupKey, string> = {
  today: '今天',
  yesterday: '昨天',
  earlier: '更早',
}

const errorTextOf = (error: unknown, fallback: string): string => {
  if (error && typeof error === 'object' && 'friendlyMessage' in error) {
    const message = (error as ApiError).friendlyMessage
    if (message) return message
  }
  if (error instanceof Error && error.message) return error.message
  return fallback
}

/** fetch 被 AbortController 打断时，各浏览器的错误形态不完全一致 */
const isAbortError = (error: unknown): boolean =>
  !!error &&
  typeof error === 'object' &&
  ((error as Error).name === 'AbortError' || (error as Error).name === 'TimeoutError')

export const useChatStore = defineStore('chat', () => {
  const knowledgeStore = useKnowledgeStore()
  const sessions = ref<ChatSession[]>([])
  const messages = ref<ChatMessage[]>([])
  const currentId = ref('')
  const loadingSessions = ref(false)
  const loadingMessages = ref(false)
  const sending = ref(false)
  /** 真实模式下正在逐段接收回答（用于控制「停止生成」与光标动画） */
  const streaming = ref(false)
  const error = ref('')

  /** 当前流式请求的中止器；null 表示没有进行中的生成 */
  let abortController: AbortController | null = null

  const currentSession = computed<ChatSession | null>(
    () => sessions.value.find((session) => session.id === currentId.value) ?? null,
  )

  const hasMessages = computed(() => messages.value.length > 0)

  /** 按日期分组，组内按最近更新时间倒序；空组不展示 */
  const groupedSessions = computed<SessionGroup[]>(() => {
    const buckets: Record<SessionGroupKey, ChatSession[]> = { today: [], yesterday: [], earlier: [] }
    const ordered = [...sessions.value].sort((a, b) => b.updatedAt.localeCompare(a.updatedAt))
    ordered.forEach((session) => {
      buckets[sessionDayKey(session.updatedAt)].push(session)
    })
    return (Object.keys(GROUP_LABELS) as SessionGroupKey[])
      .map((key) => ({ key, label: GROUP_LABELS[key], items: buckets[key] }))
      .filter((group) => group.items.length > 0)
  })

  async function loadMessages(sessionId: string): Promise<void> {
    loadingMessages.value = true
    try {
      messages.value = await fetchMessages(sessionId)
    } catch (err) {
      messages.value = []
      error.value = errorTextOf(err, '加载会话消息失败')
    } finally {
      loadingMessages.value = false
    }
  }

  async function loadSessions(): Promise<void> {
    loadingSessions.value = true
    error.value = ''
    try {
      sessions.value = await fetchSessions()
      if (!sessions.value.some((session) => session.id === currentId.value)) {
        currentId.value = sessions.value[0]?.id ?? ''
      }
      if (currentId.value) {
        await loadMessages(currentId.value)
      } else {
        messages.value = []
      }
    } catch (err) {
      error.value = errorTextOf(err, '加载会话列表失败')
    } finally {
      loadingSessions.value = false
    }
  }

  async function selectSession(sessionId: string): Promise<void> {
    if (sessionId === currentId.value) return
    currentId.value = sessionId
    await loadMessages(sessionId)
  }

  async function createSession(): Promise<ChatSession | null> {
    error.value = ''
    try {
      const session = await apiCreateSession('新对话')
      sessions.value = [session, ...sessions.value]
      currentId.value = session.id
      messages.value = []
      return session
    } catch (err) {
      error.value = errorTextOf(err, '新建会话失败')
      return null
    }
  }

  async function removeSession(sessionId: string): Promise<void> {
    error.value = ''
    try {
      await apiDeleteSession(sessionId)
      sessions.value = sessions.value.filter((session) => session.id !== sessionId)
      if (currentId.value === sessionId) {
        currentId.value = sessions.value[0]?.id ?? ''
        if (currentId.value) {
          await loadMessages(currentId.value)
        } else {
          messages.value = []
        }
      }
    } catch (err) {
      error.value = errorTextOf(err, '删除会话失败')
    }
  }

  /** 首条消息后用它顺便把「新对话」改成取首句的标题 */
  function touchSession(sessionId: string, firstQuestion: string): void {
    sessions.value = sessions.value.map((session) => {
      if (session.id !== sessionId) return session
      return {
        ...session,
        updatedAt: new Date().toISOString(),
        title: session.title === '新对话' ? firstQuestion.slice(0, 20) : session.title,
      }
    })
  }

  /**
   * 真实模式：等待期间先显示「正在输入」，收到首段 SSE 后再创建助手气泡并逐段追加，
   * 这样首次 token 之前先显示「正在输入」，之后则是「逐字长出来」的流式效果。
   */
  async function streamReply(sessionId: string, question: string): Promise<void> {
    // 先不插入空的助手消息：等待首 token 时显示「正在输入」三点，
    // 首段 delta 到达后再创建气泡并切换到流式光标。
    let assistant: ChatMessage | null = null

    const controller = new AbortController()
    abortController = controller
    streaming.value = false

    // 始终操作列表里那条助手消息（切换会话时它会被丢掉，所以要按 id 匹配）
    const current = () => messages.value[messages.value.length - 1]
    const owns = (message: ChatMessage | undefined): message is ChatMessage =>
      !!assistant && !!message && message.id === assistant.id

    const ensureAssistant = (): ChatMessage => {
      if (!assistant) {
        assistant = {
          id: `stream_${Date.now()}`,
          sessionId,
          role: 'assistant',
          content: '',
          createdAt: new Date().toISOString(),
          citations: [],
        }
        messages.value = [...messages.value, assistant]
        streaming.value = true
      }
      return assistant
    }

    try {
      await streamAnswer(
        {
          question,
          sessionId,
          knowledgeBaseId: knowledgeStore.currentId || undefined,
        },
        {
          signal: controller.signal,
          onDelta: (delta) => {
            if (!delta) return
            ensureAssistant()
            // 必须改 messages 里的响应式代理，不能改 ensureAssistant 返回的原始对象，
            // 否则 Vue 收不到更新，会在结束时才一次性渲染。
            const message = current()
            if (owns(message)) message.content += delta
          },
          onCitations: (citations) => {
            ensureAssistant()
            const message = current()
            if (!owns(message)) return
            message.citations = citations.map((cite) => ({
              id: cite.id,
              title: cite.fileName,
              chunkNo: cite.chunkNo,
              score: cite.score,
              similarity: cite.similarity,
              scoreType: cite.scoreType,
            }))
          },
          onDone: () => {
            const message = current()
            if (!owns(message)) return
            if (!message.content.trim()) {
              message.content = '（本次没有生成内容，请换个问法再试）'
            }
          },
        },
      )
    } catch (err) {
      const message = current()
      if (isAbortError(err)) {
        // 用户点了「停止生成」：保留已生成的部分，空回答就整条移除
        if (assistant && owns(message) && !message.content.trim()) {
          messages.value = messages.value.filter((item) => item.id !== assistant!.id)
        }
        return
      }
      if (assistant && owns(message) && !message.content.trim()) {
        messages.value = messages.value.filter((item) => item.id !== assistant!.id)
      }
      error.value = errorTextOf(err, '发送失败，请稍后重试')
    } finally {
      streaming.value = false
      abortController = null
    }
  }

  /** 「停止生成」：中断当前流式请求，已生成的内容保留 */
  function stopGenerating(): void {
    abortController?.abort()
    abortController = null
    streaming.value = false
  }

  async function send(content: string): Promise<void> {
    const text = content.trim()
    if (!text || sending.value) return

    if (!currentId.value) {
      const created = await createSession()
      if (!created) return
    }
    const sessionId = currentId.value

    // 先乐观插入用户消息，界面立刻有反馈
    const optimistic: ChatMessage = {
      id: `local_${Date.now()}`,
      sessionId,
      role: 'user',
      content: text,
      createdAt: new Date().toISOString(),
    }
    messages.value = [...messages.value, optimistic]
    touchSession(sessionId, text)
    sending.value = true
    error.value = ''

    try {
      await streamReply(sessionId, text)
    } catch (err) {
      error.value = errorTextOf(err, '发送失败，请稍后重试')
    } finally {
      sending.value = false
      streaming.value = false
      abortController = null
    }
  }

  return {
    sessions,
    messages,
    currentId,
    loadingSessions,
    loadingMessages,
    sending,
    error,
    currentSession,
    hasMessages,
    groupedSessions,
    loadSessions,
    selectSession,
    createSession,
    removeSession,
    send,
    stopGenerating,
    streaming,
  }
})
