"""统一模型代理网关服务：OpenAI (/api/ai-hub/v1/chat/completions) + Anthropic (/api/ai-hub/v1/messages)。

核心治理能力：
1. 严禁外部 IDE/CLI 直填公司上游 Key，统一走平台 PAT + llm:proxy Scope；
2. 红区密级强制路由：请求头 X-Ironman-Data-Zone: red_internal 或内容触发内部红线词时，自动切换至 red_internal 内网通道（Ollama / 内网 vLLM）；
3. 协议自适应互转：客户端可用 OpenAI 或 Anthropic 任一协议调用平台已挂载的 OpenAI/Anthropic/Ollama 多实例；
4. 全量落库 sys_ai_audit_logs 审计轨迹（用户、部门、密级、通道、模型、耗时、状态）。
"""

from __future__ import annotations

import json
import logging
import time
import uuid
from collections.abc import AsyncIterator
from typing import Any

import httpx
from fastapi import HTTPException, status
from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncSession

from app.schemas.fde_gateway import LlmProviderItem
from app.services.fde_gateway.llm_providers import load_all_llm_provider_records

logger = logging.getLogger(__name__)

# 命中内部红线关键词时强制路由至内网红区模型（Ollama / 内网 vLLM），防数据出网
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


def _extract_prompt_text_from_openai(messages: list[dict[str, Any]]) -> str:
    parts: list[str] = []
    for msg in messages:
        content = msg.get("content")
        if isinstance(content, str):
            parts.append(content)
        elif isinstance(content, list):
            for blk in content:
                if isinstance(blk, dict) and blk.get("type") == "text":
                    parts.append(str(blk.get("text") or ""))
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
                    :id, :user_id, :user_name, :department_name, :scene, :data_zone,
                    :provider_key, :model_name, :execution_mode, '[]',
                    :prompt_preview, :response_preview, :latency_ms, :status, :error_message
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
                "execution_mode": execution_mode[:16],
                "prompt_preview": prompt_preview[:400],
                "response_preview": response_preview[:400],
                "latency_ms": max(0, int(latency_ms)),
                "status": status_text[:24],
                "error_message": error_message[:500] if error_message else None,
            },
        )
        await db.commit()
    except Exception:
        logger.warning("写入 LLM 代理审计日志失败", exc_info=True)


def _select_target_provider(
    records: list[dict[str, Any]],
    *,
    requested_model: str,
    require_red_zone: bool,
    preferred_protocol: str | None = None,
) -> tuple[dict[str, Any], str, bool]:
    """根据请求模型（支持 provider_key/model_name 或裸模型名）与密级策略解析最终通道。"""
    enabled_records = [r for r in records if r["item"].enabled]
    if not enabled_records:
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="平台暂无已启用的大模型通道，请联系数字化部在 FDE 中心配置",
        )

    req = (requested_model or "").strip()
    matched_rec: dict[str, Any] | None = None
    resolved_model = req

    # 1. 精确前缀格式: "<provider_key>/<model>"
    if "/" in req:
        prefix, rest = req.split("/", 1)
        cand = next((r for r in enabled_records if r["item"].provider_key == prefix), None)
        if cand is not None:
            matched_rec = cand
            resolved_model = rest.strip() or cand["item"].default_model

    # 2. 按 provider_key 精确匹配
    if matched_rec is None and req:
        cand = next((r for r in enabled_records if r["item"].provider_key == req), None)
        if cand is not None:
            matched_rec = cand
            resolved_model = cand["item"].default_model

    # 3. 按 available_models / default_model 匹配
    if matched_rec is None and req:
        for r in enabled_records:
            item: LlmProviderItem = r["item"]
            if req == item.default_model or req in item.available_models:
                matched_rec = r
                resolved_model = req
                break

    # 4. 兜底按协议偏好或优先级选取
    if matched_rec is None:
        if preferred_protocol:
            proto_cand = next(
                (r for r in enabled_records if r["item"].protocol == preferred_protocol),
                None,
            )
            if proto_cand is not None:
                matched_rec = proto_cand
                resolved_model = req or proto_cand["item"].default_model
        if matched_rec is None:
            matched_rec = enabled_records[0]
            resolved_model = req or matched_rec["item"].default_model

    # 5. 红区密级强约束：命中红区时强制路由到 red_internal 内网通道（Ollama / 内网 vLLM）
    rerouted_to_local = False
    if require_red_zone and matched_rec["item"].data_zone != "red_internal":
        red_candidates = [r for r in enabled_records if r["item"].data_zone == "red_internal"]
        if not red_candidates:
            raise HTTPException(
                status_code=status.HTTP_403_FORBIDDEN,
                detail="红区涉密内容禁止外发公网模型，且当前未启用内网红区模型通道（Ollama/vLLM）",
            )
        matched_rec = red_candidates[0]
        resolved_model = matched_rec["item"].default_model
        rerouted_to_local = True

    return matched_rec, resolved_model, rerouted_to_local


async def list_proxy_models(db: AsyncSession) -> dict[str, Any]:
    """OpenAI 兼容 GET /api/ai-hub/v1/models：聚合所有启用通道的模型列表。"""
    records = await load_all_llm_provider_records(db)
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
) -> str:
    note = "（已触发红区密级保护，强制锁定内网红区通道）" if rerouted else ""
    return (
        f"[Ironman LLM Proxy · mock/{provider_key}/{model_name} · {data_zone}]{note}\n"
        f"已通过平台受控代理接收请求，并完成身份鉴权与审计落库。"
        f"摘要预览：{prompt_preview[:120]}"
    )


async def _call_upstream_sync(
    *,
    rec: dict[str, Any],
    model_name: str,
    openai_messages: list[dict[str, Any]],
    temperature: float | None,
    max_tokens: int | None,
) -> tuple[str, dict[str, int]]:
    """统一同步调用上游（支持 openai_compatible / ollama / anthropic），返回 (text, usage)。"""
    item: LlmProviderItem = rec["item"]
    api_key = str(rec.get("api_key") or "")
    extra_headers = dict(item.extra_headers)

    if item.protocol == "ollama":
        url = f"{item.base_url.rstrip('/')}/api/chat"
        payload: dict[str, Any] = {
            "model": model_name,
            "messages": openai_messages,
            "stream": False,
        }
        try:
            async with httpx.AsyncClient(trust_env=False, timeout=90.0) as client:
                resp = await client.post(url, json=payload, headers=extra_headers)
        except httpx.HTTPError as exc:
            raise HTTPException(
                status_code=status.HTTP_502_BAD_GATEWAY,
                detail=f"内网 Ollama ({item.base_url}) 连接失败：{exc}",
            ) from exc
        if resp.status_code >= 400:
            raise HTTPException(
                status_code=status.HTTP_502_BAD_GATEWAY,
                detail=f"内网 Ollama 返回 HTTP {resp.status_code}：{resp.text[:240]}",
            )
        data = resp.json()
        content = str((data.get("message") or {}).get("content") or "")
        usage = {
            "prompt_tokens": int(data.get("prompt_eval_count") or 0),
            "completion_tokens": int(data.get("eval_count") or 0),
        }
        usage["total_tokens"] = usage["prompt_tokens"] + usage["completion_tokens"]
        return content, usage

    if item.protocol == "anthropic":
        base = item.base_url.rstrip("/")
        url = f"{base}/messages" if base.endswith("/v1") else f"{base}/v1/messages"
        system_parts: list[str] = []
        anth_msgs: list[dict[str, Any]] = []
        for m in openai_messages:
            role = str(m.get("role") or "user")
            content = m.get("content") or ""
            if role == "system":
                system_parts.append(content if isinstance(content, str) else json.dumps(content, ensure_ascii=False))
            else:
                anth_msgs.append(
                    {
                        "role": "assistant" if role == "assistant" else "user",
                        "content": content if isinstance(content, (str, list)) else str(content),
                    }
                )
        body: dict[str, Any] = {
            "model": model_name,
            "max_tokens": int(max_tokens or 2048),
            "messages": anth_msgs or [{"role": "user", "content": ""}],
        }
        if system_parts:
            body["system"] = "\n\n".join(system_parts)
        if temperature is not None:
            body["temperature"] = temperature
        headers = {
            "x-api-key": api_key,
            "anthropic-version": "2023-06-01",
            "content-type": "application/json",
            **extra_headers,
        }
        try:
            async with httpx.AsyncClient(trust_env=False, timeout=90.0) as client:
                resp = await client.post(url, headers=headers, json=body)
        except httpx.HTTPError as exc:
            raise HTTPException(
                status_code=status.HTTP_502_BAD_GATEWAY,
                detail=f"Anthropic 上游 ({item.base_url}) 连接失败：{exc}",
            ) from exc
        if resp.status_code >= 400:
            raise HTTPException(
                status_code=status.HTTP_502_BAD_GATEWAY,
                detail=f"Anthropic 上游返回 HTTP {resp.status_code}：{resp.text[:240]}",
            )
        data = resp.json()
        blocks = data.get("content") or []
        content = "".join(
            str(b.get("text") or "") for b in blocks if isinstance(b, dict) and b.get("type") == "text"
        )
        u = data.get("usage") or {}
        in_tok = int(u.get("input_tokens") or 0)
        out_tok = int(u.get("output_tokens") or 0)
        return content, {"prompt_tokens": in_tok, "completion_tokens": out_tok, "total_tokens": in_tok + out_tok}

    # openai_compatible
    url = f"{item.base_url.rstrip('/')}/chat/completions"
    headers = {"Content-Type": "application/json", **extra_headers}
    if api_key:
        headers["Authorization"] = f"Bearer {api_key}"
    body = {
        "model": model_name,
        "messages": openai_messages,
        "stream": False,
    }
    if temperature is not None:
        body["temperature"] = temperature
    if max_tokens is not None:
        body["max_tokens"] = int(max_tokens)
    try:
        async with httpx.AsyncClient(trust_env=False, timeout=90.0) as client:
            resp = await client.post(url, headers=headers, json=body)
    except httpx.HTTPError as exc:
        raise HTTPException(
            status_code=status.HTTP_502_BAD_GATEWAY,
            detail=f"OpenAI 兼容上游 ({item.base_url}) 连接失败：{exc}",
        ) from exc
    if resp.status_code >= 400:
        raise HTTPException(
            status_code=status.HTTP_502_BAD_GATEWAY,
            detail=f"OpenAI 兼容上游返回 HTTP {resp.status_code}：{resp.text[:240]}",
        )
    data = resp.json()
    content = str(((data.get("choices") or [{}])[0].get("message") or {}).get("content") or "")
    u = data.get("usage") or {}
    p_tok = int(u.get("prompt_tokens") or 0)
    c_tok = int(u.get("completion_tokens") or 0)
    t_tok = int(u.get("total_tokens") or (p_tok + c_tok))
    return content, {"prompt_tokens": p_tok, "completion_tokens": c_tok, "total_tokens": t_tok}


async def proxy_openai_chat_completions(
    db: AsyncSession,
    *,
    payload: dict[str, Any],
    data_zone_header: str | None,
    current_user: dict[str, Any],
) -> tuple[bool, dict[str, Any] | AsyncIterator[str]]:
    """OpenAI 兼容 POST /api/ai-hub/v1/chat/completions（支持流式 SSE 与非流式）。"""
    messages = list(payload.get("messages") or [])
    if not messages:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="messages 不能为空")

    prompt_text = _extract_prompt_text_from_openai(messages)
    data_zone, require_red = _detect_data_zone(prompt_text, data_zone_header)
    records = await load_all_llm_provider_records(db)
    rec, model_name, rerouted = _select_target_provider(
        records,
        requested_model=str(payload.get("model") or ""),
        require_red_zone=require_red,
    )
    item: LlmProviderItem = rec["item"]
    stream = bool(payload.get("stream", False))
    t0 = time.monotonic()
    completion_id = f"chatcmpl-{uuid.uuid4().hex[:16]}"
    created_ts = int(time.time())

    use_mock = item.mode != "live" or (item.protocol != "ollama" and not rec.get("api_key") and item.data_zone != "red_internal")

    if not stream:
        if use_mock:
            content = _build_mock_completion_text(
                provider_key=item.provider_key,
                model_name=model_name,
                data_zone=data_zone,
                rerouted=rerouted,
                prompt_preview=prompt_text,
            )
            usage = {"prompt_tokens": max(1, len(prompt_text) // 4), "completion_tokens": max(1, len(content) // 4)}
            usage["total_tokens"] = usage["prompt_tokens"] + usage["completion_tokens"]
            exec_mode = "mock"
        else:
            content, usage = await _call_upstream_sync(
                rec=rec,
                model_name=model_name,
                openai_messages=messages,
                temperature=payload.get("temperature"),
                max_tokens=payload.get("max_tokens"),
            )
            exec_mode = "live"

        latency_ms = int((time.monotonic() - t0) * 1000)
        await _write_proxy_audit_log(
            db,
            current_user=current_user,
            scene="fde_openai_proxy",
            data_zone=data_zone,
            provider_key=item.provider_key,
            model_name=model_name,
            execution_mode=exec_mode,
            prompt_preview=prompt_text,
            response_preview=content,
            latency_ms=latency_ms,
        )
        return False, {
            "id": completion_id,
            "object": "chat.completion",
            "created": created_ts,
            "model": f"{item.provider_key}/{model_name}",
            "choices": [
                {
                    "index": 0,
                    "message": {"role": "assistant", "content": content},
                    "finish_reason": "stop",
                }
            ],
            "usage": usage,
            "ironman_routing": {
                "provider_key": item.provider_key,
                "protocol": item.protocol,
                "data_zone": data_zone,
                "rerouted_to_local": rerouted,
                "execution_mode": exec_mode,
            },
        }

    # SSE 流式响应
    async def _sse_generator() -> AsyncIterator[str]:
        collected = ""
        exec_mode = "mock" if use_mock else "live"
        try:
            if use_mock:
                content = _build_mock_completion_text(
                    provider_key=item.provider_key,
                    model_name=model_name,
                    data_zone=data_zone,
                    rerouted=rerouted,
                    prompt_preview=prompt_text,
                )
                collected = content
                for i in range(0, len(content), 40):
                    chunk = {
                        "id": completion_id,
                        "object": "chat.completion.chunk",
                        "created": created_ts,
                        "model": f"{item.provider_key}/{model_name}",
                        "choices": [{"index": 0, "delta": {"content": content[i : i + 40]}, "finish_reason": None}],
                    }
                    yield f"data: {json.dumps(chunk, ensure_ascii=False)}\n\n"
            elif item.protocol == "openai_compatible":
                url = f"{item.base_url.rstrip('/')}/chat/completions"
                headers = {"Content-Type": "application/json", **dict(item.extra_headers)}
                if rec.get("api_key"):
                    headers["Authorization"] = f"Bearer {rec['api_key']}"
                up_body = {**payload, "model": model_name, "stream": True}
                async with (
                    httpx.AsyncClient(trust_env=False, timeout=120.0) as client,
                    client.stream("POST", url, headers=headers, json=up_body) as resp,
                ):
                        async for line in resp.aiter_lines():
                            if not line:
                                continue
                            if line.startswith("data:"):
                                raw_data = line[5:].strip()
                                if raw_data == "[DONE]":
                                    break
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
            else:
                # ollama / anthropic 上游转标准 OpenAI SSE 块
                content, _ = await _call_upstream_sync(
                    rec=rec,
                    model_name=model_name,
                    openai_messages=messages,
                    temperature=payload.get("temperature"),
                    max_tokens=payload.get("max_tokens"),
                )
                collected = content
                for i in range(0, len(content), 60):
                    chunk = {
                        "id": completion_id,
                        "object": "chat.completion.chunk",
                        "created": created_ts,
                        "model": f"{item.provider_key}/{model_name}",
                        "choices": [{"index": 0, "delta": {"content": content[i : i + 60]}, "finish_reason": None}],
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
                latency_ms=int((time.monotonic() - t0) * 1000),
            )
        except Exception as exc:  # noqa: BLE001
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
                latency_ms=int((time.monotonic() - t0) * 1000),
                status_text="error",
                error_message=str(exc),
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
    """Anthropic Messages 兼容 POST /api/ai-hub/v1/messages（原生支持 Claude Code / Anthropic SDK）。"""
    raw_messages = list(payload.get("messages") or [])
    if not raw_messages:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="messages 不能为空")

    prompt_text = _extract_prompt_text_from_anthropic(payload)
    data_zone, require_red = _detect_data_zone(prompt_text, data_zone_header)
    records = await load_all_llm_provider_records(db)
    rec, model_name, rerouted = _select_target_provider(
        records,
        requested_model=str(payload.get("model") or ""),
        require_red_zone=require_red,
        preferred_protocol="anthropic",
    )
    item: LlmProviderItem = rec["item"]
    stream = bool(payload.get("stream", False))
    t0 = time.monotonic()
    msg_id = f"msg_{uuid.uuid4().hex[:18]}"

    # 将 Anthropic payload 转为统一消息列表，便于跨协议桥接（如命中红区降级到 Ollama）
    openai_messages: list[dict[str, Any]] = []
    if payload.get("system"):
        sys_val = payload["system"]
        sys_txt = (
            sys_val
            if isinstance(sys_val, str)
            else "\n".join(str(b.get("text") or "") for b in sys_val if isinstance(b, dict))
        )
        if sys_txt.strip():
            openai_messages.append({"role": "system", "content": sys_txt})
    for m in raw_messages:
        content = m.get("content")
        if isinstance(content, list):
            txt = "\n".join(
                str(b.get("text") or "") for b in content if isinstance(b, dict) and b.get("type") == "text"
            )
        else:
            txt = str(content or "")
        openai_messages.append({"role": str(m.get("role") or "user"), "content": txt})

    use_mock = item.mode != "live" or (item.protocol != "ollama" and not rec.get("api_key") and item.data_zone != "red_internal")

    if use_mock:
        content = _build_mock_completion_text(
            provider_key=item.provider_key,
            model_name=model_name,
            data_zone=data_zone,
            rerouted=rerouted,
            prompt_preview=prompt_text,
        )
        in_tok = max(1, len(prompt_text) // 4)
        out_tok = max(1, len(content) // 4)
        exec_mode = "mock"
    else:
        content, usage = await _call_upstream_sync(
            rec=rec,
            model_name=model_name,
            openai_messages=openai_messages,
            temperature=payload.get("temperature"),
            max_tokens=payload.get("max_tokens"),
        )
        in_tok = int(usage.get("prompt_tokens") or 0)
        out_tok = int(usage.get("completion_tokens") or 0)
        exec_mode = "live"

    await _write_proxy_audit_log(
        db,
        current_user=current_user,
        scene="fde_anthropic_proxy",
        data_zone=data_zone,
        provider_key=item.provider_key,
        model_name=model_name,
        execution_mode=exec_mode,
        prompt_preview=prompt_text,
        response_preview=content,
        latency_ms=int((time.monotonic() - t0) * 1000),
    )

    if not stream:
        return False, {
            "id": msg_id,
            "type": "message",
            "role": "assistant",
            "model": f"{item.provider_key}/{model_name}",
            "content": [{"type": "text", "text": content}],
            "stop_reason": "end_turn",
            "stop_sequence": None,
            "usage": {"input_tokens": in_tok, "output_tokens": out_tok},
            "ironman_routing": {
                "provider_key": item.provider_key,
                "protocol": item.protocol,
                "data_zone": data_zone,
                "rerouted_to_local": rerouted,
                "execution_mode": exec_mode,
            },
        }

    async def _anthropic_sse() -> AsyncIterator[str]:
        start_evt = {
            "type": "message_start",
            "message": {
                "id": msg_id,
                "type": "message",
                "role": "assistant",
                "model": f"{item.provider_key}/{model_name}",
                "content": [],
                "stop_reason": None,
                "usage": {"input_tokens": in_tok, "output_tokens": 0},
            },
        }
        yield f"event: message_start\ndata: {json.dumps(start_evt, ensure_ascii=False)}\n\n"
        yield f"event: content_block_start\ndata: {json.dumps({'type': 'content_block_start', 'index': 0, 'content_block': {'type': 'text', 'text': ''}}, ensure_ascii=False)}\n\n"
        for i in range(0, len(content), 60):
            delta_evt = {
                "type": "content_block_delta",
                "index": 0,
                "delta": {"type": "text_delta", "text": content[i : i + 60]},
            }
            yield f"event: content_block_delta\ndata: {json.dumps(delta_evt, ensure_ascii=False)}\n\n"
        yield f"event: content_block_stop\ndata: {json.dumps({'type': 'content_block_stop', 'index': 0}, ensure_ascii=False)}\n\n"
        yield f"event: message_delta\ndata: {json.dumps({'type': 'message_delta', 'delta': {'stop_reason': 'end_turn'}, 'usage': {'output_tokens': out_tok}}, ensure_ascii=False)}\n\n"
        yield f"event: message_stop\ndata: {json.dumps({'type': 'message_stop'}, ensure_ascii=False)}\n\n"

    return True, _anthropic_sse()
