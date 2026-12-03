# StudyAgent 架构模型（G6）

> 输入：G2 类模型、G3 顺序图、G5 数据模型、现有 `app.py`/`agent/`/`tools/`/`db/`。
> 产物：`package-diagram.puml`、`component-diagram.puml`、`deployment-diagram.puml` + `architecture.drawio`（三页审阅件）。

## 1. 包视图

### 1.1 包清单

| 编号 | 包 | 职责 | 主要类 |
| --- | --- | --- | --- |
| PKG-01 | ui | Web 路由与页面边界 | ChatController |
| PKG-02 | agent | 一轮对话编排、工具注册、提案协调 | AgentLoop、ToolRegistry、ProposalCoordinator |
| PKG-03 | llm | 模型调用适配 | LLMClient、OpenAICompatibleLLM |
| PKG-04 | tools | 三个工具的契约/模板/实现 | Tool、AbstractTool、三工具 |
| PKG-05 | confirmation | 提案、TTL、确认/拒绝/消费 | ConfirmationStore、Proposal、ProposalItem |
| PKG-06 | data | 作业/待办仓储与 SQLite 实现 | AssignmentRepository、TaskRepository、SQLite 实现 |
| PKG-07 | domain | 领域实体与枚举 | Assignment、Task、状态/优先级 |

### 1.2 包依赖

| 客户包 | 提供者包 | 构造型 | 依据 |
| --- | --- | --- | --- |
| ui | agent | import | ChatController 只调用 AgentLoop 的 runTurn/confirm/reject |
| agent | llm | import | AgentLoop 持有 LLMClient |
| agent | tools | import | AgentLoop 通过 ToolRegistry 分发 |
| agent | confirmation | import | ProposalCoordinator 使用 ConfirmationStore |
| tools | confirmation | import | CreateTaskTool 校验确认状态 |
| tools | data | import | 工具调用 Repository |
| tools | domain | import | ToolResult/实体类型 |
| data | domain | import | Repository 返回实体 |
| confirmation | domain | import | ProposalItem 的 TaskDraft/枚举 |

依赖方向：客户→提供者，自上而下；`ui` 不直接依赖 `data`/`confirmation`，无环。

### 1.3 分包原则核对

- 每个类恰好属于一个包；包名是名词，职责可一句话描述。
- 共同封闭：ui 随界面变化、agent 随编排变化、tools 随工具变化、data 随存储变化。
- 无循环依赖；跨包只引用对方公开接口/类。

## 2. 组件视图

### 2.1 组件清单

| 编号 | 组件 | 职责 | 来源包 | 构建产物 |
| --- | --- | --- | --- | --- |
| CMP-01 | Web UI | 浏览器页面与 Flask JSON API | PKG-01 | `app.py` + templates/static |
| CMP-02 | Agent Core | 对话循环、工具分发、提案协调 | PKG-02 | `agent/` |
| CMP-03 | LLM Adapter | OpenAI 兼容 HTTP 适配 | PKG-03 | `agent/llm.py` |
| CMP-04 | Tool Suite | 三个真实工具 | PKG-04 | `tools/` |
| CMP-05 | Confirmation Store | 提案/TTL/确认状态 | PKG-05 | `runtime/confirmations.py` |
| CMP-06 | SQLite Persistence | 仓储、schema、seed | PKG-06/07 | `db/` |
| CMP-07 | JSONL Logger | 执行日志 | `agent/logger.py` | `logs/agent.jsonl` 运行时 |

### 2.2 接口与端口

| 接口 | 提供者 | 需求者 | 主要操作 | 来源 |
| --- | --- | --- | --- | --- |
| IAgentService | CMP-02 | CMP-01 | runTurn/confirm/reject | 顺序图 M2/M11 |
| ILLMClient | CMP-03 | CMP-02 | chat(messages, tools) | M3/M9/M14/M20 |
| ITool | CMP-04 | CMP-02 | execute(ctx,args) | M5/M8/M16 |
| IConfirmationStore | CMP-05 | CMP-02/04 | propose/confirm/reject/consume | M8/M13/M20 |
| ITaskRepository | CMP-06 | CMP-04 | list/findDuplicate/insert | M6/M17/M18 |
| IAssignmentRepository | CMP-06 | CMP-04 | find | M6 |
| IExecutionLogger | CMP-07 | CMP-02 | log(event,fields) | P3-F08 |

端口：`p-service`（UI→Agent）、`p-llm`、`p-tool`、`p-confirm`、`p-data`、`p-log`。所有跨组件调用经接口，不穿透实现类。

## 3. 部署视图

### 3.1 环境与模式

- 单用户本地部署；浏览器与 Flask 同一台机器；SQLite 本地文件；外部 LLM 服务通过 HTTPS。
- 分布式模式：轻量 B/S + 外部 SaaS 依赖；无云服务器、无集群。

### 3.2 节点与制品

| 编号 | 节点 | 类型 | 制品 |
| --- | --- | --- | --- |
| NODE-01 | 客户端设备 | 设备 | 浏览器 |
| NODE-02 | 本地应用设备 | 设备 | Python 3.12 + Flask 执行环境；`app.py`、`agent/`、`tools/`、`runtime/`、`db/schema.sql`、`studyagent.db` |
| NODE-03 | 外部 LLM 服务 | 外部系统 | DeepSeek/OpenAI 兼容 API |

### 3.3 连接

| 源 | 目标 | 构造型 | 端口/协议 | 依据 |
| --- | --- | --- | --- | --- |
| 浏览器 | Flask | `<<HTTP>>` | localhost:5000 | Web 入口 |
| Flask | SQLite | `<<SQLite>>` | 本地文件 | 持久化 |
| Flask | LLM 服务 | `<<HTTPS>>` | 443 | 模型调用 |

### 3.4 NFR 落点

| NFR | 落点 |
| --- | --- |
| NFR-01 单用户/本地 | NODE-02 单进程 Flask + 本地 SQLite |
| NFR-04 故障可观察 | CMP-07 JSONL；错误信封 |
| NFR-05 密钥安全 | 环境变量 `.env`，不部署到仓库 |
| NFR-09 内存会话 | NODE-02 进程内存；重启丢失提案 |

## 4. 跨图一致性

- 包内类全部来自 G2 类模型，未新增类。
- 组件接口操作来自 G3 顺序图 M#；组件依赖是包依赖的收缩，无反向依赖。
- 部署制品来自组件构建产物；`studyagent.db` 对应 G5 ERD 两表。

## 5. 自检与未决

- 包图无环、每类恰好一个包、依赖箭头指向提供者：通过。
- 组件均有接口/端口；无跨组件直接引用实现类：通过。
- 部署节点含执行环境与制品；连接两端均为节点：通过。
- 图源已生成，本机无 PlantUML 渲染器未渲染；[architecture.drawio](architecture.drawio) 为三页审阅件（包/组件/部署）。
- TBD：G6 为可选视图，不影响 20 例评估；真实模型评估仍未做。
