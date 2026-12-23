import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";

import { principalKey } from "@/hooks/use-principal";
import { api } from "@/lib/api";
import type {
  EmailChangeResponse,
  Principal,
  UserProfile,
  UserProfileUpdate,
} from "@/types/api";

export const profileKey = ["profile"] as const;

function syncPrincipalCache(
  queryClient: ReturnType<typeof useQueryClient>,
  profile: UserProfile,
) {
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
}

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
    onSuccess: (profile) => syncPrincipalCache(queryClient, profile),
  });
}

export function useUploadAvatar() {
  const queryClient = useQueryClient();
  return useMutation({
    mutationFn: (file: File) =>
      api.postBlob<UserProfile>("/api/v1/users/me/avatar", file),
    onSuccess: (profile) => syncPrincipalCache(queryClient, profile),
  });
}

export function useRemoveAvatar() {
  const queryClient = useQueryClient();
  return useMutation({
    mutationFn: () => api.delete<UserProfile>("/api/v1/users/me/avatar"),
    onSuccess: (profile) => syncPrincipalCache(queryClient, profile),
  });
}

export function useRequestEmailChange() {
  const queryClient = useQueryClient();
  return useMutation({
    mutationFn: (body: { new_email: string; current_password: string }) =>
      api.post<EmailChangeResponse>("/api/v1/users/me/email", body),
    onSuccess: () => {
      queryClient.invalidateQueries({ queryKey: profileKey });
      queryClient.invalidateQueries({ queryKey: principalKey });
      queryClient.invalidateQueries({ queryKey: ["audit"] });
    },
  });
}

export function useCancelEmailChange() {
  const queryClient = useQueryClient();
  return useMutation({
    mutationFn: () => api.delete<UserProfile>("/api/v1/users/me/email"),
    onSuccess: (profile) => syncPrincipalCache(queryClient, profile),
  });
}
