"use client";

import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { useState } from "react";
import { apiGet, apiPost } from "@/lib/api";
import { PageTitle, Card, Section } from "@/components/ui";

export default function RiskPage() {
  const qc = useQueryClient();
  const [reason, setReason] = useState("Manual stop");
  const ks = useQuery({ queryKey: ["killswitch"], queryFn: () => apiGet("/api/v1/risk/kill-switch") });
  const events = useQuery({ queryKey: ["risk-events"], queryFn: () => apiGet("/api/v1/risk/events") });

  const activate = useMutation({
    mutationFn: (full: boolean) =>
      apiPost("/api/v1/risk/kill-switch", { reason, full_shutdown: full }),
    onSuccess: () => {
      qc.invalidateQueries({ queryKey: ["killswitch"] });
      qc.invalidateQueries({ queryKey: ["overview"] });
    },
  });
  const deactivate = useMutation({
    mutationFn: () => apiPost("/api/v1/risk/kill-switch/deactivate", {}),
    onSuccess: () => {
      qc.invalidateQueries({ queryKey: ["killswitch"] });
      qc.invalidateQueries({ queryKey: ["overview"] });
    },
  });

  const active = ks.data?.active;

  return (
    <div>
      <PageTitle title="Risk Center" subtitle="Emergency kill switch and risk events." />

      <Section title="Global Kill Switch">
        <Card className="space-y-3">
          <div className={`text-xl font-bold ${active ? "text-loss" : "text-win"}`}>
            {active ? "⛔ ACTIVE — new orders blocked" : "Inactive"}
          </div>
          {active ? (
            <p className="text-sm text-muted">
              Reason: {ks.data?.reason} · Blocks paper: {String(ks.data?.blocks_paper)}
            </p>
          ) : null}
          <input
            className="w-full rounded-md border border-border bg-panel2 px-3 py-2 text-sm"
            value={reason}
            onChange={(e) => setReason(e.target.value)}
            placeholder="Reason"
          />
          <div className="flex gap-2">
            <button className="btn" disabled={active} onClick={() => activate.mutate(false)}>
              Activate (live only)
            </button>
            <button
              className="btn-accent"
              disabled={active}
              onClick={() => activate.mutate(true)}
            >
              Activate (full shutdown)
            </button>
            <button className="btn" disabled={!active} onClick={() => deactivate.mutate()}>
              Deactivate
            </button>
          </div>
          <p className="text-xs text-muted">
            The kill switch never reactivates itself. Open positions are preserved for manual review.
          </p>
        </Card>
      </Section>

      <Section title="Risk Events">
        <Card>
          {events.data?.items?.length ? (
            <table>
              <thead>
                <tr>
                  <th>Severity</th>
                  <th>Rule</th>
                  <th>Description</th>
                  <th>When</th>
                </tr>
              </thead>
              <tbody>
                {events.data.items.map((e: any) => (
                  <tr key={e.id}>
                    <td>{e.severity}</td>
                    <td>{e.rule_name}</td>
                    <td className="text-muted">{e.description}</td>
                    <td className="text-muted">{new Date(e.created_at).toLocaleString()}</td>
                  </tr>
                ))}
              </tbody>
            </table>
          ) : (
            <p className="py-6 text-center text-muted">No risk events.</p>
          )}
        </Card>
      </Section>
    </div>
  );
}
