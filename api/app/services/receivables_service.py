import csv
import io
import math
import uuid
from collections.abc import AsyncGenerator
from datetime import UTC, datetime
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
    ReceivablesRemindTemplateData,
    ReceivablesTopCustomer,
    SortByField,
    SortOrder,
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
    "overdue_days": "overdue_days",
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


def _map_ledger(r: Any) -> ReceivablesLedgerItem:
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
        overdue_days=int(r["overdue_days"] or 0),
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
        clauses.append("overdue_days <= 0")
    elif aging_bucket == "1_30":
        clauses.append("overdue_days BETWEEN 1 AND 30")
    elif aging_bucket == "31_90":
        clauses.append("overdue_days BETWEEN 31 AND 90")
    elif aging_bucket == "91_180":
        clauses.append("overdue_days BETWEEN 91 AND 180")
    elif aging_bucket == "over_180":
        clauses.append("overdue_days > 180")

    if min_overdue_days is not None:
        clauses.append("overdue_days >= :min_overdue_days")
        params["min_overdue_days"] = min_overdue_days

    return " AND ".join(clauses), params


async def get_receivables_overview(db: AsyncSession) -> ReceivablesOverviewData:
    kpi_row = (
        await db.execute(
            text(
                """
                SELECT
                    COUNT(*) AS total_count,
                    COALESCE(SUM(contract_amt::double precision), 0) AS contract_amt,
                    COALESCE(SUM(invoiced_amt::double precision), 0) AS invoiced_amt,
                    COALESCE(SUM(received_amt::double precision), 0) AS received_amt,
                    COALESCE(SUM(unpaid_amt::double precision), 0) AS unpaid_amt,
                    COUNT(*) FILTER (WHERE overdue_days > 0) AS overdue_count,
                    COALESCE(
                        SUM(unpaid_amt::double precision) FILTER (WHERE overdue_days > 0),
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
                """
                SELECT
                    CASE
                        WHEN overdue_days <= 0 THEN 'not_due'
                        WHEN overdue_days <= 30 THEN '1_30'
                        WHEN overdue_days <= 90 THEN '31_90'
                        WHEN overdue_days <= 180 THEN '91_180'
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
                """
                SELECT
                    risk_pool AS grp_key,
                    COUNT(*) AS cnt,
                    COALESCE(SUM(unpaid_amt::double precision), 0) AS unpaid_amt,
                    COALESCE(
                        SUM(unpaid_amt::double precision) FILTER (WHERE overdue_days > 0),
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
                """
                SELECT
                    COALESCE(NULLIF(sales_dept, ''), '未分配部门') AS grp_key,
                    COUNT(*) AS cnt,
                    COALESCE(SUM(unpaid_amt::double precision), 0) AS unpaid_amt,
                    COALESCE(
                        SUM(unpaid_amt::double precision) FILTER (WHERE overdue_days > 0),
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
                """
                SELECT
                    MAX(customer_code) AS customer_code,
                    customer_name,
                    COUNT(*) FILTER (WHERE overdue_days > 0) AS overdue_count,
                    COALESCE(MAX(overdue_days), 0) AS max_overdue_days,
                    COALESCE(SUM(unpaid_amt::double precision), 0) AS unpaid_amt,
                    COALESCE(
                        SUM(unpaid_amt::double precision) FILTER (WHERE overdue_days > 0),
                        0
                    ) AS overdue_unpaid_amt
                FROM cockpit_ar_ledgers
                WHERE overdue_days > 0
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
