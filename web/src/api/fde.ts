import {
  keepPreviousData,
  useMutation,
  useQuery,
  useQueryClient,
} from "@tanstack/react-query";
import { authFetch } from "../lib/auth-http";

export type FdeTaskStatus =
  | "draft"
  | "queued"
  | "running"
  | "review"
  | "merged"
  | "failed";

export type FdeTaskSortBy = "updated_at" | "created_at" | "code" | "status";
export type SortOrder = "asc" | "desc";

export interface FdeDevTaskItem {
  readonly id: string;
  readonly code: string;
  readonly title: string;
  readonly target_domain: string;
  readonly spec_summary: string;
  readonly repo_url: string | null;
  readonly base_branch: string;
  readonly branch_name: string;
  readonly status: FdeTaskStatus | string;
  readonly latest_run_id: string | null;
  readonly assigned_agent_id: string | null;
  readonly report_summary: string | null;
  readonly owner_id: string | null;
  readonly created_by_id: string;
  readonly created_at: string;
  readonly updated_at: string;
}

export interface FdePageMeta {
  readonly page: number;
  readonly page_size: number;
  readonly total: number;
  readonly total_pages: number;
}

export interface FdeDevTaskPageResponse {
  readonly data: readonly FdeDevTaskItem[];
  readonly meta: FdePageMeta;
}

export interface FdeDevTaskListParams {
  page?: number;
  page_size?: number;
  status?: string;
  target_domain?: string;
  keyword?: string;
  sort_by?: FdeTaskSortBy;
  sort_order?: SortOrder;
}

export interface FdeDevTaskCreateRequest {
  code?: string;
  title: string;
  target_domain?: string;
  spec_summary: string;
  repo_url?: string | null;
  base_branch?: string;
  branch_name?: string;
  assigned_agent_id?: string | null;
}

export interface FdeDevTaskUpdateRequest {
  title?: string;
  target_domain?: string;
  spec_summary?: string;
  repo_url?: string | null;
  base_branch?: string;
  branch_name?: string;
  status?: FdeTaskStatus;
  assigned_agent_id?: string | null;
  report_summary?: string | null;
  owner_id?: string | null;
}

export interface FdeDevTaskDispatchRequest {
  assigned_agent_id?: string | null;
  prompt?: string | null;
  idempotency_key?: string;
}

export interface FdeDevTaskDispatchData {
  readonly task: FdeDevTaskItem;
  readonly run_id: string;
  readonly idempotent_replay: boolean;
  readonly dispatch_mode: "simulated";
  readonly message: string;
}

export interface FdeDevlogItem {
  readonly date: string;
  readonly file_name: string;
  readonly relative_path: string;
  readonly title: string;
  readonly summary: string;
  readonly requirement_count: number;
  readonly updated_at: string;
  readonly content: string;
}

export interface FdeDevlogListResponse {
  readonly data: readonly FdeDevlogItem[];
  readonly total: number;
}

async function fetchJson<T>(url: string, init?: RequestInit): Promise<T> {
  const response = await authFetch(url, {
    ...init,
    headers: {
      Accept: "application/json",
      ...(init?.body ? { "Content-Type": "application/json" } : {}),
      ...(init?.headers ?? {}),
    },
  });
  if (!response.ok) {
    let detail = `请求失败 (${response.status})`;
    try {
      const errBody = (await response.json()) as { detail?: string };
      if (errBody?.detail) {
        detail = errBody.detail;
      }
    } catch {
      // ignore non-JSON body
    }
    throw new Error(detail);
  }
  return (await response.json()) as T;
}

function generateIdempotencyKey(): string {
  if (typeof crypto !== "undefined" && typeof crypto.randomUUID === "function") {
    return `fde-dispatch-${crypto.randomUUID()}`;
  }
  return `fde-dispatch-${Date.now()}-${Math.random().toString(36).slice(2, 10)}`;
}

export async function fetchFdeDevTasks(
  params: FdeDevTaskListParams,
): Promise<FdeDevTaskPageResponse> {
  const sp = new URLSearchParams();
  if (params.page !== undefined) sp.set("page", String(params.page));
  if (params.page_size !== undefined) sp.set("page_size", String(params.page_size));
  if (params.status) sp.set("status", params.status);
  if (params.target_domain) sp.set("target_domain", params.target_domain);
  if (params.keyword?.trim()) sp.set("keyword", params.keyword.trim());
  if (params.sort_by) sp.set("sort_by", params.sort_by);
  if (params.sort_order) sp.set("sort_order", params.sort_order);
  const qs = sp.toString();
  return fetchJson<FdeDevTaskPageResponse>(
    `/api/fde/dev-tasks${qs ? `?${qs}` : ""}`,
  );
}

export async function fetchFdeDevTaskDetail(
  taskId: string,
): Promise<FdeDevTaskItem> {
  const res = await fetchJson<{ data: FdeDevTaskItem }>(
    `/api/fde/dev-tasks/${encodeURIComponent(taskId)}`,
  );
  return res.data;
}

export async function createFdeDevTask(
  payload: FdeDevTaskCreateRequest,
): Promise<FdeDevTaskItem> {
  const res = await fetchJson<{ data: FdeDevTaskItem }>("/api/fde/dev-tasks", {
    method: "POST",
    body: JSON.stringify(payload),
  });
  return res.data;
}

export async function updateFdeDevTask(
  taskId: string,
  payload: FdeDevTaskUpdateRequest,
): Promise<FdeDevTaskItem> {
  const res = await fetchJson<{ data: FdeDevTaskItem }>(
    `/api/fde/dev-tasks/${encodeURIComponent(taskId)}`,
    {
      method: "PATCH",
      body: JSON.stringify(payload),
    },
  );
  return res.data;
}

export async function deleteFdeDevTask(
  taskId: string,
): Promise<{ deleted: boolean; id: string }> {
  const res = await fetchJson<{ data: { deleted: boolean; id: string } }>(
    `/api/fde/dev-tasks/${encodeURIComponent(taskId)}`,
    {
      method: "DELETE",
    },
  );
  return res.data;
}

export async function dispatchFdeDevTask(
  taskId: string,
  payload: FdeDevTaskDispatchRequest = {},
  idempotencyKey?: string,
): Promise<FdeDevTaskDispatchData> {
  const key = idempotencyKey ?? payload.idempotency_key ?? generateIdempotencyKey();
  const res = await fetchJson<{ data: FdeDevTaskDispatchData }>(
    `/api/fde/dev-tasks/${encodeURIComponent(taskId)}/dispatch`,
    {
      method: "POST",
      headers: {
        "Idempotency-Key": key,
      },
      body: JSON.stringify({
        assigned_agent_id: payload.assigned_agent_id ?? undefined,
        prompt: payload.prompt ?? undefined,
      }),
    },
  );
  return res.data;
}

export async function fetchFdeDevlogs(q?: string): Promise<FdeDevlogListResponse> {
  const sp = new URLSearchParams();
  if (q?.trim()) sp.set("q", q.trim());
  const qs = sp.toString();
  return fetchJson<FdeDevlogListResponse>(`/api/fde/devlogs${qs ? `?${qs}` : ""}`);
}

export function useFdeDevTasksQuery(params: FdeDevTaskListParams) {
  return useQuery({
    queryKey: ["fde", "dev-tasks", params],
    queryFn: () => fetchFdeDevTasks(params),
    placeholderData: keepPreviousData,
  });
}

export function useFdeDevTaskDetailQuery(taskId: string | null) {
  return useQuery({
    queryKey: ["fde", "dev-task-detail", taskId],
    queryFn: () => fetchFdeDevTaskDetail(taskId!),
    enabled: Boolean(taskId),
  });
}

export function useCreateFdeDevTaskMutation() {
  const queryClient = useQueryClient();
  return useMutation({
    mutationFn: (payload: FdeDevTaskCreateRequest) => createFdeDevTask(payload),
    onSuccess: () => {
      void queryClient.invalidateQueries({ queryKey: ["fde", "dev-tasks"] });
    },
  });
}

export function useUpdateFdeDevTaskMutation() {
  const queryClient = useQueryClient();
  return useMutation({
    mutationFn: ({
      taskId,
      payload,
    }: {
      taskId: string;
      payload: FdeDevTaskUpdateRequest;
    }) => updateFdeDevTask(taskId, payload),
    onSuccess: (_data, variables) => {
      void queryClient.invalidateQueries({ queryKey: ["fde", "dev-tasks"] });
      void queryClient.invalidateQueries({
        queryKey: ["fde", "dev-task-detail", variables.taskId],
      });
    },
  });
}

export function useDeleteFdeDevTaskMutation() {
  const queryClient = useQueryClient();
  return useMutation({
    mutationFn: (taskId: string) => deleteFdeDevTask(taskId),
    onSuccess: () => {
      void queryClient.invalidateQueries({ queryKey: ["fde", "dev-tasks"] });
    },
  });
}

export function useDispatchFdeDevTaskMutation() {
  const queryClient = useQueryClient();
  return useMutation({
    mutationFn: ({
      taskId,
      payload,
      idempotencyKey,
    }: {
      taskId: string;
      payload?: FdeDevTaskDispatchRequest;
      idempotencyKey?: string;
    }) => dispatchFdeDevTask(taskId, payload, idempotencyKey),
    onSuccess: (_data, variables) => {
      void queryClient.invalidateQueries({ queryKey: ["fde", "dev-tasks"] });
      void queryClient.invalidateQueries({
        queryKey: ["fde", "dev-task-detail", variables.taskId],
      });
    },
  });
}

export function useFdeDevlogsQuery(q?: string) {
  return useQuery({
    queryKey: ["fde", "devlogs", q ?? ""],
    queryFn: () => fetchFdeDevlogs(q),
    placeholderData: keepPreviousData,
  });
}
