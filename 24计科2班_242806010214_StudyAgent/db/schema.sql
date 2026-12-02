PRAGMA foreign_keys = ON;
PRAGMA user_version = 1;

CREATE TABLE IF NOT EXISTS assignments (
    assignment_id INTEGER PRIMARY KEY AUTOINCREMENT,
    course        TEXT    NOT NULL CHECK (length(trim(course)) BETWEEN 1 AND 60),
    title         TEXT    NOT NULL CHECK (length(trim(title)) BETWEEN 1 AND 100),
    description   TEXT    NOT NULL DEFAULT '' CHECK (length(description) <= 1000),
    due_at        TEXT    NOT NULL CHECK (due_at GLOB '[0-9][0-9][0-9][0-9]-[0-9][0-9]-[0-9][0-9]'),
    status        TEXT    NOT NULL DEFAULT 'pending' CHECK (status IN ('pending', 'submitted')),
    created_at    TEXT    NOT NULL DEFAULT (strftime('%Y-%m-%dT%H:%M:%SZ', 'now')),
    updated_at    TEXT    NOT NULL DEFAULT (strftime('%Y-%m-%dT%H:%M:%SZ', 'now'))
);

CREATE TABLE IF NOT EXISTS tasks (
    task_id       INTEGER PRIMARY KEY AUTOINCREMENT,
    title         TEXT    NOT NULL CHECK (length(trim(title)) BETWEEN 1 AND 100),
    course        TEXT    NOT NULL CHECK (length(trim(course)) BETWEEN 1 AND 60),
    due_at        TEXT    NOT NULL CHECK (due_at GLOB '[0-9][0-9][0-9][0-9]-[0-9][0-9]-[0-9][0-9]'),
    priority      TEXT    NOT NULL DEFAULT 'medium' CHECK (priority IN ('high', 'medium', 'low')),
    status        TEXT    NOT NULL DEFAULT 'todo' CHECK (status IN ('todo', 'doing', 'done')),
    created_at    TEXT    NOT NULL DEFAULT (strftime('%Y-%m-%dT%H:%M:%SZ', 'now')),
    updated_at    TEXT    NOT NULL DEFAULT (strftime('%Y-%m-%dT%H:%M:%SZ', 'now'))
);

CREATE INDEX IF NOT EXISTS idx_assignments_course ON assignments (course);
CREATE INDEX IF NOT EXISTS idx_assignments_due_at ON assignments (due_at);
CREATE INDEX IF NOT EXISTS idx_assignments_status ON assignments (status);

CREATE INDEX IF NOT EXISTS idx_tasks_status ON tasks (status);
CREATE INDEX IF NOT EXISTS idx_tasks_course ON tasks (course);
CREATE INDEX IF NOT EXISTS idx_tasks_due_at ON tasks (due_at);

CREATE UNIQUE INDEX IF NOT EXISTS ux_tasks_dedupe
    ON tasks (lower(trim(title)), lower(trim(course)), due_at);
