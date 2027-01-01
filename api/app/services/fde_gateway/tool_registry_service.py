"""FDE 外部单体与 CLI 工具注册表（lab_tool_registry）CRUD 与一键配置模板生成服务。"""

from __future__ import annotations

import json
import uuid
from datetime import UTC, datetime
from typing import Any

from fastapi import HTTPException, status
from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncSession

from app.schemas.fde_gateway import (
    LabToolCreateRequest,
    LabToolItem,
    LabToolUpdateRequest,
    ToolSetupSnippetResponse,
)


def _utc_now_naive() -> datetime:
    return datetime.now(UTC).replace(tzinfo=None)


def _iso(val: Any) -> str:
    if val is None:
        return ""
    if isinstance(val, datetime):
        return val.isoformat()
    return str(val)


def _parse_json_list(raw: Any) -> list[str]:
    if isinstance(raw, list):
        return [str(x) for x in raw]
    if isinstance(raw, str):
        try:
            parsed = json.loads(raw)
            if isinstance(parsed, list):
                return [str(x) for x in parsed]
        except ValueError:
            pass
    return []


def _parse_json_dict(raw: Any) -> dict[str, Any]:
    if isinstance(raw, dict):
        return dict(raw)
    if isinstance(raw, str):
        try:
            parsed = json.loads(raw)
            if isinstance(parsed, dict):
                return parsed
        except ValueError:
            pass
    return {}


def _serialize_tool(row: Any) -> LabToolItem:
    ttype = str(row.get("tool_type") or "web")
    return LabToolItem(
        id=str(row["id"]),
        tool_key=str(row["tool_key"]),
        name=str(row["name"]),
        description=str(row.get("description") or ""),
        tool_type="cli" if ttype == "cli" else "web",
        entry_url=str(row["entry_url"]) if row.get("entry_url") else None,
        oidc_client_id=str(row["oidc_client_id"]) if row.get("oidc_client_id") else None,
        allowed_departments=_parse_json_list(row.get("allowed_departments")),
        config_template=_parse_json_dict(row.get("config_template")),
        is_enabled=bool(row.get("is_enabled", True)),
        created_at=_iso(row.get("created_at")),
        updated_at=_iso(row.get("updated_at")),
    )


DEFAULT_FDE_TOOLS: tuple[dict[str, Any], ...] = (
    {
        "id": "fde-tool-claude-code",
        "tool_key": "claude-code",
        "name": "Claude Code CLI（Anthropic 协议直连 + 只读 MCP）",
        "description": "研发/工程 CLI 编码助手：通过平台 PAT 同时接入 Anthropic 兼容模型代理与只读企业文+数 MCP 网关，自动审计且红区防外泄。",
        "tool_type": "cli",
        "entry_url": None,
        "oidc_client_id": None,
        "allowed_departments": ["数字化部", "工程技术中心", "研发中心"],
        "config_template": {
            "client_kind": "claude-code",
            "recommended_protocol": "anthropic",
            "recommended_scopes": ["mcp:read", "llm:proxy"],
        },
        "is_enabled": True,
    },
    {
        "id": "fde-tool-cursor",
        "tool_key": "cursor",
        "name": "Cursor IDE（OpenAI 代理 + 只读 MCP）",
        "description": "AI IDE 受控接入：配置平台统一 OpenAI Base URL 与 MCP 端点，禁止在本地 IDE 直接填入公司主干模型 Key。",
        "tool_type": "cli",
        "entry_url": None,
        "oidc_client_id": None,
        "allowed_departments": ["数字化部", "工程技术中心", "研发中心"],
        "config_template": {
            "client_kind": "cursor",
            "recommended_protocol": "openai_compatible",
            "recommended_scopes": ["mcp:read", "llm:proxy"],
        },
        "is_enabled": True,
    },
    {
        "id": "fde-tool-pi",
        "tool_key": "pi",
        "name": "Pi 个人研发终端（OpenAI 兼容代理 + 只读 MCP）",
        "description": "将开发机个人 pi 终端收编为平台受控外设，通过个人 PAT 统一走平台模型路由与只读企业文+数语义层。",
        "tool_type": "cli",
        "entry_url": None,
        "oidc_client_id": None,
        "allowed_departments": ["数字化部"],
        "config_template": {
            "client_kind": "pi",
            "recommended_protocol": "openai_compatible",
            "recommended_scopes": ["mcp:read", "llm:proxy"],
        },
        "is_enabled": True,
    },
)


async def ensure_default_lab_tools(db: AsyncSession) -> None:
    now = _utc_now_naive()
    for item in DEFAULT_FDE_TOOLS:
        await db.execute(
            text(
                """
                INSERT INTO lab_tool_registry (
                    id, tool_key, name, description, tool_type,
                    entry_url, oidc_client_id, allowed_departments,
                    config_template, is_enabled, created_at, updated_at
                ) VALUES (
                    :id, :tool_key, :name, :description, :tool_type,
                    :entry_url, :oidc_client_id, CAST(:allowed_departments AS jsonb),
                    CAST(:config_template AS jsonb), :is_enabled, :now, :now
                )
                ON CONFLICT (tool_key) DO NOTHING
                """
            ),
            {
                **item,
                "allowed_departments": json.dumps(item["allowed_departments"], ensure_ascii=False),
                "config_template": json.dumps(item["config_template"], ensure_ascii=False),
                "now": now,
            },
        )
    await db.commit()


async def list_lab_tools(
    db: AsyncSession,
    *,
    current_user: dict[str, Any],
    include_disabled: bool = False,
) -> list[LabToolItem]:
    await ensure_default_lab_tools(db)
    is_admin = bool(current_user.get("is_admin")) or "it_admin" in {
        str(r).lower() for r in (current_user.get("roles") or []) + (current_user.get("effective_role_codes") or [])
    }
    where = "1=1" if (is_admin and include_disabled) else "is_enabled = true"
    rows = (
        await db.execute(
            text(
                f"""
                SELECT id, tool_key, name, description, tool_type, entry_url,
                       oidc_client_id, allowed_departments, config_template,
                       is_enabled, created_at, updated_at
                FROM lab_tool_registry
                WHERE {where}
                ORDER BY tool_type ASC, created_at ASC
                """
            )
        )
    ).mappings().all()

    user_dept = str(current_user.get("dept_name") or "").strip()
    user_path = str(current_user.get("dept_path") or "").strip()
    items: list[LabToolItem] = []
    for r in rows:
        item = _serialize_tool(r)
        if (
            not is_admin
            and item.allowed_departments
            and not any(
                d in user_dept or d in user_path or user_dept in d
                for d in item.allowed_departments
                if d
            )
        ):
            continue
        items.append(item)
    return items


async def create_lab_tool(
    db: AsyncSession,
    *,
    body: LabToolCreateRequest,
) -> LabToolItem:
    await ensure_default_lab_tools(db)
    dup = (
        await db.execute(
            text("SELECT id FROM lab_tool_registry WHERE tool_key = :tk"),
            {"tk": body.tool_key},
        )
    ).scalar_one_or_none()
    if dup:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail=f"tool_key '{body.tool_key}' 已存在",
        )

    tid = f"fde-tool-{uuid.uuid4().hex[:12]}"
    now = _utc_now_naive()
    await db.execute(
        text(
            """
            INSERT INTO lab_tool_registry (
                id, tool_key, name, description, tool_type,
                entry_url, oidc_client_id, allowed_departments,
                config_template, is_enabled, created_at, updated_at
            ) VALUES (
                :id, :tool_key, :name, :description, :tool_type,
                :entry_url, :oidc_client_id, CAST(:allowed_departments AS jsonb),
                CAST(:config_template AS jsonb), :is_enabled, :now, :now
            )
            """
        ),
        {
            "id": tid,
            "tool_key": body.tool_key,
            "name": body.name.strip(),
            "description": body.description.strip(),
            "tool_type": body.tool_type,
            "entry_url": body.entry_url.strip() if body.entry_url else None,
            "oidc_client_id": body.oidc_client_id.strip() if body.oidc_client_id else None,
            "allowed_departments": json.dumps(body.allowed_departments, ensure_ascii=False),
            "config_template": json.dumps(body.config_template, ensure_ascii=False),
            "is_enabled": body.is_enabled,
            "now": now,
        },
    )
    await db.commit()
    row = (
        await db.execute(text("SELECT * FROM lab_tool_registry WHERE id = :id"), {"id": tid})
    ).mappings().one()
    return _serialize_tool(row)


async def update_lab_tool(
    db: AsyncSession,
    *,
    tool_key: str,
    body: LabToolUpdateRequest,
) -> LabToolItem:
    row = (
        await db.execute(
            text("SELECT * FROM lab_tool_registry WHERE tool_key = :tk"),
            {"tk": tool_key},
        )
    ).mappings().first()
    if row is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=f"未找到 FDE 单体：{tool_key}")

    sets = ["updated_at = :now"]
    params: dict[str, Any] = {"tk": tool_key, "now": _utc_now_naive()}
    payload = body.model_dump(exclude_none=True)

    for col in ("name", "description", "tool_type", "entry_url", "oidc_client_id", "is_enabled"):
        if col in payload:
            sets.append(f"{col} = :{col}")
            params[col] = payload[col]
    if "allowed_departments" in payload:
        sets.append("allowed_departments = CAST(:allowed_departments AS jsonb)")
        params["allowed_departments"] = json.dumps(payload["allowed_departments"], ensure_ascii=False)
    if "config_template" in payload:
        sets.append("config_template = CAST(:config_template AS jsonb)")
        params["config_template"] = json.dumps(payload["config_template"], ensure_ascii=False)

    await db.execute(
        text(f"UPDATE lab_tool_registry SET {', '.join(sets)} WHERE tool_key = :tk"),
        params,
    )
    await db.commit()
    updated = (
        await db.execute(text("SELECT * FROM lab_tool_registry WHERE tool_key = :tk"), {"tk": tool_key})
    ).mappings().one()
    return _serialize_tool(updated)


async def delete_lab_tool(db: AsyncSession, *, tool_key: str) -> None:
    res = await db.execute(
        text("DELETE FROM lab_tool_registry WHERE tool_key = :tk"),
        {"tk": tool_key},
    )
    if not res.rowcount:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=f"未找到 FDE 单体：{tool_key}")
    await db.commit()


async def build_tool_setup_snippet(
    db: AsyncSession,
    *,
    tool_key: str,
    base_url: str,
) -> ToolSetupSnippetResponse:
    await ensure_default_lab_tools(db)
    row = (
        await db.execute(
            text("SELECT * FROM lab_tool_registry WHERE tool_key = :tk"),
            {"tk": tool_key},
        )
    ).mappings().first()
    if row is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=f"未找到 FDE 单体：{tool_key}")

    item = _serialize_tool(row)
    origin = base_url.rstrip("/")
    mcp_endpoint = f"{origin}/api/mcp"
    openai_base = f"{origin}/api/ai-hub/v1"
    anthropic_base = f"{origin}/api/ai-hub"

    mcp_config = {
        "mcpServers": {
            "ironman-platform": {
                "type": "http",
                "url": mcp_endpoint,
                "headers": {
                    "Authorization": "Bearer ${IRONMAN_PAT}",
                },
            }
        }
    }
    mcp_json = json.dumps(mcp_config, ensure_ascii=False, indent=2)

    client_kind = str(item.config_template.get("client_kind") or item.tool_key).lower()
    if client_kind == "claude-code":
        env_snippet = "\n".join(
            [
                "# 铁人平台受控代理（请将 YOUR_IRONMAN_PAT 替换为个人签发的 PAT）",
                "export IRONMAN_PAT='YOUR_IRONMAN_PAT'",
                f"export ANTHROPIC_BASE_URL='{anthropic_base}'",
                "export ANTHROPIC_API_KEY=\"$IRONMAN_PAT\"",
                "# 若需同时使用 OpenAI 兼容客户端：",
                f"export OPENAI_BASE_URL='{openai_base}'",
                "export OPENAI_API_KEY=\"$IRONMAN_PAT\"",
            ]
        )
        notes = [
            "将上方 mcp.json 写入项目根目录 .mcp.json 或 ~/.claude.json 的 mcpServers 中。",
            "Claude Code 通过 ANTHROPIC_BASE_URL 与 ANTHROPIC_API_KEY 自动走平台 /api/ai-hub/v1/messages 代理与红区密级路由。",
            "严禁在本地 .env 中直填公司主干 Anthropic / OpenAI / DeepSeek API Key。",
        ]
    elif client_kind == "cursor":
        env_snippet = "\n".join(
            [
                "# Cursor Settings -> Models -> Override OpenAI Base URL",
                f"OPENAI_BASE_URL={openai_base}",
                "OPENAI_API_KEY=YOUR_IRONMAN_PAT",
                "# MCP 配置文件路径：~/.cursor/mcp.json",
                f"IRONMAN_MCP_URL={mcp_endpoint}",
            ]
        )
        notes = [
            "在 Cursor 设置中开启 Override OpenAI Base URL，填入上方 OPENAI_BASE_URL 与个人 PAT。",
            "将上方 mcp.json 保存至 ~/.cursor/mcp.json 并重启 MCP 连接即可调用企业只读“文+数”工具。",
            "红区涉密提问请通过模型选择内网 Ollama / vLLM 通道或附加红区标识。",
        ]
    else:
        env_snippet = "\n".join(
            [
                "# 铁人平台统一 OpenAI / Anthropic 代理与只读 MCP 配置",
                "export IRONMAN_PAT='YOUR_IRONMAN_PAT'",
                f"export OPENAI_BASE_URL='{openai_base}'",
                "export OPENAI_API_KEY=\"$IRONMAN_PAT\"",
                f"export ANTHROPIC_BASE_URL='{anthropic_base}'",
                "export ANTHROPIC_API_KEY=\"$IRONMAN_PAT\"",
                f"export IRONMAN_MCP_URL='{mcp_endpoint}'",
            ]
        )
        notes = [
            "请先在右上角「个人受控令牌 (PAT)」签发包含 mcp:read 与 llm:proxy 权限的令牌。",
            "所有只读工具均自动继承您的钉钉组织与行级 RBAC 权限，工程源图 (.DWG/.SLDPRT) 禁下载。",
            "员工离职钉钉同步后，平台将自动吊销名下所有活跃 PAT。",
        ]

    return ToolSetupSnippetResponse(
        tool_key=item.tool_key,
        tool_name=item.name,
        tool_type=item.tool_type,
        base_url=origin,
        mcp_endpoint=mcp_endpoint,
        openai_base_url=openai_base,
        anthropic_base_url=anthropic_base,
        mcp_json=mcp_json,
        env_snippet=env_snippet,
        usage_notes=notes,
    )
