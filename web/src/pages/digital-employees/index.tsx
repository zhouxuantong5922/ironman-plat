import {
  ArrowRight,
  Bot,
  Building2,
  CheckCircle2,
  Database,
  Layers,
  MessageSquarePlus,
  Sparkles,
  Workflow,
} from "lucide-react";
import { useMemo, useState } from "react";
import { useNavigate } from "react-router";

type CapabilityLevel = "L1" | "L2" | "L3" | "L4";

interface DigitalEmployeeProfile {
  readonly id: string;
  readonly code: string;
  readonly name: string;
  readonly department: string;
  readonly reportTo: string;
  readonly currentLevel: CapabilityLevel;
  readonly targetLevel: CapabilityLevel;
  readonly dataMaterials: readonly string[];
  readonly workflowTouchpoints: readonly string[];
  readonly liveCapabilities: readonly string[];
  readonly backlogItems: readonly string[];
  readonly relatedRoute: string;
  readonly relatedRouteLabel: string;
}

const LEVEL_META: Record<
  CapabilityLevel,
  { label: string; desc: string; badgeClass: string }
> = {
  L1: {
    label: "L1 知识检索",
    desc: "基于部门文档/台账精准问答，不改业务数据",
    badgeClass: "bg-slate-100 text-slate-700 border-slate-200",
  },
  L2: {
    label: "L2 草稿生成",
    desc: "自动起草催收函、标书偏离表、周报，人工复核发出",
    badgeClass: "bg-blue-50 text-blue-700 border-blue-200",
  },
  L3: {
    label: "L3 异常预警防呆",
    desc: "持续巡检镜像数据，触发风险预警与门禁拦截",
    badgeClass: "bg-amber-50 text-amber-800 border-amber-200",
  },
  L4: {
    label: "L4 跨系统半自动执行",
    desc: "经审批后自动回写 ERP / 派发钉钉整改闭环",
    badgeClass: "bg-emerald-50 text-emerald-700 border-emerald-200",
  },
};

const DIGITAL_EMPLOYEES: readonly DigitalEmployeeProfile[] = [
  {
    id: "de_sales_bid",
    code: "DE-MKT-01",
    name: "售前标书与回款专员",
    department: "营销中心",
    reportTo: "营销中心负责人",
    currentLevel: "L2",
    targetLevel: "L3",
    dataMaterials: [
      "历史中标标书与技术方案库 (WeKnora)",
      "YS 销售订单与合同明细镜像",
      "应收账龄表与客户回款记录",
    ],
    workflowTouchpoints: [
      "投标前：自动初筛招标文件技术偏离项与资质红线",
      "回款前 7 天：按账龄自动生成钉钉催收跟单草稿供业务员确认",
    ],
    liveCapabilities: ["应收催收与跟单草稿联动", "销售回款风险看板"],
    backlogItems: [
      "标书技术偏离表自动比对助手",
      "气灭/储能消防成套配置快速报价清单",
      "钉钉应收催收一键审批发送卡",
    ],
    relatedRoute: "/sales/bidding-quote",
    relatedRouteLabel: "标书偏离与成套报价",
  },
  {
    id: "de_eng_bom",
    code: "DE-ENG-01",
    name: "BOM 审查与文控助理",
    department: "工程技术中心",
    reportTo: "工程技术中心总监",
    currentLevel: "L3",
    targetLevel: "L4",
    dataMaterials: [
      "NAS 七级受控图纸与技术规格书",
      "YS 物料主数据与多级 BOM 清单",
      "历史 ECN 工程变更记录与 3C 规范库",
    ],
    workflowTouchpoints: [
      "新 BOM 下发前：自动拦截编码缺失、规格冲突与异常用量",
      "ECN 变更提交时：拆解受影响的在途采购单与车间在制工单",
    ],
    liveCapabilities: ["MRP / BOM 数据校验防呆门禁"],
    backlogItems: [
      "ECN 变更影响面自动评估报告",
      "BOM 变更后 5 分钟内钉钉定向通知采购与计划",
      "图纸水印归档与版本冲突自动检查",
    ],
    relatedRoute: "/engineering/bom-ecn",
    relatedRouteLabel: "工程 BOM 审校与 ECN",
  },
  {
    id: "de_eng_selection",
    code: "DE-ENG-02",
    name: "技术方案与规范审查专员",
    department: "工程技术中心·虚拟规范组",
    reportTo: "工程技术中心负责人",
    currentLevel: "L3",
    targetLevel: "L4",
    dataMaterials: [
      "五大类商机技术评审立项单（几何/合规/业主/物料/质量）",
      "GB 50370 / NFPA 2001 合规门禁与五维打分权重库",
      "PG16 用友物料档案与实时现存量只读镜像",
    ],
    workflowTouchpoints: [
      "立项评审前：自动拦截缺失必填参数并置为 BLOCKED_MISSING",
      "选型计算时：执行确定性灭火剂计算 + 0/1 硬门禁 + 100 分五维打分",
    ],
    liveCapabilities: ["商机技术立项缺项拦截", "确定性双层智能选型引擎", "L2 虚拟规范中枢"],
    backlogItems: [
      "历史中标方案相似度检索与参数推荐",
      "多集装箱并柜水力计算书自动导出 PDF",
    ],
    relatedRoute: "/engineering/selection-poc",
    relatedRouteLabel: "技术方案选型与规范中枢",
  },
  {
    id: "de_eng_sop_itp",
    code: "DE-ENG-03",
    name: "工艺 SOP 与调试 ITP 编排助理",
    department: "工程技术中心·工艺/验证/调试组",
    reportTo: "工程技术中心总监",
    currentLevel: "L2",
    targetLevel: "L4",
    dataMaterials: [
      "人工锁定的工程选型快照与配套 BOM 明细",
      "霍尼韦尔/西门子控制器、探测器与手报积木式 ITP 条目库",
      "成套消防装配工艺标准 SOP 模板",
    ],
    workflowTouchpoints: [
      "选型锁定后：自动拼装成套装配 SOP 与带 W/H 点的调试 ITP 清单",
      "出厂前：一键导出 FAT/SAT 检查表交付车间与现场调试组",
    ],
    liveCapabilities: ["积木式 SOP/ITP 自动编排", "W/H 见证停工点标注与 CSV 导出"],
    backlogItems: [
      "现场移动端扫码打勾与照片留痕回传",
      "调试不合格项自动回流工程错题本",
    ],
    relatedRoute: "/engineering/sop-itp",
    relatedRouteLabel: "工艺交底(SOP)与调试(ITP)",
  },
  {
    id: "de_pur_mrp",
    code: "DE-PUR-01",
    name: "MRP 齐套与比价专员",
    department: "采购部",
    reportTo: "采购部经理",
    currentLevel: "L3",
    targetLevel: "L4",
    dataMaterials: [
      "YS 采购订单与历史成交价曲线",
      "MRP 算需结果与库存/在途明细",
      "供应商交期履约与质检合格率记录",
    ],
    workflowTouchpoints: [
      "每日晨间：自动巡检重点项目缺料清单与长交期物料风险",
      "采购下单前：对比历史最低价，识别异常涨幅与潜在呆滞料",
    ],
    liveCapabilities: ["MRP 算需与齐套看板", "采购毛利与成本偏差监控"],
    backlogItems: [
      "供应商交期临近自动催办钉钉卡片",
      "缺料件合规替代料自动推荐引擎",
      "呆滞料跨项目优先消化建议",
    ],
    relatedRoute: "/purchase/mrp",
    relatedRouteLabel: "MRP 算需与齐套看板",
  },
  {
    id: "de_mfg_qa",
    code: "DE-MFG-01",
    name: "质量合规与资料包专员",
    department: "质量管理部",
    reportTo: "质量管理部经理",
    currentLevel: "L1",
    targetLevel: "L3",
    dataMaterials: [
      "3C 强制认证证书与型式检验报告库",
      "特种设备/压力容器资质效期台账",
      "车间装配报工与出厂检验记录",
    ],
    workflowTouchpoints: [
      "证书到期前 60 天：自动发起续证预警并跟踪进度",
      "设备出货前：按项目发货清单自动核对「一机一档」随行资料缺页",
    ],
    liveCapabilities: ["基础质量与合规台账规划"],
    backlogItems: [
      "3C / 型检报告效期自动预警看板",
      "项目出厂随行资料包一键校验与打包",
      "高频质检缺陷原因自动聚类分析",
    ],
    relatedRoute: "/mfg/cert-dossier",
    relatedRouteLabel: "3C 认证与出厂资料包",
  },
  {
    id: "de_prj_site",
    code: "DE-PRJ-01",
    name: "现场验收与交付督办员",
    department: "现场项目部",
    reportTo: "项目交付负责人",
    currentLevel: "L1",
    targetLevel: "L3",
    dataMaterials: [
      "项目里程碑与发货清单",
      "3D 装配 SOP 与现场调试检查表",
      "现场整改照片与签证增补单记录",
    ],
    workflowTouchpoints: [
      "现场施工期：将钉钉群里的现场异常拍照自动归档并派单至责任人",
      "消防验收前：按验收条款逐项核销整改闭环，防止漏项返工",
    ],
    liveCapabilities: ["全员痛点拍照快速提报"],
    backlogItems: [
      "消防验收整改拍照打卡与复验销项闭环",
      "现场签证/增补项金额归集与结算联动",
      "现场调试常见故障 WeKnora 问答助手",
    ],
    relatedRoute: "/project/acceptance-rectify",
    relatedRouteLabel: "现场签证与验收闭环",
  },
  {
    id: "de_fin_ops",
    code: "DE-FIN-01",
    name: "业财对账与需求分拣员",
    department: "财务与数字化部",
    reportTo: "财务总监 / 数字化负责人",
    currentLevel: "L2",
    targetLevel: "L3",
    dataMaterials: [
      "核心指标唯一口径字典",
      "应收/应付/成本毛利镜像流水",
      "全员需求与痛点收集池 (sys_requirement_intakes)",
    ],
    workflowTouchpoints: [
      "月度结账前：自动巡检业财口径差异与异常单据",
      "全员提报后：自动对新需求按部门/类型打标、归类相似痛点并推荐落地模块",
    ],
    liveCapabilities: ["综合经营分析与业财对账", "全员需求与痛点台账"],
    backlogItems: [
      "全员痛点 AI 自动聚类与重复需求合并",
      "千万级大单 90 天现金流滚动预警推送",
      "月度数字员工投入产出 (ROI) 统计简报",
    ],
    relatedRoute: "/requirements",
    relatedRouteLabel: "全员需求与痛点收集",
  },
];

export default function DigitalEmployeesOrgPage() {
  const navigate = useNavigate();
  const [selectedDept, setSelectedDept] = useState<string>("ALL");
  const [selectedLevel, setSelectedLevel] = useState<string>("ALL");

  const departments = useMemo(
    () => Array.from(new Set(DIGITAL_EMPLOYEES.map((d) => d.department))),
    [],
  );

  const filtered = useMemo(
    () =>
      DIGITAL_EMPLOYEES.filter((emp) => {
        if (selectedDept !== "ALL" && emp.department !== selectedDept) return false;
        if (selectedLevel !== "ALL" && emp.currentLevel !== selectedLevel) return false;
        return true;
      }),
    [selectedDept, selectedLevel],
  );

  return (
    <div className="flex flex-col gap-4">
      <div className="rounded-2xl border border-blue-200/80 bg-gradient-to-r from-blue-50 via-white to-indigo-50/60 p-5 dark:border-blue-900/50 dark:from-blue-950/30 dark:via-card dark:to-indigo-950/20">
        <div className="flex flex-wrap items-start justify-between gap-3">
          <div>
            <div className="inline-flex items-center gap-1.5 rounded-full border border-blue-200 bg-white px-2.5 py-0.5 text-xs font-semibold text-blue-700">
              <Bot className="size-3.5" />
              <span>组织架构正式成员 · Digital Workforce</span>
            </div>
            <h1 className="mt-2 text-lg font-bold text-slate-900 dark:text-foreground">
              数字员工花名册与岗位能力演进矩阵
            </h1>
            <p className="mt-1 max-w-3xl text-xs leading-relaxed text-slate-600 dark:text-muted-foreground">
              数字员工不是孤立的聊天工具，而是归属各一级部门的正式成员：以本部门业务数据与知识库作为“入职材料”，
              仅切入分析明确的高频工作环节，并沿 <strong>L1 知识检索 → L2 草稿生成 → L3 异常预警防呆 → L4 跨系统半自动执行</strong> 逐级放权。
            </p>
          </div>
          <button
            type="button"
            onClick={() => navigate("/requirements?mode=submit")}
            className="inline-flex items-center gap-1.5 rounded-lg bg-blue-600 px-3.5 py-2 text-xs font-semibold text-white shadow-xs transition hover:bg-blue-700"
          >
            <MessageSquarePlus className="size-4" />
            <span>提报数字员工新能力需求</span>
          </button>
        </div>

        <div className="mt-4 grid grid-cols-1 gap-2 sm:grid-cols-2 lg:grid-cols-4">
          {(Object.keys(LEVEL_META) as CapabilityLevel[]).map((lv) => (
            <div
              key={lv}
              className="rounded-xl border border-slate-200/80 bg-white/90 px-3 py-2 text-xs dark:border-border dark:bg-card"
            >
              <span
                className={`inline-block rounded-md border px-2 py-0.5 text-[11px] font-bold ${LEVEL_META[lv].badgeClass}`}
              >
                {LEVEL_META[lv].label}
              </span>
              <p className="mt-1 text-[11px] text-slate-500 dark:text-muted-foreground">
                {LEVEL_META[lv].desc}
              </p>
            </div>
          ))}
        </div>
      </div>

      <div className="flex flex-wrap items-center justify-between gap-2 rounded-xl border border-slate-200 bg-white px-4 py-2.5 text-xs dark:border-border dark:bg-card">
        <div className="flex flex-wrap items-center gap-1.5">
          <span className="font-semibold text-slate-600">按归属部门：</span>
          <button
            type="button"
            onClick={() => setSelectedDept("ALL")}
            className={`rounded-lg px-2.5 py-1 font-medium transition ${
              selectedDept === "ALL"
                ? "bg-blue-600 text-white"
                : "bg-slate-100 text-slate-600 hover:bg-slate-200"
            }`}
          >
            全部部门 ({DIGITAL_EMPLOYEES.length})
          </button>
          {departments.map((dept) => (
            <button
              key={dept}
              type="button"
              onClick={() => setSelectedDept(dept)}
              className={`rounded-lg px-2.5 py-1 font-medium transition ${
                selectedDept === dept
                  ? "bg-blue-600 text-white"
                  : "bg-slate-100 text-slate-600 hover:bg-slate-200"
              }`}
            >
              {dept}
            </button>
          ))}
        </div>

        <div className="flex items-center gap-1.5">
          <span className="font-semibold text-slate-600">当前能力阶段：</span>
          <select
            value={selectedLevel}
            onChange={(e) => setSelectedLevel(e.target.value)}
            className="rounded-lg border border-slate-200 px-2 py-1 text-xs dark:border-border dark:bg-background"
          >
            <option value="ALL">全部等级</option>
            <option value="L1">L1 知识检索</option>
            <option value="L2">L2 草稿生成</option>
            <option value="L3">L3 异常预警防呆</option>
            <option value="L4">L4 跨系统半自动执行</option>
          </select>
        </div>
      </div>

      <div className="grid grid-cols-1 gap-4 xl:grid-cols-2">
        {filtered.map((emp) => (
          <div
            key={emp.id}
            className="flex flex-col rounded-2xl border border-slate-200 bg-white p-4 shadow-2xs transition hover:border-blue-300 dark:border-border dark:bg-card"
          >
            <div className="flex flex-wrap items-start justify-between gap-2 border-b border-slate-100 pb-3 dark:border-border">
              <div>
                <div className="flex items-center gap-2">
                  <span className="rounded bg-slate-100 px-1.5 py-0.5 font-mono text-[11px] font-semibold text-slate-600">
                    {emp.code}
                  </span>
                  <h2 className="text-sm font-bold text-slate-900 dark:text-foreground">
                    {emp.name}
                  </h2>
                </div>
                <div className="mt-1 flex flex-wrap items-center gap-3 text-[11px] text-slate-500">
                  <span className="inline-flex items-center gap-1">
                    <Building2 className="size-3.5 text-blue-600" />
                    归属：{emp.department}
                  </span>
                  <span>汇报对象：{emp.reportTo}</span>
                </div>
              </div>
              <div className="flex items-center gap-1.5 text-[11px]">
                <span
                  className={`rounded-md border px-2 py-0.5 font-bold ${LEVEL_META[emp.currentLevel].badgeClass}`}
                >
                  当前 {emp.currentLevel}
                </span>
                <ArrowRight className="size-3 text-slate-400" />
                <span
                  className={`rounded-md border px-2 py-0.5 font-semibold ${LEVEL_META[emp.targetLevel].badgeClass}`}
                >
                  目标 {emp.targetLevel}
                </span>
              </div>
            </div>

            <div className="mt-3 grid grid-cols-1 gap-3 text-xs md:grid-cols-2">
              <div className="rounded-xl bg-slate-50/80 p-3 dark:bg-muted/30">
                <div className="mb-1.5 flex items-center gap-1.5 font-semibold text-slate-800 dark:text-foreground">
                  <Database className="size-3.5 text-blue-600" />
                  <span>喂入的部门数据材料</span>
                </div>
                <ul className="space-y-1 text-[11px] text-slate-600 dark:text-muted-foreground">
                  {emp.dataMaterials.map((m) => (
                    <li key={m} className="flex items-start gap-1.5">
                      <span className="mt-1 size-1 shrink-0 rounded-full bg-blue-500" />
                      <span>{m}</span>
                    </li>
                  ))}
                </ul>
              </div>

              <div className="rounded-xl bg-amber-50/50 p-3 dark:bg-amber-950/20">
                <div className="mb-1.5 flex items-center gap-1.5 font-semibold text-slate-800 dark:text-foreground">
                  <Workflow className="size-3.5 text-amber-600" />
                  <span>明确参与的工作环节</span>
                </div>
                <ul className="space-y-1 text-[11px] text-slate-600 dark:text-muted-foreground">
                  {emp.workflowTouchpoints.map((w) => (
                    <li key={w} className="flex items-start gap-1.5">
                      <span className="mt-1 size-1 shrink-0 rounded-full bg-amber-500" />
                      <span>{w}</span>
                    </li>
                  ))}
                </ul>
              </div>
            </div>

            <div className="mt-3 grid grid-cols-1 gap-3 text-xs md:grid-cols-2">
              <div>
                <div className="mb-1 flex items-center gap-1 font-semibold text-emerald-700">
                  <CheckCircle2 className="size-3.5" />
                  <span>已具备底座能力</span>
                </div>
                <div className="flex flex-wrap gap-1.5">
                  {emp.liveCapabilities.map((c) => (
                    <span
                      key={c}
                      className="rounded-md border border-emerald-200 bg-emerald-50 px-2 py-0.5 text-[11px] text-emerald-800"
                    >
                      {c}
                    </span>
                  ))}
                </div>
              </div>

              <div>
                <div className="mb-1 flex items-center gap-1 font-semibold text-indigo-700">
                  <Layers className="size-3.5" />
                  <span>待开发能力清单 (Backlog)</span>
                </div>
                <ul className="space-y-1 text-[11px] text-slate-600 dark:text-muted-foreground">
                  {emp.backlogItems.map((b) => (
                    <li key={b} className="flex items-start gap-1.5">
                      <Sparkles className="mt-0.5 size-3 shrink-0 text-indigo-500" />
                      <span>{b}</span>
                    </li>
                  ))}
                </ul>
              </div>
            </div>

            <div className="mt-4 flex items-center justify-between border-t border-slate-100 pt-2.5 text-xs dark:border-border">
              <button
                type="button"
                onClick={() => navigate(emp.relatedRoute)}
                className="inline-flex items-center gap-1 font-medium text-slate-700 hover:text-blue-600"
              >
                <span>对应业务入口：{emp.relatedRouteLabel}</span>
                <ArrowRight className="size-3.5" />
              </button>
              <button
                type="button"
                onClick={() =>
                  navigate(
                    `/requirements?mode=submit&dept=${encodeURIComponent(emp.department)}`,
                  )
                }
                className="inline-flex items-center gap-1 rounded-md border border-blue-200 bg-blue-50 px-2.5 py-1 text-[11px] font-semibold text-blue-700 hover:bg-blue-100"
              >
                <MessageSquarePlus className="size-3" />
                <span>补充该岗位待开发能力</span>
              </button>
            </div>
          </div>
        ))}
      </div>
    </div>
  );
}
