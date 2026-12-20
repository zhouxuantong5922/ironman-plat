#!/usr/bin/env python3
"""升级 /ai-hub 为 FastAPI 原生只读数据分析 Agent：
1. 彻底移除后端 codex CLI 子进程调用链路，零 Node.js / 外部 CLI 依赖，Dev 与 Prod Docker 完全一致；
2. 扩展白名单只读业务查数工具至 5 大核心业务表：
   - 销售订单 (cockpit_order_gross_margins)
   - 应收逾期 (cockpit_ar_ledgers)
   - 采购毛利 (cockpit_order_gross_margins 成本/毛利与呆滞风险)
   - MRP 齐套 (mrp_project_margins)
   - BOM 巡检 (mrp_audit_issues + mrp_audit_runs)
   （并保留 YS 同步镜像 / 全员需求 / 平台规划治理工具）
3. 后端直接计算精确 KPI 与 Top 明细表（tables），前端在对话消息中直接渲染真实明细表 + 一键跳转原看板；
4. 所有 httpx.AsyncClient 强制 trust_env=False，直连 DeepSeek / 阿里云百炼千问 / 本地 Ollama，彻底杜绝 SOCKS 代理报错。

使用方式（在 ~/ironman-platform 仓库根目录执行）：
    python3 upgrade_native_biz_agent.py
"""

from __future__ import annotations

from pathlib import Path
import sys

ROOT = Path.cwd()
if not (ROOT / "api" / "app").exists() or not (ROOT / "web" / "src").exists():
    print("错误：请在 ~/ironman-platform 仓库根目录执行本脚本。", file=sys.stderr)
    sys.exit(1)


def write_file(rel_path: str, content: str) -> None:
    target = ROOT / rel_path
    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_text(content, encoding="utf-8")
    print(f"  [WRITE] {rel_path}")


# ---------------------------------------------------------------------------
# 1. api/app/services/ai_hub_service.py
# ---------------------------------------------------------------------------
AI_HUB_SERVICE_PY = r'''"""铁人 AI 统一工作台服务：FastAPI 原生只读业务数据分析 Agent + 多模型密级路由 + WeKnora。"""

from __future__ import annotations

import json
import logging
import time
import uuid
from typing import Any

import httpx
from fastapi import HTTPException, status
from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import settings

logger = logging.getLogger(__name__)

BUILTIN_FIRE_KB: list[dict[str, Any]] = [
    {
        "doc": "GB 50974-2014《消防给水及消火栓系统技术规范》",
        "tags": ["消防水泵", "稳压泵", "控制柜", "泵房", "GB50974", "50974", "水泵"],
        "summary": (
            "1) 消防水泵控制柜设置在专用消防水泵控制室时防护等级不应低于 IP30，"
            "与消防水泵设置在同一空间时不应低于 IP55；"
            "2) 控制柜必须具备机械应急启泵功能，且应在报警后 5min 内正常工作；"
            "3) 消防水泵应采用自灌式吸水，吸水管流速与出水管压力表、试水阀配置须符合第 5.1 节要求。"
        ),
    },
    {
        "doc": "GB 50016-2014（2018年版）《建筑设计防火规范》",
        "tags": ["防火规范", "耐火等级", "消防电源", "GB50016", "50016", "验收"],
        "summary": (
            "明确一/二级耐火等级建筑的消防供电负荷分级、消防水泵房独立防火分隔（耐火极限不低于 2.00h 隔墙与 1.50h 楼板）、"
            "以及疏散与防排烟联动基本底线。"
        ),
    },
    {
        "doc": "消防产品 3C 强制认证与型式检验报告出厂核验规范（铁人红线）",
        "tags": ["3C", "型检", "型式检验", "出厂资料", "验收", "放行", "报告"],
        "summary": (
            "消防泵组、消防控制柜、稳压成套设备发货前必须做到：3C 证书在有效期内、"
            "型式检验报告型号与合同/铭牌 100% 一致、出厂合格证与调试记录随箱齐套，"
            "严禁无有效 3C/型检报告放行出厂。"
        ),
    },
    {
        "doc": "铁人消防四级受控文控与 ECN 变更管理规范",
        "tags": ["文控", "NAS", "ECN", "变更", "图纸", "BOM", "改图"],
        "summary": (
            "群晖 NAS 严格执行四级目录（01草稿→02评审→03现行受控→04作废）；"
            "凡涉及 03 现行受控图纸或 BOM 变更，必须走 ECN 流程并在 5 分钟内穿透通知在途采购与车间工单。"
        ),
    },
    {
        "doc": "铁人消防 Project_ID 项目制贯穿与工地补料红线",
        "tags": ["项目号", "Project_ID", "补料", "毛利", "齐套", "ERP", "用友"],
        "summary": (
            "以 IM/IN 项目编码贯穿立项、设计、采购、装配、现场验收与回款；"
            "任何工地异常补料必须绑定 Project_ID 走钉钉审批，杜绝口头补料造成的毛利失真与账实不符。"
        ),
    },
]

BIZ_TOOL_CATALOG: list[dict[str, str]] = [
    {"key": "sales_orders", "label": "销售订单", "route": "/sales/orders"},
    {"key": "receivables", "label": "应收逾期", "route": "/sales/receivables"},
    {"key": "purchase_margin", "label": "采购毛利", "route": "/purchase/gross-margin"},
    {"key": "mrp_kitting", "label": "MRP 齐套", "route": "/purchase/mrp"},
    {"key": "bom_audit", "label": "BOM 巡检", "route": "/purchase/bom-gate"},
    {"key": "requirements", "label": "全员需求", "route": "/requirements"},
    {"key": "roadmap", "label": "规划进展", "route": "/roadmap"},
]


def _fmt_num(val: Any) -> str:
    try:
        return f"{float(val or 0):,.2f}"
    except (TypeError, ValueError):
        return "0.00"


def _mask_secret(raw: str) -> str:
    val = raw.strip()
    if not val:
        return ""
    if len(val) <= 8:
        return "****"
    return f"{val[:4]}****{val[-4:]}"


def _parse_extra(raw: Any) -> dict[str, Any]:
    if not raw:
        return {}
    if isinstance(raw, dict):
        return dict(raw)
    try:
        parsed = json.loads(str(raw))
        return parsed if isinstance(parsed, dict) else {}
    except ValueError:
        return {}


def _env_api_key(provider_key: str) -> str:
    if provider_key == "deepseek":
        return settings.DEEPSEEK_API_KEY.strip()
    if provider_key == "qwen":
        return settings.QWEN_API_KEY.strip()
    if provider_key == "weknora":
        return settings.WEKNORA_API_KEY.strip()
    return ""


def _effective_api_key(provider_key: str, extra: dict[str, Any]) -> str:
    db_key = str(extra.get("api_key") or "").strip()
    if db_key:
        return db_key
    return _env_api_key(provider_key)


def _default_providers() -> list[dict[str, Any]]:
    default_mode = "live" if settings.AI_GATEWAY_MODE.strip().lower() == "live" else "mock"
    return [
        {
            "provider_key": "ollama",
            "display_name": "本地 Ollama (内网红区默认)",
            "mode": "live" if settings.OLLAMA_BASE_URL.strip() else "mock",
            "base_url": settings.OLLAMA_BASE_URL.strip() or "http://127.0.0.1:11434",
            "default_model": settings.OLLAMA_DEFAULT_MODEL.strip() or "gpt-oss:20b",
            "data_zone": "red_internal",
            "enabled": True,
        },
        {
            "provider_key": "deepseek",
            "display_name": "DeepSeek API (公网绿区/脱敏)",
            "mode": "live" if (default_mode == "live" and settings.DEEPSEEK_API_KEY) else "mock",
            "base_url": settings.DEEPSEEK_BASE_URL.strip() or "https://api.deepseek.com/v1",
            "default_model": settings.DEEPSEEK_MODEL.strip() or "deepseek-chat",
            "data_zone": "green_public",
            "enabled": True,
        },
        {
            "provider_key": "qwen",
            "display_name": "通义千问 · 阿里云百炼 Bailian (公网绿区/脱敏)",
            "mode": "live" if (default_mode == "live" and settings.QWEN_API_KEY) else "mock",
            "base_url": settings.QWEN_BASE_URL.strip()
            or "https://dashscope.aliyuncs.com/compatible-mode/v1",
            "default_model": settings.QWEN_MODEL.strip() or "qwen-plus",
            "data_zone": "green_public",
            "enabled": True,
        },
        {
            "provider_key": "weknora",
            "display_name": "WeKnora 知识库检索 (内网)",
            "mode": "live" if settings.WEKNORA_API_KEY.strip() else "mock",
            "base_url": settings.WEKNORA_BASE_URL.strip() or "http://127.0.0.1:8080",
            "default_model": settings.WEKNORA_KB_ID.strip() or "default",
            "data_zone": "red_internal",
            "enabled": True,
        },
    ]


async def ensure_provider_configs(db: AsyncSession) -> None:
    for p in _default_providers():
        await db.execute(
            text(
                """
                INSERT INTO sys_ai_provider_configs (
                    provider_key, display_name, mode, base_url, default_model,
                    data_zone, enabled, updated_by
                ) VALUES (
                    :provider_key, :display_name, :mode, :base_url, :default_model,
                    :data_zone, :enabled, 'system_init'
                )
                ON CONFLICT (provider_key) DO NOTHING
                """
            ),
            p,
        )
    await db.commit()


async def probe_ollama_models(base_url: str) -> tuple[bool, list[str]]:
    url = f"{base_url.rstrip('/')}/api/tags"
    try:
        async with httpx.AsyncClient(trust_env=False, timeout=2.5) as client:
            resp = await client.get(url)
            if resp.status_code == 200:
                data = resp.json()
                models = [
                    str(m.get("name"))
                    for m in (data.get("models") or [])
                    if isinstance(m, dict) and m.get("name")
                ]
                return True, models
    except Exception:
        logger.debug("Ollama 探测离线或超时，已降级", exc_info=True)
    return False, []


async def _load_provider_rows(db: AsyncSession) -> list[Any]:
    await ensure_provider_configs(db)
    return list(
        (
            await db.execute(
                text(
                    """
                    SELECT provider_key, display_name, mode, base_url, default_model,
                           data_zone, enabled, extra_json, updated_by, updated_at
                    FROM sys_ai_provider_configs
                    WHERE provider_key IN ('ollama', 'deepseek', 'qwen', 'weknora')
                    ORDER BY CASE provider_key
                        WHEN 'ollama' THEN 1
                        WHEN 'deepseek' THEN 2
                        WHEN 'qwen' THEN 3
                        ELSE 4
                    END
                    """
                )
            )
        ).all()
    )


async def get_ai_hub_overview(db: AsyncSession) -> dict[str, Any]:
    rows = await _load_provider_rows(db)
    ollama_url = settings.OLLAMA_BASE_URL.strip() or "http://127.0.0.1:11434"
    for r in rows:
        if r.provider_key == "ollama" and r.base_url:
            ollama_url = r.base_url

    ollama_online, ollama_models = await probe_ollama_models(ollama_url)

    providers = []
    for r in rows:
        extra = _parse_extra(r.extra_json)
        eff_key = _effective_api_key(r.provider_key, extra)
        configured = bool(r.base_url) if r.provider_key == "ollama" else bool(eff_key)
        providers.append(
            {
                "provider_key": r.provider_key,
                "display_name": r.display_name,
                "mode": r.mode,
                "base_url": r.base_url,
                "default_model": r.default_model,
                "data_zone": r.data_zone,
                "enabled": bool(r.enabled),
                "api_key_configured": configured,
                "api_key_masked": _mask_secret(eff_key),
                "api_key_source": (
                    "portal_db"
                    if extra.get("api_key")
                    else ("env" if _env_api_key(r.provider_key) else "unset")
                ),
                "online": ollama_online if r.provider_key == "ollama" else None,
                "detected_models": ollama_models if r.provider_key == "ollama" else [],
                "updated_by": r.updated_by,
                "updated_at": r.updated_at.isoformat() if r.updated_at else None,
            }
        )

    return {
        "providers": providers,
        "ollama_online": ollama_online,
        "ollama_models": ollama_models,
        "biz_tools": BIZ_TOOL_CATALOG,
    }


async def update_provider_config(
    db: AsyncSession,
    provider_key: str,
    payload: dict[str, Any],
    operator: str,
) -> dict[str, Any]:
    await ensure_provider_configs(db)
    row = (
        await db.execute(
            text("SELECT extra_json FROM sys_ai_provider_configs WHERE provider_key = :k"),
            {"k": provider_key},
        )
    ).first()
    if not row:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=f"未知的模型/服务通道：{provider_key}",
        )

    extra = _parse_extra(row.extra_json)
    sets = ["updated_by = :updated_by", "updated_at = NOW()"]
    params: dict[str, Any] = {"k": provider_key, "updated_by": operator}

    for col in ("mode", "base_url", "default_model", "enabled"):
        if col in payload and payload[col] is not None:
            sets.append(f"{col} = :{col}")
            params[col] = payload[col]

    if "api_key" in payload and payload["api_key"] is not None:
        new_key = str(payload["api_key"]).strip()
        if new_key:
            extra["api_key"] = new_key
        else:
            extra.pop("api_key", None)
        sets.append("extra_json = :extra_json")
        params["extra_json"] = json.dumps(extra, ensure_ascii=False)

    await db.execute(
        text(f"UPDATE sys_ai_provider_configs SET {', '.join(sets)} WHERE provider_key = :k"),
        params,
    )
    await db.commit()
    return await get_ai_hub_overview(db)


async def test_provider_connection(
    db: AsyncSession,
    provider_key: str,
    *,
    base_url_override: str | None = None,
    model_override: str | None = None,
    api_key_override: str | None = None,
) -> dict[str, Any]:
    rows = await _load_provider_rows(db)
    row_map = {r.provider_key: r for r in rows}
    row = row_map.get(provider_key)
    if not row:
        raise HTTPException(status_code=404, detail=f"未知通道：{provider_key}")

    extra = _parse_extra(row.extra_json)
    base_url = (base_url_override or "").strip() or str(row.base_url).strip()
    model = (model_override or "").strip() or str(row.default_model).strip()
    api_key = (api_key_override or "").strip() or _effective_api_key(provider_key, extra)
    t0 = time.monotonic()

    if provider_key in ("deepseek", "qwen"):
        if not api_key:
            return {
                "ok": False,
                "provider_key": provider_key,
                "model": model,
                "latency_ms": 0,
                "message": "未配置 API Key，请先在输入框填写密钥后再测试。",
                "reply_preview": "",
            }
        url = f"{base_url.rstrip('/')}/chat/completions"
        try:
            async with httpx.AsyncClient(trust_env=False, timeout=20.0) as client:
                resp = await client.post(
                    url,
                    headers={
                        "Authorization": f"Bearer {api_key}",
                        "Content-Type": "application/json",
                    },
                    json={
                        "model": model,
                        "max_tokens": 16,
                        "temperature": 0,
                        "messages": [{"role": "user", "content": "请仅回复OK"}],
                    },
                )
            latency_ms = int((time.monotonic() - t0) * 1000)
            if resp.status_code != 200:
                return {
                    "ok": False,
                    "provider_key": provider_key,
                    "model": model,
                    "latency_ms": latency_ms,
                    "message": f"HTTP {resp.status_code}：{resp.text[:240]}",
                    "reply_preview": "",
                }
            data = resp.json()
            reply = str(
                ((data.get("choices") or [{}])[0].get("message") or {}).get("content") or ""
            ).strip()
            return {
                "ok": True,
                "provider_key": provider_key,
                "model": model,
                "latency_ms": latency_ms,
                "message": f"连通成功！模型 {model} 响应正常（耗时 {latency_ms}ms）。",
                "reply_preview": reply[:80],
            }
        except Exception as exc:
            return {
                "ok": False,
                "provider_key": provider_key,
                "model": model,
                "latency_ms": int((time.monotonic() - t0) * 1000),
                "message": f"请求失败：{exc}",
                "reply_preview": "",
            }

    if provider_key == "ollama":
        online, models = await probe_ollama_models(base_url)
        latency_ms = int((time.monotonic() - t0) * 1000)
        if not online:
            return {
                "ok": False,
                "provider_key": provider_key,
                "model": model,
                "latency_ms": latency_ms,
                "message": f"无法连接 Ollama（{base_url}/api/tags），请检查服务是否启动。",
                "reply_preview": "",
            }
        return {
            "ok": True,
            "provider_key": provider_key,
            "model": model,
            "latency_ms": latency_ms,
            "message": f"Ollama 在线，检测到 {len(models)} 个本机模型：{', '.join(models[:6])}",
            "reply_preview": ", ".join(models[:6]),
        }

    if provider_key == "weknora":
        if not api_key:
            return {
                "ok": False,
                "provider_key": provider_key,
                "model": model,
                "latency_ms": 0,
                "message": "WeKnora 尚未填入 API Key（当前自动使用内置消防国标库兜底）。",
                "reply_preview": "",
            }
        try:
            async with httpx.AsyncClient(trust_env=False, timeout=8.0) as client:
                resp = await client.get(
                    f"{base_url.rstrip('/')}/api/v1/knowledge-bases",
                    headers={"X-API-Key": api_key},
                )
            latency_ms = int((time.monotonic() - t0) * 1000)
            ok = resp.status_code < 400
            return {
                "ok": ok,
                "provider_key": provider_key,
                "model": model,
                "latency_ms": latency_ms,
                "message": (
                    f"WeKnora 连通成功（HTTP {resp.status_code}，{latency_ms}ms）。"
                    if ok
                    else f"WeKnora 返回 HTTP {resp.status_code}：{resp.text[:180]}"
                ),
                "reply_preview": "",
            }
        except Exception as exc:
            return {
                "ok": False,
                "provider_key": provider_key,
                "model": model,
                "latency_ms": int((time.monotonic() - t0) * 1000),
                "message": f"WeKnora 连接异常：{exc}",
                "reply_preview": "",
            }

    return {
        "ok": False,
        "provider_key": provider_key,
        "model": model,
        "latency_ms": 0,
        "message": "不支持的测试通道。",
        "reply_preview": "",
    }


# ---------------------------------------------------------------------------
# 原生只读业务数据分析工具（5 大核心业务表 + 治理表，返回结构化明细表）
# ---------------------------------------------------------------------------


def _select_biz_tools(question: str, requested_tools: list[str] | None) -> list[str]:
    valid = {t["key"] for t in BIZ_TOOL_CATALOG}
    if requested_tools:
        picked = [t for t in requested_tools if t in valid]
        if picked:
            return picked

    q = question.lower()
    picked = []
    if any(k in q for k in ("销售", "订单", "合同", "客户", "回款")):
        picked.append("sales_orders")
    if any(k in q for k in ("应收", "逾期", "账龄", "催收", "未回款", "质保")):
        picked.append("receivables")
    if any(k in q for k in ("毛利", "采购", "成本", "亏损", "低毛利", "呆滞")):
        picked.append("purchase_margin")
    if any(k in q for k in ("mrp", "齐套", "项目", "交付", "缺bom", "缺料")):
        picked.append("mrp_kitting")
    if any(k in q for k in ("bom", "巡检", "防呆", "红灯", "编码", "异常", "门禁")):
        picked.append("bom_audit")
    if any(k in q for k in ("需求", "痛点", "反馈")):
        picked.append("requirements")
    if any(k in q for k in ("规划", "蓝图", "并行", "依赖", "进展")):
        picked.append("roadmap")

    if not picked:
        picked = ["sales_orders", "receivables", "purchase_margin", "mrp_kitting", "bom_audit"]
    return picked[:5]


async def _query_sales_orders(db: AsyncSession) -> dict[str, Any]:
    kpi = (
        await db.execute(
            text(
                """
                SELECT
                    COUNT(*) AS row_cnt,
                    COUNT(DISTINCT order_no) AS order_cnt,
                    COALESCE(SUM(order_excl_tax_amt::double precision), 0) AS total_excl_tax,
                    COALESCE(SUM(realized_excl_tax_amt::double precision), 0) AS realized_excl_tax,
                    COUNT(*) FILTER (WHERE has_bom = true) AS with_bom_cnt
                FROM cockpit_order_gross_margins
                """
            )
        )
    ).mappings().one()
    rows = (
        await db.execute(
            text(
                """
                SELECT order_no, project_code, customer_name, sales_dept,
                       order_date, order_excl_tax_amt, order_status, has_bom
                FROM cockpit_order_gross_margins
                ORDER BY order_excl_tax_amt::double precision DESC NULLS LAST
                LIMIT 10
                """
            )
        )
    ).mappings().all()
    return {
        "key": "sales_orders",
        "title": "销售订单 Top 10（按未税合同额降序）",
        "route_path": "/sales/orders",
        "summary_kpis": [
            {"label": "订单行总数", "value": f"{int(kpi['row_cnt'] or 0):,}"},
            {"label": "订单数", "value": f"{int(kpi['order_cnt'] or 0):,}"},
            {"label": "未税合同额合计", "value": f"¥{_fmt_num(kpi['total_excl_tax'])}"},
            {"label": "已实现未税收入", "value": f"¥{_fmt_num(kpi['realized_excl_tax'])}"},
        ],
        "columns": ["订单号", "项目号", "客户名称", "部门", "下单日期", "未税金额(¥)", "状态", "BOM"],
        "rows": [
            [
                str(r["order_no"] or "-"),
                str(r["project_code"] or "-"),
                str(r["customer_name"] or "-"),
                str(r["sales_dept"] or "-"),
                str(r["order_date"] or "-"),
                _fmt_num(r["order_excl_tax_amt"]),
                str(r["order_status"] or "-"),
                "有" if r["has_bom"] else "缺",
            ]
            for r in rows
        ],
    }


async def _query_receivables(db: AsyncSession) -> dict[str, Any]:
    kpi = (
        await db.execute(
            text(
                """
                SELECT
                    COUNT(*) AS total_cnt,
                    COALESCE(SUM(unpaid_amt::double precision), 0) AS unpaid_amt,
                    COUNT(*) FILTER (WHERE overdue_days > 0) AS overdue_cnt,
                    COALESCE(
                        SUM(unpaid_amt::double precision) FILTER (WHERE overdue_days > 0),
                        0
                    ) AS overdue_amt,
                    COUNT(*) FILTER (WHERE is_disputed = true) AS disputed_cnt
                FROM cockpit_ar_ledgers
                """
            )
        )
    ).mappings().one()
    rows = (
        await db.execute(
            text(
                """
                SELECT ar_doc_code, project_code, customer_name, sales_person,
                       due_date, overdue_days, unpaid_amt, risk_pool
                FROM cockpit_ar_ledgers
                WHERE unpaid_amt::double precision > 0
                ORDER BY overdue_days DESC NULLS LAST, unpaid_amt::double precision DESC
                LIMIT 10
                """
            )
        )
    ).mappings().all()
    return {
        "key": "receivables",
        "title": "应收逾期重点台账 Top 10（按逾期天数与金额排序）",
        "route_path": "/sales/receivables",
        "summary_kpis": [
            {"label": "应收台账总笔数", "value": f"{int(kpi['total_cnt'] or 0):,}"},
            {"label": "未回款总额", "value": f"¥{_fmt_num(kpi['unpaid_amt'])}"},
            {"label": "逾期笔数", "value": f"{int(kpi['overdue_cnt'] or 0):,}"},
            {"label": "逾期未回款总额", "value": f"¥{_fmt_num(kpi['overdue_amt'])}"},
        ],
        "columns": ["应收单号", "项目号", "客户名称", "跟单人", "到期日", "逾期天数", "未回款(¥)", "风险池"],
        "rows": [
            [
                str(r["ar_doc_code"] or "-"),
                str(r["project_code"] or "-"),
                str(r["customer_name"] or "-"),
                str(r["sales_person"] or "-"),
                str(r["due_date"] or "-"),
                f"{int(r['overdue_days'] or 0)} 天",
                _fmt_num(r["unpaid_amt"]),
                str(r["risk_pool"] or "-"),
            ]
            for r in rows
        ],
    }


async def _query_purchase_margin(db: AsyncSession) -> dict[str, Any]:
    kpi = (
        await db.execute(
            text(
                """
                SELECT
                    COUNT(*) FILTER (WHERE cost_basis <> 'missing') AS costed_cnt,
                    COALESCE(
                        SUM(order_excl_tax_amt::double precision)
                        FILTER (WHERE cost_basis <> 'missing'),
                        0,
                    ) AS rev,
                    COALESCE(
                        SUM(dyn_mrp_mat_cost::double precision)
                        FILTER (WHERE cost_basis <> 'missing'),
                        0,
                    ) AS dyn_mat,
                    COALESCE(SUM(moq_idle_risk_cost::double precision), 0) AS idle_risk
                FROM cockpit_order_gross_margins
                """
            )
        )
    ).mappings().one()
    rev = float(kpi["rev"] or 0.0)
    dyn_mat = float(kpi["dyn_mat"] or 0.0)
    avg_margin = ((rev - dyn_mat) / rev * 100.0) if rev > 0 else 0.0

    rows = (
        await db.execute(
            text(
                """
                SELECT order_no, project_code, customer_name, material_name,
                       order_excl_tax_amt::double precision AS rev,
                       dyn_mrp_mat_cost::double precision AS mat_cost,
                       moq_idle_risk_cost::double precision AS idle_risk
                FROM cockpit_order_gross_margins
                WHERE cost_basis <> 'missing' AND order_excl_tax_amt::double precision > 0
                ORDER BY (
                    (order_excl_tax_amt::double precision - dyn_mrp_mat_cost::double precision)
                          / NULLIF(order_excl_tax_amt::double precision, 0)) ASC
                LIMIT 10
                """
            )
        )
    ).mappings().all()
    return {
        "key": "purchase_margin",
        "title": "采购成本与低毛利预警订单 Top 10（按材料毛利率升序）",
        "route_path": "/purchase/gross-margin",
        "summary_kpis": [
            {"label": "已核算成本订单", "value": f"{int(kpi['costed_cnt'] or 0):,}"},
            {"label": "核算未税额", "value": f"¥{_fmt_num(rev)}"},
            {"label": "动态 MRP 材料成本", "value": f"¥{_fmt_num(dyn_mat)}"},
            {"label": "综合材料毛利率", "value": f"{avg_margin:.1f}%"},
        ],
        "columns": ["订单号", "项目号", "客户", "物料名称", "未税额(¥)", "MRP材料成本(¥)", "呆滞风险(¥)", "材料毛利率"],
        "rows": [
            [
                str(r["order_no"] or "-"),
                str(r["project_code"] or "-"),
                str(r["customer_name"] or "-"),
                str(r["material_name"] or "-")[:24],
                _fmt_num(r["rev"]),
                _fmt_num(r["mat_cost"]),
                _fmt_num(r["idle_risk"]),
                f"{(float(r['rev'] or 0) - float(r['mat_cost'] or 0)) / float(r['rev']) * 100:.1f}%"
                if float(r["rev"] or 0) > 0
                else "-",
            ]
            for r in rows
        ],
    }


async def _query_mrp_kitting(db: AsyncSession) -> dict[str, Any]:
    kpi = (
        await db.execute(
            text(
                """
                SELECT
                    COUNT(*) AS total_cnt,
                    COUNT(*) FILTER (WHERE has_bom = true) AS has_bom_cnt,
                    COUNT(*) FILTER (WHERE has_bom = false) AS no_bom_cnt,
                    COALESCE(SUM(stage2_obs_cost::double precision), 0) AS total_obs,
                    COALESCE(AVG(delivery_progress_pct::double precision), 0) AS avg_prog
                FROM mrp_project_margins
                WHERE is_archived = false
                """
            )
        )
    ).mappings().one()
    rows = (
        await db.execute(
            text(
                """
                SELECT project_code, project_name, customer_name, latest_order_date,
                       revenue_ex_tax, stage1_mat_cost, stage2_obs_cost,
                       delivery_progress_pct, has_bom
                FROM mrp_project_margins
                WHERE is_archived = false
                ORDER BY has_bom ASC, stage2_obs_cost::double precision DESC NULLS LAST,
                         revenue_ex_tax::double precision DESC NULLS LAST
                LIMIT 10
                """
            )
        )
    ).mappings().all()
    return {
        "key": "mrp_kitting",
        "title": "MRP 项目齐套与缺 BOM 重点关注 Top 10",
        "route_path": "/purchase/mrp",
        "summary_kpis": [
            {"label": "在制活跃项目", "value": f"{int(kpi['total_cnt'] or 0):,}"},
            {"label": "有 BOM 项目", "value": f"{int(kpi['has_bom_cnt'] or 0):,}"},
            {"label": "缺 BOM 项目", "value": f"{int(kpi['no_bom_cnt'] or 0):,}"},
            {"label": "平均交付进度", "value": f"{float(kpi['avg_prog'] or 0):.1f}%"},
        ],
        "columns": ["项目号", "项目名称", "客户", "最新单期", "未税额(¥)", "呆滞风险(¥)", "交付进度", "BOM"],
        "rows": [
            [
                str(r["project_code"] or "-"),
                str(r["project_name"] or "-")[:22],
                str(r["customer_name"] or "-")[:18],
                str(r["latest_order_date"] or "-"),
                _fmt_num(r["revenue_ex_tax"]),
                _fmt_num(r["stage2_obs_cost"]),
                f"{float(r['delivery_progress_pct'] or 0):.0f}%",
                "齐备" if r["has_bom"] else "缺失",
            ]
            for r in rows
        ],
    }


async def _query_bom_audit(db: AsyncSession) -> dict[str, Any]:
    kpi = (
        await db.execute(
            text(
                """
                SELECT
                    COUNT(*) AS total_cnt,
                    COUNT(*) FILTER (WHERE ack_status = 'OPEN') AS open_cnt,
                    COUNT(*) FILTER (
                        WHERE ack_status = 'OPEN'
                        AND severity IN ('HIGH', 'CRITICAL', 'P0')
                    ) AS high_cnt
                FROM mrp_audit_issues
                """
            )
        )
    ).mappings().one()
    rows = (
        await db.execute(
            text(
                """
                SELECT rule_code, severity, project_code, doc_no,
                       material_code, title, owner_name, ack_status
                FROM mrp_audit_issues
                ORDER BY CASE WHEN ack_status = 'OPEN' THEN 0 ELSE 1 END, created_at DESC
                LIMIT 10
                """
            )
        )
    ).mappings().all()
    return {
        "key": "bom_audit",
        "title": "BOM 与 MRP 数据巡检红灯 Top 10",
        "route_path": "/purchase/bom-gate",
        "summary_kpis": [
            {"label": "累计巡检异常", "value": f"{int(kpi['total_cnt'] or 0):,}"},
            {"label": "未闭环 (OPEN)", "value": f"{int(kpi['open_cnt'] or 0):,}"},
            {"label": "高危未闭环", "value": f"{int(kpi['high_cnt'] or 0):,}"},
        ],
        "columns": ["规则", "级别", "项目号", "单据号", "物料编码", "问题描述", "责任人", "状态"],
        "rows": [
            [
                str(r["rule_code"] or "-"),
                str(r["severity"] or "-"),
                str(r["project_code"] or "-"),
                str(r["doc_no"] or "-"),
                str(r["material_code"] or "-"),
                str(r["title"] or "-")[:32],
                str(r["owner_name"] or "-"),
                str(r["ack_status"] or "-"),
            ]
            for r in rows
        ],
    }


async def _query_requirements(db: AsyncSession) -> dict[str, Any]:
    rows = (
        await db.execute(
            text(
                """
                SELECT req_code, title, department_name, category, status, is_read
                FROM sys_requirement_intakes
                ORDER BY created_at DESC
                LIMIT 10
                """
            )
        )
    ).mappings().all()
    total = int(
        (await db.execute(text("SELECT COUNT(*) FROM sys_requirement_intakes"))).scalar() or 0
    )
    unread = int(
        (
            await db.execute(
                text("SELECT COUNT(*) FROM sys_requirement_intakes WHERE is_read = false")
            )
        ).scalar()
        or 0
    )
    return {
        "key": "requirements",
        "title": "全员痛点需求最新 Top 10",
        "route_path": "/requirements",
        "summary_kpis": [
            {"label": "需求总数", "value": f"{total}"},
            {"label": "未读待审", "value": f"{unread}"},
        ],
        "columns": ["编号", "需求标题", "提报部门", "类别", "状态", "已读"],
        "rows": [
            [
                str(r["req_code"] or "-"),
                str(r["title"] or "-")[:28],
                str(r["department_name"] or "-"),
                str(r["category"] or "-"),
                str(r["status"] or "-"),
                "已读" if r["is_read"] else "未读",
            ]
            for r in rows
        ],
    }


async def _query_roadmap(db: AsyncSession) -> dict[str, Any]:
    rows = (
        await db.execute(
            text(
                """
                SELECT code, title, category, status, progress_pct, can_parallel, owner_dept
                FROM sys_platform_roadmap_items
                ORDER BY priority ASC, code ASC
                LIMIT 12
                """
            )
        )
    ).mappings().all()
    total = int(
        (await db.execute(text("SELECT COUNT(*) FROM sys_platform_roadmap_items"))).scalar() or 0
    )
    live = int(
        (
            await db.execute(
                text("SELECT COUNT(*) FROM sys_platform_roadmap_items WHERE status = 'live'")
            )
        ).scalar()
        or 0
    )
    return {
        "key": "roadmap",
        "title": "平台规划能力评估台账（前 12 项）",
        "route_path": "/roadmap",
        "summary_kpis": [
            {"label": "总规划项", "value": f"{total}"},
            {"label": "已投产", "value": f"{live}"},
        ],
        "columns": ["编号", "能力名称", "属性", "状态", "进度", "可并行", "责任方"],
        "rows": [
            [
                str(r["code"]),
                str(r["title"])[:26],
                str(r["category"]),
                str(r["status"]),
                f"{int(r['progress_pct'] or 0)}%",
                "是" if r["can_parallel"] else "串行",
                str(r["owner_dept"]),
            ]
            for r in rows
        ],
    }


async def _collect_biz_tables(
    db: AsyncSession,
    question: str,
    requested_tools: list[str] | None = None,
) -> tuple[list[str], list[dict[str, Any]]]:
    selected = _select_biz_tools(question, requested_tools)
    query_map = {
        "sales_orders": _query_sales_orders,
        "receivables": _query_receivables,
        "purchase_margin": _query_purchase_margin,
        "mrp_kitting": _query_mrp_kitting,
        "bom_audit": _query_bom_audit,
        "requirements": _query_requirements,
        "roadmap": _query_roadmap,
    }
    used: list[str] = []
    tables: list[dict[str, Any]] = []
    for key in selected:
        fn = query_map.get(key)
        if not fn:
            continue
        try:
            tbl = await fn(db)
            used.append(key)
            tables.append(tbl)
        except Exception as exc:
            logger.warning("只读业务工具 %s 查询跳过: %s", key, exc)
    return used, tables


async def _search_kb(
    weknora_row: Any,
    question: str,
) -> tuple[str, list[dict[str, Any]]]:
    extra = _parse_extra(weknora_row.extra_json)
    api_key = _effective_api_key("weknora", extra)
    if weknora_row.mode == "live" and api_key:
        try:
            url = f"{str(weknora_row.base_url).rstrip('/')}/api/v1/knowledge-search"
            async with httpx.AsyncClient(trust_env=False, timeout=10.0) as client:
                resp = await client.post(
                    url,
                    headers={"X-API-Key": api_key},
                    json={"query": question, "top_k": 5},
                )
                if resp.status_code == 200:
                    data = resp.json()
                    hits = data.get("data") or data.get("results") or []
                    if isinstance(hits, list) and hits:
                        return "weknora_live", [
                            {
                                "doc": str(h.get("title") or h.get("source") or "WeKnora 文档"),
                                "summary": str(h.get("content") or h.get("snippet") or "")[:400],
                            }
                            for h in hits[:5]
                        ]
        except Exception:
            logger.debug("WeKnora 检索失败，已降级内置消防国标库", exc_info=True)

    q_lower = question.lower()
    matched = [
        {"doc": item["doc"], "summary": item["summary"]}
        for item in BUILTIN_FIRE_KB
        if any(t.lower() in q_lower for t in item["tags"])
    ]
    if not matched:
        matched = [{"doc": item["doc"], "summary": item["summary"]} for item in BUILTIN_FIRE_KB[:3]]
    return "builtin_fire_kb", matched


async def _call_llm(
    provider_row: Any,
    model_override: str | None,
    system_prompt: str,
    user_prompt: str,
) -> tuple[str, str, str]:
    pkey = provider_row.provider_key
    mode = provider_row.mode
    base_url = str(provider_row.base_url).rstrip("/")
    model = (model_override or "").strip() or str(provider_row.default_model)
    extra = _parse_extra(provider_row.extra_json)

    if mode != "live":
        return "", model, "mock"

    if pkey == "ollama":
        try:
            async with httpx.AsyncClient(trust_env=False, timeout=90.0) as client:
                resp = await client.post(
                    f"{base_url}/api/chat",
                    json={
                        "model": model,
                        "stream": False,
                        "messages": [
                            {"role": "system", "content": system_prompt},
                            {"role": "user", "content": user_prompt},
                        ],
                    },
                )
                resp.raise_for_status()
                data = resp.json()
                content = str((data.get("message") or {}).get("content") or "").strip()
                if content:
                    return content, model, "live"
        except Exception as exc:
            return f"（本地 Ollama 调用异常：{exc}，已自动展示真实查表汇总）", model, "mock"

    if pkey in ("deepseek", "qwen"):
        api_key = _effective_api_key(pkey, extra)
        if not api_key:
            return "", model, "mock"
        try:
            async with httpx.AsyncClient(trust_env=False, timeout=60.0) as client:
                resp = await client.post(
                    f"{base_url}/chat/completions",
                    headers={
                        "Authorization": f"Bearer {api_key}",
                        "Content-Type": "application/json",
                    },
                    json={
                        "model": model,
                        "temperature": 0.25,
                        "messages": [
                            {"role": "system", "content": system_prompt},
                            {"role": "user", "content": user_prompt},
                        ],
                    },
                )
                resp.raise_for_status()
                data = resp.json()
                choices = data.get("choices") or []
                if choices:
                    content = str((choices[0].get("message") or {}).get("content") or "").strip()
                    if content:
                        return content, model, "live"
        except Exception as exc:
            return f"（{pkey} 调用异常：{exc}，已自动展示真实查表汇总）", model, "mock"

    return "", model, "mock"


def _build_llm_context_from_tables(
    tables: list[dict[str, Any]],
    *,
    anonymize_for_external: bool,
) -> str:
    """将查到的真实业务表整理为精简上下文喂给模型；外发公网时仅发送脱敏 KPI 与汇总，不发客户明细。"""
    blocks: list[str] = []
    for tbl in tables:
        kpi_line = " | ".join(f"{k['label']}={k['value']}" for k in tbl["summary_kpis"])
        if anonymize_for_external:
            blocks.append(f"【{tbl['title']}】脱敏汇总 KPI：{kpi_line}（明细行已按红区策略脱敏拦截）")
        else:
            sample_rows = "\n".join(
                "  - " + " | ".join(str(c) for c in r) for r in tbl["rows"][:8]
            )
            blocks.append(
                (
                    f"【{tbl['title']}】\nKPI：{kpi_line}\n"
                    f"列：{' | '.join(tbl['columns'])}\n"
                    f"前 8 行真实明细：\n{sample_rows or '  （当前表无明细记录）'}"
                )
            )
    return "\n\n".join(blocks)


async def run_ai_chat(
    db: AsyncSession,
    *,
    question: str,
    scene: str,
    provider_key: str,
    model_override: str | None,
    allow_external_summary: bool,
    selected_tools: list[str] | None,
    user: dict[str, Any],
) -> dict[str, Any]:
    t0 = time.monotonic()
    rows = await _load_provider_rows(db)
    row_map = {r.provider_key: r for r in rows}

    data_zone = "green_public"
    firewall_note: str | None = None
    effective_provider = provider_key if provider_key in row_map else "ollama"

    if scene in ("biz_data", "codex_analysis"):
        data_zone = "yellow_summary" if allow_external_summary else "red_internal"
        if data_zone == "red_internal" and effective_provider in ("deepseek", "qwen"):
            effective_provider = "ollama"
            firewall_note = (
                "已触发红区数据防火墙：内部业务明细禁止外发公网，已自动路由至本地 Ollama（如需用 DeepSeek/百炼分析汇总指标，可勾选左侧「脱敏摘要」）。"
            )

    tools_used: list[str] = []
    citations: list[dict[str, Any]] = []
    tables: list[dict[str, Any]] = []
    context_blocks: list[str] = []

    if scene == "kb_qa":
        kb_source, hits = await _search_kb(row_map["weknora"], question)
        tools_used.append(kb_source)
        citations = hits
        context_blocks.append(
            "检索到的消防标准与企业知识片段：\n"
            + "\n".join(f"- 【{h['doc']}】{h['summary']}" for h in hits)
        )
    elif scene in ("biz_data", "codex_analysis"):
        tools_used, tables = await _collect_biz_tables(db, question, selected_tools)
        anonymize = data_zone == "yellow_summary" and effective_provider in ("deepseek", "qwen")
        if tables:
            context_blocks.append(
                _build_llm_context_from_tables(tables, anonymize_for_external=anonymize)
            )

    system_prompt = (
        "你是上海铁人消防成套设备有限公司的「铁人 AI 原生数据分析 Agent」。"
        "请基于下方真实数据库查询结果或知识片段，直接输出简洁、务实的管理结论、异常点与下一步行动建议，"
        "严禁编造数字。明细表格已在前端页面直接渲染，无需重复抄写整张表。"
    )
    user_prompt = question
    if context_blocks:
        user_prompt = "\n\n".join(context_blocks) + f"\n\n用户问题：{question}"

    reply_text, actual_model, exec_mode = await _call_llm(
        row_map[effective_provider],
        model_override,
        system_prompt,
        user_prompt,
    )

    if not reply_text or exec_mode == "mock":
        prefix = f"【{effective_provider} · 本地规则汇总】"
        if reply_text:
            prefix = f"{reply_text}\n\n"
        if scene == "kb_qa":
            lines = [f"- **{h['doc']}**：{h['summary']}" for h in citations]
            reply_text = f"{prefix}已为你检索到以下消防国标/企业规范依据：\n" + "\n".join(lines)
        elif tables:
            bullets = [
                f"- **{t['title']}**："
                + "，".join(f"{k['label']} `{k['value']}`" for k in t["summary_kpis"])
                for t in tables
            ]
            reply_text = (
                f"{prefix}已通过只读业务工具查出以下 {len(tables)} 张真实业务台账（完整明细见下方表格）：\n"
                + "\n".join(bullets)
            )
        else:
            reply_text = (
                f"{prefix}已收到你的问题：「{question}」。"
                "可在右上角「模型配置、验证与审计」将通道切为 Live 体验实时大模型分析。"
            )

    latency_ms = int((time.monotonic() - t0) * 1000)
    await db.execute(
        text(
            """
            INSERT INTO sys_ai_audit_logs (
                id, user_id, user_name, department_name, scene, data_zone,
                provider_key, model_name, execution_mode, tools_used_json,
                prompt_preview, response_preview, latency_ms, status
            ) VALUES (
                :id, :user_id, :user_name, :department_name, :scene, :data_zone,
                :provider_key, :model_name, :execution_mode, :tools_used_json,
                :prompt_preview, :response_preview, :latency_ms, 'ok'
            )
            """
        ),
        {
            "id": uuid.uuid4().hex,
            "user_id": str(user.get("sub") or "anonymous"),
            "user_name": str(user.get("display_name") or user.get("username") or "员工"),
            "department_name": str(user.get("department_name") or ""),
            "scene": scene,
            "data_zone": data_zone,
            "provider_key": effective_provider,
            "model_name": actual_model,
            "execution_mode": exec_mode,
            "tools_used_json": json.dumps(tools_used, ensure_ascii=False),
            "prompt_preview": question[:200],
            "response_preview": reply_text[:300],
            "latency_ms": latency_ms,
        },
    )
    await db.commit()

    return {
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
    }


async def list_audit_logs(db: AsyncSession, limit: int = 30) -> list[dict[str, Any]]:
    rows = (
        await db.execute(
            text(
                """
                SELECT id, user_name, department_name, scene, data_zone,
                       provider_key, model_name, execution_mode, tools_used_json,
                       prompt_preview, latency_ms, status, created_at
                FROM sys_ai_audit_logs
                ORDER BY created_at DESC
                LIMIT :limit
                """
            ),
            {"limit": max(1, min(100, limit))},
        )
    ).all()
    result = []
    for r in rows:
        try:
            tools = json.loads(r.tools_used_json or "[]")
        except ValueError:
            tools = []
        result.append(
            {
                "id": r.id,
                "user_name": r.user_name,
                "department_name": r.department_name,
                "scene": r.scene,
                "data_zone": r.data_zone,
                "provider_key": r.provider_key,
                "model_name": r.model_name,
                "execution_mode": r.execution_mode,
                "tools_used": tools,
                "prompt_preview": r.prompt_preview,
                "latency_ms": int(r.latency_ms or 0),
                "status": r.status,
                "created_at": r.created_at.isoformat() if r.created_at else None,
            }
        )
    return result
'''


# ---------------------------------------------------------------------------
# 2. api/app/routers/ai_hub.py（支持 selected_tools 精准选表）
# ---------------------------------------------------------------------------
AI_HUB_ROUTER_PY = '''"""铁人 AI 统一工作台 API 路由（FastAPI 原生只读业务数据分析 Agent）。"""

from __future__ import annotations

from typing import Literal

from fastapi import APIRouter, Depends, Query
from pydantic import BaseModel, Field
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.auth import get_current_user, require_roles
from app.db.database import get_main_db
from app.services import ai_hub_service

router = APIRouter(prefix="/api/ai-hub", tags=["ai-hub"])


class AiChatRequest(BaseModel):
    question: str = Field(..., min_length=1, max_length=4000)
    scene: Literal["kb_qa", "biz_data", "codex_analysis", "general_chat"] = "codex_analysis"
    provider_key: Literal["ollama", "deepseek", "qwen"] = "ollama"
    model_override: str | None = None
    allow_external_summary: bool = False
    selected_tools: list[str] | None = None


class AiProviderUpdateRequest(BaseModel):
    mode: Literal["mock", "live"] | None = None
    base_url: str | None = None
    default_model: str | None = None
    api_key: str | None = None
    enabled: bool | None = None


class AiProviderTestRequest(BaseModel):
    base_url: str | None = None
    default_model: str | None = None
    api_key: str | None = None


@router.get("/overview", summary="获取 AI 通道状态、Ollama 本机模型与 5 大只读业务工具")
async def get_ai_hub_overview(
    db: AsyncSession = Depends(get_main_db),
    _user: dict = Depends(get_current_user),
):
    return await ai_hub_service.get_ai_hub_overview(db)


@router.patch("/providers/{provider_key}", summary="管理员保存模型通道配置与切换 Mock/Live")
async def update_ai_provider(
    provider_key: str,
    payload: AiProviderUpdateRequest,
    db: AsyncSession = Depends(get_main_db),
    user: dict = Depends(require_roles("admin")),
):
    operator = str(user.get("display_name") or user.get("sub") or "admin")
    return await ai_hub_service.update_provider_config(
        db,
        provider_key,
        payload.model_dump(exclude_unset=True),
        operator,
    )


@router.post(
    "/providers/{provider_key}/test",
    summary="一键测试 DeepSeek / 百炼千问 / Ollama / WeKnora 连通性",
)
async def test_ai_provider(
    provider_key: str,
    payload: AiProviderTestRequest,
    db: AsyncSession = Depends(get_main_db),
    _user: dict = Depends(require_roles("admin")),
):
    return await ai_hub_service.test_provider_connection(
        db,
        provider_key,
        base_url_override=payload.base_url,
        model_override=payload.default_model,
        api_key_override=payload.api_key,
    )


@router.post("/chat", summary="铁人 AI 统一对话（知识库 / 5大核心业务只读分析 Agent / 通用办公）")
async def ai_hub_chat(
    payload: AiChatRequest,
    db: AsyncSession = Depends(get_main_db),
    user: dict = Depends(get_current_user),
):
    return await ai_hub_service.run_ai_chat(
        db,
        question=payload.question,
        scene=payload.scene,
        provider_key=payload.provider_key,
        model_override=payload.model_override,
        allow_external_summary=payload.allow_external_summary,
        selected_tools=payload.selected_tools,
        user=user,
    )


@router.get("/audit-logs", summary="查询 AI 网关密级路由与调用审计日志")
async def get_ai_audit_logs(
    limit: int = Query(default=30, ge=1, le=100),
    db: AsyncSession = Depends(get_main_db),
    _user: dict = Depends(get_current_user),
):
    items = await ai_hub_service.list_audit_logs(db, limit=limit)
    return {"items": items, "total": len(items)}
'''


# ---------------------------------------------------------------------------
# 3. web/src/api/aiHub.ts
# ---------------------------------------------------------------------------
WEB_API_AI_HUB_TS = '''import { authFetch } from "../lib/auth-http";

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
}): Promise<AiChatResponse> {
  const res = await authFetch("/api/ai-hub/chat", {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify(payload),
  });
  return parseJson<AiChatResponse>(res);
}

export async function fetchAiAuditLogsApi(
  limit = 30,
): Promise<{ readonly items: readonly AiAuditLogItem[]; readonly total: number }> {
  const res = await authFetch(`/api/ai-hub/audit-logs?limit=${limit}`);
  return parseJson(res);
}
'''


# ---------------------------------------------------------------------------
# 4. web/src/pages/ai-hub/index.tsx（原生 5 大业务表只读分析 + 前端直接渲染明细表）
# ---------------------------------------------------------------------------
WEB_AI_HUB_PAGE_TSX = '''import {
  BarChart3,
  BookOpen,
  Bot,
  CheckCircle2,
  Database,
  ExternalLink,
  Loader2,
  PlugZap,
  Save,
  Send,
  Settings2,
  ShieldAlert,
  ShieldCheck,
  Sparkles,
  XCircle,
} from "lucide-react";
import { useEffect, useState } from "react";
import { Link } from "react-router";
import {
  type AiAuditLogItem,
  type AiChatResponse,
  type AiHubOverviewResponse,
  type AiProviderKey,
  type AiProviderTestResponse,
  type AiScene,
  fetchAiAuditLogsApi,
  fetchAiHubOverviewApi,
  sendAiChatApi,
  testAiProviderApi,
  updateAiProviderApi,
} from "../../api/aiHub";
import { Badge } from "#components/ui/badge";
import { Button } from "#components/ui/button";
import { Input } from "#components/ui/input";

interface ChatMessage {
  readonly id: string;
  readonly role: "user" | "assistant";
  readonly text: string;
  readonly meta?: AiChatResponse;
}

interface ProviderDraft {
  base_url: string;
  default_model: string;
  api_key: string;
}

const SCENES: readonly {
  readonly key: AiScene;
  readonly label: string;
  readonly desc: string;
  readonly zoneHint: string;
}[] = [
  {
    key: "codex_analysis",
    label: "智能数据分析 Agent",
    desc: "FastAPI 原生只读查 5 大核心业务表（销售/应收/毛利/MRP/BOM巡检）并直接渲染真实明细表",
    zoneHint: "原生只读 · 零幻觉",
  },
  {
    key: "kb_qa",
    label: "消防国标 & 企业知识库",
    desc: "查 GB 50974 / GB 50016 / 3C 认证 / 公司制度（对接 WeKnora）",
    zoneHint: "绿区/内网检索",
  },
  {
    key: "biz_data",
    label: "跨部门数据速查",
    desc: "按关键词快速拉取平台各部门汇总指标与痛点台账",
    zoneHint: "红区默认不出内网",
  },
  {
    key: "general_chat",
    label: "通用办公与文案助手",
    desc: "邮件润色、会议纪要、标书框架、日常办公（DeepSeek / 百炼千问 / Ollama）",
    zoneHint: "公网绿区可用",
  },
];

const QUICK_PROMPTS: Record<AiScene, readonly string[]> = {
  codex_analysis: [
    "拉取当前应收逾期 Top 10 与低毛利预警订单，分析资金回笼和成本风险并给出催收与降本建议",
    "分析当前 MRP 齐套缺 BOM 项目与 BOM 巡检未闭环红灯，列出研发与采购今天最应优先清理的事项",
    "基于销售订单、应收逾期、采购毛利和 MRP 齐套 4 项真实台账，生成一份给领导看的经营体检简报",
  ],
  kb_qa: [
    "GB 50974 对消防水泵控制柜防护等级和机械应急启泵有什么硬性要求？",
    "消防成套设备出厂前，3C 认证和型检报告有哪些零漏带检查项？",
    "铁人消防群晖 NAS 四级受控目录与 ECN 变更怎么配合？",
  ],
  biz_data: [
    "汇总一下当前销售订单总额、未回款逾期总额以及 BOM 巡检未闭环数量",
    "查一下全员痛点需求和平台规划进展，哪些能力可以立刻并行推进？",
  ],
  general_chat: [
    "帮我起草一封给供应商的催货沟通邮件，语气专业且强调消防项目交期节点",
    "帮我把消防泵房现场调试检查步骤整理成一张简明清单",
  ],
};

const MODEL_HINTS: Record<string, string> = {
  deepseek: "推荐：deepseek-chat 或 deepseek-reasoner",
  qwen: "阿里云百炼推荐：qwen-plus / qwen-max / qwen-turbo",
  ollama: "本机已拉取模型，如 gpt-oss:20b",
  weknora: "知识库 ID（默认 default）",
};

export default function AiHubPage() {
  const [activeTab, setActiveTab] = useState<"chat" | "config">("chat");
  const [overview, setOverview] = useState<AiHubOverviewResponse | null>(null);
  const [auditLogs, setAuditLogs] = useState<readonly AiAuditLogItem[]>([]);

  const [scene, setScene] = useState<AiScene>("codex_analysis");
  const [provider, setProvider] = useState<AiProviderKey>("ollama");
  const [modelOverride, setModelOverride] = useState("");
  const [allowExternalSummary, setAllowExternalSummary] = useState(false);
  const [selectedTools, setSelectedTools] = useState<string[]>([]);

  const [input, setInput] = useState("");
  const [sending, setSending] = useState(false);
  const [messages, setMessages] = useState<ChatMessage[]>([]);
  const [banner, setBanner] = useState<string | null>(null);

  const [drafts, setDrafts] = useState<Record<string, ProviderDraft>>({});
  const [savingKey, setSavingKey] = useState<string | null>(null);
  const [testingKey, setTestingKey] = useState<string | null>(null);
  const [testResults, setTestResults] = useState<
    Record<string, AiProviderTestResponse>
  >({});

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
      const res = await fetchAiAuditLogsApi(30);
      setAuditLogs(res.items);
    } catch {
      // ignore
    }
  };

  useEffect(() => {
    void loadOverview(true);
    void loadAudit();
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, []);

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
      });
      setMessages((prev) => [
        ...prev,
        { id: `a_${Date.now()}`, role: "assistant", text: res.reply, meta: res },
      ]);
      void loadAudit();
    } catch (err) {
      setBanner(err instanceof Error ? err.message : String(err));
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
      setBanner(
        `已保存 ${key} 通道配置${modeOverride ? `并切换为 ${modeOverride.toUpperCase()}` : ""}。`,
      );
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
        base_url: d?.base_url.trim() || undefined,
        default_model: d?.default_model.trim() || undefined,
        api_key: d?.api_key.trim() || undefined,
      });
      setTestResults((prev) => ({ ...prev, [key]: res }));
    } catch (err) {
      setTestResults((prev) => ({
        ...prev,
        [key]: {
          ok: false,
          provider_key: key,
          model: d?.default_model ?? "",
          latency_ms: 0,
          message: err instanceof Error ? err.message : String(err),
          reply_preview: "",
        },
      }));
    } finally {
      setTestingKey(null);
    }
  };

  const updateDraft = (key: string, patch: Partial<ProviderDraft>) => {
    setDrafts((prev) => ({
      ...prev,
      [key]: {
        base_url: prev[key]?.base_url ?? "",
        default_model: prev[key]?.default_model ?? "",
        api_key: prev[key]?.api_key ?? "",
        ...patch,
      },
    }));
  };

  const isDataScene = scene === "biz_data" || scene === "codex_analysis";
  const isRedZoneScene = isDataScene && !allowExternalSummary;

  return (
    <div className="space-y-4">
      <div className="flex flex-wrap items-start justify-between gap-3">
        <div>
          <div className="text-xs text-muted-foreground">
            L3 AI 赋能中枢 › FastAPI 原生只读数据分析 Agent · 多模型密级路由
          </div>
          <h1 className="flex items-center gap-2 text-2xl font-semibold tracking-tight">
            <Sparkles className="size-5 text-blue-600" />
            铁人 AI 统一工作台
          </h1>
          <p className="mt-1 text-xs text-muted-foreground">
            直连销售订单、应收逾期、采购毛利、MRP 齐套、BOM 巡检 5 大真实业务表并直接展示明细；支持本地 Ollama / DeepSeek / 阿里云百炼千问与 WeKnora。
          </p>
        </div>

        <div className="flex items-center gap-2">
          <Button
            size="sm"
            variant={activeTab === "chat" ? "default" : "outline"}
            onClick={() => setActiveTab("chat")}
          >
            <Bot className="size-3.5" />
            AI 分析与对话
          </Button>
          <Button
            size="sm"
            variant={activeTab === "config" ? "default" : "outline"}
            onClick={() => {
              setActiveTab("config");
              void loadOverview(false);
              void loadAudit();
            }}
          >
            <Settings2 className="size-3.5" />
            模型配置、验证与审计
          </Button>
        </div>
      </div>

      {banner && (
        <div className="rounded-xl border border-blue-200 bg-blue-50 px-3.5 py-2 text-xs text-blue-800">
          {banner}
        </div>
      )}

      {activeTab === "chat" && (
        <div className="grid grid-cols-1 gap-4 lg:grid-cols-12">
          <div className="space-y-3 lg:col-span-4">
            <div className="rounded-xl border bg-card p-3">
              <div className="mb-2 text-xs font-semibold text-foreground">
                1. 选择使用场景
              </div>
              <div className="space-y-1.5">
                {SCENES.map((sc) => (
                  <button
                    key={sc.key}
                    type="button"
                    onClick={() => setScene(sc.key)}
                    className={`w-full rounded-lg border p-2.5 text-left transition ${
                      scene === sc.key
                        ? "border-blue-500 bg-blue-50/70 dark:bg-blue-950/30"
                        : "border-border hover:bg-muted/40"
                    }`}
                  >
                    <div className="flex items-center justify-between gap-2 text-xs font-semibold">
                      <span className="flex items-center gap-1.5">
                        {sc.key === "codex_analysis" && (
                          <BarChart3 className="size-3.5 text-indigo-600" />
                        )}
                        {sc.key === "kb_qa" && (
                          <BookOpen className="size-3.5 text-emerald-600" />
                        )}
                        {sc.key === "biz_data" && (
                          <Database className="size-3.5 text-blue-600" />
                        )}
                        {sc.key === "general_chat" && (
                          <Sparkles className="size-3.5 text-amber-600" />
                        )}
                        {sc.label}
                      </span>
                      <Badge variant="outline" className="text-[10px]">
                        {sc.zoneHint}
                      </Badge>
                    </div>
                    <div className="mt-1 text-[11px] text-muted-foreground">
                      {sc.desc}
                    </div>
                  </button>
                ))}
              </div>
            </div>

            {isDataScene && (
              <div className="rounded-xl border bg-card p-3 text-xs">
                <div className="mb-1.5 flex items-center justify-between">
                  <span className="font-semibold text-foreground">
                    2. 指定查询业务表（不选则自动识别）
                  </span>
                  {selectedTools.length > 0 && (
                    <button
                      type="button"
                      className="text-[11px] text-blue-600 hover:underline"
                      onClick={() => setSelectedTools([])}
                    >
                      重置自动
                    </button>
                  )}
                </div>
                <div className="flex flex-wrap gap-1.5">
                  {(overview?.biz_tools ?? []).map((t) => {
                    const active = selectedTools.includes(t.key);
                    return (
                      <button
                        key={t.key}
                        type="button"
                        onClick={() => toggleBizTool(t.key)}
                        className={`rounded-md border px-2 py-1 text-[11px] transition ${
                          active
                            ? "border-blue-500 bg-blue-600 text-white"
                            : "border-border bg-muted/30 text-foreground hover:bg-muted"
                        }`}
                      >
                        {t.label}
                      </button>
                    );
                  })}
                </div>
              </div>
            )}

            <div className="rounded-xl border bg-card p-3 text-xs">
              <div className="mb-2 font-semibold text-foreground">
                {isDataScene ? "3." : "2."} 模型通道与数据防火墙
              </div>
              <div className="space-y-2">
                <select
                  value={provider}
                  onChange={(e) => setProvider(e.target.value as AiProviderKey)}
                  className="h-8 w-full rounded-md border bg-background px-2 text-xs"
                >
                  <option value="ollama">
                    本地 Ollama（内网红区默认 ·{" "}
                    {overview?.ollama_online ? "在线" : "离线/Mock"}）
                  </option>
                  <option value="deepseek">DeepSeek（公网绿区/脱敏）</option>
                  <option value="qwen">
                    通义千问 · 阿里云百炼（公网绿区/脱敏）
                  </option>
                </select>

                {provider === "ollama" && (
                  <div className="space-y-1">
                    <span className="text-[11px] text-muted-foreground">
                      本地 Ollama 模型
                    </span>
                    {overview && overview.ollama_models.length > 0 ? (
                      <select
                        value={modelOverride}
                        onChange={(e) => setModelOverride(e.target.value)}
                        className="h-8 w-full rounded-md border bg-background px-2 font-mono text-xs"
                      >
                        {overview.ollama_models.map((m) => (
                          <option key={m} value={m}>
                            {m}
                          </option>
                        ))}
                      </select>
                    ) : (
                      <Input
                        value={modelOverride}
                        onChange={(e) => setModelOverride(e.target.value)}
                        placeholder="如 gpt-oss:20b"
                        className="h-8 font-mono text-xs"
                      />
                    )}
                  </div>
                )}

                {isDataScene && (
                  <label className="flex items-start gap-2 rounded-lg bg-muted/40 p-2 text-[11px]">
                    <input
                      type="checkbox"
                      checked={allowExternalSummary}
                      onChange={(e) => setAllowExternalSummary(e.target.checked)}
                      className="mt-0.5 size-3.5 accent-blue-600"
                    />
                    <span>
                      允许将<strong>脱敏汇总 KPI</strong>发往 DeepSeek / 百炼千问分析（客户明细绝不外发，仍在本机直接展示）
                    </span>
                  </label>
                )}

                <div
                  className={`flex items-center gap-2 rounded-lg px-2.5 py-2 text-[11px] ${
                    isRedZoneScene
                      ? "bg-red-50 text-red-800 dark:bg-red-950/30 dark:text-red-300"
                      : "bg-emerald-50 text-emerald-800 dark:bg-emerald-950/30 dark:text-emerald-300"
                  }`}
                >
                  {isRedZoneScene ? (
                    <>
                      <ShieldAlert className="size-4 shrink-0" />
                      <span>红区保护已启用：内部业务数据 100% 不出内网</span>
                    </>
                  ) : (
                    <>
                      <ShieldCheck className="size-4 shrink-0" />
                      <span>绿区/脱敏模式：支持 DeepSeek / 百炼千问 / Ollama</span>
                    </>
                  )}
                </div>
              </div>
            </div>
          </div>

          <div className="flex min-h-[580px] flex-col rounded-xl border bg-card lg:col-span-8">
            <div className="flex-1 space-y-4 overflow-y-auto p-4">
              {messages.length === 0 ? (
                <div className="space-y-4 py-8 text-center">
                  <div className="mx-auto flex size-12 items-center justify-center rounded-2xl bg-blue-50 text-blue-600">
                    <BarChart3 className="size-6" />
                  </div>
                  <div>
                    <div className="text-base font-semibold">
                      FastAPI 原生只读数据分析 Agent 已就绪
                    </div>
                    <p className="mt-1 text-xs text-muted-foreground">
                      直接查询销售订单、应收逾期、采购毛利、MRP 齐套、BOM 巡检 5 大真实表，既给分析建议又直接展示真实明细表。
                    </p>
                  </div>
                  <div className="mx-auto grid max-w-xl grid-cols-1 gap-2 text-left">
                    {QUICK_PROMPTS[scene].map((q) => (
                      <button
                        key={q}
                        type="button"
                        onClick={() => void handleSend(q)}
                        className="rounded-xl border bg-muted/20 px-3.5 py-2.5 text-xs text-foreground transition hover:border-blue-400 hover:bg-blue-50/50"
                      >
                        💬 {q}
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
                      className={`rounded-2xl px-3.5 py-2.5 text-xs leading-relaxed ${
                        msg.role === "user"
                          ? "max-w-[85%] bg-blue-600 text-white"
                          : "w-full border bg-muted/20 text-foreground"
                      }`}
                    >
                      {msg.meta?.firewall_note && (
                        <div className="mb-2 rounded-md bg-amber-100 px-2.5 py-1.5 text-[11px] text-amber-900">
                          🛡️ {msg.meta.firewall_note}
                        </div>
                      )}
                      <div className="whitespace-pre-wrap">{msg.text}</div>

                      {/* 直接渲染查出的真实业务明细表 */}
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

                      {msg.meta && (
                        <div className="mt-2.5 flex flex-wrap items-center gap-1.5 border-t border-border/60 pt-2 text-[10px] text-muted-foreground">
                          <Badge variant="outline" className="text-[10px]">
                            {msg.meta.provider_key} / {msg.meta.model_name}
                          </Badge>
                          <Badge variant="secondary" className="text-[10px]">
                            {msg.meta.execution_mode.toUpperCase()}
                          </Badge>
                          <span>耗时 {msg.meta.latency_ms}ms</span>
                          {msg.meta.tools_used.length > 0 && (
                            <span>
                              已查表：{msg.meta.tools_used.join(", ")}
                            </span>
                          )}
                        </div>
                      )}
                    </div>
                  </div>
                ))
              )}
            </div>

            <div className="border-t p-3">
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
                  placeholder="输入分析问题（如：查应收逾期 Top 10 与低毛利订单，并给催收建议）..."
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
        <div className="space-y-4">
          <div className="grid grid-cols-1 gap-3 lg:grid-cols-2">
            {(overview?.providers ?? []).map((p) => {
              const d = drafts[p.provider_key] ?? {
                base_url: p.base_url,
                default_model: p.default_model,
                api_key: "",
              };
              const needsApiKey =
                p.provider_key === "deepseek" ||
                p.provider_key === "qwen" ||
                p.provider_key === "weknora";
              const testRes = testResults[p.provider_key];
              return (
                <div
                  key={p.provider_key}
                  className="rounded-xl border bg-card p-4 text-xs shadow-xs"
                >
                  <div className="flex flex-wrap items-center justify-between gap-2">
                    <div className="font-semibold text-foreground">
                      {p.display_name}
                    </div>
                    <div className="flex items-center gap-1.5">
                      <Badge
                        variant={p.mode === "live" ? "default" : "secondary"}
                      >
                        {p.mode.toUpperCase()}
                      </Badge>
                      {p.api_key_configured ? (
                        <Badge
                          variant="outline"
                          className="border-emerald-300 text-emerald-700"
                        >
                          已就绪 {p.api_key_masked ? `(${p.api_key_masked})` : ""}
                        </Badge>
                      ) : (
                        <Badge
                          variant="outline"
                          className="border-amber-300 text-amber-700"
                        >
                          待配置
                        </Badge>
                      )}
                    </div>
                  </div>

                  <div className="mt-3 space-y-2">
                    <label className="block space-y-1">
                      <span className="text-[11px] text-muted-foreground">
                        API Base URL
                      </span>
                      <Input
                        value={d.base_url}
                        onChange={(e) =>
                          updateDraft(p.provider_key, {
                            base_url: e.target.value,
                          })
                        }
                        className="h-8 font-mono text-xs"
                      />
                    </label>

                    <label className="block space-y-1">
                      <span className="text-[11px] text-muted-foreground">
                        默认模型名（{MODEL_HINTS[p.provider_key] ?? ""}）
                      </span>
                      <Input
                        value={d.default_model}
                        onChange={(e) =>
                          updateDraft(p.provider_key, {
                            default_model: e.target.value,
                          })
                        }
                        className="h-8 font-mono text-xs"
                      />
                    </label>

                    {needsApiKey && (
                      <label className="block space-y-1">
                        <span className="text-[11px] text-muted-foreground">
                          API Key（留空保持已存密钥不变；脱敏存储不回显明文）
                        </span>
                        <Input
                          type="password"
                          value={d.api_key}
                          onChange={(e) =>
                            updateDraft(p.provider_key, {
                              api_key: e.target.value,
                            })
                          }
                          placeholder={
                            p.api_key_masked
                              ? `当前已配置：${p.api_key_masked}`
                              : "输入 API Key (sk-...)"
                          }
                          className="h-8 font-mono text-xs"
                        />
                      </label>
                    )}

                    {p.detected_models.length > 0 && (
                      <div className="rounded-md bg-blue-50/70 px-2.5 py-1.5 text-[11px] text-blue-800">
                        检测到本机 Ollama 模型：{p.detected_models.join(", ")}
                      </div>
                    )}

                    {testRes && (
                      <div
                        className={`flex items-start gap-2 rounded-lg border px-2.5 py-2 text-[11px] ${
                          testRes.ok
                            ? "border-emerald-200 bg-emerald-50 text-emerald-800"
                            : "border-red-200 bg-red-50 text-red-800"
                        }`}
                      >
                        {testRes.ok ? (
                          <CheckCircle2 className="mt-0.5 size-3.5 shrink-0" />
                        ) : (
                          <XCircle className="mt-0.5 size-3.5 shrink-0" />
                        )}
                        <div className="min-w-0">
                          <div className="font-medium">{testRes.message}</div>
                          {testRes.reply_preview && (
                            <div className="mt-0.5 font-mono text-[10px] opacity-80">
                              返回示例：{testRes.reply_preview}
                            </div>
                          )}
                        </div>
                      </div>
                    )}
                  </div>

                  <div className="mt-3 flex flex-wrap items-center justify-between gap-2 border-t pt-3">
                    <div className="flex items-center gap-1.5">
                      <Button
                        size="sm"
                        variant={p.mode === "mock" ? "default" : "outline"}
                        disabled={savingKey === p.provider_key}
                        onClick={() =>
                          void handleSaveProvider(p.provider_key, "mock")
                        }
                      >
                        Mock 演练
                      </Button>
                      <Button
                        size="sm"
                        variant={p.mode === "live" ? "default" : "outline"}
                        disabled={savingKey === p.provider_key}
                        onClick={() =>
                          void handleSaveProvider(p.provider_key, "live")
                        }
                      >
                        Live 直连
                      </Button>
                    </div>

                    <div className="flex items-center gap-1.5">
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
                        测试连通
                      </Button>
                      <Button
                        size="sm"
                        disabled={savingKey === p.provider_key}
                        onClick={() => void handleSaveProvider(p.provider_key)}
                      >
                        <Save className="size-3.5" />
                        保存配置
                      </Button>
                    </div>
                  </div>
                </div>
              );
            })}
          </div>

          <div className="rounded-xl border bg-card p-3.5">
            <div className="mb-2 text-xs font-semibold">
              最近 30 条 AI 密级路由与查表审计日志
            </div>
            <div className="overflow-x-auto">
              <table className="w-full text-left text-[11px]">
                <thead className="border-b text-muted-foreground">
                  <tr>
                    <th className="py-1.5 pr-3">时间</th>
                    <th className="py-1.5 pr-3">用户</th>
                    <th className="py-1.5 pr-3">场景 / 密级</th>
                    <th className="py-1.5 pr-3">通道 / 模式</th>
                    <th className="py-1.5 pr-3">已查业务表</th>
                    <th className="py-1.5 pr-3">问题摘要</th>
                    <th className="py-1.5 text-right">耗时</th>
                  </tr>
                </thead>
                <tbody className="divide-y">
                  {auditLogs.map((log) => (
                    <tr key={log.id}>
                      <td className="py-1.5 pr-3 font-mono text-[10px] text-muted-foreground">
                        {log.created_at
                          ? new Date(log.created_at).toLocaleString("zh-CN")
                          : "-"}
                      </td>
                      <td className="py-1.5 pr-3">{log.user_name}</td>
                      <td className="py-1.5 pr-3">
                        {log.scene} · {log.data_zone}
                      </td>
                      <td className="py-1.5 pr-3 font-mono">
                        {log.provider_key} ({log.execution_mode})
                      </td>
                      <td className="py-1.5 pr-3 font-mono text-[10px]">
                        {log.tools_used.join(", ") || "-"}
                      </td>
                      <td className="max-w-xs truncate py-1.5 pr-3">
                        {log.prompt_preview}
                      </td>
                      <td className="py-1.5 text-right font-mono">
                        {log.latency_ms}ms
                      </td>
                    </tr>
                  ))}
                  {auditLogs.length === 0 && (
                    <tr>
                      <td
                        colSpan={7}
                        className="py-4 text-center text-muted-foreground"
                      >
                        暂无调用记录，发送一条分析提问后即可在此看到完整审计。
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
'''


def main() -> None:
    print("升级 /ai-hub 为 FastAPI 原生 5 大业务表只读数据分析 Agent...")
    write_file("api/app/services/ai_hub_service.py", AI_HUB_SERVICE_PY)
    write_file("api/app/routers/ai_hub.py", AI_HUB_ROUTER_PY)
    write_file("web/src/api/aiHub.ts", WEB_API_AI_HUB_TS)
    write_file("web/src/pages/ai-hub/index.tsx", WEB_AI_HUB_PAGE_TSX)
    print("\n✅ 升级完成！请执行：")
    print("  cd api && uv run ruff check . && cd ../web && pnpm build")


if __name__ == "__main__":
    main()