"use client";

import { useState } from "react";
import { Empty, PageTitle, QueryState } from "@/components/page";
import { Button } from "@/components/ui/button";
import { ApprovalCard } from "@/features/approval-card";
import { useApi } from "@/hooks/queries";
import type { Approval } from "@/types";

export default function ApprovalsPage() {
  const [history, setHistory] = useState(false);
  const query = useApi<Approval[]>(
    history ? "/approvals?limit=100" : "/approvals?status=pending",
    4000,
  );
  return (
    <>
      <PageTitle
        title="Approval Center"
        description="An approval covers exactly what is shown. If the operation changes, it is void."
      />
      <div className="flex gap-2">
        <Button size="sm" variant={history ? "outline" : "default"} onClick={() => setHistory(false)}>
          Pending
        </Button>
        <Button size="sm" variant={history ? "default" : "outline"} onClick={() => setHistory(true)}>
          History
        </Button>
      </div>
      <QueryState query={query} />
      {query.data?.length === 0 && <Empty>Nothing waiting for you.</Empty>}
      {query.data?.map((a) => <ApprovalCard key={a.id} approval={a} />)}
    </>
  );
}
