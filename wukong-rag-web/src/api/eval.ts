/**
 * 问答评测接口封装
 *
 * 一个评测集（EvalDataset）下挂若干「问题 + 期望答案」用例；
 * 对某个评测集「运行评测」会生成一次运行记录（EvalRun），带召回命中率、引用有效率与平均耗时。
 * 所有数据来自后端，运行评测为异步任务，前端轮询运行记录。
 */
import http from './http'

export const EVAL_ENDPOINT = '/eval/sets'
export const RUNS_ENDPOINT = '/eval/runs'

/** 通过线：得分 ≥ 0.6 记为通过 */
export const PASS_SCORE = 0.6

export type EvalRunStatus = 'running' | 'stopping' | 'completed' | 'stopped' | 'failed'

export interface EvalCase {
  id: string
  question: string
  expected: string
}

export interface EvalDataset {
  id: string
  name: string
  description: string
  cases: EvalCase[]
  /** ISO 时间 */
  updatedAt: string
}

export interface EvalResult {
  id: string
  question: string
  expected: string
  /** 被测系统实际回答 */
  answer: string
  /** 0 ~ 1 */
  score: number
  passed: boolean
  /** 关键词覆盖率 0 ~ 1（旧运行记录可能没有） */
  keywordCoverage?: number
  /** 期望答案是否完整出现在实际回答中：0 / 1（旧运行记录可能没有） */
  answerMatch?: number
  /** 文字相似度 0 ~ 1（旧运行记录可能没有） */
  textSimilarity?: number
  /** 是否召回到正确切片 */
  recall: boolean
  /** 引用是否有效 */
  citationOk: boolean
  /** 单题耗时（毫秒） */
  latencyMs: number
}

export interface EvalRun {
  id: string
  datasetId: string
  datasetName: string
  status: EvalRunStatus
  startedAt: string
  finishedAt?: string
  /** 用例总数 */
  total: number
  /** 已完成题数（运行中会持续增加） */
  processed: number
  /** 通过数 */
  passed: number
  /** 平均分 0 ~ 1 */
  avgScore: number
  /** 召回命中率 0 ~ 1 */
  recallRate: number
  /** 引用有效率 0 ~ 1 */
  citationRate: number
  /** 平均耗时（毫秒） */
  avgLatencyMs: number
  results: EvalResult[]
  error?: string | null
}

export interface DatasetPayload {
  name: string
  description: string
}

export interface CasePayload {
  question: string
  expected: string
}

export interface RunQuery {
  datasetId?: string
  page?: number
  pageSize?: number
}

export interface RunPage {
  total: number
  items: EvalRun[]
}

export const EVAL_STATUS_META: Record<
  EvalRunStatus,
  { label: string; type: 'warning' | 'success' | 'danger'; tone: 'running' | 'stopping' | 'completed' | 'stopped' | 'failed' }
> = {
  running: { label: '运行中', type: 'warning', tone: 'running' },
  stopping: { label: '停止中', type: 'warning', tone: 'stopping' },
  completed: { label: '已完成', type: 'success', tone: 'completed' },
  stopped: { label: '已停止', type: 'danger', tone: 'stopped' },
  failed: { label: '失败', type: 'danger', tone: 'failed' },
}

export async function getDatasets(): Promise<EvalDataset[]> {
  const { data } = await http.get<EvalDataset[]>(EVAL_ENDPOINT)
  return data
}

export async function createDataset(payload: DatasetPayload): Promise<EvalDataset> {
  const { data } = await http.post<EvalDataset>(EVAL_ENDPOINT, payload)
  return data
}

export async function updateDataset(id: string, payload: DatasetPayload): Promise<EvalDataset> {
  const { data } = await http.put<EvalDataset>(`${EVAL_ENDPOINT}/${id}`, payload)
  return data
}

export async function deleteDataset(id: string): Promise<{ deleted: boolean }> {
  const { data } = await http.delete<{ deleted: boolean }>(`${EVAL_ENDPOINT}/${id}`)
  return data
}

/** 给评测集追加一条用例 */
export async function addCase(datasetId: string, payload: CasePayload): Promise<EvalDataset> {
  const { data } = await http.post<EvalDataset>(`${EVAL_ENDPOINT}/${datasetId}/cases`, payload)
  return data
}

/** 删除评测集里的一条用例 */
export async function removeCase(datasetId: string, caseId: string): Promise<EvalDataset> {
  const { data } = await http.delete<EvalDataset>(
    `${EVAL_ENDPOINT}/${datasetId}/cases/${caseId}`,
  )
  return data
}

export async function getRuns(query: RunQuery = {}): Promise<RunPage> {
  const { data } = await http.get<RunPage>(RUNS_ENDPOINT, {
    params: {
      dataset_id: query.datasetId || undefined,
      page: query.page ?? 1,
      page_size: query.pageSize ?? 20,
    },
  })
  return data
}

export async function getRun(runId: string): Promise<EvalRun> {
  const { data } = await http.get<EvalRun>(`${RUNS_ENDPOINT}/${runId}`)
  return data
}

/** 发起一次评测，后端异步执行；返回 status=running 的运行记录。 */
export async function runEval(datasetId: string): Promise<EvalRun> {
  const { data } = await http.post<EvalRun>(`${EVAL_ENDPOINT}/${datasetId}/runs`)
  return data
}

/** 停止正在运行的评测；当前题目跑完后保存已完成结果。 */
export async function stopEval(runId: string): Promise<EvalRun> {
  const { data } = await http.post<EvalRun>(`${RUNS_ENDPOINT}/${runId}/stop`)
  return data
}
