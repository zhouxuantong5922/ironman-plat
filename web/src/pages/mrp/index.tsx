import {
  AlertCircle,
  BookOpen,
  CheckCircle2,
  GitCompare,
  Layers,
  Lock,
  Play,
  RefreshCw,
  Settings2,
} from "lucide-react";
import { useState } from "react";
import { useRefreshMrpCacheMutation } from "../../api/mrp";
import { Alert, AlertDescription, AlertTitle } from "#components/ui/alert";
import { Button } from "#components/ui/button";
import { BomSnapshotsTab } from "./BomSnapshotsTab";
import { FormulaGuideDialog } from "./FormulaGuideDialog";
import { PoliciesTab } from "./PoliciesTab";
import { ProjectMarginsTab } from "./ProjectMarginsTab";
import { ReservationsTab } from "./ReservationsTab";
import { SimulationTab } from "./SimulationTab";

type MrpTabKey =
  | "margins"
  | "simulation"
  | "bom"
  | "policies"
  | "reservations";

export default function MrpPage() {
  const [activeTab, setActiveTab] = useState<MrpTabKey>("margins");
  const [formulaOpen, setFormulaOpen] = useState(false);
  const [simTargetCode, setSimTargetCode] = useState<string | undefined>(
    undefined,
  );
  const [cacheFeedback, setCacheFeedback] = useState<{
    type: "success" | "error";
    text: string;
  } | null>(null);

  const refreshCache = useRefreshMrpCacheMutation();

  const handleRefreshCache = async () => {
    setCacheFeedback(null);
    try {
      const res = await refreshCache.mutateAsync(false);
      setCacheFeedback({
        type: "success",
        text: `项目毛利缓存已重算刷新：扫描 ${res.scannedProjects} 个项目，更新 ${res.upsertedRows} 行（耗时 ${res.durationMs}ms）。`,
      });
    } catch (err) {
      setCacheFeedback({
        type: "error",
        text: err instanceof Error ? err.message : "缓存刷新失败",
      });
    }
  };

  return (
    <div className="flex flex-col gap-4">
      <div className="flex flex-wrap items-start justify-between gap-3">
        <div className="space-y-1">
          <div className="text-xs font-medium text-muted-foreground">
            L4 经营与供应链决策 › MRP 净需求模拟与三阶段项目毛利
          </div>
          <h1 className="text-2xl font-semibold tracking-tight">
            MRP 净需求模拟与项目毛利工作台
          </h1>
          <p className="max-w-4xl text-xs leading-relaxed text-muted-foreground">
            覆盖 5 大角色视角三阶段项目毛利穿透、BOM 版本快照与变更 Diff、物料 MOQ/MPQ 与专用件策略推断、库存软预留防挪用及 MRP 精准净需求采购模拟。
          </p>
        </div>

        <div className="flex flex-wrap items-center gap-2">
          <Button
            variant="outline"
            size="sm"
            onClick={() => setFormulaOpen(true)}
          >
            <BookOpen className="size-3.5" />
            公式与口径说明
          </Button>
          <Button
            variant="outline"
            size="sm"
            disabled={refreshCache.isPending}
            onClick={() => void handleRefreshCache()}
          >
            <RefreshCw
              className={`size-3.5 ${refreshCache.isPending ? "animate-spin" : ""}`}
            />
            {refreshCache.isPending ? "重算缓存中…" : "重算毛利缓存"}
          </Button>
        </div>
      </div>

      {cacheFeedback && (
        <Alert
          variant={cacheFeedback.type === "error" ? "destructive" : "default"}
        >
          {cacheFeedback.type === "error" ? (
            <AlertCircle />
          ) : (
            <CheckCircle2 />
          )}
          <AlertTitle>
            {cacheFeedback.type === "error" ? "缓存刷新失败" : "缓存刷新完成"}
          </AlertTitle>
          <AlertDescription>{cacheFeedback.text}</AlertDescription>
        </Alert>
      )}

      <div className="flex flex-wrap gap-1.5 border-b pb-2">
        {(
          [
            { key: "margins", label: "① 项目毛利工作台", icon: Layers },
            { key: "simulation", label: "② MRP 模拟与采购建议", icon: Play },
            { key: "bom", label: "③ BOM 关系与快照 Diff", icon: GitCompare },
            { key: "policies", label: "④ 物料策略管理", icon: Settings2 },
            { key: "reservations", label: "⑤ 物料软预留", icon: Lock },
          ] as const
        ).map((tab) => {
          const Icon = tab.icon;
          return (
            <Button
              key={tab.key}
              size="sm"
              variant={activeTab === tab.key ? "default" : "ghost"}
              onClick={() => setActiveTab(tab.key)}
            >
              <Icon className="size-3.5" />
              {tab.label}
            </Button>
          );
        })}
      </div>

      {activeTab === "margins" && (
        <ProjectMarginsTab
          onRunMrpForProject={(code) => {
            setSimTargetCode(code);
            setActiveTab("simulation");
          }}
        />
      )}

      {activeTab === "simulation" && (
        <SimulationTab initialTargetCode={simTargetCode} />
      )}

      {activeTab === "bom" && <BomSnapshotsTab />}

      {activeTab === "policies" && <PoliciesTab />}

      {activeTab === "reservations" && <ReservationsTab />}

      <FormulaGuideDialog
        open={formulaOpen}
        onClose={() => setFormulaOpen(false)}
      />
    </div>
  );
}
