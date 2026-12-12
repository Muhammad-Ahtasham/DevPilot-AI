"use client";

import { Check, TriangleAlert, X } from "lucide-react";
import { DiffViewer } from "@/components/diff-viewer";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { Card } from "@/components/ui/card";
import { useDecision } from "@/hooks/queries";
import { timeAgo } from "@/lib/utils";
import type { Approval } from "@/types";
import { CheckList } from "./results";

export function ApprovalCard({ approval }: { approval: Approval }) {
  const decide = useDecision();
  const { preview } = approval;
  const text = preview.body ?? preview.message;
  const shown = ["summary", "diff", "title", "body", "message", "checks", "sensitive_files", "files"];
  const rest = Object.entries(preview).filter(([key]) => !shown.includes(key));
  return (
    <Card className="space-y-3">
      <div className="flex flex-wrap items-center gap-2">
        <h2 className="font-mono text-sm font-semibold">{approval.operation}</h2>
        <Badge>{approval.status}</Badge>
        <Badge tone="neutral">{approval.risk}</Badge>
        <span className="ml-auto text-xs text-muted-foreground">
          requested {timeAgo(approval.created_at)}
        </span>
      </div>
      <p className="break-all text-sm">
        Target: <span className="font-mono">{approval.target}</span>
      </p>
      {preview.summary && <p className="text-sm">{preview.summary}</p>}
      {!!preview.sensitive_files?.length && (
        <p className="flex items-center gap-2 text-sm text-warning">
          <TriangleAlert className="h-4 w-4" aria-hidden /> Sensitive files:{" "}
          {preview.sensitive_files.join(", ")}
        </p>
      )}
      {preview.checks?.results.some((c) => c.status !== "passed") && (
        <p className="flex items-center gap-2 text-sm text-warning">
          <TriangleAlert className="h-4 w-4" aria-hidden /> Not fully verified: some checks
          failed or did not run.
        </p>
      )}
      {preview.title && <p className="text-sm font-medium">{preview.title}</p>}
      {text && (
        <pre className="max-h-64 overflow-auto whitespace-pre-wrap rounded-md bg-background p-3 text-xs">
          {text}
        </pre>
      )}
      {rest.length > 0 && (
        <pre className="overflow-auto rounded-md bg-background p-3 text-xs">
          {JSON.stringify(Object.fromEntries(rest), null, 2)}
        </pre>
      )}
      {preview.checks && <CheckList checks={preview.checks.results} />}
      {preview.diff && <DiffViewer diff={preview.diff} />}
      {approval.error && <p className="text-sm text-danger">{approval.error}</p>}
      {approval.result && (
        <details className="text-xs">
          <summary className="cursor-pointer text-muted-foreground">Execution result</summary>
          <pre className="overflow-auto">{JSON.stringify(approval.result, null, 2)}</pre>
        </details>
      )}
      {approval.status === "pending" && (
        <div className="flex gap-2">
          <Button
            variant="success"
            disabled={decide.isPending}
            onClick={() => decide.mutate({ approval, approve: true })}
          >
            <Check className="h-4 w-4" aria-hidden /> Approve
          </Button>
          <Button
            variant="danger"
            disabled={decide.isPending}
            onClick={() => decide.mutate({ approval, approve: false })}
          >
            <X className="h-4 w-4" aria-hidden /> Reject
          </Button>
        </div>
      )}
      {decide.error && <p role="alert" className="text-sm text-danger">{decide.error.message}</p>}
    </Card>
  );
}
