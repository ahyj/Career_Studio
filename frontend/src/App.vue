<script setup lang="ts">
import { computed, ref, watch } from 'vue'
import { useRoute, useRouter } from 'vue-router'
import { ElConfigProvider, ElDrawer } from 'element-plus'
import zhCn from 'element-plus/es/locale/lang/zh-cn'
import { currentUser, logout } from './auth'
import { refreshUnread, unreadCount } from './notifications'

/**
 * 根外壳：固定侧栏 + 顶部路径栏 + 主内容（设计规范 §4「证据工作室」）。
 *
 * 为什么保留现有路由与入口：规范只改视觉与页面组织，不删登录/注册/回收站/管理员等
 * 在 Demo 中未展示的功能；导航项与路由一一对应，移动端收进抽屉。
 * 当前用户由路由守卫 loadMe 写入 auth.ts，这里只读，不重复请求 /api/auth/me。
 */
const route = useRoute()
const router = useRouter()
const isAuthPage = computed(() => route.path === '/login' || route.path === '/register')
const roleText = computed(() => (currentUser.value?.role === 'admin' ? '管理员' : '成员'))

// 首次导航要等 /api/auth/me 返回，期间 route.path 还是初始的 "/"。
// 不等 ready 就渲染，深链打开 /login 会先闪一下侧栏再消失。
const ready = ref(false)
router.isReady().then(() => {
  ready.value = true
})

// 移动端导航抽屉：桌面侧栏在 <680px 隐藏，用同一份导航数据渲染。
const navOpen = ref(false)
watch(() => route.path, () => { navOpen.value = false })

// 桌面侧栏折叠：只显示图标，宽度由 shell.css 的 --sidebar-width-collapsed 控制；
// 选择存 localStorage，刷新后保持。移动端不渲染侧栏，折叠状态不影响抽屉。
const sidebarCollapsed = ref(localStorage.getItem('cs-sidebar-collapsed') === '1')
watch(sidebarCollapsed, (collapsed) => {
  localStorage.setItem('cs-sidebar-collapsed', collapsed ? '1' : '0')
})

type NavItem = { to: string; label: string; exact?: boolean; icon: string }
const mainNav: NavItem[] = [
  { to: '/', label: '工作台', exact: true, icon: 'M4 11 12 4l8 7v8a1 1 0 0 1-1 1h-5v-6H10v6H5a1 1 0 0 1-1-1v-8Z' },
  { to: '/resumes', label: '我的简历', icon: 'M7 3h7l4 4v14H7zM14 3v4h4M10 12h6M10 16h6' },
  { to: '/jobs', label: '岗位与匹配', icon: 'M4 8h16v11H4zM9 8V5h6v3M4 12h16' },
  { to: '/compare', label: '岗位对比', icon: 'M8 7v10M4 11l4-4 4 4M16 17V7M12 13l4 4 4-4' },
  { to: '/batch', label: '批量匹配', icon: 'M4 4h7v7H4zM13 4h7v7h-7zM4 13h7v7H4zM13 13h7v7h-7z' },
  { to: '/suggestions', label: '建议审核', icon: 'M9 6h11M9 12h11M9 18h11M4 6l1.5 1.5L8 5M4 12l1.5 1.5L8 11M4 18l1.5 1.5L8 17' },
  { to: '/applications', label: '投递跟踪', icon: 'M4 12h15M13 6l6 6-6 6' },
  { to: '/library', label: '资料库', icon: 'M3 7h7l2 2h9v10H3z' },
]
const utilityNav = computed<NavItem[]>(() => [
  { to: '/notifications', label: '通知', icon: 'M6 9a6 6 0 0 1 12 0v5l2 3H4l2-3V9ZM10 20a2 2 0 0 0 4 0' },
  { to: '/recycle', label: '回收站', icon: 'M5 7h14M9 7V4h6v3M7 7l1 13h8l1-13M10 11v6M14 11v6' },
  { to: '/settings', label: '设置', icon: 'M12 8a4 4 0 1 0 0 8 4 4 0 0 0 0-8ZM12 2v3M12 19v3M4.2 4.2l2.1 2.1M17.7 17.7l2.1 2.1M2 12h3M19 12h3M4.2 19.8l2.1-2.1M17.7 6.3l2.1-2.1' },
  ...(currentUser.value?.role === 'admin' ? [{ to: '/admin', label: '管理员', icon: 'M12 3l8 3v6c0 5-3.5 8-8 9-4.5-1-8-4-8-9V6z' }] : []),
])

/** "/" 是所有路由的祖先，必须精确匹配，否则工作台永远高亮。 */
function isActive(item: NavItem) {
  return item.exact ? route.path === item.to : route.path.startsWith(item.to)
}

// 侧栏未读角标：登录后拉取一次，之后每次导航刷新；失败时 refreshUnread 会清空角标，
// 不影响页面本身。未登录不请求，避免登录页/退出瞬间打 401。
watch(
  currentUser,
  (user) => {
    if (user) void refreshUnread()
    else unreadCount.value = null
  },
  { immediate: true },
)
watch(
  () => route.path,
  () => {
    if (currentUser.value) void refreshUnread()
  },
)

async function signOut() {
  navOpen.value = false
  await logout()
  await router.replace('/login')
}
</script>

<template>
  <el-config-provider :locale="zhCn">
  <div class="app-shell" :class="{ 'auth-only': isAuthPage, 'sidebar-collapsed': sidebarCollapsed }">
    <a v-if="ready && !isAuthPage" class="skip-link" href="#main">跳到主要内容</a>

    <aside v-if="ready && !isAuthPage" class="sidebar" aria-label="主导航">
      <div class="sidebar-head">
        <RouterLink to="/" class="brand" aria-label="Career Studio 首页">
          <svg viewBox="0 0 27 30" aria-hidden="true">
            <rect x="1" y="5" width="25" height="24" rx="3" />
            <path d="M7 12h13M7 18h9M7 24h5" />
          </svg>
          <span>Career Studio</span>
        </RouterLink>
        <button type="button" class="sidebar-toggle" :aria-label="sidebarCollapsed ? '展开侧栏' : '收起侧栏'" :aria-expanded="!sidebarCollapsed" @click="sidebarCollapsed = !sidebarCollapsed">
          <svg viewBox="0 0 24 24" aria-hidden="true"><path :d="sidebarCollapsed ? 'M9 6l6 6-6 6' : 'M15 6l-6 6 6 6'" /></svg>
        </button>
      </div>

      <div class="workspace-card">
        <span class="avatar" aria-hidden="true">{{ (currentUser?.username || 'C').slice(0, 1).toUpperCase() }}</span>
        <span>
          <strong>个人工作空间</strong>
          <small>{{ currentUser?.username || '本地账户' }}</small>
        </span>
      </div>

      <p class="nav-label">工作空间</p>
      <nav class="nav">
          <RouterLink
            v-for="item in mainNav"
            :key="item.to"
            :to="item.to"
            class="nav-link"
            :class="{ active: isActive(item) }"
            :aria-current="isActive(item) ? 'page' : undefined"
          >
            <svg class="nav-icon" viewBox="0 0 24 24" aria-hidden="true"><path :d="item.icon" /></svg>
            <span class="nav-text">{{ item.label }}</span>
          </RouterLink>
        </nav>

        <div class="side-bottom">
          <p class="nav-label">工具</p>
          <nav class="nav" aria-label="辅助导航">
            <RouterLink
              v-for="item in utilityNav"
              :key="item.to"
              :to="item.to"
              class="nav-link"
              :class="{ active: isActive(item) }"
              :aria-current="isActive(item) ? 'page' : undefined"
            >
              <svg class="nav-icon" viewBox="0 0 24 24" aria-hidden="true"><path :d="item.icon" /></svg>
              <span class="nav-text">{{ item.label }}</span>
              <span v-if="item.to === '/notifications' && unreadCount" class="nav-count">{{ unreadCount > 99 ? '99+' : unreadCount }}</span>
            </RouterLink>
        </nav>
        <RouterLink to="/settings#privacy" class="privacy-link">隐私说明</RouterLink>

        <div v-if="currentUser" class="account">
          <span class="avatar small" aria-hidden="true">{{ currentUser.username.slice(0, 1).toUpperCase() }}</span>
          <span class="account-text">
            <strong>{{ currentUser.username }}</strong>
            <small>{{ roleText }}</small>
          </span>
          <button type="button" class="link sign-out" @click="signOut">退出登录</button>
        </div>
      </div>
    </aside>

    <header v-if="ready && !isAuthPage" class="mobilebar">
      <RouterLink to="/" class="brand" aria-label="Career Studio 首页">
        <svg viewBox="0 0 27 30" aria-hidden="true">
          <rect x="1" y="5" width="25" height="24" rx="3" />
          <path d="M7 12h13M7 18h9M7 24h5" />
        </svg>
        <span>Career Studio</span>
      </RouterLink>
      <button
        type="button"
        class="iconbtn menu-btn"
        aria-label="打开导航菜单"
        :aria-expanded="navOpen"
        @click="navOpen = true"
      >
        <svg viewBox="0 0 24 24" aria-hidden="true"><path d="M4 7h16M4 12h16M4 17h16" /></svg>
      </button>
    </header>

    <!-- 移动端导航抽屉：与桌面侧栏同一份导航，避免两套入口漂移。 -->
    <ElDrawer v-model="navOpen" direction="ltr" size="280px" :with-header="false" class="nav-drawer" aria-label="导航菜单">
      <div class="drawer-inner">
        <p class="nav-label">工作空间</p>
        <nav class="nav">
          <RouterLink
            v-for="item in mainNav"
            :key="item.to"
            :to="item.to"
            class="nav-link"
            :class="{ active: isActive(item) }"
            :aria-current="isActive(item) ? 'page' : undefined"
          >
            <svg class="nav-icon" viewBox="0 0 24 24" aria-hidden="true"><path :d="item.icon" /></svg>
            <span class="nav-text">{{ item.label }}</span>
          </RouterLink>
        </nav>
        <p class="nav-label">工具</p>
        <nav class="nav">
          <RouterLink
            v-for="item in utilityNav"
            :key="item.to"
            :to="item.to"
            class="nav-link"
            :class="{ active: isActive(item) }"
            :aria-current="isActive(item) ? 'page' : undefined"
          >
            <svg class="nav-icon" viewBox="0 0 24 24" aria-hidden="true"><path :d="item.icon" /></svg>
            <span class="nav-text">{{ item.label }}</span>
            <span v-if="item.to === '/notifications' && unreadCount" class="nav-count">{{ unreadCount > 99 ? '99+' : unreadCount }}</span>
          </RouterLink>
          <RouterLink to="/settings#privacy" class="nav-link">隐私说明</RouterLink>
        </nav>
        <div v-if="currentUser" class="account">
          <span class="avatar small" aria-hidden="true">{{ currentUser.username.slice(0, 1).toUpperCase() }}</span>
          <span class="account-text">
            <strong>{{ currentUser.username }}</strong>
            <small>{{ roleText }}</small>
          </span>
          <button type="button" class="link sign-out" @click="signOut">退出登录</button>
        </div>
      </div>
    </ElDrawer>

    <div v-if="ready && !isAuthPage" class="workspace-main">
      <main id="main" class="page-main"><RouterView /></main>
    </div>

    <main v-else id="main" class="auth-main"><RouterView /></main>
  </div>
  </el-config-provider>
</template>
