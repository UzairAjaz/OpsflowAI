import {
  Bar,
  BarChart,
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
  open: "#71717a",
  resolved: "#16a34a",
  regressed: "#dc2626",
};

const legend = [
  { key: "open", label: "Open", color: colors.open },
  { key: "resolved", label: "Resolved", color: colors.resolved },
  { key: "regressed", label: "Regressed", color: colors.regressed },
] as const;

type IncidentTrendChartProps = {
  data: TrendPoint[];
  loading?: boolean;
};

export function IncidentTrendChart({ data, loading = false }: IncidentTrendChartProps) {
  const empty = !loading && data.every((point) => point.total === 0);

  return (
    <Card className="flex h-full flex-col">
      <CardHeader className="flex-row items-start justify-between space-y-0">
        <div>
          <CardTitle>Incident trend</CardTitle>
          <p className="mt-1 text-xs text-muted-foreground">Last 7 days</p>
        </div>
        <div className="flex items-center gap-3">
          {legend.map((item) => (
            <span
              key={item.key}
              className="inline-flex items-center gap-1.5 text-[11px] text-muted-foreground"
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
          <div className="space-y-3">
            <Skeleton className="h-[240px] w-full" />
          </div>
        ) : (
          <div className="relative h-[250px] w-full">
            <ResponsiveContainer width="100%" height="100%">
              <BarChart data={data} margin={{ top: 8, right: 4, left: -16, bottom: 0 }}>
                <CartesianGrid
                  strokeDasharray="3 3"
                  vertical={false}
                  stroke="hsl(var(--border))"
                />
                <XAxis
                  dataKey="date"
                  tickFormatter={formatShortDate}
                  tickLine={false}
                  axisLine={false}
                  tick={{ fontSize: 11, fill: "hsl(var(--muted-foreground))" }}
                  dy={8}
                />
                <YAxis
                  allowDecimals={false}
                  tickLine={false}
                  axisLine={false}
                  width={36}
                  tick={{ fontSize: 11, fill: "hsl(var(--muted-foreground))" }}
                />
                <Tooltip
                  cursor={{ fill: "hsl(var(--muted))", opacity: 0.45 }}
                  contentStyle={{
                    borderRadius: 8,
                    border: "1px solid hsl(var(--border))",
                    boxShadow: "none",
                    fontSize: 12,
                    background: "hsl(var(--card))",
                  }}
                  labelFormatter={(value) => formatShortDate(String(value))}
                />
                <Bar
                  dataKey="open"
                  name="Open"
                  stackId="status"
                  fill={colors.open}
                  radius={[0, 0, 0, 0]}
                />
                <Bar
                  dataKey="resolved"
                  name="Resolved"
                  stackId="status"
                  fill={colors.resolved}
                  radius={[0, 0, 0, 0]}
                />
                <Bar
                  dataKey="regressed"
                  name="Regressed"
                  stackId="status"
                  fill={colors.regressed}
                  radius={[2, 2, 0, 0]}
                />
              </BarChart>
            </ResponsiveContainer>
            {empty ? (
              <div className="pointer-events-none absolute inset-0 flex items-center justify-center">
                <p className="rounded-md border bg-card/95 px-3 py-2 text-xs text-muted-foreground">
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
