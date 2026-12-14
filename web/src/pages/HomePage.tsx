import {
  Activity,
  ArrowRight,
  CheckCircle2,
  Clock,
  Database,
  FolderArchive,
} from "lucide-react";
import { Link } from "react-router";
import { useHealthQuery } from "../api/health";
import { PORTAL_NAV_ITEMS } from "../layouts/AppLayout";
import { Badge } from "#components/ui/badge";
import { Button } from "#components/ui/button";
import {
  Card,
  CardAction,
  CardContent,
  CardDescription,
  CardFooter,
  CardHeader,
  CardTitle,
} from "#components/ui/card";

export default function HomePage() {
  const { data, isLoading, isError } = useHealthQuery();

  const migratedCount = PORTAL_NAV_ITEMS.filter((item) => item.migrated).length;
  const totalCount = PORTAL_NAV_ITEMS.length;

  const overallHealthy = !isLoading && !isError && data?.status === "ok";

  return (
    <div className="flex flex-col gap-6">
      <div className="flex flex-col gap-1.5">
        <div className="flex flex-wrap items-center gap-2.5">
          <h1 className="text-2xl font-semibold tracking-tight">
            企业统一数智平台
          </h1>
          <Badge variant="secondary" data-size="sm">
            React 19 + FastAPI 标准前后端分离架构
          </Badge>
        </div>
        <p className="text-sm text-muted-foreground">
          统一承载经营驾驶舱、订单与项目毛利核算及用友 YonSuite
          独立镜像库同步调度。待迁移历史页面已归档至{" "}
          <code className="rounded bg-muted px-1.5 py-0.5 text-xs">
            web/src/legacy-pages/
          </code>
          。
        </p>
      </div>

      <div className="grid gap-4 md:grid-cols-3">
        <Card>
          <CardHeader>
            <CardDescription className="flex items-center gap-1.5">
              <Activity className="size-4 text-primary" />
              后端服务总体健康度
            </CardDescription>
            <CardTitle className="text-lg">
              {isLoading
                ? "检测中..."
                : isError
                  ? "服务不可达"
                  : overallHealthy
                    ? "运行正常 (OK)"
                    : "部分降级 (Degraded)"}
            </CardTitle>
            <CardAction>
              <Badge
                variant={
                  isLoading
                    ? "secondary"
                    : overallHealthy
                      ? "default"
                      : "destructive"
                }
                data-size="sm"
              >
                /api/health
              </Badge>
            </CardAction>
          </CardHeader>
          <CardContent className="text-xs text-muted-foreground">
            实时探活返回值：
            <code className="ml-1 rounded bg-muted px-1.5 py-0.5">
              {isLoading
                ? "loading..."
                : isError
                  ? "request failed"
                  : JSON.stringify(data)}
            </code>
          </CardContent>
        </Card>

        <Card>
          <CardHeader>
            <CardDescription className="flex items-center gap-1.5">
              <Database className="size-4 text-primary" />
              双库连接隔离状态
            </CardDescription>
            <CardTitle className="text-lg">PostgreSQL 16 双引擎</CardTitle>
          </CardHeader>
          <CardContent className="flex flex-col gap-2 text-xs">
            <div className="flex items-center justify-between">
              <span className="text-muted-foreground">
                主业务库 (<code>DB_*</code>)
              </span>
              <Badge
                variant={
                  data?.databases?.main === "ok" ? "outline" : "secondary"
                }
                data-size="sm"
              >
                {isLoading
                  ? "检测中"
                  : isError
                    ? "异常"
                    : (data?.databases?.main ?? "未知")}
              </Badge>
            </div>
            <div className="flex items-center justify-between">
              <span className="text-muted-foreground">
                用友只读镜像库 (<code>DB_YS_MIRROR_*</code>)
              </span>
              <Badge
                variant={
                  data?.databases?.ys_mirror === "ok" ? "outline" : "secondary"
                }
                data-size="sm"
              >
                {isLoading
                  ? "检测中"
                  : isError
                    ? "异常"
                    : (data?.databases?.ys_mirror ?? "未知")}
              </Badge>
            </div>
          </CardContent>
        </Card>

        <Card>
          <CardHeader>
            <CardDescription className="flex items-center gap-1.5">
              <FolderArchive className="size-4 text-primary" />
              核心模块迁移进度
            </CardDescription>
            <CardTitle className="text-lg">
              已完成 {migratedCount} / {totalCount} 个门户路由
            </CardTitle>
            <CardAction>
              <Badge variant="outline" data-size="sm">
                {Math.round((migratedCount / totalCount) * 100)}%
              </Badge>
            </CardAction>
          </CardHeader>
          <CardContent className="text-xs text-muted-foreground">
            门户壳子与路由骨架已就绪，其余 4 个核心业务模块正按{" "}
            <code>AGENTS.md</code> 规范逐一脱钩迁移。
          </CardContent>
        </Card>
      </div>

      <div className="flex flex-col gap-3">
        <h2 className="text-base font-medium">核心业务模块迁移清单</h2>
        <div className="grid gap-4 sm:grid-cols-2 lg:grid-cols-3">
          {PORTAL_NAV_ITEMS.map((item) => {
            const Icon = item.icon;
            return (
              <Card key={item.path} size="sm">
                <CardHeader>
                  <div className="flex items-center gap-2">
                    <div className="flex size-8 items-center justify-center rounded-lg bg-accent text-accent-foreground">
                      <Icon className="size-4" />
                    </div>
                    <div>
                      <CardTitle>{item.label}</CardTitle>
                      <div className="font-mono text-xs text-muted-foreground">
                        {item.path}
                      </div>
                    </div>
                  </div>
                  <CardAction>
                    {item.migrated ? (
                      <Badge variant="default" data-size="sm">
                        <CheckCircle2 className="size-3" />
                        已就绪
                      </Badge>
                    ) : (
                      <Badge variant="secondary" data-size="sm">
                        <Clock className="size-3" />
                        待迁移
                      </Badge>
                    )}
                  </CardAction>
                </CardHeader>
                <CardContent className="flex-1 text-xs leading-relaxed text-muted-foreground">
                  <p>{item.description}</p>
                  {item.legacyDir && (
                    <p className="mt-2 truncate font-mono text-[11px]">
                      参考源：{item.legacyDir}
                    </p>
                  )}
                </CardContent>
                <CardFooter className="justify-between">
                  <span className="text-xs text-muted-foreground">
                    {item.migrated ? "当前工作台" : "占位路由已挂载"}
                  </span>
                  <Button
                    variant="ghost"
                    size="xs"
                    render={<Link to={item.path} />}
                  >
                    进入模块
                    <ArrowRight className="size-3" />
                  </Button>
                </CardFooter>
              </Card>
            );
          })}
        </div>
      </div>
    </div>
  );
}
