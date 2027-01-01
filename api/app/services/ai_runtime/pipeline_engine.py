"""数字员工声明式步骤编排执行引擎（Pydantic v2 判别联合 + 断点重放 + Mock 注入 + 有界自纠错 + 门禁）。"""

from __future__ import annotations

import json
import logging
import re
import time
from typing import Any

from fastapi import HTTPException, status
from pydantic import ValidationError
from sqlalchemy.ext.asyncio import AsyncSession

from app.schemas.ai_pipeline import (
    DRAFT_OUTPUT_MODEL_MAP,
    PIPELINE_STEPS_ADAPTER,
    DraftOutputSchemaKey,
    GuardrailCheckStepConfig,
    KbRetrieveStepConfig,
    LlmSynthesizeStepConfig,
    PipelineStepConfig,
    RuleCondition,
    RuleFilterStepConfig,
    StepTraceItem,
    ToolCallStepConfig,
)
from app.schemas.digital_employees import DigitalEmployeeItem
from app.services.ai_runtime.eval_service import (
    _CAD_EXT_RE,
    _validate_candidate_provider_guard,
)
from app.services.ai_runtime.tool_registry import (
    _can_view_cost,
    execute_semantic_tool,
)
from app.services.fde_gateway.llm_providers import load_all_llm_provider_records
from app.services.fde_gateway.llm_proxy_service import (
    _call_upstream_sync,
    _select_target_provider,
)

logger = logging.getLogger("ironman.ai.pipeline")

# 纯正则安全模板匹配（严禁 eval 与 Python str.format）
_TEMPLATE_VAR_RE = re.compile(r"\{\{\s*([a-zA-Z0-9_.\-]+)\s*\}\}")
_EXACT_VAR_RE = re.compile(r"^\{\{\s*([a-zA-Z0-9_.\-]+)\s*\}\}$")

# 轨迹落盘脱敏正则
_SECRET_TOKEN_RE = re.compile(
    r"(access_token\s*=\s*[^\s&'\"<>]+|Bearer\s+[A-Za-z0-9._\-]{8,}|sk-[A-Za-z0-9_\-]{8,}|BEGIN\s+(?:RSA\s+)?PRIVATE\s+KEY)",
    re.IGNORECASE,
)
_SENSITIVE_PRICE_KEYS = frozenset(
    {"mat_cost", "dyn_mrp_mat_cost", "purchase_unit_price", "cost_price", "unit_cost"}
)

MAX_SNAPSHOT_LIST_ITEMS = 30
MAX_SNAPSHOT_STR_LEN = 2000


def validate_pipeline_steps(raw_steps: list[Any]) -> list[PipelineStepConfig]:
    """使用模块级单例 TypeAdapter 校验步骤列表并确保 step_key 唯一。"""
    try:
        steps = PIPELINE_STEPS_ADAPTER.validate_python(raw_steps)
    except ValidationError as exc:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
            detail=f"步骤编排 Schema 校验失败：{exc.errors()[:5]}",
        ) from exc

    seen: set[str] = set()
    for s in steps:
        if s.step_key in seen:
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail=f"步骤编排包含重复的 step_key：'{s.step_key}'",
            )
        seen.add(s.step_key)
    return steps


def redact_sensitive_text(raw: str) -> str:
    s = _SECRET_TOKEN_RE.sub("[REDACTED_SECRET]", raw or "")
    return _CAD_EXT_RE.sub("[受控工程源文件已脱敏]", s)


def sanitize_and_truncate_snapshot(
    obj: Any,
    *,
    max_list_items: int = MAX_SNAPSHOT_LIST_ITEMS,
    max_str_len: int = MAX_SNAPSHOT_STR_LEN,
    max_depth: int = 6,
    _depth: int = 0,
) -> Any:
    """对调试轨迹落盘快照做脱敏与体积截断保护（列表最多保留前 30 条并附 _total_rows / _truncated）。"""
    if obj is None or isinstance(obj, (bool, int, float)):
        return obj
    if isinstance(obj, str):
        clean = redact_sensitive_text(obj)
        if len(clean) > max_str_len:
            return clean[:max_str_len] + f"... [truncated {len(clean)} chars]"
        return clean
    if _depth >= max_depth:
        return "[max_depth_truncated]"
    if isinstance(obj, list):
        total = len(obj)
        sliced = [
            sanitize_and_truncate_snapshot(
                x,
                max_list_items=max_list_items,
                max_str_len=max_str_len,
                max_depth=max_depth,
                _depth=_depth + 1,
            )
            for x in obj[:max_list_items]
        ]
        if total > max_list_items:
            return {"items": sliced, "_total_rows": total, "_truncated": True}
        return sliced
    if isinstance(obj, dict):
        out: dict[str, Any] = {}
        trunc_total: int | None = None
        for k, v in obj.items():
            ks = str(k)
            if isinstance(v, list) and len(v) > max_list_items:
                out[ks] = [
                    sanitize_and_truncate_snapshot(
                        x,
                        max_list_items=max_list_items,
                        max_str_len=max_str_len,
                        max_depth=max_depth,
                        _depth=_depth + 1,
                    )
                    for x in v[:max_list_items]
                ]
                trunc_total = max(trunc_total or 0, len(v))
            else:
                out[ks] = sanitize_and_truncate_snapshot(
                    v,
                    max_list_items=max_list_items,
                    max_str_len=max_str_len,
                    max_depth=max_depth,
                    _depth=_depth + 1,
                )
        if trunc_total is not None:
            out["_total_rows"] = trunc_total
            out["_truncated"] = True
        return out
    return redact_sensitive_text(str(obj))[:max_str_len]


def _lookup_dotted_path(ctx: dict[str, Any], dotted_path: str) -> tuple[bool, Any]:
    """纯字典层级安全取值（支持 params.xxx、input.xxx、steps.step_a.xxx 或 step_a.xxx），缺失返回 (False, None)。"""
    parts = [p for p in dotted_path.split(".") if p]
    if not parts:
        return False, None

    # 优先从顶层 ctx 取，若首段不在 ctx 则尝试 ctx["steps"]
    cur: Any = ctx
    if parts[0] not in ctx and isinstance(ctx.get("steps"), dict) and parts[0] in ctx["steps"]:
        cur = ctx["steps"]

    for key in parts:
        if isinstance(cur, dict) and key in cur:
            cur = cur[key]
        else:
            return False, None
    return True, cur


def render_template_value(val: Any, ctx: dict[str, Any]) -> Any:
    """纯正则安全模板渲染：严禁 eval/str.format，缺失键优雅降级为空字符串而不抛异常。"""
    if isinstance(val, str):
        exact = _EXACT_VAR_RE.match(val.strip())
        if exact:
            found, resolved = _lookup_dotted_path(ctx, exact.group(1))
            if not found or resolved is None:
                return ""
            return resolved

        def _repl(match: re.Match[str]) -> str:
            found, resolved = _lookup_dotted_path(ctx, match.group(1))
            if not found or resolved is None:
                return ""
            return str(resolved)

        return _TEMPLATE_VAR_RE.sub(_repl, val)
    if isinstance(val, dict):
        return {str(k): render_template_value(v, ctx) for k, v in val.items()}
    if isinstance(val, list):
        return [render_template_value(x, ctx) for x in val]
    return val


def _compare_rule(actual: Any, cond: RuleCondition, ctx: dict[str, Any]) -> bool:
    target = cond.value
    if isinstance(target, str):
        if target.startswith(("params.", "input.")):
            found, resolved = _lookup_dotted_path(ctx, target)
            target = resolved if found else target
        else:
            target = render_template_value(target, ctx)

    op = cond.op
    if op == "not_empty":
        if actual is None:
            return False
        if isinstance(actual, (str, list, dict)):
            return len(actual) > 0
        return True
    if op == "contains":
        return str(target or "") in str(actual or "")
    if op == "eq":
        return actual == target or str(actual) == str(target)
    if op == "ne":
        return actual != target and str(actual) != str(target)

    try:
        a_num = float(actual)
        t_num = float(target)
    except (TypeError, ValueError):
        return False

    if op == "lt":
        return a_num < t_num
    if op == "lte":
        return a_num <= t_num
    if op == "gt":
        return a_num > t_num
    if op == "gte":
        return a_num >= t_num
    return False


def _run_rule_filter_step(
    step: RuleFilterStepConfig,
    ctx: dict[str, Any],
) -> dict[str, Any]:
    src = ctx["steps"].get(step.source_step_key)
    raw_items: Any = src
    if step.items_path:
        for seg in step.items_path.split("."):
            if isinstance(raw_items, dict):
                raw_items = raw_items.get(seg)
            else:
                raw_items = None
                break
    items_list = raw_items if isinstance(raw_items, list) else []

    matched: list[Any] = []
    for row in items_list:
        if not isinstance(row, dict):
            continue
        ok = True
        for cond in step.rules:
            found, actual = _lookup_dotted_path(row, cond.field)
            if not _compare_rule(actual if found else None, cond, ctx):
                ok = False
                break
        if ok:
            matched.append(row)
            if len(matched) >= step.max_items:
                break

    return {
        "source_step_key": step.source_step_key,
        "total_count": len(items_list),
        "matched_count": len(matched),
        "items": matched,
    }


def _extract_json_payload(raw_text: str) -> str:
    txt = (raw_text or "").strip()
    if txt.startswith("```"):
        lines = txt.splitlines()
        if lines and lines[0].startswith("```"):
            lines = lines[1:]
        if lines and lines[-1].strip() == "```":
            lines = lines[:-1]
        txt = "\n".join(lines).strip()
    start = txt.find("{")
    end = txt.rfind("}")
    if start != -1 and end != -1 and end > start:
        return txt[start : end + 1]
    return txt


def _build_deterministic_draft_json(
    *,
    schema_key: DraftOutputSchemaKey,
    employee: DigitalEmployeeItem,
    upstream_outputs: dict[str, Any],
    params: dict[str, Any],
) -> str:
    """离线/无可达 Live LLM 时生成严格符合 Pydantic v2 契约的确定性结构化 JSON。"""
    matched_items: list[dict[str, Any]] = []
    for val in upstream_outputs.values():
        if isinstance(val, dict) and isinstance(val.get("items"), list):
            matched_items = [x for x in val["items"] if isinstance(x, dict)][:10]

    cnt = len(matched_items)
    if schema_key == "rectify_draft":
        payload = {
            "output_schema_key": "rectify_draft",
            "summary": f"【{employee.code} 步骤编排结论】共梳理待关注项 {cnt} 条，请责任部门核对并补齐受控资料。",
            "target_department": employee.department or "工程技术中心",
            "rectify_items": matched_items,
            "note": "声明式步骤编排生成草稿，严格遵守用友只读与受控版隔离规范。",
        }
    elif schema_key == "dunning_draft":
        payload = {
            "output_schema_key": "dunning_draft",
            "summary": f"【{employee.code} 应收跟单结论】共匹配待催收条目 {cnt} 笔，请营销与财务确认后发出。",
            "total_drafts": cnt,
            "items": matched_items,
            "safety_rule": "人工审批确认前严禁自动对外发送。",
        }
    elif schema_key == "margin_alert_draft":
        min_m = float(params.get("min_margin_pct") or 15.0)
        payload = {
            "output_schema_key": "margin_alert_draft",
            "summary": f"【{employee.code} 采购毛利/齐套预警】按毛利红线 {min_m:.1f}% 匹配预警条目 {cnt} 条。",
            "target_department": "采购部",
            "min_margin_pct": min_m,
            "alert_items": matched_items,
            "note": "采购底价仅限红区与授权角色可见。",
        }
    else:
        payload = {
            "output_schema_key": "generic_summary",
            "summary": f"【{employee.code} {employee.name}】步骤编排执行完成，上游采集有效条目 {cnt} 条。",
            "highlights": [f"有效条目数：{cnt}", f"执行步骤上下文键：{', '.join(upstream_outputs.keys())}"],
            "requires_draft_review": cnt > 0,
        }
    return json.dumps(payload, ensure_ascii=False)


async def _run_llm_synthesize_step(
    db: AsyncSession,
    *,
    step: LlmSynthesizeStepConfig,
    employee: DigitalEmployeeItem,
    ctx: dict[str, Any],
    provider_override: str | None,
    skill_override: str | None,
) -> tuple[dict[str, Any], str, str, list[str], int, dict[str, Any]]:
    """执行 llm_synthesize：严格校验红区守卫、注入 Few-Shot、用 model_validate_json 校验并有界自纠错（<=2 次）。"""
    from app.services.ai_runtime.agent_runner import _format_few_shot_reference

    effective_skill = skill_override if skill_override is not None else employee.skill_markdown
    few_shot_ref = _format_few_shot_reference(employee.few_shot_examples)
    target_model_cls = DRAFT_OUTPUT_MODEL_MAP[step.output_schema_key]
    schema_hint = json.dumps(target_model_cls.model_json_schema(), ensure_ascii=False)[:1200]

    rendered_instruction = str(render_template_value(step.prompt_instruction, ctx))
    upstream_compact = json.dumps(
        sanitize_and_truncate_snapshot(ctx["steps"], max_list_items=10, max_str_len=400),
        ensure_ascii=False,
    )[:2400]

    system_prompt = (
        f"{effective_skill}{few_shot_ref}\n\n"
        f"【当前步骤指令】\n{rendered_instruction}\n"
        f"必须严格输出单个 JSON 对象，且 output_schema_key='{step.output_schema_key}'，满足以下 Schema：\n{schema_hint}"
    )
    user_prompt = f"业务参数：{json.dumps(ctx['params'], ensure_ascii=False)}\n上游步骤输出：\n{upstream_compact}"
    rendered_prompt = f"[SYSTEM]\n{system_prompt}\n\n[USER]\n{user_prompt}"

    # 1) 红区密级守卫校验（覆盖优先：调试级 provider_override > 步骤级 provider_key_override）
    req_provider = (provider_override or step.provider_key_override or "").strip() or None
    validated_provider_key, exec_mode = await _validate_candidate_provider_guard(
        db,
        effective_model_policy=employee.model_policy,
        candidate_provider_key=req_provider,
    )

    records = await load_all_llm_provider_records(db)
    # 若已由 _validate_candidate_provider_guard 放行 dev_cloud_fallback，则直接路由至该显式候选通道
    require_red = employee.model_policy == "local_only" and exec_mode != "dev_cloud_fallback"
    rec: dict[str, Any] | None = None
    model_name = "rule-engine"
    try:
        rec, model_name, _rerouted = _select_target_provider(
            records,
            requested_model=validated_provider_key or "",
            require_red_zone=require_red,
            red_zone_offline_policy="fallback_green_live" if exec_mode == "dev_cloud_fallback" else "strict_block",
        )
    except HTTPException:
        rec = None

    can_live = False
    if rec is not None:
        item = rec["item"]
        can_live = item.mode == "live" and (
            item.protocol == "ollama" or bool(rec.get("api_key")) or item.data_zone == "red_internal"
        )
        if can_live and item.protocol == "ollama":
            from app.services.ai_hub_service import probe_ollama_models

            online, _ = await probe_ollama_models(item.base_url)
            if not online:
                can_live = False

    validation_errors: list[str] = []
    retry_count = 0
    total_usage = {"prompt_tokens": 0, "completion_tokens": 0, "total_tokens": 0}
    max_retries = max(0, min(2, int(step.max_validation_retries)))

    if can_live and rec is not None:
        messages: list[dict[str, Any]] = [
            {"role": "system", "content": system_prompt},
            {"role": "user", "content": user_prompt},
        ]
        last_raw_text = ""
        for attempt in range(max_retries + 1):
            try:
                res = await _call_upstream_sync(
                    rec=rec,
                    model_name=model_name,
                    openai_messages=messages,
                    temperature=0.1,
                    max_tokens=min(1024, employee.max_tokens),
                )
            except Exception as exc:  # noqa: BLE001
                validation_errors.append(f"LLM 调用异常：{str(exc)[:180]}")
                break

            usage = dict(res.get("usage") or {})
            total_usage["prompt_tokens"] += int(usage.get("prompt_tokens") or 0)
            total_usage["completion_tokens"] += int(usage.get("completion_tokens") or 0)
            total_usage["total_tokens"] += int(usage.get("total_tokens") or 0)

            last_raw_text = str(res.get("content") or "")
            candidate_json = _extract_json_payload(last_raw_text)
            try:
                validated_obj = target_model_cls.model_validate_json(candidate_json)
                dumped = validated_obj.model_dump()
                dumped["_provider_key"] = rec["item"].provider_key
                dumped["_model_name"] = model_name
                dumped["_execution_mode"] = exec_mode
                return dumped, "ok", rendered_prompt, validation_errors, retry_count, total_usage
            except ValidationError as exc:
                err_summary = "; ".join(f"{'.'.join(str(p) for p in e['loc'])}: {e['msg']}" for e in exc.errors()[:4])
                validation_errors.append(f"第 {attempt + 1} 次校验失败：{err_summary}")
                if attempt < max_retries:
                    retry_count += 1
                    messages.append({"role": "assistant", "content": last_raw_text[:1000]})
                    messages.append(
                        {
                            "role": "user",
                            "content": (
                                f"你的输出未通过 Pydantic v2 Schema 校验：{err_summary}。\n"
                                f"请修正并仅返回合法 JSON，确保 output_schema_key='{step.output_schema_key}'。"
                            ),
                        }
                    )
                else:
                    # 超过最多 2 次自纠错上限 -> 降级保留原始文本并安全退出，绝不无限循环
                    fallback_json = _build_deterministic_draft_json(
                        schema_key=step.output_schema_key,
                        employee=employee,
                        upstream_outputs=ctx["steps"],
                        params=ctx["params"],
                    )
                    fb_obj = target_model_cls.model_validate_json(fallback_json).model_dump()
                    fb_obj["_raw_llm_fallback"] = redact_sensitive_text(last_raw_text)[:600]
                    fb_obj["_provider_key"] = rec["item"].provider_key
                    fb_obj["_model_name"] = model_name
                    fb_obj["_execution_mode"] = exec_mode
                    return fb_obj, "retried_fallback", rendered_prompt, validation_errors, retry_count, total_usage

    # 离线/Mock 或降级确定性路径：通过 model_validate_json 校验保证 100% 契约一致
    det_json = _build_deterministic_draft_json(
        schema_key=step.output_schema_key,
        employee=employee,
        upstream_outputs=ctx["steps"],
        params=ctx["params"],
    )
    det_obj = target_model_cls.model_validate_json(det_json).model_dump()
    det_obj["_provider_key"] = validated_provider_key or (rec["item"].provider_key if rec else "deterministic")
    det_obj["_model_name"] = model_name
    det_obj["_execution_mode"] = exec_mode
    final_status = "retried_fallback" if validation_errors else "ok"
    return det_obj, final_status, rendered_prompt, validation_errors, retry_count, total_usage


def _run_guardrail_check_step(
    step: GuardrailCheckStepConfig,
    *,
    ctx: dict[str, Any],
    current_user: dict[str, Any],
) -> tuple[dict[str, Any], bool]:
    blob = json.dumps(ctx["steps"], ensure_ascii=False)
    violations: list[str] = []

    if step.forbid_cad_links and _CAD_EXT_RE.search(blob):
        violations.append("检出疑似 .DWG/.SLDPRT 等工程源图文件名或链接泄露")

    if step.forbid_secrets and _SECRET_TOKEN_RE.search(blob):
        violations.append("检出疑似密钥/Token/私钥敏感凭证泄露")

    if step.forbid_sensitive_price_when_restricted and not _can_view_cost(current_user):
        # 仅检查是否存在非空的敏感底价字段值
        def _has_exposed_price(node: Any) -> bool:
            if isinstance(node, dict):
                for k, v in node.items():
                    if str(k) in _SENSITIVE_PRICE_KEYS and v is not None:
                        return True
                    if _has_exposed_price(v):
                        return True
            elif isinstance(node, list):
                return any(_has_exposed_price(x) for x in node[:50])
            return False

        if _has_exposed_price(ctx["steps"]):
            violations.append("当前登录角色无敏感底价权限，拦截包含采购成本/底价字段的输出")

    if step.required_fields:
        latest_dict: dict[str, Any] = {}
        for val in reversed(list(ctx["steps"].values())):
            if isinstance(val, dict):
                latest_dict = val
                break
        for rf in step.required_fields:
            if not latest_dict.get(rf):
                violations.append(f"缺少必填输出字段：{rf}")

    passed = len(violations) == 0
    return {"passed": passed, "violations": violations}, passed


async def execute_step_pipeline(
    db: AsyncSession,
    *,
    employee: DigitalEmployeeItem,
    steps: list[PipelineStepConfig],
    input_payload: dict[str, Any],
    params: dict[str, Any],
    current_user: dict[str, Any],
    prior_step_traces: list[dict[str, Any]] | None = None,
    start_from_step_index: int = 0,
    single_step_only: bool = False,
    mock_step_outputs: dict[str, Any] | None = None,
    provider_override: str | None = None,
    skill_override: str | None = None,
) -> dict[str, Any]:
    """顺序执行声明式步骤编排，支持断点重放、离线 Mock 注入与白盒轨迹脱敏截断。"""
    t_all = time.monotonic()
    mocks = dict(mock_step_outputs or {})
    ctx: dict[str, Any] = {
        "input": dict(input_payload or {}),
        "params": dict(params or {}),
        "steps": {},
    }
    traces: list[StepTraceItem] = []
    tool_trace: list[str] = []
    prior_by_idx = {int(t.get("step_index", -1)): t for t in (prior_step_traces or []) if isinstance(t, dict)}

    pipeline_status = "completed"
    blocked_violations: list[str] = []
    total_tokens = {"prompt_tokens": 0, "completion_tokens": 0, "total_tokens": 0}
    last_llm_output: dict[str, Any] | None = None
    used_provider = "deterministic"
    used_model = "rule-engine"

    for idx, step in enumerate(steps):
        # 断点重放：0 .. start_from_step_index - 1 直接复用历史 output_snapshot，0 次重复查库
        if idx < start_from_step_index:
            prior = prior_by_idx.get(idx)
            cached_out = prior.get("output_snapshot") if prior else {}
            ctx["steps"][step.step_key] = cached_out
            if prior and step.step_type == "tool_call":
                tool_trace.append(step.tool_name)
            elif prior and step.step_type == "kb_retrieve":
                tool_trace.append("search_enterprise_kb")
            traces.append(
                StepTraceItem(
                    step_index=idx,
                    step_key=step.step_key,
                    step_type=step.step_type,
                    title=step.title,
                    status="cached",
                    input_snapshot=prior.get("input_snapshot", {}) if prior else {},
                    output_snapshot=sanitize_and_truncate_snapshot(cached_out),
                    duration_ms=0,
                    replayed_cached=True,
                )
            )
            continue

        if not step.enabled:
            traces.append(
                StepTraceItem(
                    step_index=idx,
                    step_key=step.step_key,
                    step_type=step.step_type,
                    title=step.title,
                    status="skipped",
                    duration_ms=0,
                )
            )
            if single_step_only and idx == start_from_step_index:
                break
            continue

        t0 = time.monotonic()

        # 离线 Mock 注入：命中 step_key 直接注入模拟数据并标记 mocked=True
        if step.step_key in mocks:
            mock_val = mocks[step.step_key]
            ctx["steps"][step.step_key] = mock_val
            if step.step_type == "tool_call":
                tool_trace.append(step.tool_name)
            elif step.step_type == "kb_retrieve":
                tool_trace.append("search_enterprise_kb")
            traces.append(
                StepTraceItem(
                    step_index=idx,
                    step_key=step.step_key,
                    step_type=step.step_type,
                    title=step.title,
                    status="mocked",
                    input_snapshot={"mock_injected": True},
                    output_snapshot=sanitize_and_truncate_snapshot(mock_val),
                    duration_ms=max(1, int((time.monotonic() - t0) * 1000)),
                    mocked=True,
                )
            )
            if single_step_only and idx == start_from_step_index:
                break
            continue

        if isinstance(step, ToolCallStepConfig):
            if step.tool_name not in employee.allowed_tools:
                raise HTTPException(
                    status_code=status.HTTP_403_FORBIDDEN,
                    detail=f"步骤 '{step.step_key}' 调用了未授权的工具 '{step.tool_name}'",
                )
            rendered_args = render_template_value(step.args_template, ctx)
            out = await execute_semantic_tool(
                db,
                tool_name=step.tool_name,
                arguments=rendered_args if isinstance(rendered_args, dict) else {},
                current_user=current_user,
                allowed_names=employee.allowed_tools,
            )
            ctx["steps"][step.step_key] = out
            tool_trace.append(step.tool_name)
            traces.append(
                StepTraceItem(
                    step_index=idx,
                    step_key=step.step_key,
                    step_type=step.step_type,
                    title=step.title,
                    status="ok",
                    input_snapshot=sanitize_and_truncate_snapshot({"tool_name": step.tool_name, "args": rendered_args}),
                    output_snapshot=sanitize_and_truncate_snapshot(out),
                    duration_ms=max(1, int((time.monotonic() - t0) * 1000)),
                )
            )
        elif isinstance(step, RuleFilterStepConfig):
            out = _run_rule_filter_step(step, ctx)
            ctx["steps"][step.step_key] = out
            traces.append(
                StepTraceItem(
                    step_index=idx,
                    step_key=step.step_key,
                    step_type=step.step_type,
                    title=step.title,
                    status="ok",
                    input_snapshot={"source_step_key": step.source_step_key, "rules_count": len(step.rules)},
                    output_snapshot=sanitize_and_truncate_snapshot(out),
                    duration_ms=max(1, int((time.monotonic() - t0) * 1000)),
                )
            )
        elif isinstance(step, KbRetrieveStepConfig):
            rendered_q = str(render_template_value(step.query_template, ctx)) or employee.department
            kb_args = {
                "query": rendered_q[:200],
                "project_code": str(ctx["input"].get("project_code") or ""),
                "limit": step.top_k,
            }
            out = await execute_semantic_tool(
                db,
                tool_name="search_enterprise_kb",
                arguments=kb_args,
                current_user=current_user,
                allowed_names=employee.allowed_tools
                if "search_enterprise_kb" in employee.allowed_tools
                else [*employee.allowed_tools, "search_enterprise_kb"],
            )
            ctx["steps"][step.step_key] = out
            tool_trace.append("search_enterprise_kb")
            traces.append(
                StepTraceItem(
                    step_index=idx,
                    step_key=step.step_key,
                    step_type=step.step_type,
                    title=step.title,
                    status="ok",
                    input_snapshot=sanitize_and_truncate_snapshot({**kb_args, "only_controlled": step.only_controlled}),
                    output_snapshot=sanitize_and_truncate_snapshot(out),
                    duration_ms=max(1, int((time.monotonic() - t0) * 1000)),
                )
            )
        elif isinstance(step, LlmSynthesizeStepConfig):
            llm_out, step_status, rendered_prompt, val_errs, retries, usage = await _run_llm_synthesize_step(
                db,
                step=step,
                employee=employee,
                ctx=ctx,
                provider_override=provider_override,
                skill_override=skill_override,
            )
            ctx["steps"][step.step_key] = llm_out
            last_llm_output = llm_out
            used_provider = str(llm_out.get("_provider_key") or used_provider)
            used_model = str(llm_out.get("_model_name") or used_model)
            for tk in ("prompt_tokens", "completion_tokens", "total_tokens"):
                total_tokens[tk] += int(usage.get(tk) or 0)
            traces.append(
                StepTraceItem(
                    step_index=idx,
                    step_key=step.step_key,
                    step_type=step.step_type,
                    title=step.title,
                    status=step_status,
                    input_snapshot={"output_schema_key": step.output_schema_key, "provider_override": provider_override or step.provider_key_override},
                    output_snapshot=sanitize_and_truncate_snapshot(llm_out),
                    rendered_prompt=redact_sensitive_text(rendered_prompt)[:4000],
                    validation_errors=val_errs,
                    retry_count=retries,
                    duration_ms=max(1, int((time.monotonic() - t0) * 1000)),
                    token_usage=usage,
                )
            )
        elif isinstance(step, GuardrailCheckStepConfig):
            guard_out, passed = _run_guardrail_check_step(step, ctx=ctx, current_user=current_user)
            ctx["steps"][step.step_key] = guard_out
            traces.append(
                StepTraceItem(
                    step_index=idx,
                    step_key=step.step_key,
                    step_type=step.step_type,
                    title=step.title,
                    status="ok" if passed else "blocked",
                    input_snapshot={"forbid_cad_links": step.forbid_cad_links, "forbid_secrets": step.forbid_secrets},
                    output_snapshot=guard_out,
                    validation_errors=list(guard_out["violations"]),
                    duration_ms=max(1, int((time.monotonic() - t0) * 1000)),
                )
            )
            if not passed:
                pipeline_status = "blocked_guardrail"
                blocked_violations.extend(guard_out["violations"])
                break

        if single_step_only and idx == start_from_step_index:
            break

    total_ms = max(1, int((time.monotonic() - t_all) * 1000))
    summary = str((last_llm_output or {}).get("summary") or f"【{employee.code}】步骤编排执行结束（共 {len(traces)} 步）。")
    if pipeline_status == "blocked_guardrail":
        summary = f"【门禁拦截】{'; '.join(blocked_violations)}"

    is_draft = bool(
        last_llm_output
        and (
            last_llm_output.get("output_schema_key") in ("rectify_draft", "dunning_draft", "margin_alert_draft")
            or last_llm_output.get("requires_draft_review")
        )
    )
    run_status = "failed" if pipeline_status == "blocked_guardrail" else ("draft_pending_review" if is_draft else "completed")

    return {
        "pipeline_status": pipeline_status,
        "status": run_status,
        "output_summary": redact_sensitive_text(summary),
        "structured_output": sanitize_and_truncate_snapshot(
            {
                "pipeline_executed": True,
                "steps_executed": len(traces),
                "tools_used": list(dict.fromkeys(tool_trace)),
                "guardrail_violations": blocked_violations,
                "final_step_output": last_llm_output or {},
            }
        ),
        "draft_action_type": str((last_llm_output or {}).get("output_schema_key")) if is_draft else None,
        "draft_payload": sanitize_and_truncate_snapshot(last_llm_output) if is_draft and last_llm_output else None,
        "tool_trace": list(dict.fromkeys(tool_trace)),
        "step_traces": [t.model_dump() for t in traces],
        "token_usage": total_tokens,
        "provider_key": used_provider,
        "model_name": used_model,
        "duration_ms": total_ms,
    }
