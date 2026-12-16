import { BrowserRouter, Navigate, Route, Routes } from "react-router";
import AppLayout from "./layouts/AppLayout";
import CockpitPage from "./pages/cockpit";
import ComingSoonPage from "./pages/ComingSoonPage";
import GrossMarginPage from "./pages/gross-margin";
import HomePage from "./pages/HomePage";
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
          <Route
            path="mrp"
            element={<ComingSoonPage title="MRP 与项目毛利" />}
          />
          <Route path="sync" element={<SyncPage />} />
          <Route path="sync/topology" element={<SyncTopologyPage />} />
          <Route path="*" element={<Navigate to="/" replace />} />
        </Route>
      </Routes>
    </BrowserRouter>
  );
}
