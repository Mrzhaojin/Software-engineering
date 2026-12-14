-- v2.0: archive support for task lifecycle
ALTER TABLE tasks ADD COLUMN archived_at TEXT;
CREATE INDEX IF NOT EXISTS idx_tasks_tenant_status ON tasks(tenant_id, status, archived_at);
