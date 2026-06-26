"use client";

import { useQuery } from "@tanstack/react-query";
import { apiGet } from "@/lib/api";
import { PageTitle, Card, Badge } from "@/components/ui";

export default function ReadinessPage() {
  const { data, isLoading } = useQuery({
    queryKey: ["readiness"],
    queryFn: () => apiGet("/api/v1/readiness"),
  });

  if (isLoading) return <p className="text-muted">Loading…</p>;
  const locked = data?.status !== "ELIGIBLE";

  return (
    <div>
      <PageTitle
        title="Robinhood Readiness"
        subtitle="Promotion toward live trading requires passing every critical rule. A single failed rule keeps it LOCKED."
      />

      <Card className="mb-6">
        <div className="flex items-center justify-between">
          <div>
            <div className="stat-label">Robinhood status</div>
            <div className={`text-2xl font-bold ${locked ? "text-loss" : "text-win"}`}>
              {locked ? "🔒 LOCKED" : "ELIGIBLE (confirmation required)"}
            </div>
          </div>
          <div className="text-right text-xs text-muted">
            <div>95% bootstrap CI for R expectancy</div>
            <div>
              [{num(data?.statistical_confidence?.r_expectancy_ci_low)},{" "}
              {num(data?.statistical_confidence?.r_expectancy_ci_high)}]
            </div>
          </div>
        </div>
        {data?.failed_rules?.length ? (
          <p className="mt-2 text-sm text-loss">
            Reason: {data.failed_rules.length} critical rule(s) failed.
          </p>
        ) : null}
      </Card>

      <Card>
        <div className="space-y-2">
          {(data?.rules ?? []).map((r: any) => (
            <div
              key={r.name}
              className="flex items-center justify-between border-b border-border/40 py-2 last:border-0"
            >
              <div className="flex items-center gap-2">
                <span className={r.passed ? "text-win" : "text-loss"}>{r.passed ? "✓" : "✗"}</span>
                <span className="text-sm">{r.label}</span>
                {!r.critical ? <Badge tone="text-muted">advisory</Badge> : null}
              </div>
              <span className="text-xs text-muted">{r.detail}</span>
            </div>
          ))}
        </div>
      </Card>

      {data?.warnings?.length ? (
        <Card className="mt-4">
          <div className="stat-label mb-2">Warnings</div>
          <ul className="list-inside list-disc text-sm text-muted">
            {data.warnings.map((w: string, i: number) => (
              <li key={i}>{w}</li>
            ))}
          </ul>
        </Card>
      ) : null}
    </div>
  );
}

function num(v: any): string {
  if (v == null) return "—";
  return Number(v).toFixed(3);
}
