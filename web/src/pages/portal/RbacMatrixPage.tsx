import { Check, Grid, Lock, ShieldCheck, UserCog, Users } from "lucide-react";
import { useSearchParams } from "react-router";
import {
  MENU_DOMAINS,
  ORG_DEPTS,
  ROLE_META,
  type RolePerspectiveKey,
  STATUS_META,
} from "../../config/menuManifest";
import { usePortalView } from "../../contexts/PortalViewContext";
import { DingTalkDirectoryTab } from "../rbac/DingTalkDirectoryTab";
import { Badge } from "#components/ui/badge";
import { Button } from "#components/ui/button";
import { Card, CardContent, CardHeader, CardTitle } from "#components/ui/card";
import { Tabs, TabsContent, TabsList, TabsTrigger } from "#components/ui/tabs";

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
  const [searchParams, setSearchParams] = useSearchParams();
  const currentTab =
    searchParams.get("tab") === "matrix" ? "matrix" : "directory";

  return (
    <div className="space-y-4">
      <div className="flex flex-wrap items-start justify-between gap-3">
        <div className="space-y-1">
          <div className="flex flex-wrap items-center gap-2">
            <h1 className="text-xl font-bold tracking-tight">
              钉钉组织人员管理与部门 × 角色赋权中心
            </h1>
            <Badge className="bg-emerald-600 text-white" data-size="sm">
              支持按部门批量赋权 + 按人员单独赋权
            </Badge>
          </div>
          <p className="text-xs text-muted-foreground">
            直接管理从钉钉同步的部门树与在职/离职人员台账：支持按部门智能匹配默认角色，也支持针对跨岗/兼职人员单独勾选多角色组合（后续钉钉定时同步不会覆盖手工赋权）。
          </p>
        </div>
      </div>

      <Tabs
        value={currentTab}
        onValueChange={(val) => {
          setSearchParams(
            val === "matrix" ? { tab: "matrix" } : {},
            { replace: true },
          );
        }}
        className="w-full gap-4"
      >
        <TabsList className="h-9">
          <TabsTrigger value="directory" className="gap-1.5 px-3 text-xs sm:text-sm">
            <UserCog className="size-3.5" />
            钉钉通讯录与人员赋权
          </TabsTrigger>
          <TabsTrigger value="matrix" className="gap-1.5 px-3 text-xs sm:text-sm">
            <Grid className="size-3.5" />
            8 大业务域 × 角色权限矩阵
          </TabsTrigger>
        </TabsList>

        {/* Tab 1: 钉钉同步部门树、员工列表、单独赋权与批量赋权工作台 */}
        <TabsContent value="directory">
          <DingTalkDirectoryTab />
        </TabsContent>

        {/* Tab 2: 8 大业务域菜单 × 8 类岗位角色可见性对照矩阵 */}
        <TabsContent value="matrix" className="space-y-5">
          {/* 敏感底价隔离规则双卡 */}
          <div className="grid gap-3 text-xs md:grid-cols-2">
            <div className="space-y-1.5 rounded-xl border border-emerald-200 bg-emerald-50/70 p-4 dark:border-emerald-900 dark:bg-emerald-950/25">
              <div className="flex items-center gap-1.5 font-bold text-emerald-800 dark:text-emerald-300">
                <ShieldCheck className="size-4" />
                可见「采购毛利 / 敏感底价」模块与字段的角色
              </div>
              <p className="leading-relaxed text-slate-700 dark:text-slate-300">
                采购部主管与成本控制经理（<code>purchase</code>）、财务部（含摩世勒财务，
                <code>finance</code>）、董事办 / 总经办（<code>exec</code>）、数字化部 IT 架构师（
                <code>it_admin</code> / <code>admin</code>）。可访问独立菜单{" "}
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
                营销/外贸/客服（<code>sales</code>）、生产车间与质量管理部 QA+QC（
                <code>mfg_qa</code>）、现场项目部（<code>project</code>）、工程技术与研发中心（
                <code>rd_eng</code>）。若个别人员需兼看毛利或跨部门模块，可在「钉钉通讯录与人员赋权」页为其单独叠加角色。
              </p>
            </div>
          </div>

          {/* 全量菜单 × 8 大角色赋权矩阵表 */}
          <Card size="sm">
            <CardHeader className="pb-2">
              <CardTitle className="flex items-center gap-2 text-sm">
                <Users className="size-4 text-primary" />
                8 大业务域菜单 × 8 类岗位角色可见性矩阵（管理员点击表头角色可实时切换左侧菜单预览）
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
                              title={`角色编码: ${rk}（点击切换预览该角色菜单）`}
                            >
                              {
                                ROLE_META[rk].label
                                  .split("（")[0]
                                  .split(" / ")[0]
                              }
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
                                {dom.title} ·{" "}
                                <span className="font-mono">{it.route}</span>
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
                通讯录 13 个一级部门与默认角色组参考基线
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
        </TabsContent>
      </Tabs>
    </div>
  );
}
