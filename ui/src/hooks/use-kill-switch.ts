import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";

import { api } from "@/lib/api";
import type { KillSwitchState, Project } from "@/types/api";

const killSwitchKey = ["kill-switch"];

function invalidateKillSwitchQueries(
  queryClient: ReturnType<typeof useQueryClient>,
) {
  queryClient.invalidateQueries({ queryKey: killSwitchKey });
  queryClient.invalidateQueries({ queryKey: ["projects"] });
  queryClient.invalidateQueries({ queryKey: ["dashboard-summary"] });
}

export function useKillSwitch() {
  return useQuery({
    queryKey: killSwitchKey,
    queryFn: () => api.get<KillSwitchState>("/api/v1/settings/kill-switch"),
    staleTime: 10_000,
  });
}

export function useUpdateGlobalKillSwitch() {
  const queryClient = useQueryClient();
  return useMutation({
    mutationFn: (body: { enabled: boolean; reason?: string }) =>
      api.put<KillSwitchState>("/api/v1/settings/kill-switch", body),
    onSuccess: () => invalidateKillSwitchQueries(queryClient),
  });
}

export function useUpdateProjectKillSwitch() {
  const queryClient = useQueryClient();
  return useMutation({
    mutationFn: ({
      id,
      enabled,
      reason,
    }: {
      id: string;
      enabled: boolean;
      reason?: string;
    }) =>
      api.put<Project>(`/api/v1/projects/${id}/kill-switch`, {
        enabled,
        reason,
      }),
    onSuccess: () => invalidateKillSwitchQueries(queryClient),
  });
}
