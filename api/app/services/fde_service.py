import hashlib
import json
import math
import re
import uuid
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Any

from fastapi import HTTPException, status
from sqlalchemy import text
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from app.schemas.fde import (
    FdeDevlogItem,
    FdeDevTaskCreateRequest,
    FdeDevTaskDispatchData,
    FdeDevTaskDispatchRequest,
    FdeDevTaskItem,
    FdeDevTaskUpdateRequest,
    FdePageMeta,
    FdeTaskSortBy,
    SortOrder,
)

_SORT_MAP: dict[FdeTaskSortBy, str] = {
    "updated_at": "updated_at",
    "created_at": "created_at",
    "code": "code",
    "status": "status",
}


def _utc_now_naive() -> datetime:
    """PG timestamp(3) without time zone 统一写入无时区 UTC datetime。"""
    return datetime.now(UTC).replace(tzinfo=None)


def _iso(val: Any) -> str:
    if isinstance(val, datetime):
        return val.isoformat()
    return str(val or "")


def _map_task(r: Any) -> FdeDevTaskItem:
    return FdeDevTaskItem(
        id=str(r["id"]),
        code=str(r["code"]),
        title=str(r["title"]),
        target_domain=str(r["target_domain"]),
        spec_summary=str(r["spec_summary"]),
        repo_url=r["repo_url"],
        base_branch=str(r["base_branch"]),
        branch_name=str(r["branch_name"]),
        status=str(r["status"]),
        latest_run_id=r["latest_run_id"],
        assigned_agent_id=r["assigned_agent_id"],
        report_summary=r["report_summary"],
        owner_id=r["owner_id"],
        created_by_id=str(r["created_by_id"]),
        created_at=_iso(r["created_at"]),
        updated_at=_iso(r["updated_at"]),
    )


async def list_dev_tasks(
    db: AsyncSession,
    *,
    page: int = 1,
    page_size: int = 20,
    status_filter: str | None = None,
    target_domain: str | None = None,
    keyword: str | None = None,
    sort_by: FdeTaskSortBy = "updated_at",
    sort_order: SortOrder = "desc",
) -> tuple[list[FdeDevTaskItem], FdePageMeta]:
    clauses = ["1=1"]
    params: dict[str, Any] = {}
    if status_filter and status_filter != "all":
        clauses.append("status = :status_filter")
        params["status_filter"] = status_filter
    if target_domain and target_domain != "all":
        clauses.append("target_domain = :target_domain")
        params["target_domain"] = target_domain
    if keyword and keyword.strip():
        clauses.append(
            "(code ILIKE :kw OR title ILIKE :kw OR spec_summary ILIKE :kw "
            "OR branch_name ILIKE :kw)"
        )
        params["kw"] = f"%{keyword.strip()}%"

    where_sql = " AND ".join(clauses)
    total = int(
        (
            await db.execute(
                text(f"SELECT COUNT(*) FROM fde_dev_tasks WHERE {where_sql}"),
                params,
            )
        ).scalar()
        or 0
    )
    sort_col = _SORT_MAP[sort_by]
    sort_dir = "ASC" if sort_order == "asc" else "DESC"
    total_pages = max(1, math.ceil(total / page_size)) if total > 0 else 1
    offset = (page - 1) * page_size

    rows = (
        await db.execute(
            text(
                f"""
                SELECT * FROM fde_dev_tasks
                WHERE {where_sql}
                ORDER BY {sort_col} {sort_dir}, id ASC
                LIMIT :limit OFFSET :offset
                """
            ),
            {**params, "limit": page_size, "offset": offset},
        )
    ).mappings().all()

    return [_map_task(r) for r in rows], FdePageMeta(
        page=page,
        page_size=page_size,
        total=total,
        total_pages=total_pages,
    )


async def create_dev_task(
    db: AsyncSession,
    payload: FdeDevTaskCreateRequest,
    *,
    operator_id: str,
) -> FdeDevTaskItem:
    now = _utc_now_naive()
    task_id = f"fdet-{uuid.uuid4().hex[:24]}"
    code = (
        payload.code.strip().upper()
        if payload.code and payload.code.strip()
        else f"FDE-DEV-{now.strftime('%Y%m%d')}-{uuid.uuid4().hex[:4].upper()}"
    )[:64]
    slug = re.sub(r"[^a-z0-9-]+", "-", code.lower()).strip("-")
    branch_name = (
        payload.branch_name.strip()
        if payload.branch_name and payload.branch_name.strip()
        else f"feat/{slug}"
    )[:128]

    try:
        row = (
            await db.execute(
                text(
                    """
                    INSERT INTO fde_dev_tasks (
                        id, code, title, target_domain, spec_summary,
                        repo_url, base_branch, branch_name, status,
                        latest_run_id, assigned_agent_id, report_summary,
                        owner_id, created_by_id, created_at, updated_at
                    ) VALUES (
                        :id, :code, :title, :target_domain, :spec_summary,
                        :repo_url, :base_branch, :branch_name, 'draft',
                        NULL, :assigned_agent_id, NULL,
                        :owner_id, :created_by_id, :now, :now
                    )
                    RETURNING *
                    """
                ),
                {
                    "id": task_id,
                    "code": code,
                    "title": payload.title.strip(),
                    "target_domain": payload.target_domain.strip(),
                    "spec_summary": payload.spec_summary.strip(),
                    "repo_url": payload.repo_url.strip() if payload.repo_url else None,
                    "base_branch": payload.base_branch.strip(),
                    "branch_name": branch_name,
                    "assigned_agent_id": payload.assigned_agent_id,
                    "owner_id": operator_id,
                    "created_by_id": operator_id,
                    "now": now,
                },
            )
        ).mappings().one()
        await db.commit()
    except IntegrityError as exc:
        await db.rollback()
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail=f"工单编码 ({code}) 或分支名 ({branch_name}) 已存在",
        ) from exc

    return _map_task(row)


async def get_dev_task(db: AsyncSession, task_id: str) -> FdeDevTaskItem:
    row = (
        await db.execute(
            text("SELECT * FROM fde_dev_tasks WHERE id = :id"),
            {"id": task_id},
        )
    ).mappings().first()
    if not row:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=f"未找到研发任务: {task_id}",
        )
    return _map_task(row)


async def update_dev_task(
    db: AsyncSession,
    task_id: str,
    payload: FdeDevTaskUpdateRequest,
) -> FdeDevTaskItem:
    now = _utc_now_naive()
    updates = ["updated_at = :now"]
    params: dict[str, Any] = {"id": task_id, "now": now}

    for field_name in (
        "title",
        "target_domain",
        "spec_summary",
        "repo_url",
        "base_branch",
        "branch_name",
        "status",
        "assigned_agent_id",
        "report_summary",
        "owner_id",
    ):
        val = getattr(payload, field_name)
        if val is not None:
            updates.append(f"{field_name} = :{field_name}")
            params[field_name] = val

    try:
        row = (
            await db.execute(
                text(f"UPDATE fde_dev_tasks SET {', '.join(updates)} WHERE id = :id RETURNING *"),
                params,
            )
        ).mappings().first()
        if not row:
            raise HTTPException(
                status_code=status.HTTP_404_NOT_FOUND,
                detail=f"未找到研发任务: {task_id}",
            )
        await db.commit()
    except IntegrityError as exc:
        await db.rollback()
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="更新失败：目标分支名已存在冲突",
        ) from exc

    return _map_task(row)


async def delete_dev_task(db: AsyncSession, task_id: str) -> dict[str, Any]:
    row = (
        await db.execute(
            text("DELETE FROM fde_dev_tasks WHERE id = :id RETURNING id, code"),
            {"id": task_id},
        )
    ).mappings().first()
    if not row:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=f"未找到研发任务: {task_id}",
        )
    await db.commit()
    return {"deleted": True, "id": str(row["id"]), "code": str(row["code"])}


async def dispatch_dev_task(
    db: AsyncSession,
    *,
    task_id: str,
    payload: FdeDevTaskDispatchRequest,
    idempotency_key: str | None = None,
) -> FdeDevTaskDispatchData:
    """派发研发任务（基于 mutation_receipts 实现幂等防重放，安全模拟派发不发起外部 HTTP 请求）。"""
    existing_task = await get_dev_task(db, task_id)
    now = _utc_now_naive()
    eff_key = (idempotency_key or payload.idempotency_key or "").strip()[:64] or None
    agent_id = payload.assigned_agent_id or existing_task.assigned_agent_id or "local-simulated-runner"
    digest_source = json.dumps(
        {
            "task_id": task_id,
            "assigned_agent_id": agent_id,
            "prompt": payload.prompt or "",
        },
        sort_keys=True,
        ensure_ascii=False,
    )
    digest = hashlib.sha256(digest_source.encode("utf-8")).hexdigest()

    if eff_key:
        receipt = (
            await db.execute(
                text(
                    "SELECT id, digest, result, expires_at FROM mutation_receipts WHERE id = :id"
                ),
                {"id": eff_key},
            )
        ).mappings().first()
        if receipt and receipt["expires_at"] and receipt["expires_at"] > now:
            if str(receipt["digest"]) != digest:
                raise HTTPException(
                    status_code=status.HTTP_409_CONFLICT,
                    detail="Idempotency-Key 冲突：相同幂等键对应不同的派发请求摘要",
                )
            cached = receipt["result"]
            if isinstance(cached, str):
                cached = json.loads(cached)
            return FdeDevTaskDispatchData(
                task=FdeDevTaskItem(**cached["task"]),
                run_id=str(cached["run_id"]),
                idempotent_replay=True,
                dispatch_mode="simulated",
                message=f"幂等重放已派发任务（run_id={cached['run_id']}）",
            )

    run_id = f"run-{uuid.uuid4().hex[:16]}"
    report_msg = (
        f"[simulated] 已模拟派发至 {agent_id}（分支 {existing_task.branch_name}，run_id={run_id}）"
    )
    updated_row = (
        await db.execute(
            text(
                """
                UPDATE fde_dev_tasks
                SET status = 'queued',
                    latest_run_id = :run_id,
                    assigned_agent_id = :agent_id,
                    report_summary = :report_summary,
                    updated_at = :now
                WHERE id = :id
                RETURNING *
                """
            ),
            {
                "id": task_id,
                "run_id": run_id,
                "agent_id": agent_id,
                "report_summary": report_msg,
                "now": now,
            },
        )
    ).mappings().one()

    task_item = _map_task(updated_row)
    result_payload = FdeDevTaskDispatchData(
        task=task_item,
        run_id=run_id,
        idempotent_replay=False,
        dispatch_mode="simulated",
        message=report_msg,
    )

    if eff_key:
        expires_at = now + timedelta(hours=24)
        await db.execute(
            text(
                """
                INSERT INTO mutation_receipts (id, digest, result, expires_at)
                VALUES (:id, :digest, CAST(:result_json AS json), :expires_at)
                ON CONFLICT (id) DO UPDATE SET
                    digest = EXCLUDED.digest,
                    result = EXCLUDED.result,
                    expires_at = EXCLUDED.expires_at
                """
            ),
            {
                "id": eff_key,
                "digest": digest,
                "result_json": json.dumps(result_payload.model_dump(), ensure_ascii=False),
                "expires_at": expires_at,
            },
        )

    await db.commit()
    return result_payload


def list_devlogs(search: str | None = None) -> list[FdeDevlogItem]:
    """只读扫描 docs/devlogs/YYYY-MM-DD.md 开发日志，支撑工单页日志检索。"""
    repo_root = Path(__file__).resolve().parents[3]
    devlogs_dir = repo_root / "docs" / "devlogs"
    if not devlogs_dir.is_dir():
        return []

    kw = (search or "").strip().lower()
    items: list[FdeDevlogItem] = []
    for path in sorted(devlogs_dir.glob("*.md"), reverse=True):
        content = path.read_text(encoding="utf-8", errors="ignore")
        if kw and kw not in content.lower() and kw not in path.name.lower():
            continue
        lines = [ln.strip() for ln in content.splitlines() if ln.strip()]
        title = lines[0].lstrip("# ").strip() if lines else path.stem
        req_count = len(re.findall(r"\|\s*REQ-[A-Za-z0-9-]+\s*\|", content))
        summary = f"记录 {req_count} 项需求交付" if req_count > 0 else title
        mtime = datetime.fromtimestamp(path.stat().st_mtime, tz=UTC).replace(tzinfo=None)
        items.append(
            FdeDevlogItem(
                date=path.stem,
                file_name=path.name,
                relative_path=f"docs/devlogs/{path.name}",
                title=title,
                summary=summary,
                requirement_count=req_count,
                updated_at=mtime.isoformat(),
                content=content,
            )
        )
    return items
