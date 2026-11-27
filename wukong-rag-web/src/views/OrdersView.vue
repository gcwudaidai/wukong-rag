<script setup lang="ts">
import { computed, onMounted, reactive, ref, watch } from "vue";
import { Icon } from "@iconify/vue";
import { ElMessage, ElMessageBox } from "element-plus";
import type { FormInstance, FormRules } from "element-plus";

import {
  PRIORITY_META,
  STATUS_ACTIONS,
  STATUS_META,
  STATUS_TABS,
  addComment,
  createOrder,
  getAssignees,
  getEvents,
  getOrders,
  updateStatus,
  type CreateOrderPayload,
  type OrderAssignee,
  type OrderCounts,
  type OrderEvent,
  type OrderItem,
  type OrderPriority,
  type OrderStatus,
} from "@/api/order";
import { useUserStore } from "@/stores/user";

defineOptions({ name: "OrdersView" });

const PAGE_SIZES = [10, 20, 50];

const userStore = useUserStore();
const currentUserName = computed(
  () => userStore.user?.displayName || "当前用户"
);

// ---- 列表 ----
const orders = ref<OrderItem[]>([]);
const total = ref(0);
const counts = ref<OrderCounts>({
  all: 0,
  pending: 0,
  processing: 0,
  resolved: 0,
  closed: 0,
});
const loading = ref(false);
const keyword = ref("");
const statusFilter = ref<OrderStatus | "all">("all");
const page = ref(1);
const pageSize = ref(10);

// ---- 新建工单 ----
const assignees = ref<OrderAssignee[]>([]);
const createVisible = ref(false);
const createFormRef = ref<FormInstance>();
const createSubmitting = ref(false);
const createForm = reactive<CreateOrderPayload>({
  title: "",
  description: "",
  priority: "medium",
  assigneeId: "",
});
const createRules: FormRules = {
  title: [
    { required: true, message: "请输入工单标题", trigger: "blur" },
    { max: 100, message: "标题最多 100 个字符", trigger: "blur" },
  ],
  description: [{ max: 500, message: "描述最多 500 个字符", trigger: "blur" }],
  priority: [{ required: true, message: "请选择优先级", trigger: "change" }],
  assigneeId: [{ required: true, message: "请选择处理人", trigger: "change" }],
};

// ---- 详情抽屉 ----
const drawerOpen = ref(false);
const activeOrder = ref<OrderItem | null>(null);
const events = ref<OrderEvent[]>([]);
const eventsLoading = ref(false);
const acting = ref(false);
const commentDraft = ref("");

const comments = computed(() =>
  events.value.filter((event) => event.type === "comment")
);
const actions = computed(() =>
  activeOrder.value ? STATUS_ACTIONS[activeOrder.value.status] : []
);

const load = async (): Promise<void> => {
  loading.value = true;
  try {
    const data = await getOrders({
      status: statusFilter.value,
      keyword: keyword.value,
      page: page.value,
      pageSize: pageSize.value,
    });
    orders.value = data.items;
    total.value = data.total;
    counts.value = data.counts;
    const maxPage = Math.max(1, Math.ceil(data.total / pageSize.value));
    if (page.value > maxPage) page.value = maxPage;
  } catch {
    orders.value = [];
    total.value = 0;
  } finally {
    loading.value = false;
  }
};

const loadAssignees = async (): Promise<void> => {
  try {
    assignees.value = await getAssignees();
    if (!createForm.assigneeId)
      createForm.assigneeId = assignees.value[0]?.id ?? "";
  } catch {
    assignees.value = [];
  }
};

onMounted(() => {
  void load();
  void loadAssignees();
});

let keywordTimer: ReturnType<typeof setTimeout> | undefined;
watch(keyword, () => {
  if (keywordTimer) clearTimeout(keywordTimer);
  keywordTimer = setTimeout(() => {
    page.value = 1;
    void load();
  }, 260);
});

watch(statusFilter, () => {
  page.value = 1;
  void load();
});

watch(page, () => void load());

watch(pageSize, () => {
  page.value = 1;
  void load();
});

// ---- 展示辅助 ----
const formatTime = (iso: string): string => {
  const date = new Date(iso);
  const pad = (value: number) => String(value).padStart(2, "0");
  return `${date.getFullYear()}-${pad(date.getMonth() + 1)}-${pad(
    date.getDate()
  )} ${pad(date.getHours())}:${pad(date.getMinutes())}`;
};

const avatarTone = (name: string): number => {
  let hash = 0;
  for (const char of name) hash = (hash + char.codePointAt(0)!) % 5;
  return hash;
};

const statusMetaOf = (status: OrderStatus) => STATUS_META[status];
const priorityMetaOf = (priority: OrderPriority) => PRIORITY_META[priority];

const eventTitle = (event: OrderEvent): string => {
  switch (event.type) {
    case "created":
      return `${event.actor} 创建了工单`;
    case "status":
      return `${event.actor} 把状态改为「${
        event.to ? STATUS_META[event.to].label : ""
      }」`;
    case "reopened":
      return `${event.actor} 重新打开了工单`;
    case "comment":
      return `${event.actor} 发表了评论`;
    case "assignee":
      return `${event.actor} 调整了处理人`;
    default:
      return event.actor;
  }
};

const eventTone = (event: OrderEvent): string => {
  if (event.type === "reopened") return "reopened";
  if (event.type === "comment") return "comment";
  if (event.type === "created") return "created";
  return "status";
};

// ---- 抽屉 ----
const loadEvents = async (): Promise<void> => {
  if (!activeOrder.value) return;
  eventsLoading.value = true;
  try {
    events.value = await getEvents(activeOrder.value.id);
  } catch {
    events.value = [];
  } finally {
    eventsLoading.value = false;
  }
};

const openDrawer = async (order: OrderItem): Promise<void> => {
  activeOrder.value = order;
  commentDraft.value = "";
  drawerOpen.value = true;
  events.value = [];
  await loadEvents();
};

const applyOrder = (next: OrderItem): void => {
  orders.value = orders.value.map((item) =>
    item.id === next.id ? next : item
  );
  activeOrder.value = next;
};

const changeStatus = async (to: OrderStatus): Promise<void> => {
  if (!activeOrder.value || acting.value) return;
  const target = activeOrder.value;
  const isReopen = to === "pending";

  if (isReopen) {
    try {
      await ElMessageBox.confirm(
        "重新打开后工单会回到「待处理」，确定吗？",
        "重新打开工单",
        {
          type: "warning",
          confirmButtonText: "重新打开",
          cancelButtonText: "取消",
        }
      );
    } catch {
      return;
    }
  }

  acting.value = true;
  try {
    const updated = await updateStatus(target.id, to);
    applyOrder(updated);
    await loadEvents();
    ElMessage.success(
      isReopen ? "工单已重新打开" : `状态已变更为「${STATUS_META[to].label}」`
    );
    void load();
  } catch (err) {
    ElMessage.error((err as Error).message || "状态更新失败");
  } finally {
    acting.value = false;
  }
};

const submitComment = async (): Promise<void> => {
  if (!activeOrder.value || acting.value) return;
  const content = commentDraft.value.trim();
  if (!content) {
    ElMessage.warning("请先输入评论内容");
    return;
  }
  acting.value = true;
  try {
    await addComment(activeOrder.value.id, content);
    commentDraft.value = "";
    await loadEvents();
    ElMessage.success("评论已提交");
    void load();
  } catch (err) {
    ElMessage.error((err as Error).message || "评论提交失败");
  } finally {
    acting.value = false;
  }
};

// ---- 新建 ----
const openCreate = (): void => {
  createForm.title = "";
  createForm.description = "";
  createForm.priority = "medium";
  createForm.assigneeId = assignees.value[0]?.id ?? "";
  createVisible.value = true;
  createFormRef.value?.clearValidate();
};

const submitCreate = async (): Promise<void> => {
  if (!createFormRef.value) return;
  try {
    await createFormRef.value.validate();
  } catch {
    return;
  }
  createSubmitting.value = true;
  try {
    const created = await createOrder({ ...createForm });
    createVisible.value = false;
    ElMessage.success(`工单 ${created.code} 已创建`);
    statusFilter.value = "all";
    page.value = 1;
    await load();
  } catch (err) {
    ElMessage.error((err as Error).message || "创建失败");
  } finally {
    createSubmitting.value = false;
  }
};

/** 让搜索框清空后能立即可恢复（避免防抖残留） */
const clearKeyword = (): void => {
  keyword.value = "";
};
</script>

<template>
  <div class="orders">
    <header class="orders__head">
      <div class="orders__title">
        <div class="orders__title-row">
          <span class="orders__accent" />
          <h1>工单中心</h1>
        </div>
        <p>提交、流转与追踪知识库相关问题，所有状态变更都会沉淀为时间线。</p>
      </div>
      <div class="orders__head-right">
        <el-button type="primary" @click="openCreate">
          <el-icon :size="14"><Icon icon="mdi:plus" /></el-icon>
          新建工单
        </el-button>
      </div>
    </header>

    <div class="orders__tabs">
      <button
        v-for="tab in STATUS_TABS"
        :key="tab.key"
        type="button"
        class="tab"
        :class="{ 'is-active': statusFilter === tab.key }"
        @click="statusFilter = tab.key"
      >
        {{ tab.label }}
        <span class="tab__count">{{ counts[tab.key] }}</span>
      </button>
    </div>

    <el-card shadow="never" class="orders__card">
      <div class="orders__bar">
        <el-input
          v-model="keyword"
          class="orders__search"
          placeholder="搜索工单标题 / 编号"
          clearable
          @clear="clearKeyword"
        >
          <template #prefix>
            <el-icon :size="14"><Icon icon="mdi:magnify" /></el-icon>
          </template>
        </el-input>
        <div class="orders__bar-right">
          <el-button text @click="load">
            <el-icon :size="14"><Icon icon="mdi:refresh" /></el-icon>
            刷新
          </el-button>
        </div>
      </div>

      <el-table
        v-loading="loading"
        :data="orders"
        row-key="id"
        class="orders__table"
        @row-click="openDrawer"
      >
        <el-table-column prop="code" label="工单号" width="132">
          <template #default="{ row }">
            <span class="orders__code">{{ row.code }}</span>
          </template>
        </el-table-column>

        <el-table-column prop="title" label="标题" min-width="280">
          <template #default="{ row }">
            <p class="orders__name">{{ row.title }}</p>
            <p class="orders__desc">{{ row.description || "（无描述）" }}</p>
          </template>
        </el-table-column>

        <el-table-column prop="status" label="状态" width="98">
          <template #default="{ row }">
            <span
              class="pill"
              :class="`pill--${statusMetaOf(row.status).tone}`"
            >
              {{ statusMetaOf(row.status).label }}
            </span>
          </template>
        </el-table-column>

        <el-table-column prop="priority" label="优先级" width="92">
          <template #default="{ row }">
            <span
              class="pill pill--ghost"
              :class="`pill--${priorityMetaOf(row.priority).tone}`"
            >
              {{ priorityMetaOf(row.priority).label }}
            </span>
          </template>
        </el-table-column>

        <el-table-column prop="assigneeName" label="处理人" width="124">
          <template #default="{ row }">
            <span class="orders__assignee">
              <i
                class="orders__avatar"
                :class="`orders__avatar--${avatarTone(row.assigneeName)}`"
              >
                {{ row.assigneeName.slice(0, 1) }}
              </i>
              {{ row.assigneeName }}
            </span>
          </template>
        </el-table-column>

        <el-table-column prop="updatedAt" label="更新时间" width="152">
          <template #default="{ row }">
            <span class="orders__time">{{ formatTime(row.updatedAt) }}</span>
          </template>
        </el-table-column>

        <el-table-column label="操作" width="88" fixed="right">
          <template #default="{ row }">
            <el-button
              link
              type="primary"
              size="small"
              @click.stop="openDrawer(row)"
              >查看</el-button
            >
          </template>
        </el-table-column>

        <template #empty>
          <el-empty
            :description="keyword ? '没有匹配的工单' : '这个状态下还没有工单'"
          />
        </template>
      </el-table>

      <footer class="orders__pager">
        <el-pagination
          v-model:current-page="page"
          v-model:page-size="pageSize"
          :page-sizes="PAGE_SIZES"
          :total="total"
          :hide-on-single-page="false"
          layout="total, sizes, prev, pager, next, jumper"
          background
        />
      </footer>
    </el-card>

    <!-- 新建工单 -->
    <el-dialog
      v-model="createVisible"
      title="新建工单"
      width="560px"
      class="order-dialog"
      :close-on-click-modal="false"
      append-to-body
    >
      <el-form
        ref="createFormRef"
        :model="createForm"
        :rules="createRules"
        label-position="top"
      >
        <el-form-item label="标题" prop="title">
          <el-input
            v-model="createForm.title"
            maxlength="100"
            show-word-limit
            placeholder="一句话描述问题"
          />
        </el-form-item>
        <el-form-item label="描述" prop="description">
          <el-input
            v-model="createForm.description"
            type="textarea"
            :rows="4"
            maxlength="500"
            show-word-limit
            resize="none"
            placeholder="复现步骤、影响范围、期望结果…"
          />
        </el-form-item>
        <div class="order-dialog__row">
          <el-form-item label="优先级" prop="priority">
            <el-select
              v-model="createForm.priority"
              class="order-dialog__select"
            >
              <el-option
                v-for="priority in (Object.keys(PRIORITY_META) as OrderPriority[])"
                :key="priority"
                :label="PRIORITY_META[priority].label"
                :value="priority"
              />
            </el-select>
          </el-form-item>
          <el-form-item label="处理人" prop="assigneeId">
            <el-select
              v-model="createForm.assigneeId"
              class="order-dialog__select"
              placeholder="选择处理人"
            >
              <el-option
                v-for="item in assignees"
                :key="item.id"
                :label="item.name"
                :value="item.id"
              />
            </el-select>
          </el-form-item>
        </div>
      </el-form>
      <template #footer>
        <div class="order-dialog__footer">
          <el-button @click="createVisible = false">取消</el-button>
          <el-button
            type="primary"
            :loading="createSubmitting"
            @click="submitCreate"
            >确定</el-button
          >
        </div>
      </template>
    </el-dialog>

    <!-- 工单详情 -->
    <el-drawer
      v-model="drawerOpen"
      :with-header="false"
      size="520px"
      class="order-drawer"
      append-to-body
    >
      <div v-if="activeOrder" class="detail">
        <header class="detail__head">
          <div>
            <p class="detail__code">{{ activeOrder.code }}</p>
            <h2 class="detail__title">{{ activeOrder.title }}</h2>
            <div class="detail__tags">
              <span
                class="pill"
                :class="`pill--${statusMetaOf(activeOrder.status).tone}`"
              >
                {{ statusMetaOf(activeOrder.status).label }}
              </span>
              <span
                class="pill pill--ghost"
                :class="`pill--${priorityMetaOf(activeOrder.priority).tone}`"
              >
                优先级 · {{ priorityMetaOf(activeOrder.priority).label }}
              </span>
            </div>
          </div>
          <button
            class="detail__close"
            type="button"
            title="关闭"
            @click="drawerOpen = false"
          >
            <Icon icon="mdi:close" />
          </button>
        </header>

        <section class="detail__meta">
          <div class="meta">
            <p class="meta__label">处理人</p>
            <p class="meta__value">
              <i
                class="orders__avatar"
                :class="`orders__avatar--${avatarTone(
                  activeOrder.assigneeName
                )}`"
              >
                {{ activeOrder.assigneeName.slice(0, 1) }}
              </i>
              {{ activeOrder.assigneeName }}
            </p>
          </div>
          <div class="meta">
            <p class="meta__label">提交人</p>
            <p class="meta__value">{{ activeOrder.reporter }}</p>
          </div>
          <div class="meta">
            <p class="meta__label">创建时间</p>
            <p class="meta__value">{{ formatTime(activeOrder.createdAt) }}</p>
          </div>
          <div class="meta">
            <p class="meta__label">更新时间</p>
            <p class="meta__value">{{ formatTime(activeOrder.updatedAt) }}</p>
          </div>
        </section>

        <section class="detail__block">
          <h3 class="detail__heading">问题描述</h3>
          <p class="detail__text">
            {{ activeOrder.description || "（无描述）" }}
          </p>
        </section>

        <section class="detail__block">
          <h3 class="detail__heading">流转操作</h3>
          <div class="detail__actions">
            <el-button
              v-for="action in actions"
              :key="action.to"
              :type="action.primary ? 'primary' : 'default'"
              :loading="acting && action.primary"
              @click="changeStatus(action.to)"
            >
              {{ action.label }}
            </el-button>
            <span v-if="!actions.length" class="detail__hint"
              >当前状态没有可用的流转</span
            >
          </div>
        </section>

        <section class="detail__block">
          <h3 class="detail__heading">
            评论
            <span class="detail__count">{{ comments.length }}</span>
          </h3>
          <div class="comment-box">
            <el-input
              v-model="commentDraft"
              type="textarea"
              :rows="3"
              maxlength="1000"
              show-word-limit
              resize="none"
              placeholder="补充进展、@处理人、记录结论…"
            />
            <div class="comment-box__foot">
              <span class="comment-box__as"
                >以「{{ currentUserName }}」身份评论</span
              >
              <el-button
                type="primary"
                size="small"
                :loading="acting"
                @click="submitComment"
              >
                <el-icon :size="13"><Icon icon="mdi:send" /></el-icon>
                发表评论
              </el-button>
            </div>
          </div>

          <ul v-if="comments.length" class="comment-list">
            <li v-for="comment in comments" :key="comment.id" class="comment">
              <i
                class="orders__avatar"
                :class="`orders__avatar--${avatarTone(comment.actor)}`"
              >
                {{ comment.actor.slice(0, 1) }}
              </i>
              <div class="comment__main">
                <p class="comment__head">
                  <span class="comment__author">{{ comment.actor }}</span>
                  <span class="comment__time">{{
                    formatTime(comment.createdAt)
                  }}</span>
                </p>
                <p class="comment__text">{{ comment.content }}</p>
              </div>
            </li>
          </ul>
          <p v-else class="detail__hint">还没有评论，说点什么吧。</p>
        </section>

        <section class="detail__block">
          <h3 class="detail__heading">事件时间线</h3>
          <p v-if="eventsLoading" class="detail__hint">加载中…</p>
          <el-timeline v-else class="timeline">
            <el-timeline-item
              v-for="event in events"
              :key="event.id"
              :timestamp="formatTime(event.createdAt)"
              placement="top"
              :color="
                eventTone(event) === 'comment'
                  ? '#16a34a'
                  : eventTone(event) === 'reopened'
                  ? '#d97706'
                  : eventTone(event) === 'created'
                  ? '#94a3b8'
                  : '#4f46e5'
              "
            >
              <p class="timeline__title">{{ eventTitle(event) }}</p>
              <p
                v-if="event.type === 'comment' && event.content"
                class="timeline__text"
              >
                {{ event.content }}
              </p>
            </el-timeline-item>
          </el-timeline>
        </section>
      </div>
    </el-drawer>
  </div>
</template>

<style scoped lang="scss">
@use "../assets/styles/variables" as *;

.orders {
  max-width: 1180px;
  margin: 0 auto;
}

.orders__head {
  display: flex;
  align-items: flex-start;
  gap: $space-4;
  margin-bottom: $space-4;
}

// 竖条 + 标题同一行，垂直居中；描述另起一行
.orders__title-row {
  display: flex;
  align-items: center;
  gap: 8px;
}

.orders__title {
  flex: 1;
  min-width: 0;

  h1 {
    margin: 0;
    font-size: 22px;
    font-weight: 700;
    line-height: 1.3;
    color: $text-primary;
  }

  p {
    margin: 4px 0 0;
    font-size: 13px;
    color: $text-secondary;
  }
}

.orders__accent {
  display: inline-block;
  width: 4px;
  height: 18px;
  flex-shrink: 0;
  border-radius: 2px;
  background: $primary;
}

.orders__head-right {
  display: flex;
  align-items: center;
  gap: $space-3;
  padding-top: 2px;
}

.orders__tabs {
  display: flex;
  flex-wrap: wrap;
  gap: $space-2;
  margin-bottom: $space-3;
}

.tab {
  display: inline-flex;
  align-items: center;
  gap: 6px;
  padding: 6px 14px;
  border: 1px solid transparent;
  border-radius: 999px;
  background: rgba(79, 70, 229, 0.06);
  color: $text-secondary;
  font-size: 13px;
  cursor: pointer;
  transition: background 0.15s ease, color 0.15s ease;

  &:hover {
    color: $primary;
  }

  &.is-active {
    background: rgba(79, 70, 229, 0.12);
    border-color: rgba(79, 70, 229, 0.28);
    color: $primary;
    font-weight: 600;
  }

  &__count {
    padding: 0 6px;
    border-radius: 999px;
    background: rgba(15, 23, 42, 0.06);
    font-size: 11px;
    line-height: 17px;
  }

  &.is-active &__count {
    background: rgba(79, 70, 229, 0.18);
  }
}

.orders__card {
  border-radius: $radius-lg;
}

.orders__bar {
  display: flex;
  align-items: center;
  gap: $space-3;
  margin-bottom: $space-3;
}

.orders__search {
  max-width: 320px;
}

.orders__bar-right {
  margin-left: auto;
}

.orders__table {
  cursor: pointer;

  :deep(.el-table__row:hover > td) {
    background: rgba(79, 70, 229, 0.03);
  }
}

.orders__code {
  font-family: "SFMono-Regular", Consolas, monospace;
  font-size: 12px;
  color: $text-secondary;
}

.orders__name {
  margin: 0;
  font-size: 13px;
  font-weight: 500;
  color: $text-primary;
}

.orders__desc {
  margin: 2px 0 0;
  font-size: 12px;
  color: $text-secondary;
  overflow: hidden;
  text-overflow: ellipsis;
  display: -webkit-box;
  -webkit-line-clamp: 1;
  -webkit-box-orient: vertical;
}

.orders__assignee {
  display: inline-flex;
  align-items: center;
  gap: 6px;
  font-size: 13px;
  color: $text-primary;
}

.orders__avatar {
  display: inline-flex;
  align-items: center;
  justify-content: center;
  width: 22px;
  height: 22px;
  border-radius: 50%;
  font-size: 11px;
  font-weight: 600;
  font-style: normal;
  color: #fff;
  background: $primary;
  flex-shrink: 0;

  &--0 {
    background: #6366f1;
  }

  &--1 {
    background: #0ea5e9;
  }

  &--2 {
    background: #10b981;
  }

  &--3 {
    background: #f59e0b;
  }

  &--4 {
    background: #ec4899;
  }
}

.orders__time {
  font-size: 12px;
  color: $text-secondary;
}

.orders__pager {
  display: flex;
  justify-content: flex-end;
  flex-wrap: wrap;
  margin-top: $space-3;
}

// ---- 状态/优先级胶囊 ----
.pill {
  display: inline-block;
  padding: 2px 9px;
  border-radius: 999px;
  font-size: 11px;
  font-weight: 600;
  line-height: 18px;
  white-space: nowrap;

  &--pending {
    background: rgba(100, 116, 139, 0.12);
    color: #475569;
  }

  &--processing {
    background: rgba(79, 70, 229, 0.12);
    color: $primary;
  }

  &--resolved {
    background: rgba(22, 163, 74, 0.12);
    color: $success;
  }

  &--closed {
    background: rgba(148, 163, 184, 0.18);
    color: #64748b;
  }

  &--low {
    background: rgba(100, 116, 139, 0.1);
    color: #64748b;
  }

  &--medium {
    background: rgba(14, 165, 233, 0.12);
    color: #0284c7;
  }

  &--high {
    background: rgba(217, 119, 6, 0.12);
    color: $warning;
  }

  &--urgent {
    background: rgba(220, 38, 38, 0.12);
    color: $danger;
  }
}

// ---- 详情抽屉 ----
.detail {
  padding: 0 4px;
}

.detail__head {
  display: flex;
  align-items: flex-start;
  gap: $space-3;
  padding-bottom: $space-3;
  border-bottom: 1px solid $border-color;
}

.detail__code {
  margin: 0;
  font-family: "SFMono-Regular", Consolas, monospace;
  font-size: 12px;
  color: $text-secondary;
}

.detail__title {
  margin: 4px 0 8px;
  font-size: 17px;
  font-weight: 600;
  line-height: 1.45;
  color: $text-primary;
}

.detail__tags {
  display: flex;
  gap: 6px;
  flex-wrap: wrap;
}

.detail__close {
  margin-left: auto;
  display: inline-flex;
  align-items: center;
  justify-content: center;
  width: 26px;
  height: 26px;
  border: none;
  border-radius: $radius-sm;
  background: transparent;
  color: #9aa3b2;
  font-size: 16px;
  cursor: pointer;

  &:hover {
    background: rgba(15, 23, 42, 0.06);
    color: $text-primary;
  }
}

.detail__meta {
  display: grid;
  grid-template-columns: repeat(2, minmax(0, 1fr));
  gap: $space-3;
  padding: $space-3 0;
  border-bottom: 1px solid $border-color;
}

.meta {
  &__label {
    margin: 0;
    font-size: 11px;
    color: #9aa3b2;
  }

  &__value {
    display: flex;
    align-items: center;
    gap: 6px;
    margin: 3px 0 0;
    font-size: 13px;
    color: $text-primary;
  }
}

.detail__block {
  padding: $space-4 0;
  border-bottom: 1px solid $border-color;

  &:last-child {
    border-bottom: none;
  }
}

.detail__heading {
  display: flex;
  align-items: center;
  gap: 6px;
  margin: 0 0 $space-2;
  font-size: 13px;
  font-weight: 600;
  color: $text-primary;
}

.detail__count {
  padding: 0 6px;
  border-radius: 999px;
  background: rgba(79, 70, 229, 0.1);
  color: $primary;
  font-size: 11px;
  font-weight: 500;
}

.detail__text {
  margin: 0;
  font-size: 13px;
  line-height: 1.75;
  color: $text-secondary;
  white-space: pre-wrap;
}

.detail__hint {
  margin: 0;
  font-size: 12px;
  color: #9aa3b2;
}

.detail__actions {
  display: flex;
  gap: $space-2;
  flex-wrap: wrap;
}

// ---- 评论 ----
.comment-box {
  padding: $space-3;
  border: 1px solid $border-color;
  border-radius: $radius-md;
  background: #fafbfe;

  &__foot {
    display: flex;
    align-items: center;
    justify-content: space-between;
    margin-top: $space-2;
  }

  &__as {
    font-size: 11px;
    color: #9aa3b2;
  }
}

.comment-list {
  margin: $space-3 0 0;
  padding: 0;
  list-style: none;
  display: flex;
  flex-direction: column;
  gap: $space-3;
}

.comment {
  display: flex;
  gap: $space-2;

  &__main {
    flex: 1;
    min-width: 0;
  }

  &__head {
    display: flex;
    align-items: baseline;
    gap: $space-2;
    margin: 0 0 2px;
  }

  &__author {
    font-size: 12px;
    font-weight: 600;
    color: $text-primary;
  }

  &__time {
    font-size: 11px;
    color: #9aa3b2;
  }

  &__text {
    margin: 0;
    font-size: 13px;
    line-height: 1.7;
    color: $text-secondary;
    white-space: pre-wrap;
  }
}

.timeline {
  padding-left: 2px;

  &__title {
    margin: 0;
    font-size: 13px;
    color: $text-primary;
  }

  &__text {
    margin: 3px 0 0;
    font-size: 12px;
    line-height: 1.6;
    color: $text-secondary;
  }
}

// ---- 新建弹窗 ----
.order-dialog {
  :deep(.el-dialog) {
    border-radius: 14px;
    padding: $space-5 $space-5 $space-4;
    box-shadow: 0 18px 48px rgba(15, 23, 42, 0.16);
  }

  :deep(.el-dialog__title) {
    font-size: 16px;
    font-weight: 600;
  }

  &__row {
    display: grid;
    grid-template-columns: repeat(2, minmax(0, 1fr));
    gap: $space-3;
  }

  &__select {
    width: 100%;
  }

  &__footer {
    display: flex;
    justify-content: flex-end;
    gap: $space-2;
  }
}

.order-drawer {
  :deep(.el-drawer__body) {
    padding: $space-4 $space-5;
  }
}

@media (max-width: $bp-md) {
  .orders__head {
    flex-direction: column;
  }

  .orders__search {
    max-width: none;
  }

  .order-dialog__row {
    grid-template-columns: 1fr;
  }

  .detail__meta {
    grid-template-columns: 1fr;
  }
}
</style>
