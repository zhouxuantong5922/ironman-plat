import { FileWarning, GitFork, ShieldCheck } from "lucide-react";
import { Link } from "react-router";
import { Button } from "#components/ui/button";
import { SyncAnomaliesTab } from "../sync/SyncAnomaliesTab";

export default function DataQualityPage() {
  return (
    <div className="flex flex-col gap-4">
      <div className="flex flex-wrap items-start justify-between gap-3">
        <div className="space-y-1">
          <div className="text-xs font-medium text-muted-foreground">
            7. 应用平台与数据治理 › ERP 数据校验与异常修复协同中心
          </div>
          <h1 className="flex items-center gap-2 text-2xl font-semibold tracking-tight">
            <ShieldCheck className="size-6 text-emerald-600" />
            ERP 数据校验与异常修复协同中心
          </h1>
          <p className="max-w-4xl text-xs leading-relaxed text-muted-foreground">
            集中纳管跨财务（未记账出库单、异常应收账期、有收入无成本）、营销/采购/仓储/制造（单据漏填项目编码、游离未立项编码、采购超预算红线）与工程（无 BOM 待补成本基准）的 8 类业财数据异常；实时追踪各部门与个人整改闭环率，并支持一键导出底层问题单据 CSV 及催办通知单直发业务人员尽快修复。
          </p>
        </div>

        <div className="flex flex-wrap items-center gap-2">
          <Button
            variant="outline"
            size="sm"
            render={<Link to="/purchase/bom-gate" />}
          >
            <FileWarning className="size-3.5 text-amber-600" />
            BOM 与项目编码门禁专项（按单行导出）
          </Button>
          <Button
            variant="outline"
            size="sm"
            render={<Link to="/platform/ys-sync?tab=governance" />}
          >
            <GitFork className="size-3.5" />
            用友同步与血缘拓扑
          </Button>
        </div>
      </div>

      <SyncAnomaliesTab />
    </div>
  );
}
