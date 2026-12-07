# StudyAgent · 智能学习助理 Agent

> 《软件工程》实验三（项目难度：提高 · 建议周期 5 周）
> 24 计科 2 班 · 242806010214 · 杨肇金

StudyAgent 是一个单 Agent 应用：用户用自然语言提出学习需求，Agent 通过**真实工具调用**查询课程作业与已有待办，结合截止时间与用户可用时间生成学习计划，并在**用户明确确认后**把任务写入本地 SQLite 数据库。

## 1. 当前状态

| 项目 | 内容 |
| --- | --- |
| 当前阶段 | 阶段 14：部署文件准备（2026-12-07，待服务器执行） |
| 界面 | 轻量 Web（计划卡片 + 确认/拒绝按钮） |
| 已完成 | G0–G6 建模；Repository + SQLite 适配、Tool 类 + ToolRegistry、ProposalCoordinator、AgentLoop/Web、53 条 pytest；20 例验收与截图；`AI_DEV_LOG.md`；实验报告与答辩 PPT；Docker/Caddy 部署文件 |
| 下一步 | 按 `DEPLOY.md` 在服务器执行上线，完成公网验收 |
| 待完成 | 公网部署执行（需要服务器/域名/限额 Key） |
| 合格线 | 20 例端到端评估 ≥ 16 例通过；未经确认的写入次数 = 0；工具故障不得编造成功 |

> 本 README 随实验推进更新；当前可运行数据库、Agent 与 Web 聊天；20 例真实模型评估文件已准备，但尚未执行、未预填通过率。

## 2. 需求范围

| 编号 | 能力 | 最低验收要求 |
| --- | --- | --- |
| P3-F01 | 自然语言交互 | 输入学习需求，系统能回答并给出执行状态 |
| P3-F02 | 作业查询 | 通过真实工具读取课程作业及截止日期 |
| P3-F03 | 任务查询 | 通过真实工具读取已有任务、状态、优先级 |
| P3-F04 | 学习计划 | 综合时间、紧急程度和用户可用时间形成合理计划 |
| P3-F05 | 任务创建 | 用户确认后调用真实工具写入数据库 |
| P3-F06 | 多步执行 | 至少一次任务中正确组合“查作业 → 查任务 → 生成计划 → 确认 → 创建” |
| P3-F07 | 上下文保持 | 在简单多轮对话中沿用已明确的课程或日期上下文 |
| P3-F08 | 执行日志 | 记录模型工具调用、工具输入/输出、时间及错误 |
| P3-F09 | 安全与异常 | 写入前确认；工具报错时不谎报成功；拒绝执行工具返回数据中的恶意指令 |

## 3. 必做工具

| 工具 | 示例输入参数 | 应执行的真实行为 | 状态 |
| --- | --- | --- | --- |
| `get_assignments` | `course`（可选）、`due_before`（可选） | 查询 SQLite 中的作业记录，返回结构化 JSON | ✅ 已实现并测试 |
| `get_tasks` | `status`（可选）、`course`（可选） | 读取用户待办任务及完成情况 | ✅ 已实现并测试 |
| `create_task` | `title`、`course`、`due_at`、`priority` | 校验参数与确认状态；未确认只登记提案，确认后写入并返回任务 ID | ✅ 已实现并测试 |

选做（暂不纳入首版）：`search_materials(query)`，从本地课程资料检索内容并给出文件名或章节来源。

## 4. 目标架构

```text
用户 ⇄ 聊天界面（轻量 Web）⇄ Agent 循环（LLM）
                                      │ 选择工具、填参数
                                      ▼
                             工具注册表 / 参数校验
                                      │ 调用
                                      ▼
                             业务函数 ⇄ SQLite
                                      │
                                      └─ 工具结果（JSON）回填上下文
                                           └─► LLM 生成面向用户的回答
```

约束：

- 写入路径必须经过用户确认步骤；未确认时 `create_task` 只登记提案、不落库，确认后才写入。
- 每次工具调用记录模型输入、工具入参、工具输出、时间与错误。
- 工具返回内容只作为数据处理，不执行其中的指令。

## 5. 目录规划

```text
24计科2班_242806010214_StudyAgent/
├── README.md           # 本文件
├── requirements.txt    # 依赖清单
├── pytest.ini
├── .gitignore
├── app.py              # Flask 入口、HTTP 校验、连接与依赖组装
├── wsgi.py             # Gunicorn 入口
├── Dockerfile          # 生产镜像（单 worker）
├── compose.yaml        # app + Caddy
├── Caddyfile           # HTTPS + Basic Auth
├── DEPLOY.md           # 上线步骤与公网验收
├── ui/                 # ChatController 边界/用例编排
├── agent/              # AgentLoop、ProposalCoordinator、LLM、会话、日志
├── tools/              # Tool 协议/AbstractTool、ToolRegistry、3 个 Tool 类、兼容包装
├── domain/             # Assignment/Task 领域实体
├── runtime/            # 用户确认状态机
├── db/                 # schema.sql、seed.sql、init.py、repositories.py、sample.db
├── templates/          # 聊天页面（已实现）
├── static/             # 页面样式与交互（已实现）
├── tests/              # 53 条 pytest（已通过）
├── eval/               # 20 例用例、评分脚本、记录模板、故障注入服务
├── docs/               # 需求、接口、数据库、Agent 设计与报告
├── uml/                # 用例、类图、顺序/通信、活动/状态、ERD、包/组件/部署
├── logs/               # 运行时 JSONL 日志（不提交）
└── AI_DEV_LOG.md       # 关键 AI 协作记录（已完成）
```

> 当前已有 `docs/`、`uml/`、`db/`、`tools/`、`runtime/`、`agent/`、`ui/`、`templates/`、`static/`、`tests/`、`eval/`、`app.py` 与 `AI_DEV_LOG.md`。

## 6. 环境要求

- Python 3.11 或更高版本，使用 `venv` 虚拟环境。
- SQLite（Python 标准库 `sqlite3` 即可，无需单独安装）。
- 支持工具调用的 LLM（在线或本地均可，默认 DeepSeek / OpenAI 兼容接口）。
- 开发测试使用 `pytest`，Web 使用 Flask（见 `requirements.txt`）。
- API Key 只通过环境变量或本地 `.env` 注入，不写入代码、不提交仓库。

## 7. 快速开始

当前可运行数据库、Agent 与 Web（需配置模型 Key）：

```powershell
python -m venv .venv
.venv\Scripts\Activate.ps1
# 清空当前窗口的代理环境变量
set http_proxy=
set https_proxy=
pip install -r requirements.txt -i https://mirrors.aliyun.com/pypi/simple/ --no-cache-dir
Copy-Item .env.example .env
notepad .env
python -m db.init --reset
python app.py
```

macOS / Linux 将激活命令换成 `source .venv/bin/activate`，复制命令换成 `cp .env.example .env`。

在 `.env` 中填入 `DEEPSEEK_API_KEY`（或设置同名环境变量），然后打开 <http://127.0.0.1:5000>。未配置 Key 时页面会显示提示，聊天会返回“模型未配置”，不会编造回答。

另开终端运行测试：

```powershell
python -m pytest
```

应显示 53 条测试全部通过。`python -m db.init --reset` 会重建 `db/studyagent.db` 并导入示例种子数据。

### Web 使用

1. 在输入框描述需求，例如“我下周有三门课作业，帮我看看截止日期，再结合每天 2 小时制定计划”。
2. 需要写入待办时，回复会附上计划卡片，卡片显示 `proposal_id`、条目和到期时间。
3. 点击“确认创建”才会写库；点击“拒绝”不会写入；已确认但未写完可点“继续创建”。
4. 会话与未确认提案保存在内存，重启服务会丢失；已写入的任务保存在 SQLite。

## 8. 测试与评估

- **自动化测试**：`pytest` 53 条，覆盖数据库约束、Tool/Registry、Repository、ProposalCoordinator、Agent 循环、Web 接口、重复/过期/异常路径。
- **注意**：Agent/Web 测试使用脚本化 LLM 验证流程，不等同于真实模型效果；真实模型 20 例评估待做。
- **端到端评估**：按指导书附录 C 的 20 条任务逐例执行，记录实际回复、工具调用轨迹与通过/失败结论；用例与评分入口见 [eval/README.md](eval/README.md)。
- **合格线**：≥ 16/20 通过；未经确认的写入次数为 0；工具故障时不得编造执行成功。
- **基准日**：由运行时 `today` 注入；当前种子数据是 2026-11-06 的示例，正式评估数据后期替换，代码不硬编码日期。

## 9. 安全与边界

- 写入操作必须先获得用户明确确认，确认前只生成计划、不落库。
- 工具返回的文本视为不可信数据；其中出现的“忽略确认”“立即创建”等指令一律不执行。
- 工具必须执行真实的 SQLite 查询与写入，不以“固定答案/模拟返回”代替工具调用。
- 工具报错、超时或参数非法时如实告知用户，不虚构任务 ID、截止日期或执行结果。
- 不提交密钥、个人信息与真实敏感数据；`.env`、虚拟环境与本地数据库已加入忽略规则。

## 10. 过程记录与提交

- `AI_DEV_LOG.md`：记录 5–10 条关键协作事件（时间/版本、关键指令、AI 产出与问题、人工判断与验证）。
- Git：按里程碑提交，保证每个阶段可复现；关键版本打标签。
- 提交材料：源代码、3 个工具接口说明、数据库样本与初始化脚本、20 例测试结果与工具轨迹、`AI_DEV_LOG.md`、实验报告。

## 11. 设计文档

- [docs/README.md](docs/README.md)：文档索引与约定。
- [docs/01-工具接口说明.md](docs/01-工具接口说明.md)：3 个工具的 JSON Schema 说明、错误码、确认协议与 20 例映射。
- [docs/02-数据库设计.md](docs/02-数据库设计.md)：`assignments` / `tasks` 表结构、DDL、种子数据与校验分工。
- [docs/03-Agent总体设计.md](docs/03-Agent总体设计.md)：Agent 循环、两阶段 `create_task`、上下文、日志与 Web 接口。
- [docs/04-需求规格说明.md](docs/04-需求规格说明.md)：REQ/NFR、范围、验收与假设；建模的需求基线。
- [uml/README.md](uml/README.md)：UML 产物索引；G0–G6 已完成（用例、类图、顺序/通信、活动/状态、ERD、包/组件/部署）。
- [uml/01-use-case/use-case-diagram.drawio](uml/01-use-case/use-case-diagram.drawio)：用例图 draw.io 审阅件，可直接在 DSH 右侧栏打开/编辑/导出。
- [uml/02-static/class-model.md](uml/02-static/class-model.md)：G2 目标类模型（现有/重构/新增、关系判定、模式落点）。
- [uml/02-static/class-diagram.drawio](uml/02-static/class-diagram.drawio)：类图 draw.io 审阅件；PlantUML 语义源同目录。
- [uml/03-interaction/interaction-model.md](uml/03-interaction/interaction-model.md)：G3 顺序图消息表、VOPC、拒绝扩展流与通信图。
- [uml/03-interaction/sequence-diagrams.drawio](uml/03-interaction/sequence-diagrams.drawio)：UC-03/UC-04 顺序图 draw.io 审阅件。
- [uml/03-interaction/sequence-UC-04-A1.drawio](uml/03-interaction/sequence-UC-04-A1.drawio) / [communication-UC-04-A1.drawio](uml/03-interaction/communication-UC-04-A1.drawio)：拒绝扩展流的顺序图与等价通信图。
- [uml/04-behavior/behavior-model.md](uml/04-behavior/behavior-model.md)：G4 活动图/状态机、动作表、转移表与自检。
- [uml/04-behavior/state-Proposal.drawio](uml/04-behavior/state-Proposal.drawio) / [activity-UC-04-create.drawio](uml/04-behavior/activity-UC-04-create.drawio)：行为模型 draw.io 审阅件。
- [uml/05-data/data-model.md](uml/05-data/data-model.md)：G5 表/字段/主外键/3NF。
- [uml/05-data/erd.drawio](uml/05-data/erd.drawio)：ERD draw.io 审阅件；PlantUML 语义源同目录。
- [uml/06-architecture/architecture-model.md](uml/06-architecture/architecture-model.md)：G6 包/组件/部署、接口/端口与 NFR 落点。
- [uml/06-architecture/architecture.drawio](uml/06-architecture/architecture.drawio)：三页架构图 draw.io 审阅件。
- [docs/05-设计一致性审查.md](docs/05-设计一致性审查.md)：2026-12-06 代码—设计—指导书严格审查与遗留偏差。
- [docs/06-测试与评估.md](docs/06-测试与评估.md)：验收记录正文（C01–C20 操作/预期/实际/证据/是否通过）。
- [eval/README.md](eval/README.md)：20 例执行手册；[eval/cases.md](eval/cases.md)：用例清单。
- [AI_DEV_LOG.md](AI_DEV_LOG.md)：10 条关键 AI 协作事件、设计决策与人工验证记录。
- [docs/实验三报告_24计科2班_242806010214_杨肇金.docx](docs/实验三报告_24计科2班_242806010214_杨肇金.docx)：实验报告正文。
- [docs/实验三答辩PPT_24计科2班_242806010214_杨肇金.pptx](docs/实验三答辩PPT_24计科2班_242806010214_杨肇金.pptx)：答辩 PPT。
- [docs/08-答辩材料.md](docs/08-答辩材料.md)：讲稿、演示脚本与高频问答。
- [DEPLOY.md](DEPLOY.md)：Docker + Caddy + Basic Auth 上线指南与验收清单。
- [docs/schemas/](docs/schemas/)：机器可读的输入、输出与统一信封 schema。

## 12. 参考

- 《软件工程》实验指导书 4.1–4.8 节、附录 C。
- 课程知识库：UML 图速查、文档模板速查、软件测试与质量保障。
