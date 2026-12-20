import { authFetch } from "../lib/auth-http";

export type RoadmapLayer =
  | "L1_INFRA"
  | "L2_DATA"
  | "L3_AI"
  | "L4_APP"
  | "L5_PORTAL";
export type RoadmapCategory = "build" | "external" | "integrate";
export type RoadmapTrack = "system" | "ai_parallel";
export type RoadmapStatus =
  | "live"
  | "in_progress"
  | "planned"
  | "blocked"
  | "paused";
export type RoadmapPriority = "P0" | "P1" | "P2";

export interface RoadmapItem {
  readonly id: string;
  readonly code: string;
  readonly title: string;
  readonly layer: RoadmapLayer;
  readonly category: RoadmapCategory;
  readonly track: RoadmapTrack;
  readonly status: RoadmapStatus;
  readonly priority: RoadmapPriority;
  readonly maturity_score: number;
  readonly progress_pct: number;
  readonly can_parallel: boolean;
  readonly depends_on: readonly string[];
  readonly unmet_depends_on: readonly string[];
  readonly is_ready_parallel: boolean;
  readonly owner_dept: string;
  readonly leadership_support_need: string;
  readonly route_path: string | null;
  readonly notes: string;
  readonly updated_by: string;
  readonly updated_at: string | null;
}

export interface RoadmapListResponse {
  readonly items: readonly RoadmapItem[];
  readonly summary: {
    readonly total: number;
    readonly by_category: Readonly<Record<string, number>>;
    readonly by_status: Readonly<Record<string, number>>;
    readonly avg_maturity: number;
    readonly avg_progress_pct: number;
    readonly ready_parallel_count: number;
    readonly dep_waiting_count: number;
  };
}

export interface RoadmapItemPayload {
  code?: string;
  title?: string;
  layer?: RoadmapLayer;
  category?: RoadmapCategory;
  track?: RoadmapTrack;
  status?: RoadmapStatus;
  priority?: RoadmapPriority;
  maturity_score?: number;
  progress_pct?: number;
  can_parallel?: boolean;
  depends_on?: string[];
  owner_dept?: string;
  leadership_support_need?: string;
  route_path?: string | null;
  notes?: string;
}

async function parseJson<T>(res: Response): Promise<T> {
  const data = await res.json().catch(() => ({}));
  if (!res.ok) {
    throw new Error(
      (data as { detail?: string }).detail || `请求失败 (${res.status})`,
    );
  }
  return data as T;
}

export async function fetchRoadmapItemsApi(): Promise<RoadmapListResponse> {
  const res = await authFetch("/api/roadmap/items");
  return parseJson<RoadmapListResponse>(res);
}

export async function createRoadmapItemApi(
  payload: RoadmapItemPayload,
): Promise<RoadmapItem> {
  const res = await authFetch("/api/roadmap/items", {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify(payload),
  });
  return parseJson<RoadmapItem>(res);
}

export async function updateRoadmapItemApi(
  id: string,
  payload: RoadmapItemPayload,
): Promise<RoadmapItem> {
  const res = await authFetch(`/api/roadmap/items/${encodeURIComponent(id)}`, {
    method: "PATCH",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify(payload),
  });
  return parseJson<RoadmapItem>(res);
}

export async function deleteRoadmapItemApi(id: string): Promise<void> {
  const res = await authFetch(`/api/roadmap/items/${encodeURIComponent(id)}`, {
    method: "DELETE",
  });
  await parseJson(res);
}
