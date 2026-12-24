"""工程技术域核心确定性逻辑与钉钉分组 RBAC 单元测试。"""

from __future__ import annotations

from app.schemas.engineering import (
    ComplianceParams,
    GeometryParams,
    IntakeInputPayload,
    MaterialParams,
    OwnerParams,
    QualityDeliveryParams,
)
from app.services.engineering_service import (
    DEFAULT_BRAND_CATALOG,
    DEFAULT_BRAND_WEIGHTS,
    DEFAULT_ITP_BLOCKS,
    DEFAULT_SOP_BLOCKS,
    assemble_bom_and_itp_sop,
    calculate_fire_engineering,
    resolve_engineering_permissions_pure,
    run_two_layer_selection,
    validate_intake_completeness,
)


def _build_valid_40ft_payload() -> IntakeInputPayload:
    return IntakeInputPayload(
        geometry=GeometryParams(
            container_size="40尺高柜 (40HQ)",
            zone_count=2,
            zone_volume_m3=36.5,
            ambient_temp_range="-20~55℃",
            ambient_humidity="≤95%RH",
            altitude_m=1500,
            vent_condition="顶部重力自动泄压口",
        ),
        compliance=ComplianceParams(
            country_region="中国 / 欧洲出口",
            fire_standard="NFPA 2001",
            cert_requirements=["3C", "UL", "CE"],
            agent_type="HFC-227ea",
        ),
        owner=OwnerParams(
            owner_shortlist=["HONEYWELL", "SIEMENS", "JADEBIRD"],
            redundancy_level="N+1 主备电双回路",
            comm_protocol="Modbus",
            delivery_language="中英文双语",
        ),
        material=MaterialParams(
            brand_modules=["控制器", "探测器", "瓶组", "阀门", "手动按钮"],
            prefer_existing_stock=True,
            ip_rating_required="IP54",
        ),
        quality=QualityDeliveryParams(
            fat_sat_level="全项 FAT + 现场 SAT",
            assembly_notes="模块化预制管网",
        ),
    )


def test_missing_fields_blocks_incomplete_intake() -> None:
    empty_payload = IntakeInputPayload()
    missing = validate_intake_completeness(empty_payload)
    field_names = {m.field for m in missing}
    assert len(missing) >= 10
    assert "geometry.container_size" in field_names
    assert "geometry.altitude_m" in field_names
    assert "compliance.cert_requirements" in field_names
    assert "owner.owner_shortlist" in field_names
    assert "quality.fat_sat_level" in field_names

    valid_payload = _build_valid_40ft_payload()
    assert validate_intake_completeness(valid_payload) == []


def test_deterministic_fire_engineering_calc_reproducible() -> None:
    payload = _build_valid_40ft_payload()
    r1 = calculate_fire_engineering(payload)
    r2 = calculate_fire_engineering(payload)
    assert r1 == r2
    assert r1["zone_count"] == 2
    assert r1["total_volume_m3"] == 73.0
    assert 0.80 <= r1["altitude_correction_factor"] <= 0.85
    assert r1["total_agent_kg"] > 0
    assert r1["cylinder_count"] >= 2
    assert r1["total_nozzles"] >= 4
    assert r1["vent_area_m2_per_zone"] >= 0.06


def test_two_layer_veto_gate_and_5d_scoring() -> None:
    payload = _build_valid_40ft_payload()
    # 强制要求 FM + BACnet，将淘汰 JADEBIRD 与 GST（仅剩 HONEYWELL / SIEMENS）
    payload.compliance.cert_requirements = ["3C", "UL", "FM"]
    payload.owner.comm_protocol = "BACnet"
    payload.owner.owner_shortlist = ["不限"]

    stock_data = {
        "mirror_status": "live_pg16",
        "items": {
            "HW-CTRL-NF3030": {"stock_qty": 10, "enabled": True},
            "HW-DET-SMK01": {"stock_qty": 50, "enabled": True},
            "HW-DET-TEMP01": {"stock_qty": 50, "enabled": True},
            "HW-MCP-01": {"stock_qty": 20, "enabled": True},
            "SIE-CTRL-XC10": {"stock_qty": 0, "enabled": True},
        },
    }

    veto, _matrix, top1, top2 = run_two_layer_selection(
        payload,
        brand_catalog=DEFAULT_BRAND_CATALOG,
        weights=DEFAULT_BRAND_WEIGHTS,
        stock_data=stock_data,
        sensitive_price_access=False,
    )

    veto_map = {v["brand_code"]: v for v in veto}
    assert veto_map["HONEYWELL"]["passed"] is True
    assert veto_map["SIEMENS"]["passed"] is True
    assert veto_map["JADEBIRD"]["passed"] is False
    assert any("FM" in r for r in veto_map["JADEBIRD"]["eliminated_reasons"])
    assert veto_map["GST"]["passed"] is False

    assert top1 is not None and top1["brand_code"] == "HONEYWELL"
    assert top2 is not None and top2["brand_code"] == "SIEMENS"
    assert top1["total_score"] > top2["total_score"]
    # 非敏感权限角色不得暴露 reference_unit_cost_cny
    assert "reference_unit_cost_cny" not in top1


def test_modular_itp_sop_assembly_counts_and_wh_points() -> None:
    payload = _build_valid_40ft_payload()
    calc = calculate_fire_engineering(payload)
    stock_data = {"mirror_status": "degraded_empty", "items": {}}

    bom_hw, itp_hw = assemble_bom_and_itp_sop(
        payload,
        calc,
        "HONEYWELL",
        brand_catalog=DEFAULT_BRAND_CATALOG,
        itp_blocks=DEFAULT_ITP_BLOCKS,
        sop_steps=DEFAULT_SOP_BLOCKS,
        stock_data=stock_data,
        sensitive_price_access=False,
    )
    assert len(bom_hw) >= 6
    assert itp_hw["summary"]["controller_itp_count"] == 12
    assert itp_hw["summary"]["detector_itp_count"] == 2
    assert itp_hw["summary"]["manual_button_itp_count"] == 2
    assert itp_hw["summary"]["total_itp_items"] == 16
    assert itp_hw["summary"]["hold_points_h"] > 0
    assert itp_hw["summary"]["witness_points_w"] > 0

    _, itp_sie = assemble_bom_and_itp_sop(
        payload,
        calc,
        "SIEMENS",
        brand_catalog=DEFAULT_BRAND_CATALOG,
        itp_blocks=DEFAULT_ITP_BLOCKS,
        sop_steps=DEFAULT_SOP_BLOCKS,
        stock_data=stock_data,
        sensitive_price_access=True,
    )
    assert itp_sie["summary"]["controller_itp_count"] == 11
    assert itp_sie["summary"]["total_itp_items"] == 15


def test_dingtalk_group_rbac_and_track_isolation() -> None:
    p_epc = resolve_engineering_permissions_pure(
        {"id": "u1", "name": "张工", "dept_name": "工程技术中心/EPC工程技术部", "roles": ["rd_eng"]}
    )
    assert p_epc.default_track == "EPC"
    assert p_epc.track_locked is True
    assert p_epc.allowed_tracks == ["EPC"]
    assert p_epc.can_edit_standards is False
    assert p_epc.sensitive_price_access is False

    p_catl = resolve_engineering_permissions_pure(
        {"id": "u2", "name": "李工", "dept_name": "工程技术中心/储能1组（宁德组）", "roles": ["rd_eng"]}
    )
    assert p_catl.default_track == "STORAGE_CATL"
    assert p_catl.track_locked is True

    p_non_catl = resolve_engineering_permissions_pure(
        {"id": "u3", "name": "王工", "dept_name": "工程技术中心/储能小组（非宁德）", "roles": ["rd_eng"]}
    )
    assert p_non_catl.default_track == "STORAGE_NON_CATL"
    assert p_non_catl.track_locked is True

    p_verify = resolve_engineering_permissions_pure(
        {"id": "u4", "name": "赵工", "dept_name": "工程技术中心/验证组", "roles": ["rd_eng"]}
    )
    assert p_verify.default_track == "ALL"
    assert p_verify.track_locked is False
    assert p_verify.menu_permissions["4"] == "R+Sign"
    assert p_verify.menu_permissions["5"] == "RW"

    p_std = resolve_engineering_permissions_pure(
        {"id": "u5", "name": "周工", "dept_name": "工程技术中心/规范组", "roles": ["rd_eng"]}
    )
    assert p_std.can_edit_standards is True
    assert p_std.menu_permissions["6"] == "RW"
