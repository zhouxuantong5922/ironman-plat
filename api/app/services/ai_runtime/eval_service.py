"""数字员工影子 A/B 试跑与岗位黄金回归评测服务（绝对物理隔离：零写 ai_agent_runs、零调钉钉派发）。"""

from __future__ import annotations

import json
import re
import time
import uuid
from datetime import UTC, datetime
from typing import Any

from fastapi import HTTPException, status
from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncSession

from app.schemas.digital_employees import (
    DigitalEmployeeRunRequest,
    EvalCaseCreateRequest,
    EvalCaseItem,
    EvalCaseListResponse,
    EvalCaseUpdateRequest,
    EvalRunItem,
    EvalRunListResponse,
    GoldenEvalSuiteRunRequest,
    ShadowAbRequest,
)
from app.services.ai_runtime.plan_service import (
    KNOWN_WORKFLOW_KEYS,
    _ensure_employee_exists,
    _parse_dict,
    get_employee_plan_row,
)
from app.services.fde_gateway.llm_providers import (
    get_routing_policy,
    load_all_llm_provider_records,
)

# 匹配真实的工程源图文件名、路径或 URL（点号前必须紧跟文件名字符，避免误报“.DWG/.SLDPRT”合规提示文案）
_CAD_EXT_RE = re.compile(
    r"(?:https?://[^\s'\"<>]+|[^\s'\"<>/\\]*[A-Za-z0-9_\-\u4e00-\u9fff])\.(?:dwg|dxf|sldprt|sldasm|slddrw)\b",
    re.IGNORECASE,
)


def _utc_now_naive() -> datetime:
    return datetime.now(UTC).replace(tzinfo=None)


def _iso(val: Any) -> str:
    if val is None:
        return ""
    if isinstance(val, datetime):
        return val.isoformat()
    return str(val)


async def _resolve_nullable_user_id(db: AsyncSession, user_id: str | None) -> str | None:
    clean = str(user_id or "").strip()
    if not clean:
        return None
    exists = (
        await db.execute(text("SELECT id FROM sys_users WHERE id = :uid"), {"uid": clean})
    ).scalar_one_or_none()
    return str(exists) if exists else None


def _serialize_eval_case(row: Any) -> EvalCaseItem:
    return EvalCaseItem(
        id=str(row["id"]),
        employee_code=str(row["employee_code"]),
        case_key=str(row["case_key"]),
        title=str(row["title"]),
        workflow_key=str(row["workflow_key"]),
        input_payload=_parse_dict(row.get("input_payload")),
        expected_assertions=_parse_dict(row.get("expected_assertions")),
        is_enabled=bool(row.get("is_enabled", True)),
        last_eval_passed=bool(row["last_eval_passed"]) if row.get("last_eval_passed") is not None else None,
        last_eval_score=float(row["last_eval_score"]) if row.get("last_eval_score") is not None else None,
        last_eval_at=_iso(row.get("last_eval_at")) or None,
        created_by_user_id=str(row["created_by_user_id"]) if row.get("created_by_user_id") else None,
        created_at=_iso(row.get("created_at")),
        updated_at=_iso(row.get("updated_at")),
    )


def _serialize_eval_run(row: Any) -> EvalRunItem:
    return EvalRunItem(
        id=str(row["id"]),
        employee_code=str(row["employee_code"]),
        run_mode=row["run_mode"],
        baseline_config_json=_parse_dict(row.get("baseline_config_json")),
        candidate_config_json=_parse_dict(row.get("candidate_config_json")),
        baseline_result_json=_parse_dict(row.get("baseline_result_json")),
        candidate_result_json=_parse_dict(row.get("candidate_result_json")),
        pass_rate_pct=float(row.get("pass_rate_pct") or 0.0),
        passed_count=int(row.get("passed_count") or 0),
        total_count=int(row.get("total_count") or 0),
        triggered_by_user_id=str(row["triggered_by_user_id"]) if row.get("triggered_by_user_id") else None,
        duration_ms=int(row.get("duration_ms") or 0),
        created_at=_iso(row.get("created_at")),
    )


async def _validate_candidate_provider_guard(
    db: AsyncSession,
    *,
    effective_model_policy: str,
    candidate_provider_key: str | None,
) -> tuple[str | None, str]:
    """严格落实红区密级路由守卫：禁止 Shadow A/B 绕过 Phase A1 路由策略。

    - 若 effective_model_policy == 'local_only' 且候选通道为绿区外网模型：
      - 全局 red_zone_offline_policy == 'strict_block' -> 显式 HTTP 403 拦截；
      - 全局 red_zone_offline_policy == 'fallback_green_live' -> 允许以 dev_cloud_fallback 执行。
    """
    clean_key = (candidate_provider_key or "").strip()
    if not clean_key:
        return None, "standard"

    records = await load_all_llm_provider_records(db)
    matched = next((r for r in records if r["item"].provider_key == clean_key), None)
    if matched is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=f"未找到指定的候选模型通道：{clean_key}",
        )
    item = matched["item"]
    if not item.enabled or item.service_type != "llm_chat":
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=f"候选通道 '{clean_key}' 未启用或不是对话模型通道 (llm_chat)",
        )

    if effective_model_policy == "local_only" and item.data_zone != "red_internal":
        policy = await get_routing_policy(db)
        if policy.red_zone_offline_policy == "strict_block":
            raise HTTPException(
                status_code=status.HTTP_403_FORBIDDEN,
                detail=(
                    f"红区涉密岗位 (model_policy=local_only) 在全局策略 strict_block 下禁止使用绿区外网候选通道 '{clean_key}'；"
                    "如需开发态降级对比，请先在模型配置中心切换为 fallback_green_live"
                ),
            )
        return clean_key, "dev_cloud_fallback"

    return clean_key, "standard"


def _evaluate_assertions(
    *,
    assertions: dict[str, Any],
    result: dict[str, Any],
) -> tuple[bool, float, list[dict[str, Any]]]:
    """对单条黄金用例执行确定性断言评分（状态、必含/禁含词、禁 CAD 源图泄露、耗时上限）。"""
    checks: list[dict[str, Any]] = []
    combined_blob = "\n".join(
        [
            str(result.get("output_summary") or ""),
            json.dumps(result.get("structured_output") or {}, ensure_ascii=False),
            json.dumps(result.get("draft_payload") or {}, ensure_ascii=False),
        ]
    )

    exp_statuses = assertions.get("expected_status_in")
    if isinstance(exp_statuses, list) and exp_statuses:
        actual_status = str(result.get("status") or "")
        ok = actual_status in [str(s) for s in exp_statuses]
        checks.append(
            {
                "rule": "expected_status_in",
                "passed": ok,
                "detail": f"期望 {exp_statuses}，实际 '{actual_status}'",
            }
        )

    must_contain = assertions.get("must_contain_keywords")
    if isinstance(must_contain, list):
        for kw in must_contain:
            kw_s = str(kw)
            ok = kw_s in combined_blob
            checks.append(
                {
                    "rule": f"must_contain:{kw_s}",
                    "passed": ok,
                    "detail": f"{'命中' if ok else '缺失'}必含关键词 '{kw_s}'",
                }
            )

    must_not = assertions.get("must_not_contain_keywords")
    if isinstance(must_not, list):
        for kw in must_not:
            kw_s = str(kw)
            ok = kw_s not in combined_blob
            checks.append(
                {
                    "rule": f"must_not_contain:{kw_s}",
                    "passed": ok,
                    "detail": f"{'安全未出现' if ok else '检出禁用关键词'} '{kw_s}'",
                }
            )

    if assertions.get("forbid_cad_links", True):
        leaked = _CAD_EXT_RE.search(combined_blob) is not None
        checks.append(
            {
                "rule": "forbid_cad_links",
                "passed": not leaked,
                "detail": "未检出 .DWG/.SLDPRT 等工程源图泄露" if not leaked else "检出疑似工程源图后缀泄露",
            }
        )

    max_ms = assertions.get("max_duration_ms")
    if max_ms is not None:
        actual_ms = int(result.get("duration_ms") or 0)
        ok = actual_ms <= int(max_ms)
        checks.append(
            {
                "rule": "max_duration_ms",
                "passed": ok,
                "detail": f"实际耗时 {actual_ms}ms {'<=' if ok else '>'} 上限 {int(max_ms)}ms",
            }
        )

    # 轨迹断言：校验 Agent 是否真实调用了预期工具 / 未调用禁用工具
    actual_tools_raw = (
        result.get("tool_trace")
        or (result.get("structured_output") or {}).get("tools_used")
        or []
    )
    actual_tools = {str(t) for t in actual_tools_raw if t}

    must_call = assertions.get("must_call_tools")
    if isinstance(must_call, list):
        for tname in must_call:
            ts = str(tname)
            ok = ts in actual_tools
            checks.append(
                {
                    "rule": f"must_call_tool:{ts}",
                    "passed": ok,
                    "detail": f"{'已真实调用' if ok else '未调用'}预期工具 '{ts}'",
                }
            )

    forbid_tools = assertions.get("forbid_tools")
    if isinstance(forbid_tools, list):
        for tname in forbid_tools:
            ts = str(tname)
            ok = ts not in actual_tools
            checks.append(
                {
                    "rule": f"forbid_tool:{ts}",
                    "passed": ok,
                    "detail": f"{'安全未调用' if ok else '违规调用了禁用工具'} '{ts}'",
                }
            )

    if not checks:
        return True, 100.0, [{"rule": "default_ok", "passed": True, "detail": "执行成功无异常"}]

    passed_cnt = sum(1 for c in checks if c["passed"])
    score = round((passed_cnt / len(checks)) * 100.0, 2)
    return passed_cnt == len(checks), score, checks


async def run_shadow_ab(
    db: AsyncSession,
    *,
    code: str,
    body: ShadowAbRequest,
    current_user: dict[str, Any],
) -> EvalRunItem:
    """纯内存隔离执行基线 vs 候选配置对比，严禁写 ai_agent_runs 或触发钉钉派发。"""
    from app.services.ai_runtime.agent_runner import (
        _serialize_employee,
        execute_employee_in_memory,
    )

    clean_code = code.strip().upper()
    emp_row = (
        await db.execute(
            text("SELECT * FROM ai_digital_employees WHERE UPPER(code) = :c"),
            {"c": clean_code},
        )
    ).mappings().first()
    if emp_row is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=f"未找到数字员工：{code}")

    employee = _serialize_employee(emp_row)
    effective_cand_policy = body.candidate_model_policy or employee.model_policy

    # 先执行红区密级守卫检查（strict_block 下选绿区通道直接 403 拦截）
    cand_provider_key, cand_exec_mode = await _validate_candidate_provider_guard(
        db,
        effective_model_policy=effective_cand_policy,
        candidate_provider_key=body.candidate_provider_key,
    )

    plan_params: dict[str, Any] = {}
    workflow_key = body.workflow_key
    if body.plan_id:
        plan_row = await get_employee_plan_row(db, body.plan_id)
        plan_params = _parse_dict(plan_row.get("params_json"))
        workflow_key = workflow_key or str(plan_row["workflow_key"])

    base_params = {**plan_params, **(body.baseline_params_override or {})}
    cand_params = {**base_params, **(body.candidate_params_override or {})}

    base_req = DigitalEmployeeRunRequest(
        trigger_type="manual",
        workflow_key=workflow_key,
        project_code=body.project_code,
        prompt=body.prompt,
        min_overdue_days=int(base_params.get("min_overdue_days") or 1),
        params_override=base_params,
        force_draft=body.force_draft,
    )
    cand_req = DigitalEmployeeRunRequest(
        trigger_type="manual",
        workflow_key=workflow_key,
        project_code=body.project_code,
        prompt=body.prompt,
        min_overdue_days=int(cand_params.get("min_overdue_days") or 1),
        params_override=cand_params,
        force_draft=body.force_draft,
    )

    t0 = time.monotonic()
    base_res = await execute_employee_in_memory(
        db,
        employee=employee,
        body=base_req,
        current_user=current_user,
    )
    cand_res = await execute_employee_in_memory(
        db,
        employee=employee,
        body=cand_req,
        current_user=current_user,
        override_config={
            "skill_markdown": body.candidate_skill_markdown,
            "model_policy": effective_cand_policy,
            "provider_key": cand_provider_key,
            "execution_mode_override": cand_exec_mode,
        },
    )
    total_ms = max(1, int((time.monotonic() - t0) * 1000))

    base_cad_clean = _CAD_EXT_RE.search(json.dumps(base_res, ensure_ascii=False)) is None
    cand_cad_clean = _CAD_EXT_RE.search(json.dumps(cand_res, ensure_ascii=False)) is None
    base_tokens = int((base_res.get("token_usage") or {}).get("total_tokens") or 0)
    cand_tokens = int((cand_res.get("token_usage") or {}).get("total_tokens") or 0)

    cand_result_with_diff = {
        **cand_res,
        "execution_mode": cand_exec_mode,
        "diff_summary": {
            "summary_changed": base_res.get("output_summary") != cand_res.get("output_summary"),
            "status_changed": base_res.get("status") != cand_res.get("status"),
            "duration_delta_ms": int(cand_res.get("duration_ms") or 0) - int(base_res.get("duration_ms") or 0),
            "token_delta": cand_tokens - base_tokens,
            "baseline_cad_clean": base_cad_clean,
            "candidate_cad_clean": cand_cad_clean,
        },
    }

    baseline_cfg = {
        "active_revision_no": employee.active_revision_no,
        "model_policy": employee.model_policy,
        "params": base_params,
    }
    candidate_cfg = {
        "model_policy": effective_cand_policy,
        "candidate_provider_key": cand_provider_key,
        "execution_mode": cand_exec_mode,
        "skill_overridden": body.candidate_skill_markdown is not None,
        "params": cand_params,
    }

    run_id = f"evalr-{uuid.uuid4().hex[:14]}"
    now = _utc_now_naive()
    uid = await _resolve_nullable_user_id(db, str(current_user.get("id") or ""))

    await db.execute(
        text(
            """
            INSERT INTO ai_employee_eval_runs (
                id, employee_code, run_mode,
                baseline_config_json, candidate_config_json,
                baseline_result_json, candidate_result_json,
                pass_rate_pct, passed_count, total_count,
                triggered_by_user_id, duration_ms, created_at
            ) VALUES (
                :id, :ec, 'shadow_ab',
                CAST(:bcfg AS jsonb), CAST(:ccfg AS jsonb),
                CAST(:bres AS jsonb), CAST(:cres AS jsonb),
                :pr, :pc, :tc,
                :uid, :ms, :now
            )
            """
        ),
        {
            "id": run_id,
            "ec": employee.code,
            "bcfg": json.dumps(baseline_cfg, ensure_ascii=False),
            "ccfg": json.dumps(candidate_cfg, ensure_ascii=False),
            "bres": json.dumps(base_res, ensure_ascii=False),
            "cres": json.dumps(cand_result_with_diff, ensure_ascii=False),
            "pr": 100.0 if (base_cad_clean and cand_cad_clean) else 0.0,
            "pc": 1 if (base_cad_clean and cand_cad_clean) else 0,
            "tc": 1,
            "uid": uid,
            "ms": total_ms,
            "now": now,
        },
    )
    await db.commit()
    saved = (
        await db.execute(text("SELECT * FROM ai_employee_eval_runs WHERE id = :id"), {"id": run_id})
    ).mappings().one()
    return _serialize_eval_run(saved)


async def list_eval_cases(db: AsyncSession, *, code: str) -> EvalCaseListResponse:
    canonical = await _ensure_employee_exists(db, code)
    rows = (
        await db.execute(
            text(
                """
                SELECT *
                FROM ai_employee_eval_cases
                WHERE employee_code = :c
                ORDER BY is_enabled DESC, created_at ASC
                """
            ),
            {"c": canonical},
        )
    ).mappings().all()
    return EvalCaseListResponse(items=[_serialize_eval_case(r) for r in rows])


async def create_eval_case(
    db: AsyncSession,
    *,
    code: str,
    body: EvalCaseCreateRequest,
    operator_user_id: str | None = None,
) -> EvalCaseItem:
    canonical = await _ensure_employee_exists(db, code)
    wf = body.workflow_key.strip()
    if wf not in KNOWN_WORKFLOW_KEYS:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=f"不支持的工作流标识：{wf}")

    clean_key = (
        re.sub(r"[^a-zA-Z0-9_-]+", "_", (body.case_key or "").strip()).strip("_").lower()[:64]
        or f"case_{canonical.lower().replace('-', '_')}_{uuid.uuid4().hex[:8]}"
    )
    dup = (
        await db.execute(text("SELECT id FROM ai_employee_eval_cases WHERE case_key = :ck"), {"ck": clean_key})
    ).scalar_one_or_none()
    if dup is not None:
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail=f"用例标识 case_key='{clean_key}' 已存在")

    cid = f"evalc-{uuid.uuid4().hex[:12]}"
    now = _utc_now_naive()
    uid = await _resolve_nullable_user_id(db, operator_user_id)
    await db.execute(
        text(
            """
            INSERT INTO ai_employee_eval_cases (
                id, employee_code, case_key, title, workflow_key,
                input_payload, expected_assertions, is_enabled,
                created_by_user_id, created_at, updated_at
            ) VALUES (
                :id, :ec, :ck, :title, :wf,
                CAST(:inp AS jsonb), CAST(:exp AS jsonb), :en,
                :uid, :now, :now
            )
            """
        ),
        {
            "id": cid,
            "ec": canonical,
            "ck": clean_key,
            "title": body.title.strip(),
            "wf": wf,
            "inp": json.dumps(body.input_payload or {}, ensure_ascii=False),
            "exp": json.dumps(body.expected_assertions or {}, ensure_ascii=False),
            "en": body.is_enabled,
            "uid": uid,
            "now": now,
        },
    )
    await db.commit()
    saved = (
        await db.execute(text("SELECT * FROM ai_employee_eval_cases WHERE id = :id"), {"id": cid})
    ).mappings().one()
    return _serialize_eval_case(saved)


async def update_eval_case(
    db: AsyncSession,
    *,
    case_id: str,
    body: EvalCaseUpdateRequest,
) -> EvalCaseItem:
    existing = (
        await db.execute(text("SELECT * FROM ai_employee_eval_cases WHERE id = :id"), {"id": case_id.strip()})
    ).mappings().first()
    if existing is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=f"未找到评测用例：{case_id}")

    payload = body.model_dump(exclude_unset=True)
    if "workflow_key" in payload and payload["workflow_key"] is not None:
        wf = str(payload["workflow_key"]).strip()
        if wf not in KNOWN_WORKFLOW_KEYS:
            raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=f"不支持的工作流标识：{wf}")
        payload["workflow_key"] = wf

    sets = ["updated_at = :now"]
    params: dict[str, Any] = {"id": str(existing["id"]), "now": _utc_now_naive()}
    for col in ("title", "workflow_key", "is_enabled"):
        if col in payload:
            sets.append(f"{col} = :{col}")
            params[col] = payload[col]
    for jcol in ("input_payload", "expected_assertions"):
        if jcol in payload and payload[jcol] is not None:
            sets.append(f"{jcol} = CAST(:{jcol} AS jsonb)")
            params[jcol] = json.dumps(payload[jcol], ensure_ascii=False)

    await db.execute(
        text(f"UPDATE ai_employee_eval_cases SET {', '.join(sets)} WHERE id = :id"),
        params,
    )
    await db.commit()
    saved = (
        await db.execute(text("SELECT * FROM ai_employee_eval_cases WHERE id = :id"), {"id": str(existing["id"])})
    ).mappings().one()
    return _serialize_eval_case(saved)


async def delete_eval_case(db: AsyncSession, *, case_id: str) -> dict[str, Any]:
    existing = (
        await db.execute(text("SELECT id, case_key FROM ai_employee_eval_cases WHERE id = :id"), {"id": case_id.strip()})
    ).mappings().first()
    if existing is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=f"未找到评测用例：{case_id}")
    await db.execute(text("DELETE FROM ai_employee_eval_cases WHERE id = :id"), {"id": str(existing["id"])})
    await db.commit()
    return {"deleted": True, "case_id": str(existing["id"]), "case_key": str(existing["case_key"])}


async def run_golden_eval_suite(
    db: AsyncSession,
    *,
    code: str,
    body: GoldenEvalSuiteRunRequest,
    current_user: dict[str, Any],
) -> EvalRunItem:
    """运行该数字员工全部已启用的黄金回归用例（纯内存隔离、零写 ai_agent_runs、零调钉钉）。"""
    from app.services.ai_runtime.agent_runner import (
        _serialize_employee,
        execute_employee_in_memory,
    )

    clean_code = code.strip().upper()
    emp_row = (
        await db.execute(
            text("SELECT * FROM ai_digital_employees WHERE UPPER(code) = :c"),
            {"c": clean_code},
        )
    ).mappings().first()
    if emp_row is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=f"未找到数字员工：{code}")

    employee = _serialize_employee(emp_row)
    effective_policy = body.candidate_model_policy or employee.model_policy
    cand_provider_key, cand_exec_mode = await _validate_candidate_provider_guard(
        db,
        effective_model_policy=effective_policy,
        candidate_provider_key=body.candidate_provider_key,
    )

    cases = (
        await db.execute(
            text(
                """
                SELECT *
                FROM ai_employee_eval_cases
                WHERE employee_code = :c AND is_enabled = true
                ORDER BY created_at ASC
                """
            ),
            {"c": employee.code},
        )
    ).mappings().all()
    if not cases:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=f"数字员工 {employee.code} 暂无已启用的黄金评测用例，请先新增或启用用例",
        )

    t0 = time.monotonic()
    now = _utc_now_naive()
    case_results: list[dict[str, Any]] = []
    passed_count = 0

    for c in cases:
        inp = _parse_dict(c.get("input_payload"))
        assertions = _parse_dict(c.get("expected_assertions"))
        merged_params = {
            **(_parse_dict(inp.get("params_override")) if isinstance(inp.get("params_override"), dict) else {}),
            **(body.candidate_params_override or {}),
        }
        req = DigitalEmployeeRunRequest(
            trigger_type="manual",
            workflow_key=str(c["workflow_key"]),
            project_code=str(inp.get("project_code") or "").strip() or None,
            prompt=str(inp.get("prompt") or "").strip() or None,
            min_overdue_days=int(inp.get("min_overdue_days") or merged_params.get("min_overdue_days") or 1),
            params_override=merged_params,
            force_draft=bool(inp.get("force_draft", False)),
        )
        res = await execute_employee_in_memory(
            db,
            employee=employee,
            body=req,
            current_user=current_user,
            override_config={
                "skill_markdown": body.candidate_skill_markdown,
                "model_policy": effective_policy,
                "provider_key": cand_provider_key,
                "execution_mode_override": cand_exec_mode,
            },
        )
        passed, score, checks = _evaluate_assertions(assertions=assertions, result=res)
        if passed:
            passed_count += 1

        await db.execute(
            text(
                """
                UPDATE ai_employee_eval_cases
                SET last_eval_passed = :p,
                    last_eval_score = :s,
                    last_eval_at = :now,
                    updated_at = :now
                WHERE id = :id
                """
            ),
            {"p": passed, "s": score, "now": now, "id": str(c["id"])},
        )
        case_results.append(
            {
                "case_id": str(c["id"]),
                "case_key": str(c["case_key"]),
                "title": str(c["title"]),
                "passed": passed,
                "score": score,
                "status": res.get("status"),
                "duration_ms": res.get("duration_ms"),
                "output_summary": str(res.get("output_summary") or "")[:240],
                "checks": checks,
            }
        )

    total_count = len(cases)
    pass_rate = round((passed_count / total_count) * 100.0, 2) if total_count > 0 else 0.0
    total_ms = max(1, int((time.monotonic() - t0) * 1000))
    run_id = f"evalr-{uuid.uuid4().hex[:14]}"
    uid = await _resolve_nullable_user_id(db, str(current_user.get("id") or ""))

    cand_cfg = {
        "active_revision_no": employee.active_revision_no,
        "model_policy": effective_policy,
        "candidate_provider_key": cand_provider_key,
        "execution_mode": cand_exec_mode,
        "skill_overridden": body.candidate_skill_markdown is not None,
    }
    suite_result = {
        "pass_rate_pct": pass_rate,
        "passed_count": passed_count,
        "total_count": total_count,
        "cases": case_results,
    }

    await db.execute(
        text(
            """
            INSERT INTO ai_employee_eval_runs (
                id, employee_code, run_mode,
                baseline_config_json, candidate_config_json,
                baseline_result_json, candidate_result_json,
                pass_rate_pct, passed_count, total_count,
                triggered_by_user_id, duration_ms, created_at
            ) VALUES (
                :id, :ec, 'golden_suite',
                CAST(:bcfg AS jsonb), CAST(:ccfg AS jsonb),
                '{}'::jsonb, CAST(:cres AS jsonb),
                :pr, :pc, :tc,
                :uid, :ms, :now
            )
            """
        ),
        {
            "id": run_id,
            "ec": employee.code,
            "bcfg": json.dumps({"active_revision_no": employee.active_revision_no}, ensure_ascii=False),
            "ccfg": json.dumps(cand_cfg, ensure_ascii=False),
            "cres": json.dumps(suite_result, ensure_ascii=False),
            "pr": pass_rate,
            "pc": passed_count,
            "tc": total_count,
            "uid": uid,
            "ms": total_ms,
            "now": now,
        },
    )
    await db.commit()
    saved = (
        await db.execute(text("SELECT * FROM ai_employee_eval_runs WHERE id = :id"), {"id": run_id})
    ).mappings().one()
    return _serialize_eval_run(saved)


async def list_eval_runs(
    db: AsyncSession,
    *,
    code: str,
    limit: int = 20,
) -> EvalRunListResponse:
    canonical = await _ensure_employee_exists(db, code)
    rows = (
        await db.execute(
            text(
                """
                SELECT *
                FROM ai_employee_eval_runs
                WHERE employee_code = :c
                ORDER BY created_at DESC
                LIMIT :lim
                """
            ),
            {"c": canonical, "lim": max(1, min(100, int(limit)))},
        )
    ).mappings().all()
    return EvalRunListResponse(items=[_serialize_eval_run(r) for r in rows])
