# v2 UI 实测证据（2026-12-14）

环境：本地 Flask + 脚本化 LLM；Chrome 无头（Playwright），视口 1440×900。

| 截图 | 验证点 |
| --- | --- |
| [UI-01-长对话与Markdown.png](UI-01-长对话与Markdown.png) | 长 Markdown 回复（标题/列表/表格/代码块/引用）正常渲染；输入框与发送键固定在底部；消息区独立滚动 |
| [UI-02-批量延期提案卡.png](UI-02-批量延期提案卡.png) | 3 次 reschedule_task 合并为“延期任务（3 项）”卡片，条目字段可读 |
| [UI-03-确认后待办刷新.png](UI-03-确认后待办刷新.png) | 点击确认后 3 条任务截止日更新为 12-22 / 12-23 / 12-24，并追加执行结果消息；输入区仍固定 |

DOM 实测：composer top=811 / bottom=900（视口高 900）；`.messages` scrollHeight 943→1576，clientHeight 762；Markdown 检测 h2/strong/table/pre/li 均为 true，原始 `**` 为 false。
