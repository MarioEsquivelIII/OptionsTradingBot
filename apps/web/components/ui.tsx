import React from "react";

export function Card({
  children,
  className = "",
  hover = false,
}: {
  children: React.ReactNode;
  className?: string;
  hover?: boolean;
}) {
  return <div className={`card ${hover ? "card-hover" : ""} ${className}`}>{children}</div>;
}

export function Stat({
  label,
  value,
  sub,
  tone = "",
}: {
  label: string;
  value: React.ReactNode;
  sub?: React.ReactNode;
  tone?: string;
}) {
  return (
    <div className="card">
      <div className="stat-label">{label}</div>
      <div className={`stat-value mt-2.5 ${tone}`}>{value}</div>
      {sub ? <div className="mt-2 text-xs text-muted">{sub}</div> : null}
    </div>
  );
}

export function Section({
  title,
  children,
  actions,
  kicker,
}: {
  title: string;
  children: React.ReactNode;
  actions?: React.ReactNode;
  kicker?: string;
}) {
  return (
    <section className="mb-9">
      <div className="mb-4 flex items-end justify-between gap-3">
        <div>
          {kicker ? <div className="kicker mb-1.5">{kicker}</div> : null}
          <h2 className="font-display text-lg font-semibold tracking-tight">{title}</h2>
        </div>
        {actions}
      </div>
      {children}
    </section>
  );
}

export function PageTitle({ title, subtitle }: { title: string; subtitle?: string }) {
  return (
    <div className="mb-7">
      <h1 className="font-display text-[28px] font-bold leading-tight tracking-tight">{title}</h1>
      {subtitle ? <p className="mt-2 max-w-2xl text-sm leading-relaxed text-muted">{subtitle}</p> : null}
    </div>
  );
}

export function Badge({ children, tone = "" }: { children: React.ReactNode; tone?: string }) {
  return <span className={`badge ${tone}`}>{children}</span>;
}
