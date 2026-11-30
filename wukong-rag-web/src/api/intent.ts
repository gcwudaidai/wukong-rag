/**
 * 本地三级意图路由实验台接口。
 *
 * 后端实验台会强制启用意图模块，不受生产 INTENT_ENABLED 开关影响；
 * 页面只负责展示概览、单条分类和固定测试用例。
 */
import http from './http'

export type IntentAction = 'execute' | 'clarify' | 'handoff'
export type IntentSource = 'l1' | 'l2' | 'l3' | 'disabled'

export interface IntentThresholds {
  high_threshold: number
  low_threshold: number
  min_margin: number
  l1_min_confidence: number
}

export interface IntentTopItem {
  intent: string
  name: string
  probability: number
}

export interface IntentDecision {
  question: string
  intent: string | null
  intent_name: string
  confidence: number
  action: IntentAction
  source: IntentSource
  top2: IntentTopItem[]
  matched_rules: string[]
  latency_ms: number
  reason: string
  model_available: boolean
  bypassed: boolean
}

export interface IntentExample {
  id: string
  title: string
  question: string
  expected_intent: string | null
  expected_action: IntentAction
  note: string
}

export interface IntentEvalSummary {
  metrics: {
    total?: number
    execute?: number
    clarify?: number
    handoff?: number
    wrong_execute?: number
    wrong_execute_rate?: number
    execute_coverage?: number
    clarify_rate?: number
    handoff_rate?: number
    l1_coverage?: number
    l2_calls?: number
    l2_call_rate?: number
  }
  latency_ms: {
    l1_p50?: number
    l1_p95?: number
    l1_p99?: number
    l2_p50?: number
    l2_p95?: number
    l2_p99?: number
    end_to_end_p50?: number
    end_to_end_p95?: number
    end_to_end_p99?: number
  }
  thresholds: IntentThresholds
  per_class: Record<
    string,
    { name: string; precision: number; recall: number; f1: number; support: number }
  >
  errors: Array<{
    question: string
    expected: string
    predicted: string
    action: string
    confidence: number
  }>
}

export interface IntentOverview {
  enabled: boolean
  forced_enabled: boolean
  model: {
    path: string
    exists: boolean
    device: string
    timeout_ms: number
  }
  thresholds: IntentThresholds
  dataset: {
    total: number
    class_counts: Record<string, number>
  }
  rules: { total: number }
  eval: IntentEvalSummary | null
  cases: IntentExample[]
}

export interface IntentCaseResult extends IntentExample {
  actual: IntentDecision
  passed: boolean
}

export interface IntentCaseRunResponse {
  total: number
  passed: number
  failed: number
  results: IntentCaseResult[]
}

export async function getIntentOverview(): Promise<IntentOverview> {
  const { data } = await http.get<IntentOverview>('/intent/overview')
  return data
}

export async function classifyIntent(question: string): Promise<IntentDecision> {
  const { data } = await http.post<{ decision: IntentDecision }>('/intent/classify', {
    question,
  })
  return data.decision
}

export async function runIntentCases(): Promise<IntentCaseRunResponse> {
  const { data } = await http.post<IntentCaseRunResponse>('/intent/cases/run', {})
  return data
}

export const INTENT_LABELS: Record<string, string> = {
  product_consult: '产品/售前咨询',
  order_query: '订单/物流查询',
  after_sales: '售后/退换/维修',
  refund: '退款/退货/赔付',
  complaint: '投诉/不满/升级',
  other: '其他/闲聊/无法判断',
}

export const ACTION_META: Record<
  IntentAction,
  { label: string; tone: 'success' | 'warning' | 'danger'; description: string }
> = {
  execute: {
    label: '执行',
    tone: 'success',
    description: '高置信度或 L1 强信号，继续走正常问答/业务链路。',
  },
  clarify: {
    label: '澄清',
    tone: 'warning',
    description: '置信度处于中间档，先向用户确认具体意图，不直接执行。',
  },
  handoff: {
    label: '转人工',
    tone: 'danger',
    description: '低置信度、模型不可用或空问题，交给人工处理。',
  },
}

export const SOURCE_META: Record<
  IntentSource,
  { label: string; description: string }
> = {
  l1: { label: 'L1 关键词', description: '关键词/正则先筛，命中强信号直接短路。' },
  l2: { label: 'L2 本地模型', description: '本地 Qwen2.5-0.5B 分类，取首 token 概率。' },
  l3: { label: 'L3 兜底', description: '按置信度和 top1-top2 间距做三档决策。' },
  disabled: { label: '已旁路', description: '生产开关关闭，未执行意图判断。' },
}
