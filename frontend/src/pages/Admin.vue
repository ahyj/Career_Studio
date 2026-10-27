<script setup lang="ts">
import { onMounted, ref } from 'vue'
import { ElAlert, ElButton, ElMessage, ElMessageBox, ElSkeleton, ElSwitch, ElTable, ElTableColumn, ElTag } from 'element-plus'

/** V1.5 FUT-15：管理员元数据/状态/审计只读；不展示任何正文或密码哈希。 */
type UserRow = { id: string; username: string; role: string; disabled: boolean; must_change_password: boolean; created_at: string }
type AuditRow = { id: string; subject_id: string | null; action: string; status: string; target_id: string | null; created_at: string }

const state = ref<'loading' | 'error' | 'success'>('loading')
const error = ref('')
const users = ref<UserRow[]>([])
const audit = ref<AuditRow[]>([])
const backups = ref<{ configured: boolean; note: string }>()
const busyId = ref('')
const temporary = ref('')

async function readError(response: Response, fallback: string) {
  try {
    const body = await response.json()
    return typeof body?.detail?.message === 'string' ? body.detail.message : fallback
  } catch {
    return fallback
  }
}

async function load() {
  state.value = 'loading'
  error.value = ''
  try {
    const [userResponse, auditResponse, backupResponse] = await Promise.all([
      fetch('/api/admin/users'),
      fetch('/api/admin/audit-events?limit=100'),
      fetch('/api/admin/backups'),
    ])
    if (!userResponse.ok) throw new Error(await readError(userResponse, '管理员数据加载失败'))
    users.value = await userResponse.json()
    if (auditResponse.ok) audit.value = await auditResponse.json()
    if (backupResponse.ok) backups.value = await backupResponse.json()
    state.value = 'success'
  } catch (cause) {
    state.value = 'error'
    error.value = cause instanceof Error ? cause.message : '管理员数据加载失败'
  }
}

async function toggleDisabled(row: UserRow) {
  busyId.value = row.id
  try {
    const response = await fetch(`/api/admin/users/${row.id}/status`, {
      method: 'PATCH', headers: { 'content-type': 'application/json' }, body: JSON.stringify({ disabled: row.disabled }),
    })
    if (!response.ok) throw new Error(await readError(response, '状态更新失败'))
    ElMessage.success(row.disabled ? '已停用' : '已启用')
    await load()
  } catch (cause) {
    row.disabled = !row.disabled
    error.value = cause instanceof Error ? cause.message : '状态更新失败'
  } finally {
    busyId.value = ''
  }
}

async function resetPassword(row: UserRow) {
  try {
    await ElMessageBox.confirm(`重置「${row.username}」的密码？会撤销其全部会话。`, '重置密码', { type: 'warning', confirmButtonText: '重置', cancelButtonText: '取消' })
  } catch {
    return
  }
  busyId.value = row.id
  try {
    const response = await fetch(`/api/admin/users/${row.id}/reset-password`, { method: 'POST' })
    if (!response.ok) throw new Error(await readError(response, '重置失败'))
    const body = await response.json()
    temporary.value = body.temporary_password
    await load()
  } catch (cause) {
    error.value = cause instanceof Error ? cause.message : '重置失败'
  } finally {
    busyId.value = ''
  }
}

function formatDate(value: string) {
  return new Date(value).toLocaleString('zh-CN')
}

onMounted(() => { void load() })
</script>

<template>
  <section class="admin">
    <header class="page-head">
      <div>
        <p class="kicker">V1.5 · 管理员</p>
        <h1>账号元数据、会话与审计</h1>
        <p class="lede">这里只展示账号元数据与审计摘要，不读取任何简历、JD 或匹配正文。</p>
      </div>
    </header>

    <el-skeleton v-if="state === 'loading'" :rows="8" animated />
    <el-alert v-else-if="state === 'error'" type="error" :closable="false" show-icon :title="error">
      <el-button text type="primary" @click="load">重试</el-button>
    </el-alert>
    <template v-else>
      <el-alert v-if="temporary" type="warning" :closable="false" show-icon title="临时密码只显示一次，请让用户登录后立即修改" class="temp-alert">
        <code>{{ temporary }}</code>
      </el-alert>
      <section class="panel">
        <h2>账号</h2>
        <el-table :data="users" size="small" border>
          <el-table-column prop="username" label="用户名" min-width="140" />
          <el-table-column prop="role" label="角色" width="90">
            <template #default="{ row }"><el-tag size="small" effect="plain">{{ row.role }}</el-tag></template>
          </el-table-column>
          <el-table-column label="停用" width="90">
            <template #default="{ row }"><el-switch v-model="row.disabled" :loading="busyId === row.id" @change="toggleDisabled(row)" /></template>
          </el-table-column>
          <el-table-column label="操作" width="130">
            <template #default="{ row }"><el-button size="small" :loading="busyId === row.id" @click="resetPassword(row)">重置密码</el-button></template>
          </el-table-column>
        </el-table>
      </section>

      <section class="panel">
        <h2>审计事件</h2>
        <el-table :data="audit" size="small" border>
          <el-table-column prop="action" label="动作" min-width="140" />
          <el-table-column prop="subject_id" label="主体" min-width="180" />
          <el-table-column prop="status" label="状态" width="100" />
          <el-table-column label="时间" width="180"><template #default="{ row }">{{ formatDate(row.created_at) }}</template></el-table-column>
        </el-table>
      </section>

      <section class="panel">
        <h2>备份状态</h2>
        <el-alert :type="backups?.configured ? 'success' : 'warning'" :closable="false" show-icon :title="backups?.note || '未读取到备份状态'" />
      </section>
    </template>
  </section>
</template>

<style scoped>
.admin { max-width: 1180px; }
.page-head { margin-bottom: 18px; }
.kicker { margin: 0 0 6px; color: #28664f; font-size: 12px; letter-spacing: .14em; }
h1 { margin: 0; font-family: "Songti SC", "SimSun", Georgia, serif; font-size: clamp(24px, 3vw, 32px); color: #1f2d26; }
.lede { color: #5d6d63; line-height: 1.6; }
.panel { margin-bottom: 16px; padding: 18px; border: 1px solid #dbe3dc; border-radius: 10px; background: #fff; }
.panel h2 { margin: 0 0 12px; font-size: 17px; color: #22302a; }
.temp-alert { margin-bottom: 14px; }
code { word-break: break-all; }
</style>
