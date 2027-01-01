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
import { useEffect, useMemo, useState } from "react";
import { useRefreshMrpCacheMutation } from "../../api/mrp";
import { useAuth } from "../../contexts/AuthContext";
import { usePortalView } from "../../contexts/PortalViewContext";
import { Alert, AlertDescription, AlertTitle } from "#components/ui/alert";
import { Button } from "#components/ui/button";
import { BomSnapshotsTab } from "./BomSnapshotsTab";
import { FormulaGuideDialog } from "./FormulaGuideDialog";
import { PoliciesTab } from "./PoliciesTab";
import { ProjectMarginsTab } from "./ProjectMarginsTab";
import { ReservationsTab } from "./ReservationsTab";
import { SimulationTab } from "./SimulationTab";

type MrpTabKey =
  | "simulation"
  | "bom"
  | "policies"
  | "reservations"
  | "margins";

const SENSITIVE_PRICE_ROLES = new Set([
  "admin",
  "it_admin",
  "exec",
  "executive",
  "purchase",
  "finance",
]);

export default function MrpPage() {
  const { user } = useAuth();
  const { role, effectiveRoleKeys, canSwitchRolePerspective } = usePortalView();

  // 严格按角色敏感底价权限控制：采购跟单/仓储/项目/车间/工程等无 sensitive_price_access 角色彻底隐藏毛利页签与重算毛利按钮
  const hasSensitivePriceAccess = useMemo(() => {
    if (canSwitchRolePerspective) {
      return SENSITIVE_PRICE_ROLES.has(role);
    }
    if (user?.is_admin) return true;
    const allRoles = [
      ...(user?.roles ?? []),
      ...(user?.effective_role_codes ?? []),
      ...effectiveRoleKeys,
    ].map((r) => r.trim().toLowerCase());
    return allRoles.some((r) => SENSITIVE_PRICE_ROLES.has(r));
  }, [canSwitchRolePerspective, role, user, effectiveRoleKeys]);

  // 默认 Tab 固定为算需齐套（simulation），与采购毛利彻底解耦
  const [activeTab, setActiveTab] = useState<MrpTabKey>("simulation");
  const [formulaOpen, setFormulaOpen] = useState(false);
  const [simTargetCode, setSimTargetCode] = useState<string | undefined>(
    undefined,
  );
  const [cacheFeedback, setCacheFeedback] = useState<{
    type: "success" | "error";
    text: string;
  } | null>(null);

  useEffect(() => {
    if (!hasSensitivePriceAccess && activeTab === "margins") {
      setActiveTab("simulation");
    }
  }, [hasSensitivePriceAccess, activeTab]);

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

  const tabs = useMemo(() => {
    const base: { key: MrpTabKey; label: string; icon: typeof Play }[] = [
      { key: "simulation", label: "① MRP 算需与齐套模拟", icon: Play },
      { key: "bom", label: "② BOM 关系与快照 Diff", icon: GitCompare },
      { key: "policies", label: "③ 物料策略管理", icon: Settings2 },
      { key: "reservations", label: "④ 物料软预留", icon: Lock },
    ];
    if (hasSensitivePriceAccess) {
      base.push({
        key: "margins",
        label: "⑤ 项目毛利透视（控本权限）",
        icon: Layers,
      });
    }
    return base;
  }, [hasSensitivePriceAccess]);

  return (
    <div className="flex flex-col gap-4">
      <div className="flex flex-wrap items-start justify-between gap-3">
        <div className="space-y-1">
          <div className="text-xs font-medium text-muted-foreground">
            采购与仓储域 › MRP 净需求模拟与项目物料齐套
          </div>
          <h1 className="text-2xl font-semibold tracking-tight">
            MRP 算需与齐套工作台
          </h1>
          <p className="max-w-4xl text-xs leading-relaxed text-muted-foreground">
            聚焦项目物料净需求模拟、BOM 版本快照与变更 Diff、MOQ/MPQ 与专用件策略维护及库存软预留防挪用（敏感毛利透视按岗位权限隔离）。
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
          {hasSensitivePriceAccess && (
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
          )}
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
        {tabs.map((tab) => {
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

      {activeTab === "simulation" && (
        <SimulationTab initialTargetCode={simTargetCode} />
      )}

      {activeTab === "bom" && <BomSnapshotsTab />}

      {activeTab === "policies" && <PoliciesTab />}

      {activeTab === "reservations" && <ReservationsTab />}

      {hasSensitivePriceAccess && activeTab === "margins" && (
        <ProjectMarginsTab
          onRunMrpForProject={(code) => {
            setSimTargetCode(code);
            setActiveTab("simulation");
          }}
        />
      )}

      <FormulaGuideDialog
        open={formulaOpen}
        onClose={() => setFormulaOpen(false)}
      />
    </div>
  );
}
