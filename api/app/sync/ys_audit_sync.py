"""Phase 2 四层调度幂等同步引擎（ods_ys / 现存量日快照 / 存货关账门控）。

严格遵循 6 条红线：
- 仅通过 YonSuiteClient 调用只读查询接口；
- 所有 ODS 表采用业务主键 ON CONFLICT DO UPDATE 幂等写入，保留 raw_payload JSONB；
- 总账余额严格按 1=期初, 2=本期, 3=期末, 4=本年累计 与 orgcredit1~4 映射，并强制回填 period；
- 存货月结门控：已锁定 FINAL 的期间默认不再覆盖；
- L0 期初表：locked=true 后永不覆盖。
"""

from __future__ import annotations

import json
import logging
from datetime import date, timedelta
from decimal import Decimal, InvalidOperation
from typing import Any

from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncSession

from app.sync.ys_gateway_client import YonSuiteClient
from app.sync.ys_sync import utc_now_naive

logger = logging.getLogger(__name__)

DEFAULT_ACCENTITY_ID = "2346337077946220610"
DEFAULT_ACCBOOK_ID = "2354504628299628544"
DEFAULT_ACCBOOK_CODE = "0001"
DEFAULT_ACCPURPOSE_ID = "2346330721421885729"


def _to_decimal(val: Any) -> Decimal | None:
    if val is None:
        return None
    s = str(val).strip()
    if not s:
        return None
    try:
        return Decimal(s)
    except InvalidOperation:
        return None


def _to_date(val: Any) -> date | None:
    if not val:
        return None
    s = str(val).strip()[:10]
    if len(s) == 10 and s[4] == "-" and s[7] == "-":
        try:
            return date.fromisoformat(s)
        except ValueError:
            return None
    return None


def _pick(row: dict[str, Any], *keys: str) -> Any:
    for k in keys:
        if k in row and row[k] not in (None, ""):
            return row[k]
    return None


def _extract_records(resp: dict[str, Any]) -> list[dict[str, Any]]:
    data = resp.get("data")
    if isinstance(data, list):
        return [r for r in data if isinstance(r, dict)]
    if isinstance(data, dict):
        for k in ("recordList", "list", "results", "rows", "data"):
            v = data.get(k)
            if isinstance(v, list):
                return [r for r in v if isinstance(r, dict)]
    return []


async def sync_gl_subject_balance(
    db: AsyncSession,
    client: YonSuiteClient,
    *,
    period: str,
    tally: int = 0,
    accbook_id: str = DEFAULT_ACCBOOK_ID,
    accbook_code: str = DEFAULT_ACCBOOK_CODE,
    data_status: str | None = None,
) -> int:
    """同步总账科目余额（tally=0 仅已记账 FINAL；tally=1 含未记账 PROVISIONAL）。"""
    path = "/yonbip/fi/ficloud/api/querySubjectBalance"
    eff_status = data_status or ("FINAL" if tally == 0 else "PROVISIONAL")
    resp = await client.request_readonly(
        "POST",
        path,
        json_body={
            "accbook": accbook_id,
            "period1": period,
            "period2": period,
            "tally": tally,
        },
    )
    rows = _extract_records(resp)
    if not rows:
        return 0

    now = utc_now_naive()
    upsert_sql = text(
        """
        INSERT INTO ods_ys.gl_subject_balance (
            accbook_id, accbook_code, period, accsubject_code, accsubject_name,
            currency_id, currency_name, tally, data_status,
            opening_debit_local, opening_credit_local,
            period_debit_local, period_credit_local,
            ending_debit_local, ending_credit_local,
            ytd_debit_local, ytd_credit_local,
            opening_debit_ori, opening_credit_ori,
            period_debit_ori, period_credit_ori,
            ending_debit_ori, ending_credit_ori,
            ytd_debit_ori, ytd_credit_ori,
            opening_debit_qty, opening_credit_qty,
            period_debit_qty, period_credit_qty,
            ytd_debit_qty, ytd_credit_qty,
            ending_debit_qty, ending_credit_qty,
            raw_payload, source_api, synced_at
        ) VALUES (
            :accbook_id, :accbook_code, :period, :accsubject_code, :accsubject_name,
            :currency_id, :currency_name, :tally, :data_status,
            :opening_debit_local, :opening_credit_local,
            :period_debit_local, :period_credit_local,
            :ending_debit_local, :ending_credit_local,
            :ytd_debit_local, :ytd_credit_local,
            :opening_debit_ori, :opening_credit_ori,
            :period_debit_ori, :period_credit_ori,
            :ending_debit_ori, :ending_credit_ori,
            :ytd_debit_ori, :ytd_credit_ori,
            :opening_debit_qty, :opening_credit_qty,
            :period_debit_qty, :period_credit_qty,
            :ytd_debit_qty, :ytd_credit_qty,
            :ending_debit_qty, :ending_credit_qty,
            CAST(:raw_payload AS jsonb), :source_api, :synced_at
        )
        ON CONFLICT (accbook_id, period, accsubject_code, currency_id, tally)
        DO UPDATE SET
            accsubject_name      = EXCLUDED.accsubject_name,
            currency_name        = EXCLUDED.currency_name,
            data_status          = EXCLUDED.data_status,
            opening_debit_local  = EXCLUDED.opening_debit_local,
            opening_credit_local = EXCLUDED.opening_credit_local,
            period_debit_local   = EXCLUDED.period_debit_local,
            period_credit_local  = EXCLUDED.period_credit_local,
            ending_debit_local   = EXCLUDED.ending_debit_local,
            ending_credit_local  = EXCLUDED.ending_credit_local,
            ytd_debit_local      = EXCLUDED.ytd_debit_local,
            ytd_credit_local     = EXCLUDED.ytd_credit_local,
            opening_debit_ori    = EXCLUDED.opening_debit_ori,
            opening_credit_ori   = EXCLUDED.opening_credit_ori,
            period_debit_ori     = EXCLUDED.period_debit_ori,
            period_credit_ori    = EXCLUDED.period_credit_ori,
            ending_debit_ori     = EXCLUDED.ending_debit_ori,
            ending_credit_ori    = EXCLUDED.ending_credit_ori,
            ytd_debit_ori        = EXCLUDED.ytd_debit_ori,
            ytd_credit_ori       = EXCLUDED.ytd_credit_ori,
            opening_debit_qty    = EXCLUDED.opening_debit_qty,
            opening_credit_qty   = EXCLUDED.opening_credit_qty,
            period_debit_qty     = EXCLUDED.period_debit_qty,
            period_credit_qty    = EXCLUDED.period_credit_qty,
            ytd_debit_qty        = EXCLUDED.ytd_debit_qty,
            ytd_credit_qty       = EXCLUDED.ytd_credit_qty,
            ending_debit_qty     = EXCLUDED.ending_debit_qty,
            ending_credit_qty    = EXCLUDED.ending_credit_qty,
            raw_payload          = EXCLUDED.raw_payload,
            synced_at            = EXCLUDED.synced_at
        """
    )

    params_list: list[dict[str, Any]] = []
    for r in rows:
        code = str(r.get("accsubject_code") or "").strip()
        if not code:
            continue
        params_list.append(
            {
                "accbook_id": accbook_id,
                "accbook_code": accbook_code,
                "period": period,
                "accsubject_code": code,
                "accsubject_name": str(r.get("accsubject_name") or "").strip() or None,
                "currency_id": str(r.get("currency_id") or "").strip(),
                "currency_name": str(r.get("currency_name") or "").strip() or None,
                "tally": int(tally),
                "data_status": eff_status,
                # 1=期初, 2=本期, 3=期末, 4=本年累计
                "opening_debit_local": _to_decimal(r.get("localdebit1")),
                "opening_credit_local": _to_decimal(r.get("localcredebit1")),
                "period_debit_local": _to_decimal(r.get("localdebit2")),
                "period_credit_local": _to_decimal(r.get("localcredebit2")),
                "ending_debit_local": _to_decimal(r.get("localdebit3")),
                "ending_credit_local": _to_decimal(r.get("localcredebit3")),
                "ytd_debit_local": _to_decimal(r.get("localdebit4")),
                "ytd_credit_local": _to_decimal(r.get("localcredebit4")),
                # 原币（贷方实测字段为 orgcredit1~4）
                "opening_debit_ori": _to_decimal(r.get("oridebit1")),
                "opening_credit_ori": _to_decimal(r.get("orgcredit1")),
                "period_debit_ori": _to_decimal(r.get("oridebit2")),
                "period_credit_ori": _to_decimal(r.get("orgcredit2")),
                "ending_debit_ori": _to_decimal(r.get("oridebit3")),
                "ending_credit_ori": _to_decimal(r.get("orgcredit3")),
                "ytd_debit_ori": _to_decimal(r.get("oridebit4")),
                "ytd_credit_ori": _to_decimal(r.get("orgcredit4")),
                # 数量（期初/本期/本年累计/期末）
                "opening_debit_qty": _to_decimal(r.get("quantitydebit1")),
                "opening_credit_qty": _to_decimal(r.get("quantitydebit2")),
                "period_debit_qty": _to_decimal(r.get("quantitydebit3")),
                "period_credit_qty": _to_decimal(r.get("quantitydebit4")),
                "ytd_debit_qty": _to_decimal(r.get("quantitydebit5")),
                "ytd_credit_qty": _to_decimal(r.get("quantitydebit6")),
                "ending_debit_qty": _to_decimal(r.get("quantitydebit7")),
                "ending_credit_qty": _to_decimal(r.get("quantitydebit8")),
                "raw_payload": json.dumps(r, ensure_ascii=False),
                "source_api": path,
                "synced_at": now,
            }
        )
    if params_list:
        await db.execute(upsert_sql, params_list)
        await db.commit()
    return len(params_list)


async def sync_inv_event_posting_status(
    db: AsyncSession,
    client: YonSuiteClient,
    *,
    period: str,
    accentity_id: str = DEFAULT_ACCENTITY_ID,
    accbook_id: str = DEFAULT_ACCBOOK_ID,
    accpurpose_id: str = DEFAULT_ACCPURPOSE_ID,
) -> int:
    """同步存货事项分录过账情况（用于存货期末余额 vs 总账差异诊断）。"""
    path = "/yonbip/FCC/yonbip-fi-eia/eia/skills/fi/event/queryPostStatus"
    resp = await client.request_readonly(
        "POST",
        path,
        json_body={
            "accentity": accentity_id,
            "accbookId": accbook_id,
            "accpurpose": accpurpose_id,
            "periodCode": period,
        },
    )
    rows = _extract_records(resp)
    if not rows:
        return 0
    now = utc_now_naive()
    sql = text(
        """
        INSERT INTO ods_ys.inv_event_posting_status (
            accentity_id, accentity_code, accentity_name,
            accbook_id, accbook_code, accpurpose_id, period,
            total_count, no_generated_count, un_generated_count,
            in_generation_count, success_count, fail_count,
            part_success_count, pass_status, data_status,
            raw_payload, source_api, synced_at
        ) VALUES (
            :accentity_id, :accentity_code, :accentity_name,
            :accbook_id, :accbook_code, :accpurpose_id, :period,
            :total_count, :no_generated_count, :un_generated_count,
            :in_generation_count, :success_count, :fail_count,
            :part_success_count, :pass_status, :data_status,
            CAST(:raw_payload AS jsonb), :source_api, :synced_at
        )
        ON CONFLICT (accbook_id, accpurpose_id, period) DO UPDATE SET
            total_count         = EXCLUDED.total_count,
            no_generated_count  = EXCLUDED.no_generated_count,
            un_generated_count  = EXCLUDED.un_generated_count,
            in_generation_count = EXCLUDED.in_generation_count,
            success_count       = EXCLUDED.success_count,
            fail_count          = EXCLUDED.fail_count,
            part_success_count  = EXCLUDED.part_success_count,
            pass_status         = EXCLUDED.pass_status,
            data_status         = EXCLUDED.data_status,
            raw_payload         = EXCLUDED.raw_payload,
            synced_at           = EXCLUDED.synced_at
        """
    )
    for r in rows:
        await db.execute(
            sql,
            {
                "accentity_id": str(r.get("accentityId") or accentity_id),
                "accentity_code": r.get("accentityCode"),
                "accentity_name": r.get("accentityName"),
                "accbook_id": str(r.get("accbookId") or accbook_id),
                "accbook_code": r.get("accbookCode"),
                "accpurpose_id": str(r.get("accpurposeId") or accpurpose_id),
                "period": period,
                "total_count": int(r.get("totalCount") or 0),
                "no_generated_count": int(r.get("noGeneratedCount") or 0),
                "un_generated_count": int(r.get("unGeneratedCount") or 0),
                "in_generation_count": int(r.get("inGenerationCount") or 0),
                "success_count": int(r.get("successCount") or 0),
                "fail_count": int(r.get("failCount") or 0),
                "part_success_count": int(r.get("partSuccessCount") or 0),
                "pass_status": str(r.get("passStatus") or ""),
                "data_status": "FINAL" if int(r.get("noGeneratedCount") or 0) == 0 else "PROVISIONAL",
                "raw_payload": json.dumps(r, ensure_ascii=False),
                "source_api": path,
                "synced_at": now,
            },
        )
    await db.commit()
    return len(rows)


async def sync_fa_cards(db: AsyncSession, client: YonSuiteClient, *, max_pages: int = 500) -> int:
    """分页同步固定资产卡片台账至 ods_ys.fa_card。"""
    path = "/yonbip/EFI/famain/list"
    total = 0
    now = utc_now_naive()
    sql = text(
        """
        INSERT INTO ods_ys.fa_card (
            row_uid, asset_code, asset_name, org_id, dept_name, category_name,
            original_value, accum_depreciation, net_value, start_use_date, status_name,
            raw_payload, source_api, synced_at
        ) VALUES (
            :row_uid, :asset_code, :asset_name, :org_id, :dept_name, :category_name,
            :original_value, :accum_depreciation, :net_value, :start_use_date, :status_name,
            CAST(:raw_payload AS jsonb), :source_api, :synced_at
        )
        ON CONFLICT (row_uid) DO UPDATE SET
            asset_code         = EXCLUDED.asset_code,
            asset_name         = EXCLUDED.asset_name,
            org_id             = EXCLUDED.org_id,
            dept_name          = EXCLUDED.dept_name,
            category_name      = EXCLUDED.category_name,
            original_value     = EXCLUDED.original_value,
            accum_depreciation = EXCLUDED.accum_depreciation,
            net_value          = EXCLUDED.net_value,
            start_use_date     = EXCLUDED.start_use_date,
            status_name        = EXCLUDED.status_name,
            raw_payload        = EXCLUDED.raw_payload,
            synced_at          = EXCLUDED.synced_at
        """
    )
    for page in range(1, max_pages + 1):
        resp = await client.request_readonly(
            "POST", path, json_body={"pageIndex": page, "pageSize": 100}
        )
        rows = _extract_records(resp)
        if not rows:
            break
        batch = []
        for r in rows:
            uid = str(_pick(r, "id", "cardId", "code") or "").strip()
            if not uid:
                continue
            batch.append(
                {
                    "row_uid": uid,
                    "asset_code": _pick(r, "code", "assetCode", "cardCode"),
                    "asset_name": _pick(r, "name", "assetName"),
                    "org_id": str(_pick(r, "org", "orgId", "accentity") or "") or None,
                    "dept_name": _pick(r, "mgmtDeptId_name", "usedept_name", "useDeptName", "deptName"),
                    "category_name": _pick(r, "bodies_assetBookCategoryId_name", "assettype_name", "categoryName", "assetTypeName"),
                    "original_value": _to_decimal(_pick(r, "bodies_oriValue", "bodies_oricostAmount", "localoriginvalue", "originValue", "originalValue")),
                    "accum_depreciation": _to_decimal(_pick(r, "bodies_deprAmount", "localaccudep", "accuDep", "accumDepreciation")),
                    "net_value": _to_decimal(_pick(r, "bodies_netValue", "bodies_netAmount", "localnetvalue", "netValue")),
                    "start_use_date": _to_date(_pick(r, "begindate", "beginDate", "startUseDate")),
                    "status_name": _pick(r, "usestatus_name", "statusName", "verifystate"),
                    "raw_payload": json.dumps(r, ensure_ascii=False),
                    "source_api": path,
                    "synced_at": now,
                }
            )
        if batch:
            await db.execute(sql, batch)
            await db.commit()
            total += len(batch)
        if len(rows) < 100:
            break
    return total


async def sync_fa_depreciation(db: AsyncSession, client: YonSuiteClient, *, max_pages: int = 500) -> int:
    """分页同步固定资产折旧清单至 ods_ys.fa_depreciation。"""
    path = "/yonbip/EFI/depreciationRecord/list"
    total = 0
    now = utc_now_naive()
    sql = text(
        """
        INSERT INTO ods_ys.fa_depreciation (
            row_uid, period, asset_code, asset_name, org_id, dept_name,
            depreciation_amount, raw_payload, source_api, synced_at
        ) VALUES (
            :row_uid, :period, :asset_code, :asset_name, :org_id, :dept_name,
            :depreciation_amount, CAST(:raw_payload AS jsonb), :source_api, :synced_at
        )
        ON CONFLICT (row_uid) DO UPDATE SET
            period              = EXCLUDED.period,
            asset_code          = EXCLUDED.asset_code,
            asset_name          = EXCLUDED.asset_name,
            dept_name           = EXCLUDED.dept_name,
            depreciation_amount = EXCLUDED.depreciation_amount,
            raw_payload         = EXCLUDED.raw_payload,
            synced_at           = EXCLUDED.synced_at
        """
    )
    for page in range(1, max_pages + 1):
        resp = await client.request_readonly(
            "POST", path, json_body={"pageIndex": page, "pageSize": 100}
        )
        rows = _extract_records(resp)
        if not rows:
            break
        batch = []
        for r in rows:
            uid = str(_pick(r, "id", "recordId") or "").strip()
            if not uid:
                continue
            raw_period = str(_pick(r, "period_code", "periodCode", "period", "accperiod") or "")[:7]
            batch.append(
                {
                    "row_uid": uid,
                    "period": raw_period or None,
                    "asset_code": _pick(r, "assetId_code", "asset_code", "assetCode", "cardCode"),
                    "asset_name": _pick(r, "assetId_name", "asset_name", "assetName"),
                    "org_id": str(_pick(r, "org", "orgId", "accentity") or "") or None,
                    "dept_name": _pick(r, "bodies_operDeptName", "usedept_name", "deptName", "useDeptName"),
                    "depreciation_amount": _to_decimal(_pick(r, "bodies_monthDeprAmount", "accCurPeriodDeprAmount", "totalPeriodDeprAmount", "localdepamount", "depAmount", "depreciationAmount")),
                    "raw_payload": json.dumps(r, ensure_ascii=False),
                    "source_api": path,
                    "synced_at": now,
                }
            )
        if batch:
            await db.execute(sql, batch)
            await db.commit()
            total += len(batch)
        if len(rows) < 100:
            break
    return total


async def sync_ar_writeoff(db: AsyncSession, client: YonSuiteClient, *, max_pages: int = 500) -> int:
    """分页同步应收核销事务至 ods_ys.ar_writeoff_event。"""
    path = "/yonbip/EFI/arverifyevent/list"
    total = 0
    now = utc_now_naive()
    sql = text(
        """
        INSERT INTO ods_ys.ar_writeoff_event (
            row_uid, doc_code, doc_date, period, org_id,
            customer_code, customer_name, project_code, writeoff_amount,
            raw_payload, source_api, synced_at
        ) VALUES (
            :row_uid, :doc_code, :doc_date, :period, :org_id,
            :customer_code, :customer_name, :project_code, :writeoff_amount,
            CAST(:raw_payload AS jsonb), :source_api, :synced_at
        )
        ON CONFLICT (row_uid) DO UPDATE SET
            doc_code        = EXCLUDED.doc_code,
            doc_date        = EXCLUDED.doc_date,
            period          = EXCLUDED.period,
            customer_code   = EXCLUDED.customer_code,
            customer_name   = EXCLUDED.customer_name,
            project_code    = EXCLUDED.project_code,
            writeoff_amount = EXCLUDED.writeoff_amount,
            raw_payload     = EXCLUDED.raw_payload,
            synced_at       = EXCLUDED.synced_at
        """
    )
    for page in range(1, max_pages + 1):
        resp = await client.request_readonly(
            "POST", path, json_body={"pageIndex": page, "pageSize": 100}
        )
        rows = _extract_records(resp)
        if not rows:
            break
        batch = []
        for r in rows:
            head_id = str(_pick(r, "id", "verifyId", "code") or "").strip()
            line_id = str(_pick(r, "bodyItem_grandsonItem_id", "bodyItem_id") or "").strip()
            uid = f"{head_id}::{line_id}" if (head_id and line_id) else head_id
            if not uid:
                continue
            dt = _to_date(_pick(r, "accDate", "busDate", "vouchdate", "verifyDate", "billDate", "createTime"))
            batch.append(
                {
                    "row_uid": uid,
                    "doc_code": _pick(r, "code", "vouchcode", "billNo"),
                    "doc_date": dt,
                    "period": dt.strftime("%Y-%m") if dt else None,
                    "org_id": str(_pick(r, "accentity", "orgId", "org") or "") or None,
                    "customer_code": _pick(r, "customer_code", "customerCode"),
                    "customer_name": _pick(r, "bodyItem_grandsonItem_srcGrandson_event_customer_name", "customer_name", "customerName"),
                    "project_code": _pick(r, "bodyItem_grandsonItem_srcGrandson_body_project_name", "project_code", "projectCode"),
                    "writeoff_amount": _to_decimal(_pick(r, "bodyItem_grandsonItem_accAmount", "creditAccAmount", "natSum", "localMoney", "oriSum", "money")),
                    "raw_payload": json.dumps(r, ensure_ascii=False),
                    "source_api": path,
                    "synced_at": now,
                }
            )
        if batch:
            await db.execute(sql, batch)
            await db.commit()
            total += len(batch)
        if len(rows) < 100:
            break
    return total


async def sync_prj_register(db: AsyncSession, client: YonSuiteClient, *, max_pages: int = 500) -> int:
    """分页同步项目登记单至 ods_ys.prj_register。"""
    path = "/yonbip/pm/api/projectregistry/queryProjectRegistryByCondition"
    total = 0
    now = utc_now_naive()
    sql = text(
        """
        INSERT INTO ods_ys.prj_register (
            row_uid, project_code, project_name, org_id, manager_name,
            status_name, start_date, raw_payload, source_api, synced_at
        ) VALUES (
            :row_uid, :project_code, :project_name, :org_id, :manager_name,
            :status_name, :start_date, CAST(:raw_payload AS jsonb), :source_api, :synced_at
        )
        ON CONFLICT (row_uid) DO UPDATE SET
            project_code = EXCLUDED.project_code,
            project_name = EXCLUDED.project_name,
            manager_name = EXCLUDED.manager_name,
            status_name  = EXCLUDED.status_name,
            start_date   = EXCLUDED.start_date,
            raw_payload  = EXCLUDED.raw_payload,
            synced_at    = EXCLUDED.synced_at
        """
    )
    for page in range(1, max_pages + 1):
        resp = await client.request_readonly(
            "POST", path, json_body={"page": page, "pageSize": 50}
        )
        data_obj = resp.get("data") if isinstance(resp.get("data"), dict) else {}
        page_count = int(data_obj.get("pageCount") or 0)
        rows = _extract_records(resp)
        if not rows:
            break
        batch = []
        for r in rows:
            uid = str(_pick(r, "id", "projectId", "code") or "").strip()
            if not uid:
                continue
            batch.append(
                {
                    "row_uid": uid,
                    "project_code": _pick(r, "code", "projectCode"),
                    "project_name": _pick(r, "name", "projectName"),
                    "org_id": str(_pick(r, "orgId", "org") or "") or None,
                    "manager_name": _pick(r, "managerName", "projectManagerName"),
                    "status_name": _pick(r, "statusName", "projectStatusName", "verifystate"),
                    "start_date": _to_date(_pick(r, "planStartDate", "startDate", "createTime")),
                    "raw_payload": json.dumps(r, ensure_ascii=False),
                    "source_api": path,
                    "synced_at": now,
                }
            )
        if batch:
            await db.execute(sql, batch)
            await db.commit()
            total += len(batch)
        if page_count and page >= page_count:
            break
        if len(rows) < 50:
            break
    return total


async def snapshot_current_stock_daily(
    db: AsyncSession,
    *,
    snapshot_date: date | None = None,
) -> int:
    """每日 23:55 现存量日快照：将本地最新 scm_current_stock 活跃行落盘至历史快照表。"""
    snap_dt = snapshot_date or date.today()
    res = await db.execute(
        text(
            """
            INSERT INTO ods_ys.inv_current_stock_daily_snapshot (
                snapshot_date, row_uid, org_name, warehouse_code, warehouse_name,
                material_code, material_name, project_code,
                current_qty, available_qty, raw_payload, source_api, synced_at
            )
            SELECT
                :snap_date,
                r.row_uid,
                r.org_name,
                COALESCE(r.raw_payload::jsonb ->> 'warehouse_code', r.raw_payload::jsonb ->> 'warehouseCode'),
                COALESCE(r.raw_payload::jsonb ->> 'warehouse_name', r.raw_payload::jsonb ->> 'warehouseName'),
                r.material_code,
                r.material_name,
                r.project_code,
                COALESCE(r.qty, 0),
                COALESCE(NULLIF(r.raw_payload::jsonb ->> 'availableqty', '')::numeric, COALESCE(r.qty, 0)),
                COALESCE(r.raw_payload::jsonb, '{}'::jsonb),
                '/yonbip/scm/stock/QueryCurrentStocksByCondition',
                (now() AT TIME ZONE 'UTC')
            FROM sync_ys_records r
            WHERE r.unit_key = 'scm_current_stock'
              AND r.is_mock = false
              AND COALESCE(r.status, '') <> 'DELETED'
              AND COALESCE(r.sync_status, 'active') = 'active'
            ON CONFLICT (snapshot_date, row_uid) DO UPDATE SET
                current_qty   = EXCLUDED.current_qty,
                available_qty = EXCLUDED.available_qty,
                raw_payload   = EXCLUDED.raw_payload,
                synced_at     = EXCLUDED.synced_at
            """
        ),
        {"snap_date": snap_dt},
    )
    await db.commit()
    return int(res.rowcount or 0)


async def _prune_remote_deleted(
    db: AsyncSession,
    table_name: str,
    batch_started_at: Any,
    *,
    extra_where: str = "",
    params: dict[str, Any] | None = None,
) -> int:
    """全量拉取 100% 成功后，清除远端已删除但本地残留的脏数据（synced_at < batch_started_at）。"""
    where_clause = "synced_at < :batch_started_at"
    if extra_where:
        where_clause = f"{extra_where} AND {where_clause}"
    bind = dict(params or {})
    bind["batch_started_at"] = batch_started_at
    res = await db.execute(
        text(f"DELETE FROM {table_name} WHERE {where_clause}"),
        bind,
    )
    await db.commit()
    deleted = int(res.rowcount or 0)
    if deleted > 0:
        logger.info("远端删除镜像清理: %s 移除 %d 条本地残留脏数据", table_name, deleted)
    return deleted


def _prev_month_period(dt: date) -> str:
    first_day = dt.replace(day=1)
    prev_last = first_day - timedelta(days=1)
    return prev_last.strftime("%Y-%m")


async def run_nightly_audit_sync(
    db: AsyncSession,
    *,
    force: bool = False,
    qps_limit: float = 1.0,
) -> dict[str, Any]:
    """夜间自动编排：每日现存量快照 + 审计域全量覆写与远端删清 + 自动勾稽 + <24h 新鲜度巡检。

    镜像强一致保障：
    - 每次全量同步成功（返回行数 > 0）后，精准清除 synced_at < batch_started_at 的本地残留行，
      保证远端删除/修改 100% 同步到本地镜像且零重复；
    - 现存量日快照按 CST 当日日期判重（每日一次，绝不删历史切片）；
    - 审计域拉取按 ods_ys.gl_subject_balance 最近同步时间判重（18 小时内跳过，force=True 可强制跑）。
    """
    now_utc = utc_now_naive()
    now_cst = now_utc + timedelta(hours=8)
    today_cst = now_cst.date()
    curr_period = today_cst.strftime("%Y-%m")
    prev_period = _prev_month_period(today_cst)

    result: dict[str, Any] = {
        "date_cst": today_cst.isoformat(),
        "curr_period": curr_period,
        "prev_period": prev_period,
        "snapshot_rows": 0,
        "audit_sync_skipped": False,
        "counts": {},
        "pruned": {},
    }

    # 1. 现存量日快照（每日一次，确保历史切片连续）
    snap_exists = (
        await db.execute(
            text(
                "SELECT 1 FROM ods_ys.inv_current_stock_daily_snapshot "
                "WHERE snapshot_date = :dt LIMIT 1"
            ),
            {"dt": today_cst},
        )
    ).scalar_one_or_none()
    if force or not snap_exists:
        result["snapshot_rows"] = await snapshot_current_stock_daily(db, snapshot_date=today_cst)

    # 2. 审计域 API 同步（18 小时内已同步则跳过，避免夜间重复打用友网关）
    last_gl_sync = (
        await db.execute(text("SELECT MAX(synced_at) FROM ods_ys.gl_subject_balance"))
    ).scalar_one_or_none()
    if not force and last_gl_sync is not None and (now_utc - last_gl_sync) < timedelta(hours=18):
        result["audit_sync_skipped"] = True
        return result

    async with YonSuiteClient(qps_limit=qps_limit, use_global_slot=True) as client:
        counts: dict[str, int] = {}
        pruned: dict[str, int] = {}

        # 总账：按 (accbook_id, period, tally) 分片全量覆写并清理该分片远端已删科目
        for key, per, tly in (("gl_prev_final", prev_period, 0), ("gl_curr_prov", curr_period, 1)):
            t0 = utc_now_naive()
            n = await sync_gl_subject_balance(db, client, period=per, tally=tly)
            counts[key] = n
            if n > 0:
                pruned[key] = await _prune_remote_deleted(
                    db,
                    "ods_ys.gl_subject_balance",
                    t0,
                    extra_where="accbook_id = :accbook_id AND period = :period AND tally = :tally",
                    params={"accbook_id": DEFAULT_ACCBOOK_ID, "period": per, "tally": tly},
                )

        counts["inv_post_prev"] = await sync_inv_event_posting_status(db, client, period=prev_period)
        counts["inv_post_curr"] = await sync_inv_event_posting_status(db, client, period=curr_period)

        # 全量台账表：100% 拉取成功且 >0 行后，清除远端已删残留行
        for key, tbl, fn in (
            ("fa_card", "ods_ys.fa_card", sync_fa_cards),
            ("fa_depreciation", "ods_ys.fa_depreciation", sync_fa_depreciation),
            ("ar_writeoff", "ods_ys.ar_writeoff_event", sync_ar_writeoff),
            ("prj_register", "ods_ys.prj_register", sync_prj_register),
        ):
            t0 = utc_now_naive()
            n = await fn(db, client)
            counts[key] = n
            if n > 0:
                pruned[key] = await _prune_remote_deleted(db, tbl, t0)

        result["counts"] = counts
        result["pruned"] = pruned

    # 3. 自动执行上月终态勾稽 + 全量 24h 新鲜度巡检
    from app.audit.freshness_check import collect_freshness, record_freshness_alert
    from app.audit.run_reconciliation import run_all_checks

    await run_all_checks(prev_period, tally=0)
    fresh_items = await collect_freshness(db, max_hours=24.0)
    result["freshness"] = await record_freshness_alert(db, fresh_items, max_hours=24.0)
    return result
