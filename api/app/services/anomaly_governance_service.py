"""ERP 业财数据异常全库扫描复核、修复进展追踪与外发派单导出服务。"""

from __future__ import annotations

import csv
import io
import time
import uuid
from collections import defaultdict
from collections.abc import AsyncGenerator
from datetime import datetime
from typing import Any

from fastapi import HTTPException, status
from sqlalchemy import bindparam, text
from sqlalchemy.ext.asyncio import AsyncSession

from app.schemas.sync import SyncAnomalyItem
from app.sync.ys_sync import utc_now_naive

ROLE_LABELS: dict[str, str] = {
    "finance": "财务部（存货记账 / 应收账期）",
    "sales": "营销中心（销售订单 / 商务）",
    "buyer": "采购部（采购订单 / 预算控本）",
    "warehouse": "仓储物流组（出入库项目号 / 领料）",
    "engineering": "工程技术中心（BOM / 成本基准）",
    "mfg": "生产制造部（生产 / 委外项目号）",
    "admin": "数字化部（接口与同步链路）",
}

RULE_META: dict[str, dict[str, Any]] = {
    "unposted_inventory_cost": {
        "label": "材料出库单未做存货核算记账（有数量零金额）",
        "owner_role": "finance",
        "severity": "high",
        "raw_export": True,
        "repair_guide": "财务部进入用友 YonSuite「存货核算 › 业务单据记账 / 期末处理」，对应期间材料出库单执行记账。",
    },
    "abnormal_ar_due_date": {
        "label": "应收单据到期日远期异常（>5年人工误填）",
        "owner_role": "finance",
        "severity": "high",
        "raw_export": True,
        "repair_guide": "财务应收会计协同业务员在用友「财务会计 › 应收管理」修正收款协议或立账到期日。",
    },
    "rev_without_actual_cost": {
        "label": "项目已发货确认收入但实际领料/委外成本为零",
        "owner_role": "warehouse",
        "severity": "high",
        "raw_export": True,
        "repair_guide": "仓储核查是否漏录材料出库单或出库漏挂项目号；财务核查该项目出库单是否已完成存货记账。",
    },
    "missing_project_code": {
        "label": "工程核心单据缺失项目编码（project_code 为空）",
        "owner_role": "sales",
        "severity": "high",
        "raw_export": True,
        "repair_guide": "经办人在用友对应单据明细补齐项目辅助项（或销售表体自定义项 TR20）。",
    },
    "upstream_project_unregistered": {
        "label": "单据项目号未在项目主档注册（游离项目编码）",
        "owner_role": "sales",
        "severity": "medium",
        "raw_export": True,
        "repair_guide": "项目部在用友「项目云 › 项目主档案」补建立项档案，或经办人修正手工误录的非标项目号。",
    },
    "order_missing_cost_basis": {
        "label": "有效销售订单既无 BOM 又无存货/采购单价基准",
        "owner_role": "engineering",
        "severity": "medium",
        "raw_export": True,
        "repair_guide": "工程部在用友补建母件 BOM，或采购控本在平台「MRP › 物料策略」补齐参考单价。",
    },
    "budget_overrun": {
        "label": "单项目累计采购额超销售签约额 95%（毛利倒挂预警）",
        "owner_role": "buyer",
        "severity": "high",
        "raw_export": True,
        "repair_guide": "PMO/采购与营销复核是否存在现场增补未补签销售合同，或超 BOM 定额采购。",
    },
    "auth_or_api_error": {
        "label": "用友 OpenAPI 同步单元拉取异常",
        "owner_role": "admin",
        "severity": "high",
        "raw_export": False,
        "repair_guide": "数字化部检查用友接口参数、Token 授权或远端限流状态后重新触发单元同步。",
    },
}

_UNIT_ROLE_TITLE: dict[str, tuple[str, str, str]] = {
    "sales_order": ("sales", "sales", "销售订单"),
    "scm_purchase_order": ("scm", "buyer", "采购订单"),
    "scm_material_out": ("scm", "warehouse", "材料出库单"),
    "mfg_production_order": ("mfg", "mfg", "生产订单"),
    "mfg_subcontract_order": ("mfg", "mfg", "委外订单"),
}


def _iso(dt: Any) -> str | None:
    if dt is None:
        return None
    if isinstance(dt, datetime):
        return dt.isoformat()
    return str(dt)


def map_anomaly_row(r: Any) -> SyncAnomalyItem:
    return SyncAnomalyItem(
        id=str(r["id"]),
        fingerprint=str(r["fingerprint"]),
        rule_code=str(r["rule_code"]),
        severity=str(r["severity"]),
        domain_group=str(r["domain_group"]),
        unit_key=str(r["unit_key"]),
        unit_title=str(r["unit_title"]),
        doc_code=r["doc_code"],
        project_code=r["project_code"],
        title=str(r["title"]),
        detail=str(r["detail"]),
        upstream_impact=str(r["upstream_impact"]),
        downstream_impact=str(r["downstream_impact"]),
        owner_role=str(r["owner_role"]),
        owner_name=r["owner_name"],
        assignee_user_id=r["assignee_user_id"],
        assignee_user_name=r["assignee_user_name"],
        notification_status=str(r["notification_status"]),
        notified_at=_iso(r["notified_at"]),
        status=str(r["status"]),
        detected_at=_iso(r["detected_at"]) or "",
        updated_at=_iso(r["updated_at"]) or "",
    )


async def scan_and_sync_anomalies(db: AsyncSession) -> dict[str, Any]:
    """全库扫描 8 类业财数据异常，幂等更新 sync_ys_anomalies 并自动将源头已修复项核销为 resolved。"""
    t0 = time.monotonic()
    now = utc_now_naive()
    await db.execute(text("SELECT pg_advisory_xact_lock(91827304)"))

    # 加载通讯录映射用于自动匹配责任人 ID
    org_rows = (
        await db.execute(text("SELECT name, nocobase_user_id FROM sync_ys_org_members"))
    ).mappings().all()
    uid_by_name = {
        str(r["name"]).strip(): str(r["nocobase_user_id"]).strip()
        for r in org_rows
        if r["name"] and r["nocobase_user_id"]
    }

    existing_rows = (
        await db.execute(text("SELECT * FROM sync_ys_anomalies"))
    ).mappings().all()
    existing_by_fp = {str(r["fingerprint"]): dict(r) for r in existing_rows}

    candidates: list[dict[str, Any]] = []

    def _add_candidate(
        *,
        fingerprint: str,
        rule_code: str,
        severity: str,
        domain_group: str,
        unit_key: str,
        unit_title: str,
        doc_code: str | None,
        project_code: str | None,
        owner_role: str,
        owner_name: str | None,
        title: str,
        detail: str,
        upstream_impact: str,
        downstream_impact: str,
    ) -> None:
        clean_owner = (owner_name or "").strip()[:100] or None
        candidates.append(
            {
                "fingerprint": fingerprint[:190],
                "rule_code": rule_code[:64],
                "severity": severity[:16],
                "domain_group": domain_group[:32],
                "unit_key": unit_key[:64],
                "unit_title": unit_title[:128],
                "doc_code": (doc_code or "").strip()[:128] or None,
                "project_code": (project_code or "").strip()[:128] or None,
                "owner_role": owner_role[:32],
                "owner_name": clean_owner,
                "title": title[:255],
                "detail": detail,
                "upstream_impact": upstream_impact,
                "downstream_impact": downstream_impact,
            }
        )

    # 规则 1：材料出库单有实发数量但零金额（未做存货核算记账），按会计月份分组建单
    mat_unposted = (
        await db.execute(
            text(
                """
                SELECT
                    COALESCE(NULLIF(SUBSTRING(COALESCE(doc_date, ''), 1, 7), ''), '未知期间') AS ym,
                    COUNT(*) AS line_cnt,
                    COUNT(DISTINCT doc_code) AS doc_cnt,
                    ROUND(COALESCE(SUM(qty), 0)::numeric, 2) AS sum_qty,
                    (ARRAY_AGG(DISTINCT doc_code ORDER BY doc_code))[1:5] AS sample_docs,
                    MAX(NULLIF(TRIM(owner_name), '')) AS sample_owner
                FROM sync_ys_records
                WHERE unit_key = 'scm_material_out'
                  AND is_mock = false
                  AND COALESCE(status, '') <> 'DELETED'
                  AND COALESCE(sync_status, 'active') = 'active'
                  AND COALESCE(qty, 0) > 0
                  AND ABS(COALESCE(amount, 0)) < 0.000001
                GROUP BY ym
                ORDER BY ym DESC
                """
            )
        )
    ).mappings().all()
    for r in mat_unposted:
        ym = str(r["ym"])
        line_cnt = int(r["line_cnt"] or 0)
        doc_cnt = int(r["doc_cnt"] or 0)
        samples = [str(x) for x in (r["sample_docs"] or []) if x]
        _add_candidate(
            fingerprint=f"unposted_mat_out::{ym}",
            rule_code="unposted_inventory_cost",
            severity="high",
            domain_group="fin",
            unit_key="scm_material_out",
            unit_title="材料出库单（存货未记账）",
            doc_code=samples[0] if samples else None,
            project_code=None,
            owner_role="finance",
            owner_name="存货核算会计",
            title=f"【{ym} 期间】{line_cnt:,} 条材料出库明细（{doc_cnt:,} 张单）实发数量>0 但成本为 0 元",
            detail=(
                f"期间 {ym} 共检出 {line_cnt:,} 条未记账领料明细（合计实发数量 {r['sum_qty']:,}），"
                f"抽样单号：{'、'.join(samples) or '—'}。可点击「导出底层问题单据 CSV」发财务逐单核对记账。"
            ),
            upstream_impact=RULE_META["unposted_inventory_cost"]["repair_guide"],
            downstream_impact="导致对应项目 T2 实际材料成本漏计、毛利率虚高；用友存货记账并同步后本条将自动核销闭环。",
        )

    # 规则 2：应收台账异常远期到期日（>5年人工误填，如 2034-02-20）
    abn_ar = (
        await db.execute(
            text(
                """
                SELECT ar_doc_code, order_no, project_code, customer_name,
                       sales_person, due_date, unpaid_amt
                FROM cockpit_ar_ledgers
                WHERE stage_label LIKE '%异常远期%'
                ORDER BY unpaid_amt DESC
                """
            )
        )
    ).mappings().all()
    for r in abn_ar:
        code = str(r["ar_doc_code"])
        _add_candidate(
            fingerprint=f"abnormal_ar_due::{code}",
            rule_code="abnormal_ar_due_date",
            severity="high",
            domain_group="fin",
            unit_key="fin_ar_event",
            unit_title="应收事项 / 催收台账",
            doc_code=code,
            project_code=r["project_code"],
            owner_role="finance",
            owner_name=r["sales_person"] or "应收会计",
            title=f"【应收异常账期】{code}（{r['customer_name']}）到期日误填为 {r['due_date']}",
            detail=(
                f"单号 {code}（关联订单 {r['order_no'] or '—'}，待回款 ¥{float(r['unpaid_amt'] or 0):,.2f}）"
                f"在用友源头录入到期日为 {r['due_date']}（超 5 年远期异常），导致无法进入正常逾期催收梯队。"
            ),
            upstream_impact=RULE_META["abnormal_ar_due_date"]["repair_guide"],
            downstream_impact="导致该笔应收款长期显示为「未逾期」，脱离业务逾期催收考核预警。",
        )

    # 规则 3：核心工程单据缺失项目号（按 单元 + 具体经办人 聚合，责任直接到人）
    for uk, (dg, role_code, u_title) in _UNIT_ROLE_TITLE.items():
        extra_filter = (
            "AND COALESCE(raw_payload::jsonb->>'nextStatusName', status, '') NOT IN ('开立', 'DRAFT', 'OPPOSE', 'SUBMIT')"
            if uk == "sales_order"
            else ""
        )
        miss_rows = (
            await db.execute(
                text(
                    f"""
                    SELECT
                        COALESCE(NULLIF(TRIM(owner_name), ''), '未署名经办人') AS owner_nm,
                        COUNT(*) AS line_cnt,
                        COUNT(DISTINCT doc_code) AS doc_cnt,
                        (ARRAY_AGG(DISTINCT doc_code ORDER BY doc_code))[1:6] AS sample_docs
                    FROM sync_ys_records
                    WHERE unit_key = :uk
                      AND is_mock = false
                      AND COALESCE(status, '') <> 'DELETED'
                      AND COALESCE(sync_status, 'active') = 'active'
                      AND (project_code IS NULL OR TRIM(project_code) = '')
                      {extra_filter}
                    GROUP BY owner_nm
                    ORDER BY line_cnt DESC
                    LIMIT 60
                    """
                ),
                {"uk": uk},
            )
        ).mappings().all()
        for r in miss_rows:
            owner_nm = str(r["owner_nm"])
            l_cnt = int(r["line_cnt"] or 0)
            d_cnt = int(r["doc_cnt"] or 0)
            samples = [str(x) for x in (r["sample_docs"] or []) if x]
            _add_candidate(
                fingerprint=f"missing_prj::{uk}::{owner_nm}",
                rule_code="missing_project_code",
                severity="high",
                domain_group=dg,
                unit_key=uk,
                unit_title=u_title,
                doc_code=samples[0] if samples else None,
                project_code=None,
                owner_role=role_code,
                owner_name=None if owner_nm == "未署名经办人" else owner_nm,
                title=f"【{u_title} · {owner_nm}】{l_cnt} 条明细（{d_cnt} 张单）未填写项目编码",
                detail=(
                    f"经办人【{owner_nm}】名下共有 {d_cnt} 张{u_title}（{l_cnt} 条明细）缺失项目编码，"
                    f"代表单号：{'、'.join(samples) or '—'}（若属非项目零星备件请统一填 FXM）。"
                ),
                upstream_impact=RULE_META["missing_project_code"]["repair_guide"],
                downstream_impact="导致该批单据无法归集至具体项目毛利、MRP 净需求算料与专料防挪用台账。",
            )

    # 规则 4：业务单据填写的 project_code 未在项目主档 master_project 注册（取高频前 80 个游离项目号）
    orphan_prjs = (
        await db.execute(
            text(
                """
                WITH known_prj AS (
                    SELECT DISTINCT UPPER(TRIM(COALESCE(NULLIF(project_code, ''), doc_code))) AS code
                    FROM sync_ys_records
                    WHERE unit_key = 'master_project'
                      AND is_mock = false
                      AND COALESCE(status, '') <> 'DELETED'
                      AND COALESCE(sync_status, 'active') = 'active'
                )
                SELECT
                    r.unit_key,
                    TRIM(r.project_code) AS prj,
                    COUNT(*) AS line_cnt,
                    MAX(NULLIF(TRIM(r.owner_name), '')) AS sample_owner,
                    (ARRAY_AGG(DISTINCT r.doc_code ORDER BY r.doc_code))[1:4] AS sample_docs
                FROM sync_ys_records r
                WHERE r.unit_key IN ('sales_order', 'scm_purchase_order', 'scm_material_out', 'mfg_subcontract_order')
                  AND r.is_mock = false
                  AND COALESCE(r.status, '') <> 'DELETED'
                  AND COALESCE(r.sync_status, 'active') = 'active'
                  AND r.project_code IS NOT NULL
                  AND TRIM(r.project_code) <> ''
                  AND UPPER(TRIM(r.project_code)) <> 'FXM'
                  AND EXISTS (SELECT 1 FROM known_prj WHERE code IS NOT NULL AND code <> '')
                  AND UPPER(TRIM(r.project_code)) NOT IN (SELECT code FROM known_prj WHERE code IS NOT NULL)
                GROUP BY r.unit_key, TRIM(r.project_code)
                ORDER BY line_cnt DESC
                LIMIT 80
                """
            )
        )
    ).mappings().all()
    for r in orphan_prjs:
        uk = str(r["unit_key"])
        dg, role_code, u_title = _UNIT_ROLE_TITLE.get(uk, ("sales", "sales", uk))
        prj = str(r["prj"])
        samples = [str(x) for x in (r["sample_docs"] or []) if x]
        _add_candidate(
            fingerprint=f"orphan_prj::{uk}::{prj}",
            rule_code="upstream_project_unregistered",
            severity="medium",
            domain_group=dg,
            unit_key=uk,
            unit_title=u_title,
            doc_code=samples[0] if samples else None,
            project_code=prj,
            owner_role=role_code,
            owner_name=r["sample_owner"],
            title=f"【{u_title}】项目号 {prj} 未在项目主档立项注册（涉及 {int(r['line_cnt'])} 行）",
            detail=(
                f"{u_title}中项目编码 {prj}（经办人：{r['sample_owner'] or '—'}，抽样单号：{'、'.join(samples)}）"
                "在用友【项目主档案】中不存在，请核查是否拼写错误或漏建项目主档。"
            ),
            upstream_impact=RULE_META["upstream_project_unregistered"]["repair_guide"],
            downstream_impact="按项目主档统计项目全生命周期损益时，该批单据将沦为无主游离收支。",
        )

    # 规则 5：已确认收入（>=1万元）但实际材料+委外成本为 0 的项目（收入成本漏配比）
    rev_no_cost = (
        await db.execute(
            text(
                """
                SELECT
                    project_code,
                    MAX(project_name) AS prj_name,
                    MAX(sales_person) AS sales_person,
                    COUNT(DISTINCT order_no) AS ord_cnt,
                    ROUND(SUM(realized_excl_tax_amt)::numeric, 2) AS realized_rev,
                    (ARRAY_AGG(DISTINCT order_no ORDER BY order_no))[1:4] AS sample_orders
                FROM cockpit_order_gross_margins
                WHERE realized_excl_tax_amt > 0
                  AND (act_mat_cost + act_outsource_fee + act_project_direct_fee) <= 0
                  AND project_code IS NOT NULL
                  AND project_code NOT IN ('', 'FXM')
                GROUP BY project_code
                HAVING SUM(realized_excl_tax_amt) >= 10000
                ORDER BY SUM(realized_excl_tax_amt) DESC
                LIMIT 60
                """
            )
        )
    ).mappings().all()
    for r in rev_no_cost:
        prj = str(r["project_code"])
        samples = [str(x) for x in (r["sample_orders"] or []) if x]
        _add_candidate(
            fingerprint=f"rev_zero_cost::{prj}",
            rule_code="rev_without_actual_cost",
            severity="high",
            domain_group="fin",
            unit_key="scm_material_out",
            unit_title="收入成本配比校验",
            doc_code=samples[0] if samples else None,
            project_code=prj,
            owner_role="warehouse",
            owner_name=r["sales_person"],
            title=f"【有收入零成本】项目 {prj} 已确认收入 ¥{r['realized_rev']:,} 但实际领料/委外成本为 0",
            detail=(
                f"项目 {prj}（{r['prj_name'] or '—'}，订单 {'、'.join(samples)}，业务员：{r['sales_person'] or '—'}）"
                f"已发货确认不含税收入 ¥{r['realized_rev']:,}，但名下未归集到任何非零材料出库或委外成本。"
            ),
            upstream_impact=RULE_META["rev_without_actual_cost"]["repair_guide"],
            downstream_impact="造成该项目出现 100% 虚假实际毛利，严重扭曲部门与公司财务关账口径毛利率。",
        )

    # 规则 6：有效销售订单缺失 BOM 与存货/采购成本基准（按业务员汇总到人）
    miss_basis = (
        await db.execute(
            text(
                """
                SELECT
                    COALESCE(NULLIF(TRIM(sales_person), ''), '未分配业务员') AS sp,
                    COUNT(*) AS line_cnt,
                    COUNT(DISTINCT order_no) AS ord_cnt,
                    ROUND(COALESCE(SUM(order_excl_tax_amt), 0)::numeric, 2) AS rev_sum,
                    (ARRAY_AGG(DISTINCT order_no ORDER BY order_no))[1:5] AS sample_orders,
                    (ARRAY_AGG(DISTINCT material_code ORDER BY material_code))[1:5] AS sample_mats
                FROM cockpit_order_gross_margins
                WHERE cost_basis = 'missing'
                GROUP BY sp
                ORDER BY line_cnt DESC
                """
            )
        )
    ).mappings().all()
    for r in miss_basis:
        sp = str(r["sp"])
        orders = [str(x) for x in (r["sample_orders"] or []) if x]
        mats = [str(x) for x in (r["sample_mats"] or []) if x]
        _add_candidate(
            fingerprint=f"missing_cost_basis::{sp}",
            rule_code="order_missing_cost_basis",
            severity="medium",
            domain_group="mfg",
            unit_key="mfg_bom",
            unit_title="订单 BOM 与成本基准",
            doc_code=orders[0] if orders else None,
            project_code=None,
            owner_role="engineering",
            owner_name=None if sp == "未分配业务员" else sp,
            title=f"【待补成本基准 · {sp}】{int(r['line_cnt'])} 条销售明细（¥{r['rev_sum']:,}）无 BOM 且无参考单价",
            detail=(
                f"业务员【{sp}】关联的 {int(r['ord_cnt'])} 张订单共 {int(r['line_cnt'])} 条产品明细既无生效 BOM，也无结存/历史采购单价。"
                f"代表订单：{'、'.join(orders)}；待补物料：{'、'.join(mats)}。"
            ),
            upstream_impact=RULE_META["order_missing_cost_basis"]["repair_guide"],
            downstream_impact="该批订单无法测算 T0 接单预估毛利与 T1 动态毛利，在毛利宽表中被标记为待补成本。",
        )

    # 规则 7：单项目累计采购额超销售签约额 95%（超支倒挂预警）
    overruns = (
        await db.execute(
            text(
                """
                WITH so_prj AS (
                    SELECT project_code,
                           SUM(amount::double precision) AS so_amt
                    FROM sync_ys_records
                    WHERE unit_key = 'sales_order' AND is_mock = false
                      AND COALESCE(status, '') <> 'DELETED' AND COALESCE(sync_status, 'active') = 'active'
                      AND project_code IS NOT NULL AND project_code NOT IN ('', 'FXM')
                    GROUP BY project_code
                    HAVING SUM(amount::double precision) >= 20000
                ),
                po_prj AS (
                    SELECT project_code,
                           SUM(amount::double precision) AS po_amt,
                           MAX(NULLIF(TRIM(owner_name), '')) AS buyer_name,
                           MAX(doc_code) AS sample_po
                    FROM sync_ys_records
                    WHERE unit_key = 'scm_purchase_order' AND is_mock = false
                      AND COALESCE(status, '') <> 'DELETED' AND COALESCE(sync_status, 'active') = 'active'
                      AND project_code IS NOT NULL AND project_code NOT IN ('', 'FXM')
                    GROUP BY project_code
                )
                SELECT s.project_code, s.so_amt, p.po_amt, p.buyer_name, p.sample_po
                FROM so_prj s
                JOIN po_prj p ON s.project_code = p.project_code
                WHERE p.po_amt > s.so_amt * 0.95
                ORDER BY (p.po_amt - s.so_amt) DESC
                LIMIT 50
                """
            )
        )
    ).mappings().all()
    for r in overruns:
        prj = str(r["project_code"])
        so_amt = float(r["so_amt"] or 0.0)
        po_amt = float(r["po_amt"] or 0.0)
        pct = round((po_amt / so_amt) * 100.0, 1) if so_amt > 0 else 0.0
        _add_candidate(
            fingerprint=f"budget_overrun::{prj}",
            rule_code="budget_overrun",
            severity="high",
            domain_group="scm",
            unit_key="scm_purchase_order",
            unit_title="采购订单预算红线",
            doc_code=r["sample_po"],
            project_code=prj,
            owner_role="buyer",
            owner_name=r["buyer_name"],
            title=f"【采购超支预警】项目 {prj} 累计采购已达销售总额 {pct}%",
            detail=(
                f"项目 {prj} 销售订单含税总额 ¥{so_amt:,.2f}，当前累计采购订单含税总额 ¥{po_amt:,.2f}（占比 {pct}%，"
                f"代表采购单 {r['sample_po'] or '—'}，采购经办：{r['buyer_name'] or '—'}），已突破 95% 成本红线。"
            ),
            upstream_impact=RULE_META["budget_overrun"]["repair_guide"],
            downstream_impact="项目面临毛利亏损与现金流垫资倒挂风险，需财务与 PMO 复核。",
        )

    # 规则 8：同步水位线当前处于 failed 状态的接口异常
    failed_wms = (
        await db.execute(
            text(
                """
                SELECT domain, domain_title, last_error
                FROM sync_ys_watermarks
                WHERE status = 'failed' AND last_error IS NOT NULL AND last_error <> ''
                """
            )
        )
    ).mappings().all()
    for w in failed_wms:
        dom = str(w["domain"])
        d_title = str(w["domain_title"] or dom)
        _add_candidate(
            fingerprint=f"sync_error::{dom}",
            rule_code="auth_or_api_error",
            severity="high",
            domain_group=dom.split("_", 1)[0] if "_" in dom else "misc",
            unit_key=dom,
            unit_title=d_title,
            doc_code=None,
            project_code=None,
            owner_role="admin",
            owner_name="系统管理员",
            title=f"【接口同步失败】{d_title}（{dom}）最近一次拉取报错",
            detail=str(w["last_error"])[:1500],
            upstream_impact=RULE_META["auth_or_api_error"]["repair_guide"],
            downstream_impact=f"导致【{d_title}】水位线暂未推进，恢复成功后本告警将自动关闭。",
        )

    # 执行幂等 Upsert，并保留既有人工指派与 in_progress 状态
    seen_fps: set[str] = set()
    newly_created = 0
    still_in_progress = 0
    reopened_or_open = 0

    for c in candidates:
        fp = c["fingerprint"]
        if fp in seen_fps:
            continue
        seen_fps.add(fp)
        prev = existing_by_fp.get(fp)

        owner_nm = c["owner_name"]
        default_uid = uid_by_name.get(owner_nm) if owner_nm else None
        if prev is not None:
            # 若人工已标记为整改中(in_progress)则保持跟进态；若曾误标 resolved 但源头实际未修好则重新打开为 open
            next_status = "in_progress" if prev["status"] == "in_progress" else "open"
            if next_status == "in_progress":
                still_in_progress += 1
            else:
                reopened_or_open += 1
            assignee_id = prev.get("assignee_user_id") or default_uid
            assignee_nm = prev.get("assignee_user_name") or owner_nm
            await db.execute(
                text(
                    """
                    UPDATE sync_ys_anomalies
                    SET rule_code = :rule_code,
                        severity = :severity,
                        domain_group = :domain_group,
                        unit_key = :unit_key,
                        unit_title = :unit_title,
                        doc_code = :doc_code,
                        project_code = :project_code,
                        title = :title,
                        detail = :detail,
                        upstream_impact = :upstream_impact,
                        downstream_impact = :downstream_impact,
                        owner_role = :owner_role,
                        owner_name = COALESCE(:owner_name, owner_name),
                        assignee_user_id = :assignee_user_id,
                        assignee_user_name = :assignee_user_name,
                        status = :status,
                        updated_at = :now
                    WHERE id = :id
                    """
                ),
                {
                    **c,
                    "assignee_user_id": assignee_id,
                    "assignee_user_name": assignee_nm,
                    "status": next_status,
                    "now": now,
                    "id": prev["id"],
                },
            )
        else:
            newly_created += 1
            await db.execute(
                text(
                    """
                    INSERT INTO sync_ys_anomalies (
                        id, fingerprint, rule_code, severity, domain_group,
                        unit_key, unit_title, doc_code, project_code,
                        title, detail, upstream_impact, downstream_impact,
                        owner_role, owner_name, assignee_user_id, assignee_user_name,
                        notification_status, notified_at, status, detected_at, updated_at
                    ) VALUES (
                        :id, :fingerprint, :rule_code, :severity, :domain_group,
                        :unit_key, :unit_title, :doc_code, :project_code,
                        :title, :detail, :upstream_impact, :downstream_impact,
                        :owner_role, :owner_name, :assignee_user_id, :assignee_user_name,
                        'pending', NULL, 'open', :now, :now
                    )
                    """
                ),
                {
                    **c,
                    "id": f"ysa-{uuid.uuid4().hex[:24]}",
                    "assignee_user_id": default_uid,
                    "assignee_user_name": owner_nm,
                    "now": now,
                },
            )

    # 自动复核闭环：此前处于 open / in_progress 但本轮全库扫描已不再命中的异常，自动标记为 resolved！
    stale_active_ids = [
        str(old["id"])
        for fp, old in existing_by_fp.items()
        if fp not in seen_fps and old["status"] in ("open", "in_progress")
    ]
    auto_resolved = 0
    if stale_active_ids:
        res_upd = await db.execute(
            text(
                """
                UPDATE sync_ys_anomalies
                SET status = 'resolved',
                    updated_at = :now
                WHERE id = ANY(:ids)
                """
            ),
            {"now": now, "ids": stale_active_ids},
        )
        auto_resolved = int(res_upd.rowcount or 0)

    await db.commit()
    elapsed_ms = max(1, int((time.monotonic() - t0) * 1000))
    return {
        "scanned_rules": len(RULE_META),
        "active_anomalies": len(seen_fps),
        "newly_created": newly_created,
        "still_in_progress": still_in_progress,
        "auto_resolved": auto_resolved,
        "duration_ms": elapsed_ms,
        "scanned_at": now.isoformat(),
        "message": (
            f"全库业财异常扫描复核完成：当前待处理异常 {len(seen_fps)} 项"
            f"（新检出 {newly_created} 项、整改跟进中 {still_in_progress} 项），"
            f"自动核销源头已修复 {auto_resolved} 项（耗时 {elapsed_ms}ms）。"
        ),
    }


async def get_anomaly_dashboard_summary(db: AsyncSession) -> dict[str, Any]:
    """汇总业财异常修复进展（总体闭环率 + 部门/角色排行 + 规则分布 + 责任人待办 + MRP 门禁联动摘要）。"""
    kpi_row = (
        await db.execute(
            text(
                """
                SELECT
                    COUNT(*) AS total_cnt,
                    COUNT(*) FILTER (WHERE status = 'open') AS open_cnt,
                    COUNT(*) FILTER (WHERE status = 'in_progress') AS in_progress_cnt,
                    COUNT(*) FILTER (WHERE status = 'resolved') AS resolved_cnt,
                    COUNT(*) FILTER (WHERE status <> 'resolved' AND severity = 'high') AS high_active_cnt,
                    COUNT(*) FILTER (WHERE status <> 'resolved' AND notification_status = 'notified') AS notified_active_cnt,
                    MAX(updated_at) AS last_updated
                FROM sync_ys_anomalies
                """
            )
        )
    ).mappings().one()

    total_cnt = int(kpi_row["total_cnt"] or 0)
    open_cnt = int(kpi_row["open_cnt"] or 0)
    in_prog_cnt = int(kpi_row["in_progress_cnt"] or 0)
    resolved_cnt = int(kpi_row["resolved_cnt"] or 0)
    active_cnt = open_cnt + in_prog_cnt
    res_rate = round((resolved_cnt / total_cnt) * 100.0, 1) if total_cnt > 0 else 100.0
    notified_active = int(kpi_row["notified_active_cnt"] or 0)
    notify_rate = round((notified_active / active_cnt) * 100.0, 1) if active_cnt > 0 else 100.0

    role_rows = (
        await db.execute(
            text(
                """
                SELECT
                    owner_role,
                    COUNT(*) AS total,
                    COUNT(*) FILTER (WHERE status = 'open') AS open_cnt,
                    COUNT(*) FILTER (WHERE status = 'in_progress') AS in_progress_cnt,
                    COUNT(*) FILTER (WHERE status = 'resolved') AS resolved_cnt,
                    COUNT(*) FILTER (WHERE status <> 'resolved' AND notification_status = 'notified') AS notified_cnt
                FROM sync_ys_anomalies
                GROUP BY owner_role
                ORDER BY (COUNT(*) FILTER (WHERE status <> 'resolved')) DESC, total DESC
                """
            )
        )
    ).mappings().all()
    by_role = []
    for r in role_rows:
        rk = str(r["owner_role"] or "admin")
        tot = int(r["total"] or 0)
        res_c = int(r["resolved_cnt"] or 0)
        by_role.append(
            {
                "owner_role": rk,
                "role_label": ROLE_LABELS.get(rk, rk),
                "total": tot,
                "open": int(r["open_cnt"] or 0),
                "in_progress": int(r["in_progress_cnt"] or 0),
                "resolved": res_c,
                "notified": int(r["notified_cnt"] or 0),
                "resolution_rate_pct": round((res_c / tot) * 100.0, 1) if tot > 0 else 100.0,
            }
        )

    rule_rows = (
        await db.execute(
            text(
                """
                SELECT
                    rule_code,
                    COUNT(*) AS total,
                    COUNT(*) FILTER (WHERE status = 'open') AS open_cnt,
                    COUNT(*) FILTER (WHERE status = 'in_progress') AS in_progress_cnt,
                    COUNT(*) FILTER (WHERE status = 'resolved') AS resolved_cnt
                FROM sync_ys_anomalies
                GROUP BY rule_code
                ORDER BY (COUNT(*) FILTER (WHERE status <> 'resolved')) DESC, total DESC
                """
            )
        )
    ).mappings().all()
    by_rule = []
    for r in rule_rows:
        rc = str(r["rule_code"])
        meta = RULE_META.get(rc, {})
        tot = int(r["total"] or 0)
        res_c = int(r["resolved_cnt"] or 0)
        by_rule.append(
            {
                "rule_code": rc,
                "rule_label": str(meta.get("label") or rc),
                "severity": str(meta.get("severity") or "medium"),
                "owner_role": str(meta.get("owner_role") or "admin"),
                "repair_guide": str(meta.get("repair_guide") or "请在源头用友 ERP 核查修正对应单据。"),
                "raw_export_supported": bool(meta.get("raw_export", False)),
                "total": tot,
                "open": int(r["open_cnt"] or 0),
                "in_progress": int(r["in_progress_cnt"] or 0),
                "resolved": res_c,
                "resolution_rate_pct": round((res_c / tot) * 100.0, 1) if tot > 0 else 100.0,
            }
        )

    owner_rows = (
        await db.execute(
            text(
                """
                SELECT
                    COALESCE(NULLIF(TRIM(assignee_user_name), ''), NULLIF(TRIM(owner_name), ''), '未指派责任人') AS person,
                    MAX(owner_role) AS owner_role,
                    COUNT(*) AS total,
                    COUNT(*) FILTER (WHERE status = 'open') AS open_cnt,
                    COUNT(*) FILTER (WHERE status = 'in_progress') AS in_progress_cnt,
                    COUNT(*) FILTER (WHERE status = 'resolved') AS resolved_cnt
                FROM sync_ys_anomalies
                GROUP BY person
                ORDER BY (COUNT(*) FILTER (WHERE status <> 'resolved')) DESC, total DESC
                LIMIT 30
                """
            )
        )
    ).mappings().all()
    by_owner = []
    for r in owner_rows:
        tot = int(r["total"] or 0)
        res_c = int(r["resolved_cnt"] or 0)
        rk = str(r["owner_role"] or "admin")
        by_owner.append(
            {
                "owner_name": str(r["person"]),
                "owner_role": rk,
                "role_label": ROLE_LABELS.get(rk, rk),
                "total": tot,
                "open": int(r["open_cnt"] or 0),
                "in_progress": int(r["in_progress_cnt"] or 0),
                "resolved": res_c,
                "resolution_rate_pct": round((res_c / tot) * 100.0, 1) if tot > 0 else 100.0,
            }
        )

    # 联动读取最新一次 MRP/BOM 数据门禁巡检摘要
    mrp_gate: dict[str, Any] | None = None
    try:
        mrp_row = (
            await db.execute(
                text(
                    """
                    SELECT id, run_no, status, finished_at, total_issues, critical_count, warning_count, summary_json
                    FROM mrp_audit_runs
                    WHERE status = 'SUCCESS'
                    ORDER BY started_at DESC
                    LIMIT 1
                    """
                )
            )
        ).mappings().first()
        if mrp_row:
            import json as _json

            sj = (
                mrp_row["summary_json"]
                if isinstance(mrp_row["summary_json"], dict)
                else _json.loads(str(mrp_row["summary_json"] or "{}"))
            )
            mb = sj.get("missing_bom") or {}
            cm = sj.get("code_mismatch") or {}
            mrp_gate = {
                "run_id": str(mrp_row["id"]),
                "run_no": str(mrp_row["run_no"]),
                "finished_at": _iso(mrp_row["finished_at"]),
                "total_issues": int(mrp_row["total_issues"] or 0),
                "critical_count": int(mrp_row["critical_count"] or 0),
                "missing_bom_count": int(mb.get("count") or 0),
                "code_mismatch_count": int(cm.get("count") or 0),
                "by_department": mb.get("by_department") or {},
                "by_owner": mb.get("by_owner") or {},
            }
    except Exception:  # noqa: BLE001
        mrp_gate = None

    return {
        "kpis": {
            "total_count": total_cnt,
            "open_count": open_cnt,
            "in_progress_count": in_prog_cnt,
            "resolved_count": resolved_cnt,
            "active_count": active_cnt,
            "high_active_count": int(kpi_row["high_active_cnt"] or 0),
            "notified_active_count": notified_active,
            "resolution_rate_pct": res_rate,
            "notify_coverage_pct": notify_rate,
            "last_updated_at": _iso(kpi_row["last_updated"]),
        },
        "by_role": by_role,
        "by_rule": by_rule,
        "by_owner": by_owner,
        "mrp_gate": mrp_gate,
    }


async def update_single_anomaly(
    db: AsyncSession,
    anomaly_id: str,
    *,
    next_status: str | None = None,
    owner_role: str | None = None,
    assignee_user_name: str | None = None,
    mark_notified: bool | None = None,
) -> SyncAnomalyItem:
    now = utc_now_naive()
    updates = ["updated_at = :now"]
    params: dict[str, Any] = {"id": anomaly_id, "now": now}
    if next_status in ("open", "in_progress", "resolved"):
        updates.append("status = :next_status")
        params["next_status"] = next_status
    if owner_role and owner_role.strip():
        updates.append("owner_role = :owner_role")
        params["owner_role"] = owner_role.strip()[:32]
    if assignee_user_name is not None:
        clean_nm = assignee_user_name.strip()[:128] or None
        updates.append("assignee_user_name = :assignee_user_name")
        params["assignee_user_name"] = clean_nm
    if mark_notified is True:
        updates.append("notification_status = 'notified'")
        updates.append("notified_at = :now")
        if next_status is None:
            updates.append(
                "status = CASE WHEN status = 'open' THEN 'in_progress' ELSE status END"
            )

    row = (
        await db.execute(
            text(
                f"UPDATE sync_ys_anomalies SET {', '.join(updates)} WHERE id = :id RETURNING *"
            ),
            params,
        )
    ).mappings().first()
    if not row:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=f"未找到异常记录: {anomaly_id}",
        )
    await db.commit()
    return map_anomaly_row(row)


async def batch_update_anomalies(
    db: AsyncSession,
    *,
    ids: list[str] | None = None,
    owner_role: str | None = None,
    rule_code: str | None = None,
    owner_name: str | None = None,
    next_status: str | None = None,
    assignee_user_name: str | None = None,
    mark_notified: bool = False,
) -> dict[str, Any]:
    now = utc_now_naive()
    where_clauses: list[str] = []
    params: dict[str, Any] = {"now": now}
    if ids:
        where_clauses.append("id = ANY(:ids)")
        params["ids"] = ids
    else:
        where_clauses.append("status <> 'resolved'")
        if owner_role and owner_role != "all":
            where_clauses.append("owner_role = :filter_role")
            params["filter_role"] = owner_role
        if rule_code and rule_code != "all":
            where_clauses.append("rule_code = :filter_rule")
            params["filter_rule"] = rule_code
        if owner_name and owner_name.strip():
            where_clauses.append(
                "(COALESCE(assignee_user_name, '') = :filter_owner OR COALESCE(owner_name, '') = :filter_owner)"
            )
            params["filter_owner"] = owner_name.strip()

    updates = ["updated_at = :now"]
    if next_status in ("open", "in_progress", "resolved"):
        updates.append("status = :next_status")
        params["next_status"] = next_status
    if assignee_user_name is not None and assignee_user_name.strip():
        updates.append("assignee_user_name = :assignee_nm")
        params["assignee_nm"] = assignee_user_name.strip()[:128]
    if mark_notified:
        updates.append("notification_status = 'notified'")
        updates.append("notified_at = :now")
        if next_status is None:
            updates.append(
                "status = CASE WHEN status = 'open' THEN 'in_progress' ELSE status END"
            )

    res = await db.execute(
        text(
            f"UPDATE sync_ys_anomalies SET {', '.join(updates)} WHERE {' AND '.join(where_clauses)}"
        ),
        params,
    )
    affected = int(res.rowcount or 0)
    await db.commit()
    return {
        "updated_count": affected,
        "updated_at": now.isoformat(),
        "message": f"已批量更新 {affected} 条异常整改记录状态。",
    }


async def generate_dispatch_notice(
    db: AsyncSession,
    *,
    owner_role: str | None = None,
    owner_name: str | None = None,
    rule_code: str | None = None,
) -> dict[str, Any]:
    """生成可直接复制发钉钉/企业微信/邮件的分部门、分责任人整改催办清单。"""
    clauses = ["status <> 'resolved'"]
    params: dict[str, Any] = {}
    if owner_role and owner_role != "all":
        clauses.append("owner_role = :owner_role")
        params["owner_role"] = owner_role
    if rule_code and rule_code != "all":
        clauses.append("rule_code = :rule_code")
        params["rule_code"] = rule_code
    if owner_name and owner_name.strip():
        clauses.append(
            "(COALESCE(assignee_user_name, '') ILIKE :kw OR COALESCE(owner_name, '') ILIKE :kw)"
        )
        params["kw"] = f"%{owner_name.strip()}%"

    rows = (
        await db.execute(
            text(
                f"""
                SELECT id, rule_code, severity, unit_title, doc_code, project_code,
                       title, detail, upstream_impact, owner_role, owner_name, assignee_user_name, status
                FROM sync_ys_anomalies
                WHERE {' AND '.join(clauses)}
                ORDER BY
                    CASE severity WHEN 'high' THEN 0 WHEN 'medium' THEN 1 ELSE 2 END,
                    owner_role ASC,
                    detected_at DESC
                """
            ),
            params,
        )
    ).mappings().all()

    by_dept: dict[str, list[dict[str, Any]]] = defaultdict(list)
    matched_ids: list[str] = []
    for r in rows:
        matched_ids.append(str(r["id"]))
        rk = str(r["owner_role"] or "admin")
        by_dept[rk].append(dict(r))

    today_str = datetime.now().strftime("%Y-%m-%d")
    lines: list[str] = [
        f"【企业数智平台 · 用友 ERP 业财数据异常整改通知单】（{today_str}）",
        f"当前筛选范围共有 {len(rows)} 项待闭环数据异常，请各责任部门/经办人对照下方清单及导出的 CSV 明细表在用友 YonSuite 源头尽快修正（修正后系统同步将自动核销闭环）：",
        "",
    ]
    for rk, items in by_dept.items():
        dept_title = ROLE_LABELS.get(rk, rk)
        high_c = sum(1 for x in items if x["severity"] == "high")
        lines.append("━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━")
        lines.append(f"▶ {dept_title}：共 {len(items)} 项待整改（其中高危 {high_c} 项）")
        # 按责任人聚合展示前 15 条核心待办，超出的提示见附件 CSV
        for idx, it in enumerate(items[:15], start=1):
            person = it.get("assignee_user_name") or it.get("owner_name") or "待认领"
            st_tag = "整改中" if it["status"] == "in_progress" else "待修复"
            lines.append(f"  {idx}. [{st_tag}] 责任人：{person}｜{it['title']}")
            lines.append(f"     ↳ 修复要求：{it['upstream_impact']}")
        if len(items) > 15:
            lines.append(f"  … 其余 {len(items) - 15} 项明细请查阅随附导出的《待整改问题单据明细.csv》。")
        lines.append("")

    lines.append("【闭环反馈】源头在用友修改/记账完成后，平台夜间自动同步（或管理员点击「重新扫描复核」）将自动验证并更新部门修复闭环率。")

    return {
        "matched_count": len(rows),
        "matched_ids": matched_ids,
        "notice_text": "\n".join(lines),
    }


async def stream_anomalies_ledger_csv(
    db: AsyncSession,
    *,
    status_filter: str | None = None,
    severity: str | None = None,
    owner_role: str | None = None,
    rule_code: str | None = None,
    owner_name: str | None = None,
    unit_key: str | None = None,
    search: str | None = None,
) -> AsyncGenerator[bytes, None]:
    """按筛选条件导出异常管理台账 CSV（UTF-8 BOM，可直接发部门主管跟踪进展）。"""
    clauses = ["1=1"]
    params: dict[str, Any] = {}
    if status_filter and status_filter != "all":
        clauses.append("status = :status_filter")
        params["status_filter"] = status_filter
    if severity and severity != "all":
        clauses.append("severity = :severity")
        params["severity"] = severity
    if owner_role and owner_role != "all":
        clauses.append("owner_role = :owner_role")
        params["owner_role"] = owner_role
    if rule_code and rule_code != "all":
        clauses.append("rule_code = :rule_code")
        params["rule_code"] = rule_code
    if owner_name and owner_name.strip():
        clauses.append(
            "(COALESCE(assignee_user_name, '') ILIKE :owner_kw OR COALESCE(owner_name, '') ILIKE :owner_kw)"
        )
        params["owner_kw"] = f"%{owner_name.strip()}%"
    if unit_key and unit_key != "all":
        clauses.append("unit_key = :unit_key")
        params["unit_key"] = unit_key
    if search and search.strip():
        clauses.append(
            "(title ILIKE :kw OR detail ILIKE :kw OR COALESCE(doc_code, '') ILIKE :kw OR COALESCE(project_code, '') ILIKE :kw)"
        )
        params["kw"] = f"%{search.strip()}%"

    header_buf = io.StringIO()
    header_buf.write("\ufeff")
    csv.writer(header_buf).writerow(
        [
            "整改状态",
            "严重级别",
            "责任部门",
            "具体责任人/经办人",
            "派单状态",
            "异常规则",
            "用友单据模块",
            "代表单据号",
            "关联项目号",
            "异常标题",
            "问题详情与抽样",
            "用友源头具体修复步骤",
            "对下游财务/经营报表影响",
            "首次发现时间",
            "最近复核时间",
        ]
    )
    yield header_buf.getvalue().encode("utf-8")

    rows = (
        await db.execute(
            text(
                f"""
                SELECT * FROM sync_ys_anomalies
                WHERE {' AND '.join(clauses)}
                ORDER BY
                    CASE status WHEN 'open' THEN 0 WHEN 'in_progress' THEN 1 ELSE 2 END,
                    CASE severity WHEN 'high' THEN 0 WHEN 'medium' THEN 1 ELSE 2 END,
                    owner_role ASC,
                    updated_at DESC
                LIMIT 10000
                """
            ),
            params,
        )
    ).mappings().all()

    status_cn = {"open": "待修复", "in_progress": "整改跟进中", "resolved": "已修复闭环"}
    sev_cn = {"high": "高危", "medium": "中危", "low": "提示"}

    buf = io.StringIO()
    writer = csv.writer(buf)
    for r in rows:
        rk = str(r["owner_role"] or "admin")
        rc = str(r["rule_code"] or "")
        writer.writerow(
            [
                status_cn.get(str(r["status"]), str(r["status"])),
                sev_cn.get(str(r["severity"]), str(r["severity"])),
                ROLE_LABELS.get(rk, rk),
                r["assignee_user_name"] or r["owner_name"] or "待认领",
                "已派单通知" if r["notification_status"] == "notified" else "未派单",
                RULE_META.get(rc, {}).get("label", rc),
                r["unit_title"],
                r["doc_code"] or "",
                r["project_code"] or "",
                r["title"],
                r["detail"],
                r["upstream_impact"],
                r["downstream_impact"],
                _iso(r["detected_at"]) or "",
                _iso(r["updated_at"]) or "",
            ]
        )
    yield buf.getvalue().encode("utf-8")


async def stream_raw_problem_docs_csv(
    db: AsyncSession,
    *,
    rule_code: str = "all",
    owner_name: str | None = None,
    unit_key: str | None = None,
) -> AsyncGenerator[bytes, None]:
    """穿透导出底层每一张需要业务/财务人员在用友 ERP 中修改的原始问题单据明细 CSV（UTF-8 BOM）。"""
    header_buf = io.StringIO()
    header_buf.write("\ufeff")
    csv.writer(header_buf).writerow(
        [
            "异常类别",
            "责任部门",
            "用友经办/制单人",
            "用友单据模块",
            "用友单据编号",
            "单据日期/期间",
            "当前项目编码",
            "往来客户/供应商",
            "物料编码",
            "物料名称",
            "数量",
            "当前本币金额(CNY)",
            "问题诊断说明",
            "用友端具体修复操作",
        ]
    )
    yield header_buf.getvalue().encode("utf-8")

    owner_kw = f"%{owner_name.strip()}%" if (owner_name and owner_name.strip()) else None

    async def _emit_rows(rows_iter: list[list[Any]]) -> bytes:
        b = io.StringIO()
        w = csv.writer(b)
        w.writerows(rows_iter)
        return b.getvalue().encode("utf-8")

    # 1. 未记账零成本材料出库单明细
    if rule_code in ("all", "unposted_inventory_cost") and (
        not unit_key or unit_key in ("all", "scm_material_out")
    ):
        q1 = """
            SELECT doc_code, SUBSTRING(COALESCE(doc_date, ''), 1, 10) AS dt,
                   project_code, org_name, owner_name, material_code, material_name, qty, amount
            FROM sync_ys_records
            WHERE unit_key = 'scm_material_out' AND is_mock = false
              AND COALESCE(status, '') <> 'DELETED' AND COALESCE(sync_status, 'active') = 'active'
              AND COALESCE(qty, 0) > 0 AND ABS(COALESCE(amount, 0)) < 0.000001
        """
        p1: dict[str, Any] = {}
        if owner_kw:
            q1 += " AND COALESCE(owner_name, '') ILIKE :okw"
            p1["okw"] = owner_kw
        q1 += " ORDER BY doc_date DESC NULLS LAST, doc_code DESC LIMIT 20000"
        r1 = (await db.execute(text(q1), p1)).mappings().all()
        if r1:
            yield await _emit_rows(
                [
                    [
                        "材料出库未做存货记账",
                        "财务部（存货核算）",
                        x["owner_name"] or "存货会计",
                        "材料出库单",
                        x["doc_code"] or "",
                        x["dt"] or "",
                        x["project_code"] or "",
                        x["org_name"] or "",
                        x["material_code"] or "",
                        x["material_name"] or "",
                        x["qty"] or 0,
                        x["amount"] or 0,
                        "已实物出库(数量>0)但本币成本为 0 元",
                        RULE_META["unposted_inventory_cost"]["repair_guide"],
                    ]
                    for x in r1
                ]
            )

    # 2. 应收异常远期账期明细
    if rule_code in ("all", "abnormal_ar_due_date") and (
        not unit_key or unit_key in ("all", "fin_ar_event")
    ):
        q2 = """
            SELECT ar_doc_code, order_no, due_date, project_code, customer_name, sales_person, unpaid_amt
            FROM cockpit_ar_ledgers
            WHERE stage_label LIKE '%异常远期%'
        """
        p2: dict[str, Any] = {}
        if owner_kw:
            q2 += " AND COALESCE(sales_person, '') ILIKE :okw"
            p2["okw"] = owner_kw
        r2 = (await db.execute(text(q2), p2)).mappings().all()
        if r2:
            yield await _emit_rows(
                [
                    [
                        "应收单到期日远期异常",
                        "财务部 / 营销中心",
                        x["sales_person"] or "应收会计",
                        "应收事项/销售发票",
                        x["ar_doc_code"],
                        x["due_date"],
                        x["project_code"] or "",
                        x["customer_name"],
                        "",
                        f"关联订单:{x['order_no'] or '—'}",
                        1,
                        x["unpaid_amt"] or 0,
                        f"到期日误填为 {x['due_date']}（超5年远期异常）",
                        RULE_META["abnormal_ar_due_date"]["repair_guide"],
                    ]
                    for x in r2
                ]
            )

    # 3. 核心工程单据缺失项目编码明细
    if rule_code in ("all", "missing_project_code"):
        target_uks = (
            [unit_key]
            if (unit_key and unit_key in _UNIT_ROLE_TITLE)
            else list(_UNIT_ROLE_TITLE.keys())
        )
        if target_uks:
            q3 = text(
                """
                SELECT unit_key, doc_code, SUBSTRING(COALESCE(doc_date, ''), 1, 10) AS dt,
                       partner_name, owner_name, material_code, material_name, qty, amount, status, raw_payload
                FROM sync_ys_records
                WHERE unit_key IN :uks AND is_mock = false
                  AND COALESCE(status, '') <> 'DELETED' AND COALESCE(sync_status, 'active') = 'active'
                  AND (project_code IS NULL OR TRIM(project_code) = '')
                ORDER BY unit_key ASC, doc_date DESC NULLS LAST
                LIMIT 20000
                """
            ).bindparams(bindparam("uks", expanding=True))
            r3 = (await db.execute(q3, {"uks": target_uks})).mappings().all()
            out3: list[list[Any]] = []
            for x in r3:
                uk = str(x["unit_key"])
                if uk == "sales_order" and str(x["status"] or "") in ("开立", "DRAFT", "OPPOSE", "SUBMIT"):
                    continue
                if owner_kw and owner_name and owner_name.strip().lower() not in str(x["owner_name"] or "").lower():
                    continue
                _, role_c, u_title = _UNIT_ROLE_TITLE.get(uk, ("sales", "sales", uk))
                out3.append(
                    [
                        "核心单据缺失项目编码",
                        ROLE_LABELS.get(role_c, role_c),
                        x["owner_name"] or "未署名经办人",
                        u_title,
                        x["doc_code"] or "",
                        x["dt"] or "",
                        "【空缺待补】",
                        x["partner_name"] or "",
                        x["material_code"] or "",
                        x["material_name"] or "",
                        x["qty"] or 0,
                        x["amount"] or 0,
                        "未挂接项目编码（非项目备件请填 FXM）",
                        RULE_META["missing_project_code"]["repair_guide"],
                    ]
                )
            if out3:
                yield await _emit_rows(out3)

    # 4. 游离未立项项目编码明细
    if rule_code in ("all", "upstream_project_unregistered"):
        q4 = """
            WITH known_prj AS (
                SELECT DISTINCT UPPER(TRIM(COALESCE(NULLIF(project_code, ''), doc_code))) AS code
                FROM sync_ys_records
                WHERE unit_key = 'master_project' AND is_mock = false
                  AND COALESCE(status, '') <> 'DELETED' AND COALESCE(sync_status, 'active') = 'active'
            )
            SELECT unit_key, doc_code, SUBSTRING(COALESCE(doc_date, ''), 1, 10) AS dt,
                   project_code, partner_name, owner_name, material_code, material_name, qty, amount
            FROM sync_ys_records
            WHERE unit_key IN ('sales_order', 'scm_purchase_order', 'scm_material_out', 'mfg_subcontract_order')
              AND is_mock = false
              AND COALESCE(status, '') <> 'DELETED' AND COALESCE(sync_status, 'active') = 'active'
              AND project_code IS NOT NULL AND TRIM(project_code) <> '' AND UPPER(TRIM(project_code)) <> 'FXM'
              AND EXISTS (SELECT 1 FROM known_prj WHERE code IS NOT NULL AND code <> '')
              AND UPPER(TRIM(project_code)) NOT IN (SELECT code FROM known_prj WHERE code IS NOT NULL)
            ORDER BY project_code ASC, unit_key ASC
            LIMIT 10000
        """
        r4 = (await db.execute(text(q4))).mappings().all()
        out4: list[list[Any]] = []
        for x in r4:
            if unit_key and unit_key not in ("all", str(x["unit_key"])):
                continue
            if owner_kw and owner_name and owner_name.strip().lower() not in str(x["owner_name"] or "").lower():
                continue
            uk = str(x["unit_key"])
            _, role_c, u_title = _UNIT_ROLE_TITLE.get(uk, ("sales", "sales", uk))
            out4.append(
                [
                    "项目号未在项目主档注册",
                    ROLE_LABELS.get(role_c, role_c),
                    x["owner_name"] or "经办人",
                    u_title,
                    x["doc_code"] or "",
                    x["dt"] or "",
                    x["project_code"] or "",
                    x["partner_name"] or "",
                    x["material_code"] or "",
                    x["material_name"] or "",
                    x["qty"] or 0,
                    x["amount"] or 0,
                    f"项目编码 {x['project_code']} 在项目主档案不存在",
                    RULE_META["upstream_project_unregistered"]["repair_guide"],
                ]
            )
        if out4:
            yield await _emit_rows(out4)

    # 5. 已确认收入无实际成本 & 6. 待补成本基准订单明细
    if rule_code in ("all", "rev_without_actual_cost", "order_missing_cost_basis"):
        conds: list[str] = []
        if rule_code in ("all", "rev_without_actual_cost"):
            conds.append(
                "(realized_excl_tax_amt > 0 AND (act_mat_cost + act_outsource_fee + act_project_direct_fee) <= 0 AND COALESCE(project_code, 'FXM') <> 'FXM')"
            )
        if rule_code in ("all", "order_missing_cost_basis"):
            conds.append("(cost_basis = 'missing')")
        q5 = f"""
            SELECT order_no, order_date, project_code, customer_name, sales_person,
                   material_code, material_name, order_qty, delivered_qty,
                   order_excl_tax_amt, realized_excl_tax_amt, cost_basis,
                   (act_mat_cost + act_outsource_fee + act_project_direct_fee) AS act_cost
            FROM cockpit_order_gross_margins
            WHERE ({' OR '.join(conds)})
        """
        p5: dict[str, Any] = {}
        if owner_kw:
            q5 += " AND COALESCE(sales_person, '') ILIKE :okw"
            p5["okw"] = owner_kw
        q5 += " ORDER BY realized_excl_tax_amt DESC, order_excl_tax_amt DESC LIMIT 10000"
        r5 = (await db.execute(text(q5), p5)).mappings().all()
        out5: list[list[Any]] = []
        for x in r5:
            is_miss_basis = str(x["cost_basis"]) == "missing"
            cat = "销售订单缺BOM与成本基准" if is_miss_basis else "已发货确认收入但实际成本为0"
            dept = "工程技术中心 / 采购控本" if is_miss_basis else "仓储物流组 / 财务部"
            guide = (
                RULE_META["order_missing_cost_basis"]["repair_guide"]
                if is_miss_basis
                else RULE_META["rev_without_actual_cost"]["repair_guide"]
            )
            diag = (
                "既无生效母件 BOM，也无结存或采购单价"
                if is_miss_basis
                else f"已交付 {x['delivered_qty']}/{x['order_qty']}（确认不含税收入 ¥{float(x['realized_excl_tax_amt'] or 0):,.2f}），实际归集成本 ¥0"
            )
            out5.append(
                [
                    cat,
                    dept,
                    x["sales_person"] or "待分配",
                    "销售订单毛利宽表",
                    x["order_no"],
                    x["order_date"],
                    x["project_code"] or "",
                    x["customer_name"] or "",
                    x["material_code"],
                    x["material_name"] or "",
                    x["order_qty"] or 0,
                    x["realized_excl_tax_amt"] or x["order_excl_tax_amt"] or 0,
                    diag,
                    guide,
                ]
            )
        if out5:
            yield await _emit_rows(out5)
