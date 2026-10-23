# 自主决策日志（用户暂离期间）

> 用户 2026-10-23 授权：暂离期间由 Lead 自主决定冲突/取舍，但必须报备；遇到“特别严重且无安全建议”的情况暂停等待。
> 记录格式：编号 / 决策 / 依据 / 影响 / 是否需用户复核。

## 决策

| 编号 | 决策 | 依据 | 影响 | 需用户复核 |
| --- | --- | --- | --- | --- |
| D-01 | AI Schema 以 docs/03 §10.2 为正式契约 | 用户明确“按照文档来改” | P1-6/6b 改代码，§5.4/§8.7 视为示意 | 否 |
| D-02 | API 前缀保持 `/api`，只改 docs/02 | 用户选择 2A；契约-S0 与代码已一致 | 不改 27 个端点与前端 | 否 |
| D-03 | 文档采用 1A：新增实现状态清单 + 只修内部矛盾 | 用户选择 1A | docs/08 建立，设计基线不重写 | 否 |
| D-04 | 中文匹配采用概念级方案并升 `match_v2` | ASCII-only tokenizer 导致中文误判；评审多轮收敛 | matching.py 重写，29 例匹配测试 | 否 |
| D-05 | `suggestion_type="none"` 只能拒绝、不能应用 | 避免生成空转 draft；docs/03 §10.2 与 §5.4 | decide/apply 增加守卫，前端 none 只显示拒绝 | 否 |
| D-06 | Dify task_type 以 docs/07 为权威并保留 aliases | AGENTS 1.1（Dify/技术栈以 07 为准） | Dify 资产按 extract_requirements/audit 等命名 | 否 |
| D-07 | 文档同步与代码修复分开提交 | 避免并行任务混入同一提交 | 提交范围可控；P1-5 代码与匹配文档分两次提交 | 否 |
| D-08 | 要求侧修饰语（非常/熟练使用/深入了解/开发经验）导致 partial 暂按已知限制处理 | 不影响 hard_status（partial 不改 hard），渲染为分数下降 | 写入 docs/02 §7.11 与 docs/08 §3.1；不在本轮扩规则 | 是（若你希望要求侧也 normalized，可另开任务） |
| D-09 | 任务书示例“沟通能力 vs 学习能力 → partial”以实现/文档为准（实际 missing_evidence 0.0） | 泛化 2 字共享不算 partial，测试与文档一致 | 后续任务书改用例，不再按 partial 验收 | 否 |
| D-10 | 否定窗口假阴性（非常/无比/未来/不同、空格绕过、尾标点）必须修复后才提交 | 会把硬性 missing 翻成 failed，属真回归 | P1-5d 修复 + 回归用例 | 否 |
| D-11 | 所有 subagent 执行型任务使用 `workbuddy-global/deepseek-v4.1-flash` | 用户要求（除 Lead） | 新任务均显式指定 provider/model | 否 |
| D-12 | 真实 Dify smoke 仍延期，不阻塞 P1/Step 5 | 用户明确 Dify 稍后再配 | Step 4 门禁保持“未达成”，文档标注 | 否 |
| D-13 | 否定窗口闭环（正向词排除 + 空格否定 + 尾标点）后才提交 P1-5 | 验证发现会把硬性 missing 翻 failed，属真回归 | P1-5c/d/e 三轮修复；P1-5 以 `ab10bfb` 提交（matching 54 例、91 passed） | 否 |
| D-14 | 停止扩匹配规则引擎；剩余边界一律文档化 | 已迭代 5 轮，边际收益低；P2 不阻塞 MVP | 跨分句/并列否定、要求侧修饰语、年限/学历/语言等级、连词嵌入等写入 docs/02 §7.11 与 docs/08 §3.1 | 否（可回来后再排期） |
| D-15 | 代码与文档分开提交，文档标注提交哈希 | 避免并行任务混提交 | `ab10bfb` 代码 + 文档 v0.3 同步 | 否 |
| D-16 | PDF 浏览器使用系统 Edge 回退，不强制下载 Playwright Chromium | Chromium 下载在受限网络下停滞；Edge 同为 Chromium 内核且已安装 | 渲染器按 bundled chromium → msedge → chrome 顺序启动；spike 1 页中文 PDF 通过；dev-log 记录 | 是（若你要求必须内置 Chromium，需换网络重试下载） |
| D-17 | 「预览=PDF」采用“临时渲染 PDF、不落 documents”的实现 | docs/04 Step 5 门禁要求预览=PDF；docs/02 §11.2 只规定预览不写 documents | 预览与正式 PDF 共用模板/投影/渲染器；预览不产生历史记录；在 dev-log/docs/08 记录与 §11.2 的取舍 | 是（若你希望保留 HTML iframe 预览，可再改） |
| D-18 | 用户暂离期间按垂直切片推进 Step 5–7，不等 Step 4 门禁关闭 | 用户授权自主推进；真实 Dify 是外部阻塞，Step 4 无法在本机闭环 | Step 5/6/7 均标“部分达成/达成主链路”，缺口保留在 docs/08；Step 4 仍标“未达成” | 是（回来后可决定是否要求先关 Step 4） |
| D-19 | PDF 浏览器用例仅在 Windows 本机运行，Linux CI 整模块 skip | CI 无 Edge/Chrome，下载 Playwright Chromium 在受限网络不可用 | CI 仍跑其余 131+ 后端测试与前端检查；PDF 质量靠本机回归 | 是（若要求 CI 覆盖 PDF，需要允许下载浏览器或换 Linux 字体/浏览器方案） |

## 暂停条件（仅这些情况停下等用户）

1. 需要真实 Dify 密钥/配置，或必须用户操作 Dify 才能继续；
2. 可能丢数据/破坏开发库/不可回滚迁移；
3. 文档与用户指令冲突且无安全默认（如必须改技术栈/数据库/AI 生产路径）；
4. 连续两轮门禁失败且原因不明；
5. 需要引入未批准依赖/服务（Step 5 的 jinja2/playwright/Chromium 已批准）。

## 已报备但未决

- D-08 要求侧修饰语归一化是否要做，等用户回来决定。
