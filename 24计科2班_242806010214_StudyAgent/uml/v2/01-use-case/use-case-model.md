# StudyAgent v2 用例模型

> 图源：[use-case-diagram.puml](use-case-diagram.puml)（语义源）｜[use-case-diagram.drawio](use-case-diagram.drawio)（draw.io 审阅件）
> 详细设计：[docs/10-v2用例与类模型.md](../../../docs/10-v2用例与类模型.md)

## 1. 系统边界

StudyAgent v2：邀请码注册登录、个人工作区、多会话、任务全生命周期、提案确认、站内提醒、工具调用透明。

## 2. 参与者

| 编号 | 参与者 | 说明 |
| --- | --- | --- |
| ACT-V2-01 | 访客 | 未登录，只能注册/登录 |
| ACT-V2-02 | 学生用户 | 登录后使用个人工作区 |
| ACT-V2-03 | 邀请人/管理员 | 生成/停用邀请码 |
| ACT-V2-04 | 系统调度器 | APScheduler 扫描提醒并生成通知 |

## 3. 用例目录

| 编号 | 用例 | 参与者 | 关系 |
| --- | --- | --- | --- |
| V2-UC-01 | 邀请码注册/登录 | 访客 | 创建个人租户 |
| V2-UC-02 | 管理邀请码 | 邀请人/管理员 | — |
| V2-UC-03 | 会话管理 | 学生 | — |
| V2-UC-04 | 查询作业/任务 | 学生 | — |
| V2-UC-05 | 任务全生命周期 | 学生 | include V2-UC-06 |
| V2-UC-06 | 提案确认 | 学生 | 被 V2-UC-05 include |
| V2-UC-07 | 提醒与通知 | 学生/调度器 | — |
| V2-UC-08 | 工具调用透明与历史 | 学生 | — |

## 4. 结构化关系

- `V2-UC-05` include `V2-UC-06`：任务创建/更新/延期/完成/重开/归档/删除都必须先提案确认；
- 删除为二次确认；
- 邀请码注册由管理员生成/停用，访客消费；
- **横切约束**：所有登录后用例都受租户隔离/权限校验，不单独画成用户目标用例。

## 5. 追踪

| 用例 | 对应功能/工具 |
| --- | --- |
| V2-UC-01 | AuthService、InviteCode、User/Tenant |
| V2-UC-02 | InviteCodeRepository、管理员 UI |
| V2-UC-03 | ChatSession/Message、SessionRepository |
| V2-UC-04 | get_assignments/get_tasks/get_task_detail/get_upcoming |
| V2-UC-05 | create/update/reschedule/complete/reopen/archive/delete_task |
| V2-UC-06 | Proposal/ProposalItem/ProposalCoordinator |
| V2-UC-07 | Reminder、ReminderScheduler、Notification |
| V2-UC-08 | ToolCallRepository、工具摘要 UI |

## 6. 说明

- 图是 v2 设计评审件，不代表已编码；
- 用例 `V2-UC-08` 是产品功能，不是技术日志页面；
- 租户隔离/鉴权作为横切约束，避免把安全机制误画成用户目标。
