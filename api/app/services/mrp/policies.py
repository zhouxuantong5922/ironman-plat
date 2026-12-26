import math
import uuid
from typing import Any

from fastapi import HTTPException, status
from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncSession

from app.schemas.mrp import (
    BomRelationsMeta,
    PolicyInferCandidate,
    PolicyInferData,
    PolicyItem,
    PolicyUpdateRequest,
    PolicyUpsertRequest,
    ReservationCreateRequest,
    ReservationItem,
    ReservationUpdateRequest,
)
from app.services.mrp.common import iso_dt, round2, utc_now_naive


def _map_policy(r: Any) -> PolicyItem:
    return PolicyItem(
        id=str(r["id"]),
        materialCode=str(r["material_code"]),
        materialName=r["material_name"],
        isDedicated=bool(r["is_dedicated"]),
        moq=round(float(r["moq"] or 1.0), 4),
        mpq=round(float(r["mpq"] or 1.0), 4),
        safetyStock=round(float(r["safety_stock"] or 0.0), 4),
        leadTimeDays=int(r["lead_time_days"] or 7),
        defaultUnitPrice=round2(r["default_unit_price"]),
        obsolescenceRate=round(float(r["obsolescence_rate"] or 1.0), 4),
        notes=r["notes"],
        updatedBy=r["updated_by"],
        createdAt=iso_dt(r["created_at"]) or "",
        updatedAt=iso_dt(r["updated_at"]) or "",
    )


async def list_policies(
    db: AsyncSession,
    *,
    page: int = 1,
    page_size: int = 50,
    search: str | None = None,
    is_dedicated: bool | None = None,
) -> tuple[list[PolicyItem], BomRelationsMeta]:
    clauses = ["1=1"]
    params: dict[str, Any] = {}
    if search and search.strip():
        clauses.append("(material_code ILIKE :kw OR COALESCE(material_name, '') ILIKE :kw)")
        params["kw"] = f"%{search.strip()}%"
    if is_dedicated is not None:
        clauses.append("is_dedicated = :is_dedicated")
        params["is_dedicated"] = is_dedicated

    where_sql = " AND ".join(clauses)
    total = int(
        (
            await db.execute(
                text(f"SELECT COUNT(*) FROM mrp_material_policies WHERE {where_sql}"),
                params,
            )
        ).scalar()
        or 0
    )
    total_pages = max(1, math.ceil(total / page_size)) if total > 0 else 1
    offset = (page - 1) * page_size

    rows = (
        await db.execute(
            text(
                f"""
                SELECT * FROM mrp_material_policies
                WHERE {where_sql}
                ORDER BY updated_at DESC, material_code ASC
                LIMIT :limit OFFSET :offset
                """
            ),
            {**params, "limit": page_size, "offset": offset},
        )
    ).mappings().all()

    return [_map_policy(r) for r in rows], BomRelationsMeta(
        page=page,
        pageSize=page_size,
        total=total,
        totalPages=total_pages,
    )


async def upsert_policy(
    db: AsyncSession,
    payload: PolicyUpsertRequest,
    *,
    operator_id: str | None = None,
) -> PolicyItem:
    now = utc_now_naive()
    pid = str(uuid.uuid4())
    row = (
        await db.execute(
            text(
                """
                INSERT INTO mrp_material_policies (
                    id, material_code, material_name, is_dedicated,
                    moq, mpq, safety_stock, lead_time_days,
                    default_unit_price, obsolescence_rate, notes,
                    updated_by, created_at, updated_at
                ) VALUES (
                    :id, :material_code, :material_name, :is_dedicated,
                    :moq, :mpq, :safety_stock, :lead_time_days,
                    :default_unit_price, :obsolescence_rate, :notes,
                    :updated_by, :now, :now
                )
                ON CONFLICT (material_code) DO UPDATE SET
                    material_name = COALESCE(EXCLUDED.material_name, mrp_material_policies.material_name),
                    is_dedicated = EXCLUDED.is_dedicated,
                    moq = EXCLUDED.moq,
                    mpq = EXCLUDED.mpq,
                    safety_stock = EXCLUDED.safety_stock,
                    lead_time_days = EXCLUDED.lead_time_days,
                    default_unit_price = EXCLUDED.default_unit_price,
                    obsolescence_rate = EXCLUDED.obsolescence_rate,
                    notes = EXCLUDED.notes,
                    updated_by = EXCLUDED.updated_by,
                    updated_at = EXCLUDED.updated_at
                RETURNING *
                """
            ),
            {
                "id": pid,
                "material_code": payload.materialCode.strip(),
                "material_name": payload.materialName,
                "is_dedicated": payload.isDedicated,
                "moq": payload.moq,
                "mpq": payload.mpq,
                "safety_stock": payload.safetyStock,
                "lead_time_days": payload.leadTimeDays,
                "default_unit_price": payload.defaultUnitPrice,
                "obsolescence_rate": payload.obsolescenceRate,
                "notes": payload.notes,
                "updated_by": operator_id,
                "now": now,
            },
        )
    ).mappings().one()
    await db.commit()
    return _map_policy(row)


async def update_policy(
    db: AsyncSession,
    policy_id: str,
    payload: PolicyUpdateRequest,
    *,
    operator_id: str | None = None,
) -> PolicyItem:
    now = utc_now_naive()
    updates = ["updated_at = :now", "updated_by = :updated_by"]
    params: dict[str, Any] = {"id": policy_id, "now": now, "updated_by": operator_id}
    field_map = {
        "materialName": "material_name",
        "isDedicated": "is_dedicated",
        "moq": "moq",
        "mpq": "mpq",
        "safetyStock": "safety_stock",
        "leadTimeDays": "lead_time_days",
        "defaultUnitPrice": "default_unit_price",
        "obsolescenceRate": "obsolescence_rate",
        "notes": "notes",
    }
    for attr, col in field_map.items():
        val = getattr(payload, attr)
        if val is not None:
            updates.append(f"{col} = :{col}")
            params[col] = val

    row = (
        await db.execute(
            text(f"UPDATE mrp_material_policies SET {', '.join(updates)} WHERE id = :id RETURNING *"),
            params,
        )
    ).mappings().first()
    if not row:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=f"未找到物料策略: {policy_id}",
        )
    await db.commit()
    return _map_policy(row)


async def delete_policy(db: AsyncSession, policy_id: str) -> dict[str, Any]:
    res = await db.execute(
        text("DELETE FROM mrp_material_policies WHERE id = :id RETURNING id, material_code"),
        {"id": policy_id},
    )
    row = res.mappings().first()
    if not row:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=f"未找到物料策略: {policy_id}",
        )
    await db.commit()
    return {"deleted": True, "id": str(row["id"]), "materialCode": str(row["material_code"])}


async def infer_policies(
    db: AsyncSession,
    *,
    dry_run: bool = True,
    limit: int = 30,
    operator_id: str | None = None,
) -> PolicyInferData:
    """基于历史采购订单与材料出库记录推断推荐采购策略（默认 dry_run=True 预览，不污染库表）。"""
    rows = (
        await db.execute(
            text(
                """
                WITH po_stats AS (
                    SELECT
                        material_code,
                        MAX(material_name) AS material_name,
                        COUNT(*) AS po_cnt,
                        MIN(NULLIF(qty, 0)) AS min_po_qty,
                        CASE
                            WHEN SUM(COALESCE(qty, 0)) > 0
                            THEN SUM(COALESCE(amount, 0)) / SUM(COALESCE(qty, 0))
                            ELSE 0
                        END AS avg_unit_price,
                        COUNT(DISTINCT NULLIF(project_code, '')) AS distinct_projects
                    FROM sync_ys_records
                    WHERE unit_key = 'scm_purchase_order'
                      AND is_mock = false
                      AND COALESCE(status, '') <> 'DELETED'
                      AND COALESCE(sync_status, 'active') = 'active'
                      AND material_code IS NOT NULL AND material_code <> ''
                      AND COALESCE(qty, 0) > 0
                    GROUP BY material_code
                ),
                out_stats AS (
                    SELECT
                        material_code,
                        COUNT(*) AS out_cnt,
                        AVG(COALESCE(qty, 0)) AS avg_out_qty
                    FROM sync_ys_records
                    WHERE unit_key = 'scm_material_out'
                      AND is_mock = false
                      AND COALESCE(status, '') <> 'DELETED'
                      AND COALESCE(sync_status, 'active') = 'active'
                      AND material_code IS NOT NULL AND material_code <> ''
                      AND COALESCE(qty, 0) > 0
                    GROUP BY material_code
                )
                SELECT
                    p.material_code,
                    p.material_name,
                    p.po_cnt,
                    COALESCE(p.min_po_qty, 1) AS min_po_qty,
                    COALESCE(p.avg_unit_price, 0) AS avg_unit_price,
                    p.distinct_projects,
                    COALESCE(o.out_cnt, 0) AS out_cnt,
                    COALESCE(o.avg_out_qty, 0) AS avg_out_qty
                FROM po_stats p
                LEFT JOIN out_stats o ON p.material_code = o.material_code
                ORDER BY p.po_cnt DESC
                LIMIT :limit
                """
            ),
            {"limit": limit},
        )
    ).mappings().all()

    candidates: list[PolicyInferCandidate] = []
    applied = 0
    for r in rows:
        min_po = max(1.0, round(float(r["min_po_qty"] or 1.0), 2))
        avg_price = round2(r["avg_unit_price"])
        avg_out = float(r["avg_out_qty"] or 0.0)
        distinct_prjs = int(r["distinct_projects"] or 0)
        is_dedicated = distinct_prjs <= 1 and int(r["po_cnt"] or 0) <= 3
        safety_stock = 0.0 if is_dedicated else round(avg_out * 0.5, 2)

        cand = PolicyInferCandidate(
            materialCode=str(r["material_code"]),
            materialName=r["material_name"],
            inferredUnitPrice=avg_price,
            inferredMoq=min_po,
            inferredSafetyStock=safety_stock,
            inferredDedicated=is_dedicated,
            poSampleCount=int(r["po_cnt"] or 0),
            outSampleCount=int(r["out_cnt"] or 0),
        )
        candidates.append(cand)

        if not dry_run:
            await upsert_policy(
                db,
                PolicyUpsertRequest(
                    materialCode=cand.materialCode,
                    materialName=cand.materialName,
                    isDedicated=cand.inferredDedicated,
                    moq=cand.inferredMoq,
                    mpq=1.0,
                    safetyStock=cand.inferredSafetyStock,
                    leadTimeDays=7,
                    defaultUnitPrice=cand.inferredUnitPrice,
                    obsolescenceRate=1.0 if cand.inferredDedicated else 0.3,
                    notes=f"自动推断（基于 {cand.poSampleCount} 次采购 / {cand.outSampleCount} 次出库）",
                ),
                operator_id=operator_id,
            )
            applied += 1

    return PolicyInferData(
        dryRun=dry_run,
        candidateCount=len(candidates),
        appliedCount=applied,
        candidates=candidates,
    )


# ==================== Soft Reservations ====================


def _map_reservation(r: Any) -> ReservationItem:
    return ReservationItem(
        id=str(r["id"]),
        reservationCode=str(r["reservation_code"]),
        projectCode=r["project_code"],
        salesOrderCode=r["sales_order_code"],
        materialCode=str(r["material_code"]),
        materialName=r["material_name"],
        reservedQty=round(float(r["reserved_qty"] or 0.0), 4),
        priority=int(r["priority"] or 100),
        status=str(r["status"]),
        notes=r["notes"],
        createdBy=r["created_by"],
        createdAt=iso_dt(r["created_at"]) or "",
        updatedAt=iso_dt(r["updated_at"]) or "",
    )


async def list_reservations(
    db: AsyncSession,
    *,
    status_filter: str | None = None,
    project_code: str | None = None,
    material_code: str | None = None,
) -> list[ReservationItem]:
    clauses = ["1=1"]
    params: dict[str, Any] = {}
    if status_filter and status_filter != "all":
        clauses.append("status = :status_filter")
        params["status_filter"] = status_filter
    if project_code and project_code.strip():
        clauses.append("project_code = :project_code")
        params["project_code"] = project_code.strip()
    if material_code and material_code.strip():
        clauses.append("material_code = :material_code")
        params["material_code"] = material_code.strip()

    rows = (
        await db.execute(
            text(
                f"SELECT * FROM mrp_soft_reservations WHERE {' AND '.join(clauses)} "
                "ORDER BY priority ASC, created_at DESC LIMIT 200"
            ),
            params,
        )
    ).mappings().all()
    return [_map_reservation(r) for r in rows]


async def create_reservation(
    db: AsyncSession,
    payload: ReservationCreateRequest,
    *,
    operator_id: str | None = None,
) -> ReservationItem:
    now = utc_now_naive()
    rid = str(uuid.uuid4())
    rc = f"RES-{now.strftime('%Y%m%d')}-{rid[:8].upper()}"
    row = (
        await db.execute(
            text(
                """
                INSERT INTO mrp_soft_reservations (
                    id, reservation_code, project_code, sales_order_code,
                    material_code, material_name, reserved_qty, priority,
                    status, notes, created_by, created_at, updated_at
                ) VALUES (
                    :id, :reservation_code, :project_code, :sales_order_code,
                    :material_code, :material_name, :reserved_qty, :priority,
                    'active', :notes, :created_by, :now, :now
                )
                RETURNING *
                """
            ),
            {
                "id": rid,
                "reservation_code": rc,
                "project_code": payload.projectCode,
                "sales_order_code": payload.salesOrderCode,
                "material_code": payload.materialCode.strip(),
                "material_name": payload.materialName,
                "reserved_qty": payload.reservedQty,
                "priority": payload.priority,
                "notes": payload.notes,
                "created_by": operator_id,
                "now": now,
            },
        )
    ).mappings().one()
    await db.commit()
    return _map_reservation(row)


async def update_reservation(
    db: AsyncSession,
    reservation_id: str,
    payload: ReservationUpdateRequest,
) -> ReservationItem:
    now = utc_now_naive()
    updates = ["updated_at = :now"]
    params: dict[str, Any] = {"id": reservation_id, "now": now}
    if payload.reservedQty is not None:
        updates.append("reserved_qty = :reserved_qty")
        params["reserved_qty"] = payload.reservedQty
    if payload.priority is not None:
        updates.append("priority = :priority")
        params["priority"] = payload.priority
    if payload.status is not None:
        updates.append("status = :status")
        params["status"] = payload.status
    if payload.notes is not None:
        updates.append("notes = :notes")
        params["notes"] = payload.notes

    row = (
        await db.execute(
            text(f"UPDATE mrp_soft_reservations SET {', '.join(updates)} WHERE id = :id RETURNING *"),
            params,
        )
    ).mappings().first()
    if not row:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=f"未找到软预留记录: {reservation_id}",
        )
    await db.commit()
    return _map_reservation(row)


async def delete_reservation(db: AsyncSession, reservation_id: str) -> dict[str, Any]:
    res = await db.execute(
        text("DELETE FROM mrp_soft_reservations WHERE id = :id RETURNING id, reservation_code"),
        {"id": reservation_id},
    )
    row = res.mappings().first()
    if not row:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=f"未找到软预留记录: {reservation_id}",
        )
    await db.commit()
    return {"deleted": True, "id": str(row["id"]), "reservationCode": str(row["reservation_code"])}
