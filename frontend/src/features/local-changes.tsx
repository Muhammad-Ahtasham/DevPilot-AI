"use client";

import { useMutation } from "@tanstack/react-query";
import { useRouter } from "next/navigation";
import { useState } from "react";
import { DiffViewer } from "@/components/diff-viewer";
import { Button } from "@/components/ui/button";
import { Card, CardTitle } from "@/components/ui/card";
import { Input } from "@/components/ui/input";
import { useApi } from "@/hooks/queries";
import { api } from "@/services/api";

type Status = { branch: string | null; head: string; clean: boolean; changes: string[] };

/** The state of the local clone. Both buttons only create approval requests. */
export function LocalChanges({ base }: { base: string }) {
  const router = useRouter();
  const status = useApi<Status>(`${base}/git/status`, 10000);
  const diff = useApi<{ diff: string }>(status.data?.clean === false ? `${base}/git/diff` : null);
  const [message, setMessage] = useState("");
  const propose = useMutation({
    mutationFn: (action: "commit" | "push") =>
      api(`${base}/git/${action}`, action === "commit" ? { message } : {}),
    onSuccess: () => router.push("/approvals"),
  });
  if (!status.data) return null; // not cloned yet

  return (
    <Card className="space-y-3">
      <CardTitle className="mb-0">
        Local clone: {status.data.branch ?? "detached"} @ {status.data.head.slice(0, 7)}
      </CardTitle>
      {status.data.clean ? (
        <p className="text-sm text-muted-foreground">No uncommitted changes.</p>
      ) : (
        <>
          {diff.data && <DiffViewer diff={diff.data.diff} />}
          <form
            className="flex gap-2"
            onSubmit={(e) => {
              e.preventDefault();
              propose.mutate("commit");
            }}
          >
            <Input aria-label="Commit message" placeholder="fix: describe the change" required
              minLength={3} value={message} onChange={(e) => setMessage(e.target.value)} />
            <Button disabled={propose.isPending}>Request commit</Button>
          </form>
        </>
      )}
      <Button size="sm" variant="outline" disabled={propose.isPending}
        onClick={() => propose.mutate("push")}>
        Request push
      </Button>
      {propose.error && <p role="alert" className="text-sm text-danger">{propose.error.message}</p>}
    </Card>
  );
}
