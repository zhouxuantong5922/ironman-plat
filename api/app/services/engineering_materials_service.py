"""工程技术域 · 物料主数据与编码治理服务（Phase 1 完整实现 + Phase 2/3 预留契约）。"""

from __future__ import annotations

import hashlib
import json
import re
import unicodedata
import uuid
from collections import Counter, defaultdict
from datetime import UTC, datetime
from decimal import Decimal, InvalidOperation
from typing import Any

from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncSession

# 一级大类中文名称兜底映射（与 YonSuite manageClass 01~99 完全对齐）
L1_NAME_MAP: dict[str, str] = {
    "01": "报警系统产品",
    "02": "水灭火系统产品",
    "03": "泡沫灭火系统产品",
    "04": "气体灭火系统产品",
    "05": "防爆通排风装置",
    "06": "灭火管道及连接件",
    "07": "电气类辅材",
    "08": "消防供水及消火系统",
    "09": "消防器材",
    "10": "固定资产",
    "11": "委外项目",
    "12": "船储项目",
    "66": "临时编码",
    "67": "一次性项目编码",
    "77": "消防项目",
    "88": "费用类",
    "98": "描述性物料",
    "99": "外贸类",
}

_STD_7DIGIT_RE = re.compile(r"^(\d{2})(\d{2})(\d{3})$")
_MODEL_TOKEN_RE = re.compile(r"[A-Z0-9][A-Z0-9\-/\.]{2,28}")
_NON_ALNUM_CN_RE = re.compile(r"[^\w\u4e00-\u9fff]+")
_TEST_DIRTY_RE = re.compile(r"(测试|TEST|DEMO|作废测试|临时测试)", re.IGNORECASE)

_SYNONYMS: tuple[tuple[str, str], ...] = (
    ("SUS304", "304"),
    ("SUS316", "316"),
    ("304不锈钢", "304"),
    ("316不锈钢", "316"),
    ("Φ", "DN"),
    ("φ", "DN"),
    ("×", "X"),
    ("*", "X"),
)


def _utc_now_naive() -> datetime:
    return datetime.now(UTC).replace(tzinfo=None)


def _first_str(obj: dict[str, Any], *keys: str) -> str:
    for k in keys:
        val = obj.get(k)
        if val is None:
            continue
        if isinstance(val, dict):
            nested = val.get("zh_CN") or val.get("name") or val.get("code")
            if nested:
                return str(nested).strip()
            continue
        s = str(val).strip()
        if s and s not in ("--", "/", "None", "null"):
            return s
    return ""


def normalize_text(raw: str) -> str:
    """全角转半角、大写、行业同义词统一，用于跨列融合查重。"""
    if not raw:
        return ""
    s = unicodedata.normalize("NFKC", raw).upper().strip()
    for src, dst in _SYNONYMS:
        s = s.replace(src.upper(), dst)
    s = _NON_ALNUM_CN_RE.sub(" ", s)
    return " ".join(s.split())


def extract_model_tokens(*parts: str) -> list[str]:
    """从名称/型号/规格/参数中抽取高辨识度原厂型号、图号、规格码（至少含1个数字）。"""
    joined = normalize_text(" ".join(p for p in parts if p))
    tokens: set[str] = set()
    for m in _MODEL_TOKEN_RE.findall(joined):
        tok = m.strip("-/.")
        if len(tok) < 3:
            continue
        if not any(ch.isdigit() for ch in tok):
            continue
        if tok in ("2024", "2025", "2026", "2027"):
            continue
        tokens.add(tok)
    return sorted(tokens)[:24]


def build_canonical_fingerprint(*parts: str) -> str:
    """词序无关的标准化指纹：相同词集合无论填在名称/型号/规格哪一列，指纹一致。"""
    norm = normalize_text(" ".join(p for p in parts if p))
    if not norm:
        return ""
    uniq_words = sorted(set(norm.split()))
    raw = "|".join(uniq_words)
    return hashlib.sha256(raw.encode("utf-8")).hexdigest()[:32]


def _classify_code(code: str, manage_class_code: str) -> tuple[str, str, int | None, str]:
    c = code.strip().upper()
    m = _STD_7DIGIT_RE.match(c)
    if m:
        l1, l2_tail, seq_str = m.group(1), m.group(2), m.group(3)
        l2 = f"{l1}{l2_tail}"
        pat = "temp_66" if l1 == "66" else "standard_7digit"
        return l1, l2, int(seq_str), pat
    if c.startswith(("IMX", "IM-", "PRJ")):
        l1 = manage_class_code[:2] if len(manage_class_code) >= 2 else "77"
        l2 = manage_class_code[:4] if len(manage_class_code) >= 4 else l1
        return l1, l2, None, "project_parent_imx"
    if manage_class_code:
        l1 = manage_class_code[:2]
        l2 = manage_class_code[:4] if len(manage_class_code) >= 4 else l1
        return l1, l2, None, "temp_66" if l1 == "66" else "other"
    return (c[:2] if len(c) >= 2 and c[:2].isdigit() else "99"), "", None, "other"


async def ensure_catalog_populated(db: AsyncSession) -> None:
    cnt = int(
        (await db.execute(text("SELECT COUNT(*) FROM eng_material_catalog"))).scalar() or 0
    )
    if cnt == 0:
        await refresh_material_catalog(db)


async def refresh_material_catalog(db: AsyncSession) -> dict[str, Any]:
    """从本地 sync_ys_records (master_material / mfg_bom / scm_current_stock) 全量重建治理宽表。"""
    now = _utc_now_naive()

    # 1. 聚合 BOM 母件/子件引用次数
    bom_parent_cnt: Counter[str] = Counter()
    bom_used_cnt: Counter[str] = Counter()
    bom_rows = (
        await db.execute(
            text(
                """
                SELECT raw_payload
                FROM sync_ys_records
                WHERE unit_key = 'mfg_bom'
                  AND is_mock = false
                  AND COALESCE(sync_status, 'active') = 'active'
                  AND COALESCE(status, '') <> 'DELETED'
                """
            )
        )
    ).scalars().all()
    for raw in bom_rows:
        try:
            obj = json.loads(raw) if isinstance(raw, str) else raw
        except (TypeError, ValueError):
            continue
        if not isinstance(obj, dict):
            continue
        p_code = _first_str(obj, "productCode", "parentCode", "materialCode", "bomCode").upper()
        if p_code:
            bom_parent_cnt[p_code] += 1
        c_code = _first_str(
            obj,
            "componentCode",
            "childCode",
            "subMaterialCode",
            "bomComponent_productCode",
        ).upper()
        if c_code:
            bom_used_cnt[c_code] += 1
        children = obj.get("bomComponent") or obj.get("components") or []
        if isinstance(children, list):
            for ch in children:
                if isinstance(ch, dict):
                    cc = _first_str(ch, "productCode", "materialCode", "code").upper()
                    if cc:
                        bom_used_cnt[cc] += 1

    # 2. 聚合当前现存量
    stock_qty: dict[str, Decimal] = defaultdict(lambda: Decimal(0))
    stock_rows = (
        await db.execute(
            text(
                """
                SELECT raw_payload
                FROM sync_ys_records
                WHERE unit_key = 'scm_current_stock'
                  AND is_mock = false
                  AND COALESCE(sync_status, 'active') = 'active'
                  AND COALESCE(status, '') <> 'DELETED'
                """
            )
        )
    ).scalars().all()
    for raw in stock_rows:
        try:
            obj = json.loads(raw) if isinstance(raw, str) else raw
        except (TypeError, ValueError):
            continue
        if not isinstance(obj, dict):
            continue
        code = _first_str(obj, "product_code", "productCode", "materialCode", "code").upper()
        if not code:
            continue
        qty_raw = obj.get("currentqty") or obj.get("currentQty") or obj.get("availableqty") or 0
        try:
            stock_qty[code] += Decimal(str(qty_raw))
        except (InvalidOperation, ValueError):
            continue

    # 3. 解析全量 master_material
    mat_rows = (
        await db.execute(
            text(
                """
                SELECT raw_payload, synced_at
                FROM sync_ys_records
                WHERE unit_key = 'master_material'
                  AND is_mock = false
                  AND COALESCE(sync_status, 'active') = 'active'
                  AND COALESCE(status, '') <> 'DELETED'
                """
            )
        )
    ).mappings().all()

    parsed_items: list[dict[str, Any]] = []
    fp_counter: Counter[str] = Counter()

    for r in mat_rows:
        raw = r.get("raw_payload")
        try:
            obj = json.loads(raw) if isinstance(raw, str) else raw
        except (TypeError, ValueError):
            continue
        if not isinstance(obj, dict):
            continue
        code = _first_str(obj, "code", "materialCode", "productCode").upper()
        if not code:
            continue

        name = _first_str(obj, "name", "materialName", "productName")
        model = _first_str(obj, "model", "modelDescription")
        spec = _first_str(obj, "spec", "specification", "modelDescription")
        if spec == model:
            spec = _first_str(obj, "specification", "spec")
        params_text = _first_str(obj, "params", "memo", "remark", "description")
        brand = _first_str(obj, "brandName", "brand_name", "productBrandName")
        unit = _first_str(obj, "unitName", "unit_name", "mainUnitName")
        cert_text = _first_str(obj, "cert", "certificate", "define1")
        std_text = _first_str(obj, "standard", "execStandard", "define2")
        mc_code = _first_str(obj, "manageClassCode", "manageClass_code", "productClassCode")
        mc_name = _first_str(obj, "manageClassName", "manageClass_name", "productClassName")
        creator = _first_str(obj, "creator", "creatorName")

        stop_flag = obj.get("stopstatus")
        enable_flag = obj.get("enable")
        if stop_flag in (True, 1, "1", "true", "True") or enable_flag in (False, 0, "0", "false", "False"):
            is_enabled = False
        else:
            is_enabled = True

        l1, l2, seq_no, code_pattern = _classify_code(code, mc_code)
        norm_text = normalize_text(f"{code} {name} {model} {spec} {params_text} {brand}")
        tokens = extract_model_tokens(name, model, spec, params_text)
        fp = build_canonical_fingerprint(name, model, spec, brand)
        if fp and is_enabled:
            fp_counter[fp] += 1

        p_cnt = bom_parent_cnt.get(code, 0)
        u_cnt = bom_used_cnt.get(code, 0)
        qty = stock_qty.get(code, Decimal(0))

        if code_pattern == "project_parent_imx" or (p_cnt > 0 and l1 in ("77", "11", "12")):
            role_type = "project_parent"
        elif p_cnt > 0:
            role_type = "semi_parent"
        elif u_cnt > 0 or qty > Decimal(0):
            role_type = "component"
        else:
            role_type = "unused"

        parsed_items.append(
            {
                "material_code": code,
                "material_name": name[:500],
                "model": model[:500],
                "spec": spec[:500],
                "params_text": params_text[:2000],
                "brand": brand[:120],
                "unit": unit[:60],
                "cert_text": cert_text[:240],
                "std_text": std_text[:240],
                "manage_class_code": mc_code[:60],
                "manage_class_name": mc_name[:240],
                "is_enabled": is_enabled,
                "creator": creator[:120],
                "ys_updated_at": r.get("synced_at"),
                "l1_code": l1[:16],
                "l2_code": l2[:16],
                "seq_no": seq_no,
                "code_pattern": code_pattern,
                "normalized_search_text": norm_text,
                "model_tokens": json.dumps(tokens, ensure_ascii=False),
                "canonical_fingerprint": fp,
                "role_type": role_type,
                "bom_parent_count": p_cnt,
                "bom_used_count": u_cnt,
                "current_stock_qty": qty,
                "refreshed_at": now,
            }
        )

    # 4. 计算每条物料的体检异常标签
    for item in parsed_items:
        flags: list[str] = []
        if _TEST_DIRTY_RE.search(f"{item['material_name']} {item['model']}"):
            flags.append("test_dirty")
        if item["code_pattern"] == "temp_66" or item["l1_code"] == "66":
            flags.append("temp_66")
        mc = item["manage_class_code"]
        if (
            item["code_pattern"] == "standard_7digit"
            and mc
            and len(mc) >= 4
            and mc[:4] != item["l2_code"]
        ):
            flags.append("class_mismatch")
        if item["canonical_fingerprint"] and fp_counter.get(item["canonical_fingerprint"], 0) > 1:
            flags.append("suspected_dup")
        if (
            item["is_enabled"]
            and item["bom_parent_count"] == 0
            and item["bom_used_count"] == 0
            and item["current_stock_qty"] <= Decimal(0)
            and item["l1_code"] not in ("10", "88", "98")
        ):
            flags.append("zombie")
        item["health_flags"] = json.dumps(flags, ensure_ascii=False)

    # 5. 批量 UPSERT 并清理已消失物料
    upsert_sql = text(
        """
        INSERT INTO eng_material_catalog (
            material_code, material_name, model, spec, params_text, brand, unit,
            cert_text, std_text, manage_class_code, manage_class_name, is_enabled,
            creator, ys_updated_at, l1_code, l2_code, seq_no, code_pattern,
            normalized_search_text, model_tokens, canonical_fingerprint,
            role_type, bom_parent_count, bom_used_count, current_stock_qty,
            health_flags, refreshed_at
        ) VALUES (
            :material_code, :material_name, :model, :spec, :params_text, :brand, :unit,
            :cert_text, :std_text, :manage_class_code, :manage_class_name, :is_enabled,
            :creator, :ys_updated_at, :l1_code, :l2_code, :seq_no, :code_pattern,
            :normalized_search_text, CAST(:model_tokens AS jsonb), :canonical_fingerprint,
            :role_type, :bom_parent_count, :bom_used_count, :current_stock_qty,
            CAST(:health_flags AS jsonb), :refreshed_at
        )
        ON CONFLICT (material_code) DO UPDATE SET
            material_name = EXCLUDED.material_name,
            model = EXCLUDED.model,
            spec = EXCLUDED.spec,
            params_text = EXCLUDED.params_text,
            brand = EXCLUDED.brand,
            unit = EXCLUDED.unit,
            cert_text = EXCLUDED.cert_text,
            std_text = EXCLUDED.std_text,
            manage_class_code = EXCLUDED.manage_class_code,
            manage_class_name = EXCLUDED.manage_class_name,
            is_enabled = EXCLUDED.is_enabled,
            creator = EXCLUDED.creator,
            ys_updated_at = EXCLUDED.ys_updated_at,
            l1_code = EXCLUDED.l1_code,
            l2_code = EXCLUDED.l2_code,
            seq_no = EXCLUDED.seq_no,
            code_pattern = EXCLUDED.code_pattern,
            normalized_search_text = EXCLUDED.normalized_search_text,
            model_tokens = EXCLUDED.model_tokens,
            canonical_fingerprint = EXCLUDED.canonical_fingerprint,
            role_type = EXCLUDED.role_type,
            bom_parent_count = EXCLUDED.bom_parent_count,
            bom_used_count = EXCLUDED.bom_used_count,
            current_stock_qty = EXCLUDED.current_stock_qty,
            health_flags = EXCLUDED.health_flags,
            refreshed_at = EXCLUDED.refreshed_at
        """
    )

    batch_size = 500
    for i in range(0, len(parsed_items), batch_size):
        await db.execute(upsert_sql, parsed_items[i : i + batch_size])

    if parsed_items:
        await db.execute(
            text("DELETE FROM eng_material_catalog WHERE refreshed_at < :now"),
            {"now": now},
        )
    await db.commit()

    return {
        "refreshed_count": len(parsed_items),
        "refreshed_at": now.isoformat(),
    }


async def get_overview(db: AsyncSession) -> dict[str, Any]:
    await ensure_catalog_populated(db)
    row = (
        await db.execute(
            text(
                """
                SELECT
                    COUNT(*)::int AS total_count,
                    COUNT(*) FILTER (WHERE is_enabled)::int AS enabled_count,
                    COUNT(*) FILTER (WHERE NOT is_enabled)::int AS disabled_count,
                    COUNT(*) FILTER (WHERE role_type IN ('project_parent', 'semi_parent'))::int AS parent_count,
                    COUNT(*) FILTER (WHERE role_type = 'component')::int AS component_count,
                    COUNT(*) FILTER (WHERE health_flags ? 'temp_66')::int AS temp_66_count,
                    COUNT(*) FILTER (WHERE health_flags ? 'class_mismatch' OR health_flags ? 'test_dirty')::int AS mismatch_dirty_count,
                    COUNT(*) FILTER (WHERE health_flags ? 'suspected_dup')::int AS suspected_dup_rows,
                    COUNT(*) FILTER (WHERE health_flags ? 'zombie')::int AS zombie_count,
                    MAX(refreshed_at) AS last_refreshed_at
                FROM eng_material_catalog
                """
            )
        )
    ).mappings().first()

    dup_groups = int(
        (
            await db.execute(
                text(
                    """
                    SELECT COUNT(*) FROM (
                        SELECT canonical_fingerprint
                        FROM eng_material_catalog
                        WHERE is_enabled = true AND canonical_fingerprint <> ''
                        GROUP BY canonical_fingerprint
                        HAVING COUNT(*) > 1
                    ) t
                    """
                )
            )
        ).scalar()
        or 0
    )

    gov_count = int(
        (
            await db.execute(
                text(
                    """
                    SELECT COUNT(*) FROM eng_material_governance
                    WHERE sub_category_l3 <> '' OR disable_reason <> '' OR replacement_code <> ''
                    """
                )
            )
        ).scalar()
        or 0
    )

    req_pending = int(
        (
            await db.execute(
                text("SELECT COUNT(*) FROM eng_material_requests WHERE status = 'pending'")
            )
        ).scalar()
        or 0
    )

    wm = (
        await db.execute(
            text("SELECT last_synced_at FROM sync_ys_watermarks WHERE domain = 'master_material' LIMIT 1")
        )
    ).mappings().first()

    r = dict(row or {})
    return {
        "total_count": r.get("total_count", 0),
        "enabled_count": r.get("enabled_count", 0),
        "disabled_count": r.get("disabled_count", 0),
        "parent_count": r.get("parent_count", 0),
        "component_count": r.get("component_count", 0),
        "temp_66_count": r.get("temp_66_count", 0),
        "mismatch_dirty_count": r.get("mismatch_dirty_count", 0),
        "suspected_dup_groups": dup_groups,
        "suspected_dup_rows": r.get("suspected_dup_rows", 0),
        "zombie_count": r.get("zombie_count", 0),
        "governed_count": gov_count,
        "pending_requests_count": req_pending,
        "last_refreshed_at": (
            r["last_refreshed_at"].isoformat() if r.get("last_refreshed_at") else None
        ),
        "master_material_synced_at": (
            wm["last_synced_at"].isoformat() if wm and wm.get("last_synced_at") else None
        ),
    }


async def get_category_tree(db: AsyncSession) -> list[dict[str, Any]]:
    await ensure_catalog_populated(db)
    rows = (
        await db.execute(
            text(
                """
                SELECT
                    c.l1_code,
                    c.l2_code,
                    COALESCE(NULLIF(MAX(c.manage_class_name), ''), c.l2_code) AS l2_name,
                    COALESCE(g.sub_category_l3, '') AS l3_name,
                    COUNT(*)::int AS item_count,
                    COUNT(*) FILTER (WHERE c.is_enabled)::int AS enabled_count,
                    COUNT(*) FILTER (WHERE jsonb_array_length(c.health_flags) > 0)::int AS anomaly_count,
                    MAX(c.seq_no) AS max_seq_no
                FROM eng_material_catalog c
                LEFT JOIN eng_material_governance g ON g.material_code = c.material_code
                GROUP BY c.l1_code, c.l2_code, COALESCE(g.sub_category_l3, '')
                ORDER BY c.l1_code ASC, c.l2_code ASC, l3_name ASC
                """
            )
        )
    ).mappings().all()

    l1_map: dict[str, dict[str, Any]] = {}
    l2_map: dict[tuple[str, str], dict[str, Any]] = {}

    for r in rows:
        l1 = str(r["l1_code"] or "99")
        l2 = str(r["l2_code"] or "")
        l3 = str(r["l3_name"] or "")
        cnt = int(r["item_count"] or 0)
        en = int(r["enabled_count"] or 0)
        anom = int(r["anomaly_count"] or 0)
        max_seq = r["max_seq_no"]

        if l1 not in l1_map:
            l1_map[l1] = {
                "code": l1,
                "name": L1_NAME_MAP.get(l1, f"大类 {l1}"),
                "item_count": 0,
                "enabled_count": 0,
                "anomaly_count": 0,
                "children": [],
            }
        l1_map[l1]["item_count"] += cnt
        l1_map[l1]["enabled_count"] += en
        l1_map[l1]["anomaly_count"] += anom

        if l2:
            key = (l1, l2)
            if key not in l2_map:
                node = {
                    "code": l2,
                    "name": str(r["l2_name"] or l2),
                    "item_count": 0,
                    "enabled_count": 0,
                    "anomaly_count": 0,
                    "max_seq_no": max_seq,
                    "next_suggested_code": (
                        f"{l2}{(int(max_seq) + 1):03d}" if max_seq is not None and len(l2) == 4 else f"{l2}001" if len(l2) == 4 else ""
                    ),
                    "l3_tags": [],
                }
                l2_map[key] = node
                l1_map[l1]["children"].append(node)
            node = l2_map[key]
            node["item_count"] += cnt
            node["enabled_count"] += en
            node["anomaly_count"] += anom
            if max_seq is not None and (node["max_seq_no"] is None or int(max_seq) > int(node["max_seq_no"])):
                node["max_seq_no"] = int(max_seq)
                if len(l2) == 4:
                    node["next_suggested_code"] = f"{l2}{(int(max_seq) + 1):03d}"
            if l3:
                node["l3_tags"].append({"name": l3, "item_count": cnt})

    return list(l1_map.values())


async def list_materials(
    db: AsyncSession,
    *,
    q: str = "",
    l1_code: str = "",
    l2_code: str = "",
    l3_name: str = "",
    role_type: str = "",
    enabled: str = "all",
    health_flag: str = "",
    page: int = 1,
    page_size: int = 30,
) -> dict[str, Any]:
    await ensure_catalog_populated(db)
    wheres: list[str] = ["1=1"]
    params: dict[str, Any] = {}

    if l1_code:
        wheres.append("c.l1_code = :l1_code")
        params["l1_code"] = l1_code
    if l2_code:
        wheres.append("c.l2_code = :l2_code")
        params["l2_code"] = l2_code
    if l3_name:
        wheres.append("COALESCE(g.sub_category_l3, '') = :l3_name")
        params["l3_name"] = l3_name
    if role_type:
        if role_type == "parents":
            wheres.append("c.role_type IN ('project_parent', 'semi_parent')")
        else:
            wheres.append("c.role_type = :role_type")
            params["role_type"] = role_type
    if enabled == "true":
        wheres.append("c.is_enabled = true")
    elif enabled == "false":
        wheres.append("c.is_enabled = false")
    if health_flag:
        if health_flag == "mismatch_or_dirty":
            wheres.append("(c.health_flags ? 'class_mismatch' OR c.health_flags ? 'test_dirty')")
        else:
            wheres.append("c.health_flags ? :health_flag")
            params["health_flag"] = health_flag

    if q.strip():
        terms = normalize_text(q).split()
        for idx, term in enumerate(terms[:6]):
            pk = f"q_{idx}"
            wheres.append(
                f"(c.normalized_search_text LIKE :{pk} OR UPPER(c.material_code) LIKE :{pk} OR UPPER(COALESCE(g.sub_category_l3, '')) LIKE :{pk})"
            )
            params[pk] = f"%{term}%"

    where_sql = " AND ".join(wheres)
    total = int(
        (
            await db.execute(
                text(
                    f"""
                    SELECT COUNT(*)
                    FROM eng_material_catalog c
                    LEFT JOIN eng_material_governance g ON g.material_code = c.material_code
                    WHERE {where_sql}
                    """
                ),
                params,
            )
        ).scalar()
        or 0
    )

    offset = max(0, (page - 1) * page_size)
    rows = (
        await db.execute(
            text(
                f"""
                SELECT
                    c.material_code, c.material_name, c.model, c.spec, c.params_text,
                    c.brand, c.unit, c.manage_class_code, c.manage_class_name,
                    c.is_enabled, c.l1_code, c.l2_code, c.seq_no, c.code_pattern,
                    c.role_type, c.bom_parent_count, c.bom_used_count,
                    c.current_stock_qty, c.health_flags, c.ys_updated_at,
                    COALESCE(g.sub_category_l3, '') AS sub_category_l3,
                    COALESCE(g.custom_tags, '[]'::jsonb) AS custom_tags,
                    COALESCE(g.disable_reason, '') AS disable_reason,
                    COALESCE(g.replacement_code, '') AS replacement_code,
                    COALESCE(g.governance_note, '') AS governance_note
                FROM eng_material_catalog c
                LEFT JOIN eng_material_governance g ON g.material_code = c.material_code
                WHERE {where_sql}
                ORDER BY c.is_enabled DESC, c.bom_used_count DESC, c.material_code ASC
                LIMIT :limit OFFSET :offset
                """
            ),
            {**params, "limit": page_size, "offset": offset},
        )
    ).mappings().all()

    items = []
    for r in rows:
        d = dict(r)
        d["current_stock_qty"] = float(d["current_stock_qty"] or 0)
        d["ys_updated_at"] = d["ys_updated_at"].isoformat() if d.get("ys_updated_at") else None
        items.append(d)

    return {
        "total": total,
        "page": page,
        "page_size": page_size,
        "items": items,
    }


async def _next_suggested_code(db: AsyncSession, l2_code: str) -> str:
    clean = l2_code.strip()
    if len(clean) != 4 or not clean.isdigit():
        return ""
    max_seq = (
        await db.execute(
            text(
                """
                SELECT MAX(seq_no)
                FROM eng_material_catalog
                WHERE l2_code = :l2 AND seq_no IS NOT NULL
                """
            ),
            {"l2": clean},
        )
    ).scalar()
    next_num = (int(max_seq) + 1) if max_seq is not None else 1
    return f"{clean}{next_num:03d}"


async def run_dedup_check(
    db: AsyncSession,
    *,
    material_name: str,
    model: str = "",
    spec: str = "",
    brand: str = "",
    l2_code: str = "",
) -> dict[str, Any]:
    """4 级防重检索引擎（L1 型号跨列精确 -> L2 标准化指纹 -> L3 同类 pg_trgm Top-5 -> L4 停用替代码）。"""
    await ensure_catalog_populated(db)
    tokens = extract_model_tokens(material_name, model, spec)
    fp = build_canonical_fingerprint(material_name, model, spec, brand)
    query_norm = normalize_text(f"{material_name} {model} {spec} {brand}")
    suggested_code = await _next_suggested_code(db, l2_code)

    l1_hits: list[dict[str, Any]] = []
    l2_hits: list[dict[str, Any]] = []
    l3_hits: list[dict[str, Any]] = []

    if tokens:
        rows = (
            await db.execute(
                text(
                    """
                    SELECT
                        c.material_code, c.material_name, c.model, c.spec, c.brand, c.unit,
                        c.l2_code, c.manage_class_name, c.is_enabled, c.bom_used_count,
                        c.current_stock_qty,
                        COALESCE(g.disable_reason, '') AS disable_reason,
                        COALESCE(g.replacement_code, '') AS replacement_code
                    FROM eng_material_catalog c
                    LEFT JOIN eng_material_governance g ON g.material_code = c.material_code
                    WHERE c.model_tokens ?| CAST(:tokens AS text[])
                    ORDER BY c.is_enabled DESC, c.bom_used_count DESC
                    LIMIT 8
                    """
                ),
                {"tokens": tokens},
            )
        ).mappings().all()
        l1_hits = [
            {**dict(r), "current_stock_qty": float(r["current_stock_qty"] or 0), "match_level": "L1_MODEL_EXACT"}
            for r in rows
        ]

    if fp:
        rows = (
            await db.execute(
                text(
                    """
                    SELECT
                        c.material_code, c.material_name, c.model, c.spec, c.brand, c.unit,
                        c.l2_code, c.manage_class_name, c.is_enabled, c.bom_used_count,
                        c.current_stock_qty,
                        COALESCE(g.disable_reason, '') AS disable_reason,
                        COALESCE(g.replacement_code, '') AS replacement_code
                    FROM eng_material_catalog c
                    LEFT JOIN eng_material_governance g ON g.material_code = c.material_code
                    WHERE c.canonical_fingerprint = :fp
                    ORDER BY c.is_enabled DESC, c.bom_used_count DESC
                    LIMIT 8
                    """
                ),
                {"fp": fp},
            )
        ).mappings().all()
        l2_hits = [
            {**dict(r), "current_stock_qty": float(r["current_stock_qty"] or 0), "match_level": "L2_FINGERPRINT"}
            for r in rows
        ]

    if query_norm:
        l2_filter = "AND c.l2_code = :l2_code" if l2_code.strip() else ""
        rows = (
            await db.execute(
                text(
                    f"""
                    SELECT
                        c.material_code, c.material_name, c.model, c.spec, c.brand, c.unit,
                        c.l2_code, c.manage_class_name, c.is_enabled, c.bom_used_count,
                        c.current_stock_qty,
                        COALESCE(g.disable_reason, '') AS disable_reason,
                        COALESCE(g.replacement_code, '') AS replacement_code,
                        similarity(c.normalized_search_text, :qnorm) AS sim_score
                    FROM eng_material_catalog c
                    LEFT JOIN eng_material_governance g ON g.material_code = c.material_code
                    WHERE similarity(c.normalized_search_text, :qnorm) >= 0.25
                    {l2_filter}
                    ORDER BY sim_score DESC, c.is_enabled DESC
                    LIMIT 5
                    """
                ),
                {"qnorm": query_norm, "l2_code": l2_code.strip()},
            )
        ).mappings().all()
        l3_hits = [
            {
                **dict(r),
                "current_stock_qty": float(r["current_stock_qty"] or 0),
                "sim_score": round(float(r["sim_score"] or 0), 3),
                "match_level": "L3_SIMILARITY",
            }
            for r in rows
        ]

    # 汇总决策：红(BLOCK_EXISTING) / 橙(DISABLED_REPLACEMENT) / 黄(WARN_SIMILAR) / 绿(ALLOW_NEW)
    all_strong = l1_hits + [x for x in l2_hits if x["material_code"] not in {y["material_code"] for y in l1_hits}]
    active_strong = [x for x in all_strong if x["is_enabled"]]
    disabled_strong = [x for x in all_strong if not x["is_enabled"]]

    if active_strong:
        decision = "BLOCK_EXISTING"
        summary = f"命中 {len(active_strong)} 条在用精确/同指纹物料（如 {active_strong[0]['material_code']}），建议直接复用，禁止新建重复码。"
    elif disabled_strong:
        first_dis = disabled_strong[0]
        if first_dis.get("replacement_code"):
            decision = "DISABLED_USE_REPLACEMENT"
            summary = (
                f"命中已停用物料 {first_dis['material_code']}，"
                f"已指定替代编码 {first_dis['replacement_code']}，禁止复启旧码，请直接使用替代码。"
            )
        else:
            decision = "DISABLED_REVIEW_REACTIVATE"
            summary = f"命中已停用物料 {first_dis['material_code']}（未指定替代码），请评估是否走「复启申请」而非新建编码。"
    elif l3_hits and l3_hits[0]["sim_score"] >= 0.45:
        decision = "WARN_SIMILAR"
        summary = f"发现 {len(l3_hits)} 条高相似候选物料（最高相似度 {int(l3_hits[0]['sim_score'] * 100)}%），请逐条核对差异后再决定新建。"
    else:
        decision = "ALLOW_NEW"
        summary = (
            f"未发现重复物料，允许新建。建议编码：{suggested_code}"
            if suggested_code
            else "未发现重复物料，允许新建（选定 4 位二级分类后可自动生成 MAX+1 建议编码）。"
        )

    return {
        "decision": decision,
        "summary": summary,
        "suggested_code": suggested_code,
        "extracted_tokens": tokens,
        "canonical_fingerprint": fp,
        "l1_hits": l1_hits,
        "l2_hits": l2_hits,
        "l3_hits": l3_hits,
    }


async def upsert_governance(
    db: AsyncSession,
    *,
    material_code: str,
    sub_category_l3: str = "",
    custom_tags: list[str] | None = None,
    disable_reason: str = "",
    replacement_code: str = "",
    governance_note: str = "",
    updated_by: str = "",
) -> dict[str, Any]:
    now = _utc_now_naive()
    tags_json = json.dumps(custom_tags or [], ensure_ascii=False)
    await db.execute(
        text(
            """
            INSERT INTO eng_material_governance (
                material_code, sub_category_l3, custom_tags,
                disable_reason, replacement_code, governance_note,
                updated_by, updated_at
            ) VALUES (
                :code, :l3, CAST(:tags AS jsonb),
                :reason, :repl, :note, :by, :now
            )
            ON CONFLICT (material_code) DO UPDATE SET
                sub_category_l3 = EXCLUDED.sub_category_l3,
                custom_tags = EXCLUDED.custom_tags,
                disable_reason = EXCLUDED.disable_reason,
                replacement_code = EXCLUDED.replacement_code,
                governance_note = EXCLUDED.governance_note,
                updated_by = EXCLUDED.updated_by,
                updated_at = EXCLUDED.updated_at
            """
        ),
        {
            "code": material_code.strip().upper(),
            "l3": sub_category_l3.strip()[:120],
            "tags": tags_json,
            "reason": disable_reason.strip(),
            "repl": replacement_code.strip().upper()[:120],
            "note": governance_note.strip()[:1000],
            "by": updated_by[:120],
            "now": now,
        },
    )
    await db.commit()
    return {
        "material_code": material_code.strip().upper(),
        "sub_category_l3": sub_category_l3.strip()[:120],
        "custom_tags": custom_tags or [],
        "disable_reason": disable_reason.strip(),
        "replacement_code": replacement_code.strip().upper()[:120],
        "governance_note": governance_note.strip()[:1000],
        "updated_at": now.isoformat(),
    }


async def get_health_audit(
    db: AsyncSession,
    *,
    audit_type: str = "suspected_dup",
    limit: int = 100,
) -> dict[str, Any]:
    await ensure_catalog_populated(db)
    if audit_type == "suspected_dup":
        fp_rows = (
            await db.execute(
                text(
                    """
                    SELECT canonical_fingerprint, COUNT(*)::int AS cnt
                    FROM eng_material_catalog
                    WHERE is_enabled = true AND canonical_fingerprint <> ''
                    GROUP BY canonical_fingerprint
                    HAVING COUNT(*) > 1
                    ORDER BY cnt DESC
                    LIMIT :lim
                    """
                ),
                {"lim": min(limit, 50)},
            )
        ).mappings().all()
        fps = [str(r["canonical_fingerprint"]) for r in fp_rows]
        groups: list[dict[str, Any]] = []
        if fps:
            mat_rows = (
                await db.execute(
                    text(
                        """
                        SELECT
                            c.material_code, c.material_name, c.model, c.spec, c.brand, c.unit,
                            c.l2_code, c.manage_class_name, c.bom_used_count, c.current_stock_qty,
                            c.canonical_fingerprint
                        FROM eng_material_catalog c
                        WHERE c.is_enabled = true
                          AND c.canonical_fingerprint = ANY(CAST(:fps AS text[]))
                        ORDER BY c.canonical_fingerprint, c.bom_used_count DESC, c.material_code ASC
                        """
                    ),
                    {"fps": fps},
                )
            ).mappings().all()
            by_fp: dict[str, list[dict[str, Any]]] = defaultdict(list)
            for m in mat_rows:
                by_fp[str(m["canonical_fingerprint"])].append(
                    {**dict(m), "current_stock_qty": float(m["current_stock_qty"] or 0)}
                )
            for fp in fps:
                members = by_fp.get(fp, [])
                if len(members) > 1:
                    groups.append(
                        {
                            "fingerprint": fp,
                            "count": len(members),
                            "recommended_keep": members[0]["material_code"],
                            "members": members,
                        }
                    )
        return {"audit_type": audit_type, "total": len(groups), "groups": groups, "items": []}

    flag_filter = {
        "class_mismatch": "(c.health_flags ? 'class_mismatch' OR c.health_flags ? 'test_dirty')",
        "temp_66": "c.health_flags ? 'temp_66'",
        "zombie": "c.health_flags ? 'zombie'",
    }.get(audit_type, "jsonb_array_length(c.health_flags) > 0")

    rows = (
        await db.execute(
            text(
                f"""
                SELECT
                    c.material_code, c.material_name, c.model, c.spec, c.unit,
                    c.l1_code, c.l2_code, c.manage_class_code, c.manage_class_name,
                    c.is_enabled, c.role_type, c.bom_parent_count, c.bom_used_count,
                    c.current_stock_qty, c.health_flags
                FROM eng_material_catalog c
                WHERE {flag_filter}
                ORDER BY c.bom_used_count DESC, c.material_code ASC
                LIMIT :lim
                """
            ),
            {"lim": limit},
        )
    ).mappings().all()
    items = [{**dict(r), "current_stock_qty": float(r["current_stock_qty"] or 0)} for r in rows]
    return {"audit_type": audit_type, "total": len(items), "groups": [], "items": items}


# ---------------------------------------------------------------------------
# Phase 2 预留：新建/复启查重申请单 + 同步核销闭环
# ---------------------------------------------------------------------------


async def list_requests(db: AsyncSession, *, status_filter: str = "") -> list[dict[str, Any]]:
    where = "WHERE status = :st" if status_filter else ""
    rows = (
        await db.execute(
            text(
                f"""
                SELECT * FROM eng_material_requests
                {where}
                ORDER BY created_at DESC
                LIMIT 100
                """
            ),
            {"st": status_filter} if status_filter else {},
        )
    ).mappings().all()
    out: list[dict[str, Any]] = []
    for r in rows:
        d = dict(r)
        for dt_k in ("created_at", "reviewed_at", "synced_verified_at"):
            d[dt_k] = d[dt_k].isoformat() if d.get(dt_k) else None
        out.append(d)
    return out


async def create_request(
    db: AsyncSession,
    *,
    request_type: str,
    l2_code: str,
    material_name: str,
    model: str = "",
    spec: str = "",
    brand: str = "",
    unit: str = "",
    target_material_code: str = "",
    justification: str = "",
    requester_id: str = "",
) -> dict[str, Any]:
    dedup = await run_dedup_check(
        db,
        material_name=material_name,
        model=model,
        spec=spec,
        brand=brand,
        l2_code=l2_code,
    )
    req_id = f"MREQ-{_utc_now_naive().strftime('%Y%m%d%H%M%S')}-{uuid.uuid4().hex[:6].upper()}"
    now = _utc_now_naive()
    await db.execute(
        text(
            """
            INSERT INTO eng_material_requests (
                id, request_type, status, l2_code, material_name, model, spec,
                brand, unit, target_material_code, suggested_code, dedup_snapshot,
                justification, requester_id, created_at
            ) VALUES (
                :id, :rtype, 'pending', :l2, :name, :model, :spec,
                :brand, :unit, :target, :suggested, CAST(:snap AS jsonb),
                :just, :requester, :now
            )
            """
        ),
        {
            "id": req_id,
            "rtype": request_type,
            "l2": l2_code.strip(),
            "name": material_name.strip(),
            "model": model.strip(),
            "spec": spec.strip(),
            "brand": brand.strip(),
            "unit": unit.strip(),
            "target": target_material_code.strip().upper(),
            "suggested": dedup.get("suggested_code") or "",
            "snap": json.dumps(dedup, ensure_ascii=False),
            "just": justification.strip(),
            "requester": requester_id,
            "now": now,
        },
    )
    await db.commit()
    return {
        "id": req_id,
        "status": "pending",
        "suggested_code": dedup.get("suggested_code") or "",
        "dedup_decision": dedup.get("decision"),
        "created_at": now.isoformat(),
    }


async def review_request(
    db: AsyncSession,
    *,
    request_id: str,
    approve: bool,
    assigned_code: str = "",
    review_note: str = "",
    reviewer_id: str = "",
) -> dict[str, Any]:
    now = _utc_now_naive()
    next_status = "approved_wait_erp" if approve else "rejected"
    await db.execute(
        text(
            """
            UPDATE eng_material_requests
            SET status = :st,
                suggested_code = COALESCE(NULLIF(:code, ''), suggested_code),
                reviewer_id = :rev,
                review_note = :note,
                reviewed_at = :now
            WHERE id = :id
            """
        ),
        {
            "id": request_id,
            "st": next_status,
            "code": assigned_code.strip().upper(),
            "rev": reviewer_id,
            "note": review_note.strip(),
            "now": now,
        },
    )
    await db.commit()
    return {"id": request_id, "status": next_status, "reviewed_at": now.isoformat()}


async def verify_request_synced(db: AsyncSession, *, request_id: str) -> dict[str, Any]:
    row = (
        await db.execute(
            text("SELECT suggested_code, target_material_code FROM eng_material_requests WHERE id = :id"),
            {"id": request_id},
        )
    ).mappings().first()
    if not row:
        return {"id": request_id, "verified": False, "message": "未找到申请单"}
    check_code = (row.get("suggested_code") or row.get("target_material_code") or "").strip().upper()
    hit = (
        await db.execute(
            text("SELECT is_enabled FROM eng_material_catalog WHERE material_code = :code"),
            {"code": check_code},
        )
    ).mappings().first()
    if hit and hit.get("is_enabled"):
        now = _utc_now_naive()
        await db.execute(
            text(
                """
                UPDATE eng_material_requests
                SET status = 'synced_active', synced_verified_at = :now
                WHERE id = :id
                """
            ),
            {"id": request_id, "now": now},
        )
        await db.commit()
        return {
            "id": request_id,
            "verified": True,
            "material_code": check_code,
            "message": f"已在本地最新物料镜像中核验生效：{check_code}",
        }
    return {
        "id": request_id,
        "verified": False,
        "material_code": check_code,
        "message": f"暂未在最新镜像中查到已启用的 {check_code}，请先在 YonSuite 建档并触发同步。",
    }


# ---------------------------------------------------------------------------
# Phase 3 预留：CAD / 项目 BOM 批量自动配码与防重接口
# ---------------------------------------------------------------------------


async def run_cad_bom_batch_match(
    db: AsyncSession,
    *,
    source_name: str,
    project_code: str = "",
    rows: list[dict[str, Any]],
    created_by: str = "",
) -> dict[str, Any]:
    job_id = f"CADMAT-{_utc_now_naive().strftime('%Y%m%d%H%M%S')}-{uuid.uuid4().hex[:6].upper()}"
    results: list[dict[str, Any]] = []
    c_active = 0
    c_replaced = 0
    c_dup = 0
    c_new = 0

    for idx, row in enumerate(rows[:300], start=1):
        name = str(row.get("material_name") or "").strip()
        model = str(row.get("model") or "").strip()
        spec = str(row.get("spec") or "").strip()
        brand = str(row.get("brand") or "").strip()
        l2 = str(row.get("l2_code") or "").strip()
        res = await run_dedup_check(
            db,
            material_name=name,
            model=model,
            spec=spec,
            brand=brand,
            l2_code=l2,
        )
        dec = res["decision"]
        if dec == "BLOCK_EXISTING":
            c_active += 1
        elif dec == "DISABLED_USE_REPLACEMENT":
            c_replaced += 1
        elif dec in ("WARN_SIMILAR", "DISABLED_REVIEW_REACTIVATE"):
            c_dup += 1
        else:
            c_new += 1
        results.append(
            {
                "row_no": idx,
                "input": {"material_name": name, "model": model, "spec": spec, "brand": brand, "l2_code": l2},
                "decision": dec,
                "summary": res["summary"],
                "suggested_code": res["suggested_code"],
                "top_hit": (res["l1_hits"] or res["l2_hits"] or res["l3_hits"] or [None])[0],
            }
        )

    now = _utc_now_naive()
    payload = {"items": results}
    await db.execute(
        text(
            """
            INSERT INTO eng_material_cad_batch_jobs (
                id, source_name, project_code, total_rows,
                matched_active_count, matched_replaced_count,
                suspected_dup_count, need_new_count,
                result_payload, created_by, created_at
            ) VALUES (
                :id, :src, :prj, :tot, :ma, :mr, :sd, :nn,
                CAST(:payload AS jsonb), :by, :now
            )
            """
        ),
        {
            "id": job_id,
            "src": source_name[:240],
            "prj": project_code[:120],
            "tot": len(results),
            "ma": c_active,
            "mr": c_replaced,
            "sd": c_dup,
            "nn": c_new,
            "payload": json.dumps(payload, ensure_ascii=False),
            "by": created_by[:120],
            "now": now,
        },
    )
    await db.commit()
    return {
        "job_id": job_id,
        "total_rows": len(results),
        "matched_active_count": c_active,
        "matched_replaced_count": c_replaced,
        "suspected_dup_count": c_dup,
        "need_new_count": c_new,
        "items": results,
    }


async def get_cad_bom_batch_job(db: AsyncSession, *, job_id: str) -> dict[str, Any] | None:
    row = (
        await db.execute(
            text("SELECT * FROM eng_material_cad_batch_jobs WHERE id = :id"),
            {"id": job_id},
        )
    ).mappings().first()
    if not row:
        return None
    d = dict(row)
    d["created_at"] = d["created_at"].isoformat() if d.get("created_at") else None
    return d
