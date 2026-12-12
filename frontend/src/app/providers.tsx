"use client";

import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { useEffect, useState } from "react";
import { AppShell } from "@/components/app-shell";
import { useAppStore } from "@/stores/app";

export function Providers({ children }: { children: React.ReactNode }) {
  const [client] = useState(
    () => new QueryClient({ defaultOptions: { queries: { retry: 1, staleTime: 2000 } } }),
  );
  const [ready, setReady] = useState(false);
  useEffect(() => {
    // Restore the stored token before the first request is made.
    Promise.resolve(useAppStore.persist.rehydrate()).then(() => setReady(true));
  }, []);
  if (!ready) return null;
  return (
    <QueryClientProvider client={client}>
      <AppShell>{children}</AppShell>
    </QueryClientProvider>
  );
}
