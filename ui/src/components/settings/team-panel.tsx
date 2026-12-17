import {
  MailPlus,
  ShieldCheck,
  Trash2,
  UserRound,
} from "lucide-react";
import { useState } from "react";

import { ConfirmDialog } from "@/components/confirm-dialog";
import { CopyButton } from "@/components/copy-button";
import { ErrorState } from "@/components/error-state";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { Card, CardContent, CardHeader, CardTitle } from "@/components/ui/card";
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
import { Select } from "@/components/ui/select";
import { Spinner } from "@/components/ui/spinner";
import { usePrincipal } from "@/hooks/use-principal";
import {
  useInviteMember,
  useRemoveMember,
  useRevokeInvitation,
  useTeamInvitations,
  useTeamMembers,
  useUpdateMemberRole,
} from "@/hooks/use-team";
import { formatDateTime, formatRelative } from "@/lib/format";
import { canManageWorkspace, roleRank } from "@/lib/permissions";
import { notifyError, notifySuccess } from "@/lib/toast";
import type { TeamInvitation, TeamMember, TeamRole } from "@/types/api";

const roleOptions: TeamRole[] = [
  "owner",
  "admin",
  "approver",
  "responder",
  "viewer",
];

function formatRole(role: TeamRole): string {
  return role.charAt(0).toUpperCase() + role.slice(1);
}

function roleBadge(role: TeamRole) {
  switch (role) {
    case "owner":
      return <Badge variant="ai">Owner</Badge>;
    case "admin":
      return <Badge variant="info">Admin</Badge>;
    case "approver":
      return <Badge variant="success">Approver</Badge>;
    case "responder":
      return <Badge variant="warning">Responder</Badge>;
    default:
      return <Badge variant="outline">Viewer</Badge>;
  }
}

export function TeamPanel() {
  const principal = usePrincipal();
  const members = useTeamMembers();
  const invite = useInviteMember();
  const revoke = useRevokeInvitation();
  const updateRole = useUpdateMemberRole();
  const removeMember = useRemoveMember();

  const [inviteOpen, setInviteOpen] = useState(false);
  const [inviteEmail, setInviteEmail] = useState("");
  const [inviteRole, setInviteRole] = useState<TeamRole>("viewer");
  const [createdInvitation, setCreatedInvitation] =
    useState<TeamInvitation | null>(null);
  const [removeTarget, setRemoveTarget] = useState<TeamMember | null>(null);
  const [roleChangeTarget, setRoleChangeTarget] = useState<{
    member: TeamMember;
    role: TeamRole;
  } | null>(null);

  const canManage = canManageWorkspace(principal.data?.role);
  const assignableRoles =
    principal.data?.role === "owner"
      ? roleOptions
      : roleOptions.filter((role) => role !== "owner");
  const invitations = useTeamInvitations(canManage);

  async function submitInvite() {
    if (!inviteEmail.trim()) {
      notifyError("Enter an email address.");
      return;
    }
    try {
      const result = await invite.mutateAsync({
        email: inviteEmail.trim(),
        role: inviteRole,
      });
      setCreatedInvitation(result);
      setInviteEmail("");
      setInviteRole("viewer");
      setInviteOpen(false);
      notifySuccess(
        result.email_sent
          ? "Invitation created and email sent."
          : "Invitation created. SMTP is not configured, so share the invite link manually.",
      );
    } catch (error) {
      notifyError(
        error instanceof Error ? error.message : "Could not create invitation.",
      );
    }
  }

  async function changeRole(member: TeamMember, role: TeamRole) {
    try {
      await updateRole.mutateAsync({ userId: member.user_id, role });
      notifySuccess(`Updated ${member.email} to ${role}.`);
    } catch (error) {
      notifyError(
        error instanceof Error ? error.message : "Could not update the role.",
      );
      throw error;
    }
  }

  function handleRoleSelect(member: TeamMember, role: TeamRole) {
    if (role === member.role) return;
    if (member.user_id === principal.data?.user_id) {
      setRoleChangeTarget({ member, role });
      return;
    }
    void changeRole(member, role).catch(() => undefined);
  }

  async function confirmRemove() {
    if (!removeTarget) return;
    try {
      await removeMember.mutateAsync(removeTarget.user_id);
      notifySuccess(`Removed ${removeTarget.email}.`);
      setRemoveTarget(null);
    } catch (error) {
      notifyError(
        error instanceof Error ? error.message : "Could not remove the member.",
      );
      throw error;
    }
  }

  async function revokeInvitation(invitation: TeamInvitation) {
    try {
      await revoke.mutateAsync(invitation.invitation_id);
      notifySuccess(`Revoked invitation for ${invitation.email}.`);
    } catch (error) {
      notifyError(
        error instanceof Error ? error.message : "Could not revoke invitation.",
      );
    }
  }

  return (
    <div className="space-y-4">
      <Card className="overflow-hidden">
        <CardHeader className="flex-row items-start justify-between space-y-0">
          <div>
            <CardTitle className="flex items-center gap-2">
              <UserRound className="h-3.5 w-3.5 text-muted-foreground" />
              Workspace members
            </CardTitle>
            <p className="mt-1 text-[11px] text-muted-foreground">
              People with access to this workspace. At least one owner is always
              required.
            </p>
          </div>
          {canManage ? (
            <Button size="sm" onClick={() => setInviteOpen(true)}>
              <MailPlus className="h-3.5 w-3.5" />
              Invite member
            </Button>
          ) : null}
        </CardHeader>
        <CardContent className="p-0">
          {members.isLoading ? (
            <div className="space-y-2 px-5 pb-5">
              {Array.from({ length: 3 }).map((_, index) => (
                <div
                  key={index}
                  className="h-14 animate-pulse rounded-lg bg-muted-foreground/10"
                />
              ))}
            </div>
          ) : members.isError ? (
            <div className="p-5">
              <ErrorState
                title="Members unavailable"
                message={
                  members.error instanceof Error
                    ? members.error.message
                    : "Could not load workspace members."
                }
                onRetry={() => members.refetch()}
              />
            </div>
          ) : (
            <div className="divide-y divide-border/50">
              {(members.data ?? []).map((member) => {
                const isSelf = member.user_id === principal.data?.user_id;
                const memberRoleOptions = assignableRoles.includes(member.role)
                  ? assignableRoles
                  : [member.role, ...assignableRoles];
                return (
                  <div
                    key={member.user_id}
                    className="flex flex-col gap-3 px-5 py-3.5 sm:flex-row sm:items-center sm:justify-between"
                  >
                    <div className="flex min-w-0 items-center gap-3">
                      <div className="flex h-9 w-9 shrink-0 items-center justify-center rounded-full border border-border/70 bg-surface text-[10px] font-semibold">
                        {(member.display_name || member.email)
                          .slice(0, 2)
                          .toUpperCase()}
                      </div>
                      <div className="min-w-0">
                        <div className="flex flex-wrap items-center gap-2">
                          <p className="truncate text-[12px] font-medium">
                            {member.display_name || member.email}
                          </p>
                          {isSelf ? (
                            <Badge variant="outline">You</Badge>
                          ) : null}
                          {roleBadge(member.role)}
                        </div>
                        <p className="mt-0.5 truncate text-[10px] text-muted-foreground">
                          {member.email} · joined {formatRelative(member.joined_at)}
                        </p>
                      </div>
                    </div>

                    <div className="flex items-center gap-2 sm:shrink-0">
                      {canManage ? (
                        <Select
                          value={member.role}
                          onChange={(event) =>
                            handleRoleSelect(
                              member,
                              event.target.value as TeamRole,
                            )
                          }
                          aria-label={`Role for ${member.email}`}
                          className="h-8 w-[130px] text-[11px]"
                          disabled={
                            updateRole.isPending ||
                            (member.role === "owner" &&
                              principal.data?.role !== "owner")
                          }
                        >
                          {memberRoleOptions.map((role) => (
                            <option key={role} value={role}>
                              {formatRole(role)}
                            </option>
                          ))}
                        </Select>
                      ) : null}
                      {canManage && !isSelf ? (
                        <Button
                          variant="ghost"
                          size="icon"
                          onClick={() => setRemoveTarget(member)}
                          title="Remove member"
                          aria-label={`Remove ${member.email}`}
                        >
                          <Trash2 className="h-3.5 w-3.5 text-muted-foreground" />
                        </Button>
                      ) : null}
                    </div>
                  </div>
                );
              })}
            </div>
          )}
        </CardContent>
      </Card>

      {canManage ? (
        <Card className="overflow-hidden">
          <CardHeader>
            <CardTitle className="flex items-center gap-2">
              <ShieldCheck className="h-3.5 w-3.5 text-muted-foreground" />
              Pending invitations
            </CardTitle>
            <p className="mt-1 text-[11px] text-muted-foreground">
              Invitation links expire after the configured window. Revoke a link
              if it was shared with the wrong person.
            </p>
          </CardHeader>
          <CardContent className="p-0">
            {invitations.isLoading ? (
              <div className="space-y-2 px-5 pb-5">
                <div className="h-10 animate-pulse rounded-lg bg-muted-foreground/10" />
                <div className="h-10 animate-pulse rounded-lg bg-muted-foreground/10" />
              </div>
            ) : invitations.isError ? (
              <div className="p-5">
                <ErrorState
                  title="Invitations unavailable"
                  message={
                    invitations.error instanceof Error
                      ? invitations.error.message
                      : "Could not load invitations."
                  }
                  onRetry={() => invitations.refetch()}
                />
              </div>
            ) : (invitations.data ?? []).length === 0 ? (
              <p className="px-5 pb-5 text-[11px] text-muted-foreground">
                No pending invitations.
              </p>
            ) : (
              <div className="divide-y divide-border/50">
                {(invitations.data ?? []).map((invitation) => (
                  <div
                    key={invitation.invitation_id}
                    className="flex items-center justify-between gap-3 px-5 py-3"
                  >
                    <div className="min-w-0">
                      <div className="flex flex-wrap items-center gap-2">
                        <p className="truncate text-[11px] font-medium">
                          {invitation.email}
                        </p>
                        {roleBadge(invitation.role)}
                      </div>
                      <p className="mt-0.5 text-[10px] text-muted-foreground">
                        Expires {formatDateTime(invitation.expires_at)}
                      </p>
                    </div>
                    <Button
                      variant="ghost"
                      size="sm"
                      onClick={() => void revokeInvitation(invitation)}
                      disabled={revoke.isPending}
                    >
                      Revoke
                    </Button>
                  </div>
                ))}
              </div>
            )}
          </CardContent>
        </Card>
      ) : null}

      {createdInvitation ? (
        <Card className="border-success/20 bg-success/[0.045] p-4">
          <div className="flex flex-wrap items-start justify-between gap-3">
            <div>
              <p className="text-[11px] font-medium">
                Invitation ready for {createdInvitation.email}
              </p>
              <p className="mt-1 text-[10px] text-muted-foreground">
                {createdInvitation.email_sent
                  ? "The invitation email was sent."
                  : "SMTP is not configured. Share this link securely."}
              </p>
            </div>
            {createdInvitation.invite_url ? (
              <div className="flex w-full items-center gap-2 sm:w-auto">
                <Input
                  readOnly
                  value={createdInvitation.invite_url}
                  className="h-8 min-w-0 font-mono text-[10px] sm:w-[330px]"
                />
                <CopyButton
                  value={createdInvitation.invite_url}
                  label="Copy invitation link"
                />
              </div>
            ) : null}
          </div>
        </Card>
      ) : null}

      <Dialog
        open={inviteOpen}
        onOpenChange={(open) => {
          setInviteOpen(open);
          if (!open) setInviteEmail("");
        }}
      >
        <DialogContent>
          <DialogHeader>
            <DialogTitle>Invite a workspace member</DialogTitle>
            <DialogDescription>
              The invitee receives a one-time link. Their email must match the
              invitation.
            </DialogDescription>
          </DialogHeader>
          <div className="space-y-4">
            <div className="space-y-1.5">
              <Label htmlFor="invite-email">Email</Label>
              <Input
                id="invite-email"
                type="email"
                value={inviteEmail}
                onChange={(event) => setInviteEmail(event.target.value)}
                placeholder="teammate@company.com"
                autoComplete="off"
              />
            </div>
            <div className="space-y-1.5">
              <Label htmlFor="invite-role">Role</Label>
              <Select
                id="invite-role"
                value={inviteRole}
                onChange={(event) =>
                  setInviteRole(event.target.value as TeamRole)
                }
              >
                {assignableRoles.map((role) => (
                  <option key={role} value={role}>
                    {role.charAt(0).toUpperCase() + role.slice(1)}
                  </option>
                ))}
              </Select>
            </div>
          </div>
          <DialogFooter>
            <Button
              variant="outline"
              onClick={() => setInviteOpen(false)}
              disabled={invite.isPending}
            >
              Cancel
            </Button>
            <Button onClick={() => void submitInvite()} disabled={invite.isPending}>
              {invite.isPending ? <Spinner /> : <MailPlus className="h-3.5 w-3.5" />}
              Create invitation
            </Button>
          </DialogFooter>
        </DialogContent>
      </Dialog>

      <ConfirmDialog
        open={Boolean(roleChangeTarget)}
        onOpenChange={(open) => {
          if (!open) setRoleChangeTarget(null);
        }}
        title="Change your own role?"
        description={
          roleChangeTarget
            ? `Your role will change from ${formatRole(
                roleChangeTarget.member.role,
              )} to ${formatRole(
                roleChangeTarget.role,
              )}. Your permissions in this workspace will update immediately.`
            : ""
        }
        confirmLabel={
          roleChangeTarget
            ? `Change to ${formatRole(roleChangeTarget.role)}`
            : "Change role"
        }
        destructive={
          roleChangeTarget
            ? roleRank(roleChangeTarget.role) <
              roleRank(roleChangeTarget.member.role)
            : false
        }
        pending={updateRole.isPending}
        onConfirm={async () => {
          if (!roleChangeTarget) return;
          await changeRole(roleChangeTarget.member, roleChangeTarget.role);
          setRoleChangeTarget(null);
        }}
      />

      <ConfirmDialog
        open={Boolean(removeTarget)}
        onOpenChange={(open) => {
          if (!open) setRemoveTarget(null);
        }}
        title="Remove workspace member?"
        description={
          removeTarget
            ? `${removeTarget.email} will lose access to this workspace immediately. Their refresh sessions will be revoked.`
            : ""
        }
        confirmLabel="Remove member"
        destructive
        pending={removeMember.isPending}
        onConfirm={confirmRemove}
      />
    </div>
  );
}
