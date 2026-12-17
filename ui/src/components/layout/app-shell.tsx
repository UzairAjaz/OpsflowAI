import { Suspense, useEffect, useState } from "react";
import { Outlet, useLocation } from "react-router-dom";

import { CommandPalette } from "@/components/command-palette";
import { MobileNav } from "@/components/layout/mobile-nav";
import { Sidebar } from "@/components/layout/sidebar";
import { StatusBar } from "@/components/layout/status-bar";
import { Topbar } from "@/components/layout/topbar";
import { Spinner } from "@/components/ui/spinner";

const titles: Record<string, string> = {
  "/dashboard": "Overview",
  "/incidents": "Incidents",
  "/approvals": "Approvals",
  "/projects": "Projects",
  "/settings": "Settings",
  "/help": "Help & setup",
  "/onboarding": "Setup wizard",
  "/setup-complete": "Setup complete",
  "/audit": "Audit log",
};

export function AppShell() {
  const location = useLocation();
  const [commandOpen, setCommandOpen] = useState(false);
  const title = location.pathname.startsWith("/incidents/")
    ? "Incident workspace"
    : (titles[location.pathname] ?? "OpsFlow");

  useEffect(() => {
    function onKeyDown(event: KeyboardEvent) {
      if ((event.metaKey || event.ctrlKey) && event.key.toLowerCase() === "k") {
        event.preventDefault();
        setCommandOpen((open) => !open);
      }
    }
    window.addEventListener("keydown", onKeyDown);
    return () => window.removeEventListener("keydown", onKeyDown);
  }, []);

  return (
    <div className="flex min-h-screen bg-background">
      <Sidebar />
      <div className="flex min-w-0 flex-1 flex-col">
        <Topbar title={title} onOpenCommand={() => setCommandOpen(true)} />
        <MobileNav />
        <main className="flex-1 px-4 py-6 sm:px-6 lg:px-8 lg:py-8">
          <div className="mx-auto w-full max-w-[1560px] animate-fade-in">
            <Suspense
              fallback={
                <div className="flex min-h-[50vh] items-center justify-center">
                  <Spinner />
                </div>
              }
            >
              <Outlet />
            </Suspense>
          </div>
        </main>
        <StatusBar />
      </div>
      <CommandPalette open={commandOpen} onOpenChange={setCommandOpen} />
    </div>
  );
}
