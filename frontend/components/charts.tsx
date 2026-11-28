"use client";
/**
 * Dashboard charts (Recharts). Backend decimal strings are converted to numbers only to draw shapes; every label and
 * tooltip shows the original server value formatted without arithmetic.
 */
import { Area, AreaChart, Bar, BarChart, CartesianGrid, Cell, Pie, PieChart, ResponsiveContainer, Tooltip, XAxis, YAxis } from "recharts";
import { money } from "@/lib/utils";

const C = ["var(--chart-1)", "var(--chart-2)", "var(--chart-3)", "var(--chart-4)", "var(--chart-5)"];

interface TipProps { active?: boolean; payload?: { name?: string; value?: number; color?: string; payload?: Record<string, unknown> }[]; label?: string }

function ChartTip({ active, payload, label, currency, raw }: TipProps & { currency?: string; raw?: boolean }) {
  if (!active || !payload?.length) return null;
  return (
    <div className="rounded-lg border bg-popover px-3 py-2 text-xs shadow-lg">
      {label && <p className="mb-1 font-medium">{label}</p>}
      {payload.map((p, i) => {
        const shown = (p.payload?.[`${p.name}__raw`] as string | undefined) ?? String(p.value ?? 0);
        return <p key={i} className="flex items-center gap-2"><span className="size-2 rounded-full" style={{ background: p.color }} />
          <span className="text-muted-foreground">{p.name}</span><span className="ml-auto font-medium tabular">{raw ? shown : money(shown, currency)}</span></p>;
      })}
    </div>
  );
}

export function TrendChart({ data, currency, series }: { data: Record<string, string | number>[]; currency: string; series: { key: string; label: string }[] }) {
  return (
    <div className="h-64 w-full">
      <ResponsiveContainer>
        <AreaChart data={data} margin={{ left: 4, right: 8, top: 8 }}>
          <defs>{series.map((s, i) => (
            <linearGradient key={s.key} id={`g-${s.key}`} x1="0" y1="0" x2="0" y2="1">
              <stop offset="5%" stopColor={C[i]} stopOpacity={0.35} /><stop offset="95%" stopColor={C[i]} stopOpacity={0.02} />
            </linearGradient>))}</defs>
          <CartesianGrid vertical={false} stroke="var(--border)" strokeDasharray="3 3" />
          <XAxis dataKey="label" tickLine={false} axisLine={false} tick={{ fill: "var(--muted-foreground)", fontSize: 11 }} />
          <YAxis tickLine={false} axisLine={false} width={56} tick={{ fill: "var(--muted-foreground)", fontSize: 11 }} tickFormatter={(v) => Intl.NumberFormat(undefined, { notation: "compact" }).format(v)} />
          <Tooltip content={<ChartTip currency={currency} />} />
          {series.map((s, i) => <Area key={s.key} type="monotone" dataKey={s.key} name={s.label} stroke={C[i]} strokeWidth={2} fill={`url(#g-${s.key})`} />)}
        </AreaChart>
      </ResponsiveContainer>
    </div>
  );
}

export function BarBreakdown({ data, currency }: { data: { name: string; value: number; raw: string }[]; currency?: string }) {
  return (
    <div className="h-56 w-full">
      <ResponsiveContainer>
        <BarChart data={data.map((d) => ({ name: d.name, Amount: d.value, Amount__raw: d.raw }))} layout="vertical" margin={{ left: 8, right: 16 }}>
          <CartesianGrid horizontal={false} stroke="var(--border)" strokeDasharray="3 3" />
          <XAxis type="number" hide />
          <YAxis type="category" dataKey="name" tickLine={false} axisLine={false} width={84} tick={{ fill: "var(--muted-foreground)", fontSize: 12 }} />
          <Tooltip cursor={{ fill: "var(--muted)" }} content={<ChartTip currency={currency} />} />
          <Bar dataKey="Amount" radius={[0, 6, 6, 0]} barSize={18}>{data.map((_, i) => <Cell key={i} fill={C[i % C.length]} />)}</Bar>
        </BarChart>
      </ResponsiveContainer>
    </div>
  );
}

export function Donut({ data, centre, sub }: { data: { name: string; value: number; color: string }[]; centre: string; sub: string }) {
  const empty = data.every((d) => d.value === 0);
  return (
    <div className="flex flex-wrap items-center gap-6">
      <div className="relative size-40 shrink-0">
        <ResponsiveContainer>
          <PieChart>
            <Pie data={empty ? [{ name: "none", value: 1, color: "var(--border)" }] : data} dataKey="value" nameKey="name" innerRadius={52} outerRadius={72} paddingAngle={empty ? 0 : 2} stroke="none">
              {(empty ? [{ color: "var(--border)" }] : data).map((d, i) => <Cell key={i} fill={d.color} />)}
            </Pie>
            {!empty && <Tooltip content={<ChartTip raw />} />}
          </PieChart>
        </ResponsiveContainer>
        <div className="pointer-events-none absolute inset-0 grid place-items-center text-center"><div><p className="text-2xl font-semibold tabular">{centre}</p><p className="text-[11px] text-muted-foreground">{sub}</p></div></div>
      </div>
      <ul className="min-w-40 flex-1 space-y-2 text-sm">{data.map((d) => (
        <li key={d.name} className="flex items-center gap-2"><span className="size-2.5 rounded-sm" style={{ background: d.color }} /><span className="text-muted-foreground">{d.name}</span>
          <span className="ml-auto font-medium tabular">{d.value}</span></li>))}</ul>
    </div>
  );
}
