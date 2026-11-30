<script setup lang="ts">
import { computed, nextTick, onMounted, reactive, ref, watch } from 'vue'
import { useRouter } from 'vue-router'
import { ElMessage, ElMessageBox } from 'element-plus'
import type { FormInstance, FormRules } from 'element-plus'
import { Icon } from '@iconify/vue'

import {
  createKnowledgeBase,
  deleteKnowledgeBase,
  fetchKnowledgeBases,
  formatSize,
  updateKnowledgeBase,
  type KnowledgeBase,
} from '@/api/upload'
import type { FolderSummary } from '@/api/files'
import { isUnauthorized } from '@/api/http'
import { useKnowledgeStore } from '@/stores/knowledge'
import { useUserStore } from '@/stores/user'

defineOptions({ name: 'DocumentManagementView' })

const PAGE_SIZES = [10, 20, 50]

const router = useRouter()
const userStore = useUserStore()
const knowledgeStore = useKnowledgeStore()

const loading = ref(false)
const folders = ref<FolderSummary[]>([])
const keyword = ref('')
const page = ref(1)
const pageSize = ref(10)
const activeTab = ref<'file' | 'qa'>('file')

const tabs = [
  { key: 'file' as const, label: '文件知识库' },
  { key: 'qa' as const, label: '问答对数据集' },
]

const filtered = computed(() => {
  const text = keyword.value.trim().toLowerCase()
  // 资料管理始终展示当前部门的全部知识库；智能助手里的选择只影响问答检索范围，
  // 不再反向过滤本页，避免用户以为刚入库的知识库“丢了”。
  return folders.value
    .filter((folder) => folder.kind === activeTab.value)
    .filter((folder) => (text ? folder.name.toLowerCase().includes(text) : true))
})

const total = computed(() => filtered.value.length)
const paged = computed(() =>
  filtered.value.slice((page.value - 1) * pageSize.value, page.value * pageSize.value),
)

// 至少保留一个知识库：只剩最后一个时禁用删除
const canDelete = computed(() => folders.value.length > 1)

const createVisible = ref(false)
const createFormRef = ref<FormInstance>()
const createForm = reactive({ name: '', description: '' })

const createRules: FormRules = {
  name: [
    { required: true, message: '请输入知识库名称', trigger: 'blur' },
    { max: 50, message: '名称最多 50 个字符', trigger: 'blur' },
  ],
  description: [{ max: 200, message: '描述最多 200 个字符', trigger: 'blur' }],
}

function formatDate(iso: string): string {
  const date = new Date(iso)
  if (Number.isNaN(date.getTime())) return '—'
  const pad = (value: number) => String(value).padStart(2, '0')
  return `${date.getFullYear()}-${pad(date.getMonth() + 1)}-${pad(date.getDate())}`
}

/** 后端知识库 → 资料管理卡片结构，字段与 /kb 的目标知识库保持一致 */
function knowledgeBaseToFolder(kb: KnowledgeBase): FolderSummary {
  return {
    id: kb.id,
    name: kb.name,
    description: kb.description ?? '',
    fileCount: kb.doc_count ?? 0,
    size: kb.size ?? 0,
    updatedAt: kb.updated_at ?? new Date().toISOString(),
    kind: 'file',
  }
}

async function load(): Promise<void> {
  loading.value = true
  try {
    const knowledgeBases = await fetchKnowledgeBases()
    folders.value = knowledgeBases.map(knowledgeBaseToFolder)
    // 与智能助手左侧栏的「知识库」下拉框同源
    knowledgeStore.sync(folders.value.map((folder) => ({ id: folder.id, name: folder.name })))
  } catch (error) {
    // 拉取失败时保留上一次的列表，避免页面突然变空；401 由 http 拦截器统一跳登录页，这里不再重复提示
    if (!folders.value.length && !isUnauthorized(error)) {
      ElMessage.error('知识库列表加载失败，请稍后重试')
    }
  } finally {
    loading.value = false
  }
}

onMounted(() => void load())

let keywordTimer: ReturnType<typeof setTimeout> | undefined
watch(keyword, () => {
  if (keywordTimer) clearTimeout(keywordTimer)
  keywordTimer = setTimeout(() => {
    page.value = 1
  }, 260)
})

watch(activeTab, () => {
  page.value = 1
})

watch(pageSize, () => {
  page.value = 1
})

// 数据变少（删除 / 搜索）后把页码夹回有效范围，避免停在空白页
watch(total, (value) => {
  const maxPage = Math.max(1, Math.ceil(value / pageSize.value))
  if (page.value > maxPage) page.value = maxPage
})

function openFolder(folder: FolderSummary): void {
  // 记下当前进入的知识库，智能助手左侧栏的下拉框会同步成它
  knowledgeStore.setCurrent(folder.id)
  void router.push({ path: `/kb/f/${folder.id}` })
}

async function createFolder(): Promise<void> {
  createFormRef.value?.clearValidate()
  createForm.name = ''
  createForm.description = ''
  createVisible.value = true
  await nextTick()
  createFormRef.value?.clearValidate()
}

async function submitCreate(): Promise<void> {
  const form = createFormRef.value
  if (!form) return
  const valid = await form.validate().catch(() => false)
  if (!valid) return

  const name = createForm.name.trim()
  const description = createForm.description.trim()

  try {
    await createKnowledgeBase({
      name,
      description,
      department_id: userStore.user?.departmentId || 'dept_wukong',
    })
    // 重新拉取：与 /kb 的目标知识库共用同一份后端数据
    await load()
  } catch {
    // 错误文案已由 axios 拦截器统一提示
    return
  }

  createVisible.value = false
  ElMessage.success('知识库已创建')
}

async function renameFolder(folder: FolderSummary): Promise<void> {
  let name: string
  try {
    const result = await ElMessageBox.prompt('请输入新的知识库名称', '重命名知识库', {
      inputValue: folder.name,
      inputPlaceholder: '1-50 个字符',
      inputValidator: (value: string) => {
        const text = String(value ?? '').trim()
        if (!text) return '知识库名称不能为空'
        if (text.length > 50) return '名称最多 50 个字符'
        return true
      },
      confirmButtonText: '保存',
      cancelButtonText: '取消',
    })
    name = String(result.value ?? '').trim()
  } catch {
    return
  }

  try {
    await updateKnowledgeBase(folder.id, { name })
    await load()
    ElMessage.success('已重命名')
  } catch {
    // 错误文案已由 axios 拦截器统一提示
  }
}

async function removeFolder(folder: FolderSummary): Promise<void> {
  if (!canDelete.value) {
    ElMessage.warning('至少保留一个知识库，无法删除')
    return
  }
  try {
    await ElMessageBox.confirm(
      `确定删除知识库「${folder.name}」？其中的文档和切片会一并删除，且不可恢复。`,
      '删除知识库',
      {
        type: 'warning',
        confirmButtonText: '删除',
        cancelButtonText: '取消',
      },
    )
  } catch {
    return
  }

  try {
    await deleteKnowledgeBase(folder.id)
    await load()
    ElMessage.success('知识库已删除')
  } catch {
    // 错误文案已由 axios 拦截器统一提示
  }
}

function handleCommand(command: string, folder: FolderSummary): void {
  if (command === 'rename') renameFolder(folder)
  if (command === 'delete') void removeFolder(folder)
}
</script>

<template>
  <section class="kb">
    <header class="kb__head">
      <div class="kb__title-wrap">
        <span class="kb__accent" />
        <h1 class="kb__title">知识库</h1>
      </div>

      <div class="kb__tools">
        <el-input v-model="keyword" class="kb__search" placeholder="请输入知识库名称" clearable>
          <template #prefix>
            <el-icon><Icon icon="mdi:magnify" /></el-icon>
          </template>
        </el-input>
        <el-button type="primary" class="kb__create" @click="createFolder">
          <el-icon><Icon icon="mdi:plus" /></el-icon>
          <span>新建</span>
        </el-button>
      </div>
    </header>

    <div class="kb__bar">
      <nav class="kb__tabs">
        <button
          v-for="tab in tabs"
          :key="tab.key"
          type="button"
          class="kb__tab"
          :class="{ 'is-active': activeTab === tab.key }"
          @click="activeTab = tab.key"
        >
          {{ tab.label }}
        </button>
      </nav>

    </div>

    <div v-loading="loading" class="kb__grid">
      <article
        v-for="folder in paged"
        :key="folder.id"
        class="folder-card"
        tabindex="0"
        @click="openFolder(folder)"
        @keydown.enter="openFolder(folder)"
      >
        <header class="folder-card__head">
          <span class="folder-card__icon">
            <el-icon :size="20"><Icon icon="mdi:folder-outline" /></el-icon>
          </span>
          <el-dropdown trigger="click" @command="handleCommand($event, folder)">
            <span class="folder-card__more" @click.stop>
              <el-icon><Icon icon="mdi:dots-horizontal" /></el-icon>
            </span>
            <template #dropdown>
              <el-dropdown-menu>
                <el-dropdown-item command="rename">重命名</el-dropdown-item>
                <el-dropdown-item command="delete" divided :disabled="!canDelete">
                  删除
                </el-dropdown-item>
              </el-dropdown-menu>
            </template>
          </el-dropdown>
        </header>

        <h3 class="folder-card__name">{{ folder.name }}</h3>
        <p class="folder-card__desc">{{ folder.description }}</p>
        <footer class="folder-card__meta">
          <span>{{ folder.fileCount }} 个文件</span>
          <i>·</i>
          <span>{{ formatSize(folder.size) }}</span>
          <i>·</i>
          <span>{{ formatDate(folder.updatedAt) }}</span>
        </footer>
      </article>

      <el-empty
        v-if="!loading && !paged.length"
        class="kb__empty"
        :description="keyword ? '没有匹配的知识库' : activeTab === 'qa' ? '问答对数据集即将支持' : '还没有知识库，点右上角「新建」'"
      />
    </div>

    <footer class="kb__pager">
      <el-pagination
        v-model:current-page="page"
        v-model:page-size="pageSize"
        :page-sizes="PAGE_SIZES"
        :total="total"
        :hide-on-single-page="false"
        layout="total, sizes, prev, pager, next, jumper"
        background
      />
    </footer>

    <el-dialog
      v-model="createVisible"
      title="新建知识库"
      width="520px"
      class="kb-dialog"
      :close-on-click-modal="false"
      append-to-body
    >
      <el-form
        ref="createFormRef"
        :model="createForm"
        :rules="createRules"
        label-position="top"
        class="kb-dialog__form"
        @submit.prevent
      >
        <el-form-item label="名称" prop="name">
          <el-input
            v-model="createForm.name"
            maxlength="50"
            show-word-limit
            placeholder="请输入知识库名称"
          />
        </el-form-item>

        <el-form-item label="描述" prop="description">
          <el-input
            v-model="createForm.description"
            type="textarea"
            :rows="4"
            maxlength="200"
            show-word-limit
            resize="none"
            placeholder="简单描述这个知识库的用途（选填）"
          />
        </el-form-item>
      </el-form>

      <template #footer>
        <div class="kb-dialog__footer">
          <el-button @click="createVisible = false">取消</el-button>
          <el-button type="primary" @click="submitCreate">确定</el-button>
        </div>
      </template>
    </el-dialog>
  </section>
</template>

<style scoped lang="scss">
@use '../assets/styles/variables' as *;

.kb {
  max-width: 1080px;
  margin: 0 auto;

  &__head {
    display: flex;
    align-items: center;
    justify-content: space-between;
    gap: $space-3;
    flex-wrap: wrap;
  }

  &__title-wrap {
    display: flex;
    align-items: center;
    gap: $space-2;
  }

  &__accent {
    width: 3px;
    height: 18px;
    border-radius: 2px;
    background: $primary;
  }

  &__title {
    margin: 0;
    font-size: 18px;
    font-weight: 600;
    color: $text-primary;
  }

  &__tools {
    display: flex;
    align-items: center;
    gap: $space-2;
  }

  &__search {
    width: 240px;

    :deep(.el-input__wrapper) {
      border-radius: 999px;
      background: #fff;
    }
  }

  &__create {
    border-radius: 999px;
    padding: 0 18px;
  }

  &__bar {
    display: flex;
    align-items: center;
    justify-content: space-between;
    gap: $space-3;
    margin: $space-3 0 $space-4;
    border-bottom: 1px solid $border-color;
  }

  &__tabs {
    display: flex;
    gap: $space-4;
  }

  &__tab {
    position: relative;
    padding: 0 0 10px;
    border: none;
    background: none;
    font-size: 14px;
    color: $text-secondary;
    cursor: pointer;
    transition: color 0.2s;

    &::after {
      content: '';
      position: absolute;
      left: 0;
      right: 0;
      bottom: -1px;
      height: 2px;
      border-radius: 2px;
      background: transparent;
      transition: background 0.2s;
    }

    &:hover {
      color: $text-primary;
    }

    &.is-active {
      color: $primary;
      font-weight: 600;

      &::after {
        background: $primary;
      }
    }
  }

  &__mock {
    display: inline-flex;
    align-items: center;
    gap: 6px;
    padding-bottom: 10px;
    font-size: 12px;
    color: $text-secondary;
    cursor: pointer;
  }

  &__grid {
    display: grid;
    grid-template-columns: repeat(auto-fill, minmax(248px, 1fr));
    gap: $space-3;
    min-height: 160px;
  }

  &__empty {
    grid-column: 1 / -1;
  }

  &__pager {
    display: flex;
    align-items: center;
    justify-content: center;
    flex-wrap: wrap;
    gap: $space-3;
    margin-top: $space-4;
  }
}

.folder-card {
  padding: $space-3;
  border-radius: $radius-lg;
  background: #fff;
  border: 1px solid transparent;
  box-shadow: $shadow-sm;
  cursor: pointer;
  transition: box-shadow 0.2s, transform 0.2s, border-color 0.2s;

  &:hover {
    box-shadow: $shadow-md;
    transform: translateY(-2px);
    border-color: rgba(79, 70, 229, 0.16);
  }

  &:focus-visible {
    outline: 2px solid rgba(79, 70, 229, 0.4);
    outline-offset: 2px;
  }

  &__head {
    display: flex;
    align-items: flex-start;
    justify-content: space-between;
  }

  &__icon {
    display: inline-flex;
    align-items: center;
    justify-content: center;
    width: 34px;
    height: 34px;
    border-radius: $radius-md;
    color: $primary;
    background: rgba(79, 70, 229, 0.1);
  }

  &__more {
    color: $text-secondary;
    padding: 2px;
    border-radius: 6px;

    &:hover {
      background: rgba(15, 23, 42, 0.06);
    }
  }

  &__name {
    margin: $space-2 0 4px;
    font-size: 14px;
    font-weight: 600;
    color: $text-primary;
  }

  &__desc {
    margin: 0 0 $space-3;
    font-size: 12px;
    color: $text-secondary;
    min-height: 18px;
  }

  &__meta {
    display: flex;
    align-items: center;
    gap: 6px;
    font-size: 11px;
    color: $text-secondary;

    i {
      font-style: normal;
      opacity: 0.6;
    }
  }
}

@media (max-width: $bp-sm) {
  .kb__search {
    width: 100%;
  }

  .kb__tools {
    width: 100%;
  }
}

// 「新建知识库」弹窗：白底大圆角、标题加粗、右上关闭、底部右对齐两个按钮
.kb-dialog {
  :deep(.el-dialog) {
    padding: $space-5 $space-5 $space-4;
    border-radius: 14px;
    box-shadow: 0 18px 48px rgba(15, 23, 42, 0.16);
  }

  :deep(.el-dialog__header) {
    padding: 0 0 $space-4;
    margin: 0;
  }

  :deep(.el-dialog__title) {
    font-size: 16px;
    font-weight: 600;
    color: $text-primary;
  }

  :deep(.el-dialog__headerbtn) {
    top: 0;
    right: 0;
    width: 24px;
    height: 24px;

    .el-dialog__close {
      font-size: 15px;
      color: #b0b7c3;
    }
  }

  :deep(.el-dialog__body) {
    padding: 0;
  }

  :deep(.el-dialog__footer) {
    padding: $space-4 0 0;
  }

  :deep(.el-form-item) {
    margin-bottom: $space-4;

    &:last-child {
      margin-bottom: 0;
    }
  }

  :deep(.el-form-item__label) {
    padding-bottom: 6px;
    font-size: 13px;
    line-height: 20px;
    color: $text-secondary;
  }

  :deep(.el-input__wrapper) {
    border-radius: 8px;
    padding: 2px 12px;
  }

  :deep(.el-textarea__inner) {
    border-radius: 8px;
    padding: 8px 12px;
    font-size: 13px;
  }

  :deep(.el-input__count) {
    background: transparent;
    font-size: 11px;
    color: #b0b7c3;
  }

  &__footer {
    display: flex;
    justify-content: flex-end;
    gap: $space-2;

    :deep(.el-button) {
      min-width: 76px;
      border-radius: 8px;
    }
  }
}
</style>
