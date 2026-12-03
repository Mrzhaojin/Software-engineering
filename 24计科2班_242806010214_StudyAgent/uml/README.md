# StudyAgent UML 模型

> 建模计划：[00-plan/model-plan.md](00-plan/model-plan.md) ｜ 需求：[docs/04-需求规格说明.md](../docs/04-需求规格说明.md)
> 当前完成 G0–G1；G2–G6 见计划表。

## 产物索引

| 阶段 | 文件 | 状态 |
| --- | --- | --- |
| G0 | [00-plan/model-plan.md](00-plan/model-plan.md) | 完成 |
| G1 | [01-use-case/use-case-model.md](01-use-case/use-case-model.md) | 完成 |
| G1 | [01-use-case/use-case-diagram.puml](01-use-case/use-case-diagram.puml) | 源已生成，未渲染 |
| G1 | [01-use-case/specs/](01-use-case/specs/) | 4 个用例规格 |
| G1 | [99-trace/traceability.md](99-trace/traceability.md) | REQ→UC 完成，下游 TBD |
| G1 | [99-trace/issues.md](99-trace/issues.md) | 7 个 TBD |
| G2 | 02-static/（类图） | 待做 |
| G3 | 03-interaction/（顺序图） | 待做 |
| G4 | 04-behavior/（活动/状态） | 待做 |
| G5 | 05-data/（ERD） | 待做 |
| G6 | 06-architecture/（包/组件/部署） | 可选，待做 |

## 阅读顺序

1. `00-plan/model-plan.md`：范围、假设、图清单。
2. `01-use-case/use-case-model.md`：参与者、用例、关系、REQ→UC。
3. `01-use-case/specs/`：每个用例的事件流与扩展流。
4. `99-trace/traceability.md`：需求到模型的追踪。

## 渲染说明

本机未检测到 PlantUML 可执行文件或 `plantuml.jar`，因此只生成 `.puml` 语义源，**未渲染 PNG/SVG**；不在文档中冒称已出图。可用任意 PlantUML 工具渲染 `01-use-case/use-case-diagram.puml`。
