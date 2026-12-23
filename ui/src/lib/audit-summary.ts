function humanKey(key: string): string {
  return key
    .replace(/([a-z0-9])([A-Z])/g, "$1 $2")
    .replace(/[_.]+/g, " ")
    .trim()
    .split(/\s+/)
    .map((word) => word.charAt(0).toUpperCase() + word.slice(1).toLowerCase())
    .join(" ");
}

function text(value: unknown): string | null {
  if (typeof value === "string") {
    const cleaned = value.replace(/\s+/g, " ").trim();
    return cleaned || null;
  }
  if (typeof value === "number" || typeof value === "boolean") {
    return String(value);
  }
  return null;
}

function truncate(value: string, max = 140): string {
  return value.length > max ? `${value.slice(0, max - 1)}…` : value;
}

function formatValue(value: unknown): string {
  if (value === null || value === undefined || value === "") return "";
  if (typeof value === "boolean") return value ? "Yes" : "No";
  if (Array.isArray(value)) {
    return value
      .map((item) => formatValue(item))
      .filter(Boolean)
      .join(", ");
  }
  if (typeof value === "object") {
    return Object.entries(value as Record<string, unknown>)
      .map(([key, nested]) => {
        const formatted = formatValue(nested);
        return formatted ? `${humanKey(key)}: ${formatted}` : "";
      })
      .filter(Boolean)
      .join("; ");
  }
  return String(value).replace(/\s+/g, " ").trim();
}

function fallbackSummary(details: Record<string, unknown>): string {
  const ignored = new Set([
    "mapping_id",
    "project_id",
    "repository_mapping_id",
    "tenant_id",
  ]);
  const parts = Object.entries(details)
    .filter(([key, value]) => {
      if (ignored.has(key)) return false;
      if (value === null || value === undefined || value === "") return false;
      return !(Array.isArray(value) && value.length === 0);
    })
    .slice(0, 4)
    .map(([key, value]) => `${humanKey(key)}: ${truncate(formatValue(value), 120)}`)
    .filter(Boolean);
  return parts.join(" · ");
}

function roleText(value: unknown): string | null {
  const role = text(value);
  if (!role) return null;
  return role.charAt(0).toUpperCase() + role.slice(1).toLowerCase();
}

export function auditSummary(
  action: string,
  details: Record<string, unknown> | null | undefined,
  projectName?: string | null,
): string {
  const d = details && typeof details === "object" ? details : {};
  const service = text(d.service) ?? text(d.project_name) ?? projectName ?? null;
  const reason = text(d.reason);

  switch (action) {
    case "project.created":
      return `Created service: ${service ?? "project"}`;
    case "project.updated": {
      const fields = Array.isArray(d.fields)
        ? d.fields.map((field) => humanKey(String(field))).join(", ")
        : "";
      return `Updated service: ${service ?? "project"}${fields ? ` · ${fields}` : ""}`;
    }
    case "project.deleted":
      return `Deleted service: ${service ?? "project"}`;
    case "project.kill_switch_updated":
      return `${d.code_fix_enabled ? "Enabled" : "Paused"} code fixes for ${
        service ?? "project"
      }${reason ? ` · ${truncate(reason, 100)}` : ""}`;
    case "project.credentials_saved": {
      const pieces = [
        text(d.credential_type),
        text(d.region),
        text(d.account_id) ? `AWS account ${text(d.account_id)}` : null,
      ].filter(Boolean);
      return `Saved AWS credentials${pieces.length ? ` (${pieces.join(", ")})` : ""}`;
    }
    case "project.credentials_deleted":
      return "Removed AWS credentials for project";
    case "settings.kill_switch_updated":
      return `${
        d.global_enabled ? "Enabled" : "Paused"
      } workspace code fixes${reason ? ` · ${truncate(reason, 100)}` : ""}`;
    case "team.invited": {
      const email = text(d.email) ?? "a teammate";
      const role = roleText(d.role);
      return `Invited ${email}${role ? ` as ${role}` : ""}`;
    }
    case "team.role_updated": {
      const role = roleText(d.role);
      return role ? `Changed member role to ${role}` : "Changed member role";
    }
    case "team.member_removed":
      return "Removed a workspace member";
    case "team.invitation_revoked":
      return "Revoked a pending invitation";
    case "workspace.created":
      return `Created workspace${text(d.name) ? `: ${text(d.name)}` : ""}`;
    case "workspace.deleted":
      return `Deleted workspace${text(d.name) ? `: ${text(d.name)}` : ""}`;
    case "code_alert.received": {
      const route = [
        text(d.environment),
        text(d.resolved_target_branch)
          ? `→ ${text(d.resolved_target_branch)}`
          : null,
      ]
        .filter(Boolean)
        .join(" ");
      const suffix = [route, d.analysis_only ? "analysis only" : null]
        .filter(Boolean)
        .join(" · ");
      return `Ingested alert${suffix ? ` (${suffix})` : ""}`;
    }
    case "code_fix.pr_opened": {
      const pr = text(d.pr_number) ? ` #${text(d.pr_number)}` : "";
      const branch = text(d.branch) ? ` from ${text(d.branch)}` : "";
      return `Opened Draft PR${pr}${branch}`;
    }
    case "code_fix.patch_invalid": {
      const errors = Array.isArray(d.errors)
        ? d.errors.map((item) => String(item)).join("; ")
        : text(d.error);
      return `Patch rejected${errors ? `: ${truncate(errors, 140)}` : ""}`;
    }
    case "code_fix.tests_failed": {
      const status = text(d.status);
      const output = text(d.output) ?? text(d.error);
      const suffix = output ? `: ${truncate(output, 140)}` : "";
      return `Project tests failed${status ? ` (${status})` : ""}${suffix}`;
    }
    case "code_fix.failed": {
      const error = text(d.error);
      return `Code fix failed${error ? `: ${truncate(error, 140)}` : ""}`;
    }
    case "code_fix.retry_requested":
      return `Requested a code-fix retry${reason ? ` · ${truncate(reason, 100)}` : ""}`;
    case "incident.acknowledged":
      return `Acknowledged incident${reason ? ` · ${truncate(reason, 100)}` : ""}`;
    case "verification.requested":
      return "Requested manual verification";
    case "verification.started": {
      const commit = text(d.merge_commit_sha);
      return `Started post-merge verification${
        commit ? ` · ${truncate(commit, 12)}` : ""
      }`;
    }
    case "verification.resolved":
      return "Verification passed — incident resolved";
    case "verification.missing_credentials": {
      const error = text(d.error);
      return `Verification blocked — missing AWS credentials${
        error ? `: ${truncate(error, 140)}` : ""
      }`;
    }
    case "verification.inconclusive": {
      const reason = text(d.reason);
      return `Verification inconclusive — not auto-resolved${
        reason ? ` · ${truncate(reason, 120)}` : ""
      }`;
    }
    case "verification.resurfaced": {
      const event = d.matching_event;
      const file =
        event && typeof event === "object"
          ? text((event as Record<string, unknown>).file)
          : null;
      const line =
        event && typeof event === "object"
          ? text((event as Record<string, unknown>).line)
          : null;
      return `Error resurfaced — revert review needed${
        file ? ` (${file}${line && line !== "0" ? `:${line}` : ""})` : ""
      }`;
    }
    case "revert.pr_opened": {
      const pr = text(d.revert_pr_number)
        ? ` #${text(d.revert_pr_number)}`
        : "";
      return `Opened Draft revert PR${pr}${reason ? ` · ${truncate(reason, 100)}` : ""}`;
    }
    case "approval.approve":
    case "approval.reject": {
      const approver = text(d.approver);
      return `${action === "approval.approve" ? "Approved" : "Rejected"} remediation${
        approver ? ` · ${approver}` : ""
      }`;
    }
    case "health.scan_requested":
      return `Queued repository health scan${
        text(d.trigger) ? ` (${text(d.trigger)})` : ""
      }${text(d.base_branch) ? ` on ${text(d.base_branch)}` : ""}`;
    case "health.scan_completed": {
      const total = text(d.findings_total);
      const newFindings = text(d.findings_new);
      const resolved = text(d.findings_resolved);
      const files = text(d.files_scanned);
      const pieces = [
        files ? `${files} files` : null,
        total !== null ? `${total} findings` : null,
        newFindings !== null ? `${newFindings} new` : null,
        resolved !== null ? `${resolved} resolved` : null,
      ].filter(Boolean);
      return `Completed repository health scan${pieces.length ? ` · ${pieces.join(" · ")}` : ""}`;
    }
    case "health.scan_failed": {
      const error = text(d.error);
      return `Repository health scan failed${error ? `: ${truncate(error, 140)}` : ""}`;
    }
    case "health.finding_ignored":
      return `Ignored repository health finding${reason ? ` · ${truncate(reason, 100)}` : ""}`;
    case "health.finding_reopened":
      return "Reopened repository health finding";
    case "health.finding_feedback": {
      const decision = text(d.decision)?.replace(/_/g, " ") ?? "feedback";
      return `Recorded health finding feedback: ${decision}`;
    }
    case "health.pr_opened": {
      const pr = text(d.pr_number) ? ` #${text(d.pr_number)}` : "";
      const branch = text(d.branch) ? ` from ${text(d.branch)}` : "";
      return `Opened health Draft PR${pr}${branch}`;
    }
    case "health.pr_exists": {
      const pr = text(d.pr_number) ? ` #${text(d.pr_number)}` : "";
      return `Linked existing health Draft PR${pr}`;
    }
    case "health.pr_closed_ci_failed":
      return "Closed health Draft PR after CI failure";
    case "profile.updated": {
      const fields = Array.isArray(d.fields)
        ? d.fields.map((field) => humanKey(String(field))).join(", ")
        : "";
      return `Updated profile${fields ? ` — ${fields}` : ""}`;
    }
    case "profile.avatar_uploaded":
      return "Uploaded a profile photo";
    case "profile.avatar_removed":
      return "Removed profile photo";
    case "profile.email_change_requested":
      return `Requested email change${
        text(d.new_email) ? ` to ${text(d.new_email)}` : ""
      }`;
    case "profile.email_change_cancelled":
      return "Cancelled pending email change";
    case "profile.email_changed":
      return "Verified and changed account email";
    case "profile.password_changed":
      return "Changed account password";
    case "settings.memory_switch_updated":
      return `${d.enabled ? "Enabled" : "Paused"} institutional memory${
        reason ? ` — ${truncate(reason, 100)}` : ""
      }`;
    case "memory.ingested": {
      const kind = text(d.source_type)?.replace(/_/g, " ") ?? "record";
      const score = text(d.outcome_score);
      return `Indexed ${kind} memory${
        score !== null ? ` (outcome ${score})` : ""
      }`;
    }
    case "memory.retrieved": {
      const count = text(d.count) ?? "0";
      const target = text(d.target_id);
      return `Retrieved ${count} memory item(s)${
        target ? ` for ${target}` : ""
      }`;
    }
    case "postmortem.generated":
      return `Generated postmortem draft${
        d.used_llm ? " (LLM-assisted)" : " (template)"
      }`;
    case "health.patch_invalid": {
      const errors = Array.isArray(d.errors)
        ? d.errors.map((item) => String(item)).join("; ")
        : text(d.error);
      return `Health patch rejected${errors ? `: ${truncate(errors, 140)}` : ""}`;
    }
    case "health.tests_failed": {
      const status = text(d.status);
      return `Health fix tests failed${status ? ` (${status})` : ""}`;
    }
    case "health.fix_skipped": {
      const skippedReason = text(d.reason);
      return `Health fix skipped${skippedReason ? ` (${skippedReason})` : ""}`;
    }
    case "health.fix_failed": {
      const error = text(d.error);
      return `Health fix failed${error ? `: ${truncate(error, 140)}` : ""}`;
    }
    case "rulebook.create":
    case "rulebook.update":
    case "rulebook.delete": {
      const verb = action.split(".")[1];
      const title = text(d.title);
      return `${verb.charAt(0).toUpperCase() + verb.slice(1)}d rulebook${
        title ? `: ${title}` : ""
      }`;
    }
    default: {
      if (action.startsWith("code_fix.ci_")) {
        return `CI checks ${action
          .slice("code_fix.ci_".length)
          .replaceAll("_", " ")}`;
      }
      if (action.startsWith("health.ci_")) {
        return `Health CI checks ${action
          .slice("health.ci_".length)
          .replaceAll("_", " ")}`;
      }
      const fallback = fallbackSummary(d);
      if (fallback) return fallback;
      return humanKey(action);
    }
  }
}
