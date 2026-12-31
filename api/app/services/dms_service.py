"""群晖 NAS 文控治理控制面核心服务（零大文件流量穿行平台 · 纯 NAS 内部移交/拷贝/审核编排）。

设计原则：
1. 平台不承载上传与下载流量：用户日常上传、编辑、查看、下载均直接跳转群晖 DSM / Drive（可配置 SYNOLOGY_WEB_URL）；
2. 4 大纯 NAS 内部移交闭环（全流程调用群晖 FileStation CopyMove/Rename，代码级禁用 Delete）：
   - 新发布 (publish)：用户浏览并选定自己 /homes/<全拼>/ 下的文件 -> 明确目标目录 + 文件名规范校验 -> NAS 内部 Copy 至 INBOX（保留个人 home 备份）-> 主管+文控审批 -> NAS 内部 Move 上架正式区；
   - 升版修正 (upgrade)：点击「检出修订草稿」-> 正式区原版保留不断供，NAS 内部 Copy 一份规范新版至用户 /homes/<全拼>/待修订草稿/ -> 强制要求用该检出草稿修订后再 Copy 移交 INBOX -> 审批通过后 NAS 内部原子完成「旧版 Move 入冷库 _已替代_YYYYMMDD + 新版 Move 上架正式区」；
   - 历史作废 (obsolete)：选中正式区文件 -> 审批通过 -> NAS 内部 Move 至 ARC_历史归档冷库/已作废文件/..._已作废_YYYYMMDD；
   - 移交 AI 语料库 (to_ai)：选中脱敏正式文件（或个人 home 脱敏稿）+ AI 分类目录 -> 审批核验无涉密 -> NAS 内部 Copy 至 /AI_知识语料库/<分类>/ 供 WeKnora 只读摄取。
"""

from __future__ import annotations

import asyncio
import json
import logging
import mimetypes
import re
import secrets
import time
import uuid
from datetime import datetime, timedelta
from pathlib import Path
from typing import Any

from fastapi import HTTPException, status
from sqlalchemy import text
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import settings
from app.core.security import utc_now_naive
from app.integrations.synology_client import (
    STANDARD_PROJECT_SUBDIRS,
    SynologyClient,
    build_synology_web_url,
)
from app.services.dingtalk_notify_service import send_dingtalk_work_card
from app.services.dms_encryption_guard import inspect_file_header
from app.services.nas_username_service import (
    chinese_name_to_pinyin_account,
    chinese_text_to_pinyin_pair,
    sanitize_account_token,
)

logger = logging.getLogger("ironman.dms")

_BLOCKED_CAD_SOURCE_EXTS = frozenset({".sldprt", ".sldasm", ".slddrw", ".dwg", ".dxf"})
_UNSAFE_FILENAME_RE = re.compile(r"[\\/:*?\"<>|\r\n\t]+")
_TRAILING_VERSION_RE = re.compile(r"[_\-\s]*v\d+(?:\.\d+)?$", re.IGNORECASE)
_VERSION_PARSE_RE = re.compile(r"^v?(\d+)(?:\.(\d+))?$", re.IGNORECASE)
_JUNK_WORDS_RE = re.compile(r"(最终版|修改版|定稿|副本|新建|草稿|copy|final|temp)", re.IGNORECASE)
_STD_VERSION_SUFFIX_RE = re.compile(r"_V\d+\.\d+$")

ALL_ROOT_ZONES: tuple[str, ...] = (
    "PUB_公司制度与公共区",
    "DEPT_部门受控区",
    "PROJ_项目交付主库",
    "LIB_研发标准件与通用库",
    "SUB_摩世勒独立区",
    "AI_知识语料库",
)

PUB_CATEGORIES: tuple[str, ...] = (
    "公司制度",
    "公文模板",
    "正版软件白名单下载",
)

LIB_CATEGORIES: tuple[str, ...] = (
    "SolidWorks_Toolbox",
    "国标与外购件3D库",
    "图框与标准模板",
)

SUB_DEPTS: tuple[str, ...] = (
    "外贸部",
    "工程技术中心",
    "财务部",
)

STANDARD_IRONMAN_DEPTS: tuple[str, ...] = (
    "工程技术中心",
    "研发中心",
    "采购部",
    "质量管理部",
    "生产车间",
    "营销部",
    "外贸部",
    "客服部",
    "项目部",
    "财务部",
    "行政人事部",
    "数字化部",
    "董事办",
    "总经办",
)

AI_CATEGORIES: tuple[str, ...] = (
    "国家与行业标准",
    "脱敏标书与方案",
    "3D装配SOP",
    "常见问题库",
)

STANDARD_BUSINESS_LINES: tuple[str, ...] = (
    "储能_宁德项目",
    "工业消防_电力石油",
    "外贸与海外项目",
    "民用与建筑消防",
)

# 6 大受控区二级目录 SWR 缓存（先返回缓存秒开，后台异步同步群晖真实目录，有新增自动补充）
_ZONE_CATEGORIES_CACHE_TTL_SECONDS = 300.0
_ZONE_CATEGORIES_CACHE: dict[str, dict[str, Any]] = {}
_ZONE_CATEGORIES_BG_TASKS: set[asyncio.Task[Any]] = set()

_DOC_CODE_RE = re.compile(r"^[A-Z0-9][A-Z0-9\-]{2,63}$")

PUB_CATEGORY_CODES: dict[str, str] = {
    "公司制度": "ZD",
    "公文模板": "MB",
    "正版软件白名单下载": "SW",
}

DEPT_SHORT_CODES: dict[str, str] = {
    "工程技术中心": "ENG",
    "研发中心": "RD",
    "采购部": "PUR",
    "质量管理部": "QA",
    "生产车间": "MFG",
    "营销部": "SAL",
    "外贸部": "EXP",
    "客服部": "CS",
    "项目部": "PM",
    "财务部": "FIN",
    "行政人事部": "HR",
    "数字化部": "IT",
    "董事办": "BOD",
    "总经办": "GM",
}

PROJ_SUBDIR_CODES: dict[str, str] = {
    "正式发布图纸_PDF": "PDF",
    "BOM与采购清单": "BOM",
    "商务与合同": "CON",
    "质量与现场交付": "QA",
    "工程源图_CAD与SW": "CAD",
}

LIB_CATEGORY_CODES: dict[str, str] = {
    "SolidWorks_Toolbox": "TBX",
    "国标与外购件3D库": "STD",
    "图框与标准模板": "TPL",
}

AI_CATEGORY_CODES: dict[str, str] = {
    "国家与行业标准": "STD",
    "脱敏标书与方案": "BID",
    "3D装配SOP": "SOP",
    "常见问题库": "FAQ",
}


_CODE_TOKEN_CLEAN_RE = re.compile(r"[^A-Z0-9\-]+")


def _sanitize_code_token(raw: str | None, *, fallback: str = "", max_len: int = 24) -> str:
    if not raw or not raw.strip():
        return fallback
    cleaned = re.sub(r"[\s_]+", "-", raw.strip().upper())
    cleaned = _CODE_TOKEN_CLEAN_RE.sub("", cleaned)
    cleaned = re.sub(r"-{2,}", "-", cleaned).strip("-")
    if not cleaned:
        return fallback
    return cleaned[:max_len].strip("-") or fallback


_VALID_YEAR_FORMATS = ("YYYYMM", "YYMM", "YYYY", "YY")


def _normalize_year_format(raw: Any, fallback: str = "YYYYMM") -> str:
    val = str(raw or "").strip().upper()
    return val if val in _VALID_YEAR_FORMATS else fallback


def _format_date_token(dt_cn: datetime, year_format: str) -> str:
    yf = _normalize_year_format(year_format, "YYYYMM")
    if yf == "YYYYMM":
        return dt_cn.strftime("%Y%m")
    if yf == "YYMM":
        return dt_cn.strftime("%y%m")
    if yf == "YY":
        return dt_cn.strftime("%y")
    return dt_cn.strftime("%Y")


def _default_coding_rule_specs() -> list[dict[str, Any]]:
    return [
        {
            "root_zone": "PUB_公司制度与公共区",
            "label": "公司制度与公共区",
            "prefix": "TR-PUB",
            "include_year": True,
            "year_format": "YYYYMM",
            "seq_digits": 3,
            "type_placeholder": "{分类码}",
            "sample_type": "ZD",
            "description": "企业/区前缀 - 分类码 - 年月(YYYYMM，可调) - 顺序号；支持管理员自定义修改编码类型与逐级结构",
            "code_map": dict(PUB_CATEGORY_CODES),
        },
        {
            "root_zone": "DEPT_部门受控区",
            "label": "部门受控区",
            "prefix": "TR-DEPT",
            "include_year": True,
            "year_format": "YYYYMM",
            "seq_digits": 3,
            "type_placeholder": "{部门码}",
            "sample_type": "FIN",
            "description": "企业/区前缀 - 部门码 - 年月(YYYYMM，可调) - 顺序号；支持管理员自定义修改部门编码类型与逐级结构",
            "code_map": dict(DEPT_SHORT_CODES),
        },
        {
            "root_zone": "PROJ_项目交付主库",
            "label": "项目交付主库",
            "prefix": "",
            "include_year": False,
            "year_format": "YYYYMM",
            "seq_digits": 3,
            "type_placeholder": "{子目录码}",
            "sample_type": "PDF",
            "description": "ERP项目编号 - 分区类型码(PDF发布图/CAD工程原图/BOM清单/CON商务/QA质检) - 顺序号；支持自定义类型码与可选年月段",
            "code_map": dict(PROJ_SUBDIR_CODES),
        },
        {
            "root_zone": "LIB_研发标准件与通用库",
            "label": "研发标准件与通用库",
            "prefix": "TR-LIB",
            "include_year": False,
            "year_format": "YYYYMM",
            "seq_digits": 3,
            "type_placeholder": "{分类码}",
            "sample_type": "TPL",
            "description": "企业/区前缀 - 库分类码(TBX/STD/TPL等) - 顺序号；支持自定义分类编码类型与可选年月段",
            "code_map": dict(LIB_CATEGORY_CODES),
        },
        {
            "root_zone": "SUB_摩世勒独立区",
            "label": "摩世勒独立区",
            "prefix": "MSL",
            "include_year": True,
            "year_format": "YYYYMM",
            "seq_digits": 3,
            "type_placeholder": "{部门码}",
            "sample_type": "EXP",
            "description": "子公司前缀 - 部门码 - 年月(YYYYMM，可调) - 顺序号；支持自定义子公司前缀与部门编码",
            "code_map": {k: DEPT_SHORT_CODES[k] for k in SUB_DEPTS if k in DEPT_SHORT_CODES},
        },
        {
            "root_zone": "AI_知识语料库",
            "label": "AI 知识语料库",
            "prefix": "TR-AI",
            "include_year": True,
            "year_format": "YYYYMM",
            "seq_digits": 3,
            "type_placeholder": "{分类码}",
            "sample_type": "BID",
            "description": "企业/区前缀 - AI语料分类码(STD/BID/SOP/FAQ等) - 年月(YYYYMM，可调) - 顺序号；支持自定义语料分类码",
            "code_map": dict(AI_CATEGORY_CODES),
        },
    ]


def _compose_coding_rule_item(
    spec: dict[str, Any],
    override: dict[str, Any] | None = None,
) -> dict[str, Any]:
    ov = override if isinstance(override, dict) else {}
    now_cn = utc_now_naive() + timedelta(hours=8)
    root_zone = spec["root_zone"]

    prefix = (
        _sanitize_code_token(str(ov.get("prefix") or ""), fallback="")
        if "prefix" in ov
        else spec["prefix"]
    )
    include_year = bool(ov["include_year"]) if "include_year" in ov else bool(spec["include_year"])
    year_format = _normalize_year_format(ov.get("year_format"), spec["year_format"])
    raw_digits = ov.get("seq_digits", spec["seq_digits"])
    try:
        seq_digits = max(2, min(5, int(raw_digits)))
    except (TypeError, ValueError):
        seq_digits = int(spec["seq_digits"])

    code_map: dict[str, str] = {}
    if isinstance(ov.get("code_map"), dict) and len(ov["code_map"]) > 0:
        for k, v in ov["code_map"].items():
            kn = str(k or "").strip()
            vn = _sanitize_code_token(str(v or ""), fallback="")
            if kn and vn:
                code_map[kn] = vn
    if not code_map:
        code_map = dict(spec["code_map"])

    year_val = _format_date_token(now_cn, year_format)
    seq_placeholder = "N" * seq_digits
    seq_sample = "1".zfill(seq_digits)
    sample_type = next(iter(code_map.values()), spec["sample_type"])

    formula_parts: list[str] = []
    example_parts: list[str] = []
    if prefix:
        formula_parts.append(prefix)
        example_parts.append(prefix)
    if root_zone == "PROJ_项目交付主库":
        formula_parts.append("{项目号}")
        example_parts.append(f"IMA{now_cn.strftime('%Y')}01")
    formula_parts.append(spec["type_placeholder"])
    example_parts.append(sample_type)
    if include_year:
        formula_parts.append(f"{{{year_format}}}")
        example_parts.append(year_val)
    formula_parts.append(f"{{{seq_placeholder}}}")
    example_parts.append(seq_sample)

    desc = str(ov.get("description") or "").strip() or spec["description"]
    return {
        "root_zone": root_zone,
        "label": spec["label"],
        "prefix": prefix,
        "include_year": include_year,
        "year_format": year_format,
        "seq_digits": seq_digits,
        "formula": "-".join(formula_parts),
        "example": "-".join(example_parts),
        "description": desc,
        "code_map": code_map,
    }


def get_coding_rules_catalog(
    overrides: dict[str, Any] | None = None,
) -> list[dict[str, Any]]:
    """返回全域 6 大受控区的标准文控编码规范（合并数据库自定义配置与内置默认值）。"""
    ov_map = overrides if isinstance(overrides, dict) else {}
    return [
        _compose_coding_rule_item(spec, ov_map.get(spec["root_zone"]))
        for spec in _default_coding_rule_specs()
    ]


async def get_effective_coding_rules_catalog(db: AsyncSession) -> list[dict[str, Any]]:
    """从 dms_governance_settings.coding_rules 读取自定义编码类型与逐级规则，旧库未迁移时优雅降级。"""
    overrides: dict[str, Any] = {}
    try:
        async with db.begin_nested():
            row = (
                await db.execute(
                    text("SELECT coding_rules FROM dms_governance_settings WHERE id = 'default' LIMIT 1")
                )
            ).mappings().first()
            if row and row.get("coding_rules"):
                raw = row["coding_rules"]
                if isinstance(raw, str):
                    overrides = json.loads(raw)
                elif isinstance(raw, dict):
                    overrides = raw
    except (SQLAlchemyError, ValueError, TypeError) as exc:
        logger.warning("读取 dms_governance_settings.coding_rules 失败，降级使用内置编码规范: %s", exc)
    # 自动把 SWR 缓存同步到的群晖新增二级目录合并进编码类型映射表（自动推导拼音码），保证命名规范/治理配置/移交向导全生态同步
    catalog = get_coding_rules_catalog(overrides)
    for rule in catalog:
        rz = rule["root_zone"]
        if rz == "PROJ_项目交付主库":
            # 项目主库的编码类型对应项目内 5 大子目录（PDF/CAD/BOM/CON/QA），而非顶层业务线
            continue
        cached_entry = _ZONE_CATEGORIES_CACHE.get(rz)
        if not cached_entry:
            continue
        cmap = dict(rule.get("code_map") or {})
        fallback_tok = next(iter(cmap.values()), "DOC")
        for folder_name in cached_entry.get("categories") or []:
            fn = str(folder_name or "").strip()
            if fn and fn not in cmap:
                cmap[fn] = _derive_category_code(fn, cmap, fallback_tok)
        rule["code_map"] = cmap
    return catalog


async def update_coding_rules(
    db: AsyncSession,
    *,
    rules: list[dict[str, Any]],
    actor: dict[str, Any],
    client_ip: str | None = None,
) -> list[dict[str, Any]]:
    if not _is_platform_admin(actor):
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="仅平台管理员 / 数字化部可修改全域编码类型与逐级规则",
        )
    specs_by_zone = {s["root_zone"]: s for s in _default_coding_rule_specs()}
    # 先合并已有配置，确保单次只传部分区时不会丢失其它区配置
    existing: dict[str, Any] = {}
    try:
        async with db.begin_nested():
            row = (
                await db.execute(
                    text("SELECT coding_rules FROM dms_governance_settings WHERE id = 'default' LIMIT 1")
                )
            ).mappings().first()
            if row and isinstance(row.get("coding_rules"), dict):
                existing = dict(row["coding_rules"])
            elif row and isinstance(row.get("coding_rules"), str):
                existing = json.loads(row["coding_rules"])
    except (SQLAlchemyError, ValueError, TypeError):
        existing = {}

    for item in rules:
        rz = str(item.get("root_zone") or "")
        if rz not in specs_by_zone:
            raise HTTPException(status_code=400, detail=f"未知受控区：{rz}")
        raw_prefix = str(item.get("prefix") or "").strip()
        clean_prefix = _sanitize_code_token(raw_prefix, fallback="")
        if raw_prefix and not clean_prefix:
            raise HTTPException(
                status_code=400,
                detail=f"{rz} 的前缀格式不合法，仅允许大写字母、数字与连字符 -",
            )
        raw_map = item.get("code_map") or {}
        clean_map: dict[str, str] = {}
        for k, v in raw_map.items():
            kn = str(k or "").strip()
            vn = _sanitize_code_token(str(v or ""), fallback="")
            if not kn:
                continue
            if not vn:
                raise HTTPException(
                    status_code=400,
                    detail=f"{rz} 中类型「{kn}」的编码不合法，请填写大写字母/数字（如 PDF、CAD、ZD）",
                )
            clean_map[kn] = vn
        if not clean_map:
            raise HTTPException(
                status_code=400,
                detail=f"{rz} 至少需要保留 1 个编码类型映射",
            )
        year_format = _normalize_year_format(item.get("year_format"), "YYYYMM")
        seq_digits = max(2, min(5, int(item.get("seq_digits", 3))))
        existing[rz] = {
            "prefix": clean_prefix,
            "include_year": bool(item.get("include_year", True)),
            "year_format": year_format,
            "seq_digits": seq_digits,
            "description": str(item.get("description") or "").strip() or specs_by_zone[rz]["description"],
            "code_map": clean_map,
        }

    now = utc_now_naive()
    actor_name = str(actor.get("name") or actor.get("username") or "管理员")
    await db.execute(
        text(
            """
            INSERT INTO dms_governance_settings (
                id, require_manager_for_publish, require_manager_for_upgrade,
                require_manager_for_to_ai, require_manager_for_obsolete,
                allow_self_approve, coding_rules, updated_by, updated_at
            ) VALUES (
                'default', false, false, false, true, true, CAST(:cr AS jsonb), :uby, :now
            )
            ON CONFLICT (id) DO UPDATE SET
                coding_rules = EXCLUDED.coding_rules,
                updated_by = EXCLUDED.updated_by,
                updated_at = EXCLUDED.updated_at
            """
        ),
        {
            "cr": json.dumps(existing, ensure_ascii=False),
            "uby": actor_name,
            "now": now,
        },
    )
    await _write_audit(
        db,
        action="update_coding_rules",
        summary=f"更新文控编码类型与逐级规则（涉及 {len(rules)} 个受控区）",
        actor=actor,
        client_ip=client_ip,
    )
    await db.commit()
    return await get_effective_coding_rules_catalog(db)


async def reset_coding_rules(
    db: AsyncSession,
    *,
    actor: dict[str, Any],
    client_ip: str | None = None,
) -> list[dict[str, Any]]:
    if not _is_platform_admin(actor):
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="仅平台管理员 / 数字化部可恢复默认编码规则",
        )
    now = utc_now_naive()
    actor_name = str(actor.get("name") or actor.get("username") or "管理员")
    await db.execute(
        text(
            """
            INSERT INTO dms_governance_settings (
                id, require_manager_for_publish, require_manager_for_upgrade,
                require_manager_for_to_ai, require_manager_for_obsolete,
                allow_self_approve, coding_rules, updated_by, updated_at
            ) VALUES (
                'default', false, false, false, true, true, '{}'::jsonb, :uby, :now
            )
            ON CONFLICT (id) DO UPDATE SET
                coding_rules = '{}'::jsonb,
                updated_by = EXCLUDED.updated_by,
                updated_at = EXCLUDED.updated_at
            """
        ),
        {"uby": actor_name, "now": now},
    )
    await _write_audit(
        db,
        action="reset_coding_rules",
        summary="恢复文控 6 大受控区默认编码类型与规则",
        actor=actor,
        client_ip=client_ip,
    )
    await db.commit()
    return await get_effective_coding_rules_catalog(db)


def _dept_to_short_code(
    dept_name: str | None,
    code_map: dict[str, str] | None = None,
) -> str:
    dn = (dept_name or "").strip()
    active_map = code_map if code_map else DEPT_SHORT_CODES
    if dn in active_map:
        return active_map[dn]
    for k, v in active_map.items():
        if k in dn or dn in k:
            return v
    if dn in DEPT_SHORT_CODES:
        return DEPT_SHORT_CODES[dn]
    token = sanitize_account_token(chinese_name_to_pinyin_account(dn, fallback="GEN")).upper()
    return (token[:4] if token else "GEN")


def normalize_doc_code(raw: str | None) -> str | None:
    if not raw or not raw.strip():
        return None
    return re.sub(r"[\s_]+", "-", raw.strip().upper()).strip("-")


async def _ensure_doc_code_unique(
    db: AsyncSession,
    doc_code: str,
    *,
    exclude_doc_id: str | None = None,
) -> None:
    if not _DOC_CODE_RE.match(doc_code):
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=f"文档编码格式不合规（{doc_code}）：仅允许大写字母、数字与连字符 -，长度 3~64 位，如 TR-PUB-ZD-2026-001",
        )
    doc_hit = (
        await db.execute(
            text(
                "SELECT id, title FROM dms_documents WHERE UPPER(doc_code) = :code"
                + (" AND id <> :excl" if exclude_doc_id else "")
                + " LIMIT 1"
            ),
            {"code": doc_code.upper(), **({"excl": exclude_doc_id} if exclude_doc_id else {})},
        )
    ).mappings().first()
    if doc_hit:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail=f"文档编码 {doc_code} 已被受控文档「{doc_hit['title']}」占用，请修改流水号或点击自动生成新编码",
        )
    req_hit = (
        await db.execute(
            text(
                """
                SELECT req_no, title FROM dms_change_requests
                WHERE UPPER(COALESCE(doc_code, '')) = :code
                  AND status IN ('pending_manager', 'pending_controller')
                LIMIT 1
                """
            ),
            {"code": doc_code.upper()},
        )
    ).mappings().first()
    if req_hit:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail=f"文档编码 {doc_code} 正在审批单 {req_hit['req_no']}（{req_hit['title']}）审核中，请换用下一个流水号",
        )


def _derive_category_code(name: str, code_map: dict[str, str], fallback: str) -> str:
    clean_name = (name or "").strip()
    if clean_name in code_map:
        return code_map[clean_name]
    if clean_name:
        _, initials = chinese_text_to_pinyin_pair(clean_name)
        token = _sanitize_code_token(initials[:4] if initials else "", fallback="")
        if token and len(token) >= 2:
            return token
    return next(iter(code_map.values()), fallback)


def _default_zone_categories(
    root_zone: str,
    *,
    departments: list[str] | None = None,
) -> list[str]:
    if root_zone == "PUB_公司制度与公共区":
        return list(PUB_CATEGORIES)
    if root_zone == "DEPT_部门受控区":
        return list(departments) if departments else list(STANDARD_IRONMAN_DEPTS)
    if root_zone == "PROJ_项目交付主库":
        return list(STANDARD_BUSINESS_LINES)
    if root_zone == "LIB_研发标准件与通用库":
        return list(LIB_CATEGORIES)
    if root_zone == "SUB_摩世勒独立区":
        return list(SUB_DEPTS)
    if root_zone == "AI_知识语料库":
        return list(AI_CATEGORIES)
    return []


def _merge_unique_ordered(
    primary: list[str],
    secondary: list[str],
) -> list[str]:
    out: list[str] = []
    seen: set[str] = set()
    for item in [*primary, *secondary]:
        s = str(item or "").strip()
        if s and s not in seen:
            seen.add(s)
            out.append(s)
    return out


async def _fetch_live_zone_top_folders(root_zone: str) -> list[str]:
    zone_root = _zone_root_path(root_zone)
    eff_mode = (settings.SYNOLOGY_MODE or "mock").strip().lower()
    hidden_reserved = {"待审交稿箱", "历史归档"}
    async with SynologyClient(mode=eff_mode) as syno:
        raw_items = await syno.list_folder(folder_path=zone_root, limit=200)
    names: list[str] = []
    for it in raw_items:
        if not bool(it.get("isdir")):
            continue
        nm = str(it.get("name") or "").strip()
        if not nm or nm.startswith((".", "@", "#")):
            continue
        if root_zone == "SUB_摩世勒独立区" and nm in hidden_reserved:
            continue
        names.append(nm)
    return names


async def _refresh_zone_categories_cache(
    root_zone: str,
    *,
    base_defaults: list[str] | None = None,
) -> tuple[list[str], list[str], str]:
    defaults = base_defaults if base_defaults is not None else _default_zone_categories(root_zone)
    prev_entry = _ZONE_CATEGORIES_CACHE.get(root_zone)
    prev_list = list(prev_entry["categories"]) if prev_entry else list(defaults)
    prev_set = set(prev_list)

    live_folders = await _fetch_live_zone_top_folders(root_zone)
    # 保留已有顺序并将群晖新增目录补充进来（真实新增目录清晰可辨）
    merged = _merge_unique_ordered(prev_list, live_folders)
    newly_added = [name for name in live_folders if name not in prev_set]
    synced_iso = utc_now_naive().isoformat()
    _ZONE_CATEGORIES_CACHE[root_zone] = {
        "categories": merged,
        "synced_at_mono": time.monotonic(),
        "synced_at": synced_iso,
        "syncing": False,
    }
    return merged, newly_added, synced_iso


def _schedule_bg_zone_categories_refresh(
    root_zone: str,
    *,
    base_defaults: list[str] | None = None,
) -> None:
    entry = _ZONE_CATEGORIES_CACHE.get(root_zone)
    if entry and entry.get("syncing"):
        return
    if entry is not None:
        entry["syncing"] = True
    else:
        _ZONE_CATEGORIES_CACHE[root_zone] = {
            "categories": list(base_defaults or _default_zone_categories(root_zone)),
            "synced_at_mono": 0.0,
            "synced_at": None,
            "syncing": True,
        }

    async def _runner() -> None:
        try:
            await _refresh_zone_categories_cache(root_zone, base_defaults=base_defaults)
        except (HTTPException, OSError, RuntimeError, ValueError) as exc:
            logger.debug("后台同步受控区 %s 二级目录失败: %s", root_zone, exc)
            cur = _ZONE_CATEGORIES_CACHE.get(root_zone)
            if cur is not None:
                cur["syncing"] = False

    try:
        task = asyncio.create_task(_runner(), name=f"dms-zone-cats-{root_zone}")
        _ZONE_CATEGORIES_BG_TASKS.add(task)
        task.add_done_callback(_ZONE_CATEGORIES_BG_TASKS.discard)
    except RuntimeError:
        cur = _ZONE_CATEGORIES_CACHE.get(root_zone)
        if cur is not None:
            cur["syncing"] = False


async def get_zone_categories_swr(
    root_zone: str,
    *,
    refresh: bool = False,
    base_defaults: list[str] | None = None,
) -> dict[str, Any]:
    """获取受控区二级目录列表（SWR 策略：默认先返回缓存秒开 + 后台异步同步群晖补增；refresh=True 时立即同步群晖并返回新增项）。"""
    if root_zone not in ALL_ROOT_ZONES:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=f"不支持的正式受控区：{root_zone}",
        )
    defaults = base_defaults if base_defaults is not None else _default_zone_categories(root_zone)
    if refresh:
        try:
            merged, newly_added, synced_iso = await _refresh_zone_categories_cache(
                root_zone, base_defaults=defaults
            )
            return {
                "root_zone": root_zone,
                "categories": merged,
                "newly_added": newly_added,
                "from_cache": False,
                "synced_at": synced_iso,
            }
        except (HTTPException, OSError, RuntimeError, ValueError) as exc:
            logger.warning("实时同步受控区 %s 二级目录失败，回退缓存: %s", root_zone, exc)

    entry = _ZONE_CATEGORIES_CACHE.get(root_zone)
    now_mono = time.monotonic()
    if entry is None:
        _schedule_bg_zone_categories_refresh(root_zone, base_defaults=defaults)
        return {
            "root_zone": root_zone,
            "categories": list(defaults),
            "newly_added": [],
            "from_cache": True,
            "synced_at": None,
        }

    cats = _merge_unique_ordered(list(entry["categories"]), defaults)
    is_stale = (now_mono - float(entry.get("synced_at_mono") or 0.0)) >= _ZONE_CATEGORIES_CACHE_TTL_SECONDS
    if is_stale and not entry.get("syncing"):
        _schedule_bg_zone_categories_refresh(root_zone, base_defaults=defaults)
    return {
        "root_zone": root_zone,
        "categories": cats,
        "newly_added": [],
        "from_cache": True,
        "synced_at": entry.get("synced_at"),
    }


def _build_code_prefix_and_segments(
    *,
    root_zone: str,
    dept_name: str | None,
    project_code: str | None,
    project_subdir: str | None,
    category: str | None,
    ai_category: str | None,
    rules_catalog: list[dict[str, Any]] | None = None,
    custom_type_code: str | None = None,
    custom_prefix: str | None = None,
) -> tuple[str, list[dict[str, Any]], dict[str, Any]]:
    now_cn = utc_now_naive() + timedelta(hours=8)
    catalog = rules_catalog if rules_catalog is not None else get_coding_rules_catalog()
    rules_by_zone = {r["root_zone"]: r for r in catalog}
    rule = rules_by_zone.get(root_zone) or rules_by_zone["PUB_公司制度与公共区"]
    code_map: dict[str, str] = rule.get("code_map") or {}
    eff_yf = _normalize_year_format(rule.get("year_format"), "YYYYMM")
    year_str = _format_date_token(now_cn, eff_yf)
    include_year = bool(rule.get("include_year", True))
    zone_prefix = str(rule.get("prefix") or "").strip()
    eff_cat = (category or project_subdir or "").strip()
    custom_type_clean = _sanitize_code_token(custom_type_code, fallback="")

    # 若调用方传入了已逐级修改好的完整前缀（不含流水号），优先按该前缀重算不冲突流水号
    custom_prefix_clean = _sanitize_code_token(custom_prefix, fallback="", max_len=48)
    if custom_prefix_clean:
        parts = [p for p in custom_prefix_clean.split("-") if p]
        segs = [
            {
                "key": f"lvl_{idx + 1}",
                "label": f"第{idx + 1}级",
                "value": p,
                "editable": True,
            }
            for idx, p in enumerate(parts)
        ]
        return custom_prefix_clean, segs, rule

    segs: list[dict[str, Any]] = []
    if zone_prefix:
        prefix_label = "子公司前缀" if root_zone == "SUB_摩世勒独立区" else "企业/区前缀"
        segs.append({"key": "org_zone", "label": prefix_label, "value": zone_prefix, "editable": True})

    if root_zone == "PUB_公司制度与公共区":
        cat_code = custom_type_clean or _derive_category_code(eff_cat, code_map, "ZD")
        segs.append({"key": "cat", "label": "编码类型(分类码)", "value": cat_code, "editable": True})
    elif root_zone == "DEPT_部门受控区":
        d_code = custom_type_clean or _dept_to_short_code(dept_name, code_map)
        segs.append({"key": "dept", "label": "编码类型(部门码)", "value": d_code, "editable": True})
    elif root_zone == "PROJ_项目交付主库":
        p_code = normalize_doc_code(project_code) or f"IMA{now_cn.strftime('%Y')}01"
        sub_code = (
            custom_type_clean
            or _derive_category_code(eff_cat or "正式发布图纸_PDF", code_map, "PDF")
        )
        segs.append({"key": "project", "label": "项目编号", "value": p_code, "editable": True})
        segs.append({"key": "sub", "label": "编码类型(分区码)", "value": sub_code, "editable": True})
    elif root_zone == "LIB_研发标准件与通用库":
        l_code = custom_type_clean or _derive_category_code(eff_cat, code_map, "TPL")
        segs.append({"key": "cat", "label": "编码类型(库分类码)", "value": l_code, "editable": True})
    elif root_zone == "SUB_摩世勒独立区":
        d_code = custom_type_clean or _dept_to_short_code(dept_name or "外贸部", code_map)
        segs.append({"key": "dept", "label": "编码类型(部门码)", "value": d_code, "editable": True})
    else:
        a_key = (ai_category or eff_cat or "脱敏标书与方案").strip()
        a_code = custom_type_clean or _derive_category_code(a_key, code_map, "BID")
        segs.append({"key": "cat", "label": "编码类型(语料码)", "value": a_code, "editable": True})

    if include_year:
        date_label = "年月" if eff_yf in ("YYYYMM", "YYMM") else "年份"
        segs.append({"key": "year", "label": date_label, "value": year_str, "editable": True})

    prefix = "-".join(s["value"] for s in segs if s.get("value"))
    return prefix, segs, rule


async def generate_next_doc_codes(
    db: AsyncSession,
    *,
    root_zone: str,
    dept_name: str | None = None,
    project_code: str | None = None,
    project_subdir: str | None = None,
    category: str | None = None,
    ai_category: str | None = None,
    custom_type_code: str | None = None,
    custom_prefix: str | None = None,
    count: int = 1,
    exclude_codes: list[str] | None = None,
) -> dict[str, Any]:
    """根据全域可配置编码规则自动查询已用最大流水号并分配 N 个不冲突的标准编码（支持自定义类型与逐级调整）。"""
    effective_catalog = await get_effective_coding_rules_catalog(db)
    prefix, base_segs, rule = _build_code_prefix_and_segments(
        root_zone=root_zone,
        dept_name=dept_name,
        project_code=project_code,
        project_subdir=project_subdir,
        category=category,
        ai_category=ai_category,
        rules_catalog=effective_catalog,
        custom_type_code=custom_type_code,
        custom_prefix=custom_prefix,
    )
    seq_digits = max(2, min(5, int(rule.get("seq_digits") or 3)))
    like_pat = f"{prefix.upper()}-%"
    used_rows = (
        await db.execute(
            text(
                """
                SELECT UPPER(doc_code) AS c FROM dms_documents WHERE UPPER(doc_code) LIKE :pat
                UNION
                SELECT UPPER(doc_code) AS c FROM dms_change_requests
                WHERE doc_code IS NOT NULL AND UPPER(doc_code) LIKE :pat
                  AND status IN ('pending_manager', 'pending_controller', 'executed')
                """
            ),
            {"pat": like_pat},
        )
    ).scalars().all()

    used_set = {str(c).upper() for c in used_rows if c}
    for ex in exclude_codes or []:
        norm_ex = normalize_doc_code(ex)
        if norm_ex:
            used_set.add(norm_ex.upper())

    seq_re = re.compile(rf"^{re.escape(prefix.upper())}-(\d+)$")
    max_seq = 0
    for code in used_set:
        m = seq_re.match(code)
        if m:
            max_seq = max(max_seq, int(m.group(1)))

    items: list[dict[str, Any]] = []
    next_seq = max_seq + 1
    safe_count = max(1, min(50, int(count)))
    while len(items) < safe_count:
        seq_str = f"{next_seq:0{seq_digits}d}"
        cand = f"{prefix}-{seq_str}"
        next_seq += 1
        if cand.upper() in used_set:
            continue
        used_set.add(cand.upper())
        items.append(
            {
                "doc_code": cand,
                "segments": [
                    *base_segs,
                    {"key": "seq", "label": "流水号", "value": seq_str, "editable": True},
                ],
            }
        )

    return {
        "root_zone": root_zone,
        "formula": rule["formula"],
        "example": rule["example"],
        "description": rule["description"],
        "prefix": prefix,
        "items": items,
    }


def _zone_root_path(root_zone: str) -> str:
    """按 .env 全局配置解析各顶层共享目录真实路径（与群晖实际共享名解耦）。"""
    mapping = {
        "PUB_公司制度与公共区": settings.SYNOLOGY_PUB_ROOT or "/PUB_公司制度与公共区",
        "DEPT_部门受控区": settings.SYNOLOGY_DEPT_ROOT or "/DEPT_部门受控区",
        "PROJ_项目交付主库": settings.SYNOLOGY_PROJECT_ROOT or "/PROJ_项目交付主库",
        "LIB_研发标准件与通用库": settings.SYNOLOGY_LIB_ROOT or "/LIB_研发标准件与通用库",
        "SUB_摩世勒独立区": settings.SYNOLOGY_SUB_ROOT or "/SUB_摩世勒独立区",
        "AI_知识语料库": settings.SYNOLOGY_AI_ROOT or "/AI_知识语料库",
    }
    raw = (mapping.get(root_zone) or f"/{root_zone}").strip()
    return "/" + raw.strip("/")


def _clean_rel_subpath(raw: str | None) -> str:
    """清洗相对子路径，阻断 .. 路径穿越。"""
    if not raw:
        return ""
    parts: list[str] = []
    for seg in raw.replace("\\", "/").split("/"):
        s = seg.strip()
        if not s or s == ".":
            continue
        if s == "..":
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail="目标子目录路径非法（禁止包含 .. 越权字符）",
            )
        cleaned = _UNSAFE_FILENAME_RE.sub("_", s).strip(". ")
        if cleaned:
            parts.append(cleaned[:80])
    return "/".join(parts)


def _safe_segment(raw: str | None, fallback: str = "未分类") -> str:
    cleaned = _UNSAFE_FILENAME_RE.sub("_", (raw or "").strip()).strip(". ")
    return cleaned[:100] if cleaned else fallback


async def resolve_user_nas_username(db: AsyncSession, user: dict[str, Any]) -> str:
    uid = str(user.get("id") or "").strip()
    if uid and uid != "dev-admin":
        row = (
            await db.execute(
                text("SELECT nas_username, username, name, job_number FROM sys_users WHERE id = :id"),
                {"id": uid},
            )
        ).mappings().first()
        if row:
            nu = str(row["nas_username"] or "").strip().lower()
            if nu:
                return nu
            return chinese_name_to_pinyin_account(
                str(row["name"] or ""),
                fallback=str(row["username"] or row["job_number"] or uid),
            )
    return sanitize_account_token(str(user.get("username") or user.get("name") or "devadmin")) or "devadmin"


def compute_next_version(
    *,
    action_type: str,
    current_version: str | None,
    version_bump: str,
) -> str:
    if action_type == "publish":
        return "V1.0"
    cur = (current_version or "V1.0").strip().upper()
    if action_type in ("obsolete", "to_ai"):
        return cur if cur.startswith("V") else f"V{cur}"
    m = _VERSION_PARSE_RE.match(cur)
    major, minor = (int(m.group(1)), int(m.group(2) or 0)) if m else (1, 0)
    if version_bump == "major":
        return f"V{major + 1}.0"
    return f"V{major}.{minor + 1}"


def validate_transfer_and_build_paths(
    *,
    action_type: str,
    title: str,
    root_zone: str,
    dept_name: str | None,
    business_line: str | None,
    project_code: str | None,
    project_name: str | None,
    project_subdir: str | None,
    ai_category: str | None,
    current_version: str | None,
    version_bump: str,
    doc_code: str | None = None,
    category: str | None = None,
    target_subpath: str | None = None,
    existing_formal_dir: str | None = None,
    source_nas_path: str | None = None,
    original_file_name: str | None = None,
    req_no: str = "DMS-PREVIEW",
) -> dict[str, Any]:
    """实时校验全域 6 大受控区目标目录合规性、源图禁传红线与文件名管理标准，并计算 NAS 内部移交路径。"""
    src_name = original_file_name or (Path(source_nas_path).name if source_nas_path else None)
    ext = Path(src_name).suffix.lower() if src_name else ".pdf"
    if not ext:
        ext = ".pdf"

    folder_issues: list[str] = []
    naming_issues: list[str] = []
    blocked_reason: str | None = None
    eff_cat = (category or project_subdir or "").strip() or None
    rel_sub = _clean_rel_subpath(target_subpath)

    if action_type == "to_ai":
        root_zone = "AI_知识语料库"
        if not (ai_category and ai_category.strip()) or ".." in ai_category or "/" in ai_category or "\\" in ai_category:
            folder_issues.append("请明确选择合法的 AI 知识语料库目标分类目录")
    elif root_zone == "PROJ_项目交付主库":
        if not (project_code and project_code.strip()):
            folder_issues.append("目标为「项目交付主库」时必须明确项目编号（如 IMA202601）")
        if not (project_subdir and project_subdir in STANDARD_PROJECT_SUBDIRS):
            folder_issues.append("请明确选择项目下 5 大标准子目录之一")
    elif root_zone == "PUB_公司制度与公共区":
        if not eff_cat or ".." in eff_cat or "/" in eff_cat or "\\" in eff_cat:
            folder_issues.append("目标为「公司制度与公共区」时必须明确合法的二级分类目录")
    elif root_zone == "DEPT_部门受控区":
        if not (dept_name and dept_name.strip()) or ".." in dept_name or "/" in dept_name or "\\" in dept_name:
            folder_issues.append("目标为「部门受控区」时必须明确合法的归口部门文件夹")
    elif root_zone == "LIB_研发标准件与通用库":
        if not eff_cat or ".." in eff_cat or "/" in eff_cat or "\\" in eff_cat:
            folder_issues.append("目标为「研发标准件与通用库」时必须明确合法的二级分类目录")
    elif root_zone == "SUB_摩世勒独立区" and (
        not (dept_name and dept_name.strip()) or ".." in dept_name or "/" in dept_name or "\\" in dept_name
    ):
        folder_issues.append("目标为「摩世勒独立区」时必须明确合法的子公司归口部门目录")

    # 源图防误放校验：工程原图（.DWG/.DXF/.SLDPRT/.SLDASM/.SLDDRW）允许经评审移交至「工程源图_CAD与SW」或标准件库，
    # 但严禁错放入「正式发布图纸_PDF」、公司公共区或 AI 语料库
    if (
        not blocked_reason
        and src_name
        and (
            project_subdir == "正式发布图纸_PDF"
            or root_zone in ("AI_知识语料库", "PUB_公司制度与公共区")
        )
        and ext in _BLOCKED_CAD_SOURCE_EXTS
    ):
        blocked_reason = (
            f"检测到工程原图文件（{ext}）：工程原图请将目标子目录切换为「工程源图_CAD与SW」提交评审归档；"
            "「正式发布图纸_PDF」、公司公共区及 AI 语料库请移交 PDF 交付版（外部转发也仅允许使用 PDF）。"
        )

    proposed_version = compute_next_version(
        action_type=action_type,
        current_version=current_version,
        version_bump=version_bump,
    )

    clean_title = _TRAILING_VERSION_RE.sub("", _safe_segment(title, "受控文档")).strip("_- ")
    if not clean_title:
        clean_title = "受控文档"

    p_code = _safe_segment(project_code, "") if project_code else ""
    p_name = _safe_segment(project_name, "") if project_name else ""
    b_line = _safe_segment(business_line, "储能_宁德项目")
    p_sub = _safe_segment(project_subdir, "正式发布图纸_PDF")
    dept_seg = _safe_segment(dept_name, "通用部门")
    ai_seg = _safe_segment(ai_category, "脱敏标书与方案")
    cat_seg = _safe_segment(eff_cat, "")
    zone_root = _zone_root_path(root_zone)
    zone_rel_root = zone_root.lstrip("/")

    if root_zone == "AI_知识语料库":
        stem = clean_title
        formal_dir = f"{zone_root}/{ai_seg}"
        rel_dir = f"{zone_rel_root}/{ai_seg}"
        smb_source_hint = None
    elif root_zone == "PROJ_项目交付主库" and p_code:
        stem = (
            clean_title
            if clean_title.upper().startswith(p_code.upper())
            else f"{p_code}_{clean_title}"
        )
        proj_folder = f"{p_code}_{p_name}" if p_name else p_code
        formal_dir = f"{zone_root}/{b_line}/{proj_folder}/{p_sub}"
        rel_dir = f"{zone_rel_root}/{b_line}/{proj_folder}/{p_sub}"
        smb_source_hint = f"P:\\{b_line}\\{proj_folder}\\工程源图_CAD与SW"
    elif root_zone == "PUB_公司制度与公共区":
        stem = clean_title
        pub_cat = cat_seg or PUB_CATEGORIES[0]
        formal_dir = f"{zone_root}/{pub_cat}"
        rel_dir = f"{zone_rel_root}/{pub_cat}"
        smb_source_hint = None
    elif root_zone == "LIB_研发标准件与通用库":
        stem = clean_title
        lib_cat = cat_seg or LIB_CATEGORIES[0]
        formal_dir = f"{zone_root}/{lib_cat}"
        rel_dir = f"{zone_rel_root}/{lib_cat}"
        smb_source_hint = f"Z:\\{lib_cat}"
    elif root_zone in ("DEPT_部门受控区", "SUB_摩世勒独立区"):
        stem = clean_title
        formal_dir = f"{zone_root}/{dept_seg}"
        rel_dir = f"{zone_rel_root}/{dept_seg}"
        smb_source_hint = None
    else:
        stem = clean_title
        formal_dir = zone_root
        rel_dir = zone_rel_root
        smb_source_hint = None

    # 附加细分子目录（如 DEPT_部门受控区/财务部/税务制度 或 PUB_公司制度与公共区/公司制度/行政人事制度）
    if rel_sub and root_zone != "PROJ_项目交付主库":
        formal_dir = f"{formal_dir}/{rel_sub}"
        rel_dir = f"{rel_dir}/{rel_sub}"

    # 升版/作废时优先沿用原受控文档所在真实 NAS 目录，避免子目录漂移
    if existing_formal_dir and action_type in ("upgrade", "obsolete"):
        formal_dir = "/" + existing_formal_dir.strip("/")
        rel_dir = formal_dir.lstrip("/")

    norm_code = normalize_doc_code(doc_code)
    if norm_code:
        if not _DOC_CODE_RE.match(norm_code):
            folder_issues.append(
                f"文档编码「{norm_code}」格式不合规（仅允许大写字母、数字与连字符 -，如 TR-PUB-ZD-2026-001）"
            )
        elif not stem.upper().startswith(norm_code.upper()):
            # 若原 stem 带项目号前缀且新编码已含项目号前缀，先去掉重复项目号避免双前缀
            base_stem = stem
            if p_code and base_stem.upper().startswith(f"{p_code.upper()}_") and norm_code.upper().startswith(p_code.upper()):
                base_stem = base_stem[len(p_code) + 1 :]
            stem = f"{norm_code}_{base_stem}"

    standardized_file_name = f"{stem}_{proposed_version}{ext}"

    # 文件名管理标准校验（针对用户从 home 选中的原文件名）
    if src_name and action_type in ("publish", "upgrade", "to_ai"):
        raw_stem = Path(src_name).stem
        if _JUNK_WORDS_RE.search(raw_stem):
            naming_issues.append("文件名包含不规范字样（如「最终版/修改版/副本/草稿」），请移除冗余后缀")
        if " " in src_name:
            naming_issues.append("文件名包含空格，规范要求使用下划线 _ 分隔")
        if not _STD_VERSION_SUFFIX_RE.search(raw_stem):
            naming_issues.append(f"文件名末尾缺少显性版本号（应以 _{proposed_version} 结尾，如 {standardized_file_name}）")
        elif not raw_stem.endswith(f"_{proposed_version}"):
            naming_issues.append(f"文件名版本号与本次目标版本不一致（应为 _{proposed_version}）")
        if norm_code and not raw_stem.upper().startswith(norm_code.upper()):
            naming_issues.append(
                f"源文件名未以本次受控编码 {norm_code}_ 开头（标准名：{standardized_file_name}；移交将另存编码副本，绝不覆盖您的原文件）"
            )
        elif root_zone == "PROJ_项目交付主库" and p_code and not raw_stem.upper().startswith(p_code.upper()):
            naming_issues.append(f"项目文档文件名应以项目编号 {p_code}_ 开头（标准名：{standardized_file_name}）")

    # 子公司（摩世勒独立区）独立待审与归档隔离，与母公司互不穿透（对齐手册 §2.2）
    if root_zone == "SUB_摩世勒独立区":
        sub_root = _zone_root_path("SUB_摩世勒独立区")
        inbox_root = f"{sub_root}/待审交稿箱"
        archive_root = f"{sub_root}/历史归档"
    else:
        inbox_root = (settings.SYNOLOGY_INBOX_ROOT or "/INBOX_待审交稿箱").rstrip("/")
        archive_root = (settings.SYNOLOGY_ARCHIVE_ROOT or "/ARC_历史归档冷库").rstrip("/")
    today_tag = (utc_now_naive() + timedelta(hours=8)).strftime("%Y%m%d")

    # 待审箱直接采用标准受控文件名（不再冗余拼接 DMS-YYYYMMDD-XXXXXX 审批单号前缀，避免文件名过长与双前缀）
    _ = req_no
    inbox_nas_path = f"{inbox_root}/{dept_seg}/{standardized_file_name}"
    target_nas_path = f"{formal_dir}/{standardized_file_name}"
    archive_nas_path: str | None = None

    if action_type == "upgrade":
        old_ver = (current_version or "V1.0").strip().upper()
        archive_nas_path = (
            f"{archive_root}/历史替代版/{rel_dir}/{stem}_{old_ver}_已替代_{today_tag}{ext}"
        )
    elif action_type == "obsolete":
        old_ver = (current_version or "V1.0").strip().upper()
        archive_nas_path = (
            f"{archive_root}/已作废文件/{rel_dir}/{stem}_{old_ver}_已作废_{today_tag}{ext}"
        )
        target_nas_path = archive_nas_path

    return {
        "doc_code": norm_code,
        "proposed_version": proposed_version,
        "standardized_file_name": standardized_file_name,
        "inbox_nas_path": inbox_nas_path,
        "target_nas_path": target_nas_path,
        "archive_nas_path": archive_nas_path,
        "smb_source_hint": smb_source_hint,
        "folder_valid": len(folder_issues) == 0,
        "folder_issues": folder_issues,
        "naming_compliant": len(naming_issues) == 0,
        "naming_issues": naming_issues,
        "blocked_reason": blocked_reason,
    }


def _parse_json_obj(raw: Any, default: Any) -> Any:
    if isinstance(raw, type(default)):
        return raw
    if isinstance(raw, str):
        try:
            parsed = json.loads(raw)
            if isinstance(parsed, type(default)):
                return parsed
        except ValueError:
            return default
    return default


def _iso(val: Any) -> str | None:
    return val.isoformat() if val is not None else None


def _serialize_doc(r: Any, *, version_count: int = 1) -> dict[str, Any]:
    nas_path = str(r["nas_path"])
    return {
        "id": str(r["id"]),
        "doc_code": str(r["doc_code"]),
        "title": str(r["title"]),
        "root_zone": str(r["root_zone"]),
        "dept_name": r["dept_name"],
        "business_line": r["business_line"],
        "project_code": r["project_code"],
        "project_name": r["project_name"],
        "project_subdir": r["project_subdir"],
        "current_version": str(r["current_version"]),
        "status": str(r["status"]),
        "security_level": str(r["security_level"]),
        "file_name": str(r["file_name"]),
        "file_ext": str(r["file_ext"] or ""),
        "file_size": int(r["file_size"] or 0),
        "mime_type": r["mime_type"],
        "sha256": r["sha256"],
        "nas_path": nas_path,
        "synology_open_url": build_synology_web_url(nas_path=nas_path, is_dir=False),
        "smb_source_hint": r["smb_source_hint"],
        "owner_user_id": r["owner_user_id"],
        "owner_name": r["owner_name"],
        "controller_user_id": r["controller_user_id"],
        "controller_name": r["controller_name"],
        "effective_at": _iso(r["effective_at"]) or "",
        "obsoleted_at": _iso(r["obsoleted_at"]),
        "obsolete_reason": r["obsolete_reason"],
        "version_count": int(version_count),
        "updated_at": _iso(r["updated_at"]) or "",
    }


def _parse_iso_naive(raw: Any) -> datetime | None:
    if isinstance(raw, datetime):
        return raw.replace(tzinfo=None)
    if not isinstance(raw, str) or not raw.strip():
        return None
    try:
        dt = datetime.fromisoformat(raw.strip())
        return dt.replace(tzinfo=None)
    except ValueError:
        return None


def _compute_pending_timing(
    r: Any,
    notify_log: list[dict[str, Any]],
    delegation_log: list[dict[str, Any]],
) -> tuple[float, bool, int, str | None, datetime | None]:
    """计算当前待审环节已等待小时数、是否超时、催办次数与最近催办时间（无需新增数据库列）。"""
    cur_status = str(r.get("status") or "")
    reminder_entries = [
        e
        for e in notify_log
        if isinstance(e, dict)
        and str(e.get("event_type") or "") in ("overdue_reminder", "manual_reminder")
    ]
    reminder_count = len(reminder_entries)
    last_reminded_dt: datetime | None = None
    last_reminded_str: str | None = None
    for entry in reminder_entries:
        dt = _parse_iso_naive(entry.get("sent_at"))
        if dt and (last_reminded_dt is None or dt > last_reminded_dt):
            last_reminded_dt = dt
            last_reminded_str = dt.isoformat()

    if cur_status not in ("pending_manager", "pending_controller"):
        return 0.0, False, reminder_count, last_reminded_str, last_reminded_dt

    stage_start = _parse_iso_naive(r.get("created_at"))
    if cur_status == "pending_controller":
        mgr_at = _parse_iso_naive(r.get("manager_decided_at"))
        if mgr_at and (stage_start is None or mgr_at > stage_start):
            stage_start = mgr_at

    # 若发生过当前环节的转委派，以最后一次转委派时间作为新审批人的起算时间
    target_role = "manager" if cur_status == "pending_manager" else "controller"
    for dlg in delegation_log:
        if isinstance(dlg, dict) and str(dlg.get("role") or "") == target_role:
            dlg_dt = _parse_iso_naive(dlg.get("at"))
            if dlg_dt and (stage_start is None or dlg_dt > stage_start):
                stage_start = dlg_dt

    if stage_start is None:
        return 0.0, False, reminder_count, last_reminded_str, last_reminded_dt

    now = utc_now_naive()
    wait_hours = max(0.0, round((now - stage_start).total_seconds() / 3600.0, 1))
    threshold = max(1, int(settings.DMS_OVERDUE_REMINDER_HOURS or 24))
    is_overdue = wait_hours >= float(threshold)
    return wait_hours, is_overdue, reminder_count, last_reminded_str, last_reminded_dt


def _serialize_request(r: Any) -> dict[str, Any]:
    inbox_path = r.get("inbox_nas_path")
    target_path = r.get("target_nas_path")
    raw_notify = _parse_json_obj(r.get("dingtalk_notify_log"), [])
    notify_log = [x for x in raw_notify if isinstance(x, dict)] if isinstance(raw_notify, list) else []
    raw_deleg = _parse_json_obj(r.get("delegation_log"), [])
    deleg_log = [x for x in raw_deleg if isinstance(x, dict)] if isinstance(raw_deleg, list) else []
    raw_chk = _parse_json_obj(r.get("checklist_json"), {})
    chk_dict = raw_chk if isinstance(raw_chk, dict) else {}
    wait_hours, is_overdue, rem_cnt, last_rem_str, _ = _compute_pending_timing(
        r, notify_log, deleg_log
    )
    return {
        "id": str(r["id"]),
        "req_no": str(r["req_no"]),
        "doc_code": str(r["doc_code"]) if r.get("doc_code") else None,
        "action_type": str(r["action_type"]),
        "document_id": str(r["document_id"]) if r.get("document_id") else None,
        "checkout_id": str(r["checkout_id"]) if r.get("checkout_id") else None,
        "title": str(r.get("title") or ""),
        "root_zone": str(r.get("root_zone") or ""),
        "dept_name": str(r["dept_name"]) if r.get("dept_name") else None,
        "business_line": str(r["business_line"]) if r.get("business_line") else None,
        "project_code": str(r["project_code"]) if r.get("project_code") else None,
        "project_name": str(r["project_name"]) if r.get("project_name") else None,
        "project_subdir": str(r["project_subdir"]) if r.get("project_subdir") else None,
        "ai_category": str(r["ai_category"]) if r.get("ai_category") else None,
        "security_level": str(r.get("security_level") or "internal"),
        "current_version": str(r["current_version"]) if r.get("current_version") else None,
        "proposed_version": str(r.get("proposed_version") or "V1.0"),
        "version_bump": str(r.get("version_bump") or "initial"),
        "change_reason": str(r.get("change_reason") or ""),
        "source_nas_path": str(r["source_nas_path"]) if r.get("source_nas_path") else None,
        "original_file_name": str(r["original_file_name"]) if r.get("original_file_name") else None,
        "standardized_file_name": (
            str(r["standardized_file_name"]) if r.get("standardized_file_name") else None
        ),
        "file_size": int(r.get("file_size") or 0),
        "mime_type": str(r["mime_type"]) if r.get("mime_type") else None,
        "inbox_nas_path": str(inbox_path) if inbox_path else None,
        "target_nas_path": str(target_path) if target_path else None,
        "synology_inbox_url": build_synology_web_url(nas_path=str(inbox_path), is_dir=False) if inbox_path else None,
        "synology_target_url": build_synology_web_url(nas_path=str(target_path), is_dir=False) if target_path else None,
        "applicant_id": str(r.get("applicant_id") or ""),
        "applicant_name": str(r.get("applicant_name") or ""),
        "manager_id": str(r["manager_id"]) if r.get("manager_id") else None,
        "manager_name": str(r["manager_name"]) if r.get("manager_name") else None,
        "manager_status": str(r.get("manager_status") or "pending"),
        "manager_comment": str(r["manager_comment"]) if r.get("manager_comment") else None,
        "manager_decided_at": _iso(r.get("manager_decided_at")),
        "controller_id": str(r["controller_id"]) if r.get("controller_id") else None,
        "controller_name": str(r["controller_name"]) if r.get("controller_name") else None,
        "controller_status": str(r.get("controller_status") or "pending"),
        "controller_comment": str(r["controller_comment"]) if r.get("controller_comment") else None,
        "checklist_json": chk_dict,
        "controller_decided_at": _iso(r.get("controller_decided_at")),
        "dingtalk_notify_log": notify_log,
        "delegation_log": deleg_log,
        "status": str(r.get("status") or ""),
        "execution_summary": str(r["execution_summary"]) if r.get("execution_summary") else None,
        "waiting_hours": wait_hours,
        "is_overdue_24h": is_overdue,
        "reminder_count": rem_cnt,
        "last_reminded_at": last_rem_str,
        "created_at": _iso(r.get("created_at")) or "",
        "updated_at": _iso(r.get("updated_at")) or "",
    }


def _serialize_checkout(r: Any) -> dict[str, Any]:
    draft_path = str(r["draft_nas_path"])
    return {
        "id": str(r["id"]),
        "document_id": str(r["document_id"]),
        "document_title": str(r.get("document_title") or ""),
        "doc_code": str(r.get("doc_code") or ""),
        "base_version": str(r["base_version"]),
        "target_version": str(r["target_version"]),
        "version_bump": str(r["version_bump"]),
        "user_id": str(r["user_id"]),
        "user_name": str(r["user_name"]),
        "nas_username": str(r["nas_username"]),
        "source_formal_nas_path": str(r["source_formal_nas_path"]),
        "draft_nas_path": draft_path,
        "draft_file_name": str(r["draft_file_name"]),
        "synology_open_url": build_synology_web_url(nas_path=draft_path, is_dir=False),
        "status": str(r["status"]),
        "request_id": r["request_id"],
        "created_at": _iso(r["created_at"]) or "",
    }


async def _write_audit(
    db: AsyncSession,
    *,
    action: str,
    summary: str,
    actor: dict[str, Any],
    document_id: str | None = None,
    request_id: str | None = None,
    detail: dict[str, Any] | None = None,
    client_ip: str | None = None,
) -> None:
    await db.execute(
        text(
            """
            INSERT INTO dms_audit_logs (
                id, document_id, request_id, actor_id, actor_name,
                action, summary, detail_json, client_ip, created_at
            ) VALUES (
                :id, :document_id, :request_id, :actor_id, :actor_name,
                :action, :summary, CAST(:detail AS jsonb), :client_ip, :now
            )
            """
        ),
        {
            "id": f"dmsa-{uuid.uuid4().hex[:20]}",
            "document_id": document_id,
            "request_id": request_id,
            "actor_id": str(actor.get("id") or ""),
            "actor_name": str(actor.get("name") or actor.get("username") or "系统"),
            "action": action[:32],
            "summary": summary[:500],
            "detail": json.dumps(detail or {}, ensure_ascii=False),
            "client_ip": (client_ip or "")[:64] or None,
            "now": utc_now_naive(),
        },
    )


async def _lookup_user_info(
    db: AsyncSession, user_id: str | None
) -> dict[str, str | None]:
    if not user_id:
        return {"id": None, "name": None, "dingtalk_userid": None}
    row = (
        await db.execute(
            text("SELECT id, name, dingtalk_userid FROM sys_users WHERE id = :uid LIMIT 1"),
            {"uid": user_id},
        )
    ).mappings().first()
    if row is None:
        return {"id": user_id, "name": user_id, "dingtalk_userid": None}
    return {
        "id": str(row["id"]),
        "name": str(row["name"]),
        "dingtalk_userid": str(row["dingtalk_userid"]) if row["dingtalk_userid"] else None,
    }


def _platform_action_url(base_url: str, req_no: str) -> str:
    root = (settings.PLATFORM_PUBLIC_URL or "").strip().rstrip("/") or base_url.rstrip("/")
    return f"{root}/assets/nas?tab=approvals&req={req_no}"


def is_platform_admin(user: dict[str, Any]) -> bool:
    eff_roles = {
        str(r).lower()
        for r in [*(user.get("effective_role_codes") or []), *(user.get("roles") or [])]
        if r
    }
    return bool(user.get("is_admin")) or "admin" in eff_roles or "it_admin" in eff_roles


def _is_platform_admin(user: dict[str, Any]) -> bool:
    return is_platform_admin(user)


async def get_governance_settings(db: AsyncSession) -> dict[str, Any]:
    """读取文控审批流程开关配置（历史作废强制锁死必须经部门主管审批）。"""
    default_cfg: dict[str, Any] = {
        "require_manager_for_publish": False,
        "require_manager_for_upgrade": False,
        "require_manager_for_to_ai": False,
        "require_manager_for_obsolete": True,
        "allow_self_approve": True,
        "updated_by": None,
        "updated_at": None,
    }
    try:
        async with db.begin_nested():
            row = (
                await db.execute(
                    text("SELECT * FROM dms_governance_settings WHERE id = 'default' LIMIT 1")
                )
            ).mappings().first()
    except Exception:
        logger.warning(
            "读取 dms_governance_settings 失败（请确认已执行 alembic upgrade head 迁移 d4e5f6a7b8c0），已临时降级为默认配置",
            exc_info=True,
        )
        return default_cfg
    if row is None:
        return default_cfg
    return {
        "require_manager_for_publish": bool(row["require_manager_for_publish"]),
        "require_manager_for_upgrade": bool(row["require_manager_for_upgrade"]),
        "require_manager_for_to_ai": bool(row["require_manager_for_to_ai"]),
        # 历史作废强制锁定必须经过部门经理审批，绝不允许关闭
        "require_manager_for_obsolete": True,
        "allow_self_approve": bool(row["allow_self_approve"]),
        "updated_by": row["updated_by"],
        "updated_at": _iso(row["updated_at"]),
    }


async def update_governance_settings(
    db: AsyncSession,
    *,
    require_manager_for_publish: bool,
    require_manager_for_upgrade: bool,
    require_manager_for_to_ai: bool,
    allow_self_approve: bool,
    actor: dict[str, Any],
    client_ip: str | None = None,
) -> dict[str, Any]:
    if not _is_platform_admin(actor):
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="仅平台管理员 / 数字化部可调整文控审批开关配置",
        )
    now = utc_now_naive()
    actor_name = str(actor.get("name") or actor.get("username") or "管理员")
    await db.execute(
        text(
            """
            INSERT INTO dms_governance_settings (
                id, require_manager_for_publish, require_manager_for_upgrade,
                require_manager_for_to_ai, require_manager_for_obsolete,
                allow_self_approve, updated_by, updated_at
            ) VALUES (
                'default', :pub, :upg, :ai, true, :self_ok, :uby, :now
            )
            ON CONFLICT (id) DO UPDATE SET
                require_manager_for_publish = EXCLUDED.require_manager_for_publish,
                require_manager_for_upgrade = EXCLUDED.require_manager_for_upgrade,
                require_manager_for_to_ai = EXCLUDED.require_manager_for_to_ai,
                require_manager_for_obsolete = true,
                allow_self_approve = EXCLUDED.allow_self_approve,
                updated_by = EXCLUDED.updated_by,
                updated_at = EXCLUDED.updated_at
            """
        ),
        {
            "pub": bool(require_manager_for_publish),
            "upg": bool(require_manager_for_upgrade),
            "ai": bool(require_manager_for_to_ai),
            "self_ok": bool(allow_self_approve),
            "uby": actor_name,
            "now": now,
        },
    )
    await _write_audit(
        db,
        action="update_governance",
        summary=(
            f"更新文控审批开关：发布需主管={require_manager_for_publish}，"
            f"升版需主管={require_manager_for_upgrade}，转AI需主管={require_manager_for_to_ai}，"
            f"作废强制需主管=True，允许自审={allow_self_approve}"
        ),
        actor=actor,
        client_ip=client_ip,
    )
    await db.commit()
    return await get_governance_settings(db)


async def list_dms_role_members(
    db: AsyncSession, *, actor: dict[str, Any]
) -> list[dict[str, Any]]:
    if not _is_platform_admin(actor):
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="仅平台管理员 / 数字化部可管理文控与主管角色人员",
        )
    rows = (
        await db.execute(
            text(
                """
                SELECT u.id, u.name, u.nas_username, u.title, d.name AS dept_name,
                       COALESCE(
                           ARRAY_AGG(r.role_code) FILTER (WHERE r.role_code IS NOT NULL),
                           ARRAY[]::text[]
                       ) AS roles
                FROM sys_users u
                LEFT JOIN sys_departments d ON d.id = u.primary_dept_id
                LEFT JOIN sys_user_roles r ON r.user_id = u.id
                WHERE u.is_active = true
                GROUP BY u.id, u.name, u.nas_username, u.title, d.name
                ORDER BY u.name ASC
                LIMIT 300
                """
            )
        )
    ).mappings().all()
    items: list[dict[str, Any]] = []
    for r in rows:
        role_set = {str(x).lower() for x in (r["roles"] or [])}
        uname = str(r["name"])
        py_full, py_init = chinese_text_to_pinyin_pair(uname)
        items.append(
            {
                "id": str(r["id"]),
                "name": uname,
                "nas_username": str(r["nas_username"]) if r["nas_username"] else None,
                "pinyin": py_full or None,
                "pinyin_initials": py_init or None,
                "dept_name": str(r["dept_name"]) if r["dept_name"] else None,
                "title": str(r["title"]) if r["title"] else None,
                "is_controller": "dms_controller" in role_set,
                "is_manager": "dms_manager" in role_set,
                "is_admin": bool(role_set & {"admin", "it_admin"}),
            }
        )
    return items


async def update_dms_role_members(
    db: AsyncSession,
    *,
    controller_user_ids: list[str],
    manager_user_ids: list[str],
    actor: dict[str, Any],
    client_ip: str | None = None,
) -> list[dict[str, Any]]:
    """批量维护文控专员（dms_controller）与部门审批主管（dms_manager）人员名单，不影响其他业务角色。"""
    if not _is_platform_admin(actor):
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="仅平台管理员 / 数字化部可调整文控专员与部门主管名单",
        )
    ctrl_ids = sorted({str(u).strip() for u in controller_user_ids if str(u).strip()})
    mgr_ids = sorted({str(u).strip() for u in manager_user_ids if str(u).strip()})

    await db.execute(text("DELETE FROM sys_user_roles WHERE role_code = 'dms_controller'"))
    for uid in ctrl_ids:
        await db.execute(
            text(
                "INSERT INTO sys_user_roles (user_id, role_code) VALUES (:uid, 'dms_controller') ON CONFLICT DO NOTHING"
            ),
            {"uid": uid},
        )
    await db.execute(text("DELETE FROM sys_user_roles WHERE role_code = 'dms_manager'"))
    for uid in mgr_ids:
        await db.execute(
            text(
                "INSERT INTO sys_user_roles (user_id, role_code) VALUES (:uid, 'dms_manager') ON CONFLICT DO NOTHING"
            ),
            {"uid": uid},
        )
    await _write_audit(
        db,
        action="update_dms_roles",
        summary=f"更新文控角色名单：文控专员 {len(ctrl_ids)} 人，部门审批主管 {len(mgr_ids)} 人",
        actor=actor,
        detail={"controllers": ctrl_ids, "managers": mgr_ids},
        client_ip=client_ip,
    )
    await db.commit()
    return await list_dms_role_members(db, actor=actor)


def _needs_manager_approval(gov: dict[str, Any], action_type: str) -> bool:
    if action_type == "obsolete":
        return True
    if action_type == "publish":
        return bool(gov.get("require_manager_for_publish"))
    if action_type == "upgrade":
        return bool(gov.get("require_manager_for_upgrade"))
    if action_type == "to_ai":
        return bool(gov.get("require_manager_for_to_ai"))
    return False


async def _user_has_role(db: AsyncSession, user_id: str, role_code: str) -> bool:
    hit = (
        await db.execute(
            text(
                "SELECT 1 FROM sys_user_roles WHERE user_id = :uid AND role_code = :rc LIMIT 1"
            ),
            {"uid": user_id, "rc": role_code},
        )
    ).first()
    return hit is not None


def _normalize_nas_prefix(raw: str | None) -> str:
    cleaned = "/" + (raw or "").strip().replace("\\", "/").strip("/")
    return "" if cleaned == "/" else cleaned


async def list_directory_approval_routes(db: AsyncSession) -> list[dict[str, Any]]:
    """读取已配置的「NAS 目录 ↔ 部门主管 / 归口文控」审核关系列表（旧库未迁移时优雅降级返回空列表）。"""
    raw_items: list[Any] = []
    try:
        async with db.begin_nested():
            row = (
                await db.execute(
                    text(
                        "SELECT directory_approval_routes FROM dms_governance_settings WHERE id = 'default' LIMIT 1"
                    )
                )
            ).mappings().first()
            if row and row.get("directory_approval_routes"):
                val = row["directory_approval_routes"]
                if isinstance(val, str):
                    val = json.loads(val)
                if isinstance(val, list):
                    raw_items = val
    except (SQLAlchemyError, ValueError, TypeError) as exc:
        logger.warning("读取 dms_governance_settings.directory_approval_routes 失败，降级返回空列表: %s", exc)
        return []

    out: list[dict[str, Any]] = []
    for idx, it in enumerate(raw_items):
        if not isinstance(it, dict):
            continue
        prefix = _normalize_nas_prefix(str(it.get("nas_path_prefix") or ""))
        if not prefix:
            continue
        out.append(
            {
                "id": str(it.get("id") or f"dirroute-{idx + 1}"),
                "nas_path_prefix": prefix,
                "label": str(it.get("label") or "").strip(),
                "manager_id": str(it.get("manager_id") or "").strip() or None,
                "manager_name": str(it.get("manager_name") or "").strip() or None,
                "controller_id": str(it.get("controller_id") or "").strip() or None,
                "controller_name": str(it.get("controller_name") or "").strip() or None,
                "require_manager": bool(it.get("require_manager", True)),
                "lock_approvers": bool(it.get("lock_approvers", False)),
                "is_active": bool(it.get("is_active", True)),
                "remark": str(it.get("remark") or "").strip() or None,
            }
        )
    return out


def match_directory_approval_route(
    routes: list[dict[str, Any]],
    nas_path: str | None,
) -> dict[str, Any] | None:
    """按 NAS 目录前缀最长匹配（Longest Prefix Match）找到命中的目录审核路由。"""
    norm_target = _normalize_nas_prefix(nas_path)
    if not norm_target:
        return None
    best: dict[str, Any] | None = None
    best_len = -1
    for r in routes:
        if not r.get("is_active", True):
            continue
        prefix = _normalize_nas_prefix(str(r.get("nas_path_prefix") or ""))
        if not prefix:
            continue
        if (norm_target == prefix or norm_target.startswith(prefix + "/")) and len(prefix) > best_len:
            best = r
            best_len = len(prefix)
    return best


async def update_directory_approval_routes(
    db: AsyncSession,
    *,
    items: list[dict[str, Any]],
    actor: dict[str, Any],
    client_ip: str | None = None,
) -> list[dict[str, Any]]:
    if not _is_platform_admin(actor):
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="仅平台管理员 / 数字化部可配置 NAS 目录与部门主管审核关系",
        )
    normalized: list[dict[str, Any]] = []
    seen_prefixes: set[str] = set()
    for idx, it in enumerate(items):
        prefix = _normalize_nas_prefix(str(it.get("nas_path_prefix") or ""))
        if not prefix:
            raise HTTPException(status_code=400, detail=f"第 {idx + 1} 条规则缺少有效的 NAS 目录路径")
        if ".." in prefix:
            raise HTTPException(status_code=400, detail=f"目录路径不合法：{prefix}")
        key_lower = prefix.lower()
        if key_lower in seen_prefixes:
            raise HTTPException(status_code=400, detail=f"存在重复的 NAS 目录路径规则：{prefix}")
        seen_prefixes.add(key_lower)

        mgr_id = str(it.get("manager_id") or "").strip() or None
        ctrl_id = str(it.get("controller_id") or "").strip() or None
        mgr_name: str | None = None
        ctrl_name: str | None = None
        if mgr_id:
            if not await _user_has_role(db, mgr_id, "dms_manager"):
                raise HTTPException(
                    status_code=400,
                    detail=f"目录 {prefix} 所绑定的部门主管不具备「部门主管 (dms_manager)」角色，请先在「文控专员 & 部门主管」页签授权",
                )
            mgr_name = (await _lookup_user_info(db, mgr_id))["name"]
        if ctrl_id:
            if not await _user_has_role(db, ctrl_id, "dms_controller"):
                raise HTTPException(
                    status_code=400,
                    detail=f"目录 {prefix} 所绑定的文控专员不具备「文控专员 (dms_controller)」角色，请先在「文控专员 & 部门主管」页签授权",
                )
            ctrl_name = (await _lookup_user_info(db, ctrl_id))["name"]

        req_mgr = bool(it.get("require_manager", True))
        if not mgr_id and not ctrl_id:
            raise HTTPException(
                status_code=400,
                detail=f"目录 {prefix} 至少需要绑定一位「部门主管」或「归口文控专员」",
            )
        normalized.append(
            {
                "id": str(it.get("id") or f"dirroute-{uuid.uuid4().hex[:10]}"),
                "nas_path_prefix": prefix,
                "label": str(it.get("label") or "").strip() or prefix.strip("/").split("/")[-1],
                "manager_id": mgr_id,
                "manager_name": mgr_name,
                "controller_id": ctrl_id,
                "controller_name": ctrl_name,
                "require_manager": req_mgr,
                "lock_approvers": bool(it.get("lock_approvers", False)),
                "is_active": bool(it.get("is_active", True)),
                "remark": str(it.get("remark") or "").strip() or None,
            }
        )

    now = utc_now_naive()
    actor_name = str(actor.get("name") or actor.get("username") or "管理员")
    await db.execute(
        text(
            """
            INSERT INTO dms_governance_settings (
                id, require_manager_for_publish, require_manager_for_upgrade,
                require_manager_for_to_ai, require_manager_for_obsolete,
                allow_self_approve, directory_approval_routes, updated_by, updated_at
            ) VALUES (
                'default', false, false, false, true, true, CAST(:routes AS jsonb), :uby, :now
            )
            ON CONFLICT (id) DO UPDATE SET
                directory_approval_routes = EXCLUDED.directory_approval_routes,
                updated_by = EXCLUDED.updated_by,
                updated_at = EXCLUDED.updated_at
            """
        ),
        {
            "routes": json.dumps(normalized, ensure_ascii=False),
            "uby": actor_name,
            "now": now,
        },
    )
    await _write_audit(
        db,
        action="update_directory_routes",
        summary=f"更新 NAS 目录与部门主管审核关系配置（共 {len(normalized)} 条目录规则）",
        actor=actor,
        client_ip=client_ip,
    )
    await db.commit()
    return await list_directory_approval_routes(db)


async def _validate_assignees_for_submit(
    db: AsyncSession,
    *,
    gov: dict[str, Any],
    action_type: str,
    manager_id: str | None,
    controller_id: str | None,
    target_nas_path: str | None = None,
) -> tuple[bool, dict[str, str | None], dict[str, str | None]]:
    """提交前强校验归口文控（必选且须有 dms_controller 角色）与部门主管（按全局策略/作废红线/NAS目录审核路由）。"""
    routes = await list_directory_approval_routes(db)
    matched_route = match_directory_approval_route(routes, target_nas_path)

    req_manager = _needs_manager_approval(gov, action_type)
    if matched_route and matched_route.get("require_manager"):
        req_manager = True

    clean_ctrl = (controller_id or "").strip() or None
    clean_mgr = (manager_id or "").strip() or None

    if matched_route:
        route_mgr = str(matched_route.get("manager_id") or "").strip() or None
        route_ctrl = str(matched_route.get("controller_id") or "").strip() or None
        if matched_route.get("lock_approvers"):
            if route_mgr:
                clean_mgr = route_mgr
            if route_ctrl:
                clean_ctrl = route_ctrl
        else:
            if not clean_mgr and route_mgr:
                clean_mgr = route_mgr
            if not clean_ctrl and route_ctrl:
                clean_ctrl = route_ctrl

    if not clean_ctrl:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="必须明确指定归口文控专员（仅具备「文控专员」角色的人员可选）",
        )
    if not await _user_has_role(db, clean_ctrl, "dms_controller"):
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="所选人员不具备「文控专员 (dms_controller)」角色，请联系管理员在文控治理设置中授权",
        )
    ctrl_info = await _lookup_user_info(db, clean_ctrl)

    if req_manager:
        if not clean_mgr:
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail=(
                    "历史作废属于高风险操作，必须指定「部门主管」先行审批"
                    if action_type == "obsolete"
                    else (
                        f"目标 NAS 目录已命中审核规则（{matched_route['nas_path_prefix']}），必须指定审核部门主管"
                        if matched_route and matched_route.get("require_manager")
                        else "当前流程已开启部门主管审批，必须指定审核部门主管"
                    )
                ),
            )
        if not await _user_has_role(db, clean_mgr, "dms_manager"):
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail="所选主管不具备「部门主管 (dms_manager)」角色，请联系管理员在文控治理设置中授权",
            )
        mgr_info = await _lookup_user_info(db, clean_mgr)
    else:
        mgr_info = {"id": None, "name": None, "dingtalk_userid": None}

    return req_manager, mgr_info, ctrl_info


async def _inspect_single_path_encryption(
    syno: SynologyClient,
    *,
    nas_path: str,
) -> dict[str, Any]:
    """通过 SynologyClient 读取文件前 512B，执行天锐/新锐绿盾透明加密检测。"""
    norm = "/" + (nas_path or "").strip("/")
    fname = Path(norm).name
    if not settings.DMS_ENCRYPTION_CHECK_ENABLED:
        return {
            "path": norm,
            "file_name": fname,
            "checked": False,
            "encrypted": False,
            "status": "skipped",
            "detected_signature": None,
            "expected_magic": None,
            "actual_hex_prefix": None,
            "message": "系统已关闭加密头检测开关",
        }
    head = await syno.read_file_head(path=norm, max_bytes=512)
    return inspect_file_header(
        path=norm,
        file_name=fname,
        header=head,
        extra_signatures_hex=settings.DMS_ENCRYPTION_EXTRA_SIGNATURES_HEX,
    )


async def inspect_nas_files_encryption(
    db: AsyncSession,
    *,
    nas_paths: list[str],
    user: dict[str, Any],
) -> dict[str, Any]:
    """提交移交前批量 512B 绿盾加密头快检（零流量；严禁跨人窥探其他员工 home）。"""
    nas_username = await resolve_user_nas_username(db, user)
    homes_root = (settings.SYNOLOGY_HOMES_ROOT or "/homes").rstrip("/")
    my_home_prefix = f"{homes_root}/{nas_username}/"
    allowed_zone_prefixes = tuple(f"{_zone_root_path(z).rstrip('/')}/" for z in ALL_ROOT_ZONES)
    is_admin = _is_platform_admin(user)

    cleaned_paths: list[str] = []
    for raw in nas_paths[:30]:
        norm = "/" + (raw or "").strip("/")
        if not norm or norm == "/" or ".." in norm.split("/"):
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail=f"非法的文件路径：{raw}",
            )
        if norm.startswith(f"{homes_root}/") and not norm.startswith(my_home_prefix) and not is_admin:
            raise HTTPException(
                status_code=status.HTTP_403_FORBIDDEN,
                detail="严禁检测其他员工的个人 home 目录文件",
            )
        if (
            not norm.startswith(my_home_prefix)
            and not norm.startswith(allowed_zone_prefixes)
            and not is_admin
        ):
            raise HTTPException(
                status_code=status.HTTP_403_FORBIDDEN,
                detail=f"无权检测该路径文件：{norm}",
            )
        if norm not in cleaned_paths:
            cleaned_paths.append(norm)

    enabled = bool(settings.DMS_ENCRYPTION_CHECK_ENABLED)
    block_on_detect = bool(settings.DMS_ENCRYPTION_BLOCK_ON_DETECT)
    eff_mode = (settings.SYNOLOGY_MODE or "mock").strip().lower()
    items: list[dict[str, Any]] = []
    if cleaned_paths:
        async with SynologyClient(mode=eff_mode) as syno:
            for p in cleaned_paths:
                items.append(await _inspect_single_path_encryption(syno, nas_path=p))

    enc_cnt = sum(1 for it in items if it.get("encrypted"))
    return {
        "enabled": enabled,
        "block_on_detect": block_on_detect,
        "has_encrypted": enc_cnt > 0,
        "encrypted_count": enc_cnt,
        "items": items,
    }


async def _enforce_plaintext_or_raise(
    syno: SynologyClient,
    *,
    nas_path: str,
) -> dict[str, Any]:
    """移交待审前最后一道硬门禁：若检测到绿盾加密且启用了拦截开关，则直接 400 阻断。"""
    res = await _inspect_single_path_encryption(syno, nas_path=nas_path)
    if (
        settings.DMS_ENCRYPTION_CHECK_ENABLED
        and settings.DMS_ENCRYPTION_BLOCK_ON_DETECT
        and res.get("encrypted")
    ):
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=str(res.get("message") or "检测到文件仍为绿盾加密态，请先解密后再移交"),
        )
    return res


# ==================== 1. 个人 home 目录浏览 & 检出修订草稿 ====================

async def _resolve_default_home_start_path(
    syno: SynologyClient,
    *,
    user_root: str,
    nas_username: str = "",
    display_name: str = "",
) -> tuple[str, list[dict[str, Any]] | None]:
    """live 模式下自动定位员工同步目录（/homes/<全拼>/Backup/<用户名标记文件夹>），不存在则平滑回退。

    匹配优先级：
    1. Backup 下名称与员工全拼账号（忽略大小写，如 ZHAOYINHONG）或中文姓名完全一致的子目录；
    2. Backup 下名称包含员工全拼账号或中文姓名的子目录（如 ZHAOYINHONG-PC）；
    3. Backup 下仅存在唯一 1 个子目录（典型单机备份目录）；
    4. 否则停在 Backup 根目录；若连 Backup 也不存在，平滑回退到 /home 根目录。
    """
    default_sub = (settings.SYNOLOGY_HOME_DEFAULT_SUBPATH or "").strip().strip("/")
    if not default_sub or syno.mode != "live":
        return user_root, None
    backup_path = f"{user_root}/{default_sub}"
    try:
        backup_items = await syno.list_folder(folder_path=backup_path)
    except HTTPException:
        return user_root, None

    dirs = [it for it in backup_items if it.get("isdir")]
    if not dirs:
        return backup_path, backup_items

    u_low = nas_username.strip().lower()
    d_name = display_name.strip()

    picked: dict[str, Any] | None = None
    # 1. 精确匹配全拼（不区分大小写，如 ZHAOYINHONG）或中文姓名
    for d in dirs:
        dn = str(d.get("name") or "").strip()
        if (u_low and dn.lower() == u_low) or (d_name and dn == d_name):
            picked = d
            break
    # 2. 包含匹配（如 ZHAOYINHONG-PC / PC-ZHAOYINHONG）
    if picked is None:
        for d in dirs:
            dn = str(d.get("name") or "").strip()
            if (u_low and u_low in dn.lower()) or (d_name and d_name in dn):
                picked = d
                break
    # 3. 兜底：若 Backup 下仅有 1 个子文件夹，直接进入该文件夹
    if picked is None and len(dirs) == 1:
        picked = dirs[0]

    if picked is not None:
        target_path = str(picked["path"])
        try:
            target_items = await syno.list_folder(folder_path=target_path)
            return target_path, target_items
        except HTTPException:
            return backup_path, backup_items
    return backup_path, backup_items


async def browse_user_home_files(
    db: AsyncSession,
    *,
    user: dict[str, Any],
    subpath: str | None = None,
) -> dict[str, Any]:
    """只读浏览当前登录员工自己的群晖 /homes/<全拼>/ 目录（严禁跨人越权；首次打开优先直达 Backup/<用户名> 同步目录）。"""
    nas_username = await resolve_user_nas_username(db, user)
    homes_root = (settings.SYNOLOGY_HOMES_ROOT or "/homes").rstrip("/")
    user_root = f"{homes_root}/{nas_username}"
    eff_mode = (settings.SYNOLOGY_MODE or "mock").strip().lower()

    raw_items: list[dict[str, Any]] | None = None
    if subpath is None:
        # 未显式指定 subpath：live 模式自动定位到 Backup/<用户名标记目录>
        async with SynologyClient(mode=eff_mode) as syno:
            current_path, preloaded = await _resolve_default_home_start_path(
                syno,
                user_root=user_root,
                nas_username=nas_username,
                display_name=str(user.get("name") or ""),
            )
            raw_items = preloaded if preloaded is not None else await syno.list_folder(folder_path=current_path)
        clean_sub = (
            current_path[len(user_root) + 1 :]
            if current_path.startswith(f"{user_root}/")
            else ""
        )
    else:
        clean_sub = subpath.strip().strip("/")
        if ".." in clean_sub.split("/"):
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail="非法的相对路径，严禁跨目录越权访问",
            )
        current_path = f"{user_root}/{clean_sub}" if clean_sub else user_root
        async with SynologyClient(mode=eff_mode) as syno:
            raw_items = await syno.list_folder(folder_path=current_path)

    parent_path: str | None = None
    if clean_sub:
        parent_sub = "/".join(clean_sub.split("/")[:-1])
        parent_path = f"{user_root}/{parent_sub}" if parent_sub else user_root

    # 在 mock 模式下，若浏览「待修订草稿」目录，自动把本用户已检出的真实修订草稿展示出来
    if eff_mode != "live" and current_path.endswith("/待修订草稿"):
        co_rows = (
            await db.execute(
                text(
                    """
                    SELECT draft_file_name, draft_nas_path
                    FROM dms_draft_checkouts
                    WHERE user_id = :uid AND status = 'checked_out'
                    ORDER BY created_at DESC
                    """
                ),
                {"uid": str(user.get("id") or "")},
            )
        ).mappings().all()
        existing_paths = {str(i["path"]) for i in raw_items}
        for cr in co_rows:
            dp = str(cr["draft_nas_path"])
            if dp not in existing_paths:
                raw_items.append(
                    {
                        "name": str(cr["draft_file_name"]),
                        "path": dp,
                        "isdir": False,
                        "size": 1024000,
                        "mtime": int(utc_now_naive().timestamp()),
                    }
                )

    items = [
        {
            "name": str(it["name"]),
            "path": str(it["path"]),
            "isdir": bool(it["isdir"]),
            "size": int(it.get("size") or 0),
            "mtime": int(it.get("mtime") or 0),
            "synology_open_url": build_synology_web_url(
                nas_path=str(it["path"]),
                is_dir=bool(it.get("isdir")),
            ),
        }
        for it in raw_items
    ]
    return {
        "nas_username": nas_username,
        "home_root": user_root,
        "current_path": current_path,
        "parent_path": parent_path,
        "synology_home_url": build_synology_web_url(nas_path=current_path, is_dir=True),
        "synology_mode": eff_mode,
        "items": items,
    }


async def browse_zone_folders(
    *,
    root_zone: str,
    subpath: str | None = None,
) -> dict[str, Any]:
    """只读浏览 6 大正式受控区内的真实群晖子目录（供员工精准点选目标存放目录，禁止越权访问 SYS_IT）。"""
    if root_zone not in ALL_ROOT_ZONES:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=f"不支持的正式受控区：{root_zone}",
        )
    zone_root = _zone_root_path(root_zone)
    clean_sub = _clean_rel_subpath(subpath)
    current_path = f"{zone_root}/{clean_sub}" if clean_sub else zone_root
    parent_path: str | None = None
    if clean_sub:
        parent_sub = "/".join(clean_sub.split("/")[:-1])
        parent_path = f"{zone_root}/{parent_sub}" if parent_sub else zone_root

    eff_mode = (settings.SYNOLOGY_MODE or "mock").strip().lower()
    async with SynologyClient(mode=eff_mode) as syno:
        raw_items = await syno.list_folder(folder_path=current_path)

    hidden_reserved = {"待审交稿箱", "历史归档"}
    folders = [
        {
            "name": str(it["name"]),
            "path": str(it["path"]),
            "isdir": True,
            "size": 0,
            "mtime": int(it.get("mtime") or 0),
            "synology_open_url": build_synology_web_url(
                nas_path=str(it["path"]),
                is_dir=bool(it.get("isdir")),
            ),
        }
        for it in raw_items
        if bool(it.get("isdir"))
        and not (root_zone == "SUB_摩世勒独立区" and not clean_sub and str(it["name"]) in hidden_reserved)
    ]
    return {
        "root_zone": root_zone,
        "zone_root": zone_root,
        "current_path": current_path,
        "parent_path": parent_path,
        "relative_subpath": clean_sub,
        "synology_open_url": build_synology_web_url(nas_path=current_path, is_dir=True),
        "synology_mode": eff_mode,
        "folders": folders,
    }


async def create_coded_copy_in_home(
    db: AsyncSession,
    *,
    source_nas_path: str,
    doc_code: str,
    title: str,
    version: str = "V1.0",
    user: dict[str, Any],
    client_ip: str | None = None,
) -> dict[str, Any]:
    """在员工个人 /homes/<全拼>/已编码规范副本/ 下按新编码另存一份副本（绝不覆盖或修改用户原文件）。"""
    nas_username = await resolve_user_nas_username(db, user)
    homes_root = (settings.SYNOLOGY_HOMES_ROOT or "/homes").rstrip("/")
    my_home_prefix = f"{homes_root}/{nas_username}/"
    src = source_nas_path.strip()
    if not src.startswith(my_home_prefix) or ".." in src.split("/"):
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=f"仅允许对自己个人 home 目录（{my_home_prefix}）下的文件生成规范编码副本",
        )

    norm_code = normalize_doc_code(doc_code)
    if not norm_code:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="文档编码不能为空")
    await _ensure_doc_code_unique(db, norm_code)

    src_name = Path(src).name
    ext = Path(src_name).suffix.lower() or ".pdf"
    clean_title = _TRAILING_VERSION_RE.sub("", _safe_segment(title, "受控文档")).strip("_- ") or "受控文档"
    if clean_title.upper().startswith(f"{norm_code.upper()}_"):
        clean_title = clean_title[len(norm_code) + 1 :]
    ver_clean = (version or "V1.0").strip().upper()
    if not ver_clean.startswith("V"):
        ver_clean = f"V{ver_clean}"

    copy_dir = f"{homes_root}/{nas_username}/已编码规范副本"
    copy_file_name = f"{norm_code}_{clean_title}_{ver_clean}{ext}"
    copy_nas_path = f"{copy_dir}/{copy_file_name}"

    eff_mode = (settings.SYNOLOGY_MODE or "mock").strip().lower()
    async with SynologyClient(mode=eff_mode) as syno:
        finfo = await syno.get_file_info(path=src)
        if finfo is None or finfo.get("isdir"):
            raise HTTPException(
                status_code=status.HTTP_404_NOT_FOUND,
                detail=f"源路径不存在或不是文件：{src}",
            )
        await _enforce_plaintext_or_raise(syno, nas_path=src)
        if eff_mode == "live":
            existing_target = await syno.get_file_info(path=copy_nas_path)
            if existing_target is not None:
                ts_tag = (utc_now_naive() + timedelta(hours=8)).strftime("%H%M%S")
                copy_file_name = f"{norm_code}_{clean_title}_{ver_clean}_副本{ts_tag}{ext}"
                copy_nas_path = f"{copy_dir}/{copy_file_name}"
        await syno.copy_file(
            src_path=src,
            dest_folder_path=copy_dir,
            overwrite=False,
        )
        if src_name != copy_file_name:
            await syno.rename_file(
                path=f"{copy_dir}/{src_name}",
                new_name=copy_file_name,
            )

    await _write_audit(
        db,
        action="create_coded_copy",
        summary=f"按编码 {norm_code} 在个人 home 另存规范副本 {copy_nas_path}（原文件 {src} 保留不动）",
        actor=user,
        detail={"source": src, "copy": copy_nas_path, "doc_code": norm_code},
        client_ip=client_ip,
    )
    await db.commit()

    return {
        "source_nas_path": src,
        "copy_nas_path": copy_nas_path,
        "copy_file_name": copy_file_name,
        "doc_code": norm_code,
        "synology_open_url": build_synology_web_url(nas_path=copy_nas_path, is_dir=False),
        "source_preserved": True,
        "message": f"已在您的 home 另存新编码副本：{copy_file_name}（原文件 {src_name} 完整保留，未被覆盖）。",
    }


async def recode_document_as_new_copy(
    db: AsyncSession,
    *,
    doc_id: str,
    new_doc_code: str,
    new_title: str | None,
    root_zone: str | None,
    dept_name: str | None,
    business_line: str | None,
    project_code: str | None,
    project_name: str | None,
    project_subdir: str | None,
    category: str | None,
    target_subpath: str | None,
    ai_category: str | None,
    security_level: str | None,
    change_reason: str,
    manager_id: str | None,
    controller_id: str | None,
    suppress_notify: bool = False,
    batch_total: int | None = None,
    applicant: dict[str, Any],
    base_url: str,
    client_ip: str | None = None,
) -> dict[str, Any]:
    """对已发布受控文档修改编码：绝不覆盖原正式文档，由 NAS 内部拷贝生成全新编码的独立文档送审上架。"""
    old_doc = (
        await db.execute(text("SELECT * FROM dms_documents WHERE id = :id"), {"id": doc_id})
    ).mappings().first()
    if old_doc is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="源受控文档不存在")
    if str(old_doc["status"]) != "active":
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="仅允许对现行有效正式文档另存新编码副本",
        )

    norm_code = normalize_doc_code(new_doc_code)
    if not norm_code:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="新文档编码不能为空")
    if norm_code.upper() == str(old_doc["doc_code"]).upper():
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="新编码不能与原文档编码相同，请修改编码或点击自动生成新编码",
        )
    await _ensure_doc_code_unique(db, norm_code)

    eff_zone = root_zone or str(old_doc["root_zone"])
    eff_title = (new_title or "").strip() or str(old_doc["title"])
    eff_dept = (dept_name or old_doc["dept_name"] or applicant.get("dept_name") or "通用部门").strip()
    eff_bline = business_line or old_doc["business_line"]
    eff_pcode = project_code if project_code is not None else old_doc["project_code"]
    eff_pname = project_name if project_name is not None else old_doc["project_name"]
    eff_subdir = (category or project_subdir or old_doc["project_subdir"] or "").strip() or None
    eff_sec = security_level or str(old_doc["security_level"] or "internal")
    orig_nas_path = str(old_doc["nas_path"])
    orig_file_name = str(old_doc["file_name"])

    now = utc_now_naive()
    day_tag = (now + timedelta(hours=8)).strftime("%Y%m%d")
    req_no = f"DMS-{day_tag}-{secrets.token_hex(3).upper()}"
    req_id = f"dmsr-{uuid.uuid4().hex[:20]}"

    check = validate_transfer_and_build_paths(
        action_type="publish",
        title=eff_title,
        doc_code=norm_code,
        root_zone=eff_zone,
        dept_name=eff_dept,
        business_line=eff_bline,
        project_code=eff_pcode,
        project_name=eff_pname,
        project_subdir=eff_subdir,
        category=category or (eff_subdir if eff_zone in ("PUB_公司制度与公共区", "LIB_研发标准件与通用库") else None),
        target_subpath=target_subpath,
        ai_category=ai_category or (eff_subdir if eff_zone == "AI_知识语料库" else None),
        current_version=None,
        version_bump="initial",
        source_nas_path=orig_nas_path,
        original_file_name=orig_file_name,
        req_no=req_no,
    )
    if check["blocked_reason"]:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=check["blocked_reason"])
    if not check["folder_valid"]:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="目标目录校验未通过：" + "；".join(check["folder_issues"]),
        )

    eff_mode = (settings.SYNOLOGY_MODE or "mock").strip().lower()
    inbox_nas_path = check["inbox_nas_path"]
    inbox_folder = str(Path(inbox_nas_path).parent)
    inbox_target_name = Path(inbox_nas_path).name
    async with SynologyClient(mode=eff_mode) as syno:
        await syno.copy_file(
            src_path=orig_nas_path,
            dest_folder_path=inbox_folder,
            overwrite=True,
        )
        if orig_file_name != inbox_target_name:
            await syno.rename_file(
                path=f"{inbox_folder.rstrip('/')}/{orig_file_name}",
                new_name=inbox_target_name,
            )

    gov = await get_governance_settings(db)
    req_manager, mgr_info, ctrl_info = await _validate_assignees_for_submit(
        db,
        gov=gov,
        action_type="publish",
        manager_id=manager_id,
        controller_id=controller_id,
        target_nas_path=check["target_nas_path"],
    )
    init_status = "pending_manager" if req_manager else "pending_controller"
    init_mgr_status = "pending" if req_manager else "skipped"
    first_notify_uid = mgr_info["dingtalk_userid"] if req_manager else ctrl_info["dingtalk_userid"]
    first_stage_label = "主管把关" if req_manager else "文控直审"

    full_reason = f"[由 {old_doc['doc_code']} 改编码另存新份，原文档保留] {change_reason.strip()}"
    notify_receipt = await send_dingtalk_work_card(
        dingtalk_userids=[first_notify_uid] if first_notify_uid else [],
        title=f"[文控待审] 改编码另存新份：{eff_title} ({norm_code})",
        markdown_body=(
            f"### 改编码另存新份待办（{first_stage_label} · 原文档 `{old_doc['doc_code']}` 保留不动）\n"
            f"- **单号**：{req_no}\n"
            f"- **新编码**：`{norm_code}`\n"
            f"- **目标路径**：`{check['target_nas_path']}`\n"
            f"- **说明**：{change_reason.strip()}\n"
        ),
        action_title="前往平台一键审批",
        action_url=_platform_action_url(base_url, req_no),
    )

    await db.execute(
        text(
            """
            INSERT INTO dms_change_requests (
                id, req_no, doc_code, action_type, document_id, checkout_id, title, root_zone, dept_name,
                business_line, project_code, project_name, project_subdir, ai_category, security_level,
                current_version, proposed_version, version_bump, change_reason,
                source_nas_path, original_file_name, standardized_file_name, file_size, mime_type,
                inbox_nas_path, target_nas_path,
                applicant_id, applicant_name,
                manager_id, manager_name, manager_status,
                controller_id, controller_name, controller_status,
                dingtalk_notify_log, status, created_at, updated_at
            ) VALUES (
                :id, :req_no, :doc_code, 'publish', NULL, NULL, :title, :root_zone, :dept_name,
                :business_line, :project_code, :project_name, :project_subdir, :ai_category, :security_level,
                NULL, 'V1.0', 'initial', :change_reason,
                :src_path, :orig_fn, :std_fn, :file_size, :mime_type,
                :inbox_path, :target_path,
                :app_id, :app_name,
                :mgr_id, :mgr_name, :mgr_st,
                :ctrl_id, :ctrl_name, 'pending',
                CAST(:notify_log AS jsonb), :init_st, :now, :now
            )
            """
        ),
        {
            "id": req_id,
            "req_no": req_no,
            "doc_code": norm_code,
            "title": eff_title,
            "root_zone": eff_zone,
            "dept_name": eff_dept,
            "business_line": eff_bline,
            "project_code": eff_pcode,
            "project_name": eff_pname,
            "project_subdir": eff_subdir,
            "ai_category": ai_category,
            "security_level": eff_sec,
            "change_reason": full_reason,
            "src_path": orig_nas_path,
            "orig_fn": orig_file_name,
            "std_fn": check["standardized_file_name"],
            "file_size": int(old_doc["file_size"] or 0),
            "mime_type": old_doc["mime_type"],
            "inbox_path": inbox_nas_path,
            "target_path": check["target_nas_path"],
            "app_id": str(applicant.get("id") or "unknown"),
            "app_name": str(applicant.get("name") or applicant.get("username") or "员工"),
            "mgr_id": mgr_info["id"],
            "mgr_name": mgr_info["name"],
            "mgr_st": init_mgr_status,
            "ctrl_id": ctrl_info["id"],
            "ctrl_name": ctrl_info["name"],
            "notify_log": json.dumps([notify_receipt], ensure_ascii=False),
            "init_st": init_status,
            "now": now,
        },
    )
    await _write_audit(
        db,
        action="recode_copy",
        summary=f"基于 {old_doc['doc_code']} 另存新编码 {norm_code} 副本送审（{req_no}，原正式文档完整保留）",
        actor=applicant,
        document_id=doc_id,
        request_id=req_id,
        detail={"old_doc_code": old_doc["doc_code"], "new_doc_code": norm_code, "req_no": req_no},
        client_ip=client_ip,
    )
    await db.commit()

    row = (
        await db.execute(text("SELECT * FROM dms_change_requests WHERE id = :id"), {"id": req_id})
    ).mappings().one()
    return _serialize_request(row)


async def checkout_revision_draft(
    db: AsyncSession,
    *,
    doc_id: str,
    version_bump: str,
    user: dict[str, Any],
    client_ip: str | None = None,
) -> dict[str, Any]:
    """升版前置动作：保留正式区原版不断供，NAS 内部拷贝一份规范新版草稿到员工个人 home/待修订草稿/。"""
    doc = (
        await db.execute(text("SELECT * FROM dms_documents WHERE id = :id"), {"id": doc_id})
    ).mappings().first()
    if doc is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="目标正式受控文档不存在")
    if str(doc["status"]) != "active":
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="已作废文档无法检出修订草稿",
        )

    nas_username = await resolve_user_nas_username(db, user)
    base_version = str(doc["current_version"])
    target_version = compute_next_version(
        action_type="upgrade",
        current_version=base_version,
        version_bump=version_bump,
    )
    old_fn = str(doc["file_name"])
    old_ext = Path(old_fn).suffix or ".pdf"
    stem = _TRAILING_VERSION_RE.sub("", Path(old_fn).stem).strip("_- ") or _safe_segment(doc["title"])
    draft_file_name = f"{stem}_{target_version}{old_ext}"

    homes_root = (settings.SYNOLOGY_HOMES_ROOT or "/homes").rstrip("/")
    draft_dir = f"{homes_root}/{nas_username}/待修订草稿"
    draft_nas_path = f"{draft_dir}/{draft_file_name}"
    source_formal_path = str(doc["nas_path"])

    eff_mode = (settings.SYNOLOGY_MODE or "mock").strip().lower()
    if eff_mode == "live":
        async with SynologyClient(mode="live") as syno:
            # 正式区原版保留，NAS 内部拷贝至个人 home/待修订草稿 并规范重命名为目标新版本号
            await syno.copy_file(
                src_path=source_formal_path,
                dest_folder_path=draft_dir,
                overwrite=True,
            )
            if old_fn != draft_file_name:
                await syno.rename_file(
                    path=f"{draft_dir}/{old_fn}",
                    new_name=draft_file_name,
                )

    checkout_id = f"dmsco-{uuid.uuid4().hex[:20]}"
    now = utc_now_naive()
    await db.execute(
        text(
            """
            INSERT INTO dms_draft_checkouts (
                id, document_id, base_version, target_version, version_bump,
                user_id, user_name, nas_username, source_formal_nas_path,
                draft_nas_path, draft_file_name, status, created_at, updated_at
            ) VALUES (
                :id, :doc_id, :base_v, :target_v, :bump,
                :uid, :uname, :nu, :src_path,
                :draft_path, :draft_fn, 'checked_out', :now, :now
            )
            """
        ),
        {
            "id": checkout_id,
            "doc_id": doc_id,
            "base_v": base_version,
            "target_v": target_version,
            "bump": version_bump,
            "uid": str(user.get("id") or ""),
            "uname": str(user.get("name") or user.get("username") or "员工"),
            "nu": nas_username,
            "src_path": source_formal_path,
            "draft_path": draft_nas_path,
            "draft_fn": draft_file_name,
            "now": now,
        },
    )
    await _write_audit(
        db,
        action="checkout_draft",
        summary=(
            f"检出升版草稿（{base_version}→{target_version}）：NAS 内部拷贝至 {draft_nas_path}，正式区原版保留"
        ),
        actor=user,
        document_id=doc_id,
        detail={"checkout_id": checkout_id, "draft_nas_path": draft_nas_path},
        client_ip=client_ip,
    )
    await db.commit()

    row = (
        await db.execute(
            text(
                """
                SELECT c.*, d.title AS document_title, d.doc_code
                FROM dms_draft_checkouts c
                JOIN dms_documents d ON d.id = c.document_id
                WHERE c.id = :id
                """
            ),
            {"id": checkout_id},
        )
    ).mappings().one()
    return _serialize_checkout(row)


async def list_user_checkouts(
    db: AsyncSession,
    *,
    user: dict[str, Any],
    include_all_status: bool = False,
) -> list[dict[str, Any]]:
    st_clause = "" if include_all_status else "AND c.status = 'checked_out'"
    rows = (
        await db.execute(
            text(
                f"""
                SELECT c.*, d.title AS document_title, d.doc_code
                FROM dms_draft_checkouts c
                JOIN dms_documents d ON d.id = c.document_id
                WHERE c.user_id = :uid {st_clause}
                ORDER BY c.created_at DESC
                LIMIT 50
                """
            ),
            {"uid": str(user.get("id") or "")},
        )
    ).mappings().all()
    return [_serialize_checkout(r) for r in rows]


async def cancel_checkout_draft(
    db: AsyncSession,
    *,
    checkout_id: str,
    user: dict[str, Any],
) -> dict[str, Any]:
    res = await db.execute(
        text(
            """
            UPDATE dms_draft_checkouts
            SET status = 'cancelled', updated_at = :now
            WHERE id = :id AND user_id = :uid AND status = 'checked_out'
            """
        ),
        {"id": checkout_id, "uid": str(user.get("id") or ""), "now": utc_now_naive()},
    )
    if not res.rowcount:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="待修订草稿不存在或已提交")
    await db.commit()
    return {"ok": True, "message": "已取消该修订草稿绑定（个人 home 备份文件未被删除）"}


# ==================== 2. 概览、检索、项目视图 ====================

async def get_dms_overview(
    db: AsyncSession, *, user: dict[str, Any]
) -> dict[str, Any]:
    doc_stats = (
        await db.execute(
            text(
                """
                SELECT
                    COUNT(*) FILTER (WHERE status = 'active') AS active_docs,
                    COUNT(*) FILTER (WHERE status = 'obsolete') AS obsolete_docs
                FROM dms_documents
                """
            )
        )
    ).mappings().one()

    archived_versions = int(
        (
            await db.execute(
                text(
                    "SELECT COUNT(*) FROM dms_document_versions WHERE status IN ('superseded', 'obsolete')"
                )
            )
        ).scalar_one()
        or 0
    )
    uid_str = str(user.get("id") or "")
    viewer_is_admin = _is_platform_admin(user)
    req_scope_sql = (
        ""
        if viewer_is_admin
        else "WHERE (applicant_id = :uid OR manager_id = :uid OR controller_id = :uid)"
    )
    req_stats = (
        await db.execute(
            text(
                f"""
                SELECT
                    COUNT(*) FILTER (WHERE status = 'pending_manager') AS pm,
                    COUNT(*) FILTER (WHERE status = 'pending_controller') AS pc,
                    COUNT(*) FILTER (WHERE status = 'pending_manager' AND manager_id = :uid) AS my_pm,
                    COUNT(*) FILTER (WHERE status = 'pending_controller' AND controller_id = :uid) AS my_pc
                FROM dms_change_requests
                {req_scope_sql}
                """
            ),
            {"uid": uid_str},
        )
    ).mappings().one()

    pending_summary_where = (
        "status IN ('pending_manager', 'pending_controller')"
        if viewer_is_admin
        else "status IN ('pending_manager', 'pending_controller') "
        "AND (applicant_id = :uid OR manager_id = :uid OR controller_id = :uid)"
    )
    pending_rows = (
        await db.execute(
            text(
                f"""
                SELECT id, req_no, title, status, applicant_name, manager_name, controller_name,
                       created_at, manager_decided_at, dingtalk_notify_log, delegation_log
                FROM dms_change_requests
                WHERE {pending_summary_where}
                ORDER BY created_at ASC
                LIMIT 10
                """
            ),
            {"uid": uid_str},
        )
    ).mappings().all()
    pending_summary: list[dict[str, Any]] = []
    for pr in pending_rows:
        p_nlog = _parse_json_obj(pr.get("dingtalk_notify_log"), [])
        p_dlog = _parse_json_obj(pr.get("delegation_log"), [])
        wh, ov24, _, _, _ = _compute_pending_timing(
            pr,
            [x for x in p_nlog if isinstance(x, dict)] if isinstance(p_nlog, list) else [],
            [x for x in p_dlog if isinstance(x, dict)] if isinstance(p_dlog, list) else [],
        )
        assignee = (
            str(pr["manager_name"] or "未指定主管")
            if str(pr["status"]) == "pending_manager"
            else str(pr["controller_name"] or "未指定文控")
        )
        pending_summary.append(
            {
                "id": str(pr["id"]),
                "req_no": str(pr["req_no"]),
                "title": str(pr.get("title") or ""),
                "status": str(pr["status"]),
                "assignee_name": assignee,
                "applicant_name": str(pr.get("applicant_name") or ""),
                "waiting_hours": wh,
                "is_overdue_24h": ov24,
            }
        )

    now = utc_now_naive()
    active_shares = int(
        (
            await db.execute(
                text(
                    "SELECT COUNT(*) FROM dms_share_links WHERE revoked_at IS NULL AND expires_at > :now"
                ),
                {"now": now},
            )
        ).scalar_one()
        or 0
    )
    my_checkouts = int(
        (
            await db.execute(
                text(
                    "SELECT COUNT(*) FROM dms_draft_checkouts WHERE user_id = :uid AND status = 'checked_out'"
                ),
                {"uid": str(user.get("id") or "")},
            )
        ).scalar_one()
        or 0
    )

    zone_rows = (
        await db.execute(
            text(
                """
                SELECT root_zone, COUNT(*) AS cnt
                FROM dms_documents
                WHERE status = 'active'
                GROUP BY root_zone
                """
            )
        )
    ).mappings().all()
    zone_counts = {z: 0 for z in ALL_ROOT_ZONES}
    for zr in zone_rows:
        zone_counts[str(zr["root_zone"])] = int(zr["cnt"] or 0)

    reviewer_rows = (
        await db.execute(
            text(
                """
                SELECT u.id, u.name, u.nas_username, u.title, d.name AS dept_name,
                       COALESCE(
                           ARRAY_AGG(r.role_code ORDER BY r.role_code)
                           FILTER (WHERE r.role_code IS NOT NULL),
                           ARRAY[]::text[]
                       ) AS roles
                FROM sys_users u
                LEFT JOIN sys_departments d ON d.id = u.primary_dept_id
                LEFT JOIN sys_user_roles r ON r.user_id = u.id
                WHERE u.is_active = true
                GROUP BY u.id, u.name, u.nas_username, u.title, d.name
                ORDER BY u.name ASC
                LIMIT 200
                """
            )
        )
    ).mappings().all()
    reviewers = []
    for r in reviewer_rows:
        uname = str(r["name"])
        py_full, py_init = chinese_text_to_pinyin_pair(uname)
        reviewers.append(
            {
                "id": str(r["id"]),
                "name": uname,
                "nas_username": str(r["nas_username"]) if r["nas_username"] else None,
                "pinyin": py_full or None,
                "pinyin_initials": py_init or None,
                "dept_name": str(r["dept_name"]) if r["dept_name"] else None,
                "title": str(r["title"]) if r["title"] else None,
                "roles": [str(x) for x in (r["roles"] or [])],
            }
        )

    controllers = [
        r for r in reviewers if "dms_controller" in {x.lower() for x in r["roles"]}
    ]
    managers = [
        r for r in reviewers if "dms_manager" in {x.lower() for x in r["roles"]}
    ]
    gov_settings = await get_governance_settings(db)

    eff_roles = {str(r).lower() for r in (user.get("effective_role_codes") or user.get("roles") or [])}
    is_admin = _is_platform_admin(user)
    is_dms_controller = "dms_controller" in eff_roles or any(c["id"] == uid_str for c in controllers)
    is_dms_manager = "dms_manager" in eff_roles or any(m["id"] == uid_str for m in managers)
    can_view_smb = is_admin or bool(eff_roles & {"eng_tech", "rd_center"})
    my_nas_username = await resolve_user_nas_username(db, user)
    homes_root = (settings.SYNOLOGY_HOMES_ROOT or "/homes").rstrip("/")
    user_home_nas_path = f"{homes_root}/{my_nas_username}"
    default_home_sub = (settings.SYNOLOGY_HOME_DEFAULT_SUBPATH or "").strip().strip("/")
    syno_mode = (settings.SYNOLOGY_MODE or "mock").strip().lower()
    if default_home_sub:
        if syno_mode == "live":
            try:
                async with SynologyClient(mode="live") as syno:
                    user_home_nas_path, _ = await _resolve_default_home_start_path(
                        syno,
                        user_root=user_home_nas_path,
                        nas_username=my_nas_username,
                        display_name=str(user.get("name") or ""),
                    )
            except Exception:
                logger.debug("探测个人 Backup 同步目录失败，回退 /home 根目录", exc_info=True)
        else:
            user_home_nas_path = f"{user_home_nas_path}/{default_home_sub}/{my_nas_username.upper()}"
    synology_web_url = (
        settings.SYNOLOGY_WEB_URL.strip()
        or settings.SYNOLOGY_BASE_URL.strip()
        or "http://192.168.60.205:5000"
    ).rstrip("/")

    dept_rows = (
        await db.execute(
            text(
                """
                SELECT DISTINCT name
                FROM sys_departments
                WHERE name IS NOT NULL AND name <> ''
                ORDER BY name ASC
                LIMIT 100
                """
            )
        )
    ).scalars().all()
    departments: list[str] = list(STANDARD_IRONMAN_DEPTS)
    for dname in dept_rows:
        dn = str(dname).strip()
        if dn and dn not in departments and "摩世勒" not in dn and "公司" not in dn:
            departments.append(dn)

    zone_meta_defs = [
        (
            "PUB_公司制度与公共区",
            "公司制度与公共区",
            "公司级规章制度、公文模板、正版软件白名单（全员只读）",
            list(PUB_CATEGORIES),
        ),
        (
            "DEPT_部门受控区",
            "部门受控区",
            "按铁人 12 个一级部门隔离的部门 SOP、台账与受控规范",
            departments,
        ),
        (
            "PROJ_项目交付主库",
            "项目交付主库",
            "按 4 大业务线与项目号归档的图纸、BOM、合同与验收资料",
            list(STANDARD_PROJECT_SUBDIRS),
        ),
        (
            "LIB_研发标准件与通用库",
            "研发标准件与通用库",
            "SolidWorks 标准件库、国标外购件 3D 库与图框模板（Z:\\）",
            list(LIB_CATEGORIES),
        ),
        (
            "SUB_摩世勒独立区",
            "摩世勒独立区",
            "子公司独立核算隔离区（含独立待审交稿箱与独立历史归档）",
            list(SUB_DEPTS),
        ),
        (
            "AI_知识语料库",
            "AI 知识语料库",
            "脱敏后面向 WeKnora 本地知识库只读供数的标准与案例语料",
            list(AI_CATEGORIES),
        ),
    ]
    zones_catalog: list[dict[str, Any]] = []
    for zkey, zlabel, zdesc, zcats in zone_meta_defs:
        # SWR 缓存策略：先用缓存秒返，缓存过期时后台异步拉取群晖最新二级目录补增
        swr_cats = (
            await get_zone_categories_swr(zkey, refresh=False, base_defaults=zcats)
        )["categories"]
        zones_catalog.append(
            {
                "key": zkey,
                "label": zlabel,
                "description": zdesc,
                "nas_root": _zone_root_path(zkey),
                "synology_open_url": build_synology_web_url(
                    nas_path=_zone_root_path(zkey), is_dir=True
                ),
                "doc_count": zone_counts.get(zkey, 0),
                "categories": swr_cats,
            }
        )

    return {
        "active_documents": int(doc_stats["active_docs"] or 0),
        "obsolete_documents": int(doc_stats["obsolete_docs"] or 0),
        "archived_versions": archived_versions,
        "pending_manager_count": int(req_stats["pm"] or 0),
        "pending_controller_count": int(req_stats["pc"] or 0),
        "my_pending_manager_count": int(req_stats["my_pm"] or 0),
        "my_pending_controller_count": int(req_stats["my_pc"] or 0),
        "pending_summary": pending_summary,
        "overdue_reminder_hours": max(1, int(settings.DMS_OVERDUE_REMINDER_HOURS or 24)),
        "is_dms_controller": is_dms_controller,
        "is_dms_manager": is_dms_manager,
        "is_dms_admin": is_admin,
        "active_share_links": active_shares,
        "my_checked_out_count": my_checkouts,
        "synology_mode": (settings.SYNOLOGY_MODE or "mock").strip().lower(),
        "synology_base_url": settings.SYNOLOGY_BASE_URL.strip(),
        "synology_web_url": synology_web_url,
        "synology_home_url": build_synology_web_url(nas_path=user_home_nas_path, is_dir=True),
        "my_nas_username": my_nas_username,
        "dingtalk_notify_mode": (settings.DINGTALK_SYNC_MODE or "mock").strip().lower(),
        "can_view_smb_source": can_view_smb,
        "zone_counts": zone_counts,
        "zones": zones_catalog,
        "coding_rules": await get_effective_coding_rules_catalog(db),
        "departments": departments,
        "governance": gov_settings,
        "directory_routes": await list_directory_approval_routes(db),
        "controllers": controllers,
        "managers": managers,
        "reviewers": reviewers,
    }


async def list_documents(
    db: AsyncSession,
    *,
    q: str | None = None,
    root_zone: str | None = None,
    status_filter: str = "active",
    project_code: str | None = None,
    project_subdir: str | None = None,
    dept_name: str | None = None,
    sort_by: str = "updated_desc",
    page: int = 1,
    page_size: int | None = None,
    limit: int = 100,
) -> dict[str, Any]:
    conds = ["1=1"]
    eff_page = max(1, int(page))
    eff_size = max(1, min(300, int(page_size if page_size is not None else limit)))
    offset = (eff_page - 1) * eff_size
    params: dict[str, Any] = {"lim": eff_size, "off": offset}
    if status_filter in ("active", "obsolete"):
        conds.append("d.status = :st")
        params["st"] = status_filter
    if root_zone:
        conds.append("d.root_zone = :rz")
        params["rz"] = root_zone
    if project_code:
        conds.append("d.project_code = :pc")
        params["pc"] = project_code
    if project_subdir:
        conds.append("d.project_subdir = :ps")
        params["ps"] = project_subdir
    if dept_name:
        conds.append("d.dept_name = :dn")
        params["dn"] = dept_name
    if q and q.strip():
        conds.append(
            "(d.title ILIKE :q OR d.doc_code ILIKE :q OR d.file_name ILIKE :q "
            "OR COALESCE(d.dept_name, '') ILIKE :q OR COALESCE(d.project_subdir, '') ILIKE :q "
            "OR COALESCE(d.project_code, '') ILIKE :q OR COALESCE(d.project_name, '') ILIKE :q)"
        )
        params["q"] = f"%{q.strip()}%"

    order_sql = {
        "updated_desc": "d.updated_at DESC, d.effective_at DESC, d.created_at DESC",
        "effective_desc": "d.effective_at DESC, d.updated_at DESC, d.created_at DESC",
        "updated_asc": "d.updated_at ASC, d.effective_at ASC, d.created_at ASC",
        "doc_code_asc": "d.doc_code ASC, d.updated_at DESC",
    }.get(sort_by, "d.updated_at DESC, d.effective_at DESC, d.created_at DESC")

    where_sql = " AND ".join(conds)
    total = int(
        (
            await db.execute(
                text(f"SELECT COUNT(*) FROM dms_documents d WHERE {where_sql}"),
                params,
            )
        ).scalar_one()
        or 0
    )
    rows = (
        await db.execute(
            text(
                f"""
                SELECT d.*,
                       (SELECT COUNT(*) FROM dms_document_versions v WHERE v.document_id = d.id) AS version_count
                FROM dms_documents d
                WHERE {where_sql}
                ORDER BY {order_sql}
                LIMIT :lim OFFSET :off
                """
            ),
            params,
        )
    ).mappings().all()
    return {
        "items": [_serialize_doc(r, version_count=int(r["version_count"] or 1)) for r in rows],
        "total": total,
        "page": eff_page,
        "page_size": eff_size,
    }


async def get_document_detail(db: AsyncSession, doc_id: str) -> dict[str, Any]:
    doc_row = (
        await db.execute(text("SELECT * FROM dms_documents WHERE id = :id"), {"id": doc_id})
    ).mappings().first()
    if doc_row is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="受控文档不存在")

    ver_rows = (
        await db.execute(
            text(
                "SELECT * FROM dms_document_versions WHERE document_id = :id ORDER BY published_at DESC, id DESC"
            ),
            {"id": doc_id},
        )
    ).mappings().all()
    share_rows = (
        await db.execute(
            text(
                "SELECT * FROM dms_share_links WHERE document_id = :id ORDER BY created_at DESC LIMIT 30"
            ),
            {"id": doc_id},
        )
    ).mappings().all()
    audit_rows = (
        await db.execute(
            text(
                "SELECT * FROM dms_audit_logs WHERE document_id = :id ORDER BY created_at DESC LIMIT 40"
            ),
            {"id": doc_id},
        )
    ).mappings().all()

    now = utc_now_naive()
    return {
        "document": _serialize_doc(doc_row, version_count=len(ver_rows)),
        "versions": [
            {
                "id": str(v["id"]),
                "document_id": str(v["document_id"]),
                "version_no": str(v["version_no"]),
                "version_type": str(v["version_type"]),
                "change_summary": v["change_summary"],
                "file_name": str(v["file_name"]),
                "file_size": int(v["file_size"] or 0),
                "mime_type": v["mime_type"],
                "sha256": v["sha256"],
                "nas_path": str(v["nas_path"]),
                "synology_open_url": build_synology_web_url(nas_path=str(v["nas_path"]), is_dir=False),
                "status": str(v["status"]),
                "author_name": v["author_name"],
                "manager_name": v["manager_name"],
                "controller_name": v["controller_name"],
                "request_id": v["request_id"],
                "published_at": _iso(v["published_at"]) or "",
                "archived_at": _iso(v["archived_at"]),
            }
            for v in ver_rows
        ],
        "share_links": [
            {
                "id": str(s["id"]),
                "document_id": str(s["document_id"]),
                "version_no": str(s["version_no"]),
                "recipient_org": str(s["recipient_org"]),
                "share_url": str(s["share_url"]),
                "share_password": str(s["share_password"]),
                "expires_at": _iso(s["expires_at"]) or "",
                "remark": s["remark"],
                "created_by_name": s["created_by_name"],
                "revoked_at": _iso(s["revoked_at"]),
                "is_active": bool(s["revoked_at"] is None and s["expires_at"] > now),
                "created_at": _iso(s["created_at"]) or "",
            }
            for s in share_rows
        ],
        "audits": [
            {
                "id": str(a["id"]),
                "document_id": a["document_id"],
                "request_id": a["request_id"],
                "actor_id": a["actor_id"],
                "actor_name": a["actor_name"],
                "action": str(a["action"]),
                "summary": a["summary"],
                "client_ip": a["client_ip"],
                "created_at": _iso(a["created_at"]) or "",
            }
            for a in audit_rows
        ],
    }


DEFAULT_PROJECT_COMPLETENESS_RULES: tuple[dict[str, Any], ...] = (
    {
        "id": "dmscr-contract",
        "rule_code": "COMP_CONTRACT",
        "name": "项目合同与技术协议",
        "business_line": "ALL",
        "project_subdir": "商务与合同",
        "keyword_patterns": ["合同", "协议", "标书", "技术规范", "技术要求"],
        "file_exts": [],
        "min_count": 1,
        "is_required": True,
        "sort_order": 10,
        "is_active": True,
        "description": "项目立项与技术边界基准文件（合同/技术协议/澄清纪要）",
    },
    {
        "id": "dmscr-cad-src",
        "rule_code": "COMP_CAD_SRC",
        "name": "工程原图归档（CAD / SolidWorks）",
        "business_line": "ALL",
        "project_subdir": "工程源图_CAD与SW",
        "keyword_patterns": [],
        "file_exts": [".dwg", ".dxf", ".sldprt", ".sldasm", ".slddrw"],
        "min_count": 1,
        "is_required": True,
        "sort_order": 20,
        "is_active": True,
        "description": "经评审移交归档的原生三维/二维工程源文件（严禁直接对外转发）",
    },
    {
        "id": "dmscr-pdf-pub",
        "rule_code": "COMP_PDF_PUB",
        "name": "正式发布图纸（PDF 交付版）",
        "business_line": "ALL",
        "project_subdir": "正式发布图纸_PDF",
        "keyword_patterns": [],
        "file_exts": [".pdf"],
        "min_count": 1,
        "is_required": True,
        "sort_order": 30,
        "is_active": True,
        "description": "供车间生产、采购及对外转发使用的标准 PDF 交付图纸",
    },
    {
        "id": "dmscr-bom",
        "rule_code": "COMP_BOM",
        "name": "项目 BOM 与采购清单",
        "business_line": "ALL",
        "project_subdir": "BOM与采购清单",
        "keyword_patterns": ["BOM", "清单", "明细", "采购"],
        "file_exts": [],
        "min_count": 1,
        "is_required": True,
        "sort_order": 40,
        "is_active": True,
        "description": "项目成套物料清单与关键外购件规格明细",
    },
    {
        "id": "dmscr-elec-pid",
        "rule_code": "COMP_ELEC_PID",
        "name": "系统原理图 / 电气控制图（PDF）",
        "business_line": "ALL",
        "project_subdir": "正式发布图纸_PDF",
        "keyword_patterns": ["原理", "电气", "管路", "接线", "P&ID"],
        "file_exts": [".pdf"],
        "min_count": 1,
        "is_required": False,
        "sort_order": 50,
        "is_active": True,
        "description": "建议齐套：消防系统管路原理图或电控柜接线原理图 PDF",
    },
    {
        "id": "dmscr-qa-fat",
        "rule_code": "COMP_QA_FAT",
        "name": "出厂检验报告 / 合格证（FAT）",
        "business_line": "ALL",
        "project_subdir": "质量与现场交付",
        "keyword_patterns": ["检验", "检测", "FAT", "合格证", "质检", "试压"],
        "file_exts": [],
        "min_count": 1,
        "is_required": True,
        "sort_order": 60,
        "is_active": True,
        "description": "设备出厂前耐压、联动及质检合格证明文件",
    },
    {
        "id": "dmscr-manual",
        "rule_code": "COMP_MANUAL",
        "name": "使用维护说明书 / 装箱清单",
        "business_line": "ALL",
        "project_subdir": "质量与现场交付",
        "keyword_patterns": ["说明", "手册", "装箱", "维护", "操作"],
        "file_exts": [],
        "min_count": 1,
        "is_required": False,
        "sort_order": 70,
        "is_active": True,
        "description": "建议齐套：随货发运的装箱清单及客户运维手册",
    },
    {
        "id": "dmscr-accept",
        "rule_code": "COMP_ACCEPTANCE",
        "name": "现场安装调试与终验收单（SAT）",
        "business_line": "ALL",
        "project_subdir": "质量与现场交付",
        "keyword_patterns": ["验收", "调试", "SAT", "交付", "签收"],
        "file_exts": [],
        "min_count": 1,
        "is_required": True,
        "sort_order": 80,
        "is_active": True,
        "description": "项目现场安装调试记录与客户签字盖章的终验收单",
    },
)


def _serialize_completeness_rule(r: Any) -> dict[str, Any]:
    return {
        "id": str(r["id"]),
        "rule_code": str(r["rule_code"]),
        "name": str(r["name"]),
        "business_line": str(r.get("business_line") or "ALL"),
        "project_subdir": str(r["project_subdir"]),
        "keyword_patterns": [
            str(x).strip() for x in _parse_json_obj(r.get("keyword_patterns"), []) if str(x).strip()
        ],
        "file_exts": [
            ("." + str(x).strip().lstrip(".")).lower()
            for x in _parse_json_obj(r.get("file_exts"), [])
            if str(x).strip()
        ],
        "min_count": max(1, int(r.get("min_count") or 1)),
        "is_required": bool(r.get("is_required", True)),
        "sort_order": int(r.get("sort_order") or 10),
        "is_active": bool(r.get("is_active", True)),
        "description": r.get("description"),
        "updated_by": r.get("updated_by"),
        "updated_at": _iso(r.get("updated_at")),
    }


async def list_project_completeness_rules(
    db: AsyncSession, *, active_only: bool = False
) -> list[dict[str, Any]]:
    """读取项目文档完备性检查标准（含 SAVEPOINT 降级兜底初始 8 项，绝不拖垮页面）。"""
    try:
        async with db.begin_nested():
            where = "WHERE is_active = true" if active_only else ""
            rows = (
                await db.execute(
                    text(
                        f"""
                        SELECT * FROM dms_project_completeness_rules
                        {where}
                        ORDER BY sort_order ASC, rule_code ASC
                        """
                    )
                )
            ).mappings().all()
    except Exception:
        logger.warning(
            "读取 dms_project_completeness_rules 失败（请确认已执行迁移 e5f6a7b8c9d1），已降级使用内置初始 8 项标准",
            exc_info=True,
        )
        return [
            dict(item)
            for item in DEFAULT_PROJECT_COMPLETENESS_RULES
            if (not active_only or item["is_active"])
        ]
    if not rows:
        return [
            dict(item)
            for item in DEFAULT_PROJECT_COMPLETENESS_RULES
            if (not active_only or item["is_active"])
        ]
    return [_serialize_completeness_rule(r) for r in rows]


async def update_project_completeness_rules(
    db: AsyncSession,
    *,
    items: list[dict[str, Any]],
    actor: dict[str, Any],
    client_ip: str | None = None,
) -> list[dict[str, Any]]:
    """管理员维护项目文档完备性检查规则列表（全量同步保存并记录审计日志）。"""
    if not _is_platform_admin(actor):
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="仅平台管理员 / 数字化部可调整项目完备性检查标准",
        )
    now = utc_now_naive()
    actor_name = str(actor.get("name") or actor.get("username") or "管理员")
    seen_codes: set[str] = set()
    normalized_items: list[dict[str, Any]] = []
    for idx, raw in enumerate(items):
        code = re.sub(r"[^A-Z0-9_-]+", "", str(raw.get("rule_code") or "").strip().upper())
        if not code:
            code = f"COMP_{idx + 1:02d}"
        if code in seen_codes:
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail=f"完备性规则编码重复：{code}",
            )
        seen_codes.add(code)
        subdir = str(raw.get("project_subdir") or "").strip()
        if subdir not in STANDARD_PROJECT_SUBDIRS:
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail=f"规则 {code} 的目标子目录无效：{subdir}",
            )
        kws = [str(k).strip() for k in (raw.get("keyword_patterns") or []) if str(k).strip()]
        exts = [
            ("." + str(e).strip().lstrip(".")).lower()
            for e in (raw.get("file_exts") or [])
            if str(e).strip()
        ]
        normalized_items.append(
            {
                "id": str(raw.get("id") or f"dmscr-{uuid.uuid4().hex[:14]}"),
                "rule_code": code,
                "name": str(raw.get("name") or code).strip()[:128],
                "business_line": str(raw.get("business_line") or "ALL").strip()[:64] or "ALL",
                "project_subdir": subdir,
                "keyword_patterns": kws[:20],
                "file_exts": exts[:20],
                "min_count": max(1, min(50, int(raw.get("min_count") or 1))),
                "is_required": bool(raw.get("is_required", True)),
                "sort_order": int(raw.get("sort_order") if raw.get("sort_order") is not None else (idx + 1) * 10),
                "is_active": bool(raw.get("is_active", True)),
                "description": (str(raw.get("description") or "").strip()[:500] or None),
            }
        )

    keep_codes = [it["rule_code"] for it in normalized_items]
    await db.execute(
        text("DELETE FROM dms_project_completeness_rules WHERE NOT (rule_code = ANY(:codes))"),
        {"codes": keep_codes},
    )
    for it in normalized_items:
        await db.execute(
            text(
                """
                INSERT INTO dms_project_completeness_rules (
                    id, rule_code, name, business_line, project_subdir,
                    keyword_patterns, file_exts, min_count, is_required,
                    sort_order, is_active, description, updated_by, updated_at
                ) VALUES (
                    :id, :code, :name, :bline, :sub,
                    CAST(:kws AS jsonb), CAST(:exts AS jsonb), :min_c, :req,
                    :sort_o, :active, :desc, :uby, :now
                )
                ON CONFLICT (rule_code) DO UPDATE SET
                    name = EXCLUDED.name,
                    business_line = EXCLUDED.business_line,
                    project_subdir = EXCLUDED.project_subdir,
                    keyword_patterns = EXCLUDED.keyword_patterns,
                    file_exts = EXCLUDED.file_exts,
                    min_count = EXCLUDED.min_count,
                    is_required = EXCLUDED.is_required,
                    sort_order = EXCLUDED.sort_order,
                    is_active = EXCLUDED.is_active,
                    description = EXCLUDED.description,
                    updated_by = EXCLUDED.updated_by,
                    updated_at = EXCLUDED.updated_at
                """
            ),
            {
                "id": it["id"],
                "code": it["rule_code"],
                "name": it["name"],
                "bline": it["business_line"],
                "sub": it["project_subdir"],
                "kws": json.dumps(it["keyword_patterns"], ensure_ascii=False),
                "exts": json.dumps(it["file_exts"], ensure_ascii=False),
                "min_c": it["min_count"],
                "req": it["is_required"],
                "sort_o": it["sort_order"],
                "active": it["is_active"],
                "desc": it["description"],
                "uby": actor_name,
                "now": now,
            },
        )
    await _write_audit(
        db,
        action="update_completeness_rules",
        summary=f"更新项目完备性检查标准（共 {len(normalized_items)} 项，其中必齐 {sum(1 for i in normalized_items if i['is_required'] and i['is_active'])} 项）",
        actor=actor,
        client_ip=client_ip,
    )
    await db.commit()
    return await list_project_completeness_rules(db, active_only=False)


async def reset_project_completeness_rules(
    db: AsyncSession,
    *,
    actor: dict[str, Any],
    client_ip: str | None = None,
) -> list[dict[str, Any]]:
    """一键恢复铁人消防成套项目 8 项初始完备性检查标准。"""
    return await update_project_completeness_rules(
        db,
        items=[dict(x) for x in DEFAULT_PROJECT_COMPLETENESS_RULES],
        actor=actor,
        client_ip=client_ip,
    )


def _evaluate_project_completeness(
    *,
    rules: list[dict[str, Any]],
    docs: list[dict[str, Any]],
    project_code: str,
    project_name: str,
    business_line: str,
) -> dict[str, Any]:
    """根据配置的完备性规则逐条核验单项目现行有效文档齐套情况。"""
    items: list[dict[str, Any]] = []
    req_total = 0
    req_met = 0
    opt_total = 0
    opt_met = 0
    missing_req: list[str] = []

    for rule in rules:
        if not rule.get("is_active", True):
            continue
        r_bline = str(rule.get("business_line") or "ALL")
        if r_bline != "ALL" and r_bline != business_line:
            continue

        r_sub = str(rule["project_subdir"])
        kws = [str(k).strip().lower() for k in (rule.get("keyword_patterns") or []) if str(k).strip()]
        exts = {
            ("." + str(e).strip().lstrip(".")).lower()
            for e in (rule.get("file_exts") or [])
            if str(e).strip()
        }
        min_cnt = max(1, int(rule.get("min_count") or 1))
        is_req = bool(rule.get("is_required", True))

        matched: list[dict[str, Any]] = []
        for d in docs:
            if str(d.get("project_subdir") or "") != r_sub:
                continue
            d_ext = str(d.get("file_ext") or "").lower()
            if exts and d_ext not in exts:
                continue
            if kws:
                haystack = f"{d.get('title') or ''} {d.get('file_name') or ''} {d.get('doc_code') or ''}".lower()
                if not any(kw in haystack for kw in kws):
                    continue
            matched.append(
                {
                    "id": str(d["id"]),
                    "doc_code": str(d["doc_code"]),
                    "title": str(d["title"]),
                    "current_version": str(d["current_version"]),
                    "file_name": str(d["file_name"]),
                    "synology_open_url": build_synology_web_url(nas_path=str(d["nas_path"]), is_dir=False),
                }
            )

        satisfied = len(matched) >= min_cnt
        if is_req:
            req_total += 1
            if satisfied:
                req_met += 1
            else:
                missing_req.append(str(rule["name"]))
        else:
            opt_total += 1
            if satisfied:
                opt_met += 1

        items.append(
            {
                "rule_code": str(rule["rule_code"]),
                "name": str(rule["name"]),
                "project_subdir": r_sub,
                "keyword_patterns": list(rule.get("keyword_patterns") or []),
                "file_exts": list(rule.get("file_exts") or []),
                "min_count": min_cnt,
                "matched_count": len(matched),
                "is_required": is_req,
                "satisfied": satisfied,
                "description": rule.get("description"),
                "matched_docs": matched[:10],
            }
        )

    rate = 100 if req_total == 0 else round((req_met / req_total) * 100)
    return {
        "project_code": project_code,
        "project_name": project_name,
        "business_line": business_line,
        "required_total": req_total,
        "required_met": req_met,
        "optional_total": opt_total,
        "optional_met": opt_met,
        "completion_rate": rate,
        "is_complete": req_met >= req_total,
        "missing_required_names": missing_req,
        "items": items,
    }


async def get_project_completeness_report(
    db: AsyncSession,
    *,
    project_code: str,
) -> dict[str, Any]:
    """获取单个项目的完整文档完备性检查报告。"""
    pcode = project_code.strip()
    rules = await list_project_completeness_rules(db, active_only=True)
    doc_rows = (
        await db.execute(
            text(
                """
                SELECT id, doc_code, title, current_version, file_name, file_ext,
                       nas_path, project_name, business_line, project_subdir
                FROM dms_documents
                WHERE root_zone = 'PROJ_项目交付主库'
                  AND status = 'active'
                  AND project_code = :pc
                ORDER BY updated_at DESC
                """
            ),
            {"pc": pcode},
        )
    ).mappings().all()
    docs = [dict(r) for r in doc_rows]
    pname = str(docs[0]["project_name"] or pcode) if docs else pcode
    bline = str(docs[0]["business_line"] or "储能_宁德项目") if docs else "储能_宁德项目"
    if not docs:
        try:
            er = (
                await db.execute(
                    text(
                        """
                        SELECT material_name FROM sync_ys_records
                        WHERE unit_key = 'master_project' AND doc_code = :pc
                        LIMIT 1
                        """
                    ),
                    {"pc": pcode},
                )
            ).mappings().first()
            if er and er.get("material_name"):
                pname = str(er["material_name"]).strip()
        except Exception:
            logger.debug("查询项目名称兜底跳过 project_code=%s", pcode, exc_info=True)
    report = _evaluate_project_completeness(
        rules=rules,
        docs=docs,
        project_code=pcode,
        project_name=pname,
        business_line=bline,
    )
    report.pop("missing_required_names", None)
    return report


async def list_project_summaries(db: AsyncSession) -> list[dict[str, Any]]:
    rules = await list_project_completeness_rules(db, active_only=True)
    doc_rows = (
        await db.execute(
            text(
                """
                SELECT id, doc_code, title, current_version, file_name, file_ext, nas_path,
                       project_code,
                       COALESCE(project_name, project_code) AS project_name,
                       COALESCE(business_line, '储能_宁德项目') AS business_line,
                       COALESCE(project_subdir, '正式发布图纸_PDF') AS project_subdir
                FROM dms_documents
                WHERE root_zone = 'PROJ_项目交付主库'
                  AND status = 'active'
                  AND project_code IS NOT NULL
                  AND project_code <> ''
                ORDER BY project_code DESC, updated_at DESC
                """
            )
        )
    ).mappings().all()

    proj_root = (settings.SYNOLOGY_PROJECT_ROOT or "/PROJ_项目交付主库").rstrip("/")
    by_proj: dict[str, dict[str, Any]] = {}
    docs_by_proj: dict[str, list[dict[str, Any]]] = {}
    for r in doc_rows:
        pcode = str(r["project_code"]).strip()
        pname = str(r["project_name"] or pcode).strip()
        bline = str(r["business_line"] or "储能_宁德项目").strip()
        sub = str(r["project_subdir"] or "正式发布图纸_PDF").strip()
        nas_proj_dir = f"{proj_root}/{bline}/{pcode}_{pname}"
        entry = by_proj.setdefault(
            pcode,
            {
                "project_code": pcode,
                "project_name": pname,
                "business_line": bline,
                "smb_source_hint": f"P:\\{bline}\\{pcode}_{pname}\\工程源图_CAD与SW",
                "synology_folder_url": build_synology_web_url(nas_path=nas_proj_dir, is_dir=True),
                "total_active_docs": 0,
                "subdir_counts": {s: 0 for s in STANDARD_PROJECT_SUBDIRS},
            },
        )
        entry["subdir_counts"][sub] = entry["subdir_counts"].get(sub, 0) + 1
        entry["total_active_docs"] += 1
        docs_by_proj.setdefault(pcode, []).append(dict(r))

    # 按实际读取群晖 NAS /PROJ_项目交付主库 下真实存在的业务线与项目目录（不再盲目塞 ERP 内部 YF 编号）
    eff_mode = (settings.SYNOLOGY_MODE or "mock").strip().lower()
    if eff_mode == "live":
        try:
            async with SynologyClient(mode="live") as syno:
                top_entries = await syno.list_folder(folder_path=proj_root, limit=100)
                subdir_set = set(STANDARD_PROJECT_SUBDIRS)
                scanned_lines = 0
                for top in top_entries:
                    if not top.get("isdir"):
                        continue
                    top_name = str(top.get("name") or "").strip()
                    top_path = str(top.get("path") or f"{proj_root}/{top_name}").strip()
                    if not top_name or top_name.startswith((".", "@", "#")):
                        continue
                    if scanned_lines >= 12:
                        break
                    scanned_lines += 1
                    try:
                        children = await syno.list_folder(folder_path=top_path, limit=200)
                    except (HTTPException, OSError, RuntimeError, ValueError) as sub_exc:
                        logger.debug("跳过无法列举的项目子目录 %s: %s", top_path, sub_exc)
                        continue
                    child_dirs = [
                        c
                        for c in children
                        if c.get("isdir")
                        and str(c.get("name") or "").strip()
                        and not str(c.get("name") or "").startswith((".", "@", "#"))
                    ]
                    child_names = {str(c.get("name") or "").strip() for c in child_dirs}
                    # 兼容 1 层项目目录（直接在 /PROJ_项目交付主库/<项目目录>/ 下放 5 大分区）
                    if child_names & subdir_set:
                        if "_" in top_name:
                            pcode, pname = top_name.split("_", 1)
                        else:
                            pcode, pname = top_name, top_name
                        pcode = pcode.strip()
                        pname = (pname or pcode).strip()
                        if pcode and pcode not in by_proj:
                            by_proj[pcode] = {
                                "project_code": pcode,
                                "project_name": pname,
                                "business_line": "项目主库",
                                "smb_source_hint": f"P:\\{top_name}\\工程源图_CAD与SW",
                                "synology_folder_url": build_synology_web_url(nas_path=top_path, is_dir=True),
                                "total_active_docs": 0,
                                "subdir_counts": {s: 0 for s in STANDARD_PROJECT_SUBDIRS},
                            }
                            docs_by_proj.setdefault(pcode, [])
                        continue
                    # 标准 2 层结构：/PROJ_项目交付主库/<业务线>/<项目目录>
                    for proj_dir in child_dirs:
                        dir_name = str(proj_dir.get("name") or "").strip()
                        dir_path = str(proj_dir.get("path") or f"{top_path}/{dir_name}").strip()
                        if "_" in dir_name:
                            pcode, pname = dir_name.split("_", 1)
                        else:
                            pcode, pname = dir_name, dir_name
                        pcode = pcode.strip()
                        pname = (pname or pcode).strip()
                        if pcode and pcode not in by_proj:
                            by_proj[pcode] = {
                                "project_code": pcode,
                                "project_name": pname,
                                "business_line": top_name,
                                "smb_source_hint": f"P:\\{top_name}\\{dir_name}\\工程源图_CAD与SW",
                                "synology_folder_url": build_synology_web_url(nas_path=dir_path, is_dir=True),
                                "total_active_docs": 0,
                                "subdir_counts": {s: 0 for s in STANDARD_PROJECT_SUBDIRS},
                            }
                            docs_by_proj.setdefault(pcode, [])
        except (HTTPException, OSError, RuntimeError, ValueError) as exc:
            logger.warning("读取群晖真实项目主库目录失败，仅展示已归档项目: %s", exc)

    for pcode, entry in by_proj.items():
        comp = _evaluate_project_completeness(
            rules=rules,
            docs=docs_by_proj.get(pcode, []),
            project_code=pcode,
            project_name=entry["project_name"],
            business_line=entry["business_line"],
        )
        entry["required_total"] = comp["required_total"]
        entry["required_met"] = comp["required_met"]
        entry["optional_total"] = comp["optional_total"]
        entry["optional_met"] = comp["optional_met"]
        entry["completion_rate"] = comp["completion_rate"]
        entry["missing_required_names"] = comp["missing_required_names"]

    return sorted(
        by_proj.values(),
        key=lambda item: (-int(item["total_active_docs"]), item["project_code"]),
    )


# ==================== 3. 提交纯 NAS 内部移交申请 & 两级审批执行 ====================

async def submit_transfer_request(
    db: AsyncSession,
    *,
    action_type: str,
    title: str,
    doc_code: str | None = None,
    root_zone: str,
    dept_name: str | None,
    business_line: str | None,
    project_code: str | None,
    project_name: str | None,
    project_subdir: str | None,
    category: str | None = None,
    target_subpath: str | None = None,
    ai_category: str | None,
    security_level: str,
    version_bump: str,
    change_reason: str,
    document_id: str | None,
    checkout_id: str | None,
    source_nas_path: str | None,
    auto_rename_to_standard: bool,
    manager_id: str | None,
    controller_id: str | None,
    suppress_notify: bool = False,
    batch_total: int | None = None,
    applicant: dict[str, Any],
    base_url: str,
    client_ip: str | None = None,
) -> dict[str, Any]:
    """提交 NAS 内部移交审核单（零文件上传至平台；从个人 home 移交至 INBOX 保留个人备份）。"""
    nas_username = await resolve_user_nas_username(db, applicant)
    homes_root = (settings.SYNOLOGY_HOMES_ROOT or "/homes").rstrip("/")
    my_home_prefix = f"{homes_root}/{nas_username}/"

    existing_doc: Any = None
    checkout_row: Any = None
    current_version: str | None = None
    eff_source_path = (source_nas_path or "").strip() or None

    if action_type == "upgrade":
        # 强约束：升版必须基于从正式区检出到个人 home 的修订草稿！
        if not checkout_id:
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail="升版必须先对正式文件点击「检出修订草稿」拷贝至个人 home 修改后再移交，严禁绕过正式版基线直接覆盖",
            )
        checkout_row = (
            await db.execute(
                text("SELECT * FROM dms_draft_checkouts WHERE id = :cid AND status = 'checked_out'"),
                {"cid": checkout_id},
            )
        ).mappings().first()
        if checkout_row is None:
            raise HTTPException(
                status_code=status.HTTP_404_NOT_FOUND,
                detail="关联的修订草稿检出记录不存在或已提交",
            )
        document_id = str(checkout_row["document_id"])
        version_bump = str(checkout_row["version_bump"])
        eff_source_path = str(checkout_row["draft_nas_path"])
        if source_nas_path and source_nas_path.strip() != eff_source_path:
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail=f"升版必须提交检出的指定草稿文件：{eff_source_path}",
            )

    if document_id:
        existing_doc = (
            await db.execute(text("SELECT * FROM dms_documents WHERE id = :id"), {"id": document_id})
        ).mappings().first()
        if existing_doc is None:
            raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="目标受控文档不存在")
        if str(existing_doc["status"]) != "active":
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail="该文档已处于作废状态，无法继续升版、作废或移交 AI",
            )
        title = title.strip() or str(existing_doc["title"])
        current_version = str(existing_doc["current_version"])
        if action_type in ("upgrade", "obsolete"):
            root_zone = str(existing_doc["root_zone"])
            dept_name = dept_name or existing_doc["dept_name"]
            business_line = business_line or existing_doc["business_line"]
            project_code = project_code or existing_doc["project_code"]
            project_name = project_name or existing_doc["project_name"]
            project_subdir = project_subdir or existing_doc["project_subdir"]
            security_level = security_level or str(existing_doc["security_level"])
        if action_type == "obsolete":
            eff_source_path = str(existing_doc["nas_path"])
        elif action_type == "to_ai":
            if str(existing_doc["security_level"]) == "confidential":
                raise HTTPException(
                    status_code=status.HTTP_400_BAD_REQUEST,
                    detail="核心机密文档严禁直接移交至 AI 知识语料库，请先脱敏处理并保存至个人 home 后再提审",
                )
            eff_source_path = str(existing_doc["nas_path"])
            root_zone = "AI_知识语料库"

    if action_type == "publish":
        if not eff_source_path or not eff_source_path.startswith(my_home_prefix):
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail=f"首次发布必须从您个人 home 目录（{my_home_prefix}）选择文件移交",
            )
    elif action_type == "to_ai":
        root_zone = "AI_知识语料库"
        if not existing_doc and (
            not eff_source_path or not eff_source_path.startswith(my_home_prefix)
        ):
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail="移交 AI 语料库请选择已有脱敏正式文件，或从个人 home 选择脱敏文件",
            )
    elif action_type == "obsolete" and not existing_doc:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="作废申请必须选择目标正式受控文档",
        )

    orig_file_name = Path(eff_source_path).name if eff_source_path else None
    req_id = f"dmsr-{uuid.uuid4().hex[:20]}"
    now = utc_now_naive()
    day_tag = (now + timedelta(hours=8)).strftime("%Y%m%d")
    req_no = f"DMS-{day_tag}-{secrets.token_hex(3).upper()}"

    eff_dept = (dept_name or applicant.get("dept_name") or "通用部门").strip()
    eff_subdir = (category or project_subdir or "").strip() or None
    existing_formal_dir = (
        str(Path(str(existing_doc["nas_path"])).parent)
        if existing_doc is not None and action_type in ("upgrade", "obsolete")
        else None
    )
    explicit_doc_code = normalize_doc_code(doc_code)
    if action_type in ("publish", "to_ai"):
        if explicit_doc_code:
            await _ensure_doc_code_unique(db, explicit_doc_code)
            final_doc_code = explicit_doc_code
        else:
            gen = await generate_next_doc_codes(
                db,
                root_zone="AI_知识语料库" if action_type == "to_ai" else root_zone,
                dept_name=eff_dept,
                project_code=project_code,
                project_subdir=eff_subdir,
                category=category,
                ai_category=ai_category,
                count=1,
            )
            final_doc_code = str(gen["items"][0]["doc_code"])
    else:
        final_doc_code = str(existing_doc["doc_code"]) if existing_doc is not None else explicit_doc_code

    check = validate_transfer_and_build_paths(
        action_type=action_type,
        title=title,
        doc_code=explicit_doc_code,
        root_zone=root_zone,
        dept_name=eff_dept,
        business_line=business_line,
        project_code=project_code,
        project_name=project_name,
        project_subdir=eff_subdir,
        category=category,
        target_subpath=target_subpath,
        existing_formal_dir=existing_formal_dir,
        ai_category=ai_category,
        current_version=current_version,
        version_bump=version_bump,
        source_nas_path=eff_source_path,
        original_file_name=orig_file_name,
        req_no=req_no,
    )
    if check["blocked_reason"]:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=check["blocked_reason"])
    if not check["folder_valid"]:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="目标目录校验未通过：" + "；".join(check["folder_issues"]),
        )
    if action_type in ("publish", "upgrade", "to_ai") and not check["naming_compliant"] and not auto_rename_to_standard:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=(
                "文件名不符合文控管理标准："
                + "；".join(check["naming_issues"])
                + f"（建议在群晖改为 {check['standardized_file_name']}，或勾选「移交时自动按规范重命名副本」）"
            ),
        )

    eff_mode = (settings.SYNOLOGY_MODE or "mock").strip().lower()
    file_size = 0
    mime_type = mimetypes.guess_type(orig_file_name or "")[0] or "application/octet-stream"
    inbox_nas_path: str | None = None

    # 纯 NAS 内部 Copy：home -> INBOX_待审交稿箱（保留个人 home 备份！）
    needs_inbox_copy = action_type in ("publish", "upgrade") or (
        action_type == "to_ai" and not existing_doc
    )
    if needs_inbox_copy and eff_source_path:
        inbox_folder = str(Path(check["inbox_nas_path"]).parent)
        inbox_target_name = Path(check["inbox_nas_path"]).name
        async with SynologyClient(mode=eff_mode) as syno:
            finfo = await syno.get_file_info(path=eff_source_path)
            if finfo is None or finfo.get("isdir"):
                raise HTTPException(
                    status_code=status.HTTP_404_NOT_FOUND,
                    detail=f"群晖源路径不存在或不是文件：{eff_source_path}",
                )
            # 移交待审前 512B 绿盾透明加密硬检测拦截（仅读前 512 字节，零流量）
            await _enforce_plaintext_or_raise(syno, nas_path=eff_source_path)
            file_size = int(finfo.get("size") or 0)
            await syno.copy_file(
                src_path=eff_source_path,
                dest_folder_path=inbox_folder,
                overwrite=True,
            )
            src_bn = Path(eff_source_path).name
            if src_bn != inbox_target_name:
                await syno.rename_file(
                    path=f"{inbox_folder.rstrip('/')}/{src_bn}",
                    new_name=inbox_target_name,
                )
        inbox_nas_path = check["inbox_nas_path"]
    elif existing_doc:
        file_size = int(existing_doc["file_size"] or 0)
        mime_type = existing_doc["mime_type"] or mime_type

    gov = await get_governance_settings(db)
    route_match_path = (
        str(existing_doc["nas_path"])
        if action_type == "obsolete" and existing_doc is not None
        else check["target_nas_path"]
    )
    req_manager, mgr_info, ctrl_info = await _validate_assignees_for_submit(
        db,
        gov=gov,
        action_type=action_type,
        manager_id=manager_id,
        controller_id=controller_id,
        target_nas_path=route_match_path,
    )
    init_status = "pending_manager" if req_manager else "pending_controller"
    init_mgr_status = "pending" if req_manager else "skipped"

    action_label = {
        "publish": "新文件发布移交",
        "upgrade": "修订稿升版移交",
        "obsolete": "文件作废封存",
        "to_ai": "移交 AI 知识语料库",
    }.get(action_type, action_type)

    first_notify_uid = mgr_info["dingtalk_userid"] if req_manager else ctrl_info["dingtalk_userid"]
    first_stage_label = "主管把关" if req_manager else "文控专员直审"

    if suppress_notify:
        notify_receipt: dict[str, Any] = {
            "channel": "dingtalk_work_card",
            "mode": (settings.DINGTALK_SYNC_MODE or "mock").strip().lower(),
            "status": "merged_into_batch",
            "recipients": [first_notify_uid] if first_notify_uid else [],
            "title": f"[文控待审] {action_label}：{title}",
            "sent_at": now.isoformat(),
        }
    else:
        is_batch_summary = bool(batch_total and batch_total > 1)
        card_title = (
            f"[文控待审] 批量{action_label}（共 {batch_total} 份）"
            if is_batch_summary
            else f"[文控待审] {action_label}：{title}"
        )
        batch_line = (
            f"- **本批提交份数**：共 **{batch_total} 份**（已合并为 1 条个人通知防刷屏）\n"
            if is_batch_summary
            else ""
        )
        notify_receipt = await send_dingtalk_work_card(
            dingtalk_userids=[first_notify_uid] if first_notify_uid else [],
            title=card_title,
            markdown_body=(
                f"### 文控移交待办（{first_stage_label}）\n"
                f"{batch_line}"
                f"- **最新单号**：{req_no}\n"
                f"- **文档**：{title}（`{check['proposed_version']}`）\n"
                f"- **发起人**：{applicant.get('name') or '员工'}\n"
                f"- **NAS 目标路径**：`{check['target_nas_path']}`\n"
                f"- **说明**：{change_reason}\n"
            ),
            action_title="前往平台一键审批",
            action_url=_platform_action_url(base_url, req_no),
        )

    await db.execute(
        text(
            """
            INSERT INTO dms_change_requests (
                id, req_no, doc_code, action_type, document_id, checkout_id, title, root_zone, dept_name,
                business_line, project_code, project_name, project_subdir, ai_category, security_level,
                current_version, proposed_version, version_bump, change_reason,
                source_nas_path, original_file_name, standardized_file_name, file_size, mime_type,
                inbox_nas_path, target_nas_path,
                applicant_id, applicant_name,
                manager_id, manager_name, manager_status,
                controller_id, controller_name, controller_status,
                dingtalk_notify_log, status, created_at, updated_at
            ) VALUES (
                :id, :req_no, :doc_code, :action_type, :document_id, :checkout_id, :title, :root_zone, :dept_name,
                :business_line, :project_code, :project_name, :project_subdir, :ai_category, :security_level,
                :current_version, :proposed_version, :version_bump, :change_reason,
                :src_path, :orig_fn, :std_fn, :file_size, :mime_type,
                :inbox_path, :target_path,
                :app_id, :app_name,
                :mgr_id, :mgr_name, :mgr_st,
                :ctrl_id, :ctrl_name, 'pending',
                CAST(:notify_log AS jsonb), :init_st, :now, :now
            )
            """
        ),
        {
            "id": req_id,
            "req_no": req_no,
            "doc_code": final_doc_code,
            "action_type": action_type,
            "document_id": document_id,
            "checkout_id": checkout_id,
            "title": title.strip(),
            "root_zone": root_zone,
            "dept_name": eff_dept,
            "business_line": business_line,
            "project_code": project_code,
            "project_name": project_name,
            "project_subdir": eff_subdir,
            "ai_category": ai_category,
            "security_level": security_level,
            "current_version": current_version,
            "proposed_version": check["proposed_version"],
            "version_bump": version_bump,
            "change_reason": change_reason.strip(),
            "src_path": eff_source_path,
            "orig_fn": orig_file_name,
            "std_fn": check["standardized_file_name"],
            "file_size": file_size,
            "mime_type": mime_type,
            "inbox_path": inbox_nas_path,
            "target_path": check["target_nas_path"],
            "app_id": str(applicant.get("id") or "unknown"),
            "app_name": str(applicant.get("name") or applicant.get("username") or "员工"),
            "mgr_id": mgr_info["id"],
            "mgr_name": mgr_info["name"],
            "mgr_st": init_mgr_status,
            "ctrl_id": ctrl_info["id"],
            "ctrl_name": ctrl_info["name"],
            "notify_log": json.dumps([notify_receipt], ensure_ascii=False),
            "init_st": init_status,
            "now": now,
        },
    )
    if checkout_id:
        await db.execute(
            text(
                """
                UPDATE dms_draft_checkouts
                SET status = 'submitted', request_id = :rid, updated_at = :now
                WHERE id = :cid
                """
            ),
            {"rid": req_id, "now": now, "cid": checkout_id},
        )
    await _write_audit(
        db,
        action="submit_transfer",
        summary=(
            f"提交{action_label} {req_no}：{eff_source_path} -> "
            f"{inbox_nas_path or check['target_nas_path']}（个人home备份保留）"
        ),
        actor=applicant,
        document_id=document_id,
        request_id=req_id,
        detail={"req_no": req_no, "action_type": action_type, "source": eff_source_path},
        client_ip=client_ip,
    )
    await db.commit()

    row = (
        await db.execute(text("SELECT * FROM dms_change_requests WHERE id = :id"), {"id": req_id})
    ).mappings().one()
    return _serialize_request(row)


async def list_change_requests(
    db: AsyncSession,
    *,
    viewer: dict[str, Any] | None = None,
    status_filter: str | None = None,
    applicant_id: str | None = None,
    assigned_user_id: str | None = None,
    q: str | None = None,
    page: int = 1,
    page_size: int | None = None,
    limit: int = 80,
) -> dict[str, Any]:
    conds = ["1=1"]
    eff_page = max(1, int(page))
    eff_size = max(1, min(200, int(page_size if page_size is not None else limit)))
    offset = (eff_page - 1) * eff_size
    params: dict[str, Any] = {"lim": eff_size, "off": offset}
    # 严格行级可见性隔离：管理员可见全部；其余用户仅可见「指派给本人审核」或「本人发起」的工单，无关人员一律不可见
    if viewer is not None and not _is_platform_admin(viewer):
        viewer_uid = str(viewer.get("id") or "")
        conds.append(
            "(applicant_id = :viewer_uid OR manager_id = :viewer_uid OR controller_id = :viewer_uid)"
        )
        params["viewer_uid"] = viewer_uid
    if status_filter and status_filter != "all":
        conds.append("status = :st")
        params["st"] = status_filter
    if applicant_id:
        conds.append("applicant_id = :aid")
        params["aid"] = applicant_id
    if assigned_user_id:
        conds.append(
            "((status = 'pending_manager' AND manager_id = :auid) "
            "OR (status = 'pending_controller' AND controller_id = :auid))"
        )
        params["auid"] = assigned_user_id
    if q and q.strip():
        conds.append(
            "(req_no ILIKE :q OR title ILIKE :q OR COALESCE(doc_code, '') ILIKE :q "
            "OR applicant_name ILIKE :q OR COALESCE(controller_name, '') ILIKE :q "
            "OR COALESCE(manager_name, '') ILIKE :q)"
        )
        params["q"] = f"%{q.strip()}%"
    where_sql = " AND ".join(conds)
    total = int(
        (
            await db.execute(
                text(f"SELECT COUNT(*) FROM dms_change_requests WHERE {where_sql}"),
                params,
            )
        ).scalar_one()
        or 0
    )
    rows = (
        await db.execute(
            text(
                f"""
                SELECT * FROM dms_change_requests
                WHERE {where_sql}
                ORDER BY
                    CASE status
                        WHEN 'pending_controller' THEN 0
                        WHEN 'pending_manager' THEN 1
                        ELSE 2
                    END ASC,
                    created_at DESC
                LIMIT :lim OFFSET :off
                """
            ),
            params,
        )
    ).mappings().all()
    return {
        "items": [_serialize_request(r) for r in rows],
        "total": total,
        "page": eff_page,
        "page_size": eff_size,
    }


async def manager_decide_request(
    db: AsyncSession,
    *,
    req_id: str,
    decision: str,
    comment: str | None,
    actor: dict[str, Any],
    base_url: str,
    client_ip: str | None = None,
) -> dict[str, Any]:
    row = (
        await db.execute(text("SELECT * FROM dms_change_requests WHERE id = :id"), {"id": req_id})
    ).mappings().first()
    if row is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="文控审批单不存在")
    if str(row["status"]) != "pending_manager":
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=f"当前工单状态为 {row['status']}，不在部门主管审批阶段",
        )

    actor_id = str(actor.get("id") or "")
    assigned_mgr_id = str(row["manager_id"] or "")
    if actor_id != assigned_mgr_id:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail=(
                f"您不是该工单指定的部门主管（当前指派给：{row['manager_name'] or assigned_mgr_id}）。"
                "如需代审或选错主管，请由管理员或原主管先执行「转委派」留痕后再审核。"
            ),
        )
    gov = await get_governance_settings(db)
    if not gov["allow_self_approve"] and actor_id == str(row["applicant_id"]):
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="当前已开启审批回避策略，不能审批本人提交的工单，请转委派给其他部门主管",
        )

    now = utc_now_naive()
    notify_log = _parse_json_obj(row["dingtalk_notify_log"], [])
    req_no = str(row["req_no"])
    title = str(row["title"])

    if decision == "reject":
        # 退回修改时，若关联了升版草稿检出记录，将其恢复为 checked_out 方便员工继续修订重提
        if row.get("checkout_id"):
            await db.execute(
                text(
                    "UPDATE dms_draft_checkouts SET status = 'checked_out', request_id = NULL, updated_at = :now WHERE id = :cid"
                ),
                {"now": now, "cid": str(row["checkout_id"])},
            )
        app_info = await _lookup_user_info(db, str(row["applicant_id"]))
        reject_reason = (comment or "").strip() or "请在个人 home 修订后重新移交"
        receipt = await send_dingtalk_work_card(
            dingtalk_userids=[app_info["dingtalk_userid"]] if app_info["dingtalk_userid"] else [],
            title=f"[文控退回] {title}",
            markdown_body=(
                f"### 您的文控移交单已被退回修改\n"
                f"- **单号**：{req_no}\n"
                f"- **文档**：{title}\n"
                f"- **退回人**：部门主管 {actor.get('name') or '主管'}\n"
                f"- **退回原因**：{reject_reason}\n"
                f"- **后续指引**：请在个人群晖 home 修订完成后重新发起移交\n"
            ),
            action_title="查看退回原因",
            action_url=_platform_action_url(base_url, req_no),
        )
        notify_log.append(receipt)
        await db.execute(
            text(
                """
                UPDATE dms_change_requests
                SET manager_id = COALESCE(manager_id, :mid),
                    manager_name = :mname,
                    manager_status = 'rejected',
                    manager_comment = :comment,
                    manager_decided_at = :now,
                    dingtalk_notify_log = CAST(:nlog AS jsonb),
                    status = 'rejected',
                    updated_at = :now
                WHERE id = :id
                """
            ),
            {
                "id": req_id,
                "mid": str(actor.get("id") or ""),
                "mname": str(actor.get("name") or "部门主管"),
                "comment": (comment or "").strip() or None,
                "nlog": json.dumps(notify_log, ensure_ascii=False),
                "now": now,
            },
        )
        await _write_audit(
            db,
            action="manager_reject",
            summary=f"部门主管退回 {req_no}：{comment or '请修订后重新移交'}",
            actor=actor,
            document_id=row["document_id"],
            request_id=req_id,
            client_ip=client_ip,
        )
        await db.commit()
        updated = (
            await db.execute(text("SELECT * FROM dms_change_requests WHERE id = :id"), {"id": req_id})
        ).mappings().one()
        return {
            "request": _serialize_request(updated),
            "document_id": updated["document_id"],
            "message": f"已退回 {req_no}（若为升版已自动恢复草稿检出状态，员工可继续修订重提）。",
        }

    ctrl_info = await _lookup_user_info(db, row["controller_id"])
    receipt = await send_dingtalk_work_card(
        dingtalk_userids=[ctrl_info["dingtalk_userid"]] if ctrl_info["dingtalk_userid"] else [],
        title=f"[待文控NAS移交] {title} ({row['proposed_version']})",
        markdown_body=(
            f"部门主管已审批通过 `{req_no}`，请文控专员三项合规核验后触发 NAS 自动原子移交。\n"
            f"- 目标目录：`{row['target_nas_path']}`"
        ),
        action_title="进入文控核验台",
        action_url=_platform_action_url(base_url, req_no),
    )
    notify_log.append(receipt)
    await db.execute(
        text(
            """
            UPDATE dms_change_requests
            SET manager_id = COALESCE(manager_id, :mid),
                manager_name = :mname,
                manager_status = 'approved',
                manager_comment = :comment,
                manager_decided_at = :now,
                dingtalk_notify_log = CAST(:nlog AS jsonb),
                status = 'pending_controller',
                updated_at = :now
            WHERE id = :id
            """
        ),
        {
            "id": req_id,
            "mid": str(actor.get("id") or ""),
            "mname": str(actor.get("name") or "部门主管"),
            "comment": (comment or "业务内容核验通过").strip(),
            "nlog": json.dumps(notify_log, ensure_ascii=False),
            "now": now,
        },
    )
    await _write_audit(
        db,
        action="manager_approve",
        summary=f"部门主管审批通过 {req_no}，流转至文控专员核验执行 NAS 移交",
        actor=actor,
        document_id=row["document_id"],
        request_id=req_id,
        client_ip=client_ip,
    )
    await db.commit()
    updated = (
        await db.execute(text("SELECT * FROM dms_change_requests WHERE id = :id"), {"id": req_id})
    ).mappings().one()
    return {
        "request": _serialize_request(updated),
        "document_id": updated["document_id"],
        "message": f"主管审批已通过，{req_no} 已转入文控专员待核验队列。",
    }


async def controller_decide_and_execute(
    db: AsyncSession,
    *,
    req_id: str,
    decision: str,
    comment: str | None,
    naming_ok: bool,
    version_ok: bool,
    security_ok: bool,
    actor: dict[str, Any],
    base_url: str,
    client_ip: str | None = None,
) -> dict[str, Any]:
    """文控专员三项合规核验 + 纯 NAS 内部原子移交（发布 / 升版替换 / 作废封存 / 移交 AI 语料库）。"""
    row = (
        await db.execute(text("SELECT * FROM dms_change_requests WHERE id = :id"), {"id": req_id})
    ).mappings().first()
    if row is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="文控审批单不存在")
    if str(row["status"]) != "pending_controller":
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=f"当前工单状态为 {row['status']}，尚未进入文控核验阶段",
        )

    actor_id = str(actor.get("id") or "")
    assigned_ctrl_id = str(row["controller_id"] or "")
    if actor_id != assigned_ctrl_id:
        if _is_platform_admin(actor):
            raise HTTPException(
                status_code=status.HTTP_403_FORBIDDEN,
                detail=(
                    f"管理员不能直接越权代审他人名下的文控单（当前归口文控：{row['controller_name'] or assigned_ctrl_id}）。"
                    "请先点击「转委派」明确转委派给您本人并填写委派原因留痕后再执行审核。"
                ),
            )
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail=f"文控专员仅可审核指派给本人的工单（当前归口文控：{row['controller_name'] or assigned_ctrl_id}）。",
        )
    gov = await get_governance_settings(db)
    is_self_approve = actor_id == str(row["applicant_id"])
    if not gov["allow_self_approve"] and is_self_approve:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="当前已开启审批回避策略，不能自审本人提交的工单，请点击「转委派」交由其他文控专员审核",
        )

    now = utc_now_naive()
    notify_log = _parse_json_obj(row["dingtalk_notify_log"], [])
    req_no = str(row["req_no"])
    title = str(row["title"])
    checklist = {
        "naming_ok": bool(naming_ok),
        "version_ok": bool(version_ok),
        "security_ok": bool(security_ok),
    }

    if decision == "reject":
        if row.get("checkout_id"):
            await db.execute(
                text(
                    "UPDATE dms_draft_checkouts SET status = 'checked_out', request_id = NULL, updated_at = :now WHERE id = :cid"
                ),
                {"now": now, "cid": str(row["checkout_id"])},
            )
        app_info = await _lookup_user_info(db, str(row["applicant_id"]))
        reject_reason = (comment or "").strip() or "请按文控命名/目录/加密规范修订后重提"
        receipt = await send_dingtalk_work_card(
            dingtalk_userids=[app_info["dingtalk_userid"]] if app_info["dingtalk_userid"] else [],
            title=f"[文控核验退回] {title}",
            markdown_body=(
                f"### 您的文控移交单已被文控退回修改\n"
                f"- **单号**：{req_no}\n"
                f"- **文档**：{title}\n"
                f"- **退回人**：文控专员 {actor.get('name') or '文控'}\n"
                f"- **退回原因**：{reject_reason}\n"
                f"- **后续指引**：请在个人群晖 home 修改后重新发起移交\n"
            ),
            action_title="查看退回说明",
            action_url=_platform_action_url(base_url, req_no),
        )
        notify_log.append(receipt)
        await db.execute(
            text(
                """
                UPDATE dms_change_requests
                SET controller_id = COALESCE(controller_id, :cid),
                    controller_name = :cname,
                    controller_status = 'rejected',
                    controller_comment = :comment,
                    checklist_json = CAST(:chk AS jsonb),
                    controller_decided_at = :now,
                    dingtalk_notify_log = CAST(:nlog AS jsonb),
                    status = 'rejected',
                    updated_at = :now
                WHERE id = :id
                """
            ),
            {
                "id": req_id,
                "cid": str(actor.get("id") or ""),
                "cname": str(actor.get("name") or "文控专员"),
                "comment": (comment or "").strip() or None,
                "chk": json.dumps(checklist, ensure_ascii=False),
                "nlog": json.dumps(notify_log, ensure_ascii=False),
                "now": now,
            },
        )
        await _write_audit(
            db,
            action="controller_reject",
            summary=f"文控专员退回 {req_no}：{comment or '未通过合规核验'}",
            actor=actor,
            document_id=row["document_id"],
            request_id=req_id,
            client_ip=client_ip,
        )
        await db.commit()
        updated = (
            await db.execute(text("SELECT * FROM dms_change_requests WHERE id = :id"), {"id": req_id})
        ).mappings().one()
        return {
            "request": _serialize_request(updated),
            "document_id": updated["document_id"],
            "message": f"文控专员已退回申请 {req_no}。",
        }

    if not (naming_ok and version_ok and security_ok):
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="请先勾选「命名规范、版本号递增、密级与目录归属」三项合规核验后再执行 NAS 移交",
        )

    action_type = str(row["action_type"])
    eff_mode = (settings.SYNOLOGY_MODE or "mock").strip().lower()
    today_tag = (now + timedelta(hours=8)).strftime("%Y%m%d")
    if str(row["root_zone"]) == "SUB_摩世勒独立区":
        archive_root = f"{_zone_root_path('SUB_摩世勒独立区')}/历史归档"
    else:
        archive_root = (settings.SYNOLOGY_ARCHIVE_ROOT or "/ARC_历史归档冷库").rstrip("/")

    result_doc_id: str | None = row["document_id"]
    exec_summary = ""

    if action_type == "publish":
        doc_id = f"dmsd-{uuid.uuid4().hex[:20]}"
        p_code = str(row["project_code"] or "").strip()
        code_prefix = p_code or _safe_segment(row["root_zone"].split("_", 1)[0], "DOC")
        doc_code = normalize_doc_code(row.get("doc_code")) or f"{code_prefix}-{secrets.token_hex(3).upper()}"
        std_fn = str(row["standardized_file_name"] or row["original_file_name"] or f"{title}_V1.0.pdf")
        target_path = str(row["target_nas_path"])
        target_folder = str(Path(target_path).parent)

        if eff_mode == "live" and row["inbox_nas_path"]:
            async with SynologyClient(mode="live") as syno:
                await syno.move_file(
                    src_path=str(row["inbox_nas_path"]),
                    dest_folder_path=target_folder,
                    overwrite=True,
                )
                moved_name = Path(str(row["inbox_nas_path"])).name
                if moved_name != std_fn:
                    await syno.rename_file(
                        path=f"{target_folder.rstrip('/')}/{moved_name}",
                        new_name=std_fn,
                    )

        smb_hint = None
        if str(row["root_zone"]) == "PROJ_项目交付主库" and p_code:
            bline = str(row["business_line"] or "储能_宁德项目")
            pname = str(row["project_name"] or "")
            pfolder = f"{p_code}_{pname}" if pname else p_code
            smb_hint = f"P:\\{bline}\\{pfolder}\\工程源图_CAD与SW"

        await db.execute(
            text(
                """
                INSERT INTO dms_documents (
                    id, doc_code, title, root_zone, dept_name, business_line,
                    project_code, project_name, project_subdir, current_version,
                    status, security_level, file_name, file_ext, file_size, mime_type,
                    nas_path, smb_source_hint,
                    owner_user_id, owner_name, controller_user_id, controller_name,
                    effective_at, created_at, updated_at
                ) VALUES (
                    :id, :doc_code, :title, :root_zone, :dept_name, :business_line,
                    :project_code, :project_name, :project_subdir, :ver,
                    'active', :sec, :fn, :ext, :fsize, :mime,
                    :nas_path, :smb_hint,
                    :owner_id, :owner_name, :ctrl_id, :ctrl_name,
                    :now, :now, :now
                )
                """
            ),
            {
                "id": doc_id,
                "doc_code": doc_code,
                "title": title,
                "root_zone": str(row["root_zone"]),
                "dept_name": row["dept_name"],
                "business_line": row["business_line"],
                "project_code": row["project_code"],
                "project_name": row["project_name"],
                "project_subdir": row["project_subdir"],
                "ver": str(row["proposed_version"]),
                "sec": str(row["security_level"]),
                "fn": std_fn,
                "ext": Path(std_fn).suffix.lower(),
                "fsize": int(row["file_size"] or 0),
                "mime": row["mime_type"],
                "nas_path": target_path,
                "smb_hint": smb_hint,
                "owner_id": str(row["applicant_id"]),
                "owner_name": str(row["applicant_name"]),
                "ctrl_id": str(actor.get("id") or ""),
                "ctrl_name": str(actor.get("name") or "文控专员"),
                "now": now,
            },
        )
        await db.execute(
            text(
                """
                INSERT INTO dms_document_versions (
                    id, document_id, version_no, version_type, change_summary,
                    file_name, file_size, mime_type, nas_path,
                    status, author_id, author_name, manager_id, manager_name,
                    controller_id, controller_name, request_id, published_at
                ) VALUES (
                    :vid, :doc_id, :ver, 'initial', :summary,
                    :fn, :fsize, :mime, :nas_path,
                    'current', :aid, :aname, :mid, :mname,
                    :cid, :cname, :rid, :now
                )
                """
            ),
            {
                "vid": f"dmsv-{uuid.uuid4().hex[:20]}",
                "doc_id": doc_id,
                "ver": str(row["proposed_version"]),
                "summary": str(row["change_reason"]),
                "fn": std_fn,
                "fsize": int(row["file_size"] or 0),
                "mime": row["mime_type"],
                "nas_path": target_path,
                "aid": str(row["applicant_id"]),
                "aname": str(row["applicant_name"]),
                "mid": row["manager_id"],
                "mname": row["manager_name"],
                "cid": str(actor.get("id") or ""),
                "cname": str(actor.get("name") or "文控专员"),
                "rid": req_id,
                "now": now,
            },
        )
        result_doc_id = doc_id
        exec_summary = f"[{eff_mode.upper()}] NAS 内部移交上架成功：{std_fn} -> {target_path}"

    elif action_type == "upgrade":
        doc_id = str(row["document_id"])
        old_doc = (
            await db.execute(text("SELECT * FROM dms_documents WHERE id = :id"), {"id": doc_id})
        ).mappings().one()
        old_nas_path = str(old_doc["nas_path"])
        old_fn = str(old_doc["file_name"])
        old_stem = Path(old_fn).stem
        old_ext = Path(old_fn).suffix
        rel_dir = str(Path(old_nas_path).parent).lstrip("/")
        archived_old_name = f"{old_stem}_已替代_{today_tag}{old_ext}"
        archive_folder = f"{archive_root}/历史替代版/{rel_dir}"
        archive_full_path = f"{archive_folder}/{archived_old_name}"

        new_std_fn = str(row["standardized_file_name"])
        new_target_path = str(row["target_nas_path"])
        new_target_folder = str(Path(new_target_path).parent)

        if eff_mode == "live":
            async with SynologyClient(mode="live") as syno:
                await syno.move_file(
                    src_path=old_nas_path,
                    dest_folder_path=archive_folder,
                    overwrite=True,
                )
                await syno.rename_file(
                    path=f"{archive_folder.rstrip('/')}/{old_fn}",
                    new_name=archived_old_name,
                )
                try:
                    await syno.move_file(
                        src_path=str(row["inbox_nas_path"]),
                        dest_folder_path=new_target_folder,
                        overwrite=True,
                    )
                    moved_new = Path(str(row["inbox_nas_path"])).name
                    if moved_new != new_std_fn:
                        await syno.rename_file(
                            path=f"{new_target_folder.rstrip('/')}/{moved_new}",
                            new_name=new_std_fn,
                        )
                except Exception:
                    await syno.move_file(
                        src_path=archive_full_path,
                        dest_folder_path=str(Path(old_nas_path).parent),
                        overwrite=True,
                    )
                    await syno.rename_file(
                        path=f"{str(Path(old_nas_path).parent).rstrip('/')}/{archived_old_name}",
                        new_name=old_fn,
                    )
                    raise

        await db.execute(
            text(
                """
                UPDATE dms_document_versions
                SET status = 'superseded',
                    nas_path = :arc_path,
                    file_name = :arc_fn,
                    archived_at = :now
                WHERE document_id = :doc_id AND status = 'current'
                """
            ),
            {"arc_path": archive_full_path, "arc_fn": archived_old_name, "now": now, "doc_id": doc_id},
        )
        await db.execute(
            text(
                """
                INSERT INTO dms_document_versions (
                    id, document_id, version_no, version_type, change_summary,
                    file_name, file_size, mime_type, nas_path,
                    status, author_id, author_name, manager_id, manager_name,
                    controller_id, controller_name, request_id, published_at
                ) VALUES (
                    :vid, :doc_id, :ver, :vtype, :summary,
                    :fn, :fsize, :mime, :nas_path,
                    'current', :aid, :aname, :mid, :mname,
                    :cid, :cname, :rid, :now
                )
                """
            ),
            {
                "vid": f"dmsv-{uuid.uuid4().hex[:20]}",
                "doc_id": doc_id,
                "ver": str(row["proposed_version"]),
                "vtype": str(row["version_bump"] or "minor"),
                "summary": str(row["change_reason"]),
                "fn": new_std_fn,
                "fsize": int(row["file_size"] or 0),
                "mime": row["mime_type"],
                "nas_path": new_target_path,
                "aid": str(row["applicant_id"]),
                "aname": str(row["applicant_name"]),
                "mid": row["manager_id"],
                "mname": row["manager_name"],
                "cid": str(actor.get("id") or ""),
                "cname": str(actor.get("name") or "文控专员"),
                "rid": req_id,
                "now": now,
            },
        )
        await db.execute(
            text(
                """
                UPDATE dms_documents
                SET current_version = :ver,
                    file_name = :fn,
                    file_ext = :ext,
                    file_size = :fsize,
                    mime_type = :mime,
                    nas_path = :nas_path,
                    controller_user_id = :ctrl_id,
                    controller_name = :ctrl_name,
                    effective_at = :now,
                    updated_at = :now
                WHERE id = :doc_id
                """
            ),
            {
                "ver": str(row["proposed_version"]),
                "fn": new_std_fn,
                "ext": Path(new_std_fn).suffix.lower(),
                "fsize": int(row["file_size"] or 0),
                "mime": row["mime_type"],
                "nas_path": new_target_path,
                "ctrl_id": str(actor.get("id") or ""),
                "ctrl_name": str(actor.get("name") or "文控专员"),
                "now": now,
                "doc_id": doc_id,
            },
        )
        result_doc_id = doc_id
        exec_summary = (
            f"[{eff_mode.upper()}] NAS 内部原子升版完成：旧版 {old_doc['current_version']} 已退入冷库 ({archived_old_name})，"
            f"新版 {row['proposed_version']} ({new_std_fn}) 已上架正式区"
        )

    elif action_type == "to_ai":
        # 移交 AI 知识语料库：NAS 内部 Copy（原正式区或个人 home 备份保留），在 AI_知识语料库 建立受控台账供 WeKnora 只读摄取
        ai_doc_id = f"dmsd-{uuid.uuid4().hex[:20]}"
        ai_doc_code = normalize_doc_code(row.get("doc_code")) or f"AI-{secrets.token_hex(3).upper()}"
        std_fn = str(row["standardized_file_name"] or row["original_file_name"] or f"{title}_V1.0.pdf")
        target_path = str(row["target_nas_path"])
        target_folder = str(Path(target_path).parent)
        src_for_ai = str(row["inbox_nas_path"] or row["source_nas_path"] or "")

        if eff_mode == "live" and src_for_ai:
            async with SynologyClient(mode="live") as syno:
                if row["inbox_nas_path"]:
                    await syno.move_file(
                        src_path=str(row["inbox_nas_path"]),
                        dest_folder_path=target_folder,
                        overwrite=True,
                    )
                else:
                    await syno.copy_file(
                        src_path=src_for_ai,
                        dest_folder_path=target_folder,
                        overwrite=True,
                    )
                moved_name = Path(src_for_ai).name
                if moved_name != std_fn:
                    await syno.rename_file(
                        path=f"{target_folder.rstrip('/')}/{moved_name}",
                        new_name=std_fn,
                    )

        await db.execute(
            text(
                """
                INSERT INTO dms_documents (
                    id, doc_code, title, root_zone, dept_name, project_subdir,
                    current_version, status, security_level, file_name, file_ext,
                    file_size, mime_type, nas_path,
                    owner_user_id, owner_name, controller_user_id, controller_name,
                    effective_at, created_at, updated_at
                ) VALUES (
                    :id, :doc_code, :title, 'AI_知识语料库', :dept_name, :ai_cat,
                    :ver, 'active', 'public', :fn, :ext,
                    :fsize, :mime, :nas_path,
                    :owner_id, :owner_name, :ctrl_id, :ctrl_name,
                    :now, :now, :now
                )
                """
            ),
            {
                "id": ai_doc_id,
                "doc_code": ai_doc_code,
                "title": title,
                "dept_name": row["dept_name"],
                "ai_cat": row.get("ai_category") or "脱敏标书与方案",
                "ver": str(row["proposed_version"]),
                "fn": std_fn,
                "ext": Path(std_fn).suffix.lower(),
                "fsize": int(row["file_size"] or 0),
                "mime": row["mime_type"],
                "nas_path": target_path,
                "owner_id": str(row["applicant_id"]),
                "owner_name": str(row["applicant_name"]),
                "ctrl_id": str(actor.get("id") or ""),
                "ctrl_name": str(actor.get("name") or "文控专员"),
                "now": now,
            },
        )
        await db.execute(
            text(
                """
                INSERT INTO dms_document_versions (
                    id, document_id, version_no, version_type, change_summary,
                    file_name, file_size, mime_type, nas_path,
                    status, author_id, author_name, manager_id, manager_name,
                    controller_id, controller_name, request_id, published_at
                ) VALUES (
                    :vid, :doc_id, :ver, 'ai_copy', :summary,
                    :fn, :fsize, :mime, :nas_path,
                    'current', :aid, :aname, :mid, :mname,
                    :cid, :cname, :rid, :now
                )
                """
            ),
            {
                "vid": f"dmsv-{uuid.uuid4().hex[:20]}",
                "doc_id": ai_doc_id,
                "ver": str(row["proposed_version"]),
                "summary": f"脱敏核验移交 AI 语料库：{row['change_reason']}",
                "fn": std_fn,
                "fsize": int(row["file_size"] or 0),
                "mime": row["mime_type"],
                "nas_path": target_path,
                "aid": str(row["applicant_id"]),
                "aname": str(row["applicant_name"]),
                "mid": row["manager_id"],
                "mname": row["manager_name"],
                "cid": str(actor.get("id") or ""),
                "cname": str(actor.get("name") or "文控专员"),
                "rid": req_id,
                "now": now,
            },
        )
        result_doc_id = ai_doc_id
        exec_summary = (
            f"[{eff_mode.upper()}] NAS 内部移交 AI 知识语料库完成：{target_path}（原正式文件保留，供 WeKnora 只读摄取）"
        )

    else:
        # obsolete：只移不删，NAS 内部直接移入 ARC_历史归档冷库/已作废文件 并追加 _已作废_YYYYMMDD
        doc_id = str(row["document_id"])
        old_doc = (
            await db.execute(text("SELECT * FROM dms_documents WHERE id = :id"), {"id": doc_id})
        ).mappings().one()
        old_nas_path = str(old_doc["nas_path"])
        old_fn = str(old_doc["file_name"])
        old_stem = Path(old_fn).stem
        old_ext = Path(old_fn).suffix
        rel_dir = str(Path(old_nas_path).parent).lstrip("/")
        obs_fn = f"{old_stem}_已作废_{today_tag}{old_ext}"
        obs_folder = f"{archive_root}/已作废文件/{rel_dir}"
        obs_full_path = f"{obs_folder}/{obs_fn}"

        if eff_mode == "live":
            async with SynologyClient(mode="live") as syno:
                await syno.move_file(
                    src_path=old_nas_path,
                    dest_folder_path=obs_folder,
                    overwrite=True,
                )
                await syno.rename_file(
                    path=f"{obs_folder.rstrip('/')}/{old_fn}",
                    new_name=obs_fn,
                )

        await db.execute(
            text(
                """
                UPDATE dms_document_versions
                SET status = 'obsolete',
                    nas_path = :obs_path,
                    file_name = :obs_fn,
                    archived_at = :now
                WHERE document_id = :doc_id AND status = 'current'
                """
            ),
            {"obs_path": obs_full_path, "obs_fn": obs_fn, "now": now, "doc_id": doc_id},
        )
        await db.execute(
            text(
                """
                UPDATE dms_documents
                SET status = 'obsolete',
                    nas_path = :obs_path,
                    file_name = :obs_fn,
                    obsoleted_at = :now,
                    obsolete_reason = :reason,
                    updated_at = :now
                WHERE id = :doc_id
                """
            ),
            {
                "obs_path": obs_full_path,
                "obs_fn": obs_fn,
                "reason": str(row["change_reason"]),
                "now": now,
                "doc_id": doc_id,
            },
        )
        result_doc_id = doc_id
        exec_summary = f"[{eff_mode.upper()}] NAS 内部作废封存完成（未物理删除）：移入 {obs_full_path}"

    if is_self_approve:
        exec_summary = f"{exec_summary} [自审标记]"

    app_info = await _lookup_user_info(db, str(row["applicant_id"]))
    done_receipt = await send_dingtalk_work_card(
        dingtalk_userids=[app_info["dingtalk_userid"]] if app_info["dingtalk_userid"] else [],
        title=f"[文控移交完成] {title} ({row['proposed_version']})",
        markdown_body=f"文控申请 `{req_no}` 已由 {actor.get('name')} 核验并在群晖 NAS 内完成移交：\n\n{exec_summary}",
        action_title="查看受控文档",
        action_url=_platform_action_url(base_url, req_no),
    )
    notify_log.append(done_receipt)

    await db.execute(
        text(
            """
            UPDATE dms_change_requests
            SET document_id = :doc_id,
                controller_id = COALESCE(controller_id, :cid),
                controller_name = :cname,
                controller_status = 'approved',
                controller_comment = :comment,
                checklist_json = CAST(:chk AS jsonb),
                controller_decided_at = :now,
                dingtalk_notify_log = CAST(:nlog AS jsonb),
                status = 'executed',
                execution_summary = :exec_sum,
                updated_at = :now
            WHERE id = :id
            """
        ),
        {
            "id": req_id,
            "doc_id": result_doc_id,
            "cid": str(actor.get("id") or ""),
            "cname": str(actor.get("name") or "文控专员"),
            "comment": (comment or "三项合规核验通过，NAS 内部移交完成").strip(),
            "chk": json.dumps(checklist, ensure_ascii=False),
            "nlog": json.dumps(notify_log, ensure_ascii=False),
            "exec_sum": exec_summary,
            "now": now,
        },
    )
    await _write_audit(
        db,
        action=f"execute_{action_type}",
        summary=exec_summary,
        actor=actor,
        document_id=result_doc_id,
        request_id=req_id,
        detail={"checklist": checklist},
        client_ip=client_ip,
    )
    await db.commit()

    updated = (
        await db.execute(text("SELECT * FROM dms_change_requests WHERE id = :id"), {"id": req_id})
    ).mappings().one()
    return {
        "request": _serialize_request(updated),
        "document_id": result_doc_id,
        "message": exec_summary,
    }


async def reassign_request_approver(
    db: AsyncSession,
    *,
    req_id: str,
    target_role: str,
    target_user_id: str,
    reason: str,
    actor: dict[str, Any],
    base_url: str,
    client_ip: str | None = None,
) -> dict[str, Any]:
    """明确转委派文控专员或部门主管（选错文控改派 / 请假转交 / 管理员明确转委派给自己代审均完整留痕）。"""
    row = (
        await db.execute(text("SELECT * FROM dms_change_requests WHERE id = :id"), {"id": req_id})
    ).mappings().first()
    if row is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="文控审批单不存在")

    cur_status = str(row["status"])
    if cur_status not in ("pending_manager", "pending_controller"):
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=f"工单当前状态为 {cur_status}，仅待审中的工单支持转委派",
        )

    actor_id = str(actor.get("id") or "")
    actor_name = str(actor.get("name") or actor.get("username") or "用户")
    is_admin = _is_platform_admin(actor)
    is_applicant = actor_id == str(row["applicant_id"])
    clean_target_id = target_user_id.strip()
    clean_reason = reason.strip()

    if target_role == "manager":
        if cur_status != "pending_manager":
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail="当前工单不在部门主管审批阶段，无需转委派部门主管",
            )
        cur_id = str(row["manager_id"] or "")
        cur_name = str(row["manager_name"] or cur_id or "未指定")
        if not (is_admin or is_applicant or actor_id == cur_id):
            raise HTTPException(
                status_code=status.HTTP_403_FORBIDDEN,
                detail="仅原指派主管、发起人本人或平台管理员可执行部门主管转委派",
            )
        if clean_target_id == cur_id:
            raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="新主管不能与当前主管相同")
        is_admin_takeover = is_admin and clean_target_id == actor_id
        if not is_admin_takeover and not await _user_has_role(db, clean_target_id, "dms_manager"):
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail="转委派目标人员不具备「部门主管 (dms_manager)」角色",
            )
        new_info = (
            {"id": actor_id, "name": actor_name, "dingtalk_userid": None}
            if is_admin_takeover and clean_target_id == "dev-admin"
            else await _lookup_user_info(db, clean_target_id)
        )
        col_id, col_name, role_label = "manager_id", "manager_name", "部门主管"
    else:
        cur_id = str(row["controller_id"] or "")
        cur_name = str(row["controller_name"] or cur_id or "未指定")
        if not (is_admin or is_applicant or actor_id == cur_id):
            raise HTTPException(
                status_code=status.HTTP_403_FORBIDDEN,
                detail="仅当前指派文控专员、发起人本人或平台管理员可执行文控转委派",
            )
        if clean_target_id == cur_id:
            raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="新文控专员不能与当前文控相同")
        is_admin_takeover = is_admin and clean_target_id == actor_id
        if not is_admin_takeover and not await _user_has_role(db, clean_target_id, "dms_controller"):
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail="转委派目标人员不具备「文控专员 (dms_controller)」角色",
            )
        new_info = (
            {"id": actor_id, "name": actor_name, "dingtalk_userid": None}
            if is_admin_takeover and clean_target_id == "dev-admin"
            else await _lookup_user_info(db, clean_target_id)
        )
        col_id, col_name, role_label = "controller_id", "controller_name", "文控专员"

    now = utc_now_naive()
    delegation_log = _parse_json_obj(row.get("delegation_log"), [])
    notify_log = _parse_json_obj(row["dingtalk_notify_log"], [])
    delegation_entry = {
        "at": now.isoformat(),
        "role": target_role,
        "from_id": cur_id,
        "from_name": cur_name,
        "to_id": new_info["id"],
        "to_name": new_info["name"],
        "by_id": actor_id,
        "by_name": actor_name,
        "is_admin_takeover": is_admin_takeover,
        "reason": clean_reason,
    }
    delegation_log.append(delegation_entry)

    takeover_tag = "（管理员明确转委派代审）" if is_admin_takeover else ""
    req_no = str(row["req_no"])
    title = str(row["title"])
    receipt = await send_dingtalk_work_card(
        dingtalk_userids=[new_info["dingtalk_userid"]] if new_info["dingtalk_userid"] else [],
        title=f"[文控转委派] {title} ({req_no})",
        markdown_body=(
            f"### {role_label}转委派通知{takeover_tag}\n"
            f"- **单号**：{req_no}\n"
            f"- **原{role_label}**：{cur_name} → **新{role_label}**：{new_info['name']}\n"
            f"- **操作人**：{actor_name}\n"
            f"- **转委派原因**：{clean_reason}\n"
        ),
        action_title="前往平台审核",
        action_url=_platform_action_url(base_url, req_no),
    )
    notify_log.append(receipt)

    await db.execute(
        text(
            f"""
            UPDATE dms_change_requests
            SET {col_id} = :new_id,
                {col_name} = :new_name,
                delegation_log = CAST(:dlog AS jsonb),
                dingtalk_notify_log = CAST(:nlog AS jsonb),
                updated_at = :now
            WHERE id = :id
            """
        ),
        {
            "id": req_id,
            "new_id": new_info["id"],
            "new_name": new_info["name"],
            "dlog": json.dumps(delegation_log, ensure_ascii=False),
            "nlog": json.dumps(notify_log, ensure_ascii=False),
            "now": now,
        },
    )
    summary = (
        f"将 {req_no} 的{role_label}由 {cur_name} 转委派给 {new_info['name']}{takeover_tag}："
        f"{clean_reason}"
    )
    await _write_audit(
        db,
        action=f"reassign_{target_role}",
        summary=summary,
        actor=actor,
        document_id=row["document_id"],
        request_id=req_id,
        detail=delegation_entry,
        client_ip=client_ip,
    )
    await db.commit()
    updated = (
        await db.execute(text("SELECT * FROM dms_change_requests WHERE id = :id"), {"id": req_id})
    ).mappings().one()
    return {
        "request": _serialize_request(updated),
        "document_id": updated["document_id"],
        "message": f"转委派成功：{summary}",
    }


async def withdraw_request(
    db: AsyncSession,
    *,
    req_id: str,
    actor: dict[str, Any],
    client_ip: str | None = None,
) -> dict[str, Any]:
    """发起人（或管理员）在待审前撤回申请；若关联升版草稿检出记录，自动恢复 checked_out 方便修订重提。"""
    row = (
        await db.execute(text("SELECT * FROM dms_change_requests WHERE id = :id"), {"id": req_id})
    ).mappings().first()
    if row is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="文控审批单不存在")
    if str(row["status"]) not in ("pending_manager", "pending_controller"):
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=f"当前工单状态为 {row['status']}，已完结工单不可撤回",
        )
    actor_id = str(actor.get("id") or "")
    if actor_id != str(row["applicant_id"]) and not _is_platform_admin(actor):
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="仅发起人本人或平台管理员可撤回待审申请",
        )
    now = utc_now_naive()
    if row.get("checkout_id"):
        await db.execute(
            text(
                "UPDATE dms_draft_checkouts SET status = 'checked_out', request_id = NULL, updated_at = :now WHERE id = :cid"
            ),
            {"now": now, "cid": str(row["checkout_id"])},
        )
    await db.execute(
        text(
            "UPDATE dms_change_requests SET status = 'withdrawn', updated_at = :now WHERE id = :id"
        ),
        {"id": req_id, "now": now},
    )
    await _write_audit(
        db,
        action="withdraw_request",
        summary=f"撤回待审申请 {row['req_no']}（{row['title']}）",
        actor=actor,
        document_id=row["document_id"],
        request_id=req_id,
        client_ip=client_ip,
    )
    await db.commit()
    updated = (
        await db.execute(text("SELECT * FROM dms_change_requests WHERE id = :id"), {"id": req_id})
    ).mappings().one()
    return {
        "request": _serialize_request(updated),
        "document_id": updated["document_id"],
        "message": f"已撤回申请 {row['req_no']}（若为升版修订已自动恢复草稿检出态）。",
    }


async def create_controlled_share_link(
    db: AsyncSession,
    *,
    doc_id: str,
    recipient_org: str,
    expires_days: int,
    password: str | None,
    remark: str | None,
    actor: dict[str, Any],
    client_ip: str | None = None,
) -> dict[str, Any]:
    doc_row = (
        await db.execute(text("SELECT * FROM dms_documents WHERE id = :id"), {"id": doc_id})
    ).mappings().first()
    if doc_row is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="文档不存在")
    if str(doc_row["status"]) != "active":
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="已作废文档严禁对外分享，请仅外发最新现行受控版",
        )
    doc_ext = str(doc_row.get("file_ext") or Path(str(doc_row["file_name"])).suffix).lower()
    if doc_ext in _BLOCKED_CAD_SOURCE_EXTS or str(doc_row.get("project_subdir") or "") == "工程源图_CAD与SW":
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=(
                f"工程原图（{doc_ext or 'CAD/SW'}）严禁直接对外转发！"
                "外部转发必须使用对应的 PDF 正式发布版，请先移交或自动生成 PDF 发布图后再创建受控外发链接。"
            ),
        )

    now = utc_now_naive()
    expires_at = now + timedelta(days=max(1, min(30, int(expires_days))))
    date_exp_str = (expires_at + timedelta(hours=8)).strftime("%Y-%m-%d")
    eff_pwd = (password or "").strip() or f"{secrets.randbelow(900000) + 100000}"

    eff_mode = (settings.SYNOLOGY_MODE or "mock").strip().lower()
    async with SynologyClient(mode=eff_mode) as syno:
        share_url = await syno.create_share_link(
            path=str(doc_row["nas_path"]),
            password=eff_pwd,
            date_expired=date_exp_str,
        )

    link_id = f"dmss-{uuid.uuid4().hex[:20]}"
    await db.execute(
        text(
            """
            INSERT INTO dms_share_links (
                id, document_id, version_no, recipient_org, share_url, share_password,
                expires_at, remark, created_by, created_by_name, created_at
            ) VALUES (
                :id, :doc_id, :ver, :org, :url, :pwd,
                :exp, :remark, :uid, :uname, :now
            )
            """
        ),
        {
            "id": link_id,
            "doc_id": doc_id,
            "ver": str(doc_row["current_version"]),
            "org": recipient_org.strip(),
            "url": share_url,
            "pwd": eff_pwd,
            "exp": expires_at,
            "remark": (remark or "").strip() or None,
            "uid": str(actor.get("id") or ""),
            "uname": str(actor.get("name") or "员工"),
            "now": now,
        },
    )
    await _write_audit(
        db,
        action="share_create",
        summary=f"生成群晖受控外发链接：{doc_row['file_name']} -> {recipient_org}（有效至 {date_exp_str}）",
        actor=actor,
        document_id=doc_id,
        client_ip=client_ip,
    )
    await db.commit()

    return {
        "id": link_id,
        "document_id": doc_id,
        "version_no": str(doc_row["current_version"]),
        "recipient_org": recipient_org.strip(),
        "share_url": share_url,
        "share_password": eff_pwd,
        "expires_at": expires_at.isoformat(),
        "remark": (remark or "").strip() or None,
        "created_by_name": str(actor.get("name") or "员工"),
        "revoked_at": None,
        "is_active": True,
        "created_at": now.isoformat(),
    }


async def revoke_share_link(
    db: AsyncSession,
    *,
    link_id: str,
    actor: dict[str, Any],
    client_ip: str | None = None,
) -> dict[str, Any]:
    now = utc_now_naive()
    row = (
        await db.execute(
            text(
                """
                UPDATE dms_share_links
                SET revoked_at = :now
                WHERE id = :id AND revoked_at IS NULL
                RETURNING id, document_id, recipient_org
                """
            ),
            {"id": link_id, "now": now},
        )
    ).mappings().first()
    if row is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="分享链接不存在或已吊销")
    await _write_audit(
        db,
        action="share_revoke",
        summary=f"提前吊销受控外发链接（接收方：{row['recipient_org']}）",
        actor=actor,
        document_id=str(row["document_id"]),
        client_ip=client_ip,
    )
    await db.commit()
    return {"ok": True, "message": "已吊销该外发分享链接"}


async def trigger_cad_pdf_render(
    db: AsyncSession,
    *,
    doc_id: str,
    actor: dict[str, Any],
    client_ip: str | None = None,
) -> dict[str, Any]:
    """为已归档工程原图触发自动生成 PDF 发布版（配置内网 CAD/SW 渲染节点则自动派发，否则引导手动移交 PDF）。"""
    import httpx

    doc_row = (
        await db.execute(text("SELECT * FROM dms_documents WHERE id = :id"), {"id": doc_id})
    ).mappings().first()
    if doc_row is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="受控文档不存在")
    if str(doc_row["status"]) != "active":
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="已作废文档不支持生成 PDF 发布版")

    doc_ext = str(doc_row.get("file_ext") or Path(str(doc_row["file_name"])).suffix).lower()
    if doc_ext not in _BLOCKED_CAD_SOURCE_EXTS and str(doc_row.get("project_subdir") or "") != "工程源图_CAD与SW":
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="仅工程原图（.DWG/.DXF/.SLDPRT/.SLDASM/.SLDDRW）需要触发自动转 PDF",
        )

    hook_url = (settings.DMS_CAD_TO_PDF_HOOK_URL or "").strip()
    if hook_url:
        headers: dict[str, str] = {"Content-Type": "application/json"}
        token = (settings.DMS_CAD_TO_PDF_HOOK_TOKEN or "").strip()
        if token:
            headers["Authorization"] = f"Bearer {token}"
        payload = {
            "document_id": str(doc_row["id"]),
            "doc_code": str(doc_row["doc_code"]),
            "title": str(doc_row["title"]),
            "source_nas_path": str(doc_row["nas_path"]),
            "file_name": str(doc_row["file_name"]),
            "project_code": doc_row.get("project_code"),
            "project_name": doc_row.get("project_name"),
            "business_line": doc_row.get("business_line"),
            "target_pdf_subdir": "正式发布图纸_PDF",
            "requested_by": str(actor.get("name") or actor.get("username") or "员工"),
        }
        try:
            async with httpx.AsyncClient(timeout=15.0, trust_env=False) as client:
                resp = await client.post(hook_url, json=payload, headers=headers)
                resp.raise_for_status()
        except Exception as exc:
            raise HTTPException(
                status_code=status.HTTP_502_BAD_GATEWAY,
                detail=f"调用内网 CAD 自动转 PDF 节点失败：{exc}",
            ) from exc
        await _write_audit(
            db,
            action="cad_pdf_render_dispatched",
            summary=f"已向内网 CAD 渲染节点派发自动转 PDF 任务：{doc_row['file_name']}",
            actor=actor,
            document_id=doc_id,
            client_ip=client_ip,
        )
        await db.commit()
        return {
            "mode": "hook_dispatched",
            "document_id": str(doc_row["id"]),
            "doc_code": str(doc_row["doc_code"]),
            "source_file_name": str(doc_row["file_name"]),
            "target_pdf_subdir": "正式发布图纸_PDF",
            "message": f"已派发内网 CAD/SW 渲染节点自动生成「{doc_row['title']}」的 PDF 发布版，生成后将进入待审交稿箱。",
        }

    await _write_audit(
        db,
        action="cad_pdf_render_manual_hint",
        summary=f"请求生成 PDF 发布版（当前未接入内网自动渲染节点，引导通过移交上架 PDF）：{doc_row['file_name']}",
        actor=actor,
        document_id=doc_id,
        client_ip=client_ip,
    )
    await db.commit()
    return {
        "mode": "manual_transfer_fallback",
        "document_id": str(doc_row["id"]),
        "doc_code": str(doc_row["doc_code"]),
        "source_file_name": str(doc_row["file_name"]),
        "target_pdf_subdir": "正式发布图纸_PDF",
        "message": (
            "当前尚未接入内网 Windows CAD/SW 自动转 PDF 服务（环境变量 DMS_CAD_TO_PDF_HOOK_URL 留空）；"
            "请先在本地导出 PDF 后，直接点下方按钮移交至「正式发布图纸_PDF」即可对外转发。"
        ),
    }


async def list_recent_audits(db: AsyncSession, *, limit: int = 50) -> list[dict[str, Any]]:
    rows = (
        await db.execute(
            text(
                """
                SELECT id, document_id, request_id, actor_id, actor_name,
                       action, summary, client_ip, created_at
                FROM dms_audit_logs
                ORDER BY created_at DESC
                LIMIT :lim
                """
            ),
            {"lim": max(1, min(200, int(limit)))},
        )
    ).mappings().all()
    return [
        {
            "id": str(r["id"]),
            "document_id": r["document_id"],
            "request_id": r["request_id"],
            "actor_id": r["actor_id"],
            "actor_name": r["actor_name"],
            "action": str(r["action"]),
            "summary": r["summary"],
            "client_ip": r["client_ip"],
            "created_at": _iso(r["created_at"]) or "",
        }
        for r in rows
    ]



async def remind_pending_request(
    db: AsyncSession,
    *,
    req_id: str,
    actor: dict[str, Any],
    base_url: str,
    client_ip: str | None = None,
) -> dict[str, Any]:
    """发起人或管理员手动一键催办当前待审人（推送钉钉个人工作通知卡片并写入通知记录）。"""
    row = (
        await db.execute(text("SELECT * FROM dms_change_requests WHERE id = :id"), {"id": req_id})
    ).mappings().first()
    if row is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="文控审批单不存在")

    cur_status = str(row["status"])
    if cur_status not in ("pending_manager", "pending_controller"):
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="该工单已不在待审状态，无需催办",
        )

    actor_id = str(actor.get("id") or "")
    actor_name = str(actor.get("name") or actor.get("username") or "管理员")
    is_admin = _is_platform_admin(actor)
    if not (is_admin or actor_id == str(row["applicant_id"])):
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="仅发起人本人或平台管理员可发送催办通知",
        )

    if cur_status == "pending_manager":
        target_uid = str(row["manager_id"] or "")
        stage_label = "部门主管审批"
    else:
        target_uid = str(row["controller_id"] or "")
        stage_label = "归口文控核验"

    if not target_uid:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=f"该工单尚未指定{stage_label}人，请先执行「明确转委派」指定处理人",
        )

    target_info = await _lookup_user_info(db, target_uid)
    raw_notify = _parse_json_obj(row.get("dingtalk_notify_log"), [])
    notify_log = [x for x in raw_notify if isinstance(x, dict)] if isinstance(raw_notify, list) else []
    raw_deleg = _parse_json_obj(row.get("delegation_log"), [])
    deleg_log = [x for x in raw_deleg if isinstance(x, dict)] if isinstance(raw_deleg, list) else []
    wait_hours, _, rem_cnt, _, _ = _compute_pending_timing(row, notify_log, deleg_log)

    now = utc_now_naive()
    req_no = str(row["req_no"])
    title = str(row["title"])
    receipt = await send_dingtalk_work_card(
        dingtalk_userids=[target_info["dingtalk_userid"]] if target_info["dingtalk_userid"] else [],
        title=f"[文控催办] 请尽快处理（已等待 {wait_hours:.1f} 小时）：{title}",
        markdown_body=(
            f"### 文控待审催办提醒（{stage_label}）\n"
            f"- **单号**：{req_no}\n"
            f"- **文档**：{title}\n"
            f"- **发起人**：{row['applicant_name']}\n"
            f"- **当前待审人**：{target_info['name']}\n"
            f"- **已等待时长**：**{wait_hours:.1f} 小时**\n"
            f"- **催办发起**：{actor_name}\n"
        ),
        action_title="立即前往平台审核",
        action_url=_platform_action_url(base_url, req_no),
    )
    receipt_entry = {
        **receipt,
        "event_type": "manual_reminder",
        "stage": stage_label,
        "recipient_id": target_uid,
        "recipient_name": target_info["name"],
        "waiting_hours": wait_hours,
        "triggered_by": actor_name,
        "sent_at": now.isoformat(),
    }
    notify_log.append(receipt_entry)
    await db.execute(
        text(
            """
            UPDATE dms_change_requests
            SET dingtalk_notify_log = CAST(:nlog AS jsonb),
                updated_at = :now
            WHERE id = :id
            """
        ),
        {"id": req_id, "nlog": json.dumps(notify_log, ensure_ascii=False), "now": now},
    )
    await _write_audit(
        db,
        action="remind_approval",
        summary=(
            f"{actor_name} 催办工单 {req_no} 的{stage_label}人 {target_info['name']}"
            f"（已等待 {wait_hours:.1f} 小时，钉钉状态={receipt.get('status')}）"
        ),
        actor=actor,
        request_id=req_id,
        client_ip=client_ip,
    )
    await db.commit()
    return {
        "req_id": req_id,
        "req_no": req_no,
        "recipient_name": target_info["name"] or target_uid,
        "waiting_hours": wait_hours,
        "reminder_count": rem_cnt + 1,
        "receipt": receipt_entry,
        "message": (
            f"已向 {target_info['name']} 发送钉钉催办卡片（当前已等待 {wait_hours:.1f} 小时）"
            if receipt.get("status") in ("sent", "mock_logged")
            else f"已记录催办（{target_info['name']}），但钉钉未实际推送：{receipt.get('error') or receipt.get('status')}"
        ),
    }


async def run_overdue_approval_reminders(
    db: AsyncSession,
    *,
    hours_threshold: int | None = None,
    base_url: str | None = None,
) -> dict[str, Any]:
    """扫描所有超时未审工单（默认 >= 24 小时且距上次催办 >= 24 小时），自动再次推送钉钉个人工作通知卡片。"""
    threshold = max(1, int(hours_threshold if hours_threshold is not None else settings.DMS_OVERDUE_REMINDER_HOURS))
    max_reminders = max(1, int(settings.DMS_OVERDUE_MAX_REMINDERS or 7))
    eff_base = (base_url or settings.PLATFORM_PUBLIC_URL or "http://127.0.0.1:18080").strip()
    now = utc_now_naive()

    rows = (
        await db.execute(
            text(
                """
                SELECT * FROM dms_change_requests
                WHERE status IN ('pending_manager', 'pending_controller')
                ORDER BY created_at ASC
                LIMIT 200
                """
            )
        )
    ).mappings().all()

    overdue_found = 0
    reminded_count = 0
    skipped_recent = 0
    details: list[dict[str, Any]] = []

    for row in rows:
        raw_notify = _parse_json_obj(row.get("dingtalk_notify_log"), [])
        notify_log = [x for x in raw_notify if isinstance(x, dict)] if isinstance(raw_notify, list) else []
        raw_deleg = _parse_json_obj(row.get("delegation_log"), [])
        deleg_log = [x for x in raw_deleg if isinstance(x, dict)] if isinstance(raw_deleg, list) else []
        wait_hours, _, rem_cnt, _, last_rem_dt = _compute_pending_timing(row, notify_log, deleg_log)
        if wait_hours < float(threshold):
            continue

        overdue_found += 1
        if rem_cnt >= max_reminders:
            skipped_recent += 1
            continue
        if last_rem_dt is not None:
            since_last_hours = (now - last_rem_dt).total_seconds() / 3600.0
            if since_last_hours < float(threshold):
                skipped_recent += 1
                continue

        cur_status = str(row["status"])
        if cur_status == "pending_manager":
            target_uid = str(row.get("manager_id") or "")
            stage_label = "部门主管审批"
        else:
            target_uid = str(row.get("controller_id") or "")
            stage_label = "归口文控核验"

        if not target_uid:
            continue

        target_info = await _lookup_user_info(db, target_uid)
        req_id = str(row["id"])
        req_no = str(row["req_no"])
        title = str(row["title"])
        receipt = await send_dingtalk_work_card(
            dingtalk_userids=[target_info["dingtalk_userid"]] if target_info["dingtalk_userid"] else [],
            title=f"[文控超时 {int(wait_hours)}h 再次提醒] 请审核：{title}",
            markdown_body=(
                f"### 文控审批超时自动提醒（已超 {threshold} 小时未处理）\n"
                f"- **单号**：{req_no}\n"
                f"- **文档**：{title}\n"
                f"- **发起人**：{row['applicant_name']}\n"
                f"- **当前待审环节**：{stage_label}（{target_info['name']}）\n"
                f"- **已等待时长**：**{wait_hours:.1f} 小时**（第 {rem_cnt + 1} 次催办）\n"
                f"- 请及时登录平台完成核验通过、退回或转委派。\n"
            ),
            action_title="立即前往平台审核",
            action_url=_platform_action_url(eff_base, req_no),
        )
        receipt_entry = {
            **receipt,
            "event_type": "overdue_reminder",
            "stage": stage_label,
            "recipient_id": target_uid,
            "recipient_name": target_info["name"],
            "waiting_hours": wait_hours,
            "reminder_seq": rem_cnt + 1,
            "sent_at": now.isoformat(),
        }
        notify_log.append(receipt_entry)
        await db.execute(
            text(
                """
                UPDATE dms_change_requests
                SET dingtalk_notify_log = CAST(:nlog AS jsonb),
                    updated_at = :now
                WHERE id = :id
                """
            ),
            {"id": req_id, "nlog": json.dumps(notify_log, ensure_ascii=False), "now": now},
        )
        reminded_count += 1
        details.append(
            {
                "req_no": req_no,
                "title": title,
                "recipient_name": target_info["name"],
                "waiting_hours": wait_hours,
                "notify_status": receipt.get("status"),
            }
        )

    if reminded_count > 0:
        await db.commit()
    return {
        "threshold_hours": threshold,
        "scanned_pending": len(rows),
        "overdue_found": overdue_found,
        "reminded_count": reminded_count,
        "skipped_recent": skipped_recent,
        "details": details,
    }


async def _dms_overdue_reminder_loop() -> None:
    """后台定时巡检循环：每 30 分钟检查一次超 24 小时未审核工单并自动再次推送钉钉通知。"""
    from app.db.database import MainSessionLocal

    interval_sec = max(60, int(settings.DMS_OVERDUE_SCAN_INTERVAL_MINUTES or 30) * 60)
    # 启动后稍等 45 秒待数据库和连接池就绪再做首次巡检
    await asyncio.sleep(45)
    while True:
        try:
            async with MainSessionLocal() as db:
                res = await run_overdue_approval_reminders(db)
                if res["reminded_count"] > 0:
                    logger.info(
                        "文控超时 24h 自动催办完成：扫描待审 %s 条，超时 %s 条，本次发出提醒 %s 条",
                        res["scanned_pending"],
                        res["overdue_found"],
                        res["reminded_count"],
                    )
        except asyncio.CancelledError:
            raise
        except (SQLAlchemyError, OSError, RuntimeError, ValueError) as exc:
            logger.warning("文控超时 24h 自动催办巡检异常（将在下个周期重试）: %s", exc)
        await asyncio.sleep(interval_sec)


def start_dms_overdue_reminder_scheduler() -> asyncio.Task[None] | None:
    if not settings.DMS_OVERDUE_REMINDER_ENABLED:
        logger.info("文控 24h 超时自动催办调度已关闭（DMS_OVERDUE_REMINDER_ENABLED=false）")
        return None
    logger.info(
        "启动文控超时自动催办调度：阈值=%sh，巡检间隔=%s分钟",
        settings.DMS_OVERDUE_REMINDER_HOURS,
        settings.DMS_OVERDUE_SCAN_INTERVAL_MINUTES,
    )
    return asyncio.create_task(_dms_overdue_reminder_loop(), name="dms-overdue-reminder")


async def stop_dms_overdue_reminder_scheduler(task: asyncio.Task[None] | None) -> None:
    if task is None:
        return
    task.cancel()
    try:
        await task
    except asyncio.CancelledError:
        pass
