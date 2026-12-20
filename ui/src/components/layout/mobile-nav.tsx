import {
  Activity,
  FolderGit2,
  LayoutDashboard,
  LifeBuoy,
  ScrollText,
  Settings,
  ShieldCheck,
  TriangleAlert,
} from "lucide-react";
import { NavLink } from "react-router-dom";

import { cn } from "@/lib/utils";

const items = [
  { label: "Overview", to: "/dashboard", icon: LayoutDashboard },
  { label: "Incidents", to: "/incidents", icon: TriangleAlert },
  { label: "Approvals", to: "/approvals", icon: ShieldCheck },
  { label: "Projects", to: "/projects", icon: FolderGit2 },
  { label: "Health", to: "/repository-health", icon: Activity },
  { label: "Settings", to: "/settings", icon: Settings },
  { label: "Audit", to: "/audit", icon: ScrollText },
  { label: "Help", to: "/help", icon: LifeBuoy },
];

export function MobileNav() {
  return (
    <nav className="scrollbar-thin flex gap-1 overflow-x-auto border-b border-border/60 bg-background/80 px-3 py-2 backdrop-blur lg:hidden">
      {items.map((item) => {
        const Icon = item.icon;
        return (
          <NavLink
            key={item.to}
            to={item.to}
            className={({ isActive }) =>
              cn(
                "flex shrink-0 items-center gap-1.5 whitespace-nowrap rounded-lg px-2.5 py-1.5 text-[11px] font-medium transition-colors",
                isActive
                  ? "bg-primary/10 text-primary"
                  : "text-muted-foreground hover:bg-accent/40 hover:text-highlight",
              )
            }
          >
            <Icon className="h-3.5 w-3.5" />
            {item.label}
          </NavLink>
        );
      })}
    </nav>
  );
}
