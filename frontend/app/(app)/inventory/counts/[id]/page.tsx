"use client";
import { t as tr } from "@/lib/i18n";
import { use, useRef, useState } from "react";
import { ScanLine } from "lucide-react";
import { toast } from "sonner";
import { api, errorMessage } from "@/lib/api";
import { useSession } from "@/lib/session";
import { Button } from "@/components/ui/button";
import { Badge, Input, NativeSelect, TBody, TD, TH, THead, TR, Table } from "@/components/ui/primitives";
import { DL, ErrorState, Field, PageHeader, ReasonDialog, Section, StatusBadge, useApi } from "@/components/common";

interface Count { id: string; count_number: string; scope: string; status: string; expected: number; variance_summary: Record<string, unknown> | null;
  lines: { id: string; item_number: string; result: string; expected_location: string | null; found_location: string | null }[]; expected_items: { item_number: string; location: string }[] }

const TONE: Record<string, "success" | "danger" | "warning"> = { FOUND: "success", MISSING: "danger", WRONG_LOCATION: "warning", UNEXPECTED: "warning" };

export default function CountDetail({ params }: { params: Promise<{ id: string }> }) {
  const { id } = use(params);
  const { can } = useSession();
  const { data: c, error, reload, setData } = useApi<Count>(`/stock-counts/${id}`);
  const { data: locs } = useApi<{ id: string; code: string; name: string }[]>("/storage-locations");
  const [code, setCode] = useState("");
  const [loc, setLoc] = useState("");
  const [closeOpen, setCloseOpen] = useState(false);
  const ref = useRef<HTMLInputElement>(null);
  if (error) return <ErrorState error={error} retry={reload} />;
  if (!c) return null;
  const scan = async () => {
    if (!code.trim() || !loc) return;
    try { const r = await api.post<{ result: string; count: Count }>(`/stock-counts/${id}/lines`, { code: code.trim(), found_location_id: loc }); setData(r.count);
      toast[r.result === "FOUND" ? "success" : "warning"](`${code}: ${r.result.replace("_", " ").toLowerCase()}`); setCode(""); ref.current?.focus(); }
    catch (e) { toast.error(errorMessage(e)); }
  };
  const scanned = new Set(c.lines.map((l) => l.item_number));
  return (
    <>
      <PageHeader title={`Stock count ${c.count_number}`} crumbs={[{ label: "Inventory" }, { label: "Stock counts", href: "/inventory/counts" }, { label: c.count_number }]}
        actions={<><StatusBadge status={c.status} className="text-sm" />
          {c.status === "OPEN" && can("custody.count") && <Button onClick={async () => { try { setData(await api.post<Count>(`/stock-counts/${id}/submit`)); toast.success(tr("Submitted for sign-off")); } catch (e) { toast.error(errorMessage(e)); } }}>{tr("Submit count")}</Button>}
          {c.status === "SUBMITTED" && can("custody.count.approve") && <Button onClick={() => setCloseOpen(true)}>{tr("Sign off and close")}</Button>}</>} />
      {c.status === "OPEN" && can("custody.count") && <Section title={tr("Scan items")} description={tr("Barcode scanners type the item number and press Enter.")}>
        <div className="flex flex-wrap items-end gap-2">
          <Field label={tr("Found at location")}><NativeSelect className="w-56" value={loc} onChange={(e) => setLoc(e.target.value)}><option value="">{tr("Choose…")}</option>{locs?.map((l) => <option key={l.id} value={l.id}>{l.code} · {l.name}</option>)}</NativeSelect></Field>
          <div className="relative w-72"><ScanLine className="absolute top-2.5 left-3 size-4 text-muted-foreground" /><Input ref={ref} className="pl-9" placeholder={tr("Item number")} value={code} disabled={!loc} onChange={(e) => setCode(e.target.value)} onKeyDown={(e) => { if (e.key === "Enter") { e.preventDefault(); scan(); } }} aria-label={tr("Item number")} /></div>
          <Button onClick={scan} disabled={!loc || !code}>{tr("Record")}</Button>
        </div></Section>}
      {c.variance_summary && <Section title={tr("Variance summary")} className="mt-4"><DL cols={4} items={Object.entries(c.variance_summary).map(([k, v]) => [k.replace(/_/g, " ").toLowerCase(), String(v ?? "—")])} /></Section>}
      <div className="mt-4 grid gap-4 lg:grid-cols-2">
        <Section title={`Recorded lines (${c.lines.length})`}><Table><THead><TR><TH>{tr("Item")}</TH><TH>{tr("Result")}</TH><TH>{tr("Expected")}</TH><TH>{tr("Found")}</TH></TR></THead>
          <TBody>{c.lines.map((l) => <TR key={l.id}><TD>{l.item_number}</TD><TD><Badge tone={TONE[l.result]}>{l.result.replace("_", " ")}</Badge></TD><TD>{l.expected_location ?? "—"}</TD><TD>{l.found_location ?? "—"}</TD></TR>)}</TBody></Table></Section>
        <Section title={`Expected items (${c.expected})`}><Table><THead><TR><TH>{tr("Item")}</TH><TH>{tr("Location")}</TH><TH>{tr("Counted")}</TH></TR></THead>
          <TBody>{c.expected_items.map((e) => <TR key={e.item_number}><TD>{e.item_number}</TD><TD>{e.location}</TD><TD>{scanned.has(e.item_number) ? <Badge tone="success">{tr("Yes")}</Badge> : <Badge tone="outline">{tr("Not yet")}</Badge>}</TD></TR>)}</TBody></Table></Section>
      </div>
      <ReasonDialog open={closeOpen} onOpenChange={setCloseOpen} title={tr("Sign off stock count")} description={tr("Missing and wrong-location items will create incidents for investigation.")} fieldLabel="Sign-off notes" submitLabel="Close count"
        onSubmit={async (notes) => { setData(await api.post<Count>(`/stock-counts/${id}/close`, { notes })); toast.success(tr("Count closed")); }} />
    </>
  );
}
