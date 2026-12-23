import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";

import { principalKey } from "@/hooks/use-principal";
import { api } from "@/lib/api";
import type { Principal, UserProfile, UserProfileUpdate } from "@/types/api";

export const profileKey = ["profile"] as const;

export function useProfile() {
  return useQuery({
    queryKey: profileKey,
    queryFn: () => api.get<UserProfile>("/api/v1/users/me"),
    staleTime: 60_000,
  });
}

export function useUpdateProfile() {
  const queryClient = useQueryClient();
  return useMutation({
    mutationFn: (body: UserProfileUpdate) =>
      api.patch<UserProfile>("/api/v1/users/me", body),
    onSuccess: (profile) => {
      queryClient.setQueryData(profileKey, profile);
      queryClient.setQueryData<Principal | undefined>(principalKey, (current) =>
        current
          ? {
              ...current,
              display_name: profile.display_name,
              avatar_url: profile.avatar_url,
            }
          : current,
      );
      queryClient.invalidateQueries({ queryKey: principalKey });
      queryClient.invalidateQueries({ queryKey: ["team"] });
      queryClient.invalidateQueries({ queryKey: ["audit"] });
    },
  });
}
