"use client";

import { useState } from "react";
import { Empty, PageTitle } from "@/components/page";
import { Button } from "@/components/ui/button";
import { TaskView } from "@/features/task-view";
import { useApi, useSelectedRepository, useStartTask } from "@/hooks/queries";
import type { Task } from "@/types";

export default function AnalysisPage() {
  const { repository } = useSelectedRepository();
  const [started, setStarted] = useState<Task | null>(null);
  const tasks = useApi<Task[]>(
    repository ? `/agent/tasks?repository_id=${repository.id}&limit=100` : null,
  );
  const latest =
    started?.repository_id === repository?.id && started
      ? started
      : tasks.data?.find((t) => t.kind === "bug_detection");
  const start = useStartTask(setStarted);

  return (
    <>
      <PageTitle
        title="Code Analysis"
        description="Check results are confirmed. Model findings are only potential until you verify them."
      />
      <Button
        disabled={!repository || start.isPending}
        onClick={() =>
          start.mutate({
            repository_id: repository!.id,
            kind: "bug_detection",
            request: "Find bugs, security problems and code quality issues",
          })
        }
      >
        Run analysis
      </Button>
      {start.error && <p role="alert" className="text-sm text-danger">{start.error.message}</p>}
      {latest ? <TaskView key={latest.id} taskId={latest.id} /> : <Empty>No analysis yet.</Empty>}
    </>
  );
}
