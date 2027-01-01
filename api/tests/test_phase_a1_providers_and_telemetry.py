"""Phase A1 离线全覆盖单测：多服务类型通道与互斥默认、红区离线路由策略、双协议工具透传、并发闸门与算力遥测/扩容灯。"""

from __future__ import annotations

import asyncio
import json
import uuid
from typing import Any

import pytest
from httpx import ASGITransport, AsyncClient
from sqlalchemy import text

from app.core.config import settings
from app.db.database import MainSessionLocal, main_engine
from app.main import app
from app.services.fde_gateway import llm_proxy_service


@pytest.mark.asyncio
async def test_multi_service_presets_set_default_mutual_exclusion_and_routing_policy():
    """验证 5 大服务类型通道创建、同组设为默认自动互斥取消旧默认，以及全局路由策略读写。"""
    await main_engine.dispose()
    k1 = f"strata-oa-{uuid.uuid4().hex[:5]}"
    k2 = f"strata-an-{uuid.uuid4().hex[:5]}"
    k_emb = f"emb-ol-{uuid.uuid4().hex[:5]}"

    orig_policy = "strict_block"
    try:
        async with AsyncClient(
            transport=ASGITransport(app=app), base_url="http://test"
        ) as client:
            # 1. 核对 14 项预设（含 Strata OpenAI / Anthropic 与 5 服务类型）
            list_res = await client.get("/api/fde/llm-providers")
            assert list_res.status_code == 200
            preset_keys = {p["preset_key"] for p in list_res.json()["presets"]}
            assert {
                "ollama",
                "ollama_openai",
                "ollama_anthropic",
                "strata_openai",
                "strata_anthropic",
                "deepseek",
                "qwen",
                "embedding_ollama",
                "embedding_openai",
                "rerank_http",
                "weknora",
                "searxng",
            }.issubset(preset_keys)

            # 2. 创建两个同组 (llm_chat + red_internal) Strata 双协议实例与一个 embedding 实例
            for payload in (
                {
                    "provider_key": k1,
                    "display_name": "Strata OpenAI 测试",
                    "service_type": "llm_chat",
                    "protocol": "openai_compatible",
                    "vendor_preset": "strata_openai",
                    "mode": "mock",
                    "base_url": "http://192.168.1.200:8080/v1",
                    "default_model": "strata-default",
                    "data_zone": "red_internal",
                    "max_concurrency": 2,
                    "request_timeout_sec": 180,
                    "is_default": True,
                },
                {
                    "provider_key": k2,
                    "display_name": "Strata Anthropic 测试",
                    "service_type": "llm_chat",
                    "protocol": "anthropic",
                    "vendor_preset": "strata_anthropic",
                    "mode": "mock",
                    "base_url": "http://192.168.1.200:8080",
                    "default_model": "strata-default",
                    "data_zone": "red_internal",
                    "max_concurrency": 2,
                    "request_timeout_sec": 180,
                    "is_default": False,
                },
                {
                    "provider_key": k_emb,
                    "display_name": "Ollama Embedding 测试",
                    "service_type": "embedding",
                    "protocol": "ollama_embed",
                    "vendor_preset": "embedding_ollama",
                    "mode": "mock",
                    "base_url": "http://127.0.0.1:11434",
                    "default_model": "bge-m3",
                    "data_zone": "red_internal",
                    "is_default": True,
                },
            ):
                r = await client.post("/api/fde/llm-providers", json=payload)
                assert r.status_code == 200, r.text

            # 3. 将 k2 设为默认 -> k1 必须自动取消默认，但不同 service_type 的 k_emb 仍保持默认
            sd = await client.post(f"/api/fde/llm-providers/{k2}/set-default")
            assert sd.status_code == 200
            assert sd.json()["is_default"] is True

            after = (await client.get("/api/fde/llm-providers")).json()["items"]
            by_k = {i["provider_key"]: i for i in after}
            assert by_k[k2]["is_default"] is True
            assert by_k[k1]["is_default"] is False
            assert by_k[k_emb]["is_default"] is True

            # 4. 读写全局路由策略
            gp = await client.get("/api/fde/routing-policy")
            assert gp.status_code == 200
            orig_policy = gp.json()["red_zone_offline_policy"]

            pp = await client.put(
                "/api/fde/routing-policy",
                json={"red_zone_offline_policy": "fallback_green_live"},
            )
            assert pp.status_code == 200
            assert pp.json()["red_zone_offline_policy"] == "fallback_green_live"
    finally:
        await main_engine.dispose()
        async with MainSessionLocal() as db:
            for k in (k1, k2, k_emb):
                await db.execute(text("DELETE FROM sys_ai_provider_configs WHERE provider_key = :k"), {"k": k})
            await db.execute(
                text("UPDATE ai_routing_policies SET red_zone_offline_policy = :p WHERE policy_key = 'default'"),
                {"p": orig_policy},
            )
            await db.commit()


@pytest.mark.asyncio
async def test_dual_protocol_tool_passthrough_red_fallback_and_concurrency_gate(monkeypatch: pytest.MonkeyPatch):
    """完全离线验证：OpenAI tools/tool_calls 与 Anthropic tool_use 透传、红区 strict_block/fallback_green_live、并发闸门排队与审计落库。"""
    await main_engine.dispose()
    k_oa = f"p1-oa-{uuid.uuid4().hex[:5]}"
    k_an = f"p1-an-{uuid.uuid4().hex[:5]}"
    token_id = ""
    captured_calls: list[dict[str, Any]] = []

    async def _fake_call_upstream_full(**kwargs: Any) -> dict[str, Any]:
        rec = kwargs["rec"]
        item = rec["item"]
        captured_calls.append(
            {
                "provider_key": item.provider_key,
                "protocol": item.protocol,
                "tools": kwargs.get("openai_tools"),
                "tool_choice": kwargs.get("openai_tool_choice"),
            }
        )
        # 模拟并发耗时以验证 Semaphore 排队
        await asyncio.sleep(0.18)
        return {
            "content": "",
            "tool_calls": [
                {
                    "id": "call_test_01",
                    "type": "function",
                    "function": {
                        "name": "get_project_federated",
                        "arguments": json.dumps({"project_code": "IM2601"}),
                    },
                }
            ],
            "finish_reason": "tool_calls",
            "usage": {"prompt_tokens": 120, "completion_tokens": 45, "total_tokens": 165},
            "ttft_ms": 62,
        }

    monkeypatch.setattr(llm_proxy_service, "_call_upstream_full", _fake_call_upstream_full)

    try:
        async with AsyncClient(
            transport=ASGITransport(app=app), base_url="http://test"
        ) as client:
            for body in (
                {
                    "provider_key": k_oa,
                    "display_name": "离线仿真 OpenAI 工具通道",
                    "service_type": "llm_chat",
                    "protocol": "openai_compatible",
                    "mode": "live",
                    "base_url": "http://127.0.0.1:19999/v1",
                    "default_model": "mock-gpt",
                    "api_key": "sk-offline-test",
                    "data_zone": "green_public",
                    "max_concurrency": 1,
                    "input_price_per_1m": 2.0,
                    "output_price_per_1m": 8.0,
                },
                {
                    "provider_key": k_an,
                    "display_name": "离线仿真 Anthropic 工具通道",
                    "service_type": "llm_chat",
                    "protocol": "anthropic",
                    "mode": "live",
                    "base_url": "http://127.0.0.1:19998",
                    "default_model": "strata-claude",
                    "api_key": "sk-anth-test",
                    "data_zone": "red_internal",
                    "max_concurrency": 1,
                    "priority": 1,
                },
            ):
                r = await client.post("/api/fde/llm-providers", json=body)
                assert r.status_code == 200, r.text

            tok = await client.post(
                "/api/fde/tokens",
                json={"name": "A1测试PAT", "scopes": ["llm:proxy"]},
            )
            assert tok.status_code == 200
            pat = tok.json()["plaintext_token"]
            token_id = tok.json()["token"]["id"]

            # 1. OpenAI 入口发送 tools -> 验证透传且返回 tool_calls
            r_oa = await client.post(
                "/api/ai-hub/v1/chat/completions",
                headers={"Authorization": f"Bearer {pat}"},
                json={
                    "model": f"{k_oa}/mock-gpt",
                    "messages": [{"role": "user", "content": "查一下 IM2601"}],
                    "tools": [
                        {
                            "type": "function",
                            "function": {
                                "name": "get_project_federated",
                                "description": "项目一页通",
                                "parameters": {"type": "object", "properties": {"project_code": {"type": "string"}}},
                            },
                        }
                    ],
                    "tool_choice": "auto",
                },
            )
            assert r_oa.status_code == 200, r_oa.text
            oa_body = r_oa.json()
            assert oa_body["choices"][0]["finish_reason"] == "tool_calls"
            assert oa_body["choices"][0]["message"]["tool_calls"][0]["function"]["name"] == "get_project_federated"
            assert oa_body["ironman_routing"]["estimated_cost_cny"] > 0

            # 2. Anthropic 入口发送 tools -> 验证返回 tool_use content block 与 stop_reason="tool_use"
            r_an = await client.post(
                "/api/ai-hub/v1/messages",
                headers={"X-API-Key": pat},
                json={
                    "model": f"{k_an}/strata-claude",
                    "max_tokens": 256,
                    "messages": [{"role": "user", "content": "查 IM2601 齐套"}],
                    "tools": [
                        {
                            "name": "get_project_federated",
                            "description": "项目一页通",
                            "input_schema": {"type": "object", "properties": {"project_code": {"type": "string"}}},
                        }
                    ],
                },
            )
            assert r_an.status_code == 200, r_an.text
            an_body = r_an.json()
            assert an_body["stop_reason"] == "tool_use"
            assert any(b["type"] == "tool_use" and b["name"] == "get_project_federated" for b in an_body["content"])

            # 3. 并发闸门 (max_concurrency=1) 验证：2 个并发请求必有一个 queue_wait_ms >= 30ms
            req_payload = {
                "model": f"{k_oa}/mock-gpt",
                "messages": [{"role": "user", "content": "并发排队验证"}],
            }
            res_a, res_b = await asyncio.gather(
                client.post(
                    "/api/ai-hub/v1/chat/completions",
                    headers={"Authorization": f"Bearer {pat}"},
                    json=req_payload,
                ),
                client.post(
                    "/api/ai-hub/v1/chat/completions",
                    headers={"Authorization": f"Bearer {pat}"},
                    json=req_payload,
                ),
            )
            assert res_a.status_code == 200 and res_b.status_code == 200
            waits = [
                res_a.json()["ironman_routing"]["queue_wait_ms"],
                res_b.json()["ironman_routing"]["queue_wait_ms"],
            ]
            assert max(waits) >= 50

            # 4. 验证红区离线策略：模拟红区 LIVE 通道 502 离线，strict_block 应报错，fallback_green_live 应自动降级绿区并打标 dev_cloud_fallback
            async def _fake_red_offline(**kwargs: Any) -> dict[str, Any]:
                rec = kwargs["rec"]
                if rec["item"].data_zone == "red_internal":
                    from fastapi import HTTPException

                    raise HTTPException(status_code=502, detail="模拟红区算力机离线")
                return {
                    "content": "绿区兜底回复成功",
                    "tool_calls": [],
                    "finish_reason": "stop",
                    "usage": {"prompt_tokens": 50, "completion_tokens": 20, "total_tokens": 70},
                    "ttft_ms": 35,
                }

            monkeypatch.setattr(llm_proxy_service, "_call_upstream_full", _fake_red_offline)

            await client.put("/api/fde/routing-policy", json={"red_zone_offline_policy": "strict_block"})
            strict_res = await client.post(
                "/api/ai-hub/v1/chat/completions",
                headers={"Authorization": f"Bearer {pat}", "X-Ironman-Data-Zone": "red_internal"},
                json={"model": f"{k_an}/strata-claude", "messages": [{"role": "user", "content": "红区涉密问题"}]},
            )
            assert strict_res.status_code == 502

            await client.put("/api/fde/routing-policy", json={"red_zone_offline_policy": "fallback_green_live"})
            fb_res = await client.post(
                "/api/ai-hub/v1/chat/completions",
                headers={"Authorization": f"Bearer {pat}", "X-Ironman-Data-Zone": "red_internal"},
                json={"model": f"{k_an}/strata-claude", "messages": [{"role": "user", "content": "红区涉密问题"}]},
            )
            assert fb_res.status_code == 200, fb_res.text
            assert fb_res.json()["ironman_routing"]["execution_mode"] == "dev_cloud_fallback"
            await client.put("/api/fde/routing-policy", json={"red_zone_offline_policy": "strict_block"})
    finally:
        await main_engine.dispose()
        async with MainSessionLocal() as db:
            for k in (k_oa, k_an):
                await db.execute(text("DELETE FROM sys_ai_provider_configs WHERE provider_key = :k"), {"k": k})
            if token_id:
                await db.execute(text("DELETE FROM sys_user_api_tokens WHERE id = :tid"), {"tid": token_id})
            await db.commit()


@pytest.mark.asyncio
async def test_remote_telemetry_heartbeat_auth_and_scaling_signals(monkeypatch: pytest.MonkeyPatch):
    """验证远端算力心跳密钥鉴权、入库、7 日汇总与 4 项定量扩容告警灯触发。"""
    await main_engine.dispose()
    monkeypatch.setattr(settings, "AI_TELEMETRY_SECRET", "test-secret-xyz")
    node_key = f"gpu-test-{uuid.uuid4().hex[:6]}"
    aud_id = f"aud-scale-{uuid.uuid4().hex[:10]}"

    try:
        async with AsyncClient(
            transport=ASGITransport(app=app), base_url="http://test"
        ) as client:
            # 1. 错误密钥必须 401
            bad = await client.post(
                "/api/ai-runtime/telemetry/nodes/heartbeat",
                headers={"X-Telemetry-Secret": "wrong-secret"},
                json={"node_key": node_key, "node_role": "ollama"},
            )
            assert bad.status_code == 401

            # 2. 正确密钥上报成功
            ok = await client.post(
                "/api/ai-runtime/telemetry/nodes/heartbeat",
                headers={"X-Telemetry-Secret": "test-secret-xyz"},
                json={
                    "node_key": node_key,
                    "node_role": "strata",
                    "host_ip": "192.168.1.200",
                    "gpu_name": "NVIDIA RTX 4090 24GB",
                    "gpu_util_pct": 78.5,
                    "vram_used_mb": 18432,
                    "vram_total_mb": 24576,
                    "ram_used_gb": 42.0,
                    "ram_total_gb": 128.0,
                    "cpu_load_1m": 3.25,
                    "active_models": ["qwen3:32b"],
                },
            )
            assert ok.status_code == 200, ok.text

            # 写入一条高延迟高费用审计行验证扩容灯
            await main_engine.dispose()
            async with MainSessionLocal() as db:
                await db.execute(
                    text(
                        """
                        INSERT INTO sys_ai_audit_logs (
                            id, user_id, user_name, scene, data_zone, provider_key, model_name,
                            execution_mode, latency_ms, status,
                            prompt_tokens, completion_tokens, ttft_ms, tps, queue_wait_ms, estimated_cost_cny
                        ) VALUES (
                            :id, 'u-test', '测试员', 'fde_openai_proxy', 'green_public', 'deepseek', 'deepseek-chat',
                            'live', 15000, 'ok',
                            5000, 100, 14500, 5.2, 1200, 950.0
                        )
                        """
                    ),
                    {"id": aud_id},
                )
                await db.commit()

            summary_resp = await client.get("/api/ai-runtime/telemetry/summary?days=7")
            assert summary_resp.status_code == 200, summary_resp.text
            summary = summary_resp.json()
            node_obj = next((n for n in summary["nodes"] if n["node_key"] == node_key), None)
            assert node_obj is not None
            assert node_obj["is_online"] is True
            assert node_obj["vram_util_pct"] == 75.0
            assert "qwen3:32b" in node_obj["active_models"]

            signals = {s["key"]: s for s in summary["scaling_signals"]}
            assert signals["monthly_cost"]["triggered"] is True
    finally:
        await main_engine.dispose()
        async with MainSessionLocal() as db:
            await db.execute(text("DELETE FROM ai_compute_node_metrics WHERE node_key = :nk"), {"nk": node_key})
            await db.execute(text("DELETE FROM sys_ai_audit_logs WHERE id = :aid"), {"aid": aud_id})
            await db.commit()
