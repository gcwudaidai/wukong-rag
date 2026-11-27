<script setup lang="ts">
import { nextTick, ref, watch } from 'vue'
import { Icon } from '@iconify/vue'

import type { ChatCitation, ChatMessage } from '@/api/chatSessions'
import { renderMarkdown } from '@/utils/markdown'

defineOptions({ name: 'MessageList' })

const props = defineProps<{ messages: ChatMessage[]; typing?: boolean; streaming?: boolean }>()

/** 正在流式接收的那条助手消息（最后一条）才显示光标 */
const isStreaming = (role: string, index: number): boolean =>
  props.streaming === true && role === 'assistant' && index === props.messages.length - 1

const scroller = ref<HTMLElement | null>(null)

const scrollToBottom = async () => {
  await nextTick()
  const el = scroller.value
  if (el) el.scrollTop = el.scrollHeight
}

// 消息条数变化（新提问 / 新回答）和「正在输入」状态变化都要贴到底部
watch(() => [props.messages.length, props.typing], scrollToBottom, { immediate: true })

// 流式回答是逐字追加的，消息条数不变但内容在长高，也要持续跟随到底部
watch(
  () => props.messages[props.messages.length - 1]?.content,
  () => scrollToBottom(),
)

/**
 * 引用卡片只展示可解释的指标：
 * - 有精排：展示模型原始分（0~1，两位小数），不伪装成百分比概率；
 * - 有 BGE/Milvus 余弦：展示语义相似度百分比；
 * - 只有 RRF：只说明是融合排序，不展示 1/(60+rank) 这种会误导的百分比。
 */
const citeDisplay = (cite: ChatCitation): { label: string; value: string; hint?: string } => {
  const type = cite.scoreType ?? (cite.similarity !== undefined && cite.similarity > 0 ? 'cosine' : 'fusion')
  const clamp = (value: number) => Math.round(Math.min(1, Math.max(0, value)) * 100)
  if (type === 'rerank') {
    const raw = Math.min(1, Math.max(0, Number(cite.score) || 0)).toFixed(2)
    if (cite.similarity !== undefined && cite.similarity > 0) {
      return {
        label: '语义相似度',
        value: `${clamp(cite.similarity)}%`,
        hint: `精排分 ${raw}（模型原始分，0~1，不是概率；排序使用精排分）`,
      }
    }
    return {
      label: '精排分',
      value: raw,
      hint: '精排模型原始分（0~1），不是概率；只用于排序',
    }
  }
  if (type === 'cosine' && cite.similarity !== undefined) {
    return { label: '语义相似度', value: `${clamp(cite.similarity)}%` }
  }
  return { label: '相关度', value: '融合排序' }
}

const formatTime = (iso: string): string => {
  const date = new Date(iso)
  const pad = (value: number) => String(value).padStart(2, '0')
  return `${pad(date.getHours())}:${pad(date.getMinutes())}`
}
</script>

<template>
  <div ref="scroller" class="messages">
    <div v-for="(message, index) in messages" :key="message.id" class="msg" :class="`msg--${message.role}`">
      <span v-if="message.role === 'assistant'" class="msg__avatar">
        <Icon icon="mdi:robot-happy-outline" />
      </span>

      <div class="msg__body">
        <div
          v-if="message.role === 'assistant'"
          class="msg__bubble msg__bubble--ai"
          :class="{ 'is-streaming': isStreaming(message.role, index) }"
        >
          <div class="msg__markdown" v-html="renderMarkdown(message.content)" />
          <i v-if="isStreaming(message.role, index)" class="msg__caret" />
        </div>
        <div v-else class="msg__bubble msg__bubble--user">{{ message.content }}</div>

        <div v-if="message.citations?.length" class="cites">
          <p class="cites__label">
            <el-icon :size="12"><Icon icon="mdi:link-variant" /></el-icon>
            引用来源 <span class="cites__count">{{ message.citations.length }}</span>
          </p>
          <ol class="cites__list">
            <li v-for="(cite, citeIndex) in message.citations" :key="cite.id" class="cite">
              <span class="cite__index">{{ citeIndex + 1 }}</span>
              <div class="cite__main">
                <p class="cite__title">{{ cite.title }}</p>
                <p class="cite__meta">
                  <span v-if="cite.chunkNo !== undefined" class="cite__chunk">切片 #{{ cite.chunkNo }}</span>
                  <span v-else-if="cite.snippet" class="cite__snippet">{{ cite.snippet }}</span>
                </p>
              </div>
              <span class="cite__score" :title="citeDisplay(cite).hint">
                {{ citeDisplay(cite).label }} {{ citeDisplay(cite).value }}
              </span>
            </li>
          </ol>
        </div>

        <p class="msg__time">{{ formatTime(message.createdAt) }}</p>
      </div>
    </div>

    <div v-if="typing" class="typing">
      <span class="msg__avatar"><Icon icon="mdi:robot-happy-outline" /></span>
      <span class="typing__bubble">
        <i /><i /><i />
      </span>
    </div>
  </div>
</template>

<style scoped lang="scss">
@use '../../assets/styles/variables' as *;

.messages {
  flex: 1;
  min-height: 0;
  overflow-y: auto;
  padding: $space-5 $space-5 $space-3;
  display: flex;
  flex-direction: column;
  gap: $space-4;
}

.msg {
  display: flex;
  gap: $space-2;
  max-width: 860px;
  width: 100%;
  margin: 0 auto;

  &--user {
    justify-content: flex-end;

    .msg__body {
      align-items: flex-end;
    }
  }

  &__avatar {
    display: inline-flex;
    align-items: center;
    justify-content: center;
    width: 30px;
    height: 30px;
    flex-shrink: 0;
    border-radius: 50%;
    background: linear-gradient(135deg, #6366f1 0%, $primary 100%);
    color: #fff;
    font-size: 17px;
  }

  &__body {
    display: flex;
    flex-direction: column;
    gap: 6px;
    min-width: 0;
    // 撑满行宽，气泡再用 max-width 收窄——否则短消息会缩成一条（中文会被挤成竖排）
    flex: 1;
  }

  &__bubble {
    padding: 10px 14px;
    border-radius: 14px;
    font-size: 14px;
    line-height: 1.7;
    word-break: break-word;

    &--user {
      width: fit-content;
      max-width: min(78%, 640px);
      align-self: flex-end;
      background: linear-gradient(135deg, #6366f1 0%, $primary 100%);
      color: #fff;
      border-bottom-right-radius: 4px;
      white-space: pre-wrap;
    }

    &--ai {
      background: $bg-card;
      color: $text-primary;
      border: 1px solid $border-color;
      border-bottom-left-radius: 4px;
      box-shadow: $shadow-sm;
    }
  }

  &__markdown {
    display: block;
  }

  &__caret {
    display: inline-block;
    width: 2px;
    height: 14px;
    margin-left: 2px;
    vertical-align: -2px;
    border-radius: 1px;
    background: $primary;
    animation: caret 1s steps(2, start) infinite;
  }

  &__time {
    margin: 0;
    font-size: 11px;
    color: #aab2c0;
  }
}

// ---- 助手消息里的 Markdown 排版 ----
.msg__bubble--ai :deep() {
  :not(pre) > code {
    padding: 1px 5px;
    border-radius: $radius-sm;
    background: rgba(79, 70, 229, 0.08);
    color: #5b21b6;
    font-size: 0.92em;
  }

  pre {
    margin: 10px 0;
    padding: 12px 14px;
    border-radius: $radius-md;
    background: #0f172a;
    color: #e2e8f0;
    font-size: 13px;
    line-height: 1.6;
    overflow-x: auto;

    code {
      background: transparent;
      color: inherit;
      padding: 0;
    }
  }

  table {
    width: 100%;
    margin: 10px 0;
    border-collapse: collapse;
    font-size: 13px;

    th,
    td {
      padding: 6px 10px;
      border: 1px solid $border-color;
      text-align: left;
    }

    th {
      background: #f7f8fc;
      font-weight: 600;
    }
  }

  blockquote {
    margin: 10px 0;
    padding: 4px 12px;
    border-left: 3px solid rgba(79, 70, 229, 0.5);
    background: rgba(79, 70, 229, 0.04);
    color: $text-secondary;
  }

  h1,
  h2,
  h3,
  h4 {
    margin: 12px 0 6px;
    font-size: 15px;
    font-weight: 600;
    color: $text-primary;
  }

  ul,
  ol {
    margin: 6px 0;
    padding-left: 20px;
  }

  li {
    margin: 2px 0;
  }

  p {
    margin: 6px 0;

    &:first-child {
      margin-top: 0;
    }

    &:last-child {
      margin-bottom: 0;
    }
  }

  a {
    color: $primary;
  }

  hr {
    border: none;
    border-top: 1px dashed $border-color;
    margin: 12px 0;
  }
}

// ---- 引用来源 ----
.cites {
  padding: 10px 12px;
  border: 1px dashed rgba(79, 70, 229, 0.28);
  border-radius: $radius-md;
  background: rgba(79, 70, 229, 0.03);

  &__label {
    display: flex;
    align-items: center;
    gap: 4px;
    margin: 0 0 6px;
    font-size: 11px;
    font-weight: 600;
    color: $primary;
  }

  &__count {
    padding: 0 5px;
    border-radius: 999px;
    background: rgba(79, 70, 229, 0.1);
    font-size: 10px;
    font-weight: 500;
  }

  &__list {
    margin: 0;
    padding: 0;
    list-style: none;
    display: flex;
    flex-direction: column;
    gap: 6px;
  }
}

.cite {
  display: flex;
  align-items: flex-start;
  gap: 8px;

  &__index {
    display: inline-flex;
    align-items: center;
    justify-content: center;
    width: 16px;
    height: 16px;
    flex-shrink: 0;
    margin-top: 1px;
    border-radius: 50%;
    background: rgba(79, 70, 229, 0.12);
    color: $primary;
    font-size: 10px;
    font-weight: 600;
  }

  &__main {
    flex: 1;
    min-width: 0;
  }

  &__title {
    margin: 0;
    font-size: 12px;
    font-weight: 500;
    color: $text-primary;
  }

  &__meta {
    margin: 2px 0 0;
    font-size: 11px;
    color: $text-secondary;
    line-height: 1.5;
  }

  &__chunk {
    display: inline-block;
    padding: 0 6px;
    border-radius: 4px;
    background: rgba(79, 70, 229, 0.08);
    color: #6d28d9;
    font-size: 10px;
    line-height: 18px;
  }

  &__snippet {
    margin: 0;
    font-size: 11px;
    color: $text-secondary;
    line-height: 1.5;
  }

  &__score {
    flex-shrink: 0;
    font-size: 11px;
    color: $success;
    white-space: nowrap;
  }
}

@keyframes caret {
  0% {
    opacity: 1;
  }

  100% {
    opacity: 0;
  }
}

// ---- 正在输入 ----
.typing {
  display: flex;
  gap: $space-2;
  max-width: 860px;
  width: 100%;
  margin: 0 auto;

  &__bubble {
    display: inline-flex;
    align-items: center;
    gap: 4px;
    padding: 12px 14px;
    border-radius: 14px;
    border-bottom-left-radius: 4px;
    background: $bg-card;
    border: 1px solid $border-color;

    i {
      width: 5px;
      height: 5px;
      border-radius: 50%;
      background: $primary-light;
      animation: typing 1.2s infinite ease-in-out;

      &:nth-child(2) {
        animation-delay: 0.15s;
      }

      &:nth-child(3) {
        animation-delay: 0.3s;
      }
    }
  }
}

@keyframes typing {
  0%,
  60%,
  100% {
    opacity: 0.3;
    transform: translateY(0);
  }

  30% {
    opacity: 1;
    transform: translateY(-3px);
  }
}
</style>
