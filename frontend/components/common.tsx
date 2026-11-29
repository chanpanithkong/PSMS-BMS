"use client";
/** Reusable building blocks (SRS §10.4): page header, data table, status badges, money, calculation breakdown,
 * confirmation dialog, form field, filter bar, empty/error states, definition list. */
import { t as tr, ts } from "@/lib/i18n";
import Link from "next/link";
import { cloneElement, isValidElement, useCallback, useEffect, useId, useMemo, useState } from "react";
import { type ColumnDef, flexRender, getCoreRowModel, useReactTable } from "@tanstack/react-table";
import { ChevronLeft, ChevronRight, Inbox, Loader2, RefreshCw } from "lucide-react";
import { toast } from "sonner";
import { api, errorMessage, type Page } from "@/lib/api";
import { t, tx } from "@/lib/i18n";
import { cn, dateFmt, label, money } from "@/lib/utils";
import { Button } from "@/components/ui/button";
import { Breadcrumbs } from "@/components/shell";
import { Alert, Badge, Card, Dialog, DialogContent, Input, Label, Skeleton, TBody, TD, TH, THead, TR, Table, Textarea } from "@/components/ui/primitives";

export function PageHeader({ title, description, crumbs, actions, icon: Icon }: { title: string; description?: string; crumbs?: { label: string; href?: string }[]; actions?: React.ReactNode; icon?: React.ComponentType<{ className?: string }> }) {
  const trail = crumbs && crumbs.length > 1 && crumbs.some((c) => c.href) ? crumbs.map((c) => ({ ...c, label: t(c.label) })) : null;
  return (
    <div className="mb-6 flex flex-wrap items-end justify-between gap-4">
      <div className="min-w-0">
        {trail && <Breadcrumbs items={trail} />}
        <div className="flex items-center gap-3">
          {Icon && <span className="grid size-10 shrink-0 place-items-center rounded-xl bg-accent text-primary"><Icon className="size-5" /></span>}
          <div className="min-w-0">
            <h1 className="truncate text-2xl font-semibold tracking-tight">{t(title)}</h1>
            {description && <p className="mt-1 max-w-3xl text-sm text-muted-foreground">{t(description)}</p>}
          </div>
        </div>
      </div>
      {actions && <div className="flex flex-wrap items-center gap-2">{actions}</div>}
    </div>
  );
}

const TONES: Record<string, "success" | "warning" | "danger" | "info" | "default" | "primary" | "outline"> = {
  ACTIVE: "success", APPROVED: "info", EXECUTED: "success", DRAFT: "default", PENDING_APPROVAL: "warning", PENDING_OPENING: "warning", QUEUED: "default", RUNNING: "info", RETRYING: "warning", READY: "success", EXPIRED: "outline", PENDING: "warning",
  REDEMPTION_PAID: "info", REDEEMED: "default", FORFEITURE_REVIEW: "warning", FORFEITED: "danger", CANCELLED: "outline",
  CURRENT: "success", MATURED: "warning", IN_GRACE: "warning", OVERDUE: "danger", POSTED: "success", REVERSED: "danger",
  REJECTED: "danger", IN_CUSTODY: "success", RELEASE_PENDING: "warning", RELEASED: "default", DISPOSAL_APPROVED: "warning",
  DISPOSED: "outline", MISSING: "danger", DAMAGED: "danger", RETURNED: "outline", OPEN: "success", CLOSED: "default",
  REOPENED: "warning", CONFIRMED: "success", COMPLETED: "success", LIABILITY: "warning", REQUESTED: "warning",
  RESTRICTED: "warning", BLOCKED: "danger", INACTIVE: "outline", DECEASED: "outline", RESOLVED: "default", SUBMITTED: "warning",
  UNCONFIGURED: "danger", RETIRED: "outline", LOCKED: "danger", WITHIN_TOLERANCE: "success", USED: "default", APPLIED: "success",
};

export function StatusBadge({ status, className }: { status?: string | null; className?: string }) {
  if (!status) return <span className="text-muted-foreground">—</span>;
  return <Badge tone={TONES[status] ?? "default"} className={className}>{t(label(status))}</Badge>;
}

export function Money({ value, currency, className }: { value?: string | null; currency?: string | null; className?: string }) {
  return <span className={cn("tabular whitespace-nowrap", className)}>{money(value, currency)}</span>;
}

/** KPI card in the shadcn dashboard style: label, icon, large value, footnote (definition or trend). */
export function StatCard({ label, value, hint, icon: Icon, href, tone = "default", className }: {
  label: string; value: React.ReactNode; hint?: React.ReactNode; icon?: React.ComponentType<{ className?: string }>; href?: string;
  tone?: "default" | "success" | "warning" | "danger" | "info" | "gold"; className?: string;
}) {
  const ring = { default: "bg-accent text-primary", success: "bg-success-soft text-success", warning: "bg-warning-soft text-warning",
    danger: "bg-danger-soft text-danger", info: "bg-info-soft text-info", gold: "bg-gold/15 text-gold-foreground" }[tone];
  const body = (
    <Card className={cn("relative h-full overflow-hidden bg-gradient-to-b from-card to-muted/30 p-4 transition-all", href && "hover:-translate-y-px hover:border-primary/30 hover:shadow-md", className)}>
      <div className="flex items-start justify-between gap-3">
        <p className="text-[13px] font-medium text-muted-foreground">{t(label)}</p>
        {Icon && <span className={cn("grid size-8 shrink-0 place-items-center rounded-lg", ring)}><Icon className="size-4" /></span>}
      </div>
      <div className="mt-2 text-2xl font-semibold tracking-tight tabular">{value}</div>
      {hint && <p className="mt-1.5 line-clamp-2 text-xs text-muted-foreground">{tx(hint)}</p>}
    </Card>
  );
  return href ? <Link href={href} className="block rounded-xl focus-visible:outline-2 focus-visible:outline-ring">{body}</Link> : body;
}

export function DL({ items, cols = 2 }: { items: [string, React.ReactNode][]; cols?: 1 | 2 | 3 | 4 }) {
  return (
    <dl className={cn("grid gap-x-6 gap-y-3", { 1: "grid-cols-1", 2: "sm:grid-cols-2", 3: "sm:grid-cols-3", 4: "sm:grid-cols-2 lg:grid-cols-4" }[cols])}>
      {items.map(([k, v]) => <div key={k} className="min-w-0"><dt className="text-xs text-muted-foreground">{t(k)}</dt>
        <dd className="mt-0.5 truncate font-medium">{v ?? "—"}</dd></div>)}
    </dl>
  );
}

export function Field({ label: l, error, hint, required, children, htmlFor }: { label: string; error?: string; hint?: string; required?: boolean; children: React.ReactNode; htmlFor?: string }) {
  // Associate the label with its control (NFR-ACC-002): reuse the child's id or assign a generated one.
  const auto = useId();
  let id = htmlFor;
  let control = children;
  if (isValidElement<{ id?: string; "aria-describedby"?: string }>(children)) {
    id = children.props.id ?? htmlFor ?? auto;
    control = cloneElement(children, { id, "aria-describedby": error || hint ? `${id}-help` : undefined });
  }
  return (
    <div className="grid gap-1.5">
      {l && <Label htmlFor={id}>{t(l)}{required && <span className="text-destructive" aria-hidden> *</span>}</Label>}
      {control}
      {hint && !error && <p id={`${id}-help`} className="text-xs text-muted-foreground">{t(hint)}</p>}
      {error && <p id={`${id}-help`} className="text-xs text-destructive" role="alert">{t(error)}</p>}
    </div>
  );
}

export function EmptyState({ title, description, action }: { title: string; description?: string; action?: React.ReactNode }) {
  return <div className="grid place-items-center gap-2 px-6 py-14 text-center">
    <span className="mb-1 grid size-11 place-items-center rounded-full bg-muted text-muted-foreground"><Inbox className="size-5" /></span><p className="font-medium">{t(title)}</p>
    {description && <p className="max-w-md text-sm text-muted-foreground">{t(description)}</p>}{action}</div>;
}

export function ErrorState({ error, retry }: { error: unknown; retry?: () => void }) {
  return <Alert tone="danger" title={tr("Could not load data")}>{errorMessage(error)}
    {retry && <div className="mt-2"><Button size="sm" variant="outline" onClick={retry}><RefreshCw /> {tr("Retry")}</Button></div>}</Alert>;
}

/** Fetch helper with loading/error state. */
export function useApi<T>(path: string | null, query?: Record<string, string | number | boolean | undefined | null>) {
  const [data, setData] = useState<T | null>(null);
  const [error, setError] = useState<unknown>(null);
  const [loading, setLoading] = useState(true);
  const key = path ? path + JSON.stringify(query ?? {}) : null;
  const load = useCallback(async () => {
    if (!path) { setLoading(false); return; }
    setLoading(true); setError(null);
    try { setData(await api.get<T>(path, query)); } catch (e) { setError(e); } finally { setLoading(false); }
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [key]);
  useEffect(() => { load(); }, [load]);
  return { data, error, loading, reload: load, setData };
}

/** Server-side paginated data table (TanStack Table, manual pagination). */
export function DataTable<T>({ path, query, columns, empty, rowHref, pageSize = 25, toolbar, refreshKey }: {
  path: string; query?: Record<string, string | number | boolean | undefined | null>; columns: ColumnDef<T, unknown>[];
  empty?: React.ReactNode; rowHref?: (r: T) => string | undefined; pageSize?: number; toolbar?: React.ReactNode; refreshKey?: unknown;
}) {
  const [page, setPage] = useState(1);
  const q = useMemo(() => ({ ...query, page, page_size: pageSize }), [query, page, pageSize]);
  const { data, error, loading, reload } = useApi<Page<T>>(path, q);
  useEffect(() => { setPage(1); }, [JSON.stringify(query)]); // eslint-disable-line react-hooks/exhaustive-deps
  useEffect(() => { if (refreshKey !== undefined) reload(); }, [refreshKey]); // eslint-disable-line react-hooks/exhaustive-deps
  const table = useReactTable({ data: data?.items ?? [], columns, getCoreRowModel: getCoreRowModel(), manualPagination: true });
  const pages = data ? Math.max(1, Math.ceil(data.total / data.page_size)) : 1;
  return (
    <Card className="overflow-hidden">
      {toolbar && <div className="flex flex-wrap items-center gap-2 border-b bg-muted/30 px-4 py-3">{toolbar}</div>}
      {error ? <div className="p-4"><ErrorState error={error} retry={reload} /></div> : (
        <Table>
          <THead>{table.getHeaderGroups().map((hg) => <TR key={hg.id} className="hover:bg-transparent">
            {hg.headers.map((h) => <TH key={h.id}>{h.isPlaceholder ? null : typeof h.column.columnDef.header === "string" ? t(h.column.columnDef.header) : flexRender(h.column.columnDef.header, h.getContext())}</TH>)}</TR>)}</THead>
          <TBody>
            {loading && !data ? Array.from({ length: 5 }).map((_, i) => <TR key={i}>{columns.map((_, j) => <TD key={j}><Skeleton className="h-4 w-full" /></TD>)}</TR>)
              : table.getRowModel().rows.length === 0 ? <TR className="hover:bg-transparent"><TD colSpan={columns.length}>{empty ?? <EmptyState title={tr("No records found")} />}</TD></TR>
                : table.getRowModel().rows.map((r) => {
                  const href = rowHref?.(r.original);
                  return <TR key={r.id} className={cn("group", href && "cursor-pointer")}>
                    {r.getVisibleCells().map((c, i) => <TD key={c.id}>{href && i === 0 ? <Link href={href} className="font-medium text-primary hover:underline">{flexRender(c.column.columnDef.cell, c.getContext())}</Link>
                      : flexRender(c.column.columnDef.cell, c.getContext())}</TD>)}</TR>;
                })}
          </TBody>
        </Table>)}
      <div className="flex items-center justify-between border-t bg-muted/20 px-4 py-2.5 text-xs text-muted-foreground">
        <span>{data ? <><b className="font-semibold text-foreground tabular">{data.total.toLocaleString()}</b> {t(data.total === 1 ? "record" : "records")}</> : " "}{loading && data && <Loader2 className="ml-2 inline size-3 animate-spin" />}</span>
        <div className="flex items-center gap-2">
          <span>{t("Page {page} of {pages}", { page, pages })}</span>
          <Button size="icon" variant="outline" className="size-7" disabled={page <= 1} onClick={() => setPage(page - 1)} aria-label={tr("Previous page")}><ChevronLeft /></Button>
          <Button size="icon" variant="outline" className="size-7" disabled={page >= pages} onClick={() => setPage(page + 1)} aria-label={tr("Next page")}><ChevronRight /></Button>
        </div>
      </div>
    </Card>
  );
}

export interface Quote {
  as_of: string; currency: string; is_estimate: boolean; terms_version: number; principal: string; interest_posted: string;
  interest_accrued: string; fees_due: string; overdue_posted: string; overdue_accrued: string; cash_rounding_due: string;
  credit_held: string; total: string; cash_rounding_adjustment: string; cash_payable: string; condition: string;
  days_overdue: number; explanation: string[]; maturity_date: string; grace_end_date: string; interest_paid_to: string | null;
  interest_period: [string | null, string | null];
}

/** Calculation breakdown (FR-CALC-014). Every value comes from the backend quote. */
export function QuoteBreakdown({ q, cash }: { q: Quote; cash?: boolean }) {
  const lines: [string, string][] = [
    ["Principal outstanding", q.principal], ["Interest posted, unpaid", q.interest_posted],
    [`Accrued interest (${q.interest_period[0] ?? "—"} → ${q.interest_period[1] ?? "—"})`, q.interest_accrued],
    ["Fees due", q.fees_due], ["Overdue charges posted", q.overdue_posted], ["Overdue charges accrued", q.overdue_accrued],
  ];
  if (q.cash_rounding_due !== "0" && !/^0(\.0+)?$/.test(q.cash_rounding_due)) lines.push(["Cash rounding due", q.cash_rounding_due]);
  return (
    <div className="space-y-3">
      <div className="flex flex-wrap items-center gap-2">
        <StatusBadge status={q.condition} />{q.days_overdue > 0 && <Badge tone="danger">{q.days_overdue} {tr("days overdue")}</Badge>}
        {q.is_estimate && <Badge tone="warning">{tr("Estimate — future date")}</Badge>}
        <span className="text-xs text-muted-foreground">{t("As of {as_of} · terms v{v} · maturity {m} · grace ends {g}", { as_of: q.as_of, v: q.terms_version, m: q.maturity_date, g: q.grace_end_date })}</span>
      </div>
      <table className="w-full text-sm"><tbody>
        {lines.map(([k, v]) => <tr key={k} className="border-b border-dashed"><td className="py-1.5 text-muted-foreground">{t(k)}</td><td className="py-1.5 text-right"><Money value={v} currency={q.currency} /></td></tr>)}
        <tr className="font-semibold"><td className="py-2">{tr("Total payoff")}</td><td className="py-2 text-right"><Money value={q.total} currency={q.currency} /></td></tr>
        {cash && q.cash_rounding_adjustment && !/^-?0(\.0+)?$/.test(q.cash_rounding_adjustment) && <>
          <tr><td className="text-muted-foreground">{tr("Cash rounding line")}</td><td className="text-right"><Money value={q.cash_rounding_adjustment} currency={q.currency} /></td></tr>
          <tr className="font-semibold"><td>{tr("Cash payable")}</td><td className="text-right"><Money value={q.cash_payable} currency={q.currency} /></td></tr></>}
        {!/^0(\.0+)?$/.test(q.credit_held) && <tr><td className="text-muted-foreground">{tr("Customer credit held (refundable)")}</td><td className="text-right"><Money value={q.credit_held} currency={q.currency} /></td></tr>}
      </tbody></table>
      <details className="rounded-md bg-muted/50 px-3 py-2 text-xs"><summary className="cursor-pointer font-medium">{tr("How this was calculated")}</summary>
        <ul className="mt-2 list-disc space-y-1 pl-5 text-muted-foreground">{q.explanation.map((e, i) => <li key={i}>{ts(e)}</li>)}</ul></details>
    </div>
  );
}

/** Financial confirmation dialog (NFR-USA-003): amount, breakdown, effect, irreversible warning; submit lock. */
export function ConfirmDialog({ open, onOpenChange, title, amount, lines, effect, onConfirm, confirmLabel = "Confirm and post", requireReason, destructive }: {
  open: boolean; onOpenChange: (o: boolean) => void; title: string; amount?: React.ReactNode; lines?: [string, React.ReactNode][];
  effect?: React.ReactNode; onConfirm: (reason?: string) => Promise<void> | void; confirmLabel?: string; requireReason?: string; destructive?: boolean;
}) {
  const [busy, setBusy] = useState(false);
  const [reason, setReason] = useState("");
  useEffect(() => { if (!open) { setReason(""); setBusy(false); } }, [open]);
  return (
    <Dialog open={open} onOpenChange={(o) => !busy && onOpenChange(o)}>
      <DialogContent title={title} description={t("Review before posting. Posted records cannot be edited or deleted; corrections require an approved reversal.")}>
        {amount && <div className="rounded-lg bg-muted px-4 py-3"><p className="text-xs text-muted-foreground">{tr("Amount")}</p><p className="text-2xl font-semibold tabular">{amount}</p></div>}
        {lines && <DL cols={1} items={lines} />}
        {effect && <Alert tone="info" title={t("Effect")}>{tx(effect)}</Alert>}
        {requireReason && <Field label={requireReason} required><Textarea value={reason} onChange={(e) => setReason(e.target.value)} /></Field>}
        <div className="flex justify-end gap-2">
          <Button variant="outline" disabled={busy} onClick={() => onOpenChange(false)}>{tr("Cancel")}</Button>
          <Button variant={destructive ? "destructive" : "default"} disabled={busy || (!!requireReason && reason.trim().length < 3)}
            onClick={async () => { setBusy(true); try { await onConfirm(reason); onOpenChange(false); } catch (e) { toast.error(errorMessage(e)); } finally { setBusy(false); } }}>
            {busy && <Loader2 className="animate-spin" />}{t(confirmLabel)}</Button>
        </div>
      </DialogContent>
    </Dialog>
  );
}

/** Asks for a reason and runs an action (approval requests, status changes). */
export function ReasonDialog({ open, onOpenChange, title, description, onSubmit, submitLabel = "Submit", fieldLabel = "Reason" }: {
  open: boolean; onOpenChange: (o: boolean) => void; title: string; description?: string; onSubmit: (reason: string) => Promise<void>; submitLabel?: string; fieldLabel?: string;
}) {
  const [reason, setReason] = useState("");
  const [busy, setBusy] = useState(false);
  return (
    <Dialog open={open} onOpenChange={onOpenChange}>
      <DialogContent title={title} description={description}>
        <Field label={fieldLabel} required><Textarea autoFocus value={reason} onChange={(e) => setReason(e.target.value)} /></Field>
        <div className="flex justify-end gap-2"><Button variant="outline" onClick={() => onOpenChange(false)}>{tr("Cancel")}</Button>
          <Button disabled={busy || reason.trim().length < 3} onClick={async () => { setBusy(true); try { await onSubmit(reason); setReason(""); onOpenChange(false); } catch (e) { toast.error(errorMessage(e)); } finally { setBusy(false); } }}>
            {busy && <Loader2 className="animate-spin" />}{t(submitLabel)}</Button></div>
      </DialogContent>
    </Dialog>
  );
}

export function MoneyInput({ value, onChange, currency, id, ...rest }: { value: string; onChange: (v: string) => void; currency?: string; id?: string } & Omit<React.ComponentProps<"input">, "value" | "onChange">) {
  return (
    <div className="relative">
      <Input id={id} inputMode="decimal" value={value} onChange={(e) => onChange(e.target.value.replace(/[^\d.]/g, ""))} className="pr-14 text-right tabular" {...rest} />
      {currency && <span className="pointer-events-none absolute top-2 right-3 text-xs text-muted-foreground">{currency}</span>}
    </div>
  );
}

export function Section({ title, description, actions, children, className, flush }: { title: string; description?: string; actions?: React.ReactNode; children: React.ReactNode; className?: string; flush?: boolean }) {
  return (
    <Card className={cn("overflow-hidden", className)}>
      <div className="flex flex-wrap items-start justify-between gap-2 px-5 pt-4 pb-3">
        <div className="min-w-0"><h2 className="text-[15px] font-semibold tracking-tight">{t(title)}</h2>{description && <p className="mt-0.5 text-xs text-muted-foreground">{t(description)}</p>}</div>{actions}
      </div>
      <div className={cn(flush ? "border-t" : "px-5 pb-5")}>{children}</div>
    </Card>
  );
}

export function RuleList({ items }: { items: { rule_id: string; message: string; ok?: boolean }[] }) {
  return <ul className="space-y-1.5">{items.map((x, i) => (
    <li key={i} className="flex items-start gap-2 text-sm"><Badge tone={x.ok === undefined ? "warning" : x.ok ? "success" : "danger"} className="mt-0.5 shrink-0">{x.ok === undefined ? x.rule_id : x.ok ? "Met" : "Not met"}</Badge>
      <span>{x.message}{x.ok !== undefined && <span className="ml-1 text-xs text-muted-foreground">({x.rule_id})</span>}</span></li>))}</ul>;
}

export { dateFmt, label, money };
