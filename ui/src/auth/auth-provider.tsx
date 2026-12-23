import {
  createContext,
  useCallback,
  useContext,
  useEffect,
  useMemo,
  useState,
  type ReactNode,
} from "react";
import { useQueryClient } from "@tanstack/react-query";

import { principalKey } from "@/hooks/use-principal";
import { api } from "@/lib/api";
import { AUTH_EXPIRED_EVENT } from "@/lib/auth-store";
import {
  acceptInvitationRequest,
  changePasswordRequest,
  loginRequest,
  logoutRequest,
  refreshSession,
  signupRequest,
  switchTenantRequest,
} from "@/lib/auth-session";
import type {
  AuthResponse,
  Principal,
  WorkspaceCreateInput,
  WorkspaceSummary,
} from "@/types/api";

type SignupInput = {
  email: string;
  password: string;
  displayName: string;
  companyName: string;
};

type AuthContextValue = {
  ready: boolean;
  isAuthenticated: boolean;
  principal: Principal | null;
  login: (email: string, password: string) => Promise<AuthResponse>;
  signup: (input: SignupInput) => Promise<AuthResponse>;
  acceptInvitation: (input: {
    token: string;
    password: string;
    displayName: string;
  }) => Promise<AuthResponse>;
  switchWorkspace: (tenantId: string) => Promise<AuthResponse>;
  createWorkspace: (input: WorkspaceCreateInput) => Promise<AuthResponse>;
  updatePrincipal: (updates: Partial<Principal>) => void;
  changePassword: (
    currentPassword: string,
    newPassword: string,
  ) => Promise<AuthResponse>;
  logout: () => Promise<void>;
};

const AuthContext = createContext<AuthContextValue | null>(null);

export function AuthProvider({ children }: { children: ReactNode }) {
  const queryClient = useQueryClient();
  const [ready, setReady] = useState(false);
  const [isAuthenticated, setIsAuthenticated] = useState(false);
  const [principal, setPrincipal] = useState<Principal | null>(null);

  useEffect(() => {
    let active = true;

    async function restoreSession() {
      const refreshed = await refreshSession();
      if (!active) return;
      if (refreshed) {
        setIsAuthenticated(true);
        try {
          const current = await api.get<Principal>("/api/v1/auth/me");
          if (active) setPrincipal(current);
        } catch {
          // The access token is still usable; /auth/me can recover on next mount.
        }
      }
      if (active) setReady(true);
    }

    void restoreSession();

    const onExpired = () => {
      setIsAuthenticated(false);
      setPrincipal(null);
      queryClient.clear();
    };
    window.addEventListener(AUTH_EXPIRED_EVENT, onExpired);
    return () => {
      active = false;
      window.removeEventListener(AUTH_EXPIRED_EVENT, onExpired);
    };
  }, [queryClient]);

  const login = useCallback(
    async (email: string, password: string) => {
      const response = await loginRequest(email, password);
      setIsAuthenticated(true);
      setPrincipal(response.principal);
      queryClient.clear();
      return response;
    },
    [queryClient],
  );

  const signup = useCallback(
    async (input: SignupInput) => {
      const response = await signupRequest(input);
      setIsAuthenticated(true);
      setPrincipal(response.principal);
      queryClient.clear();
      return response;
    },
    [queryClient],
  );

  const acceptInvitation = useCallback(
    async (input: { token: string; password: string; displayName: string }) => {
      const response = await acceptInvitationRequest(input);
      setIsAuthenticated(true);
      setPrincipal(response.principal);
      queryClient.clear();
      return response;
    },
    [queryClient],
  );

  const applyWorkspaceSession = useCallback(
    (response: AuthResponse) => {
      setIsAuthenticated(true);
      setPrincipal(response.principal);
      // Drop every cached tenant-scoped query, then seed the new principal so
      // the shell and workspace-scoped pages immediately refetch as the new tenant.
      queryClient.clear();
      queryClient.setQueryData(principalKey, response.principal);
    },
    [queryClient],
  );

  const switchWorkspace = useCallback(
    async (tenantId: string) => {
      const response = await switchTenantRequest(tenantId);
      applyWorkspaceSession(response);
      return response;
    },
    [applyWorkspaceSession],
  );

  const createWorkspace = useCallback(
    async (input: WorkspaceCreateInput) => {
      const workspace = await api.post<WorkspaceSummary>("/api/v1/workspaces", {
        name: input.name,
        description: input.description?.trim() || null,
      });
      try {
        const response = await switchTenantRequest(workspace.tenant_id);
        applyWorkspaceSession(response);
        return response;
      } catch (error) {
        // The workspace was created even if the automatic switch failed.
        // Refresh memberships so it appears in the switcher.
        try {
          const current = await api.get<Principal>("/api/v1/auth/me");
          setPrincipal(current);
          queryClient.setQueryData(principalKey, current);
        } catch {
          // Keep the original switch error for the caller.
        }
        throw error;
      }
    },
    [applyWorkspaceSession, queryClient],
  );

  const updatePrincipal = useCallback(
    (updates: Partial<Principal>) => {
      setPrincipal((current) =>
        current ? { ...current, ...updates } : current,
      );
      queryClient.setQueryData<Principal | undefined>(
        principalKey,
        (current) => (current ? { ...current, ...updates } : current),
      );
    },
    [queryClient],
  );

  const changePassword = useCallback(
    async (currentPassword: string, newPassword: string) => {
      const response = await changePasswordRequest(currentPassword, newPassword);
      setPrincipal(response.principal);
      queryClient.setQueryData(principalKey, response.principal);
      return response;
    },
    [queryClient],
  );

  const logout = useCallback(async () => {
    await logoutRequest();
    setIsAuthenticated(false);
    setPrincipal(null);
    queryClient.clear();
  }, [queryClient]);

  const value = useMemo<AuthContextValue>(
    () => ({
      ready,
      isAuthenticated,
      principal,
      login,
      signup,
      acceptInvitation,
      switchWorkspace,
      createWorkspace,
      updatePrincipal,
      changePassword,
      logout,
    }),
    [
      ready,
      isAuthenticated,
      principal,
      login,
      signup,
      acceptInvitation,
      switchWorkspace,
      createWorkspace,
      updatePrincipal,
      changePassword,
      logout,
    ],
  );

  return <AuthContext.Provider value={value}>{children}</AuthContext.Provider>;
}

export function useAuth(): AuthContextValue {
  const context = useContext(AuthContext);
  if (!context) {
    throw new Error("useAuth must be used within AuthProvider");
  }
  return context;
}
