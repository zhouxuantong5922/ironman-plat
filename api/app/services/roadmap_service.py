"""平台规划评估与演进控制台服务（落库可编辑 + 依赖/并行分析）。"""

from __future__ import annotations

import json
import uuid
from typing import Any

from fastapi import HTTPException, status
from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncSession

DEFAULT_SEED_ITEMS: list[dict[str, Any]] = [
    {
        "code": "L1-01",
        "title": "本地 GPU 算力底座 (3×A4000 / A6000) 与 Ollama 部署",
        "layer": "L1_INFRA",
        "category": "external",
        "track": "ai_parallel",
        "status": "live",
        "priority": "P0",
        "maturity_score": 4,
        "progress_pct": 90,
        "can_parallel": True,
        "depends_on": [],
        "owner_dept": "数字化部 / IT",
        "leadership_support_need": "已完成现有 GPU 部署，后续按并发量评估扩容",
        "route_path": "/ai-hub",
        "notes": "已运行本地 Ollama 模型，作为红区密级数据 100% 不出内网的推理底座。",
    },
    {
        "code": "L1-02",
        "title": "群晖 NAS 四级受控文控目录 (01草稿→04作废) 与权限隔离",
        "layer": "L1_INFRA",
        "category": "external",
        "track": "system",
        "status": "planned",
        "priority": "P0",
        "maturity_score": 1,
        "progress_pct": 20,
        "can_parallel": False,
        "depends_on": [],
        "owner_dept": "技术研发部 + IT",
        "leadership_support_need": "需要技术负责人拍板受控目录命名规范与归档签审制度",
        "route_path": "/assets/nas",
        "notes": "不购买昂贵商业 PDM，依托现有群晖 RS3626XS 建立四级受控目录。",
    },
    {
        "code": "L1-03",
        "title": "钉钉 SSO 单点登录与 13 部门 135 人组织架构同步",
        "layer": "L1_INFRA",
        "category": "integrate",
        "track": "system",
        "status": "live",
        "priority": "P0",
        "maturity_score": 4,
        "progress_pct": 85,
        "can_parallel": True,
        "depends_on": [],
        "owner_dept": "数字化部 / 人事行政",
        "leadership_support_need": "人事部门保持钉钉组织架构与离职状态及时维护",
        "route_path": "/platform/rbac",
        "notes": "钉钉主身份源 + 本地管理员应急兜底已跑通。",
    },
    {
        "code": "L1-04",
        "title": "RICOH 彩打管控与 VPN/终端安全审计接入",
        "layer": "L1_INFRA",
        "category": "external",
        "track": "system",
        "status": "in_progress",
        "priority": "P2",
        "maturity_score": 3,
        "progress_pct": 70,
        "can_parallel": True,
        "depends_on": [],
        "owner_dept": "数字化部 / IT",
        "leadership_support_need": "行政配合宣贯图纸防外泄与彩色打印分级权限",
        "route_path": "/platform/ops",
        "notes": "RICOH MP C3504ex 彩打管控已落地，待在平台统一呈现运维状态。",
    },
    {
        "code": "L2-01",
        "title": "用友 YonSuite 只读镜像同步与手动生产库导入",
        "layer": "L2_DATA",
        "category": "integrate",
        "track": "system",
        "status": "live",
        "priority": "P0",
        "maturity_score": 5,
        "progress_pct": 95,
        "can_parallel": False,
        "depends_on": [],
        "owner_dept": "数字化部 / IT",
        "leadership_support_need": "保持用友 YS 零二开原则，保障 OpenAPI 只读凭证稳定",
        "route_path": "/platform/ys-sync",
        "notes": "已纳管 37 个水位线、68 万+ 镜像行，支持开发库一键手动导入生产 YS 数据。",
    },
    {
        "code": "L2-02",
        "title": "用友主数据治理：物料编码唯一性与单据必填 Project_ID",
        "layer": "L2_DATA",
        "category": "external",
        "track": "system",
        "status": "in_progress",
        "priority": "P0",
        "maturity_score": 2,
        "progress_pct": 35,
        "can_parallel": False,
        "depends_on": ["L2-01"],
        "owner_dept": "运营/销售/采购/研发",
        "leadership_support_need": "需要公司高层发文明确：无编码禁建单、无 Project_ID 禁下采购/补料",
        "route_path": "/purchase/bom-gate",
        "notes": "这是消防成套项目制全流程贯通的最大前置硬依赖。",
    },
    {
        "code": "L2-03",
        "title": "WeKnora 知识库容器部署与消防国标/企业制度入库",
        "layer": "L2_DATA",
        "category": "external",
        "track": "ai_parallel",
        "status": "in_progress",
        "priority": "P0",
        "maturity_score": 3,
        "progress_pct": 65,
        "can_parallel": True,
        "depends_on": ["L1-01"],
        "owner_dept": "数字化部 / 技术研发",
        "leadership_support_need": "业务部门提供现行 Word/Excel 制度与常用国标（无需写 Markdown）",
        "route_path": "/ai-hub",
        "notes": "WeKnora 已部署，待填入 API Key 即可从 Mock 秒切真实向量检索。",
    },
    {
        "code": "L2-04",
        "title": "ONLYOFFICE + kkFileView 图纸与文档在线预览容器",
        "layer": "L2_DATA",
        "category": "external",
        "track": "system",
        "status": "planned",
        "priority": "P1",
        "maturity_score": 0,
        "progress_pct": 0,
        "can_parallel": True,
        "depends_on": ["L1-02"],
        "owner_dept": "数字化部 / IT",
        "leadership_support_need": "无需新增采购费，只需服务器内存资源确认",
        "route_path": "/assets/nas",
        "notes": "让员工在浏览器里直接带水印看 DWG/PDF/Word/Excel，不下载本地防泄密。",
    },
    {
        "code": "L3-01",
        "title": "全员友好 AI 统一工作台（多模型密级路由：Ollama / DeepSeek / 千问）",
        "layer": "L3_AI",
        "category": "build",
        "track": "ai_parallel",
        "status": "live",
        "priority": "P0",
        "maturity_score": 4,
        "progress_pct": 85,
        "can_parallel": True,
        "depends_on": ["L1-01"],
        "owner_dept": "数字化部 / IT",
        "leadership_support_need": "鼓励全员免门槛试用，反馈高频提问场景反哺知识库",
        "route_path": "/ai-hub",
        "notes": "红区内部业务数据强锁本地 Ollama，绿区消防国标与通用办公走 DeepSeek/千问。",
    },
    {
        "code": "L3-02",
        "title": "AI 业务查数只读工具集（跨部门直接对话查订单/毛利/MRP/需求）",
        "layer": "L3_AI",
        "category": "build",
        "track": "ai_parallel",
        "status": "live",
        "priority": "P0",
        "maturity_score": 3,
        "progress_pct": 80,
        "can_parallel": True,
        "depends_on": ["L2-01", "L3-01"],
        "owner_dept": "数字化部 / IT",
        "leadership_support_need": "各部门主管确认希望 AI 每天自动播报的 3 个核心指标",
        "route_path": "/ai-hub",
        "notes": "基于白名单只读查询工具，严禁大模型直接拼写任意写库 SQL。",
    },
    {
        "code": "L3-03",
        "title": "Codex 受控数据分析沙盒（前端业务骨干助手 + 后台 FDE 引擎）",
        "layer": "L3_AI",
        "category": "build",
        "track": "ai_parallel",
        "status": "in_progress",
        "priority": "P1",
        "maturity_score": 3,
        "progress_pct": 70,
        "can_parallel": True,
        "depends_on": ["L3-01", "L3-02"],
        "owner_dept": "数字化部 / IT",
        "leadership_support_need": "选定 2–3 名财务/采购/项目骨干作为首批种子用户试用",
        "route_path": "/ai-hub",
        "notes": "双模式运行：前端提供安全受控数据分析卡片，后台可接入 Codex CLI 跑复杂脚本。",
    },
    {
        "code": "L3-04",
        "title": "数字员工组织花名册与 FDE 孵化任务台",
        "layer": "L3_AI",
        "category": "build",
        "track": "ai_parallel",
        "status": "live",
        "priority": "P1",
        "maturity_score": 4,
        "progress_pct": 85,
        "can_parallel": True,
        "depends_on": ["L3-01"],
        "owner_dept": "数字化部 / 各业务部门",
        "leadership_support_need": "明确每个部门数字员工对接人与首批替代的重复工作环节",
        "route_path": "/digital-employees",
        "notes": "已将数字员工纳入组织架构视角，清晰定义材料来源与演进方向。",
    },
    {
        "code": "L4-01",
        "title": "销售订单回款、应收逾期催收与综合经营分析看板",
        "layer": "L4_APP",
        "category": "build",
        "track": "system",
        "status": "live",
        "priority": "P0",
        "maturity_score": 4,
        "progress_pct": 90,
        "can_parallel": False,
        "depends_on": ["L2-01"],
        "owner_dept": "财务部 / 销售部",
        "leadership_support_need": "财务确认月度应收账龄与毛利核算唯一口径",
        "route_path": "/finance/analytics",
        "notes": "已基于 YS 镜像跑通订单回款、应收催收草稿与业财对账。",
    },
    {
        "code": "L4-02",
        "title": "MRP 算需齐套、采购毛利与 BOM 数据校验防呆门禁",
        "layer": "L4_APP",
        "category": "build",
        "track": "system",
        "status": "live",
        "priority": "P0",
        "maturity_score": 4,
        "progress_pct": 85,
        "can_parallel": False,
        "depends_on": ["L2-01"],
        "owner_dept": "采购部 / 工程研发",
        "leadership_support_need": "启用定时巡检邮件/钉钉告警，要求责任人每日清零红灯项",
        "route_path": "/purchase/bom-gate",
        "notes": "已具备缺 BOM、编码不匹配、BOM 差异只读巡检能力。",
    },
    {
        "code": "L4-03",
        "title": "Project_ID 一项目一档主线看板（S1立项→S6验收回款）",
        "layer": "L4_APP",
        "category": "build",
        "track": "system",
        "status": "planned",
        "priority": "P0",
        "maturity_score": 1,
        "progress_pct": 15,
        "can_parallel": False,
        "depends_on": ["L2-02", "L4-01", "L4-02"],
        "owner_dept": "项目交付部 / 数字化部",
        "leadership_support_need": "明确项目经理负责维护 6 个关键里程碑节点",
        "route_path": "/project/process",
        "notes": "打通销售合同、BOM、采购齐套、发货与验收的统一中枢视图。",
    },
    {
        "code": "L4-04",
        "title": "消防红线一：CAD/BOM 自动验图 (ezdxf) 与缺码硬拦截",
        "layer": "L4_APP",
        "category": "integrate",
        "track": "system",
        "status": "planned",
        "priority": "P1",
        "maturity_score": 1,
        "progress_pct": 10,
        "can_parallel": False,
        "depends_on": ["L1-02", "L2-02"],
        "owner_dept": "技术研发部",
        "leadership_support_need": "技术部统一中望 CAD 图框标题栏与明细表块属性模板",
        "route_path": "/assets/nas",
        "notes": "通过只读解析归档图纸，自动比对用友物料库拦截停用料/错码。",
    },
    {
        "code": "L4-05",
        "title": "消防红线二：ECN 工程变更 5 分钟穿透在途采购与车间工单",
        "layer": "L4_APP",
        "category": "build",
        "track": "system",
        "status": "planned",
        "priority": "P1",
        "maturity_score": 0,
        "progress_pct": 0,
        "can_parallel": False,
        "depends_on": ["L4-02", "L4-03"],
        "owner_dept": "研发 / 采购 / 生产",
        "leadership_support_need": "确立 ECN 变更必经平台触发钉钉卡片通知的刚性流程",
        "route_path": "/assets/ecn-change",
        "notes": "杜绝改图未通知采购/车间导致的错买料、错装配返工。",
    },
    {
        "code": "L4-06",
        "title": "消防红线三：3C 认证 / 型检报告与出厂资料包零漏带放行",
        "layer": "L4_APP",
        "category": "build",
        "track": "system",
        "status": "planned",
        "priority": "P1",
        "maturity_score": 0,
        "progress_pct": 0,
        "can_parallel": True,
        "depends_on": ["L1-02"],
        "owner_dept": "品质部 / 交付部",
        "leadership_support_need": "品质部整理一份标准产品型号与 3C/型检证书映射表",
        "route_path": "/mfg/cert-dossier",
        "notes": "可脱离项目主线独立先行，发货前按设备清单自动校验随货资料齐套。",
    },
    {
        "code": "L4-07",
        "title": "消防红线四：工地异常补料关联 Project_ID 审批与成本归集",
        "layer": "L4_APP",
        "category": "integrate",
        "track": "system",
        "status": "planned",
        "priority": "P1",
        "maturity_score": 0,
        "progress_pct": 0,
        "can_parallel": False,
        "depends_on": ["L2-02", "L4-03"],
        "owner_dept": "工程现场 / 仓储 / 财务",
        "leadership_support_need": "钉钉补料审批表单增加 Project_ID 必填项并要求仓库凭单发料",
        "route_path": "/project/acceptance-rectify",
        "notes": "堵住现场口头补料导致的项目毛利黑洞与库存账实不符。",
    },
    {
        "code": "L5-01",
        "title": "全员痛点需求收集、帮助文档中心与右侧悬浮反馈条",
        "layer": "L5_PORTAL",
        "category": "build",
        "track": "system",
        "status": "live",
        "priority": "P0",
        "maturity_score": 5,
        "progress_pct": 100,
        "can_parallel": True,
        "depends_on": [],
        "owner_dept": "数字化部 / 全员",
        "leadership_support_need": "已上线，推动各部门提报真实痛点形成需求池闭环",
        "route_path": "/requirements",
        "notes": "支持截图粘贴上传、分享链接、已读/闭环追踪与内置帮助文档。",
    },
    {
        "code": "L5-02",
        "title": "平台规划评估与演进控制台（本页：可编辑、依赖与并行分析）",
        "layer": "L5_PORTAL",
        "category": "build",
        "track": "system",
        "status": "live",
        "priority": "P0",
        "maturity_score": 4,
        "progress_pct": 95,
        "can_parallel": True,
        "depends_on": [],
        "owner_dept": "数字化部 / 管理层",
        "leadership_support_need": "定期与领导复盘本台账，按实际资源投入动态调整 P0/P1 与暂缓项",
        "route_path": "/roadmap",
        "notes": "动态评估自身进展与能力，支持随时修改状态、成熟度、依赖和投入说明。",
    },
    {
        "code": "L5-03",
        "title": "钉钉高频轻触达卡片（逾期催收 / 齐套预警 / 巡检红灯推送）",
        "layer": "L5_PORTAL",
        "category": "integrate",
        "track": "system",
        "status": "planned",
        "priority": "P1",
        "maturity_score": 1,
        "progress_pct": 15,
        "can_parallel": True,
        "depends_on": ["L1-03", "L4-02"],
        "owner_dept": "数字化部 / IT",
        "leadership_support_need": "开通钉钉企业内部应用机器人消息发送权限",
        "route_path": "/blueprint",
        "notes": "实现“85% 高频待办在钉钉卡片点一下处理，15% 复杂分析回 Web 门户”。",
    },
]


def _parse_json_list(raw: Any) -> list[str]:
    if not raw:
        return []
    if isinstance(raw, list):
        return [str(x) for x in raw if str(x).strip()]
    try:
        parsed = json.loads(str(raw))
        if isinstance(parsed, list):
            return [str(x) for x in parsed if str(x).strip()]
    except ValueError:
        return []
    return []


async def ensure_seeded(db: AsyncSession) -> None:
    cnt = int(
        (await db.execute(text("SELECT COUNT(*) FROM sys_platform_roadmap_items"))).scalar() or 0
    )
    if cnt > 0:
        return
    for item in DEFAULT_SEED_ITEMS:
        await db.execute(
            text(
                """
                INSERT INTO sys_platform_roadmap_items (
                    id, code, title, layer, category, track, status, priority,
                    maturity_score, progress_pct, can_parallel, depends_on_json,
                    owner_dept, leadership_support_need, route_path, notes, updated_by
                ) VALUES (
                    :id, :code, :title, :layer, :category, :track, :status, :priority,
                    :maturity_score, :progress_pct, :can_parallel, :depends_on_json,
                    :owner_dept, :leadership_support_need, :route_path, :notes, 'system_seed'
                )
                ON CONFLICT (code) DO NOTHING
                """
            ),
            {
                "id": uuid.uuid4().hex,
                "code": item["code"],
                "title": item["title"],
                "layer": item["layer"],
                "category": item["category"],
                "track": item["track"],
                "status": item["status"],
                "priority": item["priority"],
                "maturity_score": item["maturity_score"],
                "progress_pct": item["progress_pct"],
                "can_parallel": item["can_parallel"],
                "depends_on_json": json.dumps(item["depends_on"], ensure_ascii=False),
                "owner_dept": item["owner_dept"],
                "leadership_support_need": item["leadership_support_need"],
                "route_path": item["route_path"],
                "notes": item["notes"],
            },
        )
    await db.commit()


def _row_to_dict(row: Any, status_by_code: dict[str, str]) -> dict[str, Any]:
    deps = _parse_json_list(row.depends_on_json)
    unmet_deps = [c for c in deps if status_by_code.get(c) != "live"]
    is_ready_parallel = (
        row.status in ("planned", "in_progress")
        and (bool(row.can_parallel) or len(unmet_deps) == 0)
        and len(unmet_deps) == 0
    )
    return {
        "id": row.id,
        "code": row.code,
        "title": row.title,
        "layer": row.layer,
        "category": row.category,
        "track": row.track,
        "status": row.status,
        "priority": row.priority,
        "maturity_score": int(row.maturity_score),
        "progress_pct": int(row.progress_pct),
        "can_parallel": bool(row.can_parallel),
        "depends_on": deps,
        "unmet_depends_on": unmet_deps,
        "is_ready_parallel": is_ready_parallel,
        "owner_dept": row.owner_dept,
        "leadership_support_need": row.leadership_support_need,
        "route_path": row.route_path,
        "notes": row.notes,
        "updated_by": row.updated_by,
        "created_at": row.created_at.isoformat() if row.created_at else None,
        "updated_at": row.updated_at.isoformat() if row.updated_at else None,
    }


async def list_roadmap_items(db: AsyncSession) -> dict[str, Any]:
    await ensure_seeded(db)
    rows = (
        await db.execute(
            text(
                """
                SELECT id, code, title, layer, category, track, status, priority,
                       maturity_score, progress_pct, can_parallel, depends_on_json,
                       owner_dept, leadership_support_need, route_path, notes,
                       updated_by, created_at, updated_at
                FROM sys_platform_roadmap_items
                ORDER BY layer ASC, priority ASC, code ASC
                """
            )
        )
    ).all()
    status_by_code = {r.code: r.status for r in rows}
    items = [_row_to_dict(r, status_by_code) for r in rows]

    total = len(items)
    by_category = {"build": 0, "external": 0, "integrate": 0}
    by_status = {"live": 0, "in_progress": 0, "planned": 0, "blocked": 0, "paused": 0}
    ready_parallel_count = 0
    dep_waiting_count = 0
    maturity_sum = 0
    progress_sum = 0

    for it in items:
        by_category[it["category"]] = by_category.get(it["category"], 0) + 1
        by_status[it["status"]] = by_status.get(it["status"], 0) + 1
        maturity_sum += it["maturity_score"]
        progress_sum += it["progress_pct"]
        if it["status"] in ("planned", "in_progress"):
            if it["unmet_depends_on"]:
                dep_waiting_count += 1
            elif it["can_parallel"] or len(it["depends_on"]) == 0:
                ready_parallel_count += 1

    return {
        "items": items,
        "summary": {
            "total": total,
            "by_category": by_category,
            "by_status": by_status,
            "avg_maturity": round(maturity_sum / total, 2) if total else 0.0,
            "avg_progress_pct": round(progress_sum / total, 1) if total else 0.0,
            "ready_parallel_count": ready_parallel_count,
            "dep_waiting_count": dep_waiting_count,
        },
    }


async def create_roadmap_item(
    db: AsyncSession,
    payload: dict[str, Any],
    operator: str,
) -> dict[str, Any]:
    await ensure_seeded(db)
    code = str(payload["code"]).strip().upper()
    exists = (
        await db.execute(
            text("SELECT 1 FROM sys_platform_roadmap_items WHERE code = :code"),
            {"code": code},
        )
    ).scalar()
    if exists:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail=f"编号 {code} 已存在，请更换其他编号。",
        )
    new_id = uuid.uuid4().hex
    deps = [str(c).strip().upper() for c in (payload.get("depends_on") or []) if str(c).strip()]
    await db.execute(
        text(
            """
            INSERT INTO sys_platform_roadmap_items (
                id, code, title, layer, category, track, status, priority,
                maturity_score, progress_pct, can_parallel, depends_on_json,
                owner_dept, leadership_support_need, route_path, notes, updated_by
            ) VALUES (
                :id, :code, :title, :layer, :category, :track, :status, :priority,
                :maturity_score, :progress_pct, :can_parallel, :depends_on_json,
                :owner_dept, :leadership_support_need, :route_path, :notes, :updated_by
            )
            """
        ),
        {
            "id": new_id,
            "code": code,
            "title": str(payload["title"]).strip(),
            "layer": payload.get("layer", "L4_APP"),
            "category": payload.get("category", "build"),
            "track": payload.get("track", "system"),
            "status": payload.get("status", "planned"),
            "priority": payload.get("priority", "P1"),
            "maturity_score": max(0, min(5, int(payload.get("maturity_score", 0)))),
            "progress_pct": max(0, min(100, int(payload.get("progress_pct", 0)))),
            "can_parallel": bool(payload.get("can_parallel", False)),
            "depends_on_json": json.dumps(deps, ensure_ascii=False),
            "owner_dept": str(payload.get("owner_dept") or "数字化部 / IT").strip(),
            "leadership_support_need": str(payload.get("leadership_support_need") or "").strip(),
            "route_path": (str(payload.get("route_path") or "").strip() or None),
            "notes": str(payload.get("notes") or "").strip(),
            "updated_by": operator,
        },
    )
    await db.commit()
    res = await list_roadmap_items(db)
    for it in res["items"]:
        if it["id"] == new_id:
            return it
    raise HTTPException(status_code=500, detail="创建后未读取到记录")


async def update_roadmap_item(
    db: AsyncSession,
    item_id: str,
    payload: dict[str, Any],
    operator: str,
) -> dict[str, Any]:
    await ensure_seeded(db)
    existing = (
        await db.execute(
            text("SELECT id FROM sys_platform_roadmap_items WHERE id = :id"),
            {"id": item_id},
        )
    ).scalar()
    if not existing:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="规划项不存在")

    allowed_fields = {
        "title",
        "layer",
        "category",
        "track",
        "status",
        "priority",
        "maturity_score",
        "progress_pct",
        "can_parallel",
        "owner_dept",
        "leadership_support_need",
        "route_path",
        "notes",
    }
    sets: list[str] = ["updated_by = :updated_by", "updated_at = NOW()"]
    params: dict[str, Any] = {"id": item_id, "updated_by": operator}

    for k, v in payload.items():
        if k == "depends_on" and v is not None:
            deps = [str(c).strip().upper() for c in v if str(c).strip()]
            sets.append("depends_on_json = :depends_on_json")
            params["depends_on_json"] = json.dumps(deps, ensure_ascii=False)
        elif k in allowed_fields and v is not None:
            if k == "maturity_score":
                v = max(0, min(5, int(v)))
            elif k == "progress_pct":
                v = max(0, min(100, int(v)))
            sets.append(f"{k} = :{k}")
            params[k] = v

    await db.execute(
        text(f"UPDATE sys_platform_roadmap_items SET {', '.join(sets)} WHERE id = :id"),
        params,
    )
    await db.commit()
    res = await list_roadmap_items(db)
    for it in res["items"]:
        if it["id"] == item_id:
            return it
    raise HTTPException(status_code=404, detail="更新后未找到记录")


async def delete_roadmap_item(db: AsyncSession, item_id: str) -> dict[str, Any]:
    res = await db.execute(
        text("DELETE FROM sys_platform_roadmap_items WHERE id = :id"),
        {"id": item_id},
    )
    await db.commit()
    if res.rowcount == 0:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="规划项不存在")
    return {"deleted": True, "id": item_id}
