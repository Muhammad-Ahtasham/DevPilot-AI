import { Card } from "./ui/card";

export function PageTitle({ title, description }: { title: string; description?: string }) {
  return (
    <div>
      <h1 className="text-xl font-semibold">{title}</h1>
      {description && <p className="text-sm text-muted-foreground">{description}</p>}
    </div>
  );
}

export function Empty({ children }: { children: React.ReactNode }) {
  return <Card className="text-center text-sm text-muted-foreground">{children}</Card>;
}

/** Shared loading and error states so no page silently renders nothing. */
export function QueryState({ query }: { query: { isLoading: boolean; error: Error | null } }) {
  if (query.error) {
    return (
      <div role="alert" className="rounded-md border border-danger/40 bg-danger/10 p-3 text-sm">
        {query.error.message}
      </div>
    );
  }
  if (query.isLoading) {
    return <div className="h-20 animate-pulse rounded-lg bg-muted" aria-label="Loading" />;
  }
  return null;
}
