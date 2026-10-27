import { afterEach, describe, expect, it, vi } from 'vitest'
import { authGuard, errorText } from './auth'

const user = { id: 'u1', username: 'lin.xia', role: 'user', must_change_password: false }

/** 用假的 /api/auth/me 响应驱动守卫；user 为 null 表示 401。 */
function mockMe(current: typeof user | null) {
  vi.stubGlobal(
    'fetch',
    vi.fn(async () => ({ ok: current !== null, json: async () => current })),
  )
}

afterEach(() => {
  vi.unstubAllGlobals()
})

describe('authGuard', () => {
  it('未登录访问业务页时跳到登录页，并带上原地址', async () => {
    mockMe(null)
    expect(await authGuard({ path: '/resumes', fullPath: '/resumes?tab=1' })).toEqual({
      path: '/login',
      query: { redirect: '/resumes?tab=1' },
    })
  })

  it('未登录访问根路径时跳登录页，但不带多余的 redirect', async () => {
    mockMe(null)
    expect(await authGuard({ path: '/', fullPath: '/' })).toEqual({ path: '/login', query: undefined })
  })

  it('未登录访问登录页放行，不会形成重定向循环', async () => {
    mockMe(null)
    expect(await authGuard({ path: '/login', fullPath: '/login' })).toBe(true)
  })

  it('已登录访问登录页时回工作台', async () => {
    mockMe(user)
    expect(await authGuard({ path: '/login', fullPath: '/login' })).toEqual({ path: '/' })
  })

  it('已登录访问业务页放行', async () => {
    mockMe(user)
    expect(await authGuard({ path: '/settings', fullPath: '/settings' })).toBe(true)
  })
})

describe('errorText', () => {
  it('已知业务码翻译成中文，而不是把 code 直接展示给用户', () => {
    expect(errorText(401, 'auth_invalid_credentials')).toBe('用户名或密码不正确')
    expect(errorText(429, 'auth_rate_limited')).toBe('尝试过于频繁，请 1 分钟后再试')
    expect(errorText(400, 'username_taken')).toBe('这个用户名已被占用')
  })

  it('没有业务码时按状态码兜底', () => {
    expect(errorText(401)).toBe('用户名或密码不正确')
    expect(errorText(429)).toBe('尝试过于频繁，请 1 分钟后再试')
  })

  it('422 校验失败与未知状态给出可操作提示', () => {
    expect(errorText(422)).toContain('输入格式')
    expect(errorText(500)).toBe('操作失败，请稍后重试')
  })
})
