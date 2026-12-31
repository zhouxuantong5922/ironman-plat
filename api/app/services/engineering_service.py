"""工程技术域核心引擎与服务层（方案 B：全栈落库 + 零幻觉确定性计算 + 钉钉分组 RBAC）。"""

from __future__ import annotations

import json
import math
import uuid
from datetime import datetime
from typing import Any

from fastapi import HTTPException, status
from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncSession

from app.schemas.engineering import (
    EngineeringGroupMappingItem,
    EngineeringPermissionProfile,
    IntakeCreateRequest,
    IntakeInputPayload,
    IntakeItem,
    IntakeUpdateRequest,
    MissingFieldItem,
    SelectionSnapshotItem,
    StandardRuleItem,
    StandardRuleUpsertRequest,
)

SENSITIVE_PRICE_ROLES: frozenset[str] = frozenset(
    {"admin", "it_admin", "exec", "finance", "purchase"}
)

DEFAULT_BRAND_WEIGHTS: dict[str, float] = {
    "region_owner_preference": 25.0,
    "pg16_stock_readiness": 25.0,
    "cost_margin_contribution": 25.0,
    "lead_time": 15.0,
    "quality_stability": 10.0,
}

# 钉钉组织树分组默认映射（支持在 eng_rbac_group_mappings 表手工覆盖）
DEFAULT_DINGTALK_GROUP_MAPPINGS: tuple[dict[str, Any], ...] = (
    {
        "dept_keyword": "EPC工程技术部",
        "group_label": "EPC工程技术部",
        "default_track": "EPC",
        "menu_permissions": {"1": "RW", "2": "RW", "3": "RW", "4": "RW", "5": "R", "6": "R"},
    },
    {
        "dept_keyword": "储能1组（宁德组）",
        "group_label": "储能1组（宁德组）",
        "default_track": "STORAGE_CATL",
        "menu_permissions": {"1": "RW", "2": "RW", "3": "RW", "4": "RW", "5": "R", "6": "R"},
    },
    {
        "dept_keyword": "储能2组（非宁德）",
        "group_label": "储能2组（非宁德）",
        "default_track": "STORAGE_NON_CATL",
        "menu_permissions": {"1": "RW", "2": "RW", "3": "RW", "4": "RW", "5": "R", "6": "R"},
    },
    {
        "dept_keyword": "储能小组（非宁德）",
        "group_label": "储能小组（非宁德）",
        "default_track": "STORAGE_NON_CATL",
        "menu_permissions": {"1": "RW", "2": "RW", "3": "RW", "4": "RW", "5": "R", "6": "R"},
    },
    {
        "dept_keyword": "产品组",
        "group_label": "产品组",
        "default_track": "ALL",
        "menu_permissions": {"1": "RW", "2": "RW", "3": "R", "4": "RW", "5": "R", "6": "RW"},
    },
    {
        "dept_keyword": "结构组",
        "group_label": "结构组",
        "default_track": "ALL",
        "menu_permissions": {"1": "R", "2": "R", "3": "RW", "4": "R", "5": "R", "6": "R"},
    },
    {
        "dept_keyword": "验证组",
        "group_label": "验证组",
        "default_track": "ALL",
        "menu_permissions": {
            "1": "R",
            "2": "R",
            "3": "R",
            "4": "R+Sign",
            "5": "RW",
            "6": "R",
        },
    },
    {
        "dept_keyword": "工艺组",
        "group_label": "工艺组",
        "default_track": "ALL",
        "menu_permissions": {"1": "R", "2": "R", "3": "R", "4": "R", "5": "RW", "6": "R"},
    },
    {
        "dept_keyword": "调试组",
        "group_label": "调试组",
        "default_track": "ALL",
        "menu_permissions": {"1": "R", "2": "R", "3": "R", "4": "R", "5": "RW", "6": "R"},
    },
    {
        "dept_keyword": "规范组",
        "group_label": "规范组 / 工程技术中心负责人",
        "default_track": "ALL",
        "menu_permissions": {
            "1": "R+Sign",
            "2": "R+Sign",
            "3": "R+Sign",
            "4": "R+Sign",
            "5": "R+Sign",
            "6": "RW",
        },
    },
)

DEFAULT_BRAND_CATALOG: list[dict[str, Any]] = [
    {
        "brand_code": "HONEYWELL",
        "brand_name": "霍尼韦尔 (Honeywell Notifier)",
        "certs": ["3C", "UL", "FM", "CE", "LPCB"],
        "protocols": ["Modbus", "BACnet", "CAN", "干接点"],
        "ip_rating": "IP65",
        "temp_min_c": -30,
        "temp_max_c": 70,
        "region_preference_score": 92.0,
        "cost_score": 74.0,
        "lead_time_days": 28,
        "lead_time_score": 78.0,
        "quality_score": 95.0,
        "reference_unit_cost_cny": 18500.0,
        "material_prefixes": ["HW-", "NOTI-", "0101"],
        "bom_items": [
            {"code": "HW-CTRL-NF3030", "name": "霍尼韦尔气体灭火控制器", "spec": "2回路/Modbus", "qty_base": 1, "unit_cost": 11200.0},
            {"code": "HW-DET-SMK01", "name": "霍尼韦尔光电感烟探测器", "spec": "IP65/UL+3C", "qty_per_zone": 2, "unit_cost": 680.0},
            {"code": "HW-DET-TEMP01", "name": "霍尼韦尔差定温探测器", "spec": "IP65/UL+3C", "qty_per_zone": 2, "unit_cost": 620.0},
            {"code": "HW-MCP-01", "name": "紧急启停手动按钮", "spec": "防误触护盖", "qty_per_zone": 1, "unit_cost": 420.0},
        ],
    },
    {
        "brand_code": "SIEMENS",
        "brand_name": "西门子 (Siemens Cerberus)",
        "certs": ["3C", "UL", "FM", "CE", "LPCB"],
        "protocols": ["Modbus", "BACnet", "IEC 61850", "干接点"],
        "ip_rating": "IP65",
        "temp_min_c": -25,
        "temp_max_c": 65,
        "region_preference_score": 90.0,
        "cost_score": 70.0,
        "lead_time_days": 35,
        "lead_time_score": 72.0,
        "quality_score": 96.0,
        "reference_unit_cost_cny": 20800.0,
        "material_prefixes": ["SIE-", "CERB-", "0102"],
        "bom_items": [
            {"code": "SIE-CTRL-XC10", "name": "西门子气体灭火控制盘", "spec": "Cerberus/BACnet", "qty_base": 1, "unit_cost": 12900.0},
            {"code": "SIE-DET-OP720", "name": "西门子光电感烟探测器", "spec": "UL/FM/CE", "qty_per_zone": 2, "unit_cost": 740.0},
            {"code": "SIE-DET-HI720", "name": "西门子热敏温度探测器", "spec": "UL/FM/CE", "qty_per_zone": 2, "unit_cost": 690.0},
            {"code": "SIE-MCP-DM11", "name": "西门子手动紧急启停按钮", "spec": "IP65", "qty_per_zone": 1, "unit_cost": 460.0},
        ],
    },
    {
        "brand_code": "JADEBIRD",
        "brand_name": "青鸟消防 (Jade Bird)",
        "certs": ["3C", "CE", "UL"],
        "protocols": ["Modbus", "CAN", "RS485", "干接点"],
        "ip_rating": "IP54",
        "temp_min_c": -20,
        "temp_max_c": 60,
        "region_preference_score": 84.0,
        "cost_score": 92.0,
        "lead_time_days": 12,
        "lead_time_score": 94.0,
        "quality_score": 86.0,
        "reference_unit_cost_cny": 9600.0,
        "material_prefixes": ["JB-", "JBF-", "0103"],
        "bom_items": [
            {"code": "JB-CTRL-5012", "name": "青鸟气体灭火控制器", "spec": "3C/CE/Modbus", "qty_base": 1, "unit_cost": 5200.0},
            {"code": "JB-DET-4100", "name": "青鸟复合感烟探测器", "spec": "3C/CE", "qty_per_zone": 2, "unit_cost": 260.0},
            {"code": "JB-DET-4102", "name": "青鸟感温探测器", "spec": "3C/CE", "qty_per_zone": 2, "unit_cost": 240.0},
            {"code": "JB-MCP-4131", "name": "青鸟紧急启停按钮", "spec": "3C", "qty_per_zone": 1, "unit_cost": 180.0},
        ],
    },
    {
        "brand_code": "GST",
        "brand_name": "海湾安全 (GST)",
        "certs": ["3C", "CE", "LPCB"],
        "protocols": ["Modbus", "RS485", "干接点"],
        "ip_rating": "IP54",
        "temp_min_c": -10,
        "temp_max_c": 55,
        "region_preference_score": 80.0,
        "cost_score": 89.0,
        "lead_time_days": 14,
        "lead_time_score": 90.0,
        "quality_score": 85.0,
        "reference_unit_cost_cny": 10200.0,
        "material_prefixes": ["GST-", "0104"],
        "bom_items": [
            {"code": "GST-CTRL-QKP04", "name": "海湾气体灭火控制盘", "spec": "3C/LPCB", "qty_base": 1, "unit_cost": 5600.0},
            {"code": "GST-DET-I9102", "name": "海湾光电感烟探测器", "spec": "3C/LPCB", "qty_per_zone": 2, "unit_cost": 280.0},
            {"code": "GST-DET-I9103", "name": "海湾差定温探测器", "spec": "3C/LPCB", "qty_per_zone": 2, "unit_cost": 250.0},
            {"code": "GST-MCP-9204", "name": "海湾紧急启停按钮", "spec": "3C", "qty_per_zone": 1, "unit_cost": 190.0},
        ],
    },
]

DEFAULT_ITP_BLOCKS: dict[str, list[dict[str, str]]] = {
    "HONEYWELL": [
        {"code": "ITP-HW-01", "item": "控制器箱体防护等级与接地电阻核查", "point": "W", "criteria": "接地电阻 ≤ 4Ω，柜门密封完好"},
        {"code": "ITP-HW-02", "item": "主备电源自动切换与蓄电池续航测试", "point": "H", "criteria": "主电断电无间断切备电，故障声光报警正常"},
        {"code": "ITP-HW-03", "item": "SLC 回路总线阻抗与终端电阻测量", "point": "W", "criteria": "回路阻抗符合 Notifier 手册要求，无短路/开路"},
        {"code": "ITP-HW-04", "item": "点位地址表与图纸编码逐一核对", "point": "W", "criteria": "100% 地址映射与电气原理图一致"},
        {"code": "ITP-HW-05", "item": "单探测器火警触发（仅声光预警，不喷放）", "point": "W", "criteria": "主机报火警且不触发电磁阀输出"},
        {"code": "ITP-HW-06", "item": "双区复合火警触发 30s 延时倒计时测试", "point": "H", "criteria": "烟+温复合报警启动 30s 延时，外置声光与放气指示灯联动"},
        {"code": "ITP-HW-07", "item": "延时期间紧急中止（Abort）功能验证", "point": "H", "criteria": "按下中止键立即复位延时，电磁阀不动作"},
        {"code": "ITP-HW-08", "item": "电磁阀驱动回路假负载输出电流测试", "point": "H", "criteria": "输出 DC24V / ≥1.5A 持续时间符合规范"},
        {"code": "ITP-HW-09", "item": "压力开关反馈与放气勿入灯联动测试", "point": "W", "criteria": "短接压力开关反馈后主机记录喷放事件"},
        {"code": "ITP-HW-10", "item": "Modbus/BACnet 上位机 BMS 通讯点表联调", "point": "H", "criteria": "火警/故障/手自动/喷放状态 100% 准确上送"},
        {"code": "ITP-HW-11", "item": "手自动转换钥匙开关权限与状态指示验证", "point": "W", "criteria": "手动位闭锁自动喷放，远程信号同步切换"},
        {"code": "ITP-HW-12", "item": "历史事件日志导出与掉电保持检查", "point": "W", "criteria": "掉电重启后最近 1000 条记录不丢失"},
    ],
    "SIEMENS": [
        {"code": "ITP-SIE-01", "item": "Cerberus 控制盘上电自检与固件版本核验", "point": "W", "criteria": "无硬件故障码，固件版本符合基线"},
        {"code": "ITP-SIE-02", "item": "主备电源切换与电池内阻检测", "point": "H", "criteria": "断电切换时间 0ms，充电电流正常"},
        {"code": "ITP-SIE-03", "item": "C-NET 总线拓扑识别与孤立器动作测试", "point": "W", "criteria": "单点短路仅隔离故障支路，其余设备在线"},
        {"code": "ITP-SIE-04", "item": "逻辑联动矩阵（Cause & Effect）逐条验证", "point": "H", "criteria": "与批准的因果矩阵 100% 吻合"},
        {"code": "ITP-SIE-05", "item": "一级预警（单探测器）声光输出验证", "point": "W", "criteria": "触发预报警，不启动灭火延时"},
        {"code": "ITP-SIE-06", "item": "二级联动（烟温复合）延时释放验证", "point": "H", "criteria": "30s 倒计时准确，HVAC/排风联锁停机"},
        {"code": "ITP-SIE-07", "item": "喷放中止与手动机械应急操作检查", "point": "H", "criteria": "电控中止有效，机械拉环铅封完好"},
        {"code": "ITP-SIE-08", "item": "启动瓶/电磁阀假负载驱动校验", "point": "H", "criteria": "24V 脉冲电压与回路监控电阻正常"},
        {"code": "ITP-SIE-09", "item": "气体释放压力反馈与门外警示灯验证", "point": "W", "criteria": "压力开关动作后门外放气灯常亮"},
        {"code": "ITP-SIE-10", "item": "BACnet/Modbus/IEC61850 协议联调", "point": "H", "criteria": "PCS/EMS 后台实时收到联动与故障报文"},
        {"code": "ITP-SIE-11", "item": "配置备份归档与操作员权限分级校验", "point": "W", "criteria": "工程备份文件归档至 NAS 受控目录"},
    ],
    "DEFAULT_CONTROLLER": [
        {"code": "ITP-GEN-01", "item": "气体灭火控制器主备电切换测试", "point": "H", "criteria": "主备电无缝切换，故障报警准确"},
        {"code": "ITP-GEN-02", "item": "烟温复合联动 30s 延时与紧急中止测试", "point": "H", "criteria": "延时与中止动作准确，无误喷放"},
        {"code": "ITP-GEN-03", "item": "电磁阀驱动回路假负载测试", "point": "H", "criteria": "24V 输出与断线巡检正常"},
        {"code": "ITP-GEN-04", "item": "Modbus/干接点上位机通讯联调", "point": "W", "criteria": "关键告警与状态点位 100% 准确"},
    ],
    "DETECTOR": [
        {"code": "ITP-DET-01", "item": "光电感烟探测器标准烟枪加烟响应测试", "point": "W", "criteria": "≤15s 触发报警，底座 LED 常亮且地址正确"},
        {"code": "ITP-DET-02", "item": "差定温探测器热风枪升温响应与复位测试", "point": "W", "criteria": "达到定温阈值可靠报警，冷却后可正常复位"},
    ],
    "MANUAL_BUTTON": [
        {"code": "ITP-MCP-01", "item": "门外紧急启动按钮按压触发喷放延时测试", "point": "H", "criteria": "按下即进入倒计时，防护罩完好无卡滞"},
        {"code": "ITP-MCP-02", "item": "门外紧急停止按钮闭锁喷放验证", "point": "H", "criteria": "延时内按下立即终止喷放输出并上报主机"},
    ],
}

DEFAULT_SOP_BLOCKS: list[dict[str, str]] = [
    {"step": "SOP-01", "stage": "瓶组间/柜体定位", "content": "核对集装箱防护区净容积与瓶组支架承重，按图纸定位钢瓶架并紧固防震抱箍", "check_point": "W"},
    {"step": "SOP-02", "stage": "管网与喷头装配", "content": "无缝钢管去毛刺、吹扫脱脂，按计算书核对喷头孔径与安装高度，严禁混装", "check_point": "H"},
    {"step": "SOP-03", "stage": "管网气压严密性试验", "content": "按 GB 50370/NFPA 2001 执行水压/气压强度及气密性保压试验并留存压力曲线", "check_point": "H"},
    {"step": "SOP-04", "stage": "弱电布线与防呆核线", "content": "消防总线采用耐火屏蔽双绞线，强弱电分槽敷设，线号与端子排 100% 一致", "check_point": "W"},
    {"step": "SOP-05", "stage": "泄压口与联锁安装", "content": "核对泄压口有效开启面积 ≥ 计算书要求，验证重力百叶启闭灵活无遮挡", "check_point": "H"},
]

DEFAULT_STANDARD_RULES_SEED: tuple[dict[str, Any], ...] = (
    {
        "rule_type": "BRAND_WEIGHTS",
        "business_track": "ALL",
        "rule_key": "default_5d_weights",
        "title": "五维量化选型默认权重（25/25/25/15/10）",
        "payload": DEFAULT_BRAND_WEIGHTS,
    },
    {
        "rule_type": "COMPLIANCE_GATE",
        "business_track": "ALL",
        "rule_key": "gb50370_nfpa2001_gate",
        "title": "GB 50370 / NFPA 2001 消防合规硬门禁",
        "payload": {
            "standards": ["GB 50370", "NFPA 2001", "NFPA 855", "EN 15004"],
            "require_cert_match": True,
            "require_shortlist_match": True,
            "require_protocol_match": True,
            "require_temp_match": True,
            "min_ip_outdoor": "IP54",
        },
    },
    {
        "rule_type": "BRAND_CATALOG",
        "business_track": "ALL",
        "rule_key": "core_fire_brands",
        "title": "消防核心品牌与组件基线库（脱敏默认种子）",
        "payload": {"brands": DEFAULT_BRAND_CATALOG},
    },
    {
        "rule_type": "ITP_BLOCK",
        "business_track": "ALL",
        "rule_key": "modular_itp_blocks",
        "title": "积木式调试 ITP 条目库（霍尼韦尔12项/西门子11项/探测器2项/手报2项）",
        "payload": DEFAULT_ITP_BLOCKS,
    },
    {
        "rule_type": "SOP_BLOCK",
        "business_track": "ALL",
        "rule_key": "modular_sop_blocks",
        "title": "成套消防装配标准 SOP 积木库",
        "payload": {"steps": DEFAULT_SOP_BLOCKS},
    },
    {
        "rule_type": "COMPLIANCE_GATE",
        "business_track": "STORAGE_CATL",
        "rule_key": "demo_40ft_container_preset",
        "title": "标准 40 尺储能集装箱立项示例模板",
        "payload": {
            "project_name": "40尺储能集装箱洁净气体消防示范项目",
            "sales_opp_ref": "OPP-2026-40FT-001",
            "business_track": "STORAGE_CATL",
            "input_payload": {
                "geometry": {
                    "container_size": "40尺高柜 (40HQ)",
                    "zone_count": 2,
                    "zone_volume_m3": 36.5,
                    "ambient_temp_range": "-20~55℃",
                    "ambient_humidity": "≤95%RH 无凝露",
                    "altitude_m": 1500,
                    "vent_condition": "顶部重力自动泄压口",
                },
                "compliance": {
                    "country_region": "中国 / 欧洲出口通用",
                    "fire_standard": "NFPA 2001",
                    "cert_requirements": ["3C", "UL", "CE"],
                    "agent_type": "HFC-227ea",
                },
                "owner": {
                    "owner_shortlist": ["HONEYWELL", "SIEMENS", "JADEBIRD"],
                    "redundancy_level": "N+1 主备电双回路",
                    "comm_protocol": "Modbus",
                    "delivery_language": "中英文双语",
                },
                "material": {
                    "brand_modules": ["控制器", "探测器", "瓶组", "阀门", "手动按钮"],
                    "prefer_existing_stock": True,
                    "ip_rating_required": "IP54",
                },
                "quality": {
                    "fat_sat_level": "厂内全项 FAT + 现场联动 SAT",
                    "assembly_notes": "管网预制模块化快装，出厂前完成气密性与假负载测试",
                },
            },
        },
    },
)


def _now_iso(dt: Any) -> str:
    if dt is None:
        return ""
    if isinstance(dt, datetime):
        return dt.isoformat(sep=" ", timespec="seconds")
    return str(dt)


def _parse_json_field(val: Any, default: Any) -> Any:
    if val is None:
        return default
    if isinstance(val, (dict, list)):
        return val
    if isinstance(val, str):
        try:
            return json.loads(val)
        except ValueError:
            return default
    return default


def _parse_temp_bounds(temp_range: str) -> tuple[float, float]:
    """解析温度区间字符串（如 '-20~55℃'），无法解析时返回常规区间 (-10, 50)。"""
    raw = (temp_range or "").replace("℃", "").replace("°C", "").replace("到", "~").replace("至", "~")
    parts = [p.strip() for p in raw.split("~") if p.strip()]
    if len(parts) == 2:
        try:
            return float(parts[0]), float(parts[1])
        except ValueError:
            pass
    return -10.0, 50.0


def _ip_rank(ip_rating: str) -> int:
    digits = "".join(ch for ch in (ip_rating or "") if ch.isdigit())
    try:
        return int(digits[:2]) if len(digits) >= 2 else 54
    except ValueError:
        return 54


# ---------------------------------------------------------------------------
# 1. 钉钉分组 RBAC 与业务赛道权限解析（纯函数 + DB 覆盖）
# ---------------------------------------------------------------------------


def resolve_engineering_permissions_pure(
    user: dict[str, Any],
    db_mappings: list[dict[str, Any]] | None = None,
) -> EngineeringPermissionProfile:
    roles = {str(r).strip().lower() for r in (user.get("roles") or []) if str(r).strip()}
    dept_name = str(user.get("dept_name") or user.get("department_name") or "").strip()
    title = str(user.get("title") or "").strip()
    is_admin = bool(user.get("is_admin")) or "admin" in roles or "it_admin" in roles
    sensitive_price_access = is_admin or bool(roles & SENSITIVE_PRICE_ROLES)

    if is_admin or "工程技术中心负责人" in title or "工程技术中心总监" in title:
        return EngineeringPermissionProfile(
            user_id=str(user.get("id") or user.get("sub") or "anonymous"),
            user_name=str(user.get("name") or user.get("username") or "员工"),
            dept_name=dept_name or "系统管理",
            matched_group="系统管理员 / 工程技术中心负责人",
            default_track="ALL",
            allowed_tracks=["ALL", "EPC", "STORAGE_CATL", "STORAGE_NON_CATL"],
            track_locked=False,
            menu_permissions={
                "1": "RW",
                "2": "RW",
                "3": "RW",
                "4": "RW+Sign",
                "5": "RW",
                "6": "RW",
            },
            can_edit_standards=True,
            sensitive_price_access=sensitive_price_access,
        )

    mappings = db_mappings if db_mappings else list(DEFAULT_DINGTALK_GROUP_MAPPINGS)
    matched: dict[str, Any] | None = None
    haystack = f"{dept_name} {title}"
    for m in mappings:
        if not m.get("is_active", True):
            continue
        kw = str(m.get("dept_keyword") or "").strip()
        if kw and kw in haystack:
            matched = m
            break

    # 容错模糊匹配：如钉钉路径写“宁德”或“非宁德”或“EPC”
    if matched is None:
        if "非宁德" in haystack or "储能2组" in haystack:
            matched = DEFAULT_DINGTALK_GROUP_MAPPINGS[2]
        elif "宁德" in haystack or "储能1组" in haystack:
            matched = DEFAULT_DINGTALK_GROUP_MAPPINGS[1]
        elif "EPC" in haystack.upper():
            matched = DEFAULT_DINGTALK_GROUP_MAPPINGS[0]

    if matched is not None:
        default_track = str(matched.get("default_track") or "ALL")
        perms = dict(matched.get("menu_permissions") or {})
        group_label = str(matched.get("group_label") or matched.get("dept_keyword") or "工程分组")
        if default_track in ("EPC", "STORAGE_CATL", "STORAGE_NON_CATL"):
            allowed = [default_track]
            track_locked = True
        else:
            allowed = ["ALL", "EPC", "STORAGE_CATL", "STORAGE_NON_CATL"]
            track_locked = False
        can_edit_standards = "RW" in str(perms.get("6") or "")
        return EngineeringPermissionProfile(
            user_id=str(user.get("id") or user.get("sub") or "anonymous"),
            user_name=str(user.get("name") or user.get("username") or "员工"),
            dept_name=dept_name,
            matched_group=group_label,
            default_track=default_track,  # type: ignore[arg-type]
            allowed_tracks=allowed,  # type: ignore[arg-type]
            track_locked=track_locked,
            menu_permissions=perms,
            can_edit_standards=can_edit_standards,
            sensitive_price_access=sensitive_price_access,
        )

    # 非工程细分部门（如管理层/销售/采购/默认 rd_eng）：给只读全赛道视角
    return EngineeringPermissionProfile(
        user_id=str(user.get("id") or user.get("sub") or "anonymous"),
        user_name=str(user.get("name") or user.get("username") or "员工"),
        dept_name=dept_name or "未分组部门",
        matched_group="通用只读协同视图",
        default_track="ALL",
        allowed_tracks=["ALL", "EPC", "STORAGE_CATL", "STORAGE_NON_CATL"],
        track_locked=False,
        menu_permissions={"1": "R", "2": "R", "3": "R", "4": "R", "5": "R", "6": "R"},
        can_edit_standards=False,
        sensitive_price_access=sensitive_price_access,
    )


async def resolve_engineering_permissions(
    db: AsyncSession,
    user: dict[str, Any],
) -> EngineeringPermissionProfile:
    db_mappings: list[dict[str, Any]] = []
    try:
        rows = (
            await db.execute(
                text(
                    """
                    SELECT id, dept_keyword, group_label, default_track, menu_permissions, is_active
                    FROM eng_rbac_group_mappings
                    WHERE is_active = true
                    ORDER BY id ASC
                    """
                )
            )
        ).mappings().all()
        for r in rows:
            db_mappings.append(
                {
                    "dept_keyword": r["dept_keyword"],
                    "group_label": r["group_label"],
                    "default_track": r["default_track"],
                    "menu_permissions": _parse_json_field(r["menu_permissions"], {}),
                    "is_active": bool(r["is_active"]),
                }
            )
    except Exception:  # noqa: BLE001
        db_mappings = []
    return resolve_engineering_permissions_pure(user, db_mappings or None)


# ---------------------------------------------------------------------------
# 2. 五大类结构化必填项确定性校验（缺项即拦截 BLOCKED_MISSING）
# ---------------------------------------------------------------------------


def validate_intake_completeness(payload: IntakeInputPayload) -> list[MissingFieldItem]:
    missing: list[MissingFieldItem] = []

    g = payload.geometry
    if not g.container_size.strip():
        missing.append(MissingFieldItem(category="1.项目基础与几何参数", field="geometry.container_size", label="集装箱尺寸", reason="未填写集装箱规格（如 20尺/40尺高柜）"))
    if g.zone_count < 1:
        missing.append(MissingFieldItem(category="1.项目基础与几何参数", field="geometry.zone_count", label="防护区数量", reason="防护区数量必须 ≥ 1"))
    if g.zone_volume_m3 <= 0:
        missing.append(MissingFieldItem(category="1.项目基础与几何参数", field="geometry.zone_volume_m3", label="单防护区容积(m³)", reason="防护区净容积必须 > 0"))
    if not g.ambient_temp_range.strip():
        missing.append(MissingFieldItem(category="1.项目基础与几何参数", field="geometry.ambient_temp_range", label="环境温度区间", reason="未填写运行温度区间（如 -20~55℃）"))
    if g.altitude_m is None:
        missing.append(MissingFieldItem(category="1.项目基础与几何参数", field="geometry.altitude_m", label="海拔高度(m)", reason="海拔高度影响灭火剂修正系数，必填"))
    if not g.vent_condition.strip():
        missing.append(MissingFieldItem(category="1.项目基础与几何参数", field="geometry.vent_condition", label="泄压口条件", reason="未明确泄压口安装条件"))

    c = payload.compliance
    if not c.country_region.strip():
        missing.append(MissingFieldItem(category="2.地域与合规要求", field="compliance.country_region", label="落地国家/地区", reason="未填写项目落地国家或地区"))
    if not c.fire_standard.strip():
        missing.append(MissingFieldItem(category="2.地域与合规要求", field="compliance.fire_standard", label="强制消防规范", reason="未选择适用标准（如 GB 50370 / NFPA 2001）"))
    if not c.cert_requirements:
        missing.append(MissingFieldItem(category="2.地域与合规要求", field="compliance.cert_requirements", label="认证要求", reason="至少需勾选 1 项认证要求（如 3C/UL/FM/CE/LPCB）"))

    o = payload.owner
    if not o.owner_shortlist:
        missing.append(MissingFieldItem(category="3.业主与甲方要求", field="owner.owner_shortlist", label="业主品牌短名单", reason="未指定业主允许品牌短名单（或选「不限」）"))
    if not o.redundancy_level.strip():
        missing.append(MissingFieldItem(category="3.业主与甲方要求", field="owner.redundancy_level", label="冗余等级", reason="未明确主备电/回路冗余等级"))
    if not o.comm_protocol.strip():
        missing.append(MissingFieldItem(category="3.业主与甲方要求", field="owner.comm_protocol", label="通讯协议", reason="未指定 BMS/PCS 上位机通讯协议（如 Modbus/BACnet）"))
    if not o.delivery_language.strip():
        missing.append(MissingFieldItem(category="3.业主与甲方要求", field="owner.delivery_language", label="交付语言", reason="未明确图纸与手册交付语言"))

    m = payload.material
    if not m.brand_modules:
        missing.append(MissingFieldItem(category="4.品牌模块与物料约束", field="material.brand_modules", label="可选品牌模块", reason="至少需明确 1 项核心模块（如控制器/探测器/瓶组/阀门）"))

    q = payload.quality
    if not q.fat_sat_level.strip():
        missing.append(MissingFieldItem(category="5.质量与交付要求", field="quality.fat_sat_level", label="FAT/SAT 深度", reason="未明确厂内 FAT 与现场 SAT 验收深度"))

    return missing


# ---------------------------------------------------------------------------
# 3. 纯 Python 确定性工程计算（严禁 LLM 自由估算）
# ---------------------------------------------------------------------------


def calculate_fire_engineering(payload: IntakeInputPayload) -> dict[str, Any]:
    """按 GB 50370 / NFPA 2001 确定性公式计算灭火剂用量、海拔修正系数、喷头与泄压口面积。"""
    g = payload.geometry
    c = payload.compliance

    zone_vol = float(g.zone_volume_m3)
    zone_count = max(1, int(g.zone_count))
    altitude_m = int(g.altitude_m or 0)
    total_vol = round(zone_vol * zone_count, 2)

    # 海拔修正系数 Ka（依据 GB 50370 / NFPA 2001 大气压衰减近似查表插值）
    if altitude_m <= 0:
        altitude_factor = 1.0
    elif altitude_m <= 1000:
        altitude_factor = round(1.0 - 0.11 * (altitude_m / 1000.0), 4)
    elif altitude_m <= 2000:
        altitude_factor = round(0.89 - 0.11 * ((altitude_m - 1000.0) / 1000.0), 4)
    elif altitude_m <= 3000:
        altitude_factor = round(0.78 - 0.10 * ((altitude_m - 2000.0) / 1000.0), 4)
    else:
        altitude_factor = round(max(0.55, 0.68 - 0.08 * ((altitude_m - 3000.0) / 1000.0)), 4)

    agent = (c.agent_type or "HFC-227ea").upper()
    std = (c.fire_standard or "GB 50370").upper()
    if "FK-5-1-12" in agent or "NOVEC" in agent:
        design_conc_pct = 5.6 if "NFPA" in std else 5.8
        specific_vol_s = 0.0719  # m³/kg @20°C
        cylinder_fill_kg = 75.0
    else:
        # 默认七氟丙烷 HFC-227ea
        design_conc_pct = 9.0 if "GB" in std else 8.7
        specific_vol_s = 0.1378  # m³/kg @20°C
        cylinder_fill_kg = 70.0

    # W = K * (V / S) * (C / (100 - C))，取海拔补偿后的单区设计用量
    base_zone_agent_kg = (zone_vol / specific_vol_s) * (design_conc_pct / (100.0 - design_conc_pct))
    zone_agent_kg = round(base_zone_agent_kg * altitude_factor, 2)
    # 管网余量 +5%
    total_agent_kg = round(zone_agent_kg * zone_count * 1.05, 2)
    cylinder_count = max(zone_count, math.ceil(total_agent_kg / cylinder_fill_kg))

    # 喷头数量：按每 20m³ 或每区至少 2 只喷头均匀布置
    nozzles_per_zone = max(2, math.ceil(zone_vol / 20.0))
    total_nozzles = nozzles_per_zone * zone_count

    # 泄压口有效面积 Fx (m²)：按 GB 50370 附录简化公式 Fx = 0.19 * Qx / sqrt(Pf)，Pf 取 1200 Pa
    discharge_time_s = 10.0
    qx_kg_per_s = zone_agent_kg / discharge_time_s
    vent_area_m2 = round(max(0.06, 0.19 * qx_kg_per_s / math.sqrt(1200.0)), 4)

    return {
        "formula_standard": c.fire_standard or "GB 50370",
        "agent_type": c.agent_type or "HFC-227ea",
        "zone_count": zone_count,
        "zone_volume_m3": zone_vol,
        "total_volume_m3": total_vol,
        "altitude_m": altitude_m,
        "altitude_correction_factor": altitude_factor,
        "design_concentration_pct": design_conc_pct,
        "zone_agent_kg": zone_agent_kg,
        "total_agent_kg": total_agent_kg,
        "cylinder_spec": f"90L 钢瓶（单瓶充装 ≤ {int(cylinder_fill_kg)}kg）",
        "cylinder_count": cylinder_count,
        "nozzles_per_zone": nozzles_per_zone,
        "total_nozzles": total_nozzles,
        "vent_area_m2_per_zone": vent_area_m2,
        "discharge_time_s": discharge_time_s,
        "deterministic_engine": "ironman-eng-calc-v1.0",
    }


# ---------------------------------------------------------------------------
# 4. 只读参数化查询 PG16 用友镜像库（严禁 Text-to-SQL）
# ---------------------------------------------------------------------------


async def query_ys_material_stock_readonly(
    db: AsyncSession,
    material_codes: list[str],
) -> dict[str, Any]:
    """参数化只读查询 sync_ys_records 中的物料启用状态、现存量与最新采购核价。"""
    clean_codes = sorted({c.strip() for c in material_codes if c and c.strip()})
    result_map: dict[str, dict[str, Any]] = {
        code: {"stock_qty": 0.0, "enabled": True, "latest_unit_price": None, "source": "catalog_fallback"}
        for code in clean_codes
    }
    if not clean_codes:
        return {"mirror_status": "empty_query", "items": result_map, "note": "无待查询物料编码"}

    try:
        stock_rows = (
            await db.execute(
                text(
                    """
                    SELECT material_code,
                           COALESCE(SUM(COALESCE(
                               NULLIF(qty, 0),
                               CASE WHEN raw_payload IS NOT NULL AND raw_payload ~ '^\\s*\\{' THEN COALESCE(
                                   NULLIF(raw_payload::jsonb ->> 'currentqty', '')::numeric,
                                   NULLIF(raw_payload::jsonb ->> 'currentQty', '')::numeric,
                                   NULLIF(raw_payload::jsonb ->> 'availableqty', '')::numeric
                               ) END,
                               0
                           )), 0) AS total_qty,
                           MAX(synced_at) AS last_synced
                    FROM sync_ys_records
                    WHERE unit_key = 'scm_current_stock'
                      AND is_mock = false
                      AND COALESCE(status, '') NOT IN ('DELETED', 'DISABLED', 'STOPPED')
                      AND COALESCE(sync_status, 'active') = 'active'
                      AND material_code = ANY(:codes)
                    GROUP BY material_code
                    """
                ),
                {"codes": clean_codes},
            )
        ).mappings().all()

        mat_rows = (
            await db.execute(
                text(
                    """
                    SELECT material_code, status
                    FROM sync_ys_records
                    WHERE unit_key = 'master_material'
                      AND is_mock = false
                      AND COALESCE(sync_status, 'active') = 'active'
                      AND material_code = ANY(:codes)
                    """
                ),
                {"codes": clean_codes},
            )
        ).mappings().all()

        price_rows = (
            await db.execute(
                text(
                    """
                    SELECT DISTINCT ON (material_code)
                           material_code,
                           CASE WHEN qty > 0 THEN ROUND(amount / qty, 2) ELSE NULL END AS unit_price
                    FROM sync_ys_records
                    WHERE unit_key = 'scm_purchase_order'
                      AND is_mock = false
                      AND COALESCE(status, '') <> 'DELETED'
                      AND COALESCE(sync_status, 'active') = 'active'
                      AND qty > 0 AND amount > 0
                      AND material_code = ANY(:codes)
                    ORDER BY material_code, doc_date DESC, synced_at DESC
                    """
                ),
                {"codes": clean_codes},
            )
        ).mappings().all()

        disabled_codes = {
            str(r["material_code"])
            for r in mat_rows
            if str(r.get("status") or "").upper() in ("DISABLED", "STOPPED", "DELETED")
        }
        matched_any = False
        for r in stock_rows:
            code = str(r["material_code"])
            if code in result_map:
                matched_any = True
                result_map[code]["stock_qty"] = float(r["total_qty"] or 0.0)
                result_map[code]["source"] = "pg16_ys_mirror"
        for code in disabled_codes:
            if code in result_map:
                result_map[code]["enabled"] = False
        for r in price_rows:
            code = str(r["material_code"])
            if code in result_map and r["unit_price"] is not None:
                matched_any = True
                result_map[code]["latest_unit_price"] = float(r["unit_price"])

        if matched_any:
            return {
                "mirror_status": "live_pg16",
                "items": result_map,
                "note": "已通过固定参数化 SQL 只读关联 PG16 用友镜像库（sync_ys_records）",
            }
        return {
            "mirror_status": "degraded_empty",
            "items": result_map,
            "note": "PG16 镜像库暂未命中对应品牌料号（开发环境常见），已安全降级为库存 0 提示",
        }
    except Exception as exc:  # noqa: BLE001
        return {
            "mirror_status": "degraded_error",
            "items": result_map,
            "note": f"用友镜像只读探针已安全降级：{str(exc).splitlines()[0][:100]}",
        }


# ---------------------------------------------------------------------------
# 5. 双层选型引擎（第一层 0/1 一票否决 + 第二层 100 分五维打分）与积木 BOM/ITP/SOP
# ---------------------------------------------------------------------------


def run_two_layer_selection(
    payload: IntakeInputPayload,
    *,
    brand_catalog: list[dict[str, Any]],
    weights: dict[str, float],
    stock_data: dict[str, Any],
    sensitive_price_access: bool,
) -> tuple[list[dict[str, Any]], list[dict[str, Any]], dict[str, Any] | None, dict[str, Any] | None]:
    req_certs = {c.strip().upper() for c in payload.compliance.cert_requirements if c.strip()}
    raw_shortlist = {s.strip().upper() for s in payload.owner.owner_shortlist if s.strip()}
    shortlist_unrestricted = (not raw_shortlist) or ("不限" in raw_shortlist) or ("ANY" in raw_shortlist)
    req_proto = payload.owner.comm_protocol.strip().upper()
    req_ip_rank = _ip_rank(payload.material.ip_rating_required)
    req_tmin, req_tmax = _parse_temp_bounds(payload.geometry.ambient_temp_range)
    zone_count = max(1, int(payload.geometry.zone_count))
    stock_items: dict[str, dict[str, Any]] = stock_data.get("items") or {}

    veto_results: list[dict[str, Any]] = []
    scoring_matrix: list[dict[str, Any]] = []

    # 归一化权重和为 100
    w_pref = float(weights.get("region_owner_preference", 25.0))
    w_stock = float(weights.get("pg16_stock_readiness", 25.0))
    w_cost = float(weights.get("cost_margin_contribution", 25.0))
    w_lead = float(weights.get("lead_time", 15.0))
    w_qual = float(weights.get("quality_stability", 10.0))
    w_total = w_pref + w_stock + w_cost + w_lead + w_qual
    if w_total <= 0:
        w_total = 100.0

    for brand in brand_catalog:
        b_code = str(brand["brand_code"]).upper()
        b_name = str(brand["brand_name"])
        b_certs = {str(x).upper() for x in (brand.get("certs") or [])}
        b_protos = {str(x).upper() for x in (brand.get("protocols") or [])}
        b_ip_rank = _ip_rank(str(brand.get("ip_rating") or "IP54"))
        b_tmin = float(brand.get("temp_min_c", -20))
        b_tmax = float(brand.get("temp_max_c", 60))

        reasons: list[str] = []
        missing_certs = sorted(req_certs - b_certs)
        if missing_certs:
            reasons.append(f"缺少强制认证：{', '.join(missing_certs)}")
        if not shortlist_unrestricted and b_code not in raw_shortlist and b_name.upper() not in raw_shortlist:
            reasons.append("不在业主指定品牌短名单内")
        if req_proto and not any(req_proto in p or p in req_proto for p in b_protos):
            reasons.append(f"不支持通讯协议 {payload.owner.comm_protocol}")
        if b_ip_rank < req_ip_rank:
            reasons.append(f"防护等级不足（品牌 {brand.get('ip_rating')} < 要求 {payload.material.ip_rating_required}）")
        if b_tmin > req_tmin or b_tmax < req_tmax:
            reasons.append(f"环境温度范围不满足（品牌 {int(b_tmin)}~{int(b_tmax)}℃ vs 要求 {int(req_tmin)}~{int(req_tmax)}℃）")

        passed = len(reasons) == 0
        veto_results.append(
            {
                "brand_code": b_code,
                "brand_name": b_name,
                "passed": passed,
                "eliminated_reasons": reasons,
                "certs": sorted(b_certs),
                "ip_rating": brand.get("ip_rating"),
                "temp_range": f"{int(b_tmin)}~{int(b_tmax)}℃",
                "protocols": list(brand.get("protocols") or []),
            }
        )
        if not passed:
            continue

        # 计算 PG16 现有库存齐套度（过滤停用料）
        bom_defs = brand.get("bom_items") or []
        ready_cnt = 0
        disabled_cnt = 0
        total_bom_lines = max(1, len(bom_defs))
        for item in bom_defs:
            code = str(item["code"])
            req_qty = int(item.get("qty_base", 0)) + int(item.get("qty_per_zone", 0)) * zone_count
            s_info = stock_items.get(code) or {}
            if s_info.get("enabled") is False:
                disabled_cnt += 1
            elif float(s_info.get("stock_qty") or 0.0) >= max(1, req_qty):
                ready_cnt += 1

        stock_readiness_pct = round((ready_cnt / total_bom_lines) * 100.0, 1)
        # 若优先消耗库存且镜像有库存，直接以齐套率计分；若镜像为空给中性基准分 60
        if stock_data.get("mirror_status") == "live_pg16":
            stock_score = stock_readiness_pct
        else:
            stock_score = 65.0 if payload.material.prefer_existing_stock else 75.0
        if disabled_cnt > 0:
            stock_score = max(0.0, stock_score - disabled_cnt * 20.0)

        pref_score = float(brand.get("region_preference_score", 80.0))
        cost_score = float(brand.get("cost_score", 80.0))
        lead_score = float(brand.get("lead_time_score", 80.0))
        qual_score = float(brand.get("quality_score", 85.0))

        total_score = round(
            (
                pref_score * w_pref
                + stock_score * w_stock
                + cost_score * w_cost
                + lead_score * w_lead
                + qual_score * w_qual
            )
            / w_total,
            2,
        )

        row_entry: dict[str, Any] = {
            "brand_code": b_code,
            "brand_name": b_name,
            "total_score": total_score,
            "dimensions": {
                "region_owner_preference": {"score": pref_score, "weight": w_pref},
                "pg16_stock_readiness": {"score": stock_score, "weight": w_stock},
                "cost_margin_contribution": {"score": cost_score, "weight": w_cost},
                "lead_time": {"score": lead_score, "weight": w_lead},
                "quality_stability": {"score": qual_score, "weight": w_qual},
            },
            "lead_time_days": int(brand.get("lead_time_days", 21)),
            "stock_readiness_pct": stock_readiness_pct,
            "stock_badge": (
                "库存齐套"
                if stock_readiness_pct >= 80
                else ("部分齐套" if stock_readiness_pct > 0 else "需采购/镜像待同步")
            ),
            "cost_tier": "高端" if cost_score < 76 else ("均衡" if cost_score < 88 else "高性价比"),
        }
        if sensitive_price_access:
            row_entry["reference_unit_cost_cny"] = float(brand.get("reference_unit_cost_cny", 0.0))
        scoring_matrix.append(row_entry)

    scoring_matrix.sort(key=lambda x: (-x["total_score"], x["lead_time_days"]))
    for idx, item in enumerate(scoring_matrix, start=1):
        item["rank"] = idx

    top1 = scoring_matrix[0] if len(scoring_matrix) >= 1 else None
    top2 = scoring_matrix[1] if len(scoring_matrix) >= 2 else None
    return veto_results, scoring_matrix, top1, top2


def assemble_bom_and_itp_sop(
    payload: IntakeInputPayload,
    calc_result: dict[str, Any],
    selected_brand_code: str,
    *,
    brand_catalog: list[dict[str, Any]],
    itp_blocks: dict[str, list[dict[str, str]]],
    sop_steps: list[dict[str, str]],
    stock_data: dict[str, Any],
    sensitive_price_access: bool,
) -> tuple[list[dict[str, Any]], dict[str, Any]]:
    b_code = selected_brand_code.upper()
    brand = next((b for b in brand_catalog if str(b["brand_code"]).upper() == b_code), None)
    zone_count = max(1, int(payload.geometry.zone_count))
    stock_items: dict[str, dict[str, Any]] = stock_data.get("items") or {}

    bom_preview: list[dict[str, Any]] = []
    if brand:
        for item in brand.get("bom_items") or []:
            code = str(item["code"])
            qty = int(item.get("qty_base", 0)) + int(item.get("qty_per_zone", 0)) * zone_count
            s_info = stock_items.get(code) or {}
            stock_qty = float(s_info.get("stock_qty") or 0.0)
            enabled = s_info.get("enabled", True)
            if not enabled:
                st = "DISABLED_BLOCKED"
            elif stock_qty >= qty:
                st = "IN_STOCK"
            elif stock_qty > 0:
                st = "PARTIAL_STOCK"
            else:
                st = "NEED_PURCHASE"
            line: dict[str, Any] = {
                "material_code": code,
                "material_name": item["name"],
                "spec": item["spec"],
                "brand_code": b_code,
                "required_qty": qty,
                "available_stock_qty": stock_qty,
                "stock_status": st,
            }
            if sensitive_price_access:
                line["unit_cost_cny"] = float(s_info.get("latest_unit_price") or item.get("unit_cost") or 0.0)
            bom_preview.append(line)

    # 追加确定性计算产出的瓶组与喷头行
    bom_preview.append(
        {
            "material_code": "TR-CYL-90L",
            "material_name": f"{calc_result.get('agent_type', 'HFC-227ea')} 灭火剂瓶组",
            "spec": str(calc_result.get("cylinder_spec") or "90L"),
            "brand_code": "IRONMAN_STD",
            "required_qty": int(calc_result.get("cylinder_count") or 1),
            "available_stock_qty": 0.0,
            "stock_status": "NEED_PURCHASE",
        }
    )
    bom_preview.append(
        {
            "material_code": "TR-NOZ-STD",
            "material_name": "全淹没气体灭火喷头",
            "spec": f"单区 {calc_result.get('nozzles_per_zone', 2)} 只",
            "brand_code": "IRONMAN_STD",
            "required_qty": int(calc_result.get("total_nozzles") or 2),
            "available_stock_qty": 0.0,
            "stock_status": "NEED_PURCHASE",
        }
    )

    # 积木式 ITP 组装：主控制器 + 探测器(2项) + 手动按钮(2项)
    ctrl_itp = list(itp_blocks.get(b_code) or itp_blocks.get("DEFAULT_CONTROLLER") or [])
    det_itp = list(itp_blocks.get("DETECTOR") or [])
    mcp_itp = list(itp_blocks.get("MANUAL_BUTTON") or [])
    assembled_itp: list[dict[str, str]] = []
    for row in ctrl_itp:
        assembled_itp.append({**row, "module": f"控制器 ({b_code})"})
    for row in det_itp:
        assembled_itp.append({**row, "module": "烟温探测器"})
    for row in mcp_itp:
        assembled_itp.append({**row, "module": "紧急启停按钮"})

    hold_count = sum(1 for x in assembled_itp if x.get("point") == "H")
    witness_count = sum(1 for x in assembled_itp if x.get("point") == "W")

    itp_sop_preview = {
        "brand_code": b_code,
        "fat_sat_level": payload.quality.fat_sat_level,
        "summary": {
            "total_itp_items": len(assembled_itp),
            "controller_itp_count": len(ctrl_itp),
            "detector_itp_count": len(det_itp),
            "manual_button_itp_count": len(mcp_itp),
            "hold_points_h": hold_count,
            "witness_points_w": witness_count,
            "total_sop_steps": len(sop_steps),
        },
        "itp_items": assembled_itp,
        "sop_steps": sop_steps,
    }
    return bom_preview, itp_sop_preview


# ---------------------------------------------------------------------------
# 6. 数据库 CRUD 与幂等初始化种子
# ---------------------------------------------------------------------------


async def seed_engineering_defaults(db: AsyncSession, actor: str = "system_seed") -> dict[str, int]:
    rules_inserted = 0
    for rule in DEFAULT_STANDARD_RULES_SEED:
        res = await db.execute(
            text(
                """
                INSERT INTO eng_standard_rules (
                    id, rule_type, business_track, rule_key, title, version, payload, is_active, created_by
                ) VALUES (
                    :id, :rule_type, :business_track, :rule_key, :title, 1, CAST(:payload AS jsonb), true, :actor
                )
                ON CONFLICT (rule_type, business_track, rule_key) DO NOTHING
                """
            ),
            {
                "id": f"rule_{uuid.uuid4().hex[:12]}",
                "rule_type": rule["rule_type"],
                "business_track": rule["business_track"],
                "rule_key": rule["rule_key"],
                "title": rule["title"],
                "payload": json.dumps(rule["payload"], ensure_ascii=False),
                "actor": actor,
            },
        )
        rules_inserted += int(res.rowcount or 0)

    mappings_inserted = 0
    for m in DEFAULT_DINGTALK_GROUP_MAPPINGS:
        res = await db.execute(
            text(
                """
                INSERT INTO eng_rbac_group_mappings (
                    id, dept_keyword, group_label, default_track, menu_permissions, is_active, updated_by
                ) VALUES (
                    :id, :dept_keyword, :group_label, :default_track, CAST(:perms AS jsonb), true, :actor
                )
                ON CONFLICT (dept_keyword) DO NOTHING
                """
            ),
            {
                "id": f"egm_{uuid.uuid4().hex[:12]}",
                "dept_keyword": m["dept_keyword"],
                "group_label": m["group_label"],
                "default_track": m["default_track"],
                "perms": json.dumps(m["menu_permissions"], ensure_ascii=False),
                "actor": actor,
            },
        )
        mappings_inserted += int(res.rowcount or 0)

    await db.commit()
    return {"rules_inserted": rules_inserted, "mappings_inserted": mappings_inserted}


def _row_to_intake(r: dict[str, Any]) -> IntakeItem:
    return IntakeItem(
        id=str(r["id"]),
        intake_no=str(r["intake_no"]),
        project_name=str(r["project_name"]),
        sales_opp_ref=str(r.get("sales_opp_ref") or ""),
        business_track=str(r["business_track"]),
        owner_group=str(r.get("owner_group") or ""),
        status=str(r["status"]),
        container_size=str(r.get("container_size") or ""),
        zone_count=int(r.get("zone_count") or 0),
        zone_volume_m3=float(r.get("zone_volume_m3") or 0.0),
        altitude_m=int(r.get("altitude_m") or 0),
        ambient_temp_range=str(r.get("ambient_temp_range") or ""),
        country_region=str(r.get("country_region") or ""),
        fire_standard=str(r.get("fire_standard") or ""),
        cert_requirements=_parse_json_field(r.get("cert_requirements"), []),
        owner_shortlist=_parse_json_field(r.get("owner_shortlist"), []),
        redundancy_level=str(r.get("redundancy_level") or ""),
        comm_protocol=str(r.get("comm_protocol") or ""),
        delivery_language=str(r.get("delivery_language") or ""),
        prefer_existing_stock=bool(r.get("prefer_existing_stock", True)),
        fat_sat_level=str(r.get("fat_sat_level") or ""),
        input_payload=_parse_json_field(r.get("input_payload"), {}),
        missing_fields=[
            MissingFieldItem(**x) for x in _parse_json_field(r.get("missing_fields"), [])
        ],
        review_note=str(r.get("review_note") or ""),
        reviewed_by=str(r["reviewed_by"]) if r.get("reviewed_by") else None,
        reviewed_at=_now_iso(r.get("reviewed_at")) or None,
        created_by=str(r.get("created_by") or ""),
        created_at=_now_iso(r.get("created_at")),
        updated_at=_now_iso(r.get("updated_at")),
    )


async def list_intakes(
    db: AsyncSession,
    *,
    profile: EngineeringPermissionProfile,
    business_track: str | None = None,
    status_filter: str | None = None,
) -> list[IntakeItem]:
    clauses: list[str] = ["1=1"]
    params: dict[str, Any] = {}

    if profile.track_locked:
        clauses.append("business_track = :locked_track")
        params["locked_track"] = profile.default_track
    elif business_track and business_track != "ALL":
        clauses.append("business_track = :track")
        params["track"] = business_track

    if status_filter and status_filter != "ALL":
        clauses.append("status = :st")
        params["st"] = status_filter

    rows = (
        await db.execute(
            text(
                f"""
                SELECT * FROM eng_project_intakes
                WHERE {' AND '.join(clauses)}
                ORDER BY updated_at DESC
                LIMIT 200
                """
            ),
            params,
        )
    ).mappings().all()
    return [_row_to_intake(dict(r)) for r in rows]


async def create_intake(
    db: AsyncSession,
    body: IntakeCreateRequest,
    *,
    profile: EngineeringPermissionProfile,
) -> IntakeItem:
    if profile.track_locked and body.business_track != profile.default_track:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail=f"当前钉钉分组（{profile.matched_group}）仅允许操作 {profile.default_track} 赛道立项单",
        )
    missing = validate_intake_completeness(body.input_payload)
    if missing:
        intake_status = "BLOCKED_MISSING"
    elif body.submit_for_review:
        intake_status = "REVIEWING"
    else:
        intake_status = "DRAFT"

    row_id = f"ing_{uuid.uuid4().hex[:12]}"
    intake_no = f"ENG-{datetime.now().strftime('%Y%m%d')}-{uuid.uuid4().hex[:4].upper()}"
    g = body.input_payload.geometry
    c = body.input_payload.compliance
    o = body.input_payload.owner
    m = body.input_payload.material
    q = body.input_payload.quality

    await db.execute(
        text(
            """
            INSERT INTO eng_project_intakes (
                id, intake_no, project_name, sales_opp_ref, business_track, owner_group, status,
                container_size, zone_count, zone_volume_m3, altitude_m, ambient_temp_range,
                country_region, fire_standard, cert_requirements, owner_shortlist,
                redundancy_level, comm_protocol, delivery_language, prefer_existing_stock,
                fat_sat_level, input_payload, missing_fields, created_by
            ) VALUES (
                :id, :intake_no, :project_name, :sales_opp_ref, :business_track, :owner_group, :status,
                :container_size, :zone_count, :zone_volume_m3, :altitude_m, :ambient_temp_range,
                :country_region, :fire_standard, CAST(:cert_requirements AS jsonb), CAST(:owner_shortlist AS jsonb),
                :redundancy_level, :comm_protocol, :delivery_language, :prefer_existing_stock,
                :fat_sat_level, CAST(:input_payload AS jsonb), CAST(:missing_fields AS jsonb), :created_by
            )
            """
        ),
        {
            "id": row_id,
            "intake_no": intake_no,
            "project_name": body.project_name.strip(),
            "sales_opp_ref": body.sales_opp_ref.strip(),
            "business_track": body.business_track,
            "owner_group": body.owner_group.strip() or profile.matched_group,
            "status": intake_status,
            "container_size": g.container_size.strip(),
            "zone_count": int(g.zone_count),
            "zone_volume_m3": float(g.zone_volume_m3),
            "altitude_m": int(g.altitude_m or 0),
            "ambient_temp_range": g.ambient_temp_range.strip(),
            "country_region": c.country_region.strip(),
            "fire_standard": c.fire_standard.strip(),
            "cert_requirements": json.dumps(c.cert_requirements, ensure_ascii=False),
            "owner_shortlist": json.dumps(o.owner_shortlist, ensure_ascii=False),
            "redundancy_level": o.redundancy_level.strip(),
            "comm_protocol": o.comm_protocol.strip(),
            "delivery_language": o.delivery_language.strip(),
            "prefer_existing_stock": bool(m.prefer_existing_stock),
            "fat_sat_level": q.fat_sat_level.strip(),
            "input_payload": json.dumps(body.input_payload.model_dump(), ensure_ascii=False),
            "missing_fields": json.dumps([x.model_dump() for x in missing], ensure_ascii=False),
            "created_by": profile.user_name,
        },
    )
    await db.commit()
    return await get_intake_by_id(db, row_id, profile=profile)


async def get_intake_by_id(
    db: AsyncSession,
    intake_id: str,
    *,
    profile: EngineeringPermissionProfile,
) -> IntakeItem:
    row = (
        await db.execute(
            text("SELECT * FROM eng_project_intakes WHERE id = :id"),
            {"id": intake_id},
        )
    ).mappings().first()
    if not row:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="立项单不存在")
    item = _row_to_intake(dict(row))
    if profile.track_locked and item.business_track != profile.default_track:
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="无权访问其他业务赛道立项单")
    return item


async def update_intake(
    db: AsyncSession,
    intake_id: str,
    body: IntakeUpdateRequest,
    *,
    profile: EngineeringPermissionProfile,
) -> IntakeItem:
    existing = await get_intake_by_id(db, intake_id, profile=profile)
    payload_obj = body.input_payload or IntakeInputPayload(**existing.input_payload)
    missing = validate_intake_completeness(payload_obj)
    if missing:
        new_status = "BLOCKED_MISSING"
    elif body.submit_for_review:
        new_status = "REVIEWING"
    elif existing.status == "BLOCKED_MISSING":
        new_status = "DRAFT"
    else:
        new_status = existing.status

    g = payload_obj.geometry
    c = payload_obj.compliance
    o = payload_obj.owner
    m = payload_obj.material
    q = payload_obj.quality

    await db.execute(
        text(
            """
            UPDATE eng_project_intakes
            SET project_name = :project_name,
                sales_opp_ref = :sales_opp_ref,
                business_track = :business_track,
                owner_group = :owner_group,
                status = :status,
                container_size = :container_size,
                zone_count = :zone_count,
                zone_volume_m3 = :zone_volume_m3,
                altitude_m = :altitude_m,
                ambient_temp_range = :ambient_temp_range,
                country_region = :country_region,
                fire_standard = :fire_standard,
                cert_requirements = CAST(:cert_requirements AS jsonb),
                owner_shortlist = CAST(:owner_shortlist AS jsonb),
                redundancy_level = :redundancy_level,
                comm_protocol = :comm_protocol,
                delivery_language = :delivery_language,
                prefer_existing_stock = :prefer_existing_stock,
                fat_sat_level = :fat_sat_level,
                input_payload = CAST(:input_payload AS jsonb),
                missing_fields = CAST(:missing_fields AS jsonb),
                updated_at = NOW()
            WHERE id = :id
            """
        ),
        {
            "id": intake_id,
            "project_name": (body.project_name or existing.project_name).strip(),
            "sales_opp_ref": (body.sales_opp_ref if body.sales_opp_ref is not None else existing.sales_opp_ref).strip(),
            "business_track": body.business_track or existing.business_track,
            "owner_group": (body.owner_group if body.owner_group is not None else existing.owner_group).strip(),
            "status": new_status,
            "container_size": g.container_size.strip(),
            "zone_count": int(g.zone_count),
            "zone_volume_m3": float(g.zone_volume_m3),
            "altitude_m": int(g.altitude_m or 0),
            "ambient_temp_range": g.ambient_temp_range.strip(),
            "country_region": c.country_region.strip(),
            "fire_standard": c.fire_standard.strip(),
            "cert_requirements": json.dumps(c.cert_requirements, ensure_ascii=False),
            "owner_shortlist": json.dumps(o.owner_shortlist, ensure_ascii=False),
            "redundancy_level": o.redundancy_level.strip(),
            "comm_protocol": o.comm_protocol.strip(),
            "delivery_language": o.delivery_language.strip(),
            "prefer_existing_stock": bool(m.prefer_existing_stock),
            "fat_sat_level": q.fat_sat_level.strip(),
            "input_payload": json.dumps(payload_obj.model_dump(), ensure_ascii=False),
            "missing_fields": json.dumps([x.model_dump() for x in missing], ensure_ascii=False),
        },
    )
    await db.commit()
    return await get_intake_by_id(db, intake_id, profile=profile)


async def review_intake(
    db: AsyncSession,
    intake_id: str,
    *,
    action: str,
    review_note: str,
    profile: EngineeringPermissionProfile,
) -> IntakeItem:
    existing = await get_intake_by_id(db, intake_id, profile=profile)
    payload_obj = IntakeInputPayload(**existing.input_payload)
    missing = validate_intake_completeness(payload_obj)
    if action in ("SUBMIT", "APPROVE") and missing:
        await db.execute(
            text(
                """
                UPDATE eng_project_intakes
                SET status = 'BLOCKED_MISSING',
                    missing_fields = CAST(:mf AS jsonb),
                    updated_at = NOW()
                WHERE id = :id
                """
            ),
            {"id": intake_id, "mf": json.dumps([x.model_dump() for x in missing], ensure_ascii=False)},
        )
        await db.commit()
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
            detail=f"立项单缺失 {len(missing)} 项必填参数，已拦截并置为 BLOCKED_MISSING",
        )

    target_status = {"SUBMIT": "REVIEWING", "APPROVE": "APPROVED", "RETURN": "RETURNED"}[action]
    await db.execute(
        text(
            """
            UPDATE eng_project_intakes
            SET status = :st,
                review_note = :note,
                reviewed_by = :actor,
                reviewed_at = NOW(),
                updated_at = NOW()
            WHERE id = :id
            """
        ),
        {"id": intake_id, "st": target_status, "note": review_note.strip(), "actor": profile.user_name},
    )
    await db.commit()
    return await get_intake_by_id(db, intake_id, profile=profile)


async def _load_active_rule_payload(
    db: AsyncSession,
    rule_type: str,
    rule_key: str,
    default_payload: Any,
) -> Any:
    row = (
        await db.execute(
            text(
                """
                SELECT payload FROM eng_standard_rules
                WHERE rule_type = :rt AND rule_key = :rk AND is_active = true
                ORDER BY version DESC LIMIT 1
                """
            ),
            {"rt": rule_type, "rk": rule_key},
        )
    ).mappings().first()
    if not row:
        return default_payload
    return _parse_json_field(row["payload"], default_payload)


async def run_selection_for_intake(
    db: AsyncSession,
    intake_id: str,
    *,
    weight_override: dict[str, float] | None,
    profile: EngineeringPermissionProfile,
) -> SelectionSnapshotItem:
    intake = await get_intake_by_id(db, intake_id, profile=profile)
    payload_obj = IntakeInputPayload(**intake.input_payload)
    missing = validate_intake_completeness(payload_obj)
    if missing:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
            detail=f"立项单仍缺失 {len(missing)} 项必填参数，阻断下游选型运算",
        )

    calc_result = calculate_fire_engineering(payload_obj)
    weights = await _load_active_rule_payload(db, "BRAND_WEIGHTS", "default_5d_weights", DEFAULT_BRAND_WEIGHTS)
    if weight_override:
        weights = {**weights, **weight_override}
    catalog_payload = await _load_active_rule_payload(
        db, "BRAND_CATALOG", "core_fire_brands", {"brands": DEFAULT_BRAND_CATALOG}
    )
    brand_catalog = list(catalog_payload.get("brands") or DEFAULT_BRAND_CATALOG)
    itp_blocks = await _load_active_rule_payload(db, "ITP_BLOCK", "modular_itp_blocks", DEFAULT_ITP_BLOCKS)
    sop_payload = await _load_active_rule_payload(
        db, "SOP_BLOCK", "modular_sop_blocks", {"steps": DEFAULT_SOP_BLOCKS}
    )
    sop_steps = list(sop_payload.get("steps") or DEFAULT_SOP_BLOCKS)

    all_codes = [str(it["code"]) for b in brand_catalog for it in (b.get("bom_items") or [])]
    stock_data = await query_ys_material_stock_readonly(db, all_codes)

    veto_results, scoring_matrix, top1, top2 = run_two_layer_selection(
        payload_obj,
        brand_catalog=brand_catalog,
        weights=weights,
        stock_data=stock_data,
        sensitive_price_access=profile.sensitive_price_access,
    )

    selected = top1
    bom_preview: list[dict[str, Any]] = []
    itp_sop_preview: dict[str, Any] = {}
    if selected:
        bom_preview, itp_sop_preview = assemble_bom_and_itp_sop(
            payload_obj,
            calc_result,
            str(selected["brand_code"]),
            brand_catalog=brand_catalog,
            itp_blocks=itp_blocks,
            sop_steps=sop_steps,
            stock_data=stock_data,
            sensitive_price_access=profile.sensitive_price_access,
        )

    ver_row = (
        await db.execute(
            text("SELECT COALESCE(MAX(snapshot_version), 0) AS max_ver FROM eng_selection_snapshots WHERE intake_id = :iid"),
            {"iid": intake_id},
        )
    ).mappings().first()
    next_ver = int((ver_row or {}).get("max_ver") or 0) + 1
    snap_id = f"snap_{uuid.uuid4().hex[:12]}"

    await db.execute(
        text(
            """
            INSERT INTO eng_selection_snapshots (
                id, intake_id, snapshot_version, is_locked,
                calc_result, veto_gate_results, scoring_matrix,
                top1_option, top2_option, selected_option,
                stock_snapshot, bom_preview, itp_sop_preview, created_by
            ) VALUES (
                :id, :intake_id, :ver, false,
                CAST(:calc AS jsonb), CAST(:veto AS jsonb), CAST(:matrix AS jsonb),
                CAST(:top1 AS jsonb), CAST(:top2 AS jsonb), CAST(:sel AS jsonb),
                CAST(:stock AS jsonb), CAST(:bom AS jsonb), CAST(:itp AS jsonb), :actor
            )
            """
        ),
        {
            "id": snap_id,
            "intake_id": intake_id,
            "ver": next_ver,
            "calc": json.dumps(calc_result, ensure_ascii=False),
            "veto": json.dumps(veto_results, ensure_ascii=False),
            "matrix": json.dumps(scoring_matrix, ensure_ascii=False),
            "top1": json.dumps(top1, ensure_ascii=False) if top1 else "null",
            "top2": json.dumps(top2, ensure_ascii=False) if top2 else "null",
            "sel": json.dumps(selected, ensure_ascii=False) if selected else "null",
            "stock": json.dumps(
                {"mirror_status": stock_data.get("mirror_status"), "note": stock_data.get("note")},
                ensure_ascii=False,
            ),
            "bom": json.dumps(bom_preview, ensure_ascii=False),
            "itp": json.dumps(itp_sop_preview, ensure_ascii=False),
            "actor": profile.user_name,
        },
    )
    await db.commit()
    return await get_snapshot_by_id(db, snap_id, profile=profile)


def _row_to_snapshot(r: dict[str, Any]) -> SelectionSnapshotItem:
    return SelectionSnapshotItem(
        id=str(r["id"]),
        intake_id=str(r["intake_id"]),
        intake_no=str(r.get("intake_no") or ""),
        project_name=str(r.get("project_name") or ""),
        business_track=str(r.get("business_track") or ""),
        snapshot_version=int(r.get("snapshot_version") or 1),
        is_locked=bool(r.get("is_locked", False)),
        locked_by=str(r["locked_by"]) if r.get("locked_by") else None,
        locked_at=_now_iso(r.get("locked_at")) or None,
        calc_result=_parse_json_field(r.get("calc_result"), {}),
        veto_gate_results=_parse_json_field(r.get("veto_gate_results"), []),
        scoring_matrix=_parse_json_field(r.get("scoring_matrix"), []),
        top1_option=_parse_json_field(r.get("top1_option"), None),
        top2_option=_parse_json_field(r.get("top2_option"), None),
        selected_option=_parse_json_field(r.get("selected_option"), None),
        stock_snapshot=_parse_json_field(r.get("stock_snapshot"), {}),
        bom_preview=_parse_json_field(r.get("bom_preview"), []),
        itp_sop_preview=_parse_json_field(r.get("itp_sop_preview"), {}),
        created_by=str(r.get("created_by") or ""),
        created_at=_now_iso(r.get("created_at")),
        updated_at=_now_iso(r.get("updated_at")),
    )


async def list_snapshots(
    db: AsyncSession,
    *,
    profile: EngineeringPermissionProfile,
    intake_id: str | None = None,
    business_track: str | None = None,
) -> list[SelectionSnapshotItem]:
    clauses = ["1=1"]
    params: dict[str, Any] = {}
    if profile.track_locked:
        clauses.append("i.business_track = :locked_track")
        params["locked_track"] = profile.default_track
    elif business_track and business_track != "ALL":
        clauses.append("i.business_track = :track")
        params["track"] = business_track
    if intake_id:
        clauses.append("s.intake_id = :iid")
        params["iid"] = intake_id

    rows = (
        await db.execute(
            text(
                f"""
                SELECT s.*, i.intake_no, i.project_name, i.business_track
                FROM eng_selection_snapshots s
                JOIN eng_project_intakes i ON i.id = s.intake_id
                WHERE {' AND '.join(clauses)}
                ORDER BY s.created_at DESC
                LIMIT 100
                """
            ),
            params,
        )
    ).mappings().all()
    return [_row_to_snapshot(dict(r)) for r in rows]


async def get_snapshot_by_id(
    db: AsyncSession,
    snapshot_id: str,
    *,
    profile: EngineeringPermissionProfile,
) -> SelectionSnapshotItem:
    row = (
        await db.execute(
            text(
                """
                SELECT s.*, i.intake_no, i.project_name, i.business_track
                FROM eng_selection_snapshots s
                JOIN eng_project_intakes i ON i.id = s.intake_id
                WHERE s.id = :id
                """
            ),
            {"id": snapshot_id},
        )
    ).mappings().first()
    if not row:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="选型快照不存在")
    snap = _row_to_snapshot(dict(row))
    if profile.track_locked and snap.business_track != profile.default_track:
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="无权访问其他业务赛道选型快照")
    return snap


async def lock_snapshot_selection(
    db: AsyncSession,
    snapshot_id: str,
    *,
    selected_brand_code: str,
    profile: EngineeringPermissionProfile,
) -> SelectionSnapshotItem:
    snap = await get_snapshot_by_id(db, snapshot_id, profile=profile)
    intake = await get_intake_by_id(db, snap.intake_id, profile=profile)
    payload_obj = IntakeInputPayload(**intake.input_payload)
    target_code = selected_brand_code.strip().upper()
    chosen = next(
        (x for x in snap.scoring_matrix if str(x.get("brand_code", "")).upper() == target_code),
        None,
    )
    if not chosen:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=f"品牌 {target_code} 未通过第一层门禁或不在本次候选打分列表中",
        )

    catalog_payload = await _load_active_rule_payload(
        db, "BRAND_CATALOG", "core_fire_brands", {"brands": DEFAULT_BRAND_CATALOG}
    )
    brand_catalog = list(catalog_payload.get("brands") or DEFAULT_BRAND_CATALOG)
    itp_blocks = await _load_active_rule_payload(db, "ITP_BLOCK", "modular_itp_blocks", DEFAULT_ITP_BLOCKS)
    sop_payload = await _load_active_rule_payload(
        db, "SOP_BLOCK", "modular_sop_blocks", {"steps": DEFAULT_SOP_BLOCKS}
    )
    sop_steps = list(sop_payload.get("steps") or DEFAULT_SOP_BLOCKS)
    all_codes = [str(it["code"]) for b in brand_catalog for it in (b.get("bom_items") or [])]
    stock_data = await query_ys_material_stock_readonly(db, all_codes)

    bom_preview, itp_sop_preview = assemble_bom_and_itp_sop(
        payload_obj,
        snap.calc_result,
        target_code,
        brand_catalog=brand_catalog,
        itp_blocks=itp_blocks,
        sop_steps=sop_steps,
        stock_data=stock_data,
        sensitive_price_access=profile.sensitive_price_access,
    )

    await db.execute(
        text(
            """
            UPDATE eng_selection_snapshots
            SET is_locked = true,
                locked_by = :actor,
                locked_at = NOW(),
                selected_option = CAST(:sel AS jsonb),
                bom_preview = CAST(:bom AS jsonb),
                itp_sop_preview = CAST(:itp AS jsonb),
                updated_at = NOW()
            WHERE id = :id
            """
        ),
        {
            "id": snapshot_id,
            "actor": profile.user_name,
            "sel": json.dumps(chosen, ensure_ascii=False),
            "bom": json.dumps(bom_preview, ensure_ascii=False),
            "itp": json.dumps(itp_sop_preview, ensure_ascii=False),
        },
    )
    await db.commit()
    return await get_snapshot_by_id(db, snapshot_id, profile=profile)


async def list_standard_rules(
    db: AsyncSession,
    *,
    rule_type: str | None = None,
    business_track: str | None = None,
) -> list[StandardRuleItem]:
    clauses = ["1=1"]
    params: dict[str, Any] = {}
    if rule_type and rule_type != "ALL":
        clauses.append("rule_type = :rt")
        params["rt"] = rule_type
    if business_track and business_track != "ALL":
        clauses.append("business_track IN ('ALL', :bt)")
        params["bt"] = business_track

    rows = (
        await db.execute(
            text(
                f"""
                SELECT * FROM eng_standard_rules
                WHERE {' AND '.join(clauses)}
                ORDER BY rule_type ASC, rule_key ASC
                """
            ),
            params,
        )
    ).mappings().all()
    return [
        StandardRuleItem(
            id=str(r["id"]),
            rule_type=str(r["rule_type"]),
            business_track=str(r["business_track"]),
            rule_key=str(r["rule_key"]),
            title=str(r["title"]),
            version=int(r["version"]),
            payload=_parse_json_field(r["payload"], {}),
            is_active=bool(r["is_active"]),
            created_by=str(r.get("created_by") or ""),
            created_at=_now_iso(r.get("created_at")),
            updated_at=_now_iso(r.get("updated_at")),
        )
        for r in rows
    ]


async def upsert_standard_rule(
    db: AsyncSession,
    body: StandardRuleUpsertRequest,
    *,
    profile: EngineeringPermissionProfile,
) -> StandardRuleItem:
    if not profile.can_edit_standards:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="仅规范组、产品组、工程技术中心负责人或管理员可编辑 L2 专有规范与权重",
        )
    row = (
        await db.execute(
            text(
                """
                INSERT INTO eng_standard_rules (
                    id, rule_type, business_track, rule_key, title, version, payload, is_active, created_by
                ) VALUES (
                    :id, :rt, :bt, :rk, :title, 1, CAST(:payload AS jsonb), :active, :actor
                )
                ON CONFLICT (rule_type, business_track, rule_key)
                DO UPDATE SET
                    title = EXCLUDED.title,
                    payload = EXCLUDED.payload,
                    is_active = EXCLUDED.is_active,
                    version = eng_standard_rules.version + 1,
                    updated_at = NOW()
                RETURNING *
                """
            ),
            {
                "id": f"rule_{uuid.uuid4().hex[:12]}",
                "rt": body.rule_type,
                "bt": body.business_track,
                "rk": body.rule_key.strip(),
                "title": body.title.strip(),
                "payload": json.dumps(body.payload, ensure_ascii=False),
                "active": body.is_active,
                "actor": profile.user_name,
            },
        )
    ).mappings().first()
    await db.commit()
    assert row is not None
    return StandardRuleItem(
        id=str(row["id"]),
        rule_type=str(row["rule_type"]),
        business_track=str(row["business_track"]),
        rule_key=str(row["rule_key"]),
        title=str(row["title"]),
        version=int(row["version"]),
        payload=_parse_json_field(row["payload"], {}),
        is_active=bool(row["is_active"]),
        created_by=str(row.get("created_by") or ""),
        created_at=_now_iso(row.get("created_at")),
        updated_at=_now_iso(row.get("updated_at")),
    )


async def list_rbac_group_mappings(db: AsyncSession) -> list[EngineeringGroupMappingItem]:
    rows = (
        await db.execute(
            text("SELECT * FROM eng_rbac_group_mappings ORDER BY id ASC")
        )
    ).mappings().all()
    return [
        EngineeringGroupMappingItem(
            id=str(r["id"]),
            dept_keyword=str(r["dept_keyword"]),
            group_label=str(r["group_label"]),
            default_track=str(r["default_track"]),  # type: ignore[arg-type]
            menu_permissions=_parse_json_field(r["menu_permissions"], {}),
            is_active=bool(r["is_active"]),
            updated_by=str(r.get("updated_by") or ""),
            updated_at=_now_iso(r.get("updated_at")),
        )
        for r in rows
    ]


async def update_rbac_group_mapping(
    db: AsyncSession,
    mapping_id: str,
    *,
    default_track: str,
    menu_permissions: dict[str, str],
    is_active: bool,
    actor: str,
) -> EngineeringGroupMappingItem:
    row = (
        await db.execute(
            text(
                """
                UPDATE eng_rbac_group_mappings
                SET default_track = :track,
                    menu_permissions = CAST(:perms AS jsonb),
                    is_active = :active,
                    updated_by = :actor,
                    updated_at = NOW()
                WHERE id = :id
                RETURNING *
                """
            ),
            {
                "id": mapping_id,
                "track": default_track,
                "perms": json.dumps(menu_permissions, ensure_ascii=False),
                "active": is_active,
                "actor": actor,
            },
        )
    ).mappings().first()
    if not row:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="分组映射记录不存在")
    await db.commit()
    return EngineeringGroupMappingItem(
        id=str(row["id"]),
        dept_keyword=str(row["dept_keyword"]),
        group_label=str(row["group_label"]),
        default_track=str(row["default_track"]),  # type: ignore[arg-type]
        menu_permissions=_parse_json_field(row["menu_permissions"], {}),
        is_active=bool(row["is_active"]),
        updated_by=str(row.get("updated_by") or ""),
        updated_at=_now_iso(row.get("updated_at")),
    )
