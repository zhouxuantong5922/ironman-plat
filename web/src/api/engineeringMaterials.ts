import { useQuery } from "@tanstack/react-query";
import { authFetch } from "../lib/auth-http";

async function parseJson<T>(res: Response): Promise<T> {
  if (!res.ok) {
    const txt = await res.text();
    throw new Error(txt || `HTTP ${res.status}`);
  }
  return (await res.json()) as T;
}

export interface MaterialOverviewResponse {
  readonly total_count: number;
  readonly enabled_count: number;
  readonly disabled_count: number;
  readonly parent_count: number;
  readonly component_count: number;
  readonly temp_66_count: number;
  readonly mismatch_dirty_count: number;
  readonly suspected_dup_groups: number;
  readonly suspected_dup_rows: number;
  readonly zombie_count: number;
  readonly governed_count: number;
  readonly pending_requests_count: number;
  readonly last_refreshed_at: string | null;
  readonly master_material_synced_at: string | null;
}

export interface MaterialTreeL2Node {
  readonly code: string;
  readonly name: string;
  readonly item_count: number;
  readonly enabled_count: number;
  readonly anomaly_count: number;
  readonly max_seq_no: number | null;
  readonly next_suggested_code: string;
  readonly l3_tags: readonly { readonly name: string; readonly item_count: number }[];
}

export interface MaterialTreeL1Node {
  readonly code: string;
  readonly name: string;
  readonly item_count: number;
  readonly enabled_count: number;
  readonly anomaly_count: number;
  readonly children: readonly MaterialTreeL2Node[];
}

export interface MaterialCatalogItem {
  readonly material_code: string;
  readonly material_name: string;
  readonly model: string;
  readonly spec: string;
  readonly params_text: string;
  readonly brand: string;
  readonly unit: string;
  readonly manage_class_code: string;
  readonly manage_class_name: string;
  readonly is_enabled: boolean;
  readonly l1_code: string;
  readonly l2_code: string;
  readonly seq_no: number | null;
  readonly code_pattern: string;
  readonly role_type: string;
  readonly bom_parent_count: number;
  readonly bom_used_count: number;
  readonly current_stock_qty: number;
  readonly health_flags: readonly string[];
  readonly ys_updated_at: string | null;
  readonly sub_category_l3: string;
  readonly custom_tags: readonly string[];
  readonly disable_reason: string;
  readonly replacement_code: string;
  readonly governance_note: string;
}

export interface MaterialListResponse {
  readonly total: number;
  readonly page: number;
  readonly page_size: number;
  readonly items: readonly MaterialCatalogItem[];
}

export interface DedupHitItem {
  readonly material_code: string;
  readonly material_name: string;
  readonly model: string;
  readonly spec: string;
  readonly brand: string;
  readonly unit: string;
  readonly l2_code: string;
  readonly manage_class_name: string;
  readonly is_enabled: boolean;
  readonly bom_used_count: number;
  readonly current_stock_qty: number;
  readonly disable_reason: string;
  readonly replacement_code: string;
  readonly sim_score?: number;
  readonly match_level: string;
}

export interface DedupCheckResponse {
  readonly decision:
    | "BLOCK_EXISTING"
    | "DISABLED_USE_REPLACEMENT"
    | "DISABLED_REVIEW_REACTIVATE"
    | "WARN_SIMILAR"
    | "ALLOW_NEW";
  readonly summary: string;
  readonly suggested_code: string;
  readonly extracted_tokens: readonly string[];
  readonly canonical_fingerprint: string;
  readonly l1_hits: readonly DedupHitItem[];
  readonly l2_hits: readonly DedupHitItem[];
  readonly l3_hits: readonly DedupHitItem[];
}

export interface HealthAuditDupGroup {
  readonly fingerprint: string;
  readonly count: number;
  readonly recommended_keep: string;
  readonly members: readonly MaterialCatalogItem[];
}

export interface HealthAuditResponse {
  readonly audit_type: string;
  readonly total: number;
  readonly groups: readonly HealthAuditDupGroup[];
  readonly items: readonly MaterialCatalogItem[];
}

export interface MaterialRequestItem {
  readonly id: string;
  readonly request_type: "new_code" | "reactivate";
  readonly status: "pending" | "approved_wait_erp" | "synced_active" | "rejected";
  readonly l2_code: string;
  readonly material_name: string;
  readonly model: string;
  readonly spec: string;
  readonly brand: string;
  readonly unit: string;
  readonly target_material_code: string;
  readonly suggested_code: string;
  readonly justification: string;
  readonly requester_id: string;
  readonly reviewer_id: string;
  readonly review_note: string;
  readonly created_at: string | null;
}

export function useMaterialsOverviewQuery() {
  return useQuery({
    queryKey: ["engineering", "materials", "overview"],
    queryFn: async () =>
      parseJson<MaterialOverviewResponse>(
        await authFetch("/api/engineering/materials/overview"),
      ),
  });
}

export function useMaterialsTreeQuery() {
  return useQuery({
    queryKey: ["engineering", "materials", "tree"],
    queryFn: async () =>
      parseJson<MaterialTreeL1Node[]>(
        await authFetch("/api/engineering/materials/tree"),
      ),
  });
}

export function useMaterialsListQuery(params: {
  q?: string;
  l1_code?: string;
  l2_code?: string;
  l3_name?: string;
  role_type?: string;
  enabled?: string;
  health_flag?: string;
  page?: number;
  page_size?: number;
}) {
  const sp = new URLSearchParams();
  for (const [k, v] of Object.entries(params)) {
    if (v !== undefined && v !== "") sp.set(k, String(v));
  }
  return useQuery({
    queryKey: ["engineering", "materials", "list", sp.toString()],
    queryFn: async () =>
      parseJson<MaterialListResponse>(
        await authFetch(`/api/engineering/materials/list?${sp.toString()}`),
      ),
  });
}

export function useHealthAuditQuery(auditType: string) {
  return useQuery({
    queryKey: ["engineering", "materials", "health-audit", auditType],
    queryFn: async () =>
      parseJson<HealthAuditResponse>(
        await authFetch(
          `/api/engineering/materials/health-audit?audit_type=${encodeURIComponent(auditType)}`,
        ),
      ),
  });
}

export function useMaterialRequestsQuery() {
  return useQuery({
    queryKey: ["engineering", "materials", "requests"],
    queryFn: async () =>
      parseJson<MaterialRequestItem[]>(
        await authFetch("/api/engineering/materials/requests"),
      ),
  });
}

export async function runDedupCheckApi(body: {
  material_name: string;
  model: string;
  spec: string;
  brand: string;
  l2_code: string;
}): Promise<DedupCheckResponse> {
  const res = await authFetch("/api/engineering/materials/dedup-check", {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify(body),
  });
  return parseJson<DedupCheckResponse>(res);
}

export async function updateMaterialGovernanceApi(
  materialCode: string,
  body: {
    sub_category_l3: string;
    custom_tags: string[];
    disable_reason: string;
    replacement_code: string;
    governance_note: string;
  },
) {
  const res = await authFetch(
    `/api/engineering/materials/${encodeURIComponent(materialCode)}/governance`,
    {
      method: "PATCH",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify(body),
    },
  );
  return parseJson(res);
}

export async function refreshMaterialCatalogApi(): Promise<{
  readonly refreshed_count: number;
  readonly refreshed_at: string;
}> {
  const res = await authFetch("/api/engineering/materials/refresh", {
    method: "POST",
  });
  return parseJson(res);
}

export async function createMaterialRequestApi(body: {
  request_type: "new_code" | "reactivate";
  l2_code: string;
  material_name: string;
  model: string;
  spec: string;
  brand: string;
  unit: string;
  target_material_code?: string;
  justification: string;
}) {
  const res = await authFetch("/api/engineering/materials/requests", {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify(body),
  });
  return parseJson(res);
}
