import { Badge } from "@/components/ui/badge";
import { Card, CardTitle } from "@/components/ui/card";
import type { Check, Finding, IssueAnalysis } from "@/types";

export function CheckList({ checks }: { checks: Check[] }) {
  return (
    <ul className="space-y-1 text-sm">
      {checks.map((check) => (
        <li key={check.name}>
          <details>
            <summary className="flex cursor-pointer items-center gap-2">
              <span className="font-mono text-xs">{check.name}</span>
              <Badge>{check.status}</Badge>
            </summary>
            <pre className="mt-1 max-h-48 overflow-auto rounded bg-background p-2 text-xs">
              {check.output || "No output"}
            </pre>
          </details>
        </li>
      ))}
    </ul>
  );
}

export function FindingCard({ finding }: { finding: Finding }) {
  return (
    <Card className="space-y-2">
      <div className="flex flex-wrap items-center gap-2">
        <Badge>{finding.severity}</Badge>
        {finding.status && <Badge>{finding.status}</Badge>}
        <h3 className="text-sm font-medium">{finding.title}</h3>
        <span className="ml-auto text-xs text-muted-foreground">
          confidence {Math.round(finding.confidence * 100)}%
        </span>
      </div>
      {finding.file_path && (
        <p className="font-mono text-xs text-muted-foreground">
          {finding.file_path}
          {finding.line ? `:${finding.line}` : ""}
        </p>
      )}
      <p className="text-sm">{finding.explanation}</p>
      <pre className="max-h-40 overflow-auto rounded bg-background p-2 text-xs">
        {finding.evidence}
      </pre>
      {finding.suggested_fix && <p className="text-sm">Fix: {finding.suggested_fix}</p>}
    </Card>
  );
}

function List({ title, items }: { title: string; items: string[] }) {
  if (!items.length) return null;
  return (
    <div>
      <p className="text-xs font-semibold text-muted-foreground">{title}</p>
      <ul className="list-inside list-disc text-sm">
        {items.map((item) => <li key={item}>{item}</li>)}
      </ul>
    </div>
  );
}

export function AnalysisCard({ analysis }: { analysis: IssueAnalysis }) {
  return (
    <Card className="space-y-2">
      <CardTitle className="mb-0 flex items-center gap-2">
        #{analysis.number} {analysis.summary}
        <Badge tone="neutral">{`${analysis.complexity} complexity`}</Badge>
      </CardTitle>
      <p className="text-sm">{analysis.problem}</p>
      <List title="Affected modules" items={analysis.affected_modules} />
      <List title="Relevant files" items={analysis.relevant_files} />
      <List title="Root-cause hypotheses (unconfirmed)" items={analysis.root_cause_hypotheses} />
      <p className="text-sm">Suggested fix: {analysis.suggested_fix}</p>
      <List title="Risks" items={analysis.risks} />
      <List title="Suggested tests" items={analysis.suggested_tests} />
    </Card>
  );
}
