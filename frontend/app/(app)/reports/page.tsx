"use client";
import { Suspense, useEffect, useState } from "react";
import { useSearchParams } from "next/navigation";
import { Download, FileSpreadsheet, Play } from "lucide-react";
import { toast } from "sonner";
import { api, errorMessage } from "@/lib/api";
import { useSession } from "@/lib/session";
import { cn, money } from "@/lib/utils";
import { Button } from "@/components/ui/button";
import { Card, Input, TBody, TD, TH, THead, TR, Table } from "@/components/ui/primitives";
import { EmptyState, Field, PageHeader, Section, useApi } from "@/components/common";

interface Cat { code: string; name: string; permission: string; filters: string[] }
interface Run { code: string; name: string; columns: string[]; rows: Record<string, unknown>[]; totals: Record<string, unknown>; generated_at: string; generated_by: string; row_count: number }

const MONEY_COLS = /(amount|principal|interest|fees|overdue|payoff|value|opening|receipts|disburse|expected|counted|difference|proceeds|costs|surplus|income|transfers|refund|repaid|written|closing|result|price|outstanding|rounding)/;

function Reports() {
  const sp = useSearchParams();
  const { me } = useSession();
  const { data: cat } = useApi<Cat[]>("/reports");
  const [code, setCode] = useState(sp.get("code") ?? "");
  const [filters, setFilters] = useState<Record<string, string>>({});
  const [run, setRun] = useState<Run | null>(null);
  const [busy, setBusy] = useState(false);
  const sel = cat?.find((c) => c.code === code);
  useEffect(() => { setRun(null); const bd = me?.business_date ?? ""; setFilters({ as_of: bd, date_from: bd, date_to: bd, business_date: bd, window: "7" }); }, [code, me]);
  const body = () => ({ filters: Object.fromEntries((sel?.filters ?? []).map((f) => f.replace("*", "")).filter((f) => filters[f]).map((f) => [f, filters[f]])) });
  const go = async () => { setBusy(true); try { setRun(await api.post<Run>(`/reports/${code}/runs`, { ...body(), format: "json" })); } catch (e) { toast.error(errorMessage(e)); } finally { setBusy(false); } };
  const exp = async (format: "xlsx" | "pdf") => {
    try { const b = await api.blob("POST", `/reports/${code}/runs`, { ...body(), format }); const u = URL.createObjectURL(b); const a = document.createElement("a"); a.href = u; a.download = `${code}.${format}`; a.click(); }
    catch (e) { toast.error(errorMessage(e)); }
  };
  return (
    <>
      <PageHeader title="Reports" crumbs={[{ label: "Reports" }]} description="Only reports your role may run are listed. All figures come from posted ledger records and the calculation engine. Exports are audited." />
      <div className="grid gap-4 xl:grid-cols-4">
        <Card className="h-fit p-2 xl:col-span-1"><ul>{cat?.map((c) => <li key={c.code}><button onClick={() => setCode(c.code)}
          className={cn("w-full cursor-pointer rounded-md px-3 py-2 text-left text-sm hover:bg-accent", code === c.code && "bg-accent font-medium")}><span className="text-xs text-muted-foreground">{c.code}</span><span className="block">{c.name}</span></button></li>)}</ul></Card>
        <div className="space-y-4 xl:col-span-3">
          {!sel ? <Card><EmptyState title="Choose a report" description="Select a report from the catalogue." /></Card> : <>
            <Section title={`${sel.code} — ${sel.name}`} actions={<div className="flex gap-2"><Button onClick={go} disabled={busy}><Play /> Run</Button>
              <Button variant="outline" onClick={() => exp("xlsx")}><FileSpreadsheet /> Excel</Button><Button variant="outline" onClick={() => exp("pdf")}><Download /> PDF</Button></div>}>
              <div className="grid gap-3 sm:grid-cols-4">{sel.filters.map((f) => { const k = f.replace("*", ""); const date = ["as_of", "date_from", "date_to", "business_date"].includes(k);
                return <Field key={k} label={k.replace(/_/g, " ")} required={f.endsWith("*")}><Input type={date ? "date" : "text"} value={filters[k] ?? ""} onChange={(e) => setFilters({ ...filters, [k]: e.target.value })} /></Field>; })}</div>
            </Section>
            {run && <Card className="overflow-hidden">
              <div className="flex flex-wrap justify-between gap-2 border-b px-4 py-2.5 text-xs text-muted-foreground"><span>{run.row_count} rows · generated {new Date(run.generated_at).toLocaleString()} by {run.generated_by}</span>
                <span>{Object.entries(run.totals).map(([k, v]) => `${k}: ${typeof v === "object" && v ? Object.entries(v as Record<string, string>).map(([c, a]) => money(a, c)).join(", ") : String(v)}`).join(" · ")}</span></div>
              {run.rows.length === 0 ? <EmptyState title="No rows for these filters" /> : <Table><THead><TR>{run.columns.map((c) => <TH key={c} className={MONEY_COLS.test(c) ? "text-right" : ""}>{c.replace(/_/g, " ")}</TH>)}</TR></THead>
                <TBody>{run.rows.map((r, i) => <TR key={i}>{run.columns.map((c) => <TD key={c} className={MONEY_COLS.test(c) ? "text-right tabular" : ""}>
                  {MONEY_COLS.test(c) && typeof r[c] === "string" && /^-?\d+(\.\d+)?$/.test(r[c] as string) ? money(r[c] as string, (r.currency as string) || undefined) : String(r[c] ?? "—")}</TD>)}</TR>)}</TBody></Table>}
            </Card>}
          </>}
        </div>
      </div>
    </>
  );
}

export default function ReportsPage() { return <Suspense><Reports /></Suspense>; }
