import json
import math
import uuid
from typing import Any

from fastapi import HTTPException, status
from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncSession

from app.schemas.mrp import (
    BomDiffLineItem,
    BomRelationRow,
    BomRelationsMeta,
    BomSnapshotCreateRequest,
    BomSnapshotDiffData,
    BomSnapshotItem,
    BomSnapshotLine,
)
from app.services.mrp.common import iso_dt, parse_json_safe, round2, utc_now_naive


async def list_bom_relations(
    db: AsyncSession,
    *,
    page: int = 1,
    page_size: int = 20,
    project_code: str | None = None,
    parent_code: str | None = None,
    component_code: str | None = None,
    search: str | None = None,
) -> tuple[list[BomRelationRow], BomRelationsMeta]:
    clauses = [
        "unit_key = 'mfg_bom'",
        "is_mock = false",
        "COALESCE(status, '') <> 'DELETED'",
        "COALESCE(sync_status, 'active') = 'active'",
    ]
    params: dict[str, Any] = {}

    if project_code and project_code.strip():
        clauses.append("project_code = :project_code")
        params["project_code"] = project_code.strip()
    if parent_code and parent_code.strip():
        clauses.append("doc_code = :parent_code")
        params["parent_code"] = parent_code.strip()
    if component_code and component_code.strip():
        clauses.append("material_code = :component_code")
        params["component_code"] = component_code.strip()
    if search and search.strip():
        clauses.append(
            "(doc_code ILIKE :kw OR COALESCE(project_code, '') ILIKE :kw "
            "OR COALESCE(material_code, '') ILIKE :kw OR COALESCE(material_name, '') ILIKE :kw)"
        )
        params["kw"] = f"%{search.strip()}%"

    where_sql = " AND ".join(clauses)
    total = int(
        (
            await db.execute(
                text(f"SELECT COUNT(*) FROM sync_ys_records WHERE {where_sql}"),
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
                SELECT id, project_code, doc_code, partner_name,
                       material_code, material_name, qty, status
                FROM sync_ys_records
                WHERE {where_sql}
                ORDER BY doc_code ASC, material_code ASC, id ASC
                LIMIT :limit OFFSET :offset
                """
            ),
            {**params, "limit": page_size, "offset": offset},
        )
    ).mappings().all()

    items = [
        BomRelationRow(
            id=str(r["id"]),
            source="ys_bom",
            projectCode=r["project_code"],
            parentCode=str(r["doc_code"]),
            parentName=str(r["partner_name"] or r["doc_code"]),
            componentCode=str(r["material_code"] or ""),
            componentName=str(r["material_name"] or r["material_code"] or ""),
            unitQty=round(float(r["qty"] or 0.0), 4),
            scrapRate=0.0,
            isVirtual=False,
            versionOrStatus=str(r["status"] or "active"),
        )
        for r in rows
    ]
    return items, BomRelationsMeta(
        page=page,
        pageSize=page_size,
        total=total,
        totalPages=total_pages,
    )


def _map_snapshot(r: Any) -> BomSnapshotItem:
    raw_lines = parse_json_safe(r["lines_json"], [])
    lines: list[BomSnapshotLine] = []
    if isinstance(raw_lines, list):
        for ln in raw_lines:
            if isinstance(ln, dict) and ln.get("componentCode"):
                lines.append(
                    BomSnapshotLine(
                        componentCode=str(ln["componentCode"]),
                        componentName=str(ln.get("componentName") or ""),
                        unitQty=float(ln.get("unitQty") or 0.0),
                        scrapRate=float(ln.get("scrapRate") or 0.0),
                        fixedLoss=float(ln.get("fixedLoss") or 0.0),
                        isVirtual=bool(ln.get("isVirtual", False)),
                        advanceDays=int(ln.get("advanceDays") or 0),
                        unitPrice=float(ln.get("unitPrice") or 0.0),
                    )
                )
    return BomSnapshotItem(
        id=str(r["id"]),
        snapshotCode=str(r["snapshot_code"]),
        projectCode=r["project_code"],
        salesOrderCode=r["sales_order_code"],
        parentMaterialCode=str(r["parent_material_code"]),
        parentMaterialName=r["parent_material_name"],
        versionLabel=str(r["version_label"]),
        sourceType=str(r["source_type"]),
        lineCount=int(r["line_count"] or len(lines)),
        totalEstimatedCost=round2(r["total_estimated_cost"]),
        notes=r["notes"],
        createdBy=r["created_by"],
        createdAt=iso_dt(r["created_at"]) or "",
        lines=lines,
    )


async def list_bom_snapshots(
    db: AsyncSession,
    *,
    project_code: str | None = None,
    parent_material_code: str | None = None,
) -> list[BomSnapshotItem]:
    clauses = ["1=1"]
    params: dict[str, Any] = {}
    if project_code and project_code.strip():
        clauses.append("project_code = :project_code")
        params["project_code"] = project_code.strip()
    if parent_material_code and parent_material_code.strip():
        clauses.append("parent_material_code = :parent_material_code")
        params["parent_material_code"] = parent_material_code.strip()

    rows = (
        await db.execute(
            text(
                f"SELECT * FROM mrp_bom_snapshots WHERE {' AND '.join(clauses)} "
                "ORDER BY created_at DESC LIMIT 100"
            ),
            params,
        )
    ).mappings().all()
    return [_map_snapshot(r) for r in rows]


async def create_bom_snapshot(
    db: AsyncSession,
    payload: BomSnapshotCreateRequest,
    *,
    operator_id: str | None = None,
) -> BomSnapshotItem:
    now = utc_now_naive()
    snap_id = str(uuid.uuid4())
    snap_code = (
        f"BOM-{payload.parentMaterialCode}-{payload.versionLabel}-{snap_id[:6].upper()}"
    )[:128]

    lines = list(payload.lines)
    # 若未显式传入 lines，自动从 sync_ys_records 的 mfg_bom 拉取当前最新 BOM 快照
    if not lines:
        bom_key = payload.projectCode or payload.parentMaterialCode
        bom_rows = (
            await db.execute(
                text(
                    """
                    WITH latest_bom AS (
                        SELECT DISTINCT ON (COALESCE(NULLIF(project_code, ''), doc_code)) doc_id
                        FROM sync_ys_records
                        WHERE unit_key = 'mfg_bom'
                          AND is_mock = false
                          AND COALESCE(status, '') <> 'DELETED'
                          AND COALESCE(sync_status, 'active') = 'active'
                          AND (project_code = :bkey OR doc_code = :bkey)
                          AND doc_id IS NOT NULL
                        ORDER BY COALESCE(NULLIF(project_code, ''), doc_code), pubts DESC NULLS LAST
                    )
                    SELECT b.material_code, MAX(b.material_name) AS material_name, SUM(COALESCE(b.qty, 0)) AS qty
                    FROM sync_ys_records b
                    JOIN latest_bom lb ON b.doc_id = lb.doc_id
                    WHERE b.unit_key = 'mfg_bom'
                      AND b.is_mock = false
                      AND COALESCE(b.status, '') <> 'DELETED'
                      AND COALESCE(b.sync_status, 'active') = 'active'
                      AND b.material_code IS NOT NULL
                    GROUP BY b.material_code
                    LIMIT 200
                    """
                ),
                {"bkey": bom_key},
            )
        ).mappings().all()
        lines = [
            BomSnapshotLine(
                componentCode=str(r["material_code"]),
                componentName=str(r["material_name"] or r["material_code"]),
                unitQty=float(r["qty"] or 0.0),
                scrapRate=0.0,
                unitPrice=0.0,
            )
            for r in bom_rows
        ]

    total_est_cost = round2(
        sum(ln.unitQty * (1.0 + ln.scrapRate) * ln.unitPrice for ln in lines)
    )
    lines_json = json.dumps([ln.model_dump() for ln in lines], ensure_ascii=False)

    inserted = (
        await db.execute(
            text(
                """
                INSERT INTO mrp_bom_snapshots (
                    id, snapshot_code, project_code, sales_order_code,
                    parent_material_code, parent_material_name, version_label,
                    source_type, lines_json, line_count, total_estimated_cost,
                    notes, created_by, created_at
                ) VALUES (
                    :id, :snapshot_code, :project_code, :sales_order_code,
                    :parent_material_code, :parent_material_name, :version_label,
                    :source_type, :lines_json, :line_count, :total_estimated_cost,
                    :notes, :created_by, :created_at
                )
                RETURNING *
                """
            ),
            {
                "id": snap_id,
                "snapshot_code": snap_code,
                "project_code": payload.projectCode,
                "sales_order_code": payload.salesOrderCode,
                "parent_material_code": payload.parentMaterialCode,
                "parent_material_name": payload.parentMaterialName,
                "version_label": payload.versionLabel,
                "source_type": payload.sourceType,
                "lines_json": lines_json,
                "line_count": len(lines),
                "total_estimated_cost": total_est_cost,
                "notes": payload.notes,
                "created_by": operator_id,
                "created_at": now,
            },
        )
    ).mappings().one()
    await db.commit()
    return _map_snapshot(inserted)


async def diff_bom_snapshots(
    db: AsyncSession,
    *,
    base_snapshot_id: str,
    target_snapshot_id: str | None = None,
) -> BomSnapshotDiffData:
    base_row = (
        await db.execute(
            text("SELECT * FROM mrp_bom_snapshots WHERE id = :id"),
            {"id": base_snapshot_id},
        )
    ).mappings().first()
    if not base_row:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=f"未找到基准 BOM 快照: {base_snapshot_id}",
        )
    base_snap = _map_snapshot(base_row)
    base_map = {ln.componentCode: ln for ln in base_snap.lines}

    compare_map: dict[str, BomSnapshotLine] = {}
    compare_label = "current_ys_bom"

    if target_snapshot_id:
        tgt_row = (
            await db.execute(
                text("SELECT * FROM mrp_bom_snapshots WHERE id = :id"),
                {"id": target_snapshot_id},
            )
        ).mappings().first()
        if not tgt_row:
            raise HTTPException(
                status_code=status.HTTP_404_NOT_FOUND,
                detail=f"未找到对比目标 BOM 快照: {target_snapshot_id}",
            )
        tgt_snap = _map_snapshot(tgt_row)
        compare_map = {ln.componentCode: ln for ln in tgt_snap.lines}
        compare_label = tgt_snap.snapshotCode
    else:
        bkey = base_snap.projectCode or base_snap.parentMaterialCode
        cur_rows = (
            await db.execute(
                text(
                    """
                    WITH latest_bom AS (
                        SELECT DISTINCT ON (COALESCE(NULLIF(project_code, ''), doc_code)) doc_id
                        FROM sync_ys_records
                        WHERE unit_key = 'mfg_bom'
                          AND is_mock = false
                          AND COALESCE(status, '') <> 'DELETED'
                          AND COALESCE(sync_status, 'active') = 'active'
                          AND (project_code = :bkey OR doc_code = :bkey)
                          AND doc_id IS NOT NULL
                        ORDER BY COALESCE(NULLIF(project_code, ''), doc_code), pubts DESC NULLS LAST
                    )
                    SELECT b.material_code, MAX(b.material_name) AS material_name, SUM(COALESCE(b.qty, 0)) AS qty
                    FROM sync_ys_records b
                    JOIN latest_bom lb ON b.doc_id = lb.doc_id
                    WHERE b.unit_key = 'mfg_bom'
                      AND b.is_mock = false
                      AND COALESCE(b.status, '') <> 'DELETED'
                      AND COALESCE(b.sync_status, 'active') = 'active'
                      AND b.material_code IS NOT NULL
                    GROUP BY b.material_code
                    LIMIT 200
                    """
                ),
                {"bkey": bkey},
            )
        ).mappings().all()
        for cr in cur_rows:
            mc = str(cr["material_code"])
            base_price = base_map[mc].unitPrice if mc in base_map else 0.0
            compare_map[mc] = BomSnapshotLine(
                componentCode=mc,
                componentName=str(cr["material_name"] or mc),
                unitQty=float(cr["qty"] or 0.0),
                unitPrice=base_price,
            )

    all_codes = sorted(set(base_map.keys()) | set(compare_map.keys()))
    diffs: list[BomDiffLineItem] = []
    added_cnt = 0
    removed_cnt = 0
    modified_cnt = 0

    for code in all_codes:
        b_ln = base_map.get(code)
        c_ln = compare_map.get(code)
        from_qty = b_ln.unitQty if b_ln else 0.0
        to_qty = c_ln.unitQty if c_ln else 0.0
        from_cost = (
            round2(b_ln.unitQty * (1.0 + b_ln.scrapRate) * b_ln.unitPrice) if b_ln else 0.0
        )
        to_cost = (
            round2(c_ln.unitQty * (1.0 + c_ln.scrapRate) * c_ln.unitPrice) if c_ln else 0.0
        )
        name = (c_ln.componentName if c_ln else "") or (b_ln.componentName if b_ln else code)

        if b_ln is None and c_ln is not None:
            added_cnt += 1
            diffs.append(
                BomDiffLineItem(
                    componentCode=code,
                    componentName=name,
                    changeType="added",
                    fromQty=0.0,
                    toQty=to_qty,
                    fromCost=0.0,
                    toCost=to_cost,
                    costDelta=round2(to_cost),
                )
            )
        elif b_ln is not None and c_ln is None:
            removed_cnt += 1
            diffs.append(
                BomDiffLineItem(
                    componentCode=code,
                    componentName=name,
                    changeType="removed",
                    fromQty=from_qty,
                    toQty=0.0,
                    fromCost=from_cost,
                    toCost=0.0,
                    costDelta=round2(-from_cost),
                )
            )
        elif abs(from_qty - to_qty) > 1e-6 or abs(from_cost - to_cost) > 1e-2:
            modified_cnt += 1
            diffs.append(
                BomDiffLineItem(
                    componentCode=code,
                    componentName=name,
                    changeType="modified",
                    fromQty=from_qty,
                    toQty=to_qty,
                    fromCost=from_cost,
                    toCost=to_cost,
                    costDelta=round2(to_cost - from_cost),
                )
            )

    base_total = round2(
        sum(ln.unitQty * (1.0 + ln.scrapRate) * ln.unitPrice for ln in base_map.values())
    )
    compare_total = round2(
        sum(ln.unitQty * (1.0 + ln.scrapRate) * ln.unitPrice for ln in compare_map.values())
    )

    return BomSnapshotDiffData(
        baseSnapshotId=base_snap.id,
        compareTarget=compare_label,
        addedCount=added_cnt,
        removedCount=removed_cnt,
        modifiedCount=modified_cnt,
        baseTotalCost=base_total,
        compareTotalCost=compare_total,
        totalCostDelta=round2(compare_total - base_total),
        diffs=diffs,
    )
