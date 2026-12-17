import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";

import { api } from "@/lib/api";
import type { Project, ProjectCreate, ProjectUpdate } from "@/types/api";

const projectsKey = ["projects"];

function invalidateProjectQueries(queryClient: ReturnType<typeof useQueryClient>) {
  queryClient.invalidateQueries({ queryKey: projectsKey });
  queryClient.invalidateQueries({ queryKey: ["kill-switch"] });
  queryClient.invalidateQueries({ queryKey: ["dashboard-summary"] });
}

export function useProjects() {
  return useQuery({
    queryKey: projectsKey,
    queryFn: () => api.get<Project[]>("/api/v1/projects"),
    staleTime: 15_000,
  });
}

export function useCreateProject() {
  const queryClient = useQueryClient();
  return useMutation({
    mutationFn: (body: ProjectCreate) =>
      api.post<Project>("/api/v1/projects", body),
    onSuccess: () => invalidateProjectQueries(queryClient),
  });
}

export function useUpdateProject() {
  const queryClient = useQueryClient();
  return useMutation({
    mutationFn: ({ id, body }: { id: string; body: ProjectUpdate }) =>
      api.put<Project>(`/api/v1/projects/${id}`, body),
    onSuccess: () => invalidateProjectQueries(queryClient),
  });
}

export function useDeleteProject() {
  const queryClient = useQueryClient();
  return useMutation({
    mutationFn: (id: string) =>
      api.delete<{ status: string }>(`/api/v1/projects/${id}`),
    onSuccess: () => invalidateProjectQueries(queryClient),
  });
}
