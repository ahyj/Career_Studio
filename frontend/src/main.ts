import { createApp } from 'vue'
import { createPinia } from 'pinia'
import { createRouter, createWebHistory } from 'vue-router'
import App from './App.vue'
import { authGuard } from './auth'
import 'element-plus/dist/index.css'

const routes = [
  { path: '/login', component: () => import('./pages/Login.vue') },
  { path: '/register', component: () => import('./pages/Register.vue') },
  { path: '/', component: () => import('./pages/Workspace.vue') },
  { path: '/resumes', component: () => import('./pages/Resumes.vue') },
  { path: '/jobs', component: () => import('./pages/Jobs.vue') },
  { path: '/compare', component: () => import('./pages/Compare.vue') },
  { path: '/batch', component: () => import('./pages/Batch.vue') },
  { path: '/suggestions', component: () => import('./pages/Suggestions.vue') },
  { path: '/documents', component: () => import('./pages/Documents.vue') },
  { path: '/applications', component: () => import('./pages/Applications.vue') },
  { path: '/library', component: () => import('./pages/Library.vue') },
  { path: '/notifications', component: () => import('./pages/Notifications.vue') },
  { path: '/recycle', component: () => import('./pages/Recycle.vue') },
  { path: '/settings', component: () => import('./pages/Settings.vue') },
  { path: '/admin', component: () => import('./pages/Admin.vue') },
]

const router = createRouter({ history: createWebHistory(), routes })

/**
 * 认证守卫：每次导航只确认一次会话（authGuard 内部调用 loadMe，合并并发请求）。
 * 具体判定规则见 auth.ts 的 authGuard。
 */
router.beforeEach((to) => authGuard(to))

createApp(App).use(createPinia()).use(router).mount('#app')
