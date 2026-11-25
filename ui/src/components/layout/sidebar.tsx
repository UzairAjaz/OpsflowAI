import {
  Activity,
  AlertTriangle,
  CheckCircle2,
  LayoutDashboard,
  Settings,
} from "lucide-react";
import { NavLink } from "react-router-dom";

import { cn } from "@/lib/utils";

const navigation = [
  { label: "Dashboard", to: "/dashboard", icon: LayoutDashboard },
  { label: "Incidents", to: "/incidents", icon: AlertTriangle },
  { label: "Approvals", to: "/approvals", icon: CheckCircle2 },
];

const configure = [{ label: "Settings", to: "/settings", icon: Settings }];

function NavItem({
  to,
  label,
  icon: Icon,
}: {
  to: string;
  label: string;
  icon: typeof LayoutDashboard;
}) {
  return (
    <NavLink
      to={to}
      className={({ isActive }) =>
        cn(
          "flex h-8 items-center gap-2.5 rounded-md px-2.5 text-[13px] font-medium transition-colors",
          isActive
            ? "bg-zinc-100 text-foreground"
            : "text-muted-foreground hover:bg-zinc-50 hover:text-foreground",
        )
      }
    >
      <Icon className="h-4 w-4" />
      {label}
    </NavLink>
  );
}

export function Sidebar() {
  return (
    <aside className="sticky top-0 hidden h-screen w-[232px] shrink-0 flex-col border-r bg-card lg:flex">
      <div className="flex h-14 items-center gap-2.5 border-b px-5">
        <div className="flex h-7 w-7 items-center justify-center rounded-md bg-foreground text-background">
          <Activity className="h-3.5 w-3.5" />
        </div>
        <div className="leading-none">
          <p className="text-[13px] font-semibold tracking-tight">OpsFlow</p>
          <p className="mt-1 text-[9px] font-medium uppercase tracking-[0.2em] text-muted-foreground">
            AI
          </p>
        </div>
      </div>

      <div className="flex-1 overflow-y-auto px-3 py-4">
        <p className="px-2 pb-2 text-[10px] font-medium uppercase tracking-[0.14em] text-muted-foreground">
          Workspace
        </p>
        <nav className="space-y-0.5">
          {navigation.map((item) => (
            <NavItem key={item.to} {...item} />
          ))}
        </nav>

        <p className="px-2 pb-2 pt-6 text-[10px] font-medium uppercase tracking-[0.14em] text-muted-foreground">
          Configure
        </p>
        <nav className="space-y-0.5">
          {configure.map((item) => (
            <NavItem key={item.to} {...item} />
          ))}
        </nav>
      </div>

      <div className="border-t px-5 py-4">
        <p className="text-[11px] font-medium text-foreground">Local environment</p>
        <p className="mt-0.5 text-[11px] text-muted-foreground">
          Dev auth · v0.1.0
        </p>
      </div>
    </aside>
  );
}
