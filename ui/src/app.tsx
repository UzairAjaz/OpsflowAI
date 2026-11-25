import { AlertTriangle, CheckCircle2 } from "lucide-react";
import { Navigate, Route, Routes } from "react-router-dom";

import { AppShell } from "@/components/layout/app-shell";
import { DashboardPage } from "@/pages/dashboard-page";
import { NotFoundPage } from "@/pages/not-found-page";
import { PlaceholderPage } from "@/pages/placeholder-page";
import { SettingsPage } from "@/pages/settings-page";

export function App() {
  return (
    <Routes>
      <Route element={<AppShell />}>
        <Route index element={<Navigate to="/dashboard" replace />} />
        <Route path="/dashboard" element={<DashboardPage />} />
        <Route
          path="/incidents"
          element={
            <PlaceholderPage
              title="Incidents"
              description="Track every alert from ingestion through verification."
              icon={AlertTriangle}
              message="Step 3 adds the incident table, filters, occurrence counts, and the full incident detail workspace."
            />
          }
        />
        <Route
          path="/approvals"
          element={
            <PlaceholderPage
              title="Approvals"
              description="Review remediation approvals and Draft PRs."
              icon={CheckCircle2}
              message="Step 3 adds the approval queue and wires approve/reject actions to the existing API."
            />
          }
        />
        <Route path="/settings" element={<SettingsPage />} />
        <Route path="*" element={<NotFoundPage />} />
      </Route>
    </Routes>
  );
}
