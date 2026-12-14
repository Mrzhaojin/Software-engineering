-- v2.0: task dedupe must be per tenant, not global
DROP INDEX IF EXISTS ux_tasks_dedupe;
CREATE UNIQUE INDEX IF NOT EXISTS ux_tasks_tenant_dedupe
  ON tasks (tenant_id, lower(trim(title)), lower(trim(course)), due_at)
  WHERE tenant_id IS NOT NULL;
