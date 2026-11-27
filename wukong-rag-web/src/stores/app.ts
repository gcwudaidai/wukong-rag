import { computed, ref, watch } from 'vue'
import { defineStore } from 'pinia'

const STORAGE_KEY = 'wukong:sidebar-collapsed'

const readCollapsed = (): boolean => {
  // SSR / 单测环境下没有 localStorage
  if (typeof localStorage === 'undefined') return false
  return localStorage.getItem(STORAGE_KEY) === '1'
}

const writeCollapsed = (value: boolean): void => {
  if (typeof localStorage === 'undefined') return
  localStorage.setItem(STORAGE_KEY, value ? '1' : '0')
}

/** 全局 UI 状态：侧边栏折叠等 */
export const useAppStore = defineStore('app', () => {
  const collapsed = ref(readCollapsed())

  watch(collapsed, writeCollapsed)

  const toggleSidebar = () => {
    collapsed.value = !collapsed.value
  }

  /** el-aside 宽度：折叠 64px，展开 220px */
  const sidebarWidth = computed(() => (collapsed.value ? '64px' : '220px'))

  return { collapsed, sidebarWidth, toggleSidebar }
})
