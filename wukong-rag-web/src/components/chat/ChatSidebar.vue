<script setup lang="ts">
import { computed, onMounted, ref } from 'vue'
import { ElMessage, ElMessageBox } from 'element-plus'
import { Icon } from '@iconify/vue'

import { useChatStore } from '@/stores/chat'
import { useKnowledgeStore } from '@/stores/knowledge'
import { useUserStore } from '@/stores/user'
import type { ChatSession } from '@/api/chatSessions'

defineOptions({ name: 'ChatSidebar' })

const emit = defineEmits<{ collapse: [] }>()

const chat = useChatStore()
const userStore = useUserStore()
const knowledgeStore = useKnowledgeStore()
const keyword = ref('')

onMounted(() => {
  void knowledgeStore.load()
})

/** 切换知识库：只是给提问加一个检索范围，历史会话不受影响 */
const onKnowledgeChange = () => {
  ElMessage.success(`已切换到「${knowledgeStore.currentName}」`)
}

/** 按分组过滤关键词（标题或最后一条消息不好取，这里只匹配标题） */
const filteredGroups = computed(() =>
  chat.groupedSessions
    .map((group) => ({
      ...group,
      items: group.items.filter((session) =>
        keyword.value.trim() ? session.title.includes(keyword.value.trim()) : true,
      ),
    }))
    .filter((group) => group.items.length > 0),
)

async function onCreate() {
  const session = await chat.createSession()
  if (!session) return
  keyword.value = ''
}

async function onDelete(session: ChatSession) {
  try {
    await ElMessageBox.confirm(`确定删除「${session.title}」吗？删除后不可恢复。`, '删除会话', {
      type: 'warning',
      confirmButtonText: '删除',
      cancelButtonText: '取消',
    })
  } catch {
    return // 用户取消
  }
  await chat.removeSession(session.id)
}
</script>

<template>
  <aside class="side">
    <header class="side__head">
      <span class="side__logo">
        <el-icon :size="15"><Icon icon="mdi:chat-processing-outline" /></el-icon>
      </span>
      <span class="side__title">知识问答</span>
      <button class="side__collapse" type="button" title="收起侧栏" @click="emit('collapse')">
        <Icon icon="mdi:chevron-double-left" />
      </button>
    </header>

    <button class="side__new" type="button" :disabled="chat.loadingSessions" @click="onCreate">
      <Icon icon="mdi:plus" />
      <span>添加对话</span>
    </button>

    <div class="side__kb">
      <span class="side__kb-label">知识库</span>
      <el-select
        v-model="knowledgeStore.currentId"
        class="side__kb-select"
        size="small"
        placeholder="全部知识库"
        @change="onKnowledgeChange"
      >
        <el-option v-for="item in knowledgeStore.options" :key="item.id" :label="item.name" :value="item.id" />
      </el-select>
    </div>

    <div class="side__search">
      <el-icon :size="14"><Icon icon="mdi:magnify" /></el-icon>
      <input v-model="keyword" type="search" placeholder="搜索对话" />
    </div>

    <div class="side__list">
      <template v-for="group in filteredGroups" :key="group.key">
        <p class="side__group">{{ group.label }}</p>
        <div
          v-for="session in group.items"
          :key="session.id"
          class="side__item"
          :class="{ 'is-active': session.id === chat.currentId }"
          role="button"
          tabindex="0"
          @click="chat.selectSession(session.id)"
          @keydown.enter="chat.selectSession(session.id)"
        >
          <el-icon class="side__item-icon" :size="15"><Icon icon="mdi:message-text-outline" /></el-icon>
          <span class="side__item-title">{{ session.title }}</span>
          <button class="side__item-del" type="button" title="删除会话" @click.stop="onDelete(session)">
            <Icon icon="mdi:trash-can-outline" />
          </button>
        </div>
      </template>

      <p v-if="!filteredGroups.length" class="side__empty">
        {{ keyword ? '没有匹配的会话' : '还没有会话，点上方「添加对话」开始' }}
      </p>
    </div>

    <footer class="side__foot">
      <p class="side__company">深圳市柠檬智联科技有限公司</p>
      <div class="side__user">
        <el-avatar :size="28" class="side__avatar">{{ userStore.initials || '悟' }}</el-avatar>
        <div class="side__user-text">
          <span class="side__name">{{ userStore.user?.displayName ?? '未登录' }}</span>
          <span class="side__dept">{{ userStore.user?.departmentName ?? '未分配部门' }}</span>
        </div>
        <button class="side__setting" type="button" title="设置">
          <Icon icon="mdi:cog-outline" />
        </button>
      </div>
    </footer>
  </aside>
</template>

<style scoped lang="scss">
@use '../../assets/styles/variables' as *;

.side {
  display: flex;
  flex-direction: column;
  width: 268px;
  flex-shrink: 0;
  height: 100%;
  background: $bg-card;
  border-right: 1px solid $border-color;

  &__head {
    display: flex;
    align-items: center;
    gap: $space-2;
    height: 52px;
    padding: 0 $space-3 0 $space-4;
    flex-shrink: 0;
  }

  &__logo {
    display: inline-flex;
    align-items: center;
    justify-content: center;
    width: 24px;
    height: 24px;
    border-radius: 7px;
    background: rgba(79, 70, 229, 0.12);
    color: $primary;
  }

  &__title {
    flex: 1;
    font-size: 14px;
    font-weight: 600;
    color: $text-primary;
  }

  &__collapse {
    display: inline-flex;
    align-items: center;
    justify-content: center;
    width: 24px;
    height: 24px;
    border: none;
    border-radius: $radius-sm;
    background: transparent;
    color: $text-secondary;
    cursor: pointer;
    font-size: 15px;

    &:hover {
      background: $bg-body;
      color: $primary;
    }
  }

  &__new {
    display: flex;
    align-items: center;
    justify-content: center;
    gap: 6px;
    margin: 0 $space-4 $space-4;
    height: 38px;
    border: none;
    border-radius: 10px;
    background: linear-gradient(135deg, #6366f1 0%, $primary 100%);
    box-shadow: 0 6px 16px rgba(79, 70, 229, 0.28);
    color: #fff;
    font-size: 13px;
    font-weight: 600;
    cursor: pointer;
    transition: transform 0.15s ease, box-shadow 0.15s ease;

    &:hover:not(:disabled) {
      transform: translateY(-1px);
      box-shadow: 0 8px 20px rgba(79, 70, 229, 0.34);
    }

    &:disabled {
      opacity: 0.6;
      cursor: not-allowed;
    }
  }

  &__kb {
    display: flex;
    align-items: center;
    justify-content: space-between;
    padding: 0 $space-4 $space-2;
    flex-shrink: 0;
  }

  &__kb-label {
    font-size: 12px;
    color: $text-secondary;
    flex-shrink: 0;
  }

  &__kb-select {
    flex: 1;
    min-width: 0;
    max-width: 150px;

    :deep(.el-select__wrapper) {
      min-height: 26px;
      padding: 0 8px;
      border-radius: $radius-sm;
      background: transparent;
      box-shadow: none;
      font-size: 12px;
    }

    :deep(.el-select__wrapper.is-focused) {
      box-shadow: 0 0 0 1px $primary inset;
    }

    :deep(.el-select__placeholder) {
      color: $text-primary;
    }
  }

  &__search {
    display: flex;
    align-items: center;
    gap: 6px;
    margin: 0 $space-4 $space-3;
    padding: 0 $space-2;
    height: 32px;
    border: 1px solid $border-color;
    border-radius: $radius-md;
    background: #fbfcfe;
    color: #9aa3b2;

    input {
      flex: 1;
      min-width: 0;
      border: none;
      outline: none;
      background: transparent;
      font-size: 12px;
      color: $text-primary;

      &::placeholder {
        color: #aab2c0;
      }
    }

    &:focus-within {
      border-color: rgba(79, 70, 229, 0.45);
      background: #fff;
    }
  }

  &__list {
    flex: 1;
    min-height: 0;
    overflow-y: auto;
    padding: 0 $space-2 $space-3;
  }

  &__group {
    margin: $space-3 $space-2 $space-1;
    font-size: 11px;
    color: #9aa3b2;
    letter-spacing: 0.02em;
  }

  &__item {
    display: flex;
    align-items: center;
    gap: 6px;
    padding: 8px $space-2;
    margin-bottom: 2px;
    border-radius: $radius-md;
    color: $text-primary;
    font-size: 13px;
    cursor: pointer;
    transition: background 0.15s ease;

    &:hover {
      background: $bg-body;
    }

    &.is-active {
      background: rgba(79, 70, 229, 0.1);
      color: $primary;
      font-weight: 500;
    }
  }

  &__item-icon {
    flex-shrink: 0;
    color: #9aa3b2;

    .is-active & {
      color: $primary;
    }
  }

  &__item-title {
    flex: 1;
    min-width: 0;
    overflow: hidden;
    text-overflow: ellipsis;
    white-space: nowrap;
  }

  &__item-del {
    display: inline-flex;
    align-items: center;
    justify-content: center;
    width: 20px;
    height: 20px;
    border: none;
    border-radius: $radius-sm;
    background: transparent;
    color: #b6bdc9;
    font-size: 14px;
    opacity: 0;
    cursor: pointer;
    transition: opacity 0.15s ease, color 0.15s ease;

    &:hover {
      color: $danger;
      background: rgba(220, 38, 38, 0.08);
    }
  }

  &__item:hover &__item-del,
  &__item.is-active &__item-del {
    opacity: 1;
  }

  &__empty {
    padding: $space-5 $space-2;
    text-align: center;
    font-size: 12px;
    color: #aab2c0;
    line-height: 1.7;
  }

  &__foot {
    flex-shrink: 0;
    padding: $space-2 $space-4 $space-3;
    border-top: 1px solid $border-color;
  }

  &__company {
    margin: 0 0 6px;
    font-size: 11px;
    color: #aab2c0;
    overflow: hidden;
    text-overflow: ellipsis;
    white-space: nowrap;
  }

  &__user {
    display: flex;
    align-items: center;
    gap: $space-2;
  }

  &__user-text {
    flex: 1;
    min-width: 0;
    display: flex;
    flex-direction: column;
    line-height: 1.35;
  }

  &__name {
    font-size: 13px;
    color: $text-primary;
    overflow: hidden;
    text-overflow: ellipsis;
    white-space: nowrap;
  }

  &__dept {
    font-size: 11px;
    color: #9aa3b2;
    overflow: hidden;
    text-overflow: ellipsis;
    white-space: nowrap;
  }

  &__avatar {
    background: linear-gradient(135deg, #6366f1 0%, $primary 100%);
    font-size: 12px;
    flex-shrink: 0;
  }

  &__setting {
    display: inline-flex;
    align-items: center;
    justify-content: center;
    width: 24px;
    height: 24px;
    border: none;
    border-radius: $radius-sm;
    background: transparent;
    color: #9aa3b2;
    font-size: 15px;
    cursor: pointer;

    &:hover {
      background: $bg-body;
      color: $primary;
    }
  }
}
</style>
