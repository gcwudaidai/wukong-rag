<script setup lang="ts">
import { computed, onMounted, ref, watch } from 'vue'
import { ElMessage } from 'element-plus'
import type { UploadFile, UploadInstance } from 'element-plus'
import { Icon } from '@iconify/vue'
import {
  ACCEPT,
  createKnowledgeBase,
  DEFAULT_SECURITY_LEVEL,
  fetchKnowledgeBases,
  fileIconFor,
  formatSize,
  MAX_FILE_SIZE,
  SECURITY_LEVELS,
  uploadFiles,
  validateFiles,
  type KnowledgeBase,
  type SecurityLevel,
  type UploadSummary,
} from '@/api/upload'
import { DEPARTMENTS } from '@/api/auth'
import { useKnowledgeStore } from '@/stores/knowledge'
import { useUserStore } from '@/stores/user'
import type { ApiError } from '@/api/http'

defineOptions({ name: 'KnowledgeBaseView' })

type ItemStatus = 'pending' | 'uploading' | 'success' | 'failed'

interface UploadItem {
  uid: number
  file: File
  name: string
  size: number
  status: ItemStatus
  percent: number
  message?: string
  chunks?: number
}

const userStore = useUserStore()
const knowledgeStore = useKnowledgeStore()
const knowledgeBases = ref<KnowledgeBase[]>([])
const kbLoading = ref(false)
const selectedKbId = ref('')

/** 密级：默认「内部」；选「机密」时必须再指定归属部门 */
const securityLevel = ref<SecurityLevel>(DEFAULT_SECURITY_LEVEL)
const securityDepartmentId = ref('')

const needDepartment = computed(() => securityLevel.value === 'confidential')
const securityHint = computed(
  () => SECURITY_LEVELS.find((item) => item.value === securityLevel.value)?.desc ?? '',
)

const createKbVisible = ref(false)
const creatingKb = ref(false)
const newKbName = ref('')
const newKbDescription = ref('')
const newKbDepartmentId = ref('dept_wukong')

const items = ref<UploadItem[]>([])
const uploading = ref(false)
const overallPercent = ref(0)
const summary = ref<UploadSummary | null>(null)
const uploadRef = ref<UploadInstance>()

let uidSeed = 0

const selectedKb = computed(() => knowledgeBases.value.find((kb) => kb.id === selectedKbId.value) ?? null)

// 机密文档的归属部门默认跟随所选知识库：非管理员跨部门上传会被后端 422 拒绝，先给对默认值少踩坑
watch(
  selectedKb,
  (kb) => {
    securityDepartmentId.value = kb?.department_id ?? userStore.user?.departmentId ?? ''
  },
  { immediate: true },
)
const pendingItems = computed(() => items.value.filter((item) => item.status === 'pending' || item.status === 'failed'))
// 机密文档只能落在目标知识库所属部门，前端提前拦住而不是等后端 422。
const securityDepartmentMismatch = computed(
  () =>
    needDepartment.value &&
    Boolean(selectedKb.value?.department_id) &&
    Boolean(securityDepartmentId.value) &&
    selectedKb.value?.department_id !== securityDepartmentId.value,
)
const canUpload = computed(
  () =>
    !uploading.value &&
    pendingItems.value.length > 0 &&
    Boolean(selectedKbId.value) &&
    (!needDepartment.value || Boolean(securityDepartmentId.value)) &&
    !securityDepartmentMismatch.value,
)
const submitText = computed(() => (uploading.value ? `上传中 ${overallPercent.value}%` : '开始上传'))

const statusMeta: Record<ItemStatus, { label: string; type: 'info' | 'primary' | 'success' | 'danger' }> = {
  pending: { label: '待上传', type: 'info' },
  uploading: { label: '上传中', type: 'primary' },
  success: { label: '已入库', type: 'success' },
  failed: { label: '失败', type: 'danger' },
}

async function loadKnowledgeBases(): Promise<void> {
  kbLoading.value = true
  try {
    const list = await fetchKnowledgeBases()
    knowledgeBases.value = list
    // 与智能助手左栏、资料管理页保持同一份知识库列表
    knowledgeStore.sync(list.map((kb) => ({ id: kb.id, name: kb.name })))
    if (!list.some((kb) => kb.id === selectedKbId.value)) {
      selectedKbId.value = list[0]?.id ?? ''
    }
  } catch {
    // 拦截器已弹过错误提示，这里只保证页面可用
    knowledgeBases.value = []
  } finally {
    kbLoading.value = false
  }
}

function openCreateKb(): void {
  if (uploading.value) return
  newKbName.value = ''
  newKbDescription.value = ''
  newKbDepartmentId.value = userStore.user?.departmentId || 'dept_wukong'
  createKbVisible.value = true
}

async function submitCreateKb(): Promise<void> {
  const name = newKbName.value.trim()
  if (!name) {
    ElMessage.warning('请填写知识库名称')
    return
  }
  if (creatingKb.value) return

  creatingKb.value = true
  try {
    const knowledgeBase = await createKnowledgeBase({
      name,
      description: newKbDescription.value,
      department_id: newKbDepartmentId.value,
    })
    knowledgeBases.value = [...knowledgeBases.value, knowledgeBase]
    knowledgeStore.sync(knowledgeBases.value.map((kb) => ({ id: kb.id, name: kb.name })))
    selectedKbId.value = knowledgeBase.id
    createKbVisible.value = false
    ElMessage.success(`知识库「${knowledgeBase.name}」已创建`)
  } catch (error) {
    const apiError = error as ApiError
    if (!apiError.friendlyMessage) {
      ElMessage.error(error instanceof Error ? error.message : '创建知识库失败')
    }
  } finally {
    creatingKb.value = false
  }
}

onMounted(loadKnowledgeBases)

function addFiles(rawFiles: File[]): void {
  const { accepted, rejected } = validateFiles(rawFiles)

  rejected.forEach(({ file, reason }) => {
    ElMessage.warning(`${file.name}：${reason}`)
  })

  for (const file of accepted) {
    const duplicated = items.value.some((item) => item.name === file.name && item.size === file.size)
    if (duplicated) {
      ElMessage.info(`「${file.name}」已在列表中`)
      continue
    }
    items.value.push({
      uid: ++uidSeed,
      file,
      name: file.name,
      size: file.size,
      status: 'pending',
      percent: 0,
    })
  }
}

function handleChange(uploadFile: UploadFile): void {
  const raw = uploadFile.raw
  if (!raw) return
  addFiles([raw])
}

function retryItem(item: UploadItem): void {
  if (uploading.value) return
  item.status = 'pending'
  item.percent = 0
  item.message = undefined
  item.chunks = undefined
}

function removeItem(uid: number): void {
  if (uploading.value) return
  items.value = items.value.filter((item) => item.uid !== uid)
}

function clearItems(): void {
  if (uploading.value) return
  items.value = []
  summary.value = null
  overallPercent.value = 0
  uploadRef.value?.clearFiles()
}

function applySummary(result: UploadSummary, targets: UploadItem[]): void {
  summary.value = result
  const byName = new Map(result.results.map((entry) => [entry.file_name, entry]))

  targets.forEach((item) => {
    const hit = byName.get(item.name)
    if (hit?.status === 'failed') {
      item.status = 'failed'
      item.percent = 100
      item.message = hit.message ?? '上传失败'
      return
    }
    item.status = 'success'
    item.percent = 100
    item.chunks = hit?.chunks
  })

  if (result.failed > 0) {
    ElMessage.warning(`处理完成：成功 ${result.succeeded} 个，失败 ${result.failed} 个`)
  } else {
    ElMessage.success(`已提交 ${result.succeeded} 个文件，后台解析中`)
  }
}

async function handleStartUpload(): Promise<void> {
  if (!selectedKbId.value) {
    ElMessage.warning('请先选择目标知识库')
    return
  }

  if (needDepartment.value && !securityDepartmentId.value) {
    ElMessage.warning('选择「机密」密级时，请先指定归属部门')
    return
  }

  if (securityDepartmentMismatch.value) {
    ElMessage.warning('机密文档的归属部门必须与目标知识库一致')
    return
  }

  const targets = pendingItems.value
  if (!targets.length) {
    ElMessage.warning('请先添加要上传的文件')
    return
  }

  const knowledgeBase = selectedKb.value
  if (!knowledgeBase) {
    ElMessage.warning('目标知识库无效，请重新选择')
    return
  }

  uploading.value = true
  overallPercent.value = 0
  summary.value = null
  targets.forEach((item) => {
    item.status = 'uploading'
    item.percent = 0
    item.message = undefined
    item.chunks = undefined
  })
  // 清空 el-upload 内部列表，方便重复选择同名文件
  uploadRef.value?.clearFiles()

  try {
    const result = await uploadFiles(
      targets.map((item) => item.file),
      knowledgeBase,
      {
        securityLevel: securityLevel.value,
        departmentId: needDepartment.value ? securityDepartmentId.value : undefined,
        onProgress: ({ percent, perFile }) => {
          overallPercent.value = percent
          targets.forEach((item, index) => {
            item.percent = perFile[index] ?? item.percent
          })
        },
      },
    )
    applySummary(result, targets)
  } catch (error) {
    const apiError = error as ApiError
    const message = apiError.friendlyMessage ?? (error instanceof Error ? error.message : '上传失败')
    // HTTP 错误已由 axios 拦截器弹过，这里只补弹非 HTTP 错误，避免重复提示
    if (!apiError.friendlyMessage) ElMessage.error(message)
    targets.forEach((item) => {
      item.status = 'failed'
      item.percent = 100
      item.message = message
    })
  } finally {
    uploading.value = false
    overallPercent.value = 0
  }
}
</script>

<template>
  <div class="ingest">
    <header class="ingest__intro">
      <span class="ingest__eyebrow">
        <el-icon><Icon icon="mdi:pipe" /></el-icon>
        入库流水线
      </span>
      <h1 class="ingest__title">知识入库</h1>
      <p class="ingest__subtitle">
        文档进入流水线后自动完成解析、切片、向量写入与质量抽样，进度与结果实时可见。
      </p>
    </header>

    <section class="ingest__card">
      <div class="ingest__head">
        <span class="ingest__head-icon">
          <el-icon :size="22"><Icon icon="mdi:cloud-upload-outline" /></el-icon>
        </span>
        <div class="ingest__head-text">
          <h2>批量上传</h2>
          <p>先选目标知识库，再拖拽或点击添加文件，支持多选</p>
        </div>
      </div>

      <div class="ingest__note">
        <el-icon><Icon icon="mdi:lightbulb-on-outline" /></el-icon>
        <span>
          将向 <code>POST /api/upload</code> 提交 FormData（files 多文件 + knowledge_base + security_level），请确认后端已启动。
        </span>
      </div>

      <div class="ingest__field">
        <label class="ingest__label">目标知识库</label>
        <el-select
          v-model="selectedKbId"
          class="ingest__select"
          placeholder="请选择目标知识库"
          :loading="kbLoading"
          :disabled="uploading"
        >
          <el-option
            v-for="kb in knowledgeBases"
            :key="kb.id"
            :label="kb.doc_count ? `${kb.name}（${kb.doc_count} 个文档）` : kb.name"
            :value="kb.id"
          />
        </el-select>
        <el-button class="ingest__new-kb" plain :disabled="uploading" @click="openCreateKb">
          <el-icon><Icon icon="mdi:plus" /></el-icon>
          新建知识库
        </el-button>
      </div>

      <p v-if="selectedKb?.description" class="ingest__kb-desc">
        {{ selectedKb.description }}
      </p>

      <div class="ingest__field">
        <label class="ingest__label">密级</label>
        <el-select v-model="securityLevel" class="ingest__select" :disabled="uploading">
          <el-option
            v-for="level in SECURITY_LEVELS"
            :key="level.value"
            :label="`${level.label}（${level.desc}）`"
            :value="level.value"
          />
        </el-select>
      </div>

      <div v-if="needDepartment" class="ingest__field">
        <label class="ingest__label">归属部门</label>
        <el-select
          v-model="securityDepartmentId"
          class="ingest__select"
          placeholder="选择「机密」时必须指定部门"
          :disabled="uploading"
        >
          <el-option v-for="dept in DEPARTMENTS" :key="dept.id" :label="dept.name" :value="dept.id" />
        </el-select>
      </div>

      <p v-if="securityDepartmentMismatch" class="ingest__security-hint is-warning">
        <el-icon><Icon icon="mdi:alert-circle-outline" /></el-icon>
        <span>机密文档的归属部门必须与目标知识库一致，请重新选择部门。</span>
      </p>
      <p class="ingest__security-hint">
        <el-icon><Icon icon="mdi:shield-lock-outline" /></el-icon>
        <span>{{ securityHint }}。入库后可在「资料管理」的「密级」列查看该文档密级。</span>
      </p>

      <el-upload
        ref="uploadRef"
        class="ingest__upload"
        drag
        multiple
        action="upload"
        :accept="ACCEPT"
        :auto-upload="false"
        :show-file-list="false"
        :disabled="uploading"
        :on-change="handleChange"
      >
        <div class="drop">
          <el-icon class="drop__icon" :size="46"><Icon icon="mdi:cloud-upload-outline" /></el-icon>
          <p class="drop__main">拖拽文件到此处，或 <em>点击选择</em></p>
          <p class="drop__sub">pdf · txt · md · docx · xlsx · xls（单个文件不超过 {{ formatSize(MAX_FILE_SIZE) }}）</p>
        </div>
      </el-upload>

      <div v-if="items.length" class="ingest__list">
        <div class="ingest__list-head">
          <span>已选 {{ items.length }} 个文件</span>
          <el-button link type="primary" :disabled="uploading" @click="clearItems">清空</el-button>
        </div>

        <div v-for="item in items" :key="item.uid" class="file" :class="`file--${item.status}`">
          <span class="file__icon">
            <el-icon :size="20"><Icon :icon="fileIconFor(item.name)" /></el-icon>
          </span>

          <div class="file__body">
            <div class="file__row">
              <span class="file__name" :title="item.name">{{ item.name }}</span>
              <span class="file__size">{{ formatSize(item.size) }}</span>
            </div>
            <el-progress
              class="file__bar"
              :percentage="item.percent"
              :stroke-width="5"
              :show-text="false"
              :status="item.status === 'failed' ? 'exception' : item.status === 'success' ? 'success' : ''"
            />
            <p v-if="item.message" class="file__message">{{ item.message }}</p>
          </div>

          <div class="file__meta">
            <el-tag v-if="item.status === 'success' && item.chunks" type="success" size="small" effect="plain">
              {{ item.chunks }} 片段
            </el-tag>
            <el-tag :type="statusMeta[item.status].type" size="small" effect="light">
              {{ statusMeta[item.status].label }}
            </el-tag>
          </div>

          <div class="file__actions">
            <el-button
              v-if="item.status === 'failed'"
              link
              type="primary"
              :disabled="uploading"
              @click="retryItem(item)"
            >
              重试
            </el-button>
            <el-button link type="info" :disabled="uploading" @click="removeItem(item.uid)">
              移除
            </el-button>
          </div>
        </div>
      </div>

      <p class="ingest__hint">
        提交后由后台异步解析、切片并写入向量库，进度与结果可到「资料管理」查看。
        <RouterLink class="ingest__link" to="/docs">去资料管理 →</RouterLink>
      </p>

      <el-button
        class="ingest__submit"
        type="primary"
        size="large"
        :loading="uploading"
        :disabled="!canUpload"
        @click="handleStartUpload"
      >
        <el-icon v-if="!uploading"><Icon icon="mdi:rocket-launch-outline" /></el-icon>
        {{ submitText }}
      </el-button>

      <p v-if="summary" class="ingest__summary">
        本轮共 {{ summary.total }} 个文件：成功 {{ summary.succeeded }}，失败 {{ summary.failed }}
      </p>
    </section>

    <el-dialog
      v-model="createKbVisible"
      title="新建知识库"
      width="440px"
      :close-on-click-modal="false"
      :close-on-press-escape="!creatingKb"
    >
      <el-form label-width="76px" @submit.prevent="submitCreateKb">
        <el-form-item label="名称" required>
          <el-input
            v-model="newKbName"
            maxlength="50"
            show-word-limit
            placeholder="例如：2026 产品手册"
            @keyup.enter="submitCreateKb"
          />
        </el-form-item>
        <el-form-item label="说明">
          <el-input
            v-model="newKbDescription"
            type="textarea"
            :rows="2"
            maxlength="200"
            show-word-limit
            placeholder="可选，简单描述这个知识库的用途"
          />
        </el-form-item>
        <el-form-item label="所属部门">
          <el-select v-model="newKbDepartmentId" style="width: 100%" :disabled="creatingKb">
            <el-option
              v-for="dept in DEPARTMENTS"
              :key="dept.id"
              :label="dept.name"
              :value="dept.id"
            />
          </el-select>
        </el-form-item>
      </el-form>
      <template #footer>
        <el-button :disabled="creatingKb" @click="createKbVisible = false">取消</el-button>
        <el-button type="primary" :loading="creatingKb" @click="submitCreateKb">
          创建
        </el-button>
      </template>
    </el-dialog>
  </div>
</template>

<style scoped lang="scss">
@use '../assets/styles/variables' as *;

.ingest {
  max-width: 760px;
  margin: 0 auto;
  padding: $space-6 $space-4 $space-7;
  font-family: $font-family;
  color: $text-primary;
}

.ingest__intro {
  text-align: center;
  margin-bottom: $space-5;
}

.ingest__eyebrow {
  display: inline-flex;
  align-items: center;
  gap: $space-1;
  padding: 2px $space-3;
  border-radius: 999px;
  background: rgba(79, 70, 229, 0.08);
  color: $primary;
  font-size: 12px;
  letter-spacing: 0.08em;
}

.ingest__title {
  margin: $space-3 0 $space-2;
  font-size: 30px;
  font-weight: 700;
  letter-spacing: 0.02em;
}

.ingest__subtitle {
  margin: 0 auto;
  max-width: 560px;
  color: $text-secondary;
  font-size: 13px;
  line-height: 1.7;
}

.ingest__card {
  padding: $space-5;
  background: $bg-card;
  border: 1px solid rgba(79, 70, 229, 0.08);
  border-radius: $radius-lg;
  box-shadow: $shadow-md;
  border-top: 3px solid transparent;
  background-image: linear-gradient($bg-card, $bg-card),
    linear-gradient(90deg, #6366f1, #a855f7, #38bdf8);
  background-origin: border-box;
  background-clip: padding-box, border-box;
}

.ingest__head {
  display: flex;
  align-items: center;
  gap: $space-3;
}

.ingest__head-icon {
  display: grid;
  place-items: center;
  width: 40px;
  height: 40px;
  border-radius: $radius-md;
  color: $primary;
  background: rgba(79, 70, 229, 0.1);
}

.ingest__head-text {
  flex: 1;
  min-width: 0;

  h2 {
    margin: 0;
    font-size: 16px;
    font-weight: 600;
  }

  p {
    margin: 2px 0 0;
    color: $text-secondary;
    font-size: 12px;
  }
}

.ingest__mode {
  display: flex;
  align-items: center;
  gap: $space-2;
  color: $text-secondary;
  font-size: 12px;
  white-space: nowrap;
}

.ingest__note {
  display: flex;
  align-items: flex-start;
  gap: $space-2;
  margin: $space-4 0;
  padding: $space-3;
  border-radius: $radius-md;
  background: rgba(79, 70, 229, 0.05);
  color: #475569;
  font-size: 12px;
  line-height: 1.6;

  code {
    padding: 0 4px;
    border-radius: $radius-sm;
    background: rgba(15, 23, 42, 0.06);
    font-size: 12px;
  }
}

.ingest__field {
  display: flex;
  align-items: center;
  gap: $space-3;
  margin-bottom: $space-4;
}

.ingest__label {
  flex: none;
  width: 76px;
  color: $text-secondary;
  font-size: 13px;
}

.ingest__select {
  flex: 1;
}

.ingest__new-kb {
  flex: none;
}

.ingest__kb-desc {
  margin: -$space-2 0 $space-4 88px;
  color: $text-secondary;
  font-size: 12px;
  line-height: 1.6;
}

.ingest__security-hint {
  display: flex;
  align-items: flex-start;
  gap: 6px;
  margin: -$space-2 0 $space-4 88px;
  color: $text-secondary;
  font-size: 12px;
  line-height: 1.6;

  .el-icon {
    margin-top: 2px;
    color: $primary;
    flex-shrink: 0;
  }

  &.is-warning {
    color: var(--el-color-danger);
    margin-top: -$space-2;

    .el-icon {
      color: var(--el-color-danger);
    }
  }
}

.ingest__upload {
  :deep(.el-upload) {
    display: block;
    width: 100%;
  }

  :deep(.el-upload-dragger) {
    padding: 0;
    border: 1.5px dashed #c7c9f2;
    border-radius: $radius-md;
    background: #fafaff;
    transition: border-color 0.2s, background-color 0.2s;

    &:hover,
    &.is-dragover {
      border-color: $primary;
      background: #f5f5ff;
    }
  }
}

.drop {
  padding: $space-6 $space-4;
  text-align: center;
}

.drop__icon {
  color: $primary;
}

.drop__main {
  margin: $space-2 0 $space-1;
  font-size: 14px;
  color: $text-primary;

  em {
    color: $primary;
    font-style: normal;
  }
}

.drop__sub {
  margin: 0;
  color: $text-secondary;
  font-size: 12px;
}

.ingest__list {
  margin-top: $space-4;
}

.ingest__list-head {
  display: flex;
  align-items: center;
  justify-content: space-between;
  margin-bottom: $space-2;
  color: $text-secondary;
  font-size: 12px;
}

.file {
  display: flex;
  align-items: center;
  gap: $space-3;
  padding: $space-3;
  border: 1px solid $border-color;
  border-radius: $radius-md;
  background: #fcfcfd;

  & + .file {
    margin-top: $space-2;
  }

  &--success {
    border-color: rgba(22, 163, 74, 0.25);
    background: rgba(22, 163, 74, 0.04);
  }

  &--failed {
    border-color: rgba(220, 38, 38, 0.25);
    background: rgba(220, 38, 38, 0.04);
  }
}

.file__icon {
  display: grid;
  place-items: center;
  width: 34px;
  height: 34px;
  flex: none;
  border-radius: $radius-sm;
  color: $primary;
  background: rgba(79, 70, 229, 0.08);
}

.file__body {
  flex: 1;
  min-width: 0;
}

.file__row {
  display: flex;
  align-items: baseline;
  gap: $space-2;
}

.file__name {
  flex: 1;
  min-width: 0;
  overflow: hidden;
  text-overflow: ellipsis;
  white-space: nowrap;
  font-size: 13px;
}

.file__size {
  flex: none;
  color: $text-secondary;
  font-size: 12px;
}

.file__bar {
  margin-top: 6px;
}

.file__message {
  margin: 4px 0 0;
  color: $danger;
  font-size: 12px;
}

.file__meta {
  display: flex;
  align-items: center;
  gap: $space-1;
  flex: none;
}

.file__actions {
  display: flex;
  flex: none;

  :deep(.el-button) {
    padding: 0 6px;
  }
}

.ingest__hint {
  margin: $space-4 0 0;
  color: $text-secondary;
  font-size: 12px;
  line-height: 1.6;
  text-align: center;
}

.ingest__submit {
  width: 100%;
  height: 46px;
  margin-top: $space-4;
  border: none;
  border-radius: $radius-md;
  font-size: 15px;
  letter-spacing: 0.04em;
  background-image: linear-gradient(135deg, #6366f1 0%, $primary 100%);

  &:not(.is-disabled):hover {
    background-image: linear-gradient(135deg, #7c7ff5 0%, #5b53ea 100%);
  }

  &.is-disabled {
    opacity: 0.55;
  }
}

.ingest__summary {
  margin: $space-3 0 0;
  text-align: center;
  color: $text-secondary;
  font-size: 12px;
}

@media (max-width: $bp-sm) {
  .ingest {
    padding: $space-4 $space-3 $space-6;
  }

  .ingest__title {
    font-size: 24px;
  }

  .ingest__card {
    padding: $space-4;
  }

  .ingest__field {
    flex-direction: column;
    align-items: stretch;
    gap: $space-2;
  }

  .ingest__label {
    width: auto;
  }

  .ingest__new-kb {
    width: 100%;
  }

  .ingest__kb-desc {
    margin: 0 0 $space-3;
  }

  .file {
    flex-wrap: wrap;
  }

  .file__body {
    flex-basis: calc(100% - 46px);
  }

  .file__meta {
    margin-left: 46px;
  }
}
</style>
