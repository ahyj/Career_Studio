<script setup lang="ts">
/**
 * 登录/注册共用骨架：左侧墨色账本式说明，右侧白色表单卡片；整屏，不套工作区侧栏。
 * 只负责版式与视觉，不持有认证逻辑；表单与提交由各页面通过默认插槽注入。
 * 窄屏（≤900px）收起流程说明，只保留品牌行与表单，避免小屏首屏看不到输入框。
 */
defineProps<{ kicker: string; title: string; lede: string }>()
</script>

<template>
  <div class="auth">
    <section class="brand" aria-label="产品说明">
      <p class="brand-name">
        <svg viewBox="0 0 27 30" aria-hidden="true">
          <rect x="1" y="5" width="25" height="24" rx="3" />
          <path d="M7 12h13M7 18h9M7 24h5" />
        </svg>
        Career Studio
      </p>
      <p class="brand-title">把求职做成<br />可复核的流程</p>
      <p class="brand-lede">简历、岗位、匹配、投递各走一步，每一步都固定引用已经确认的版本。</p>

      <!-- 流程本身有先后，才用编号与竖线表达顺序；不是装饰性序号。 -->
      <ol class="flow">
        <li>确认简历版本</li>
        <li>锁定岗位要求</li>
        <li>生成可投递 PDF</li>
        <li>记录投递状态</li>
      </ol>

      <p class="brand-foot">本地部署 · 数据留在你自己的机器上</p>
    </section>

    <section class="form-side">
      <div class="card">
        <span class="pill">{{ kicker }}</span>
        <h1>{{ title }}</h1>
        <p class="lede">{{ lede }}</p>
        <slot />
        <p class="foot"><slot name="footer" /></p>
      </div>
    </section>
  </div>
</template>

<style scoped>
/* 整屏两栏：左墨色说明、右纸面表单。页面根节点铺满外壳内容区，无外层白边。 */
.auth {
  display: grid;
  grid-template-columns: minmax(0, 0.85fr) minmax(0, 1fr);
  min-height: 100vh;
  background: var(--ground);
}

.brand {
  display: flex;
  flex-direction: column;
  /* 显式左对齐：同名的侧栏 .brand 是居中布局，不覆盖会把说明块整体推成居中。 */
  align-items: flex-start;
  padding: 56px 48px;
  background: var(--ink);
  color: #fff;
}
.brand-name {
  display: flex;
  align-items: center;
  gap: 10px;
  font-size: 16px;
  font-weight: 600;
  letter-spacing: -0.02em;
}
.brand-name svg {
  width: 24px;
  height: 27px;
  fill: none;
  stroke: currentColor;
  stroke-width: 1.6;
  stroke-linecap: round;
  stroke-linejoin: round;
  flex-shrink: 0;
}
.brand-title {
  margin-top: 56px;
  font-size: clamp(24px, 2.4vw, 30px);
  font-weight: 600;
  line-height: 1.4;
  letter-spacing: -0.025em;
}
.brand-lede {
  margin-top: 14px;
  max-width: 32em;
  color: rgb(255 255 255 / 72%);
  font-size: 13px;
  line-height: 1.75;
}

.flow {
  margin: 40px 0 0;
  padding: 0 0 0 20px;
  list-style: none;
  counter-reset: step;
  border-left: 1px solid rgb(255 255 255 / 18%);
}
.flow li {
  position: relative;
  padding: 8px 0;
  color: rgb(255 255 255 / 82%);
  font-size: 13px;
  counter-increment: step;
}
.flow li::before {
  content: counter(step);
  position: absolute;
  left: -32px;
  top: 7px;
  width: 22px;
  text-align: right;
  color: rgb(255 255 255 / 55%);
  font-size: 11px;
  font-variant-numeric: tabular-nums;
}

.brand-foot {
  margin-top: auto;
  padding-top: 40px;
  color: rgb(255 255 255 / 55%);
  font-size: 12px;
}

.form-side {
  display: grid;
  place-items: center;
  padding: 48px 32px;
}
.card {
  width: 100%;
  max-width: 400px;
  padding: 30px 30px 26px;
  border: 1px solid var(--line);
  border-radius: var(--radius);
  background: var(--surface);
}
.card h1 {
  margin-top: 14px;
  font-size: 24px;
  line-height: 1.4;
}
.lede {
  margin: 8px 0 22px;
  color: var(--muted);
  font-size: 13px;
  line-height: 1.7;
}
/* 表单标签在字段上方且为次要信息层级；必填星号收敛为中性色，不用 Element 默认红。 */
.card :deep(.el-form-item__label) {
  font-size: 12px;
  color: var(--muted);
  line-height: 1.5;
  padding-bottom: 4px;
}
.card :deep(.el-form-item.is-required .el-form-item__label::before) { color: var(--muted); }
.foot {
  margin: 20px 0 0;
  padding-top: 16px;
  border-top: 1px solid var(--line);
  color: var(--muted);
  font-size: 13px;
}
.foot :deep(a) {
  color: var(--ink);
  text-underline-offset: 4px;
}
.foot :deep(a:hover) { text-decoration: underline; }

@media (max-width: 900px) {
  /* 单列时按内容高度排布，避免网格行被 100vh 拉伸成一大片空白墨色。 */
  .auth { grid-template-columns: minmax(0, 1fr); align-content: start; }
  .brand { padding: 22px 24px 24px; }
  .brand-title { margin-top: 14px; font-size: 21px; }
  .brand-lede,
  .flow,
  .brand-foot { display: none; }
  .form-side { padding: 24px 18px 36px; place-items: start center; }
  .card { padding: 24px 20px 22px; max-width: 460px; }
}
</style>
