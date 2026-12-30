"""钉钉 12+1 真实部门角色映射、极简菜单基线与「部门默认菜单 + 个人特批」双层落库鉴权服务。"""

from __future__ import annotations

import json
from datetime import UTC, datetime
from typing import Any

from fastapi import HTTPException, status
from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncSession


def _utc_now_naive() -> datetime:
    return datetime.now(UTC).replace(tzinfo=None)


# 全部菜单目录 ID（与前端 web/src/config/menuManifest.ts 严格一一对应）
ALL_KNOWN_MENU_IDS: tuple[str, ...] = (
    # 门户入口
    "role_home",
    "ai_hub",
    "blueprint",
    "roadmap_eval",
    # 1. 销售域
    "sales_orders",
    "sales_receivables",
    "sales_stats",
    "sales_bidding_quote",
    "sales_cs",
    # 2. 工程技术域
    "eng_intake",
    "eng_selection_poc",
    "eng_cad",
    "eng_bom_ecn",
    "eng_sop_itp",
    "eng-materials-mdm",
    "eng_standards",
    # 3. 采购域
    "pur_mrp",
    "pur_margin",
    "pur_bom_gate",
    "pur_po_draft",
    "pur_inventory",
    # 4. 项目域
    "prj_process",
    "prj_analysis",
    "prj_acceptance_rectify",
    "prj_sop3d",
    # 5. 生产制造与质量域
    "mfg_orders",
    "mfg_check",
    "mfg_qaqc",
    "mfg_cert_dossier",
    "mfg_service",
    # 6. 财务与合规风控域
    "fin_analytics",
    "fin_cashflow",
    "fin_dict",
    # 7. 工程文控与密级知识域
    "asset_nas",
    "asset_ecn_change",
    "asset_kb",
    # 8. 应用平台与数据治理
    "plat_sync",
    "plat_validate",
    "plat_rbac",
    "plat_net",
    # 9. FDE 实验室与孵化沙盒
    "org_digital_employees",
    "lab_fde",
    "lab_personal_ai",
    "lab_sandbox",
    # 10. 需求与帮助
    "requirement_intake",
    "help_docs",
)
KNOWN_MENU_ID_SET: frozenset[str] = frozenset(ALL_KNOWN_MENU_IDS)
MENU_SORT_INDEX: dict[str, int] = {mid: idx for idx, mid in enumerate(ALL_KNOWN_MENU_IDS)}

# 普通部门公共极简基础入口（5 项：工作台首页 / AI 工作台 / 文控与受控文档 / 提需求 / 帮助手册）
COMMON_BASE_MENU_IDS: tuple[str, ...] = (
    "role_home",
    "ai_hub",
    "asset_nas",
    "requirement_intake",
    "help_docs",
)

# 兼容旧角色编码平滑别名
LEGACY_ROLE_ALIASES: dict[str, str] = {
    "rd_eng": "eng_tech",
    "engineering": "eng_tech",
    "mfg_qa": "mfg",
    "executive": "exec",
}

# 对齐钉钉真实职能部门的 12 个独立业务部门角色 + 数字化部 (it_admin) + 系统角色 (admin / member)
ROLE_DEFINITIONS: tuple[dict[str, Any], ...] = (
    {
        "code": "admin",
        "name": "平台超级管理员",
        "category": "system",
        "sensitive_price_access": True,
        "description": "最高管理权限：管理钉钉通讯录同步、部门默认菜单、个人菜单特批及全量平台治理",
    },
    {
        "code": "it_admin",
        "name": "数字化部",
        "category": "business",
        "sensitive_price_access": True,
        "description": "对应钉钉「行政人事部/数字化部」：可见全量业务域、用友同步中心、权限矩阵、规划评估与孵化沙盒",
    },
    {
        "code": "exec",
        "name": "董事办 / 总经办",
        "category": "business",
        "sensitive_price_access": True,
        "description": "对应钉钉「董事办」「总经办」：极简聚焦销售回款、采购毛利与财务综合经营分析 3 张核心看板",
    },
    {
        "code": "sales",
        "name": "营销部 / 外贸部",
        "category": "business",
        "sensitive_price_access": False,
        "description": "对应钉钉「营销中心/营销部」「外贸部」「摩世勒/外贸部」：聚焦销售订单回款与应收催收（屏蔽采购底价）",
    },
    {
        "code": "cs",
        "name": "客服部",
        "category": "business",
        "sensitive_price_access": False,
        "description": "对应钉钉「营销中心/客服部」：极简查看客户订单交付状态（屏蔽采购底价与催收底账）",
    },
    {
        "code": "project",
        "name": "项目部 / 现场项目部",
        "category": "business",
        "sensitive_price_access": False,
        "description": "对应钉钉「营销中心/项目部」「现场项目部」：聚焦项目物料齐套进度（屏蔽采购敏感底价）",
    },
    {
        "code": "eng_tech",
        "name": "工程技术中心",
        "category": "business",
        "sensitive_price_access": False,
        "description": "对应钉钉「工程技术中心（含储能/EPC/工艺/调试/规范）」及「摩世勒/工程技术中心」：聚焦技术立项、BOM 审校、物料编码治理与标准规范",
    },
    {
        "code": "rd_center",
        "name": "研发中心",
        "category": "business",
        "sensitive_price_access": False,
        "description": "对应钉钉「研发中心（产品研发部/系统研发部）」「研究院」：聚焦物料编码治理、BOM 审校与标准规范库",
    },
    {
        "code": "purchase",
        "name": "采购部",
        "category": "business",
        "sensitive_price_access": True,
        "description": "对应钉钉「采购部」本部（不含仓储组）：聚焦 MRP 算需齐套、采购毛利控本与 BOM 数据校验防呆",
    },
    {
        "code": "warehouse",
        "name": "仓储组",
        "category": "business",
        "sensitive_price_access": False,
        "description": "对应钉钉「采购部/仓储组」（独立控权）：仅看 MRP 缺料齐套与物料编码主数据，严格隔离采购底价与毛利",
    },
    {
        "code": "mfg",
        "name": "生产车间",
        "category": "business",
        "sensitive_price_access": False,
        "description": "对应钉钉「生产车间」（与质量管理部拆开）：仅看工单物料齐套与 BOM 错单缺料防呆",
    },
    {
        "code": "qa",
        "name": "质量管理部",
        "category": "business",
        "sensitive_price_access": False,
        "description": "对应钉钉「质量管理部（QA组/QC组）」：聚焦工程 BOM 审校与 ERP 数据质量异常核销",
    },
    {
        "code": "finance",
        "name": "财务部",
        "category": "business",
        "sensitive_price_access": True,
        "description": "对应钉钉「财务部」及「摩世勒/财务部」：聚焦综合经营分析业财对账、采购毛利、应收催收与单据数据校验",
    },
    {
        "code": "hr_admin",
        "name": "行政人事部",
        "category": "business",
        "sensitive_price_access": False,
        "description": "对应钉钉「行政人事部」本部及「新媒体部」（与数字化部拆开）：仅保留工作台、AI 助手、需求反馈与帮助手册",
    },
    {
        "code": "dms_controller",
        "name": "文控专员 (NAS)",
        "category": "dms",
        "sensitive_price_access": False,
        "description": "群晖 NAS 文控专项角色（可叠加至任意部门员工）：负责核验并执行指派给本人的发布、升版、改码、转 AI 与封存移交",
    },
    {
        "code": "dms_manager",
        "name": "部门主管 / 文控审批经理",
        "category": "dms",
        "sensitive_price_access": False,
        "description": "群晖 NAS 文控审批经理角色（可叠加至各部门经理）：负责废弃申请必审，以及按需开启后的部门业务把关审批",
    },
    {
        "code": "member",
        "name": "基础员工（待分配）",
        "category": "system",
        "sensitive_price_access": False,
        "description": "新同步未归口员工占位角色，自动按所属钉钉部门匹配极简菜单或仅开放公共基础入口",
    },
)

BUSINESS_ROLE_CODES: tuple[str, ...] = tuple(
    str(r["code"]) for r in ROLE_DEFINITIONS if r["category"] == "business"
)
ALLOWED_ROLE_CODES: frozenset[str] = frozenset(
    [str(r["code"]) for r in ROLE_DEFINITIONS] + list(LEGACY_ROLE_ALIASES.keys())
)
CANONICAL_ROLE_CODES: frozenset[str] = frozenset(str(r["code"]) for r in ROLE_DEFINITIONS)
ROLE_SORT_ORDER: dict[str, int] = {str(r["code"]): idx for idx, r in enumerate(ROLE_DEFINITIONS)}

# 各钉钉部门角色极简默认可见菜单基线（普通部门彻底隐藏待建设 PLANNED / 沙盒 / 全景蓝图 / 规划评估 / FDE 实验室 / 跨部门冗余菜单）
DEFAULT_ROLE_MENU_IDS: dict[str, tuple[str, ...]] = {
    "it_admin": ALL_KNOWN_MENU_IDS,
    "exec": (*COMMON_BASE_MENU_IDS, "sales_orders", "pur_margin", "fin_analytics"),
    "sales": (*COMMON_BASE_MENU_IDS, "sales_orders", "sales_receivables"),
    "cs": (*COMMON_BASE_MENU_IDS, "sales_orders"),
    "project": (*COMMON_BASE_MENU_IDS, "pur_mrp"),
    "eng_tech": (
        *COMMON_BASE_MENU_IDS,
        "eng_intake",
        "eng_bom_ecn",
        "eng-materials-mdm",
        "eng_standards",
    ),
    "rd_center": (
        *COMMON_BASE_MENU_IDS,
        "eng_bom_ecn",
        "eng-materials-mdm",
        "eng_standards",
    ),
    "purchase": (*COMMON_BASE_MENU_IDS, "pur_mrp", "pur_margin", "pur_bom_gate"),
    "warehouse": (*COMMON_BASE_MENU_IDS, "pur_mrp", "eng-materials-mdm"),
    "mfg": (*COMMON_BASE_MENU_IDS, "pur_mrp", "pur_bom_gate"),
    "qa": (*COMMON_BASE_MENU_IDS, "eng_bom_ecn", "plat_validate"),
    "finance": (
        *COMMON_BASE_MENU_IDS,
        "sales_receivables",
        "pur_margin",
        "fin_analytics",
        "plat_validate",
    ),
    "hr_admin": COMMON_BASE_MENU_IDS,
}


def normalize_role_code(code: str) -> str:
    clean = str(code or "").strip().lower()
    return LEGACY_ROLE_ALIASES.get(clean, clean)


def normalize_menu_ids(raw_ids: list[str] | tuple[str, ...], *, ensure_home: bool = True) -> list[str]:
    selected: set[str] = set()
    for mid in raw_ids:
        clean = str(mid or "").strip()
        if not clean:
            continue
        if clean not in KNOWN_MENU_ID_SET:
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail=f"未知的菜单标识 '{clean}'",
            )
        selected.add(clean)
    if ensure_home:
        selected.add("role_home")
    return sorted(selected, key=lambda m: MENU_SORT_INDEX.get(m, 999))


def infer_role_from_dept_and_title(dept_path: str | None, title: str | None = None) -> str | None:
    """严格对齐钉钉实际部门树智能推断默认部门角色（子部门优先于父部门，摩世勒子部门按职能自动归口）。"""
    path = (dept_path or "").strip()
    job_title = (title or "").strip()
    combined = f"{path} {job_title}"

    if any(k in path for k in ("董事办", "总经办")) or job_title in ("董事长", "总经理"):
        return "exec"
    # 数字化部挂在 /行政人事部/数字化部 下，必须先于行政人事部匹配
    if "数字化" in combined or "IT" in combined.upper().split():
        return "it_admin"
    if "财务" in combined or any(k in job_title for k in ("会计", "出纳")):
        return "finance"
    # 仓储组挂在 /采购部/仓储组 下，必须先于采购部匹配以隔离敏感底价
    if any(k in path for k in ("仓储", "仓库")) or "仓库" in job_title:
        return "warehouse"
    if "采购" in path or "采购" in job_title:
        return "purchase"
    # 项目部挂在 /营销中心/项目部 下，客服部挂在 /营销中心/客服部 下，均先于营销中心匹配
    if any(k in path for k in ("现场项目", "项目部")):
        return "project"
    if "客服" in path:
        return "cs"
    if any(k in path for k in ("质量", "QA", "QC")):
        return "qa"
    if any(k in path for k in ("生产", "车间")):
        return "mfg"
    if any(k in path for k in ("研发中心", "产品研发", "系统研发", "研究院")):
        return "rd_center"
    if any(k in path for k in ("工程技术", "储能", "EPC", "工艺", "调试", "规范组")):
        return "eng_tech"
    if any(k in path for k in ("营销", "销售", "外贸", "摩世勒")):
        return "sales"
    if any(k in path for k in ("行政", "人事", "新媒体")):
        return "hr_admin"
    return None


def _parse_json_str_list(raw: Any) -> list[str]:
    if isinstance(raw, list):
        items = raw
    elif isinstance(raw, str):
        try:
            parsed = json.loads(raw)
            items = parsed if isinstance(parsed, list) else []
        except ValueError:
            items = []
    else:
        items = []
    return [str(x).strip() for x in items if str(x).strip() in KNOWN_MENU_ID_SET]


async def _load_all_scope_menu_configs(db: AsyncSession) -> dict[str, dict[str, Any]]:
    rows = (
        await db.execute(
            text(
                """
                SELECT scope_key, scope_type, scope_label, menu_ids, updated_by, updated_at
                FROM sys_dept_menu_configs
                """
            )
        )
    ).mappings().all()
    out: dict[str, dict[str, Any]] = {}
    for r in rows:
        out[str(r["scope_key"])] = {
            "scope_key": str(r["scope_key"]),
            "scope_type": str(r["scope_type"]),
            "scope_label": str(r["scope_label"] or ""),
            "menu_ids": _parse_json_str_list(r["menu_ids"]),
            "updated_by": str(r["updated_by"]) if r["updated_by"] else None,
            "updated_at": r["updated_at"],
        }
    return out


async def _find_nearest_dept_menu_override(
    db: AsyncSession,
    primary_dept_id: str | None,
    scope_configs: dict[str, dict[str, Any]],
) -> tuple[str | None, list[str] | None]:
    """沿钉钉部门父子链自底向上查找最近的部门专属菜单配置（子部门配置优先于上级部门）。"""
    if not primary_dept_id:
        return None, None
    has_any_dept_cfg = any(k.startswith("dept:") for k in scope_configs)
    if not has_any_dept_cfg:
        return None, None

    dept_rows = (
        await db.execute(text("SELECT id, parent_id FROM sys_departments"))
    ).mappings().all()
    parent_map = {
        str(r["id"]): (str(r["parent_id"]) if r["parent_id"] else None) for r in dept_rows
    }

    curr: str | None = primary_dept_id
    visited: set[str] = set()
    while curr and curr not in visited:
        visited.add(curr)
        cfg = scope_configs.get(f"dept:{curr}")
        if cfg is not None:
            return curr, list(cfg["menu_ids"])
        curr = parent_map.get(curr)
    return None, None


def get_effective_role_menu_map(
    scope_configs: dict[str, dict[str, Any]],
) -> dict[str, list[str]]:
    result: dict[str, list[str]] = {}
    for rk in BUSINESS_ROLE_CODES:
        custom = scope_configs.get(f"role:{rk}")
        base = custom["menu_ids"] if custom is not None else list(DEFAULT_ROLE_MENU_IDS.get(rk, COMMON_BASE_MENU_IDS))
        ordered = sorted(
            set(base) | {"role_home"},
            key=lambda m: MENU_SORT_INDEX.get(m, 999),
        )
        result[rk] = ordered
    return result


async def resolve_user_menu_access(
    db: AsyncSession,
    *,
    user_id: str,
    roles: list[str],
    primary_dept_id: str | None,
    dept_path: str | None,
    title: str | None,
    is_admin: bool,
) -> tuple[list[str] | None, list[str], bool]:
    """计算当前登录员工最终生效的菜单 ID 列表：
    1) admin 超级管理员返回 None（代表全量不受限，可在顶栏自由预览任意部门视角）；
    2) 普通员工：先取所属钉钉部门专属菜单（若配置了 dept:<id>）或所赋角色菜单合集（未分配角色时自动按钉钉部门路径兜底）；
    3) 再叠加 sys_user_menu_overrides 个人特批（+ grant_menu_ids - revoke_menu_ids），实时生效。
    """
    norm_roles: list[str] = []
    for raw in roles:
        rc = normalize_role_code(raw)
        if rc in CANONICAL_ROLE_CODES and rc not in norm_roles:
            norm_roles.append(rc)

    inferred_dept_role = infer_role_from_dept_and_title(dept_path, title)
    business_roles = [r for r in norm_roles if r not in ("admin", "member")]
    if not business_roles and inferred_dept_role:
        business_roles = [inferred_dept_role]

    if is_admin or "admin" in norm_roles:
        eff_roles = business_roles or ["it_admin"]
        return None, eff_roles, False

    scope_configs = await _load_all_scope_menu_configs(db)
    role_menu_map = get_effective_role_menu_map(scope_configs)

    _matched_dept_id, dept_custom_menus = await _find_nearest_dept_menu_override(
        db, primary_dept_id, scope_configs
    )

    base_menus: set[str] = set()
    if dept_custom_menus is not None:
        # 该钉钉部门已单独配置默认菜单：以其作为本部门基线，并叠加跨部门额外授予的角色菜单
        base_menus.update(dept_custom_menus)
        for rc in business_roles:
            if rc != inferred_dept_role:
                base_menus.update(role_menu_map.get(rc, list(COMMON_BASE_MENU_IDS)))
    elif business_roles:
        for rc in business_roles:
            base_menus.update(role_menu_map.get(rc, list(COMMON_BASE_MENU_IDS)))
    else:
        base_menus.update(COMMON_BASE_MENU_IDS)

    ov_row = (
        await db.execute(
            text(
                """
                SELECT grant_menu_ids, revoke_menu_ids
                FROM sys_user_menu_overrides
                WHERE user_id = :user_id
                """
            ),
            {"user_id": user_id},
        )
    ).mappings().first()

    has_custom = False
    if ov_row is not None:
        grants = set(_parse_json_str_list(ov_row["grant_menu_ids"]))
        revokes = set(_parse_json_str_list(ov_row["revoke_menu_ids"]))
        if grants or revokes:
            has_custom = True
            base_menus = (base_menus | grants) - revokes

    base_menus.add("role_home")
    ordered_menus = sorted(base_menus, key=lambda m: MENU_SORT_INDEX.get(m, 999))
    return ordered_menus, (business_roles or ["hr_admin"]), has_custom


async def get_menu_permissions_overview(db: AsyncSession) -> dict[str, Any]:
    scope_configs = await _load_all_scope_menu_configs(db)
    role_menus = get_effective_role_menu_map(scope_configs)
    default_role_menus = {
        rk: sorted(
            set(DEFAULT_ROLE_MENU_IDS.get(rk, COMMON_BASE_MENU_IDS)) | {"role_home"},
            key=lambda m: MENU_SORT_INDEX.get(m, 999),
        )
        for rk in BUSINESS_ROLE_CODES
    }
    customized_roles = [
        rk for rk in BUSINESS_ROLE_CODES if f"role:{rk}" in scope_configs
    ]

    dept_rows = (
        await db.execute(
            text("SELECT id, name, dept_path FROM sys_departments ORDER BY dept_path ASC")
        )
    ).mappings().all()
    dept_lookup = {str(r["id"]): r for r in dept_rows}

    dept_overrides: list[dict[str, Any]] = []
    for sk, cfg in scope_configs.items():
        if not sk.startswith("dept:"):
            continue
        dept_id = sk.split("dept:", 1)[1]
        d_info = dept_lookup.get(dept_id)
        dept_overrides.append(
            {
                "dept_id": dept_id,
                "dept_name": str(d_info["name"]) if d_info else cfg["scope_label"],
                "dept_path": str(d_info["dept_path"]) if d_info else cfg["scope_label"],
                "menu_ids": sorted(
                    set(cfg["menu_ids"]) | {"role_home"},
                    key=lambda m: MENU_SORT_INDEX.get(m, 999),
                ),
                "updated_by": cfg["updated_by"],
                "updated_at": cfg["updated_at"].isoformat() if cfg["updated_at"] else None,
            }
        )
    dept_overrides.sort(key=lambda item: str(item["dept_path"]))

    return {
        "role_menus": role_menus,
        "default_role_menus": default_role_menus,
        "customized_roles": customized_roles,
        "dept_overrides": dept_overrides,
    }


async def upsert_role_menu_permissions(
    db: AsyncSession,
    *,
    role_code: str,
    menu_ids: list[str],
    operator_id: str,
) -> dict[str, Any]:
    rc = normalize_role_code(role_code)
    if rc not in BUSINESS_ROLE_CODES:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=f"不支持配置菜单的角色编码: {role_code}",
        )
    cleaned = normalize_menu_ids(menu_ids, ensure_home=True)
    role_name = next((str(r["name"]) for r in ROLE_DEFINITIONS if r["code"] == rc), rc)
    now = _utc_now_naive()
    await db.execute(
        text(
            """
            INSERT INTO sys_dept_menu_configs (
                scope_key, scope_type, scope_label, menu_ids, updated_by, updated_at
            ) VALUES (
                :sk, 'role', :label, CAST(:menu_ids AS jsonb), :by, :now
            )
            ON CONFLICT (scope_key) DO UPDATE
            SET scope_label = EXCLUDED.scope_label,
                menu_ids = EXCLUDED.menu_ids,
                updated_by = EXCLUDED.updated_by,
                updated_at = EXCLUDED.updated_at
            """
        ),
        {
            "sk": f"role:{rc}",
            "label": role_name,
            "menu_ids": json.dumps(cleaned, ensure_ascii=False),
            "by": operator_id,
            "now": now,
        },
    )
    await db.commit()
    return {
        "scope_key": f"role:{rc}",
        "menu_ids": cleaned,
        "is_customized": True,
        "message": f"已保存「{role_name}」默认可见菜单（共 {len(cleaned)} 项，实时生效）",
    }


async def reset_role_menu_permissions(
    db: AsyncSession,
    *,
    role_code: str,
) -> dict[str, Any]:
    rc = normalize_role_code(role_code)
    if rc not in BUSINESS_ROLE_CODES:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=f"不支持的角色编码: {role_code}",
        )
    role_name = next((str(r["name"]) for r in ROLE_DEFINITIONS if r["code"] == rc), rc)
    await db.execute(
        text("DELETE FROM sys_dept_menu_configs WHERE scope_key = :sk"),
        {"sk": f"role:{rc}"},
    )
    await db.commit()
    defaults = sorted(
        set(DEFAULT_ROLE_MENU_IDS.get(rc, COMMON_BASE_MENU_IDS)) | {"role_home"},
        key=lambda m: MENU_SORT_INDEX.get(m, 999),
    )
    return {
        "scope_key": f"role:{rc}",
        "menu_ids": defaults,
        "is_customized": False,
        "message": f"已将「{role_name}」恢复为极简默认菜单（共 {len(defaults)} 项）",
    }


async def upsert_dept_menu_permissions(
    db: AsyncSession,
    *,
    dept_id: str,
    menu_ids: list[str],
    operator_id: str,
) -> dict[str, Any]:
    dept = (
        await db.execute(
            text("SELECT id, name, dept_path FROM sys_departments WHERE id = :id"),
            {"id": dept_id},
        )
    ).mappings().first()
    if dept is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=f"未找到钉钉部门: {dept_id}",
        )
    cleaned = normalize_menu_ids(menu_ids, ensure_home=True)
    now = _utc_now_naive()
    label = str(dept["dept_path"] or dept["name"])
    await db.execute(
        text(
            """
            INSERT INTO sys_dept_menu_configs (
                scope_key, scope_type, scope_label, menu_ids, updated_by, updated_at
            ) VALUES (
                :sk, 'dept', :label, CAST(:menu_ids AS jsonb), :by, :now
            )
            ON CONFLICT (scope_key) DO UPDATE
            SET scope_label = EXCLUDED.scope_label,
                menu_ids = EXCLUDED.menu_ids,
                updated_by = EXCLUDED.updated_by,
                updated_at = EXCLUDED.updated_at
            """
        ),
        {
            "sk": f"dept:{dept_id}",
            "label": label,
            "menu_ids": json.dumps(cleaned, ensure_ascii=False),
            "by": operator_id,
            "now": now,
        },
    )
    await db.commit()
    return {
        "scope_key": f"dept:{dept_id}",
        "menu_ids": cleaned,
        "is_customized": True,
        "message": f"已单独保存钉钉部门「{dept['name']}」可见菜单（共 {len(cleaned)} 项，实时生效）",
    }


async def reset_dept_menu_permissions(
    db: AsyncSession,
    *,
    dept_id: str,
) -> dict[str, Any]:
    dept = (
        await db.execute(
            text("SELECT id, name, dept_path FROM sys_departments WHERE id = :id"),
            {"id": dept_id},
        )
    ).mappings().first()
    await db.execute(
        text("DELETE FROM sys_dept_menu_configs WHERE scope_key = :sk"),
        {"sk": f"dept:{dept_id}"},
    )
    await db.commit()
    inferred = infer_role_from_dept_and_title(
        str(dept["dept_path"]) if dept else None
    ) or "hr_admin"
    scope_configs = await _load_all_scope_menu_configs(db)
    role_menus = get_effective_role_menu_map(scope_configs)
    fallback = role_menus.get(inferred, list(COMMON_BASE_MENU_IDS))
    dept_name = str(dept["name"]) if dept else dept_id
    return {
        "scope_key": f"dept:{dept_id}",
        "menu_ids": fallback,
        "is_customized": False,
        "message": f"已清除钉钉部门「{dept_name}」的单独覆盖，恢复继承所属角色默认菜单",
    }


async def get_user_menu_override_detail(
    db: AsyncSession,
    *,
    user_id: str,
) -> dict[str, Any]:
    u_row = (
        await db.execute(
            text(
                """
                SELECT u.id, u.name, u.title, u.primary_dept_id, d.name AS dept_name, d.dept_path
                FROM sys_users u
                LEFT JOIN sys_departments d ON d.id = u.primary_dept_id
                WHERE u.id = :id
                """
            ),
            {"id": user_id},
        )
    ).mappings().first()
    if u_row is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="目标用户不存在",
        )
    role_rows = (
        await db.execute(
            text("SELECT role_code FROM sys_user_roles WHERE user_id = :id"),
            {"id": user_id},
        )
    ).scalars().all()
    raw_roles = [str(r) for r in role_rows]
    norm_roles = [normalize_role_code(r) for r in raw_roles if normalize_role_code(r) in CANONICAL_ROLE_CODES]
    is_admin = "admin" in norm_roles

    scope_configs = await _load_all_scope_menu_configs(db)
    role_menu_map = get_effective_role_menu_map(scope_configs)
    inferred_dept_role = infer_role_from_dept_and_title(
        str(u_row["dept_path"]) if u_row["dept_path"] else None,
        str(u_row["title"]) if u_row["title"] else None,
    )
    business_roles = [r for r in norm_roles if r not in ("admin", "member")]
    if not business_roles and inferred_dept_role:
        business_roles = [inferred_dept_role]

    _matched_dept_id, dept_custom_menus = await _find_nearest_dept_menu_override(
        db,
        str(u_row["primary_dept_id"]) if u_row["primary_dept_id"] else None,
        scope_configs,
    )

    if is_admin:
        base_set = set(ALL_KNOWN_MENU_IDS)
    elif dept_custom_menus is not None:
        base_set = set(dept_custom_menus)
        for rc in business_roles:
            if rc != inferred_dept_role:
                base_set.update(role_menu_map.get(rc, list(COMMON_BASE_MENU_IDS)))
    elif business_roles:
        base_set = set()
        for rc in business_roles:
            base_set.update(role_menu_map.get(rc, list(COMMON_BASE_MENU_IDS)))
    else:
        base_set = set(COMMON_BASE_MENU_IDS)
    base_set.add("role_home")

    ov_row = (
        await db.execute(
            text(
                """
                SELECT grant_menu_ids, revoke_menu_ids, remark, updated_at
                FROM sys_user_menu_overrides
                WHERE user_id = :id
                """
            ),
            {"id": user_id},
        )
    ).mappings().first()

    grants = _parse_json_str_list(ov_row["grant_menu_ids"]) if ov_row else []
    revokes = [
        m
        for m in (_parse_json_str_list(ov_row["revoke_menu_ids"]) if ov_row else [])
        if m != "role_home"
    ]
    eff_set = set(ALL_KNOWN_MENU_IDS) if is_admin else ((base_set | set(grants)) - set(revokes)) | {"role_home"}

    return {
        "user_id": str(u_row["id"]),
        "user_name": str(u_row["name"]),
        "dept_name": str(u_row["dept_name"]) if u_row["dept_name"] else None,
        "dept_path": str(u_row["dept_path"]) if u_row["dept_path"] else None,
        "roles": norm_roles or ["member"],
        "effective_role_codes": business_roles or ["hr_admin"],
        "base_menu_ids": sorted(base_set, key=lambda m: MENU_SORT_INDEX.get(m, 999)),
        "grant_menu_ids": sorted(set(grants), key=lambda m: MENU_SORT_INDEX.get(m, 999)),
        "revoke_menu_ids": sorted(set(revokes), key=lambda m: MENU_SORT_INDEX.get(m, 999)),
        "effective_menu_ids": sorted(eff_set, key=lambda m: MENU_SORT_INDEX.get(m, 999)),
        "remark": str(ov_row["remark"] or "") if ov_row else "",
        "updated_at": ov_row["updated_at"].isoformat() if (ov_row and ov_row["updated_at"]) else None,
    }


async def upsert_user_menu_override(
    db: AsyncSession,
    *,
    user_id: str,
    grant_menu_ids: list[str],
    revoke_menu_ids: list[str],
    remark: str,
    operator_id: str,
) -> dict[str, Any]:
    detail_before = await get_user_menu_override_detail(db, user_id=user_id)
    base_set = set(detail_before["base_menu_ids"])
    grants_clean = [
        m
        for m in normalize_menu_ids(grant_menu_ids, ensure_home=False)
        if m not in base_set
    ]
    revokes_clean = [
        m
        for m in normalize_menu_ids(revoke_menu_ids, ensure_home=False)
        if m != "role_home" and m in base_set and m not in grants_clean
    ]

    if not grants_clean and not revokes_clean:
        await db.execute(
            text("DELETE FROM sys_user_menu_overrides WHERE user_id = :id"),
            {"id": user_id},
        )
        await db.commit()
    else:
        await db.execute(
            text(
                """
                INSERT INTO sys_user_menu_overrides (
                    user_id, grant_menu_ids, revoke_menu_ids, remark, updated_by, updated_at
                ) VALUES (
                    :id, CAST(:grants AS jsonb), CAST(:revokes AS jsonb), :remark, :by, :now
                )
                ON CONFLICT (user_id) DO UPDATE
                SET grant_menu_ids = EXCLUDED.grant_menu_ids,
                    revoke_menu_ids = EXCLUDED.revoke_menu_ids,
                    remark = EXCLUDED.remark,
                    updated_by = EXCLUDED.updated_by,
                    updated_at = EXCLUDED.updated_at
                """
            ),
            {
                "id": user_id,
                "grants": json.dumps(grants_clean, ensure_ascii=False),
                "revokes": json.dumps(revokes_clean, ensure_ascii=False),
                "remark": (remark or "").strip()[:500],
                "by": operator_id,
                "now": _utc_now_naive(),
            },
        )
        await db.commit()

    return await get_user_menu_override_detail(db, user_id=user_id)


async def reset_user_menu_override(
    db: AsyncSession,
    *,
    user_id: str,
) -> dict[str, Any]:
    await db.execute(
        text("DELETE FROM sys_user_menu_overrides WHERE user_id = :id"),
        {"id": user_id},
    )
    await db.commit()
    return await get_user_menu_override_detail(db, user_id=user_id)
