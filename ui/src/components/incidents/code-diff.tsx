import { Columns2, Rows3 } from "lucide-react";
import { useState, type ReactNode } from "react";

import { cn } from "@/lib/utils";

const KEYWORDS = new Set([
  "and",
  "as",
  "assert",
  "async",
  "await",
  "break",
  "class",
  "continue",
  "def",
  "del",
  "elif",
  "else",
  "except",
  "finally",
  "for",
  "from",
  "global",
  "if",
  "import",
  "in",
  "is",
  "lambda",
  "nonlocal",
  "not",
  "or",
  "pass",
  "raise",
  "return",
  "try",
  "while",
  "with",
  "yield",
  "True",
  "False",
  "None",
]);

const BUILTINS = new Set([
  "dict",
  "float",
  "int",
  "len",
  "list",
  "max",
  "min",
  "print",
  "range",
  "round",
  "set",
  "str",
  "sum",
  "tuple",
  "bool",
]);

const TOKEN_RE =
  /("""[\s\S]*?"""|'''[\s\S]*?'''|"(?:[^"\\]|\\.)*"|'(?:[^'\\]|\\.)*'|#[^\n]*|\b\d+(?:\.\d+)?\b|\b[A-Za-z_]\w*\b)/g;

type DiffLine = {
  type: "meta" | "hunk" | "add" | "del" | "context" | "blank";
  text: string;
  oldNo: number | null;
  newNo: number | null;
};

function highlight(code: string): ReactNode[] {
  const nodes: ReactNode[] = [];
  let lastIndex = 0;
  let key = 0;
  TOKEN_RE.lastIndex = 0;

  let match: RegExpExecArray | null;
  while ((match = TOKEN_RE.exec(code))) {
    if (match.index > lastIndex) {
      nodes.push(code.slice(lastIndex, match.index));
    }

    const token = match[0];
    let className = "";

    if (token.startsWith("#")) {
      className = "text-muted-foreground/70 italic";
    } else if (/^["']/.test(token)) {
      className = "text-success";
    } else if (/^\d/.test(token)) {
      className = "text-warning";
    } else if (KEYWORDS.has(token)) {
      className = "text-ai";
    } else if (BUILTINS.has(token)) {
      className = "text-info";
    } else if (code[match.index - 1] === "@") {
      className = "text-info";
    } else if (/^\s*\(/.test(code.slice(match.index + token.length))) {
      className = "text-info/90";
    }

    nodes.push(
      className ? (
        <span key={key++} className={className}>
          {token}
        </span>
      ) : (
        token
      ),
    );
    lastIndex = match.index + token.length;
  }

  if (lastIndex < code.length) {
    nodes.push(code.slice(lastIndex));
  }

  return nodes.length ? nodes : [" "];
}

function parseDiff(diff: string): DiffLine[] {
  const lines = diff.split("\n");
  let oldNo = 0;
  let newNo = 0;

  return lines.map((line): DiffLine => {
    if (line.startsWith("@@")) {
      const match = line.match(/@@ -(\d+)(?:,\d+)? \+(\d+)(?:,\d+)? @@/);
      if (match) {
        oldNo = Number(match[1]);
        newNo = Number(match[2]);
      }
      return { type: "hunk", text: line, oldNo: null, newNo: null };
    }
    if (
      line.startsWith("diff --git") ||
      line.startsWith("index ") ||
      line.startsWith("--- ") ||
      line.startsWith("+++ ") ||
      line.startsWith("\\ No newline")
    ) {
      return { type: "meta", text: line, oldNo: null, newNo: null };
    }
    if (line.startsWith("+")) {
      return { type: "add", text: line, oldNo: null, newNo: newNo++ };
    }
    if (line.startsWith("-")) {
      return { type: "del", text: line, oldNo: oldNo++, newNo: null };
    }
    if (line.startsWith(" ")) {
      return { type: "context", text: line, oldNo: oldNo++, newNo: newNo++ };
    }
    if (line === "") {
      return { type: "blank", text: "", oldNo: null, newNo: null };
    }
    return { type: "context", text: line, oldNo: oldNo++, newNo: newNo++ };
  });
}

function diffStats(lines: string[]) {
  let additions = 0;
  let deletions = 0;
  for (const line of lines) {
    if (line.startsWith("+") && !line.startsWith("+++")) additions += 1;
    if (line.startsWith("-") && !line.startsWith("---")) deletions += 1;
  }
  return { additions, deletions };
}

function fileLabel(lines: string[]): string {
  for (const line of lines) {
    if (line.startsWith("+++ b/")) return line.slice(6);
    if (line.startsWith("+++ ")) return line.slice(4);
  }
  return "patch";
}

function LineContent({ line, side }: { line: DiffLine; side: "left" | "right" }) {
  if (line.type === "add" && side === "left") {
    return <span className="block h-5 bg-critical/[0.04]" />;
  }
  if (line.type === "del" && side === "right") {
    return <span className="block h-5 bg-success/[0.035]" />;
  }
  return (
    <span className="whitespace-pre">
      {line.type === "add" || line.type === "del" || line.type === "context"
        ? highlight(line.text.slice(1))
        : line.text || " "}
    </span>
  );
}

function UnifiedView({ lines }: { lines: DiffLine[] }) {
  return (
    <div className="min-w-max py-2 font-mono text-[11px] leading-5">
      {lines.map((line, index) => {
        const isAdd = line.type === "add";
        const isDel = line.type === "del";
        const isMeta = line.type === "meta";
        const isHunk = line.type === "hunk";

        return (
          <div
            key={`${index}-${line.text}`}
            className={cn(
              "flex",
              isAdd && "bg-success/[0.08]",
              isDel && "bg-critical/[0.075]",
              isMeta && "bg-surface/50 text-muted-foreground/70",
              isHunk && "bg-info/[0.07] text-info",
            )}
          >
            <span
              className={cn(
                "w-9 shrink-0 select-none pr-2 text-right text-[10px] tabular-nums text-muted-foreground/35",
                isAdd && "text-success/50",
                isDel && "text-critical/50",
              )}
            >
              {line.oldNo ?? ""}
            </span>
            <span
              className={cn(
                "w-9 shrink-0 select-none pr-2 text-right text-[10px] tabular-nums text-muted-foreground/35",
                isAdd && "text-success/50",
                isDel && "text-critical/50",
              )}
            >
              {line.newNo ?? ""}
            </span>
            <span
              className={cn(
                "w-4 shrink-0 select-none text-center",
                isAdd && "text-success",
                isDel && "text-critical",
                isMeta && "text-muted-foreground/50",
                isHunk && "text-info",
              )}
            >
              {isAdd ? "+" : isDel ? "−" : ""}
            </span>
            <span
              className={cn(
                "whitespace-pre pr-4 text-foreground/85",
                isAdd && "text-success/90",
                isDel && "text-critical/90",
                isHunk && "font-medium",
              )}
            >
              <LineContent line={line} side="right" />
            </span>
          </div>
        );
      })}
    </div>
  );
}

function SplitView({ lines }: { lines: DiffLine[] }) {
  return (
    <div className="min-w-[760px] py-2 font-mono text-[11px] leading-5">
      {lines.map((line, index) => {
        const isMeta = line.type === "meta";
        const isHunk = line.type === "hunk";

        if (isMeta || isHunk) {
          return (
            <div
              key={`${index}-${line.text}`}
              className={cn(
                "px-3 py-0.5",
                isMeta && "bg-surface/50 text-muted-foreground/70",
                isHunk && "bg-info/[0.07] font-medium text-info",
              )}
            >
              {line.text || " "}
            </div>
          );
        }

        const isAdd = line.type === "add";
        const isDel = line.type === "del";
        return (
          <div
            key={`${index}-${line.text}`}
            className="grid grid-cols-2 border-b border-border/20 last:border-0"
          >
            <div
              className={cn(
                "flex min-w-0 border-r border-border/30",
                isDel && "bg-critical/[0.075]",
              )}
            >
              <span className="w-9 shrink-0 select-none pr-2 text-right text-[10px] tabular-nums text-muted-foreground/35">
                {line.oldNo ?? ""}
              </span>
              <span
                className={cn(
                  "w-4 shrink-0 select-none text-center",
                  isDel ? "text-critical" : "text-transparent",
                )}
              >
                {isDel ? "−" : " "}
              </span>
              <span
                className={cn(
                  "min-w-0 whitespace-pre pr-3",
                  isDel ? "text-critical/90" : "text-foreground/80",
                )}
              >
                {isDel || line.type === "context" ? (
                  <LineContent line={line} side="left" />
                ) : (
                  " "
                )}
              </span>
            </div>
            <div className={cn("flex min-w-0", isAdd && "bg-success/[0.08]")}>
              <span className="w-9 shrink-0 select-none pr-2 text-right text-[10px] tabular-nums text-muted-foreground/35">
                {line.newNo ?? ""}
              </span>
              <span
                className={cn(
                  "w-4 shrink-0 select-none text-center",
                  isAdd ? "text-success" : "text-transparent",
                )}
              >
                {isAdd ? "+" : " "}
              </span>
              <span
                className={cn(
                  "min-w-0 whitespace-pre pr-3",
                  isAdd ? "text-success/90" : "text-foreground/80",
                )}
              >
                {isAdd || line.type === "context" ? (
                  <LineContent line={line} side="right" />
                ) : (
                  " "
                )}
              </span>
            </div>
          </div>
        );
      })}
    </div>
  );
}

export function CodeDiff({ diff }: { diff: string }) {
  const [view, setView] = useState<"unified" | "split">("unified");
  const rawLines = diff.split("\n");
  const lines = parseDiff(diff);
  const { additions, deletions } = diffStats(rawLines);
  const label = fileLabel(rawLines);

  return (
    <div className="overflow-hidden rounded-xl border border-border/70">
      <div className="flex items-center justify-between gap-3 border-b border-border/60 bg-surface/40 px-3 py-2">
        <div className="flex min-w-0 items-center gap-2">
          <span className="h-1.5 w-1.5 shrink-0 rounded-full bg-primary/70" />
          <span className="truncate font-mono text-[11px]" title={label}>
            {label}
          </span>
          <div className="ml-1 flex shrink-0 items-center gap-0.5 rounded-md border border-border/60 bg-card p-0.5">
            <button
              type="button"
              onClick={() => setView("unified")}
              className={cn(
                "flex items-center gap-1 rounded px-1.5 py-0.5 text-[9px] transition-colors",
                view === "unified"
                  ? "bg-accent text-foreground"
                  : "text-muted-foreground hover:text-foreground",
              )}
            >
              <Rows3 className="h-2.5 w-2.5" />
              Unified
            </button>
            <button
              type="button"
              onClick={() => setView("split")}
              className={cn(
                "flex items-center gap-1 rounded px-1.5 py-0.5 text-[9px] transition-colors",
                view === "split"
                  ? "bg-accent text-foreground"
                  : "text-muted-foreground hover:text-foreground",
              )}
            >
              <Columns2 className="h-2.5 w-2.5" />
              Split
            </button>
          </div>
        </div>
        <div className="flex shrink-0 items-center gap-2 font-mono text-[11px] tabular-nums">
          <span className="text-success">+{additions}</span>
          <span className="text-critical">−{deletions}</span>
        </div>
      </div>

      <div className="scrollbar-thin max-h-[540px] overflow-auto bg-background">
        {view === "unified" ? (
          <UnifiedView lines={lines} />
        ) : (
          <SplitView lines={lines} />
        )}
      </div>
    </div>
  );
}
