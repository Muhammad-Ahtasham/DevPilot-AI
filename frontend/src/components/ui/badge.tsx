import { cn } from "@/lib/utils";

const tones = {
  neutral: "bg-muted text-muted-foreground",
  info: "bg-primary/15 text-primary",
  success: "bg-success/15 text-success",
  warning: "bg-warning/15 text-warning",
  danger: "bg-danger/15 text-danger",
};

const statusTone: Record<string, keyof typeof tones> = {
  completed: "success", passed: "success", approved: "success", confirmed: "success",
  running: "info", executing: "info", potential: "info", open: "info",
  waiting_approval: "warning", pending: "warning", medium: "warning", interrupted: "warning",
  failed: "danger", error: "danger", rejected: "danger", critical: "danger", high: "danger",
};

export function Badge({ children, tone }: { children: string; tone?: keyof typeof tones }) {
  return (
    <span
      className={cn(
        "inline-flex items-center rounded-full px-2 py-0.5 text-xs font-medium",
        tones[tone ?? statusTone[children] ?? "neutral"],
      )}
    >
      {children.replaceAll("_", " ")}
    </span>
  );
}
