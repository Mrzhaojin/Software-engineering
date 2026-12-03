# StudyAgent 数据模型（G5）

> 输入：G2 类模型（Assignment/Task 持久类）、G3/G4 数据需求、`db/schema.sql`。
> 产物：`erd.puml`（鸦爪语义源）+ `erd.drawio`（审阅件）+ 本数据字典。

## 1. 范围与来源

只落**跨会话持久**的业务对象：`Assignment`（作业）与 `Task`（待办）。`Proposal`/`ProposalItem`/`Session` 是运行时内存对象，不建表；`ToolCall`/`AgentTurnResult` 等传输对象不建表。

数据来源：`docs/02-数据库设计.md`、`db/schema.sql`、`docs/04-需求规格说明.md`、G2 类模型；不新增需求外字段。

## 2. 表清单

| 表 | 对应类 | 说明 | 记录量级 |
| --- | --- | --- | --- |
| `assignments` | Assignment | 课程作业只读数据 | 百级 |
| `tasks` | Task | 学生待办，确认后写入 | 百级 |

## 3. 字段清单（五要素）

### 3.1 assignments

| 字段 | 中文名 | 类型 | 空值 | 主/外键/约束 |
| --- | --- | --- | --- | --- |
| assignment_id | 作业ID | INTEGER | NOT NULL | PK, AUTOINCREMENT |
| course | 课程 | TEXT | NOT NULL | 长度 1–60，去空白 |
| title | 标题 | TEXT | NOT NULL | 长度 1–100 |
| description | 描述 | TEXT | NOT NULL DEFAULT '' | ≤1000 |
| due_at | 截止日期 | TEXT | NOT NULL | `YYYY-MM-DD`，应用层校验真实日期 |
| status | 状态 | TEXT | NOT NULL DEFAULT 'pending' | CHECK pending/submitted |
| created_at | 创建时间 | TEXT | NOT NULL | UTC ISO 8601，默认当前时间 |
| updated_at | 更新时间 | TEXT | NOT NULL | UTC ISO 8601，预留 |

### 3.2 tasks

| 字段 | 中文名 | 类型 | 空值 | 主/外键/约束 |
| --- | --- | --- | --- | --- |
| task_id | 待办ID | INTEGER | NOT NULL | PK, AUTOINCREMENT |
| title | 标题 | TEXT | NOT NULL | 长度 1–100；唯一索引组成列 |
| course | 课程 | TEXT | NOT NULL | 长度 1–60；唯一索引组成列 |
| due_at | 截止日期 | TEXT | NOT NULL | `YYYY-MM-DD`；唯一索引组成列 |
| priority | 优先级 | TEXT | NOT NULL DEFAULT 'medium' | CHECK high/medium/low |
| status | 状态 | TEXT | NOT NULL DEFAULT 'todo' | CHECK todo/doing/done |
| created_at | 创建时间 | TEXT | NOT NULL | UTC ISO 8601 |
| updated_at | 更新时间 | TEXT | NOT NULL | UTC ISO 8601，预留 |

唯一索引 `ux_tasks_dedupe (lower(trim(title)), lower(trim(course)), due_at)`：同一课程、同一标题、同一截止日期只允许一条待办；用于 C14 幂等。

## 4. 关系与外键

| 关系 | 基数 | 外键 | 删除策略 | 对应类图关联 |
| --- | --- | --- | --- | --- |
| 无 | — | 无 | — | G2 类图中 Assignment 与 Task 无关联 |

**为什么没有外键**：作业是教师提供的只读输入，待办是学生产物；两者只通过 `course`/`title` 产生语义关联，不要求待办必须来自某条作业。强行 FK 会让“为不存在的作业建待办”失败。若后续要“从作业一键生成待办”，再给 `tasks` 增加可空 `source_assignment_id` 外键（TBD）。

## 5. 继承策略

无继承层次；Assignment/Task 均为独立实体，采用“每个具体类一张表”。

## 6. 范式检查

| 表 | 1NF | 2NF | 3NF | 说明 |
| --- | --- | --- | --- | --- |
| assignments | 通过 | 通过（单列 PK） | 通过 | 无重复组、无部分依赖、无非主属性传递依赖 |
| tasks | 通过 | 通过（单列 PK） | 通过 | 同上；`course` 是独立文本，不依赖其他非主属性 |

- `course` 在两表重复是**语义冗余**，不是传递依赖；当前不建 COURSES 表，避免超出范围。若后续需要课程主数据，再抽表并回写 FK。
- `status`/`priority` 用 CHECK 约束，不建字典表；枚举取值与类图/状态机一致。

## 7. 数据需求落点

| 数据需求/规则 | 字段/约束 |
| --- | --- |
| UC-01.D1 作业字段 | assignments.course/title/description/due_at/status |
| UC-02.D1 待办字段 | tasks.title/course/due_at/priority/status |
| UC-04.D1 创建四字段 | tasks.title/course/due_at/priority |
| UC-04.B1 未确认不写库 | 应用层确认状态机；数据库不存 proposal |
| C14 重复创建 | `ux_tasks_dedupe` + 应用层只读查重 |
| 状态机 ProposalStatus | 不落表；Proposal 内存对象 |

## 8. 与类图/顺序图/状态机的一致性

- 类图 `Assignment`/`Task` 属性与字段一一对应；未新增未登记属性。
- 顺序图 M6/M17 `findDuplicate`、M18 `insert` 对应 tasks 唯一索引与插入；M9 `list`/M6 `find` 对应查询。
- 状态机 `Proposal` 不持久化，ERD 不出现 proposal 表；C11/C13 的“未确认写入=0”由运行时与审计日志证明。

## 9. 假设与未决

- ASM-02：教师提供/更新样例数据；当前 2026-11-06 数据仅开发自测。
- `updated_at` 目前无更新工具，保留字段；未来更新任务时由应用层维护。
- 无用户表、无课程表、无消息表；超出本期范围。
- TBD：若“从作业生成待办”成为需求，增加 `tasks.source_assignment_id` 可空 FK，并更新 ERD/类图。

## 10. 自检结果

- 每个持久类一张表；每表有 PK；字段五要素齐全：通过。
- 无关联/外键，已在 §4 说明理由；未伪造 FK：通过。
- 3NF：通过；无重复组/部分/传递依赖。
- 与 `db/schema.sql` 一致；ERD 只描述数据，不含操作：通过。
