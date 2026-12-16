import { BrowserRouter, Navigate, Route, Routes } from "react-router";
import AppLayout from "./layouts/AppLayout";
import AnalyticsPage from "./pages/analytics";
import CockpitPage from "./pages/cockpit";
import DigitalHumanPage from "./pages/digital-human";
import DevTasksPage from "./pages/digital-human/DevTasksPage";
import GrossMarginPage from "./pages/gross-margin";
import HomePage from "./pages/HomePage";
import MrpPage from "./pages/mrp";
import SyncPage from "./pages/sync";
import SyncTopologyPage from "./pages/sync/topology";

export default function App() {
  return (
    <BrowserRouter>
      <Routes>
        <Route element={<AppLayout />}>
          <Route index element={<HomePage />} />
          <Route path="cockpit" element={<CockpitPage />} />
          <Route path="gross-margin" element={<GrossMarginPage />} />
          <Route path="mrp" element={<MrpPage />} />
          <Route path="analytics" element={<AnalyticsPage />} />
          <Route path="digital-human" element={<DigitalHumanPage />} />
          <Route path="digital-human/dev-tasks" element={<DevTasksPage />} />
          <Route path="sync" element={<SyncPage />} />
          <Route path="sync/topology" element={<SyncTopologyPage />} />
          <Route path="*" element={<Navigate to="/" replace />} />
        </Route>
      </Routes>
    </BrowserRouter>
  );
}
