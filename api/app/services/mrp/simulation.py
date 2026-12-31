import csv
import io
import json
import math
import uuid
from collections import defaultdict
from collections.abc import AsyncGenerator
from typing import Any

from fastapi import HTTPException, status
from sqlalchemy import bindparam, text
from sqlalchemy.ext.asyncio import AsyncSession

from app.schemas.mrp import (
    MrpRunDetailData,
    MrpRunDetailHeader,
    MrpSimulateRequest,
    RecentRunSummary,
)
from app.services.mrp.common import (
    calc_margin_pct,
    map_run_summary,
    parse_json_safe,
    round2,
    utc_now_naive,
)


async def run_mrp_simulation(
    db: AsyncSession,
    payload: MrpSimulateRequest,
    *,
    operator_id: str | None = None,
) -> MrpRunDetailData:
    """执行 MRP 净需求与三阶段毛利模拟，并持久化至 mrp_simulation_runs。"""
    now = utc_now_naive()
    run_id = str(uuid.uuid4())
    run_code = f"MRP-{now.strftime('%Y%m%d')}-{run_id[:6].upper()}"
    target = (payload.targetCode or "").strip() or None
    title = payload.title or f"MRP模拟 · {payload.demandScope}" + (f" ({target})" if target else "")

    # 1. 根据 demand_scope 拉取目标需求与收入基准
    total_revenue_ex_tax = 0.0
    stage3_act_mat = 0.0
    stage3_act_sub = 0.0
    bom_lookup_keys: list[str] = []
    demand_count = 0

    if payload.demandScope == "project" and target:
        pm = (
            await db.execute(
                text(
                    "SELECT * FROM mrp_project_margins "
                    "WHERE target_key = :t OR project_code = :t LIMIT 1"
                ),
                {"t": target},
            )
        ).mappings().first()
        if pm:
            total_revenue_ex_tax = float(pm["revenue_ex_tax"] or 0.0)
            stage3_act_mat = float(pm["stage3_actual_mat_cost"] or 0.0)
            stage3_act_sub = float(pm["stage3_subcontract_cost"] or 0.0)
            demand_count = max(1, int(pm["order_line_count"] or 1))
        bom_lookup_keys = [target]
    elif payload.demandScope == "sales_order" and target:
        so_rows = (
            await db.execute(
                text(
                    "SELECT project_code, material_code, amount FROM sync_ys_records "
                    "WHERE unit_key = 'sales_order' AND is_mock = false "
                    "AND COALESCE(status, '') <> 'DELETED' "
                    "AND COALESCE(sync_status, 'active') = 'active' AND doc_code = :t LIMIT 200"
                ),
                {"t": target},
            )
        ).mappings().all()
        demand_count = len(so_rows)
        total_revenue_ex_tax = sum(float(r["amount"] or 0.0) for r in so_rows) / 1.13
        bom_lookup_keys = sorted(
            {
                str(x)
                for r in so_rows
                for x in (r["project_code"], r["material_code"])
                if x and str(x).strip()
            }
        )
    else:
        # forecast 或 all_open：取活跃在制项目汇总（限定前 30 个有 BOM 的项目防大扫描）
        pm_rows = (
            await db.execute(
                text(
                    """
                    SELECT target_key, project_code, revenue_ex_tax,
                           stage3_actual_mat_cost, stage3_subcontract_cost, order_line_count
                    FROM mrp_project_margins
                    WHERE is_archived = false AND has_bom = true
                    ORDER BY latest_order_date DESC NULLS LAST
                    LIMIT 30
                    """
                )
            )
        ).mappings().all()
        demand_count = sum(max(1, int(r["order_line_count"] or 1)) for r in pm_rows)
        total_revenue_ex_tax = sum(float(r["revenue_ex_tax"] or 0.0) for r in pm_rows)
        stage3_act_mat = sum(float(r["stage3_actual_mat_cost"] or 0.0) for r in pm_rows)
        stage3_act_sub = sum(float(r["stage3_subcontract_cost"] or 0.0) for r in pm_rows)
        bom_lookup_keys = [
            str(r["project_code"] or r["target_key"])
            for r in pm_rows
            if (r["project_code"] or r["target_key"])
        ]

    # 2. 展开 BOM 毛需求并追溯来源
    gross_by_mat: dict[str, float] = defaultdict(float)
    name_by_mat: dict[str, str] = {}
    parents_by_mat: dict[str, set[str]] = defaultdict(set)
    sources_by_mat: dict[str, list[dict[str, Any]]] = defaultdict(list)

    if bom_lookup_keys:
        bom_stmt = text(
            """
            WITH latest_bom AS (
                SELECT DISTINCT ON (COALESCE(NULLIF(project_code, ''), doc_code)) doc_id
                FROM sync_ys_records
                WHERE unit_key = 'mfg_bom'
                  AND is_mock = false
                  AND COALESCE(status, '') <> 'DELETED'
                  AND COALESCE(sync_status, 'active') = 'active'
                  AND (project_code IN :bkeys OR doc_code IN :bkeys)
                  AND doc_id IS NOT NULL
                ORDER BY COALESCE(NULLIF(project_code, ''), doc_code), pubts DESC NULLS LAST
            )
            SELECT b.project_code, b.doc_code, b.material_code, b.material_name,
                   COALESCE(b.qty, 0) AS qty
            FROM sync_ys_records b
            JOIN latest_bom lb ON b.doc_id = lb.doc_id
            WHERE b.unit_key = 'mfg_bom'
              AND b.is_mock = false
              AND COALESCE(b.status, '') <> 'DELETED'
              AND COALESCE(b.sync_status, 'active') = 'active'
              AND b.material_code IS NOT NULL
            LIMIT 500
            """
        ).bindparams(bindparam("bkeys", expanding=True))
        for br in (await db.execute(bom_stmt, {"bkeys": bom_lookup_keys})).mappings().all():
            mc = str(br["material_code"])
            qty = float(br["qty"] or 0.0)
            parent = str(br["project_code"] or br["doc_code"])
            gross_by_mat[mc] += qty
            name_by_mat.setdefault(mc, str(br["material_name"] or mc))
            parents_by_mat[mc].add(parent)
            if len(sources_by_mat[mc]) < 50:
                sources_by_mat[mc].append(
                    {
                        "sourceType": payload.demandScope,
                        "sourceCode": str(br["doc_code"]),
                        "projectCode": br["project_code"],
                        "parentCode": parent,
                        "requiredQty": round(qty, 4),
                    }
                )

    mat_codes = sorted(gross_by_mat.keys())
    stock_map: dict[str, float] = {}
    po_map: dict[str, float] = {}
    plan_map: dict[str, float] = {}
    inv_price_map: dict[str, float] = {}
    policy_map: dict[str, Any] = {}
    res_map: dict[str, float] = {}

    if mat_codes:
        # 现存量（优先读取标准化 qty，历史未回填行自动兼容 raw_payload.currentqty/availableqty）
        st_stmt = text(
            "SELECT material_code, SUM(COALESCE("
            "NULLIF(qty, 0), "
            "CASE WHEN raw_payload IS NOT NULL AND raw_payload ~ '^\\s*\\{' THEN COALESCE("
            "NULLIF(raw_payload::jsonb ->> 'currentqty', '')::numeric, "
            "NULLIF(raw_payload::jsonb ->> 'currentQty', '')::numeric, "
            "NULLIF(raw_payload::jsonb ->> 'availableqty', '')::numeric"
            ") END, 0)) AS qty FROM sync_ys_records "
            "WHERE unit_key = 'scm_current_stock' AND is_mock = false AND COALESCE(status, '') <> 'DELETED' "
            "AND COALESCE(sync_status, 'active') = 'active' AND material_code IN :mats GROUP BY material_code"
        ).bindparams(bindparam("mats", expanding=True))
        for r in (await db.execute(st_stmt, {"mats": mat_codes})).mappings().all():
            stock_map[str(r["material_code"])] = max(0.0, float(r["qty"] or 0.0))

        # 在途采购/计划单（mfg_plan_order 兼容 raw_payload.suggestPlanQuantity/originQuantity）
        po_stmt = text(
            "SELECT unit_key, material_code, SUM("
            "CASE WHEN unit_key = 'mfg_plan_order' THEN COALESCE("
            "NULLIF(qty, 0), "
            "CASE WHEN raw_payload IS NOT NULL AND raw_payload ~ '^\\s*\\{' THEN COALESCE("
            "NULLIF(raw_payload::jsonb ->> 'suggestPlanQuantity', '')::numeric, "
            "NULLIF(raw_payload::jsonb ->> 'originQuantity', '')::numeric, "
            "NULLIF(raw_payload::jsonb ->> 'inputQty', '')::numeric"
            ") END, 0) "
            "ELSE COALESCE(qty, 0) END"
            ") AS qty FROM sync_ys_records "
            "WHERE unit_key IN ('scm_purchase_order', 'mfg_plan_order') AND is_mock = false "
            "AND COALESCE(status, '') <> 'DELETED' AND COALESCE(sync_status, 'active') = 'active' "
            "AND material_code IN :mats GROUP BY unit_key, material_code"
        ).bindparams(bindparam("mats", expanding=True))
        for r in (await db.execute(po_stmt, {"mats": mat_codes})).mappings().all():
            mc = str(r["material_code"])
            if str(r["unit_key"]) == "scm_purchase_order":
                po_map[mc] = max(0.0, float(r["qty"] or 0.0))
            else:
                plan_map[mc] = max(0.0, float(r["qty"] or 0.0))

        # 存货标准单价
        ic_stmt = text(
            "SELECT material_code, SUM(COALESCE(amount, 0)) AS amt, SUM(COALESCE(qty, 0)) AS qty "
            "FROM sync_ys_records WHERE unit_key = 'fin_inventory_cost' AND is_mock = false "
            "AND COALESCE(status, '') <> 'DELETED' AND COALESCE(sync_status, 'active') = 'active' "
            "AND material_code IN :mats AND COALESCE(qty, 0) > 0 GROUP BY material_code"
        ).bindparams(bindparam("mats", expanding=True))
        for r in (await db.execute(ic_stmt, {"mats": mat_codes})).mappings().all():
            q = float(r["qty"] or 0.0)
            if q > 0:
                inv_price_map[str(r["material_code"])] = float(r["amt"] or 0.0) / q

        # 物料策略
        pol_stmt = text(
            "SELECT * FROM mrp_material_policies WHERE material_code IN :mats"
        ).bindparams(bindparam("mats", expanding=True))
        for r in (await db.execute(pol_stmt, {"mats": mat_codes})).mappings().all():
            policy_map[str(r["material_code"])] = dict(r)

        # 活跃软预留
        res_stmt = text(
            "SELECT material_code, SUM(COALESCE(reserved_qty, 0)) AS qty "
            "FROM mrp_soft_reservations WHERE status = 'active' AND material_code IN :mats "
            "GROUP BY material_code"
        ).bindparams(bindparam("mats", expanding=True))
        for r in (await db.execute(res_stmt, {"mats": mat_codes})).mappings().all():
            res_map[str(r["material_code"])] = max(0.0, float(r["qty"] or 0.0))

    # 3. 逐料净需求运算与三阶段成本汇总
    suggestions: list[dict[str, Any]] = []
    stage1_mat_cost = 0.0
    total_locked_stock_cost = 0.0
    total_purchase_cost = 0.0
    total_obs_cost = 0.0
    shortage_cnt = 0
    dup_risk_cnt = 0

    for mc in mat_codes:
        gross = gross_by_mat[mc]
        pol = policy_map.get(mc) or {}
        moq = max(1.0, float(pol.get("moq") or 1.0))
        mpq = max(1.0, float(pol.get("mpq") or 1.0))
        safety = max(0.0, float(pol.get("safety_stock") or 0.0))
        lead_days = int(pol.get("lead_time_days") or 7)
        is_dedicated = bool(pol.get("is_dedicated", False))
        obs_rate = float(pol.get("obsolescence_rate") if pol.get("obsolescence_rate") is not None else 1.0)
        unit_price = float(pol.get("default_unit_price") or 0.0) or inv_price_map.get(mc, 0.0)

        cur_stock = stock_map.get(mc, 0.0)
        other_res = res_map.get(mc, 0.0)
        eff_avail = max(0.0, cur_stock - other_res)
        sched_po = po_map.get(mc, 0.0)
        ys_plan = plan_map.get(mc, 0.0)

        net_req = max(0.0, gross + safety - eff_avail)
        suggested_qty = 0.0
        if net_req > 0:
            shortage_cnt += 1
            base_qty = max(net_req, moq)
            suggested_qty = math.ceil(base_qty / mpq) * mpq

        excess_qty = max(0.0, suggested_qty - net_req)
        locked_qty = min(gross, eff_avail)
        locked_cost = locked_qty * unit_price
        purchase_cost = suggested_qty * unit_price
        obs_cost = excess_qty * unit_price * obs_rate if is_dedicated else 0.0
        dup_risk = suggested_qty > 0 and ys_plan > 0
        if dup_risk:
            dup_risk_cnt += 1

        stage1_mat_cost += gross * unit_price
        total_locked_stock_cost += locked_cost
        total_purchase_cost += purchase_cost
        total_obs_cost += obs_cost

        suggestions.append(
            {
                "materialCode": mc,
                "materialName": name_by_mat.get(mc, mc),
                "level": 1,
                "sourceParents": sorted(parents_by_mat[mc]),
                "demandSources": sources_by_mat[mc],
                "totalDemandSourceCount": len(sources_by_mat[mc]),
                "grossRequirement": round(gross, 4),
                "currentStock": round(cur_stock, 4),
                "availableStock": round(cur_stock, 4),
                "otherReservedQty": round(other_res, 4),
                "effectiveAvailable": round(eff_avail, 4),
                "scheduledPoQty": round(sched_po, 4),
                "scheduledMoQty": 0.0,
                "safetyStock": round(safety, 4),
                "netRequirement": round(net_req, 4),
                "moq": moq,
                "mpq": mpq,
                "suggestedPurchaseQty": round(suggested_qty, 4),
                "excessQty": round(excess_qty, 4),
                "isDedicated": is_dedicated,
                "stockUnitPrice": round2(unit_price),
                "purchaseUnitPrice": round2(unit_price),
                "lockedStockQty": round(locked_qty, 4),
                "lockedStockCost": round2(locked_cost),
                "purchaseCost": round2(purchase_cost),
                "obsolescenceRiskCost": round2(obs_cost),
                "leadTimeDays": lead_days,
                "ysPlanOrderQty": round(ys_plan, 4),
                "duplicateOrderRisk": dup_risk,
            }
        )

    overhead = total_revenue_ex_tax * (payload.laborOverheadPct / 100.0)
    freight = payload.freightAmount
    s1_total = stage1_mat_cost + overhead + freight
    s2_book_total = total_locked_stock_cost + total_purchase_cost + overhead + freight
    s2_risk_total = s2_book_total + total_obs_cost
    s3_total = stage3_act_mat + stage3_act_sub + overhead + freight

    s1_margin = calc_margin_pct(total_revenue_ex_tax, s1_total)
    s2_book_margin = calc_margin_pct(total_revenue_ex_tax, s2_book_total)
    s2_risk_margin = calc_margin_pct(total_revenue_ex_tax, s2_risk_total)
    s3_margin = (
        calc_margin_pct(total_revenue_ex_tax, s3_total)
        if (stage3_act_mat + stage3_act_sub) > 0
        else None
    )

    summary = {
        "totalRevenueExTax": round2(total_revenue_ex_tax),
        "overheadAmount": round2(overhead),
        "freightAmount": round2(freight),
        "stage1TotalCost": round2(s1_total),
        "stage2BookTotalCost": round2(s2_book_total),
        "stage2RiskTotalCost": round2(s2_risk_total),
        "stage3TotalCost": round2(s3_total),
        "totalLockedStockCost": round2(total_locked_stock_cost),
        "totalPurchaseCost": round2(total_purchase_cost),
        "totalObsolescenceCost": round2(total_obs_cost),
        "belowRedline": bool(
            s2_risk_margin is not None and s2_risk_margin < payload.marginRedlinePct
        ),
        "scope": payload.demandScope,
        "duplicateOrderRiskCount": dup_risk_cnt,
        "demandCount": demand_count,
        "uniqueMaterialCount": len(mat_codes),
    }

    margin_breakdown = {
        "stage1": {
            "revenueExTax": round2(total_revenue_ex_tax),
            "materialCost": round2(stage1_mat_cost),
            "totalCost": round2(s1_total),
            "marginPct": s1_margin,
        },
        "stage2": {
            "lockedStockCost": round2(total_locked_stock_cost),
            "netPurchaseCost": round2(total_purchase_cost),
            "obsolescenceRiskCost": round2(total_obs_cost),
            "bookTotalCost": round2(s2_book_total),
            "bookMarginPct": s2_book_margin,
            "riskTotalCost": round2(s2_risk_total),
            "riskMarginPct": s2_risk_margin,
        },
        "stage3": {
            "actualMaterialCost": round2(stage3_act_mat),
            "actualSubcontractCost": round2(stage3_act_sub),
            "totalCost": round2(s3_total),
            "marginPct": s3_margin,
        },
    }

    await db.execute(
        text(
            """
            INSERT INTO mrp_simulation_runs (
                id, run_code, title, demand_scope, target_code,
                margin_redline_pct, labor_overhead_pct, freight_amount,
                total_demand_lines, shortage_items_count,
                total_purchase_amount, total_obsolescence_cost,
                stage1_margin_pct, stage2_book_margin_pct,
                stage2_risk_margin_pct, stage3_actual_margin_pct,
                summary_json, purchase_suggestions_json, margin_breakdown_json,
                created_by, created_at
            ) VALUES (
                :id, :run_code, :title, :demand_scope, :target_code,
                :margin_redline_pct, :labor_overhead_pct, :freight_amount,
                :total_demand_lines, :shortage_items_count,
                :total_purchase_amount, :total_obsolescence_cost,
                :stage1_margin_pct, :stage2_book_margin_pct,
                :stage2_risk_margin_pct, :stage3_actual_margin_pct,
                :summary_json, :purchase_suggestions_json, :margin_breakdown_json,
                :created_by, :created_at
            )
            """
        ),
        {
            "id": run_id,
            "run_code": run_code,
            "title": title,
            "demand_scope": payload.demandScope,
            "target_code": target,
            "margin_redline_pct": payload.marginRedlinePct,
            "labor_overhead_pct": payload.laborOverheadPct,
            "freight_amount": freight,
            "total_demand_lines": demand_count,
            "shortage_items_count": shortage_cnt,
            "total_purchase_amount": round2(total_purchase_cost),
            "total_obsolescence_cost": round2(total_obs_cost),
            "stage1_margin_pct": s1_margin,
            "stage2_book_margin_pct": s2_book_margin,
            "stage2_risk_margin_pct": s2_risk_margin,
            "stage3_actual_margin_pct": s3_margin,
            "summary_json": json.dumps(summary, ensure_ascii=False),
            "purchase_suggestions_json": json.dumps(suggestions, ensure_ascii=False),
            "margin_breakdown_json": json.dumps(margin_breakdown, ensure_ascii=False),
            "created_by": operator_id,
            "created_at": now,
        },
    )
    await db.commit()
    return await get_simulation_run_detail(db, run_id)


async def list_simulation_runs(db: AsyncSession, *, limit: int = 30) -> list[RecentRunSummary]:
    rows = (
        await db.execute(
            text("SELECT * FROM mrp_simulation_runs ORDER BY created_at DESC LIMIT :limit"),
            {"limit": limit},
        )
    ).mappings().all()
    return [map_run_summary(r) for r in rows]


async def _fetch_run_or_404(db: AsyncSession, run_id: str) -> Any:
    row = (
        await db.execute(
            text("SELECT * FROM mrp_simulation_runs WHERE id = :id OR run_code = :id LIMIT 1"),
            {"id": run_id},
        )
    ).mappings().first()
    if not row:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=f"未找到 MRP 模拟运行记录: {run_id}",
        )
    return row


async def get_simulation_run_detail(db: AsyncSession, run_id: str) -> MrpRunDetailData:
    row = await _fetch_run_or_404(db, run_id)
    base = map_run_summary(row)
    header = MrpRunDetailHeader(
        **base.model_dump(),
        marginRedlinePct=round2(row["margin_redline_pct"]),
        laborOverheadPct=round2(row["labor_overhead_pct"]),
        freightAmount=round2(row["freight_amount"]),
        totalDemandLines=int(row["total_demand_lines"] or 0),
        createdBy=row["created_by"],
    )
    return MrpRunDetailData(
        run=header,
        summary=parse_json_safe(row["summary_json"], {}),
        marginBreakdown=parse_json_safe(row["margin_breakdown_json"], {}),
        purchaseSuggestions=parse_json_safe(row["purchase_suggestions_json"], []),
    )


async def stream_run_export_csv(
    db: AsyncSession,
    run_id: str,
) -> AsyncGenerator[bytes, None]:
    detail = await get_simulation_run_detail(db, run_id)

    hbuf = io.StringIO()
    hbuf.write("\ufeff")
    csv.writer(hbuf).writerow(
        [
            "模拟编号",
            "物料编码",
            "物料名称",
            "毛需求",
            "可用库存",
            "他单软预留",
            "净需求",
            "MOQ",
            "MPQ",
            "建议采购量",
            "超采余量",
            "专用件",
            "采购单价",
            "建议采购额(CNY)",
            "呆滞风险成本(CNY)",
            "YS已有计划单量",
            "防重下单预警",
        ]
    )
    yield hbuf.getvalue().encode("utf-8")

    batch = 200
    items = detail.purchaseSuggestions
    for idx in range(0, len(items), batch):
        buf = io.StringIO()
        writer = csv.writer(buf)
        for item in items[idx : idx + batch]:
            writer.writerow(
                [
                    detail.run.runCode,
                    item.get("materialCode", ""),
                    item.get("materialName", ""),
                    item.get("grossRequirement", 0),
                    item.get("effectiveAvailable", 0),
                    item.get("otherReservedQty", 0),
                    item.get("netRequirement", 0),
                    item.get("moq", 1),
                    item.get("mpq", 1),
                    item.get("suggestedPurchaseQty", 0),
                    item.get("excessQty", 0),
                    "是" if item.get("isDedicated") else "否",
                    item.get("purchaseUnitPrice", 0),
                    item.get("purchaseCost", 0),
                    item.get("obsolescenceRiskCost", 0),
                    item.get("ysPlanOrderQty", 0),
                    "风险" if item.get("duplicateOrderRisk") else "正常",
                ]
            )
        yield buf.getvalue().encode("utf-8")


async def stream_material_sources_csv(
    db: AsyncSession,
    run_id: str,
    material_code: str,
) -> AsyncGenerator[bytes, None]:
    detail = await get_simulation_run_detail(db, run_id)
    target_item = next(
        (
            item
            for item in detail.purchaseSuggestions
            if str(item.get("materialCode")) == material_code
        ),
        None,
    )
    if target_item is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=f"模拟 {run_id} 中未找到物料 {material_code}",
        )

    hbuf = io.StringIO()
    hbuf.write("\ufeff")
    csv.writer(hbuf).writerow(
        ["模拟编号", "物料编码", "物料名称", "来源类型", "来源单号", "项目编码", "母件编码", "需求数量"]
    )
    yield hbuf.getvalue().encode("utf-8")

    sources = target_item.get("demandSources") or []
    buf = io.StringIO()
    writer = csv.writer(buf)
    for src in sources:
        if isinstance(src, dict):
            writer.writerow(
                [
                    detail.run.runCode,
                    material_code,
                    target_item.get("materialName", ""),
                    src.get("sourceType") or src.get("demandType") or "",
                    src.get("sourceCode") or src.get("docCode") or "",
                    src.get("projectCode") or "",
                    src.get("parentCode") or src.get("parentMaterialCode") or "",
                    src.get("requiredQty") or src.get("qty") or 0,
                ]
            )
    yield buf.getvalue().encode("utf-8")
