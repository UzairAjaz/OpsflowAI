import {
  Activity,
  ArrowRight,
  CheckCircle2,
  FolderGit2,
  LayoutDashboard,
  LifeBuoy,
  Plus,
  RefreshCw,
  ScrollText,
  Search,
  Settings,
  ShieldAlert,
  Sparkles,
  SunMoon,
  TriangleAlert,
  type LucideIcon,
} from "lucide-react";
import { useEffect, useMemo, useRef, useState } from "react";
import { useNavigate } from "react-router-dom";
import { useQueryClient } from "@tanstack/react-query";

import {
  Dialog,
  DialogContent,
  DialogTitle,
} from "@/components/ui/dialog";
import { usePrincipal } from "@/hooks/use-principal";
import { canManageWorkspace } from "@/lib/permissions";
import { useTheme } from "@/theme/theme-provider";
import { cn } from "@/lib/utils";

type Command = {
  id: string;
  label: string;
  description?: string;
  group: "Navigate" | "Actions";
  icon: LucideIcon;
  keywords?: string;
  run: () => void;
};

type CommandPaletteProps = {
  open: boolean;
  onOpenChange: (open: boolean) => void;
};

export function CommandPalette({ open, onOpenChange }: CommandPaletteProps) {
  const navigate = useNavigate();
  const queryClient = useQueryClient();
  const { toggle } = useTheme();
  const principal = usePrincipal();
  const canManage = canManageWorkspace(principal.data?.role);
  const [query, setQuery] = useState("");
  const [activeIndex, setActiveIndex] = useState(0);
  const inputRef = useRef<HTMLInputElement>(null);

  const close = () => onOpenChange(false);

  const commands = useMemo<Command[]>(() => {
    const go = (path: string) => () => {
      navigate(path);
      close();
    };
    const items: Command[] = [
      {
        id: "overview",
        label: "Overview",
        description: "Mission control and system health",
        group: "Navigate",
        icon: LayoutDashboard,
        keywords: "dashboard home mission control",
        run: go("/dashboard"),
      },
      {
        id: "incidents",
        label: "Incidents",
        description: "Search, filter, and triage incidents",
        group: "Navigate",
        icon: TriangleAlert,
        keywords: "alerts errors triage",
        run: go("/incidents"),
      },
      {
        id: "approvals",
        label: "Approvals",
        description: "Review remediation and Draft PRs",
        group: "Navigate",
        icon: CheckCircle2,
        keywords: "review approve reject",
        run: go("/approvals"),
      },
      {
        id: "projects",
        label: "Projects",
        description: "Repository profiles and environment routing",
        group: "Navigate",
        icon: FolderGit2,
        keywords: "repository repo mapping routes",
        run: go("/projects"),
      },
      {
        id: "repository-health",
        label: "Repository health",
        description: "Proactive scans, findings, and Draft PRs",
        group: "Navigate",
        icon: Activity,
        keywords: "health agent scan secrets security dependencies tests findings",
        run: go("/repository-health"),
      },
      {
        id: "settings",
        label: "Settings",
        description: "Kill switches and integration health",
        group: "Navigate",
        icon: Settings,
        keywords: "kill switch health integrations",
        run: go("/settings"),
      },
      {
        id: "audit",
        label: "Audit log",
        description: "Tenant-scoped security and remediation history",
        group: "Navigate",
        icon: ScrollText,
        keywords: "audit events history security trail",
        run: go("/audit"),
      },
      {
        id: "help",
        label: "Help & setup",
        description: "AWS, GitHub, pipeline, security, and troubleshooting",
        group: "Navigate",
        icon: LifeBuoy,
        keywords: "docs documentation setup aws github support",
        run: go("/help"),
      },
      {
        id: "onboarding",
        label: "Setup wizard",
        description: "Connect a repository and AWS account",
        group: "Navigate",
        icon: Sparkles,
        keywords: "onboarding new workspace project wizard",
        run: go("/onboarding"),
      },
      {
        id: "add-project",
        label: "Add a project",
        description: "Connect a repository and first environment route",
        group: "Actions",
        icon: Plus,
        keywords: "new project repository connect",
        run: go("/projects?new=1"),
      },
      {
        id: "pause-fixes",
        label: "Review kill switches",
        description: "Pause or resume automated code fixes",
        group: "Actions",
        icon: ShieldAlert,
        keywords: "pause disable stop safety",
        run: go("/settings"),
      },
      {
        id: "refresh",
        label: "Refresh all data",
        description: "Invalidate every query and refetch",
        group: "Actions",
        icon: RefreshCw,
        keywords: "reload sync",
        run: () => {
          void queryClient.invalidateQueries();
          close();
        },
      },
      {
        id: "theme",
        label: "Toggle theme",
        description: "Switch between dark and light",
        group: "Actions",
        icon: SunMoon,
        keywords: "dark light appearance",
        run: () => {
          toggle();
          close();
        },
      },
    ];
    return canManage
      ? items
      : items.filter((command) => command.id !== "add-project");
  }, [navigate, queryClient, toggle, canManage]);

  const filtered = useMemo(() => {
    const term = query.trim().toLowerCase();
    if (!term) return commands;
    return commands.filter((command) =>
      `${command.label} ${command.description ?? ""} ${command.keywords ?? ""}`
        .toLowerCase()
        .includes(term),
    );
  }, [commands, query]);

  const searchCommand: Command | null = query.trim()
    ? {
        id: "search-incidents",
        label: `Search incidents for “${query.trim()}”`,
        description: "Open the incidents view with this search",
        group: "Actions",
        icon: Search,
        run: () => {
          navigate(`/incidents?q=${encodeURIComponent(query.trim())}`);
          close();
        },
      }
    : null;

  const rows = searchCommand ? [...filtered, searchCommand] : filtered;

  useEffect(() => {
    if (!open) {
      setQuery("");
      setActiveIndex(0);
    }
  }, [open]);

  useEffect(() => {
    setActiveIndex(0);
  }, [query]);

  useEffect(() => {
    if (!open) return;
    const timer = window.setTimeout(() => inputRef.current?.focus(), 20);
    return () => window.clearTimeout(timer);
  }, [open]);

  function runCommand(command: Command | undefined) {
    if (!command) return;
    command.run();
  }

  const groups: Array<{ name: Command["group"]; items: Array<{ command: Command; index: number }> }> = [];
  rows.forEach((command, index) => {
    const existing = groups.find((group) => group.name === command.group);
    if (existing) {
      existing.items.push({ command, index });
    } else {
      groups.push({ name: command.group, items: [{ command, index }] });
    }
  });

  return (
    <Dialog open={open} onOpenChange={onOpenChange}>
      <DialogContent className="top-[18%] max-w-xl translate-y-0 gap-0 overflow-hidden p-0">
        <DialogTitle className="sr-only">Command palette</DialogTitle>
        <div className="flex items-center gap-3 border-b border-border/70 px-4">
          <Search className="h-4 w-4 shrink-0 text-muted-foreground" />
          <input
            ref={inputRef}
            value={query}
            onChange={(event) => setQuery(event.target.value)}
            onKeyDown={(event) => {
              if (event.key === "ArrowDown") {
                event.preventDefault();
                setActiveIndex((index) => Math.min(index + 1, rows.length - 1));
              } else if (event.key === "ArrowUp") {
                event.preventDefault();
                setActiveIndex((index) => Math.max(index - 1, 0));
              } else if (event.key === "Enter") {
                event.preventDefault();
                runCommand(rows[activeIndex]);
              }
            }}
            placeholder="Search pages, incidents, or actions…"
            className="h-14 w-full flex-1 bg-transparent text-sm outline-none placeholder:text-muted-foreground/70"
            aria-label="Command palette search"
          />
          <kbd className="hidden rounded border border-border/70 bg-surface/70 px-1.5 py-0.5 font-mono text-[10px] text-muted-foreground sm:inline">
            ESC
          </kbd>
        </div>

        <div className="max-h-[min(420px,55vh)] overflow-y-auto p-2">
          {rows.length === 0 ? (
            <p className="px-3 py-8 text-center text-xs text-muted-foreground">
              No matching commands.
            </p>
          ) : (
            groups.map((group) => (
              <div key={group.name} className="mb-2 last:mb-0">
                <p className="px-3 py-1.5 text-[10px] font-medium uppercase tracking-[0.16em] text-muted-foreground/70">
                  {group.name}
                </p>
                {group.items.map(({ command, index }) => {
                  const Icon = command.icon;
                  return (
                    <button
                      key={command.id}
                      type="button"
                      onMouseEnter={() => setActiveIndex(index)}
                      onClick={() => runCommand(command)}
                      className={cn(
                        "flex w-full items-center gap-3 rounded-lg px-3 py-2.5 text-left transition-colors",
                        index === activeIndex
                          ? "bg-accent/70 text-foreground"
                          : "text-muted-foreground hover:bg-accent/40 hover:text-foreground",
                      )}
                    >
                      <span
                        className={cn(
                          "flex h-7 w-7 shrink-0 items-center justify-center rounded-md border border-border/70 bg-surface/60",
                          index === activeIndex && "border-primary/30 text-primary",
                        )}
                      >
                        <Icon className="h-3.5 w-3.5" />
                      </span>
                      <span className="min-w-0 flex-1">
                        <span className="block truncate text-[13px] font-medium">
                          {command.label}
                        </span>
                        {command.description ? (
                          <span className="mt-0.5 block truncate text-[11px] text-muted-foreground">
                            {command.description}
                          </span>
                        ) : null}
                      </span>
                      {index === activeIndex ? (
                        <ArrowRight className="h-3.5 w-3.5 shrink-0 text-muted-foreground" />
                      ) : null}
                    </button>
                  );
                })}
              </div>
            ))
          )}
        </div>

        <div className="flex items-center justify-between border-t border-border/70 bg-surface/40 px-3 py-2 text-[10px] text-muted-foreground">
          <span>Navigate with ↑ ↓</span>
          <span>Enter to run</span>
        </div>
      </DialogContent>
    </Dialog>
  );
}
