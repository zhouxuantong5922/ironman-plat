import asyncio
import csv
import io
import json
import math
import re
import time
import uuid
from collections import defaultdict
from collections.abc import AsyncGenerator
from datetime import UTC, date, datetime, timedelta
from typing import Any

from fastapi import HTTPException, status
from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncSession

from app.schemas.receivables import (
    AgingBucketKey,
    ReceivablesActionCreateData,
    ReceivablesActionCreateRequest,
    ReceivablesActionItem,
    ReceivablesAgingBucket,
    ReceivablesChannelTemplate,
    ReceivablesFilterOptions,
    ReceivablesFlagsUpdateData,
    ReceivablesFlagsUpdateRequest,
    ReceivablesGroupBucket,
    ReceivablesKpis,
    ReceivablesLedgerDetailData,
    ReceivablesLedgerItem,
    ReceivablesOverviewData,
    ReceivablesPageMeta,
    ReceivablesRefreshData,
    ReceivablesRemindTemplateData,
    ReceivablesTopCustomer,
    SortByField,
    SortOrder,
)

_AR_REFRESH_LOCK = asyncio.Lock()
_DATE_YMD_RE = re.compile(r"^\d{4}-\d{2}-\d{2}")
_DYN_OVERDUE_SQL = (
    "(CASE WHEN due_date ~ '^\\d{4}-\\d{2}-\\d{2}' "
    "THEN (CURRENT_DATE - CAST(SUBSTRING(due_date, 1, 10) AS date)) "
    "ELSE COALESCE(overdue_days, 0) END)"
)

RISK_POOL_LABELS: dict[str, str] = {
    "overdue_high": "高危逾期 (>90天)",
    "overdue_mid": "中度逾期 (31-90天)",
    "overdue_mild": "轻度逾期 (1-30天)",
    "upcoming": "临期应收",
    "unbilled": "未开票/待结算",
}

AGING_BUCKET_ORDER: list[tuple[AgingBucketKey, str]] = [
    ("not_due", "未逾期 (≤0天)"),
    ("1_30", "逾期 1-30 天"),
    ("31_90", "逾期 31-90 天"),
    ("91_180", "逾期 91-180 天"),
    ("over_180", "逾期 180 天以上"),
]

_SORT_COLUMN_MAP: dict[SortByField, str] = {
    "unpaid_amt": "unpaid_amt",
    "overdue_days": _DYN_OVERDUE_SQL,
    "due_date": "due_date",
    "remind_count": "remind_count",
}


def _utc_now_naive() -> datetime:
    """PG timestamp without time zone 统一写入无时区 UTC datetime。"""
    return datetime.now(UTC).replace(tzinfo=None)


def _iso(val: Any) -> str | None:
    if val is None:
        return None
    if isinstance(val, datetime):
        return val.isoformat()
    return str(val)


def _round2(val: Any) -> float:
    return round(float(val or 0.0), 2)


def _compute_live_overdue(due_date_raw: Any, fallback_days: Any) -> int:
    s = str(due_date_raw or "").strip()[:10]
    if _DATE_YMD_RE.match(s):
        try:
            d = date.fromisoformat(s)
            return (date.today() - d).days
        except ValueError:
            pass
    return int(fallback_days or 0)


def _map_ledger(r: Any) -> ReceivablesLedgerItem:
    live_overdue = _compute_live_overdue(r["due_date"], r["overdue_days"])
    return ReceivablesLedgerItem(
        id=str(r["id"]),
        ar_doc_code=str(r["ar_doc_code"]),
        order_no=r["order_no"],
        invoice_no=r["invoice_no"],
        project_code=r["project_code"],
        project_name=r["project_name"],
        customer_code=r["customer_code"],
        customer_name=str(r["customer_name"]),
        customer_contact=r["customer_contact"],
        customer_phone=r["customer_phone"],
        customer_email=r["customer_email"],
        sales_dept=r["sales_dept"],
        sales_person=r["sales_person"],
        assignee_user_id=r["assignee_user_id"],
        stage_label=r["stage_label"],
        due_date=str(r["due_date"]),
        overdue_days=live_overdue,
        contract_amt=_round2(r["contract_amt"]),
        invoiced_amt=_round2(r["invoiced_amt"]),
        received_amt=_round2(r["received_amt"]),
        unpaid_amt=_round2(r["unpaid_amt"]),
        risk_pool=str(r["risk_pool"]),
        is_warranty=bool(r["is_warranty"]),
        is_disputed=bool(r["is_disputed"]),
        promised_date=r["promised_date"],
        remind_count=int(r["remind_count"] or 0),
        last_reminded_at=_iso(r["last_reminded_at"]),
        updated_at=_iso(r["updated_at"]) or "",
    )


def _map_action(r: Any) -> ReceivablesActionItem:
    return ReceivablesActionItem(
        id=str(r["id"]),
        ledger_id=str(r["ledger_id"]),
        ar_doc_code=str(r["ar_doc_code"]),
        action_type=str(r["action_type"]),
        promised_date=r["promised_date"],
        note=r["note"],
        operator_id=r["operator_id"],
        operator_name=r["operator_name"],
        created_at=_iso(r["created_at"]) or "",
    )


def _build_ledger_where(
    *,
    keyword: str | None = None,
    sales_dept: str | None = None,
    sales_person: str | None = None,
    risk_pool: str | None = None,
    stage_label: str | None = None,
    is_warranty: bool | None = None,
    is_disputed: bool | None = None,
    aging_bucket: AgingBucketKey | None = None,
    min_overdue_days: int | None = None,
) -> tuple[str, dict[str, Any]]:
    clauses: list[str] = ["1=1"]
    params: dict[str, Any] = {}

    if keyword and keyword.strip():
        clauses.append(
            "("
            "customer_name ILIKE :kw "
            "OR COALESCE(project_name, '') ILIKE :kw "
            "OR COALESCE(order_no, '') ILIKE :kw "
            "OR ar_doc_code ILIKE :kw "
            "OR COALESCE(invoice_no, '') ILIKE :kw"
            ")"
        )
        params["kw"] = f"%{keyword.strip()}%"

    if sales_dept and sales_dept != "all":
        if sales_dept == "未分配部门":
            clauses.append("(sales_dept IS NULL OR sales_dept = '')")
        else:
            clauses.append("sales_dept = :sales_dept")
            params["sales_dept"] = sales_dept

    if sales_person and sales_person != "all":
        clauses.append("sales_person = :sales_person")
        params["sales_person"] = sales_person

    if risk_pool and risk_pool != "all":
        clauses.append("risk_pool = :risk_pool")
        params["risk_pool"] = risk_pool

    if stage_label and stage_label != "all":
        clauses.append("stage_label = :stage_label")
        params["stage_label"] = stage_label

    if is_warranty is not None:
        clauses.append("is_warranty = :is_warranty")
        params["is_warranty"] = is_warranty

    if is_disputed is not None:
        clauses.append("is_disputed = :is_disputed")
        params["is_disputed"] = is_disputed

    if aging_bucket == "not_due":
        clauses.append(f"{_DYN_OVERDUE_SQL} <= 0")
    elif aging_bucket == "1_30":
        clauses.append(f"{_DYN_OVERDUE_SQL} BETWEEN 1 AND 30")
    elif aging_bucket == "31_90":
        clauses.append(f"{_DYN_OVERDUE_SQL} BETWEEN 31 AND 90")
    elif aging_bucket == "91_180":
        clauses.append(f"{_DYN_OVERDUE_SQL} BETWEEN 91 AND 180")
    elif aging_bucket == "over_180":
        clauses.append(f"{_DYN_OVERDUE_SQL} > 180")

    if min_overdue_days is not None:
        clauses.append(f"{_DYN_OVERDUE_SQL} >= :min_overdue_days")
        params["min_overdue_days"] = min_overdue_days

    return " AND ".join(clauses), params


async def get_receivables_overview(db: AsyncSession) -> ReceivablesOverviewData:
    kpi_row = (
        await db.execute(
            text(
                f"""
                SELECT
                    COUNT(*) AS total_count,
                    COALESCE(SUM(contract_amt::double precision), 0) AS contract_amt,
                    COALESCE(SUM(invoiced_amt::double precision), 0) AS invoiced_amt,
                    COALESCE(SUM(received_amt::double precision), 0) AS received_amt,
                    COALESCE(SUM(unpaid_amt::double precision), 0) AS unpaid_amt,
                    COUNT(*) FILTER (WHERE {_DYN_OVERDUE_SQL} > 0) AS overdue_count,
                    COALESCE(
                        SUM(unpaid_amt::double precision) FILTER (WHERE {_DYN_OVERDUE_SQL} > 0),
                        0
                    ) AS overdue_unpaid_amt,
                    COUNT(*) FILTER (WHERE is_warranty = true) AS warranty_count,
                    COALESCE(
                        SUM(unpaid_amt::double precision) FILTER (WHERE is_warranty = true),
                        0
                    ) AS warranty_unpaid_amt,
                    COUNT(*) FILTER (WHERE is_disputed = true) AS disputed_count,
                    COALESCE(
                        SUM(unpaid_amt::double precision) FILTER (WHERE is_disputed = true),
                        0
                    ) AS disputed_unpaid_amt
                FROM cockpit_ar_ledgers
                """
            )
        )
    ).mappings().one()

    kpis = ReceivablesKpis(
        total_count=int(kpi_row["total_count"] or 0),
        contract_amt=_round2(kpi_row["contract_amt"]),
        invoiced_amt=_round2(kpi_row["invoiced_amt"]),
        received_amt=_round2(kpi_row["received_amt"]),
        unpaid_amt=_round2(kpi_row["unpaid_amt"]),
        overdue_count=int(kpi_row["overdue_count"] or 0),
        overdue_unpaid_amt=_round2(kpi_row["overdue_unpaid_amt"]),
        warranty_count=int(kpi_row["warranty_count"] or 0),
        warranty_unpaid_amt=_round2(kpi_row["warranty_unpaid_amt"]),
        disputed_count=int(kpi_row["disputed_count"] or 0),
        disputed_unpaid_amt=_round2(kpi_row["disputed_unpaid_amt"]),
    )

    aging_rows = (
        await db.execute(
            text(
                f"""
                SELECT
                    CASE
                        WHEN {_DYN_OVERDUE_SQL} <= 0 THEN 'not_due'
                        WHEN {_DYN_OVERDUE_SQL} <= 30 THEN '1_30'
                        WHEN {_DYN_OVERDUE_SQL} <= 90 THEN '31_90'
                        WHEN {_DYN_OVERDUE_SQL} <= 180 THEN '91_180'
                        ELSE 'over_180'
                    END AS bucket,
                    COUNT(*) AS cnt,
                    COALESCE(SUM(unpaid_amt::double precision), 0) AS unpaid_amt
                FROM cockpit_ar_ledgers
                GROUP BY bucket
                """
            )
        )
    ).mappings().all()
    aging_map = {str(r["bucket"]): r for r in aging_rows}
    aging_buckets = [
        ReceivablesAgingBucket(
            bucket=b_key,
            label=b_label,
            count=int(aging_map[b_key]["cnt"]) if b_key in aging_map else 0,
            unpaid_amt=_round2(aging_map[b_key]["unpaid_amt"]) if b_key in aging_map else 0.0,
        )
        for b_key, b_label in AGING_BUCKET_ORDER
    ]

    pool_rows = (
        await db.execute(
            text(
                f"""
                SELECT
                    risk_pool AS grp_key,
                    COUNT(*) AS cnt,
                    COALESCE(SUM(unpaid_amt::double precision), 0) AS unpaid_amt,
                    COALESCE(
                        SUM(unpaid_amt::double precision) FILTER (WHERE {_DYN_OVERDUE_SQL} > 0),
                        0
                    ) AS overdue_unpaid_amt
                FROM cockpit_ar_ledgers
                GROUP BY risk_pool
                ORDER BY unpaid_amt DESC
                """
            )
        )
    ).mappings().all()
    by_risk_pool = [
        ReceivablesGroupBucket(
            key=str(r["grp_key"]),
            label=RISK_POOL_LABELS.get(str(r["grp_key"]), str(r["grp_key"])),
            count=int(r["cnt"] or 0),
            unpaid_amt=_round2(r["unpaid_amt"]),
            overdue_unpaid_amt=_round2(r["overdue_unpaid_amt"]),
        )
        for r in pool_rows
    ]

    dept_rows = (
        await db.execute(
            text(
                f"""
                SELECT
                    COALESCE(NULLIF(sales_dept, ''), '未分配部门') AS grp_key,
                    COUNT(*) AS cnt,
                    COALESCE(SUM(unpaid_amt::double precision), 0) AS unpaid_amt,
                    COALESCE(
                        SUM(unpaid_amt::double precision) FILTER (WHERE {_DYN_OVERDUE_SQL} > 0),
                        0
                    ) AS overdue_unpaid_amt
                FROM cockpit_ar_ledgers
                GROUP BY grp_key
                ORDER BY unpaid_amt DESC
                """
            )
        )
    ).mappings().all()
    by_sales_dept = [
        ReceivablesGroupBucket(
            key=str(r["grp_key"]),
            label=str(r["grp_key"]),
            count=int(r["cnt"] or 0),
            unpaid_amt=_round2(r["unpaid_amt"]),
            overdue_unpaid_amt=_round2(r["overdue_unpaid_amt"]),
        )
        for r in dept_rows
    ]

    top_cust_rows = (
        await db.execute(
            text(
                f"""
                SELECT
                    MAX(customer_code) AS customer_code,
                    customer_name,
                    COUNT(*) FILTER (WHERE {_DYN_OVERDUE_SQL} > 0) AS overdue_count,
                    COALESCE(MAX({_DYN_OVERDUE_SQL}), 0) AS max_overdue_days,
                    COALESCE(SUM(unpaid_amt::double precision), 0) AS unpaid_amt,
                    COALESCE(
                        SUM(unpaid_amt::double precision) FILTER (WHERE {_DYN_OVERDUE_SQL} > 0),
                        0
                    ) AS overdue_unpaid_amt
                FROM cockpit_ar_ledgers
                WHERE {_DYN_OVERDUE_SQL} > 0
                GROUP BY customer_name
                ORDER BY overdue_unpaid_amt DESC
                LIMIT 10
                """
            )
        )
    ).mappings().all()
    top_overdue_customers = [
        ReceivablesTopCustomer(
            customer_code=r["customer_code"],
            customer_name=str(r["customer_name"]),
            overdue_count=int(r["overdue_count"] or 0),
            max_overdue_days=int(r["max_overdue_days"] or 0),
            unpaid_amt=_round2(r["unpaid_amt"]),
            overdue_unpaid_amt=_round2(r["overdue_unpaid_amt"]),
        )
        for r in top_cust_rows
    ]

    return ReceivablesOverviewData(
        kpis=kpis,
        aging_buckets=aging_buckets,
        by_risk_pool=by_risk_pool,
        by_sales_dept=by_sales_dept,
        top_overdue_customers=top_overdue_customers,
    )


async def get_filter_options(db: AsyncSession) -> ReceivablesFilterOptions:
    depts = (
        await db.execute(
            text(
                "SELECT DISTINCT sales_dept FROM cockpit_ar_ledgers "
                "WHERE sales_dept IS NOT NULL AND sales_dept <> '' ORDER BY sales_dept ASC"
            )
        )
    ).scalars().all()
    persons = (
        await db.execute(
            text(
                "SELECT DISTINCT sales_person FROM cockpit_ar_ledgers "
                "WHERE sales_person IS NOT NULL AND sales_person <> '' ORDER BY sales_person ASC"
            )
        )
    ).scalars().all()
    pools = (
        await db.execute(
            text(
                "SELECT DISTINCT risk_pool FROM cockpit_ar_ledgers "
                "WHERE risk_pool IS NOT NULL AND risk_pool <> '' ORDER BY risk_pool ASC"
            )
        )
    ).scalars().all()
    stages = (
        await db.execute(
            text(
                "SELECT DISTINCT stage_label FROM cockpit_ar_ledgers "
                "WHERE stage_label IS NOT NULL AND stage_label <> '' ORDER BY stage_label ASC"
            )
        )
    ).scalars().all()
    return ReceivablesFilterOptions(
        sales_depts=[str(v) for v in depts],
        sales_persons=[str(v) for v in persons],
        risk_pools=[str(v) for v in pools],
        stage_labels=[str(v) for v in stages],
    )


async def list_ledgers(
    db: AsyncSession,
    *,
    page: int = 1,
    page_size: int = 20,
    keyword: str | None = None,
    sales_dept: str | None = None,
    sales_person: str | None = None,
    risk_pool: str | None = None,
    stage_label: str | None = None,
    is_warranty: bool | None = None,
    is_disputed: bool | None = None,
    aging_bucket: AgingBucketKey | None = None,
    min_overdue_days: int | None = None,
    sort_by: SortByField = "unpaid_amt",
    sort_order: SortOrder = "desc",
) -> tuple[list[ReceivablesLedgerItem], ReceivablesPageMeta]:
    where_sql, params = _build_ledger_where(
        keyword=keyword,
        sales_dept=sales_dept,
        sales_person=sales_person,
        risk_pool=risk_pool,
        stage_label=stage_label,
        is_warranty=is_warranty,
        is_disputed=is_disputed,
        aging_bucket=aging_bucket,
        min_overdue_days=min_overdue_days,
    )

    total = int(
        (
            await db.execute(
                text(f"SELECT COUNT(*) FROM cockpit_ar_ledgers WHERE {where_sql}"),
                params,
            )
        ).scalar()
        or 0
    )

    sort_col = _SORT_COLUMN_MAP[sort_by]
    sort_dir = "ASC" if sort_order == "asc" else "DESC"
    total_pages = max(1, math.ceil(total / page_size)) if total > 0 else 1
    offset = (page - 1) * page_size

    rows = (
        await db.execute(
            text(
                f"""
                SELECT * FROM cockpit_ar_ledgers
                WHERE {where_sql}
                ORDER BY {sort_col} {sort_dir}, id ASC
                LIMIT :limit OFFSET :offset
                """
            ),
            {**params, "limit": page_size, "offset": offset},
        )
    ).mappings().all()

    return [_map_ledger(r) for r in rows], ReceivablesPageMeta(
        page=page,
        page_size=page_size,
        total=total,
        total_pages=total_pages,
    )


async def _fetch_ledger_or_404(db: AsyncSession, ledger_id: str) -> Any:
    row = (
        await db.execute(
            text("SELECT * FROM cockpit_ar_ledgers WHERE id = :id"),
            {"id": ledger_id},
        )
    ).mappings().first()
    if not row:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=f"未找到应收台账记录: {ledger_id}",
        )
    return row


async def get_ledger_detail(
    db: AsyncSession,
    ledger_id: str,
) -> ReceivablesLedgerDetailData:
    ledger_row = await _fetch_ledger_or_404(db, ledger_id)
    action_rows = (
        await db.execute(
            text(
                """
                SELECT * FROM cockpit_ar_actions
                WHERE ledger_id = :ledger_id
                ORDER BY created_at DESC, id DESC
                """
            ),
            {"ledger_id": ledger_id},
        )
    ).mappings().all()
    return ReceivablesLedgerDetailData(
        ledger=_map_ledger(ledger_row),
        actions=[_map_action(a) for a in action_rows],
    )


async def send_dingtalk_webhook_placeholder(
    *,
    ledger_id: str,
    title: str,
    content: str,
) -> dict[str, Any]:
    """预留钉钉 Webhook 推送服务扩展口（当前阶段仅做结构占位，不发起外部网络请求）。"""
    return {
        "dispatched": False,
        "channel": "dingtalk",
        "ledger_id": ledger_id,
        "title": title,
        "preview_len": len(content),
    }


async def build_remind_templates(
    db: AsyncSession,
    ledger_id: str,
) -> ReceivablesRemindTemplateData:
    row = await _fetch_ledger_or_404(db, ledger_id)
    ledger = _map_ledger(row)

    contact = ledger.customer_contact or "贵司财务/项目负责人"
    project_desc = ledger.project_name or ledger.project_code or ledger.order_no or ledger.ar_doc_code
    amt_str = f"¥{ledger.unpaid_amt:,.2f}"
    overdue_desc = (
        f"已逾期 {ledger.overdue_days} 天（到期日 {ledger.due_date}）"
        if ledger.overdue_days > 0
        else f"将于 {ledger.due_date} 到期"
    )
    special_tags: list[str] = []
    if ledger.is_warranty:
        special_tags.append("质保金款项，请同步核对质保期满验收证明")
    if ledger.is_disputed:
        special_tags.append("当前存在结算争议标记，请优先对齐争议明细后再排款")
    special_note = f"\n特别提示：{'；'.join(special_tags)}。" if special_tags else ""

    dingtalk_title = f"【应收催收提醒】{ledger.customer_name} - {amt_str}"
    dingtalk_body = (
        f"客户：{ledger.customer_name}（联系人：{contact}）\n"
        f"项目/单据：{project_desc}（应收单号：{ledger.ar_doc_code}）\n"
        f"待回款金额：{amt_str}（{overdue_desc}）\n"
        f"负责部门/业务员：{ledger.sales_dept or '未分配'} / {ledger.sales_person or '未指定'}"
        f"{special_note}\n"
        f"请尽快跟进客户确认预计付款日期并回填至驾驶舱催收台账。"
    )

    email_title = f"关于【{project_desc}】款项对账与付款安排提醒（单号：{ledger.ar_doc_code}）"
    email_body = (
        f"尊敬的 {ledger.customer_name} {contact}：\n\n"
        f"您好！感谢贵司一直以来的支持与合作。\n"
        f"经我司财务核对，贵司涉及项目/订单【{project_desc}】（单号：{ledger.ar_doc_code}"
        f"{f'，发票号：{ledger.invoice_no}' if ledger.invoice_no else ''}）"
        f"尚有未结款项 {amt_str}，{overdue_desc}。{special_note}\n\n"
        f"如款项已在贵司付款审批流程中，烦请回复预计打款日期；若对账目存在疑问，请随时与我司业务负责人"
        f"（{ledger.sales_person or '商务对接人'}）联系核对。\n\n"
        f"顺颂商祺！"
    )

    wechat_title = f"微信催收话术（{ledger.customer_name}）"
    wechat_body = (
        f"{ledger.customer_name} {contact}您好，打扰一下～跟您核对下【{project_desc}】这笔款项"
        f"（单号 {ledger.ar_doc_code}），目前待回款 {amt_str}，{overdue_desc}。"
        f"{'（注：涉及质保/争议项我们可先对齐资料）' if special_tags else ''}"
        f"麻烦帮忙看下财务排款进度，大概哪天能安排呢？感谢支持！"
    )

    return ReceivablesRemindTemplateData(
        ledger_id=ledger.id,
        ar_doc_code=ledger.ar_doc_code,
        customer_name=ledger.customer_name,
        overdue_days=ledger.overdue_days,
        unpaid_amt=ledger.unpaid_amt,
        templates=[
            ReceivablesChannelTemplate(
                channel="dingtalk",
                title=dingtalk_title,
                content=dingtalk_body,
            ),
            ReceivablesChannelTemplate(
                channel="email",
                title=email_title,
                content=email_body,
            ),
            ReceivablesChannelTemplate(
                channel="wechat",
                title=wechat_title,
                content=wechat_body,
            ),
        ],
    )


async def stream_ledgers_csv(
    db: AsyncSession,
    *,
    keyword: str | None = None,
    sales_dept: str | None = None,
    sales_person: str | None = None,
    risk_pool: str | None = None,
    stage_label: str | None = None,
    is_warranty: bool | None = None,
    is_disputed: bool | None = None,
    aging_bucket: AgingBucketKey | None = None,
    min_overdue_days: int | None = None,
    sort_by: SortByField = "unpaid_amt",
    sort_order: SortOrder = "desc",
) -> AsyncGenerator[bytes, None]:
    where_sql, params = _build_ledger_where(
        keyword=keyword,
        sales_dept=sales_dept,
        sales_person=sales_person,
        risk_pool=risk_pool,
        stage_label=stage_label,
        is_warranty=is_warranty,
        is_disputed=is_disputed,
        aging_bucket=aging_bucket,
        min_overdue_days=min_overdue_days,
    )
    sort_col = _SORT_COLUMN_MAP[sort_by]
    sort_dir = "ASC" if sort_order == "asc" else "DESC"

    header_buf = io.StringIO()
    header_buf.write("\ufeff")
    csv.writer(header_buf).writerow(
        [
            "应收单号",
            "订单号",
            "发票号",
            "项目编码",
            "项目名称",
            "客户名称",
            "联系人",
            "联系电话",
            "销售部门",
            "销售负责人",
            "账期口径",
            "到期日",
            "逾期天数",
            "风险池",
            "合同总额(CNY)",
            "已开票额(CNY)",
            "已回款额(CNY)",
            "应收未收额(CNY)",
            "质保金",
            "争议款",
            "承诺回款日",
            "催收次数",
            "最近催收时间",
        ]
    )
    yield header_buf.getvalue().encode("utf-8")

    batch_size = 500
    offset = 0
    while True:
        rows = (
            await db.execute(
                text(
                    f"""
                    SELECT * FROM cockpit_ar_ledgers
                    WHERE {where_sql}
                    ORDER BY {sort_col} {sort_dir}, id ASC
                    LIMIT :limit OFFSET :offset
                    """
                ),
                {**params, "limit": batch_size, "offset": offset},
            )
        ).mappings().all()
        if not rows:
            break

        buf = io.StringIO()
        writer = csv.writer(buf)
        for r in rows:
            item = _map_ledger(r)
            writer.writerow(
                [
                    item.ar_doc_code,
                    item.order_no or "",
                    item.invoice_no or "",
                    item.project_code or "",
                    item.project_name or "",
                    item.customer_name,
                    item.customer_contact or "",
                    item.customer_phone or "",
                    item.sales_dept or "",
                    item.sales_person or "",
                    item.stage_label or "",
                    item.due_date,
                    item.overdue_days,
                    RISK_POOL_LABELS.get(item.risk_pool, item.risk_pool),
                    item.contract_amt,
                    item.invoiced_amt,
                    item.received_amt,
                    item.unpaid_amt,
                    "是" if item.is_warranty else "否",
                    "是" if item.is_disputed else "否",
                    item.promised_date or "",
                    item.remind_count,
                    item.last_reminded_at or "",
                ]
            )
        yield buf.getvalue().encode("utf-8")
        if len(rows) < batch_size:
            break
        offset += batch_size


async def create_ledger_action(
    db: AsyncSession,
    *,
    ledger_id: str,
    payload: ReceivablesActionCreateRequest,
    operator_id: str | None,
    operator_name: str | None,
) -> ReceivablesActionCreateData:
    ledger_row = await _fetch_ledger_or_404(db, ledger_id)
    now = _utc_now_naive()
    action_id = f"ar-act-{uuid.uuid4().hex[:24]}"

    inserted_action = (
        await db.execute(
            text(
                """
                INSERT INTO cockpit_ar_actions (
                    id, ledger_id, ar_doc_code, action_type, promised_date,
                    note, operator_id, operator_name, created_at
                ) VALUES (
                    :id, :ledger_id, :ar_doc_code, :action_type, :promised_date,
                    :note, :operator_id, :operator_name, :created_at
                )
                RETURNING *
                """
            ),
            {
                "id": action_id,
                "ledger_id": ledger_id,
                "ar_doc_code": str(ledger_row["ar_doc_code"]),
                "action_type": payload.action_type,
                "promised_date": payload.promised_date,
                "note": payload.note,
                "operator_id": operator_id,
                "operator_name": operator_name,
                "created_at": now,
            },
        )
    ).mappings().one()

    updates = ["updated_at = :now"]
    upd_params: dict[str, Any] = {"id": ledger_id, "now": now}
    if payload.action_type == "remind":
        updates.append("remind_count = remind_count + 1")
        updates.append("last_reminded_at = :now")
    if payload.promised_date is not None:
        updates.append("promised_date = :promised_date")
        upd_params["promised_date"] = payload.promised_date

    updated_ledger = (
        await db.execute(
            text(
                f"UPDATE cockpit_ar_ledgers SET {', '.join(updates)} WHERE id = :id RETURNING *"
            ),
            upd_params,
        )
    ).mappings().one()

    await db.commit()
    return ReceivablesActionCreateData(
        action=_map_action(inserted_action),
        ledger=_map_ledger(updated_ledger),
    )


async def update_ledger_flags(
    db: AsyncSession,
    *,
    ledger_id: str,
    payload: ReceivablesFlagsUpdateRequest,
    operator_id: str | None,
    operator_name: str | None,
) -> ReceivablesFlagsUpdateData:
    ledger_row = await _fetch_ledger_or_404(db, ledger_id)
    now = _utc_now_naive()

    updates = ["updated_at = :now"]
    upd_params: dict[str, Any] = {"id": ledger_id, "now": now}
    for field_name in (
        "is_warranty",
        "is_disputed",
        "risk_pool",
        "promised_date",
        "assignee_user_id",
    ):
        val = getattr(payload, field_name)
        if val is not None:
            updates.append(f"{field_name} = :{field_name}")
            upd_params[field_name] = val

    updated_ledger = (
        await db.execute(
            text(
                f"UPDATE cockpit_ar_ledgers SET {', '.join(updates)} WHERE id = :id RETURNING *"
            ),
            upd_params,
        )
    ).mappings().one()

    created_action: ReceivablesActionItem | None = None
    if payload.note and payload.note.strip():
        action_id = f"ar-act-{uuid.uuid4().hex[:24]}"
        inserted = (
            await db.execute(
                text(
                    """
                    INSERT INTO cockpit_ar_actions (
                        id, ledger_id, ar_doc_code, action_type, promised_date,
                        note, operator_id, operator_name, created_at
                    ) VALUES (
                        :id, :ledger_id, :ar_doc_code, 'note', :promised_date,
                        :note, :operator_id, :operator_name, :created_at
                    )
                    RETURNING *
                    """
                ),
                {
                    "id": action_id,
                    "ledger_id": ledger_id,
                    "ar_doc_code": str(ledger_row["ar_doc_code"]),
                    "promised_date": payload.promised_date,
                    "note": payload.note.strip(),
                    "operator_id": operator_id,
                    "operator_name": operator_name,
                    "created_at": now,
                },
            )
        ).mappings().one()
        created_action = _map_action(inserted)

    await db.commit()
    return ReceivablesFlagsUpdateData(
        ledger=_map_ledger(updated_ledger),
        action=created_action,
    )


def _ar_json(raw: Any) -> dict[str, Any]:
    if isinstance(raw, dict):
        return raw
    if not raw:
        return {}
    try:
        obj = json.loads(str(raw))
        return obj if isinstance(obj, dict) else {}
    except (TypeError, ValueError):
        return {}


def _ar_num(val: Any, default: float | None = 0.0) -> float | None:
    if val is None or isinstance(val, (bool, dict, list)):
        return default
    try:
        v = float(val)
        return v if math.isfinite(v) else default
    except (TypeError, ValueError):
        return default


def _ar_str(val: Any) -> str:
    if val is None or isinstance(val, (dict, list)):
        return ""
    return str(val).strip()


def _classify_ar_risk_pool(
    overdue_days: int,
    is_unbilled_hint: bool,
) -> str:
    if overdue_days > 90:
        return "overdue_high"
    if overdue_days > 30:
        return "overdue_mid"
    if overdue_days > 0:
        return "overdue_mild"
    if is_unbilled_hint:
        return "unbilled"
    return "upcoming"


async def refresh_receivables_ledgers(db: AsyncSession) -> ReceivablesRefreshData:
    """从 sync_ys_records 重算 cockpit_ar_ledgers（孙表去重 + 红字冲抵 + 远期异常账期标注 + 保留催收标记）。"""
    t0 = time.monotonic()
    now = _utc_now_naive()
    today = date.today()
    max_normal_due = today + timedelta(days=365 * 5)

    async with _AR_REFRESH_LOCK:
        # 跨进程/跨容器（多 Uvicorn Worker + Sync Worker）事务级互斥锁
        await db.execute(text("SELECT pg_advisory_xact_lock(91827302)"))
        member_rows = (
            await db.execute(text("SELECT name, nocobase_user_id FROM sync_ys_org_members"))
        ).mappings().all()
        user_by_name = {
            _ar_str(m["name"]): _ar_str(m["nocobase_user_id"])
            for m in member_rows
            if _ar_str(m["name"]) and _ar_str(m["nocobase_user_id"])
        }

        existing_rows = (
            await db.execute(text("SELECT * FROM cockpit_ar_ledgers"))
        ).mappings().all()
        existing_by_code = {str(r["ar_doc_code"]): dict(r) for r in existing_rows}

        # 1. 销售订单：按订单号汇总人民币合同含税额、已收款、客户联系人、销售部门/业务员
        so_rows = (
            await db.execute(
                text(
                    """
                    SELECT doc_code, org_name, partner_name, project_code, owner_name, amount, raw_payload
                    FROM sync_ys_records
                    WHERE unit_key = 'sales_order' AND is_mock = false
                      AND COALESCE(status, '') <> 'DELETED'
                      AND COALESCE(sync_status, 'active') = 'active'
                    """
                )
            )
        ).mappings().all()
        order_map: dict[str, dict[str, Any]] = {}
        for rec in so_rows:
            p = _ar_json(rec["raw_payload"])
            order_no = _ar_str(p.get("code") or rec["doc_code"])
            if not order_no:
                continue
            odp = _ar_json(p.get("orderDetailPrices"))
            op = _ar_json(p.get("orderPrices"))
            odc = _ar_json(p.get("orderDefineCharacter"))
            exch_rate = (
                _ar_num(p.get("orderDefineCharacter__TR65"), None)
                or _ar_num(odc.get("TR65"), None)
                or _ar_num(op.get("exchRate"), 1.0)
                or 1.0
            )
            line_cny = _ar_num(odp.get("natSum") or p.get("natSum"), None)
            if line_cny is None or line_cny <= 0:
                line_cny = (_ar_num(p.get("oriSum"), float(rec["amount"] or 0.0)) or 0.0) * exch_rate
            collect_money = (_ar_num(p.get("collectMoney"), 0.0) or 0.0) * exch_rate

            prev = order_map.get(order_no)
            if prev is None:
                order_map[order_no] = {
                    "contract_amt": max(0.0, line_cny),
                    "collect_money": max(0.0, collect_money),
                    "customer_name": _ar_str(
                        p.get("invoiceAgentId_name")
                        or p.get("receiverCustId_name")
                        or p.get("agentId_name")
                        or rec["partner_name"]
                    ),
                    "customer_code": _ar_str(p.get("receiverCustId_code") or p.get("agentId_code")) or None,
                    "customer_contact": _ar_str(p.get("receiver")) or None,
                    "customer_phone": _ar_str(p.get("receiveMobile")) or None,
                    "sales_dept": _ar_str(
                        p.get("saleDepartmentId_name") or p.get("salesDept_name") or rec["org_name"]
                    )
                    or None,
                    "sales_person": _ar_str(
                        p.get("corpContact_name") or p.get("corpContactUserName") or rec["owner_name"]
                    )
                    or None,
                    "project_code": _ar_str(
                        rec["project_code"]
                        or p.get("projectId_code")
                        or p.get("orderDefineCharacter__TR20")
                        or odc.get("TR20")
                    )
                    or None,
                    "project_name": _ar_str(
                        p.get("orderDefineCharacter__TR21") or odc.get("TR21") or p.get("projectId_name")
                    )
                    or None,
                    "sales_type": _ar_str(p.get("orderDefineCharacter__TR05_name") or odc.get("TR05_name"))
                    or None,
                }
            else:
                prev["contract_amt"] += max(0.0, line_cny)
                prev["collect_money"] = max(prev["collect_money"], collect_money)
                if not prev["customer_contact"] and p.get("receiver"):
                    prev["customer_contact"] = _ar_str(p.get("receiver")) or None
                if not prev["customer_phone"] and p.get("receiveMobile"):
                    prev["customer_phone"] = _ar_str(p.get("receiveMobile")) or None
                if not prev["sales_person"] and rec["owner_name"]:
                    prev["sales_person"] = _ar_str(rec["owner_name"]) or None

        # 2. 销售发票：按订单号汇总真实本币含税开票金额与发票号
        inv_rows = (
            await db.execute(
                text(
                    """
                    SELECT doc_code, org_name, owner_name, amount, raw_payload
                    FROM sync_ys_records
                    WHERE unit_key = 'sales_invoice' AND is_mock = false
                      AND COALESCE(status, '') <> 'DELETED'
                      AND COALESCE(sync_status, 'active') = 'active'
                    """
                )
            )
        ).mappings().all()
        invoice_map: dict[str, dict[str, Any]] = {}
        for rec in inv_rows:
            p = _ar_json(rec["raw_payload"])
            det = _ar_json(p.get("saleInvoiceDetails"))
            order_no = _ar_str(
                p.get("orderNo")
                or det.get("orderNo")
                or p.get("saleInvoiceDetails_orderNo")
                or p.get("firstupcode")
            )
            if not order_no:
                continue
            amt = _ar_num(
                det.get("natSum")
                or p.get("saleInvoiceDetails_natSum")
                or p.get("natSum")
                or p.get("natAccReceiveMoney"),
                float(rec["amount"] or 0.0),
            ) or 0.0
            inv_no = _ar_str(p.get("einvoiceHm") or p.get("code") or rec["doc_code"]) or None
            sp_name = _ar_str(
                p.get("saleInvoiceDetails_saleUserName")
                or p.get("saleInvoiceDetails_workTransferOwner_name")
                or rec["owner_name"]
            ) or None
            sd_name = _ar_str(p.get("saleInvoiceDetails_saleDeptName") or rec["org_name"]) or None

            prev_inv = invoice_map.get(order_no)
            if prev_inv is None:
                invoice_map[order_no] = {
                    "invoiced_amt": amt,
                    "invoice_no": inv_no,
                    "sales_person": sp_name,
                    "sales_dept": sd_name,
                }
            else:
                prev_inv["invoiced_amt"] = _round2(prev_inv["invoiced_amt"] + amt)
                if not prev_inv["invoice_no"] and inv_no:
                    prev_inv["invoice_no"] = inv_no
                if not prev_inv["sales_person"] and sp_name:
                    prev_inv["sales_person"] = sp_name
                if not prev_inv["sales_dept"] and sd_name:
                    prev_inv["sales_dept"] = sd_name

        # 3. 收款单：按订单号汇总真实本位币已收款金额
        coll_rows = (
            await db.execute(
                text(
                    """
                    SELECT amount, raw_payload
                    FROM sync_ys_records
                    WHERE unit_key = 'fin_collection' AND is_mock = false
                      AND COALESCE(status, '') <> 'DELETED'
                      AND COALESCE(sync_status, 'active') = 'active'
                    """
                )
            )
        ).mappings().all()
        collection_map: dict[str, float] = defaultdict(float)
        for rec in coll_rows:
            p = _ar_json(rec["raw_payload"])
            order_no = _ar_str(p.get("bodyItemOrderNo") or p.get("orderNo"))
            if not order_no:
                continue
            cny_amt = _ar_num(
                p.get("bodyItemLocalTaxIncludedAmount") or p.get("bodyItem_localTaxIncludedAmount"),
                None,
            )
            if cny_amt is None:
                rate = _ar_num(p.get("bodyItemExchangeRate"), 1.0) or 1.0
                ver = _ar_num(p.get("bodyItem_verifyAmount"), None)
                cny_amt = (ver * rate) if ver is not None else float(rec["amount"] or 0.0)
            if cny_amt > 0:
                collection_map[order_no] = _round2(collection_map[order_no] + cny_amt)

        # 4. 应收事项 fin_ar_event：按孙表/表体精确去重并保留负数红字冲销进行净额轧差
        ar_rows = (
            await db.execute(
                text(
                    """
                    SELECT id, doc_id, line_id, doc_code, doc_date, org_name, partner_name,
                           project_code, amount, raw_payload
                    FROM sync_ys_records
                    WHERE unit_key = 'fin_ar_event' AND is_mock = false
                      AND COALESCE(status, '') <> 'DELETED'
                      AND COALESCE(sync_status, 'active') = 'active'
                    """
                )
            )
        ).mappings().all()

        seen_ar_leaf: set[str] = set()
        grouped: dict[str, dict[str, Any]] = {}

        for rec in ar_rows:
            p = _ar_json(rec["raw_payload"])
            doc_id = _ar_str(p.get("id") or p.get("headerId") or rec["doc_id"] or rec["id"])
            body_id = _ar_str(p.get("bodyItem_id") or p.get("bodyItemId"))
            grandson_id = _ar_str(p.get("bodyItem_grandsonItem_id") or rec["line_id"])

            g_bal = _ar_num(p.get("bodyItem_grandsonItem_accBalance"), None)
            b_bal = _ar_num(
                p.get("bodyItem_accBalance")
                if p.get("bodyItem_accBalance") is not None
                else p.get("bodyItem_orgBalance"),
                None,
            )
            if g_bal is not None and grandson_id:
                dedup_key = f"{doc_id}::G::{grandson_id}"
                unpaid = g_bal
            else:
                dedup_key = f"{doc_id}::B::{body_id or grandson_id or rec['id']}"
                unpaid = b_bal if b_bal is not None else 0.0

            if dedup_key in seen_ar_leaf:
                continue
            seen_ar_leaf.add(dedup_key)

            # 仅跳过已完全核销为 0 的分录；保留负数红字/预收冲抵项参与同订单/同单据轧差！
            if abs(unpaid) < 0.005:
                continue

            raw_doc_code = _ar_str(p.get("code") or rec["doc_code"] or rec["id"])
            order_no = _ar_str(p.get("bodyItem_orderNo") or p.get("bodyItem_oriBillNo")) or None
            group_key = order_no or raw_doc_code

            raw_expire = _ar_str(p.get("bodyItem_grandsonItem_expireDate"))[:10]
            acc_date_str = _ar_str(
                p.get("accDate") or p.get("srcBillDate") or rec["doc_date"]
            )[:10]
            has_real_expire = False
            abnormal_due = False
            due_dt: date | None = None
            if _DATE_YMD_RE.match(raw_expire):
                try:
                    parsed_exp = date.fromisoformat(raw_expire)
                    # 剔除用友 9999-12-31 等哨兵占位日期（回退至立账日+30天）；仅真实人工误填远期(>5年且<2099年)打异常待核标
                    if date(2020, 1, 1) <= parsed_exp < date(2099, 1, 1):
                        due_dt = parsed_exp
                        has_real_expire = True
                        if parsed_exp > max_normal_due:
                            abnormal_due = True
                except ValueError:
                    due_dt = None
            if due_dt is None:
                base_dt = today
                if _DATE_YMD_RE.match(acc_date_str):
                    try:
                        base_dt = date.fromisoformat(acc_date_str)
                    except ValueError:
                        base_dt = today
                due_dt = base_dt + timedelta(days=30)
            due_date_str = due_dt.isoformat()

            orig_curr = _ar_str(p.get("oriCurrencyCode") or p.get("accCurrencyCode") or "CNY") or "CNY"
            exch_rate = (
                _ar_num(p.get("bodyItem_accExchangeRate") or p.get("bodyItem_orgExchangeRate"), 1.0)
                or 1.0
            )
            src_bill_type = _ar_str(
                p.get("srcBillType_name") or p.get("bizBillType_name") or "应收事项"
            )
            cust_name = _ar_str(p.get("customerName") or rec["partner_name"] or "未知客户")
            prj_code = _ar_str(p.get("bodyItem_project_code") or rec["project_code"]) or None
            prj_name = _ar_str(p.get("bodyItem_project_name")) or None
            sales_dept = _ar_str(p.get("bodyItem_dept_name") or rec["org_name"]) or None

            grp = grouped.get(group_key)
            if grp is None:
                grouped[group_key] = {
                    "ar_doc_code": group_key,
                    "order_no": order_no,
                    "customer_name": cust_name,
                    "project_code": prj_code,
                    "project_name": prj_name,
                    "sales_dept": sales_dept,
                    "src_bill_type": src_bill_type,
                    "unpaid_amt": unpaid,
                    "due_date": due_date_str,
                    "has_real_expire": has_real_expire,
                    "abnormal_due": abnormal_due,
                    "orig_currency": orig_curr,
                    "exchange_rate": exch_rate,
                }
            else:
                grp["unpaid_amt"] += unpaid
                if unpaid > 0 and due_date_str < grp["due_date"]:
                    grp["due_date"] = due_date_str
                    grp["has_real_expire"] = has_real_expire
                if abnormal_due:
                    grp["abnormal_due"] = True
                if not grp["project_code"] and prj_code:
                    grp["project_code"] = prj_code
                if not grp["project_name"] and prj_name:
                    grp["project_name"] = prj_name
                if not grp["sales_dept"] and sales_dept:
                    grp["sales_dept"] = sales_dept

        upserted = 0
        total_unpaid_amt = 0.0
        abnormal_due_cnt = 0
        active_codes: set[str] = set()

        upsert_sql = text(
            """
            INSERT INTO cockpit_ar_ledgers (
                id, ar_doc_code, order_no, invoice_no, project_code, project_name,
                customer_code, customer_name, customer_contact, customer_phone, customer_email,
                sales_dept, sales_person, assignee_user_id, stage_label, due_date, overdue_days,
                contract_amt, invoiced_amt, received_amt, unpaid_amt, risk_pool,
                is_warranty, is_disputed, promised_date, remind_count, last_reminded_at, updated_at
            ) VALUES (
                :id, :ar_doc_code, :order_no, :invoice_no, :project_code, :project_name,
                :customer_code, :customer_name, :customer_contact, :customer_phone, :customer_email,
                :sales_dept, :sales_person, :assignee_user_id, :stage_label, :due_date, :overdue_days,
                :contract_amt, :invoiced_amt, :received_amt, :unpaid_amt, :risk_pool,
                :is_warranty, :is_disputed, :promised_date, :remind_count, :last_reminded_at, :updated_at
            )
            ON CONFLICT (id) DO UPDATE SET
                ar_doc_code = EXCLUDED.ar_doc_code,
                order_no = EXCLUDED.order_no,
                invoice_no = EXCLUDED.invoice_no,
                project_code = EXCLUDED.project_code,
                project_name = EXCLUDED.project_name,
                customer_code = EXCLUDED.customer_code,
                customer_name = EXCLUDED.customer_name,
                customer_contact = EXCLUDED.customer_contact,
                customer_phone = EXCLUDED.customer_phone,
                customer_email = EXCLUDED.customer_email,
                sales_dept = EXCLUDED.sales_dept,
                sales_person = EXCLUDED.sales_person,
                assignee_user_id = EXCLUDED.assignee_user_id,
                stage_label = EXCLUDED.stage_label,
                due_date = EXCLUDED.due_date,
                overdue_days = EXCLUDED.overdue_days,
                contract_amt = EXCLUDED.contract_amt,
                invoiced_amt = EXCLUDED.invoiced_amt,
                received_amt = EXCLUDED.received_amt,
                unpaid_amt = EXCLUDED.unpaid_amt,
                risk_pool = EXCLUDED.risk_pool,
                is_warranty = EXCLUDED.is_warranty,
                is_disputed = EXCLUDED.is_disputed,
                promised_date = EXCLUDED.promised_date,
                remind_count = EXCLUDED.remind_count,
                last_reminded_at = EXCLUDED.last_reminded_at,
                updated_at = EXCLUDED.updated_at
            """
        )

        upsert_batch: list[dict[str, Any]] = []
        for grp in grouped.values():
            net_unpaid = _round2(grp["unpaid_amt"])
            if net_unpaid <= 0.01:
                continue
            code = str(grp["ar_doc_code"])[:64]
            active_codes.add(code)
            total_unpaid_amt = _round2(total_unpaid_amt + net_unpaid)
            if grp["abnormal_due"]:
                abnormal_due_cnt += 1

            ord_no = grp["order_no"]
            so = order_map.get(ord_no) if ord_no else None
            inv = invoice_map.get(ord_no) if ord_no else None
            coll_amt = collection_map.get(ord_no, 0.0) if ord_no else 0.0
            prev = existing_by_code.get(code)

            contract_amt = _round2(max(float(so["contract_amt"]) if so else 0.0, net_unpaid + coll_amt))
            invoiced_amt = _round2(float(inv["invoiced_amt"]) if inv else 0.0)
            received_amt = _round2(max(float(so["collect_money"]) if so else 0.0, coll_amt))
            overdue_d = _compute_live_overdue(grp["due_date"], 0)

            sales_person = (
                (so and so["sales_person"])
                or (inv and inv["sales_person"])
                or (prev and prev.get("sales_person"))
                or "未分配销售"
            )
            sales_dept = (
                (so and so["sales_dept"])
                or (inv and inv["sales_dept"])
                or grp["sales_dept"]
                or (prev and prev.get("sales_dept"))
                or "营销中心"
            )

            if grp["abnormal_due"]:
                term_tag = "异常远期账期(待核)"
            elif grp["has_real_expire"]:
                term_tag = "合同账期"
            else:
                term_tag = "默认30天账期"
            fx_tag = (
                f" · {grp['orig_currency']}@{round(float(grp['exchange_rate']), 4)}"
                if grp["orig_currency"] != "CNY"
                else ""
            )
            stage_label = f"{grp['src_bill_type']}（{term_tag}{fx_tag}）"[:64]
            is_unbilled = (invoiced_amt <= 0) and ("发票" not in grp["src_bill_type"])
            is_warranty = (
                bool(prev["is_warranty"])
                if prev is not None
                else bool(
                    re.search(
                        r"质保|保修",
                        f"{grp['project_name'] or ''}{(so and so['sales_type']) or ''}{grp['src_bill_type']}",
                    )
                )
            )
            risk_pool = (
                str(prev["risk_pool"])
                if (prev and prev.get("is_disputed") and prev.get("risk_pool"))
                else _classify_ar_risk_pool(overdue_d, is_unbilled)
            )

            upsert_batch.append(
                {
                    "id": str(prev["id"]) if prev else str(uuid.uuid4()),
                    "ar_doc_code": code,
                    "order_no": str(ord_no)[:64] if ord_no else None,
                    "invoice_no": str(
                        (inv and inv["invoice_no"]) or (prev and prev.get("invoice_no")) or ""
                    )[:64]
                    or None,
                    "project_code": str(
                        (so and so["project_code"]) or grp["project_code"] or ""
                    )[:64]
                    or None,
                    "project_name": str(
                        (so and so["project_name"])
                        or grp["project_name"]
                        or (so and so["sales_type"])
                        or ""
                    )[:200]
                    or None,
                    "customer_code": str(
                        (so and so["customer_code"]) or (prev and prev.get("customer_code")) or ""
                    )[:64]
                    or None,
                    "customer_name": str((so and so["customer_name"]) or grp["customer_name"])[:200],
                    "customer_contact": str(
                        (prev and prev.get("customer_contact"))
                        or (so and so["customer_contact"])
                        or "财务对账人"
                    )[:64],
                    "customer_phone": str(
                        (prev and prev.get("customer_phone")) or (so and so["customer_phone"]) or ""
                    )[:32]
                    or None,
                    "customer_email": str((prev and prev.get("customer_email")) or "")[:128] or None,
                    "sales_dept": str(sales_dept)[:120],
                    "sales_person": str(sales_person)[:64],
                    "assignee_user_id": str(
                        user_by_name.get(str(sales_person))
                        or (prev and prev.get("assignee_user_id"))
                        or ""
                    )[:64]
                    or None,
                    "stage_label": stage_label,
                    "due_date": grp["due_date"][:16],
                    "overdue_days": overdue_d,
                    "contract_amt": contract_amt,
                    "invoiced_amt": invoiced_amt,
                    "received_amt": received_amt,
                    "unpaid_amt": net_unpaid,
                    "risk_pool": risk_pool[:32],
                    "is_warranty": is_warranty,
                    "is_disputed": bool(prev["is_disputed"]) if prev is not None else False,
                    "promised_date": (prev and prev.get("promised_date")) or None,
                    "remind_count": int(prev["remind_count"] or 0) if prev is not None else 0,
                    "last_reminded_at": (prev and prev.get("last_reminded_at")) or None,
                    "updated_at": now,
                }
            )

        chunk_size = 500
        for i in range(0, len(upsert_batch), chunk_size):
            await db.execute(upsert_sql, upsert_batch[i : i + chunk_size])
        upserted = len(upsert_batch)

        stale_ids = [
            str(old["id"])
            for code, old in existing_by_code.items()
            if code not in active_codes
        ]
        removed = 0
        if stale_ids:
            await db.execute(
                text("DELETE FROM cockpit_ar_actions WHERE ledger_id = ANY(:ids)"),
                {"ids": stale_ids},
            )
            del_res = await db.execute(
                text("DELETE FROM cockpit_ar_ledgers WHERE id = ANY(:ids)"),
                {"ids": stale_ids},
            )
            removed = int(del_res.rowcount or 0)

        await db.commit()
        return ReceivablesRefreshData(
            source="ys_mirror" if ar_rows else "ys_mirror_empty",
            scanned_ar_lines=len(ar_rows),
            deduped_ar_items=len(seen_ar_leaf),
            upserted_rows=upserted,
            removed_rows=removed,
            total_unpaid_amt=total_unpaid_amt,
            abnormal_due_count=abnormal_due_cnt,
            duration_ms=max(1, int((time.monotonic() - t0) * 1000)),
            refreshed_at=now.isoformat(),
        )
