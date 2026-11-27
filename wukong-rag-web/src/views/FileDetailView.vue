<script setup lang="ts">
import { computed, onMounted, ref, watch } from 'vue'
import { useRoute, useRouter } from 'vue-router'
import { Icon } from '@iconify/vue'
import { ElMessage } from 'element-plus'

import { fileIconFor, formatSize } from '@/api/upload'
import {
  FILE_STATUS_META,
  chunkBodyOf,
  chunkTitleOf,
  getChunks,
  getContent,
  getFileMeta,
  kindLabel,
  type ChunkItem,
  type FileContent,
  type FileMeta,
} from '@/api/files'

defineOptions({ name: 'FileDetailView' })

const route = useRoute()
const router = useRouter()

const folderId = computed(() => String(route.params.folderId ?? ''))
const docId = computed(() => String(route.params.docId ?? ''))

const CHUNK_PAGE_SIZES = [6, 12, 24]
const activeTab = ref<'chunks' | 'content'>('chunks')

const meta = ref<FileMeta | null>(null)
const content = ref<FileContent | null>(null)
const chunks = ref<ChunkItem[]>([])
const chunkTotal = ref(0)
const chunkPage = ref(1)
const chunkPageSize = ref(6)

const loadingMeta = ref(false)
const loadingContent = ref(false)
const loadingChunks = ref(false)
const errorText = ref('')

const statusMeta = computed(() => (meta.value ? FILE_STATUS_META[meta.value.status] : null))

/** 元信息里的「类型」标签配色 */
const extTone = computed(() => {
  const ext = meta.value?.ext ?? ''
  if (ext === 'pdf') return 'pdf'
  if (['docx', 'doc'].includes(ext)) return 'word'
  if (['xlsx', 'xls', 'csv'].includes(ext)) return 'sheet'
  if (ext === 'md') return 'markdown'
  return 'text'
})

function formatDate(iso: string): string {
  const date = new Date(iso)
  if (Number.isNaN(date.getTime())) return iso
  const pad = (value: number) => String(value).padStart(2, '0')
  return `${date.getFullYear()}-${pad(date.getMonth() + 1)}-${pad(date.getDate())}`
}

/** 切片标题：优先用后端字段，缺省时从正文的【标题】前缀解析 */
const chunkTitle = chunkTitleOf
const chunkBody = chunkBodyOf

async function copyMeta(): Promise<void> {
  if (!meta.value) return
  const text = [
    `文件名：${meta.value.name}`,
    `类型：${kindLabel(meta.value.ext)}`,
    `大小：${formatSize(meta.value.size)}`,
    `切片数：${meta.value.chunks}`,
    `上传时间：${formatDate(meta.value.uploadedAt)}`,
  ].join('\n')
  try {
    await navigator.clipboard.writeText(text)
    ElMessage.success('已复制文档信息')
  } catch {
    ElMessage.warning('当前环境不支持自动复制，请手动选择文本')
  }
}

async function loadMeta(): Promise<void> {
  loadingMeta.value = true
  try {
    meta.value = await getFileMeta(docId.value)
  } catch (error) {
    meta.value = null
    errorText.value = error instanceof Error ? error.message : '文档不存在'
  } finally {
    loadingMeta.value = false
  }
}

async function loadContent(): Promise<void> {
  loadingContent.value = true
  try {
    content.value = await getContent(docId.value)
  } catch {
    content.value = null
  } finally {
    loadingContent.value = false
  }
}

async function loadChunks(): Promise<void> {
  loadingChunks.value = true
  try {
    const res = await getChunks(docId.value, chunkPage.value, chunkPageSize.value)
    chunks.value = res.items
    chunkTotal.value = res.total
  } catch {
    chunks.value = []
    chunkTotal.value = 0
  } finally {
    loadingChunks.value = false
  }
}

onMounted(() => {
  void loadMeta()
  void loadContent()
  void loadChunks()
})

watch(docId, () => {
  chunkPage.value = 1
  activeTab.value = 'chunks'
  errorText.value = ''
  void loadMeta()
  void loadContent()
  void loadChunks()
})

watch(chunkPage, () => void loadChunks())

watch(chunkPageSize, () => {
  chunkPage.value = 1
  void loadChunks()
})

// 切换每页条数后切片变少时，把页码夹回有效范围
watch(chunkTotal, (value) => {
  const maxPage = Math.max(1, Math.ceil(value / chunkPageSize.value))
  if (chunkPage.value > maxPage) chunkPage.value = maxPage
})
</script>

<template>
  <section class="file">
    <el-breadcrumb class="file__crumb" separator="/">
      <el-breadcrumb-item :to="{ path: '/docs' }">知识库</el-breadcrumb-item>
      <el-breadcrumb-item :to="{ path: `/kb/f/${folderId}` }">
        {{ meta?.folderName ?? folderId }}
      </el-breadcrumb-item>
      <el-breadcrumb-item>{{ meta?.name ?? docId }}</el-breadcrumb-item>
    </el-breadcrumb>

    <header v-loading="loadingMeta" class="file__head">
      <div class="file__head-main">
        <span class="file__badge" :class="`is-${extTone}`">
          <el-icon :size="18"><Icon :icon="fileIconFor(meta?.name ?? '')" /></el-icon>
        </span>
        <h1 class="file__title">{{ meta?.name ?? '文档详情' }}</h1>
        <span v-if="meta && statusMeta" class="file__status" :class="`is-${meta.status}`">
          {{ statusMeta.label }}
        </span>
      </div>
      <button class="file__back" type="button" @click="router.push(`/kb/f/${folderId}`)">
        <el-icon><Icon icon="mdi:arrow-left" /></el-icon>
        <span>返回文件夹</span>
      </button>
    </header>

    <p v-if="errorText" class="file__error">{{ errorText }}</p>

    <el-card class="file__card" shadow="never">
      <template #header>
        <div class="file__card-head">
          <span class="file__card-title">文档元信息</span>
          <button v-if="meta" class="file__copy" type="button" title="复制文档信息" @click="copyMeta">
            <el-icon :size="15"><Icon icon="mdi:content-copy" /></el-icon>
          </button>
        </div>
      </template>

      <div v-if="meta" class="meta">
        <div class="meta__item">
          <span class="meta__label">文件名</span>
          <span class="meta__value">{{ meta.name }}</span>
        </div>
        <div class="meta__item">
          <span class="meta__label">类型</span>
          <span class="meta__tag" :class="`is-${extTone}`">{{ kindLabel(meta.ext) }}</span>
        </div>
        <div class="meta__item">
          <span class="meta__label">大小</span>
          <span class="meta__value">{{ formatSize(meta.size) }}</span>
        </div>
        <div class="meta__item">
          <span class="meta__label">切片数</span>
          <span class="meta__value">{{ meta.chunks }}</span>
        </div>
        <div class="meta__item">
          <span class="meta__label">上传时间</span>
          <span class="meta__value">{{ formatDate(meta.uploadedAt) }}</span>
        </div>
        <div class="meta__item">
          <span class="meta__label">状态</span>
          <span class="file__status" :class="`is-${meta.status}`">{{ statusMeta?.label }}</span>
        </div>
      </div>
      <el-empty v-else-if="!loadingMeta" :description="errorText || '没有找到该文档'" :image-size="72" />
    </el-card>

    <el-card class="file__card" shadow="never">
      <template #header>
        <div class="file__tabs">
          <button
            class="file__tab"
            :class="{ 'is-active': activeTab === 'chunks' }"
            type="button"
            @click="activeTab = 'chunks'"
          >
            切片列表
          </button>
          <button
            class="file__tab"
            :class="{ 'is-active': activeTab === 'content' }"
            type="button"
            @click="activeTab = 'content'"
          >
            原文预览
          </button>
          <span class="file__tabs-extra">
            <template v-if="activeTab === 'chunks'">共 {{ chunkTotal }} 片</template>
            <template v-else-if="content">
              {{ content.type === 'markdown' ? 'Markdown' : '纯文本' }}
              <template v-if="content.truncated">· 已截断</template>
            </template>
          </span>
        </div>
      </template>

      <div v-show="activeTab === 'chunks'" v-loading="loadingChunks" class="chunks">
        <article v-for="chunk in chunks" :key="chunk.index" class="chunk">
          <span class="chunk__index">{{ chunk.index }}</span>
          <div class="chunk__main">
            <p class="chunk__text">
              <span v-if="chunkTitle(chunk)" class="chunk__title">【{{ chunkTitle(chunk) }}】</span>{{ chunkBody(chunk) }}
            </p>
            <p class="chunk__meta">{{ chunk.tokens }} tokens · 第 {{ chunk.page }} 页</p>
          </div>
        </article>
        <el-empty v-if="!loadingChunks && !chunks.length" description="暂无切片" :image-size="64" />
        <el-pagination
          v-model:current-page="chunkPage"
          v-model:page-size="chunkPageSize"
          class="file__pager"
          :page-sizes="CHUNK_PAGE_SIZES"
          :total="chunkTotal"
          :hide-on-single-page="false"
          layout="total, sizes, prev, pager, next, jumper"
          background
        />
      </div>

      <div v-show="activeTab === 'content'" v-loading="loadingContent" class="file__content">
        <pre v-if="content" class="file__preview">{{ content.content }}</pre>
        <el-empty v-else-if="!loadingContent" description="该格式暂不支持预览" :image-size="72" />
      </div>
    </el-card>
  </section>
</template>

<style scoped lang="scss">
@use '../assets/styles/variables' as *;

.file {
  max-width: 1120px;
  margin: 0 auto;

  &__crumb {
    margin-bottom: $space-3;
    font-size: 12px;
  }

  &__head {
    display: flex;
    align-items: center;
    justify-content: space-between;
    gap: $space-3;
    flex-wrap: wrap;
    margin-bottom: $space-4;
    min-height: 32px;
  }

  &__head-main {
    display: flex;
    align-items: center;
    gap: 10px;
    min-width: 0;
  }

  &__badge {
    display: inline-flex;
    align-items: center;
    justify-content: center;
    width: 28px;
    height: 28px;
    border-radius: 8px;
    flex: none;

    &.is-pdf {
      color: #dc2626;
      background: rgba(220, 38, 38, 0.1);
    }

    &.is-word {
      color: #2563eb;
      background: rgba(37, 99, 235, 0.1);
    }

    &.is-sheet {
      color: #16a34a;
      background: rgba(22, 163, 74, 0.1);
    }

    &.is-markdown {
      color: $primary;
      background: rgba(79, 70, 229, 0.1);
    }

    &.is-text {
      color: $text-secondary;
      background: rgba(107, 114, 128, 0.12);
    }
  }

  &__title {
    margin: 0;
    font-size: 17px;
    font-weight: 600;
    color: $text-primary;
    word-break: break-all;
  }

  &__status {
    display: inline-flex;
    align-items: center;
    padding: 2px 10px;
    border-radius: 999px;
    font-size: 12px;
    line-height: 20px;
    font-weight: 500;
    flex: none;

    &.is-success {
      color: #16a34a;
      background: rgba(22, 163, 74, 0.12);
    }

    &.is-processing {
      color: #d97706;
      background: rgba(217, 119, 6, 0.12);
    }

    &.is-failed {
      color: #dc2626;
      background: rgba(220, 38, 38, 0.12);
    }
  }

  &__back {
    display: inline-flex;
    align-items: center;
    gap: 4px;
    padding: 6px 10px;
    border: none;
    border-radius: $radius-md;
    background: transparent;
    color: $text-secondary;
    font-size: 13px;
    cursor: pointer;
    transition: color 0.2s, background 0.2s;

    &:hover {
      color: $primary;
      background: rgba(79, 70, 229, 0.08);
    }
  }

  &__error {
    margin: 0 0 $space-3;
    padding: 10px 12px;
    border-radius: $radius-md;
    background: rgba(220, 38, 38, 0.08);
    color: #dc2626;
    font-size: 12px;
  }

  &__card {
    border-radius: $radius-lg;
    border: 1px solid $border-color;

    & + & {
      margin-top: $space-3;
    }

    :deep(.el-card__header) {
      padding: 14px 20px;
      border-bottom: 1px solid $border-color;
    }

    :deep(.el-card__body) {
      padding: 18px 20px;
    }
  }

  &__card-head {
    display: flex;
    align-items: center;
    justify-content: space-between;
    gap: $space-2;
  }

  &__card-title {
    font-size: 14px;
    font-weight: 600;
    color: $text-primary;
  }

  &__copy {
    display: inline-flex;
    align-items: center;
    justify-content: center;
    width: 24px;
    height: 24px;
    border: none;
    border-radius: 6px;
    background: transparent;
    color: #9ca3af;
    cursor: pointer;
    transition: color 0.2s, background 0.2s;

    &:hover {
      color: $primary;
      background: rgba(79, 70, 229, 0.08);
    }
  }

  &__tabs {
    display: flex;
    align-items: center;
    gap: 28px;
    position: relative;
  }

  &__tab {
    position: relative;
    padding: 0 0 12px;
    margin-bottom: -14px;
    border: none;
    background: transparent;
    font-size: 14px;
    color: $text-secondary;
    cursor: pointer;
    transition: color 0.2s;

    &::after {
      content: '';
      position: absolute;
      left: 0;
      right: 0;
      bottom: 0;
      height: 2px;
      border-radius: 2px;
      background: transparent;
      transition: background 0.2s;
    }

    &:hover {
      color: $text-primary;
    }

    &.is-active {
      color: $text-primary;
      font-weight: 600;

      &::after {
        background: $primary;
      }
    }
  }

  &__tabs-extra {
    margin-left: auto;
    font-size: 11px;
    color: $text-secondary;
  }

  &__pager {
    display: flex;
    flex-wrap: wrap;
    margin-top: $space-4;
    justify-content: center;
  }

  &__content {
    min-height: 120px;
  }

  &__preview {
    margin: 0;
    max-height: 560px;
    overflow: auto;
    padding: $space-3;
    border-radius: $radius-md;
    background: #f8fafc;
    font-family: $font-family;
    font-size: 12px;
    line-height: 1.9;
    color: $text-primary;
    white-space: pre-wrap;
    word-break: break-word;
  }
}

.meta {
  display: grid;
  grid-template-columns: repeat(3, minmax(0, 1fr));
  gap: 18px 24px;

  &__item {
    display: flex;
    align-items: center;
    gap: 12px;
    min-width: 0;
  }

  &__label {
    width: 56px;
    flex: none;
    font-size: 12px;
    color: $text-secondary;
  }

  &__value {
    font-size: 13px;
    color: $text-primary;
    word-break: break-all;
  }

  &__tag {
    display: inline-flex;
    padding: 1px 8px;
    border-radius: 6px;
    font-size: 12px;
    font-weight: 500;

    &.is-pdf {
      color: #dc2626;
      background: rgba(220, 38, 38, 0.1);
    }

    &.is-word {
      color: #2563eb;
      background: rgba(37, 99, 235, 0.1);
    }

    &.is-sheet {
      color: #16a34a;
      background: rgba(22, 163, 74, 0.1);
    }

    &.is-markdown {
      color: $primary;
      background: rgba(79, 70, 229, 0.1);
    }

    &.is-text {
      color: $text-secondary;
      background: rgba(107, 114, 128, 0.12);
    }
  }
}

.chunks {
  display: flex;
  flex-direction: column;
  min-height: 120px;
}

.chunk {
  display: flex;
  gap: 12px;
  padding: 14px 0;
  border-bottom: 1px dashed $border-color;

  &:first-child {
    padding-top: 2px;
  }

  &:last-of-type {
    border-bottom: none;
  }

  &__index {
    display: inline-flex;
    align-items: center;
    justify-content: center;
    width: 22px;
    height: 22px;
    flex: none;
    border-radius: 50%;
    background: rgba(79, 70, 229, 0.14);
    color: #6d28d9;
    font-size: 12px;
    font-weight: 600;
  }

  &__main {
    min-width: 0;
  }

  &__text {
    margin: 0;
    font-size: 13px;
    line-height: 1.9;
    color: $text-primary;
    word-break: break-word;
  }

  &__title {
    color: #6d28d9;
    font-weight: 600;
  }

  &__meta {
    margin: 4px 0 0;
    font-size: 11px;
    color: #b0b7c3;
  }
}

@media (max-width: $bp-md) {
  .meta {
    grid-template-columns: repeat(2, minmax(0, 1fr));
  }
}

@media (max-width: $bp-sm) {
  .meta {
    grid-template-columns: minmax(0, 1fr);
  }
}
</style>
