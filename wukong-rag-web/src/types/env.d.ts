/// <reference types="vite/client" />

/** .env / .env.local 中可用的自定义环境变量 */
interface ImportMetaEnv {
  /** 覆盖请求头 token（优先级最高，适合联调时临时指定） */
  readonly VITE_API_TOKEN?: string
  /** 是否启用本地 mock 数据（默认 true，设为 'false' 走真实后端） */
  readonly VITE_USE_MOCK?: string
  /** 只控制登录/注册：'false' 走真实后端，'true' 强制 mock；未设置时跟随 VITE_USE_MOCK */
  readonly VITE_USE_MOCK_AUTH?: string
}

interface ImportMeta {
  readonly env: ImportMetaEnv
}
