"use client";

import { useMutation, useQueryClient } from "@tanstack/react-query";
import { useRouter } from "next/navigation";
import { useState } from "react";
import { Empty, PageTitle, QueryState } from "@/components/page";
import { Button } from "@/components/ui/button";
import { Card, CardTitle } from "@/components/ui/card";
import { Input, Textarea } from "@/components/ui/input";
import { useApi, useSelectedRepository, useStartTask } from "@/hooks/queries";
import { api } from "@/services/api";
import type { PullRequest } from "@/types";

export default function PullRequestsPage() {
  const router = useRouter();
  const client = useQueryClient();
  const { repository } = useSelectedRepository();
  const base = repository ? `/repositories/${repository.id}` : null;
  const query = useApi<PullRequest[]>(base && `${base}/pull-requests`);
  const start = useStartTask((task) => router.push(`/assistant?task=${task.id}`));
  const [form, setForm] = useState({ title: "", head: "", body: "" });
  const create = useMutation({
    mutationFn: () =>
      api(`${base}/pull-requests`, { ...form, base: repository!.default_branch }),
    onSuccess: () => {
      client.invalidateQueries();
      router.push("/approvals");
    },
  });

  return (
    <>
      <PageTitle title="Pull Requests" />
      {!repository && <Empty>Connect a repository first.</Empty>}
      <QueryState query={query} />
      {query.data?.length === 0 && <Empty>No open pull requests.</Empty>}
      {query.data?.map((pull) => (
        <Card key={pull.number} className="flex flex-wrap items-center gap-3">
          <div className="min-w-0 flex-1">
            <a href={pull.html_url} target="_blank" rel="noreferrer" className="font-medium underline">
              #{pull.number} {pull.title}
            </a>
            <p className="font-mono text-xs text-muted-foreground">{pull.head} → {pull.base}</p>
          </div>
          <Button
            size="sm"
            onClick={() =>
              start.mutate({
                repository_id: repository!.id,
                kind: "code_review",
                pr_number: pull.number,
                request: `Review PR #${pull.number}`,
              })
            }
          >
            Review with AI
          </Button>
        </Card>
      ))}
      {repository && (
        <Card>
          <CardTitle>Open a pull request (requires approval)</CardTitle>
          <form
            className="space-y-2"
            onSubmit={(e) => {
              e.preventDefault();
              create.mutate();
            }}
          >
            <Input aria-label="Title" placeholder="Title" required value={form.title}
              onChange={(e) => setForm({ ...form, title: e.target.value })} />
            <Input aria-label="Head branch" placeholder="Head branch" required value={form.head}
              onChange={(e) => setForm({ ...form, head: e.target.value })} />
            <Textarea aria-label="Description" placeholder="Description" rows={4} value={form.body}
              onChange={(e) => setForm({ ...form, body: e.target.value })} />
            <Button disabled={create.isPending}>Request approval</Button>
          </form>
          {create.error && <p role="alert" className="text-sm text-danger">{create.error.message}</p>}
        </Card>
      )}
    </>
  );
}
