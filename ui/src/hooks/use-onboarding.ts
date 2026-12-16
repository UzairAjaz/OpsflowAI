import { useMutation, useQueryClient } from "@tanstack/react-query";

import { api } from "@/lib/api";
import type { SampleIncidentResponse } from "@/types/api";

export function useSampleIncident() {
  const queryClient = useQueryClient();
  return useMutation({
    mutationFn: () =>
      api.post<SampleIncidentResponse>(
        "/api/v1/onboarding/sample-incident",
        {},
      ),
    onSuccess: () => {
      queryClient.invalidateQueries({ queryKey: ["dashboard-summary"] });
      queryClient.invalidateQueries({ queryKey: ["dashboard-trend"] });
      queryClient.invalidateQueries({ queryKey: ["incidents"] });
      queryClient.invalidateQueries({ queryKey: ["audit-events"] });
    },
  });
}
