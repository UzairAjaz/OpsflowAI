import {
  Area,
  AreaChart,
  CartesianGrid,
  ResponsiveContainer,
  Tooltip,
  XAxis,
  YAxis,
} from "recharts";

import { Card, CardContent, CardHeader, CardTitle } from "@/components/ui/card";
import { Skeleton } from "@/components/ui/skeleton";
import { formatShortDate } from "@/lib/format";
import type { TrendPoint } from "@/types/api";

const colors = {
  open: "hsl(var(--info))",
  resolved: "hsl(var(--success))",
  resurfaced: "hsl(var(--critical))",
};

const legend = [
  { key: "open", label: "Open", color: colors.open },
  { key: "resolved", label: "Resolved", color: colors.resolved },
  { key: "resurfaced", label: "Resurfaced", color: colors.resurfaced },
] as const;

type IncidentTrendChartProps = {
  data: TrendPoint[];
  loading?: boolean;
};

export function IncidentTrendChart({ data, loading = false }: IncidentTrendChartProps) {
  const empty = !loading && data.every((point) => point.total === 0);

  return (
    <Card className="flex h-full flex-col overflow-hidden">
      <CardHeader className="flex-row items-start justify-between space-y-0">
        <div>
          <CardTitle>Incident volume</CardTitle>
          <p className="mt-1 text-[11px] text-muted-foreground">Last 7 days</p>
        </div>
        <div className="flex flex-wrap items-center gap-3">
          {legend.map((item) => (
            <span
              key={item.key}
              className="inline-flex items-center gap-1.5 text-[10px] text-muted-foreground"
            >
              <span
                className="h-1.5 w-1.5 rounded-full"
                style={{ backgroundColor: item.color }}
              />
              {item.label}
            </span>
          ))}
        </div>
      </CardHeader>
      <CardContent className="flex-1 pt-1">
        {loading ? (
          <Skeleton className="h-[270px] w-full" />
        ) : (
          <div className="relative h-[270px] w-full">
            <ResponsiveContainer width="100%" height="100%">
              <AreaChart
                data={data}
                margin={{ top: 8, right: 8, left: -18, bottom: 0 }}
              >
                <defs>
                  <linearGradient id="fill-open" x1="0" y1="0" x2="0" y2="1">
                    <stop offset="0%" stopColor={colors.open} stopOpacity={0.28} />
                    <stop offset="100%" stopColor={colors.open} stopOpacity={0.01} />
                  </linearGradient>
                  <linearGradient id="fill-resolved" x1="0" y1="0" x2="0" y2="1">
                    <stop
                      offset="0%"
                      stopColor={colors.resolved}
                      stopOpacity={0.24}
                    />
                    <stop
                      offset="100%"
                      stopColor={colors.resolved}
                      stopOpacity={0.01}
                    />
                  </linearGradient>
                  <linearGradient id="fill-resurfaced" x1="0" y1="0" x2="0" y2="1">
                    <stop
                      offset="0%"
                      stopColor={colors.resurfaced}
                      stopOpacity={0.22}
                    />
                    <stop
                      offset="100%"
                      stopColor={colors.resurfaced}
                      stopOpacity={0.01}
                    />
                  </linearGradient>
                </defs>
                <CartesianGrid
                  strokeDasharray="3 6"
                  vertical={false}
                  stroke="hsl(var(--border))"
                  opacity={0.65}
                />
                <XAxis
                  dataKey="date"
                  tickFormatter={formatShortDate}
                  tickLine={false}
                  axisLine={false}
                  tick={{ fontSize: 10, fill: "hsl(var(--muted-foreground))" }}
                  dy={8}
                />
                <YAxis
                  allowDecimals={false}
                  tickLine={false}
                  axisLine={false}
                  width={36}
                  tick={{ fontSize: 10, fill: "hsl(var(--muted-foreground))" }}
                />
                <Tooltip
                  cursor={{ stroke: "hsl(var(--border))", strokeWidth: 1 }}
                  contentStyle={{
                    borderRadius: 12,
                    border: "1px solid hsl(var(--border))",
                    boxShadow: "var(--shadow-tooltip)",
                    fontSize: 12,
                    background: "hsl(var(--card))",
                    color: "hsl(var(--foreground))",
                  }}
                  labelFormatter={(value) => formatShortDate(String(value))}
                />
                <Area
                  type="monotone"
                  dataKey="open"
                  name="Open"
                  stroke={colors.open}
                  strokeWidth={1.6}
                  fill="url(#fill-open)"
                  activeDot={{ r: 3, strokeWidth: 0 }}
                />
                <Area
                  type="monotone"
                  dataKey="resolved"
                  name="Resolved"
                  stroke={colors.resolved}
                  strokeWidth={1.6}
                  fill="url(#fill-resolved)"
                  activeDot={{ r: 3, strokeWidth: 0 }}
                />
                <Area
                  type="monotone"
                  dataKey="resurfaced"
                  name="Resurfaced"
                  stroke={colors.resurfaced}
                  strokeWidth={1.6}
                  fill="url(#fill-resurfaced)"
                  activeDot={{ r: 3, strokeWidth: 0 }}
                />
              </AreaChart>
            </ResponsiveContainer>
            {empty ? (
              <div className="pointer-events-none absolute inset-0 flex items-center justify-center">
                <p className="rounded-lg border border-border/70 bg-card/90 px-3 py-2 text-xs text-muted-foreground">
                  No incidents in the last 7 days
                </p>
              </div>
            ) : null}
          </div>
        )}
      </CardContent>
    </Card>
  );
}
