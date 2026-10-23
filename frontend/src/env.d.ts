/// <reference types="vite/client" />

// 让 TypeScript 将 Vue 单文件组件识别为可导入的组件模块。
declare module '*.vue' {
  import type { DefineComponent } from 'vue'
  const component: DefineComponent<Record<string, never>, Record<string, never>, unknown>
  export default component
}
