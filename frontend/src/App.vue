<script setup lang="ts">
import { computed, ref, watch } from 'vue'
import { useRoute, useRouter } from 'vue-router'
import { currentUser, logout } from './auth'
import { refreshUnread, unreadCount } from './notifications'

/**
 * 根布局：认证页不显示侧栏；登录后侧栏底部展示当前账号与退出入口。
 * 当前用户由路由守卫通过 loadMe 写入 auth.ts，这里只读，不再单独请求 /api/auth/me。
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
  await logout()
  await router.replace('/login')
}
</script>

<template>
  <div class="shell" :class="{ 'auth-only': isAuthPage }">
    <aside v-if="ready && !isAuthPage">
      <h1>Career Studio</h1>
      <nav>
        <RouterLink to="/">工作台</RouterLink>
        <RouterLink to="/resumes">简历</RouterLink>
        <RouterLink to="/jobs">岗位与匹配</RouterLink>
        <RouterLink to="/compare">岗位对比</RouterLink>
        <RouterLink to="/batch">批量匹配</RouterLink>
        <RouterLink to="/suggestions">建议审核</RouterLink>
        <RouterLink to="/documents">文档</RouterLink>
        <RouterLink to="/applications">投递</RouterLink>
        <RouterLink to="/library">资料库</RouterLink>
        <RouterLink to="/notifications">
          通知
          <span v-if="unreadCount" class="nav-badge">{{ unreadCount > 99 ? '99+' : unreadCount }}</span>
        </RouterLink>
        <RouterLink to="/recycle">回收站</RouterLink>
        <RouterLink to="/settings">设置</RouterLink>
        <RouterLink v-if="currentUser?.role === 'admin'" to="/admin">管理员</RouterLink>
      </nav>
      <div v-if="currentUser" class="account">
        <p class="account-name">{{ currentUser.username }}</p>
        <p class="account-role">{{ roleText }}</p>
        <button type="button" class="sign-out" @click="signOut">退出登录</button>
      </div>
    </aside>
    <main><RouterView /></main>
  </div>
</template>

<style>
:root{font-family:system-ui,"Microsoft YaHei",sans-serif;color:#26332d;background:#f4f7f3}
*{box-sizing:border-box}body{margin:0}
/* 为什么拆滚动容器：桌面端要求侧边栏固定、只有主内容随页面滚动。
   若沿用 min-height:100vh，body 是唯一滚动容器，aside 会跟着页面一起滚出视口。
   所以 .shell 锁定视口高度并隐藏溢出，aside 与 main 各自 overflow-y:auto 独立滚动。 */
.shell{display:flex;height:100vh;height:100dvh;overflow:hidden}
/* 纵向 flex 让账号区能用 margin-top:auto 贴住侧栏底部，不随导航项高度漂移。 */
aside{flex:0 0 220px;width:220px;height:100%;overflow-y:auto;border-right:1px solid #d8e0da;padding:28px 24px;background:#eef3ee;display:flex;flex-direction:column}aside h1{font-size:20px;margin:0;color:#28664f}nav{display:grid;gap:8px;margin-top:32px}nav a,nav>span{display:flex;align-items:center;justify-content:space-between;gap:8px;padding:10px 12px;color:#52645a;text-decoration:none;border-radius:6px}nav a.router-link-active{color:#fff;background:#28664f}
.nav-badge{min-width:18px;padding:1px 6px;border-radius:999px;background:#28664f;color:#fff;font-size:11px;line-height:16px;text-align:center}
nav a.router-link-active .nav-badge{background:#fff;color:#28664f}
.account{margin-top:auto;padding-top:18px;border-top:1px solid #d8e0da}
.account-name{margin:0;font-size:13px;font-weight:600;color:#22302a;overflow-wrap:anywhere}
.account-role{margin:2px 0 10px;font-size:12px;color:#7a8a80}
.sign-out{width:100%;padding:8px 10px;border:1px solid #cfdad2;border-radius:6px;background:#fff;color:#3f574b;font:inherit;font-size:12.5px;cursor:pointer}
.sign-out:hover{border-color:#9fbfae;color:#28664f}
.sign-out:focus-visible{outline:3px solid #9fbfae;outline-offset:2px}
main{flex:1;min-width:0;height:100%;overflow-y:auto;padding:32px}
/* 认证页自带整屏版式，去掉主内容区留白，让左右分栏能贴满视口。 */
.shell.auth-only main{padding:0}
@media(max-width:720px){
  /* 窄屏退回块布局：取消固定高度与内部滚动，侧栏留在文档流顶部，不会遮挡内容 */
  .shell{display:block;height:auto;min-height:100vh;overflow:visible}
  aside{flex:none;width:auto;height:auto;overflow:visible;border-right:0;border-bottom:1px solid #d8e0da;padding:16px 20px}
  aside h1{display:inline-block}
  nav{display:flex;gap:4px;margin-top:12px;overflow:auto;white-space:nowrap}
  .account{margin-top:14px;padding-top:12px}
  main{height:auto;overflow:visible;padding:20px}
}
</style>
