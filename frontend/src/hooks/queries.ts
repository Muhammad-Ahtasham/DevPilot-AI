"use client";

import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { useEffect, useState } from "react";
import { api, streamTaskEvents } from "@/services/api";
import { useAppStore } from "@/stores/app";
import type { Approval, Repository, Task, TaskEvent } from "@/types";

export function useApi<T>(path: string | null, refetchInterval?: number) {
  return useQuery({
    queryKey: [path],
    queryFn: () => api<T>(path!),
    enabled: path !== null,
    refetchInterval,
  });
}

export function useSelectedRepository() {
  const { data } = useApi<Repository[]>("/repositories");
  const selected = useAppStore((s) => s.repositoryId);
  const repository = data?.find((r) => r.id === selected) ?? data?.[0];
  return { repositories: data, repository };
}

export function useStartTask(onStarted: (task: Task) => void) {
  const client = useQueryClient();
  return useMutation({
    mutationFn: (body: Record<string, unknown>) => api<Task>("/agent/tasks", body),
    onSuccess: (task) => {
      client.invalidateQueries();
      onStarted(task);
    },
  });
}

export function useDecision() {
  const client = useQueryClient();
  return useMutation({
    mutationFn: ({ approval, approve }: { approval: Approval; approve: boolean }) =>
      approve
        ? api<Approval>(`/approvals/${approval.id}/approve`, {
            payload_hash: approval.payload_hash,
          })
        : api<Approval>(`/approvals/${approval.id}/reject`, {}),
    onSettled: () => client.invalidateQueries(),
  });
}

export function useTaskEvents(taskId: string, status: string | undefined) {
  const [events, setEvents] = useState<TaskEvent[]>([]);
  const client = useQueryClient();
  useEffect(() => {
    setEvents([]);
  }, [taskId]);
  useEffect(() => {
    const controller = new AbortController();
    streamTaskEvents(
      taskId,
      (event) => {
        setEvents((all) => (all.some((e) => e.id === event.id) ? all : [...all, event]));
        if (event.type !== "progress") client.invalidateQueries();
      },
      controller.signal,
    )
      .then(() => client.invalidateQueries())
      .catch(() => undefined); // the task query keeps polling as a fallback
    return () => controller.abort();
  }, [taskId, status === "completed", client]);
  return events;
}
