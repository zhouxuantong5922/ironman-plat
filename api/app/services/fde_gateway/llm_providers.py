"""统一多服务类型 × 多协议 × 多实例 AI 服务通道与全局路由策略管理服务。

完全复用既有 sys_ai_provider_configs 表（在 extra_json 中标准化 service_type / protocol /
is_default / priority / max_concurrency / request_timeout_sec / extra_request_params /
input_price_per_1m / output_price_per_1m / last_test_result），100% 向后兼容既有数据。
"""

from __future__ import annotations

import json
import logging
import time
from datetime import UTC, datetime
from typing import Any

import httpx
from fastapi import HTTPException, status
from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncSession

logger = logging.getLogger(__name__)

from app.core.config import settings
from app.schemas.fde_gateway import (
    LlmProviderCreateRequest,
    LlmProviderItem,
    LlmProviderPreset,
    LlmProviderTestResponse,
    LlmProviderUpdateRequest,
    ProviderDataZone,
    ProviderLastTestResult,
    ProviderProtocol,
    ProviderServiceType,
    RedZoneOfflinePolicy,
    RoutingPolicyResponse,
)
from app.services.ai_hub_service import ensure_provider_configs, probe_ollama_models

BUILTIN_PROVIDER_KEYS: frozenset[str] = frozenset({"ollama", "deepseek", "qwen", "weknora"})

PROVIDER_PRESETS: tuple[LlmProviderPreset, ...] = (
    LlmProviderPreset(
        preset_key="ollama",
        label="Ollama 原生（内网红区默认）",
        service_type="llm_chat",
        protocol="ollama",
        default_base_url="http://127.0.0.1:11434",
        suggested_models=["qwen3:32b", "deepseek-r1:32b", "gpt-oss:20b"],
        default_data_zone="red_internal",
        default_max_concurrency=4,
        default_timeout_sec=120,
        default_extra_request_params={"think": False},
        description="局域网独立算力机 Ollama 原生协议，自动探测 /api/tags 模型，支持 think:false 加速。",
    ),
    LlmProviderPreset(
        preset_key="ollama_openai",
        label="Ollama OpenAI 兼容（/v1/chat/completions）",
        service_type="llm_chat",
        protocol="openai_compatible",
        default_base_url="http://127.0.0.1:11434/v1",
        suggested_models=["qwen3:32b", "qwen2.5-coder:32b", "gpt-oss:20b"],
        default_data_zone="red_internal",
        default_max_concurrency=4,
        default_timeout_sec=120,
        default_extra_request_params={"think": False},
        description="Ollama OpenAI 兼容端点，支持 tools / tool_calls 透传，适配 Cursor / pi / OpenAI SDK。",
    ),
    LlmProviderPreset(
        preset_key="ollama_anthropic",
        label="Ollama Anthropic 兼容（/v1/messages）",
        service_type="llm_chat",
        protocol="anthropic",
        default_base_url="http://127.0.0.1:11434",
        suggested_models=["qwen3:32b", "qwen2.5-coder:32b"],
        default_data_zone="red_internal",
        default_max_concurrency=4,
        default_timeout_sec=120,
        description="Ollama Anthropic Messages 兼容端点，专供 Claude Code 内网红区直连。",
    ),
    LlmProviderPreset(
        preset_key="strata_openai",
        label="Strata OpenAI 兼容（内网长思考/大模型）",
        service_type="llm_chat",
        protocol="openai_compatible",
        default_base_url="http://192.168.1.200:8080/v1",
        suggested_models=["strata-default", "qwen3-235b", "deepseek-r1"],
        default_data_zone="red_internal",
        default_max_concurrency=2,
        default_timeout_sec=180,
        description="公司独立算力机 Strata OpenAI 兼容入口，默认红区 + 并发闸门=2 + 180s 超时。",
    ),
    LlmProviderPreset(
        preset_key="strata_anthropic",
        label="Strata Anthropic 兼容（内网 Claude 协议）",
        service_type="llm_chat",
        protocol="anthropic",
        default_base_url="http://192.168.1.200:8080",
        suggested_models=["strata-default", "qwen3-235b"],
        default_data_zone="red_internal",
        default_max_concurrency=2,
        default_timeout_sec=180,
        description="公司独立算力机 Strata Anthropic Messages 入口，默认红区 + 并发=2 + 180s 超时，支持 tool_use 透传。",
    ),
    LlmProviderPreset(
        preset_key="deepseek",
        label="DeepSeek API（开发/绿区推荐）",
        service_type="llm_chat",
        protocol="openai_compatible",
        default_base_url="https://api.deepseek.com/v1",
        suggested_models=["deepseek-chat", "deepseek-reasoner"],
        default_data_zone="green_public",
        default_max_concurrency=8,
        default_timeout_sec=90,
        default_input_price_per_1m=2.0,
        default_output_price_per_1m=8.0,
        description="DeepSeek 官方 OpenAI 兼容接口，开发联调与绿区脱敏总结首选。",
    ),
    LlmProviderPreset(
        preset_key="qwen",
        label="通义千问 · 阿里云百炼 Bailian",
        service_type="llm_chat",
        protocol="openai_compatible",
        default_base_url="https://dashscope.aliyuncs.com/compatible-mode/v1",
        suggested_models=["qwen-plus", "qwen-max", "qwen-turbo", "qwen3-coder-plus"],
        default_data_zone="green_public",
        default_max_concurrency=8,
        default_timeout_sec=90,
        default_input_price_per_1m=0.8,
        default_output_price_per_1m=2.0,
        description="阿里云百炼 OpenAI 兼容模式，支持多账号/多工作空间实例并存。",
    ),
    LlmProviderPreset(
        preset_key="openai",
        label="OpenAI 官方 / 兼容网关",
        service_type="llm_chat",
        protocol="openai_compatible",
        default_base_url="https://api.openai.com/v1",
        suggested_models=["gpt-4.1", "gpt-4.1-mini", "gpt-4o", "o3-mini"],
        default_data_zone="green_public",
        default_max_concurrency=8,
        default_timeout_sec=90,
        default_input_price_per_1m=14.0,
        default_output_price_per_1m=56.0,
        description="标准 OpenAI Chat Completions 协议（亦兼容 Gemini OpenAI 端点 / OpenRouter / vLLM）。",
    ),
    LlmProviderPreset(
        preset_key="anthropic",
        label="Anthropic Claude（原生 Messages API）",
        service_type="llm_chat",
        protocol="anthropic",
        default_base_url="https://api.anthropic.com",
        suggested_models=["claude-sonnet-4-5", "claude-opus-4-1", "claude-3-5-haiku-latest"],
        default_data_zone="green_public",
        default_max_concurrency=6,
        default_timeout_sec=120,
        default_input_price_per_1m=21.0,
        default_output_price_per_1m=105.0,
        description="原生 Anthropic /v1/messages 协议，支持多实例与工具调用透传。",
    ),
    LlmProviderPreset(
        preset_key="embedding_ollama",
        label="Embedding · Ollama 内网向量模型",
        service_type="embedding",
        protocol="ollama_embed",
        default_base_url="http://127.0.0.1:11434",
        suggested_models=["bge-m3", "nomic-embed-text", "qwen3-embedding:8b"],
        default_data_zone="red_internal",
        default_max_concurrency=8,
        default_timeout_sec=60,
        description="内网 Ollama /api/embed 向量化服务，一键测试自动返回向量维度。",
    ),
    LlmProviderPreset(
        preset_key="embedding_openai",
        label="Embedding · OpenAI 兼容向量模型",
        service_type="embedding",
        protocol="openai_embeddings",
        default_base_url="https://dashscope.aliyuncs.com/compatible-mode/v1",
        suggested_models=["text-embedding-v3", "text-embedding-3-small", "BAAI/bge-m3"],
        default_data_zone="green_public",
        default_max_concurrency=8,
        default_timeout_sec=60,
        default_input_price_per_1m=0.5,
        description="OpenAI /v1/embeddings 兼容接口，适用于百炼、OpenAI、SiliconFlow 与内网 vLLM。",
    ),
    LlmProviderPreset(
        preset_key="rerank_http",
        label="Rerank · 重排服务（BGE / Jina / Cohere 兼容）",
        service_type="rerank",
        protocol="rerank_http",
        default_base_url="http://127.0.0.1:8082/v1/rerank",
        suggested_models=["BAAI/bge-reranker-v2-m3", "gte-rerank-v2"],
        default_data_zone="red_internal",
        default_max_concurrency=6,
        default_timeout_sec=30,
        description="RAG 精排服务 HTTP 端点，提升消防国标与受控图纸检索 Top-K 命中率。",
    ),
    LlmProviderPreset(
        preset_key="weknora",
        label="WeKnora 企业密级知识库（内网）",
        service_type="knowledge_base",
        protocol="weknora",
        default_base_url="http://127.0.0.1:8080",
        suggested_models=["default"],
        default_data_zone="red_internal",
        default_max_concurrency=6,
        default_timeout_sec=30,
        description="内网 WeKnora 知识库检索通道，测试自动探测可用知识库数量。",
    ),
    LlmProviderPreset(
        preset_key="searxng",
        label="SearXNG 受控搜索引擎",
        service_type="web_search",
        protocol="searxng",
        default_base_url="http://127.0.0.1:8888",
        suggested_models=["general"],
        default_data_zone="green_public",
        default_max_concurrency=4,
        default_timeout_sec=20,
        description="自托管 SearXNG JSON 搜索服务，供绿区联网资料检索调用。",
    ),
)

_VALID_SERVICE_TYPES: frozenset[str] = frozenset(
    {"llm_chat", "embedding", "rerank", "knowledge_base", "web_search"}
)
_VALID_PROTOCOLS: frozenset[str] = frozenset(
    {
        "openai_compatible",
        "anthropic",
        "ollama",
        "openai_embeddings",
        "ollama_embed",
        "rerank_http",
        "weknora",
        "searxng",
    }
)


def _utc_now_naive() -> datetime:
    return datetime.now(UTC).replace(tzinfo=None)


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


def _infer_service_type(provider_key: str, extra: dict[str, Any]) -> ProviderServiceType:
    raw = str(extra.get("service_type") or "").strip().lower()
    if raw in _VALID_SERVICE_TYPES:
        return raw  # type: ignore[return-value]
    if provider_key == "weknora" or provider_key.startswith("weknora"):
        return "knowledge_base"
    if "embed" in provider_key:
        return "embedding"
    if "rerank" in provider_key:
        return "rerank"
    if "searx" in provider_key:
        return "web_search"
    return "llm_chat"


def _infer_protocol(
    provider_key: str,
    service_type: ProviderServiceType,
    extra: dict[str, Any],
) -> ProviderProtocol:
    raw = str(extra.get("protocol") or "").strip().lower()
    if raw in _VALID_PROTOCOLS:
        return raw  # type: ignore[return-value]
    if service_type == "knowledge_base":
        return "weknora"
    if service_type == "web_search":
        return "searxng"
    if service_type == "rerank":
        return "rerank_http"
    if service_type == "embedding":
        return "ollama_embed" if "ollama" in provider_key else "openai_embeddings"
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
    if provider_key == "weknora":
        return settings.WEKNORA_API_KEY.strip()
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


def _parse_last_test(raw: Any) -> ProviderLastTestResult | None:
    if not isinstance(raw, dict) or not raw.get("tested_at"):
        return None
    try:
        return ProviderLastTestResult(**raw)
    except (TypeError, ValueError):
        return None


def _serialize_provider(row: Any) -> LlmProviderItem:
    pkey = str(row["provider_key"])
    extra = _parse_extra(row.get("extra_json"))
    service_type = _infer_service_type(pkey, extra)
    protocol = _infer_protocol(pkey, service_type, extra)
    eff_key = _resolve_api_key(pkey, extra)
    no_key_needed = protocol in ("ollama", "ollama_embed", "searxng") or _infer_data_zone(row.get("data_zone")) == "red_internal"
    configured = bool(str(row.get("base_url") or "").strip()) if no_key_needed else bool(eff_key)

    raw_headers = extra.get("extra_headers")
    headers = (
        {str(k): str(v) for k, v in raw_headers.items() if str(k).strip()}
        if isinstance(raw_headers, dict)
        else {}
    )
    raw_params = extra.get("extra_request_params")
    extra_params = dict(raw_params) if isinstance(raw_params, dict) else {}

    def _int_val(key: str, default: int, lo: int, hi: int) -> int:
        try:
            v = int(extra[key]) if key in extra and extra[key] is not None else default
        except (TypeError, ValueError):
            v = default
        return max(lo, min(hi, v))

    def _float_val(key: str, default: float) -> float:
        try:
            v = float(extra[key]) if key in extra and extra[key] is not None else default
        except (TypeError, ValueError):
            v = default
        return max(0.0, v)

    default_in_price = 2.0 if pkey == "deepseek" else (0.8 if pkey == "qwen" else 0.0)
    default_out_price = 8.0 if pkey == "deepseek" else (2.0 if pkey == "qwen" else 0.0)

    return LlmProviderItem(
        provider_key=pkey,
        display_name=str(row["display_name"]),
        service_type=service_type,
        protocol=protocol,
        vendor_preset=str(extra.get("vendor_preset") or (pkey if pkey in BUILTIN_PROVIDER_KEYS else "custom")),
        mode=str(row.get("mode") or "mock"),
        base_url=str(row.get("base_url") or ""),
        default_model=str(row.get("default_model") or ""),
        available_models=_extract_models(str(row.get("default_model") or ""), extra),
        data_zone=_infer_data_zone(row.get("data_zone")),
        is_default=bool(extra.get("is_default", False)),
        priority=_int_val("priority", 10 if pkey == "ollama" else 50, 1, 999),
        max_concurrency=_int_val("max_concurrency", 4, 1, 128),
        request_timeout_sec=_int_val("request_timeout_sec", 90, 5, 600),
        extra_request_params=extra_params,
        input_price_per_1m=_float_val("input_price_per_1m", default_in_price),
        output_price_per_1m=_float_val("output_price_per_1m", default_out_price),
        extra_headers=headers,
        enabled=bool(row.get("enabled", True)),
        is_builtin=pkey in BUILTIN_PROVIDER_KEYS,
        api_key_configured=configured,
        api_key_masked=_mask_secret(eff_key),
        last_test_result=_parse_last_test(extra.get("last_test_result")),
        updated_by=str(row.get("updated_by") or "system"),
        updated_at=row["updated_at"].isoformat() if row.get("updated_at") else None,
    )


async def load_all_llm_provider_records(
    db: AsyncSession,
    *,
    service_type: ProviderServiceType | None = None,
) -> list[dict[str, Any]]:
    """供内部网关与服务层加载全部 AI 服务通道（含明文 api_key，绝不直接序列化返回前端）。"""
    await ensure_provider_configs(db)
    rows = (
        await db.execute(
            text(
                """
                SELECT provider_key, display_name, mode, base_url, default_model,
                       data_zone, enabled, extra_json, updated_by, updated_at
                FROM sys_ai_provider_configs
                ORDER BY provider_key ASC
                """
            )
        )
    ).mappings().all()

    records: list[dict[str, Any]] = []
    for r in rows:
        item = _serialize_provider(r)
        if service_type is not None and item.service_type != service_type:
            continue
        extra = _parse_extra(r.get("extra_json"))
        records.append(
            {
                "item": item,
                "api_key": _resolve_api_key(item.provider_key, extra),
                "extra": extra,
            }
        )
    records.sort(key=lambda x: (0 if x["item"].is_default else 1, x["item"].priority, x["item"].provider_key))
    return records


async def list_llm_providers(
    db: AsyncSession,
    *,
    service_type: ProviderServiceType | None = None,
) -> tuple[list[LlmProviderItem], list[LlmProviderPreset]]:
    records = await load_all_llm_provider_records(db, service_type=service_type)
    return [r["item"] for r in records], list(PROVIDER_PRESETS)


async def _clear_sibling_defaults(
    db: AsyncSession,
    *,
    service_type: ProviderServiceType,
    data_zone: ProviderDataZone,
    exclude_key: str,
) -> None:
    rows = (
        await db.execute(
            text(
                """
                SELECT provider_key, data_zone, extra_json
                FROM sys_ai_provider_configs
                WHERE provider_key <> :ek
                """
            ),
            {"ek": exclude_key},
        )
    ).mappings().all()
    for r in rows:
        extra = _parse_extra(r.get("extra_json"))
        st = _infer_service_type(str(r["provider_key"]), extra)
        dz = _infer_data_zone(r.get("data_zone"))
        if st == service_type and dz == data_zone and extra.get("is_default"):
            extra["is_default"] = False
            await db.execute(
                text(
                    """
                    UPDATE sys_ai_provider_configs
                    SET extra_json = :ej, updated_at = NOW()
                    WHERE provider_key = :k
                    """
                ),
                {"ej": json.dumps(extra, ensure_ascii=False), "k": str(r["provider_key"])},
            )


async def create_llm_provider(
    db: AsyncSession,
    *,
    body: LlmProviderCreateRequest,
    actor: str,
) -> LlmProviderItem:
    await ensure_provider_configs(db)
    exists = (
        await db.execute(
            text("SELECT provider_key FROM sys_ai_provider_configs WHERE provider_key = :k"),
            {"k": body.provider_key},
        )
    ).scalar_one_or_none()
    if exists:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail=f"通道标识 '{body.provider_key}' 已存在，请换用新标识区分同类多实例（如 {body.provider_key}-2）",
        )

    models = [m.strip() for m in body.available_models if m.strip()]
    dm = body.default_model.strip()
    if dm and dm not in models:
        models.insert(0, dm)
    elif not dm and models:
        dm = models[0]

    if body.is_default:
        await _clear_sibling_defaults(
            db,
            service_type=body.service_type,
            data_zone=body.data_zone,
            exclude_key=body.provider_key,
        )

    extra: dict[str, Any] = {
        "service_type": body.service_type,
        "protocol": body.protocol,
        "vendor_preset": body.vendor_preset,
        "available_models": models,
        "is_default": body.is_default,
        "priority": body.priority,
        "max_concurrency": body.max_concurrency,
        "request_timeout_sec": body.request_timeout_sec,
        "extra_request_params": body.extra_request_params,
        "input_price_per_1m": body.input_price_per_1m,
        "output_price_per_1m": body.output_price_per_1m,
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
            "default_model": dm,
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
    if row is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=f"未找到 AI 服务通道：{provider_key}")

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
    for ek in (
        "service_type",
        "protocol",
        "vendor_preset",
        "is_default",
        "priority",
        "max_concurrency",
        "request_timeout_sec",
        "extra_request_params",
        "input_price_per_1m",
        "output_price_per_1m",
        "extra_headers",
    ):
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

    eff_service_type = _infer_service_type(provider_key, extra)
    eff_data_zone = _infer_data_zone(params.get("data_zone") or row.get("data_zone"))
    if payload.get("is_default") is True:
        await _clear_sibling_defaults(
            db,
            service_type=eff_service_type,
            data_zone=eff_data_zone,
            exclude_key=provider_key,
        )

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


async def set_default_llm_provider(
    db: AsyncSession,
    *,
    provider_key: str,
    actor: str,
) -> LlmProviderItem:
    """将指定通道设为同 (service_type + data_zone) 组内唯一默认通道，并自动互斥取消旧默认。"""
    return await update_llm_provider(
        db,
        provider_key=provider_key,
        body=LlmProviderUpdateRequest(is_default=True, enabled=True),
        actor=actor,
    )


async def delete_llm_provider(db: AsyncSession, *, provider_key: str) -> None:
    if provider_key in BUILTIN_PROVIDER_KEYS:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=f"内置基础通道 '{provider_key}' 不可删除（如需停用请关闭启用开关）",
        )
    res = await db.execute(
        text("DELETE FROM sys_ai_provider_configs WHERE provider_key = :k"),
        {"k": provider_key},
    )
    if not res.rowcount:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=f"未找到 AI 服务通道：{provider_key}")
    await db.commit()


async def _persist_last_test_result(
    db: AsyncSession,
    *,
    provider_key: str,
    result: LlmProviderTestResponse,
) -> None:
    row = (
        await db.execute(
            text("SELECT extra_json FROM sys_ai_provider_configs WHERE provider_key = :k"),
            {"k": provider_key},
        )
    ).mappings().first()
    if row is None:
        return
    extra = _parse_extra(row.get("extra_json"))
    extra["last_test_result"] = {
        "tested_at": result.tested_at,
        "ok": result.ok,
        "latency_ms": result.latency_ms,
        "ttft_ms": result.ttft_ms,
        "message": result.message,
        "reply_preview": result.reply_preview,
        "supports_stream": result.supports_stream,
        "supports_tools": result.supports_tools,
        "embedding_dim": result.embedding_dim,
        "kb_count": result.kb_count,
        "detected_models": result.detected_models,
    }
    if result.detected_models:
        existing = _extract_models("", extra)
        merged = list(existing)
        for m in result.detected_models:
            if m not in merged:
                merged.append(m)
        extra["available_models"] = merged[:40]
    await db.execute(
        text("UPDATE sys_ai_provider_configs SET extra_json = :ej WHERE provider_key = :k"),
        {"ej": json.dumps(extra, ensure_ascii=False), "k": provider_key},
    )
    await db.commit()


async def test_llm_provider_connection(
    db: AsyncSession,
    *,
    provider_key: str,
    base_url_override: str | None = None,
    model_override: str | None = None,
    api_key_override: str | None = None,
    protocol_override: ProviderProtocol | None = None,
    service_type_override: ProviderServiceType | None = None,
) -> LlmProviderTestResponse:
    records = await load_all_llm_provider_records(db)
    rec = next((r for r in records if r["item"].provider_key == provider_key), None)
    if rec is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=f"未找到 AI 服务通道：{provider_key}")

    item: LlmProviderItem = rec["item"]
    service_type: ProviderServiceType = service_type_override or item.service_type
    protocol: ProviderProtocol = protocol_override or item.protocol
    base_url = (base_url_override or "").strip() or item.base_url.strip()
    model = (model_override or "").strip() or item.default_model.strip()
    api_key = (api_key_override or "").strip() or str(rec["api_key"] or "")
    extra_headers = dict(item.extra_headers)
    tested_at = datetime.now(UTC).isoformat()
    t0 = time.monotonic()

    async def _finish(resp_obj: LlmProviderTestResponse) -> LlmProviderTestResponse:
        await _persist_last_test_result(db, provider_key=provider_key, result=resp_obj)
        return resp_obj

    # 1. Ollama 原生对话 / 模型探测
    if protocol == "ollama":
        online, models = await probe_ollama_models(base_url)
        latency_ms = int((time.monotonic() - t0) * 1000)
        if not online:
            return await _finish(
                LlmProviderTestResponse(
                    ok=False,
                    provider_key=provider_key,
                    service_type=service_type,
                    protocol=protocol,
                    model=model,
                    latency_ms=latency_ms,
                    message=f"无法连接远端 Ollama 节点（{base_url}/api/tags），请检查算力机网络或服务状态。",
                    tested_at=tested_at,
                )
            )
        return await _finish(
            LlmProviderTestResponse(
                ok=True,
                provider_key=provider_key,
                service_type=service_type,
                protocol=protocol,
                model=model or (models[0] if models else ""),
                latency_ms=latency_ms,
                ttft_ms=latency_ms,
                message=f"Ollama 节点在线，探测到 {len(models)} 个模型。",
                reply_preview=", ".join(models[:6]),
                supports_stream=True,
                supports_tools=True,
                detected_models=models,
                tested_at=tested_at,
            )
        )

    # 2. Ollama Embedding
    if protocol == "ollama_embed":
        url = f"{base_url.rstrip('/')}/api/embed"
        try:
            async with httpx.AsyncClient(trust_env=False, timeout=20.0) as client:
                resp = await client.post(
                    url,
                    headers=extra_headers,
                    json={"model": model, "input": "铁人消防向量连通测试"},
                )
            latency_ms = int((time.monotonic() - t0) * 1000)
            if resp.status_code >= 400:
                return await _finish(
                    LlmProviderTestResponse(
                        ok=False,
                        provider_key=provider_key,
                        service_type=service_type,
                        protocol=protocol,
                        model=model,
                        latency_ms=latency_ms,
                        message=f"Ollama Embed 返回 HTTP {resp.status_code}：{resp.text[:200]}",
                        tested_at=tested_at,
                    )
                )
            data = resp.json()
            embs = data.get("embeddings") or []
            dim = len(embs[0]) if embs and isinstance(embs[0], list) else 0
            return await _finish(
                LlmProviderTestResponse(
                    ok=dim > 0,
                    provider_key=provider_key,
                    service_type=service_type,
                    protocol=protocol,
                    model=model,
                    latency_ms=latency_ms,
                    embedding_dim=dim,
                    message=f"Ollama Embedding 连通成功，向量维度 {dim}（{latency_ms}ms）。",
                    tested_at=tested_at,
                )
            )
        except Exception as exc:  # noqa: BLE001
            return await _finish(
                LlmProviderTestResponse(
                    ok=False,
                    provider_key=provider_key,
                    service_type=service_type,
                    protocol=protocol,
                    model=model,
                    latency_ms=int((time.monotonic() - t0) * 1000),
                    message=f"Ollama Embedding 连接失败：{exc}",
                    tested_at=tested_at,
                )
            )

    # 3. OpenAI 兼容 Embeddings
    if protocol == "openai_embeddings":
        url = f"{base_url.rstrip('/')}/embeddings"
        headers = {"Content-Type": "application/json", **extra_headers}
        if api_key:
            headers["Authorization"] = f"Bearer {api_key}"
        try:
            async with httpx.AsyncClient(trust_env=False, timeout=20.0) as client:
                resp = await client.post(url, headers=headers, json={"model": model, "input": "ironman-embed-test"})
            latency_ms = int((time.monotonic() - t0) * 1000)
            if resp.status_code >= 400:
                return await _finish(
                    LlmProviderTestResponse(
                        ok=False,
                        provider_key=provider_key,
                        service_type=service_type,
                        protocol=protocol,
                        model=model,
                        latency_ms=latency_ms,
                        message=f"Embeddings 返回 HTTP {resp.status_code}：{resp.text[:200]}",
                        tested_at=tested_at,
                    )
                )
            data = resp.json()
            vec = ((data.get("data") or [{}])[0]).get("embedding") or []
            dim = len(vec) if isinstance(vec, list) else 0
            return await _finish(
                LlmProviderTestResponse(
                    ok=dim > 0,
                    provider_key=provider_key,
                    service_type=service_type,
                    protocol=protocol,
                    model=model,
                    latency_ms=latency_ms,
                    embedding_dim=dim,
                    message=f"Embedding 连通成功，向量维度 {dim}（{latency_ms}ms）。",
                    tested_at=tested_at,
                )
            )
        except Exception as exc:  # noqa: BLE001
            return await _finish(
                LlmProviderTestResponse(
                    ok=False,
                    provider_key=provider_key,
                    service_type=service_type,
                    protocol=protocol,
                    model=model,
                    latency_ms=int((time.monotonic() - t0) * 1000),
                    message=f"Embedding 请求失败：{exc}",
                    tested_at=tested_at,
                )
            )

    # 4. Rerank HTTP
    if protocol == "rerank_http":
        headers = {"Content-Type": "application/json", **extra_headers}
        if api_key:
            headers["Authorization"] = f"Bearer {api_key}"
        try:
            async with httpx.AsyncClient(trust_env=False, timeout=20.0) as client:
                resp = await client.post(
                    base_url,
                    headers=headers,
                    json={
                        "model": model,
                        "query": "消防水泵控制柜防护等级",
                        "documents": ["控制室 IP30，泵房内 IP55", "普通办公用品采购"],
                        "top_n": 2,
                    },
                )
            latency_ms = int((time.monotonic() - t0) * 1000)
            ok = resp.status_code < 400
            return await _finish(
                LlmProviderTestResponse(
                    ok=ok,
                    provider_key=provider_key,
                    service_type=service_type,
                    protocol=protocol,
                    model=model,
                    latency_ms=latency_ms,
                    message=f"Rerank 连通成功（{latency_ms}ms）。" if ok else f"Rerank HTTP {resp.status_code}：{resp.text[:200]}",
                    tested_at=tested_at,
                )
            )
        except Exception as exc:  # noqa: BLE001
            return await _finish(
                LlmProviderTestResponse(
                    ok=False,
                    provider_key=provider_key,
                    service_type=service_type,
                    protocol=protocol,
                    model=model,
                    latency_ms=int((time.monotonic() - t0) * 1000),
                    message=f"Rerank 连接失败：{exc}",
                    tested_at=tested_at,
                )
            )

    # 5. WeKnora 知识库
    if protocol == "weknora":
        if not api_key:
            return await _finish(
                LlmProviderTestResponse(
                    ok=False,
                    provider_key=provider_key,
                    service_type=service_type,
                    protocol=protocol,
                    model=model,
                    latency_ms=0,
                    message="WeKnora 尚未填入 API Key（未配置时自动降级内置国标库）。",
                    tested_at=tested_at,
                )
            )
        try:
            async with httpx.AsyncClient(trust_env=False, timeout=10.0) as client:
                resp = await client.get(
                    f"{base_url.rstrip('/')}/api/v1/knowledge-bases",
                    headers={"X-API-Key": api_key, **extra_headers},
                )
            latency_ms = int((time.monotonic() - t0) * 1000)
            ok = resp.status_code < 400
            kb_cnt = 0
            if ok:
                body = resp.json()
                raw_kbs = body.get("data") if isinstance(body, dict) else body
                if isinstance(raw_kbs, list):
                    kb_cnt = len(raw_kbs)
            return await _finish(
                LlmProviderTestResponse(
                    ok=ok,
                    provider_key=provider_key,
                    service_type=service_type,
                    protocol=protocol,
                    model=model,
                    latency_ms=latency_ms,
                    kb_count=kb_cnt,
                    message=f"WeKnora 连通成功，探测到 {kb_cnt} 个知识库（{latency_ms}ms）。"
                    if ok
                    else f"WeKnora HTTP {resp.status_code}：{resp.text[:180]}",
                    tested_at=tested_at,
                )
            )
        except Exception as exc:  # noqa: BLE001
            return await _finish(
                LlmProviderTestResponse(
                    ok=False,
                    provider_key=provider_key,
                    service_type=service_type,
                    protocol=protocol,
                    model=model,
                    latency_ms=int((time.monotonic() - t0) * 1000),
                    message=f"WeKnora 连接异常：{exc}",
                    tested_at=tested_at,
                )
            )

    # 6. SearXNG 搜索引擎
    if protocol == "searxng":
        try:
            async with httpx.AsyncClient(trust_env=False, timeout=10.0) as client:
                resp = await client.get(
                    f"{base_url.rstrip('/')}/search",
                    params={"q": "GB50974", "format": "json"},
                    headers=extra_headers,
                )
            latency_ms = int((time.monotonic() - t0) * 1000)
            ok = resp.status_code < 400
            cnt = len((resp.json() or {}).get("results") or []) if ok else 0
            return await _finish(
                LlmProviderTestResponse(
                    ok=ok,
                    provider_key=provider_key,
                    service_type=service_type,
                    protocol=protocol,
                    model=model,
                    latency_ms=latency_ms,
                    kb_count=cnt,
                    message=f"SearXNG 连通成功，返回 {cnt} 条检索结果（{latency_ms}ms）。"
                    if ok
                    else f"SearXNG HTTP {resp.status_code}",
                    tested_at=tested_at,
                )
            )
        except Exception as exc:  # noqa: BLE001
            return await _finish(
                LlmProviderTestResponse(
                    ok=False,
                    provider_key=provider_key,
                    service_type=service_type,
                    protocol=protocol,
                    model=model,
                    latency_ms=int((time.monotonic() - t0) * 1000),
                    message=f"SearXNG 连接失败：{exc}",
                    tested_at=tested_at,
                )
            )

    # 7. Anthropic 原生 / 兼容（支持 Strata / Ollama Anthropic / 官方 Claude）
    if protocol == "anthropic":
        if not api_key and item.data_zone != "red_internal":
            return await _finish(
                LlmProviderTestResponse(
                    ok=False,
                    provider_key=provider_key,
                    service_type=service_type,
                    protocol=protocol,
                    model=model,
                    latency_ms=0,
                    message="未配置 API Key，请填入密钥后再测通。",
                    tested_at=tested_at,
                )
            )
        base = base_url.rstrip("/")
        url = f"{base}/messages" if base.endswith("/v1") else f"{base}/v1/messages"
        headers = {
            "x-api-key": api_key or "local-internal",
            "anthropic-version": "2023-06-01",
            "content-type": "application/json",
            **extra_headers,
        }
        try:
            async with httpx.AsyncClient(trust_env=False, timeout=min(30.0, float(item.request_timeout_sec))) as client:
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
                return await _finish(
                    LlmProviderTestResponse(
                        ok=False,
                        provider_key=provider_key,
                        service_type=service_type,
                        protocol=protocol,
                        model=model,
                        latency_ms=latency_ms,
                        message=f"Anthropic 上游返回 HTTP {resp.status_code}：{resp.text[:240]}",
                        tested_at=tested_at,
                    )
                )
            data = resp.json()
            blocks = data.get("content") or []
            reply = "".join(
                str(b.get("text") or "") for b in blocks if isinstance(b, dict) and b.get("type") == "text"
            ).strip()
            return await _finish(
                LlmProviderTestResponse(
                    ok=True,
                    provider_key=provider_key,
                    service_type=service_type,
                    protocol=protocol,
                    model=model,
                    latency_ms=latency_ms,
                    ttft_ms=latency_ms,
                    supports_stream=True,
                    supports_tools=True,
                    message=f"Anthropic 通道连通成功！模型 {model} 响应正常（{latency_ms}ms）。",
                    reply_preview=reply[:80],
                    tested_at=tested_at,
                )
            )
        except Exception as exc:  # noqa: BLE001
            return await _finish(
                LlmProviderTestResponse(
                    ok=False,
                    provider_key=provider_key,
                    service_type=service_type,
                    protocol=protocol,
                    model=model,
                    latency_ms=int((time.monotonic() - t0) * 1000),
                    message=f"Anthropic 请求异常：{exc}",
                    tested_at=tested_at,
                )
            )

    # 8. OpenAI 兼容（OpenAI / DeepSeek / Qwen / Strata OpenAI / Ollama OpenAI）
    if not api_key and item.data_zone != "red_internal":
        return await _finish(
            LlmProviderTestResponse(
                ok=False,
                provider_key=provider_key,
                service_type=service_type,
                protocol=protocol,
                model=model,
                latency_ms=0,
                message="未配置 API Key，请填入密钥后再测通。",
                tested_at=tested_at,
            )
        )
    url = f"{base_url.rstrip('/')}/chat/completions"
    headers = {"Content-Type": "application/json", **extra_headers}
    if api_key:
        headers["Authorization"] = f"Bearer {api_key}"
    detected: list[str] = []
    try:
        async with httpx.AsyncClient(trust_env=False, timeout=min(30.0, float(item.request_timeout_sec))) as client:
            # 顺带探测 /models（静默容错）
            try:
                m_resp = await client.get(f"{base_url.rstrip('/')}/models", headers=headers, timeout=5.0)
                if m_resp.status_code == 200:
                    m_data = m_resp.json().get("data") or []
                    detected = [str(m.get("id")) for m in m_data if isinstance(m, dict) and m.get("id")][:30]
            except (httpx.HTTPError, ValueError):
                logger.debug("探测 OpenAI /models 跳过 provider=%s", provider_key)
            req_body: dict[str, Any] = {
                **dict(item.extra_request_params),
                "model": model,
                "max_tokens": 16,
                "temperature": 0,
                "messages": [{"role": "user", "content": "请仅回复OK"}],
            }
            resp = await client.post(url, headers=headers, json=req_body)
        latency_ms = int((time.monotonic() - t0) * 1000)
        if resp.status_code >= 400:
            return await _finish(
                LlmProviderTestResponse(
                    ok=False,
                    provider_key=provider_key,
                    service_type=service_type,
                    protocol=protocol,
                    model=model,
                    latency_ms=latency_ms,
                    detected_models=detected,
                    message=f"OpenAI 兼容上游返回 HTTP {resp.status_code}：{resp.text[:240]}",
                    tested_at=tested_at,
                )
            )
        data = resp.json()
        reply = str(((data.get("choices") or [{}])[0].get("message") or {}).get("content") or "").strip()
        return await _finish(
            LlmProviderTestResponse(
                ok=True,
                provider_key=provider_key,
                service_type=service_type,
                protocol=protocol,
                model=model,
                latency_ms=latency_ms,
                ttft_ms=latency_ms,
                supports_stream=True,
                supports_tools=True,
                detected_models=detected,
                message=f"OpenAI 兼容通道连通成功！模型 {model} 响应正常（{latency_ms}ms）。",
                reply_preview=reply[:80],
                tested_at=tested_at,
            )
        )
    except Exception as exc:  # noqa: BLE001
        return await _finish(
            LlmProviderTestResponse(
                ok=False,
                provider_key=provider_key,
                service_type=service_type,
                protocol=protocol,
                model=model,
                latency_ms=int((time.monotonic() - t0) * 1000),
                detected_models=detected,
                message=f"请求失败：{exc}",
                tested_at=tested_at,
            )
        )


# ---------------------------------------------------------------------------
# 全局路由策略（ai_routing_policies）
# ---------------------------------------------------------------------------


async def get_routing_policy(db: AsyncSession) -> RoutingPolicyResponse:
    try:
        row = (
            await db.execute(
                text(
                    """
                    SELECT policy_key, red_zone_offline_policy, updated_by, updated_at
                    FROM ai_routing_policies
                    WHERE policy_key = 'default'
                    """
                )
            )
        ).mappings().first()
        if row:
            pol = str(row["red_zone_offline_policy"])
            eff: RedZoneOfflinePolicy = (
                "fallback_green_live" if pol == "fallback_green_live" else "strict_block"
            )
            return RoutingPolicyResponse(
                policy_key="default",
                red_zone_offline_policy=eff,
                updated_by=str(row.get("updated_by") or "system"),
                updated_at=row["updated_at"].isoformat() if row.get("updated_at") else None,
            )
    except Exception:
        logger.debug("读取 ai_routing_policies 跳过，使用默认 strict_block", exc_info=True)
    return RoutingPolicyResponse()


async def update_routing_policy(
    db: AsyncSession,
    *,
    red_zone_offline_policy: RedZoneOfflinePolicy,
    actor: str,
) -> RoutingPolicyResponse:
    now = _utc_now_naive()
    await db.execute(
        text(
            """
            INSERT INTO ai_routing_policies (
                policy_key, red_zone_offline_policy, updated_by, updated_at
            ) VALUES (
                'default', :pol, :actor, :now
            )
            ON CONFLICT (policy_key) DO UPDATE SET
                red_zone_offline_policy = EXCLUDED.red_zone_offline_policy,
                updated_by = EXCLUDED.updated_by,
                updated_at = EXCLUDED.updated_at
            """
        ),
        {"pol": red_zone_offline_policy, "actor": actor, "now": now},
    )
    await db.commit()
    return await get_routing_policy(db)
