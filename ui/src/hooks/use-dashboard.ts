import { useQuery } from "@tanstack/react-query";

import { api } from "@/lib/api";
import type {
  DashboardSummary,
  IncidentListResponse,
  TrendPoint,
} from "@/types/api";

export function useDashboardSummary() {
  return useQuery({
    queryKey: ["dashboard-summary"],
    queryFn: () => api.get<DashboardSummary>("/api/v1/dashboard/summary"),
    refetchInterval: 60_000,
  });
}

export function useDashboardTrend(days = 7) {
  return useQuery({
    queryKey: ["dashboard-trend", days],
    queryFn: () => api.get<TrendPoint[]>(`/api/v1/dashboard/trend?days=${days}`),
    refetchInterval: 60_000,
  });
}

export function useRecentIncidents(limit = 6) {
  return useQuery({
    queryKey: ["incidents", "recent", limit],
    queryFn: () => api.get<IncidentListResponse>(`/api/v1/incidents?limit=${limit}`),
    refetchInterval: 20_000,
  });
}
