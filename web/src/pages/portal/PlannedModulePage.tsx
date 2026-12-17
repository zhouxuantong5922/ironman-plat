import { ArrowLeft, ArrowRight, Clock, Compass, Users } from "lucide-react";
import { Link, useLocation } from "react-router";
import {
  ALL_MENU_ITEMS,
  ERP_TAG_META,
  findMenuItemByPathname,
  MENU_DOMAINS,
  PRIORITY_META,
  ROLE_META,
} from "../../config/menuManifest";
import { usePortalView } from "../../contexts/PortalViewContext";
import { Button } from "#components/ui/button";

export default function PlannedModulePage() {
  const { pathname } = useLocation();
  const { uiMode } = usePortalView();

  const item = findMenuItemByPathname(pathname);
  const domain = MENU_DOMAINS.find((d) => d.id === item?.domainId);
  const liveSiblings = (domain?.items ?? []).filter(
    (s) => s.status === "LIVE" || s.status === "SPLIT",
  );
  const fallbackLive = ALL_MENU_ITEMS.filter(
    (s) =>
      (s.status === "LIVE" || s.status === "SPLIT") &&
      s.id !== "blueprint" &&
      s.id !== "role_home",
  ).slice(0, 4);

  if (!item) {
    return (
      <div className="rounded-2xl border border-dashed border-slate-300 bg-slate-100/70 p-8 text-center text-slate-500">
        <p className="text-sm font-medium">该规划模块待建设</p>
        <Button size="sm" variant="outline" className="mt-4" render={<Link to="/" />}>
          返回工作台首页
        </Button>
      </div>
    );
  }

  const Icon = item.icon;
  const prio = PRIORITY_META[item.priority];
  const erp = ERP_TAG_META[item.erpTag];

  return (
    <div className="space-y-4">
      {/* 明确灰色标记的待建设头部卡片 */}
      <div className="rounded-2xl border-2 border-dashed border-slate-300 bg-slate-100/75 p-5 text-slate-600 dark:border-slate-700 dark:bg-slate-900/50 dark:text-slate-400">
        <div className="flex flex-wrap items-start justify-between gap-3">
          <div className="space-y-2">
            <div className="flex flex-wrap items-center gap-1.5 text-[11px]">
              <span className="inline-flex items-center gap-1 rounded-full border border-slate-300 bg-slate-200/90 px-2.5 py-0.5 font-bold text-slate-600 dark:border-slate-600 dark:bg-slate-800 dark:text-slate-300">
                <Clock className="size-3" />
                待建设（规划预留）
              </span>
              <span className={`rounded-full border px-2 py-0.5 font-semibold opacity-80 ${prio.cls}`}>
                {prio.label}
              </span>
              <span className={`rounded-full border px-2 py-0.5 font-semibold opacity-80 ${erp.cls}`}>
                ERP · {erp.label}
              </span>
              <span className="rounded-full bg-slate-200/80 px-2 py-0.5 font-mono text-slate-500 dark:bg-slate-800 dark:text-slate-400">
                {item.route}
              </span>
            </div>

            <div className="flex items-center gap-2.5">
              <div className="flex size-9 items-center justify-center rounded-xl bg-slate-200 text-slate-500 dark:bg-slate-800 dark:text-slate-400">
                <Icon className="size-5" />
              </div>
              <div>
                <h1 className="text-lg font-bold text-slate-700 dark:text-slate-200">
                  {uiMode === "SIMPLE" ? item.simpleTitle : item.title}
                </h1>
                <div className="text-xs text-slate-500">
                  所属分域：{item.domainTitle}（对标 {item.ysBadge}）
                </div>
              </div>
            </div>

            <p className="text-[13px] leading-relaxed text-slate-500 dark:text-slate-400">
              {item.desc}
            </p>
          </div>

          <Button size="sm" variant="outline" render={<Link to="/blueprint" />}>
            <ArrowLeft className="size-3.5" />
            返回分域总图
          </Button>
        </div>
      </div>

      {/* 模块建设边界、赋权对象与预期 3 步流程 */}
      <div className="grid gap-4 md:grid-cols-2">
        <div className="space-y-2.5 rounded-2xl border border-slate-200 bg-slate-50/70 p-4 text-[13px] text-slate-600 dark:border-slate-800 dark:bg-slate-900/30 dark:text-slate-400">
          <div className="flex items-center gap-1.5 font-bold text-slate-700 dark:text-slate-300">
            <Compass className="size-4 text-slate-400" />
            规划交互流程（建成后员工 3 步标准操作）
          </div>
          <div className="space-y-2">
            {item.steps.map((stepText, idx) => (
              <div
                key={stepText}
                className="flex items-center gap-2 rounded-lg border border-slate-200/80 bg-white/80 px-3 py-2 dark:border-slate-800 dark:bg-slate-950/40"
              >
                <span className="inline-flex size-5 shrink-0 items-center justify-center rounded-full bg-slate-300 text-[11px] font-bold text-slate-700 dark:bg-slate-700 dark:text-slate-200">
                  {idx + 1}
                </span>
                <span>{stepText}</span>
              </div>
            ))}
          </div>
        </div>

        <div className="space-y-2.5 rounded-2xl border border-slate-200 bg-slate-50/70 p-4 text-[13px] text-slate-600 dark:border-slate-800 dark:bg-slate-900/30 dark:text-slate-400">
          <div className="flex items-center gap-1.5 font-bold text-slate-700 dark:text-slate-300">
            <Users className="size-4 text-slate-400" />
            目标赋权角色与架构衔接边界
          </div>
          <p className="leading-relaxed">
            本模块当前处于<strong className="text-slate-700 dark:text-slate-300">待建设（灰色标记）</strong>状态，菜单位置与权限归属已按用友 YS 业务域先行锁定，后续按批次接入真实镜像与 API，不在未投产前展示模拟假数据。
          </p>
          <div className="rounded-lg border border-slate-200 bg-white/80 p-3 dark:border-slate-800 dark:bg-slate-950/40">
            <div className="text-[11px] text-slate-400">规划开放角色范围：</div>
            <div className="mt-1 font-medium text-slate-700 dark:text-slate-300">
              {item.roles
                .map((r) => ROLE_META[r].label.split("（")[0])
                .join("、")}
            </div>
          </div>

          <div className="pt-1">
            <div className="mb-1.5 text-[11px] font-semibold text-slate-500">
              {liveSiblings.length > 0
                ? "本业务域已投产可用模块："
                : "平台当前已投产核心工作台："}
            </div>
            <div className="flex flex-wrap gap-2">
              {(liveSiblings.length > 0 ? liveSiblings : fallbackLive).map((s) => (
                <Button
                  key={s.id}
                  size="xs"
                  variant="outline"
                  className="bg-background text-foreground"
                  render={<Link to={s.route} />}
                >
                  {s.title}
                  <ArrowRight className="size-3" />
                </Button>
              ))}
            </div>
          </div>
        </div>
      </div>
    </div>
  );
}
