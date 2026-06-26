"use client";

import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { useState } from "react";
import { apiGet, apiPost } from "@/lib/api";
import { Card, PageTitle, Section } from "@/components/ui";
import { RecommendationCard } from "@/components/RecommendationCard";

export default function IdeasPage() {
  const qc = useQueryClient();
  const [ticker, setTicker] = useState("AAPL");
  const [direction, setDirection] = useState("AI_DECIDES");
  const [thesis, setThesis] = useState("");
  const [result, setResult] = useState<any>(null);

  const ideas = useQuery({ queryKey: ["ideas"], queryFn: () => apiGet("/api/v1/user-ideas") });

  const submit = useMutation({
    mutationFn: () =>
      apiPost("/api/v1/user-ideas", {
        ticker,
        requested_direction: direction,
        user_thesis: thesis || null,
      }),
    onSuccess: (data) => {
      setResult(data);
      qc.invalidateQueries({ queryKey: ["ideas"] });
      qc.invalidateQueries({ queryKey: ["opportunities"] });
    },
  });

  return (
    <div>
      <PageTitle title="My Stock Ideas" subtitle="Enter a ticker and your thesis. The system analyses it and recommends a call, put, watch, or no trade." />

      <Section title="Analyse a ticker">
        <Card className="space-y-3">
          <div className="grid grid-cols-1 gap-3 md:grid-cols-3">
            <div>
              <label className="stat-label">Ticker</label>
              <input
                className="mt-1 w-full rounded-md border border-border bg-panel2 px-3 py-2"
                value={ticker}
                onChange={(e) => setTicker(e.target.value.toUpperCase())}
              />
            </div>
            <div>
              <label className="stat-label">Your view</label>
              <select
                className="mt-1 w-full rounded-md border border-border bg-panel2 px-3 py-2"
                value={direction}
                onChange={(e) => setDirection(e.target.value)}
              >
                <option value="AI_DECIDES">Let the model decide</option>
                <option value="BULLISH">Bullish</option>
                <option value="BEARISH">Bearish</option>
              </select>
            </div>
          </div>
          <div>
            <label className="stat-label">Thesis (optional)</label>
            <textarea
              className="mt-1 w-full rounded-md border border-border bg-panel2 px-3 py-2"
              rows={2}
              value={thesis}
              onChange={(e) => setThesis(e.target.value)}
              placeholder="e.g. New product cycle and improving margins"
            />
          </div>
          <button className="btn-accent" disabled={submit.isPending} onClick={() => submit.mutate()}>
            {submit.isPending ? "Analysing…" : "Analyse"}
          </button>
          {submit.isError ? (
            <p className="text-sm text-loss">{(submit.error as Error).message}</p>
          ) : null}
        </Card>
      </Section>

      {result?.recommendation ? (
        <Section title="Recommendation">
          <RecommendationCard rec={result.recommendation} showActions />
        </Section>
      ) : null}

      <Section title="Submitted ideas">
        <Card>
          {ideas.data?.items?.length ? (
            <table>
              <thead>
                <tr>
                  <th>Ticker</th>
                  <th>Direction</th>
                  <th>Status</th>
                  <th>Submitted</th>
                </tr>
              </thead>
              <tbody>
                {ideas.data.items.map((i: any) => (
                  <tr key={i.id}>
                    <td className="font-medium">{i.ticker}</td>
                    <td>{i.requested_direction}</td>
                    <td>{i.analysis_status}</td>
                    <td className="text-muted">{new Date(i.submitted_at).toLocaleString()}</td>
                  </tr>
                ))}
              </tbody>
            </table>
          ) : (
            <p className="py-6 text-center text-muted">No ideas submitted yet.</p>
          )}
        </Card>
      </Section>
    </div>
  );
}
