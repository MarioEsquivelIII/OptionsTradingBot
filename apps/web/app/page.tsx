"use client";

import { useQuery } from "@tanstack/react-query";
import { apiGet } from "@/lib/api";
import { Card, PageTitle, Stat, Section } from "@/components/ui";
import { EquityChart, DistributionChart } from "@/components/charts";
import { money, num, pct } from "@/lib/format";

export default function OverviewPage() {
  const overview = useQuery({ queryKey: ["overview"], queryFn: () => apiGet("/api/v1/overview") });
  const perf = useQuery({
    queryKey: ["perf-summary"],
    queryFn: () => apiGet("/api/v1/performance/summary"),
  });

  if (overview.isLoading) return <p className="text-muted">Loading…</p>;
  const o = overview.data ?? {};
  const p = perf.data ?? {};
  const netTone = parseFloat(o.net_pnl ?? "0") >= 0 ? "text-win" : "text-loss";

  return (
    <div>
      <PageTitle
        title="Overview"
        subtitle="Paper-first. Live trading is disabled by default and can never be enabled silently."
      />

      <div className="mb-8 grid grid-cols-2 gap-4 md:grid-cols-4">
        <Stat label="Mode" value={o.mode} sub={`Promotion: ${o.promotion_status}`} />
        <Stat label="Paper Balance" value={money(o.paper_balance)} sub={`Start ${money(o.starting_balance)}`} />
        <Stat label="Net P&L" value={money(o.net_pnl)} tone={netTone} sub={`Return ${pct(o.total_return)}`} />
        <Stat label="Completed Trades" value={o.completed_trades} sub={`${o.open_trades} open`} />
        <Stat label="Win Rate" value={o.win_rate ? pct(o.win_rate) : "—"} sub={`Breakeven ${o.breakeven_rate ? pct(o.breakeven_rate) : "—"}`} />
        <Stat label="Profit Factor" value={o.profit_factor ?? "—"} />
        <Stat label="R Expectancy" value={`${num(o.r_expectancy)}R`} />
        <Stat
          label="Max Drawdown"
          value={pct(o.max_drawdown)}
          tone="text-loss"
          sub={`Current ${pct(o.current_drawdown)}`}
        />
      </div>

      <Section title="Equity Curve">
        <Card>
          {p.equity_curve?.length > 1 ? (
            <EquityChart data={p.equity_curve} />
          ) : (
            <p className="py-10 text-center text-muted">No completed trades yet.</p>
          )}
        </Card>
      </Section>

      <div className="grid grid-cols-1 gap-4 md:grid-cols-2">
        <Section title="Win / Loss / Breakeven">
          <Card>
            <DistributionChart
              distribution={p.distribution ?? { WIN: 0, LOSS: 0, BREAKEVEN: 0 }}
            />
          </Card>
        </Section>
        <Section title="Risk & Safety" kicker="Real-money guards">
          <Card className="space-y-3">
            <Row label="Kill switch" value={o.kill_switch?.active ? "ACTIVE" : "inactive"} tone={o.kill_switch?.active ? "text-loss" : "text-win"} />
            <Row label="Live trading (real money)" value={o.live_trading_enabled ? "enabled" : "disabled"} tone={o.live_trading_enabled ? "text-loss" : "text-win"} />
            <Row label="Automatic live trading" value={o.automatic_live_trading_enabled ? "enabled" : "disabled"} tone={o.automatic_live_trading_enabled ? "text-loss" : "text-win"} />
            <Row label="Daily risk limit" value={pct(o.daily_risk_limit_pct)} />
            <Row label="Weekly risk limit" value={pct(o.weekly_risk_limit_pct)} />
            <Row label="Current streak" value={String(o.current_streak)} />
            <p className="border-t border-border/60 pt-3 text-xs leading-relaxed text-muted">
              These are <span className="text-[#cdd3e0]">real-money</span> switches — correctly{" "}
              <span className="text-win">off</span>. Your autonomous{" "}
              <span className="text-accent">paper</span> trader runs separately and is unaffected.
            </p>
          </Card>
        </Section>
      </div>
    </div>
  );
}

function Row({ label, value, tone = "" }: { label: string; value: string; tone?: string }) {
  return (
    <div className="flex items-center justify-between text-sm">
      <span className="text-muted">{label}</span>
      <span className={tone}>{value}</span>
    </div>
  );
}
