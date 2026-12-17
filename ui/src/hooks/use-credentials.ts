import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";

import { api } from "@/lib/api";
import type {
  AwsCredentialInput,
  AwsCredentialSummary,
  AwsSetupInfo,
  AwsValidationResult,
} from "@/types/api";

const credentialsKey = (projectId: string) => ["credentials", projectId];

export function useAwsSetupInfo() {
  return useQuery({
    queryKey: ["credentials", "aws-setup"],
    queryFn: () => api.get<AwsSetupInfo>("/api/v1/credentials/aws/setup"),
    staleTime: 5 * 60_000,
  });
}

export function useProjectCredentials(projectId: string | null) {
  return useQuery({
    queryKey: projectId ? credentialsKey(projectId) : ["credentials", "none"],
    queryFn: () =>
      api.get<AwsCredentialSummary | null>(
        `/api/v1/projects/${projectId}/credentials`,
      ),
    enabled: Boolean(projectId),
  });
}

export function useValidateAwsCredential() {
  return useMutation({
    mutationFn: (body: AwsCredentialInput) =>
      api.post<AwsValidationResult>(
        "/api/v1/credentials/aws/validate",
        body,
      ),
  });
}

export function useSaveAwsCredential() {
  const queryClient = useQueryClient();
  return useMutation({
    mutationFn: ({
      projectId,
      body,
    }: {
      projectId: string;
      body: AwsCredentialInput;
    }) =>
      api.put<AwsCredentialSummary>(
        `/api/v1/projects/${projectId}/credentials/aws`,
        body,
      ),
    onSuccess: (_data, variables) => {
      queryClient.invalidateQueries({
        queryKey: credentialsKey(variables.projectId),
      });
    },
  });
}

export function useDeleteAwsCredential() {
  const queryClient = useQueryClient();
  return useMutation({
    mutationFn: (projectId: string) =>
      api.delete<{ status: string }>(
        `/api/v1/projects/${projectId}/credentials/aws`,
      ),
    onSuccess: (_data, projectId) => {
      queryClient.invalidateQueries({ queryKey: credentialsKey(projectId) });
    },
  });
}
