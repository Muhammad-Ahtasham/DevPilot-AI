"use client";

import { useRouter } from "next/navigation";
import { Empty, PageTitle, QueryState } from "@/components/page";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { Card } from "@/components/ui/card";
import { useApi, useSelectedRepository, useStartTask } from "@/hooks/queries";
import type { Issue } from "@/types";

export default function IssuesPage() {
  const router = useRouter();
  const { repository } = useSelectedRepository();
  const query = useApi<Issue[]>(repository ? `/repositories/${repository.id}/issues` : null);
  const start = useStartTask((task) => router.push(`/assistant?task=${task.id}`));
  const run = (kind: string, issue: Issue) =>
    start.mutate({
      repository_id: repository!.id,
      kind,
      issue_number: issue.number,
      request: `${kind === "bug_fix" ? "Fix" : "Investigate"} issue #${issue.number}: ${issue.title}`,
    });

  return (
    <>
      <PageTitle title="Issues" description="Open GitHub issues. Fixes are proposed for approval." />
      {!repository && <Empty>Connect a repository first.</Empty>}
      <QueryState query={query} />
      {start.error && <p role="alert" className="text-sm text-danger">{start.error.message}</p>}
      {query.data?.length === 0 && <Empty>No open issues.</Empty>}
      {query.data?.map((issue) => (
        <Card key={issue.number} className="space-y-2">
          <div className="flex flex-wrap items-center gap-2">
            <h2 className="font-medium">#{issue.number} {issue.title}</h2>
            {issue.labels.map((l) => <Badge key={l} tone="info">{l}</Badge>)}
          </div>
          <p className="line-clamp-3 whitespace-pre-wrap text-sm text-muted-foreground">
            {issue.body}
          </p>
          <div className="flex gap-2">
            <Button size="sm" variant="outline" onClick={() => run("issue_analysis", issue)}>
              Investigate
            </Button>
            <Button size="sm" onClick={() => run("bug_fix", issue)}>Fix with AI</Button>
          </div>
        </Card>
      ))}
    </>
  );
}
