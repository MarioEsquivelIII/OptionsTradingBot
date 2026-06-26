"use client";

import { useQuery } from "@tanstack/react-query";
import { apiGet } from "@/lib/api";
import { PageTitle, Card } from "@/components/ui";
import { money, num, outcomeColor } from "@/lib/format";

export default function TradesPage() {
  const { data, isLoading } = useQuery({
    queryKey: ["trades"],
    queryFn: () => apiGet("/api/v1/trades"),
  });

  return (
    <div>
      <PageTitle title="Paper Trades" subtitle="One complete position lifecycle = one trade." />
      <Card>
        {isLoading ? (
          <p className="text-muted">Loading…</p>
        ) : data?.items?.length ? (
          <table>
            <thead>
              <tr>
                <th>Symbol</th>
                <th>Type</th>
                <th>Status</th>
                <th>Outcome</th>
                <th>Entry</th>
                <th>Exit</th>
                <th>Realized P&L</th>
                <th>R</th>
              </tr>
            </thead>
            <tbody>
              {data.items.map((t: any) => (
                <tr key={t.id}>
                  <td className="font-medium">{t.option_symbol}</td>
                  <td>{t.option_type}</td>
                  <td>{t.status}</td>
                  <td className={outcomeColor(t.outcome)}>{t.outcome}</td>
                  <td>{money(t.total_entry_cost)}</td>
                  <td>{money(t.total_exit_value)}</td>
                  <td className={parseFloat(t.realized_pnl) >= 0 ? "text-win" : "text-loss"}>
                    {money(t.realized_pnl)}
                  </td>
                  <td>{t.r_multiple ? `${num(t.r_multiple)}R` : "—"}</td>
                </tr>
              ))}
            </tbody>
          </table>
        ) : (
          <p className="py-6 text-center text-muted">No trades yet.</p>
        )}
      </Card>
    </div>
  );
}
