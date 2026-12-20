#!/usr/bin/env python3
"""一键为 ironman-platform 落地双轨升级：
1. 方向 A：落库可编辑的「平台规划评估与演进控制台」（/roadmap + /api/roadmap/*）
   - 严格区分三类建设属性：自研开发(build) / 外部基建(external) / 对接体现(integrate)
   - 支持评估进展、成熟度打分、增删改查、串行硬依赖 vs 可并行通道分析、领导资源解锁视图
2. 方向 B：全员友好「铁人 AI 统一工作台」（/ai-hub + /api/ai-hub/*）
   - 统一封装 本地 Ollama（自动探测本机模型） + DeepSeek + 通义千问 + WeKnora + Codex 沙盒
   - 支持各通道独立 Mock / Live 直连热切换，严守红区数据不出内网防火墙与全量审计
   - 内置只读业务数据查数工具（直接对话分析平台现有真实数据）+ 消防国标/企业小知识库 + Codex 双模式分析助手

使用方式（在 ~/ironman-platform 仓库根目录执行）：
    python3 upgrade_roadmap_eval_and_ai_hub.py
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


def patch_file(rel_path: str, marker: str, old: str, new: str, label: str) -> None:
    target = ROOT / rel_path
    text = target.read_text(encoding="utf-8")
    if marker in text:
        print(f"  [SKIP ] {rel_path} ({label})")
        return
    if old not in text:
        raise RuntimeError(f"未在 {rel_path} 中找到补丁锚点（{label}）：{old[:80]!r}")
    target.write_text(text.replace(old, new, 1), encoding="utf-8")
    print(f"  [PATCH] {rel_path} ({label})")


# ---------------------------------------------------------------------------
# 1. Alembic 迁移脚本
# ---------------------------------------------------------------------------
ALEMBIC_MIGRATION_PY = '''"""roadmap_eval_and_ai_hub

Revision ID: b8c9d0e1f2a3
Revises: a7b8c9d0e1f2
Create Date: 2026-12-19 19:00:00
"""

from collections.abc import Sequence

from alembic import op

revision: str = "b8c9d0e1f2a3"
down_revision: str | Sequence[str] | None = "a7b8c9d0e1f2"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.execute(
        """
        CREATE TABLE IF NOT EXISTS sys_platform_roadmap_items (
            id VARCHAR(64) PRIMARY KEY,
            code VARCHAR(32) NOT NULL UNIQUE,
            title VARCHAR(160) NOT NULL,
            layer VARCHAR(32) NOT NULL DEFAULT 'L4_APP',
            category VARCHAR(24) NOT NULL DEFAULT 'build',
            track VARCHAR(24) NOT NULL DEFAULT 'system',
            status VARCHAR(24) NOT NULL DEFAULT 'planned',
            priority VARCHAR(8) NOT NULL DEFAULT 'P1',
            maturity_score INTEGER NOT NULL DEFAULT 0,
            progress_pct INTEGER NOT NULL DEFAULT 0,
            can_parallel BOOLEAN NOT NULL DEFAULT FALSE,
            depends_on_json TEXT NOT NULL DEFAULT '[]',
            owner_dept VARCHAR(80) NOT NULL DEFAULT '数字化部 / IT',
            leadership_support_need TEXT NOT NULL DEFAULT '',
            route_path VARCHAR(160),
            notes TEXT NOT NULL DEFAULT '',
            updated_by VARCHAR(80) NOT NULL DEFAULT 'system',
            created_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
            updated_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
        );
        """
    )
    op.execute(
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
        );
        """
    )
    op.execute(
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
        );
        """
    )
    op.execute(
        """
        CREATE INDEX IF NOT EXISTS idx_ai_audit_created_at
        ON sys_ai_audit_logs (created_at DESC);
        """
    )


def downgrade() -> None:
    op.execute("DROP TABLE IF EXISTS sys_ai_audit_logs;")
    op.execute("DROP TABLE IF EXISTS sys_ai_provider_configs;")
    op.execute("DROP TABLE IF EXISTS sys_platform_roadmap_items;")
'''


# ---------------------------------------------------------------------------
# 2. api/app/services/roadmap_service.py
# ---------------------------------------------------------------------------
ROADMAP_SERVICE_PY = '''"""平台规划评估与演进控制台服务（落库可编辑 + 依赖/并行分析）。"""

from __future__ import annotations

import json
import uuid
from typing import Any

from fastapi import HTTPException, status
from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncSession

DEFAULT_SEED_ITEMS: list[dict[str, Any]] = [
    {
        "code": "L1-01",
        "title": "本地 GPU 算力底座 (3×A4000 / A6000) 与 Ollama 部署",
        "layer": "L1_INFRA",
        "category": "external",
        "track": "ai_parallel",
        "status": "live",
        "priority": "P0",
        "maturity_score": 4,
        "progress_pct": 90,
        "can_parallel": True,
        "depends_on": [],
        "owner_dept": "数字化部 / IT",
        "leadership_support_need": "已完成现有 GPU 部署，后续按并发量评估扩容",
        "route_path": "/ai-hub",
        "notes": "已运行本地 Ollama 模型，作为红区密级数据 100% 不出内网的推理底座。",
    },
    {
        "code": "L1-02",
        "title": "群晖 NAS 四级受控文控目录 (01草稿→04作废) 与权限隔离",
        "layer": "L1_INFRA",
        "category": "external",
        "track": "system",
        "status": "planned",
        "priority": "P0",
        "maturity_score": 1,
        "progress_pct": 20,
        "can_parallel": False,
        "depends_on": [],
        "owner_dept": "技术研发部 + IT",
        "leadership_support_need": "需要技术负责人拍板受控目录命名规范与归档签审制度",
        "route_path": "/assets/nas",
        "notes": "不购买昂贵商业 PDM，依托现有群晖 RS3626XS 建立四级受控目录。",
    },
    {
        "code": "L1-03",
        "title": "钉钉 SSO 单点登录与 13 部门 135 人组织架构同步",
        "layer": "L1_INFRA",
        "category": "integrate",
        "track": "system",
        "status": "live",
        "priority": "P0",
        "maturity_score": 4,
        "progress_pct": 85,
        "can_parallel": True,
        "depends_on": [],
        "owner_dept": "数字化部 / 人事行政",
        "leadership_support_need": "人事部门保持钉钉组织架构与离职状态及时维护",
        "route_path": "/platform/rbac",
        "notes": "钉钉主身份源 + 本地管理员应急兜底已跑通。",
    },
    {
        "code": "L1-04",
        "title": "RICOH 彩打管控与 VPN/终端安全审计接入",
        "layer": "L1_INFRA",
        "category": "external",
        "track": "system",
        "status": "in_progress",
        "priority": "P2",
        "maturity_score": 3,
        "progress_pct": 70,
        "can_parallel": True,
        "depends_on": [],
        "owner_dept": "数字化部 / IT",
        "leadership_support_need": "行政配合宣贯图纸防外泄与彩色打印分级权限",
        "route_path": "/platform/ops",
        "notes": "RICOH MP C3504ex 彩打管控已落地，待在平台统一呈现运维状态。",
    },
    {
        "code": "L2-01",
        "title": "用友 YonSuite 只读镜像同步与手动生产库导入",
        "layer": "L2_DATA",
        "category": "integrate",
        "track": "system",
        "status": "live",
        "priority": "P0",
        "maturity_score": 5,
        "progress_pct": 95,
        "can_parallel": False,
        "depends_on": [],
        "owner_dept": "数字化部 / IT",
        "leadership_support_need": "保持用友 YS 零二开原则，保障 OpenAPI 只读凭证稳定",
        "route_path": "/platform/ys-sync",
        "notes": "已纳管 37 个水位线、68 万+ 镜像行，支持开发库一键手动导入生产 YS 数据。",
    },
    {
        "code": "L2-02",
        "title": "用友主数据治理：物料编码唯一性与单据必填 Project_ID",
        "layer": "L2_DATA",
        "category": "external",
        "track": "system",
        "status": "in_progress",
        "priority": "P0",
        "maturity_score": 2,
        "progress_pct": 35,
        "can_parallel": False,
        "depends_on": ["L2-01"],
        "owner_dept": "运营/销售/采购/研发",
        "leadership_support_need": "需要公司高层发文明确：无编码禁建单、无 Project_ID 禁下采购/补料",
        "route_path": "/purchase/bom-gate",
        "notes": "这是消防成套项目制全流程贯通的最大前置硬依赖。",
    },
    {
        "code": "L2-03",
        "title": "WeKnora 知识库容器部署与消防国标/企业制度入库",
        "layer": "L2_DATA",
        "category": "external",
        "track": "ai_parallel",
        "status": "in_progress",
        "priority": "P0",
        "maturity_score": 3,
        "progress_pct": 65,
        "can_parallel": True,
        "depends_on": ["L1-01"],
        "owner_dept": "数字化部 / 技术研发",
        "leadership_support_need": "业务部门提供现行 Word/Excel 制度与常用国标（无需写 Markdown）",
        "route_path": "/ai-hub",
        "notes": "WeKnora 已部署，待填入 API Key 即可从 Mock 秒切真实向量检索。",
    },
    {
        "code": "L2-04",
        "title": "ONLYOFFICE + kkFileView 图纸与文档在线预览容器",
        "layer": "L2_DATA",
        "category": "external",
        "track": "system",
        "status": "planned",
        "priority": "P1",
        "maturity_score": 0,
        "progress_pct": 0,
        "can_parallel": True,
        "depends_on": ["L1-02"],
        "owner_dept": "数字化部 / IT",
        "leadership_support_need": "无需新增采购费，只需服务器内存资源确认",
        "route_path": "/assets/nas",
        "notes": "让员工在浏览器里直接带水印看 DWG/PDF/Word/Excel，不下载本地防泄密。",
    },
    {
        "code": "L3-01",
        "title": "全员友好 AI 统一工作台（多模型密级路由：Ollama / DeepSeek / 千问）",
        "layer": "L3_AI",
        "category": "build",
        "track": "ai_parallel",
        "status": "live",
        "priority": "P0",
        "maturity_score": 4,
        "progress_pct": 85,
        "can_parallel": True,
        "depends_on": ["L1-01"],
        "owner_dept": "数字化部 / IT",
        "leadership_support_need": "鼓励全员免门槛试用，反馈高频提问场景反哺知识库",
        "route_path": "/ai-hub",
        "notes": "红区内部业务数据强锁本地 Ollama，绿区消防国标与通用办公走 DeepSeek/千问。",
    },
    {
        "code": "L3-02",
        "title": "AI 业务查数只读工具集（跨部门直接对话查订单/毛利/MRP/需求）",
        "layer": "L3_AI",
        "category": "build",
        "track": "ai_parallel",
        "status": "live",
        "priority": "P0",
        "maturity_score": 3,
        "progress_pct": 80,
        "can_parallel": True,
        "depends_on": ["L2-01", "L3-01"],
        "owner_dept": "数字化部 / IT",
        "leadership_support_need": "各部门主管确认希望 AI 每天自动播报的 3 个核心指标",
        "route_path": "/ai-hub",
        "notes": "基于白名单只读查询工具，严禁大模型直接拼写任意写库 SQL。",
    },
    {
        "code": "L3-03",
        "title": "Codex 受控数据分析沙盒（前端业务骨干助手 + 后台 FDE 引擎）",
        "layer": "L3_AI",
        "category": "build",
        "track": "ai_parallel",
        "status": "in_progress",
        "priority": "P1",
        "maturity_score": 3,
        "progress_pct": 70,
        "can_parallel": True,
        "depends_on": ["L3-01", "L3-02"],
        "owner_dept": "数字化部 / IT",
        "leadership_support_need": "选定 2–3 名财务/采购/项目骨干作为首批种子用户试用",
        "route_path": "/ai-hub",
        "notes": "双模式运行：前端提供安全受控数据分析卡片，后台可接入 Codex CLI 跑复杂脚本。",
    },
    {
        "code": "L3-04",
        "title": "数字员工组织花名册与 FDE 孵化任务台",
        "layer": "L3_AI",
        "category": "build",
        "track": "ai_parallel",
        "status": "live",
        "priority": "P1",
        "maturity_score": 4,
        "progress_pct": 85,
        "can_parallel": True,
        "depends_on": ["L3-01"],
        "owner_dept": "数字化部 / 各业务部门",
        "leadership_support_need": "明确每个部门数字员工对接人与首批替代的重复工作环节",
        "route_path": "/digital-employees",
        "notes": "已将数字员工纳入组织架构视角，清晰定义材料来源与演进方向。",
    },
    {
        "code": "L4-01",
        "title": "销售订单回款、应收逾期催收与综合经营分析看板",
        "layer": "L4_APP",
        "category": "build",
        "track": "system",
        "status": "live",
        "priority": "P0",
        "maturity_score": 4,
        "progress_pct": 90,
        "can_parallel": False,
        "depends_on": ["L2-01"],
        "owner_dept": "财务部 / 销售部",
        "leadership_support_need": "财务确认月度应收账龄与毛利核算唯一口径",
        "route_path": "/finance/analytics",
        "notes": "已基于 YS 镜像跑通订单回款、应收催收草稿与业财对账。",
    },
    {
        "code": "L4-02",
        "title": "MRP 算需齐套、采购毛利与 BOM 数据校验防呆门禁",
        "layer": "L4_APP",
        "category": "build",
        "track": "system",
        "status": "live",
        "priority": "P0",
        "maturity_score": 4,
        "progress_pct": 85,
        "can_parallel": False,
        "depends_on": ["L2-01"],
        "owner_dept": "采购部 / 工程研发",
        "leadership_support_need": "启用定时巡检邮件/钉钉告警，要求责任人每日清零红灯项",
        "route_path": "/purchase/bom-gate",
        "notes": "已具备缺 BOM、编码不匹配、BOM 差异只读巡检能力。",
    },
    {
        "code": "L4-03",
        "title": "Project_ID 一项目一档主线看板（S1立项→S6验收回款）",
        "layer": "L4_APP",
        "category": "build",
        "track": "system",
        "status": "planned",
        "priority": "P0",
        "maturity_score": 1,
        "progress_pct": 15,
        "can_parallel": False,
        "depends_on": ["L2-02", "L4-01", "L4-02"],
        "owner_dept": "项目交付部 / 数字化部",
        "leadership_support_need": "明确项目经理负责维护 6 个关键里程碑节点",
        "route_path": "/project/process",
        "notes": "打通销售合同、BOM、采购齐套、发货与验收的统一中枢视图。",
    },
    {
        "code": "L4-04",
        "title": "消防红线一：CAD/BOM 自动验图 (ezdxf) 与缺码硬拦截",
        "layer": "L4_APP",
        "category": "integrate",
        "track": "system",
        "status": "planned",
        "priority": "P1",
        "maturity_score": 1,
        "progress_pct": 10,
        "can_parallel": False,
        "depends_on": ["L1-02", "L2-02"],
        "owner_dept": "技术研发部",
        "leadership_support_need": "技术部统一中望 CAD 图框标题栏与明细表块属性模板",
        "route_path": "/assets/nas",
        "notes": "通过只读解析归档图纸，自动比对用友物料库拦截停用料/错码。",
    },
    {
        "code": "L4-05",
        "title": "消防红线二：ECN 工程变更 5 分钟穿透在途采购与车间工单",
        "layer": "L4_APP",
        "category": "build",
        "track": "system",
        "status": "planned",
        "priority": "P1",
        "maturity_score": 0,
        "progress_pct": 0,
        "can_parallel": False,
        "depends_on": ["L4-02", "L4-03"],
        "owner_dept": "研发 / 采购 / 生产",
        "leadership_support_need": "确立 ECN 变更必经平台触发钉钉卡片通知的刚性流程",
        "route_path": "/assets/ecn-change",
        "notes": "杜绝改图未通知采购/车间导致的错买料、错装配返工。",
    },
    {
        "code": "L4-06",
        "title": "消防红线三：3C 认证 / 型检报告与出厂资料包零漏带放行",
        "layer": "L4_APP",
        "category": "build",
        "track": "system",
        "status": "planned",
        "priority": "P1",
        "maturity_score": 0,
        "progress_pct": 0,
        "can_parallel": True,
        "depends_on": ["L1-02"],
        "owner_dept": "品质部 / 交付部",
        "leadership_support_need": "品质部整理一份标准产品型号与 3C/型检证书映射表",
        "route_path": "/mfg/cert-dossier",
        "notes": "可脱离项目主线独立先行，发货前按设备清单自动校验随货资料齐套。",
    },
    {
        "code": "L4-07",
        "title": "消防红线四：工地异常补料关联 Project_ID 审批与成本归集",
        "layer": "L4_APP",
        "category": "integrate",
        "track": "system",
        "status": "planned",
        "priority": "P1",
        "maturity_score": 0,
        "progress_pct": 0,
        "can_parallel": False,
        "depends_on": ["L2-02", "L4-03"],
        "owner_dept": "工程现场 / 仓储 / 财务",
        "leadership_support_need": "钉钉补料审批表单增加 Project_ID 必填项并要求仓库凭单发料",
        "route_path": "/project/acceptance-rectify",
        "notes": "堵住现场口头补料导致的项目毛利黑洞与库存账实不符。",
    },
    {
        "code": "L5-01",
        "title": "全员痛点需求收集、帮助文档中心与右侧悬浮反馈条",
        "layer": "L5_PORTAL",
        "category": "build",
        "track": "system",
        "status": "live",
        "priority": "P0",
        "maturity_score": 5,
        "progress_pct": 100,
        "can_parallel": True,
        "depends_on": [],
        "owner_dept": "数字化部 / 全员",
        "leadership_support_need": "已上线，推动各部门提报真实痛点形成需求池闭环",
        "route_path": "/requirements",
        "notes": "支持截图粘贴上传、分享链接、已读/闭环追踪与内置帮助文档。",
    },
    {
        "code": "L5-02",
        "title": "平台规划评估与演进控制台（本页：可编辑、依赖与并行分析）",
        "layer": "L5_PORTAL",
        "category": "build",
        "track": "system",
        "status": "live",
        "priority": "P0",
        "maturity_score": 4,
        "progress_pct": 95,
        "can_parallel": True,
        "depends_on": [],
        "owner_dept": "数字化部 / 管理层",
        "leadership_support_need": "定期与领导复盘本台账，按实际资源投入动态调整 P0/P1 与暂缓项",
        "route_path": "/roadmap",
        "notes": "动态评估自身进展与能力，支持随时修改状态、成熟度、依赖和投入说明。",
    },
    {
        "code": "L5-03",
        "title": "钉钉高频轻触达卡片（逾期催收 / 齐套预警 / 巡检红灯推送）",
        "layer": "L5_PORTAL",
        "category": "integrate",
        "track": "system",
        "status": "planned",
        "priority": "P1",
        "maturity_score": 1,
        "progress_pct": 15,
        "can_parallel": True,
        "depends_on": ["L1-03", "L4-02"],
        "owner_dept": "数字化部 / IT",
        "leadership_support_need": "开通钉钉企业内部应用机器人消息发送权限",
        "route_path": "/blueprint",
        "notes": "实现“85% 高频待办在钉钉卡片点一下处理，15% 复杂分析回 Web 门户”。",
    },
]


def _parse_json_list(raw: Any) -> list[str]:
    if not raw:
        return []
    if isinstance(raw, list):
        return [str(x) for x in raw if str(x).strip()]
    try:
        parsed = json.loads(str(raw))
        if isinstance(parsed, list):
            return [str(x) for x in parsed if str(x).strip()]
    except ValueError:
        return []
    return []


async def ensure_seeded(db: AsyncSession) -> None:
    cnt = int(
        (await db.execute(text("SELECT COUNT(*) FROM sys_platform_roadmap_items"))).scalar() or 0
    )
    if cnt > 0:
        return
    for item in DEFAULT_SEED_ITEMS:
        await db.execute(
            text(
                """
                INSERT INTO sys_platform_roadmap_items (
                    id, code, title, layer, category, track, status, priority,
                    maturity_score, progress_pct, can_parallel, depends_on_json,
                    owner_dept, leadership_support_need, route_path, notes, updated_by
                ) VALUES (
                    :id, :code, :title, :layer, :category, :track, :status, :priority,
                    :maturity_score, :progress_pct, :can_parallel, :depends_on_json,
                    :owner_dept, :leadership_support_need, :route_path, :notes, 'system_seed'
                )
                ON CONFLICT (code) DO NOTHING
                """
            ),
            {
                "id": uuid.uuid4().hex,
                "code": item["code"],
                "title": item["title"],
                "layer": item["layer"],
                "category": item["category"],
                "track": item["track"],
                "status": item["status"],
                "priority": item["priority"],
                "maturity_score": item["maturity_score"],
                "progress_pct": item["progress_pct"],
                "can_parallel": item["can_parallel"],
                "depends_on_json": json.dumps(item["depends_on"], ensure_ascii=False),
                "owner_dept": item["owner_dept"],
                "leadership_support_need": item["leadership_support_need"],
                "route_path": item["route_path"],
                "notes": item["notes"],
            },
        )
    await db.commit()


def _row_to_dict(row: Any, status_by_code: dict[str, str]) -> dict[str, Any]:
    deps = _parse_json_list(row.depends_on_json)
    unmet_deps = [c for c in deps if status_by_code.get(c) != "live"]
    is_ready_parallel = (
        row.status in ("planned", "in_progress")
        and (bool(row.can_parallel) or len(unmet_deps) == 0)
        and len(unmet_deps) == 0
    )
    return {
        "id": row.id,
        "code": row.code,
        "title": row.title,
        "layer": row.layer,
        "category": row.category,
        "track": row.track,
        "status": row.status,
        "priority": row.priority,
        "maturity_score": int(row.maturity_score),
        "progress_pct": int(row.progress_pct),
        "can_parallel": bool(row.can_parallel),
        "depends_on": deps,
        "unmet_depends_on": unmet_deps,
        "is_ready_parallel": is_ready_parallel,
        "owner_dept": row.owner_dept,
        "leadership_support_need": row.leadership_support_need,
        "route_path": row.route_path,
        "notes": row.notes,
        "updated_by": row.updated_by,
        "created_at": row.created_at.isoformat() if row.created_at else None,
        "updated_at": row.updated_at.isoformat() if row.updated_at else None,
    }


async def list_roadmap_items(db: AsyncSession) -> dict[str, Any]:
    await ensure_seeded(db)
    rows = (
        await db.execute(
            text(
                """
                SELECT id, code, title, layer, category, track, status, priority,
                       maturity_score, progress_pct, can_parallel, depends_on_json,
                       owner_dept, leadership_support_need, route_path, notes,
                       updated_by, created_at, updated_at
                FROM sys_platform_roadmap_items
                ORDER BY layer ASC, priority ASC, code ASC
                """
            )
        )
    ).all()
    status_by_code = {r.code: r.status for r in rows}
    items = [_row_to_dict(r, status_by_code) for r in rows]

    total = len(items)
    by_category = {"build": 0, "external": 0, "integrate": 0}
    by_status = {"live": 0, "in_progress": 0, "planned": 0, "blocked": 0, "paused": 0}
    ready_parallel_count = 0
    dep_waiting_count = 0
    maturity_sum = 0
    progress_sum = 0

    for it in items:
        by_category[it["category"]] = by_category.get(it["category"], 0) + 1
        by_status[it["status"]] = by_status.get(it["status"], 0) + 1
        maturity_sum += it["maturity_score"]
        progress_sum += it["progress_pct"]
        if it["status"] in ("planned", "in_progress"):
            if it["unmet_depends_on"]:
                dep_waiting_count += 1
            elif it["can_parallel"] or len(it["depends_on"]) == 0:
                ready_parallel_count += 1

    return {
        "items": items,
        "summary": {
            "total": total,
            "by_category": by_category,
            "by_status": by_status,
            "avg_maturity": round(maturity_sum / total, 2) if total else 0.0,
            "avg_progress_pct": round(progress_sum / total, 1) if total else 0.0,
            "ready_parallel_count": ready_parallel_count,
            "dep_waiting_count": dep_waiting_count,
        },
    }


async def create_roadmap_item(
    db: AsyncSession,
    payload: dict[str, Any],
    operator: str,
) -> dict[str, Any]:
    await ensure_seeded(db)
    code = str(payload["code"]).strip().upper()
    exists = (
        await db.execute(
            text("SELECT 1 FROM sys_platform_roadmap_items WHERE code = :code"),
            {"code": code},
        )
    ).scalar()
    if exists:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail=f"编号 {code} 已存在，请更换其他编号。",
        )
    new_id = uuid.uuid4().hex
    deps = [str(c).strip().upper() for c in (payload.get("depends_on") or []) if str(c).strip()]
    await db.execute(
        text(
            """
            INSERT INTO sys_platform_roadmap_items (
                id, code, title, layer, category, track, status, priority,
                maturity_score, progress_pct, can_parallel, depends_on_json,
                owner_dept, leadership_support_need, route_path, notes, updated_by
            ) VALUES (
                :id, :code, :title, :layer, :category, :track, :status, :priority,
                :maturity_score, :progress_pct, :can_parallel, :depends_on_json,
                :owner_dept, :leadership_support_need, :route_path, :notes, :updated_by
            )
            """
        ),
        {
            "id": new_id,
            "code": code,
            "title": str(payload["title"]).strip(),
            "layer": payload.get("layer", "L4_APP"),
            "category": payload.get("category", "build"),
            "track": payload.get("track", "system"),
            "status": payload.get("status", "planned"),
            "priority": payload.get("priority", "P1"),
            "maturity_score": max(0, min(5, int(payload.get("maturity_score", 0)))),
            "progress_pct": max(0, min(100, int(payload.get("progress_pct", 0)))),
            "can_parallel": bool(payload.get("can_parallel", False)),
            "depends_on_json": json.dumps(deps, ensure_ascii=False),
            "owner_dept": str(payload.get("owner_dept") or "数字化部 / IT").strip(),
            "leadership_support_need": str(payload.get("leadership_support_need") or "").strip(),
            "route_path": (str(payload.get("route_path") or "").strip() or None),
            "notes": str(payload.get("notes") or "").strip(),
            "updated_by": operator,
        },
    )
    await db.commit()
    res = await list_roadmap_items(db)
    for it in res["items"]:
        if it["id"] == new_id:
            return it
    raise HTTPException(status_code=500, detail="创建后未读取到记录")


async def update_roadmap_item(
    db: AsyncSession,
    item_id: str,
    payload: dict[str, Any],
    operator: str,
) -> dict[str, Any]:
    await ensure_seeded(db)
    existing = (
        await db.execute(
            text("SELECT id FROM sys_platform_roadmap_items WHERE id = :id"),
            {"id": item_id},
        )
    ).scalar()
    if not existing:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="规划项不存在")

    allowed_fields = {
        "title",
        "layer",
        "category",
        "track",
        "status",
        "priority",
        "maturity_score",
        "progress_pct",
        "can_parallel",
        "owner_dept",
        "leadership_support_need",
        "route_path",
        "notes",
    }
    sets: list[str] = ["updated_by = :updated_by", "updated_at = NOW()"]
    params: dict[str, Any] = {"id": item_id, "updated_by": operator}

    for k, v in payload.items():
        if k == "depends_on" and v is not None:
            deps = [str(c).strip().upper() for c in v if str(c).strip()]
            sets.append("depends_on_json = :depends_on_json")
            params["depends_on_json"] = json.dumps(deps, ensure_ascii=False)
        elif k in allowed_fields and v is not None:
            if k == "maturity_score":
                v = max(0, min(5, int(v)))
            elif k == "progress_pct":
                v = max(0, min(100, int(v)))
            sets.append(f"{k} = :{k}")
            params[k] = v

    await db.execute(
        text(f"UPDATE sys_platform_roadmap_items SET {', '.join(sets)} WHERE id = :id"),
        params,
    )
    await db.commit()
    res = await list_roadmap_items(db)
    for it in res["items"]:
        if it["id"] == item_id:
            return it
    raise HTTPException(status_code=404, detail="更新后未找到记录")


async def delete_roadmap_item(db: AsyncSession, item_id: str) -> dict[str, Any]:
    res = await db.execute(
        text("DELETE FROM sys_platform_roadmap_items WHERE id = :id"),
        {"id": item_id},
    )
    await db.commit()
    if res.rowcount == 0:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="规划项不存在")
    return {"deleted": True, "id": item_id}
'''


# ---------------------------------------------------------------------------
# 3. api/app/routers/roadmap.py
# ---------------------------------------------------------------------------
ROADMAP_ROUTER_PY = '''"""平台规划评估与演进控制台 API 路由。"""

from __future__ import annotations

from typing import Literal

from fastapi import APIRouter, Depends
from pydantic import BaseModel, Field
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.auth import get_current_user, require_roles
from app.db.database import get_main_db
from app.services import roadmap_service

router = APIRouter(prefix="/api/roadmap", tags=["roadmap"])

LayerType = Literal["L1_INFRA", "L2_DATA", "L3_AI", "L4_APP", "L5_PORTAL"]
CategoryType = Literal["build", "external", "integrate"]
TrackType = Literal["system", "ai_parallel"]
StatusType = Literal["live", "in_progress", "planned", "blocked", "paused"]
PriorityType = Literal["P0", "P1", "P2"]


class RoadmapItemCreateRequest(BaseModel):
    code: str = Field(..., min_length=2, max_length=32)
    title: str = Field(..., min_length=2, max_length=160)
    layer: LayerType = "L4_APP"
    category: CategoryType = "build"
    track: TrackType = "system"
    status: StatusType = "planned"
    priority: PriorityType = "P1"
    maturity_score: int = Field(default=0, ge=0, le=5)
    progress_pct: int = Field(default=0, ge=0, le=100)
    can_parallel: bool = False
    depends_on: list[str] = Field(default_factory=list)
    owner_dept: str = "数字化部 / IT"
    leadership_support_need: str = ""
    route_path: str | None = None
    notes: str = ""


class RoadmapItemUpdateRequest(BaseModel):
    title: str | None = None
    layer: LayerType | None = None
    category: CategoryType | None = None
    track: TrackType | None = None
    status: StatusType | None = None
    priority: PriorityType | None = None
    maturity_score: int | None = Field(default=None, ge=0, le=5)
    progress_pct: int | None = Field(default=None, ge=0, le=100)
    can_parallel: bool | None = None
    depends_on: list[str] | None = None
    owner_dept: str | None = None
    leadership_support_need: str | None = None
    route_path: str | None = None
    notes: str | None = None


@router.get("/items", summary="获取全量平台规划评估台账与并行/依赖统计")
async def get_roadmap_items(
    db: AsyncSession = Depends(get_main_db),
    _user: dict = Depends(get_current_user),
):
    return await roadmap_service.list_roadmap_items(db)


@router.post("/items", summary="新增规划能力项")
async def create_roadmap_item(
    payload: RoadmapItemCreateRequest,
    db: AsyncSession = Depends(get_main_db),
    user: dict = Depends(require_roles("admin")),
):
    operator = str(user.get("display_name") or user.get("sub") or "admin")
    return await roadmap_service.create_roadmap_item(db, payload.model_dump(), operator)


@router.patch("/items/{item_id}", summary="编辑更新规划能力项状态、成熟度、依赖或备注")
async def update_roadmap_item(
    item_id: str,
    payload: RoadmapItemUpdateRequest,
    db: AsyncSession = Depends(get_main_db),
    user: dict = Depends(require_roles("admin")),
):
    operator = str(user.get("display_name") or user.get("sub") or "admin")
    return await roadmap_service.update_roadmap_item(
        db,
        item_id,
        payload.model_dump(exclude_unset=True),
        operator,
    )


@router.delete("/items/{item_id}", summary="删除规划能力项")
async def delete_roadmap_item(
    item_id: str,
    db: AsyncSession = Depends(get_main_db),
    _user: dict = Depends(require_roles("admin")),
):
    return await roadmap_service.delete_roadmap_item(db, item_id)
'''


# ---------------------------------------------------------------------------
# 4. api/app/services/ai_hub_service.py
# ---------------------------------------------------------------------------
AI_HUB_SERVICE_PY = r'''"""铁人 AI 统一工作台服务：多模型密级路由 + WeKnora/国标知识库 + 只读业务查数 + Codex 沙盒。"""

from __future__ import annotations

import asyncio
import json
import time
import uuid
from typing import Any

import httpx
from fastapi import HTTPException, status
from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import settings

# 内置消防国标与铁人规范速查库（WeKnora 未配置 API Key 或 Mock 模式时的立即可用底库）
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
            "display_name": "通义千问 Qwen API (公网绿区/脱敏)",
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
        {
            "provider_key": "codex",
            "display_name": "Codex 数据分析与 FDE 引擎",
            "mode": "live" if settings.CODEX_RUNNER_ENABLED else "mock",
            "base_url": settings.CODEX_CLI_CMD.strip() or "codex",
            "default_model": "sandbox-readonly-v1",
            "data_zone": "hybrid",
            "enabled": True,
        },
    ]


def _key_configured(provider_key: str) -> bool:
    if provider_key == "ollama":
        return bool(settings.OLLAMA_BASE_URL.strip())
    if provider_key == "deepseek":
        return bool(settings.DEEPSEEK_API_KEY.strip())
    if provider_key == "qwen":
        return bool(settings.QWEN_API_KEY.strip())
    if provider_key == "weknora":
        return bool(settings.WEKNORA_API_KEY.strip())
    if provider_key == "codex":
        return bool(settings.CODEX_RUNNER_ENABLED)
    return False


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
        async with httpx.AsyncClient(timeout=2.5) as client:
            resp = await client.get(url)
            if resp.status_code == 200:
                data = resp.json()
                models = [
                    str(m.get("name"))
                    for m in (data.get("models") or [])
                    if isinstance(m, dict) and m.get("name")
                ]
                return True, models
    except Exception:  # noqa: BLE001
        pass
    return False, []


async def get_ai_hub_overview(db: AsyncSession) -> dict[str, Any]:
    await ensure_provider_configs(db)
    rows = (
        await db.execute(
            text(
                """
                SELECT provider_key, display_name, mode, base_url, default_model,
                       data_zone, enabled, updated_by, updated_at
                FROM sys_ai_provider_configs
                ORDER BY CASE provider_key
                    WHEN 'ollama' THEN 1
                    WHEN 'deepseek' THEN 2
                    WHEN 'qwen' THEN 3
                    WHEN 'weknora' THEN 4
                    ELSE 5
                END
                """
            )
        )
    ).all()

    ollama_url = settings.OLLAMA_BASE_URL.strip() or "http://127.0.0.1:11434"
    for r in rows:
        if r.provider_key == "ollama" and r.base_url:
            ollama_url = r.base_url

    ollama_online, ollama_models = await probe_ollama_models(ollama_url)

    providers = []
    for r in rows:
        providers.append(
            {
                "provider_key": r.provider_key,
                "display_name": r.display_name,
                "mode": r.mode,
                "base_url": r.base_url,
                "default_model": r.default_model,
                "data_zone": r.data_zone,
                "enabled": bool(r.enabled),
                "api_key_configured": _key_configured(r.provider_key),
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
        "biz_tools": [
            {"key": "ys_sync", "label": "用友 YS 同步镜像概览"},
            {"key": "requirements", "label": "全员痛点需求统计"},
            {"key": "roadmap", "label": "平台规划进展与可并行项"},
            {"key": "sales_margin", "label": "销售合同与毛利台账"},
        ],
    }


async def update_provider_config(
    db: AsyncSession,
    provider_key: str,
    payload: dict[str, Any],
    operator: str,
) -> dict[str, Any]:
    await ensure_provider_configs(db)
    exists = (
        await db.execute(
            text("SELECT 1 FROM sys_ai_provider_configs WHERE provider_key = :k"),
            {"k": provider_key},
        )
    ).scalar()
    if not exists:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=f"未知的模型/服务通道：{provider_key}",
        )
    sets = ["updated_by = :updated_by", "updated_at = NOW()"]
    params: dict[str, Any] = {"k": provider_key, "updated_by": operator}
    for col in ("mode", "base_url", "default_model", "enabled"):
        if col in payload and payload[col] is not None:
            sets.append(f"{col} = :{col}")
            params[col] = payload[col]
    await db.execute(
        text(f"UPDATE sys_ai_provider_configs SET {', '.join(sets)} WHERE provider_key = :k"),
        params,
    )
    await db.commit()
    return await get_ai_hub_overview(db)


async def _collect_platform_biz_snapshot(
    db: AsyncSession,
    question: str,
) -> tuple[list[str], dict[str, Any]]:
    """只读采集当前统一平台真实业务数据，供 AI 分析或 Codex 沙盒使用。"""
    tools_used: list[str] = []
    snapshot: dict[str, Any] = {}
    q = question.lower()

    async def safe_scalar(sql: str) -> int:
        try:
            return int((await db.execute(text(sql))).scalar() or 0)
        except Exception:  # noqa: BLE001
            return 0

    # 1. YS 同步镜像概览（默认采集或关键词命中）
    if any(k in q for k in ("ys", "用友", "同步", "镜像", "订单", "采购", "全面", "概览", "简报", "数据")):
        tools_used.append("ys_sync")
        snapshot["ys_sync"] = {
            "sync_ys_records_rows": await safe_scalar("SELECT COUNT(*) FROM sync_ys_records"),
            "watermarks_count": await safe_scalar("SELECT COUNT(*) FROM sync_ys_watermarks"),
            "sales_contracts_rows": await safe_scalar("SELECT COUNT(*) FROM sync_ys_sales_contracts"),
            "purchase_orders_rows": await safe_scalar("SELECT COUNT(*) FROM sync_ys_purchase_orders"),
            "open_anomalies": await safe_scalar(
                "SELECT COUNT(*) FROM sync_ys_anomalies WHERE status = 'open'"
            ),
        }

    # 2. 全员痛点需求统计
    if any(k in q for k in ("需求", "痛点", "部门", "反馈", "全面", "概览", "简报", "数据")):
        tools_used.append("requirements")
        try:
            req_rows = (
                await db.execute(
                    text(
                        """
                        SELECT status, COUNT(*) AS cnt
                        FROM sys_requirement_intakes
                        GROUP BY status
                        """
                    )
                )
            ).all()
            dept_rows = (
                await db.execute(
                    text(
                        """
                        SELECT COALESCE(department_name, '未填部门') AS dept, COUNT(*) AS cnt
                        FROM sys_requirement_intakes
                        GROUP BY COALESCE(department_name, '未填部门')
                        ORDER BY cnt DESC
                        LIMIT 6
                        """
                    )
                )
            ).all()
            snapshot["requirements"] = {
                "by_status": {str(r.status): int(r.cnt) for r in req_rows},
                "top_departments": [
                    {"dept": str(r.dept), "count": int(r.cnt)} for r in dept_rows
                ],
            }
        except Exception:  # noqa: BLE001
            snapshot["requirements"] = {"by_status": {}, "top_departments": []}

    # 3. 平台规划进展与可并行项
    if any(k in q for k in ("规划", "进展", "并行", "依赖", "蓝图", "能力", "全面", "概览", "简报", "领导")):
        tools_used.append("roadmap")
        try:
            rm_rows = (
                await db.execute(
                    text(
                        """
                        SELECT code, title, category, status, progress_pct, can_parallel
                        FROM sys_platform_roadmap_items
                        ORDER BY priority ASC, code ASC
                        """
                    )
                )
            ).all()
            snapshot["roadmap"] = {
                "total": len(rm_rows),
                "live": sum(1 for r in rm_rows if r.status == "live"),
                "in_progress": sum(1 for r in rm_rows if r.status == "in_progress"),
                "planned": sum(1 for r in rm_rows if r.status == "planned"),
                "parallel_candidates": [
                    {"code": r.code, "title": r.title, "status": r.status}
                    for r in rm_rows
                    if r.can_parallel and r.status != "live"
                ][:6],
            }
        except Exception:  # noqa: BLE001
            snapshot["roadmap"] = {"total": 0}

    # 若未命中特定关键词，默认返回三项核心摘要
    if not tools_used:
        tools_used = ["ys_sync", "requirements", "roadmap"]
        snapshot["ys_sync"] = {
            "sync_ys_records_rows": await safe_scalar("SELECT COUNT(*) FROM sync_ys_records"),
            "watermarks_count": await safe_scalar("SELECT COUNT(*) FROM sync_ys_watermarks"),
        }
        snapshot["requirements"] = {
            "total": await safe_scalar("SELECT COUNT(*) FROM sys_requirement_intakes"),
        }
        snapshot["roadmap"] = {
            "total": await safe_scalar("SELECT COUNT(*) FROM sys_platform_roadmap_items"),
            "live": await safe_scalar(
                "SELECT COUNT(*) FROM sys_platform_roadmap_items WHERE status = 'live'"
            ),
        }

    return tools_used, snapshot


async def _search_kb(
    weknora_cfg: dict[str, Any],
    question: str,
) -> tuple[str, list[dict[str, Any]]]:
    """优先走 WeKnora Live 检索，未配置 Key 或 Mock 时无缝降级到内置消防国标库。"""
    if weknora_cfg.get("mode") == "live" and settings.WEKNORA_API_KEY.strip():
        try:
            url = f"{str(weknora_cfg['base_url']).rstrip('/')}/api/v1/knowledge-search"
            async with httpx.AsyncClient(timeout=10.0) as client:
                resp = await client.post(
                    url,
                    headers={"X-API-Key": settings.WEKNORA_API_KEY.strip()},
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
        except Exception:  # noqa: BLE001
            pass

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
    provider_cfg: dict[str, Any],
    model_override: str | None,
    system_prompt: str,
    user_prompt: str,
) -> tuple[str, str, str]:
    """执行模型推理，返回 (reply_text, actual_model, actual_exec_mode)。"""
    pkey = provider_cfg["provider_key"]
    mode = provider_cfg["mode"]
    base_url = str(provider_cfg["base_url"]).rstrip("/")
    model = (model_override or "").strip() or str(provider_cfg["default_model"])

    if mode != "live":
        return "", model, "mock"

    # 1. 本地 Ollama (/api/chat)
    if pkey == "ollama":
        try:
            async with httpx.AsyncClient(timeout=90.0) as client:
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
        except Exception as exc:  # noqa: BLE001
            return f"（本地 Ollama 实时调用异常：{exc}，已自动回退为本地规则摘要）", model, "mock"

    # 2. DeepSeek / 通义千问 (OpenAI 兼容 /chat/completions)
    if pkey in ("deepseek", "qwen"):
        api_key = (
            settings.DEEPSEEK_API_KEY.strip()
            if pkey == "deepseek"
            else settings.QWEN_API_KEY.strip()
        )
        if not api_key:
            return "", model, "mock"
        try:
            async with httpx.AsyncClient(timeout=60.0) as client:
                resp = await client.post(
                    f"{base_url}/chat/completions",
                    headers={
                        "Authorization": f"Bearer {api_key}",
                        "Content-Type": "application/json",
                    },
                    json={
                        "model": model,
                        "temperature": 0.3,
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
        except Exception as exc:  # noqa: BLE001
            return f"（{pkey} 实时调用异常：{exc}，已自动回退为结构化摘要）", model, "mock"

    return "", model, "mock"


async def _try_codex_cli_readonly(question: str, snapshot_json: str) -> str | None:
    """仅当显式开启 CODEX_RUNNER_ENABLED=true 时调用本机 Codex CLI 只读推理。"""
    if not settings.CODEX_RUNNER_ENABLED:
        return None
    cmd = settings.CODEX_CLI_CMD.strip() or "codex"
    prompt = (
        "你是铁人消防企业只读数据分析引擎。请仅基于以下脱敏 JSON 快照回答问题，"
        "严禁执行写文件或删改命令：\n"
        f"数据快照：{snapshot_json[:4000]}\n用户问题：{question}"
    )
    try:
        proc = await asyncio.create_subprocess_exec(
            cmd,
            "exec",
            "--sandbox",
            "read-only",
            prompt,
            stdout=asyncio.subprocess.PIPE,
            stderr=asyncio.subprocess.PIPE,
        )
        stdout, _ = await asyncio.wait_for(proc.communicate(), timeout=45.0)
        out = stdout.decode("utf-8", errors="ignore").strip()
        if proc.returncode == 0 and out:
            return out
    except Exception:  # noqa: BLE001
        return None
    return None


async def run_ai_chat(
    db: AsyncSession,
    *,
    question: str,
    scene: str,
    provider_key: str,
    model_override: str | None,
    allow_external_summary: bool,
    user: dict[str, Any],
) -> dict[str, Any]:
    t0 = time.monotonic()
    overview = await get_ai_hub_overview(db)
    cfg_map = {p["provider_key"]: p for p in overview["providers"]}

    # 判定数据密级与硬防火墙拦截
    data_zone = "green_public"
    firewall_note: str | None = None
    effective_provider = provider_key if provider_key in cfg_map else "ollama"

    if scene in ("biz_data", "codex_analysis"):
        data_zone = "yellow_summary" if allow_external_summary else "red_internal"
        if data_zone == "red_internal" and effective_provider in ("deepseek", "qwen"):
            effective_provider = "ollama"
            firewall_note = (
                "已触发红区数据防火墙：内部业务数据禁止外发公网，已自动路由至本地 Ollama。"
            )

    tools_used: list[str] = []
    citations: list[dict[str, Any]] = []
    structured_data: dict[str, Any] | None = None
    context_blocks: list[str] = []

    if scene == "kb_qa":
        kb_source, hits = await _search_kb(cfg_map["weknora"], question)
        tools_used.append(kb_source)
        citations = hits
        context_blocks.append(
            "检索到的消防标准与企业知识片段：\n"
            + "\n".join(f"- 【{h['doc']}】{h['summary']}" for h in hits)
        )
    elif scene in ("biz_data", "codex_analysis"):
        tools_used, snapshot = await _collect_platform_biz_snapshot(db, question)
        structured_data = snapshot
        context_blocks.append(
            "当前统一平台实时只读业务数据快照（JSON）：\n"
            + json.dumps(snapshot, ensure_ascii=False, indent=2)
        )

    system_prompt = (
        "你是上海铁人消防成套设备有限公司的「铁人 AI 统一工作台」助手。"
        "请用简洁、务实、结构化的中文回答，严格依据提供的知识片段或平台真实数据快照，"
        "不得编造不存在的数字或规范条款。"
    )
    user_prompt = question
    if context_blocks:
        user_prompt = "\n\n".join(context_blocks) + f"\n\n用户问题：{question}"

    reply_text = ""
    actual_model = (model_override or "").strip() or cfg_map[effective_provider]["default_model"]
    exec_mode = "mock"

    # 若为 Codex 场景且已开启 Codex CLI，优先尝试 Codex 只读沙盒
    if scene == "codex_analysis" and cfg_map["codex"]["mode"] == "live" and structured_data:
        codex_out = await _try_codex_cli_readonly(
            question,
            json.dumps(structured_data, ensure_ascii=False),
        )
        if codex_out:
            reply_text = codex_out
            actual_model = "codex-cli-readonly"
            exec_mode = "live"
            tools_used.append("codex_cli")

    if not reply_text:
        reply_text, actual_model, exec_mode = await _call_llm(
            cfg_map[effective_provider],
            model_override,
            system_prompt,
            user_prompt,
        )

    # Mock 或回退时生成高价值结构化答复（基于真实查库/知识片段，绝不空答）
    if not reply_text or exec_mode == "mock":
        prefix = f"【{effective_provider} · Mock/本地规则模式】"
        if reply_text:
            prefix = f"{reply_text}\n\n"
        if scene == "kb_qa":
            lines = [f"- **{h['doc']}**：{h['summary']}" for h in citations]
            reply_text = (
                f"{prefix}已为你检索到以下消防国标/企业规范依据：\n"
                + "\n".join(lines)
                + "\n\n提示：在上方「引擎配置」切换为 Live 并填入 WeKnora / DeepSeek / Ollama 后即可启用大模型深度综合问答。"
            )
        elif scene in ("biz_data", "codex_analysis"):
            snap = structured_data or {}
            bullets = []
            if "ys_sync" in snap:
                ys = snap["ys_sync"]
                bullets.append(
                    f"- **用友 YS 镜像底座**：单据镜像 `{ys.get('sync_ys_records_rows', 0):,}` 行，"
                    f"水位线 `{ys.get('watermarks_count', 0)}` 个，未闭环异常 `{ys.get('open_anomalies', 0)}` 条。"
                )
            if "requirements" in snap:
                rq = snap["requirements"]
                bullets.append(
                    f"- **全员需求台账**：状态分布 `{json.dumps(rq.get('by_status', rq), ensure_ascii=False)}`。"
                )
            if "roadmap" in snap:
                rm = snap["roadmap"]
                bullets.append(
                    f"- **平台规划进展**：共 `{rm.get('total', 0)}` 项能力，已投产 `{rm.get('live', 0)}` 项，"
                    f"推进中 `{rm.get('in_progress', 0)}` 项，规划中 `{rm.get('planned', 0)}` 项。"
                )
            extra_codex = (
                "\n\n**Codex 沙盒分析建议**：可优先推进无前置阻塞的并行项，并在 `.env` 开启 `CODEX_RUNNER_ENABLED=true` 接入本机 Codex CLI 自动生成深度脚本报告。"
                if scene == "codex_analysis"
                else ""
            )
            reply_text = (
                f"{prefix}已通过只读业务工具拉取当前平台真实数据：\n"
                + "\n".join(bullets)
                + extra_codex
            )
        else:
            reply_text = (
                f"{prefix}已收到你的问题：「{question}」。\n"
                "当前通道处于 Mock 演练模式；点击右上角「模型与引擎配置」将 Ollama / DeepSeek / 通义千问 切换为 Live 直连即可立即体验真实大模型推理。"
            )

    latency_ms = int((time.monotonic() - t0) * 1000)

    # 写入审计日志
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
        "structured_data": structured_data,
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
# 5. api/app/routers/ai_hub.py
# ---------------------------------------------------------------------------
AI_HUB_ROUTER_PY = '''"""铁人 AI 统一工作台 API 路由。"""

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
    scene: Literal["kb_qa", "biz_data", "codex_analysis", "general_chat"] = "kb_qa"
    provider_key: Literal["ollama", "deepseek", "qwen"] = "ollama"
    model_override: str | None = None
    allow_external_summary: bool = False


class AiProviderUpdateRequest(BaseModel):
    mode: Literal["mock", "live"] | None = None
    base_url: str | None = None
    default_model: str | None = None
    enabled: bool | None = None


@router.get("/overview", summary="获取 AI 通道状态、Ollama 本机已拉取模型与业务查数工具")
async def get_ai_hub_overview(
    db: AsyncSession = Depends(get_main_db),
    _user: dict = Depends(get_current_user),
):
    return await ai_hub_service.get_ai_hub_overview(db)


@router.patch("/providers/{provider_key}", summary="管理员热切换模型通道 Mock/Live 模式与默认模型")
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


@router.post("/chat", summary="铁人 AI 统一对话（知识库 / 平台业务查数 / Codex 沙盒 / 通用办公）")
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
# 6. web/src/api/roadmap.ts
# ---------------------------------------------------------------------------
WEB_API_ROADMAP_TS = '''import { authFetch } from "../lib/auth-http";

export type RoadmapLayer =
  | "L1_INFRA"
  | "L2_DATA"
  | "L3_AI"
  | "L4_APP"
  | "L5_PORTAL";
export type RoadmapCategory = "build" | "external" | "integrate";
export type RoadmapTrack = "system" | "ai_parallel";
export type RoadmapStatus =
  | "live"
  | "in_progress"
  | "planned"
  | "blocked"
  | "paused";
export type RoadmapPriority = "P0" | "P1" | "P2";

export interface RoadmapItem {
  readonly id: string;
  readonly code: string;
  readonly title: string;
  readonly layer: RoadmapLayer;
  readonly category: RoadmapCategory;
  readonly track: RoadmapTrack;
  readonly status: RoadmapStatus;
  readonly priority: RoadmapPriority;
  readonly maturity_score: number;
  readonly progress_pct: number;
  readonly can_parallel: boolean;
  readonly depends_on: readonly string[];
  readonly unmet_depends_on: readonly string[];
  readonly is_ready_parallel: boolean;
  readonly owner_dept: string;
  readonly leadership_support_need: string;
  readonly route_path: string | null;
  readonly notes: string;
  readonly updated_by: string;
  readonly updated_at: string | null;
}

export interface RoadmapListResponse {
  readonly items: readonly RoadmapItem[];
  readonly summary: {
    readonly total: number;
    readonly by_category: Readonly<Record<string, number>>;
    readonly by_status: Readonly<Record<string, number>>;
    readonly avg_maturity: number;
    readonly avg_progress_pct: number;
    readonly ready_parallel_count: number;
    readonly dep_waiting_count: number;
  };
}

export interface RoadmapItemPayload {
  code?: string;
  title?: string;
  layer?: RoadmapLayer;
  category?: RoadmapCategory;
  track?: RoadmapTrack;
  status?: RoadmapStatus;
  priority?: RoadmapPriority;
  maturity_score?: number;
  progress_pct?: number;
  can_parallel?: boolean;
  depends_on?: string[];
  owner_dept?: string;
  leadership_support_need?: string;
  route_path?: string | null;
  notes?: string;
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

export async function fetchRoadmapItemsApi(): Promise<RoadmapListResponse> {
  const res = await authFetch("/api/roadmap/items");
  return parseJson<RoadmapListResponse>(res);
}

export async function createRoadmapItemApi(
  payload: RoadmapItemPayload,
): Promise<RoadmapItem> {
  const res = await authFetch("/api/roadmap/items", {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify(payload),
  });
  return parseJson<RoadmapItem>(res);
}

export async function updateRoadmapItemApi(
  id: string,
  payload: RoadmapItemPayload,
): Promise<RoadmapItem> {
  const res = await authFetch(`/api/roadmap/items/${encodeURIComponent(id)}`, {
    method: "PATCH",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify(payload),
  });
  return parseJson<RoadmapItem>(res);
}

export async function deleteRoadmapItemApi(id: string): Promise<void> {
  const res = await authFetch(`/api/roadmap/items/${encodeURIComponent(id)}`, {
    method: "DELETE",
  });
  await parseJson(res);
}
'''


# ---------------------------------------------------------------------------
# 7. web/src/api/aiHub.ts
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
  readonly online: boolean | null;
  readonly detected_models: readonly string[];
  readonly updated_by: string;
}

export interface AiHubOverviewResponse {
  readonly providers: readonly AiProviderStatus[];
  readonly ollama_online: boolean;
  readonly ollama_models: readonly string[];
  readonly biz_tools: readonly { readonly key: string; readonly label: string }[];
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
  readonly structured_data: Record<string, unknown> | null;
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

export async function sendAiChatApi(payload: {
  question: string;
  scene: AiScene;
  provider_key: AiProviderKey;
  model_override?: string;
  allow_external_summary?: boolean;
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
# 8. web/src/pages/roadmap/index.tsx (方向 A：可编辑规划评估控制台)
# ---------------------------------------------------------------------------
WEB_ROADMAP_PAGE_TSX = '''import {
  CheckCircle2,
  Clock,
  Edit3,
  ExternalLink,
  GitBranch,
  Layers,
  Lock,
  Plus,
  Printer,
  RefreshCw,
  Trash2,
  Zap,
} from "lucide-react";
import { useEffect, useMemo, useState } from "react";
import { Link } from "react-router";
import {
  createRoadmapItemApi,
  deleteRoadmapItemApi,
  fetchRoadmapItemsApi,
  type RoadmapCategory,
  type RoadmapItem,
  type RoadmapItemPayload,
  type RoadmapLayer,
  type RoadmapListResponse,
  type RoadmapPriority,
  type RoadmapStatus,
  type RoadmapTrack,
  updateRoadmapItemApi,
} from "../../api/roadmap";
import { Badge } from "#components/ui/badge";
import { Button } from "#components/ui/button";
import {
  Dialog,
  DialogContent,
  DialogDescription,
  DialogFooter,
  DialogHeader,
  DialogTitle,
} from "#components/ui/dialog";
import { Input } from "#components/ui/input";

const LAYER_LABELS: Record<RoadmapLayer, string> = {
  L1_INFRA: "L1 基础设施底座",
  L2_DATA: "L2 数据与计算服务",
  L3_AI: "L3 AI 赋能中枢",
  L4_APP: "L4 统一平台与应用",
  L5_PORTAL: "L5 用户入口与治理",
};

const CATEGORY_META: Record<
  RoadmapCategory,
  { label: string; badgeClass: string }
> = {
  build: {
    label: "自研开发",
    badgeClass: "bg-blue-100 text-blue-800 border-blue-200",
  },
  external: {
    label: "外部/基础建设",
    badgeClass: "bg-amber-100 text-amber-800 border-amber-200",
  },
  integrate: {
    label: "对接体现",
    badgeClass: "bg-emerald-100 text-emerald-800 border-emerald-200",
  },
};

const STATUS_META: Record<
  RoadmapStatus,
  { label: string; badgeClass: string }
> = {
  live: { label: "已投产", badgeClass: "bg-emerald-600 text-white" },
  in_progress: { label: "推进中", badgeClass: "bg-blue-600 text-white" },
  planned: { label: "规划中", badgeClass: "bg-slate-200 text-slate-700" },
  blocked: { label: "受阻待拍板", badgeClass: "bg-red-600 text-white" },
  paused: { label: "暂缓观察", badgeClass: "bg-slate-400 text-white" },
};

const EMPTY_FORM: RoadmapItemPayload = {
  code: "",
  title: "",
  layer: "L4_APP",
  category: "build",
  track: "system",
  status: "planned",
  priority: "P1",
  maturity_score: 0,
  progress_pct: 0,
  can_parallel: false,
  depends_on: [],
  owner_dept: "数字化部 / IT",
  leadership_support_need: "",
  route_path: "",
  notes: "",
};

export default function RoadmapEvalPage() {
  const [data, setData] = useState<RoadmapListResponse | null>(null);
  const [loading, setLoading] = useState(false);
  const [errorMsg, setErrorMsg] = useState<string | null>(null);

  const [viewMode, setViewMode] = useState<
    "matrix" | "parallel" | "leadership"
  >("matrix");
  const [filterCategory, setFilterCategory] = useState<string>("all");
  const [filterStatus, setFilterStatus] = useState<string>("all");
  const [filterTrack, setFilterTrack] = useState<string>("all");

  const [dialogOpen, setDialogOpen] = useState(false);
  const [editingItem, setEditingItem] = useState<RoadmapItem | null>(null);
  const [form, setForm] = useState<RoadmapItemPayload>(EMPTY_FORM);
  const [depsText, setDepsText] = useState("");
  const [saving, setSaving] = useState(false);

  const loadData = async () => {
    setLoading(true);
    setErrorMsg(null);
    try {
      const res = await fetchRoadmapItemsApi();
      setData(res);
    } catch (err) {
      setErrorMsg(err instanceof Error ? err.message : String(err));
    } finally {
      setLoading(false);
    }
  };

  useEffect(() => {
    void loadData();
  }, []);

  const filteredItems = useMemo(() => {
    const items = data?.items ?? [];
    return items.filter((it) => {
      if (filterCategory !== "all" && it.category !== filterCategory) {
        return false;
      }
      if (filterStatus !== "all" && it.status !== filterStatus) return false;
      if (filterTrack !== "all" && it.track !== filterTrack) return false;
      return true;
    });
  }, [data, filterCategory, filterStatus, filterTrack]);

  const openCreate = () => {
    setEditingItem(null);
    setForm({ ...EMPTY_FORM });
    setDepsText("");
    setDialogOpen(true);
  };

  const openEdit = (item: RoadmapItem) => {
    setEditingItem(item);
    setForm({
      code: item.code,
      title: item.title,
      layer: item.layer,
      category: item.category,
      track: item.track,
      status: item.status,
      priority: item.priority,
      maturity_score: item.maturity_score,
      progress_pct: item.progress_pct,
      can_parallel: item.can_parallel,
      depends_on: [...item.depends_on],
      owner_dept: item.owner_dept,
      leadership_support_need: item.leadership_support_need,
      route_path: item.route_path ?? "",
      notes: item.notes,
    });
    setDepsText(item.depends_on.join(", "));
    setDialogOpen(true);
  };

  const handleSave = async () => {
    setSaving(true);
    setErrorMsg(null);
    const deps = depsText
      .split(/[,，\s]+/)
      .map((s) => s.trim().toUpperCase())
      .filter(Boolean);
    try {
      const payload: RoadmapItemPayload = {
        ...form,
        depends_on: deps,
        route_path: (form.route_path || "").trim() || null,
      };
      if (editingItem) {
        await updateRoadmapItemApi(editingItem.id, payload);
      } else {
        await createRoadmapItemApi(payload);
      }
      setDialogOpen(false);
      await loadData();
    } catch (err) {
      setErrorMsg(err instanceof Error ? err.message : String(err));
    } finally {
      setSaving(false);
    }
  };

  const handleQuickStatus = async (item: RoadmapItem, nextStatus: RoadmapStatus) => {
    try {
      const nextProgress =
        nextStatus === "live"
          ? 100
          : nextStatus === "planned"
            ? Math.min(item.progress_pct, 20)
            : item.progress_pct;
      await updateRoadmapItemApi(item.id, {
        status: nextStatus,
        progress_pct: nextProgress,
      });
      await loadData();
    } catch (err) {
      setErrorMsg(err instanceof Error ? err.message : String(err));
    }
  };

  const handleDelete = async (item: RoadmapItem) => {
    try {
      await deleteRoadmapItemApi(item.id);
      await loadData();
    } catch (err) {
      setErrorMsg(err instanceof Error ? err.message : String(err));
    }
  };

  const summary = data?.summary;
  const parallelReadyItems = (data?.items ?? []).filter(
    (it) => it.status !== "live" && it.unmet_depends_on.length === 0 && it.can_parallel,
  );
  const serialBlockedItems = (data?.items ?? []).filter(
    (it) => it.status !== "live" && it.unmet_depends_on.length > 0,
  );

  return (
    <div className="space-y-4">
      {/* 顶部标题与操作栏 */}
      <div className="flex flex-wrap items-start justify-between gap-3">
        <div>
          <div className="text-xs text-muted-foreground">
            总览与治理 › 动态能力评估与演进账本（落库可编辑）
          </div>
          <h1 className="text-2xl font-semibold tracking-tight">
            平台规划评估与演进控制台
          </h1>
          <p className="mt-1 text-xs text-muted-foreground">
            明确区分「自研开发 / 外部基建 / 对接体现」，看清先后硬依赖与可并行通道，按领导投入与资源变化随时调整进度与成熟度。
          </p>
        </div>

        <div className="flex flex-wrap items-center gap-2">
          <Button size="sm" variant="outline" onClick={() => void loadData()}>
            <RefreshCw className={`size-3.5 ${loading ? "animate-spin" : ""}`} />
            刷新
          </Button>
          <Button size="sm" variant="outline" onClick={() => window.print()}>
            <Printer className="size-3.5" />
            打印汇报
          </Button>
          <Button size="sm" onClick={openCreate}>
            <Plus className="size-3.5" />
            新增规划能力
          </Button>
        </div>
      </div>

      {errorMsg && (
        <div className="rounded-xl border border-red-200 bg-red-50 px-3.5 py-2.5 text-xs text-red-700">
          {errorMsg}
        </div>
      )}

      {/* 核心指标卡片 */}
      <div className="grid grid-cols-2 gap-3 lg:grid-cols-6">
        <div className="rounded-xl border bg-card p-3">
          <div className="text-[11px] text-muted-foreground">总规划能力</div>
          <div className="mt-1 text-xl font-bold">{summary?.total ?? 0} 项</div>
          <div className="text-[11px] text-emerald-700">
            已投产 {summary?.by_status.live ?? 0} · 推进中{" "}
            {summary?.by_status.in_progress ?? 0}
          </div>
        </div>
        <div className="rounded-xl border bg-card p-3">
          <div className="text-[11px] text-muted-foreground">自研开发 (Build)</div>
          <div className="mt-1 text-xl font-bold text-blue-700">
            {summary?.by_category.build ?? 0} 项
          </div>
          <div className="text-[11px] text-muted-foreground">铁人 IT 核心自研</div>
        </div>
        <div className="rounded-xl border bg-card p-3">
          <div className="text-[11px] text-muted-foreground">外部/基础建设</div>
          <div className="mt-1 text-xl font-bold text-amber-700">
            {summary?.by_category.external ?? 0} 项
          </div>
          <div className="text-[11px] text-muted-foreground">开源/硬件/制度</div>
        </div>
        <div className="rounded-xl border bg-card p-3">
          <div className="text-[11px] text-muted-foreground">对接体现</div>
          <div className="mt-1 text-xl font-bold text-emerald-700">
            {summary?.by_category.integrate ?? 0} 项
          </div>
          <div className="text-[11px] text-muted-foreground">镜像/SSO/API 聚合</div>
        </div>
        <div className="rounded-xl border bg-card p-3">
          <div className="text-[11px] text-muted-foreground">立即可并行推进</div>
          <div className="mt-1 text-xl font-bold text-indigo-700">
            {summary?.ready_parallel_count ?? 0} 项
          </div>
          <div className="text-[11px] text-muted-foreground">无前置阻塞可先做</div>
        </div>
        <div className="rounded-xl border bg-card p-3">
          <div className="text-[11px] text-muted-foreground">平均成熟度 / 进度</div>
          <div className="mt-1 text-xl font-bold">
            {summary?.avg_maturity ?? 0}/5
          </div>
          <div className="text-[11px] text-muted-foreground">
            综合进度 {summary?.avg_progress_pct ?? 0}%
          </div>
        </div>
      </div>

      {/* 视图切换 + 筛选栏 */}
      <div className="flex flex-wrap items-center justify-between gap-2 rounded-xl border bg-card p-2.5">
        <div className="flex flex-wrap items-center gap-1.5">
          <Button
            size="sm"
            variant={viewMode === "matrix" ? "default" : "ghost"}
            onClick={() => setViewMode("matrix")}
          >
            <Layers className="size-3.5" />
            三类属性评估台账
          </Button>
          <Button
            size="sm"
            variant={viewMode === "parallel" ? "default" : "ghost"}
            onClick={() => setViewMode("parallel")}
          >
            <GitBranch className="size-3.5" />
            串行硬依赖 vs 可并行通道
          </Button>
          <Button
            size="sm"
            variant={viewMode === "leadership" ? "default" : "ghost"}
            onClick={() => setViewMode("leadership")}
          >
            <Zap className="size-3.5" />
            领导资源拍板清单
          </Button>
        </div>

        {viewMode === "matrix" && (
          <div className="flex flex-wrap items-center gap-2 text-xs">
            <select
              value={filterCategory}
              onChange={(e) => setFilterCategory(e.target.value)}
              className="h-8 rounded-md border bg-background px-2 text-xs"
            >
              <option value="all">全部建设属性</option>
              <option value="build">仅自研开发</option>
              <option value="external">仅外部/基础建设</option>
              <option value="integrate">仅对接体现</option>
            </select>
            <select
              value={filterTrack}
              onChange={(e) => setFilterTrack(e.target.value)}
              className="h-8 rounded-md border bg-background px-2 text-xs"
            >
              <option value="all">全部双轨方向</option>
              <option value="system">轨道A：系统化标准规范</option>
              <option value="ai_parallel">轨道B：AI 并行体验</option>
            </select>
            <select
              value={filterStatus}
              onChange={(e) => setFilterStatus(e.target.value)}
              className="h-8 rounded-md border bg-background px-2 text-xs"
            >
              <option value="all">全部状态</option>
              <option value="live">已投产</option>
              <option value="in_progress">推进中</option>
              <option value="planned">规划中</option>
              <option value="blocked">受阻待拍板</option>
              <option value="paused">暂缓观察</option>
            </select>
          </div>
        )}
      </div>

      {/* 视图 1：三类属性可编辑评估台账 */}
      {viewMode === "matrix" && (
        <div className="overflow-x-auto rounded-xl border bg-card">
          <table className="w-full min-w-[960px] text-left text-xs">
            <thead className="border-b bg-muted/40 text-[11px] text-muted-foreground">
              <tr>
                <th className="px-3 py-2.5">编号 / 分层</th>
                <th className="px-3 py-2.5">能力项与备注</th>
                <th className="px-3 py-2.5">建设属性 / 轨道</th>
                <th className="px-3 py-2.5">前置依赖 / 并行</th>
                <th className="px-3 py-2.5">状态（可速切）</th>
                <th className="px-3 py-2.5">进度 & 成熟度</th>
                <th className="px-3 py-2.5 text-right">操作</th>
              </tr>
            </thead>
            <tbody className="divide-y">
              {filteredItems.map((it) => (
                <tr key={it.id} className="hover:bg-muted/20">
                  <td className="px-3 py-2.5 align-top">
                    <div className="font-mono font-bold text-slate-800 dark:text-foreground">
                      {it.code}
                    </div>
                    <div className="mt-0.5 text-[10px] text-muted-foreground">
                      {LAYER_LABELS[it.layer]}
                    </div>
                    <Badge variant="outline" className="mt-1 text-[10px]">
                      {it.priority}
                    </Badge>
                  </td>
                  <td className="max-w-xs px-3 py-2.5 align-top">
                    <div className="font-semibold text-foreground">{it.title}</div>
                    <div className="mt-1 text-[11px] text-muted-foreground">
                      责任方：{it.owner_dept}
                    </div>
                    {it.notes && (
                      <div className="mt-1 text-[11px] text-slate-600 dark:text-slate-400">
                        {it.notes}
                      </div>
                    )}
                    {it.route_path && (
                      <Link
                        to={it.route_path}
                        className="mt-1 inline-flex items-center gap-1 text-[11px] text-blue-600 hover:underline"
                      >
                        进入页面 ({it.route_path})
                        <ExternalLink className="size-3" />
                      </Link>
                    )}
                  </td>
                  <td className="px-3 py-2.5 align-top">
                    <span
                      className={`inline-block rounded-md border px-2 py-0.5 text-[11px] font-medium ${CATEGORY_META[it.category].badgeClass}`}
                    >
                      {CATEGORY_META[it.category].label}
                    </span>
                    <div className="mt-1.5 text-[11px] text-muted-foreground">
                      {it.track === "ai_parallel"
                        ? "⚡ AI 并行体验轨"
                        : "🧱 系统化规范轨"}
                    </div>
                  </td>
                  <td className="px-3 py-2.5 align-top">
                    {it.depends_on.length === 0 ? (
                      <span className="text-[11px] text-emerald-700">无硬前置</span>
                    ) : (
                      <div className="flex flex-wrap gap-1">
                        {it.depends_on.map((dep) => {
                          const unmet = it.unmet_depends_on.includes(dep);
                          return (
                            <span
                              key={dep}
                              className={`rounded px-1.5 py-0.5 font-mono text-[10px] ${
                                unmet
                                  ? "bg-red-100 text-red-700"
                                  : "bg-emerald-100 text-emerald-700"
                              }`}
                            >
                              {unmet ? "⏳" : "✓"} {dep}
                            </span>
                          );
                        })}
                      </div>
                    )}
                    <div className="mt-1.5 text-[10px] text-muted-foreground">
                      {it.can_parallel ? "允许并行推进" : "需按序串行"}
                    </div>
                  </td>
                  <td className="px-3 py-2.5 align-top">
                    <select
                      value={it.status}
                      onChange={(e) =>
                        void handleQuickStatus(it, e.target.value as RoadmapStatus)
                      }
                      className={`h-7 rounded-md px-2 text-[11px] font-medium ${STATUS_META[it.status].badgeClass}`}
                    >
                      <option value="live" className="bg-white text-slate-900">
                        已投产
                      </option>
                      <option value="in_progress" className="bg-white text-slate-900">
                        推进中
                      </option>
                      <option value="planned" className="bg-white text-slate-900">
                        规划中
                      </option>
                      <option value="blocked" className="bg-white text-slate-900">
                        受阻待拍板
                      </option>
                      <option value="paused" className="bg-white text-slate-900">
                        暂缓观察
                      </option>
                    </select>
                  </td>
                  <td className="px-3 py-2.5 align-top">
                    <div className="flex items-center justify-between text-[11px]">
                      <span className="font-mono font-semibold">
                        {it.progress_pct}%
                      </span>
                      <span className="text-amber-600">
                        {"★".repeat(it.maturity_score)}
                        {"☆".repeat(5 - it.maturity_score)}
                      </span>
                    </div>
                    <div className="mt-1 h-1.5 w-28 overflow-hidden rounded-full bg-slate-200">
                      <div
                        className="h-full bg-blue-600"
                        style={{ width: `${it.progress_pct}%` }}
                      />
                    </div>
                  </td>
                  <td className="px-3 py-2.5 text-right align-top">
                    <div className="inline-flex items-center gap-1">
                      <Button
                        size="sm"
                        variant="ghost"
                        onClick={() => openEdit(it)}
                        title="编辑能力评估详情"
                      >
                        <Edit3 className="size-3.5" />
                      </Button>
                      <Button
                        size="sm"
                        variant="ghost"
                        onClick={() => void handleDelete(it)}
                        title="删除此项"
                      >
                        <Trash2 className="size-3.5 text-red-500" />
                      </Button>
                    </div>
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      )}

      {/* 视图 2：串行硬依赖 vs 立即可并行通道 */}
      {viewMode === "parallel" && (
        <div className="grid grid-cols-1 gap-4 lg:grid-cols-2">
          <div className="rounded-xl border border-indigo-200 bg-indigo-50/40 p-4 dark:border-indigo-900/50 dark:bg-indigo-950/20">
            <div className="flex items-center gap-2 font-semibold text-indigo-900 dark:text-indigo-300">
              <CheckCircle2 className="size-4" />
              零前置阻塞 · 立即可并行推进 ({parallelReadyItems.length} 项)
            </div>
            <p className="mt-1 text-xs text-muted-foreground">
              不依赖其他部门先行改流程，IT 或单个部门立刻就能做出直观体感。
            </p>
            <div className="mt-3 space-y-2">
              {parallelReadyItems.map((it) => (
                <div
                  key={it.id}
                  className="rounded-lg border bg-card p-3 text-xs shadow-xs"
                >
                  <div className="flex items-center justify-between gap-2">
                    <span className="font-semibold">
                      [{it.code}] {it.title}
                    </span>
                    <span
                      className={`rounded border px-1.5 py-0.5 text-[10px] ${CATEGORY_META[it.category].badgeClass}`}
                    >
                      {CATEGORY_META[it.category].label}
                    </span>
                  </div>
                  <div className="mt-1 text-[11px] text-muted-foreground">
                    当前进度 {it.progress_pct}% · 责任方：{it.owner_dept}
                  </div>
                </div>
              ))}
            </div>
          </div>

          <div className="rounded-xl border border-amber-200 bg-amber-50/40 p-4 dark:border-amber-900/50 dark:bg-amber-950/20">
            <div className="flex items-center gap-2 font-semibold text-amber-900 dark:text-amber-300">
              <Lock className="size-4" />
              存在未完成前置硬依赖 · 必须串行等待 ({serialBlockedItems.length} 项)
            </div>
            <p className="mt-1 text-xs text-muted-foreground">
              前置条件未落稳前强行开发会返工，先推动红色未满足的前置项。
            </p>
            <div className="mt-3 space-y-2">
              {serialBlockedItems.map((it) => (
                <div
                  key={it.id}
                  className="rounded-lg border bg-card p-3 text-xs shadow-xs"
                >
                  <div className="flex items-center justify-between gap-2">
                    <span className="font-semibold">
                      [{it.code}] {it.title}
                    </span>
                    <Badge variant="outline">{it.priority}</Badge>
                  </div>
                  <div className="mt-1.5 flex flex-wrap items-center gap-1 text-[11px]">
                    <Clock className="size-3 text-red-500" />
                    <span className="text-red-700">等待前置：</span>
                    {it.unmet_depends_on.map((dep) => (
                      <span
                        key={dep}
                        className="rounded bg-red-100 px-1.5 py-0.5 font-mono text-[10px] text-red-700"
                      >
                        {dep}
                      </span>
                    ))}
                  </div>
                  {it.leadership_support_need && (
                    <div className="mt-1 text-[11px] text-amber-800 dark:text-amber-300">
                      解锁所需支持：{it.leadership_support_need}
                    </div>
                  )}
                </div>
              ))}
            </div>
          </div>
        </div>
      )}

      {/* 视图 3：领导资源拍板清单 */}
      {viewMode === "leadership" && (
        <div className="grid grid-cols-1 gap-3 md:grid-cols-2">
          {(data?.items ?? [])
            .filter((it) => it.status !== "live" && it.leadership_support_need)
            .map((it) => (
              <div key={it.id} className="rounded-xl border bg-card p-3.5 text-xs">
                <div className="flex items-center justify-between gap-2">
                  <div className="font-semibold text-foreground">
                    [{it.code}] {it.title}
                  </div>
                  <span
                    className={`rounded px-2 py-0.5 text-[10px] font-medium ${STATUS_META[it.status].badgeClass}`}
                  >
                    {STATUS_META[it.status].label}
                  </span>
                </div>
                <div className="mt-2 rounded-lg bg-amber-50/80 p-2.5 text-amber-950 dark:bg-amber-950/30 dark:text-amber-200">
                  <strong>需要领导拍板 / 部门配合：</strong>
                  {it.leadership_support_need}
                </div>
                <div className="mt-2 flex items-center justify-between text-[11px] text-muted-foreground">
                  <span>
                    属性：{CATEGORY_META[it.category].label} · 责任方：{it.owner_dept}
                  </span>
                  <Button size="sm" variant="ghost" onClick={() => openEdit(it)}>
                    调整评估
                  </Button>
                </div>
              </div>
            ))}
        </div>
      )}

      {/* 新增 / 编辑弹窗 */}
      <Dialog open={dialogOpen} onOpenChange={setDialogOpen}>
        <DialogContent className="max-h-[88vh] max-w-xl overflow-y-auto text-xs">
          <DialogHeader>
            <DialogTitle>
              {editingItem ? `编辑规划项 · ${editingItem.code}` : "新增平台规划能力"}
            </DialogTitle>
            <DialogDescription>
              所有修改实时写入数据库，用于动态评估建设进展与汇报资源需求。
            </DialogDescription>
          </DialogHeader>

          <div className="grid grid-cols-1 gap-3 sm:grid-cols-2">
            <label className="space-y-1">
              <span className="text-muted-foreground">编号（如 L4-08）</span>
              <Input
                value={form.code ?? ""}
                disabled={Boolean(editingItem)}
                onChange={(e) => setForm({ ...form, code: e.target.value })}
                placeholder="L4-08"
                className="h-8 text-xs"
              />
            </label>
            <label className="space-y-1">
              <span className="text-muted-foreground">所属架构层</span>
              <select
                value={form.layer}
                onChange={(e) =>
                  setForm({ ...form, layer: e.target.value as RoadmapLayer })
                }
                className="h-8 w-full rounded-md border bg-background px-2 text-xs"
              >
                {Object.entries(LAYER_LABELS).map(([k, v]) => (
                  <option key={k} value={k}>
                    {v}
                  </option>
                ))}
              </select>
            </label>
            <label className="space-y-1 sm:col-span-2">
              <span className="text-muted-foreground">能力名称</span>
              <Input
                value={form.title ?? ""}
                onChange={(e) => setForm({ ...form, title: e.target.value })}
                className="h-8 text-xs"
              />
            </label>
            <label className="space-y-1">
              <span className="text-muted-foreground">建设属性</span>
              <select
                value={form.category}
                onChange={(e) =>
                  setForm({
                    ...form,
                    category: e.target.value as RoadmapCategory,
                  })
                }
                className="h-8 w-full rounded-md border bg-background px-2 text-xs"
              >
                <option value="build">自研开发 (Build)</option>
                <option value="external">外部/基础建设 (External)</option>
                <option value="integrate">对接体现 (Integrate)</option>
              </select>
            </label>
            <label className="space-y-1">
              <span className="text-muted-foreground">双轨方向</span>
              <select
                value={form.track}
                onChange={(e) =>
                  setForm({ ...form, track: e.target.value as RoadmapTrack })
                }
                className="h-8 w-full rounded-md border bg-background px-2 text-xs"
              >
                <option value="system">轨道A：系统化标准规范</option>
                <option value="ai_parallel">轨道B：AI 并行体验</option>
              </select>
            </label>
            <label className="space-y-1">
              <span className="text-muted-foreground">当前状态</span>
              <select
                value={form.status}
                onChange={(e) =>
                  setForm({ ...form, status: e.target.value as RoadmapStatus })
                }
                className="h-8 w-full rounded-md border bg-background px-2 text-xs"
              >
                <option value="live">已投产</option>
                <option value="in_progress">推进中</option>
                <option value="planned">规划中</option>
                <option value="blocked">受阻待拍板</option>
                <option value="paused">暂缓观察</option>
              </select>
            </label>
            <label className="space-y-1">
              <span className="text-muted-foreground">优先级</span>
              <select
                value={form.priority}
                onChange={(e) =>
                  setForm({
                    ...form,
                    priority: e.target.value as RoadmapPriority,
                  })
                }
                className="h-8 w-full rounded-md border bg-background px-2 text-xs"
              >
                <option value="P0">P0（最紧迫）</option>
                <option value="P1">P1（第二批）</option>
                <option value="P2">P2（按需演进）</option>
              </select>
            </label>
            <label className="space-y-1">
              <span className="text-muted-foreground">
                成熟度打分 (0–5)：{form.maturity_score}
              </span>
              <Input
                type="number"
                min={0}
                max={5}
                value={form.maturity_score ?? 0}
                onChange={(e) =>
                  setForm({ ...form, maturity_score: Number(e.target.value) })
                }
                className="h-8 text-xs"
              />
            </label>
            <label className="space-y-1">
              <span className="text-muted-foreground">
                实际完成度 (%)：{form.progress_pct}%
              </span>
              <Input
                type="number"
                min={0}
                max={100}
                value={form.progress_pct ?? 0}
                onChange={(e) =>
                  setForm({ ...form, progress_pct: Number(e.target.value) })
                }
                className="h-8 text-xs"
              />
            </label>
            <label className="space-y-1">
              <span className="text-muted-foreground">
                前置依赖编号（逗号分隔，如 L2-01, L2-02）
              </span>
              <Input
                value={depsText}
                onChange={(e) => setDepsText(e.target.value)}
                placeholder="留空表示无前置硬依赖"
                className="h-8 text-xs"
              />
            </label>
            <label className="flex items-center gap-2 pt-5">
              <input
                type="checkbox"
                checked={Boolean(form.can_parallel)}
                onChange={(e) =>
                  setForm({ ...form, can_parallel: e.target.checked })
                }
                className="size-4 accent-blue-600"
              />
              <span>允许与其他主线并行推进</span>
            </label>
            <label className="space-y-1">
              <span className="text-muted-foreground">责任部门</span>
              <Input
                value={form.owner_dept ?? ""}
                onChange={(e) =>
                  setForm({ ...form, owner_dept: e.target.value })
                }
                className="h-8 text-xs"
              />
            </label>
            <label className="space-y-1">
              <span className="text-muted-foreground">平台跳转路由（可选）</span>
              <Input
                value={form.route_path ?? ""}
                onChange={(e) =>
                  setForm({ ...form, route_path: e.target.value })
                }
                placeholder="/ai-hub"
                className="h-8 text-xs"
              />
            </label>
            <label className="space-y-1 sm:col-span-2">
              <span className="text-muted-foreground">
                需要领导拍板 / 跨部门提供的支持条件
              </span>
              <Input
                value={form.leadership_support_need ?? ""}
                onChange={(e) =>
                  setForm({ ...form, leadership_support_need: e.target.value })
                }
                className="h-8 text-xs"
              />
            </label>
            <label className="space-y-1 sm:col-span-2">
              <span className="text-muted-foreground">评估备注</span>
              <Input
                value={form.notes ?? ""}
                onChange={(e) => setForm({ ...form, notes: e.target.value })}
                className="h-8 text-xs"
              />
            </label>
          </div>

          <DialogFooter>
            <Button
              variant="outline"
              size="sm"
              onClick={() => setDialogOpen(false)}
            >
              取消
            </Button>
            <Button size="sm" disabled={saving} onClick={() => void handleSave()}>
              {saving ? "保存中..." : "保存评估"}
            </Button>
          </DialogFooter>
        </DialogContent>
      </Dialog>
    </div>
  );
}
'''


# ---------------------------------------------------------------------------
# 9. web/src/pages/ai-hub/index.tsx (方向 B：全员友好 AI 统一工作台)
# ---------------------------------------------------------------------------
WEB_AI_HUB_PAGE_TSX = '''import {
  BookOpen,
  Bot,
  Database,
  Loader2,
  Send,
  Settings2,
  ShieldAlert,
  ShieldCheck,
  Sparkles,
  TerminalSquare,
} from "lucide-react";
import { useEffect, useState } from "react";
import {
  type AiAuditLogItem,
  type AiChatResponse,
  type AiHubOverviewResponse,
  type AiProviderKey,
  type AiScene,
  fetchAiAuditLogsApi,
  fetchAiHubOverviewApi,
  sendAiChatApi,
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

const SCENES: readonly {
  readonly key: AiScene;
  readonly label: string;
  readonly desc: string;
  readonly zoneHint: string;
}[] = [
  {
    key: "kb_qa",
    label: "消防国标 & 企业知识库",
    desc: "查 GB 50974 / GB 50016 / 3C 认证 / 公司制度（对接 WeKnora）",
    zoneHint: "绿区/内网检索",
  },
  {
    key: "biz_data",
    label: "问平台各部门真实数据",
    desc: "只读查用友 YS 镜像、全员痛点需求、平台进展（红区默认走本地 Ollama）",
    zoneHint: "红区默认不出内网",
  },
  {
    key: "codex_analysis",
    label: "Codex 智能数据分析",
    desc: "业务骨干 / 管理员双模式：基于只读快照做深度分析与改善建议",
    zoneHint: "受控只读沙盒",
  },
  {
    key: "general_chat",
    label: "通用办公与文案助手",
    desc: "邮件润色、会议纪要、标书框架、日常办公（DeepSeek / 通义千问 / Ollama）",
    zoneHint: "公网绿区可用",
  },
];

const QUICK_PROMPTS: Record<AiScene, readonly string[]> = {
  kb_qa: [
    "GB 50974 对消防水泵控制柜防护等级和机械应急启泵有什么硬性要求？",
    "消防成套设备出厂前，3C 认证和型检报告有哪些零漏带检查项？",
    "铁人消防群晖 NAS 四级受控目录与 ECN 变更怎么配合？",
  ],
  biz_data: [
    "帮我汇总一下当前平台用友 YS 同步数据、全员痛点需求和规划进展概览",
    "当前各部门提报的痛点需求分布情况怎么样？",
    "平台规划里还有哪些能力是零前置阻塞、可以立刻并行推进的？",
  ],
  codex_analysis: [
    "基于当前平台真实数据，生成一份给领导看的本周数智化进展与待拍板简报",
    "对比当前已投产与规划中的能力，分析接下来的最优并行落地顺序",
  ],
  general_chat: [
    "帮我起草一封给供应商的催货沟通邮件，语气专业且强调消防项目交期节点",
    "帮我把消防泵房现场调试检查步骤整理成一张简明清单",
  ],
};

export default function AiHubPage() {
  const [activeTab, setActiveTab] = useState<"chat" | "config">("chat");
  const [overview, setOverview] = useState<AiHubOverviewResponse | null>(null);
  const [auditLogs, setAuditLogs] = useState<readonly AiAuditLogItem[]>([]);

  const [scene, setScene] = useState<AiScene>("kb_qa");
  const [provider, setProvider] = useState<AiProviderKey>("ollama");
  const [modelOverride, setModelOverride] = useState("");
  const [allowExternalSummary, setAllowExternalSummary] = useState(false);

  const [input, setInput] = useState("");
  const [sending, setSending] = useState(false);
  const [messages, setMessages] = useState<ChatMessage[]>([]);
  const [banner, setBanner] = useState<string | null>(null);

  const loadOverview = async () => {
    try {
      const ov = await fetchAiHubOverviewApi();
      setOverview(ov);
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
    void loadOverview();
    void loadAudit();
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, []);

  const handleSend = async (customText?: string) => {
    const q = (customText ?? input).trim();
    if (!q || sending) return;
    setInput("");
    setSending(true);
    setBanner(null);

    const userMsg: ChatMessage = {
      id: `u_${Date.now()}`,
      role: "user",
      text: q,
    };
    setMessages((prev) => [...prev, userMsg]);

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
      });
      setMessages((prev) => [
        ...prev,
        {
          id: `a_${Date.now()}`,
          role: "assistant",
          text: res.reply,
          meta: res,
        },
      ]);
      void loadAudit();
    } catch (err) {
      setBanner(err instanceof Error ? err.message : String(err));
    } finally {
      setSending(false);
    }
  };

  const handleToggleProviderMode = async (
    key: string,
    nextMode: "mock" | "live",
  ) => {
    setBanner(null);
    try {
      const ov = await updateAiProviderApi(key, { mode: nextMode });
      setOverview(ov);
      setBanner(`已将通道 ${key} 切换为 ${nextMode.toUpperCase()} 模式。`);
    } catch (err) {
      setBanner(err instanceof Error ? err.message : String(err));
    }
  };

  const isRedZoneScene =
    (scene === "biz_data" || scene === "codex_analysis") &&
    !allowExternalSummary;

  return (
    <div className="space-y-4">
      {/* 顶部标题与双视图切换 */}
      <div className="flex flex-wrap items-start justify-between gap-3">
        <div>
          <div className="text-xs text-muted-foreground">
            L3 AI 赋能中枢 › 不分部门门槛 · 全员友好统一入口
          </div>
          <h1 className="flex items-center gap-2 text-2xl font-semibold tracking-tight">
            <Sparkles className="size-5 text-blue-600" />
            铁人 AI 统一工作台
          </h1>
          <p className="mt-1 text-xs text-muted-foreground">
            统一汇聚消防国标/企业知识库（WeKnora）、平台各部门只读业务查数、Codex 数据分析沙盒，以及本地 Ollama / DeepSeek / 通义千问密级路由。
          </p>
        </div>

        <div className="flex items-center gap-2">
          <Button
            size="sm"
            variant={activeTab === "chat" ? "default" : "outline"}
            onClick={() => setActiveTab("chat")}
          >
            <Bot className="size-3.5" />
            AI 对话工作台
          </Button>
          <Button
            size="sm"
            variant={activeTab === "config" ? "default" : "outline"}
            onClick={() => {
              setActiveTab("config");
              void loadOverview();
              void loadAudit();
            }}
          >
            <Settings2 className="size-3.5" />
            模型路由与审计 ({overview?.ollama_online ? "Ollama在线" : "配置"})
          </Button>
        </div>
      </div>

      {banner && (
        <div className="rounded-xl border border-blue-200 bg-blue-50 px-3.5 py-2 text-xs text-blue-800">
          {banner}
        </div>
      )}

      {/* Tab 1: 全员友好 AI 对话工作台 */}
      {activeTab === "chat" && (
        <div className="grid grid-cols-1 gap-4 lg:grid-cols-12">
          {/* 左侧：场景选择 + 模型与密级控制 */}
          <div className="space-y-3 lg:col-span-4">
            <div className="rounded-xl border bg-card p-3">
              <div className="mb-2 text-xs font-semibold text-foreground">
                1. 选择使用场景（免门槛切换）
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
                        {sc.key === "kb_qa" && (
                          <BookOpen className="size-3.5 text-emerald-600" />
                        )}
                        {sc.key === "biz_data" && (
                          <Database className="size-3.5 text-blue-600" />
                        )}
                        {sc.key === "codex_analysis" && (
                          <TerminalSquare className="size-3.5 text-indigo-600" />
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

            <div className="rounded-xl border bg-card p-3 text-xs">
              <div className="mb-2 font-semibold text-foreground">
                2. 模型通道与数据防火墙
              </div>
              <div className="space-y-2">
                <select
                  value={provider}
                  onChange={(e) => setProvider(e.target.value as AiProviderKey)}
                  className="h-8 w-full rounded-md border bg-background px-2 text-xs"
                >
                  <option value="ollama">
                    本地 Ollama（内网红区默认 ·{" "}
                    {overview?.ollama_online ? "已检测到服务" : "离线/Mock"}）
                  </option>
                  <option value="deepseek">DeepSeek（公网绿区）</option>
                  <option value="qwen">通义千问 Qwen（公网绿区）</option>
                </select>

                {provider === "ollama" && (
                  <div className="space-y-1">
                    <span className="text-[11px] text-muted-foreground">
                      本地 Ollama 模型（自动探测本机已拉取模型）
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
                        placeholder="如 gpt-oss:20b 或 qwen2.5:14b"
                        className="h-8 font-mono text-xs"
                      />
                    )}
                  </div>
                )}

                {(scene === "biz_data" || scene === "codex_analysis") && (
                  <label className="flex items-start gap-2 rounded-lg bg-muted/40 p-2 text-[11px]">
                    <input
                      type="checkbox"
                      checked={allowExternalSummary}
                      onChange={(e) => setAllowExternalSummary(e.target.checked)}
                      className="mt-0.5 size-3.5 accent-blue-600"
                    />
                    <span>
                      允许仅将<strong>脱敏汇总摘要</strong>发往 DeepSeek/千问（默认关闭，强锁本地 Ollama）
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
                      <span>当前为绿区/脱敏模式：可自由选择本地或公网模型</span>
                    </>
                  )}
                </div>
              </div>
            </div>
          </div>

          {/* 右侧：对话主窗 */}
          <div className="flex min-h-[540px] flex-col rounded-xl border bg-card lg:col-span-8">
            <div className="flex-1 space-y-3 overflow-y-auto p-4">
              {messages.length === 0 ? (
                <div className="space-y-4 py-8 text-center">
                  <div className="mx-auto flex size-12 items-center justify-center rounded-2xl bg-blue-50 text-blue-600">
                    <Sparkles className="size-6" />
                  </div>
                  <div>
                    <div className="text-base font-semibold">
                      欢迎体验铁人 AI 统一工作台
                    </div>
                    <p className="mt-1 text-xs text-muted-foreground">
                      点下方任意示例直接提问，支持查消防国标、查平台实时业务数据、以及 Codex 智能分析。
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
                      className={`max-w-[88%] rounded-2xl px-3.5 py-2.5 text-xs leading-relaxed ${
                        msg.role === "user"
                          ? "bg-blue-600 text-white"
                          : "border bg-muted/30 text-foreground"
                      }`}
                    >
                      {msg.meta?.firewall_note && (
                        <div className="mb-2 rounded-md bg-amber-100 px-2 py-1 text-[11px] text-amber-900">
                          🛡️ {msg.meta.firewall_note}
                        </div>
                      )}
                      <div className="whitespace-pre-wrap">{msg.text}</div>
                      {msg.meta && (
                        <div className="mt-2 flex flex-wrap items-center gap-1.5 border-t border-border/60 pt-2 text-[10px] text-muted-foreground">
                          <Badge variant="outline" className="text-[10px]">
                            {msg.meta.provider_key} / {msg.meta.model_name}
                          </Badge>
                          <Badge variant="secondary" className="text-[10px]">
                            {msg.meta.execution_mode.toUpperCase()}
                          </Badge>
                          <span>耗时 {msg.meta.latency_ms}ms</span>
                          {msg.meta.tools_used.length > 0 && (
                            <span>工具：{msg.meta.tools_used.join(", ")}</span>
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
                  placeholder="输入你的问题（例如：查当前 YS 同步与痛点需求概览，或查 GB 50974 规范）..."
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

      {/* Tab 2: 模型路由 Mock/Live 热切换与审计日志 */}
      {activeTab === "config" && (
        <div className="space-y-4">
          <div className="grid grid-cols-1 gap-3 md:grid-cols-2 lg:grid-cols-3">
            {(overview?.providers ?? []).map((p) => (
              <div key={p.provider_key} className="rounded-xl border bg-card p-3.5 text-xs">
                <div className="flex items-center justify-between gap-2">
                  <div className="font-semibold text-foreground">
                    {p.display_name}
                  </div>
                  <Badge
                    variant={p.mode === "live" ? "default" : "secondary"}
                  >
                    {p.mode.toUpperCase()}
                  </Badge>
                </div>
                <div className="mt-2 space-y-1 text-[11px] text-muted-foreground">
                  <div>地址/命令：{p.base_url}</div>
                  <div>默认模型：{p.default_model}</div>
                  <div>
                    凭证状态：
                    {p.api_key_configured ? (
                      <span className="text-emerald-700">✓ .env 已配置</span>
                    ) : (
                      <span className="text-amber-700">待在 .env 填入凭证</span>
                    )}
                  </div>
                  {p.detected_models.length > 0 && (
                    <div className="text-blue-700">
                      本机模型：{p.detected_models.slice(0, 4).join(", ")}
                    </div>
                  )}
                </div>
                <div className="mt-3 flex items-center gap-2">
                  <Button
                    size="sm"
                    variant={p.mode === "mock" ? "default" : "outline"}
                    onClick={() =>
                      void handleToggleProviderMode(p.provider_key, "mock")
                    }
                  >
                    Mock 演练
                  </Button>
                  <Button
                    size="sm"
                    variant={p.mode === "live" ? "default" : "outline"}
                    onClick={() =>
                      void handleToggleProviderMode(p.provider_key, "live")
                    }
                  >
                    Live 直连
                  </Button>
                </div>
              </div>
            ))}
          </div>

          <div className="rounded-xl border bg-card p-3.5">
            <div className="mb-2 text-xs font-semibold">
              最近 30 条 AI 密级路由与工具调用审计日志
            </div>
            <div className="overflow-x-auto">
              <table className="w-full text-left text-[11px]">
                <thead className="border-b text-muted-foreground">
                  <tr>
                    <th className="py-1.5 pr-3">时间</th>
                    <th className="py-1.5 pr-3">用户</th>
                    <th className="py-1.5 pr-3">场景 / 密级</th>
                    <th className="py-1.5 pr-3">通道 / 模式</th>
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
                        colSpan={6}
                        className="py-4 text-center text-muted-foreground"
                      >
                        暂无调用记录，发送一条 AI 提问后即可在此看到完整密级审计。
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
    print("开始落地双轨升级：可编辑规划评估台 (/roadmap) + 全员 AI 统一工作台 (/ai-hub)...")

    # 1. 写入数据库迁移与后端服务/路由
    write_file(
        "api/alembic/versions/20261219_1900_b8c9d0e1f2a3_roadmap_eval_and_ai_hub.py",
        ALEMBIC_MIGRATION_PY,
    )
    write_file("api/app/services/roadmap_service.py", ROADMAP_SERVICE_PY)
    write_file("api/app/routers/roadmap.py", ROADMAP_ROUTER_PY)
    write_file("api/app/services/ai_hub_service.py", AI_HUB_SERVICE_PY)
    write_file("api/app/routers/ai_hub.py", AI_HUB_ROUTER_PY)

    # 2. 更新 api/app/core/config.py 增加 AI 网关配置
    patch_file(
        "api/app/core/config.py",
        "AI_GATEWAY_MODE",
        """    # AI 服务底座
    OLLAMA_BASE_URL: str = "http://127.0.0.1:11434"
    WEKNORA_BASE_URL: str = "http://127.0.0.1:8080\"""",
        """    # AI 服务底座与多模型密级路由（支持 mock / live 热切换）
    AI_GATEWAY_MODE: str = "mock"  # mock | live
    OLLAMA_BASE_URL: str = "http://127.0.0.1:11434"
    OLLAMA_DEFAULT_MODEL: str = "gpt-oss:20b"
    WEKNORA_BASE_URL: str = "http://127.0.0.1:8080"
    WEKNORA_API_KEY: str = ""
    WEKNORA_KB_ID: str = ""
    DEEPSEEK_API_KEY: str = ""
    DEEPSEEK_BASE_URL: str = "https://api.deepseek.com/v1"
    DEEPSEEK_MODEL: str = "deepseek-chat"
    QWEN_API_KEY: str = ""
    QWEN_BASE_URL: str = "https://dashscope.aliyuncs.com/compatible-mode/v1"
    QWEN_MODEL: str = "qwen-plus"
    CODEX_RUNNER_ENABLED: bool = False
    CODEX_CLI_CMD: str = "codex\"""",
        "增加 AI 多模型与 Codex 网关配置",
    )

    # 3. 注册 roadmap 与 ai_hub 路由到 api/app/main.py
    patch_file(
        "api/app/main.py",
        "ai_hub,",
        """from app.routers import (
    analytics,
    auth,""",
        """from app.routers import (
    ai_hub,
    analytics,
    auth,""",
        "导入 ai_hub 路由模块",
    )
    patch_file(
        "api/app/main.py",
        "roadmap,",
        """    requirements,
    sync,""",
        """    requirements,
    roadmap,
    sync,""",
        "导入 roadmap 路由模块",
    )
    patch_file(
        "api/app/main.py",
        "app.include_router(roadmap.router)",
        """app.include_router(requirements.router)
app.include_router(mrp_audit_router)""",
        """app.include_router(requirements.router)
app.include_router(roadmap.router)
app.include_router(ai_hub.router)
app.include_router(mrp_audit_router)""",
        "挂载 roadmap 与 ai_hub 路由",
    )

    # 4. 补充 .env.example
    env_ex = ROOT / ".env.example"
    if env_ex.exists():
        env_txt = env_ex.read_text(encoding="utf-8")
        if "DEEPSEEK_API_KEY" not in env_txt:
            env_ex.write_text(
                env_txt
                + """
# --- 8. 铁人 AI 统一工作台（Ollama / DeepSeek / 通义千问 / WeKnora / Codex） ---
AI_GATEWAY_MODE=mock
OLLAMA_BASE_URL=http://127.0.0.1:11434
OLLAMA_DEFAULT_MODEL=gpt-oss:20b
WEKNORA_BASE_URL=http://127.0.0.1:8080
WEKNORA_API_KEY=
DEEPSEEK_API_KEY=
DEEPSEEK_BASE_URL=https://api.deepseek.com/v1
DEEPSEEK_MODEL=deepseek-chat
QWEN_API_KEY=
QWEN_BASE_URL=https://dashscope.aliyuncs.com/compatible-mode/v1
QWEN_MODEL=qwen-plus
CODEX_RUNNER_ENABLED=false
CODEX_CLI_CMD=codex
""",
                encoding="utf-8",
            )
            print("  [PATCH] .env.example (补充 AI 网关配置模板)")
        else:
            print("  [SKIP ] .env.example (已包含 DEEPSEEK_API_KEY)")

    # 5. 写入前端 API 与页面
    write_file("web/src/api/roadmap.ts", WEB_API_ROADMAP_TS)
    write_file("web/src/api/aiHub.ts", WEB_API_AI_HUB_TS)
    write_file("web/src/pages/roadmap/index.tsx", WEB_ROADMAP_PAGE_TSX)
    write_file("web/src/pages/ai-hub/index.tsx", WEB_AI_HUB_PAGE_TSX)

    # 6. 注册前端路由到 web/src/App.tsx
    patch_file(
        "web/src/App.tsx",
        "AiHubPage",
        """import RequirementsPage from "./pages/requirements";""",
        """import AiHubPage from "./pages/ai-hub";
import RequirementsPage from "./pages/requirements";
import RoadmapEvalPage from "./pages/roadmap";""",
        "导入 AiHubPage 与 RoadmapEvalPage",
    )
    patch_file(
        "web/src/App.tsx",
        'path="ai-hub"',
        """                <Route path="blueprint" element={<BlueprintPage />} />""",
        """                <Route path="blueprint" element={<BlueprintPage />} />
                <Route path="roadmap" element={<RoadmapEvalPage />} />
                <Route path="ai-hub" element={<AiHubPage />} />""",
        "挂载 /roadmap 与 /ai-hub 路由",
    )

    # 7. 在门户入口菜单 (domain_overview) 增加两个直达菜单项（先补齐 Layers 图标导入）
    patch_file(
        "web/src/config/menuManifest.ts",
        "  Layers,",
        "  LayoutDashboard,",
        "  Layers,\n  LayoutDashboard,",
        "补充 Layers 图标导入",
    )
    patch_file(
        "web/src/config/menuManifest.ts",
        'id: "ai_hub"',
        """      {
        id: "role_home",
        title: "角色工作台首页",""",
        """      {
        id: "ai_hub",
        title: "铁人 AI 统一工作台 (知识库/查数/Codex)",
        simpleTitle: "问 AI（国标 / 查数据 / 写文案）",
        icon: Sparkles,
        route: "/ai-hub",
        status: "LIVE",
        erpTag: "AI",
        priority: "P0",
        roles: [
          "it_admin",
          "exec",
          "purchase",
          "sales",
          "project",
          "mfg_qa",
          "finance",
          "rd_eng",
        ],
        imVisible: true,
        desc: "全员免门槛统一 AI 入口：集成消防国标/WeKnora 知识库、各部门只读业务查数、Codex 数据分析沙盒与 Ollama/DeepSeek/千问密级路由。",
        steps: [
          "左侧选择问答场景（查消防国标 / 问平台数据 / Codex 分析）",
          "红区内部数据自动锁定本地 Ollama 不出内网",
          "管理员可在右上角一键切换 Mock / Live 直连并看审计日志",
        ],
      },
      {
        id: "roadmap_eval",
        title: "平台规划评估与演进控制台 (可编辑)",
        simpleTitle: "建设进展与规划评估",
        icon: Layers,
        route: "/roadmap",
        status: "LIVE",
        erpTag: "GOV",
        priority: "P0",
        roles: [
          "it_admin",
          "exec",
          "purchase",
          "sales",
          "project",
          "mfg_qa",
          "finance",
          "rd_eng",
        ],
        imVisible: false,
        desc: "落库可编辑的能力评估台账：清晰区分自研开发 / 外部基建 / 对接体现，动态评估成熟度、先后依赖、可并行项与领导资源拍板清单。",
        steps: [
          "按自研/外部/对接筛选并随时修改进度与成熟度",
          "切到「串行硬依赖 vs 可并行」看清哪些能立刻并行",
          "切到「领导资源拍板清单」直接打印汇报",
        ],
      },
      {
        id: "role_home",
        title: "角色工作台首页",""",
        "在门户入口挂载 AI 统一工作台与可编辑规划评估台",
    )

    print("\n✅ 双轨升级（规划评估台 + 铁人 AI 统一工作台）已全部落地！")
    print("请执行数据库迁移与前后端验证：")
    print("  cd api && uv run alembic upgrade head && uv run ruff check .")
    print("  cd ../web && pnpm build")


if __name__ == "__main__":
    main()