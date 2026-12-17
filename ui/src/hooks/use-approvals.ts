import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";

import { api } from "@/lib/api";
import type {
  ApprovalDecisionResponse,
  ApprovalQueueResponse,
} from "@/types/api";

const approvalsKey = ["approvals-pending"];

function invalidateApprovalQueries(
  queryClient: ReturnType<typeof useQueryClient>,
  threadId: string,
) {
  queryClient.invalidateQueries({ queryKey: approvalsKey });
  queryClient.invalidateQueries({ queryKey: ["incident", threadId] });
  queryClient.invalidateQueries({ queryKey: ["incidents"] });
  queryClient.invalidateQueries({ queryKey: ["dashboard-summary"] });
  queryClient.invalidateQueries({ queryKey: ["dashboard-trend"] });
}

export function useApprovals() {
  return useQuery({
    queryKey: approvalsKey,
    queryFn: () => api.get<ApprovalQueueResponse>("/api/v1/approvals/pending"),
    refetchInterval: 20_000,
  });
}

export function useApprovalDecision() {
  const queryClient = useQueryClient();
  return useMutation({
    mutationFn: ({
      threadId,
      approved,
      approver,
      reason,
    }: {
      threadId: string;
      approved: boolean;
      approver: string;
      reason?: string;
    }) =>
      api.post<ApprovalDecisionResponse>(`/api/v1/approvals/${threadId}`, {
        approved,
        approver,
        reason: reason?.trim() || null,
      }),
    onSuccess: (_data, variables) =>
      invalidateApprovalQueries(queryClient, variables.threadId),
  });
}
