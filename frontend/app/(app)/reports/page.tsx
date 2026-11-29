"use client";
import { t as tr, ts } from "@/lib/i18n";
import { Suspense, useEffect, useState } from "react";
import { useSearchParams } from "next/navigation";
import { ArrowDown, ArrowUp, ChevronLeft, ChevronRight, Clock, Download, FileSpreadsheet, Play } from "lucide-react";
import { toast } from "sonner";
import { api, ApiError, errorMessage } from "@/lib/api";
import { ReportExports } from "@/components/report-exports";
import { useSession } from "@/lib/session";
import { cn, label, money } from "@/lib/utils";
import { Button } from "@/components/ui/button";
import { Card, Input, NativeSelect, TBody, TD, TH, THead, TR, Table } from "@/components/ui/primitives";
import { EmptyState, Field, PageHeader, Section, useApi } from "@/components/common";

interface Cat { code: string; name: string; permission: string; filters: string[] }
interface Run { code: string; name: string; columns: string[]; rows: Record<string, unknown>[]; totals: Record<string, unknown>; generated_at: string; generated_by: string; row_count: number;
  page: number; page_size: number; pages: number; sort?: string; order?: "asc" | "desc" }

const MONEY_COLS = /(amount|principal|interest|fees|overdue|payoff|value|opening|receipts|disburse|expected|counted|difference|proceeds|costs|surplus|income|transfers|refund|repaid|written|closing|result|price|outstanding|rounding)/;

function Reports() {
  const sp = useSearchParams();
  const { me } = useSession();
  const { data: cat } = useApi<Cat[]>("/reports");
  const [code, setCode] = useState(sp.get("code") ?? "");
  const [filters, setFilters] = useState<Record<string, string>>({});
  const [run, setRun] = useState<Run | null>(null);
  const [busy, setBusy] = useState(false);
  const [exportsKey, setExportsKey] = useState(0);
  const [view, setView] = useState<{ sort: string | null; order: "asc" | "desc"; page: number; page_size: number }>({ sort: null, order: "asc", page: 1, page_size: 100 });
  const sel = cat?.find((c) => c.code === code);
  useEffect(() => { setRun(null); const bd = me?.business_date ?? ""; setFilters({ as_of: bd, date_from: bd, date_to: bd, business_date: bd, window: "7" }); }, [code, me]);
  const body = () => ({ filters: Object.fromEntries((sel?.filters ?? []).map((f) => f.replace("*", "")).filter((f) => filters[f]).map((f) => [f, filters[f]])) });
  const go = async (v = view) => { setBusy(true); setView(v);
    try { setRun(await api.post<Run>(`/reports/${code}/runs`, { ...body(), format: "json", sort: v.sort, order: v.order, page: v.page, page_size: v.page_size })); }
    catch (e) { toast.error(errorMessage(e)); } finally { setBusy(false); } };
  const sortBy = (c: string) => go({ ...view, sort: c, order: view.sort === c && view.order === "asc" ? "desc" : "asc", page: 1 });
  const background = async (format: "xlsx" | "pdf") => {
    try { await api.post(`/reports/${code}/exports`, { ...body(), format, sort: view.sort, order: view.order }); setExportsKey((k) => k + 1); toast.success(tr("Export queued — you will be notified when it is ready")); }
    catch (e) { toast.error(errorMessage(e)); }
  };
  const exp = async (format: "xlsx" | "pdf") => {
    try { const b = await api.blob("POST", `/reports/${code}/runs`, { ...body(), format, sort: view.sort, order: view.order }).catch((e) => {
        if (e instanceof ApiError && e.code === "EXPORT_TOO_LARGE") { toast.info(e.message, { action: { label: "Export in background", onClick: () => background(format) } }); return null; }
        throw e; });
      if (!b) return; const u = URL.createObjectURL(b); const a = document.createElement("a"); a.href = u; a.download = `${code}.${format}`; a.click(); }
    catch (e) { toast.error(errorMessage(e)); }
  };
  return (
    <>
      <PageHeader title={tr("Reports")} crumbs={[{ label: "Reports" }]} description={tr("Only reports your role may run are listed. All figures come from posted ledger records and the calculation engine. Exports are audited.")} />
      <div className="grid gap-4 xl:grid-cols-4">
        <div className="h-fit space-y-4 xl:col-span-1"><Card className="p-2"><ul>{cat?.map((c) => <li key={c.code}><button onClick={() => { setCode(c.code); setView((v) => ({ ...v, sort: null, order: "asc", page: 1 })); }}
          className={cn("w-full cursor-pointer rounded-md px-3 py-2 text-left text-sm hover:bg-accent", code === c.code && "bg-accent font-medium")}><span className="text-xs text-muted-foreground">{c.code}</span><span className="block">{ts(c.name)}</span></button></li>)}</ul></Card>
          <ReportExports refreshKey={exportsKey} /></div>
        <div className="space-y-4 xl:col-span-3">
          {!sel ? <Card><EmptyState title={tr("Choose a report")} description={tr("Select a report from the catalogue.")} /></Card> : <>
            <Section title={`${sel.code} — ${ts(sel.name)}`} actions={<div className="flex gap-2"><Button onClick={() => go({ ...view, page: 1 })} disabled={busy}><Play /> {tr("Run")}</Button>
              <Button variant="outline" onClick={() => exp("xlsx")}><FileSpreadsheet /> {tr("Excel")}</Button><Button variant="outline" onClick={() => exp("pdf")}><Download /> PDF</Button>
              <Button variant="ghost" title={tr("Generate the Excel file in the background and get a notification when it is ready")} onClick={() => background("xlsx")}><Clock /> {tr("Background export")}</Button></div>}>
              <div className="grid gap-3 sm:grid-cols-4">{sel.filters.map((f) => { const k = f.replace("*", ""); const date = ["as_of", "date_from", "date_to", "business_date"].includes(k);
                return <Field key={k} label={tr(label(k))} required={f.endsWith("*")}><Input type={date ? "date" : "text"} value={filters[k] ?? ""} onChange={(e) => setFilters({ ...filters, [k]: e.target.value })} /></Field>; })}</div>
            </Section>
            {run && <Card className="overflow-hidden">
              <div className="flex flex-wrap justify-between gap-2 border-b px-4 py-2.5 text-xs text-muted-foreground"><span>{tr("{n} rows · generated {at} by {by}", { n: run.row_count, at: new Date(run.generated_at).toLocaleString(), by: run.generated_by })}</span>
                <span>{Object.entries(run.totals).map(([k, v]) => `${tr(label(k))}: ${typeof v === "object" && v ? Object.entries(v as Record<string, string>).map(([c, a]) => money(a, c)).join(", ") : String(v)}`).join(" · ")}</span></div>
              {run.rows.length === 0 ? <EmptyState title={tr("No rows for these filters")} /> : <Table><THead><TR>{run.columns.map((c) => <TH key={c} className={MONEY_COLS.test(c) ? "text-right" : ""} aria-sort={run.sort === c ? (run.order === "desc" ? "descending" : "ascending") : undefined}>
                  <button type="button" disabled={busy} onClick={() => sortBy(c)} className={cn("inline-flex cursor-pointer items-center gap-1 hover:text-foreground", MONEY_COLS.test(c) && "flex-row-reverse")}>
                    {tr(label(c))}{run.sort === c && (run.order === "desc" ? <ArrowDown className="size-3" /> : <ArrowUp className="size-3" />)}</button></TH>)}</TR></THead>
                <TBody>{run.rows.map((r, i) => <TR key={i}>{run.columns.map((c) => <TD key={c} className={MONEY_COLS.test(c) ? "text-right tabular" : ""}>
                  {MONEY_COLS.test(c) && typeof r[c] === "string" && /^-?\d+(\.\d+)?$/.test(r[c] as string) ? money(r[c] as string, (r.currency as string) || undefined) : /^[A-Z][A-Z0-9_]+$/.test(String(r[c] ?? "")) ? tr(label(String(r[c]))) : String(r[c] ?? "—")}</TD>)}</TR>)}</TBody></Table>}
              {run.row_count > 0 && <div className="flex flex-wrap items-center justify-between gap-2 border-t px-4 py-2 text-xs text-muted-foreground">
                <span>Rows {(run.page - 1) * run.page_size + 1}–{Math.min(run.page * run.page_size, run.row_count)} of {run.row_count} · totals cover all rows; exports contain all rows</span>
                <div className="flex items-center gap-2">
                  <NativeSelect aria-label={tr("Rows per page")} className="h-8 w-32" value={view.page_size} onChange={(e) => go({ ...view, page_size: Number(e.target.value), page: 1 })}>
                    {[50, 100, 250, 500, 1000].map((n) => <option key={n} value={n}>{n} per page</option>)}</NativeSelect>
                  <Button size="sm" variant="outline" aria-label={tr("Previous page")} disabled={busy || run.page <= 1} onClick={() => go({ ...view, page: run.page - 1 })}><ChevronLeft /></Button>
                  <span>Page {run.page} of {run.pages}</span>
                  <Button size="sm" variant="outline" aria-label={tr("Next page")} disabled={busy || run.page >= run.pages} onClick={() => go({ ...view, page: run.page + 1 })}><ChevronRight /></Button>
                </div></div>}
            </Card>}
          </>}
        </div>
      </div>
    </>
  );
}

export default function ReportsPage() { return <Suspense><Reports /></Suspense>; }
