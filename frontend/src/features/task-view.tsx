"use client";

import { DiffViewer } from "@/components/diff-viewer";
import { QueryState } from "@/components/page";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { Card, CardTitle } from "@/components/ui/card";
import { useApi, useTaskEvents } from "@/hooks/queries";
import { api } from "@/services/api";
import type { Approval, Task } from "@/types";
import { ApprovalCard } from "./approval-card";
import { AnalysisCard, CheckList, FindingCard } from "./results";

const ACTIVE = ["pending", "running", "waiting_approval"];

export function TaskView({ taskId }: { taskId: string }) {
  const query = useApi<Task>(`/agent/tasks/${taskId}`, 4000);
  const task = query.data;
  const events = useTaskEvents(taskId, task?.status);
  const approvals = useApi<Approval[]>("/approvals?limit=100", 4000).data ?? [];
  if (!task) return <QueryState query={query} />;
  const result = task.result;
  const mine = approvals.filter((a) => a.task_id === task.id && a.status === "pending");

  return (
    <div className="space-y-4">
      <Card className="space-y-2">
        <div className="flex flex-wrap items-center gap-2">
          <Badge>{task.status}</Badge>
          <Badge tone="neutral">{task.kind}</Badge>
          {ACTIVE.includes(task.status) && (
            <Button
              size="sm"
              variant="danger"
              className="ml-auto"
              onClick={() => api(`/agent/tasks/${task.id}/cancel`, {}).then(() => query.refetch())}
            >
              Cancel task
            </Button>
          )}
          {task.status === "interrupted" && (
            <Button
              size="sm"
              className="ml-auto"
              onClick={() => api(`/agent/tasks/${task.id}/resume`, {}).then(() => query.refetch())}
            >
              Resume
            </Button>
          )}
        </div>
        <p className="text-sm">{task.request}</p>
        {task.error && <p role="alert" className="text-sm text-danger">{task.error}</p>}
        {result?.stopped && <p className="text-sm text-warning">Stopped: {result.stopped}</p>}
      </Card>

      <Card>
        <CardTitle>Activity</CardTitle>
        <ol className="max-h-64 space-y-1 overflow-auto text-sm" aria-live="polite">
          {events.map((event) => (
            <li key={event.id} className="flex gap-3">
              <time className="shrink-0 font-mono text-xs text-muted-foreground">
                {new Date(event.created_at).toLocaleTimeString()}
              </time>
              <span className="min-w-0 break-words">{event.message}</span>
            </li>
          ))}
        </ol>
      </Card>

      {mine.map((approval) => <ApprovalCard key={approval.id} approval={approval} />)}

      {result?.plan && (
        <Card>
          <CardTitle>Plan</CardTitle>
          <p className="text-sm">{result.plan.summary}</p>
          <ol className="mt-2 list-inside list-decimal text-sm">
            {result.plan.steps.map((step) => <li key={step}>{step}</li>)}
          </ol>
        </Card>
      )}
      {result?.answer && (
        <Card>
          <CardTitle>Answer</CardTitle>
          <p className="whitespace-pre-wrap text-sm">{result.answer}</p>
        </Card>
      )}
      {result?.findings?.map((f, i) => <FindingCard key={i} finding={f} />)}
      {result?.analyses?.map((a) => <AnalysisCard key={a.number} analysis={a} />)}
      {result?.review && (
        <>
          <Card>
            <CardTitle>Review: {result.review.verdict.replaceAll("_", " ")}</CardTitle>
            <p className="whitespace-pre-wrap text-sm">{result.review.summary}</p>
          </Card>
          {result.review.findings.map((f, i) => <FindingCard key={i} finding={f} />)}
          {result.diff && <DiffViewer diff={result.diff} />}
        </>
      )}
      {!!result?.checks?.length && (
        <Card>
          <CardTitle>Checks</CardTitle>
          <CheckList checks={result.checks} />
          {!!result.unverified_checks?.length && (
            <p className="mt-2 text-sm text-warning">
              Not verified (skipped): {result.unverified_checks.join(", ")}
            </p>
          )}
        </Card>
      )}
      {!!result?.files_inspected?.length && (
        <Card>
          <CardTitle>Files inspected</CardTitle>
          <ul className="flex flex-wrap gap-2 font-mono text-xs text-muted-foreground">
            {result.files_inspected.map((path) => <li key={path}>{path}</li>)}
          </ul>
        </Card>
      )}
    </div>
  );
}
