import { cn } from "@/lib/utils";

export function CodeDiff({ diff }: { diff: string }) {
  const lines = diff.split("\n");

  return (
    <div className="max-h-[480px] overflow-auto rounded-md border bg-[#fcfcfc]">
      <pre className="min-w-max py-2 text-[11px] leading-5">
        {lines.map((line, index) => {
          const addition = line.startsWith("+") && !line.startsWith("+++");
          const deletion = line.startsWith("-") && !line.startsWith("---");
          const metadata =
            line.startsWith("@@") ||
            line.startsWith("---") ||
            line.startsWith("+++") ||
            line.startsWith("diff --git") ||
            line.startsWith("index ");
          return (
            <div
              key={`${index}-${line}`}
              className={cn(
                "whitespace-pre px-3",
                addition && "bg-emerald-50 text-emerald-900",
                deletion && "bg-red-50 text-red-900",
                metadata && "bg-muted/50 text-muted-foreground",
              )}
            >
              {line || " "}
            </div>
          );
        })}
      </pre>
    </div>
  );
}
