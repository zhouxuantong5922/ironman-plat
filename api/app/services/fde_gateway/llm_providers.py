"""灵活可扩展多协议/多实例 LLM 模型通道管理服务（OpenAI 兼容 / Anthropic 原生 / Ollama 多节点）。

完全复用既有 sys_ai_provider_configs 表（通过 extra_json 存储 protocol / vendor_preset / available_models /
priority / extra_headers），无需新增 Alembic 迁移，同时 100% 向后兼容既有 ollama/deepseek/qwen 通道，
并支持管理员按需新增任意多个同类协议实例。
"""

from __future__ import annotations

import json
import time
from typing import Any

import httpx
from fastapi import HTTPException, status
from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import settings
from app.schemas.fde_gateway import (
    LlmProviderCreateRequest,
    LlmProviderItem,
    LlmProviderPreset,
    LlmProviderTestResponse,
    LlmProviderUpdateRequest,
    ProviderDataZone,
    ProviderProtocol,
)
from app.services.ai_hub_service import ensure_provider_configs, probe_ollama_models

BUILTIN_LLM_KEYS: frozenset[str] = frozenset({"ollama", "deepseek", "qwen"})
NON_LLM_SERVICE_KEYS: frozenset[str] = frozenset({"weknora"})

PROVIDER_PRESETS: tuple[LlmProviderPreset, ...] = (
    LlmProviderPreset(
        preset_key="openai",
        label="OpenAI 官方 / 兼容网关",
        protocol="openai_compatible",
        default_base_url="https://api.openai.com/v1",
        suggested_models=["gpt-4.1", "gpt-4.1-mini", "gpt-4o", "o3-mini"],
        default_data_zone="green_public",
        description="标准 OpenAI Chat Completions 协议，支持同时挂载多个官方/中转/区域端点。",
    ),
    LlmProviderPreset(
        preset_key="anthropic",
        label="Anthropic Claude（原生 Messages API）",
        protocol="anthropic",
        default_base_url="https://api.anthropic.com",
        suggested_models=[
            "claude-sonnet-4-5",
            "claude-opus-4-1",
            "claude-3-7-sonnet-latest",
            "claude-3-5-haiku-latest",
        ],
        default_data_zone="green_public",
        description="原生 Anthropic /v1/messages 协议（x-api-key + anthropic-version），适配 Claude Code 与 Claude 系列模型，可建多个实例。",
    ),
    LlmProviderPreset(
        preset_key="gemini_openai",
        label="Google Gemini（OpenAI 兼容端点）",
        protocol="openai_compatible",
        default_base_url="https://generativelanguage.googleapis.com/v1beta/openai",
        suggested_models=["gemini-2.5-pro", "gemini-2.5-flash"],
        default_data_zone="green_public",
        description="通过 Google Gemini OpenAI 兼容接口接入，直接纳入统一路由与审计。",
    ),
    LlmProviderPreset(
        preset_key="deepseek",
        label="DeepSeek API",
        protocol="openai_compatible",
        default_base_url="https://api.deepseek.com/v1",
        suggested_models=["deepseek-chat", "deepseek-reasoner"],
        default_data_zone="green_public",
        description="DeepSeek 官方或私有部署 OpenAI 兼容端点。",
    ),
    LlmProviderPreset(
        preset_key="qwen",
        label="通义千问（阿里云百炼 Bailian）",
        protocol="openai_compatible",
        default_base_url="https://dashscope.aliyuncs.com/compatible-mode/v1",
        suggested_models=["qwen-plus", "qwen-max", "qwen-turbo", "qwen3-coder-plus"],
        default_data_zone="green_public",
        description="阿里云百炼 OpenAI 兼容模式，支持多账号/多工作空间并存。",
    ),
    LlmProviderPreset(
        preset_key="ollama",
        label="内网 Ollama 节点（红区不出网）",
        protocol="ollama",
        default_base_url="http://127.0.0.1:11434",
        suggested_models=["qwen3:32b", "deepseek-r1:32b", "gpt-oss:20b"],
        default_data_zone="red_internal",
        description="可配置多台内网 GPU 服务器 Ollama 实例，承接红区涉密业务数据推理。",
    ),
    LlmProviderPreset(
        preset_key="vllm_internal",
        label="内网 vLLM / SGLang / LiteLLM（红区）",
        protocol="openai_compatible",
        default_base_url="http://127.0.0.1:8001/v1",
        suggested_models=["Qwen/Qwen3-32B", "deepseek-ai/DeepSeek-R1-Distill-Qwen-32B"],
        default_data_zone="red_internal",
        description="企业内网自建高性能 OpenAI 兼容推理集群，标记为红区可零出网处理核心财务/BOM 数据。",
    ),
    LlmProviderPreset(
        preset_key="openrouter",
        label="OpenRouter / 第三方聚合网关",
        protocol="openai_compatible",
        default_base_url="https://openrouter.ai/api/v1",
        suggested_models=["anthropic/claude-sonnet-4", "openai/gpt-4.1", "google/gemini-2.5-pro"],
        default_data_zone="green_public",
        description="通过 OpenRouter / OneAPI / NewAPI 等统一聚合网关按需扩展多模型。",
    ),
    LlmProviderPreset(
        preset_key="custom",
        label="自定义通道（Kimi / 智谱 / SiliconFlow / Azure 等）",
        protocol="openai_compatible",
        default_base_url="https://api.moonshot.cn/v1",
        suggested_models=["kimi-k2-0711-preview"],
        default_data_zone="green_public",
        description="任意符合 OpenAI 或 Anthropic 协议的外部/内网大模型服务，均支持自定义 Header 与多实例并存。",
    ),
)


def _mask_secret(raw: str) -> str:
    val = (raw or "").strip()
    if not val:
        return ""
    if len(val) <= 8:
        return "****"
    return f"{val[:4]}****{val[-4:]}"


def _parse_extra(raw: Any) -> dict[str, Any]:
    if isinstance(raw, dict):
        return dict(raw)
    if not raw:
        return {}
    try:
        parsed = json.loads(str(raw))
        return parsed if isinstance(parsed, dict) else {}
    except ValueError:
        return {}


def _infer_protocol(provider_key: str, extra: dict[str, Any]) -> ProviderProtocol:
    raw = str(extra.get("protocol") or "").strip().lower()
    if raw in ("openai_compatible", "anthropic", "ollama"):
        return raw  # type: ignore[return-value]
    if provider_key == "ollama" or provider_key.startswith("ollama"):
        return "ollama"
    if provider_key == "anthropic" or "claude" in provider_key or provider_key.startswith("anthropic"):
        return "anthropic"
    return "openai_compatible"


def _infer_data_zone(raw_zone: Any) -> ProviderDataZone:
    return "red_internal" if str(raw_zone or "").strip() == "red_internal" else "green_public"


def _resolve_api_key(provider_key: str, extra: dict[str, Any]) -> str:
    db_key = str(extra.get("api_key") or "").strip()
    if db_key:
        return db_key
    if provider_key == "deepseek":
        return settings.DEEPSEEK_API_KEY.strip()
    if provider_key == "qwen":
        return settings.QWEN_API_KEY.strip()
    return ""


def _extract_models(default_model: str, extra: dict[str, Any]) -> list[str]:
    raw_list = extra.get("available_models")
    models: list[str] = []
    if isinstance(raw_list, list):
        for m in raw_list:
            clean = str(m or "").strip()
            if clean and clean not in models:
                models.append(clean)
    dm = (default_model or "").strip()
    if dm and dm not in models:
        models.insert(0, dm)
    return models


def _serialize_provider(row: Any) -> LlmProviderItem:
    pkey = str(row["provider_key"])
    extra = _parse_extra(row.get("extra_json"))
    protocol = _infer_protocol(pkey, extra)
    eff_key = _resolve_api_key(pkey, extra)
    configured = bool(str(row.get("base_url") or "").strip()) if protocol == "ollama" else bool(eff_key)
    raw_headers = extra.get("extra_headers")
    headers = (
        {str(k): str(v) for k, v in raw_headers.items() if str(k).strip()}
        if isinstance(raw_headers, dict)
        else {}
    )
    priority_val = extra.get("priority")
    try:
        priority = int(priority_val) if priority_val is not None else (10 if pkey == "ollama" else 50)
    except (TypeError, ValueError):
        priority = 50

    return LlmProviderItem(
        provider_key=pkey,
        display_name=str(row["display_name"]),
        protocol=protocol,
        vendor_preset=str(extra.get("vendor_preset") or (pkey if pkey in BUILTIN_LLM_KEYS else "custom")),
        mode=str(row.get("mode") or "mock"),
        base_url=str(row.get("base_url") or ""),
        default_model=str(row.get("default_model") or ""),
        available_models=_extract_models(str(row.get("default_model") or ""), extra),
        data_zone=_infer_data_zone(row.get("data_zone")),
        priority=priority,
        extra_headers=headers,
        enabled=bool(row.get("enabled", True)),
        is_builtin=pkey in BUILTIN_LLM_KEYS,
        api_key_configured=configured,
        api_key_masked=_mask_secret(eff_key),
        updated_by=str(row.get("updated_by") or "system"),
        updated_at=row["updated_at"].isoformat() if row.get("updated_at") else None,
    )


async def load_all_llm_provider_records(db: AsyncSession) -> list[dict[str, Any]]:
    """供内部网关路由加载完整配置（含明文 api_key，绝不直接序列化返回前端）。"""
    await ensure_provider_configs(db)
    rows = (
        await db.execute(
            text(
                """
                SELECT provider_key, display_name, mode, base_url, default_model,
                       data_zone, enabled, extra_json, updated_by, updated_at
                FROM sys_ai_provider_configs
                WHERE provider_key <> 'weknora'
                ORDER BY provider_key ASC
                """
            )
        )
    ).mappings().all()

    records: list[dict[str, Any]] = []
    for r in rows:
        item = _serialize_provider(r)
        extra = _parse_extra(r.get("extra_json"))
        records.append(
            {
                "item": item,
                "api_key": _resolve_api_key(item.provider_key, extra),
                "extra": extra,
            }
        )
    records.sort(key=lambda x: (x["item"].priority, x["item"].provider_key))
    return records


async def list_llm_providers(db: AsyncSession) -> tuple[list[LlmProviderItem], list[LlmProviderPreset]]:
    records = await load_all_llm_provider_records(db)
    return [r["item"] for r in records], list(PROVIDER_PRESETS)


async def create_llm_provider(
    db: AsyncSession,
    *,
    body: LlmProviderCreateRequest,
    actor: str,
) -> LlmProviderItem:
    await ensure_provider_configs(db)
    if body.provider_key in NON_LLM_SERVICE_KEYS:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=f"保留服务键名不可用于 LLM 通道：{body.provider_key}",
        )
    exists = (
        await db.execute(
            text("SELECT provider_key FROM sys_ai_provider_configs WHERE provider_key = :k"),
            {"k": body.provider_key},
        )
    ).scalar_one_or_none()
    if exists:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail=f"模型通道标识 '{body.provider_key}' 已存在，请换用新标识以区分同类多实例（如 {body.provider_key}-2）",
        )

    models = [m.strip() for m in body.available_models if m.strip()]
    if body.default_model.strip() not in models:
        models.insert(0, body.default_model.strip())

    extra: dict[str, Any] = {
        "protocol": body.protocol,
        "vendor_preset": body.vendor_preset,
        "available_models": models,
        "priority": body.priority,
        "extra_headers": body.extra_headers,
    }
    if body.api_key and body.api_key.strip():
        extra["api_key"] = body.api_key.strip()

    await db.execute(
        text(
            """
            INSERT INTO sys_ai_provider_configs (
                provider_key, display_name, mode, base_url, default_model,
                data_zone, enabled, extra_json, updated_by, updated_at
            ) VALUES (
                :provider_key, :display_name, :mode, :base_url, :default_model,
                :data_zone, :enabled, :extra_json, :updated_by, NOW()
            )
            """
        ),
        {
            "provider_key": body.provider_key,
            "display_name": body.display_name.strip(),
            "mode": body.mode,
            "base_url": body.base_url.strip(),
            "default_model": body.default_model.strip(),
            "data_zone": body.data_zone,
            "enabled": body.enabled,
            "extra_json": json.dumps(extra, ensure_ascii=False),
            "updated_by": actor,
        },
    )
    await db.commit()
    row = (
        await db.execute(
            text("SELECT * FROM sys_ai_provider_configs WHERE provider_key = :k"),
            {"k": body.provider_key},
        )
    ).mappings().one()
    return _serialize_provider(row)


async def update_llm_provider(
    db: AsyncSession,
    *,
    provider_key: str,
    body: LlmProviderUpdateRequest,
    actor: str,
) -> LlmProviderItem:
    await ensure_provider_configs(db)
    row = (
        await db.execute(
            text("SELECT * FROM sys_ai_provider_configs WHERE provider_key = :k"),
            {"k": provider_key},
        )
    ).mappings().first()
    if row is None or provider_key in NON_LLM_SERVICE_KEYS:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=f"未找到模型通道：{provider_key}")

    extra = _parse_extra(row.get("extra_json"))
    payload = body.model_dump(exclude_none=True)
    sets = ["updated_by = :updated_by", "updated_at = NOW()"]
    params: dict[str, Any] = {"k": provider_key, "updated_by": actor}

    for col in ("display_name", "mode", "base_url", "default_model", "data_zone", "enabled"):
        if col in payload:
            val = payload[col].strip() if isinstance(payload[col], str) else payload[col]
            sets.append(f"{col} = :{col}")
            params[col] = val

    extra_changed = False
    for ek in ("protocol", "vendor_preset", "priority", "extra_headers"):
        if ek in payload:
            extra[ek] = payload[ek]
            extra_changed = True
    if "available_models" in payload:
        models = [str(m).strip() for m in payload["available_models"] if str(m).strip()]
        dm = str(params.get("default_model") or row.get("default_model") or "").strip()
        if dm and dm not in models:
            models.insert(0, dm)
        extra["available_models"] = models
        extra_changed = True
    if "api_key" in payload:
        new_key = str(payload["api_key"]).strip()
        if new_key:
            extra["api_key"] = new_key
        else:
            extra.pop("api_key", None)
        extra_changed = True

    if extra_changed:
        sets.append("extra_json = :extra_json")
        params["extra_json"] = json.dumps(extra, ensure_ascii=False)

    await db.execute(
        text(f"UPDATE sys_ai_provider_configs SET {', '.join(sets)} WHERE provider_key = :k"),
        params,
    )
    await db.commit()
    updated = (
        await db.execute(
            text("SELECT * FROM sys_ai_provider_configs WHERE provider_key = :k"),
            {"k": provider_key},
        )
    ).mappings().one()
    return _serialize_provider(updated)


async def delete_llm_provider(db: AsyncSession, *, provider_key: str) -> None:
    if provider_key in BUILTIN_LLM_KEYS or provider_key in NON_LLM_SERVICE_KEYS:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=f"内置基础通道 '{provider_key}' 不可删除（如需停用请关闭 enabled 开关）",
        )
    res = await db.execute(
        text("DELETE FROM sys_ai_provider_configs WHERE provider_key = :k"),
        {"k": provider_key},
    )
    if not res.rowcount:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=f"未找到模型通道：{provider_key}")
    await db.commit()


async def test_llm_provider_connection(
    db: AsyncSession,
    *,
    provider_key: str,
    base_url_override: str | None = None,
    model_override: str | None = None,
    api_key_override: str | None = None,
    protocol_override: ProviderProtocol | None = None,
) -> LlmProviderTestResponse:
    records = await load_all_llm_provider_records(db)
    rec = next((r for r in records if r["item"].provider_key == provider_key), None)
    if rec is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=f"未找到模型通道：{provider_key}")

    item: LlmProviderItem = rec["item"]
    protocol: ProviderProtocol = protocol_override or item.protocol
    base_url = (base_url_override or "").strip() or item.base_url.strip()
    model = (model_override or "").strip() or item.default_model.strip()
    api_key = (api_key_override or "").strip() or str(rec["api_key"] or "")
    extra_headers = dict(item.extra_headers)
    t0 = time.monotonic()

    if protocol == "ollama":
        online, models = await probe_ollama_models(base_url)
        latency_ms = int((time.monotonic() - t0) * 1000)
        if not online:
            return LlmProviderTestResponse(
                ok=False,
                provider_key=provider_key,
                protocol=protocol,
                model=model,
                latency_ms=latency_ms,
                message=f"无法连接 Ollama 节点（{base_url}/api/tags），请检查服务状态或网络连通性。",
            )
        return LlmProviderTestResponse(
            ok=True,
            provider_key=provider_key,
            protocol=protocol,
            model=model,
            latency_ms=latency_ms,
            message=f"Ollama 节点在线，探测到 {len(models)} 个可用模型。",
            reply_preview=", ".join(models[:6]),
            detected_models=models,
        )

    if not api_key and item.data_zone != "red_internal":
        return LlmProviderTestResponse(
            ok=False,
            provider_key=provider_key,
            protocol=protocol,
            model=model,
            latency_ms=0,
            message="未配置 API Key，请先填入密钥后再执行连通性测试。",
        )

    if protocol == "anthropic":
        base = base_url.rstrip("/")
        url = f"{base}/messages" if base.endswith("/v1") else f"{base}/v1/messages"
        headers = {
            "x-api-key": api_key,
            "anthropic-version": "2023-06-01",
            "content-type": "application/json",
            **extra_headers,
        }
        try:
            async with httpx.AsyncClient(trust_env=False, timeout=20.0) as client:
                resp = await client.post(
                    url,
                    headers=headers,
                    json={
                        "model": model,
                        "max_tokens": 16,
                        "messages": [{"role": "user", "content": "Reply with OK only."}],
                    },
                )
            latency_ms = int((time.monotonic() - t0) * 1000)
            if resp.status_code >= 400:
                return LlmProviderTestResponse(
                    ok=False,
                    provider_key=provider_key,
                    protocol=protocol,
                    model=model,
                    latency_ms=latency_ms,
                    message=f"Anthropic 上游返回 HTTP {resp.status_code}：{resp.text[:240]}",
                )
            data = resp.json()
            blocks = data.get("content") or []
            reply = "".join(
                str(b.get("text") or "") for b in blocks if isinstance(b, dict) and b.get("type") == "text"
            ).strip()
            return LlmProviderTestResponse(
                ok=True,
                provider_key=provider_key,
                protocol=protocol,
                model=model,
                latency_ms=latency_ms,
                message=f"Anthropic 通道连通成功！模型 {model} 响应正常（{latency_ms}ms）。",
                reply_preview=reply[:80],
            )
        except Exception as exc:  # noqa: BLE001
            return LlmProviderTestResponse(
                ok=False,
                provider_key=provider_key,
                protocol=protocol,
                model=model,
                latency_ms=int((time.monotonic() - t0) * 1000),
                message=f"Anthropic 请求异常：{exc}",
            )

    # openai_compatible
    url = f"{base_url.rstrip('/')}/chat/completions"
    headers = {"Content-Type": "application/json", **extra_headers}
    if api_key:
        headers["Authorization"] = f"Bearer {api_key}"
    try:
        async with httpx.AsyncClient(trust_env=False, timeout=20.0) as client:
            resp = await client.post(
                url,
                headers=headers,
                json={
                    "model": model,
                    "max_tokens": 16,
                    "temperature": 0,
                    "messages": [{"role": "user", "content": "请仅回复OK"}],
                },
            )
        latency_ms = int((time.monotonic() - t0) * 1000)
        if resp.status_code >= 400:
            return LlmProviderTestResponse(
                ok=False,
                provider_key=provider_key,
                protocol=protocol,
                model=model,
                latency_ms=latency_ms,
                message=f"OpenAI 兼容上游返回 HTTP {resp.status_code}：{resp.text[:240]}",
            )
        data = resp.json()
        reply = str(
            ((data.get("choices") or [{}])[0].get("message") or {}).get("content") or ""
        ).strip()
        return LlmProviderTestResponse(
            ok=True,
            provider_key=provider_key,
            protocol=protocol,
            model=model,
            latency_ms=latency_ms,
            message=f"OpenAI 兼容通道连通成功！模型 {model} 响应正常（{latency_ms}ms）。",
            reply_preview=reply[:80],
        )
    except Exception as exc:  # noqa: BLE001
        return LlmProviderTestResponse(
            ok=False,
            provider_key=provider_key,
            protocol=protocol,
            model=model,
            latency_ms=int((time.monotonic() - t0) * 1000),
            message=f"请求失败：{exc}",
        )
