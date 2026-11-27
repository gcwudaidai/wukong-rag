<script setup lang="ts">
/**
 * 法务审查页
 *
 * 左：TipTap 富文本编辑器（正文段落全部是自定义的 clauseParagraph 节点）
 * 右：ReviewSidePanel 风险条款列表
 * 顶：上传 docx / 导出下载 / 撤销 / 重置
 *
 * 交互链路：点风险项 → 正文 scrollIntoView 定位到对应 [data-clause-id]；
 * 点「一键应用修订」→ 用建议文本替换该条款段落，并把节点标成已修订（绿色条）。
 */
import { onMounted, ref, watch } from 'vue'
import { EditorContent, useEditor } from '@tiptap/vue-3'
import StarterKit from '@tiptap/starter-kit'
import Placeholder from '@tiptap/extension-placeholder'
import { Icon } from '@iconify/vue'
import { ElMessage } from 'element-plus'
import type { UploadFile } from 'element-plus'

import ReviewSidePanel from '@/components/legal/ReviewSidePanel.vue'
import { ClauseFlash, ClauseParagraph, flashPluginKey } from '@/components/legal/clauseParagraph'
import {
  applyPatches,
  downloadContract,
  exportContract,
  getContracts,
  ingestLegalKnowledge,
  uploadContract,
  type LegalContract,
  type RiskItem,
  type RiskLevel,
} from '@/api/legal'

defineOptions({ name: 'LegalView' })

const contract = ref<LegalContract | null>(null)
const risks = ref<RiskItem[]>([])
const activeClause = ref<string | null>(null)
const applyingId = ref<string | null>(null)
const loading = ref(false)
const uploading = ref(false)
const exporting = ref(false)

/** 合同加载时可能编辑器还没创建，先存着 */
let pendingHtml = ''

const editor = useEditor({
  // TipTap v3 的 useEditor 在 onMounted 里才 new Editor，所以 SSR 天然安全；
  // 这也意味着首屏必须处理 editor 尚未就绪的情况（见下面 watch(editor)）
  content: '',
  extensions: [
    // paragraph 必须保留：StarterKit 的 listItem 内容声明里依赖它，
    // 关掉会让 schema 校验抛 `No node type or group 'paragraph' found`。
    // clauseParagraph 只认 p[data-clause-id]，两者不会抢同一段 HTML。
    StarterKit,
    ClauseParagraph,
    ClauseFlash,
    Placeholder.configure({ placeholder: '上传合同或直接在这里粘贴条款正文…' }),
  ],
  editorProps: {
    attributes: { class: 'legal__prose', spellcheck: 'false' },
  },
})

const escapeHtml = (text: string): string =>
  text.replace(/[&<>"]/g, (char) => ({ '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;' })[char] ?? char)

/** 把结构化合同渲染成带 data-clause-id 的 HTML，交给 clauseParagraph 解析 */
const buildContractHtml = (value: LegalContract): string => {
  const riskByClause = new Map(value.risks.map((risk) => [risk.clauseId, risk]))
  const head = [
    `<h2>${escapeHtml(value.title)}</h2>`,
    `<p>甲方：${escapeHtml(value.partyA)}</p>`,
    `<p>乙方：${escapeHtml(value.partyB)}</p>`,
    `<p>签订日期：${escapeHtml(value.signDate)}</p>`,
  ].join('')

  const body = value.clauses
    .map((clause) => {
      const risk = riskByClause.get(clause.id)
      const attrs = [
        `data-clause-id="${clause.id}"`,
        `data-clause-title="${escapeHtml(clause.title)}"`,
        risk ? `data-risk="${risk.level}"` : '',
        risk?.resolved ? 'data-resolved="true"' : '',
      ]
        .filter(Boolean)
        .join(' ')
      return `<p><strong class="clause-title">${escapeHtml(clause.title)}</strong></p><p ${attrs}>${escapeHtml(clause.content)}</p>`
    })
    .join('')

  return head + body
}

const setEditorContent = (html: string): void => {
  if (editor.value) {
    editor.value.commands.setContent(html, { emitUpdate: false })
  } else {
    pendingHtml = html
  }
}

// 编辑器就绪后把暂存正文灌进去
watch(editor, (instance) => {
  if (instance && pendingHtml) {
    instance.commands.setContent(pendingHtml, { emitUpdate: false })
    pendingHtml = ''
  }
})

const applyContract = (data: LegalContract): void => {
  contract.value = data
  risks.value = data.risks.map((risk) => ({ ...risk }))
  activeClause.value = null
  setEditorContent(buildContractHtml(data))
}

const loadContract = async (): Promise<void> => {
  loading.value = true
  try {
    const list = await getContracts()
    if (list.length > 0) {
      applyContract(list[0])
    } else {
      contract.value = null
      risks.value = []
      setEditorContent('')
    }
  } catch (err) {
    ElMessage.error((err as Error).message || '合同加载失败')
  } finally {
    loading.value = false
  }
}

onMounted(() => {
  void loadContract()
})

// ---- 定位 ----
/** 上一次闪烁的清理定时器，连点风险项时要清掉，否则高亮会提前消失 */
let flashTimer = 0

const scrollToClause = (clauseId: string): void => {
  const instance = editor.value
  if (!instance) return

  const target = instance.view.dom.querySelector<HTMLElement>(`p[data-clause-id="${clauseId}"]`)
  target?.scrollIntoView({ behavior: 'smooth', block: 'center' })

  // 用 Decoration 做高亮（直接改 DOM class 会被编辑器重绘抹掉）
  instance.view.dispatch(instance.state.tr.setMeta(flashPluginKey, clauseId))
  window.clearTimeout(flashTimer)
  flashTimer = window.setTimeout(() => {
    const current = editor.value
    if (current) current.view.dispatch(current.state.tr.setMeta(flashPluginKey, null))
  }, 1400)
}

const selectRisk = (clauseId: string): void => {
  activeClause.value = clauseId
  scrollToClause(clauseId)
}

// ---- 应用修订 ----
const applyRisk = async (risk: RiskItem): Promise<void> => {
  if (!contract.value || risk.resolved || applyingId.value) return
  applyingId.value = risk.id

  try {
    const result = await applyPatches(contract.value.id, [risk.id])
    applyContract(result.contract)
    activeClause.value = risk.clauseId
    scrollToClause(risk.clauseId)
    ElMessage.success(`已应用修订：${risk.title}`)
  } catch (err) {
    ElMessage.error((err as Error).message || '应用失败')
  } finally {
    applyingId.value = null
  }
}

// ---- 工具栏 ----
const handleUpload = async (uploadFile: UploadFile): Promise<void> => {
  const file = uploadFile.raw
  if (!file) return
  if (!/\.docx$/i.test(file.name)) {
    ElMessage.warning('仅支持 .docx 格式的合同文件')
    return
  }
  uploading.value = true
  try {
    const data = await uploadContract(file)
    applyContract(data)
    ElMessage.success(`已解析「${file.name}」，共识别 ${data.clauses.length} 条条款、${data.risks.length} 条风险`)
  } catch (err) {
    ElMessage.error((err as Error).message || '合同解析失败')
  } finally {
    uploading.value = false
  }
}

const ingestingKnowledge = ref(false)
const handleKnowledgeUpload = async (uploadFile: UploadFile): Promise<void> => {
  const file = uploadFile.raw
  if (!file) return
  ingestingKnowledge.value = true
  try {
    const result = await ingestLegalKnowledge(file)
    ElMessage.success(`「${result.fileName}」已入库，共 ${result.chunks} 个切片`)
  } catch (err) {
    ElMessage.error((err as Error).message || '法规入库失败')
  } finally {
    ingestingKnowledge.value = false
  }
}

const downloadBlob = (blob: Blob, filename: string): void => {
  const url = URL.createObjectURL(blob)
  const link = document.createElement('a')
  link.href = url
  link.download = filename
  document.body.appendChild(link)
  link.click()
  link.remove()
  URL.revokeObjectURL(url)
}

const handleExport = async (): Promise<void> => {
  if (!contract.value) return
  exporting.value = true
  try {
    const result = await exportContract(contract.value.id)
    const blob = await downloadContract(contract.value.id)
    downloadBlob(blob, result.fileName)
    ElMessage.success('审查意见已导出')
  } catch (err) {
    ElMessage.error((err as Error).message || '导出失败')
  } finally {
    exporting.value = false
  }
}

const handleUndo = (): void => {
  editor.value?.chain().focus().undo().run()
}

const handleReload = (): void => {
  void loadContract()
  ElMessage.info('已重新加载最新修订版本')
}

const openRiskCount = (level: RiskLevel): number =>
  risks.value.filter((risk) => risk.level === level && !risk.resolved).length
</script>

<template>
  <div class="legal">
    <header class="legal__head">
      <div class="legal__head-text">
        <div class="legal__title-row">
          <span class="legal__accent" />
          <h1>法务审查</h1>
        </div>
        <p>{{ contract?.title ?? '暂无合同，请上传 docx 开始审查' }}</p>
      </div>

      <div class="legal__toolbar">
        <el-upload
          :auto-upload="false"
          :show-file-list="false"
          accept=".docx"
          :on-change="handleUpload"
          class="legal__upload"
        >
          <el-button :loading="uploading">
            <el-icon :size="14"><Icon icon="mdi:cloud-upload-outline" /></el-icon>
            上传合同 docx
          </el-button>
        </el-upload>

        <el-upload
          :auto-upload="false"
          :show-file-list="false"
          accept=".pdf,.txt,.md,.docx,.xlsx,.xls"
          :on-change="handleKnowledgeUpload"
          class="legal__upload"
        >
          <el-button :loading="ingestingKnowledge">
            <el-icon :size="14"><Icon icon="mdi:bookshelf" /></el-icon>
            法规入库
          </el-button>
        </el-upload>

        <el-button :loading="exporting" :disabled="!contract" @click="handleExport">
          <el-icon :size="14"><Icon icon="mdi:download-outline" /></el-icon>
          导出下载
        </el-button>

        <el-button text :disabled="!contract" @click="handleUndo">撤销</el-button>
        <el-button text :disabled="!contract" @click="handleReload">刷新</el-button>
      </div>
    </header>

    <div v-if="contract" class="legal__meta">
      <span>甲方：{{ contract.partyA }}</span>
      <span>乙方：{{ contract.partyB }}</span>
      <span>签订日期：{{ contract.signDate }}</span>
      <span>条款 {{ contract.clauses.length }} 条</span>
      <span class="legal__meta-risk">
        <el-icon :size="12"><Icon icon="mdi:shield-alert-outline" /></el-icon>
        风险 {{ risks.filter((risk) => !risk.resolved).length }} 条（高 {{ openRiskCount('high') }} · 中
        {{ openRiskCount('medium') }} · 低 {{ openRiskCount('low') }}）
      </span>
      <span v-if="contract.fileName" class="legal__meta-file">
        <el-icon :size="12"><Icon icon="mdi:file-word-outline" /></el-icon>
        {{ contract.fileName }}
      </span>
    </div>

    <div class="legal__body">
      <section v-loading="loading" class="legal__editor-card">
        <div class="legal__doc-head">
          <p class="legal__doc-title">合同正文</p>
          <p class="legal__doc-hint">可直接编辑；左侧色条表示风险等级，绿色为已修订</p>
        </div>
        <div class="legal__doc">
          <EditorContent :editor="editor" />
        </div>
      </section>

      <ReviewSidePanel
        :risks="risks"
        :active-clause-id="activeClause"
        :applying-id="applyingId"
        @select="selectRisk"
        @apply="applyRisk"
      />
    </div>
  </div>
</template>

<style scoped lang="scss">
@use '../assets/styles/variables' as *;

.legal {
  display: flex;
  flex-direction: column;
  height: calc(100vh - 56px - #{$space-4} * 2);
  min-height: 520px;
  max-width: 1320px;
  margin: 0 auto;
  border: 1px solid $border-color;
  border-radius: $radius-lg;
  background: $bg-card;
  overflow: hidden;
}

.legal__head {
  display: flex;
  align-items: flex-start;
  gap: $space-4;
  padding: $space-4 $space-5 $space-3;
  border-bottom: 1px solid $border-color;
  background: $bg-card;
  flex-shrink: 0;
}

.legal__head-text {
  flex: 1;
  min-width: 0;

  p {
    margin: 4px 0 0;
    font-size: 12px;
    color: $text-secondary;
  }
}

.legal__title-row {
  display: flex;
  align-items: center;
  gap: 8px;

  h1 {
    margin: 0;
    font-size: 22px;
    font-weight: 700;
    line-height: 1.3;
    color: $text-primary;
  }
}

.legal__accent {
  width: 4px;
  height: 18px;
  flex-shrink: 0;
  border-radius: 2px;
  background: $primary;
}

.legal__toolbar {
  display: flex;
  align-items: center;
  gap: $space-2;
  flex-wrap: wrap;
  padding-top: 2px;
}

.legal__upload {
  display: inline-flex;
}

.legal__meta {
  display: flex;
  align-items: center;
  flex-wrap: wrap;
  gap: $space-2 $space-4;
  padding: $space-2 $space-5;
  border-bottom: 1px solid $border-color;
  background: #fafbfe;
  font-size: 12px;
  color: $text-secondary;
  flex-shrink: 0;
}

.legal__meta-risk {
  display: inline-flex;
  align-items: center;
  gap: 4px;
  color: $danger;
}

.legal__meta-file {
  display: inline-flex;
  align-items: center;
  gap: 4px;
  margin-left: auto;
  color: $primary;
}

.legal__body {
  display: flex;
  flex: 1;
  min-height: 0;
}

.legal__editor-card {
  display: flex;
  flex-direction: column;
  flex: 1;
  min-width: 0;
  min-height: 0;
  background: #f8f9fd;
}

.legal__doc-head {
  display: flex;
  align-items: baseline;
  justify-content: space-between;
  gap: $space-3;
  padding: $space-2 $space-5 0;
  flex-shrink: 0;
}

.legal__doc-title {
  margin: 0;
  font-size: 12px;
  font-weight: 600;
  color: $text-primary;
}

.legal__doc-hint {
  margin: 0;
  font-size: 11px;
  color: #9aa3b2;
}

.legal__doc {
  flex: 1;
  min-height: 0;
  overflow-y: auto;
  padding: $space-3 $space-5 $space-6;
}

// ---- 正文排版 ----
.legal__prose {
  outline: none;
  font-size: 14px;
  line-height: 1.95;
  color: $text-primary;
  scroll-margin-top: 80px;

  :deep() {
    h2 {
      margin: 0 0 $space-3;
      font-size: 18px;
      font-weight: 700;
      text-align: center;
      color: $text-primary;
    }

    p {
      margin: 0 0 12px;
      padding-left: 12px;
      border-left: 3px solid transparent;
      border-radius: 2px;
      scroll-margin: 90px;
      transition: background 0.2s ease, border-color 0.2s ease;

      strong.clause-title {
        display: block;
        margin-bottom: 2px;
        font-weight: 600;
        color: $text-primary;
      }
    }

    p[data-clause-id] {
      letter-spacing: 0.01em;
    }

    p[data-risk='high'] {
      border-left-color: rgba(220, 38, 38, 0.55);
      background: linear-gradient(90deg, rgba(220, 38, 38, 0.06), transparent 65%);
    }

    p[data-risk='medium'] {
      border-left-color: rgba(217, 119, 6, 0.6);
      background: linear-gradient(90deg, rgba(217, 119, 6, 0.07), transparent 65%);
    }

    p[data-risk='low'] {
      border-left-color: rgba(148, 163, 184, 0.7);
      background: linear-gradient(90deg, rgba(148, 163, 184, 0.1), transparent 65%);
    }

    p[data-resolved='true'] {
      border-left-color: rgba(22, 163, 74, 0.65);
      background: linear-gradient(90deg, rgba(22, 163, 74, 0.08), transparent 65%);
    }

    p.is-flash {
      animation: clause-flash 1.4s ease;
    }

    p.ProseMirror-selectednode {
      outline: 2px solid rgba(79, 70, 229, 0.4);
    }

    .is-editor-empty:first-child::before {
      content: attr(data-placeholder);
      float: left;
      height: 0;
      color: #b0b7c3;
      pointer-events: none;
    }
  }
}

@keyframes clause-flash {
  0% {
    background-color: rgba(79, 70, 229, 0.18);
  }

  100% {
    background-color: transparent;
  }
}

@media (max-width: $bp-lg) {
  .legal__body {
    flex-direction: column;
  }

  .legal {
    height: auto;
    min-height: 0;
  }

  .legal__doc {
    max-height: 60vh;
  }
}
</style>
