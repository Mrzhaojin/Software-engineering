# StudyAgent v2 优化设计方案（评审稿·决策更新版）

> 状态：评审稿，**尚未编码/画最终类图**。
> 基线：v1 已上线（腾讯云 5003），53 条 pytest、C01–C20 验收通过；v2 保留 v1 确认安全边界与可回归证据。

## 0. 已确认的产品决策

| 编号 | 决策 |
| --- | --- |
| D1 | 接受新增更新/完成/删除任务工具，并扩充延期、提醒等工具 |
| D2 | 要做登录与多租户 |
| D3 | 提醒 P0 只做站内通知 |
| D4 | 技术选型先 SQLite + APScheduler |
| D5 | 租户形态：每个用户一个个人工作区，先不做班级/团队共享 |
| D6 | 注册方式：邀请码；不开放陌生人注册 |
| D7 | Agent 发起的创建/更新/延期/完成/删除全部走提案确认；删除二次确认 |
| D8 | 现有 5003 数据归入默认租户 + 默认账号，不重置 |

## 1. 对四个问题的直接回答

| 问题 | 结论 |
| --- | --- |
| 用户需要哪些功能？ | 从“会聊天的查询工具”升级为“能管学习任务的学习助理”：任务全生命周期、会话历史、提醒、工具透明 |
| 工具调用是否展示？ | **要**：默认“工具名+状态+耗时+结果摘要”，可展开参数/错误码；管理员才看完整 trace |
| 历史是否保存？ | **必须持久化**：会话、消息、工具轨迹、提案都落库；支持删除/清空 |
| 是否多会话？ | **要**，P0；与登录/多租户一起设计，会话必须按用户/租户隔离 |
| 提醒是否落实？ | **要**：P0 站内通知中心；浏览器通知 P1；邮件/微信 P2 |

## 2. 用户与场景

| 用户 | 诉求 | 痛点 |
| --- | --- | --- |
| 学生（普通用户） | 查作业、做计划、建任务、按时完成 | 重启丢会话；不知道 Agent 查了什么；计划看完就忘 |
| 多用户/多租户 | 每个人看到自己的会话、任务、提醒 | 不能串数据；需要登录与隔离；采用个人工作区 + 邀请码 |
| 课程评审 | 真实工具、确认边界、可追溯 | 过程不透明 |

核心闭环：登录 → 新建会话 → 查作业 → 做计划 → 确认建任务 → 设置提醒 → 完成/延期 → 下次继续。

## 3. 功能地图与优先级

| 模块 | 功能 | 优先级 |
| --- | --- | --- |
| 账号 | 注册/登录/退出、密码哈希、会话 Cookie、登录限流 | P0 |
| 租户 | 用户默认工作区、数据隔离；未来组织/班级空间 | P0/P2 |
| 会话 | 持久化历史、会话列表、新建/切换/重命名/置顶/归档/删除 | P0 |
| 会话 | 搜索、自动标题、导出 | P1 |
| 工具透明 | 每轮工具摘要、状态、耗时、错误；展开技术细节 | P0 |
| 任务 | 创建、更新、完成、重开、删除/归档、延期、备注/标签 | P0 |
| 任务 | 周/月日历、批量操作、拖拽改期 | P1 |
| 提醒 | 截止前 24h/1h、每日摘要、逾期、稍后提醒 | P0 |
| 通知 | 站内通知中心/红点；浏览器通知 | P0/P1 |
| 个性化 | 可用时间、学习偏好、可查看/清除的长期记忆 | P1 |
| 洞察 | 完成率、周统计 | P2 |

## 4. 工具设计（“尽可能多”要克制）

工具不是越多越好：工具太多会降低模型选择准确率、增加 schema 维护成本。建议按“查询 / 任务写 / 提醒 / 计划”分组，**14 个左右**，覆盖闭环。

| 分组 | 工具 | 类型 | 是否需确认 |
| --- | --- | --- | --- |
| 查询 | `get_assignments(course?, due_before?)` | 读 | 否 |
| 查询 | `get_tasks(status?, course?, priority?, due_from?, due_to?)` | 读 | 否 |
| 查询 | `get_task_detail(task_id)` | 读 | 否 |
| 查询 | `get_upcoming(days?)` | 读 | 否 |
| 查询 | `get_reminders(task_id?)` | 读 | 否 |
| 任务 | `create_task(...)` | 写 | 是（两阶段） |
| 任务 | `update_task(task_id, fields...)` | 写 | 是 |
| 任务 | `reschedule_task(task_id, new_due_at)` | 写 | 是 |
| 任务 | `complete_task(task_id)` | 写 | 是/可撤销 |
| 任务 | `reopen_task(task_id)` | 写 | 是 |
| 任务 | `archive_task(task_id)` | 写 | 是 |
| 任务 | `delete_task(task_id)` | 写 | 是（二次确认） |
| 提醒 | `set_reminder(task_id, remind_at, ...)` | 写 | 是 |
| 提醒 | `snooze_reminder(reminder_id, minutes)` | 写 | 否/轻确认 |
| 提醒 | `cancel_reminder(reminder_id)` | 写 | 是 |

建议：**Agent 发起的所有写操作统一走 Proposal**；用户在 UI 直接点击“完成/删除”可走轻确认或撤销。不要给模型直接 `DELETE` 的捷径。

## 5. 四个重点设计

### 5.1 工具调用透明化

- 摘要：`已查询课程作业 · 成功 · 120ms`、`删除任务 · 等待确认`；
- 展开：参数脱敏、结果条数/关键字段、错误码、trace_id；
- 失败：红色错误 + 重试；提案：关联确认卡片；
- 技术：`tool_calls` 表持久化；实时状态用 SSE（`tool_started/tool_finished`），降级轮询；
- 安全：不展示 Key、系统提示、SQL、完整隐私字段。

### 5.2 历史持久化 + 多会话 + 多租户

- 会话、消息、工具调用、提案全部落库；
- 所有查询强制带 `tenant_id`（必要时再加 `user_id`）；API 层做权限校验；
- 会话列表支持新建/切换/重命名/置顶/归档/删除；删除二次确认；
- 登录后只看到自己的会话；管理员能否看租户数据另定；
- 现有 v1 单用户数据迁移到“默认租户 + 默认用户”，避免丢数据。

### 5.3 登录与多租户

- 用户表、租户表、成员关系表；密码用 `werkzeug.security`/bcrypt/scrypt 哈希；
- Flask 签名 Cookie 会话 + CSRF 防护 + 登录限流；
- 推荐先做**每用户一个个人工作区**（tenant 与用户 1:1），后续再扩展班级/团队；
- 数据隔离：sessions/messages/tasks/reminders/notifications 都带 `tenant_id`；assignments 可全局只读；
- 现有 5003 的演示数据归入 legacy 租户；新用户看不到。

### 5.4 站内提醒

- `reminders` 表为真源，APScheduler 每分钟扫描；
- 规则：截止前 24h/1h、每日 08:00 摘要、逾期、稍后提醒；
- 站内 `notifications` 表 + 铃铛/红点/Toast；唯一键防重复；
- 完成后取消未发提醒；静默时段/时区/稍后提醒；
- 单进程 APScheduler；多 worker 时只让一个 scheduler 实例运行（leader lock）。

## 6. 数据模型增量

| 表 | 关键字段 | 说明 |
| --- | --- | --- |
| tenants | id, name, created_at | 个人工作区/租户 |
| users | id, username/email, password_hash, created_at | 登录账号 |
| invite_codes | code, created_by, max_uses, used_count, expires_at, disabled | 邀请码；注册时消费 |
| memberships | tenant_id, user_id, role | 成员/角色 |
| sessions | id, tenant_id, user_id, title, pinned, archived, created_at, last_message_at | 会话 |
| messages | id, session_id, role, content, created_at | 消息 |
| tool_calls | id, session_id, message_id, name, args_json, result_json, status, error_code, duration_ms | 工具轨迹 |
| proposals | id, tenant_id, session_id, status, expires_at | 持久化提案 |
| proposal_items | id, proposal_id, payload_json, consumed | 提案条目 |
| reminders | id, tenant_id, task_id, remind_at, channel, status, sent_at, snooze_until | 提醒 |
| notifications | id, tenant_id, user_id, title, body, read_at, created_at | 站内通知 |
| notification_preferences | tenant_id, user_id, quiet_hours, channels, daily_digest | 偏好 |
| tasks | 增加 tenant_id, notes, tags, completed_at；保留原字段 | 任务扩展 |

索引：`sessions(tenant_id,last_message_at)`、`messages(session_id,created_at)`、`tool_calls(session_id)`、`reminders(status,remind_at)`、`notifications(user_id,read_at)`。

## 7. API 与工具增量

| 类型 | 变更 |
| --- | --- |
| 认证 | `/api/auth/register`、`/login`、`/logout`、`/me`；Cookie + CSRF |
| 会话 | `/api/sessions` CRUD；`/api/sessions/{id}/messages` |
| 聊天 | `/api/chat` 增加会话与 tool_trace 摘要；SSE `/api/events` 可选 |
| 任务 | `/api/tasks` 查询/创建/更新/完成/重开/删除/延期 |
| 提醒 | `/api/reminders` CRUD、snooze |
| 通知 | `/api/notifications`、read/read-all |
| 工具 | 第 4 节 14 个工具；保留 v1 三个工具名 |

## 8. 架构与调度

- SQLite WAL；单进程/单 worker；数据库为 scheduler 真源；
- APScheduler 每分钟扫描 `reminders`，生成 `notifications`；启动补发；
- 多租户上下文通过认证中间件注入 Repositories；禁止手写漏 `tenant_id` 的 SQL；
- SSE 推送工具状态/通知；失败降级轮询；
- 保留 v1 `create_task` 两阶段语义；新增写工具复用 Proposal/Confirmation/consume。

## 9. 非功能与验收

| 项 | 目标 |
| --- | --- |
| 隔离 | 任意跨租户读取/修改必须 403/404；测试覆盖 |
| 历史 | 重启后会话/消息/工具轨迹可查；删除彻底 |
| 工具透明 | 100% 工具调用有摘要记录 |
| 提醒 | 站内提醒到达；不重复；完成后取消 |
| 兼容 | 原 53 条测试继续通过；C01–C20 可迁移 |
| 安全 | 确认前写入=0；删除需确认；Key 不进前端 |

## 10. 分阶段路线

| 阶段 | 内容 |
| --- | --- |
| v2.0 | 登录/租户、历史持久化、多会话、工具摘要、任务全生命周期、站内提醒 |
| v2.1 | 日历/周视图、浏览器通知、搜索、偏好 |
| v2.2 | 邮件/微信、统计洞察、组织/班级租户 |

## 11. 决策状态

已锁定：个人工作区、邀请码注册、Agent 写操作全部提案确认、删除二次确认、旧数据归默认租户/默认账号、SQLite + APScheduler、站内通知。

实现细节（设计阶段决定，无需再确认）：密码用 `werkzeug.security` 的 PBKDF2/scrypt；Flask 签名 Cookie + CSRF；邀请码单次/限次；默认租户与默认账号在迁移脚本中创建；提醒扫描每分钟一次，`reminders` 表为真源。

## 11.1 仍需在编码前定的实现选择

1. 登录标识用用户名还是邮箱（建议用户名 + 可选邮箱）；
2. 邀请码由环境变量初始化还是管理端生成（建议环境变量生成首个，再后续管理）；
3. 旧会话内存态无法恢复，只迁移已落库 tasks；报告需注明。

## 12. 明确不做（本期）

- 组织级复杂权限、SSO/LDAP；
- 邮件/微信/短信（P2）；
- 原生 App、语音、自动排课算法；
- 向量数据库/复杂 RAG（先做可查看的偏好记忆）。

## 13. 下一步

已交付 `docs/10-v2用例与类模型.md`（G1/G2 设计稿）。请先审这份用例与类模型表；确认后再生成 G3 顺序图、drawio 类图，最后编码与迁移测试。

> 不在类模型未确认前直接编码，避免类关系/多租户字段返工。
