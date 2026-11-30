<script setup lang="ts">
/**
 * 意图路由实验台。
 *
 * 这个页面不是线上聊天入口，而是把本地意图模块的三层能力摊开：
 * 看阈值/模型/数据集状态，手输一条问题跑完整 L1→L2→L3，
 * 再跑固定用例对照期望，最后展示已有离线评测指标。
 */
import { computed, onMounted, ref } from 'vue'
import { Icon } from '@iconify/vue'
import { ElMessage } from 'element-plus'

import {
  ACTION_META,
  INTENT_LABELS,
  SOURCE_META,
  classifyIntent,
  getIntentOverview,
  runIntentCases,
  type IntentAction,
  type IntentCaseResult,
  type IntentDecision,
  type IntentExample,
  type IntentOverview,
} from '@/api/intent'
import type { ApiError } from '@/api/http'
import { isUnauthorized } from '@/api/http'

defineOptions({ name: 'IntentView' })

type CaseRow = IntentExample & {
  actual?: IntentDecision
  passed?: boolean
}

type StepState = 'idle' | 'hit' | 'miss' | 'skipped' | 'low' | 'unavailable' | 'done'

const overview = ref<IntentOverview | null>(null)
const loading = ref(false)
const loadError = ref('')
const question = ref('我要退款')
const decision = ref<IntentDecision | null>(null)
const classifying = ref(false)
const casesLoading = ref(false)
const caseRun = ref<{ total: number; passed: number; failed: number } | null>(null)
const caseResults = ref<Record<string, IntentCaseResult>>({})

const caseRows = computed<CaseRow[]>(() => {
  const rows = overview.value?.cases ?? []
  return rows.map((row) => {
    const result = caseResults.value[row.id]
    return {
      ...row,
      actual: result?.actual,
      passed: result?.passed,
    }
  })
})

const passCount = computed(() => caseRun.value?.passed ?? 0)
const failedCount = computed(() => caseRun.value?.failed ?? 0)

const evalMetrics = computed(() => overview.value?.eval?.metrics ?? null)
const evalLatency = computed(() => overview.value?.eval?.latency_ms ?? null)

const modelState = computed(() => {
  const model = overview.value?.model
  if (!model) return { label: '未检查', tone: 'info' as const }
  if (!model.exists) return { label: '模型未找到', tone: 'danger' as const }
  return { label: '模型就绪', tone: 'success' as const }
})

const errorTextOf = (error: unknown, fallback: string): string => {
  if (error && typeof error === 'object' && 'friendlyMessage' in error) {
    const message = (error as ApiError).friendlyMessage
    if (message) return message
  }
  if (error instanceof Error && error.message) return error.message
  return fallback
}

const percent = (value: number | undefined): string =>
  `${Math.round((value ?? 0) * 100)}%`

const formatMs = (value: number | undefined): string => {
  if (value === undefined || value === null) return '—'
  if (value < 10) return `${value.toFixed(1)} ms`
  return `${Math.round(value)} ms`
}

const intentLabel = (intent: string | null | undefined): string => {
  if (!intent) return '未识别'
  return INTENT_LABELS[intent] ?? intent
}

const sourceLabel = (source: string | undefined): string =>
  source ? (SOURCE_META[source as keyof typeof SOURCE_META]?.label ?? source) : '—'

const setQuestion = (text: string): void => {
  question.value = text
}

async function loadOverview(): Promise<void> {
  loading.value = true
  loadError.value = ''
  try {
    overview.value = await getIntentOverview()
  } catch (error) {
    if (isUnauthorized(error)) return
    loadError.value = errorTextOf(error, '意图概览加载失败')
    ElMessage.error(loadError.value)
  } finally {
    loading.value = false
  }
}

async function runClassify(): Promise<void> {
  const text = question.value.trim()
  if (!text) {
    // 空问题本身就是一个合法测试：应该直接 handoff，不加载模型。
    decision.value = await doClassify('')
    return
  }
  classifying.value = true
  try {
    decision.value = await doClassify(text)
  } finally {
    classifying.value = false
  }
}

async function doClassify(text: string): Promise<IntentDecision | null> {
  try {
    return await classifyIntent(text)
  } catch (error) {
    if (isUnauthorized(error)) return null
    ElMessage.error(errorTextOf(error, '意图分类失败'))
    return null
  }
}

async function runAllCases(): Promise<void> {
  casesLoading.value = true
  try {
    const result = await runIntentCases()
    caseRun.value = { total: result.total, passed: result.passed, failed: result.failed }
    const map: Record<string, IntentCaseResult> = {}
    for (const row of result.results) map[row.id] = row
    caseResults.value = map
    ElMessage.success(`用例完成：${result.passed}/${result.total} 通过`)
  } catch (error) {
    if (!isUnauthorized(error)) {
      ElMessage.error(errorTextOf(error, '测试用例运行失败'))
    }
  } finally {
    casesLoading.value = false
  }
}

/** 把单条 decision 拆成三层状态，用于右侧流水线。 */
const pipeline = computed(() => {
  const d = decision.value
  if (!d) {
    return [
      { key: 'L1', title: '关键词预筛', state: 'idle' as StepState, detail: '等待运行' },
      { key: 'L2', title: '本地小模型', state: 'idle' as StepState, detail: '等待运行' },
      { key: 'L3', title: '置信度兜底', state: 'idle' as StepState, detail: '等待运行' },
    ]
  }
  const empty = !d.question?.trim()
  const l1State: StepState = d.source === 'l1' ? 'hit' : empty ? 'skipped' : 'miss'
  const l2State: StepState =
    empty || d.source === 'l1'
      ? 'skipped'
      : d.source === 'l2'
        ? 'hit'
        : d.model_available
          ? 'low'
          : 'unavailable'
  return [
    {
      key: 'L1',
      title: '关键词预筛',
      state: l1State,
      detail:
        l1State === 'hit'
          ? `命中：${d.matched_rules.join('、') || '强信号'}`
          : l1State === 'skipped'
            ? '空问题，跳过预筛'
            : '未命中强信号，转 L2',
    },
    {
      key: 'L2',
      title: '本地小模型',
      state: l2State,
      detail:
        l2State === 'hit'
          ? `模型输出：${intentLabel(d.intent)}（${percent(d.confidence)}）`
          : l2State === 'low'
            ? `置信度未达执行线：${percent(d.confidence)}`
            : l2State === 'unavailable'
              ? '模型不可用，直接兜底'
              : l2State === 'skipped'
                ? d.source === 'l1'
                  ? 'L1 已短路，未加载模型'
                  : '空问题，未加载模型'
                : '未调用',
    },
    {
      key: 'L3',
      title: '置信度兜底',
      state: 'done',
      detail: `决策：${ACTION_META[d.action].label} · ${ACTION_META[d.action].description}`,
    },
  ]
})

const stepTone: Record<StepState, string> = {
  idle: 'is-idle',
  hit: 'is-hit',
  miss: 'is-miss',
  skipped: 'is-skipped',
  low: 'is-low',
  unavailable: 'is-error',
  done: 'is-done',
}

const stepLabel: Record<StepState, string> = {
  idle: '待运行',
  hit: '命中',
  miss: '未命中',
  skipped: '已跳过',
  low: '低置信',
  unavailable: '不可用',
  done: '已决策',
}

const actionMeta = (action: string) => ACTION_META[action as IntentAction]
const stepToneOf = (state: string): string => stepTone[state as StepState] ?? 'is-idle'
const stepLabelOf = (state: string): string => stepLabel[state as StepState] ?? state

onMounted(() => {
  void loadOverview()
})
</script>

<template>
  <section class="intent-page">
    <header class="intent-head">
      <div class="intent-head__title">
        <div class="intent-head__icon">
          <Icon icon="mdi:sitemap-outline" />
        </div>
        <div>
          <h1>意图路由实验台</h1>
          <p>L1 关键词 → L2 本地小模型 → L3 置信度兜底；展示真实决策与固定用例</p>
        </div>
      </div>
      <div class="intent-head__badges">
        <el-tag :type="overview?.enabled ? 'success' : 'info'" effect="plain">
          生产开关：{{ overview?.enabled ? '已开启' : '已关闭' }}
        </el-tag>
        <el-tag type="warning" effect="plain">本页强制启用</el-tag>
      </div>
    </header>

    <el-alert
      v-if="loadError"
      :title="loadError"
      type="error"
      show-icon
      :closable="false"
      class="intent-alert"
    />
    <el-alert
      v-else-if="overview && !overview.enabled"
      title="生产开关 INTENT_ENABLED 未开启；本页实验台为了演示会强制启用，不影响真实聊天链路。"
      type="info"
      show-icon
      :closable="false"
      class="intent-alert"
    />
    <el-alert
      v-if="overview && !overview.model.exists"
      title="本地模型路径不存在，L2 会直接降级为 handoff；请检查 INTENT_MODEL_PATH。"
      type="error"
      show-icon
      :closable="false"
      class="intent-alert"
    />

    <div v-loading="loading" class="intent-status">
      <div class="status-card">
        <span class="status-card__label">本地模型</span>
        <strong>{{ overview?.model.path?.split(/[\\/]/).pop() ?? '—' }}</strong>
        <el-tag :type="modelState.tone" size="small" effect="plain">{{ modelState.label }}</el-tag>
        <small>{{ overview?.model.device ?? '—' }} · 超时 {{ overview?.model.timeout_ms ?? '—' }} ms</small>
      </div>
      <div class="status-card">
        <span class="status-card__label">执行阈值</span>
        <strong>{{ overview?.thresholds.high_threshold ?? '—' }} / {{ overview?.thresholds.low_threshold ?? '—' }}</strong>
        <small>高/低置信 · 间距 ≥ {{ overview?.thresholds.min_margin ?? '—' }}</small>
      </div>
      <div class="status-card">
        <span class="status-card__label">回归集</span>
        <strong>{{ overview?.dataset.total ?? '—' }} 条</strong>
        <small>6 类 · L1 规则 {{ overview?.rules.total ?? '—' }} 条</small>
      </div>
      <div class="status-card">
        <span class="status-card__label">离线 holdout</span>
        <strong>{{ evalMetrics?.total ?? '—' }} 条</strong>
        <small>错误执行 {{ percent(evalMetrics?.wrong_execute_rate) }}</small>
      </div>
    </div>

    <div class="intent-grid">
      <div class="intent-main">
        <el-card shadow="never" class="intent-card">
          <template #header>
            <div class="card-head">
              <div>
                <strong>单条分类</strong>
                <span>自由输入，查看 L1 → L2 → L3 的完整决策</span>
              </div>
              <el-tag size="small" effect="plain" type="info">首次 L2 加载约 20 秒</el-tag>
            </div>
          </template>

          <div class="intent-input">
            <el-input
              v-model="question"
              type="textarea"
              :rows="3"
              maxlength="1000"
              show-word-limit
              placeholder="例如：我要退款 / 我的订单到哪了？ / 我要投诉"
              @keydown.ctrl.enter="runClassify"
            />
            <div class="intent-input__actions">
              <div class="intent-samples">
                <el-button link type="primary" @click="setQuestion('我要退款')">退款</el-button>
                <el-button link type="primary" @click="setQuestion('我的订单到哪了？')">订单</el-button>
                <el-button link type="primary" @click="setQuestion('我要投诉，退款一直不到账')">投诉</el-button>
                <el-button link type="primary" @click="setQuestion('请问，我想问个别的事')">L2 示例</el-button>
                <el-button link type="primary" @click="setQuestion('')">空问题</el-button>
              </div>
              <el-button type="primary" :loading="classifying" @click="runClassify">
                <el-icon><Icon icon="mdi:play-circle-outline" /></el-icon>
                开始分类
              </el-button>
            </div>
          </div>

          <div v-if="decision" class="decision">
            <div class="decision__top">
              <div class="decision__intent">
                <span class="decision__eyebrow">{{ sourceLabel(decision.source) }}</span>
                <strong>{{ intentLabel(decision.intent) }}</strong>
                <span class="decision__question">{{ decision.question || '（空问题）' }}</span>
              </div>
              <el-tag :type="actionMeta(decision.action).tone" size="large" effect="plain">
                {{ actionMeta(decision.action).label }}
              </el-tag>
            </div>

            <div class="decision__metrics">
              <div><span>置信度</span><strong>{{ percent(decision.confidence) }}</strong></div>
              <div><span>耗时</span><strong>{{ formatMs(decision.latency_ms) }}</strong></div>
              <div><span>本地模型</span><strong>{{ decision.model_available ? '已调用' : '未调用' }}</strong></div>
              <div><span>旁路</span><strong>{{ decision.bypassed ? '是' : '否' }}</strong></div>
            </div>

            <div v-if="decision.matched_rules.length" class="decision__rules">
              <span>命中规则</span>
              <el-tag
                v-for="rule in decision.matched_rules"
                :key="rule"
                size="small"
                effect="plain"
                type="success"
              >
                {{ rule }}
              </el-tag>
            </div>

            <div v-if="decision.top2.length" class="decision__top2">
              <div class="top2-row" v-for="item in decision.top2" :key="item.intent">
                <span>{{ intentLabel(item.intent) }}</span>
                <el-progress
                  :percentage="Math.round(item.probability * 100)"
                  :show-text="false"
                  :stroke-width="6"
                />
                <strong>{{ percent(item.probability) }}</strong>
              </div>
            </div>

            <p class="decision__reason">{{ decision.reason }}</p>
          </div>

          <div v-else class="decision-empty">
            <Icon icon="mdi:format-list-checks" />
            输入问题后点击「开始分类」
          </div>
        </el-card>

        <el-card shadow="never" class="intent-card">
          <template #header>
            <div class="card-head">
              <div>
                <strong>固定测试用例</strong>
                <span>与单元测试同源的 L1/L3 用例；L2 请用上方自由输入验证</span>
              </div>
              <div class="case-head__right">
                <el-tag v-if="caseRun" size="small" :type="failedCount ? 'danger' : 'success'" effect="plain">
                  {{ passCount }}/{{ caseRun.total }} 通过
                </el-tag>
                <el-button size="small" type="primary" plain :loading="casesLoading" @click="runAllCases">
                  运行全部用例
                </el-button>
              </div>
            </div>
          </template>

          <el-table :data="caseRows" size="small" class="case-table" empty-text="暂无测试用例">
            <el-table-column label="测试用例" min-width="250">
              <template #default="{ row }">
                <div class="case-title">{{ row.title }}</div>
                <div class="case-question">{{ row.question || '（空问题）' }}</div>
                <div class="case-note">{{ row.note }}</div>
              </template>
            </el-table-column>
            <el-table-column label="预期" width="150">
              <template #default="{ row }">
                <div class="case-expect">
                  <span>{{ row.expected_intent ? intentLabel(row.expected_intent) : '无意图' }}</span>
                  <el-tag size="small" :type="actionMeta(row.expected_action).tone" effect="plain">
                    {{ actionMeta(row.expected_action).label }}
                  </el-tag>
                </div>
              </template>
            </el-table-column>
            <el-table-column label="实际" width="210">
              <template #default="{ row }">
                <template v-if="row.actual">
                  <div class="case-actual">
                    <el-tag size="small" :type="actionMeta(row.actual.action).tone" effect="plain">
                      {{ actionMeta(row.actual.action).label }}
                    </el-tag>
                    <span>{{ intentLabel(row.actual.intent) }}</span>
                  </div>
                  <div class="case-actual__sub">
                    {{ sourceLabel(row.actual.source) }} · {{ percent(row.actual.confidence) }} ·
                    {{ formatMs(row.actual.latency_ms) }}
                  </div>
                </template>
                <span v-else class="case-pending">未运行</span>
              </template>
            </el-table-column>
            <el-table-column label="结果" width="90" align="center">
              <template #default="{ row }">
                <el-tag
                  v-if="row.passed !== undefined"
                  :type="row.passed ? 'success' : 'danger'"
                  effect="dark"
                  size="small"
                >
                  {{ row.passed ? '通过' : '失败' }}
                </el-tag>
                <span v-else class="case-pending">—</span>
              </template>
            </el-table-column>
          </el-table>
        </el-card>
      </div>

      <aside class="intent-side">
        <el-card shadow="never" class="intent-card">
          <template #header>
            <div class="card-head">
              <div>
                <strong>三层流水线</strong>
                <span>L1 规则 → L2 模型 → L3 裁决</span>
              </div>
            </div>
          </template>
          <div class="pipeline">
            <div
              v-for="step in pipeline"
              :key="step.key"
              class="pipeline__step"
              :class="stepToneOf(step.state)"
            >
              <div class="pipeline__marker">{{ step.key }}</div>
              <div class="pipeline__body">
                <div class="pipeline__title">
                  <strong>{{ step.title }}</strong>
                  <span>{{ stepLabelOf(step.state) }}</span>
                </div>
                <p>{{ step.detail }}</p>
              </div>
            </div>
          </div>
          <p class="pipeline__hint">
            L1 命中会短路；L2 首次加载约 20 秒；L3 只给动作建议，不直接执行业务。
          </p>
        </el-card>

        <el-card shadow="never" class="intent-card">
          <template #header>
            <div class="card-head">
              <div>
                <strong>离线评测</strong>
                <span>来自 eval_results.json</span>
              </div>
              <el-tag size="small" type="info" effect="plain">历史结果</el-tag>
            </div>
          </template>
          <div v-if="evalMetrics" class="eval-grid">
            <div><span>holdout</span><strong>{{ evalMetrics.total }}</strong></div>
            <div><span>执行</span><strong>{{ evalMetrics.execute }}</strong></div>
            <div><span>澄清</span><strong>{{ evalMetrics.clarify }}</strong></div>
            <div><span>转人工</span><strong>{{ evalMetrics.handoff }}</strong></div>
            <div><span>L1 覆盖</span><strong>{{ percent(evalMetrics.l1_coverage) }}</strong></div>
            <div><span>L2 调用</span><strong>{{ percent(evalMetrics.l2_call_rate) }}</strong></div>
            <div><span>错误执行</span><strong class="is-warn">{{ percent(evalMetrics.wrong_execute_rate) }}</strong></div>
            <div><span>L2 P50</span><strong>{{ formatMs(evalLatency?.l2_p50) }}</strong></div>
          </div>
          <el-empty v-else description="暂无离线评测结果" :image-size="54" />
          <p class="pipeline__hint">
            离线结果不会在页面打开时自动重跑；运行 180 条 holdout 需要较长时间。
          </p>
        </el-card>

        <el-card shadow="never" class="intent-card">
          <template #header>
            <div class="card-head">
              <div>
                <strong>数据集分布</strong>
                <span>{{ overview?.dataset.total ?? 0 }} 条回归样本</span>
              </div>
            </div>
          </template>
          <div class="class-list">
            <div v-for="(count, key) in overview?.dataset.class_counts ?? {}" :key="key" class="class-row">
              <span>{{ INTENT_LABELS[key] ?? key }}</span>
              <div class="class-bar">
                <i :style="{ width: `${Math.max(8, (count / 75) * 100)}%` }" />
              </div>
              <strong>{{ count }}</strong>
            </div>
          </div>
        </el-card>
      </aside>
    </div>
  </section>
</template>

<style scoped lang="scss">
.intent-page {
  display: flex;
  flex-direction: column;
  gap: 16px;
  color: var(--el-text-color-primary);
}

.intent-head {
  display: flex;
  justify-content: space-between;
  align-items: flex-start;
  gap: 16px;

  &__title {
    display: flex;
    align-items: center;
    gap: 12px;

    h1 {
      margin: 0 0 4px;
      font-size: 22px;
    }

    p {
      margin: 0;
      color: var(--el-text-color-secondary);
      font-size: 13px;
    }
  }

  &__icon {
    display: grid;
    place-items: center;
    width: 42px;
    height: 42px;
    border-radius: 12px;
    color: #5b6cf9;
    background: #eef0ff;
    font-size: 23px;
  }

  &__badges {
    display: flex;
    gap: 8px;
    flex-wrap: wrap;
    justify-content: flex-end;
  }
}

.intent-alert {
  border-radius: 10px;
}

.intent-status {
  display: grid;
  grid-template-columns: repeat(4, minmax(0, 1fr));
  gap: 12px;
}

.status-card {
  display: flex;
  flex-direction: column;
  gap: 5px;
  padding: 14px 16px;
  border: 1px solid var(--el-border-color-lighter);
  border-radius: 10px;
  background: var(--el-bg-color);

  &__label {
    color: var(--el-text-color-secondary);
    font-size: 12px;
  }

  strong {
    font-size: 16px;
    word-break: break-all;
  }

  small {
    color: var(--el-text-color-placeholder);
    font-size: 12px;
  }

  .el-tag {
    align-self: flex-start;
  }
}

.intent-grid {
  display: grid;
  grid-template-columns: minmax(0, 1fr) 330px;
  gap: 16px;
  align-items: start;
}

.intent-main,
.intent-side {
  display: flex;
  flex-direction: column;
  gap: 16px;
  min-width: 0;
}

.intent-card {
  border-radius: 10px;

  :deep(.el-card__header) {
    padding: 14px 16px;
  }

  :deep(.el-card__body) {
    padding: 16px;
  }
}

.card-head {
  display: flex;
  align-items: flex-start;
  justify-content: space-between;
  gap: 12px;

  > div:first-child {
    display: flex;
    flex-direction: column;
    gap: 4px;
  }

  strong {
    font-size: 15px;
  }

  span {
    color: var(--el-text-color-secondary);
    font-size: 12px;
  }
}

.intent-input {
  display: flex;
  flex-direction: column;
  gap: 10px;

  &__actions {
    display: flex;
    align-items: center;
    justify-content: space-between;
    gap: 12px;
    flex-wrap: wrap;
  }
}

.intent-samples {
  display: flex;
  gap: 2px;
  flex-wrap: wrap;
}

.chat-card {
  overflow: hidden;
}

.chat-window {
  display: flex;
  flex-direction: column;
  gap: 18px;
  min-height: 330px;
  max-height: 560px;
  overflow-y: auto;
  padding: 20px;
  border: 1px solid #edf0f8;
  border-radius: 10px;
  background: linear-gradient(180deg, #f7f9ff 0%, #fbfcff 100%);
}

.chat-row {
  display: flex;
  align-items: flex-start;
  gap: 9px;

  &--user {
    justify-content: flex-end;
  }

  &--bot {
    align-items: flex-start;
  }
}

.chat-avatar {
  display: grid;
  place-items: center;
  flex: 0 0 34px;
  width: 34px;
  height: 34px;
  border-radius: 50%;
  font-size: 19px;

  &--user {
    color: #fff;
    background: #5b6cf9;
  }

  &--bot {
    color: #5b6cf9;
    background: #e9ecff;
  }
}

.chat-content {
  display: flex;
  flex-direction: column;
  gap: 10px;
  min-width: 0;
  max-width: calc(100% - 44px);
  flex: 1;
}

.chat-bubble {
  width: fit-content;
  max-width: 100%;
  padding: 11px 14px;
  border-radius: 13px;
  font-size: 14px;
  line-height: 1.75;
  word-break: break-word;

  &--user {
    color: #fff;
    border-bottom-right-radius: 3px;
    background: #5b6cf9;
    box-shadow: 0 4px 10px rgb(91 108 249 / 16%);
  }

  &--bot {
    width: 100%;
    border: 1px solid #e8ebf7;
    border-bottom-left-radius: 3px;
    background: #fff;
    box-shadow: 0 3px 10px rgb(30 40 80 / 4%);
  }

  &__meta {
    display: flex;
    align-items: center;
    gap: 8px;
    flex-wrap: wrap;
    margin-top: 8px;
    padding-top: 8px;
    border-top: 1px dashed #edf0f8;
    color: var(--el-text-color-placeholder);
    font-size: 11px;
  }
}

.chat-reply {
  margin: 0;
  white-space: pre-wrap;
}

.chat-empty {
  display: flex;
  flex-direction: column;
  align-items: center;
  justify-content: center;
  gap: 7px;
  min-height: 290px;
  color: var(--el-text-color-secondary);
  text-align: center;

  &__icon {
    display: grid;
    place-items: center;
    width: 54px;
    height: 54px;
    border-radius: 16px;
    color: #5b6cf9;
    background: #eef0ff;
    font-size: 29px;
  }

  strong {
    color: var(--el-text-color-primary);
    font-size: 15px;
  }

  span {
    max-width: 360px;
    font-size: 12px;
    line-height: 1.7;
  }
}

.route-process {
  padding: 12px 14px;
  border: 1px solid #e3e8ff;
  border-radius: 10px;
  background: #fbfcff;

  &__head {
    display: flex;
    align-items: flex-start;
    justify-content: space-between;
    gap: 12px;

    > div {
      display: flex;
      flex-direction: column;
      gap: 3px;
    }

    strong {
      font-size: 13px;
    }

    span {
      color: var(--el-text-color-secondary);
      font-size: 11px;
    }
  }
}

.pipeline--inline {
  display: grid;
  grid-template-columns: repeat(3, minmax(0, 1fr));
  gap: 10px;
  margin-top: 12px;

  .pipeline__step {
    gap: 7px;
    padding: 0;

    &::before {
      display: none;
    }
  }

  .pipeline__marker {
    flex: 0 0 27px;
    width: 27px;
    height: 27px;
    font-size: 10px;
  }

  .pipeline__body {
    padding-top: 1px;
  }

  .pipeline__title {
    flex-direction: column;
    align-items: flex-start;
    gap: 2px;

    strong {
      font-size: 12px;
    }

    span {
      font-size: 10px;
    }
  }

  .pipeline__body p {
    margin-top: 4px;
    font-size: 11px;
    line-height: 1.55;
  }
}

.route-rules {
  display: flex;
  align-items: center;
  gap: 6px;
  flex-wrap: wrap;
  margin-top: 10px;

  > span:first-child {
    color: var(--el-text-color-secondary);
    font-size: 11px;
  }
}

.route-reason {
  margin: 10px 0 0;
  padding-top: 9px;
  border-top: 1px dashed #e8ebf7;
  color: var(--el-text-color-placeholder);
  font-size: 11px;
  line-height: 1.6;
}

.intent-input--chat {
  margin-top: 16px;
  padding-top: 16px;
  border-top: 1px solid var(--el-border-color-lighter);
}

@media (max-width: 780px) {
  .pipeline--inline {
    grid-template-columns: 1fr;
  }

  .chat-window {
    padding: 14px;
  }

  .chat-content {
    max-width: calc(100% - 44px);
  }
}

.decision {
  margin-top: 18px;
  padding: 16px;
  border: 1px solid #dfe3ff;
  border-radius: 10px;
  background: linear-gradient(180deg, #f8f9ff 0%, #ffffff 100%);

  &__top {
    display: flex;
    align-items: flex-start;
    justify-content: space-between;
    gap: 16px;
  }

  &__intent {
    display: flex;
    flex-direction: column;
    gap: 4px;
    min-width: 0;
  }

  &__eyebrow {
    width: fit-content;
    padding: 2px 7px;
    border-radius: 5px;
    color: #5b6cf9;
    background: #e9ecff;
    font-size: 11px;
  }

  &__intent strong {
    font-size: 20px;
  }

  &__question {
    color: var(--el-text-color-secondary);
    font-size: 13px;
    word-break: break-all;
  }

  &__metrics {
    display: grid;
    grid-template-columns: repeat(4, minmax(0, 1fr));
    gap: 8px;
    margin-top: 14px;

    > div {
      display: flex;
      flex-direction: column;
      gap: 2px;
      padding: 8px 10px;
      border-radius: 7px;
      background: #fff;
      border: 1px solid var(--el-border-color-lighter);
    }

    span {
      color: var(--el-text-color-secondary);
      font-size: 11px;
    }

    strong {
      font-size: 14px;
    }
  }

  &__reason {
    margin: 12px 0 0;
    padding: 9px 11px;
    border-radius: 7px;
    color: #555b7a;
    background: #f1f3ff;
    font-size: 13px;
    line-height: 1.6;
  }

  &__rules {
    display: flex;
    align-items: center;
    gap: 6px;
    flex-wrap: wrap;
    margin-top: 10px;

    > span:first-child {
      color: var(--el-text-color-secondary);
      font-size: 12px;
    }
  }

  &__top2 {
    display: flex;
    flex-direction: column;
    gap: 7px;
    margin-top: 12px;
  }
}

.top2-row {
  display: grid;
  grid-template-columns: 100px minmax(0, 1fr) 48px;
  align-items: center;
  gap: 8px;
  font-size: 12px;

  span {
    color: var(--el-text-color-secondary);
    overflow: hidden;
    text-overflow: ellipsis;
    white-space: nowrap;
  }

  strong {
    text-align: right;
  }
}

.decision-empty {
  display: flex;
  align-items: center;
  justify-content: center;
  gap: 8px;
  min-height: 120px;
  margin-top: 16px;
  border: 1px dashed var(--el-border-color);
  border-radius: 9px;
  color: var(--el-text-color-placeholder);
  font-size: 13px;
}

.case-head__right {
  display: flex;
  align-items: center;
  gap: 8px;
  flex-wrap: wrap;
  justify-content: flex-end;
}

.case-table {
  width: 100%;
}

.case-title {
  font-weight: 600;
}

.case-question {
  margin-top: 2px;
  color: var(--el-text-color-regular);
  font-size: 12px;
}

.case-note {
  margin-top: 3px;
  color: var(--el-text-color-placeholder);
  font-size: 11px;
  line-height: 1.5;
}

.case-expect,
.case-actual {
  display: flex;
  align-items: center;
  gap: 6px;
  flex-wrap: wrap;
  font-size: 12px;
}

.case-actual__sub {
  margin-top: 4px;
  color: var(--el-text-color-secondary);
  font-size: 11px;
}

.case-pending {
  color: var(--el-text-color-placeholder);
  font-size: 12px;
}

.pipeline {
  display: flex;
  flex-direction: column;
  gap: 0;

  &__step {
    position: relative;
    display: flex;
    gap: 10px;
    padding-bottom: 18px;

    &:not(:last-child)::before {
      content: '';
      position: absolute;
      left: 17px;
      top: 32px;
      bottom: 0;
      width: 1px;
      background: var(--el-border-color-lighter);
    }

    &:last-child {
      padding-bottom: 0;
    }
  }

  &__marker {
    z-index: 1;
    display: grid;
    place-items: center;
    flex: 0 0 34px;
    width: 34px;
    height: 34px;
    border: 1px solid var(--el-border-color);
    border-radius: 50%;
    color: var(--el-text-color-secondary);
    background: #fff;
    font-size: 11px;
    font-weight: 700;
  }

  &__body {
    min-width: 0;
    padding-top: 2px;

    p {
      margin: 4px 0 0;
      color: var(--el-text-color-secondary);
      font-size: 12px;
      line-height: 1.55;
    }
  }

  &__title {
    display: flex;
    align-items: center;
    justify-content: space-between;
    gap: 8px;

    strong {
      font-size: 13px;
    }

    span {
      color: var(--el-text-color-placeholder);
      font-size: 11px;
    }
  }

  &__step.is-hit &__marker {
    border-color: #67c23a;
    color: #529b2e;
    background: #f0f9eb;
  }

  &__step.is-done &__marker {
    border-color: #5b6cf9;
    color: #5b6cf9;
    background: #eef0ff;
  }

  &__step.is-low &__marker {
    border-color: #e6a23c;
    color: #b88230;
    background: #fdf6ec;
  }

  &__step.is-error &__marker {
    border-color: #f56c6c;
    color: #c45656;
    background: #fef0f0;
  }

  &__step.is-skipped &__marker {
    color: var(--el-text-color-placeholder);
    background: #f5f7fa;
  }

  &__hint {
    margin: 12px 0 0;
    color: var(--el-text-color-placeholder);
    font-size: 11px;
    line-height: 1.6;
  }
}

.eval-grid {
  display: grid;
  grid-template-columns: repeat(2, minmax(0, 1fr));
  gap: 8px;

  > div {
    display: flex;
    flex-direction: column;
    gap: 2px;
    padding: 8px 10px;
    border-radius: 7px;
    background: #f7f8fc;
  }

  span {
    color: var(--el-text-color-secondary);
    font-size: 11px;
  }

  strong {
    font-size: 15px;

    &.is-warn {
      color: #d48806;
    }
  }
}

.class-list {
  display: flex;
  flex-direction: column;
  gap: 8px;
}

.class-row {
  display: grid;
  grid-template-columns: 100px minmax(0, 1fr) 26px;
  align-items: center;
  gap: 8px;
  font-size: 12px;

  > span {
    overflow: hidden;
    text-overflow: ellipsis;
    white-space: nowrap;
    color: var(--el-text-color-secondary);
  }

  > strong {
    text-align: right;
    font-size: 12px;
  }
}

.class-bar {
  height: 7px;
  border-radius: 99px;
  background: #eef0f7;
  overflow: hidden;

  i {
    display: block;
    height: 100%;
    border-radius: inherit;
    background: linear-gradient(90deg, #7b88ff, #5b6cf9);
  }
}

@media (max-width: 1100px) {
  .intent-grid {
    grid-template-columns: 1fr;
  }

  .intent-status {
    grid-template-columns: repeat(2, minmax(0, 1fr));
  }
}

@media (max-width: 640px) {
  .intent-head {
    flex-direction: column;
  }

  .intent-status {
    grid-template-columns: 1fr;
  }

  .decision__metrics {
    grid-template-columns: repeat(2, minmax(0, 1fr));
  }

  .intent-input__actions {
    align-items: stretch;
    flex-direction: column;

    .el-button {
      width: 100%;
    }
  }
}
</style>
