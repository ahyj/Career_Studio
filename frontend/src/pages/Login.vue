<script setup lang="ts">
import { reactive, ref } from 'vue'
import { useRoute, useRouter } from 'vue-router'
import { ElAlert, ElButton, ElForm, ElFormItem, ElInput } from 'element-plus'
import type { FormInstance, FormRules } from 'element-plus'
import AuthShell from '../components/AuthShell.vue'
import { login } from '../auth'

/** 登录页：成功后回到被拦截的目标地址，没有则回工作台。错误文案由 auth.ts 按业务码映射。 */
const route = useRoute()
const router = useRouter()
const formRef = ref<FormInstance>()
const loading = ref(false)
const error = ref('')

// 注册成功后会带 ?username= 过来，顺手回填，省得用户再输一次。
const form = reactive({
  username: typeof route.query.username === 'string' ? route.query.username : '',
  password: '',
})

const rules: FormRules<typeof form> = {
  username: [{ required: true, message: '请输入用户名', trigger: 'blur' }],
  password: [{ required: true, message: '请输入密码', trigger: 'blur' }],
}

async function submit() {
  if (!formRef.value || loading.value) return
  const valid = await formRef.value.validate().catch(() => false)
  if (!valid) return
  loading.value = true
  error.value = ''
  try {
    await login(form.username, form.password)
    // 只接受站内路径：以 / 开头且不是 // 协议相对地址，避免登录后被带到外部站点。
    const raw = route.query.redirect
    const redirect = typeof raw === 'string' && raw.startsWith('/') && !raw.startsWith('//') ? raw : '/'
    await router.replace(redirect)
  } catch (cause) {
    error.value = cause instanceof Error ? cause.message : '登录失败，请稍后重试'
  } finally {
    loading.value = false
  }
}
</script>

<template>
  <AuthShell
    kicker="登录"
    title="回到你的求职工作台"
    lede="用注册时创建的账号登录。会话保存在 HttpOnly Cookie 中，7 天后过期。"
  >
    <el-alert v-if="error" class="alert" type="error" :closable="false" show-icon :title="error" />

    <el-form ref="formRef" :model="form" :rules="rules" label-position="top" size="large" @submit.prevent="submit">
      <el-form-item label="用户名" prop="username">
        <el-input v-model="form.username" autocomplete="username" placeholder="例如 lin.xia" />
      </el-form-item>
      <el-form-item label="密码" prop="password">
        <el-input v-model="form.password" type="password" show-password autocomplete="current-password" placeholder="输入密码" />
      </el-form-item>
      <el-button class="submit" type="primary" native-type="submit" :loading="loading">登录</el-button>
    </el-form>

    <template #footer>
      还没有账号？<RouterLink to="/register">创建一个</RouterLink>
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
