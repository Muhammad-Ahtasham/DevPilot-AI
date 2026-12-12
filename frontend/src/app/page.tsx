"use client";

import Link from "next/link";
import { Empty, PageTitle, QueryState } from "@/components/page";
import { Card, CardTitle } from "@/components/ui/card";
import { FindingCard } from "@/features/results";
import { useApi, useSelectedRepository } from "@/hooks/queries";
import { timeAgo } from "@/lib/utils";
import type { Overview } from "@/types";

export default function OverviewPage() {
  const query = useApi<Overview>("/overview", 10000);
  const { repositories } = useSelectedRepository();
  const data = query.data;
  const stats = data && [
    ["Connected repositories", data.repositories, "/repositories"],
    ["Analyzed repositories", data.analyzed_repositories, "/analysis"],
    ["Open GitHub issues", data.open_issues ?? "—", "/issues"],
    ["Active agent tasks", data.active_tasks, "/assistant"],
    ["Pending approvals", data.pending_approvals, "/approvals"],
  ] as const;

  return (
    <>
      <PageTitle title="Overview" description="Every write waits for your approval." />
      <QueryState query={query} />
      {stats && (
        <div className="grid grid-cols-2 gap-3 lg:grid-cols-5">
          {stats.map(([label, value, href]) => (
            <Link key={label} href={href}>
              <Card className="h-full hover:border-primary">
                <p className="text-2xl font-semibold">{value}</p>
                <p className="text-xs text-muted-foreground">{label}</p>
              </Card>
            </Link>
          ))}
        </div>
      )}
      {repositories?.length === 0 && (
        <Empty>
          <Link href="/repositories" className="text-primary underline">
            Connect your first repository
          </Link>{" "}
          to get started.
        </Empty>
      )}
      {data && (
        <div className="grid grid-cols-1 gap-4 lg:grid-cols-2">
          <Card>
            <CardTitle>Recent activity</CardTitle>
            <ul className="space-y-2 text-sm">
              {data.recent_activity.map((entry) => (
                <li key={entry.id} className="flex justify-between gap-3">
                  <span className="min-w-0 truncate">
                    <span className="font-mono text-xs">{entry.action}</span> {entry.target}
                  </span>
                  <span className="shrink-0 text-xs text-muted-foreground">
                    {timeAgo(entry.created_at)}
                  </span>
                </li>
              ))}
              {!data.recent_activity.length && (
                <li className="text-muted-foreground">Nothing yet.</li>
              )}
            </ul>
          </Card>
          <div className="space-y-3">
            <h2 className="text-sm font-semibold">Latest findings</h2>
            {data.latest_findings.map((f, i) => <FindingCard key={i} finding={f} />)}
            {!data.latest_findings.length && <Empty>Run a code analysis to see findings.</Empty>}
          </div>
        </div>
      )}
    </>
  );
}
