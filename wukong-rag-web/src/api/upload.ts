import http from '@/api/http'

/** 后端上传接口：最终请求 POST /api/upload（baseURL=/api + 本路径） */
export const UPLOAD_ENDPOINT = '/upload'
/** 知识库列表接口（真实模式使用） */
export const KB_ENDPOINT = '/knowledge-bases'
/** 单文件体积上限：50 MB，后端会再次校验 */
export const MAX_FILE_SIZE = 50 * 1024 * 1024
/** 允许的扩展名（小写、不带点） */
export const ALLOWED_EXTENSIONS = ['pdf', 'txt', 'md', 'docx', 'xlsx', 'xls'] as const
export type AllowedExtension = (typeof ALLOWED_EXTENSIONS)[number]
/** 直接喂给 el-upload 的 accept 属性 */
export const ACCEPT = ALLOWED_EXTENSIONS.map((ext) => `.${ext}`).join(',')

/**
 * 文档密级（与后端 `app/core/access.py` 的 4 档一致）。
 * 后端默认会按「扩展名 / 文件名 / 部门」自动判定，这里允许上传者显式指定。
 */
export const SECURITY_LEVELS = [
  { value: 'public', label: '公开', desc: '公开文档：同部门可见' },
  { value: 'internal', label: '内部', desc: '内部文档（默认）：同部门可见' },
  { value: 'confidential', label: '机密', desc: '部门级：需要指定归属部门' },
  { value: 'regulation', label: '法规', desc: '公司核心级：本部门最高密级' },
] as const

export type SecurityLevel = (typeof SECURITY_LEVELS)[number]['value']

/** 默认密级：与后端 classify_security_level 的兜底值一致 */
export const DEFAULT_SECURITY_LEVEL: SecurityLevel = 'internal'

/** 密级 → 中文名 */
export const SECURITY_LABELS: Record<SecurityLevel, string> = {
  public: '公开',
  internal: '内部',
  confidential: '机密',
  regulation: '法规',
}

/** 容错：后端可能给空值或未知值，统一落到「内部」 */
export function normalizeSecurityLevel(value: unknown): SecurityLevel {
  const level = typeof value === 'string' ? value.trim().toLowerCase() : ''
  return (SECURITY_LEVELS.find((item) => item.value === level)?.value ?? DEFAULT_SECURITY_LEVEL) as SecurityLevel
}

export function securityLabelOf(value: unknown): string {
  return SECURITY_LABELS[normalizeSecurityLevel(value)]
}

export function getExtension(name: string): string {
  const index = name.lastIndexOf('.')
  return index >= 0 ? name.slice(index + 1).toLowerCase() : ''
}

export function formatSize(bytes: number): string {
  if (bytes < 1024) return `${bytes} B`
  if (bytes < 1024 * 1024) return `${(bytes / 1024).toFixed(1)} KB`
  return `${(bytes / 1024 / 1024).toFixed(2)} MB`
}

/** 扩展名 → 文件图标（上传列表与资料列表共用） */
const FILE_ICONS: Record<string, string> = {
  pdf: 'mdi:file-pdf-box',
  docx: 'mdi:file-word-box',
  doc: 'mdi:file-word-box',
  xlsx: 'mdi:file-excel-box',
  xls: 'mdi:file-excel-box',
  md: 'mdi:language-markdown',
  txt: 'mdi:file-document-outline',
  csv: 'mdi:file-delimited-outline',
}

export function fileIconFor(name: string): string {
  return FILE_ICONS[getExtension(name)] ?? 'mdi:file-outline'
}

/** 单个文件的校验结果 */
export interface FileRejection {
  file: File
  reason: string
}

/**
 * 上传前的客户端校验：扩展名白名单 + 体积上限 + 空文件。
 * 注意这只是一层体验优化，真正的可信校验必须在后端做。
 */
export function validateFiles(files: File[]): { accepted: File[]; rejected: FileRejection[] } {
  const accepted: File[] = []
  const rejected: FileRejection[] = []

  for (const file of files) {
    const extension = getExtension(file.name)
    if (!ALLOWED_EXTENSIONS.includes(extension as AllowedExtension)) {
      rejected.push({
        file,
        reason: `不支持的格式「${extension ? `.${extension}` : '无扩展名'}」，仅支持 ${ALLOWED_EXTENSIONS.join(' / ')}`,
      })
    } else if (file.size === 0) {
      rejected.push({ file, reason: '文件内容为空' })
    } else if (file.size > MAX_FILE_SIZE) {
      rejected.push({ file, reason: `超出 ${formatSize(MAX_FILE_SIZE)} 的单文件上限` })
    } else {
      accepted.push(file)
    }
  }

  return { accepted, rejected }
}

export interface KnowledgeBase {
  id: string
  name: string
  description?: string
  department_id?: string
  doc_count?: number
  /** 知识库内文档总字节数（后端 /knowledge-bases 返回） */
  size?: number
  created_at?: string
  updated_at?: string
}

/** 新建知识库请求 */
export interface KnowledgeBaseCreate {
  name: string
  description?: string
  department_id?: string
}

/** 修改知识库请求（只传需要修改的字段） */
export interface KnowledgeBaseUpdate {
  name?: string
  description?: string
}

/** 兼容后端可能返回的 snake_case / camelCase 字段 */
function normalizeKnowledgeBase(raw: unknown): KnowledgeBase | null {
  if (!raw || typeof raw !== 'object') return null
  const item = raw as Record<string, unknown>
  if (typeof item.id !== 'string' || typeof item.name !== 'string') return null
  return {
    id: item.id,
    name: item.name,
    description: typeof item.description === 'string' ? item.description : '',
    department_id:
      typeof item.department_id === 'string'
        ? item.department_id
        : typeof item.departmentId === 'string'
          ? item.departmentId
          : undefined,
    doc_count:
      typeof item.doc_count === 'number'
        ? item.doc_count
        : typeof item.docCount === 'number'
          ? item.docCount
          : 0,
    size: typeof item.size === 'number' ? item.size : 0,
    created_at:
      typeof item.created_at === 'string'
        ? item.created_at
        : typeof item.createdAt === 'string'
          ? item.createdAt
          : undefined,
    updated_at:
      typeof item.updated_at === 'string'
        ? item.updated_at
        : typeof item.updatedAt === 'string'
          ? item.updatedAt
          : undefined,
  }
}

/** 拉取知识库列表：GET /api/knowledge-bases */
export async function fetchKnowledgeBases(): Promise<KnowledgeBase[]> {
  const { data } = await http.get<unknown>(KB_ENDPOINT)
  const record = data && typeof data === 'object' ? (data as Record<string, unknown>) : {}
  const list: unknown[] = Array.isArray(data) ? data : Array.isArray(record.items) ? record.items : []
  return list
    .map((item) => normalizeKnowledgeBase(item))
    .filter((item): item is KnowledgeBase => item !== null)
}

/** 新建知识库：POST /api/knowledge-bases */
export async function createKnowledgeBase(payload: KnowledgeBaseCreate): Promise<KnowledgeBase> {
  const name = payload.name.trim()
  if (!name) throw new Error('知识库名称不能为空')

  const { data } = await http.post<unknown>(KB_ENDPOINT, {
    name,
    description: payload.description?.trim() ?? '',
    department_id: payload.department_id ?? 'dept_wukong',
  })
  const knowledgeBase = normalizeKnowledgeBase(data)
  if (!knowledgeBase) throw new Error('后端未返回有效的知识库信息')
  return knowledgeBase
}

/** 修改知识库：PATCH /api/knowledge-bases/{id} */
export async function updateKnowledgeBase(
  knowledgeBaseId: string,
  payload: KnowledgeBaseUpdate,
): Promise<KnowledgeBase> {
  const { data } = await http.patch<unknown>(
    `${KB_ENDPOINT}/${encodeURIComponent(knowledgeBaseId)}`,
    payload,
  )
  const knowledgeBase = normalizeKnowledgeBase(data)
  if (!knowledgeBase) throw new Error('后端未返回有效的知识库信息')
  return knowledgeBase
}

/** 删除知识库：DELETE /api/knowledge-bases/{id} */
export async function deleteKnowledgeBase(knowledgeBaseId: string): Promise<void> {
  await http.delete(`${KB_ENDPOINT}/${encodeURIComponent(knowledgeBaseId)}`)
}

/** 知识库内已入库的文档（资料管理页展开知识库时使用） */
export interface KnowledgeBaseDocument {
  id: string
  name: string
  ext: string
  size: number
  chunks: number
  status?: string
  knowledge_base_id?: string
  knowledge_base_name?: string
  department_id?: string
  /** 密级：public / internal / confidential / regulation */
  security_level?: string
  updated_at?: string
}

/** 拉取某个知识库下的文档；资料管理页展开卡片时调用 */
export async function fetchKnowledgeBaseDocuments(
  knowledgeBaseId: string,
): Promise<KnowledgeBaseDocument[]> {
  const { data } = await http.get<unknown>(
    `${KB_ENDPOINT}/${encodeURIComponent(knowledgeBaseId)}/documents`,
  )
  const record = data && typeof data === 'object' ? (data as Record<string, unknown>) : {}
  const list: unknown[] = Array.isArray(data) ? data : Array.isArray(record.items) ? record.items : []

  return list
    .filter((entry): entry is Record<string, unknown> => !!entry && typeof entry === 'object')
    .map((item) => ({
      id: typeof item.id === 'string' ? item.id : '',
      name: typeof item.name === 'string' ? item.name : '未命名文件',
      ext: typeof item.ext === 'string' ? item.ext : '',
      size: typeof item.size === 'number' ? item.size : 0,
      chunks: typeof item.chunks === 'number' ? item.chunks : 0,
      status: typeof item.status === 'string' ? item.status : undefined,
      knowledge_base_id:
        typeof item.knowledge_base_id === 'string' ? item.knowledge_base_id : undefined,
      knowledge_base_name:
        typeof item.knowledge_base_name === 'string' ? item.knowledge_base_name : undefined,
      department_id: typeof item.department_id === 'string' ? item.department_id : undefined,
      security_level:
        typeof item.security_level === 'string'
          ? item.security_level
          : typeof item.securityLevel === 'string'
            ? item.securityLevel
            : undefined,
      updated_at:
        typeof item.updated_at === 'string'
          ? item.updated_at
          : typeof item.updatedAt === 'string'
            ? item.updatedAt
            : undefined,
    }))
    .filter((item) => item.id)
}

export interface UploadFileResult {
  file_name: string
  status: 'success' | 'failed'
  message?: string
  chunks?: number
}

export interface UploadSummary {
  total: number
  succeeded: number
  failed: number
  results: UploadFileResult[]
}

/**
 * 进度回调。
 * 后端一次请求上传多个文件时，浏览器只能给出「整个表单」的字节进度，
 * 所以 perFile 是按各文件字节区间估算出来的（教学示例足够，且单调递增）。
 */
export interface UploadProgress {
  /** 整体 0-100 */
  percent: number
  /** 与传入 files 顺序一致，每项 0-100 */
  perFile: number[]
}

export interface UploadOptions {
  onProgress?: (progress: UploadProgress) => void
  /** 显式指定密级；不传则由后端按规则自动判定 */
  securityLevel?: SecurityLevel
  /** 密级为 confidential 时必须指定的归属部门 ID */
  departmentId?: string
}

interface ByteRange {
  start: number
  size: number
}

function buildByteRanges(files: File[]): { ranges: ByteRange[]; total: number } {
  let offset = 0
  const ranges = files.map((file) => {
    const range = { start: offset, size: file.size }
    offset += file.size
    return range
  })
  return { ranges, total: offset || 1 }
}

function estimatePerFile(ranges: ByteRange[], loaded: number): number[] {
  return ranges.map(({ start, size }) => {
    if (size <= 0) return 100
    const sent = Math.min(Math.max(loaded - start, 0), size)
    return Math.round((sent / size) * 100)
  })
}

/** 把后端返回（格式可能略有差异）整理成每个文件一条结果 */
function normalizeSummary(raw: unknown, files: File[]): UploadSummary {
  const record = raw && typeof raw === 'object' ? (raw as Record<string, unknown>) : {}
  const list: unknown[] = Array.isArray(record.results) ? record.results : Array.isArray(raw) ? raw : []

  const results: UploadFileResult[] = files.map((file) => {
    const matched = list.find((entry) => {
      if (!entry || typeof entry !== 'object') return false
      const item = entry as Record<string, unknown>
      const name = item.file_name ?? item.filename
      return typeof name === 'string' && (name === file.name || name.endsWith(`/${file.name}`))
    })

    if (!matched || typeof matched !== 'object') {
      // 后端没给明细，但从 HTTP 2xx 返回，按成功论
      return { file_name: file.name, status: 'success' }
    }

    const item = matched as Record<string, unknown>
    const failed = item.status === 'failed' || item.success === false
    return {
      file_name: file.name,
      status: failed ? 'failed' : 'success',
      message: typeof item.message === 'string' ? item.message : undefined,
      chunks: typeof item.chunks === 'number' ? item.chunks : undefined,
    }
  })

  const succeeded = results.filter((item) => item.status === 'success').length
  return { total: files.length, succeeded, failed: files.length - succeeded, results }
}

/** 上传：一次 POST /api/upload，FormData 里 files 放多个文件 */
async function realUpload(
  files: File[],
  knowledgeBase: KnowledgeBase,
  options: UploadOptions,
): Promise<UploadSummary> {
  const { onProgress } = options
  const formData = new FormData()
  files.forEach((file) => formData.append('files', file))
  formData.append('knowledge_base', knowledgeBase.id)
  formData.append('knowledge_base_name', knowledgeBase.name)
  formData.append('department_id', options.departmentId ?? knowledgeBase.department_id ?? 'dept_wukong')
  // 显式密级：不传就由后端按「扩展名 / 文件名 / 部门」自动判定
  if (options.securityLevel) {
    formData.append('security_level', options.securityLevel)
  }
  // 机密级必须落到具体部门，缺失时拦在请求前，避免后端静默按默认部门归类
  if (options.securityLevel === 'confidential' && !options.departmentId) {
    throw new Error('选择「机密」密级时必须指定归属部门')
  }

  const { ranges, total } = buildByteRanges(files)

  const { data } = await http.post<UploadSummary>(UPLOAD_ENDPOINT, formData, {
    // 显式声明 multipart：否则实例默认的 application/json 会让 axios 把 FormData 序列化成 JSON
    headers: { 'Content-Type': 'multipart/form-data' },
    onUploadProgress: (event) => {
      const loaded = event.loaded ?? 0
      const eventTotal = event.total && event.total > 0 ? event.total : total
      onProgress?.({
        percent: Math.min(100, Math.round((loaded / eventTotal) * 100)),
        perFile: estimatePerFile(ranges, loaded),
      })
    },
  })

  return normalizeSummary(data, files)
}

/** 上传一组文件到指定知识库。 */
export async function uploadFiles(
  files: File[],
  knowledgeBase: KnowledgeBase,
  options: UploadOptions = {},
): Promise<UploadSummary> {
  if (!files.length) throw new Error('请先选择要上传的文件')
  if (!knowledgeBase?.id) throw new Error('请先选择目标知识库')
  return realUpload(files, knowledgeBase, options)
}
