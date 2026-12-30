import { useQuery } from "@tanstack/react-query";

export interface HealthResponse {
  status: "ok" | "degraded";
  databases: {
    main: string;
    ys_mirror: string;
  };
  node_env?: string;
  ys_sync_enabled?: boolean;
  ys_sync_mode?: string;
  db_revision?: string | null;
  db_head?: string | null;
  db_schema_synced?: boolean;
}

export async function fetchHealth(): Promise<HealthResponse> {
  const response = await fetch("/api/health");
  if (!response.ok) {
    throw new Error(`HTTP ${response.status}`);
  }
  return response.json() as Promise<HealthResponse>;
}

export function useHealthQuery() {
  return useQuery({
    queryKey: ["health"],
    queryFn: fetchHealth,
    refetchInterval: 30_000,
    retry: 1,
  });
}
