# StudyAgent 追踪矩阵

> 当前阶段：G1 用例、G2 类模型、G3 交互、G4 行为、G5 ERD 完成；G6 可选。
> 需求基线：[docs/04-需求规格说明.md](../../docs/04-需求规格说明.md)

## 1. REQ → UC → 规格

| REQ | 需求摘要 | UC | 用例规格 | 类（G2） | 顺序图（G3） | 活动/状态（G4） | ERD/表（G5） |
| --- | --- | --- | --- | --- | --- | --- | --- |
| REQ-01 | 自然语言交互 | UC-01/02/03/04 | 四个规格 | ChatController、AgentLoop、LLMClient、ToolRegistry | sequence-UC-03/04 | activity-agent-loop | TBD |
| REQ-02 | 查询课程作业 | UC-01 | `specs/UC-01-查询课程作业.md` | GetAssignmentsTool、AssignmentRepository、Assignment | sequence-UC-03 | activity-agent-loop | assignments |
| REQ-03 | 查询待办任务 | UC-02 | `specs/UC-02-查询待办任务.md` | GetTasksTool、TaskRepository、Task | sequence-UC-03 | activity-agent-loop | tasks |
| REQ-04 | 生成学习计划 | UC-03 | `specs/UC-03-生成学习计划.md` | AgentLoop、GetAssignmentsTool、GetTasksTool、LLMClient | sequence-UC-03 | activity-agent-loop | assignments/tasks |
| REQ-05 | 登记创建提案 | UC-04 | `specs/UC-04-创建待办.md` | ProposalCoordinator、ConfirmationStore、Proposal | sequence-UC-04 | activity-UC-04 + state-Proposal | — |
| REQ-06 | 确认后写入 | UC-04 | `specs/UC-04-创建待办.md` | CreateTaskTool、TaskRepository、Proposal | sequence-UC-04 | activity-UC-04 + state-Proposal | tasks |
| REQ-07 | 拒绝不写库 | UC-04.A1 | `specs/UC-04-创建待办.md` | ConfirmationStore、Proposal | sequence-UC-04-A1 + communication | activity-UC-04 + state-Proposal | — |
| REQ-08 | 多步组合 | UC-03、UC-04 | 两个规格 | AgentLoop、ToolRegistry | sequence-UC-03/04 | activity-agent-loop + UC-04 | — |
| REQ-09 | 多轮上下文 | UC-03.A3、UC-04 | 两个规格 | AgentLoop（SessionStore 支撑） | sequence-UC-03（note） | activity-agent-loop | — |
| REQ-10 | 执行日志 | UC-01/02/03/04 | 四个规格 | AgentLoop、ExecutionLogger（支撑） | — | — | — |
| REQ-11 | 异常与防注入 | UC-01.A3/A4、UC-02.A2、UC-04.A4–A6 | 相关规格 | AbstractTool、ConfirmationStore、ToolError | sequence-UC-04/A1 | activity-UC-04 + state-Proposal | — |
| REQ-12 | 重复创建防护 | UC-04.A3 | `specs/UC-04-创建待办.md` | CreateTaskTool、TaskRepository | sequence-UC-04（M6 分支） | activity-UC-04 | tasks |
| REQ-13 | 越权/删除拒绝 | UC-04.A7 | `specs/UC-04-创建待办.md` | ToolRegistry（无删除工具） | — | — | — |

## 2. NFR 追踪

| NFR | 落点 | 证据 |
| --- | --- | --- |
| NFR-01 单用户/本地 | 部署/架构（G6） | README、SQLite |
| NFR-02 ≥16/20 | 测试与评估（G7） | 20 例记录（待做） |
| NFR-03 未确认写入=0 | UC-04 + 状态机 | 数据库行数、审计日志 |
| NFR-04 故障不谎报 | UC-01/02/04 扩展流 | pytest、20 例 |
| NFR-05 密钥安全 | 部署/配置 | `.gitignore`、`.env.example` |
| NFR-06 执行日志 | 组件/活动图 | `logs/agent.jsonl` |
| NFR-07 从零运行 | README | 启动/测试命令 |
| NFR-08 基准日可注入 | 配置 | `STUDYAGENT_TODAY` |
| NFR-09 单进程内存 | 部署/架构 | 已知限制 |

## 3. 追踪规则

- 每条 REQ 至少映射一个 UC；当前 13/13 有映射。
- G2 完成后补“类”列；G3 补顺序图；G4 补活动/状态；G5 补 ER 表。
- 不得为填表伪造下游产物；未完成列保持 TBD。
