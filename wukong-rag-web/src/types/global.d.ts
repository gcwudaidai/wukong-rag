import type { AxiosInstance } from 'axios'

declare module 'vue' {
  interface ComponentCustomProperties {
    /** 全局 axios 实例（见 src/api/http.ts） */
    $http: AxiosInstance
  }
}

export {}
