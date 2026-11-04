import { createApp } from 'vue'
import { createPinia } from 'pinia'
import { createRouter, createWebHistory } from 'vue-router'
import App from './App.vue'
import { authGuard } from './auth'
// 样式顺序：Element Plus 基础 → 设计令牌 → 全局基础 → Element 主题覆盖 → 外壳布局。
// 覆盖必须排在 Element Plus 之后，否则默认蓝色/圆角会盖回去。
import 'element-plus/dist/index.css'
import './styles/tokens.css'
import './styles/base.css'
import './styles/element-plus.css'
import './styles/shell.css'

const routes = [
  { path: '/login', component: () => import('./pages/Login.vue'), meta: { title: '登录' } },
  { path: '/register', component: () => import('./pages/Register.vue'), meta: { title: '注册' } },
  { path: '/', component: () => import('./pages/Workspace.vue'), meta: { title: '工作台' } },
  { path: '/resumes', component: () => import('./pages/ResumeList.vue'), meta: { title: '我的简历' } },
  { path: '/resumes/:id', component: () => import('./pages/Resumes.vue'), meta: { title: '编辑简历' } },
  { path: '/jobs', component: () => import('./pages/Jobs.vue'), meta: { title: '岗位与匹配' } },
  { path: '/compare', component: () => import('./pages/Compare.vue'), meta: { title: '岗位对比' } },
  { path: '/batch', component: () => import('./pages/Batch.vue'), meta: { title: '批量匹配' } },
  { path: '/suggestions', component: () => import('./pages/Suggestions.vue'), meta: { title: '建议审核' } },
  // 文档页已并入简历页（导出现在在简历页右侧面板）；保留旧链接重定向，避免书签/历史 404。
  { path: '/documents', redirect: '/resumes' },
  { path: '/applications', component: () => import('./pages/Applications.vue'), meta: { title: '投递跟踪' } },
  { path: '/library', component: () => import('./pages/Library.vue'), meta: { title: '资料库' } },
  { path: '/notifications', component: () => import('./pages/Notifications.vue'), meta: { title: '通知' } },
  { path: '/recycle', component: () => import('./pages/Recycle.vue'), meta: { title: '回收站' } },
  { path: '/settings', component: () => import('./pages/Settings.vue'), meta: { title: '设置' } },
  { path: '/admin', component: () => import('./pages/Admin.vue'), meta: { title: '管理员' } },
]

const router = createRouter({ history: createWebHistory(), routes })

/**
 * 认证守卫：每次导航只确认一次会话（authGuard 内部调用 loadMe，合并并发请求）。
 * 具体判定规则见 auth.ts 的 authGuard。
 */
router.beforeEach((to) => authGuard(to))

createApp(App).use(createPinia()).use(router).mount('#app')
