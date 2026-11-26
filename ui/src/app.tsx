import { Navigate, Route, Routes } from "react-router-dom";

import { AppShell } from "@/components/layout/app-shell";
import { ApprovalsPage } from "@/pages/approvals-page";
import { DashboardPage } from "@/pages/dashboard-page";
import { IncidentDetailPage } from "@/pages/incident-detail-page";
import { IncidentsPage } from "@/pages/incidents-page";
import { NotFoundPage } from "@/pages/not-found-page";
import { SettingsPage } from "@/pages/settings-page";

export function App() {
  return (
    <Routes>
      <Route element={<AppShell />}>
        <Route index element={<Navigate to="/dashboard" replace />} />
        <Route path="/dashboard" element={<DashboardPage />} />
        <Route path="/incidents" element={<IncidentsPage />} />
        <Route path="/incidents/:threadId" element={<IncidentDetailPage />} />
        <Route path="/approvals" element={<ApprovalsPage />} />
        <Route path="/settings" element={<SettingsPage />} />
        <Route path="*" element={<NotFoundPage />} />
      </Route>
    </Routes>
  );
}
