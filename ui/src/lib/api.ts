import { API_BASE_URL } from "@/lib/api-config";
import { ApiError, normalizeDetail } from "@/lib/api-error";
import {
  clearAccessToken,
  getAccessToken,
  notifyAuthExpired,
} from "@/lib/auth-store";
import { refreshSession } from "@/lib/auth-session";

const API_KEY = import.meta.env.VITE_API_KEY as string | undefined;

const NO_REFRESH_PATHS = [
  "/api/v1/auth/login",
  "/api/v1/auth/signup",
  "/api/v1/auth/refresh",
  "/api/v1/auth/logout",
  "/api/v1/auth/switch-tenant",
];

async function request<T>(
  path: string,
  init?: RequestInit,
  allowRefresh = true,
): Promise<T> {
  const headers = new Headers(init?.headers);
  headers.set("Accept", "application/json");
  if (init?.body && !headers.has("Content-Type")) {
    headers.set("Content-Type", "application/json");
  }

  const token = getAccessToken();
  if (token) {
    headers.set("Authorization", `Bearer ${token}`);
  }
  if (API_KEY) {
    headers.set("X-API-Key", API_KEY);
  }

  let response: Response;
  try {
    response = await fetch(`${API_BASE_URL}${path}`, {
      ...init,
      headers,
      credentials: "include",
    });
  } catch {
    throw new ApiError(
      0,
      `Cannot reach the OpsFlow API at ${
        API_BASE_URL || window.location.origin
      }. Is it running?`,
    );
  }

  if (
    response.status === 401 &&
    allowRefresh &&
    !NO_REFRESH_PATHS.some((authPath) => path.startsWith(authPath))
  ) {
    const refreshed = await refreshSession();
    if (refreshed) {
      return request<T>(path, init, false);
    }
    clearAccessToken();
    notifyAuthExpired();
  }

  const text = await response.text();
  let body: unknown = null;
  if (text) {
    try {
      body = JSON.parse(text);
    } catch {
      body = text;
    }
  }

  if (!response.ok) {
    const detail =
      body && typeof body === "object" && "detail" in body
        ? normalizeDetail((body as { detail: unknown }).detail)
        : normalizeDetail(body);
    throw new ApiError(response.status, detail);
  }

  return body as T;
}

export const api = {
  get: <T>(path: string) => request<T>(path),
  post: <T>(path: string, body: unknown) =>
    request<T>(path, { method: "POST", body: JSON.stringify(body) }),
  put: <T>(path: string, body: unknown) =>
    request<T>(path, { method: "PUT", body: JSON.stringify(body) }),
  patch: <T>(path: string, body: unknown) =>
    request<T>(path, { method: "PATCH", body: JSON.stringify(body) }),
  postBlob: <T>(path: string, blob: Blob) =>
    request<T>(path, {
      method: "POST",
      body: blob,
      headers: { "Content-Type": blob.type || "application/octet-stream" },
    }),
  delete: <T>(path: string, body?: unknown) =>
    request<T>(path, {
      method: "DELETE",
      body: body === undefined ? undefined : JSON.stringify(body),
    }),
};

export { API_BASE_URL, ApiError };
