"use client";

import { Send } from "lucide-react";
import { useRouter, useSearchParams } from "next/navigation";
import { Suspense, useState } from "react";
import { Empty, PageTitle } from "@/components/page";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { Card } from "@/components/ui/card";
import { Select, Textarea } from "@/components/ui/input";
import { TaskView } from "@/features/task-view";
import { useApi, useSelectedRepository, useStartTask } from "@/hooks/queries";
import { cn, timeAgo } from "@/lib/utils";
import type { Task } from "@/types";

const KINDS = [
  "explore", "issue_analysis", "bug_detection", "bug_fix", "test_generation",
  "readme", "code_review", "pull_request", "create_issue",
];
const EXAMPLES = [
  "Explain the backend architecture",
  "Analyze this repository for bugs",
  "Fix issue #12",
  "Update the README",
  "Review PR #1",
];

function Assistant() {
  const router = useRouter();
  const taskId = useSearchParams().get("task");
  const { repository } = useSelectedRepository();
  const [request, setRequest] = useState("");
  const [kind, setKind] = useState("");
  const tasks = useApi<Task[]>(
    repository ? `/agent/tasks?repository_id=${repository.id}&limit=30` : null,
    5000,
  );
  const start = useStartTask((task) => {
    setRequest("");
    router.push(`/assistant?task=${task.id}`);
  });

  const submit = () => {
    if (!repository || request.trim().length < 3) return;
    start.mutate({ repository_id: repository.id, request, kind: kind || null });
  };

  return (
    <>
      <PageTitle title="AI Assistant" description="Ask about the code or request a change." />
      <Card className="space-y-2">
        <Textarea
          aria-label="Request"
          rows={3}
          placeholder={repository ? "What should DevPilot do?" : "Connect a repository first"}
          value={request}
          disabled={!repository}
          onChange={(e) => setRequest(e.target.value)}
          onKeyDown={(e) => {
            if (e.key === "Enter" && (e.ctrlKey || e.metaKey)) submit();
          }}
        />
        <div className="flex flex-wrap items-center gap-2">
          <Select
            aria-label="Workflow"
            className="w-48"
            value={kind}
            onChange={(e) => setKind(e.target.value)}
          >
            <option value="">Auto-detect workflow</option>
            {KINDS.map((k) => <option key={k} value={k}>{k.replaceAll("_", " ")}</option>)}
          </Select>
          <Button onClick={submit} disabled={!repository || start.isPending}>
            <Send className="h-4 w-4" aria-hidden /> Run
          </Button>
          <div className="flex flex-wrap gap-1">
            {EXAMPLES.map((e) => (
              <Button key={e} size="sm" variant="ghost" onClick={() => setRequest(e)}>{e}</Button>
            ))}
          </div>
        </div>
        {start.error && <p role="alert" className="text-sm text-danger">{start.error.message}</p>}
      </Card>
      <div className="grid grid-cols-1 gap-4 lg:grid-cols-[16rem_minmax(0,1fr)]">
        <ul className="max-h-[36rem] space-y-1 overflow-auto">
          {tasks.data?.map((t) => (
            <li key={t.id}>
              <button
                onClick={() => router.push(`/assistant?task=${t.id}`)}
                aria-current={t.id === taskId}
                className={cn(
                  "w-full rounded-md border p-2 text-left hover:bg-muted",
                  t.id === taskId && "border-primary",
                )}
              >
                <p className="truncate text-sm">{t.request}</p>
                <p className="flex justify-between text-xs text-muted-foreground">
                  <Badge>{t.status}</Badge> {timeAgo(t.created_at)}
                </p>
              </button>
            </li>
          ))}
        </ul>
        <div className="min-w-0">
          {taskId ? <TaskView key={taskId} taskId={taskId} /> : <Empty>Select or start a task.</Empty>}
        </div>
      </div>
    </>
  );
}

export default function AssistantPage() {
  return (
    <Suspense>
      <Assistant />
    </Suspense>
  );
}
