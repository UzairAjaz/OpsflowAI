import type { TeamRole } from "@/types/api";

const VALID_ROLES: readonly TeamRole[] = [
  "owner",
  "admin",
  "approver",
  "responder",
  "viewer",
];

export function normalizeRole(role?: string | null): TeamRole {
  return typeof role === "string" &&
    (VALID_ROLES as readonly string[]).includes(role)
    ? (role as TeamRole)
    : "viewer";
}

export function canManageWorkspace(role?: string | null): boolean {
  const normalized = normalizeRole(role);
  return normalized === "owner" || normalized === "admin";
}

export function canDecideApprovals(role?: string | null): boolean {
  const normalized = normalizeRole(role);
  return (
    normalized === "owner" ||
    normalized === "admin" ||
    normalized === "approver"
  );
}

export function canRespondToIncidents(role?: string | null): boolean {
  return normalizeRole(role) !== "viewer";
}

export function roleRank(role: TeamRole): number {
  switch (role) {
    case "owner":
      return 5;
    case "admin":
      return 4;
    case "approver":
      return 3;
    case "responder":
      return 2;
    default:
      return 1;
  }
}
