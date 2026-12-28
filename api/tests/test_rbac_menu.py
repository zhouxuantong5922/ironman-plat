from app.services.rbac_menu_service import (
    COMMON_BASE_MENU_IDS,
    DEFAULT_ROLE_MENU_IDS,
    KNOWN_MENU_ID_SET,
    infer_role_from_dept_and_title,
    normalize_role_code,
)


def test_infer_role_matches_real_dingtalk_departments() -> None:
    cases = {
        "/企业根部门/采购部/仓储组": "warehouse",
        "/企业根部门/采购部": "purchase",
        "/企业根部门/营销中心/客服部": "cs",
        "/企业根部门/营销中心/项目部": "project",
        "/企业根部门/营销中心/营销部": "sales",
        "/企业根部门/现场项目部": "project",
        "/企业根部门/质量管理部/QC组": "qa",
        "/企业根部门/生产车间": "mfg",
        "/企业根部门/研发中心/产品研发部": "rd_center",
        "/企业根部门/工程技术中心/储能技术部/结构组": "eng_tech",
        "/企业根部门/摩世勒/工程技术中心": "eng_tech",
        "/企业根部门/摩世勒/外贸部": "sales",
        "/企业根部门/摩世勒/财务部": "finance",
        "/企业根部门/行政人事部/数字化部": "it_admin",
        "/企业根部门/行政人事部/新媒体部": "hr_admin",
        "/企业根部门/行政人事部": "hr_admin",
        "/企业根部门/董事办": "exec",
    }
    for path, expected in cases.items():
        assert infer_role_from_dept_and_title(path) == expected, path


def test_default_menus_are_minimal_and_valid() -> None:
    assert normalize_role_code("rd_eng") == "eng_tech"
    assert normalize_role_code("mfg_qa") == "mfg"
    for rk, menus in DEFAULT_ROLE_MENU_IDS.items():
        assert set(menus) <= KNOWN_MENU_ID_SET, rk
        if rk == "it_admin":
            continue
        extra = set(menus) - set(COMMON_BASE_MENU_IDS)
        # 普通部门最多 4 项业务菜单，且绝不包含平台治理/规划/沙盒
        assert len(extra) <= 4, rk
        assert not extra & {"plat_sync", "plat_rbac", "blueprint", "roadmap_eval", "lab_sandbox"}, rk
    # 仓储组严格隔离采购毛利底价
    assert "pur_margin" not in DEFAULT_ROLE_MENU_IDS["warehouse"]
    assert "pur_margin" in DEFAULT_ROLE_MENU_IDS["purchase"]
