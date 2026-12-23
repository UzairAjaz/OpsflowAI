import {
  AtSign,
  Image as ImageIcon,
  KeyRound,
  Loader2,
  MailCheck,
  RotateCcw,
  Save,
  ShieldCheck,
  Trash2,
  Upload,
  UserRound,
} from "lucide-react";
import { type FormEvent, useEffect, useMemo, useRef, useState } from "react";

import { useAuth } from "@/auth/auth-provider";
import { ErrorState } from "@/components/error-state";
import { UserAvatar } from "@/components/user-avatar";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { Card, CardContent, CardHeader, CardTitle } from "@/components/ui/card";
import { Input } from "@/components/ui/input";
import { Label } from "@/components/ui/label";
import { usePrincipal } from "@/hooks/use-principal";
import {
  useCancelEmailChange,
  useProfile,
  useRemoveAvatar,
  useRequestEmailChange,
  useUpdateProfile,
  useUploadAvatar,
} from "@/hooks/use-profile";
import { formatDateTime } from "@/lib/format";
import { errorMessage, notifyError, notifySuccess } from "@/lib/toast";

const CONTROL_CHARS = /[\x00-\x1f\x7f]/;
const MAX_AVATAR_BYTES = 1_048_576;
const ALLOWED_AVATAR_TYPES = new Set([
  "image/png",
  "image/jpeg",
  "image/webp",
]);

function normalizeName(value: string): string {
  return value.replace(/\s+/g, " ").trim();
}

function validateProfile(
  displayName: string,
  avatarUrl: string,
): { error: string | null; cleanedName: string; cleanedAvatar: string | null } {
  const cleanedName = normalizeName(displayName);
  if (!cleanedName) {
    return { error: "Display name is required.", cleanedName, cleanedAvatar: null };
  }
  if (cleanedName.length > 128) {
    return {
      error: "Display name must be 128 characters or fewer.",
      cleanedName,
      cleanedAvatar: null,
    };
  }
  if (CONTROL_CHARS.test(displayName)) {
    return {
      error: "Display name cannot contain control characters.",
      cleanedName,
      cleanedAvatar: null,
    };
  }
  if (cleanedName.includes("<") || cleanedName.includes(">")) {
    return {
      error: "Display name cannot contain angle brackets.",
      cleanedName,
      cleanedAvatar: null,
    };
  }
  const trimmedAvatar = avatarUrl.trim();
  if (!trimmedAvatar) {
    return { error: null, cleanedName, cleanedAvatar: null };
  }
  if (trimmedAvatar.length > 512) {
    return {
      error: "Avatar URL must be 512 characters or fewer.",
      cleanedName,
      cleanedAvatar: null,
    };
  }
  if (CONTROL_CHARS.test(trimmedAvatar) || /\s/.test(trimmedAvatar)) {
    return {
      error: "Avatar URL cannot contain whitespace or control characters.",
      cleanedName,
      cleanedAvatar: null,
    };
  }
  let parsed: URL;
  try {
    parsed = new URL(trimmedAvatar);
  } catch {
    return {
      error: "Enter a valid avatar URL.",
      cleanedName,
      cleanedAvatar: null,
    };
  }
  if (parsed.protocol !== "https:") {
    return {
      error: "Avatar URL must use https://.",
      cleanedName,
      cleanedAvatar: null,
    };
  }
  if (!parsed.hostname) {
    return {
      error: "Avatar URL must include a hostname.",
      cleanedName,
      cleanedAvatar: null,
    };
  }
  if (parsed.username || parsed.password) {
    return {
      error: "Avatar URL cannot include embedded credentials.",
      cleanedName,
      cleanedAvatar: null,
    };
  }
  return { error: null, cleanedName, cleanedAvatar: trimmedAvatar };
}

export function ProfileSettingsPanel() {
  const principal = usePrincipal();
  const profile = useProfile();
  const updateProfile = useUpdateProfile();
  const uploadAvatar = useUploadAvatar();
  const removeAvatar = useRemoveAvatar();
  const requestEmailChange = useRequestEmailChange();
  const cancelEmailChange = useCancelEmailChange();
  const { updatePrincipal, changePassword } = useAuth();

  const source = useMemo(() => {
    if (profile.data) {
      return {
        user_id: profile.data.user_id,
        email: profile.data.email,
        display_name: profile.data.display_name ?? "",
        avatar_url: profile.data.avatar_url ?? "",
        avatar_source: profile.data.avatar_source,
        pending_email: profile.data.pending_email,
        pending_email_requested_at: profile.data.pending_email_requested_at,
        role: profile.data.role,
        created_at: profile.data.created_at,
        memberships: profile.data.memberships,
      };
    }
    if (principal.data) {
      return {
        user_id: principal.data.user_id ?? "",
        email: principal.data.email ?? principal.data.subject,
        display_name: principal.data.display_name ?? "",
        avatar_url: principal.data.avatar_url ?? "",
        avatar_source: (principal.data.avatar_url ? "url" : "initials") as
          | "url"
          | "upload"
          | "initials",
        pending_email: null as string | null,
        pending_email_requested_at: null as string | null,
        role: principal.data.role,
        created_at: null as string | null,
        memberships: principal.data.memberships ?? [],
      };
    }
    return null;
  }, [profile.data, principal.data]);

  const [displayName, setDisplayName] = useState("");
  const [avatarUrl, setAvatarUrl] = useState("");
  const [newEmail, setNewEmail] = useState("");
  const [emailPassword, setEmailPassword] = useState("");
  const [emailActionUrl, setEmailActionUrl] = useState<string | null>(null);
  const [currentPassword, setCurrentPassword] = useState("");
  const [newPassword, setNewPassword] = useState("");
  const [confirmPassword, setConfirmPassword] = useState("");
  const [changingPassword, setChangingPassword] = useState(false);
  const fileInputRef = useRef<HTMLInputElement>(null);

  useEffect(() => {
    if (!source) return;
    setDisplayName(source.display_name);
    setAvatarUrl(source.avatar_source === "url" ? source.avatar_url : "");
  }, [
    source?.user_id,
    source?.display_name,
    source?.avatar_url,
    source?.avatar_source,
  ]);

  if (profile.isLoading && !source) {
    return (
      <Card className="p-5">
        <div className="flex items-center gap-2 text-[12px] text-muted-foreground">
          <Loader2 className="h-3.5 w-3.5 animate-spin" />
          Loading profile…
        </div>
      </Card>
    );
  }

  if (profile.isError && !profile.data && !source) {
    return (
      <Card className="p-5">
        <ErrorState
          title="Profile unavailable"
          message={
            profile.error instanceof Error
              ? profile.error.message
              : "Could not load your profile."
          }
          onRetry={() => profile.refetch()}
        />
      </Card>
    );
  }

  if (!source) {
    return (
      <Card className="p-5 text-[12px] text-muted-foreground">
        No profile information is available for this session.
      </Card>
    );
  }

  if (!source.user_id) {
    return (
      <Card className="p-5 text-[12px] leading-5 text-muted-foreground">
        Profile editing is only available for signed-in user accounts. API-key
        and local development sessions cannot change a personal profile.
      </Card>
    );
  }

  const validation = validateProfile(displayName, avatarUrl);
  const cleanedCurrentName = source.display_name;
  const externalBase =
    source.avatar_source === "url" ? source.avatar_url : "";
  const cleanedExternalBase = externalBase || null;
  const uploadedAvatarUrl =
    source.avatar_source === "upload" ? source.avatar_url : null;
  const previewAvatarUrl =
    validation.cleanedAvatar ?? uploadedAvatarUrl ?? null;
  const dirty =
    validation.cleanedName !== cleanedCurrentName ||
    validation.cleanedAvatar !== cleanedExternalBase;
  const previewName = validation.cleanedName || source.email;

  async function handleSubmit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    if (validation.error) {
      notifyError(validation.error);
      return;
    }
    const body: { display_name?: string; avatar_url?: string | null } = {};
    if (validation.cleanedName !== cleanedCurrentName) {
      body.display_name = validation.cleanedName;
    }
    if (validation.cleanedAvatar !== cleanedExternalBase) {
      body.avatar_url = validation.cleanedAvatar;
    }
    if (!Object.keys(body).length) return;
    try {
      const updated = await updateProfile.mutateAsync(body);
      updatePrincipal({
        display_name: updated.display_name,
        avatar_url: updated.avatar_url,
      });
      setDisplayName(updated.display_name ?? "");
      setAvatarUrl(updated.avatar_source === "url" ? updated.avatar_url ?? "" : "");
      notifySuccess("Profile updated.");
    } catch (error) {
      notifyError(errorMessage(error));
    }
  }

  function handleReset() {
    setDisplayName(source?.display_name ?? "");
    setAvatarUrl(externalBase);
  }

  async function handleAvatarFile(file: File | undefined) {
    if (!file) return;
    if (!ALLOWED_AVATAR_TYPES.has(file.type)) {
      notifyError("Upload a PNG, JPEG, or WebP image.");
      return;
    }
    if (file.size > MAX_AVATAR_BYTES) {
      notifyError("Avatar image must be 1 MB or smaller.");
      return;
    }
    try {
      const updated = await uploadAvatar.mutateAsync(file);
      updatePrincipal({
        display_name: updated.display_name,
        avatar_url: updated.avatar_url,
      });
      notifySuccess("Profile photo updated.");
    } catch (error) {
      notifyError(errorMessage(error));
    }
  }

  async function handleRemovePhoto() {
    try {
      const updated = await removeAvatar.mutateAsync();
      updatePrincipal({
        display_name: updated.display_name,
        avatar_url: updated.avatar_url,
      });
      notifySuccess("Profile photo removed.");
    } catch (error) {
      notifyError(errorMessage(error));
    }
  }

  async function handleEmailChange(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    if (!newEmail.trim() || !emailPassword) {
      notifyError("Enter your new email and current password.");
      return;
    }
    try {
      const result = await requestEmailChange.mutateAsync({
        new_email: newEmail.trim(),
        current_password: emailPassword,
      });
      setEmailPassword("");
      setEmailActionUrl(result.action_url);
      notifySuccess(result.detail || "Verification link sent.");
    } catch (error) {
      notifyError(errorMessage(error));
    }
  }

  async function handleCancelEmailChange() {
    try {
      await cancelEmailChange.mutateAsync();
      setEmailActionUrl(null);
      setNewEmail("");
      notifySuccess("Pending email change cancelled.");
    } catch (error) {
      notifyError(errorMessage(error));
    }
  }

  async function handlePasswordChange(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    if (!currentPassword || !newPassword) {
      notifyError("Enter your current and new password.");
      return;
    }
    if (newPassword.length < 8) {
      notifyError("New password must be at least 8 characters.");
      return;
    }
    if (newPassword !== confirmPassword) {
      notifyError("New password and confirmation do not match.");
      return;
    }
    setChangingPassword(true);
    try {
      const response = await changePassword(currentPassword, newPassword);
      updatePrincipal({
        display_name: response.principal.display_name,
        avatar_url: response.principal.avatar_url,
      });
      setCurrentPassword("");
      setNewPassword("");
      setConfirmPassword("");
      notifySuccess("Password updated. Other sessions have been signed out.");
    } catch (error) {
      notifyError(errorMessage(error));
    } finally {
      setChangingPassword(false);
    }
  }

  const role = source.role
    ? source.role.replace(/^\w/, (c) => c.toUpperCase())
    : "Member";

  return (
    <div className="grid gap-4 lg:grid-cols-[minmax(0,1fr)_360px]">
      <Card>
        <CardHeader>
          <CardTitle className="flex items-center gap-2">
            <UserRound className="h-3.5 w-3.5 text-muted-foreground" />
            My profile
          </CardTitle>
          <p className="mt-1 text-[11px] leading-5 text-muted-foreground">
            Update how your name and avatar appear in the top bar and across
            workspaces. Your role is managed by workspace admins and cannot be
            changed here.
          </p>
        </CardHeader>
        <CardContent>
          <form onSubmit={handleSubmit} className="space-y-5">
            <div className="space-y-1.5">
              <Label htmlFor="profile-display-name">Display name</Label>
              <Input
                id="profile-display-name"
                value={displayName}
                onChange={(event) => setDisplayName(event.target.value)}
                maxLength={128}
                autoComplete="name"
                placeholder="Your name"
                aria-invalid={Boolean(validation.error)}
              />
              <p className="text-[11px] text-muted-foreground">
                1–128 characters. Shown in the top bar and audit attribution.
              </p>
            </div>

            <div className="space-y-1.5">
              <Label htmlFor="profile-avatar-url">
                Avatar URL{" "}
                <span className="font-normal text-muted-foreground">
                  (optional)
                </span>
              </Label>
              <Input
                id="profile-avatar-url"
                value={avatarUrl}
                onChange={(event) => setAvatarUrl(event.target.value)}
                maxLength={512}
                spellCheck={false}
                autoComplete="off"
                placeholder={
                  source.avatar_source === "upload"
                    ? "Using uploaded photo — paste an HTTPS URL to replace it"
                    : "https://www.gravatar.com/avatar/..."
                }
                aria-invalid={Boolean(validation.error)}
              />
              <p className="text-[11px] leading-5 text-muted-foreground">
                HTTPS image URL only (for example a Gravatar or GitHub avatar),
                or upload a photo below. Leave blank to use your initials.
                Broken images fall back to initials automatically.
              </p>
              <div className="flex flex-wrap items-center gap-2 pt-1">
                <input
                  ref={fileInputRef}
                  type="file"
                  accept="image/png,image/jpeg,image/webp"
                  className="sr-only"
                  onChange={(event) => {
                    const file = event.target.files?.[0];
                    event.target.value = "";
                    void handleAvatarFile(file);
                  }}
                />
                <Button
                  type="button"
                  variant="outline"
                  size="sm"
                  onClick={() => fileInputRef.current?.click()}
                  disabled={uploadAvatar.isPending || removeAvatar.isPending}
                >
                  {uploadAvatar.isPending ? (
                    <Loader2 className="h-3.5 w-3.5 animate-spin" />
                  ) : (
                    <Upload className="h-3.5 w-3.5" />
                  )}
                  {uploadAvatar.isPending ? "Uploading…" : "Upload photo"}
                </Button>
                {source.avatar_source === "upload" ? (
                  <Button
                    type="button"
                    variant="ghost"
                    size="sm"
                    onClick={() => void handleRemovePhoto()}
                    disabled={removeAvatar.isPending || uploadAvatar.isPending}
                  >
                    {removeAvatar.isPending ? (
                      <Loader2 className="h-3.5 w-3.5 animate-spin" />
                    ) : (
                      <Trash2 className="h-3.5 w-3.5" />
                    )}
                    Remove photo
                  </Button>
                ) : null}
                <span className="text-[10px] text-muted-foreground">
                  PNG, JPEG, or WebP up to 1 MB. Resized to 256×256 and metadata
                  stripped.
                </span>
              </div>
            </div>

            {validation.error ? (
              <p className="rounded-lg border border-critical/25 bg-critical/5 px-3 py-2 text-[11px] text-critical">
                {validation.error}
              </p>
            ) : null}

            <div className="flex flex-wrap items-center gap-2">
              <Button
                type="submit"
                disabled={
                  !dirty || Boolean(validation.error) || updateProfile.isPending
                }
              >
                {updateProfile.isPending ? (
                  <Loader2 className="h-3.5 w-3.5 animate-spin" />
                ) : (
                  <Save className="h-3.5 w-3.5" />
                )}
                {updateProfile.isPending ? "Saving…" : "Save changes"}
              </Button>
              <Button
                type="button"
                variant="outline"
                onClick={handleReset}
                disabled={!dirty || updateProfile.isPending}
              >
                <RotateCcw className="h-3.5 w-3.5" />
                Cancel
              </Button>
              {avatarUrl ? (
                <Button
                  type="button"
                  variant="ghost"
                  onClick={() => setAvatarUrl("")}
                  disabled={updateProfile.isPending}
                >
                  <Trash2 className="h-3.5 w-3.5" />
                  Clear avatar URL
                </Button>
              ) : null}
            </div>
          </form>
        </CardContent>
      </Card>

      <div className="space-y-4">
        <Card>
          <CardHeader>
            <CardTitle className="flex items-center gap-2">
              <ImageIcon className="h-3.5 w-3.5 text-muted-foreground" />
              Preview
            </CardTitle>
          </CardHeader>
          <CardContent>
            <div className="flex flex-col items-center rounded-xl border border-border/60 bg-surface/30 px-4 py-6 text-center">
              <UserAvatar
                name={previewName}
                avatarUrl={previewAvatarUrl}
                size="lg"
              />
              <p className="mt-3 max-w-full truncate text-[13px] font-medium text-foreground">
                {previewName}
              </p>
              <p className="mt-0.5 max-w-full truncate text-[11px] text-muted-foreground">
                {source.email}
              </p>
              <div className="mt-3 flex flex-wrap justify-center gap-1.5">
                <Badge variant="outline">{role}</Badge>
                {source.avatar_source === "upload" ? (
                  <Badge variant="ai">uploaded photo</Badge>
                ) : null}
                {source.created_at ? (
                  <Badge variant="outline">
                    Joined {formatDateTime(source.created_at)}
                  </Badge>
                ) : null}
              </div>
              {avatarUrl.trim() || source.avatar_source === "upload" ? (
                <p className="mt-3 text-[10px] leading-4 text-muted-foreground">
                  If the image fails to load, initials are shown instead.
                </p>
              ) : null}
            </div>
          </CardContent>
        </Card>

        <Card>
          <CardHeader>
            <CardTitle className="flex items-center gap-2">
              <ShieldCheck className="h-3.5 w-3.5 text-muted-foreground" />
              Account security
            </CardTitle>
          </CardHeader>
          <CardContent className="space-y-4 text-[11px]">
            <div className="space-y-2.5 rounded-lg border border-border/60 bg-surface/30 px-3 py-3">
              <div className="flex items-start gap-2.5">
                <AtSign className="mt-0.5 h-3.5 w-3.5 shrink-0 text-muted-foreground" />
                <div className="min-w-0 flex-1">
                  <p className="font-medium text-foreground">Email</p>
                  <p className="truncate text-muted-foreground">{source.email}</p>
                  {source.pending_email ? (
                    <div className="mt-2 space-y-1.5 rounded-md border border-warning/25 bg-warning/5 px-2 py-2">
                      <p className="flex items-center gap-1.5 text-warning">
                        <MailCheck className="h-3 w-3" />
                        Pending verification:{" "}
                        <span className="truncate font-medium">
                          {source.pending_email}
                        </span>
                      </p>
                      {source.pending_email_requested_at ? (
                        <p className="text-[10px] text-muted-foreground">
                          Requested{" "}
                          {formatDateTime(source.pending_email_requested_at)}
                        </p>
                      ) : null}
                      <Button
                        type="button"
                        variant="ghost"
                        size="xs"
                        onClick={() => void handleCancelEmailChange()}
                        disabled={cancelEmailChange.isPending}
                      >
                        Cancel pending change
                      </Button>
                    </div>
                  ) : null}
                </div>
              </div>
              <form onSubmit={handleEmailChange} className="space-y-2 border-t border-border/50 pt-2.5">
                <p className="text-[10px] font-medium uppercase tracking-[0.12em] text-muted-foreground">
                  Change email
                </p>
                <Input
                  type="email"
                  value={newEmail}
                  onChange={(event) => setNewEmail(event.target.value)}
                  placeholder="new@example.com"
                  autoComplete="email"
                  aria-label="New email"
                />
                <Input
                  type="password"
                  value={emailPassword}
                  onChange={(event) => setEmailPassword(event.target.value)}
                  placeholder="Current password"
                  autoComplete="current-password"
                  aria-label="Current password for email change"
                />
                <Button
                  type="submit"
                  variant="outline"
                  size="sm"
                  disabled={requestEmailChange.isPending}
                >
                  {requestEmailChange.isPending ? (
                    <Loader2 className="h-3.5 w-3.5 animate-spin" />
                  ) : (
                    <MailCheck className="h-3.5 w-3.5" />
                  )}
                  Send verification link
                </Button>
                {emailActionUrl ? (
                  <p className="text-[10px] leading-4 text-info">
                    Local mode:{" "}
                    <a
                      href={emailActionUrl}
                      target="_blank"
                      rel="noreferrer"
                      className="font-medium underline"
                    >
                      open verification link
                    </a>
                  </p>
                ) : null}
              </form>
            </div>

            <div className="space-y-2.5 rounded-lg border border-border/60 bg-surface/30 px-3 py-3">
              <div className="flex items-start gap-2.5">
                <KeyRound className="mt-0.5 h-3.5 w-3.5 shrink-0 text-muted-foreground" />
                <div className="min-w-0">
                  <p className="font-medium text-foreground">Password</p>
                  <p className="text-muted-foreground">
                    Roles are managed by workspace admins. Changing your
                    password signs out all other sessions; this session stays
                    signed in.
                  </p>
                </div>
              </div>
              <form onSubmit={handlePasswordChange} className="space-y-2 border-t border-border/50 pt-2.5">
                <Input
                  type="password"
                  value={currentPassword}
                  onChange={(event) => setCurrentPassword(event.target.value)}
                  placeholder="Current password"
                  autoComplete="current-password"
                  aria-label="Current password"
                />
                <Input
                  type="password"
                  value={newPassword}
                  onChange={(event) => setNewPassword(event.target.value)}
                  placeholder="New password (at least 12 characters)"
                  autoComplete="new-password"
                  aria-label="New password"
                />
                <Input
                  type="password"
                  value={confirmPassword}
                  onChange={(event) => setConfirmPassword(event.target.value)}
                  placeholder="Confirm new password"
                  autoComplete="new-password"
                  aria-label="Confirm new password"
                />
                <Button
                  type="submit"
                  variant="outline"
                  size="sm"
                  disabled={changingPassword}
                >
                  {changingPassword ? (
                    <Loader2 className="h-3.5 w-3.5 animate-spin" />
                  ) : (
                    <KeyRound className="h-3.5 w-3.5" />
                  )}
                  Update password
                </Button>
              </form>
            </div>
          </CardContent>
        </Card>
      </div>
    </div>
  );
}
