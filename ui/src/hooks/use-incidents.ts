import { useInfiniteQuery } from "@tanstack/react-query";

import { api } from "@/lib/api";
import type { IncidentListResponse } from "@/types/api";

export type IncidentFilters = {
  tenantId?: string;
  service?: string;
  statuses?: string[];
  severity?: string;
  search?: string;
  limit?: number;
};

function buildQuery(filters: IncidentFilters, cursor: string | null): string {
  const params = new URLSearchParams({ limit: String(filters.limit ?? 25) });
  if (filters.tenantId) params.set("tenant_id", filters.tenantId);
  if (filters.service) params.set("service", filters.service);
  for (const status of filters.statuses ?? []) {
    params.append("status", status);
  }
  if (filters.severity) params.append("severity", filters.severity);
  if (filters.search?.trim()) params.set("q", filters.search.trim());
  if (cursor) params.set("cursor", cursor);
  return params.toString();
}

export function useIncidents(filters: IncidentFilters) {
  return useInfiniteQuery({
    queryKey: ["incidents", filters],
    queryFn: ({ pageParam }) =>
      api.get<IncidentListResponse>(
        `/api/v1/incidents?${buildQuery(filters, pageParam)}`,
      ),
    initialPageParam: null as string | null,
    getNextPageParam: (lastPage) => lastPage.next_cursor ?? undefined,
    refetchInterval: 20_000,
  });
}
