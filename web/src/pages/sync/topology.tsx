import { Database } from "lucide-react";
import { Link, useNavigate } from "react-router";
import { Button } from "#components/ui/button";
import { SyncTopologyView } from "./SyncTopologyView";

export default function SyncTopologyPage() {
  const navigate = useNavigate();

  return (
    <div className="flex flex-col gap-4">
      <div className="flex flex-wrap items-start justify-between gap-3">
        <div className="space-y-1">
          <div className="text-xs font-medium text-muted-foreground">
            用友数据同步中心 › 全链路业财拓扑与工程治理
          </div>
          <h1 className="text-2xl font-semibold tracking-tight">
            业财工程拓扑视图
          </h1>
          <p className="text-xs text-muted-foreground">
            串联 6 大领域泳道与核心 YonSuite 同步单元，可视化呈现显式外键关联与易断链弱关联，支持一键跳转明细与异常台账。
          </p>
        </div>

        <Button variant="outline" size="sm" render={<Link to="/governance/ys-sync" />}>
          <Database className="size-3.5" />
          返回同步中心
        </Button>
      </div>

      <SyncTopologyView
        onOpenUnitRecords={(unitKey, domainGroup) => {
          const sp = new URLSearchParams({ tab: "records", unit: unitKey });
          if (domainGroup) sp.set("group", domainGroup);
          void navigate(`/governance/ys-sync?${sp.toString()}`);
        }}
        onOpenUnitAnomalies={(unitKey) => {
          const sp = new URLSearchParams({
            tab: "anomalies",
            anomalyUnit: unitKey,
            anomalyStatus: "open",
          });
          void navigate(`/governance/ys-sync?${sp.toString()}`);
        }}
      />
    </div>
  );
}
