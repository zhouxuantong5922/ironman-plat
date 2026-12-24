"""铁人 AI 统一工作台服务：FastAPI 原生只读业务数据分析 Agent + 多模型密级路由 + WeKnora。"""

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

# 可扩展知识库注册表：后续新增 WeKnora 分库 / Docmost / NAS 文档库只需在此追加或读库
KB_SOURCE_CATALOG: list[dict[str, str]] = [
    {
        "key": "weknora_main",
        "label": "WeKnora 企业知识库",
        "engine": "weknora",
        "desc": "内网 WeKnora 主库（未配 Key 时自动降级消防国标库）",
    },
    {
        "key": "builtin_fire_gb",
        "label": "离线消防国标摘要（内置示例）",
        "engine": "builtin",
        "desc": "纯本地静态内置 4 条核心条款，不联网；WeKnora 配通后可移除",
    },
    {
        "key": "docmost_sop",
        "label": "Docmost 制度与 SOP 库",
        "engine": "docmost",
        "desc": "预留扩展接口：后续接入内网 Docmost 制度/工艺文档检索",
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
    # [AI_HUB_DDL_GUARD] 幂等兜底建表与补字段，避免生产库缺表/缺 extra_json 导致 500
    await db.execute(
        text(
            """
            CREATE TABLE IF NOT EXISTS sys_ai_provider_configs (
                provider_key VARCHAR(32) PRIMARY KEY,
                display_name VARCHAR(80) NOT NULL,
                mode VARCHAR(16) NOT NULL DEFAULT 'mock',
                base_url VARCHAR(255) NOT NULL DEFAULT '',
                default_model VARCHAR(120) NOT NULL DEFAULT '',
                data_zone VARCHAR(24) NOT NULL DEFAULT 'green_public',
                enabled BOOLEAN NOT NULL DEFAULT TRUE,
                extra_json TEXT NOT NULL DEFAULT '{}',
                updated_by VARCHAR(80) NOT NULL DEFAULT 'system',
                updated_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
            )
            """
        )
    )
    await db.execute(
        text(
            """
            ALTER TABLE sys_ai_provider_configs
                ADD COLUMN IF NOT EXISTS extra_json TEXT NOT NULL DEFAULT '{}',
                ADD COLUMN IF NOT EXISTS updated_by VARCHAR(80) NOT NULL DEFAULT 'system',
                ADD COLUMN IF NOT EXISTS updated_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
            """
        )
    )
    await db.execute(
        text(
            """
            CREATE TABLE IF NOT EXISTS sys_ai_audit_logs (
                id VARCHAR(64) PRIMARY KEY,
                user_id VARCHAR(80) NOT NULL DEFAULT 'anonymous',
                user_name VARCHAR(80) NOT NULL DEFAULT '未命名用户',
                department_name VARCHAR(80) NOT NULL DEFAULT '',
                scene VARCHAR(32) NOT NULL DEFAULT 'general_chat',
                data_zone VARCHAR(24) NOT NULL DEFAULT 'green_public',
                provider_key VARCHAR(32) NOT NULL DEFAULT 'mock',
                model_name VARCHAR(120) NOT NULL DEFAULT '',
                execution_mode VARCHAR(16) NOT NULL DEFAULT 'mock',
                tools_used_json TEXT NOT NULL DEFAULT '[]',
                prompt_preview TEXT NOT NULL DEFAULT '',
                response_preview TEXT NOT NULL DEFAULT '',
                latency_ms INTEGER NOT NULL DEFAULT 0,
                status VARCHAR(24) NOT NULL DEFAULT 'ok',
                error_message TEXT,
                created_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
            )
            """
        )
    )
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

    wk_row = next((p for p in providers if p["provider_key"] == "weknora"), None)
    wk_live = bool(wk_row and wk_row["mode"] == "live" and wk_row["api_key_configured"])
    kb_sources = [
        {
            **kb,
            "status": (
                "live"
                if (kb["engine"] == "weknora" and wk_live) or kb["engine"] == "builtin"
                else ("fallback" if kb["engine"] == "weknora" else "planned")
            ),
        }
        for kb in KB_SOURCE_CATALOG
    ]
    return {
        "providers": providers,
        "ollama_online": ollama_online,
        "ollama_models": ollama_models,
        "biz_tools": BIZ_TOOL_CATALOG,
        "kb_sources": kb_sources,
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
                        **({"enable_thinking": False} if provider_key == "qwen" else {}),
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
        except Exception as exc:  # noqa: BLE001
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
        except Exception as exc:  # noqa: BLE001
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
                        0
                    ) AS rev,
                    COALESCE(
                        SUM(dyn_mrp_mat_cost::double precision)
                        FILTER (WHERE cost_basis <> 'missing'),
                        0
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
) -> tuple[list[str], list[dict[str, Any]], list[dict[str, Any]]]:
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
    label_map = {t["key"]: t["label"] for t in BIZ_TOOL_CATALOG}
    used: list[str] = []
    tables: list[dict[str, Any]] = []
    traces: list[dict[str, Any]] = []
    for key in selected:
        fn = query_map.get(key)
        if not fn:
            continue
        t_q = time.monotonic()
        label = label_map.get(key, key)
        try:
            async with db.begin_nested():
                tbl = await fn(db)
            dur = int((time.monotonic() - t_q) * 1000)
            used.append(key)
            tables.append(tbl)
            traces.append(
                {
                    "stage": "data_source",
                    "label": f"数据源 · {label}",
                    "status": "ok",
                    "duration_ms": dur,
                    "detail": f"查询成功，返回 {len(tbl['rows'])} 行明细",
                }
            )
        except Exception as exc:  # noqa: BLE001
            dur = int((time.monotonic() - t_q) * 1000)
            err_msg = str(exc).splitlines()[0][:180]
            logger.warning("只读业务工具 %s 查询跳过: %s", key, err_msg)
            traces.append(
                {
                    "stage": "data_source",
                    "label": f"数据源 · {label}",
                    "status": "error",
                    "duration_ms": dur,
                    "detail": f"查表失败（已通过 SAVEPOINT 隔离跳过）：{err_msg}",
                }
            )
    return used, tables, traces


async def _search_kb(
    weknora_row: Any,
    question: str,
    selected_kbs: list[str] | None = None,
) -> tuple[str, list[dict[str, Any]]]:
    kb_keys = selected_kbs or ["weknora_main"]
    use_weknora = "weknora_main" in kb_keys
    if not use_weknora and "builtin_fire_gb" in kb_keys:
        q_lower = question.lower()
        matched = [
            {"doc": item["doc"], "summary": item["summary"]}
            for item in BUILTIN_FIRE_KB
            if any(t.lower() in q_lower for t in item["tags"])
        ]
        if not matched:
            matched = [
                {"doc": item["doc"], "summary": item["summary"]}
                for item in BUILTIN_FIRE_KB[:3]
            ]
        return "builtin_fire_gb", matched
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


def _sse_event(event: str, payload: dict[str, Any]) -> str:
    return f"event: {event}\ndata: {json.dumps(payload, ensure_ascii=False)}\n\n"


async def _call_llm(
    provider_row: Any,
    model_override: str | None,
    system_prompt: str,
    user_prompt: str,
    history_messages: list[dict[str, str]] | None = None,
    allow_web_search: bool = False,
    enable_thinking: bool = False,
) -> tuple[str, str, str]:
    pkey = provider_row.provider_key
    mode = provider_row.mode
    base_url = str(provider_row.base_url).rstrip("/")
    model = (model_override or "").strip() or str(provider_row.default_model)
    extra = _parse_extra(provider_row.extra_json)

    if mode != "live":
        return "", model, "mock"

    messages = [
        {"role": "system", "content": system_prompt},
        *(history_messages or []),
        {"role": "user", "content": user_prompt},
    ]

    if pkey == "ollama":
        try:
            async with httpx.AsyncClient(trust_env=False, timeout=90.0) as client:
                payload: dict[str, Any] = {
                    "model": model,
                    "stream": False,
                    "think": (
                        "low"
                        if (not enable_thinking and "gpt-oss" in model.lower())
                        else bool(enable_thinking)
                    ),
                    "messages": messages,
                }
                resp = await client.post(f"{base_url}/api/chat", json=payload)
                if resp.status_code == 400:
                    payload.pop("think", None)
                    resp = await client.post(f"{base_url}/api/chat", json=payload)
                resp.raise_for_status()
                data = resp.json()
                content = str((data.get("message") or {}).get("content") or "").strip()
                if content:
                    return content, model, "live"
        except Exception as exc:  # noqa: BLE001
            return f"（本地 Ollama 调用异常：{exc}，已自动展示真实查表汇总）", model, "mock"

    if pkey in ("deepseek", "qwen"):
        api_key = _effective_api_key(pkey, extra)
        if not api_key:
            return "", model, "mock"
        req_payload: dict[str, Any] = {
            "model": model,
            "temperature": 0.25,
            "messages": messages,
        }
        if pkey == "qwen":
            req_payload["enable_thinking"] = bool(enable_thinking)
            if allow_web_search:
                req_payload["enable_search"] = True
        try:
            async with httpx.AsyncClient(trust_env=False, timeout=120.0) as client:
                resp = await client.post(
                    f"{base_url}/chat/completions",
                    headers={
                        "Authorization": f"Bearer {api_key}",
                        "Content-Type": "application/json",
                    },
                    json=req_payload,
                )
                resp.raise_for_status()
                data = resp.json()
                choices = data.get("choices") or []
                if choices:
                    content = str((choices[0].get("message") or {}).get("content") or "").strip()
                    if content:
                        return content, model, "live"
        except Exception as exc:  # noqa: BLE001
            return f"（{pkey} 调用异常：{exc}，已自动展示真实查表汇总）", model, "mock"

    return "", model, "mock"


async def _stream_llm(
    provider_row: Any,
    model_override: str | None,
    system_prompt: str,
    user_prompt: str,
    history_messages: list[dict[str, str]] | None = None,
    allow_web_search: bool = False,
    enable_thinking: bool = False,
) -> AsyncIterator[tuple[str, str]]:
    """流式调用 Ollama / DeepSeek / 百炼 Qwen，按块产出 (kind, text)。
    kind 取值: 'reasoning' | 'delta' | 'error'
    """
    pkey = provider_row.provider_key
    mode = provider_row.mode
    base_url = str(provider_row.base_url).rstrip("/")
    model = (model_override or "").strip() or str(provider_row.default_model)
    extra = _parse_extra(provider_row.extra_json)

    if mode != "live":
        return

    messages = [
        {"role": "system", "content": system_prompt},
        *(history_messages or []),
        {"role": "user", "content": user_prompt},
    ]
    stream_timeout = httpx.Timeout(connect=15.0, read=180.0, write=30.0, pool=15.0)

    if pkey == "ollama":
        for include_think in (True, False):
            payload: dict[str, Any] = {
                "model": model,
                "stream": True,
                "messages": messages,
            }
            if include_think:
                payload["think"] = (
                    "low"
                    if (not enable_thinking and "gpt-oss" in model.lower())
                    else bool(enable_thinking)
                )
            try:
                async with (
                    httpx.AsyncClient(trust_env=False, timeout=stream_timeout) as client,
                    client.stream(
                        "POST",
                        f"{base_url}/api/chat",
                        json=payload,
                    ) as resp,
                ):
                    if resp.status_code == 400 and include_think:
                        continue
                    resp.raise_for_status()
                    async for line in resp.aiter_lines():
                        line = line.strip()
                        if not line:
                            continue
                        try:
                            chunk = json.loads(line)
                        except ValueError:
                            continue
                        msg = chunk.get("message") or {}
                        thinking_part = str(msg.get("thinking") or "")
                        content_part = str(msg.get("content") or "")
                        if thinking_part:
                            yield ("reasoning", thinking_part)
                        if content_part:
                            yield ("delta", content_part)
                        if chunk.get("done"):
                            break
                return
            except Exception as exc:  # noqa: BLE001
                yield ("error", f"（本地 Ollama 流式调用异常：{exc}，已自动展示真实查表汇总）")
                return

    if pkey in ("deepseek", "qwen"):
        api_key = _effective_api_key(pkey, extra)
        if not api_key:
            return
        req_payload: dict[str, Any] = {
            "model": model,
            "temperature": 0.25,
            "stream": True,
            "messages": messages,
        }
        if pkey == "qwen":
            req_payload["enable_thinking"] = bool(enable_thinking)
            if allow_web_search:
                req_payload["enable_search"] = True
        try:
            async with (
                httpx.AsyncClient(trust_env=False, timeout=stream_timeout) as client,
                client.stream(
                    "POST",
                    f"{base_url}/chat/completions",
                    headers={
                        "Authorization": f"Bearer {api_key}",
                        "Content-Type": "application/json",
                    },
                    json=req_payload,
                ) as resp,
            ):
                if resp.status_code != 200:
                    err_body = (await resp.aread()).decode("utf-8", errors="ignore")[:240]
                    yield ("error", f"（{pkey} 流式调用 HTTP {resp.status_code}：{err_body}）")
                    return
                async for raw_line in resp.aiter_lines():
                    line = raw_line.strip()
                    if not line or not line.startswith("data:"):
                        continue
                    data_str = line[5:].strip()
                    if data_str == "[DONE]":
                        break
                    try:
                        chunk = json.loads(data_str)
                    except ValueError:
                        continue
                    choices = chunk.get("choices") or []
                    if not choices:
                        continue
                    delta = choices[0].get("delta") or {}
                    reasoning_part = str(delta.get("reasoning_content") or "")
                    content_part = str(delta.get("content") or "")
                    if reasoning_part:
                        yield ("reasoning", reasoning_part)
                    if content_part:
                        yield ("delta", content_part)
        except Exception as exc:  # noqa: BLE001
            yield ("error", f"（{pkey} 流式调用异常：{exc}，已自动展示真实查表汇总）")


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
                
                    f"【{tbl['title']}】\nKPI：{kpi_line}\n"
                    f"列：{' | '.join(tbl['columns'])}\n"
                    f"前 8 行真实明细：\n{sample_rows or '  （当前表无明细记录）'}"
                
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
    session_id: str | None = None,
    attachments: list[dict[str, str]] | None = None,
    selected_kbs: list[str] | None = None,
    allow_web_search: bool = False,
    enable_thinking: bool = False,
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
    trace: list[dict[str, Any]] = [
        {
            "stage": "firewall",
            "label": "路由与密级校验",
            "status": "warn" if firewall_note else "ok",
            "duration_ms": 0,
            "detail": (
                firewall_note
                if firewall_note
                else f"密级={data_zone}，目标通道={effective_provider}"
            ),
        }
    ]

    t_db = time.monotonic()
    if scene == "kb_qa" or (selected_kbs and len(selected_kbs) > 0):
        t_kb = time.monotonic()
        kb_source, hits = await _search_kb(
            row_map["weknora"],
            question,
            selected_kbs=selected_kbs,
        )
        tools_used.append(kb_source)
        citations = hits
        kb_label_map = {k["key"]: k["label"] for k in KB_SOURCE_CATALOG}
        kb_names = "、".join(
            kb_label_map.get(k, k) for k in (selected_kbs or ["weknora_main"])
        )
        trace.append(
            {
                "stage": "data_source",
                "label": f"知识库检索 · {kb_names}",
                "status": "ok",
                "duration_ms": int((time.monotonic() - t_kb) * 1000),
                "detail": f"实际通道 {kb_source}，命中 {len(hits)} 条知识片段",
            }
        )
        context_blocks.append(
            f"检索到的知识库（{kb_names}）片段：\n"
            + "\n".join(f"- 【{h['doc']}】{h['summary']}" for h in hits)
        )
    if scene in ("biz_data", "codex_analysis"):
        tools_used_biz, tables, db_traces = await _collect_biz_tables(
            db,
            question,
            selected_tools,
        )
        tools_used.extend(tools_used_biz)
        trace.extend(db_traces)
        anonymize = data_zone == "yellow_summary" and effective_provider in ("deepseek", "qwen")
        if tables:
            context_blocks.append(
                _build_llm_context_from_tables(tables, anonymize_for_external=anonymize)
            )
    db_ms = int((time.monotonic() - t_db) * 1000)

    if attachments:
        for att in attachments[:3]:
            aname = str(att.get("name") or "附件")
            acontent = str(att.get("content") or "")[:12000]
            if acontent:
                context_blocks.append(f"【用户上传附件：{aname}】\n{acontent}")
                trace.append(
                    {
                        "stage": "data_source",
                        "label": f"上传附件 · {aname}",
                        "status": "ok",
                        "duration_ms": 0,
                        "detail": f"已注入 {len(acontent)} 字符上下文",
                    }
                )

    system_prompt = (
        "你是上海铁人消防成套设备有限公司的「铁人 AI 原生数据分析 Agent」。"
        "请基于下方真实数据库查询结果、用户上传文件或知识片段，直接输出简洁、务实的管理结论、异常点与下一步行动建议，"
        "严禁编造数字。明细表格已在前端页面直接渲染，无需重复抄写整张表。"
    )
    user_prompt = question
    if context_blocks:
        user_prompt = "\n\n".join(context_blocks) + f"\n\n用户问题：{question}"

    uid = _resolve_user_id(user)
    history_messages: list[dict[str, str]] = []
    if session_id:
        history_messages = await _load_recent_history(db, session_id=session_id, user_id=uid)

    effective_web_search = bool(allow_web_search and data_zone != "red_internal")
    if allow_web_search and data_zone == "red_internal":
        trace.append(
            {
                "stage": "firewall",
                "label": "联网控制",
                "status": "warn",
                "duration_ms": 0,
                "detail": "当前处于红区内部明细模式，防火墙已强制关闭联网搜索",
            }
        )
    elif effective_web_search:
        web_msg = (
            "已启用阿里云百炼原生联网搜索（enable_search=true）"
            if effective_provider == "qwen"
            else f"已开启联网开关（{effective_provider} 接口无内置搜索引擎，如需实时搜公网建议切百炼千问）"
        )
        trace.append(
            {
                "stage": "firewall",
                "label": "联网控制",
                "status": "ok" if effective_provider == "qwen" else "warn",
                "duration_ms": 0,
                "detail": web_msg,
            }
        )
    else:
        trace.append(
            {
                "stage": "firewall",
                "label": "联网控制",
                "status": "ok",
                "duration_ms": 0,
                "detail": "联网搜索：已关闭（仅使用本地数据库 / 内网知识库 / 模型已有知识）",
            }
        )

    t_llm = time.monotonic()
    reply_text, actual_model, exec_mode = await _call_llm(
        row_map[effective_provider],
        model_override,
        system_prompt,
        user_prompt,
        history_messages=history_messages,
        allow_web_search=effective_web_search,
        enable_thinking=enable_thinking,
    )
    llm_ms = int((time.monotonic() - t_llm) * 1000)
    llm_status = "ok" if exec_mode == "live" else "warn"
    llm_detail = (
        f"模型 {actual_model} 实时推理成功"
        if exec_mode == "live"
        else (reply_text[:140] if reply_text else f"通道 {effective_provider} 为 Mock 或未就绪，已走规则汇总")
    )
    trace.append(
        {
            "stage": "model",
            "label": f"大模型推理 · {effective_provider}/{actual_model}",
            "status": llm_status,
            "duration_ms": llm_ms,
            "detail": llm_detail,
        }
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
    try:
        async with db.begin_nested():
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
    except Exception as exc:  # noqa: BLE001
        logger.warning("AI 审计日志落库跳过: %s", exc)
        trace.append(
            {
                "stage": "audit",
                "label": "审计日志落库",
                "status": "warn",
                "duration_ms": 0,
                "detail": f"审计记录跳过：{str(exc).splitlines()[0][:120]}",
            }
        )

    response_payload: dict[str, Any] = {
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
        "timing_ms": {
            "db_ms": db_ms,
            "llm_ms": llm_ms,
            "total_ms": latency_ms,
        },
        "trace": trace,
    }

    saved_session_id, saved_title = await _persist_chat_turn(
        db,
        session_id=session_id,
        user=user,
        scene=scene,
        provider_key=effective_provider,
        question=question,
        assistant_reply=reply_text,
        assistant_meta=response_payload,
    )
    response_payload["session_id"] = saved_session_id
    response_payload["session_title"] = saved_title
    return response_payload


async def stream_ai_chat(
    db: AsyncSession,
    *,
    question: str,
    scene: str,
    provider_key: str,
    model_override: str | None,
    allow_external_summary: bool,
    selected_tools: list[str] | None,
    user: dict[str, Any],
    session_id: str | None = None,
    attachments: list[dict[str, str]] | None = None,
    selected_kbs: list[str] | None = None,
    allow_web_search: bool = False,
    enable_thinking: bool = False,
) -> AsyncIterator[str]:
    """SSE 流式 AI 问答：先下发业务表/防火墙上下文，再逐块流式输出思考与正文，最后落库审计与历史。"""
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

    provider_row = row_map[effective_provider]
    actual_model = (model_override or "").strip() or str(provider_row.default_model)

    tools_used: list[str] = []
    citations: list[dict[str, Any]] = []
    tables: list[dict[str, Any]] = []
    context_blocks: list[str] = []
    trace: list[dict[str, Any]] = [
        {
            "stage": "firewall",
            "label": "路由与密级校验",
            "status": "warn" if firewall_note else "ok",
            "duration_ms": 0,
            "detail": (
                firewall_note
                if firewall_note
                else f"密级={data_zone}，目标通道={effective_provider}"
            ),
        }
    ]

    t_db = time.monotonic()
    if scene == "kb_qa" or (selected_kbs and len(selected_kbs) > 0):
        t_kb = time.monotonic()
        kb_source, hits = await _search_kb(
            row_map["weknora"],
            question,
            selected_kbs=selected_kbs,
        )
        tools_used.append(kb_source)
        citations = hits
        kb_label_map = {k["key"]: k["label"] for k in KB_SOURCE_CATALOG}
        kb_names = "、".join(
            kb_label_map.get(k, k) for k in (selected_kbs or ["weknora_main"])
        )
        trace.append(
            {
                "stage": "data_source",
                "label": f"知识库检索 · {kb_names}",
                "status": "ok",
                "duration_ms": int((time.monotonic() - t_kb) * 1000),
                "detail": f"实际通道 {kb_source}，命中 {len(hits)} 条知识片段",
            }
        )
        context_blocks.append(
            f"检索到的知识库（{kb_names}）片段：\n"
            + "\n".join(f"- 【{h['doc']}】{h['summary']}" for h in hits)
        )
    if scene in ("biz_data", "codex_analysis"):
        tools_used_biz, tables, db_traces = await _collect_biz_tables(
            db,
            question,
            selected_tools,
        )
        tools_used.extend(tools_used_biz)
        trace.extend(db_traces)
        anonymize = data_zone == "yellow_summary" and effective_provider in ("deepseek", "qwen")
        if tables:
            context_blocks.append(
                _build_llm_context_from_tables(tables, anonymize_for_external=anonymize)
            )
    db_ms = int((time.monotonic() - t_db) * 1000)

    if attachments:
        for att in attachments[:3]:
            aname = str(att.get("name") or "附件")
            acontent = str(att.get("content") or "")[:12000]
            if acontent:
                context_blocks.append(f"【用户上传附件：{aname}】\n{acontent}")
                trace.append(
                    {
                        "stage": "data_source",
                        "label": f"上传附件 · {aname}",
                        "status": "ok",
                        "duration_ms": 0,
                        "detail": f"已注入 {len(acontent)} 字符上下文",
                    }
                )

    system_prompt = (
        "你是上海铁人消防成套设备有限公司的「铁人 AI 原生数据分析 Agent」。"
        "请基于下方真实数据库查询结果、用户上传文件或知识片段，直接输出简洁、务实的管理结论、异常点与下一步行动建议，"
        "严禁编造数字。明细表格已在前端页面直接渲染，无需重复抄写整张表。"
    )
    user_prompt = question
    if context_blocks:
        user_prompt = "\n\n".join(context_blocks) + f"\n\n用户问题：{question}"

    uid = _resolve_user_id(user)
    history_messages: list[dict[str, str]] = []
    if session_id:
        history_messages = await _load_recent_history(db, session_id=session_id, user_id=uid)

    effective_web_search = bool(allow_web_search and data_zone != "red_internal")
    if allow_web_search and data_zone == "red_internal":
        trace.append(
            {
                "stage": "firewall",
                "label": "联网控制",
                "status": "warn",
                "duration_ms": 0,
                "detail": "当前处于红区内部明细模式，防火墙已强制关闭联网搜索",
            }
        )
    elif effective_web_search:
        web_msg = (
            "已启用阿里云百炼原生联网搜索（enable_search=true）"
            if effective_provider == "qwen"
            else f"已开启联网开关（{effective_provider} 接口无内置搜索引擎，如需实时搜公网建议切百炼千问）"
        )
        trace.append(
            {
                "stage": "firewall",
                "label": "联网控制",
                "status": "ok" if effective_provider == "qwen" else "warn",
                "duration_ms": 0,
                "detail": web_msg,
            }
        )
    else:
        trace.append(
            {
                "stage": "firewall",
                "label": "联网控制",
                "status": "ok",
                "duration_ms": 0,
                "detail": "联网搜索：已关闭（仅使用本地数据库 / 内网知识库 / 模型已有知识）",
            }
        )

    trace.append(
        {
            "stage": "model",
            "label": "深度思考控制",
            "status": "ok",
            "duration_ms": 0,
            "detail": (
                "已开启深度思考（流式展示思考过程）"
                if enable_thinking
                else "已显式关闭深度思考（快速流式直出）"
            ),
        }
    )

    # 先仅推送路由、防火墙提示与已触发工具列表；业务明细表待模型分析完成后随 event: done 统一展示
    yield _sse_event(
        "init",
        {
            "scene": scene,
            "data_zone": data_zone,
            "provider_key": effective_provider,
            "model_name": actual_model,
            "firewall_note": firewall_note,
            "tools_used": tools_used,
            "citations": [],
            "tables": [],
        },
    )

    t_llm = time.monotonic()
    reply_chunks: list[str] = []
    reasoning_chunks: list[str] = []
    stream_error: str | None = None

    if provider_row.mode == "live":
        async for kind, text_part in _stream_llm(
            provider_row,
            model_override,
            system_prompt,
            user_prompt,
            history_messages=history_messages,
            allow_web_search=effective_web_search,
            enable_thinking=enable_thinking,
        ):
            if kind == "reasoning" and enable_thinking:
                reasoning_chunks.append(text_part)
                yield _sse_event("reasoning", {"text": text_part})
            elif kind == "delta":
                reply_chunks.append(text_part)
                yield _sse_event("delta", {"text": text_part})
            elif kind == "error":
                stream_error = text_part

    llm_ms = int((time.monotonic() - t_llm) * 1000)
    reply_text = "".join(reply_chunks).strip()
    reasoning_text = "".join(reasoning_chunks).strip()
    exec_mode = "live" if reply_text and not stream_error else "mock"

    llm_status = "ok" if exec_mode == "live" else "warn"
    llm_detail = (
        f"模型 {actual_model} 流式推理成功（思考={'开' if enable_thinking else '关'}）"
        if exec_mode == "live"
        else (stream_error[:140] if stream_error else f"通道 {effective_provider} 为 Mock 或未就绪，已走规则汇总")
    )
    trace.append(
        {
            "stage": "model",
            "label": f"大模型流式推理 · {effective_provider}/{actual_model}",
            "status": llm_status,
            "duration_ms": llm_ms,
            "detail": llm_detail,
        }
    )

    if exec_mode == "mock":
        prefix = f"{stream_error}\n\n" if stream_error else f"【{effective_provider} · 本地规则汇总】"
        if scene == "kb_qa":
            lines = [f"- **{h['doc']}**：{h['summary']}" for h in citations]
            fallback = f"{prefix}已为你检索到以下消防国标/企业规范依据：\n" + "\n".join(lines)
        elif tables:
            bullets = [
                f"- **{t['title']}**："
                + "，".join(f"{k['label']} `{k['value']}`" for k in t["summary_kpis"])
                for t in tables
            ]
            fallback = (
                f"{prefix}已通过只读业务工具查出以下 {len(tables)} 张真实业务台账（完整明细见下方表格）：\n"
                + "\n".join(bullets)
            )
        else:
            fallback = (
                f"{prefix}已收到你的问题：「{question}」。"
                "可在右上角「模型配置、验证与审计」将通道切为 Live 体验实时大模型分析。"
            )
        if not reply_text:
            reply_text = fallback
            yield _sse_event("delta", {"text": fallback})
        else:
            reply_text = f"{reply_text}\n\n{fallback}"
            yield _sse_event("delta", {"text": f"\n\n{fallback}"})

    latency_ms = int((time.monotonic() - t0) * 1000)
    try:
        async with db.begin_nested():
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
    except Exception as exc:  # noqa: BLE001
        logger.warning("AI 审计日志落库跳过: %s", exc)
        trace.append(
            {
                "stage": "audit",
                "label": "审计日志落库",
                "status": "warn",
                "duration_ms": 0,
                "detail": f"审计记录跳过：{str(exc).splitlines()[0][:120]}",
            }
        )

    response_payload: dict[str, Any] = {
        "reply": reply_text,
        "reasoning_text": reasoning_text or None,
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
        "timing_ms": {
            "db_ms": db_ms,
            "llm_ms": llm_ms,
            "total_ms": latency_ms,
        },
        "trace": trace,
    }

    saved_session_id, saved_title = await _persist_chat_turn(
        db,
        session_id=session_id,
        user=user,
        scene=scene,
        provider_key=effective_provider,
        question=question,
        assistant_reply=reply_text,
        assistant_meta=response_payload,
    )
    response_payload["session_id"] = saved_session_id
    response_payload["session_title"] = saved_title
    yield _sse_event("done", response_payload)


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


def _resolve_user_id(user: dict[str, Any]) -> str:
    return str(user.get("sub") or user.get("username") or "anonymous")


async def _load_recent_history(
    db: AsyncSession,
    *,
    session_id: str,
    user_id: str,
    limit: int = 6,
) -> list[dict[str, str]]:
    try:
        async with db.begin_nested():
            rows = (
                await db.execute(
                    text(
                        """
                        SELECT role, content
                        FROM sys_ai_chat_messages
                        WHERE session_id = :sid AND user_id = :uid
                        ORDER BY created_at DESC
                        LIMIT :lim
                        """
                    ),
                    {"sid": session_id, "uid": user_id, "lim": limit},
                )
            ).mappings().all()
        return [
            {"role": str(r["role"]), "content": str(r["content"])[:1500]}
            for r in reversed(rows)
            if r["role"] in ("user", "assistant")
        ]
    except Exception as exc:  # noqa: BLE001
        logger.debug("读取多轮历史上下文跳过: %s", exc)
        return []


async def _persist_chat_turn(
    db: AsyncSession,
    *,
    session_id: str | None,
    user: dict[str, Any],
    scene: str,
    provider_key: str,
    question: str,
    assistant_reply: str,
    assistant_meta: dict[str, Any],
) -> tuple[str | None, str | None]:
    uid = _resolve_user_id(user)
    uname = str(user.get("display_name") or user.get("username") or "员工")
    default_title = question.strip().replace("\n", " ")[:36] or "新对话"
    sid = (session_id or "").strip() or None
    title = default_title

    try:
        async with db.begin_nested():
            if sid:
                existing = (
                    await db.execute(
                        text(
                            """
                            SELECT id, title
                            FROM sys_ai_chat_sessions
                            WHERE id = :sid AND user_id = :uid
                            """
                        ),
                        {"sid": sid, "uid": uid},
                    )
                ).mappings().first()
                if existing:
                    title = str(existing["title"])
                else:
                    sid = None

            if not sid:
                sid = uuid.uuid4().hex
                await db.execute(
                    text(
                        """
                        INSERT INTO sys_ai_chat_sessions (
                            id, user_id, user_name, title, scene, provider_key,
                            is_pinned, message_count
                        ) VALUES (
                            :id, :uid, :uname, :title, :scene, :pkey, false, 0
                        )
                        """
                    ),
                    {
                        "id": sid,
                        "uid": uid,
                        "uname": uname,
                        "title": title,
                        "scene": scene,
                        "pkey": provider_key,
                    },
                )

            meta_str = json.dumps(assistant_meta, ensure_ascii=False)
            await db.execute(
                text(
                    """
                    INSERT INTO sys_ai_chat_messages (
                        id, session_id, user_id, role, content, meta_json
                    ) VALUES (
                        :id, :sid, :uid, 'user', :content, '{}'
                    )
                    """
                ),
                {"id": uuid.uuid4().hex, "sid": sid, "uid": uid, "content": question},
            )
            await db.execute(
                text(
                    """
                    INSERT INTO sys_ai_chat_messages (
                        id, session_id, user_id, role, content, meta_json
                    ) VALUES (
                        :id, :sid, :uid, 'assistant', :content, :meta_json
                    )
                    """
                ),
                {
                    "id": uuid.uuid4().hex,
                    "sid": sid,
                    "uid": uid,
                    "content": assistant_reply,
                    "meta_json": meta_str,
                },
            )
            await db.execute(
                text(
                    """
                    UPDATE sys_ai_chat_sessions
                    SET scene = :scene,
                        provider_key = :pkey,
                        message_count = message_count + 2,
                        updated_at = now()
                    WHERE id = :sid AND user_id = :uid
                    """
                ),
                {"scene": scene, "pkey": provider_key, "sid": sid, "uid": uid},
            )
        await db.commit()
        return sid, title
    except Exception as exc:  # noqa: BLE001
        logger.warning("保存个人历史对话跳过（请确认已执行 alembic upgrade head）: %s", exc)
        return sid, title


async def list_chat_sessions(
    db: AsyncSession,
    *,
    user: dict[str, Any],
    q: str | None = None,
    limit: int = 50,
) -> list[dict[str, Any]]:
    uid = _resolve_user_id(user)
    try:
        async with db.begin_nested():
            if q and q.strip():
                rows = (
                    await db.execute(
                        text(
                            """
                            SELECT id, title, scene, provider_key, is_pinned,
                                   message_count, created_at, updated_at
                            FROM sys_ai_chat_sessions
                            WHERE user_id = :uid AND title ILIKE :kw
                            ORDER BY is_pinned DESC, updated_at DESC
                            LIMIT :lim
                            """
                        ),
                        {"uid": uid, "kw": f"%{q.strip()}%", "lim": limit},
                    )
                ).mappings().all()
            else:
                rows = (
                    await db.execute(
                        text(
                            """
                            SELECT id, title, scene, provider_key, is_pinned,
                                   message_count, created_at, updated_at
                            FROM sys_ai_chat_sessions
                            WHERE user_id = :uid
                            ORDER BY is_pinned DESC, updated_at DESC
                            LIMIT :lim
                            """
                        ),
                        {"uid": uid, "lim": limit},
                    )
                ).mappings().all()
    except Exception as exc:  # noqa: BLE001
        logger.warning("读取历史对话列表跳过（请确认已执行 alembic upgrade head）: %s", exc)
        return []

    return [
        {
            "id": str(r["id"]),
            "title": str(r["title"]),
            "scene": str(r["scene"]),
            "provider_key": str(r["provider_key"]),
            "is_pinned": bool(r["is_pinned"]),
            "message_count": int(r["message_count"] or 0),
            "created_at": r["created_at"].isoformat() if r["created_at"] else None,
            "updated_at": r["updated_at"].isoformat() if r["updated_at"] else None,
        }
        for r in rows
    ]


async def get_chat_session_messages(
    db: AsyncSession,
    *,
    session_id: str,
    user: dict[str, Any],
) -> dict[str, Any]:
    uid = _resolve_user_id(user)
    sess = (
        await db.execute(
            text(
                """
                SELECT id, title, scene, provider_key, is_pinned,
                       message_count, created_at, updated_at
                FROM sys_ai_chat_sessions
                WHERE id = :sid AND user_id = :uid
                """
            ),
            {"sid": session_id, "uid": uid},
        )
    ).mappings().first()
    if not sess:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="未找到该历史对话或无权访问",
        )

    msgs = (
        await db.execute(
            text(
                """
                SELECT id, role, content, meta_json, created_at
                FROM sys_ai_chat_messages
                WHERE session_id = :sid AND user_id = :uid
                ORDER BY created_at ASC
                """
            ),
            {"sid": session_id, "uid": uid},
        )
    ).mappings().all()

    items: list[dict[str, Any]] = []
    for m in msgs:
        meta_obj: dict[str, Any] | None = None
        if m["role"] == "assistant" and m["meta_json"]:
            try:
                parsed = json.loads(str(m["meta_json"]))
                if isinstance(parsed, dict) and parsed:
                    meta_obj = parsed
            except json.JSONDecodeError:
                meta_obj = None
        items.append(
            {
                "id": str(m["id"]),
                "role": str(m["role"]),
                "content": str(m["content"]),
                "meta": meta_obj,
                "created_at": m["created_at"].isoformat() if m["created_at"] else None,
            }
        )

    return {
        "session": {
            "id": str(sess["id"]),
            "title": str(sess["title"]),
            "scene": str(sess["scene"]),
            "provider_key": str(sess["provider_key"]),
            "is_pinned": bool(sess["is_pinned"]),
            "message_count": int(sess["message_count"] or 0),
            "created_at": sess["created_at"].isoformat() if sess["created_at"] else None,
            "updated_at": sess["updated_at"].isoformat() if sess["updated_at"] else None,
        },
        "messages": items,
    }


async def update_chat_session(
    db: AsyncSession,
    *,
    session_id: str,
    user: dict[str, Any],
    title: str | None = None,
    is_pinned: bool | None = None,
) -> dict[str, Any]:
    uid = _resolve_user_id(user)
    sets: list[str] = ["updated_at = now()"]
    params: dict[str, Any] = {"sid": session_id, "uid": uid}
    if title is not None:
        sets.append("title = :title")
        params["title"] = title.strip()[:200]
    if is_pinned is not None:
        sets.append("is_pinned = :is_pinned")
        params["is_pinned"] = is_pinned

    row = (
        await db.execute(
            text(
                f"""
                UPDATE sys_ai_chat_sessions
                SET {", ".join(sets)}
                WHERE id = :sid AND user_id = :uid
                RETURNING id, title, scene, provider_key, is_pinned,
                          message_count, created_at, updated_at
                """
            ),
            params,
        )
    ).mappings().first()
    if not row:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="未找到该历史对话或无权修改",
        )
    await db.commit()
    return {
        "id": str(row["id"]),
        "title": str(row["title"]),
        "scene": str(row["scene"]),
        "provider_key": str(row["provider_key"]),
        "is_pinned": bool(row["is_pinned"]),
        "message_count": int(row["message_count"] or 0),
        "created_at": row["created_at"].isoformat() if row["created_at"] else None,
        "updated_at": row["updated_at"].isoformat() if row["updated_at"] else None,
    }


async def delete_chat_session(
    db: AsyncSession,
    *,
    session_id: str,
    user: dict[str, Any],
) -> None:
    uid = _resolve_user_id(user)
    await db.execute(
        text("DELETE FROM sys_ai_chat_sessions WHERE id = :sid AND user_id = :uid"),
        {"sid": session_id, "uid": uid},
    )
    await db.commit()


def parse_uploaded_file_base64(
    *,
    filename: str,
    content_base64: str,
) -> dict[str, Any]:
    """零第三方依赖解析上传文件（.docx / .xlsx / 纯文本），用于 AI 对话附件上下文。"""
    import base64
    import io
    import zipfile
    from xml.etree import ElementTree

    try:
        raw = base64.b64decode(content_base64)
    except Exception as exc:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=f"文件编码解析失败：{exc}",
        ) from exc

    ext = filename.rsplit(".", 1)[-1].lower() if "." in filename else ""
    extracted = ""

    if ext == "docx":
        try:
            with zipfile.ZipFile(io.BytesIO(raw)) as zf:
                xml_bytes = zf.read("word/document.xml")
            root = ElementTree.fromstring(xml_bytes)
            ns = {"w": "http://schemas.openxmlformats.org/wordprocessingml/2006/main"}
            paras: list[str] = []
            for p in root.findall(".//w:p", ns):
                texts = [t.text for t in p.findall(".//w:t", ns) if t.text]
                if texts:
                    paras.append("".join(texts))
            extracted = "\n".join(paras)
        except Exception as exc:
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail=f"Word (.docx) 解析失败：{exc}",
            ) from exc
    elif ext == "xlsx":
        try:
            with zipfile.ZipFile(io.BytesIO(raw)) as zf:
                shared: list[str] = []
                if "xl/sharedStrings.xml" in zf.namelist():
                    sroot = ElementTree.fromstring(zf.read("xl/sharedStrings.xml"))
                    for si in sroot:
                        shared.append("".join(si.itertext()))
                sheet_names = sorted(
                    n for n in zf.namelist() if n.startswith("xl/worksheets/sheet")
                )
                out_lines: list[str] = []
                for sname in sheet_names[:3]:
                    out_lines.append(f"=== 工作表 {sname.rsplit('/', 1)[-1]} ===")
                    ws = ElementTree.fromstring(zf.read(sname))
                    row_cnt = 0
                    for row in ws.iter():
                        if not row.tag.endswith("}row"):
                            continue
                        vals: list[str] = []
                        for cell in row:
                            if not cell.tag.endswith("}c"):
                                continue
                            ctype = cell.attrib.get("t", "")
                            v_text = ""
                            for child in cell:
                                if child.tag.endswith("}v") and child.text:
                                    v_text = child.text
                                elif child.tag.endswith("}is"):
                                    v_text = "".join(child.itertext())
                            if ctype == "s" and v_text.isdigit():
                                idx = int(v_text)
                                v_text = shared[idx] if idx < len(shared) else v_text
                            vals.append(v_text.strip())
                        if any(vals):
                            out_lines.append(" | ".join(vals))
                            row_cnt += 1
                            if row_cnt >= 120:
                                out_lines.append("...（已截断前 120 行）")
                                break
                extracted = "\n".join(out_lines)
        except Exception as exc:
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail=f"Excel (.xlsx) 解析失败：{exc}",
            ) from exc
    else:
        try:
            extracted = raw.decode("utf-8", errors="replace")
        except Exception as exc:
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail=f"不支持的文件格式 .{ext}，请上传 .docx / .xlsx / .csv / .txt / .md",
            ) from exc

    cleaned = extracted.strip()[:12000]
    if not cleaned:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=f"文件 {filename} 未提取到有效文本内容",
        )
    return {
        "filename": filename,
        "char_count": len(cleaned),
        "preview": cleaned[:200],
        "text": cleaned,
    }
