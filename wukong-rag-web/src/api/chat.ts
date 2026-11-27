/**
 * 智能助手流式问答（SSE）
 *
 * 后端：`POST /api/chart`，请求体 `{ question, department_id, session_id, knowledge_base_id }`，
 * 请求头带 `token`（复用 http.ts 的 token 解析优先级）。
 *
 * 响应按 SSE 逐行下发，形如：
 *   data: {"type":"delta","content":"产品白皮书"}
 *   data: {"type":"delta","content":"里提到的核心能力有："}
 *   data: {"type":"citations","citations":[{"file_name":"产品白皮书 v2.pdf","chunk_index":12,"score":0.92}]}
 *   data: [DONE]
 *
 * 这里刻意不依赖 axios：axios 的 `responseType: 'stream'` 在浏览器里拿不到，
 * 只有 fetch + ReadableStream 才能边收边渲染。token 仍复用 http.ts 的解析逻辑，
 * 保证「环境变量 > localStorage > dev-token」的优先级不会漂移。
 */
import { resolveToken } from './http'

/** 与 axios 实例的 baseURL 保持一致 */
export const API_BASE = '/api'

/** 流式问答端点（注意后端拼写就是 /chart） */
export const CHAT_STREAM_ENDPOINT = '/chart'

/** 缺少部门参数时的兜底部门 */
export const DEFAULT_DEPARTMENT_ID = 'dept_wukong'

/** 命中片段：文件名 / 切片号 / 相似度 */
export interface StreamCitation {
  id: string
  fileName: string
  chunkNo?: number
  /** 排序分（RRF 或精排分），不直接当相似度展示 */
  score: number
  /** 真正的语义相似度：BGE + Milvus COSINE，0~1 */
  similarity?: number
  /** cosine | rerank | fusion */
  scoreType?: 'cosine' | 'rerank' | 'fusion'
}

export interface StreamAnswerParams {
  question: string
  sessionId?: string
  departmentId?: string
  /** 选中的知识库；为空表示全部知识库 */
  knowledgeBaseId?: string
}

export interface StreamAnswerHandlers {
  /** 每收到一段增量文本就回调一次 */
  onDelta?: (text: string) => void
  /** 收到引用来源（可能在一段回答之后、也可能随 [DONE] 之前） */
  onCitations?: (citations: StreamCitation[]) => void
  /** 流正常结束 */
  onDone?: (meta: { sessionId?: string; stopped?: boolean }) => void
  /** 中止信号（「停止生成」按钮） */
  signal?: AbortSignal
}

const toText = (value: unknown): string => (typeof value === 'string' ? value : '')

const toNumber = (value: unknown): number | undefined => {
  if (typeof value === 'number' && Number.isFinite(value)) return value
  if (typeof value === 'string' && value.trim() !== '') {
    const parsed = Number(value)
    if (Number.isFinite(parsed)) return parsed
  }
  return undefined
}

/**
 * 把后端可能返回的引用字段（file_name / filename / title + chunk_index / chunk_no + score / similarity）
 * 统一成 StreamCitation，避免视图层做字段兼容。
 */
export function normalizeCitations(raw: unknown): StreamCitation[] {
  if (!Array.isArray(raw)) return []
  return raw
    .map((item, index): StreamCitation | null => {
      if (!item || typeof item !== 'object') return null
      const record = item as Record<string, unknown>
      const fileName =
        toText(record.file_name ?? record.fileName) ||
        toText(record.filename) ||
        toText(record.title) ||
        toText(record.name)
      if (!fileName) return null
      const chunkNo =
        toNumber(record.chunk_index) ?? toNumber(record.chunk_no) ?? toNumber(record.chunk_index_no)
      const score = toNumber(record.score) ?? 0
      const similarity = toNumber(record.similarity) ?? toNumber(record.dense_score)
      const rawType = toText(record.scoreType)
      const scoreType =
        rawType === 'rerank' || rawType === 'cosine' || rawType === 'fusion'
          ? rawType
          : similarity !== undefined && similarity > 0
            ? 'cosine'
            : 'fusion'
      return {
        id: toText(record.id) || `cite_${index}_${fileName}`,
        fileName,
        chunkNo,
        // 后端若给的是 0–100 的分值，归一化到 0–1（只用于分数兜底）
        score: score > 1 ? score / 100 : score,
        similarity: similarity !== undefined ? Math.min(1, Math.max(0, similarity > 1 ? similarity / 100 : similarity)) : undefined,
        scoreType,
      }
    })
    .filter((item): item is StreamCitation => item !== null)
}

/** 从错误响应体里尽量抽出可读文案，抽不到再退回状态码 */
async function readErrorText(response: Response): Promise<string> {
  const fallback = `请求失败（HTTP ${response.status}）`
  try {
    const text = await response.text()
    if (!text) return fallback
    const data: unknown = JSON.parse(text)
    if (typeof data === 'string') return data
    if (data && typeof data === 'object') {
      const record = data as Record<string, unknown>
      const detail = record.detail ?? record.message ?? record.error
      if (typeof detail === 'string') return detail
      if (Array.isArray(detail)) {
        const messages = detail
          .map((item) => (typeof item === 'string' ? item : toText((item as Record<string, unknown>)?.msg)))
          .filter(Boolean)
        if (messages.length) return messages.join('；')
      }
    }
    return fallback
  } catch {
    return fallback
  }
}

/**
 * 发起一次流式问答，边收边回调。
 *
 * 用法（store 里）：
 * ```ts
 * const controller = new AbortController()
 * await streamAnswer({ question, sessionId }, {
 *   signal: controller.signal,
 *   onDelta: (text) => (message.content += text),
 *   onCitations: (cites) => (message.citations = cites),
 * })
 * ```
 * 调用方捕获 `AbortError` 表示用户点了「停止生成」。
 */
export async function streamAnswer(
  params: StreamAnswerParams,
  handlers: StreamAnswerHandlers = {},
): Promise<void> {
  const response = await fetch(`${API_BASE}${CHAT_STREAM_ENDPOINT}`, {
    method: 'POST',
    headers: {
      'Content-Type': 'application/json',
      token: resolveToken(),
    },
    body: JSON.stringify({
      question: params.question,
      department_id: params.departmentId ?? DEFAULT_DEPARTMENT_ID,
      session_id: params.sessionId ?? '',
      knowledge_base_id: params.knowledgeBaseId || '',
    }),
    signal: handlers.signal,
  })

  if (!response.ok) {
    throw new Error(await readErrorText(response))
  }

  // 后端可能因为网关/降级直接返回整包 JSON，这里做一次兼容
  const contentType = response.headers.get('content-type') ?? ''
  if (contentType.includes('application/json')) {
    const data: unknown = await response.json()
    const record = (data && typeof data === 'object' ? data : {}) as Record<string, unknown>
    const answer = toText(record.answer ?? record.content ?? record.message)
    if (answer) handlers.onDelta?.(answer)
    const citations = normalizeCitations(record.citations ?? record.references ?? record.sources)
    if (citations.length) handlers.onCitations?.(citations)
    handlers.onDone?.({ sessionId: toText(record.session_id) })
    return
  }

  if (!response.body) {
    throw new Error('当前环境不支持流式响应（response.body 为空）')
  }

  const reader = response.body.getReader()
  const decoder = new TextDecoder('utf-8')
  let buffer = ''
  let finished = false
  let sessionId = ''

  /** 处理一行 SSE：只认 `data:` 前缀，兼容 `[DONE]` 与各类事件名 */
  const handleLine = (line: string): void => {
    if (finished) return
    const trimmed = line.replace(/\r$/, '')
    if (!trimmed || trimmed.startsWith(':') || !trimmed.startsWith('data:')) return

    const payload = trimmed.slice(5).trim()
    if (!payload) return
    if (payload === '[DONE]') {
      finished = true
      return
    }

    let data: unknown
    try {
      data = JSON.parse(payload)
    } catch {
      // 不是 JSON 就当成纯文本增量
      handlers.onDelta?.(payload)
      return
    }

    if (typeof data === 'string') {
      handlers.onDelta?.(data)
      return
    }
    if (!data || typeof data !== 'object') return

    const record = data as Record<string, unknown>
    const type = toText(record.type ?? record.event)

    if (type === 'done' || type === 'end') {
      sessionId = toText(record.session_id) || sessionId
      finished = true
      return
    }
    if (type === 'error') {
      throw new Error(toText(record.message) || '服务端返回了错误，请稍后重试')
    }

    const citations = normalizeCitations(record.citations ?? record.references ?? record.sources)
    if (citations.length) handlers.onCitations?.(citations)

    const delta =
      toText(record.delta) ||
      toText(record.content) ||
      toText(record.text) ||
      toText(record.answer) ||
      toText(record.token)
    if (delta) handlers.onDelta?.(delta)

    sessionId = toText(record.session_id) || sessionId
  }

  try {
    while (!finished) {
      const { value, done } = await reader.read()
      if (done) break
      buffer += decoder.decode(value, { stream: true })

      let newline = buffer.indexOf('\n')
      while (newline >= 0 && !finished) {
        handleLine(buffer.slice(0, newline))
        buffer = buffer.slice(newline + 1)
        newline = buffer.indexOf('\n')
      }
    }

    // 最后一行可能没有换行符
    if (!finished && buffer.trim()) handleLine(buffer)
  } finally {
    // 提前结束（[DONE] / 错误 / 中止）时主动释放连接
    try {
      await reader.cancel()
    } catch {
      /* 已关闭时 cancel 会抛，忽略 */
    }
  }

  handlers.onDone?.({ sessionId })
}
