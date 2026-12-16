import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";

import { principalKey } from "@/hooks/use-principal";
import { api } from "@/lib/api";
import type {
  AuditEvent,
  TeamInvitation,
  TeamMember,
  TeamRole,
} from "@/types/api";

const membersKey = ["team-members"];
const invitationsKey = ["team-invitations"];
const auditKey = ["audit-events"];

export function useTeamMembers() {
  return useQuery({
    queryKey: membersKey,
    queryFn: () => api.get<TeamMember[]>("/api/v1/team/members"),
  });
}

export function useTeamInvitations(enabled = true) {
  return useQuery({
    queryKey: invitationsKey,
    queryFn: () => api.get<TeamInvitation[]>("/api/v1/team/invitations"),
    enabled,
  });
}

export function useInviteMember() {
  const queryClient = useQueryClient();
  return useMutation({
    mutationFn: (body: { email: string; role: TeamRole }) =>
      api.post<TeamInvitation>("/api/v1/team/invitations", body),
    onSuccess: () =>
      queryClient.invalidateQueries({ queryKey: invitationsKey }),
  });
}

export function useRevokeInvitation() {
  const queryClient = useQueryClient();
  return useMutation({
    mutationFn: (invitationId: string) =>
      api.delete<{ status: string }>(
        `/api/v1/team/invitations/${invitationId}`,
      ),
    onSuccess: () =>
      queryClient.invalidateQueries({ queryKey: invitationsKey }),
  });
}

export function useUpdateMemberRole() {
  const queryClient = useQueryClient();
  return useMutation({
    mutationFn: ({
      userId,
      role,
    }: {
      userId: string;
      role: TeamRole;
    }) =>
      api.put<TeamMember>(`/api/v1/team/members/${userId}`, { role }),
    onSuccess: () => {
      queryClient.invalidateQueries({ queryKey: membersKey });
      queryClient.invalidateQueries({ queryKey: principalKey });
    },
  });
}

export function useRemoveMember() {
  const queryClient = useQueryClient();
  return useMutation({
    mutationFn: (userId: string) =>
      api.delete<{ status: string }>(`/api/v1/team/members/${userId}`),
    onSuccess: () => {
      queryClient.invalidateQueries({ queryKey: membersKey });
      queryClient.invalidateQueries({ queryKey: invitationsKey });
    },
  });
}

export function useAuditEvents(
  limit = 100,
  offset = 0,
  search = "",
  action = "",
  projectId = "",
) {
  return useQuery({
    queryKey: [...auditKey, limit, offset, search, action, projectId],
    queryFn: () => {
      const params = new URLSearchParams({
        limit: String(limit),
        offset: String(offset),
      });
      if (search.trim()) params.set("search", search.trim());
      if (action) params.set("action", action);
      if (projectId) params.set("project_id", projectId);
      return api.get<AuditEvent[]>(`/api/v1/audit?${params.toString()}`);
    },
    refetchInterval: 30_000,
  });
}

export { auditKey };
