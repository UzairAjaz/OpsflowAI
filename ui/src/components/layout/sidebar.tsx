import {
  Check,
  ChevronDown,
  ChevronLeft,
  ChevronRight,
  FolderGit2,
  LayoutDashboard,
  LifeBuoy,
  Loader2,
  LogOut,
  Plus,
  ScrollText,
  Settings,
  ShieldCheck,
  TriangleAlert,
} from "lucide-react";
import { useEffect, useRef, useState, type FormEvent } from "react";
import { NavLink, useNavigate } from "react-router-dom";

import { useAuth } from "@/auth/auth-provider";
import { OpsFlowLogo } from "@/components/brand/opsflow-logo";
import { StatusDot, statusLabels } from "@/components/status-dot";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import {
  Dialog,
  DialogContent,
  DialogDescription,
  DialogFooter,
  DialogHeader,
  DialogTitle,
} from "@/components/ui/dialog";
import { Input } from "@/components/ui/input";
import { Label } from "@/components/ui/label";
import { useApprovals } from "@/hooks/use-approvals";
import { useHealth } from "@/hooks/use-health";
import { usePrincipal } from "@/hooks/use-principal";
import { notifyError, notifySuccess } from "@/lib/toast";
import { cn } from "@/lib/utils";
import type { MembershipSummary } from "@/types/api";

const navigation = [
  { label: "Overview", to: "/dashboard", icon: LayoutDashboard },
  { label: "Incidents", to: "/incidents", icon: TriangleAlert },
  { label: "Approvals", to: "/approvals", icon: ShieldCheck },
  { label: "Projects", to: "/projects", icon: FolderGit2 },
];

const configure = [
  { label: "Settings", to: "/settings", icon: Settings },
  { label: "Audit", to: "/audit", icon: ScrollText },
  { label: "Help", to: "/help", icon: LifeBuoy },
];

function overallStatus(statuses: string[]): string {
  if (!statuses.length) return "unknown";
  if (statuses.includes("down")) return "down";
  if (statuses.includes("degraded") || statuses.includes("unknown")) {
    return "degraded";
  }
  return "ok";
}

function workspaceInitials(name: string): string {
  const cleaned = name.trim();
  if (!cleaned) return "WS";
  const firstWord = cleaned.split(/\s+/)[0] ?? cleaned;
  return firstWord.slice(0, 2).toUpperCase();
}

function formatRole(role: string): string {
  return role.charAt(0).toUpperCase() + role.slice(1).toLowerCase();
}

function WorkspaceAvatar({
  name,
  logoUrl,
  size = "md",
}: {
  name: string;
  logoUrl?: string | null;
  size?: "sm" | "md";
}) {
  return (
    <div className="relative shrink-0">
      <div
        className={cn(
          "flex items-center justify-center overflow-hidden bg-primary font-bold tracking-[0.02em] text-primary-foreground shadow-[0_1px_0_hsl(var(--foreground)/0.18)_inset]",
          size === "sm"
            ? "h-6 w-6 rounded-md text-[9px]"
            : "h-8 w-8 rounded-[9px] text-[11px]",
        )}
      >
        {logoUrl ? (
          <img src={logoUrl} alt="" className="h-full w-full object-cover" />
        ) : (
          workspaceInitials(name)
        )}
      </div>
    </div>
  );
}

type NavItemProps = {
  to: string;
  label: string;
  icon: typeof LayoutDashboard;
  collapsed: boolean;
  badge?: number;
};

function NavItem({ to, label, icon: Icon, collapsed, badge }: NavItemProps) {
  return (
    <NavLink
      to={to}
      title={collapsed ? label : undefined}
      className={({ isActive }) =>
        cn(
          "group relative flex h-9 items-center gap-2.5 rounded-lg px-2.5 text-[13px] font-medium transition-colors",
          collapsed && "justify-center px-0",
          isActive
            ? "bg-primary/10 text-primary"
            : "text-muted-foreground hover:bg-accent/45 hover:text-highlight",
        )
      }
    >
      <Icon className="h-4 w-4 shrink-0" />
      {!collapsed ? <span className="truncate">{label}</span> : null}
      {!collapsed && badge ? (
        <Badge variant="warning" className="ml-auto px-1.5 py-0 text-[9px]">
          {badge}
        </Badge>
      ) : null}
    </NavLink>
  );
}

export function Sidebar() {
  const navigate = useNavigate();
  const [collapsed, setCollapsed] = useState(false);
  const [switcherOpen, setSwitcherOpen] = useState(false);
  const [switchingTenantId, setSwitchingTenantId] = useState<string | null>(
    null,
  );
  const [createOpen, setCreateOpen] = useState(false);
  const [newWorkspaceName, setNewWorkspaceName] = useState("");
  const [newWorkspaceDescription, setNewWorkspaceDescription] = useState("");
  const [workspaceNameError, setWorkspaceNameError] = useState("");
  const [creatingWorkspace, setCreatingWorkspace] = useState(false);
  const switcherRef = useRef<HTMLDivElement>(null);
  const { logout, switchWorkspace, createWorkspace } = useAuth();
  const approvals = useApprovals();
  const health = useHealth();
  const principal = usePrincipal();
  const overall = overallStatus(
    health.data?.integrations.map((item) => item.status) ?? [],
  );
  const pendingApprovals = approvals.data?.total ?? 0;
  const memberships = principal.data?.memberships ?? [];
  const activeMembership = memberships.find(
    (membership) => membership.tenant_id === principal.data?.tenant_id,
  );
  const workspaceLabel =
    activeMembership?.name ?? principal.data?.tenant_id ?? "Workspace";
  const workspaceName = principal.data ? workspaceLabel : "Workspace";
  const workspaceSubtitle = principal.data
    ? principal.data.email ?? principal.data.subject ?? null
    : "Loading workspace…";
  const workspaceRole = principal.data?.role ?? activeMembership?.role ?? null;
  const workspaceLogoUrl = activeMembership?.logo_url ?? null;
  const overallLabel = statusLabels[overall] ?? "Unknown";

  useEffect(() => {
    if (!switcherOpen) return;
    function handlePointerDown(event: MouseEvent) {
      if (
        switcherRef.current &&
        !switcherRef.current.contains(event.target as Node)
      ) {
        setSwitcherOpen(false);
      }
    }
    function handleKeyDown(event: KeyboardEvent) {
      if (event.key === "Escape") setSwitcherOpen(false);
    }
    document.addEventListener("mousedown", handlePointerDown);
    document.addEventListener("keydown", handleKeyDown);
    return () => {
      document.removeEventListener("mousedown", handlePointerDown);
      document.removeEventListener("keydown", handleKeyDown);
    };
  }, [switcherOpen]);

  async function handleSwitchWorkspace(membership: MembershipSummary) {
    if (switchingTenantId) return;
    if (membership.tenant_id === principal.data?.tenant_id) {
      setSwitcherOpen(false);
      return;
    }
    setSwitchingTenantId(membership.tenant_id);
    try {
      await switchWorkspace(membership.tenant_id);
      setSwitcherOpen(false);
      notifySuccess(`Switched to ${membership.name}.`);
      navigate("/dashboard");
    } catch (error) {
      notifyError(
        error instanceof Error ? error.message : "Could not switch workspaces.",
      );
    } finally {
      setSwitchingTenantId(null);
    }
  }

  function openCreateWorkspace() {
    setSwitcherOpen(false);
    setNewWorkspaceName("");
    setNewWorkspaceDescription("");
    setWorkspaceNameError("");
    setCreateOpen(true);
  }

  async function handleCreateWorkspace(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    const name = newWorkspaceName.trim();
    if (!name) {
      setWorkspaceNameError("Workspace name is required.");
      return;
    }
    setWorkspaceNameError("");
    setCreatingWorkspace(true);
    try {
      await createWorkspace({
        name,
        description: newWorkspaceDescription.trim() || undefined,
      });
      setCreateOpen(false);
      setNewWorkspaceName("");
      setNewWorkspaceDescription("");
      notifySuccess(`Workspace "${name}" created. You are now in it.`);
      navigate("/dashboard");
    } catch (error) {
      notifyError(
        error instanceof Error
          ? error.message
          : "Could not create the workspace.",
      );
    } finally {
      setCreatingWorkspace(false);
    }
  }

  function handleSignOut() {
    setSwitcherOpen(false);
    void logout();
  }

  return (
    <>
      <aside
        className={cn(
          "sticky top-0 z-40 hidden h-screen shrink-0 flex-col border-r border-[color:var(--panel-border)] bg-card/95 backdrop-blur-xl transition-[width] duration-200 lg:flex",
          collapsed ? "w-[76px]" : "w-[244px]",
        )}
      >
        <div
          className={cn(
            "flex h-14 items-center border-b border-border/60 px-3",
            collapsed ? "justify-center" : "justify-between px-4",
          )}
        >
          <div className="flex min-w-0 items-center">
            {collapsed ? (
              <OpsFlowLogo variant="mark" markClassName="h-7" />
            ) : (
              <OpsFlowLogo
                markClassName="h-[29px]"
                wordmarkClassName="text-[18px]"
              />
            )}
          </div>
          {!collapsed ? (
            <button
              type="button"
              onClick={() => setCollapsed(true)}
              className="rounded-md p-1 text-muted-foreground transition-colors hover:bg-accent/50 hover:text-foreground"
              aria-label="Collapse sidebar"
            >
              <ChevronLeft className="h-3.5 w-3.5" />
            </button>
          ) : null}
        </div>

        {collapsed ? (
          <button
            type="button"
            onClick={() => setCollapsed(false)}
            className="mx-auto mt-2 rounded-md p-1 text-muted-foreground transition-colors hover:bg-accent/50 hover:text-foreground"
            aria-label="Expand sidebar"
          >
            <ChevronRight className="h-3.5 w-3.5" />
          </button>
        ) : null}

        <div className="flex-1 overflow-y-auto px-2.5 py-4">
          {!collapsed ? (
            <p className="px-2 pb-2 font-mono text-[9px] font-medium uppercase tracking-[0.18em] text-muted-foreground/70">
              Workspace
            </p>
          ) : null}
          <nav className="space-y-0.5">
            {navigation.map((item) => (
              <NavItem
                key={item.to}
                {...item}
                collapsed={collapsed}
                badge={item.to === "/approvals" ? pendingApprovals : undefined}
              />
            ))}
          </nav>

          {!collapsed ? (
            <p className="px-2 pb-2 pt-6 font-mono text-[9px] font-medium uppercase tracking-[0.18em] text-muted-foreground/70">
              Configure
            </p>
          ) : (
            <div className="mx-2 my-4 h-px bg-border/60" />
          )}
          <nav className="space-y-0.5">
            {configure.map((item) => (
              <NavItem key={item.to} {...item} collapsed={collapsed} />
            ))}
          </nav>
        </div>

        <div
          ref={switcherRef}
          className={cn(
            "relative border-t border-border/60",
            collapsed ? "p-2" : "p-3",
          )}
        >
          {switcherOpen ? (
            <div
              role="menu"
              aria-label="Workspaces"
              className={cn(
                "absolute bottom-full z-50 mb-2 origin-bottom overflow-hidden rounded-xl border border-border/80 bg-card p-1.5 shadow-[var(--shadow-modal)] animate-scale-in",
                collapsed ? "left-2 w-[264px]" : "left-3 right-3",
              )}
            >
              <p className="px-2 pb-1.5 pt-1 font-mono text-[9px] font-medium uppercase tracking-[0.16em] text-muted-foreground/70">
                Workspaces
              </p>
              <div className="max-h-64 space-y-0.5 overflow-y-auto">
                {memberships.length === 0 ? (
                  <p className="px-2 py-2 text-[11px] text-muted-foreground">
                    No workspaces found.
                  </p>
                ) : (
                  memberships.map((membership) => {
                    const active =
                      membership.tenant_id === principal.data?.tenant_id;
                    const switching =
                      switchingTenantId === membership.tenant_id;
                    return (
                      <button
                        key={membership.tenant_id}
                        type="button"
                        role="menuitemradio"
                        aria-checked={active}
                        disabled={Boolean(switchingTenantId)}
                        onClick={() => void handleSwitchWorkspace(membership)}
                        className={cn(
                          "flex w-full items-center gap-2 rounded-lg px-2 py-1.5 text-left transition-colors focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-ring/50 disabled:opacity-60",
                          active
                            ? "bg-primary/10"
                            : "hover:bg-accent/60",
                        )}
                      >
                        <WorkspaceAvatar name={membership.name} size="sm" />
                        <span className="min-w-0 flex-1 truncate text-[12px] font-medium text-foreground">
                          {membership.name}
                        </span>
                        <span className="shrink-0 rounded-full border border-primary/20 bg-primary/10 px-1.5 py-[2px] text-[8px] font-semibold uppercase leading-none tracking-[0.1em] text-primary">
                          {formatRole(membership.role)}
                        </span>
                        {switching ? (
                          <Loader2 className="h-3.5 w-3.5 shrink-0 animate-spin text-primary" />
                        ) : active ? (
                          <Check className="h-3.5 w-3.5 shrink-0 text-primary" />
                        ) : null}
                      </button>
                    );
                  })
                )}
              </div>
              <div className="my-1.5 h-px bg-border/70" />
              <button
                type="button"
                role="menuitem"
                onClick={openCreateWorkspace}
                className="flex w-full items-center gap-2 rounded-lg px-2 py-2 text-left text-[12px] font-medium text-foreground transition-colors hover:bg-accent/60 focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-ring/50"
              >
                <span className="flex h-5 w-5 shrink-0 items-center justify-center rounded-md border border-border/70 bg-surface/60 text-muted-foreground">
                  <Plus className="h-3 w-3" />
                </span>
                Create New Workspace
              </button>
            </div>
          ) : null}

          {collapsed ? (
            <div className="group/footer flex flex-col items-center">
              <button
                type="button"
                onClick={() => setSwitcherOpen((open) => !open)}
                aria-haspopup="menu"
                aria-expanded={switcherOpen}
                aria-label={`Switch workspace. Current workspace: ${workspaceName}`}
                title={`${workspaceName} · ${overallLabel}`}
                className={cn(
                  "group/workspace relative flex h-10 w-10 cursor-pointer items-center justify-center rounded-xl border border-border/80 bg-surface/70 shadow-[0_1px_0_hsl(var(--foreground)/0.04)_inset,0_8px_24px_-18px_rgba(0,0,0,0.85)] transition-[background-color,border-color,box-shadow] duration-200 hover:border-primary/30 hover:bg-accent/70 hover:shadow-[0_0_0_1px_hsl(var(--primary)/0.08),0_10px_28px_-14px_hsl(var(--primary)/0.38)] focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-ring/50",
                  switcherOpen && "border-primary/35 bg-accent/70",
                )}
              >
                <WorkspaceAvatar name={workspaceName} logoUrl={workspaceLogoUrl} />
              </button>
              <button
                type="button"
                onClick={handleSignOut}
                title="Sign out"
                aria-label="Sign out"
                className="pointer-events-none mt-1.5 inline-flex h-7 w-7 translate-y-1 items-center justify-center rounded-lg text-muted-foreground opacity-0 transition-all duration-200 hover:bg-accent/50 hover:text-foreground focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-ring/50 group-hover/footer:pointer-events-auto group-hover/footer:translate-y-0 group-hover/footer:opacity-100 group-focus-within/footer:pointer-events-auto group-focus-within/footer:translate-y-0 group-focus-within/footer:opacity-100"
              >
                <LogOut className="h-3.5 w-3.5" />
              </button>
            </div>
          ) : (
            <div className="group/footer">
              <button
                type="button"
                onClick={() => setSwitcherOpen((open) => !open)}
                aria-haspopup="menu"
                aria-expanded={switcherOpen}
                aria-label={`Switch workspace. Current workspace: ${workspaceName}`}
                className={cn(
                  "group/workspace relative flex w-full min-w-0 cursor-pointer items-center gap-2.5 rounded-xl border border-border/80 bg-surface/70 p-2.5 text-left shadow-[0_1px_0_hsl(var(--foreground)/0.04)_inset,0_8px_24px_-18px_rgba(0,0,0,0.85)] backdrop-blur-sm transition-[background-color,border-color,box-shadow] duration-200 hover:border-primary/30 hover:bg-accent/70 hover:shadow-[0_0_0_1px_hsl(var(--primary)/0.08),0_10px_28px_-14px_hsl(var(--primary)/0.38)] focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-ring/50",
                  switcherOpen && "border-primary/35 bg-accent/70",
                )}
              >
                <WorkspaceAvatar name={workspaceName} logoUrl={workspaceLogoUrl} />
                <div className="min-w-0 flex-1">
                  <div className="flex min-w-0 items-center gap-1.5">
                    <p className="truncate text-[13px] font-medium leading-4 text-foreground">
                      {workspaceName}
                    </p>
                    {workspaceRole ? (
                      <span className="inline-flex shrink-0 items-center rounded-full border border-primary/25 bg-primary/10 px-1.5 py-[2px] text-[9px] font-semibold uppercase leading-none tracking-[0.12em] text-primary">
                        {workspaceRole.toUpperCase()}
                      </span>
                    ) : null}
                  </div>
                  {workspaceSubtitle ? (
                    <p
                      className="mt-1 truncate text-[11px] leading-4 text-muted-foreground/80"
                      title={workspaceSubtitle}
                    >
                      {workspaceSubtitle}
                    </p>
                  ) : null}
                </div>
                <ChevronDown
                  aria-hidden="true"
                  className={cn(
                    "h-3.5 w-3.5 shrink-0 text-muted-foreground transition-all duration-200 group-hover/workspace:rotate-180 group-hover/workspace:text-primary",
                    switcherOpen && "rotate-180 text-primary",
                  )}
                />
              </button>
              <div className="pointer-events-none mt-1.5 flex h-6 translate-y-1 items-center justify-between gap-2 px-1 opacity-0 transition-all duration-200 group-hover/footer:pointer-events-auto group-hover/footer:translate-y-0 group-hover/footer:opacity-100 group-focus-within/footer:pointer-events-auto group-focus-within/footer:translate-y-0 group-focus-within/footer:opacity-100">
                <div className="flex min-w-0 items-center gap-1.5 text-[10px] text-muted-foreground">
                  <StatusDot status={overall} />
                  <span
                    className={cn(
                      "truncate",
                      overall === "ok" && "text-success",
                      overall === "degraded" && "text-warning",
                      overall === "down" && "text-critical",
                    )}
                  >
                    {overallLabel}
                  </span>
                  <span className="text-border">·</span>
                  <span className="shrink-0 font-mono text-[10px] uppercase tracking-[0.12em] text-muted-foreground/80">
                    v0.1.0
                  </span>
                </div>
                <button
                  type="button"
                  onClick={handleSignOut}
                  title="Sign out"
                  aria-label="Sign out"
                  className="inline-flex h-6 w-6 shrink-0 items-center justify-center rounded-md text-muted-foreground transition-colors hover:bg-accent/50 hover:text-foreground focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-ring/50"
                >
                  <LogOut className="h-3.5 w-3.5" />
                </button>
              </div>
            </div>
          )}
        </div>
      </aside>

      <Dialog
        open={createOpen}
        onOpenChange={(open) => {
          if (creatingWorkspace) return;
          setCreateOpen(open);
          if (!open) {
            setWorkspaceNameError("");
          }
        }}
      >
        <DialogContent>
          <form onSubmit={handleCreateWorkspace} className="space-y-4">
            <DialogHeader>
              <DialogTitle>Create a new workspace</DialogTitle>
              <DialogDescription>
                Set up a separate workspace for another team or project. You
                will be added as its owner.
              </DialogDescription>
            </DialogHeader>
            <div className="space-y-1.5">
              <Label htmlFor="new-workspace-name">Workspace name</Label>
              <Input
                id="new-workspace-name"
                value={newWorkspaceName}
                onChange={(event) => {
                  setNewWorkspaceName(event.target.value);
                  if (workspaceNameError) setWorkspaceNameError("");
                }}
                placeholder="e.g., Acme Production"
                maxLength={128}
                disabled={creatingWorkspace}
                aria-invalid={Boolean(workspaceNameError)}
                autoComplete="off"
                autoFocus
              />
              {workspaceNameError ? (
                <p className="text-[11px] text-critical">{workspaceNameError}</p>
              ) : null}
            </div>
            <div className="space-y-1.5">
              <Label htmlFor="new-workspace-description">
                Description{" "}
                <span className="font-normal text-muted-foreground">
                  (optional)
                </span>
              </Label>
              <textarea
                id="new-workspace-description"
                value={newWorkspaceDescription}
                onChange={(event) =>
                  setNewWorkspaceDescription(event.target.value)
                }
                placeholder="What is this workspace for?"
                maxLength={500}
                rows={3}
                disabled={creatingWorkspace}
                className="flex min-h-[84px] w-full resize-none rounded-lg border border-input bg-background/60 px-3 py-2 text-sm text-foreground shadow-none transition-colors placeholder:text-muted-foreground/70 hover:border-border focus-visible:border-primary/50 focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-primary/20 disabled:cursor-not-allowed disabled:opacity-50"
              />
            </div>
            <DialogFooter>
              <Button
                type="button"
                variant="outline"
                onClick={() => setCreateOpen(false)}
                disabled={creatingWorkspace}
              >
                Cancel
              </Button>
              <Button type="submit" disabled={creatingWorkspace}>
                {creatingWorkspace ? (
                  <Loader2 className="h-3.5 w-3.5 animate-spin" />
                ) : (
                  <Plus className="h-3.5 w-3.5" />
                )}
                {creatingWorkspace ? "Creating…" : "Create workspace"}
              </Button>
            </DialogFooter>
          </form>
        </DialogContent>
      </Dialog>
    </>
  );
}
