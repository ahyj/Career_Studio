/**
 * 认证状态与 /api/auth/* 调用。
 *
 * 为什么集中在一个模块：路由守卫、侧栏账号区、登录/注册/设置页都要知道“当前是谁”。
 * 各自 fetch 会产生重复请求，且退出后状态不同步；这里保存唯一的 currentUser 并对并发请求去重。
 *
 * 契约注意：后端失败响应是 {detail:{code,message}}，且 message 与 code 相同（如
 * "auth_invalid_credentials"），不能直接展示给用户，必须由 errorText 映射成中文。
 */
import { ref } from 'vue'
import type { RouteLocationRaw } from 'vue-router'

export type AuthUser = { id: string; username: string; role: string; must_change_password: boolean }

/** 当前登录用户；null 表示未登录。守卫每次导航刷新它，页面只读，不各自请求。 */
export const currentUser = ref<AuthUser | null>(null)

const ERROR_TEXT: Record<string, string> = {
  auth_invalid_credentials: '用户名或密码不正确',
  auth_rate_limited: '尝试过于频繁，请 1 分钟后再试',
  auth_required: '登录已过期，请重新登录',
  username_taken: '这个用户名已被占用',
  invalid_username: '用户名只能用 3–50 位字母、数字、下划线、点或短横线',
}

/** 取业务错误码；detail 可能是对象，也可能是 422 的数组，解析失败返回空串。 */
async function errorCode(response: Response): Promise<string> {
  try {
    const body = await response.json()
    return typeof body?.detail?.code === 'string' ? body.detail.code : ''
  } catch {
    return ''
  }
}

/** 把 HTTP 状态 + 业务码翻译成用户能照着处理的中文提示。 */
export function errorText(status: number, code = ''): string {
  if (ERROR_TEXT[code]) return ERROR_TEXT[code]
  if (status === 401) return '用户名或密码不正确'
  if (status === 429) return '尝试过于频繁，请 1 分钟后再试'
  if (status === 422) return '输入格式不符合要求，请检查用户名和密码'
  return '操作失败，请稍后重试'
}

async function post<T>(path: string, body?: unknown): Promise<T> {
  const response = await fetch(path, {
    method: 'POST',
    headers: body === undefined ? undefined : { 'content-type': 'application/json' },
    body: body === undefined ? undefined : JSON.stringify(body),
  })
  if (!response.ok) throw new Error(errorText(response.status, await errorCode(response)))
  return response.json() as Promise<T>
}

let pendingMe: Promise<AuthUser | null> | null = null

/**
 * 读取 /api/auth/me 并同步 currentUser。
 * 守卫与组件可能在同一帧调用，pendingMe 把并发请求合并成一个；每次导航各取一次最新会话，
 * 避免长期缓存导致“Cookie 已失效但界面仍显示已登录”。
 * 网络异常按未登录处理，让用户回到登录页而不是停在空白页。
 */
export function loadMe(): Promise<AuthUser | null> {
  if (pendingMe) return pendingMe
  pendingMe = fetch('/api/auth/me')
    .then(async (response) => (response.ok ? ((await response.json()) as AuthUser) : null))
    .catch(() => null)
    .then((user) => {
      currentUser.value = user
      pendingMe = null
      return user
    })
  return pendingMe
}

/** 无需登录即可访问的页面；其余页面都要先确认会话。 */
export const PUBLIC_PATHS = new Set(['/login', '/register'])

/**
 * 路由守卫判定：返回 true 放行，或返回重定向目标。
 * - 未登录访问业务页 → 跳登录页，并带 redirect 供登录后回跳；
 * - 已登录访问登录/注册页 → 回工作台，避免重复登录。
 * 单独抽出来是为了能脱离 vue-router 实例测试分支。
 */
export async function authGuard(to: { path: string; fullPath: string }): Promise<true | RouteLocationRaw> {
  const user = await loadMe()
  if (!user) {
    if (PUBLIC_PATHS.has(to.path)) return true
    return { path: '/login', query: to.fullPath === '/' ? undefined : { redirect: to.fullPath } }
  }
  return PUBLIC_PATHS.has(to.path) ? { path: '/' } : true
}

/** 登录成功后立刻写入 currentUser，避免跳转瞬间侧栏还是空的。 */
export async function login(username: string, password: string): Promise<AuthUser> {
  const user = await post<AuthUser>('/api/auth/login', { username, password })
  currentUser.value = user
  return user
}

/** 注册只建账号、不建会话，因此不写 currentUser；调用方提示后引导去登录。 */
export async function register(username: string, password: string): Promise<AuthUser> {
  return post<AuthUser>('/api/auth/register', { username, password })
}

/**
 * 退出登录。接口失败也清本地状态，否则侧栏会停在已登录样式。
 * shortcut: 后端不可达时 Cookie 可能没清掉，下一次守卫会重新判定为已登录并弹回首页；
 * 本地单机场景可接受，多端部署时改为退出失败即提示重试。
 */
export async function logout(): Promise<void> {
  try {
    await post<{ status: string }>('/api/auth/logout')
  } catch {
    /* 会话可能已失效，忽略 */
  }
  currentUser.value = null
}

/** 改密后后端撤销全部会话并清 Cookie，前端必须回登录页重新认证。 */
export async function changePassword(oldPassword: string, newPassword: string): Promise<void> {
  await post<{ status: string }>('/api/auth/change-password', {
    old_password: oldPassword,
    new_password: newPassword,
  })
  currentUser.value = null
}
