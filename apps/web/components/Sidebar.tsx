"use client";

import Link from "next/link";
import { usePathname } from "next/navigation";

const NAV: { section: string; items: { href: string; label: string }[] }[] = [
  {
    section: "Trade",
    items: [
      { href: "/", label: "Overview" },
      { href: "/opportunities", label: "AI Decisions" },
      { href: "/ideas", label: "My Stock Ideas" },
      { href: "/trades", label: "Paper Trades" },
      { href: "/positions", label: "Open Positions" },
    ],
  },
  {
    section: "Analyze",
    items: [
      { href: "/performance", label: "Performance" },
      { href: "/readiness", label: "Robinhood Readiness" },
    ],
  },
  {
    section: "Control",
    items: [
      { href: "/risk", label: "Risk Center" },
      { href: "/audit", label: "Audit Log" },
      { href: "/settings", label: "Settings" },
    ],
  },
];

export function Sidebar() {
  const pathname = usePathname();
  return (
    <aside className="sticky top-0 hidden h-screen w-[244px] shrink-0 flex-col border-r border-border bg-panel/50 px-4 py-5 backdrop-blur-sm md:flex">
      <Link href="/" className="mb-8 flex items-center gap-2.5 px-1">
        <span className="grid h-9 w-9 place-items-center rounded-xl bg-gradient-to-br from-accent to-[#0e9e6c] text-[#04150e] shadow-glow">
          <svg width="18" height="18" viewBox="0 0 24 24" fill="none" aria-hidden="true">
            <path
              d="M4 16.5 10 10l3.5 3L20 6"
              stroke="currentColor"
              strokeWidth="2.4"
              strokeLinecap="round"
              strokeLinejoin="round"
            />
            <circle cx="20" cy="6" r="1.9" fill="currentColor" />
          </svg>
        </span>
        <span className="leading-none">
          <span className="block font-display text-[17px] font-bold tracking-tight text-white">
            OptionPilot
          </span>
          <span className="mt-1.5 block text-[10px] uppercase tracking-[0.18em] text-muted">
            paper-first
          </span>
        </span>
      </Link>

      <nav className="flex-1 space-y-6 overflow-y-auto">
        {NAV.map((group) => (
          <div key={group.section}>
            <div className="mb-1.5 px-3 text-[10px] font-semibold uppercase tracking-[0.16em] text-muted/60">
              {group.section}
            </div>
            <div className="space-y-0.5">
              {group.items.map((item) => {
                const active = pathname === item.href;
                return (
                  <Link
                    key={item.href}
                    href={item.href}
                    className={`relative flex items-center rounded-lg px-3 py-2 text-[13.5px] transition-colors ${
                      active
                        ? "bg-panel2 font-medium text-white"
                        : "text-muted hover:bg-panel2/60 hover:text-[#dfe3ec]"
                    }`}
                  >
                    {active ? (
                      <span className="absolute left-0 top-1/2 h-5 w-[3px] -translate-y-1/2 rounded-full bg-accent" />
                    ) : null}
                    {item.label}
                  </Link>
                );
              })}
            </div>
          </div>
        ))}
      </nav>

      <div className="mt-4 rounded-xl border border-border/70 bg-panel2/40 p-3">
        <div className="flex items-center gap-1.5 text-[11px] font-medium text-[#cdd3e0]">
          <span className="h-1.5 w-1.5 rounded-full bg-accent" />
          Paper mode
        </div>
        <div className="mt-1 text-[11px] leading-snug text-muted">
          Live execution disabled — nothing here uses real money.
        </div>
      </div>
    </aside>
  );
}
