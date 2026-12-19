import base64
import json
import logging
import os
import uuid
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Any

from fastapi import HTTPException, status
from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncSession

from app.schemas.requirements import (
    OptionItem,
    RequirementCreateRequest,
    RequirementImageAttachment,
    RequirementImageUploadRequest,
    RequirementImageUploadResponse,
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
    await db.execute(
        text("ALTER TABLE sys_requirement_intakes ADD COLUMN IF NOT EXISTS attachments_json TEXT NOT NULL DEFAULT '[]'")
    )
    await db.execute(
        text("ALTER TABLE sys_requirement_intakes ADD COLUMN IF NOT EXISTS source_route VARCHAR(200)")
    )
    await db.commit()
    _TABLE_READY = True


def _parse_attachments(raw: Any) -> list[RequirementImageAttachment]:
    if not raw:
        return []
    try:
        data = json.loads(raw) if isinstance(raw, str) else raw
        if not isinstance(data, list):
            return []
        out: list[RequirementImageAttachment] = []
        for item in data[:5]:
            if isinstance(item, dict) and item.get("url"):
                out.append(
                    RequirementImageAttachment(
                        url=str(item["url"]),
                        name=str(item.get("name") or "image.png"),
                        size=int(item.get("size") or 0),
                    )
                )
        return out
    except Exception:  # noqa: BLE001
        return []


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
        source_route=r.get("source_route") if hasattr(r, "get") else r["source_route"],
        attachments=_parse_attachments(r.get("attachments_json") if hasattr(r, "get") else r["attachments_json"]),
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
                source_route, attachments_json,
                is_read, status, is_completed, created_at, updated_at
            ) VALUES (
                :id, :req_code, :title, :category, :business_scenario, :expected_outcome,
                :frequency, :priority, :submitter_id, :submitter_name, :department_name,
                :source_route, :attachments_json,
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
            "source_route": (payload.source_route or "").strip() or None,
            "attachments_json": json.dumps(
                [a.model_dump() for a in payload.attachments[:5]],
                ensure_ascii=False,
            ),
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
                read_by = :read_by,
                read_at = :read_at,
                updated_at = :now
            WHERE id = :id
            """
        ),
        {
            "id": req_id,
            "is_read": is_read,
            "read_by": operator_name if is_read else None,
            "read_at": now if is_read else None,
            "now": now,
        },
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


_ALLOWED_IMAGE_EXT: dict[str, str] = {
    "image/png": ".png",
    "image/jpeg": ".jpg",
    "image/jpg": ".jpg",
    "image/webp": ".webp",
    "image/gif": ".gif",
}
_MAX_IMAGE_BYTES = 5 * 1024 * 1024


def get_requirement_upload_dir() -> Path:
    base = Path(os.getenv("REQUIREMENT_UPLOAD_DIR", "uploads/requirements"))
    base.mkdir(parents=True, exist_ok=True)
    return base


def save_requirement_image(payload: RequirementImageUploadRequest) -> RequirementImageUploadResponse:
    ctype = (payload.content_type or "image/png").strip().lower()
    raw_b64 = payload.data_base64.strip()
    if raw_b64.startswith("data:") and "," in raw_b64:
        header, raw_b64 = raw_b64.split(",", 1)
        if ";" in header:
            ctype = header[5:].split(";", 1)[0].strip().lower()
    ext = _ALLOWED_IMAGE_EXT.get(ctype)
    if not ext:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="仅支持 PNG / JPG / WEBP / GIF 图片格式",
        )
    try:
        binary = base64.b64decode(raw_b64, validate=True)
    except Exception as exc:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="图片 Base64 数据格式无效",
        ) from exc
    if not binary or len(binary) > _MAX_IMAGE_BYTES:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="单张图片大小需在 5MB 以内",
        )
    safe_orig = Path(payload.filename or f"image{ext}").name[:120]
    stored_name = f"{uuid.uuid4().hex}{ext}"
    out_path = get_requirement_upload_dir() / stored_name
    out_path.write_bytes(binary)
    return RequirementImageUploadResponse(
        url=f"/api/requirements/uploads/{stored_name}",
        name=safe_orig,
        size=len(binary),
    )


def resolve_requirement_image_path(filename: str) -> Path:
    safe_name = Path(filename).name
    if safe_name != filename or ".." in safe_name:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="非法文件名")
    target = get_requirement_upload_dir() / safe_name
    if not target.is_file():
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="图片不存在")
    return target
