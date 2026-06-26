"use client";

import { useMutation, useQueryClient } from "@tanstack/react-query";
import { useState } from "react";
import { apiPost } from "@/lib/api";
import { Card, Badge } from "@/components/ui";
import { money } from "@/lib/format";

const ACTION_TONE: Record<string, string> = {
  BUY_CALL: "border-win/40 bg-win/10 text-win",
  BUY_PUT: "border-loss/40 bg-loss/10 text-loss",
  WATCH: "border-breakeven/40 bg-breakeven/10 text-breakeven",
  NO_TRADE: "border-border text-muted",
  REJECTED_BY_RISK_ENGINE: "border-loss/40 text-loss",
};

export function RecommendationCard({ rec, showActions = false }: { rec: any; showActions?: boolean }) {
  const qc = useQueryClient();
  const [msg, setMsg] = useState<string | null>(null);
  const signal = rec.signal ?? {};
  const thesis = signal.thesis ?? {};
  const tradable = rec.recommended_action === "BUY_CALL" || rec.recommended_action === "BUY_PUT";

  const paperTrade = useMutation({
    mutationFn: () => apiPost(`/api/v1/opportunities/${rec.id}/paper-trade`, { quantity: 1 }),
    onSuccess: (d: any) => {
      setMsg(d.approved ? `Opened: ${d.message}` : `Rejected: ${d.decision.failed_rules?.join(", ")}`);
      qc.invalidateQueries({ queryKey: ["opportunities"] });
      qc.invalidateQueries({ queryKey: ["trades"] });
      qc.invalidateQueries({ queryKey: ["overview"] });
    },
    onError: (e: Error) => setMsg(e.message),
  });

  const reject = useMutation({
    mutationFn: () => apiPost(`/api/v1/opportunities/${rec.id}/reject`, { reason: "user_rejected" }),
    onSuccess: () => {
      setMsg("Rejected");
      qc.invalidateQueries({ queryKey: ["opportunities"] });
    },
  });

  return (
    <Card className="space-y-3">
      <div className="flex flex-wrap items-center justify-between gap-2">
        <div className="flex items-center gap-2">
          <span className="text-lg font-semibold">{signal.ticker ?? "—"}</span>
          <Badge tone={ACTION_TONE[rec.recommended_action] ?? ""}>{rec.recommended_action}</Badge>
          <Badge tone="text-muted">{signal.direction}</Badge>
          {rec.scores?.catalyst != null ? (
            <Badge tone="text-muted">Catalyst {rec.scores.catalyst}/100</Badge>
          ) : null}
          {rec.status === "PAPER_TRADED" ? (
            <Badge tone="border-win/40 bg-win/10 text-win">✓ Auto-traded</Badge>
          ) : null}
          {rec.status === "REJECTED" ? <Badge tone="text-muted">Rejected</Badge> : null}
        </div>
        <span className="text-sm text-muted">conf {rec.confidence}</span>
      </div>

      {thesis.summary ? <p className="text-sm">{thesis.summary}</p> : null}

      {rec.contract_symbol ? (
        <div className="grid grid-cols-2 gap-2 text-sm md:grid-cols-4">
          <Field label="Contract" value={rec.contract_symbol} />
          <Field label="Strike" value={money(rec.suggested_strike)} />
          <Field label="Expiration" value={rec.suggested_expiration} />
          <Field label="Max loss / contract" value={money(rec.estimated_maximum_loss)} />
        </div>
      ) : null}

      <div className="grid grid-cols-1 gap-3 md:grid-cols-2">
        <Evidence title="Supporting" items={thesis.supporting} tone="text-win" />
        <Evidence title="Contradictory" items={thesis.contradictory} tone="text-loss" />
      </div>

      {rec.scores ? (
        <div className="flex flex-wrap gap-2 text-xs text-muted">
          <span>Evidence {rec.scores.evidence}</span>
          <span>· Materiality {rec.scores.materiality}</span>
          <span>· Direction {rec.scores.directional_clarity}</span>
          <span>· Freshness {rec.scores.freshness}</span>
          <span>· Options {rec.scores.options_quality}</span>
          <span>· Model {rec.scores.model_agreement}</span>
        </div>
      ) : null}

      {showActions ? (
        rec.status === "PAPER_TRADED" ? (
          <div className="text-sm font-medium text-win">✓ Auto-traded by the bot</div>
        ) : tradable ? (
          <div className="flex flex-wrap items-center gap-2">
            <button
              className="btn-accent"
              disabled={paperTrade.isPending}
              onClick={() => paperTrade.mutate()}
            >
              Trade manually
            </button>
            <button className="btn" onClick={() => reject.mutate()}>
              Skip
            </button>
            <span className="text-xs text-muted">
              Optional — the bot already auto-trades setups that clear both gates.
            </span>
            {msg ? <span className="text-sm text-muted">{msg}</span> : null}
          </div>
        ) : (
          <div className="text-xs text-muted">{rec.recommended_action} — no trade action.</div>
        )
      ) : null}
    </Card>
  );
}

function Field({ label, value }: { label: string; value: any }) {
  return (
    <div>
      <div className="stat-label">{label}</div>
      <div className="truncate">{value ?? "—"}</div>
    </div>
  );
}

function Evidence({ title, items, tone }: { title: string; items?: string[]; tone: string }) {
  return (
    <div className="rounded-md border border-border bg-panel2 p-3">
      <div className={`mb-1 text-xs font-semibold uppercase ${tone}`}>{title}</div>
      <ul className="list-inside list-disc space-y-1 text-xs text-muted">
        {(items ?? []).slice(0, 5).map((it, i) => (
          <li key={i}>{it}</li>
        ))}
        {!items?.length ? <li>None</li> : null}
      </ul>
    </div>
  );
}
