<script setup lang="ts">
import { reactive, ref } from 'vue'
import { useRouter } from 'vue-router'
import { ElAlert, ElButton, ElForm, ElFormItem, ElInput, ElMessage } from 'element-plus'
import type { FormInstance, FormRules } from 'element-plus'
import AuthShell from '../components/AuthShell.vue'
import { register } from '../auth'

/** 注册页：校验规则与后端 Schema 对齐（用户名 3–50、密码 ≥8），成功后不自动登录。 */
const router = useRouter()
const formRef = ref<FormInstance>()
const loading = ref(false)
const error = ref('')

const form = reactive({ username: '', password: '', confirm: '' })

const rules: FormRules<typeof form> = {
  username: [
    { required: true, message: '请输入用户名', trigger: 'blur' },
    { pattern: /^[A-Za-z0-9_.-]{3,50}$/, message: '3–50 位字母、数字、下划线、点或短横线', trigger: 'blur' },
  ],
  password: [
    { required: true, message: '请输入密码', trigger: 'blur' },
    { min: 8, max: 128, message: '密码至少 8 位', trigger: 'blur' },
  ],
  confirm: [
    { required: true, message: '请再次输入密码', trigger: 'blur' },
    {
      validator: (_rule, value, callback) => {
        if (value === form.password) callback()
        else callback(new Error('两次输入的密码不一致'))
      },
      trigger: 'blur',
    },
  ],
}

async function submit() {
  if (!formRef.value || loading.value) return
  const valid = await formRef.value.validate().catch(() => false)
  if (!valid) return
  loading.value = true
  error.value = ''
  try {
    await register(form.username, form.password)
    ElMessage.success('账号已创建，请用新账号登录')
    await router.replace({ path: '/login', query: { username: form.username } })
  } catch (cause) {
    error.value = cause instanceof Error ? cause.message : '注册失败，请稍后重试'
  } finally {
    loading.value = false
  }
}
</script>

<template>
  <AuthShell
    kicker="注册"
    title="创建你的本地账号"
    lede="账号只用于区分本机上的数据归属。第一个注册的账号会成为管理员。"
  >
    <el-alert v-if="error" class="alert" type="error" :closable="false" show-icon :title="error" />

    <el-form ref="formRef" :model="form" :rules="rules" label-position="top" size="large" @submit.prevent="submit">
      <el-form-item label="用户名" prop="username">
        <el-input v-model="form.username" autocomplete="username" placeholder="例如 lin.xia" />
      </el-form-item>
      <el-form-item label="密码" prop="password">
        <el-input v-model="form.password" type="password" show-password autocomplete="new-password" placeholder="至少 8 位" />
      </el-form-item>
      <el-form-item label="确认密码" prop="confirm">
        <el-input v-model="form.confirm" type="password" show-password autocomplete="new-password" placeholder="再输入一次" />
      </el-form-item>
      <el-button class="submit" type="primary" native-type="submit" :loading="loading">创建账号</el-button>
    </el-form>

    <template #footer>
      已有账号？<RouterLink to="/login">去登录</RouterLink>
    </template>
  </AuthShell>
</template>

<style scoped>
/* 认证页只有两个本地样式：错误提示与提交按钮；其余外观由 AuthShell 与全局令牌统一。 */
.alert {
  margin-bottom: 16px;
}
.submit {
  width: 100%;
  min-height: 40px;
  margin-top: 4px;
}
</style>
