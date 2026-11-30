<script setup lang="ts">
/**
 * 审计日志
 *
 * 一张表 + 一排统计卡：统计卡按「动作」拆分（http.get / qa.chat / eval.run …），
 * 筛选条支持动作关键字、操作者、时间区间，分页与筛选都在服务端（mock 里也按同样语义算）。
 */
import { computed, onMounted, ref } from 'vue'
import { Icon } from '@iconify/vue'
import { ElMessage } from 'element-plus'

import {
  getAuditLogs,
  statusClassOf,
  type AuditLog,
  type AuditPage,
} from '@/api/audit'
import type { ApiError } from '@/api/http'
import { isUnauthorized } from '@/api/http'

defineOptions({ name: 'AuditView' })

const PAGE_SIZES = [20, 50, 100]

const loading = ref(false)
const logs = ref<AuditLog[]>([])
const total = ref(0)
const stats = ref<AuditPage['stats']>({ total: 0, actionTypes: 0, byAction: [] })

const actionText = ref('')
const actorText = ref('')
const dateRange = ref<[string, string] | null>(null)
const page = ref(1)
const pageSize = ref(20)

const errorTextOf = (error: unknown, fallback: string): string => {
  if (error && typeof error === 'object' && 'friendlyMessage' in error) {
    const message = (error as ApiError).friendlyMessage
    if (message) return message
  }
  if (error instanceof Error && error.message) return error.message
  return fallback
}

const hasFilter = computed(
  () => !!actionText.value.trim() || !!actorText.value.trim() || !!dateRange.value,
)

const formatTime = (iso: string): string => {
  const date = new Date(iso)
  const pad = (value: number) => String(value).padStart(2, '0')
  return `${date.getFullYear()}/${pad(date.getMonth() + 1)}/${pad(date.getDate())} ${pad(date.getHours())}:${pad(date.getMinutes())}:${pad(date.getSeconds())}`
}

/** 详情列把嵌套对象压成一行 JSON，方便肉眼扫（设计稿就是这么展示的） */
const detailText = (log: AuditLog): string => {
  const { path, method, latency_ms, ip } = log.detail
  return JSON.stringify({ path, method, latency_ms, ip })
}

const statusTone = (status: number): string => {
  const classOf = statusClassOf(status)
  if (classOf === '5xx') return 'is-error'
  if (classOf === '4xx') return 'is-warn'
  return 'is-ok'
}

async function loadLogs(): Promise<void> {
  loading.value = true
  try {
    const result = await getAuditLogs({
      action: actionText.value.trim() || undefined,
      actor: actorText.value.trim() || undefined,
      startDate: dateRange.value?.[0],
      endDate: dateRange.value?.[1],
      page: page.value,
      pageSize: pageSize.value,
    })
    logs.value = result.items
    total.value = result.total
    stats.value = result.stats
    // 删到空页 / 筛选后页码越界时回退
    const maxPage = Math.max(1, Math.ceil(result.total / pageSize.value))
    if (page.value > maxPage) {
      page.value = maxPage
      await loadLogs()
    }
  } catch (error) {
    logs.value = []
    total.value = 0
    if (!isUnauthorized(error)) ElMessage.error(errorTextOf(error, '加载审计日志失败'))
  } finally {
    loading.value = false
  }
}

onMounted(() => {
  void loadLogs()
})

const search = (): void => {
  page.value = 1
  void loadLogs()
}

const resetFilter = (): void => {
  actionText.value = ''
  actorText.value = ''
  dateRange.value = null
  search()
}

const onPageChange = (value: number): void => {
  page.value = value
  void loadLogs()
}

const onPageSizeChange = (value: number): void => {
  pageSize.value = value
  page.value = 1
  void loadLogs()
}

</script>

<template>
  <div class="audit">
    <header class="audit__head">
      <span class="audit__accent" />
      <div class="audit__head-text">
        <h1>审计日志</h1>
        <p>全量记录 HTTP 请求与业务事件（入库 / 入库 / 评测 / 法务），支持按动作、操作者与时间区间筛选</p>
      </div>

    </header>

    <!-- 统计卡：总量 + 动作类型 + 按动作拆分 -->
    <section class="audit__stats">
      <article class="stat">
        <strong class="stat__value">{{ stats.total }}</strong>
        <span class="stat__label">日志总量</span>
      </article>
      <article class="stat">
        <strong class="stat__value">{{ stats.actionTypes }}</strong>
        <span class="stat__label">动作类型</span>
      </article>
      <article v-for="item in stats.byAction" :key="item.action" class="stat">
        <strong class="stat__value">{{ item.count }}</strong>
        <span class="stat__label">{{ item.action }}</span>
      </article>
    </section>

    <!-- 筛选条 -->
    <section class="audit__bar">
      <label class="filter">
        <span class="filter__label">动作</span>
        <el-input
          v-model="actionText"
          placeholder="如 qa / http.post / eval"
          clearable
          @keyup.enter="search"
        />
      </label>
      <label class="filter">
        <span class="filter__label">操作者</span>
        <el-input
          v-model="actorText"
          placeholder="用户标识"
          clearable
          @keyup.enter="search"
        />
      </label>
      <label class="filter filter--range">
        <span class="filter__label">时间范围</span>
        <el-date-picker
          v-model="dateRange"
          type="daterange"
          value-format="YYYY-MM-DD"
          range-separator="→"
          start-placeholder="开始"
          end-placeholder="结束"
          unlink-panels
        />
      </label>
      <div class="audit__bar-actions">
        <button v-if="hasFilter" class="audit__ghost" type="button" @click="resetFilter">重置</button>
        <el-button type="primary" @click="search">
          <el-icon :size="13"><Icon icon="mdi:magnify" /></el-icon>
          查询
        </el-button>
      </div>
    </section>

    <!-- 日志表格 -->
    <section class="audit__table-wrap">
      <el-table v-loading="loading" :data="logs" row-key="id" class="audit__table">
        <el-table-column label="时间" width="180">
          <template #default="{ row }">
            <span class="mono">{{ formatTime(row.time) }}</span>
          </template>
        </el-table-column>
        <el-table-column label="动作" width="140">
          <template #default="{ row }">
            <span class="action-tag">{{ row.action }}</span>
          </template>
        </el-table-column>
        <el-table-column label="操作者" width="140">
          <template #default="{ row }">
            <span class="mono">{{ row.actor }}</span>
          </template>
        </el-table-column>
        <el-table-column label="状态" width="90">
          <template #default="{ row }">
            <span class="status" :class="statusTone(row.status)">{{ row.status }}</span>
          </template>
        </el-table-column>
        <el-table-column label="详情" min-width="300">
          <template #default="{ row }">
            <span class="mono detail" :title="detailText(row)">{{ detailText(row) }}</span>
          </template>
        </el-table-column>
        <template #empty>
          <span class="audit__empty">没有符合条件的日志</span>
        </template>
      </el-table>

      <footer class="audit__pager">
        <el-pagination
          :current-page="page"
          :page-size="pageSize"
          :page-sizes="PAGE_SIZES"
          :total="total"
          layout="total, sizes, prev, pager, next, jumper"
          background
          @current-change="onPageChange"
          @size-change="onPageSizeChange"
        />
      </footer>
    </section>
  </div>
</template>

<style scoped lang="scss">
@use '../assets/styles/variables' as *;

.audit {
  max-width: 1180px;
  margin: 0 auto;
  display: flex;
  flex-direction: column;
  gap: $space-3;

  &__head {
    display: flex;
    align-items: center;
    gap: $space-2;
  }

  &__accent {
    width: 3px;
    height: 18px;
    flex-shrink: 0;
    border-radius: 2px;
    background: $primary;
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

  // ---- 统计卡 ----
  &__stats {
    display: grid;
    grid-template-columns: repeat(auto-fill, minmax(118px, 1fr));
    gap: $space-2;
  }

  // ---- 筛选条 ----
  &__bar {
    display: flex;
    align-items: flex-end;
    flex-wrap: wrap;
    gap: $space-3;
    padding: $space-3;
    background: $bg-card;
    border: 1px solid $border-color;
    border-radius: $radius-md;
    box-shadow: $shadow-sm;
  }

  &__bar-actions {
    display: flex;
    align-items: center;
    gap: $space-2;
    margin-left: auto;
  }

  // ---- 表格 ----
  &__table-wrap {
    background: $bg-card;
    border: 1px solid $border-color;
    border-radius: $radius-md;
    box-shadow: $shadow-sm;
    overflow: hidden;
  }

  &__table {
    width: 100%;

    :deep(th.el-table__cell) {
      background: #f8f9fd;
      font-weight: 500;
      font-size: 12px;
      color: $text-secondary;
    }

    :deep(.el-table__cell) {
      font-size: 12px;
      vertical-align: top;
    }
  }

  &__empty {
    font-size: 12px;
    color: $text-secondary;
  }

  &__pager {
    display: flex;
    justify-content: flex-end;
    padding: $space-2 $space-3;
    border-top: 1px solid $border-color;
    background: $bg-card;
  }

  @media (max-width: $bp-md) {
    &__bar-actions {
      margin-left: 0;
      width: 100%;
      justify-content: flex-end;
    }
  }
}

.stat {
  display: flex;
  flex-direction: column;
  gap: 2px;
  padding: 10px 12px;
  background: $bg-card;
  border: 1px solid $border-color;
  border-radius: $radius-md;
  box-shadow: $shadow-sm;

  &__value {
    font-size: 18px;
    font-weight: 600;
    line-height: 1.2;
    color: $text-primary;
  }

  &__label {
    font-size: 11px;
    color: $text-secondary;
    white-space: nowrap;
    overflow: hidden;
    text-overflow: ellipsis;
  }
}

.filter {
  display: flex;
  flex-direction: column;
  gap: 4px;
  min-width: 160px;

  &__label {
    font-size: 11px;
    color: $text-secondary;
  }

  &--range {
    min-width: 260px;
  }
}

.mono {
  font-family: ui-monospace, SFMono-Regular, Menlo, Consolas, 'Courier New', monospace;
  font-size: 12px;
}

.action-tag {
  display: inline-block;
  padding: 1px 6px;
  border-radius: 4px;
  background: #f1f3f9;
  color: $text-secondary;
  font-size: 11px;
  font-family: ui-monospace, SFMono-Regular, Menlo, Consolas, 'Courier New', monospace;
}

.status {
  font-size: 12px;
  font-weight: 500;

  &.is-ok {
    color: $success;
  }

  &.is-warn {
    color: #d97706;
  }

  &.is-error {
    color: $danger;
  }
}

.detail {
  display: block;
  color: $text-secondary;
  font-size: 11px;
  white-space: nowrap;
  overflow: hidden;
  text-overflow: ellipsis;
  max-width: 100%;
  word-break: break-all;
}
</style>
