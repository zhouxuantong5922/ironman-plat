import {
  ArrowRight,
  BookOpen,
  Bot,
  ShieldCheck,
  Sparkles,
  Terminal,
} from "lucide-react";
import { Link } from "react-router";
import { useFdeDevTasksQuery, useFdeDevlogsQuery } from "../../api/fde";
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

const DIGITAL_EMPLOYEES = [
  {
    name: "销售跟单与催收数字员工",
    domain: "cockpit / receivables",
    status: "已协同",
    detail: "联动经营驾驶舱应收催收台账，生成多渠道标准化催收话术并留痕跟进。",
    to: "/sales/receivables",
  },
  {
    name: "采购比价与降本数字员工",
    domain: "analytics / supplier-prices",
    status: "已协同",
    detail: "监测采购/委外历史单价波动，自动定位高波动物料与同料多供应商差价。",
    to: "/finance/analytics?tab=supplier-prices",
  },
  {
    name: "工程 BOM 与 MRP 数字员工",
    domain: "mrp",
    status: "已协同",
    detail: "辅助 BOM 版本快照差异核对、MOQ 呆滞风险核算与净需求模拟。",
    to: "/purchase/mrp",
  },
  {
    name: "奇点 FDE 研发数字员工 (Runner)",
    domain: "fde_dev_tasks",
    status: "运行中",
    detail: "从网页创建研发工单、生成特性分支并幂等派发执行，自动沉淀按日研发日志。",
    to: "/lab/fde-tasks/dev-tasks",
  },
];

export default function DigitalHumanPage() {
  const { data: taskPage } = useFdeDevTasksQuery({ page: 1, page_size: 5 });
  const { data: devlogs } = useFdeDevlogsQuery();

  return (
    <div className="flex flex-col gap-6">
      <div className="flex flex-wrap items-start justify-between gap-3">
        <div className="flex flex-col gap-1.5">
          <div className="flex flex-wrap items-center gap-2">
            <h1 className="text-2xl font-semibold tracking-tight">
              数字员工中枢与奇点 FDE
            </h1>
            <Badge variant="secondary" data-size="sm">
              <ShieldCheck className="size-3" />
              红 / 黄 / 绿双域隔离
            </Badge>
          </div>
          <p className="text-sm text-muted-foreground">
            统一编排销售、采购、工程与奇点 FDE 四大数字员工，打通业务痛点申报、分支研发派发与按日研发日志闭环。
          </p>
        </div>

        <div className="flex items-center gap-2">
          <Button
            size="sm"
            variant="outline"
            render={<Link to="/lab/fde-tasks/dev-tasks?tab=devlogs" />}
          >
            <BookOpen className="size-3.5" />
            查看研发日志 ({devlogs?.total ?? 0})
          </Button>
          <Button
            size="sm"
            render={<Link to="/lab/fde-tasks/dev-tasks" />}
          >
            <Terminal className="size-3.5" />
            打开 FDE 研发工单台
            <ArrowRight className="size-3.5" />
          </Button>
        </div>
      </div>

      <div className="grid gap-4 sm:grid-cols-2 lg:grid-cols-4">
        <Card size="sm">
          <CardHeader>
            <CardDescription>FDE 研发任务总数</CardDescription>
            <CardTitle className="font-mono text-2xl">
              {taskPage?.meta.total ?? 0}
            </CardTitle>
          </CardHeader>
          <CardContent className="text-xs text-muted-foreground">
            支持 Idempotency-Key 防重复派发
          </CardContent>
        </Card>

        <Card size="sm">
          <CardHeader>
            <CardDescription>沉淀按日研发日志</CardDescription>
            <CardTitle className="font-mono text-2xl">
              {devlogs?.total ?? 0} 篇
            </CardTitle>
          </CardHeader>
          <CardContent className="text-xs text-muted-foreground">
            源自 docs/devlogs/*.md 实时检索
          </CardContent>
        </Card>

        <Card size="sm">
          <CardHeader>
            <CardDescription>已协同业务域</CardDescription>
            <CardTitle className="font-mono text-2xl">4 个</CardTitle>
          </CardHeader>
          <CardContent className="text-xs text-muted-foreground">
            驾驶舱 / 比价 / MRP / FDE Runner
          </CardContent>
        </Card>

        <Card size="sm">
          <CardHeader>
            <CardDescription>执行安全模式</CardDescription>
            <CardTitle className="text-lg">本地安全模拟</CardTitle>
          </CardHeader>
          <CardContent className="text-xs text-muted-foreground">
            未配置外网 Runner 时不发起外部 HTTP 请求
          </CardContent>
        </Card>
      </div>

      <div className="flex flex-col gap-3">
        <div className="flex items-center gap-2 text-base font-medium">
          <Sparkles className="size-4 text-primary" />
          <span>四大数字员工工作站</span>
        </div>
        <div className="grid gap-4 sm:grid-cols-2">
          {DIGITAL_EMPLOYEES.map((emp) => (
            <Card key={emp.name} size="sm">
              <CardHeader>
                <div className="flex items-center gap-2">
                  <div className="flex size-8 items-center justify-center rounded-lg bg-accent text-accent-foreground">
                    <Bot className="size-4" />
                  </div>
                  <div>
                    <CardTitle className="text-sm">{emp.name}</CardTitle>
                    <div className="font-mono text-xs text-muted-foreground">
                      {emp.domain}
                    </div>
                  </div>
                </div>
                <CardAction>
                  <Badge variant="outline" data-size="sm">
                    {emp.status}
                  </Badge>
                </CardAction>
              </CardHeader>
              <CardContent className="text-xs leading-relaxed text-muted-foreground">
                {emp.detail}
              </CardContent>
              <CardFooter className="justify-end">
                <Button size="xs" variant="ghost" render={<Link to={emp.to} />}>
                  进入工作站
                  <ArrowRight className="size-3" />
                </Button>
              </CardFooter>
            </Card>
          ))}
        </div>
      </div>
    </div>
  );
}
