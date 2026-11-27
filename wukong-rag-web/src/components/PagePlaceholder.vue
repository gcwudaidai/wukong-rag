<script setup lang="ts">
import { Icon } from '@iconify/vue'

withDefaults(
  defineProps<{
    title: string
    icon: string
    description?: string
  }>(),
  { description: '页面占位，业务功能待接入。' },
)
</script>

<template>
  <el-card class="placeholder" shadow="never">
    <div class="placeholder__head">
      <el-icon class="placeholder__icon"><Icon :icon="icon" /></el-icon>
      <div class="placeholder__heading">
        <h2 class="placeholder__title">{{ title }}</h2>
        <p class="placeholder__desc">{{ description }}</p>
      </div>
      <el-tag type="warning" effect="plain" size="small">待实现</el-tag>
    </div>

    <div class="placeholder__body">
      <el-empty description="占位内容" :image-size="72" />
    </div>
  </el-card>
</template>

<style scoped lang="scss">
@use '../assets/styles/variables' as *;

.placeholder {
  border: none;
  border-radius: $radius-lg;
  box-shadow: $shadow-sm;

  &__head {
    display: flex;
    align-items: flex-start;
    gap: $space-3;
  }

  &__icon {
    font-size: 26px;
    color: $primary;
    padding-top: 2px;
  }

  &__heading {
    flex: 1;
    min-width: 0;
  }

  &__title {
    font-size: 16px;
    font-weight: 600;
    color: $text-primary;
  }

  &__desc {
    margin-top: $space-1;
    font-size: 13px;
    color: $text-secondary;
  }

  &__body {
    margin-top: $space-4;
    border: 1px dashed $border-color;
    border-radius: $radius-md;
    background: $bg-body;
  }
}
</style>
