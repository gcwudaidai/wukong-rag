import type { AxiosResponse } from 'axios'

import http from './http'

/**
 * 文档 / 知识库文档接口（固定走真实后端，baseURL = /api）：
 *   GET    /knowledge-bases                       -> KnowledgeBase[]
 *   GET    /knowledge-bases/{id}/documents        -> 文档列表
 *   GET    /files/{docId}                         -> FileMeta
 *   GET    /files/{docId}/chunks?page&page_size    -> ChunkPage
 *   GET    /files/{docId}/content                 -> FileContent
 *   POST   /files/delete   { ids }                -> { deleted: string[] }
 *   POST   /files/{docId}/move { folder_id }      -> KnowledgeBase
 */

export const FILES_ENDPOINT = '/files'

export type FileKind = 'pdf' | 'docx' | 'xlsx' | 'md' | 'txt' | 'csv' | 'other'
export type FileStatus = 'success' | 'processing' | 'failed'

export interface FolderSummary {
  id: string
  name: string
  description: string
  fileCount: number
  size: number
  updatedAt: string
  /** file = 文件知识库，qa = 问答对数据集 */
  kind: 'file' | 'qa'
}

export interface FileItem {
  id: string
  folderId: string
  name: string
  ext: string
  size: number
  chunks: number
  status?: FileStatus
  /** 密级：public / internal / confidential / regulation（后端 /knowledge-bases/{id}/documents 返回） */
  securityLevel?: string
  updatedAt: string
}

export interface FileMeta extends FileItem {
  folderName: string
  status: FileStatus
  uploadedAt: string
  pages: number
  tokens: number
  hash: string
}

export interface ChunkItem {
  /** 从 1 开始 */
  index: number
  /** 切片所属小节标题（可选，后端未返回时前端从 content 的【标题】前缀解析） */
  title?: string
  content: string
  tokens: number
  page: number
}

export interface ChunkPage {
  total: number
  page: number
  pageSize: number
  items: ChunkItem[]
}

export interface FileContent {
  type: 'markdown' | 'text' | 'unsupported'
  content: string
  /** 预览是否被截断（大文件只给前若干字符） */
  truncated: boolean
}

export const FILE_STATUS_META: Record<FileStatus, { label: string; type: 'success' | 'warning' | 'danger' }> = {
  success: { label: '已入库', type: 'success' },
  processing: { label: '处理中', type: 'warning' },
  failed: { label: '失败', type: 'danger' },
}

/** 切片的小节标题：优先用后端字段，缺省时从正文的【标题】前缀解析 */
export function chunkTitleOf(chunk: ChunkItem): string {
  if (chunk.title) return chunk.title
  return chunk.content.match(/^【([^】]+)】/)?.[1] ?? ''
}

/** 去掉【标题】前缀后的切片正文 */
export function chunkBodyOf(chunk: ChunkItem): string {
  return chunk.content.replace(/^【[^】]+】/, '').trim()
}

/** 文档类型的中文名 */
export function kindLabel(ext: string): string {
  const map: Record<string, string> = {
    pdf: 'PDF',
    docx: 'Word',
    doc: 'Word',
    xlsx: 'Excel',
    xls: 'Excel',
    md: 'Markdown',
    txt: '文本',
    csv: 'CSV',
  }
  return map[ext.toLowerCase()] ?? '其他'
}

/** 文档元信息 */
export async function getFileMeta(docId: string): Promise<FileMeta> {
  const response: AxiosResponse<FileMeta> = await http.get(`${FILES_ENDPOINT}/${docId}`)
  return response.data
}

/** 切片分页列表 */
export async function getChunks(docId: string, page = 1, pageSize = 6): Promise<ChunkPage> {
  const response: AxiosResponse<ChunkPage> = await http.get(`${FILES_ENDPOINT}/${docId}/chunks`, {
    params: { page, page_size: pageSize },
  })
  return response.data
}

/** 原文预览 */
export async function getContent(docId: string): Promise<FileContent> {
  const response: AxiosResponse<FileContent> = await http.get(`${FILES_ENDPOINT}/${docId}/content`)
  return response.data
}

/** 批量删除文档 */
export async function deleteFiles(ids: string[]): Promise<{ deleted: string[] }> {
  if (!ids.length) throw new Error('请先选择要删除的文档')
  const response: AxiosResponse<{ deleted: string[] }> = await http.post(`${FILES_ENDPOINT}/delete`, { ids })
  return response.data
}

/** 移动文档到另一个知识库 */
export async function moveFile(docId: string, targetFolderId: string): Promise<FolderSummary> {
  const response: AxiosResponse<FolderSummary> = await http.post(`${FILES_ENDPOINT}/${docId}/move`, {
    folder_id: targetFolderId,
  })
  return response.data
}
