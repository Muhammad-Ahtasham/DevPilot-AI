export type Repository = {
  id: string;
  owner: string;
  name: string;
  full_name: string;
  description: string | null;
  default_branch: string;
  branch: string;
  language: string | null;
  visibility: string;
};
export type Branch = { name: string; sha: string; protected: boolean };
export type Commit = { sha: string; message: string; author: string | null; date: string | null };
export type Issue = {
  number: number;
  title: string;
  body: string;
  state: string;
  labels: string[];
  author: string | null;
  html_url: string;
};
export type PullRequest = {
  number: number;
  title: string;
  state: string;
  head: string;
  base: string;
  author: string | null;
  html_url: string;
};
export type TaskStatus =
  | "pending" | "running" | "waiting_approval" | "completed"
  | "failed" | "cancelled" | "interrupted";
export type Finding = {
  title: string;
  severity: "critical" | "high" | "medium" | "low";
  confidence: number;
  status?: "confirmed" | "potential" | "unverified";
  file_path: string;
  line?: number | null;
  evidence: string;
  explanation: string;
  suggested_fix: string;
};
export type Check = { name: string; status: string; output: string };
export type IssueAnalysis = {
  number: number;
  summary: string;
  problem: string;
  relevant_files: string[];
  affected_modules: string[];
  root_cause_hypotheses: string[];
  suggested_fix: string;
  complexity: string;
  risks: string[];
  suggested_tests: string[];
};
export type TaskResult = {
  answer?: string;
  findings?: Finding[];
  analyses?: IssueAnalysis[];
  review?: { summary: string; verdict: string; findings: Finding[] };
  diff?: string;
  plan?: { summary: string; steps: string[]; files: string[]; risks: string[] } | null;
  changed_files?: { path: string; change: string; added: number; removed: number }[];
  checks?: Check[];
  unverified_checks?: string[];
  files_inspected?: string[];
  stopped?: string | null;
};
export type Task = {
  id: string;
  repository_id: string;
  kind: string;
  request: string;
  status: TaskStatus;
  result: TaskResult | null;
  error: string | null;
  created_at: string;
};
export type TaskEvent = {
  id: number;
  type: string;
  message: string;
  data: Record<string, unknown>;
  created_at: string;
};
export type Approval = {
  id: string;
  task_id: string | null;
  operation: string;
  target: string;
  risk: string;
  status: string;
  payload_hash: string;
  preview: {
    summary?: string;
    diff?: string;
    title?: string;
    body?: string;
    message?: string;
    commit?: string;
    checks?: { results: Check[] };
    sensitive_files?: string[];
    [key: string]: unknown;
  };
  result: Record<string, unknown> | null;
  error: string | null;
  created_at: string;
  expires_at: string;
};
export type AuditEntry = {
  id: string;
  actor: string;
  action: string;
  target: string;
  created_at: string;
};
export type ToolExecution = {
  id: string;
  server: string;
  tool: string;
  risk: string;
  ok: boolean;
  error: string | null;
  duration_ms: number;
  created_at: string;
};
export type GitOperation = {
  id: string;
  operation: string;
  branch: string | null;
  sha: string | null;
  created_at: string;
};
export type Overview = {
  repositories: number;
  analyzed_repositories: number;
  open_issues: number | null;
  active_tasks: number;
  pending_approvals: number;
  recent_activity: AuditEntry[];
  latest_findings: Finding[];
};
export type Health = {
  status: string;
  database: boolean;
  model: string;
  model_ready: boolean;
  model_detail: string;
  github_token_configured: boolean;
  execution_backend: string;
};
