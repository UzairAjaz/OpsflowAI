import { Download, ShieldAlert, Trash2 } from "lucide-react";
import { useState } from "react";
import { useNavigate } from "react-router-dom";

import { useAuth } from "@/auth/auth-provider";
import { ConfirmDialog } from "@/components/confirm-dialog";
import { Button } from "@/components/ui/button";
import { Card, CardContent, CardHeader, CardTitle } from "@/components/ui/card";
import { Input } from "@/components/ui/input";
import { Label } from "@/components/ui/label";
import { Spinner } from "@/components/ui/spinner";
import { usePrincipal } from "@/hooks/use-principal";
import { api } from "@/lib/api";
import { notifyError, notifySuccess } from "@/lib/toast";
import type { WorkspaceExport } from "@/types/api";

export function WorkspaceDataPanel() {
  const principal = usePrincipal();
  const { logout } = useAuth();
  const navigate = useNavigate();
  const [exporting, setExporting] = useState(false);
  const [deleting, setDeleting] = useState(false);
  const [confirmText, setConfirmText] = useState("");
  const [deleteOpen, setDeleteOpen] = useState(false);

  const canManage =
    principal.data?.role === "owner" || principal.data?.role === "admin";
  const canDelete = principal.data?.role === "owner";
  const workspaceName =
    principal.data?.memberships?.find(
      (membership) => membership.tenant_id === principal.data?.tenant_id,
    )?.name ?? principal.data?.tenant_id ?? "workspace";
  const slug =
    principal.data?.memberships?.find(
      (membership) => membership.tenant_id === principal.data?.tenant_id,
    )?.slug ?? principal.data?.tenant_id ?? "";

  async function exportWorkspace() {
    setExporting(true);
    try {
      const payload = await api.get<WorkspaceExport>("/api/v1/workspace/export");
      const blob = new Blob([JSON.stringify(payload, null, 2)], {
        type: "application/json",
      });
      const url = URL.createObjectURL(blob);
      const anchor = document.createElement("a");
      anchor.href = url;
      anchor.download = `opsflow-${slug || "workspace"}-export.json`;
      anchor.click();
      URL.revokeObjectURL(url);
      notifySuccess("Workspace export downloaded.");
    } catch (error) {
      notifyError(
        error instanceof Error ? error.message : "Could not export workspace.",
      );
    } finally {
      setExporting(false);
    }
  }

  async function deleteWorkspace() {
    setDeleting(true);
    try {
      await api.delete<{ status: string }>("/api/v1/workspace", {
        confirmation: confirmText.trim(),
      });
      notifySuccess("Workspace deleted. Signing out.");
      setDeleteOpen(false);
      await logout();
      navigate("/login", { replace: true });
    } catch (error) {
      notifyError(
        error instanceof Error ? error.message : "Could not delete workspace.",
      );
      throw error;
    } finally {
      setDeleting(false);
    }
  }

  return (
    <div className="space-y-4">
      <Card>
        <CardHeader>
          <CardTitle className="flex items-center gap-2">
            <Download className="h-3.5 w-3.5 text-muted-foreground" />
            Export workspace data
          </CardTitle>
          <p className="mt-1 text-[11px] text-muted-foreground">
            Download workspace metadata, members, projects, incidents, and the
            audit trail as JSON. Credentials are never included.
          </p>
        </CardHeader>
        <CardContent>
          <Button
            variant="outline"
            size="sm"
            onClick={() => void exportWorkspace()}
            disabled={!canManage || exporting}
          >
            {exporting ? <Spinner /> : <Download className="h-3.5 w-3.5" />}
            Download export
          </Button>
        </CardContent>
      </Card>

      <Card className="border-critical/25 bg-critical/[0.035]">
        <CardHeader>
          <CardTitle className="flex items-center gap-2 text-critical">
            <ShieldAlert className="h-3.5 w-3.5" />
            Danger zone
          </CardTitle>
          <p className="mt-1 text-[11px] leading-5 text-muted-foreground">
            Deleting <span className="font-medium text-foreground">{workspaceName}</span>{" "}
            disables every member, revokes refresh sessions, and blocks future
            access. Data is retained for the configured retention window.
          </p>
        </CardHeader>
        <CardContent className="space-y-3">
          {canDelete ? (
            <>
              <div className="space-y-1.5">
                <Label htmlFor="delete-workspace-confirm">
                  Type <span className="font-mono">{slug}</span> to confirm
                </Label>
                <Input
                  id="delete-workspace-confirm"
                  value={confirmText}
                  onChange={(event) => setConfirmText(event.target.value)}
                  placeholder={slug}
                  autoComplete="off"
                />
              </div>
              <Button
                variant="destructive"
                size="sm"
                onClick={() => setDeleteOpen(true)}
                disabled={deleting || confirmText.trim() !== slug || !slug}
              >
                {deleting ? <Spinner /> : <Trash2 className="h-3.5 w-3.5" />}
                Delete workspace
              </Button>
            </>
          ) : (
            <p className="text-[11px] text-muted-foreground">
              Only the workspace owner can delete a workspace.
            </p>
          )}
        </CardContent>
      </Card>

      <ConfirmDialog
        open={deleteOpen}
        onOpenChange={setDeleteOpen}
        title="Delete this workspace?"
        description={`This immediately disables memberships and revokes sessions for ${workspaceName}. This action cannot be undone from the UI.`}
        confirmLabel="Delete workspace"
        destructive
        pending={deleting}
        onConfirm={deleteWorkspace}
      />
    </div>
  );
}
