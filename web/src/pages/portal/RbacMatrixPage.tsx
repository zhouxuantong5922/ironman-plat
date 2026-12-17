import { Check, Lock, ShieldCheck, Users } from "lucide-react";
import {
  MENU_DOMAINS,
  ORG_DEPTS,
  ROLE_META,
  type RolePerspectiveKey,
  STATUS_META,
} from "../../config/menuManifest";
import { usePortalView } from "../../contexts/PortalViewContext";
import { Badge } from "#components/ui/badge";
import { Button } from "#components/ui/button";
import { Card, CardContent, CardHeader, CardTitle } from "#components/ui/card";

const ROLE_KEYS: readonly RolePerspectiveKey[] = [
  "it_admin",
  "exec",
  "purchase",
  "sales",
  "project",
  "mfg_qa",
  "finance",
  "rd_eng",
];

export default function RbacMatrixPage() {
  const { role, setRole } = usePortalView();

  return (
    <div className="space-y-5">
      <div className="space-y-1">
        <div className="flex flex-wrap items-center gap-2">
          <h1 className="text-xl font-bold tracking-tight">
            部门 × 角色权限赋权矩阵（135 人 / 13 一级部门）
          </h1>
          <Badge className="bg-emerald-600 text-white" data-size="sm">
            已投产 · Casdoor OIDC 对齐
          </Badge>
        </div>
        <p className="text-xs text-muted-foreground">
          遵循「同目标聚合、不同角色拆开」原则：控制各部门角色对 8 大 YS 业务域菜单的可见性，并对敏感采购底价与毛利字段执行严格角色隔离。
        </p>
      </div>

      {/* 敏感底价隔离规则双卡 */}
      <div className="grid gap-3 text-xs md:grid-cols-2">
        <div className="space-y-1.5 rounded-xl border border-emerald-200 bg-emerald-50/70 p-4 dark:border-emerald-900 dark:bg-emerald-950/25">
          <div className="flex items-center gap-1.5 font-bold text-emerald-800 dark:text-emerald-300">
            <ShieldCheck className="size-4" />
            可见「采购毛利 / 敏感底价」模块与字段的角色
          </div>
          <p className="leading-relaxed text-slate-700 dark:text-slate-300">
            采购部主管与成本控制经理、财务部（含摩世勒财务 6 人）、董事办 / 总经办（3 人）、数字化部 IT 架构师。可访问独立菜单{" "}
            <code className="rounded bg-white/80 px-1 py-0.5 font-mono dark:bg-slate-900">
              /purchase/gross-margin
            </code>{" "}
            及{" "}
            <code className="rounded bg-white/80 px-1 py-0.5 font-mono dark:bg-slate-900">
              /finance/analytics
            </code>
            。
          </p>
        </div>

        <div className="space-y-1.5 rounded-xl border bg-muted/30 p-4">
          <div className="flex items-center gap-1.5 font-bold text-foreground">
            <Lock className="size-4 text-amber-600" />
            默认仅见「MRP 数量 / 齐套 / 进度」（自动屏蔽底价）的角色
          </div>
          <p className="leading-relaxed text-muted-foreground">
            普通采购跟单、仓储组（7 人）、生产车间（4 人）、质量管理部 QA+QC（13 人）、现场项目部（8 人）、工程技术与研发中心（54 人）。仅可见{" "}
            <code className="rounded bg-muted px-1 py-0.5 font-mono">
              /purchase/mrp
            </code>{" "}
            与{" "}
            <code className="rounded bg-muted px-1 py-0.5 font-mono">
              /purchase/bom-gate
            </code>
            。
          </p>
        </div>
      </div>

      {/* 全量菜单 × 8 大角色赋权矩阵表 */}
      <Card size="sm">
        <CardHeader className="pb-2">
          <CardTitle className="flex items-center gap-2 text-sm">
            <Users className="size-4 text-primary" />
            8 大业务域菜单 × 8 类岗位角色可见性矩阵（点击表头角色可实时切换左侧菜单体验）
          </CardTitle>
        </CardHeader>
        <CardContent>
          <div className="overflow-x-auto">
            <table className="w-full border-collapse text-left text-[13px]">
              <thead>
                <tr className="border-y bg-muted/50">
                  <th className="px-2.5 py-2">业务域 / 菜单项</th>
                  <th className="px-2 py-2">状态</th>
                  {ROLE_KEYS.map((rk) => {
                    const active = role === rk;
                    return (
                      <th key={rk} className="px-2 py-2 text-center">
                        <button
                          type="button"
                          onClick={() => setRole(rk)}
                          className={`rounded-md px-2 py-1 text-[11px] font-semibold transition ${
                            active
                              ? "bg-blue-600 text-white"
                              : "bg-background text-foreground hover:bg-muted"
                          }`}
                          title="点击切换为此角色视角"
                        >
                          {ROLE_META[rk].label.split("（")[0].split(" / ")[0]}
                        </button>
                      </th>
                    );
                  })}
                </tr>
              </thead>
              <tbody className="divide-y">
                {MENU_DOMAINS.flatMap((dom) =>
                  dom.items.map((it) => {
                    const st = STATUS_META[it.status];
                    return (
                      <tr
                        key={it.id}
                        className={
                          st.isPlannedGrey
                            ? "bg-slate-50/60 text-slate-400 dark:bg-slate-900/30 dark:text-slate-500"
                            : "hover:bg-muted/20"
                        }
                      >
                        <td className="px-2.5 py-2">
                          <div className="font-medium">{it.title}</div>
                          <div className="text-[10px] opacity-75">
                            {dom.title} · <span className="font-mono">{it.route}</span>
                          </div>
                        </td>
                        <td className="whitespace-nowrap px-2 py-2">
                          <span
                            className={`rounded border px-1.5 py-0.5 text-[10px] font-medium ${st.badgeCls}`}
                          >
                            {st.shortLabel}
                          </span>
                        </td>
                        {ROLE_KEYS.map((rk) => {
                          const allowed = it.roles.includes(rk);
                          return (
                            <td key={rk} className="px-2 py-2 text-center">
                              {allowed ? (
                                <Check
                                  className={`mx-auto size-3.5 ${
                                    st.isPlannedGrey
                                      ? "text-slate-400"
                                      : "text-emerald-600"
                                  }`}
                                />
                              ) : (
                                <span className="text-slate-300 dark:text-slate-700">
                                  —
                                </span>
                              )}
                            </td>
                          );
                        })}
                      </tr>
                    );
                  }),
                )}
              </tbody>
            </table>
          </div>
        </CardContent>
      </Card>

      {/* 13 一级部门映射摘要 */}
      <Card size="sm">
        <CardHeader className="pb-2">
          <CardTitle className="text-sm">
            通讯录 13 个一级部门与默认角色组绑定清单
          </CardTitle>
        </CardHeader>
        <CardContent>
          <div className="grid gap-3 text-[13px] sm:grid-cols-2 lg:grid-cols-3 xl:grid-cols-4">
            {ORG_DEPTS.map((d) => (
              <div
                key={d.dept}
                className="flex items-start justify-between gap-2 rounded-lg border bg-muted/15 p-3"
              >
                <div className="space-y-1">
                  <div className="font-bold">
                    {d.dept}{" "}
                    <span className="font-mono text-blue-700 dark:text-blue-400">
                      ({d.count}人)
                    </span>
                  </div>
                  <div className="text-[11px] text-muted-foreground">
                    {d.perms}
                  </div>
                </div>
                <Button
                  size="xs"
                  variant={role === d.roleKey ? "default" : "outline"}
                  onClick={() => setRole(d.roleKey)}
                >
                  预览
                </Button>
              </div>
            ))}
          </div>
        </CardContent>
      </Card>
    </div>
  );
}
