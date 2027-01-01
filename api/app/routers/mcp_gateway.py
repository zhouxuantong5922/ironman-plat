"""统一只读 MCP 网关（POST /api/mcp，JSON-RPC 2.0 / Streamable HTTP）。

安全边界：
- 校验个人 PAT + mcp:read Scope，并注入 100% 一致的 current_user 行级 RBAC；
- 直接复用 api/app/services/ai_runtime/tool_registry.py，绝不开放任何写操作或裸表 SQL；
- 每次 tools/call 均写入 sys_ai_audit_logs 审计留痕。
"""

from __future__ import annotations

import json
import logging
import time
import uuid
from typing import Any

from fastapi import APIRouter, Body, Depends, HTTPException, Request
from fastapi.responses import JSONResponse
from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncSession

from app.db.database import get_main_db
from app.services.ai_runtime.tool_registry import (
    execute_semantic_tool,
    list_semantic_tools_for_user,
)
from app.services.fde_gateway.pat_service import authenticate_pat_user

logger = logging.getLogger(__name__)

router = APIRouter(tags=["mcp-gateway"])

MCP_PROTOCOL_VERSION = "2025-03-26"


def _jsonrpc_result(req_id: Any, result: dict[str, Any]) -> JSONResponse:
    return JSONResponse(
        content={
            "jsonrpc": "2.0",
            "id": req_id,
            "result": result,
        }
    )


def _jsonrpc_error(req_id: Any, code: int, message: str, *, status_code: int = 200) -> JSONResponse:
    return JSONResponse(
        status_code=status_code,
        content={
            "jsonrpc": "2.0",
            "id": req_id,
            "error": {"code": code, "message": message},
        },
    )


async def _audit_mcp_call(
    db: AsyncSession,
    *,
    user_ctx: dict[str, Any],
    tool_name: str,
    arguments: dict[str, Any],
    latency_ms: int,
    status_text: str,
    response_preview: str,
    error_message: str | None = None,
) -> None:
    try:
        await db.execute(
            text(
                """
                INSERT INTO sys_ai_audit_logs (
                    id, user_id, user_name, department_name, scene, data_zone,
                    provider_key, model_name, execution_mode, tools_used_json,
                    prompt_preview, response_preview, latency_ms, status, error_message
                ) VALUES (
                    :id, :user_id, :user_name, :department_name, 'mcp_readonly', 'red_internal',
                    'mcp_gateway', :tool_name, 'live', :tools_json,
                    :prompt_preview, :response_preview, :latency_ms, :status, :error_message
                )
                """
            ),
            {
                "id": f"mcp-{uuid.uuid4().hex[:16]}",
                "user_id": str(user_ctx.get("id") or "anonymous")[:80],
                "user_name": str(user_ctx.get("name") or user_ctx.get("username") or "用户")[:80],
                "department_name": str(user_ctx.get("dept_name") or "")[:80],
                "tool_name": tool_name[:120],
                "tools_json": json.dumps([tool_name], ensure_ascii=False),
                "prompt_preview": json.dumps(arguments, ensure_ascii=False)[:400],
                "response_preview": response_preview[:400],
                "latency_ms": max(0, int(latency_ms)),
                "status": status_text[:24],
                "error_message": error_message[:500] if error_message else None,
            },
        )
        await db.commit()
    except Exception:
        logger.warning("写入 MCP 审计日志失败", exc_info=True)


@router.post("/api/mcp", summary="标准只读企业“文+数” MCP 网关（JSON-RPC 2.0）")
async def mcp_jsonrpc_endpoint(
    request: Request,
    payload: dict[str, Any] = Body(...),
    db: AsyncSession = Depends(get_main_db),
) -> JSONResponse:
    user_ctx, _pat_meta = await authenticate_pat_user(db, request=request, required_scope="mcp:read")

    req_id = payload.get("id")
    method = str(payload.get("method") or "").strip()
    params = payload.get("params") if isinstance(payload.get("params"), dict) else {}

    if payload.get("jsonrpc") != "2.0" or not method:
        return _jsonrpc_error(req_id, -32600, "Invalid Request: must be JSON-RPC 2.0 with method")

    if method == "initialize":
        return _jsonrpc_result(
            req_id,
            {
                "protocolVersion": MCP_PROTOCOL_VERSION,
                "capabilities": {
                    "tools": {"listChanged": False},
                },
                "serverInfo": {
                    "name": "ironman-platform-readonly-mcp",
                    "version": "1.0.0",
                },
            },
        )

    if method in ("notifications/initialized", "ping"):
        return _jsonrpc_result(req_id, {})

    if method == "tools/list":
        specs = list_semantic_tools_for_user(user_ctx)
        tools = [
            {
                "name": s.name,
                "description": s.description,
                "inputSchema": s.input_schema,
                "annotations": {
                    "readOnlyHint": True,
                    "destructiveHint": False,
                    "openWorldHint": False,
                },
            }
            for s in specs
        ]
        return _jsonrpc_result(req_id, {"tools": tools})

    if method == "tools/call":
        tool_name = str(params.get("name") or "").strip()
        arguments = params.get("arguments") if isinstance(params.get("arguments"), dict) else {}
        if not tool_name:
            return _jsonrpc_error(req_id, -32602, "Invalid params: missing tool name")

        t0 = time.monotonic()
        try:
            data = await execute_semantic_tool(
                db,
                tool_name=tool_name,
                arguments=arguments,
                current_user=user_ctx,
            )
            text_payload = json.dumps(data, ensure_ascii=False, indent=2)
            await _audit_mcp_call(
                db,
                user_ctx=user_ctx,
                tool_name=tool_name,
                arguments=arguments,
                latency_ms=int((time.monotonic() - t0) * 1000),
                status_text="ok",
                response_preview=text_payload,
            )
            return _jsonrpc_result(
                req_id,
                {
                    "content": [{"type": "text", "text": text_payload}],
                    "structuredContent": data,
                    "isError": False,
                },
            )
        except HTTPException as exc:
            await _audit_mcp_call(
                db,
                user_ctx=user_ctx,
                tool_name=tool_name,
                arguments=arguments,
                latency_ms=int((time.monotonic() - t0) * 1000),
                status_text="denied" if exc.status_code == 403 else "error",
                response_preview="",
                error_message=str(exc.detail),
            )
            return _jsonrpc_result(
                req_id,
                {
                    "content": [{"type": "text", "text": f"工具调用被拒绝或失败：{exc.detail}"}],
                    "isError": True,
                },
            )
        except Exception as exc:
            logger.exception("MCP tools/call 执行异常 tool=%s", tool_name)
            await _audit_mcp_call(
                db,
                user_ctx=user_ctx,
                tool_name=tool_name,
                arguments=arguments,
                latency_ms=int((time.monotonic() - t0) * 1000),
                status_text="error",
                response_preview="",
                error_message=str(exc),
            )
            return _jsonrpc_error(req_id, -32603, f"Internal error: {exc}")

    return _jsonrpc_error(req_id, -32601, f"Method not found: {method}")
