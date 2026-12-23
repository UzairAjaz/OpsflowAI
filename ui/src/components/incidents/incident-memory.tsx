import {
  BookOpen,
  BrainCircuit,
  CheckCircle2,
  Clock3,
  History,
  Loader2,
  Sparkles,
} from "lucide-react";

import { CopyButton } from "@/components/copy-button";
import { EmptyState } from "@/components/empty-state";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { Card, CardContent, CardHeader, CardTitle } from "@/components/ui/card";
import {
  useGeneratePostmortem,
  useIncidentPostmortem,
  useIncidentRetrievals,
  useSimilarIncidentMemories,
} from "@/hooks/use-memory";
import { formatDateTime, formatRelative } from "@/lib/format";
import { errorMessage, notifyError, notifySuccess } from "@/lib/toast";
import { cn } from "@/lib/utils";
import type { MemoryEntry } from "@/types/api";

function outcomeVariant(score: number) {
  if (score > 0.2) return "success" as const;
  if (score < -0.2) return "danger" as const;
  return "outline" as const;
}

function sourceLabel(type: string): string {
  return type.replaceAll("_", " ");
}

function MemoryEntryCard({
  entry,
  showSimilarity = false,
}: {
  entry: MemoryEntry;
  showSimilarity?: boolean;
}) {
  const preview = entry.content.split("\n").slice(0, 4).join(" ").slice(0, 260);
  return (
    <div className="rounded-xl border border-border/60 bg-surface/30 p-3">
      <div className="flex flex-wrap items-center gap-1.5">
        <Badge variant="outline">{sourceLabel(entry.source_type)}</Badge>
        <Badge variant={outcomeVariant(entry.outcome_score)}>
          outcome {entry.outcome_score >= 0 ? "+" : ""}
          {entry.outcome_score.toFixed(2)}
        </Badge>
        {showSimilarity && entry.score != null ? (
          <Badge variant="ai">match {entry.score.toFixed(2)}</Badge>
        ) : null}
        <span className="ml-auto text-[10px] text-muted-foreground">
          {formatRelative(entry.updated_at)}
        </span>
      </div>
      <p className="mt-2 text-[12px] font-medium leading-5 text-foreground">
        {entry.title}
      </p>
      <p className="mt-1 line-clamp-3 text-[11px] leading-5 text-muted-foreground">
        {preview || "No preview available."}
      </p>
      <p className="mt-1.5 font-mono text-[9px] text-muted-foreground/70">
        memory:{entry.memory_id}
      </p>
    </div>
  );
}

export function IncidentMemory({
  threadId,
  canRespond,
}: {
  threadId: string;
  canRespond: boolean;
}) {
  const similar = useSimilarIncidentMemories(threadId);
  const retrievals = useIncidentRetrievals(threadId);
  const postmortem = useIncidentPostmortem(threadId);
  const generate = useGeneratePostmortem(threadId);

  async function handleGenerate() {
    try {
      await generate.mutateAsync();
      notifySuccess("Postmortem draft generated.");
    } catch (error) {
      notifyError(errorMessage(error));
    }
  }

  const memories = similar.data?.items ?? [];
  const retrievalRows = retrievals.data ?? [];
  const draft = postmortem.data ?? null;

  return (
    <div className="space-y-4">
      <Card>
        <CardHeader className="flex-row items-start justify-between space-y-0">
          <div>
            <CardTitle className="flex items-center gap-2">
              <BrainCircuit className="h-3.5 w-3.5 text-ai" />
              Institutional memory
            </CardTitle>
            <p className="mt-1 text-[11px] leading-5 text-muted-foreground">
              Similar historical incidents and fixes from this workspace, ranked
              by similarity and verified outcome. Memory is advisory and
              strictly tenant-scoped.
            </p>
          </div>
          {similar.isFetching ? (
            <Loader2 className="h-3.5 w-3.5 animate-spin text-muted-foreground" />
          ) : null}
        </CardHeader>
        <CardContent>
          {similar.isLoading ? (
            <div className="flex items-center gap-2 py-4 text-[11px] text-muted-foreground">
              <Loader2 className="h-3.5 w-3.5 animate-spin" />
              Loading similar memories…
            </div>
          ) : memories.length === 0 ? (
            <EmptyState
              icon={History}
              title="No similar memories yet"
              description="Resolved incidents, verified fixes, and health findings will appear here as OpsFlow learns from this workspace."
            />
          ) : (
            <div className="grid gap-2.5 md:grid-cols-2">
              {memories.map((entry) => (
                <MemoryEntryCard
                  key={entry.memory_id}
                  entry={entry}
                  showSimilarity
                />
              ))}
            </div>
          )}
        </CardContent>
      </Card>

      <Card>
        <CardHeader>
          <CardTitle className="flex items-center gap-2">
            <Sparkles className="h-3.5 w-3.5 text-muted-foreground" />
            Memory used for this incident
          </CardTitle>
          <p className="mt-1 text-[11px] leading-5 text-muted-foreground">
            Retrieval audit trail. In shadow mode memories are recorded but not
            injected into prompts; when injected, citations are listed below.
          </p>
        </CardHeader>
        <CardContent>
          {retrievals.isLoading ? (
            <div className="flex items-center gap-2 text-[11px] text-muted-foreground">
              <Loader2 className="h-3.5 w-3.5 animate-spin" />
              Loading retrieval history…
            </div>
          ) : retrievalRows.length === 0 ? (
            <p className="rounded-lg border border-dashed border-border/70 px-3 py-4 text-[11px] text-muted-foreground">
              No memory retrieval has been recorded for this incident yet. Run
              or retry the code fix with memory enabled to populate it.
            </p>
          ) : (
            <div className="space-y-2.5">
              {retrievalRows.map((row) => (
                <div
                  key={row.retrieval_id}
                  className="rounded-xl border border-border/60 bg-surface/30 p-3"
                >
                  <div className="flex flex-wrap items-center gap-1.5">
                    <Badge variant={row.used_in_prompt ? "ai" : "outline"}>
                      {row.used_in_prompt ? "injected into prompt" : "shadow / not injected"}
                    </Badge>
                    <span className="text-[10px] text-muted-foreground">
                      {row.memory_ids.length} retrieved
                    </span>
                    <span className="ml-auto inline-flex items-center gap-1 text-[10px] text-muted-foreground">
                      <Clock3 className="h-3 w-3" />
                      {formatDateTime(row.created_at)}
                    </span>
                  </div>
                  <p className="mt-1.5 line-clamp-2 font-mono text-[10px] leading-4 text-muted-foreground">
                    {row.query}
                  </p>
                  {row.memories.length > 0 ? (
                    <div className="mt-2 space-y-1">
                      {row.memories.map((entry) => (
                        <div
                          key={entry.memory_id}
                          className="flex items-center justify-between gap-2 rounded-md border border-border/50 bg-card/60 px-2 py-1.5 text-[11px]"
                        >
                          <span className="truncate">{entry.title}</span>
                          <Badge variant={outcomeVariant(entry.outcome_score)}>
                            {sourceLabel(entry.source_type)} ·{" "}
                            {entry.outcome_score >= 0 ? "+" : ""}
                            {entry.outcome_score.toFixed(2)}
                          </Badge>
                        </div>
                      ))}
                    </div>
                  ) : null}
                </div>
              ))}
            </div>
          )}
        </CardContent>
      </Card>

      <Card>
        <CardHeader className="flex-row items-start justify-between space-y-0">
          <div>
            <CardTitle className="flex items-center gap-2">
              <BookOpen className="h-3.5 w-3.5 text-muted-foreground" />
              Postmortem &amp; runbook draft
            </CardTitle>
            <p className="mt-1 text-[11px] leading-5 text-muted-foreground">
              Draft a blameless postmortem from the incident timeline, fix
              evidence, verification outcome, and related memory. Human review
              is required before sharing.
            </p>
          </div>
          {draft ? <CopyButton value={draft.content} label="Copy draft" /> : null}
        </CardHeader>
        <CardContent className="space-y-3">
          {postmortem.isLoading ? (
            <div className="flex items-center gap-2 text-[11px] text-muted-foreground">
              <Loader2 className="h-3.5 w-3.5 animate-spin" />
              Loading postmortem…
            </div>
          ) : draft ? (
            <>
              <div className="flex flex-wrap items-center gap-1.5">
                <Badge variant="success">
                  <CheckCircle2 className="h-2.5 w-2.5" />
                  draft ready
                </Badge>
                <Badge variant={draft.metadata.used_llm ? "ai" : "outline"}>
                  {draft.metadata.used_llm
                    ? "LLM-assisted"
                    : "deterministic template"}
                </Badge>
                <span className="text-[10px] text-muted-foreground">
                  Updated {formatRelative(draft.updated_at)}
                </span>
              </div>
              <pre className="max-h-[420px] overflow-auto whitespace-pre-wrap rounded-xl border border-border/60 bg-background/60 p-3 font-mono text-[11px] leading-5 text-foreground/90">
                {draft.content}
              </pre>
              {canRespond ? (
                <Button
                  variant="outline"
                  size="sm"
                  onClick={() => void handleGenerate()}
                  disabled={generate.isPending}
                >
                  {generate.isPending ? (
                    <Loader2 className="h-3.5 w-3.5 animate-spin" />
                  ) : (
                    <Sparkles className="h-3.5 w-3.5" />
                  )}
                  Regenerate draft
                </Button>
              ) : null}
            </>
          ) : (
            <div className="flex flex-col items-start gap-3">
              <p className="rounded-lg border border-dashed border-border/70 px-3 py-3 text-[11px] text-muted-foreground">
                No postmortem has been generated for this incident yet.
              </p>
              {canRespond ? (
                <Button
                  size="sm"
                  onClick={() => void handleGenerate()}
                  disabled={generate.isPending}
                  className={cn(generate.isPending && "opacity-80")}
                >
                  {generate.isPending ? (
                    <Loader2 className="h-3.5 w-3.5 animate-spin" />
                  ) : (
                    <BookOpen className="h-3.5 w-3.5" />
                  )}
                  Generate postmortem
                </Button>
              ) : (
                <p className="text-[10px] text-muted-foreground">
                  Responders and admins can generate postmortem drafts.
                </p>
              )}
            </div>
          )}
        </CardContent>
      </Card>
    </div>
  );
}
