"use client";
import { useState } from "react";
import { toast } from "sonner";
import { api, errorMessage } from "@/lib/api";
import { useSession } from "@/lib/session";
import { Button } from "@/components/ui/button";
import { Card, Input, TBody, TD, TH, THead, TR, Table } from "@/components/ui/primitives";
import { ErrorState, Field, PageHeader, ReasonDialog, Section, useApi } from "@/components/common";

export default function Calendar() {
  const { can } = useSession();
  const { data, error, reload } = useApi<{ id: string; date: string; name: string }[]>("/holidays");
  const [f, setF] = useState({ date: "", name: "" });
  const [remove, setRemove] = useState<string | null>(null);
  if (error) return <ErrorState error={error} retry={reload} />;
  return (
    <>
      <PageHeader title="Business calendar" crumbs={[{ label: "Settings" }, { label: "Business calendar" }]}
        description="Holidays are used only for products with FOLLOWING_BUSINESS_DAY maturity adjustment. Changes never alter stored maturity dates of existing contracts (FR-CFG-004)." />
      {can("policy.manage") && <Section title="Add holiday" className="mb-4"><div className="flex flex-wrap items-end gap-2">
        <Field label="Date"><Input type="date" value={f.date} onChange={(e) => setF({ ...f, date: e.target.value })} /></Field>
        <Field label="Name"><Input value={f.name} onChange={(e) => setF({ ...f, name: e.target.value })} /></Field>
        <Button disabled={!f.date || f.name.length < 2} onClick={async () => { try { await api.post("/holidays", f); setF({ date: "", name: "" }); reload(); } catch (e) { toast.error(errorMessage(e)); } }}>Add</Button></div></Section>}
      <Card><Table><THead><TR><TH>Date</TH><TH>Holiday</TH><TH /></TR></THead>
        <TBody>{data?.map((h) => <TR key={h.id}><TD>{h.date}</TD><TD>{h.name}</TD><TD>{can("policy.manage") && <Button size="sm" variant="ghost" onClick={() => setRemove(h.id)}>Remove</Button>}</TD></TR>)}
          {!data?.length && <TR><TD colSpan={3} className="text-muted-foreground">No holidays recorded.</TD></TR>}</TBody></Table></Card>
      <ReasonDialog open={!!remove} onOpenChange={(o) => !o && setRemove(null)} title="Remove holiday" onSubmit={async (reason) => { await api.post(`/holidays/${remove}/remove`, { reason }); reload(); }} />
    </>
  );
}
