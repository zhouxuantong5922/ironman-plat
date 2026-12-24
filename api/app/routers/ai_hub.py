"""统一 AI 工作台路由：多模型配置与连通性测试、5 大业务表只读 Agent、附件解析、个人历史对话与审计日志。"""

from __future__ import annotations

from typing import Any

from fastapi import APIRouter, Depends, Query
from fastapi.responses import StreamingResponse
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
    allow_web_search: bool = False
    enable_thinking: bool = False
    selected_tools: list[str] | None = None
    selected_kbs: list[str] | None = None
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
        body.model_dump(exclude_none=True),
        actor,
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
        allow_web_search=body.allow_web_search,
        enable_thinking=body.enable_thinking,
        selected_tools=body.selected_tools,
        selected_kbs=body.selected_kbs,
        session_id=body.session_id,
        attachments=[a.model_dump() for a in body.attachments] if body.attachments else None,
        user=user,
    )


@router.post("/chat/stream", summary="统一 AI 问答 SSE 流式输出（支持显式关闭/开启深度思考）")
async def ai_chat_stream(
    body: AiChatRequest,
    db: AsyncSession = Depends(get_main_db),
    user: dict[str, Any] = Depends(get_current_user),
) -> StreamingResponse:
    event_gen = ai_hub_service.stream_ai_chat(
        db,
        question=body.question,
        scene=body.scene,
        provider_key=body.provider_key,
        model_override=body.model_override,
        allow_external_summary=body.allow_external_summary,
        allow_web_search=body.allow_web_search,
        enable_thinking=body.enable_thinking,
        selected_tools=body.selected_tools,
        selected_kbs=body.selected_kbs,
        session_id=body.session_id,
        attachments=[a.model_dump() for a in body.attachments] if body.attachments else None,
        user=user,
    )
    return StreamingResponse(
        event_gen,
        media_type="text/event-stream",
        headers={
            "Cache-Control": "no-cache",
            "Connection": "keep-alive",
            "X-Accel-Buffering": "no",
        },
    )


@router.get("/audit-logs", summary="查询 AI 调用审计日志")
async def get_audit_logs(
    limit: int = Query(default=30, ge=1, le=200),
    db: AsyncSession = Depends(get_main_db),
    _user: dict[str, Any] = Depends(get_current_user),
) -> dict[str, Any]:
    return {"items": await ai_hub_service.list_audit_logs(db, limit=limit)}
