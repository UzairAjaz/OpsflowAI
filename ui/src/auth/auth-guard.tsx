import { Navigate, Outlet, useLocation } from "react-router-dom";

import { useAuth } from "@/auth/auth-provider";
import { OpsFlowLogo } from "@/components/brand/opsflow-logo";
import { Spinner } from "@/components/ui/spinner";

function AuthLoading() {
  return (
    <div className="flex min-h-screen items-center justify-center bg-background">
      <div className="flex flex-col items-center gap-3">
        <OpsFlowLogo variant="mark" markClassName="h-11" />
        <Spinner />
        <p className="text-[10px] font-medium uppercase tracking-[0.18em] text-muted-foreground">
          Restoring session
        </p>
      </div>
    </div>
  );
}

export function RequireAuth() {
  const { ready, isAuthenticated } = useAuth();
  const location = useLocation();

  if (!ready) return <AuthLoading />;
  if (!isAuthenticated) {
    return (
      <Navigate
        to="/login"
        replace
        state={{ from: `${location.pathname}${location.search}` }}
      />
    );
  }
  return <Outlet />;
}

export function PublicOnly({ redirectTo = "/dashboard" }: { redirectTo?: string }) {
  const { ready, isAuthenticated } = useAuth();
  if (!ready) return <AuthLoading />;
  if (isAuthenticated) return <Navigate to={redirectTo} replace />;
  return <Outlet />;
}
