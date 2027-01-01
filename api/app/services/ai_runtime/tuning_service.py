"""数字员工调优台服务：配置版本快照与回滚、审批纠偏幂等沉淀 Few-Shot（上限 10 条）、30 天诊断与确定性建议。"""

from __future__ import annotations

import json
import re
import uuid
from datetime import UTC, datetime, timedelta
from typing import Any

from fastapi import HTTPException, status
from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncSession

from app.schemas.digital_employees import (
    DigitalEmployeeItem,
    EmployeeDiagnosticsResponse,
    EmployeeRevisionItem,
    EmployeeRevisionListResponse,
    PromoteFewShotRequest,
    PromoteFewShotResponse,
    TuningRecommendation,
)

MAX_FEW_SHOT_EXAMPLES = 10
_SENSITIVE_SOURCE_RE = re.compile(r"[^\s'\"<>]+\.(?:dwg|dxf|sldprt|sldasm|slddrw)", re.IGNORECASE)


def _utc_now_naive() -> datetime:
    return datetime.now(UTC).replace(tzinfo=None)


def _iso(val: Any) -> str:
    if val is None:
        return ""
    if isinstance(val, datetime):
        return val.isoformat()
    return str(val)


def _parse_list_any(raw: Any) -> list[Any]:
    if isinstance(raw, list):
        return list(raw)
    if isinstance(raw, str):
        try:
            v = json.loads(raw)
            if isinstance(v, list):
                return v
        except ValueError:
            pass
    return []


def _parse_dict(raw: Any) -> dict[str, Any]:
    if isinstance(raw, dict):
        return dict(raw)
    if isinstance(raw, str):
        try:
            v = json.loads(raw)
            if isinstance(v, dict):
                return v
        except ValueError:
            pass
    return {}


def sanitize_cad_text(raw: str) -> str:
    return _SENSITIVE_SOURCE_RE.sub("[受控工程源文件已脱敏]", raw or "")


async def _resolve_nullable_user_id(db: AsyncSession, user_id: str | None) -> str | None:
    clean = str(user_id or "").strip()
    if not clean:
        return None
    exists = (
        await db.execute(text("SELECT id FROM sys_users WHERE id = :uid"), {"uid": clean})
    ).scalar_one_or_none()
    return str(exists) if exists else None


def _serialize_revision(row: Any) -> EmployeeRevisionItem:
    return EmployeeRevisionItem(
        id=str(row["id"]),
        employee_code=str(row["employee_code"]),
        version_no=int(row["version_no"]),
        skill_markdown=str(row.get("skill_markdown") or ""),
        allowed_tools=[str(x) for x in _parse_list_any(row.get("allowed_tools"))],
        allowed_kbs=[str(x) for x in _parse_list_any(row.get("allowed_kbs"))],
        model_policy=row.get("model_policy") or "local_only",
        default_provider_key=str(row["default_provider_key"]) if row.get("default_provider_key") else None,
        few_shot_examples=[x for x in _parse_list_any(row.get("few_shot_examples")) if isinstance(x, dict)],
        plan_steps_snapshot=_parse_dict(row.get("plan_steps_snapshot")),
        change_note=str(row.get("change_note") or ""),
        created_by_user_id=str(row["created_by_user_id"]) if row.get("created_by_user_id") else None,
        created_at=_iso(row.get("created_at")),
    )


async def snapshot_employee_revision(
    db: AsyncSession,
    *,
    employee_code: str,
    change_note: str,
    operator_user_id: str | None = None,
    default_provider_key: str | None = None,
    commit: bool = True,
) -> EmployeeRevisionItem:
    """对目标员工加行锁后安全递增 version_no 落库版本快照，并同步更新 active_revision_no。"""
    clean_code = employee_code.strip().upper()
    emp_row = (
        await db.execute(
            text("SELECT * FROM ai_digital_employees WHERE UPPER(code) = :c FOR UPDATE"),
            {"c": clean_code},
        )
    ).mappings().first()
    if emp_row is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=f"未找到数字员工：{employee_code}")

    canonical_code = str(emp_row["code"])
    next_ver = int(
        (
            await db.execute(
                text("SELECT COALESCE(MAX(version_no), 0) + 1 FROM ai_employee_revisions WHERE employee_code = :c"),
                {"c": canonical_code},
            )
        ).scalar_one()
        or 1
    )

    rev_id = f"rev-{uuid.uuid4().hex[:14]}"
    now = _utc_now_naive()
    op_uid = await _resolve_nullable_user_id(db, operator_user_id)

    plan_rows = (
        await db.execute(
            text("SELECT id, steps_json FROM ai_employee_plans WHERE employee_code = :c"),
            {"c": canonical_code},
        )
    ).mappings().all()
    plan_steps_snapshot = {
        str(pr["id"]): [x for x in _parse_list_any(pr.get("steps_json")) if isinstance(x, dict)]
        for pr in plan_rows
    }

    await db.execute(
        text(
            """
            INSERT INTO ai_employee_revisions (
                id, employee_code, version_no, skill_markdown,
                allowed_tools, allowed_kbs, model_policy,
                default_provider_key, few_shot_examples, plan_steps_snapshot,
                change_note, created_by_user_id, created_at
            ) VALUES (
                :id, :ec, :vno, :skill,
                CAST(:tools AS jsonb), CAST(:kbs AS jsonb), :mp,
                :dpk, CAST(:fse AS jsonb), CAST(:pss AS jsonb),
                :note, :uid, :now
            )
            """
        ),
        {
            "id": rev_id,
            "ec": canonical_code,
            "vno": next_ver,
            "skill": str(emp_row.get("skill_markdown") or ""),
            "tools": json.dumps(_parse_list_any(emp_row.get("allowed_tools")), ensure_ascii=False),
            "kbs": json.dumps(_parse_list_any(emp_row.get("allowed_kbs")), ensure_ascii=False),
            "mp": str(emp_row.get("model_policy") or "local_only"),
            "dpk": default_provider_key,
            "fse": json.dumps(_parse_list_any(emp_row.get("few_shot_examples")), ensure_ascii=False),
            "pss": json.dumps(plan_steps_snapshot, ensure_ascii=False),
            "note": (change_note or "更新配置").strip()[:500],
            "uid": op_uid,
            "now": now,
        },
    )
    await db.execute(
        text(
            """
            UPDATE ai_digital_employees
            SET active_revision_no = :vno,
                updated_at = :now
            WHERE code = :ec
            """
        ),
        {"vno": next_ver, "now": now, "ec": canonical_code},
    )
    if commit:
        await db.commit()

    saved = (
        await db.execute(text("SELECT * FROM ai_employee_revisions WHERE id = :id"), {"id": rev_id})
    ).mappings().one()
    return _serialize_revision(saved)


async def list_employee_revisions(
    db: AsyncSession,
    *,
    code: str,
    limit: int = 30,
) -> EmployeeRevisionListResponse:
    clean_code = code.strip().upper()
    emp = (
        await db.execute(
            text("SELECT code, active_revision_no FROM ai_digital_employees WHERE UPPER(code) = :c"),
            {"c": clean_code},
        )
    ).mappings().first()
    if emp is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=f"未找到数字员工：{code}")

    rows = (
        await db.execute(
            text(
                """
                SELECT *
                FROM ai_employee_revisions
                WHERE employee_code = :c
                ORDER BY version_no DESC
                LIMIT :lim
                """
            ),
            {"c": str(emp["code"]), "lim": max(1, min(100, int(limit)))},
        )
    ).mappings().all()
    return EmployeeRevisionListResponse(
        active_revision_no=int(emp.get("active_revision_no") or 1),
        items=[_serialize_revision(r) for r in rows],
    )


async def rollback_employee_revision(
    db: AsyncSession,
    *,
    code: str,
    version_no: int,
    operator_user_id: str | None = None,
) -> DigitalEmployeeItem:
    """回滚至指定历史版本配置，并追加一条「回滚自 vX」新快照保留完整审计链。"""
    from app.services.ai_runtime.agent_runner import _serialize_employee
    from app.services.ai_runtime.plan_service import compute_employee_quality_7d, serialize_plan_row

    clean_code = code.strip().upper()
    emp_row = (
        await db.execute(
            text("SELECT * FROM ai_digital_employees WHERE UPPER(code) = :c FOR UPDATE"),
            {"c": clean_code},
        )
    ).mappings().first()
    if emp_row is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=f"未找到数字员工：{code}")

    canonical_code = str(emp_row["code"])
    target_rev = (
        await db.execute(
            text(
                """
                SELECT *
                FROM ai_employee_revisions
                WHERE employee_code = :c AND version_no = :vno
                """
            ),
            {"c": canonical_code, "vno": int(version_no)},
        )
    ).mappings().first()
    if target_rev is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=f"未找到 {canonical_code} 的历史版本 v{version_no}",
        )

    now = _utc_now_naive()
    await db.execute(
        text(
            """
            UPDATE ai_digital_employees
            SET skill_markdown = :skill,
                allowed_tools = CAST(:tools AS jsonb),
                allowed_kbs = CAST(:kbs AS jsonb),
                model_policy = :mp,
                few_shot_examples = CAST(:fse AS jsonb),
                updated_at = :now
            WHERE code = :ec
            """
        ),
        {
            "ec": canonical_code,
            "skill": str(target_rev.get("skill_markdown") or ""),
            "tools": json.dumps(_parse_list_any(target_rev.get("allowed_tools")), ensure_ascii=False),
            "kbs": json.dumps(_parse_list_any(target_rev.get("allowed_kbs")), ensure_ascii=False),
            "mp": str(target_rev.get("model_policy") or "local_only"),
            "fse": json.dumps(_parse_list_any(target_rev.get("few_shot_examples")), ensure_ascii=False),
            "now": now,
        },
    )

    # 仅对历史版本快照中显式记录的计划恢复 steps_json；若 plan_steps_snapshot 为空 {}，绝不覆盖/清空现有计划步骤
    plan_steps_snap = _parse_dict(target_rev.get("plan_steps_snapshot"))
    if plan_steps_snap:
        for snap_pid, snap_steps in plan_steps_snap.items():
            if isinstance(snap_steps, list):
                await db.execute(
                    text(
                        """
                        UPDATE ai_employee_plans
                        SET steps_json = CAST(:sj AS jsonb),
                            updated_at = :now
                        WHERE id = :pid AND employee_code = :ec
                        """
                    ),
                    {
                        "sj": json.dumps(snap_steps, ensure_ascii=False),
                        "now": now,
                        "pid": str(snap_pid),
                        "ec": canonical_code,
                    },
                )

    await snapshot_employee_revision(
        db,
        employee_code=canonical_code,
        change_note=f"回滚自 v{version_no}",
        operator_user_id=operator_user_id,
        default_provider_key=str(target_rev["default_provider_key"])
        if target_rev.get("default_provider_key")
        else None,
        commit=True,
    )

    updated = (
        await db.execute(text("SELECT * FROM ai_digital_employees WHERE code = :c"), {"c": canonical_code})
    ).mappings().one()
    plan_rows = (
        await db.execute(
            text("SELECT * FROM ai_employee_plans WHERE employee_code = :c ORDER BY created_at ASC"),
            {"c": canonical_code},
        )
    ).mappings().all()
    quality_map = await compute_employee_quality_7d(db)
    return _serialize_employee(
        updated,
        plans=[serialize_plan_row(p) for p in plan_rows],
        quality_7d=quality_map.get(canonical_code),
    )


async def promote_run_to_few_shot(
    db: AsyncSession,
    *,
    run_id: str,
    body: PromoteFewShotRequest,
    operator_user: dict[str, Any],
) -> PromoteFewShotResponse:
    """从已批准运行记录沉淀 Few-Shot 范例：按 source_run_id 幂等原地更新，新增时上限 10 条 FIFO 淘汰并落快照。"""
    run_row = (
        await db.execute(
            text("SELECT * FROM ai_agent_runs WHERE id = :id"),
            {"id": run_id.strip()},
        )
    ).mappings().first()
    if run_row is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="未找到指定的运行记录")

    run_status = str(run_row["status"])
    if run_status not in ("approved", "approved_with_edit"):
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=f"仅已批准 (approved / approved_with_edit) 记录支持沉淀为 Few-Shot 范例，当前状态为 '{run_status}'",
        )

    emp_code = str(run_row["employee_code"])
    emp_row = (
        await db.execute(
            text("SELECT * FROM ai_digital_employees WHERE code = :c FOR UPDATE"),
            {"c": emp_code},
        )
    ).mappings().first()
    if emp_row is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=f"未找到数字员工：{emp_code}")

    final_draft = (
        _parse_dict(run_row.get("edited_draft_payload"))
        if run_row.get("edited_draft_payload") is not None
        else _parse_dict(run_row.get("draft_payload"))
    )
    input_payload = _parse_dict(run_row.get("input_payload"))
    summary_text = sanitize_cad_text(str(run_row.get("output_summary") or ""))[:320]
    snippet_raw = json.dumps(final_draft, ensure_ascii=False)[:420] if final_draft else summary_text
    snippet_text = sanitize_cad_text(snippet_raw)
    input_summary = sanitize_cad_text(json.dumps(input_payload, ensure_ascii=False)[:200])

    now = _utc_now_naive()
    op_name = str(operator_user.get("name") or operator_user.get("username") or "管理员")
    op_uid = str(operator_user.get("id") or "") or None
    default_title = (
        f"人工定稿范例 ({run_row.get('draft_action_type') or emp_code})"
        if not body.title or not body.title.strip()
        else body.title.strip()[:160]
    )

    existing_examples = [x for x in _parse_list_any(emp_row.get("few_shot_examples")) if isinstance(x, dict)]
    existing_idx = next(
        (i for i, ex in enumerate(existing_examples) if str(ex.get("source_run_id") or "") == str(run_row["id"])),
        None,
    )

    if existing_idx is not None:
        # 幂等原地更新：不重复追加、不挤占 10 条上限、不产生冗余版本快照
        existing_id = str(existing_examples[existing_idx].get("id") or f"fs-{uuid.uuid4().hex[:10]}")
        example_obj = {
            "id": existing_id,
            "source_run_id": str(run_row["id"]),
            "title": default_title,
            "draft_action_type": str(run_row.get("draft_action_type") or ""),
            "review_decision": run_status,
            "input_summary": input_summary,
            "approved_output_summary": summary_text,
            "approved_snippet": snippet_text,
            "promoted_by": op_name,
            "promoted_at": now.isoformat(),
        }
        existing_examples[existing_idx] = example_obj
        await db.execute(
            text(
                """
                UPDATE ai_digital_employees
                SET few_shot_examples = CAST(:fse AS jsonb),
                    updated_at = :now
                WHERE code = :ec
                """
            ),
            {
                "fse": json.dumps(existing_examples, ensure_ascii=False),
                "now": now,
                "ec": emp_code,
            },
        )
        await db.commit()
        return PromoteFewShotResponse(
            employee_code=emp_code,
            example=example_obj,
            total_examples=len(existing_examples),
            active_revision_no=int(emp_row.get("active_revision_no") or 1),
            idempotent_updated=True,
        )

    # 首次沉淀：倒序前置 + 最多保留 10 条 FIFO 淘汰 + 自动生成新版本快照
    example_obj = {
        "id": f"fs-{uuid.uuid4().hex[:10]}",
        "source_run_id": str(run_row["id"]),
        "title": default_title,
        "draft_action_type": str(run_row.get("draft_action_type") or ""),
        "review_decision": run_status,
        "input_summary": input_summary,
        "approved_output_summary": summary_text,
        "approved_snippet": snippet_text,
        "promoted_by": op_name,
        "promoted_at": now.isoformat(),
    }
    updated_examples = [example_obj, *existing_examples][:MAX_FEW_SHOT_EXAMPLES]
    await db.execute(
        text(
            """
            UPDATE ai_digital_employees
            SET few_shot_examples = CAST(:fse AS jsonb),
                updated_at = :now
            WHERE code = :ec
            """
        ),
        {
            "fse": json.dumps(updated_examples, ensure_ascii=False),
            "now": now,
            "ec": emp_code,
        },
    )
    rev = await snapshot_employee_revision(
        db,
        employee_code=emp_code,
        change_note=f"沉淀 Few-Shot 范例：{default_title}",
        operator_user_id=op_uid,
        commit=True,
    )
    return PromoteFewShotResponse(
        employee_code=emp_code,
        example=example_obj,
        total_examples=len(updated_examples),
        active_revision_no=rev.version_no,
        idempotent_updated=False,
    )


async def delete_few_shot_example(
    db: AsyncSession,
    *,
    code: str,
    example_id: str,
    operator_user_id: str | None = None,
) -> dict[str, Any]:
    clean_code = code.strip().upper()
    emp_row = (
        await db.execute(
            text("SELECT * FROM ai_digital_employees WHERE UPPER(code) = :c FOR UPDATE"),
            {"c": clean_code},
        )
    ).mappings().first()
    if emp_row is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=f"未找到数字员工：{code}")

    canonical_code = str(emp_row["code"])
    existing = [x for x in _parse_list_any(emp_row.get("few_shot_examples")) if isinstance(x, dict)]
    remaining = [x for x in existing if str(x.get("id") or "") != example_id.strip()]
    if len(remaining) == len(existing):
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=f"未找到 Few-Shot 范例：{example_id}")

    await db.execute(
        text(
            """
            UPDATE ai_digital_employees
            SET few_shot_examples = CAST(:fse AS jsonb),
                updated_at = :now
            WHERE code = :ec
            """
        ),
        {
            "fse": json.dumps(remaining, ensure_ascii=False),
            "now": _utc_now_naive(),
            "ec": canonical_code,
        },
    )
    rev = await snapshot_employee_revision(
        db,
        employee_code=canonical_code,
        change_note=f"移除 Few-Shot 范例 {example_id}",
        operator_user_id=operator_user_id,
        commit=True,
    )
    return {
        "deleted": True,
        "employee_code": canonical_code,
        "example_id": example_id,
        "remaining_examples": len(remaining),
        "active_revision_no": rev.version_no,
    }


async def get_employee_tuning_diagnostics(
    db: AsyncSession,
    *,
    code: str,
    days: int = 30,
) -> EmployeeDiagnosticsResponse:
    clean_code = code.strip().upper()
    emp = (
        await db.execute(
            text("SELECT code, few_shot_examples FROM ai_digital_employees WHERE UPPER(code) = :c"),
            {"c": clean_code},
        )
    ).mappings().first()
    if emp is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=f"未找到数字员工：{code}")

    canonical_code = str(emp["code"])
    window_days = max(1, min(180, int(days)))
    since = _utc_now_naive() - timedelta(days=window_days)

    agg = (
        await db.execute(
            text(
                """
                SELECT
                    COUNT(*) AS total_runs,
                    COUNT(*) FILTER (WHERE status = 'approved') AS approved_cnt,
                    COUNT(*) FILTER (WHERE status = 'approved_with_edit') AS edited_cnt,
                    COUNT(*) FILTER (WHERE status = 'rejected') AS rejected_cnt,
                    COALESCE(AVG(duration_ms), 0) AS avg_ms
                FROM ai_agent_runs
                WHERE employee_code = :c
                  AND created_at >= :since
                """
            ),
            {"c": canonical_code, "since": since},
        )
    ).mappings().one()

    tag_rows = (
        await db.execute(
            text(
                """
                SELECT review_feedback_tag, COUNT(*) AS cnt
                FROM ai_agent_runs
                WHERE employee_code = :c
                  AND created_at >= :since
                  AND review_feedback_tag IS NOT NULL
                  AND review_feedback_tag <> ''
                GROUP BY review_feedback_tag
                ORDER BY cnt DESC
                """
            ),
            {"c": canonical_code, "since": since},
        )
    ).mappings().all()
    tag_counts = {str(r["review_feedback_tag"]): int(r["cnt"] or 0) for r in tag_rows}

    total_runs = int(agg["total_runs"] or 0)
    app_c = int(agg["approved_cnt"] or 0)
    edt_c = int(agg["edited_cnt"] or 0)
    rej_c = int(agg["rejected_cnt"] or 0)
    total_rev = app_c + edt_c + rej_c
    app_rate = round((app_c / total_rev) * 100.0, 1) if total_rev > 0 else 0.0
    edt_rate = round((edt_c / total_rev) * 100.0, 1) if total_rev > 0 else 0.0
    rej_rate = round((rej_c / total_rev) * 100.0, 1) if total_rev > 0 else 0.0
    avg_ms = int(float(agg["avg_ms"] or 0))

    recs: list[TuningRecommendation] = []
    if tag_counts.get("threshold_too_sensitive", 0) >= 2:
        recs.append(
            TuningRecommendation(
                level="action",
                code="relax_plan_threshold",
                title="预警阈值偏敏感，建议放宽计划 params_json 参数",
                detail=f"近 {window_days} 天收到 {tag_counts['threshold_too_sensitive']} 次「预警阈值过敏感」驳回，可在「独立计划与阈值」Tab 调高逾期天数或调低毛利红线后做影子 A/B 验证。",
            )
        )
    if tag_counts.get("tone_format", 0) >= 2 or (total_rev >= 3 and edt_rate >= 40.0):
        recs.append(
            TuningRecommendation(
                level="action",
                code="promote_few_shot",
                title="建议沉淀人工改稿为 Few-Shot 范例",
                detail=f"近 {window_days} 天改稿采纳率 {edt_rate}%、格式措辞驳回 {tag_counts.get('tone_format', 0)} 次；建议在执行历史中点击「沉淀为范例」，让系统自动注入最近 3 条定稿风格。",
            )
        )
    if tag_counts.get("data_mismatch", 0) >= 1 or tag_counts.get("missing_item", 0) >= 1:
        recs.append(
            TuningRecommendation(
                level="warn",
                code="check_tools_and_skill",
                title="存在业务口径或遗漏项反馈，建议核对工具白名单与 SKILL.md",
                detail="请检查工具白名单与计划扫描条数上限 (top_n / project_limit)，并在黄金评测中新增对应回归断言用例。",
            )
        )
    if tag_counts.get("hallucination", 0) >= 1:
        recs.append(
            TuningRecommendation(
                level="action",
                code="tighten_grounding",
                title="检出不准确/编造反馈，建议加固红线提示词或切换更高能力模型",
                detail="建议在 SKILL.md 明确禁止编造数字，并利用影子 A/B 对比不同内网/云端候选模型通道的输出稳定性。",
            )
        )
    few_shot_cnt = len(_parse_list_any(emp.get("few_shot_examples")))
    if not recs:
        recs.append(
            TuningRecommendation(
                level="info",
                code="healthy_baseline",
                title="当前岗位运行口径平稳",
                detail=f"近 {window_days} 天共运行 {total_runs} 次、已沉淀 {few_shot_cnt} 条 Few-Shot 范例。调整 SKILL.md 或切换模型前，建议先运行黄金回归评测确保通过率 100%。",
            )
        )

    return EmployeeDiagnosticsResponse(
        employee_code=canonical_code,
        days=window_days,
        total_runs=total_runs,
        total_reviewed=total_rev,
        approved_count=app_c,
        edited_count=edt_c,
        rejected_count=rej_c,
        approved_rate=app_rate,
        edited_rate=edt_rate,
        rejected_rate=rej_rate,
        avg_duration_ms=avg_ms,
        feedback_tag_counts=tag_counts,
        recommendations=recs,
    )
