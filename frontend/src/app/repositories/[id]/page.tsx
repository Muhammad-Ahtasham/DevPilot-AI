"use client";

import { useParams, useRouter } from "next/navigation";
import { useState } from "react";
import { PageTitle, QueryState } from "@/components/page";
import { LocalChanges } from "@/features/local-changes";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { Card, CardTitle } from "@/components/ui/card";
import { useApi, useStartTask } from "@/hooks/queries";
import { api } from "@/services/api";
import type { Branch, Commit, Issue, PullRequest, Repository, Task } from "@/types";

const TABS = ["Files", "Branches", "Commits", "Issues", "Pull requests", "Analyses"] as const;

export default function RepositoryPage() {
  const { id } = useParams<{ id: string }>();
  const router = useRouter();
  const [tab, setTab] = useState<(typeof TABS)[number]>("Files");
  const base = `/repositories/${id}`;
  const repository = useApi<Repository>(base);
  const files = useApi<string[]>(tab === "Files" ? `${base}/structure` : null);
  const branches = useApi<Branch[]>(tab === "Branches" ? `${base}/branches` : null);
  const commits = useApi<Commit[]>(tab === "Commits" ? `${base}/commits` : null);
  const issues = useApi<Issue[]>(tab === "Issues" ? `${base}/issues` : null);
  const pulls = useApi<PullRequest[]>(tab === "Pull requests" ? `${base}/pull-requests` : null);
  const tasks = useApi<Task[]>(tab === "Analyses" ? `/agent/tasks?repository_id=${id}` : null);
  const start = useStartTask((task) => router.push(`/assistant?task=${task.id}`));
  const active = { Files: files, Branches: branches, Commits: commits, Issues: issues,
    "Pull requests": pulls, Analyses: tasks }[tab];
  const data = repository.data;

  return (
    <>
      <QueryState query={repository} />
      {data && (
        <>
          <div className="flex flex-wrap items-start justify-between gap-3">
            <PageTitle title={data.full_name} description={data.description ?? undefined} />
            <div className="flex gap-2">
              <Button
                onClick={() =>
                  start.mutate({ repository_id: id, request: "Explain the architecture" })
                }
              >
                Explain architecture
              </Button>
              <Button
                variant="danger"
                onClick={() =>
                  api(base, undefined, "DELETE").then(() => router.push("/repositories"))
                }
              >
                Disconnect
              </Button>
            </div>
          </div>
          <div className="flex flex-wrap gap-2">
            <Badge tone="neutral">{data.visibility}</Badge>
            <Badge tone="info">{data.language ?? "unknown"}</Badge>
            <Badge tone="neutral">{`branch ${data.branch}`}</Badge>
            <Badge tone="neutral">{`default ${data.default_branch}`}</Badge>
          </div>
        </>
      )}
      <div role="tablist" className="flex gap-1 overflow-x-auto border-b">
        {TABS.map((name) => (
          <button
            key={name}
            role="tab"
            aria-selected={tab === name}
            onClick={() => setTab(name)}
            className={`whitespace-nowrap border-b-2 px-3 py-2 text-sm ${
              tab === name ? "border-primary" : "border-transparent text-muted-foreground"
            }`}
          >
            {name}
          </button>
        ))}
      </div>
      <LocalChanges base={base} />
      <QueryState query={active} />
      <Card>
        <CardTitle>{tab}</CardTitle>
        <ul className="max-h-[32rem] space-y-1 overflow-auto text-sm">
          {tab === "Files" &&
            files.data?.map((path) => (
              <li
                key={path}
                className="font-mono text-xs"
                style={{ paddingLeft: `${(path.replace(/\/$/, "").split("/").length - 1) * 1}rem` }}
              >
                {path.replace(/\/$/, "").split("/").pop()}
                {path.endsWith("/") && "/"}
              </li>
            ))}
          {tab === "Branches" &&
            branches.data?.map((b) => (
              <li key={b.name} className="flex gap-2">
                <span className="font-mono">{b.name}</span>
                {b.protected && <Badge tone="warning">protected</Badge>}
              </li>
            ))}
          {tab === "Commits" &&
            commits.data?.map((c) => (
              <li key={c.sha}>
                <span className="font-mono text-xs text-muted-foreground">{c.sha.slice(0, 7)}</span>{" "}
                {c.message.split("\n")[0]}
              </li>
            ))}
          {tab === "Issues" &&
            issues.data?.map((i) => <li key={i.number}>#{i.number} {i.title}</li>)}
          {tab === "Pull requests" &&
            pulls.data?.map((p) => (
              <li key={p.number}>#{p.number} {p.title} ({p.head} → {p.base})</li>
            ))}
          {tab === "Analyses" &&
            tasks.data?.map((t) => (
              <li key={t.id} className="flex items-center gap-2">
                <Badge>{t.status}</Badge>
                <a className="truncate underline" href={`/assistant?task=${t.id}`}>{t.request}</a>
              </li>
            ))}
          {active.data?.length === 0 && <li className="text-muted-foreground">Nothing here.</li>}
        </ul>
      </Card>
    </>
  );
}
