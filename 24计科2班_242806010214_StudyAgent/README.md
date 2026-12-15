# StudyAgent · 智能学习助理 Agent

> 《软件工程》实验三（项目难度：提高 · 建议周期 5 周）
> 24 计科 2 班 · 242806010214 · 杨肇金

StudyAgent 是一个单 Agent 应用：用户用自然语言提出学习需求，Agent 通过**真实工具调用**查询课程作业与已有待办，结合截止时间与用户可用时间生成学习计划，并在**用户明确确认后**把任务写入本地 SQLite 数据库；v2 进一步支持多会话、任务全生命周期、站内提醒、工具调用记录、登录与多租户。

## 🎬 演示视频（先看这个）

> 实验三 Agent 演示录屏，约 20 分钟；原录制声音偏小，已统一增强音量。建议下载或全屏观看。

### 👉 [点击观看 / 下载演示视频：StudentAgent 演示录屏](docs/StudentAgent演示录屏%28晚上录制声音稍小请放大声观看%29.mp4)

- 视频内容：登录与多会话、查作业/待办、创建待办与确认、批量延期、完成/重开/归档/删除、提醒弹窗与站内通知、工具调用记录页、拒绝确认等安全边界。
- 仓库内为适合 GitHub 的压缩版（1080p、24fps、音量增强）；原始 2.4GB 录像留在作者本地。
- 配套讲解脚本：[docs/12-工具调用演示脚本.md](docs/12-工具调用演示脚本.md)。

## 1. 当前状态

| 项目 | 内容 |
| --- | --- |
| 当前阶段 | 实验三 v2 完成与交付（演示视频已录制，2026-12-16） |
| 界面 | v2 学习工作台 `/v2`（登录、多会话、任务/提醒/通知、提案确认）＋ 工具调用记录 `/v2/tools` |
| 已完成 | G0–G6 建模；v1 基线 + v2 认证/多租户、14 个 Agent 工具、持久化提案、多会话、站内提醒、CSRF/限流、工具透明、Markdown、批量延期；v1 53 条 + v2 36 条 pytest；20 例验收与截图；演示视频；`AI_DEV_LOG.md`；实验报告与答辩 PPT |
| 合格线 | 20 例端到端评估 ≥ 16 例通过；未经确认的写入次数 = 0；工具故障不得编造成功 |

> 本实验不要求部署；项目按本地方式复现（见“快速开始”）。v1 的 20 例验收 C01–C20 已归档；v2 工具调用、提醒、多会话与 UI 修复的演示见上方视频与 `docs/12`。真实模型调用需在 `.env` 中配置自己的 `DEEPSEEK_API_KEY`。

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

## 3. 工具能力（v1 必做 3 个 + v2 扩展 11 个，共 14 个）

| 类别 | 工具 | 状态 |
| --- | --- | --- |
| 必做读（v1） | `get_assignments`、`get_tasks` | ✅ 已实现并测试 |
| 必做写（v1） | `create_task` | ✅ 已实现并测试（提案确认后写入） |
| v2 查询 | `get_task_detail`、`list_reminders` | ✅ |
| v2 任务写 | `update_task`、`reschedule_task`、`complete_task`、`reopen_task`、`archive_task`、`delete_task` | ✅ |
| v2 提醒写 | `set_reminder`、`snooze_reminder`、`cancel_reminder` | ✅ |

所有 Agent 写操作先返回 `CONFIRMATION_REQUIRED` 并生成确认卡片，确认后才写库；同会话同操作（如批量延期）会合并成一个多条目提案；删除需二次确认。完整演示口令与 JSON 示例见 [docs/12-工具调用演示脚本.md](docs/12-工具调用演示脚本.md)。选做 `search_materials` 未实现。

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
├── ui/                 # ChatController 边界/用例编排
├── agent/              # AgentLoop、ProposalCoordinator、LLM、会话、日志
├── tools/              # v1 3 个 + v2 扩展 11 个（共 14 个）、ToolRegistry、schema
├── domain/             # Assignment/Task 领域实体
├── runtime/            # 用户确认状态机
├── db/                 # schema.sql、seed.sql、init.py、repositories.py、sample.db
├── templates/          # v2 工作台、登录页、工具调用记录页
├── static/             # v1 页面样式与交互（v2 使用内联样式）
├── tests/              # 89 条 pytest（v1 53 + v2 36，已通过）
├── eval/               # 20 例用例、评分脚本、记录模板、故障注入服务
├── docs/               # 需求、设计、报告、演示视频、工具演示脚本与证据
│   └── StudentAgent演示录屏(晚上录制声音稍小请放大声观看).mp4  # 演示视频（压缩版，音量已增强）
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
Set-ExecutionPolicy -Scope Process -ExecutionPolicy Bypass
.venv\Scripts\Activate.ps1
# 清空当前窗口的代理环境变量
set http_proxy=
set https_proxy=
pip install -r requirements.txt -i https://mirrors.aliyun.com/pypi/simple/ --no-cache-dir
Copy-Item .env.example .env
notepad .env
python -m db.init --reset
python -m db.migrate --db db/studyagent.db --username legacy --password "替换为强密码" --invite-code "INV-2026"
$env:STUDYAGENT_AUTH_ENABLED="1"
$env:STUDYAGENT_SECRET_KEY="替换为随机长字符串"
$env:STUDYAGENT_REMINDER_LOOP="1"
python app.py
```

macOS / Linux 将激活命令换成 `source .venv/bin/activate`，复制命令换成 `cp .env.example .env`。

在 `.env` 中填入 `DEEPSEEK_API_KEY`（或设置同名环境变量），然后打开 <http://127.0.0.1:5000>。**v2 认证默认开启**：根路径 `/` 会跳转到 `/login`，登录后进入 `/v2`；只有显式设置 `STUDYAGENT_AUTH_ENABLED=0` 才会回退到 v1 旧页面（仅调试/回归测试用）。未配置 Key 时页面会显示提示，聊天会返回“模型未配置”，不会编造回答。

> 为什么是 `5000`：`.env` 默认 `HOST=127.0.0.1`、`PORT=5000`，Flask 直接绑定本机 5000；本实验不要求部署。

另开终端运行测试：

```powershell
python -m pytest
```

应显示 89 条测试全部通过（v1 53 + v2 36）。`python -m db.init --reset` 会重建 `db/studyagent.db` 并导入示例种子数据；v2 表需再执行 `python -m db.migrate`。

### 日常启动 / 重启（不需要重跑复现文档）

复现文档里的 `db.init --reset`、`db.migrate`、`pip install` 只在**首次搭建或数据库结构升级**时执行，日常重启不要重复：

1. 在运行 `python app.py` 的终端按 `Ctrl+C` 停掉旧进程；
2. 同一终端直接执行：

```powershell
.venv\Scripts\Activate.ps1   # 如果该终端已激活可跳过
python app.py
```

3. 浏览器打开 `/v2`，按 `Ctrl+F5` 刷新（或普通刷新；服务端已返回 `no-store`）。

**哪些操作不要做**
- 不要日常执行 `python -m db.init --reset`：会清空 `db/studyagent.db` 里的用户、待办、会话；
- 不要日常执行 `db.migrate`：只有新增迁移 SQL 时才需要；重复执行是幂等的，但没必要；
- 不需要重新注册账号、不需要重新复制文件。

**让重启更省事**：把启动参数写进 `.env`（已在 `.gitignore`，不要提交），之后只需 `python app.py`：

```dotenv
DEEPSEEK_API_KEY=你的Key
STUDYAGENT_AUTH_ENABLED=1
STUDYAGENT_SECRET_KEY=随机长字符串
STUDYAGENT_REMINDER_LOOP=1
```

- 判断是否加载到新页面：看 `/v2` 左下角 **UI 2026-12-15a**；看不到就是旧进程/旧缓存；
- 打开 `http://127.0.0.1:5000/` 应该直接进入 `/login` 或 `/v2`，不会出现旧的 v1 聊天页。

### Web 使用

1. 在输入框描述需求，例如“我下周有三门课作业，帮我看看截止日期，再结合每天 2 小时制定计划”。
2. 需要写入待办时，回复会附上计划卡片，卡片显示 `proposal_id`、条目和到期时间。
3. 点击“确认创建”才会写库；点击“拒绝”不会写入；已确认但未写完可点“继续创建”。
4. v1 会话与未确认提案仍在内存；v2 的会话、消息、提案、任务、提醒均落 SQLite，重启不丢。

### v2 工作台（登录/多租户/多会话/提醒）

1. **仅首次**按上面的顺序执行 `db.init --reset` → `db.migrate`，迁移脚本会创建默认租户/用户并打印邀请码；之后重启只执行 `python app.py`。
2. 启动前设置 `STUDYAGENT_AUTH_ENABLED=1`、`STUDYAGENT_SECRET_KEY`、`STUDYAGENT_REMINDER_LOOP=1`；本地 HTTP 演示保持 `STUDYAGENT_COOKIE_SECURE=0`。
3. 打开 `http://127.0.0.1:5000/`，未登录会自动跳到 `/login`；用默认账号或邀请码注册后进入 `/v2`。`/` 不再展示 v1 旧页面，只保留新工作台入口。
4. `/v2` 支持：新建/切换会话、持久化聊天、任务列表、提案确认/拒绝、设置提醒、扫描提醒、通知已读、工具轨迹详情、浏览器通知授权。刷新页面会恢复上次会话，**不会自动新建会话**；只有点击“新建会话”才会创建。
   - 新注册用户默认从默认租户复制 4 条演示待办（截止日按当天刷新）；设置 `STUDYAGENT_SEED_NEW_TENANT=0` 可关闭。
   - 刷新后会恢复当前会话的待确认提案卡片；直接输入“确认”或“确认执行”会执行该提案，不会让模型再生成一个新提案；卡片按字段展示，不再显示原始 JSON。
   - 输入区固定在底部，对话区独立上下滚动；删除操作需二次确认。
   - Agent 回复支持 Markdown（标题、加粗、列表、代码块、表格、链接等）；用户消息按纯文本显示。
   - 提醒：点任务“设提醒”打开时间选择器（本地时区），保存转 UTC；“提醒”区显示待发送/已发送及本地时间，可取消；“扫描”立即检查；后台默认每分钟扫描。
5. 工具调用独立页面：`/v2/tools`，可按会话/状态筛选，查看调用次数、成功/待确认/失败、耗时和每条参数/结果。待确认是生成提案但未写库；确认后会追加成功记录。
6. 主要接口：`/api/v2/sessions`、`/api/v2/chat`、`/api/v2/tasks`、`/api/v2/proposals/<id>/confirm`、`/api/v2/reminders`、`/api/v2/notifications`、`/api/v2/tool-calls`。
7. CSRF：前端会自动获取 `/api/auth/csrf` 并带 `X-CSRF-Token`；接口调用方也必须带；登录失败 5 分钟 8 次限流。

### v2 工具矩阵与实测结果

v2 共 14 个 Agent 工具，全部已接入 `build_v2_registry()` 与 `V2_TOOL_DEFINITIONS`：

| 类型 | 工具 |
| --- | --- |
| 读 | `get_assignments`、`get_tasks`、`get_task_detail`、`list_reminders` |
| 任务写 | `create_task`、`update_task`、`reschedule_task`、`complete_task`、`reopen_task`、`archive_task`、`delete_task` |
| 提醒写 | `set_reminder`、`snooze_reminder`、`cancel_reminder` |

规则：写工具第一次调用只返回 `CONFIRMATION_REQUIRED` 和待确认提案，不写库；同一轮同一操作的多次调用（如把 3 个未完成任务都延期）会合并成一个多条目提案；用户在卡片确认后一次性执行全部条目。

**已执行的自动化与真实浏览器验证（2026-12-14）**

- `pytest` 共 **89 条通过**（v1 53 + v2 36）。
- `tests/test_v2_tool_matrix.py`：逐一验证 14 个工具；任务 CRUD/延期/完成/重开/归档/删除与提醒设置/查询/延后/取消均真实落库，且确认前不写。
- `tests/test_v2_batch_reschedule.py`：验证 v2 系统提示包含写工具，且 3 次 `reschedule_task` 合并为 1 个 3 条目提案；确认后 3 条任务截止日全部更新。
- `tests/test_v2_proposal_confirm.py`、`test_v2_chat_history.py`：验证卡片确认、手打“确认”、刷新恢复提案、第二轮历史不再 422。
- **Chrome 1440×900 实际页面测试**：长对话后 `.composer` 仍在视口底部（top=811 / bottom=900），消息区独立滚动（scrollHeight > clientHeight）；Markdown 渲染出 h2/strong/table/pre/li 且无原始 `**`；3 条延期提案卡片可确认，确认后待办正确刷新。截图见 [docs/evidence/v2/](docs/evidence/v2/)。
- 注意：仓库未保存真实模型 API Key；UI 端到端使用脚本化 LLM 验证流程，真实 DeepSeek 工具选择由 v2 系统提示 + 工具 schema 驱动，配置 Key 后可复现检查。

### v2 常见问题排查

- **新账号登录后待办为空**：正常新注册会自动复制演示待办；若是修复前创建的旧账号，可执行：
  ```powershell
  python -m db.seed_tenant --db db/studyagent.db --username student_01 --from-tenant 1 --refresh-due
  ```
  把演示任务复制到该账号并刷新截止日。
- **第二轮对话报 HTTP 422**：旧版本把孤立的 `tool` 消息回放给模型。已修复：历史只回放非空 user/assistant 文本，不再回放 tool/空 assistant；重启应用后重试会话即可。
- **工具调用失败**：看 `logs/agent.jsonl` 的 `llm_error` / `tool_call` 事件；`/v2` 点“查看工具详情”看参数与结果。
- **提醒不弹**：先看左下角版本是否为 **UI 2026-12-15a**；新弹窗按**本地时间**填写并转 UTC 存储，例如本地 21:00 → 存 `13:00Z`，不是 `21:00Z`。`STUDYAGENT_REMINDER_LOOP` 现在默认开启（设为 0 才关闭），也可在“提醒”区点“扫描”。浏览器通知需要 HTTPS 或 localhost。
- **历史提醒时间不对**：旧版弹窗让用户填 ISO/UTC，填 `2026-12-14T21:00:00Z` 实际是本地次日 05:00；本次已修正本地数据中的 2 条旧提醒（20:52/21:00 本地）并生成通知，新提醒请用弹窗选择本地时间。
- **页面看起来还是旧样式/Markdown 不生效/输入框仍消失**：先看左下角版本标记是否为 **UI 2026-12-15a**。若不是，说明进程未重启或浏览器用了旧缓存：重启 `python app.py`，再按 `Ctrl+F5`；服务端已对 `/v2` 返回 `Cache-Control: no-store`。
- **Agent 突然道歉说“上一条回复有误/之前提案 ID 无效”**：这是内部校验重试的措辞泄露；已过滤历史中的提案/确认/内部校验消息，并要求重试提示对用户不可见；新版不再出现。
- **让 Agent 取消提醒，却说“没有待触发提醒”，但右侧明明有待发送**：旧版模型凭历史旧工具结果回答；现在涉及提醒状态/取消时必须先调 `list_reminders`，未调用会强制重试，仍不调用则明确提示未查询/未取消；同时过滤历史中的旧提案/旧状态文本。
- **Agent 说“已生成待确认提案/请在卡片确认”但没有卡片**：旧版会出现模型不调用写工具、只口头声称已生成提案的幻觉；现在系统会校验并自动重试一次（强制调用对应工具）；若仍无提案，改为明确提示“未生成可确认提案/未写入”，不会让你空点确认。没有待确认提案时输入“确认”也不会再交给模型自由发挥，而是直接提示未执行。
- **Agent 不能延期/修改未完成任务**：旧版系统提示仍写着“没有修改/删除工具”，且多个延期请求会互相覆盖提案；已修复。重试后应看到“延期任务（N 项）”卡片，点击“确认执行（N 项）”。若仍失败，到 `/v2/tools` 看 `reschedule_task` 的返回和错误码。
- **确认后工具调用页仍显示“失败”**：`CONFIRMATION_REQUIRED` 是“待确认”阶段，不是失败；现在工具页显示黄色“待确认”，确认写库后会追加一条绿色“成功”记录。历史已确认的数据可补录：`python -m db.backfill_tool_traces --db db/studyagent.db`。

## 8. 测试与评估

- **自动化测试**：`pytest` 89 条（v1 53 + v2 36），覆盖数据库约束、Tool/Registry、Repository、ProposalCoordinator、Agent 循环、Web 接口、v2 迁移/认证/CSRF/限流/租户隔离/任务与提醒工具/持久化提案/多会话/站内提醒、重复/过期/异常路径。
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

- `AI_DEV_LOG.md`：记录 20 条关键协作事件（时间/版本、关键指令、AI 产出与问题、人工判断与验证）。
- Git：按里程碑提交，保证每个阶段可复现；关键版本打标签。
- 提交材料：源代码、14 个工具接口与演示脚本、数据库样本与迁移脚本、测试结果与工具轨迹、演示视频、`AI_DEV_LOG.md`、实验报告。

## 11. 设计文档

- [docs/README.md](docs/README.md)：文档索引与约定。
- [docs/01-工具接口说明.md](docs/01-工具接口说明.md)：v1 必做 3 个工具的 JSON Schema、错误码、确认协议与 20 例映射（v2 扩展见 docs/12 与 docs/schemas/）。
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
- [AI_DEV_LOG.md](AI_DEV_LOG.md)：20 条关键 AI 协作事件、设计决策与人工验证记录。
- [docs/实验三报告_24计科2班_242806010214_杨肇金.docx](docs/实验三报告_24计科2班_242806010214_杨肇金.docx)：实验报告正文。
- [docs/实验三答辩PPT_24计科2班_242806010214_杨肇金.pptx](docs/实验三答辩PPT_24计科2班_242806010214_杨肇金.pptx)：答辩 PPT。
- [docs/08-答辩材料.md](docs/08-答辩材料.md)：讲稿、演示脚本与高频问答。
- [docs/09-Agent优化设计方案.md](docs/09-Agent优化设计方案.md)：v2 优化设计方案（评审稿，未编码）。
- [docs/10-v2用例与类模型.md](docs/10-v2用例与类模型.md)：v2 用例目录、核心类与数据表（评审稿）。
- [uml/v2/01-use-case/use-case-diagram.drawio](uml/v2/01-use-case/use-case-diagram.drawio)：v2 用例图 draw.io 审阅件。
- [uml/v2/02-static/class-diagram.drawio](uml/v2/02-static/class-diagram.drawio)：v2 核心类图 draw.io 审阅件。
- [uml/v2/03-interaction/sequence-diagrams-v2.drawio](uml/v2/03-interaction/sequence-diagrams-v2.drawio)：v2 顺序图三页 draw.io 审阅件。
- [docs/11-v2编码与迁移.md](docs/11-v2编码与迁移.md)：v2 迁移、认证、工具、会话、提醒与排障记录。
- [docs/12-工具调用演示脚本.md](docs/12-工具调用演示脚本.md)：面向老师的 14 工具演示脚本、真实调用 JSON、安全点与问答。
- [docs/StudentAgent演示录屏%28晚上录制声音稍小请放大声观看%29.mp4](docs/StudentAgent演示录屏%28晚上录制声音稍小请放大声观看%29.mp4)：实验三 Agent 演示录屏（音量已增强）。
- [docs/schemas/](docs/schemas/)：机器可读的输入、输出与统一信封 schema。

## 12. 参考

- 《软件工程》实验指导书 4.1–4.8 节、附录 C。
- 课程知识库：UML 图速查、文档模板速查、软件测试与质量保障。