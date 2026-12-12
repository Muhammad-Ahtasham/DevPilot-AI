"use client";

import { useQueryClient } from "@tanstack/react-query";
import { PageTitle, QueryState } from "@/components/page";
import { Card, CardTitle } from "@/components/ui/card";
import { Input } from "@/components/ui/input";
import { useApi } from "@/hooks/queries";
import { useAppStore } from "@/stores/app";

export default function SettingsPage() {
  const query = useApi<Record<string, string | number | boolean>>("/settings");
  const client = useQueryClient();
  const { apiToken, setApiToken } = useAppStore();
  return (
    <>
      <PageTitle title="Settings" description="Server settings come from the backend's .env file." />
      <Card>
        <CardTitle>API access token</CardTitle>
        <Input
          type="password"
          autoComplete="off"
          aria-label="API access token"
          placeholder="Only needed if DEVPILOT_API_TOKEN is set"
          value={apiToken}
          onChange={(e) => setApiToken(e.target.value)}
          onBlur={() => client.invalidateQueries()}
        />
      </Card>
      <QueryState query={query} />
      {query.data && (
        <Card>
          <CardTitle>Backend configuration (read only)</CardTitle>
          <dl className="grid gap-2 text-sm sm:grid-cols-[16rem_1fr]">
            {Object.entries(query.data).map(([key, value]) => (
              <div key={key} className="contents">
                <dt className="text-muted-foreground">{key.replaceAll("_", " ")}</dt>
                <dd className="break-all font-mono">{String(value)}</dd>
              </div>
            ))}
          </dl>
        </Card>
      )}
    </>
  );
}
