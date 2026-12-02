DELETE FROM tasks;
DELETE FROM assignments;
DELETE FROM sqlite_sequence WHERE name IN ('assignments', 'tasks');

INSERT INTO assignments (assignment_id, course, title, description, due_at, status, created_at, updated_at) VALUES
  (1, '数据结构', '链表实验报告', '实现单链表的基本操作并提交实验报告', '2026-11-09', 'pending', '2026-11-01T08:00:00Z', '2026-11-01T08:00:00Z'),
  (2, '数据库原理', 'SQL综合练习', '完成第 3 章课后 SQL 综合练习', '2026-11-11', 'pending', '2026-11-01T08:00:00Z', '2026-11-01T08:00:00Z'),
  (3, '软件工程', '用例建模作业', '绘制校园活动报名的用例图与用例说明', '2026-11-13', 'pending', '2026-11-01T08:00:00Z', '2026-11-01T08:00:00Z'),
  (4, '操作系统', '进程调度实验', '进程调度实验报告（已提交）', '2026-11-20', 'submitted', '2026-11-01T08:00:00Z', '2026-11-01T08:00:00Z');

INSERT INTO tasks (task_id, title, course, due_at, priority, status, created_at, updated_at) VALUES
  (1, '复习链表基本操作', '数据结构', '2026-11-08', 'high', 'todo', '2026-11-06T08:00:00Z', '2026-11-06T08:00:00Z'),
  (2, '完成 SQL 练习第 1-3 题', '数据库原理', '2026-11-10', 'medium', 'todo', '2026-11-06T08:00:00Z', '2026-11-06T08:00:00Z'),
  (3, '整理用例图笔记', '软件工程', '2026-11-12', 'low', 'done', '2026-11-06T08:00:00Z', '2026-11-06T08:00:00Z'),
  (4, '预习进程调度算法', '操作系统', '2026-11-18', 'high', 'doing', '2026-11-06T08:00:00Z', '2026-11-06T08:00:00Z');
