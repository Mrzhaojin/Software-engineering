# StudyAgent 类模型（G2，目标设计）

> 输入：`uml/01-use-case/`、`docs/04-需求规格说明.md`、重构后代码与 53 条测试。
> 定位：**目标设计**，不是对当前代码的粉饰；类清单标注“现有 / 重构 / 新增”。
> 图源：`class-diagram.puml`（语义源）+ `class-diagram.drawio`（审阅件）。

## 1. 范围与来源

类模型覆盖两类目标：①学生查询/计划/创建待办的业务对象；②支撑 Agent 循环、工具、模型、数据访问和确认状态的技术对象。

**设计基线**：保留工具契约、SQLite 表结构、确认协议和测试行为；通过接口/委派重构内部结构，不改变外部 API。核心类已在 G6 后落地：Repository、Tool 类、ToolRegistry、ProposalCoordinator。

## 2. 类清单（B-C-E）

| ID | 类 | B-C-E | 包/层 | 持久 | 状态 | 职责 |
| --- | --- | --- | --- | --- | --- | --- |
| C-01 | ChatController | Boundary | ui | 否 | 现有 | Flask 路由：聊天、确认、拒绝、执行；确认/拒绝委托 AgentLoop，不直接依赖 store |
| C-02 | AgentLoop | Control | agent | 否 | 重构 | 编排一轮对话；对控制器暴露 confirm/reject，内部委派 ProposalCoordinator |
| C-03 | ToolRegistry | Control | agent | 否 | 新增 | 注册/解析/分发 Tool，替代 `TOOL_FUNCS` 字典 |
| C-04 | ProposalCoordinator | Control | agent | 否 | 新增 | 把 `CONFIRMATION_REQUIRED` 的工具调用登记为 proposal |
| C-05 | ConfirmationStore | Control | confirmation | 否（内存） | 重构 | 按会话保存 proposal、TTL、确认/拒绝/消费 |
| C-06 | LLMClient | Control | llm | 否 | 现有 | 模型调用契约：messages + tools → AssistantMessage |
| C-07 | OpenAICompatibleLLM | Control | llm | 否 | 现有 | OpenAI 兼容 HTTP 适配器（默认 DeepSeek） |
| C-08 | Tool | Control | tools | 否 | 新增 | 工具契约：name + execute(ctx,args) → ToolResult |
| C-09 | AbstractTool | Control | tools | 否 | 新增 | 模板方法：校验 → 执行 → 统一信封/异常 |
| C-10 | GetAssignmentsTool | Control | tools | 否 | 新增 | 查询作业，调用 AssignmentRepository |
| C-11 | GetTasksTool | Control | tools | 否 | 新增 | 查询待办，调用 TaskRepository |
| C-12 | CreateTaskTool | Control | tools | 否 | 新增 | 确认后写入待办，调用 TaskRepository/ConfirmationStore |
| C-13 | AssignmentRepository | Control | data | 否 | 新增 | 作业查询接口 |
| C-14 | TaskRepository | Control | data | 否 | 新增 | 待办 list/findDuplicate/insert 接口 |
| C-15 | SqliteAssignmentRepository | Control | data | 否 | 新增 | SQLite 实现 C-13 |
| C-16 | SqliteTaskRepository | Control | data | 否 | 新增 | SQLite 实现 C-14 |
| C-17 | Assignment | Entity | domain | 是 | 新增（映射表） | 作业实体，映射 `assignments` |
| C-18 | Task | Entity | domain | 是 | 新增（映射表） | 待办实体，映射 `tasks` |
| C-19 | Proposal | Entity | confirmation | 否 | 重构 | 提案头：id、会话、状态、TTL、条目 |
| C-20 | ProposalItem | Entity | confirmation | 否 | 重构 | 单个待创建条目及消费状态 |

**支撑类（不放进核心类图，见第 9 节）**：`ToolContext`、`SessionStore`、`Session`、`ExecutionLogger`、`JsonlExecutionLogger`、`Database`、`ToolResult`/`ToolError`、`AssistantMessage`/`ToolCall`、`AgentTurnResult`/`ToolCallTrace`。

## 3. 属性（关键）

| 类 | 属性 | 类型 | 说明 |
| --- | --- | --- | --- |
| ChatController | sessionId / message | String | 从请求读取，校验非空/长度 |
| AgentLoop | llm / tools / proposals / maxSteps | LLMClient / ToolRegistry / ProposalCoordinator / int | 构造注入；maxSteps 默认 8 |
| ToolRegistry | tools | Map<String, Tool> | 按工具名注册 |
| ProposalCoordinator | store | ConfirmationStore | 只负责登记/查看提案 |
| ConfirmationStore | proposals / ttlSeconds | Map<String, Proposal> / int | TTL 默认 600 秒 |
| Tool | name | String | 只读工具名 |
| AbstractTool | (无状态) | — | 子类从 ToolContext 取运行时依赖 |
| ToolContext | assignmentRepo / taskRepo / confirmations | Repository / ConfirmationStore | 请求级依赖上下文；工具不持有连接 |
| GetAssignmentsTool | (无状态) | — | 通过 ctx.assignmentRepo 查询 |
| GetTasksTool / CreateTaskTool | (无状态) | — | 通过 ctx.taskRepo / ctx.confirmations 操作 |
| ConfirmationStore / Proposal | proposalId / sessionId / status / expiresAt / items | String / String / ProposalStatus / Instant / List<ProposalItem> | 状态表见 §7 |
| ProposalItem | payload / consumed / consumedAt | TaskDraft / boolean / Instant | 一次性消费 |
| Assignment | assignmentId / course / title / description / dueAt / status | int / String / String / String / Date / AssignmentStatus | 映射 `assignments` |
| Task | taskId / title / course / dueAt / priority / status / createdAt | int / String / String / Date / Priority / TaskStatus / Instant | 映射 `tasks` |

## 4. 操作（关键）

| 类 | 操作 | 返回 | 来源 |
| --- | --- | --- | --- |
| ChatController | `+ chat(sessionId, message)` | AgentTurnResult | UC-01～04 入口 |
| ChatController | `+ confirm(sessionId, proposalId)` / `+ reject(...)` | AgentTurnResult | UC-04/A1 |
| AgentLoop | `+ runTurn(...)` / `+ confirm(...)` / `+ reject(...)` | AgentTurnResult（runTurn）/ Proposal（confirm/reject） | 全部用例 |
| AgentLoop | `- executeToolCall(call, ctx)` | ToolResult | P3-F06 |
| ToolRegistry | `+ register(tool)` / `+ dispatch(name,args,ctx)` | void / ToolResult | P3-F06 |
| ProposalCoordinator | `+ registerFromToolCall(sessionId,args)` / `+ confirm(...)` / `+ reject(...)` | Proposal | UC-04 提案/确认/拒绝 |
| ConfirmationStore | `+ propose/confirm/reject/findConfirmed/consume/get` | Proposal / ToolResult | UC-04 |
| Tool | `+ execute(ctx,args)` | ToolResult | P3-F02/03/05 |
| AbstractTool | `+ execute(ctx,args)` / `#validate` / `#run` | ToolResult | 模板方法 |
| AssignmentRepository | `+ find(course?, dueBefore?)` | List<Assignment> | UC-01 |
| TaskRepository | `+ list(status?,course?)` / `+ findDuplicate(...)` / `+ insert(...)` | List<Task> / Task? / Task | UC-02/04 |

## 5. 关系（R-01～R-20）

| ID | 源端（多重性） | 关系 | 目标端（多重性） | 判定依据 |
| --- | --- | --- | --- | --- |
| R-01 | ChatController 1 | 关联 | AgentLoop 1 | 控制器只持有编排器；确认/拒绝经 AgentLoop 委派 |
| R-02 | AgentLoop 1 | 关联 | LLMClient 1 | 构造注入模型策略 |
| R-03 | AgentLoop 1 | 关联 | ToolRegistry 1 | 构造注入工具注册表 |
| R-04 | AgentLoop 1 | 关联 | ProposalCoordinator 1 | 提案登记委派 |
| R-05 | ProposalCoordinator 1 | 关联 | ConfirmationStore 1 | 只通过 store 建/查提案 |
| R-06 | ConfirmationStore 1 | 组合 | Proposal 0..* | store 创建并拥有提案；store 亡则提案亡 |
| R-07 | Proposal 1 | 组合 | ProposalItem 1..* | 条目随提案生命周期 |
| R-08 | ToolRegistry 1 | 聚合 | Tool 0..* | 工具可独立创建后注册 |
| R-09 | AbstractTool | 实现 | Tool | 抽象工具实现工具契约 |
| R-10 | GetAssignmentsTool | 泛化 | AbstractTool | is-a 抽象工具 |
| R-11 | GetTasksTool | 泛化 | AbstractTool | 同上 |
| R-12 | CreateTaskTool | 泛化 | AbstractTool | 同上 |
| R-13 | OpenAICompatibleLLM | 实现 | LLMClient | 适配器实现模型契约 |
| R-14 | GetAssignmentsTool 1 | 依赖 | AssignmentRepository 1 | 运行时经 ToolContext 取用（非构造注入），查询作业 |
| R-15 | GetTasksTool 1 | 依赖 | TaskRepository 1 | 运行时经 ToolContext 取用，查询待办 |
| R-16 | CreateTaskTool 1 | 依赖 | TaskRepository 1 | 运行时经 ToolContext 取用，查重/写入 |
| R-17 | SqliteAssignmentRepository | 实现 | AssignmentRepository | SQLite 适配 |
| R-18 | SqliteTaskRepository | 实现 | TaskRepository | SQLite 适配 |
| R-19 | AssignmentRepository 1 | 依赖 | Assignment 0..* | 查询返回实体 |
| R-20 | TaskRepository 1 | 依赖 | Task 0..* | 查询/写入实体 |

> 关系口径：设计阶段“字段引用”用关联；“参数/返回值/一次性消息”用依赖。`ConfirmationStore`/`ToolRegistry` 用组合/聚合区分生命周期，避免把 has-a 都画成关联。
> `ToolContext` 是支撑类（不放进核心 20 类图），承载请求级 Repository/ConfirmationStore；工具对 Repository 的依赖通过它满足，因此 R-14～R-16 记为依赖而非构造注入关联。

## 6. 设计模式落点

| 模式/结构 | 类 | 为什么 | 成本控制 |
| --- | --- | --- | --- |
| Strategy + Adapter | LLMClient / OpenAICompatibleLLM | 换模型/测试替身不改 AgentLoop | 只保留一个接口，不建 AbstractFactory |
| Repository | AssignmentRepository / TaskRepository + SQLite 实现 | 把 SQL 从工具剥离，工具可单测 | 两个专用接口，不做通用 BaseRepository |
| Command + Registry | Tool / AbstractTool / 三工具 / ToolRegistry | 新增工具不改 loop；统一分发 | 三工具类，不引入命令队列/撤销 |
| Template Method | AbstractTool.execute() | 统一校验、信封、异常 | 只抽一层，不搞多层继承 |
| Controller | ChatController / AgentLoop | 边界与用例编排分离 | 不额外造 Facade |
| **不用 State 类层次** | Proposal | 5 个状态用状态表+守卫更简单 | 避免 5 个状态类与上下文耦合 |
| **不用 Observer/Singleton** | — | 单日志消费者、单进程 | 构造注入替代全局单例 |

## 7. 枚举与状态码

| 枚举 | 取值 | 使用处 |
| --- | --- | --- |
| AssignmentStatus | pending, submitted | Assignment、assignments.status |
| TaskStatus | todo, doing, done | Task、tasks.status |
| Priority | high, medium, low | Task、tasks.priority |
| ProposalStatus | proposed, confirmed, consumed, rejected, expired, superseded | Proposal |
| ToolErrorCode | INVALID_ARGUMENT, CONFIRMATION_REQUIRED, CONFIRMATION_MISMATCH, CONFIRMATION_EXPIRED, DB_BUSY, DB_ERROR, TIMEOUT, INTERNAL_ERROR | ToolResult.error |

## 8. 持久类与后续 ERD

| 类 | 表 | 主键 | 说明 |
| --- | --- | --- | --- |
| Assignment | assignments | assignment_id | 作业只读数据 |
| Task | tasks | task_id | 用户待办，唯一索引 `(title, course, due_at)` |

`Proposal`/`ProposalItem`/`Session` 是内存对象，不建表；`Proposal` 的 TTL/状态不持久化，重启丢失。

## 9. 支撑类与 VOPC

| 类 | 职责 | 为何不放进核心图 |
| --- | --- | --- |
| ToolContext | sessionId + ConfirmationStore + today | 参数对象，避免工具依赖全局 |
| SessionStore / Session | 会话历史，最近 60 条 | 支撑上下文，非核心协作 |
| ExecutionLogger / JsonlExecutionLogger | JSONL 执行日志 | 横切关注点 |
| Database | 连接/事务 | 仓储实现细节 |
| ToolResult / ToolError | 统一信封/错误 | 值对象 |
| AssistantMessage / ToolCall | LLM 返回结构 | 传输对象 |
| AgentTurnResult / ToolCallTrace | 一轮结果/轨迹 | 传输对象 |

VOPC（对象/消息回写）在 G3 顺序图完成后执行；本类图的操作为初版，G3 若出现新消息需回写 `class-model.md` 并更新类图。

## 10. 假设与自检

- ASM-01～05 沿用 G0；TBD-01（20 例未跑）不影响类结构，但影响“已验证”结论。
- 自检：类覆盖 4 个用例的 B-C-E；每条关系有判定路径；关联端多重性完整；接口/实现方向正确；持久类与表一致；未把 State/Observer/Singleton 硬塞进设计。
- 布局：按“控制器→编排→工具/LLM/确认→仓储→实体”树形分层，draw.io 版用独立端口和绕行路径避免连线交叉。
- 未完成：G3 顺序图、G4 活动/状态、G5 ERD；本文件不声称这些已完成。
