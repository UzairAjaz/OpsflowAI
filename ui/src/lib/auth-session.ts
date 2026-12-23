import { API_BASE_URL } from "@/lib/api-config";
import { ApiError, normalizeDetail } from "@/lib/api-error";
import {
  clearAccessToken,
  getAccessToken,
  setAccessToken,
} from "@/lib/auth-store";
import type { AuthResponse } from "@/types/api";

const AUTH_BASE = `${API_BASE_URL}/api/v1/auth`;

let refreshInFlight: Promise<boolean> | null = null;

async function authRequest<T>(
  path: string,
  body: unknown,
  method: "POST" = "POST",
  authenticated = false,
): Promise<T> {
  const headers: Record<string, string> = {
    Accept: "application/json",
    "Content-Type": "application/json",
  };
  if (authenticated) {
    const token = getAccessToken();
    if (token) headers.Authorization = `Bearer ${token}`;
  }
  const url = path.startsWith("/api/") ? `${API_BASE_URL}${path}` : `${AUTH_BASE}${path}`;
  let response: Response;
  try {
    response = await fetch(url, {
      method,
      credentials: "include",
      headers,
      body: body === undefined ? undefined : JSON.stringify(body),
    });
  } catch {
    throw new ApiError(
      0,
      `Cannot reach the OpsFlow API at ${
        API_BASE_URL || window.location.origin
      }. Is it running?`,
    );
  }

  const text = await response.text();
  let payload: unknown = null;
  if (text) {
    try {
      payload = JSON.parse(text);
    } catch {
      payload = text;
    }
  }

  if (!response.ok) {
    const detail =
      payload && typeof payload === "object" && "detail" in payload
        ? normalizeDetail((payload as { detail: unknown }).detail)
        : normalizeDetail(payload);
    throw new ApiError(response.status, detail);
  }

  return payload as T;
}

function acceptAuthSession(response: AuthResponse): AuthResponse {
  setAccessToken(response.access_token);
  return response;
}

export async function loginRequest(
  email: string,
  password: string,
): Promise<AuthResponse> {
  const response = await authRequest<AuthResponse>("/login", {
    email,
    password,
  });
  return acceptAuthSession(response);
}

export async function signupRequest(input: {
  email: string;
  password: string;
  displayName: string;
  companyName: string;
}): Promise<AuthResponse> {
  const response = await authRequest<AuthResponse>("/signup", {
    email: input.email,
    password: input.password,
    display_name: input.displayName,
    company_name: input.companyName,
  });
  return acceptAuthSession(response);
}

export async function refreshSession(): Promise<boolean> {
  if (refreshInFlight) return refreshInFlight;

  refreshInFlight = (async () => {
    try {
      const response = await authRequest<AuthResponse>("/refresh", undefined);
      setAccessToken(response.access_token);
      return true;
    } catch {
      clearAccessToken();
      return false;
    } finally {
      refreshInFlight = null;
    }
  })();

  return refreshInFlight;
}

export async function acceptInvitationRequest(input: {
  token: string;
  password: string;
  displayName: string;
}): Promise<AuthResponse> {
  const response = await authRequest<AuthResponse>("/accept-invitation", {
    token: input.token,
    password: input.password,
    display_name: input.displayName,
  });
  return acceptAuthSession(response);
}

export async function forgotPasswordRequest(email: string): Promise<{
  status: string;
  detail: string;
  action_url: string | null;
}> {
  return authRequest("/forgot-password", { email });
}

export async function resetPasswordRequest(
  token: string,
  password: string,
): Promise<{ status: string; detail: string; action_url: string | null }> {
  return authRequest("/reset-password", { token, password });
}

export async function verifyEmailRequest(
  token: string,
): Promise<{ status: string; detail: string; action_url: string | null }> {
  return authRequest("/verify-email", { token });
}

export async function verifyEmailChangeRequest(
  token: string,
): Promise<{ status: string; detail: string; action_url: string | null }> {
  return authRequest("/verify-email-change", { token });
}

export async function changePasswordRequest(
  currentPassword: string,
  newPassword: string,
): Promise<AuthResponse> {
  const response = await authRequest<AuthResponse>(
    "/api/v1/users/me/password",
    { current_password: currentPassword, new_password: newPassword },
    "POST",
    true,
  );
  return acceptAuthSession(response);
}

export async function switchTenantRequest(
  tenantId: string,
): Promise<AuthResponse> {
  const switchOnce = () =>
    authRequest<AuthResponse>(
      "/switch-tenant",
      { tenant_id: tenantId },
      "POST",
      true,
    );
  try {
    return acceptAuthSession(await switchOnce());
  } catch (error) {
    if (error instanceof ApiError && error.status === 401) {
      const refreshed = await refreshSession();
      if (refreshed) {
        return acceptAuthSession(await switchOnce());
      }
    }
    throw error;
  }
}

export async function logoutRequest(): Promise<void> {
  try {
    await authRequest<{ status: string }>("/logout", {});
  } catch {
    // Local logout still clears the in-memory token and query cache.
  } finally {
    clearAccessToken();
  }
}
