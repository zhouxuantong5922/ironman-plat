#!/usr/bin/env python3
"""ironman-plat 用友 YonSuite 同步全栈升级脚本（一键落地、可回滚、幂等）。

基于 34 接口实测诊断报告（19 A类 / 10 B类 / 1 C类 / 4 D类 / 0 ERROR）一次性改造：
1. 后端引擎 (api/app/sync/ys_sync.py)：
   - 植入 34 接口实测分级契约（UNIT_INC_CONTRACT_MAP），修复 scm_current_stock 999 报错、
     master_project/master_warehouse 改用顶层 pubts 范围、fin_ar_event/fin_ap_event 移出白天切片、
     fin_gl_voucher 改用当前/上月会计期间过滤；
   - 新增 sync_strategy='fast'（无视 backfill_done，专拉近 72h 热增量，单表上限 10 页）；
   - 关闭非切片表 local_after < probed_total 自动重置 backfill_done=false 的重扫死循环；
   - 水位游标改为按本轮实际拉取记录的 MAX(pubts) 推进，避免漏数；
   - 新增 cleanup_sync_zombies() 与 graceful_shutdown_sync_tasks() 僵尸任务/锁治理函数。
2. 定时 Worker 与生命周期 (api/app/sync/worker.py, api/app/main.py)：
   - 白天 (07:00-22:00 CST) 仅跑快通道（先 anchor 销售/采购订单，再其余 A 类与有效增量），
     夜间 (22:00-07:00 CST) 跑 B/D 类慢表与历史补采；
   - 启动前自动清理僵尸任务、SIGTERM/SIGINT 优雅退出释放运行态，适配非 24 小时开发环境。
3. 后端接口与 Schema (api/app/schemas/sync.py, api/app/services/sync_service.py, api/app/routers/sync.py)：
   - 水位线接口暴露 inc_tier / inc_filter_mode / sync_channel；
   - 新增 POST /api/sync/fast-channel/trigger（一键触发快通道）与 POST /api/sync/zombies/cleanup（一键清理僵尸）。
4. 前端同步中心 (web/src/api/sync.ts, web/src/pages/sync/index.tsx, web/src/pages/sync/SyncWatermarksTab.tsx)：
   - 顶栏新增「一键快通道 (近72h)」与「清理僵尸任务」按钮及结果反馈横幅；
   - 水位线列表展示 A/B/C/D 实测分级与快/慢通道徽章。
5. 开发/生产启停防僵尸脚本 (scripts/dev_sync_ctl.sh)：
   - 提供 start / stop / restart / status / cleanup 命令，开关机前后自动查杀残留进程与僵尸锁。

用法：
    # 1. 预演检查（不修改任何文件）
    python3 apply_ys_sync_upgrade.py --repo /path/to/ironman-plat --dry-run

    # 2. 正式执行升级（自动备份到 .bak_ys_upgrade_<timestamp>/）
    python3 apply_ys_sync_upgrade.py --repo /path/to/ironman-plat

    # 3. 如需回滚到最近一次备份
    python3 apply_ys_sync_upgrade.py --repo /path/to/ironman-plat --rollback
"""

from __future__ import annotations

import argparse
import os
import shutil
import stat
import sys
from datetime import datetime
from pathlib import Path

MARKER = "# [YS_SYNC_UPGRADE_V2]"
TS_MARKER = "// [YS_SYNC_UPGRADE_V2]"


class PatchError(RuntimeError):
    pass


def replace_once(content: str, old: str, new: str, label: str) -> str:
    if old not in content:
        raise PatchError(f"锚点未匹配，无法应用补丁 [{label}]")
    if content.count(old) > 1:
        raise PatchError(f"锚点出现多次 ({content.count(old)})，为防误改已中止 [{label}]")
    return content.replace(old, new, 1)


# ---------------------------------------------------------------------------
# 1. Patch api/app/sync/ys_sync.py
# ---------------------------------------------------------------------------
UNIT_INC_CONTRACT_BLOCK = '''
# [YS_SYNC_UPGRADE_V2] 基于 34 接口实测诊断报告固化的增量过滤能力契约
# tier: A(simpleVOs pubts 真生效) | B(替代过滤/日期窗口/仅全量) | C(会计期间) | D(快照)
# filter_mode: pubts_simplevo | top_pubts_range | date_window | period_window | full_only | snapshot
# channel: fast(白天快通道) | night_slow(夜间慢通道) | snapshot(低峰快照)
UNIT_INC_CONTRACT_MAP: dict[str, dict[str, Any]] = {
    # ---- A 类 (19 个)：simpleVOs(pubts) 实测生效 ----
    "sales_order": {"tier": "A", "filter_mode": "pubts_simplevo", "channel": "fast", "priority": 10},
    "scm_purchase_order": {"tier": "A", "filter_mode": "pubts_simplevo", "channel": "fast", "priority": 11},
    "mfg_bom": {"tier": "A", "filter_mode": "pubts_simplevo", "channel": "fast", "priority": 20},
    "sales_delivery": {"tier": "A", "filter_mode": "pubts_simplevo", "channel": "fast", "priority": 21},
    "sales_out": {"tier": "A", "filter_mode": "pubts_simplevo", "channel": "fast", "priority": 22},
    "sales_invoice": {"tier": "A", "filter_mode": "pubts_simplevo", "channel": "fast", "priority": 23},
    "scm_apply": {"tier": "A", "filter_mode": "pubts_simplevo", "channel": "fast", "priority": 24},
    "scm_arrival": {"tier": "A", "filter_mode": "pubts_simplevo", "channel": "fast", "priority": 25},
    "scm_pur_in": {"tier": "A", "filter_mode": "pubts_simplevo", "channel": "fast", "priority": 26},
    "scm_material_out": {"tier": "A", "filter_mode": "pubts_simplevo", "channel": "fast", "priority": 27},
    "scm_product_in": {"tier": "A", "filter_mode": "pubts_simplevo", "channel": "fast", "priority": 28},
    "scm_pur_invoice": {"tier": "A", "filter_mode": "pubts_simplevo", "channel": "fast", "priority": 29},
    "mfg_production_order": {"tier": "A", "filter_mode": "pubts_simplevo", "channel": "fast", "priority": 30},
    "mfg_subcontract_order": {"tier": "A", "filter_mode": "pubts_simplevo", "channel": "fast", "priority": 31},
    "mfg_inspect_order": {"tier": "A", "filter_mode": "pubts_simplevo", "channel": "fast", "priority": 32},
    "mfg_sales_forecast": {"tier": "A", "filter_mode": "pubts_simplevo", "channel": "fast", "priority": 33},
    "fin_collection": {"tier": "A", "filter_mode": "pubts_simplevo", "channel": "fast", "priority": 34},
    "fin_payment": {"tier": "A", "filter_mode": "pubts_simplevo", "channel": "fast", "priority": 35},
    "org_staff": {"tier": "A", "filter_mode": "pubts_simplevo", "channel": "fast", "priority": 40},
    # ---- B 类 (10 个)：按实测结果细分 ----
    "master_project": {"tier": "B", "filter_mode": "top_pubts_range", "channel": "fast", "priority": 15},
    "master_warehouse": {"tier": "B", "filter_mode": "top_pubts_range", "channel": "fast", "priority": 41},
    "mfg_plan_order": {"tier": "B", "filter_mode": "date_window", "channel": "fast", "priority": 36},
    "scm_current_stock": {"tier": "B", "filter_mode": "full_only", "channel": "night_slow", "priority": 60},
    "master_material": {"tier": "B", "filter_mode": "full_only", "channel": "night_slow", "priority": 61},
    "master_vendor": {"tier": "B", "filter_mode": "full_only", "channel": "night_slow", "priority": 62},
    "master_customer": {"tier": "B", "filter_mode": "full_only", "channel": "night_slow", "priority": 63},
    "fin_subject_balance": {"tier": "B", "filter_mode": "full_only", "channel": "night_slow", "priority": 64},
    "fin_ar_event": {"tier": "B", "filter_mode": "full_only", "channel": "night_slow", "priority": 70},
    "fin_ap_event": {"tier": "B", "filter_mode": "full_only", "channel": "night_slow", "priority": 71},
    # ---- C 类 (1 个)：总账凭证按会计期间 ----
    "fin_gl_voucher": {"tier": "C", "filter_mode": "period_window", "channel": "fast", "priority": 38},
    # ---- D 类 (4 个)：低峰全量/联动快照 ----
    "org_unit": {"tier": "D", "filter_mode": "snapshot", "channel": "snapshot", "priority": 80},
    "org_dept": {"tier": "D", "filter_mode": "snapshot", "channel": "snapshot", "priority": 81},
    "org_role": {"tier": "D", "filter_mode": "snapshot", "channel": "snapshot", "priority": 82},
    "fin_inventory_cost": {"tier": "D", "filter_mode": "snapshot", "channel": "snapshot", "priority": 85},
}


def get_unit_inc_contract(domain: str) -> dict[str, Any]:
    """返回同步单元的实测增量过滤契约（tier / filter_mode / channel / priority）。"""
    return dict(
        UNIT_INC_CONTRACT_MAP.get(
            domain,
            {"tier": "D", "filter_mode": "full_only", "channel": "night_slow", "priority": 90},
        )
    )


def list_fast_channel_units() -> list[str]:
    """返回所有可走白天快通道的单元 Key，按拓扑与业务优先级排序（锚点优先）。"""
    return [
        k
        for k, v in sorted(
            UNIT_INC_CONTRACT_MAP.items(),
            key=lambda kv: (int(kv[1].get("priority", 99)), kv[0]),
        )
        if v.get("channel") == "fast"
    ]
'''

ZOMBIE_FUNCTIONS_BLOCK = '''

# [YS_SYNC_UPGRADE_V2] 僵尸任务与残留锁治理（适配非 24 小时开发环境及生产自愈）
async def cleanup_sync_zombies(
    db: AsyncSession,
    *,
    force_all: bool = False,
    stale_minutes: int = 3,
    reason: str = "检测到残留僵尸任务，已自动重置并保留断点",
) -> dict[str, Any]:
    """清理卡死的 running/queued 水位线、回补任务及过期全局限流冷却，并检测 PG advisory lock。"""
    now = utc_now_naive()
    cutoff = now - timedelta(minutes=max(1, int(stale_minutes)))

    wm_rows = (
        await db.execute(
            text(
                "SELECT domain, status, updated_at FROM sync_ys_watermarks "
                "WHERE status IN ('running', 'queued')"
            )
        )
    ).mappings().all()

    stale_domains: list[str] = []
    for r in wm_rows:
        dom = str(r["domain"])
        if not force_all and is_background_sync_active(dom):
            continue
        if force_all or r["updated_at"] is None or r["updated_at"] < cutoff:
            stale_domains.append(dom)

    if stale_domains:
        await db.execute(
            text(
                """
                UPDATE sync_ys_watermarks
                SET status = 'partial',
                    last_error = :reason,
                    sync_started_at = NULL,
                    sync_phase = NULL,
                    progress_pages = NULL,
                    progress_total_pages = NULL,
                    progress_rows = NULL,
                    eta_seconds = NULL,
                    updated_at = :now
                WHERE domain = ANY(:domains)
                """
            ),
            {"reason": reason, "now": now, "domains": stale_domains},
        )

    bf_res = await db.execute(
        text(
            """
            UPDATE sync_ys_backfill_jobs
            SET status = 'failed',
                message = :reason,
                finished_at = :now,
                updated_at = :now
            WHERE status IN ('running', 'queued')
              AND (:force_all OR heartbeat_at IS NULL OR heartbeat_at < :cutoff)
            """
        ),
        {"reason": reason, "now": now, "force_all": force_all, "cutoff": cutoff},
    )
    cleaned_backfill_jobs = int(bf_res.rowcount or 0)

    # 重置异常偏远的全局限流冷却（例如关机/休眠或长惩罚遗留），避免重启后长时间空等
    rate_reset = False
    try:
        rl_res = await db.execute(
            text(
                """
                UPDATE sync_ys_rate_limit
                SET next_allowed_at = (clock_timestamp() AT TIME ZONE 'UTC'),
                    updated_at = (clock_timestamp() AT TIME ZONE 'UTC')
                WHERE id = 'global'
                  AND next_allowed_at > (clock_timestamp() AT TIME ZONE 'UTC') + interval '5 seconds'
                """
            )
        )
        rate_reset = bool((rl_res.rowcount or 0) > 0)
    except Exception:
        logger.debug("跳过 sync_ys_rate_limit 重置（表可能尚未初始化）")

    advisory_locks_count = 0
    try:
        advisory_locks_count = int(
            (
                await db.execute(
                    text(
                        "SELECT COUNT(*) FROM pg_locks "
                        "WHERE locktype = 'advisory' AND granted = true"
                    )
                )
            ).scalar()
            or 0
        )
    except Exception:
        advisory_locks_count = 0

    await db.commit()
    return {
        "cleaned_watermarks": stale_domains,
        "cleaned_watermarks_count": len(stale_domains),
        "cleaned_backfill_jobs_count": cleaned_backfill_jobs,
        "rate_limit_reset": rate_reset,
        "active_advisory_locks": advisory_locks_count,
        "checked_at": now.isoformat() + "Z",
        "message": (
            f"已清理 {len(stale_domains)} 个僵尸水位线、{cleaned_backfill_jobs} 个卡死回补任务"
            + ("，并重置限流冷却" if rate_reset else "")
            + (f"；当前 PG 残留 advisory lock={advisory_locks_count}" if advisory_locks_count else "")
        ),
    }


async def graceful_shutdown_sync_tasks(wait_seconds: float = 8.0) -> None:
    """服务关闭前向所有本进程同步任务发停止信号，等待安全退出并清理残留状态。"""
    active_domains = list(_ACTIVE_CANCEL_EVENTS.keys())
    for dom in active_domains:
        request_stop_domain(dom)
    tasks = [t for t in _ACTIVE_SYNC_TASKS.values() if not t.done()]
    if tasks:
        try:
            await asyncio.wait_for(asyncio.gather(*tasks, return_exceptions=True), timeout=wait_seconds)
        except asyncio.TimeoutError:
            for t in tasks:
                t.cancel()
    try:
        async with MainSessionLocal() as db:
            await cleanup_sync_zombies(
                db,
                force_all=True,
                stale_minutes=0,
                reason="服务正常停止，已保存断点并清理运行态",
            )
    except Exception:
        logger.warning("关闭前清理同步状态失败", exc_info=True)
'''


def patch_ys_sync(repo: Path) -> tuple[str, bool]:
    path = repo / "api/app/sync/ys_sync.py"
    text_in = path.read_text(encoding="utf-8")
    if MARKER in text_in:
        return str(path), False

    out = text_in

    # 1. 移除 fin_ar_event / fin_ap_event 的无效按月切片标记，并注入契约表
    out = replace_once(
        out,
        '''    "fin_ar_event": {
        "path": "/iuap-api-gateway/yonbip/EFI/arPublicEvent/list",
        "style": "efi_paged",
        "slice_backfill_by_month": True,
    },''',
        '''    "fin_ar_event": {
        "path": "/iuap-api-gateway/yonbip/EFI/arPublicEvent/list",
        "style": "efi_paged",
        "slice_backfill_by_month": False,
    },''',
        "ys_sync.fin_ar_event",
    )
    out = replace_once(
        out,
        '''    "fin_ap_event": {
        "path": "/iuap-api-gateway/yonbip/EFI/apPublicEvent/list",
        "style": "efi_paged",
        "slice_backfill_by_month": True,
    },''',
        '''    "fin_ap_event": {
        "path": "/iuap-api-gateway/yonbip/EFI/apPublicEvent/list",
        "style": "efi_paged",
        "slice_backfill_by_month": False,
    },''',
        "ys_sync.fin_ap_event",
    )
    out = replace_once(
        out,
        "# 一期遗留汇总镜像域（数据已由 sync_ys_records 对应能力单元承载，不直连 OpenAPI）",
        UNIT_INC_CONTRACT_BLOCK + "\n# 一期遗留汇总镜像域（数据已由 sync_ys_records 对应能力单元承载，不直连 OpenAPI）",
        "ys_sync.contract_map",
    )

    # 2. 修复 fetch_page：根据实测 filter_mode 构造请求（修复 scm_current_stock 999、project/warehouse 顶层 pubts、voucher 会计期间）
    out = replace_once(
        out,
        '''        elif style == "voucher_pager":
            payload = {
                **base_payload,
                "accbookCode": str(api_cfg.get("accbook_code") or "0001"),
                "pager": {"pageIndex": page, "pageSize": page_size},
            }''',
        '''        elif style == "voucher_pager":
            payload = {
                **base_payload,
                "accbookCode": str(api_cfg.get("accbook_code") or "0001"),
                "pager": {"pageIndex": page, "pageSize": page_size},
            }
            if cursor or start_time or end_time:
                now_cst = utc_now_naive() + timedelta(hours=8)
                cur_period = now_cst.strftime("%Y-%m")
                prev_period = _prev_month_ym(cur_period)
                payload["periodStart"] = (start_time[:7] if start_time and len(start_time) >= 7 else prev_period)
                payload["periodEnd"] = (end_time[:7] if end_time and len(end_time) >= 7 else cur_period)''',
        "ys_sync.voucher_period",
    )

    out = replace_once(
        out,
        '''        elif style == "page_pager":
            payload = {
                **base_payload,
                "page": {"pageIndex": page, "pageSize": page_size},
            }
            if pubts_start and pubts_end_lt:
                payload["simpleVOs"] = [
                    {"field": "pubts", "op": "egt", "value1": pubts_start},
                    {"field": "pubts", "op": "lt", "value1": pubts_end_lt},
                ]
            elif cursor and len(cursor) >= 10:
                payload["simpleVOs"] = [{"field": "pubts", "op": "egt", "value1": cursor}]
            if start_time:
                payload["startTime"] = start_time
            if end_time:
                payload["endTime"] = end_time
        else:
            payload = {
                **base_payload,
                "pageIndex": page,
                "pageSize": page_size,
            }
            if pubts_start and pubts_end_lt:
                payload["simpleVOs"] = [
                    {"field": "pubts", "op": "egt", "value1": pubts_start},
                    {"field": "pubts", "op": "lt", "value1": pubts_end_lt},
                ]
            elif cursor and len(cursor) >= 10:
                payload["simpleVOs"] = [{"field": "pubts", "op": "egt", "value1": cursor}]
            if start_time:
                payload["startTime"] = start_time
            if end_time:
                payload["endTime"] = end_time''',
        '''        elif style == "page_pager":
            contract = get_unit_inc_contract(domain)
            fmode = str(contract.get("filter_mode") or "full_only")
            payload = {
                **base_payload,
                "page": {"pageIndex": page, "pageSize": page_size},
            }
            if fmode == "pubts_simplevo":
                if pubts_start and pubts_end_lt:
                    payload["simpleVOs"] = [
                        {"field": "pubts", "op": "egt", "value1": pubts_start},
                        {"field": "pubts", "op": "lt", "value1": pubts_end_lt},
                    ]
                elif cursor and len(cursor) >= 10:
                    payload["simpleVOs"] = [{"field": "pubts", "op": "egt", "value1": cursor}]
            elif fmode == "top_pubts_range":
                now_cst_str = (utc_now_naive() + timedelta(hours=8)).strftime(FMT_DT)
                if pubts_start and pubts_end_lt:
                    payload["pubts"] = f"{pubts_start}~{pubts_end_lt}"
                elif cursor and len(cursor) >= 10:
                    payload["pubts"] = f"{cursor}~{now_cst_str}"
            if start_time and fmode != "full_only":
                payload["startTime"] = start_time
            if end_time and fmode != "full_only":
                payload["endTime"] = end_time
        else:
            contract = get_unit_inc_contract(domain)
            fmode = str(contract.get("filter_mode") or "pubts_simplevo")
            payload = {
                **base_payload,
                "pageIndex": page,
                "pageSize": page_size,
            }
            if fmode == "pubts_simplevo":
                if pubts_start and pubts_end_lt:
                    payload["simpleVOs"] = [
                        {"field": "pubts", "op": "egt", "value1": pubts_start},
                        {"field": "pubts", "op": "lt", "value1": pubts_end_lt},
                    ]
                elif cursor and len(cursor) >= 10:
                    payload["simpleVOs"] = [{"field": "pubts", "op": "egt", "value1": cursor}]
            elif fmode == "top_pubts_range":
                now_cst_str = (utc_now_naive() + timedelta(hours=8)).strftime(FMT_DT)
                if pubts_start and pubts_end_lt:
                    payload["pubts"] = f"{pubts_start}~{pubts_end_lt}"
                elif cursor and len(cursor) >= 10:
                    payload["pubts"] = f"{cursor}~{now_cst_str}"
            # full_only（如 scm_current_stock / master_material 等）严禁附带 simpleVOs(pubts)
            if start_time and fmode != "full_only":
                payload["startTime"] = start_time
            if end_time and fmode != "full_only":
                payload["endTime"] = end_time''',
        "ys_sync.fetch_page_filter_mode",
    )

    # 3. 支持 sync_strategy == "fast"（快通道热增量，无视 backfill_done，只拉近 72h 且最多 10 页）
    out = replace_once(
        out,
        '''        elif sync_strategy == "incremental":''',
        '''        elif sync_strategy == "fast":
            contract = get_unit_inc_contract(domain)
            if contract.get("channel") != "fast":
                skip_reason = (
                    f"归属 {contract.get('tier')} 类（{contract.get('channel')}），"
                    "白天快通道自动跳过，留待夜间低峰执行"
                )
            else:
                _setup_incremental(escalate=False)
                phase = "fast_incremental"
                # 快通道只保近 72 小时热增量，并与现有水位回溯 15 分钟取更近者，绝不被历史回填阻塞
                recent_72h = (now + timedelta(hours=8) - timedelta(hours=72)).strftime(FMT_DT)
                if not incremental_cursor or incremental_cursor < recent_72h:
                    incremental_cursor = recent_72h
                start_page = 1
                page_limit = min(page_limit, 10)
        elif sync_strategy == "incremental":''',
        "ys_sync.fast_strategy",
    )

    # 4. 追踪本轮实际拉取的最大 pubts（max_fetched_pubts），避免盲目用本地时间推游标漏数
    out = replace_once(
        out,
        '''        latest_cursor = current_cursor
        latest_remote_total: int | None = None''',
        '''        latest_cursor = current_cursor
        max_fetched_pubts: str | None = None
        latest_remote_total: int | None = None''',
        "ys_sync.init_max_pubts",
    )
    out = replace_once(
        out,
        '''                    records = page_data.get("records") or []
                    fetched_rows += len(records)''',
        '''                    records = page_data.get("records") or []
                    fetched_rows += len(records)
                    for rec in records:
                        p_val = str(rec.get("pubts") or "").strip()[:19]
                        if len(p_val) >= 19 and p_val <= run_start_cst:
                            if max_fetched_pubts is None or p_val > max_fetched_pubts:
                                max_fetched_pubts = p_val''',
        "ys_sync.track_max_pubts",
    )

    # 5. 关闭“自动退回全量重扫”死循环，并按 max_fetched_pubts 推进水位
    out = replace_once(
        out,
        '''                if (
                    probed_total is not None
                    and local_after < probed_total
                    and not already_reconciled
                ):
                    if is_slice_capable:
                        # 已完成首同步的切片表不再自动转全量切片；缺行由显式切片范围补采
                        latest_cursor = run_start_cst
                    else:
                        needs_full_rescan = True
                        if uc_exists:
                            await db.execute(
                                text(
                                    """
                                    UPDATE sync_ys_unit_configs
                                    SET backfill_done = false,
                                        backfill_next_page = 1,
                                        backfill_started_at = NULL,
                                        remote_total = :rt,
                                        updated_at = :now
                                    WHERE id = :domain
                                    """
                                ),
                                {"rt": probed_total, "now": utc_now_naive(), "domain": domain},
                            )
                else:
                    latest_cursor = run_start_cst''',
        '''                # [YS_SYNC_UPGRADE_V2] 严禁因 local_after < probed_total 自动重置 backfill_done=false 触发全量重扫；
                # 差异交由夜间对账处理，白天始终推进至本轮实际最大 pubts（无新行时温和推进至 run_start_cst）。
                advance_target = max_fetched_pubts or run_start_cst
                latest_cursor = _later_cursor(current_cursor, advance_target)''',
        "ys_sync.disable_auto_rescan_fast",
    )
    out = replace_once(
        out,
        '''            elif is_live and phase == "incremental":
                if completed_all_pages:
                    latest_cursor = run_start_cst
                if completed_all_pages and not fast_incremental:
                    eff_remote = (
                        latest_remote_total
                        if latest_remote_total is not None
                        else known_remote_total
                    )
                    if eff_remote is not None:
                        local_after = int(
                            (await db.execute(text(count_sql), {"domain": domain})).scalar() or 0
                        )
                        local_count = local_after
                        reconcile_meta = parse_reconcile_marker(bf_marker)
                        already_reconciled = (
                            reconcile_meta is not None and reconcile_meta[1] == eff_remote
                        )
                        if (
                            local_after < eff_remote
                            and not already_reconciled
                            and not is_slice_capable
                        ):
                            needs_full_rescan = True
                            if uc_exists:
                                await db.execute(
                                    text(
                                        """
                                        UPDATE sync_ys_unit_configs
                                        SET backfill_done = false,
                                            backfill_next_page = 1,
                                            backfill_started_at = NULL,
                                            remote_total = :rt,
                                            updated_at = :now
                                        WHERE id = :domain
                                        """
                                    ),
                                    {"rt": eff_remote, "now": utc_now_naive(), "domain": domain},
                                )
                                await db.commit()''',
        '''            elif is_live and phase in ("incremental", "fast_incremental"):
                if completed_all_pages:
                    advance_target = max_fetched_pubts or run_start_cst
                    latest_cursor = _later_cursor(current_cursor, advance_target)''',
        "ys_sync.disable_auto_rescan_inc",
    )

    # 6. 同步末尾追加僵尸清理与优雅关闭函数
    out = out.rstrip() + "\n" + ZOMBIE_FUNCTIONS_BLOCK + "\n"
    path.write_text(out, encoding="utf-8")
    return str(path), True


# ---------------------------------------------------------------------------
# 2. Rewrite api/app/sync/worker.py (快慢双通道调度 + 优雅退出防僵尸)
# ---------------------------------------------------------------------------
NEW_WORKER_PY = '''"""独立用友 YonSuite 同步 Worker 入口（快慢双通道 + 启停防僵尸治理）。"""
# [YS_SYNC_UPGRADE_V2]

import argparse
import asyncio
import logging
import os
import signal
import time
from datetime import datetime, timedelta, timezone
from typing import Any

from sqlalchemy import text

from app.core.config import settings
from app.db.database import MainSessionLocal, main_engine
from app.sync.ys_sync import (
    SYNC_CIRCUIT_BREAKER_DETAIL,
    YsMirrorSyncRunner,
    cleanup_sync_zombies,
    get_unit_inc_contract,
    graceful_shutdown_sync_tasks,
    redact_sensitive,
    utc_now_naive,
)

logger = logging.getLogger("ironman.sync.worker")
CST_TZ = timezone(timedelta(hours=8))

_WORKER_TICK_BUDGET_SECONDS = 240.0
_FAST_START_HOUR = int(os.getenv("YS_FAST_CHANNEL_START_HOUR", "7"))
_FAST_END_HOUR = int(os.getenv("YS_FAST_CHANNEL_END_HOUR", "22"))
_STOP_EVENT = asyncio.Event()


def _is_daytime_fast_window() -> bool:
    hour = datetime.now(CST_TZ).hour
    return _FAST_START_HOUR <= hour < _FAST_END_HOUR


async def run_worker_once(*, channel_override: str = "auto") -> dict[str, Any]:
    """执行单轮到期同步单元扫描：白天仅跑快通道（保近 72h 新单），夜间跑慢通道与补采。"""
    if not settings.YS_SYNC_ENABLED:
        logger.warning("Worker skipped: %s", SYNC_CIRCUIT_BREAKER_DETAIL)
        return {
            "skipped": True,
            "reason": SYNC_CIRCUIT_BREAKER_DETAIL,
            "processed_units": [],
        }

    started = time.monotonic()
    now = utc_now_naive()
    processed: list[dict[str, Any]] = []
    runner = YsMirrorSyncRunner()

    active_channel = (
        channel_override
        if channel_override in ("fast", "slow")
        else ("fast" if _is_daytime_fast_window() else "slow")
    )

    async with MainSessionLocal() as db:
        await db.execute(
            text(
                "UPDATE sync_ys_settings SET worker_heartbeat_at = :now WHERE id = 'default'"
            ),
            {"now": now},
        )
        await db.commit()
        # 每轮扫描前自动清理超时 5 分钟以上的无主僵尸状态（适配开发环境关机/休眠）
        zombie_info = await cleanup_sync_zombies(
            db,
            force_all=False,
            stale_minutes=5,
            reason="Worker 巡检发现超时无主同步任务，已自动释放",
        )
        if zombie_info["cleaned_watermarks_count"] > 0:
            logger.warning("Worker auto-cleaned zombies: %s", zombie_info["message"])

        due_rows = (
            await db.execute(
                text(
                    """
                    SELECT id, interval_minutes
                    FROM sync_ys_unit_configs
                    WHERE auto_sync_enabled = true
                      AND (next_run_at IS NULL OR next_run_at <= :now)
                    ORDER BY COALESCE(last_run_at, TIMESTAMP '1970-01-01') ASC
                    LIMIT 40
                    """
                ),
                {"now": now},
            )
        ).mappings().all()

    # 按实测分级与拓扑优先级（锚点优先）排序并过滤通道
    ranked_rows: list[tuple[int, dict[str, Any], dict[str, Any]]] = []
    for row in due_rows:
        uk = str(row["id"])
        contract = get_unit_inc_contract(uk)
        if active_channel == "fast" and contract.get("channel") != "fast":
            continue
        ranked_rows.append((int(contract.get("priority", 90)), dict(row), contract))
    ranked_rows.sort(key=lambda item: item[0])

    for _prio, row, contract in ranked_rows[:12]:
        if _STOP_EVENT.is_set():
            logger.info("Worker received stop signal, exiting tick cleanly")
            break
        if time.monotonic() - started >= _WORKER_TICK_BUDGET_SECONDS and processed:
            break

        unit_key = str(row["id"])
        interval_min = max(5, int(row["interval_minutes"] or 60))
        strategy = "fast" if active_channel == "fast" else "incremental"
        try:
            async with MainSessionLocal() as db:
                res = await runner.run_unit_sync(
                    db,
                    domain=unit_key,
                    sync_strategy=strategy,
                    operator_id=f"ys-sync-worker:{active_channel}",
                    should_stop=_STOP_EVENT.is_set,
                )
                has_more = bool(res.get("has_more"))
                # 快通道默认最高 15 分钟一轮，慢通道按配置间隔；未完续拉 1 分钟后继续
                eff_interval = min(interval_min, 15) if active_channel == "fast" else interval_min
                next_run = utc_now_naive() + (
                    timedelta(minutes=1) if (has_more and active_channel != "fast") else timedelta(minutes=eff_interval)
                )
                await db.execute(
                    text(
                        """
                        UPDATE sync_ys_unit_configs
                        SET last_run_at = :now,
                            next_run_at = :next_run,
                            last_run_message = :msg,
                            updated_at = :now
                        WHERE id = :unit_key
                        """
                    ),
                    {
                        "now": utc_now_naive(),
                        "next_run": next_run,
                        "msg": f"[{active_channel}/{contract.get('tier')}] {str(res.get('message') or '')}"[:500],
                        "unit_key": unit_key,
                    },
                )
                await db.commit()
                processed.append(res)
        except Exception as exc:  # noqa: BLE001
            err_msg = redact_sensitive(str(getattr(exc, "detail", None) or exc))[:500]
            logger.warning("Worker unit %s (%s) failed: %s", unit_key, active_channel, err_msg)
            retry_minutes = max(5, min(interval_min, 15))
            try:
                async with MainSessionLocal() as db:
                    await db.execute(
                        text(
                            """
                            UPDATE sync_ys_unit_configs
                            SET last_run_at = :now,
                                next_run_at = :next_run,
                                last_run_message = :msg,
                                updated_at = :now
                            WHERE id = :unit_key
                            """
                        ),
                        {
                            "now": utc_now_naive(),
                            "next_run": utc_now_naive() + timedelta(minutes=retry_minutes),
                            "msg": f"[{active_channel}] 自动同步失败（{retry_minutes} 分钟后重试）: {err_msg}"[:500],
                            "unit_key": unit_key,
                        },
                    )
                    await db.commit()
            except Exception:
                logger.exception("Worker failed to persist retry schedule for %s", unit_key)
            processed.append(
                {
                    "domain": unit_key,
                    "status": "failed",
                    "has_more": False,
                    "message": err_msg,
                }
            )

    return {
        "skipped": False,
        "mode": runner.mode,
        "channel": active_channel,
        "processed_units": processed,
    }


def _install_signal_handlers() -> None:
    def _handle(signum: int, _frame: Any) -> None:
        logger.info("Worker caught signal %s, initiating graceful shutdown...", signum)
        _STOP_EVENT.set()

    for sig in (signal.SIGINT, signal.SIGTERM):
        try:
            signal.signal(sig, _handle)
        except Exception:
            pass


async def run_worker_loop(*, once: bool = False, channel: str = "auto") -> None:
    logging.basicConfig(
        level=logging.INFO,
        format="%(asctime)s [%(levelname)s] %(name)s: %(message)s",
    )
    _install_signal_handlers()
    poll_seconds = max(10, settings.YS_WORKER_POLL_SECONDS)
    logger.info(
        "Starting Ironman YonSuite sync worker (node_env=%s, enabled=%s, mode=%s, channel=%s, fast_window=%02d:00-%02d:00 CST)",
        settings.NODE_ENV,
        settings.YS_SYNC_ENABLED,
        settings.YS_SYNC_MODE,
        channel,
        _FAST_START_HOUR,
        _FAST_END_HOUR,
    )
    try:
        while not _STOP_EVENT.is_set():
            try:
                result = await run_worker_once(channel_override=channel)
                if result.get("skipped"):
                    logger.info(
                        "Sync worker in safe standby (YS_SYNC_ENABLED=false); sleeping %ss",
                        poll_seconds,
                    )
                else:
                    logger.info(
                        "Worker tick [%s] finished: %s units processed",
                        result.get("channel", channel),
                        len(result.get("processed_units", [])),
                    )
            except Exception:
                logger.exception("Worker tick encountered an unexpected error")
                if once:
                    raise
            if once or _STOP_EVENT.is_set():
                break
            try:
                await asyncio.wait_for(_STOP_EVENT.wait(), timeout=poll_seconds)
            except asyncio.TimeoutError:
                pass
    finally:
        await graceful_shutdown_sync_tasks(wait_seconds=5.0)
        await main_engine.dispose()


def main() -> None:
    parser = argparse.ArgumentParser(description="Ironman YonSuite Sync Standalone Worker")
    parser.add_argument("--once", action="store_true", help="Run a single worker tick and exit")
    parser.add_argument(
        "--channel",
        choices=("auto", "fast", "slow"),
        default="auto",
        help="调度通道：auto(白天快/夜间慢) | fast(仅快通道) | slow(慢通道补采)",
    )
    args = parser.parse_args()
    asyncio.run(run_worker_loop(once=args.once, channel=args.channel))


if __name__ == "__main__":
    main()
'''


def patch_worker(repo: Path) -> tuple[str, bool]:
    path = repo / "api/app/sync/worker.py"
    if MARKER in path.read_text(encoding="utf-8"):
        return str(path), False
    path.write_text(NEW_WORKER_PY, encoding="utf-8")
    return str(path), True


# ---------------------------------------------------------------------------
# 3. Patch api/app/main.py (启动自动清僵尸 + 关闭优雅释放)
# ---------------------------------------------------------------------------
def patch_main(repo: Path) -> tuple[str, bool]:
    path = repo / "api/app/main.py"
    text_in = path.read_text(encoding="utf-8")
    if MARKER in text_in:
        return str(path), False

    out = replace_once(
        text_in,
        "from app.db.database import main_engine, ys_mirror_engine",
        '''# [YS_SYNC_UPGRADE_V2]
from app.db.database import MainSessionLocal, main_engine, ys_mirror_engine
from app.sync.ys_sync import cleanup_sync_zombies, graceful_shutdown_sync_tasks''',
        "main.imports",
    )
    out = replace_once(
        out,
        '''    scheduler_handle = start_scheduler()
    dt_sync_task = start_dingtalk_sync_scheduler()
    try:
        yield
    finally:
        await stop_dingtalk_sync_scheduler(dt_sync_task)
        await stop_scheduler(scheduler_handle)
        await main_engine.dispose()''',
        '''    try:
        async with MainSessionLocal() as db:
            await cleanup_sync_zombies(
                db,
                force_all=False,
                stale_minutes=2,
                reason="API 服务启动自动清理残留僵尸同步状态",
            )
    except Exception:
        pass
    scheduler_handle = start_scheduler()
    dt_sync_task = start_dingtalk_sync_scheduler()
    try:
        yield
    finally:
        await graceful_shutdown_sync_tasks(wait_seconds=6.0)
        await stop_dingtalk_sync_scheduler(dt_sync_task)
        await stop_scheduler(scheduler_handle)
        await main_engine.dispose()''',
        "main.lifespan",
    )
    path.write_text(out, encoding="utf-8")
    return str(path), True


# ---------------------------------------------------------------------------
# 4. Patch api/app/schemas/sync.py
# ---------------------------------------------------------------------------
def patch_schemas(repo: Path) -> tuple[str, bool]:
    path = repo / "api/app/schemas/sync.py"
    text_in = path.read_text(encoding="utf-8")
    if MARKER in text_in:
        return str(path), False

    out = replace_once(
        text_in,
        '''    isolated_count: int = 0
    frozen_count: int = 0''',
        '''    isolated_count: int = 0
    frozen_count: int = 0
    # [YS_SYNC_UPGRADE_V2] 实测接口增量分级与归属通道
    inc_tier: str = "A"
    inc_filter_mode: str = "pubts_simplevo"
    sync_channel: str = "fast"''',
        "schemas.watermark_fields",
    )
    out = replace_once(
        out,
        '    mode: Literal["incremental", "full", "range", "diff"] = "incremental"',
        '    mode: Literal["incremental", "full", "range", "diff", "fast"] = "incremental"',
        "schemas.trigger_mode",
    )
    out = out.rstrip() + '''


class SyncFastChannelTriggerResponse(SyncBaseModel):
    queued_units: list[str] = Field(default_factory=list)
    skipped_units: list[str] = Field(default_factory=list)
    total_queued: int = 0
    message: str


class SyncZombieCleanupResponse(SyncBaseModel):
    cleaned_watermarks: list[str] = Field(default_factory=list)
    cleaned_watermarks_count: int = 0
    cleaned_backfill_jobs_count: int = 0
    rate_limit_reset: bool = False
    active_advisory_locks: int = 0
    checked_at: str
    message: str
'''
    path.write_text(out, encoding="utf-8")
    return str(path), True


# ---------------------------------------------------------------------------
# 5. Patch api/app/services/sync_service.py
# ---------------------------------------------------------------------------
def patch_sync_service(repo: Path) -> tuple[str, bool]:
    path = repo / "api/app/services/sync_service.py"
    text_in = path.read_text(encoding="utf-8")
    if MARKER in text_in:
        return str(path), False

    out = replace_once(
        text_in,
        "    UNIT_API_CONFIG_MAP,",
        "    UNIT_API_CONFIG_MAP,\n    get_unit_inc_contract,  # [YS_SYNC_UPGRADE_V2]",
        "sync_service.import",
    )
    out = replace_once(
        out,
        "    stale_cutoff = utc_now_naive() - timedelta(minutes=10)",
        "    stale_cutoff = utc_now_naive() - timedelta(minutes=5)",
        "sync_service.stale_cutoff",
    )
    out = replace_once(
        out,
        '''                isolated_count=isolated_cnt,
                frozen_count=frozen_cnt,
            )''',
        '''                isolated_count=isolated_cnt,
                frozen_count=frozen_cnt,
                inc_tier=str(get_unit_inc_contract(domain_key).get("tier") or "D"),
                inc_filter_mode=str(get_unit_inc_contract(domain_key).get("filter_mode") or "full_only"),
                sync_channel=str(get_unit_inc_contract(domain_key).get("channel") or "night_slow"),
            )''',
        "sync_service.watermark_contract_fields",
    )
    path.write_text(out, encoding="utf-8")
    return str(path), True


# ---------------------------------------------------------------------------
# 6. Patch api/app/routers/sync.py
# ---------------------------------------------------------------------------
def patch_router(repo: Path) -> tuple[str, bool]:
    path = repo / "api/app/routers/sync.py"
    text_in = path.read_text(encoding="utf-8")
    if MARKER in text_in:
        return str(path), False

    out = replace_once(
        text_in,
        "    SyncStopResponse,",
        '''    SyncFastChannelTriggerResponse,
    SyncStopResponse,
    SyncZombieCleanupResponse,''',
        "router.schema_imports",
    )
    out = replace_once(
        text_in,
        "    request_stop_domain,",
        '''    cleanup_sync_zombies,
    list_fast_channel_units,
    request_stop_domain,  # [YS_SYNC_UPGRADE_V2]''',
        "router.ys_sync_imports",
    )
    out = out.rstrip() + '''


@router.post(
    "/fast-channel/trigger",
    response_model=SyncFastChannelTriggerResponse,
    summary="一键按拓扑顺序触发白天快通道热增量（仅近 72h 变更，跳过慢表）",
)
async def trigger_fast_channel_sync(
    db: AsyncSession = Depends(get_main_db),
    user: dict = Depends(require_roles("admin")),
) -> SyncFastChannelTriggerResponse:
    assert_sync_enabled()
    fast_units = list_fast_channel_units()
    queued: list[str] = []
    skipped: list[str] = []
    operator = str(user.get("sub") or "admin")
    for uk in fast_units:
        res = await launch_background_unit_sync(
            db,
            domain=uk,
            sync_strategy="fast",
            max_pages=10,
            operator_id=f"{operator}:fast-channel",
        )
        if res.get("status") in ("queued", "running"):
            queued.append(uk)
        else:
            skipped.append(uk)
    return SyncFastChannelTriggerResponse(
        queued_units=queued,
        skipped_units=skipped,
        total_queued=len(queued),
        message=f"已按锚点优先顺序将 {len(queued)} 个快通道单元加入近 72h 热增量队列（跳过慢表）",
    )


@router.post(
    "/zombies/cleanup",
    response_model=SyncZombieCleanupResponse,
    summary="一键检测并清理僵尸同步任务（running/queued 水位线、卡死回补与过期限流冷却）",
)
async def cleanup_zombies_endpoint(
    force_all: bool = False,
    db: AsyncSession = Depends(get_main_db),
    _user: dict = Depends(require_roles("admin")),
) -> SyncZombieCleanupResponse:
    result = await cleanup_sync_zombies(
        db,
        force_all=force_all,
        stale_minutes=2,
        reason="管理员手动执行僵尸任务清理，已释放运行态并保留断点",
    )
    return SyncZombieCleanupResponse(**result)
'''
    path.write_text(out, encoding="utf-8")
    return str(path), True


# ---------------------------------------------------------------------------
# 7. Patch Frontend (web/src/api/sync.ts, index.tsx, SyncWatermarksTab.tsx)
# ---------------------------------------------------------------------------
def patch_web_api_sync(repo: Path) -> tuple[str, bool]:
    path = repo / "web/src/api/sync.ts"
    text_in = path.read_text(encoding="utf-8")
    if TS_MARKER in text_in:
        return str(path), False

    out = replace_once(
        text_in,
        '''  readonly isolated_count?: number;
  readonly frozen_count?: number;''',
        '''  readonly isolated_count?: number;
  readonly frozen_count?: number;
  // [YS_SYNC_UPGRADE_V2]
  readonly inc_tier?: "A" | "B" | "C" | "D" | string;
  readonly inc_filter_mode?: string;
  readonly sync_channel?: "fast" | "night_slow" | "snapshot" | string;''',
        "web.sync_ts.fields",
    )
    out = out.rstrip() + '''

// [YS_SYNC_UPGRADE_V2]
export interface SyncFastChannelTriggerResponse {
  readonly queued_units: readonly string[];
  readonly skipped_units: readonly string[];
  readonly total_queued: number;
  readonly message: string;
}

export interface SyncZombieCleanupResponse {
  readonly cleaned_watermarks: readonly string[];
  readonly cleaned_watermarks_count: number;
  readonly cleaned_backfill_jobs_count: number;
  readonly rate_limit_reset: boolean;
  readonly active_advisory_locks: number;
  readonly checked_at: string;
  readonly message: string;
}

export async function triggerFastChannelApi(): Promise<SyncFastChannelTriggerResponse> {
  const res = await authFetch("/api/sync/fast-channel/trigger", { method: "POST" });
  return parseJsonOrThrow<SyncFastChannelTriggerResponse>(res);
}

export async function cleanupSyncZombiesApi(
  forceAll = false,
): Promise<SyncZombieCleanupResponse> {
  const res = await authFetch(
    `/api/sync/zombies/cleanup?force_all=${forceAll ? "true" : "false"}`,
    { method: "POST" },
  );
  return parseJsonOrThrow<SyncZombieCleanupResponse>(res);
}
'''
    path.write_text(out, encoding="utf-8")
    return str(path), True


def patch_web_sync_index(repo: Path) -> tuple[str, bool]:
    path = repo / "web/src/pages/sync/index.tsx"
    text_in = path.read_text(encoding="utf-8")
    if TS_MARKER in text_in:
        return str(path), False

    out = replace_once(
        text_in,
        '''  ShieldAlert,
  ShieldCheck,
} from "lucide-react";''',
        '''  ShieldAlert,
  ShieldCheck,
  Wrench,
  Zap,
} from "lucide-react";''',
        "web.index.icons",
    )
    out = replace_once(
        out,
        'import { useSyncStatusQuery } from "../../api/sync";',
        '''// [YS_SYNC_UPGRADE_V2]
import {
  cleanupSyncZombiesApi,
  triggerFastChannelApi,
  useSyncStatusQuery,
} from "../../api/sync";''',
        "web.index.api_import",
    )
    out = replace_once(
        out,
        "  const [joinExportOpen, setJoinExportOpen] = useState(false);",
        '''  const [joinExportOpen, setJoinExportOpen] = useState(false);
  const [opsBusy, setOpsBusy] = useState<"fast" | "zombie" | null>(null);
  const [opsBanner, setOpsBanner] = useState<string | null>(null);

  const handleFastChannel = async () => {
    setOpsBusy("fast");
    setOpsBanner(null);
    try {
      const res = await triggerFastChannelApi();
      setOpsBanner(res.message);
      void statusQuery.refetch();
    } catch (err) {
      setOpsBanner(`快通道触发失败：${err instanceof Error ? err.message : String(err)}`);
    } finally {
      setOpsBusy(null);
    }
  };

  const handleCleanupZombies = async () => {
    setOpsBusy("zombie");
    setOpsBanner(null);
    try {
      const res = await cleanupSyncZombiesApi(false);
      setOpsBanner(res.message);
      void statusQuery.refetch();
    } catch (err) {
      setOpsBanner(`僵尸清理失败：${err instanceof Error ? err.message : String(err)}`);
    } finally {
      setOpsBusy(null);
    }
  };''',
        "web.index.handlers",
    )
    out = replace_once(
        out,
        '''        <div className="flex flex-wrap items-center gap-2">
          <Button
            variant="outline"
            size="sm"
            onClick={() => void statusQuery.refetch()}''',
        '''        <div className="flex flex-wrap items-center gap-2">
          <Button
            variant="default"
            size="sm"
            disabled={!statusData?.enabled || opsBusy !== null}
            onClick={() => void handleFastChannel()}
            title="按锚点优先顺序触发全部快通道单元（近 72h 热增量，跳过慢表）"
          >
            <Zap className="size-3.5" />
            {opsBusy === "fast" ? "快通道入队中..." : "一键快通道 (近72h)"}
          </Button>
          <Button
            variant="outline"
            size="sm"
            disabled={opsBusy !== null}
            onClick={() => void handleCleanupZombies()}
            title="清理开发环境休眠/重启残留的僵尸 running/queued 任务与过期限流冷却"
          >
            <Wrench className="size-3.5" />
            {opsBusy === "zombie" ? "清理中..." : "清理僵尸任务"}
          </Button>
          <Button
            variant="outline"
            size="sm"
            onClick={() => void statusQuery.refetch()}''',
        "web.index.buttons",
    )
    out = replace_once(
        out,
        "      {/* 下游消费影响提示（待同步/口径差异时自动提示受影响看板与 MRP 模块） */}",
        '''      {opsBanner && (
        <Alert>
          <ShieldCheck className="size-4" />
          <AlertTitle>同步运维操作结果</AlertTitle>
          <AlertDescription>{opsBanner}</AlertDescription>
        </Alert>
      )}

      {/* 下游消费影响提示（待同步/口径差异时自动提示受影响看板与 MRP 模块） */}''',
        "web.index.banner",
    )
    path.write_text(out, encoding="utf-8")
    return str(path), True


def patch_web_watermarks_tab(repo: Path) -> tuple[str, bool]:
    path = repo / "web/src/pages/sync/SyncWatermarksTab.tsx"
    text_in = path.read_text(encoding="utf-8")
    if TS_MARKER in text_in:
        return str(path), False

    out = replace_once(
        text_in,
        '''                            <span
                              className={`rounded border px-1 py-0.5 ${CATEGORY_BADGE_TONES[wm.sync_category ?? "master_data"] ?? CATEGORY_BADGE_TONES.master_data}`}
                              title={wm.dependency_hint || "Table Sync Registry 分类"}
                            >
                              {CATEGORY_LABELS[wm.sync_category ?? "master_data"] ?? wm.sync_category}
                            </span>''',
        '''                            {/* // [YS_SYNC_UPGRADE_V2] */}
                            <span
                              className={`rounded border px-1 py-0.5 ${CATEGORY_BADGE_TONES[wm.sync_category ?? "master_data"] ?? CATEGORY_BADGE_TONES.master_data}`}
                              title={wm.dependency_hint || "Table Sync Registry 分类"}
                            >
                              {CATEGORY_LABELS[wm.sync_category ?? "master_data"] ?? wm.sync_category}
                            </span>
                            {wm.inc_tier && (
                              <span
                                className={`rounded border px-1 py-0.5 font-mono ${
                                  wm.sync_channel === "fast"
                                    ? "border-emerald-300 bg-emerald-50 text-emerald-700 dark:border-emerald-700 dark:bg-emerald-950/40 dark:text-emerald-300"
                                    : wm.sync_channel === "night_slow"
                                      ? "border-amber-300 bg-amber-50 text-amber-700 dark:border-amber-700 dark:bg-amber-950/40 dark:text-amber-300"
                                      : "border-slate-300 bg-slate-50 text-slate-600 dark:border-slate-700 dark:bg-slate-900 dark:text-slate-300"
                                }`}
                                title={`实测增量分级：${wm.inc_tier}类 | 过滤模式：${wm.inc_filter_mode ?? "unknown"} | 通道：${wm.sync_channel ?? "unknown"}`}
                              >
                                {wm.inc_tier}类·
                                {wm.sync_channel === "fast"
                                  ? "快通道"
                                  : wm.sync_channel === "night_slow"
                                    ? "夜间慢通道"
                                    : "快照"}
                              </span>
                            )}''',
        "web.watermarks.tier_badge",
    )
    path.write_text(out, encoding="utf-8")
    return str(path), True


# ---------------------------------------------------------------------------
# 8. Create scripts/dev_sync_ctl.sh (开发环境防僵尸启停脚本)
# ---------------------------------------------------------------------------
DEV_SYNC_CTL_SH = r'''#!/usr/bin/env bash
# ironman-plat 开发/测试环境防僵尸启停与巡检脚本
# 专治非 24 小时开发机（WSL2/Linux）休眠、关机、强杀导致的残留 Worker 进程与僵尸锁问题。
set -euo pipefail

REPO_ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
API_DIR="${REPO_ROOT}/api"
PID_DIR="${REPO_ROOT}/.run"
LOG_DIR="${REPO_ROOT}/.run/logs"
mkdir -p "${PID_DIR}" "${LOG_DIR}"

API_PID_FILE="${PID_DIR}/ironman-api.pid"
WORKER_PID_FILE="${PID_DIR}/ironman-worker.pid"

cleanup_db_zombies() {
  echo "[STEP] 清理数据库残留僵尸水位线 / 回补任务 / 过期限流冷却..."
  (cd "${API_DIR}" && uv run python - <<'PY'
import asyncio, json
from app.db.database import MainSessionLocal, main_engine
from app.sync.ys_sync import cleanup_sync_zombies

async def main():
    async with MainSessionLocal() as db:
        res = await cleanup_sync_zombies(db, force_all=True, stale_minutes=0, reason="dev_sync_ctl 启停自动清理僵尸状态")
        print(json.dumps(res, ensure_ascii=False, indent=2))
    await main_engine.dispose()

asyncio.run(main())
PY
  )
}

kill_orphan_procs() {
  echo "[STEP] 检查并优雅终止残留的 app.sync.worker / uvicorn 进程..."
  pkill -TERM -f "python.*app\.sync\.worker" 2>/dev/null || true
  pkill -TERM -f "uvicorn app\.main:app" 2>/dev/null || true
  sleep 2
  pkill -KILL -f "python.*app\.sync\.worker" 2>/dev/null || true
  rm -f "${API_PID_FILE}" "${WORKER_PID_FILE}"
}

cmd_start() {
  kill_orphan_procs
  cleanup_db_zombies
  echo "[STEP] 启动 FastAPI (127.0.0.1:8000)..."
  (cd "${API_DIR}" && nohup uv run uvicorn app.main:app --host 127.0.0.1 --port 8000 > "${LOG_DIR}/api.log" 2>&1 & echo $! > "${API_PID_FILE}")
  sleep 2
  echo "[STEP] 启动 YonSuite Sync Worker (auto 快慢双通道)..."
  (cd "${API_DIR}" && nohup uv run python -m app.sync.worker --channel auto > "${LOG_DIR}/worker.log" 2>&1 & echo $! > "${WORKER_PID_FILE}")
  sleep 1
  cmd_status
}

cmd_stop() {
  echo "[STEP] 发送 SIGTERM 优雅停止 Worker 与 API..."
  for pf in "${WORKER_PID_FILE}" "${API_PID_FILE}"; do
    if [[ -f "${pf}" ]]; then
      pid="$(cat "${pf}")"
      if kill -0 "${pid}" 2>/dev/null; then
        kill -TERM "${pid}" 2>/dev/null || true
      fi
    fi
  done
  sleep 3
  kill_orphan_procs
  cleanup_db_zombies
  echo "[DONE] 已安全停止，零僵尸进程与残留运行态。"
}

cmd_status() {
  echo "=== 进程状态 ==="
  pgrep -af "uvicorn app\.main:app|app\.sync\.worker" || echo "(无运行中进程)"
  echo ""
  echo "=== 数据库同步健康状态 ==="
  (cd "${API_DIR}" && uv run python - <<'PY'
import asyncio
from sqlalchemy import text
from app.db.database import MainSessionLocal, main_engine

async def main():
    async with MainSessionLocal() as db:
        hb = (await db.execute(text("SELECT worker_heartbeat_at FROM sync_ys_settings WHERE id='default'"))).scalar()
        inflight = (await db.execute(text("SELECT domain, status, updated_at FROM sync_ys_watermarks WHERE status IN ('running','queued')"))).mappings().all()
        locks = (await db.execute(text("SELECT COUNT(*) FROM pg_locks WHERE locktype='advisory' AND granted=true"))).scalar()
        latest = (await db.execute(text("SELECT domain, cursor, last_synced_at, status FROM sync_ys_watermarks WHERE domain IN ('sales_order','scm_purchase_order','mfg_bom','fin_payment') ORDER BY domain"))).mappings().all()
        print(f"Worker 心跳: {hb}")
        print(f"PG Advisory Locks: {locks}")
        print(f"当前 running/queued 数: {len(inflight)}")
        for r in inflight:
            print(f"  - {r['domain']}: {r['status']} (updated={r['updated_at']})")
        print("核心 A 类表最新水位:")
        for r in latest:
            print(f"  - {r['domain']:<20} status={r['status']:<10} cursor={r['cursor']} synced={r['last_synced_at']}")
    await main_engine.dispose()

asyncio.run(main())
PY
  )
}

case "${1:-status}" in
  start) cmd_start ;;
  stop) cmd_stop ;;
  restart) cmd_stop && cmd_start ;;
  cleanup) kill_orphan_procs && cleanup_db_zombies ;;
  status) cmd_status ;;
  *)
    echo "用法: $0 {start|stop|restart|status|cleanup}"
    exit 2
    ;;
esac
'''


def write_dev_ctl(repo: Path) -> tuple[str, bool]:
    path = repo / "scripts/dev_sync_ctl.sh"
    path.parent.mkdir(parents=True, exist_ok=True)
    if path.exists() and path.read_text(encoding="utf-8") == DEV_SYNC_CTL_SH:
        return str(path), False
    path.write_text(DEV_SYNC_CTL_SH, encoding="utf-8")
    path.chmod(path.stat().st_mode | stat.S_IXUSR | stat.S_IXGRP | stat.S_IXOTH)
    return str(path), True


TARGET_FILES = [
    "api/app/sync/ys_sync.py",
    "api/app/sync/worker.py",
    "api/app/main.py",
    "api/app/schemas/sync.py",
    "api/app/services/sync_service.py",
    "api/app/routers/sync.py",
    "web/src/api/sync.ts",
    "web/src/pages/sync/index.tsx",
    "web/src/pages/sync/SyncWatermarksTab.tsx",
]


def backup_files(repo: Path) -> Path:
    stamp = datetime.now().strftime("%Y%m%d_%H%M%S")
    bak_dir = repo / f".bak_ys_upgrade_{stamp}"
    for rel in TARGET_FILES:
        src = repo / rel
        if src.exists():
            dst = bak_dir / rel
            dst.parent.mkdir(parents=True, exist_ok=True)
            shutil.copy2(src, dst)
    return bak_dir


def rollback_latest(repo: Path) -> int:
    baks = sorted(repo.glob(".bak_ys_upgrade_*"), reverse=True)
    if not baks:
        print("未找到任何 .bak_ys_upgrade_* 备份目录，无法回滚。", file=sys.stderr)
        return 1
    latest = baks[0]
    for rel in TARGET_FILES:
        src = latest / rel
        if src.exists():
            shutil.copy2(src, repo / rel)
            print(f"[ROLLBACK] 恢复 {rel}")
    print(f"[DONE] 已回滚至备份：{latest}")
    return 0


def main() -> int:
    parser = argparse.ArgumentParser(description="ironman-plat YonSuite 同步全栈升级脚本")
    parser.add_argument("--repo", default=".", help="ironman-plat 仓库根目录路径")
    parser.add_argument("--dry-run", action="store_true", help="仅检查文件是否存在，不修改磁盘")
    parser.add_argument("--rollback", action="store_true", help="从最近一次备份回滚所有修改")
    args = parser.parse_args()

    repo = Path(args.repo).resolve()
    if args.rollback:
        return rollback_latest(repo)

    missing = [rel for rel in TARGET_FILES if not (repo / rel).is_file()]
    if missing:
        print("错误：仓库路径下缺少以下目标文件，请确认 --repo 指向 ironman-plat 根目录：", file=sys.stderr)
        for m in missing:
            print(f"  - {m}", file=sys.stderr)
        return 2

    if args.dry_run:
        print(f"[DRY-RUN] 仓库校验通过：{repo}")
        print(f"[DRY-RUN] 将升级 {len(TARGET_FILES)} 个前后端文件，并新增 scripts/dev_sync_ctl.sh")
        return 0

    bak_dir = backup_files(repo)
    print(f"[BACKUP] 已自动备份原文件至：{bak_dir}")

    patchers = [
        ("ys_sync.py", patch_ys_sync),
        ("worker.py", patch_worker),
        ("main.py", patch_main),
        ("schemas/sync.py", patch_schemas),
        ("sync_service.py", patch_sync_service),
        ("routers/sync.py", patch_router),
        ("web/api/sync.ts", patch_web_api_sync),
        ("web/sync/index.tsx", patch_web_sync_index),
        ("web/SyncWatermarksTab.tsx", patch_web_watermarks_tab),
        ("scripts/dev_sync_ctl.sh", write_dev_ctl),
    ]

    try:
        for name, fn in patchers:
            fpath, changed = fn(repo)
            status = "UPDATED" if changed else "ALREADY_APPLIED"
            print(f"  [{status:<15}] {name} -> {fpath}")
    except Exception as exc:
        print(f"\n[ERROR] 升级失败：{exc}\n正在自动回滚...", file=sys.stderr)
        rollback_latest(repo)
        return 1

    print("\n[SUCCESS] 全栈升级完成！建议按以下步骤验证：")
    print("  1. 后端语法与单测：cd api && uv run ruff check . && uv run pytest -q tests/test_sync_control.py")
    print("  2. 前端构建校验：cd web && pnpm build")
    print("  3. 开发环境防僵尸启动：./scripts/dev_sync_ctl.sh start")
    print("  4. 状态巡检与清理：./scripts/dev_sync_ctl.sh status / ./scripts/dev_sync_ctl.sh stop")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())