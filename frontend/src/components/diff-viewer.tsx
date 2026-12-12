"use client";

import { useMemo, useState } from "react";
import { parseDiff } from "@/lib/diff";
import { cn } from "@/lib/utils";

export function DiffViewer({ diff }: { diff: string }) {
  const files = useMemo(() => parseDiff(diff), [diff]);
  const [selected, setSelected] = useState(0);
  const file = files[selected] ?? files[0];
  if (!file) return <p className="text-sm text-muted-foreground">No changes.</p>;
  return (
    <div className="overflow-hidden rounded-md border md:grid md:grid-cols-[14rem_1fr]">
      <ul className="max-h-96 overflow-auto border-b md:border-b-0 md:border-r">
        {files.map((f, index) => (
          <li key={f.path}>
            <button
              onClick={() => setSelected(index)}
              aria-current={f === file}
              className={cn(
                "flex w-full items-center justify-between gap-2 px-3 py-2 text-left text-xs hover:bg-muted",
                f === file && "bg-muted",
              )}
            >
              <span className="truncate font-mono" title={f.path}>{f.path}</span>
              <span className="shrink-0">
                <span className="text-success">+{f.added}</span>{" "}
                <span className="text-danger">−{f.removed}</span>
              </span>
            </button>
          </li>
        ))}
      </ul>
      <div className="max-h-96 overflow-auto bg-background font-mono text-xs leading-5">
        <table className="w-full border-collapse">
          <caption className="sr-only">Diff of {file.path}</caption>
          <tbody>
            {file.lines.map((line, index) => (
              <tr
                key={index}
                className={cn(
                  line.kind === "add" && "bg-success/10",
                  line.kind === "del" && "bg-danger/10",
                  line.kind === "hunk" && "bg-primary/10 text-primary",
                )}
              >
                <td className="w-10 select-none px-2 text-right text-muted-foreground">
                  {line.oldNumber}
                </td>
                <td className="w-10 select-none px-2 text-right text-muted-foreground">
                  {line.newNumber}
                </td>
                <td className="w-4 select-none">
                  {line.kind === "add" ? "+" : line.kind === "del" ? "−" : ""}
                </td>
                <td className="whitespace-pre pr-3">{line.text}</td>
              </tr>
            ))}
          </tbody>
        </table>
      </div>
    </div>
  );
}
