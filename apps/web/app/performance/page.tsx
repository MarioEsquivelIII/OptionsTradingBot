"use client";

import { useQuery } from "@tanstack/react-query";
import { apiGet } from "@/lib/api";
import { PageTitle, Card, Section, Stat } from "@/components/ui";
import { EquityChart } from "@/components/charts";
import { money, num, pct } from "@/lib/format";

export default function PerformancePage() {
  const perf = useQuery({ queryKey: ["perf-summary"], queryFn: () => apiGet("/api/v1/performance/summary") });
  const calib = useQuery({ queryKey: ["calibration"], queryFn: () => apiGet("/api/v1/performance/calibration") });
  const p = perf.data ?? {};

  return (
    <div>
      <PageTitle title="Performance" subtitle="Metrics computed with Decimal arithmetic. No claim of profitability." />

      <div className="mb-8 grid grid-cols-2 gap-4 md:grid-cols-4">
        <Stat label="Net P&L" value={money(p.net_pnl)} tone={parseFloat(p.net_pnl ?? "0") >= 0 ? "text-win" : "text-loss"} />
        <Stat label="Profit Factor" value={p.profit_factor ?? "—"} />
        <Stat label="R Expectancy" value={`${num(p.r_expectancy)}R`} />
        <Stat label="Dollar Expectancy" value={money(p.dollar_expectancy)} />
        <Stat label="Win Rate" value={p.win_rate ? pct(p.win_rate) : "—"} />
        <Stat label="Avg Win / Loss" value={`${money(p.average_win)} / ${money(p.average_loss)}`} />
        <Stat label="Max Drawdown" value={pct(p.max_drawdown)} tone="text-loss" />
        <Stat label="Completed" value={p.completed_trades} />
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

      <Section title="Confidence Calibration">
        <Card>
          <p className="mb-3 text-xs text-muted">{calib.data?.note}</p>
          <table>
            <thead>
              <tr>
                <th>Confidence</th>
                <th>Trades</th>
                <th>Win Rate</th>
                <th>Total P&L</th>
              </tr>
            </thead>
            <tbody>
              {(calib.data?.buckets ?? []).map((b: any) => (
                <tr key={b.range}>
                  <td>{b.range}%</td>
                  <td>{b.trades}</td>
                  <td>{b.win_rate != null ? pct(b.win_rate) : "—"}</td>
                  <td>{money(b.total_pnl)}</td>
                </tr>
              ))}
            </tbody>
          </table>
        </Card>
      </Section>

      <Section title="By Ticker / Calls vs Puts">
        <div className="grid grid-cols-1 gap-4 md:grid-cols-2">
          <Card>
            <div className="stat-label mb-2">P&L by ticker</div>
            {Object.entries(p.by_ticker ?? {}).map(([k, v]) => (
              <div key={k} className="flex justify-between text-sm">
                <span>{k}</span>
                <span className={parseFloat(v as string) >= 0 ? "text-win" : "text-loss"}>{money(v as string)}</span>
              </div>
            ))}
          </Card>
          <Card>
            <div className="stat-label mb-2">Calls vs Puts</div>
            <div className="flex justify-between text-sm">
              <span>Calls</span>
              <span>{money(p.calls_vs_puts?.calls)}</span>
            </div>
            <div className="flex justify-between text-sm">
              <span>Puts</span>
              <span>{money(p.calls_vs_puts?.puts)}</span>
            </div>
          </Card>
        </div>
      </Section>
    </div>
  );
}
