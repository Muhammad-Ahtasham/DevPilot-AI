"use client";

import {
  Activity, Bot, CircleDot, FolderGit2, GitPullRequest, LayoutDashboard, Menu,
  ScanSearch, Settings, ShieldCheck, Terminal, X,
} from "lucide-react";
import Link from "next/link";
import { usePathname } from "next/navigation";
import { useState } from "react";
import { useApi, useSelectedRepository } from "@/hooks/queries";
import { cn } from "@/lib/utils";
import { useAppStore } from "@/stores/app";
import type { Approval, Health } from "@/types";
import { Select } from "./ui/input";

const NAV = [
  { href: "/", label: "Overview", icon: LayoutDashboard },
  { href: "/repositories", label: "Repositories", icon: FolderGit2 },
  { href: "/assistant", label: "AI Assistant", icon: Bot },
  { href: "/issues", label: "Issues", icon: CircleDot },
  { href: "/analysis", label: "Code Analysis", icon: ScanSearch },
  { href: "/pulls", label: "Pull Requests", icon: GitPullRequest },
  { href: "/approvals", label: "Approvals", icon: ShieldCheck },
  { href: "/activity", label: "Activity Logs", icon: Activity },
  { href: "/settings", label: "Settings", icon: Settings },
];

export function AppShell({ children }: { children: React.ReactNode }) {
  const path = usePathname();
  const [open, setOpen] = useState(false);
  const { repositories, repository } = useSelectedRepository();
  const setRepository = useAppStore((s) => s.setRepository);
  const pending = useApi<Approval[]>("/approvals?status=pending", 5000).data?.length ?? 0;
  const health = useApi<Health>("/health", 30000);

  return (
    <div className="min-h-screen md:grid md:grid-cols-[15rem_1fr]">
      <a href="#main" className="sr-only focus:not-sr-only focus:absolute focus:p-2">
        Skip to content
      </a>
      <aside className="border-b bg-card md:sticky md:top-0 md:h-screen md:border-b-0 md:border-r">
        <div className="flex h-14 items-center justify-between px-4">
          <span className="flex items-center gap-2 font-semibold">
            <Terminal className="h-5 w-5 text-primary" aria-hidden /> DevPilot AI
          </span>
          <button
            className="md:hidden"
            onClick={() => setOpen(!open)}
            aria-label="Toggle navigation"
            aria-expanded={open}
          >
            {open ? <X className="h-5 w-5" /> : <Menu className="h-5 w-5" />}
          </button>
        </div>
        <nav className={cn("space-y-1 px-2 pb-3", open ? "block" : "hidden md:block")}>
          {NAV.map(({ href, label, icon: Icon }) => {
            const active = href === "/" ? path === "/" : path.startsWith(href);
            return (
              <Link
                key={href}
                href={href}
                onClick={() => setOpen(false)}
                aria-current={active ? "page" : undefined}
                className={cn(
                  "flex items-center gap-3 rounded-md px-3 py-2 text-sm text-muted-foreground hover:bg-muted hover:text-foreground",
                  active && "bg-muted text-foreground",
                )}
              >
                <Icon className="h-4 w-4" aria-hidden />
                <span className="flex-1">{label}</span>
                {href === "/approvals" && pending > 0 && (
                  <span className="rounded-full bg-warning px-1.5 text-xs font-semibold text-background">
                    {pending}
                  </span>
                )}
              </Link>
            );
          })}
        </nav>
      </aside>
      <div className="min-w-0">
        <header className="flex h-14 items-center justify-between gap-3 border-b px-4">
          <Select
            aria-label="Active repository"
            className="max-w-xs"
            value={repository?.id ?? ""}
            onChange={(e) => setRepository(e.target.value)}
            disabled={!repositories?.length}
          >
            {!repositories?.length && <option value="">No repository connected</option>}
            {repositories?.map((r) => (
              <option key={r.id} value={r.id}>
                {r.full_name} ({r.branch})
              </option>
            ))}
          </Select>
          <span className="flex items-center gap-2 truncate text-xs text-muted-foreground">
            <span
              className={cn(
                "h-2 w-2 shrink-0 rounded-full",
                health.isError ? "bg-danger" : health.data?.model_ready ? "bg-success" : "bg-warning",
              )}
              aria-hidden
            />
            {health.isError
              ? "API offline"
              : health.data?.model_ready
                ? health.data.model
                : (health.data?.model_detail ?? "Checking…")}
          </span>
        </header>
        <main id="main" className="mx-auto max-w-6xl space-y-4 p-4 md:p-6">
          {children}
        </main>
      </div>
    </div>
  );
}
