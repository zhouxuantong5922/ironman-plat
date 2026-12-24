import { authFetch } from "../lib/auth-http";

export type BusinessTrack = "EPC" | "STORAGE_CATL" | "STORAGE_NON_CATL";
export type TrackFilter = "ALL" | BusinessTrack;

export interface MissingFieldItem {
  readonly category: string;
  readonly field: string;
  readonly label: string;
  readonly reason: string;
}

export interface IntakeInputPayload {
  geometry: {
    container_size: string;
    zone_count: number;
    zone_volume_m3: number;
    ambient_temp_range: string;
    ambient_humidity: string;
    altitude_m: number | null;
    vent_condition: string;
  };
  compliance: {
    country_region: string;
    fire_standard: string;
    cert_requirements: string[];
    agent_type: string;
  };
  owner: {
    owner_shortlist: string[];
    redundancy_level: string;
    comm_protocol: string;
    delivery_language: string;
  };
  material: {
    brand_modules: string[];
    prefer_existing_stock: boolean;
    ip_rating_required: string;
  };
  quality: {
    fat_sat_level: string;
    assembly_notes: string;
  };
}

export interface IntakeItem {
  readonly id: string;
  readonly intake_no: string;
  readonly project_name: string;
  readonly sales_opp_ref: string;
  readonly business_track: BusinessTrack;
  readonly owner_group: string;
  readonly status: "DRAFT" | "BLOCKED_MISSING" | "REVIEWING" | "APPROVED" | "RETURNED";
  readonly container_size: string;
  readonly zone_count: number;
  readonly zone_volume_m3: number;
  readonly altitude_m: number;
  readonly ambient_temp_range: string;
  readonly country_region: string;
  readonly fire_standard: string;
  readonly cert_requirements: readonly string[];
  readonly owner_shortlist: readonly string[];
  readonly redundancy_level: string;
  readonly comm_protocol: string;
  readonly delivery_language: string;
  readonly prefer_existing_stock: boolean;
  readonly fat_sat_level: string;
  readonly input_payload: IntakeInputPayload;
  readonly missing_fields: readonly MissingFieldItem[];
  readonly review_note: string;
  readonly reviewed_by?: string | null;
  readonly reviewed_at?: string | null;
  readonly created_by: string;
  readonly created_at: string;
  readonly updated_at: string;
}

export interface SelectionSnapshotItem {
  readonly id: string;
  readonly intake_id: string;
  readonly intake_no: string;
  readonly project_name: string;
  readonly business_track: string;
  readonly snapshot_version: number;
  readonly is_locked: boolean;
  readonly locked_by?: string | null;
  readonly locked_at?: string | null;
  readonly calc_result: Record<string, unknown>;
  readonly veto_gate_results: readonly {
    readonly brand_code: string;
    readonly brand_name: string;
    readonly passed: boolean;
    readonly eliminated_reasons: readonly string[];
    readonly certs: readonly string[];
    readonly ip_rating?: string;
    readonly temp_range?: string;
    readonly protocols?: readonly string[];
  }[];
  readonly scoring_matrix: readonly {
    readonly rank?: number;
    readonly brand_code: string;
    readonly brand_name: string;
    readonly total_score: number;
    readonly lead_time_days: number;
    readonly stock_readiness_pct: number;
    readonly stock_badge: string;
    readonly cost_tier: string;
    readonly reference_unit_cost_cny?: number;
    readonly dimensions: Record<string, { readonly score: number; readonly weight: number }>;
  }[];
  readonly top1_option?: Record<string, unknown> | null;
  readonly top2_option?: Record<string, unknown> | null;
  readonly selected_option?: Record<string, unknown> | null;
  readonly stock_snapshot: { readonly mirror_status?: string; readonly note?: string };
  readonly bom_preview: readonly {
    readonly material_code: string;
    readonly material_name: string;
    readonly spec: string;
    readonly brand_code: string;
    readonly required_qty: number;
    readonly available_stock_qty: number;
    readonly stock_status: string;
    readonly unit_cost_cny?: number;
  }[];
  readonly itp_sop_preview: {
    readonly brand_code?: string;
    readonly fat_sat_level?: string;
    readonly summary?: {
      readonly total_itp_items: number;
      readonly controller_itp_count: number;
      readonly detector_itp_count: number;
      readonly manual_button_itp_count: number;
      readonly hold_points_h: number;
      readonly witness_points_w: number;
      readonly total_sop_steps: number;
    };
    readonly itp_items?: readonly {
      readonly code: string;
      readonly module: string;
      readonly item: string;
      readonly point: string;
      readonly criteria: string;
    }[];
    readonly sop_steps?: readonly {
      readonly step: string;
      readonly stage: string;
      readonly content: string;
      readonly check_point: string;
    }[];
  };
  readonly created_by: string;
  readonly created_at: string;
  readonly updated_at: string;
}

export interface StandardRuleItem {
  readonly id: string;
  readonly rule_type: "COMPLIANCE_GATE" | "BRAND_WEIGHTS" | "ITP_BLOCK" | "SOP_BLOCK" | "BRAND_CATALOG";
  readonly business_track: TrackFilter;
  readonly rule_key: string;
  readonly title: string;
  readonly version: number;
  readonly payload: Record<string, unknown>;
  readonly is_active: boolean;
  readonly created_by: string;
  readonly created_at: string;
  readonly updated_at: string;
}

export interface EngineeringPermissionProfile {
  readonly user_id: string;
  readonly user_name: string;
  readonly dept_name: string;
  readonly matched_group: string;
  readonly default_track: TrackFilter;
  readonly allowed_tracks: readonly TrackFilter[];
  readonly track_locked: boolean;
  readonly menu_permissions: Record<string, string>;
  readonly can_edit_standards: boolean;
  readonly sensitive_price_access: boolean;
}

async function parseJson<T>(res: Response): Promise<T> {
  if (!res.ok) {
    const err = await res.json().catch(() => ({}));
    throw new Error((err as { detail?: string }).detail || `请求失败 (${res.status})`);
  }
  return (await res.json()) as T;
}

export async function fetchEngineeringPermissionsApi(): Promise<EngineeringPermissionProfile> {
  const res = await authFetch("/api/engineering/me/permissions");
  return parseJson<EngineeringPermissionProfile>(res);
}

export async function fetchIntakesApi(params?: {
  business_track?: string;
  status?: string;
}): Promise<{ items: IntakeItem[]; total: number }> {
  const sp = new URLSearchParams();
  if (params?.business_track) sp.set("business_track", params.business_track);
  if (params?.status) sp.set("status", params.status);
  const qs = sp.toString();
  const res = await authFetch(`/api/engineering/intakes${qs ? `?${qs}` : ""}`);
  return parseJson<{ items: IntakeItem[]; total: number }>(res);
}

export async function createIntakeApi(body: {
  project_name: string;
  sales_opp_ref: string;
  business_track: BusinessTrack;
  owner_group?: string;
  input_payload: IntakeInputPayload;
  submit_for_review?: boolean;
}): Promise<IntakeItem> {
  const res = await authFetch("/api/engineering/intakes", {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify(body),
  });
  return parseJson<IntakeItem>(res);
}

export async function reviewIntakeApi(
  intakeId: string,
  body: { action: "APPROVE" | "RETURN" | "SUBMIT"; review_note?: string },
): Promise<IntakeItem> {
  const res = await authFetch(`/api/engineering/intakes/${intakeId}/review`, {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify(body),
  });
  return parseJson<IntakeItem>(res);
}

export async function runSelectionApi(
  intakeId: string,
  weightOverride?: Record<string, number>,
): Promise<SelectionSnapshotItem> {
  const res = await authFetch(`/api/engineering/intakes/${intakeId}/select`, {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ weight_override: weightOverride ?? null }),
  });
  return parseJson<SelectionSnapshotItem>(res);
}

export async function fetchSnapshotsApi(params?: {
  intake_id?: string;
  business_track?: string;
}): Promise<{ items: SelectionSnapshotItem[]; total: number }> {
  const sp = new URLSearchParams();
  if (params?.intake_id) sp.set("intake_id", params.intake_id);
  if (params?.business_track) sp.set("business_track", params.business_track);
  const qs = sp.toString();
  const res = await authFetch(`/api/engineering/snapshots${qs ? `?${qs}` : ""}`);
  return parseJson<{ items: SelectionSnapshotItem[]; total: number }>(res);
}

export async function lockSnapshotApi(
  snapshotId: string,
  selectedBrandCode: string,
): Promise<SelectionSnapshotItem> {
  const res = await authFetch(`/api/engineering/snapshots/${snapshotId}/lock`, {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ selected_brand_code: selectedBrandCode }),
  });
  return parseJson<SelectionSnapshotItem>(res);
}

export async function fetchStandardRulesApi(params?: {
  rule_type?: string;
  business_track?: string;
}): Promise<{ items: StandardRuleItem[]; total: number }> {
  const sp = new URLSearchParams();
  if (params?.rule_type) sp.set("rule_type", params.rule_type);
  if (params?.business_track) sp.set("business_track", params.business_track);
  const qs = sp.toString();
  const res = await authFetch(`/api/engineering/rules${qs ? `?${qs}` : ""}`);
  return parseJson<{ items: StandardRuleItem[]; total: number }>(res);
}

export async function upsertStandardRuleApi(body: {
  rule_type: StandardRuleItem["rule_type"];
  business_track: TrackFilter;
  rule_key: string;
  title: string;
  payload: Record<string, unknown>;
  is_active: boolean;
}): Promise<StandardRuleItem> {
  const res = await authFetch("/api/engineering/rules", {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify(body),
  });
  return parseJson<StandardRuleItem>(res);
}
