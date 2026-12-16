import { useQuery } from "@tanstack/react-query";

import { api } from "@/lib/api";
import type { Principal } from "@/types/api";

export const principalKey = ["principal"] as const;

export function usePrincipal() {
  return useQuery({
    queryKey: principalKey,
    queryFn: () => api.get<Principal>("/api/v1/auth/me"),
    staleTime: 5 * 60_000,
    retry: false,
  });
}
