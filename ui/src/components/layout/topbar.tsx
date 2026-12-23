import { useIsFetching, useQueryClient } from "@tanstack/react-query";
import {
  ChevronDown,
  Command,
  LogOut,
  RefreshCw,
  Search,
  ShieldCheck,
} from "lucide-react";
import { useEffect, useRef, useState } from "react";
import { useNavigate } from "react-router-dom";

import { useAuth } from "@/auth/auth-provider";
import { OpsFlowLogo } from "@/components/brand/opsflow-logo";
import { ThemeToggle } from "@/components/theme-toggle";
import { UserAvatar } from "@/components/user-avatar";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { StatusDot, statusLabels } from "@/components/status-dot";
import { useHealth } from "@/hooks/use-health";
import { usePrincipal } from "@/hooks/use-principal";
import { formatLatency, formatRelative } from "@/lib/format";
import { cn } from "@/lib/utils";

function overallStatus(statuses: string[]) {
  if (!statuses.length) return "unknown";
  if (
    statuses.includes("down") ||
    statuses.includes("degraded") ||
    statuses.includes("unknown")
  ) {
    return "degraded";
  }
  return "ok";
}

const overallCopy: Record<string, string> = {
  ok: "Healthy",
  degraded: "Degraded",
  unknown: "Checking",
};

function issueLabel(status: string): string {
  if (status === "down") return "Unreachable";
  return statusLabels[status] ?? "Unknown";
}

type TopbarProps = {
  title: string;
  onOpenCommand: () => void;
};

export function Topbar({ title, onOpenCommand }: TopbarProps) {
  const { logout } = useAuth();
  const navigate = useNavigate();
  const queryClient = useQueryClient();
  const isFetching = useIsFetching();
  const health = useHealth();
  const principal = usePrincipal();
  const integrations = health.data?.integrations ?? [];
  const statuses = integrations.map((item) => item.status) ?? [];
  const hasHealthError = health.isError && !health.data;
  const overall = hasHealthError ? "degraded" : overallStatus(statuses);
  const attention = integrations.filter((item) => item.status !== "ok");
  const [healthOpen, setHealthOpen] = useState(false);
  const healthRef = useRef<HTMLDivElement>(null);
  const isMac =
    typeof navigator !== "undefined" &&
    /Mac|iPhone|iPad/.test(navigator.platform);

  useEffect(() => {
    function onPointerDown(event: MouseEvent) {
      if (
        healthRef.current &&
        !healthRef.current.contains(event.target as Node)
      ) {
        setHealthOpen(false);
      }
    }
    document.addEventListener("mousedown", onPointerDown);
    return () => document.removeEventListener("mousedown", onPointerDown);
  }, []);

  return (
    <header className="sticky top-0 z-30 flex h-14 shrink-0 items-center justify-between gap-3 border-b border-border/60 bg-background/80 px-4 backdrop-blur-xl sm:px-6 lg:px-8">
      <div className="flex min-w-0 items-center gap-2 text-sm">
        <OpsFlowLogo
          variant="mark"
          markClassName="h-6"
          className="lg:hidden"
        />
        <span className="hidden text-muted-foreground sm:inline">OpsFlow</span>
        <span className="hidden text-muted-foreground/40 sm:inline">/</span>
        <span className="truncate font-medium">{title}</span>
      </div>

      <div className="flex items-center gap-1.5">
        <button
          type="button"
          onClick={onOpenCommand}
          className="group hidden h-8 items-center gap-2 rounded-lg border border-border/70 bg-surface/50 px-3 text-[11px] text-muted-foreground transition-colors hover:border-border hover:bg-accent/40 hover:text-foreground sm:flex"
        >
          <Search className="h-3.5 w-3.5" />
          <span>Search or jump to…</span>
          <kbd className="ml-2 inline-flex items-center gap-0.5 rounded border border-border/70 bg-card px-1.5 py-0.5 font-mono text-[9px] text-muted-foreground">
            {isMac ? <Command className="h-2.5 w-2.5" /> : "Ctrl "}K
          </kbd>
        </button>
        <Button
          type="button"
          variant="ghost"
          size="icon"
          onClick={onOpenCommand}
          className="sm:hidden"
          aria-label="Open command palette"
        >
          <Search className="h-3.5 w-3.5" />
        </Button>

        <div className="relative" ref={healthRef}>
          <button
            type="button"
            onClick={() => setHealthOpen((open) => !open)}
            className="flex h-8 items-center gap-2 rounded-lg border border-transparent px-2 text-[11px] text-muted-foreground transition-colors hover:border-border/70 hover:bg-accent/40 hover:text-foreground"
            aria-label={`Integration health: ${overallCopy[overall]}`}
            aria-expanded={healthOpen}
            title={
              hasHealthError
                ? "Health checks unavailable"
                : attention.length
                  ? `${attention.map((item) => `${item.name}: ${issueLabel(item.status)}`).join(", ")}`
                  : "All integrations healthy"
            }
          >
            <StatusDot status={overall} />
            <span
              className={cn(
                "hidden md:inline",
                overall === "ok" && "text-success",
                overall === "degraded" && "text-warning",
              )}
            >
              {overallCopy[overall]}
            </span>
            <ChevronDown className="hidden h-3 w-3 md:inline" />
          </button>

          {healthOpen ? (
            <div className="absolute right-0 top-full z-50 mt-2 w-[310px] overflow-hidden rounded-xl border border-[color:var(--panel-border)] bg-popover p-2 text-popover-foreground shadow-panel">
              <div className="flex items-center justify-between px-2 py-1.5">
                <p className="text-[11px] font-medium">Integration health</p>
                <span className="text-[10px] text-muted-foreground">
                  {health.data?.checked_at
                    ? formatRelative(health.data.checked_at)
                    : health.isError
                      ? "unavailable"
                      : "pending"}
                </span>
              </div>

              {attention.length > 0 ? (
                <div className="mb-1 rounded-lg border border-warning/20 bg-warning/[0.06] px-2.5 py-2">
                  <p className="text-[10px] font-medium text-warning">
                    Needs attention
                  </p>
                  {attention.map((item) => (
                    <p
                      key={item.name}
                      className="mt-1 truncate text-[10px] text-muted-foreground"
                    >
                      <span className="font-medium text-foreground">
                        {item.name}: {issueLabel(item.status)}
                      </span>
                      {item.detail ? ` · ${item.detail}` : ""}
                    </p>
                  ))}
                </div>
              ) : null}

              <div className="space-y-0.5">
                {integrations.map((integration) => (
                  <div
                    key={integration.name}
                    className="flex items-center justify-between gap-3 rounded-lg px-2 py-2 hover:bg-accent/40"
                  >
                    <div className="flex min-w-0 items-center gap-2">
                      <StatusDot status={integration.status} />
                      <div className="min-w-0">
                        <p className="truncate text-[11px] font-medium">
                          {integration.name}
                        </p>
                        <p className="truncate text-[10px] text-muted-foreground">
                          {issueLabel(integration.status)} · {integration.detail}
                        </p>
                      </div>
                    </div>
                    <span className="shrink-0 font-mono text-[10px] text-muted-foreground">
                      {formatLatency(integration.latency_ms)}
                    </span>
                  </div>
                ))}
                {!health.data ? (
                  <p className="px-2 py-4 text-center text-[11px] text-muted-foreground">
                    {health.isLoading
                      ? "Checking integrations…"
                      : health.isError
                        ? health.error instanceof Error
                          ? health.error.message
                          : "Health check unavailable."
                        : "No health data."}
                  </p>
                ) : null}
              </div>
            </div>
          ) : null}
        </div>

        <Badge variant="outline" className="hidden lg:inline-flex">
          <ShieldCheck className="h-3 w-3" />
          Local
        </Badge>

        <Button
          type="button"
          variant="ghost"
          size="icon"
          aria-label="Refresh data"
          title="Refresh all data"
          onClick={() => queryClient.invalidateQueries()}
        >
          <RefreshCw
            className={cn("h-3.5 w-3.5", isFetching > 0 && "animate-spin")}
          />
        </Button>

        <ThemeToggle />

        <Button
          type="button"
          variant="ghost"
          size="icon"
          onClick={() => void logout()}
          title="Sign out"
          aria-label="Sign out"
        >
          <LogOut className="h-3.5 w-3.5" />
        </Button>

        <button
          type="button"
          onClick={() => navigate("/settings?tab=profile")}
          title="Profile settings"
          aria-label="Open profile settings"
          className="ml-1 flex items-center gap-2 rounded-lg border-l border-border/60 py-1 pl-2 pr-1.5 text-left transition-colors hover:bg-accent/50 focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-ring/50"
        >
          <UserAvatar
            name={
              principal.data?.display_name ??
              principal.data?.email ??
              principal.data?.subject
            }
            avatarUrl={principal.data?.avatar_url}
            size="sm"
          />
          <div className="hidden leading-tight md:block">
            <p className="max-w-[160px] truncate text-[11px] font-medium">
              {principal.data?.display_name ??
                principal.data?.email ??
                principal.data?.subject ??
                "Operator"}
            </p>
            <p className="max-w-[160px] truncate text-[9px] uppercase tracking-[0.12em] text-muted-foreground">
              {principal.data?.role ?? "viewer"}
            </p>
          </div>
        </button>
      </div>
    </header>
  );
}
