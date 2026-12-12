import { parseEvents } from "@/lib/sse";
import { useAppStore } from "@/stores/app";
import type { TaskEvent } from "@/types";

const BASE = process.env.NEXT_PUBLIC_API_URL ?? "http://localhost:8000";

function headers(extra: Record<string, string> = {}) {
  const token = useAppStore.getState().apiToken;
  return {
    "X-DevPilot-Client": "dashboard",
    ...(token ? { Authorization: `Bearer ${token}` } : {}),
    ...extra,
  };
}

export async function api<T>(path: string, body?: unknown, method?: string): Promise<T> {
  let response: Response;
  try {
    response = await fetch(`${BASE}/api${path}`, {
      method: method ?? (body === undefined ? "GET" : "POST"),
      headers: headers(body === undefined ? {} : { "Content-Type": "application/json" }),
      body: body === undefined ? undefined : JSON.stringify(body),
    });
  } catch {
    throw new Error(`Cannot reach the DevPilot API at ${BASE}. Is the backend running?`);
  }
  if (!response.ok) {
    const problem = await response.json().catch(() => null);
    throw new Error(problem?.error?.message ?? `Request failed (${response.status})`);
  }
  return response.status === 204 ? (undefined as T) : response.json();
}

/** Server-Sent Events over fetch, so that authentication headers can be sent. */
export async function streamTaskEvents(
  taskId: string,
  onEvent: (event: TaskEvent) => void,
  signal: AbortSignal,
) {
  const response = await fetch(`${BASE}/api/agent/tasks/${taskId}/events`, {
    headers: headers({ Accept: "text/event-stream" }),
    signal,
  });
  if (!response.ok || !response.body) throw new Error("Event stream unavailable");
  const reader = response.body.pipeThrough(new TextDecoderStream()).getReader();
  let buffer = "";
  for (;;) {
    const { value, done } = await reader.read();
    if (done) return;
    const parsed = parseEvents(buffer + value);
    buffer = parsed.rest;
    for (const event of parsed.events) {
      if (event.event === "end") return;
      onEvent(JSON.parse(event.data));
    }
  }
}
