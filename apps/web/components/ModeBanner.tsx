"use client";

import { useEffect, useState } from "react";
import { useQuery } from "@tanstack/react-query";
import { apiGet } from "@/lib/api";

const MODE_COPY: Record<string, { label: string; tone: string; dot: string }> = {
  PAPER: { label: "Paper trading", tone: "border-accent/40 bg-accent/10 text-accent", dot: "bg-accent" },
  SHADOW: { label: "Shadow mode", tone: "border-breakeven/40 bg-breakeven/10 text-breakeven", dot: "bg-breakeven" },
  LIVE_APPROVAL: { label: "Live — manual approval", tone: "border-loss/40 bg-loss/10 text-loss", dot: "bg-loss" },
  LIVE_AUTOMATIC: { label: "Live — automatic", tone: "border-loss/50 bg-loss/15 text-loss", dot: "bg-loss" },
  SUSPENDED: { label: "Suspended", tone: "border-loss/40 bg-loss/10 text-loss", dot: "bg-loss" },
};

function useCountdown(target?: string | null) {
  const [remaining, setRemaining] = useState<number | null>(null);
  useEffect(() => {
    if (!target) {
      setRemaining(null);
      return;
    }
    const t = new Date(target).getTime();
    const tick = () => setRemaining(Math.max(0, Math.round((t - Date.now()) / 1000)));
    tick();
    const id = setInterval(tick, 1000);
    return () => clearInterval(id);
  }, [target]);
  return remaining;
}

function fmt(s: number) {
  return `${Math.floor(s / 60)}:${String(s % 60).padStart(2, "0")}`;
}

export function ModeBanner() {
  const { data } = useQuery({
    queryKey: ["overview"],
    queryFn: () => apiGet("/api/v1/overview"),
    refetchInterval: 15000,
  });

  const mode = data?.mode ?? "PAPER";
  const copy = MODE_COPY[mode] ?? MODE_COPY.PAPER;
  const killActive = data?.kill_switch?.active;
  const liveOn = data?.live_execution_possible;
  const remaining = useCountdown(data?.next_scan_at);

  return (
    <header className="sticky top-0 z-20 border-b border-border bg-bg/80 px-5 py-3 backdrop-blur-md md:px-8">
      <div className="mx-auto flex max-w-[1180px] flex-wrap items-center justify-between gap-3">
        <div className="flex flex-wrap items-center gap-2.5">
          <span className={`badge ${copy.tone}`}>
            <span className={`mr-0.5 inline-block h-1.5 w-1.5 rounded-full ${copy.dot}`} />
            {copy.label}
          </span>
          {data?.demo_mode ? <span className="badge">Demo data</span> : null}
          {remaining != null ? (
            <span className="badge" title="Time until the scanner analyses the next 30 tickers">
              <span className="mr-0.5 inline-block h-1.5 w-1.5 animate-pulse rounded-full bg-accent" />
              {remaining > 1 ? (
                <>
                  Next scan
                  <span className="ml-1 font-mono tnum text-[#cdd3e0]">{fmt(remaining)}</span>
                </>
              ) : (
                "Scanning…"
              )}
            </span>
          ) : null}
        </div>
        <div className="flex flex-wrap items-center gap-2.5">
          {killActive ? (
            <span className="badge animate-pulse border-loss/50 bg-loss/15 text-loss">
              Kill switch active{data?.kill_switch?.reason ? ` · ${data.kill_switch.reason}` : ""}
            </span>
          ) : null}
          <span className="flex items-center gap-1.5 text-xs text-muted">
            <span className="hidden sm:inline">Live execution</span>
            <span
              className={`inline-flex items-center gap-1 rounded-full border px-2 py-0.5 text-[11px] font-medium ${
                liveOn ? "border-loss/40 bg-loss/10 text-loss" : "border-win/30 bg-win/10 text-win"
              }`}
            >
              <span className={`h-1.5 w-1.5 rounded-full ${liveOn ? "bg-loss" : "bg-win"}`} />
              {liveOn ? "Enabled" : "Disabled"}
            </span>
          </span>
        </div>
      </div>
    </header>
  );
}
