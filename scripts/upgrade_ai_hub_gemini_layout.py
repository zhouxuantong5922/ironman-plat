"""Upgrade /ai-hub with Gemini-style per-user DB chat history sidebar, collapsible top config,
viewport-locked independent scroll, 1-click copy, and clean Markdown rendering.
"""

from __future__ import annotations

from pathlib import Path

ROOT = Path.cwd()

MIGRATION_PATH = "api/alembic/versions/20261219_2300_c9d0e1f2a3b4_ai_hub_chat_sessions.py"

MIGRATION_CONTENT = '''"""Add sys_ai_chat_sessions and sys_ai_chat_messages for per-user AI history."""

from __future__ import annotations

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "c9d0e1f2a3b4"
down_revision: str | Sequence[str] | None = "b8c9d0e1f2a3"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.create_table(
        "sys_ai_chat_sessions",
        sa.Column("id", sa.String(length=64), primary_key=True),
        sa.Column("user_id", sa.String(length=128), nullable=False),
        sa.Column("user_name", sa.String(length=128), nullable=False, server_default=""),
        sa.Column("title", sa.String(length=200), nullable=False),
        sa.Column("scene", sa.String(length=40), nullable=False, server_default="codex_analysis"),
        sa.Column("provider_key", sa.String(length=40), nullable=False, server_default="deepseek"),
        sa.Column("is_pinned", sa.Boolean(), nullable=False, server_default=sa.text("false")),
        sa.Column("message_count", sa.Integer(), nullable=False, server_default="0"),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            nullable=False,
            server_default=sa.text("now()"),
        ),
        sa.Column(
            "updated_at",
            sa.DateTime(timezone=True),
            nullable=False,
            server_default=sa.text("now()"),
        ),
    )
    op.create_index(
        "ix_sys_ai_chat_sessions_user_updated",
        "sys_ai_chat_sessions",
        ["user_id", "is_pinned", "updated_at"],
    )

    op.create_table(
        "sys_ai_chat_messages",
        sa.Column("id", sa.String(length=64), primary_key=True),
        sa.Column(
            "session_id",
            sa.String(length=64),
            sa.ForeignKey("sys_ai_chat_sessions.id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column("user_id", sa.String(length=128), nullable=False),
        sa.Column("role", sa.String(length=16), nullable=False),
        sa.Column("content", sa.Text(), nullable=False),
        sa.Column("meta_json", sa.Text(), nullable=False, server_default="{}"),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            nullable=False,
            server_default=sa.text("now()"),
        ),
    )
    op.create_index(
        "ix_sys_ai_chat_messages_session_created",
        "sys_ai_chat_messages",
        ["session_id", "created_at"],
    )


def downgrade() -> None:
    op.drop_index("ix_sys_ai_chat_messages_session_created", table_name="sys_ai_chat_messages")
    op.drop_table("sys_ai_chat_messages")
    op.drop_index("ix_sys_ai_chat_sessions_user_updated", table_name="sys_ai_chat_sessions")
    op.drop_table("sys_ai_chat_sessions")
'''

AI_HUB_ROUTER_CONTENT = '''"""统一 AI 工作台路由：多模型配置与连通性测试、5 大业务表只读 Agent、个人历史对话与审计日志。"""

from __future__ import annotations

from typing import Any

from fastapi import APIRouter, Depends, Query
from pydantic import BaseModel, Field
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.auth import get_current_user
from app.core.database import get_db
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


class AiChatRequest(BaseModel):
    question: str = Field(..., min_length=1, max_length=4000)
    scene: str = Field(
        default="codex_analysis",
        pattern="^(kb_qa|biz_data|codex_analysis|general_chat)$",
    )
    provider_key: str = Field(default="deepseek", pattern="^(ollama|deepseek|qwen)$")
    model_override: str | None = Field(default=None, max_length=128)
    allow_external_summary: bool = False
    selected_tools: list[str] | None = None
    session_id: str | None = Field(default=None, max_length=64)


class SessionPatchRequest(BaseModel):
    title: str | None = Field(default=None, min_length=1, max_length=200)
    is_pinned: bool | None = None


@router.get("/overview", summary="获取 AI 模型通道状态、Ollama 自动探测与只读业务表清单")
async def get_overview(
    db: AsyncSession = Depends(get_db),
    _user: dict[str, Any] = Depends(get_current_user),
) -> dict[str, Any]:
    return await ai_hub_service.get_ai_hub_overview(db)


@router.patch("/providers/{provider_key}", summary="保存 AI 通道配置（URL / 模型 / API Key / 模式）")
async def patch_provider(
    provider_key: str,
    body: ProviderPatchRequest,
    db: AsyncSession = Depends(get_db),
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
    db: AsyncSession = Depends(get_db),
    _user: dict[str, Any] = Depends(get_current_user),
) -> dict[str, Any]:
    return await ai_hub_service.test_provider_connection(
        db,
        provider_key,
        base_url_override=body.base_url,
        model_override=body.default_model,
        api_key_override=body.api_key,
    )


@router.get("/sessions", summary="获取当前用户的 AI 历史对话列表")
async def list_sessions(
    q: str | None = Query(default=None, max_length=100),
    limit: int = Query(default=50, ge=1, le=200),
    db: AsyncSession = Depends(get_db),
    user: dict[str, Any] = Depends(get_current_user),
) -> dict[str, Any]:
    return {"items": await ai_hub_service.list_chat_sessions(db, user=user, q=q, limit=limit)}


@router.get("/sessions/{session_id}/messages", summary="获取单条历史对话的完整消息与明细表")
async def get_session_messages(
    session_id: str,
    db: AsyncSession = Depends(get_db),
    user: dict[str, Any] = Depends(get_current_user),
) -> dict[str, Any]:
    return await ai_hub_service.get_chat_session_messages(db, session_id=session_id, user=user)


@router.patch("/sessions/{session_id}", summary="置顶/取消置顶或重命名历史对话")
async def patch_session(
    session_id: str,
    body: SessionPatchRequest,
    db: AsyncSession = Depends(get_db),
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
    db: AsyncSession = Depends(get_db),
    user: dict[str, Any] = Depends(get_current_user),
) -> dict[str, Any]:
    await ai_hub_service.delete_chat_session(db, session_id=session_id, user=user)
    return {"ok": True}


@router.post("/chat", summary="统一 AI 问答与原生只读数据分析 Agent（支持多轮持久化）")
async def ai_chat(
    body: AiChatRequest,
    db: AsyncSession = Depends(get_db),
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
        user=user,
    )


@router.get("/audit-logs", summary="查询 AI 调用审计日志")
async def get_audit_logs(
    limit: int = Query(default=30, ge=1, le=200),
    db: AsyncSession = Depends(get_db),
    _user: dict[str, Any] = Depends(get_current_user),
) -> dict[str, Any]:
    return {"items": await ai_hub_service.list_audit_logs(db, limit=limit)}
'''

AI_HUB_TS_CONTENT = '''import { authFetch } from "../lib/auth-http";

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

export async function sendAiChatApi(payload: {
  question: string;
  scene: AiScene;
  provider_key: AiProviderKey;
  model_override?: string;
  allow_external_summary?: boolean;
  selected_tools?: string[];
  session_id?: string | null;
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

AI_HUB_PAGE_CONTENT = '''import { useEffect, useMemo, useRef, useState, type MouseEvent, type ReactNode } from "react";
import { Link } from "react-router";
import {
  BarChart3,
  BookOpen,
  Check,
  CheckCircle2,
  ChevronDown,
  ChevronUp,
  Copy,
  Database,
  ExternalLink,
  Loader2,
  MessageSquare,
  PanelLeftClose,
  PanelLeftOpen,
  Pencil,
  Pin,
  PlugZap,
  RefreshCw,
  Save,
  Search,
  Send,
  Settings2,
  ShieldAlert,
  ShieldCheck,
  Sparkles,
  SquarePen,
  Trash2,
  XCircle,
} from "lucide-react";

import {
  deleteAiSessionApi,
  fetchAiAuditLogsApi,
  fetchAiHubOverviewApi,
  fetchAiSessionMessagesApi,
  fetchAiSessionsApi,
  sendAiChatApi,
  testAiProviderApi,
  updateAiProviderApi,
  updateAiSessionApi,
  type AiAuditLogItem,
  type AiChatResponse,
  type AiChatSessionItem,
  type AiHubOverviewResponse,
  type AiProviderKey,
  type AiProviderTestResponse,
  type AiScene,
} from "@/api/aiHub";
import { Badge } from "#components/ui/badge";
import { Button } from "#components/ui/button";
import { Input } from "#components/ui/input";

interface ChatMessage {
  readonly id: string;
  readonly role: "user" | "assistant";
  readonly text: string;
  readonly meta?: AiChatResponse | null;
  readonly isError?: boolean;
}

interface ProviderDraft {
  base_url: string;
  default_model: string;
  api_key: string;
}

const SCENES: readonly {
  readonly id: AiScene;
  readonly label: string;
  readonly desc: string;
  readonly badge: string;
}[] = [
  {
    id: "codex_analysis",
    label: "智能数据分析 Agent",
    desc: "直查 5 大业务表并渲染真实明细表",
    badge: "原生只读",
  },
  {
    id: "kb_qa",
    label: "消防国标 & 企业知识库",
    desc: "查 GB 50974 / GB 50016 / 3C / 制度",
    badge: "WeKnora",
  },
  {
    id: "biz_data",
    label: "跨部门数据速查",
    desc: "快速拉取汇总指标与痛点台账",
    badge: "红区隔离",
  },
  {
    id: "general_chat",
    label: "通用办公与文案助手",
    desc: "邮件润色、会议纪要、标书框架",
    badge: "绿区可用",
  },
];

const QUICK_PROMPTS: Record<AiScene, readonly string[]> = {
  codex_analysis: [
    "拉取当前应收逾期 Top 10 与低毛利预警订单，分析资金回笼和成本风险并给出催收与降本建议",
    "分析当前销售订单与 MRP 项目齐套毛利，找出无 BOM 预警与高呆滞风险项目",
    "汇总当前未关闭的 BOM/MRP 巡检高危问题，并结合研发规划台账给出本周治理优先级",
  ],
  kb_qa: [
    "GB 50974 对消防水泵控制柜的防护等级和机械应急启动有什么强制要求？",
    "GB 50016 消防水泵房防水淹与耐火等级有哪些关键验收条款？",
    "消防水泵机组 3C 认证送检和出厂水压试验的标准流程是什么？",
  ],
  biz_data: [
    "帮我速查公司当前的销售订单总额、应收逾期金额和材料综合毛利率",
    "统计全员痛点需求中未读项和规划评估台的推进进度",
  ],
  general_chat: [
    "帮我起草一封给大客户催收质保金与到期应收款的礼貌专业邮件",
    "把今天的消防成套项目例会要点整理成结构化会议纪要和责任人清单",
  ],
};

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

    // Markdown table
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
                  <th key={hIdx} className="whitespace-nowrap px-2.5 py-1.5 font-semibold">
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

    // Headings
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

    // Unordered list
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

    // Ordered list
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

    // Paragraph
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
  const [overview, setOverview] = useState<AiHubOverviewResponse | null>(null);
  const [auditLogs, setAuditLogs] = useState<AiAuditLogItem[]>([]);
  const [activeTab, setActiveTab] = useState<"chat" | "config">("chat");

  // Gemini-style sidebar & collapsible top config
  const [sidebarOpen, setSidebarOpen] = useState(true);
  const [configOpen, setConfigOpen] = useState(false);
  const [sessions, setSessions] = useState<AiChatSessionItem[]>([]);
  const [sessionSearch, setSessionSearch] = useState("");
  const [activeSessionId, setActiveSessionId] = useState<string | null>(null);
  const [loadingSession, setLoadingSession] = useState(false);
  const [renamingId, setRenamingId] = useState<string | null>(null);
  const [renameText, setRenameText] = useState("");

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

  const handleNewChat = () => {
    setActiveSessionId(null);
    setMessages([]);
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

  const handleTogglePin = async (
    e: MouseEvent,
    sess: AiChatSessionItem,
  ) => {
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

  const handleDeleteSession = async (
    e: MouseEvent,
    sessId: string,
  ) => {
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

  const handleSend = async (customText?: string) => {
    const q = (customText ?? input).trim();
    if (!q || sending) return;
    setInput("");
    setSending(true);
    setBanner(null);

    setMessages((prev) => [
      ...prev,
      { id: `u_${Date.now()}`, role: "user", text: q },
    ]);

    try {
      const res = await sendAiChatApi({
        question: q,
        scene,
        provider_key: provider,
        model_override:
          provider === "ollama" && modelOverride.trim()
            ? modelOverride.trim()
            : undefined,
        allow_external_summary: allowExternalSummary,
        selected_tools:
          scene === "codex_analysis" || scene === "biz_data"
            ? selectedTools.length > 0
              ? selectedTools
              : undefined
            : undefined,
        session_id: activeSessionId,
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

  const currentSceneObj = useMemo(
    () => SCENES.find((s) => s.id === scene) ?? SCENES[0],
    [scene],
  );

  const isRedBlocked =
    (scene === "biz_data" || scene === "codex_analysis") &&
    !allowExternalSummary &&
    (provider === "deepseek" || provider === "qwen");

  return (
    <div className="mx-auto flex h-[calc(100vh-7.25rem)] min-h-[580px] max-w-[1440px] flex-col gap-3 overflow-hidden">
      {/* 顶部精简标题栏 */}
      <div className="flex shrink-0 flex-wrap items-center justify-between gap-2">
        <div className="flex items-center gap-2">
          <Sparkles className="size-5 text-blue-600" />
          <h1 className="text-lg font-bold tracking-tight">铁人 AI 统一工作台</h1>
          <span className="hidden text-xs text-muted-foreground sm:inline">
            · 原生只读查表 · 个人历史对话持久化 · 多模型红绿区路由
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
        <div className="shrink-0 rounded-lg border border-red-200 bg-red-50 px-3 py-1.5 text-xs text-red-700">
          {banner}
        </div>
      )}

      {activeTab === "chat" && (
        <div className="flex min-h-0 flex-1 gap-3 overflow-hidden">
          {/* 左侧：类 Gemini 深色个人历史对话侧边栏 */}
          {sidebarOpen && (
            <aside className="flex w-64 shrink-0 flex-col overflow-hidden rounded-xl border border-slate-800 bg-slate-950 text-slate-100">
              <div className="flex items-center justify-between border-b border-slate-800 px-3 py-2.5">
                <button
                  type="button"
                  onClick={handleNewChat}
                  className="flex flex-1 items-center gap-2 rounded-lg px-2 py-1.5 text-xs font-medium text-slate-100 transition hover:bg-slate-800"
                >
                  <SquarePen className="size-4 text-blue-400" />
                  <span>发起新对话</span>
                </button>
                <button
                  type="button"
                  title="收起历史栏"
                  onClick={() => setSidebarOpen(false)}
                  className="rounded-lg p-1.5 text-slate-400 transition hover:bg-slate-800 hover:text-slate-100"
                >
                  <PanelLeftClose className="size-4" />
                </button>
              </div>

              <div className="border-b border-slate-800/80 px-2.5 py-2">
                <div className="relative">
                  <Search className="pointer-events-none absolute top-2 left-2.5 size-3.5 text-slate-500" />
                  <input
                    value={sessionSearch}
                    onChange={(e) => setSessionSearch(e.target.value)}
                    placeholder="搜索历史对话..."
                    className="h-7 w-full rounded-md border border-slate-800 bg-slate-900 pr-2 pl-8 text-xs text-slate-100 placeholder:text-slate-500 focus:border-blue-500 focus:outline-none"
                  />
                </div>
              </div>

              <div className="flex-1 overflow-y-auto px-2 py-2">
                <div className="mb-1.5 px-2 text-[11px] font-medium text-slate-500">
                  全部对话（{sessions.length}）
                </div>
                {sessions.length === 0 ? (
                  <div className="px-2 py-6 text-center text-[11px] text-slate-500">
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
                              ? "bg-slate-800 font-medium text-white"
                              : "text-slate-300 hover:bg-slate-900 hover:text-white"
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
                              className="h-6 flex-1 rounded border border-blue-500 bg-slate-950 px-1.5 text-xs text-white focus:outline-none"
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
                                className="rounded p-1 text-blue-400 hover:bg-slate-700"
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
                                  className="rounded p-1 text-slate-400 hover:bg-slate-700 hover:text-white"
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
                                className="rounded p-1 text-slate-400 hover:bg-slate-700 hover:text-white"
                              >
                                <Pencil className="size-3" />
                              </button>
                              <button
                                type="button"
                                title="删除对话"
                                onClick={(e) => void handleDeleteSession(e, sess.id)}
                                className="rounded p-1 text-slate-400 hover:bg-red-900/60 hover:text-red-300"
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

          {/* 右侧：主对话区（顶部可折叠配置 + 中间独立滚动 + 底部固定输入） */}
          <div className="flex min-w-0 flex-1 flex-col overflow-hidden rounded-xl border bg-card">
            {/* 顶部可折叠配置栏 */}
            <div className="shrink-0 border-b bg-muted/20">
              <div className="flex flex-wrap items-center justify-between gap-2 px-3 py-2">
                <div className="flex flex-wrap items-center gap-1.5 text-xs">
                  {!sidebarOpen && (
                    <Button
                      size="sm"
                      variant="ghost"
                      className="h-7 px-2"
                      onClick={() => setSidebarOpen(true)}
                    >
                      <PanelLeftOpen className="size-3.5" />
                      历史
                    </Button>
                  )}
                  <Badge variant="default" className="text-[11px]">
                    {currentSceneObj.label}
                  </Badge>
                  <Badge variant="outline" className="text-[11px]">
                    通道：{provider.toUpperCase()}
                  </Badge>
                  <Badge
                    variant="secondary"
                    className={`text-[11px] ${
                      isRedBlocked ? "bg-amber-100 text-amber-800" : ""
                    }`}
                  >
                    {isRedBlocked
                      ? "红区隔离 → 自动转本地 Ollama"
                      : allowExternalSummary
                        ? "脱敏 KPI 摘要可用公网"
                        : "红区本地闭环"}
                  </Badge>
                  {(scene === "codex_analysis" || scene === "biz_data") && (
                    <span className="text-[11px] text-muted-foreground">
                      业务表：
                      {selectedTools.length > 0
                        ? `已选 ${selectedTools.length} 张`
                        : "自动识别"}
                    </span>
                  )}
                </div>
                <Button
                  size="sm"
                  variant="outline"
                  className="h-7 text-xs"
                  onClick={() => setConfigOpen((v) => !v)}
                >
                  <Settings2 className="size-3.5" />
                  {configOpen ? "收起场景与模型配置" : "展开场景与模型配置"}
                  {configOpen ? (
                    <ChevronUp className="size-3.5" />
                  ) : (
                    <ChevronDown className="size-3.5" />
                  )}
                </Button>
              </div>

              {configOpen && (
                <div className="grid grid-cols-1 gap-3 border-t bg-card px-3.5 py-3 lg:grid-cols-3">
                  {/* 列1：使用场景 */}
                  <div className="space-y-1.5">
                    <div className="text-[11px] font-semibold text-muted-foreground">
                      1. 选择使用场景
                    </div>
                    <div className="grid grid-cols-2 gap-1.5">
                      {SCENES.map((s) => (
                        <button
                          key={s.id}
                          type="button"
                          onClick={() => setScene(s.id)}
                          className={`rounded-lg border px-2.5 py-1.5 text-left transition ${
                            scene === s.id
                              ? "border-blue-500 bg-blue-50/70 dark:bg-blue-950/30"
                              : "hover:bg-muted/40"
                          }`}
                        >
                          <div className="flex items-center justify-between gap-1 text-[11px] font-semibold">
                            <span className="truncate">{s.label}</span>
                            {s.id === "kb_qa" ? (
                              <BookOpen className="size-3 shrink-0 text-emerald-600" />
                            ) : s.id === "codex_analysis" ? (
                              <BarChart3 className="size-3 shrink-0 text-indigo-600" />
                            ) : s.id === "biz_data" ? (
                              <Database className="size-3 shrink-0 text-blue-600" />
                            ) : (
                              <MessageSquare className="size-3 shrink-0 text-slate-500" />
                            )}
                          </div>
                          <div className="mt-0.5 truncate text-[10px] text-muted-foreground">
                            {s.desc}
                          </div>
                        </button>
                      ))}
                    </div>
                  </div>

                  {/* 列2：指定业务表 */}
                  <div className="space-y-1.5">
                    <div className="text-[11px] font-semibold text-muted-foreground">
                      2. 指定查询业务表（不选则自动识别）
                    </div>
                    <div className="flex flex-wrap gap-1.5">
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
                                : "hover:bg-muted/40"
                            }`}
                          >
                            {t.label}
                          </button>
                        );
                      })}
                    </div>
                  </div>

                  {/* 列3：模型通道与防火墙 */}
                  <div className="space-y-1.5">
                    <div className="text-[11px] font-semibold text-muted-foreground">
                      3. 模型通道与数据防火墙
                    </div>
                    <select
                      className="h-8 w-full rounded-md border bg-background px-2 text-xs"
                      value={provider}
                      onChange={(e) =>
                        setProvider(e.target.value as AiProviderKey)
                      }
                    >
                      <option value="deepseek">DeepSeek（公网绿区/脱敏）</option>
                      <option value="qwen">阿里云百炼千问（公网绿区/脱敏）</option>
                      <option value="ollama">
                        本地 Ollama（内网红区{" "}
                        {overview?.ollama_online ? "在线" : "未探测到"}）
                      </option>
                    </select>
                    {provider === "ollama" &&
                      (overview?.ollama_models.length ?? 0) > 0 && (
                        <select
                          className="h-8 w-full rounded-md border bg-background px-2 text-xs"
                          value={modelOverride}
                          onChange={(e) => setModelOverride(e.target.value)}
                        >
                          {overview?.ollama_models.map((m) => (
                            <option key={m} value={m}>
                              本机模型：{m}
                            </option>
                          ))}
                        </select>
                      )}
                    {(scene === "biz_data" || scene === "codex_analysis") && (
                      <label className="flex cursor-pointer items-start gap-2 text-[11px] text-muted-foreground">
                        <input
                          type="checkbox"
                          className="mt-0.5"
                          checked={allowExternalSummary}
                          onChange={(e) =>
                            setAllowExternalSummary(e.target.checked)
                          }
                        />
                        <span>
                          允许将脱敏汇总 KPI 发往 DeepSeek / 千问（客户明细绝不外发）
                        </span>
                      </label>
                    )}
                    <div
                      className={`flex items-center gap-1.5 rounded-md px-2 py-1 text-[11px] ${
                        isRedBlocked
                          ? "bg-amber-50 text-amber-800"
                          : "bg-emerald-50 text-emerald-700"
                      }`}
                    >
                      {isRedBlocked ? (
                        <>
                          <ShieldAlert className="size-3.5 shrink-0" />
                          <span>红区隔离：自动切回本地 Ollama</span>
                        </>
                      ) : (
                        <>
                          <ShieldCheck className="size-3.5 shrink-0" />
                          <span>绿区/脱敏模式：支持 DeepSeek / 千问 / Ollama</span>
                        </>
                      )}
                    </div>
                  </div>
                </div>
              )}
            </div>

            {/* 中间：独立滚动消息列表 */}
            <div className="min-h-0 flex-1 space-y-4 overflow-y-auto p-4">
              {loadingSession ? (
                <div className="flex h-full items-center justify-center gap-2 text-xs text-muted-foreground">
                  <Loader2 className="size-4 animate-spin" />
                  正在加载历史对话...
                </div>
              ) : messages.length === 0 ? (
                <div className="flex h-full flex-col items-center justify-center gap-4 text-center">
                  <div className="rounded-full bg-blue-50 p-3 text-blue-600">
                    <Sparkles className="size-6" />
                  </div>
                  <div className="max-w-lg space-y-1">
                    <div className="text-sm font-semibold">
                      点选下方高频问题，立即体验原生只读数据分析与知识库检索
                    </div>
                    <div className="text-xs text-muted-foreground">
                      对话会自动按个人账号保存到数据库，可在左侧随时搜索、置顶和回溯（包含完整真实明细表）。
                    </div>
                  </div>
                  <div className="flex max-w-2xl flex-wrap justify-center gap-2">
                    {QUICK_PROMPTS[scene].map((q) => (
                      <button
                        key={q}
                        type="button"
                        onClick={() => void handleSend(q)}
                        className="rounded-full border bg-muted/30 px-3 py-1.5 text-left text-xs transition hover:border-blue-400 hover:bg-blue-50"
                      >
                        {q}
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
                      {/* 复制按钮 */}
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

                      {/* 真实业务明细表 */}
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

                      {/* 分阶段耗时与诊断明细 */}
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
                        ? "阶段 1/2：正在通过只读通道查询 PostgreSQL 业务台账…"
                        : "阶段 2/2：业务台账已拉取，正在等待大模型（DeepSeek / 千问 / Ollama）生成分析结论，通常需要 3~15 秒…"}
                    </div>
                  </div>
                </div>
              )}
              <div ref={messagesEndRef} />
            </div>

            {/* 底部固定输入框 */}
            <div className="shrink-0 border-t bg-card p-3">
              <div className="flex items-center gap-2">
                <Input
                  value={input}
                  onChange={(e) => setInput(e.target.value)}
                  onKeyDown={(e) => {
                    if (e.key === "Enter" && !e.shiftKey) {
                      e.preventDefault();
                      void handleSend();
                    }
                  }}
                  placeholder="继续追问或输入新问题（支持多轮上下文记忆，回车发送）..."
                  className="text-xs"
                />
                <Button
                  size="sm"
                  disabled={sending || !input.trim()}
                  onClick={() => void handleSend()}
                >
                  {sending ? (
                    <Loader2 className="size-3.5 animate-spin" />
                  ) : (
                    <Send className="size-3.5" />
                  )}
                  发送
                </Button>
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
    print("升级 /ai-hub：类 Gemini 个人历史对话库 + 顶部可折叠配置 + 独立滚动 + 一键复制...")

    # 1. 新建 Alembic 迁移
    write_file(MIGRATION_PATH, MIGRATION_CONTENT)

    # 2. 更新 _call_llm 支持多轮 history_messages
    patch_file(
        "api/app/services/ai_hub_service.py",
        """async def _call_llm(
    provider_row: Any,
    model_override: str | None,
    system_prompt: str,
    user_prompt: str,
) -> tuple[str, str, str]:""",
        """async def _call_llm(
    provider_row: Any,
    model_override: str | None,
    system_prompt: str,
    user_prompt: str,
    history_messages: list[dict[str, str]] | None = None,
) -> tuple[str, str, str]:""",
        "_call_llm 增加 history_messages 参数",
    )

    patch_file(
        "api/app/services/ai_hub_service.py",
        """                    json={
                        "model": model,
                        "stream": False,
                        "messages": [
                            {"role": "system", "content": system_prompt},
                            {"role": "user", "content": user_prompt},
                        ],
                    },""",
        """                    json={
                        "model": model,
                        "stream": False,
                        "messages": [
                            {"role": "system", "content": system_prompt},
                            *(history_messages or []),
                            {"role": "user", "content": user_prompt},
                        ],
                    },""",
        "Ollama 调用携带多轮历史消息",
    )

    patch_file(
        "api/app/services/ai_hub_service.py",
        """                    json={
                        "model": model,
                        "temperature": 0.25,
                        "messages": [
                            {"role": "system", "content": system_prompt},
                            {"role": "user", "content": user_prompt},
                        ],
                    },""",
        """                    json={
                        "model": model,
                        "temperature": 0.25,
                        "messages": [
                            {"role": "system", "content": system_prompt},
                            *(history_messages or []),
                            {"role": "user", "content": user_prompt},
                        ],
                    },""",
        "DeepSeek / 千问调用携带多轮历史消息",
    )

    # 3. run_ai_chat 增加 session_id 参数与多轮持久化
    patch_file(
        "api/app/services/ai_hub_service.py",
        """async def run_ai_chat(
    db: AsyncSession,
    *,
    question: str,
    scene: str,
    provider_key: str,
    model_override: str | None,
    allow_external_summary: bool,
    selected_tools: list[str] | None,
    user: dict[str, Any],
) -> dict[str, Any]:""",
        """async def run_ai_chat(
    db: AsyncSession,
    *,
    question: str,
    scene: str,
    provider_key: str,
    model_override: str | None,
    allow_external_summary: bool,
    selected_tools: list[str] | None,
    user: dict[str, Any],
    session_id: str | None = None,
) -> dict[str, Any]:""",
        "run_ai_chat 增加 session_id 参数",
    )

    patch_file(
        "api/app/services/ai_hub_service.py",
        """    t_llm = time.monotonic()
    reply_text, actual_model, exec_mode = await _call_llm(
        row_map[effective_provider],
        model_override,
        system_prompt,
        user_prompt,
    )""",
        """    uid = _resolve_user_id(user)
    history_messages: list[dict[str, str]] = []
    if session_id:
        history_messages = await _load_recent_history(db, session_id=session_id, user_id=uid)

    t_llm = time.monotonic()
    reply_text, actual_model, exec_mode = await _call_llm(
        row_map[effective_provider],
        model_override,
        system_prompt,
        user_prompt,
        history_messages=history_messages,
    )""",
        "run_ai_chat 读取最近 6 条历史上下文喂给大模型",
    )

    patch_file(
        "api/app/services/ai_hub_service.py",
        """    return {
        "reply": reply_text,
        "scene": scene,
        "data_zone": data_zone,
        "provider_key": effective_provider,
        "model_name": actual_model,
        "execution_mode": exec_mode,
        "firewall_note": firewall_note,
        "tools_used": tools_used,
        "citations": citations,
        "tables": tables,
        "latency_ms": latency_ms,
        "timing_ms": {
            "db_ms": db_ms,
            "llm_ms": llm_ms,
            "total_ms": latency_ms,
        },
        "trace": trace,
    }""",
        """    response_payload: dict[str, Any] = {
        "reply": reply_text,
        "scene": scene,
        "data_zone": data_zone,
        "provider_key": effective_provider,
        "model_name": actual_model,
        "execution_mode": exec_mode,
        "firewall_note": firewall_note,
        "tools_used": tools_used,
        "citations": citations,
        "tables": tables,
        "latency_ms": latency_ms,
        "timing_ms": {
            "db_ms": db_ms,
            "llm_ms": llm_ms,
            "total_ms": latency_ms,
        },
        "trace": trace,
    }

    saved_session_id, saved_title = await _persist_chat_turn(
        db,
        session_id=session_id,
        user=user,
        scene=scene,
        provider_key=effective_provider,
        question=question,
        assistant_reply=reply_text,
        assistant_meta=response_payload,
    )
    response_payload["session_id"] = saved_session_id
    response_payload["session_title"] = saved_title
    return response_payload""",
        "run_ai_chat 持久化单轮问答到个人历史表",
    )

    # 4. 在 ai_hub_service.py 末尾追加会话 CRUD 函数
    session_helpers = '''

def _resolve_user_id(user: dict[str, Any]) -> str:
    return str(user.get("sub") or user.get("username") or "anonymous")


async def _load_recent_history(
    db: AsyncSession,
    *,
    session_id: str,
    user_id: str,
    limit: int = 6,
) -> list[dict[str, str]]:
    try:
        async with db.begin_nested():
            rows = (
                await db.execute(
                    text(
                        """
                        SELECT role, content
                        FROM sys_ai_chat_messages
                        WHERE session_id = :sid AND user_id = :uid
                        ORDER BY created_at DESC
                        LIMIT :lim
                        """
                    ),
                    {"sid": session_id, "uid": user_id, "lim": limit},
                )
            ).mappings().all()
        return [
            {"role": str(r["role"]), "content": str(r["content"])[:1500]}
            for r in reversed(rows)
            if r["role"] in ("user", "assistant")
        ]
    except Exception as exc:  # noqa: BLE001
        logger.debug("读取多轮历史上下文跳过: %s", exc)
        return []


async def _persist_chat_turn(
    db: AsyncSession,
    *,
    session_id: str | None,
    user: dict[str, Any],
    scene: str,
    provider_key: str,
    question: str,
    assistant_reply: str,
    assistant_meta: dict[str, Any],
) -> tuple[str | None, str | None]:
    uid = _resolve_user_id(user)
    uname = str(user.get("display_name") or user.get("username") or "员工")
    default_title = question.strip().replace("\\n", " ")[:36] or "新对话"
    sid = (session_id or "").strip() or None
    title = default_title

    try:
        async with db.begin_nested():
            if sid:
                existing = (
                    await db.execute(
                        text(
                            """
                            SELECT id, title
                            FROM sys_ai_chat_sessions
                            WHERE id = :sid AND user_id = :uid
                            """
                        ),
                        {"sid": sid, "uid": uid},
                    )
                ).mappings().first()
                if existing:
                    title = str(existing["title"])
                else:
                    sid = None

            if not sid:
                sid = uuid.uuid4().hex
                await db.execute(
                    text(
                        """
                        INSERT INTO sys_ai_chat_sessions (
                            id, user_id, user_name, title, scene, provider_key,
                            is_pinned, message_count
                        ) VALUES (
                            :id, :uid, :uname, :title, :scene, :pkey, false, 0
                        )
                        """
                    ),
                    {
                        "id": sid,
                        "uid": uid,
                        "uname": uname,
                        "title": title,
                        "scene": scene,
                        "pkey": provider_key,
                    },
                )

            meta_str = json.dumps(assistant_meta, ensure_ascii=False)
            await db.execute(
                text(
                    """
                    INSERT INTO sys_ai_chat_messages (
                        id, session_id, user_id, role, content, meta_json
                    ) VALUES (
                        :id, :sid, :uid, 'user', :content, '{}'
                    )
                    """
                ),
                {"id": uuid.uuid4().hex, "sid": sid, "uid": uid, "content": question},
            )
            await db.execute(
                text(
                    """
                    INSERT INTO sys_ai_chat_messages (
                        id, session_id, user_id, role, content, meta_json
                    ) VALUES (
                        :id, :sid, :uid, 'assistant', :content, :meta_json
                    )
                    """
                ),
                {
                    "id": uuid.uuid4().hex,
                    "sid": sid,
                    "uid": uid,
                    "content": assistant_reply,
                    "meta_json": meta_str,
                },
            )
            await db.execute(
                text(
                    """
                    UPDATE sys_ai_chat_sessions
                    SET scene = :scene,
                        provider_key = :pkey,
                        message_count = message_count + 2,
                        updated_at = now()
                    WHERE id = :sid AND user_id = :uid
                    """
                ),
                {"scene": scene, "pkey": provider_key, "sid": sid, "uid": uid},
            )
        await db.commit()
        return sid, title
    except Exception as exc:  # noqa: BLE001
        logger.warning("保存个人历史对话跳过（请确认已执行 alembic upgrade head）: %s", exc)
        return sid, title


async def list_chat_sessions(
    db: AsyncSession,
    *,
    user: dict[str, Any],
    q: str | None = None,
    limit: int = 50,
) -> list[dict[str, Any]]:
    uid = _resolve_user_id(user)
    try:
        async with db.begin_nested():
            if q and q.strip():
                rows = (
                    await db.execute(
                        text(
                            """
                            SELECT id, title, scene, provider_key, is_pinned,
                                   message_count, created_at, updated_at
                            FROM sys_ai_chat_sessions
                            WHERE user_id = :uid AND title ILIKE :kw
                            ORDER BY is_pinned DESC, updated_at DESC
                            LIMIT :lim
                            """
                        ),
                        {"uid": uid, "kw": f"%{q.strip()}%", "lim": limit},
                    )
                ).mappings().all()
            else:
                rows = (
                    await db.execute(
                        text(
                            """
                            SELECT id, title, scene, provider_key, is_pinned,
                                   message_count, created_at, updated_at
                            FROM sys_ai_chat_sessions
                            WHERE user_id = :uid
                            ORDER BY is_pinned DESC, updated_at DESC
                            LIMIT :lim
                            """
                        ),
                        {"uid": uid, "lim": limit},
                    )
                ).mappings().all()
    except Exception as exc:  # noqa: BLE001
        logger.warning("读取历史对话列表跳过（请确认已执行 alembic upgrade head）: %s", exc)
        return []

    return [
        {
            "id": str(r["id"]),
            "title": str(r["title"]),
            "scene": str(r["scene"]),
            "provider_key": str(r["provider_key"]),
            "is_pinned": bool(r["is_pinned"]),
            "message_count": int(r["message_count"] or 0),
            "created_at": r["created_at"].isoformat() if r["created_at"] else None,
            "updated_at": r["updated_at"].isoformat() if r["updated_at"] else None,
        }
        for r in rows
    ]


async def get_chat_session_messages(
    db: AsyncSession,
    *,
    session_id: str,
    user: dict[str, Any],
) -> dict[str, Any]:
    uid = _resolve_user_id(user)
    sess = (
        await db.execute(
            text(
                """
                SELECT id, title, scene, provider_key, is_pinned,
                       message_count, created_at, updated_at
                FROM sys_ai_chat_sessions
                WHERE id = :sid AND user_id = :uid
                """
            ),
            {"sid": session_id, "uid": uid},
        )
    ).mappings().first()
    if not sess:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="未找到该历史对话或无权访问",
        )

    msgs = (
        await db.execute(
            text(
                """
                SELECT id, role, content, meta_json, created_at
                FROM sys_ai_chat_messages
                WHERE session_id = :sid AND user_id = :uid
                ORDER BY created_at ASC
                """
            ),
            {"sid": session_id, "uid": uid},
        )
    ).mappings().all()

    items: list[dict[str, Any]] = []
    for m in msgs:
        meta_obj: dict[str, Any] | None = None
        if m["role"] == "assistant" and m["meta_json"]:
            try:
                parsed = json.loads(str(m["meta_json"]))
                if isinstance(parsed, dict) and parsed:
                    meta_obj = parsed
            except json.JSONDecodeError:
                meta_obj = None
        items.append(
            {
                "id": str(m["id"]),
                "role": str(m["role"]),
                "content": str(m["content"]),
                "meta": meta_obj,
                "created_at": m["created_at"].isoformat() if m["created_at"] else None,
            }
        )

    return {
        "session": {
            "id": str(sess["id"]),
            "title": str(sess["title"]),
            "scene": str(sess["scene"]),
            "provider_key": str(sess["provider_key"]),
            "is_pinned": bool(sess["is_pinned"]),
            "message_count": int(sess["message_count"] or 0),
            "created_at": sess["created_at"].isoformat() if sess["created_at"] else None,
            "updated_at": sess["updated_at"].isoformat() if sess["updated_at"] else None,
        },
        "messages": items,
    }


async def update_chat_session(
    db: AsyncSession,
    *,
    session_id: str,
    user: dict[str, Any],
    title: str | None = None,
    is_pinned: bool | None = None,
) -> dict[str, Any]:
    uid = _resolve_user_id(user)
    sets: list[str] = ["updated_at = now()"]
    params: dict[str, Any] = {"sid": session_id, "uid": uid}
    if title is not None:
        sets.append("title = :title")
        params["title"] = title.strip()[:200]
    if is_pinned is not None:
        sets.append("is_pinned = :is_pinned")
        params["is_pinned"] = is_pinned

    row = (
        await db.execute(
            text(
                f"""
                UPDATE sys_ai_chat_sessions
                SET {", ".join(sets)}
                WHERE id = :sid AND user_id = :uid
                RETURNING id, title, scene, provider_key, is_pinned,
                          message_count, created_at, updated_at
                """
            ),
            params,
        )
    ).mappings().first()
    if not row:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="未找到该历史对话或无权修改",
        )
    await db.commit()
    return {
        "id": str(row["id"]),
        "title": str(row["title"]),
        "scene": str(row["scene"]),
        "provider_key": str(row["provider_key"]),
        "is_pinned": bool(row["is_pinned"]),
        "message_count": int(row["message_count"] or 0),
        "created_at": row["created_at"].isoformat() if row["created_at"] else None,
        "updated_at": row["updated_at"].isoformat() if row["updated_at"] else None,
    }


async def delete_chat_session(
    db: AsyncSession,
    *,
    session_id: str,
    user: dict[str, Any],
) -> None:
    uid = _resolve_user_id(user)
    await db.execute(
        text("DELETE FROM sys_ai_chat_sessions WHERE id = :sid AND user_id = :uid"),
        {"sid": session_id, "uid": uid},
    )
    await db.commit()
'''

    svc_path = ROOT / "api/app/services/ai_hub_service.py"
    svc_text = svc_path.read_text(encoding="utf-8")
    if "async def list_chat_sessions(" not in svc_text:
        svc_path.write_text(svc_text.rstrip() + "\n" + session_helpers, encoding="utf-8")
        print("  [PATCH] api/app/services/ai_hub_service.py (追加个人历史对话 CRUD 与多轮持久化)")
    else:
        print("  [SKIP] api/app/services/ai_hub_service.py (历史对话 CRUD 已应用)")

    # 5. 更新路由与前端文件
    write_file("api/app/routers/ai_hub.py", AI_HUB_ROUTER_CONTENT)
    write_file("web/src/api/aiHub.ts", AI_HUB_TS_CONTENT)
    write_file("web/src/pages/ai-hub/index.tsx", AI_HUB_PAGE_CONTENT)

    print("\n✅ 升级完成！请执行数据库迁移与前后端构建验证：")
    print("  cd api && uv run alembic upgrade head && uv run ruff check .")
    print("  cd ../web && pnpm build")


if __name__ == "__main__":
    main()