import { NavLink } from "react-router-dom";

import { cn } from "@/lib/utils";

const items = [
  { label: "Dashboard", to: "/dashboard" },
  { label: "Incidents", to: "/incidents" },
  { label: "Approvals", to: "/approvals" },
  { label: "Settings", to: "/settings" },
];

export function MobileNav() {
  return (
    <nav className="flex gap-1 overflow-x-auto border-b bg-card px-3 py-2 lg:hidden">
      {items.map((item) => (
        <NavLink
          key={item.to}
          to={item.to}
          className={({ isActive }) =>
            cn(
              "whitespace-nowrap rounded-md px-2.5 py-1.5 text-xs font-medium",
              isActive
                ? "bg-zinc-100 text-foreground"
                : "text-muted-foreground hover:text-foreground",
            )
          }
        >
          {item.label}
        </NavLink>
      ))}
    </nav>
  );
}
