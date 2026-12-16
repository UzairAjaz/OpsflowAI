import { Check, Monitor, Palette, ShieldCheck } from "lucide-react";

import { Badge } from "@/components/ui/badge";
import { Card, CardContent, CardHeader, CardTitle } from "@/components/ui/card";
import { cn } from "@/lib/utils";
import {
  THEME_OPTIONS,
  useTheme,
  type ThemeOption,
} from "@/theme/theme-provider";

function ThemeCard({
  option,
  active,
  onSelect,
}: {
  option: ThemeOption;
  active: boolean;
  onSelect: () => void;
}) {
  return (
    <button
      type="button"
      aria-pressed={active}
      onClick={onSelect}
      className={cn(
        "group relative flex h-full min-h-[166px] flex-col rounded-2xl border p-4 text-left transition-all duration-200 focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-ring/60 focus-visible:ring-offset-2 focus-visible:ring-offset-background",
        active
          ? "border-primary/50 bg-primary/[0.06] shadow-glow-sm"
          : "border-border/70 bg-surface/30 hover:border-primary/30 hover:bg-accent/30",
      )}
    >
      <div className="flex items-center justify-between gap-2">
        <div className="flex items-center -space-x-1.5" aria-hidden="true">
          {option.preview.map((color, index) => (
            <span
              key={`${option.id}-${color}-${index}`}
              className="h-7 w-7 rounded-full border border-border/80 shadow-sm"
              style={{ backgroundColor: color }}
            />
          ))}
        </div>
        <span
          className={cn(
            "flex h-5 w-5 items-center justify-center rounded-full transition-all",
            active
              ? "bg-primary text-primary-foreground shadow-glow-sm"
              : "border border-border/70 text-transparent opacity-0 group-hover:opacity-100",
          )}
        >
          <Check className="h-3 w-3" />
        </span>
      </div>

      <p className="mt-4 text-[13px] font-semibold tracking-tight">
        {option.label}
      </p>
      <p className="mt-1 text-[11px] leading-5 text-muted-foreground">
        {option.description}
      </p>

      <div className="mt-auto flex flex-wrap items-center gap-1.5 pt-3">
        {option.eyebrow ? (
          <Badge variant="outline">{option.eyebrow}</Badge>
        ) : null}
        {option.id === "system" ? (
          <Badge variant="outline">
            <Monitor className="h-2.5 w-2.5" />
            Follows OS
          </Badge>
        ) : null}
        {active ? <Badge variant="default">Active</Badge> : null}
      </div>
    </button>
  );
}

export function AppearancePanel() {
  const { preset, setPreset, theme, isSystem } = useTheme();
  const activeOption = THEME_OPTIONS.find((option) => option.id === preset);
  const modeLabel = isSystem
    ? `System · ${theme === "dark" ? "Dark" : "Light"}`
    : theme === "dark"
      ? "Dark"
      : "Light";

  return (
    <div className="space-y-4">
      <Card>
        <CardHeader className="flex-row items-start justify-between gap-3 space-y-0">
          <div>
            <CardTitle className="flex items-center gap-2">
              <Palette className="h-3.5 w-3.5 text-primary" />
              Appearance
            </CardTitle>
            <p className="mt-1 max-w-2xl text-[11px] leading-5 text-muted-foreground">
              New sessions start with Cobalt Command in dark mode. Choose how
              OpsFlow looks; changes apply instantly and are saved in this
              browser.
            </p>
          </div>
          <Badge variant="outline" className="shrink-0">
            {activeOption?.label ?? "Cobalt Command"} · {modeLabel}
          </Badge>
        </CardHeader>
        <CardContent>
          <div className="grid gap-3 sm:grid-cols-2 xl:grid-cols-4">
            {THEME_OPTIONS.map((option) => (
              <ThemeCard
                key={option.id}
                option={option}
                active={option.id === preset}
                onSelect={() => setPreset(option.id)}
              />
            ))}
          </div>

          <div className="mt-4 flex items-start gap-2 rounded-xl border border-border/60 bg-surface/30 px-3 py-2.5 text-[10px] leading-5 text-muted-foreground">
            <ShieldCheck className="mt-0.5 h-3.5 w-3.5 shrink-0 text-primary" />
            <span>
              Status semantics stay consistent across every theme: green for
              healthy, amber for degraded, red for critical, and blue for info.
              Theme changes apply without a page reload.
            </span>
          </div>
        </CardContent>
      </Card>
    </div>
  );
}
