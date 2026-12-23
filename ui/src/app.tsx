import { lazy } from "react";
import { Navigate, Route, Routes } from "react-router-dom";

import { PublicOnly, RequireAuth } from "@/auth/auth-guard";
import { AppShell } from "@/components/layout/app-shell";
import { ScrollToTop } from "@/components/layout/scroll-to-top";
import { AcceptInvitePage } from "@/pages/accept-invite-page";
import { ForgotPasswordPage } from "@/pages/forgot-password-page";
import { LoginPage } from "@/pages/login-page";
import { ResetPasswordPage } from "@/pages/reset-password-page";
import { SetupCompletePage } from "@/pages/setup-complete-page";
import { SignupPage } from "@/pages/signup-page";
import { VerifyEmailChangePage } from "@/pages/verify-email-change-page";
import { VerifyEmailPage } from "@/pages/verify-email-page";
import { WelcomePage } from "@/pages/welcome-page";

const DashboardPage = lazy(() =>
  import("@/pages/dashboard-page").then((module) => ({
    default: module.DashboardPage,
  })),
);
const IncidentsPage = lazy(() =>
  import("@/pages/incidents-page").then((module) => ({
    default: module.IncidentsPage,
  })),
);
const IncidentDetailPage = lazy(() =>
  import("@/pages/incident-detail-page").then((module) => ({
    default: module.IncidentDetailPage,
  })),
);
const ApprovalsPage = lazy(() =>
  import("@/pages/approvals-page").then((module) => ({
    default: module.ApprovalsPage,
  })),
);
const ProjectsPage = lazy(() =>
  import("@/pages/projects-page").then((module) => ({
    default: module.ProjectsPage,
  })),
);
const RepositoryHealthPage = lazy(() =>
  import("@/pages/repository-health-page").then((module) => ({
    default: module.RepositoryHealthPage,
  })),
);
const SettingsPage = lazy(() =>
  import("@/pages/settings-page").then((module) => ({
    default: module.SettingsPage,
  })),
);
const OnboardingPage = lazy(() =>
  import("@/pages/onboarding-page").then((module) => ({
    default: module.OnboardingPage,
  })),
);
const AuditPage = lazy(() =>
  import("@/pages/audit-page").then((module) => ({
    default: module.AuditPage,
  })),
);
const HelpPage = lazy(() =>
  import("@/pages/help-page").then((module) => ({
    default: module.HelpPage,
  })),
);
const NotFoundPage = lazy(() =>
  import("@/pages/not-found-page").then((module) => ({
    default: module.NotFoundPage,
  })),
);

export function App() {
  return (
    <>
      <ScrollToTop />
      <Routes>
        <Route path="/accept-invite" element={<AcceptInvitePage />} />
        <Route path="/verify-email" element={<VerifyEmailPage />} />
        <Route path="/verify-email-change" element={<VerifyEmailChangePage />} />

        <Route element={<PublicOnly />}>
          <Route path="/login" element={<LoginPage />} />
          <Route path="/forgot-password" element={<ForgotPasswordPage />} />
          <Route path="/reset-password" element={<ResetPasswordPage />} />
        </Route>
        <Route element={<PublicOnly redirectTo="/welcome" />}>
          <Route path="/signup" element={<SignupPage />} />
        </Route>

        <Route element={<RequireAuth />}>
          <Route path="/welcome" element={<WelcomePage />} />
          <Route element={<AppShell />}>
            <Route index element={<Navigate to="/dashboard" replace />} />
            <Route path="/setup-complete" element={<SetupCompletePage />} />
            <Route path="/dashboard" element={<DashboardPage />} />
            <Route path="/incidents" element={<IncidentsPage />} />
            <Route path="/incidents/:threadId" element={<IncidentDetailPage />} />
            <Route path="/approvals" element={<ApprovalsPage />} />
            <Route path="/projects" element={<ProjectsPage />} />
            <Route path="/repository-health" element={<RepositoryHealthPage />} />
            <Route path="/settings" element={<SettingsPage />} />
            <Route path="/onboarding" element={<OnboardingPage />} />
            <Route path="/audit" element={<AuditPage />} />
            <Route path="/help" element={<HelpPage />} />
            <Route path="*" element={<NotFoundPage />} />
          </Route>
        </Route>
      </Routes>
    </>
  );
}
