<script setup lang="ts">
import { computed, onMounted, reactive, ref } from 'vue'
import { useRouter } from 'vue-router'
import { ElAlert, ElButton, ElCollapse, ElCollapseItem, ElForm, ElFormItem, ElInput, ElMessage, ElMessageBox, ElSkeleton, ElTag } from 'element-plus'
import type { FormInstance, FormRules } from 'element-plus'
import { changePassword, currentUser, errorText } from '../auth'

/** 设置/关于：只读展示 Dify 配置是否就绪、隐私边界与版本；密钥永不下发。 */
type Channel = { configured: boolean; published: boolean; evaluated: boolean; version: string }
type AiSettings = {
  source: string
  env_only: boolean
  base_url_host: string
  workflow_mapping: Record<string, string>
  suggest: Channel
  audit: Channel
  compare: Channel
  cover: Channel
  interview: Channel
  profile: Channel
  content_audit: Channel
  note: string
}
type Meta = {
  name: string
  version: string
  user_mode: string
  ai: { provider: string; deployment: string; source?: string; env_only?: boolean; base_url_host?: string; workflow_mapping?: Record<string, string>; suggest: Channel; audit: Channel; compare?: Channel; cover?: Channel; interview?: Channel; profile?: Channel; content_audit?: Channel }
  privacy: Record<string, string>
  stack: string[]
}

const state = ref<'loading' | 'error' | 'success'>('loading')
const error = ref('')
const meta = ref<Meta>()
const aiSettings = ref<AiSettings>()
const testingWorkflow = ref('')
const testState = reactive<Record<string, { status: 'ok' | 'error'; message: string }>>({})

/** 修改密码折叠表单；成功后后端会撤销全部会话，因此这里直接回登录页。 */
const router = useRouter()
const passwordFormRef = ref<FormInstance>()
const passwordForm = reactive({ old_password: '', new_password: '', confirm: '' })
const changingPassword = ref(false)
const passwordError = ref('')
const passwordRules: FormRules<typeof passwordForm> = {
  old_password: [{ required: true, message: '请输入当前密码', trigger: 'blur' }],
  new_password: [
    { required: true, message: '请输入新密码', trigger: 'blur' },
    { min: 8, max: 128, message: '密码至少 8 位', trigger: 'blur' },
  ],
  confirm: [
    { required: true, message: '请再次输入新密码', trigger: 'blur' },
    {
      validator: (_rule, value, callback) => {
        if (value === passwordForm.new_password) callback()
        else callback(new Error('两次输入的密码不一致'))
      },
      trigger: 'blur',
    },
  ],
}

async function submitPassword() {
  if (!passwordFormRef.value || changingPassword.value) return
  const valid = await passwordFormRef.value.validate().catch(() => false)
  if (!valid) return
  changingPassword.value = true
  passwordError.value = ''
  try {
    await changePassword(passwordForm.old_password, passwordForm.new_password)
    ElMessage.success('密码已修改，请重新登录')
    await router.replace('/login')
  } catch (cause) {
    passwordError.value = cause instanceof Error ? cause.message : '修改密码失败'
  } finally {
    changingPassword.value = false
  }
}

/**
 * 数据与账号：导出和注销都会影响账号本身，单独一组状态，
 * 避免和上面的改密表单互相覆盖错误提示。
 */
const exporting = ref(false)
const exportError = ref('')
const deleteForm = reactive({ password: '', confirm: '' })
const deleting = ref(false)
const deleteError = ref('')
const canDelete = computed(() => deleteForm.password.length > 0 && deleteForm.confirm === '注销账号' && !deleting.value)

/** 解析后端错误体；message 与 code 相同（后端常见）时按错误码翻译成中文。 */
async function errorBody(response: Response, fallback: string) {
  try {
    const body = await response.json()
    const code = typeof body?.detail?.code === 'string' ? body.detail.code : ''
    const text = typeof body?.detail?.message === 'string' ? body.detail.message : ''
    if (text && text !== code) return text
    return code ? errorText(response.status, code) : fallback
  } catch {
    return fallback
  }
}

/**
 * 导出：用 fetch 拿 Blob，才能把 401/500 变成可读错误；
 * 直接 window.location 跳转会把错误响应也当成下载文件。
 */
async function exportData() {
  if (exporting.value) return
  exporting.value = true
  exportError.value = ''
  try {
    const response = await fetch('/api/account/export')
    if (!response.ok) throw new Error(await errorBody(response, '导出失败，请稍后重试'))
    const blob = await response.blob()
    const disposition = response.headers.get('content-disposition') || ''
    const matched = /filename\*?=(?:UTF-8'')?["']?([^"';]+)/i.exec(disposition)
    const filename = matched ? decodeURIComponent(matched[1]) : 'career-studio-export.zip'
    const url = URL.createObjectURL(blob)
    const link = document.createElement('a')
    link.href = url
    link.download = filename
    link.click()
    // 立即 revoke 在部分浏览器会取消下载，等一拍再释放。
    window.setTimeout(() => URL.revokeObjectURL(url), 0)
  } catch (cause) {
    exportError.value = cause instanceof Error ? cause.message : '导出失败'
  } finally {
    exporting.value = false
  }
}

/** 注销：确认文字匹配前按钮保持禁用，再叠加一次 MessageBox，降低误触概率。 */
async function deleteAccount() {
  if (!canDelete.value) return
  try {
    await ElMessageBox.confirm('账号和全部数据将被永久删除，且无法恢复。', '注销账号', {
      type: 'warning',
      confirmButtonText: '注销并删除',
      cancelButtonText: '取消',
      confirmButtonClass: 'el-button--danger',
    })
  } catch {
    return
  }
  deleting.value = true
  deleteError.value = ''
  try {
    const response = await fetch('/api/account', {
      method: 'DELETE',
      headers: { 'content-type': 'application/json' },
      body: JSON.stringify({ password: deleteForm.password, confirm: deleteForm.confirm }),
    })
    if (!response.ok) throw new Error(await errorBody(response, '注销失败，请稍后重试'))
    currentUser.value = null
    ElMessage.success('账号已注销')
    await router.replace('/login')
  } catch (cause) {
    deleteError.value = cause instanceof Error ? cause.message : '注销失败'
  } finally {
    deleting.value = false
  }
}

async function load() {
  state.value = 'loading'
  error.value = ''
  try {
    const response = await fetch('/api/meta')
    if (!response.ok) throw new Error('设置加载失败，请检查网络后重试')
    meta.value = await response.json()
    // 只读 AI 设置单独取：compare 状态只在 /settings/ai；失败不阻断整页。
    try {
      const aiResponse = await fetch('/api/settings/ai')
      if (aiResponse.ok) aiSettings.value = await aiResponse.json()
    } catch {
      // 设置是辅助信息，失败保留 /meta 的 suggest/audit 展示。
    }
    state.value = 'success'
  } catch (cause) {
    state.value = 'error'
    error.value = cause instanceof Error ? cause.message : '设置加载失败'
  }
}

const channels = computed(() => {
  const ai = aiSettings.value
  if (ai) {
    return [
      { key: 'suggest', name: '建议 workflow', data: ai.suggest },
      { key: 'audit', name: '审计 workflow', data: ai.audit },
      { key: 'compare', name: '对比摘要 workflow', data: ai.compare },
      { key: 'cover', name: '求职信 workflow', data: ai.cover },
      { key: 'interview', name: '面试准备 workflow', data: ai.interview },
      { key: 'profile', name: '资料补全 workflow', data: ai.profile },
      { key: 'content_audit', name: '内容审计 workflow', data: ai.content_audit },
    ]
  }
  return [
    { key: 'suggest', name: '建议 workflow', data: meta.value?.ai.suggest },
    { key: 'audit', name: '审计 workflow', data: meta.value?.ai.audit },
    { key: 'compare', name: '对比摘要 workflow', data: meta.value?.ai.compare },
    { key: 'cover', name: '求职信 workflow', data: meta.value?.ai.cover },
    { key: 'interview', name: '面试准备 workflow', data: meta.value?.ai.interview },
    { key: 'profile', name: '资料补全 workflow', data: meta.value?.ai.profile },
    { key: 'content_audit', name: '内容审计 workflow', data: meta.value?.ai.content_audit },
  ].filter((item): item is { key: string; name: string; data: Channel } => Boolean(item.data))
})

/** 连接测试只请求 Dify /parameters，不发送简历/JD；失败在卡片内显示，不弹全局错误。 */
async function testWorkflow(key: string) {
  if (testingWorkflow.value) return
  testingWorkflow.value = key
  testState[key] = { status: 'error', message: '' }
  try {
    const response = await fetch('/api/settings/ai/test', {
      method: 'POST',
      headers: { 'content-type': 'application/json' },
      body: JSON.stringify({ workflow: key }),
    })
    if (!response.ok) throw new Error(await errorBody(response, '连接测试失败'))
    testState[key] = { status: 'ok', message: '连接正常' }
  } catch (cause) {
    testState[key] = { status: 'error', message: cause instanceof Error ? cause.message : '连接测试失败' }
  } finally {
    testingWorkflow.value = ''
  }
}

function readiness(channel: Channel) {
  if (!channel.configured) return { label: '未配置', type: 'info' as const }
  if (!channel.published) return { label: '已配置，未发布', type: 'warning' as const }
  if (!channel.evaluated) return { label: '已发布，未评估', type: 'warning' as const }
  return { label: '已就绪', type: 'success' as const }
}

onMounted(load)
</script>

<template>
  <section class="settings">
    <header class="page-head">
      <div>
        <p class="kicker">设置与关于</p>
        <h1>本地单用户，AI 配置只读</h1>
        <p class="lede">这里不提供密钥编辑：密钥只放后端环境变量；页面只告诉你 Dify 是否已配置、发布、评估。</p>
      </div>
      <el-tag v-if="meta" effect="plain" round>{{ meta.version }}</el-tag>
    </header>

    <el-skeleton v-if="state === 'loading'" :rows="6" animated />
    <el-alert v-else-if="state === 'error'" type="error" :closable="false" show-icon :title="error">
      <el-button text type="primary" @click="load">重新加载</el-button>
    </el-alert>

    <template v-else-if="meta">
      <section class="panel">
        <h2>AI 连接</h2>
        <p class="panel-lede">生产路径固定为 Dify + 云模型；未配置时 AI 功能失败降级，手动编辑/匹配/PDF 仍可用。</p>
        <dl class="facts">
          <div><dt>Provider</dt><dd>{{ meta.ai.provider }}</dd></div>
          <div><dt>部署</dt><dd>{{ meta.ai.deployment }}</dd></div>
          <div><dt>配置来源</dt><dd>{{ meta.ai.source === 'environment' ? '环境变量（只读）' : (meta.ai.source || '环境变量') }}</dd></div>
          <div><dt>Base URL</dt><dd>{{ meta.ai.base_url_host || '未配置' }}</dd></div>
          <div><dt>运行模式</dt><dd>{{ meta.user_mode }}</dd></div>
        </dl>
        <div class="channels">
          <article v-for="channel in channels" :key="channel.key">
            <div class="channel-head">
              <strong>{{ channel.name }}</strong>
              <el-tag :type="readiness(channel.data).type" effect="plain" size="small">{{ readiness(channel.data).label }}</el-tag>
            </div>
            <small>{{ channel.data.version || '未设置版本' }} · {{ channel.data.configured ? '密钥已配置' : '密钥未配置' }}</small>
            <div class="channel-actions">
              <el-button size="small" :loading="testingWorkflow === channel.key" :disabled="!channel.data.configured" @click="testWorkflow(channel.key)">测试连接</el-button>
              <small v-if="testState[channel.key]?.message" :class="['test-result', testState[channel.key]?.status]">{{ testState[channel.key]?.message }}</small>
            </div>
          </article>
        </div>
      </section>

      <section class="panel">
        <h2>数据边界</h2>
        <ul class="privacy">
          <li v-for="(value, key) in meta.privacy" :key="key">{{ value }}</li>
        </ul>
      </section>

      <section class="panel">
        <h2>账号与密码</h2>
        <p class="panel-lede">
          当前登录：<strong>{{ currentUser?.username }}</strong>（{{ currentUser?.role === 'admin' ? '管理员' : '成员' }}）。修改密码会撤销全部会话，需要重新登录。
        </p>
        <el-collapse>
          <el-collapse-item title="修改密码" name="password">
            <el-alert v-if="passwordError" class="pw-alert" type="error" :closable="false" show-icon :title="passwordError" />
            <el-form
              ref="passwordFormRef"
              :model="passwordForm"
              :rules="passwordRules"
              label-position="top"
              class="pw-form"
              @submit.prevent="submitPassword"
            >
              <el-form-item label="当前密码" prop="old_password">
                <el-input v-model="passwordForm.old_password" type="password" show-password autocomplete="current-password" />
              </el-form-item>
              <el-form-item label="新密码" prop="new_password">
                <el-input v-model="passwordForm.new_password" type="password" show-password autocomplete="new-password" placeholder="至少 8 位" />
              </el-form-item>
              <el-form-item label="确认新密码" prop="confirm">
                <el-input v-model="passwordForm.confirm" type="password" show-password autocomplete="new-password" />
              </el-form-item>
              <el-button type="primary" native-type="submit" :loading="changingPassword">保存新密码</el-button>
            </el-form>
          </el-collapse-item>
        </el-collapse>
      </section>

      <section class="panel">
        <h2>数据与账号</h2>
        <p class="panel-lede">导出会打包当前账号的数据；注销会删除账号和全部数据。两个操作都只影响你自己。</p>
        <div class="data-grid">
          <article class="data-card">
            <strong>导出数据</strong>
            <p>下载一个 ZIP 包，包含简历、岗位、文件索引与投递记录。</p>
            <el-button :loading="exporting" @click="exportData">导出数据</el-button>
            <p v-if="exportError" class="danger-text" role="alert">{{ exportError }}</p>
          </article>
          <article class="data-card danger-card">
            <strong>注销账号</strong>
            <p>永久删除本机上的账号和全部数据。需要密码，并输入“注销账号”确认。</p>
            <label class="danger-field">密码
              <el-input v-model="deleteForm.password" type="password" show-password autocomplete="current-password" />
            </label>
            <label class="danger-field">确认文字
              <el-input v-model="deleteForm.confirm" placeholder="注销账号" autocomplete="off" />
            </label>
            <el-button type="danger" :disabled="!canDelete" :loading="deleting" @click="deleteAccount">注销账号</el-button>
            <p v-if="deleteError" class="danger-text" role="alert">{{ deleteError }}</p>
          </article>
        </div>
      </section>

      <section class="panel">
        <h2>关于</h2>
        <p class="panel-lede">{{ meta.name }} · MVP 本地版。技术栈：{{ meta.stack.join(' / ') }}。</p>
        <p class="muted">真实 Dify 连接仍是发布前的外部阻塞项；未完成前不要宣称 AI 已上线。</p>
      </section>
    </template>
  </section>
</template>

<style scoped>
.settings { max-width: 980px; }
.page-head { display: flex; align-items: flex-start; justify-content: space-between; gap: 24px; margin-bottom: 24px; }
.kicker { margin: 0 0 6px; color: #28664f; font-size: 12px; letter-spacing: 0.14em; }
h1 { margin: 0; font-family: "Songti SC", "SimSun", Georgia, serif; font-size: clamp(24px, 3vw, 32px); line-height: 1.3; color: #1f2d26; }
.lede { margin: 10px 0 0; color: #5d6d63; max-width: 46em; line-height: 1.6; }
.panel { margin-bottom: 18px; padding: 20px; border: 1px solid #dbe3dc; border-radius: 10px; background: #fbfdfb; }
h2 { margin: 0 0 8px; font-size: 16px; color: #22302a; }
.panel-lede { margin: 0 0 12px; color: #52645a; line-height: 1.6; }
.facts { display: grid; grid-template-columns: repeat(3, minmax(0, 1fr)); gap: 12px; margin: 0 0 14px; }
.facts div { padding: 10px 12px; border: 1px solid #e4eae5; border-radius: 8px; background: #fff; }
dt { color: #7a8a80; font-size: 12px; }
dd { margin: 3px 0 0; color: #22302a; font-weight: 600; }
.channels { display: grid; grid-template-columns: repeat(2, minmax(0, 1fr)); gap: 12px; }
.channels article { padding: 12px; border: 1px solid #e4eae5; border-radius: 8px; background: #fff; }
.channel-head { display: flex; align-items: center; justify-content: space-between; gap: 10px; margin-bottom: 4px; }
.channels small { color: #7a8a80; font-size: 12px; }
.channel-actions { display: flex; align-items: center; gap: 8px; margin-top: 8px; flex-wrap: wrap; }
.test-result.ok { color: #28664f; }
.test-result.error { color: #8e302d; }
.privacy { margin: 0; padding-left: 18px; display: grid; gap: 7px; color: #52645a; line-height: 1.55; }
.muted { margin: 0; color: #7a8a80; font-size: 13px; }
.pw-alert { margin-bottom: 14px; }
.pw-form { max-width: 420px; }
.data-grid { display: grid; grid-template-columns: repeat(2, minmax(0, 1fr)); gap: 12px; }
.data-card { display: grid; gap: 10px; align-content: start; padding: 14px; border: 1px solid #e4eae5; border-radius: 8px; background: #fff; }
.data-card strong { color: #22302a; }
.data-card p { margin: 0; color: #7a8a80; font-size: 12.5px; line-height: 1.55; }
.danger-card { border-color: #eccfcc; background: #fffafa; }
.danger-field { display: grid; gap: 6px; color: #52645a; font-size: 12.5px; }
.danger-text { margin: 0; color: #8e302d; font-size: 12.5px; line-height: 1.5; }
@media (max-width: 760px) { .facts, .channels, .data-grid { grid-template-columns: 1fr; } .page-head { flex-direction: column; } }
</style>
