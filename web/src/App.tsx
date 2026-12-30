import {
  BrowserRouter,
  Navigate,
  Route,
  Routes,
  useLocation,
} from "react-router";
import { ALL_MENU_ITEMS } from "./config/menuManifest";
import { AuthProvider, RequireAuth } from "./contexts/AuthContext";
import { PortalViewProvider } from "./contexts/PortalViewContext";
import AppLayout from "./layouts/AppLayout";
import AnalyticsPage from "./pages/analytics";
import AuthCallbackPage from "./pages/auth/AuthCallbackPage";
import LoginPage from "./pages/auth/LoginPage";
import CockpitPage from "./pages/cockpit";
import DmsWorkspacePage from "./pages/dms/DmsWorkspacePage";
import DigitalHumanPage from "./pages/digital-human";
import DevTasksPage from "./pages/digital-human/DevTasksPage";
import GrossMarginPage from "./pages/gross-margin";
import HomePage from "./pages/HomePage";
import MrpPage from "./pages/mrp";
import MrpAuditPage from "./pages/mrp-audit";
import BlueprintPage from "./pages/portal/BlueprintPage";
import PlannedModulePage from "./pages/portal/PlannedModulePage";
import RbacMatrixPage from "./pages/portal/RbacMatrixPage";
import SandboxGalleryPage from "./pages/portal/SandboxGalleryPage";
import DigitalEmployeesOrgPage from "./pages/digital-employees";
import HelpDocsPage from "./pages/help";
import AiHubPage from "./pages/ai-hub";
import DataQualityPage from "./pages/data-quality";
import RequirementsPage from "./pages/requirements";
import RoadmapEvalPage from "./pages/roadmap";
import SyncPage from "./pages/sync";
import SyncTopologyPage from "./pages/sync/topology";
import EngineeringCadWorkbenchPage from "./pages/engineering/CadWorkbenchPage";
import EngineeringIntakePage from "./pages/engineering/IntakePage";
import EngineeringSelectionPocPage from "./pages/engineering/SelectionPocPage";
import EngineeringSopItpPage from "./pages/engineering/SopItpPage";
import EngineeringMaterialsPage from "./pages/engineering/MaterialsGovernancePage";
import EngineeringStandardsPage from "./pages/engineering/StandardsPage";

function RedirectPreservingSearch({ to }: { readonly to: string }) {
  const location = useLocation();
  return (
    <Navigate
      to={{ pathname: to, search: location.search, hash: location.hash }}
      replace
    />
  );
}

function LegacyCockpitRedirect() {
  const location = useLocation();
  const sp = new URLSearchParams(location.search);
  const isReceivables = sp.get("tab") === "receivables";
  if (isReceivables) {
    sp.delete("tab");
  }
  const qs = sp.toString();
  return (
    <Navigate
      to={{
        pathname: isReceivables ? "/sales/receivables" : "/sales/orders",
        search: qs ? `?${qs}` : "",
        hash: location.hash,
      }}
      replace
    />
  );
}

const PLANNED_ROUTES = ALL_MENU_ITEMS.filter(
  (it) => it.status === "PLANNED",
).map((it) => it.route.replace(/^\//, ""));

export default function App() {
  return (
    <BrowserRouter>
      <AuthProvider>
        <PortalViewProvider>
          <Routes>
            <Route path="/login" element={<LoginPage />} />
            <Route path="/auth/callback" element={<AuthCallbackPage />} />

            <Route element={<RequireAuth />}>
              <Route element={<AppLayout />}>
                {/* 门户入口：总览与权限蓝图 */}
                <Route index element={<HomePage />} />
                <Route path="blueprint" element={<BlueprintPage />} />
                <Route path="roadmap" element={<RoadmapEvalPage />} />
                <Route path="ai-hub" element={<AiHubPage />} />
                <Route path="requirements" element={<RequirementsPage />} />
                <Route path="help" element={<HelpDocsPage />} />
                <Route path="digital-employees" element={<DigitalEmployeesOrgPage />} />

                {/* 1. 销售域（已建设拆分模块） */}
                <Route
                  path="sales/orders"
                  element={<CockpitPage defaultTab="overview" />}
                />
                <Route
                  path="sales/receivables"
                  element={<CockpitPage defaultTab="receivables" />}
                />

                {/* 2. 工程技术域（方案/设计/BOM） */}
                <Route path="engineering/intake" element={<EngineeringIntakePage />} />
                <Route path="engineering/selection-poc" element={<EngineeringSelectionPocPage />} />
                <Route path="engineering/cad" element={<EngineeringCadWorkbenchPage />} />
                <Route path="engineering/bom-ecn" element={<MrpAuditPage />} />
                <Route path="engineering/materials" element={<EngineeringMaterialsPage />} />
                <Route path="engineering/sop-itp" element={<EngineeringSopItpPage />} />
                <Route path="engineering/standards" element={<EngineeringStandardsPage />} />

                {/* 3. 采购域（MRP 与毛利独立成项 + BOM 数据校验防呆） */}
                <Route path="purchase/mrp" element={<MrpPage />} />
                <Route
                  path="purchase/gross-margin"
                  element={<GrossMarginPage />}
                />
                <Route path="purchase/bom-gate" element={<MrpAuditPage />} />

                {/* 6. 财务与合规风控域 */}
                <Route path="finance/analytics" element={<AnalyticsPage />} />

                {/* 7. 工程文控与密级知识域 */}
                <Route path="assets/nas" element={<DmsWorkspacePage />} />

                {/* 8. 应用平台与数据治理 */}
                <Route path="platform/ys-sync" element={<SyncPage />} />
                <Route
                  path="platform/ys-sync/topology"
                  element={<SyncTopologyPage />}
                />
                <Route
                  path="platform/data-quality"
                  element={<DataQualityPage />}
                />
                <Route path="platform/rbac" element={<RbacMatrixPage />} />

                {/* 9. FDE 实验室与孵化沙盒 */}
                <Route path="lab/fde-tasks" element={<DigitalHumanPage />} />
                <Route
                  path="lab/fde-tasks/dev-tasks"
                  element={<DevTasksPage />}
                />
                <Route path="lab/sandbox" element={<SandboxGalleryPage />} />

                {/* 所有待建设（PLANNED）模块统一挂载置灰规划说明页 */}
                {PLANNED_ROUTES.map((relPath) => (
                  <Route
                    key={relPath}
                    path={relPath}
                    element={<PlannedModulePage />}
                  />
                ))}

                {/* 旧版路由平滑兼容重定向（确保历史书签与内部跳转零断链） */}
                <Route path="cockpit" element={<LegacyCockpitRedirect />} />
                <Route
                  path="mrp"
                  element={<RedirectPreservingSearch to="/purchase/mrp" />}
                />
                <Route
                  path="gross-margin"
                  element={
                    <RedirectPreservingSearch to="/purchase/gross-margin" />
                  }
                />
                <Route
                  path="mrp-audit"
                  element={<RedirectPreservingSearch to="/purchase/bom-gate" />}
                />
                <Route
                  path="mrp-gate"
                  element={<RedirectPreservingSearch to="/purchase/bom-gate" />}
                />
                <Route
                  path="analytics"
                  element={
                    <RedirectPreservingSearch to="/finance/analytics" />
                  }
                />
                <Route
                  path="digital-human"
                  element={<RedirectPreservingSearch to="/lab/fde-tasks" />}
                />
                <Route
                  path="digital-human/dev-tasks"
                  element={
                    <RedirectPreservingSearch to="/lab/fde-tasks/dev-tasks" />
                  }
                />
                <Route
                  path="governance/ys-sync"
                  element={<RedirectPreservingSearch to="/platform/ys-sync" />}
                />
                <Route
                  path="governance/ys-sync/topology"
                  element={
                    <RedirectPreservingSearch to="/platform/ys-sync/topology" />
                  }
                />
                <Route
                  path="sync"
                  element={<RedirectPreservingSearch to="/platform/ys-sync" />}
                />
                <Route
                  path="sync/topology"
                  element={
                    <RedirectPreservingSearch to="/platform/ys-sync/topology" />
                  }
                />

                <Route path="*" element={<Navigate to="/" replace />} />
              </Route>
            </Route>
          </Routes>
        </PortalViewProvider>
      </AuthProvider>
    </BrowserRouter>
  );
}
