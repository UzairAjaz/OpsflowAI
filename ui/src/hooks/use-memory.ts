import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";

import { api, ApiError } from "@/lib/api";
import type {
  MemorySearchResponse,
  MemoryRetrieval,
  MemoryStatus,
  Postmortem,
} from "@/types/api";

const memoryKey = ["memory"] as const;

function invalidateMemoryQueries(queryClient: ReturnType<typeof useQueryClient>) {
  queryClient.invalidateQueries({ queryKey: [...memoryKey] });
  queryClient.invalidateQueries({ queryKey: ["incident"] });
  queryClient.invalidateQueries({ queryKey: ["incidents"] });
  queryClient.invalidateQueries({ queryKey: ["audit"] });
}

export function useMemoryStatus() {
  return useQuery({
    queryKey: [...memoryKey, "status"],
    queryFn: () => api.get<MemoryStatus>("/api/v1/memory/status"),
    staleTime: 15_000,
  });
}

export function useUpdateMemorySwitch() {
  const queryClient = useQueryClient();
  return useMutation({
    mutationFn: (body: { enabled: boolean; reason?: string }) =>
      api.put<MemoryStatus>("/api/v1/memory/settings", body),
    onSuccess: () => invalidateMemoryQueries(queryClient),
  });
}

export function useSimilarIncidentMemories(threadId: string | null | undefined) {
  return useQuery({
    queryKey: [...memoryKey, "incident-similar", threadId],
    queryFn: () =>
      api.get<MemorySearchResponse>(
        `/api/v1/memory/incidents/${threadId}/similar`,
      ),
    enabled: Boolean(threadId),
    staleTime: 15_000,
  });
}

export function useIncidentRetrievals(threadId: string | null | undefined) {
  return useQuery({
    queryKey: [...memoryKey, "incident-retrievals", threadId],
    queryFn: () =>
      api.get<MemoryRetrieval[]>(
        `/api/v1/memory/incidents/${threadId}/retrievals`,
      ),
    enabled: Boolean(threadId),
    staleTime: 10_000,
  });
}

export function useIncidentPostmortem(threadId: string | null | undefined) {
  return useQuery({
    queryKey: [...memoryKey, "postmortem", threadId],
    queryFn: async () => {
      try {
        return await api.get<Postmortem>(
          `/api/v1/memory/incidents/${threadId}/postmortem`,
        );
      } catch (error) {
        if (error instanceof ApiError && error.status === 404) {
          return null;
        }
        throw error;
      }
    },
    enabled: Boolean(threadId),
    staleTime: 15_000,
  });
}

export function useGeneratePostmortem(threadId: string) {
  const queryClient = useQueryClient();
  return useMutation({
    mutationFn: () =>
      api.post<Postmortem>(
        `/api/v1/memory/incidents/${threadId}/postmortem`,
        {},
      ),
    onSuccess: () => invalidateMemoryQueries(queryClient),
  });
}

export function useSimilarFindingMemories(
  findingId: string | null | undefined,
) {
  return useQuery({
    queryKey: [...memoryKey, "finding-similar", findingId],
    queryFn: () =>
      api.get<MemorySearchResponse>(
        `/api/v1/memory/findings/${findingId}/similar`,
      ),
    enabled: Boolean(findingId),
    staleTime: 15_000,
  });
}
