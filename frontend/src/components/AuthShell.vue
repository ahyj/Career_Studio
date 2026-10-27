<script setup lang="ts">
/**
 * 登录/注册共用骨架：左侧说明产品流程，右侧表单卡片。
 * 只负责版式与视觉，不持有认证逻辑；表单与提交由各页面通过默认插槽注入。
 * 窄屏（<860px）收起流程说明，只保留品牌标题与表单，避免小屏首屏看不到输入框。
 */
defineProps<{ kicker: string; title: string; lede: string }>()
</script>

<template>
  <div class="auth">
    <section class="brand">
      <p class="brand-mark">Career Studio</p>
      <p class="brand-title">把求职做成<br />可复核的流程</p>
      <p class="brand-lede">简历、岗位、匹配、投递各走一步，每一步都固定引用已经确认的版本。</p>
      <ol class="flow" aria-label="工作流">
        <li>确认简历版本</li>
        <li>锁定岗位要求</li>
        <li>生成可投递 PDF</li>
        <li>记录投递状态</li>
      </ol>
      <p class="brand-foot">本地部署 · 数据留在你自己的机器上</p>
    </section>

    <section class="panel">
      <div class="card">
        <p class="kicker">{{ kicker }}</p>
        <h1>{{ title }}</h1>
        <p class="lede">{{ lede }}</p>
        <slot />
        <p class="foot"><slot name="footer" /></p>
      </div>
    </section>
  </div>
</template>

<style scoped>
/* 只在认证页把 Element Plus 主色换成本项目的松绿；其他页面保持默认，避免全局改主题。 */
.auth {
  --el-color-primary: #28664f;
  --el-color-primary-light-3: #4a8168;
  --el-color-primary-light-5: #7aa08d;
  --el-color-primary-light-7: #aac4b5;
  --el-color-primary-light-8: #c3d6ca;
  --el-color-primary-light-9: #e5efe8;
  --el-color-primary-dark-2: #1f4f3d;
  display: grid;
  grid-template-columns: minmax(0, 400px) minmax(0, 1fr);
  min-height: 100%;
  background: #f4f7f3;
}

.brand {
  display: flex;
  flex-direction: column;
  gap: 0;
  padding: 48px 40px;
  background: #1d4636;
  color: #e8f1ea;
}
.brand-mark {
  margin: 0 0 40px;
  font-size: 13px;
  letter-spacing: 0.16em;
  color: #a9c6b4;
}
.brand-title {
  margin: 0;
  font-family: "Songti SC", "SimSun", Georgia, serif;
  font-size: clamp(26px, 2.6vw, 34px);
  line-height: 1.4;
  color: #f2f7f2;
}
.brand-lede {
  margin: 18px 0 0;
  max-width: 30em;
  color: #b9cec0;
  font-size: 13.5px;
  line-height: 1.75;
}

/* 流程本身是有序的，用一条竖线与节点表达顺序，而不是给每项套装饰性编号。 */
.flow {
  list-style: none;
  margin: 34px 0 0;
  padding: 0 0 0 18px;
  border-left: 1px solid rgba(232, 241, 234, 0.22);
}
.flow li {
  position: relative;
  padding: 9px 0;
  font-size: 13.5px;
  color: #dce9e0;
}
.flow li::before {
  content: "";
  position: absolute;
  left: -22.5px;
  top: 16px;
  width: 7px;
  height: 7px;
  border-radius: 50%;
  background: #8fb9a2;
}
.brand-foot {
  margin: auto 0 0;
  padding-top: 40px;
  font-size: 12px;
  color: #8fb9a2;
}

.panel {
  display: grid;
  place-items: center;
  padding: 48px 32px;
}
.card {
  width: 100%;
  max-width: 400px;
  padding: 30px 30px 26px;
  border: 1px solid #dbe3dc;
  border-radius: 10px;
  background: #fbfdfb;
}
.kicker {
  margin: 0 0 8px;
  color: #28664f;
  font-size: 12px;
  letter-spacing: 0.14em;
}
h1 {
  margin: 0;
  font-family: "Songti SC", "SimSun", Georgia, serif;
  font-size: clamp(23px, 2.4vw, 28px);
  line-height: 1.35;
  color: #1f2d26;
}
.lede {
  margin: 10px 0 22px;
  color: #5d6d63;
  font-size: 13.5px;
  line-height: 1.65;
}
.foot {
  margin: 20px 0 0;
  padding-top: 16px;
  border-top: 1px solid #e4eae5;
  color: #5d6d63;
  font-size: 13px;
}
.foot :deep(a) {
  color: #28664f;
  text-underline-offset: 3px;
}
.foot :deep(a:focus-visible) {
  outline: 3px solid #9fbfae;
  outline-offset: 2px;
}

@media (max-width: 860px) {
  .auth {
    grid-template-columns: minmax(0, 1fr);
  }
  .brand {
    padding: 24px 22px 22px;
  }
  .brand-mark {
    margin-bottom: 12px;
  }
  .brand-title {
    font-size: 22px;
  }
  .brand-lede,
  .flow,
  .brand-foot {
    display: none;
  }
  .panel {
    padding: 24px 18px 36px;
  }
  .card {
    padding: 24px 20px 22px;
  }
}
</style>
