<script setup lang="ts">
import { computed, onMounted, ref } from 'vue'
import { ElMessage } from 'element-plus'
import { useRouter } from 'vue-router'

import {
  getAccessMeta,
  getAdminUsers,
  updateAdminUser,
  type AccessMeta,
  type AdminUser,
} from '@/api/admin'
import { useUserStore } from '@/stores/user'

defineOptions({ name: 'UserManagementView' })

const router = useRouter()
const userStore = useUserStore()
const loading = ref(false)
const saving = ref(false)
const keyword = ref('')
const users = ref<AdminUser[]>([])
const meta = ref<AccessMeta>({ roles: [], clearances: [], departments: [] })
const dialogVisible = ref(false)
const editing = ref<AdminUser | null>(null)
const editRoles = ref<string[]>([])
const editClearance = ref('')
const editDepartment = ref('')

const roleName = (id: string): string => meta.value.roles.find((item) => item.id === id)?.name ?? id
const clearanceName = (id: string | null): string =>
  meta.value.clearances.find((item) => item.id === id)?.name ?? id ?? '-'
const clearanceDescription = (id: string | null): string =>
  meta.value.clearances.find((item) => item.id === id)?.description ?? ''
const clearanceOptionLabel = (item: { id: string; name: string; description?: string }): string =>
  item.description ? `${item.name}（${item.description}）` : `${item.name} (${item.id})`
const departmentName = (id: string | null): string =>
  meta.value.departments.find((item) => item.id === id)?.name ?? id ?? '-'

const rolePreview = computed(() =>
  editRoles.value.length ? editRoles.value.map(roleName).join('、') : '普通用户'
)
const clearancePreview = computed(() => clearanceName(editClearance.value))

function errorText(error: unknown): string {
  const value = error as { friendlyMessage?: string; message?: string }
  return value?.friendlyMessage || value?.message || '操作失败，请稍后重试'
}

async function loadMeta(): Promise<void> {
  meta.value = await getAccessMeta()
}

async function loadUsers(): Promise<void> {
  loading.value = true
  try {
    const data = await getAdminUsers(keyword.value)
    users.value = data.items
  } catch (error) {
    ElMessage.error(errorText(error))
  } finally {
    loading.value = false
  }
}

async function refresh(): Promise<void> {
  await Promise.all([loadMeta(), loadUsers()])
}

function openEdit(row: AdminUser): void {
  editing.value = row
  editRoles.value = [...(row.roles ?? [])]
  editClearance.value = row.clearance ?? 'internal'
  editDepartment.value = row.departmentId ?? 'dept_wukong'
  dialogVisible.value = true
}

async function save(): Promise<void> {
  if (!editing.value) return
  if (!editRoles.value.length) {
    ElMessage.warning('请至少选择一个角色')
    return
  }
  saving.value = true
  try {
    const updated = await updateAdminUser(editing.value.id, {
      roles: editRoles.value,
      clearance: editClearance.value,
      department_id: editDepartment.value,
    })
    dialogVisible.value = false
    await loadUsers()

    if (updated.id === userStore.user?.id) {
      await userStore.restore()
      if (!userStore.isAdmin) {
        ElMessage.success('已保存，你的管理员角色已移除')
        await router.replace('/docs')
        return
      }
      ElMessage.success('已保存，自己的角色 / 密级已更新')
      return
    }
    ElMessage.success('已保存，用户下次登录 / 刷新后生效')
  } catch (error) {
    ElMessage.error(errorText(error))
  } finally {
    saving.value = false
  }
}

onMounted(() => {
  void refresh()
})
</script>

<template>
  <section class="users">
    <header class="users__head">
      <div>
        <h2>用户管理</h2>
        <p>角色与密级以 ID 为准，中文名称由服务端根据 ID 派生；密级下拉会显示含义（公开文档 / 内部文档 / 部门级 / 公司核心级），保存会直接写入 MongoDB。</p>
      </div>
      <el-tag type="info" effect="plain">管理员</el-tag>
    </header>

    <div class="users__bar">
      <el-input
        v-model="keyword"
        clearable
        placeholder="搜索用户名 / 显示名"
        class="users__search"
        @keyup.enter="loadUsers"
      />
      <el-button @click="loadUsers">搜索</el-button>
      <el-button @click="refresh">刷新</el-button>
    </div>

    <el-table v-loading="loading" :data="users" class="users__table" row-key="id">
      <el-table-column label="用户" min-width="180">
        <template #default="{ row }">
          <div class="user-cell__name">{{ row.displayName }}</div>
          <div class="user-cell__sub">@{{ row.username }}</div>
        </template>
      </el-table-column>
      <el-table-column label="部门" min-width="150">
        <template #default="{ row }">{{ departmentName(row.departmentId) }}</template>
      </el-table-column>
      <el-table-column label="角色（中文 / ID）" min-width="220">
        <template #default="{ row }">
          <div>{{ row.role }}</div>
          <div class="user-cell__sub">{{ (row.roles ?? []).join(', ') }}</div>
        </template>
      </el-table-column>
      <el-table-column label="密级（中文 / ID）" min-width="170">
        <template #default="{ row }">
          <el-tag size="small" effect="light">{{ row.clearanceName }}</el-tag>
          <span class="user-cell__sub">{{ row.clearance }}</span>
          <div class="user-cell__sub">{{ clearanceDescription(row.clearance) }}</div>
        </template>
      </el-table-column>
      <el-table-column label="操作" width="100" align="right">
        <template #default="{ row }">
          <el-button link type="primary" @click="openEdit(row)">编辑</el-button>
        </template>
      </el-table-column>
    </el-table>

    <el-dialog v-model="dialogVisible" title="编辑用户角色 / 密级" width="520px">
      <div v-if="editing" class="editor">
        <div class="editor__user">
          <div class="editor__name">{{ editing.displayName }}</div>
          <div class="user-cell__sub">@{{ editing.username }}</div>
        </div>

        <label class="editor__label">角色 ID（可多选）</label>
        <el-select v-model="editRoles" multiple class="editor__control" placeholder="选择角色">
          <el-option
            v-for="item in meta.roles"
            :key="item.id"
            :label="`${item.name} (${item.id})`"
            :value="item.id"
          />
        </el-select>

        <label class="editor__label">密级 ID</label>
        <el-select v-model="editClearance" class="editor__control" placeholder="选择密级">
          <el-option
            v-for="item in meta.clearances"
            :key="item.id"
            :label="clearanceOptionLabel(item)"
            :value="item.id"
          />
        </el-select>

        <label class="editor__label">所属部门</label>
        <el-select v-model="editDepartment" class="editor__control" placeholder="选择部门">
          <el-option
            v-for="item in meta.departments"
            :key="item.id"
            :label="item.name"
            :value="item.id"
          />
        </el-select>

        <div class="editor__preview">
          <div>中文角色：<strong>{{ rolePreview }}</strong></div>
          <div>
            中文密级：<strong>{{ clearancePreview }}</strong>
            <span v-if="clearanceDescription(editClearance)" class="user-cell__sub">
              · {{ clearanceDescription(editClearance) }}
            </span>
          </div>
          <div class="user-cell__sub">保存后以 ID 为准，中文名会自动重新派生。</div>
        </div>
      </div>
      <template #footer>
        <el-button @click="dialogVisible = false">取消</el-button>
        <el-button type="primary" :loading="saving" @click="save">保存</el-button>
      </template>
    </el-dialog>
  </section>
</template>

<style scoped lang="scss">
@use "../assets/styles/variables" as *;

.users {
  padding: $space-5;

  &__head {
    display: flex;
    align-items: flex-start;
    justify-content: space-between;
    gap: $space-3;

    h2 {
      margin: 0;
      font-size: 20px;
    }

    p {
      margin: 6px 0 0;
      color: $text-secondary;
      font-size: 13px;
    }
  }

  &__bar {
    display: flex;
    gap: $space-2;
    margin: $space-4 0 $space-3;
  }

  &__search {
    max-width: 300px;
  }

  &__table {
    border-radius: $radius-lg;
  }
}

.user-cell {
  &__name {
    font-weight: 600;
  }

  &__sub {
    margin-top: 2px;
    color: $text-secondary;
    font-size: 12px;
  }
}

.editor {
  display: flex;
  flex-direction: column;

  &__user {
    margin-bottom: $space-4;
    padding: $space-3;
    border-radius: $radius-md;
    background: $bg-muted;
  }

  &__name {
    font-weight: 600;
  }

  &__label {
    margin: $space-3 0 6px;
    color: $text-secondary;
    font-size: 13px;
  }

  &__control {
    width: 100%;
  }

  &__preview {
    margin-top: $space-4;
    padding: $space-3;
    border-radius: $radius-md;
    background: $bg-muted;
    font-size: 13px;
    line-height: 1.9;
  }
}
</style>
