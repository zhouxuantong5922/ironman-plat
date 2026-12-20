"""Upgrade /ai-hub with personalized refreshable prompt cards, modern auto-expanding Composer
(+ upload files / attach business tables / inline model switcher), and pure-stdlib file parsing.
"""

from __future__ import annotations

from pathlib import Path

ROOT = Path.cwd()

AI_HUB_ROUTER_CONTENT = r'''"""统一 AI 工作台路由：多模型配置与连通性测试、5 大业务表只读 Agent、附件解析、个人历史对话与审计日志。"""

from __future__ import annotations

from typing import Any

from fastapi import APIRouter, Depends, Query
from pydantic import BaseModel, Field
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.auth import get_current_user
from app.db.database import get_main_db
from app.services import ai_hub_service

router = APIRouter(prefix="/api/ai-hub", tags=["ai-hub"])


class ProviderPatchRequest(BaseModel):
    mode: str | None = Field(default=None, pattern="^(mock|live)$")
    base_url: str | None = Field(default=None, max_length=255)
    default_model: str | None = Field(default=None, max_length=128)
    api_key: str | None = Field(default=None, max_length=512)
    enabled: bool | None = None


class ProviderTestRequest(BaseModel):
    base_url: str | None = Field(default=None, max_length=255)
    default_model: str | None = Field(default=None, max_length=128)
    api_key: str | None = Field(default=None, max_length=512)


class AttachmentPayload(BaseModel):
    name: str = Field(..., min_length=1, max_length=200)
    content: str = Field(..., min_length=1, max_length=16000)


class ParseFileRequest(BaseModel):
    filename: str = Field(..., min_length=1, max_length=255)
    content_base64: str = Field(..., min_length=1, max_length=12_000_000)


class AiChatRequest(BaseModel):
    question: str = Field(..., min_length=1, max_length=6000)
    scene: str = Field(
        default="codex_analysis",
        pattern="^(kb_qa|biz_data|codex_analysis|general_chat)$",
    )
    provider_key: str = Field(default="deepseek", pattern="^(ollama|deepseek|qwen)$")
    model_override: str | None = Field(default=None, max_length=128)
    allow_external_summary: bool = False
    selected_tools: list[str] | None = None
    session_id: str | None = Field(default=None, max_length=64)
    attachments: list[AttachmentPayload] | None = None


class SessionPatchRequest(BaseModel):
    title: str | None = Field(default=None, min_length=1, max_length=200)
    is_pinned: bool | None = None


@router.get("/overview", summary="获取 AI 模型通道状态、Ollama 自动探测与只读业务表清单")
async def get_overview(
    db: AsyncSession = Depends(get_main_db),
    _user: dict[str, Any] = Depends(get_current_user),
) -> dict[str, Any]:
    return await ai_hub_service.get_ai_hub_overview(db)


@router.patch("/providers/{provider_key}", summary="保存 AI 通道配置（URL / 模型 / API Key / 模式）")
async def patch_provider(
    provider_key: str,
    body: ProviderPatchRequest,
    db: AsyncSession = Depends(get_main_db),
    user: dict[str, Any] = Depends(get_current_user),
) -> dict[str, Any]:
    actor = str(user.get("display_name") or user.get("username") or "管理员")
    return await ai_hub_service.update_provider_config(
        db,
        provider_key,
        mode=body.mode,
        base_url=body.base_url,
        default_model=body.default_model,
        api_key=body.api_key,
        enabled=body.enabled,
        updated_by=actor,
    )


@router.post(
    "/providers/{provider_key}/test",
    summary="一键测试 DeepSeek / 百炼千问 / Ollama / WeKnora 连通性",
)
async def test_provider(
    provider_key: str,
    body: ProviderTestRequest,
    db: AsyncSession = Depends(get_main_db),
    _user: dict[str, Any] = Depends(get_current_user),
) -> dict[str, Any]:
    return await ai_hub_service.test_provider_connection(
        db,
        provider_key,
        base_url_override=body.base_url,
        model_override=body.default_model,
        api_key_override=body.api_key,
    )


@router.post("/parse-file", summary="解析上传的 Word / Excel / CSV / TXT 文件文本")
async def parse_uploaded_file(
    body: ParseFileRequest,
    _user: dict[str, Any] = Depends(get_current_user),
) -> dict[str, Any]:
    return ai_hub_service.parse_uploaded_file_base64(
        filename=body.filename,
        content_base64=body.content_base64,
    )


@router.get("/sessions", summary="获取当前用户的 AI 历史对话列表")
async def list_sessions(
    q: str | None = Query(default=None, max_length=100),
    limit: int = Query(default=50, ge=1, le=200),
    db: AsyncSession = Depends(get_main_db),
    user: dict[str, Any] = Depends(get_current_user),
) -> dict[str, Any]:
    return {"items": await ai_hub_service.list_chat_sessions(db, user=user, q=q, limit=limit)}


@router.get("/sessions/{session_id}/messages", summary="获取单条历史对话的完整消息与明细表")
async def get_session_messages(
    session_id: str,
    db: AsyncSession = Depends(get_main_db),
    user: dict[str, Any] = Depends(get_current_user),
) -> dict[str, Any]:
    return await ai_hub_service.get_chat_session_messages(db, session_id=session_id, user=user)


@router.patch("/sessions/{session_id}", summary="置顶/取消置顶或重命名历史对话")
async def patch_session(
    session_id: str,
    body: SessionPatchRequest,
    db: AsyncSession = Depends(get_main_db),
    user: dict[str, Any] = Depends(get_current_user),
) -> dict[str, Any]:
    return await ai_hub_service.update_chat_session(
        db,
        session_id=session_id,
        user=user,
        title=body.title,
        is_pinned=body.is_pinned,
    )


@router.delete("/sessions/{session_id}", summary="删除当前用户的某条历史对话")
async def delete_session(
    session_id: str,
    db: AsyncSession = Depends(get_main_db),
    user: dict[str, Any] = Depends(get_current_user),
) -> dict[str, Any]:
    await ai_hub_service.delete_chat_session(db, session_id=session_id, user=user)
    return {"ok": True}


@router.post("/chat", summary="统一 AI 问答与原生只读数据分析 Agent（支持附件与多轮持久化）")
async def ai_chat(
    body: AiChatRequest,
    db: AsyncSession = Depends(get_main_db),
    user: dict[str, Any] = Depends(get_current_user),
) -> dict[str, Any]:
    return await ai_hub_service.run_ai_chat(
        db,
        question=body.question,
        scene=body.scene,
        provider_key=body.provider_key,
        model_override=body.model_override,
        allow_external_summary=body.allow_external_summary,
        selected_tools=body.selected_tools,
        session_id=body.session_id,
        attachments=[a.model_dump() for a in body.attachments] if body.attachments else None,
        user=user,
    )


@router.get("/audit-logs", summary="查询 AI 调用审计日志")
async def get_audit_logs(
    limit: int = Query(default=30, ge=1, le=200),
    db: AsyncSession = Depends(get_main_db),
    _user: dict[str, Any] = Depends(get_current_user),
) -> dict[str, Any]:
    return {"items": await ai_hub_service.list_audit_logs(db, limit=limit)}
'''

AI_HUB_TS_CONTENT = r'''import { authFetch } from "../lib/auth-http";

export type AiScene = "kb_qa" | "biz_data" | "codex_analysis" | "general_chat";
export type AiProviderKey = "ollama" | "deepseek" | "qwen";

export interface AiProviderStatus {
  readonly provider_key: string;
  readonly display_name: string;
  readonly mode: "mock" | "live";
  readonly base_url: string;
  readonly default_model: string;
  readonly data_zone: string;
  readonly enabled: boolean;
  readonly api_key_configured: boolean;
  readonly api_key_masked?: string;
  readonly api_key_source?: "portal_db" | "env" | "unset";
  readonly online: boolean | null;
  readonly detected_models: readonly string[];
  readonly updated_by: string;
}

export interface BizDataTable {
  readonly key: string;
  readonly title: string;
  readonly route_path: string;
  readonly summary_kpis: readonly {
    readonly label: string;
    readonly value: string;
  }[];
  readonly columns: readonly string[];
  readonly rows: readonly (readonly string[])[];
}

export interface AiTraceStep {
  readonly stage: "firewall" | "data_source" | "model" | "audit";
  readonly label: string;
  readonly status: "ok" | "warn" | "error";
  readonly duration_ms: number;
  readonly detail: string;
}

export interface AiAttachmentPayload {
  readonly name: string;
  readonly content: string;
}

export interface ParsedFileResponse {
  readonly filename: string;
  readonly char_count: number;
  readonly preview: string;
  readonly text: string;
}

export interface AiHubOverviewResponse {
  readonly providers: readonly AiProviderStatus[];
  readonly ollama_online: boolean;
  readonly ollama_models: readonly string[];
  readonly biz_tools: readonly {
    readonly key: string;
    readonly label: string;
    readonly route?: string;
  }[];
}

export interface AiProviderTestResponse {
  readonly ok: boolean;
  readonly provider_key: string;
  readonly model: string;
  readonly latency_ms: number;
  readonly message: string;
  readonly reply_preview: string;
}

export interface AiChatResponse {
  readonly reply: string;
  readonly scene: AiScene;
  readonly data_zone: string;
  readonly provider_key: string;
  readonly model_name: string;
  readonly execution_mode: "live" | "mock";
  readonly firewall_note: string | null;
  readonly tools_used: readonly string[];
  readonly citations: readonly { readonly doc: string; readonly summary: string }[];
  readonly tables: readonly BizDataTable[];
  readonly latency_ms: number;
  readonly timing_ms?: {
    readonly db_ms: number;
    readonly llm_ms: number;
    readonly total_ms: number;
  };
  readonly trace?: readonly AiTraceStep[];
  readonly session_id?: string | null;
  readonly session_title?: string | null;
}

export interface AiChatSessionItem {
  readonly id: string;
  readonly title: string;
  readonly scene: AiScene;
  readonly provider_key: AiProviderKey;
  readonly is_pinned: boolean;
  readonly message_count: number;
  readonly created_at: string | null;
  readonly updated_at: string | null;
}

export interface AiChatHistoryMessage {
  readonly id: string;
  readonly role: "user" | "assistant";
  readonly content: string;
  readonly meta?: AiChatResponse | null;
  readonly created_at: string | null;
}

export interface AiChatSessionDetail {
  readonly session: AiChatSessionItem;
  readonly messages: readonly AiChatHistoryMessage[];
}

export interface AiAuditLogItem {
  readonly id: string;
  readonly user_name: string;
  readonly department_name: string;
  readonly scene: string;
  readonly data_zone: string;
  readonly provider_key: string;
  readonly model_name: string;
  readonly execution_mode: string;
  readonly tools_used: readonly string[];
  readonly prompt_preview: string;
  readonly latency_ms: number;
  readonly status: string;
  readonly created_at: string | null;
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

export async function fetchAiHubOverviewApi(): Promise<AiHubOverviewResponse> {
  const res = await authFetch("/api/ai-hub/overview");
  return parseJson<AiHubOverviewResponse>(res);
}

export async function updateAiProviderApi(
  providerKey: string,
  payload: {
    mode?: "mock" | "live";
    base_url?: string;
    default_model?: string;
    api_key?: string;
    enabled?: boolean;
  },
): Promise<AiHubOverviewResponse> {
  const res = await authFetch(
    `/api/ai-hub/providers/${encodeURIComponent(providerKey)}`,
    {
      method: "PATCH",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify(payload),
    },
  );
  return parseJson<AiHubOverviewResponse>(res);
}

export async function testAiProviderApi(
  providerKey: string,
  payload: {
    base_url?: string;
    default_model?: string;
    api_key?: string;
  },
): Promise<AiProviderTestResponse> {
  const res = await authFetch(
    `/api/ai-hub/providers/${encodeURIComponent(providerKey)}/test`,
    {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify(payload),
    },
  );
  return parseJson<AiProviderTestResponse>(res);
}

export async function parseAiAttachmentApi(payload: {
  filename: string;
  content_base64: string;
}): Promise<ParsedFileResponse> {
  const res = await authFetch("/api/ai-hub/parse-file", {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify(payload),
  });
  return parseJson<ParsedFileResponse>(res);
}

export async function sendAiChatApi(payload: {
  question: string;
  scene: AiScene;
  provider_key: AiProviderKey;
  model_override?: string;
  allow_external_summary?: boolean;
  selected_tools?: string[];
  session_id?: string | null;
  attachments?: AiAttachmentPayload[];
}): Promise<AiChatResponse> {
  const res = await authFetch("/api/ai-hub/chat", {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify(payload),
  });
  return parseJson<AiChatResponse>(res);
}

export async function fetchAiSessionsApi(
  q?: string,
  limit = 50,
): Promise<AiChatSessionItem[]> {
  const params = new URLSearchParams({ limit: String(limit) });
  if (q && q.trim()) params.set("q", q.trim());
  const res = await authFetch(`/api/ai-hub/sessions?${params.toString()}`);
  const data = await parseJson<{ items: AiChatSessionItem[] }>(res);
  return data.items;
}

export async function fetchAiSessionMessagesApi(
  sessionId: string,
): Promise<AiChatSessionDetail> {
  const res = await authFetch(
    `/api/ai-hub/sessions/${encodeURIComponent(sessionId)}/messages`,
  );
  return parseJson<AiChatSessionDetail>(res);
}

export async function updateAiSessionApi(
  sessionId: string,
  payload: { title?: string; is_pinned?: boolean },
): Promise<AiChatSessionItem> {
  const res = await authFetch(
    `/api/ai-hub/sessions/${encodeURIComponent(sessionId)}`,
    {
      method: "PATCH",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify(payload),
    },
  );
  return parseJson<AiChatSessionItem>(res);
}

export async function deleteAiSessionApi(sessionId: string): Promise<void> {
  const res = await authFetch(
    `/api/ai-hub/sessions/${encodeURIComponent(sessionId)}`,
    { method: "DELETE" },
  );
  await parseJson<{ ok: boolean }>(res);
}

export async function fetchAiAuditLogsApi(
  limit = 30,
): Promise<AiAuditLogItem[]> {
  const res = await authFetch(`/api/ai-hub/audit-logs?limit=${limit}`);
  const data = await parseJson<{ items: AiAuditLogItem[] }>(res);
  return data.items;
}
'''

AI_HUB_PAGE_CONTENT = r'''import {
  useEffect,
  useMemo,
  useRef,
  useState,
  type ChangeEvent,
  type DragEvent,
  type MouseEvent,
  type ReactNode,
} from "react";
import { Link } from "react-router";
import {
  ArrowUp,
  BarChart3,
  BookOpen,
  Check,
  CheckCircle2,
  ChevronDown,
  Copy,
  Database,
  ExternalLink,
  FileSpreadsheet,
  FileText,
  Loader2,
  MessageSquare,
  PanelLeftClose,
  PanelLeftOpen,
  Paperclip,
  Pencil,
  Pin,
  PlugZap,
  Plus,
  RefreshCw,
  Save,
  Search,
  Settings2,
  ShieldAlert,
  ShieldCheck,
  Sparkles,
  SquarePen,
  Trash2,
  X,
  XCircle,
} from "lucide-react";

import {
  deleteAiSessionApi,
  fetchAiAuditLogsApi,
  fetchAiHubOverviewApi,
  fetchAiSessionMessagesApi,
  fetchAiSessionsApi,
  parseAiAttachmentApi,
  sendAiChatApi,
  testAiProviderApi,
  updateAiProviderApi,
  updateAiSessionApi,
  type AiAttachmentPayload,
  type AiAuditLogItem,
  type AiChatResponse,
  type AiChatSessionItem,
  type AiHubOverviewResponse,
  type AiProviderKey,
  type AiProviderTestResponse,
  type AiScene,
} from "../../api/aiHub";
import { useAuth } from "../../contexts/AuthContext";
import { Badge } from "#components/ui/badge";
import { Button } from "#components/ui/button";
import { Input } from "#components/ui/input";

interface ChatMessage {
  readonly id: string;
  readonly role: "user" | "assistant";
  readonly text: string;
  readonly meta?: AiChatResponse | null;
  readonly isError?: boolean;
  readonly attachedNames?: readonly string[];
}

interface ProviderDraft {
  base_url: string;
  default_model: string;
  api_key: string;
}

type PersonaKey =
  | "auto"
  | "exec"
  | "sales"
  | "purchase"
  | "engineering"
  | "finance"
  | "general";

interface PromptCardItem {
  readonly persona: Exclude<PersonaKey, "auto">;
  readonly tag: string;
  readonly scene: AiScene;
  readonly tools?: readonly string[];
  readonly title: string;
  readonly prompt: string;
}

const PERSONA_TABS: readonly { readonly id: PersonaKey; readonly label: string }[] = [
  { id: "auto", label: "猜你想问" },
  { id: "exec", label: "管理经营" },
  { id: "sales", label: "销售与回款" },
  { id: "purchase", label: "采购与成本" },
  { id: "engineering", label: "工程与国标" },
  { id: "finance", label: "财务与毛利" },
  { id: "general", label: "日常办公" },
];

const PROMPT_LIBRARY: readonly PromptCardItem[] = [
  {
    persona: "exec",
    tag: "经营风控",
    scene: "codex_analysis",
    tools: ["receivables", "purchase_margin"],
    title: "应收逾期 Top 10 与低毛利预警",
    prompt:
      "拉取当前应收逾期 Top 10 与低毛利预警订单，分析资金回笼和成本风险并给出催收与降本建议",
  },
  {
    persona: "exec",
    tag: "全局体检",
    scene: "codex_analysis",
    tools: ["sales_orders", "receivables", "mrp_kitting"],
    title: "公司签单、回款与交付三维度体检",
    prompt:
      "汇总当前销售订单、应收未回款和 MRP 项目交付进度，用 3 条结论指出当前最大经营瓶颈",
  },
  {
    persona: "exec",
    tag: "数智推进",
    scene: "biz_data",
    tools: ["requirements", "roadmap"],
    title: "全员痛点需求与规划推进周报",
    prompt:
      "统计全员痛点需求未读项与平台规划评估台各阶段进度，输出一份可直接发管理层群的周报摘要",
  },
  {
    persona: "sales",
    tag: "回款催收",
    scene: "codex_analysis",
    tools: ["receivables"],
    title: "超期大额客户分级催收清单",
    prompt:
      "按逾期天数和未回款金额分析当前应收逾期台账，区分质保金与争议款，给出分级催收策略",
  },
  {
    persona: "sales",
    tag: "大单复盘",
    scene: "codex_analysis",
    tools: ["sales_orders"],
    title: "近期大额销售订单结构与实现率",
    prompt:
      "分析当前销售订单总额、已实现未税收入与在手待履约池，指出重点关注的大额项目",
  },
  {
    persona: "sales",
    tag: "商务文案",
    scene: "general_chat",
    title: "起草大客户到期质保金催收函",
    prompt:
      "帮我起草一封给消防成套项目总包方的礼貌专业催收邮件，重点沟通验收后质保金与到期进度款结算",
  },
  {
    persona: "purchase",
    tag: "降本防呆滞",
    scene: "codex_analysis",
    tools: ["purchase_margin", "mrp_kitting"],
    title: "低毛利订单与 MOQ 呆滞风险排查",
    prompt:
      "分析当前采购动态 MRP 成本、低毛利预警订单与 MOQ 呆滞风险金额，给出采购降本和控呆滞动作",
  },
  {
    persona: "purchase",
    tag: "齐套预警",
    scene: "codex_analysis",
    tools: ["mrp_kitting"],
    title: "无 BOM 预警与高成本项目盘点",
    prompt:
      "排查当前 MRP 项目齐套台账中无 BOM 或交付滞后的项目，列出本周采购和计划必须跟进的清单",
  },
  {
    persona: "purchase",
    tag: "供应商谈判",
    scene: "general_chat",
    title: "核心泵阀/控制柜供应商议价提纲",
    prompt:
      "帮我整理一份针对消防水泵与电气控制柜核心供应商的年度框架降价谈判提纲（含质量、交期、账期筹码）",
  },
  {
    persona: "engineering",
    tag: "BOM 巡检",
    scene: "codex_analysis",
    tools: ["bom_audit"],
    title: "未关闭高危 BOM/MRP 异常治理",
    prompt:
      "汇总当前未关闭的 BOM/MRP 巡检高危问题，按责任人与规则类型归类并给出本周治理优先级",
  },
  {
    persona: "engineering",
    tag: "消防国标",
    scene: "kb_qa",
    title: "GB 50974 控制柜防护与机械应急",
    prompt:
      "GB 50974 对消防水泵控制柜的防护等级、双电源切换和机械应急启动有哪些强制验收条款？",
  },
  {
    persona: "engineering",
    tag: "3C 验收",
    scene: "kb_qa",
    title: "消防水泵机组 3C 送检与水压试验",
    prompt:
      "消防水泵机组 3C 认证一致性核查和出厂水压/性能试验的关键留痕资料清单是什么？",
  },
  {
    persona: "engineering",
    tag: "水泵房规范",
    scene: "kb_qa",
    title: "GB 50016 消防水泵房耐火与防水淹",
    prompt:
      "GB 50016 对消防水泵房防水淹、耐火等级和疏散出口的设计与验收红线是什么？",
  },
  {
    persona: "finance",
    tag: "利润穿透",
    scene: "codex_analysis",
    tools: ["sales_orders", "purchase_margin", "receivables"],
    title: "综合材料毛利率与应收占用对比",
    prompt:
      "对比当前核算订单综合材料毛利总额与逾期应收总额，评估现金流安全垫与回款目标",
  },
  {
    persona: "finance",
    tag: "争议款核查",
    scene: "codex_analysis",
    tools: ["receivables"],
    title: "争议款与高账龄风险池盘点",
    prompt:
      "统计当前应收台账中的争议款笔数、风险池分布及账龄结构，提示财务计提与法务介入节点",
  },
  {
    persona: "general",
    tag: "会议纪要",
    scene: "general_chat",
    title: "消防项目周例会纪要与行动项",
    prompt:
      "请给我一套标准化的消防成套项目交付周例会纪要模板（含进度红黄绿灯、卡点责任人、下周节点）",
  },
  {
    persona: "general",
    tag: "标书润色",
    scene: "general_chat",
    title: "投标技术偏离表与售后服务承诺",
    prompt:
      "帮我写一段用于医院/轨交消防给水成套项目投标的售后服务与 24 小时应急响应承诺方案",
  },
  {
    persona: "general",
    tag: "文件速读",
    scene: "general_chat",
    title: "上传 Word/Excel 合同或报价单速读",
    prompt:
      "请帮我提炼我即将上传的文档/表格中的核心数据、风险条款与待确认事项（点击左下角 + 上传文件）",
  },
];

const SCENES: readonly {
  readonly id: AiScene;
  readonly label: string;
  readonly shortDesc: string;
}[] = [
  { id: "codex_analysis", label: "智能数据分析", shortDesc: "查 5 大业务表" },
  { id: "kb_qa", label: "消防国标知识库", shortDesc: "WeKnora / 国标" },
  { id: "biz_data", label: "跨部门速查", shortDesc: "汇总指标/痛点" },
  { id: "general_chat", label: "办公与文件分析", shortDesc: "文案/上传文件" },
];

const PROVIDER_HINTS: Record<
  string,
  {
    readonly urlPlaceholder: string;
    readonly modelPlaceholder: string;
    readonly docHint: string;
    readonly supportsKey: boolean;
  }
> = {
  deepseek: {
    urlPlaceholder: "https://api.deepseek.com/v1",
    modelPlaceholder: "deepseek-chat 或 deepseek-reasoner",
    docHint: "DeepSeek 开放平台 OpenAI 兼容接口（公网绿区/脱敏摘要）",
    supportsKey: true,
  },
  qwen: {
    urlPlaceholder: "https://dashscope.aliyuncs.com/compatible-mode/v1",
    modelPlaceholder: "qwen-plus / qwen-max / qwen-turbo",
    docHint: "阿里云百炼 OpenAI 兼容接口（北京地域）",
    supportsKey: true,
  },
  ollama: {
    urlPlaceholder: "http://127.0.0.1:11434",
    modelPlaceholder: "gpt（或本机 ollama list 模型名）",
    docHint: "本机/内网 Ollama（数据 100% 不出内网，支持红区原始明细分析）",
    supportsKey: false,
  },
  weknora: {
    urlPlaceholder: "http://127.0.0.1:8080",
    modelPlaceholder: "weknora-kb",
    docHint: "内网 WeKnora 知识库检索 API（拿到 Key 后填入即可切 Live）",
    supportsKey: true,
  },
};

function inferDefaultPersona(
  deptName: string | null | undefined,
  title: string | null | undefined,
): Exclude<PersonaKey, "auto"> {
  const s = `${deptName || ""} ${title || ""}`.toLowerCase();
  if (/(销售|商务|营销|市场|客户|大区)/.test(s)) return "sales";
  if (/(采购|供应|计划|物控|仓储|mrp)/.test(s)) return "purchase";
  if (/(工程|研发|技术|设计|质检|品控|生产|工艺)/.test(s)) return "engineering";
  if (/(财务|会计|资金|审计|成本)/.test(s)) return "finance";
  if (/(总经|副总|董事|总裁|it|信息|数字|架构)/.test(s)) return "exec";
  return "general";
}

function renderInlineMarkdown(text: string): ReactNode[] {
  const parts = text.split(/(\*\*[^*]+\*\*|`[^`]+`)/g);
  return parts.map((part, idx) => {
    if (part.startsWith("**") && part.endsWith("**") && part.length > 4) {
      return (
        <strong key={idx} className="font-semibold text-foreground">
          {part.slice(2, -2)}
        </strong>
      );
    }
    if (part.startsWith("`") && part.endsWith("`") && part.length > 2) {
      return (
        <code
          key={idx}
          className="rounded bg-muted px-1 py-0.5 font-mono text-[11px] text-foreground"
        >
          {part.slice(1, -1)}
        </code>
      );
    }
    return <span key={idx}>{part}</span>;
  });
}

function SimpleMarkdown({ content }: { readonly content: string }) {
  const lines = content.replace(/\r\n/g, "\n").split("\n");
  const blocks: ReactNode[] = [];
  let i = 0;

  while (i < lines.length) {
    const line = lines[i];
    const trimmed = line.trim();

    if (!trimmed) {
      i += 1;
      continue;
    }

    if (
      trimmed.startsWith("|") &&
      i + 1 < lines.length &&
      /^\|[\s:|-]+\|?$/.test(lines[i + 1].trim())
    ) {
      const parseRow = (r: string) =>
        r
          .trim()
          .replace(/^\|/, "")
          .replace(/\|$/, "")
          .split("|")
          .map((c) => c.trim());
      const headers = parseRow(trimmed);
      i += 2;
      const bodyRows: string[][] = [];
      while (i < lines.length && lines[i].trim().startsWith("|")) {
        bodyRows.push(parseRow(lines[i]));
        i += 1;
      }
      blocks.push(
        <div
          key={`tbl_${i}`}
          className="my-2 overflow-x-auto rounded-lg border bg-card"
        >
          <table className="w-full text-left text-[11px]">
            <thead className="border-b bg-muted/40 text-muted-foreground">
              <tr>
                {headers.map((h, hIdx) => (
                  <th
                    key={hIdx}
                    className="whitespace-nowrap px-2.5 py-1.5 font-semibold"
                  >
                    {renderInlineMarkdown(h)}
                  </th>
                ))}
              </tr>
            </thead>
            <tbody className="divide-y">
              {bodyRows.map((row, rIdx) => (
                <tr key={rIdx} className="hover:bg-muted/20">
                  {row.map((cell, cIdx) => (
                    <td key={cIdx} className="px-2.5 py-1.5">
                      {renderInlineMarkdown(cell)}
                    </td>
                  ))}
                </tr>
              ))}
            </tbody>
          </table>
        </div>,
      );
      continue;
    }

    const hMatch = /^(#{1,4})\s+(.+)$/.exec(trimmed);
    if (hMatch) {
      const level = hMatch[1].length;
      blocks.push(
        <div
          key={`h_${i}`}
          className={
            level <= 2
              ? "mt-3 mb-1.5 text-[13px] font-bold text-foreground"
              : "mt-2.5 mb-1 text-xs font-semibold text-foreground"
          }
        >
          {renderInlineMarkdown(hMatch[2])}
        </div>,
      );
      i += 1;
      continue;
    }

    if (/^[-*•]\s+/.test(trimmed)) {
      const items: string[] = [];
      while (i < lines.length && /^[-*•]\s+/.test(lines[i].trim())) {
        items.push(lines[i].trim().replace(/^[-*•]\s+/, ""));
        i += 1;
      }
      blocks.push(
        <ul key={`ul_${i}`} className="my-1.5 list-disc space-y-1 pl-4">
          {items.map((it, idx) => (
            <li key={idx}>{renderInlineMarkdown(it)}</li>
          ))}
        </ul>,
      );
      continue;
    }

    if (/^\d+\.\s+/.test(trimmed)) {
      const items: string[] = [];
      while (i < lines.length && /^\d+\.\s+/.test(lines[i].trim())) {
        items.push(lines[i].trim().replace(/^\d+\.\s+/, ""));
        i += 1;
      }
      blocks.push(
        <ol key={`ol_${i}`} className="my-1.5 list-decimal space-y-1 pl-4">
          {items.map((it, idx) => (
            <li key={idx}>{renderInlineMarkdown(it)}</li>
          ))}
        </ol>,
      );
      continue;
    }

    blocks.push(
      <p key={`p_${i}`} className="my-1 leading-relaxed">
        {renderInlineMarkdown(line)}
      </p>,
    );
    i += 1;
  }

  return <div className="space-y-0.5">{blocks}</div>;
}

export function AiHubPage() {
  const { user } = useAuth();
  const [overview, setOverview] = useState<AiHubOverviewResponse | null>(null);
  const [auditLogs, setAuditLogs] = useState<AiAuditLogItem[]>([]);
  const [activeTab, setActiveTab] = useState<"chat" | "config">("chat");

  // Sidebar & session history
  const [sidebarOpen, setSidebarOpen] = useState(true);
  const [sessions, setSessions] = useState<AiChatSessionItem[]>([]);
  const [sessionSearch, setSessionSearch] = useState("");
  const [activeSessionId, setActiveSessionId] = useState<string | null>(null);
  const [loadingSession, setLoadingSession] = useState(false);
  const [renamingId, setRenamingId] = useState<string | null>(null);
  const [renameText, setRenameText] = useState("");

  // Welcome prompt suggestions
  const [personaFilter, setPersonaFilter] = useState<PersonaKey>("auto");
  const [promptSeed, setPromptSeed] = useState(0);

  // Composer popovers & attachments
  const [plusMenuOpen, setPlusMenuOpen] = useState(false);
  const [modelMenuOpen, setModelMenuOpen] = useState(false);
  const [attachments, setAttachments] = useState<AiAttachmentPayload[]>([]);
  const [uploadingFile, setUploadingFile] = useState(false);
  const [isDragging, setIsDragging] = useState(false);

  // Chat state
  const [scene, setScene] = useState<AiScene>("codex_analysis");
  const [provider, setProvider] = useState<AiProviderKey>("deepseek");
  const [modelOverride, setModelOverride] = useState("");
  const [allowExternalSummary, setAllowExternalSummary] = useState(true);
  const [selectedTools, setSelectedTools] = useState<string[]>([]);
  const [input, setInput] = useState("");
  const [sending, setSending] = useState(false);
  const [elapsedMs, setElapsedMs] = useState(0);
  const [messages, setMessages] = useState<ChatMessage[]>([]);
  const [copiedId, setCopiedId] = useState<string | null>(null);
  const [banner, setBanner] = useState<string | null>(null);

  // Provider config state
  const [drafts, setDrafts] = useState<Record<string, ProviderDraft>>({});
  const [savingKey, setSavingKey] = useState<string | null>(null);
  const [testingKey, setTestingKey] = useState<string | null>(null);
  const [testResults, setTestResults] = useState<
    Record<string, AiProviderTestResponse>
  >({});

  const messagesEndRef = useRef<HTMLDivElement | null>(null);
  const textareaRef = useRef<HTMLTextAreaElement | null>(null);
  const fileInputRef = useRef<HTMLInputElement | null>(null);

  const syncDraftsFromOverview = (ov: AiHubOverviewResponse) => {
    setDrafts((prev) => {
      const next: Record<string, ProviderDraft> = {};
      for (const p of ov.providers) {
        next[p.provider_key] = {
          base_url: prev[p.provider_key]?.base_url ?? p.base_url,
          default_model: prev[p.provider_key]?.default_model ?? p.default_model,
          api_key: prev[p.provider_key]?.api_key ?? "",
        };
      }
      return next;
    });
  };

  const loadOverview = async (resetDrafts = false) => {
    try {
      const ov = await fetchAiHubOverviewApi();
      setOverview(ov);
      if (resetDrafts) {
        const fresh: Record<string, ProviderDraft> = {};
        for (const p of ov.providers) {
          fresh[p.provider_key] = {
            base_url: p.base_url,
            default_model: p.default_model,
            api_key: "",
          };
        }
        setDrafts(fresh);
      } else {
        syncDraftsFromOverview(ov);
      }
      if (ov.ollama_models.length > 0 && !modelOverride) {
        setModelOverride(ov.ollama_models[0]);
      }
    } catch (err) {
      setBanner(err instanceof Error ? err.message : String(err));
    }
  };

  const loadAudit = async () => {
    try {
      setAuditLogs(await fetchAiAuditLogsApi(30));
    } catch {
      // ignore
    }
  };

  const loadSessions = async (q?: string) => {
    try {
      setSessions(await fetchAiSessionsApi(q, 60));
    } catch {
      // ignore
    }
  };

  useEffect(() => {
    void loadOverview(true);
    void loadAudit();
    void loadSessions();
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, []);

  useEffect(() => {
    const timer = window.setTimeout(() => {
      void loadSessions(sessionSearch);
    }, 220);
    return () => window.clearTimeout(timer);
  }, [sessionSearch]);

  useEffect(() => {
    if (!sending) {
      setElapsedMs(0);
      return;
    }
    const started = Date.now();
    const timer = window.setInterval(() => {
      setElapsedMs(Date.now() - started);
    }, 200);
    return () => window.clearInterval(timer);
  }, [sending]);

  useEffect(() => {
    messagesEndRef.current?.scrollIntoView({ behavior: "smooth", block: "end" });
  }, [messages.length, sending]);

  // Auto-resize textarea height based on content
  useEffect(() => {
    const el = textareaRef.current;
    if (!el) return;
    el.style.height = "auto";
    el.style.height = `${Math.min(el.scrollHeight, 180)}px`;
  }, [input]);

  const activeProviderObj = useMemo(
    () => overview?.providers.find((p) => p.provider_key === provider),
    [overview, provider],
  );

  const currentModelDisplay = useMemo(() => {
    const labelMap: Record<AiProviderKey, string> = {
      deepseek: "DeepSeek",
      qwen: "百炼千问",
      ollama: "本地 Ollama",
    };
    const model =
      provider === "ollama" && modelOverride.trim()
        ? modelOverride.trim()
        : activeProviderObj?.default_model || provider;
    return `${labelMap[provider]} · ${model}`;
  }, [provider, modelOverride, activeProviderObj]);

  const defaultPersona = useMemo(
    () => inferDefaultPersona(user?.dept_name, user?.title),
    [user?.dept_name, user?.title],
  );

  const visiblePromptCards = useMemo(() => {
    const pool =
      personaFilter === "auto"
        ? [
            ...PROMPT_LIBRARY.filter((c) => c.persona === defaultPersona),
            ...PROMPT_LIBRARY.filter((c) => c.persona !== defaultPersona),
          ]
        : PROMPT_LIBRARY.filter((c) => c.persona === personaFilter);
    if (pool.length <= 4) return pool;
    const offset = (promptSeed * 4) % pool.length;
    const picked: PromptCardItem[] = [];
    for (let idx = 0; idx < 4; idx += 1) {
      picked.push(pool[(offset + idx) % pool.length]);
    }
    return picked;
  }, [personaFilter, defaultPersona, promptSeed]);

  const handleNewChat = () => {
    setActiveSessionId(null);
    setMessages([]);
    setAttachments([]);
    setBanner(null);
    setActiveTab("chat");
  };

  const handleSelectSession = async (sess: AiChatSessionItem) => {
    setActiveTab("chat");
    setActiveSessionId(sess.id);
    setLoadingSession(true);
    setBanner(null);
    try {
      const detail = await fetchAiSessionMessagesApi(sess.id);
      setScene(detail.session.scene);
      if (
        detail.session.provider_key === "ollama" ||
        detail.session.provider_key === "deepseek" ||
        detail.session.provider_key === "qwen"
      ) {
        setProvider(detail.session.provider_key);
      }
      setMessages(
        detail.messages.map((m) => ({
          id: m.id,
          role: m.role,
          text: m.content,
          meta: m.meta ?? undefined,
        })),
      );
    } catch (err) {
      setBanner(err instanceof Error ? err.message : String(err));
    } finally {
      setLoadingSession(false);
    }
  };

  const handleTogglePin = async (e: MouseEvent, sess: AiChatSessionItem) => {
    e.stopPropagation();
    try {
      await updateAiSessionApi(sess.id, { is_pinned: !sess.is_pinned });
      await loadSessions(sessionSearch);
    } catch (err) {
      setBanner(err instanceof Error ? err.message : String(err));
    }
  };

  const handleCommitRename = async (sessId: string) => {
    const trimmed = renameText.trim();
    setRenamingId(null);
    if (!trimmed) return;
    try {
      await updateAiSessionApi(sessId, { title: trimmed });
      await loadSessions(sessionSearch);
    } catch (err) {
      setBanner(err instanceof Error ? err.message : String(err));
    }
  };

  const handleDeleteSession = async (e: MouseEvent, sessId: string) => {
    e.stopPropagation();
    try {
      await deleteAiSessionApi(sessId);
      if (activeSessionId === sessId) {
        setActiveSessionId(null);
        setMessages([]);
      }
      await loadSessions(sessionSearch);
    } catch (err) {
      setBanner(err instanceof Error ? err.message : String(err));
    }
  };

  const handleCopyText = async (id: string, text: string) => {
    try {
      await navigator.clipboard.writeText(text);
      setCopiedId(id);
      window.setTimeout(() => {
        setCopiedId((cur) => (cur === id ? null : cur));
      }, 1800);
    } catch {
      setBanner("复制失败，请检查浏览器剪贴板权限");
    }
  };

  const toggleBizTool = (key: string) => {
    setSelectedTools((prev) =>
      prev.includes(key) ? prev.filter((k) => k !== key) : [...prev, key],
    );
  };

  const processFiles = async (fileList: FileList | null) => {
    if (!fileList || fileList.length === 0) return;
    setPlusMenuOpen(false);
    setUploadingFile(true);
    setBanner(null);

    try {
      for (const file of Array.from(fileList).slice(0, 3)) {
        if (file.size > 8 * 1024 * 1024) {
          setBanner(`文件 ${file.name} 超过 8MB，请精简后再上传`);
          continue;
        }
        const ext = file.name.split(".").pop()?.toLowerCase() || "";
        if (
          ["txt", "md", "csv", "json", "log", "sql", "xml", "tsv", "py", "ts"].includes(
            ext,
          )
        ) {
          const text = (await file.text()).slice(0, 12000);
          setAttachments((prev) => [
            ...prev.filter((a) => a.name !== file.name),
            { name: file.name, content: text },
          ]);
        } else {
          const base64 = await new Promise<string>((resolve, reject) => {
            const reader = new FileReader();
            reader.onload = () => {
              const res = String(reader.result || "");
              const comma = res.indexOf(",");
              resolve(comma >= 0 ? res.slice(comma + 1) : res);
            };
            reader.onerror = () => reject(new Error("读取文件失败"));
            reader.readAsDataURL(file);
          });
          const parsed = await parseAiAttachmentApi({
            filename: file.name,
            content_base64: base64,
          });
          setAttachments((prev) => [
            ...prev.filter((a) => a.name !== parsed.filename),
            { name: parsed.filename, content: parsed.text },
          ]);
        }
      }
    } catch (err) {
      setBanner(err instanceof Error ? err.message : String(err));
    } finally {
      setUploadingFile(false);
      if (fileInputRef.current) fileInputRef.current.value = "";
    }
  };

  const handleFileChange = (e: ChangeEvent<HTMLInputElement>) => {
    void processFiles(e.target.files);
  };

  const handleDrop = (e: DragEvent<HTMLDivElement>) => {
    e.preventDefault();
    setIsDragging(false);
    void processFiles(e.dataTransfer.files);
  };

  const handlePromptCardClick = (card: PromptCardItem) => {
    setScene(card.scene);
    if (card.tools && card.tools.length > 0) {
      setSelectedTools([...card.tools]);
    } else {
      setSelectedTools([]);
    }
    void handleSend(card.prompt, card.scene, card.tools ? [...card.tools] : undefined);
  };

  const handleSend = async (
    customText?: string,
    sceneOverride?: AiScene,
    toolsOverride?: string[],
  ) => {
    const q = (customText ?? input).trim();
    if (!q || sending) return;
    const useScene = sceneOverride ?? scene;
    const useTools = toolsOverride ?? selectedTools;
    const currentAttachments = [...attachments];

    setInput("");
    setAttachments([]);
    setPlusMenuOpen(false);
    setModelMenuOpen(false);
    setSending(true);
    setBanner(null);

    setMessages((prev) => [
      ...prev,
      {
        id: `u_${Date.now()}`,
        role: "user",
        text: q,
        attachedNames: currentAttachments.map((a) => a.name),
      },
    ]);

    try {
      const res = await sendAiChatApi({
        question: q,
        scene: useScene,
        provider_key: provider,
        model_override:
          provider === "ollama" && modelOverride.trim()
            ? modelOverride.trim()
            : undefined,
        allow_external_summary: allowExternalSummary,
        selected_tools:
          useScene === "codex_analysis" || useScene === "biz_data"
            ? useTools.length > 0
              ? useTools
              : undefined
            : undefined,
        session_id: activeSessionId,
        attachments: currentAttachments.length > 0 ? currentAttachments : undefined,
      });
      if (res.session_id) {
        setActiveSessionId(res.session_id);
      }
      setMessages((prev) => [
        ...prev,
        { id: `a_${Date.now()}`, role: "assistant", text: res.reply, meta: res },
      ]);
      void loadAudit();
      void loadSessions(sessionSearch);
    } catch (err) {
      const msgText = err instanceof Error ? err.message : String(err);
      setBanner(msgText);
      setMessages((prev) => [
        ...prev,
        {
          id: `e_${Date.now()}`,
          role: "assistant",
          text: `请求失败：${msgText}\n请检查后端终端日志或右上角「模型配置、验证与审计」中的通道连通性。`,
          isError: true,
        },
      ]);
    } finally {
      setSending(false);
    }
  };

  const handleSaveProvider = async (
    key: string,
    modeOverride?: "mock" | "live",
  ) => {
    const d = drafts[key];
    setSavingKey(key);
    setBanner(null);
    try {
      const payload: {
        mode?: "mock" | "live";
        base_url?: string;
        default_model?: string;
        api_key?: string;
      } = {};
      if (modeOverride) payload.mode = modeOverride;
      if (d) {
        payload.base_url = d.base_url.trim();
        payload.default_model = d.default_model.trim();
        if (d.api_key.trim()) {
          payload.api_key = d.api_key.trim();
        }
      }
      const ov = await updateAiProviderApi(key, payload);
      setOverview(ov);
      setDrafts((prev) => ({
        ...prev,
        [key]: {
          base_url: d?.base_url ?? "",
          default_model: d?.default_model ?? "",
          api_key: "",
        },
      }));
    } catch (err) {
      setBanner(err instanceof Error ? err.message : String(err));
    } finally {
      setSavingKey(null);
    }
  };

  const handleTestProvider = async (key: string) => {
    const d = drafts[key];
    setTestingKey(key);
    setBanner(null);
    try {
      const res = await testAiProviderApi(key, {
        base_url: d?.base_url?.trim() || undefined,
        default_model: d?.default_model?.trim() || undefined,
        api_key: d?.api_key?.trim() || undefined,
      });
      setTestResults((prev) => ({ ...prev, [key]: res }));
    } catch (err) {
      setTestResults((prev) => ({
        ...prev,
        [key]: {
          ok: false,
          provider_key: key,
          model: d?.default_model || "",
          latency_ms: 0,
          message: err instanceof Error ? err.message : String(err),
          reply_preview: "",
        },
      }));
    } finally {
      setTestingKey(null);
    }
  };

  const isRedBlocked =
    (scene === "biz_data" || scene === "codex_analysis") &&
    !allowExternalSummary &&
    (provider === "deepseek" || provider === "qwen");

  const toolLabelMap = useMemo(() => {
    const map: Record<string, string> = {};
    for (const t of overview?.biz_tools ?? []) {
      map[t.key] = t.label;
    }
    return map;
  }, [overview]);

  return (
    <div className="flex h-[calc(100vh-5.75rem)] min-h-[580px] w-full flex-col gap-2.5 overflow-hidden">
      {/* 顶部标题栏 */}
      <div className="flex shrink-0 flex-wrap items-center justify-between gap-2">
        <div className="flex items-center gap-2">
          <Sparkles className="size-5 text-blue-600" />
          <h1 className="text-base font-bold tracking-tight">铁人 AI 统一工作台</h1>
          <span className="hidden text-xs text-muted-foreground sm:inline">
            · 原生只读查表 · 文件速读 · 个人历史持久化
          </span>
        </div>
        <div className="flex items-center gap-2">
          <Button
            size="sm"
            variant={activeTab === "chat" ? "default" : "outline"}
            onClick={() => setActiveTab("chat")}
          >
            <MessageSquare className="size-3.5" />
            AI 分析与对话
          </Button>
          <Button
            size="sm"
            variant={activeTab === "config" ? "default" : "outline"}
            onClick={() => setActiveTab("config")}
          >
            <Settings2 className="size-3.5" />
            模型配置、验证与审计
          </Button>
        </div>
      </div>

      {banner && (
        <div className="flex shrink-0 items-center justify-between rounded-lg border border-red-200 bg-red-50 px-3 py-1.5 text-xs text-red-700">
          <span>{banner}</span>
          <button
            type="button"
            onClick={() => setBanner(null)}
            className="ml-2 rounded p-0.5 hover:bg-red-100"
          >
            <X className="size-3.5" />
          </button>
        </div>
      )}

      {activeTab === "chat" && (
        <div className="flex min-h-0 flex-1 gap-3 overflow-hidden">
          {/* 左侧：浅色原生风格个人历史对话栏 */}
          {sidebarOpen && (
            <aside className="flex w-64 shrink-0 flex-col overflow-hidden rounded-xl border bg-card text-foreground">
              <div className="flex items-center justify-between border-b bg-muted/20 px-3 py-2.5">
                <button
                  type="button"
                  onClick={handleNewChat}
                  className="flex flex-1 items-center gap-2 rounded-lg px-2 py-1.5 text-xs font-semibold text-foreground transition hover:bg-muted"
                >
                  <SquarePen className="size-4 text-blue-600" />
                  <span>发起新对话</span>
                </button>
                <button
                  type="button"
                  title="收起历史栏"
                  onClick={() => setSidebarOpen(false)}
                  className="rounded-lg p-1.5 text-muted-foreground transition hover:bg-muted hover:text-foreground"
                >
                  <PanelLeftClose className="size-4" />
                </button>
              </div>

              <div className="border-b px-2.5 py-2">
                <div className="relative">
                  <Search className="pointer-events-none absolute top-2 left-2.5 size-3.5 text-muted-foreground" />
                  <input
                    value={sessionSearch}
                    onChange={(e) => setSessionSearch(e.target.value)}
                    placeholder="搜索历史对话..."
                    className="h-7 w-full rounded-md border bg-background pr-2 pl-8 text-xs text-foreground placeholder:text-muted-foreground focus:border-blue-500 focus:outline-none"
                  />
                </div>
              </div>

              <div className="flex-1 overflow-y-auto px-2 py-2">
                <div className="mb-1.5 px-2 text-[11px] font-medium text-muted-foreground">
                  我的历史对话（{sessions.length}）
                </div>
                {sessions.length === 0 ? (
                  <div className="px-2 py-6 text-center text-[11px] text-muted-foreground">
                    暂无历史对话，发送首条问题自动保存
                  </div>
                ) : (
                  <div className="space-y-0.5">
                    {sessions.map((sess) => {
                      const active = activeSessionId === sess.id;
                      return (
                        <div
                          key={sess.id}
                          onClick={() => void handleSelectSession(sess)}
                          className={`group flex cursor-pointer items-center justify-between gap-1 rounded-lg px-2.5 py-2 text-xs transition ${
                            active
                              ? "bg-blue-50 font-medium text-blue-700 dark:bg-blue-950/50 dark:text-blue-200"
                              : "text-foreground hover:bg-muted/60"
                          }`}
                        >
                          {renamingId === sess.id ? (
                            <input
                              autoFocus
                              value={renameText}
                              onClick={(e) => e.stopPropagation()}
                              onChange={(e) => setRenameText(e.target.value)}
                              onBlur={() => void handleCommitRename(sess.id)}
                              onKeyDown={(e) => {
                                if (e.key === "Enter") {
                                  void handleCommitRename(sess.id);
                                } else if (e.key === "Escape") {
                                  setRenamingId(null);
                                }
                              }}
                              className="h-6 flex-1 rounded border border-blue-500 bg-background px-1.5 text-xs text-foreground focus:outline-none"
                            />
                          ) : (
                            <span className="truncate" title={sess.title}>
                              {sess.title}
                            </span>
                          )}

                          <div className="flex shrink-0 items-center gap-0.5">
                            {sess.is_pinned && (
                              <button
                                type="button"
                                title="取消置顶"
                                onClick={(e) => void handleTogglePin(e, sess)}
                                className="rounded p-1 text-blue-600 hover:bg-blue-100"
                              >
                                <Pin className="size-3" />
                              </button>
                            )}
                            <div className="hidden items-center gap-0.5 group-hover:flex">
                              {!sess.is_pinned && (
                                <button
                                  type="button"
                                  title="置顶对话"
                                  onClick={(e) => void handleTogglePin(e, sess)}
                                  className="rounded p-1 text-muted-foreground hover:bg-muted hover:text-foreground"
                                >
                                  <Pin className="size-3" />
                                </button>
                              )}
                              <button
                                type="button"
                                title="重命名"
                                onClick={(e) => {
                                  e.stopPropagation();
                                  setRenamingId(sess.id);
                                  setRenameText(sess.title);
                                }}
                                className="rounded p-1 text-muted-foreground hover:bg-muted hover:text-foreground"
                              >
                                <Pencil className="size-3" />
                              </button>
                              <button
                                type="button"
                                title="删除对话"
                                onClick={(e) => void handleDeleteSession(e, sess.id)}
                                className="rounded p-1 text-muted-foreground hover:bg-red-50 hover:text-red-600"
                              >
                                <Trash2 className="size-3" />
                              </button>
                            </div>
                          </div>
                        </div>
                      );
                    })}
                  </div>
                )}
              </div>
            </aside>
          )}

          {/* 右侧：主对话工作区 */}
          <div
            onDragOver={(e) => {
              e.preventDefault();
              setIsDragging(true);
            }}
            onDragLeave={() => setIsDragging(false)}
            onDrop={handleDrop}
            className={`relative flex min-w-0 flex-1 flex-col overflow-hidden rounded-xl border bg-card ${
              isDragging ? "ring-2 ring-blue-500" : ""
            }`}
          >
            {/* 顶部极简能力模式条 */}
            <div className="flex shrink-0 flex-wrap items-center justify-between gap-2 border-b bg-muted/20 px-3 py-2">
              <div className="flex flex-wrap items-center gap-1.5">
                {!sidebarOpen && (
                  <Button
                    size="sm"
                    variant="ghost"
                    className="h-7 px-2 text-xs"
                    onClick={() => setSidebarOpen(true)}
                  >
                    <PanelLeftOpen className="size-3.5" />
                    历史
                  </Button>
                )}
                {SCENES.map((s) => {
                  const active = scene === s.id;
                  return (
                    <button
                      key={s.id}
                      type="button"
                      onClick={() => setScene(s.id)}
                      className={`inline-flex items-center gap-1.5 rounded-full border px-3 py-1 text-xs transition ${
                        active
                          ? "border-blue-600 bg-blue-600 font-medium text-white shadow-xs"
                          : "border-border bg-card text-foreground hover:bg-muted"
                      }`}
                    >
                      {s.id === "codex_analysis" ? (
                        <BarChart3 className="size-3.5" />
                      ) : s.id === "kb_qa" ? (
                        <BookOpen className="size-3.5" />
                      ) : s.id === "biz_data" ? (
                        <Database className="size-3.5" />
                      ) : (
                        <MessageSquare className="size-3.5" />
                      )}
                      <span>{s.label}</span>
                    </button>
                  );
                })}
              </div>

              <div className="flex items-center gap-1.5 text-[11px]">
                {isRedBlocked ? (
                  <span className="inline-flex items-center gap-1 rounded-full bg-amber-50 px-2.5 py-0.5 font-medium text-amber-800">
                    <ShieldAlert className="size-3" />
                    红区隔离 · 自动转本地 Ollama
                  </span>
                ) : (
                  <span className="inline-flex items-center gap-1 rounded-full bg-emerald-50 px-2.5 py-0.5 font-medium text-emerald-700">
                    <ShieldCheck className="size-3" />
                    {allowExternalSummary ? "绿区/脱敏 KPI 摘要模式" : "内网红区本地闭环"}
                  </span>
                )}
              </div>
            </div>

            {/* 中间：独立滚动消息列表 / 个性化欢迎页 */}
            <div className="min-h-0 flex-1 space-y-4 overflow-y-auto px-4 py-4">
              {loadingSession ? (
                <div className="flex h-full items-center justify-center gap-2 text-xs text-muted-foreground">
                  <Loader2 className="size-4 animate-spin" />
                  正在加载历史对话...
                </div>
              ) : messages.length === 0 ? (
                <div className="mx-auto flex h-full max-w-4xl flex-col items-center justify-center gap-5 py-4">
                  <div className="space-y-1.5 text-center">
                    <div className="mx-auto flex size-11 items-center justify-center rounded-2xl bg-blue-50 text-blue-600">
                      <Sparkles className="size-6" />
                    </div>
                    <h2 className="text-lg font-bold tracking-tight">
                      你好，{user?.name || "同事"}，今天想一起分析什么？
                    </h2>
                    <p className="text-xs text-muted-foreground">
                      {user?.dept_name ? `已按「${user.dept_name}」视角为你推荐高频任务` : "可直接点选下方建议卡片，或在底部点 + 上传 Word / Excel / CSV 文件"}
                    </p>
                  </div>

                  {/* 角色视角筛选 + 换一批按钮 */}
                  <div className="flex w-full flex-wrap items-center justify-between gap-2">
                    <div className="flex flex-wrap items-center gap-1.5">
                      {PERSONA_TABS.map((tab) => (
                        <button
                          key={tab.id}
                          type="button"
                          onClick={() => {
                            setPersonaFilter(tab.id);
                            setPromptSeed(0);
                          }}
                          className={`rounded-full px-3 py-1 text-xs transition ${
                            personaFilter === tab.id
                              ? "bg-blue-50 font-semibold text-blue-700 ring-1 ring-blue-200"
                              : "text-muted-foreground hover:bg-muted hover:text-foreground"
                          }`}
                        >
                          {tab.label}
                        </button>
                      ))}
                    </div>
                    <Button
                      size="sm"
                      variant="ghost"
                      className="h-7 text-xs text-muted-foreground hover:text-foreground"
                      onClick={() => setPromptSeed((s) => s + 1)}
                    >
                      <RefreshCw className="size-3.5" />
                      换一批建议
                    </Button>
                  </div>

                  {/* 4 张结构化能力推荐卡片 */}
                  <div className="grid w-full grid-cols-1 gap-3 md:grid-cols-2">
                    {visiblePromptCards.map((card) => (
                      <button
                        key={card.title}
                        type="button"
                        onClick={() => handlePromptCardClick(card)}
                        className="group flex flex-col justify-between rounded-xl border bg-card p-3.5 text-left transition hover:border-blue-400 hover:bg-blue-50/40 hover:shadow-xs"
                      >
                        <div className="flex items-center justify-between gap-2">
                          <span className="text-xs font-semibold text-foreground group-hover:text-blue-700">
                            {card.title}
                          </span>
                          <Badge variant="secondary" className="shrink-0 text-[10px]">
                            {card.tag}
                          </Badge>
                        </div>
                        <p className="mt-1.5 line-clamp-2 text-[11px] leading-relaxed text-muted-foreground">
                          {card.prompt}
                        </p>
                      </button>
                    ))}
                  </div>
                </div>
              ) : (
                messages.map((msg) => (
                  <div
                    key={msg.id}
                    className={`flex ${
                      msg.role === "user" ? "justify-end" : "justify-start"
                    }`}
                  >
                    <div
                      className={`group relative rounded-2xl px-4 py-3 text-xs leading-relaxed ${
                        msg.role === "user"
                          ? "max-w-[82%] bg-blue-600 text-white"
                          : msg.isError
                            ? "w-full border border-red-200 bg-red-50 text-red-700"
                            : "w-full border bg-muted/20 text-foreground"
                      }`}
                    >
                      <div className="mb-1.5 flex items-center justify-between gap-2">
                        <span
                          className={`text-[10px] font-medium ${
                            msg.role === "user"
                              ? "text-blue-100"
                              : "text-muted-foreground"
                          }`}
                        >
                          {msg.role === "user" ? "我的提问" : "铁人 AI 分析结论"}
                        </span>
                        <button
                          type="button"
                          onClick={() => void handleCopyText(msg.id, msg.text)}
                          className={`inline-flex items-center gap-1 rounded px-1.5 py-0.5 text-[10px] transition ${
                            msg.role === "user"
                              ? "text-blue-100 hover:bg-blue-500"
                              : "text-muted-foreground hover:bg-muted hover:text-foreground"
                          }`}
                        >
                          {copiedId === msg.id ? (
                            <>
                              <Check className="size-3 text-emerald-500" />
                              已复制
                            </>
                          ) : (
                            <>
                              <Copy className="size-3" />
                              复制
                            </>
                          )}
                        </button>
                      </div>

                      {msg.attachedNames && msg.attachedNames.length > 0 && (
                        <div className="mb-2 flex flex-wrap gap-1.5">
                          {msg.attachedNames.map((name) => (
                            <span
                              key={name}
                              className="inline-flex items-center gap-1 rounded-md bg-blue-500/40 px-2 py-0.5 text-[11px] text-white"
                            >
                              <Paperclip className="size-3" />
                              {name}
                            </span>
                          ))}
                        </div>
                      )}

                      {msg.meta?.firewall_note && (
                        <div className="mb-2 rounded-md bg-amber-100 px-2.5 py-1.5 text-[11px] text-amber-900">
                          🛡️ {msg.meta.firewall_note}
                        </div>
                      )}

                      {msg.role === "user" || msg.isError ? (
                        <div className="whitespace-pre-wrap">{msg.text}</div>
                      ) : (
                        <SimpleMarkdown content={msg.text} />
                      )}

                      {msg.meta?.tables && msg.meta.tables.length > 0 && (
                        <div className="mt-3 space-y-3">
                          {msg.meta.tables.map((tbl) => (
                            <div
                              key={tbl.key}
                              className="overflow-hidden rounded-xl border bg-card"
                            >
                              <div className="flex flex-wrap items-center justify-between gap-2 border-b bg-muted/40 px-3 py-2">
                                <span className="font-semibold text-foreground">
                                  📊 {tbl.title}
                                </span>
                                <Link
                                  to={tbl.route_path}
                                  className="inline-flex items-center gap-1 text-[11px] text-blue-600 hover:underline"
                                >
                                  打开原看板
                                  <ExternalLink className="size-3" />
                                </Link>
                              </div>

                              <div className="flex flex-wrap gap-2 border-b bg-slate-50/70 px-3 py-2 dark:bg-muted/20">
                                {tbl.summary_kpis.map((k) => (
                                  <div
                                    key={k.label}
                                    className="rounded-md border bg-card px-2 py-1 text-[11px]"
                                  >
                                    <span className="text-muted-foreground">
                                      {k.label}：
                                    </span>
                                    <span className="font-mono font-semibold text-foreground">
                                      {k.value}
                                    </span>
                                  </div>
                                ))}
                              </div>

                              <div className="overflow-x-auto">
                                <table className="w-full text-left text-[11px]">
                                  <thead className="border-b bg-muted/20 text-muted-foreground">
                                    <tr>
                                      {tbl.columns.map((col) => (
                                        <th
                                          key={col}
                                          className="whitespace-nowrap px-2.5 py-1.5 font-medium"
                                        >
                                          {col}
                                        </th>
                                      ))}
                                    </tr>
                                  </thead>
                                  <tbody className="divide-y">
                                    {tbl.rows.length > 0 ? (
                                      tbl.rows.map((row, idx) => (
                                        <tr
                                          key={`${tbl.key}_${idx}`}
                                          className="hover:bg-muted/20"
                                        >
                                          {row.map((cell, cIdx) => (
                                            <td
                                              key={`${tbl.key}_${idx}_${cIdx}`}
                                              className="whitespace-nowrap px-2.5 py-1.5 font-mono text-[11px]"
                                            >
                                              {cell}
                                            </td>
                                          ))}
                                        </tr>
                                      ))
                                    ) : (
                                      <tr>
                                        <td
                                          colSpan={tbl.columns.length}
                                          className="px-3 py-3 text-center text-muted-foreground"
                                        >
                                          当前库该台账暂无明细记录
                                        </td>
                                      </tr>
                                    )}
                                  </tbody>
                                </table>
                              </div>
                            </div>
                          ))}
                        </div>
                      )}

                      {msg.meta && (
                        <div className="mt-2.5 space-y-1.5 border-t border-border/60 pt-2 text-[10px] text-muted-foreground">
                          <div className="flex flex-wrap items-center gap-1.5">
                            <Badge variant="outline" className="text-[10px]">
                              {msg.meta.provider_key} / {msg.meta.model_name}
                            </Badge>
                            <Badge variant="secondary" className="text-[10px]">
                              {msg.meta.execution_mode.toUpperCase()}
                            </Badge>
                            {msg.meta.timing_ms ? (
                              <span className="font-mono">
                                查表 {msg.meta.timing_ms.db_ms}ms · 模型{" "}
                                {(msg.meta.timing_ms.llm_ms / 1000).toFixed(2)}s · 总计{" "}
                                {(msg.meta.timing_ms.total_ms / 1000).toFixed(2)}s
                              </span>
                            ) : (
                              <span>耗时 {msg.meta.latency_ms}ms</span>
                            )}
                            {msg.meta.tools_used.length > 0 && (
                              <span>
                                已查表：{msg.meta.tools_used.join(", ")}
                              </span>
                            )}
                          </div>
                          {msg.meta.trace && msg.meta.trace.length > 0 && (
                            <details
                              open={msg.meta.trace.some((s) => s.status !== "ok")}
                              className="rounded-lg border bg-card/80 px-2.5 py-1.5"
                            >
                              <summary className="cursor-pointer select-none font-medium text-foreground">
                                执行诊断明细（{msg.meta.trace.length} 步
                                {msg.meta.trace.some((s) => s.status === "error")
                                  ? " · 存在异常"
                                  : ""}
                                ）
                              </summary>
                              <div className="mt-1.5 space-y-1">
                                {msg.meta.trace.map((step, sIdx) => (
                                  <div
                                    key={`${step.stage}_${sIdx}`}
                                    className="flex flex-wrap items-center justify-between gap-2 text-[11px]"
                                  >
                                    <span
                                      className={
                                        step.status === "error"
                                          ? "font-medium text-red-600"
                                          : step.status === "warn"
                                            ? "font-medium text-amber-700"
                                            : "text-foreground"
                                      }
                                    >
                                      {step.status === "error"
                                        ? "❌"
                                        : step.status === "warn"
                                          ? "⚠️"
                                          : "✅"}{" "}
                                      {step.label}：{step.detail}
                                    </span>
                                    <span className="font-mono text-[10px] text-muted-foreground">
                                      {step.duration_ms}ms
                                    </span>
                                  </div>
                                ))}
                              </div>
                            </details>
                          )}
                        </div>
                      )}
                    </div>
                  </div>
                ))
              )}

              {sending && (
                <div className="flex justify-start">
                  <div className="max-w-[92%] rounded-2xl border bg-blue-50/70 px-3.5 py-2.5 text-xs text-slate-700 dark:bg-blue-950/30 dark:text-slate-200">
                    <div className="flex items-center gap-2 font-medium">
                      <Loader2 className="size-3.5 animate-spin text-blue-600" />
                      <span>
                        正在分析中…（已耗时 {(elapsedMs / 1000).toFixed(1)}s）
                      </span>
                    </div>
                    <div className="mt-1 text-[11px] text-muted-foreground">
                      {elapsedMs < 1500
                        ? "阶段 1/2：正在通过只读通道查询 PostgreSQL 业务台账与附件上下文…"
                        : "阶段 2/2：上下文已就绪，正在等待大模型生成分析结论，通常需要 3~15 秒…"}
                    </div>
                  </div>
                </div>
              )}
              <div ref={messagesEndRef} />
            </div>

            {/* 底部：类 Gemini 一体化自动伸缩智能输入盒 */}
            <div className="shrink-0 border-t bg-card px-4 py-3">
              <input
                ref={fileInputRef}
                type="file"
                multiple
                accept=".txt,.md,.csv,.json,.log,.sql,.xml,.tsv,.docx,.xlsx"
                className="hidden"
                onChange={handleFileChange}
              />

              <div className="relative rounded-2xl border bg-background px-3.5 pt-2.5 pb-2 shadow-xs focus-within:border-blue-500 focus-within:ring-1 focus-within:ring-blue-500/30">
                {/* 附件与已挂载业务表芯片 */}
                {(attachments.length > 0 || selectedTools.length > 0) && (
                  <div className="mb-2 flex flex-wrap items-center gap-1.5">
                    {attachments.map((att) => (
                      <span
                        key={att.name}
                        className="inline-flex items-center gap-1.5 rounded-lg border border-blue-200 bg-blue-50 px-2 py-1 text-[11px] text-blue-800"
                      >
                        {att.name.endsWith(".xlsx") || att.name.endsWith(".csv") ? (
                          <FileSpreadsheet className="size-3.5 shrink-0" />
                        ) : (
                          <FileText className="size-3.5 shrink-0" />
                        )}
                        <span className="max-w-[180px] truncate font-medium">
                          {att.name}
                        </span>
                        <span className="text-[10px] opacity-70">
                          ({att.content.length}字)
                        </span>
                        <button
                          type="button"
                          onClick={() =>
                            setAttachments((prev) =>
                              prev.filter((a) => a.name !== att.name),
                            )
                          }
                          className="rounded p-0.5 hover:bg-blue-100"
                        >
                          <X className="size-3" />
                        </button>
                      </span>
                    ))}
                    {selectedTools.map((key) => (
                      <span
                        key={key}
                        className="inline-flex items-center gap-1 rounded-lg border border-indigo-200 bg-indigo-50 px-2 py-1 text-[11px] text-indigo-800"
                      >
                        <Database className="size-3 shrink-0" />
                        <span>@{toolLabelMap[key] || key}</span>
                        <button
                          type="button"
                          onClick={() => toggleBizTool(key)}
                          className="rounded p-0.5 hover:bg-indigo-100"
                        >
                          <X className="size-3" />
                        </button>
                      </span>
                    ))}
                  </div>
                )}

                {/* 自动伸缩多行输入框 */}
                <textarea
                  ref={textareaRef}
                  rows={1}
                  value={input}
                  onChange={(e) => setInput(e.target.value)}
                  onKeyDown={(e) => {
                    if (e.key === "Enter" && !e.shiftKey) {
                      e.preventDefault();
                      void handleSend();
                    }
                  }}
                  placeholder="输入你的问题（Shift+Enter 换行，支持拖拽或点左下角 + 上传 Excel / Word / CSV 文件）..."
                  className="max-h-[180px] w-full resize-none bg-transparent text-xs leading-relaxed text-foreground placeholder:text-muted-foreground focus:outline-none"
                />

                {/* 底部工具栏：左侧 + 扩展菜单 | 右侧 当前模型选择器 + 发送按钮 */}
                <div className="mt-2 flex items-center justify-between gap-2">
                  <div className="relative flex items-center gap-1.5">
                    <button
                      type="button"
                      title="上传文件或挂载平台业务表"
                      onClick={() => {
                        setPlusMenuOpen((v) => !v);
                        setModelMenuOpen(false);
                      }}
                      className="inline-flex size-8 items-center justify-center rounded-full border bg-muted/30 text-foreground transition hover:bg-muted"
                    >
                      {uploadingFile ? (
                        <Loader2 className="size-4 animate-spin text-blue-600" />
                      ) : (
                        <Plus className="size-4" />
                      )}
                    </button>
                    <span className="hidden text-[11px] text-muted-foreground sm:inline">
                      上传文档 / 挂载业务表
                    </span>

                    {/* + 号向上弹出菜单 */}
                    {plusMenuOpen && (
                      <div className="absolute bottom-10 left-0 z-30 w-72 rounded-xl border bg-card p-2.5 shadow-lg">
                        <button
                          type="button"
                          onClick={() => fileInputRef.current?.click()}
                          className="flex w-full items-center gap-2 rounded-lg px-2.5 py-2 text-left text-xs font-medium text-foreground transition hover:bg-muted"
                        >
                          <Paperclip className="size-4 text-blue-600" />
                          <div>
                            <div>上传本地文件（Word / Excel / CSV / TXT）</div>
                            <div className="text-[10px] font-normal text-muted-foreground">
                              自动提取文本与表格内容随问题一起分析
                            </div>
                          </div>
                        </button>

                        <div className="my-2 border-t pt-2">
                          <div className="mb-1.5 px-1 text-[11px] font-semibold text-muted-foreground">
                            挂载平台真实业务表（不选则自动识别）
                          </div>
                          <div className="flex flex-wrap gap-1.5 px-1">
                            {(overview?.biz_tools ?? []).map((t) => {
                              const checked = selectedTools.includes(t.key);
                              return (
                                <button
                                  key={t.key}
                                  type="button"
                                  onClick={() => toggleBizTool(t.key)}
                                  className={`rounded-md border px-2 py-1 text-[11px] transition ${
                                    checked
                                      ? "border-indigo-500 bg-indigo-50 font-medium text-indigo-700"
                                      : "hover:bg-muted"
                                  }`}
                                >
                                  {checked ? "✓ " : "+ "}
                                  {t.label}
                                </button>
                              );
                            })}
                          </div>
                        </div>
                      </div>
                    )}
                  </div>

                  <div className="relative flex items-center gap-2">
                    {/* 当前已选模型快速切换按钮（类似 Gemini 右下角） */}
                    <button
                      type="button"
                      onClick={() => {
                        setModelMenuOpen((v) => !v);
                        setPlusMenuOpen(false);
                      }}
                      className="inline-flex items-center gap-1.5 rounded-full border bg-muted/30 px-3 py-1.5 text-xs font-medium text-foreground transition hover:bg-muted"
                    >
                      <span
                        className={`size-2 rounded-full ${
                          activeProviderObj?.mode === "live"
                            ? "bg-emerald-500"
                            : "bg-amber-400"
                        }`}
                      />
                      <span className="max-w-[180px] truncate">
                        {currentModelDisplay}
                      </span>
                      <ChevronDown className="size-3.5 text-muted-foreground" />
                    </button>

                    {/* 模型与密级向上弹出面板 */}
                    {modelMenuOpen && (
                      <div className="absolute right-10 bottom-10 z-30 w-80 space-y-2.5 rounded-xl border bg-card p-3 shadow-lg">
                        <div className="text-xs font-semibold">
                          选择模型通道与数据防火墙
                        </div>
                        <div className="space-y-1">
                          {(["deepseek", "qwen", "ollama"] as const).map((k) => {
                            const p = overview?.providers.find(
                              (item) => item.provider_key === k,
                            );
                            const selected = provider === k;
                            return (
                              <button
                                key={k}
                                type="button"
                                onClick={() => setProvider(k)}
                                className={`flex w-full items-center justify-between rounded-lg border px-2.5 py-2 text-left text-xs transition ${
                                  selected
                                    ? "border-blue-500 bg-blue-50/70 font-medium text-blue-800"
                                    : "hover:bg-muted/50"
                                }`}
                              >
                                <div>
                                  <div>{p?.display_name || k}</div>
                                  <div className="font-mono text-[10px] text-muted-foreground">
                                    {p?.default_model || k}
                                  </div>
                                </div>
                                <Badge
                                  variant={
                                    p?.mode === "live" ? "default" : "secondary"
                                  }
                                  className="text-[10px]"
                                >
                                  {p?.mode === "live" ? "LIVE" : "MOCK"}
                                </Badge>
                              </button>
                            );
                          })}
                        </div>

                        {provider === "ollama" &&
                          (overview?.ollama_models.length ?? 0) > 0 && (
                            <select
                              className="h-8 w-full rounded-md border bg-background px-2 text-xs"
                              value={modelOverride}
                              onChange={(e) => setModelOverride(e.target.value)}
                            >
                              {overview?.ollama_models.map((m) => (
                                <option key={m} value={m}>
                                  本机 Ollama 模型：{m}
                                </option>
                              ))}
                            </select>
                          )}

                        <label className="flex cursor-pointer items-start gap-2 rounded-lg bg-muted/40 p-2 text-[11px] text-muted-foreground">
                          <input
                            type="checkbox"
                            className="mt-0.5"
                            checked={allowExternalSummary}
                            onChange={(e) =>
                              setAllowExternalSummary(e.target.checked)
                            }
                          />
                          <span>
                            允许将脱敏汇总 KPI 发往 DeepSeek / 千问（客户与订单明细绝不外发，仍在本机直接渲染）
                          </span>
                        </label>
                      </div>
                    )}

                    {/* 发送按钮 */}
                    <button
                      type="button"
                      disabled={sending || !input.trim()}
                      onClick={() => void handleSend()}
                      title="发送（Enter）"
                      className="inline-flex size-8 items-center justify-center rounded-full bg-blue-600 text-white transition hover:bg-blue-700 disabled:cursor-not-allowed disabled:opacity-40"
                    >
                      {sending ? (
                        <Loader2 className="size-4 animate-spin" />
                      ) : (
                        <ArrowUp className="size-4" />
                      )}
                    </button>
                  </div>
                </div>
              </div>
            </div>
          </div>
        </div>
      )}

      {activeTab === "config" && (
        <div className="min-h-0 flex-1 space-y-4 overflow-y-auto pr-1">
          <div className="rounded-xl border bg-card p-4">
            <div className="mb-3 flex flex-wrap items-center justify-between gap-2">
              <div>
                <h2 className="text-sm font-semibold">
                  多模型 API 与知识库前台配置（支持一键连通性测试）
                </h2>
                <p className="text-xs text-muted-foreground">
                  填完 API Key 后点击「一键测试」验证通过，再点「保存并切为 Live」即可立即生效。
                </p>
              </div>
              <Button
                size="sm"
                variant="outline"
                onClick={() => void loadOverview(true)}
              >
                <RefreshCw className="size-3.5" />
                刷新配置与探测
              </Button>
            </div>

            <div className="grid grid-cols-1 gap-4 lg:grid-cols-2">
              {(overview?.providers ?? []).map((p) => {
                const hint = PROVIDER_HINTS[p.provider_key];
                const d = drafts[p.provider_key] ?? {
                  base_url: p.base_url,
                  default_model: p.default_model,
                  api_key: "",
                };
                const tr = testResults[p.provider_key];
                return (
                  <div
                    key={p.provider_key}
                    className="space-y-3 rounded-xl border bg-muted/10 p-3.5"
                  >
                    <div className="flex flex-wrap items-center justify-between gap-2">
                      <div>
                        <div className="text-sm font-semibold">
                          {p.display_name}
                        </div>
                        <div className="text-[11px] text-muted-foreground">
                          {hint?.docHint}
                        </div>
                      </div>
                      <div className="flex items-center gap-1.5">
                        <Badge
                          variant={p.mode === "live" ? "default" : "secondary"}
                        >
                          {p.mode.toUpperCase()}
                        </Badge>
                        {hint?.supportsKey && (
                          <Badge
                            variant="outline"
                            className={
                              p.api_key_configured
                                ? "border-emerald-300 text-emerald-700"
                                : "border-amber-300 text-amber-700"
                            }
                          >
                            {p.api_key_configured
                              ? `已就绪 (${p.api_key_masked || "已配置"})`
                              : "未配置 Key"}
                          </Badge>
                        )}
                      </div>
                    </div>

                    <div className="space-y-2 text-xs">
                      <div>
                        <div className="mb-1 text-[11px] text-muted-foreground">
                          API Base URL
                        </div>
                        <Input
                          value={d.base_url}
                          onChange={(e) =>
                            setDrafts((prev) => ({
                              ...prev,
                              [p.provider_key]: {
                                ...d,
                                base_url: e.target.value,
                              },
                            }))
                          }
                          placeholder={hint?.urlPlaceholder}
                          className="h-8 font-mono text-xs"
                        />
                      </div>

                      <div>
                        <div className="mb-1 text-[11px] text-muted-foreground">
                          默认模型名（推荐：{hint?.modelPlaceholder}）
                        </div>
                        <Input
                          value={d.default_model}
                          onChange={(e) =>
                            setDrafts((prev) => ({
                              ...prev,
                              [p.provider_key]: {
                                ...d,
                                default_model: e.target.value,
                              },
                            }))
                          }
                          placeholder={hint?.modelPlaceholder}
                          className="h-8 font-mono text-xs"
                        />
                      </div>

                      {hint?.supportsKey && (
                        <div>
                          <div className="mb-1 text-[11px] text-muted-foreground">
                            API Key（留空保持已存密钥不变；保存后落库脱敏显示）
                          </div>
                          <Input
                            type="password"
                            autoComplete="new-password"
                            value={d.api_key}
                            onChange={(e) =>
                              setDrafts((prev) => ({
                                ...prev,
                                [p.provider_key]: {
                                  ...d,
                                  api_key: e.target.value,
                                },
                              }))
                            }
                            placeholder={
                              p.api_key_configured
                                ? `当前已配置：${p.api_key_masked || "***"}（如需更换请重新输入）`
                                : "粘贴 API Key（如 sk-...）"
                            }
                            className="h-8 font-mono text-xs"
                          />
                        </div>
                      )}
                    </div>

                    {tr && (
                      <div
                        className={`flex items-start gap-2 rounded-lg border px-2.5 py-2 text-xs ${
                          tr.ok
                            ? "border-emerald-200 bg-emerald-50 text-emerald-800"
                            : "border-red-200 bg-red-50 text-red-700"
                        }`}
                      >
                        {tr.ok ? (
                          <CheckCircle2 className="mt-0.5 size-4 shrink-0" />
                        ) : (
                          <XCircle className="mt-0.5 size-4 shrink-0" />
                        )}
                        <div className="min-w-0 flex-1 space-y-0.5">
                          <div className="font-medium">{tr.message}</div>
                          {tr.reply_preview && (
                            <div className="truncate text-[11px] opacity-80">
                              返回预览：{tr.reply_preview}
                            </div>
                          )}
                        </div>
                      </div>
                    )}

                    <div className="flex flex-wrap items-center justify-end gap-2 pt-1">
                      <Button
                        size="sm"
                        variant="outline"
                        disabled={testingKey === p.provider_key}
                        onClick={() => void handleTestProvider(p.provider_key)}
                      >
                        {testingKey === p.provider_key ? (
                          <Loader2 className="size-3.5 animate-spin" />
                        ) : (
                          <PlugZap className="size-3.5" />
                        )}
                        一键测试
                      </Button>
                      <Button
                        size="sm"
                        variant="outline"
                        disabled={savingKey === p.provider_key}
                        onClick={() => void handleSaveProvider(p.provider_key)}
                      >
                        {savingKey === p.provider_key ? (
                          <Loader2 className="size-3.5 animate-spin" />
                        ) : (
                          <Save className="size-3.5" />
                        )}
                        仅保存配置
                      </Button>
                      <Button
                        size="sm"
                        variant={p.mode === "live" ? "secondary" : "default"}
                        disabled={savingKey === p.provider_key}
                        onClick={() =>
                          void handleSaveProvider(
                            p.provider_key,
                            p.mode === "live" ? "mock" : "live",
                          )
                        }
                      >
                        {p.mode === "live" ? "切回 Mock" : "保存并切为 Live"}
                      </Button>
                    </div>
                  </div>
                );
              })}
            </div>
          </div>

          <div className="rounded-xl border bg-card p-4">
            <div className="mb-3 flex items-center justify-between">
              <h2 className="text-sm font-semibold">最近 AI 调用审计日志</h2>
              <Button size="sm" variant="outline" onClick={() => void loadAudit()}>
                刷新日志
              </Button>
            </div>
            <div className="overflow-x-auto">
              <table className="w-full text-left text-xs">
                <thead className="border-b text-muted-foreground">
                  <tr>
                    <th className="py-2 pr-3">调用人</th>
                    <th className="py-2 pr-3">场景</th>
                    <th className="py-2 pr-3">密级</th>
                    <th className="py-2 pr-3">模型通道</th>
                    <th className="py-2 pr-3">问题摘要</th>
                    <th className="py-2">耗时</th>
                  </tr>
                </thead>
                <tbody className="divide-y">
                  {auditLogs.map((log) => (
                    <tr key={log.id}>
                      <td className="py-2 pr-3 font-medium">{log.user_name}</td>
                      <td className="py-2 pr-3">{log.scene}</td>
                      <td className="py-2 pr-3">
                        <Badge variant="outline" className="text-[10px]">
                          {log.data_zone}
                        </Badge>
                      </td>
                      <td className="py-2 pr-3 font-mono text-[11px]">
                        {log.provider_key}/{log.model_name} ({log.execution_mode})
                      </td>
                      <td className="max-w-xs truncate py-2 pr-3 text-muted-foreground">
                        {log.prompt_preview}
                      </td>
                      <td className="py-2 font-mono">{log.latency_ms}ms</td>
                    </tr>
                  ))}
                  {auditLogs.length === 0 && (
                    <tr>
                      <td
                        colSpan={6}
                        className="py-6 text-center text-muted-foreground"
                      >
                        暂无审计记录
                      </td>
                    </tr>
                  )}
                </tbody>
              </table>
            </div>
          </div>
        </div>
      )}
    </div>
  );
}

export default AiHubPage;
'''


FILE_PARSE_HELPER = r'''

def parse_uploaded_file_base64(
    *,
    filename: str,
    content_base64: str,
) -> dict[str, Any]:
    """零第三方依赖解析上传文件（.docx / .xlsx / 纯文本），用于 AI 对话附件上下文。"""
    import base64
    import io
    from xml.etree import ElementTree
    import zipfile

    try:
        raw = base64.b64decode(content_base64)
    except Exception as exc:  # noqa: BLE001
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=f"文件编码解析失败：{exc}",
        ) from exc

    ext = filename.rsplit(".", 1)[-1].lower() if "." in filename else ""
    extracted = ""

    if ext == "docx":
        try:
            with zipfile.ZipFile(io.BytesIO(raw)) as zf:
                xml_bytes = zf.read("word/document.xml")
            root = ElementTree.fromstring(xml_bytes)  # noqa: S314
            ns = {"w": "http://schemas.openxmlformats.org/wordprocessingml/2006/main"}
            paras: list[str] = []
            for p in root.findall(".//w:p", ns):
                texts = [t.text for t in p.findall(".//w:t", ns) if t.text]
                if texts:
                    paras.append("".join(texts))
            extracted = "\n".join(paras)
        except Exception as exc:  # noqa: BLE001
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail=f"Word (.docx) 解析失败：{exc}",
            ) from exc
    elif ext == "xlsx":
        try:
            with zipfile.ZipFile(io.BytesIO(raw)) as zf:
                shared: list[str] = []
                if "xl/sharedStrings.xml" in zf.namelist():
                    sroot = ElementTree.fromstring(zf.read("xl/sharedStrings.xml"))  # noqa: S314
                    for si in sroot:
                        shared.append("".join(si.itertext()))
                sheet_names = sorted(
                    n for n in zf.namelist() if n.startswith("xl/worksheets/sheet")
                )
                out_lines: list[str] = []
                for sname in sheet_names[:3]:
                    out_lines.append(f"=== 工作表 {sname.rsplit('/', 1)[-1]} ===")
                    ws = ElementTree.fromstring(zf.read(sname))  # noqa: S314
                    row_cnt = 0
                    for row in ws.iter():
                        if not row.tag.endswith("}row"):
                            continue
                        vals: list[str] = []
                        for cell in row:
                            if not cell.tag.endswith("}c"):
                                continue
                            ctype = cell.attrib.get("t", "")
                            v_text = ""
                            for child in cell:
                                if child.tag.endswith("}v") and child.text:
                                    v_text = child.text
                                elif child.tag.endswith("}is"):
                                    v_text = "".join(child.itertext())
                            if ctype == "s" and v_text.isdigit():
                                idx = int(v_text)
                                v_text = shared[idx] if idx < len(shared) else v_text
                            vals.append(v_text.strip())
                        if any(vals):
                            out_lines.append(" | ".join(vals))
                            row_cnt += 1
                            if row_cnt >= 120:
                                out_lines.append("...（已截断前 120 行）")
                                break
                extracted = "\n".join(out_lines)
        except Exception as exc:  # noqa: BLE001
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail=f"Excel (.xlsx) 解析失败：{exc}",
            ) from exc
    else:
        try:
            extracted = raw.decode("utf-8", errors="replace")
        except Exception as exc:  # noqa: BLE001
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail=f"不支持的文件格式 .{ext}，请上传 .docx / .xlsx / .csv / .txt / .md",
            ) from exc

    cleaned = extracted.strip()[:12000]
    if not cleaned:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=f"文件 {filename} 未提取到有效文本内容",
        )
    return {
        "filename": filename,
        "char_count": len(cleaned),
        "preview": cleaned[:200],
        "text": cleaned,
    }
'''


def patch_file(rel_path: str, old: str, new: str, label: str) -> None:
    p = ROOT / rel_path
    text = p.read_text(encoding="utf-8")
    if new in text:
        print(f"  [SKIP] {rel_path} ({label} 已应用)")
        return
    if old not in text:
        msg = f"未在 {rel_path} 找到目标片段：{label}"
        raise RuntimeError(msg)
    p.write_text(text.replace(old, new, 1), encoding="utf-8")
    print(f"  [PATCH] {rel_path} ({label})")


def write_file(rel_path: str, content: str) -> None:
    p = ROOT / rel_path
    p.parent.mkdir(parents=True, exist_ok=True)
    p.write_text(content, encoding="utf-8")
    print(f"  [WRITE] {rel_path}")


def main() -> None:
    print("升级 /ai-hub：按角色推荐与换一批 + 一体化智能输入盒（文件上传/挂载表/内嵌模型切换）...")

    # 1. 给 run_ai_chat 增加 attachments 参数与注入逻辑
    patch_file(
        "api/app/services/ai_hub_service.py",
        """    user: dict[str, Any],
    session_id: str | None = None,
) -> dict[str, Any]:""",
        """    user: dict[str, Any],
    session_id: str | None = None,
    attachments: list[dict[str, str]] | None = None,
) -> dict[str, Any]:""",
        "run_ai_chat 增加 attachments 参数",
    )

    patch_file(
        "api/app/services/ai_hub_service.py",
        """    system_prompt = (
        "你是上海铁人消防成套设备有限公司的「铁人 AI 原生数据分析 Agent」。"
        "请基于下方真实数据库查询结果或知识片段，直接输出简洁、务实的管理结论、异常点与下一步行动建议，"
        "严禁编造数字。明细表格已在前端页面直接渲染，无需重复抄写整张表。"
    )
    user_prompt = question
    if context_blocks:
        user_prompt = "\\n\\n".join(context_blocks) + f"\\n\\n用户问题：{question}"
""",
        """    if attachments:
        for att in attachments[:3]:
            aname = str(att.get("name") or "附件")
            acontent = str(att.get("content") or "")[:12000]
            if acontent:
                context_blocks.append(f"【用户上传附件：{aname}】\\n{acontent}")
                trace.append(
                    {
                        "stage": "data_source",
                        "label": f"上传附件 · {aname}",
                        "status": "ok",
                        "duration_ms": 0,
                        "detail": f"已注入 {len(acontent)} 字符上下文",
                    }
                )

    system_prompt = (
        "你是上海铁人消防成套设备有限公司的「铁人 AI 原生数据分析 Agent」。"
        "请基于下方真实数据库查询结果、用户上传文件或知识片段，直接输出简洁、务实的管理结论、异常点与下一步行动建议，"
        "严禁编造数字。明细表格已在前端页面直接渲染，无需重复抄写整张表。"
    )
    user_prompt = question
    if context_blocks:
        user_prompt = "\\n\\n".join(context_blocks) + f"\\n\\n用户问题：{question}"
""",
        "run_ai_chat 注入上传附件文本与诊断 trace",
    )

    svc_path = ROOT / "api/app/services/ai_hub_service.py"
    svc_text = svc_path.read_text(encoding="utf-8")
    if "def parse_uploaded_file_base64(" not in svc_text:
        svc_path.write_text(svc_text.rstrip() + "\n" + FILE_PARSE_HELPER, encoding="utf-8")
        print("  [PATCH] api/app/services/ai_hub_service.py (追加零依赖 Word/Excel 附件解析器)")
    else:
        print("  [SKIP] api/app/services/ai_hub_service.py (附件解析器已应用)")

    write_file("api/app/routers/ai_hub.py", AI_HUB_ROUTER_CONTENT)
    write_file("web/src/api/aiHub.ts", AI_HUB_TS_CONTENT)
    write_file("web/src/pages/ai-hub/index.tsx", AI_HUB_PAGE_CONTENT)

    print("\n✅ 升级完成！请执行：")
    print("  cd api && uv run ruff check . && cd ../web && pnpm build")


if __name__ == "__main__":
    main()