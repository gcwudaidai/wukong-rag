<script setup lang="ts">
/**
 * 右侧「风险条款」面板
 *
 * 纯展示 + 事件上抛：点击条目 → select(clauseId) 让正文滚动定位；
 * 点「应用修订」→ apply(risk) 由父组件改正文。
 */
import { computed } from 'vue'
import { Icon } from '@iconify/vue'

import { RISK_META, type RiskItem } from '@/api/legal'

defineOptions({ name: 'ReviewSidePanel' })

const props = defineProps<{
  risks: RiskItem[]
  /** 当前定位到的条款 id，用于高亮 */
  activeClauseId?: string | null
  /** 正在应用的 riskId（按钮 loading） */
  applyingId?: string | null
}>()

const emit = defineEmits<{
  select: [clauseId: string]
  apply: [risk: RiskItem]
}>()

const counts = computed(() => ({
  total: props.risks.length,
  high: props.risks.filter((risk) => risk.level === 'high' && !risk.resolved).length,
  medium: props.risks.filter((risk) => risk.level === 'medium' && !risk.resolved).length,
  low: props.risks.filter((risk) => risk.level === 'low' && !risk.resolved).length,
  resolved: props.risks.filter((risk) => risk.resolved).length,
}))

/** 高风险排前面，其次按原顺序 */
const sortedRisks = computed(() => {
  const weight: Record<string, number> = { high: 0, medium: 1, low: 2 }
  return [...props.risks].sort((a, b) => {
    if (a.resolved !== b.resolved) return a.resolved ? 1 : -1
    return weight[a.level] - weight[b.level]
  })
})
</script>

<template>
  <aside class="panel">
    <header class="panel__head">
      <div class="panel__title">
        <span class="panel__accent" />
        <h2>风险条款</h2>
        <span class="panel__total">{{ counts.total }}</span>
      </div>
      <p class="panel__sub">点击任一条目可定位到正文对应条款</p>
      <div class="panel__stats">
        <span class="stat stat--high">高风险 {{ counts.high }}</span>
        <span class="stat stat--medium">中风险 {{ counts.medium }}</span>
        <span class="stat stat--low">低风险 {{ counts.low }}</span>
        <span v-if="counts.resolved" class="stat stat--done">已修订 {{ counts.resolved }}</span>
      </div>
    </header>

    <div class="panel__list">
      <article
        v-for="risk in sortedRisks"
        :key="risk.id"
        class="risk"
        :class="[`risk--${risk.level}`, { 'is-active': activeClauseId === risk.clauseId, 'is-resolved': risk.resolved }]"
        role="button"
        tabindex="0"
        @click="emit('select', risk.clauseId)"
        @keydown.enter="emit('select', risk.clauseId)"
      >
        <div class="risk__top">
          <span class="risk__level">{{ RISK_META[risk.level].label }}</span>
          <span class="risk__clause">
            <el-icon :size="11"><Icon icon="mdi:crosshairs-gps" /></el-icon>
            {{ risk.clauseTitle }}
          </span>
          <span v-if="risk.resolved" class="risk__done">
            <el-icon :size="12"><Icon icon="mdi:check-circle-outline" /></el-icon>
            已应用
          </span>
        </div>

        <h3 class="risk__title">{{ risk.title }}</h3>
        <p class="risk__reason">{{ risk.reason }}</p>

        <details class="risk__suggestion">
          <summary>修订建议</summary>
          <p>{{ risk.suggestion }}</p>
        </details>

        <div class="risk__foot">
          <el-button
            size="small"
            type="primary"
            :disabled="risk.resolved"
            :loading="applyingId === risk.id"
            @click.stop="emit('apply', risk)"
          >
            {{ risk.resolved ? '已应用' : '一键应用修订' }}
          </el-button>
        </div>
      </article>

      <p v-if="!sortedRisks.length" class="panel__empty">暂无风险条款，合同可以放行。</p>
    </div>
  </aside>
</template>

<style scoped lang="scss">
@use '../../assets/styles/variables' as *;

.panel {
  display: flex;
  flex-direction: column;
  width: 344px;
  flex-shrink: 0;
  min-height: 0;
  border-left: 1px solid $border-color;
  background: $bg-card;
}

.panel__head {
  padding: $space-4 $space-4 $space-3;
  border-bottom: 1px solid $border-color;
  flex-shrink: 0;
}

.panel__title {
  display: flex;
  align-items: center;
  gap: 6px;

  h2 {
    margin: 0;
    font-size: 14px;
    font-weight: 600;
    color: $text-primary;
  }
}

.panel__accent {
  width: 3px;
  height: 14px;
  border-radius: 2px;
  background: $primary;
}

.panel__total {
  margin-left: 2px;
  padding: 0 6px;
  border-radius: 999px;
  background: rgba(79, 70, 229, 0.1);
  color: $primary;
  font-size: 11px;
  line-height: 17px;
}

.panel__sub {
  margin: 4px 0 $space-3;
  font-size: 11px;
  color: #9aa3b2;
}

.panel__stats {
  display: flex;
  flex-wrap: wrap;
  gap: 6px;
}

.stat {
  padding: 1px 8px;
  border-radius: 999px;
  font-size: 11px;
  line-height: 18px;

  &--high {
    background: rgba(220, 38, 38, 0.1);
    color: $danger;
  }

  &--medium {
    background: rgba(217, 119, 6, 0.12);
    color: $warning;
  }

  &--low {
    background: rgba(100, 116, 139, 0.12);
    color: #64748b;
  }

  &--done {
    background: rgba(22, 163, 74, 0.12);
    color: $success;
  }
}

.panel__list {
  flex: 1;
  min-height: 0;
  overflow-y: auto;
  padding: $space-3;
  display: flex;
  flex-direction: column;
  gap: $space-2;
}

.risk {
  padding: $space-3;
  border: 1px solid $border-color;
  border-left: 3px solid transparent;
  border-radius: $radius-md;
  background: #fafbfe;
  cursor: pointer;
  transition: border-color 0.15s ease, box-shadow 0.15s ease, background 0.15s ease;

  &:hover {
    box-shadow: $shadow-sm;
    background: $bg-card;
  }

  &.is-active {
    border-color: rgba(79, 70, 229, 0.4);
    box-shadow: 0 0 0 3px rgba(79, 70, 229, 0.08);
    background: $bg-card;
  }

  &--high {
    border-left-color: $danger;
  }

  &--medium {
    border-left-color: $warning;
  }

  &--low {
    border-left-color: #94a3b8;
  }

  &.is-resolved {
    opacity: 0.72;
  }

  &__top {
    display: flex;
    align-items: center;
    gap: 6px;
    flex-wrap: wrap;
  }

  &__level {
    padding: 0 6px;
    border-radius: 4px;
    font-size: 10px;
    font-weight: 600;
    line-height: 17px;
  }

  &--high &__level {
    background: rgba(220, 38, 38, 0.12);
    color: $danger;
  }

  &--medium &__level {
    background: rgba(217, 119, 6, 0.14);
    color: $warning;
  }

  &--low &__level {
    background: rgba(100, 116, 139, 0.14);
    color: #64748b;
  }

  &__clause {
    display: inline-flex;
    align-items: center;
    gap: 3px;
    font-size: 11px;
    color: $text-secondary;
  }

  &__done {
    display: inline-flex;
    align-items: center;
    gap: 3px;
    margin-left: auto;
    font-size: 11px;
    color: $success;
  }

  &__title {
    margin: 6px 0 4px;
    font-size: 13px;
    font-weight: 600;
    line-height: 1.5;
    color: $text-primary;
  }

  &__reason {
    margin: 0;
    font-size: 12px;
    line-height: 1.65;
    color: $text-secondary;
    display: -webkit-box;
    -webkit-line-clamp: 3;
    -webkit-box-orient: vertical;
    overflow: hidden;
  }

  &__suggestion {
    margin-top: 6px;

    summary {
      font-size: 11px;
      color: $primary;
      cursor: pointer;
      list-style: none;

      &::-webkit-details-marker {
        display: none;
      }

      &::before {
        content: '▸ ';
      }
    }

    &[open] summary::before {
      content: '▾ ';
    }

    p {
      margin: 6px 0 0;
      padding: 8px 10px;
      border-radius: $radius-sm;
      background: rgba(79, 70, 229, 0.05);
      font-size: 12px;
      line-height: 1.65;
      color: $text-secondary;
    }
  }

  &__foot {
    display: flex;
    justify-content: flex-end;
    margin-top: $space-2;
  }
}

.panel__empty {
  margin: $space-5 0;
  text-align: center;
  font-size: 12px;
  color: #9aa3b2;
}

@media (max-width: $bp-lg) {
  .panel {
    width: 300px;
  }
}
</style>
