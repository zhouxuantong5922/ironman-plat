"""统一中文姓名纯小写全拼账号生成器（严格对齐《群晖 NAS 文控治理与权限管理操作手册》第 3.1 节）。

规则：
1. 优先匹配内置中文复姓/多音字姓氏词典（如 单->shan、解->xie、仇->qiu、区->ou、查->zha、曾->zeng 等）；
2. 其余汉字使用 pypinyin 转为无声调纯小写全拼，剔除非字母数字字符；
3. 出现重名时自动追加工号小写后缀（若无工号则顺延数字序号），确保全局唯一且稳定不变。
"""

from __future__ import annotations

import re
from typing import Any

from pypinyin import Style, lazy_pinyin
from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncSession

# 常见复姓与多音字姓氏校正词典（覆盖企业通讯录高频多音姓）
COMPOUND_SURNAMES: dict[str, str] = {
    "欧阳": "ouyang",
    "太史": "taishi",
    "端木": "duanmu",
    "上官": "shangguan",
    "司马": "sima",
    "东方": "dongfang",
    "独孤": "dugu",
    "南宫": "nangong",
    "万俟": "moqi",
    "闻人": "wenren",
    "夏侯": "xiahou",
    "诸葛": "zhuge",
    "尉迟": "yuchi",
    "公羊": "gongyang",
    "赫连": "helian",
    "澹台": "tantai",
    "皇甫": "huangfu",
    "长孙": "zhangsun",
    "宇文": "yuwen",
    "司徒": "situ",
    "鲜于": "xianyu",
    "令狐": "linghu",
    "单于": "chanyu",
    "慕容": "murong",
    "轩辕": "xuanyuan",
}

POLYPHONE_SURNAMES: dict[str, str] = {
    "单": "shan",
    "解": "xie",
    "仇": "qiu",
    "区": "ou",
    "查": "zha",
    "曾": "zeng",
    "沈": "shen",
    "尉": "yu",
    "乐": "yue",
    "盖": "ge",
    "任": "ren",
    "华": "hua",
    "纪": "ji",
    "折": "she",
    "种": "chong",
    "繁": "po",
    "缪": "miao",
    "朴": "piao",
    "员": "yun",
    "乜": "nie",
    "翟": "zhai",
    "燕": "yan",
    "阚": "kan",
    "覃": "qin",
    "重": "chong",
    "秘": "bi",
    "冼": "xian",
    "晟": "sheng",
    "柏": "bai",
    "隽": "juan",
    "逄": "pang",
    "郇": "xun",
    "句": "gou",
    "宁": "ning",
}

_SAFE_ALNUM_RE = re.compile(r"[^a-z0-9]+")


def sanitize_account_token(raw: str | None) -> str:
    return _SAFE_ALNUM_RE.sub("", (raw or "").strip().lower())


def chinese_name_to_pinyin_account(name: str | None, fallback: str = "user") -> str:
    """将中文姓名（或英文名）转换为纯小写全拼账号，内置多音字姓氏校正。"""
    clean = (name or "").strip()
    if not clean:
        return sanitize_account_token(fallback) or "user"

    # 若本身不含汉字，直接规范化为小写字母数字
    if not any("\u4e00" <= ch <= "\u9fff" for ch in clean):
        out = sanitize_account_token(clean)
        return out[:48] if out else (sanitize_account_token(fallback) or "user")

    prefix_py = ""
    rest = clean
    if len(clean) >= 2 and clean[:2] in COMPOUND_SURNAMES:
        prefix_py = COMPOUND_SURNAMES[clean[:2]]
        rest = clean[2:]
    elif clean[0] in POLYPHONE_SURNAMES:
        prefix_py = POLYPHONE_SURNAMES[clean[0]]
        rest = clean[1:]

    rest_parts = lazy_pinyin(rest, style=Style.NORMAL, errors="default") if rest else []
    raw_joined = prefix_py + "".join(rest_parts)
    # 群晖账号不允许 ü 等非 ASCII 字符，统一替换为 v
    normalized = sanitize_account_token(raw_joined.replace("ü", "v"))
    if not normalized:
        normalized = sanitize_account_token(fallback) or "user"
    return normalized[:48]


def chinese_text_to_pinyin_pair(text: str | None) -> tuple[str, str]:
    """返回中文文本的 (全拼, 首字母缩写)，用于汉字/全拼/简拼模糊检索（如 刘保彤 -> liubaotong, lbt）。"""
    clean = (text or "").strip()
    if not clean:
        return "", ""
    full_parts: list[str] = []
    init_parts: list[str] = []
    rest = clean
    if len(clean) >= 2 and clean[:2] in COMPOUND_SURNAMES:
        py = COMPOUND_SURNAMES[clean[:2]]
        full_parts.append(py)
        init_parts.extend(
            p[0] for p in lazy_pinyin(clean[:2], style=Style.FIRST_LETTER, errors="ignore") if p
        )
        rest = clean[2:]
    elif clean[0] in POLYPHONE_SURNAMES:
        py = POLYPHONE_SURNAMES[clean[0]]
        full_parts.append(py)
        init_parts.append(py[0])
        rest = clean[1:]

    if rest:
        for ch_py in lazy_pinyin(rest, style=Style.NORMAL, errors="default"):
            tok = sanitize_account_token(ch_py.replace("ü", "v"))
            if tok:
                full_parts.append(tok)
                init_parts.append(tok[0])

    full_str = sanitize_account_token("".join(full_parts))
    init_str = sanitize_account_token("".join(init_parts))
    return full_str, init_str


async def backfill_nas_usernames(
    db: AsyncSession,
    *,
    overwrite_existing: bool = False,
) -> dict[str, Any]:
    """幂等为 sys_users 补齐全局唯一的全拼 nas_username（重名自动追加工号后缀）。"""
    rows = (
        await db.execute(
            text(
                """
                SELECT id, auth_type, username, name, job_number, nas_username, is_active
                FROM sys_users
                ORDER BY
                    CASE WHEN is_active THEN 0 ELSE 1 END ASC,
                    CASE WHEN auth_type = 'dingtalk' THEN 0 ELSE 1 END ASC,
                    id ASC
                """
            )
        )
    ).mappings().all()

    taken: set[str] = set()
    if not overwrite_existing:
        for r in rows:
            existing = str(r["nas_username"] or "").strip().lower()
            if existing:
                taken.add(existing)

    updated_count = 0
    total_users = len(rows)
    assigned_samples: list[dict[str, str]] = []

    for r in rows:
        uid = str(r["id"])
        existing = str(r["nas_username"] or "").strip().lower()
        if existing and not overwrite_existing:
            continue

        auth_type = str(r["auth_type"] or "")
        if auth_type == "local" and r["username"]:
            base = sanitize_account_token(str(r["username"])) or "admin"
        else:
            fallback = str(r["username"] or r["job_number"] or uid)
            base = chinese_name_to_pinyin_account(str(r["name"] or ""), fallback=fallback)

        candidate = base
        if candidate in taken:
            jn = sanitize_account_token(str(r["job_number"] or ""))
            if jn and f"{base}{jn}" not in taken:
                candidate = f"{base}{jn}"[:64]
            else:
                suffix = 2
                while f"{base}{suffix}" in taken:
                    suffix += 1
                candidate = f"{base}{suffix}"[:64]

        taken.add(candidate)
        if candidate != existing:
            await db.execute(
                text("UPDATE sys_users SET nas_username = :nu WHERE id = :uid"),
                {"nu": candidate, "uid": uid},
            )
            updated_count += 1
            if len(assigned_samples) < 20:
                assigned_samples.append(
                    {"user_id": uid, "name": str(r["name"] or ""), "nas_username": candidate}
                )

    if updated_count > 0:
        await db.commit()

    return {
        "total_users": total_users,
        "updated_count": updated_count,
        "samples": assigned_samples,
    }
