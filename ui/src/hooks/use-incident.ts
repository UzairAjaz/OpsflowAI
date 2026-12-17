import { useQuery } from "@tanstack/react-query";

import { api } from "@/lib/api";
import type { IncidentDetail } from "@/types/api";

export function useIncident(threadId: string | undefined) {
  return useQuery({
    queryKey: ["incident", threadId],
    queryFn: () => api.get<IncidentDetail>(`/api/v1/incidents/${threadId}`),
    enabled: Boolean(threadId),
    refetchInterval: 15_000,
  });
}
