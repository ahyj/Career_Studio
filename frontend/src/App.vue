<template><div class="shell"><aside><h1>Career Studio</h1><nav><RouterLink to="/">工作台</RouterLink><RouterLink to="/resumes">简历</RouterLink><RouterLink to="/jobs">岗位与匹配</RouterLink><RouterLink to="/suggestions">建议审核</RouterLink><RouterLink to="/documents">文档</RouterLink><RouterLink to="/applications">投递</RouterLink><RouterLink to="/library">资料库</RouterLink><RouterLink to="/settings">设置</RouterLink></nav></aside><main><RouterView/></main></div></template>
<style>
:root{font-family:system-ui,"Microsoft YaHei",sans-serif;color:#26332d;background:#f4f7f3}
*{box-sizing:border-box}body{margin:0}
/* 为什么拆滚动容器：桌面端要求侧边栏固定、只有主内容随页面滚动。
   若沿用 min-height:100vh，body 是唯一滚动容器，aside 会跟着页面一起滚出视口。
   所以 .shell 锁定视口高度并隐藏溢出，aside 与 main 各自 overflow-y:auto 独立滚动。 */
.shell{display:flex;height:100vh;height:100dvh;overflow:hidden}
aside{flex:0 0 220px;width:220px;height:100%;overflow-y:auto;border-right:1px solid #d8e0da;padding:28px 24px;background:#eef3ee}aside h1{font-size:20px;margin:0;color:#28664f}nav{display:grid;gap:8px;margin-top:32px}nav a,nav span{padding:10px 12px;color:#52645a;text-decoration:none;border-radius:6px}nav a.router-link-active{color:#fff;background:#28664f}
main{flex:1;min-width:0;height:100%;overflow-y:auto;padding:32px}
@media(max-width:720px){
  /* 窄屏退回块布局：取消固定高度与内部滚动，侧栏留在文档流顶部，不会遮挡内容 */
  .shell{display:block;height:auto;min-height:100vh;overflow:visible}
  aside{flex:none;width:auto;height:auto;overflow:visible;border-right:0;border-bottom:1px solid #d8e0da;padding:16px 20px}
  aside h1{display:inline-block}
  nav{display:flex;gap:4px;margin-top:12px;overflow:auto;white-space:nowrap}
  main{height:auto;overflow:visible;padding:20px}
}
</style>
