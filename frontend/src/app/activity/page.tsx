"use client";

import { PageTitle, QueryState } from "@/components/page";
import { Badge } from "@/components/ui/badge";
import { Card, CardTitle } from "@/components/ui/card";
import { useApi } from "@/hooks/queries";
import { timeAgo } from "@/lib/utils";
import type { AuditEntry, GitOperation, Task, ToolExecution } from "@/types";

function Row({ children, at }: { children: React.ReactNode; at: string }) {
  return (
    <li className="flex items-center justify-between gap-3 border-b py-1 last:border-0">
      <span className="flex min-w-0 items-center gap-2">{children}</span>
      <time className="shrink-0 text-xs text-muted-foreground">{timeAgo(at)}</time>
    </li>
  );
}

function Panel({ title, children }: { title: string; children: React.ReactNode }) {
  return (
    <Card>
      <CardTitle>{title}</CardTitle>
      <ul className="max-h-80 overflow-auto text-sm">{children}</ul>
    </Card>
  );
}

export default function ActivityPage() {
  const tasks = useApi<Task[]>("/agent/tasks?limit=50", 8000);
  const tools = useApi<ToolExecution[]>("/activity/tools?limit=100", 8000);
  const git = useApi<GitOperation[]>("/activity/git", 8000);
  const audit = useApi<AuditEntry[]>("/activity/audit?limit=100", 8000);
  return (
    <>
      <PageTitle title="Activity Logs" description="Secrets are redacted before anything is stored." />
      <QueryState query={tools} />
      <div className="grid grid-cols-1 gap-4 lg:grid-cols-2">
        <Panel title="Agent tasks">
          {tasks.data?.map((t) => (
            <Row key={t.id} at={t.created_at}>
              <Badge>{t.status}</Badge>
              <a className="truncate underline" href={`/assistant?task=${t.id}`}>{t.request}</a>
            </Row>
          ))}
        </Panel>
        <Panel title="MCP tool calls">
          {tools.data?.map((t) => (
            <Row key={t.id} at={t.created_at}>
              <Badge tone={t.ok ? "success" : "danger"}>{t.ok ? "ok" : "error"}</Badge>
              <span className="truncate font-mono text-xs" title={t.error ?? undefined}>
                {t.server}.{t.tool} · {t.duration_ms}ms
              </span>
            </Row>
          ))}
        </Panel>
        <Panel title="Git operations">
          {git.data?.map((g) => (
            <Row key={g.id} at={g.created_at}>
              <span className="truncate font-mono text-xs">
                {g.operation} {g.branch} {g.sha?.slice(0, 7)}
              </span>
            </Row>
          ))}
        </Panel>
        <Panel title="Audit trail (approvals, connections, tasks)">
          {audit.data?.map((a) => (
            <Row key={a.id} at={a.created_at}>
              <Badge tone="neutral">{a.actor}</Badge>
              <span className="truncate">
                <span className="font-mono text-xs">{a.action}</span> {a.target}
              </span>
            </Row>
          ))}
        </Panel>
      </div>
    </>
  );
}
