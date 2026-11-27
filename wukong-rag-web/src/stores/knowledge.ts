/**
 * 知识库上下文（智能助手左侧栏的「知识库」下拉框 ↔ 资料管理页面 共用）
 *
 * 两处必须读同一个 store，才能做到：
 * - 下拉框与资料管理页展示同一份知识库列表（新建/删除后同步）
 * - 在任意一处切换，另一处能感知到当前选中的知识库
 */
import { computed, ref } from 'vue'
import { defineStore } from 'pinia'

import { fetchKnowledgeBases } from '@/api/upload'

export interface KnowledgeOption {
  id: string
  name: string
}

/** 下拉框里的「全部知识库」用空字符串表示，便于直接当查询参数 */
export const ALL_KNOWLEDGE_ID = ''

export const ALL_KNOWLEDGE_OPTION: KnowledgeOption = { id: ALL_KNOWLEDGE_ID, name: '全部知识库' }

export const useKnowledgeStore = defineStore('knowledge', () => {
  const items = ref<KnowledgeOption[]>([])
  const currentId = ref<string>(ALL_KNOWLEDGE_ID)
  const loading = ref(false)
  const loaded = ref(false)

  /** 下拉选项：第一项固定是「全部知识库」 */
  const options = computed<KnowledgeOption[]>(() => [ALL_KNOWLEDGE_OPTION, ...items.value])

  const currentName = computed(
    () => options.value.find((item) => item.id === currentId.value)?.name ?? ALL_KNOWLEDGE_OPTION.name,
  )

  const isAll = computed(() => currentId.value === ALL_KNOWLEDGE_ID)

  /** 资料管理页加载到数据后调用，保证下拉框与卡片列表同源 */
  function sync(entries: KnowledgeOption[]): void {
    items.value = entries.map((item) => ({ id: item.id, name: item.name }))
    loaded.value = true
    // 选中的知识库被删掉了 → 退回「全部知识库」
    if (currentId.value && !items.value.some((item) => item.id === currentId.value)) {
      currentId.value = ALL_KNOWLEDGE_ID
    }
  }

  async function load(force = false): Promise<void> {
    if (loading.value) return
    if (loaded.value && !force) return
    loading.value = true
    try {
      const knowledgeBases = await fetchKnowledgeBases()
      sync(knowledgeBases.map((item) => ({ id: item.id, name: item.name })))
    } catch {
      // 拉取失败时保留「全部知识库」这一项，页面不至于空白
      items.value = []
    } finally {
      loading.value = false
    }
  }

  function setCurrent(id: string): void {
    currentId.value = items.value.some((item) => item.id === id) ? id : ALL_KNOWLEDGE_ID
  }

  return { items, currentId, loading, loaded, options, currentName, isAll, sync, load, setCurrent }
})
