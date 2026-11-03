<script setup lang="ts">
import { computed, onMounted, reactive, ref } from 'vue'
import { useRouter } from 'vue-router'
import { ElAlert, ElButton, ElCollapse, ElCollapseItem, ElForm, ElFormItem, ElInput, ElMessage, ElMessageBox, ElSkeleton } from 'element-plus'
import type { FormInstance, FormRules } from 'element-plus'
import { changePassword, currentUser, errorText } from '../auth'

/**
 * 设置/关于：三分区（个人工作空间 / AI 与隐私 / 数据与备份），只读展示配置就绪度。
 *
 * 边界：密钥永不下发，页面不提供写 Key；发送前确认不可关闭，这些是产品规则而非界面装饰。
 * 布局遵循设计规范 §5.9：桌面左侧说明 + 右侧设置面板，≤900px 上下排列。
 * 隐私区容器固定 id="privacy"，因为侧栏「隐私说明」链接到 /settings#privacy。
 */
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

/** 连接测试只请求 Dify /parameters，不发送简历/JD；失败在行内显示，不弹全局错误。 */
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

/** 就绪度用标签表达，颜色只是辅助：成功绿底、提醒棕底、其余中性底。 */
function readinessClass(channel: Channel) {
  const type = readiness(channel).type
  return type === 'success' ? 'ok' : type === 'warning' ? 'warn' : ''
}

onMounted(load)
</script>

<template>
  <section class="settings">
    <header class="page-head">
      <div>
        <h1>设置</h1>
        <p class="lede">工作空间、AI 数据边界与备份都在这里。密钥只放后端环境变量，页面只告诉你配置是否就绪。</p>
      </div>
      <span v-if="meta" class="pill">{{ meta.version }}</span>
    </header>

    <el-skeleton v-if="state === 'loading'" :rows="6" animated />
    <el-alert v-else-if="state === 'error'" type="error" :closable="false" show-icon :title="error">
      <el-button text type="primary" @click="load">重新加载</el-button>
    </el-alert>

    <template v-else-if="meta">
      <section class="settingsrow" aria-labelledby="workspace-title">
        <div class="settings-note">
          <h2 id="workspace-title">个人工作空间</h2>
          <p>当前账号只用来区分本机上的数据归属。修改密码会撤销全部会话。</p>
        </div>
        <div class="panel panel-pad">
          <dl class="facts">
            <div><dt>当前账号</dt><dd>{{ currentUser?.username || '未登录' }}</dd></div>
            <div><dt>角色</dt><dd>{{ currentUser?.role === 'admin' ? '管理员' : '成员' }}</dd></div>
            <div><dt>运行模式</dt><dd>{{ meta.user_mode }}</dd></div>
          </dl>
          <el-collapse class="pwd">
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
        </div>
      </section>

      <section id="privacy" class="settingsrow" aria-labelledby="privacy-title">
        <div class="settings-note">
          <h2 id="privacy-title">AI 与隐私</h2>
          <p>生产路径固定为 Dify + 云模型。发送前查看内容始终开启，联系方式默认不带；未配置时 AI 降级，手动编辑、匹配与 PDF 仍可用。</p>
        </div>
        <div class="panel panel-pad">
          <h3 class="block-title">AI 连接</h3>
          <dl class="facts">
            <div><dt>Provider</dt><dd>{{ meta.ai.provider }}</dd></div>
            <div><dt>部署</dt><dd>{{ meta.ai.deployment }}</dd></div>
            <div><dt>配置来源</dt><dd>{{ meta.ai.source === 'environment' ? '环境变量（只读）' : (meta.ai.source || '环境变量') }}</dd></div>
            <div><dt>Base URL</dt><dd>{{ meta.ai.base_url_host || '未配置' }}</dd></div>
          </dl>

          <ul class="channels" aria-label="AI workflow 就绪度">
            <li v-for="channel in channels" :key="channel.key">
              <div class="channel-name">
                <strong>{{ channel.name }}</strong>
                <span class="pill" :class="readinessClass(channel.data)">{{ readiness(channel.data).label }}</span>
              </div>
              <span class="channel-meta">{{ channel.data.version || '未设置版本' }} · {{ channel.data.configured ? '密钥已配置' : '密钥未配置' }}</span>
              <div class="channel-actions">
                <el-button
                  size="small"
                  :loading="testingWorkflow === channel.key"
                  :disabled="!channel.data.configured"
                  :title="!channel.data.configured ? '密钥未配置，无法测试连接' : undefined"
                  @click="testWorkflow(channel.key)"
                >
                  测试连接
                </el-button>
                <span v-if="testState[channel.key]?.message" :class="['test-result', testState[channel.key]?.status]">{{ testState[channel.key]?.message }}</span>
              </div>
            </li>
          </ul>

          <h3 class="block-title">数据边界</h3>
          <ul class="privacy">
            <li v-for="(value, key) in meta.privacy" :key="key">{{ value }}</li>
          </ul>
          <p class="note">发送前确认不可关闭；密钥不经过前端。连接测试只请求 Dify 参数接口，不发送简历或岗位正文。</p>
        </div>
      </section>

      <section class="settingsrow" aria-labelledby="data-title">
        <div class="settings-note">
          <h2 id="data-title">数据与备份</h2>
          <p>导出与注销都只影响你自己的数据。注销会删除本机上的账号和全部内容，无法恢复。</p>
        </div>
        <div class="panel panel-pad">
          <div class="setitem">
            <div>
              <strong>导出数据</strong>
              <p class="note">下载一个 ZIP 包，包含简历、岗位、文件索引与投递记录。</p>
              <p v-if="exportError" class="danger-text" role="alert">{{ exportError }}</p>
            </div>
            <el-button :loading="exporting" @click="exportData">导出数据</el-button>
          </div>

          <div class="setitem danger">
            <div class="danger-head">
              <strong>注销账号</strong>
              <p class="note">永久删除本机上的账号和全部数据。需要密码，并输入“注销账号”确认。</p>
            </div>
            <div class="danger-fields">
              <label class="field">
                <span class="field-label">密码</span>
                <el-input v-model="deleteForm.password" type="password" show-password autocomplete="current-password" />
              </label>
              <label class="field">
                <span class="field-label">确认文字</span>
                <el-input v-model="deleteForm.confirm" placeholder="注销账号" autocomplete="off" />
              </label>
              <div class="danger-action">
                <el-button
                  type="danger"
                  :disabled="!canDelete"
                  :loading="deleting"
                  :title="!canDelete ? '需要填写密码，并输入“注销账号”后才能继续' : undefined"
                  @click="deleteAccount"
                >
                  注销账号
                </el-button>
                <span class="note">两个字段都满足才可点击。</span>
              </div>
              <p v-if="deleteError" class="danger-text" role="alert">{{ deleteError }}</p>
            </div>
          </div>

          <div class="about">
            <strong>关于</strong>
            <p class="note">{{ meta.name }} · MVP 本地版。技术栈：{{ meta.stack.join(' / ') }}。</p>
            <p class="note">真实 Dify 连接仍是发布前的外部阻塞项；未完成前不要宣称 AI 已上线。</p>
          </div>
        </div>
      </section>
    </template>
  </section>
</template>

<style scoped>
/* 三分区栅格：左侧说明固定窄列、右侧设置面板；≤900px 上下排列（规范 §5.9）。 */
.settingsrow {
  display: grid;
  grid-template-columns: minmax(0, 1fr) minmax(0, 1.7fr);
  gap: 40px;
  padding: 26px 0;
  border-bottom: 1px solid var(--line);
  scroll-margin-top: 20px;
}
.settingsrow:first-of-type { padding-top: 0; }
.settingsrow:last-of-type { border-bottom: 0; }
.settingsrow > .panel { padding: 24px; }

.settings-note h2 { margin-bottom: 7px; }
.settings-note p { color: var(--muted); font-size: 13px; line-height: 1.65; }

.block-title {
  margin: 0 0 12px;
  font-size: 13px;
  font-weight: 600;
  color: var(--muted);
}
.block-title:not(:first-child) {
  margin-top: 24px;
  padding-top: 20px;
  border-top: 1px solid var(--line);
}

.facts {
  display: grid;
  grid-template-columns: repeat(2, minmax(0, 1fr));
  gap: 12px 20px;
  margin: 0;
}
.facts div { min-width: 0; }
.facts dt { color: var(--muted); font-size: 12px; }
.facts dd { margin: 3px 0 0; font-weight: 600; overflow-wrap: anywhere; }

.pwd { margin-top: 18px; }
/* 折叠面板只当结构线用：头尾边框收敛到令牌色，避免 Element 默认浅蓝灰。 */
.pwd :deep(.el-collapse) { border-top: 1px solid var(--line); border-bottom: 0; }
.pwd :deep(.el-collapse-item__header) {
  border-bottom: 0;
  background: transparent;
  font-size: 14px;
  font-weight: 600;
  color: var(--ink);
}
.pwd :deep(.el-collapse-item__wrap) { background: transparent; border-bottom: 0; }
.pw-form { max-width: 420px; }
.pw-form :deep(.el-form-item__label) { font-size: 12px; color: var(--muted); padding-bottom: 4px; }
.pw-form :deep(.el-form-item.is-required .el-form-item__label::before) { color: var(--muted); }
.pw-alert { margin-bottom: 14px; }

/* workflow 就绪度：一行一个，名称/标签在左，版本与测试在右，避免七个卡片。 */
.channels { list-style: none; margin: 0; padding: 0; }
.channels li {
  display: grid;
  grid-template-columns: minmax(0, 1fr) auto auto;
  align-items: center;
  gap: 12px;
  padding: 12px 0;
  border-top: 1px solid var(--row-line);
}
.channel-name { display: flex; align-items: center; gap: 8px; flex-wrap: wrap; min-width: 0; }
.channel-name strong { font-size: 13px; font-weight: 600; }
.channel-meta { color: var(--muted); font-size: 12px; white-space: nowrap; }
.channel-actions { display: flex; align-items: center; gap: 8px; justify-self: end; flex-wrap: wrap; }
.test-result { font-size: 12px; }
.test-result.ok { color: var(--positive); }
.test-result.error { color: #8e302d; }

.privacy {
  margin: 0 0 12px;
  padding-left: 18px;
  display: grid;
  gap: 7px;
  color: var(--muted);
  font-size: 13px;
  line-height: 1.6;
}

/* 数据与备份：用结构线分行的条目，不套第二层卡片。 */
.setitem {
  display: grid;
  grid-template-columns: minmax(0, 1fr) auto;
  align-items: start;
  gap: 16px;
  padding: 16px 0;
  border-top: 1px solid var(--row-line);
}
.setitem:first-child { padding-top: 0; border-top: 0; }
.setitem strong { font-weight: 600; }
.setitem .note { margin-top: 4px; }
.setitem.danger { display: block; }
.danger-head { margin-bottom: 14px; }
.danger-fields {
  display: grid;
  grid-template-columns: repeat(2, minmax(0, 1fr));
  gap: 12px 16px;
}
.danger-action { display: flex; align-items: center; gap: 12px; grid-column: 1 / -1; flex-wrap: wrap; }
.danger-text { margin: 8px 0 0; color: #8e302d; font-size: 12px; line-height: 1.5; }

.about {
  margin-top: 8px;
  padding-top: 18px;
  border-top: 1px solid var(--line);
}
.about strong { font-weight: 600; }
.about .note { margin-top: 4px; }

@media (max-width: 900px) {
  .settingsrow { grid-template-columns: minmax(0, 1fr); gap: 16px; padding: 22px 0; }
  .settingsrow > .panel { padding: 20px; }
}
@media (max-width: 680px) {
  .page-head { flex-direction: column; }
  .facts,
  .danger-fields { grid-template-columns: minmax(0, 1fr); }
  .channels li { grid-template-columns: minmax(0, 1fr); gap: 6px; }
  .channel-meta { white-space: normal; }
  .channel-actions { justify-self: start; }
  .setitem { grid-template-columns: minmax(0, 1fr); }
}
</style>
