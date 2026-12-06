# StudyAgent 行为模型（G4）

> 输入：G1 用例规格、G2 类模型、G3 顺序图 ｜ 产物：`activity-agent-loop.puml`、`activity-UC-04-create.puml`、`state-Proposal.puml` + draw.io 审阅件。
> 边界：活动图表达流程；状态机只表达单个 `Proposal` 对象的生命周期，不混用。

## 1. 语境

| 图 | 语境 | 关联用例/类 | 前置 | 后置 |
| --- | --- | --- | --- | --- |
| activity-agent-loop | 操作 `AgentLoop.runTurn` | UC-01～04 | 会话/工具/模型可用 | 返回 reply 或 MAX_STEPS；写库只经确认 |
| activity-UC-04-create | 用例 UC-04 创建待办 | UC-04 | 学生明确要求创建 | 成功新增 tasks；拒绝/重复/过期不写 |
| state-Proposal | 类 `Proposal` 生命周期 | ConfirmationStore、UC-04 | `propose(items)` 创建 | 终态：Consumed/Rejected/Expired/Superseded |

## 2. 活动图：AgentLoop.runTurn 工具循环

### 2.1 动作

| 动作 | 名称 | 泳道/归属 | 来源 |
| --- | --- | --- | --- |
| A1 | 构建 system prompt 与会话历史 | AgentLoop | G3 M2/M3 |
| A2 | 调用 LLMClient.chat | AgentLoop | M3 |
| A3 | 逐个解析 tool_call | AgentLoop | M4/M7 |
| A4 | ToolRegistry.dispatch | AgentLoop | M4/M7 |
| A5 | 生成 INVALID_ARGUMENT | ToolRegistry/Tool | 参数/未知工具 |
| A6 | Tool.execute | Tool | M5/M8 |
| A7 | ProposalCoordinator 登记 proposal | AgentLoop | M7（UC-04） |
| A8 | 返回 CONFIRMATION_REQUIRED（不写库） | Tool/AgentLoop | UC-04.4 |
| A9 | 执行查询 / 确认后写入 | Tool/Repository | UC-01/02/04 |
| A10 | 追加 tool result、日志、步数+1 | AgentLoop | P3-F08 |
| A11 | 再次调用 LLM | AgentLoop | 循环 |
| A12 | 返回 MAX_STEPS | AgentLoop | 8 步上限 |
| A13 | 返回最终 content | AgentLoop | 无 tool_calls |

### 2.2 判断

| 判断 | 守卫 | 是 | 否 | 来源 |
| --- | --- | --- | --- | --- |
| G1 有 tool_calls 且步数<max | `tool_calls 非空 && step < 8` | 进入 A3 | 结束循环，判断 G4 | 循环 |
| G2 工具存在且参数合法 | `tool in registry && args valid` | A6 | A5 | ToolRegistry |
| G3 create_task 且未确认 | `name=create_task && 无 confirmed proposal` | A7/A8 | A9 | ConfirmationStore |
| G4 仍存在 tool_calls | `tool_calls 非空 && step >= max` | A12 | A13 | 步数上限 |

后置：成功时返回自然语言结果；工具错误/上限时明确错误，不写库（除已确认 create_task）。

## 3. 活动图：UC-04 创建待办

### 3.1 泳道与动作

| 动作 | 名称 | 泳道 | UC 步骤 |
| --- | --- | --- | --- |
| A1 | 明确要求创建待办 | 学生 | UC-04.1 |
| A2 | 调用 AgentLoop.runTurn | ChatController | UC-04.1 |
| A3 | 整理四个字段 | AgentLoop | UC-04.2 |
| A4 | dispatch(create_task) | AgentLoop | UC-04.3 |
| A5 | 校验参数并 findDuplicate | CreateTaskTool | UC-04.3/A3 |
| A6/A7 | 返回 duplicate → 转告已存在 | CreateTaskTool/ChatController | UC-04.A3 |
| A9 | 返回 CONFIRMATION_REQUIRED（未写库） | CreateTaskTool | UC-04.4 |
| A10/A11 | 登记并保存 proposal | AgentLoop/ConfirmationStore | UC-04.4 |
| A12 | 查看计划卡片 | 学生 | UC-04.5 |
| A13 | reject → rejected | ConfirmationStore | UC-04.A1 |
| A15 | 再次 dispatch 精确参数 | AgentLoop | UC-04.8 |
| A16/A17 | 校验匹配/TTL，失败返回 MISMATCH/EXPIRED | CreateTaskTool | UC-04.A2/A6 |
| A19/A20 | insert + 返回 task_id | TaskRepository/CreateTaskTool | UC-04.9 |
| A21 | consume 条目（插入成功后） | CreateTaskTool/ConfirmationStore | UC-04.9 |
| A22/A23 | 返回真实 task_id → 结束 | ChatController/学生 | UC-04.10 |

### 3.2 判断

| 判断 | 守卫 | 是 | 否 | 来源 |
| --- | --- | --- | --- | --- |
| G1 命中重复? | `findDuplicate != null` | A6/A7/A8 结束 | A9 | UC-04.A3 |
| G2 用户确认? | 用户点击确认/明确确认语 | A15 写入 | A13/A14 拒绝，不写 | UC-04.6/A1 |
| G3 不一致或过期? | `payload != proposal item || now>=expiresAt` | A17/A18 结束 | A19 写入 | UC-04.A2/A6 |

后置：成功存在 tasks 行且 proposal 条目 consumed；拒绝/重复/过期无 DB 变更。

## 4. 状态机：Proposal 生命周期

### 4.1 状态

| 编号 | 状态 | 类型 | 进入条件 | 出口 |
| --- | --- | --- | --- | --- |
| S1 | Proposed | 简单 | propose(items) 创建 | confirm/reject/after(TTL)/propose(new) |
| S2 | Confirmed | 简单 | 用户确认且未过期 | consume/reject/after(TTL)/propose(new) |
| S3 | Consumed | 终态 | 全部条目 consumed | — |
| S4 | Rejected | 终态 | 用户拒绝 | — |
| S5 | Expired | 终态 | TTL 到期 | — |
| S6 | Superseded | 终态 | 同会话新 propose | — |

### 4.2 事件

| 编号 | 事件 | 类型 | 参数 | 来源 |
| --- | --- | --- | --- | --- |
| E1 | propose | 调用 | items | M8/A11 |
| E2 | confirm | 调用 | sessionId, proposalId | M13/A? |
| E3 | reject | 调用 | sessionId, proposalId | A1/M4 |
| E4 | consume | 调用 | proposalId, index | M19 |
| E5 | after(TTL) | 时间 | — | TTL 600 秒 |
| E6 | propose(new) | 调用 | items | 新计划覆盖旧提案 |

### 4.3 转移

| 源 | 事件 | 监护 | 效果 | 目标 | 来源 |
| --- | --- | --- | --- | --- | --- |
| 初态 | propose | — | 生成 proposalId、TTL | Proposed | UC-04.4 |
| Proposed | confirm | `[now < expiresAt]` | 记录 confirmedAt | Confirmed | UC-04.6/7 |
| Proposed | reject | — | 记录 rejectedAt | Rejected | UC-04.A1 |
| Proposed | after(TTL) | — | 标记过期 | Expired | TTL |
| Proposed | propose(new) | `[同会话]` | 旧提案作废 | Superseded | UC-03.A3 |
| Confirmed | consume | `[全部条目 consumed]` | 标记 consumed | Consumed | UC-04.9 |
| Confirmed | consume | `[仍有未消费条目]` | 标记条目 | Confirmed（内部转换） | UC-04.9 |
| Confirmed | reject | `[尚未写入]` | 记录 rejectedAt | Rejected | UI 拒绝 |
| Confirmed | after(TTL) | `[未全部消费]` | 标记过期 | Expired | TTL |
| Confirmed | propose(new) | `[同会话]` | 旧提案作废 | Superseded | 新计划 |
| Rejected/Expired/Consumed/Superseded | — | — | — | 终态 | — |

### 4.4 良构检查

- 初态唯一；所有状态从初态可达；四个终态均可达；非终态均有出口。
- 同一源状态同一事件的监护互斥：`consume` 的“全部/仍有”互补；`after(TTL)` 与 `confirm` 由时间守卫区分。
- `Confirmed -> Rejected` 仅允许在写入前；写入后状态已 Consumed，不能拒绝。
- 状态码与 `docs/02` 的 `ProposalStatus` 一致：proposed/confirmed/consumed/rejected/expired/superseded。

## 5. 跨图一致性

- 活动图 A6/A9 与顺序图 M5/M16 对应；状态机 E1/E2/E3/E4 与 M8/M13/M4/M19 对应。
- 活动图 G2/G3 与 UC-04 扩展流 A1/A2/A6 对应；状态机 `Confirmed -> Rejected` 与 UI 拒绝一致。
- 类模型 `Proposal`/`ProposalItem` 属性与状态表一致；未新增未登记的操作。

## 6. 自检与未决

- 活动图：开始唯一、结束明确、判断有守卫、循环有终止（maxSteps）；动作可回溯 UC/顺序图：通过。
- 状态机：初态唯一、终态可达、事件齐全、监护可验证：通过。
- 图源静态检查通过；本机无 PlantUML 渲染器，未渲染。draw.io 审阅件：[state-Proposal.drawio](state-Proposal.drawio)、[activity-UC-04-create.drawio](activity-UC-04-create.drawio)；AgentLoop 活动图以 `.puml` 语义源为准。
- TBD-01 真实模型 20 例未跑；行为模型不代表模型实际执行已验证。
