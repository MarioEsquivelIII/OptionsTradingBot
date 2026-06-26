"use client";

import { useState } from "react";
import { useQuery } from "@tanstack/react-query";
import { apiGet } from "@/lib/api";
import { PageTitle, Card, Badge } from "@/components/ui";
import { money, timeAgo } from "@/lib/format";

const INITIAL = 30;

const ACTION_TONE: Record<string, string> = {
  BUY_CALL: "border-win/40 bg-win/10 text-win",
  BUY_PUT: "border-loss/40 bg-loss/10 text-loss",
  WATCH: "border-breakeven/40 bg-breakeven/10 text-breakeven",
  NO_TRADE: "border-border text-muted",
  REJECTED_BY_RISK_ENGINE: "border-loss/40 text-loss",
};

const VERDICT_TONE: Record<string, string> = {
  traded: "border-win/40 bg-win/10 text-win",
  below: "border-breakeven/30 bg-breakeven/10 text-breakeven",
  watch: "border-breakeven/30 text-breakeven",
  none: "border-border text-muted",
  risk: "border-loss/40 bg-loss/10 text-loss",
  skipped: "border-border text-muted",
};

export default function DecisionsPage() {
  const { data, isLoading } = useQuery({
    queryKey: ["opportunities"],
    queryFn: () => apiGet("/api/v1/opportunities"),
    refetchInterval: 30000,
  });
  const [page, setPage] = useState(0);

  const items: any[] = data?.items ?? [];
  const pageCount = Math.max(1, Math.ceil(items.length / INITIAL));
  const cur = Math.min(page, pageCount - 1);
  const shown = items.slice(cur * INITIAL, cur * INITIAL + INITIAL);
  const counts: Record<string, number> = items.reduce((a, r) => {
    const k = r.verdict?.kind ?? "none";
    a[k] = (a[k] ?? 0) + 1;
    return a;
  }, {} as Record<string, number>);

  return (
    <div>
      <PageTitle
        title="AI Decisions"
        subtitle="Every scan rotation, this is what the AI decided for each ticker and whether it cleared both gates. The bot auto-trades the ones marked “Auto-traded” — nothing for you to click."
      />

      {isLoading ? (
        <p className="text-muted">Loading…</p>
      ) : items.length ? (
        <>
          <div className="mb-4 flex flex-wrap gap-2">
            <Badge tone={VERDICT_TONE.traded}>{counts.traded ?? 0} auto-traded</Badge>
            <Badge tone={VERDICT_TONE.below}>{counts.below ?? 0} below bar</Badge>
            <Badge tone={VERDICT_TONE.watch}>{counts.watch ?? 0} watch</Badge>
            <Badge tone={VERDICT_TONE.none}>{counts.none ?? 0} no trade</Badge>
            {counts.risk ? <Badge tone={VERDICT_TONE.risk}>{counts.risk} risk-blocked</Badge> : null}
          </div>

          <Card className="!p-0">
            <div className="divide-y divide-border/50">
              {shown.map((r) => (
                <DecisionRow key={r.id} r={r} />
              ))}
            </div>
          </Card>

          {items.length > INITIAL ? (
            <div className="mt-5 flex items-center justify-center gap-3 text-sm">
              <button className="btn" disabled={cur === 0} onClick={() => setPage(cur - 1)}>
                ← Prev
              </button>
              <span className="text-muted">
                Page <span className="text-[#cdd3e0]">{cur + 1}</span> of {pageCount}
                <span className="ml-2 text-xs">· {items.length} decisions</span>
              </span>
              <button
                className="btn"
                disabled={cur >= pageCount - 1}
                onClick={() => setPage(cur + 1)}
              >
                Next →
              </button>
            </div>
          ) : (
            <p className="mt-3 text-center text-xs text-muted">
              {items.length} decision{items.length === 1 ? "" : "s"}
            </p>
          )}
        </>
      ) : (
        <Card>
          <p className="py-6 text-center text-muted">
            No scans yet — the bot runs automatically every ~30 min.
          </p>
        </Card>
      )}
    </div>
  );
}

function DecisionRow({ r }: { r: any }) {
  const [open, setOpen] = useState(false);
  const sig = r.signal ?? {};
  const v = r.verdict ?? {};
  const t = sig.thesis ?? {};
  const summary = (t.summary ?? "").trim();
  const sc = r.scores ?? {};

  return (
    <div className="px-5 py-3.5">
      <button
        onClick={() => setOpen((o) => !o)}
        className="flex w-full flex-col gap-1.5 text-left sm:flex-row sm:items-start sm:justify-between sm:gap-4"
      >
        <div className="min-w-0">
          <div className="flex flex-wrap items-center gap-2">
            <span className="w-3 text-muted">{open ? "▾" : "▸"}</span>
            <span className="font-mono text-sm font-semibold">{sig.ticker ?? "—"}</span>
            <Badge tone={ACTION_TONE[r.recommended_action] ?? ""}>{r.recommended_action}</Badge>
            <Badge tone={VERDICT_TONE[v.kind] ?? "text-muted"}>
              {v.kind === "traded" ? "✓ " : ""}
              {v.label}
            </Badge>
          </div>
          {!open && summary ? (
            <p className="mt-1.5 line-clamp-1 max-w-2xl pl-5 text-xs text-muted">{summary}</p>
          ) : null}
        </div>
        <div className="flex shrink-0 items-center gap-3 whitespace-nowrap pl-5 text-xs text-muted sm:pl-0">
          {sc.catalyst != null ? (
            <span>
              cat <span className="font-mono tnum text-[#cdd3e0]">{sc.catalyst}</span>
            </span>
          ) : null}
          <span>
            conf <span className="font-mono tnum text-[#cdd3e0]">{r.confidence ?? "—"}</span>
          </span>
          <span>{timeAgo(r.created_at)}</span>
        </div>
      </button>

      {open ? (
        <div className="mt-3 space-y-3 rounded-xl border border-border/60 bg-bg/40 p-4">
          {summary ? <p className="text-sm text-[#cdd3e0]">{summary}</p> : null}
          <div className="grid grid-cols-1 gap-3 md:grid-cols-2">
            <EvidenceList title="Supporting" tone="text-win" items={t.supporting ?? []} />
            <EvidenceList title="Why not / risks" tone="text-loss" items={t.contradictory ?? []} />
          </div>
          <div className="flex flex-wrap gap-1.5 text-[11px] text-muted">
            <ScoreChip label="Evidence" v={sc.evidence} />
            <ScoreChip label="Materiality" v={sc.materiality} />
            <ScoreChip label="Direction" v={sc.directional_clarity} />
            <ScoreChip label="Freshness" v={sc.freshness} />
            <ScoreChip label="Options" v={sc.options_quality} />
            <ScoreChip label="Model" v={sc.model_agreement} />
          </div>
          {v.detail ? (
            <p className="text-xs text-muted">
              <span className="text-[#cdd3e0]">Verdict:</span> {v.label} — {v.detail}
            </p>
          ) : null}
          {r.contract_symbol ? (
            <p className="text-xs text-muted">
              Contract <span className="font-mono text-[#cdd3e0]">{r.contract_symbol}</span> · strike{" "}
              {r.suggested_strike ?? "—"} · exp {r.suggested_expiration ?? "—"} · max loss/contract{" "}
              {money(r.estimated_maximum_loss)}
            </p>
          ) : null}
        </div>
      ) : null}
    </div>
  );
}

function ScoreChip({ label, v }: { label: string; v: number | null | undefined }) {
  return (
    <span className="rounded border border-border px-1.5 py-0.5">
      {label} <span className="font-mono tnum text-[#cdd3e0]">{v ?? "—"}</span>
    </span>
  );
}

function EvidenceList({ title, tone, items }: { title: string; tone: string; items: string[] }) {
  return (
    <div className="rounded-lg border border-border/60 bg-panel2/40 p-3">
      <div className={`mb-1.5 text-[11px] font-semibold uppercase tracking-wide ${tone}`}>
        {title}
      </div>
      <ul className="space-y-1 text-xs text-muted">
        {items.length ? (
          items.slice(0, 6).map((it, i) => <li key={i}>• {it}</li>)
        ) : (
          <li>None noted.</li>
        )}
      </ul>
    </div>
  );
}
