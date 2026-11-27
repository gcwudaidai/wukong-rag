<script setup lang="ts">
/**
 * 登录 / 注册页共用的左右分栏外壳：
 * 左边是品牌区（渐变 + 网格纹理），右边交给页面自己的表单。
 */
defineOptions({ name: 'AuthShell' })

withDefaults(defineProps<{ subtitle?: string }>(), {
  subtitle: '知识入库 · 智能问答 · 法务审查 · 问答评测',
})
</script>

<template>
  <div class="auth">
    <aside class="auth__brand">
      <div class="auth__brand-inner">
        <h1 class="auth__brand-title">悟空 RAG 智能知识库平台</h1>
        <p class="auth__brand-sub">{{ subtitle }}</p>
      </div>
      <p class="auth__copyright">© 2025 悟空 RAG 工作台实验室出品</p>
    </aside>

    <main class="auth__panel">
      <div class="auth__box">
        <slot />
      </div>
    </main>
  </div>
</template>

<style scoped lang="scss">
@use '../../assets/styles/variables' as *;

.auth {
  display: flex;
  height: 100vh;
  min-height: 560px;
  background: $bg-card;
  overflow: hidden;
}

// ---- 左侧品牌区 ----
.auth__brand {
  position: relative;
  flex: 0 0 58%;
  display: flex;
  flex-direction: column;
  justify-content: flex-end;
  padding: 56px 64px;
  overflow: hidden;
  color: #fff;
  background: linear-gradient(135deg, #1263ff 0%, #2f6bff 52%, #4a86ff 100%);

  // 网格纹理
  &::before {
    content: '';
    position: absolute;
    inset: 0;
    background-image: linear-gradient(rgba(255, 255, 255, 0.07) 1px, transparent 1px),
      linear-gradient(90deg, rgba(255, 255, 255, 0.07) 1px, transparent 1px);
    background-size: 64px 64px;
    opacity: 0.75;
    pointer-events: none;
  }

  // 底部柔光
  &::after {
    content: '';
    position: absolute;
    left: -160px;
    bottom: -220px;
    width: 720px;
    height: 720px;
    border-radius: 50%;
    background: radial-gradient(circle, rgba(255, 255, 255, 0.16) 0%, rgba(255, 255, 255, 0) 68%);
    pointer-events: none;
  }
}

.auth__brand-inner {
  position: relative;
  z-index: 1;
  margin-bottom: auto;
}

.auth__brand-title {
  margin: 0;
  font-size: 30px;
  font-weight: 700;
  letter-spacing: 0.02em;
}

.auth__brand-sub {
  margin: 10px 0 0;
  font-size: 13px;
  letter-spacing: 0.08em;
  color: rgba(255, 255, 255, 0.78);
}

.auth__copyright {
  position: relative;
  z-index: 1;
  margin: 0;
  font-size: 12px;
  color: rgba(255, 255, 255, 0.62);
}

// ---- 右侧表单区 ----
.auth__panel {
  flex: 1;
  display: flex;
  align-items: center;
  justify-content: center;
  padding: $space-6;
  overflow-y: auto;
  background: $bg-card;
}

.auth__box {
  width: 100%;
  max-width: 348px;
}

@media (max-width: $bp-md) {
  .auth__brand {
    display: none;
  }
}
</style>
