"use client";

import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { useState } from "react";
import { apiGet, apiPost } from "@/lib/api";
import { PageTitle, Card } from "@/components/ui";
import { money } from "@/lib/format";

export default function PositionsPage() {
  const qc = useQueryClient();
  const [msg, setMsg] = useState<string | null>(null);
  const { data, isLoading } = useQuery({
    queryKey: ["positions"],
    queryFn: () => apiGet("/api/v1/positions"),
  });

  const close = useMutation({
    mutationFn: ({ id, qty }: { id: string; qty: number }) =>
      apiPost(`/api/v1/trades/${id}/close`, { quantity: qty, reason: "USER_MANUAL" }),
    onSuccess: (d: any) => {
      setMsg(d.approved ? `Closed: ${d.trade_cycle?.outcome ?? ""}` : `Blocked: ${d.message}`);
      qc.invalidateQueries({ queryKey: ["positions"] });
      qc.invalidateQueries({ queryKey: ["trades"] });
      qc.invalidateQueries({ queryKey: ["overview"] });
    },
    onError: (e: Error) => setMsg(e.message),
  });

  return (
    <div>
      <PageTitle title="Open Positions" subtitle="Close fully or partially. Exits use limit logic with conservative slippage." />
      <Card>
        {isLoading ? (
          <p className="text-muted">Loading…</p>
        ) : data?.items?.length ? (
          <table>
            <thead>
              <tr>
                <th>Symbol</th>
                <th>Type</th>
                <th>Open Qty</th>
                <th>Entry Cost</th>
                <th>Initial Risk</th>
                <th>Expiration</th>
                <th></th>
              </tr>
            </thead>
            <tbody>
              {data.items.map((p: any) => (
                <tr key={p.id}>
                  <td className="font-medium">{p.option_symbol}</td>
                  <td>{p.option_type}</td>
                  <td>{p.current_open_quantity}</td>
                  <td>{money(p.total_entry_cost)}</td>
                  <td>{money(p.initial_risk)}</td>
                  <td>{p.expiration_date}</td>
                  <td className="space-x-2 text-right">
                    <button className="btn" onClick={() => close.mutate({ id: p.id, qty: 1 })}>
                      Close 1
                    </button>
                    <button
                      className="btn"
                      onClick={() => close.mutate({ id: p.id, qty: p.current_open_quantity })}
                    >
                      Close all
                    </button>
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
        ) : (
          <p className="py-6 text-center text-muted">No open positions.</p>
        )}
        {msg ? <p className="mt-3 text-sm text-muted">{msg}</p> : null}
      </Card>
    </div>
  );
}
