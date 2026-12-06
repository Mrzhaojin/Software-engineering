# StudyAgent 交互模型（G3）

> 输入：G1 用例规格、G2 类模型 ｜ 图源：`sequence-UC-03.puml`、`sequence-UC-04.puml`、`sequence-UC-04-A1.puml`、`communication-UC-04-A1.puml`。
> 场景：UC-03 基本流、UC-04 基本流（提案→确认→写入）、UC-04-A1 拒绝扩展流。

## 1. 语境与场景

| 图 | 用例/场景 | 前置 | 后置 |
| --- | --- | --- | --- |
| `sequence-UC-03.puml` | UC-03 生成学习计划，基本流 | 学生给出课程/时间约束 | 返回计划与来源；不写库 |
| `sequence-UC-04.puml` | UC-04 创建待办，基本流 | 学生明确要求创建；待创建项可规范化 | 确认后新增 `tasks` 行；未确认不写 |
| `sequence-UC-04-A1.puml` | UC-04.A1 拒绝提案 | 存在 proposed 提案 | 提案 rejected；数据库不变 |
| `communication-UC-04-A1.puml` | 与 A1 同场景 | 同上 | 同上；编号 1..8 表达通信顺序 |

## 2. 参与对象与类映射（B-C-E）

| 生命线/对象 | 类 | 构造型 | 生命周期 |
| --- | --- | --- | --- |
| 学生 | ACT-01 | 参与者 | 交互前已存在 |
| `:ChatController` | ChatController | `<<boundary>>` | 交互前已存在 |
| `:AgentLoop` | AgentLoop | `<<control>>` | 交互前已存在 |
| `:LLMClient` | LLMClient | `<<control>>`/接口 | 交互前已存在 |
| `:ToolRegistry` | ToolRegistry | `<<control>>` | 交互前已存在 |
| `:GetAssignmentsTool` / `:GetTasksTool` / `:CreateTaskTool` | 三工具类 | `<<control>>` | 交互前已存在（注册在 registry） |
| `:AssignmentRepository` / `:TaskRepository` | 仓储接口 | `<<control>>` | 交互前已存在 |
| `:ProposalCoordinator` | ProposalCoordinator | `<<control>>` | 交互前已存在 |
| `:ConfirmationStore` | ConfirmationStore | `<<control>>` | 交互前已存在 |
| `:Proposal` | Proposal | `<<entity>>` | M8 时创建 |

## 3. 消息表（只列调用/创建；返回不占 M#）

### 3.1 UC-03 基本流

| 消息 | 发送者 | 接收者 | 操作 | 返回 | UC 步骤 |
| --- | --- | --- | --- | --- | --- |
| M1 | 学生 | `:ChatController` | `submitPlanRequest(course, hours)` | — | UC-03.1 |
| M2 | `:ChatController` | `:AgentLoop` | `runTurn(sessionId, message)` | AgentTurnResult | UC-03.1 |
| M3 | `:AgentLoop` | `:LLMClient` | `chat(messages, tools)` | `tool_calls` | UC-03.2 |
| M4 | `:AgentLoop` | `:ToolRegistry` | `dispatch("get_assignments", args)` | ToolResult | UC-03.2 |
| M5 | `:ToolRegistry` | `:GetAssignmentsTool` | `execute(ctx, args)` | ToolResult | UC-03.2 |
| M6 | `:GetAssignmentsTool` | `:AssignmentRepository` | `find(course, dueBefore)` | `List<Assignment>` | UC-03.2 |
| M7 | `:AgentLoop` | `:ToolRegistry` | `dispatch("get_tasks", args)` | ToolResult | UC-03.3 |
| M8 | `:ToolRegistry` | `:GetTasksTool` | `execute(ctx, args)` | ToolResult | UC-03.3 |
| M9 | `:GetTasksTool` | `:TaskRepository` | `list(status, course)` | `List<Task>` | UC-03.3 |
| M10 | `:AgentLoop` | `:LLMClient` | `chat(messages + tool results)` | 计划文本 | UC-03.5 |

返回：`:LLMClient → :AgentLoop`（tool_calls/plan）、`:AgentLoop → :ChatController`（AgentTurnResult）、`:ChatController → 学生`（计划+来源）。

### 3.2 UC-04 基本流

| 消息 | 发送者 | 接收者 | 操作 | 返回 | UC 步骤 |
| --- | --- | --- | --- | --- | --- |
| M1 | 学生 | `:ChatController` | `requestCreate(message)` | — | UC-04.1 |
| M2 | `:ChatController` | `:AgentLoop` | `runTurn(sessionId, message)` | AgentTurnResult | UC-04.1 |
| M3 | `:AgentLoop` | `:LLMClient` | `chat(messages, tools)` | `tool_calls` | UC-04.2 |
| M4 | `:AgentLoop` | `:ToolRegistry` | `dispatch("create_task", args)` | ToolResult | UC-04.3 |
| M5 | `:ToolRegistry` | `:CreateTaskTool` | `execute(ctx, args)` | ToolResult | UC-04.3 |
| M6 | `:CreateTaskTool` | `:TaskRepository` | `findDuplicate(title, course, dueAt)` | `Task?` | UC-04.3/A3 |
| M7 | `:AgentLoop` | `:ProposalCoordinator` | `registerFromToolCall(sessionId, args)` | Proposal | UC-04.4 |
| M8 | `:ProposalCoordinator` | `:ConfirmationStore` | `propose(sessionId, [args])` | Proposal | UC-04.4 |
| M9 | `:AgentLoop` | `:LLMClient` | `chat(tool result + proposal)` | 请确认文本 | UC-04.5 |
| M10 | 学生 | `:ChatController` | `confirm(proposalId)` | — | UC-04.6 |
| M11 | `:ChatController` | `:AgentLoop` | `confirm(sessionId, proposalId)` | AgentTurnResult | UC-04.6 |
| M12 | `:AgentLoop` | `:ProposalCoordinator` | `confirm(sessionId, proposalId)` | Proposal | UC-04.7 |
| M13 | `:ProposalCoordinator` | `:ConfirmationStore` | `confirm(sessionId, proposalId)` | status=confirmed | UC-04.7 |
| M14 | `:AgentLoop` | `:LLMClient` | `chat(confirmed items)` | `tool_calls` | UC-04.8 |
| M15 | `:AgentLoop` | `:ToolRegistry` | `dispatch("create_task", exact args)` | ToolResult | UC-04.8 |
| M16 | `:ToolRegistry` | `:CreateTaskTool` | `execute(ctx, exact args)` | ToolResult | UC-04.8 |
| M17 | `:CreateTaskTool` | `:TaskRepository` | `findDuplicate(...)` | `Task?` | UC-04.8 |
| M18 | `:CreateTaskTool` | `:TaskRepository` | `insert(draft)` | Task | UC-04.9 |
| M19 | `:CreateTaskTool` | `:ConfirmationStore` | `consume(proposalId, index)` | — | UC-04.9 |
| M20 | `:AgentLoop` | `:LLMClient` | `chat(tool result)` | final reply | UC-04.10 |

返回：`:LLMClient → :AgentLoop`、`:AgentLoop → :ChatController`、`:ChatController → 学生`（卡片/task_id）。`M6` 命中已有任务时走 UC-04.A3，不进入 M7；`M15–M18` 内容不一致/过期分别抛 `CONFIRMATION_MISMATCH`/`CONFIRMATION_EXPIRED`，不写库。M19 在工具内插入成功后执行，保证“写入 + 消费”同一命令边界。

### 3.3 UC-04-A1 拒绝（扩展流）

| 消息 | 发送者 | 接收者 | 操作 | 返回 | UC 步骤 |
| --- | --- | --- | --- | --- | --- |
| M1 | 学生 | `:ChatController` | `reject(proposalId)` | — | UC-04.A1 |
| M2 | `:ChatController` | `:AgentLoop` | `reject(sessionId, proposalId)` | AgentTurnResult | UC-04.A1 |
| M3 | `:AgentLoop` | `:ProposalCoordinator` | `reject(sessionId, proposalId)` | Proposal | UC-04.A1 |
| M4 | `:ProposalCoordinator` | `:ConfirmationStore` | `reject(sessionId, proposalId)` | status=rejected | UC-04.A1 |

返回：Store→Coordinator→AgentLoop→ChatController→学生；数据库不变。

## 4. 操作回写与 VOPC

| 消息 | 接收类 | 操作 | 状态 |
| --- | --- | --- | --- |
| M2 | AgentLoop | `runTurn(...)` | 已在类模型 |
| M3/M10/M14/M20 | LLMClient | `chat(...)` | 已在类模型 |
| M4/M7/M15 | ToolRegistry | `dispatch(...)` | 已在类模型 |
| M5/M8/M16 | 对应 Tool | `execute(...)` | 已在类模型 |
| M6/M9/M17/M18 | Assignment/TaskRepository | `find/list/findDuplicate/insert` | 已在类模型 |
| M7/M12 | ProposalCoordinator | `registerFromToolCall/confirm` | 已在类模型 |
| M19 | CreateTaskTool | `consume`（经 ConfirmationStore） | 与类模型 C-12 一致 |
| M8/M13 | ConfirmationStore | `propose/confirm` | 已在类模型 |
| M10/M11 | ChatController | `confirm(...)` | 已在类模型 |
| M1/M2（A1） | ChatController | `reject(...)` | 已在类模型 |
| M3/M4（A1） | ProposalCoordinator/ConfirmationStore | `reject(...)` | 已在类模型 |

## 5. 顺序图与通信图对照

`communication-UC-04-A1.puml` 与 `sequence-UC-04-A1.puml` 使用同一 5 个对象、同一 8 条消息（4 次调用 + 4 次返回），仅表达形式不同：顺序图用生命线与时间轴，通信图用对象、链和编号 1..8。通信图没有生命线/激活条，编号表示通信顺序。

> 口径统一：`consume` 属于 `CreateTaskTool` 的写入命令，不再由 AgentLoop 或 ProposalCoordinator 发起；这是类模型 C-12 与事务原子性的共同结论。

## 6. 自检与未决

- 每个生命线对应 G2 类或 ACT-01，无“系统/数据库”黑盒：通过。
- UC-03/UC-04 每条基本流步骤至少一条调用消息；消息可回溯 UC 步骤：通过。
- 拒绝扩展流单独成图，并用通信图等价校验：通过。
- `M6` 重复、`M15–M18` 过期/不一致未单独成图，已在表中给出分支与错误码；如评审要求，再补 A2/A3 图（TBD）。
- PlantUML 源已生成，本机未渲染；draw.io 审阅件覆盖 UC-03/UC-04 主场景、A1 拒绝与 A1 通信图。
- 已知限制：TBD-01 真实模型 20 例未跑；顺序图不代表模型实际行为已验证。
