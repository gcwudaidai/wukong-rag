/**
 * 法务审查接口封装（全部走真实后端，不包含 mock 数据）。
 *
 *   GET    /api/legal/contracts                          -> LegalContract[]
 *   POST   /api/legal/contracts  (multipart file)        -> LegalContract
 *   GET    /api/legal/contracts/{id}                     -> LegalContract
 *   POST   /api/legal/contracts/{id}/patches             -> { contract, patches }
 *   POST   /api/legal/contracts/{id}/export              -> { downloadUrl, fileName }
 *   GET    /api/legal/contracts/{id}/download            -> Blob
 *   POST   /api/legal/knowledge/ingest  (multipart)      -> 入库结果
 */
import http from './http'

export const CONTRACT_ENDPOINT = '/legal/contracts'

export type RiskLevel = 'high' | 'medium' | 'low'

export interface ContractClause {
  id: string
  title: string
  content: string
}

export interface RiskItem {
  id: string
  clauseId: string
  clauseTitle: string
  level: RiskLevel
  title: string
  reason: string
  suggestion: string
  resolved?: boolean
}

export interface LegalContract {
  id: string
  title: string
  partyA: string
  partyB: string
  signDate: string
  clauses: ContractClause[]
  risks: RiskItem[]
  fileName?: string
  createdAt?: string
  updatedAt?: string
}

export interface ContractPatch {
  riskId: string
  clauseId: string
  before: string
  after: string
  appliedAt: string
}

export interface PatchResult {
  contract: LegalContract
  patches: ContractPatch[]
}

export interface ExportResult {
  downloadUrl: string
  fileName: string
}

export interface KnowledgeIngestResult {
  fileName: string
  status: 'success' | 'failed'
  message?: string
  chunks: number
  docId?: string
  knowledgeBaseId: string
}

export const RISK_META: Record<RiskLevel, { label: string; tone: string }> = {
  high: { label: '高风险', tone: 'high' },
  medium: { label: '中风险', tone: 'medium' },
  low: { label: '低风险', tone: 'low' },
}

export const filenameOf = (contract: LegalContract): string => `${contract.title}.docx`

export async function getContracts(): Promise<LegalContract[]> {
  const { data } = await http.get<LegalContract[]>(CONTRACT_ENDPOINT)
  return data
}

export async function getContract(contractId: string): Promise<LegalContract> {
  const { data } = await http.get<LegalContract>(`${CONTRACT_ENDPOINT}/${contractId}`)
  return data
}

export async function uploadContract(file: File): Promise<LegalContract> {
  if (!/\.docx$/i.test(file.name)) {
    throw new Error('仅支持 .docx 格式的合同文件')
  }
  const formData = new FormData()
  formData.append('file', file)
  const { data } = await http.post<LegalContract>(CONTRACT_ENDPOINT, formData, {
    headers: { 'Content-Type': 'multipart/form-data' },
    timeout: 300000,
  })
  return data
}

export async function applyPatches(contractId: string, riskIds?: string[]): Promise<PatchResult> {
  const { data } = await http.post<PatchResult>(`${CONTRACT_ENDPOINT}/${contractId}/patches`, {
    risk_ids: riskIds,
  })
  return data
}

export async function exportContract(contractId: string): Promise<ExportResult> {
  const { data } = await http.post<ExportResult>(`${CONTRACT_ENDPOINT}/${contractId}/export`)
  return data
}

export async function downloadContract(contractId: string): Promise<Blob> {
  const { data } = await http.get(`${CONTRACT_ENDPOINT}/${contractId}/download`, {
    responseType: 'blob',
  })
  return data as Blob
}

export async function ingestLegalKnowledge(file: File): Promise<KnowledgeIngestResult> {
  const formData = new FormData()
  formData.append('file', file)
  const { data } = await http.post<KnowledgeIngestResult>('/legal/knowledge/ingest', formData, {
    headers: { 'Content-Type': 'multipart/form-data' },
    timeout: 300000,
  })
  return data
}
