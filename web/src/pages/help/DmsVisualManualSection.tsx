import {
  Archive,
  ArrowRight,
  Ban,
  BellRing,
  BookOpen,
  Bot,
  CheckCircle2,
  ClipboardCheck,
  CopyPlus,
  Cpu,
  FileCode2,
  FilePlus2,
  FolderKanban,
  FolderLock,
  HardDrive,
  Hash,
  Layers,
  Lock,
  RefreshCw,
  Send,
  Share2,
  ShieldAlert,
  ShieldCheck,
  Sparkles,
  User,
  UserCheck,
  UserCog,
  Users,
} from "lucide-react";
import { useState } from "react";
import { useNavigate } from "react-router";

type FlowFilter = "all" | "employee" | "governance";

interface WorkflowStepVisual {
  readonly step: number;
  readonly actor: string;
  readonly actorTone: string;
  readonly title: string;
  readonly detail: string;
}

interface WorkflowManualItem {
  readonly id: string;
  readonly code: string;
  readonly group: "employee" | "governance";
  readonly groupLabel: string;
  readonly title: string;
  readonly subtitle: string;
  readonly meaning: string;
  readonly triggerEntry: string;
  readonly redline: string;
  readonly toneBorder: string;
  readonly toneBadge: string;
  readonly steps: readonly WorkflowStepVisual[];
}

const ARCHITECTURE_NODES = [
  {
    step: "01",
    title: "个人终端 / Synology Drive",
    subtitle: "零流量直传内网 NAS",
    desc: "员工通过 Synology Drive 同步或浏览器将文件放进自己的 home/Backup/<本人目录>，大体积 CAD/PDF/视频完全走企业局域网直传群晖，不占用平台服务器带宽。",
    badge: "员工在电脑 / 群晖",
    tone: "border-amber-200 bg-amber-50/70 text-amber-900",
    icon: HardDrive,
  },
  {
    step: "02",
    title: "平台智能安检与自动编码",
    subtitle: "512B 绿盾检测 + 目录联动编解码",
    desc: "在铁人平台选定目标受控区与待发文件，系统实时读取前 512 字节拦截未解密的绿盾密文，并按目标文件夹自动生成标准编码（可逐份微调，永不覆盖原稿）。",
    badge: "平台控制面",
    tone: "border-sky-200 bg-sky-50/70 text-sky-900",
    icon: ShieldCheck,
  },
  {
    step: "03",
    title: "权责到人审批 & 钉钉通知",
    subtitle: "日常文控直审 · 作废主管必审",
    desc: "提交后仅向被指派人推送钉钉个人工作通知卡片（不炸群）。选错人或管理员代审均走「明确转委派」留痕，退回自动通知发起人，待审支持一键撤回。",
    badge: "主管 / 归口文控",
    tone: "border-violet-200 bg-violet-50/70 text-violet-900",
    icon: BellRing,
  },
  {
    step: "04",
    title: "群晖内部原子移交与封存",
    subtitle: "只移不删 · 唯一有效版",
    desc: "核验通过后由平台调用群晖内部 API 毫秒级 Copy/Move 上架至 6 大正式受控区；升版旧版与作废文件自动归档至历史冷库，代码层彻底禁用 Delete 接口。",
    badge: "群晖 NAS 自动执行",
    tone: "border-emerald-200 bg-emerald-50/70 text-emerald-900",
    icon: FolderLock,
  },
] as const;

const CONTROLLED_ZONES = [
  {
    code: "PUB",
    name: "PUB_公司制度与公共区",
    formula: "TR-PUB-{分类码}-{YYYYMM}-{NNN}",
    example: "TR-PUB-ZD-202612-001",
    scope: "公司级制度、人事行政公告、通用模板、培训资料与全员公共资料（群晖新增二级目录自动同步）。",
    tag: "全员可读",
    tone: "border-blue-200 bg-blue-50/40",
  },
  {
    code: "DEPT",
    name: "DEPT_部门受控区",
    formula: "TR-DEPT-{部门码}-{YYYYMM}-{NNN}",
    example: "TR-DEPT-IT-202612-001",
    scope: "各一级部门内部受控作业指导书、部门规范、工艺台账与专业文件。",
    tag: "按部门归口",
    tone: "border-cyan-200 bg-cyan-50/40",
  },
  {
    code: "PROJ",
    name: "PROJ_项目交付主库",
    formula: "{项目号}-{PDF|CAD|BOM|CON|QA}-{NNN}",
    example: "IMA202601-PDF-001 / IMA202601-CAD-001",
    scope: "五大标准子目录：商务与合同(CON)、工程源图_CAD与SW(CAD)、正式发布图纸_PDF(PDF)、BOM与采购清单(BOM)、质量与现场交付(QA)。",
    tag: "项目完备性巡检",
    tone: "border-indigo-200 bg-indigo-50/40",
  },
  {
    code: "LIB",
    name: "LIB_研发标准件与通用库",
    formula: "TR-LIB-{分类码}-{NNN}",
    example: "TR-LIB-STD-001",
    scope: "通用标准件、型谱资料、研发复用模块与消防成套典型设计方案。",
    tag: "研发复用",
    tone: "border-teal-200 bg-teal-50/40",
  },
  {
    code: "SUB",
    name: "SUB_摩世勒独立区",
    formula: "MSL-{部门码}-{YYYYMM}-{NNN}",
    example: "MSL-ENG-202612-001",
    scope: "摩世勒子公司独立受控文档区，拥有独立的待审箱与历史冷库物理隔离。",
    tag: "子公司隔离",
    tone: "border-purple-200 bg-purple-50/40",
  },
  {
    code: "AI",
    name: "AI_知识语料库",
    formula: "TR-AI-{分类码}-{YYYYMM}-{NNN}",
    example: "TR-AI-KB-202612-001",
    scope: "经脱敏确认与文控核验的纯文本/手册/FAQ 副本，专供 WeKnora AI 知识库只读摄取。",
    tag: "AI 知识源",
    tone: "border-emerald-200 bg-emerald-50/40",
  },
] as const;

const WORKFLOW_MANUALS: readonly WorkflowManualItem[] = [
  {
    id: "wf-publish",
    code: "流程 01",
    group: "employee",
    groupLabel: "普通员工发起",
    title: "发新文件（首次发布上架）",
    subtitle: "含公司制度、部门文档、项目 PDF 图纸及工程原图 CAD 评审归档",
    meaning:
      "将个人电脑或群晖 home 中已定稿的新文件，按统一编码规范正式上架到公司 6 大受控区，成为全公司公认的「唯一有效版本 V1.0」。",
    triggerEntry: "文控页顶部点「发起 NAS 移交 / 审批」，或点击指引区「发新文件」任意 1 个流程框格。",
    redline: "提交前自动执行 512B 绿盾加密检测，密文直接拦截；home 原始文件永久保留不被覆盖或删除。",
    toneBorder: "border-blue-200",
    toneBadge: "bg-blue-600 text-white",
    steps: [
      {
        step: 1,
        actor: "你在电脑 / 群晖",
        actorTone: "bg-amber-100 text-amber-800",
        title: "先放进 home/Backup",
        detail: "通过 Synology Drive 自动备份或群晖网页放入自己的 home/Backup/<个人目录>，并确认已用绿盾解密为明文。",
      },
      {
        step: 2,
        actor: "你在平台选稿",
        actorTone: "bg-sky-100 text-sky-800",
        title: "选目标受控区与文件",
        detail: "先选目标区与子目录（如项目「正式发布图纸_PDF」或「工程源图_CAD与SW」），再勾选 1 个或多个待发文件。",
      },
      {
        step: 3,
        actor: "平台自动防呆",
        actorTone: "bg-sky-100 text-sky-800",
        title: "加密安检 + 自动编码",
        detail: "系统按目录规则自动生成编码（可逐份修改），同时完成 512B 绿盾检测；选择归口文控后提交（批量合并发 1 条钉钉通知）。",
      },
      {
        step: 4,
        actor: "文控核验 → NAS",
        actorTone: "bg-emerald-100 text-emerald-800",
        title: "核验通过自动上架",
        detail: "默认免主管审、归口文控直审；核验通过后 NAS 毫秒级将规范副本移入正式区并生成 V1.0 台账。",
      },
    ],
  },
  {
    id: "wf-upgrade",
    code: "流程 02",
    group: "employee",
    groupLabel: "普通员工发起",
    title: "修改正式文件（检出升版修订）",
    subtitle: "正式区已有文件需要修正错误（小修订 V1.1）或重大变更（大改版 V2.0）",
    meaning:
      "杜绝直接覆盖正式区文件导致版本混乱。通过「检出副本到个人 home → 改完回传 → 旧版自动入冷库」保证任何时刻正式区只有唯一最新版。",
    triggerEntry: "在正式文档行点「检出升版」，或点击指引区「修改正式文件」任意框格（无草稿时弹窗内可直接搜文档一键检出）。",
    redline: "检出后正式区旧版保持只读不动；修订必须基于系统拷出的这份草稿改完回传，审批通过后旧版自动移入 ARC 历史冷库。",
    toneBorder: "border-indigo-200",
    toneBadge: "bg-indigo-600 text-white",
    steps: [
      {
        step: 1,
        actor: "你在平台检出",
        actorTone: "bg-sky-100 text-sky-800",
        title: "一键检出修订草稿",
        detail: "选中正式文档点「小修订 +0.1」或「大改版 +1.0」，NAS 自动复制一份带新版本号的草稿到你的 home。",
      },
      {
        step: 2,
        actor: "你在群晖改稿",
        actorTone: "bg-amber-100 text-amber-800",
        title: "原地修改修订草稿",
        detail: "在群晖 home 或 Drive 同步目录直接编辑这份草稿，务必保存为明文（如遇绿盾加密需先申请解密）。",
      },
      {
        step: 3,
        actor: "你在平台传递",
        actorTone: "bg-sky-100 text-sky-800",
        title: "填写修订说明并送审",
        detail: "点「传递送审」，说明本次改了什么、选定归口文控（自动过绿盾 512B 安检），提交至待审箱。",
      },
      {
        step: 4,
        actor: "文控核验 → NAS",
        actorTone: "bg-emerald-100 text-emerald-800",
        title: "新版上架 · 旧版入冷库",
        detail: "文控核验通过后，NAS 自动把旧版移入 ARC_历史归档冷库封存，同时把新版上架正式区并连成版本链。",
      },
    ],
  },
  {
    id: "wf-recode",
    code: "流程 03",
    group: "employee",
    groupLabel: "普通员工发起",
    title: "改编码 / 另存新份（零覆盖重编码）",
    subtitle: "修正历史编号、复用模板换新号上架，或在 home 提前另存标准编码副本",
    meaning:
      "当文件需要更换编号、调整归属目录，或用户想先在个人区按标准命名生成一份新文件时使用，严格保证原文件与原正式台账均不受损。",
    triggerEntry: "点击指引区「改编码 / 另存新份」任意框格，或在正式区点击「改编码另存新份」。",
    redline: "系统永远按新编码「另存一份副本」，绝不重命名或覆盖你的 home 原稿，也绝不破坏原正式文档编号。",
    toneBorder: "border-cyan-200",
    toneBadge: "bg-cyan-700 text-white",
    steps: [
      {
        step: 1,
        actor: "你在平台选源稿",
        actorTone: "bg-sky-100 text-sky-800",
        title: "从 home 或正式区选稿",
        detail: "挑选需要重新编码的文件（可批量多选），保留原有内容作为副本来源。",
      },
      {
        step: 2,
        actor: "平台联动生成",
        actorTone: "bg-sky-100 text-sky-800",
        title: "选新目录自动算新码",
        detail: "切换目标区/子目录自动联动计算新编码前缀与顺序号，支持展开「分段修改编码」逐段微调。",
      },
      {
        step: 3,
        actor: "可另存到 home",
        actorTone: "bg-amber-100 text-amber-800",
        title: "另存副本或直接送审",
        detail: "可点「另存编码副本到 home」先在个人区生成规范文件备用，或直接勾选送审移交待审箱。",
      },
      {
        step: 4,
        actor: "文控核验 → NAS",
        actorTone: "bg-emerald-100 text-emerald-800",
        title: "按新编码独立上架",
        detail: "审批通过后，新编码文件作为独立新台账上架正式区，原文件保持原样。",
      },
    ],
  },
  {
    id: "wf-to-ai",
    code: "流程 04",
    group: "employee",
    groupLabel: "普通员工发起",
    title: "移交 AI 知识语料库（喂给 WeKnora）",
    subtitle: "将可沉淀复用的制度、标准、手册与技术问答纳入企业 AI 知识检索",
    meaning:
      "让企业 AI 助手只学习「经过脱敏确认与文控审核」的正式有效知识，防止草稿、作废版本、客户底价或涉密原图污染 AI 语料。",
    triggerEntry: "正式文档列表点「转 AI」，或点击指引区「移交 AI 语料库」任意框格。",
    redline: "仅允许已生效正式文档发起转 AI；必须人工勾选脱敏确认，且正式区原件保留不变、仅拷贝副本至 AI_知识语料库。",
    toneBorder: "border-emerald-200",
    toneBadge: "bg-emerald-600 text-white",
    steps: [
      {
        step: 1,
        actor: "你在平台挑选",
        actorTone: "bg-sky-100 text-sky-800",
        title: "选择已上架正式文档",
        detail: "从正式受控区选择适合全员 AI 问答检索的制度、作业指导书、产品手册或典型方案。",
      },
      {
        step: 2,
        actor: "你在平台核验",
        actorTone: "bg-sky-100 text-sky-800",
        title: "勾选脱敏与保密确认",
        detail: "确认文档不包含客户敏感信息、报价底价、个人身份证号或高密级核心图纸。",
      },
      {
        step: 3,
        actor: "归口文控审核",
        actorTone: "bg-amber-100 text-amber-800",
        title: "文控复核密级与范围",
        detail: "归口文控收到钉钉卡片通知，核对文件内容确属可开放 AI 检索的知识语料。",
      },
      {
        step: 4,
        actor: "NAS → WeKnora",
        actorTone: "bg-emerald-100 text-emerald-800",
        title: "自动拷贝入 AI 语料库",
        detail: "通过后 NAS 自动拷贝至 AI_知识语料库并自动生成 TR-AI 编号，供 WeKnora 定时只读摄取。",
      },
    ],
  },
  {
    id: "wf-obsolete",
    code: "流程 05",
    group: "employee",
    groupLabel: "普通员工发起",
    title: "移动到废弃冷库（作废封存）",
    subtitle: "失效制度、取消项目或废止图纸退出正式有效区，移入冷库永久留底",
    meaning:
      "清理正式区中的失效文件防止车间/员工误用旧图旧制度，同时遵循「只移不删」合规审计原则，保留完整历史追溯证据。",
    triggerEntry: "正式文档详情/操作栏点「申请作废」，或点击指引区「移动到废弃冷库」任意框格。",
    redline: "系统硬锁定「作废必经部门主管审批」，不可关闭！严禁物理删除文件，封存文件名统一追加 _已作废_YYYYMMDD。",
    toneBorder: "border-rose-200",
    toneBadge: "bg-rose-600 text-white",
    steps: [
      {
        step: 1,
        actor: "你在平台申请",
        actorTone: "bg-sky-100 text-sky-800",
        title: "选正式文档并填原因",
        detail: "选中需作废的正式文件，填写作废原因，并同时指定「部门审批主管」与「归口文控」。",
      },
      {
        step: 2,
        actor: "部门主管（必审）",
        actorTone: "bg-rose-100 text-rose-800",
        title: "主管强制把关批准",
        detail: "部门主管收到钉钉个人工作通知，确认该文件确已停止使用、不影响在制项目后批准。",
      },
      {
        step: 3,
        actor: "归口文控复核",
        actorTone: "bg-amber-100 text-amber-800",
        title: "文控核验并执行移交",
        detail: "主管同意后自动流转给归口文控，文控确认关联台账后点击「核验通过执行封存」。",
      },
      {
        step: 4,
        actor: "NAS 封存冷库",
        actorTone: "bg-emerald-100 text-emerald-800",
        title: "追加作废后缀入冷库",
        detail: "NAS 将文件自动移出正式区，重命名追加 _已作废_日期 移入 ARC_历史归档冷库，永不物理删除。",
      },
    ],
  },
  {
    id: "wf-approve",
    code: "流程 06",
    group: "governance",
    groupLabel: "审批与治理流程",
    title: "主管把关与文控三项核验（权责到人）",
    subtitle: "审批人日常处理工单的标准闭环：钉钉收通知 → 群晖核文件 → 一键移交或退回",
    meaning:
      "小企业追求快速响应：默认日常发新/升版/转AI 走「免主管审 · 归口文控直审直上」（1 步即达），管理员可按需一键开启主管把关；审批只认被指派人本人。",
    triggerEntry: "点击钉钉工作通知直达，或在文控页切换「审核与文控移交台」查看「转给我的待办」。",
    redline: "非指派的文控/主管点击审批将被后端 403 严格拒绝；退回必须填写原因，系统自动发钉钉卡片通知发起人。",
    toneBorder: "border-amber-200",
    toneBadge: "bg-amber-600 text-white",
    steps: [
      {
        step: 1,
        actor: "钉钉个人通知",
        actorTone: "bg-blue-100 text-blue-800",
        title: "收到专属待办卡片",
        detail: "员工提交后，仅向对应审批人发送钉钉个人工作通知（批量提交自动合并为 1 条），不打扰无关人员。",
      },
      {
        step: 2,
        actor: "审批人点开抽屉",
        actorTone: "bg-amber-100 text-amber-800",
        title: "一键跳转群晖核对文件",
        detail: "列表仅展示核心字段，点行打开右侧详情抽屉；点击「去群晖核对文件」直接打开待审箱查看原文件（已通过工单则自动跳正式区路径）。",
      },
      {
        step: 3,
        actor: "三项合规核验",
        actorTone: "bg-amber-100 text-amber-800",
        title: "核编码、核版本、核明文",
        detail: "确认文件编码与目标目录匹配、版本号无冲突、内容可读非密文；不合规可直接填理由点「退回」。",
      },
      {
        step: 4,
        actor: "NAS 原子执行",
        actorTone: "bg-emerald-100 text-emerald-800",
        title: "点击通过即刻落盘",
        detail: "点击通过后后端自动触发群晖内部移交、更新正式台账与版本链，并在工单中记录完整 NAS 执行回执。",
      },
    ],
  },
  {
    id: "wf-reassign",
    code: "流程 07",
    group: "governance",
    groupLabel: "审批与治理流程",
    title: "选错转委派、管理员显式代审与发起人撤回",
    subtitle: "解决「选错人 / 审批人请假 / 管理员紧急代审 / 传错稿撤回」四大异常场景",
    meaning:
      "既不让紧急单据卡死在某个人手里，又彻底杜绝「谁都可以偷偷点通过」的权限漏洞，确保每一笔改派与代审都有据可查。",
    triggerEntry: "在「审核与文控移交台」点击工单打开右侧详情抽屉，选择「明确转委派」或「撤回工单」。",
    redline: "管理员默认也不能直接越权审批别人名下的单据；紧急代审必须先点「明确转委派给自己」写明原因，系统强制落盘审计日志。",
    toneBorder: "border-violet-200",
    toneBadge: "bg-violet-600 text-white",
    steps: [
      {
        step: 1,
        actor: "发起人 / 处理人",
        actorTone: "bg-sky-100 text-sky-800",
        title: "发现选错人或需改派",
        detail: "工单处于待审状态时，原指定审批人、发起人（未审前）或管理员可发起处理。",
      },
      {
        step: 2,
        actor: "抽屉内操作",
        actorTone: "bg-violet-100 text-violet-800",
        title: "选新处理人并填原因",
        detail: "从文控/主管名册中按汉字或拼音秒搜目标人选；若需管理员本人代审，需显式选择自己并填写代审说明。",
      },
      {
        step: 3,
        actor: "系统留痕通知",
        actorTone: "bg-emerald-100 text-emerald-800",
        title: "写入转委派审计轨迹",
        detail: "系统在工单永久展示「谁把角色由 A 转委派给 B + 原因 + 时间」，并自动钉钉通知新接手人。",
      },
      {
        step: 4,
        actor: "发起人撤回",
        actorTone: "bg-slate-200 text-slate-800",
        title: "未审前可一键撤回",
        detail: "若发起人发现传错文件，在未审批前点击「撤回」即可终止工单；若是升版单据，对应检出草稿自动恢复为待提交。",
      },
    ],
  },
  {
    id: "wf-cad-share",
    code: "流程 08",
    group: "governance",
    groupLabel: "审批与治理流程",
    title: "工程原图评审归档、自动转 PDF 与受控外发",
    subtitle: "平衡「原图必须留档受控」与「对外转发严禁泄密源图」的核心制造红线",
    meaning:
      "支持 CAD / SolidWorks 原生工程图经评审归档入 `工程源图_CAD与SW`（编号段 `CAD`），同时强制外部发图仅允许使用 `正式发布图纸_PDF`（编号段 `PDF`）生成带密码+有效期的只读外链。",
    triggerEntry: "正式区/项目视图：对原图可点「触发自动转 PDF」，对正式 PDF 点「受控外发链接」；项目页支持一键「完备性检查 → 去补交」。",
    redline: "任何 .dwg / .dxf / .sldprt / .sldasm / .slddrw 工程原图在接口层硬拦截禁止创建外部共享链接，防止核心三维图纸外泄。",
    toneBorder: "border-teal-200",
    toneBadge: "bg-teal-600 text-white",
    steps: [
      {
        step: 1,
        actor: "工程师归档原图",
        actorTone: "bg-sky-100 text-sky-800",
        title: "评审移交 CAD 源图",
        detail: "选择项目「工程源图_CAD与SW」目录移交 .dwg/.sldprt 等源图，系统自动分配 {项目号}-CAD-{NNN} 编码。",
      },
      {
        step: 2,
        actor: "自动/手动出 PDF",
        actorTone: "bg-teal-100 text-teal-800",
        title: "生成 PDF 交付版",
        detail: "可在原图行点「触发自动转 PDF」（对接后台转换服务）或将导出的 PDF 移交至「正式发布图纸_PDF」（编码段 PDF）。",
      },
      {
        step: 3,
        actor: "项目完备性巡检",
        actorTone: "bg-indigo-100 text-indigo-800",
        title: "核查 8 项齐套缺项",
        detail: "在「按项目找图」查看合同、CAD、PDF、BOM、原理图、FAT、说明书、SAT 齐套率，缺项点「去补交 →」直达预填向导。",
      },
      {
        step: 4,
        actor: "受控外发 PDF",
        actorTone: "bg-emerald-100 text-emerald-800",
        title: "创建带密码有效期外链",
        detail: "仅 PDF/非原图正式文件允许创建群晖受控外链（强制设置提取码与失效日期），所有外发人、对象与时效全程留痕。",
      },
    ],
  },
];

const ROLE_CARDS = [
  {
    name: "普通员工",
    code: "全员默认具备",
    tone: "border-slate-200 bg-slate-50/70",
    badge: "bg-slate-700 text-white",
    icon: User,
    summary: "日常找图、查制度、起草文件、发起移交/升版/转AI/作废申请。",
    powers: [
      "查看全公司 6 大正式受控区「唯一有效最新版」（跳群晖零流量浏览/下载）",
      "发起 5 大员工流程：发新文件、检出修改升版、改编码另存新份、转 AI、申请作废",
      "未审批前可一键撤回本人提交的工单；为合规正式 PDF 创建带密码受控外链",
      "按项目维度查看 8 项文档完备性齐套状态并一键补交缺项",
    ],
    limits: "不可直接修改或删除正式区文件；不可审批自己或他人待办。",
  },
  {
    name: "归口文控专员",
    code: "dms_controller（可叠加授权）",
    tone: "border-amber-200 bg-amber-50/60",
    badge: "bg-amber-600 text-white",
    icon: ClipboardCheck,
    summary: "公司与各部门文档合规把关人，负责三项核验并驱动 NAS 原子上架。",
    powers: [
      "进入「文控 / 主管审批流程」视图，集中处理「转给我的待办」",
      "接收钉钉个人工作通知卡片，一键跳转群晖待审箱核对编码、版本与明文",
      "点击通过即触发 NAS 自动移交正式区 / 旧版入冷库 / AI 副本拷贝",
      "发现选错归口人时，可通过「明确转委派」改派给其他文控专员",
    ],
    limits: "仅可审批指派给本人的工单（越权点别人单据后端 403 拦截）；不可绕过主管直接作废文件。",
  },
  {
    name: "部门审批主管",
    code: "dms_manager（可叠加授权）",
    tone: "border-rose-200 bg-rose-50/60",
    badge: "bg-rose-600 text-white",
    icon: UserCheck,
    summary: "业务权威与作废红线把关人，决定文档是否可废止或按需把关重要发布。",
    powers: [
      "所有「移动到废弃冷库（作废）」工单的强制必审把关人（系统硬锁定不可跳过）",
      "当管理员开启日常主管审开关时，对发新/升版/转AI 进行业务内容审批",
      "支持一键批准流转文控、填写意见退回发起人（自动钉钉通知）、或转委派给其他主管",
    ],
    limits: "仅可审批指派给本人的工单；主管同意后仍需文控执行规范核验与 NAS 落盘。",
  },
  {
    name: "平台管理员 / 数字化部",
    code: "admin（全局治理）",
    tone: "border-blue-200 bg-blue-50/60",
    badge: "bg-blue-600 text-white",
    icon: UserCog,
    summary: "治理规则制定者，负责角色名册、审批开关、完备性标准与通知连通运维。",
    powers: [
      "在「文控治理设置」按汉字/拼音首字母维护文控专员与部门主管名册，并可配置「NAS 目录 ↔ 部门主管/文控」直接审核绑定关系",
      "灵活开关日常发新/升版/转AI 是否需要主管审（作废强制主管审锁定常开）",
      "增删改查「项目文档完备性标准」（支持一键恢复铁人 8 项默认规则）",
      "紧急代审须走「明确转委派给自己」强审计留痕；支持一键自测钉钉个人通知卡片",
    ],
    limits: "同样受「禁止暗中越权代审」与「代码层禁用 Delete 删除文件」双红线约束。",
  },
] as const;

const SMART_SAFEGUARDS = [
  {
    title: "512B 绿盾透明加密头自动检测拦截",
    tag: "防密文入库",
    icon: ShieldAlert,
    tone: "border-rose-200 bg-rose-50/50 text-rose-700",
    desc: "选稿与提交移交前，后端直连群晖仅读取文件前 512 字节特征头，自动识别新锐绿盾等加密密文并红牌拦截，支持扩展自定义特征头（DMS_ENCRYPTION_EXTRA_SIGNATURES_HEX），从源头杜绝乱码密文污染正式区与 AI 知识库。",
  },
  {
    title: "可自定义编码类型 & 逐级调整 · 零覆盖另存",
    tag: "编码灵活可控",
    icon: Hash,
    tone: "border-blue-200 bg-blue-50/50 text-blue-700",
    desc: "管理员可在治理设置「编码类型与逐级规则」中自由增删改 6 大区的编码类型（如 PDF/CAD/ZD/SOP）、前缀、年份开关（4位/2位/关闭）及流水号位数；员工提交时默认展开逐级编码调整器，支持下拉切换或手输类型并一键按新前缀重算不冲突流水号，源稿永不覆盖。",
  },
  {
    title: "项目文档完备性 8 项巡检 & 一键去补交",
    tag: "防项目漏档",
    icon: FolderKanban,
    tone: "border-indigo-200 bg-indigo-50/50 text-indigo-700",
    desc: "内置合同协议、CAD 原图、PDF 交付图、BOM 清单、原理图、FAT 检验、说明书、SAT 终验收 8 项初始规则（管理员可随时增改）。按项目一键计算齐套率，点击缺项「去补交 →」直接打开预填好项目号与目标子目录的移交弹窗。",
  },
  {
    title: "钉钉全局限流 + 个人工作通知精准触达",
    tag: "稳健不炸群",
    icon: BellRing,
    tone: "border-amber-200 bg-amber-50/50 text-amber-700",
    desc: "平台内置全局钉钉限流器（最大并发 5、QPS ≤ 5、通讯录默认每月自动同步 1 次可手动触发），采用个人工作通知卡片（asyncsend_v2）点对点通知审批人，多文件批量提交自动合并为 1 条卡片，退回自动通知发起人。",
  },
  {
    title: "拼音首字母秒搜 + 群晖 OIDC 免密直达",
    tag: "极简低门槛",
    icon: Sparkles,
    tone: "border-emerald-200 bg-emerald-50/50 text-emerald-700",
    desc: "选文控、选主管、配角色全面支持汉字/全拼/拼音首字母检索；选稿弹窗自动定位 /home/Backup/<个人目录> 并文件夹置顶；打通钉钉统一 OIDC 服务，员工访问群晖免重复记密码，上传看图下载直走内网零卡顿。",
  },
] as const;

export function DmsVisualManualSection() {
  const navigate = useNavigate();
  const [flowFilter, setFlowFilter] = useState<FlowFilter>("all");

  const visibleWorkflows = WORKFLOW_MANUALS.filter((wf) =>
    flowFilter === "all" ? true : wf.group === flowFilter,
  );

  return (
    <div className="flex flex-col gap-5">
      {/* 顶部总体规划横幅 */}
      <div className="rounded-2xl border border-emerald-200/80 bg-gradient-to-br from-emerald-50 via-white to-sky-50/70 p-5 shadow-2xs dark:border-emerald-900/50 dark:from-emerald-950/30 dark:via-card dark:to-sky-950/20">
        <div className="flex flex-wrap items-start justify-between gap-3">
          <div className="max-w-3xl">
            <div className="inline-flex items-center gap-1.5 rounded-full border border-emerald-200 bg-white px-2.5 py-0.5 text-xs font-semibold text-emerald-700">
              <BookOpen className="size-3.5" />
              <span>7. 文控与密级知识域 · 图文总体使用手册（V1.8）</span>
            </div>
            <h2 className="mt-2 text-lg font-bold text-slate-900 dark:text-foreground">
              群晖 NAS 受控文控中心：总体规划、8 大流程、4 大角色与智能防呆图解
            </h2>
            <p className="mt-1.5 text-xs leading-relaxed text-slate-600 dark:text-muted-foreground">
              核心设计理念：<strong className="text-slate-900 dark:text-foreground">「平台只做控制面，流量全走群晖 NAS」</strong>。
              上传、同步、在线看图、大文件下载全部直连企业内网群晖零卡顿；平台负责
              <span className="font-semibold text-emerald-700"> 绿盾加密安检、标准自动编码、权责审批流转、NAS 内部原子移交、版本链冷库封存、项目完备性巡检与受控外发</span>。
            </p>
          </div>

          <div className="flex flex-wrap items-center gap-2">
            <button
              type="button"
              onClick={() => navigate("/assets/nas")}
              className="inline-flex items-center gap-1.5 rounded-xl bg-emerald-600 px-4 py-2 text-xs font-semibold text-white shadow-xs transition hover:bg-emerald-700"
            >
              <FolderLock className="size-4" />
              <span>进入群晖 NAS 受控文控中心</span>
              <ArrowRight className="size-3.5" />
            </button>
          </div>
        </div>

        {/* 快速指标摘要条 */}
        <div className="mt-4 grid grid-cols-2 gap-2.5 sm:grid-cols-4">
          <div className="rounded-xl border border-white/90 bg-white/85 px-3 py-2.5 shadow-2xs dark:border-border dark:bg-card/80">
            <div className="flex items-center gap-1.5 text-[11px] font-medium text-slate-500">
              <Layers className="size-3.5 text-blue-600" />
              受控目录规划
            </div>
            <div className="mt-0.5 text-sm font-bold text-slate-900 dark:text-foreground">
              6 大正式区 + 2 隔离区
            </div>
            <div className="text-[11px] text-slate-500">公共 / 部门 / 项目 / 标准件 / 摩世勒 / AI</div>
          </div>
          <div className="rounded-xl border border-white/90 bg-white/85 px-3 py-2.5 shadow-2xs dark:border-border dark:bg-card/80">
            <div className="flex items-center gap-1.5 text-[11px] font-medium text-slate-500">
              <RefreshCw className="size-3.5 text-indigo-600" />
              全周期标准流程
            </div>
            <div className="mt-0.5 text-sm font-bold text-slate-900 dark:text-foreground">
              共 8 大标准流程
            </div>
            <div className="text-[11px] text-slate-500">5 个员工发起 + 3 个审批治理</div>
          </div>
          <div className="rounded-xl border border-white/90 bg-white/85 px-3 py-2.5 shadow-2xs dark:border-border dark:bg-card/80">
            <div className="flex items-center gap-1.5 text-[11px] font-medium text-slate-500">
              <Users className="size-3.5 text-amber-600" />
              权责治理角色
            </div>
            <div className="mt-0.5 text-sm font-bold text-slate-900 dark:text-foreground">
              4 类清晰岗位分工
            </div>
            <div className="text-[11px] text-slate-500">员工 / 文控 / 主管 / 管理员</div>
          </div>
          <div className="rounded-xl border border-white/90 bg-white/85 px-3 py-2.5 shadow-2xs dark:border-border dark:bg-card/80">
            <div className="flex items-center gap-1.5 text-[11px] font-medium text-slate-500">
              <Cpu className="size-3.5 text-emerald-600" />
              智能防呆护栏
            </div>
            <div className="mt-0.5 text-sm font-bold text-slate-900 dark:text-foreground">
              5 大自动安全机制
            </div>
            <div className="text-[11px] text-slate-500">绿盾拦截 · 编码 · 齐套 · 限流 · 原图防外泄</div>
          </div>
        </div>

        {/* 1. 核心架构 4 步流转图 */}
        <div className="mt-5">
          <div className="mb-2 flex items-center gap-2 text-xs font-bold text-slate-800 dark:text-foreground">
            <span className="flex size-5 items-center justify-center rounded-md bg-emerald-600 text-[11px] text-white">
              图
            </span>
            <span>一图看懂：文件如何在「你的电脑 → 平台管控 → 群晖正式库」安全流转</span>
          </div>
          <div className="grid grid-cols-1 gap-2.5 md:grid-cols-4">
            {ARCHITECTURE_NODES.map((node, idx) => {
              const Icon = node.icon;
              return (
                <div key={node.step} className="relative flex items-stretch gap-2">
                  <div
                    className={`flex flex-1 flex-col rounded-xl border p-3.5 ${node.tone} dark:bg-card`}
                  >
                    <div className="flex items-center justify-between gap-2">
                      <span className="inline-flex items-center gap-1 text-[11px] font-bold">
                        <Icon className="size-3.5" />
                        阶段 {node.step}
                      </span>
                      <span className="rounded-full bg-white/85 px-2 py-0.5 text-[10px] font-medium text-slate-700">
                        {node.badge}
                      </span>
                    </div>
                    <div className="mt-1.5 text-xs font-bold text-slate-900 dark:text-foreground">
                      {node.title}
                    </div>
                    <div className="text-[11px] font-medium opacity-80">{node.subtitle}</div>
                    <p className="mt-1.5 text-[11px] leading-relaxed text-slate-700 dark:text-muted-foreground">
                      {node.desc}
                    </p>
                  </div>
                  {idx < ARCHITECTURE_NODES.length - 1 && (
                    <div className="hidden items-center justify-center text-slate-400 md:flex">
                      <ArrowRight className="size-4 shrink-0" />
                    </div>
                  )}
                </div>
              );
            })}
          </div>
        </div>
      </div>

      {/* 第二部分：6 大受控区 + 2 大隔离区与编码规则 */}
      <section className="rounded-2xl border border-slate-200 bg-white p-5 shadow-2xs dark:border-border dark:bg-card">
        <div className="flex flex-wrap items-center justify-between gap-2">
          <div>
            <h3 className="flex items-center gap-2 text-base font-bold text-slate-900 dark:text-foreground">
              <span className="flex size-6 items-center justify-center rounded-lg bg-blue-600 text-xs text-white">
                1
              </span>
              总体目录规划：6 大正式受控区 + 2 大流转隔离区与编码公式
            </h3>
            <p className="mt-1 text-xs text-slate-500">
              所有正式文件按「目标受控区 + 子目录」自动生成唯一规范编码，最终文件名统一为：
              <code className="ml-1 rounded bg-slate-100 px-1.5 py-0.5 font-mono text-[11px] text-blue-700 dark:bg-muted">
                {"{文档编码}_{文档名称}_V{主.次}.{扩展名}"}
              </code>
            </p>
          </div>
        </div>

        <div className="mt-4 grid grid-cols-1 gap-3 md:grid-cols-2 xl:grid-cols-3">
          {CONTROLLED_ZONES.map((z) => (
            <div
              key={z.code}
              className={`flex flex-col rounded-xl border p-3.5 ${z.tone} dark:border-border dark:bg-muted/20`}
            >
              <div className="flex items-center justify-between gap-2">
                <span className="text-xs font-bold text-slate-900 dark:text-foreground">
                  {z.name}
                </span>
                <span className="rounded-full bg-white px-2 py-0.5 text-[10px] font-semibold text-slate-600 shadow-2xs">
                  {z.tag}
                </span>
              </div>
              <div className="mt-2 rounded-lg border border-slate-200/80 bg-white px-2.5 py-1.5 font-mono text-[11px] text-blue-700 dark:border-border dark:bg-background">
                <div>规则：{z.formula}</div>
                <div className="mt-0.5 text-[10px] text-slate-500">示例：{z.example}</div>
              </div>
              <p className="mt-2 text-[11px] leading-relaxed text-slate-600 dark:text-muted-foreground">
                {z.scope}
              </p>
            </div>
          ))}
        </div>

        {/* 2 大隔离区横条 */}
        <div className="mt-3 grid grid-cols-1 gap-3 md:grid-cols-2">
          <div className="flex items-start gap-3 rounded-xl border border-amber-200 bg-amber-50/50 p-3 dark:border-amber-900/50 dark:bg-amber-950/20">
            <span className="mt-0.5 flex size-8 shrink-0 items-center justify-center rounded-lg bg-amber-500 text-white">
              <Send className="size-4" />
            </span>
            <div className="text-xs">
              <div className="font-bold text-amber-950 dark:text-amber-200">
                隔离区 A · INBOX_待审交稿箱（中转待验区）
              </div>
              <p className="mt-0.5 text-[11px] leading-relaxed text-amber-900/85 dark:text-amber-300/90">
                员工点击发起移交后，NAS 先将规范副本拷贝到按部门隔离的待审箱；未审批通过前严禁出现在正式区，避免半成品误导生产与采购。
              </p>
            </div>
          </div>
          <div className="flex items-start gap-3 rounded-xl border border-slate-300 bg-slate-50 p-3 dark:border-border dark:bg-muted/30">
            <span className="mt-0.5 flex size-8 shrink-0 items-center justify-center rounded-lg bg-slate-700 text-white">
              <Archive className="size-4" />
            </span>
            <div className="text-xs">
              <div className="font-bold text-slate-900 dark:text-foreground">
                隔离区 B · ARC_历史归档冷库（只移不删 · 永久追溯）
              </div>
              <p className="mt-0.5 text-[11px] leading-relaxed text-slate-600 dark:text-muted-foreground">
                升版替换下来的旧版本（如 V1.0）与作废封存文件（自动追加 <code className="font-mono">_已作废_YYYYMMDD</code>）全部自动移入冷库只读留存；系统代码层严禁调用物理删除接口。
              </p>
            </div>
          </div>
        </div>
      </section>

      {/* 第三部分：全部 8 大核心流程全景图 */}
      <section className="rounded-2xl border border-slate-200 bg-white p-5 shadow-2xs dark:border-border dark:bg-card">
        <div className="flex flex-wrap items-center justify-between gap-3">
          <div>
            <h3 className="flex items-center gap-2 text-base font-bold text-slate-900 dark:text-foreground">
              <span className="flex size-6 items-center justify-center rounded-lg bg-indigo-600 text-xs text-white">
                2
              </span>
              全周期 8 大核心业务流程（每个流程的含义、操作步骤与红线）
            </h3>
            <p className="mt-1 text-xs text-slate-500">
              在文控页面「操作流程指引」中，顶部选中任意流程标签后，下方对应的 4 个步骤框格<strong>全部支持直接点击启动该流程弹窗或进入对应审批台</strong>。
            </p>
          </div>
          <div className="flex flex-wrap items-center gap-1.5 rounded-xl border border-slate-200 bg-slate-50 p-1 dark:border-border dark:bg-muted/30">
            {(
              [
                { id: "all", label: "全部 8 大流程" },
                { id: "employee", label: "员工发起（5 流程）" },
                { id: "governance", label: "审批与治理（3 流程）" },
              ] as const
            ).map((tab) => (
              <button
                key={tab.id}
                type="button"
                onClick={() => setFlowFilter(tab.id)}
                className={`rounded-lg px-3 py-1.5 text-xs font-semibold transition ${
                  flowFilter === tab.id
                    ? "bg-indigo-600 text-white shadow-2xs"
                    : "text-slate-600 hover:bg-white dark:text-muted-foreground"
                }`}
              >
                {tab.label}
              </button>
            ))}
          </div>
        </div>

        <div className="mt-4 flex flex-col gap-4">
          {visibleWorkflows.map((wf) => (
            <div
              key={wf.id}
              className={`rounded-2xl border-2 p-4 ${wf.toneBorder} bg-gradient-to-b from-white to-slate-50/40 dark:bg-card`}
            >
              {/* 流程标题头 */}
              <div className="flex flex-wrap items-start justify-between gap-2">
                <div className="flex flex-wrap items-center gap-2">
                  <span
                    className={`rounded-lg px-2 py-0.5 text-[11px] font-bold ${wf.toneBadge}`}
                  >
                    {wf.code}
                  </span>
                  <h4 className="text-sm font-bold text-slate-900 dark:text-foreground">
                    {wf.title}
                  </h4>
                  <span className="rounded-full border border-slate-200 bg-white px-2 py-0.5 text-[10px] font-medium text-slate-600">
                    {wf.groupLabel}
                  </span>
                </div>
                <span className="text-[11px] text-slate-500">{wf.subtitle}</span>
              </div>

              {/* 含义 + 入口 */}
              <div className="mt-2.5 grid grid-cols-1 gap-2 rounded-xl bg-slate-50/90 p-3 text-xs dark:bg-muted/30 lg:grid-cols-2">
                <div>
                  <span className="font-semibold text-slate-800 dark:text-foreground">
                    流程含义：
                  </span>
                  <span className="text-slate-600 dark:text-muted-foreground">{wf.meaning}</span>
                </div>
                <div>
                  <span className="font-semibold text-slate-800 dark:text-foreground">
                    界面入口：
                  </span>
                  <span className="text-blue-700 dark:text-blue-400">{wf.triggerEntry}</span>
                </div>
              </div>

              {/* 4 步横向流程图 */}
              <div className="mt-3 grid grid-cols-1 gap-2 md:grid-cols-4">
                {wf.steps.map((st, idx) => (
                  <div key={st.step} className="flex items-stretch gap-1.5">
                    <div className="flex flex-1 flex-col rounded-xl border border-slate-200/90 bg-white p-3 shadow-2xs dark:border-border dark:bg-background">
                      <div className="flex items-center justify-between gap-1.5">
                        <span className="flex size-5 shrink-0 items-center justify-center rounded-full bg-slate-900 text-[10px] font-bold text-white dark:bg-primary">
                          {st.step}
                        </span>
                        <span
                          className={`rounded-full px-2 py-0.5 text-[10px] font-semibold ${st.actorTone}`}
                        >
                          {st.actor}
                        </span>
                      </div>
                      <div className="mt-2 text-xs font-bold text-slate-900 dark:text-foreground">
                        {st.title}
                      </div>
                      <p className="mt-1 text-[11px] leading-relaxed text-slate-600 dark:text-muted-foreground">
                        {st.detail}
                      </p>
                    </div>
                    {idx < wf.steps.length - 1 && (
                      <div className="hidden items-center justify-center text-slate-400 md:flex">
                        <ArrowRight className="size-3.5 shrink-0" />
                      </div>
                    )}
                  </div>
                ))}
              </div>

              {/* 防呆红线 */}
              <div className="mt-2.5 flex items-start gap-1.5 rounded-lg border border-amber-200/80 bg-amber-50/70 px-3 py-1.5 text-[11px] text-amber-950 dark:border-amber-900/50 dark:bg-amber-950/20 dark:text-amber-200">
                <Lock className="mt-0.5 size-3.5 shrink-0 text-amber-600" />
                <span>
                  <strong>合规与防呆红线：</strong>
                  {wf.redline}
                </span>
              </div>
            </div>
          ))}
        </div>
      </section>

      {/* 第四部分：4 大管理角色与权责矩阵 */}
      <section className="rounded-2xl border border-slate-200 bg-white p-5 shadow-2xs dark:border-border dark:bg-card">
        <h3 className="flex items-center gap-2 text-base font-bold text-slate-900 dark:text-foreground">
          <span className="flex size-6 items-center justify-center rounded-lg bg-amber-600 text-xs text-white">
            3
          </span>
          管理角色与权责矩阵（谁能发、谁能审、谁能改派、谁配规则）
        </h3>
        <p className="mt-1 text-xs text-slate-500">
          文控专员（<code className="font-mono">dms_controller</code>）与部门审批主管（
          <code className="font-mono">dms_manager</code>）均支持<strong>叠加授予</strong>
          任意在职员工，无需改动员工原本的部门与业务角色。
        </p>

        <div className="mt-4 grid grid-cols-1 gap-3.5 md:grid-cols-2">
          {ROLE_CARDS.map((role) => {
            const Icon = role.icon;
            return (
              <div
                key={role.name}
                className={`flex flex-col rounded-xl border p-4 ${role.tone} dark:border-border dark:bg-muted/20`}
              >
                <div className="flex items-center justify-between gap-2">
                  <div className="flex items-center gap-2">
                    <span
                      className={`flex size-8 items-center justify-center rounded-xl ${role.badge}`}
                    >
                      <Icon className="size-4" />
                    </span>
                    <div>
                      <div className="text-sm font-bold text-slate-900 dark:text-foreground">
                        {role.name}
                      </div>
                      <div className="text-[10px] font-medium text-slate-500">{role.code}</div>
                    </div>
                  </div>
                </div>
                <p className="mt-2 text-xs font-medium text-slate-700 dark:text-foreground">
                  {role.summary}
                </p>
                <ul className="mt-2.5 space-y-1.5 text-[11px] text-slate-600 dark:text-muted-foreground">
                  {role.powers.map((p) => (
                    <li key={p} className="flex items-start gap-1.5">
                      <CheckCircle2 className="mt-0.5 size-3.5 shrink-0 text-emerald-600" />
                      <span>{p}</span>
                    </li>
                  ))}
                </ul>
                <div className="mt-auto pt-3">
                  <div className="rounded-lg border border-slate-200/80 bg-white/80 px-2.5 py-1.5 text-[11px] text-slate-600 dark:border-border dark:bg-background">
                    <strong className="text-rose-700 dark:text-rose-400">权限边界：</strong>
                    {role.limits}
                  </div>
                </div>
              </div>
            );
          })}
        </div>

        {/* 快速审批模式对照表 */}
        <div className="mt-4 overflow-x-auto rounded-xl border border-slate-200 dark:border-border">
          <table className="w-full text-left text-xs">
            <thead className="bg-slate-50 text-[11px] font-semibold text-slate-600 dark:bg-muted/40">
              <tr>
                <th className="px-3 py-2">流程类型</th>
                <th className="px-3 py-2">部门主管审批</th>
                <th className="px-3 py-2">归口文控核验</th>
                <th className="px-3 py-2">NAS 自动执行动作</th>
              </tr>
            </thead>
            <tbody className="divide-y divide-slate-100 text-[11px] dark:divide-border">
              <tr>
                <td className="px-3 py-2 font-semibold text-slate-900 dark:text-foreground">
                  <span className="inline-flex items-center gap-1">
                    <FilePlus2 className="size-3.5 text-blue-600" /> 发新文件 / 改编码上架
                  </span>
                </td>
                <td className="px-3 py-2 text-slate-600">默认免审（管理员可按需开启）</td>
                <td className="px-3 py-2 font-semibold text-amber-700">必审（归口文控直审）</td>
                <td className="px-3 py-2 text-slate-600">移入 6 大正式受控区，建立 V1.0 台账</td>
              </tr>
              <tr>
                <td className="px-3 py-2 font-semibold text-slate-900 dark:text-foreground">
                  <span className="inline-flex items-center gap-1">
                    <CopyPlus className="size-3.5 text-indigo-600" /> 修改正式文件（升版）
                  </span>
                </td>
                <td className="px-3 py-2 text-slate-600">默认免审（管理员可按需开启）</td>
                <td className="px-3 py-2 font-semibold text-amber-700">必审（核验修订说明与版本）</td>
                <td className="px-3 py-2 text-slate-600">旧版移入 ARC 冷库，新版上架并挂版本链</td>
              </tr>
              <tr>
                <td className="px-3 py-2 font-semibold text-slate-900 dark:text-foreground">
                  <span className="inline-flex items-center gap-1">
                    <Bot className="size-3.5 text-emerald-600" /> 移交 AI 知识语料库
                  </span>
                </td>
                <td className="px-3 py-2 text-slate-600">默认免审（管理员可按需开启）</td>
                <td className="px-3 py-2 font-semibold text-amber-700">必审（复核脱敏与密级）</td>
                <td className="px-3 py-2 text-slate-600">拷贝副本至 AI_知识语料库供 WeKnora 摄取</td>
              </tr>
              <tr className="bg-rose-50/40 dark:bg-rose-950/15">
                <td className="px-3 py-2 font-semibold text-rose-900 dark:text-rose-200">
                  <span className="inline-flex items-center gap-1">
                    <Ban className="size-3.5 text-rose-600" /> 移动到废弃冷库（作废）
                  </span>
                </td>
                <td className="px-3 py-2 font-bold text-rose-700 dark:text-rose-300">
                  强制必审（红线锁定不可关）
                </td>
                <td className="px-3 py-2 font-semibold text-amber-700">必审（主管通过后执行封存）</td>
                <td className="px-3 py-2 text-slate-700 dark:text-muted-foreground">
                  追加 <code className="font-mono">_已作废_日期</code> 移入 ARC 冷库（严禁删除）
                </td>
              </tr>
              <tr>
                <td className="px-3 py-2 font-semibold text-slate-900 dark:text-foreground">
                  <span className="inline-flex items-center gap-1">
                    <FileCode2 className="size-3.5 text-teal-600" /> CAD 原图归档 &amp;{" "}
                    <Share2 className="size-3.5 text-sky-600" /> PDF 外发
                  </span>
                </td>
                <td className="px-3 py-2 text-slate-600">原图归档同上；外发免审批</td>
                <td className="px-3 py-2 font-semibold text-amber-700">原图评审归档必审</td>
                <td className="px-3 py-2 text-slate-600">
                  原图硬拦截禁止外发；仅 PDF 可建密码+有效期外链
                </td>
              </tr>
            </tbody>
          </table>
        </div>
      </section>

      {/* 第五部分：5 大智能化与安全防呆能力 */}
      <section className="rounded-2xl border border-slate-200 bg-white p-5 shadow-2xs dark:border-border dark:bg-card">
        <h3 className="flex items-center gap-2 text-base font-bold text-slate-900 dark:text-foreground">
          <span className="flex size-6 items-center justify-center rounded-lg bg-emerald-600 text-xs text-white">
            4
          </span>
          5 大智能化与安全防呆能力（让「不出错」成为默认）
        </h3>
        <div className="mt-4 grid grid-cols-1 gap-3 md:grid-cols-2 xl:grid-cols-3">
          {SMART_SAFEGUARDS.map((item) => {
            const Icon = item.icon;
            return (
              <div
                key={item.title}
                className="flex flex-col rounded-xl border border-slate-200/90 bg-slate-50/40 p-4 dark:border-border dark:bg-muted/20"
              >
                <div className="flex items-center justify-between gap-2">
                  <span
                    className={`inline-flex items-center gap-1.5 rounded-lg border px-2 py-1 text-[11px] font-bold ${item.tone}`}
                  >
                    <Icon className="size-3.5" />
                    {item.tag}
                  </span>
                </div>
                <div className="mt-2.5 text-xs font-bold text-slate-900 dark:text-foreground">
                  {item.title}
                </div>
                <p className="mt-1.5 text-[11px] leading-relaxed text-slate-600 dark:text-muted-foreground">
                  {item.desc}
                </p>
              </div>
            );
          })}
        </div>
      </section>
    </div>
  );
}
