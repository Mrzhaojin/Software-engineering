# StudyAgent v2 交互模型（G3 评审稿）

> 图源：`sequence-v2-register-login.puml`、`sequence-v2-task-write.puml`、`sequence-v2-reminder.puml`。
> draw.io 审阅件：[sequence-diagrams-v2.drawio](sequence-diagrams-v2.drawio)。
> 设计基线：[docs/10-v2用例与类模型.md](../../../docs/10-v2用例与类模型.md)。

## 1. 场景与参与对象

| 场景 | 参与对象 | 目标 |
| --- | --- | --- |
| 邀请码注册/登录 | Guest、AuthController、AuthService、UserRepository、SessionStore | 创建个人租户并建立登录会话 |
| 任务延期（代表所有写操作） | Student、ChatController、AgentLoop、LLMClient、ToolRegistry、RescheduleTaskTool、ProposalCoordinator、ProposalRepository、TaskRepository、ToolCallRepository | 提案→确认→事务写入→consume |
| 站内提醒 | APScheduler、ReminderRepository、TaskRepository、NotificationService、NotificationRepository、Student | 到期扫描、去重写通知、已读 |

## 2. 消息表（调用/创建；返回不占 M#）

### 2.1 注册/登录

| 消息 | 发送者 | 接收者 | 操作 | UC 步骤 |
| --- | --- | --- | --- | --- |
| M1 | 访客 | AuthController | `submitCredentials(invite, username, password)` | V2-UC-01 |
| M2 | AuthController | AuthService | `register(...)` | V2-UC-01 |
| M3 | AuthService | UserRepository | `validateInvite(code)` | V2-UC-01 |
| M4 | AuthService | UserRepository | `createUserAndTenant(...)` | V2-UC-01 |
| M5 | AuthService | SessionStore | `createSession(userId, tenantId)` | V2-UC-01 |
| M6 | AuthService | AuthController | 返回 `LoginResult` | V2-UC-01 |
| M7 | AuthController | 访客 | 成功/错误提示 | V2-UC-01 |

### 2.2 任务写操作（延期）

| 消息 | 发送者 | 接收者 | 操作 | 说明 |
| --- | --- | --- | --- | --- |
| M1 | 学生 | ChatController | `reschedule(taskId, newDueAt)` | 自然语言入口 |
| M2 | ChatController | AgentLoop | `runTurn(...)` | — |
| M3 | AgentLoop | LLMClient | `chat(...)` | — |
| M4 | AgentLoop | ToolRegistry | `dispatch(reschedule_task, args)` | — |
| M5 | ToolRegistry | RescheduleTaskTool | `execute(ctx,args)` | 工具模板 |
| M6 | RescheduleTaskTool | TaskRepository | `find(taskId)` | 校验任务归属 |
| M7 | AgentLoop | ToolCallRepository | `record(tool call)` | 工具透明 |
| M8 | AgentLoop | ProposalCoordinator | `propose(operation=reschedule,...)` | 写操作统一提案 |
| M9 | ProposalCoordinator | ProposalRepository | `save(proposal)` | 持久化提案 |
| M10 | AgentLoop | LLMClient | `chat(tool result + proposal)` | 生成确认提示 |
| M11 | ChatController | 学生 | 展示延期卡片 | proposal_id |
| M12 | 学生 | ChatController | 点击确认 | 唯一确认源 |
| M13 | ChatController | AgentLoop | `confirm(sessionId,pid)` | — |
| M14 | AgentLoop | ProposalCoordinator | `confirm(pid)` | — |
| M15 | ProposalCoordinator | ProposalRepository | `markConfirmed(pid)` | — |
| M16 | AgentLoop | LLMClient | `chat(confirmed payload)` | — |
| M17 | AgentLoop | ToolRegistry | `dispatch(reschedule_task, exactArgs)` | 逐字段一致 |
| M18 | ToolRegistry | RescheduleTaskTool | `execute(ctx,exactArgs)` | — |
| M19 | RescheduleTaskTool | TaskRepository | `updateDueAt(taskId,newDueAt)` | 事务 |
| M20 | RescheduleTaskTool | ProposalCoordinator | `consume(pid,index)` | 一次性消费 |
| M21 | ProposalCoordinator | ProposalRepository | `markConsumed` | — |
| M22 | AgentLoop | ToolCallRepository | `record(success)` | 工具透明 |
| M23 | AgentLoop | LLMClient | `chat(tool result)` | 最终回答 |
| M24 | ChatController | 学生 | 延期成功/新截止日 | — |

### 2.3 站内提醒

| 消息 | 发送者 | 接收者 | 操作 |
| --- | --- | --- | --- |
| M1 | APScheduler | ReminderRepository | `findDue(now, pending)` |
| M2 | APScheduler | TaskRepository | `getTask(taskId)` |
| M3 | APScheduler | ReminderRepository | `cancel(reminderId)`（任务完成时） |
| M4 | APScheduler | NotificationService | `createNotification(reminder)` |
| M5 | NotificationService | NotificationRepository | `insertUnique(notification)` |
| M6 | APScheduler | ReminderRepository | `markSent(reminderId)` |
| M7 | 学生 | NotificationService | `listUnread(...)` |
| M8 | NotificationService | NotificationRepository | `listUnread(...)` |
| M9 | NotificationService | 学生 | 未读通知/红点 |
| M10 | 学生 | NotificationService | `markRead(notificationId)` |
| M11 | NotificationService | NotificationRepository | `updateReadAt(...)` |

## 3. 操作回写（VOPC）

| 消息 | 接收类 | 操作 | 回写状态 |
| --- | --- | --- | --- |
| M2/M13 | AuthService/AgentLoop | register/confirm | 已写入类模型 |
| M4/M8 | ToolRegistry/ProposalCoordinator | dispatch/propose | 已写入类模型 |
| M6/M19 | TaskRepository | find/updateDueAt | 已写入类模型 |
| M7/M22 | ToolCallRepository | record | 已写入类模型 |
| M9/M15/M21 | ProposalRepository | save/markConfirmed/markConsumed | 已写入类模型 |
| M5/M8/M11 | NotificationRepository | insert/list/updateRead | 已写入类模型 |

## 4. 自检

- 每条写操作都有 Proposal 与确认，删除二次确认：通过；
- 认证/租户隔离横切约束在 AuthService/TenantContext/Repository 中体现，图中不画成用户目标：通过；
- 工具轨迹在 AgentLoop 记录，UI 展示摘要：通过；
- 提醒扫描有去重/完成后取消/已读：通过；
- 图源未渲染；drawio 为审阅视图，省略激活条/复杂 alt：已声明。
