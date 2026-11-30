<script setup lang="ts">
import { computed, onMounted } from "vue";
import { useRoute, useRouter } from "vue-router";
import { Icon } from "@iconify/vue";
import { ElMessage } from "element-plus";

import { useAppStore } from "@/stores/app";
import { useUserStore } from "@/stores/user";

defineOptions({ name: "AppRootShell" });

interface NavItem {
  path: string;
  title: string;
  icon: string;
}

/** 侧边栏顶部的「知识入库 / 资料管理」切换组：左右并排的两个胶囊（图标在上、文字在下） */
const moduleItems: NavItem[] = [
  { path: "/docs", title: "资料管理", icon: "mdi:bookshelf" },
  { path: "/kb", title: "知识入库", icon: "mdi:cloud-upload-outline" },
];

/** 其余导航：与 router/index.ts 中的子路由一一对应 */
const baseNavItems: NavItem[] = [
  { path: "/chat", title: "智能助手", icon: "mdi:robot-happy-outline" },
  {
    path: "/orders",
    title: "工单中心",
    icon: "mdi:ticket-confirmation-outline",
  },
  { path: "/legal", title: "法务审查", icon: "mdi:scale-balance" },
  { path: "/eval", title: "问答评测", icon: "mdi:chart-box-outline" },
  { path: "/intent", title: "意图路由", icon: "mdi:sitemap-outline" },
  {
    path: "/audit",
    title: "审计日志",
    icon: "mdi:file-document-multiple-outline",
  },
];

const route = useRoute();
const router = useRouter();
const appStore = useAppStore();
const userStore = useUserStore();

const navItems = computed<NavItem[]>(() => {
  const items = [...baseNavItems];
  if (userStore.isAdmin) {
    items.push({
      path: "/admin/users",
      title: "用户管理",
      icon: "mdi:account-cog-outline",
    });
  }
  return items;
});

// 刷新后与本地缓存/后端核对一次登录态，顶栏名字才不会闪空
onMounted(() => {
  void userStore.restore();
});

/** 顶栏用户菜单：目前只有「退出登录」 */
const onUserCommand = async (command: string) => {
  if (command !== "logout") return;
  await userStore.logout();
  ElMessage.success("已退出登录");
  await router.replace("/login");
};

// 菜单高亮跟随路由：只取一级路径，保证 /kb/123 这类子路径也能高亮「知识入库」
const activeMenu = computed(() => {
  // 文件夹 / 文档详情挂在 /kb/f/... 下，但逻辑上属于「资料管理」
  if (route.path.startsWith("/kb/f/")) return "/docs";
  if (route.path.startsWith("/admin/users")) return "/admin/users";
  const segment = route.path.split("/").filter(Boolean)[0];
  return segment ? `/${segment}` : "/kb";
});

const pageTitle = computed(
  () => (route.meta.title as string | undefined) ?? "wukong-rag"
);
</script>

<template>
  <el-container class="shell">
    <!-- 侧边栏 -->
    <el-aside :width="appStore.sidebarWidth" class="shell__aside">
      <div class="brand">
        <Icon icon="mdi:paw" class="brand__logo" />
        <span v-show="!appStore.collapsed" class="brand__name">悟空 RAG</span>
      </div>

      <!-- 知识入库 / 资料管理：左右并排的胶囊切换 -->
      <nav
        class="shell__modules"
        :class="{ 'is-collapsed': appStore.collapsed }"
      >
        <RouterLink
          v-for="item in moduleItems"
          :key="item.path"
          :to="item.path"
          class="module-chip"
          :class="{ 'is-active': activeMenu === item.path }"
          :title="item.title"
        >
          <el-icon class="module-chip__icon"
            ><Icon :icon="item.icon"
          /></el-icon>
          <span v-show="!appStore.collapsed" class="module-chip__label">{{
            item.title
          }}</span>
        </RouterLink>
      </nav>

      <el-menu
        :default-active="activeMenu"
        :collapse="appStore.collapsed"
        :collapse-transition="false"
        router
        class="shell__menu"
      >
        <el-menu-item
          v-for="item in navItems"
          :key="item.path"
          :index="item.path"
        >
          <el-icon><Icon :icon="item.icon" /></el-icon>
          <template #title>{{ item.title }}</template>
        </el-menu-item>
      </el-menu>

      <div v-show="!appStore.collapsed" class="shell__aside-footer">
        v0.0.0 · dev
      </div>
    </el-aside>

    <!-- 右侧：头 + 内容 -->
    <el-container class="shell__body">
      <el-header height="56px" class="shell__header">
        <div class="shell__header-left">
          <el-tooltip
            :content="appStore.collapsed ? '展开菜单' : '收起菜单'"
            placement="bottom"
          >
            <el-button
              text
              class="shell__collapse"
              @click="appStore.toggleSidebar()"
            >
              <el-icon>
                <Icon
                  :icon="appStore.collapsed ? 'mdi:menu-open' : 'mdi:menu'"
                />
              </el-icon>
            </el-button>
          </el-tooltip>
          <span class="shell__title">{{ pageTitle }}</span>
        </div>

        <div class="shell__header-right">
          <el-tag type="info" effect="plain" size="small">开发环境</el-tag>

          <el-dropdown trigger="click" @command="onUserCommand">
            <span class="shell__user">
              <el-avatar :size="28" class="shell__avatar">{{
                userStore.initials
              }}</el-avatar>
              <span v-show="!appStore.collapsed" class="shell__user-name">{{
                userStore.user?.displayName ?? "未登录"
              }}</span>
              <el-icon class="shell__user-arrow">
                <Icon icon="mdi:chevron-down" />
              </el-icon>
            </span>
            <template #dropdown>
              <el-dropdown-menu>
                <el-dropdown-item disabled>
                  {{ userStore.user?.username ?? "-" }} ·
                  {{ userStore.user?.role ?? "未登录" }}
                </el-dropdown-item>
                <el-dropdown-item command="logout" divided>
                  退出登录
                </el-dropdown-item>
              </el-dropdown-menu>
            </template>
          </el-dropdown>
        </div>
      </el-header>

      <el-main class="shell__main">
        <router-view v-slot="{ Component }">
          <transition name="fade-slide" mode="out-in">
            <component :is="Component" />
          </transition>
        </router-view>
      </el-main>
    </el-container>
  </el-container>
</template>

<style scoped lang="scss">
@use "../assets/styles/variables" as *;

.shell {
  height: 100vh;
  overflow: hidden;

  &__aside {
    display: flex;
    flex-direction: column;
    height: 100%;
    background: $bg-sider;
    transition: width 0.2s ease;
    overflow: hidden;
  }

  // 知识入库 / 资料管理：左右并排的胶囊容器
  &__modules {
    display: flex;
    gap: 4px;
    margin: 0 $space-2 $space-3;
    padding: 4px;
    border-radius: 14px;
    background: rgba(255, 255, 255, 0.06);
    border: 1px solid rgba(255, 255, 255, 0.08);
    flex-shrink: 0;

    // 折叠态：两个胶囊竖排，只留图标
    &.is-collapsed {
      flex-direction: column;
      margin: 0 $space-2 $space-2;
    }
  }

  &__menu {
    flex: 1;
    overflow-y: auto;
    overflow-x: hidden;
    border-right: none;
    background: transparent;

    :deep(.el-menu-item) {
      height: 46px;
      margin: 2px 8px;
      border-radius: $radius-md;
      color: rgba(255, 255, 255, 0.72);
      transition: background 0.16s ease, color 0.16s ease;

      &:hover {
        color: #fff;
        background: rgba(255, 255, 255, 0.08);
      }

      &.is-active {
        color: #fff;
        background: linear-gradient(135deg, #6366f1 0%, $primary 100%);
        box-shadow: 0 6px 16px rgba(79, 70, 229, 0.32);
        font-weight: 500;
      }
    }
  }

  &__aside-footer {
    padding: $space-3 $space-4;
    font-size: 12px;
    color: rgba(255, 255, 255, 0.35);
    border-top: 1px solid rgba(255, 255, 255, 0.06);
  }

  &__body {
    height: 100%;
    min-width: 0;
  }

  &__header {
    display: flex;
    align-items: center;
    justify-content: space-between;
    padding: 0 $space-4;
    background: $bg-card;
    border-bottom: 1px solid $border-color;
  }

  &__header-left,
  &__header-right {
    display: flex;
    align-items: center;
    gap: $space-2;
  }

  &__title {
    font-size: 15px;
    font-weight: 600;
    color: $text-primary;
  }

  &__avatar {
    background: $primary;
    font-size: 13px;
  }

  // 顶栏用户区：头像 + 名字 + 下拉箭头
  &__user {
    display: inline-flex;
    align-items: center;
    gap: 6px;
    padding: 2px 6px 2px 2px;
    border-radius: 999px;
    cursor: pointer;
    outline: none;
    transition: background 0.15s ease;

    &:hover {
      background: rgba(79, 70, 229, 0.08);
    }
  }

  &__user-name {
    max-width: 96px;
    overflow: hidden;
    text-overflow: ellipsis;
    white-space: nowrap;
    font-size: 13px;
    color: $text-primary;
  }

  &__user-arrow {
    font-size: 14px;
    color: $text-secondary;
  }

  &__main {
    padding: $space-4;
    background: $bg-body;
    overflow-y: auto;
  }
}

.brand {
  display: flex;
  align-items: center;
  gap: $space-2;
  height: 56px;
  padding: 0 $space-4;
  flex-shrink: 0;

  &__logo {
    font-size: 22px;
    color: $primary-light;
    flex-shrink: 0;
  }

  &__name {
    font-size: 16px;
    font-weight: 600;
    color: #fff;
    white-space: nowrap;
  }
}

// 胶囊切换里的单个选项：图标在上、文字在下
.module-chip {
  flex: 1;
  display: flex;
  flex-direction: column;
  align-items: center;
  justify-content: center;
  gap: 4px;
  min-width: 0;
  padding: 8px 4px;
  border-radius: 10px;
  color: rgba(255, 255, 255, 0.66);
  font-size: 12px;
  line-height: 1.2;
  text-decoration: none;
  transition: background 0.16s ease, color 0.16s ease, box-shadow 0.16s ease;

  &:hover {
    color: #fff;
    background: rgba(255, 255, 255, 0.08);
  }

  &.is-active {
    color: #fff;
    font-weight: 500;
    background: linear-gradient(135deg, #6366f1 0%, $primary 100%);
    box-shadow: 0 6px 16px rgba(79, 70, 229, 0.32);
  }

  &__icon {
    font-size: 18px;
    flex-shrink: 0;
  }

  &__label {
    max-width: 100%;
    overflow: hidden;
    text-overflow: ellipsis;
    white-space: nowrap;
  }
}
</style>
