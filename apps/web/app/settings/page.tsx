"use client";

import { useQuery } from "@tanstack/react-query";
import { apiGet } from "@/lib/api";
import { PageTitle, Card, Section } from "@/components/ui";

export default function SettingsPage() {
  const me = useQuery({ queryKey: ["me"], queryFn: () => apiGet("/api/v1/auth/me") });
  const health = useQuery({ queryKey: ["health"], queryFn: () => apiGet("/healthz") });

  return (
    <div>
      <PageTitle title="Settings" subtitle="Read-only summary of the current configuration." />

      <Section title="Account">
        <Card className="space-y-2 text-sm">
          <Row label="Email" value={me.data?.email} />
          <Row label="Display name" value={me.data?.display_name} />
          <Row label="Timezone" value={me.data?.timezone} />
          <Row label="Current mode" value={me.data?.current_mode} />
          <Row label="Paper starting balance" value={me.data?.paper_starting_balance} />
        </Card>
      </Section>

      <Section title="Safety configuration">
        <Card className="space-y-2 text-sm">
          <Row
            label="Live trading enabled"
            value={String(health.data?.live_trading_enabled)}
            tone={health.data?.live_trading_enabled ? "text-loss" : "text-win"}
          />
          <Row
            label="Automatic live trading enabled"
            value={String(health.data?.automatic_live_trading_enabled)}
            tone={health.data?.automatic_live_trading_enabled ? "text-loss" : "text-win"}
          />
          <Row
            label="Live execution possible"
            value={String(health.data?.live_execution_possible)}
            tone={health.data?.live_execution_possible ? "text-loss" : "text-win"}
          />
          <Row label="Market data provider" value={health.data?.market_data_provider} />
          <Row label="Demo mode" value={String(health.data?.demo_mode)} />
        </Card>
        <p className="mt-3 text-xs text-muted">
          Live trading is disabled by default and can never be enabled silently. Promotion requires an
          explicit, audited, multi-step confirmation flow. Robinhood agentic options trading is
          unavailable as of 2026-06; the integration is mocked.
        </p>
      </Section>
    </div>
  );
}

function Row({ label, value, tone = "" }: { label: string; value: any; tone?: string }) {
  return (
    <div className="flex items-center justify-between">
      <span className="text-muted">{label}</span>
      <span className={tone}>{value ?? "—"}</span>
    </div>
  );
}
