"use client";

import {
  Area,
  AreaChart,
  Bar,
  BarChart,
  CartesianGrid,
  Cell,
  ResponsiveContainer,
  Tooltip,
  XAxis,
  YAxis,
} from "recharts";

const GRID = "#222631";
const AXIS = "#888f9e";
const TIP = { background: "#1b1e26", border: "1px solid #272b35", borderRadius: 10, fontSize: 12 };

export function EquityChart({ data }: { data: { label: string; equity: string }[] }) {
  const points = data.map((d, i) => ({ i, equity: parseFloat(d.equity) }));
  return (
    <ResponsiveContainer width="100%" height={260}>
      <AreaChart data={points} margin={{ top: 10, right: 10, left: 0, bottom: 0 }}>
        <defs>
          <linearGradient id="eq" x1="0" y1="0" x2="0" y2="1">
            <stop offset="0%" stopColor="#1fc98a" stopOpacity={0.45} />
            <stop offset="100%" stopColor="#1fc98a" stopOpacity={0} />
          </linearGradient>
        </defs>
        <CartesianGrid stroke={GRID} strokeDasharray="3 3" />
        <XAxis dataKey="i" stroke={AXIS} fontSize={11} tickLine={false} />
        <YAxis stroke={AXIS} fontSize={11} domain={["auto", "auto"]} tickLine={false} />
        <Tooltip contentStyle={TIP} formatter={(v: number) => `$${v.toLocaleString()}`} />
        <Area type="monotone" dataKey="equity" stroke="#1fc98a" fill="url(#eq)" strokeWidth={2} />
      </AreaChart>
    </ResponsiveContainer>
  );
}

export function DistributionChart({
  distribution,
}: {
  distribution: { WIN: number; LOSS: number; BREAKEVEN: number };
}) {
  const data = [
    { name: "Win", value: distribution.WIN, color: "#28d49b" },
    { name: "Loss", value: distribution.LOSS, color: "#f05d6c" },
    { name: "Breakeven", value: distribution.BREAKEVEN, color: "#eeb53f" },
  ];
  return (
    <ResponsiveContainer width="100%" height={220}>
      <BarChart data={data}>
        <CartesianGrid stroke={GRID} strokeDasharray="3 3" />
        <XAxis dataKey="name" stroke={AXIS} fontSize={11} tickLine={false} />
        <YAxis stroke={AXIS} fontSize={11} allowDecimals={false} tickLine={false} />
        <Tooltip contentStyle={TIP} cursor={{ fill: "rgba(255,255,255,0.03)" }} />
        <Bar dataKey="value" radius={[6, 6, 0, 0]}>
          {data.map((d) => (
            <Cell key={d.name} fill={d.color} />
          ))}
        </Bar>
      </BarChart>
    </ResponsiveContainer>
  );
}
