import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";

import { api } from "@/lib/api";
import type {
  HealthAgent,
  HealthFinding,
  HealthFindingFeedbackDecision,
  HealthFindingListResponse,
  HealthFixResponse,
  HealthScan,
  HealthScanDetail,
  HealthStatus,
  HealthSummary,
} from "@/types/api";

const baseKey = ["repository-health"] as const;

export type HealthFindingFilters = {
  mappingId?: string;
  status?: string;
  severity?: string;
  category?: string;
  agent?: string;
  search?: string;
  limit?: number;
};

function findingsQuery(filters: HealthFindingFilters): string {
  const params = new URLSearchParams();
  if (filters.mappingId) params.set("mapping_id", filters.mappingId);
  if (filters.status && filters.status !== "all") {
    params.set("status", filters.status);
  }
  if (filters.severity && filters.severity !== "all") {
    params.set("severity", filters.severity);
  }
  if (filters.category && filters.category !== "all") {
    params.set("category", filters.category);
  }
  if (filters.agent && filters.agent !== "all") params.set("agent", filters.agent);
  if (filters.search?.trim()) params.set("q", filters.search.trim());
  if (filters.limit) params.set("limit", String(filters.limit));
  const query = params.toString();
  return query ? `?${query}` : "";
}

function invalidateHealthQueries(queryClient: ReturnType<typeof useQueryClient>) {
  queryClient.invalidateQueries({ queryKey: [...baseKey] });
  queryClient.invalidateQueries({ queryKey: ["projects"] });
  queryClient.invalidateQueries({ queryKey: ["audit"] });
}

export function useHealthAgents() {
  return useQuery({
    queryKey: [...baseKey, "agents"],
    queryFn: () => api.get<HealthAgent[]>("/api/v1/repository-health/agents"),
    staleTime: 60_000,
  });
}

export function useHealthStatus(mappingId?: string) {
  return useQuery({
    queryKey: [...baseKey, "status", mappingId ?? "all"],
    queryFn: () => {
      const query = mappingId ? `?mapping_id=${encodeURIComponent(mappingId)}` : "";
      return api.get<HealthStatus>(`/api/v1/repository-health/status${query}`);
    },
    staleTime: 15_000,
  });
}

export function useHealthSummary(mappingId?: string) {
  return useQuery({
    queryKey: [...baseKey, "summary", mappingId ?? "all"],
    queryFn: () => {
      const query = mappingId ? `?mapping_id=${encodeURIComponent(mappingId)}` : "";
      return api.get<HealthSummary>(`/api/v1/repository-health/summary${query}`);
    },
    staleTime: 10_000,
  });
}

export function useHealthScans(mappingId?: string) {
  return useQuery({
    queryKey: [...baseKey, "scans", mappingId ?? "all"],
    queryFn: () => {
      const query = mappingId ? `?mapping_id=${encodeURIComponent(mappingId)}&limit=25` : "?limit=25";
      return api.get<HealthScan[]>(`/api/v1/repository-health/scans${query}`);
    },
    staleTime: 10_000,
  });
}

export function useHealthScan(scanId: string | null) {
  return useQuery({
    queryKey: [...baseKey, "scan", scanId],
    queryFn: () =>
      api.get<HealthScanDetail>(`/api/v1/repository-health/scans/${scanId}`),
    enabled: Boolean(scanId),
  });
}

export function useHealthFindings(filters: HealthFindingFilters) {
  return useQuery({
    queryKey: [...baseKey, "findings", filters],
    queryFn: () =>
      api.get<HealthFindingListResponse>(
        `/api/v1/repository-health/findings${findingsQuery(filters)}`,
      ),
    staleTime: 10_000,
  });
}

export function useUpdateHealthSwitch() {
  const queryClient = useQueryClient();
  return useMutation({
    mutationFn: (body: { enabled: boolean; reason?: string }) =>
      api.put<HealthStatus>("/api/v1/repository-health/settings", body),
    onSuccess: () => invalidateHealthQueries(queryClient),
  });
}

export function useTriggerHealthScan() {
  const queryClient = useQueryClient();
  return useMutation({
    mutationFn: (body: {
      mapping_id: string;
      agents?: string[];
      use_llm?: boolean;
      branch?: string;
    }) => api.post<HealthScan>("/api/v1/repository-health/scans", body),
    onSuccess: () => invalidateHealthQueries(queryClient),
  });
}

export function useIgnoreHealthFinding() {
  const queryClient = useQueryClient();
  return useMutation({
    mutationFn: ({ findingId, reason }: { findingId: string; reason?: string }) =>
      api.post<HealthFinding>(
        `/api/v1/repository-health/findings/${findingId}/ignore`,
        { reason: reason ?? null },
      ),
    onSuccess: () => invalidateHealthQueries(queryClient),
  });
}

export function useReopenHealthFinding() {
  const queryClient = useQueryClient();
  return useMutation({
    mutationFn: (findingId: string) =>
      api.post<HealthFinding>(
        `/api/v1/repository-health/findings/${findingId}/reopen`,
        {},
      ),
    onSuccess: () => invalidateHealthQueries(queryClient),
  });
}

export function useFeedbackHealthFinding() {
  const queryClient = useQueryClient();
  return useMutation({
    mutationFn: ({
      findingId,
      decision,
      note,
    }: {
      findingId: string;
      decision: HealthFindingFeedbackDecision;
      note?: string;
    }) =>
      api.post<HealthFinding>(
        `/api/v1/repository-health/findings/${findingId}/feedback`,
        { decision, note: note ?? null },
      ),
    onSuccess: () => invalidateHealthQueries(queryClient),
  });
}

export function useCreateHealthDraftPr() {
  const queryClient = useQueryClient();
  return useMutation({
    mutationFn: (findingId: string) =>
      api.post<HealthFixResponse>(
        `/api/v1/repository-health/findings/${findingId}/draft-pr`,
        {},
      ),
    onSuccess: () => invalidateHealthQueries(queryClient),
  });
}
