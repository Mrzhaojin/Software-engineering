# StudyAgent UML 模型

> 建模计划：[00-plan/model-plan.md](00-plan/model-plan.md) ｜ 需求：[docs/04-需求规格说明.md](../docs/04-需求规格说明.md)
> 当前完成 G0–G6；G6 为可选架构视图。

## 产物索引

| 阶段 | 文件 | 状态 |
| --- | --- | --- |
| G0 | [00-plan/model-plan.md](00-plan/model-plan.md) | 完成 |
| G1 | [01-use-case/use-case-model.md](01-use-case/use-case-model.md) | 完成 |
| G1 | [01-use-case/use-case-diagram.puml](01-use-case/use-case-diagram.puml) | PlantUML 语义源 |
| G1 | [01-use-case/use-case-diagram.drawio](01-use-case/use-case-diagram.drawio) | draw.io 审阅件，可直接编辑/导出 |
| G1 | [01-use-case/specs/](01-use-case/specs/) | 4 个用例规格 |
| G1 | [99-trace/traceability.md](99-trace/traceability.md) | REQ→UC→类 完成，顺序/ERD TBD |
| G1 | [99-trace/issues.md](99-trace/issues.md) | 7 个 TBD |
| G2 | [02-static/class-model.md](02-static/class-model.md) | 目标类模型（现有/重构/新增） |
| G2 | [02-static/class-diagram.puml](02-static/class-diagram.puml) | PlantUML 语义源 |
| G2 | [02-static/class-diagram.drawio](02-static/class-diagram.drawio) | draw.io 审阅件 |
| G3 | [03-interaction/interaction-model.md](03-interaction/interaction-model.md) | 消息表、VOPC、自检 |
| G3 | [03-interaction/sequence-diagrams.drawio](03-interaction/sequence-diagrams.drawio) | UC-03/UC-04 顺序图 draw.io 审阅件 |
| G3 | [03-interaction/sequence-UC-03.puml](03-interaction/sequence-UC-03.puml) | UC-03 语义源 |
| G3 | [03-interaction/sequence-UC-04.puml](03-interaction/sequence-UC-04.puml) | UC-04 基本流语义源 |
| G3 | [03-interaction/sequence-UC-04-A1.puml](03-interaction/sequence-UC-04-A1.puml) | 拒绝扩展流语义源 |
| G3 | [03-interaction/sequence-UC-04-A1.drawio](03-interaction/sequence-UC-04-A1.drawio) | 拒绝扩展流 draw.io 审阅件 |
| G3 | [03-interaction/communication-UC-04-A1.puml](03-interaction/communication-UC-04-A1.puml) | 通信图等价校验 |
| G3 | [03-interaction/communication-UC-04-A1.drawio](03-interaction/communication-UC-04-A1.drawio) | 通信图 draw.io 审阅件 |
| G4 | [04-behavior/behavior-model.md](04-behavior/behavior-model.md) | 活动/状态模型、动作表、转移表、自检 |
| G4 | [04-behavior/activity-agent-loop.puml](04-behavior/activity-agent-loop.puml) | AgentLoop 工具循环语义源 |
| G4 | [04-behavior/activity-UC-04-create.puml](04-behavior/activity-UC-04-create.puml) | UC-04 创建流程语义源 |
| G4 | [04-behavior/activity-UC-04-create.drawio](04-behavior/activity-UC-04-create.drawio) | UC-04 活动图 draw.io 审阅件 |
| G4 | [04-behavior/state-Proposal.puml](04-behavior/state-Proposal.puml) | Proposal 生命周期语义源 |
| G4 | [04-behavior/state-Proposal.drawio](04-behavior/state-Proposal.drawio) | Proposal 状态机 draw.io 审阅件 |
| G5 | [05-data/data-model.md](05-data/data-model.md) | 表/字段/主外键/3NF/数据字典 |
| G5 | [05-data/erd.puml](05-data/erd.puml) | 鸦爪 ERD 语义源 |
| G5 | [05-data/erd.drawio](05-data/erd.drawio) | ERD draw.io 审阅件 |
| G6 | [06-architecture/architecture-model.md](06-architecture/architecture-model.md) | 包/组件/部署、接口/端口、NFR 落点 |
| G6 | [06-architecture/package-diagram.puml](06-architecture/package-diagram.puml) | 包图语义源 |
| G6 | [06-architecture/component-diagram.puml](06-architecture/component-diagram.puml) | 组件图语义源 |
| G6 | [06-architecture/deployment-diagram.puml](06-architecture/deployment-diagram.puml) | 部署图语义源 |
| G6 | [06-architecture/architecture.drawio](06-architecture/architecture.drawio) | 三页 draw.io 审阅件 |

## 阅读顺序

1. `00-plan/model-plan.md`：范围、假设、图清单。
2. `01-use-case/use-case-model.md`：参与者、用例、关系、REQ→UC。
3. `01-use-case/specs/`：每个用例的事件流与扩展流。
4. `02-static/class-model.md`：类清单、属性/操作、关系判定、模式落点。
5. `03-interaction/interaction-model.md`：顺序图消息表、VOPC 与扩展流。
6. `04-behavior/behavior-model.md`：活动图/状态机与跨图一致性。
7. `05-data/data-model.md`：表、字段、主键/唯一约束、3NF。
8. `06-architecture/architecture-model.md`：包/组件/部署与接口。
9. `99-trace/traceability.md`：需求到模型的追踪。

## 图源与审阅件

- 每张 UML 图计划同时产出：`.puml`（文本语义源，便于 diff/审查）+ `.drawio`（draw.io 审阅件，便于在 DSH 右侧栏查看、拖拽、导出 PNG/SVG）。
- draw.io 是审阅/发布件，PlantUML 是语义源；两者内容变更必须同步，避免“图好看但语义不一致”。
- 顺序图的 draw.io 版是审阅视图，省略激活条/alt 片段；完整片段与激活以 `sequence-*.puml` 和 `interaction-model.md` 为准。
- 本机未检测到 PlantUML 可执行文件或 `plantuml.jar`，因此 `.puml` **未渲染 PNG/SVG**；不冒称已出图。draw.io 文件可直接打开，无需本机 PlantUML。
