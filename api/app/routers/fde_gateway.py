"""FDE 扩展网关路由：PAT 令牌管理、单体工具注册表、多协议多实例模型通道与 OpenAI/Anthropic 代理网关。"""

from __future__ import annotations

from collections.abc import AsyncIterator
from typing import Any

from fastapi import APIRouter, Body, Depends, Query, Request
from fastapi.responses import JSONResponse, StreamingResponse
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.auth import get_current_user, require_roles
from app.db.database import get_main_db
from app.schemas.fde_gateway import (
    LabToolCreateRequest,
    LabToolItem,
    LabToolListResponse,
    LabToolUpdateRequest,
    LlmProviderCreateRequest,
    LlmProviderItem,
    LlmProviderListResponse,
    LlmProviderTestRequest,
    LlmProviderTestResponse,
    LlmProviderUpdateRequest,
    PatCreateRequest,
    PatCreateResponse,
    PatItem,
    PatListResponse,
    ProviderServiceType,
    RoutingPolicyResponse,
    RoutingPolicyUpdateRequest,
    ToolSetupSnippetResponse,
)
from app.services.fde_gateway import (
    authenticate_pat_user,
    build_tool_setup_snippet,
    create_lab_tool,
    create_llm_provider,
    create_user_pat,
    delete_lab_tool,
    delete_llm_provider,
    get_routing_policy,
    list_lab_tools,
    list_llm_providers,
    list_proxy_models,
    list_user_pats,
    proxy_anthropic_messages,
    proxy_openai_chat_completions,
    revoke_user_pat,
    set_default_llm_provider,
    test_llm_provider_connection,
    update_lab_tool,
    update_llm_provider,
    update_routing_policy,
)

router = APIRouter(prefix="/api/fde", tags=["fde-gateway"])
llm_proxy_router = APIRouter(prefix="/api/ai-hub/v1", tags=["llm-proxy"])

_admin_guard = require_roles("admin", "it_admin")


# ---------------------------------------------------------------------------
# 1. 个人受控令牌 (PAT) 管理
# ---------------------------------------------------------------------------


@router.get("/tokens", response_model=PatListResponse, summary="列出当前用户的受控 PAT 列表")
async def get_my_pats(
    all_users: bool = Query(default=False, description="仅管理员可查全员令牌"),
    current_user: dict[str, Any] = Depends(get_current_user),
    db: AsyncSession = Depends(get_main_db),
) -> PatListResponse:
    items = await list_user_pats(db, current_user=current_user, include_all_for_admin=all_users)
    return PatListResponse(items=items)


@router.post("/tokens", response_model=PatCreateResponse, summary="签发个人受控 PAT（仅返回一次明文）")
async def create_my_pat(
    body: PatCreateRequest,
    current_user: dict[str, Any] = Depends(get_current_user),
    db: AsyncSession = Depends(get_main_db),
) -> PatCreateResponse:
    return await create_user_pat(
        db,
        current_user=current_user,
        name=body.name,
        scopes=list(body.scopes),
        expires_in_days=body.expires_in_days,
    )


@router.delete("/tokens/{token_id}", response_model=PatItem, summary="吊销个人受控 PAT")
async def delete_my_pat(
    token_id: str,
    current_user: dict[str, Any] = Depends(get_current_user),
    db: AsyncSession = Depends(get_main_db),
) -> PatItem:
    return await revoke_user_pat(db, token_id=token_id, current_user=current_user)


# ---------------------------------------------------------------------------
# 2. FDE 外部单体与 CLI 工具注册表
# ---------------------------------------------------------------------------


@router.get("/tools", response_model=LabToolListResponse, summary="列出已纳管的 FDE Web/CLI 单体")
async def get_fde_tools(
    include_disabled: bool = Query(default=False),
    current_user: dict[str, Any] = Depends(get_current_user),
    db: AsyncSession = Depends(get_main_db),
) -> LabToolListResponse:
    items = await list_lab_tools(db, current_user=current_user, include_disabled=include_disabled)
    return LabToolListResponse(items=items)


@router.post("/tools", response_model=LabToolItem, summary="登记新的 FDE Web/CLI 单体（管理员）")
async def post_fde_tool(
    body: LabToolCreateRequest,
    _admin: dict[str, Any] = Depends(_admin_guard),
    db: AsyncSession = Depends(get_main_db),
) -> LabToolItem:
    return await create_lab_tool(db, body=body)


@router.put("/tools/{tool_key}", response_model=LabToolItem, summary="更新 FDE 单体配置与部门授权（管理员）")
async def put_fde_tool(
    tool_key: str,
    body: LabToolUpdateRequest,
    _admin: dict[str, Any] = Depends(_admin_guard),
    db: AsyncSession = Depends(get_main_db),
) -> LabToolItem:
    return await update_lab_tool(db, tool_key=tool_key, body=body)


@router.delete("/tools/{tool_key}", summary="删除已登记的 FDE 单体（管理员）")
async def remove_fde_tool(
    tool_key: str,
    _admin: dict[str, Any] = Depends(_admin_guard),
    db: AsyncSession = Depends(get_main_db),
) -> dict[str, bool]:
    await delete_lab_tool(db, tool_key=tool_key)
    return {"ok": True}


@router.get(
    "/tools/{tool_key}/setup-snippet",
    response_model=ToolSetupSnippetResponse,
    summary="一键生成 pi / Cursor / Claude Code 的 mcp.json 与代理配置片段",
)
async def get_fde_tool_setup_snippet(
    tool_key: str,
    request: Request,
    _user: dict[str, Any] = Depends(get_current_user),
    db: AsyncSession = Depends(get_main_db),
) -> ToolSetupSnippetResponse:
    base_url = str(request.base_url).rstrip("/")
    return await build_tool_setup_snippet(db, tool_key=tool_key, base_url=base_url)


# ---------------------------------------------------------------------------
# 3. 灵活多协议 / 多实例大模型通道治理（OpenAI / Anthropic / Ollama / 自定义）
# ---------------------------------------------------------------------------


@router.get(
    "/llm-providers",
    response_model=LlmProviderListResponse,
    summary="列出全部已配置的 AI 服务通道与厂商预设模板（支持按 service_type 过滤）",
)
async def get_llm_providers(
    service_type: ProviderServiceType | None = Query(default=None),
    _user: dict[str, Any] = Depends(get_current_user),
    db: AsyncSession = Depends(get_main_db),
) -> LlmProviderListResponse:
    items, presets = await list_llm_providers(db, service_type=service_type)
    return LlmProviderListResponse(items=items, presets=presets)


@router.post(
    "/llm-providers",
    response_model=LlmProviderItem,
    summary="新增大模型通道实例（支持 OpenAI / Anthropic / Ollama 等同类多实例扩展）",
)
async def post_llm_provider(
    body: LlmProviderCreateRequest,
    admin: dict[str, Any] = Depends(_admin_guard),
    db: AsyncSession = Depends(get_main_db),
) -> LlmProviderItem:
    actor = str(admin.get("name") or admin.get("username") or "管理员")
    return await create_llm_provider(db, body=body, actor=actor)


@router.put(
    "/llm-providers/{provider_key}",
    response_model=LlmProviderItem,
    summary="更新指定大模型通道配置",
)
async def put_llm_provider(
    provider_key: str,
    body: LlmProviderUpdateRequest,
    admin: dict[str, Any] = Depends(_admin_guard),
    db: AsyncSession = Depends(get_main_db),
) -> LlmProviderItem:
    actor = str(admin.get("name") or admin.get("username") or "管理员")
    return await update_llm_provider(db, provider_key=provider_key, body=body, actor=actor)


@router.delete("/llm-providers/{provider_key}", summary="删除自定义大模型通道实例")
async def remove_llm_provider(
    provider_key: str,
    _admin: dict[str, Any] = Depends(_admin_guard),
    db: AsyncSession = Depends(get_main_db),
) -> dict[str, bool]:
    await delete_llm_provider(db, provider_key=provider_key)
    return {"ok": True}


@router.post(
    "/llm-providers/{provider_key}/test",
    response_model=LlmProviderTestResponse,
    summary="测试对话/Embedding/Rerank/知识库/搜索通道连通性并持久化结果",
)
async def test_llm_provider(
    provider_key: str,
    body: LlmProviderTestRequest,
    _admin: dict[str, Any] = Depends(_admin_guard),
    db: AsyncSession = Depends(get_main_db),
) -> LlmProviderTestResponse:
    return await test_llm_provider_connection(
        db,
        provider_key=provider_key,
        base_url_override=body.base_url,
        model_override=body.default_model,
        api_key_override=body.api_key,
        protocol_override=body.protocol,
        service_type_override=body.service_type,
    )


@router.post(
    "/llm-providers/{provider_key}/set-default",
    response_model=LlmProviderItem,
    summary="设为同 service_type + data_zone 组内唯一默认通道（自动互斥取消旧默认）",
)
async def set_default_provider_route(
    provider_key: str,
    admin: dict[str, Any] = Depends(_admin_guard),
    db: AsyncSession = Depends(get_main_db),
) -> LlmProviderItem:
    actor = str(admin.get("name") or admin.get("username") or "管理员")
    return await set_default_llm_provider(db, provider_key=provider_key, actor=actor)


@router.get(
    "/routing-policy",
    response_model=RoutingPolicyResponse,
    summary="读取全局 AI 红区离线路由策略",
)
async def get_ai_routing_policy(
    _user: dict[str, Any] = Depends(get_current_user),
    db: AsyncSession = Depends(get_main_db),
) -> RoutingPolicyResponse:
    return await get_routing_policy(db)


@router.put(
    "/routing-policy",
    response_model=RoutingPolicyResponse,
    summary="更新全局 AI 红区离线路由策略（strict_block / fallback_green_live）",
)
async def put_ai_routing_policy(
    body: RoutingPolicyUpdateRequest,
    admin: dict[str, Any] = Depends(_admin_guard),
    db: AsyncSession = Depends(get_main_db),
) -> RoutingPolicyResponse:
    actor = str(admin.get("name") or admin.get("username") or "管理员")
    return await update_routing_policy(
        db,
        red_zone_offline_policy=body.red_zone_offline_policy,
        actor=actor,
    )


# ---------------------------------------------------------------------------
# 4. 统一受控模型代理网关（OpenAI + Anthropic 双协议，校验 PAT + llm:proxy）
# ---------------------------------------------------------------------------


@llm_proxy_router.get("/models", summary="OpenAI 兼容模型列表（校验 PAT + llm:proxy）")
async def proxy_get_models(
    request: Request,
    db: AsyncSession = Depends(get_main_db),
) -> dict[str, Any]:
    await authenticate_pat_user(db, request=request, required_scope="llm:proxy")
    return await list_proxy_models(db)


@llm_proxy_router.post(
    "/chat/completions",
    summary="OpenAI 兼容 Chat Completions 代理（PAT 鉴权 + 红区密级路由 + SSE 流式 + 审计）",
)
async def proxy_chat_completions(
    request: Request,
    payload: dict[str, Any] = Body(...),
    db: AsyncSession = Depends(get_main_db),
):
    user_ctx, _pat_meta = await authenticate_pat_user(db, request=request, required_scope="llm:proxy")
    is_stream, result = await proxy_openai_chat_completions(
        db,
        payload=payload,
        data_zone_header=request.headers.get("x-ironman-data-zone"),
        current_user=user_ctx,
    )
    if is_stream:
        assert not isinstance(result, dict)
        stream_iter: AsyncIterator[str] = result
        return StreamingResponse(
            stream_iter,
            media_type="text/event-stream",
            headers={
                "Cache-Control": "no-cache",
                "Connection": "keep-alive",
                "X-Accel-Buffering": "no",
            },
        )
    return JSONResponse(content=result)


@llm_proxy_router.post(
    "/messages",
    summary="Anthropic Messages 兼容代理（专供 Claude Code / Anthropic SDK，PAT 鉴权 + 红区路由 + 审计）",
)
async def proxy_messages(
    request: Request,
    payload: dict[str, Any] = Body(...),
    db: AsyncSession = Depends(get_main_db),
):
    user_ctx, _pat_meta = await authenticate_pat_user(db, request=request, required_scope="llm:proxy")
    is_stream, result = await proxy_anthropic_messages(
        db,
        payload=payload,
        data_zone_header=request.headers.get("x-ironman-data-zone"),
        current_user=user_ctx,
    )
    if is_stream:
        assert not isinstance(result, dict)
        stream_iter: AsyncIterator[str] = result
        return StreamingResponse(
            stream_iter,
            media_type="text/event-stream",
            headers={
                "Cache-Control": "no-cache",
                "Connection": "keep-alive",
                "X-Accel-Buffering": "no",
            },
        )
    return JSONResponse(content=result)
