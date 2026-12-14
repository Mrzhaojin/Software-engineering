# StudyAgent v2 设计产物索引

> 设计评审阶段；尚未编码。

| 层 | 产物 |
| --- | --- |
| 用例 | [01-use-case/use-case-model.md](01-use-case/use-case-model.md)、[use-case-diagram.drawio](01-use-case/use-case-diagram.drawio)、[use-case-diagram.puml](01-use-case/use-case-diagram.puml) |
| 类图 | [02-static/class-diagram.puml](02-static/class-diagram.puml)、[02-static/class-diagram.drawio](02-static/class-diagram.drawio)（两页：领域类图 / 服务类图） |
| 顺序图 | [03-interaction/interaction-model.md](03-interaction/interaction-model.md)、[sequence-diagrams-v2.drawio](03-interaction/sequence-diagrams-v2.drawio) |
| 类模型表 | [docs/10-v2用例与类模型.md](../../docs/10-v2用例与类模型.md) |

## 图源与审阅件

- PlantUML 是语义源；draw.io 是审阅/发布件；
- 顺序图 draw.io 是审阅视图，省略激活条与复杂片段，完整语义以 `.puml`/消息表为准；
- 类图 draw.io 拆成两页：页 1 领域实体（13 个类全部有连线），页 2 应用服务（8 个服务全部有连线）；Repository/Controller/15 个具体 Tool 类以 `docs/10` 为准。
- 页 2 对领域层的依赖用 note 说明，不画跨页长线；完整关系以 `.puml`/类模型表为准。
