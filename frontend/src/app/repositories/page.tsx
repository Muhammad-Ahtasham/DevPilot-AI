"use client";

import { useMutation, useQueryClient } from "@tanstack/react-query";
import Link from "next/link";
import { useState } from "react";
import { Empty, PageTitle, QueryState } from "@/components/page";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { Card } from "@/components/ui/card";
import { Input } from "@/components/ui/input";
import { useApi } from "@/hooks/queries";
import { api } from "@/services/api";
import { useAppStore } from "@/stores/app";
import type { Repository } from "@/types";

export default function RepositoriesPage() {
  const query = useApi<Repository[]>("/repositories");
  const client = useQueryClient();
  const setRepository = useAppStore((s) => s.setRepository);
  const [value, setValue] = useState("");
  const [branch, setBranch] = useState("");
  const connect = useMutation({
    mutationFn: () =>
      api<Repository>("/repositories/connect", { repository: value, branch: branch || null }),
    onSuccess: (repository) => {
      setRepository(repository.id);
      setValue("");
      setBranch("");
      client.invalidateQueries();
    },
  });

  return (
    <>
      <PageTitle title="Repositories" description="Connect by owner/name or GitHub URL." />
      <Card>
        <form
          className="flex flex-col gap-2 sm:flex-row"
          onSubmit={(e) => {
            e.preventDefault();
            connect.mutate();
          }}
        >
          <Input
            aria-label="Repository"
            placeholder="owner/repository"
            value={value}
            onChange={(e) => setValue(e.target.value)}
            required
          />
          <Input
            aria-label="Branch"
            placeholder="branch (default)"
            className="sm:max-w-48"
            value={branch}
            onChange={(e) => setBranch(e.target.value)}
          />
          <Button disabled={connect.isPending}>
            {connect.isPending ? "Connecting…" : "Connect"}
          </Button>
        </form>
        {connect.error && (
          <p role="alert" className="mt-2 text-sm text-danger">{connect.error.message}</p>
        )}
      </Card>
      <QueryState query={query} />
      {query.data?.length === 0 && <Empty>No repositories connected yet.</Empty>}
      <div className="grid grid-cols-1 gap-3 md:grid-cols-2">
        {query.data?.map((r) => (
          <Link key={r.id} href={`/repositories/${r.id}`} onClick={() => setRepository(r.id)}>
            <Card className="h-full space-y-2 hover:border-primary">
              <div className="flex items-center gap-2">
                <h2 className="truncate font-semibold">{r.full_name}</h2>
                <Badge tone="neutral">{r.visibility}</Badge>
              </div>
              <p className="text-sm text-muted-foreground">{r.description ?? "No description"}</p>
              <p className="text-xs text-muted-foreground">
                {r.language ?? "Unknown language"} · default {r.default_branch}
              </p>
            </Card>
          </Link>
        ))}
      </div>
    </>
  );
}
