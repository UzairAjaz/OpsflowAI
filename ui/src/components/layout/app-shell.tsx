import { Outlet, useLocation } from "react-router-dom";

import { MobileNav } from "@/components/layout/mobile-nav";
import { Sidebar } from "@/components/layout/sidebar";
import { Topbar } from "@/components/layout/topbar";

const titles: Record<string, string> = {
  "/dashboard": "Dashboard",
  "/incidents": "Incidents",
  "/approvals": "Approvals",
  "/settings": "Settings",
};

export function AppShell() {
  const location = useLocation();
  const title = location.pathname.startsWith("/incidents/")
    ? "Incident detail"
    : (titles[location.pathname] ?? "OpsFlow");

  return (
    <div className="flex min-h-screen bg-background">
      <Sidebar />
      <div className="flex min-w-0 flex-1 flex-col">
        <Topbar title={title} />
        <MobileNav />
        <main className="flex-1 px-4 py-6 sm:px-6 lg:px-8">
          <div className="mx-auto w-full max-w-[1400px]">
            <Outlet />
          </div>
        </main>
      </div>
    </div>
  );
}
