import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { authFetch } from "../lib/auth-http";

export interface RequirementOption {
  readonly value: string;
  readonly label: string;
  readonly hint?: string | null;
  readonly default_route?: string | null;
}

export interface RequirementImageAttachment {
  readonly url: string;
  readonly name: string;
  readonly size: number;
}

export interface RequirementMetaResponse {
  readonly categories: readonly RequirementOption[];
  readonly delivery_channels: readonly RequirementOption[];
  readonly departments: readonly string[];
  readonly current_user_name: string;
  readonly current_user_department: string;
  readonly can_triage: boolean;
}

export interface RequirementItem {
  readonly id: string;
  readonly req_code: string;
  readonly title: string;
  readonly category: string;
  readonly category_label: string;
  readonly business_scenario: string;
  readonly expected_outcome: string | null;
  readonly frequency: string;
  readonly priority: string;
  readonly submitter_id: string;
  readonly submitter_name: string;
  readonly department_name: string;
  readonly source_route: string | null;
  readonly attachments: readonly RequirementImageAttachment[];
  readonly is_read: boolean;
  readonly read_by: string | null;
  readonly read_at: string | null;
  readonly status: string;
  readonly is_completed: boolean;
  readonly refined_title: string | null;
  readonly refined_plan: string | null;
  readonly owner_name: string | null;
  readonly delivery_channel: string | null;
  readonly delivery_channel_label: string | null;
  readonly delivery_route: string | null;
  readonly target_release: string | null;
  readonly completion_note: string | null;
  readonly completed_at: string | null;
  readonly created_at: string;
  readonly updated_at: string;
}

export interface RequirementSummary {
  readonly total: number;
  readonly unread_count: number;
  readonly read_count: number;
  readonly in_progress_count: number;
  readonly completed_count: number;
  readonly pending_count: number;
}

export interface RequirementListResponse {
  readonly data: readonly RequirementItem[];
  readonly total: number;
  readonly page: number;
  readonly page_size: number;
  readonly summary: RequirementSummary;
}

export interface RequirementListParams {
  page?: number;
  page_size?: number;
  department_name?: string;
  category?: string;
  submitter?: string;
  is_read?: "all" | "true" | "false" | "";
  is_completed?: "all" | "true" | "false" | "";
  status?: string;
  delivery_channel?: string;
  search?: string;
}

export interface RequirementCreatePayload {
  title: string;
  category: string;
  business_scenario: string;
  expected_outcome?: string;
  frequency: string;
  priority: string;
  department_name?: string;
  source_route?: string;
  attachments?: RequirementImageAttachment[];
}

export interface RequirementTriagePayload {
  is_read?: boolean;
  status?: string;
  is_completed?: boolean;
  refined_title?: string;
  refined_plan?: string;
  owner_name?: string;
  delivery_channel?: string;
  delivery_route?: string;
  target_release?: string;
  completion_note?: string;
}

async function readErrorMessage(resp: Response, fallback: string): Promise<string> {
  try {
    const body = (await resp.json()) as { detail?: string };
    if (body?.detail) return body.detail;
  } catch {
    // ignore
  }
  return `${fallback} (HTTP ${resp.status})`;
}

export async function fileToDataUrl(file: File): Promise<string> {
  return new Promise((resolve, reject) => {
    const reader = new FileReader();
    reader.onload = () => resolve(String(reader.result || ""));
    reader.onerror = () => reject(new Error("读取图片文件失败"));
    reader.readAsDataURL(file);
  });
}

export async function uploadRequirementImage(
  file: File,
): Promise<RequirementImageAttachment> {
  if (!file.type.startsWith("image/")) {
    throw new Error("仅支持上传图片文件 (PNG/JPG/WEBP/GIF)");
  }
  if (file.size > 5 * 1024 * 1024) {
    throw new Error("单张图片大小不能超过 5MB");
  }
  const dataUrl = await fileToDataUrl(file);
  const resp = await authFetch("/api/requirements/upload-image", {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({
      filename: file.name || "screenshot.png",
      content_type: file.type || "image/png",
      data_base64: dataUrl,
    }),
  });
  if (!resp.ok) {
    throw new Error(await readErrorMessage(resp, "图片上传失败"));
  }
  return (await resp.json()) as RequirementImageAttachment;
}

export function useRequirementMetaQuery() {
  return useQuery<RequirementMetaResponse>({
    queryKey: ["requirements", "meta"],
    queryFn: async () => {
      const resp = await authFetch("/api/requirements/meta");
      if (!resp.ok) throw new Error(await readErrorMessage(resp, "加载需求配置失败"));
      return (await resp.json()) as RequirementMetaResponse;
    },
    staleTime: 60_000,
  });
}

export function useRequirementsQuery(params: RequirementListParams) {
  return useQuery<RequirementListResponse>({
    queryKey: ["requirements", "list", params],
    queryFn: async () => {
      const qs = new URLSearchParams();
      if (params.page) qs.set("page", String(params.page));
      if (params.page_size) qs.set("page_size", String(params.page_size));
      if (params.department_name && params.department_name !== "all") {
        qs.set("department_name", params.department_name);
      }
      if (params.category && params.category !== "all") {
        qs.set("category", params.category);
      }
      if (params.submitter) qs.set("submitter", params.submitter);
      if (params.is_read === "true" || params.is_read === "false") {
        qs.set("is_read", params.is_read);
      }
      if (params.is_completed === "true" || params.is_completed === "false") {
        qs.set("is_completed", params.is_completed);
      }
      if (params.status && params.status !== "all") {
        qs.set("status", params.status);
      }
      if (params.delivery_channel && params.delivery_channel !== "all") {
        qs.set("delivery_channel", params.delivery_channel);
      }
      if (params.search) qs.set("search", params.search);

      const resp = await authFetch(`/api/requirements?${qs.toString()}`);
      if (!resp.ok) throw new Error(await readErrorMessage(resp, "加载需求台账失败"));
      return (await resp.json()) as RequirementListResponse;
    },
  });
}

export function useCreateRequirementMutation() {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: async (payload: RequirementCreatePayload) => {
      const resp = await authFetch("/api/requirements", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify(payload),
      });
      if (!resp.ok) throw new Error(await readErrorMessage(resp, "提交需求失败"));
      return (await resp.json()) as { data: RequirementItem };
    },
    onSuccess: () => {
      void qc.invalidateQueries({ queryKey: ["requirements"] });
    },
  });
}

export function useMarkRequirementReadMutation() {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: async ({ id, isRead }: { id: string; isRead: boolean }) => {
      const resp = await authFetch(`/api/requirements/${id}/read`, {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ is_read: isRead }),
      });
      if (!resp.ok) throw new Error(await readErrorMessage(resp, "更新已读状态失败"));
      return (await resp.json()) as { data: RequirementItem };
    },
    onSuccess: () => {
      void qc.invalidateQueries({ queryKey: ["requirements"] });
    },
  });
}

export function useTriageRequirementMutation() {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: async ({
      id,
      payload,
    }: {
      id: string;
      payload: RequirementTriagePayload;
    }) => {
      const resp = await authFetch(`/api/requirements/${id}/triage`, {
        method: "PATCH",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify(payload),
      });
      if (!resp.ok) throw new Error(await readErrorMessage(resp, "保存加工方案失败"));
      return (await resp.json()) as { data: RequirementItem };
    },
    onSuccess: () => {
      void qc.invalidateQueries({ queryKey: ["requirements"] });
    },
  });
}

export function useDeleteRequirementMutation() {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: async (id: string) => {
      const resp = await authFetch(`/api/requirements/${id}`, {
        method: "DELETE",
      });
      if (!resp.ok) throw new Error(await readErrorMessage(resp, "删除需求失败"));
      return (await resp.json()) as { deleted: boolean };
    },
    onSuccess: () => {
      void qc.invalidateQueries({ queryKey: ["requirements"] });
    },
  });
}
