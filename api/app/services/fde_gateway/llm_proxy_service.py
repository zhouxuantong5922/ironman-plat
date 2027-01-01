"""统一模型代理网关服务：OpenAI (/api/ai-hub/v1/chat/completions) + Anthropic (/api/ai-hub/v1/messages)。

核心能力（Phase A1 升级）：
1. 统一选路优先级：显式指定 > 同 service_type+data_zone 默认 LIVE > 按 priority 升序首个 LIVE；
2. 红区离线策略页面化：联动 ai_routing_policies.red_zone_offline_policy（strict_block 严拦 vs fallback_green_live 降级绿区并打标 dev_cloud_fallback）；
3. 双协议工具双向透传：OpenAI tools/tool_choice/tool_calls <-> Anthropic tools/tool_use/tool_result 完整透传与跨协议转换，合并通道 extra_request_params（如 Ollama think:false）；
4. 并发闸门与精确观测：按 provider_key 隔离 asyncio.Semaphore(max_concurrency)，精确落库 queue_wait_ms / ttft_ms / prompt_tokens / completion_tokens / tps / estimated_cost_cny。
"""

from __future__ import annotations

import asyncio
import json
import logging
import time
import uuid
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from typing import Any

import httpx
from fastapi import HTTPException, status
from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncSession

from app.schemas.fde_gateway import LlmProviderItem, RedZoneOfflinePolicy
from app.services.fde_gateway.llm_providers import (
    get_routing_policy,
    load_all_llm_provider_records,
)

logger = logging.getLogger(__name__)

RED_ZONE_KEYWORDS: tuple[str, ...] = (
    "采购底价",
    "底价明细",
    "毛利底表",
    "成本明细",
    ".dwg",
    ".sldprt",
    "cockpit_order_gross_margins",
    "cockpit_ar_ledgers",
)

# 按 (event_loop_id, provider_key) 隔离并发闸门，支持动态变更 max_concurrency 且兼容 pytest 多事件循环
_SEMAPHORE_POOL: dict[tuple[int, str], tuple[int, asyncio.Semaphore]] = {}


def _get_provider_semaphore(provider_key: str, max_concurrency: int) -> asyncio.Semaphore:
    loop_id = id(asyncio.get_running_loop())
    key = (loop_id, provider_key)
    cap = max(1, int(max_concurrency or 4))
    existing = _SEMAPHORE_POOL.get(key)
    if existing is None or existing[0] != cap:
        sem = asyncio.Semaphore(cap)
        _SEMAPHORE_POOL[key] = (cap, sem)
        return sem
    return existing[1]


@asynccontextmanager
async def acquire_provider_slot(
    provider_key: str,
    max_concurrency: int,
) -> AsyncIterator[int]:
    """按通道获取并发槽位并返回排队等待耗时 queue_wait_ms。"""
    sem = _get_provider_semaphore(provider_key, max_concurrency)
    t_wait = time.monotonic()
    await sem.acquire()
    queue_wait_ms = max(0, int((time.monotonic() - t_wait) * 1000))
    try:
        yield queue_wait_ms
    finally:
        sem.release()


def _estimate_cost_cny(
    item: LlmProviderItem,
    *,
    prompt_tokens: int,
    completion_tokens: int,
) -> float:
    in_cost = (max(0, prompt_tokens) * float(item.input_price_per_1m or 0.0)) / 1_000_000.0
    out_cost = (max(0, completion_tokens) * float(item.output_price_per_1m or 0.0)) / 1_000_000.0
    return round(in_cost + out_cost, 6)


def _compute_tps(completion_tokens: int, latency_ms: int) -> float:
    if completion_tokens <= 0:
        return 0.0
    sec = max(0.05, latency_ms / 1000.0)
    return round(completion_tokens / sec, 2)


def _extract_prompt_text_from_openai(messages: list[dict[str, Any]]) -> str:
    parts: list[str] = []
    for msg in messages:
        content = msg.get("content")
        if isinstance(content, str):
            parts.append(content)
        elif isinstance(content, list):
            for blk in content:
                if isinstance(blk, dict):
                    if blk.get("type") == "text":
                        parts.append(str(blk.get("text") or ""))
                    elif blk.get("type") == "tool_result":
                        parts.append(str(blk.get("content") or ""))
    return "\n".join(parts)


def _extract_prompt_text_from_anthropic(payload: dict[str, Any]) -> str:
    parts: list[str] = []
    sys_val = payload.get("system")
    if isinstance(sys_val, str):
        parts.append(sys_val)
    elif isinstance(sys_val, list):
        for blk in sys_val:
            if isinstance(blk, dict) and blk.get("type") == "text":
                parts.append(str(blk.get("text") or ""))
    parts.append(_extract_prompt_text_from_openai(list(payload.get("messages") or [])))
    return "\n".join(parts)


def _detect_data_zone(prompt_text: str, explicit_header: str | None) -> tuple[str, bool]:
    hdr = (explicit_header or "").strip().lower()
    if hdr in ("red", "red_internal", "internal"):
        return "red_internal", True
    low = prompt_text.lower()
    if any(kw.lower() in low for kw in RED_ZONE_KEYWORDS):
        return "red_internal", True
    return "green_public", False


# ---------------------------------------------------------------------------
# OpenAI <-> Anthropic 双向工具与消息转换
# ---------------------------------------------------------------------------


def _openai_tools_to_anthropic(tools: list[dict[str, Any]] | None) -> list[dict[str, Any]]:
    if not tools:
        return []
    out: list[dict[str, Any]] = []
    for t in tools:
        if not isinstance(t, dict):
            continue
        fn = t.get("function") if t.get("type") == "function" else t
        if not isinstance(fn, dict) or not fn.get("name"):
            continue
        out.append(
            {
                "name": str(fn["name"]),
                "description": str(fn.get("description") or ""),
                "input_schema": fn.get("parameters") or {"type": "object", "properties": {}},
            }
        )
    return out


def _anthropic_tools_to_openai(tools: list[dict[str, Any]] | None) -> list[dict[str, Any]]:
    if not tools:
        return []
    out: list[dict[str, Any]] = []
    for t in tools:
        if not isinstance(t, dict) or not t.get("name"):
            continue
        out.append(
            {
                "type": "function",
                "function": {
                    "name": str(t["name"]),
                    "description": str(t.get("description") or ""),
                    "parameters": t.get("input_schema") or {"type": "object", "properties": {}},
                },
            }
        )
    return out


def _openai_tool_choice_to_anthropic(tool_choice: Any) -> dict[str, Any] | None:
    if not tool_choice:
        return None
    if isinstance(tool_choice, str):
        if tool_choice == "auto":
            return {"type": "auto"}
        if tool_choice == "required":
            return {"type": "any"}
        if tool_choice == "none":
            return {"type": "none"}
        return None
    if isinstance(tool_choice, dict) and tool_choice.get("type") == "function":
        name = (tool_choice.get("function") or {}).get("name")
        if name:
            return {"type": "tool", "name": str(name)}
    return None


def _anthropic_tool_choice_to_openai(tool_choice: Any) -> Any:
    if not isinstance(tool_choice, dict):
        return tool_choice
    t = tool_choice.get("type")
    if t == "auto":
        return "auto"
    if t == "any":
        return "required"
    if t == "none":
        return "none"
    if t == "tool" and tool_choice.get("name"):
        return {"type": "function", "function": {"name": str(tool_choice["name"])}}
    return None


def _openai_messages_to_anthropic(
    openai_messages: list[dict[str, Any]],
) -> tuple[str, list[dict[str, Any]]]:
    system_parts: list[str] = []
    anth_msgs: list[dict[str, Any]] = []

    for m in openai_messages:
        role = str(m.get("role") or "user")
        content = m.get("content")
        if role == "system":
            txt = content if isinstance(content, str) else json.dumps(content or "", ensure_ascii=False)
            if txt.strip():
                system_parts.append(txt)
            continue

        if role == "tool":
            tool_call_id = str(m.get("tool_call_id") or f"toolu_{uuid.uuid4().hex[:12]}")
            res_text = content if isinstance(content, str) else json.dumps(content or "", ensure_ascii=False)
            anth_msgs.append(
                {
                    "role": "user",
                    "content": [
                        {
                            "type": "tool_result",
                            "tool_use_id": tool_call_id,
                            "content": res_text,
                        }
                    ],
                }
            )
            continue

        if role == "assistant" and isinstance(m.get("tool_calls"), list) and m["tool_calls"]:
            blocks: list[dict[str, Any]] = []
            if isinstance(content, str) and content.strip():
                blocks.append({"type": "text", "text": content})
            for tc in m["tool_calls"]:
                fn = tc.get("function") or {}
                raw_args = fn.get("arguments")
                if isinstance(raw_args, str):
                    try:
                        parsed_input = json.loads(raw_args) if raw_args.strip() else {}
                    except ValueError:
                        parsed_input = {"raw": raw_args}
                elif isinstance(raw_args, dict):
                    parsed_input = raw_args
                else:
                    parsed_input = {}
                blocks.append(
                    {
                        "type": "tool_use",
                        "id": str(tc.get("id") or f"toolu_{uuid.uuid4().hex[:12]}"),
                        "name": str(fn.get("name") or ""),
                        "input": parsed_input,
                    }
                )
            anth_msgs.append({"role": "assistant", "content": blocks})
            continue

        anth_msgs.append(
            {
                "role": "assistant" if role == "assistant" else "user",
                "content": content if isinstance(content, (str, list)) else str(content or ""),
            }
        )

    return "\n\n".join(system_parts), anth_msgs or [{"role": "user", "content": ""}]


def _anthropic_payload_to_openai_messages(payload: dict[str, Any]) -> list[dict[str, Any]]:
    out: list[dict[str, Any]] = []
    if payload.get("system"):
        sys_val = payload["system"]
        sys_txt = (
            sys_val
            if isinstance(sys_val, str)
            else "\n".join(str(b.get("text") or "") for b in sys_val if isinstance(b, dict))
        )
        if sys_txt.strip():
            out.append({"role": "system", "content": sys_txt})

    for m in list(payload.get("messages") or []):
        role = str(m.get("role") or "user")
        content = m.get("content")
        if isinstance(content, str):
            out.append({"role": role, "content": content})
            continue
        if not isinstance(content, list):
            out.append({"role": role, "content": str(content or "")})
            continue

        text_parts: list[str] = []
        tool_calls: list[dict[str, Any]] = []
        tool_results: list[dict[str, Any]] = []
        for blk in content:
            if not isinstance(blk, dict):
                continue
            btype = blk.get("type")
            if btype == "text":
                text_parts.append(str(blk.get("text") or ""))
            elif btype == "tool_use":
                tool_calls.append(
                    {
                        "id": str(blk.get("id") or f"call_{uuid.uuid4().hex[:12]}"),
                        "type": "function",
                        "function": {
                            "name": str(blk.get("name") or ""),
                            "arguments": json.dumps(blk.get("input") or {}, ensure_ascii=False),
                        },
                    }
                )
            elif btype == "tool_result":
                rc = blk.get("content")
                if isinstance(rc, list):
                    rc_text = "\n".join(str(x.get("text") or "") for x in rc if isinstance(x, dict))
                else:
                    rc_text = str(rc or "")
                tool_results.append(
                    {
                        "role": "tool",
                        "tool_call_id": str(blk.get("tool_use_id") or ""),
                        "content": rc_text,
                    }
                )

        if tool_calls:
            out.append(
                {
                    "role": "assistant",
                    "content": "\n".join(text_parts) if text_parts else None,
                    "tool_calls": tool_calls,
                }
            )
        elif tool_results:
            if text_parts:
                out.append({"role": role, "content": "\n".join(text_parts)})
            out.extend(tool_results)
        else:
            out.append({"role": role, "content": "\n".join(text_parts)})
    return out


# ---------------------------------------------------------------------------
# 审计落库（含精确 Token / TTFT / TPS / 排队耗时 / 费用）
# ---------------------------------------------------------------------------


async def _write_proxy_audit_log(
    db: AsyncSession,
    *,
    current_user: dict[str, Any],
    scene: str,
    data_zone: str,
    provider_key: str,
    model_name: str,
    execution_mode: str,
    prompt_preview: str,
    response_preview: str,
    latency_ms: int,
    status_text: str = "ok",
    error_message: str | None = None,
    prompt_tokens: int = 0,
    completion_tokens: int = 0,
    ttft_ms: int = 0,
    tps: float = 0.0,
    queue_wait_ms: int = 0,
    estimated_cost_cny: float = 0.0,
) -> None:
    try:
        await db.execute(
            text(
                """
                INSERT INTO sys_ai_audit_logs (
                    id, user_id, user_name, department_name, scene, data_zone,
                    provider_key, model_name, execution_mode, tools_used_json,
                    prompt_preview, response_preview, latency_ms, status, error_message,
                    prompt_tokens, completion_tokens, ttft_ms, tps, queue_wait_ms, estimated_cost_cny
                ) VALUES (
                    :id, :user_id, :user_name, :department_name, :scene, :data_zone,
                    :provider_key, :model_name, :execution_mode, '[]',
                    :prompt_preview, :response_preview, :latency_ms, :status, :error_message,
                    :prompt_tokens, :completion_tokens, :ttft_ms, :tps, :queue_wait_ms, :estimated_cost_cny
                )
                """
            ),
            {
                "id": f"aud-{uuid.uuid4().hex[:16]}",
                "user_id": str(current_user.get("id") or "anonymous")[:80],
                "user_name": str(current_user.get("name") or current_user.get("username") or "用户")[:80],
                "department_name": str(current_user.get("dept_name") or "")[:80],
                "scene": scene[:32],
                "data_zone": data_zone[:24],
                "provider_key": provider_key[:32],
                "model_name": model_name[:120],
                "execution_mode": execution_mode[:24],
                "prompt_preview": prompt_preview[:400],
                "response_preview": response_preview[:400],
                "latency_ms": max(0, int(latency_ms)),
                "status": status_text[:24],
                "error_message": error_message[:500] if error_message else None,
                "prompt_tokens": max(0, int(prompt_tokens)),
                "completion_tokens": max(0, int(completion_tokens)),
                "ttft_ms": max(0, int(ttft_ms)),
                "tps": round(max(0.0, float(tps)), 2),
                "queue_wait_ms": max(0, int(queue_wait_ms)),
                "estimated_cost_cny": round(max(0.0, float(estimated_cost_cny)), 6),
            },
        )
        await db.commit()
    except Exception:
        logger.warning("写入 LLM 代理审计日志失败", exc_info=True)


# ---------------------------------------------------------------------------
# 统一选路器（显式 > 同组默认 LIVE > priority 升序首个 LIVE）
# ---------------------------------------------------------------------------


def _pick_best_in_zone(
    records: list[dict[str, Any]],
    *,
    data_zone: str | None = None,
    preferred_protocol: str | None = None,
    live_only: bool = False,
) -> dict[str, Any] | None:
    pool = [
        r
        for r in records
        if r["item"].enabled
        and r["item"].service_type == "llm_chat"
        and (data_zone is None or r["item"].data_zone == data_zone)
        and (not live_only or r["item"].mode == "live")
    ]
    if not pool:
        return None

    def _rank(r: dict[str, Any]) -> tuple[int, int, int, int, str]:
        it: LlmProviderItem = r["item"]
        is_live_rank = 0 if it.mode == "live" else 1
        is_def_rank = 0 if it.is_default else 1
        proto_rank = 0 if (preferred_protocol and it.protocol == preferred_protocol) else 1
        return (is_live_rank, is_def_rank, it.priority, proto_rank, it.provider_key)

    pool.sort(key=_rank)
    return pool[0]


def _select_target_provider(
    records: list[dict[str, Any]],
    *,
    requested_model: str,
    require_red_zone: bool,
    preferred_protocol: str | None = None,
    red_zone_offline_policy: RedZoneOfflinePolicy = "strict_block",
) -> tuple[dict[str, Any], str, bool]:
    """统一选路：显式指定 > 同组默认 LIVE > 按 priority 升序首个 LIVE；红区离线按全局策略决定拦截或降级绿区。"""
    enabled_chat = [r for r in records if r["item"].enabled and r["item"].service_type == "llm_chat"]
    if not enabled_chat:
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="平台暂无已启用的对话模型通道，请在「模型配置中心」启用通道",
        )

    req = (requested_model or "").strip()
    matched_rec: dict[str, Any] | None = None
    resolved_model = req

    # 1. 显式 "<provider_key>/<model>"
    if "/" in req:
        prefix, rest = req.split("/", 1)
        cand = next((r for r in enabled_chat if r["item"].provider_key == prefix), None)
        if cand is not None:
            matched_rec = cand
            resolved_model = rest.strip() or cand["item"].default_model

    # 2. 显式 provider_key
    if matched_rec is None and req:
        cand = next((r for r in enabled_chat if r["item"].provider_key == req), None)
        if cand is not None:
            matched_rec = cand
            resolved_model = cand["item"].default_model

    # 3. 匹配 available_models / default_model
    if matched_rec is None and req:
        for r in sorted(
            enabled_chat,
            key=lambda x: (0 if x["item"].mode == "live" else 1, 0 if x["item"].is_default else 1, x["item"].priority),
        ):
            it: LlmProviderItem = r["item"]
            if req == it.default_model or req in it.available_models:
                matched_rec = r
                resolved_model = req
                break

    # 4. 未显式命中时：同组默认 LIVE > priority 升序首个 LIVE > 首个启用
    if matched_rec is None:
        target_zone = "red_internal" if require_red_zone else None
        picked = _pick_best_in_zone(
            enabled_chat,
            data_zone=target_zone,
            preferred_protocol=preferred_protocol,
            live_only=False,
        ) or _pick_best_in_zone(enabled_chat, preferred_protocol=preferred_protocol)
        assert picked is not None
        matched_rec = picked
        resolved_model = req or picked["item"].default_model

    # 5. 红区密级约束校验
    rerouted_to_local = False
    if require_red_zone and matched_rec["item"].data_zone != "red_internal":
        red_best = _pick_best_in_zone(
            enabled_chat,
            data_zone="red_internal",
            preferred_protocol=preferred_protocol,
            live_only=False,
        )
        if red_best is not None:
            matched_rec = red_best
            resolved_model = red_best["item"].default_model
            rerouted_to_local = True
        elif red_zone_offline_policy == "fallback_green_live":
            green_live = _pick_best_in_zone(
                enabled_chat,
                data_zone="green_public",
                preferred_protocol=preferred_protocol,
                live_only=True,
            ) or _pick_best_in_zone(
                enabled_chat,
                data_zone="green_public",
                preferred_protocol=preferred_protocol,
                live_only=False,
            )
            if green_live is None:
                raise HTTPException(
                    status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
                    detail="无可用红区或绿区降级通道，请在模型配置中心检查通道状态",
                )
            matched_rec = green_live
            resolved_model = green_live["item"].default_model
        else:
            raise HTTPException(
                status_code=status.HTTP_403_FORBIDDEN,
                detail="红区涉密内容禁止外发公网模型，当前无可用内网红区通道且全局路由策略为 strict_block",
            )

    return matched_rec, resolved_model, rerouted_to_local


async def list_proxy_models(db: AsyncSession) -> dict[str, Any]:
    """OpenAI 兼容 GET /api/ai-hub/v1/models：聚合所有启用 llm_chat 通道的模型列表。"""
    records = await load_all_llm_provider_records(db, service_type="llm_chat")
    now_ts = int(time.time())
    data: list[dict[str, Any]] = []
    seen_ids: set[str] = set()

    for r in records:
        item: LlmProviderItem = r["item"]
        if not item.enabled:
            continue
        models = item.available_models or ([item.default_model] if item.default_model else [])
        for m in models:
            qualified = f"{item.provider_key}/{m}"
            if qualified not in seen_ids:
                seen_ids.add(qualified)
                data.append(
                    {
                        "id": qualified,
                        "object": "model",
                        "created": now_ts,
                        "owned_by": item.provider_key,
                        "protocol": item.protocol,
                        "data_zone": item.data_zone,
                        "mode": item.mode,
                        "is_default": item.is_default,
                    }
                )
            if m not in seen_ids:
                seen_ids.add(m)
                data.append(
                    {
                        "id": m,
                        "object": "model",
                        "created": now_ts,
                        "owned_by": item.provider_key,
                        "protocol": item.protocol,
                        "data_zone": item.data_zone,
                        "mode": item.mode,
                        "is_default": item.is_default,
                    }
                )
    return {"object": "list", "data": data}


def _build_mock_completion_text(
    *,
    provider_key: str,
    model_name: str,
    data_zone: str,
    rerouted: bool,
    prompt_preview: str,
    dev_fallback: bool = False,
) -> str:
    note = ""
    if dev_fallback:
        note = "（红区节点离线，已按全局策略 fallback_green_live 降级至绿区并审计标红）"
    elif rerouted:
        note = "（已触发红区密级保护，强制锁定内网红区通道）"
    return (
        f"[Ironman LLM Proxy · mock/{provider_key}/{model_name} · {data_zone}]{note}\n"
        f"已通过平台受控代理接收请求，并完成身份鉴权与审计落库。"
        f"摘要预览：{prompt_preview[:120]}"
    )


async def _call_upstream_full(
    *,
    rec: dict[str, Any],
    model_name: str,
    openai_messages: list[dict[str, Any]],
    temperature: float | None = None,
    max_tokens: int | None = None,
    openai_tools: list[dict[str, Any]] | None = None,
    openai_tool_choice: Any = None,
    extra_body: dict[str, Any] | None = None,
) -> dict[str, Any]:
    """统一同步调用上游（支持 openai_compatible / ollama / anthropic），完整透传 tools/tool_calls 与 extra_request_params。"""
    item: LlmProviderItem = rec["item"]
    api_key = str(rec.get("api_key") or "")
    extra_headers = dict(item.extra_headers)
    timeout = float(item.request_timeout_sec or 90)
    merged_extra = {**dict(item.extra_request_params), **dict(extra_body or {})}

    t_req = time.monotonic()
    if item.protocol == "ollama":
        url = f"{item.base_url.rstrip('/')}/api/chat"
        payload: dict[str, Any] = {
            **merged_extra,
            "model": model_name,
            "messages": openai_messages,
            "stream": False,
        }
        if openai_tools:
            payload["tools"] = openai_tools
        try:
            async with httpx.AsyncClient(trust_env=False, timeout=timeout) as client:
                resp = await client.post(url, json=payload, headers=extra_headers)
        except httpx.HTTPError as exc:
            raise HTTPException(
                status_code=status.HTTP_502_BAD_GATEWAY,
                detail=f"内网 Ollama ({item.base_url}) 连接失败：{exc}",
            ) from exc
        ttft_ms = max(1, int((time.monotonic() - t_req) * 1000))
        if resp.status_code >= 400:
            raise HTTPException(
                status_code=status.HTTP_502_BAD_GATEWAY,
                detail=f"内网 Ollama 返回 HTTP {resp.status_code}：{resp.text[:240]}",
            )
        data = resp.json()
        msg = data.get("message") or {}
        content = str(msg.get("content") or "")
        raw_tcs = msg.get("tool_calls") or []
        norm_tcs: list[dict[str, Any]] = []
        for tc in raw_tcs:
            fn = tc.get("function") or {}
            args_val = fn.get("arguments")
            args_str = args_val if isinstance(args_val, str) else json.dumps(args_val or {}, ensure_ascii=False)
            norm_tcs.append(
                {
                    "id": str(tc.get("id") or f"call_{uuid.uuid4().hex[:12]}"),
                    "type": "function",
                    "function": {"name": str(fn.get("name") or ""), "arguments": args_str},
                }
            )
        p_tok = int(data.get("prompt_eval_count") or 0)
        c_tok = int(data.get("eval_count") or 0)
        return {
            "content": content,
            "tool_calls": norm_tcs,
            "finish_reason": "tool_calls" if norm_tcs else "stop",
            "usage": {"prompt_tokens": p_tok, "completion_tokens": c_tok, "total_tokens": p_tok + c_tok},
            "ttft_ms": ttft_ms,
        }

    if item.protocol == "anthropic":
        base = item.base_url.rstrip("/")
        url = f"{base}/messages" if base.endswith("/v1") else f"{base}/v1/messages"
        sys_txt, anth_msgs = _openai_messages_to_anthropic(openai_messages)
        body: dict[str, Any] = {
            **merged_extra,
            "model": model_name,
            "max_tokens": int(max_tokens or 2048),
            "messages": anth_msgs,
        }
        if sys_txt:
            body["system"] = sys_txt
        if temperature is not None:
            body["temperature"] = temperature
        anth_tools = _openai_tools_to_anthropic(openai_tools)
        if anth_tools:
            body["tools"] = anth_tools
        anth_tc = _openai_tool_choice_to_anthropic(openai_tool_choice)
        if anth_tc:
            body["tool_choice"] = anth_tc

        headers = {
            "x-api-key": api_key or "local-internal",
            "anthropic-version": "2023-06-01",
            "content-type": "application/json",
            **extra_headers,
        }
        try:
            async with httpx.AsyncClient(trust_env=False, timeout=timeout) as client:
                resp = await client.post(url, headers=headers, json=body)
        except httpx.HTTPError as exc:
            raise HTTPException(
                status_code=status.HTTP_502_BAD_GATEWAY,
                detail=f"Anthropic 上游 ({item.base_url}) 连接失败：{exc}",
            ) from exc
        ttft_ms = max(1, int((time.monotonic() - t_req) * 1000))
        if resp.status_code >= 400:
            raise HTTPException(
                status_code=status.HTTP_502_BAD_GATEWAY,
                detail=f"Anthropic 上游返回 HTTP {resp.status_code}：{resp.text[:240]}",
            )
        data = resp.json()
        blocks = data.get("content") or []
        text_parts: list[str] = []
        tool_calls: list[dict[str, Any]] = []
        for b in blocks:
            if not isinstance(b, dict):
                continue
            if b.get("type") == "text":
                text_parts.append(str(b.get("text") or ""))
            elif b.get("type") == "tool_use":
                tool_calls.append(
                    {
                        "id": str(b.get("id") or f"toolu_{uuid.uuid4().hex[:12]}"),
                        "type": "function",
                        "function": {
                            "name": str(b.get("name") or ""),
                            "arguments": json.dumps(b.get("input") or {}, ensure_ascii=False),
                        },
                    }
                )
        u = data.get("usage") or {}
        in_tok = int(u.get("input_tokens") or 0)
        out_tok = int(u.get("output_tokens") or 0)
        return {
            "content": "".join(text_parts),
            "tool_calls": tool_calls,
            "anthropic_blocks": blocks,
            "finish_reason": "tool_calls" if tool_calls else "stop",
            "stop_reason": str(data.get("stop_reason") or ("tool_use" if tool_calls else "end_turn")),
            "usage": {"prompt_tokens": in_tok, "completion_tokens": out_tok, "total_tokens": in_tok + out_tok},
            "ttft_ms": ttft_ms,
        }

    # openai_compatible
    url = f"{item.base_url.rstrip('/')}/chat/completions"
    headers = {"Content-Type": "application/json", **extra_headers}
    if api_key:
        headers["Authorization"] = f"Bearer {api_key}"
    body = {
        **merged_extra,
        "model": model_name,
        "messages": openai_messages,
        "stream": False,
    }
    if temperature is not None:
        body["temperature"] = temperature
    if max_tokens is not None:
        body["max_tokens"] = int(max_tokens)
    if openai_tools:
        body["tools"] = openai_tools
    if openai_tool_choice is not None:
        body["tool_choice"] = openai_tool_choice

    try:
        async with httpx.AsyncClient(trust_env=False, timeout=timeout) as client:
            resp = await client.post(url, headers=headers, json=body)
    except httpx.HTTPError as exc:
        raise HTTPException(
            status_code=status.HTTP_502_BAD_GATEWAY,
            detail=f"OpenAI 兼容上游 ({item.base_url}) 连接失败：{exc}",
        ) from exc
    ttft_ms = max(1, int((time.monotonic() - t_req) * 1000))
    if resp.status_code >= 400:
        raise HTTPException(
            status_code=status.HTTP_502_BAD_GATEWAY,
            detail=f"OpenAI 兼容上游返回 HTTP {resp.status_code}：{resp.text[:240]}",
        )
    data = resp.json()
    choice0 = (data.get("choices") or [{}])[0]
    msg = choice0.get("message") or {}
    content = str(msg.get("content") or "")
    tool_calls = list(msg.get("tool_calls") or [])
    u = data.get("usage") or {}
    p_tok = int(u.get("prompt_tokens") or 0)
    c_tok = int(u.get("completion_tokens") or 0)
    t_tok = int(u.get("total_tokens") or (p_tok + c_tok))
    return {
        "content": content,
        "tool_calls": tool_calls,
        "finish_reason": str(choice0.get("finish_reason") or ("tool_calls" if tool_calls else "stop")),
        "usage": {"prompt_tokens": p_tok, "completion_tokens": c_tok, "total_tokens": t_tok},
        "ttft_ms": ttft_ms,
    }


async def _call_upstream_sync(
    *,
    rec: dict[str, Any],
    model_name: str,
    openai_messages: list[dict[str, Any]],
    temperature: float | None = None,
    max_tokens: int | None = None,
) -> tuple[str, dict[str, int]]:
    """向后兼容简化同步调用封装（供 agent_runner / ai_hub 复用），带并发闸门。"""
    item: LlmProviderItem = rec["item"]
    async with acquire_provider_slot(item.provider_key, item.max_concurrency):
        res = await _call_upstream_full(
            rec=rec,
            model_name=model_name,
            openai_messages=openai_messages,
            temperature=temperature,
            max_tokens=max_tokens,
        )
    return str(res.get("content") or ""), dict(res.get("usage") or {})


async def _execute_with_red_fallback(
    *,
    records: list[dict[str, Any]],
    rec: dict[str, Any],
    model_name: str,
    require_red_zone: bool,
    offline_policy: RedZoneOfflinePolicy,
    preferred_protocol: str | None,
    openai_messages: list[dict[str, Any]],
    temperature: float | None,
    max_tokens: int | None,
    openai_tools: list[dict[str, Any]] | None,
    openai_tool_choice: Any,
    extra_body: dict[str, Any] | None,
) -> tuple[dict[str, Any], dict[str, Any], str, str, int]:
    """带并发闸门与红区离线兜底的执行器，返回 (result_dict, final_rec, final_model, exec_mode, queue_wait_ms)。"""
    item: LlmProviderItem = rec["item"]
    is_dev_fallback = require_red_zone and item.data_zone != "red_internal" and offline_policy == "fallback_green_live"
    use_mock = item.mode != "live" or (
        item.protocol != "ollama" and not rec.get("api_key") and item.data_zone != "red_internal"
    )

    async with acquire_provider_slot(item.provider_key, item.max_concurrency) as queue_wait_ms:
        if use_mock:
            prompt_preview = _extract_prompt_text_from_openai(openai_messages)
            content = _build_mock_completion_text(
                provider_key=item.provider_key,
                model_name=model_name,
                data_zone="red_internal" if require_red_zone else "green_public",
                rerouted=require_red_zone and item.data_zone == "red_internal",
                prompt_preview=prompt_preview,
                dev_fallback=is_dev_fallback,
            )
            p_tok = max(1, len(prompt_preview) // 4)
            c_tok = max(1, len(content) // 4)
            return (
                {
                    "content": content,
                    "tool_calls": [],
                    "finish_reason": "stop",
                    "usage": {"prompt_tokens": p_tok, "completion_tokens": c_tok, "total_tokens": p_tok + c_tok},
                    "ttft_ms": 5,
                },
                rec,
                model_name,
                "dev_cloud_fallback" if is_dev_fallback else "mock",
                queue_wait_ms,
            )

        try:
            res = await _call_upstream_full(
                rec=rec,
                model_name=model_name,
                openai_messages=openai_messages,
                temperature=temperature,
                max_tokens=max_tokens,
                openai_tools=openai_tools,
                openai_tool_choice=openai_tool_choice,
                extra_body=extra_body,
            )
            return (
                res,
                rec,
                model_name,
                "dev_cloud_fallback" if is_dev_fallback else "live",
                queue_wait_ms,
            )
        except HTTPException as exc:
            # 红区内网节点离线时，依据全局策略决定拦截或降级绿区 LIVE
            if (
                require_red_zone
                and item.data_zone == "red_internal"
                and exc.status_code == status.HTTP_502_BAD_GATEWAY
                and offline_policy == "fallback_green_live"
            ):
                green_rec = _pick_best_in_zone(
                    records,
                    data_zone="green_public",
                    preferred_protocol=preferred_protocol,
                    live_only=True,
                )
                if green_rec is not None:
                    g_item: LlmProviderItem = green_rec["item"]
                    g_model = g_item.default_model
                    res2 = await _call_upstream_full(
                        rec=green_rec,
                        model_name=g_model,
                        openai_messages=openai_messages,
                        temperature=temperature,
                        max_tokens=max_tokens,
                        openai_tools=openai_tools,
                        openai_tool_choice=openai_tool_choice,
                        extra_body=extra_body,
                    )
                    return res2, green_rec, g_model, "dev_cloud_fallback", queue_wait_ms
            raise


async def proxy_openai_chat_completions(
    db: AsyncSession,
    *,
    payload: dict[str, Any],
    data_zone_header: str | None,
    current_user: dict[str, Any],
) -> tuple[bool, dict[str, Any] | AsyncIterator[str]]:
    """OpenAI 兼容 POST /api/ai-hub/v1/chat/completions（支持 tools/tool_calls 双向透传、并发闸门、SSE 流式与红区策略）。"""
    messages = list(payload.get("messages") or [])
    if not messages:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="messages 不能为空")

    prompt_text = _extract_prompt_text_from_openai(messages)
    data_zone, require_red = _detect_data_zone(prompt_text, data_zone_header)
    policy = await get_routing_policy(db)
    records = await load_all_llm_provider_records(db, service_type="llm_chat")
    rec, model_name, rerouted = _select_target_provider(
        records,
        requested_model=str(payload.get("model") or ""),
        require_red_zone=require_red,
        red_zone_offline_policy=policy.red_zone_offline_policy,
    )
    stream = bool(payload.get("stream", False))
    openai_tools = payload.get("tools") if isinstance(payload.get("tools"), list) else None
    openai_tool_choice = payload.get("tool_choice")
    extra_body: dict[str, Any] = {}
    for k in ("response_format", "parallel_tool_calls", "top_p", "stop"):
        if k in payload and payload[k] is not None:
            extra_body[k] = payload[k]

    t0 = time.monotonic()
    completion_id = f"chatcmpl-{uuid.uuid4().hex[:16]}"
    created_ts = int(time.time())

    if not stream:
        res, final_rec, final_model, exec_mode, queue_wait_ms = await _execute_with_red_fallback(
            records=records,
            rec=rec,
            model_name=model_name,
            require_red_zone=require_red,
            offline_policy=policy.red_zone_offline_policy,
            preferred_protocol="openai_compatible",
            openai_messages=messages,
            temperature=payload.get("temperature"),
            max_tokens=payload.get("max_tokens"),
            openai_tools=openai_tools,
            openai_tool_choice=openai_tool_choice,
            extra_body=extra_body,
        )
        final_item: LlmProviderItem = final_rec["item"]
        latency_ms = max(1, int((time.monotonic() - t0) * 1000))
        usage = res.get("usage") or {}
        p_tok = int(usage.get("prompt_tokens") or 0)
        c_tok = int(usage.get("completion_tokens") or 0)
        ttft_ms = int(res.get("ttft_ms") or latency_ms)
        tps = _compute_tps(c_tok, latency_ms)
        cost_cny = _estimate_cost_cny(final_item, prompt_tokens=p_tok, completion_tokens=c_tok)

        await _write_proxy_audit_log(
            db,
            current_user=current_user,
            scene="fde_openai_proxy",
            data_zone=data_zone,
            provider_key=final_item.provider_key,
            model_name=final_model,
            execution_mode=exec_mode,
            prompt_preview=prompt_text,
            response_preview=str(res.get("content") or ""),
            latency_ms=latency_ms,
            prompt_tokens=p_tok,
            completion_tokens=c_tok,
            ttft_ms=ttft_ms,
            tps=tps,
            queue_wait_ms=queue_wait_ms,
            estimated_cost_cny=cost_cny,
        )

        msg_obj: dict[str, Any] = {"role": "assistant", "content": res.get("content") or ""}
        if res.get("tool_calls"):
            msg_obj["tool_calls"] = res["tool_calls"]

        return False, {
            "id": completion_id,
            "object": "chat.completion",
            "created": created_ts,
            "model": f"{final_item.provider_key}/{final_model}",
            "choices": [
                {
                    "index": 0,
                    "message": msg_obj,
                    "finish_reason": res.get("finish_reason") or "stop",
                }
            ],
            "usage": usage,
            "ironman_routing": {
                "provider_key": final_item.provider_key,
                "protocol": final_item.protocol,
                "data_zone": data_zone,
                "rerouted_to_local": rerouted and final_item.data_zone == "red_internal",
                "execution_mode": exec_mode,
                "queue_wait_ms": queue_wait_ms,
                "ttft_ms": ttft_ms,
                "tps": tps,
                "estimated_cost_cny": cost_cny,
            },
        }

    # SSE 流式响应
    async def _sse_generator() -> AsyncIterator[str]:
        item: LlmProviderItem = rec["item"]
        collected = ""
        exec_mode = "mock"
        queue_wait_ms = 0
        ttft_ms = 0
        p_tok = max(1, len(prompt_text) // 4)
        c_tok = 0
        try:
            use_direct_stream = (
                item.mode == "live"
                and item.protocol == "openai_compatible"
                and (bool(rec.get("api_key")) or item.data_zone == "red_internal")
                and not (require_red and item.data_zone != "red_internal")
            )
            if use_direct_stream:
                exec_mode = "live"
                async with acquire_provider_slot(item.provider_key, item.max_concurrency) as q_ms:
                    queue_wait_ms = q_ms
                    url = f"{item.base_url.rstrip('/')}/chat/completions"
                    headers = {"Content-Type": "application/json", **dict(item.extra_headers)}
                    if rec.get("api_key"):
                        headers["Authorization"] = f"Bearer {rec['api_key']}"
                    up_body = {**dict(item.extra_request_params), **payload, "model": model_name, "stream": True}
                    t_stream = time.monotonic()
                    async with (
                        httpx.AsyncClient(trust_env=False, timeout=float(item.request_timeout_sec or 90)) as client,
                        client.stream("POST", url, headers=headers, json=up_body) as resp,
                    ):
                        async for line in resp.aiter_lines():
                            if not line:
                                continue
                            if line.startswith("data:"):
                                raw_data = line[5:].strip()
                                if raw_data == "[DONE]":
                                    break
                                if ttft_ms == 0:
                                    ttft_ms = max(1, int((time.monotonic() - t_stream) * 1000))
                                try:
                                    parsed = json.loads(raw_data)
                                    delta_txt = str(
                                        ((parsed.get("choices") or [{}])[0].get("delta") or {}).get("content") or ""
                                    )
                                    if delta_txt:
                                        collected += delta_txt
                                except ValueError:
                                    pass
                                yield f"{line}\n\n"
                c_tok = max(1, len(collected) // 4) if collected else 0
            else:
                res, final_rec, final_model, exec_mode, queue_wait_ms = await _execute_with_red_fallback(
                    records=records,
                    rec=rec,
                    model_name=model_name,
                    require_red_zone=require_red,
                    offline_policy=policy.red_zone_offline_policy,
                    preferred_protocol="openai_compatible",
                    openai_messages=messages,
                    temperature=payload.get("temperature"),
                    max_tokens=payload.get("max_tokens"),
                    openai_tools=openai_tools,
                    openai_tool_choice=openai_tool_choice,
                    extra_body=extra_body,
                )
                item = final_rec["item"]
                model_name_eff = final_model
                collected = str(res.get("content") or "")
                ttft_ms = int(res.get("ttft_ms") or 10)
                usage = res.get("usage") or {}
                p_tok = int(usage.get("prompt_tokens") or p_tok)
                c_tok = int(usage.get("completion_tokens") or max(1, len(collected) // 4))
                if res.get("tool_calls"):
                    tc_chunk = {
                        "id": completion_id,
                        "object": "chat.completion.chunk",
                        "created": created_ts,
                        "model": f"{item.provider_key}/{model_name_eff}",
                        "choices": [{"index": 0, "delta": {"tool_calls": res["tool_calls"]}, "finish_reason": None}],
                    }
                    yield f"data: {json.dumps(tc_chunk, ensure_ascii=False)}\n\n"
                for i in range(0, len(collected), 50):
                    chunk = {
                        "id": completion_id,
                        "object": "chat.completion.chunk",
                        "created": created_ts,
                        "model": f"{item.provider_key}/{model_name_eff}",
                        "choices": [{"index": 0, "delta": {"content": collected[i : i + 50]}, "finish_reason": None}],
                    }
                    yield f"data: {json.dumps(chunk, ensure_ascii=False)}\n\n"

            end_chunk = {
                "id": completion_id,
                "object": "chat.completion.chunk",
                "created": created_ts,
                "model": f"{item.provider_key}/{model_name}",
                "choices": [{"index": 0, "delta": {}, "finish_reason": "stop"}],
            }
            yield f"data: {json.dumps(end_chunk, ensure_ascii=False)}\n\n"
            yield "data: [DONE]\n\n"

            latency_ms = max(1, int((time.monotonic() - t0) * 1000))
            await _write_proxy_audit_log(
                db,
                current_user=current_user,
                scene="fde_openai_proxy",
                data_zone=data_zone,
                provider_key=item.provider_key,
                model_name=model_name,
                execution_mode=exec_mode,
                prompt_preview=prompt_text,
                response_preview=collected,
                latency_ms=latency_ms,
                prompt_tokens=p_tok,
                completion_tokens=c_tok,
                ttft_ms=ttft_ms or latency_ms,
                tps=_compute_tps(c_tok, latency_ms),
                queue_wait_ms=queue_wait_ms,
                estimated_cost_cny=_estimate_cost_cny(item, prompt_tokens=p_tok, completion_tokens=c_tok),
            )
        except Exception as exc:  # noqa: BLE001
            latency_ms = max(1, int((time.monotonic() - t0) * 1000))
            await _write_proxy_audit_log(
                db,
                current_user=current_user,
                scene="fde_openai_proxy",
                data_zone=data_zone,
                provider_key=item.provider_key,
                model_name=model_name,
                execution_mode=exec_mode,
                prompt_preview=prompt_text,
                response_preview=collected,
                latency_ms=latency_ms,
                status_text="error",
                error_message=str(exc),
                queue_wait_ms=queue_wait_ms,
            )
            err_chunk = {"error": {"message": str(exc), "type": "proxy_error"}}
            yield f"data: {json.dumps(err_chunk, ensure_ascii=False)}\n\n"
            yield "data: [DONE]\n\n"

    return True, _sse_generator()


async def proxy_anthropic_messages(
    db: AsyncSession,
    *,
    payload: dict[str, Any],
    data_zone_header: str | None,
    current_user: dict[str, Any],
) -> tuple[bool, dict[str, Any] | AsyncIterator[str]]:
    """Anthropic Messages 兼容 POST /api/ai-hub/v1/messages（原生支持 tool_use/tool_result 透传、红区策略与并发闸门）。"""
    raw_messages = list(payload.get("messages") or [])
    if not raw_messages:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="messages 不能为空")

    prompt_text = _extract_prompt_text_from_anthropic(payload)
    data_zone, require_red = _detect_data_zone(prompt_text, data_zone_header)
    policy = await get_routing_policy(db)
    records = await load_all_llm_provider_records(db, service_type="llm_chat")
    rec, model_name, rerouted = _select_target_provider(
        records,
        requested_model=str(payload.get("model") or ""),
        require_red_zone=require_red,
        preferred_protocol="anthropic",
        red_zone_offline_policy=policy.red_zone_offline_policy,
    )
    stream = bool(payload.get("stream", False))
    t0 = time.monotonic()
    msg_id = f"msg_{uuid.uuid4().hex[:18]}"

    openai_messages = _anthropic_payload_to_openai_messages(payload)
    openai_tools = _anthropic_tools_to_openai(payload.get("tools") if isinstance(payload.get("tools"), list) else None)
    openai_tool_choice = _anthropic_tool_choice_to_openai(payload.get("tool_choice"))

    res, final_rec, final_model, exec_mode, queue_wait_ms = await _execute_with_red_fallback(
        records=records,
        rec=rec,
        model_name=model_name,
        require_red_zone=require_red,
        offline_policy=policy.red_zone_offline_policy,
        preferred_protocol="anthropic",
        openai_messages=openai_messages,
        temperature=payload.get("temperature"),
        max_tokens=payload.get("max_tokens"),
        openai_tools=openai_tools or None,
        openai_tool_choice=openai_tool_choice,
        extra_body=None,
    )
    final_item: LlmProviderItem = final_rec["item"]
    latency_ms = max(1, int((time.monotonic() - t0) * 1000))
    usage = res.get("usage") or {}
    in_tok = int(usage.get("prompt_tokens") or 0)
    out_tok = int(usage.get("completion_tokens") or 0)
    ttft_ms = int(res.get("ttft_ms") or latency_ms)
    tps = _compute_tps(out_tok, latency_ms)
    cost_cny = _estimate_cost_cny(final_item, prompt_tokens=in_tok, completion_tokens=out_tok)

    # 构造标准 Anthropic content blocks（含 text 与 tool_use）
    if isinstance(res.get("anthropic_blocks"), list) and res["anthropic_blocks"]:
        anth_blocks = res["anthropic_blocks"]
    else:
        anth_blocks = []
        txt = str(res.get("content") or "")
        if txt:
            anth_blocks.append({"type": "text", "text": txt})
        for tc in list(res.get("tool_calls") or []):
            fn = tc.get("function") or {}
            raw_args = fn.get("arguments")
            try:
                parsed_in = json.loads(raw_args) if isinstance(raw_args, str) and raw_args.strip() else (raw_args or {})
            except ValueError:
                parsed_in = {"raw": raw_args}
            anth_blocks.append(
                {
                    "type": "tool_use",
                    "id": str(tc.get("id") or f"toolu_{uuid.uuid4().hex[:12]}"),
                    "name": str(fn.get("name") or ""),
                    "input": parsed_in if isinstance(parsed_in, dict) else {"value": parsed_in},
                }
            )
        if not anth_blocks:
            anth_blocks.append({"type": "text", "text": ""})

    has_tool_use = any(isinstance(b, dict) and b.get("type") == "tool_use" for b in anth_blocks)
    stop_reason = str(res.get("stop_reason") or ("tool_use" if has_tool_use else "end_turn"))

    await _write_proxy_audit_log(
        db,
        current_user=current_user,
        scene="fde_anthropic_proxy",
        data_zone=data_zone,
        provider_key=final_item.provider_key,
        model_name=final_model,
        execution_mode=exec_mode,
        prompt_preview=prompt_text,
        response_preview=str(res.get("content") or ""),
        latency_ms=latency_ms,
        prompt_tokens=in_tok,
        completion_tokens=out_tok,
        ttft_ms=ttft_ms,
        tps=tps,
        queue_wait_ms=queue_wait_ms,
        estimated_cost_cny=cost_cny,
    )

    if not stream:
        return False, {
            "id": msg_id,
            "type": "message",
            "role": "assistant",
            "model": f"{final_item.provider_key}/{final_model}",
            "content": anth_blocks,
            "stop_reason": stop_reason,
            "stop_sequence": None,
            "usage": {"input_tokens": in_tok, "output_tokens": out_tok},
            "ironman_routing": {
                "provider_key": final_item.provider_key,
                "protocol": final_item.protocol,
                "data_zone": data_zone,
                "rerouted_to_local": rerouted and final_item.data_zone == "red_internal",
                "execution_mode": exec_mode,
                "queue_wait_ms": queue_wait_ms,
                "ttft_ms": ttft_ms,
                "tps": tps,
                "estimated_cost_cny": cost_cny,
            },
        }

    async def _anthropic_sse() -> AsyncIterator[str]:
        start_evt = {
            "type": "message_start",
            "message": {
                "id": msg_id,
                "type": "message",
                "role": "assistant",
                "model": f"{final_item.provider_key}/{final_model}",
                "content": [],
                "stop_reason": None,
                "usage": {"input_tokens": in_tok, "output_tokens": 0},
            },
        }
        yield f"event: message_start\ndata: {json.dumps(start_evt, ensure_ascii=False)}\n\n"
        for idx, blk in enumerate(anth_blocks):
            if blk.get("type") == "tool_use":
                yield f"event: content_block_start\ndata: {json.dumps({'type': 'content_block_start', 'index': idx, 'content_block': {'type': 'tool_use', 'id': blk['id'], 'name': blk['name'], 'input': {}}}, ensure_ascii=False)}\n\n"
                in_json = json.dumps(blk.get("input") or {}, ensure_ascii=False)
                yield f"event: content_block_delta\ndata: {json.dumps({'type': 'content_block_delta', 'index': idx, 'delta': {'type': 'input_json_delta', 'partial_json': in_json}}, ensure_ascii=False)}\n\n"
                yield f"event: content_block_stop\ndata: {json.dumps({'type': 'content_block_stop', 'index': idx}, ensure_ascii=False)}\n\n"
            else:
                txt = str(blk.get("text") or "")
                yield f"event: content_block_start\ndata: {json.dumps({'type': 'content_block_start', 'index': idx, 'content_block': {'type': 'text', 'text': ''}}, ensure_ascii=False)}\n\n"
                for i in range(0, len(txt), 60):
                    delta_evt = {
                        "type": "content_block_delta",
                        "index": idx,
                        "delta": {"type": "text_delta", "text": txt[i : i + 60]},
                    }
                    yield f"event: content_block_delta\ndata: {json.dumps(delta_evt, ensure_ascii=False)}\n\n"
                yield f"event: content_block_stop\ndata: {json.dumps({'type': 'content_block_stop', 'index': idx}, ensure_ascii=False)}\n\n"
        yield f"event: message_delta\ndata: {json.dumps({'type': 'message_delta', 'delta': {'stop_reason': stop_reason}, 'usage': {'output_tokens': out_tok}}, ensure_ascii=False)}\n\n"
        yield f"event: message_stop\ndata: {json.dumps({'type': 'message_stop'}, ensure_ascii=False)}\n\n"

    return True, _anthropic_sse()
