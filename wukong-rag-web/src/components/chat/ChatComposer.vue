<script setup lang="ts">
import { nextTick, ref, watch } from 'vue'
import { Icon } from '@iconify/vue'

defineOptions({ name: 'ChatComposer' })

const props = defineProps<{
  disabled?: boolean
  placeholder?: string
}>()

const emit = defineEmits<{ send: [content: string] }>()

const MAX_HEIGHT = 160

const draft = ref('')
const textarea = ref<HTMLTextAreaElement | null>(null)

/** 输入框随内容长高，超过上限后内部滚动 */
const autoGrow = () => {
  const el = textarea.value
  if (!el) return
  el.style.height = 'auto'
  el.style.height = `${Math.min(el.scrollHeight, MAX_HEIGHT)}px`
}

const focus = () => textarea.value?.focus()

const submit = () => {
  const content = draft.value.trim()
  if (!content || props.disabled) return
  emit('send', content)
  draft.value = ''
  nextTick(() => {
    autoGrow()
    focus()
  })
}

/** Enter 发送，Shift+Enter 换行 */
const onKeydown = (event: KeyboardEvent) => {
  if (event.key === 'Enter' && !event.shiftKey && !event.isComposing) {
    event.preventDefault()
    submit()
  }
}

watch(draft, autoGrow)

defineExpose({ focus })
</script>

<template>
  <div class="composer">
    <div class="composer__box" :class="{ 'is-disabled': disabled }">
      <textarea
        ref="textarea"
        v-model="draft"
        class="composer__input"
        rows="1"
        :placeholder="placeholder ?? '输入问题，Enter 发送，Shift+Enter 换行'"
        :disabled="disabled"
        @keydown="onKeydown"
      />
      <button class="composer__send" type="button" :disabled="disabled || !draft.trim()" title="发送" @click="submit">
        <Icon icon="mdi:arrow-up" />
      </button>
    </div>
    <p class="composer__hint">
      内容由 AI 基于知识库生成，请注意甄别。
      <span>Enter 发送 · Shift+Enter 换行</span>
    </p>
  </div>
</template>

<style scoped lang="scss">
@use '../../assets/styles/variables' as *;

.composer {
  flex-shrink: 0;
  padding: 0 $space-5 $space-3;

  &__box {
    display: flex;
    align-items: flex-end;
    gap: $space-2;
    padding: 10px 10px 10px $space-4;
    border: 1px solid $border-color;
    border-radius: 14px;
    background: $bg-card;
    box-shadow: $shadow-sm;
    transition: border-color 0.15s ease, box-shadow 0.15s ease;

    &:focus-within {
      border-color: rgba(79, 70, 229, 0.45);
      box-shadow: 0 0 0 3px rgba(79, 70, 229, 0.08);
    }

    &.is-disabled {
      opacity: 0.75;
    }
  }

  &__input {
    flex: 1;
    min-width: 0;
    max-height: 160px;
    border: none;
    outline: none;
    resize: none;
    background: transparent;
    font-family: inherit;
    font-size: 14px;
    line-height: 1.6;
    color: $text-primary;
    padding: 2px 0;

    &::placeholder {
      color: #aab2c0;
    }
  }

  &__send {
    display: inline-flex;
    align-items: center;
    justify-content: center;
    width: 34px;
    height: 34px;
    flex-shrink: 0;
    border: none;
    border-radius: 50%;
    background: linear-gradient(135deg, #6366f1 0%, $primary 100%);
    color: #fff;
    font-size: 18px;
    cursor: pointer;
    transition: transform 0.15s ease, opacity 0.15s ease;

    &:hover:not(:disabled) {
      transform: translateY(-1px);
    }

    &:disabled {
      background: #d7dbea;
      cursor: not-allowed;
    }
  }

  &__hint {
    margin: 6px 2px 0;
    display: flex;
    justify-content: space-between;
    gap: $space-3;
    font-size: 11px;
    color: #aab2c0;
  }
}
</style>
