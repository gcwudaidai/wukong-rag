<script setup lang="ts">
/**
 * 问答评测中心
 *
 * 布局按设计稿：左侧评测集列表，右侧「评测集详情 + 运行历史」。
 * 运行历史一行 = 一次评测：时间 / 状态 / 召回命中率 / 引用有效率 / 平均耗时，点开看逐题结果。
 */
import { computed, onMounted, onUnmounted, reactive, ref, watch } from 'vue'
import { Icon } from '@iconify/vue'
import { ElMessage, ElMessageBox } from 'element-plus'

import {
  EVAL_STATUS_META,
  PASS_SCORE,
  addCase,
  createDataset,
  deleteDataset,
  getDatasets,
  getRun,
  getRuns,
  removeCase,
  runEval,
  stopEval,
  updateDataset,
  type DatasetPayload,
  type EvalDataset,
  type EvalResult,
  type EvalRun,
} from '@/api/eval'
import type { ApiError } from '@/api/http'
import { isUnauthorized } from '@/api/http'

defineOptions({ name: 'EvalView' })

const datasets = ref<EvalDataset[]>([])
const runs = ref<EvalRun[]>([])
const activeId = ref('')
const loading = ref(false)
const loadingRuns = ref(false)
const runningId = ref('')

const activeDataset = computed<EvalDataset | null>(
  () => datasets.value.find((item) => item.id === activeId.value) ?? null,
)

const errorTextOf = (error: unknown, fallback: string): string => {
  if (error && typeof error === 'object' && 'friendlyMessage' in error) {
    const message = (error as ApiError).friendlyMessage
    if (message) return message
  }
  if (error instanceof Error && error.message) return error.message
  return fallback
}

const percentText = (value: number): string => `${Math.round(value * 100)}%`

/** 后端得分是 0~1 的小数，展示时统一换算成满分 100 的分数 */
const scoreText = (value: number): string => (value * 100).toFixed(1)

/** 与后端 PASS_SCORE 保持一致，避免界面写死 75 分而后端按 0.6 判定 */
const passLineText = Math.round(PASS_SCORE * 100)

const formatTime = (iso: string): string => {
  const date = new Date(iso)
  const pad = (value: number) => String(value).padStart(2, '0')
  return `${date.getFullYear()}/${pad(date.getMonth() + 1)}/${pad(date.getDate())} ${pad(date.getHours())}:${pad(date.getMinutes())}:${pad(date.getSeconds())}`
}

const sourceText = (dataset: EvalDataset): string =>
  `${dataset.cases.length} 个题目 · 来自接口`

// ---------------------------------------------------------------- 数据加载

async function loadDatasets(): Promise<void> {
  loading.value = true
  try {
    datasets.value = await getDatasets()
    if (!datasets.value.some((item) => item.id === activeId.value)) {
      activeId.value = datasets.value[0]?.id ?? ''
    }
  } catch (error) {
    datasets.value = []
    if (!isUnauthorized(error)) ElMessage.error(errorTextOf(error, '加载评测集失败'))
  } finally {
    loading.value = false
  }
}

async function loadRuns(silent = false): Promise<void> {
  if (!activeId.value) {
    runs.value = []
    return
  }
  if (!silent) loadingRuns.value = true
  try {
    const page = await getRuns({ datasetId: activeId.value, pageSize: 20 })
    runs.value = page.items
  } catch (error) {
    runs.value = []
    if (!silent) ElMessage.error(errorTextOf(error, '加载运行历史失败'))
  } finally {
    if (!silent) loadingRuns.value = false
  }
}

onMounted(async () => {
  await loadDatasets()
  await loadRuns()
})

watch(activeId, () => {
  void loadRuns()
})

const selectDataset = (id: string): void => {
  if (activeId.value === id) return
  activeId.value = id
}

// ---------------------------------------------------------------- 评测集增删改

const datasetDialog = reactive({ visible: false, editingId: '' })
const datasetFormRef = ref()
const datasetForm = reactive<DatasetPayload>({ name: '', description: '' })
const datasetRules = {
  name: [
    { required: true, message: '请输入评测集名称', trigger: 'blur' },
    { max: 50, message: '名称最多 50 个字符', trigger: 'blur' },
  ],
  description: [{ max: 200, message: '描述最多 200 个字符', trigger: 'blur' }],
}

const openCreate = (): void => {
  datasetDialog.editingId = ''
  datasetForm.name = ''
  datasetForm.description = ''
  datasetDialog.visible = true
  datasetFormRef.value?.clearValidate?.()
}

const openEdit = (): void => {
  const current = activeDataset.value
  if (!current) return
  datasetDialog.editingId = current.id
  datasetForm.name = current.name
  datasetForm.description = current.description
  datasetDialog.visible = true
  datasetFormRef.value?.clearValidate?.()
}

const submitDataset = async (): Promise<void> => {
  const valid = await datasetFormRef.value?.validate?.().catch(() => false)
  if (!valid) return
  try {
    if (datasetDialog.editingId) {
      await updateDataset(datasetDialog.editingId, { ...datasetForm })
      ElMessage.success('评测集已更新')
    } else {
      const created = await createDataset({ ...datasetForm })
      activeId.value = created.id
      ElMessage.success('评测集已创建')
    }
    datasetDialog.visible = false
    await loadDatasets()
    await loadRuns()
  } catch (error) {
    ElMessage.error(errorTextOf(error, '保存失败'))
  }
}

const removeActive = async (): Promise<void> => {
  const current = activeDataset.value
  if (!current) return
  try {
    await ElMessageBox.confirm(
      `删除评测集「${current.name}」？它的 ${current.cases.length} 个题目会一起删除，历史运行记录保留。`,
      '删除评测集',
      { type: 'warning', confirmButtonText: '删除', cancelButtonText: '取消' },
    )
  } catch {
    return
  }
  try {
    await deleteDataset(current.id)
    ElMessage.success('评测集已删除')
    activeId.value = ''
    await loadDatasets()
    await loadRuns()
  } catch (error) {
    ElMessage.error(errorTextOf(error, '删除失败'))
  }
}

// ---------------------------------------------------------------- 题目编辑

const casesVisible = ref(false)
const caseForm = reactive({ question: '', expected: '' })
const addingCase = ref(false)
const importingCases = ref(false)
const importInput = ref<HTMLInputElement | null>(null)

const canAddCase = computed(
  () => caseForm.question.trim().length > 0 && caseForm.expected.trim().length > 0,
)

const triggerImport = (): void => {
  importInput.value?.click()
}

interface ImportedCase {
  question: string
  expected: string
  line: number
}

/** 解析一行 CSV，支持双引号包裹、字段内逗号。 */
const parseCsvLine = (line: string): string[] => {
  const cells: string[] = []
  let cell = ''
  let quoted = false
  for (let index = 0; index < line.length; index += 1) {
    const char = line[index]
    if (char === '"') {
      if (quoted && line[index + 1] === '"') {
        cell += '"'
        index += 1
      } else {
        quoted = !quoted
      }
    } else if (char === ',' && !quoted) {
      cells.push(cell)
      cell = ''
    } else {
      cell += char
    }
  }
  cells.push(cell)
  return cells.map((item) => item.trim())
}

const isHeaderRow = (cells: string[]): boolean => {
  const first = (cells[0] ?? '').toLowerCase()
  const second = (cells[1] ?? '').toLowerCase()
  return (
    (first === 'question' || first === '问题') &&
    (second === 'expected' || second === '期望答案' || second === '答案')
  )
}

const buildImportedCase = (question: unknown, expected: unknown, line: number): ImportedCase => {
  const cleanQuestion = String(question ?? '').trim()
  const cleanExpected = String(expected ?? '').trim()
  if (!cleanQuestion) throw new Error(`第 ${line} 行缺少问题`)
  if (!cleanExpected) throw new Error(`第 ${line} 行缺少期望答案`)
  if (cleanQuestion.length > 200) throw new Error(`第 ${line} 行问题超过 200 字`)
  if (cleanExpected.length > 500) throw new Error(`第 ${line} 行期望答案超过 500 字`)
  return { question: cleanQuestion, expected: cleanExpected, line }
}

const parseImportFile = (text: string, fileName: string): ImportedCase[] => {
  const lower = fileName.toLowerCase()
  const rows: ImportedCase[] = []

  if (lower.endsWith('.json')) {
    let payload: unknown
    try {
      payload = JSON.parse(text)
    } catch {
      throw new Error('JSON 文件格式不正确')
    }
    const list = Array.isArray(payload)
      ? payload
      : Array.isArray((payload as { cases?: unknown[] })?.cases)
        ? ((payload as { cases: unknown[] }).cases)
        : Array.isArray((payload as { items?: unknown[] })?.items)
          ? ((payload as { items: unknown[] }).items)
          : null
    if (!list) throw new Error('JSON 需要是题目数组，或包含 cases/items 数组')
    list.forEach((item, index) => {
      const line = index + 1
      if (Array.isArray(item)) {
        rows.push(buildImportedCase(item[0], item[1], line))
        return
      }
      const record = (item ?? {}) as Record<string, unknown>
      rows.push(
        buildImportedCase(
          record.question ?? record.问题,
          record.expected ?? record.期望答案 ?? record.answer,
          line,
        ),
      )
    })
    return rows
  }

  const lines = text
    .split(/\r?\n/)
    .map((line, index) => ({ raw: line.trim(), line: index + 1 }))
    .filter(({ raw }) => raw.length > 0 && !raw.startsWith('#'))

  for (const { raw, line } of lines) {
    let cells: string[]
    if (raw.includes('\t')) {
      cells = raw.split('\t').map((item) => item.trim())
    } else if (raw.includes(',')) {
      cells = parseCsvLine(raw)
    } else if (raw.includes('，')) {
      cells = raw.split('，').map((item) => item.trim())
    } else {
      cells = parseCsvLine(raw)
    }
    if (isHeaderRow(cells)) continue
    if (cells.length < 2) {
      throw new Error(`第 ${line} 行格式应为「问题,期望答案」`)
    }
    rows.push(buildImportedCase(cells[0], cells.slice(1).join(','), line))
  }
  return rows
}

const handleImportFile = async (event: Event): Promise<void> => {
  const input = event.target as HTMLInputElement
  const file = input.files?.[0]
  input.value = ''
  if (!file) return
  if (file.size > 2 * 1024 * 1024) {
    ElMessage.warning('导入文件不能超过 2 MB')
    return
  }
  if (!/\.(csv|json|txt)$/i.test(file.name)) {
    ElMessage.warning('仅支持 CSV / JSON / TXT 文件')
    return
  }

  const current = activeDataset.value
  if (!current) return
  importingCases.value = true
  try {
    const text = await file.text()
    const cases = parseImportFile(text, file.name)
    if (!cases.length) {
      ElMessage.warning('文件里没有可导入的题目')
      return
    }
    if (cases.length > 500) {
      ElMessage.warning('一次最多导入 500 道题')
      return
    }

    let imported = 0
    for (const item of cases) {
      await addCase(current.id, { question: item.question, expected: item.expected })
      imported += 1
    }
    await loadDatasets()
    ElMessage.success(`已导入 ${imported} 道题`)
  } catch (error) {
    if (error instanceof Error && !('friendlyMessage' in error)) {
      ElMessage.error(error.message)
    } else {
      ElMessage.error(errorTextOf(error, '导入题目失败'))
    }
  } finally {
    importingCases.value = false
  }
}

const openCases = (): void => {
  if (!activeDataset.value) return
  caseForm.question = ''
  caseForm.expected = ''
  casesVisible.value = true
}

const submitCase = async (): Promise<void> => {
  const current = activeDataset.value
  if (!current || addingCase.value) return
  const question = caseForm.question.trim()
  const expected = caseForm.expected.trim()
  if (!question || !expected) {
    ElMessage.warning('请先填写问题和期望答案')
    return
  }
  addingCase.value = true
  try {
    await addCase(current.id, { question, expected })
    caseForm.question = ''
    caseForm.expected = ''
    await loadDatasets()
    ElMessage.success('题目已添加')
  } catch (error) {
    ElMessage.error(errorTextOf(error, '添加题目失败'))
  } finally {
    addingCase.value = false
  }
}

const dropCase = async (caseId: string): Promise<void> => {
  const current = activeDataset.value
  if (!current) return
  try {
    await removeCase(current.id, caseId)
    await loadDatasets()
    ElMessage.success('题目已删除')
  } catch (error) {
    ElMessage.error(errorTextOf(error, '删除题目失败'))
  }
}

// ---------------------------------------------------------------- 运行评测

const isLiveStatus = (status: EvalRun['status']): boolean =>
  status === 'running' || status === 'stopping'

/** 把轮询到的最新运行记录同步到列表和已打开的抽屉。 */
const mergeRun = (updated: EvalRun): void => {
  const index = runs.value.findIndex((item) => item.id === updated.id)
  if (index >= 0) runs.value[index] = updated
  else runs.value.unshift(updated)
  if (activeRun.value?.id === updated.id) activeRun.value = updated
}

/** 运行中的评测每 2 秒自动同步一次，保证刷新页面/从历史打开时抽屉也会更新。 */
let liveRunTimer: ReturnType<typeof setInterval> | null = null
let liveRunBusy = false

const stopLiveRunPolling = (): void => {
  if (liveRunTimer !== null) {
    clearInterval(liveRunTimer)
    liveRunTimer = null
  }
}

const ensureLiveRunPolling = (): void => {
  if (liveRunTimer !== null) return
  liveRunTimer = setInterval(() => {
    void refreshLiveRuns()
  }, 2000)
}

const refreshLiveRuns = async (): Promise<void> => {
  if (liveRunBusy || !activeId.value) return
  const hasLiveRun =
    runs.value.some((item) => isLiveStatus(item.status)) ||
    (activeRun.value ? isLiveStatus(activeRun.value.status) : false)
  if (!hasLiveRun) {
    stopLiveRunPolling()
    return
  }
  liveRunBusy = true
  try {
    await loadRuns(true)
    const current = activeRun.value
    if (current && isLiveStatus(current.status)) {
      const updated = await getRun(current.id).catch(() => null)
      if (updated) mergeRun(updated)
    }
    const stillLive =
      runs.value.some((item) => isLiveStatus(item.status)) ||
      (activeRun.value ? isLiveStatus(activeRun.value.status) : false)
    if (!stillLive) stopLiveRunPolling()
  } finally {
    liveRunBusy = false
  }
}

const waitForRun = async (
  runId: string,
  onUpdate?: (run: EvalRun) => void,
): Promise<EvalRun | null> => {
  // 逐题调用真实 RAG，单题实测约 30–60 秒；每秒拉一次运行记录，完成一题就刷新。
  let misses = 0
  for (let attempt = 0; attempt < 21600; attempt += 1) {
    await new Promise((resolve) => setTimeout(resolve, 1000))
    const run = await getRun(runId).catch(() => null)
    if (!run) {
      misses += 1
      if (misses >= 10) return null
      continue
    }
    misses = 0
    onUpdate?.(run)
    if (!isLiveStatus(run.status)) return run
  }
  return null
}

const startRun = async (): Promise<void> => {
  const current = activeDataset.value
  if (!current || runningId.value) return
  runningId.value = current.id
  try {
    const run = await runEval(current.id)
    mergeRun(run)
    openRun(run)
    ElMessage.info('评测已提交，运行中…')
    const finished = await waitForRun(run.id, mergeRun)
    await loadRuns()
    if (finished) mergeRun(finished)
    if (finished?.status === 'stopped') {
      ElMessage.warning(`评测已停止：完成 ${finished.processed}/${finished.total} 题`)
    } else if (finished) {
      ElMessage.success(
        `评测完成：通过 ${finished.passed}/${finished.total}，平均分 ${scoreText(finished.avgScore)} 分`,
      )
    } else {
      ElMessage.warning('评测还没结束，可在运行记录里查看进度或停止')
    }
  } catch (error) {
    ElMessage.error(errorTextOf(error, '运行评测失败'))
  } finally {
    runningId.value = ''
  }
}

const stopRun = async (run: EvalRun): Promise<void> => {
  if (!run || !['running', 'stopping'].includes(run.status)) return
  if (run.status === 'stopping') return
  try {
    await ElMessageBox.confirm(
      `停止评测「${run.datasetName}」？当前题目跑完后停止，已完成的结果会保留。`,
      '停止评测',
      { type: 'warning', confirmButtonText: '停止', cancelButtonText: '继续运行' },
    )
  } catch {
    return
  }
  try {
    await stopEval(run.id)
    ElMessage.info('已请求停止，等待当前题目结束…')
    await loadRuns()
  } catch (error) {
    ElMessage.error(errorTextOf(error, '停止评测失败'))
  }
}

// ---------------------------------------------------------------- 结果抽屉

const drawerVisible = ref(false)
const activeRun = ref<EvalRun | null>(null)
const resultFilter = ref<'all' | 'passed' | 'failed'>('all')

const openRun = (run: EvalRun): void => {
  activeRun.value = run
  resultFilter.value = 'all'
  drawerVisible.value = true
  if (isLiveStatus(run.status)) ensureLiveRunPolling()
}

// 页面刷新后，运行历史里可能已经有 running 记录；只要列表存在实时状态就自动刷新。
watch(
  () => runs.value.map((item) => `${item.id}:${item.status}`).join('|'),
  () => {
    const hasLive =
      runs.value.some((item) => isLiveStatus(item.status)) ||
      (activeRun.value ? isLiveStatus(activeRun.value.status) : false)
    if (hasLive) ensureLiveRunPolling()
    else stopLiveRunPolling()
  },
)

onUnmounted(stopLiveRunPolling)

const openRunById = async (runId: string): Promise<void> => {
  try {
    const run = await getRun(runId)
    openRun(run)
  } catch (error) {
    ElMessage.error(errorTextOf(error, '加载运行结果失败'))
  }
}

const visibleResults = computed<EvalResult[]>(() => {
  const results = activeRun.value?.results ?? []
  if (resultFilter.value === 'passed') return results.filter((item) => item.passed)
  if (resultFilter.value === 'failed') return results.filter((item) => !item.passed)
  return results
})

</script>

<template>
  <div class="eval">
    <header class="eval__head">
      <span class="eval__icon">
        <Icon icon="mdi:clipboard-check-outline" />
      </span>
      <div class="eval__head-text">
        <h1>问答评测中心</h1>
        <p>构建评测集 → 一键运行真实 RAG 跑题 → 度量召回命中 / 引用有效率 / 耗时</p>
      </div>

    </header>

    <div class="eval__body">
      <!-- 左：评测集 -->
      <aside class="eval__side">
        <div class="eval__side-head">
          <span>评测集 ({{ datasets.length }})</span>
          <el-button size="small" type="primary" @click="openCreate">新建</el-button>
        </div>
        <div v-loading="loading" class="eval__list">
          <button
            v-for="dataset in datasets"
            :key="dataset.id"
            class="ds"
            :class="{ 'is-active': dataset.id === activeId }"
            type="button"
            :title="`${dataset.name}（双击可改名）`"
            @click="selectDataset(dataset.id)"
            @dblclick="openEdit"
          >
            <span class="ds__name">{{ dataset.name }}</span>
            <span class="ds__hint">{{ sourceText(dataset) }}</span>
          </button>
          <p v-if="!loading && datasets.length === 0" class="eval__empty">
            还没有评测集，点右上角「新建」。
          </p>
        </div>
      </aside>

      <!-- 右：详情 + 运行历史 -->
      <section class="eval__main">
        <template v-if="activeDataset">
          <div class="eval__main-head">
            <div class="eval__main-title">
              <h2>{{ activeDataset.name }}</h2>
              <p>{{ activeDataset.description }}</p>
            </div>
            <div class="eval__main-actions">
              <el-button @click="openCases">编辑题目</el-button>
              <el-button type="primary" :loading="runningId === activeDataset.id" @click="startRun">
                <el-icon :size="13"><Icon icon="mdi:play-circle-outline" /></el-icon>
                运行评测
              </el-button>
              <el-button type="danger" plain @click="removeActive">
                <el-icon :size="13"><Icon icon="mdi:trash-can-outline" /></el-icon>
                删除
              </el-button>
            </div>
          </div>

          <div class="eval__section-head">
            <h3>运行历史</h3>
            <span v-if="runs.length === 0" class="eval__section-hint">还没有运行记录</span>
          </div>

          <el-table
            v-loading="loadingRuns"
            :data="runs"
            class="eval__table"
            row-key="id"
            @row-click="(row: EvalRun) => openRunById(row.id)"
          >
            <el-table-column label="时间" width="190">
              <template #default="{ row }">
                <span class="mono">{{ formatTime(row.startedAt) }}</span>
              </template>
            </el-table-column>
            <el-table-column label="状态" width="120">
              <template #default="{ row }">
                <span
                  class="run-status"
                  :class="`is-${EVAL_STATUS_META[row.status as EvalRun['status']].tone}`"
                >
                  {{ EVAL_STATUS_META[row.status as EvalRun['status']].label }}
                </span>
              </template>
            </el-table-column>
            <el-table-column label="进度" width="100">
              <template #default="{ row }">
                <span class="mono">{{ row.processed }}/{{ row.total }}</span>
              </template>
            </el-table-column>
            <el-table-column label="召回命中率" width="130">
              <template #default="{ row }">{{ percentText(row.recallRate) }}</template>
            </el-table-column>
            <el-table-column label="引用有效率" width="130">
              <template #default="{ row }">{{ percentText(row.citationRate) }}</template>
            </el-table-column>
            <el-table-column label="平均耗时">
              <template #default="{ row }">
                <span class="mono">{{ row.avgLatencyMs }} ms</span>
              </template>
            </el-table-column>
            <el-table-column label="操作" width="90">
              <template #default="{ row }">
                <el-button
                  v-if="row.status === 'running' || row.status === 'stopping'"
                  link
                  type="danger"
                  :loading="row.status === 'stopping'"
                  @click.stop="stopRun(row)"
                >
                  {{ row.status === 'stopping' ? '停止中' : '停止' }}
                </el-button>
                <span v-else class="eval__muted">—</span>
              </template>
            </el-table-column>
          </el-table>
        </template>

        <p v-else class="eval__empty eval__empty--main">左侧选一个评测集，或点「新建」创建。</p>
      </section>
    </div>

    <!-- 新建 / 编辑评测集 -->
    <el-dialog
      v-model="datasetDialog.visible"
      :title="datasetDialog.editingId ? '编辑评测集' : '新建评测集'"
      width="520px"
      class="eval-dialog"
      :close-on-click-modal="false"
    >
      <el-form
        ref="datasetFormRef"
        :model="datasetForm"
        :rules="datasetRules"
        label-position="top"
        @submit.prevent
      >
        <el-form-item label="名称" prop="name">
          <el-input
            v-model="datasetForm.name"
            maxlength="50"
            show-word-limit
            placeholder="例如 产品白皮书问答"
          />
        </el-form-item>
        <el-form-item label="描述" prop="description">
          <el-input
            v-model="datasetForm.description"
            type="textarea"
            :rows="3"
            maxlength="200"
            show-word-limit
            resize="none"
            placeholder="这些题目用来验证什么能力？"
          />
        </el-form-item>
      </el-form>
      <template #footer>
        <div class="eval__dialog-footer">
          <el-button @click="datasetDialog.visible = false">取消</el-button>
          <el-button type="primary" @click="submitDataset">确定</el-button>
        </div>
      </template>
    </el-dialog>

    <!-- 编辑题目 -->
    <el-dialog v-model="casesVisible" title="编辑题目" width="720px" class="eval-dialog">
      <div class="case-add">
        <el-input v-model="caseForm.question" maxlength="200" placeholder="问题" />
        <el-input v-model="caseForm.expected" maxlength="500" placeholder="期望答案" />
        <div class="case-add__actions">
          <el-button type="primary" :disabled="!canAddCase" :loading="addingCase" @click="submitCase">
            添加
          </el-button>
          <el-button :loading="importingCases" @click="triggerImport">导入</el-button>
          <input
            ref="importInput"
            class="case-add__file"
            type="file"
            accept=".csv,.json,.txt"
            @change="handleImportFile"
          />
        </div>
      </div>
      <p class="case-add__hint">
        支持 CSV / JSON / TXT；每行「问题,期望答案」，CSV 可带表头 question,expected，最多 500 道。
      </p>
      <el-table :data="activeDataset?.cases ?? []" max-height="360" size="small">
        <el-table-column type="index" width="48" />
        <el-table-column prop="question" label="问题" min-width="220" />
        <el-table-column prop="expected" label="期望答案" min-width="260" />
        <el-table-column label="操作" width="80">
          <template #default="{ row }">
            <el-button link type="danger" @click="dropCase(row.id)">删除</el-button>
          </template>
        </el-table-column>
      </el-table>
    </el-dialog>

    <!-- 运行结果 -->
    <el-drawer v-model="drawerVisible" size="760px" :title="activeRun?.datasetName ?? '运行结果'">
      <template v-if="activeRun">
        <div class="run-summary">
          <div class="run-summary__item">
            <span>发起时间</span>
            <strong class="mono">{{ formatTime(activeRun.startedAt) }}</strong>
          </div>
          <div class="run-summary__item">
            <span>状态</span>
            <strong :class="`run-status is-${EVAL_STATUS_META[activeRun.status].tone}`">
              {{ EVAL_STATUS_META[activeRun.status].label }}
            </strong>
          </div>
          <div class="run-summary__item">
            <span>完成进度</span>
            <strong class="mono">{{ activeRun.processed }}/{{ activeRun.total }} 题</strong>
          </div>
          <div class="run-summary__item">
            <span>平均分</span>
            <strong class="mono">{{ scoreText(activeRun.avgScore) }} 分</strong>
          </div>
          <div class="run-summary__item">
            <span>召回命中率</span>
            <strong>{{ percentText(activeRun.recallRate) }}</strong>
          </div>
          <div class="run-summary__item">
            <span>引用有效率</span>
            <strong>{{ percentText(activeRun.citationRate) }}</strong>
          </div>
          <div class="run-summary__item">
            <span>平均耗时</span>
            <strong class="mono">{{ activeRun.avgLatencyMs }} ms</strong>
          </div>
        </div>
        <el-alert
          v-if="activeRun.error"
          :title="activeRun.error"
          type="warning"
          :closable="false"
          show-icon
          class="run-alert"
        />

        <div class="run-filter">
          <el-radio-group v-model="resultFilter" size="small">
            <el-radio-button value="all">全部 {{ activeRun.results.length }}</el-radio-button>
            <el-radio-button value="passed">通过 {{ activeRun.passed }}</el-radio-button>
            <el-radio-button value="failed">
              未通过 {{ activeRun.processed - activeRun.passed }}
            </el-radio-button>
          </el-radio-group>
          <span
            class="run-filter__hint"
            title="答案命中：期望答案完整出现在回答中；关键词覆盖：期望答案关键词命中比例；文本相似：回答与期望答案的字面相似度"
          >
            通过线：≥ {{ passLineText }} 分（覆盖 60% · 命中 25% · 相似 15%）
          </span>
        </div>

        <el-table :data="visibleResults" size="small" max-height="440">
          <el-table-column prop="question" label="问题" min-width="180" />
          <el-table-column label="期望答案 / 实际回答" min-width="240">
            <template #default="{ row }">
              <p class="cell-expected">{{ row.expected }}</p>
              <p class="cell-answer">{{ row.answer }}</p>
            </template>
          </el-table-column>
          <el-table-column label="得分" width="190">
            <template #default="{ row }">
              <span class="mono">{{ scoreText(row.score) }} 分</span>
              <span
                v-if="row.answerMatch !== undefined"
                class="score-breakdown"
                title="命中：期望答案完整出现在回答中；覆盖：关键词命中比例；相似：回答与期望答案的字面相似度"
              >
                命中{{ percentText(row.answerMatch) }} · 覆盖{{ percentText(row.keywordCoverage ?? 0) }} ·
                相似{{ percentText(row.textSimilarity ?? 0) }}
              </span>
            </template>
          </el-table-column>
          <el-table-column label="是否通过" width="92">
            <template #default="{ row }">
              <el-tag :type="row.passed ? 'success' : 'danger'" size="small" effect="plain">
                {{ row.passed ? '通过' : '未通过' }}
              </el-tag>
            </template>
          </el-table-column>
        </el-table>
      </template>
    </el-drawer>
  </div>
</template>

<style scoped lang="scss">
@use '../assets/styles/variables' as *;

.eval {
  max-width: 1120px;
  margin: 0 auto;
  display: flex;
  flex-direction: column;
  gap: $space-3;

  &__head {
    display: flex;
    align-items: center;
    gap: $space-2;
  }

  &__icon {
    display: inline-flex;
    align-items: center;
    justify-content: center;
    width: 30px;
    height: 30px;
    border-radius: 8px;
    background: rgba(79, 70, 229, 0.1);
    color: $primary;
    font-size: 18px;
  }

  &__head-text {
    flex: 1;
    min-width: 0;

    h1 {
      margin: 0;
      font-size: 17px;
      font-weight: 600;
      color: $text-primary;
    }

    p {
      margin: 2px 0 0;
      font-size: 11px;
      color: $text-secondary;
    }
  }

  &__head-actions {
    display: flex;
    align-items: center;
    gap: $space-2;
  }

  &__ghost {
    padding: 4px 10px;
    border: 1px solid $border-color;
    border-radius: $radius-sm;
    background: $bg-card;
    color: $text-secondary;
    font-size: 12px;
    cursor: pointer;

    &:hover {
      color: $primary;
      border-color: rgba(79, 70, 229, 0.4);
    }
  }

  &__body {
    display: grid;
    grid-template-columns: 268px minmax(0, 1fr);
    gap: $space-3;
    align-items: start;
  }

  &__side,
  &__main {
    background: $bg-card;
    border: 1px solid $border-color;
    border-radius: $radius-md;
    box-shadow: $shadow-sm;
  }

  &__side {
    padding: $space-3;
  }

  &__side-head {
    display: flex;
    align-items: center;
    justify-content: space-between;
    gap: $space-2;
    margin-bottom: $space-2;
    font-size: 13px;
    font-weight: 600;
    color: $text-primary;
  }

  &__list {
    display: flex;
    flex-direction: column;
    gap: 4px;
    min-height: 60px;
  }

  &__main {
    padding: $space-4;
    min-height: 300px;
  }

  &__main-head {
    display: flex;
    align-items: flex-start;
    justify-content: space-between;
    gap: $space-3;
    padding-bottom: $space-3;
    border-bottom: 1px solid $border-color;
  }

  &__main-title {
    min-width: 0;

    h2 {
      margin: 0;
      font-size: 15px;
      font-weight: 600;
      color: $text-primary;
    }

    p {
      margin: 4px 0 0;
      font-size: 11px;
      line-height: 1.6;
      color: $text-secondary;
    }
  }

  &__main-actions {
    display: flex;
    align-items: center;
    gap: $space-2;
    flex-shrink: 0;
  }

  &__section-head {
    display: flex;
    align-items: baseline;
    gap: $space-2;
    margin: $space-4 0 $space-2;

    h3 {
      margin: 0;
      font-size: 13px;
      font-weight: 600;
      color: $text-primary;
    }
  }

  &__section-hint {
    font-size: 11px;
    color: $text-secondary;
  }

  &__table {
    width: 100%;
    cursor: pointer;

    :deep(th.el-table__cell) {
      background: #f8f9fd;
      font-weight: 500;
      font-size: 12px;
      color: $text-secondary;
    }

    :deep(.el-table__cell) {
      font-size: 12px;
    }
  }

  &__empty {
    margin: $space-2 0 0;
    font-size: 12px;
    color: $text-secondary;

    &--main {
      padding: $space-6 0;
      text-align: center;
    }
  }

  &__dialog-footer {
    display: flex;
    justify-content: flex-end;
    gap: $space-2;
  }

  @media (max-width: $bp-md) {
    &__body {
      grid-template-columns: 1fr;
    }

    &__main-head {
      flex-direction: column;
    }
  }
}

// 左侧评测集条目
.ds {
  display: flex;
  flex-direction: column;
  gap: 2px;
  width: 100%;
  padding: 8px 10px;
  border: none;
  border-left: 3px solid transparent;
  border-radius: $radius-sm;
  background: transparent;
  text-align: left;
  cursor: pointer;
  transition: background 0.15s ease;

  &:hover {
    background: rgba(79, 70, 229, 0.05);
  }

  &.is-active {
    border-left-color: $primary;
    background: rgba(79, 70, 229, 0.09);
  }

  &__name {
    font-size: 13px;
    color: $text-primary;
  }

  &__hint {
    font-size: 11px;
    color: $text-secondary;
  }
}

// 运行状态（照设计稿直接显示原始状态字，颜色区分）
.run-status {
  font-size: 12px;

  &.is-completed {
    color: $success;
  }

  &.is-running {
    color: #d97706;
  }

  &.is-stopping {
    color: #d97706;
  }

  &.is-stopped {
    color: $danger;
  }

  &.is-failed {
    color: $danger;
  }
}

.eval__muted {
  color: $text-secondary;
  font-size: 12px;
}

.run-alert {
  margin-bottom: $space-2;
}

.mono {
  font-family: ui-monospace, SFMono-Regular, Menlo, Consolas, 'Courier New', monospace;
  font-size: 12px;
}

// 题目编辑
.case-add {
  display: grid;
  grid-template-columns: minmax(0, 1fr) minmax(0, 1.2fr) auto;
  gap: $space-2;
  margin-bottom: $space-1;
}

.case-add__actions {
  display: flex;
  gap: $space-1;
}

.case-add__file {
  display: none;
}

.case-add__hint {
  margin: 0 0 $space-2;
  color: var(--el-text-color-secondary);
  font-size: 12px;
}

// 运行结果抽屉
.run-summary {
  display: grid;
  grid-template-columns: repeat(auto-fit, minmax(120px, 1fr));
  gap: $space-2;
  padding: $space-3;
  margin-bottom: $space-3;
  border-radius: $radius-md;
  background: #f8f9fd;

  &__item {
    display: flex;
    flex-direction: column;
    gap: 2px;

    span {
      font-size: 11px;
      color: $text-secondary;
    }

    strong {
      font-size: 13px;
      font-weight: 600;
      color: $text-primary;
    }
  }
}

.run-filter {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: $space-2;
  margin-bottom: $space-2;

  &__hint {
    flex-shrink: 0;
    font-size: 11px;
    color: $text-secondary;
    white-space: nowrap;
  }
}

.score-breakdown {
  display: block;
  margin-top: 2px;
  font-size: 10px;
  line-height: 1.4;
  color: $text-secondary;
  white-space: nowrap;
}

.cell-expected {
  margin: 0;
  font-size: 12px;
  color: $text-primary;
}

.cell-answer {
  margin: 2px 0 0;
  font-size: 12px;
  color: $text-secondary;
}
</style>
