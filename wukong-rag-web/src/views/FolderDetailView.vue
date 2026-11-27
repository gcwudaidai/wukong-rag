<script setup lang="ts">
import { computed, onMounted, ref, watch } from 'vue'
import { useRoute, useRouter } from 'vue-router'
import { ElMessage, ElMessageBox } from 'element-plus'
import type { TableInstance } from 'element-plus'
import { Icon } from '@iconify/vue'

import {
  fetchKnowledgeBaseDocuments,
  fetchKnowledgeBases,
  fileIconFor,
  formatSize,
  normalizeSecurityLevel,
  securityLabelOf,
  type KnowledgeBase,
  type KnowledgeBaseDocument,
} from '@/api/upload'
import {
  deleteFiles,
  FILE_STATUS_META,
  kindLabel,
  moveFile,
  type FileItem,
  type FileStatus,
  type FolderSummary,
} from '@/api/files'

defineOptions({ name: 'FolderDetailView' })

const route = useRoute()
const router = useRouter()

const folderId = computed(() => String(route.params.folderId ?? ''))

const folder = ref<FolderSummary | null>(null)
const files = ref<FileItem[]>([])
const loading = ref(false)
const keyword = ref('')
const selection = ref<FileItem[]>([])
const tableRef = ref<TableInstance>()
const actingId = ref('')

const moveVisible = ref(false)
const moving = ref(false)
const moveTarget = ref('')
const moveRow = ref<FileItem | null>(null)
const folderOptions = ref<FolderSummary[]>([])

const hasSelection = computed(() => selection.value.length > 0)
const totalSize = computed(() => files.value.reduce((sum, file) => sum + file.size, 0))
const totalChunks = computed(() => files.value.reduce((sum, file) => sum + file.chunks, 0))

const PAGE_SIZES = [10, 20, 50]
const page = ref(1)
const pageSize = ref(10)
const pagedFiles = computed(() =>
  files.value.slice((page.value - 1) * pageSize.value, page.value * pageSize.value),
)

function formatTime(iso: string): string {
  const date = new Date(iso)
  if (Number.isNaN(date.getTime())) return iso
  const pad = (value: number) => String(value).padStart(2, '0')
  return `${date.getFullYear()}-${pad(date.getMonth() + 1)}-${pad(date.getDate())} ${pad(date.getHours())}:${pad(date.getMinutes())}`
}

function kbToFolder(kb: KnowledgeBase): FolderSummary {
  return {
    id: kb.id,
    name: kb.name,
    description: kb.description ?? '',
    fileCount: kb.doc_count ?? 0,
    size: kb.size ?? 0,
    updatedAt: kb.updated_at ?? '',
    kind: 'file',
  }
}

function normalizeFileStatus(value?: string): FileStatus {
  if (value === 'processing' || value === 'failed') return value
  return 'success'
}

function docToFile(doc: KnowledgeBaseDocument, kbId: string): FileItem {
  return {
    id: doc.id,
    folderId: kbId,
    name: doc.name,
    ext: doc.ext,
    size: doc.size,
    chunks: doc.chunks,
    status: normalizeFileStatus(doc.status),
    securityLevel: doc.security_level,
    updatedAt: doc.updated_at ?? '',
  }
}

function fileStatusMeta(row: FileItem) {
  return FILE_STATUS_META[row.status ?? 'success']
}

/** 密级 → 标签文案与配色（公开绿 / 内部蓝 / 机密橙 / 法规红） */
const SECURITY_TONES: Record<string, 'success' | 'primary' | 'warning' | 'danger'> = {
  public: 'success',
  internal: 'primary',
  confidential: 'warning',
  regulation: 'danger',
}

function securityMeta(row: FileItem) {
  const level = normalizeSecurityLevel(row.securityLevel)
  return { label: securityLabelOf(level), tone: SECURITY_TONES[level] ?? 'primary' }
}

async function loadFolder(): Promise<void> {
  try {
    const list = await fetchKnowledgeBases()
    const kb = list.find((item) => item.id === folderId.value)
    if (!kb) throw new Error('知识库不存在')
    folder.value = kbToFolder(kb)
  } catch {
    folder.value = null
  }
}

async function loadFiles(): Promise<void> {
  loading.value = true
  try {
    const term = keyword.value.trim().toLowerCase()
    const docs = await fetchKnowledgeBaseDocuments(folderId.value)
    files.value = docs
      .filter((doc) => (term ? doc.name.toLowerCase().includes(term) : true))
      .map((doc) => docToFile(doc, folderId.value))
  } catch {
    files.value = []
  } finally {
    loading.value = false
  }
}

async function refresh(): Promise<void> {
  await Promise.all([loadFolder(), loadFiles()])
}

onMounted(() => {
  void refresh()
})

watch(folderId, () => {
  selection.value = []
  keyword.value = ''
  page.value = 1
  void refresh()
})

let keywordTimer: ReturnType<typeof setTimeout> | undefined
watch(keyword, () => {
  if (keywordTimer) clearTimeout(keywordTimer)
  keywordTimer = setTimeout(() => {
    page.value = 1
    void loadFiles()
  }, 260)
})

watch(pageSize, () => {
  page.value = 1
})

// 删除 / 搜索后数据变少，把页码夹回有效范围
watch(
  () => files.value.length,
  (length) => {
    const maxPage = Math.max(1, Math.ceil(length / pageSize.value))
    if (page.value > maxPage) page.value = maxPage
  },
)

function onSelectionChange(rows: FileItem[]): void {
  selection.value = rows
}

function openFile(row: FileItem): void {
  void router.push(`/kb/f/${folderId.value}/d/${row.id}`)
}

function onRowClick(row: FileItem): void {
  openFile(row)
}

async function removeFiles(rows: FileItem[]): Promise<void> {
  if (!rows.length) return
  const names = rows.map((row) => `「${row.name}」`).join('、')
  try {
    await ElMessageBox.confirm(
      `删除后该文档的切片会一并从向量库移除，且不可恢复。确定删除 ${names} 吗？`,
      rows.length > 1 ? '批量删除' : '删除文档',
      { type: 'warning', confirmButtonText: '删除', cancelButtonText: '取消', confirmButtonClass: 'el-button--danger' },
    )
  } catch {
    return
  }
  actingId.value = rows[0].id
  try {
    const { deleted } = await deleteFiles(rows.map((row) => row.id))
    ElMessage.success(`已删除 ${deleted.length} 个文档`)
    tableRef.value?.clearSelection()
    await refresh()
  } catch {
    // 拦截器已提示
  } finally {
    actingId.value = ''
  }
}

function handleDelete(row: FileItem): void {
  void removeFiles([row])
}

function handleBatchDelete(): void {
  void removeFiles([...selection.value])
}

async function openMove(row: FileItem): Promise<void> {
  moveRow.value = row
  moveTarget.value = ''
  moveVisible.value = true
  try {
    const all: FolderSummary[] = (await fetchKnowledgeBases()).map((kb: KnowledgeBase) => kbToFolder(kb))
    folderOptions.value = all.filter((item) => item.id !== folderId.value)
  } catch {
    folderOptions.value = []
  }
}

async function confirmMove(): Promise<void> {
  if (!moveRow.value || !moveTarget.value) {
    ElMessage.warning('请选择目标文件夹')
    return
  }
  moving.value = true
  try {
    await moveFile(moveRow.value.id, moveTarget.value)
    const target = folderOptions.value.find((item) => item.id === moveTarget.value)
    ElMessage.success(`已移动到「${target?.name ?? moveTarget.value}」`)
    moveVisible.value = false
    await refresh()
  } catch {
    // 拦截器已提示
  } finally {
    moving.value = false
  }
}
</script>

<template>
  <section class="folder">
    <el-breadcrumb class="folder__crumb" separator="/">
      <el-breadcrumb-item :to="{ path: '/docs' }">资料管理</el-breadcrumb-item>
      <el-breadcrumb-item>{{ folder?.name ?? folderId }}</el-breadcrumb-item>
    </el-breadcrumb>

    <header class="folder__head">
      <div class="folder__title-wrap">
        <span class="folder__badge">
          <el-icon :size="20"><Icon icon="mdi:folder-open-outline" /></el-icon>
        </span>
        <div>
          <h1 class="folder__title">{{ folder?.name ?? '文件夹' }}</h1>
          <p class="folder__desc">{{ folder?.description ?? '按文件夹组织文档，点击文件名可查看切片与原文。' }}</p>
        </div>
      </div>
      <div class="folder__meta">
        <span><b>{{ files.length }}</b> 个文档</span>
        <span><b>{{ formatSize(totalSize) }}</b> 合计</span>
        <span><b>{{ totalChunks }}</b> 个切片</span>
      </div>
    </header>

    <el-card class="folder__panel" shadow="never">
      <div class="folder__toolbar">
        <el-input
          v-model="keyword"
          class="folder__search"
          placeholder="搜索文档名称"
          clearable
        >
          <template #prefix>
            <el-icon><Icon icon="mdi:magnify" /></el-icon>
          </template>
        </el-input>

        <div class="folder__actions">
          <el-button v-if="hasSelection" type="danger" plain :loading="actingId !== ''" @click="handleBatchDelete">
            删除选中（{{ selection.length }}）
          </el-button>
          <el-button :disabled="loading" @click="refresh">
            <el-icon><Icon icon="mdi:refresh" /></el-icon>
            <span>刷新</span>
          </el-button>
          <el-button type="primary" @click="router.push('/kb')">
            <el-icon><Icon icon="mdi:cloud-upload-outline" /></el-icon>
            <span>上传文档</span>
          </el-button>
        </div>
      </div>

      <el-table
        ref="tableRef"
        v-loading="loading"
        :data="pagedFiles"
        row-key="id"
        class="folder__table"
        @selection-change="onSelectionChange"
        @row-click="onRowClick"
      >
        <el-table-column type="selection" width="46" reserve-selection />
        <el-table-column label="文件名" min-width="250">
          <template #default="{ row }">
            <div class="file-cell">
              <el-icon class="file-cell__icon" :size="18">
                <Icon :icon="fileIconFor(row.name)" />
              </el-icon>
              <div class="file-cell__text">
                <span class="file-cell__name">{{ row.name }}</span>
                <span class="file-cell__hint">点击查看切片与原文</span>
              </div>
            </div>
          </template>
        </el-table-column>
        <el-table-column label="密级" width="96" align="center">
          <template #default="{ row }">
            <el-tag size="small" effect="light" :type="securityMeta(row).tone">
              {{ securityMeta(row).label }}
            </el-tag>
          </template>
        </el-table-column>
        <el-table-column label="格式" width="104">
          <template #default="{ row }">
            <el-tag size="small" effect="plain">{{ kindLabel(row.ext) }}</el-tag>
          </template>
        </el-table-column>
        <el-table-column label="大小" width="104" align="right">
          <template #default="{ row }">{{ formatSize(row.size) }}</template>
        </el-table-column>
        <el-table-column label="切片数" width="96" align="right">
          <template #default="{ row }">{{ row.chunks }}</template>
        </el-table-column>
        <el-table-column label="状态" width="96" align="center">
          <template #default="{ row }">
            <el-tag size="small" effect="light" :type="fileStatusMeta(row).type">
              {{ fileStatusMeta(row).label }}
            </el-tag>
          </template>
        </el-table-column>
        <el-table-column label="时间" width="150">
          <template #default="{ row }">{{ formatTime(row.updatedAt) }}</template>
        </el-table-column>
        <el-table-column label="操作" width="180" align="right">
          <template #default="{ row }">
            <el-button link type="primary" @click.stop="openFile(row)">查看</el-button>
            <el-button link type="primary" @click.stop="openMove(row)">移动</el-button>
            <el-button
              link
              type="danger"
              :loading="actingId === row.id"
              @click.stop="handleDelete(row)"
            >
              删除
            </el-button>
          </template>
        </el-table-column>

        <template #empty>
          <el-empty :description="keyword ? '没有匹配的文档' : '这个文件夹还是空的，去知识入库上传吧'">
            <el-button type="primary" @click="router.push('/kb')">去上传</el-button>
          </el-empty>
        </template>
      </el-table>

      <footer class="folder__pager">
        <el-pagination
          v-model:current-page="page"
          v-model:page-size="pageSize"
          :page-sizes="PAGE_SIZES"
          :total="files.length"
          :hide-on-single-page="false"
          layout="total, sizes, prev, pager, next, jumper"
          background
        />
      </footer>
    </el-card>

    <el-dialog v-model="moveVisible" title="移动到知识库" width="420px">
      <p class="folder__move-tip">将「{{ moveRow?.name }}」移动到：</p>
      <el-select v-model="moveTarget" placeholder="选择目标知识库" style="width: 100%">
        <el-option v-for="item in folderOptions" :key="item.id" :label="item.name" :value="item.id" />
      </el-select>
      <template #footer>
        <el-button @click="moveVisible = false">取消</el-button>
        <el-button type="primary" :loading="moving" @click="confirmMove">确定</el-button>
      </template>
    </el-dialog>
  </section>
</template>

<style scoped lang="scss">
@use '../assets/styles/variables' as *;

.folder {
  max-width: 1080px;
  margin: 0 auto;

  &__crumb {
    margin-bottom: $space-3;
  }

  &__head {
    display: flex;
    align-items: flex-end;
    justify-content: space-between;
    gap: $space-3;
    flex-wrap: wrap;
    margin-bottom: $space-4;
  }

  &__title-wrap {
    display: flex;
    align-items: center;
    gap: $space-3;
  }

  &__badge {
    display: inline-flex;
    align-items: center;
    justify-content: center;
    width: 44px;
    height: 44px;
    border-radius: $radius-md;
    color: $primary;
    background: rgba(79, 70, 229, 0.1);
  }

  &__title {
    margin: 0;
    font-size: 20px;
    font-weight: 600;
    color: $text-primary;
  }

  &__desc {
    margin: 4px 0 0;
    font-size: 12px;
    color: $text-secondary;
  }

  &__meta {
    display: flex;
    gap: $space-4;
    font-size: 12px;
    color: $text-secondary;

    b {
      color: $text-primary;
      font-weight: 600;
      margin-right: 2px;
    }
  }

  &__panel {
    border-radius: $radius-lg;
    border: 1px solid $border-color;
  }

  &__toolbar {
    display: flex;
    align-items: center;
    justify-content: space-between;
    gap: $space-3;
    margin-bottom: $space-3;
  }

  &__search {
    max-width: 280px;
  }

  &__actions {
    display: flex;
    gap: $space-2;
  }

  &__table {
    :deep(.el-table__row) {
      cursor: pointer;
    }
  }

  &__pager {
    display: flex;
    align-items: center;
    justify-content: flex-end;
    flex-wrap: wrap;
    gap: $space-2;
    padding-top: $space-3;
    margin-top: $space-3;
    border-top: 1px solid $border-color;
  }

  &__move-tip {
    margin: 0 0 $space-3;
    font-size: 13px;
    color: $text-secondary;
  }
}

.file-cell {
  display: flex;
  align-items: center;
  gap: $space-2;

  &__icon {
    color: $primary;
    flex: none;
  }

  &__text {
    display: flex;
    flex-direction: column;
    min-width: 0;
  }

  &__name {
    font-size: 13px;
    color: $text-primary;
    overflow: hidden;
    text-overflow: ellipsis;
    white-space: nowrap;
  }

  &__hint {
    font-size: 11px;
    color: $text-secondary;
  }
}

@media (max-width: $bp-sm) {
  .folder__toolbar {
    flex-direction: column;
    align-items: stretch;
  }

  .folder__search {
    max-width: none;
  }
}
</style>
