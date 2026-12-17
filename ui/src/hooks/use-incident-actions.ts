import { useMutation, useQueryClient } from "@tanstack/react-query";

import { api } from "@/lib/api";
import type { IncidentActionResponse } from "@/types/api";

function invalidateIncidentQueries(
  queryClient: ReturnType<typeof useQueryClient>,
  threadId: string,
) {
  queryClient.invalidateQueries({ queryKey: ["incident", threadId] });
  queryClient.invalidateQueries({ queryKey: ["incidents"] });
  queryClient.invalidateQueries({ queryKey: ["approvals-pending"] });
  queryClient.invalidateQueries({ queryKey: ["dashboard-summary"] });
  queryClient.invalidateQueries({ queryKey: ["dashboard-trend"] });
}

function useIncidentAction(threadId: string, action: string) {
  const queryClient = useQueryClient();
  return useMutation({
    mutationFn: (body?: { reason?: string }) =>
      api.post<IncidentActionResponse>(
        `/api/v1/incidents/${threadId}/${action}`,
        body ?? {},
      ),
    onSuccess: () => invalidateIncidentQueries(queryClient, threadId),
  });
}

export function useAcknowledgeIncident(threadId: string) {
  return useIncidentAction(threadId, "acknowledge");
}

export function useRetryIncidentFix(threadId: string) {
  return useIncidentAction(threadId, "retry-fix");
}

export function useVerifyIncident(threadId: string) {
  return useIncidentAction(threadId, "verify");
}

export function useRevertIncident(threadId: string) {
  return useIncidentAction(threadId, "revert");
}
