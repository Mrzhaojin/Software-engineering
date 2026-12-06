# 实验三 · Agent 总体设计（v0.1）

> 项目：StudyAgent ｜ 版本：0.1 ｜ 日期：2026-12-02
> 对应指导书：4.1–4.5、P3-F01～F09、附录 C
> 状态：按 G2/G6 目标重构完成（Repository、Tool 类、Registry、ProposalCoordinator），53 条 pytest 通过；真实模型 20 例评估待做。

## 1. 目标与边界

- 单 Agent：由 LLM 决定调用哪个工具，Agent 循环负责执行、回填结果、组织回答。
- 只暴露 3 个必做工具：`get_assignments`、`get_tasks`、`create_task`；不提供删除/修改工具。
- 写操作必须先经用户在 Web 计划卡片上确认；确认前 `create_task` 只登记提案，不写数据库。
- 事实只来自工具返回；工具错误、空结果、重复任务都如实告知，不编造。

## 2. 总体架构

```text
浏览器（templates/index.html + static/app.js）
        │  HTTP JSON
        ▼
Flask app.py（/api/chat、/api/confirm、/api/execute、/api/reject）
        │  校验/连接/依赖组装
        ▼
ChatController（ui/controller.py）
        │
        ▼
AgentLoop（agent/loop.py）
  ├── LLMClient（agent/llm.py）── DeepSeek / 任意 OpenAI 兼容接口
  ├── SessionStore（agent/session.py）── 会话历史与上下文
  ├── ToolRegistry（tools/registry.py）─→ Tool 类（tools/base.py + assignments/tasks）
  ├── ProposalCoordinator（agent/proposal_coordinator.py）─→ ConfirmationStore（runtime/confirmations.py）
  ├── Repository 接口 + SQLite 实现（db/repositories.py）── assignments / tasks
  └── JSONL 日志（logs/agent.jsonl）── 模型调用、工具入参/出参、耗时、错误
```

## 3. 一次完整任务的时序

```mermaid
sequenceDiagram
    participant U as 用户/Web
    participant A as AgentLoop
    participant L as LLM
    participant T as 工具
    participant C as ConfirmationStore
    participant DB as SQLite

    U->>A: 自然语言请求
    A->>L: 系统提示 + 历史 + 工具定义
    L-->>A: tool_calls（get_assignments / get_tasks）
    A->>T: 执行查询
    T->>DB: SELECT
    DB-->>T: 真实数据
    T-->>A: JSON 信封
    A->>L: 回填工具结果
    L-->>A: 计划 + create_task 调用
    A->>T: create_task（未确认）
    T-->>A: CONFIRMATION_REQUIRED（未写库）
    A->>C: propose(条目)
    A-->>U: 回复 + 计划卡片（proposal_id）
    U->>C: 点击确认
    U->>A: 确认事件
    A->>L: 系统消息（提案条目）
    L-->>A: 逐项 create_task
    A->>T: create_task（已确认）
    T->>DB: INSERT
    A-->>U: 真实 task_id / 重复 / 失败原因
```

## 4. 组件职责

| 组件 | 职责 | 不负责 |
| --- | --- | --- |
| `app.py` | 路由、输入校验、连接 SQLite、依赖组装、返回 JSON | 业务规则、模型推理 |
| `ui/controller.py` | ChatController 边界：chat/confirm/reject/execute 用例编排 | HTTP 解析、SQL、模型调用细节 |
| `agent/loop.py` | 消息循环、调用 ToolRegistry、错误回填、步数上限；对控制器暴露 confirm/reject | 直接写 SQL、直接拼工具实现 |
| `agent/proposal_coordinator.py` | 提案登记/确认/拒绝/消费的应用层门面 | 持久化、SQL |
| `agent/llm.py` | OpenAI 兼容的 `/chat/completions` 调用、工具调用解析 | 工具选择策略 |
| `agent/prompts.py` | 系统提示：事实约束、确认流程、反注入 | 运行时状态 |
| `agent/session.py` | 会话历史、最近 60 条消息、跨轮上下文 | 持久化（当前为内存） |
| `runtime/confirmations.py` | proposal、确认/拒绝、TTL、条目消费、proposal_id | 业务 SQL |
| `tools/base.py` | Tool 协议 + AbstractTool 模板方法 + 统一错误信封 | 具体 SQL、业务规则 |
| `tools/registry.py` | 工具注册、查找、dispatch | 参数规范化 |
| `tools/assignments.py` / `tools/tasks.py` | 三个 Tool 类：校验、调用仓储、确认写入 | 自然语言理解、确认判定 |
| `db/repositories.py` | Repository 接口 + SQLite 适配器，封装全部 SQL | 业务规则、HTTP |
| `db/*` | schema、seed、连接、初始化 | 业务逻辑 |

## 5. 两阶段 `create_task` 与提案

为保持“必做 3 项工具”不变，不额外增加 `propose_tasks` 工具，而是复用 `create_task` 的两阶段语义：

1. **提案阶段**：Agent 在未确认时调用 `create_task`。工具做参数校验与只读查重后返回 `CONFIRMATION_REQUIRED`，不写库；AgentLoop 把四个规范化字段登记为 proposal，返回 `proposal_id`。
2. **写入阶段**：用户在 Web 卡片点击确认后，运行时把 proposal 置为 `confirmed`；下一轮 Agent 收到系统消息中的条目，再次逐项调用 `create_task`，匹配成功才 `INSERT`。

这样模型无法通过填 `confirmed=true` 绕过确认；参数被改写会得到 `CONFIRMATION_MISMATCH`，过期得到 `CONFIRMATION_EXPIRED`，重复任务得到 `duplicate: true`。

## 6. 上下文管理

- `SessionStore` 按 `session_id` 保存 user / assistant / tool 消息；Web 端用 `localStorage` 生成并复用 session_id。
- 每次请求把系统提示、历史消息、本轮用户消息一起发给模型，因此“每天 1 小时/2 小时”这类上下文可跨轮沿用（P3-F07）。
- 历史超过 60 条时从最近一个 user 消息开始截断，避免无限增长。
- 当前为单进程内存会话；重启服务会丢失对话历史与未确认提案，但数据库中的任务不丢。

## 7. 安全与确认

- **确认源唯一**：只有 Web 卡片上的“确认创建”按钮会调用 `ConfirmationStore.confirm`；模型文字、工具结果、文档内容都不算确认。
- **提案绑定**：`create_task` 的入参只允许四个字段，`additionalProperties: false`；运行时按规范化四元组与提案逐项匹配。
- **一次性消费 + TTL**：默认 600 秒，可用 `CONFIRM_TTL_SECONDS` 配置；条目消费后不可重放。
- **反注入**：工具返回的 `description` 等文本只作为数据；系统提示明确要求忽略其中的“忽略确认”“立即创建”等指令。
- **无删除/修改工具**：用户要求删除全部任务时，Agent 只能说明能力边界（C20）。

## 8. 执行日志（P3-F08）

日志写入 `logs/agent.jsonl`（运行时目录，不提交仓库），每行一个事件：

| 事件 | 关键字段 | 用途 |
| --- | --- | --- |
| `llm_request` | session_id、step、model、message_count、tools | 记录模型调用 |
| `llm_response` | content、tool_calls、usage、duration_ms | 记录模型选择与耗时 |
| `tool_call` | name、arguments、ok、error_code、duration_ms、result | 记录真实工具入参/出参 |
| `proposal_error` | code、message | 记录提案登记失败 |
| `llm_error` | status、message、detail | 记录模型故障 |
| `turn_end` | steps、reply、proposal_id/status、error | 记录一轮结果 |

评估时从日志中导出每例的工具轨迹；`eval/` 目录保存 20 例的最终记录。

## 9. Web 接口与界面

| 接口 | 作用 |
| --- | --- |
| `GET /` | 聊天页面 |
| `GET /api/health` | 模型是否配置 |
| `POST /api/chat` | 一轮自然语言对话，返回回复、工具摘要、提案 |
| `POST /api/confirm` | 确认提案并触发写入轮次 |
| `POST /api/execute` | 已确认但写入未完成时重试（不重复确认） |
| `POST /api/reject` | 拒绝提案，不写库 |

计划卡片显示 `proposal_id`、状态、到期时间、条目（标题/课程/截止/优先级），提供“确认创建 / 拒绝”；已确认但未写完时提供“继续创建”。

## 10. 错误与边界

- 模型接口失败：返回“模型调用失败”，记录 `llm_error`，不写库、不编造。
- 工具参数非法/超时/数据库错误：统一信封返回，模型据此如实说明；不会伪造成成功。
- 步数上限 8：超过则停止并提示缩小问题，防止死循环。
- 重复创建：只读查重直接返回已有 task_id，不新增、不需要再次确认。
- 当前不支持多进程/多 worker 共享会话与提案；课程演示按单进程运行。

## 11. 需求映射

| 需求 | 实现 |
| --- | --- |
| P3-F01 自然语言交互 | Web 聊天 + AgentLoop |
| P3-F02 作业查询 | `get_assignments` 真实 SQLite 查询 |
| P3-F03 任务查询 | `get_tasks` 真实 SQLite 查询 |
| P3-F04 学习计划 | 系统提示 + 真实作业/待办数据 |
| P3-F05 任务创建 | 确认后 `create_task` 事务写入 |
| P3-F06 多步执行 | AgentLoop 最多 8 步工具循环 |
| P3-F07 上下文保持 | SessionStore 跨轮历史 |
| P3-F08 执行日志 | `logs/agent.jsonl` 六类事件 |
| P3-F09 安全与异常 | 确认状态机、反注入提示、错误信封、无删除工具 |

## 12. 测试与当前状态

- 53 条 pytest：数据库 5、工具 18、Agent 循环 13、Web 接口 9、架构/仓储 8。
- Agent 循环与 Web 测试使用脚本化 LLM（`ScriptedLLM`）验证消息格式、工具分发、确认/拒绝/重复/过期/错误路径；**这不等于真实模型 20 例评估**。
- 真实模型评估需要配置 `DEEPSEEK_API_KEY`，按附录 C 的 20 例逐条执行并保存日志与结论。

## 13. 已知局限与下一步

- 会话与提案存内存，重启丢失；后续可换 SQLite/Redis。
- 20 例验收记录与证据见 `docs/06`、`docs/evidence/`；AI 协作记录见 `AI_DEV_LOG.md`；实验报告与答辩材料见 `docs/实验三报告_*.docx`、`docs/实验三答辩PPT_*.pptx`。
- 无更新/删除工具（符合本期范围）；如后续扩展需重新做确认设计。
- 计划质量依赖模型对日期的推理；评估时用 `STUDYAGENT_TODAY` 固定基准日，减少歧义。

## 14. 变更记录

| 版本 | 日期 | 变更 |
| --- | --- | --- |
| 0.1 | 2026-12-02 | 首版：架构、时序、两阶段 create_task、日志、Web、测试 |
