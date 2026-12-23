import {
  AtSign,
  Image as ImageIcon,
  Loader2,
  RotateCcw,
  Save,
  ShieldCheck,
  Trash2,
  UserRound,
} from "lucide-react";
import { type FormEvent, useEffect, useMemo, useState } from "react";

import { useAuth } from "@/auth/auth-provider";
import { ErrorState } from "@/components/error-state";
import { UserAvatar } from "@/components/user-avatar";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { Card, CardContent, CardHeader, CardTitle } from "@/components/ui/card";
import { Input } from "@/components/ui/input";
import { Label } from "@/components/ui/label";
import { usePrincipal } from "@/hooks/use-principal";
import { useProfile, useUpdateProfile } from "@/hooks/use-profile";
import { formatDateTime } from "@/lib/format";
import { errorMessage, notifyError, notifySuccess } from "@/lib/toast";

const CONTROL_CHARS = /[\x00-\x1f\x7f]/;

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
  const { updatePrincipal } = useAuth();

  const source = useMemo(() => {
    if (profile.data) {
      return {
        user_id: profile.data.user_id,
        email: profile.data.email,
        display_name: profile.data.display_name ?? "",
        avatar_url: profile.data.avatar_url ?? "",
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
        role: principal.data.role,
        created_at: null as string | null,
        memberships: principal.data.memberships ?? [],
      };
    }
    return null;
  }, [profile.data, principal.data]);

  const [displayName, setDisplayName] = useState("");
  const [avatarUrl, setAvatarUrl] = useState("");

  useEffect(() => {
    if (!source) return;
    setDisplayName(source.display_name);
    setAvatarUrl(source.avatar_url);
  }, [source?.user_id, source?.display_name, source?.avatar_url]);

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
  const cleanedCurrentAvatar = source.avatar_url || null;
  const dirty =
    validation.cleanedName !== cleanedCurrentName ||
    validation.cleanedAvatar !== cleanedCurrentAvatar;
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
    if (validation.cleanedAvatar !== cleanedCurrentAvatar) {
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
      setAvatarUrl(updated.avatar_url ?? "");
      notifySuccess("Profile updated.");
    } catch (error) {
      notifyError(errorMessage(error));
    }
  }

  function handleReset() {
    setDisplayName(source?.display_name ?? "");
    setAvatarUrl(source?.avatar_url ?? "");
  }

  const role = source.role ? source.role.replace(/^\w/, (c) => c.toUpperCase()) : "Member";

  return (
    <div className="grid gap-4 lg:grid-cols-[minmax(0,1fr)_320px]">
      <Card>
        <CardHeader>
          <CardTitle className="flex items-center gap-2">
            <UserRound className="h-3.5 w-3.5 text-muted-foreground" />
            My profile
          </CardTitle>
          <p className="mt-1 text-[11px] leading-5 text-muted-foreground">
            Update how your name and avatar appear in the top bar and across
            workspaces. Your email, role, and password are protected account
            settings and cannot be changed here.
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
                placeholder="https://www.gravatar.com/avatar/..."
                aria-invalid={Boolean(validation.error)}
              />
              <p className="text-[11px] leading-5 text-muted-foreground">
                HTTPS image URL only (for example a Gravatar or GitHub avatar).
                Leave blank to use your initials. Broken images fall back to
                initials automatically.
              </p>
            </div>

            {validation.error ? (
              <p className="rounded-lg border border-critical/25 bg-critical/5 px-3 py-2 text-[11px] text-critical">
                {validation.error}
              </p>
            ) : null}

            <div className="flex flex-wrap items-center gap-2">
              <Button
                type="submit"
                disabled={!dirty || Boolean(validation.error) || updateProfile.isPending}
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
                avatarUrl={validation.cleanedAvatar}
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
                {source.created_at ? (
                  <Badge variant="outline">
                    Joined {formatDateTime(source.created_at)}
                  </Badge>
                ) : null}
              </div>
              {avatarUrl.trim() ? (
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
              Account details
            </CardTitle>
          </CardHeader>
          <CardContent className="space-y-3 text-[11px]">
            <div className="flex items-start gap-2.5 rounded-lg border border-border/60 bg-surface/30 px-3 py-2.5">
              <AtSign className="mt-0.5 h-3.5 w-3.5 shrink-0 text-muted-foreground" />
              <div className="min-w-0">
                <p className="font-medium text-foreground">Email</p>
                <p className="truncate text-muted-foreground">{source.email}</p>
                <p className="mt-1 text-[10px] text-muted-foreground/80">
                  Email change requires verification and is not available yet.
                </p>
              </div>
            </div>
            <div className="flex items-start gap-2.5 rounded-lg border border-border/60 bg-surface/30 px-3 py-2.5">
              <ShieldCheck className="mt-0.5 h-3.5 w-3.5 shrink-0 text-muted-foreground" />
              <div className="min-w-0">
                <p className="font-medium text-foreground">Role &amp; password</p>
                <p className="text-muted-foreground">
                  Roles are managed by workspace admins. Password changes are
                  coming soon; use Forgot password in the meantime.
                </p>
              </div>
            </div>
          </CardContent>
        </Card>
      </div>
    </div>
  );
}
