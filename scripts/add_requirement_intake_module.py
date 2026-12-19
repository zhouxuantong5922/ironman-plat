#!/usr/bin/env python3
"""Ironman-Platform「全员需求与痛点收集中心」全栈模块创建脚本。

面向消防成套工程类企业（研发/EPC/储能/营销/采购/仓储/质量/现场项目/财务/IT），
在 ironman-platform 仓库内一键创建：
  1. 数据库 Alembic 迁移：sys_requirement_intakes（含提交人、部门、需求类型、是否读过、
     加工方案、是否完成、在哪里能力提供及直达入口）
  2. 后端全套模块：
     - api/app/schemas/requirements.py
     - api/app/services/requirement_service.py
     - api/app/routers/requirements.py
     - api/app/main.py（注册路由，保持 ruff I001 排序）
     - api/tests/test_requirements.py（零污染自清理单测）
  3. 前端全套模块：
     - web/src/api/requirements.ts
     - web/src/pages/requirements/index.tsx（全员提报 + 管理员阅读/加工/闭环 + 能力归属直达）
     - web/src/config/menuManifest.ts（挂载至「门户入口」全员可见）
     - web/src/App.tsx（注册 /requirements 路由）

用法：
  python3 scripts/add_requirement_intake_module.py --repo-root .
"""

from __future__ import annotations

import argparse
import sys
from pathlib import Path


def write_file(path: Path, content: str) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(content, encoding="utf-8")
    print(f"  [OK] {path}")


def patch_file(path: Path, old: str, new: str, *, label: str) -> None:
    text = path.read_text(encoding="utf-8")
    if new in text:
        print(f"  [SKIP] {label}（已存在）")
        return
    if old not in text:
        raise RuntimeError(f"未在 {path} 找到锚点（{label}）")
    path.write_text(text.replace(old, new, 1), encoding="utf-8")
    print(f"  [OK] {label}")


def create_alembic_migration(repo: Path) -> None:
    p = repo / "api/alembic/versions/20261218_1600_a7b8c9d0e1f2_requirement_intake_table.py"
    # 动态检查当前是否存在 f6a7b8c9d0e1，若尚未运行部署脚本则挂接在 e5f6a7b8c9d0 之后
    v3_file = (
        repo
        / "api/alembic/versions/20261218_1400_f6a7b8c9d0e1_sync_control_plane_columns.py"
    )
    down_rev = "f6a7b8c9d0e1" if v3_file.exists() else "e5f6a7b8c9d0"
    content = f'''"""requirement_intake_table

Revision ID: a7b8c9d0e1f2
Revises: {down_rev}
Create Date: 2026-12-18 16:00:00
"""

from collections.abc import Sequence

from alembic import op

revision: str = "a7b8c9d0e1f2"
down_revision: str | Sequence[str] | None = "{down_rev}"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.execute(
        """
        CREATE TABLE IF NOT EXISTS sys_requirement_intakes (
            id VARCHAR(64) PRIMARY KEY,
            req_code VARCHAR(32) NOT NULL UNIQUE,
            title VARCHAR(160) NOT NULL,
            category VARCHAR(48) NOT NULL,
            business_scenario TEXT NOT NULL,
            expected_outcome TEXT,
            frequency VARCHAR(32) NOT NULL DEFAULT 'weekly',
            priority VARCHAR(8) NOT NULL DEFAULT 'P2',
            submitter_id VARCHAR(64) NOT NULL,
            submitter_name VARCHAR(80) NOT NULL,
            department_name VARCHAR(120) NOT NULL,
            is_read BOOLEAN NOT NULL DEFAULT FALSE,
            read_by VARCHAR(80),
            read_at TIMESTAMP,
            status VARCHAR(24) NOT NULL DEFAULT 'submitted',
            is_completed BOOLEAN NOT NULL DEFAULT FALSE,
            refined_title VARCHAR(160),
            refined_plan TEXT,
            owner_name VARCHAR(80),
            delivery_channel VARCHAR(64),
            delivery_route VARCHAR(200),
            target_release VARCHAR(64),
            completion_note TEXT,
            completed_at TIMESTAMP,
            created_at TIMESTAMP NOT NULL DEFAULT (clock_timestamp() AT TIME ZONE 'UTC'),
            updated_at TIMESTAMP NOT NULL DEFAULT (clock_timestamp() AT TIME ZONE 'UTC')
        )
        """
    )
    op.execute(
        "CREATE INDEX IF NOT EXISTS idx_req_intake_dept ON sys_requirement_intakes (department_name)"
    )
    op.execute(
        "CREATE INDEX IF NOT EXISTS idx_req_intake_cat ON sys_requirement_intakes (category)"
    )
    op.execute(
        "CREATE INDEX IF NOT EXISTS idx_req_intake_read_done "
        "ON sys_requirement_intakes (is_read, is_completed, status)"
    )


def downgrade() -> None:
    op.execute("DROP TABLE IF EXISTS sys_requirement_intakes")
'''
    write_file(p, content)


def create_backend_schemas(repo: Path) -> None:
    p = repo / "api/app/schemas/requirements.py"
    content = '''from typing import Literal

from pydantic import BaseModel, ConfigDict, Field

RequirementCategory = Literal[
    "bom_design",
    "mrp_supply",
    "sales_project",
    "field_service",
    "mfg_quality",
    "finance_cost",
    "erp_data_sync",
    "ai_efficiency",
]

RequirementPriority = Literal["P0", "P1", "P2", "P3"]
RequirementFrequency = Literal["daily", "weekly", "monthly", "project"]
RequirementStatus = Literal[
    "submitted",
    "triaged",
    "in_progress",
    "completed",
    "rejected",
]


class RequirementBaseModel(BaseModel):
    model_config = ConfigDict(from_attributes=True)


class OptionItem(RequirementBaseModel):
    value: str
    label: str
    hint: str | None = None
    default_route: str | None = None


class RequirementMetaResponse(RequirementBaseModel):
    categories: list[OptionItem]
    delivery_channels: list[OptionItem]
    departments: list[str]
    current_user_name: str
    current_user_department: str
    can_triage: bool


class RequirementItem(RequirementBaseModel):
    id: str
    req_code: str
    title: str
    category: str
    category_label: str
    business_scenario: str
    expected_outcome: str | None = None
    frequency: str
    priority: str
    submitter_id: str
    submitter_name: str
    department_name: str
    is_read: bool
    read_by: str | None = None
    read_at: str | None = None
    status: str
    is_completed: bool
    refined_title: str | None = None
    refined_plan: str | None = None
    owner_name: str | None = None
    delivery_channel: str | None = None
    delivery_channel_label: str | None = None
    delivery_route: str | None = None
    target_release: str | None = None
    completion_note: str | None = None
    completed_at: str | None = None
    created_at: str
    updated_at: str


class RequirementSummary(RequirementBaseModel):
    total: int
    unread_count: int
    read_count: int
    in_progress_count: int
    completed_count: int
    pending_count: int


class RequirementListResponse(RequirementBaseModel):
    data: list[RequirementItem]
    total: int
    page: int
    page_size: int
    summary: RequirementSummary


class RequirementCreateRequest(RequirementBaseModel):
    title: str = Field(..., min_length=2, max_length=160)
    category: RequirementCategory
    business_scenario: str = Field(..., min_length=4, max_length=4000)
    expected_outcome: str | None = Field(default=None, max_length=2000)
    frequency: RequirementFrequency = "weekly"
    priority: RequirementPriority = "P2"
    department_name: str | None = Field(default=None, max_length=120)


class RequirementReadToggleRequest(RequirementBaseModel):
    is_read: bool = True


class RequirementTriageRequest(RequirementBaseModel):
    is_read: bool | None = None
    status: RequirementStatus | None = None
    is_completed: bool | None = None
    refined_title: str | None = Field(default=None, max_length=160)
    refined_plan: str | None = Field(default=None, max_length=4000)
    owner_name: str | None = Field(default=None, max_length=80)
    delivery_channel: str | None = Field(default=None, max_length=64)
    delivery_route: str | None = Field(default=None, max_length=200)
    target_release: str | None = Field(default=None, max_length=64)
    completion_note: str | None = Field(default=None, max_length=2000)


class RequirementSingleResponse(RequirementBaseModel):
    data: RequirementItem
'''
    write_file(p, content)


def create_backend_service(repo: Path) -> None:
    p = repo / "api/app/services/requirement_service.py"
    content = '''import logging
import uuid
from datetime import UTC, datetime, timedelta
from typing import Any

from fastapi import HTTPException, status
from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncSession

from app.schemas.requirements import (
    OptionItem,
    RequirementCreateRequest,
    RequirementItem,
    RequirementMetaResponse,
    RequirementSummary,
    RequirementTriageRequest,
)

logger = logging.getLogger(__name__)
_TABLE_READY = False

REQUIREMENT_CATEGORIES: list[OptionItem] = [
    OptionItem(
        value="bom_design",
        label="工程设计 / 图纸 / BOM 规范",
        hint="非标消防成套选型、CAD/图纸版本追溯、ECN变更、BOM 门禁防呆",
    ),
    OptionItem(
        value="mrp_supply",
        label="MRP 算需 / 采购 / 仓储齐套",
        hint="长周期消防主材齐套预警、缺料追踪、供应商交期、库龄与呆滞料",
    ),
    OptionItem(
        value="sales_project",
        label="投标报价 / 销售订单 / 项目交付",
        hint="成套报价估算、合同里程碑、项目进度卡点、订单变更联动",
    ),
    OptionItem(
        value="field_service",
        label="现场施工 / 调试 / 售后维保",
        hint="现场安装调试 SOP、3D 装配指导、问题反馈闭环、维保巡检记录",
    ),
    OptionItem(
        value="mfg_quality",
        label="生产制造 / QA-QC / 3C 合规追溯",
        hint="来料/出厂检验、3C 消防认证资料归档、不合格品与客诉闭环",
    ),
    OptionItem(
        value="finance_cost",
        label="财务应收 / 项目毛利 / 成本核算",
        hint="项目级毛利穿透、应收账龄催收、开票/回款对账、成本异常预警",
    ),
    OptionItem(
        value="erp_data_sync",
        label="用友 YS / 钉钉数据打通与报表",
        hint="消除跨系统重复录单、自定义联表导出、跨部门经营看板",
    ),
    OptionItem(
        value="ai_efficiency",
        label="AI 知识库 / 智能工具 / 体验优化",
        hint="消防规范/历史方案问答、文档自动整理、平台界面与操作优化",
    ),
]

DELIVERY_CHANNELS: list[OptionItem] = [
    OptionItem(
        value="cockpit_sales",
        label="销售域（订单与应收驾驶舱）",
        default_route="/sales/orders",
    ),
    OptionItem(
        value="purchase_mrp",
        label="采购域（MRP 算需 / 采购毛利 / BOM 门禁）",
        default_route="/purchase/mrp",
    ),
    OptionItem(
        value="bom_gate",
        label="BOM 数据门禁巡检",
        default_route="/purchase/bom-gate",
    ),
    OptionItem(
        value="finance_analytics",
        label="财务域（综合经营分析）",
        default_route="/finance/analytics",
    ),
    OptionItem(
        value="platform_sync",
        label="应用平台（用友同步 / 数据治理 / 导出）",
        default_route="/platform/ys-sync",
    ),
    OptionItem(
        value="project_delivery",
        label="项目云（工程交付 / 现场进度 / 调试 SOP）",
        default_route="/blueprint",
    ),
    OptionItem(
        value="mfg_quality",
        label="制造云（生产 / QA-QC / 质量防呆）",
        default_route="/blueprint",
    ),
    OptionItem(
        value="dingtalk_oa",
        label="钉钉工作台 / 审批 / 自动消息推送",
        default_route=None,
    ),
    OptionItem(
        value="ai_kb_agent",
        label="内网 AI 知识库 / 智能体工具",
        default_route="/lab/fde-tasks",
    ),
    OptionItem(
        value="lab_sandbox",
        label="FDE 孵化沙盒画廊（新原型试用）",
        default_route="/lab/sandbox",
    ),
    OptionItem(
        value="process_non_it",
        label="线下制度与流程优化（无需开发）",
        default_route=None,
    ),
]

DEFAULT_DEPARTMENTS: list[str] = [
    "工程技术中心",
    "营销中心",
    "采购部",
    "质量管理部",
    "现场项目部",
    "生产制造部",
    "财务部",
    "行政人事部",
    "数字化部",
    "摩世勒",
]

CATEGORY_LABEL_MAP = {it.value: it.label for it in REQUIREMENT_CATEGORIES}
DELIVERY_LABEL_MAP = {it.value: it.label for it in DELIVERY_CHANNELS}
DELIVERY_ROUTE_MAP = {it.value: it.default_route for it in DELIVERY_CHANNELS}


def _utc_now_naive() -> datetime:
    return datetime.now(UTC).replace(tzinfo=None)


def _iso(val: Any) -> str | None:
    if val is None:
        return None
    if isinstance(val, datetime):
        return val.isoformat() + "Z"
    return str(val)


def can_user_triage(user: dict[str, Any]) -> bool:
    if bool(user.get("is_admin")):
        return True
    roles = {str(r).lower() for r in (user.get("roles") or [])}
    return bool(roles & {"admin", "it_admin"})


async def ensure_requirement_table(db: AsyncSession) -> None:
    global _TABLE_READY
    if _TABLE_READY:
        return
    await db.execute(
        text(
            """
            CREATE TABLE IF NOT EXISTS sys_requirement_intakes (
                id VARCHAR(64) PRIMARY KEY,
                req_code VARCHAR(32) NOT NULL UNIQUE,
                title VARCHAR(160) NOT NULL,
                category VARCHAR(48) NOT NULL,
                business_scenario TEXT NOT NULL,
                expected_outcome TEXT,
                frequency VARCHAR(32) NOT NULL DEFAULT 'weekly',
                priority VARCHAR(8) NOT NULL DEFAULT 'P2',
                submitter_id VARCHAR(64) NOT NULL,
                submitter_name VARCHAR(80) NOT NULL,
                department_name VARCHAR(120) NOT NULL,
                is_read BOOLEAN NOT NULL DEFAULT FALSE,
                read_by VARCHAR(80),
                read_at TIMESTAMP,
                status VARCHAR(24) NOT NULL DEFAULT 'submitted',
                is_completed BOOLEAN NOT NULL DEFAULT FALSE,
                refined_title VARCHAR(160),
                refined_plan TEXT,
                owner_name VARCHAR(80),
                delivery_channel VARCHAR(64),
                delivery_route VARCHAR(200),
                target_release VARCHAR(64),
                completion_note TEXT,
                completed_at TIMESTAMP,
                created_at TIMESTAMP NOT NULL DEFAULT (clock_timestamp() AT TIME ZONE 'UTC'),
                updated_at TIMESTAMP NOT NULL DEFAULT (clock_timestamp() AT TIME ZONE 'UTC')
            )
            """
        )
    )
    await db.commit()
    _TABLE_READY = True


def _map_row(r: Any) -> RequirementItem:
    cat = str(r["category"])
    ch = r["delivery_channel"]
    return RequirementItem(
        id=str(r["id"]),
        req_code=str(r["req_code"]),
        title=str(r["title"]),
        category=cat,
        category_label=CATEGORY_LABEL_MAP.get(cat, cat),
        business_scenario=str(r["business_scenario"]),
        expected_outcome=r["expected_outcome"],
        frequency=str(r["frequency"] or "weekly"),
        priority=str(r["priority"] or "P2"),
        submitter_id=str(r["submitter_id"]),
        submitter_name=str(r["submitter_name"]),
        department_name=str(r["department_name"]),
        is_read=bool(r["is_read"]),
        read_by=r["read_by"],
        read_at=_iso(r["read_at"]),
        status=str(r["status"] or "submitted"),
        is_completed=bool(r["is_completed"]),
        refined_title=r["refined_title"],
        refined_plan=r["refined_plan"],
        owner_name=r["owner_name"],
        delivery_channel=ch,
        delivery_channel_label=DELIVERY_LABEL_MAP.get(str(ch), str(ch)) if ch else None,
        delivery_route=r["delivery_route"],
        target_release=r["target_release"],
        completion_note=r["completion_note"],
        completed_at=_iso(r["completed_at"]),
        created_at=_iso(r["created_at"]) or "",
        updated_at=_iso(r["updated_at"]) or "",
    )


async def get_requirement_meta(
    db: AsyncSession,
    user: dict[str, Any],
) -> RequirementMetaResponse:
    await ensure_requirement_table(db)
    depts: list[str] = []
    try:
        rows = (
            await db.execute(
                text(
                    """
                    SELECT DISTINCT name
                    FROM sys_departments
                    WHERE name IS NOT NULL AND TRIM(name) <> ''
                    ORDER BY name ASC
                    """
                )
            )
        ).scalars().all()
        depts = [str(x).strip() for x in rows if str(x).strip()]
    except Exception:  # noqa: BLE001
        logger.debug("sys_departments 暂不可用，使用默认部门清单")

    for d in DEFAULT_DEPARTMENTS:
        if d not in depts:
            depts.append(d)

    cur_dept = str(user.get("dept_name") or "").strip() or (
        "数字化部" if can_user_triage(user) else depts[0]
    )
    if cur_dept not in depts:
        depts.insert(0, cur_dept)

    return RequirementMetaResponse(
        categories=REQUIREMENT_CATEGORIES,
        delivery_channels=DELIVERY_CHANNELS,
        departments=depts,
        current_user_name=str(user.get("name") or user.get("username") or "员工"),
        current_user_department=cur_dept,
        can_triage=can_user_triage(user),
    )


async def _generate_req_code(db: AsyncSession) -> str:
    today_cst = (_utc_now_naive() + timedelta(hours=8)).strftime("%Y%m%d")
    prefix = f"REQ-{today_cst}-"
    cnt = int(
        (
            await db.execute(
                text("SELECT COUNT(*) FROM sys_requirement_intakes WHERE req_code LIKE :pfx"),
                {"pfx": f"{prefix}%"},
            )
        ).scalar()
        or 0
    )
    return f"{prefix}{cnt + 1:03d}-{uuid.uuid4().hex[:3].upper()}"


async def create_requirement(
    db: AsyncSession,
    payload: RequirementCreateRequest,
    user: dict[str, Any],
) -> RequirementItem:
    await ensure_requirement_table(db)
    now = _utc_now_naive()
    req_id = uuid.uuid4().hex
    req_code = await _generate_req_code(db)
    submitter_id = str(user.get("id") or user.get("sub") or "unknown")
    submitter_name = str(user.get("name") or user.get("username") or submitter_id)
    dept = (payload.department_name or "").strip() or str(user.get("dept_name") or "").strip() or "未分配部门"

    await db.execute(
        text(
            """
            INSERT INTO sys_requirement_intakes (
                id, req_code, title, category, business_scenario, expected_outcome,
                frequency, priority, submitter_id, submitter_name, department_name,
                is_read, status, is_completed, created_at, updated_at
            ) VALUES (
                :id, :req_code, :title, :category, :business_scenario, :expected_outcome,
                :frequency, :priority, :submitter_id, :submitter_name, :department_name,
                FALSE, 'submitted', FALSE, :now, :now
            )
            """
        ),
        {
            "id": req_id,
            "req_code": req_code,
            "title": payload.title.strip(),
            "category": payload.category,
            "business_scenario": payload.business_scenario.strip(),
            "expected_outcome": (payload.expected_outcome or "").strip() or None,
            "frequency": payload.frequency,
            "priority": payload.priority,
            "submitter_id": submitter_id,
            "submitter_name": submitter_name,
            "department_name": dept,
            "now": now,
        },
    )
    await db.commit()
    row = (
        await db.execute(
            text("SELECT * FROM sys_requirement_intakes WHERE id = :id"),
            {"id": req_id},
        )
    ).mappings().first()
    return _map_row(row)


async def list_requirements(
    db: AsyncSession,
    *,
    page: int = 1,
    page_size: int = 20,
    department_name: str | None = None,
    category: str | None = None,
    submitter: str | None = None,
    is_read: bool | None = None,
    is_completed: bool | None = None,
    status_filter: str | None = None,
    delivery_channel: str | None = None,
    search: str | None = None,
) -> tuple[list[RequirementItem], int, RequirementSummary]:
    await ensure_requirement_table(db)
    clauses = ["1=1"]
    params: dict[str, Any] = {}

    if department_name and department_name != "all":
        clauses.append("department_name = :department_name")
        params["department_name"] = department_name
    if category and category != "all":
        clauses.append("category = :category")
        params["category"] = category
    if submitter and submitter.strip():
        clauses.append("submitter_name ILIKE :submitter")
        params["submitter"] = f"%{submitter.strip()}%"
    if is_read is not None:
        clauses.append("is_read = :is_read")
        params["is_read"] = is_read
    if is_completed is not None:
        clauses.append("is_completed = :is_completed")
        params["is_completed"] = is_completed
    if status_filter and status_filter != "all":
        clauses.append("status = :status_filter")
        params["status_filter"] = status_filter
    if delivery_channel and delivery_channel != "all":
        clauses.append("delivery_channel = :delivery_channel")
        params["delivery_channel"] = delivery_channel
    if search and search.strip():
        clauses.append(
            "(title ILIKE :q OR req_code ILIKE :q OR business_scenario ILIKE :q "
            "OR COALESCE(refined_title, '') ILIKE :q OR COALESCE(refined_plan, '') ILIKE :q "
            "OR submitter_name ILIKE :q)"
        )
        params["q"] = f"%{search.strip()}%"

    where_sql = " AND ".join(clauses)
    total = int(
        (
            await db.execute(
                text(f"SELECT COUNT(*) FROM sys_requirement_intakes WHERE {where_sql}"),
                params,
            )
        ).scalar()
        or 0
    )

    summary_row = (
        await db.execute(
            text(
                """
                SELECT
                    COUNT(*) AS total,
                    COUNT(*) FILTER (WHERE is_read = FALSE) AS unread_count,
                    COUNT(*) FILTER (WHERE is_read = TRUE) AS read_count,
                    COUNT(*) FILTER (WHERE status IN ('triaged', 'in_progress')) AS in_progress_count,
                    COUNT(*) FILTER (WHERE is_completed = TRUE) AS completed_count,
                    COUNT(*) FILTER (WHERE status = 'submitted') AS pending_count
                FROM sys_requirement_intakes
                """
            )
        )
    ).mappings().first()

    offset = (max(1, page) - 1) * page_size
    rows = (
        await db.execute(
            text(
                f"""
                SELECT *
                FROM sys_requirement_intakes
                WHERE {where_sql}
                ORDER BY is_read ASC, is_completed ASC, created_at DESC
                LIMIT :limit OFFSET :offset
                """
            ),
            {**params, "limit": page_size, "offset": offset},
        )
    ).mappings().all()

    summary = RequirementSummary(
        total=int(summary_row["total"] or 0) if summary_row else 0,
        unread_count=int(summary_row["unread_count"] or 0) if summary_row else 0,
        read_count=int(summary_row["read_count"] or 0) if summary_row else 0,
        in_progress_count=int(summary_row["in_progress_count"] or 0) if summary_row else 0,
        completed_count=int(summary_row["completed_count"] or 0) if summary_row else 0,
        pending_count=int(summary_row["pending_count"] or 0) if summary_row else 0,
    )
    return [_map_row(r) for r in rows], total, summary


async def mark_requirement_read(
    db: AsyncSession,
    req_id: str,
    *,
    is_read: bool,
    operator_name: str,
) -> RequirementItem:
    await ensure_requirement_table(db)
    now = _utc_now_naive()
    res = await db.execute(
        text(
            """
            UPDATE sys_requirement_intakes
            SET is_read = :is_read,
                read_by = CASE WHEN :is_read THEN :op ELSE NULL END,
                read_at = CASE WHEN :is_read THEN :now ELSE NULL END,
                updated_at = :now
            WHERE id = :id
            """
        ),
        {"id": req_id, "is_read": is_read, "op": operator_name, "now": now},
    )
    if (res.rowcount or 0) == 0:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="需求记录不存在")
    await db.commit()
    row = (
        await db.execute(
            text("SELECT * FROM sys_requirement_intakes WHERE id = :id"),
            {"id": req_id},
        )
    ).mappings().first()
    return _map_row(row)


async def triage_requirement(
    db: AsyncSession,
    req_id: str,
    payload: RequirementTriageRequest,
    operator_name: str,
) -> RequirementItem:
    await ensure_requirement_table(db)
    existing = (
        await db.execute(
            text("SELECT * FROM sys_requirement_intakes WHERE id = :id"),
            {"id": req_id},
        )
    ).mappings().first()
    if existing is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="需求记录不存在")

    now = _utc_now_naive()
    next_status = payload.status or str(existing["status"])
    next_completed = (
        payload.is_completed
        if payload.is_completed is not None
        else (next_status == "completed")
    )
    if next_completed and next_status != "completed":
        next_status = "completed"
    elif payload.is_completed is False and next_status == "completed":
        next_status = "in_progress"
    elif next_status == "submitted" and (payload.refined_plan or payload.delivery_channel):
        next_status = "triaged"

    next_channel = (
        payload.delivery_channel
        if payload.delivery_channel is not None
        else existing["delivery_channel"]
    )
    next_route = (
        payload.delivery_route
        if payload.delivery_route is not None
        else (
            existing["delivery_route"]
            or (DELIVERY_ROUTE_MAP.get(str(next_channel)) if next_channel else None)
        )
    )
    next_is_read = True if payload.is_read is None else payload.is_read

    await db.execute(
        text(
            """
            UPDATE sys_requirement_intakes
            SET is_read = :is_read,
                read_by = COALESCE(read_by, :op),
                read_at = COALESCE(read_at, :now),
                status = :status,
                is_completed = :is_completed,
                refined_title = :refined_title,
                refined_plan = :refined_plan,
                owner_name = :owner_name,
                delivery_channel = :delivery_channel,
                delivery_route = :delivery_route,
                target_release = :target_release,
                completion_note = :completion_note,
                completed_at = CASE
                    WHEN :is_completed THEN COALESCE(completed_at, :now)
                    ELSE NULL
                END,
                updated_at = :now
            WHERE id = :id
            """
        ),
        {
            "id": req_id,
            "is_read": next_is_read,
            "op": operator_name,
            "now": now,
            "status": next_status,
            "is_completed": next_completed,
            "refined_title": (
                payload.refined_title.strip()
                if payload.refined_title is not None
                else existing["refined_title"]
            ),
            "refined_plan": (
                payload.refined_plan.strip()
                if payload.refined_plan is not None
                else existing["refined_plan"]
            ),
            "owner_name": (
                payload.owner_name.strip()
                if payload.owner_name is not None
                else (existing["owner_name"] or operator_name)
            ),
            "delivery_channel": next_channel or None,
            "delivery_route": (next_route or "").strip() or None,
            "target_release": (
                payload.target_release.strip()
                if payload.target_release is not None
                else existing["target_release"]
            ),
            "completion_note": (
                payload.completion_note.strip()
                if payload.completion_note is not None
                else existing["completion_note"]
            ),
        },
    )
    await db.commit()
    row = (
        await db.execute(
            text("SELECT * FROM sys_requirement_intakes WHERE id = :id"),
            {"id": req_id},
        )
    ).mappings().first()
    return _map_row(row)


async def delete_requirement(
    db: AsyncSession,
    req_id: str,
    user: dict[str, Any],
) -> None:
    await ensure_requirement_table(db)
    existing = (
        await db.execute(
            text("SELECT submitter_id, status FROM sys_requirement_intakes WHERE id = :id"),
            {"id": req_id},
        )
    ).mappings().first()
    if existing is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="需求记录不存在")
    uid = str(user.get("id") or user.get("sub") or "")
    if not can_user_triage(user) and (
        str(existing["submitter_id"]) != uid or str(existing["status"]) != "submitted"
    ):
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="仅管理员或待受理状态的原提交人可删除该需求",
        )
    await db.execute(
        text("DELETE FROM sys_requirement_intakes WHERE id = :id"),
        {"id": req_id},
    )
    await db.commit()
'''
    write_file(p, content)


def create_backend_router(repo: Path) -> None:
    p = repo / "api/app/routers/requirements.py"
    content = '''from fastapi import APIRouter, Depends, HTTPException, Query, status
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.auth import get_current_user
from app.db.database import get_main_db
from app.schemas.requirements import (
    RequirementCreateRequest,
    RequirementListResponse,
    RequirementMetaResponse,
    RequirementReadToggleRequest,
    RequirementSingleResponse,
    RequirementTriageRequest,
)
from app.services import requirement_service

router = APIRouter(prefix="/api/requirements", tags=["requirements"])


@router.get("/meta", response_model=RequirementMetaResponse, summary="获取需求收集枚举、部门与当前用户权限")
async def get_requirements_meta(
    db: AsyncSession = Depends(get_main_db),
    user: dict = Depends(get_current_user),
) -> RequirementMetaResponse:
    return await requirement_service.get_requirement_meta(db, user)


@router.get("", response_model=RequirementListResponse, summary="分页查询全员需求（支持按人/部门/类型/已读/完成/能力归属筛选）")
async def list_requirements_endpoint(
    page: int = Query(default=1, ge=1),
    page_size: int = Query(default=20, ge=5, le=100),
    department_name: str | None = Query(default=None),
    category: str | None = Query(default=None),
    submitter: str | None = Query(default=None),
    is_read: bool | None = Query(default=None),
    is_completed: bool | None = Query(default=None),
    status_filter: str | None = Query(default=None, alias="status"),
    delivery_channel: str | None = Query(default=None),
    search: str | None = Query(default=None),
    db: AsyncSession = Depends(get_main_db),
    _user: dict = Depends(get_current_user),
) -> RequirementListResponse:
    items, total, summary = await requirement_service.list_requirements(
        db,
        page=page,
        page_size=page_size,
        department_name=department_name,
        category=category,
        submitter=submitter,
        is_read=is_read,
        is_completed=is_completed,
        status_filter=status_filter,
        delivery_channel=delivery_channel,
        search=search,
    )
    return RequirementListResponse(
        data=items,
        total=total,
        page=page,
        page_size=page_size,
        summary=summary,
    )


@router.post("", response_model=RequirementSingleResponse, summary="全员提交新需求/业务痛点")
async def create_requirement_endpoint(
    payload: RequirementCreateRequest,
    db: AsyncSession = Depends(get_main_db),
    user: dict = Depends(get_current_user),
) -> RequirementSingleResponse:
    item = await requirement_service.create_requirement(db, payload, user)
    return RequirementSingleResponse(data=item)


@router.post("/{req_id}/read", response_model=RequirementSingleResponse, summary="标记需求已读/未读")
async def mark_requirement_read_endpoint(
    req_id: str,
    payload: RequirementReadToggleRequest,
    db: AsyncSession = Depends(get_main_db),
    user: dict = Depends(get_current_user),
) -> RequirementSingleResponse:
    if not requirement_service.can_user_triage(user):
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="仅管理员或数字化部可标记阅办状态")
    op = str(user.get("name") or user.get("username") or "admin")
    item = await requirement_service.mark_requirement_read(
        db,
        req_id,
        is_read=payload.is_read,
        operator_name=op,
    )
    return RequirementSingleResponse(data=item)


@router.patch("/{req_id}/triage", response_model=RequirementSingleResponse, summary="加工需求、指定落地能力位置与完成闭环")
async def triage_requirement_endpoint(
    req_id: str,
    payload: RequirementTriageRequest,
    db: AsyncSession = Depends(get_main_db),
    user: dict = Depends(get_current_user),
) -> RequirementSingleResponse:
    if not requirement_service.can_user_triage(user):
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="仅管理员或数字化部可加工与维护需求状态")
    op = str(user.get("name") or user.get("username") or "admin")
    item = await requirement_service.triage_requirement(db, req_id, payload, op)
    return RequirementSingleResponse(data=item)


@router.delete("/{req_id}", summary="删除需求（管理员或待受理原提交人）")
async def delete_requirement_endpoint(
    req_id: str,
    db: AsyncSession = Depends(get_main_db),
    user: dict = Depends(get_current_user),
) -> dict[str, bool]:
    await requirement_service.delete_requirement(db, req_id, user)
    return {"deleted": True}
'''
    write_file(p, content)


def patch_main_py(repo: Path) -> None:
    p = repo / "api/app/main.py"
    patch_file(
        p,
        """    rbac,
    receivables,
    sync,""",
        """    rbac,
    receivables,
    requirements,
    sync,""",
        label="main.py 导入 requirements 路由",
    )
    patch_file(
        p,
        """app.include_router(fde.router)
app.include_router(mrp_audit_router)""",
        """app.include_router(fde.router)
app.include_router(requirements.router)
app.include_router(mrp_audit_router)""",
        label="main.py 注册 requirements.router",
    )


def create_backend_test(repo: Path) -> None:
    p = repo / "api/tests/test_requirements.py"
    content = '''import httpx
import pytest
from sqlalchemy import text

from app.db.database import MainSessionLocal, main_engine, ys_mirror_engine
from app.main import app


@pytest.mark.asyncio
async def test_requirement_intake_full_lifecycle() -> None:
    created_id: str | None = None
    transport = httpx.ASGITransport(app=app)
    try:
        async with httpx.AsyncClient(transport=transport, base_url="http://test") as client:
            meta_resp = await client.get("/api/requirements/meta")
            assert meta_resp.status_code == 200
            meta_body = meta_resp.json()
            assert len(meta_body["categories"]) == 8
            assert len(meta_body["delivery_channels"]) >= 8

            create_resp = await client.post(
                "/api/requirements",
                json={
                    "title": "[自测] 储能消防 BOM 物料变更自动提醒采购",
                    "category": "bom_design",
                    "business_scenario": "工程变更后采购仍按旧 BOM 下单导致呆滞料",
                    "expected_outcome": "BOM 变更后 5 分钟内推送钉钉预警并在门禁看板标红",
                    "frequency": "weekly",
                    "priority": "P1",
                    "department_name": "工程技术中心",
                },
            )
            assert create_resp.status_code == 200
            item = create_resp.json()["data"]
            created_id = item["id"]
            assert item["is_read"] is False
            assert item["is_completed"] is False
            assert item["department_name"] == "工程技术中心"

            read_resp = await client.post(
                f"/api/requirements/{created_id}/read",
                json={"is_read": True},
            )
            assert read_resp.status_code == 200
            assert read_resp.json()["data"]["is_read"] is True

            triage_resp = await client.patch(
                f"/api/requirements/{created_id}/triage",
                json={
                    "status": "completed",
                    "is_completed": True,
                    "refined_title": "BOM 门禁增量变更预警",
                    "refined_plan": "接入 BOM 门禁巡检规则并关联采购责任人",
                    "delivery_channel": "bom_gate",
                    "delivery_route": "/purchase/bom-gate",
                    "target_release": "v1.1",
                    "completion_note": "已在采购域-BOM 数据门禁巡检上线",
                },
            )
            assert triage_resp.status_code == 200
            triaged = triage_resp.json()["data"]
            assert triaged["is_completed"] is True
            assert triaged["delivery_channel"] == "bom_gate"
            assert triaged["delivery_route"] == "/purchase/bom-gate"

            list_resp = await client.get(
                "/api/requirements",
                params={"department_name": "工程技术中心", "is_completed": "true"},
            )
            assert list_resp.status_code == 200
            ids = [x["id"] for x in list_resp.json()["data"]]
            assert created_id in ids
    finally:
        if created_id:
            async with MainSessionLocal() as db:
                await db.execute(
                    text("DELETE FROM sys_requirement_intakes WHERE id = :id"),
                    {"id": created_id},
                )
                await db.commit()
        await main_engine.dispose()
        await ys_mirror_engine.dispose()
'''
    write_file(p, content)


def create_frontend_api(repo: Path) -> None:
    p = repo / "web/src/api/requirements.ts"
    content = '''import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { authFetch } from "../lib/auth-http";

export interface RequirementOption {
  readonly value: string;
  readonly label: string;
  readonly hint?: string | null;
  readonly default_route?: string | null;
}

export interface RequirementMetaResponse {
  readonly categories: readonly RequirementOption[];
  readonly delivery_channels: readonly RequirementOption[];
  readonly departments: readonly string[];
  readonly current_user_name: string;
  readonly current_user_department: string;
  readonly can_triage: boolean;
}

export interface RequirementItem {
  readonly id: string;
  readonly req_code: string;
  readonly title: string;
  readonly category: string;
  readonly category_label: string;
  readonly business_scenario: string;
  readonly expected_outcome: string | null;
  readonly frequency: string;
  readonly priority: string;
  readonly submitter_id: string;
  readonly submitter_name: string;
  readonly department_name: string;
  readonly is_read: boolean;
  readonly read_by: string | null;
  readonly read_at: string | null;
  readonly status: string;
  readonly is_completed: boolean;
  readonly refined_title: string | null;
  readonly refined_plan: string | null;
  readonly owner_name: string | null;
  readonly delivery_channel: string | null;
  readonly delivery_channel_label: string | null;
  readonly delivery_route: string | null;
  readonly target_release: string | null;
  readonly completion_note: string | null;
  readonly completed_at: string | null;
  readonly created_at: string;
  readonly updated_at: string;
}

export interface RequirementSummary {
  readonly total: number;
  readonly unread_count: number;
  readonly read_count: number;
  readonly in_progress_count: number;
  readonly completed_count: number;
  readonly pending_count: number;
}

export interface RequirementListResponse {
  readonly data: readonly RequirementItem[];
  readonly total: number;
  readonly page: number;
  readonly page_size: number;
  readonly summary: RequirementSummary;
}

export interface RequirementListParams {
  readonly page?: number;
  readonly page_size?: number;
  readonly department_name?: string;
  readonly category?: string;
  readonly submitter?: string;
  readonly is_read?: "all" | "true" | "false";
  readonly is_completed?: "all" | "true" | "false";
  readonly status?: string;
  readonly delivery_channel?: string;
  readonly search?: string;
}

export interface RequirementCreatePayload {
  readonly title: string;
  readonly category: string;
  readonly business_scenario: string;
  readonly expected_outcome?: string;
  readonly frequency: string;
  readonly priority: string;
  readonly department_name?: string;
}

export interface RequirementTriagePayload {
  readonly is_read?: boolean;
  readonly status?: string;
  readonly is_completed?: boolean;
  readonly refined_title?: string;
  readonly refined_plan?: string;
  readonly owner_name?: string;
  readonly delivery_channel?: string;
  readonly delivery_route?: string;
  readonly target_release?: string;
  readonly completion_note?: string;
}

async function parseJson<T>(res: Response): Promise<T> {
  if (!res.ok) {
    let msg = `请求失败 (HTTP ${res.status})`;
    try {
      const err = (await res.json()) as { detail?: string };
      if (err.detail) msg = err.detail;
    } catch {
      // ignore
    }
    throw new Error(msg);
  }
  return (await res.json()) as T;
}

export function useRequirementMetaQuery() {
  return useQuery({
    queryKey: ["requirements", "meta"],
    queryFn: async () => {
      const res = await authFetch("/api/requirements/meta");
      return parseJson<RequirementMetaResponse>(res);
    },
  });
}

export function useRequirementsQuery(params: RequirementListParams) {
  return useQuery({
    queryKey: ["requirements", "list", params],
    queryFn: async () => {
      const sp = new URLSearchParams();
      if (params.page) sp.set("page", String(params.page));
      if (params.page_size) sp.set("page_size", String(params.page_size));
      if (params.department_name && params.department_name !== "all") {
        sp.set("department_name", params.department_name);
      }
      if (params.category && params.category !== "all") {
        sp.set("category", params.category);
      }
      if (params.submitter) sp.set("submitter", params.submitter);
      if (params.is_read && params.is_read !== "all") {
        sp.set("is_read", params.is_read);
      }
      if (params.is_completed && params.is_completed !== "all") {
        sp.set("is_completed", params.is_completed);
      }
      if (params.status && params.status !== "all") {
        sp.set("status", params.status);
      }
      if (params.delivery_channel && params.delivery_channel !== "all") {
        sp.set("delivery_channel", params.delivery_channel);
      }
      if (params.search) sp.set("search", params.search);
      const res = await authFetch(`/api/requirements?${sp.toString()}`);
      return parseJson<RequirementListResponse>(res);
    },
  });
}

export function useCreateRequirementMutation() {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: async (payload: RequirementCreatePayload) => {
      const res = await authFetch("/api/requirements", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify(payload),
      });
      return parseJson<{ data: RequirementItem }>(res);
    },
    onSuccess: () => {
      void qc.invalidateQueries({ queryKey: ["requirements"] });
    },
  });
}

export function useMarkRequirementReadMutation() {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: async ({ id, isRead }: { id: string; isRead: boolean }) => {
      const res = await authFetch(`/api/requirements/${id}/read`, {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ is_read: isRead }),
      });
      return parseJson<{ data: RequirementItem }>(res);
    },
    onSuccess: () => {
      void qc.invalidateQueries({ queryKey: ["requirements"] });
    },
  });
}

export function useTriageRequirementMutation() {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: async ({
      id,
      payload,
    }: {
      id: string;
      payload: RequirementTriagePayload;
    }) => {
      const res = await authFetch(`/api/requirements/${id}/triage`, {
        method: "PATCH",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify(payload),
      });
      return parseJson<{ data: RequirementItem }>(res);
    },
    onSuccess: () => {
      void qc.invalidateQueries({ queryKey: ["requirements"] });
    },
  });
}
'''
    write_file(p, content)


def create_frontend_page(repo: Path) -> None:
    p = repo / "web/src/pages/requirements/index.tsx"
    content = '''import {
  CheckCircle2,
  ClipboardCheck,
  ExternalLink,
  Eye,
  EyeOff,
  MessageSquarePlus,
  RefreshCw,
  Search,
  Sparkles,
} from "lucide-react";
import { useEffect, useState } from "react";
import { Link } from "react-router";
import {
  type RequirementItem,
  useCreateRequirementMutation,
  useMarkRequirementReadMutation,
  useRequirementMetaQuery,
  useRequirementsQuery,
  useTriageRequirementMutation,
} from "../../api/requirements";
import { Alert, AlertDescription, AlertTitle } from "#components/ui/alert";
import { Badge } from "#components/ui/badge";
import { Button } from "#components/ui/button";
import { Card, CardContent, CardHeader, CardTitle } from "#components/ui/card";
import { Input } from "#components/ui/input";
import { Skeleton } from "#components/ui/skeleton";
import { Textarea } from "#components/ui/textarea";

const STATUS_LABELS: Record<string, { label: string; cls: string }> = {
  submitted: { label: "待受理", cls: "border-slate-400 text-slate-600" },
  triaged: { label: "已加工评估", cls: "border-sky-400 text-sky-700" },
  in_progress: { label: "建设中", cls: "border-amber-400 text-amber-700" },
  completed: { label: "已完成", cls: "border-emerald-500 text-emerald-700" },
  rejected: { label: "暂不纳入", cls: "border-rose-400 text-rose-700" },
};

const FREQ_LABELS: Record<string, string> = {
  daily: "每天发生",
  weekly: "每周发生",
  monthly: "每月发生",
  project: "按项目发生",
};

export default function RequirementsPage() {
  const metaQuery = useRequirementMetaQuery();
  const meta = metaQuery.data;

  // 筛选条件（按人员、部门、需求类型、是否读过、是否完成、能力提供位置）
  const [search, setSearch] = useState("");
  const [submitter, setSubmitter] = useState("");
  const [department, setDepartment] = useState("all");
  const [category, setCategory] = useState("all");
  const [isReadFilter, setIsReadFilter] = useState<"all" | "true" | "false">("all");
  const [isCompletedFilter, setIsCompletedFilter] = useState<"all" | "true" | "false">("all");
  const [deliveryFilter, setDeliveryFilter] = useState("all");
  const [page, setPage] = useState(1);

  const listQuery = useRequirementsQuery({
    page,
    page_size: 20,
    department_name: department,
    category,
    submitter: submitter.trim() || undefined,
    is_read: isReadFilter,
    is_completed: isCompletedFilter,
    delivery_channel: deliveryFilter,
    search: search.trim() || undefined,
  });

  const createMut = useCreateRequirementMutation();
  const readMut = useMarkRequirementReadMutation();
  const triageMut = useTriageRequirementMutation();

  const [banner, setBanner] = useState<string | null>(null);

  // 新建需求弹窗状态
  const [createOpen, setCreateOpen] = useState(false);
  const [newTitle, setNewTitle] = useState("");
  const [newCategory, setNewCategory] = useState("bom_design");
  const [newDept, setNewDept] = useState("");
  const [newFreq, setNewFreq] = useState("weekly");
  const [newPriority, setNewPriority] = useState("P2");
  const [newScenario, setNewScenario] = useState("");
  const [newExpected, setNewExpected] = useState("");

  useEffect(() => {
    if (meta && !newDept) {
      setNewDept(meta.current_user_department);
    }
  }, [meta, newDept]);

  // 详情 / 加工弹窗状态
  const [activeItem, setActiveItem] = useState<RequirementItem | null>(null);
  const [tStatus, setTStatus] = useState("triaged");
  const [tRefinedTitle, setTRefinedTitle] = useState("");
  const [tRefinedPlan, setTRefinedPlan] = useState("");
  const [tOwner, setTOwner] = useState("");
  const [tChannel, setTChannel] = useState("");
  const [tRoute, setTRoute] = useState("");
  const [tRelease, setTRelease] = useState("");
  const [tCompletionNote, setTCompletionNote] = useState("");

  const openDetail = (item: RequirementItem) => {
    setActiveItem(item);
    setTStatus(item.status === "submitted" ? "triaged" : item.status);
    setTRefinedTitle(item.refined_title ?? item.title);
    setTRefinedPlan(item.refined_plan ?? "");
    setTOwner(item.owner_name ?? meta?.current_user_name ?? "");
    setTChannel(item.delivery_channel ?? "");
    setTRoute(item.delivery_route ?? "");
    setTRelease(item.target_release ?? "");
    setTCompletionNote(item.completion_note ?? "");

    if (meta?.can_triage && !item.is_read) {
      void readMut.mutateAsync({ id: item.id, isRead: true });
    }
  };

  const handleCreate = async () => {
    if (!newTitle.trim() || !newScenario.trim()) {
      setBanner("请填写需求标题和当前业务痛点/场景。");
      return;
    }
    try {
      const res = await createMut.mutateAsync({
        title: newTitle.trim(),
        category: newCategory,
        department_name: newDept || undefined,
        frequency: newFreq,
        priority: newPriority,
        business_scenario: newScenario.trim(),
        expected_outcome: newExpected.trim() || undefined,
      });
      setCreateOpen(false);
      setNewTitle("");
      setNewScenario("");
      setNewExpected("");
      setBanner(`已提交需求 ${res.data.req_code}，数字化部将尽快阅办与反馈。`);
    } catch (err) {
      setBanner(err instanceof Error ? err.message : "提交失败");
    }
  };

  const handleSaveTriage = async () => {
    if (!activeItem) return;
    try {
      await triageMut.mutateAsync({
        id: activeItem.id,
        payload: {
          is_read: true,
          status: tStatus,
          is_completed: tStatus === "completed",
          refined_title: tRefinedTitle,
          refined_plan: tRefinedPlan,
          owner_name: tOwner,
          delivery_channel: tChannel || undefined,
          delivery_route: tRoute || undefined,
          target_release: tRelease || undefined,
          completion_note: tCompletionNote || undefined,
        },
      });
      setActiveItem(null);
      setBanner(`需求 ${activeItem.req_code} 加工信息已保存。`);
    } catch (err) {
      setBanner(err instanceof Error ? err.message : "保存加工信息失败");
    }
  };

  const summary = listQuery.data?.summary;
  const rows = listQuery.data?.data ?? [];

  return (
    <div className="flex flex-col gap-4">
      {/* 标题栏 */}
      <div className="flex flex-wrap items-start justify-between gap-3">
        <div className="space-y-1">
          <div className="text-xs font-medium text-muted-foreground">
            门户入口 › 消防成套工程数智化共创
          </div>
          <h1 className="text-2xl font-semibold tracking-tight">
            全员需求与业务痛点收集中心
          </h1>
          <p className="text-[13px] text-muted-foreground">
            面向研发/EPC、营销、采购、质量、现场项目与财务全员开放：提报一线痛点，由数字化部阅办加工、明确落地能力模块并跟踪交付闭环。
          </p>
        </div>

        <div className="flex items-center gap-2">
          <Button size="sm" onClick={() => setCreateOpen(true)}>
            <MessageSquarePlus className="size-4" />
            我要提需求
          </Button>
          <Button
            variant="outline"
            size="sm"
            onClick={() => void listQuery.refetch()}
            disabled={listQuery.isFetching}
          >
            <RefreshCw
              className={`size-3.5 ${listQuery.isFetching ? "animate-spin" : ""}`}
            />
            刷新
          </Button>
        </div>
      </div>

      {banner && (
        <Alert>
          <Sparkles className="size-4" />
          <AlertTitle>操作提示</AlertTitle>
          <AlertDescription>{banner}</AlertDescription>
        </Alert>
      )}

      {/* 4 项汇总 KPI */}
      <div className="grid gap-3 sm:grid-cols-2 lg:grid-cols-4">
        <Card size="sm">
          <CardHeader className="pb-1">
            <CardTitle className="text-xs text-muted-foreground">累计收集需求</CardTitle>
          </CardHeader>
          <CardContent className="text-2xl font-bold">
            {summary?.total ?? 0}
          </CardContent>
        </Card>
        <Card size="sm">
          <CardHeader className="pb-1">
            <CardTitle className="text-xs text-amber-600">未读待阅办</CardTitle>
          </CardHeader>
          <CardContent className="text-2xl font-bold text-amber-600">
            {summary?.unread_count ?? 0}
          </CardContent>
        </Card>
        <Card size="sm">
          <CardHeader className="pb-1">
            <CardTitle className="text-xs text-sky-600">已加工 / 建设中</CardTitle>
          </CardHeader>
          <CardContent className="text-2xl font-bold text-sky-600">
            {summary?.in_progress_count ?? 0}
          </CardContent>
        </Card>
        <Card size="sm">
          <CardHeader className="pb-1">
            <CardTitle className="text-xs text-emerald-600">已完成落地</CardTitle>
          </CardHeader>
          <CardContent className="text-2xl font-bold text-emerald-600">
            {summary?.completed_count ?? 0}
          </CardContent>
        </Card>
      </div>

      {/* 多维度筛选栏 */}
      <Card size="sm">
        <CardContent className="grid gap-2.5 pt-3 text-xs sm:grid-cols-2 lg:grid-cols-6">
          <div className="relative">
            <Search className="pointer-events-none absolute left-2.5 top-2 size-3.5 text-muted-foreground" />
            <Input
              className="h-8 pl-8 text-xs"
              placeholder="搜标题 / 痛点 / 编号..."
              value={search}
              onChange={(e) => {
                setSearch(e.target.value);
                setPage(1);
              }}
            />
          </div>

          <Input
            className="h-8 text-xs"
            placeholder="按提交人筛选..."
            value={submitter}
            onChange={(e) => {
              setSubmitter(e.target.value);
              setPage(1);
            }}
          />

          <select
            className="h-8 rounded-lg border border-input bg-background px-2 text-xs"
            value={department}
            onChange={(e) => {
              setDepartment(e.target.value);
              setPage(1);
            }}
          >
            <option value="all">全部部门</option>
            {(meta?.departments ?? []).map((d) => (
              <option key={d} value={d}>
                {d}
              </option>
            ))}
          </select>

          <select
            className="h-8 rounded-lg border border-input bg-background px-2 text-xs"
            value={category}
            onChange={(e) => {
              setCategory(e.target.value);
              setPage(1);
            }}
          >
            <option value="all">全部需求类型</option>
            {(meta?.categories ?? []).map((c) => (
              <option key={c.value} value={c.value}>
                {c.label}
              </option>
            ))}
          </select>

          <select
            className="h-8 rounded-lg border border-input bg-background px-2 text-xs"
            value={isReadFilter}
            onChange={(e) => {
              const v = e.target.value;
              setIsReadFilter(v === "true" || v === "false" ? v : "all");
              setPage(1);
            }}
          >
            <option value="all">阅办状态：全部</option>
            <option value="false">仅看未读</option>
            <option value="true">仅看已读</option>
          </select>

          <select
            className="h-8 rounded-lg border border-input bg-background px-2 text-xs"
            value={isCompletedFilter}
            onChange={(e) => {
              const v = e.target.value;
              setIsCompletedFilter(v === "true" || v === "false" ? v : "all");
              setPage(1);
            }}
          >
            <option value="all">完成状态：全部</option>
            <option value="false">未完成</option>
            <option value="true">已完成</option>
          </select>

          <select
            className="h-8 rounded-lg border border-input bg-background px-2 text-xs sm:col-span-2 lg:col-span-3"
            value={deliveryFilter}
            onChange={(e) => {
              setDeliveryFilter(e.target.value);
              setPage(1);
            }}
          >
            <option value="all">能力提供位置（落地模块）：全部</option>
            {(meta?.delivery_channels ?? []).map((ch) => (
              <option key={ch.value} value={ch.value}>
                {ch.label}
              </option>
            ))}
          </select>
        </CardContent>
      </Card>

      {/* 需求台账列表 */}
      <Card size="sm">
        <CardContent className="p-0">
          {listQuery.isLoading ? (
            <div className="space-y-2 p-4">
              {Array.from({ length: 5 }).map((_, i) => (
                <Skeleton key={i} className="h-12 w-full" />
              ))}
            </div>
          ) : rows.length === 0 ? (
            <div className="py-12 text-center text-sm text-muted-foreground">
              暂无匹配的需求记录，点击右上角「我要提需求」提交第一条一线痛点吧。
            </div>
          ) : (
            <div className="overflow-x-auto">
              <table className="w-full text-left text-xs">
                <thead className="border-b bg-muted/40 text-muted-foreground">
                  <tr>
                    <th className="px-3 py-2.5">阅办</th>
                    <th className="px-3 py-2.5">需求内容与加工结果</th>
                    <th className="px-3 py-2.5">提交人 / 部门</th>
                    <th className="px-3 py-2.5">需求类型</th>
                    <th className="px-3 py-2.5">完成状态</th>
                    <th className="px-3 py-2.5">能力提供位置</th>
                    <th className="px-3 py-2.5 text-right">操作</th>
                  </tr>
                </thead>
                <tbody className="divide-y">
                  {rows.map((item) => {
                    const st = STATUS_LABELS[item.status] ?? {
                      label: item.status,
                      cls: "border-slate-300",
                    };
                    return (
                      <tr key={item.id} className="hover:bg-muted/20">
                        <td className="px-3 py-2.5 whitespace-nowrap">
                          {item.is_read ? (
                            <Badge variant="outline" className="text-[10px] text-muted-foreground">
                              <Eye className="mr-1 size-3" />
                              已读
                            </Badge>
                          ) : (
                            <Badge className="bg-amber-500 text-[10px] text-white">
                              <EyeOff className="mr-1 size-3" />
                              未读
                            </Badge>
                          )}
                        </td>
                        <td className="max-w-md px-3 py-2.5">
                          <div className="flex items-center gap-1.5 font-medium text-foreground">
                            <span className="font-mono text-[11px] text-muted-foreground">
                              {item.req_code}
                            </span>
                            <Badge variant="outline" className="text-[10px]">
                              {item.priority}
                            </Badge>
                            <span className="truncate">
                              {item.refined_title || item.title}
                            </span>
                          </div>
                          <div className="mt-0.5 line-clamp-2 text-[11px] text-muted-foreground">
                            {item.refined_plan || item.business_scenario}
                          </div>
                        </td>
                        <td className="px-3 py-2.5 whitespace-nowrap">
                          <div className="font-medium">{item.submitter_name}</div>
                          <div className="text-[11px] text-muted-foreground">
                            {item.department_name}
                          </div>
                        </td>
                        <td className="px-3 py-2.5 whitespace-nowrap">
                          <Badge variant="secondary" className="text-[10px]">
                            {item.category_label}
                          </Badge>
                          <div className="mt-0.5 text-[10px] text-muted-foreground">
                            {FREQ_LABELS[item.frequency] ?? item.frequency}
                          </div>
                        </td>
                        <td className="px-3 py-2.5 whitespace-nowrap">
                          <Badge variant="outline" className={`text-[10px] ${st.cls}`}>
                            {item.is_completed && (
                              <CheckCircle2 className="mr-1 size-3" />
                            )}
                            {st.label}
                          </Badge>
                          {item.target_release && (
                            <div className="mt-0.5 text-[10px] text-muted-foreground">
                              排期: {item.target_release}
                            </div>
                          )}
                        </td>
                        <td className="px-3 py-2.5">
                          {item.delivery_channel_label ? (
                            <div className="space-y-1">
                              <div className="font-medium text-sky-700 dark:text-sky-400">
                                {item.delivery_channel_label}
                              </div>
                              {item.delivery_route && (
                                <Link
                                  to={item.delivery_route}
                                  className="inline-flex items-center gap-1 text-[11px] text-primary hover:underline"
                                >
                                  直达能力入口
                                  <ExternalLink className="size-3" />
                                </Link>
                              )}
                            </div>
                          ) : (
                            <span className="text-muted-foreground">待评估归属</span>
                          )}
                        </td>
                        <td className="px-3 py-2.5 text-right whitespace-nowrap">
                          <Button
                            variant="outline"
                            size="sm"
                            className="h-7 text-xs"
                            onClick={() => openDetail(item)}
                          >
                            <ClipboardCheck className="size-3.5" />
                            {meta?.can_triage ? "阅办与加工" : "查看详情"}
                          </Button>
                        </td>
                      </tr>
                    );
                  })}
                </tbody>
              </table>
            </div>
          )}
        </CardContent>
      </Card>

      {/* 新建需求弹窗 */}
      {createOpen && (
        <div className="fixed inset-0 z-50 flex items-center justify-center bg-black/50 p-4">
          <div className="w-full max-w-xl rounded-xl border bg-background p-5 shadow-xl">
            <h2 className="text-base font-semibold">提交一线业务需求 / 痛点</h2>
            <p className="mt-1 text-xs text-muted-foreground">
              提交人：{meta?.current_user_name ?? "当前用户"}（自动关联账号）
            </p>
            <div className="mt-4 space-y-3 text-xs">
              <div className="grid gap-3 sm:grid-cols-2">
                <label className="space-y-1">
                  <span className="text-muted-foreground">所属部门</span>
                  <select
                    className="h-8 w-full rounded-lg border border-input bg-background px-2"
                    value={newDept}
                    onChange={(e) => setNewDept(e.target.value)}
                  >
                    {(meta?.departments ?? []).map((d) => (
                      <option key={d} value={d}>
                        {d}
                      </option>
                    ))}
                  </select>
                </label>
                <label className="space-y-1">
                  <span className="text-muted-foreground">需求类型</span>
                  <select
                    className="h-8 w-full rounded-lg border border-input bg-background px-2"
                    value={newCategory}
                    onChange={(e) => setNewCategory(e.target.value)}
                  >
                    {(meta?.categories ?? []).map((c) => (
                      <option key={c.value} value={c.value}>
                        {c.label}
                      </option>
                    ))}
                  </select>
                </label>
              </div>

              <label className="block space-y-1">
                <span className="text-muted-foreground">需求标题（一句话说清要解决什么）*</span>
                <Input
                  value={newTitle}
                  onChange={(e) => setNewTitle(e.target.value)}
                  placeholder="例：储能项目 BOM 变更后自动通知采购核对在途订单"
                />
              </label>

              <div className="grid gap-3 sm:grid-cols-2">
                <label className="space-y-1">
                  <span className="text-muted-foreground">痛点发生频率</span>
                  <select
                    className="h-8 w-full rounded-lg border border-input bg-background px-2"
                    value={newFreq}
                    onChange={(e) => setNewFreq(e.target.value)}
                  >
                    <option value="daily">每天发生</option>
                    <option value="weekly">每周发生</option>
                    <option value="monthly">每月发生</option>
                    <option value="project">按项目发生</option>
                  </select>
                </label>
                <label className="space-y-1">
                  <span className="text-muted-foreground">建议优先级</span>
                  <select
                    className="h-8 w-full rounded-lg border border-input bg-background px-2"
                    value={newPriority}
                    onChange={(e) => setNewPriority(e.target.value)}
                  >
                    <option value="P0">P0 紧急阻断业务</option>
                    <option value="P1">P1 高频高价值</option>
                    <option value="P2">P2 常规提效优化</option>
                    <option value="P3">P3 远期建议</option>
                  </select>
                </label>
              </div>

              <label className="block space-y-1">
                <span className="text-muted-foreground">当前痛点与业务场景 *</span>
                <Textarea
                  rows={3}
                  value={newScenario}
                  onChange={(e) => setNewScenario(e.target.value)}
                  placeholder="请描述目前怎么做、卡在哪里、涉及哪类单据（如销售订单/BOM/发货单/现场调试）..."
                />
              </label>

              <label className="block space-y-1">
                <span className="text-muted-foreground">期望效果 / 省时或防错目标（选填）</span>
                <Textarea
                  rows={2}
                  value={newExpected}
                  onChange={(e) => setNewExpected(e.target.value)}
                  placeholder="例：减少每周 2 小时人工核对，避免漏发配件..."
                />
              </label>
            </div>

            <div className="mt-5 flex justify-end gap-2">
              <Button variant="outline" size="sm" onClick={() => setCreateOpen(false)}>
                取消
              </Button>
              <Button
                size="sm"
                onClick={() => void handleCreate()}
                disabled={createMut.isPending}
              >
                {createMut.isPending ? "提交中..." : "确认提交"}
              </Button>
            </div>
          </div>
        </div>
      )}

      {/* 阅办与加工弹窗 */}
      {activeItem && (
        <div className="fixed inset-0 z-50 flex items-center justify-center bg-black/50 p-4">
          <div className="max-h-[90vh] w-full max-w-2xl overflow-y-auto rounded-xl border bg-background p-5 shadow-xl">
            <div className="flex items-center justify-between gap-2">
              <h2 className="text-base font-semibold">
                {activeItem.req_code} · {activeItem.title}
              </h2>
              <Badge variant="secondary">{activeItem.department_name}</Badge>
            </div>

            <div className="mt-3 rounded-lg bg-muted/40 p-3 text-xs space-y-1.5">
              <div>
                <span className="text-muted-foreground">提交人：</span>
                {activeItem.submitter_name}（{activeItem.category_label}）
              </div>
              <div>
                <span className="text-muted-foreground">原始痛点：</span>
                {activeItem.business_scenario}
              </div>
              {activeItem.expected_outcome && (
                <div>
                  <span className="text-muted-foreground">期望效果：</span>
                  {activeItem.expected_outcome}
                </div>
              )}
            </div>

            <div className="mt-4 space-y-3 text-xs">
              <div className="font-semibold text-foreground">
                数字化部加工与能力归属信息
              </div>
              <div className="grid gap-3 sm:grid-cols-2">
                <label className="space-y-1">
                  <span className="text-muted-foreground">处理/完成状态</span>
                  <select
                    className="h-8 w-full rounded-lg border border-input bg-background px-2"
                    value={tStatus}
                    disabled={!meta?.can_triage}
                    onChange={(e) => setTStatus(e.target.value)}
                  >
                    <option value="submitted">待受理</option>
                    <option value="triaged">已加工评估</option>
                    <option value="in_progress">建设中</option>
                    <option value="completed">已完成落地</option>
                    <option value="rejected">暂不纳入</option>
                  </select>
                </label>

                <label className="space-y-1">
                  <span className="text-muted-foreground">在哪里提供能力（归属模块）</span>
                  <select
                    className="h-8 w-full rounded-lg border border-input bg-background px-2"
                    value={tChannel}
                    disabled={!meta?.can_triage}
                    onChange={(e) => {
                      const val = e.target.value;
                      setTChannel(val);
                      const found = meta?.delivery_channels.find((c) => c.value === val);
                      if (found?.default_route) {
                        setTRoute(found.default_route);
                      }
                    }}
                  >
                    <option value="">待评估归属</option>
                    {(meta?.delivery_channels ?? []).map((ch) => (
                      <option key={ch.value} value={ch.value}>
                        {ch.label}
                      </option>
                    ))}
                  </select>
                </label>
              </div>

              <div className="grid gap-3 sm:grid-cols-3">
                <label className="space-y-1">
                  <span className="text-muted-foreground">直达能力入口路径</span>
                  <Input
                    className="h-8 text-xs"
                    disabled={!meta?.can_triage}
                    value={tRoute}
                    onChange={(e) => setTRoute(e.target.value)}
                    placeholder="如 /purchase/bom-gate"
                  />
                </label>
                <label className="space-y-1">
                  <span className="text-muted-foreground">承接负责人</span>
                  <Input
                    className="h-8 text-xs"
                    disabled={!meta?.can_triage}
                    value={tOwner}
                    onChange={(e) => setTOwner(e.target.value)}
                  />
                </label>
                <label className="space-y-1">
                  <span className="text-muted-foreground">计划版本 / 排期</span>
                  <Input
                    className="h-8 text-xs"
                    disabled={!meta?.can_triage}
                    value={tRelease}
                    onChange={(e) => setTRelease(e.target.value)}
                    placeholder="如 v1.2 / 2027-01"
                  />
                </label>
              </div>

              <label className="block space-y-1">
                <span className="text-muted-foreground">加工后的标准需求名</span>
                <Input
                  className="h-8 text-xs"
                  disabled={!meta?.can_triage}
                  value={tRefinedTitle}
                  onChange={(e) => setTRefinedTitle(e.target.value)}
                />
              </label>

              <label className="block space-y-1">
                <span className="text-muted-foreground">加工分析与落地方案</span>
                <Textarea
                  rows={3}
                  disabled={!meta?.can_triage}
                  value={tRefinedPlan}
                  onChange={(e) => setTRefinedPlan(e.target.value)}
                  placeholder="记录拆解后的技术方案、数据来源或跨部门协同规则..."
                />
              </label>

              <label className="block space-y-1">
                <span className="text-muted-foreground">完成交付说明（全员可见）</span>
                <Textarea
                  rows={2}
                  disabled={!meta?.can_triage}
                  value={tCompletionNote}
                  onChange={(e) => setTCompletionNote(e.target.value)}
                  placeholder="完成后说明如何使用及所在菜单位置..."
                />
              </label>
            </div>

            <div className="mt-5 flex justify-end gap-2">
              <Button variant="outline" size="sm" onClick={() => setActiveItem(null)}>
                关闭
              </Button>
              {meta?.can_triage && (
                <Button
                  size="sm"
                  onClick={() => void handleSaveTriage()}
                  disabled={triageMut.isPending}
                >
                  {triageMut.isPending ? "保存中..." : "保存加工与状态"}
                </Button>
              )}
            </div>
          </div>
        </div>
      )}
    </div>
  );
}
'''
    write_file(p, content)


def patch_frontend_menu_and_routes(repo: Path) -> None:
    manifest = repo / "web/src/config/menuManifest.ts"
    patch_file(
        manifest,
        """  MailCheck,
  Network,""",
        """  MailCheck,
  MessageSquarePlus,
  Network,""",
        label="menuManifest.ts 导入 MessageSquarePlus 图标",
    )
    patch_file(
        manifest,
        """        steps: [
          "优先处理标红的校验防呆与逾期项",
          "直接点击彩色已建设卡片进入工作台",
          "灰色卡片为规划预留的待建设模块",
        ],
      },
    ],
  },""",
        """        steps: [
          "优先处理标红的校验防呆与逾期项",
          "直接点击彩色已建设卡片进入工作台",
          "灰色卡片为规划预留的待建设模块",
        ],
      },
      {
        id: "requirement_intake",
        title: "全员需求与痛点收集",
        simpleTitle: "提需求 / 看进展",
        icon: MessageSquarePlus,
        route: "/requirements",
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
        imVisible: true,
        desc: "面向消防成套工程全员的需求与痛点收集台账：支持按人员、部门、类型、已读/未读与完成状态闭环跟踪，并明确能力落地模块直达入口。",
        steps: [
          "一线员工点击「我要提需求」提交业务痛点与期望效果",
          "数字化部阅办加工、评估优先级并指定能力落地模块",
          "上线完成后标注交付说明并提供能力入口一键直达",
        ],
      },
    ],
  },""",
        label="menuManifest.ts 门户入口挂载「全员需求与痛点收集」",
    )

    app_tsx = repo / "web/src/App.tsx"
    patch_file(
        app_tsx,
        """import RbacMatrixPage from "./pages/portal/RbacMatrixPage";
import SandboxGalleryPage from "./pages/portal/SandboxGalleryPage";""",
        """import RbacMatrixPage from "./pages/portal/RbacMatrixPage";
import SandboxGalleryPage from "./pages/portal/SandboxGalleryPage";
import RequirementsPage from "./pages/requirements";""",
        label="App.tsx 导入 RequirementsPage",
    )
    patch_file(
        app_tsx,
        """                <Route index element={<HomePage />} />
                <Route path="blueprint" element={<BlueprintPage />} />""",
        """                <Route index element={<HomePage />} />
                <Route path="blueprint" element={<BlueprintPage />} />
                <Route path="requirements" element={<RequirementsPage />} />""",
        label="App.tsx 注册 /requirements 路由",
    )


def main() -> int:
    parser = argparse.ArgumentParser(description="Add all-staff requirement intake module")
    parser.add_argument("--repo-root", default=".", help="ironman-platform 仓库根目录")
    args = parser.parse_args()
    repo = Path(args.repo_root).resolve()

    print("=== 创建「全员需求与痛点收集中心」全栈模块 ===")
    print(f"目标仓库: {repo}\n")

    create_alembic_migration(repo)
    create_backend_schemas(repo)
    create_backend_service(repo)
    create_backend_router(repo)
    patch_main_py(repo)
    create_backend_test(repo)
    create_frontend_api(repo)
    create_frontend_page(repo)
    patch_frontend_menu_and_routes(repo)

    print("\n✅ 全员需求收集模块创建完成！")
    print("下一步验证与发布：")
    print("  1. cd api && uv run alembic upgrade head && uv run ruff check . && uv run pytest -q tests/test_requirements.py")
    print("  2. cd ../web && pnpm build")
    print("  3. 验证通过后，开发机一键发布生产：cd .. && bash ./scripts/release_to_prod.sh root@<CentOS9_IP>")
    return 0


if __name__ == "__main__":
    sys.exit(main())