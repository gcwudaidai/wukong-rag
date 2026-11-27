<script setup lang="ts">
import { onMounted, ref } from 'vue'
import { Icon } from '@iconify/vue'

import ChatComposer from '@/components/chat/ChatComposer.vue'
import ChatSidebar from '@/components/chat/ChatSidebar.vue'
import MessageList from '@/components/chat/MessageList.vue'
import { useChatStore } from '@/stores/chat'

defineOptions({ name: 'ChatView' })

const chat = useChatStore()
const sidebarOpen = ref(true)

const features = [
  {
    icon: 'mdi:database-search-outline',
    title: '混合检索',
    desc: '向量召回 + 关键词召回双路并行，减少漏检。',
  },
  {
    icon: 'mdi:link-variant',
    title: '引用溯源',
    desc: '每条回答附命中片段与出处，可回看原文。',
  },
  {
    icon: 'mdi:history',
    title: '多轮追问',
    desc: '带着上下文继续提问，无需重复描述背景。',
  },
]

onMounted(() => {
  void chat.loadSessions()
})

const onSend = (content: string) => {
  void chat.send(content)
}

const onCloseSidebar = () => {
  sidebarOpen.value = false
}

// 折叠后点浮动按钮展开
const onOpenSidebar = () => {
  sidebarOpen.value = true
}
</script>

<template>
  <div class="chat">
    <ChatSidebar v-show="sidebarOpen" @collapse="onCloseSidebar" />

    <section class="chat__main">
      <header class="chat__bar">
        <button v-if="!sidebarOpen" class="chat__expand" type="button" title="展开会话列表" @click="onOpenSidebar">
          <Icon icon="mdi:menu" />
        </button>
        <div class="chat__bar-text">
          <h2>{{ chat.currentSession?.title ?? '新对话' }}</h2>
          <p v-if="chat.currentSession">共 {{ chat.messages.length }} 条消息</p>
        </div>
      </header>

      <MessageList
        v-if="chat.hasMessages"
        :messages="chat.messages"
        :typing="chat.sending && !chat.streaming"
        :streaming="chat.streaming"
      />

      <div v-else class="hero">
        <p class="hero__eyebrow">RAG 知识问答</p>
        <h1 class="hero__title">今天想了解什么？</h1>
        <p class="hero__sub">基于部门知识库的混合检索与引用溯源，回答附可追溯出处。</p>

        <div class="hero__cards">
          <article v-for="feature in features" :key="feature.title" class="feature">
            <span class="feature__icon">
              <el-icon :size="17"><Icon :icon="feature.icon" /></el-icon>
            </span>
            <h3 class="feature__title">{{ feature.title }}</h3>
            <p class="feature__desc">{{ feature.desc }}</p>
          </article>
        </div>
      </div>

      <p v-if="chat.error" class="chat__error">{{ chat.error }}</p>

      <div v-if="chat.streaming" class="chat__stop-row">
        <button class="chat__stop" type="button" @click="chat.stopGenerating()">
          <el-icon :size="14"><Icon icon="mdi:stop-circle-outline" /></el-icon>
          停止生成
        </button>
      </div>

      <ChatComposer :disabled="chat.sending" @send="onSend" />
    </section>
  </div>
</template>

<style scoped lang="scss">
@use '../assets/styles/variables' as *;

.chat {
  display: flex;
  height: calc(100vh - 56px - #{$space-4} * 2);
  min-height: 480px;
  border: 1px solid $border-color;
  border-radius: $radius-lg;
  background: $bg-card;
  overflow: hidden;
}

.chat__main {
  display: flex;
  flex-direction: column;
  flex: 1;
  min-width: 0;
  background: #f8f9fd;
}

.chat__bar {
  display: flex;
  align-items: center;
  gap: $space-2;
  height: 52px;
  padding: 0 $space-4;
  flex-shrink: 0;
  border-bottom: 1px solid $border-color;
  background: $bg-card;

  &-text {
    flex: 1;
    min-width: 0;

    h2 {
      margin: 0;
      font-size: 14px;
      font-weight: 600;
      color: $text-primary;
      overflow: hidden;
      text-overflow: ellipsis;
      white-space: nowrap;
    }

    p {
      margin: 1px 0 0;
      font-size: 11px;
      color: #9aa3b2;
    }
  }
}

.chat__expand {
  display: inline-flex;
  align-items: center;
  justify-content: center;
  width: 28px;
  height: 28px;
  border: 1px solid $border-color;
  border-radius: $radius-sm;
  background: $bg-card;
  color: $text-secondary;
  font-size: 16px;
  cursor: pointer;

  &:hover {
    color: $primary;
    border-color: rgba(79, 70, 229, 0.4);
  }
}

.chat__error {
  margin: 0 $space-5 6px;
  padding: 6px 10px;
  border-radius: $radius-sm;
  background: rgba(220, 38, 38, 0.06);
  color: $danger;
  font-size: 12px;
}

.chat__stop-row {
  display: flex;
  justify-content: center;
  padding: 0 0 6px;
}

.chat__stop {
  display: inline-flex;
  align-items: center;
  gap: 5px;
  padding: 5px 14px;
  border: 1px solid rgba(79, 70, 229, 0.35);
  border-radius: 999px;
  background: $bg-card;
  color: $primary;
  font-size: 12px;
  cursor: pointer;
  transition: background 0.15s ease, border-color 0.15s ease;

  &:hover {
    background: rgba(79, 70, 229, 0.08);
    border-color: $primary;
  }
}

// ---- 空态 ----
.hero {
  flex: 1;
  min-height: 0;
  overflow-y: auto;
  display: flex;
  flex-direction: column;
  align-items: center;
  justify-content: center;
  padding: $space-6 $space-5;
  text-align: center;

  &__eyebrow {
    margin: 0 0 $space-3;
    padding: 3px 10px;
    border-radius: 999px;
    background: rgba(79, 70, 229, 0.08);
    color: $primary;
    font-size: 11px;
    letter-spacing: 0.04em;
  }

  &__title {
    margin: 0;
    font-size: 30px;
    font-weight: 700;
    letter-spacing: 0.01em;
    background: linear-gradient(135deg, #4f46e5 0%, #7c3aed 100%);
    -webkit-background-clip: text;
    background-clip: text;
    color: transparent;
  }

  &__sub {
    margin: $space-2 0 0;
    font-size: 13px;
    color: $text-secondary;
  }

  &__cards {
    display: grid;
    grid-template-columns: repeat(3, minmax(0, 1fr));
    gap: $space-3;
    width: 100%;
    max-width: 720px;
    margin-top: $space-6;
  }
}

.feature {
  padding: $space-4;
  text-align: left;
  border-radius: $radius-md;
  background: $bg-card;
  border: 1px solid $border-color;
  box-shadow: $shadow-sm;
  transition: transform 0.15s ease, box-shadow 0.15s ease;

  &:hover {
    transform: translateY(-2px);
    box-shadow: $shadow-md;
  }

  &__icon {
    display: inline-flex;
    align-items: center;
    justify-content: center;
    width: 30px;
    height: 30px;
    border-radius: 9px;
    background: rgba(79, 70, 229, 0.12);
    color: $primary;
  }

  &__title {
    margin: $space-2 0 2px;
    font-size: 13px;
    font-weight: 600;
    color: $text-primary;
  }

  &__desc {
    margin: 0;
    font-size: 12px;
    line-height: 1.6;
    color: $text-secondary;
  }
}

@media (max-width: $bp-md) {
  .hero__cards {
    grid-template-columns: 1fr;
  }

  .hero__title {
    font-size: 24px;
  }
}
</style>
