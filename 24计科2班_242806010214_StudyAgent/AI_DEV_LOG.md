# AI_DEV_LOG · StudyAgent

> 项目：StudyAgent（软件工程实验三 + v2 优化）｜记录时间：2026-12-03 ～ 2026-12-14
> AI 工具：DeepSeek Harness 会话中的 AI 编程助手；人工负责人：杨肇金
> 记录原则：只记录真实发生的协作事件；“AI 产出”不自动等于“正确”，每条都写人工判断、验证方式和提交证据。

## 1. 协作方式

- AI 负责：需求/建模文档起草、UML 源与 draw.io 审阅件、代码重构、测试与评估文件、缺陷定位。
- 人负责：确定实验范围与验收口径、审查模型一致性、执行真实模型验收、决定是否接受 AI 产出。
- 每次交付以“可运行代码 + 自动化测试 + 可复查证据”为准，不以 AI 的口头说明为准。

## 2. 关键协作事件（21 条）

| 编号 | 日期/阶段 | 关键指令 | AI 产出 | 问题与人工判断 | 验证与提交 |
| --- | --- | --- | --- | --- | --- |
| E01 | 2026-12-03 / 需求与用例 | “先总结需求分析，再进入建模；按实验三范围做” | `docs/04` 需求规格、G0 计划、G1 用例图与 UC-01～UC-04 规格 | AI 初版用例 `<<include>>` 在 draw.io 中被当作 HTML 标签吞掉；人工审查发现后要求修复 | 改为 `html=0` 并保留图例；提交 `c45ea00`；用户审阅用例模型 |
| E02 | 2026-12-03 / G2 类模型 | “用 draw.io 画类图，方便检查；避免连线交叉” | 20 个核心类、R-01～R-20、`class-diagram.puml` 与 draw.io | 首版类图存在多处穿框/交叉；人工指出“没有观赏性”后，AI 改为分层树形布局、独立端口与绕行点，并去掉 ChatController 直连 ConfirmationStore | 用户自行检查类图后确认可继续；提交 `8829d42`、`e4f12d4` |
| E03 | 2026-12-03 / G3 交互 | “类图检查通过，可以画顺序图” | UC-03/UC-04 顺序图、A1 拒绝扩展流、A1 通信图、消息表/VOPC | AI 把 consume 画成 AgentLoop→Coordinator；人工在后续审查中指出与类模型 C-12 有歧义，未直接接受 | 顺序图、通信图与 drawio 经用户检查；提交 `a488c7e` |
| E04 | 2026-12-03 / G4 行为 | “继续活动图/状态机” | AgentLoop 活动图、UC-04 泳道活动图、Proposal 状态机与 `behavior-model.md` | AI 初版活动图覆盖范围偏大；人工要求拆成 AgentLoop 工具循环与 UC-04 创建两张，并明确状态机只表达 Proposal 生命周期 | 图源静态检查；用户审阅；提交 `1918fd8` |
| E05 | 2026-12-03 / G5 ERD | “继续 G5 ERD” | `assignments`/`tasks` 字段字典、3NF、ERD 鸦爪图与 draw.io | AI 在 ERD 中提出两表语义关联的选项；人工确认“作业只读、待办独立”，最终明确无 FK，并把理由写入 ERD/数据字典，避免伪关系 | 链接/字段检查；用户审阅；提交 `3ff0801` |
| E06 | 2026-12-03 / G6 架构 | “G6 可选架构视图也做” | 包图、组件图、部署图、`architecture-model.md` 与三页 drawio | AI 初版部署图把 SQLite 画成跨节点连接，人工判断应作为本地应用节点内的制品/数据库，改为单机 B/S + 外部 LLM | 用户审阅；提交 `b19c845` |
| E07 | 2026-12-03 / 代码重构 | “代码还不成熟，按设计重新编码” | `domain/`、`db/repositories`、`Tool`/`AbstractTool`/`ToolRegistry`、三 Tool 类、`ProposalCoordinator`；AgentLoop 改为 registry+coordinator | AI 初版直接大改可能破坏 45 条测试；人工要求受控重构、保留兼容包装与外部 API。新增 8 条架构测试后达到 53 passed | `pytest` 53 passed；用户确认继续；提交 `3d5d5a9` |
| E08 | 2026-12-06 / 设计审查 | “严格检查代码是否符合设计模式和建模，不要讨好我” | `docs/05-设计一致性审查.md`；修复 ChatController 缺失、app 绕过 AgentLoop、Coordinator 缺 register、AbstractTool 缺 validate 等 5 处硬偏差 | AI 自查发现仍有 F-06（工具依赖注入）和 F-07（consume 归属）未统一；人工要求先解决类模型/顺序图歧义，再改代码 | 53 passed；提交 `3e478a6` |
| E09 | 2026-12-06 / 模型统一 | “先解决歧义，再按统一设计编码” | 统一 F-07：consume 归 CreateTaskTool；F-06：ToolContext 作为请求级依赖上下文；同步类模型、顺序图、活动图、消息表 | AI 建议不要为“按图改代码”把 consume 上移到 AgentLoop，理由是写入与一次性消费必须同事务边界；人工采纳 | 53 passed；链接/图源检查；提交 `79b8359` |
| E11 | 2026-12-13 / v2 需求与建模 | “从用户角度完善 Agent：工具透明、历史保存、多会话、学习提醒；先出优化设计方案” | `docs/09` 优化方案、`docs/10` 用例与类模型、v2 用例图/类图/顺序图；确认个人租户+邀请码、Agent 写操作全部提案确认、站内提醒、SQLite+APScheduler | 人工逐项确认范围；类图首版穿框、二版仍有孤立类，被人工退回两次，最终拆成“领域/服务”两页；用户检查后勉强通过 | 图源/链接检查；提交见后续 v2 提交；人工确认设计 |
| E12 | 2026-12-13 / v2 迁移与认证 | “租户形态：个人工作区；邀请码注册；写操作确认；旧数据迁默认租户；开始编码与迁移” | `db/migrations/0001-0003`、`db/migrate.py`、`auth/service`、登录/注册页面、CSRF、登录限流；AuthService/租户隔离测试 | 迁移保留 v1 4 条 tasks；确认默认租户与个人租户隔离；注册自动复制演示待办（后补）；人工反馈“新账号待办消失”后定位为租户隔离而非丢数据 | `test_v2_migration/auth/auth_web`；本地迁移 `student_01` 并补种；测试 60→62 |
| E13 | 2026-12-14 / v2 任务工具与提案 | “把 TaskCommandService 包装成 Agent 工具；会话持久化；站内提醒” | `TenantTaskRepository`、`PersistentProposalStore`、`TaskCommandService`、`tools/v2_*`、`SessionRepository/Service`、`ReminderService`、`NotificationService`、`ReminderScheduler`、`/v2` 与 `/v2/tools` | 确认前不写库；跨租户统一 NOT_FOUND；提醒扫描幂等；人工发现刷新自动建会话、确认卡显示原始 JSON 后修复 | `pytest` 逐步到 80；`docs/evidence/v2` 截图；人工使用验证 |
| E14 | 2026-12-14 / 真实使用缺陷 | “待办全部消失、无法调用工具；输入框不见；Markdown 没效果；验收后更新 README” | 修复 v2 聊天历史回放（去掉孤立 tool/空 assistant，解决 HTTP 422）；CSRF 会话保留；新账号补种待办；构建 `v2.html` 固定视口布局与安全 Markdown；工具轨迹独立页 | 人工通过截图指出“刷新自动新建会话”“卡片像代码”“输入区消失”；AI 逐项复现；Chrome 无头实测确认 composer 固定、Markdown 生效、刷新恢复会话 | `test_v2_chat_history`、`test_v2_auth_web`、`test_v2_proposal_confirm`；`pytest` 79→83；Playwright 截图 |
| E15 | 2026-12-14 / 真实模型延期失败 | “让 Agent 把未完成任务延期竟然做不到；先自行运行检查 UI 和工具” | 新增 `V2_SYSTEM_PROMPT`（原 v1 提示写“没有修改/删除工具”）；`get_assignments` 纳入 v2；同会话同操作提案合并为多条目；确认接口批量执行全部条目；`.proposal` 加 `flex-shrink:0` | 根因双重：提示与工具矛盾；一轮内 4 次 reschedule 后 3 个提案被 superseded。人工日志与 DB 证实只有最后一条可确认；修复后用 3 项延期场景验证 | 新增 `test_v2_batch_reschedule`、`test_v2_tool_matrix`（14 工具）；Chrome E2E：3 条截止日更新为 12-22/23/24；`docs/evidence/v2/` |
| E16 | 2026-12-14 / 工具记录语义 | “点击确认后工具调用却显示失败，但任务已修改成功” | `/api/v2/tool-calls` 把 `CONFIRMATION_REQUIRED` 派生为 `pending`；确认执行时写入成功 `tool_calls`；新增历史补录脚本；工具页增加待确认统计/筛选 | 人工指出语义矛盾；DB 证实任务已更新、提案 consumed、旧 trace 只有 CONFIRMATION_REQUIRED；确认“待确认≠失败”并保留证据 | `test_v2_batch_reschedule` 断言 3 pending+3 ok；`test_v2_proposal_confirm` 断言 1 pending+1 ok；本地补录 1 条 |
| E17 | 2026-12-14 / 入口与端口 | “localhost:5000 为什么能访问？只想要新的；更新 AI_DEV_LOG 并同步 GitHub” | `STUDYAGENT_AUTH_ENABLED` 默认 1；`/` 302 → `/v2`；`.env.example` 补认证项；README 区分首次搭建/日常重启与本地 5000；UI 版本 `2026-12-14d` | 人工要求只保留新工作台；明确本地 5000 来自 `.env` 的 HOST/PORT；本实验不要求部署；不重跑 `db.init --reset` 的日常重启流程写入 README | `pytest` 83 passed；根路径重定向测试；README/docs 更新；git 提交 `929c1ea` 并推送 |
| E18 | 2026-12-14 / 提醒不生效 | “我在弹窗写 2026-12-14T21:00:00Z，设置提醒后为什么没用” | 弹窗改为本地时间 `datetime-local`，保存转 UTC；`STUDYAGENT_REMINDER_LOOP` 默认 1；右侧新增提醒列表/取消/扫描联动；修正历史两条旧提醒并生成通知 | 根因：`21:00Z` 是北京时间次日 05:00，且旧默认不启动后台扫描；人工输入的时间被当 UTC，导致 21 点无提醒。确认后按本地时区修复并补时区测试 | `test_v2_reminder_timezone`；Node 本地→UTC 验证；本地旧提醒修正为 12:52Z/13:00Z 并扫描；`pytest` 84 passed |
| E19 | 2026-12-15 / 删除无卡片 | “让 Agent 删除已完成任务，Agent 说已生成确认卡片但没有卡片，输入确认也没用” | `AgentLoop` 增加 v2 提案声明校验：无工具调用却声称已生成提案时拦截、不落假历史、自动重试一次；仍失败则真实提示；`/api/v2/chat` 对“确认”做无提案守卫；V2 prompt 禁止空口声称 | 人工截图与 DB 对照：任务 7 已删且有 pending+ok 轨迹；任务 9 根本没有 `delete_task` 调用/提案，属模型幻觉 + “确认”被交给模型空转。人工要求修复后新增两种回归场景 | `tests/test_v2_delete_proposal_guard.py`；`pytest` 86 passed；本地验证与文档更新 |
| E20 | 2026-12-15 / 重试道歉与陈旧提醒 | “又出现一个bug”：助手先道歉说上一条回复有误/提案 ID 无效；让取消提醒却回答没有待触发提醒 | 过滤历史中的提案/确认/内部校验/旧状态消息；重试系统提示改为“内部校验（用户不可见）”并清理最终回复；新增提醒状态守卫（必须 list_reminders 才能回答/取消）；prompt 要求状态问题重新查询；本地取消提醒 #6 | 人工截图与 DB：提醒 #6 仍 pending，模型未调用 list_reminders；旧历史有 3 条“道歉+提案”模式造成少样本污染。修复后重试调用 list_reminders→cancel_reminder→提案→确认→cancelled；持续陈旧则不生成假回复 | `tests/test_v2_reminder_stale_guard.py`（3 个）；`pytest` 89 passed；UI 2026-12-15a |
| E21 | 2026-12-16 / 演示视频与部署隐私清理 | “老师要求的Agent演示视频；本实验不要求部署，删去部署信息；部署文件属于隐私，不要上传 GitHub” | 原视频 2.456GB 压缩为 57.6MB（1080p/24fps、音量增强）并置于 README 顶部与 docs 索引；删除 9 个部署文件及 README/docs 部署说明；发现历史提交仍含隐私部署文件后，重写 main 历史移除这些路径并强推，同时备份原仓库 bundle | 人工截图指出 GitHub 仍可见部署文件；核查确认当前 main 已删但旧提交仍可回看；人工强调隐私后执行历史清理。注意：GitHub 仍可能按旧 SHA 缓存不可达对象，彻底清除需将仓库设为私有、删除重建或联系 GitHub 支持 | 视频校验 20:01、1920×1128、57,627,123B、音频 mean -21dB/max -1.2dB；`pytest` 89 passed；文档 0 断链；远端 main 已强推（`7869bc0`，后续文档提交） |

## 3. 关键设计决策（人工确认）

| 决策 | 备选 | 最终选择 | 理由 |
| --- | --- | --- | --- |
| 写入确认 | 让模型传 confirmed 参数 / 运行时提案 | 运行时 `proposal_id` + UI 确认，模型不接触 confirmed | 防绕过；确认源唯一 |
| consume 归属 | AgentLoop 消费 / CreateTaskTool 消费 | 工具内插入成功后消费 | 写入与一次性消费同一命令边界，避免可重放提案 |
| 工具依赖 | 构造器注入 Repository / ToolContext | ToolContext 请求级依赖上下文 | 工具无状态、连接每轮变化；避免每轮重建 registry 的无效复杂度 |
| 两表关系 | 强行 FK / 独立表 | 独立表，无 FK | 作业是只读输入，待办是用户产物；语义关联不等于数据库约束 |
| Markdown 渲染 | 直接 innerHTML / DOM 文本节点 | 安全 DOM 渲染，链接限 http/https/mailto | 防 XSS，同时满足 P01 |
| v2 租户 | 开放注册 / 邀请码 | 个人工作区 + 邀请码 | 课程演示可控，数据按租户隔离；新用户自动复制演示待办 |
| v2 写操作 | 工具直接写库 / 提案后确认 | 所有 Agent 写操作 Proposal 落库确认；同操作批量合并 | 确认源唯一；批量延期一次确认全部执行 |
| v2 布局 | 依赖 100vh + flex | `position:fixed;inset:0` + 三行 Grid；消息区独立滚动 | 长对话不挤掉输入区；Chrome 实测 composer 固定在底部 |

## 4. 人工验证记录

| 验证 | 方式 | 结果 |
| --- | --- | --- |
| 自动化回归（v1 基线） | `python -m pytest -q` | 53 passed（历史基线） |
| 自动化回归（v2 当前） | `python -m pytest -q` | 89 passed（v1 53 + v2 36） |
| 20 例验收 | 用户按 `docs/06` 执行，截图存 `docs/evidence/` | 20/20 标记“是”；P01 已修复并复验 |
| 模型/图一致性 | 用户审阅用例图、类图、顺序图、活动/状态、ERD、架构图 | 用户确认后进入下一阶段 |
| 前端 P01 | 人工浏览器检查 + JS 语法检查 | Markdown 已渲染；本机 headless 无法启动，视觉复验由用户完成 |
| v2 工具矩阵 | `tests/test_v2_tool_matrix.py` | 14 个工具逐一验证；写工具确认前不写、确认后落库 |
| v2 浏览器实测 | Playwright + Chrome 1440×900，脚本化 LLM | 长对话 composer 固定、Markdown 生效、3 项延期合并提案并确认更新；证据 `docs/evidence/v2/` |
| v2 提醒时区 | Node + pytest | 本地 21:00 → UTC 13:00；旧提醒修正后扫描生成 2 条通知 |
| 提交可追溯 | 每个阶段 commit；最终 `main` | `c45ea00` → `c5cd128` 等 |

## 5. AI 使用边界与反思

- AI 可以快速产出模型、代码和测试，但**不能替代人工判断**：类图交叉、确认边界、consume 归属、ERD 是否加 FK 都是人工拍板的。
- AI 曾出现“为了图好看/为了按图改代码”而偏离事务安全的倾向，人工要求以可运行行为和事务边界为准，必要时反过来修正模型。
- 所有“通过”结论都对应测试命令、截图或用户验收记录；没有把 AI 生成的期望值当成真实结果。
- 已知限制：真实模型输出具有随机性；F-09（AgentLoop 体积）仍是后续可选重构项；P01 已由用户复验。
- v2 浏览器端到端测试使用脚本化 LLM（仓库不保存真实 Key）；真实 DeepSeek 的交互由用户本机 Key 验证；浏览器通知在纯 HTTP 下不可用（需 HTTPS/localhost）。
- v2 日常重启只需停/启 `python app.py`，不要重跑 `db.init --reset`；首次搭建/表结构升级才执行初始化与迁移。